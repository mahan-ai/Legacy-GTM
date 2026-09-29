# Deliverability data, 2026-09-29 (window 2026-09-22..2026-09-28, 7 days)

Collected by `python3 -m tools.ingest.deliverability`; run report `tools/ingest/runs/2026-09-29-deliverability-baseline.json`. Skipped: nothing.

## Summary

Per platform over the window; red = at least one stop, amber = flags only.

| Measure | google | microsoft | Total |
|---|---|---|---|
| Mailboxes | 63 | 80 | 143 |
| Red | 48 | 0 | 48 |
| Amber | 14 | 8 | 22 |
| Green | 1 | 72 | 73 |
| Hard-bounce % | 9.7% | 1.2% | 3.7% |
| Spam-save % | 0.0% | 0.2% | 0.1% |
| Min reputation | 99 | 98 | 98 |

| Check | Value |
|---|---|
| Blocklist controls verified | yes (DBL ['127.0.1.2'], SURBL ['127.0.0.254']) |
| Domains | 30 (green 29, amber 1, red 0) |
| InboxKit calls / failed after retries | 263 / 0 |
| Campaigns arrived | 0 of 35 |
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
| naironai.com (brand) | google | aspmx.l.google.com, alt3.aspmx.l.google.com, alt4.aspmx.l.google.com, alt1.aspmx.l.google.com, alt2.aspmx.l.google.com | 1 record | missing | p=none | clean | clean | n/a (brand) | n/a (brand) | amber: deliv:brand_dkim_missing |

## Platform daily trend

InboxKit sends and bounces, Smartlead warm-up spam saves, per UTC day.

| Platform | Date | Warm-up sent | Other sent | Hard | Soft | Hard % | Spam saves | Spam-save % |
|---|---|---|---|---|---|---|---|---|
| google | 2026-09-22 | 747 | 1 | 66 | 37 | 8.8% | 0 | 0.0% |
| google | 2026-09-23 | 1352 | 14 | 163 | 81 | 11.9% | 0 | 0.0% |
| google | 2026-09-24 | 1393 | 8 | 138 | 88 | 9.8% | 0 | 0.0% |
| google | 2026-09-25 | 1422 | 9 | 136 | 90 | 9.5% | 0 | 0.0% |
| google | 2026-09-26 | 1202 | 2 | 136 | 100 | 11.3% | 1 | 0.1% |
| google | 2026-09-27 | 1224 | 7 | 139 | 114 | 11.3% | 0 | 0.0% |
| google | 2026-09-28 | 1381 | 12 | 74 | 108 | 5.3% | 0 | 0.0% |
| microsoft | 2026-09-22 | 2287 | 3 | 20 | 0 | 0.9% | 1 | 0.1% |
| microsoft | 2026-09-23 | 3476 | 21 | 36 | 0 | 1.0% | 2 | 0.1% |
| microsoft | 2026-09-24 | 3573 | 16 | 37 | 0 | 1.0% | 3 | 0.2% |
| microsoft | 2026-09-25 | 3548 | 13 | 55 | 0 | 1.5% | 3 | 0.2% |
| microsoft | 2026-09-26 | 3078 | 17 | 46 | 0 | 1.5% | 8 | 0.6% |
| microsoft | 2026-09-27 | 3073 | 14 | 53 | 0 | 1.7% | 5 | 0.4% |
| microsoft | 2026-09-28 | 2495 | 15 | 18 | 0 | 0.7% | 2 | 0.1% |

## Worst 10 mailboxes by hard-bounce %

Hard bounces over warm-up plus other sends in the window (InboxKit).

| Mailbox | Platform | Outgoing | Hard | Hard % | Soft | Verdict |
|---|---|---|---|---|---|---|
| luka@naironglobal.com | google | 146 | 25 | 17.1% | 7 | red |
| luka.eric@getnairon.com | google | 135 | 19 | 14.1% | 10 | red |
| l.eric@nairongroup.com | google | 143 | 20 | 14.0% | 6 | red |
| luka.eric@naironnetwork.com | google | 149 | 19 | 12.8% | 8 | red |
| luka.e@getnairon.com | google | 134 | 17 | 12.7% | 4 | red |
| luka@naironstudio.com | google | 142 | 18 | 12.7% | 14 | red |
| luka@naironinc.com | google | 136 | 17 | 12.5% | 7 | red |
| luka.eric@naironbase.com | google | 129 | 16 | 12.4% | 11 | red |
| luka.eric@naironsystems.com | google | 146 | 18 | 12.3% | 17 | red |
| lukaeric@naironinc.com | google | 130 | 16 | 12.3% | 5 | red |

## Worst 10 mailboxes by spam-save %

Smartlead warm-up saves from spam over warm-up sends in the window.

| Mailbox | Platform | Smartlead sent | Spam saves | Spam-save % | Reputation | Verdict |
|---|---|---|---|---|---|---|
| l.eric@naironhouse.com | microsoft | 125 | 2 | 1.6% | 98 | amber |
| luka@naironpath.com | microsoft | 125 | 2 | 1.6% | 98 | amber |
| l.eric@naironops.com | microsoft | 126 | 2 | 1.6% | 98 | amber |
| luka@naironbridge.com | microsoft | 130 | 2 | 1.5% | 98 | amber |
| luka.e@naironpath.com | microsoft | 133 | 2 | 1.5% | 98 | amber |
| luka.eric@naironpath.com | microsoft | 122 | 1 | 0.8% | 99 | green |
| l.eric@naironwave.com | microsoft | 125 | 1 | 0.8% | 99 | green |
| luka@naironcrew.com | microsoft | 125 | 1 | 0.8% | 99 | green |
| luka.eric@naironedge.com | microsoft | 127 | 1 | 0.8% | 99 | green |
| lukaeric@naironcrew.com | microsoft | 126 | 1 | 0.8% | 99 | green |

