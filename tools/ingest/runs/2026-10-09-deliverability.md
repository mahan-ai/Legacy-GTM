# Deliverability data, 2026-10-09 (window 2026-10-02..2026-10-08, 7 days)

Collected by `python3 -m tools.ingest.deliverability`; run report `tools/ingest/runs/2026-10-09-deliverability.json`. Skipped: nothing.

## Summary

Per platform over the window; red = at least one stop, amber = flags only.

| Measure | google | microsoft | Total |
|---|---|---|---|
| Mailboxes | 63 | 80 | 143 |
| Red | 0 | 0 | 0 |
| Amber | 9 | 12 | 21 |
| Green | 54 | 68 | 122 |
| Hard-bounce % | 1.4% | 1.1% | 1.3% |
| Spam-save % | 0.0% | 0.4% | 0.2% |
| Min reputation | 99 | 98 | 98 |

| Check | Value |
|---|---|
| Blocklist controls verified | NO (DBL [], SURBL ['127.0.0.254']) |
| Domains | 30 (green 0, amber 30, red 0) |
| InboxKit calls / failed after retries | 224 / 0 |
| Campaigns arrived | 54 of 58 |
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
| naironai.com (brand) | google | alt2.aspmx.l.google.com, aspmx.l.google.com, alt4.aspmx.l.google.com, alt3.aspmx.l.google.com, alt1.aspmx.l.google.com | 1 record | missing | p=none | unverified | clean | n/a (brand) | n/a (brand) | amber: deliv:brand_dkim_missing, deliv:blocklist_unverified |

## Platform daily trend

InboxKit sends and bounces, Smartlead warm-up spam saves, per UTC day.

| Platform | Date | Warm-up sent | Other sent | Hard | Soft | Hard % | Spam saves | Spam-save % |
|---|---|---|---|---|---|---|---|---|
| google | 2026-10-02 | 2 | 0 | 0 | 5 | 0.0% | 0 | 0.0% |
| google | 2026-10-03 | 1121 | 12 | 15 | 92 | 1.3% | 0 | 0.0% |
| google | 2026-10-04 | 1084 | 19 | 16 | 72 | 1.4% | 0 | 0.0% |
| google | 2026-10-05 | 1235 | 11 | 15 | 68 | 1.2% | 0 | 0.0% |
| google | 2026-10-06 | 856 | 16 | 13 | 28 | 1.5% | 0 | 0.0% |
| google | 2026-10-07 | 0 | 0 | 0 | 0 | - | 0 | 0.0% |
| google | 2026-10-08 | 0 | 0 | 0 | 0 | - | 2 | 0.2% |
| microsoft | 2026-10-02 | 13 | 0 | 0 | 0 | 0.0% | 4 | 0.3% |
| microsoft | 2026-10-03 | 932 | 6 | 11 | 1 | 1.2% | 7 | 0.5% |
| microsoft | 2026-10-04 | 901 | 8 | 8 | 2 | 0.9% | 6 | 0.4% |
| microsoft | 2026-10-05 | 987 | 7 | 14 | 2 | 1.4% | 8 | 0.5% |
| microsoft | 2026-10-06 | 575 | 12 | 7 | 0 | 1.2% | 6 | 0.4% |
| microsoft | 2026-10-07 | 39 | 1 | 0 | 0 | 0.0% | 6 | 0.4% |
| microsoft | 2026-10-08 | 34 | 0 | 0 | 0 | 0.0% | 2 | 0.1% |

## Worst 10 mailboxes by hard-bounce %

Hard bounces over warm-up plus other sends in the window (InboxKit).

| Mailbox | Platform | Outgoing | Hard | Hard % | Soft | Verdict |
|---|---|---|---|---|---|---|
| lukaeric@naironglobal.com | google | 70 | 3 | 4.3% | 8 | amber |
| l.eric@naironco.com | google | 72 | 3 | 4.2% | 4 | amber |
| luka.eric@nairongroup.com | google | 72 | 3 | 4.2% | 6 | amber |
| luka@getnairon.com | google | 72 | 3 | 4.2% | 6 | amber |
| luka.eric@naironstudio.com | google | 73 | 3 | 4.1% | 14 | amber |
| lukaeric@naironapp.com | google | 74 | 3 | 4.0% | 1 | amber |
| luka@naironstudio.com | google | 75 | 3 | 4.0% | 2 | amber |
| luka.e@naironsquad.com | microsoft | 123 | 4 | 3.2% | 0 | amber |
| luka.e@nairondesk.com | microsoft | 63 | 2 | 3.2% | 0 | amber |
| luka.eric@naironnetwork.com | google | 64 | 2 | 3.1% | 0 | amber |

