# Deliverability data, 2026-11-16 (window 2026-11-09..2026-11-15, 7 days)

Collected by `python3 -m tools.ingest.deliverability`; run report `tools/ingest/runs/2026-11-16-deliverability.json`. Skipped: nothing.

## Summary

Per platform over the window; red = at least one stop, amber = flags only.

| Measure | google | microsoft | Total |
|---|---|---|---|
| Mailboxes | 63 | 80 | 143 |
| Red | 5 | 70 | 75 |
| Amber | 12 | 7 | 19 |
| Green | 46 | 3 | 49 |
| Hard-bounce % | 1.3% | 0.7% | 1.1% |
| Spam-save % | 0.4% | 4.9% | 2.9% |
| Min reputation | 93 | 88 | 88 |

| Check | Value |
|---|---|
| Blocklist controls verified | yes (DBL ['127.0.1.2'], SURBL ['127.0.0.254']) |
| Domains | 30 (green 0, amber 1, red 29) |
| InboxKit calls / failed after retries | 225 / 0 |
| Campaigns arrived | 68 of 76 |
| Ledger | balanced |

## Domains

One row per domain; brand domains skip the redirect and nameserver checks.

| Domain | Platform | MX | SPF | DKIM | DMARC | DBL | SURBL | Redirect | NS | Verdict |
|---|---|---|---|---|---|---|---|---|---|---|
| getnairon.com | google | smtp.google.com | 1 record | google p=392 chars | p=none | listed | clean | 301 https://naironai.com/ | cloudflare | red: deliv:dbl_listed |
| naironapp.com | google | smtp.google.com | 1 record | google p=392 chars | p=none | listed | clean | 301 https://riverwelldata.com/ | cloudflare | red: deliv:dbl_listed, deliv:redirect_broken |
| naironbase.com | google | smtp.google.com | 1 record | google p=392 chars | p=none | clean | clean | 301 https://riverwelldata.com/ | cloudflare | red: deliv:redirect_broken |
| naironbridge.com | microsoft | naironbridge-com.mail.protection.outlook.com | 1 record | selector1+selector2 | p=none | clean | clean | 301 https://riverwelldata.com/ | cloudflare | red: deliv:redirect_broken |
| naironco.com | google | smtp.google.com | 1 record | google p=392 chars | p=none | listed | clean | 301 https://riverwelldata.com/ | cloudflare | red: deliv:dbl_listed, deliv:redirect_broken |
| naironconnect.com | microsoft | naironconnect-com.mail.protection.outlook.com | 1 record | selector1+selector2 | p=none | clean | clean | 301 https://riverwelldata.com/ | cloudflare | red: deliv:redirect_broken |
| naironcrew.com | microsoft | naironcrew-com.mail.protection.outlook.com | 1 record | selector1+selector2 | p=none | clean | clean | 301 https://riverwelldata.com/ | cloudflare | red: deliv:redirect_broken |
| nairondesk.com | microsoft | nairondesk-com.mail.protection.outlook.com | 1 record | selector1+selector2 | p=none | clean | clean | 301 https://riverwelldata.com/ | cloudflare | red: deliv:redirect_broken |
| naironedge.com | microsoft | naironedge-com.mail.protection.outlook.com | 1 record | selector1+selector2 | p=none | clean | clean | 301 https://riverwelldata.com/ | cloudflare | red: deliv:redirect_broken |
| naironflow.com | microsoft | naironflow-com.mail.protection.outlook.com | 1 record | selector1+selector2 | p=none | clean | clean | 301 https://riverwelldata.com/ | cloudflare | red: deliv:redirect_broken |
| naironglobal.com | google | smtp.google.com | 1 record | google p=392 chars | p=none | listed | clean | 301 https://riverwelldata.com/ | cloudflare | red: deliv:dbl_listed, deliv:redirect_broken |
| nairongroup.com | google | smtp.google.com | 1 record | google p=392 chars | p=none | clean | clean | 301 https://riverwelldata.com/ | cloudflare | red: deliv:redirect_broken |
| naironhouse.com | microsoft | naironhouse-com.mail.protection.outlook.com | 1 record | selector1+selector2 | p=none | clean | clean | 301 https://riverwelldata.com/ | cloudflare | red: deliv:redirect_broken |
| naironhq.com | microsoft | naironhq-com.mail.protection.outlook.com | 1 record | selector1+selector2 | p=none | clean | clean | 301 https://riverwelldata.com/ | cloudflare | red: deliv:redirect_broken |
| naironhub.com | google | smtp.google.com | 1 record | google p=392 chars | p=none | listed | clean | 301 https://riverwelldata.com/ | cloudflare | red: deliv:dbl_listed, deliv:redirect_broken |
| naironinc.com | google | smtp.google.com | 1 record | google p=392 chars | p=none | listed | clean | 301 https://riverwelldata.com/ | cloudflare | red: deliv:dbl_listed, deliv:redirect_broken |
| naironnetwork.com | google | smtp.google.com | 1 record | google p=392 chars | p=none | listed | clean | 301 https://riverwelldata.com/ | cloudflare | red: deliv:dbl_listed, deliv:redirect_broken |
| naironops.com | microsoft | naironops-com.mail.protection.outlook.com | 1 record | selector1+selector2 | p=none | clean | clean | 301 https://riverwelldata.com/ | cloudflare | red: deliv:redirect_broken |
| naironpartners.com | google | smtp.google.com | 1 record | google p=392 chars | p=none | clean | clean | 301 https://riverwelldata.com/ | cloudflare | red: deliv:redirect_broken |
| naironpath.com | microsoft | naironpath-com.mail.protection.outlook.com | 1 record | selector1+selector2 | p=none | clean | clean | 301 https://riverwelldata.com/ | cloudflare | red: deliv:redirect_broken |
| naironpoint.com | microsoft | naironpoint-com.mail.protection.outlook.com | 1 record | selector1+selector2 | p=none | clean | clean | 301 https://riverwelldata.com/ | cloudflare | red: deliv:redirect_broken |
| naironscale.com | microsoft | naironscale-com.mail.protection.outlook.com | 1 record | selector1+selector2 | p=none | clean | clean | 301 https://riverwelldata.com/ | cloudflare | red: deliv:redirect_broken |
| naironsquad.com | microsoft | naironsquad-com.mail.protection.outlook.com | 1 record | selector1+selector2 | p=none | clean | clean | 301 https://riverwelldata.com/ | cloudflare | red: deliv:redirect_broken |
| naironstudio.com | google | smtp.google.com | 1 record | google p=392 chars | p=none | listed | clean | 301 https://riverwelldata.com/ | cloudflare | red: deliv:dbl_listed, deliv:redirect_broken |
| naironsystems.com | google | smtp.google.com | 1 record | google p=392 chars | p=none | clean | clean | 301 https://riverwelldata.com/ | cloudflare | red: deliv:redirect_broken |
| naironteam.com | google | smtp.google.com | 1 record | google p=392 chars | p=none | clean | clean | 301 https://riverwelldata.com/ | cloudflare | red: deliv:redirect_broken |
| naironteams.com | microsoft | naironteams-com.mail.protection.outlook.com | 1 record | selector1+selector2 | p=none | clean | clean | 301 https://riverwelldata.com/ | cloudflare | red: deliv:redirect_broken |
| naironwave.com | microsoft | naironwave-com.mail.protection.outlook.com | 1 record | selector1+selector2 | p=none | clean | clean | 301 https://riverwelldata.com/ | cloudflare | red: deliv:redirect_broken |
| naironworks.com | microsoft | naironworks-com.mail.protection.outlook.com | 1 record | selector1+selector2 | p=none | clean | clean | 301 https://riverwelldata.com/ | cloudflare | red: deliv:redirect_broken |
| naironai.com (brand) | google | alt1.aspmx.l.google.com, alt4.aspmx.l.google.com, aspmx.l.google.com, alt2.aspmx.l.google.com, alt3.aspmx.l.google.com | 1 record | missing | p=none | clean | clean | n/a (brand) | n/a (brand) | amber: deliv:brand_dkim_missing |

