# Deliverability data, 2026-10-12 (window 2026-10-05..2026-10-11, 7 days)

Collected by `python3 -m tools.ingest.deliverability`; run report `tools/ingest/runs/2026-10-12-deliverability.json`. Skipped: nothing.

## Summary

Per platform over the window; red = at least one stop, amber = flags only.

| Measure | google | microsoft | Total |
|---|---|---|---|
| Mailboxes | 63 | 80 | 143 |
| Red | 0 | 0 | 0 |
| Amber | 10 | 10 | 20 |
| Green | 53 | 70 | 123 |
| Hard-bounce % | 1.8% | 1.2% | 1.7% |
| Spam-save % | 0.1% | 0.3% | 0.2% |
| Min reputation | 99 | 98 | 98 |

| Check | Value |
|---|---|
| Blocklist controls verified | yes (DBL ['127.0.1.2'], SURBL ['127.0.0.254']) |
| Domains | 30 (green 29, amber 1, red 0) |
| InboxKit calls / failed after retries | 232 / 0 |
| Campaigns arrived | 55 of 59 |
| Ledger | balanced |

## Domains

One row per domain; brand domains skip the redirect and nameserver checks.

| Domain | Platform | MX | SPF | DKIM | DMARC | DBL | SURBL | Redirect | NS | Verdict |
|---|---|---|---|---|---|---|---|---|---|---|
| getnairon.com | google | smtp.google.com | 1 record | google p=392 chars | p=none | clean | clean | 301 https://naironai.com/ | cloudflare | green |
| naironapp.com | google | smtp.google.com | 1 record | google p=392 chars | p=none | clean | clean | 301 https://naironai.com/ | cloudflare | green |
| naironbase.com | google | smtp.google.com | 1 record | google p=392 chars | p=none | clean | clean | 301 https://naironai.com/ | cloudflare | green |
| naironbridge.com | microsoft | naironbridge-com.mail.protection.outlook.com | 1 record | selector1+selector2 | p=none | clean | clean | 301 https://naironai.com/ | cloudflare | green |
| naironco.com | google | smtp.google.com | 1 record | google p=392 chars | p=none | clean | clean | 301 https://naironai.com/ | cloudflare | green |
| naironconnect.com | microsoft | naironconnect-com.mail.protection.outlook.com | 1 record | selector1+selector2 | p=none | clean | clean | 301 https://naironai.com/ | cloudflare | green |
| naironcrew.com | microsoft | naironcrew-com.mail.protection.outlook.com | 1 record | selector1+selector2 | p=none | clean | clean | 301 https://naironai.com/ | cloudflare | green |
| nairondesk.com | microsoft | nairondesk-com.mail.protection.outlook.com | 1 record | selector1+selector2 | p=none | clean | clean | 301 https://naironai.com/ | cloudflare | green |
| naironedge.com | microsoft | naironedge-com.mail.protection.outlook.com | 1 record | selector1+selector2 | p=none | clean | clean | 301 https://naironai.com/ | cloudflare | green |
| naironflow.com | microsoft | naironflow-com.mail.protection.outlook.com | 1 record | selector1+selector2 | p=none | clean | clean | 301 https://naironai.com/ | cloudflare | green |
| naironglobal.com | google | smtp.google.com | 1 record | google p=392 chars | p=none | clean | clean | 301 https://naironai.com/ | cloudflare | green |
| nairongroup.com | google | smtp.google.com | 1 record | google p=392 chars | p=none | clean | clean | 301 https://naironai.com/ | cloudflare | green |
| naironhouse.com | microsoft | naironhouse-com.mail.protection.outlook.com | 1 record | selector1+selector2 | p=none | clean | clean | 301 https://naironai.com/ | cloudflare | green |
| naironhq.com | microsoft | naironhq-com.mail.protection.outlook.com | 1 record | selector1+selector2 | p=none | clean | clean | 301 https://naironai.com/ | cloudflare | green |
| naironhub.com | google | smtp.google.com | 1 record | google p=392 chars | p=none | clean | clean | 301 https://naironai.com/ | cloudflare | green |
| naironinc.com | google | smtp.google.com | 1 record | google p=392 chars | p=none | clean | clean | 301 https://naironai.com/ | cloudflare | green |
| naironnetwork.com | google | smtp.google.com | 1 record | google p=392 chars | p=none | clean | clean | 301 https://naironai.com/ | cloudflare | green |
| naironops.com | microsoft | naironops-com.mail.protection.outlook.com | 1 record | selector1+selector2 | p=none | clean | clean | 301 https://naironai.com/ | cloudflare | green |
| naironpartners.com | google | smtp.google.com | 1 record | google p=392 chars | p=none | clean | clean | 301 https://naironai.com/ | cloudflare | green |
| naironpath.com | microsoft | naironpath-com.mail.protection.outlook.com | 1 record | selector1+selector2 | p=none | clean | clean | 301 https://naironai.com/ | cloudflare | green |
| naironpoint.com | microsoft | naironpoint-com.mail.protection.outlook.com | 1 record | selector1+selector2 | p=none | clean | clean | 301 https://naironai.com/ | cloudflare | green |
| naironscale.com | microsoft | naironscale-com.mail.protection.outlook.com | 1 record | selector1+selector2 | p=none | clean | clean | 301 https://naironai.com/ | cloudflare | green |
| naironsquad.com | microsoft | naironsquad-com.mail.protection.outlook.com | 1 record | selector1+selector2 | p=none | clean | clean | 301 https://naironai.com/ | cloudflare | green |
| naironstudio.com | google | smtp.google.com | 1 record | google p=392 chars | p=none | clean | clean | 301 https://naironai.com/ | cloudflare | green |
| naironsystems.com | google | smtp.google.com | 1 record | google p=392 chars | p=none | clean | clean | 301 https://naironai.com/ | cloudflare | green |
| naironteam.com | google | smtp.google.com | 1 record | google p=392 chars | p=none | clean | clean | 301 https://naironai.com/ | cloudflare | green |
| naironteams.com | microsoft | naironteams-com.mail.protection.outlook.com | 1 record | selector1+selector2 | p=none | clean | clean | 301 https://naironai.com/ | cloudflare | green |
| naironwave.com | microsoft | naironwave-com.mail.protection.outlook.com | 1 record | selector1+selector2 | p=none | clean | clean | 301 https://naironai.com/ | cloudflare | green |
| naironworks.com | microsoft | naironworks-com.mail.protection.outlook.com | 1 record | selector1+selector2 | p=none | clean | clean | 301 https://naironai.com/ | cloudflare | green |
| naironai.com (brand) | google | alt3.aspmx.l.google.com, alt1.aspmx.l.google.com, alt2.aspmx.l.google.com, alt4.aspmx.l.google.com, aspmx.l.google.com | 1 record | missing | p=none | clean | clean | n/a (brand) | n/a (brand) | amber: deliv:brand_dkim_missing |

