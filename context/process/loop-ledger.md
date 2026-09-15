# Loop ledger — the implementation loop's memory, outside any session

Append-only. The loop reads this file **before every step** and appends
**after every step**. Whatever a session remembers, this file wins; if the
two disagree, the session is wrong. It survives compaction, restarts, and a
model that misremembers.

Rules:
1. One entry per step, newest at the bottom, never edited after writing; corrections are new entries.
2. Every entry names the WP, what was done, the evidence (commit hash, run-report path, workflow run id, test count), and the next step.
3. Before acting, the loop restates the current state from the **State** table, not from memory, and reconciles it with `git log` and the run reports.
4. A blocker is an entry too, with what is needed and from whom.

## State (rewritten by the loop at the end of every step; the log below is the history)

| WP | Status | Evidence | Next step |
|---|---|---|---|
| WP0 Decisions | done | `decisions.md`, commit `bc16cd5` | |
| WP1 The law | **done** | gate green round 1; 33 tests; fixture dry run balanced (10 in = 8 passed + 2 stopped at clean; queue 8 stopped queue:no_person_record in dry run); commit `774a883` | WP4 retrofits the new stations onto the same ledger |
| WP2 Schema | **done** | gate green; `schema check` 8/8 attributes, 14/14 options in production Attio; 31 schema tests + 20 ingest tests green; reports `tools/ingest/runs/2026-09-14-schema-*.json` | slice backfill deferred to WP4/WP5 (dry run: 3,960 of 21,568 would be set; L4 approach not decidable yet) |
| WP3 Finder | **done** | gate green; 88 tests in 4 suites; fixture spine balanced; live 3 accounts: 50 profiles, 10 ranked, 2 verified, $0.12; commit `7329273` | first 25-account dry batch in WP8; Findymail Business and an Anymailfinder pack needed before rungs 1 and 3 do anything |
| WP4 Ingest mods | **done** | gate green; 44 tests; finder_sample balanced per stage; commit `7329273` | WP6b: screen must `flag` a suppressed row, not `stop` it (a row was counted in two stages) |
| WP5 Planner | in progress, wave-3 workflow | | gate green → verify → commit |
| WP6 Gate, events, Instantly setup | **6a done** (config, pool of 57 connectable of 224, 14 exports = 18,083 leads, tab fixed); 6b (preflight/events code) after WP1 | commit `a972fcf`, reports `tools/ingest/runs/2026-09-14-instantly-*.json` | BLOCKED on Luka: (1) re-activate podcast-invite, paused by the config PATCH at 14:44:48Z; (2) go for --delete of 15,190 non-PM leads; (3) reconnect 166 errored inboxes (147 Zoho since 09-10/11, 19 Microsoft) |
| WP7 Research + copy | **built, acceptance blocked** | gate green on tests; content copy draft at `context/strategy/content-campaign-copy-draft.md`; commit `7329273`; acceptance run stopped all 10 at discover: Exa 402 NO_MORE_CREDITS | BLOCKED on Luka: Exa top-up, then rerun batch-4 acceptance; credits-refusal reason fix in flight |
| WP8 Whole loop | not started | | after WP3–WP7; live only on Luka's go |
| WP9 Sweep + post-reply | not started | | after WP8 |

Wave: 3 running since 2026-09-15 00:50 Dubai (WP5 planner, WP6b gate/events/screen-flag); wave 2 complete · Last commit: `7329273` · Last push: 2026-09-15 · Live sends approved: none

## Log

