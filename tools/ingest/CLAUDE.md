# tools/ingest — lead ingest pipeline

Turns a scraper CSV into reviewed, deduplicated, enriched Attio records. Six
stations, specified in `docs/ingest-flow.md`. Also home to the dispatch queue
(the Hive agent's tools) and webhook event ingress.

Deliberately **not deployed as a service** for bulk work: the CLI runs on
demand when a lead list arrives. The same code ships as the `gtm-ingest`
Lambda when n8n or the Hive agent needs to call it (one resolver, two callers).

```bash
python3 -m tools.ingest.run inspect leads.csv    # headers + chosen mapping, no API calls
python3 -m tools.ingest.run clean   leads.csv    # Station 1 only, every drop with a reason
python3 -m tools.ingest.run match   leads.csv    # Stations 1-2 against Attio, read-only
python3 -m tools.ingest.run run     leads.csv    # all six stations, DRY RUN
python3 -m tools.ingest.run run     leads.csv --apply   # the only thing that writes
```

```bash
python3 -m tools.ingest.qualify sweep           # re-check Campaign queue vs icp.json, dry
python3 -m tools.ingest.qualify sweep --apply   # remove failing entries (records untouched)
```

```bash
python3 -m tools.ingest.schema check                    # which attributes and options exist, read-only
python3 -m tools.ingest.schema apply                    # what would be created, dry
python3 -m tools.ingest.schema apply --apply            # create them (idempotent; a second run says no_changes)
python3 -m tools.ingest.schema backfill-slice           # count what would get a slice, dry
python3 -m tools.ingest.schema backfill-slice --apply   # refuses above 3,000 people
```

**The ICP gate** (`qualify.py` + `icp.json`): everything is always written to
Attio; the gate only decides who enters the Campaign queue. Deterministic rule
over record facts (niche, size band, target level) — AI writes the facts, the
gate reads them, a missing fact flags instead of failing. ICP changed = edit
`icp.json`, run the sweep. Attio auto-enrichment keeps changing company facts
in the background, so re-run the sweep periodically.

Needs `ATTIO_API_KEY` in the environment (`set -a && source .env && set +a`).
No dependencies outside the standard library — `urllib`, `csv`, `dataclasses`.
Tests: `python3 -m tools.ingest.test_ingest` and `python3 -m tools.ingest.test_schema` (both no network).
Deploy: `./tools/ingest/deploy/deploy.sh` (idempotent; plain zip, no Docker).

| Module | Station | Notes |
|---|---|---|
| `provider.py` | — | The `SendingProvider` interface: the normalised `Campaign`/`Account`/`Event`/`Step` dataclasses, `SEND_EVENTS`, and the `provider.get(dry_run=…)` factory selecting on `SENDING_PROVIDER`. No network, no vendor knowledge — this is our own vocabulary |
| `instantly.py` | — | The Instantly client, `InstantlyProvider` (`Instantly` kept as a deprecated alias); `dispatch.py` re-exports it so every existing import keeps working |
| `sources.py` | 1 | Per-source column maps — `ample_leads`, `generic`, `finder`. Adding a source = one `Mapping` entry |
| `normalize.py` | 1 | The 13 clean checks; DENY drops the row, MODIFY repairs it |
| `resolve.py` | 2 | Match cascade — **one resolver, two callers** (CSV + n8n webhooks) |
| `screen.py` | 4 | Eligibility. Suppressed people are still written and enriched |
| `account_state.py` | 4 | Shared account state machine — Available/In sequence/Engaged/Cooling/Exhausted/Blocked, imported by `screen.py` and by `tools/planner`; pure, no network |
| `write.py` | 5 | Company first, merge-safe, fills blanks only unless `--overwrite` |
| `queue.py` | 6 | Campaign queue list; agent picks a campaign per *segment* |
| `llm.py` | 3 | The model tail, via OpenRouter. Optional by construction |
| `dispatch.py` | — | Drains the queue: `prepare` (segments out) / `execute` (routing in) |
| `preflight.py` | — | Campaign + lead pre-flight, run inside `execute`; pure judges over fetched facts |
| `instantly_setup.py` | — | Configures the ten PM-lane campaigns and assigns the one shared mailbox pool. Never touches status |
| `instantly_leads_cleanup.py` | — | Exports non-PM Completed/Paused campaigns to `context/research/data/instantly-exports/`, then optionally deletes those leads to free workspace slots |
| `attio.py` | — | The only module that talks to Attio |
| `bench_models.py` | — | Scores a candidate model against ground truth before you trust it |
| `schema.py` | — | Attio attribute + option management. Create-only: never deletes, renames or archives. `check` reads, `apply --apply` creates, `backfill-slice` stamps the slice |
| `smartlead.py` | — | `SmartleadProvider`, the whole `SendingProvider` surface against `https://server.smartlead.ai/api/v1`, plus the `--smoke` CLI that resolves the 14 open API questions. Auth is a QUERY PARAMETER |
| `smartlead_categories.json` | — | Smartlead lead-category name → our event name. Configuration, not code; WP14 fills in Luka's real category names |

**Everything is dry-run by default.** `Attio(dry_run=True)` is the constructor
default, so a caller who forgets gets a no-op rather than a surprise mutation.

## The sending provider

One switch: `SENDING_PROVIDER` in `.env`, default `instantly`. Everything
that sends mail goes through the `SendingProvider` interface in
`provider.py` rather than through a vendor client directly, so a second
implementation (Smartlead, WP11) can land beside `InstantlyProvider` without
touching a judge. Read `context/process/10-smartlead-migration.md` for the
full design; the load-bearing facts for anyone editing this package:

- **`Campaign.status` is our own vocabulary**, not the vendor's —
  `draft | active | paused | completed | stopped | unhealthy | unknown`.
  `preflight.judge_campaign` judges this word, never a vendor int or string.
- **`Step.delay_after_days` is ALWAYS days-to-wait-AFTER a step, last step
  0**, whatever the vendor's own convention is (Instantly already counts
  this way; Smartlead counts the opposite way and converts at its own
  boundary). `preflight.delays_ok` never learns which vendor is behind it —
  this is the exact bug (`[0, 3, 5]` vs `[3, 5, 0]`) that burned two podcast
  batches, and normalising it here is what stops a second provider from
  reintroducing it.
