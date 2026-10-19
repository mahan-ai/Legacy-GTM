# Deliverability data, 2026-10-19 (window 2026-10-12..2026-10-18, 7 days)

Collected by `python3 -m tools.ingest.deliverability`; run report `tools/ingest/runs/2026-10-19-deliverability.json`. Skipped: nothing.

## Summary

Per platform over the window; red = at least one stop, amber = flags only.

| Measure | google | microsoft | Total |
|---|---|---|---|
| Mailboxes | 63 | 80 | 143 |
| Red | 5 | 0 | 5 |
| Amber | 0 | 12 | 12 |
| Green | 58 | 68 | 126 |
| Hard-bounce % | 0.6% | 0.8% | 0.7% |
| Spam-save % | 1.5% | 0.5% | 0.9% |
| Min reputation | 79 | 98 | 79 |

| Check | Value |
|---|---|
| Blocklist controls verified | NO (DBL [], SURBL ['127.0.0.254']) |
| Domains | 30 (green 0, amber 30, red 0) |
| InboxKit calls / failed after retries | 243 / 0 |
| Campaigns arrived | 55 of 59 |
| Ledger | balanced |

## Domains

One row per domain; brand domains skip the redirect and nameserver checks.

| Domain | Platform | MX | SPF | DKIM | DMARC | DBL | SURBL | Redirect | NS | Verdict |
|---|---|---|---|---|---|---|---|---|---|---|
| getnairon.com | google | smtp.google.com | 1 record | google p=392 chars | p=none | unverified | clean | 301 https://naironai.com/ | cloudflare | amber: deliv:blocklist_unverified |
| naironapp.com | google | smtp.google.com | 1 record | google p=392 chars | p=none | unverified | clean | 301 https://naironai.com/ | cloudflare | amber: deliv:blocklist_unverified |
| naironbase.com | google | smtp.google.com | 1 record | google p=392 chars | p=none | unverified | clean | 301 https://naironai.com/ | cloudflare | amber: deliv:blocklist_unverified |
| naironbridge.com | microsoft | naironbridge-com.mail.protection.outlook.com | 1 record | selector1+selector2 | p=none | unverified | clean | 301 https://naironai.com/ | cloudflare | amber: deliv:blocklist_unverified |
| naironco.com | google | smtp.google.com | 1 record | google p=392 chars | p=none | unverified | clean | 301 https://naironai.com/ | cloudflare | amber: deliv:blocklist_unverified |
| naironconnect.com | microsoft | naironconnect-com.mail.protection.outlook.com | 1 record | selector1+selector2 | p=none | unverified | clean | 301 https://naironai.com/ | cloudflare | amber: deliv:blocklist_unverified |
| naironcrew.com | microsoft | naironcrew-com.mail.protection.outlook.com | 1 record | selector1+selector2 | p=none | unverified | clean | 301 https://naironai.com/ | cloudflare | amber: deliv:blocklist_unverified |
| nairondesk.com | microsoft | nairondesk-com.mail.protection.outlook.com | 1 record | selector1+selector2 | p=none | unverified | clean | 301 https://naironai.com/ | cloudflare | amber: deliv:blocklist_unverified |
| naironedge.com | microsoft | naironedge-com.mail.protection.outlook.com | 1 record | selector1+selector2 | p=none | unverified | clean | 301 https://naironai.com/ | cloudflare | amber: deliv:blocklist_unverified |
| naironflow.com | microsoft | naironflow-com.mail.protection.outlook.com | 1 record | selector1+selector2 | p=none | unverified | clean | 301 https://naironai.com/ | cloudflare | amber: deliv:blocklist_unverified |
| naironglobal.com | google | smtp.google.com | 1 record | google p=392 chars | p=none | unverified | clean | 301 https://naironai.com/ | cloudflare | amber: deliv:blocklist_unverified |
| nairongroup.com | google | smtp.google.com | 1 record | google p=392 chars | p=none | unverified | clean | 301 https://naironai.com/ | cloudflare | amber: deliv:blocklist_unverified |
| naironhouse.com | microsoft | naironhouse-com.mail.protection.outlook.com | 1 record | selector1+selector2 | p=none | unverified | clean | 301 https://naironai.com/ | cloudflare | amber: deliv:blocklist_unverified |
| naironhq.com | microsoft | naironhq-com.mail.protection.outlook.com | 1 record | selector1+selector2 | p=none | unverified | clean | 301 https://naironai.com/ | cloudflare | amber: deliv:blocklist_unverified |
| naironhub.com | google | smtp.google.com | 1 record | google p=392 chars | p=none | unverified | clean | 301 https://naironai.com/ | cloudflare | amber: deliv:blocklist_unverified |
| naironinc.com | google | smtp.google.com | 1 record | google p=392 chars | p=none | unverified | clean | 301 https://naironai.com/ | cloudflare | amber: deliv:blocklist_unverified |
| naironnetwork.com | google | smtp.google.com | 1 record | google p=392 chars | p=none | unverified | clean | 301 https://naironai.com/ | cloudflare | amber: deliv:blocklist_unverified |
| naironops.com | microsoft | naironops-com.mail.protection.outlook.com | 1 record | selector1+selector2 | p=none | unverified | clean | 301 https://naironai.com/ | cloudflare | amber: deliv:blocklist_unverified |
| naironpartners.com | google | smtp.google.com | 1 record | google p=392 chars | p=none | unverified | clean | 301 https://naironai.com/ | cloudflare | amber: deliv:blocklist_unverified |
| naironpath.com | microsoft | naironpath-com.mail.protection.outlook.com | 1 record | selector1+selector2 | p=none | unverified | clean | 301 https://naironai.com/ | cloudflare | amber: deliv:blocklist_unverified |
| naironpoint.com | microsoft | naironpoint-com.mail.protection.outlook.com | 1 record | selector1+selector2 | p=none | unverified | clean | 301 https://naironai.com/ | cloudflare | amber: deliv:blocklist_unverified |
| naironscale.com | microsoft | naironscale-com.mail.protection.outlook.com | 1 record | selector1+selector2 | p=none | unverified | clean | 301 https://naironai.com/ | cloudflare | amber: deliv:blocklist_unverified |
| naironsquad.com | microsoft | naironsquad-com.mail.protection.outlook.com | 1 record | selector1+selector2 | p=none | unverified | clean | 301 https://naironai.com/ | cloudflare | amber: deliv:blocklist_unverified |
| naironstudio.com | google | smtp.google.com | 1 record | google p=392 chars | p=none | unverified | clean | 301 https://naironai.com/ | cloudflare | amber: deliv:blocklist_unverified |
| naironsystems.com | google | smtp.google.com | 1 record | google p=392 chars | p=none | unverified | clean | 301 https://naironai.com/ | cloudflare | amber: deliv:blocklist_unverified |
| naironteam.com | google | smtp.google.com | 1 record | google p=392 chars | p=none | unverified | clean | 301 https://naironai.com/ | cloudflare | amber: deliv:blocklist_unverified |
| naironteams.com | microsoft | naironteams-com.mail.protection.outlook.com | 1 record | selector1+selector2 | p=none | unverified | clean | 301 https://naironai.com/ | cloudflare | amber: deliv:blocklist_unverified |
| naironwave.com | microsoft | naironwave-com.mail.protection.outlook.com | 1 record | selector1+selector2 | p=none | unverified | clean | 301 https://naironai.com/ | cloudflare | amber: deliv:blocklist_unverified |
| naironworks.com | microsoft | naironworks-com.mail.protection.outlook.com | 1 record | selector1+selector2 | p=none | unverified | clean | 301 https://naironai.com/ | cloudflare | amber: deliv:blocklist_unverified |
| naironai.com (brand) | google | aspmx.l.google.com, alt2.aspmx.l.google.com, alt3.aspmx.l.google.com, alt4.aspmx.l.google.com, alt1.aspmx.l.google.com | 1 record | missing | p=none | unverified | clean | n/a (brand) | n/a (brand) | amber: deliv:brand_dkim_missing, deliv:blocklist_unverified |

