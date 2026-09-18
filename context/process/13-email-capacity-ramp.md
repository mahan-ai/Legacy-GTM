# 13 · Email capacity ramp: zero to 1,000 sends a day on InboxKit (2026-09-17, revised 2026-09-18)

Decision: `decisions.md` 2026-09-17 (InboxKit; target 1,000 a day, 30,000 a month). Deliverability
rules: `../research/email-deliverability-playbook-2026-09-17.md`. Provider-specific sizing and all
evidence behind the numbers below: `../research/provider-fleet-design-2026-09-18.md`. Our audience's
recipient mix: `../research/prospect-esp-mix-2026-09-18.md` (42% Microsoft-hosted, 35%
Google-hosted, 12% behind a security gateway).

## Sizing — provider-specific, not one number for both

InboxKit caps both platforms at 5 mailboxes/domain and forbids mixing platforms on a domain — not
our choice, a vendor rule. Everything else differs by platform:

| Quantity | Google Workspace | Microsoft 365 | Why (full evidence in the research note) |
|---|---|---|---|
| Mailboxes per domain | 5 | 5 | InboxKit's hard cap |
| Campaign sends/mailbox/day (steady) | 10 | 5 | Three vendors independently put Microsoft at ~half Google's safe rate; our pilot put a Microsoft send in spam with full authentication passing |
| Sends per domain per day | 50 | 25 | |
| Warm-up before pool admission | 14 days | 21 days | InboxKit publishes Google 14-16 vs Microsoft 17-21; Warmy's M365 curve is still climbing at day 30 |
| Entry ramp on joining the pool | 5/day, +2 every 3 days → 10 | 2/day, +1 every 3 days → 5 | |
| Single-platform domains | required | required | InboxKit forbids mixing on one domain |
| Connection | `fleet connect --csv --apply` | per-mailbox OAuth by hand (~1.5-2 hrs per 15 mailboxes) | no bulk Outlook path in Smartlead |

**Removed:** the 2,000/day Microsoft external-recipient limit. Microsoft cancelled it 2026-01-06
before it shipped — it was never a live constraint and doesn't belong in this doc's math.

## Fleet target for 1,000 sends/day

Google carries the same 70/30 split by sends that batch 1 uses (§ below), because Google's
per-mailbox rate is double Microsoft's — every mailbox moved to Microsoft costs 5 sends/day.

- Google: 700 sends/day ÷ 10/mailbox/day = **70 mailboxes** ÷ 5/domain = **14 domains**
- Microsoft: 300 sends/day ÷ 5/mailbox/day = **60 mailboxes** ÷ 5/domain = **12 domains**
- Total: 26 domains, 130 mailboxes, 700 + 300 = 1,000/day at full ramp rate

That 700/300 split already carries ~10% headroom in practice: it assumes every mailbox sends its
full daily cap every day, which none of them will (rest days, mid-ramp mailboxes, placement
pauses) — so 130 mailboxes at nominal capacity is the buffer, not a separate line item.

**Alternative if Microsoft is raised to 7/day after §6.4's measurement (research note §6.3):**
holding Microsoft's 60 mailboxes at 7/day instead of 5 covers the same 300 sends/day with only
**45 mailboxes / 9 domains** — 3 fewer Microsoft domains and 15 fewer mailboxes for the same
1,000/day target. Don't buy against this yet; it's the payoff *if* the placement gate clears.

Same mailbox count as the original 2026-09-17 plan (130), fewer domains (26 vs 33) because the
per-domain cap rose from 4 to 5.

## Batch plan (replaces the two-wave plan)

| Batch | When | Composition | Cost | Gate |
|---|---|---|---|---|
| 1 | 2026-09-18 | 6 Google domains + 3 Microsoft domains = 45 mailboxes (30 G + 15 M) | ~$229 | none — already the plan |
| 2 | ~2026-10-03 | Default 6 more Google + 3 more Microsoft, **or** rebalanced per the decision rule below | ~$250 | gated on the 2×2 placement measurement, research note §6.3/§6.4 |
| 3 | if needed | Whatever batch 2's result says is missing to reach 1,000/day | — | reaching the 1,000/day target |