- **A judge never sees a vendor dict.** `campaign()`, `campaigns()` and
  `accounts()` return normalised `Campaign`/`Account` dataclasses; every
  provider is responsible for presenting itself in our terms, not the other
  way round.
- **`campaign_raw`, `campaigns_raw` and `accounts_raw` are the vendor-shaped
  reads** the three Instantly-only CLIs (`instantly_setup.py`,
  `campaign_reconcile.py`, `instantly_leads_cleanup.py`) still use, because
  they work on Instantly's own dict shape by design (`build_patch`,
  `judge_check`, `_canonical_sequences`, `classify`, the export CSVs) and
  construct `InstantlyProvider` directly rather than going through
  `provider.get()`.
- **One-wave aliases, removed in WP11**: the `instantly=` keyword (kept
  alongside `provider=` on `instantly_setup.configure` and
  `campaign_reconcile.apply_actions`), the name `Instantly` (an alias for
  `InstantlyProvider`), `Dispatcher.instantly`, `report['already_in_instantly']`
  (written beside the new `report['already_in_campaign']`), and
  `preflight`'s raw-dict shim.

## The Smartlead provider (WP11)

`smartlead.py` is `SmartleadProvider`, the whole `SendingProvider` surface
against `https://server.smartlead.ai/api/v1`. Read
`context/process/10-smartlead-migration.md` for the full design; the
load-bearing facts for anyone editing this module:

- **Commands**: `python3 -m tools.ingest.test_smartlead` (fixtures only, no
  network) and `set -a && . ./.env && set +a && python3 -m
  tools.ingest.smartlead --smoke` (live, resolves the 14 open API questions
  from design §7). **This module has no `--apply` flag.** Its only write
  path is `--smoke`'s own `zz-smoke-<date>` campaign, created and deleted
  inside one run, inside a try/finally — it never touches a real campaign,
  mailbox or lead.
- **The api_key is a query parameter, never a header, and a built URL is
  never logged.** It lands in Smartlead's access logs; every message naming
  a URL goes through `redact()` first.
