# 11 · LinkedIn through HeyReach: the second channel, live on 2026-09-16

> **Superseded 2026-09-24. HeyReach retired (decisions.md 2026-09-24 17:26).**
> The LinkedIn engine (Unipile + Convex, `tools/linkedin/`, provider `unipile`,
> `12-linkedin-engine-prd.md`) is the only LinkedIn path. §1's channel contract
> (the Campaigns tab channel column, and how the LinkedIn lane plugs into the
> planner, route, dispatch and pre-flight) still applies. Every HeyReach-specific
> statement below is history. This file keeps its path because the PRD and the
> history cite it.

Why: mailboxes for Smartlead may take two weeks; Luka: "we MUST go live today".
LinkedIn runs through HeyReach on the same machine, with the email rows switched
off in the Campaigns tab until mailboxes land. Decisions: `decisions.md`,
2026-09-16 18:16 entry and its amendment. Research: `../research/heyreach-api-2026-09-16.md`.

## 1 · What changes at each point of the stack

| Stack point | Email today | LinkedIn (this package) |
|---|---|---|
| Campaigns tab | 35 rows, ids in C (Instantly, history) and K (Smartlead) | column L `channel` (Email / LinkedIn), column M `HeyReach id`; 8 `li/...` rows; level and persona cells may be comma lists; email rows Status ≠ Live today |
| Planner demand | P/E per lane, 'Sep 2026' rows 3–8 | a LinkedIn block below (rows 12–16: Podcast/Mentorship/Sales/Content LinkedIn, total); own P and E; today 20/20/0/40 |
| Planner pick + fill | Available accounts; 4 emailable people per account; distinct slices | same accounts; person needs a `linkedin` URL (95 of the cohort's 100 picks have one); 2 people per account per 14 days; one channel per person per 14 days; round-robin between a lane's two variant rows |
| Route | rows by niche, sub-niche, level, persona, use case | same, plus channel = lane channel; rows with Status not Live never route |
| Hooks | Sonnet writes, Opus judges, Luka sees the first two batches | identical; message 1 opens `{{first_name}}, {{outreach_hook}}` on podcast and mentorship |
| Dispatch | provider from `SENDING_PROVIDER` | provider per campaign row from its channel; HeyReach leads keyed by profile URL with custom fields; enrollments carry provider, channel, `heyreach_campaign_id`; failed push rolls back |
| Pre-flight | campaign live, senders, BCC, vars, account cap, slice, hook gate | campaign not FAILED, sequence present, seat assigned, profile URL, not already in a HeyReach campaign, hook gate; Draft → push then StartCampaign |
| Pacing | Smartlead schedules | HeyReach paces per seat; we load exactly the day's quota (push cap) |
| Events | Smartlead webhook → Vercel proxy → Lambda → Attio | HeyReach webhooks (already registered at the proxy; two auto-tag events added today) → same Lambda; request sent opens the lifecycle; auto-tag positive → Interested + task + Slack; `campaign_completed` closes + 14-day cooldown |
| Sweep | step 0 of the daily loop | same; 21-day horizon for LinkedIn stragglers |
| KPI stop | E ≥ P per email lane | E ≥ P per LinkedIn lane too |
| Operator | `daily-loop.js`, batches of 25, `max_push` | same workflow; activation through the provider layer for LinkedIn rows |
| Go checklist | `tools.ingest.cutover` | LinkedIn rows: seats ≥ 2, 8 campaigns with ids, webhooks, block P, go rows |

## 2 · The 8 campaigns (both seats on each)

`li/podcast/L4/Owner/no-note`, `li/podcast/L4/Owner/note`, `li/mentorship/L4/Owner/no-note`,
`li/mentorship/L4/Owner/note`, `li/sales/L3/Ops/no-note`, `li/sales/L3/Ops/note` (created, not live today),
`li/content/L2/Manager/no-note`, `li/content/L2/Manager/note`.
Sequence: connection request (no text, or a ≤280-character note) → message 1 on accept → message 2 after 3 days →
message 3 after 7 days → end. Copy: `../strategy/linkedin-sequences-2026-09-16.md`, approved per campaign by Luka in the Google Doc.
Fixed 2026-09-17: the connection request node's own accept-check wait (a separate number from the accept→message-1 gap above) defaults to `ACCEPT_CHECK_DAYS` = 7 days, overridable 1–30 per spec via `accept_wait_days` — a 1-day wait (this module's old default) silently ends the sequence for anyone who accepts later than that.

## 3 · Work packages (one wave, parallel)

| WP | What | Owner files |
|---|---|---|
| WPL1 | `HeyReachProvider` (Protocol adapter, sequence tree builder, registry, smoke) | `heyreach.py`, `provider.py`, tests, fixtures |
| WPL2 | channel-aware sheet reading, LinkedIn planner block, fill/route rules, dispatch by channel, HeyReach pre-flight, reasons | `tools/planner/*`, `dispatch.py`, `preflight.py`, `reasons.py` |
| WPL3 | `campaign_reconcile --provider heyreach`: 8 campaigns, sequences from the approved copy, ids into column M, routing 8 of 8 | `campaign_reconcile.py`, `copy_doc.py` |
| WPL4 | events lifecycle for LinkedIn, seat report, cutover rows, daily-loop channel, sweep horizon | `events.py`, `fleet.py`, `cutover.py`, `sweep_completed.py`, `daily-loop.js` |

Outside the wave (orchestrator and agents today): sheet columns and block (done by agent), HeyReach cleanup and webhooks (agent),
the copy doc (agent), Luka's approvals, `campaign_reconcile --provider heyreach --apply` after approval, the go rows, the pilot.

## 4 · Go, today

1. Both seats connected in HeyReach (Luka, Mahan). 2. Copy approved in the Doc. 3. `--apply`: 8 campaigns created, sequences written, seats assigned, ids in column M; routing 8 of 8.
4. `cutover` shows the LinkedIn rows ok. 5. Go row "pilot, 10 requests" → `daily-loop.js` with `max_push: 10`; look. 6. Go row for the day → run to the block's P (80) or capacity.
Rate (Luka, 2026-09-17): 80 invitations per seat per week, 15 a day; a cold seat ramps from 5 to 8 a day. The earlier 40 a day is withdrawn (it equalled HeyReach's weekly ceiling; every practitioner number sits at or under 20 a day, see `../research/unipile-prior-art-2026-09-17.md`). Today's planner LinkedIn P: podcast 8, mentorship 7, sales 0, content 15.
