# tools/ingest: build history

What it covers: dated narrative from `tools/ingest/CLAUDE.md` that belongs in no topic doc: the state block as of 2026-09-16/24, the test-modules note as of 2026-09-24, and the fixed-bug entries of "Things that will bite you again" (each names the regression test that now guards it).
Moved verbatim from `tools/ingest/CLAUDE.md` on 2026-10-10; the rules an agent needs every turn stay in that file.
"Above" and "below" in the moved text refer to sections of the old single file; the `## Docs` table at the end of `tools/ingest/CLAUDE.md` says where each one lives now.

## State on 2026-09-16 (LinkedIn and test lines re-stated 2026-09-24)

- **Sending provider is Smartlead.** `SENDING_PROVIDER=smartlead` is set in
  `.env` and in the Lambda's environment; the flip already happened, it is
  not a future step. Instantly gets no writes ever again. Its history
  stays readable through `InstantlyProvider`, but nothing pushes leads or
  edits campaigns there anymore.
- **The Campaigns tab (2026-09-30):** a `Status` column (Live / Planning /
  Archived) replaced the TRUE/FALSE `live` column, and every tool in this
  package finds its columns by header text, never by position (see "The
  Campaigns tab: Status and header-resolved columns" below). The 35
  original email campaigns are Archived on the tab and in Smartlead; the
  new email rows are Planning.
- **Live:** the 35 original campaigns exist in Smartlead (archived
  2026-09-30) with tab ids in the `Smartlead id` column
  (`campaign_reconcile --provider smartlead`); webhook ingress is the
  Vercel proxy (`POST /api/webhook?source=smartlead&k=...`) because the
  Lambda's own Function URL is blocked account-wide; the completion sweep
  (`sweep_completed.py`) replaces Instantly's `campaign_completed` event,
  which Smartlead does not publish.
- **Operator entry points:** `campaign_reconcile.py --provider smartlead`
  (routing + config, `--routing-only` for the e2e check), `fleet.py`
  (connect / warm / bcc / limits / report / oauth-status), `instantly_setup.py
  --provider smartlead` (pool, BCC, staggered starts; the name is
  historical, the tool is two-provider), `events.py` (webhook ingress),
  `sweep_completed.py` (daily completion sweep), `enrollment_repair.py`
  (one-off cohort repair, done), `cutover.py` (the go checklist, read-only),
  `dispatch.py` (`prepare` / `execute`, `--max-push N` for the pilot cap).
- **Tests:** the suites are listed under "Test modules" below. This file
  quotes no check counts, because they move with every change. Re-run a
  suite and read its own summary line before trusting it.
- **Run-report convention:** every station writes
  `tools/ingest/runs/<date>-<label>.json` (`--label`, default the input's
  basename); printing to stdout is never persisting. A run that doesn't
  balance (`arrived = passed + stopped`) still writes its report and exits 1.
- **Blocked on people, not code:** mailboxes from Jay's platform (fleet is
  built, Smartlead holds 0 accounts as of the last check) and Luka's go for
  the first live push, recorded in `context/process/loop-ledger.md`. See
  that file's hand-off report and `context/process/decisions.md` for the
  full decision trail.
- **LinkedIn, the second channel, goes only through the LinkedIn engine**
  (Unipile + Convex, `tools/linkedin/`, provider `unipile`). HeyReach
  retired 2026-09-24 (decisions.md 2026-09-24 17:26); nothing from it is
  pending in this package. `dispatch.py` routes email and LinkedIn out
  of the SAME `execute()` call: each Campaigns-tab row's `channel` column
  decides, Email rows go to `SENDING_PROVIDER` and every LinkedIn row goes
  to `unipile`. The design is in this file's "WPL2" section; what the
  retirement changed, and the external steps it leaves, are in "LinkedIn:
  the engine (HeyReach retired 2026-09-24)". The engine's own design and
  state: `context/process/12-linkedin-engine-prd.md`.