## Platform daily trend

InboxKit sends and bounces, Smartlead warm-up spam saves, per UTC day.

| Platform | Date | Warm-up sent | Other sent | Hard | Soft | Hard % | Spam saves | Spam-save % |
|---|---|---|---|---|---|---|---|---|
| google | 2026-11-09 | 500 | 3 | 6 | 26 | 1.2% | 10 | 0.9% |
| google | 2026-11-10 | 1087 | 3 | 12 | 29 | 1.1% | 10 | 1.0% |
| google | 2026-11-11 | 1139 | 6 | 15 | 26 | 1.3% | 10 | 0.9% |
| google | 2026-11-12 | 1117 | 10 | 13 | 22 | 1.1% | 1 | 0.1% |
| google | 2026-11-13 | 1180 | 20 | 14 | 21 | 1.2% | 1 | 0.1% |
| google | 2026-11-14 | 1112 | 8 | 22 | 23 | 2.0% | 1 | 0.1% |
| google | 2026-11-15 | 1090 | 9 | 14 | 25 | 1.3% | 0 | 0.0% |
| microsoft | 2026-11-09 | 277 | 1 | 3 | 0 | 1.1% | 56 | 4.1% |
| microsoft | 2026-11-10 | 630 | 7 | 5 | 0 | 0.8% | 55 | 4.0% |
| microsoft | 2026-11-11 | 655 | 3 | 6 | 0 | 0.9% | 69 | 5.1% |
| microsoft | 2026-11-12 | 586 | 1 | 7 | 0 | 1.2% | 65 | 4.8% |
| microsoft | 2026-11-13 | 645 | 4 | 2 | 0 | 0.3% | 74 | 5.1% |
| microsoft | 2026-11-14 | 677 | 5 | 2 | 0 | 0.3% | 73 | 5.3% |
| microsoft | 2026-11-15 | 712 | 2 | 6 | 0 | 0.8% | 78 | 5.7% |

