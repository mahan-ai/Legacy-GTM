# 13 · Email capacity ramp: zero to 1,000 sends a day on InboxKit (2026-09-17)

Decision: `decisions.md` 2026-09-17 (InboxKit; target 1,000 a day, 30,000 a month). Vendor evidence:
`../research/email-infrastructure-vendors-2026-09-17.md`. Deliverability rules: `../research/email-deliverability-playbook-2026-09-17.md`.

## Sizing

| Quantity | Number | Why |
|---|---|---|
| Sends per mailbox per day | 10 (cap 15) | InboxKit allows 15 to 25; half the ceiling protects placement |
| Mailboxes | 130 (100 sending, 30 spare) | 100 × 10 = 1,000; spares let mailboxes rest or be replaced |
| Mailboxes per domain | 4 | every source puts the safe ceiling at 2 to 4; 40 sends a day per domain |
| Domains | 33 (20 Workspace, 13 Microsoft) | 130 ÷ 4; 60/40 substrate split; registered at Cloudflare, brought to InboxKit |
| Cost | about $340 a month mailboxes + about $30 a month domains | $2.62 a mailbox; .com about $11 a year |

The same fleet reaches 1,500 a day by lifting the rate to 15 once placement data supports it.

## Ramp (days from 2026-09-17)

| Days | Step | Real sends a day |
|---|---|---|
| 0 to 3 | Pilot: 13 mailboxes on 3 own domains, seven gates (`decisions.md`) | 0 |
| 3 to 4 | Wave 1: 65 mailboxes on 17 domains, Microsoft first (tenants must exist before the December SMTP AUTH deadline); Smartlead warm-up from the hour they land | 0 |
| 10 to 11 | Wave 2: 65 more; the pause is deliberate, bulk spin-ups trigger Google suspensions | 0 |
| 17 to 24 | Wave 1 past 14 days of warm-up: 3 to 5 real sends per mailbox | 200 to 325 |
| 24 to 31 | Wave 1 at 8 to 10; wave 2 at 3 to 5 | 750 to 975 |
| 31 on | Both waves at 10 | 1,000 (month 1 about 10,000 to 12,000; 30,000 from month 2) |

## What 1,000 a day means for the loop

- Three emails per contact over eight days → about 330 new contacts a day at steady state: 3 to 4 planner batches of 25 accounts, about 85 accounts a day. P moves to about 330 new contacts; follow-ups are Smartlead's.
- Supply: about 1,700 accounts a month against about 1,060 Available companies today; the finder and Maps tranches must add accounts from week 3 (base about 5,350).
- Contact cost about $0.13 each → about $1,300 a month in finder spend, plus hooks on podcast and mentorship.

## Guardrails before wave 1 sends

1. Capacity-aware P: the planner derives the day's new-contact budget from the fleet's live state (warmed mailboxes × rate ÷ 3).
2. Per-domain and per-mailbox caps enforced in dispatch, not only in Smartlead's settings.
3. Plain text, no open or click tracking, an unsubscribe line, DMARC at monitor first; bounce rate above 3 percent or a placement test under 80 percent pauses the domain.
4. Weekly seed placement tests across Gmail and Outlook business; mailboxes with falling warm-up health rest for a week.
5. Warm-up stays on permanently at a low daily count.

## Division of labour

InboxKit: tenants, mailboxes, app passwords, admin console, SPF/DKIM/DMARC, tracking domain, replacements. Cloudflare: domain registration, redirect to naironai.com. Smartlead: warm-up, sending, unified inbox. Our tools: connect, pool, BCC, caps, pacing, placement tests, the loop. Luka: signups, payments, density call (default 4 per domain).
