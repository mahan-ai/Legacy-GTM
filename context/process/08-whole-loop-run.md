# 08 · The whole loop, run end to end (WP8)

The first time every tool runs in one chain on real accounts. Dry everywhere
a send could happen; real where the design says the system writes anyway
(everyone found is written to Attio). The outcome is one funnel table, stage
by stage, every stage balanced under the law (`e2e-tests.md`), posted to
Luka; the push to the sending provider (Smartlead, 2026-09-16; Instantly
gets no further writes, `decisions.md` rule 12) waits for his "go".

## Batch rule

25 accounts per batch, never more (decisions.md, 2026-09-15). A day is a loop of
batches: run the chain on 25, dispatch on the go, read E against P per lane,
and start the next 25 while any lane is short and Available accounts remain.
The 150-account finder run of 2026-09-15 predates this rule; its people sit on
the bench and are consumed 25 accounts at a time from here on.

## The chain

| # | Step | Command | Writes | Report |
|---|---|---|---|---|
| 1 | Find people at 25 Available accounts (cap 25) | `python3 -m tools.finder run --accounts 25 --label wp8` | Attio only with `--apply` (people + convention + catch-all); vendors are live and billed | `tools/finder/runs/<date>-wp8.json` + `<run>-people.csv` |
| 2 | Ingest the finder CSV | `python3 -m tools.ingest.run run <people.csv> --source finder --no-llm --label wp8 [--apply]` | people/companies in Attio, bench and slice, queue entries | `tools/ingest/runs/<date>-wp8.json` |
| 3 | Plan the day | `python3 -m tools.planner plan --accounts 25` | nothing (dry); `--apply` sets In sequence and writes E to the sheet only after a real dispatch | `tools/planner/runs/<date>-plan.json`, `-routing.json` |
| 4 | Research the podcast / mentorship picks | `python3 -m tools.research prepare --from <plan> --label wp8` then the Claude Code agents write the hooks, then `ingest` and `stamp` (`--apply` stamps `hook_status`) | Attio `outreach_hook`, `hook_status` | `tools/research/runs/<date>-wp8*` |
| 5 | Routing table is sane | `python3 -m tools.ingest.campaign_reconcile` | nothing | `tools/ingest/runs/<date>-campaign-reconcile-*.json` |
| 6 | Dispatch, dry | `python3 -m tools.ingest.dispatch execute <routing.json>` (pre-flight runs inside) | nothing | `tools/ingest/runs/<date>-dispatch-*.json` |
| 7 | **Luka's go** | `python3 -m tools.ingest.dispatch execute <routing.json> --apply --planner-run <id>` | leads into the sending provider (Smartlead, `SENDING_PROVIDER=smartlead`), enrollments, sweep_state, sheet E column | same |
| 8 | Activate what received leads | for every campaign in the dispatch report's `needs_activation`: the provider's activate call (Smartlead API today; the Instantly MCP path is history) or POST `/campaigns/{id}/activate`; verify status 1 | campaign status | ledger entry per activation |

Steps 1 and 2 run with `--apply` in WP8: writing found people to Attio is the
system's normal function (rule 4 in `README.md`), not a send. Steps 3 to 6
are dry. Step 7 only on the word "go" in the thread, recorded in the ledger.

## Push, then activate

The sending provider refuses to activate a campaign with no leads, and any
edit to a campaign pauses it if it's active — true on Instantly and on
Smartlead alike. So a new campaign is a Draft until its first push;
pre-flight flags it (`preflight:draft_needs_activation`) instead of failing
it, dispatch lists it under `needs_activation`, and the go step activates
exactly those campaigns after the push. Dispatch never activates anything
itself. Instantly is history from the cutover on — no write of any kind
goes there again (`decisions.md`, rule 12); live pushes and activations run
against Smartlead (`context/process/10-smartlead-migration.md`).

## What "green" means

- Every stage of every report balances; every stop carries a reason from
  that tool's closed list; no row is counted in two terminal buckets.