## Platform daily trend

InboxKit sends and bounces, Smartlead warm-up spam saves, per UTC day.

| Platform | Date | Warm-up sent | Other sent | Hard | Soft | Hard % | Spam saves | Spam-save % |
|---|---|---|---|---|---|---|---|---|
| google | 2026-10-12 | 518 | 390 | 13 | 24 | 1.4% | 0 | 0.0% |
| google | 2026-10-13 | 1324 | 320 | 8 | 59 | 0.5% | 0 | 0.0% |
| google | 2026-10-14 | 1264 | 334 | 13 | 56 | 0.8% | 0 | 0.0% |
| google | 2026-10-15 | 1271 | 197 | 7 | 49 | 0.5% | 28 | 2.4% |
| google | 2026-10-16 | 1244 | 397 | 8 | 34 | 0.5% | 31 | 2.6% |
| google | 2026-10-17 | 1106 | 13 | 2 | 40 | 0.2% | 29 | 2.7% |
| google | 2026-10-18 | 1095 | 22 | 4 | 38 | 0.4% | 28 | 2.6% |
| microsoft | 2026-10-12 | 318 | 3 | 1 | 1 | 0.3% | 6 | 0.4% |
| microsoft | 2026-10-13 | 1128 | 11 | 11 | 1 | 1.0% | 6 | 0.4% |
| microsoft | 2026-10-14 | 1224 | 13 | 11 | 0 | 0.9% | 4 | 0.3% |
| microsoft | 2026-10-15 | 2002 | 13 | 12 | 0 | 0.6% | 8 | 0.5% |
| microsoft | 2026-10-16 | 2157 | 14 | 18 | 0 | 0.8% | 7 | 0.5% |
| microsoft | 2026-10-17 | 1895 | 15 | 18 | 0 | 0.9% | 9 | 0.7% |
| microsoft | 2026-10-18 | 1814 | 22 | 15 | 0 | 0.8% | 5 | 0.4% |

