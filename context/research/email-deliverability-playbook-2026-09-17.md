# Email deliverability playbook: 33 new sending domains, 130 mailboxes, 1,000 cold emails a day (2026-09-17)

The operational brief for Nairon AI's US property-management outbound. Companion to
`email-infrastructure-vendors-2026-09-17.md` (which vendor, and why),
`smartlead-mailbox-connect-2026-09-17.md` (how mailboxes connect), and
`../process/13-email-capacity-ramp.md` (the sizing and the ramp). This document is the
"everything else": every small aspect of domain and mailbox setup that decides whether the
mail lands, with the evidence for each.

**The shape being built.** About 33 new .com domains registered at Cloudflare Registrar,
handed to InboxKit, which provisions about 130 real mailboxes (roughly 60 percent Google
Workspace, 40 percent Microsoft 365), one isolated tenant per domain, 4 mailboxes per
domain, connected to Smartlead by SMTP app password, sending 10 per mailbox per day at
steady state. That is about 40 a day per domain and 1,000 a day in total, ramped from zero
over four weeks. Brand domain: `naironai.com`, which never sends cold email.

**Method.** Public sources only. No accounts, no forms. Every rule carries a URL and a
date. Live DNS facts about naironai.com were measured directly with `dig` and `whois` on
2026-09-17 and are labelled as measured.

**How claims are labelled, and this matters more than usual here.** Cold email advice is
90 percent folklore repeated between vendor blogs. Three labels are used throughout:

- **PROVIDER-PUBLISHED** or **RFC-SPECIFIED** or **LAW**: Google, Yahoo, Microsoft, Apple,
  ICANN, the IETF, or the FTC, in their own words, quoted.
- **INDUSTRY-BODY** or **RESEARCH-DATA**: M3AAWG, Spamhaus, Interisle. Not a provider, but
  not a blog either.
- **PRACTITIONER CONSENSUS**: multiple independent operators agree, no provider says it.
- **FOLKLORE**: widely repeated, no source found. Named explicitly so nobody acts on it.

Where nobody publishes something, this document says **not documented** instead of
guessing. There is a lot of that, and the honest map of what is unknown is the most useful
part of this file.

---

## (a) The ten things that actually decide placement

Ordered by how much they move the outcome for *this* build, not in general.

**1. Who the recipient actually is, and it is mostly Microsoft 365 business tenants.**
Google's famous bulk-sender rules explicitly do not apply to our main audience. Google:
*"The Email sender guidelines don't apply to messages sent to Google Workspace accounts.
Sender requirements and Google enforcement apply only when sending email to personal Gmail
accounts."* (https://support.google.com/mail/answer/14229414, fetched 2026-09-17). For US
property-management operators, placement is decided inside Exchange Online Protection by
the **Bulk Complaint Level** and the recipient admin's threshold. Default threshold is 7,
Strict preset is 5, and mail at or above it goes to Junk (default and Standard) or
Quarantine (Strict). BCL 0 means *"The message isn't from a bulk sender."*
(https://learn.microsoft.com/en-us/defender-office-365/anti-spam-bulk-complaint-level-bcl-about,
fetched 2026-09-17). **The whole game at our main audience is looking like one person
writing to one person, not like a bulk sender.** Nothing in Google Postmaster Tools or
Microsoft SNDS will ever show us this number.

**2. Aligned SPF, DKIM and DMARC, which our architecture gives us almost for free.**
One aligned pass is enough: RFC 7489 section 6.6.2, *"If one or more of the Authenticated
Identifiers align with the RFC5322.From domain, the message is considered to pass."*
Because Smartlead authenticates as the mailbox over SMTP, the envelope sender and the From
header are the same domain and the provider signs with `d=<sending domain>`, so **both legs
align naturally**. Verify it once per domain and then stop worrying about it.

**3. Spam complaint rate below 0.3 percent, and it binds at every volume.** Google lists it
in the requirements for **all** senders, not just bulk: *"Keep spam rates reported in
Postmaster Tools below 0.3%"*, with the operating target *"below 0.10% and avoid ever
reaching a spam rate of 0.30% or higher."* (https://support.google.com/mail/answer/81126,
fetched 2026-09-17). Yahoo publishes the same 0.3 percent. Microsoft publishes no number at
all. This is the only hard quantitative ceiling any provider gives us.

**4. List quality, measured as bounce rate. This is what actually burns domains.** No
provider publishes a bounce threshold. Practitioner consensus is an action line at 2 to 3
percent and a stop line at 5. Smartlead's own high-bounce auto-protection exists for
exactly this and pauses the campaign at a threshold we set. Verify every address before it
enters a campaign; a bad list burns 33 domains just as fast as it burns one.