## Worst 10 mailboxes by hard-bounce %

Hard bounces over warm-up plus other sends in the window (InboxKit).

| Mailbox | Platform | Outgoing | Hard | Hard % | Soft | Verdict |
|---|---|---|---|---|---|---|
| luka.e@naironapp.com | google | 111 | 7 | 6.3% | 6 | amber |
| luka@naironapp.com | google | 111 | 5 | 4.5% | 0 | amber |
| luka.eric@naironapp.com | google | 112 | 5 | 4.5% | 3 | amber |
| luka@naironhub.com | google | 121 | 5 | 4.1% | 2 | amber |
| luka.e@getnairon.com | google | 111 | 4 | 3.6% | 5 | amber |
| l.eric@naironhub.com | google | 112 | 4 | 3.6% | 2 | amber |
| luka.eric@naironstudio.com | google | 113 | 4 | 3.5% | 7 | amber |
| l.eric@naironstudio.com | google | 114 | 4 | 3.5% | 3 | amber |
| luka@naironnetwork.com | google | 114 | 4 | 3.5% | 6 | amber |
| luka.e@naironhub.com | google | 117 | 4 | 3.4% | 0 | amber |

## Worst 10 mailboxes by spam-save %

Smartlead warm-up saves from spam over warm-up sends in the window.