## Worst 10 mailboxes by hard-bounce %

Hard bounces over warm-up plus other sends in the window (InboxKit).

| Mailbox | Platform | Outgoing | Hard | Hard % | Soft | Verdict |
|---|---|---|---|---|---|---|
| luka@nairondesk.com | microsoft | 145 | 4 | 2.8% | 0 | green |
| lukaeric@naironinc.com | google | 170 | 4 | 2.4% | 3 | green |
| lukaeric@nairondesk.com | microsoft | 93 | 2 | 2.1% | 0 | green |
| luka@naironteams.com | microsoft | 97 | 2 | 2.1% | 0 | green |
| luka@naironedge.com | microsoft | 195 | 4 | 2.0% | 0 | amber |
| l.eric@naironpartners.com | google | 156 | 3 | 1.9% | 5 | green |
| luka.e@nairongroup.com | google | 160 | 3 | 1.9% | 3 | green |
| lukaeric@naironhq.com | microsoft | 213 | 4 | 1.9% | 0 | green |
| lukaeric@naironpartners.com | google | 170 | 3 | 1.8% | 0 | green |
| luka.eric@naironpath.com | microsoft | 182 | 3 | 1.6% | 0 | green |

## Worst 10 mailboxes by spam-save %

Smartlead warm-up saves from spam over warm-up sends in the window.