## Test modules (as of 2026-09-24)

**Test modules** (no network; run each with `python3 -m tools.ingest.<name>`,
or the pytest-collectable ones with `pytest tools/ingest -q`):
`test_provider`, `test_smartlead`, `test_copy_doc`, `test_render_linkedin`,
`test_fleet`, `test_fleet_order`, `test_inboxkit_export`, `test_deliverability`,
`test_preflight`,
`test_schema`, `test_ledger`, `test_ingest`, `test_account_state`,
`test_dispatch_cap`, `test_bank`, `test_person_vars`, `test_review`.

Plus the CLIs whose own fixture suites live behind `--selftest` rather than a
sibling `test_*.py` file: `campaign_reconcile`, `instantly_setup`, `events`,
`sweep_completed`, `enrollment_repair`, `cutover`, `jev`, `reply_agent`,
`referrals`, `cal` and `dev_relay`.

No counts here on purpose: a count written into this file goes stale the
next time the suite changes, and stale counts in this file have misled
sessions before. One known red as of 2026-09-24: `test_fleet` exits 1 on
`test_limits_write_failure_stops_limits_failed_verbatim` (`StopIteration`,
a date-dependent limits ramp). It was failing before the 2026-09-24
LinkedIn changes and has nothing to do with LinkedIn.

## Things that will bite you again: fixed-bug entries

Moved verbatim from that section of `tools/ingest/CLAUDE.md`. The evergreen entries stayed there or moved to `tools/ingest/docs/dispatch.md` and `tools/ingest/docs/people-bank.md`.

- **Fixed 2026-10-05 — `Queue._already_queued` read only the first 500
  Campaign queue entries.** A person queued past entry 500 looked absent and
  could be posted again. It pages the entries query now, the same way
  dispatch's sweep does.

- **Fixed (WP15 cutover) — `provider._REGISTRY` now has a `"smartlead"`
  entry** (`provider.py:178-195`, wired to `_smartlead`/`SmartleadProvider`
  alongside `"instantly"`). `SENDING_PROVIDER=smartlead` no longer raises
  `ProviderError`; `.env` sets it and every command sourcing `.env` (see
  "THE FLIP (WP15)" above) resolves to Smartlead.

- **Fixed 2026-09-15 (WP10 review) — `SENDING_PROVIDER` was inert on every
  real entry point; only the Lambda ever read it.** `dispatch.main()`
  (`dispatch execute`, the command the planner's nightly loop and the
  documented CLI both run), `preflight.main()`, and `Dispatcher.__init__`'s
  own no-argument fallback all hardcoded `Instantly(...)` instead of going
  through `provider.get()` — so setting `SENDING_PROVIDER=smartlead` in
  `.env` would silently keep pushing into Instantly on every path except
  `POST /api/dispatch-execute`. Fixed: `dispatch.main()` and
  `preflight.main()` now resolve the name first
  (`provider.resolved_name()`) and only construct through their own
  module-level `Instantly` name when it resolves to the default
  (`"instantly"`) — preserving the existing `_swap(dispatch,
  Instantly=...)` / `_swap(preflight, Instantly=...)` test-double seam —
  and go through `provider.get(name=...)` for any OTHER resolved name, so a
  real switch is never silently ignored. `Dispatcher.__init__`'s fallback
  (never exercised by any caller in this repo — every one passes its own
  provider explicitly) goes straight through `provider.get()`, no branch
  needed. `provider.get()` itself no longer validates a name against
  `PROVIDERS` and then unconditionally builds `InstantlyProvider` regardless
  of which name passed — the class WP11's "smartlead" addition to
  `PROVIDERS` would have silently returned. It is now a `{name: constructor}`
  registry (`provider._REGISTRY`); `PROVIDERS` is derived from the
  registry's own keys, so the name and the class it builds cannot drift
  apart. **Fixed (WP15 cutover) —** `deploy/deploy.sh`'s `$ENVVARS` now
  lists `SENDING_PROVIDER` (`deploy.sh:103`), defaulted
  `SENDING_PROVIDER="${SENDING_PROVIDER:-instantly}"` (`deploy.sh:117`) so a
  deploy run with no override in the shell still ships a value rather than
  an unset key. `aws lambda update-function-configuration --environment
  "$ENVVARS"` still REPLACES the Lambda's whole environment on every
  deploy, same as before — the fix is that `SENDING_PROVIDER` is now always
  one of the keys in that replacement, so it survives a redeploy instead of
  being silently wiped back to unset.