## Worst 10 mailboxes by spam-save %

Smartlead warm-up saves from spam over warm-up sends in the window.

| Mailbox | Platform | Smartlead sent | Spam saves | Spam-save % | Reputation | Verdict |
|---|---|---|---|---|---|---|
| luka.e@naironflow.com | microsoft | 120 | 2 | 1.7% | 99 | amber |
| luka@naironedge.com | microsoft | 121 | 2 | 1.6% | 98 | amber |
| luka@naironhq.com | microsoft | 121 | 2 | 1.6% | 98 | amber |
| luka.e@naironwave.com | microsoft | 122 | 2 | 1.6% | 99 | amber |
| l.eric@naironwave.com | microsoft | 123 | 2 | 1.6% | 99 | amber |
| l.eric@naironpath.com | microsoft | 127 | 2 | 1.6% | 98 | amber |
| luka.e@naironpath.com | microsoft | 130 | 2 | 1.5% | 99 | amber |
| lukaeric@naironpath.com | microsoft | 131 | 2 | 1.5% | 99 | amber |
| luka@naironwave.com | microsoft | 138 | 2 | 1.4% | 99 | amber |
| luka.e@naironedge.com | microsoft | 120 | 1 | 0.8% | 99 | green |

## Bounce anatomy

Sampled mailboxes: all amber/red on bounces plus the most-bounced per platform; deduplicated by message id.

| Platform | Mailboxes sampled | Events | Hard | Soft | -wup share | Recipient domains | Repeat addresses |
|---|---|---|---|---|---|---|---|
| google | 56 | 443 | 86 | 357 | 0.0% | 218 | 124 |
| microsoft | 19 | 51 | 47 | 4 | 0.0% | 44 | 1 |

### Codes (top 15 per platform plus every emergency-class code; full histogram in the JSON)

| Platform | Code | Count | Own-side | Remote |
|---|---|---|---|---|
| google | 4.4.1 | 256 | - | - |
| google | 4.4.4 | 66 | - | - |
| google | 5.1.2 | 53 | - | - |
| google | 4.4.3 | 35 | - | - |
| google | 5.1.10 | 8 | - | - |
| google | 5.7.1 | 7 | - | - |
| google | 5.2.2 | 6 | - | - |
| google | 5.7.520 | 6 | - | - |
| google | 5.4.3 | 3 | - | - |
| google | 5.1.1 | 2 | - | - |
| google | 5.4.1 | 1 | - | - |
| microsoft | 5.4.310 | 11 | - | - |
| microsoft | 5.4.300 | 10 | - | - |
| microsoft | 5.4.316 | 9 | - | - |
| microsoft | 5.2.2 | 6 | - | - |
| microsoft | 4.4.1 | 4 | - | - |
| microsoft | 5.1.10 | 4 | - | - |
| microsoft | 5.4.311 | 3 | - | - |
| microsoft | 5.4.1 | 1 | - | - |
| microsoft | 5.7.367 | 1 | - | - |
| microsoft | 5.4.312 | 1 | - | - |
| microsoft | 5.1.1 | 1 | - | - |

### Repeat addresses (top 10 per platform)

| Platform | Address | Bounces |
|---|---|---|
| google | a.gnizdov@getbeeslive.com | 3 |
| google | akash@imast.solutions | 3 |
| google | andersonrachel@nextrapidlabs.com | 3 |
| google | andrew.fabrizio@sigilstaffhunt.com | 3 |
| google | anthony.franklin@getwegogolf.com | 3 |
| google | beata.kuss@mirageaether.com | 3 |
| google | belle@primaryinboxpilotai.shop | 3 |
| google | buag-eunice@stopping-fraud.com | 3 |
| google | c.burlaza@fernrhapsody.com | 3 |
| google | c.liss@mistlyric.com | 3 |
| microsoft | team@go.launchmold.com | 4 |

### Emergency-class codes in window

None in window.

## Campaigns

Counts are the lifetime / week delta (week = against the previous snapshot).