**5. Volume consistency and a real ramp, because a new domain starts at "poor".**
Spamhaus, on its Domain Blocklist: *"Experience has shown that an unknown reputation has a
much higher risk of emitting spam than known-good domains, so unknown reputations begin as
'poor' by default."*
(https://www.spamhaus.org/blocklists/domain-blocklist/, fetched 2026-09-17). M3AAWG:
*"Consider 6 weeks of warm-up as an average"* and *"Spread messages out over time. Do not
send your daily batch all at once."* Neither Google nor Microsoft publishes any warm-up
guidance whatsoever. Every ramp curve in the industry is invented.

**6. Domain age before the first cold send, against three documented windows.** Spamhaus
ZRD lists every newly registered or newly observed domain for **24 hours**. Mimecast ships
"Newly Observed Domain" **enabled by default** on a one-week window. Cloudflare Gateway
categorizes "New Domains" (registered) and "Newly Seen Domains" (first resolved) for **30
days** each. None of these is a mailbox provider, and no mailbox provider publishes an age
rule, but these are the systems standing between us and a property-management firm's inbox.

**7. The sending domain resolving to something honest.** Microsoft, provider-published:
*"Messages where the source email domain has no A record and no MX record defined in public
DNS are always routed through the high-risk delivery pool, regardless of their spam or
sending limit disposition."*
(https://learn.microsoft.com/en-us/defender-office-365/outbound-spam-high-risk-delivery-pool-about,
fetched 2026-09-17). M3AAWG: *"all domains and subdomains contained in an email... when
entered into a browser should land on the domain owner's organizational domain or
anti-abuse landing page for transparency."* A proxied A record plus a 301 to
`https://naironai.com` satisfies both, costs nothing, and takes ten minutes across all 33
domains with a Cloudflare Bulk Redirect list.

**8. Content that is genuinely plain text with no links and no tracking.** Google publishes
that it *"doesn't track open rates"*, *"can't verify the accuracy of open rates reported by
third parties"*, and that *"Low open rates aren't necessarily an accurate indicator of
deliverability"*. It also publishes that *"Internet links, increase the possibility of
messages being treated as spam"* and that it evaluates *"any domains that are linked to
yours"*. No link means no tracking domain, no pixel, no redirect hop, no certificate, and
one fewer reputation surface per domain. Reply rate is measured in Smartlead's master inbox
regardless.

**9. An honest From name, From address, Reply-To and subject line.** This is simultaneously
a placement rule, a Gmail policy, and US law. Google publishes explicit display-name
guidance and names *"Using the name of the recipient in the display name"* and
*"Using characters that imply the mail is part of threaded conversation"* as spoofing.
CAN-SPAM requirement 1 is *"Your 'From,' 'To,' 'Reply-To,' and routing information...
must be accurate and identify the person or business who initiated the message."*
California adds a private right of action at $1,000 per email for header falsity. Invented
personas are the single highest-liability shortcut in cold email, and they are also a
placement risk. Use real people.

**10. naironai.com not being the weak link.** Measured 2026-09-17: the brand domain has
**no SPF record at all**, **no DKIM at any common selector**, and DMARC at `p=none` with
**no reporting address**, while running live Google Workspace MX. Every message from a
naironai.com mailbox today fails both authentication legs, and it is the redirect target
for all 33 sending domains, which makes it the one hostname a suspicious recipient will
actually look up. Fix it before the first sending domain goes live.

### What does not decide placement, despite what you will read

- **A profile photo on the mailbox.** No provider publishes anything connecting sender
  profile photos to filtering. It is a human trust signal on a reply, nothing more.
  **Folklore** as a deliverability claim.
- **Warm-up pool volume.** No provider publishes a warm-up schedule, and no provider
  publishes that warm-up engagement is counted or discounted. Google has enforced against
  warm-up *vendors* under its API policy. See section 6.3 for the honest version.
- **Choosing between .com and .net.** Neither appears in any proportional-badness top 20.
  The TLD decision matters only at the edges (.xyz, .top, .cc) and no mailbox provider
  publishes a TLD rule at all.
- **Seed test scores.** A snapshot against seed inboxes, not your recipients. Useful as a
  trend and a regression alarm, worthless as a target to optimise.
- **MTA-STS, TLS-RPT and BIMI on sending domains.** Receiver-side or brand-side. Three
  costs, no benefit here.

---
## (b) The full checklist

Who: **IK** InboxKit · **CF** Cloudflare · **SL** Smartlead · **US** our tools
(`tools/ingest/fleet.py`, the dispatcher) · **LE** Luka.
When: **before order** · **at provisioning** · **before first send** · **weekly**.

### Domains and registrar

| # | Item | Who | When | Source |
|---|---|---|---|---|
| 1 | Pick names on the `nairon` stem, not `naironai` (`getnairon.com`, `trynairon.com`, `naironhq.com`). No digits, no hyphen-heavy strings, no PM-vendor words | LE | before order | Microsoft names different-TLD-same-brand as an impersonation signal, learn.microsoft.com/en-us/defender-office-365/anti-phishing-policies-about, fetched 2026-09-17 |
| 2 | Never register `naironai.co`, `.io`, `.net`, `.us` (exact brand, different TLD) | LE | before order | same |
| 3 | Screen each candidate for a third-party trademark on the non-brand token | LE | before order | 15 U.S.C. 1125(d), law.cornell.edu/uscode/text/15/1125 |
| 4 | .com only. Not .co (Spamhaus +59 percent, and it reads as a .com typo), not .us (usTLD nexus is a continuing obligation with a cancellation path) | LE | before order | spamhaus.org Domain Reputation Update Oct 2024-Mar 2025; about.us/documents/policies/usTLD_Nexus_Requirements_Policy.pdf |
| 5 | Register all 33 at Cloudflare Registrar in one sitting, at cost, WHOIS redaction on (default), auto-renew on | LE | before order | developers.cloudflare.com/registrar/, 2026-04-24 |
| 6 | **Verify the ICANN registrant email immediately.** An unverified email puts the domain on hold and replaces nameservers with parking NS, killing MX, SPF, DKIM, DMARC and the redirect at once | LE | at provisioning | developers.cloudflare.com/registrar/, 2026-04-24 |
| 7 | Accept that no domain can be transferred out for 60 days from registration | LE | before order | ICANN Transfer Policy 3.7.5, icann.org/resources/pages/transfer-policy-2016-06-01-en |
| 8 | Register and start DNS resolution the same day, so the "New Domains" and "Newly Seen Domains" clocks run together | LE / IK | at provisioning | developers.cloudflare.com/cloudflare-one/policies/gateway/domain-categories/, fetched 2026-09-17 |
| 9 | Hold roughly a third of the fleet warm in reserve, never cold. A cold spare is 28 days from being usable | US | weekly | practitioner consensus, section 1.7 |

### Connecting the domains to InboxKit

| # | Item | Who | When | Source |
|---|---|---|---|---|
| 10 | **Use the Cloudflare API-key path, not nameserver delegation.** Create a scoped Cloudflare API token, Zone / DNS / Edit, limited to the 33 zones, and add it under Settings, Registrar Credentials, Cloudflare | LE | at provisioning | help.inboxkit.com/en/articles/65-dns-troubleshooting-guide, 2026-08-05; developers.cloudflare.com/fundamentals/api/get-started/create-token/ |
| 11 | Never point a domain's nameservers at InboxKit. It replaces the whole zone and has taken live Workspace mail down for a customer | LE | at provisioning | same InboxKit guide, verbatim incident |
| 12 | Never add naironai.com to InboxKit in any mode | LE | always | same |
| 13 | Never use the Global API Key. Scope to zones, DNS Edit only, and rotate after the build | LE | at provisioning | developers.cloudflare.com/fundamentals/api/get-started/create-token/ |

### DNS per sending domain

| # | Item | Who | When | Source |
|---|---|---|---|---|
| 14 | MX. Google `1 smtp.google.com`, single record. Microsoft `0 <tenant>.mail.protection.outlook.com`, TTL 3600 | IK | at provisioning | support.google.com/a/answer/174125; learn.microsoft.com create-dns-records-at-any-dns-hosting-provider |
| 15 | SPF, one record, one include. Google `v=spf1 include:_spf.google.com ~all`. Microsoft `v=spf1 include:spf.protection.outlook.com -all` | IK | at provisioning | support.google.com/a/answer/33786; learn.microsoft.com email-authentication-spf-configure, 2026-05-28 |
| 16 | Confirm exactly one SPF record per domain. Two means `permerror` and total SPF failure | US | before first send | RFC 7208 4.6.4; learn.microsoft.com SPF page |
| 17 | DKIM. Google `google._domainkey` at **2048**. Microsoft both `selector1` and `selector2._domainkey` CNAMEs, created at 2048 if possible (rotating later is two rounds of 96 hours) | IK | at provisioning | support.google.com/a/answer/174124; learn.microsoft.com email-authentication-dkim-configure, 2026-06-02 |
| 18 | On Google domains, confirm an admin clicked **Start authentication**. DKIM does nothing until then | IK / LE | before first send | support.google.com/a/answer/174124 |
| 19 | DMARC at `v=DMARC1; p=none; rua=...`. **Override InboxKit's default of `p=quarantine`** | IK / LE | at provisioning | inboxkit.com/resources/knowledge-base/dns-management, Aug 2026 |
| 20 | Do not publish `ruf` or `fo`. Neither Gmail nor Microsoft sends failure reports | IK | at provisioning | support.google.com/a/answer/10032169; learn.microsoft.com email-authentication-dmarc-configure |
| 21 | Enable **Cloudflare DMARC Management** on each zone. Free on all plans, and it avoids the `_report._dmarc` authorization problem entirely | LE | before first send | developers.cloudflare.com/dmarc-management/, 2026-05-05 |
| 22 | If a shared rua mailbox is used instead, publish 33 `<domain>._report._dmarc.naironai.com TXT "v=DMARC1;"` records or receivers **MUST** discard the URI | LE | before first send | RFC 7489 7.1; support.google.com/a/answer/10032472 |
| 23 | Move to `p=quarantine` after two weeks of clean reports | US | weekly | support.google.com/a/answer/10032473 (one week minimum at p=none) |
| 24 | No MTA-STS, no TLS-RPT, no BIMI on sending domains | n/a | n/a | section 3.8 |
| 25 | No PTR work. The IPs are Google's and Microsoft's | n/a | n/a | section 3.8 |
| 26 | No tracking CNAME, because tracking is off | n/a | n/a | section 3.7 |

### Redirect

| # | Item | Who | When | Source |
|---|---|---|---|---|
| 27 | Proxied A record on the apex to `192.0.2.1` (or Cloudflare's documented `192.0.2.0`), plus a proxied `www` | CF / LE | before first send | developers.cloudflare.com/dns/manage-dns-records/how-to/create-dns-records/ originless setups |
| 28 | One account-level Bulk Redirect list, 66 entries, 301 to `https://naironai.com/`. Free plan allows 15 rules, 5 lists, 10,000 redirects | CF / LE | before first send | developers.cloudflare.com/rules/url-forwarding/, 2026-08-14 |
| 29 | `curl -I` every apex and www after publishing. A grey-clouded record makes the rule silently not fire | US | before first send | same |
| 30 | Never leave a domain parked, blank, for sale, or NXDOMAIN | LE | always | Cloudflare categorizes parked domains under **Security risks**, developers.cloudflare.com/cloudflare-one/policies/gateway/domain-categories/ |
| 31 | Never proxy MX or any mail hostname. MX and TXT are always DNS-only and cannot be proxied | CF | always | developers.cloudflare.com/dns/proxy-status/ |

### Mailboxes

| # | Item | Who | When | Source |
|---|---|---|---|---|
| 32 | Real people only. `firstname@` or `firstname.lastname@`, matching a real human at Nairon | LE | before order | CAN-SPAM req. 1, ftc.gov CAN-SPAM compliance guide |
| 33 | No role addresses as senders. `info@`, `sales@`, `contact@` are shared-inbox complaint magnets, and `abuse@`/`postmaster@` are reserved by Google anyway | LE | before order | knowledge.workspace.google.com/admin/gmail/spam-and-abuse-policy-in-gmail |
| 34 | Subscribe a monitored address to `abuse@` and `postmaster@` on every sending domain. Google routes abuse reports there and monitors them | IK / LE | before first send | same |
| 35 | Display name = the real person's name. Never the recipient's name, never `Re:`-style threading tricks, never emoji | US / SL | before first send | support.google.com/mail/answer/81126 display-name guidelines |
| 36 | Signature: name, role, company, one link to naironai.com, and a **valid physical postal address** | LE | before first send | FTC CAN-SPAM guide req. 4 |
| 37 | Plain text. No logo, no banner, no image, no HTML template | US / SL | before first send | section 4.5 |
| 38 | An opt-out line. A reply instruction is legally sufficient; a link is not required | US | before first send | FTC guide reqs. 5 and 7 |
| 39 | Honour opt-outs within **10 business days**, keep the mechanism live 30 days, suppress globally across all 33 domains | US | weekly | FTC guide req. 7 |
| 40 | Per-account BCC to `crm@naironai.com` set through `fleet bcc --apply` | US | at provisioning | api.smartlead.ai/api-reference/email-accounts/update |
| 41 | No catch-all on any sending domain | IK | at provisioning | section 5.3 |
| 42 | Do not use a Google trial account or an M365 trial tenant. Trial caps are 500/day per Workspace user and 500 external recipients/day for a whole M365 tenant | LE | before order | support.google.com/a/answer/166852; techcommunity TERRL post |

### Smartlead configuration

| # | Item | Who | When | Source |
|---|---|---|---|---|
| 43 | Disable open tracking and click tracking. **Locked once the campaign starts sending** | SL / US | before first send | helpcenter.smartlead.ai/en/articles/276 |
| 44 | Plain-text mode on. Note it also strips the unsubscribe link, so the opt-out must live in the body copy | SL / US | before first send | helpcenter.smartlead.ai/en/articles/27 |
| 45 | High bounce rate auto-protection on, threshold 3 percent | SL / US | before first send | helpcenter.smartlead.ai/en/articles/274 |
| 46 | Domain-level rate limiting on | SL | before first send | helpcenter.smartlead.ai/en/articles/442 |
| 47 | Out-of-office: set Intelligent AI Lead Categorisation to ignore OOO, and enable re-activate after a delay. Otherwise OOO counts as a reply and stops the sequence | SL / US | before first send | helpcenter.smartlead.ai/en/articles/103 and /99 |
| 48 | Stop-on-reply only. Never stop on open or click | SL | before first send | helpcenter.smartlead.ai/en/articles/34 |
| 49 | Schedule: weekdays only, 08:00 to 11:00 in the **recipient's** timezone, randomised gaps | SL / US | before first send | section 6.5 |
| 50 | ESP matching on, but as a **preference only** — once the matched queue runs dry, Smartlead sends surplus non-matching mailboxes to the remaining leads anyway. The hard rule (Microsoft mailboxes write only to Microsoft-hosted recipients) is enforced by keeping Microsoft sender capacity below Microsoft-hosted lead inflow, checked weekly in per-account stats | SL / US | before first send, weekly | helpcenter.smartlead.ai/en/articles/72; corrected 2026-09-18, see Addendum |
| 51 | Warm-up stays on permanently at a low daily count. Never run InboxKit's paid warm-up alongside it | SL / US | always | api.smartlead.ai/guides/email-warmup |
| 52 | Verify every address before it enters a campaign | SL / US | weekly | helpcenter.smartlead.ai/en/articles/196 |

### naironai.com

| # | Item | Who | When | Source |
|---|---|---|---|---|
| 53 | Publish `v=spf1 include:_spf.google.com ~all`. **There is no SPF record today** | LE | before first send | measured 2026-09-17 |
| 54 | Enable DKIM at 2048 and click Start authentication. **No DKIM at any common selector today** | LE | before first send | measured 2026-09-17 |
| 55 | Add `rua=` to the existing `p=none` record so reports actually arrive | LE | before first send | measured 2026-09-17 |
| 56 | Ramp to `p=quarantine` then `p=reject; sp=reject` | LE | weekly | support.google.com/a/answer/10032473 |
| 57 | **Set the registrar transfer lock at GoDaddy.** Status is `ok` today, meaning unlocked | LE | before first send | measured 2026-09-17 |
| 58 | Never send cold email from naironai.com | LE | always | learn.microsoft.com outbound-spam-protection-about |

### Monitoring

| # | Item | Who | When | Source |
|---|---|---|---|---|
| 59 | Enrol all 33 domains in Google Postmaster Tools, and expect most to stay blank at our volume | LE / US | before first send | support.google.com/mail/answer/9981691 |
| 60 | Enrol all 33 DKIM domains in the **Yahoo Complaint Feedback Loop**. It is domain-based, and one verified reporting address covers all of them. It is the only real FBL available to us | LE | before first send | senders.yahooinc.com/complaint-feedback-loop/ |
| 61 | Do not attempt Microsoft SNDS or JMRP. Both are scoped to IP owners, and our IPs are Google's and Microsoft's | n/a | n/a | sendersupport.olc.protection.outlook.com |
| 62 | Weekly seed placement test per domain, Gmail plus a real M365 business tenant | US | weekly | section 8 |
| 63 | Weekly blocklist check on the **domains**: Spamhaus DBL, SURBL, URIBL. Ignore IP lists and ignore UCEPROTECT | US | weekly | spamhaus.org; uribl.com; surbl.org |
| 64 | Weekly read of Cloudflare DMARC Management across all 33 zones | US | weekly | developers.cloudflare.com/dmarc-management/ |
| 65 | Parse Smartlead bounce codes weekly for `421 4.7.28`, `550 5.7.708`, `550 5.7.515`, `550 5.7.233` | US | weekly | section 5.2 |

---
## (c) The evidence, section by section

## 1. Secondary sending domains

### 1.1 The uncomfortable part first: the industry body says do not do this

Before the naming patterns, the honest framing. M3AAWG's Sender Best Common Practices
v4.0 (August 2026), the industry standards body whose members include the mailbox
providers, argues against cousin domains directly:

> *"Organizations should avoid using cousin domains, also known as lookalike domains
> (domains that closely resemble their main brand domain), to mitigate the risk of phishing
> attacks and brand impersonation... Using cousin domains confuses end users and
> desensitizes them to be alert for phishing domains."*
>
> *"A cousin domain should not be used as a way to get mail delivered if the sender is
> having reputation issues with their main organizational domain. This is what spammers do
> and is viewed negatively by MBPs. Due to increased difficulty in validating ownership and
> legitimacy of cousin domains, MBPs do not recommend this practice. It is strongly
> recommended that an organization use a subdomain rather than a cousin domain when they
> need to differentiate parts of the business."*
>
> (https://www.m3aawg.org/sites/default/files/doc_files/m3aawg-sender-best-common-practices-aug-27-2026.pdf,
> **INDUSTRY-BODY BCP**)

That is the strongest-sourced statement in this entire document on the subject, and it
says the opposite of what every cold-email vendor says. It should be read and then weighed,
not ignored.

**The honest weighing.** M3AAWG's stated reasons are (a) it trains users to trust brand
variants, which helps real phishers, (b) it expands the typo-squat surface, and (c) it is
what spammers do when their main domain burns. Reasons (a) and (b) are real and are a cost
Nairon accepts. Reason (c) is the one that matters operationally, and the mitigation is
precise: **these domains must never be a way to escape a reputation problem on
naironai.com.** They exist because the brand domain must not carry cold-outbound
reputation at all, in either direction. The subdomain alternative M3AAWG recommends
(`outbound.naironai.com`) does not give that separation, because subdomain reputation rolls
up to the organizational domain for Google's bulk-sender counting
(*"we count all messages sent from the same primary domain"*,
https://support.google.com/mail/answer/14229414, fetched 2026-09-17) and because a burn on
a subdomain is a burn adjacent to the brand.

So: proceed, with the M3AAWG position recorded as a known cost, and with the discipline
that follows from it. Real registrant details, real people in the From line, a working
redirect, and permanent separation from the brand domain.

### 1.2 Naming patterns

**The practitioner-standard set** (**PRACTITIONER CONSENSUS**, uniform across sources).
Smartlead's own guide lists as best patterns *"yourbrand-mail.com, getyourbrand.com,
tryyourbrand.com, yourbrandhq.com, yourbrandteam.com, hello-yourbrand.com,
yourbrand-outreach.com"*, with the rules *"Keep your brand name in the domain"*,
*"Use common, trust-building prefixes/suffixes (get, try, hello, team, hq, mail)"*,
*"Avoid numbers and random strings"* (https://www.smartlead.ai/blog/secondary-domains,
fetched 2026-09-17).

**Is any pattern treated differently by filters? Not documented.** No provider or filtering
vendor publishes a rule keying on `get-`, `try-`, `-hq` or `-mail`. Anyone claiming
otherwise is reasoning from outcomes.

**One pattern is documented as risky, and it is the one people reach for first.**
Microsoft, **PROVIDER-PUBLISHED**:

> *"Impersonation protection looks for domains that are similar. For example, if your
> domain is contoso.com, we check for different top-level domains (`.com`, `.biz`, etc.),
> but also domains that are even slightly similar. For example, `contosososo.com` or
> `contoabcdef.com` might be seen as impersonation attempts of `contoso.com`."*
> (https://learn.microsoft.com/en-us/defender-office-365/anti-phishing-policies-about,
> fetched 2026-09-17)

**Exact brand plus a different TLD is Microsoft's own first example.** That rules out
`naironai.co`, `naironai.io`, `naironai.net`, `naironai.us` as a class. Smartlead reaches
the same conclusion for a different reason: *"reputation issues on the .io can splash back
to the .com"*.

**Recommended:** use the shorter `nairon` stem rather than `naironai`. `getnairon.com`,
`trynairon.com`, `usenairon.com`, `naironhq.com`, `naironteam.com`. It is further from
Microsoft's similarity examples, reads more naturally, and is shorter to type into a
browser.

| Pattern | Verdict | Basis |
|---|---|---|
| `getnairon.com`, `trynairon.com`, `usenairon.com`, `naironhq.com`, `naironteam.com` | Use | Practitioner consensus, no contrary provider evidence |
| `naironai.co` / `.io` / `.net` / `.us` | Avoid | **Provider-published**: Microsoft names different-TLD-same-brand as an impersonation signal |
| `naironai-mail.com`, `naironai-hq.com` | Caution | Closer to Microsoft's "slightly similar" examples than the short stem |
| `nairon123.com`, anything with digits | Avoid | Research data: numeric SLDs dominate the highest-abuse zones |
| Unbranded (`propflowops.com`) | Avoid | See 1.4 |
| `nairon` plus a PM vendor mark (yardi, appfolio, buildium, realpage) | Never | ACPA and UDRP exposure |

### 1.3 Trademark, and the risk that runs the other way

**Registering lookalikes of your own mark is safe, and the statute says why.** The
Anticybersquatting Consumer Protection Act, 15 U.S.C. 1125(d), requires two elements
conjunctively: *"(i) has a bad faith intent to profit from that mark... and (ii) registers,
traffics in, or uses a domain name that... is identical or confusingly similar to that
mark"* (https://www.law.cornell.edu/uscode/text/15/1125, fetched 2026-09-17). The first
enumerated good-faith factor is *"the trademark or other intellectual property rights of
the person, if any, in the domain name"*. Nairon cannot have bad-faith intent to profit
from its own mark, and the only party with standing is the mark owner.

UDRP is likewise complainant-initiated by a trademark holder
(https://www.icann.org/resources/pages/help/dndr/udrp-en, policy text updated 2024-02-21).
No third party holds rights in "nairon".

**The real exposure runs the other way: accidentally colliding with someone else's mark.**
Two concrete traps here. First, pairing "nairon" with a property-management vendor name
(Yardi, AppFolio, Buildium, RealPage, Entrata) is a live ACPA and UDRP target and would be
sending directly to that vendor's customers. Never. Second, generic unbranded two-word .com
names are far more likely to collide with an existing mark than `getnairon.com` is.

**Screen before ordering:** run the non-"nairon" token of each candidate through USPTO TESS
and reject anything that is itself a live mark in classes 9, 35 or 42.

### 1.4 The phishing-filter angle, correctly scoped

This is where the common advice is wrong in an important way.

**Microsoft's domain impersonation protection is recipient-scoped, not sender-scoped.**
**PROVIDER-PUBLISHED**: *"Domain impersonation protection prevents specific domains in the
sender's email address from being impersonated. For example, all domains that you own
(accepted domains) or specific custom domains (domains you own or partner domains)."* And:
*"By default, no sender domains are configured for impersonation protection, either in the
default policy or in custom policies."*
(https://learn.microsoft.com/en-us/defender-office-365/anti-phishing-policies-about,
fetched 2026-09-17)

**So a property-management firm's Defender tenant will not flag `getnairon.com`, because
that firm has no reason to have naironai.com on its protected list.** The scary version of
this risk is folklore. The real ones are four, all provider-published on the same page:

1. **We can flag ourselves.** Once naironai.com is an accepted domain in Nairon's own
   tenant and impersonation protection is on, inbound mail from the 33 sending domains into
   naironai.com mailboxes is a detection candidate. This hits warm-up loops, reply
   forwarding, and BCC traffic. Fix: add every sending domain to **Trusted senders and
   domains**, noting *"Trusted domain entries don't include subdomains of the specified
   domain"* and the 1,024-entry cap.
2. **Mailbox intelligence cannot save a cold sender.** *"domain impersonation protection
   doesn't work if the sender and recipient previously communicated via email. If the
   sender and recipient never communicated via email, the message can be identified as an
   impersonation attempt."* Cold email is definitionally the never-communicated case.
3. **Perfect authentication does not buy you out.** *"Impersonation can pass email
   authentication checks (SPF, DKIM, and DMARC) if the attacker created a lookalike domain
   and published valid DNS records. Despite passing authentication, the attacker is still
   impersonating a trusted domain."*
4. **Every cold email to an M365 recipient gets a first-contact banner.** *"The safety tip
   is shown to recipients in the following scenarios: The first time they get a message
   from a sender; They don't often get messages from the sender."* Text: *"You don't often
   get email from."* This is permanent and unavoidable. Note that spoof intelligence, the
   first-contact tip and unauthenticated-sender indicators apply to **all** M365 cloud
   mailboxes, while impersonation protection is Defender-only.

**Gmail's equivalent visual signal.** *"If you see a question mark next to the sender's
name, the message isn't authenticated."* (https://support.google.com/mail/answer/180707,
fetched 2026-09-17). Correct SPF and DKIM remove it. This is one of the few places where a
DNS record produces a visible human trust change.

**Chrome lookalike warnings cannot fire on a cold prospect.** Chromium:
*"Chrome only shows warnings on sites that the user has not used frequently. Further,
Chrome will only recommend sites that are either well-known (i.e. top) sites, or the user
has an established relationship."*
(https://chromium.googlesource.com/chromium/src/+/HEAD/docs/security/lookalikes/lookalike-domains.md,
fetched 2026-09-17). A prospect who has never visited naironai.com cannot get a "did you
mean" interstitial.

**Secure email gateways are the real gate, and they are not recipient-configured.**
Mimecast ships Impersonation Protect with, verbatim, *"Similar Internal Domain | Enabled"*,
*"Similarly Monitored External Domains | Enabled"* and *"Newly Observed Domain | Enabled |
This identifies whether the sender's domain has only been used to send traffic in the last
week"*, out of the box
(https://mimecastsupport.zendesk.com/hc/en-us/articles/34000790117011-Policies-Out-Of-the-Box-Settings,
fetched 2026-09-17). A brand-new domain writing to a Mimecast-protected firm accumulates
the newly-observed hit before content is scored. Default action is monitor for 30 days,
then hold.

### 1.5 Random or unrelated names are worse, and the data says why

The intuition that an unbranded name is "safer" is backwards. Interisle Consulting's
brand-string analysis (**RESEARCH-DATA**, https://interisle.substack.com/p/how-common-are-brand-strings-in-spam,
2026-03-26): *"In both spam domain sets, fewer than 1% of the domains that are reported to
us as associated with spam activity contain brands that we track. Many are auto generated
and often contain a word or words, e.g., delivery-xm12.tld, or they are algorithmically
composed, for example, mxdr123.tld, mxdr124.tld, etc."*

**Spam domains are overwhelmingly not brand-embedding; they are algorithmic.** The name
shape that most resembles a spam domain to a corpus-trained classifier is exactly the
random unbranded one. Add the human effect: a prospect who looks up `getnairon.com` lands
on Nairon; a prospect who looks up `propflow-ops.com` finds nothing. And the trademark risk
is higher, not lower.

### 1.6 TLD choice

**No mailbox provider publishes a TLD rule. Not documented.** Gmail's sender guidelines and
Microsoft's anti-spam documentation were both read in full on 2026-09-17; neither mentions
TLD, domain age, or website presence. Everything below is third-party abuse research.

**Spamhaus Domain Reputation Update, Oct 2024 to Mar 2025**
(https://content.spamhaus.org/c8987cda-030b-4f6f-a744-2d897e92ccd2.pdf, fetched
2026-09-17), top of the malicious-or-suspicious domain count with six-month change:

| TLD | Domains listed | Change |
|---|---|---|
| .com | 513,292 | -4% |
| .top | 316,433 | +50% |
| .cc | 148,868 | +66% |
| .vip | 115,032 | +66% |
| .xyz | 85,176 | -39% |
| .net | 57,410 | +40% |
| .co | 42,087 | **+59%** |
| .info | 22,116 | +6% |

Spamhaus's own commentary: *"`.cc` (#3) and `.co` (#9) continue to see a rise in
detections, with .cc up 66% and .co up 59%. Both remain attractive for abuse, with new
domains available for less than $3."*

**Read the table correctly.** .com is number one by absolute count because it is by far the
largest zone. Spamhaus weights rate by size precisely to separate volume from badness:
*"the bad reputation score is the fraction of bad domains weighted by the TLDs size"*
(https://www.spamhaus.org/faqs/reputation-statistics/, fetched 2026-09-17). By proportion,
the leaders are elsewhere: .xin at 82.16 percent, .qpon 71.12, .locker 68.42, .lgbt 54.03
(Stobbs analysis of Spamhaus data, https://www.iamstobbs.com/insights/an-updated-view-of-bad-tlds,
2025-06-05). **None of .com, .net, .co, .io, .us, .biz, .info or .xyz appears in that
top-20-by-proportion list.**

Interisle's Phishing Landscape 2026 (https://interisle.substack.com/p/phishing-landscape-2026-phishing,
2026-06-30): *"The ccTLD segment has best ratio of registered domains versus domains
reported for phishing, and as we've observed in each study period since 2021, the new gTLD
segment has the worst."* And the structural risk: *"Over time, criminals have cycled
through a pool of approximately 40 such gTLDs."* A cheap unrestricted TLD can go from clean
to badly abused in one quarter; Interisle documented .garden reaching *"nearly 1 in 5
domains registered were reported for phishing"* in a single reporting period.

**ICANN DAAR is retired.** *"The DAAR platform began in 2017 and was retired in September
2025."* (https://www.icann.org/octo-ssr/daar, fetched 2026-09-17). The successor is ICANN
Domain Metrica. Any 2026 playbook citing DAAR as current is stale.

**Verdict: .com for all 33.** Not .co, for two reasons: Spamhaus flags it by name as rising
and cheap, and a domain that reads as "almost .com" is the shape Microsoft describes when
it says *"we check for different top-level domains"*. Not .io, which reads as a dev-tools
TLD to a property manager. Not .us, for a hard policy reason, below. Never .xyz, .top, .cc,
.vip, .shop, .biz or .info.

**The .us blocker.** The usTLD Nexus Requirements Policy requires the registrant to be a US
person, a US entity, or a foreign entity *"that has a bona fide presence in the United
States"*, and *"It shall be a continuing requirement that all usTLD domain name Registrants
remain in compliance with Nexus."* Failure puts the name on a 30-day hold and then
*"the registration will be cancelled... The registration fee will not be refunded."*
(https://www.about.us/documents/policies/usTLD_Nexus_Requirements_Policy.pdf, fetched
2026-09-17). There is also a *"Certification that the listed name servers are located within
the United States"* clause, whose interaction with Cloudflare's anycast nameservers is
**not documented**. Thirty-three continuing compliance obligations with a cancellation path,
for zero upside over .com. Skip.

### 1.7 Domain age before first send

**No mailbox provider publishes an age rule. Not documented.** Anyone saying "Google
requires 30 days" is repeating folklore. One adjacent Microsoft fact is often garbled: the
first-contact safety tip is not stamped when *"The message was sent to a mailbox created
less than seven days ago"*, which is about the **recipient's** mailbox, not our domain.

**Four documented mechanisms that do key on age:**

| Window | Mechanism | Source |
|---|---|---|
| **24 hours** | Spamhaus ZRD: *"Newly registered or newly observed domains. These domains are included in this dataset for 24 hours; newly created domains are rarely used for legitimate purposes within 24 hours of registration"* | https://www.spamhaus.com/data/?dataset=low-reputation-resources, fetched 2026-09-17 |
| **1 week** | Mimecast "Newly Observed Domain", **enabled by default** | Mimecast out-of-box settings, fetched 2026-09-17 |
| **30 days** | Cloudflare Gateway: *"New Domains \| Domains registered within the past 30 days"* and *"Newly Seen Domains \| Domains that were resolved for the first time within the past 30 days"* | https://developers.cloudflare.com/cloudflare-one/policies/gateway/domain-categories/, fetched 2026-09-17 |
| Listed while young | URIBL `red` zone lists domains that are *"being monitored, very young (domain age via whois), or use whois privacy features"* | https://uribl.com/about.shtml, fetched 2026-09-17 |
| Scored while young | SURBL Fresh: *"Since younger domains are more likely to be abusive, this can be used as one of multiple factors"* | https://www.surbl.org/, fetched 2026-09-17 |

M3AAWG frames the underlying logic: *"While a new domain name is not inherently suspicious,
it may raise red flags if it is used to send a large volume of emails shortly after
registration."*

**Note the two Cloudflare clocks are different.** "New Domains" starts at registration,
"Newly Seen Domains" starts at first resolution. **Register and publish DNS on the same
day** so they run together rather than in sequence.

**Practitioner consensus is 14 to 28 days**, converging tightly: Smartlead *"2-4 weeks of
warmup before sending at volume"*; Salespipe *"14-21 days"*; ConnectSafely *"Two to three
weeks of gradual warming is the floor"*.

**Our sequencing**, which clears every documented boundary: register and publish DNS day 0,
redirect live day 0, InboxKit provisions days 1 to 3, warm-up only days 3 to 24, first cold
send around day 28. That is the ramp already in `13-email-capacity-ramp.md`. Label the 28
days as consensus plus margin, not as a provider requirement.

### 1.8 WHOIS privacy and registrar lock

**Does WHOIS privacy hurt deliverability? Not documented, in either direction.** No mailbox
provider mentions WHOIS at all.

**But two sources cut against privacy, and they deserve airtime.** M3AAWG:

> *"In particular, the publication of anonymous or proxy domain registration WHOIS data
> circumvents this process and abridges the philosophy of transparency. There is no
> compelling business case for the use of intentionally vague or inaccurate WHOIS data for
> entities that do not intend to abuse messaging networks."*
> (M3AAWG Sender BCP v4.0, section 3, August 2026)

And URIBL's `red` zone explicitly lists domains that *"use whois privacy features to protect
their identity"* (https://uribl.com/about.shtml, fetched 2026-09-17).

**The counterweight, and it is decisive.** Post-GDPR, redaction is the ICANN-mandated
baseline, not an opt-in product. Cloudflare: *"Cloudflare Registrar offers personal data
redaction on WHOIS for free, that meets current ICANN guidelines"*, and the redaction
*"removes most contact information categorized as personal data"*
(https://developers.cloudflare.com/registrar/account-options/whois-redaction/, 2026-04-24).
Essentially every gTLD domain registered since 2018 is redacted. A signal shared by the
entire modern namespace is not a differentiator. **The claim that privacy-shielded WHOIS
looks suspicious is folklore**; it would flag most of the internet.

**What still shows, and it is the field that matters:** *"The nameserver, domain lock
information, and date records for a domain are still available publicly... Registrant
state/province; Registrant country"*. **Creation date is public and cannot be hidden.**
That is exactly how Spamhaus ZRD, Cloudflare's New Domains, and every SEG know the domain's
age. Privacy does not buy anonymity from the systems that matter.

Cloudflare also provides the third-party contact path M3AAWG's transparency argument asks
for: *"registrars must have a method for third parties to reach the registrant without
revealing their identity. Cloudflare has a form available."*

**Decision: keep Cloudflare's default redaction, and put accurate, real company details
behind it.** Cloudflare warns *"Providing inaccurate information may result in domain
suspension"*, and the FTC lists *"using false information to register for multiple email
accounts or domain names"* among CAN-SPAM's **criminal** provisions. Real details, redacted
display.

**Registrar lock and the 60-day rules.** ICANN Transfer Policy
(https://www.icann.org/resources/pages/transfer-policy-2016-06-01-en, updated 2024-02-21):
a transfer may be denied when *"The transfer was requested within 60 days of the creation
date"* (3.7.5) or *"within 60 days... after being transferred"* (3.7.6), and **must** be
denied where a 60-day lock followed a Change of Registrant (3.8.5). Cloudflare restates it:
*"You have not changed your registrant name, organization, or email address in the last 60
days. Under ICANN rules, changes to these fields trigger a 60-day transfer lock."*

Practical: **register the 33 under the correct company details the first time.** Correcting
the registrant afterwards restarts a 60-day clock on each.

### 1.9 Buying at Cloudflare and bringing them to InboxKit: the conflict, and the resolution

This looked like the single biggest unresolved risk in the plan. It resolves cleanly.

**Cloudflare Registrar forbids third-party nameservers.** **PROVIDER-PUBLISHED**:
*"All domains acquired via Cloudflare Registrar use Cloudflare nameservers... **You will not
be able to change to another DNS provider's nameservers while using Cloudflare
Registrar.**"*
(https://developers.cloudflare.com/registrar/get-started/register-domain/, 2026-04-24)

**InboxKit's default onboarding asks for nameserver delegation**, which would be
incompatible: *"Copy the nameservers provided by InboxKit. Paste them into your registrar"*
(https://help.inboxkit.com/en/articles/7-getting-started-with-your-inboxkit-account,
2026-09-03).

**But InboxKit documents a second path built specifically for Cloudflare, and it is the one
we use.** From their own DNS troubleshooting guide:

> *"Way 2: Cloudflare-managed. Your domain's nameservers already point at Cloudflare.
> InboxKit does not need you to change anything, it connects via the Cloudflare API (once
> you add your Cloudflare API key under Settings > Registrar Credentials) and writes the
> required records into your existing Cloudflare zone automatically."*
>
> *"If your domain is Cloudflare-managed and something in InboxKit tells you to change
> nameservers, that instruction is wrong for your setup. You do not need to touch
> nameservers on a Cloudflare domain."*
>
> (https://help.inboxkit.com/en/articles/65-dns-troubleshooting-guide, 2026-08-05)

This also explains why: InboxKit runs on Cloudflare itself. *"InboxKit uses Cloudflare's API
to automate the entire DNS configuration process"*
(https://www.inboxkit.com/resources/knowledge-base/dns-management, updated Aug 2026), and
its nameserver-regeneration API returns Cloudflare nameservers such as
`anna.ns.cloudflare.com` (https://docs.inboxkit.com/regenerate-domain-nameservers-26511942e0,
fetched 2026-09-17).

**So the plan works, on one condition: we hand InboxKit a Cloudflare API token.** Scope it
properly. Cloudflare's docs: *"granting `Zone DNS Read` access to a zone `example.com` will
allow the token to read DNS records only for that specific zone. Any other zone will return
an error"*, and the **Edit Zone DNS** template grants `DNS Write` on Zone
(https://developers.cloudflare.com/fundamentals/api/get-started/create-token/, fetched
2026-09-17). **Create one token, permission Zone / DNS / Edit, resources limited to the 33
sending zones, never "all zones", never the Global API Key. naironai.com must not be in
scope.**

**The nameserver hazard is real and InboxKit publishes the incident.** Verbatim:

> *"Changing nameservers replaces the domain's entire DNS configuration, not just the
> InboxKit-related records. If a domain still has an active Google Workspace or Microsoft
> 365 mailbox on it and you (or a support instruction) point its nameservers at InboxKit,
> the existing mail setup's MX and authentication records get wiped out and that mailbox
> stops receiving mail immediately. This has happened: a customer had live Google Workspace
> email running on a domain, switched its nameservers to InboxKit's while trying to connect
> it, and their existing Workspace email stopped receiving mail the same day."*

**Rule: naironai.com is never added to InboxKit, in any mode.**

**Two more Cloudflare operational hazards for a 33-domain batch:**

1. **The ICANN registrant-email verification hold.** *"ICANN requires you to verify your
   registrant email address. If your email is unverified or if the verification has expired,
   ICANN places a hold on the domain and replaces your nameservers with parking server
   nameservers (NS)."* Across 33 domains sharing one registrant email, that is a
   simultaneous, silent, total outage of MX, SPF, DKIM, DMARC and the redirect. Verify
   immediately and diary the re-verification.
2. **The Registrar API is a partial beta.** *"Renewals are not yet available through the
   API. Transfers are not yet available through the API. Contact updates are not yet
   available through the API"*, and `POST /domain-check` is capped at 20 domains per request
   (https://developers.cloudflare.com/registrar/registrar-api/, fetched 2026-09-17). A
   33-domain batch is two API calls or dashboard clicking.

**Register directly at Cloudflare rather than registering elsewhere and transferring in.**
A transfer costs a 60-day wait plus up to 10 days of transfer time for no benefit.

**Cloudflare supported TLDs:** Cloudflare publishes only *"Cloudflare Registrar supports
over 400 top-level domains"* and names *".com, .org, .ai, .dev, .uk, and .io"*
(https://domains.cloudflare.com/tlds, fetched 2026-09-17). It does not publish per-TLD
prices because of registry contract terms. .com is certain; verify anything else in the
dashboard.

### 1.10 How many to hold in reserve, and rotation and retirement

**Everything in this subsection is PRACTITIONER CONSENSUS.** No provider publishes any of
it, and no research data exists.

**Sizing.** Smartlead: *"The standard formula is 6-8 domains per 1,000 emails/day. Each
domain supports 2-3 mailboxes sending 50 emails/day maximum."* Mailflow Authority uses a
tighter band: *"20-30 cold sends per mailbox per day [is] the sustainable band; treat 50 as
the [ceiling] for mature, fully warmed mailboxes."*

**Our 33 domains at 4 mailboxes and 10 sends each is materially more conservative than the
consensus formula**, which is the safe direction. It also front-loads the reserve pool.

**Reserve ratio.** Smartlead: *"Always purchase 20-30% more than your active need so you
have warmed domains ready to rotate in when active ones need rest."* The plan's 30 spare
mailboxes sits at the top of that band.

**The reserve must be warm, not merely registered.** A cold spare is 28 days from being
usable (section 1.7). Spares stay on low-volume warm-up continuously so they can absorb
production volume the day they are needed. A cold spare is a purchase order, not a reserve.

**The honest counterpoint to the whole strategy**, and it belongs on the wall:

> *"aliases and secondary domains do not eliminate deliverability risk. They distribute it.
> If your cold email practices generate spam complaints, low engagement, and high bounce
> rates, those signals accumulate on your alias domains too. You are not avoiding the
> problem. You are multiplying the number of domains that have the problem."*
> (https://connectsafely.ai/articles/email-alias-cold-outreach-deliverability-guide-2026,
> 2026-05-21)

Thirty-three domains multiply a good sending practice and a bad one equally, and they make
damage harder to see because no single domain's numbers look catastrophic.

**Rotation has a documented name when it goes too far.** Spamhaus, under Snowshoe spamming:
*"This is a technique that uses many domains and IP addresses, which change frequently.
Legitimate bulk email builds a reputation over time on durable, long-term domains and IP
addresses."* (https://www.spamhaus.org/blocklists/domain-blocklist/, fetched 2026-09-17).
**Thirty-three stable domains is defensible. Replacing them on a 90-day cycle is the
signature Spamhaus names.** Rotate mailboxes within a domain, rest domains, replace only
what actually fails.

**Retirement sequence** (Icemail 2026-07-14, Allston Labs 2026-06-04, in agreement): stop
sending, check blocklists and file delisting requests, rest 2 to 4 weeks with no sending,
attempt re-warm-up at low volume, and if reputation does not recover, retire permanently.
Allston Labs: *"Bad reputation in Postmaster for 2+ weeks despite reduced volume, sub-30%
inbox placement in seed tests, opens stuck below 10%. At that point, $12 for a new domain
beats months of trying to rehabilitate the old one."*

**What to do with a retired domain.** Keep the registration, keep the 301 live, and switch
MX to Cloudflare Email Routing (free forwarding on all plans,
https://developers.cloudflare.com/email-routing/, 2026-06-09) so late replies still reach a
monitored inbox. Both sources say park for 90 days minimum: *"You may have outstanding
threads with replies routing to it."* Letting it lapse means someone else can register it
and inherit our reply traffic, and an abandoned domain moves from Cloudflare's "Redirect"
category to "Unreachable".

**Does moving mailboxes to a new domain preserve anything? Not documented, but the
mechanism is clear.** Domain reputation does not transfer; a new domain starts at zero,
which is the entire point of the architecture. **IP reputation does transfer**, because the
outbound IPs are Google's and Microsoft's shared pools and do not change: Google,
*"A shared IP address is an IP address used by more than one email sender. The activity of
any senders using a shared IP address affects the reputation of all senders for that shared
IP address."* The tenant, the list, the copy and the Smartlead account also follow. **If the
root cause was list quality or copy, rotating domains buys weeks, not a fix.**

**One thing that must be global, not per-domain: the suppression list.** A prospect rotated
onto a second Nairon domain and contacted twice is both a complaint generator and a
credibility disaster. Smartlead's global block list and unsubscribe list do this across the
whole account; keep them switched on at every import.

---
## 2. Redirecting the sending domain to the main site

### 2.1 Why it matters, and the evidence is better than the folklore suggests

The usual justification ("it looks legit") is weak. The real evidence is three specific,
citable mechanisms.

**Mechanism 1, and it is provider-published.** Microsoft routes mail through a
different, worse IP pool if the sending domain has no A record:

> *"Messages where the source email domain has no A record and no MX record defined
> in public DNS are always routed through the high-risk delivery pool, regardless of
> their spam or sending limit disposition."*
> (https://learn.microsoft.com/en-us/defender-office-365/outbound-spam-high-risk-delivery-pool-about,
> fetched 2026-09-17, **PROVIDER-PUBLISHED**)

And the high-risk pool is exactly what it sounds like:

> *"The possibility that IP addresses in the high-risk delivery pool are placed on IP
> blocklists remains, but this behavior is by design. Delivery to the intended
> recipients isn't guaranteed, because many email organizations don't accept messages
> from the high risk delivery pool."* (same page)

This applies to the 13 Microsoft 365 domains directly. An A record on the apex is not
cosmetic for them; it decides which Microsoft outbound pool their mail leaves from.

**Mechanism 2, industry standard body.** M3AAWG's Sender Best Common Practices v4.0
(August 2026) says both halves plainly:

> *"It is a best practice for any domain found in the 5321 or 5322.From address to have
> an MX record."*
> *"Some receivers will not deliver email on behalf of a sending domain if there is not
> a valid A record in place for that domain."*
> *"Additionally, all domains and subdomains contained in an email (headers and message
> body; i.e., the click-tracking domain) when entered into a browser should land on the
> domain owner's organizational domain or anti-abuse landing page for transparency."*
> (https://www.m3aawg.org/sites/default/files/doc_files/m3aawg-sender-best-common-practices-aug-27-2026.pdf,
> version 4.0, August 2026, **INDUSTRY-BODY BCP**)

That third sentence is the closest thing to an authoritative statement of the rule we
are applying: every hostname that appears anywhere in the message, including the
tracking domain, should resolve in a browser to the organization's real site.

**Mechanism 3, the human.** A property-management operator who gets an email from
`try-nairon.com` and types it into a browser must land on Nairon. Nothing else is
needed, and nothing less is defensible.

**What is not documented:** no mailbox provider publishes a rule that a sending domain
must serve a website, and none publishes that a redirect improves placement. Anyone who
says Gmail scores the redirect is stating folklore. The A record is the part with
provider-published weight; the redirect is what makes the A record point somewhere
honest.

### 2.2 The right way to do it on Cloudflare

All 33 domains are registered at Cloudflare Registrar, so the zone is already on
Cloudflare and no extra hosting is needed.

1. **A record on the apex, proxied.** `A @ 192.0.2.1` with the orange cloud on.
   `192.0.2.1` is the RFC 5737 TEST-NET-1 documentation address; it is never routed, and
   the proxy means no request ever reaches it. Cloudflare's redirect products only fire
   on hostnames with a proxied DNS record, which is the single most common reason a
   redirect rule silently does nothing
   (https://developers.cloudflare.com/rules/url-forwarding/, fetched 2026-09-17).
2. **Same for `www`**, either a second proxied A record or a proxied CNAME to the apex.
3. **One Single Redirect rule per zone**, wildcard source `*<domain>/*`, target
   `https://naironai.com/`, status **301**, preserve query string off.
   Free plan gives **10 Single Redirect rules per zone**, so one or two per domain is
   nowhere near the ceiling (https://developers.cloudflare.com/rules/url-forwarding/,
   fetched 2026-09-17).
4. **Or, for 33 domains at once, use Bulk Redirects.** They live at the account level and
   apply across zones: Free plan allows **15 Bulk Redirect Rules, 5 Lists, and 10,000 URL
   redirects across lists** (same page). One list with 66 entries (apex plus www for each
   domain) and one rule covers the whole fleet and is the lower-maintenance option.
5. **301, not 302.** 301 is permanent and is what a reputation crawler and a human both
   expect. A 302 says the destination is temporary. Neither is provider-scored;
   **PRACTITIONER CONSENSUS**, and the cost of choosing right is zero.
6. **Both apex and www.** Recipients type both. Leaving `www` dead produces a browser
   error on a domain we are asking someone to trust.
7. **Target the homepage.** `https://naironai.com/` is right. A dedicated page is only
   worth building if the copy references one. M3AAWG's wording is "the domain owner's
   organizational domain or anti-abuse landing page", so the homepage satisfies it.

**This is the same thing the sequencer vendors do.** Smartlead's SmartSenders FAQ
describes its own managed sending domains as *"We redirect domains ... Cloudflare page
rules and add ... A record to activate the redirection"*
(https://helpcenter.smartlead.ai/en/articles/256-smartsenders-faqs-and-troubleshooting-everything-you-need-to-know,
as returned by search index 2026-09-17; a direct fetch of the same page the same day
returned a shorter revision without this line, so treat it as indicative rather than
quotable-in-court). Page Rules are Cloudflare's deprecated product; Redirect Rules are
the current one. Use Redirect Rules.

### 2.3 What not to do

| Do not | Why |
|---|---|
| Leave the domain with no A record | Microsoft routes it through the high-risk delivery pool, by published policy (2.1) |
| Leave it on a registrar parking page with ads | Categorization services classify the domain as parking, and a human sees ads instead of a company |
| Use a "this domain is for sale" page | Same, worse: it reads as a domain flipper |
| Serve a blank page or a 404 | Nothing to categorize and nothing for a human; strictly worse than a redirect |
| Redirect to a third party (a Calendly, a LinkedIn page, an affiliate link) | The hostname in the message no longer resolves to the sender's own organization, which is the exact transparency property M3AAWG asks for |
| Clone the naironai.com site onto each domain | 33 near-identical sites is a duplicate-content and lookalike pattern, and it is more work than a redirect for no gain |

### 2.4 Does the redirect break anything?

**No.** DNS record types are independent of each other. MX routes mail, A and CNAME
answer web lookups, TXT carries SPF, DKIM and DMARC and the provider verification
strings. A proxied A record plus a redirect rule touches only HTTP. Mail flow and
domain verification are unaffected.

Two real caveats:

- **Do not proxy the MX host or put the mail hostnames behind the orange cloud.**
  Cloudflare's proxy is HTTP-only; MX records cannot be proxied at all, and the apex A
  record being proxied does not change MX resolution. The failure mode to avoid is
  someone "turning on the orange cloud for everything" during setup.
- **The tracking CNAME must not be proxied.** `smart.<domain>` is a CNAME to Smartlead's
  tracking host; proxying it puts Cloudflare in the path of open and click tracking and
  breaks certificate expectations. Leave it grey-clouded (DNS only). This is moot if
  tracking is off, which is the recommendation in section 3.7.
## 3. DNS on each sending domain

InboxKit writes almost all of this. The value of this section is knowing what *should*
appear so we can verify it, and knowing the three things InboxKit's defaults get wrong
for us.

### 3.1 MX

| Substrate | Record | Source |
|---|---|---|
| Google Workspace | `MX @ 1 smtp.google.com` (single record; remove all others) | https://support.google.com/a/answer/174125, fetched 2026-09-17, **PROVIDER-PUBLISHED** |
| Microsoft 365 | `MX @ 0 <tenant-key>.mail.protection.outlook.com`, TTL 3600 | https://learn.microsoft.com/en-us/microsoft-365/admin/get-help-with-domains/create-dns-records-at-any-dns-hosting-provider, fetched 2026-09-17, **PROVIDER-PUBLISHED** |

Google's verbatim wording: *"The Google Workspace MX record value is `smtp.google.com`"*,
priority `1`, and *"Remove any other MX records. Your email might not work correctly if
you keep old or incorrect MX records."* The old five-record `ASPMX.L.GOOGLE.COM` set is
widely reported to remain supported, but that sentence could not be found on Google's
live page on 2026-09-17, so treat continued support of the legacy set as **practitioner
consensus**. For 33 brand-new domains it does not matter: use the single record.

The M365 MX target is per-tenant and unguessable. With one tenant per domain, each of the
13 Microsoft domains has a different MX value. Microsoft also publishes
*"Exchange Online only supports TTL values less than 6 hours (21,600 seconds)."*

**Every sending domain must have an MX record.** Two reasons, both cited: M3AAWG says
*"It is a best practice for any domain found in the 5321 or 5322.From address to have an
MX record"*, and Microsoft routes mail from a domain with no A and no MX through the
high-risk delivery pool (section 2.1). MX also carries the replies, which is the point.

### 3.2 SPF

**One record, one include, and nothing else.**

| Substrate | Record | Source |
|---|---|---|
| Google Workspace | `v=spf1 include:_spf.google.com ~all` | https://support.google.com/a/answer/33786, fetched 2026-09-17, **PROVIDER-PUBLISHED** |
| Microsoft 365 | `v=spf1 include:spf.protection.outlook.com -all` | https://learn.microsoft.com/en-us/defender-office-365/email-authentication-spf-configure, updated 2026-05-28, **PROVIDER-PUBLISHED** |

**The 10-lookup limit is RFC-mandated, not a guideline.** RFC 7208 section 4.6.4
(April 2014): *"SPF implementations MUST limit the total number of those terms to 10
during SPF evaluation... If this limit is exceeded, the implementation MUST return
'permerror'."* The terms that count are `include`, `a`, `mx`, `ptr`, `exists` and
`redirect`; `ip4`, `ip6` and `all` are free. There is also a **void-lookup limit of two**
(SHOULD, not MUST) in the same section.

Microsoft states the practical trap verbatim: *"having fewer than 10 `include:`
statements doesn't guarantee fewer than 10 DNS lookups"*, and *"Multiple SPF TXT records
for the same domain or subdomain cause SPF to return `permerror`."*

With a single provider include we are at roughly 3 to 4 lookups. **We will never hit the
limit on a sending domain as long as nobody adds a second include.** The risk lives on
naironai.com, not here.

**`-all` vs `~all`: the two providers disagree, on their own current pages.**

- Google: *"The ~all tag tells receiving servers to mark messages as spam if they're from
  servers that aren't listed in the SPF record. Google recommends you use ~all in your SPF
  record."* (support.google.com/a/answer/33786, fetched 2026-09-17)
- Microsoft: *"For Microsoft 365 domains, we recommend `-all` (hard fail) because we also
  recommend DKIM and DMARC for the domain."* Plus the load-bearing reason: *"DMARC treats
  `-all` (hard fail) and `~all` (soft fail) as SPF failures. But the DMARC policy is
  effectively ignored for SPF `~all` failures if the messages don't also contain DKIM
  signatures."* (learn.microsoft.com SPF page, updated 2026-05-28)

**Our call: follow each provider's own recommendation.** `~all` on the Google domains,
`-all` on the Microsoft domains. Nobody publishes evidence of a placement difference,
both mails will be DKIM-signed anyway, and matching the provider's guidance is the
defensible default. This is one of the rows to check on InboxKit's output: their own
published SPF example is `v=spf1 include:_spf.google.com ~all`, so the Google side is
right by default; verify the Microsoft side.

**Alignment: one leg is enough.** RFC 7489 section 6.6.2: *"If one or more of the
Authenticated Identifiers align with the RFC5322.From domain, the message is considered
to pass the DMARC mechanism check."* Google and Microsoft both restate this. In our
architecture Smartlead authenticates as the mailbox over SMTP, so the envelope sender and
the From domain are the same domain and the provider DKIM-signs with `d=<sending
domain>`. **Both legs align naturally.** That is a much more forgiving position than a
relay-based ESP, and it is the reason our authentication should simply work.

### 3.3 DKIM

**RFC 8301 section 3.2 (January 2018), which updates RFC 6376:** *"Signers MUST use RSA
keys of at least 1024 bits for all keys. Signers SHOULD use RSA keys of at least 2048
bits... Verifiers MUST NOT consider signatures using RSA keys of less than 1024 bits as
valid signatures."* Google's sender guidelines restate the floor: *"Sending to personal
Gmail accounts requires a DKIM key of 1024 bits or longer. For security reasons, we
recommend using a 2048-bit key."*

| Substrate | Record | Notes |
|---|---|---|
| Google Workspace | `google._domainkey` TXT, 2048-bit | The Admin console offers 1024 or 2048; which is preselected is **not documented**. DKIM does nothing until an admin clicks **Start authentication**. Google also warns you must *"wait 24-72 hours"* after turning on Gmail before the key can be generated. (https://support.google.com/a/answer/174124, fetched 2026-09-17) |
| Microsoft 365 | `selector1._domainkey` and `selector2._domainkey`, both **CNAME**, never TXT | Both are required: *"Microsoft 365 requires both selector CNAME records. `selector2` is used during key rotation. Without it, you can't rotate DKIM keys."* Target format changed in May 2025 and includes a tenant-assigned partition character that *"isn't configurable"*. TTL 3600 minimum; low TTLs are blamed for intermittent `dkim=temperror`. (https://learn.microsoft.com/en-us/defender-office-365/email-authentication-dkim-configure, updated 2026-06-02) |

**The Microsoft 2048 trap, and it is a real schedule item.** M365's default key size is
1024 (`New-DkimSigningConfig` documents `1024 (default), 2048`). Rotating an existing
domain to 2048 takes **two rotations at 96 hours each**, because *"the update applies only
to the next active selector during the first key rotation"* and *"It takes four days (96
hours) for the new private key to start signing messages."* Roughly 8 days per domain.

**The fix is to create the config at 2048 in the first place**, with
`New-DkimSigningConfig ... -KeySize 2048`, before enabling. That is an InboxKit
provisioning question, and it is on the pilot list. If InboxKit cannot do it, 1024 still
satisfies RFC 8301's MUST and Google's stated minimum; do not delay launch for it.

Alignment mode: `adkim` and `aspf` both default to relaxed (`r`) per RFC 7489 section 6.3.
Our From domain and DKIM `d=` are the same FQDN, so strict would pass too. Leave relaxed.

### 3.4 DMARC

**Status of the standard, stated correctly:** RFC 7489 (March 2015) is **Informational**,
not Standards Track. DMARCbis is at `draft-ietf-dmarc-dmarcbis-41`, IESG state "RFC Ed
Queue", RFC Editor state "AUTH48"
(https://datatracker.ietf.org/doc/draft-ietf-dmarc-dmarcbis/, fetched 2026-09-17). **It is
not yet an RFC.** RFC 9788 is unrelated (S/MIME header protection). So cite RFC 7489 and
keep using `pct`, which DMARCbis will eventually remove.

**Launch record on every sending domain:**

```
_dmarc  TXT  "v=DMARC1; p=none; rua=mailto:<reporting address>"
```

**Do not publish `ruf` or `fo`.** Both providers that matter refuse to send failure
reports:
- Google: *"ruf | (Not supported) Gmail doesn't support the ruf tag, which is used to send
  failure reports."* (https://support.google.com/a/answer/10032169, fetched 2026-09-17)
- Microsoft: *"Microsoft 365 doesn't send DMARC Forensic reports (also known as DMARC
  Failure reports), even if a valid `ruf=mailto:` address exists."*
  (https://learn.microsoft.com/en-us/defender-office-365/email-authentication-dmarc-configure,
  fetched 2026-09-17)

**Progression, and what is actually published:**

- Google publishes a number: *"Start with a policy set to none (no enforcement for 100% of
  messages) for one week"*, then *"After monitoring DMARC reports for at least a week and
  seeing no issues with your outgoing email, move to a quarantine policy for a small
  percentage of messages"*, then raise `pct`. It also publishes a prerequisite:
  *"Set up DKIM and SPF at least 48 hours before setting up DMARC."*
  (https://support.google.com/a/answer/10032473, fetched 2026-09-17)
- Microsoft publishes the ladder but **no number**: *"After enough time monitoring the
  effects of `p=none`, you can increase the DMARC policy to `p=quarantine`."* Its ordering
  advice is to start with low-volume domains and save the parent domain for last.

Any "30 days at p=none" figure is **practitioner consensus**, not a provider rule.

**Our progression.** `p=none` from provisioning. Move to `p=quarantine` once two weeks of
reports show 100 percent aligned pass and nothing unexpected is sending. `p=reject` is
optional on a sending domain and mandatory on naironai.com.

**One honest note on first principles.** The whole none-to-quarantine-to-reject ramp
exists to discover legitimate senders you did not know about before you start blocking
them. A brand-new domain with exactly one sender has none to discover. Going straight to
`p=reject` on these domains is defensible, but it is **not what either provider
publishes**, so it is our call, not documented guidance. The reason to still ramp is
different and better: `p=none` with reporting is how we *verify* that InboxKit's DNS is
actually correct, and it is the only free per-domain telemetry we will have (section 3.5).

**Note what InboxKit does by default, because it differs.** InboxKit's own knowledge base
says *"InboxKit sets `p=quarantine` by default for email domains"*, immediately after
recommending *"Start with `p=none` for monitoring"*
(https://www.inboxkit.com/resources/knowledge-base/dns-management, updated Aug 2026). A
quarantine policy on day one, before any report has been read, quarantines our own mail if
anything is misaligned. **Ask InboxKit to set `p=none` at provisioning, or change it
ourselves in the Cloudflare zone.**

### 3.5 The shared rua mailbox, and the trap that kills it silently

**This is the single most missed step in a multi-domain build.** RFC 7489 section 7.1
requires the report receiver to authorize cross-domain reporting:

> *"When a Mail Receiver discovers a DMARC policy in the DNS, and the Organizational
> Domain at which that record was discovered is not identical to the Organizational Domain
> of the host part of the authority component of a [URI] specified in the 'rua' or 'ruf'
> tag..."* then the receiver queries
> `<policy domain>._report._dmarc.<destination domain>` for a TXT record starting
> `v=DMARC1`. And: *"Where the above algorithm fails to confirm that the external
> reporting was authorized by the Report Receiver, the URI MUST be ignored by the Mail
> Receiver generating the report."*

Google confirms it in plain language: *"If the email address has a different domain than
the domain where your DMARC record is hosted, you must add a DNS record at the other
domain."* (https://support.google.com/a/answer/10032472, fetched 2026-09-17)

**So if all 33 domains point `rua` at `dmarc@naironai.com`, we must publish 33 TXT
records in the naironai.com zone**, of the form:

```
sender01.com._report._dmarc.naironai.com  TXT  "v=DMARC1;"
```

Miss them and conformant receivers discard the URI. No error, no bounce, just zero
reports arriving forever while the DMARC record looks perfectly healthy.

**The better answer: Cloudflare DMARC Management, which sidesteps this entirely.**

- *"Cloudflare DMARC Management helps you track every source that is sending emails from
  your domain and review DMARC reports for each source"*, and it is *"available to all
  Cloudflare customers with Cloudflare DNS"*, marked "Available on all plans"
  (https://developers.cloudflare.com/dmarc-management/, last updated 2026-05-05).
- The mechanism: *"If a DMARC record is found in your zone, Cloudflare will add another
  `rua` entry to it... This additional entry uses a Cloudflare email address so that
  Cloudflare can receive and process DMARC reports on your behalf."*
  (https://developers.cloudflare.com/dmarc-management/enable/, 2026-09-17). Because the
  address is Cloudflare's own and provisioned per zone, there is no cross-domain
  authorization to publish.
- GA and price: *"Once your domain is on Cloudflare, DMARC Management is available
  immediately with no additional configuration or cost required."*
  (https://blog.cloudflare.com/dmarc-management-ga/, 2026-06-16)
- It now also audits the records themselves: SPF (*"Multiple records, lookup limits,
  permissive +all, missing mechanisms"*), DKIM, DMARC and BIMI, plus an SPF lookup counter
  (same GA post).
- Limits: **apex domains only**, and enablement is per zone. Whether a bulk enable exists
  across 33 zones is **not documented**; budget for 33 clicks or an API script. There is a
  per-zone `GET /dmarc-reports` API
  (https://developers.cloudflare.com/api/resources/email_auth/subresources/dmarc_reports/methods/get/,
  fetched 2026-09-17).

**This is the reason the domains must live in our own Cloudflare account, not
InboxKit's.** DMARC Management requires the zone to be on our Cloudflare DNS.

**The other free options, with their published caps:**

| Tool | Free domain limit | Other free-tier limits | Verdict at 33 domains |
|---|---|---|---|
| **Cloudflare DMARC Management** | none published | none published | **Use this** |
| dmarcian Personal | **2** | 1,250 msgs/month; *"Non-business domains"* only, audited and expired if business | Unusable |
| Postmark free DMARC | not documented | top 10 sources, 5 IPs each, **7 days** retention, email only | Weak but free; possible second opinion |
| URIports | **no free tier**, 1-month trial only | Stone plan ~$30/mo for 25 domains, +$12/mo per 10 | Cheapest credible paid multi-domain option |
| Valimail Monitor | not documented | not documented | Unknown; do not rely on it |
| EasyDMARC Free | **1** | 1,000 emails/month, 14 days history | Unusable |

(All fetched 2026-09-17 from each vendor's own pricing page.)

**Report volume warning, provider-published.** Google: *"Every mail server you send email
to will send you a daily report. You can receive many reports every day."* Microsoft:
*"use a specific mailbox or Microsoft 365 Group to receive the DMARC reports (don't
deliver the reports to a user's mailbox)."* Across 33 domains this is not something a
human reads raw.

### 3.6 TTL

Microsoft publishes 3600 seconds as the minimum for SPF and DKIM and blames low TTLs for
intermittent `dkim=temperror`. InboxKit says it *"sets TTL values between 300-3600
seconds"* automatically. Google publishes no SPF TTL guidance. **Not a decision we need to
make**, just a value to sanity-check at 3600 once records are live.

### 3.7 Custom tracking domain, and whether to track at all

**How it works here.** Smartlead's own InboxKit article: *"For InboxKit mailboxes, custom
tracking is pre-configured, you'll just need to verify your domain to start using it...
For InboxKit, use the format: `open.domainname.com`"*
(https://helpcenter.smartlead.ai/en/articles/419-google-and-outlook-mailboxes-by-inboxkit-full-admin-access-to-google-and-outlook,
fetched 2026-09-17, **first-party**). The CNAME target is not published in that article; a
Smartlead SmartSenders FAQ fragment gives `open.sleadtrack.com` as the generic target but
could not be confirmed on a direct fetch, so read the value out of the Smartlead UI at
setup.

**Should we track? The honest evidence is thinner than the folklore.**

What Google actually publishes:
- *"Google doesn't track open rates."*
- *"Google can't verify the accuracy of open rates reported by third parties."*
- *"Low open rates aren't necessarily an accurate indicator of deliverability or spam
  classification issues."*
- *"Web links in the message body should be visible and easy to understand. Recipients
  should know what to expect when they click a link."*
- *"Don't use HTML and CSS to hide content in your messages."*
- *"Regularly check the status of any domains that are linked to yours"* with Safe Browsing.
- Postmaster Tools docs: *"Some types of message content, such as Internet links, increase
  the possibility of messages being treated as spam."*
(All https://support.google.com/mail/answer/81126 and /14668346, fetched 2026-09-17.)

**No provider anywhere states that a tracking pixel or a link redirector causes spam
classification.** That claim is **folklore**. What is documented is that linked domains are
evaluated, and that links raise risk generally.

The strongest real evidence is about *shared* redirectors, not branded ones: Postmark
documented Gmail blocking messages containing `bit.ly` links with the bounce text *"Our
system has detected that this message is suspicious due to the nature of the content
and/or the links within"*, resolving when the shortener was removed
(https://postmarkapp.com/blog/url-shorteners-hurt-gmail-deliverability-quite-a-bit,
2021-07-28, **vendor incident report**).

**Our decision, and it is already the ramp plan's decision: no open tracking, no click
tracking.** The reasoning that survives scrutiny:

1. Google says it does not track opens and that open rates are not a reliable
   deliverability signal. We would be trading a genuinely plain-text message for a number
   the receiver tells us is unreliable.
2. Click tracking adds 33 brand-new hostnames, each with zero reputation, each inserting a
   redirect hop into a message, on a domain Google says it evaluates.
3. **If the email has no links, the question disappears entirely.** Plain-text cold email
   with a reply-to call to action needs no tracking domain, no pixel, no redirect, no
   certificate and one fewer reputation surface per domain. Reply rate is the metric that
   matters and it is measured in Smartlead's master inbox regardless.

**Smartlead mechanics to know.** Tracking is set per campaign and **locked once the
campaign starts sending**: *"The tracking setting is locked once the campaign starts
sending"* and *"after launch, these tracking settings cannot be edited"*
(https://helpcenter.smartlead.ai/en/articles/276-how-to-enable-open-rate-tracking-in-smartlead,
fetched 2026-09-17). The API field is `track_settings` with
`DONT_TRACK_EMAIL_OPEN` / `DONT_TRACK_LINK_CLICK` / `DONT_TRACK_REPLY_TO_AN_EMAIL`
(https://api.smartlead.ai/api-reference/campaigns/update-settings, fetched 2026-09-17).
Get it right before launch; there is no second chance per campaign.

### 3.8 MTA-STS, TLS-RPT, BIMI, reverse DNS: what to skip and why

**MTA-STS (RFC 8461) and TLS-RPT (RFC 8460): skip on all 33 sending domains.**

These are **receiver-side** policies. MTA-STS declares how other people's servers must
connect *to you*. It does nothing for our outbound. And both providers already honour
recipients' MTA-STS on our behalf:

- Google: *"Gmail messages from your domain comply with MTA-STS when sent to external
  servers with an MTA-STS policy in enforced mode."*
  (https://support.google.com/a/answer/9261504, fetched 2026-09-17)
- Microsoft: *"All messages sent outbound from Exchange Online to MTA-STS-protected
  recipients are validated with the TLS enforcement and certificate-validity checks defined
  by the MTA-STS standard. There's nothing administrators need to do to apply it."*
  (https://learn.microsoft.com/en-us/exchange/security-and-compliance/enhance-mail-flow-using-strict-transport-security,
  fetched 2026-09-17)

Neither provider requires MTA-STS from senders. Deploying it on 33 domains would mean 33
`mta-sts.<domain>` hostnames, 33 HTTPS certificates to keep alive, and 33 policy files;
Microsoft states plainly it will not host them: *"MTA-STS policy files aren't something
that Exchange Online can host on behalf of customers."* A lapsed certificate on an
enforce-mode policy breaks *inbound* mail, which is where our replies arrive. **The
failure mode is worse than the benefit.** Skip. It is defensible on naironai.com only
(section 3.10).

**BIMI: skip, and it is not close.**

BIMI requires DMARC at enforcement with `pct=100` (*"'None' policies or 'pct' less than
100 percent are not accepted"*), an SVG Tiny PS logo, and a Verified Mark Certificate,
which is *"based on registered trademarks of the logo/image"*
(https://bimigroup.org/implementation-guide/, fetched 2026-09-17). Google restates the
policy requirement (https://support.google.com/a/answer/10032169, fetched 2026-09-17).
BIMI is also still an individual Internet-Draft with no IETF stream
(`draft-brand-indicators-for-message-identification-14`, "RFC stream: (None)",
datatracker, fetched 2026-09-17).

Three of the four requirements are impossible for us by design: there is no trademark on
an anonymous secondary domain, the point of the domain is *not* to carry the Nairon logo,
and a VMC per domain times 33 is absurd. **Note that InboxKit's marketing says it will
"configure BIMI for brand logo display when available"**. Without a VMC that record
displays nothing at Gmail. Treat it as marketing, not a feature.

**Reverse DNS: nothing to do, and nothing we can do.**

Google requires it of all senders: *"Ensure that sending domains or IPs have valid forward
and reverse DNS records"*, and *"The sending IP address must match the IP address of the
hostname specified in the Pointer (PTR) record."* But the sending IPs are Google's and
Microsoft's. We cannot publish a PTR for an IP we do not own, and there is no record to
add to our zones.

**No provider publishes a sentence saying "if you send through us the PTR is ours."** That
is **not documented**. The conclusion follows mechanically from IP ownership, not from a
quote. Verification is a lookup, not a configuration: send one message from each substrate
and reverse-resolve the connecting IP in the `Received:` header. **Do not let anyone add
PTR-flavoured records to these zones.**

### 3.9 The full per-domain record set

Seven records per domain is what InboxKit reports it creates. Expect:

| # | Record | Google domain | Microsoft domain |
|---|---|---|---|
| 1 | MX | `1 smtp.google.com` | `0 <tenant>.mail.protection.outlook.com` |
| 2 | SPF TXT `@` | `v=spf1 include:_spf.google.com ~all` | `v=spf1 include:spf.protection.outlook.com -all` |
| 3 | DKIM | `google._domainkey` TXT, 2048 | `selector1._domainkey` CNAME |
| 4 | DKIM | (n/a) | `selector2._domainkey` CNAME |
| 5 | DMARC TXT `_dmarc` | `v=DMARC1; p=none; rua=...` | same |
| 6 | Verification TXT | Google site-verification string | Microsoft `MS=` string |
| 7 | A `@` proxied + `www` | `192.0.2.1` behind Cloudflare, for the redirect (section 2) | same |
| 8 | Tracking CNAME `open.<domain>` | only if tracking is on, which it is not | same |

InboxKit's troubleshooting guide describes the "5 of 7 records" failure mode: the two
missing ones are the DKIM selectors, and *"they only appear once the domain has been fully
freed from any previous Google Workspace it was linked to"*
(https://help.inboxkit.com/en/articles/65-dns-troubleshooting-guide, 2026-08-05). That
same page attributes `selector1`/`selector2` to Google Workspace, which is the Microsoft
naming convention; their doc is inconsistent on this point, so verify which selectors
actually appear on a Google domain rather than trusting the label.

### 3.10 naironai.com, the weak link, measured

**This was measured directly on 2026-09-17 with `dig` and `whois`, not inferred.**

| Check | Result | Verdict |
|---|---|---|
| MX | Google Workspace legacy five-record ASPMX set | Mail is live on the brand domain |
| SPF | **No TXT record at the apex at all** | **No SPF. Every message fails the SPF leg.** |
| DKIM | No record at `google`, `default`, `selector1`, `selector2`, `s1`, `s2`, `k1`, `mail` | **DKIM is not enabled.** |
| DMARC | `v=DMARC1; p=none;` | Published, but **no `rua`, so zero reports are being collected and zero protection is in force** |
| Registrar / NS | GoDaddy, nameservers `ns1/ns2.vercel-dns.com` | Zone is at Vercel, not Cloudflare |
| Domain status | `ok` | **No registrar transfer lock** (`clientTransferProhibited` absent) |
| Created | 2025-10-20 | The brand domain is itself about 11 months old |
| Web | apex 200, `www` 308 to apex | Site is fine |

**What this means, plainly.** Today, mail sent from a naironai.com mailbox passes neither
SPF nor DKIM, therefore fails DMARC alignment, and the DMARC policy tells receivers to do
nothing about it. Anyone can spoof the brand domain with no consequence. And this is the
domain all 33 sending domains will redirect to, so it is the one hostname a suspicious
recipient will actually look up.

**Fix before the first sending domain goes live** (Luka, Google Admin console plus the
Vercel DNS zone):

1. `TXT @  v=spf1 include:_spf.google.com ~all`
2. Turn on DKIM in Admin console (Apps, Google Workspace, Gmail, Authenticate email),
   generate a **2048-bit** key, publish `google._domainkey`, then click **Start
   authentication**. Google's own note: you must wait 24 to 72 hours after Gmail is turned
   on before the key can be generated, and DKIM does nothing until Start authentication is
   clicked.
3. `TXT _dmarc  v=DMARC1; p=none; rua=mailto:dmarc@naironai.com` and read the reports.
4. After two clean weeks, `p=quarantine`, then `p=reject; sp=reject`. The brand domain is
   the impersonation target; this is where enforcement earns its keep.
5. **Set the registrar lock at GoDaddy.** A domain with status `ok` and no transfer lock is
   an unnecessary risk on the company's primary asset.
6. Google publishes the sequencing constraint: *"Set up DKIM and SPF at least 48 hours
   before setting up DMARC."* Since DMARC already exists at `p=none`, this just means do
   not move to quarantine until SPF and DKIM have been live and passing for at least 48
   hours.

**Do not send cold email from naironai.com.** Microsoft's own outbound guidance states the
principle: *"Avoid using addresses in your primary email domain (for example, contoso.com)
as senders for bulk email. Doing so can affect the delivery of regular email from senders
in the domain."*
(https://learn.microsoft.com/en-us/defender-office-365/outbound-spam-protection-about,
fetched 2026-09-17)

**Guard the SPF lookup budget here, not on the sending domains.** naironai.com is where a
CRM, a helpdesk, a billing system and a calendar tool will each want an include. Microsoft's
architectural advice: *"For email services that aren't under your direct control... we
recommend using a subdomain (for example, marketing.contoso.com) instead of your main email
domain."*

**MTA-STS and TLS-RPT are defensible here and only here**, because naironai.com receives
real business mail. If deployed, start in `testing` mode: Google's advice is *"Before your
domain enforces MTA-STS encryption and authentication, set your policy to testing mode."*
Low priority.

**Null MX (RFC 7505) for any domain that neither sends nor receives.** The record is
`MX 0 .`, and *"A domain that advertises a null MX MUST NOT advertise any other MX RR."*
The hard warning from RFC 7505 section 4.2: *"mail systems SHOULD NOT publish a null MX
record for domains that they use in RFC5321.MailFrom or RFC5322.From addresses. If a system
nonetheless does so, it risks having its mail rejected."* **Never on naironai.com, never on
a sending domain.** It is correct only on defensive registrations and retired domains, and
Microsoft's published parked-domain set is the right companion: `v=spf1 -all`,
`_dmarc` = `v=DMARC1; p=reject;`, and *"don't publish DKIM records for those domains."*
## 4. Mailbox setup

### 4.1 Names and addresses

**Use real people.** `firstname@` or `firstname.lastname@`, matching a human who actually
works at Nairon and will actually answer a reply. This is not a style preference, it is
three requirements at once:

- **CAN-SPAM requirement 1**, and it is the first one for a reason: *"Don't use false or
  misleading header information. Your 'From,' 'To,' 'Reply-To,' and routing information,
  including the originating domain name and email address, must be accurate and identify
  the person or business who initiated the message."*
  (https://www.ftc.gov/business-guidance/resources/can-spam-act-compliance-guide-business,
  August 2023, edited January 2024, **LAW-OR-REGULATOR**)
- **California BPC 17529.5(a)(2)** makes header falsity actionable by the recipient
  personally at $1,000 per email. Section 7.4.
- **Placement.** Microsoft's BCL and every SEG score sender consistency and legitimacy.

**Avoid role addresses as senders.** `info@`, `sales@`, `contact@`, `hello@` are shared
inboxes: several people can each report the same message as spam, engagement is
uninterpretable, and abandoned role addresses are a documented spamtrap class. Spamhaus:
*"Registration (or role account) addresses are a special type of live trap. These
addresses, published in whois records, are frequently harvested and mailed. These types of
addresses should almost NEVER be on a marketing mailing list."*
(https://www.spamhaus.org/resource-hub/deliverability/spamtraps-fix-the-problem-not-the-symptom/,
2022-02-15). The same logic applies to using one as a sender: it is the address shape
associated with bulk.

**Two are impossible anyway.** Google: *"You can't use abuse and postmaster as usernames or
aliases for your domain because they're reserved aliases. However, you can subscribe to
these addresses, and get all messages sent to these addresses."*
(https://knowledge.workspace.google.com/admin/gmail/spam-and-abuse-policy-in-gmail, fetched
2026-09-17). **Do subscribe.** Google monitors those addresses on every Workspace domain
and routes abuse reports there. A complaint arriving at `abuse@getnairon.com` that nobody
reads is a warning we paid for and threw away.

**Display names.** Google publishes explicit guidance, **PROVIDER-PUBLISHED**
(https://support.google.com/mail/answer/81126, fetched 2026-09-17):

> *"Sender display names should be used exclusively to identify the sender."*
> *"Display names should reflect a consistent, clear, and accurate statement of the
> sender's identity, name and/or organization."*
> *"The display name should not include the recipient's name and should not imply a message
> reply or threaded conversation."*
> *"The display name should clearly identify the sender and shouldn't include emojis or
> other non-standard characters to imitate graphic elements."*

And named as spoofing: *"Using an @gmail.com domain as the display name for bulk email;
Using characters that imply the mail is part of threaded conversation, for example: User
(2); Using the name of the recipient in the display name."* Also, on subject lines:
*"don't send messages with subject lines starting with Re: or Fwd: unless the messages are
actual replies or forwards."*

**Every one of those named practices is a standard cold-email growth hack. They are
prohibited in writing by the receiver.**

**Consistency matters more than the exact format.** Google: *"Messages of the same category
should have the same From: email address."* Apple: *"Use a consistent From: name and address
to clearly identify your brand."* Pick one convention across all 130 mailboxes and hold it.

### 4.2 Profile photos and account completeness

**Not documented, by anyone.** No mailbox provider publishes any statement connecting a
sender's profile photo, profile completeness, or account age to filtering. Searched
2026-09-17; every claim found traces to a vendor blog or a YouTube tip, several of them
selling something.

**Treat it as a human trust signal, not a deliverability one.** A photo appears in Gmail's
thread view and helps once a conversation is live. That is a real but small benefit on
reply, and the cost is a few minutes per mailbox. Do it if it is cheap; do not let anyone
claim it moves placement, and do not sequence the launch around it.

One related mechanic worth knowing since it is cheap: Google Account profile photos default
to organization-only visibility, and a one-time toggle makes them visible to anyone. That is
a visibility setting, not a filtering one.

**What is documented, and is a genuine visual trust signal, is authentication.** Gmail:
*"If you see a question mark next to the sender's name, the message isn't authenticated.
When an email isn't authenticated, that means Gmail doesn't know if the message is coming
from the person who appears to be sending it. If you see this, be careful about replying or
downloading any attachments."* (https://support.google.com/mail/answer/180707, fetched
2026-09-17). SPF and DKIM remove the question mark. Section 3 is worth more here than any
avatar.

### 4.3 Signature and the postal address

**Four plain-text lines is the shape:** name and role, company plus one link to
naironai.com, one direct contact channel, and the postal address.

**The postal address is legally required in every commercial message.** FTC requirement 4,
verbatim:

> *"Tell recipients where you're located. Your message must include your valid physical
> postal address. This can be your current street address, a post office box you've
> registered with the U.S. Postal Service, or a private mailbox you've registered with a
> commercial mail receiving agency established under Postal Service regulations."*

**A PO Box counts. A CMRA private mailbox counts.** Both are named in the statute's own
compliance guide, so the folklore that "a PO Box doesn't count" is dead. The qualifier is
registration: a PO Box registered with USPS, and a private mailbox registered with a CMRA
*"established under Postal Service regulations"*. An unregistered virtual address does not
satisfy the text on its face.

**Open item for Luka.** naironai.com currently publishes no postal address on its homepage
(checked 2026-09-17). CAN-SPAM does not require a US address, only a valid physical postal
address, so the Dubai office address is available. Decide before the first send whether the
footer carries the Dubai address or a registered US mailbox. This is a one-line decision
that blocks launch if left open.

**Skip:** logos, banners, social icon rows, inspirational quotes, confidentiality
disclaimers, and anything that adds a second or third link. Each is another image or
hostname for a filter to evaluate for no benefit on a first-touch cold email.

### 4.4 Plain text versus HTML, and links and images

**Provider evidence is thinner than the folklore, so here is the precise version.**

Google publishes about content:
- *"If your messages are in HTML, format them according to HTML standards."*
- *"Don't use HTML and CSS to hide content in your messages. Hiding content might cause
  messages to be marked as spam."*
- *"Web links in the message body should be visible and easy to understand. Recipients
  should know what to expect when they click a link."*
- *"Don't mix different types of content in the same message."*
- Postmaster docs: *"Some types of message content, such as Internet links, increase the
  possibility of messages being treated as spam."*

**No provider publishes that HTML is worse than plain text, or that a tracking pixel causes
spam classification.** Those are **folklore**. lemlist's analysis of millions of cold emails
found *"no measurable difference in deliverability between emails with and without images"*
(https://www.lemlist.com/blog/images-cold-email-deliverability, 2026-07-16), which is a
vendor measurement but a large one and it cuts against the folklore.

**So why send plain text anyway?** Four reasons that survive scrutiny, none of which
requires believing the folklore:

1. **It is what a real person sends.** At M365 business recipients, placement is decided by
   the Bulk Complaint Level, and a templated HTML layout is a bulk signal by construction.
   BCL 0 means *"The message isn't from a bulk sender."*
2. **No links means nothing to evaluate.** Google says links raise risk and that it
   evaluates *"any domains that are linked to yours"*. Zero links removes the whole surface.
3. **No pixel means no tracking domain**, no redirect hop, no 34th hostname per domain with
   zero reputation, no certificate to maintain.
4. **Google says open rate is not a reliable signal anyway**: *"Google doesn't track open
   rates"*, *"Google can't verify the accuracy of open rates reported by third parties"*,
   *"Low open rates aren't necessarily an accurate indicator of deliverability."*

The one strong piece of link evidence is about **shared redirectors**, not branded ones:
Postmark documented Gmail blocking messages containing `bit.ly` links with the bounce text
*"Our system has detected that this message is suspicious due to the nature of the content
and/or the links within"*, resolving when the shortener was removed
(https://postmarkapp.com/blog/url-shorteners-hurt-gmail-deliverability-quite-a-bit,
2021-07-28). **Never use a URL shortener in cold email.** That one is evidenced.

**Smartlead mechanics.** "Optimize Email Delivery" / plain-text mode sends without HTML and
*"your open rate, click tracking, unsubscribe links will all be disabled"*, and it
*"cannot be changed once the campaign has started"*
(https://helpcenter.smartlead.ai/en/articles/34 and /27, fetched 2026-09-17). **This means
the unsubscribe link disappears in plain-text mode**, so the opt-out must be written into
the body copy as a reply instruction. Whether the `List-Unsubscribe` header survives
plain-text mode is **not documented** by Smartlead. Test it on a seed before launch.

### 4.5 Unsubscribe, List-Unsubscribe, and which rules actually apply to us

**Three separate regimes get conflated constantly. Here they are separated.**

**Regime 1, US law.** CAN-SPAM requires an opt-out **mechanism**, not a link. FTC
requirement 5: *"**Give a return email address** or another easy Internet-based way to allow
people to communicate their choice to you."* Requirement 7: you cannot *"make the recipient
take any step other than **sending a reply email** or visiting a single page on an Internet
website."* **A "reply and I will not contact you again" line satisfies the law.** The claim
that an unsubscribe link is legally mandatory is **folklore**.

**Regime 2, Google and Yahoo bulk-sender rules. They almost certainly do not bind us.**

Google's one-click unsubscribe requirement applies to *"email senders who send more than
5,000 messages per day to Gmail accounts"*, where *"A bulk sender is any email sender that
sends close to 5,000 messages or more to personal Gmail accounts within a 24-hour period.
Messages sent from the same primary domain count toward the 5,000 limit."*
(https://support.google.com/mail/answer/14229414, fetched 2026-09-17)

Four facts make this a non-issue at our shape:
- The counter is **per primary domain**. Thirty-three registrable domains are 33 separate
  counters. Each carries about 40 a day.
- It counts only mail to **personal Gmail accounts**, a minority of a B2B
  property-management list.
- *"The Email sender guidelines don't apply to messages sent to Google Workspace
  accounts."*
- The requirement is scoped to *"Marketing messages and subscribed messages"*.

**But note the permanence clause, because it is a trap if volume ever grows:** *"Senders who
meet the above criteria at least once are permanently considered bulk senders... Bulk sender
status doesn't have an expiration date."* Cross 5,000 to personal Gmail from one primary
domain once, ever, and that domain is a bulk sender forever.

Yahoo publishes the same requirement set but **no volume threshold at all**: *"A 'bulk'
sender is classified as an email sender sending a significant volume of mail. We will not
specify a volume threshold"*, and enforcement is *"viewed at the authenticated domain or
From header domain level"* (https://senders.yahooinc.com/faqs/, fetched 2026-09-17). Yahoo
also accepts mailto-based unsubscribe, which Google does not.

**Regime 3, Microsoft's 2025 high-volume rule. Also does not bind us, and it is consumer
only.** *"For domains sending over 5,000 emails per day, Outlook will soon require
compliance with SPF, DKIM, DMARC"*, scoped to *"Outlook.com - our consumer service, which is
supporting hotmail.com live.com and outlook.com consumer domain addresses"*
(https://techcommunity.microsoft.com/blog/microsoft-defender-for-office-365-blog/strengthening-email-ecosystem-outlook%E2%80%99s-new-requirements-for-high%E2%80%90volume-senders/4399730,
published 2026-04-02, updated 2026-04-30). The counter is *"All of the messages use the same
domain in the `5322.From` address"* and the rejection is
*"550 5.7.515 Access denied, sending domain <domain> does not meet the required
authentication level"*
(https://support.microsoft.com/en-us/outlook/fix-ndr-error-550-5-7-515-in-outlook-com,
fetched 2026-09-17).

Note that Microsoft's blog **contradicts itself on the same page** about whether
non-compliant mail is junked or rejected; the April 29 update says rejected with 5.7.515,
the original paragraph below it says junked first. The NDR support article settles it:
rejection is live.

**Microsoft's unsubscribe guidance is a recommendation, not a requirement**, listed under
*"Additional Email Hygiene Recommendations"*.

**Apple is the strictest publisher, and it is worth reading honestly.** Apple's bulk
requirements are prefaced *"All requirements must be met in order to send a bulk email. If
not, the email will be rejected"*, and the first one is *"Send only to recipients who
explicitly subscribed to your emails (not list purchases, list rentals, or email
appends)."* (https://support.apple.com/en-us/102322, published 2025-02-25). Apple publishes
no volume threshold, no allowlist (*"Does iCloud Mail offer an allow list for bulk senders?
We don't"*) and no feedback loop (*"We don't offer a feedback loop (FBL)"*). **Cold outbound
to a sourced list does not meet Apple's stated bar at any volume.** iCloud is a small share
of a B2B property-management list, but this is the one provider whose published position
is flatly incompatible with the activity, and it should be recorded as such rather than
explained away.

**What we do.** Include a plain-language opt-out line in the body of every message, honour
it within 10 business days across all 33 domains, and turn on Smartlead's global block and
unsubscribe lists at every import. Add the `List-Unsubscribe` header if and only if it can
coexist with plain-text mode; Smartlead's UI ties the header tag to the unsubscribe message
setting (*"your emails will automatically contain Unsibscribe Header Tag (which enables
one-click unsubscribe in your emails for ease and compliance with Google's requirements)"*,
https://helpcenter.smartlead.ai/en/articles/27). **Not documented** whether the header
survives plain-text mode. Test on a seed.

**One nuance worth knowing if the header is used:** Google warns that a blocked unsubscribe
endpoint still counts against you: *"Successful unsubscribe requests count toward your
compliance rate whether or not your servers receive it... if services like Cloudflare block
these requests and keep them from your servers, you're still responsible if the request
isn't processed."* (https://support.google.com/mail/answer/14668346, fetched 2026-09-17)

### 4.6 Complaint thresholds and the reputation programmes

**The only hard number any provider publishes is Google's spam rate.** It appears in the
requirements for **all** senders, not just bulk: *"Keep spam rates reported in Postmaster
Tools below 0.3%"*, with the operating guidance *"keep spam rates reported in Postmaster
Tools below 0.10% and avoid ever reaching a spam rate of 0.30% or higher."* Google adds:
*"Maintaining a high spam rate leads to increased spam classification. It can take time for
improvements in spam rate to reflect positively on spam classification."* Yahoo publishes
0.3 percent as well, measured against inbox-delivered mail. **Microsoft publishes no
spam-rate threshold. Apple publishes none. Not documented.**

**Google Postmaster Tools: enrol, and expect silence.**

Enrolment (https://support.google.com/mail/answer/9981691, fetched 2026-09-17): a Google
account, add the **DKIM `d=` domain or the SPF Return-Path domain**, and verify with a
**TXT or CNAME** record. *"Google Search Console is not documented as a requirement"*, and
verification typically completes *"right away, but it can take up to 10 minutes"*. For 33
domains that is 33 add-plus-TXT operations; there is a v1 API
(`gmailpostmastertools.googleapis.com`, resources `domains` and `domains.trafficStats`) but
no documented bulk UI import. **There is no "Postmaster Tools v2" product; that is a
mislabel.**

**The volume gate, and this is the load-bearing fact for our monitoring plan.** Google
publishes the constraint three times but never a number:

> *"To protect the privacy of Gmail users, dashboards might not include all data on days
> when your outgoing email volume is low."*
> *"Data might be missing if the total number of messages for a given day is too low. This
> is to protect users' privacy."*
> (https://support.google.com/mail/answer/14668346 and /9981691, fetched 2026-09-17)

**No minimum is documented.** The widely repeated 250-a-day figure is **folklore**;
practitioner estimates cluster at 200 to 500 messages a day **to personal Gmail
recipients**. At about 40 a day per domain, of which only a fraction reaches @gmail.com,
**most of our 33 domains will never populate a dashboard.**

Two further limits compound this: Postmaster reports only on mail to personal @gmail.com
and @googlemail.com accounts, and *"The Domain Reputation dashboard only displays messages
sent from the exact domain used for DKIM and SPF authentication."* **Our primary
reputation dashboard will be structurally blind to our primary audience.** Enrol anyway,
because it costs one TXT record per domain, it starts history early, and the **Compliance
status** dashboard (available to all senders, not just bulk) may still surface
authentication and DNS verdicts. But do not build the monitoring loop on it.

One trap when reading it: *"If Gmail automatically sends a significant number of your
messages to spam, the rate shown in the dashboard might seem low, because recipients get
fewer of your messages in their Inbox."* **A 0.00 percent spam rate on a cold domain is as
likely to mean "filtered before anyone could complain" as "clean".**

**Microsoft SNDS and JMRP: we cannot enrol, and this needs saying plainly.**

SNDS scopes access to IPs you control: *"request access to the IPs for which you are
responsible"* and *"You should use this data to keep your mailing lists clean and to monitor
**the IPs you control**"* (https://sendersupport.olc.protection.outlook.com/snds/FAQ.aspx,
last updated 2026-07-06). JMRP is the same programme family and equally IP-scoped
(https://sendersupport.olc.protection.outlook.com/pm/services.aspx, fetched 2026-09-17).

**Our outbound IPs belong to Google and Microsoft.** Microsoft confirms it holds the
feedback loops for its own pools: *"Many email services like Outlook.com, Yahoo, and AOL
provide a feedback loop where **we** review our messages that are identified as spam by
their users"*
(https://learn.microsoft.com/en-us/defender-office-365/outbound-spam-protection-about,
fetched 2026-09-17).

**No Microsoft page states that Workspace or M365 tenants are ineligible.** That is **not
documented**. The conclusion follows from IP ownership, not from a quote, and it should be
written that way. Also note SNDS and JMRP cover **consumer** Outlook.com only; mail to M365
business tenants, which is most of our audience, never appears there at any volume.

Two further SNDS changes worth recording: the portal moved and *"Automated access URLs
beginning with https://sendersupport.olc.protection.outlook.com/snds/ are to be deprecated
by June 22nd 2026"*, and *"Trap hit counts will no longer be included in the Data Report
starting July 22, 2026."*

**The one real feedback loop we can have: Yahoo's Complaint Feedback Loop.**

> *"The Complaint Feedback Loop program only supports DKIM-signed email and **is a domain
> based service**. In order to enroll in the CFL, senders must sign their outbound email
> with DKIM, so that Yahoo can determine the actual sender of an email."*
> (https://senders.yahooinc.com/complaint-feedback-loop/, fetched 2026-09-17)

And the operational gift for a 33-domain fleet: *"it can be any address that you control
for the enrollment. It does not need to match the From/DKIM signed domain... After this
one-time verification process, you will be able to use the same address to enroll additional
domains in the CFL."* One verified reporting mailbox, then enrol all 33 DKIM domains against
it. Reports arrive in ARF format from `feedback@arf.mail.yahoo.com`, and coverage includes
AOL: *"we will send ARF reports for any of the thousands of domains we host and support."*
Yahoo also killed the IP-based version (*"Yahoo no longer offers IP or CIDR-based CFL
reporting"*), which is precisely why theirs still works for us and Microsoft's does not.

**Google's feedback loop is technically available and practically useless at our volume.**
It requires a `Feedback-ID` header and a domain verified in Postmaster Tools, returns
aggregate campaign percentages rather than addresses, and is gated: *"For a given day's
traffic, FBL reports are generated only if a given Identifier is present in a certain volume
of mails as well as in distinct user spam reports."*
(https://support.google.com/mail/answer/6254652, fetched 2026-09-17) Set the header if
Smartlead supports it; expect nothing.

**Summary of what we can and cannot see:**

| Provider | Feedback available to us | Why |
|---|---|---|
| Yahoo / AOL | **Yes, domain-based CFL, all 33 domains on one reporting address** | Domain-keyed, not IP-keyed |
| Google | Postmaster Tools, mostly blank at our volume; FBL gated by volume | Privacy suppression at low volume, personal Gmail only |
| Microsoft consumer | **No** | SNDS and JMRP are IP-scoped; the IPs are Google's and Microsoft's |
| Microsoft business (our main audience) | **No, nothing at all** | EOP exposes nothing to external senders |
| Apple | **No** | *"We don't offer a feedback loop (FBL)"* |

---
## 5. Replies and bounces

### 5.1 Read replies in Smartlead. Do not build forwarding rules.

**The decisive fact is provider-published and it is about Microsoft.** Automatic external
forwarding is **off by default** on Exchange Online, and it fails loudly:

> *"Automatic - System-controlled: This value is the default. This value is now the same as
> Off - Forwarding is disabled. When this value was originally introduced, it was equivalent
> to On - Forwarding is enabled. Over time, thanks to the principles of secure by default,
> the effect of this value was eventually changed to Off - Forwarding is disabled for all
> customers."*
>
> *"Off - Forwarding is disabled: Automatic external forwarding is disabled and results in a
> non-delivery report (also known as an NDR or bounce message) **to the sender**."*
>
> NDR text: *"5.7.520 Access denied, Your organization does not allow external forwarding."*
>
> (https://learn.microsoft.com/en-us/defender-office-365/outbound-spam-policies-external-email-forwarding,
> updated 2026-04-13)

**Read what that does in a cold-email context.** A prospect replies with interest; our
forwarding rule fires; their message bounces back to them with an access-denied error. That
is the worst possible first impression, and it is the default behaviour on 52 mailboxes.

**Forwarding also breaks authentication, and Google documents the mechanism.** SPF
authorises the sending IP against the envelope-sender domain. When mailbox A forwards to
mailbox B, A relays from A's IP while the envelope sender still names the original sender,
so SPF fails at B. Google's fix list says exactly this without using the acronym:
*"Change the envelope sender to reference your forwarding domain"* and *"Make sure your
domain's SPF record includes the IP addresses or domains of all servers or services that
forward email for your domain."* That is Sender Rewriting Scheme. On DKIM: *"Gmail doesn't
automatically authenticate forwarded messages that previously passed authentication. Gmail
does its own authentication check on forwarded messages."* And the sting:
*"If forwarded messages from your domain are marked as spam by recipients, future messages
from your domain are more likely to be marked as spam."*
(https://support.google.com/a/answer/175365, fetched 2026-09-17)

Microsoft adds a relay-pool consequence: forwarded or relayed mail goes through a separate
unpublished IP pool unless *"The outbound sender is in an accepted domain of the
organization"* or *"SPF passes for the sending domain when the message arrives at Microsoft
365"*
(https://learn.microsoft.com/en-us/defender-office-365/outbound-spam-high-risk-delivery-pool-about,
fetched 2026-09-17).

**So: Smartlead's Master Inbox, over IMAP, which touches none of this.** Practicalities:

- **There is a documented 30 to 60 minute sync delay**, and it is deliberate: *"There's a 30
  - 60 minute time gap from the reply being received to it showing up in the master inbox...
  This time gap is maintained to ensure clean connectivity amongst your email accounts.
  Short and repetitive access may flag your account for automation."*
  (https://helpcenter.smartlead.ai/en/articles/83, fetched 2026-09-17). Smartlead confirms
  the sequence is still safe: *"right before a follow-up email is sent to a lead, our engine
  ensures there are no replies that were received in the '30-60' minute interval."*
- **Replies from a different address or a new thread land in Untracked Replies**, which is
  *"available from Pro and above plan"*
  (https://helpcenter.smartlead.ai/en/articles/394, fetched 2026-09-17). Check that folder
  weekly or real interest will be missed.
- **BCC to `crm@naironai.com` is ours, not a vendor feature.** Smartlead's API exposes `bcc`
  as a first-class field on account create and update, described as *"BCC email address for
  all outgoing emails"* and *"Change BCC settings for compliance"*
  (https://api.smartlead.ai/api-reference/email-accounts/update, fetched 2026-09-17, per
  `smartlead-mailbox-connect-2026-09-17.md`). Set it through `fleet bcc --apply`. This is a
  send-side copy, not a forwarding rule, and it does not carry the problems above.

### 5.2 Bounce classification, and the codes that actually appear

**Hard versus soft is an industry convention, not a provider taxonomy. Not documented** by
Google or Microsoft as such. What is defined is the SMTP reply-code class in RFC 5321:
2xx accepted, 4xx transient, 5xx permanent. M3AAWG states the operational consequence:
*"It is extremely important that senders handle temporary failures correctly and not treat
them as permanent. This is because some receivers will tempfail or greylist an initial
message to see if the sender is following the RFCs correctly, as spammers generally do not
do so."*

**Google's codes** (https://support.google.com/a/answer/3726730, fetched 2026-09-17;
Google appends `gsmtp` to all of them):

| Code | Meaning |
|---|---|
| `550 5.1.1` | *"The email account that you tried to reach does not exist."* Hard. Suppress. |
| `553 5.1.2` | *"We weren't able to find the recipient domain."* Hard. Suppress. |
| `550 5.2.1` | *"The email account that you tried to reach is inactive."* Hard. Suppress. |
| `421 4.7.0` | *"This message is suspicious due to the very low reputation of the sending domain."* **Reputation alarm.** |
| `421 4.7.0` | *"This message is suspicious due to the nature of the content or the links within."* **Content alarm.** |
| **`421 4.7.28`** | *"Gmail has detected an unusual rate of unsolicited email originating from your DKIM domain domain-name. To protect our users from spam, email sent from your domain has been temporarily rate limited."* **The one to watch.** |
| `421 4.7.26` | *"This email has been rate limited because it is unauthenticated."* |
| `550 5.7.26` | Authentication failure rejection |
| `450 4.2.1` | *"The user you are trying to contact is receiving email too quickly."* |

**`421 4.7.28` is domain-scoped**, which is the architecture paying off: one bad domain does
not automatically drag the other 32. Treat it as a stop signal for that domain, not a
transient retry, even though it is a 4xx.

**Microsoft's codes** (https://learn.microsoft.com/en-us/exchange/troubleshoot/email-delivery/ndr/fix-error-code-5-7-700-through-5-7-750
and the TERRL post, both fetched 2026-09-17):

| Code | Meaning |
|---|---|
| **`550 5.7.708`** | *"Access denied, traffic not accepted from this IP."* Microsoft's own cause: *"if you send an email message from an IP address that has a low reputation. The issue is more likely to affect new customers, such as those who have a Microsoft 365 trial subscription."* Fix is a support ticket. **This is the new-tenant risk.** |
| `550 5.7.705` | *"Access denied, tenant has exceeded threshold."* Support ticket required |
| `550 5.7.750` | Client blocked from sending from an unregistered domain |
| `550 5.7.232` / `.233` | TERRL exceeded, trial and non-trial |
| `550 5.7.515` | The 2025 Outlook.com authentication rejection (section 4.5) |
| `550 5.7.606-649` | Banned sending IP, self-serve delist at https://sender.office.com |
| `550 5.7.511` | Banned sender. *"You can't use the delist portal to fix yourself."* Forward the NDR to `delist@microsoft.com`; *"Microsoft will contact you within 48 hours"* |

Note the S3140 and S3150 codes that circulate in cold-email forums appear only in Microsoft
Q&A community answers, not in Microsoft documentation. **Community-sourced, not
provider-documented**, and in any case IP-scoped, so unactionable for us.

**Bounce thresholds: no provider publishes one. Not documented.** Google Postmaster Tools
has no bounce dashboard at all; the nearest is Delivery Errors, which is a rejection and
temp-fail percentage of authenticated mail. Practitioner numbers cluster tightly: Smartlead
says *"under 2%"* in one place and *"if above 5%, your lead list needs better
verification"* in another; Allston Labs uses *"Bounce >3%: pause, reverify the full list"*;
Icemail uses 2 percent warning and 5 percent suspension risk.

**Our rule, and it is already the ramp plan's: 3 percent pauses the domain.** Smartlead's
High Bounce Rate Auto-Protection enforces it: *"if you have defined the threshold to be 5,
Smartlead's auto protection feature will pause the campaign when the bounce rate hits 5%"*,
and it fires a `campaign_bounce_threshold` webhook
(https://helpcenter.smartlead.ai/en/articles/274 and /210, fetched 2026-09-17). Set 3, not
5, and wire the webhook.

M3AAWG's list-hygiene rule is worth adopting verbatim: *"remove an address from the list if
it bounces consecutively at least two times over two weeks or more."*

**Verify before sending, always.** Smartlead's built-in verification is an add-on *"starting
from 6000 credits for $15 USD"*, and *"You cannot verify leads once a campaign is live"*
(https://helpcenter.smartlead.ai/en/articles/196, fetched 2026-09-17). Verification is the
cheapest deliverability spend available; a bad list burns 33 domains as fast as one.

### 5.3 Catch-all on sending domains: no

**No provider publishes guidance. All evidence is vendor-side.** The mechanism is simple: a
catch-all accepts mail to any address at the domain.

**The argument for** is narrow: a reply to a typo'd address still reaches us. In practice
prospects press Reply, which uses the exact Reply-To, so typos are rare.

**Three arguments against, and they win:**

1. **The domain stops rejecting and becomes a sink.** Every dictionary-attack address at the
   domain is accepted, so spam and backscatter accumulate instead of being refused at the
   door. Google Workspace rejects unknown mailboxes by default; enabling catch-all is a
   deliberate act against the safer default.
2. **It changes how others classify us.** Verification tools flag catch-all domains as
   risky: *"Individual addresses at catch-all domains receive the risky status with a
   low_deliverability reason code"*
   (https://www.usebouncer.com/what-is-a-catch-all-email-address/, 2026-03-30). If a
   prospect's IT team verifies our reply address before allowlisting us, a catch-all domain
   scores as risky. We would be doing to ourselves exactly what we screen out of our own
   lists.
3. **Spamtrap exposure.** Unused addresses at a catch-all domain become a surface for
   harvested-list traffic.

**Decision: no catch-all on any of the 33 domains.** Create only the mailboxes we send from,
plus a subscription to the reserved `abuse@` and `postmaster@` addresses.

**The mirror rule on the recipient side:** do not bulk-send to catch-all prospect domains.
Hold them out of bulk sends by default and release them individually on evidence.

### 5.4 Auto-replies and out of office

**Smartlead counts an OOO as a reply by default**, which both inflates the reply-rate number
and, depending on campaign settings, stops the sequence for someone who is simply on
holiday. Smartlead states it plainly: *"Any replies that are coming from a lead is counted
as a reply in the Campaign data."*
(https://helpcenter.smartlead.ai/en/articles/200, fetched 2026-09-17)

**Two documented fixes, both set before launch:**

1. **Ignore OOO in campaign data.** Campaign Settings, General, Intelligent AI Lead
   Categorisation, select Out of Office
   (https://helpcenter.smartlead.ai/en/articles/103, fetched 2026-09-17).
2. **Re-activate after a delay.** Same panel: *"Re-activate auto-categorized OOO lead after
   a delay"*, set the number of days
   (https://helpcenter.smartlead.ai/en/articles/99, fetched 2026-09-17). The API fields are
   under `out_of_office_detection_settings`, including *"When true, out-of-office responses
   are not counted as replies and will not stop the sequence"* and
   *"Number of days to wait before reactivating a lead after an out-of-office response"*
   (https://api.smartlead.ai/api-reference/campaigns/update-settings, fetched 2026-09-17).

Smartlead's categoriser also distinguishes *"temporary OOO (vacation)"* from
*"permanent OOO (left the company)"*; the second should suppress, not reschedule.

**An OOO should pause a lead, never stop it.** And note a measurement trap that follows from
this: weekend reply-rate figures in published studies are inflated by OOO autoresponders
counted as replies. Do not let our own dashboard make the same mistake.

Useful side fact: Microsoft excludes *"Automatic Replies (including Out of Office)"* from
TERRL counting, so our own auto-replies, if any, do not consume quota.

### 5.5 Blocklists: which ones matter and which are noise

**The core insight is correct and worth stating up front: IP blocklists are almost entirely
irrelevant to us, and domain blocklists are almost entirely what matter.**

We send from Google's and Microsoft's shared outbound pools. We do not own those IPs, cannot
be delisted from them, and cannot enrol them anywhere. Spamhaus itself categorises SBL, XBL,
CSS and PBL as *"four IP-based blocklists"*
(https://www.spamhaus.org/blocklists/domain-blocklist/, fetched 2026-09-17). Microsoft
handles its own pools: *"Microsoft 365 queries various non-Microsoft IP blocklists. An alert
is generated if any of the IP addresses that we use for outbound email appear on these
lists... we have internal documentation that outlines how to get our IP addresses remove
(delisted) from blocklists."*
(https://learn.microsoft.com/en-us/defender-office-365/outbound-spam-protection-about,
fetched 2026-09-17)

**The one IP-shaped thing we do control is which Microsoft pool we land in.** Bad behaviour
routes us into the high-risk delivery pool, where *"Delivery to the intended recipients
isn't guaranteed, because many email organizations don't accept messages from the high risk
delivery pool."*

**The three domain lists that matter:**

**Spamhaus DBL.** *"a list of domain names with poor reputation... It ONLY lists domains.
No IP addresses are listed in the DBL."* Checked at three points:
*"The initial connection, against the domain associated to the connecting IP via rDNS...
against the HELO string, and Mail From domain... during content inspection, by looking up
domains appearing in the mail headers and body e.g., URLs or contact email addresses."*
**That last clause is why a tracking-link domain would matter as much as the sending
domain**, and one more reason not to have one. Removal: check at
https://check.spamhaus.org, *"most listings will expire automatically after they cease to
have associated activity"*, processed *"immediately... but some users may lag up to 24
hours"*. And: *"There is never any charge or fee associated with removing any Spamhaus
listing. Any offer from anyone to remove any Spamhaus listing for a fee is a scam."*

**SURBL.** *"lists domains of malicious or abused web sites. It can be used to filter or tag
unsolicited messages based on links in the message body, regardless of sender IP
addresses."* Also runs a **Fresh** list of newly delegated domains: *"Since younger domains
are more likely to be abusive, this can be used as one of multiple factors."*
(https://www.surbl.org/, fetched 2026-09-17)

**URIBL.** *"lists domains that appear in spam, NOT where they were sent from."* Honest
about its role: *"Our lists are intended to be used with antispam software to help TAG
emails as spam. We do not BLOCK."* Its `red` zone lists domains that are *"being monitored,
very young (domain age via whois), or use whois privacy features to protect their
identity."* (https://uribl.com/about.shtml, fetched 2026-09-17) **Brand-new privacy-redacted
domains land on URIBL red by definition.** This is a known transient cost of the
architecture, not something to fix.

**Free checks:** https://check.spamhaus.org (the only place DBL removals happen),
https://mxtoolbox.com/blacklists, https://uribl.com, https://multirbl.valli.org.
**Cadence: weekly in steady state, daily during an incident.** No provider publishes a
cadence.

**Filter the aggregator results.** MXToolbox checks 105 lists and most are noise. Care about
Spamhaus (all zones), SURBL, URIBL, Barracuda and SpamCop. Ignore the rest unless a bounce
message names them.

**Two lists to actively ignore:**

- **SORBS is dead.** Proofpoint to CSO Online: *"We can confirm that the Spam and Open Relay
  Blocking System (SORBS) was decommissioned on June 5, 2024, and the service no longer
  contains reputation data."*
  (https://www.csoonline.com/article/2139705/spam-blocklist-sorbs-shuts-down-after-over-two-decades.html,
  2024-06-07). The zones still answer and return clean, so a tool showing SORBS results is
  showing nothing.
- **UCEPROTECT Levels 2 and 3 are unactionable and widely disregarded.** Level 2 lists whole
  allocations and Level 3 whole ASNs, so a listing would cover Google's or Microsoft's entire
  network. RIPE NCC: *"RIPE NCC does not pay for, support or endorse their practices... We
  also do not use their lists to filter traffic on our services."* RFC 6471 section 2.2.5 on
  paid delisting: *"the practise of requiring a listee to pay for delisting from a negative
  connotation DNSBL steers perilously close to notions of extortion... negative-connotation
  DNSBLs MUST not charge fees or require donations for delisting."* **Unless a bounce message
  literally names a UCEPROTECT zone, ignore it, and never pay for express delisting.** The
  same applies to Backscatterer.org.

**Provider-internal reputation, and the delisting question.**

- **Google: there is no domain-level delist request and no appeal.** *"Google and Gmail don't
  accept allowlist requests from email providers. We can't guarantee messages sent by email
  providers will pass Gmail's spam filters."* And: *"Senders who fail to follow best
  practices may not be considered for deliverability mitigations."*
  (https://support.google.com/mail/answer/81126, fetched 2026-09-17). The only levers are
  behaviour and time. Bulk senders over 0.3 percent become *"ineligible for mitigation"* and
  regain eligibility only *"when their spam rates remain below 0.3% for 7 consecutive days."*
- **Microsoft's delist portal is IP-only**, and therefore not usable by us for our own
  sending: *"Use the email address that received the NDR, and the IP address that was
  specified in the error message."*
  (https://learn.microsoft.com/en-us/defender-office-365/external-senders-use-the-delist-portal-to-unblock-yourself,
  fetched 2026-09-17). **A domain-level delist request does not exist at Microsoft.** Our
  escalation paths are a support ticket for `5.7.708` and `5.7.705`, and
  `delist@microsoft.com` for `5.7.511`.

---
## 6. Warm-up and volume

### 6.1 The single most important fact in this section

**Neither Google nor Microsoft publishes any warm-up guidance at all.** Not a schedule, not
a starting volume, not a ramp rate, not the word "warm-up". Gmail's sender guidelines and
Google's sending-limits page were read end to end on 2026-09-17; Microsoft's Exchange Online
limits page likewise. **Every warm-up curve in this industry, including Smartlead's, is
practitioner invention with no vendor authority behind it.** Anyone who says "Google
recommends 20 a day" is repeating folklore.

The closest thing to an authoritative ramp is M3AAWG's, which is an industry body rather
than a provider:

> *"Start low and slow; increase sending volume slowly. (Consider 6 weeks of warm-up as an
> average.)"*
> *"Spread messages out over time. Do not send your daily batch all at once."*
> *"It's preferable to send campaigns on a regular basis until the domain is sufficiently
> warmed up."*
> *"Artificial warming practices are not recommended and may be illegal."*
> (M3AAWG Sender BCP v4.0, August 2026)

What Google does publish is about **consistency and separation**, not ramping:
*"Messages of the same category should have the same From: email address"*, *"Ideally, send
all messages from the same IP address"*, *"Don't mix different types of content in the same
message."* M3AAWG adds the same principle from the receiver's side:
*"Consistency of volume, whether high or low, plays an integral part in the determination of
IP reputation and deliverability outcomes."*

**Translation for us: steady, boring, every-weekday volume beats any clever curve.**

### 6.2 The published ceilings, and how far below them we are

**Google Workspace** (https://support.google.com/a/answer/166852, fetched 2026-09-17,
**PROVIDER-PUBLISHED**):

| Limit | Value |
|---|---|
| Messages per day per user | 2,000 (**500 for trial accounts**) |
| External recipients per day | 3,000 |
| Unique recipients per day | 3,000 (2,000 external; **500 external on trial**) |
| Recipients per message via SMTP for POP/IMAP users | **100** |

Caveat: *"Sending limits can change without notice. Limits per day are applied over a
rolling 24-hour period, not a set time of day."* At the limit: *"After reaching one of these
limits, users can't send new messages for up to 24 hours... After the suspension period,
sending limits are reset."* And the harder line: *"User accounts that send spam might be
permanently restricted from sending email."*

**The trial trap.** *"When you convert from a free trial account to a paid subscription,
your account sending limits automatically increase when your domain has cumulatively paid at
least $100 USD (or equivalent)... It can take up to 75 days after meeting this payment
threshold for account sending limits to increase."* **Do not launch on trial accounts.**

**Microsoft 365**
(https://learn.microsoft.com/en-us/office365/servicedescriptions/exchange-online-service-description/exchange-online-limits,
fetched 2026-09-17):

| Limit | Value |
|---|---|
| Recipient rate limit | 10,000 recipients/day per mailbox, 24-hour sliding window |
| Message rate limit | 30 messages per minute |
| Recipient limit per message | 500 default, configurable 1 to 1,000 |

Microsoft's framing of why: *"To discourage the delivery of unsolicited bulk messages,
Exchange Online has recipient limits."* And the sentence every vendor omits:
*"Exchange Online customers who need to send legitimate bulk commercial email (for example,
customer newsletters) should use third-party providers that specialize in these services."*

**The "1,000 non-relationship recipients per day" figure that circulates is not documented**
in Microsoft product documentation. The only Microsoft-hosted statement found is a
community Q&A answer, which is user-contributed content. Treat it as **unverified**. At 10
sends per mailbox per day we are two orders of magnitude below it either way.

**The limits that actually bind: TERRL and the new-tenant ramp.**
(https://techcommunity.microsoft.com/blog/exchange/introducing-exchange-online-tenant-outbound-email-limits/4372797,
published 2025-02-24, updated 2026-08-13)

> *"The Tenant External Recipient Rate Limit (TERRL) is the maximum number of external
> recipients a tenant in good standing can send to per day (24-hour sliding window)."*

| Tenant age | Applied quota |
|---|---|
| Less than 31 days | **10 percent** of standard |
| 31 to 60 days | 25 percent |
| More than 60 days | 100 percent |

Standard formula: `500 * (licences^0.7) + 9500`. Trial tenants: *"Limited to 500 total
external recipients per day, regardless of license count."* Counting is per send, not per
unique recipient. Bounce codes are `550 5.7.233` (non-trial) and `550 5.7.232` (trial). And
there is no warning: *"Is there any type of notification or alert I'll get when my outbound
email volume exceeds my quota? No, not at this time."*

**Our maths.** With one tenant per domain and 4 mailboxes each, a Microsoft domain has 4
licences. Standard quota is `500 * 4^0.7 + 9500`, about 10,800 a day. At 10 percent for the
first 31 days that is about 1,080. We send 40. **We clear the throttled day-one floor by
about 27x.** TERRL does not constrain this plan at all, and the per-domain tenant model is
what makes that true. It would constrain a design that pooled all 52 Microsoft mailboxes
into one tenant far less comfortably, and it flatly forbids a trial tenant.

**Correction, 2026-09-18: the limit below never took effect.** ~~*"beginning in April 2026,
Exchange Online will begin enforcing an external recipient rate limit of 2,000 recipients in 24
hours"* per mailbox, applying to *"all cloud-hosted mailboxes of tenants created after that
date"*~~ (https://techcommunity.microsoft.com/blog/exchange/exchange-online-to-introduce-external-recipient-rate-limit/4114733).
Microsoft's originating post is now marked **CANCELLED**, and a follow-up post confirms it is
*"being canceled indefinitely at this time"*
(https://techcommunity.microsoft.com/.../4483498, 2026-01-06). **There is no per-mailbox
external-recipient cap of this kind in effect.** See the Addendum and
`../research/provider-fleet-design-2026-09-18.md` (change 4).

**Bottom line: published provider limits are not our constraint. Reputation is.**

### 6.3 Warm-up pools: the honest version

This is where the folklore is thickest, so here is precisely what is and is not documented.

**What Google publishes that bears on it.** The Workspace API user data and developer policy
prohibits *"Applications that use multiple accounts to abuse Google policies, bypass Gmail
account limitations, circumvent filters and spam, or otherwise subvert abuse or safety
restrictions"*
(https://developers.google.com/workspace/workspace-api-user-data-developer-policy, fetched
2026-09-17). The Google Cloud Acceptable Use Policy, last modified 2025-10-13, prohibits
*"to alter, disable, interfere with or circumvent any aspect of the Services"* and
*"to test or reverse-engineer the Services in order to find limitations or vulnerabilities,
or to evade filtering capabilities"*, with the consequence *"Your failure to comply with the
AUP may result in suspension or termination, or both"*
(https://workspace.google.com/terms/use_policy/).

**The documented enforcement event.** GMass, then the largest warm-up operator, published
its own shutdown notice (https://www.gmass.co/blog/warmup-shutting-down/, 2023-01-19):
*"We're shutting down the GMass email warmup system on January 31st, 2023... First and
foremost, we didn't have a choice in the matter. Google has finally decided to clamp down on
warmup... A couple of months ago, Google flat out told us to shut down our warmup system or
we'd lose our Gmail API access. They've made it clear they don't want warmup taking place at
all and that they now consider it a violation of their terms of service."*

**What that establishes, and what it does not.** Established: Google treats API-based
warm-up as a ToS violation and has enforced against vendors. Not established: that Google
detects SMTP/IMAP-based warm-up pools at the individual-account level, or has suspended end
users for it. **No documented case of an account suspension attributed solely to warm-up was
found.**

**Two specific claims that are folklore.** First, the phrase *"artificially inflating
engagement"* is attributed to Google constantly and **Google publishes no such sentence**;
the real hooks are the AUP clauses above. Second, *"warm-up engagement is discounted to
zero"* has **no provider source and no measurement** behind it.

**Evidence that warm-up helps: none that is provider-published or independently measured.**
The pro-warm-up case is entirely vendor-asserted.

**The honest verdict.** Running a warm-up pool on Workspace mailboxes is a documented
terms-of-service violation with a documented enforcement precedent against vendors, and an
undocumented, unmeasured benefit. That is a real asymmetry. It is also universal practice,
Smartlead includes it free on every plan, and the ramp plan already depends on it. Take it
with the facts straight rather than believing it is endorsed. The mitigation that matters is
the one already in the plan: **low warm-up volume, permanently on, never two warm-up engines
at once**, and the per-domain tenant isolation that limits blast radius if a tenant is ever
actioned.

**Never run InboxKit's paid warm-up alongside Smartlead's.** Double warm-up doubles sent
volume on a brand-new mailbox, and InboxKit's own integration guide says so. Smartlead's
warm-up is included on every plan at no per-mailbox fee and does not consume the account's
campaign sending limit.

### 6.4 Smartlead's own numbers contradict each other, so pick one and write it down

Four Smartlead pages, four different answers:

| Question | API guide | Blog warm-up guide (2026-04-13) | Deliverability guide (2026-06-05) | Help centre |
|---|---|---|---|---|
| Days before first cold send | 14 (21-30 for new domains) | 30 minimum | 21 to 42 | not stated |
| Day-1 warm-up volume | 5 | 5 | 5 to 10 | **25 to 50** |
| Peak warm-up volume | **40 max, "do not exceed"** | **150** | 30 to 50 | not stated |
| Daily increment | 2 to 3 | 5 to 10 | not stated | 5 |

The API guide says *"Do not set `total_warmup_per_day` above 40 for new accounts"*; the blog
schedule reaches 150 by day 30. These cannot both be right, and there is no provider
standard to check them against.

**Our settings, already encoded in `tools/ingest/fleet.py`:** `warmup_enabled: true`,
`total_warmup_per_day: 20`, `reply_rate_percentage: 30`, ramp on, and the pool-readiness
gate at `days_in_warmup >= 14`. That sits at the conservative end of every Smartlead figure
and inside M3AAWG's six-week average when combined with the 28-day pre-send window.

**Both Smartlead and practice agree on one thing: keep warm-up on after launch.** Smartlead:
*"Keep warmup enabled even after you start sending campaigns. SmartLead automatically
coordinates warmup and campaign sends to stay within your daily limits."* The specific claim
that turning it off causes *"deliverability erosion within 6-8 weeks"* is asserted with no
data; treat the number as **folklore**, the practice as sensible.

### 6.5 Per-mailbox and per-domain ceilings, and the ramp

**The ceilings we run at**, against every source found:

| Level | Our number | Ceilings published elsewhere |
|---|---|---|
| Per mailbox per day | **10**, capped at 15 | InboxKit recommends 15 to 25 with a 15-minute minimum gap; Smartlead's marketplace vendors range 12 to 30; practitioner sustainable band is 20 to 30 with 50 as a mature ceiling |
| Per domain per day | **40** (4 mailboxes) | InboxKit's own infrastructure guide: *"Each domain handles ~50 emails/day safely"*; Smartlead's formula implies 6 to 8 domains per 1,000 a day |
| Per domain, mailboxes | **4** | Every source found puts the safe ceiling at 2 to 4; InboxKit via Smartlead's marketplace caps at 5 |

**We are at or below the conservative end of every published number.** That is the right
place to be for a first fleet, and it is the reason volume is not our risk. Our risks are
the spin-up pattern and list quality.

**The ramp** is in `context/process/13-email-capacity-ramp.md` and is not restated here. Two
features of it are worth the evidence:

- **Two waves a week apart, not one big spin-up.** Thirty-three domains and 130 mailboxes
  created in one window is precisely the pattern in the documented Workspace suspension
  reports, and it is the shape Spamhaus calls snowshoe. Staging costs a week and removes a
  correlated failure mode.
- **Microsoft first, though the deadline is softer than it first reads (corrected 2026-09-18).**
  Every M365 tenant should still exist with our admin access well before end of December 2026,
  when SMTP AUTH basic authentication flips **off by default for existing tenants** — but an
  admin can re-enable it, and Microsoft has not set a final removal date (announcement expected
  H2 2027). New tenants created after December 2026 get it off by default with no override. The
  real dependency is holding tenant admin (InboxKit's) so it can be flipped back on if needed,
  not a hard cutoff (techcommunity.microsoft.com/.../4489835, 2026-01-27; see Addendum).

### 6.6 Time of day, timezone, weekdays

**No provider publishes anything about send times. Not documented.** All of this is
practitioner data, and the honest headline is that the effect is small.

| Source | Sample | Finding |
|---|---|---|
| Belkins (fetched 2026-09-17) | 7.5M cold emails, Jan-Nov 2025 | Wed and Thu highest at 0.48 percent reply; Sat 0.35. Morning 08:00-12:00 best at 0.54 |
| Saleshandy (2026-06-07) | 53.1M emails, 60k sequences | Tuesday 09:00-10:00 **recipient local time** highest |
| Danish Lead Co (2026-08-10) | 1.6M emails, 465 campaigns | Wed 1.18 percent, Thu 1.14, Tue 1.13, Mon 0.99 |
| CIENCE (updated 2026-03-17) | 6M rows | 08:00 recipient timezone = 20 percent of replies; Wed = 23 percent |

**Use reply-rate studies only.** Belkins abandoned open rate explicitly: *"following the
discontinuation of pixel-based open tracking, which had become unreliable due to widespread
blocking."* Any post-2021 open-rate send-time study is measuring Apple Mail Privacy
Protection, not humans.

**Keep the effect size in proportion.** Saleshandy, on its own data: *"timing is one of the
smallest levers. The gap between the best and worst sending day is only 2.1%. Spend your
optimization time on targeting and copy instead."* Belkins' full weekday spread is 0.44 to
0.48 percent.

**Weekday-only: supported, and beware the weekend mirage.** Danish Lead Co found Sunday at
19.36 percent reply and then explained it away: *"on only 470 sends and 91 replies: a volume
too small to generalise from, and a rate almost certainly inflated by out-of-office
autoresponders that count as replies in this dataset but are not genuine engagement."* This
is the same measurement error section 5.4 fixes in our own dashboard.

**Our setting: Tuesday to Thursday weighted, weekdays only, 08:00 to 11:00 in the
recipient's local timezone**, which for US property management means staggering by lead
timezone rather than one clock hour. Smartlead's schedule panel exposes Timezone, Active
Days, Sending Window, Send Interval and New Leads per Day, and *"Smartlead automatically
adds small timing variations to maintain natural sending patterns"*
(https://helpcenter.smartlead.ai/en/articles/442, fetched 2026-09-17).

### 6.7 After a placement drop

**No provider publishes a recovery procedure. All practitioner, and they converge.**

| Phase | Action |
|---|---|
| Hours 0 to 72 | **Full stop on the affected domain.** Verify SPF, DKIM, DMARC still resolve. Check Spamhaus DBL, SURBL, URIBL. Run a seed test. Read Cloudflare DMARC Management for that zone |
| Days 3 to 7 | Still stopped. Re-verify the entire list feeding that domain. Review copy for a change that coincided with the drop |
| Weeks 2 to 3 | Restart at **5 per mailbox per day**, to engaged or reply-history contacts only |
| Weeks 4 to 6 | Ramp 15 to 30 percent per week. Re-seed-test every 24 hours |

Exit criteria (Icemail 2026-07-14): *"Inbox placement above 70-85%. Hard bounce rate under
0.5%. Spam complaint rate below 0.1%."* InboxLee adds: *"Confirm primary placement is back
above 85% for 5 consecutive days before resuming new-list outreach."*

Two useful diagnostics from Allston Labs (2026-06-04): *"Open rate below 40% is a
deliverability problem. Open rate above 40% but reply rate at zero is a messaging
problem."* (moot for us with tracking off, but the principle holds via seed tests and reply
rate), and *"Identical body text across 200+ emails triggers content fingerprinting."* Also:
*"Don't go to zero forever, that signals abandonment."*

**Our trigger, from the ramp plan: bounce rate above 3 percent, or a placement test below 80
percent, pauses the domain.**

### 6.8 Signs of a burned domain, and the retirement rule

**Practitioner consensus, consistent across independent sources:**

| Signal | Rest and recover | Retire |
|---|---|---|
| Postmaster domain reputation | Low or Medium | **Bad for 2+ weeks despite reduced volume** |
| Seed inbox placement | 40 to 70 percent | **Below 30 to 40 percent after fixes** |
| Scope | One mailbox failing | **All mailboxes on the domain failing** |
| Blocklists | One self-clearing listing | Spamhaus listing that will not clear, or 3+ listings in 12 months |
| Hard bounce rate | under 2 percent | above 5 percent |

Allston Labs, plainly: *"Bad reputation in Postmaster for 2+ weeks despite reduced volume,
sub-30% inbox placement in seed tests, opens stuck below 10%. At that point, $12 for a new
domain beats months of trying to rehabilitate the old one."*

**Caveat that matters for us specifically: the Postmaster row will usually be blank at our
volume** (section 4.6). Our practical burn signals are the seed test, the bounce rate, the
`421 4.7.28` rate in Smartlead's bounce logs, and the DBL check. Not Postmaster.

Retirement hygiene is in section 1.10: park for 90 days minimum, keep the 301 alive, switch
MX to Cloudflare Email Routing so late replies still arrive.

---
## 7. US B2B cold email compliance

Not legal advice. This is research into published regulator text, stated once.

### 7.1 CAN-SPAM covers B2B cold email. There is no exemption.

The most common belief in B2B outbound is that CAN-SPAM is a consumer-bulk-mail law. The
FTC's own compliance guide kills it in one sentence:

> *"Despite its name, the CAN-SPAM Act doesn't apply just to bulk email. It covers all
> commercial messages, which the law defines as 'any electronic mail message the primary
> purpose of which is the commercial advertisement or promotion of a commercial product or
> service,' including email that promotes content on commercial websites. **The law makes no
> exception for business-to-business email.** That means all email, for example, a message
> to former customers announcing a new product line, must comply with the law."*
>
> (https://www.ftc.gov/business-guidance/resources/can-spam-act-compliance-guide-business,
> dated August 2023, *"Edited January 2024 to reflect Inflation-Adjusted Civil Penalty
> Maximums"*, **LAW-OR-REGULATOR**)

### 7.2 The eight requirements, verbatim

1. *"Don't use false or misleading header information. Your 'From,' 'To,' 'Reply-To,' and
   routing information, including the originating domain name and email address, must be
   accurate and identify the person or business who initiated the message."*
2. *"Don't use deceptive subject lines. The subject line must accurately reflect the content
   of the message."*
3. *"Identify the message as an ad. The law gives you a lot of leeway in how to do this, but
   you must disclose clearly and conspicuously that your message is an advertisement."*
4. *"Tell recipients where you're located. Your message must include your valid physical
   postal address. This can be your current street address, a post office box you've
   registered with the U.S. Postal Service, or a private mailbox you've registered with a
   commercial mail receiving agency established under Postal Service regulations."*
5. *"Tell recipients how to opt out of receiving future marketing email from you... Give a
   return email address or another easy Internet-based way to allow people to communicate
   their choice to you... Make sure your spam filter doesn't block these opt-out requests."*
6. *"Remember that subscribers and members can opt out of marketing emails, too."*
7. *"Honor opt-out requests promptly. Any opt-out mechanism you offer must be able to
   process opt-out requests for at least 30 days after you send your message. **You must
   honor a recipient's opt-out request within 10 business days.** You can't charge a fee,
   require the recipient to give you any personally identifying information beyond an email
   address, or make the recipient take any step other than sending a reply email or visiting
   a single page on an Internet website... Once people have told you they don't want to
   receive more messages from you, you can't sell or transfer their email addresses, even in
   the form of a mailing list."*
8. *"Monitor what others are doing on your behalf. The law makes clear that even if you hire
   another company to handle your email marketing, you can't contract away your legal
   responsibility to comply with the law. Both the company whose product is promoted in the
   message and the company that actually sends the message may be held legally
   responsible."*

**Requirement 8 covers Smartlead and InboxKit.** Using vendors does not move liability.

### 7.3 The two requirements people get wrong

**Requirement 3, the advertisement disclosure. It does apply to us.**

The test is "primary purpose". The FTC recognises three content types: commercial,
*"transactional or relationship"*, and other. The five transactional-or-relationship
categories all require a pre-existing relationship: *"Facilitates, completes, or confirms a
commercial transaction that the recipient already has agreed to"*, warranty or safety
information *"about a product or service the recipient bought"*, notice of a change *"in an
ongoing commercial relationship"*, employment information, or delivery of goods
*"as part of a transaction that the recipient already has agreed to"*. The FTC adds:
*"Keep in mind that the law views these categories narrowly."*

**A cold email to a property-management operator with no prior transaction fits none of the
five. It is purely commercial, so every requirement applies, including the ad disclosure.**

**But the latitude is real and the FTC says so:** *"The law gives you a lot of leeway in how
to do this."* There is no mandated wording, no mandated placement, and the word
"advertisement" is not required. What is required is that a reasonable recipient can clearly
and conspicuously tell the message is one. A first line that states plainly who we are and
what we sell satisfies it, and it is also better copy than a disguised opener.

**Requirement 5, the opt-out. A link is not required.**

The FTC names a reply email twice: *"Give a return email address or another easy
Internet-based way"*, and you cannot require any step *"other than sending a reply email or
visiting a single page on an Internet website."*

**"Reply and I will not contact you again" satisfies CAN-SPAM.** That matters here, because
plain text with no link is simultaneously the best deliverability practice (section 4.4) and
fully compliant. The two goals do not conflict.

### 7.4 State law, preemption, and the one that actually bites

**CAN-SPAM preempts state email law except for falsity and deception.** 15 U.S.C.
7707(b)(1): *"This chapter supersedes any statute, regulation, or rule of a State... that
expressly regulates the use of electronic mail to send commercial messages, **except to the
extent that any such statute, regulation, or rule prohibits falsity or deception in any
portion of a commercial electronic mail message**."* Also surviving: *"State laws that are
not specific to electronic mail, including State trespass, contract, or tort law"* and laws
relating to *"acts of fraud or computer crime"*
(https://www.law.cornell.edu/uscode/text/15/7707, fetched 2026-09-17).

**California Business and Professions Code 17529.5 is drafted to sit exactly inside that
carve-out, and it is the one to care about.**

> *"(a) It is unlawful for any person or entity to advertise in a commercial e-mail
> advertisement **either sent from California or sent to a California electronic mail
> address** under any of the following circumstances: (1) The e-mail advertisement contains
> or is accompanied by a third-party's domain name without the permission of the third
> party. (2) The e-mail advertisement contains or is accompanied by falsified,
> misrepresented, or forged header information... (3) The e-mail advertisement has a subject
> line that a person knows would be likely to mislead a recipient, acting reasonably under
> the circumstances, about a material fact regarding the contents or subject matter of the
> message."*
>
> *"Liquidated damages of one thousand dollars ($1,000) for each unsolicited commercial
> e-mail advertisement transmitted in violation of this section, up to one million dollars
> ($1,000,000) per incident."*
>
> (https://leginfo.legislature.ca.gov/faces/codes_displaySection.xhtml?lawCode=BPC&sectionNum=17529.5,
> as amended Stats. 2005 Ch. 247, **LAW**)

**Three things make this the sharpest legal exposure in the plan.** First, there is a
**private right of action**: the statute lets *"A recipient of an unsolicited commercial
e-mail advertisement"* sue, plus *"reasonable attorney's fees and costs"* if they prevail.
CAN-SPAM has no private right of action; California does. Second, it triggers on mail
*"sent to a California electronic mail address"*, and California is one of the largest US
property-management markets. Third, subsection (a)(2) is about **header falsity**, which is
precisely the thing a 33-domain multi-persona architecture could be accused of.

**There is a due-care safe harbour:** *"If the court finds that the defendant established
and implemented, with due care, practices and procedures reasonably designed to effectively
prevent unsolicited commercial e-mail advertisements that are in violation of this
section, the court shall reduce the liquidated damages... to a maximum of one hundred
dollars ($100) for each."* **This playbook, followed and documented, is what "due care"
looks like.** There is also misdemeanour exposure: *"punishable by a fine of not more than
one thousand dollars ($1,000), imprisonment in a county jail for not more than six months,
or both."*

**The practical translation, and it is short.** Real From name, real From address, real
Reply-To, real company, accurate subject line. Do that and neither CAN-SPAM requirement 1
nor 17529.5(a)(2) is in play, whatever the domain is called. Use invented personas or a
fake company identity and both are, with $1,000 per email and a recipient who can sue.

**No stricter surviving state rule was found** beyond the falsity-and-deception carve-out
itself. That is a search result, not an exhaustive 50-state survey.

**GDPR and CASL do not apply** to a US-only send to US business recipients. The moment a
Canadian property manager enters the list, CASL applies and it is a consent regime, not a
notice regime. That is a different playbook, and it is a reason to geo-screen the list.

### 7.5 Penalties, and the 2026 figure verified

**$53,088 per violating email**, and this was checked rather than taken from the guide's
edit note. The FTC guide: *"Each separate email in violation of the CAN-SPAM Act is subject
to penalties of up to $53,088."* Confirmed unchanged for 2026 by the Federal Register:
*"the Federal Trade Commission ('FTC')'s civil penalty amounts will remain unchanged during
2026. The FTC will continue to apply the 2025 civil penalty levels"*, because *"the
inflation adjustment for 2026 was cancelled"* after BLS could not produce October 2025
CPI-U data (91 FR 58446,
https://www.federalregister.gov/documents/2026/09/15/2026-18853/civil-penalty-inflation-adjustments,
published 2026-09-15). The underlying amount is codified at 16 CFR 1.98(d).

**Criminal provisions exist, and one is directly relevant to a 33-domain build.** The FTC
lists criminal penalties *"including imprisonment"* for, among others, *"using false
information to register for multiple email accounts or domain names"* and *"harvesting email
addresses or generating them through a dictionary attack."*

**Read that first clause against 33 domains and 130 mailboxes.** Registrant details and
mailbox identities must be real. This is the concrete reason the WHOIS decision in section
1.8 is "accurate details, redacted display" rather than anything cleverer, and the reason
personas must be real employees.

### 7.6 The folklore, named

| Claim | Verdict | Authority |
|---|---|---|
| "Cold email is illegal in the US" | **Folklore.** CAN-SPAM is notice-and-opt-out, not permission | FTC guide |
| "You need prior consent in the US" | **Folklore.** No consent requirement appears in the eight requirements | FTC guide |
| "You must include an unsubscribe link" | **Folklore.** The requirement is a mechanism; a reply email is named as sufficient | FTC guide reqs. 5 and 7 |
| "B2B email is exempt" | **Folklore, and dangerous.** *"The law makes no exception for business-to-business email"* | FTC guide |
| "You have 10 days to honour opt-outs" | **Partly wrong.** 10 **business** days, and the mechanism must work 30 days after send | FTC guide req. 7 |
| "A PO Box doesn't count" | **Folklore.** A USPS PO Box and a CMRA private mailbox both count | FTC guide req. 4 |
| "Google says warm-up artificially inflates engagement" | **Folklore as to that phrasing.** Google publishes no such sentence | searched; the real hooks are the AUP clauses |
| "Warm-up engagement is discounted to zero by Gmail" | **Folklore.** Vendor assertion, no provider source, no measurement | searched, none found |
| "Check SNDS for your Microsoft reputation" | **Not applicable.** SNDS requires IP ownership; we own no IPs | sendersupport.olc.protection.outlook.com |
| "Your SORBS listing is hurting you" | **Impossible.** Decommissioned 2024-06-05; zones return empty | Proofpoint via CSO Online |
| "UCEPROTECT Level 3 is blocking your mail" | **Almost certainly folklore** unless a bounce names the zone | RIPE NCC, RFC 6471 |
| "A profile photo improves deliverability" | **Folklore.** No provider publishes anything on it | searched, none found |
| "The .com TLD is the most abused, so use something else" | **Misread of real data.** .com leads by absolute count because it is the largest zone; it appears in no proportional-badness top 20 | Spamhaus reputation-statistics FAQ |

---

## 8. Monitoring cadence

### 8.1 What we can actually see, ranked by usefulness

The uncomfortable summary first: **the two dashboards everyone names are the two we can
least rely on.**

| Instrument | Works for us? | Why |
|---|---|---|
| **Seed placement tests** | **Yes. This is our primary forward-looking signal** | Works at any volume, covers Gmail and M365 business, catches regressions |
| **Smartlead bounce codes and reply rate** | **Yes. Our best real-recipient signal** | Real recipients, real verdicts, per-domain, already in the pipeline |
| **Cloudflare DMARC Management** | **Yes, free, all 33 zones** | Confirms authentication is actually passing at receivers |
| **Yahoo CFL** | **Yes, one reporting address for all 33 domains** | The only genuine feedback loop available to us |
| **Blocklist checks (DBL, SURBL, URIBL)** | Yes, weekly | Domain-scoped, which is the scope we own |
| Google Postmaster Tools | **Mostly blank at our volume** | Privacy suppression below an undocumented threshold; personal Gmail only |
| Microsoft SNDS and JMRP | **Unavailable** | IP-scoped; our IPs are Google's and Microsoft's |
| Anything about M365 business recipients | **Nothing exists** | EOP exposes no sender-facing telemetry |

### 8.2 Seed placement tests

**What they are and are not.** A seed test sends a real message to accounts we control at
each provider and reports where it landed. It is a snapshot against seed inboxes, not
against our recipients. Even the tool vendors say so: *"Seed testing tests a snapshot... A
campaign that tests clean in a seed test at 09:00 may begin generating elevated complaint
rates by 11:00... Seed testing is not a substitute for ongoing Postmaster Tools monitoring."*
(https://www.cloudserverforemail.com/blog/email-deliverability/inbox-placement-testing-seed-tools-guide.html,
2026-04-16)

**Use it as a trend and a regression alarm, never as a target.** A score that only ever goes
up is a sign the seed list has learned us, not that the campaign is healthy.

**Tools, all vendor-published pricing, fetched 2026-09-17:**

| Tool | Relevance here | Notes |
|---|---|---|
| **Smartlead SmartDelivery** | Already in the stack, supports scheduled automatic tests at daily or weekly frequency with a configurable throttle | Reports inbox, tabs and spam per provider, plus SPF, DKIM, rDNS, IP and domain blocklists. Seven free manual tests on the free tier |
| **MailReach** | Seed list weighted to **Google Workspace and Office 365**, which matches our audience better than any other | Per-mailbox pricing gets expensive at 130 mailboxes; use on a representative sample |
| **GlockApps** | Broadest ISP coverage, DMARC parsing, 50+ blocklist monitoring | Consumer-leaning seed list. Free tier gives 2 credits a month |
| **mail-tester.com** | Free, 3 a day, no account | **SpamAssassin score only, not real placement.** Good for catching an authentication or content error in 60 seconds, useless for placement |

**Cadence, practitioner consensus and internally consistent:**

- **Every new domain, before its first cold send.** Non-negotiable.
- **Weekly per active domain** in steady state (GlockApps: *"If results are strong and
  stable, weekly testing is usually enough"*).
- **Every 3 days during recovery** (*"If results are poor, test every 3 days to monitor
  recovery progress"*).
- **Before any new template or copy change**, and **within 24 hours of any DNS change.**
  Configuration changes are the most common cause of sudden placement drops.

**Build the seed list to match the audience.** At minimum: a personal Gmail, a Google
Workspace business account on an unrelated domain, an Outlook.com consumer account, and
**a real Microsoft 365 business tenant**. That last one is the most important and the one
commercial seed lists under-weight, because it is where most property-management operators
actually read mail. A friendly customer's tenant or a cheap standalone M365 tenant on an
unrelated domain is worth more than any vendor's seed network for our purpose.

### 8.3 Reading the dashboards

**Cloudflare DMARC Management, weekly.** What we are looking for: 100 percent of volume
passing DMARC with both SPF and DKIM aligned, and no unexpected sending source on any of the
33 domains. An unexpected source means either a misconfiguration or someone else using the
domain. The GA release also audits the records themselves, checking SPF for *"Multiple
records, lookup limits, permissive +all, missing mechanisms"*, DKIM for *"Key formatting,
missing or malformed public keys"* and DMARC for *"Policy strength, monitoring vs.
enforcement, reporting configuration"*
(https://blog.cloudflare.com/dmarc-management-ga/, 2026-06-16).

**Google Postmaster Tools, weekly, with realistic expectations.** Most domains will show
"No data found". The **Compliance status** dashboard is available to all senders and may
still show verdicts on authentication, DNS, formatting and encryption even when the
reputation panels are blank. Note that it is primary-domain only and that
*"it can take up to 7 days for changes to be reflected."* When spam rate does appear, read
it against Google's warning that a low number can mean filtering rather than cleanliness.

**Yahoo CFL, as complaints arrive.** Every ARF report is a real human who marked our mail as
spam. Suppress immediately and look for the pattern: one campaign, one persona, one segment.

**Smartlead, weekly.** Bounce rate per domain against the 3 percent pause line. Reply rate
with OOO excluded. Bounce-code mix, specifically the count of `421 4.7.28` (Gmail
domain-level rate limiting), `550 5.7.708` (Microsoft low-reputation IP), `550 5.7.515`
(Outlook.com authentication rejection) and `550 5.7.233` (TERRL). Untracked Replies folder.
Account connection status.

### 8.4 The weekly checklist

Run it Monday morning, before the week's sends ramp.

1. **Per domain: bounce rate.** Anything above 3 percent pauses that domain and triggers a
   list re-verification.
2. **Per domain: seed placement test.** Below 80 percent pauses the domain; below 40 percent
   after fixes starts the retirement clock.
3. **Blocklist sweep on all 33 domains**: Spamhaus DBL, SURBL, URIBL. Ignore IP lists, ignore
   UCEPROTECT, ignore SORBS entirely.
4. **Cloudflare DMARC Management**: every zone at 100 percent aligned pass, no unknown
   sources, no record warnings.
5. **Bounce-code histogram** from Smartlead, watching the four codes above.
6. **Yahoo CFL complaints**: suppress, then look for the common factor.
7. **Postmaster Tools**: compliance status on any domain that has data.
8. **Reply rate with OOO excluded**, per persona and per segment, which is the only positive
   engagement signal we generate.
9. **Fleet health**: disconnected accounts, warm-up health, mailboxes nearing their cap,
   Untracked Replies.
10. **Nameserver drift check.** InboxKit's own guide flags NS Status "Moved" as a silent
    killer: *"a domain that was previously working now shows NS Status 'Moved,' and
    mailboxes or warmup on that domain have quietly stopped working even though other parts
    of the dashboard still look fine."* InfraGuard checks DNS every 6 hours; verify the alert
    path actually reaches us.
11. **HTTP check on all 66 hostnames** (apex and www), confirming a 301 to naironai.com.
12. **naironai.com itself**: SPF, DKIM, DMARC still resolving, DMARC reports still arriving,
    registrar lock still set.

---
## (d) Surprises people hit, and the fix for each

Ordered by how much damage they do.

**1. The brand domain is unauthenticated, and nobody checked.**
Measured 2026-09-17: naironai.com has **no SPF record, no DKIM at any common selector, and
DMARC at `p=none` with no reporting address**, while running live Google Workspace mail. So
every message from the brand domain fails both authentication legs, DMARC tells receivers to
do nothing about it, and anyone can spoof it. It is also the redirect target for all 33
sending domains, which makes it the hostname a suspicious prospect looks up.
**Fix:** publish SPF, enable 2048-bit DKIM and click Start authentication, add `rua=`, ramp
to `p=reject`, and set the registrar transfer lock at GoDaddy (status is `ok`, meaning
unlocked). Before any sending domain goes live.

**2. Pointing a domain's nameservers at InboxKit wipes the zone, and it has taken live mail
down.** InboxKit publishes the incident: *"a customer had live Google Workspace email
running on a domain, switched its nameservers to InboxKit's while trying to connect it, and
their existing Workspace email stopped receiving mail the same day."*
**Fix:** use the Cloudflare API-key path, never nameserver delegation, and never add
naironai.com to InboxKit in any mode.

**3. Cloudflare Registrar forbids third-party nameservers, which looks like it kills the
plan.** *"You will not be able to change to another DNS provider's nameservers while using
Cloudflare Registrar."*
**Fix:** it does not, because InboxKit runs on Cloudflare too and documents a Cloudflare
API-key mode that writes into our existing zone with no nameserver change. Scope the token
to Zone / DNS / Edit on the 33 zones only.

**4. InboxKit sets DMARC to `p=quarantine` by default, on day one.** Its own knowledge base
recommends starting at `p=none` and then says *"InboxKit sets `p=quarantine` by default for
email domains."* A quarantine policy before a single report has been read quarantines our
own mail if anything is misaligned.
**Fix:** ask for `p=none` at provisioning, or change it in the Cloudflare zone ourselves.

**5. A shared DMARC reporting mailbox silently receives nothing.** RFC 7489 section 7.1
requires the report receiver to authorise cross-domain reporting, and *"the URI MUST be
ignored by the Mail Receiver generating the report"* without it. No error, no bounce, just
permanent silence from a record that looks perfect.
**Fix:** use Cloudflare DMARC Management, which provisions a per-zone address inside each
zone. If a shared mailbox is used instead, publish 33
`<domain>._report._dmarc.naironai.com TXT "v=DMARC1;"` records.

**6. Google Postmaster Tools will be blank, and people will read that as good news.** Google
suppresses data at low volume and reports only on personal Gmail. At about 40 a day per
domain, most of our 33 will never populate. Worse, when it does populate, a low spam rate
can mean *"Gmail automatically sends a significant number of your messages to spam"* rather
than that we are clean.
**Fix:** enrol anyway, but build the monitoring loop on seed tests, bounce codes, DMARC
reports and the Yahoo CFL. Never report "Postmaster is green" as evidence of health.

**7. SNDS and JMRP cannot be used at all, and half the internet says to use them.** Both are
scoped to the IP owner. Our IPs are Google's and Microsoft's.
**Fix:** stop looking. Enrol in the **Yahoo CFL** instead, which is domain-keyed and lets one
verified reporting address cover all 33 domains. It is the only real feedback loop available
to us.

**8. Microsoft blocks external forwarding by default, and bounces it back to your
prospect.** *"Off - Forwarding is disabled: Automatic external forwarding is disabled and
results in a non-delivery report... to the sender"*, with the text *"5.7.520 Access denied,
Your organization does not allow external forwarding."* An interested prospect gets an
access-denied error instead of a conversation.
**Fix:** never build forwarding rules on the sending mailboxes. Use Smartlead's Master Inbox
plus per-account BCC.

**9. Out-of-office replies stop sequences and fake the reply rate.** Smartlead counts any
lead reply as a reply by default.
**Fix:** set Intelligent AI Lead Categorisation to ignore OOO and enable re-activate after a
delay, before launch. Otherwise every holiday looks like engagement and the person is never
contacted again.

**10. Tracking settings lock the moment a campaign starts sending.** *"The tracking setting
is locked once the campaign starts sending"*, and plain-text mode *"cannot be changed once
the campaign has started."*
**Fix:** get tracking off and plain text on before launch, and treat a wrong setting as a
reason to rebuild the campaign rather than live with it.

**11. Plain-text mode silently removes the unsubscribe link.** *"When you select this
option, your open rate, click tracking, unsubscribe links will all be disabled."* People
turn on the best deliverability setting and quietly drop their opt-out mechanism.
**Fix:** write the opt-out into the body copy as a reply instruction, which satisfies
CAN-SPAM anyway. Seed-test whether the `List-Unsubscribe` header survives; **not
documented** by Smartlead.

**12. Microsoft 365 DKIM defaults to 1024 bits, and fixing it later costs 8 days per
domain.** Rotation *"applies only to the next active selector during the first key
rotation"* and *"It takes four days (96 hours) for the new private key to start signing
messages."* Two rotations per domain.
**Fix:** ask InboxKit to create the config at `-KeySize 2048` before enabling. If they
cannot, accept 1024, which satisfies RFC 8301 and Gmail's stated minimum, and do not delay
launch.

**13. An unverified ICANN registrant email parks all 33 domains at once.** Cloudflare:
*"ICANN places a hold on the domain and replaces your nameservers with parking server
nameservers (NS)."* That is MX, SPF, DKIM, DMARC and the redirect gone simultaneously across
every domain sharing that email, silently.
**Fix:** verify immediately at registration and diary the re-verification.

**14. Nameserver drift stops sending with no error.** InboxKit: *"a domain that was
previously working now shows NS Status 'Moved,' and mailboxes or warmup on that domain have
quietly stopped working even though other parts of the dashboard still look fine."*
**Fix:** add the NS-status filter to the weekly checklist and confirm InfraGuard's alerts
actually reach a human.

**15. A redirect rule that never fires, because the DNS record is grey-clouded.** Cloudflare
redirects require a **proxied** record: *"Single Redirects and Bulk Redirects require that
you proxy the DNS records of your domain."* A DNS-only record sends the request to an
address that never answers and produces a 522 after about 19 seconds.
**Fix:** `curl -I` all 66 hostnames after publishing. Never trust the dashboard.

**16. A domain with no A record gets routed into Microsoft's worse IP pool.** *"Messages
where the source email domain has no A record and no MX record defined in public DNS are
always routed through the high-risk delivery pool, regardless of their spam or sending limit
disposition."*
**Fix:** the proxied A record plus 301 is not cosmetic. It is a provider-published routing
decision.

**17. The exact-brand-different-TLD domain is the one Microsoft names as an impersonation
signal.** *"if your domain is contoso.com, we check for different top-level domains (.com,
.biz, etc.)"*. `naironai.co` is the textbook example.
**Fix:** use the short `nairon` stem with a prefix or suffix, never the full brand on another
TLD.

**18. We can flag ourselves with our own Defender policy.** Once naironai.com is an accepted
domain in Nairon's tenant and impersonation protection is on, mail from the 33 sending
domains into naironai.com is a detection candidate. That hits warm-up, BCC and reply traffic.
**Fix:** add all 33 to Trusted senders and domains, remembering that trusted entries do not
cover subdomains.

**19. The industry standards body recommends against this architecture, and nobody reads
it.** M3AAWG: *"A cousin domain should not be used as a way to get mail delivered if the
sender is having reputation issues with their main organizational domain. This is what
spammers do and is viewed negatively by MBPs."*
**Fix:** record it as a known cost, and make sure the reason we run cousin domains is
brand-separation from day one, never escape from a burned naironai.com. If the brand domain
ever burns, cousin domains are not the answer.

**20. Apple's published bar excludes cold email entirely, at any volume.** *"Send only to
recipients who explicitly subscribed to your emails (not list purchases, list rentals, or
email appends)"*, and *"All requirements must be met in order to send a bulk email. If not,
the email will be rejected."* No allowlist, no feedback loop, no threshold below which it
does not apply.
**Fix:** none available. Accept lower iCloud placement, keep iCloud a small share of the
list, and do not let anyone promise otherwise.

**21. Thirty-three domains multiply a bad practice as efficiently as a good one.**
*"You are not avoiding the problem. You are multiplying the number of domains that have the
problem."* And no single domain's metrics look catastrophic while it happens.
**Fix:** global suppression across the whole fleet, aggregate metrics as well as per-domain
ones, and a hard rule that a list or copy problem is fixed before new domains are added.

**22. Replacing domains on a cycle is what Spamhaus calls snowshoe.** *"This is a technique
that uses many domains and IP addresses, which change frequently. Legitimate bulk email
builds a reputation over time on durable, long-term domains."*
**Fix:** stable domains, rotate mailboxes within them, rest rather than replace, and retire
only what actually fails.

**23. Trial accounts and trial tenants cap the whole plan.** Google trial accounts are 500 a
day with a limit lift that can take *"up to 75 days after"* crossing $100 of cumulative
payment. An M365 trial tenant is *"Limited to 500 total external recipients per day,
regardless of license count"* for the entire tenant.
**Fix:** paid from day one on both substrates. Confirm with InboxKit in writing.

**24. Brand-new privacy-redacted domains are listed on URIBL red by definition.** URIBL's
red zone lists domains that are *"very young (domain age via whois), or use whois privacy
features."*
**Fix:** none needed. It is a known transient cost of the architecture, it clears with age,
and URIBL tags rather than blocks. Do not panic-chase it; just do not be surprised.

**25. Smartlead's own warm-up guidance contradicts itself by 3x on duration and 4x on peak
volume**, and there is no provider standard to check it against.
**Fix:** pick one set of numbers, write them into `fleet.py`, and stop treating any Smartlead
page as authoritative. Ours: 20 warm-up a day, 30 percent reply rate, 14-day minimum before
the pool, first cold send around day 28.

---

## (e) Open questions for the InboxKit pilot ticket

Ordered so that a "no" on the first four changes the plan.

**Blocking, answer before the order**

1. **Cloudflare API-key mode.** Confirm we connect all 33 domains through
   Settings, Registrar Credentials, Cloudflare, with **no nameserver change**, because
   Cloudflare Registrar forbids third-party nameservers. What exact token permissions do you
   need? Confirm Zone / DNS / Edit scoped to named zones is sufficient, and that you never
   need account-wide or Global API Key access.
2. **Mailboxes per domain, buying direct.** We want **4**. Smartlead's marketplace listing
   caps InboxKit at 5 per domain and the direct limit is not documented. Confirm 4 is fine,
   and confirm we can add mailboxes to an existing domain later (the marketplace route
   cannot).
3. **Paid, not trial, on both substrates.** Confirm every Google Workspace seat is a paid
   Business Starter subscription from day one, not a trial, and every M365 tenant is a paid
   tenant, not a trial. Google trial accounts cap at 500 a day with a lift that can take 75
   days; M365 trial tenants cap at 500 external recipients a day for the whole tenant.
4. **Microsoft SMTP AUTH, today and after December 2026.** Confirm Authenticated SMTP and
   IMAP are enabled per mailbox, that security defaults are **off** in each tenant (security
   defaults disable SMTP AUTH outright), and that we hold tenant admin so we can re-enable
   basic auth after Microsoft disables it by default at the end of December 2026 (final removal
   is a separate, still-unannounced date, expected H2 2027). You ship MFA enabled by default;
   how do the two coexist?
4a. **Tenant region (added 2026-09-18).** Our pilot Microsoft tenant is provisioned in South
    India (`PROD.OUTLOOK.COM INDP287`, outbound `2a01:111:f403:c409::2`), while you market
    *"Microsoft 365 accounts... similarly provisioned on US/North American infrastructure"* and
    publish a 12-18 percent placement penalty for Asian-region IPs, worst at Outlook
    (inboxkit.com/learn/us-ip-benefits-guide). Can our tenant(s) be reprovisioned to a US
    region? This is the most plausible single cause of the pilot's Microsoft → Gmail spam
    result (`../research/provider-fleet-design-2026-09-18.md` §2.7).
4b. **Tenant isolation and trial status (added 2026-09-18).** Is each Microsoft 365 domain its
    own isolated tenant, so one restriction doesn't cascade across domains? And are these paid,
    non-trial tenants? Neither is documented anywhere in your material, and both change how much
    a `550 5.7.233`/`5.7.705` block would cost us.

**DNS and authentication**

5. **DMARC policy at provisioning.** Your knowledge base says you set `p=quarantine` by
   default. We need **`p=none`** at provisioning. Can you set it, or do we change it in our
   own Cloudflare zone?
6. **DMARC reporting.** Do you write a `rua=` address? If so, which? We intend to use
   Cloudflare DMARC Management, which adds its own per-zone `rua`. Will your automation
   overwrite or conflict with a second `rua` entry, or with records we add ourselves?
7. **DKIM key size on Microsoft.** Can you create each M365 domain's DKIM config with
   `-KeySize 2048` **before first enabling**? Rotating afterwards is two rounds of 96 hours
   per domain.
8. **SPF qualifier.** Confirm Google domains get `~all` (Google's own recommendation) and
   Microsoft domains get `-all` (Microsoft's own recommendation). Your published example is
   `v=spf1 include:_spf.google.com ~all`; what do you publish on the Microsoft side?
9. **The 7 records, named.** Your troubleshooting guide describes `selector1` and
   `selector2._domainkey` as *"generated by Google Workspace itself"*, which is the Microsoft
   naming convention. Send us the exact record set you create for a Google domain and for a
   Microsoft domain so we can verify rather than guess.
10. **Tracking CNAME.** We are running with open and click tracking **off**. Do you still
    create the `open.<domain>` CNAME? We would rather it did not exist. Spamhaus DBL is
    checked against domains appearing in the message body, so an unused tracking hostname is
    surface we do not need.
11. **BIMI.** Your knowledge base says you *"configure BIMI for brand logo display when
    available"*. Without a Verified Mark Certificate a BIMI record displays nothing at Gmail.
    Please do not create BIMI records on these domains.
12. **TTL.** Confirm 3600 on SPF, DKIM and DMARC. Microsoft blames low TTLs for intermittent
    `dkim=temperror`.

**Mailbox behaviour**

13. **Catch-all: off.** Confirm no catch-all or wildcard routing on any sending domain, on
    either substrate.
14. **`abuse@` and `postmaster@`.** Google reserves these and monitors them on every
    Workspace domain. Subscribe a monitored address to both on every domain and tell us where
    that mail lands.
15. **App password export.** Confirm the CSV carries the 11 columns our `fleet connect`
    path needs, with real working values: `email, first_name, last_name, smtp_host,
    smtp_port, smtp_user, smtp_password, imap_host, imap_port, imap_user, imap_password`.
    Confirm app passwords are per mailbox, not shared, and that no 2SV policy blocks app
    passwords org-wide.
16. **Pre-warmed or not.** Are these mailboxes pre-warmed, and by what tool? We run
    Smartlead's warm-up and will not run two engines at once. **We are not buying your $3
    warm-up add-on.**
17. **Redirect.** Do you create any A record or redirect on the domain? We are handling the
    proxied A record and the 301 in our own Cloudflare account and do not want your
    automation competing with it.

**Domain provenance and commercial**

18. **Prior Workspace history.** Your troubleshooting guide says DKIM selectors never appear
    if a domain was previously linked to another Google Workspace, requiring a Google Domain
    Recovery form. All 33 are brand new, so this should not arise. Confirm you check, and
    confirm we are **not** being given any "premium aged domain" from your inventory.
19. **Refunds and replacements.** A competitor states you operate a no-refund policy once
    mailboxes are provisioned, and that replacements are free inside 14 days then about 50
    percent of setup. Neither is on your site. Confirm both in writing.
20. **The live pricing model.** Your pricing page shows two contradictory models on the same
    page: a wallet at $2.50 per mailbox with *"no plans, no slots, no minimum"*, and a plan
    ladder in the FAQ below it. Which applies to us at 130 mailboxes, and does
    bring-your-own-domain change the per-mailbox price?
21. **Azure: no.** Confirm nothing in our order is an Azure tenant. Google Workspace and
    Microsoft 365 seats only.
22. **InfraGuard alerting.** You monitor DNS every 6 hours and claim blacklist monitoring,
    bounce tracking and placement tests. Where do alerts go, can they reach a Slack webhook,
    and which blocklists do you actually check? We care about Spamhaus DBL, SURBL and URIBL,
    not IP lists.
23. **Support response, in writing.** Our previous vendor left us blocked for 16 hours. What
    is the committed response time on our plan, in hours, and through which channel?

**Verification we will run ourselves regardless of the answers**

24. One live mailbox through `fleet connect --apply` before the 130-row batch, to settle
    whether Smartlead's `/email-accounts/save` wants `smtp_user`/`smtp_password` or a single
    `user_name`/`password` pair.
25. A raw header from one message per substrate, to confirm the connecting IP reverse-resolves
    into Google's and Microsoft's own space and that `Authentication-Results` shows
    `spf=pass`, `dkim=pass` and `dmarc=pass` with the sending domain in `d=`.
26. The Google Admin console billing page on one Workspace domain, to confirm who the
    reseller of record is.

---

## Addendum 2026-09-18

Corrections below came out of `context/research/provider-fleet-design-2026-09-18.md`, which
went looking for provider-specific fleet rules and found three places this playbook was wrong or
overstated. Fixed in place above; listed here so the change isn't silent.

1. **Checklist item 50 (ESP matching).** Was: "so Gmail leads get Google mailboxes and Outlook
   leads get Microsoft ones" — stated as a rule. It is a **preference**: Smartlead's own docs say
   surplus non-matching mailboxes get used once the matched queue runs dry
   (helpcenter.smartlead.ai/en/articles/72). The real hard rule — Microsoft mailboxes only ever
   write to Microsoft-hosted recipients — now lives in capacity sizing (keep Microsoft sender
   capacity below Microsoft-hosted lead inflow) plus a weekly per-account stats check, not in a
   Smartlead setting.
2. **§6.2, the 2,000/day external-recipient limit.** Was cited as a limit taking effect "beginning
   in April 2026." Microsoft cancelled that proposal on 2026-01-06 before it shipped
   (techcommunity.microsoft.com/.../4483498) — the originating post is marked CANCELLED. There is
   no such per-mailbox cap in effect; do not plan around it.
3. **§6.5, the SMTP AUTH deadline.** Was framed as a hard cutoff. End of December 2026 is
   **off-by-default for existing tenants, with admin re-enable** — not a removal. Final removal
   gets its own announcement, expected H2 2027 (techcommunity.microsoft.com/.../4489835,
   2026-01-27).
4. **Two new blocking questions for InboxKit (4a, 4b).** Our pilot Microsoft tenant is South
   India while InboxKit markets US-provisioned M365 infrastructure — the most plausible cause of
   the pilot's Microsoft → Gmail spam result. Added: can the tenant region be changed, is each
   domain its own isolated tenant, and are these paid non-trial tenants.

Full evidence, confidence ratings, and the fleet-sizing numbers these corrections feed into:
`context/research/provider-fleet-design-2026-09-18.md`. Sizing itself lives in
`../process/13-email-capacity-ramp.md`, not here.
