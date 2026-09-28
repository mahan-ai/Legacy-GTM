# Deliverability audit, 2026-09-28 (day 10–11 of warm-up)

Sources: DNS and blocklist queries (`tools/ingest/runs/2026-09-28-dns-audit.json`), Smartlead warm-up stats (`-warmup-status.json`), InboxKit mailbox insights for all 143 (`-inboxkit-trends.json`), NDR bodies from InboxKit bounce events.

## Clean
- 29 of 29 domains: MX correct, one SPF record (Google `~all`, Microsoft `-all`), DKIM present (Google 2048-bit `google`, Microsoft selector1+2), one DMARC record at `p=none`, Cloudflare nameservers, https 301 to naironai.com.
- Blocklists: Spamhaus DBL and SURBL clean on all 29 and naironai.com (control queries dbltest.com and test.surbl.org answered, so the resolver works). URIBL refuses public resolvers and is ignored.
- Real message headers (warm-up NDRs): SPF pass, DKIM pass `d=<sending domain>`, DMARC pass aligned, Microsoft SCL 1.
- Warm-up reputation 98–100 % on all 143; InboxKit health `healthy` on all; InboxKit's own warm-up off (0 subscriptions), so one warm-up engine only.
- Microsoft tenants are separate per domain: naironworks.com = `granitesummitkeystoxorg.onmicrosoft.com` (tenant a751ded9…), naironwave.com = `stonecascadesummittixorg.onmicrosoft.com` (d1e81691…). A tenant block costs 5 mailboxes, not 80. All still route through Microsoft's India region (INDPRD01).

## Issues and watch items
1. **Microsoft 550 5.7.708 in the first three days.** ~2,800 NDRs 09-18 to 09-20: "Access denied, traffic not accepted from this IP" = Microsoft's low-reputation block on new tenants (support.microsoft.com NDR 5.7.708 page; fix = admin requests an IP exception from Microsoft Support). Cleared by 09-21; Microsoft bounce rate since then 0.8–1.7 %/day. This is why InboxKit shows 8.3 % lifetime bounce. Watch for recurrence when campaign volume starts; the admin is InboxKit.
2. **Google mailboxes hard-bounce 8–11 % of warm-up sends every day (steady since 09-18), soft bounces rising 0 → ~100/day.** Recipients are dead addresses in Smartlead's warm-up pool: in a 12-mailbox sample, 161 bounces since 09-22 to 121 domains, 40 % to `-wup` pool accounts, 20 addresses bounced more than once (not pruned). Microsoft senders see ~1 %. The fleet sits in Smartlead's entry "Foundation Pool"; Google accounts are stored as type `SMTP` (app password), which may place them in a weaker segment (unverified). Risk: sustained invalid-recipient rates can trigger Workspace sending limits, and bounce rate gates Smartlead pool upgrades. Options, Luka's call: Smartlead support ticket; check whether the paid plan changes the pool; last resort InboxKit warm-up for Google ($3/mailbox/month).
3. **Microsoft spam saves** 1–8/day, spread over 7 domains (naironwave, naironpath highest at 0.6 %); Google ~0. Consistent with the India-region placement gap. Pause rule: any domain > 2 % or reputation < 95 %.
4. **The pool rule checks warm-up reputation only, not bounces.** A bounce gate (warm-up + campaign) before admission would catch item 2 turning into a campaign problem.
5. **DMARC aggregate reports** go to InboxKit-generated addresses on each sending domain; nobody reads them (visibility gap, no harm).
6. **naironai.com DKIM** still missing (Workspace admin step).
7. **No placement test yet.** InboxKit runs paid placement tests with business_outlook and business_gmail seeds (wallet credits, needs a go); that is the Microsoft→Microsoft test without GlockApps.
8. **Smartlead trial ends 2026-09-29.**