| Campaign | Status | Basis | Sent | Replies | Reply % | Bounces | Bounce % | Unsubscribes | Verdict |
|---|---|---|---|---|---|---|---|---|---|
| content/Leasing/L1/Agent/11-250/advice | ACTIVE | lifetime | 57 | 0 | 0.0% | 2 | 3.5% | 0 | red |
| content/Leasing/L2/Manager/11-250/advice | ACTIVE | lifetime | 27 | 3 | 11.1% | 3 | 11.1% | 0 | red |
| content/Leasing/L2/Manager/11-250/content | ARCHIVED | week | 0 | 0 | - | 0 | - | 0 | amber |
| content/Leasing/L4/C-suite/11-250/advice | ACTIVE | lifetime | 73 | 2 | 2.7% | 1 | 1.4% | 0 | green |
| content/Maintenance/L2/Coordinator/11-250/content | ARCHIVED | week | 0 | 0 | - | 0 | - | 0 | amber |
| content/Ops/L2/Manager/11-250/content | ARCHIVED | week | 0 | 0 | - | 0 | - | 0 | amber |
| dev-fastreply/mentorship/advice | COMPLETED | lifetime | 5 | 4 | 80.0% | 0 | 0.0% | 0 | red |
| dev-fastreply/podcast/guest-invite | COMPLETED | lifetime | 6 | 6 | 100.0% | 0 | 0.0% | 0 | red |
| dev-fastreply/sales/ms-check | COMPLETED | lifetime | 3 | 3 | 100.0% | 0 | 0.0% | 0 | red |
| dev-fastreply/sales/slow-listing | COMPLETED | lifetime | 6 | 4 | 66.7% | 0 | 0.0% | 0 | red |
| dev-referral/L2 | ACTIVE | lifetime | 2 | 0 | 0.0% | 0 | 0.0% | 0 | red |
| dev-referral/L3 | ACTIVE | lifetime | 1 | 0 | 0.0% | 0 | 0.0% | 0 | red |
| dev-referral/L4 | ACTIVE | lifetime | 1 | 0 | 0.0% | 0 | 0.0% | 0 | red |
| mentorship/L4/Owner/11-250/mentorship | ARCHIVED | week | 0 | 0 | - | 0 | - | 0 | amber |
| mentorship/Leasing/L3/Head/11-250/mentorship | ARCHIVED | week | 0 | 0 | - | 0 | - | 0 | amber |
| mentorship/Leasing/L4/C-suite/11-250/advice | ACTIVE | lifetime | 54 | 4 | 7.4% | 1 | 1.9% | 0 | green |
| mentorship/Maintenance/L3/Head/11-250/mentorship | ARCHIVED | week | 0 | 0 | - | 0 | - | 0 | amber |
| mentorship/Ops/L3/Head/11-250/mentorship | ARCHIVED | week | 0 | 0 | - | 0 | - | 0 | amber |
| podcast/L4/Owner/11-250/podcast | ARCHIVED | week | 0 | 0 | - | 0 | - | 0 | amber |
| podcast/Leasing/L3/Head/11-250/guest-invite | ACTIVE | lifetime | 17 | 1 | 5.9% | 0 | 0.0% | 0 | green |
| podcast/Leasing/L3/Head/11-250/podcast | ARCHIVED | week | 0 | 0 | - | 0 | - | 0 | amber |
| podcast/Leasing/L4/C-suite/11-250/guest-invite | ACTIVE | lifetime | 67 | 5 | 7.5% | 1 | 1.5% | 0 | green |
| podcast/Maintenance/L3/Head/11-250/podcast | ARCHIVED | week | 0 | 0 | - | 0 | - | 0 | amber |
| podcast/Ops/L3/Head/11-250/podcast | ARCHIVED | week | 0 | 0 | - | 0 | - | 0 | amber |
| referral/Leasing/L1 | ACTIVE | lifetime | 1 | 0 | 0.0% | 0 | 0.0% | 0 | green |
| referral/Leasing/L4 | ACTIVE | lifetime | 1 | 0 | 0.0% | 0 | 0.0% | 0 | green |
| sales/Leasing/L1/Agent/11-250/intro | ACTIVE | lifetime | 98 | 8 | 8.2% | 2 | 2.0% | 0 | amber |
| sales/Leasing/L2/Manager/11-250/applicant-screening | ARCHIVED | week | 0 | 0 | - | 0 | - | 0 | amber |
| sales/Leasing/L2/Manager/11-250/owner-report | ARCHIVED | week | 0 | 0 | - | 0 | - | 0 | amber |
| sales/Leasing/L2/Manager/11-250/slow-listing | ACTIVE | lifetime | 49 | 8 | 16.3% | 2 | 4.1% | 0 | red |
| sales/Leasing/L2/Manager/11-250/speed-to-lead | ARCHIVED | week | 0 | 0 | - | 0 | - | 0 | amber |
| sales/Leasing/L3/Head/11-250/applicant-screening | ARCHIVED | week | 0 | 0 | - | 0 | - | 0 | amber |
| sales/Leasing/L3/Head/11-250/owner-report | ARCHIVED | week | 0 | 0 | - | 0 | - | 0 | amber |
| sales/Leasing/L3/Head/11-250/slow-listing | ACTIVE | lifetime | 92 | 5 | 5.4% | 2 | 2.2% | 0 | amber |
| sales/Leasing/L3/Head/11-250/speed-to-lead | ARCHIVED | week | 0 | 0 | - | 0 | - | 0 | amber |
| sales/Leasing/L4/C-suite/11-250/slow-listing | ACTIVE | lifetime | 129 | 4 | 3.1% | 1 | 0.8% | 0 | green |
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
| dev-referral/L2 | ACTIVE | enable_ai_esp_matching=False (want True) |
| dev-referral/L3 | ACTIVE | enable_ai_esp_matching=False (want True) |
| dev-referral/L4 | ACTIVE | enable_ai_esp_matching=False (want True) |