## Platform daily trend

InboxKit sends and bounces, Smartlead warm-up spam saves, per UTC day.

| Platform | Date | Warm-up sent | Other sent | Hard | Soft | Hard % | Spam saves | Spam-save % |
|---|---|---|---|---|---|---|---|---|
| google | 2026-10-05 | 682 | 6 | 11 | 37 | 1.6% | 0 | 0.0% |
| google | 2026-10-06 | 1202 | 89 | 20 | 50 | 1.6% | 0 | 0.0% |
| google | 2026-10-07 | 1201 | 80 | 40 | 47 | 3.1% | 0 | 0.0% |
| google | 2026-10-08 | 1224 | 192 | 24 | 57 | 1.7% | 2 | 0.2% |
| google | 2026-10-09 | 1465 | 660 | 48 | 81 | 2.3% | 1 | 0.1% |
| google | 2026-10-10 | 1686 | 52 | 37 | 93 | 2.1% | 0 | 0.0% |
| google | 2026-10-11 | 1724 | 35 | 9 | 82 | 0.5% | 1 | 0.1% |
| microsoft | 2026-10-05 | 643 | 6 | 8 | 2 | 1.2% | 8 | 0.5% |
| microsoft | 2026-10-06 | 934 | 16 | 9 | 1 | 0.9% | 6 | 0.4% |
| microsoft | 2026-10-07 | 926 | 21 | 13 | 3 | 1.4% | 6 | 0.4% |
| microsoft | 2026-10-08 | 785 | 16 | 15 | 1 | 1.9% | 2 | 0.1% |
| microsoft | 2026-10-09 | 0 | 0 | 0 | 0 | - | 5 | 0.3% |
| microsoft | 2026-10-10 | 90 | 0 | 1 | 0 | 1.1% | 3 | 0.2% |
| microsoft | 2026-10-11 | 360 | 9 | 0 | 1 | 0.0% | 5 | 0.4% |