| When (Dubai) | WP | What happened | Evidence | Next |
|---|---|---|---|---|
| 2026-09-14 18:40 | WP0 | decisions taken in the grill, folded into the plan, everything committed and pushed | commit `bc16cd5` | start Wave 1: WP1, WP2, WP6 setup in parallel |
| 2026-09-14 18:50 | WP1, WP2, WP6a | wave-1 workflow launched: three packages in parallel, design → implement → test → review → gate, max 3 rounds each; WP6b (preflight/events code) deferred until WP1 lands to avoid editing the same files concurrently | workflow wave-1, ledger commit `d5cbf73` | on completion: run acceptance myself, commit per WP, rewrite State |
| 2026-09-14 20:05 | WP2 | gate green, verified by me (check 8/8 + 14/14, tests green), committed | commit `eac75fb` | WP1 and WP6a gates pending in wave-1 |
| 2026-09-14 20:40 | WP6a | gate green, verified live: 10 campaigns bcc/text-only/window/delays ok, 57 senders each; INCIDENT: both live campaigns Paused at 14:44:48Z by the email_list PATCH (script never sends status); fleet: 166 of 224 inboxes status -1; exports 18,083 unique = matches 18,117 held; committed | commit `a972fcf` | ask Luka: go to re-activate podcast-invite; go to delete 15,190 non-PM leads; reconnect Zoho |
| 2026-09-14 21:40 | WP1 | gate green; verified by me (tests green, fixture dry run balanced, report written); an agent had already committed WP1 as `774a883`, reviewed and kept | commit `774a883` | Wave 1 complete; push; launch Wave 2 |
| 2026-09-14 21:45 | WP3, WP4, WP7 | wave-2 workflow launched, same pipeline; agents told never to commit | workflow wave-2 | on completion: verify each, commit per WP, then WP5 and WP6b |
| 2026-09-15 00:40 | WP3, WP4, WP7 | wave-2 gates green; verified by me: finder suites green and live run balanced, ingest fixture balanced per stage, research tests green but discover stopped all 10 on Exa 402 NO_MORE_CREDITS; committed as one commit | commit `7329273` | push; launch wave 3 |
| 2026-09-15 00:50 | WP5, WP6b | wave-3 workflow launched (wf_6d35b84d-6e5); WP6b scope adds the screen flag fix; Exa credits-refusal fix agent still running | workflow wave-3 | on completion: verify, commit per WP, then WP8 dry run on 25 accounts |
| 2026-09-15 02:15 | WP7 | Exa credits refusal now its own stop: `discover:credits_exhausted` with the vendor's message as detail, short-circuits the rest of the call; api_error carries str(e); EXA-1..3 + DIS tests; fix agent stalled 90 min on its final git status, stopped by me and committed | commit (see git log) | acceptance still waits on Exa top-up |
| 2026-09-15 09:05 | go + funding | Luka: "reactive podcast" = GO to reactivate the podcast campaign 67ddb0cb; also: create every campaign in the Campaigns tab (4 podcast, content, many sales, renames), and make routing correctness part of the e2e tests. Funding: Exa $50, Findymail Business 5k credits ($100), Anymailfinder 10k ($200) | this thread | reconcile tab vs Instantly (dry, then --apply), reactivate podcast, routing check test |
| 2026-09-15 09:12 | go | Luka: "delete the 15k non pm leads" = GO for instantly_leads_cleanup --delete (exports committed under context/research/data/instantly-exports/) | this thread | dry run to reconfirm count and targets, then --delete, report under tools/ingest/runs/ |
| 2026-09-15 09:35 | go executed | podcast campaign 67ddb0cb ACTIVATED 05:02:39Z (status 1, config verified: 57 senders, delays 3/5/0, bcc crm@, text-only). Lead delete launched: 11 non-PM campaigns, 15,190 leads, the three PM-named lists kept via --keep (delete:kept_by_name, selftest green); exports and _manifest.json refreshed today, counts matched 14/14 | tools/ingest/runs/2026-09-15-instantly-leads-cleanup.json | commit cleanup + exports when the delete finishes |
| 2026-09-15 09:35 | inbox diagnosis | the 147 dead inboxes (thenaironai/naironaihub/joinnaironai, 49 each) are Microsoft 365, not Zoho: Instantly status_message = AADSTS500341 'user account has been deleted from the directory 4aa83425-…' on 2026-09-11 → the mailboxes were deleted in the M365 tenant (subscription lapse or bulk delete), not an Instantly payment issue; 15 Google Workspace inboxes (5 domains × 3) dead since 2026-07-17; Instantly billing API: one subscription (credits, $300/mo) ending 2026-09-18, all_subs_cancelled=true → Luka to confirm a sending plan survives Sep 18 | Instantly API | Luka: M365 admin center → Deleted users (30-day restore window ends ~Oct 11) |
| 2026-09-15 09:55 | delete run 1 | crashed on a bare socket read TimeoutError inside delete_lead before the first 500-lead checkpoint (exit 1, no report written, unknown number of 3PL-list leads already gone); hardened: read-timeout retry once then delete:api_error, paging socket errors → FetchFailed; selftest green; a sweeping `git commit -am` was undone with a soft reset (it had picked up wave-3's working files) and re-committed as cleanup-only | commits `b3de050`, `2ff4cfd` | run 2 launched: re-export (refreshes counts and manifest) then --delete with the three PM lists kept |
| 2026-09-15 10:40 | campaign fleet | `campaign_reconcile.py` built (Opus agent) and applied: 10 renames, 25 creates, ids written to column B; apply-1 verify false-alarms (omitted false booleans, decorated sequences) fixed; apply-2 re-created 6 clones because a shared-id row never tried to adopt by name → the 6 empty duplicates deleted via MCP, logic fixed with a selftest; rename PATCH paused the active podcast → re-activated 05:34Z (status 1). Routing check now: 35 = 35, 0 orphans, 32 pass, 3 copy_pending | tools/ingest/runs/2026-09-15-campaign-reconcile-{dry-1,apply-1-apply,apply-2-apply,check-2}.json | content copy approval; keep-list/PM_CAMPAIGNS from the tab (after wave 3); legacy name → use-case map |
| 2026-09-15 09:55 | decision | Luka: run with the inboxes live now (57 SMTP pool); the 147 Microsoft and 15 Google inboxes get reconnected later; not a blocker; continue toward the e2e system | this thread | capacity math uses 57 until told otherwise |
| 2026-09-15 10:15 | prep | test_ledger flag test moved to a scratch vocabulary (WP6b's screen stage only flags) → ingest suite green in the wave-3 working tree; WP8 runbook written (`08-whole-loop-run.md`) and WP8 spec added to wp-specs.json | commits `fbdbba5`, `1ee3d07` | wave-3 gates, then WP8 |
| 2026-09-15 10:35 | campaign authority | instantly_setup.pm_campaigns() and the cleanup keep-list now read the Campaigns tab (35) via campaign_reconcile.tab_campaign_ids, hardcoded ten as offline fallback; setup dry run: pool 57, discover 35 + 14 lists, configure 35 pass, balanced | commit `28d7459`, tools/ingest/runs/2026-09-15-tab-authority.json | — |
| 2026-09-15 10:55 | authority + flags | Luka: "Turn everything to true if you need to, you have full authority" → live = TRUE on 32 rows (24 sales, 4 podcast, 4 mentorship); the 3 content rows stay FALSE while their campaigns carry COPY PENDING | Campaigns tab column J | WP8 plan can route; activation of Draft campaigns still needs the go at step 7 |
| 2026-09-15 11:10 | flags | Luka: "I want them all live" → all 35 rows TRUE, content included. Content campaigns still carry COPY PENDING: the routing check stops them (check:copy_pending) and dispatch must refuse them (gate:copy_pending, to add in preflight after wave 3) until the content copy is approved and pushed into the three campaigns | Campaigns tab column J | approve content copy → PATCH sequences (Drafts, no pause risk) |