| Mailbox | Platform | Smartlead sent | Spam saves | Spam-save % | Reputation | Verdict |
|---|---|---|---|---|---|---|
| luka.e@getnairon.com | google | 131 | 27 | 20.6% | 79 | red |
| lukaeric@getnairon.com | google | 126 | 24 | 19.1% | 81 | red |
| luka.eric@getnairon.com | google | 132 | 23 | 17.4% | 83 | red |
| l.eric@getnairon.com | google | 126 | 21 | 16.7% | 82 | red |
| luka@getnairon.com | google | 123 | 19 | 15.4% | 85 | red |
| luka@naironwave.com | microsoft | 122 | 2 | 1.6% | 98 | amber |
| luka.eric@naironpoint.com | microsoft | 124 | 2 | 1.6% | 98 | amber |
| luka@naironcrew.com | microsoft | 124 | 2 | 1.6% | 98 | amber |
| luka@naironedge.com | microsoft | 124 | 2 | 1.6% | 98 | amber |
| l.eric@naironpath.com | microsoft | 125 | 2 | 1.6% | 98 | amber |

## Bounce anatomy

Sampled mailboxes: all amber/red on bounces plus the most-bounced per platform; deduplicated by message id.

| Platform | Mailboxes sampled | Events | Hard | Soft | -wup share | Recipient domains | Repeat addresses |
|---|---|---|---|---|---|---|---|
| google | 50 | 360 | 49 | 311 | 0.0% | 146 | 103 |
| microsoft | 43 | 92 | 90 | 2 | 0.0% | 72 | 2 |

### Codes (top 15 per platform plus every emergency-class code; full histogram in the JSON)

| Platform | Code | Count | Own-side | Remote |
|---|---|---|---|---|
| google | 4.4.4 | 205 | - | - |
| google | 4.4.1 | 84 | - | - |
| google | 4.1.1 | 18 | - | - |
| google | 5.7.0 | 8 | - | - |
| google | 5.7.1 | 7 | - | - |
| google | 5.1.10 | 6 | - | - |
| google | 5.2.2 | 5 | - | - |
| google | 5.7.520 | 4 | - | - |
| google | 4.4.3 | 4 | - | - |
| google | 5.4.1 | 4 | - | - |
| google | 5.1.1 | 3 | - | - |
| google | 5.0.0 | 3 | - | - |
| google | 5.4.14 | 3 | - | - |
| google | 5.7.133 | 2 | - | - |
| google | 5.1.2 | 2 | - | - |
| microsoft | 5.4.300 | 61 | - | - |
| microsoft | 5.4.316 | 8 | - | - |
| microsoft | 5.4.311 | 7 | - | - |
| microsoft | 5.7.367 | 4 | - | - |
| microsoft | 5.2.2 | 3 | - | - |
| microsoft | 5.1.1 | 2 | - | - |
| microsoft | 4.1.1 | 2 | - | - |
| microsoft | 5.7.64 | 1 | - | - |
| microsoft | 5.7.1 | 1 | - | - |
| microsoft | 5.0.0 | 1 | - | - |
| microsoft | 5.1.10 | 1 | - | - |
| microsoft | 5.7.520 | 1 | - | - |

### Repeat addresses (top 10 per platform)

| Platform | Address | Bounces |
|---|---|---|
| google | info@xdesignsummit.co | 18 |
| google | jeremy.phelps@pridebornsupport.com | 4 |
| google | solomon@multifamilyconsultantshq.com | 4 |
| google | adamsm@pridebornco.com | 3 |
| google | aidanblandford@ajmarketingresultshub.com | 3 |
| google | antonio.civetta@sigilstaffhunt.com | 3 |
| google | antonio.g.civetta@getstaffsearch.com | 3 |
| google | blandford.a@goajmarketingresults.com | 3 |
| google | cameron-m1@cleanreachsgroups.co | 3 |
| google | chris.lawson@hellobetterclean.com | 3 |
| microsoft | solomon@multifamilyconsultantshq.com | 3 |
| microsoft | info@xdesignsummit.co | 2 |

### Emergency-class codes in window

None in window.

## Campaigns

Counts are the week delta (week = against the previous snapshot).

