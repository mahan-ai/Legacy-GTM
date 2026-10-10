# Planner reference — modules, tests, reason vocabulary, gotchas in full

Covers the `daily_review.py`/`batch_index.py` module descriptions, the
full test-module list and fixtures, the full closed reason vocabulary, and
every Gotchas bullet in full. Moved verbatim from `tools/planner/CLAUDE.md`
on 2026-10-10; the rules an agent needs every turn stay in that file.

| Module | What it does |
|---|---|
| `daily_review.py` | The daily outbound review (Luka, 2026-10-07/08), read-only toward every vendor and Attio. Opens with vendor health: per paid vendor (Findymail, Prospeo, Anymailfinder, Icypeas, Enrow, vulnv, Apify, Exa, OpenRouter) calls, finds, refusals, errors with HTTP status and $ over 24h and 7 days, from the contact reports' `vendor_calls` (since 1600692; older reports add finds and $ only, shown as `57+` calls), the find runs, the hooks state, the live Apify run list and OpenRouter's `/key`; live balances from each vendor's free read plus the InboxKit wallet. Red flags lead: calls with zero finds, any refusal or error, a failed balance read, a balance under its floor or a bad plan, a renewal within 10 days. Then north-star pace (Attio positive enrollments/people from `count_from`, ICP-eligible, vs the straight line to 100 by 2026-12-31, and people sequenced per day vs the needed pace), batch KPIs since the last review and cumulative (the KPI file's definitions via `fill.screen_person`, by size band and channel, email find rate by rung, vendor $ per sequenced lead from `batch_index.build_row`), one bottleneck line vs the baseline, open tests, and the two batch tables. Floors, renewals, open tests, the baseline and T1–T3 live in `context/history/review-watchlist.json`. Writes only its run report (`<date>-daily-review.json`) and, with `--write`, one block in `context/history/outbound-kpis.md` (newest first, atomic replace, one per day); "since the last review" = batches not covered by the newest report that wrote its block |
| `batch_index.py` | One summary row per outbound batch (`build_row`), read from the run files already on disk across `tools/finder`, `tools/planner`, `tools/research` and `tools/ingest` for one `<batch>` label — accounts + sizes from the frozen `<plan_date>-<batch>-final-plan.json`, finder/contact/review spend and outcomes, `listing_groups` from the facts files the plan named, `picks`/`share_check` from the plan's own `allocation`, openers/hooks research counts, `minutes_by_step` from each step's own timestamps. Every field is `null` when its source file doesn't exist yet — a batch mid-run is a valid, partial row. `--append` adds it as one line to `context/history/batch-index.jsonl` (append-mode only, refuses a second row for the same batch label); without it, prints the row as JSON |

**Test modules** (all green as of 2026-10-05 after the WP-C fixes, run
via `python3 -m tools.planner.test_planner`, no network):
`test_sheet_writeback.py` 55, `test_allocate.py` 18, `test_chain.py` 21
(the Fallback chain walk, facts reader, facts-needed, `person_vars`; added
2026-10-05), `test_accounts_fill.py` 47, `test_route_run.py` 47 (counts as of
2026-10-08, the size split),
`test_loop.py` 20, `test_channels.py` 18 (email + LinkedIn, the 50/50 note test and failed lookups as LinkedIn supply, 2026-10-08),
plus 1 canonical-fixture check in `test_planner.py` itself (the umbrella
runner, not a separate suite). Run separately:
`python3 -m tools.planner.test_summary` (24) and
`python3 -m tools.planner.batch_index --selftest`. `fixtures/allocation_oct_2026/` is the allocation fixture (the live
Oct 2026 month tab, the live Campaigns header with `Share %`, the Rules
tab, four accounts whose people each land in one declared bucket; since
2026-10-05 a `Fallback` column and the chain row 2 -> row 14
`listing-named` -> row 9 content, row 2 needing the listing facts); the
tests patch it in memory, never on disk.
`fixtures/campaigns_oct_2026/campaigns_tab.json` is a verbatim read-only
snapshot of the live tab (2026-10-04); it lives in its own directory so
`FixtureSheet.from_dir(fixtures/)` never sees two files naming the same
range.

