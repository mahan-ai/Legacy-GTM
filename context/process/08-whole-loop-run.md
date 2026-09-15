# 08 · The whole loop, run end to end (WP8)

The first time every tool runs in one chain on real accounts. Dry everywhere
a send could happen; real where the design says the system writes anyway
(everyone found is written to Attio). The outcome is one funnel table, stage
by stage, every stage balanced under the law (`e2e-tests.md`), posted to
Luka; the push to Instantly waits for his "go".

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
| 7 | **Luka's go** | `python3 -m tools.ingest.dispatch execute <routing.json> --apply --planner-run <id>` | leads into Instantly, enrollments, sweep_state, sheet E column | same |
| 8 | Activate what received leads | for every campaign in the dispatch report's `needs_activation`: `activate_campaign` (Instantly MCP) or POST `/campaigns/{id}/activate`; verify status 1 | campaign status | ledger entry per activation |

Steps 1 and 2 run with `--apply` in WP8: writing found people to Attio is the
system's normal function (rule 4 in `README.md`), not a send. Steps 3 to 6
are dry. Step 7 only on the word "go" in the thread, recorded in the ledger.

## Push, then activate

Instantly refuses to activate a campaign with no leads, and any PATCH pauses an
active campaign. So a new campaign is a Draft until its first push; pre-flight
flags it (`preflight:draft_needs_activation`) instead of failing it, dispatch
lists it under `needs_activation`, and the go step activates exactly those
campaigns after the push. Dispatch never activates anything itself.

## What "green" means

- Every stage of every report balances; every stop carries a reason from
  that tool's closed list; no row is counted in two terminal buckets.
- The funnel table below is filled from the reports, not from memory.
- Vendor spend per dispatched person ≤ $0.10 soft cap (reported, not enforced).
- Nothing was pushed, activated or deleted in Instantly without a go.

## Funnel table (template)

| Stage | Arrived | Passed | Stopped | Top stop reasons |
|---|---|---|---|---|
| finder · accounts | 25 | | | |
| finder · roster → ranked people | | | | |
| finder · emails found → verified | | | | |
| ingest · clean → queue (written / bench / queued) | | | | |
| planner · demand → pick → fill → route | | | | |
| research · discover → identify → write → judge → approve | | | | |
| dispatch · route → pre-flight → would push | | | | |
| spend | finder $ · research $ · per dispatched person $ | | | |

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
