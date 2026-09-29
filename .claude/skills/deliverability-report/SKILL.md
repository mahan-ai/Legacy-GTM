---
name: deliverability-report
description: Weekly deliverability report for Nairon's cold-email fleet (29 domains, 143 Google + Microsoft mailboxes on InboxKit, sending through Smartlead). Runs the read-only collector, drills into every red and amber finding, compares against last week, and writes a dated report plus a short verdict for Luka. Use when the user says "/deliverability-report", "deliverability report", "weekly deliverability", "how is deliverability", "check domain reputation", "email health check", or on the weekly Monday run.
---

# Deliverability report — measure, explain, recommend

One question each week: **is the fleet landing in inboxes, and is anything about to break?**
The collector measures the same things the same way every week; this skill explains
what the numbers mean, digs into anything red or amber, and hands Luka a verdict.

**Read-only.** This skill never pauses a mailbox, edits a campaign, changes DNS, or spends
money. It recommends; Luka decides; changes happen in a separate step with his go.

## Before you start

1. Work from the gtm-hub repo root. Load keys without printing them: `set -a; source .env; set +a`.
2. Read the baseline once per session: `context/research/deliverability-audit-2026-09-28.md`
   (what "normal" looked like during warm-up) and the newest report in
   `context/history/deliverability/`.
3. Fleet facts: `tools/ingest/fleet_config.json` (per-platform rates, ramp, and the
   `deliverability` thresholds) and the memory note on the InboxKit fleet.

## Step 1 — Run the collector

```bash
python3 -m tools.ingest.deliverability --label deliverability
```

It writes `tools/ingest/runs/<date>-deliverability.json` (ledgered run + raw snapshot) and
`tools/ingest/runs/<date>-deliverability.md` (data tables). Then check three things before
trusting any number:

| Check | Where | If it fails |
|---|---|---|
| Every stage balanced, exit 0 | printed summary | Stop. Fix the collector first; do not report on unbalanced data |
| Blocklist controls verified | `controls` stage | Report blocklists as "unverified", never "clean"; retry from another network later |
| InboxKit fetch failures under 5 % of mailboxes | summary line | Re-run once; if still high, report the gap explicitly |
| No `deliv:dns_lookup_failed` stops | `domains` stage | The Mac resolver sometimes times out in bursts; re-run once before calling any record missing |

## Step 2 — Read the tables and compare with last week

Open the data markdown and the previous report. For each platform (Google, Microsoft) note:
hard-bounce %, spam-save %, lowest warm-up reputation, red and amber counts, and campaign
sent / reply % / bounce % / unsubscribe % (week delta). Write down every change bigger
than the amber band, better or worse.

## Step 3 — Drill into every red and amber

Never report a red finding without its cause. For each flagged mailbox or domain:

1. **Bounces:** pull the mailbox's bounce events (InboxKit MCP `get_mailbox_insights`,
   action `bounce-events`, limit 50) and read the codes, the recipient addresses and the
   NDR text. Classify each bounce with the table below.
2. **Separate warm-up from campaign.** Mailbox bounce % (InboxKit) mixes warm-up and
   campaign traffic. Campaign bounce % comes from Smartlead analytics. A mailbox can be red
   on warm-up-pool bounces while its campaigns are clean, and the fix is different.
3. **Spam saves:** check whether they cluster on one domain (domain problem) or spread
   across many (platform or region problem).
4. **DNS drift:** re-run `dig` on the record by hand before calling it broken.

| Code / pattern | Meaning | Severity and recommended action |
|---|---|---|
| `5.7.705` | Microsoft tenant blocked for sending spam | **Emergency.** Recommend removing that domain's mailboxes from all campaigns today; InboxKit (tenant admin) opens a Microsoft ticket |
| `5.1.8` | Microsoft blocked the sender for outbound spam | **Emergency.** Same as above for the mailbox |
| `5.7.708`, own side (`deliv:emergency_code`) | Our tenant's outbound IP refused everywhere: generated in our own Microsoft region, or many recipient domains in one day | Red. InboxKit asks Microsoft Support for an IP exception. Seen 2026-09-18..20 on all new tenants, cleared by itself |
| `5.7.708`, remote (`deliv:remote_ip_refused`) | One outside company's Microsoft server refused our shared sending IP | Amber. Count per week; a rising count is a placement signal for the India-region question, not a tenant block |
| `5.7.750` / `5.7.703` | Microsoft unregistered-domain or tenant block | Red. InboxKit ticket |
| `4.7.28` / `5.7.28` | Google rate-limited unusual volume from the domain | Red. Recommend lowering that domain's daily limits one ramp step |
| `5.7.26` | Recipient says the message failed authentication | Red. DNS or DKIM broke; check the domain row |
| `5.1.1` / `5.1.2` to `*-wup@…` | Dead address in Smartlead's warm-up pool | Not our list. Known issue since 2026-09-18 (Google senders 8–11 %/day). Track the trend; raise with Smartlead if it grows |
| `5.1.1` / `5.1.2` to a real prospect | Bad lead email | List quality. Recommend checking the verification step for that batch |
| `4.4.x` / `5.4.x` DNS or connection | Recipient's server is down or gone | Recipient side; ignore unless one domain repeats |