## Bounce anatomy

Sampled mailboxes: all amber/red on bounces plus the most-bounced per platform; deduplicated by message id.

| Platform | Mailboxes sampled | Events | Hard | Soft | -wup share | Recipient domains | Repeat addresses |
|---|---|---|---|---|---|---|---|
| google | 63 | 1544 | 896 | 648 | 37.8% | 1072 | 243 |
| microsoft | 50 | 225 | 225 | 0 | 25.8% | 178 | 7 |

### Codes (top 15 per platform plus every emergency-class code; full histogram in the JSON)

| Platform | Code | Count | Own-side | Remote |
|---|---|---|---|---|
| google | 5.1.2 | 723 | - | - |
| google | 4.4.1 | 256 | - | - |
| google | 4.4.3 | 221 | - | - |
| google | 4.4.4 | 121 | - | - |
| google | 5.1.1 | 110 | - | - |
| google | 4.7.1 | 45 | - | - |
| google | 5.4.3 | 26 | - | - |
| google | 5.7.1 | 14 | - | - |
| google | 5.1.10 | 13 | - | - |
| google | 5.7.0 | 3 | - | - |
| google | 4.7.0 | 3 | - | - |
| google | 5.7.233 | 2 | - | - |
| google | 5.7.520 | 2 | - | - |
| google | 4.4.2 | 1 | - | - |
| google | 5.2.2 | 1 | - | - |
| microsoft | 5.4.300 | 72 | - | - |
| microsoft | 5.1.2 | 56 | - | - |
| microsoft | 5.4.316 | 37 | - | - |
| microsoft | 5.1.1 | 23 | - | - |
| microsoft | 5.4.312 | 8 | - | - |
| microsoft | 5.4.310 | 7 | - | - |
| microsoft | 5.1.10 | 4 | - | - |
| microsoft | 5.7.708 | 3 | 0 | 3 |
| microsoft | 5.7.520 | 2 | - | - |
| microsoft | 5.4.311 | 2 | - | - |
| microsoft | 5.7.1 | 2 | - | - |
| microsoft | 5.1.3 | 2 | - | - |
| microsoft | 5.2.2 | 2 | - | - |
| microsoft | 5.4.1 | 2 | - | - |
| microsoft | 5.0.350 | 2 | - | - |

### Repeat addresses (top 10 per platform)

| Platform | Address | Bounces |
|---|---|---|
| google | jonas@peakbask.com | 7 |
| google | chris@plasticsurgeryguide.shop | 6 |
| google | elyca@smartblueink.com | 6 |
| google | mariana_pinhei@mycapsulestudio.com | 6 |
| google | montolio@cleanblueinc.com | 6 |
| google | bhavesh@precisio.info | 5 |
| google | elyca@solidblueinkzentech.com | 5 |
| google | pplannerr@revuzonetwork.com | 4 |
| google | abhinav@startcaseinflow.com | 3 |
| google | addie.ejz@phenologixai.live | 3 |
| microsoft | angel@joininterpretia.com | 3 |
| microsoft | ahmad.a@medirectmd.link | 2 |
| microsoft | chrismccarthy@hellozoomr.com | 2 |
| microsoft | kanishk@hirewithgrowthescalators.co.in | 2 |
| microsoft | ku_go@inboxnavdrive.info | 2 |
| microsoft | pa.plan@revuzonetwork.com | 2 |
| microsoft | plann.p@revuzonetwork.com | 2 |

### Emergency-class codes in window

Own-side = our tenant or IP blocked (red); remote = one recipient's tenant refused our IP (amber).

| Mailbox | Platform | Code | Date | Recipient | Side | Basis |
|---|---|---|---|---|---|---|
| l.eric@naironhq.com | microsoft | 5.7.708 | 2026-09-27 | antonio.obras@asesoriaobras.cl | remote | region CHLP298 != sender INDP287 |
| lukaeric@naironsquad.com | microsoft | 5.7.708 | 2026-09-27 | ars.proyectos@asesoriaobras.cl | remote | region CHLP298 != sender INDP287 |
| luka@naironpoint.com | microsoft | 5.7.708 | 2026-09-28 | rm@supervisiondeobras.com | remote | region ESPP292 != sender INDP287 |

## Campaigns

No campaign arrived this window: no campaign sends in window (35 campaigns: 35 DRAFTED).

### Settings drift

All 35 campaigns match the expected settings.

## Placement tests

| Tests on record | Latest |
|---|---|
| 0 | none |

## Week-over-week

No previous deliverability snapshot; this run is the baseline.

## Findings by reason

Every stop (red) and flag (amber) this run, grouped by reason code.

| Stage | Reason | Band | Count | Examples |
|---|---|---|---|---|
| mailboxes | deliv:hard_bounce_high | red | 48 | l.eric@naironapp.com, l.eric@nairongroup.com, l.eric@naironpartners.com, l.eric@naironstudio.com ... |
| domains | deliv:brand_dkim_missing | amber | 1 | naironai.com |
| mailboxes | deliv:hard_bounce_amber | amber | 14 | l.eric@getnairon.com, l.eric@naironbase.com, l.eric@naironco.com, l.eric@naironhub.com ... |
| mailboxes | deliv:spam_saves_amber | amber | 5 | l.eric@naironhouse.com, l.eric@naironops.com, luka.e@naironpath.com, luka@naironbridge.com ... |
| mailboxes | deliv:remote_ip_refused | amber | 3 | l.eric@naironhq.com, luka@naironpoint.com, lukaeric@naironsquad.com |