| Campaign | Status | Basis | Sent | Replies | Reply % | Bounces | Bounce % | Unsubscribes | Verdict |
|---|---|---|---|---|---|---|---|---|---|
| content/Leasing/L1/Agent/11-250/advice | ACTIVE | week | 182 | 5 | 2.8% | 3 | 1.6% | 0 | green |
| content/Leasing/L2/Manager/11-250/advice | ACTIVE | week | 69 | 2 | 2.9% | 1 | 1.4% | 0 | green |
| content/Leasing/L2/Manager/11-250/content | ARCHIVED | week | 0 | 0 | - | 0 | - | 0 | amber |
| content/Leasing/L4/C-suite/11-250/advice | ACTIVE | week | 193 | 4 | 2.1% | 0 | 0.0% | 0 | green |
| content/Maintenance/L2/Coordinator/11-250/content | ARCHIVED | week | 0 | 0 | - | 0 | - | 0 | amber |
| content/Ops/L2/Manager/11-250/content | ARCHIVED | week | 0 | 0 | - | 0 | - | 0 | amber |
| dev-fastreply/mentorship/advice | COMPLETED | week | 0 | 0 | - | 0 | - | 0 | red |
| dev-fastreply/podcast/guest-invite | COMPLETED | week | 0 | 0 | - | 0 | - | 0 | red |
| dev-fastreply/sales/ms-check | COMPLETED | week | 0 | 0 | - | 0 | - | 0 | red |
| dev-fastreply/sales/slow-listing | COMPLETED | week | 3 | 3 | 100.0% | 0 | 0.0% | 0 | red |
| dev-optout/resequence-test | COMPLETED | week | 2 | 0 | 0.0% | 0 | 0.0% | 0 | green |
| dev-referral/L2 | COMPLETED | week | 3 | 0 | 0.0% | 0 | 0.0% | 0 | red |
| dev-referral/L3 | COMPLETED | week | 2 | 0 | 0.0% | 0 | 0.0% | 0 | red |
| dev-referral/L4 | COMPLETED | week | 1 | 0 | 0.0% | 0 | 0.0% | 0 | red |
| mentorship/L4/Owner/11-250/mentorship | ARCHIVED | week | 0 | 0 | - | 0 | - | 0 | amber |
| mentorship/Leasing/L3/Head/11-250/mentorship | ARCHIVED | week | 0 | 0 | - | 0 | - | 0 | amber |
| mentorship/Leasing/L4/C-suite/11-250/advice | ACTIVE | week | 146 | 2 | 1.4% | 1 | 0.7% | 0 | green |
| mentorship/Maintenance/L3/Head/11-250/mentorship | ARCHIVED | week | 0 | 0 | - | 0 | - | 0 | amber |
| mentorship/Ops/L3/Head/11-250/mentorship | ARCHIVED | week | 0 | 0 | - | 0 | - | 0 | amber |
| podcast/L4/Owner/11-250/podcast | ARCHIVED | week | 0 | 0 | - | 0 | - | 0 | amber |
| podcast/Leasing/L3/Head/11-250/guest-invite | ACTIVE | week | 86 | 2 | 2.3% | 1 | 1.2% | 0 | green |
| podcast/Leasing/L3/Head/11-250/podcast | ARCHIVED | week | 0 | 0 | - | 0 | - | 0 | amber |
| podcast/Leasing/L4/C-suite/11-250/guest-invite | ACTIVE | week | 162 | 5 | 3.1% | 1 | 0.6% | 0 | green |
| podcast/Maintenance/L3/Head/11-250/podcast | ARCHIVED | week | 0 | 0 | - | 0 | - | 0 | amber |
| podcast/Ops/L3/Head/11-250/podcast | ARCHIVED | week | 0 | 0 | - | 0 | - | 0 | amber |
| referral/Leasing/L1 | COMPLETED | week | 3 | 0 | 0.0% | 0 | 0.0% | 0 | green |
| referral/Leasing/L4 | COMPLETED | week | 1 | 0 | 0.0% | 0 | 0.0% | 0 | green |
| sales/Leasing/L1/Agent/11-250/intro | ACTIVE | week | 258 | 8 | 3.1% | 7 | 2.7% | 0 | amber |
| sales/Leasing/L2/Manager/11-250/applicant-screening | ARCHIVED | week | 0 | 0 | - | 0 | - | 0 | amber |
| sales/Leasing/L2/Manager/11-250/owner-report | ARCHIVED | week | 0 | 0 | - | 0 | - | 0 | amber |
| sales/Leasing/L2/Manager/11-250/slow-listing | ACTIVE | week | 115 | 4 | 3.5% | 1 | 0.9% | 0 | green |
| sales/Leasing/L2/Manager/11-250/speed-to-lead | ARCHIVED | week | 0 | 0 | - | 0 | - | 0 | amber |
| sales/Leasing/L3/Head/11-250/applicant-screening | ARCHIVED | week | 0 | 0 | - | 0 | - | 0 | amber |
| sales/Leasing/L3/Head/11-250/owner-report | ARCHIVED | week | 0 | 0 | - | 0 | - | 0 | amber |
| sales/Leasing/L3/Head/11-250/slow-listing | ACTIVE | week | 274 | 7 | 2.5% | 1 | 0.4% | 0 | green |
| sales/Leasing/L3/Head/11-250/speed-to-lead | ARCHIVED | week | 0 | 0 | - | 0 | - | 0 | amber |
| sales/Leasing/L4/C-suite/11-250/slow-listing | ACTIVE | week | 328 | 4 | 1.2% | 1 | 0.3% | 0 | green |
| sales/Leasing/L4/Owner/11-250/applicant-screening | ARCHIVED | week | 0 | 0 | - | 0 | - | 0 | amber |
| sales/Leasing/L4/Owner/11-250/owner-report | ARCHIVED | week | 0 | 0 | - | 0 | - | 0 | amber |
| sales/Leasing/L4/Owner/11-250/speed-to-lead | ARCHIVED | week | 0 | 0 | - | 0 | - | 0 | amber |
| sales/Maintenance/L2/Coordinator/11-250/invoice-intake | ARCHIVED | week | 0 | 0 | - | 0 | - | 0 | amber |
| sales/Maintenance/L2/Coordinator/11-250/omnichannel-triage | ARCHIVED | week | 0 | 0 | - | 0 | - | 0 | amber |
| sales/Maintenance/L2/Coordinator/11-250/vendor-follow-up | ARCHIVED | week | 0 | 0 | - | 0 | - | 0 | amber |
| sales/Maintenance/L3/Head/11-250/invoice-intake | ARCHIVED | week | 0 | 0 | - | 0 | - | 0 | amber |
| sales/Maintenance/L3/Head/11-250/omnichannel-triage | ARCHIVED | week | 0 | 0 | - | 0 | - | 0 | amber |
| sales/Maintenance/L3/Head/11-250/vendor-follow-up | ARCHIVED | week | 0 | 0 | - | 0 | - | 0 | amber |
| sales/Maintenance/L4/Owner/11-250/invoice-intake | ARCHIVED | week | 0 | 0 | - | 0 | - | 0 | amber |
| sales/Maintenance/L4/Owner/11-250/omnichannel-triage | ARCHIVED | week | 0 | 0 | - | 0 | - | 0 | amber |
| sales/Maintenance/L4/Owner/11-250/vendor-follow-up | ARCHIVED | week | 0 | 0 | - | 0 | - | 0 | amber |
| sales/Ops/L2/Manager/11-250/owner-reporting | ARCHIVED | week | 0 | 0 | - | 0 | - | 0 | amber |
| sales/Ops/L2/Manager/11-250/triage-escalation | ARCHIVED | week | 0 | 0 | - | 0 | - | 0 | amber |
| sales/Ops/L3/Head/11-250/owner-reporting | ARCHIVED | week | 0 | 0 | - | 0 | - | 0 | amber |
| sales/Ops/L3/Head/11-250/triage-escalation | ARCHIVED | week | 0 | 0 | - | 0 | - | 0 | amber |
| sales/Ops/L4/Owner/11-250/owner-reporting | ARCHIVED | week | 0 | 0 | - | 0 | - | 0 | amber |
| sales/Ops/L4/Owner/11-250/triage-escalation | ARCHIVED | week | 0 | 0 | - | 0 | - | 0 | amber |

