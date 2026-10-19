# 2026-10-19 — Microsoft mailboxes go live, getnairon.com pulled

Luka: "i believe we now have our microsoft emails warmed up. please do everything that needs to
get done to improve deliverability and assign these email addresses to smartlead etc." Then
"check every detail like are they getting provider matched on all campaigns", then "go do it"
(schedule the ramp).

## What changed (all live, all read back)

| # | Change | Where |
|---|---|---|
| 1 | Microsoft allowed into the campaign pool | `tools/ingest/fleet_config.json` `pool.platforms_allowed` = google + microsoft |
| 2 | Microsoft entry ramp starts today: 2/day now, 3 from 10-22, 4 from 10-25, 5 from 10-28 | `fleet_config.json` `platforms.microsoft.min_days_in_warmup` 21 → 31 (= today's warm-up day) |
| 3 | 80 Microsoft mailboxes set 5 → 2/day in Smartlead | `tools/ingest/runs/2026-10-19-limits-ms-entry-1019.json` |
| 4 | getnairon.com (5 Google mailboxes) removed from every campaign | Smartlead `DELETE /campaigns/{id}/email-accounts` |
| 5 | Every campaign (15) now holds the same 138 senders: 58 Google + 80 Microsoft | Smartlead, read back per campaign |
| 6 | 12-minute minimum gap between sends from the same mailbox, all 143 | Smartlead `time_to_wait_in_mins` (10-12 report, decision 3) |
| 7 | The ramp runs by itself, daily, until 10-29 | launchd `com.nairon.gtm-fleet-ramp` on Luka's Mac → `~/bin/gtm-fleet-ramp.sh` → `fleet limits --apply`; log `~/Library/Logs/gtm-fleet-ramp.log` |

## Why (the evidence)

- **Microsoft placement fixed itself.** Free seed test 11:23 UTC: one mailbox per Microsoft domain
  (16) plus 4 Google controls and getnairon, each to a Google seed (lukaeric@naironteam.com,
  lukaeric@naironapp.com) and a Microsoft seed (luka@naironworks.com). **32 of 32 Microsoft first
  touches landed in Inbox**, to both Google and Microsoft recipients. On 10-09 it was 4 of 5 in
  spam. Warm-up: Microsoft reputation 98–100 %, spam saves 0.45 %. (Exchange Inbox folder ids end
  `AAIBDAAAAA==`; Junk ends `AAIBIgAAAA==`.)
- **getnairon.com went bad on 10-15.** All 5 mailboxes jumped from 0 to 15–20 % warm-up spam
  saves, reputation 79–85, below the pool's existing 90 % gate. It was our busiest sender. Its
  warm-up stays on; it rejoins when reputation is back above 90. (Its seed emails today still
  landed in Inbox; the warm-up signal is the early warning.)
- **Microsoft was already attached to the 10 active campaigns at 5/day** (not by this session) but
  had sent to no prospect yet. Limits were cut to 2 before Monday's 09:00 Detroit send window.

## Settings audit (every campaign, every mailbox)

- **Campaigns (15):** ESP (provider) matching ON in all; plain text; open + click tracking off;
  stop on reply; 12 min between emails; Mon–Fri 09:00–18:00 America/Detroit, starts staggered 5 min;
  follow-up share 30 % (Luka's 10-12 call); step delays correct.
- **Mailboxes (138 in the pool):** sender name "Luka Eric", BCC crm@naironai.com, SMTP + IMAP
  connected, warm-up ACTIVE, reputation 98–100 %, no signature (October copy signs in the body).
- **InboxKit:** all 143 renewed through 11-17/18.
- **Microsoft 2-minute reply check** (`inbox_check.py`, prod EventBridge every 2 min) is already
  reading all 80 Microsoft mailboxes.

## Open (Luka's call, nothing done)

1. ESP matching is a preference: Microsoft will sometimes write to Gmail prospects (today's seed
   test says that's fine).
2. Leads first written from getnairon get their follow-ups from another mailbox now.
3. No campaign has a bounce auto-pause threshold.
4. referral/Leasing/L1 and L4 are COMPLETED in Smartlead; check fast reply reopens them.
5. Luka's headshot is on the 63 Google mailboxes only, not the 80 Microsoft.

## Gotchas learned

- Pool assignment (`instantly_setup`) only ADDS senders; removing needs
  `DELETE /campaigns/{id}/email-accounts` with `{"email_account_ids": [...]}`.
- `instantly_setup` reports an empty pool (`pool:no_signature`) while the Campaigns tab holds
  LinkedIn rows (no email copy section, so the signature rule switches on). Known gap.
- `POST /email-accounts/{id}` `time_to_wait_in_mins` lands, but the single-account GET doesn't
  return it; the list read (`minTimeToWaitInMins`) does.

## Records

- Decision: `context/process/decisions.md` (2026-10-19 Microsoft entry).
- Ledger: `context/process/loop-ledger.md` (2026-10-19 12:30 and 13:55 rows).
- Collector run: `tools/ingest/runs/2026-10-19-deliverability.{json,md}`.
- Commits: `ca41beec`, `0f206395`, and this file.