## Placement tests

| Tests on record | Latest |
|---|---|
| 0 | none |

## Week-over-week

Against `tools/ingest/runs/2026-09-29-deliverability-baseline.json`.

| Platform | Measure | This week | Previous | Change |
|---|---|---|---|---|
| google | hard_pct | 1.35 | 9.71 | -8.36 |
| google | spam_save_pct | 0.02 | 0.01 | 0.01 |
| google | min_reputation | 99 | 99 | 0 |
| google | red | 0 | 48 | -48 |
| google | amber | 9 | 14 | -5 |
| microsoft | hard_pct | 1.14 | 1.23 | -0.09 |
| microsoft | spam_save_pct | 0.38 | 0.23 | 0.15 |
| microsoft | min_reputation | 98 | 98 | 0 |
| microsoft | red | 0 | 0 | 0 |
| microsoft | amber | 12 | 8 | 4 |

## Findings by reason

Every stop (red) and flag (amber) this run, grouped by reason code.

| Stage | Reason | Band | Count | Examples |
|---|---|---|---|---|
| campaigns | deliv:campaign_settings_drift | red | 7 | dev-fastreply/mentorship/advice, dev-fastreply/podcast/guest-invite, dev-fastreply/sales/ms-check, dev-fastreply/sales/slow-listing ... |
| campaigns | deliv:campaign_bounce_high | red | 3 | content/Leasing/L1/Agent/11-250/advice, content/Leasing/L2/Manager/11-250/advice, sales/Leasing/L2/Manager/11-250/slow-listing |
| controls | deliv:blocklist_unverified | red | 1 | dbl:dbltest.com |
| campaigns | deliv:no_campaign_sends | amber | 35 | content/Leasing/L2/Manager/11-250/content, content/Maintenance/L2/Coordinator/11-250/content, content/Ops/L2/Manager/11-250/content, mentorship/L4/Owner/11-250/mentorship ... |
| campaigns | deliv:campaign_bounce_amber | amber | 2 | sales/Leasing/L1/Agent/11-250/intro, sales/Leasing/L3/Head/11-250/slow-listing |
| domains | deliv:blocklist_unverified | amber | 30 | getnairon.com, naironapp.com, naironbase.com, naironbridge.com ... |
| domains | deliv:brand_dkim_missing | amber | 1 | naironai.com |
| mailboxes | deliv:hard_bounce_amber | amber | 12 | l.eric@naironco.com, l.eric@naironscale.com, luka.e@nairondesk.com, luka.e@naironsquad.com ... |
| mailboxes | deliv:spam_saves_amber | amber | 9 | l.eric@naironpath.com, l.eric@naironwave.com, luka.e@naironflow.com, luka.e@naironpath.com ... |