- **The delay inversion, both directions, lives only in `smartlead.py`.**
  Ours is days-to-wait-AFTER a step (last step 0); Smartlead's
  `seq_delay_details.delay_in_days` is days-to-wait-BEFORE this step.
  `to_smartlead_delays([3,5,0]) == [0,3,5]`; the read path is the exact
  inverse. `preflight.delays_ok` is never edited and never learns this. This
  is the exact bug class that double-sent both September campaigns.
  **LIVE-VERIFIED 2026-09-15** (`tools/ingest/runs/2026-09-15-smartlead-smoke-{6,7}.json`,
  `round_trip_ok: true`, reproduced twice) — the two earlier same-day
  reports (`-smoke.json`, `-smoke-2.json`, `round_trip_ok: false`) were a
  DIFFERENT bug, not this inversion: `POST /campaigns/{id}/sequences` 400s
  on `sequence_variants` (see `_build_sequences_payload`'s docstring), which
  raised before the write ever landed. Fixed by never sending
  `sequence_variants`; the inversion itself was correct the whole time. If
  the round trip ever fails again, do not assume it's this — check the
  actual exception first.
- **A campaign's BCC is the INTERSECTION of its assigned accounts' `bcc`
  fields, not the union.** Smartlead has no per-campaign BCC; `crm@naironai.com`
  lives on the mailbox. A campaign "has BCC" iff EVERY assigned sender
  carries it, and an empty pool reads `()` so the check fails rather than
  vacuously passes. `judge_campaign` is untouched because the provider fills
  `Campaign.bcc`.
- **A disabled variant has no known Smartlead representation.**
  `Variant.disabled` always reads False off Smartlead and `set_sequence`
  never attempts to write it. This is a known unknown adjacent to §7, not a
  bug — do not re-derive it as one.
- **`SMARTLEAD_STATUS` is the only place a Smartlead status spelling
  lives**, mirroring `preflight.STATUS_NAME`'s role for Instantly.
  `preflight.py` is never edited to learn one. `ARCHIVED` normalises to
  `stopped`; `COMPLETED` is unverified. The WRITE enum is different again —
  `START` (not `ACTIVE`), `PAUSED`, and **`STOPPED` is permanent and is
  refused in code**.
- **`activate()` is the only status write in the module**, and it carries
  Smartlead's own documented constraint: sequences cannot be edited while
  ACTIVE, so an active campaign is PAUSED, changed, then STARTed, counting
  `self.reactivations` exactly as `InstantlyProvider._patch_and_recover` does.
  Unlike that precedent, which recovers from a pause INSTANTLY itself
  causes, `activate()` deliberately causes this one — so the resume ALWAYS
  runs even when the edit inside raises, and the edit's exception is
  re-raised afterwards. A campaign this method paused must never be left
  paused silently just because the edit failed.
- **`unsubscribe_lead` is IRREVERSIBLE** on Smartlead and is never called
  from any path except the one the design names for it. `--smoke` never
  calls it; nothing in WP11 calls it.
- **`add_lead` promotes `website`, `location`, `linkedin_profile` and
  `phone_number` OUT of `custom_fields` into Smartlead's own first-class
  lead fields.** Consequence WP12 must honour: copy referencing
  `{{company_domain}}`, `{{primary_location}}`, `{{linkedin}}` or
  `{{phone}}` no longer resolves as a custom field — the variable rename map
  at campaign-creation time has to account for it alongside the
  `{{firstName}}` → `{{first_name}}` rewrite.
- **The custom-fields cap is NOT enforced** (`CUSTOM_FIELD_CAP = None`): §7
  Q3 claims a 20-key limit and we send ~25. **LIVE-MEASURED 2026-09-15**:
  `--smoke` now reads the lead BACK and counts `custom_fields` on it (an
  `add_lead` 2xx/`upload_count` alone can't tell — Smartlead reports
  `upload_count: 1` whether it kept every key or silently dropped some) —
  all 25 pushed keys landed, no cap observed at 25. `CUSTOM_FIELD_CAP`
  stays `None` on that evidence; re-measure if a future account/plan
  behaves differently.
- **`POST /campaigns/{id}/schedule` takes the WHOLE schedule object, not a
  field patch** — a single-field POST 400s with `"timezone" is required`,
  confirmed live 2026-09-15. `_post_full_schedule` (used by both
  `update_campaign` and `create_campaign`) reads the campaign's current
  schedule and layers the desired fields on top before posting. **The READ
  and WRITE endpoints use DIFFERENT field names for the same data** —
  `GET /campaigns/{id}` nests it under `scheduler_cron_value`
  (`tz`/`days`/`startHour`/`endHour`) plus top-level `min_time_btwn_emails`/
  `max_leads_per_day`, while the WRITE endpoint takes flat
  `timezone`/`days_of_the_week`/`start_hour`/`end_hour`/
  `min_time_btw_emails`/`max_new_leads_per_day` — `_current_schedule_for_write`
  is the one place that translation happens; `assemble_campaign` reads the
  live (nested) shape directly for `Campaign.schedule`, with the flat shape
  kept only as a fixture fallback. A campaign with NO schedule configured
  yet has nothing to merge `timezone` in from — `_post_full_schedule`
  raises `ValueError` rather than guess one; the first schedule write for
  any campaign must be a complete one (WP13's job when it first connects a
  campaign to the fleet).
- **`accounts()`'s fleet cache is keyed by the `warmup_stats` flag itself**,
  not one shared map — a `warmup_stats=False` fetch omits every account's
  warmup data, so caching it under one key let a later
  `accounts(warmup_stats=True)` call be silently served that no-warmup
  snapshot instead of ever making the per-account warmup-stats calls it
  asked for. Each flag value gets its own fetch and its own cache entry.
- **`campaigns_holding` is one request per address** (no 100-per-request
  batch exists), and whether the response lists every campaign membership or
  just one is §7 Q2, unresolved. The parser is deliberately written to never
  assume a single-campaign response is complete.
- **`analytics()` carries `leads_count` and `contacted_count` beside the
  Smartlead names** so `preflight.fetch_lead_cap` and
  `instantly_leads_cleanup`'s arithmetic read the same keys on either
  provider. `lead_cap` is sized to the Pro plan (`SMARTLEAD_LEAD_CAP =
  30_000`, `SMARTLEAD_LEAD_CAP` env override, `<= 0` means no ceiling).
- **`normalise_event` never produces `campaign_completed`** — Smartlead
  publishes no such event (design §2.6); the deterministic sweep is WP14's
  `sweep_completed.py`. And **`FIRST_EMAIL_SENT` is refused in code, not
  only in the webhook subscription**, because it and `EMAIL_SENT` both fire
  on step 1 and would double-count `emails_sent` — the same posture as
  `events.HEYREACH_IGNORED`.
- **Every write's read-back check compares by value (`_write_verified`),
  never truthiness.** `bool(x) != bool(y)` passes any two non-empty values
  regardless of whether they're EQUAL — that's exactly how a rename posted
  to the same `/settings` route `update_campaign` uses could report
  "verified" when the old and new names were merely both non-empty.
  `create_campaign`, `update_campaign` and `rename_campaign` all compare
  the actual value (a list/tuple as an unordered set); nothing in this
  module still uses `bool(...) != bool(...)` for a field's read-back.
- **`verify_webhook` fails closed**: a missing `X-Smartlead-Signature`
  header or a missing `SMARTLEAD_WEBHOOK_SECRET` is a verification FAILURE,
  never a silent bypass, and the Lambda must hand it the exact raw bytes
  (`json.dumps(json.loads(body))` changes the bytes and the HMAC fails).
- **The five fleet-only methods** (`save_oauth_account`, `save_smtp_account`,
  `set_warmup`, `warmup_stats`, `set_account_bcc`) are on the concrete class
  and deliberately NOT on the shared `SendingProvider` Protocol — Instantly
  has no equivalent. `set_account_bcc` is the one endpoint the design did
  not name: it goes through `POST /email-accounts/save` with the account
  id, is read-back-proven, and WP13 is the first package to exercise it for
  real.

## The ledger and the run report

The six stations plus dispatch account for every row through `ledger.py`:
`clean` (input `csv`) `-> match -> enrich -> screen -> write -> queue`, one
`Stage` each, `arrived = passed + stopped` enforced per stage. A stop code
always comes from `reasons.py` — `clean:*` from `normalize.Dropped`,
`write:*` and `queue:*` decided in `pipeline.ledger_row` from the writer's
and queue's own outcomes. **`write` does not chain off `screen`** — a
suppressed person is still written and enriched, so `write` takes its input
from `enrich`, same as `screen` does.

**`screen` flags, it never stops (fixed 2026-09-15).** `qualify.qualify_coded`
and `screen.Verdict.codes` decide whether a person is eligible, but every one
of those `gate:*`/`screen:*` codes now lands on the `screen` stage as a
`flag`, never a `stop` — `screen.pass_on(row)` runs unconditionally. A
suppression was never actually a stop at `screen` to begin with: the row
keeps going, it is still written and enriched, exactly as designed — so
stopping it at `screen` AND passing it at `write` counted the same row
twice, once in each stage's tally. The suppressed row's **one terminal
stop is `queue`**, under the identical code (`verdict.codes[0]`, same detail
text) — `queue.add_outcome` returns `'suppressed'` for exactly these rows.
`queue` chains off `screen` and only exists at all when `queue_enabled`: a
`--no-queue` run never creates the stage, so a suppressed row on that run
simply passes `screen` (a flag, not a stop) and `write`, and records **no
terminal stop anywhere** — there is nothing to queue into and nothing was
queued. `queue.stats.queued` keeps its old dry-run meaning (intent,
including a brand-new person with no record id yet); the ledger is what's
authoritative for a row with `no_person_record`.

**The account-state screen adds seven codes**, appended after the per-person
ones so no existing code moved: `screen:account_blocked`,
`screen:account_engaged`, `screen:account_cooling`, `screen:account_exhausted`
(one per non-fillable `account_state.AccountView` state, via
`reasons.ACCOUNT_STATE_TO_CODE`), plus `screen:slice_active` (the person's
slice is already active at this account) and `screen:account_cap` (4 active
people at the account already) — both checked on a fillable account
(`AccountView.fillable`: Available, or In sequence with room), not just an
Available one. `reasons.SCREEN_ACCOUNT_PRECEDENCE` fixes the order a row can
hit them — first match wins, so a row lands in exactly one bucket. Every one
of these seven, plus the nine person-level codes, lives in
`reasons.SCREEN_SUPPRESSION` — flagged on `screen`, and (for exactly the
codes on an ineligible row) the code `queue` stops that row with.
`screen:account_in_sequence` is the seventh code and stays in the
vocabulary, but `Screener.screen()` itself can no longer produce it as of
2026-09-15 — see "Things that will bite you again" below. **`queue` adds `queue:bench_no_verified_email`**: written
and enriched, but held out of the Campaign queue for the sweep pool because
there is no verified (or catch-all) email, or the slice/cap rule blocked
them — `write.py` sets `bench = true` on these rows, `queue.py` never sends
them. Every `run` writes
`tools/ingest/runs/<date>-<label>.json` (`--label`, default the csv
basename; `--no-report` skips it) and the CLI prints the ledger and exits 1
the moment any stage doesn't balance. A new way to drop a row needs a code
in `reasons.py` before it needs a line of station code.

## dispatch — the queue goes out, a Hive agent decides

**Zero agent code in this repo** — gtm-hub is deployed plumbing a Hive agent
calls as tools. The agent routes *segments* (never individual leads), reads
campaign context from Notion itself at run time (Notion is the decision layer;
nothing about ICPs is compiled in), and returns Instantly campaign ids — the
one stable contract. Even split across several ids = A/B; enrollment history
blocks re-entering a use case (last token of the campaign name). Overflow is
deliberate: everything routed is pushed, Instantly's own limits pace the
sending. v1 is email-only. Full wiring spec: `docs/hive-dispatch-agent.md`.

```bash
python3 -m tools.ingest.dispatch prepare                     # segment payload, read-only
python3 -m tools.ingest.dispatch execute routing.json        # dry run
python3 -m tools.ingest.dispatch execute routing.json --apply
python3 -m tools.ingest.preflight CAMPAIGN_ID [--routing routing.json]   # the same checks, on demand, read-only
python3 -m tools.ingest.instantly_setup                 # dry run: campaign config + shared pool
python3 -m tools.ingest.instantly_setup --apply
python3 -m tools.ingest.instantly_leads_cleanup         # dry run: select + count
python3 -m tools.ingest.instantly_leads_cleanup --apply # writes the CSV exports
python3 -m tools.ingest.instantly_leads_cleanup --delete  # NEVER run without checking the export counts first
# deployed: POST /api/dispatch-prepare · POST /api/dispatch-execute · GET /api/status?job=
```

**`routing.json` bounds the batch, not just the routes** (2026-09-15). The
table is `{segment key: {campaigns, require}}` plus ONE reserved top-level
key, `"people": [attio person record id, …]` — the batch allowlist the
planner writes (`tools.planner.route.with_people`, built from the same list
that becomes `plan.json`'s `picks`, so the two can never disagree). Routing
is by segment but dispatch's population is the whole Campaign queue, so
without it a 25-account batch routed every queued person who happened to
share a segment key with a pick — 791 people on the day it was found,
against decisions.md's "batches of 25 accounts, no more". With it:

- only allowlisted people are routed; everyone else in the queue still
  ARRIVES at the `dispatch` stage and stops `dispatch:not_in_batch`, so the
  ledger balances and `report.not_in_batch` says how many were left for
  later batches;
- an allowlisted pick that is NOT in the queue is named in
  `report.picks_not_in_queue` — dispatch enqueues nobody, ever, so that is a
  report, not a fix (the planner's own `fill:not_in_queue` flag is the
  upstream half of the same fact);
- **no `people` key means unbounded**, the pre-2026-09-15 behaviour, for
  hand-written routing tables. `"people": []` is a different answer — the
  planner picked nobody — and routes nobody.

**Pre-flight runs inside every execute**, dry run and apply alike. Campaign
checks (exists, Active/Paused, step delays, BCC, named senders, copy) and lead
checks (verified email, single first name, up to `account_state.ACCOUNT_CAP`
(4) people per company per run with distinct slices, not already in any
Instantly campaign, ICP, `{{outreach_hook}}` present when the copy uses it).
Refusal is per target: a failing campaign receives nobody, a failing lead is
held and listed under `report.preflight`, a lead Instantly already holds is
dequeued.

**`preflight:one_per_company` was replaced by the account rule (2026-09-15).**
The old rule allowed exactly one person per company per run — a leftover from
before the account-state design existed. `judge_batch` now allows up to
`account_state.ACCOUNT_CAP` people per company per run (minus that account's
currently active people, from `Gates.account_views` when the caller supplied
one; counted purely within the run otherwise), and holds a second lead at the
same company whose `slice` collides with one already kept
(`account_state.slices_collide` — a blank slice never collides with anything,
including another blank one). `preflight:account_cap` is the room-exceeded
code; `preflight:slice_collision` is the same-slice code. This is deliberately
a DIFFERENT check from `judge_lead`'s own `gate:account_cap`/`gate:slice_active`
(WP6b), which compare a single lead against CURRENTLY ACTIVE people from
account state — `judge_batch`'s version compares batch-mates against each
other (and, when supplied, against that same active headcount) within one
run. Regression lock: `test_preflight.test_judge_batch_account_cap_and_
slice_collision`.

**The exit code is about the RUN, not about the checks** (`dispatch.verdict`,
2026-09-15). The checks themselves are unchanged and still strict; what
changed is what a non-zero exit means, because `loop.py` turns any non-zero
child into `loop:dispatch_failed` and stops the day:

| Situation | Exit | stderr |
|---|---|---|
| unbalanced ledger | 1 | the rendered ledger + `UNBALANCED: …` |
| every routed campaign failed pre-flight | 1 | `PRE-FLIGHT FAILED: N campaign problem(s), M lead failure(s)` + one line per campaign |
| lead failures and nobody routed (dry pushes count) | 1 | the same `PRE-FLIGHT FAILED` line |
| some campaigns failed, the rest took the leads | **0** | `PRE-FLIGHT: N campaign problem(s) routed around: <names>` + one line per campaign |
| leads held but others routed | **0** | `PRE-FLIGHT: M lead(s) held, R routed` |

A campaign that fails is already routed around inside `execute` (its leads
stop with `route:campaign_failed_preflight`), so hard-stopping the batch loop
over it threw away a whole day of sends nobody was waiting on.

The persisted run report carries the **whole** pre-flight verdict at
`report.preflight` (campaigns with their `failures`, leads, `lead_cap`,
`capacity`), so "which campaign broke and why" is answerable from
`tools/ingest/runs/<date>-<label>.json` without re-running a three-minute
sweep. Before 2026-09-15 only `lead_cap`/`capacity` survived to disk and the
campaign failures died with the terminal scrollback.

Both new scripts obey the ledger law from `context/process/e2e-tests.md`:
arrived = moved on + stopped, a closed reason vocabulary per stage, and a
persisted report under `tools/ingest/runs/`.

The fixture tests for both scripts currently live behind `--selftest` in
each script rather than in `test_ingest.py`, and must be folded into the
main suite in a later work package.

## AI classification — deterministic first, model for the tail

Every classifier here runs a lookup table first and reaches a model only for
what the table couldn't answer. On the real Ample Leads file that meant
**1,992 of 1,995** titles resolved with no network call at all, and 3 rows
going to a model. Paying per row for an answer a regex already knows is the
thing to avoid.

```bash
OPENROUTER_API_KEY=sk-or-...              # optional — no key just leaves blanks
OPENROUTER_MODEL=qwen/qwen3.7-flash       # swap freely; it's a config value
python3 -m tools.ingest.run run leads.csv --no-llm   # skip the tail entirely
python3 -m tools.ingest.bench_models 60              # score a candidate before switching
```

**The model tail is optional by construction.** No key, no network, or a
malformed response and the rows stay blank and flagged. A classifier that can
fail the whole ingest is worse than one that occasionally leaves a blank.

**Niche classification deliberately does NOT use the cheap tier.** Benchmarked
against 8,386 companies already classified by Claude Sonnet 5:

| Model | Agreement |
|---|---|
| qwen3.7-flash | 79% |
| qwen3-30b-a3b | 64% |
| gemma-3-12b | 33% |

They fail the same way — one value where two apply (`kw.com`: Franchise + Real
Estate Brokerage → Franchise). Multi-value detection is the entire reason
`niche` became a multi-select; a cheap model silently reverts it. And there's
nothing to save: the backfill is done, and steady state is a handful of new
companies per file. Seniority is different — one value from a five-item list —
so that's what runs on the cheap tier.

## Size-aware reads

Reads scale with the work, not with the CRM:

- **Dispatch** reads the queue entries, then the queued people and their
  companies by id in `$or` batches of 100 (`attio.by_ids`; `record_id $in`
  is rejected at 200 values, `$or` is not). Enrollment history is read
  for the *routed* people only, filtered server-side on the person reference
  (`attio.referencing`). `execute` on a ~2,800-person queue is about a minute
  instead of ten. Nothing walks the whole people or companies object.
- **Ingest** indexes the CRM (`Resolver.preload`) only from
  `PRELOAD_THRESHOLD` rows (200, in `resolve.py`); under that, every row
  resolves on the live query paths, same results. `--no-preload` still
  forces the live path at any size. The fuzzy name tier queries one
  `$contains` per distinct name (misses cached), never the whole object.

Re-runs stay safe either way: a killed run before the push step leaves no
partial state, and enrollment history blocks re-entry.

## Things that will bite you again

- **OPEN ISSUE (WP11, flagged for Luka) — `provider._REGISTRY` has no
  `"smartlead"` entry, so `SENDING_PROVIDER=smartlead` still raises
  `ProviderError`.** One line in `provider.py`, which belongs to WP15's
  cutover, not to this unit's file list.
- **OPEN ISSUE (WP11, flagged for Luka) — `preflight:in_campaign` cannot be
  added to `reasons.py` yet.** `test_preflight.test_gate_fixture_all_codes_
  reachable` requires every preflight code to be reachable, and
  `preflight.judge_lead` still emits the bare code `in_instantly` — the
  rename needs `preflight.py` and `test_preflight.py` edited in the same
  package (WP14/WP15).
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
  apart. **Still open, outside this package's files —** `deploy/deploy.sh`'s
  `aws lambda update-function-configuration --environment "$ENVVARS"`
  REPLACES the Lambda's whole environment on every deploy, and `$ENVVARS`
  never lists `SENDING_PROVIDER` — so a value set by hand on the Lambda
  survives only until the next deploy, which silently wipes it back to
  unset. `deploy.sh` needs `SENDING_PROVIDER=${SENDING_PROVIDER:-}` added to
  `$ENVVARS` (or a read from `.env`, same as `ATTIO_API_KEY`) before WP15
  cutover — flagged here and in `lambda_handler.py`'s own comment rather
  than fixed, since `deploy.sh` was outside this work package's file list.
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

- **WP10 (2026-09-16): the dispatch report now carries `report['provider']`
  and writes `report['already_in_campaign']` beside
  `report['already_in_instantly']` (same value, both keys, for one wave),
  and `report.preflight.campaigns[*].status` is a WORD from this date on
  (`draft`, `active`, `paused`, `completed`, `stopped`, `unhealthy`,
  `unknown`), never the old Instantly ints (0/1/2/3/4/-99/-1/-2).** Anything
  that reads an old run report from before 2026-09-16 alongside a new one —
  a funnel screen, a diff script, a human comparing two files — must accept
  both a status int and a status word, and both spellings of the
  already-in-a-campaign key.

- **The copy's variable names are NOT Attio's slugs.** Instantly renders
  four lead fields under names of its own — `{{firstName}}`, `{{lastName}}`,
  `{{companyName}}`, `{{email}}` map to the top-level `first_name`,
  `last_name`, `company_name`, `email` of the pushed lead — and everything
  else is a custom variable matched on the exact spelling in the copy.
  `segment.flatten` speaks a different language entirely: Attio slugs
  (`name`, `company_name`, `primary_location`, company fields prefixed
  `company_`). The push guard used to check the Campaigns tab's Required
  names against `flatten`'s output and on 2026-09-15 held all 21 routable
  leads on `firstName, companyName` — two fields every push had been
  sending all along (`runs/2026-09-15-allowlist-dry.json`). The silent half
  was worse: copy writing `{{location}}` rendered a hole while the guard
  was perfectly satisfied, because no variable of that name was ever sent.
  **The rule now: build the payload first (`dispatch.lead_payload`), judge
  it second (`dispatch.resolve_required`).** One resolver, shared —
  `preflight.judge_lead`'s hook check calls it too, so a lead is never held
  at pre-flight for a fact the push guard thinks it has. `{{location}}` is
  an ALIAS added by `segment.flatten` (the person's `primary_location`
  city, else the company's, else absent); every Attio slug is still emitted
  beside it. Add aliases, never rename — a rename breaks every campaign
  already referencing the old name.
- **Three names in the live copy are not lead variables at all** (dry read
  of all 49 campaigns, 2026-09-15). `{{accountSignature}}` (37 campaigns)
  is Instantly's *sending account* signature and `{{RANDOM | a | b | c}}`
  (10 legacy campaigns) is Instantly spintax — both are rendered by
  Instantly, never sent by us, and neither belongs in a Required list.
  `{{personalization}}` (3 campaigns: `sales/Leasing/{L2,L3,L4}/.../
  owner-report`) IS a lead variable and Attio has no attribute that can
  fill it — the copy reads "a PM company in {{personalization}}", i.e. a
  location. Until someone either repoints that copy at `{{location}}` or
  writes a `personalization` fact into Attio, those campaigns' leads are
  correctly held `push:missing_variable`. Do not invent a value for it.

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
- **OPEN ISSUE — `python3 -m tools.ingest.test_ingest` still exits 1**:
  `test_ledger.test_ledger_law` (test_ledger.py:127) does `flagged.stop('q',
  'screen:do_not_contact')` on a `Stage('screen', REASONS['screen'], ...)`,
  but `REASONS['screen']` is `frozenset()` (see the fix directly above), so
  it raises `LedgerError`. Putting `SCREEN_SUPPRESSION` back into
  `REASONS['screen']` to satisfy that call was tried and reverted: `queue`'s
  `REASONS` set already carries every one of those same codes (needed for
  real — `pipeline.ledger_row` does `queue.stop(row, verdict.codes[0],
  ...)`), and `test_ledger.test_vocabulary_shape` separately asserts every
  `REASONS` code is globally unique across stages, so a code cannot live in
  both `screen` and `queue`'s closed stop lists at once. `test_ingest.py`'s
  `main()` now runs every test through a `_run()` wrapper that catches and
  records an exception instead of letting it escape (2026-09-15 review fix)
  — the point earlier reviews raised was that ONE crash silently skipped
  `ACCOUNT_STATE_TESTS`, `PREFLIGHT_TESTS` and the events selftest entirely;
  now they all run and report regardless, and this is the one remaining red
  line. The actual fix is a one-line change to test_ledger.py:127 (a scratch
  code local to that test, not a real `REASONS['screen']` member) — outside
  every allowed-files list this and the original WP6b unit were given, so
  it is flagged here for Luka rather than guessed at.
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
- **Account state is computed from recency, never from `outcome`.** 10,118
  enrollment rows sit at `Active` because campaigns were paused; an account
  is In sequence only while its last send is inside the 7-day reply window.
- **`bench = False` is never written.** Ingest only ever sets the flag;
  taking a person off the bench belongs to the planner. A merge-mode write
  that cleared it would silently un-bench people the run never looked at.
- **`screen()` needs `row` for the slice rule.** `run.py`'s CLI loop calls it
  without one, so on that path the account-state suppressions fire but
  `screen:slice_active` and the bench marker do not. `pipeline.run_pipeline`
  (the Lambda and the tests) passes the row and gets the full screen.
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
- **Attio's `domains` attribute rejects the IANA reserved TLDs** — `.example`,
  `.test`, `.invalid` all 400 with `"Invalid domain value"` on any query or
  write, even though they're the standard placeholder domains (RFC 2606).
  `example.com`/`.net`/`.org` (real TLD, reserved second-level name) pass
  fine. A fixture meaning to guarantee "never matches a live record" wants
  `something.example.com`, never a bare `.example` domain — the bare form
  doesn't fail closed with an empty result, it aborts the whole run.
- **Instantly's step `delay` means "days to wait AFTER this step", not
  "before it"** (the MCP schema says "before" — it's wrong). Setting
  [0, 3, 5] on a 3-step sequence sends steps 1+2 twenty minutes apart and the
  breakup on day 3. Correct for invite → 3d → context → 5d → breakup is
  [3, 5, 0]. This burned both podcast batches on 2026-09-07.
- **Instantly's BCC field is `bcc_list` (array), not `bcc`.** The campaign
  object also carries a legacy `bcc` key that is always null; PATCHing it
  either 500s or silently no-ops. Without `bcc_list: ["crm@naironai.com"]` a
  campaign's sends never reach Attio's email sync — enrollment counters still
  move (webhooks), so the gap is invisible until someone opens the Emails tab.
- **Both of the above are enforced by `preflight.py`**: a campaign failing
  either receives nobody, and its segments stay queued until it is fixed.
- **A campaign cloned by `campaign_reconcile.py` is born in Draft (status 0)
  and Draft campaigns never send** — Instantly accepts the leads and holds
  them. **Push, then activate; a Draft is flagged, never failed; activation
  is a go-step action never done by dispatch (2026-09-15).** Pre-flight used
  to refuse a Draft outright (`status is Draft (0); must be Active (1) or
  Paused (2)`) and that was called correct and not to be relaxed — but it
  made every Draft clone permanently unsendable: Instantly itself refuses to
  activate a campaign with no leads assigned ("The campaign must have leads
  and email accounts assigned"), so failing the Draft before it ever
  received a lead meant dispatch would route around it forever, waiting on
  an activation that itself waits on the push this check was blocking. The
  only possible order is push leads into the Draft, then activate it.
  `judge_campaign` now treats status 0 as a flag,
  `preflight:draft_needs_activation`, never a failure — every other
  non-sendable status (Completed included) still fails exactly as before.
  `Dispatcher.execute`'s report carries `needs_activation`: every Draft
  campaign that received (or, dry run, would receive) at least one lead
  this run, as `{campaign_id, name, pushed}` — the exact punch list for
  which campaigns to activate next. Activation itself is still never done
  here (`Instantly.update_campaign` refuses a `status` key outright) — one
  activate per campaign in Instantly is a human/agent go-step action. **Any
  campaign PATCH, a rename included, pauses an active campaign** — the
  client does the re-activation itself and counts it now (see below), so
  this is no longer a manual step; re-check with
  `python3 -m tools.ingest.preflight CAMPAIGN_ID` after any edit anyway,
  since re-activation only repairs the pause, not whatever the edit itself
  changed.

- **The client now repairs Instantly's own pause-on-any-PATCH behaviour
  itself (2026-09-16, `context/research/outreach-platforms-2026-09-16.md`'s
  first step)** — no more manual re-activation. `Instantly.update_campaign`
  and the new `Instantly.rename_campaign` (the one sanctioned name write;
  `campaign_reconcile.py` no longer calls `_request` directly for a rename)
  both go through a shared `_patch_and_recover`: read the campaign's status
  BEFORE the PATCH, PATCH, read it back, and if it was Active (1) before
  and is not Active after, `POST /campaigns/{id}/activate` and read back
  once more. A campaign that was NOT Active before the PATCH is never
  activated — this is recovery from a side effect, never a way to turn on
  a Draft or Paused campaign. A successful recovery adds `reactivated:
  True` to the returned dict, logs a warning through `Instantly.logger`
  (falls back to `print` on stderr), and increments `self.reactivations`
  so a run report can carry the number across the client's lifetime — the
  counter the research doc asked for, to answer "is this actually costing
  us anything" with data instead of a feeling. Dry-run clients never PATCH,
  so they never reach this path at all. Regression lock:
  `test_instantly_client` in `test_ingest.py` (Active/Draft/Paused PATCHed,
  plus `rename_campaign`).
- **The campaign update route is `PATCH /api/v2/campaigns/{id}`.** POST and
  PUT both 404. Changing a step delay means sending the WHOLE `sequences`
  object back, so deep-copy it and mutate only the delay int — anything you
  drop from a variant is copy you have silently deleted.
- **There is NO bulk lead-delete route.** `/leads/bulk-delete`,
  `/leads/bulk/delete`, `/leads/delete` and `/leads/list/delete` all 404.
  Deletion is `DELETE /api/v2/leads/{id}`, one request per lead, and it must
  be sent with NO Content-Type header — with `application/json` and an empty
  body the API returns `FST_ERR_CTP_EMPTY_JSON_BODY`.
- **`instantly_leads_cleanup.py --delete` reads its filenames from
  `context/research/data/instantly-exports/_manifest.json`, written by
  `--apply`, never from a freshly recomputed `slugify(name)`.** Export
  disambiguates a colliding slug (`solar-list.csv` /
  `solar-list-bbbbbbbb.csv`); recomputing it later at delete time has no way
  to reproduce that disambiguation and will read the wrong campaign's file
  the moment two names collide. **Consequence:** CSVs exported before this
  manifest existed have no manifest entry — `--delete` refuses them with
  `delete:not_exported` until a fresh `--apply` (over the same targets)
  backfills it. A campaign refused for any reason (PM keep-list, not
  exported, or a live/analytics count mismatch) still gets a row in the
  `delete_campaigns` ledger stage and a `"delete": {"status": "refused",
  "reason": ...}` entry in the run report — never a silent skip that leaves
  a "balanced: true" report while leads are still sitting on the cap.
- **`instantly_setup.py`'s run report filename is `<today>-<label>.json`**
  (`--label`, default `instantly-setup`), not a fixed date string — a
  hardcoded date meant every future run overwrote the same file regardless
  of when it actually ran, which is how one real `--apply`'s report got
  silently replaced by a no-op run ten minutes later on 2026-09-14. Give a
  same-day re-run its own `--label` rather than relying on the overwrite
  warning alone.
- **`instantly_setup.py`'s post-PATCH readback verifies the WHOLE patch**,
  not just `sequences` — Instantly can 2xx a PATCH and silently never apply
  a field (the campaign object's legacy `bcc` key is the standing example).
  A field that didn't move stops the campaign with `setup:patch_not_applied`
  and lists the offending field(s) in the report's `unverified_fields`.
- **Instantly account `status`: no account in this workspace has status 1.**
  Healthy SMTP boxes read status 3; 2 is paused; every negative value is an
  error. On 2026-09-14, 166 of 225 mailboxes sat at -1 with a permanent OAuth
  failure ("the user account has been deleted from the directory",
  `autofix_failed` true), leaving 57 usable SMTP boxes at `daily_limit` 20.
  Never compute a sending pool by assuming `status == 1`.
- **The live Instantly campaign names do not match the Campaigns tab names**:
  the tab says `sales/Ops/L3/Head/...` where Instantly says
  `Ops/l3/ops-leader/11-250/owner-reporting`. Match campaigns by id, and use
  the prefixes `Ops/`, `Leasing/`, `Maintenance/`, `PM/` (with the slash —
  "PM list all in one" is a Close-era list, not a PM lane campaign) only as a
  cross-check.
- **The eight sales campaigns are ONE step, not three.**
  `preflight.delays_ok` requires the last delay to be 0, so a single-step
  campaign's correct delay is `[0]`; `[3, 5, 0]` applies only to a three-step
  sequence.

- **Personal-name components need PATCH, and `full_name` is required.**
  `name: [{"first_name", "last_name", "full_name"}]` applies via PATCH; the
  same body via PUT (our `merge()`) is accepted and silently ignored; omitting
  `full_name` is a 400. A bare full-name string on create lands in
  `first_name` too, which is how "Mitch Walters," opened real emails
  (2026-09-07). `write.py` sends the components on create, and on update
  routes them through `append_multiselect()` (the PATCH) rather than
  `merge()`, so `--overwrite` actually corrects a bad first name.
- **Never use `PUT /records?matching_attribute=` to write.** It clears every
  field you omit. Cost us data twice. `attio.py` exposes three named methods so
  the difference can't be forgotten: `merge()` (PUT by id — safe default),
  `append_multiselect()` (PATCH — appends, and cannot un-append), `create()`.
- **Don't trust `csv.Sniffer`.** It returned `doublequote=False` on a real
  Ample Leads export, shredding quoted description fields: 2,000 rows parsed as
  2,374, columns slid sideways, 108 emails arrived as English words. We sniff
  the delimiter only.
- **LinkedIn URLs must keep `www.`** — all 277 sampled Attio records store
  `https://www.linkedin.com/...`. Canonicalising to a bare host makes every
  LinkedIn lookup miss, silently degrading the cascade to email-only.
- **Cache misses, not just hits.** `dict.get(k) is None` re-queries every
  unmatched key forever.
- **Screening must not block on enrollment row status.** 10,118 rows sit at
  `Active` because campaigns were paused, not completed. Block on a *running
  campaign*; with no campaign-state feed, fall back to recency (`--stale-days`).
- **Attio schema writes are create-only by design — there is no un-create.**
  An option title created with the wrong case or spelling can only be
  archived by a human in the Attio UI, and archiving is not deleting: the
  slug stays taken. Get the titles right the first time; `apply` reads before
  it writes and `schema:archived_conflict` stops rather than creating a
  near-duplicate.

## docs/

| File | What it is |
|---|---|
| `ingest-flow.md` | **Source of truth for the pipeline.** Six stations, every decision rule, field-conflict policy, suppression logic, open items, decisions log |
| `hive-dispatch-agent.md` | Living contract with the Hive dispatch agent: the two JSON contracts, safety rules, and the agent runbook (§5) |
| `hive-gtm-hub-spec.md` | Handoff spec for the hive repo — `gtm_hub` toolkit registry entries, decision record, acceptance criteria. Hive-side work is out of scope in gtm-hub sessions |
| `heyreach-notes.md` | Verified HeyReach ↔ Attio findings — webhook events, payload shape, API limits |