## Step 4 — Judge against the rules

Use `fleet_config.json` → `deliverability` for the numbers; do not invent new thresholds.
Rules that turn a finding into a recommendation:

1. **Any emergency code** → same-day message to Luka, before the full report.
2. **Campaign bounce above the red band (3 %) on a domain** → recommend pausing that
   domain's mailboxes (playbook rule).
3. **Any blocklist listing** → recommend pausing the domain and filing the delisting form.
4. **Warm-up reputation below 95 % or spam saves above 2 % on a domain** → recommend
   holding the domain at its current daily limit (no ramp step) and re-checking next week.
5. **DNS drift** → recommend restoring the intended record (the fix is a config change and
   still needs Luka's go).
6. **Two clean weeks of campaign sending** → recommend moving DMARC from `p=none` to
   `p=quarantine` (a decision row, then a DNS change).
7. **Microsoft consistently weaker than Google on the same measure** → note it against the
   open India-region question with InboxKit; do not change the platform mix from one week.

A domain is **green** with no stops or flags, **amber** with flags only, **red** with any stop.

**Known baseline, so it is not re-reported as news.** Since 2026-09-18 about 48 of 63 Google
mailboxes sit red on warm-up hard bounces of 8–11 %, almost all to dead Smartlead warm-up
pool addresses. Report the trend (up, flat, down) and the pool share, not the red count.
It becomes a decision again if it rises above 12 %, if any Google mailbox gets a sending
limit or suspension notice, or if campaign bounces (not warm-up) cross their own band.

## Step 5 — Write the report

Create `context/history/deliverability/<YYYY-MM-DD>.md` (create the folder the first time)
with exactly these sections:

1. **Verdict** — one sentence: green, amber or red fleet, and why.
2. **Decisions for Luka** — numbered, each with the recommendation and the evidence.
   Write "None this week" when there are none.
3. **Scorecard** — one table per platform: this week, last week, change, band.
4. **Campaigns** — sent, replies, reply %, bounces, bounce %, unsubscribes per campaign
   (week delta), plus any settings drift. "No campaign sends yet" during warm-up.
5. **Findings** — each red and amber item: what, where, cause (from Step 3), recommendation.
6. **Domains** — count green / amber / red, and the table rows for any non-green domain.
7. **Watch list** — items not yet actionable, with the number that would make them so.
8. **Not measured yet** — see "Later" below; keep the list honest.
9. **Sources** — paths of the run JSON and data markdown.

Then add one row to `context/process/loop-ledger.md` and commit only the report, the two
run files and the ledger row. Reply to Luka in his style: verdict first, then decisions,
then a short scorecard table. No preamble.

## Later (not built yet — list under "Not measured yet" until they are)

1. **Placement tests.** InboxKit `run_inbox_placement_test` sends from chosen mailboxes to
   Gmail and Outlook seeds (personal and business). It is **paid** from the InboxKit wallet
   and needs Luka's explicit go every time; never call it from this skill. Reading past
   results (`get_inbox_placement_tests`) is free and the collector already does it.
2. **Reply rate by recipient provider** (Google-hosted vs Microsoft-hosted prospects),
   the honest placement proxy while tracking is off.
3. **Google Postmaster Tools** domain reputation (needs Luka to add the domains).
4. **DMARC aggregate reports** (they go to InboxKit-generated addresses nobody reads today).
5. **Slack delivery** of the verdict once `SLACK_WEBHOOK_URL` exists.

## Guardrails

- Never call a tool or endpoint that takes `confirm`, costs money, or writes.
- Never print `.env` values or mailbox credentials.
- Never pause, delete or edit mailboxes, campaigns, DNS or warm-up settings in this skill.
- A number without its source path does not go in the report.