`plan` (not `--what-if-live`) writes `tools/planner/runs/<date>-plan.json`, `<date>-routing.json`,
`<date>-research.json`, `<date>-refill.json` (`refill_accounts`: picked
accounts never searched; `reverify_people`) and
`<date>-<label>-contact.json` (the routed picks with `needs_contact`, the
contact step's input) and `<date>-<label>-facts-needed.json` (the listing
researcher's input, the 2026-10-05 research block); `writeback` reads a persisted
dispatch report (`tools.ingest.report.build_report`'s shape) plus the plan
doc it was run against. Each lane's E goes to the row whose column-A label
matches in a fresh read of the month tab taken right before that write
(`sheet.locate_e_cell`, E column re-resolved from the fresh header), never
the row `read_demand` saw; a label that is gone or on two rows writes
nothing and stops `writeback:no_lane_row` / `writeback:ambiguous_lane`
(detail `row_moved_not_found` / `row_ambiguous`).

## The reason vocabulary

| Stage | Reasons |
|---|---|
| `demand` | `demand:no_demand` · `demand:lane_dropped` · `demand:unknown_lane` · `demand:no_day_column` |
| `accounts` | `accounts:unreachable` · `accounts:out_of_icp` · `accounts:not_in_icp` · `accounts:nobody_found` · `accounts:not_available` · `accounts:no_domain` · `accounts:over_batch` · `accounts:cohort_unavailable` · `accounts:no_routable_row` |
| `fill` | `fill:person_suppressed` · `fill:no_persona` · `fill:replied` · `fill:in_sequence` · `fill:contacted_recently` · `fill:left_company` · `fill:lookup_failed` · `fill:no_row` · `fill:linkedin_level` · `fill:linkedin_presence` · `fill:no_share` · `fill:exhausted_use_cases` · `fill:level_taken` · `fill:catch_all_cap` · `fill:account_cap` · `fill:no_row_fits` · `fill:held_planning` · `fill:over_daily_total` (this IS `FILL_PRECEDENCE`'s order, not an alphabetised list) |
| `route` | `route:no_live_row` · `route:channel_mismatch` · `route:linkedin_level` · `route:row_name_mismatch` · `route:sub_niche_excluded` · `route:no_campaign_id` · `route:exhausted_use_cases` (this IS `ROUTE_PRECEDENCE`'s order; `route:no_e_row` is a flag, `route:segment_conflict` retired) |
| `research` | `research:hook_pending` · `research:hook_rejected` |
| `writeback` | `writeback:no_day_column` · `writeback:no_lane_row` · `writeback:nothing_executed` · `writeback:already_written` · `writeback:ambiguous_lane` · `writeback:sheet_error` |
| `sweep` | `sweep:not_dispatched` · `sweep:no_company` · `sweep:already_in_sequence` · `sweep:failed` |
| `batches` | `loop:refill_failed` · `loop:ingest_failed` · `loop:plan_failed` · `loop:dispatch_failed` · `loop:unbalanced` |
| `lanes` | `loop:kpi_short` · `loop:supply_exhausted` · `loop:max_batches` · `loop:cohort_done` (detail is always `E/P`) |

Flags (never affect `balance()`): `demand:capped_by_supply` (a lane's
picks below its P) · `accounts:refill_needed` (picked, never searched) ·
`accounts:size_band_short` (picked into a short size band's slot) ·
`fill:catch_all_used` · `fill:not_in_queue` · `fill:slice_derived` ·
`fill:persona_from_title` · `fill:persona_from_level` · `fill:needs_contact` ·
`fill:fell_back` (the walk landed past the chain head; detail `head -> row`) ·
`fill:facts_pending` (no `--facts`, or no unexpired `listing_category` for
the account: the pick kept its head, whose chain needs listing facts) ·
`fill:presence_needed` (listed in presence-needed: a LinkedIn row fits,
no unexpired presence verdict) ·
`route:multi_use_case` · `route:segment_merged` · `research:already_approved` ·
`writeback:overwrote` · `loop:refill_incomplete` (a refill ran but one or
more of its targeted accounts still hadn't reached 4 distinct
benched-emailable slices afterward — the finder just didn't find enough;
never a stop).

`FILL_PRECEDENCE` and `ROUTE_PRECEDENCE` in `reasons.py` fix the order a row
can hit those two stages' reasons — first match wins, so a row lands in
exactly one bucket.

## Gotchas

- **`pick_accounts` ranks by the people bank, not by verified emails.** The
  key is `(0 if bank candidates else 1 if never searched else 2,
  -levels covered, last_send is not None, last_send or date.min, rid)`:
  an account whose banked, not-yet-contacted target people cover more
  levels wins, a never-searched account comes next (it goes to Find People
  and is listed in the refill output), oldest last-touch breaks ties.
  `AccountPick.fillable` is the number of levels covered,
  `bank_candidates` and `levels_with_candidates` say why; `pick_cohort`
  never re-ranks but records the same fields. `benched_emailable` and
  `distinct_slices` are still recorded because `loop.py` snapshots them.
- **A row's Department is a comma list** (`CampaignRow.departments`);
  blank means WILDCARD (and a five-token name like
  `podcast/L4/Owner/11-250/podcast` has no function segment to fall back
  to). The allocator compares it to the person's `role_type`
  (`Operations`, `Leasing`, `Executive / Owner`, ...); route's field path
  checks membership of the pick's function. Neither matches a name prefix.
  An L4 person is never filtered on Department at all.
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
- **Persona groups people; the persona COLUMN is never compared.** The
  column is a human description (`Owner, CEO, COO, CFO, President`;
  `Leasing Manager`) and the name's persona segment (`C-suite`, `Head`) is
  a label. The person's persona (record, title, or level + role fallback)
  decides which group they are split in; the row's level and Department
  decide which rows the group can use.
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
  pipeline. How a pick reaches the queue today (2026-10-09): an **email**
  pick is queued by `tools.finder contact` when it finds the email (or by
  ingest); a **LinkedIn** pick is queued only by
  `context/process/workflows/batch/linkedin_approve_queue.py`, run after each
  batch. An allowlisted pick missing from the queue lands in the dispatch
  report's `picks_not_in_queue` (normal for picks with no email).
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
  record ids of `plan.json`'s ROUTED `picks` (2026-10-05: a pick stopped at
  route is left off, or it would ride a segment another pick routed) —
  built from the SAME list, so the plan and the allowlist cannot disagree.
  `writeback.went_ids` never credits a pick whose `campaign_ids` is `[]`. It is what makes "batches of 25
  accounts, no more" true at dispatch: routing is by SEGMENT but dispatch's
  population is the whole Campaign queue, so before this a 25-account batch
  routed 791 people who merely shared a segment key with a pick. Everyone
  outside it stops `dispatch:not_in_batch`. Never hand-edit the key out of
  a routing.json to "get more sends" — that is the defect, not a lever.

## Full node table and spine (verbatim)

| # | Node | Module | Ledger unit |
|---|---|---|---|
| 1 | Demand + daily totals + Rules | `sheet.read_demand`, `sheet.read_daily_totals`, `sheet.read_rules` / `max_per_level` | `demand` |
| 2 | Pick accounts | `accounts.py` (bank candidates first, never searched next) | `accounts` |
| 3 | Refill trigger | `accounts.py` (`accounts:refill_needed` = never searched) | `accounts` (flag) |
| 4 | Fill + allocate | `fill.py` (screening, one per level, `l3_first_name`) + `allocate.py` (Share % split, the chain walk) + `facts.py` (the R1 reader) | `fill` |
| 5 | Route | `route.py`, the one assigned row over `sheet.read_campaigns` | `route` |
| 6 | Research trigger | `research.py` | `research` |
| 9 | Write-back | `writeback.py`, driven off `dispatch execute`'s report | `writeback` |
| — | Sweep (`sweep_state`) | `writeback.py` | `sweep` |
| — | Daily driver | `loop.py` | `batches` · `lanes` |

The spine every node imports: `models.py` (dataclasses + lookup tables),
`reasons.py` (the closed vocabulary), `sheet.py` (the only module that
talks to Google Sheets). `run.py` wires nodes 1-6 and writes the
artifacts; `__main__.py` is the CLI.

## Full commands list (verbatim)

```bash
set -a && . ./.env && set +a
python3 -m tools.planner plan --accounts 25                 # dry run
python3 -m tools.planner plan --accounts 25 --what-if-live --label whatif   # Planning rows read Live, dry only
python3 -m tools.planner plan --accounts 25 --apply          # writes to Attio + the sheet
python3 -m tools.planner plan --date 2026-10-05 --fixtures tools/planner/fixtures/allocation_oct_2026 --no-report
python3 -m tools.planner writeback tools/ingest/runs/<date>-dispatch.json         # dry run
python3 -m tools.planner writeback tools/ingest/runs/<date>-dispatch.json --apply
python3 -m tools.planner loop                                # REFUSES (exit 2) until ported; the day runs via daily-loop.js
python3 -m tools.planner plan --cohort tools/planner/runs/<date>-cohort.txt --label cohort-dry
python3 -m tools.planner plan --cohort <cohort> --label b1-p2 --facts tools/research/runs/<date>-<label>-facts.json   # walk the chains
python3 -m tools.finder presence --needed tools/planner/runs/<date>-b1-p2-presence-needed.json --label b1-presence   # paid, ~$0.005/person
python3 -m tools.planner plan --cohort <cohort> --label b1-f1 --facts <listing facts> --facts tools/finder/runs/<date>-b1-presence-presence-facts.json
python3 -m tools.planner hookable tools/planner/runs/<date>-research.json --out <path>   # email OR LinkedIn
python3 -m tools.planner.test_planner                        # every suite, no network
python3 -m tools.planner.batch_index --batch <label> --plan-date <D> --today <T> [--append]   # one summary row per batch, below
python3 -m tools.planner.batch_index --selftest               # fixtures only, no network
python3 -m tools.planner.daily_review [--date D] [--write] [--slack]   # the daily outbound review; dry = prints only
python3 -m tools.planner.test_daily_review                    # its fixture tests, no network
```