## Worst 10 mailboxes by hard-bounce %

Hard bounces over warm-up plus other sends in the window (InboxKit).

| Mailbox | Platform | Outgoing | Hard | Hard % | Soft | Verdict |
|---|---|---|---|---|---|---|
| luka.eric@naironnetwork.com | google | 140 | 7 | 5.0% | 2 | amber |
| l.eric@naironnetwork.com | google | 146 | 7 | 4.8% | 8 | amber |
| luka.eric@naironglobal.com | google | 125 | 5 | 4.0% | 6 | amber |
| luka.e@naironinc.com | google | 158 | 6 | 3.8% | 13 | amber |
| luka.eric@naironinc.com | google | 183 | 6 | 3.3% | 0 | amber |
| l.eric@naironflow.com | microsoft | 157 | 5 | 3.2% | 0 | amber |
| luka.e@nairondesk.com | microsoft | 127 | 4 | 3.1% | 0 | amber |
| luka.eric@naironpartners.com | google | 162 | 5 | 3.1% | 7 | amber |
| lukaeric@naironstudio.com | google | 162 | 5 | 3.1% | 7 | amber |
| luka.eric@naironstudio.com | google | 131 | 4 | 3.0% | 15 | amber |

## Worst 10 mailboxes by spam-save %

Smartlead warm-up saves from spam over warm-up sends in the window.

| Mailbox | Platform | Smartlead sent | Spam saves | Spam-save % | Reputation | Verdict |
|---|---|---|---|---|---|---|
| luka@naironhq.com | microsoft | 124 | 2 | 1.6% | 98 | amber |
| luka.e@naironedge.com | microsoft | 125 | 2 | 1.6% | 98 | amber |
| luka@naironedge.com | microsoft | 126 | 2 | 1.6% | 98 | amber |
| l.eric@naironops.com | microsoft | 127 | 2 | 1.6% | 98 | amber |
| l.eric@naironpath.com | microsoft | 127 | 2 | 1.6% | 98 | amber |
| luka@naironops.com | microsoft | 127 | 2 | 1.6% | 98 | amber |
| lukaeric@nairondesk.com | microsoft | 129 | 2 | 1.6% | 98 | amber |
| luka.e@naironwave.com | microsoft | 130 | 2 | 1.5% | 98 | amber |
| l.eric@nairongroup.com | google | 120 | 1 | 0.8% | 99 | green |
| luka.e@naironbridge.com | microsoft | 121 | 1 | 0.8% | 99 | green |

## Bounce anatomy

Sampled mailboxes: all amber/red on bounces plus the most-bounced per platform; deduplicated by message id.

| Platform | Mailboxes sampled | Events | Hard | Soft | -wup share | Recipient domains | Repeat addresses |
|---|---|---|---|---|---|---|---|
| google | 60 | 541 | 157 | 384 | 0.0% | 240 | 132 |
| microsoft | 22 | 56 | 50 | 6 | 0.0% | 48 | 2 |

### Codes (top 15 per platform plus every emergency-class code; full histogram in the JSON)

| Platform | Code | Count | Own-side | Remote |
|---|---|---|---|---|
| google | 4.4.1 | 237 | - | - |
| google | 4.4.4 | 129 | - | - |
| google | 5.1.2 | 103 | - | - |
| google | 5.1.10 | 14 | - | - |
| google | 4.4.3 | 10 | - | - |
| google | 5.1.1 | 9 | - | - |
| google | 4.1.1 | 8 | - | - |
| google | 5.7.1 | 6 | - | - |
| google | 5.7.0 | 5 | - | - |
| google | 5.2.2 | 3 | - | - |
| google | 5.7.520 | 3 | - | - |
| google | 5.4.1 | 3 | - | - |
| google | 5.7.133 | 2 | - | - |
| google | 5.1.3 | 1 | - | - |
| google | 5.7.911 | 1 | - | - |
| microsoft | 5.4.310 | 15 | - | - |
| microsoft | 5.4.300 | 14 | - | - |
| microsoft | 5.1.10 | 5 | - | - |
| microsoft | 5.4.311 | 4 | - | - |
| microsoft | 5.4.316 | 4 | - | - |
| microsoft | 4.4.1 | 3 | - | - |
| microsoft | 4.1.1 | 3 | - | - |
| microsoft | 5.4.312 | 3 | - | - |
| microsoft | 5.0.350 | 2 | - | - |
| microsoft | 5.2.2 | 2 | - | - |
| microsoft | 5.1.1 | 1 | - | - |