- **Fixed 2026-09-15 (WP10 review) — `InstantlyProvider.set_sequence`
  rebuilt the whole `sequences` object from `Step`/`Variant` alone,
  deleting any vendor field those dataclasses don't carry** (`delay_unit`,
  a step's `type`, a variant's own `id`, anything Instantly adds later) —
  the opposite of this file's own gotcha below ("deep-copy it and mutate
  only the delay int"). Nothing calls `set_sequence` in production today,
  but it is the Protocol's sanctioned sequence write WP11/WP12 will use.
  Fixed: when live (not dry-run, has a key), `set_sequence` now fetches the
  campaign's own current `sequences` first, deep-copies it, and mutates
  only `delay`, and per-variant `subject`/`body`/`v_disabled` on the
  MATCHED step/variant — everything else on that step or variant survives
  untouched. A step or variant beyond the live sequence's length is written
  bare (nothing to preserve); one beyond `steps`'s own length is dropped,
  since the caller asked for exactly this many. Dry-run/keyless calls (the
  common case, and every existing test) skip the read entirely and build
  the same bare shape as before, so this never turns a no-op into a network
  call.

- **Fixed 2026-09-15 — a suppressed row was stopped at `screen` AND passed
  at `write`, so the same row appeared in two stages of the funnel.**
  Neither stage's own `arrived = passed + stopped` law was ever broken —
  each stage balanced fine on its own — but reading the whole funnel
  showed the same person as both "screened out" and "written," which is
  exactly the kind of double-counting `e2e-tests.md` exists to catch.
  Screen was never actually stopping anyone in spirit: a suppressed person
  keeps going, still written and enriched, by design. Screen is an
  annotation stage now — `pipeline.ledger_row` always calls
  `screen.pass_on(row)` and flags every code the screener found instead of
  ever calling `screen.stop`. The suppressed row's one terminal stop moved
  to `queue`, under the identical code. `test_ledger_ingest_stations` and
  `test_ledger_finder_stations`'s `_stops_by_row` checks are the regression
  lock for this.