| Mailbox | Platform | Smartlead sent | Spam saves | Spam-save % | Reputation | Verdict |
|---|---|---|---|---|---|---|
| luka@naironconnect.com | microsoft | 124 | 15 | 12.1% | 88 | red |
| luka@naironwave.com | microsoft | 113 | 12 | 10.6% | 89 | red |
| lukaeric@naironops.com | microsoft | 124 | 11 | 8.9% | 91 | red |
| l.eric@naironwave.com | microsoft | 115 | 10 | 8.7% | 91 | red |
| luka.eric@naironhq.com | microsoft | 117 | 10 | 8.6% | 92 | red |
| lukaeric@naironflow.com | microsoft | 121 | 10 | 8.3% | 92 | red |
| luka.eric@naironpath.com | microsoft | 122 | 10 | 8.2% | 92 | red |
| luka.eric@naironconnect.com | microsoft | 124 | 10 | 8.1% | 91 | red |
| lukaeric@naironwave.com | microsoft | 112 | 9 | 8.0% | 92 | red |
| luka.eric@naironops.com | microsoft | 126 | 10 | 7.9% | 92 | red |

## Bounce anatomy

Sampled mailboxes: all amber/red on bounces plus the most-bounced per platform; deduplicated by message id.

| Platform | Mailboxes sampled | Events | Hard | Soft | -wup share | Recipient domains | Repeat addresses |
|---|---|---|---|---|---|---|---|
| google | 57 | 284 | 100 | 184 | 0.0% | 128 | 87 |
| microsoft | 19 | 32 | 32 | 0 | 0.0% | 31 | 0 |

### Codes (top 15 per platform plus every emergency-class code; full histogram in the JSON)

| Platform | Code | Count | Own-side | Remote |
|---|---|---|---|---|
| google | 4.4.1 | 82 | - | - |
| google | 5.7.1 | 76 | - | - |
| google | 4.4.4 | 72 | - | - |
| google | 5.7.0 | 15 | - | - |
| google | 4.4.3 | 14 | - | - |
| google | 4.7.1 | 8 | - | - |
| google | 4.3.2 | 5 | - | - |
| google | 5.7.520 | 4 | - | - |
| google | 5.0.0 | 2 | - | - |
| google | 4.1.1 | 1 | - | - |
| google | 4.4.2 | 1 | - | - |
| google | 5.1.10 | 1 | - | - |
| google | 4.2.2 | 1 | - | - |
| google | 5.1.351 | 1 | - | - |
| google | 5.1.1 | 1 | - | - |
| microsoft | 5.4.300 | 18 | - | - |
| microsoft | 5.4.311 | 9 | - | - |
| microsoft | 5.4.317 | 1 | - | - |
| microsoft | 5.7.367 | 1 | - | - |
| microsoft | 5.4.312 | 1 | - | - |
| microsoft | 5.7.520 | 1 | - | - |
| microsoft | 5.1.1 | 1 | - | - |

### Repeat addresses (top 10 per platform)

| Platform | Address | Bounces |
|---|---|---|
| google | a.hardonniere@local-clients.com | 3 |
| google | alexandra.hoey@axerosolutions.org | 3 |
| google | alison.b@agencyworkplacescertified.com | 3 |
| google | asher.armstrong@email.techmaster60.com | 3 |
| google | b-sally@govessel.co | 3 |
| google | beatrice.b@innovazione.glasscockpits.com | 3 |
| google | beatriz@beatrizceballos.online | 3 |
| google | brie.davis@connect-itilite.com | 3 |
| google | couturier@team-goarc.com | 3 |
| google | daniela.rossi@heycleanrebellion.com | 3 |

### Emergency-class codes in window

None in window.

## Campaigns

Counts are the lifetime / week delta (week = against the previous snapshot).