### Settings drift

| Campaign | Status | Drift |
|---|---|---|
| dev-fastreply/mentorship/advice | COMPLETED | enable_ai_esp_matching=False (want True) |
| dev-fastreply/podcast/guest-invite | COMPLETED | enable_ai_esp_matching=False (want True) |
| dev-fastreply/sales/ms-check | COMPLETED | enable_ai_esp_matching=False (want True) |
| dev-fastreply/sales/slow-listing | COMPLETED | enable_ai_esp_matching=False (want True) |
| dev-referral/L1 | DRAFTED | enable_ai_esp_matching=False (want True) |
| dev-referral/L2 | COMPLETED | enable_ai_esp_matching=False (want True) |
| dev-referral/L3 | COMPLETED | enable_ai_esp_matching=False (want True) |
| dev-referral/L4 | COMPLETED | enable_ai_esp_matching=False (want True) |

## Placement tests

| Tests on record | Latest |
|---|---|
| 0 | none |

## Week-over-week

Against `tools/ingest/runs/2026-10-12-deliverability.json`.

| Platform | Measure | This week | Previous | Change |
|---|---|---|---|---|
| google | hard_pct | 0.58 | 1.84 | -1.26 |
| google | spam_save_pct | 1.46 | 0.05 | 1.41 |
| google | min_reputation | 79 | 99 | -20 |
| google | red | 5 | 0 | 5 |
| google | amber | 0 | 10 | -10 |
| microsoft | hard_pct | 0.81 | 1.21 | -0.4 |
| microsoft | spam_save_pct | 0.45 | 0.34 | 0.11 |
| microsoft | min_reputation | 98 | 98 | 0 |
| microsoft | red | 0 | 0 | 0 |
| microsoft | amber | 12 | 10 | 2 |