- **Fixed 2026-09-16 — `execute()`'s `_finish` called `planner_writeback`
  BEFORE the ledger was ever attached to the report, so the planner's own
  write-back could never see what actually got pushed.** `rep['ledger']`
  (and `rep['balanced']`/`rep['unbalanced']`/`rep['ledger_rendered']`) used
  to be set only AFTER `planner_writeback(planner_run, rep, ...)` ran and
  after `write_report` was called — so on the live `--apply --planner-run`
  hot path, `tools.planner.writeback` always received a report with no
  per-stage id detail at all, only the top-level counters
  (`pushed`/`by_campaign`/`needs_activation`/`picks_not_in_queue`, already
  set earlier in `execute` regardless of this bug). `tools/planner`'s own
  `went_ids` now defends itself against that shape (see
  `tools/planner/CLAUDE.md`), but dispatch should hand over the finished
  report rather than force the planner to guess around a half-built one.
  `_finish` now computes `led.to_dict()` / the ledger's own balance /
  `led.render()` straight off `led` FIRST, attaches them to `rep` under
  both `ledger` (the name this file's tests already read) and `stages`
  (the name `tools.planner.writeback.went_ids` reads), and only THEN calls
  `planner_writeback` — so the dict the planner sees, and the dict this
  function returns, agree from that point on. The persisted run report
  (`write_report`/`build_report`) is unchanged: `rep['planner_writeback']`
  still lands inside the file's own `report.planner_writeback`, exactly as
  before. `test_planner_writeback`'s case (f) (`test_ingest.py`) is the
  regression lock: a captured report must carry a `stages` list with a
  `push` stage whose own `passed` count matches the run's `pushed`.

- WP6b also adds, for the two units built alongside this fix: (i)
  pre-flight's nine new `gate:*` lead codes (`gate:lead_cap`,
  `gate:account_blocked`, `gate:account_engaged`, `gate:account_cooling`,
  `gate:stale_verification`, `gate:hook_not_approved`, `gate:catch_all_cap`,
  `gate:account_cap`, `gate:slice_active`)
  — the workspace lead-cap guard is counted from `GET /campaigns/analytics`
  `leads_count` (the same method `instantly_leads_cleanup.py` already
  uses), fleet capacity stays reported and never enforced, and
  `dispatch execute --planner-run <id>` calls `tools.planner.writeback`
  after a successful execute, import-guarded since `tools/planner` is
  built in parallel; (ii) `events.py` sets `companies.sweep_state` /
  `next_sweep`, creates an Attio task via `POST /tasks` (which goes through
  `Attio._request` and therefore MUST check `attio.dry_run` itself —
  `_request` has no dry-run guard of its own), and falls back to writing
  the DM text into the run report as a follow-up when no Slack notifier is
  installed.