### Repeat addresses (top 10 per platform)

| Platform | Address | Bounces |
|---|---|---|
| google | info@xdesignsummit.co | 8 |
| google | sammy.sheston@jubileegossamer.com | 4 |
| google | a.a.flynn@sigilstaffhunt.com | 3 |
| google | ablandford@joinajmarketingresults.com | 3 |
| google | adolfo@workforceconsult.info | 3 |
| google | aidan-blandford@goajmarketingresults.com | 3 |
| google | akashjoshi@imast.ltd | 3 |
| google | alesia.mooney@samplesdepot.co | 3 |
| google | alesya.f@teamtalently.com | 3 |
| google | alex@marketpilot.website | 3 |
| microsoft | info@xdesignsummit.co | 3 |
| microsoft | team@go.launchmold.com | 3 |

### Emergency-class codes in window

None in window.

## Campaigns

Counts are the lifetime / week delta (week = against the previous snapshot).

| Campaign | Status | Basis | Sent | Replies | Reply % | Bounces | Bounce % | Unsubscribes | Verdict |
|---|---|---|---|---|---|---|---|---|---|
| content/Leasing/L1/Agent/11-250/advice | ACTIVE | week | 2 | 0 | 0.0% | 0 | 0.0% | 0 | green |
| content/Leasing/L2/Manager/11-250/advice | ACTIVE | week | 0 | 0 | - | 0 | - | 0 | amber |
| content/Leasing/L2/Manager/11-250/content | ARCHIVED | week | 0 | 0 | - | 0 | - | 0 | amber |
| content/Leasing/L4/C-suite/11-250/advice | ACTIVE | week | 0 | 0 | - | 0 | - | 0 | amber |
| content/Maintenance/L2/Coordinator/11-250/content | ARCHIVED | week | 0 | 0 | - | 0 | - | 0 | amber |
| content/Ops/L2/Manager/11-250/content | ARCHIVED | week | 0 | 0 | - | 0 | - | 0 | amber |
| dev-fastreply/mentorship/advice | COMPLETED | week | 0 | 0 | - | 0 | - | 0 | red |
| dev-fastreply/podcast/guest-invite | COMPLETED | week | 0 | 0 | - | 0 | - | 0 | red |
| dev-fastreply/sales/ms-check | COMPLETED | week | 0 | 0 | - | 0 | - | 0 | red |
| dev-fastreply/sales/slow-listing | COMPLETED | week | 0 | 0 | - | 0 | - | 0 | red |
| dev-optout/resequence-test | ACTIVE | lifetime | 4 | 0 | 0.0% | 0 | 0.0% | 0 | green |
| dev-referral/L2 | ACTIVE | week | 1 | 1 | 100.0% | 0 | 0.0% | 0 | red |
| dev-referral/L3 | ACTIVE | week | 1 | 0 | 0.0% | 0 | 0.0% | 0 | red |
| dev-referral/L4 | ACTIVE | week | 0 | 0 | - | 0 | - | 0 | red |
| mentorship/L4/Owner/11-250/mentorship | ARCHIVED | week | 0 | 0 | - | 0 | - | 0 | amber |
| mentorship/Leasing/L3/Head/11-250/mentorship | ARCHIVED | week | 0 | 0 | - | 0 | - | 0 | amber |
| mentorship/Leasing/L4/C-suite/11-250/advice | ACTIVE | week | 0 | 0 | - | 0 | - | 0 | amber |
| mentorship/Maintenance/L3/Head/11-250/mentorship | ARCHIVED | week | 0 | 0 | - | 0 | - | 0 | amber |
| mentorship/Ops/L3/Head/11-250/mentorship | ARCHIVED | week | 0 | 0 | - | 0 | - | 0 | amber |
| podcast/L4/Owner/11-250/podcast | ARCHIVED | week | 0 | 0 | - | 0 | - | 0 | amber |
| podcast/Leasing/L3/Head/11-250/guest-invite | ACTIVE | week | 0 | 0 | - | 0 | - | 0 | amber |
| podcast/Leasing/L3/Head/11-250/podcast | ARCHIVED | week | 0 | 0 | - | 0 | - | 0 | amber |
| podcast/Leasing/L4/C-suite/11-250/guest-invite | ACTIVE | week | 0 | 0 | - | 0 | - | 0 | amber |
| podcast/Maintenance/L3/Head/11-250/podcast | ARCHIVED | week | 0 | 0 | - | 0 | - | 0 | amber |
| podcast/Ops/L3/Head/11-250/podcast | ARCHIVED | week | 0 | 0 | - | 0 | - | 0 | amber |
| referral/Leasing/L1 | ACTIVE | week | 0 | 0 | - | 0 | - | 0 | amber |
| referral/Leasing/L4 | ACTIVE | week | 0 | 0 | - | 0 | - | 0 | amber |
| sales/Leasing/L1/Agent/11-250/intro | ACTIVE | week | 0 | 0 | - | 0 | - | 0 | amber |
| sales/Leasing/L2/Manager/11-250/applicant-screening | ARCHIVED | week | 0 | 0 | - | 0 | - | 0 | amber |
| sales/Leasing/L2/Manager/11-250/owner-report | ARCHIVED | week | 0 | 0 | - | 0 | - | 0 | amber |
| sales/Leasing/L2/Manager/11-250/slow-listing | ACTIVE | week | 0 | 0 | - | 0 | - | 0 | amber |
| sales/Leasing/L2/Manager/11-250/speed-to-lead | ARCHIVED | week | 0 | 0 | - | 0 | - | 0 | amber |
| sales/Leasing/L3/Head/11-250/applicant-screening | ARCHIVED | week | 0 | 0 | - | 0 | - | 0 | amber |
| sales/Leasing/L3/Head/11-250/owner-report | ARCHIVED | week | 0 | 0 | - | 0 | - | 0 | amber |
| sales/Leasing/L3/Head/11-250/slow-listing | ACTIVE | week | 0 | 0 | - | 0 | - | 0 | amber |
| sales/Leasing/L3/Head/11-250/speed-to-lead | ARCHIVED | week | 0 | 0 | - | 0 | - | 0 | amber |
| sales/Leasing/L4/C-suite/11-250/slow-listing | ACTIVE | week | 0 | 0 | - | 0 | - | 0 | amber |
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