- The funnel table below is filled from the reports, not from memory.
- Vendor spend per dispatched person ≤ $0.10 soft cap (reported, not enforced).
- Nothing was pushed, activated or deleted in the sending provider without a
  go. Instantly is history — no write of any kind goes there again
  (`decisions.md`, rule 12); live activity runs on Smartlead.

## Funnel table — the WP8 baseline on the pinned cohort (2026-09-15, Instantly-era measurement)

These are the WP8 baseline numbers on the pinned cohort
`tools/planner/runs/2026-09-15-cohort.txt`, and they are the range WP15's
whole-loop dry run is measured against (`context/process/decisions.md`,
2026-09-15 19:25: one cohort, nothing else). Pulled from the two persisted
run reports named below, not from memory.

**Dated, 2026-09-15, before the move off Instantly.** The last row's "zero
`route:campaign_failed_preflight`" reflects the 57 Instantly inboxes live
that day; it is not a Smartlead number. The range stays the acceptance bar
because it measures the planner/dispatch logic, not the provider. See
`e2e-tests.md`'s WP15 sections for the Smartlead dry runs measured against
it, including the clean re-run that reached this same 25 → 100 → 82 shape.

| Stage | Arrived | Passed | Stopped | Top stop reasons |
|---|---|---|---|---|
| planner · demand (lanes) | 5 | 4 | 1 | one live lane closed for this cohort |
| planner · accounts | 25 | 25 | 0 | — |
| planner · fill (bench candidates → picked) | 319 | 100 | 219 | slice_taken, no_email, catch_all_cap, not_verified, account_cap |
| planner · route | 100 | 82 | 18 | route:sub_niche_excluded (commercial/retail-only accounts, the tab's exclusion) |
| planner · research (people still needing a hook) | 43 | 0 | 43 | held for hooks this cycle; 24 already-approved hooks from an earlier pass cover the rest of the routed picks |
| dispatch · batch (queue → this batch's allowlist) | 3,228 | 94 | 3,134 | `dispatch:not_in_batch` (the rest of the queue, left for a later batch) |
| dispatch · route | 94 | 81 | 13 | `route:unrouted_segment` |
| dispatch · pre-flight | 81 | 35 | 46 | 26 `preflight:hook`, 20 `gate:hook_not_approved` |
| dispatch · would push (dry) | 35 | 35 | 0 | zero `route:campaign_failed_preflight` |

Sources: `tools/planner/runs/2026-09-15-cohort-dry-4.json` (demand, accounts,
fill, route, research stages) and `tools/ingest/runs/2026-09-15-cohort-go-dry.json`
(dispatch, route, preflight, push stages). Both reports balanced at every
stage.

## Known gaps to close before or during WP8

- Legacy enrollment names (`podcast-invite`, `advisor-invite`,
  `dom-owner-report`) must map to their use-case tokens wherever "already
  been through this use case" is decided (`dispatch.use_case_token`,
  planner route) — one table, one place.
- `instantly_setup.PM_CAMPAIGNS` and the cleanup keep-list should read
  `campaign_reconcile.tab_campaign_ids` so the 35 campaigns are the authority.
- Content campaigns carry `COPY PENDING` and their tab rows are TRUE (Luka,
  11:10): pre-flight needs a `gate:copy_pending` refusal (sequence subject or
  body contains COPY PENDING) so nobody is pushed into placeholder copy; the
  routing check already stops them. Approving the content copy and PATCHing
  it into the three Draft campaigns clears both.
- Fleet capacity is 57 inboxes until the 162 disconnected ones return
  (Luka, 2026-09-15: not a blocker).

## Pilot: the first 10 leads through Smartlead (2026-09-16 plan)

Runs once, at the US morning (09:00 America/Detroit = 17:00 Dubai), after Luka has put mailboxes into Smartlead. Two gos: one for the 10, one for the rest.

| # | Step | Command / evidence | Who |
|---|---|---|---|
| 1 | Mailboxes present | `python3 -m tools.ingest.fleet report` shows the accounts; then `fleet warm --apply` (warmup on), `instantly_setup --provider smartlead --apply` (shared pool on all 35, BCC crm@naironai.com, 35 distinct staggered starts); `campaign_reconcile --provider smartlead` shows configured 35/35 | operator |
| 2 | Go checklist | `python3 -m tools.ingest.cutover --label pilot` → fleet rows ok, routing 35/35, webhook 855794 ok; Slack row may stay blocked | operator |
| 3 | Go line | Luka appends the go row to `loop-ledger.md` (format in `decisions.md`, 2026-09-16 08:39 entry), scoped "pilot, 10 leads" | Luka |
| 4 | Pilot run | `daily-loop.js` with `cohort: tools/planner/runs/2026-09-15-cohort.txt, apply: true, max_batches: 1, max_push: 10, label: pilot` → sweep, plan, hooks (approved ones already stamped), dispatch pushes the first 10 routable leads, activates only the campaigns that received them, writes E back | operator |
| 5 | Proof | Smartlead: 10 leads across the named campaigns, those campaigns ACTIVE; first `EMAIL_SENT` deliveries reach Attio through the webhook (person.last_contacted, enrollment.first_sent); funnel table posted in the ledger | operator |
| 6 | Second go | Luka records the go for the rest; same run without `max_push`; the 20+ people stopped `dispatch:pilot_cap` are picked up first | Luka, then operator |

Warmup note: Smartlead recommends two to three weeks of warmup before volume; a 10-lead pilot on fresh mailboxes is a deliverability risk Luka accepts knowingly, or the pilot waits for pre-warmed mailboxes.

## Pilot: the first 10 connection requests through HeyReach (2026-09-16 plan)

Mirrors the Smartlead pilot above, one channel over. Runs once, at the US
morning (09:00 America/Detroit = 17:00 Dubai), once both seats (Luka,
Mahan) are connected and the 8 LinkedIn campaigns are created with copy
approved. Two gos: one for the 10, one for the day's block P.

| # | Step | Command / evidence | Who |
|---|---|---|---|
| 1 | Seats and campaigns ready | `python3 -m tools.ingest.fleet seats` shows >= 2 connected LinkedIn seats; `campaign_reconcile --provider heyreach --routing-only` shows 8/8 configured, ids in column M | operator |
| 2 | Go checklist | `python3 -m tools.ingest.cutover --channel linkedin --label pilot` → LinkedIn rows ok (seats, routing, webhooks, planner block, go) | operator |
| 3 | Go line | Luka appends the go row to `loop-ledger.md` (canonical format, `09-agent-operator.md`), scoped "pilot, 10 connection requests, HeyReach" | Luka |
| 4 | Pilot run | `daily-loop.js` with `apply: true, max_batches: 1, max_push: 10, label: pilot` → sweep, plan (reads the LinkedIn block too), dispatch pushes the first 10 routable people onto their HeyReach campaigns, activates only the campaigns that received them, writes E back to the LinkedIn block | operator |
| 5 | Proof | HeyReach: 10 connection requests sent across the named campaigns, those campaigns ACTIVE; the first `connection_request_sent` deliveries reach Attio through the webhook (person.last_contacted, contact_status = In sequence, enrollment.first_sent); funnel table posted in the ledger | operator |
| 6 | Second go | Luka records the go for the day's block P (80 today: podcast 20, mentorship 20, sales 0 — `live = FALSE`, content 40 per the 18:18 amendment); same run without `max_push` | Luka, then operator |

Cold-seat note: both seats are cold today (Luka's call, decisions.md
2026-09-16 18:16) — the accepted rate is 40 requests per seat per day
against HeyReach's own 200-per-seat-per-week hard cap and its 25-per-day
warm recommendation; the risk is recorded and accepted, not a blocker for
the pilot.