| Campaign | Status | Basis | Sent | Replies | Reply % | Bounces | Bounce % | Unsubscribes | Verdict |
|---|---|---|---|---|---|---|---|---|---|
| content/Leasing/L1/Agent/11-250/advice | PAUSED | week | 168 | 1 | 0.6% | 2 | 1.2% | 0 | green |
| content/Leasing/L2/Manager/11-250/advice | PAUSED | week | 58 | 2 | 3.5% | 0 | 0.0% | 0 | green |
| content/Leasing/L2/Manager/11-250/content | ARCHIVED | week | 0 | 0 | - | 0 | - | 0 | amber |
| content/Leasing/L4/C-suite/11-250/advice | PAUSED | week | 214 | 4 | 1.9% | 1 | 0.5% | 0 | green |
| content/Maintenance/L2/Coordinator/11-250/content | ARCHIVED | week | 0 | 0 | - | 0 | - | 0 | amber |
| content/Ops/L2/Manager/11-250/content | ARCHIVED | week | 0 | 0 | - | 0 | - | 0 | amber |
| dev-e2e/sales/magnet | COMPLETED | lifetime | 51 | 9 | 17.6% | 0 | 0.0% | 0 | red |
| dev-e2e/sales/probe | COMPLETED | lifetime | 3 | 1 | 33.3% | 0 | 0.0% | 0 | red |
| dev-e2e/sales/probe-active-g | COMPLETED | lifetime | 2 | 2 | 100.0% | 0 | 0.0% | 0 | red |
| dev-e2e/sales/probe-active-m | COMPLETED | lifetime | 2 | 2 | 100.0% | 0 | 0.0% | 0 | red |
| dev-e2e/sales/probe-paused-g | PAUSED | lifetime | 1 | 1 | 100.0% | 0 | 0.0% | 0 | red |
| dev-e2e/sales/probe-paused-m | PAUSED | lifetime | 1 | 1 | 100.0% | 0 | 0.0% | 0 | red |
| dev-e2e/sales/readback-check | COMPLETED | lifetime | 2 | 1 | 50.0% | 0 | 0.0% | 0 | red |
| dev-e2e/sales/render-check | COMPLETED | lifetime | 0 | 0 | - | 0 | - | 0 | red |
| dev-fastreply/mentorship/advice | COMPLETED | week | 0 | 0 | - | 0 | - | 0 | red |
| dev-fastreply/podcast/guest-invite | COMPLETED | week | 0 | 0 | - | 0 | - | 0 | red |
| dev-fastreply/sales/ms-check | COMPLETED | week | 0 | 0 | - | 0 | - | 0 | red |
| dev-fastreply/sales/slow-listing | COMPLETED | week | 0 | 0 | - | 0 | - | 0 | red |
| dev-optout/resequence-test | COMPLETED | week | 0 | 0 | - | 0 | - | 0 | amber |
| dev-referral/L2 | COMPLETED | week | 0 | 0 | - | 0 | - | 0 | red |
| dev-referral/L3 | COMPLETED | week | 0 | 0 | - | 0 | - | 0 | red |
| dev-referral/L4 | COMPLETED | week | 0 | 0 | - | 0 | - | 0 | red |
| mentorship/L4/Owner/11-250/mentorship | ARCHIVED | week | 0 | 0 | - | 0 | - | 0 | amber |
| mentorship/Leasing/L3/Head/11-250/mentorship | ARCHIVED | week | 0 | 0 | - | 0 | - | 0 | amber |
| mentorship/Leasing/L4/C-suite/11-250/advice | PAUSED | week | 158 | 1 | 0.6% | 0 | 0.0% | 0 | green |
| mentorship/Maintenance/L3/Head/11-250/mentorship | ARCHIVED | week | 0 | 0 | - | 0 | - | 0 | amber |
| mentorship/Ops/L3/Head/11-250/mentorship | ARCHIVED | week | 0 | 0 | - | 0 | - | 0 | amber |
| podcast/L4/Owner/11-250/podcast | ARCHIVED | week | 0 | 0 | - | 0 | - | 0 | amber |
| podcast/Leasing/L3/Head/11-250/guest-invite | PAUSED | week | 63 | 0 | 0.0% | 1 | 1.6% | 0 | green |
| podcast/Leasing/L3/Head/11-250/podcast | ARCHIVED | week | 0 | 0 | - | 0 | - | 0 | amber |
| podcast/Leasing/L4/C-suite/11-250/guest-invite | PAUSED | week | 157 | 5 | 3.2% | 0 | 0.0% | 0 | green |
| podcast/Maintenance/L3/Head/11-250/podcast | ARCHIVED | week | 0 | 0 | - | 0 | - | 0 | amber |
| podcast/Ops/L3/Head/11-250/podcast | ARCHIVED | week | 0 | 0 | - | 0 | - | 0 | amber |
| referral/Leasing/L1 | COMPLETED | week | 0 | 0 | - | 0 | - | 0 | amber |
| referral/Leasing/L3 | COMPLETED | week | 2 | 0 | 0.0% | 0 | 0.0% | 0 | green |
| referral/Leasing/L4 | COMPLETED | week | 0 | 0 | - | 0 | - | 0 | amber |
| riverwell/buyers | ACTIVE | lifetime | 34 | 5 | 14.7% | 0 | 0.0% | 0 | green |
| riverwell/dev-sellers | PAUSED | lifetime | 11 | 8 | 72.7% | 0 | 0.0% | 0 | red |
| sales/Leasing/L1/Agent/11-250/intro | PAUSED | week | 316 | 6 | 1.9% | 4 | 1.3% | 0 | green |
| sales/Leasing/L2/Manager/11-250/applicant-screening | ARCHIVED | week | 0 | 0 | - | 0 | - | 0 | amber |
| sales/Leasing/L2/Manager/11-250/owner-report | ARCHIVED | week | 0 | 0 | - | 0 | - | 0 | amber |
| sales/Leasing/L2/Manager/11-250/slow-listing | PAUSED | week | 117 | 1 | 0.8% | 3 | 2.6% | 0 | amber |
| sales/Leasing/L2/Manager/11-250/speed-to-lead | ARCHIVED | week | 0 | 0 | - | 0 | - | 0 | amber |
| sales/Leasing/L3/Head/11-250/applicant-screening | ARCHIVED | week | 0 | 0 | - | 0 | - | 0 | amber |
| sales/Leasing/L3/Head/11-250/magnet | COMPLETED | lifetime | 25 | 1 | 4.0% | 0 | 0.0% | 0 | green |
| sales/Leasing/L3/Head/11-250/owner-report | ARCHIVED | week | 0 | 0 | - | 0 | - | 0 | amber |
| sales/Leasing/L3/Head/11-250/slow-listing | PAUSED | week | 311 | 9 | 2.9% | 0 | 0.0% | 0 | green |
| sales/Leasing/L3/Head/11-250/speed-to-lead | ARCHIVED | week | 0 | 0 | - | 0 | - | 0 | amber |
| sales/Leasing/L4/C-suite/11-250/magnet | COMPLETED | lifetime | 13 | 1 | 7.7% | 0 | 0.0% | 0 | green |
| sales/Leasing/L4/C-suite/11-250/slow-listing | PAUSED | week | 422 | 3 | 0.7% | 4 | 0.9% | 0 | green |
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
| dev-e2e/sales/magnet | COMPLETED | enable_ai_esp_matching=False (want True) |
| dev-e2e/sales/probe | COMPLETED | enable_ai_esp_matching=False (want True) |
| dev-e2e/sales/probe-active-g | COMPLETED | enable_ai_esp_matching=False (want True) |
| dev-e2e/sales/probe-active-m | COMPLETED | enable_ai_esp_matching=False (want True) |
| dev-e2e/sales/probe-paused-g | PAUSED | enable_ai_esp_matching=False (want True) |
| dev-e2e/sales/probe-paused-m | PAUSED | enable_ai_esp_matching=False (want True) |
| dev-e2e/sales/readback-check | COMPLETED | enable_ai_esp_matching=False (want True) |
| dev-e2e/sales/render-check | COMPLETED | enable_ai_esp_matching=False (want True) |
| dev-e2e/sales/unpush-check | DRAFTED | enable_ai_esp_matching=False (want True) |
| dev-fastreply/mentorship/advice | COMPLETED | enable_ai_esp_matching=False (want True) |
| dev-fastreply/podcast/guest-invite | COMPLETED | enable_ai_esp_matching=False (want True) |
| dev-fastreply/sales/ms-check | COMPLETED | enable_ai_esp_matching=False (want True) |
| dev-fastreply/sales/slow-listing | COMPLETED | enable_ai_esp_matching=False (want True) |
| dev-referral/L1 | DRAFTED | enable_ai_esp_matching=False (want True) |
| dev-referral/L2 | COMPLETED | enable_ai_esp_matching=False (want True) |
| dev-referral/L3 | COMPLETED | enable_ai_esp_matching=False (want True) |
| dev-referral/L4 | COMPLETED | enable_ai_esp_matching=False (want True) |
| riverwell/dev-sellers | PAUSED | send_as_plain_text=False (want True) |
| riverwell/sellers | DRAFTED | send_as_plain_text=False (want True) |
| riverwell/sellers-me | DRAFTED | send_as_plain_text=False (want True) |