Against `tools/ingest/runs/2026-10-09-deliverability.json`.

| Platform | Measure | This week | Previous | Change |
|---|---|---|---|---|
| google | hard_pct | 1.84 | 1.35 | 0.49 |
| google | spam_save_pct | 0.05 | 0.02 | 0.03 |
| google | min_reputation | 99 | 99 | 0 |
| google | red | 0 | 0 | 0 |
| google | amber | 10 | 9 | 1 |
| microsoft | hard_pct | 1.21 | 1.14 | 0.07 |
| microsoft | spam_save_pct | 0.34 | 0.38 | -0.04 |
| microsoft | min_reputation | 98 | 98 | 0 |
| microsoft | red | 0 | 0 | 0 |
| microsoft | amber | 10 | 12 | -2 |

## Findings by reason

Every stop (red) and flag (amber) this run, grouped by reason code.

| Stage | Reason | Band | Count | Examples |
|---|---|---|---|---|
| campaigns | deliv:campaign_settings_drift | red | 7 | dev-fastreply/mentorship/advice, dev-fastreply/podcast/guest-invite, dev-fastreply/sales/ms-check, dev-fastreply/sales/slow-listing ... |
| campaigns | deliv:no_campaign_sends | amber | 51 | content/Leasing/L2/Manager/11-250/advice, content/Leasing/L2/Manager/11-250/content, content/Leasing/L4/C-suite/11-250/advice, content/Maintenance/L2/Coordinator/11-250/content ... |
| domains | deliv:brand_dkim_missing | amber | 1 | naironai.com |
| mailboxes | deliv:hard_bounce_amber | amber | 12 | l.eric@naironflow.com, l.eric@naironnetwork.com, luka.e@nairondesk.com, luka.e@naironinc.com ... |
| mailboxes | deliv:spam_saves_amber | amber | 8 | l.eric@naironops.com, l.eric@naironpath.com, luka.e@naironedge.com, luka.e@naironwave.com ... |