- **Fixed (was: OPEN ISSUE, `python3 -m tools.ingest.test_ingest` still
  exits 1), corrected 2026-09-16.** The original problem: `test_ledger.
  test_ledger_law` did `flagged.stop('q', 'screen:do_not_contact')` on a
  `Stage('screen', REASONS['screen'], ...)`, but `REASONS['screen']` is
  `frozenset()` (see the fix directly above), so it raised `LedgerError`.
  Putting `SCREEN_SUPPRESSION` back into `REASONS['screen']` to satisfy
  that call was tried and reverted: `queue`'s `REASONS` set already carries
  every one of those same codes (needed for real, `pipeline.ledger_row`
  does `queue.stop(row, verdict.codes[0], ...)`), and `test_ledger.
  test_vocabulary_shape` separately asserts every `REASONS` code is
  globally unique across stages, so a code cannot live in both `screen`
  and `queue`'s closed stop lists at once. The actual fix: `test_ledger.
  py`'s ledger-law test now builds its `Stage('screen', ...)` with a
  scratch vocabulary (`frozenset({'screen:scratch_stop'})`) instead of the
  real, now-empty `REASONS['screen']`, a test-local fixture change, not a
  change to the real vocabulary. `test_ingest.py`'s `main()` also runs
  every test through a `_run()` wrapper that catches and records an
  exception instead of letting it escape (2026-09-15 review fix), so one
  crash can no longer silently skip `ACCOUNT_STATE_TESTS`, `PREFLIGHT_
  TESTS` or the events selftest. **Verified 2026-09-16: `python3 -m
  tools.ingest.test_ingest` exits 0, 202 checks passed.**

- **Fixed 2026-09-15 (review) — `gate:catch_all_cap` could never fire, and
  Catch-all leads never reached dispatch at all.** `dispatch._email_ok`
  accepted only a literal `"Verified"` `email_verification`; `judge_lead`'s
  "email" check reuses it verbatim, so every Catch-all person failed
  "email" before `judge_batch`'s `catch_all_kept` bookkeeping could ever be
  reached (`elif not failures` never held), and dispatch's own stage-1
  filter (`execute`, `prepare`) dropped them before routing even started —
  despite `decisions.md` calling Catch-all sendable and
  `write.SENDABLE_VERIFICATION` already including it. `_email_ok` now
  accepts `Verified` or `Catch-all`, matching `write.SENDABLE_VERIFICATION`.
  One side effect worth knowing: `judge_batch`'s `kept` dict (the general
  account-cap bookkeeping — one slot per admitted lead, up to
  `account_state.ACCOUNT_CAP`, since the 2026-09-15 rewrite below) does not
  distinguish by verification quality, so the FIRST lead at a company —
  Catch-all or not — claims a slot; a second Catch-all lead at the same
  company then fails `catch_all_cap` alone as long as there's room under the
  cap (see the account-rule entry below for what replaced the old
  one-slot-only `one_per_company`). Whether a company should be able to keep
  one Verified AND one Catch-all lead in the same run (two genuinely
  separate slots, per `catch_all_kept`'s own comment) is a separate,
  unresolved design question — untouched here since no confirmed finding
  asked for it. `test_preflight.test_judge_batch_catch_all_cap` and
  `test_gate_fixture_all_codes_reachable` are the regression lock.

- **Fixed 2026-09-15 (review) — the distinct-slice rule was inert for any
  row or active person whose `slice` was unset**, which is most of today's
  data (`outreach_track` — and therefore `slice` — is only populated by the
  finder's own CSV). `_account_codes` skipped the whole slice check
  whenever the CANDIDATE's own slice was falsy (`if candidate and
  view.slice_is_active(candidate)`), and separately `AccountView.
  active_slices` (account_state.py) drops any ACTIVE person with a falsy
  slice before `screen.py` ever sees them — so neither side of the missing
  case could ever collide, and four unclassified people at one account
  (the exact "four leasing managers" case `decisions.md` forbids) would all
  pass individually. Fixed inside `screen.py` alone (account_state.py
  wasn't ours to touch): `Screener` now caches the raw `people` fetch
  alongside each `AccountView`, and a new `_has_unclassified_active_person`
  reads it directly — when the incoming candidate's slice is unset AND an
  already-active person at the account is ALSO unclassified, that is now
  treated as a collision (`screen:slice_active`), not as "obviously
  distinct." A candidate with a known slice is unaffected.
  `test_screen_slice_active_unclassified_pair` is the regression lock.

- **Fixed 2026-09-15 (review) — a duplicate event id crashed
  `handle_batch` and lost the whole run's report.** `Stage.arrive` raises
  `LedgerError` on a second arrival of the same id, and `handle_batch`'s
  loop had no try/except around `handle(...)`, so the exception escaped
  before `write_report` ever ran — for the WHOLE batch, not just the
  duplicate row. The module's own docstring says providers retry and send
  duplicates in normal operation, and `--replay` exists specifically to
  replay a webhook log (the one input guaranteed to contain them). `handle`
  now catches that one `LedgerError`, treats the row as an already-decided
  duplicate (not re-judged, no second ledger entry — that would break
  `arrived = passed + stopped` for the row, not repair it), and returns
  `{"ok": True, "duplicate": True, ...}` instead. The events selftest's
  "handle_batch: duplicate event id" block is the regression lock.

- **Fixed 2026-09-15 (review) — the synthetic event row id, when a payload
  carries neither a provider id nor a timestamp, was too coarse and
  collapsed two genuinely different events into one on a shared ledger.**
  The fallback was `source:event:identity:today` — two separate
  `email_sent` payloads for the same address on the same day hashed to the
  identical key, so the second arrival hit the duplicate guard above and
  was silently dropped: `duplicate: True`, no second ledger entry, no
  second write, arrived=1 for two real events. `handle()` now hashes the
  WHOLE payload (`hashlib.sha256(json.dumps(payload, sort_keys=True,
  default=str))`) into that fallback key only when both id and timestamp
  are absent — a byte-identical retry still hashes the same and dedupes
  correctly, but anything that actually differs gets its own row. The
  events selftest's "row id determinism" block ("no id, no timestamp: two
  DIFFERENT payloads get different row ids" / "a byte-identical retry
  ... still dedupes") is the regression lock.

- **Fixed 2026-09-15 (review) — `campaign_completed` overwrote an Engaged
  account's `sweep_state` with `Cooling`, un-freezing an account a positive
  reply had just frozen.** `_campaign_completed` used to set `{sweep_state:
  Cooling, next_sweep: ...}` on the company whenever `company_id` was
  truthy, with no check on the account's current state — and this is the
  NORMAL sequence, not an edge case: a positive reply on day 2 fires
  `lead_interested` (`_engage` sets `sweep_state = Engaged`), the sequence
  still runs to completion on day 8 and fires `campaign_completed`
  regardless. `_campaign_completed` now reads the CLOSING enrollment's own
  `interest_status` — the identical fact `_engage` set on that same row —
  against `account_state.ENGAGED_INTEREST`, and skips the company write
  entirely when it's already engaged (the enrollment itself still closes
  either way). The events selftest's "an Engaged enrollment's completion
  never touches the company" checks are the regression lock. Known
  boundary, not fixed here: an account frozen by a DIFFERENT enrollment at
  the same company (not the one being closed) isn't caught by this
  read — flagged for Luka rather than guessed at, since closing that gap
  needs a company-level read this fix's scope didn't ask for.

- **Fixed 2026-09-15 (review) — the pre-flight gate never enforced the
  4-per-account cap or the distinct-slice rule, and the catch-all cap was
  per-run only.** `judge_lead` used to consult only
  `ACCOUNT_STATE_TO_GATE_CODE` (Blocked/Engaged/Cooling), so an account
  already 'In sequence' passed no matter how many people were already
  active there or whether the incoming lead's slice collided with one
  already active — the exact "4 leasing managers at one firm" case
  decisions.md forbids, and invisible to a lead queued before the cap was
  hit and judged again once it was (`screen.py` already caught this at
  ingest time; the gate, judging a lead again at dispatch, did not). Fixed
  by mirroring `screen._account_codes`'s already-fixed logic at the gate
  layer: on a fillable account (`AccountView.fillable`), `judge_lead` now
  checks `view.slice_is_active(candidate)` (`gate:slice_active`) and
  `view.at_cap` (`gate:account_cap`) before letting the lead through.
  `gate:catch_all_cap` also gained a cross-run half: `fetch_account_views`
  now also reports, per company, whether a currently-active person there
  is already a Catch-all address (`Gates.catch_all_active`, read off the
  same rows already fetched for the account view — no extra request), so a
  second run cannot stack a second Catch-all lead onto an account that
  already has one in flight; the same-run `judge_batch.catch_all_kept`
  check is unchanged and still catches the same-run case.
  `test_preflight.test_judge_lead_account_cap_and_slice_active` and the
  extended `test_gate_fixture_all_codes_reachable` are the regression lock.

- **Fixed 2026-09-15 (review) — an unguarded Attio read inside
  `dispatch.execute()` could abort the whole run before a report was ever
  written.** `preflight.fetch_account_views(...)` was called directly in
  `execute()` with no try/except; an Attio outage mid-`referencing()` call
  raised `AttioError` straight out of `execute()`, even though the sweep
  and campaign gate earlier in the same run had already done real,
  reportable work. `execute()` now catches `AttioError` around that one
  call and degrades to `account_views=None` (the same "not fetched, this
  check cannot run" state `Gates`/`judge_lead` already handle) rather than
  crashing — `_finish` still runs and a report still gets written.
  `preflight.fetch_lead_cap` got the equivalent guard around its own
  Instantly read (matching `fetch_accounts`'s existing try/except
  pattern), for the same reason.

- **Fixed 2026-10-09 (6b8b270) — `screen()` needs `row` for the slice rule.**
  `run.py`'s CLI loop used to call it without one, so the CLI path skipped
  `screen:slice_active` and the bench marker. It now passes the row, like
  `pipeline.run_pipeline`.

- **Fixed 2026-09-15 — `screen:slice_active`/`screen:account_cap` used to be
  unreachable.** `_account_codes` used to only check the slice/cap rule when
  the account read Available, but `account_state.account_view` can only
  reach Available once `active_person_ids` is empty — "In sequence"
  (precedence step 3) fires on any non-empty `active_person_ids` first, and
  `at_cap`/`active_slices` are themselves derived from that same set. So the
  moment either code's condition would be true, the row had already stopped
  one branch earlier as `screen:account_in_sequence` — the effective account
  cap was ONE person, not the four `04-decision-layer.md` node 4 calls for.
  Fix: `AccountView.fillable` (Available, or In sequence with room) is what
  `_account_codes` checks now, not `available` — Blocked/Engaged/Cooling/
  Exhausted still block outright, "In sequence" alone falls through to the
  slice/cap check. `screen:account_in_sequence` stays a valid reason code but
  `Screener.screen()` can no longer emit it. See `test_ledger_finder_stations`
  (rows 6, 10, 11) and `docs/ingest-flow.md`.

- **Fixed 2026-09-15 — `bench_decision` used to bench every row from a
  source without an `email_verification` column.** Only the finder's own
  CSV populates that column (sources.py); AMPLE_LEADS/GENERIC never do, so
  it read `None` on every row, and the rule required the literal string
  `"Verified"` — `None != "Verified"`, so every Ample Leads / TAM row
  benched, and Catch-all (a sendable state per `decisions.md`) benched too.
  `write.SENDABLE_VERIFICATION = {"Verified", "Catch-all"}`; `None` (never
  told) no longer benches a row that has an email, only an explicit bad
  value does.

- **Fixed 2026-09-15 — `enrich.slice_for_row` hardcoded approach to
  `"sales"`.** The exact bug the WP2 review already caught and fixed in
  `schema.py` (01-crm-schema.md §2), just not carried into ingest: L1-L3
  defaulted to `"sales"` regardless of lane, and L4 got a two-token,
  unroutable slice (`Ops/L4`) that `slice:already_set` would then make
  permanent. `enrich.slice_for_row` now mirrors `schema.slice_for` exactly
  — approach comes from `row.outreach_track` via
  `enrich.OUTREACH_TRACK_TO_APPROACH` (byte-identical to `schema.py`'s), at
  every level, or the slice stays unset (`enrich:slice_no_outreach_track` /
  `enrich:slice_unmapped_outreach_track`) rather than guessed. Row.
  outreach_track is new (normalize.py) and only the finder's CSV maps it
  today (sources.py) — the research pass writes it directly to Attio for
  everything else, so most ingested rows simply don't have it yet, same as
  before the research pass ran for `schema.backfill_slice`.

- **Fixed 2026-09-15 — a finder row's own `slice` column was trusted
  whole, so a two-token `function/level` slice (no approach) slipped
  through as if it were complete.** The bug directly above fixed the
  hardcoded `"sales"` fallback in `enrich.slice_for_row` itself, but left
  the `if row.slice: return row.slice, None` fast path unguarded — and a
  finder run with no `--demand` file now legitimately emits exactly that
  two-token slice (`tools/finder/rank.py`, `_select_approach`: no demand
  means the approach is genuinely unknown, not a default). Passed through
  unchanged, it would have written a malformed, unroutable slice to Attio
  instead of the hardcoded-but-complete one this file already fixed once.
  `slice_for_row` now only trusts a source `slice` with three non-empty
  tokens (function AND level AND approach); anything shorter — including
  blank — falls through to the same `row.outreach_track` derivation every
  other slice-less row gets, landing on the existing
  `enrich:slice_no_outreach_track` flag rather than a new code. `row.
  target_level`/`row.role_type` are separate CSV columns and land either
  way. Rows 13-14 of `fixtures/finder_sample.csv` and
  `test_enrich_slice`'s row13/row14 checks are the regression lock.