## Findings by reason

Every stop (red) and flag (amber) this run, grouped by reason code.

| Stage | Reason | Band | Count | Examples |
|---|---|---|---|---|
| campaigns | deliv:campaign_settings_drift | red | 7 | dev-fastreply/mentorship/advice, dev-fastreply/podcast/guest-invite, dev-fastreply/sales/ms-check, dev-fastreply/sales/slow-listing ... |
| controls | deliv:blocklist_unverified | red | 1 | dbl:dbltest.com |
| mailboxes | deliv:reputation_low | red | 5 | l.eric@getnairon.com, luka.e@getnairon.com, luka.eric@getnairon.com, luka@getnairon.com ... |
| mailboxes | deliv:spam_saves_high | red | 5 | l.eric@getnairon.com, luka.e@getnairon.com, luka.eric@getnairon.com, luka@getnairon.com ... |
| campaigns | deliv:no_campaign_sends | amber | 38 | content/Leasing/L2/Manager/11-250/content, content/Maintenance/L2/Coordinator/11-250/content, content/Ops/L2/Manager/11-250/content, dev-fastreply/mentorship/advice ... |
| campaigns | deliv:campaign_bounce_amber | amber | 1 | sales/Leasing/L1/Agent/11-250/intro |
| domains | deliv:blocklist_unverified | amber | 30 | getnairon.com, naironapp.com, naironbase.com, naironbridge.com ... |
| domains | deliv:brand_dkim_missing | amber | 1 | naironai.com |
| mailboxes | deliv:spam_saves_amber | amber | 12 | l.eric@naironpath.com, l.eric@naironwave.com, luka.e@naironcrew.com, luka.e@naironhq.com ... |