**Batch-2 decision rule** (research note §6.3, do not rationalise after the data arrives):
- M→M365 within 10 points of G→M365, M→Gmail recovered: grow Microsoft — 5 Google + 4 Microsoft
  domains, raise Microsoft's rate from 5 to 7/day.
- M→M365 fine but M→Gmail still spam: repeat 6 + 3, hold Microsoft at 5/day, keep Microsoft
  routed to Microsoft-hosted leads only.
- M→M365 also weak, InboxKit won't move us off the Indian region: 9 Google + 0 Microsoft;
  reopen Microsoft only with a US-region tenant.
- Either arm below 80% seed placement, or bounces above 3%: buy nothing, fix first.

## Dated timeline

Pilot (8 Google + 5 Microsoft mailboxes) assumed connected 2026-09-18, same day as batch 1.

| Date | Event | Sends/day live |
|---|---|---|
| 2026-09-18 | Pilot connects; batch 1 ordered (6 G + 3 M domains, $229) | 0 (all warming up) |
| 2026-10-01 | Pilot Google (8 mailboxes) clears 14-day warm-up, enters pool at entry rate | ~40 |
| 2026-10-02 | Batch-1 Google (30 mailboxes) clears warm-up, enters pool | ~190 |
| 2026-10-08 | Pilot Microsoft (5 mailboxes) clears 21-day warm-up, enters pool | ~350 (Google mid-ramp + Microsoft entry rate) |
| 2026-10-09 | Batch-1 Microsoft (15 mailboxes) clears warm-up, enters pool | ~380 |
| ~2026-10-18 | All batch-1 + pilot mailboxes at full rate (Google 9-day ramp, Microsoft 9-day ramp from their join dates) | ~480 (38 Google × 10 + 20 Microsoft × 5) |

480/day is the ceiling on pilot + batch 1 alone — batch 2 (and possibly 3) is what closes the gap
to 1,000/day; batch 2's own warm-up pushes its contribution into early-to-mid November.

## What to measure in the first week of warm-up

Full method, bounce codes to watch, and the reply-rate-by-MX-family proxy: research note §6.4.
In one line: a 2×2 of sender platform × recipient platform (Google→Gmail, Google→M365,
Microsoft→Gmail, Microsoft→M365), twice a week, same copy and hour — the only shape that
separates a platform problem from a region problem from a domain-age problem.

## Division of labour

InboxKit: tenants, mailboxes, app passwords, admin console, SPF/DKIM/DMARC, tracking domain,
replacements. Cloudflare: domain registration, redirect to naironai.com. Smartlead: warm-up,
sending, unified inbox, ESP matching left on as a belt-and-braces preference (not a hard rule —
see playbook item 50). Our tools (`tools/ingest/fleet.py`): connect, pool, BCC, per-mailbox and
per-domain caps, pacing, placement tests, the loop, and the hard Microsoft-only-to-Microsoft-hosted
routing rule Smartlead can't express. Luka: signups, payments, batch go/no-go, the 15 Microsoft
OAuth logins per batch (or an InboxKit consent-URL route, if they offer one).

## Guardrails before batch-1 sends

1. Capacity-aware P: the planner derives the day's new-contact budget from the fleet's live state
   (warmed mailboxes × per-platform rate ÷ 3), not one flat rate.
2. Per-domain and per-mailbox caps enforced in dispatch (`fleet.py`), not only in Smartlead's
   settings — Smartlead has no "do not send" rule for ESP mismatches, Instantly does, we don't use
   Instantly.
3. Plain text, no open or click tracking, an unsubscribe line, DMARC at `p=none` first; bounce
   rate above 3% or a placement test under 80% pauses the domain.
4. Weekly seed placement tests across Gmail and a real Microsoft 365 business tenant — the 2×2
   above, not a single Gmail-only check.
5. Warm-up stays on permanently at a low daily count, one engine only (Smartlead), never
   InboxKit's warm-up alongside it.
6. Domains held long, never rotated on a schedule; single-platform per domain, no exceptions.