## Placement tests

| Tests on record | Latest |
|---|---|
| 0 | none |

## Week-over-week

Against `tools/ingest/runs/2026-10-19-deliverability.json`.

| Platform | Measure | This week | Previous | Change |
|---|---|---|---|---|
| google | hard_pct | 1.32 | 0.58 | 0.74 |
| google | spam_save_pct | 0.44 | 1.46 | -1.02 |
| google | min_reputation | 93 | 79 | 14 |
| google | red | 5 | 5 | 0 |
| google | amber | 12 | 0 | 12 |
| microsoft | hard_pct | 0.74 | 0.81 | -0.07 |
| microsoft | spam_save_pct | 4.89 | 0.45 | 4.44 |
| microsoft | min_reputation | 88 | 98 | -10 |
| microsoft | red | 70 | 0 | 70 |
| microsoft | amber | 7 | 12 | -5 |

## Findings by reason

Every stop (red) and flag (amber) this run, grouped by reason code.

| Stage | Reason | Band | Count | Examples |
|---|---|---|---|---|
| campaigns | deliv:campaign_settings_drift | red | 16 | dev-e2e/sales/magnet, dev-e2e/sales/probe, dev-e2e/sales/probe-active-g, dev-e2e/sales/probe-active-m ... |
| domains | deliv:redirect_broken | red | 28 | naironapp.com, naironbase.com, naironbridge.com, naironco.com ... |
| domains | deliv:dbl_listed | red | 8 | getnairon.com, naironapp.com, naironco.com, naironglobal.com ... |
| mailboxes | deliv:spam_saves_high | red | 75 | l.eric@naironconnect.com, l.eric@nairondesk.com, l.eric@naironedge.com, l.eric@naironflow.com ... |
| mailboxes | deliv:reputation_low | red | 35 | l.eric@naironedge.com, l.eric@naironpartners.com, l.eric@naironpath.com, l.eric@naironteams.com ... |
| campaigns | deliv:no_campaign_sends | amber | 46 | content/Leasing/L2/Manager/11-250/content, content/Maintenance/L2/Coordinator/11-250/content, content/Ops/L2/Manager/11-250/content, dev-e2e/sales/render-check ... |
| campaigns | deliv:campaign_bounce_amber | amber | 1 | sales/Leasing/L2/Manager/11-250/slow-listing |
| domains | deliv:brand_dkim_missing | amber | 1 | naironai.com |
| mailboxes | deliv:reputation_amber | amber | 22 | l.eric@naironconnect.com, l.eric@nairondesk.com, l.eric@naironflow.com, l.eric@naironops.com ... |
| mailboxes | deliv:hard_bounce_amber | amber | 11 | l.eric@naironhub.com, l.eric@naironstudio.com, luka.e@getnairon.com, luka.e@naironapp.com ... |
| mailboxes | deliv:spam_saves_amber | amber | 8 | l.eric@naironbridge.com, l.eric@nairongroup.com, luka.e@naironhq.com, luka.e@naironteams.com ... |
