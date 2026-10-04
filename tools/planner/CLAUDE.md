# tools/planner — today's demand to picked, filled, routed people

Turns the Outreach Planner sheet's daily demand into specific people going
into specific campaigns on the active sending provider, without breaking any
account rule, and writes back what actually went. **Corrected 2026-09-16:**
this said "Instantly campaigns" when the sending provider was Instantly;
the provider is Smartlead now (see `tools/ingest/CLAUDE.md`'s State block),
and this module was already provider-neutral in code (`sheet.read_campaigns`
selects the id column by provider), just not in this sentence. Designed in
`context/process/04-decision-layer.md` and `06-instantly-dispatch.md`
(both written for Instantly and not yet updated for Smartlead); decisions in
`context/process/decisions.md`.

**2026-09-16, LinkedIn (WPL2) — channel-aware from top to bottom.** A
second channel, LinkedIn, landed alongside Email —
`context/process/11-linkedin-heyreach.md` is the original (since
superseded) channel design, the 2026-09-16 18:16 entry (and its 18:18
amendment) in `decisions.md` is the grill. LinkedIn now sends only
through the LinkedIn engine (Unipile + Convex, `tools/linkedin/`, provider
`unipile`), designed in `context/process/12-linkedin-engine-prd.md`;
HeyReach retired 2026-09-24 (decisions.md 2026-09-24 17:26). The planner
never names a LinkedIn provider: it fills and routes by the Campaigns
tab's `channel` column, and dispatch sends every LinkedIn row to the one
LinkedIn provider. The load-bearing facts for anyone editing this package
next:

- **`models.lane_key(channel, lane) -> f'{channel}:{lane}'` is THE key** for
  lane demand, `LaneBudget`, executed counts and the loop's KPI state, from
  now on — a bare lane string must never be used as one of those dict keys
  again. Email `'podcast'` and LinkedIn `'podcast'` are two different lanes
  with two different P/E cells on the sheet (rows 3 and 12) and two
  different budgets; folding them onto one key would let one channel
  silently spend the other's demand or credit the other's E cell.
  `LaneBudget.take(channel, lane)` and `.remaining()`/`.spent()` are all
  `lane_key`-keyed; so are `writeback.executed_by_lane`'s and
  `loop._went_by_lane`'s return dicts, and `sheet.write_executed`'s lookup
  into `executed`.
- **Three new reason codes**, added to the closed vocabulary in
  `reasons.py`: `fill:no_linkedin_url` (a chosen LinkedIn pick has no
  `linkedin` URL on record), `fill:channel_busy` (the person has an open
  enrollment on the OTHER channel inside the 14-day window,
  `models.CHANNEL_WINDOW_DAYS`), and `route:channel_mismatch` (a live row
  structurally matches the slice but belongs to the other channel — never
  the generic `route:no_live_row`, which means no row matches at all).
  `FILL_PRECEDENCE` also moved `fill:no_slice`/`fill:lane_mismatch` ahead
  of `fill:no_email`/`fill:not_verified`: the lane (and therefore which
  channel's reachability rule even applies) has to be chosen before
  reachability can be asked at all. A no-email-and-no-slice person now
  stops `fill:no_slice`, not `fill:no_email` — a deliberate
  reclassification, not a loosened precedence.
- **`route.with_people(table, pick_dicts, routed)` gained a required third
  argument** and two new RESERVED top-level keys in `routing.json`,
  alongside `people`: `channels` (`{campaign_id: channel}`) and
  `person_channel` (`{person record id: channel}`), built from `routed`
  (node 5's own output) so dispatch can choose a provider per campaign row
  without re-reading the sheet. Both are skipped for a `Routed` whose pick
  has no `record_id` yet, same as `people`; dispatch tolerates their
  absence, so an old routing.json with neither key still works.
- **The channel-aware fill rule** (`fill.choose_slice`, `fill.
  derive_slice`): for a candidate, build `[(lane, ch) for lane in
  candidate_lanes for ch in models.CHANNELS]`, keep only pairs with BOTH
  budget (`LaneBudget`) and a routable row (`route.routable`, which treats
  a matching live row with a still-blank campaign id as routable — see
  below), prefer the first survivor that doesn't collide with a slice
  already taken at the account, fall back to the first survivor otherwise.
  Reachability (email address + verification, or a LinkedIn URL) is
  checked AFTER the pair is chosen, never before. This one rule is what
  lets the tab switch a whole channel off with zero special-casing: when
  no row on a channel has Status `Live`, no pair on that channel is ever
  routable. Per-account caps are now per CHANNEL
  (`account_state.ACCOUNT_CAP` = 4 for Email, `models.
  LINKEDIN_ACCOUNT_CAP` = 2 for LinkedIn); `fill.linkedin_active` and
  `fill.other_channel_open` are the two new pure helpers behind the cap and
  the one-channel-per-14-days rule, respectively. `fill:catch_all_cap` and
  `fill:bench_stale` apply to Email picks only — a LinkedIn pick needs no
  verified email at all. Distinct-slice collision (`fill:slice_taken`)
  stays SHARED across channels: one podcast person per account, whatever
  the channel.
- **A LinkedIn row's use case comes from the `copy-angle` column** (named
  `use-case` until 2026-10-04), falling back to its own variant token
  (`'note'`/`'no-note'`) only when that cell is blank or `'-'`. (Email
  rows read `copy-angle` too since 2026-10-04, guarded by the name check
  below.) A LinkedIn campaign's id comes from the `LinkedIn id` column (the
  LinkedIn engine's campaign id) regardless of `SENDING_PROVIDER`, which
  selects the EMAIL provider only.
- **Live dry-run evidence** (`tools/planner/runs/2026-09-17-wpl2-linkedin-dry.json`,
  read against the live sheet with `--date 2026-09-16`, the pinned cohort):
  112 people filled, every one of them on LinkedIn (as expected — every
  email campaign row was `live=FALSE` then, under the old TRUE/FALSE
  column the `Status` column has since replaced). Zero routed: 48 stop
  `route:no_campaign_id` (a live, matching LinkedIn row whose column M was
  still blank on that date), 60 stop
  `route:no_live_row` (mostly sales-lane picks — both LinkedIn sales rows
  are `live=FALSE` per the 18:18 amendment), 4 stop `route:channel_mismatch`.
  Zero routed is the CORRECT outcome of this run, not a defect.

**2026-10-04, the redesigned Campaigns tab.** Luka added `Approach`,
`Offer` and `Department`, renamed `use-case` to `copy-angle`, and planned
10 new email campaigns (Leasing + C-suite only, decisions.md 2026-09-30).
The load-bearing facts:

- **The columns are the source of truth; the name is a label that must
  agree.** An email row's lane is `Approach`, its use case `copy-angle`,
  its function `Department` (a blank or `-` cell falls back to the name).
  Dispatch's re-touch memory (`dispatch.use_case_token`, the name's LAST
  token) and the copy doc still join on the NAME, so a Live/Planning email
  row whose `Approach` differs from the name's first token, or whose
  `copy-angle` differs from its last, carries `CampaignRow.name_mismatch`
  and routes nobody: `route:row_name_mismatch` (detail names the row), and
  the plan report lists every such row under `campaign_rows_name_mismatch`
  even when no pick reached it. Archived rows are exempt (the old ones say
  `11-250/owner-reporting` or `-`). `route.routable` counts a mismatched
  row as routable (like a blank id), so the stop is loud at route, never a
  silent `fill:no_route`.
- **C-suite rows match executives in ANY department**
  (`models.ANY_FUNCTION_LEVELS = ('L4',)`). Our data files every
  executive under function Ops while the four L4 rows say Department
  Leasing; on an L4 row the Department says what the campaign is about,
  not who receives it. L3/L2/L1 rows still filter on Department, so
  Ops/Maintenance people below L4 have no row and stop `fill:no_route`.
- **Persona is description only.** `route._row_applies` filters on Status
  Live, approach, level, function (below L4), size; sub-niche and channel
  are checked in `matching_rows`. The persona column ("Owner, CEO, COO,
  CFO, President", "Leasing Manager") is never compared.
- **Lanes per level** (`models.LANE_FOR_LEVEL`, fill order): L4 sales,
  podcast, mentorship, content · L3 sales, podcast · L2 sales, content · L1
  sales, content. The L1-content-folds-to-L2 rule is gone (`route.
  slice_key`); there is a real L1 content row. Per-level percentages are
  not modelled: the planner sheet's per-lane P decides volume.
- **Hooks are unchanged.** Node 6 still holds podcast/mentorship picks
  only (`research.RESEARCH_LANES`). The C-suite sales row requires
  `outreach_hook`; the planner does not hold or stamp those picks, so
  dispatch's required-variable check is the gate that holds them until an
  opener process for sales exists (Luka has not defined one).
- **Live evidence** (read-only, 2026-10-04): the live tab parses 10
  Planning + 35 Archived email + 8 Archived LinkedIn rows, no mismatches;
  every Planning row's `Smartlead id` is still blank. An in-memory what-if
  on the pinned cohort for 2026-10-02 (Planning rows flipped Live in
  memory, placeholder ids) routed 43: C-suite podcast 18, C-suite sales 5,
  L3 sales 7, L3 podcast 2, L2 sales 5, L1 sales 6. 168 Ops/Maintenance
  people below L4 stop `fill:no_route` (correct), and 9 C-suite people
  whose slice on record from earlier plans says `mentorship` stop
  `fill:no_lane_demand` (no mentorship P that day). With the real blank
  ids all 43 stop `route:no_campaign_id`.

## The nodes

| # | Node | Module | Ledger unit |
|---|---|---|---|
| 1 | Demand | `sheet.read_demand` | `demand` |
| 2 | Pick accounts | `accounts.py` (U2) | `accounts` |
| 3 | Fill per account | `accounts.py` / `fill.py` (U2) | `fill` |
| 4 | Route | `route.py` (U3), over `sheet.read_campaigns` | `route` |
| 5 | Research trigger | `route.py` / `research.py` (U3) | `research` |
| 6 | Write-back | `writeback.py` (U1), driven off `dispatch execute`'s report | `writeback` |
| — | Sweep (`sweep_state`) | `writeback.py` (U1) | `sweep` |
| — | Daily driver | `loop.py` | `batches` · `lanes` |

This unit (U1) owns the spine every other node imports: `models.py`
(dataclasses + lookup tables), `reasons.py` (the closed vocabulary),
`sheet.py` (the only module that talks to Google Sheets), and
`writeback.py` (pure computation over a dispatch report + a plan doc).

## Commands

```bash
set -a && . ./.env && set +a
python3 -m tools.planner plan --accounts 25                 # dry run (U2/U3 CLI)
python3 -m tools.planner plan --accounts 25 --apply          # writes to Attio + the sheet
python3 -m tools.planner writeback tools/ingest/runs/<date>-dispatch.json         # dry run
python3 -m tools.planner writeback tools/ingest/runs/<date>-dispatch.json --apply
python3 -m tools.planner loop                                # the whole day, dry
python3 -m tools.planner loop --apply --label tuesday        # the whole day, for real
python3 -m tools.planner plan --cohort tools/planner/runs/<date>-cohort.txt --label cohort-dry
python3 -m tools.planner loop --cohort tools/planner/runs/<date>-cohort.txt --label cohort
python3 -m tools.planner.test_planner                        # every suite, no network
```

**Test modules** (all green as of 2026-10-04, run via `python3 -m
tools.planner.test_planner`, no network): `test_sheet_writeback.py` 47,
`test_accounts_fill.py` 43, `test_route_run.py` 32, `test_loop.py` 25, plus
1 canonical-fixture route/research check in `test_planner.py` itself (the
umbrella runner, not a separate suite). 148 test functions total.
`fixtures/campaigns_oct_2026/campaigns_tab.json` is a verbatim read-only
snapshot of the live tab (2026-10-04); it lives in its own directory so
`FixtureSheet.from_dir(fixtures/)` never sees two files naming the same
range.

`plan` writes `tools/planner/runs/<date>-plan.json` and
`tools/planner/runs/<date>-routing.json`; `writeback` reads a persisted
dispatch report (`tools.ingest.report.build_report`'s shape) plus the plan
doc it was run against. Each lane's E goes to the row whose column-A label
matches in a fresh read of the month tab taken right before that write
(`sheet.locate_e_cell`, E column re-resolved from the fresh header), never
the row `read_demand` saw; a label that is gone or on two rows writes
nothing and stops `writeback:no_lane_row` / `writeback:ambiguous_lane`
(detail `row_moved_not_found` / `row_ambiguous`).

## `loop` — the daily driver

    python3 -m tools.planner loop [--apply] [--max-batches 20] [--label L]
                                  [--date YYYY-MM-DD] [--fixtures DIR] [--no-report]

A day is a LOOP of 25-account batches, never one big run (Luka,
2026-09-15). One batch is five steps:

1. `plan` dry, **in process** (`run.plan`, one Attio and one sheet client
   for the whole day — the loop never shells out to itself).
2. **Refill**, whenever node 3 named ANY picked account under 4 distinct
   benched-emailable slices — independent of whether the lanes still need
   more people (Luka, 2026-09-15: the outcome target is 4 emailable people
   per account, every batch, not just enough to clear today's KPI):
   `tools.finder run --account <domain> --cap-usd 2` per named account, up
   to all 25 picked, 6 children at a time, their `*-people.csv`
   concatenated into `tools/finder/runs/<date>-loop-<batch>-people.csv` and
   ingested with `tools.ingest.run run … --source finder --no-llm`. Then
   step 1 again. Each targeted account's benched-emailable count and
   distinct-slice count are snapshotted before and after the refill, so
   the batch row and the compact line both report whether it actually
   reached 4.
3. `plan` with the loop's own apply flag — this batch's `routing.json`.
4. `tools.ingest.dispatch execute <routing.json> --planner-run <plan run id>`
   (its pre-flight runs inside it).
5. KPI: P and E re-read from the sheet, and the day stops when every live
   lane has `E >= P`.

It also stops when two consecutive batches route nobody new (supply
exhausted), at `--max-batches` (default 20), or hard on any child that
exits non-zero or any child report that does not balance. Exit 1 on a hard
stop or an unbalanced ledger, 0 otherwise.

Artifacts: `tools/planner/runs/<date>-loop[-<label>].json` (the loop's own
ledgered report, one row per batch) plus
`tools/planner/runs/<date>-loop[-<label>]/batch-<n>/<step>/` holding each
in-process plan's own artifacts and run report.

**`--cohort PATH`** (Luka, 2026-09-15 evening): the accounts stage does not
pick — it takes exactly the cohort file's company record ids, in file
order (`accounts.read_cohort`, `accounts.pick_cohort`), and every other
Available account is never even arrived; a missing or unworkable id stops
`accounts:cohort_unavailable` / `accounts:not_available` so the ledger
still balances against the cohort's own size. Fill, route, research,
refill, dispatch and write-back are unchanged — with a cohort, the refill
list is simply the cohort's own under-4 accounts. `plan --cohort` records
`cohort_path` and `cohort_ids` in both `<date>-plan.json` and the run
report. `loop --cohort` runs exactly ONE batch on the cohort and stops
(a cohort is one batch by definition, never a seed for more batches); a
lane still short after that batch gets `loop:cohort_done`, not
`loop:kpi_short`/`loop:max_batches`. Refused at the CLI, like
`--accounts > 25`, when the cohort file names more than `BATCH_CAP` ids.

**`--max-push` is a `dispatch execute` flag, not a `loop.py` flag** (Luka,
2026-09-16 "Pilot plan"). `tools.planner.loop` has no `--max-push` argument
of its own; the pilot cap is passed in by the `daily-loop.js` workflow,
which appends `--max-push N` to the dispatch step only when its own
`max_push` argument is set, leaving `plan`/refill/research untouched. The
first N routable people (batch-allowlist order) reach push; the rest stop
`dispatch:pilot_cap` and are picked up by the next run. See
`tools/ingest/CLAUDE.md`'s dispatch section for the mechanics.

Gotchas that are not obvious:

- **Dry still costs money.** The finder bills the vendors with or without
  `--apply`, so a dry loop caps refill at the first 5 domains and says so
  on the batch line. Nothing else in a dry loop writes anything.
- **Dry E is `sheet + carry`; apply E is `max(sheet, baseline + carry)`.**
  A successful write-back already put the number in the sheet; adding the
  carry on top would double it.
- **A person is counted once per day, not once per batch.** A dry loop
  writes no `sweep_state`, so `pick_accounts` returns the same 25 accounts
  every batch; the loop dedupes by person record id, which is also what
  makes "routed nobody new" a true end-of-supply signal.
- **E is the SMALLER of two numbers, never the optimistic one — and
  `writeback.went_ids` is now the ONLY place that decides it** (fixed
  2026-09-16; `loop.py` used to re-derive its own cap, `_clamp_to_dispatch`,
  and that's gone). `went_ids` builds a candidate the only way either
  shape of a dispatch report allows (plan picks minus every id a stage
  explicitly stopped, minus `picks_not_in_queue`) and then GATES it hard
  against dispatch's own positive counts — `pushed`, and the `push` stage's
  own `passed` when a persisted report's `stages` are actually present —
  forcing `went` empty outright when either reads zero, and capping to the
  smaller number otherwise. `loop.py` just calls `went_ids` and trusts it;
  `by_campaign` folded to lanes is still on every batch row
  (`executed_by_lane_cross_check`) but purely as a read-only diagnostic.
- **The live `--apply --planner-run` hot path hands `went_ids` a report
  with NO `stages` key at all — this is not a bug in `went_ids`, it's the
  actual shape `dispatch.py` produces.** `Dispatcher.execute`'s `_finish`
  calls `planner_writeback(planner_run, rep, ...)` BEFORE it ever sets
  `rep['ledger']` (that assignment, and `write_report`'s own `stages` list,
  both happen AFTER). So on this shape there is never any per-stage id
  detail to subtract against — only the top-level counters. The 2026-09-16
  incident (`tools/ingest/runs/2026-09-15-cohort-go.json`: 55 leads reached
  `push`, all `push:failed`, `pushed: 0`) went over exactly this shape, so
  the OLD bare subtraction had nothing to subtract and returned every one
  of that day's 8 plan picks as "went" — E got written and 7 companies
  flipped to "In sequence" for a push that sent nothing, both reverted by
  hand. `went_ids`'s `pushed <= 0` gate (checked off the top-level counter,
  which IS present in both shapes) closes this regardless of whether
  `stages` exists. **If `dispatch.py` is ever touched to fix the ordering
  itself** (call `planner_writeback` after `rep['ledger']` is set, or hand
  it the persisted `built` dict instead of the in-progress `rep`),
  `went_ids` gets strictly MORE precise for free — it already prefers the
  `push` stage's own `passed` count the moment `stages` is present.
- **A known, pre-existing fallout of the above** (2026-09-16):
  `test_route_run.py`'s `test_writeback()` feeds a canned
  `fixtures/dispatch_report.json` (ids `person-p1`..`person-p5`) against a
  DIFFERENTLY-GENERATED plan doc from `test_plan_full_fixture_dry_batch()`
  (real ids like `a1-p08`) — the two share no ids at all. Before this fix
  that meant the bare subtraction always fell back to "credit every plan
  pick" (4 sales sends), which happened to mismatch the fixture's preset
  `E=2` and exercise `writeback:already_written`. After this fix, `went`
  is correctly capped at `dispatch_report.json`'s own `pushed: 2`, so only
  2 sales sends are credited — which now MATCHES the preset `E=2` (no
  conflict, `already_written` never fires). This is the more correct
  outcome, not a regression in `went_ids`; the test's own fixture pairing
  needs a matching update (either a dispatch report built off that plan's
  real ids, or a different preset `E`) — not made here because it lives in
  `tools/planner/test_route_run.py`, whoever next touches that file should
  close it.
- **`--planner-run` is passed, but `dispatch.planner_writeback` currently
  cannot find a callable**: `tools/planner/__init__.py` is empty, so
  `getattr(tools.planner, 'writeback')` misses and the dispatch report
  records `{"called": false, …}`. Until that is wired, an `--apply` day
  still needs `python3 -m tools.planner writeback <dispatch report> --apply`
  to put E in the sheet — the loop's carry-forward keeps the KPI honest in
  the meantime.

## The reason vocabulary

| Stage | Reasons |
|---|---|
| `demand` | `demand:no_demand` · `demand:lane_dropped` · `demand:unknown_lane` · `demand:no_day_column` |
| `accounts` | `accounts:not_available` · `accounts:no_domain` · `accounts:over_batch` · `accounts:cohort_unavailable` · `accounts:no_routable_row` |
| `fill` | `fill:person_suppressed` · `fill:no_slice` · `fill:lane_mismatch` · `fill:no_email` · `fill:not_verified` · `fill:no_linkedin_url` · `fill:channel_busy` · `fill:slice_taken` · `fill:account_cap` · `fill:catch_all_cap` · `fill:bench_stale` · `fill:no_lane_demand` (this IS `FILL_PRECEDENCE`'s order, not an alphabetised list) |
| `route` | `route:no_live_row` · `route:channel_mismatch` · `route:row_name_mismatch` · `route:sub_niche_excluded` · `route:no_campaign_id` · `route:exhausted_use_cases` (this IS `ROUTE_PRECEDENCE`'s order) |
| `research` | `research:hook_pending` · `research:hook_rejected` |
| `writeback` | `writeback:no_day_column` · `writeback:no_lane_row` · `writeback:nothing_executed` · `writeback:already_written` · `writeback:ambiguous_lane` · `writeback:sheet_error` |
| `sweep` | `sweep:not_dispatched` · `sweep:no_company` · `sweep:already_in_sequence` · `sweep:failed` |
| `batches` | `loop:refill_failed` · `loop:ingest_failed` · `loop:plan_failed` · `loop:dispatch_failed` · `loop:unbalanced` |
| `lanes` | `loop:kpi_short` · `loop:supply_exhausted` · `loop:max_batches` · `loop:cohort_done` (detail is always `E/P`) |

Flags (never affect `balance()`): `demand:capped_by_supply` ·
`accounts:refill_needed` · `accounts:not_in_queue` · `fill:catch_all_used` ·
`route:multi_use_case` · `route:segment_merged` · `research:already_approved` ·
`writeback:overwrote` · `loop:refill_incomplete` (a refill ran but one or
more of its targeted accounts still hadn't reached 4 distinct
benched-emailable slices afterward — the finder just didn't find enough;
never a stop).

`FILL_PRECEDENCE` and `ROUTE_PRECEDENCE` in `reasons.py` fix the order a row
can hit those two stages' reasons — first match wins, so a row lands in
exactly one bucket.

## Gotchas

- **`pick_accounts` orders survivors by FILLABLE bench first, recency
  second** (fixed 2026-09-15, the dry-day defect; refined the same day,
  cohort dry 3): a 25-account batch picked oldest last-touch first put 25
  untouched, near-empty imports (38 benched total) ahead of 150 accounts
  the finder had just filled with 4+ benched people each — the batch that
  could hold 100 people filled 25. The key became
  `(count == 0, -count, last_send is not None, last_send or date.min,
  rid)` — more benched emailable people wins first, oldest last-touch only
  breaks a tie at the same count. Re-run same-day: sum of benched people
  across the 25 picked accounts went from 28 to 125 and fill went from 25
  to 81 people, no code changed but the pick order.

  That still ranked on raw bench count, which cohort dry 3 (2026-09-15)
  showed was wrong for catch-all domains: `decisions.md` caps a catch-all
  domain at ONE send per cycle (`CATCH_ALL_PER_ACCOUNT`) no matter how many
  catch-all people sit on its bench, so a catch-all account with 10
  catch-all-only people is worth exactly one fillable slot, not ten — yet
  it still ranked, and occupied a slot, ahead of accounts that could
  actually fill more. 5 of 25 picked accounts in that cohort filled only 1
  person each this way, capping the batch at 85 instead of closer to 100.
  The key is now `(fillable == 0, -fillable, last_send is not None,
  last_send or date.min, rid)`, where `fillable` (`accounts._fillable_bench`)
  is `min(4, Verified count)` plus one more slot only when the account has
  a benched Catch-all person AND the company's own `catch_all` attribute
  reads 'Yes', capped at 4 overall. `AccountPick.fillable` carries the
  number into the plan doc (`to_dict()`) so an operator can see why an
  account ranked where it did. `pick_cohort` never re-ranks (a cohort is
  exact) but still computes and records `fillable` on each pick for the
  same reason.
- **A row's function is its `Department` column**; blank means WILDCARD
  (and a five-token name like `podcast/L4/Owner/11-250/podcast` has no
  function segment to fall back to). Routing matches on the person's
  FIELDS (level, function, size, approach), never on a name prefix. An L4
  person is never filtered on function at all (see the 2026-10-04 block).
- **Use case is the `copy-angle` column, and it must equal the name's last
  token** on every Live/Planning email row, because
  `tools.ingest.dispatch.use_case_token()` reads an enrollment's
  `campaign_name` and the re-entry check can only compare against that. A
  disagreement is `route:row_name_mismatch`, never a silent pick of one or
  the other.
- **`fill.tried_use_cases` ignores any enrollment whose `outcome` is
  `Never sent`** (`account_state.NEVER_SENT_OUTCOME`, matching the same
  exception `account_state.account_view` already carries). A push that
  wrote the enrollment row and then failed before the vendor accepted the
  lead must not count as "already tried this use case", the exact
  cohort-repair incident from 2026-09-15/16 (55 dead Instantly
  enrollments). Every OTHER enrollment, including `Paused`, still counts.
- **Persona is never a routing filter** (2026-10-04). The column is a
  human description (`Owner, CEO, COO, CFO, President`; `Leasing
  Manager`) and the name's persona segment (`C-suite`, `Head`) is a label;
  neither is compared against the pick. `PersonPick.persona` and
  `SliceKey.persona` exist for reports only.
- **Every Campaigns-tab column is found by HEADER, never by position**
  (2026-09-30, after Luka inserted `Status` at column B and every column
  from B to J shifted right). `sheet.campaign_columns` matches the header
  row case-insensitively, trimmed, with spaces/underscores/hyphens read as
  equal, against `sheet.CAMPAIGN_HEADERS` plus the provider's id header;
  a required header that is missing or repeated raises `SheetError`
  naming it. So the next human column move either keeps working or stops
  the run loudly — it can never silently route off the wrong column.
  Required headers (2026-10-04): name, Status, Approach, copy-angle,
  Department, niche, sub-niche, target_level, persona, Employee_range,
  required vars, channel, LinkedIn id, plus the provider's id column.
  `Offer` and `seat` are not read. `CAMPAIGNS_RANGE` is `Campaigns!A1:Z500`
  (54 rows x 17 columns today).
- **The campaign-id column is provider-selected.** `sheet.read_campaigns`
  reads `Instantly id` under `SENDING_PROVIDER=instantly` and `Smartlead
  id` under `smartlead` (`sheet.EMAIL_ID_HEADERS`); `provider=None` (the
  default) resolves from `SENDING_PROVIDER` in the environment, same as
  every other caller in this repo, and an unknown provider raises
  `SheetError`. `Instantly id` is frozen and never written on the
  Smartlead path, so old Instantly ids stay readable there for history; a
  row whose id cell is blank or absent yields an empty `campaign_id`,
  never a crash (route stops it `route:no_campaign_id`). **A LinkedIn row
  is the one exception**: its id ALWAYS comes from `LinkedIn id` (the
  LinkedIn engine's campaign ids since 2026-09-24), regardless of
  `SENDING_PROVIDER`, which selects the EMAIL provider only.
- **The sheet read is ragged — never index blind.** The Google Sheets API
  truncates trailing empty cells, so a Campaigns row can arrive with only
  its first dozen cells (no `LinkedIn id`, no `seat`) and a demand row can
  be shorter than the header. Every column read in `sheet.py` is
  bounds-checked.
- **The bench-age clock is the `active_from` on the person's
  `email_verification` value entry** (`models.active_from`), because Attio
  has no dedicated verification-date attribute — every value entry on every
  attribute carries `active_from`, verified live 2026-09-15, and this is
  the only field that means "when was this decided."
- **`write_report(label='plan')` would collide with `<date>-plan.json`.**
  The ledger report for the `plan` command uses the default label
  `planner` (`<date>-planner.json`), keeping the run report and the plan
  doc as two separate files with two separate names.
- **Only a row with Status `Live` routes** (Luka, 2026-09-30 — the
  `Status` column replaced the old TRUE/FALSE `live` column). The cell is
  normalised by `models.parse_status`: trimmed and case-insensitive,
  `live` -> Live, anything starting `archiv`/`archiev` -> Archived (the
  tab literally says `Archieved`), `planning`, blank or anything else ->
  Planning. Planning and Archived never route. `CampaignRow.status` holds
  the normalised value, `status_raw` the cell as typed (so a report can
  show an unrecognised value), and `CampaignRow.live` is derived from
  `status` — every existing `row.live` caller kept working. **As of
  2026-10-04 no row is Live**: the 10 new email rows (now sheet rows 2-11)
  are Planning with blank `Smartlead id`s, and all 35 old email rows and 8
  LinkedIn rows are Archived, so nothing routes until someone flips a row
  to `Live` (and its id is filled). Don't "fix" that by loosening the
  filter; fix the tab.
- **The planner writes `routing.json` but does NOT put anyone in the
  Campaign queue.** `tools.ingest.dispatch.execute` pushes whoever is
  already in the queue, using the routed segment `routing.json` hands it —
  the planner and the queue are two separate inputs to `execute`, not one
  pipeline. Open issue for whoever wires the CLI: decide how a planner pick
  reaches the queue before `execute` is expected to push it. Since
  2026-09-15 dispatch at least reports the gap: an allowlisted pick missing
  from the queue lands in the dispatch report's `picks_not_in_queue`.
- **`sub_niche` is two taxonomies in one Attio multiselect, not one flat
  set** (`route._sub_niche_applies`, fixed 2026-09-15). Values split into
  OPERATOR MODEL (`Third-party PM`, `Owner-operator`) and ASSET CLASS
  (`Residential - Multifamily`, `Residential - Single Family`, `Commercial
  / Retail`, `Short-Term Rental`, `HOA / Community Association`, `Student
  Housing`, plus `PM - General` — the old classifier's catch-all meaning
  "asset class never set"). The Campaigns tab mixes both freely in one cell
  and spells the asset class shorter (`Multifamily`, not `Residential -
  Multifamily`). A flat set intersection excluded an account whenever its
  only value sat in a taxonomy the row never mentioned, or used the
  longer Attio spelling — the first live dry plan
  (`2026-09-15-pick-order-dry`) stopped 44 of 81 picks
  `route:sub_niche_excluded`. The fix: for each taxonomy the ROW actually
  constrains, the account must share a value in that taxonomy OR have no
  known value there at all (unknown never excludes, in either direction;
  `PM - General` counts as unknown asset class); a taxonomy the row never
  mentions never constrains. Re-run same-day on the identical 81 picks
  (`2026-09-15-subniche-dry`): `route:sub_niche_excluded` fell from 44 to
  14, a strict subset of the original 44 — 15 were `PM - General` only, 7
  were `Residential - Multifamily` only, 8 more carried a mix that included
  one of those two, and the remaining 14 are genuine `Commercial / Retail`
  accounts against rows that list only `Multifamily` (a real, intended
  exclusion). The stop's `detail` now carries `sub_niche_failed=<tokens>`
  alongside the slice key, so an operator can read which taxonomy and
  which values actually mismatched.
- **`routing.json` carries the batch allowlist** (`route.with_people`,
  2026-09-15): one reserved top-level `"people"` key holding the sorted
  record ids of `plan.json`'s `picks` — built from the SAME list, so the
  plan and the allowlist cannot disagree. It is what makes "batches of 25
  accounts, no more" true at dispatch: routing is by SEGMENT but dispatch's
  population is the whole Campaign queue, so before this a 25-account batch
  routed 791 people who merely shared a segment key with a pick. Everyone
  outside it stops `dispatch:not_in_batch`. Never hand-edit the key out of
  a routing.json to "get more sends" — that is the defect, not a lever.
