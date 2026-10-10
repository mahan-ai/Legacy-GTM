# tools/ingest — lead ingest pipeline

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

Turns a scraper CSV into reviewed, deduplicated, enriched Attio records. Six
stations, specified in `docs/ingest-flow.md`, plus a `stamp` station when a
finder run passes its accounts file (see "The people bank" below). Also home to the dispatch queue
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
# The people bank (C2): bank the finder's persona CSV, stamp every searched account
python3 -m tools.ingest.run run PEOPLE.csv --source finder --accounts-file ACCOUNTS.csv           # DRY RUN
python3 -m tools.ingest.run run PEOPLE.csv --source finder --accounts-file ACCOUNTS.csv --apply   # writes
# Identity-only (C10): the finder's company name / linkedin corrections, no stamp
python3 -m tools.ingest.run identity IDENTITY.csv --label L       # DRY RUN; --apply writes
# After the planner picks: emails for picks only (C4, lives in tools/finder/contact.py)
python3 -m tools.finder.contact --picks PATH --label L            # dry: no Attio writes, vendors still paid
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
| `provider.py` | — | The `SendingProvider` interface: the normalised `Campaign`/`Account`/`Event`/`Step` dataclasses, `SEND_EVENTS`, and the `provider.get(dry_run=…)` factory selecting the email provider on `SENDING_PROVIDER`. `PROVIDERS` is `instantly`, `smartlead`, `unipile`; `get(name='unipile')` builds the LinkedIn one. No network, no vendor knowledge — this is our own vocabulary |
| `instantly.py` | — | The Instantly client, `InstantlyProvider` (`Instantly` kept as a deprecated alias); `dispatch.py` re-exports it so every existing import keeps working |
| `sources.py` | 1 | Per-source column maps — `ample_leads`, `generic`, `finder`. Adding a source = one `Mapping` entry. `finder` maps the C1 persona CSV (`persona`, `found_via`) and sets `name_identity`, so its rows may be identified by name + company domain |
| `normalize.py` | 1 | The clean checks; DENY drops the row, MODIFY repairs it. For a `name_identity` source, a row with neither email nor LinkedIn is kept when it has a name and a company domain, and same-name rows at one domain are deduped in the batch |
| `resolve.py` | 2 | Match cascade — **one resolver, two callers** (CSV + n8n webhooks). Adds the name + company tier, only for finder rows without an email |
| `screen.py` | 4 | Eligibility. Suppressed people are still written and enriched |
| `account_state.py` | 4 | Shared account state machine — Available/In sequence/Engaged/Cooling/Exhausted/Blocked, imported by `screen.py` and by `tools/planner`; pure, no network |
| `write.py` | 5 | Company first, merge-safe, fills blanks only unless `--overwrite`. Bank rows: persona set on first banking, `found_via` merged, `bench = true`, emails never touched |
| `queue.py` | 6 | Campaign queue list. A bank row is queued only when its record already holds a Verified or Catch-all email. `Queue.enqueue(record_id)` is the public way other tools add a person |
| `bank.py` | 7 | The `stamp` station: reads the finder's accounts file and writes `companies.people_found_at = today` and `people_found` (the count) for every searched account, zero-people accounts included |
| `llm.py` | 3 | The model tail, via OpenRouter. Optional by construction |
| `dispatch.py` | — | Drains the queue: `prepare` (segments out) / `execute` (routing in) |
| `preflight.py` | — | Campaign + lead pre-flight, run inside `execute`; pure judges over fetched facts |
| `review.py` | — | R4/R7: renders each personalized pick's email (subject + step-1 body, variables filled) into the person's `review_email`, writes its variables to `send_vars` and `hook_status = draft` when the text changed, for Luka's "To approve" view; also holds dispatch's approval gate (`push_hold`). `render ROUTING.json [--apply] [--label L]`, dry by default; its own ledger stage `review` (`reasons.REVIEW_REASONS`). See "Research facts and approval" below |
| `instantly_setup.py` | — | Configures the ten PM-lane campaigns and assigns the one shared mailbox pool. Never touches status |
| `instantly_leads_cleanup.py` | — | Exports non-PM Completed/Paused campaigns to `context/research/data/instantly-exports/`, then optionally deletes those leads to free workspace slots. Instantly-only by design (the workspace lead cap it worked around does not exist on Smartlead's plan) |
| `attio.py` | — | The only module that talks to Attio |
| `bench_models.py` | — | Scores a candidate model against ground truth before you trust it |
| `schema.py` | — | Attio attribute + option management. Create-only: never deletes, renames or archives. `check` reads, `apply --apply` creates, `backfill-slice` stamps the slice |
| `smartlead.py` | — | `SmartleadProvider`, the whole `SendingProvider` surface against `https://server.smartlead.ai/api/v1`, plus the `--smoke` CLI that round-trips the open API questions. Auth is a QUERY PARAMETER |
| `smartlead_categories.json` | — | Smartlead lead-category name → our event name. Configuration, not code |
| `unipile_provider.py` | — | `UnipileProvider`, the `SendingProvider` surface against the LinkedIn engine (Unipile + Convex, `tools/linkedin/`, provider `unipile`), reached only through `tools/linkedin/engine_client.py`. The only LinkedIn provider; see "LinkedIn: the engine" below |
| `render_linkedin.py` | — | Pure LinkedIn copy rendering (PRD §7.3): the rendering rules, the post-render no-brace gate, the note-length check and deterministic variant assignment. The engine sends what it renders verbatim |
| `campaign_reconcile.py` | — | Make the email provider match the Campaigns tab, and fail loudly while it doesn't. `--provider instantly\|smartlead`; LinkedIn rows are never reconciled here (an Email run excludes them by channel and lists them under `excluded_rows`). `--routing-only` for the e2e check, `--variant-policy all\|first-only\|refuse` (Smartlead only), `--content-copy doc\|placeholder` (default `doc`), `--rename-b-header` (renames the header-resolved Instantly id column's header), `--apply`, `--selftest`. Columns by header text; Archived rows stop `table:archived` and are never written, checked or reported as orphans |
| `sort_tab.py` | — | Put the Campaigns tab in reading order (Luka, 2026-10-04): Live, Planning, Archived; then level L4→L1; then approach sales, podcast, mentorship, content; then channel and name. Moves whole rows (`gsheets batch` with `moveDimension`), then clears the horizontal lines inside the data and draws one solid line under the last row of each level, so separators always match the order; columns by header. Dry run by default, `--apply` to move, `--selftest`. Run it after anything adds rows; the sheet cannot keep a custom order by itself |
| `copy_doc.py` | — | Pure parser for the campaign-copy-review doc, the verbatim source of all 35 campaigns' copy and config on Smartlead, plus a second parser (`copy_doc.parse_linkedin*`, mirroring `parse_text`/`parse`) for the LinkedIn copy doc (`copy_doc.LINKEDIN_COPY_DOC`, `context/strategy/linkedin-copy-2026-10.md` since 2026-10-08, approved by Luka; the 2026-09-16 doc is history), a different shape entirely, whose `{{token}}` copy dispatch hands the LinkedIn engine. `--validate PATH` for the Smartlead shape; `--linkedin --validate [PATH]` for the LinkedIn one (no PATH = `LINKEDIN_COPY_DOC`) |
| `cutover.py` | — | The WP15 go checklist as a real, read-only tool. Live-evaluated items, channel-tagged (`'email'`, `'linkedin'` or `'both'`): the ten original email/both items plus two LinkedIn items (planner LinkedIn block, LinkedIn go), no `--apply` anywhere. `--channel email\|linkedin\|all` (default `all`) filters which rows run; `report['go_by_channel']` reports `{'email': ..., 'linkedin': ...}` separately. The routing row's go condition is the Live email rows (`judge_routing`); zero Live rows blocks the email go on Luka. `--strict` (exit 1 while go is false), `--min-mailboxes`, `--webhook-id`, `--label`, `--selftest` |
| `enrollment_repair.py` | — | Closes false `Active` state a failed push leaves behind. `--cohort PATH`, `--failed-run PATH`, `--since`, `--apply` (nothing in the codebase calls this for it; standing instruction is dry only), `--selftest` |
| `events.py` | — | Webhook event ingress; Instantly and Smartlead POST here. LinkedIn activity reaches Attio through the engine's own mirror, never here. `--report`, `--replay FILE`, `--label`, `--selftest` |
| `reply_agent.py` | — | Fast reply (2026-10-08): one Slack thread per lead + the OpenRouter reply agent + hybrid auto-send/draft through Smartlead `reply-email-thread`. Runs in its own Lambda (`deploy/reply_handler.py`). `--selftest` (fakes only). See "Fast reply (2026-10-08)" below |
| `cal.py` | — | Fast reply's Cal.com side (2026-10-08): per-lane calendars from `assets.json` `calendars`, the code-written availability block (`format=range` slots merged per day, 3 days, nothing inside 20 h), and bookings (`POST /v2/bookings`, accepted only on `data.status == "accepted"`). Public API, no key. `--selftest` |
| `lead_lists.py` | — | Attio `replied_leads` / `interested_leads` (2026-10-09): `sync_lead` (the contract the reply agent, chase and unsubscribe call), `schema [--apply]`, `backfill [--since] [--apply]`, `--selftest`. See "Attio lead lists" under Fast reply |
| `chase.py` | — | The chase (2026-10-09): pure scheduling (`plan`, `due_touch`), the reply reset, the touch prompt, the Cal.com bookings check; run by `reply_agent.Agent.chase`. `--selftest` (pure + the agent side) |
| `referrals.py` | — | Referral follow-up (2026-10-08): who a "left the company / talk to X" reply points to, title -> level, the rewrite prompt, the referral campaigns (`dev-referral/Ln`, `referral/Leasing/Ln`). CLI `campaigns`, `falsify`, `backfill` (dry unless `--apply`). Runs only for `REFERRAL_LANES` (default `sales`). `--selftest` |
| `inbox_check.py` | — | Our 2-minute reply check for Microsoft senders (2026-10-08): reads the Outlook sender mailboxes of live campaigns through InboxKit (`list_email_threads`, read only), hands each lead reply Smartlead has not seen yet to `events.handle` as an EMAIL_REPLY (`fast_reply_source: inbox_check`). Runs in the ingest Lambda (kind `inbox_check`). `--env dev\|prod [--apply]`, `--selftest`. See "Microsoft senders: the 2-minute inbox check" below |
| `dev_relay.py` | — | DEV TOOLING ONLY: polls the dev Smartlead campaigns' message history and POSTs each new REPLY to the dev ingress as an EMAIL_REPLY (Smartlead never delivers dev-campaign events to campaign-level webhooks). `--once`, `--lookback-minutes`, `--state`, `--selftest`. See "Fast reply" below |
| `dev_fixtures.py` | — | `DEV_FIXTURES=1` only: people/company/enrollment from `fixtures/dev_reply_leads.json` (base-address match, `+tag` ignored), every Attio write recorded, never sent. No key, no network |
| `jev.py` | — | Reply triage: `classify_reply(text)` asks Jev (TypeSafe AI, `POST https://api.typesafe.ai/v1/systemone`) one choice question, `reply_type`, over a reply's text. Returns `{type, confidence, probabilities, model}` or None on any failure, never raises, never logs the key or the text. Installed as `events.REPLY_CLASSIFIER` by the Lambda. `--selftest` (fake opener), `--classify TEXT` (one live call) |
| `deliverability.py` | — | The weekly READ-ONLY deliverability collector: DNS + blocklists per domain, Smartlead warm-up + InboxKit bounces per mailbox, Smartlead campaign analytics + settings. Writes `runs/<date>-<label>.json` (ledger + `snapshot`) and a `.md` of data tables. See "The weekly deliverability collector" below |
| `fleet.py` | — | Smartlead mailbox pool management. Subcommands `connect --csv PATH [--apply]`, `warm [--apply]`, `bcc [--apply]`, `limits [--apply]`, `report`, `oauth-status` (report/oauth-status always read-only) |
| `sweep_completed.py` | — | Deterministic completion sweep, provider-agnostic; replaces the `campaign_completed` event Smartlead never sends. LinkedIn rows close on a fixed 21-day horizon, never a campaign read, and this is the only reader of the legacy `heyreach_campaign_id` column (see "LinkedIn: the engine"). `--apply`, `--limit N`, `--provider`, `--report-dir`, `--label`, `--selftest` |
| `fix_blocked.py` | — | One-off: separates "bad email address" (`do_not_contact`) from "this person opted out" |
| `qualify.py` | — | The ICP gate CLI. `sweep [--apply]` re-checks the Campaign queue against `icp.json` |
| `segment.py` | 6 | Segment key and variable flattening: one definition, two callers (queue building and dispatch's lead payload) |
| `enrich.py` | 3 | Station 3 (company/person facts): niche, sub_niche, signal, slice; feeds `screen.py`'s account rule |
| `pipeline.py` | — | The six stations as one callable, returning a structured report. The CLI renders it, the Lambda serialises it |
| `ledger.py` | — | The ledger law itself: `arrived = passed + stopped`, closed reason per stop, no row vanishes or passes twice |
| `report.py` | — | Persists the ledger law to `tools/ingest/runs/<date>-<label>.json`. Printing is not persisting |
| `reasons.py` | — | The closed reason vocabulary for every station in this package |
| `run.py` | — | The `run` CLI entry point: `inspect` / `clean` / `match` / `run` (see command block above) |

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

**Everything is dry-run by default.** `Attio(dry_run=True)` is the constructor
default, so a caller who forgets gets a no-op rather than a surprise mutation.

## The Campaigns tab: Status and header-resolved columns

Luka replaced the TRUE/FALSE `live` column with `Status` on 2026-09-30
(decisions.md, "Campaigns tab"). The load-bearing facts for this package:

- **Columns are found by header text, never by position.**
  `campaign_reconcile.resolve_layout` matches the header row after
  lowercasing, trimming and treating spaces, underscores and hyphens as
  equal (`Smartlead id` = `smartlead_id`). A missing required header (for
  reconcile: `name`, `Status`, `required vars`, `channel`, and the run's id
  column) raises `TabHeaderError` before any row is read; a known header
  appearing twice raises too. Each id write-back re-reads the tab right
  before writing and targets the one non-Archived row with the exact `name`,
  in the id column that fresh header names, never the row number or letter
  read at the start of the run (a human may sort the tab in between); a
  name that is gone or on two rows writes nothing and stops
  `apply:row_moved_not_found` / `apply:row_ambiguous`, with the campaign id
  in the detail and in the report's `ids_not_written` to paste by hand. The tab
  moved twice on 2026-09-30 alone (`Status` at B, then `Approach` at C);
  the live layout is `campaign_reconcile.CURRENT_HEADER`, used only as the
  default for `id_index`/`id_column` callers with no header in hand.
- **Status values.** `normalise_status`: trimmed, case-insensitive; `live`
  is Live, anything starting `archiv` or `archiev` is Archived (the tab
  says "Archieved"), `planning` is Planning, and blank or anything else
  reads Planning with a `table:status_defaulted` flag carrying the raw
  value.
- **Live and Planning rows reconcile alike** (created, configured, checked
  as drafts), so flipping a row to Live needs no further setup. Only Live
  rows route leads.
- **Archived rows are never written.** `campaign_reconcile` stops them
  `table:archived` before copy/match/apply/check; their campaign ids are
  never adopted (`plan`'s `archived_ids`; a Live/Planning row carrying one
  stops `match:archived_id`), never fetched or checked, and never reported
  as orphans. `instantly_setup` stops them `setup:archived` at `discover`
  (no pool assignment, no schedule write), and `pm_campaigns()` skips them
  without falling back to the hardcoded dict. A lane-separator row holding
  only a Status value is a blank, not a row.
- **Reports carry `status`, not `live`:** each `plan` and `check` entry,
  `excluded_rows`, plus `status_counts`, `archived_rows`,
  `archived_campaigns` and `by_status` (the routing/configured verdicts per
  Status) at the report's top level.

## The sending provider

One switch: `SENDING_PROVIDER` in `.env`. The code's own default, if the
var is unset anywhere, is `instantly`, but **as of 2026-09-16 `.env` and
the Lambda environment both actually carry `SENDING_PROVIDER=smartlead`**,
so every real run resolves to Smartlead today; the "default instantly"
fact only matters for a machine or deploy that has not been given the
line. Everything that sends mail goes through the `SendingProvider`
interface in `provider.py` rather than through a vendor client directly,
so a second implementation (Smartlead) lands beside `InstantlyProvider`
without touching a judge. Read `context/process/10-smartlead-migration.md`
for the full design; the load-bearing facts for anyone editing this package:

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

### THE FLIP (WP15) — how the cutover is actually thrown

**Corrected 2026-09-16: the flip already happened.** `.env` now carries
`SENDING_PROVIDER=smartlead` by hand (the operator step described below),
and so does the Lambda's environment. The two forms below are kept as
reference for how a future rollback or a fresh machine does this; they
are not instructions for a still-pending step.

`.env` is gitignored and never committed, so the cutover is not a code change
and not a commit — it is an operator action, done two ways depending on what
you're running.

**Per-command, the safe form — the one every WP15 acceptance command uses:**

```
SENDING_PROVIDER=smartlead set -a && . ./.env && set +a && python3 -m tools.ingest.dispatch execute ...
```

Read that carefully before you copy it: the prefix has to **survive** the
`.env` sourcing. Before 2026-09-16, `.env` did not itself set
`SENDING_PROVIDER`, so the prefix had to sit on the command that actually
runs, after the source, not
before it. In practice that means:

```
set -a && . ./.env && set +a && SENDING_PROVIDER=smartlead python3 -m tools.ingest.dispatch execute ...
```

**Corrected 2026-09-16: `.env` now DOES set `SENDING_PROVIDER=smartlead`,**
so putting a prefix before `set -a && . ./.env` today would be silently
overwritten by the sourced value rather than merely redundant. The
warning above about "fragile, works by accident" described the pre-flip
state and no longer applies; the safe form (prefix after the source) is
now simply the correct form, not a defense against an empty `.env`.
Always put the prefix on the command that runs *after* the source.

**Permanent, for the operator only:** the line `SENDING_PROVIDER=smartlead`
is now in `.env` by hand, in the editor, on the machine, never through a
script, never through this codebase. No tool in this repo writes `.env`,
and `.env` is never committed; the line lives only on the operator's
machine (and wherever else `.env` is deployed by hand).

**The property this package proves.** After the flip — by either method —
`provider.get(dry_run=...)` returns `SmartleadProvider` for **every** caller
in the codebase, with **no further code change anywhere**. That is true
because `_REGISTRY` and `PROVIDERS` are the same mapping: `PROVIDERS` is not
a second list someone could forget to update, it is one dict and `get()`
reads it. There is exactly one place a new provider name gets taught to the
system.

**Rollback** is the same one-line change back to `instantly` (env var or
`.env` line). Instantly history stays fully readable after a rollback —
`instantly_campaign_id` is never renamed, backfilled, or touched by any
Smartlead-side write, so old enrollment rows resolve exactly as they did
before the flip.

### New enrollment fields (WP15)

Dispatch now writes `provider` (select) on **every** new enrollment, and the
campaign id into that provider's own slug — `smartlead_campaign_id` under
Smartlead, `instantly_campaign_id` under Instantly. A Smartlead push never
touches `instantly_campaign_id`; the two id columns never mix on one row.

Consequence worth stating plainly: `push:already_enrolled` **starts empty on
Smartlead** and refills naturally as enrollments accumulate under the new
provider. That is by design, not a gap — per design §3.4 it is a self-heal
for a half-finished run (catches a push that died after the enrollment row
but before the vendor insert), never a suppression rule, so an empty set on
day one costs nothing. The real re-touch memory — "has this person already
been through this use case" — is `use_case_token(campaign_name)`, which reads
the last slash-token of the campaign name, is id-free, and carries across the
migration completely untouched: a person blocked from
`podcast/L4/Owner/11-250/podcast` on Instantly is still blocked from the
identically-named Smartlead campaign with zero backfill.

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
- **A copy TEXT edit reaches a live campaign through `resequence`
  (2026-10-10, the opt-out line).** `campaign_reconcile --provider smartlead
  --copy-doc context/strategy/campaign-copy-2026-10.md` (the default
  `--copy-doc` is still the September doc: every row stops `copy:no_section`
  without the flag). An `unchanged` row whose live text differs from its doc
  section is POSTed back with every live step id and variant id
  (`smartlead.sequence_ids`), so leads mid-sequence keep their step; ACTIVE
  goes pause -> edit -> START, DRAFTED is edited with no status write. A
  step/delay/variant-count change stops `match:sequence_shape_changed` and a
  live read with no ids is refused: without ids Smartlead writes NEW rows.
  Proven on dev 4116735 (`runs/2026-10-10-optout-resequence-dev.json`: a lead
  sent step 1 before the edit got no re-send; ids identical), then applied to
  the 11 tab campaigns (`runs/2026-10-10-optout-prod-readback.json`). The 4
  referral campaigns carry `{{ref_body}}`/`{{ref_bump}}`: their line is
  added per lead by `referrals.with_opt_out`, never by a sequence edit.
- **`unsubscribe_lead` is IRREVERSIBLE** on Smartlead and is never called
  from any path except the one the design names for it and fast reply's
  systematic opt-out (2026-10-09, "Unsubscribe is systematic" below).
  `--smoke` never calls it; nothing in WP11 calls it.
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
  on step 1 and would double-count `emails_sent`.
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

## WP12 — the 35 campaigns in Smartlead

`campaign_reconcile.py`'s `--provider smartlead` path extends the same
name-keyed, idempotent reconciler that already does this job for Instantly;
`copy_doc.py` is the new module supplying its content. Read
`context/process/10-smartlead-migration.md` §3.2 for the full design; the
load-bearing facts for anyone editing either module:

- **The Smartlead id lives in the column headed `Smartlead id`** (L on the
  live tab since the 2026-09-30 `Status` and `Approach` inserts; it was K
  from 2026-09-16, and the design's §3.1 proposed M). Every reader finds it
  by header text; `campaign_reconcile.id_column()`/`id_index()` select it
  from the provider name exactly as `provider.resolved_name()`/
  `SENDING_PROVIDER` already selects the client.
- **The `Instantly id` column is frozen and is NEVER written by the
  smartlead path** — not a data cell, not the header. Its header rename to
  `instantly_id` is behind `--rename-b-header` (historical name; it targets
  whichever column the header resolves to), default off; every run prints
  the current header instead. History stays readable and a rollback stays
  a one-line env change.
- **The copy source on Smartlead is
  `context/strategy/campaign-copy-review-2026-09-15.md`, parsed by
  `copy_doc.py`.** There is no sibling campaign to clone from on an empty
  workspace. The join key is the `###` heading, which IS the tab `name` —
  nothing is guessed or matched fuzzily.
- **The three transformations, and the two things deliberately not done.**
  Variable renames come from `copy_doc.VAR_RENAMES`, mechanically, never per
  campaign. `{{accountSignature}}` is STRIPPED and never replaced — the real
  `signature` goes on each mailbox in WP13. `{{personalization}}` is carried
  across EXACTLY as written, is never renamed and never given a value; Attio
  has no attribute that can fill it and those leads are correctly held
  `push:missing_variable` today. **The delay inversion does NOT happen in
  `copy_doc.py`** — it happens exactly once, inside
  `SmartleadProvider.set_sequence`/`create_campaign`. Two inversion sites
  would be the `[0,3,5]` bug all over again.
- **The tab's `required vars` are renamed at CHECK time**
  (`campaign_reconcile.expected_vars`), because the tab says `firstName` and
  the migrated copy says `{{first_name}}`. Without this every one of the 35
  rows fails `check:vars_missing`. The tab's `required vars` column is
  never written by this tool.
- **Sequencing dependency on WP13, expected and not a bug:**
  `check:not_configured` will stop every row on `bcc_list` and `email_list`
  until WP13 sets `bcc = crm@naironai.com` on every mailbox and assigns the
  shared pool. A Smartlead campaign has no per-campaign BCC and no senders
  of its own, and the copy doc records a sender COUNT (57), not addresses —
  WP12 creates shells and copy, WP13 makes them sendable. **`wp12-verify`'s
  check stage is empty only after WP13's apply.**
  **Two verdicts, not one (fixed 2026-09-16):** `wp12-verify-adopt` printed
  `ROUTING TEST FAILED: 35 of 35` when all 35 tab rows were in fact one
  correctly named campaign apiece with matching copy — the only gap was
  senders, a `check:not_configured` stop, which answers a different
  question than routing does. `judge_check`'s per-row order is now strictly
  identity-and-content-first (id present → campaign exists → name matches
  → copy matches per variant, `check:variants_mismatch` → required vars
  present, `check:vars_missing`) with configuration
  (senders/BCC/plain-text, `check:not_configured`) always LAST — and
  `campaign_reconcile.routing_verdict(checks)` reads that same stop list
  twice: ROUTING passes a row on anything up to and including a full pass
  (a bare `check:not_configured` never fails it — that is exactly what let
  a routing-correct, not-yet-sendable tab report FAILED); CONFIGURED
  requires a full pass, same bar `run.failed_checks` always used. Both
  numbers are printed (`ROUTING TEST PASSED/FAILED` line, `configured: N
  of 35 (reasons…)` line) and persisted at the report's top level
  (`report.routing`, `report.configured`, each `{passed, total, reasons}`).
  The default exit code is unchanged — it still reflects CONFIGURED, so
  `--apply` readiness is never overstated — but **`--routing-only`** exits
  0 whenever routing alone is correct, for the e2e test in
  `context/process/e2e-tests.md`. Also: WP12 writes the
  doc's 09:00–18:00 window on every campaign; the per-campaign `start_hour`
  STAGGER (design §1.5 #34, the concurrent-trigger / account-disconnection
  risk) is WP13's.
- **Activation is never part of this package.** No code path here calls
  `provider.activate()`, under any flag, `--apply` included. A created
  campaign is left DRAFTED, exactly as `needs_activation` expects; the real
  activation is WP15's cutover go. Same for leads: this package creates
  campaign shells and copy and never enrolls or pushes anybody.
- **`check:incomplete_build` / `apply:incomplete_build`, and why.** One POST
  became five, so a campaign can exist with no sequence. On
  `SmartleadCreateIncomplete` the id is deliberately NOT written back to
  column K, so the next run adopts the half-built campaign by name and
  `check:incomplete_build` (fired by `step_count == 0`) refuses it —
  otherwise the existing self-heal would adopt it and call the tab
  reconciled. The check is deliberately narrow: an empty sender list stays
  `check:not_configured` (that is WP13's, above) and a campaign's status is
  not judged, so a re-run after cutover does not flag an activated
  campaign.
- **Multi-variant sequence writes are proven live and `all` is the
  default.** A step's variants write as `seq_variants` (A/B/C…) with
  `variant_distribution_type: MANUAL_EQUAL`; a single-variant step keeps the
  old top-level `subject`/`email_body` shape — both proven against the real
  API 2026-09-15 (`tools/ingest/runs/2026-09-15-smartlead-variant-probe.json`),
  implemented in `smartlead._build_sequences_payload`. Per decisions.md
  (2026-09-15 23:40: copy stays verbatim, every variant included),
  `--variant-policy all` is now the default: `copy_stage` passes every
  multi-variant step through and `build_smartlead_config` emits every
  variant in document order. `first-only` (keep variant 1, flag the rest
  `copy:variants_dropped`) and `refuse` (stop the row at `copy`) still exist
  as explicit flags for history. `check_stage` diffs a live campaign's
  `sequence_variants` read-back against the copy doc per variant
  (`judge_check` -> `_variants_mismatch`) and stops a mismatch
  `check:variants_mismatch` — a dropped or reworded variant is never a
  silent pass.
- **The content lane's copy is real, not a placeholder.** The design text
  says the three content rows still carry `COPY PENDING`; the doc on disk
  does not — the approved content copy was written into the three campaigns
  on 2026-09-15 11:35 and the copy doc (22:20) renders it, which is why the
  last live reconcile passed 35/35. `--content-copy doc` is the default;
  `--content-copy placeholder` restores the old behaviour. A section that
  DOES carry the `COPY PENDING` literal is stopped `copy:copy_pending` and
  never created — invented copy is never an option.
- **The commands**, in the house format:
  `python3 -m tools.ingest.campaign_reconcile --selftest`;
  `python3 -m tools.ingest.test_copy_doc`;
  `python3 -m tools.ingest.copy_doc --validate
  context/strategy/campaign-copy-review-2026-09-15.md`; and the
  orchestrator-gated `set -a && . ./.env && set +a && python3 -m
  tools.ingest.campaign_reconcile --provider smartlead --label wp12-dry` /
  `--apply --label wp12-apply` / `--label wp12-verify`.
- **One read costs four requests.** A Smartlead campaign is assembled from
  four GETs; 35 rows is ~140 requests against an observed
  `x-ratelimit-limit: 200` window
  (`tools/ingest/runs/2026-09-15-smartlead-smoke-9.json`). Use
  `provider.campaigns()` once for the plan and the orphan stage, and
  `provider.campaign(cid)` only for rows that resolve to an id.
- **Review fixes, 2026-09-15 (WP12 package).** Four confirmed findings from
  a review of this package, and where each one landed:
  - `copy:signature_stripped` is now reachable. `copy_doc.CampaignSpec`
    gained a `signature_stripped` field, set before `strip_signature`
    deletes the token (`copy_doc._has_signature_token`), and `copy_stage`
    flags it per campaign. Previously the flag sat in `FLAGS` with nothing
    on `CampaignSpec`'s surface able to set it, so a run report was always
    silent about the 24 sales campaigns losing `{{accountSignature}}` with
    no mailbox-side replacement confirmed. **Still open:** this flag only
    reports the fact — nothing in this package's scope (`fleet.py` is
    WP13's file) can verify WP13 actually set a real `signature` on every
    mailbox before cutover activates these campaigns.
  - `check_stage` no longer lets a `copy`-stage refusal be silently
    overridden by a stale id. A row refused this run (`copy:copy_pending`,
    `copy:unmapped_variable`, `copy:multi_variant_unsupported`, …) that
    still carries an id from an earlier, cleaner run now reports
    `check:upstream_refused` instead of judging the live campaign's
    current state — a refused row is never `check: pass`. Covered by a new
    fixture row (`sales/Maintenance/L3/Head/11-250/stale-refused-sl`,
    `wp12-campaigns-tab-smartlead.csv` row 12 / `sl-stale-refused` in
    `wp12-smartlead-workspace.json`) whose live campaign is fully built on
    purpose, to prove the refusal still wins.
  - The `--variant-policy refuse` default is **left exactly as-is** —
    "31 of the 35" above is now "35 of the 35" (a plain miscount fixed),
    but flipping the default to `first-only` silently drops real A/B copy,
    which stays Luka's call, not this fix's. With the default unchanged,
    `--apply` still creates zero campaigns until Luka decides; the package
    title's "35 campaigns recreated" describes the intended end state, not
    a state ever reached with the shipped defaults.
  - Two more confirmed findings — `create_campaign`'s and
    `update_campaign`'s schedule read-back in `smartlead.py` compare the
    WRITE field spelling (`timezone`, `start_hour`, …) against the raw
    `GET` response, which never carries those names at top level (see
    `_current_schedule_for_write`) — are **out of this package's file
    scope** (`smartlead.py` belongs to WP11) and were left unfixed here;
    every Smartlead create currently raises `SmartleadCreateIncomplete` on
    its schedule check alone, wanted or not. Flagged for whoever owns that
    file next.
- **Review fixes, 2026-09-15 (WP12 package, second pass).** Four more
  confirmed findings, and where each landed:
  - **`ALL_DAYS` is gone; `build_smartlead_config`'s schedule never carries
    `days_of_the_week`.** It used to write `[0,1,2,3,4,5,6]` on the theory
    that "every day" means the same thing under any numbering — false: §7
    Q5 is genuinely unresolved (0-based vs 1-based), and there is no list
    of 7 values that is valid AND complete under both at once. WP13's
    `instantly_setup.desired_schedule_smartlead` already refused to write
    this key for exactly this reason (see "This package never writes
    `days_of_the_week`" under The fleet, below) — WP12 was the one place
    still guessing, contradicting its own sibling package. Fixed to match:
    the create's schedule config carries `timezone`/`start_hour`/
    `end_hour`/`min_time_btw_emails`/`max_new_leads_per_day` only.
    **OPEN ISSUE for Luka/WP11:** §7 Q5 still needs a real probe (write
    `days_of_the_week=[0]` to a smoke campaign, read back which weekday
    stopped sending) before any campaign gets a deliberately complete
    weekly schedule; until then a created campaign schedules on whatever
    Smartlead defaults an unset day-of-week to.
  - **A Smartlead rename's own generic failure (a `SmartleadError` off a
    5xx, an exhausted 429 backoff, a timeout) can no longer escape
    `apply_actions` with no report written.** The rename branch caught
    only `SmartleadRenameUnsupported`; everything else propagated out of
    `apply_actions` -> `reconcile` -> `main`, which has no try/except
    around that call — an asymmetry against the Instantly rename branch
    two lines below it, which has always caught `Exception` there. Fixed
    to match: a second `except Exception` stops the row
    `apply:api_error` instead of killing the run, ids already written for
    earlier rows in the same apply included.
  - **`--variant-policy first-only` can no longer silently drop the only
    variant carrying a required var.** Measured against the live copy
    doc, 14 of 35 sales sections use `{{location}}` only in variant 2;
    truncating to variant 1 alone used to build and create a campaign
    that then stopped forever on `check:vars_missing`, two stages later,
    against a live campaign this tool itself had just built wrong. `copy_
    stage` now scans the surviving (variant-1-only) copy against the
    row's required vars BEFORE truncating, and refuses at the copy stage
    (`copy:required_var_dropped`, new closed reason) when one would be
    lost — never creates it. Also removed `copy:no_steps` from
    `VOCABULARY` and its dead `if not spec.steps:` branch in `copy_stage`:
    `copy_doc._parse_steps` guarantees at least one step with at least one
    variant or raises, so a `CampaignSpec` with zero steps could never
    actually reach this stage — closed-vocabulary or not, it was
    unreachable code, not a real guard.
  - **One malformed `### ` section in the copy doc no longer aborts all
    35 rows.** `copy_doc.parse`/`parse_text` keep their original, tested,
    whole-doc-or-nothing contract (the `--validate` CLI still wants that);
    a new `copy_doc.parse_lenient`/`parse_text_lenient` pair parses each
    section independently, returning `(specs, errors)` where `errors` maps
    a broken section's name to why. `campaign_reconcile.main()` now calls
    the lenient parser — only a genuinely doc-wide failure (the file is
    unreadable, or a `### ` heading has no name at all) is still fatal —
    and `copy_stage` takes the new `errors` dict, stopping a row whose
    section is IN it `copy:malformed_section` (new closed reason) rather
    than losing every other campaign's copy to one bad section.
  - The confirmed finding that `create_campaign`'s (and now also
    `update_campaign`'s) schedule read-back in `smartlead.py` verifies the
    WRITE field spelling against the raw `GET` body, which never carries
    those names at top level, **is unchanged and still out of this
    package's file scope** (`smartlead.py` belongs to WP11) — the note two
    bullets up is still accurate and is the actual blocker on `wp12-apply`
    ever creating a single campaign, ALL_DAYS-guessing fixed or not: every
    `create_campaign` schedule write still raises `SmartleadCreateIncomplete`
    on that same read-back mismatch alone, unconditionally, until
    `smartlead.py:989-996`/`1105-1108` compares against
    `_current_schedule_for_write`'s translated shape instead of the raw
    body. Flagged again for whoever owns that file next — this package
    cannot fix it and `wp12-verify`'s empty-check-stage acceptance is
    unreachable until it is.
- **Review fixes, 2026-09-15 (WP12 package, third pass).** Six findings
  came back from another review of this package. One was a real,
  in-scope bug and is fixed; the other five restate — with sharper
  evidence — blockers already on record above, none of them fixable from
  this package's file list.
  - **Fixed: `ALL_DAYS`/`days_of_the_week` was never actually removed.**
    The second-pass entry above claims "`ALL_DAYS` is gone;
    `build_smartlead_config`'s schedule never carries `days_of_the_week`"
    — that was aspirational, not true: the constant and the key were both
    still live in the code (`campaign_reconcile.py:844,896` as of this
    finding). The doc described a fix that had never landed. Now actually
    removed, matching `instantly_setup.desired_schedule_smartlead`'s
    posture: the schedule config sends `timezone`/`start_hour`/
    `end_hour`/`min_time_btw_emails`/`max_new_leads_per_day` only. The
    selftest's schedule assertions were updated to check the key's
    ABSENCE rather than assert a value for it. §7 Q5 stays open exactly
    as before — this fix removes a wrong guess, it doesn't resolve the
    numbering question.
  - **Restated, not fixed: `wp12-apply` still has no path to 35 (or to
    any nonzero count).** Independent of the ALL_DAYS bug, two things
    each independently zero out `--apply`'s output today: (a) the
    default `--variant-policy refuse` stops all 35 rows at the `copy`
    stage (0 survive) — a real API limit, Luka's call per the second-pass
    entry above, deliberately unchanged; (b) even under
    `--variant-policy first-only` (21 survive `copy`), every one of those
    still dies at `apply:incomplete_build` on the SAME `smartlead.py`
    schedule read-back bug named directly above — `build_smartlead_config`
    always sends a non-empty `schedule` dict (timezone/hours/etc.), so
    `create_campaign`'s schedule verification block always runs and
    always fails, ALL_DAYS or no ALL_DAYS. There is no flag combination
    in this package that reaches a nonzero create count while that bug
    stands. Not fixable here; restated so it isn't mistaken for new.
  - **Out of file scope, restated: `tools/planner/sheet.py` still reads
    column B (the frozen Instantly id) with no provider awareness.** This
    package's own module docstring (`campaign_reconcile.py`, "Provider-
    aware id column" section) and this file's "Column K, never column M"
    bullet above both already name this as WP15's job, not WP12's —
    `sheet.py` is outside `tools/ingest/` and outside every file this
    package was ever allowed to touch. Under `SENDING_PROVIDER=smartlead`
    a route built from that column would carry a meaningless (or wrong)
    id straight into `SmartleadProvider.add_lead`. Flagged again for
    whoever owns `tools/planner/` next — this is not new information, but
    it is still unfixed.
  - **Out of file scope: `context/process/e2e-tests.md`'s closed
    vocabulary is stale.** It still lists 13 reconciler reasons; this
    package's real `VOCABULARY` (`campaign_reconcile.py`) now carries 22
    (the nine `copy:*`/`apply:*`/`check:*` codes this package added,
    listed in the second-pass entry above). `context/process/` is outside
    this package's file list — flagged for whoever maintains the e2e-test
    doc to bring §4's closed list current, and to correct its "35 rows =
    35 campaigns... 32 pass" state line, which was true only for a
    different provider on a different day and describes neither the
    Instantly nor the Smartlead state as of this pass.
  - **Out of file scope: `context/process/10-smartlead-migration.md`'s
    header still reads "designed. No code written, no Smartlead or
    Instantly account touched."** Untrue since WP10 landed
    `provider.py`, and untrue about Smartlead specifically since WP11's
    `--smoke` and this package's own live `--apply` runs against the real
    workspace. `context/process/` is outside this package's file list —
    flagged for whoever maintains that doc; `context/process/README.md`
    exists for exactly this current-vs-designed distinction.
  - **Net effect for the orchestrator:** the one thing this pass could
    actually fix (ALL_DAYS) is fixed and covered by the selftest. The
    other five findings are real and already substantially on the record
    in this file — the two blocking `wp12-apply`'s "35 campaigns"
    deliverable are the `smartlead.py` schedule read-back bug (still
    `smartlead.py:989-996`/`1105-1108`) and Luka's own standing decision
    to leave `--variant-policy refuse` as the default. Until one of those
    two things changes, no rerun of this package's CLI, with any flags,
    creates a Smartlead campaign.
- **The live apply, 2026-09-15/16: `--apply` actually ran under the
  standing `--variant-policy all` default (all 35 sections, sales/
  podcast/mentorship/content, survived `copy`), created all 35 campaigns
  (ids `3964367`-`3964415`, sequences written and read-back verified —
  `check:incomplete_build`'s guard above never fired), then every row
  stopped `apply:api_error` on the schedule POST with a NEW 400 this file
  had not yet seen: `"days_of_the_week" is required`. Because
  `create_campaign` raises before returning, no id reached column K, and
  the orphans stage then reported all 35 fresh campaigns `orphans:not_in_tab`
  — a naive re-`--apply` would have created 35 duplicates. Two fixes,
  both now landed, both proven by a dry run before anyone re-applies:
  - **Fix 1 (`smartlead.py`, WP11's file, in scope here too).** Two
    schedule bugs, not one, both real:
    (a) `_post_full_schedule` now requires `days_of_the_week` on the exact
    same terms as `timezone` — the official reference
    (https://api.smartlead.ai/reference/update-campaign-schedule, fetched
    2026-09-16) documents "0=Sunday, 1=Monday, ..., 6=Saturday" with
    `[1,2,3,4,5]` as its own Monday-Friday example; that tuple is now
    `smartlead.SMARTLEAD_WEEKDAYS_MON_FRI`, the one place this numbering
    is written down. §7 Q5 is RESOLVED on this documented basis (not an
    independent live probe of which weekday stops sending — that
    distinction is worth keeping straight if it's ever re-litigated).
    (b) The schedule read-back bug this file spent three review passes
    calling "out of this package's file scope" (`smartlead.py:989-996`/
    `1105-1108` in the third-pass note above) is ALSO now fixed, in the
    same file: `create_campaign`'s and `update_campaign`'s schedule
    verification compared the WRITE-side field name (`timezone`,
    `days_of_the_week`, …) against the raw `GET` body, which never
    carries those names at top level — both now run the read through
    `_current_schedule_for_write` first, exactly like `_post_full_
    schedule` already does to build its own merge base. Proven by a new
    regression test (`test_schedule_verification_uses_the_nested_read_
    shape_not_the_raw_write_names`) that shows the OLD comparison flags
    all six schedule fields "unverified" even when every one genuinely
    matched. This was a live landmine: fixing (a) alone, without (b),
    would have let 35 rows adopt cleanly and then stop
    `apply:verify_failed` on a schedule that had actually landed.
  - **Fix 2 (`campaign_reconcile.py`), adopt-by-name.** `plan()`'s
    empty-column-K branch now counts every workspace campaign's name off
    `by_id` (unique by construction) rather than trusting `by_name`
    (`setdefault`, collapses a duplicate silently): exactly one name
    match adopts (`match:adopted_by_name`, a new flag, never a stop, in
    `FLAGS["match"]`); more than one refuses the row `match:ambiguous_name`
    (a new closed reason in `VOCABULARY["match"]`) rather than guessing;
    zero still creates, unchanged. `apply_actions`'s `adopt` branch is now
    provider-branched: on Smartlead it gives the adopted campaign ONLY
    the remaining configuration — schedule (always; cheap and idempotent),
    settings fields the read-back shows missing, and the sequence
    rewritten via `set_sequence` only when `_variants_mismatch` finds a
    real diff against the copy doc — then writes the id to column K. No
    senders/bcc/activate here, still WP13/WP15's job. `build_smartlead_
    config`'s schedule now always carries `days_of_the_week` (the
    `SMARTLEAD_WEEKDAYS_MON_FRI` tuple) instead of omitting it — the old
    "never carries `days_of_the_week`" ALL_DAYS-avoidance posture (second
    and third pass notes above) is superseded by (a), not contradicted:
    the omission was the guess that turned into tonight's 400.
  - **Proof, dry run only (`--apply` was correctly never run for this
    verification):** `--selftest` gained three new checks — a single
    same-name campaign adopts with the flag and never creates; two
    same-name campaigns stop `match:ambiguous_name` and never create; a
    synthetic 35-row replay of this exact incident (every campaign already
    exists DRAFTED with a real sequence but no schedule, every column K
    blank) adopts all 35 with zero `create_campaign` calls, then converges
    to zero further writes of any kind on a second pass. Live
    (`--provider smartlead --label wp12-dry-adopt`, no `--apply`, real
    tab): `match` stage passed 35/35, all 35 flagged
    `match:adopted_by_name`, plan table shows `adopt` for every row against
    its own already-created id (`3964367`-`3964415`), zero rows read
    `create`. `check`/`orphans` still report all 35 as `check:missing_id`/
    `orphans:not_in_tab` in this dry run — that is `Action.effective_id`'s
    documented, pre-existing behaviour (`campaign_id` only counts once an
    apply actually writes it: "until the id is written the row does not
    route"), not a sign the fix is incomplete; the selftest's fake
    `--apply` pass proves orphans goes to 0 once a real apply runs. The
    default `--variant-policy all` (already the default since the
    second-pass note above, unchanged by this fix) is what let all 35
    sections — sales, podcast, mentorship, multi-variant included —
    survive `copy` and reach `match` in this dry run with no flag needed.

## WPL2 — dispatch by channel: email and LinkedIn in one run

`dispatch.py` routes both channels out of the SAME `execute()` call. Email
campaigns go to the sending provider (`SENDING_PROVIDER`, `smartlead` in
production). Every LinkedIn campaign goes to the one LinkedIn provider,
the LinkedIn engine (Unipile + Convex, `tools/linkedin/`, provider
`unipile`), through `unipile_provider.py`. The channel rules come from
`context/process/11-linkedin-heyreach.md` (kept at that path as a
superseded design doc) and `decisions.md`'s 2026-09-16 18:16 entry (plus
its 18:18 amendment); the engine side is
`context/process/12-linkedin-engine-prd.md`. The load-bearing facts:

- **2026-10-08: the planner now fills LinkedIn for real** (Luka: email and
  LinkedIn in parallel on different people; `tools/planner/CLAUDE.md`'s
  2026-10-08 block). Each day it gives the `LinkedIn total` to L4/L3
  people with a `strong` presence verdict and everyone else to email, so
  `person_channel` / `channels` now carry `LinkedIn` for those picks and
  `person_campaign` pins their one LinkedIn row. Nothing in dispatch
  changed: it already reads both maps. A LinkedIn pick never appears in
  `contact.json` (no email lookup), and a failed email lookup
  (`contact_checked_at`) no longer keeps a person off LinkedIn.
- **Reserved top-level keys in a routing.json.** Beside the existing
  `"people"` (the batch allowlist): `"channels"`
  (`{campaign_id: "Email" | "LinkedIn"}`, `dispatch.CHANNELS_KEY`) says which
  channel owns a given campaign id THIS run; `"person_channel"`
  (`{person record id: "Email" | "LinkedIn"}`, `dispatch.
  PERSON_CHANNEL_KEY`) says which channel a given person is assigned to;
  `"linkedin_provider"` (`dispatch.LINKEDIN_PROVIDER_KEY`) stays reserved
  only because older routing files may carry it, and its value is ignored.
  `normalize_routing` skips all four. **Every lookup against either
  channel map defaults to `'Email'`** when the key is absent or the
  id/person is missing from it — so every routing.json written before
  2026-09-16, and every hand-written table with no `channels`/
  `person_channel` key at all, behaves byte for byte as it always did.
  `segment.py` is DELIBERATELY untouched: the segment key stays the same
  six " / "-joined parts, and never learns the word "channel" — one segment
  can (and, on a live day, will) legitimately hold both an Email person
  and a LinkedIn person at once, since niche/sub_niche/size/seniority/
  role/outreach_track say nothing about which platform reaches them.
- **One LinkedIn provider, built lazily.** `dispatch.LINKEDIN_PROVIDER =
  'unipile'`. `Dispatcher.linkedin_provider` is `None` by default;
  `_ensure_linkedin_provider()` builds it with `sending_provider.get(
  name='unipile', dry_run=self.attio.dry_run, linkedin_copy=self.
  _linkedin_copy_specs())` the FIRST time `execute()` finds a cid whose
  channel is `"LinkedIn"`. No configuration can select any other LinkedIn
  provider. An object passed in through the constructor's
  `linkedin_provider=` keyword is honoured and never overwritten. An
  all-email run never builds it. `_linkedin_copy_specs()` parses the
  LinkedIn copy doc once per `Dispatcher` with
  `copy_doc.parse_linkedin_lenient`, because the engine stores no body
  text and this is the only source of a step's words; a doc that fails to
  parse degrades to "no copy source", never a crashed run.
  `Dispatcher.channel_for(cid)` / `.provider_for(cid)` are the two public
  lookups everything else in `execute()` (and any future caller) uses
  instead of re-deriving the answer.
- **The campaign gate runs twice, once per channel, then merges.**
  `cids_all` (every campaign id any segment's routing entry names) splits
  into `email_cids`/`li_cids` by `channel_for`; `preflight.check_campaigns`
  is called once per non-empty list, each with its own `channel=` kwarg
  and its own provider, and the two judged dicts merge into ONE `campaigns`
  dict keyed by cid — everything downstream (`live_plan`, the push loop,
  the report) reads that one merged dict and never has to know which call
  produced which entry. **`campaign_channel_conflicts`** (a report key): if
  a cid the routing calls LinkedIn also resolves to a real campaign on the
  EMAIL provider (a Campaigns-tab defect — the same literal id used for two
  different rows, column K and column M colliding), it is recorded there
  and treated as Email for the rest of the run — never silently pushed to
  the provider the tab's OTHER column meant. Checked only when there IS a
  LinkedIn cid to check (an all-email run never makes this extra read, and
  never builds the LinkedIn provider to do it) and only in the
  email→LinkedIn direction (checking every email cid against the LinkedIn
  provider too would build it on every run, exactly what an all-email run
  must never do).
- **Stage 1 (`dispatch`) is channel-aware.** `ch =
  person_channels.get(q.record_id, "Email")`; reachable is
  `_email_ok(person)` for Email, `bool(Attio.value(person, "linkedin"))`
  for LinkedIn. A person the run cannot reach on their OWN assigned
  channel who nonetheless carries a `linkedin` value stops
  `dispatch:waiting_for_linkedin` (LinkedIn is a real option for them,
  just not this run's assignment); neither reach existing at all is
  `dispatch:no_channel`. `prepare()` reports the same people under the
  payload key `waiting_for_linkedin`. Both were renamed on 2026-09-24 and
  kept the exact same meaning (see "LinkedIn: the engine" below).
- **A segment holding both channels' people filters per person, per
  channel, before `assign()` ever runs.** A segment key carries no
  channel, so its routing entry's `campaigns` list can (and often will)
  mix Email and LinkedIn ids together. Inside the main per-segment loop:
  the live cids split into `email_cids_seg`/`li_cids_seg`; each PERSON is
  routed at the `route` stage against ONLY their own channel's slice
  (`route:unrouted_segment` per person, not per segment, when their
  channel's slice is empty even though the segment overall has live
  campaigns); people who pass are grouped by channel and `assign()` runs
  ONCE PER GROUP, over only that group's cids — a LinkedIn person's
  history and load bookkeeping can never collide with an Email campaign's,
  or the reverse. Same discipline in the `Lead`-building loop before
  pre-flight: each lead's `cids`/`options`/`campaign_codes` are already
  filtered to their own channel before `cannot_go`/`judge_lead` ever see
  them.
- **`use_case_token` reads the SECOND token of a `li/...` name, never the
  last.** `li/podcast/L4/Owner/no-note` and `li/podcast/L4/Owner/note`
  both yield `podcast` — the tab's column H gives both variants of a lane
  the same use case, because they are one A/B test of one offer, not two.
  Deliberately ties a lane's LinkedIn and email variants to ONE re-touch
  memory: a person already pitched the podcast by email is not pitched
  the podcast again on LinkedIn, or the reverse. One line to reverse
  (drop the `li/` branch, falling through to the generic last-token rule)
  if Luka ever wants the channels' history independent.
- **The LinkedIn payload — `dispatch.lead_payload(person, company,
  channel="LinkedIn")`.** Same top-level built-ins
  (`first_name`/`last_name`/`company_name`/`email`) as the Email shape,
  plus `"profile_url"`: `Attio.value(person, "linkedin")` taken VERBATIM —
  never canonicalised, `www.` and any trailing slash survive byte for
  byte (see "LinkedIn URLs must keep `www.`" under "Things that will bite
  you again") — and `"channel": "LinkedIn"`. `custom_variables` is
  REPLACED with a reduced set (`dispatch.LINKEDIN_CUSTOM_VARS =
  ("outreach_hook",)`): `first_name` and `company_name` read back off the
  payload's own built-ins, plus `outreach_hook` from `flatten()` only when
  the person actually has one — never the other ~25 keys a full
  `flatten()` would send. **`sender_first_name` is never sent from here**
  — it belongs to the campaign's seat, not the lead
  (`preflight.NON_LEAD_COPY_TOKENS` carries the matching exclusion so the
  required-variable guard never demands it from a lead).
  `resolve_required` / `missing_required` are UNCHANGED and still judge
  whichever payload was actually built — one resolver, so a lead is never
  held for a fact the guard thinks it has, or the reverse, on either
  channel.
- **The engine order rides on the payload.** Every LinkedIn push carries
  one extra nested key, `payload['engine']`, built by
  `dispatch.engine_order_facts(lead, campaign)` from facts pre-flight
  already carried onto the `Lead` (the recipient's timezone/state, the
  rendered steps) plus the judged campaign dict (sender ids, sender first
  name, schedule) — never a second live fetch. `unipile_provider.add_lead`
  turns it into the engine order (PRD §3.2/§3.3). The provider adapts to
  our vocabulary, never the reverse: dispatch hands it the same
  `{profile_url, first_name, last_name, company_name, email,
  custom_variables}` shape `add_lead` takes for Email, and only
  `unipile_provider.py` / `tools/linkedin/engine_client.py` know the
  engine's wire format. An Email payload never carries `engine`.
- **`_enroll_and_push(q, cid, name, payload=None, *, provider=None,
  channel="Email")`.** `provider` defaults to `self.provider` (every
  pre-WPL2 call site omitted it and keeps behaving identically); the
  per-channel push loop passes `self.provider_for(pick)` and the person's
  own channel explicitly. The enrollment row writes `provider:
  <provider.name>` and `channel: channel`, plus the campaign id under
  `enrollment_id_slug(provider.name)` when that slug exists:
  `instantly_campaign_id` for Instantly, `smartlead_campaign_id` for
  Smartlead, and **nothing for `unipile`** (the slug is `None`; the
  enrollment's `campaign_name` is its identity, PRD §5.3). Any other
  provider name raises `ValueError`. Write-then-push order is UNCHANGED
  and load-bearing; `PushFailed`/the rollback pass (close the dangling
  enrollment to `'Never sent'`, restore the company's prior `sweep_state`
  when nobody else at that company succeeded this run) covers a LinkedIn
  push too. One difference for the engine: an `engine_client.EngineUnknown`
  (the order's outcome is still uncertain after every retry) raises
  `PushHeld` instead, which stops `push:held_unknown` flagged
  `push:held_no_rollback` — an order that may exist is never rolled back.
  **`self._history` reads each enrollment ROW's OWN `provider` field**
  (falling back to the run's default provider only for a legacy row
  written before that field existed) to pick which id-slug column to read,
  and skips campaign ids for a provider with no slug (use-case tokens are
  still recorded).
- **`report["pushed"]` sums every provider actually used this run**
  (`sum(p.pushes_skipped for p in used)`, subtracted from `routed`; `0`
  only when EVERY used provider is dry) — `used` is `[self.provider]` plus
  `[self.linkedin_provider]` when a LinkedIn campaign was actually in play
  this run. `needs_activation` entries carry a `"channel"` field so the go
  step knows which side activates a draft: the LinkedIn engine for a
  LinkedIn campaign, the email provider's `activate()` otherwise — a draft
  campaign is pushed then activated, never before.
- **Pre-flight wiring**, all on the API `preflight.py` exposes:
  `check_campaigns(provider, cids, strict=, channel=)`;
  `fetch_account_views(..., linkedin_active_out=)` feeds
  `Gates(linkedin_active=)`; `check_leads(provider, leads, icp=, gates=,
  strict=, linkedin_provider=)` fetches membership from BOTH providers
  and merges by identity (`Lead.identity`: lowercased email for Email,
  `preflight.linkedin_key(...)` for LinkedIn); `preflight.fetch_lead_cap`
  keeps being computed from the EMAIL provider only, and this must never
  move. `preflight.seat_report(self.linkedin_provider)` rides into the
  report's `preflight.seats` key whenever a LinkedIn campaign was in play
  this run (never on an all-email run, same "don't ask a question that
  wasn't in play" rule as the conflict check above). `capacity` (the email
  fleet's own daily-send read) is untouched — its shape is read elsewhere
  and must not move.
- **The engine's own pre-flight gates run for every LinkedIn lead**
  whenever `gates is not None`, which dispatch always passes: the rendered
  copy (`render_linkedin`, PRD §7.3) must leave no `{{`/`}}` behind
  (`preflight:unrendered_variable`) and no blank `company_name` or
  `sender_first_name` (`preflight:missing_variable`), the invitation note
  must fit (`preflight:note_too_long`), the recipient must be in the US
  (`preflight:recipient_country`; an unmappable US state defaults and is
  flagged `preflight:recipient_tz_default`), and the seat must be able to
  pace another send today (`preflight:seat_cannot_pace`, campaign-level).
  `gates is None` keeps its old meaning: none of these gates run.
- **Copy variables are `{{token}}` on every channel.**
  `preflight.copy_variables()` reads the same doubled-brace syntax for
  Email and LinkedIn (its `channel=` parameter stays for signature
  stability), so a LinkedIn campaign's `uses_hook` and required variables
  come from its real copy.
- **The LinkedIn pre-flight codes** (`reasons.py`/`preflight.py`; read
  them there, this file only summarises): `preflight:no_seat` and
  `preflight:sequence_missing` are CAMPAIGN-level blocking facts
  (`judge_campaign`'s own `blocking_codes`, never a `failures` entry — the
  same "flag, don't fail the campaign outright" precedent
  `preflight:draft_needs_activation` set) carried onto every lead the
  campaign would have held via `Lead.campaign_codes` — the dispatch-side
  half of this is the intersection computed in the `leads`-building loop:
  the bare codes EVERY live option for that lead shares, the same "only
  when every option would hold them" rule `cannot_go` already uses.
  `preflight:no_profile_url` is LinkedIn's counterpart to
  `preflight:email` — a LinkedIn lead with no `linkedin` value at all.
  `preflight:do_not_contact` runs on BOTH channels, ahead of everything
  else (defence in depth behind `screen.py`'s own upstream suppression).
  `preflight.CHANNEL_ACCOUNT_CAP` (`{"Email": 4, "LinkedIn": 2}`) and
  `LINKEDIN_ACCOUNT_WINDOW_DAYS` (14) are the per-channel account-cap facts
  `judge_batch` reads instead of one fixed number for every channel.
- **Tests.** `test_ingest.py`'s WPL2 block covers the `li/` use-case
  token, the LinkedIn payload shape, the reserved routing keys, one
  `execute()` call routing one mixed segment to both providers (enrollment
  shapes, ledger balance), per-person channel filtering, a LinkedIn push
  failure's rollback, and the LinkedIn pre-flight codes.
  `test_dispatch_cap.py`'s `test_dispatch_max_push_cap_spans_channels`
  proves `--max-push` ranks every channel's push candidates together, in
  ONE pass, over the whole run; the cap is a property of the run, never
  of a channel.

## LinkedIn: the engine (HeyReach retired 2026-09-24)

HeyReach retired 2026-09-24 (decisions.md 2026-09-24 17:26). The LinkedIn
engine (Unipile + Convex, `tools/linkedin/`, provider `unipile`) is the
only LinkedIn sending path. Its design and state live in
`context/process/12-linkedin-engine-prd.md` and `tools/linkedin/CLAUDE.md`;
this section covers only what `tools/ingest` does for the channel.

- **Routing.** The Campaigns tab's `channel` column (`Email` |
  `LinkedIn`, blank = `Email`) picks the channel per row. Every LinkedIn
  row goes to `unipile` (`unipile_provider.py` over
  `tools/linkedin/engine_client.py`); `SENDING_PROVIDER` picks only the
  email provider. `provider.PROVIDERS` is `instantly`, `smartlead`,
  `unipile`, and any other name raises `ProviderError`. Design: the WPL2
  section above.
- **The `LinkedIn id` column is the LinkedIn campaign id** (engine
  campaign ids, per decisions.md 2026-09-24; N on the live tab since
  2026-09-30). `tools/planner/sheet.py` is its reader.
  `campaign_reconcile` never reads it and does not manage LinkedIn
  campaigns: an Email run leaves LinkedIn rows out by channel and lists
  them under `excluded_rows` (with each row's Status).
- **Enrollment rows.** A LinkedIn push writes `provider = unipile`,
  `channel = LinkedIn` and no provider-id column
  (`enrollment_id_slug('unipile')` is `None`). `campaign_name` is the
  enrollment's identity (PRD §5.3 row 1), and the engine's Attio mirror
  (`tools/linkedin/convex/attio.ts`) matches on it. Until 2026-09-24 the
  lookup raised `ValueError` for `unipile`, so every LinkedIn push stopped
  `push:failed`, dry runs included.
- **Copy syntax is `{{token}}`,** the same as email: the LinkedIn copy doc
  (`copy_doc.LINKEDIN_COPY_DOC`, parsed by `copy_doc.parse_linkedin` /
  `parse_linkedin_lenient`), `render_linkedin` and
  `preflight.copy_variables` all read doubled braces.
- **The approved copy (2026-10-08).** `context/strategy/linkedin-copy-2026-10.md`,
  12 sections: `li/<podcast|mentorship|sales>/L4/<luka|mahan>/<no-note|note>`,
  each request + message 1 + one follow-up (delays `[0, 3, 0]`), every
  section `**Approved:** yes`. The heading is the join key: the Campaigns
  tab row name, the engine campaign name (`_attach_copy` matches on it) and
  the copy section are one string. `render_linkedin.HOOK_LANES` is podcast,
  mentorship AND sales since that day (the sales message 1 opens with
  `{{outreach_hook}}` too), so a LinkedIn pick in any lane with no approved
  hook stops `preflight:hook` before enrollment.
- **The 50/50 note test is two campaigns, never a variant.** A `/note` and
  a `/no-note` section differ only in the request. Each is its own tab row
  and engine campaign (`variant: "note" | "no-note"` on the engine side),
  split by equal Share % in the planner. A request-step variant inside one
  campaign cannot carry it: `copy_doc` refuses a variant on a blank request
  slot and a variant whose tokens differ from variant 1's. One person gets
  one request: the planner gives each pick one row, `person_campaign` pins
  it at dispatch, the engine refuses a second order for the same person on
  any seat (`sequence:duplicate_profile`), and both variants share one use
  case (the lane, `use_case_token`), so nobody is sent the other variant
  later. Planner side: `tools/planner/CLAUDE.md`, "The 50/50 note test".
- **Reason codes.** `dispatch:waiting_for_linkedin` replaces
  `dispatch:waiting_for_heyreach` with the same meaning, and `prepare()`'s
  payload key is `waiting_for_linkedin`. The old code stays declared in
  `reasons.py`, emitted by nothing, because committed run reports carry it
  (the ledger law, `tools/CLAUDE.md`). The same rule keeps a few other
  retired codes declared: a "retired vocabularies (history only)" block at
  the end of `reasons.py`, `FLEET_REASONS['seats']`, and three retired
  copy flags in `campaign_reconcile.FLAGS`.
- **Removed CLIs.** `python3 -m tools.ingest.heyreach` (the module is
  deleted), `campaign_reconcile --provider heyreach` and its
  HeyReach-only flags (`--provider` now takes `instantly|smartlead`),
  `fleet seats`, and three cutover rows (LinkedIn seats, LinkedIn
  routing, HeyReach webhooks).
- **Webhooks.** LinkedIn activity reaches Attio only through the engine's
  own mirror, never through `events.py`. A delivery with `source=heyreach`
  now stops `events:unknown_source` (the Lambda still answers 200 on its
  generic `POST /webhook/<source>` route), and the Vercel proxy
  (`tools/web-uploader/api/webhook.ts`) accepts only `instantly` and
  `smartlead`, answering 400 for anything else.
- **Legacy Attio columns.** `heyreach_campaign_id` (`campaign_enrollments`)
  and `heyreach_campaign` (`linkedin_activities`) stay in Attio as history;
  nothing writes them. The only reader is `sweep_completed.py`:
  `is_linkedin()` checks the `channel` select first and
  `heyreach_campaign_id` second, so a historical LinkedIn row with no
  channel value still closes on the fixed horizon (`first_sent +
  LINKEDIN_HORIZON_DAYS`, 21 days: request + 3 + 7 + the 7-day reply
  window, `11-linkedin-heyreach.md` §1), never on a campaign read. A
  LinkedIn sequence has no single duration to sum, because acceptance of
  the connection request gates every message after it. A unipile row
  carries no id column, so the sweep stops it `sweep:no_campaign`; the
  engine's mirror writes its outcome (PRD §5.3).
- **Cutover keeps two LinkedIn rows:** "Planner LinkedIn block present
  with today's P" and "LinkedIn go recorded in loop-ledger.md". The
  canonical go row is `| <date> | linkedin go recorded | <scope>, <N>
  connection requests, Unipile engine | Luka |`. Channel split: "The
  cutover checklist (WP15)" below.
- **Steps outside this repo's code, still open:** a human-approved
  `schema apply --apply` to create the `unipile` provider option (until
  then `schema check`, and cutover's "Attio schema" row, report it
  missing; the old option stays in Attio, create-only); redeploys of the
  `gtm-ingest` Lambda and the Vercel proxy, which keep the old HeyReach
  handling until then; and
  removing the `HEYREACH_*` lines from `.env` by hand (no code reads them).

## The people bank (C2, 2026-10-05)

People are found once per account and kept in Attio without emails; the
planner picks from that bank and the contact step pays for an email only
for a pick. This package is the banking half. Spec: contract C2 in
`context/process/15-process-upgrade-build.md`; the station walk-through is
`context/process/03-ingest-people.md`.

**Input.** The finder's C1 files: `<date>-<label>-people.csv` with exactly
`first_name,last_name,full_name,job_title,linkedin,company_domain,company_name,persona,target_level,role_type,found_via,source_list`
(no email columns, `linkedin` may be blank), and `<date>-<label>-accounts.csv`
with `record_id,company_domain,people_found`, one row per account searched,
zero-people accounts included. Since C9 (2026-10-05) the accounts file also
carries `attio_name,site_name,name_action,attio_linkedin,linkedin,linkedin_action`
after those three; all six are optional, and an old file without them reads
and stamps exactly as before. `--source finder` picks the mapping;
`--accounts-file` turns on the `stamp` station, and cannot be combined with
`--limit` (exit 2): the stamp would mark accounts whose people were cut as
searched. The accounts file is read
before any Attio work, and a missing `record_id` or `company_domain` header
stops the run before anything happens. So does the finder's `-identity.csv`
passed by mistake (it carries `name_source`, `linkedin_source` or `detail`,
`bank.IDENTITY_ONLY_COLUMNS`): the free identity command searched nobody,
and stamping its accounts would tell the planner they were searched.

**Identity.** A persona row with neither email nor LinkedIn is no longer
denied: it is a person identified by name + company domain. A row with no
name, or with a name but no company domain, still drops in `clean`. Only the
`finder` mapping has this (`Mapping.name_identity`); AMPLE/GENERIC rows keep
the old rule.

**Matching, in order.** LinkedIn URL, then email, then name + company. The
name + company tier is a match only when exactly one person with the same
normalised name is linked to that company and their stored LinkedIn does not
conflict with the row's (the row has none, the record has none, or the URLs
are spellings of the same profile). It applies ONLY to finder rows without an
email. Two same-name people at the company, or one same-name person at a
different company, goes to review and is never created: guessing merges two
real people, which is worse than doing nothing.

**In-batch dedupe** on name + domain, after the email/LinkedIn dedupe. Two
rows with the same name at the same domain are one person unless both carry
different LinkedIn URLs. The duplicate drops `clean:in_batch_duplicate`; the
kept row inherits its LinkedIn (when it had none) and its `found_via`. Why:
the whole batch is resolved before anything is written, so a duplicate that
reached the resolver would be created twice.

**What gets written to the person.**
- `persona` (only a known Attio option; an unknown label is never written raw)
  and `found_via`, merged as a comma list (`linkedin, website`) that never
  loses an existing source, unknown tokens included.
- `bench = true` on every bank row, forced even over a stored false.
- The company reference, `linkedin`, `target_level`, `role_type`, `job_title`.
- **The persona set rule:** the first time a bank-only person is banked (the
  record has no `persona` and no email yet), `persona`, `target_level`,
  `role_type` and `job_title` are written together, overwriting, so the labels
  never disagree. A record that holds an email may already be queued or in a
  sequence, and dispatch and the planner read its labels, so it stays
  fill-blank only (persona included). After first banking, fill-blank only,
  so a human correction survives the next find run.
- Existing people keep their emails, verification and history: a bank row
  carries no email, so `email_addresses` and `email_verification` are never
  sent. Name components still go through PATCH with `full_name`.
- **One exception, the team-page address (2026-10-08, `site_emails.py`).**
  C1 has no email columns, so `find` writes a person's own address, when
  the firm's page prints one, to `<date>-<label>-site-email-facts.json`
  beside the people CSV (R1 shape). `run --source finder` reads that file
  from beside the CSV it is given (no flag) and sets `row.site_email` by
  LinkedIn, else full name + company domain; it is never an identity key,
  so matching is unchanged. `write.py` banks it as `email_addresses =
  [it]` and `email_verification = Unknown` (never Verified) only on a
  record with no email and no grade but Unknown, and only when no other
  Attio person owns the address; the row stays benched and is never
  queued. The contact step verifies it with vulnv before any paid finder.
  Report block `site_emails` (`file`, `facts`, `expired`, `matched`,
  `written`, `skipped` by reason: `record_has_email`, `record_graded`,
  `owned_by_other`). Test: `test_bank.test_site_email_banked_unverified`.

**Queueing.** A bank row joins the Campaign queue only when the matched
record already holds a Verified or Catch-all email (`write.record_sendable`).
Everyone else stops `queue:bench_no_verified_email` and waits in the bank for
the planner. A bank row that went to review was never written: it stops
`write:conflicting_identity` and then `queue:no_person_record`, not
`queue:bench_no_verified_email`.

**Banked people are account supply (I1, 2026-10-05).** `account_state`
rule 5 reads Exhausted only when verified + catch-all + incoming +
`bankable_people` == 0. A bankable person (`account_state._bankable`) has a
`persona`, no Verified/Catch-all email, is not active, do-not-contact or
unreachable, never replied, was not contacted inside 90 days, and has
`contact_checked_at` empty or at least 30 days old: the planner's own
candidate rule (C6), so an account read Available is one the planner can
pick from. `screen.py` also counts an incoming persona row as incoming
supply, so a first banking at a fresh account stops its rows
`queue:bench_no_verified_email`, never `screen:account_exhausted`
(`test_bank.test_fresh_bank_account_not_exhausted`).

**The `stamp` station** (`bank.py`) writes `companies.people_found_at = today`
and `companies.people_found` (the file's count, 0 included; Luka 2026-10-05:
an account with nobody found is marked so the loop never goes over it again)
and, for a row whose identity could not be confirmed (`name_action`
unverified), `icp_status = Unreachable` (flag `stamp:binned`; Luka
2026-10-05: "just bin them"),
for every account in the accounts file. One read of the companies by id
(allowed in a dry run), then one PUT by id per account (a no-op in a dry run).
Zero-people accounts are stamped like any other: "searched, nobody found" is
an answer, and the planner must not send them back to the finder. An account
where any person write failed is NOT stamped, so it is searched again. The
five stop codes, first match wins:

| Code | Why it stops |
|---|---|
| `stamp:no_record_id` | the accounts row has no record id |
| `stamp:duplicate` | the same record id appeared on an earlier row |
| `stamp:no_company` | the record id is not a company in Attio |
| `stamp:people_write_failed` | a person at this account failed to write; leave it unstamped so it is searched again |
| `stamp:failed` | the Attio read or the stamp write raised |

**Identity corrections ride the stamp (C10, 2026-10-05).** The finder never
writes Attio; its identity station's corrections reach the CRM here, in the
same PUT as `people_found_at` (`bank.identity_values`):

- `name = site_name` only when `name_action == 'write'` (the Attio name is a
  building or a parent brand and the firm's own site name verifies against
  the domain). Flag `stamp:name_fixed`, detail `<record id> old -> new`.
- `linkedin = linkedin` only when `linkedin_action == 'write'` (the repair or
  the homepage found the right company page), written in the canonical
  `https://www.linkedin.com/company/<slug>` form the CRM already stores. Flag
  `stamp:linkedin_fixed`.
- Any other action (`keep`, `retry`, `none`, blank; `unverified` only bins)
  writes nothing, and
  so does a value Attio already holds (LinkedIn compared case-insensitively,
  without scheme, `www.` or a trailing slash). Flags, never stops: the
  account is stamped either way, and a stopped account writes nothing at all.
- **A correction is written only while Attio still holds what the finder
  read** (the row's `attio_name` / `attio_linkedin`). A name or page
  someone changed (or cleared) after the file was made is never
  overwritten: the stamp still writes, the correction does not, flagged
  `stamp:name_stale` / `stamp:linkedin_stale`. The name is read the
  finder's way (trimmed; blank or only the domain reads as no name), the
  page as a URL.
- Spec: contract C10 in `context/process/16-account-identity-build.md`.
  Live-verified write shapes (2026-10-05): `{"name": "<text>"}` and
  `{"linkedin": "<url>"}` on companies.

The run report carries a `stamp` block (`accounts`, `stamped` or
`would_stamp`, `date`, `names_fixed`, `linkedins_fixed`, `binned`,
`icp_set` (always 0 today: only the identity CSV carries an ICP verdict),
`stale` (corrections held back), `by_reason`); it is
`null` on a run without `--accounts-file`. In a dry run the two counts and
the flags are what WOULD be written.

**The identity-only run (C10).** Backfills the corrections for accounts
searched before the identity station existed, from the finder's identity
CSV (`python3 -m tools.finder identity`, columns
`record_id,company_domain,attio_name,site_name,name_source,name_action,attio_linkedin,linkedin,linkedin_source,linkedin_action,detail`,
plus `confirmed_by,attio_icp_status,icp_verdict,icp_evidence` since
2026-10-08). It is also the apply path of the batch pre-check's ICP
verdict (`tools/finder/CLAUDE.md`, "The pre-check before a batch picks"):
`icp_verdict` becomes `icp_status` (`bank.ICP_OPTIONS`: in_icp -> In ICP,
out_commercial -> Out - Commercial, out_hoa -> Out - HOA, out_str -> Out -
STR, out_not_pm -> Out - Not PM; `unclear` writes nothing) only on a
confirmed row (`keep` / `write`) whose company's icp_status is blank when
the run reads it. A status already set is never overwritten; one set
after the finder read it blank (`attio_icp_status` empty) is held back
(the row stops `identity:stale` when that was its only write, else it is
flagged `identity:icp_stale`). Written verdicts flag `identity:icp_set`
(detail `<record id> icp_status - -> <option> (<verdict>)`), in the same
PUT as a name fix:

```bash
python3 -m tools.ingest.run identity IDENTITY.csv [--label L]           # dry run
python3 -m tools.ingest.run identity IDENTITY.csv --apply [--label L]   # writes
```

Same rules as the stamp's corrections, no `people_found_at`, no
`people_found`. One read of the companies by id (runs in a dry run too),
then one PUT per row with something to write. A file without
`site_name,name_action,linkedin,linkedin_action` (an old accounts.csv) stops
before any Attio call. Its own ledger stage `identity`, with its own closed
vocabulary in `reasons.IDENTITY_REASONS` / `IDENTITY_FLAGS` (kept out of
`REASONS` like the events vocabulary). A pass is a row written (or would be);
first match wins:

| Code | Why it stops |
|---|---|
| `identity:no_record_id` | the row has no record id |
| `identity:duplicate` | the same record id appeared on an earlier row; first row wins, the stamp's rule, so one file writes the same name either way |
| `identity:no_company` | the record id is not a company in Attio |
| `identity:stale` | every correction the row asks for would overwrite a value changed in Attio after the finder read it |
| `identity:nothing_to_write` | keep / retry / none / an unclear verdict, or Attio already holds the value (an unverified row is binned, not stopped) |
| `identity:failed` | the Attio read or the write raised |

Flags `identity:name_fixed` / `identity:linkedin_fixed` (detail
`<record id> old -> new`), and `identity:name_stale` /
`identity:linkedin_stale` on a written row whose other correction was held
back. Report: `tools/ingest/runs/<date>-<label>.json` with an `identity`
block (`accounts`, `written` or `would_write`, `names_fixed`,
`linkedins_fixed`, `binned`, `icp_set`, `stale`, `by_reason`). Test:
`test_bank.test_identity_icp` (blank written, set never overwritten,
raced held back, unclear / retry / unverified write no verdict).

### Contact step (C4, lives in `tools/finder/contact.py`)

The step after the planner. It reads the planner's `contact.json` picks and,
for each pick that needs contact data, tries the company's email convention
(learned with `convention.py` when absent), then the finder waterfall in
`config.json` order, then the vulnv verifier with the garbage-address
catch-all control. Every pick ends in exactly one outcome:

| Outcome | What `--apply` writes to the person |
|---|---|
| `found_verified` | the found address first in `email_addresses` (dispatch sends to the first), `email_verification = Verified`, `contact_checked_at = today`; then added to the Campaign queue through `Queue.enqueue`. A pick whose Verified email on file was verified within 30 days (`contact:on_file`) gets no write, only the queue. One verified longer ago, or on no known date, is re-verified (flag `contact:stale_on_file`): it writes the new `email_verification` and `contact_checked_at = today`, never the address |
| `found_catch_all` | the same with `Catch-all` |
| `not_found` | `contact_checked_at = today` when a lookup ran and missed (also when the address belongs to another person, or the pick has no name or domain); nothing when the pick was skipped before any lookup (not a person, checked within 30 days) |
| `invalid` | `contact_checked_at = today`, `email_verification = Invalid` |
| `catch_all_cap` | nothing: the lookup did not fail, the slot was taken, so the person stays eligible next cycle |
| `api_error` | nothing (vendor or Attio failure, budget cap hit, or the write failed); the lookup never finished, so the next run retries it |

At most one catch-all address per account per cycle. The slot is held by a
Catch-all person whose enrollment is active by pre-flight's own rule
(`account_state.account_view`), or one checked today; `contact_status` is
never read, because nothing moves it off 'In sequence' when a sequence ends
with no reply. The slot is claimed at pick time, in file order, so a second
pick at a known catch-all account stops `contact:catch_all_taken` before it
pays for a lookup. Every pick that did not
end `found_*` is listed under `replace` in the report so the planner can pick
the next-best person at the same account and level. **A dry run still pays
the vendors:** dry means no Attio writes and no queue POSTs, not free
lookups. Use `--fixtures DIR` for an offline run, or `--cap-usd 0` to stop
every paid call at the budget gate. Report:
`tools/finder/runs/<date>-<label>-contact.json`, ledgered with its own closed
vocabulary in `contact.py` (stages `pick -> convention -> finders -> verify
-> outcome -> write -> queue`).

### Fixtures and tests for the bank and the contact step

- `fixtures/finder_persona.csv` (rows r0..r12) and
  `fixtures/finder_persona_accounts.csv` (accounts a0..a5, the old
  three-column format, so it also proves an old file still reads) put one
  row in each bank bucket; `test_bank.py`'s `EXPECTED_ROWS` names each row's
  one terminal bucket. The identity cases (C10: name write, keep,
  unverified, LinkedIn write, a LinkedIn Attio already holds, one company on
  two rows, no record id, not in Attio) are built in a tempdir by
  `test_bank._identity_rows`, shaped after the proof run's accounts;
  `test_identity_stale` edits the fake CRM after the file was made, to prove
  a stale row never overwrites Attio. The accounts file carries UUID-shaped record ids so the
  same pair also runs against live Attio read-only (every account then
  reads `stamp:no_company`, every person is new and benched).
- `fixtures/contact/` (`attio.json`, `vendors.json`, `picks.json`) holds the
  contact step's nineteen picks P1..P19, every outcome reachable. It lives
  here because `tools/finder/fixtures/` belongs to the finder package;
  `tools/finder/test_contact.py` reads it, and the offline acceptance run is
  `python3 -m tools.finder.contact --picks tools/ingest/fixtures/contact/picks.json --fixtures tools/ingest/fixtures/contact --label L --today 2026-10-05`.
  Pass `--today`: several picks are dated relative to 2026-10-05 (P8's slot
  holder was checked that day, P14 five days before, and the on-file
  verification dates decide fresh versus stale), so on another date
  they land in different buckets.
- A fixture run's `cost.total_usd` is the unit-cost estimate of the fake
  vendor calls, not money spent; nothing leaves the process.

## The ledger and the run report

The six stations plus dispatch account for every row through `ledger.py`:
`clean` (input `csv`) `-> match -> enrich -> screen -> write -> queue`, one
`Stage` each, `arrived = passed + stopped` enforced per stage. A run with
`--accounts-file` adds `stamp` after `queue`: a separate stage over the
accounts file (input `accounts`), whose rows are accounts, not people, with
ids `acct:<file position>` (the record id travels in the detail). A stop code
always comes from `reasons.py` — `clean:*` from `normalize.Dropped`,
`write:*` and `queue:*` decided in `pipeline.ledger_row` from the writer's
and queue's own outcomes. The `identity` subcommand is a separate run with
one stage of its own (`identity`, see "The identity-only run" above). **`write` does not chain off `screen`** — a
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
nothing about ICPs is compiled in), and returns campaign ids for the active
sending provider, the one stable contract. **Corrected 2026-09-16:** this
originally said "Instantly campaign ids"; that was true when written and is
stale now that Smartlead is the sending provider. The ids are whatever
`provider.get()` resolves to (Smartlead's numeric ids today). Even split
across several ids = A/B; enrollment history blocks re-entering a use case
(last token of the campaign name). Overflow is deliberate: everything routed
is pushed, the provider's own limits pace the sending. v1 is email-only.
Full wiring spec: `docs/hive-dispatch-agent.md` (Hive-side; out of scope for
edits in a gtm-hub session per the repo's ground rules).

```bash
python3 -m tools.ingest.dispatch prepare                     # segment payload, read-only
python3 -m tools.ingest.dispatch execute routing.json        # dry run
python3 -m tools.ingest.dispatch execute routing.json --apply
python3 -m tools.ingest.dispatch execute routing.json --apply --max-push 10   # pilot cap, below
python3 -m tools.ingest.preflight CAMPAIGN_ID [--routing routing.json]   # the same checks, on demand, read-only
python3 -m tools.ingest.review render routing.json          # R7: personalized emails into Attio for approval, dry
python3 -m tools.ingest.review render routing.json --apply  # writes send_vars / review_email / hook_status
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

**`--max-push N` caps THIS run's push stage, never who's routable** (decisions.md
2026-09-16 "Pilot plan"): the first N push candidates (batch-allowlist order,
else sweep order) proceed; the rest stop `dispatch:pilot_cap` with no write, so
the next run picks them up untouched. Fixtures: `python3 -m
tools.ingest.test_dispatch_cap` (kept out of the 4,700-line `test_ingest.py`).

**Pre-flight runs inside every execute**, dry run and apply alike. Campaign
checks (exists, Active/Paused, step delays, BCC, named senders, copy) and lead
checks (verified email, single first name, up to `account_state.ACCOUNT_CAP`
(4) people per company per run with distinct slices, not already in any
Instantly campaign, ICP, `{{outreach_hook}}` present when the copy uses it).
Refusal is per target: a failing campaign receives nobody, a failing lead is
held and listed under `report.preflight`, a lead Instantly already holds is
dequeued.

**A failed push compensates in the same run, never by reordering (2026-09-16).**
`_enroll_and_push` still writes the enrollment before the push (load-bearing,
`context/process/10-smartlead-migration.md` row 18); on a failed push
`execute` closes that row's `outcome` to `Paused` (closest terminal value to
"never sent") and, only if nobody else at the company was pushed this run,
restores its prior `sweep_state` — flagged `push:rolled_back` /
`push:rollback_failed` on the person's `push:failed` row, in `report.rollbacks`.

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

## Research facts and approval (R4/R7, 2026-10-05)

Spec: `context/process/16-research-driven-allocation.md` (R4 dispatch, R7
approval in Attio), as Luka confirmed it in decisions.md 2026-10-05,
"Send-time variables live on the person as one `send_vars` field" ("Yes,
build it"). Which campaign a person gets, and what it says, depends on
per-account research. **Exactly two person fields carry it, ever:**
`send_vars` and `review_email` (`schema.DESIRED`). `hook_status` is the one
approval switch; there is no `review_status`.

- **The routing file still carries the planner's facts** in two reserved
  keys skipped by `normalize_routing`: `person_vars` (`{record id:
  {variable: value}}`, e.g. `listing_name`, `listing_days`,
  `l3_first_name`) and `person_vars_expire` (`{record id: earliest
  expires_at}`, a date read as 00:00 UTC or an ISO datetime). **Only
  `review render` reads them. Dispatch never sends them.**
- **`send_vars`** (text): one JSON object, every per-pick variable plus
  `_campaign` (the campaign name, i.e. the row name, it was written for)
  and `_expires_at` (from `person_vars_expire`). Keys starting with `_` are
  never sent. A new variable needs no new field. Spec 16 R4 names the
  expiry key `_found_at` (+48 h); the routing file carries only the
  earliest `expires_at`, so the key is `_expires_at` and dispatch holds at
  `now >= _expires_at`, the same moment for a listing fact.
- **Which picks are gated.** `dispatch.uses_pick_vars`: the campaign's copy
  uses a per-pick variable (`dispatch.PICK_VARS` = the planner's
  `WALK_FACT_NAMES`: `listing_category`, `listing_name`, `listing_days`,
  `l3_first_name`). Hook-only copy ({{outreach_hook}}, no per-pick
  variable) keeps today's rule: pre-flight's `gate:hook_not_approved`, no
  second approval. Plain copy is never gated. LinkedIn picks are not
  gated (the render covers email copy only).
- **The send.** An Email pick's variables come from `send_vars_for(person,
  campaign name)`: its `send_vars` only when `_campaign` is this campaign,
  else `{}` (an older cycle's variables never ride another email).
  `lead_payload(..., send_vars=)` merges `sendable(send_vars)` into
  `custom_variables` on top of `flatten()` (its keys win a clash);
  `required_for`/`resolve_required` see them like any custom variable, and
  `cannot_go` gets them too, so a pick routed on its facts still claims its
  company slot. The `send_vars` and `review_email` fields themselves never
  ride a send.
- **The gate** (`review.push_hold`, called by dispatch for gated picks).
  The pick pushes only when its `send_vars` were written for this campaign
  and have not expired, `hook_status` is `approved`, and dispatch's own
  render of the email (from the judged campaign's `steps`, with the
  payload it is about to send) equals the stored `review_email`. Else:
  no `send_vars` for this campaign, not approved, or a different text
  stops `push:review_pending`; rejected stops `push:review_rejected`;
  expired stops `push:fact_expired`. An approval never carries over to
  text Luka did not see: a render that failed to land, a run with no
  render, copy edited at the provider, all hold.
- **Push order:** no `send_vars` for a gated pick (`push:review_pending`),
  missing variable, already enrolled, the gate, then the enrollment write.
  Counts: `held_review`, `held_fact_expired`. `dispatch.verdict` counts
  both as moved, so a day where nobody is approved yet (or every pick's
  facts went stale) never exits 1 as `PRE-FLIGHT FAILED` over an unrelated
  held lead.
- **The render** (`review.py`), for each person in `person_campaign`:
  subject + step-1 body (every enabled variant) of their one campaign,
  filled from the same `lead_payload` the push uses, read from the sending
  provider's own `campaign(cid)`.
  - Gated pick: builds `send_vars` from the routing file. Same text as the
    stored `review_email` (line endings and trailing spaces ignored) and a
    status of draft/approved/rejected: the status stands, flagged
    `review:unchanged`, and only fresher `send_vars` are written. **Else, if
    the approval Attio holds is still sendable** (`push_hold` is None on
    the stored `send_vars`), nothing is written, flagged
    `review:approval_kept`: research reruns every day and a with-days
    listing gains a day each time, so without this rule an approved
    slow-listing email would reset to draft on every run and never go out.
    It stands until `_expires_at`. Otherwise writes `send_vars`,
    `review_email` and `hook_status = draft`, flagged
    `review:reset_to_draft` when it was approved or rejected.
  - Hook-only pick: writes `review_email` when the text changed, never
    `hook_status`, so a render never resets a hook approval.
  - A variable the payload cannot fill stays visible as `{{name}}`, flagged
    `review:unfilled_variable`. Stops: `review:not_email`,
    `review:no_person`, `review:no_campaign_copy` (no such campaign, e.g. a
    what-if placeholder id, a failed read, or no step-1 copy),
    `review:not_personalized`, `review:failed` (an Attio read or write
    raised; counted nowhere else).
- **Run order in the loop:** `review render --apply` on the day's routing
  file, then `dispatch execute`. A pick drafted today goes out on a later
  run once Luka approves it in Attio, as long as its `send_vars` have not
  expired: the next render keeps the approval and the next dispatch sends
  exactly that text.
- **Until `schema apply --apply` creates the two fields**, every render
  write stops `review:failed` and every gated pick holds
  `push:review_pending`; hook and plain picks push as before.
- **Tests:** `test_person_vars` (`send_vars` reading, the merge, clash,
  expiry, campaign match, routing facts never sent) and `test_review`
  (render dry/apply, the unchanged and approval-kept rules, hook-only
  renders, the gate, a failed render never sending unseen text, the
  verdict).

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

- **Fixed 2026-10-05 — `Queue._already_queued` read only the first 500
  Campaign queue entries.** A person queued past entry 500 looked absent and
  could be posted again. It pages the entries query now, the same way
  dispatch's sweep does.
- **`Queue.enqueue(record_id)` is the one way another tool adds a person to
  the Campaign queue** (the contact step uses it). It returns `queued`,
  `already_present` or `failed` (with `queue.last_error`); a dry run reads
  membership and never POSTs. Do not post list entries by hand from another
  tool.
- **`bench = true` plus an old Verified email makes pre-flight hold a
  person.** Every bank row forces `bench = true`. A banked person whose
  Verified email is older than 30 days is held `gate:stale_verification` at
  pre-flight. The contact step re-verifies such a pick's stored address
  (vulnv only, no finder) and writes the new grade and
  `contact_checked_at`; only a pick verified within 30 days is reused as
  `contact:on_file`.
- **The name + company match is deliberately limited to finder rows without
  an email.** AMPLE/GENERIC rows, and any row with an email, still go to
  review on a name-only hit. Widening it to other sources would merge people
  on a weaker key than they were imported with.
- **`enrich:slice_no_outreach_track` flags every persona row.** The finder's
  persona CSV carries no `outreach_track`, so the slice stays unset. Expected
  noise: the slice is no longer how campaigns are chosen (the planner splits
  by persona and `Share %`).
- **The FINDER mapping's header coverage on the old `finder_sample.csv` is 14
  of 18 keys** since `persona` and `found_via` joined. `test_ingest`'s
  coverage check expects at least 0.75. A new finder column lowers it again;
  move the threshold with a comment rather than adding friendly aliases,
  which would let FINDER out-score GENERIC on foreign files.
- **Fixed (WP15 cutover) — `provider._REGISTRY` now has a `"smartlead"`
  entry** (`provider.py:178-195`, wired to `_smartlead`/`SmartleadProvider`
  alongside `"instantly"`). `SENDING_PROVIDER=smartlead` no longer raises
  `ProviderError`; `.env` sets it and every command sourcing `.env` (see
  "THE FLIP (WP15)" above) resolves to Smartlead.
- **`preflight:in_campaign` (WP15) is the provider-neutral spelling of "this
  person is already in a live campaign on this provider."** It replaces
  `in_instantly` as the code the pipeline actually emits going forward.
  `preflight:in_instantly` stays in the closed vocabulary — it is never
  removed — but only so historical run reports (anything written before the
  cutover) keep parsing; it is never emitted again after the flip. A person
  whose enrollment already carries a live campaign id for the chosen
  provider (Smartlead: `smartlead_campaign_id`; Instantly history is not
  consulted for a Smartlead push) is the one this code stops.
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

### Instantly-era gotchas, history for the `InstantlyProvider` adapter

**Added 2026-09-16.** Everything from here to "The eight sales campaigns are
ONE step, not three" below is about the Instantly API specifically, from
before the Smartlead cutover. Instantly is no longer the sending provider
and gets no writes ever again (see the State block at the top of this
file). These bullets stay because `InstantlyProvider`, `instantly_setup.py`
and `instantly_leads_cleanup.py` still exist in the codebase, and old
enrollment rows still resolve through them. Read this block as "how that
adapter behaves," not as "how mail goes out today."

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

*(End of the Instantly-era block. What follows is general Attio/pipeline
gotchas, not specific to either sending provider.)*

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
- **A LinkedIn member id keeps its case** (`/in/ACwAA...`, `/in/ACoAA...`).
  It is case-sensitive: lowercased, LinkedIn, Apify and Unipile all reject
  it. `clean_linkedin` lowercased whole URLs until 2026-10-09, and 94 of 114
  no-email L4/L3 people then failed the presence read. Public slugs still
  lowercase. Attio holds both spellings now, so every LinkedIn match or
  index goes through `linkedin_match_key` (lowercase), never the raw
  string; Attio's own `linkedin` filter already ignores case (checked live).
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
- **`schema.DESIRED` gained a `campaign_enrollments` object (WP11, 2026-09-15):**
  `smartlead_campaign_id` (text, dispatch), `smartlead_lead_id` (text, event
  ingress), `provider` (select, dispatch) — copied from
  `10-smartlead-migration.md` §3.3. Its declared options are now
  `instantly`/`smartlead`/`unipile` (HeyReach retired 2026-09-24; its old
  option stays in Attio, never deleted). Same create-only
  law as every other field here; `instantly_campaign_id`/`instantly_lead_id`
  are pre-existing and were never added to DESIRED, so they stay untouched.
  Dry `apply`/`check` verified live 2026-09-15 (3 attributes + 3 options
  missing, nothing written); the real `apply --apply` is the orchestrator's
  call, after review.

## Webhooks, event ingress and the completion sweep (WP14)

**Ingress is the Vercel proxy, not the Lambda Function URL (decision
2026-09-16 00:23).** Every Smartlead delivery enters through
`POST https://gtm-ingest.vercel.app/api/webhook?source=smartlead&k=<WEBHOOK_SECRET>`
— the same public entry point Instantly deliveries use.
The Lambda's own Function URL is blocked **ACCOUNT-WIDE**: every anonymous
POST to it returns `403 AccessDeniedException` from AWS before the function
ever runs, while a SigV4-signed call reaches it fine, which is what proved
the block is at the account level and not a resource-policy or URL-config
mistake. Lifting that block is not being pursued — the Vercel proxy is the
designed path, not a workaround waiting to be replaced. The live subscription
is Smartlead `855794`, repointed at the Vercel URL.

**1. The route.** `POST /webhook/smartlead?k=<WEBHOOK_SECRET>`, headers
`X-Smartlead-Signature: sha256=<hex>`, `X-Request-Id`, `X-Webhook-Level`. The
order of operations, and why it is that order: `?k=` first, because it is a
cheap outer gate that keeps scanners out of the crypto path for free; the raw
body bytes second — Lambda Function URLs may set `isBase64Encoded: true`, so
decode to bytes before anything else, and never `json.dumps(json.loads(body))`
first, because re-serialising changes the exact bytes the HMAC was computed
over; HMAC verification third, `hmac.new(SECRET, raw, sha256).hexdigest()`
compared with `hmac.compare_digest` against the hex after `sha256=`; `json.loads`
only after that. A bad signature is a **401**, never a 200 — Smartlead treats
4xx as a permanent failure with no retry, which is the correct outcome for a
bad signer. Any handler exception past this point is still a **200** with the
error in the body: a 500 would make the provider retry forever on a payload we
will never parse.

**2. The two hops.** Vercel's `/api/webhook` forwards the RAW bytes and the
two Smartlead headers unmodified — it invokes the Lambda directly rather than
through `callLambda`, which re-serialises and would change the bytes the HMAC
covers. The Lambda Function URL is the shorter path and the fallback if the
Vercel hop cannot deliver raw bytes for any reason.

**3. Env.** `SMARTLEAD_WEBHOOK_SECRET` and `SMARTLEAD_API_KEY` must exist in
the Lambda environment; `SLACK_WEBHOOK_URL` (below) is the third webhook-path
var. **Resolved 2026-09-15 23:51 for these three vars:** `deploy/deploy.sh`'s
`$ENVVARS` now lists all three (`SMARTLEAD_API_KEY`,
`SMARTLEAD_WEBHOOK_SECRET`, `SLACK_WEBHOOK_URL`), so `aws lambda
update-function-configuration --environment`'s whole-environment REPLACE on
every deploy no longer silently wipes a value set by hand — it now carries
forward. `SENDING_PROVIDER`'s equivalent gap (above) is **also now fixed**
(WP15 cutover, see "Things that will bite you again" above) — `$ENVVARS`
lists it too.

**Smartlead webhook auth modes** (decision 2026-09-15 23:51,
`context/process/decisions.md`; research: `context/research/smartlead-webhooks-2026-09-15.md`).
Smartlead's signing-secret source is undocumented, so
`events.verify_webhook_request` runs one of four modes below the `?k=`
URL-token gate (checked first, for every source, by the Lambda itself):

| `SMARTLEAD_WEBHOOK_SECRET` | `X-Smartlead-Signature` | Result | Flag on the delivery |
|---|---|---|---|
| set | present | HMAC-SHA256 verify; mismatch is `False` (401) | none (verified) |
| set | absent | `False` (401) | none |
| unset | absent | `True` — token-only auth | `events:token_only_auth` |
| unset | present | `True` — signature NOT checked (no secret to check it against) | `events:signature_unverified` |

A missing secret is never a 500 any more — that path is gone from
`lambda_handler.py`. Both flags are informational only (never a stop), added
to `reasons.EVENT_FLAGS['events']` so every run report shows which mode a
delivery came in under; `events:signature_unverified` is also printed
(never the signature value itself) — the first sign that Smartlead has
started signing for real, since where the secret would come from is still
undocumented on Smartlead's side.

**Slack notifier.** `SLACK_WEBHOOK_URL` (an incoming-webhook URL, from
api.slack.com/apps → Incoming Webhooks) installs `events.SLACK_NOTIFIER` at
Lambda import time (`lambda_handler.py`'s `_slack_notify`, a plain
`urllib.request` POST of `{"text": ...}`, 5s timeout, never raises, never
logs the URL). Unset — the default until Luka creates one — leaves
`SLACK_NOTIFIER` at its own `None` default, and `events.notify_slack` falls
back to the durable Attio-task follow-up exactly as before this existed.

**Reply triage (Jev, 2026-10-07).** Jev reads every reply; only positive
ones alert Luka (his words: "i dont want any negative alerts. only postive
please, the ones i need to get back to"). `apply_event` classifies each
`reply_received` ONCE through `events.REPLY_CLASSIFIER` (installed by the
Lambda when `TYPESAFE_API_KEY` is set; `deploy.sh` ships the key).
- Alert (task + Slack DM with the reply text, labelled `Jev: interested
  (0.87)`, company frozen at Engaged) = the provider's own positive
  sentiment, or Jev's probability on `interested` + `meeting_request` >= 0.5
  (`POSITIVE_ALERT_PROBABILITY`). Fail open only when Jev gave no answer at
  all (no key, down, no text). Negative, auto, question, referral and other
  replies are recorded and stay quiet. The result carries `reply_class`.
- Status writes: auto-reply (Smartlead Out Of Office / Sender Originated
  Bounce, or Jev `out_of_office` / `left_company` / `bounce_or_block` >= 0.6,
  `JEV_MIN_CONFIDENCE`) → `Contacted - no reply`; Jev positive >= 0.6 →
  `Replied - positive` / `Interested`; negative → `Replied - negative` /
  `Not interested`. Never `do_not_contact`, never over `JEV_KEEPS_STATUS`.
- Shadow test 2026-10-07: 11/11 correct on the 6 real replies from the
  first live sends plus 5 known cases (confidence 0.80-1.00, 0.5-1.8 s).
  Thresholds are not yet calibrated on a larger set of our replies.

**Who a Smartlead event is about (2026-10-08, audit finding #5).** The live
`EMAIL_REPLY` carries no `lead_email`; `sl_lead_email` is the address the
lead was enrolled under and `to_email` is whoever replied. Reading `to_email`
first dropped every reply sent from another address (Sharee Covington,
Kathleen Tandy: 2 of the first 8 replies, never in Attio, Jev or Slack).
- `smartlead.identity_emails` lists the candidates best first:
  `sl_lead_email`, `leadCorrespondence.targetLeadEmail`, `lead_email`, then
  `to_email` (never `to_email` for `LEAD_UNSUBSCRIBED`). `apply_event` tries
  them in order; a fallback match rides back as `matched_email`.
- A reply that matches nobody stops `events:unmatched_reply`, returns
  `ok: false` and posts "Reply not matched in Attio" to #alerts (addresses
  tried, campaign, the reply's words). No Slack: `events:slack_unreachable`
  plus a `follow_up`; the addresses are printed to the Lambda log either way.
  Replies on `dev-*` campaigns (finding #15) and every non-reply event stay
  a quiet `events:unknown_person`.
- Enrollment keys (finding #10): `smartlead_lead_id` from `sl_email_lead_id`;
  on sends and replies also `sending_inbox` (`sl_senders_mailbox`, else
  `from_email`) and `step_reached` (`sequence_number` as text, forward
  only). Written only onto the enrollment whose `smartlead_campaign_id` is
  the event's, and only when the value changes.
- An out-of-office (`_is_out_of_office`) leaves the enrollment `Active` and
  writes no `last_replied` / `replied_date`: since 2026-10-08 Smartlead
  resumes the lead (bug sweep 2026-10-09 #9). Any other auto-reply
  (left company, bounce/block) still closes an `Active` enrollment
  `Completed - no reply` + `ended_date`, because Smartlead still stops it.
  No company write; `account_state` derives the cooldown from `ended_date`
  and the last send.
- Fixtures with the live key set: `fixtures/smartlead/event_email_reply_live_enrolled.json`,
  `..._other_address.json`, `..._unmatched.json` (`events --selftest` #20,
  `test_smartlead`).

**4. Subscription level, and why.** Create ONE webhook at
`association_type: 'user'` — every campaign, one subscription — never 35
per-campaign ones. A per-campaign scheme is exactly what left
`campaign_completed` unsubscribed on Instantly for months
(`06-instantly-dispatch.md`) and let 10,118 rows sit at Active. Subscribe
`EMAIL_SENT`, `EMAIL_REPLY`, `EMAIL_BOUNCE`, `LEAD_UNSUBSCRIBED`,
`LEAD_CATEGORY_UPDATED`. Never subscribe `FIRST_EMAIL_SENT` — it and
`EMAIL_SENT` both fire on step 1 and would double-count `emails_sent`; the
refusal is enforced in code twice (`smartlead.SMARTLEAD_IGNORED` and
`events.SMARTLEAD_NEVER`) because a dashboard lets anyone re-add it in two
clicks. This is a one-time UI/API setup step performed by a human, not
automated by any package. Two things about it were **UNRESOLVED** by the
WP11 smoke (`tools/ingest/runs/2026-09-15-smartlead-smoke-9.json`) and are
written here as open, not as settled: the exact route (§7 Q7 — per-campaign
`POST /campaigns/{id}/webhooks` vs the global `POST /webhook/create` with
`association_type` this design assumes exists) and the source of the signing
secret (§7 Q8 — no signing secret was visible on any read-only route this
run).

**5. Retries and dedupe.** Documented two different ways on two different
Smartlead pages — 1/5/30 min × 3 on one, 1/5/15/60/360 min × 5 on another
(§7 Q9, unresolved: no real delivery outage was observed to settle it).

Review fix (2026-09-15, high): the `X-Request-Id` dedupe on the ledger alone
does **not** make a retry a no-op in production — corrected from the earlier
claim on this line. Every webhook invocation builds its own fresh `Ledger`
(`deploy/lambda_handler.py` never passes one), so `Stage.arrive(rid)` has no
prior row to collide with; a real retry (a SEPARATE Lambda invocation
minutes later) was fully re-applied, double-counting `emails_sent`/`replies`.
`handle()` now also takes a `seen_store` — durable, cross-invocation state
(`.seen()`/`.mark()`), checked before the ledger arrives the row at all. The
Lambda passes `S3SeenStore` (`deploy/lambda_handler.py`, one marker object
per delivery id under `webhook-seen/` in the same bucket everything else
already lives in); a store that raises fails open (flagged
`events:seen_store_unreachable`) rather than ever dropping a delivery.
Open issue for Luka: no S3 lifecycle rule prunes `webhook-seen/*` yet
(`deploy.sh`/bucket config is outside this package's file list) — add one
expiring markers after ~30 days so the prefix does not grow forever.
`POST /campaigns/{id}/webhooks/retrigger-failed-events {fromTime, toTime}` is
the recovery tool after a Lambda outage — worth a one-line CLI later, not
built here.

**6. The category map.** How to add a category without a deploy of code: edit
`tools/ingest/smartlead_categories.json`, keep the key equal to the exact
Smartlead UI category name (matching is case-insensitive), set the value to
one of `lead_interested` / `lead_meeting_booked` / `lead_not_interested`
(`provider.SEND_EVENTS`), redeploy the ingest Lambda directory. An unmapped
category is `events:ignored_event` — never a guess. The three shipped entries
(`Interested`, `Meeting Request`, `Not Interested`) are the documented
Smartlead defaults, not Luka's real category names — he has not created his
own categories in the Smartlead UI yet — and are pinned by
`test_smartlead.test_categories_stub`.

**7. The completion sweep.** `python3 -m tools.ingest.sweep_completed` — dry
by default, `--apply` writes. The rule: an enrollment is completed when
`outcome == 'Active'`, it has no reply, `first_sent` is set, and
`first_sent + sum(step.delay_after_days for step in campaign.steps) +
REPLY_WINDOW_DAYS(7)` is in the past. The duration comes from the campaign's
OWN steps, never a hardcoded figure, so a 1-step sales campaign (duration 0)
closes on day 7 and a 3-step podcast campaign (duration 8) closes on day 15.
It reuses `events._campaign_completed` — same outcome
(`'Completed - no reply'`), same `companies.next_sweep` and
`sweep_state = 'Cooling'` write — but review fix (2026-09-15, high): NOT the
same `ended_date` as the webhook path. `_campaign_completed` takes an
optional `ended_date`; the sweep passes its own already-derived completion
date (`judge_enrollment`'s `facts["due"]` — `first_sent + duration +
REPLY_WINDOW_DAYS`), so both `ended_date` and the 14-day cooldown it starts
are anchored on when the sequence actually ended, not on the day the sweep
happened to run. Before this fix, every row the sweep closed got
`ended_date = today` — closing the historical backlog in one run would have
pushed all 10,118 stale rows into a fresh 14-day cooldown dated today,
starving the planner's account pick over accounts that had already been
silent for months. The webhook path (a genuine real-time
`campaign_completed` event) still omits `ended_date` and gets `today`,
correctly — that IS when the sequence ended, for that path. Campaign id
resolution is also per-era now: `sweep_completed._resolve_campaigns` routes
a Smartlead id to `SmartleadProvider` and an Instantly id to
`InstantlyProvider` (`_SLUG_PROVIDER_NAME`), never one shared client for
every column. Only the two email columns have a client; a LinkedIn row
never resolves a campaign (see "LinkedIn: the engine"). Its reason
vocabulary is `sweep:*` / `close:*` in `reasons.py`. It writes a run report at
`tools/ingest/runs/<date>-<label>.json`, ledgered like every other station.
Cron wiring, documented here as reference only, never executed by this
package: run it once a day, ahead of the planner's account pick, either as
an EventBridge daily rule invoking the Lambda or as a line in the operator
session's daily loop. **Preferred: the daily-loop line** — the sweep needs
no new deploy surface, unlike the EventBridge route. The first `--apply` run
of `sweep_completed` is an orchestrator-gated action, run only after a dry
run has been read.

**8. Bounce caveat.** `EMAIL_BOUNCE`'s payload field names are still unknown
(§7 Q11 — no published sample exists and none was observed on the WP11
smoke). Only the event NAME is mapped; `email_verification = 'Invalid'` is
written off that name alone, with no field read out of the bounce payload.
Confirm against a real bounce before anyone adds a field mapping here.

**9. Review fixes, 2026-09-15 (WP14 package).** Five confirmed findings from
a review of this package, and where each one landed:

- **A missing `SMARTLEAD_WEBHOOK_SECRET` no longer 401s — superseded again,
  2026-09-15 23:51.** This bullet originally fixed the 401 by making a
  missing secret return `None` and answering it with a 500 (retried) — a
  config-problem posture, on the assumption the secret would always
  eventually be set. The 23:51 decision (§3's auth-mode table, above)
  replaces that assumption: Smartlead's signing-secret source is
  undocumented, so "no secret" is now a SUPPORTED mode
  (`events:token_only_auth` / `events:signature_unverified`), not a
  misconfiguration. `events.verify_webhook_request` returns a plain `bool`
  again (never `None`), and `lambda_handler.py`'s `if verified is None:
  return 500` branch is gone. `events.selftest`'s `verify_webhook_request`
  fixture (#16) now asserts `True` (not `None`) on a missing secret, split
  across the two secret-unset shapes; a new #16b proves
  `handle(auth_flag=...)` lands the mode on the ledger.
- **`campaign_completed`/positive replies can no longer un-block a
  `Blocked` account.** Both `events._campaign_completed` and
  `events._engage` used to `merge` `sweep_state` onto a company with no
  read of its current value first — exactly the class of bug the
  Engaged-freeze guard already handled, just unguarded for `Blocked`, the
  ONE state a human sets by hand (the DNC/off-limits escape hatch,
  `account_state.py` rule 1, highest precedence). A new
  `EventSink.company_sweep_state` reads the current value fresh right
  before either helper would otherwise overwrite it; a already-Blocked
  company's `sweep_state` write is skipped (the enrollment itself, and for
  `_engage` the task/Slack DM, still fire either way — a human should
  still see the activity). Flags `close:blocked_freeze_kept` on the sweep
  path, mirroring `close:engaged_freeze_kept`. Covered by new fixture rows
  in `events.selftest`.
- **`events:seen_store_unreachable` can now actually fire.**
  `S3SeenStore.seen()`/`.mark()` used to swallow every exception
  themselves (`except Exception: return False` / `except: pass`), so
  `events.handle`'s own try/except around each call — the ONE place that
  turns a store failure into that flag — never saw one to catch; an S3
  outage read as an ordinary cache miss every time, silently reopening
  the exact double-apply risk the flag exists to surface. `seen()` now
  lets any real `ClientError` propagate and only swallows the one case
  that is NOT a failure — `head_object` returning 404, meaning this id
  has genuinely never been marked; `mark()` no longer swallows at all.
- **`webhook.ts`'s empty-body trap.** `export const config = { api: {
  bodyParser: false } }` is a Next.js pages-router knob this Vite +
  `@vercel/node` stack (no `next` dependency, `vercel.json`'s `framework:
  null`) never reads — it was always a no-op, not the safety property the
  file's comment used to claim. `@vercel/node`'s own `addHelpers` drains
  the stream unconditionally before the handler runs and replays it via
  an internal shim (which is what actually makes `readRawBody` work at
  all) — but that replay is undocumented runtime behaviour, not a
  contract this code should lean on blindly. A new `declaredBodyLength`
  reads `Content-Length` straight off the wire, independent of anything
  the runtime did to the stream; a non-zero declared length with zero
  bytes actually read is now caught and answered the same
  `raw_body_unavailable` 400 the null-read case already used, instead of
  silently treated as a legitimate empty body (a smartlead HMAC over
  `b""` that would 401 forever, or a silent `{}` forwarded to
  instantly behind a 200 that hides the loss).
- **A reply with no sentiment no longer sticks an enrollment at Active
  forever.** `sweep_completed.judge_enrollment`'s `sweep:replied` guard
  used to stop EVERY row with a `replied_date`, a `replies` count, or an
  engaged `interest_status` — but sentiment only ever rides on a SEPARATE
  `LEAD_CATEGORY_UPDATED` event Smartlead does not always send (§6; Luka
  has not created his own categories yet, so an un-sentimented reply is
  the COMMON case). A plain reply left the enrollment `Active` (the
  webhook path never sets a terminal outcome without sentiment) with
  nothing left to ever close it — breaking `context/process/e2e-tests.md`
  §7's "every enrollment row leaves Active for a terminal outcome within
  10 days of first send". The guard now checks only `interest_status in
  account_state.ENGAGED_INTEREST` — a genuinely POSITIVE reply
  (decisions.md: "Positive reply freezes the account") — so a neutral or
  negative reply still runs its course and closes on schedule, same as a
  plain no-reply row. **Open issue for Luka:** the terminal outcome for
  such a row still reads `"Completed - no reply"` even though a reply did
  happen — a technically inaccurate label. A distinct outcome value (e.g.
  "Completed - no interest") would need a new Attio select option, which
  is a schema change (`schema.py apply`, create-only) outside a review
  fix's scope — flagged here, not guessed at.

**`enrollment_repair.py` — closing the 2026-09-15 cohort's 55 dead
Instantly enrollments (audit + dry plan only; `--apply` never run).**
`Dispatcher._enroll_and_push` writes the `campaign_enrollments` row BEFORE
`provider.add_lead(...)` — so the 09-15 whole-loop push, which Instantly
403'd on every one of 55 leads (`tools/ingest/runs/2026-09-15-cohort-go.json`,
lead-limit reached), left 55 rows at `outcome=Active` with a real
`instantly_campaign_id` and no send behind them, and 22 of the 25 pinned
cohort accounts (`tools/planner/runs/2026-09-15-cohort.txt`) reading `In
sequence` in the planner as a result.
`python3 -m tools.ingest.enrollment_repair --cohort <path> --failed-run
<dispatch report> --label <x>` (dry by default; `--selftest` for fixtures)
plans closing every one of the 55 to `outcome = "Never sent"` — a real
select option the orchestrator added via `schema.py apply` alongside this
module, not an invented one; never `"Paused"`, which `screen.py` treats the
same as `Active` (still in-campaign) — and releasing the 22 real accounts
(`sweep_state = Available`, `next_sweep` cleared). **Load-bearing caveat,
proven by simulating the exact planned writes against real fetched data,
not asserted:** this write does NOT and cannot flip `tools/planner/
accounts.py`'s live gate before 2026-09-22. `account_state.account_view`
computes `In sequence` from the RECENCY of `enrolled_date`/`first_sent`/
`replied_date`/`last_contacted` — never from `outcome`, and it reads the
company's stored `sweep_state` only to detect `Blocked`. The write is
correct bookkeeping (matches the precedent `events._campaign_completed`/
`_engage` already set) and makes a second run of this tool a true no-op,
but the accounts stay computed `In sequence` until `enrolled_date`
(2026-09-15) ages past the 7-day `REPLY_WINDOW_DAYS` regardless — touching
`enrolled_date` itself would fix the live gate but is a different, riskier
write (the field `01-crm-schema.md` calls "the memory screening trusts")
and is outside this module's authorized write set. Also worth knowing:
6 of the 22 real accounts already carried a STALE `sweep_state=Available`
on the company record (pre-existing, unrelated to this incident) even
though their computed state was `In sequence` — the module's idempotency
check keys off whether an account has a FRESH close this run, never off
the stored field alone, precisely so a stale value never wrongly skips a
real release.

**2026-09-16 update — the caveat above is fixed, not just documented.**
`account_state.account_view` now filters out any enrollment whose
`outcome == 'Never sent'` (`NEVER_SENT_OUTCOME`) before computing
activity/recency, active-person, or interest_status at all — such a row
contributes no In sequence, no Engaged, no Cooling, no last-touch, exactly
as if it did not exist; the account's state falls through to its other
enrollments or reads Available. This is a narrow, deliberate exception to
"outcome never confirms activity" (module docstring): `Never sent` only
ever *discards* a row, it never *keeps one alive* that recency would
otherwise drop, so the `test_account_state_stale_active_is_not_in_sequence`
regression still holds untouched. `tools/planner/accounts.py` calls
`account_state.account_view` directly (no duplicated state logic there),
so `accounts:not_available` picks up the fix for free. Proven live: after
the orchestrator's `enrollment_repair --apply` landed on the pinned cohort
(confirmed by two independent read-only checks —
`tools/ingest/runs/2026-09-15-enrollment-repair-cohort-recheck.json` and
`-dry-2.json`, both finding all 55 enrollments already
`outcome='Never sent'`), a planner dry run on the same cohort
(`tools/planner/runs/2026-09-15-cohort-after-repair.json`, `--label
cohort-after-repair`) read the accounts stage as `arrived 25 / passed 25 /
stopped 0` — the 22 previously-stuck accounts now compute Available/other,
no 2026-09-22 wait needed. Tests: `test_account_state_never_sent_is_ignored`
in `test_account_state.py`.
Separately checked and left alone (out of this fix's allowed files):
`tools/planner/fill.py`'s `tried_use_cases` reads EVERY enrollment
matching a person, `Never sent` included, to decide which use-case tokens
they've "already tried" (consumed by `route.py`'s
`r.use_case not in pick.tried_use_cases` gate) — a person whose only
attempt at a use case closed `Never sent` would still read as having tried
it and never get routed there again, even though nothing was ever sent.
Not fixed here (fill.py is not in this work package's file list); flagged
for whoever owns fill.py next. `screen.py`'s own enrollment index already
excludes it correctly — it queries only `outcome in ("Active", "Paused")`,
so a `Never sent` row is never fetched into that blocking index at all.

## Fast reply (2026-10-08)

Luka's ask: every lead conversation lives in one Slack thread, and a lead
gets an answer within 5 minutes. Design: `context/flowcharts.html` tab 11;
decision: `context/process/decisions.md` 2026-10-08. **Deployed to DEV
only.** Prod is unchanged until `REPLY_AGENT_FUNCTION` is set on `gtm-ingest`.

**Flow.** Webhook → `events.apply_event` → (Jev) → `events.REPLY_HANDOFF`
(installed by `lambda_handler.py` when `REPLY_AGENT_FUNCTION` is set: an
async `lambda.invoke`) → `deploy/reply_handler.py` → `reply_agent.Agent`.
- Every `reply_received` from a resolved person is handed off, with ids,
  Smartlead ids (`stats_id`, `reply_message.message_id`, `sl_email_lead_id`,
  `app_url`), the reply, Jev's answer, `is_positive` (the SAME rule as
  today's alert, `_is_engagement`), `is_auto_reply`, and `needs_reply` =
  positive OR a Jev `question` (top answer `question`, or its probability
  >= 0.5; never an auto-reply; Luka 2026-10-08). The result carries
  `reply_handoff: true/false` (absent when the hook is not installed).
  **Questions are positive** (Luka 2026-10-09, Bill Sisson "Please send me
  info on who you are?": "all these questions are all positive!"): a Jev
  question is `is_positive` everywhere (`_is_engagement`): Attio task,
  Engaged freeze, "Replied - positive" status. The hand-off also carries
  `is_question` (positive only because of the question), which keeps the
  agent's turn DRAFT-ONLY (gate "question: needs your call"); category 5.
- Hook installed: `_engage` posts no Slack DM for replies (the agent owns
  Slack); the Attio task and the Engaged freeze still happen. A failed
  hand-off (hook raised or answered False) falls back to the DM.
- **No failure is silent** (2026-10-09). Failed hand-off: flag
  `events:reply_handoff_failed`; a non-positive human reply gets "⚠️ Reply ·
  fast reply never got it" (no task); auto/empty stay silent. A reply webhook
  that raises answers 200 + "⚠️ Reply ingest failed for <lead> (<campaign>):
  <reason>" (`events.short_reason`: no links, keys or reply words). The agent
  Lambda's `CrashGuard`: an escaped exception, a crashed turn/Send, or 20 s
  before the 300 s limit -> "⚠️ Fast reply crashed for <lead>: <reason>" (lead's
  thread, else top-level). `reply_agent health --env prod|dev` (read-only):
  last fastreply log, open drafts, 24 h errors (`logs:FilterLogEvents`, own group).
- **Their words only** (Luka 2026-10-09: "dont include trimmings of their
  email signature" / "i just want to know what text they wrote and sent").
  `reply_text.reply_body(text, first, last)` (stdlib, shared by events and
  the agent; `html_to_text` lives there too) cuts at the first quoted-history
  line ("On ... wrote:", "From:", "-----Original", ">"), "Sent from my",
  "--"/"__", a disclaimer (NOTE TO RECIPIENT, CONFIDENTIAL, "This email and
  any attachments"), a phone/Ph/Tel/Fax/Cell line, a bare email/URL line, or
  a short signature line with their name ("W.L. Sisson <><"); a sign-off
  line (Thanks, Best, Regards, ...) is kept, the rest goes. Never empty.
  Used for: the text Jev classifies (Bill read question 0.42 whole, 0.95
  trimmed), the alert parent, "*Name replied:*", the compact threads, the
  referral card quote, the Attio task, the sheet's G. The model still reads
  the full Smartlead thread. `python3 -m tools.ingest.reply_agent
  rebuild-parents --env prod|dev [--days 7] [--apply]` (Lambda kind
  `rebuild_parents`, dry by default, idempotent) redraws recent alert
  parents whose quote still carries a signature, footer kept (`_set_status`
  now keeps `status` on the thread state; older threads derive it).
- Agent: no thread + `needs_reply` → opens the thread (parent = today's
  alert via `events.slack_alert_blocks`, header "🚨 Positive email reply"
  for every opened thread, questions included, + a "Fast reply: <status>"
  footer it keeps updated); no thread + neither → the objection path below
  (never silent for a human reply); thread exists → posts
  "*Name replied:*" + quote; auto-replies stop there. An empty reply (no
  visible text, no attachment; Naresha Wallace, 2026-10-08) is an
  auto-reply: ingest hands it off with `is_positive`/`needs_reply` false and
  no Attio task (flag `events:empty_reply`; the old fail-open alert stays
  only when the hook is not installed), and the agent posts nothing, calls
  no model, writes no category, and logs one sheet row (Type "empty
  reply", How "no reply needed"). Then one OpenRouter
  call (structured output, `reasoning.effort high`, 150 s) with the static
  pack `context/reply-agent/` (nairon, luka, strategy, voice, the lane's
  playbook, assets) + the CRM record + the whole Smartlead thread (sorted
  by time; queued SENT items have `time: null` and sort last).
- Auto-send only when ALL hold: the reply that triggered this turn is
  positive (a question, or any non-positive reply in a thread, is
  draft-only: gate reason `question: needs your call`), intent
  `yes`/`later`, model `auto_send_ok`,
  the lane's next step is configured (its calendar link, or for a sales
  lead who wants the video, `tour_video_url`), fewer
  than `REPLY_MAX_AUTO_SENDS` auto-sends in the thread, `REPLY_AUTOSEND=on`,
  and `text_guards` pass (no dash, no placeholder, no link that is not an
  asset, the asset link present for `yes`, ≤1,600 chars, no sign-off the
  model wrote itself: "model wrote a sign-off"), nothing of ours
  still queued, and no reply of ours after theirs. Otherwise a draft with
  Send (`fastreply_send`, value = draft id, confirm dialog) + Open in
  Smartlead, headed "📝 Draft, needs your OK · <intent> · <the model's
  reason>" (the gate list goes only to the sheet's Notes). Any failure
  posts "Couldn't draft: reason" in the thread.
- **One open draft per thread** (Luka 2026-10-08, after Sam's thread kept
  a stale draft live next to a sent one). The thread state holds
  `open_drafts` and `last_draft_at`. A new draft, an auto-send or a
  Send-button send supersedes every older open draft: its Slack message
  is deleted with `chat.delete` (Luka: "if there are two emails from the
  lead (rare) then delete your draft above"; the bot's own message,
  `chat:write` covers it), the record is kept with status `superseded`
  and `deleted: true`, and its sheet row gets column J only ("replaced by
  newer draft" / "replaced by newer reply"). If the delete is refused, the
  message is greyed out instead: buttons gone, header "↓ Replaced by a
  newer draft" (or "↓ Replaced: a newer reply was sent"), text kept. A
  Send click on a superseded draft, on one not in `open_drafts`, or on one
  created before the thread's last send or newest draft sends nothing and
  posts nothing; a still-visible one is updated to "Already replaced — use
  the newest draft" (no ephemeral messages: the bot has no scope for
  them). The last check covers drafts made before this rule existed.
- Calendar (Luka 2026-10-08, `cal.py`). Every lane's next step is a call
  on its own Cal.com event (`context/reply-agent/assets.json` ->
  `calendars`): sales = team `nairon-ai` / `nairon-demo-call`; podcast,
  mentorship, content = Luka's own `luka-eric-vuqogn` / `podcast-guest-call`,
  `mentor-call`, `content-advice-call`. **The model writes only 1-3
  opening lines** (no sign-off, no times, no links except the sales tour
  video) and sets `offer_times`; code then appends the availability block
  and "Best,\nLuka":

      Would any of these times work for you?
      Fri Oct 9, 8:30-10am ET
      Mon Oct 12, 8:30-10am or 11:30am-3pm ET

      If not, grab any time here: <the lane's link>

      Or if you'd rather send me your calendar link, I'm happy to book whenever works best for you.

  Source: `GET https://api.cal.com/v2/slots?{teamSlug|username}&
  eventTypeSlug&start&end&timeZone=America/New_York&format=range`, header
  `cal-api-version: 2024-09-04`, no key. Ranges that touch are merged; next
  10 days, nothing sooner than now + 20 h, up to 3 days, up to 2 ranges a
  day. A failed or empty fetch logs `kind=calendar` and the block becomes
  the link + the hospitable line; it never fails the reply. What we offered
  is kept on the thread state (`offered`). Guards: a clock time in the
  model's own lines drafts ("a time in the model's own lines").
- Booking (`REPLY_AUTOBOOK`, dev `on`, prod default `off`). The model also
  returns `booking.kind` for their latest reply. With autobook on and a
  calendar for the lane:
  - `offered_range_time` / `new_time_with_tz`: code re-checks the time is
    free, then `POST https://api.cal.com/v2/bookings` (header
    `cal-api-version: 2024-08-13`, no auth; `username` for Luka's events,
    `teamSlug` for the team one; attendee in their zone). Success is a 2xx
    AND `data.status == "accepted"`, then "📅 Booked …" in the thread, the
    uid kept on the thread, and the confirmation ("Booked, the invite is on
    its way for Mon Oct 12, 9am ET") auto-sends. Inside an open range but
    taken (409, "already has booking"): fresh times, auto-sent ("That time just got
    taken"); any other refusal drafts (below).
    A transport error: a draft and a warning, never a confirmation.
  - **Fixes (2026-10-09).** Only a positive, non-question reply books on its
    own; a question or non-positive reply naming a time is a Book it draft.
    Free = inside any `/v2/slots` range at any minute (12:15 books); outside
    them, or a day with no slots, drafts that day's ranges (else the next days).
    First `cal.Cal.bookings_for(email)` (read-only, `CAL_API_KEY`; the filter is case-sensitive,
    so as given + lower-cased): an upcoming booking drafts, a failed check holds; Book it re-checks.
  - **Booking-sends (2026-10-09, audit).** Send stays instant (Luka).
    - The model's read decides too: intent not `yes`, `auto_send_ok` false, or a clock time in its
      lines = a Book it draft, never an auto-booking. The confirmation is its lines + "Booked, the
      invite is on its way for …" (`Thanks Dana.` only when it wrote none), like a Book it draft.
      A Book it draft keeps the model's lines only for a `yes` or `question` read; `later`,
      `objection` or `other` opens `Thanks Dana.` (review 2026-10-09: "I'll reach back out on the
      19th." sat above "Booked…", and Luka can only tap Book it).
    - A colleague names the time: Book it books THEM as the attendee, the lead in Cal.com `guests`
      (2024-08-13 body); both addresses are checked for an existing booking first.
    - "That time just got taken" only on a 409 or Cal.com's "already has booking at this time"
      (`cal.is_taken`; Cal.com answers 400 with that message). Anything else (out of bounds,
      pending) is a draft + ⚠️: "Sorry, <time> doesn't work for me." + that day's other times with
      the refused slot cut, else the next days without it (`_other_times_draft(exclude=)`; review
      2026-10-09: it used to keep the model's "Monday works great" over a block offering the
      refused time again). The fresh times leave out the refused slot (`cal.without`).
    - Stale times at Send (`stale_times`): a draft's first offered range starting before now +
      2 h, or a Book it time already PAST (review 2026-10-09, "when i send send, it sends
      instantly": "can we do 11 today?" at 8:30 books; Cal.com's own minimum notice decides,
      its refusal is a ⚠️ with nothing sent). Send re-fetches `/v2/slots` and replaces ONLY the
      code-built block (found by `cal.block_text` of the stored labels; the model's lines never
      change); the "Sent" message shows the exact text + "🔄 … fresh times at Send". A past Book
      it time, ranges written into a sentence, or a failed/empty fetch: refused "⚠️ Times went
      stale, redraft", the draft stays pending. The digest marks such drafts "⚠️ times went stale".
    - Shown ranges (`cal.tidy`): starts rounded up to :00/:30 ("8:40-10am" → "9-10am"), and
      nothing before 8am in the lead's zone (`cal.lead_zone`: person `primary_location`, else
      company, state → `tools/linkedin/timezones.py`; else ET). Labels stay ET. Both deploy zips
      ship `linkedin/timezones.py`; without it every lead reads ET.
  - `offered_day_no_time`: asks which time, with that day's ranges.
  - `new_time_no_tz`: a draft with a **Book it** button (`fastreply_book`,
    read as ET); the click books first and sends only when accepted.
  - `their_calendar_link`, `cancel_or_reschedule`: a draft for Luka.
  Autobook off: any named time drafts "booking a time needs Luka".
  `/v2/slots` can show a just-booked slot for about a minute, so the
  booking POST's own answer decides. `cal.Cal.cancel(uid)` exists for ops
  and tests only.
- **One sign-off** (send hygiene, 2026-10-09). `strip_signoff` cuts any
  sign-off the model wrote anyway before `compose` adds "Best,\nLuka": a last
  line "Luka" / "Luka Eric" (a "-", "–" or "—" before it allowed) plus the
  short closing line above it ("Talk soon,", "Best regards", "Thank you,", or
  any line of up to 4 words ending in a comma), "Best, Luka" on one line, or a
  known closing left last with its comma ("Best regards,"). The chase's
  `finish_text` uses the same rule. `text_guards(..., model_text=)` adds
  "model wrote a sign-off" when the model's own lines had one, so that
  auto-send becomes a draft (normal turn, objection / other, chase touch).
  Sample of 11 real Opus 5.5 turns on 2026-10-09: none signed off, even when
  the lead asked it to. Live on dev 2026-10-09 (lukaeric+sh1, campaign 4102456): a yes
  whose real model text was given "Talk soon,\nLuka Eric" drafted with the one gate
  reason "model wrote a sign-off"; Send delivered one "Best,\nLuka" (read in
  the test inbox).
- The reply sheet (Luka 2026-10-08, "a simple google sheet with all the
  replies and responses from us"): spreadsheet
  `1lmqrTyC8lY5zuK_Le3rF7MsioZdEZ6jtYEtHe_fH8fU`, tab `REPLY_SHEET_TAB`
  ("Replies" = prod, "Dev tests" = dev), columns A-O: Date (ET) · Lead ·
  Company · Email · Campaign · Lane · Their reply (their words only, ≤600) · Type
  (model intent, else Jev: out of office / left company / bounce / not
  interested / referral / other) · Our response ("DRAFT: " prefix for a
  draft) · How (auto (scheduled) / draft waiting / no reply needed / failed:
  …) · Sent at (ET) · Minutes to reply · Slack thread
  (`https://naironai.slack.com/archives/<channel>/p<ts without the dot>`) ·
  Status · Notes (follow-up date, gate reasons). One row per reply the agent
  receives, quiet and auto-replies included, never a duplicate:
  `values.append` on `'<tab>'!A:O`, RAW, INSERT_ROWS, Status sent as null
  (skipped). **Column N, Status, is Luka's dropdown: nothing here ever
  writes it.** The row number (from `updates.updatedRange`) is stored on the
  draft (a replay or a redraft adds no row: its draft gets the lead's
  existing row, below), and a Send-button send updates only `I<row>:L<row>` (sent text,
  "sent by <user> via Slack", sent at, minutes). Auth: stdlib OAuth refresh
  as crm@naironai.com (`grant_type=refresh_token` at
  `https://oauth2.googleapis.com/token`), the access token cached per warm
  Lambda until a minute before expiry. Off unless `REPLY_SHEET_ID`,
  `REPLY_SHEET_TAB` and the three `GSHEETS_*` values are set. A failure
  logs `kind=sheet_failed` (`invalid_grant` = Luka must re-consent the
  crm@ token) and never blocks a reply.
- Timing (Luka 2026-10-08, "we need to wait minimum 3 mins"): an auto-send
  carries `scheduled_time = max(their reply + REPLY_SEND_DELAY_SECONDS
  (180), now + 30 s)` and is posted as "Scheduled · goes out ~<time> (N min
  after their reply)". Smartlead's queue adds ~0-90 s, so it lands 3-4.5
  min after their reply. A second reply inside that window drafts, because
  our first answer is still queued (SENT with `time: null`). The Send
  button sends now (no `scheduled_time`; Luka 2026-10-09: "when i send
  send, it sends instantly": never schedule it to the lead's morning).
- Send: Slack → `tools/web-uploader/api/slack-action.ts` (signature checked
  with `SLACK_SIGNING_SECRET`, 5-minute window) → async invoke
  `{kind: "slack_action"}` → `handle_action`: draft `pending→sending→sent`
  (a double tap is a no-op), send now, draft message updated to "Sent by
  <user> at <time>", the sent text posted in the thread.
- Speed to lead (Luka 2026-10-09): the message showing our sent text gets a
  context line, "⏱ Speed to lead: ~3m 05s · auto-reply" (their reply → the
  `scheduled_time`, "~" for Smartlead's 0-90 s queue; booking confirmations
  and "That time just got taken" included) or "19h 20m · sent by luka"
  (their reply → the moment Send succeeded). `<1 h Xm YYs`, `<48 h Xh YYm`,
  else `Xd Yh`. No line for a follow-up on a promised date (draft `followup`
  or the thread's `follow_up.draft_id`) or referral campaign sends. Each
  send appends `{at, seconds, by}` to the thread state's `speed_to_lead`;
  the sheet's L is `round(seconds / 60)` of the same number
  (`speed_seconds`); a Send keeps the sent message's ts as `sent_message_ts`.
- Status reactions (Luka 2026-10-09): one bot reaction per parent (alert, compact, referral `card.parent_ts` or old `card.ts`): ✅ answered / queued, 🟠 open draft, unanswered reply or card awaiting a click, ⚪ closed after a second no, nothing pending or sent, skipped / stale.
  Pure mappings `status_reaction(state)` / `referral_reaction(rec)`, synced from `_set_status` (not mid-turn) and referral post / Approve / Skip: add new, remove old, name kept as `reaction` (same = no call).
  Needs `reactions:write` (granted 2026-10-09); any refusal logs `kind=reaction_failed`, never blocks a reply.
  Backfill: `python3 -m tools.ingest.reply_agent reactions --env prod|dev [--apply]` (Lambda kind `reactions`, dry by default, idempotent; run dev 16 / prod 7, 2026-10-09).

**Smartlead lead categories (Luka 2026-10-08: an out-of-office is not a
reply; he wants unique POSITIVE replies).** Smartlead's raw reply count
cannot change, but its interested/positive filters read lead categories,
which nobody set. With `SMARTLEAD_CATEGORY_WRITES=on` the agent sets one
after every reply it receives (quiet ones included):
- From the model's intent when it ran, else Jev (confidence >= 0.6):
  yes/later → 1 Interested; a time they named that we did not book (draft,
  Book it pending, slot taken) → 1; **2 Meeting Request only when Cal.com
  accepted a booking** (the same moment Attio reads "Meeting booked"), and
  a successful Book it click upgrades the lead to 2; question/objection → 5 Information Request (an objection Jev
  reads as not interested → 3); Jev only: left company / wrong person /
  referral → 7, not interested / unsubscribe → 3, bounce → 9. **Out of
  office gets no category** (2026-10-08): Smartlead's autoReactivateOOO
  restarts those leads itself (commit 60d6cf9). Objection-path replies (hard
  no, soft no, objection) → 3.
  **4 (Do Not Contact) is never written by code** (`set_category` refuses it).
- Read first (`GET /leads/?email=` → `lead_campaign_data[].lead_category_id`),
  write only when it is empty or the one we wrote last
  (`reply-categories/<email>.json` under the state prefix): a category a
  human set stands. Ours never downgrades: a later auto-reply (6, 7, 9)
  keeps a person's reading (1, 2, 3, 5), and a plain yes keeps Meeting
  Request. Write: `POST /campaigns/{cid}/leads/{lead_id}/category`
  `{"category_id": N, "pause_lead": false}` → `{"ok": true}` (falsified by
  hand on dev lead lukaeric+t6, 2026-10-08: read back 7). A failure logs
  `kind=category_failed` and never blocks the reply.
- **Smartlead's own AI writes Out Of Office (6)** (Luka 2026-10-09, "turn
  it on"; set 2026-10-10, `runs/2026-10-10-smartlead-ooo-categorise.json`).
  The switch is `ai_categorisation_options: [6]` on `POST
  /campaigns/{id}/settings` (read back `[{"id": 6, "label": "Out Of
  Office"}]`, `smartlead.OOO_CATEGORY_ID`, in `build_smartlead_config` for
  every new campaign). NOT `autoCategorizeOOO`: Smartlead 400s it beside
  `autoReactivateOOO` ("mutually exclusive"), and `autoReactivateOOO` only
  restarts a lead whose reply carries category 6; with the list empty, 17
  production OOO replies on 10-08/09 ended COMPLETED, uncategorised. A
  settings write leaves the campaign status alone (15 read back). Ours never
  overwrites a 6 ("kept: set by someone else"), and its
  `LEAD_CATEGORY_UPDATED` echo is unmapped: `events:ignored_event`, no DM,
  no Attio write, no hand-off (selftests in both modules).
- Smartlead echoes a category change as `LEAD_CATEGORY_UPDATED` (webhook
  855794 subscribes it; none had arrived ~5 min after the hand-test).
  While `REPLY_HANDOFF` is installed, `events.apply_event` records an
  Interested / Meeting Request / Not Interested echo quietly: status values
  written, no Attio task, no Slack alert, no company write, flag
  `events:category_quiet`. Without the hook it behaves as before.
- The first 8 prod replies (Replies tab, Oct 6-7): `python3 -m
  tools.ingest.reply_agent backfill-categories` (dry: one GET each, prints
  now → target) / `--apply` (one async invoke of `gtm-reply-agent` per lead,
  kind `category`, same empty-or-ours rule). Greg, Clint → 1; Sharee,
  Jonathan, April, Adriane → 7; Jody, Kathleen → 6. Dry run 2026-10-08: all
  8 empty, all 8 would be written. NOT run.

**Objections (Luka 2026-10-08: "turn neutral/light objections/not
interested into conversations, at least 25% of the time").** A human
non-positive reply with no thread (not an auto-reply, not empty, not a
referral / left-company / out-of-office / bounce, not a "talk to my
colleague <address>") gets one model call with the context pack and
`OBJECTION_INSTRUCTIONS` / `OBJECTION_SCHEMA` (kind, reason, timing,
reply_text). Kinds:
- `hard_no` (hostile, rude, a flat no): quiet, never answered; sheet Type
  "hard no", Notes "consider DNC"; category 3. An explicit stop request is
  an opt-out instead (below): DNC is automated for that only.
- `soft_no` / `objection`: a compact thread in #alerts, no siren: a 2-line
  parent ("🟡 Soft no · Name (Company) · campaign" or "🟡 Objection:
  <reason> · …" + "Draft in thread ↓"), their reply, and a DRAFT with Send
  (gate "objection: draft only"; "no off-ramp line" flags a draft without
  "I won't keep emailing"); sheet Type "soft no" / "objection: <reason>";
  category 3. The draft answers the reason only from the lane playbook's
  Objections section; sales may offer the tour video.
- `question` (Luka 2026-10-09: "who are you?", "send me info", "what is
  this?"): the normal reply flow, exactly like a positive question: the 🚨
  thread, a draft from the lane playbook, draft-only (`objection_read:
  question` in the log). The podcast playbook answers "who is Luka / send me
  info" with one or two lines + `podcast_info_url`
  (https://naironai.com/podcast/guest, a top-level asset so the guards allow
  it; the model sees it as "Info page").
- Named links (Luka 2026-10-09, `LANE_LINKS`): top-level assets `demo_url`,
  `faq_url`, `security_url`, `trust_center_url`, `about_url`,
  `voice_agent_url` (sales) and `academy_url` (podcast, mentorship, content),
  listed per lane under "Named links" in the user message; the playbook maps
  question to link; `cal.asset_links` allows them. Never the homepage or the
  Carroll / Hyro case study; link a page, never restate it (nairon.md).
- `other` (not a no, not a question: "Thanks!", "ok"): a compact thread
  with a DRAFT too (Luka 2026-10-09: "it should have been responded to"):
  "🟢 Reply · Name (Company) · campaign" + "Draft in thread ↓", their words,
  a draft (gate "reply: draft only", no off-ramp needed); thread kind
  `reply` (no one-no rule); sheet Type "other", no category 3.
- Never answered: `hard_no`, auto-replies, empty replies.
- One objection reply per thread, ever: a second non-positive human reply in
  that thread is a quiet hard stop (no model call; Type "hard no (second
  no)"). A positive reply or a question is answered as usual.
- Re-engagement: when the objection draft was SENT and the lead replies again
  (not an auto-reply, not a second no), the new row's Notes say "re-engaged
  after objection reply" and the original row's Notes get "re-engaged".
  `python3 -m tools.ingest.reply_agent objection-stats --env prod|dev`
  (Lambda kind `objection_stats`, reads the thread states): drafted / sent /
  re-engaged / closed / rate (goal 25%).
- Live check, 2026-10-08 (read-only): John (john@hifipm.com, campaign
  4086413, "No thanks, not interested right now.") reads soft_no, timing,
  draft "John, totally get it… When would be a better time for me to check
  back? Either way, I won't keep emailing.", guards clean, $0.03.
- **Silent paths (2026-10-09).** A colleague address counts only in their words (`reply_body`), never a signature. A human referral with no card (no address, other domain, personal lane, referrals off) falls back to the objection call + `REFERRAL_FALLBACK_EXTRA`: 🟢 thread, draft asking for the intro or the email (personal-lane note kept). Objection-model failure: top-level "couldn't draft" (`objection_failed`). `lane_of("referral/...")` = sales.
- **Generic-inbox referrals are ignored (Luka 2026-10-09, Daisey Alvarez: "CONTACT THE NEW POINT OF CONTACT ... CALL 214.265.7227 OR INFO@MAYFAIRMGT.COM").** A referral that points ONLY to a shared or role mailbox (`referrals.ROLE_MAILBOXES`, any domain) or a phone number, naming no person (`referrals.generic_only` over the extraction; a person's name, a personal address, or a personal address in their words the model missed all count as a person), automated or human: no Slack, no draft, no reaction, action `referral_ignored`; one sheet row (Type "referral (generic inbox)", How "ignored", Notes the addresses then phones); category 7; no Attio write of ours (lead lists skipped). An out-of-office (return date, stand-in, Jev out_of_office) is never this. With referrals off the extraction still runs, only when their words hold an address, a phone or a wrong-person line. A named person without an address still gets the 🟢 draft; a personal address the card. A thread state marked `ignored: {at}` reads ⚪ (`status_reaction`) until they write again.
- **Wrong-person replies are a person, not an auto-reply (Luka 2026-10-09, Jaazyel Benzant: "Good afternoon Luke I do not work at that property I think you have me confused"; "we need to take advantage of these!").** Ingest marks Jev `left_company` >= 0.6 auto; the agent re-reads only that case (`_human_reread`): their words look like a person's (`looks_human`: a greeting / first person / a wrong-person line, and nothing `looks_automated` flags: "automatic reply", "out of office", "no longer ... as of", "not monitored", an all-caps notice) AND the extraction (now also `automated`, `wrong_person_human`) says `automated: false`. Then the whole turn treats it as a person. A wrong-person human naming no one opens the normal 🚨 thread with a DRAFT (never auto-sent; `WRONG_PERSON_EXTRA`: thank, sorry for the mix-up, then sales asks who handles leasing there and their name or email, other lanes a better fit only if natural); sheet Type "wrong person", category 7. Their words alone (`wrong_person_words`) add the same hint in an existing thread and on a `replay --draft-only`. Naming a person or a personal address: the referral path; a generic inbox only: ignored.
- Objection thread: a reply naming a time (`timing_answer`: "Q1", "January", "next year"; not with stop/never) is the normal turn + `TIMING_ANSWER_EXTRA` (later, follow-up date, draft), not the second-no stop.
- Colleague / CC'd writer: hand-off `reply_from {email, name}` + `reply_cc` (`replyReceivedFrom`/`to_email`, `to_name`, `cc_emails`; inbox check: Graph `ccRecipients`). The agent prefers Smartlead's REPLY `from`/`cc` (verified live), tells the model whom to greet (`WRITER_EXTRA`); `_send` cc = REPLY_CC first, then writer + their cc (not the lead or its +tag base, not our mailbox domain; max 5; on the draft for Send).

**Unsubscribe is systematic (Luka 2026-10-09; replaces "never automate DNC" for explicit opt-outs only).**
Before any other path, a human reply's words (`their_words`) go through `opt_out_words` (stop on its own line, unsubscribe, remove me, take me off, do not / don't contact or email, no more emails, opt out; never "stop by"); a hit asks the objection model too (`opt_out` in `OBJECTION_SCHEMA`; the objection path's own call can raise it alone).
- **Nothing in Slack** (Luka 2026-10-09: "i dont want unsubscribe alerts in slack"): no ⛔ line, no card, no reaction for an opt-out of either kind.
- Both agree: `SmartleadProvider.unsubscribe_lead` (global, IRREVERSIBLE, over the agent's transport), Attio `do_not_contact = true` (person by email, merged by record id), every `campaign_queue` entry deleted (`GET /objects/people/records/{id}/entries`), the thread state gets `opted_out` (follow-up dropped, open drafts deleted, Send refused; no thread: a state with no conversation, kind `unsubscribe`, no Slack parent; their own thread: their reply not posted, the parent's status "⛔ unsubscribed" ⚪), sheet Type "unsubscribed" / How "no reply (opt-out)" (a failed step in Notes and the `opt_out` log line), category 3, lists intent unsubscribed (Stopped - unsubscribed). Never an email; a later reply in their own thread is posted, never answered. Dev skips Attio.
- Only one agrees, or someone other than the lead wrote it (`_possible_opt_out`): a hard no, NOT unsubscribed. Quiet, never answered, never chased, category 3; sheet Type "hard no", Notes "possible opt-out (keyword | model | keyword, model failed | written by <address>, not the lead), not unsubscribed"; lists intent hard no (Closed - said no). No thread: nothing kept. Their own thread: open drafts deleted, `chase_status` Stopped (reason never says "unsubscribed"), `possible_opt_out` on the state, the parent ⚪ until they write again.
- The old "Unsubscribe?" card is never posted now. Its buttons (`fastreply_unsub` / `fastreply_unsub_no`, `_handle_unsub_action`, `unsub_confirm` on the state) still work on an old card (none in prod): Unsubscribe = the above by the clicker; Not an opt-out = the reply re-run as a draft (`opt_out_cleared`), its sheet row updated (H-J).
- `is_opted_out(state)` is the check every send/chase path must honour. events: `LEAD_UNSUBSCRIBED` sets do_not_contact unless already set.

**Follow-up dates (2026-10-08).** A reply that promises "I'll reach back out
around X" (an auto-sent `later`, or a draft with a follow-up date sent by
Send) stores `follow_up {date, promised_at, sheet_row}` on the thread.
Weekdays 13:00 UTC (9am ET) EventBridge rule `gtm-reply-agent-followups`
invokes the agent `{"kind": "followups", "apply": true}` (created
idempotently by `deploy.sh`; dev has no rule, run it by hand):
`python3 -m tools.ingest.reply_agent followups --env prod|dev [--apply]`.
Every thread whose date has come (ET), not yet drafted, and with no reply
from them since the promise (`last_reply_at`) gets a follow-up written by
the model from the whole thread ("you said to try back this week…"),
posted as a DRAFT with Send in the lead's existing thread (gate
"follow-up: draft only"); the original row's Notes get "follow-up drafted";
`follow_up.drafted_at` makes it once. Threads that promised a date before
this shipped carry no `follow_up`; register those by hand:
`python3 -m tools.ingest.reply_agent add-followup --lead EMAIL --campaign ID
--date YYYY-MM-DD [--apply]` (Lambda kind `add_followup`; dry unless
`--apply`). With no thread yet it saves a minimal state (alerts channel, no
Slack message); when the day comes the run opens a compact parent ("🗓
Follow-up due · Name (Company) · lane" + "Draft in thread ↓") and drafts in
its thread. Clint Thomas (Portico, 4091647, "I'll circle back next week",
2026-10-07) is the first: date 2026-10-13.

**Morning digest (Luka 2026-10-09, "morning digest of all drafts. and they can be in the threads").**
EventBridge `gtm-reply-agent-digest`, `cron(0 7 * * ? *)` (8am UK in summer time, 7am after the clocks go back; `deploy.sh`, `DIGEST=off` disables it) → `{"kind": "digest", "apply": true}`; by hand `python3 -m tools.ingest.reply_agent digest --env prod|dev [--apply]` (dry by default).
ONE top-level #alerts message "☀️ Morning: N drafts waiting", nothing when N = 0. Lines oldest first: `Name (Company) · reply draft|follow-up|objection|referral|unsubscribe? · waiting 14h · <thread link>` (`slack_thread_link`).
Counted: each thread's `open_drafts` whose record is `pending` and not older than the thread's last send/draft (Send's own stale rule); `referrals/` records `pending`; and any record whose `kind` starts `unsub` with `status: pending` (the thread state, a dict on it, its open draft, or a referral record).
Not seen: a draft Luka answered by hand in Smartlead (it stays pending, so it is listed).

**The chase (2026-10-09, `chase.py`; tab 13).** The weekday run above IS the chase now (a promised date is touch 1): up to 4 DRAFTED touches. Cadence (Luka: "2 / 5 / 10 / 20 days, touch 4 lands about 3 weeks after our answer"): touch n is due a FIXED `chase.OFFSETS[n-1]` = 2 / 5 / 10 / 20 days after OUR ANSWER to their latest reply (`chase.answer_at`, kept as `chase_answer_at` and on each touch), NOT gaps between touches; ET days. "Later with a date": touch 1 ON their date, touches 2-4 5 / 10 / 20 days after that date. A due date on a Saturday, a Sunday or a US holiday moves FORWARD to the next workday (`next_workday`), never back to Friday: a touch never comes before its offset (audit 2026-10-09: Greg's Thursday answer got touch 1 the next day; a Thursday answer now gets touch 1 on Monday). Never on the day of our previous email either (then the next workday). `chase.US_HOLIDAYS`: observed US federal holidays 2026-2027 (New Year, MLK, Presidents', Memorial, Juneteenth, Independence, Labor, Thanksgiving, Christmas; Columbus and Veterans Day left out, PM offices stay open); extend it before 2028. Touch links never repeat one of ours (audit 2026-10-09, Bill Sisson got the podcast guest page in our answer and touch 1 would have sent it again): "used" = this chase's touch assets + every link in OUR SENT bodies in Smartlead's thread (`chase.sent_urls`; read fresh by `_gather` for the draft, by the run for the listing and Attio's next step, kept on the record as `sent_urls`; compared without ?query, trailing slash or case). Touch 1 whose lane link was already sent takes the next unused asset of touch 2's list (podcast: the academy; sales: the tour video), else no link. `chase.OFFSETS` is the one definition: `lead_lists` reads the chase through `chase.plan`.
Any human reply resets to touch 0 (`_chase_on_reply`); Booked / soft no (Closed - said no) / a second no and opted out (Stopped) never chased; touch 4 sent = Closed - no answer after 4. The chase reads no stop words of its own: `reply_agent.is_opted_out(state)` (the unsubscribe package) is checked on every chase / follow-up draft path (`chase` run, `_chase_turn`, `add-followup`) and Send refuses; a pending "Unsubscribe?" card = Waiting on our answer (nothing drafted); "Not an opt-out" chases again.
Before a draft: Smartlead (`is_unsubscribed`, a REPLY newer than our last email the agent never handled, a queued SENT) + Cal.com (`GET /v2/bookings?attendeeEmail`, Bearer `CAL_API_KEY`, accepted, upcoming or last 30 days); an unreadable check drafts nothing. Touch 1 = bump + `demo_url` (sales) / `podcast_info_url` (podcast) / `academy_url` (content, mentorship), never a booking page (no link while empty); 2 = an unused asset the lane may link (`LANE_LINKS`; tour video sales-only and first when set, else the FAQ); 3 = one question; 4 = ends "Either way, I'll stop emailing." (code adds the link / stop line when the model leaves it out).
**Touch threading (2026-10-09, Greg Paielli's touch 1 quoted his "Sure, sounds interesting." and the cold email, not our answer with the times).** A chase touch or a date-based follow-up (draft `followup` / `chase_touch`) is a bump on OUR last email: Send reads Smartlead's history fresh and targets OUR latest SENT (`touch_target`: its message_id, time, email_body, stats_id); an answer to a reply still targets THEIR message. Our latest SENT queued (`time: null`) or without a message id, or the history unreadable: the draft's own target (their REPLY), `kind=touch_target_fallback`. CC unchanged (REPLY_CC first). Verified live on dev 2026-10-09 (luka.eric+t9, campaign 4102459): 200, same Gmail thread, our previous email quoted. Smartlead labels the quote "On <time> <lead name> <lead address> wrote:" even when the quoted text is ours.
**Our own quote on a touch (2026-10-09, same day: that header put "Greg Paielli ... wrote:" above Luka's own words).** When the target is OUR SENT (`touch_target` marks it `ours`), `_send` passes `reply_message_id` + `reply_email_time` but NO `reply_email_body`, so Smartlead appends no quote, and ends `email_body` with `our_quote(target)`: Gmail's format, "On Thu, Oct 8, 2026 at 11:18 AM EDT Luka Eric &lt;<SENT `from`>&gt; wrote:" (US Eastern, labelled EDT/EST; name = the SENT's `from_name`, which Smartlead never returns, else `SENDER_NAME` "Luka Eric", every mailbox's from_name) over `<blockquote class="gmail_quote" style="margin:0 0 0 .8ex;border-left:1px #ccc solid;padding-left:1ex">` holding Smartlead's stored `email_body` of that SENT. Smartlead stores our body WITH this quote, so touch 2 quotes touch 1 with its quote nested (Gmail-style); `html_to_text` cuts at `gmail_quote`, so the model never sees the nesting. Answers to a reply and the fallback (their REPLY) keep `reply_email_body` (Smartlead's quote correctly names the lead). Hand-tested live on dev 2026-10-09 (t9, Google sender): 200, same Gmail thread, ONE quote, "Luka Eric ... wrote:", no lead header; Smartlead accepts the message id + time without the body.
State on the thread: `touch` (sent since their last reply), `chase_status`, `chase_next_due`, `chase_next_step`, `last_touch_at`, `chase_answer_at`, `chase_touches`; mirrored via `lead_lists.sync_lead` (same switch as the lists, `config.lead_lists`), one Attio write per reply / Send (the lists' own hook). A Send marks the touch sent (`_handle_action` hook).
`python3 -m tools.ingest.reply_agent chase --env prod|dev [--as-of YYYY-MM-DD]` is a LOCAL read-only dry run (aws CLI store refuses writes; no model, no Slack); `--apply` invokes the Lambda (kind `chase`). Dry 2026-10-09: Greg touch 1 due 10-10 (drafted Mon 10-12), Clint 10-13, Bill 11-02, John closed, Alison stopped. Dry 2026-10-09 after the chase polish: Greg touch 2 due 10-13 with the academy (touch 3 lands Mon 10-19, not Fri 10-16); Bill touch 1 11-02 with the academy (his 10-09 answer already carried the guest page); Clint 10-13 the academy.

**Replay a past no as an objection:** `python3 -m tools.ingest.reply_agent
replay --lead EMAIL --campaign ID --draft-only --objection [--apply]` sends the
reply through the objection path (soft no / objection → compact thread +
draft; hard no → nothing). A replay is deduped on its own key
(`replay:<message id>`), so a live reply already processed never blocks it
and a second replay of the same message is a no-op.
- **Redraft any unsent thread draft** (2026-10-09): `replay --lead EMAIL
  --campaign ID --draft-only --redraft [--apply]` without `--objection` on
  a normal (or `reply`) thread re-runs the normal reply turn for their
  LATEST reply (the full thread to the model), posts the new draft in the
  same thread (one-open-draft rule deletes the old one), no "replied" post,
  no new sheet row (the old draft's row gets I-L + "redrafted <date>"; an
  old draft with no row, a replay's, uses the lead's existing row).
- **Replays and redrafts fill the lead's row** (2026-10-09: Greg's and
  John's rows never showed the answer Luka sent from a replay draft).
  `ReplySheet.find_row(email, campaign)` reads A:O once and takes the LAST
  row whose D is the email (any case) and E the campaign name;
  `_existing_row` uses it only when that row is still unanswered (I empty or
  "DRAFT: "), so a Send never writes over a logged answer. A replay's draft
  (and its objection, for the re-engaged note) gets that row and its Notes;
  the objection and thread redrafts fall back to it. A failed read logs
  `kind=sheet_failed` ("row lookup ...") and never blocks the draft. Column N
  is never written.
  Refused with no thread, no open draft, a sent/sending draft, a reply of
  ours after their latest (state or Smartlead history), a follow-up thread;
  deduped per minute. An objection thread (or `--objection`) gets the
  objection redraft below.
- **Objection redraft** (2026-10-08, new soft-no rules): `--redraft` replaces an
  UNSENT objection draft under the current pack. One sync invoke (Lambda kind
  `redraft`, so an older Lambda refuses it; dry = read-only, no model call); `--apply` re-runs the objection
  call and posts the new draft in the SAME thread via `_deliver`, so the
  one-open-draft rule deletes the old one; `objection.draft_id/type/reason`
  updated, no new sheet row (the objection row shows the new draft, Notes
  "redrafted <date>"). Refused with no thread, on a non-objection thread, or
  once the objection reply was sent. hard_no / other now: nothing changes.
  Deduped per minute only (`redraft:<mid>:<minute>`). Dev: `--function
  gtm-reply-agent-dev`.

**Referral follow-up (Luka 2026-10-08).** A reply saying "X left, contact
Y" or "talk to my colleague Y" (Jev left_company / out_of_office /
referral, or another address at the lead's domain) gets one extraction
call. Only when the original campaign's lane is in `REFERRAL_LANES`
(default `sales`; Luka: podcast, mentorship and content are personal asks)
does it go on: Exa for Y's title (dev: the fixture's title) → level
(`enrich.target_level`), one rewrite of X's original email for Y, and a
card in Slack. **Only when X left within the last 90 days** (Luka 2026-10-09;
`referrals.STALE_LEFT_DAYS`): the extraction returns `left_date` (only when
the reply states it); an older one (Shinel Fairchild's 2020 auto-reply ->
Debbie Reed) gets no lookup, no rewrite, no card, Notes "Referral not
pursued: X left <date>, over 90 days ago", log `kind=referral_stale`, and a
`stale` record so a later auto-reply from X posts nothing; no date = as before.
The card is two messages (Luka, 2026-10-08: "much smaller"):
a top-level line ("🔁 Referral · X left Company → Y (scope) · title ·
L2 → referral/Leasing/L2" + "Email + approve in thread ↓") and, in its
thread, the subject, the email, the labelled bump and the buttons. A click
updates both (the record keeps `card.ts` = the thread message and
`card.parent_ts`); a card from before this change (no `parent_ts`) is
updated in place as before. `python3 -m tools.ingest.referrals
rebuild-cards --env prod|dev [--apply]` (dry by default, idempotent) turns
every PENDING old card into the compact layout in place: the email card is
posted in the old message's thread (`detail_ts`), then the old message is
updated to the 2-line parent. Never deleted, so replies in its thread stay. If the thread message cannot be posted, the
parent is deleted and nothing is saved. The buttons are
Approve & queue / Skip (or Queue as L1..L4 when no title was found).
Approve adds Y to the level's referral campaign with `ref_subject`,
`ref_body`, `ref_bump` (bump 4 days later), starts a DRAFTED campaign, and
updates the reply's sheet Notes. The rewrite (Luka, 2026-10-08) opens
"<Y first name>, <X first + last name> suggested I reach out to you" (plus
"about <scope> at <company>" when the reply said), then the original's
angle and ask. It never mentions an auto-reply, an out-of-office, a
mailbox, or that X left / is "no longer with" the company. X's full name
is the CRM name unless it is one word or ends in an initial, then
Smartlead's first + last. Checked in code (`referrals.rewrite_text_problems`
plus the reply guards: no dash, no time, only the original's links); a
failing rewrite is retried once with the problems fed back, and if it still
fails the card shows them and offers Skip only. Any other lane: the sheet row's Notes say
"Referral not pursued (personal lane): Y <email>", with no Exa call, no
rewrite and no card. Role mailboxes, a delegate while X is away, and Y
already in Smartlead get no card. State: `referrals/<email>.json`; a
second card for the same Y is never posted. `referrals backfill` now
defaults to PMC (Sharee) only: TAM and Stellar came from podcast and
content campaigns.

**Referral title lookup, banking and safety net (Luka 2026-10-08, "go ahead").**
- Lookup on detection: the dev fixture title (dev only), then Attio (free,
  read-only: Y by email, else the one same-name person at X's company, the
  rule banking uses; its `job_title` and `target_level`), then the people
  finder's LinkedIn source (`tools/finder`'s `ApifyClient` +
  `harvestapi~linkedin-company-employees` with X's company page from Attio
  and `searchQuery` = Y's name, Short profiles, at most 5; the title is taken
  only when the name matches and the position is at that company, via
  `finder.pulls._choose_position`, else `referrals.company_matches` (word
  sets without Inc/LLC/Apartments, one inside the other: "PMC Property
  Group, Inc" ~ "PMC Property Group Apartments"; positions often carry no
  page URL); a miss logs each rejected candidate's name/title/company and
  why; `finder.budget.Budget`, $0.05 cap), then
  one Exa search, then the level buttons. Cost logged per lookup
  (`kind=title_lookup`). The deploy zips ship `finder/` (apify, budget,
  models, pulls, config.json) beside `ingest`; the agent needs `APIFY_TOKEN`.
  Real case, 2026-10-08: Alexandra Haughey → "Leasing Agent" at PMC Property
  Group, Inc → L1; Shareve Davis → not on LinkedIn (no match with or without
  the company page) → buttons stay.
- `python3 -m tools.ingest.referrals refresh-cards --env prod|dev [--apply]`
  re-runs the lookup for PENDING cards with no level and, when a level is
  found, updates the record and both card messages in place (Approve & queue
  replaces the level buttons). Dry unless `--apply`, but a dry run still pays
  the lookups (~$0.01-0.03 each). Idempotent.
- Bank on Approve (`REFERRAL_ATTIO_WRITES`, prod default on): Y goes into
  Attio through the pipeline's own banking code (`resolve.Resolver`, by email
  first, then `write.Writer.write_row`) linked to X's company, with title,
  seniority, role and level from `enrich`, `found_via = referral` (a text
  field, nothing minted); Y's campaign_enrollment like dispatch writes one
  (provider smartlead, `smartlead_campaign_id`, `smartlead_lead_id`,
  Active, Email); a note on Y and on X ("Referred by X (x email), scope: …").
  Idempotent: Y resolved by email, the enrollment looked up first, notes
  already posted skipped. When Y is not in Attio by email but the finder
  already banked a same-name person at X's company, the pipeline's own
  name + company rule for name-identity rows decides: exactly one such
  person with no conflicting LinkedIn is Y (`adopted_by_name`), and Y's
  email is added to that record (Alexandra Haughey is one, record
  dbfc4eb5…); two or more stay the review case, nothing merged.
- X's company: the event's company id, else X's Attio person by X's email ->
  their company, else the company whose domain is X's (then Y's) email
  domain (read-only). Its id and LinkedIn page are stored on the referral
  record (`company_id`, `company_linkedin`) for the lookup and for banking.
  Backfilled referrals carry no Attio ids; this is how they find PMC.
- Safety net in ingest: a reply from a person Attio does not know, in one of
  the `REFERRAL_CAMPAIGNS_JSON` campaigns (the ingest Lambda now carries that
  env too, `events.REFERRAL_CAMPAIGN_IDS`), is handed to the reply agent with
  Smartlead's ids only, no Attio write. Precedence for any unmatched reply:
  (1) referral campaign → the agent; (2) empty or an auto-reply → a quiet
  `events:unknown_person` (addresses still printed to the Lambda log);
  (3) anything else → the "Reply not matched in Attio" alert
  (`events:unmatched_reply`, commit 9668633).

**Slack Block Kit (prod PMC card, 2026-10-08).** The first prod referral
card failed `invalid_blocks`: Exa found no title, so the card had four
"Queue as Ln" buttons sharing one `action_id`, which Slack refuses. Level
buttons are now `fastreply_ref_level_L1`..`_L4` (the Vercel route accepts
them). Every post and update goes through `validate_blocks` (Block Kit
limits, unique action_ids with a `__n` suffix, no empty text), and a post
that still gets `invalid_blocks` falls back to one section with the same
buttons, then to text only, so a card is never lost. A card that cannot be
posted at all saves nothing, so the referral is not marked done.

**Replay a past reply as a draft** (Luka, 2026-10-08, Greg Paielli):
`python3 -m tools.ingest.reply_agent replay --lead EMAIL --campaign ID
--draft-only [--apply]`. Dry prints the latest REPLY it found; `--apply`
invokes `gtm-reply-agent` (kind `reply`) with the event rebuilt from
Smartlead plus `force_draft` and `replay`: the thread opens in Slack with
a draft headed by gate reason "replay: draft only", nothing auto-sends or
auto-books, and no sheet row is added (the old reply already has one). The
event has no Attio ids, so the agent works from the Smartlead thread alone.

**Every reply CCs Luka** (2026-10-08, "be sure that EACH reply CCs my main
email luka@naironai.com ... ALL replies!"): `_send`, the only place a
reply-email-thread call is built, adds `cc = REPLY_CC` (comma-separated)
for every path: auto-send, Send, Book it, booking confirmations, objection
and follow-up drafts, replays. Prod `REPLY_CC` defaults to
luka@naironai.com in `deploy.sh`; dev uses lukaeric@naironteam.com (a test
inbox). Referral campaign emails are campaign sends, never cc'd. Luka
2026-10-09: "dont mention the cc": the CC stays as it is (no BCC, no
display-name change).

**Attio lead lists (Luka 2026-10-09, `lead_lists.py`).** `replied_leads` = every human reply, `interested_leads` = yes / later / question; one entry per person (by email), 11 entry attributes (`lead_lists schema --apply`, create-only, live since 2026-10-09). Contract: `sync_lead(state, *, email, attio=None, now=None, extra=None)`: values derived from the thread state (lane, campaign, Slack link, last email from us, and the chase view from `chase.plan`, the one cadence: Waiting on Luka / Scheduled + "Follow-up n if no reply" due 2 / 5 / 10 / 20 days after our answer / Booked / Closed / Stopped), `extra` (slug keys) always wins, never raises (`kind=lead_lists_failed`), not in Attio = no entry.
- Chase status words are mapped at the sync boundary (`lead_lists.attio_status`): Chasing / Waiting for their date -> Scheduled; Waiting on our answer, or any draft pending -> Waiting on Luka; Stopped -> Stopped - unsubscribed (opted out / unsubscribed in Smartlead) or Closed - said no (a second no). Only the 6 existing options are written; code never creates an option.
- Hooks: end of every reply turn (`_lead_lists_reply`: their words, time, intent, touch 0; an opt-out writes intent unsubscribed), every Send / Book it, the Unsubscribe click, and the chase run (`_chase_sync`). "Stopped - unsubscribed" is sticky unless `extra` sets `chase_status`; touch is the plan's touches sent (`extra` wins).
- Switch: on when the agent has `ATTIO_API_KEY` and no `DEV_FIXTURES`; `LEAD_LISTS=off` disables. Backfill: `python3 -m tools.ingest.lead_lists backfill [--since 2026-10-06] [--apply]` (sheet + prod thread states + Smartlead histories + Cal.com; Jev for Smartlead-only replies; idempotent). Run 2026-10-09: 5 human leads, 8 entries (Greg, Clint 10-13, Bill 11-02 in both; John Closed - said no; Alison Stopped - unsubscribed).

**Microsoft senders: the 2-minute inbox check** (Luka chose option (b),
2026-10-08). Smartlead looks for replies on Outlook mailboxes only every
30-60 min; the promise is 5. `inbox_check.py`, in the ingest Lambda:
- EventBridge `gtm-ingest-inbox-check`, `rate(2 minutes)` → gtm-ingest
  `{"kind": "inbox_check", "apply": true}` (`deploy.sh`, switch
  `INBOX_CHECK=off` disables the rule; the ingest role may list
  `inbox-check/*`). Dev: no rule, `python3 -m tools.ingest.inbox_check --env
  dev [--apply]`, pinned to luka.e@naironscale.com / campaign 4105368.
- Mailboxes: Smartlead OUTLOOK accounts that send for an ACTIVE campaign
  (cached 30 min), mapped to InboxKit uids by address (6 h); read 4 at a
  time with InboxKit MCP `list_email_threads` (gives Graph messages with
  `internetMessageId`, body, from, received time). Cursor per mailbox in
  `inbox-check/state.json` (dev `dev/inbox-check/`); first run looks back
  15 min. A message counts when its sender is a lead of a campaign that
  mailbox sends for; warmup mail never matches.
- Matching (fixed 2026-10-08: a stale lead cache handed ms2's reply as
  ms1): exact address → no hit, re-read the campaigns' lead lists past the
  cache (once a run each) and try exact again → only then the base address
  without its +tag, several of those told apart by our SENT subject. Then
  the subject check: a reply whose subject (Re:/Fwd:/[EXTERNAL] stripped,
  case and spacing ignored) is none of that lead's SENT subjects is skipped.
- Skipped when Smartlead already has the reply (a REPLY within 3 min, or the
  same Message-ID) or there is no SENT to answer. Otherwise the EMAIL_REPLY
  shape `dev_relay.build_payload` builds (stats_id = the lead's latest
  SENT, message id = `internetMessageId`) goes through `events.handle`:
  Jev, Attio, the hand-off, exactly like a webhook.
- The agent answers on our SENT's stats_id only (no `reply_message_id`, time
  or body: verified live 2026-10-08, lands in the lead's same thread), so
  Smartlead quotes nothing: `_send` ends the body with OUR quote of THEIR
  message (audit 2026-10-09; `their_quote_source` + `our_quote`, Gmail's
  format "On <time ET> <Name> <address> wrote:" over the InboxKit body,
  plain text made HTML with its own quoted history cut (review 2026-10-09:
  InboxKit's text is the whole message, so our earlier email sat flattened
  inside the quote); no name known: "<address>", never "Luka Eric"), and
  does not add the "not in Smartlead's history yet" note, so a clear yes
  auto-sends as usual. A SECOND reply found this way is answered as itself:
  `_gather` never falls back to their older Smartlead REPLY for an
  inbox-check event (2026-10-09: it answered the first reply's words and
  quoted it).
- Never twice: `events.handle` marks `reply-mid:<Message-ID>` and the
  source's minute (`reply-t:<inbox|webhook>:<lead>:<campaign>:<minute>`);
  Smartlead's later webhook for the same reply is a duplicate on the same
  Message-ID, or on the same lead + campaign within 3 minutes from the
  other source. Two webhooks never collide on time alone.

**Smartlead contract (verified live 2026-10-08 by the orchestrator).**
`GET /campaigns/{cid}/leads/{lead_id}/message-history` → `history[]`, NOT
chronological; REPLY items carry the SAME `stats_id` as the SENT they answer,
`from` is the lead's base address (key on the webhook's lead email, never
`from`). `POST /campaigns/{cid}/reply-email-thread` `{email_stats_id,
email_body (html), reply_message_id, reply_email_time, reply_email_body,
add_signature: false, scheduled_time?}` → 200 with a bare string body
("Email added to the queue, will be sent at …"), not JSON. Delivered in the
same Gmail thread with Smartlead appending the quote; queue lag ~0-90 s on
top of `scheduled_time`. Google
senders are detected in ~45 s; Microsoft senders poll every 30-60 min.

**State (S3, `INGEST_BUCKET`, prefix `REPLY_STATE_PREFIX`).**
`reply-threads/<quoted email>.json` (channel, thread_ts, auto/manual send
counts, processed message ids, parent blocks), `reply-drafts/<id>.json`. A
reply's message id is claimed before any work: a duplicate is a no-op. The
role needs `s3:ListBucket` on the prefix so a missing key is 404, not 403
(a 403 raises; it must never read as "no thread", which would reset the
cap). The reply-agent Lambda runs with async retries 0 (at most once).
**Concurrency (2026-10-09).** Writes are conditional (`put_state`): create
`IfNoneMatch='*'`, update `IfMatch=<etag>`; a 412 re-reads, re-applies ours
(`merge_state`: counters add, lists union) up to 3 times, then a ⚠️ in the
thread. A message id claimed elsewhere = duplicate; a thread opened meanwhile =
our parent deleted, the reply joins theirs. An auto-send claims `sending` first
(a send or newer reply since our read = draft); a Send click claims the draft.
Fallback: old botocore sends the headers via a hook; S3 501 = plain writes.

**Env.** Reply agent: `INGEST_BUCKET`, `REPLY_STATE_PREFIX`,
`SLACK_BOT_TOKEN`, `SLACK_ALERTS_CHANNEL`, `SMARTLEAD_API_KEY`,
`OPENROUTER_API_KEY`, `REPLY_AGENT_MODEL` (default
`anthropic/claude-opus-5.5`), `REPLY_AUTOSEND` (`on`/`off`, default off),
`REPLY_SEND_DELAY_SECONDS` (180; 0 = no `scheduled_time`), `REPLY_MAX_AUTO_SENDS` (2),
`REPLY_ASSETS_JSON` (overrides `context/reply-agent/assets.json`),
`REPLY_CONTEXT_DIR` (optional), `DEV_FIXTURES`, `REPLY_SHEET_ID`,
`REPLY_SHEET_TAB`, `GSHEETS_CLIENT_ID`, `GSHEETS_CLIENT_SECRET`,
`GSHEETS_REFRESH_TOKEN` (deploy-dev.sh reads the last three from
`~/.config/gsheets-oauth.json` and `~/.config/gcp/crm-bot-token.json`),
`REPLY_AUTOBOOK` (`on`/`off`, default off; `CAL_API_KEY` for its bookings check), `SMARTLEAD_CATEGORY_WRITES`
(`on`/`off`, default off), `REFERRAL_CAMPAIGNS_JSON` (`{"L1": id, ...}`;
empty = referrals off), `REFERRAL_LANES` (default `sales`),
`REFERRAL_FIELD_FORMAT` (`html`), `REFERRAL_ATTIO_WRITES` (default off),
`EXA_API_KEY` (title lookup for a referred person). Ingest
Lambda: `REPLY_AGENT_FUNCTION`, `WEBHOOK_SEEN_PREFIX` (default
`webhook-seen/`), `DEV_FIXTURES`. Vercel: `REPLY_AGENT_FUNCTION`,
`SLACK_SIGNING_SECRET`.

**Dev vs prod.**

| | Dev (deployed) | Prod (not deployed) |
|---|---|---|
| Lambdas | `gtm-ingest-dev`, `gtm-reply-agent-dev`, role `gtm-dev-role` | `gtm-ingest` + `gtm-reply-agent` (role `gtm-reply-agent-role`), prepared in `deploy.sh`, not deployed |
| Ingress | `https://gtm-ingest-dev.vercel.app/api/webhook?source=smartlead&k=<WEBHOOK_SECRET_DEV>` | unchanged |
| CRM | `DEV_FIXTURES=1`: `fixtures/dev_reply_leads.json`, no Attio key shipped | Attio, read-only in the agent |
| Slack | the bot's DM with Luka `D0C49NXN9UL` (#test C09TG5V2GKV is archived) | `#alerts` (`SLACK_ALERTS_CHANNEL` from .env) |
| Auto-send | `on`, 180 s delay, the real per-lane calendars, placeholder tour video | `on` (switch `REPLY_AUTOSEND`); tour video `https://naironai.com/voice-agent#video` (Luka, 2026-10-09) |
| Booking | `REPLY_AUTOBOOK=on`: real bookings on Luka's Cal.com for test leads | `off` until Luka says |
| Categories | `SMARTLEAD_CATEGORY_WRITES=on` (dev campaigns only) | `on` |
| Referrals | `REFERRAL_LANES=sales`, dev-referral/L1..L4 (4103561/5/6/7) | `sales`; off until `REFERRAL_CAMPAIGNS_JSON` is in .env |
| S3 | `dev/` prefix of the prod bucket | `prod/reply-threads/`, `prod/reply-drafts/`, `prod/referrals/`, `prod/reply-categories/` (webhook-seen stays at the root) |
| Reply sheet | tab "Dev tests" | tab "Replies" (Luka backfilled Oct 6-7 there by hand) |

`deploy/deploy-dev.sh` (idempotent; `--no-vercel`, `--no-smoke`,
`--rotate-web-key`) builds one zip (ingest package without `runs/` and
`fleet_credentials.csv`, both handlers, `reply_context/` from
`context/reply-agent/`), creates/updates both Lambdas, the IAM user
`gtm-web-dev` (invoke on the two dev functions only; the dev Vercel
project's AWS identity), the dev Vercel env, deploys `tools/web-uploader`
from a temp copy (the prod `.vercel/` link is never read), and runs one
smoke: a synthetic EMAIL_REPLY for the fixture's "DEV SMOKE TEST" lead with
fake Smartlead ids, which must open a labelled thread and post the
Smartlead failure. Prod: see "Fast reply — prod rollout" below.

**Dev replies come through a relay, not a webhook.** Smartlead delivers
every campaign's events to the user-level prod webhook (855794) and never
to a campaign-level one while a user-level one exists (verified with `GET
/campaigns/{id}/webhooks/summary`, 2026-10-08; campaign-level dev webhooks
901977/901978/901980 never fired). Prod stops the dev test leads as
`events:unknown_person`, which is correct. So for dev, run:

```bash
set -a && . ./.env && set +a
python3 -m tools.ingest.dev_relay                         # every 45 s until Ctrl-C
python3 -m tools.ingest.dev_relay --once --lookback-minutes 20
```

It lists the leads of the dev campaigns (default 4102456 4102459 4102460),
reads each lead's message history, and POSTs every REPLY newer than
start - `--lookback-minutes` (default 30) to
`https://gtm-ingest-dev.vercel.app/api/webhook` in Smartlead's EMAIL_REPLY
shape (`to_email`/`sl_lead_email` = the lead's Smartlead address,
`reply_message`, `sent_message` of the SENT it answers, `stats_id`,
`sl_email_lead_id`, ...). `event_id` (also X-Request-Id) is a uuid5 of
campaign:lead:message_id, so a re-relay is dropped by the ingest seen-store,
and the agent skips any message id its thread state already processed.
Relayed keys live in `./.dev_relay_state.json` (gitignored; `--state` to
move it), marked only on a 2xx. It refuses any ingress that is not
`gtm-ingest-dev`, and prints only lead id, campaign and HTTP status.
It is gentle on Smartlead's rate limit (a 429 storm, 2026-10-08): campaign
names cached 10 minutes, a quiet COMPLETED lead's history is not re-read,
and a 429 ends the pass and waits (`Retry-After` when sent, else 30, 60,
120 s).

**Test.** `python3 -m tools.ingest.dev_relay --selftest` (fakes, plus the
payload pushed through the real `events.handle` hand-off) and
`python3 -m tools.ingest.reply_agent --selftest` (Slack, Smartlead,
OpenRouter and S3 faked: thread open + auto-send, question → draft,
follow-up in thread, auto-reply, quiet, duplicate, cap, kill switch,
missing asset, guards, model failure, Send, double Send, a question opening
a thread as a draft, a question in a thread, the 3-minute schedule, a
second reply inside the window, the availability block and per-lane
calendars, calendar down, a time in the model's lines, booking (accepted,
not free, 409, pending, transport error, a day without a time, another
zone, Book it and a refused Book it, their calendar link, reschedule),
referrals (personal lanes noted only), Smartlead categories, the reply
sheet: row shape, Status never
written, Send updating only I-L, token caching, invalid_grant and a sheet
outage never blocking a reply, one open draft per thread: delete on a new
draft and on a send, the grey-out fallback, clicks on a stale draft
sending nothing, the speed-to-lead line: auto, Send, none on a follow-up,
the 1 h / 48 h formats) and `python3 -m
tools.ingest.events --selftest` ("fast reply hand-off" block, including a
category echo recorded quietly), `python3 -m tools.ingest.cal --selftest`
and `python3 -m tools.ingest.referrals --selftest`. Live: add a
lead to a `dev-fastreply/<lane>/...` campaign with a `+tag` test address
(the fixture matches the base address; each `+tag` gets its own thread).

**Review fixes (2026-10-09, `_review_selftest` + two chase checks).**
- Send and the morning digest share one rule, `send_refusal`: unsubscribed;
  stale (superseded, not the open draft, older than a send or a newer
  draft); or they wrote after the draft (`last_reply_at > created_at`, a
  pending Unsubscribe? card, a closed objection). An unreadable thread
  state refuses the click (fail closed).
- Before sending, Send reads Smartlead's history (`_answered_in_smartlead`):
  a SENT newer than the draft, or one queued, refuses it (Luka answered by
  hand). A draft written while one of ours was queued is not checked. An
  auto-send or Send that failed with no answer or a 5xx flags the draft
  `send_uncertain_at`; its next click checks from that moment and refuses
  when the read fails.
- Turns that end without a draft supersede the thread's open drafts: a
  possible opt-out (`POSSIBLE_OPT_OUT_HEADER`), a second no, a failed model
  call (`REPLACED_BY_REPLY`).
- A reply's `last_reply_at` is written with its message-id claim; a failed
  Slack post alerts top-level (`_orphan_failure`). A failed turn (`ok:
  False`) never changes the chase status.
- Auto-book holds as a Book it draft on any `guard_notes` (a reply of ours
  queued, already answered in Smartlead) or a colleague writer; the
  booking gate carries the guard notes. The confirmation greets "Thanks."
  when the name is an address or a title.
- The opt-out is automatic only when the LEAD wrote it: a colleague's
  stop request is a quiet hard no (since Luka's "no unsubscribe alerts in
  slack": no card; the lead NOT unsubscribed; sheet Notes "possible
  opt-out (written by <address>, not the lead), not unsubscribed"; lists
  Closed - said no). Our own "Either way, I'll stop emailing." is
  stripped before the keyword check. Out-of-office / bounce counts as a
  machine only at Jev confidence >= 0.6 (`is_machine_reply`).
- Links are per lane (`lane_allowed_links`): the lane's calendar, info
  page, `LANE_LINKS`, and the tour video for sales. A spaced hyphen and a
  `{first_name}` placeholder are guarded.
- The chase posts one ⚠️ in the lead's thread for a Smartlead REPLY fast
  reply never got (`unhandled_alerted`), and one top-level ⚠️ per run when
  it couldn't check leads (a dead Cal.com key). Its Cal.com check passes
  the key and Smartlead's spelling of the address.

### Fast reply — prod rollout (prepared 2026-10-08, NOT run)

Everything is in `deploy/deploy.sh`, one command, plus three inert steps
that go first. `deploy.sh` is the switch: until it runs, prod behaves
exactly as today. Verified by running `deploy.sh` against a stubbed `aws`
CLI (no AWS call): it creates `gtm-reply-agent-role` and `gtm-reply-agent`
BEFORE it points `gtm-ingest` at the agent, and the three variants below
produce exactly the env described.

**What `deploy.sh` does now** (switches read from the shell or `.env`):
- `FAST_REPLY` (default `on`): creates/updates role `gtm-reply-agent-role`
  (logs + S3 get/put on `prod/reply-threads/*`, `prod/reply-drafts/*`,
  `prod/referrals/*` and `prod/reply-categories/*`, ListBucket on those
  prefixes only, FilterLogEvents on its own log group, nothing else) and function
  `gtm-reply-agent` (python3.12, `reply_handler.handler`, 300 s, 512 MB,
  async retries 0, same zip + `reply_handler.py` + `reply_context/`). Its
  env: `ATTIO_API_KEY`, `SMARTLEAD_API_KEY`, `OPENROUTER_API_KEY`,
  `SLACK_BOT_TOKEN`, `SLACK_ALERTS_CHANNEL` (#alerts, from .env),
  `INGEST_BUCKET`, `REPLY_STATE_PREFIX=prod/`, `REPLY_AUTOSEND` (default
  on), `REPLY_SEND_DELAY_SECONDS=180`, `REPLY_MAX_AUTO_SENDS=2`,
  `REPLY_AGENT_MODEL=anthropic/claude-opus-5.5`, `REPLY_SHEET_ID`,
  `REPLY_SHEET_TAB=Replies`, `REPLY_AUTOBOOK` (default off),
  `SMARTLEAD_CATEGORY_WRITES` (default on), `REFERRAL_LANES` (default
  `sales`), `REFERRAL_CAMPAIGNS_JSON`, `REFERRAL_ATTIO_WRITES` (default
  off), `EXA_API_KEY`, and the crm@ Google OAuth values read from
  `~/.config/gsheets-oauth.json` + `~/.config/gcp/crm-bot-token.json`. No
  `DEV_FIXTURES` (asserted). Then `gtm-ingest`'s env gains
  `REPLY_AGENT_FUNCTION=gtm-reply-agent`, and `gtm-ingest-role` may invoke
  `gtm-reply-agent` (that permission is added on every run; it does
  nothing without the env var).
- `REPLY_STATE_PREFIX` is `prod/`, not "": it mirrors dev's `dev/`, keeps
  every fast-reply key under one prefix the agent's role is scoped to, and
  gives a later lifecycle rule one target.
- Why a switch and not a hand edit: `deploy.sh` replaces gtm-ingest's
  whole environment on every run, so a hand-removed `REPLY_AGENT_FUNCTION`
  would quietly come back on the next deploy.

**Steps, in order** (Luka; nothing here has been run):

1. `.env`: add `SLACK_SIGNING_SECRET` (api.slack.com/apps → the
   nairon_ai_agent app → Basic Information → Signing Secret). Check the
   two `~/.config` Google files exist. Run the dry checks:
   `python3 -m tools.ingest.reply_agent --selftest` and
   `python3 -m tools.ingest.events --selftest`.
2. IAM, the prod Vercel user may invoke the agent (its existing
   `invoke-ingest-only` policy is untouched):
   ```bash
   aws iam put-user-policy --user-name gtm-web --policy-name invoke-reply-agent-only \
     --policy-document '{"Version":"2012-10-17","Statement":[{"Effect":"Allow","Action":"lambda:InvokeFunction","Resource":"arn:aws:lambda:us-east-1:751127636682:function:gtm-reply-agent"}]}'
   ```
3. Vercel prod (project `gtm-ingest`, linked in `tools/web-uploader/.vercel`),
   two env vars and a deploy that ships `api/slack-action.ts`:
   ```bash
   cd tools/web-uploader
   printf '%s' gtm-reply-agent | vercel env add REPLY_AGENT_FUNCTION production --force --yes
   (set -a && . ../../.env && set +a && printf '%s' "$SLACK_SIGNING_SECRET" \
     | vercel env add SLACK_SIGNING_SECRET production --sensitive --force --yes)
   vercel deploy --prod --yes
   ```
4. Slack app, by hand: Interactivity & Shortcuts → On → Request URL
   `https://gtm-ingest.vercel.app/api/slack-action` → Save. One URL per
   app: dev drafts' Send buttons then reach the prod route, where an
   unknown (dev) draft id is a no-op.
5. The switch: `./tools/ingest/deploy/deploy.sh`. From here, positive and
   question replies open threads in #alerts, clear yeses auto-send 3 min
   after the reply, every reply lands in the "Replies" tab.

**Post-deploy check** (no synthetic reply in prod: there is no
fixture-free fake lead, and a fake one would post to #alerts and write
the Replies tab):
```bash
aws lambda get-function-configuration --function-name gtm-ingest \
  --query 'Environment.Variables.REPLY_AGENT_FUNCTION'          # "gtm-reply-agent"
aws lambda get-function-configuration --function-name gtm-reply-agent --query \
  'Environment.Variables.{channel:SLACK_ALERTS_CHANNEL,prefix:REPLY_STATE_PREFIX,autosend:REPLY_AUTOSEND,delay:REPLY_SEND_DELAY_SECONDS,tab:REPLY_SHEET_TAB,fixtures:DEV_FIXTURES}'
aws lambda get-function-event-invoke-config --function-name gtm-reply-agent   # MaximumRetryAttempts 0
python3 -m tools.ingest.reply_agent --selftest
aws logs tail /aws/lambda/gtm-reply-agent --follow --format short | grep fastreply
```
Then watch the first real reply: a `fastreply {"kind": "reply", ...}` log
line, the thread in #alerts, the row in the Replies tab (Status blank).
These queries print only non-secret values; never dump the whole env.

**Rollback, one line:** `FAST_REPLY=off ./tools/ingest/deploy/deploy.sh`.
gtm-ingest loses `REPLY_AGENT_FUNCTION`, so positive replies alert in
#alerts exactly as before (the agent stays deployed, idle). Put
`FAST_REPLY=off` in `.env` to keep it off across later deploys. Softer:
`REPLY_AUTOSEND=off ./tools/ingest/deploy/deploy.sh` keeps the threads
and drafts but sends nothing on its own.

**Left for Luka:** the signing secret (step 1), the Slack URL (step 4),
the go; the tour video URL in `context/reply-agent/assets.json` (set
2026-10-09 to `https://naironai.com/voice-agent#video`, approved by Luka:
a sales lead who asks for the video can auto-send, and it is sales touch
2 of the chase, the FAQ once it was used); whether
prod books on its own (`REPLY_AUTOBOOK=on` in .env; default off); after
the go, the categories backfill for the first 8 replies (`python3 -m
tools.ingest.reply_agent backfill-categories --apply`). Not changed by this rollout, but worth
doing: the prod zip still ships `tools/ingest/runs/` and
`fleet_credentials.csv` (mailbox passwords), which nothing at runtime
reads; `deploy-dev.sh` already leaves both out.

## docs/

| File | What it is |
|---|---|
| `ingest-flow.md` | **Source of truth for the pipeline.** Six stations, every decision rule, field-conflict policy, suppression logic, open items, decisions log |
| `hive-dispatch-agent.md` | Living contract with the Hive dispatch agent: the two JSON contracts, safety rules, and the agent runbook (§5) |
| `hive-gtm-hub-spec.md` | Handoff spec for the hive repo — `gtm_hub` toolkit registry entries, decision record, acceptance criteria. Hive-side work is out of scope in gtm-hub sessions |

## The fleet (WP13)

Fleet management for the Smartlead mailbox pool — connect, warm, BCC, shared
pool and staggered schedules (`context/process/10-smartlead-migration.md`
§4, design package 4).

- Six commands: `python3 -m tools.ingest.fleet connect --csv <path> [--apply]
  [--no-warmup]`, `... fleet warm [--apply]`, `... fleet bcc [--apply]`,
  `... fleet limits [--apply]`, `... fleet report` and `... fleet
  oauth-status` (the last two are always read-only) — plus the fixture
  suite, `python3 -m tools.ingest.test_fleet`.
  `--no-warmup` is for a vendor mailbox already warming under the vendor's
  own tool — it sends `warmup_enabled: False` alone on the create call,
  never Smartlead's own warmup settings, so the two never double-send.
- **Fixed 2026-09-17 (pre-live-run verification) — `credentials_body()`
  sent field names Smartlead's `POST /email-accounts/save` does not
  document.** It built `smtp_user`/`smtp_password`/`imap_user`/
  `imap_password` and `first_name`/`last_name` — none of which appear in
  any published Smartlead example. Verified against
  api.smartlead.ai/api-reference/email-accounts/add-smtp,
  api.smartlead.ai/quickstart, api.smartlead.ai/guides/email-warmup,
  smartlead.readme.io/reference/create-an-email-account, and the OpenAPI
  mirror at raw.githubusercontent.com/api-evangelist/smartlead-ai (all
  fetched 2026-09-17): every documented example sends ONE `user_name`/
  `password` pair (used for both SMTP and IMAP) and a single `from_name`
  string — which is a REQUIRED field (the docs' own 400 example is
  literally `{"error": "from_name is required"}`), so every one of the
  220 planned connects would likely have 400'd on a missing required
  field, not merely mis-set IMAP as the original finding suspected. Fixed:
  `credentials_body()` now maps `smtp_user`->`user_name`,
  `smtp_password`->`password`, `first_name`+`last_name`->one `from_name`,
  and sends `type: "SMTP"` explicitly; `imap_host`/`imap_port` were
  already correct and are unchanged. The CSV's own 11 `CREDENTIAL_COLUMNS`
  are UNCHANGED — this only touched the outgoing POST body. **Where SMTP
  and IMAP logins genuinely differ, the row now stops
  `fleet:imap_user_differs`** rather than guessing a write-side field
  name: Smartlead's add-smtp reference page mentions an optional IMAP
  override in prose only ("if different from SMTP"), its READ-side schema
  exposes `imap_username`/`imap_password`/`is_different_imap_account`, but
  no worked example anywhere shows the WRITE-side field's real name, and
  the older readme.io schema omits any IMAP override at all — `fleet.
  imap_mismatch()` is the new pure check, run in `cmd_connect`'s
  `credentials` stage before `save_smtp_account` is ever called.
  `smartlead.to_account()` also gained a fallback: it now reads `from_name`
  directly when no `first_name`/`last_name` pair is present (the shape the
  fixed `credentials_body()` now sends and — per the docs above — the only
  shape Smartlead's own account object actually documents), so a mailbox
  this repo just connected doesn't read back as sender-name-less and get
  wrongly excluded by `smartlead_pool`'s `pool:no_sender_name` check.
  `python3 -m tools.ingest.test_fleet`: 45 checks (41 + 4 new). `python3 -m
  tools.ingest.test_smartlead`: 38 (unchanged function count; two new
  assertions added inside the existing `test_account_remap`). **A live
  one-mailbox `fleet connect --apply` test is still needed before the
  220-row run** — this fix is grounded in Smartlead's public docs, not a
  live round trip, and two things stay genuinely open: (a) whether the
  POST response is flat (as this repo's fixtures assume) or wrapped under
  `data`/`email_account` (both shapes appear across different Smartlead
  doc pages) — `save_smtp_account`'s `to_account(resp or {})` assumes flat
  and was not changed, since fixing an envelope shape on no live evidence
  risks trading one guess for another; and (b) whether `warmup_enabled`
  needs to ride on the create call at all (readme.io says it defaults to
  `false` if omitted, matching this package's two-phase connect-then-
  `fleet warm` design, so it was deliberately left off `credentials_body`'s
  output). See `context/research/smartlead-mailbox-connect-2026-09-17.md`
  for the fuller citation trail this fix is built on.
- **Fixed 2026-09-18 (live pilot failure, corrects the 2026-09-17 entry
  above) — `warmup_enabled` is REQUIRED on `POST /email-accounts/save`,
  not optional-defaulting-to-false as readme.io implied.** The live
  one-mailbox-then-13-mailbox pilot the 2026-09-17 fix called for
  (`tools/ingest/runs/2026-09-17-pilot-connect-apply.json`) ran
  `fleet connect --apply` for real and got a 400 on all 13/13: `{"error":
  "\"warmup_enabled\" is required"}`. Confirmed against
  api.smartlead.ai/api-reference/email-accounts/add-smtp's own worked
  examples (fetched 2026-09-18): every one sends `warmup_enabled`,
  `total_warmup_per_day`, `daily_rampup`, and (the quickstart example)
  `reply_rate_percentage` on the SAME create call, never as a later,
  separate `fleet warm` step. Fixed: `credentials_body()` now always
  merges a warmup dict into the save body — `cmd_connect` passes
  `config['warmup']` by default, or `{'warmup_enabled': False}` alone via
  the new `--no-warmup` flag (for a vendor mailbox pre-warmed by the
  vendor's own tool — never run two warmup engines on one mailbox at once,
  per `context/research/smartlead-mailbox-connect-2026-09-17.md` §4).
  Also fixed in the same pass: `DEFAULT_WARMUP_CONFIG['daily_rampup']`
  was `True` (a bool) where the docs' own example sends the integer `2`
  ("daily increase in warmup email count") — that research note (line 79)
  had already flagged this as suspect; now `2` everywhere the constant is
  read, `fleet warm` included. **`tools/ingest/fleet_config.json`'s own
  checked-in `daily_rampup: true` was NOT touched — it is outside this
  fix's file scope — so a live run today would still send the boolean via
  that file's override unless someone corrects it there too**; every test
  that asserts an exact warmup body now passes its own isolated `config`
  rather than reading that file, so the test suite no longer masks this.
  Also fixed: `type` was hardcoded `"SMTP"` on every save; it's now
  derived per-row from `smtp_host` by the new `smtp_type()` helper —
  `smtp.gmail.com` -> `"GMAIL"`, `smtp.office365.com` -> `"OUTLOOK"`, any
  other host -> `"SMTP"` — matching the add-smtp doc's three named
  "Configuration Examples" (Gmail, Outlook/Office 365, Custom SMTP) and
  its field description's own valid-values list (`GMAIL`, `OUTLOOK`,
  `SMTP`). `python3 -m tools.ingest.test_fleet`: 49 checks (45 + 4 new
  tests). `python3 -m tools.ingest.test_smartlead`: 38, unchanged — this
  fix never touched `save_smtp_account`'s pass-through body, only what
  `fleet.py` builds before calling it.
- **OAuth mailboxes are connected by hand in the Smartlead UI, never by this
  code.** `SmartleadProvider.save_oauth_account` exists and is deliberately
  unused; `fleet.py` only ever REPORTS how many remain. A test asserts the
  string `save_oauth_account` never appears in `fleet.py`.
- **`tools/ingest/fleet_credentials.csv` is never committed and never
  logged.** `fleet connect` refuses to read any path that
  `git check-ignore` does not report as ignored, and no report or log line
  ever carries a password, only the address. **Fixed, corrected 2026-09-16
  (was: OPEN ISSUE, flagged for Luka: the root `.gitignore` did not
  actually ignore this path).** Verified 2026-09-15 the gap was real
  (`git check-ignore -v tools/ingest/fleet_credentials.csv` exited 1); the
  root `.gitignore` now lists `tools/ingest/fleet_credentials.csv` (line 9,
  confirmed live 2026-09-16), so `fleet connect` no longer refuses on this
  ground.
- **`fleet connect` only ever writes the BCC on a mailbox it JUST
  created via `save_smtp_account`.** An OAuth mailbox or an already-connected
  SMTP mailbox never goes through that path and stays without
  `crm@naironai.com` forever unless something else backfills it — that's
  `fleet bcc`: it walks every mailbox `provider.accounts()` already knows
  about and writes the BCC onto whichever ones don't have it yet
  (`fleet:bcc_already_set` flags the ones that already do). Run it after any
  batch of OAuth mailboxes gets clicked through in the UI.
- **The pool readiness rule lives in exactly one function**,
  `fleet.smartlead_pool()`; `instantly_setup.active_pool()` delegates to it
  on the Smartlead path. Admission needs `days_in_warmup >= 14` AND a good
  reputation AND a sender name AND `crm@naironai.com` on the mailbox — BCC
  lives on the mailbox, and a campaign's BCC is the INTERSECTION of its
  senders', so one mailbox without it breaks every campaign it joins.
- **A campaign's BCC is set once per mailbox, never per campaign** (design
  §4.4), which is why `REQUIRED_BCC` moved into the fleet.
- **`fleet_config.json`'s `pool` and `schedule` blocks are actually read**
  (fixed 2026-09-15 review — `load_config` used to return only
  `{"warmup", "bcc"}` and silently drop both, so nothing in the file had any
  effect on either). `load_config()` now returns them verbatim under
  `config["pool"]`/`config["schedule"]`; `instantly_setup.active_pool`'s
  smartlead branch and `fleet.cmd_report` both read `config["pool"]`,
  `instantly_setup.desired_schedule_smartlead` reads `config["schedule"]`
  for `base_start`/`offset_minutes`/`slots`/`end_hour`/`timezone`. Change
  the file, not the code — that was always the intent.
- **Schedules are staggered by POSITION AMONG SURVIVING CAMPAIGNS, never
  the raw sheet row** (fixed 2026-09-15 review). The Campaigns tab is
  sparse — blank lane-separator rows between sections — so two campaigns
  `slots` apart on the SHEET can be adjacent among campaigns that actually
  survive to `configure`; keying the stagger on the sheet row number wraps
  `% slots` and collides (measured live: 33 distinct start times for 35
  campaigns, two pairs sharing a start on the shared mailbox pool — exactly
  the concurrent-trigger conflict the stagger exists to prevent, design
  §4.3). `smartlead_run` now calls `desired_schedule_smartlead(position,
  ...)` where `position` is `enumerate(surviving)`'s index, not the tab row.
  `start_hour` = `base_start` + (position % slots) × `offset_minutes`,
  tuned in `fleet_config.json`'s `schedule` block (see above — those keys
  are now actually wired in).
- **Superseded 2026-09-16, this package used to never write
  `days_of_the_week`.** At the time this was written, WP11's smoke
  (`runs/2026-09-15-smartlead-smoke-9.json`, q5) had proved only that `[1]`
  round-trips and had NOT settled 0=Sunday vs 1=Monday, so the schedule
  write omitted the key entirely. **That question is now resolved**: the
  live `wp12-apply` run hit a `"days_of_the_week" is required"` 400, which
  forced the resolution documented in the WP12 section above (§7 Q5
  RESOLVED against Smartlead's own published reference: `0=Sunday`,
  `SMARTLEAD_WEEKDAYS_MON_FRI = [1,2,3,4,5]`). `build_smartlead_config`'s
  schedule now always carries `days_of_the_week`. This fleet package's own
  schedule write should be re-checked against that constant rather than
  continuing to omit the key on the old "unresolved" reasoning. Flagged
  here since fixing it is outside this file-scope note's own edit, not
  guessed at.
- **`instantly_setup.py` is now two-provider** despite its name
  (`--provider instantly|smartlead`); renaming it is WP15's call, not a bug.
- **`_print_report` handles both provider shapes.** Instantly's `changed`
  entries are `{field, before, after}` triples; Smartlead's `changed` is
  `[schedule_patch]`, the flat desired-schedule body with no `field` key —
  printing it used to `KeyError` on `ch['field']` the moment the Smartlead
  pool went non-empty, AFTER the pool/schedule writes had already landed but
  BEFORE the run report was written (`_main_smartlead` prints before it
  persists). Fixed 2026-09-15 review: `_print_report` now renders a
  no-`field` `changed` entry as the whole patch on one line instead of
  assuming Instantly's shape.
- **`fleet.py` never calls `provider.activate()` and never pushes a lead.**
  Activation and leads are WP15 cutover's job.
- **A duplicate email in the credentials CSV stops that row, not the whole
  run** (fixed 2026-09-15 review). A second row for an email already
  arrived this run used to reuse that email as the ledger row id a second
  time, and `Stage.arrive` raises on that — uncaught, it killed `cmd_connect`
  before any report was written. `fleet:duplicate_email` is the stop code;
  the repeat row gets its own id (`row<n>:<email>`) so the ledger never sees
  two arrivals of one id, and the first occurrence is unaffected.

**Review fixes, 2026-09-15 (WP13 package, second pass).** Five confirmed
findings, and where each landed:

- **`fleet warm` used to configure zero mailboxes, ever.** `cmd_warm` skipped
  any account where `acct.warmed` was true, but `warmed` (`smartlead.
  to_account`) means "warmup is switched on at all"
  (`warmup_status in ('ACTIVE', ...)`), never "is configured the way
  `fleet_config.json` says" — and the package's own fixtures made that EVERY
  mailbox (`/email-accounts/save`'s own recorder defaults a new mailbox to
  `warmup_status: 'ACTIVE'`). So design §4.2's actual settings
  (`total_warmup_per_day`, `daily_rampup`, `reply_rate_percentage`) were
  never POSTed to a single mailbox, and the `days_in_warmup >= 14` pool gate
  was measuring a ramp nobody had ever tuned — with nothing in the report
  saying so (`fleet:already_warm` read as a success). Fixed: `cmd_warm` now
  calls `set_warmup` on every HEALTHY mailbox regardless of `acct.warmed` —
  it's a config POST, not a restart action, so re-applying it to an
  already-warming mailbox is safe. `fleet:already_warm` stays as an
  informational flag (a mailbox that walked in already on is still worth
  knowing about) and the row's `result` reads `reconfigured` instead of
  `already_warm` so a report can tell the two cases apart.
  `test_warm_reapplies_config_even_when_already_warm` is the regression
  lock.
- **A duplicated Smartlead id in column K crashed the whole `instantly_setup`
  Smartlead run.** Two tab rows sharing one column-K id both survived
  `_smartlead_discover_ids` (each individually present in the workspace's
  live ids) and then hit an uncaught `LedgerError` the moment
  `smartlead_run`'s `configure_stg.arrive([sid for ... in surviving])` saw
  the same id arrive twice — no report written, and `campaigns_report[sid]`
  would have silently overwritten the first row's entry with the second's
  had the crash not happened first. `campaign_reconcile.py` already has a
  dedicated `check:shared_id` for exactly this state; `instantly_setup.py`
  did not. Fixed: `_smartlead_discover_ids` now tracks which ids it has
  already let through THIS run and stops a repeat `setup:shared_smartlead_id`
  (new code, `VOCABULARY["discover"]`) rather than letting it reach
  `configure` at all — `surviving` can never carry a duplicate id again.
  Regression lock at both levels: the unit test ("a shared column-K id no
  longer crashes discover") and an end-to-end `smartlead_run` test ("a
  shared column-K id survives a full smartlead_run").
- **WP13 never wrote the per-mailbox `signature` WP12's copy needs.**
  `copy_doc.py` stripped `{{accountSignature}}` from every campaign on the
  documented promise that "the real `signature` goes on each mailbox in
  WP13" (see WP12's section above) — nothing in this package ever wrote one,
  and nothing surfaced the gap. Fixed, within this package's file list only:
  `fleet_credentials.csv` gained an OPTIONAL `signature` column (like
  `daily_limit` — a blank cell defers, it never blocks a connect), so
  `credentials_body` now includes a real `signature` on every NEW SMTP
  mailbox `cmd_connect` creates. `fleet.smartlead_pool()` (and, through it,
  `instantly_setup.active_pool`'s smartlead branch — new
  `VOCABULARY["pool"]` entry `pool:no_signature`) now excludes any mailbox
  with no `signature` set, the same way it already excludes one with no
  `from_name` or no BCC — a mailbox connected before this column existed,
  or an OAuth mailbox, holds itself out of the shared pool instead of
  sending sign-off-free mail silently. **OPEN ISSUE for whoever owns
  `smartlead.py` next:** backfilling a signature onto an ALREADY-connected
  mailbox (every OAuth box, or an SMTP box connected before this column
  existed) needs a provider write method there — the `signature` equivalent
  of `set_account_bcc` — which does not exist and is out of this package's
  file list to add. Until it does, `fleet.py` has no backfill command for
  signature the way `fleet bcc` backfills BCC.
- **The campaign pool is Google-only (Luka 2026-10-09: "keep microsoft out
  completely").** `fleet_config.json` `pool.platforms_allowed: ["google"]`
  is read by `fleet.smartlead_pool` (via `instantly_setup.active_pool`,
  `referrals.prod_senders`, `fleet report`, `cutover check_fleet`) and is
  checked FIRST: any other `platform_of` family stops
  `pool:platform_not_allowed`, however warm. Warm-up never reads it, so the
  80 Microsoft mailboxes keep warming. A mailbox with neither `type` nor
  `smtp_host` reads `other` and is excluded too (all 143 live ones resolve).
  Live check 2026-10-10 (`runs/2026-10-10-ms-out-check.json`): 0 Microsoft
  mailboxes on any campaign. Removing the key restores every platform.
- **`oauth-status` crashed on a repeated or blank email in the expected-
  mailbox file.** `cmd_oauth_status` arrived every row under its bare
  (lowercased) email; a second row for the same address (this file is meant
  to hold up to 147 restored M365 addresses assembled by hand or export,
  where a duplicate row is ordinary) reused that rid and hit `Stage.
  arrive`'s "row arrived twice" `LedgerError`, uncaught; two blank-email
  rows collided on the identical rid `""` the same way, and the stop for a
  single blank row named no mailbox at all. Fixed exactly like `cmd_connect`
  already fixed the credentials-CSV version of this bug: every row gets a
  positional identity (`row<n>:<email>` / `row<n>:<blank>`), and a real
  (case-folded) duplicate stops under its own new code,
  `fleet:oauth_duplicate_email`, rather than crashing.
  `test_oauth_status_survives_a_duplicate_and_two_blank_rows` is the
  regression lock.
- **`fleet bcc --apply` (and the bcc step inside `cmd_connect`) could not
  have caught a full-object-upsert bug on `/email-accounts/save`.**
  `set_account_bcc` POSTs `{"id", "bcc"}` to the SAME route
  `save_smtp_account` uses to CREATE a mailbox with a full body, and
  `smartlead.py`'s own docstring says whether a partial body there MERGES
  or UPSERTS the whole object is unverified against the live API — no fleet
  has existed yet to test it against, and the old `_Recorder` test double
  hard-coded the merge assumption, so nothing in the suite could ever have
  caught the other case. Fixed, without touching `smartlead.py` (out of
  this package's file list): `cmd_connect` and `cmd_bcc` now independently
  prove, per write, that no other field on the account got blanked
  (`fleet._blanked_by_write` — generic and field-name-agnostic, so it never
  assumes which keys Smartlead's own GET happens to return) rather than
  trusting `set_account_bcc`'s own bcc-only, email-keyed read-back alone.
  The row that reveals it stops `fleet:bcc_write_unsafe`; every other row
  THIS RUN is refused rather than risked — `cmd_bcc` stops the rest
  `fleet:bcc_skipped_unsafe_route` (its whole job is this one write, so a
  refused write is a stop), `cmd_connect` instead flags the rest
  `fleet:bcc_not_set` and still connects them, since account creation
  itself is a separate, unaffected write. This check only runs under
  `--apply` — nothing was actually written in dry run, so there is nothing
  real to compare. **OPEN ISSUE for whoever owns `smartlead.py` next:**
  prove `/email-accounts/save`'s real partial-body semantics against one
  throwaway mailbox before `fleet bcc --apply` ever runs against the real
  150-220 box fleet (147 of them restored OAuth M365 boxes), and consider
  giving `set_account_bcc` a body built from the account's own current
  fields (or a real dedicated BCC route, if Smartlead ships one) instead of
  `{"id", "bcc"}` alone. Regression lock:
  `test_bcc_write_detects_full_overwrite_and_stops_before_corrupting_the_rest`
  and `test_connect_detects_unsafe_bcc_write_and_stops_writing_it`, both
  built on a new `_Recorder(bcc_overwrite_emails=...)` mode that simulates
  exactly this bug.
- **Fixed 2026-09-18 (live pilot failure, resolves the OPEN ISSUE directly
  above) — `set_account_bcc` now uses Smartlead's own dedicated update
  route, in `smartlead.py`, and the open question about `/email-accounts/
  save`'s partial-body semantics is moot because that route is no longer
  used for an update at all.** Live failure:
  `tools/ingest/runs/2026-09-17-pilot-connect-apply-2.json` — after 8
  Google mailboxes saved fine, `set_account_bcc`'s `{"id", "bcc"}` POST to
  `/email-accounts/save` 400'd `"from_name" is required"` on every one:
  the CREATE route requires a FULL body even when `id` is present, it does
  not partial-update. Smartlead documents a separate, dedicated update
  endpoint for exactly this — `POST /email-accounts/{id}` (no `/save`
  suffix), all fields optional, omitted fields unchanged, no SMTP/IMAP
  credentials ever required (api.smartlead.ai/api-reference/email-accounts/
  update, fetched 2026-09-18; corroborated by helpcenter.smartlead.ai/en/
  articles/125's own endpoint list and the api-evangelist OpenAPI mirror's
  `POST /v1/email-accounts/{account_id}` operation) — `set_account_bcc`
  now calls that, body `{"bcc": "..."}` alone. `credentials_body()` (this
  file's own module) also now sends `bcc` on the SAME create call
  (`POST /email-accounts/save` documents `bcc` as a real field on that
  route too), defaulting to `REQUIRED_BCC`, so a brand-new mailbox never
  depends solely on the separate write to become sendable — `cmd_connect`
  passes `config["bcc"]` through and still calls `set_account_bcc`
  afterward as a read-back proof, now safe against the corrected route.
  **A second, independent bug surfaced by the live verification, also
  fixed in `smartlead.py`:** `to_account`'s BCC read was looking at the
  wrong field — the live `GET /email-accounts/` row carries the value
  under `bcc_email`, never a bare `bcc` key; every fixture in this repo
  happened to use `bcc` on both read and write, which is why this went
  unnoticed until a real GET was read against `luka@getnairon.com` right
  after the write. `to_account` now reads `bcc` when present (unchanged
  fixture behaviour) and falls back to `bcc_email`. **Live-verified**: all
  8 already-connected Google mailboxes
  (`luka@getnairon.com`/`luka.eric@getnairon.com`/`lukaeric@getnairon.com`/
  `l.eric@getnairon.com`/`luka.e@getnairon.com`/`luka@naironteam.com`/
  `luka.eric@naironteam.com`/`lukaeric@naironteam.com`) now read
  `bcc == ("crm@naironai.com",)` through `provider.accounts()`, and a
  second `fleet bcc --apply` run reports `already_set` for all 8 with zero
  writes issued — confirming both the write and the read-back are correct
  and idempotent (`tools/ingest/runs/2026-09-17-pilot-bcc-2.json`,
  `-pilot-bcc-3.json`). `python3 -m tools.ingest.test_smartlead`: 40
  checks (38 + 2 new: the dedicated-route body shape, the `bcc_email`
  read-back fallback). `python3 -m tools.ingest.test_fleet`: 51 checks
  (49 + 2 new: `bcc` on the create body, `credentials_body`'s comma-joined
  multi-address format) — the `_Recorder` test double's bcc-route
  simulation moved from `/email-accounts/save` to the new
  `/email-accounts/{id}` path, keeping the `bcc_overwrite_emails`
  corruption-detector regression tests meaningful against the route that's
  actually used now.

**Adopted 2026-09-18 — the fleet is now provider-platform-specific, not one
flat number.** Config, never code constants: `fleet_config.json` gains a
`platforms` block (`google`/`microsoft`, each with `min_days_in_warmup`,
`entry_limit`, `ramp_step`, `ramp_every_days`, `target_limit`); `pool.
min_days_in_warmup` stays as the fallback threshold for `other` (a mailbox
neither Google nor Microsoft) and for any platform absent from `platforms`.

- **`fleet.platform_of(raw_account)`** (pure) is the one place a connected
  account's platform is decided: `smtp_host == 'smtp.gmail.com'` OR
  Smartlead's own `type == 'GMAIL'` -> `'google'`; `smtp_host ==
  'smtp.office365.com'` OR `type == 'OUTLOOK'` -> `'microsoft'`; else
  `'other'`. Reuses `smtp_type`'s own host match rather than a second
  literal comparison — `smtp_type` is only consulted when a host is
  actually present, since `smtp_type("")`'s catch-all `"SMTP"` carries no
  platform signal on its own. The `type` check exists independently of the
  host so an OAuth-connected mailbox (no `smtp_host` this module ever
  wrote) still resolves.
- **Pool admission is now per-platform.** `fleet.smartlead_pool` takes a
  `platforms` dict; each account's own `min_days_in_warmup` comes from its
  platform's entry (Google 14 days, Microsoft 21 — Microsoft's own
  reputation signal takes longer to trust, which is why the flat number
  moved), falling back to the `min_days` param (`pool.min_days_in_warmup`)
  for `other`. The stop reason is still `pool:warmup_incomplete` — only
  the threshold and the detail change; `warmup_ready` gained an optional
  `platform` kwarg purely to name the platform and its threshold in that
  detail (`"days_in_warmup 15 < 21 for platform 'microsoft' (needs 21+
  days)"`), with every pre-existing caller that never passes it getting
  the exact same string it always has. `fleet.cmd_report` and
  `instantly_setup.active_pool`'s smartlead branch both thread
  `config['platforms']` through — the pool rule still lives in exactly one
  function.
- **`fleet limits [--apply]`** — a new subcommand, dry run by default like
  every other write-capable one in this file. For each connected,
  platform-admitted account it computes `fleet.ramp_limit(days_in_warmup,
  platform_cfg)` = `min(target_limit, entry_limit + ramp_step *
  floor(max(0, days_in_warmup - min_days_in_warmup) / ramp_every_days))`
  and, under `--apply`, writes it via the new
  `SmartleadProvider.set_daily_limit(email, limit)` — the SAME dedicated
  update route `set_account_bcc` uses (`POST /email-accounts/{id}`), field
  `message_per_day`. An account younger than its platform's
  `min_days_in_warmup` is not admitted to the pool yet — its current limit
  is left alone and it stops `fleet:not_admitted` (new code). An account
  on a platform with NO `platforms` entry (today, `other`) has no ramp
  curve to compute from — passed and flagged `fleet:no_platform_config`
  (new flag), not stopped, since this is a config gap, not a per-account
  problem. A desired limit equal to the current one is passed and flagged
  `fleet:limit_already_set` (new flag), no write issued — idempotent by
  construction, proven by a same-recorder two-pass test
  (`test_limits_apply_writes_message_per_day_and_is_idempotent_on_rerun`).
  A failed write stops `fleet:limits_failed` (new code), vendor text kept
  verbatim, same posture as every other write-failure code in this file.
  Ledgered, run-reported, and prints a table: `email  platform=…  days=…
  current=…  desired=…  result=…`.
- **`set_daily_limit`'s read-back tolerates either field spelling landing.**
  `smartlead.py`'s own precedent (the `bcc`/`bcc_email` read/write split
  documented above) means a write-side field name is not guaranteed to be
  the read-side one — `set_daily_limit` writes `message_per_day` and
  accepts the value landing under EITHER `Account.daily_limit`
  (`max_email_per_day`, checked first by `to_account`) or a raw
  `message_per_day` key, rather than assuming which one a live GET
  actually echoes back. Unconfirmed against the real API — no live
  `fleet limits --apply` has run yet.
- **`inboxkit_export.py` gains `--daily-limit-google`/`--daily-limit-
  microsoft`**, overriding the uniform `--daily-limit` for a mailbox on
  that platform only, keyed off the InboxKit mailbox's own `platform`
  field (`GOOGLE`/`MICROSOFT`, the same field `PLATFORM_HOSTS` already
  keys off). Neither flag given keeps the exact pre-existing uniform
  behaviour — this is opt-in, never a new default, so existing invocations
  never change output. Intended invocation once the fleet's platform mix
  is known: `python3 -m tools.ingest.inboxkit_export --workspace <uid>
  --daily-limit-google 10 --daily-limit-microsoft 5` (dry by default,
  `--write` to actually export).
- **`campaign_reconcile.build_smartlead_config`'s desired settings now
  include `enable_ai_esp_matching: True`.** `--provider smartlead --apply`
  will turn it on for every campaign (create AND adopt); `enable_ai_esp_
  matching` was already a real `smartlead.SETTINGS_FIELDS` member, so this
  rides the existing generic write/verify plumbing with no other code
  change — the create path's `settings_cfg` GET-back-and-`_write_verified`
  loop, and the adopt path's own per-field diff against the live GET's
  raw body, both pick it up automatically. **Gotcha this unlocks:**
  Smartlead's ESP matching is a PREFERENCE, not a hard filter — once
  matched leads run out, surplus non-matching mailboxes still send. This
  means Microsoft sender capacity must stay BELOW the Microsoft-hosted
  lead inflow (the ramp curve's lower `entry_limit`/`target_limit` above
  is part of why), or the "preference" quietly stops mattering and every
  mailbox sends regardless of ESP match. `--apply` was never run for this
  change; the selftest's adopt scenario proves the read-back diff patches
  the field on for a live campaign that predates it
  (`campaign_reconcile --selftest`, 398 checks).

## The InboxKit export

`inboxkit_export.py` turns InboxKit's mailbox API into `fleet.py`'s own
`fleet_credentials.csv` shape, so a pilot fleet provisioned in InboxKit
reaches `fleet connect` without a hand-typed CSV.

```bash
python3 -m tools.ingest.test_inboxkit_export         # 16 checks (12 + 4 platform-override), fixtures only, no network
python3 -m tools.ingest.inboxkit_export --selftest   # same 16, via the CLI entry point
set -a && . ./.env && set +a && python3 -m tools.ingest.inboxkit_export \
    --workspace <uid> [--status active] [--daily-limit N] \
    [--daily-limit-google N] [--daily-limit-microsoft N] [--label X]   # dry by default
# add --write to actually create --out (default tools/ingest/fleet_credentials.csv)
```

**`--daily-limit-google`/`--daily-limit-microsoft` (adopted mailbox-fleet
plan, 2026-09-18)** override `--daily-limit` for a mailbox on that platform
only — `build_row` picks the override by the InboxKit mailbox's own
`platform` field (`GOOGLE`/`MICROSOFT`), never a second lookup. Neither
flag given is BYTE-IDENTICAL to the pre-existing uniform behaviour — this
was a deliberate choice over defaulting to google=10/microsoft=5
automatically, to avoid surprising an existing invocation that only ever
passed `--daily-limit`. Once the fleet's platform split is known, the
intended invocation carries both: `--daily-limit-google 10
--daily-limit-microsoft 5`.

- **Two ledger stages, `mailboxes` then `credentials`, own vocabulary
  (`reasons.INBOXKIT_REASONS`/`FLAGS`, an `export:` prefix — never `fleet:`,
  since a row this module writes still has to survive `fleet connect`'s own
  checks untouched).** `mailboxes` passes a row only when InboxKit's own
  `status == 'active'` AND `platform` is one this module knows a documented
  SMTP/IMAP host pair for (`export:not_active` / `export:platform_unsupported`
  otherwise); `credentials` passes only when `show-credentials` actually
  returned a usable secret (`export:no_credentials` / `export:api_error`
  otherwise).
- **Dry by default, exactly `fleet.py`'s posture: `--write` is the only
  thing that writes.** Without it the run reports the stage table and the
  count it would export, and touches no file. The output path also goes
  through the same `git check-ignore` guard `fleet connect` runs on its
  INPUT csv (`fleet._gitignore_guard`, reused, not reimplemented) — refuses
  to write anywhere not gitignored.
- **A credential never reaches a print, an exception message, or the run
  report.** The report's `extra` carries counts and a path only
  (`listed`, `mailboxes_passed`, `credentials_passed`, `written`,
  `out_path`); the printed stage table names a `uid` and a reason, never a
  secret; `InboxKitError` messages carry vendor text but never a
  credential (the credentials endpoint's own body is never echoed back
  whole).
- **Live-verified 2026-09-17 against workspace
  `da5d0fb6-a59d-433a-915f-28a44e56f5b6`, three findings that corrected the
  task's own brief:**
  - **The real `platform` enum is bigger than the docs' response-schema
    page documents.** `docs.inboxkit.com`'s "List mailboxes" response
    schema names only `GOOGLE`/`MICROSOFT`; a live 400 on the list call
    itself reads `"platform must be one of [GOOGLE, MICROSOFT, AZURE,
    SMTP]"` — confirming the task's own `AZURE`/`SMTP` example was correct
    even though the docs page alone wouldn't have shown it.
    `PLATFORM_HOSTS` still only maps `GOOGLE`/`MICROSOFT` (the only two
    with a documented SMTP/IMAP host pair); `AZURE` and `SMTP` mailboxes
    stop `export:platform_unsupported` rather than guess a host pair.
  - **The list request's own `platform` field 400s on an empty string** —
    it must be a valid enum value or omitted entirely, never `""`. Fixed:
    `list_mailboxes` only sends `platform` when a caller actually filters
    by it, the same posture `status` already had.
  - **A bare `Python-urllib` User-Agent trips Cloudflare's bot-signature
    check** — a 403 `"Error 1010: Access denied"` with every other header
    correct. Fixed by sending the same `USER_AGENT = "gtm-hub-dispatch/1.0"`
    literal `smartlead.py` already sends.
- **A live mailbox's own JSON has no bare `email` field** — confirmed
  against workspace `da5d0fb6-a59d-433a-915f-28a44e56f5b6`'s real response,
  field names: `_id, createdAt, dns_propagation_status, domain_name,
  first_name, forwarding_email, is_admin, last_name,
  mailbox_reactivation_status, mailbox_update_status, platform,
  prepaid_until, profile_picture, renewal_cycle, renewal_date,
  renewal_status, sequencer_status, sequencers, status, tags, uid,
  updatedAt, username` — `mailbox_email()` builds `username@domain_name`
  (honouring a bare `email` key if a future response ever carries one).
  `show-credentials` on a live `processing` mailbox 400s outright
  (`{"error":true,"message":"Mailbox is not active yet..."}`) rather than
  returning empty fields — never actually reached in practice, since the
  `mailboxes` stage already gates every non-`active` row out before a
  credentials call is ever made, but confirms `export:api_error`'s
  exception-catching path is the right one for it, not
  `export:no_credentials`.
- **Live dry run, workspace `da5d0fb6-a59d-433a-915f-28a44e56f5b6`
  (`tools/ingest/runs/2026-09-17-pilot-final.json`): 13 of 13 pilot
  mailboxes stopped `export:not_active`** (`scheduled` / `processing` /
  `configuring_dkim`), balanced, exit 0 — expected, since the pilot fleet
  was still provisioning at the time of this run. Re-run once the fleet
  reports `active` to actually reach the `credentials` stage.

## Fleet order — Cloudflare + InboxKit domain/mailbox ordering (2026-09-18)

`fleet_order.py` turns the manual 2026-09-17 pilot steps (buy a domain on
Cloudflare Registrar, point it at a placeholder + 301 redirect, extend the
InboxKit-scoped DNS token, connect it in `user_cloudflare` mode, buy its
mailboxes, wait for them to go `active`, soften DMARC to `p=none`) into one
ledgered, dry-run-by-default command. Sits downstream of nothing and
upstream of `inboxkit_export.py` — this module stops once mailboxes exist
and DMARC is softened; turning a bought fleet into `fleet.py`'s own
credentials CSV is still `inboxkit_export.py`'s job.

```bash
python3 -m tools.ingest.test_fleet_order              # 52 checks, fixtures only, no network
python3 -m tools.ingest.fleet_order --selftest        # same, via the CLI entry point
set -a && . ./.env && set +a && python3 -m tools.ingest.fleet_order check --plan p.json
# every stage name is its own subcommand (check/register/zone/token/connect/
# buy/await/dmarc) — sugar for `run --only <stage>`. `run` also takes
# `--only <stage>` and `--from <stage>` to resume a partially completed
# batch. Every stage but `check` is a no-op without --apply and prints what
# it would do; `check` always runs live (read-only, free).
```

- **HARD RULE for any agent working in this module: never run it with
  `--apply`.** A Cloudflare registration is $10.46 and non-refundable; an
  InboxKit mailbox purchase spends real wallet credits. `check` is the only
  stage safe to run live unconditionally (read-only, free) — it was proven
  against the real API 2026-09-18 (see below).
- **One ledger row per DOMAIN at every stage** (`reasons.ORDER_STAGES` /
  `ORDER_REASONS` / `ORDER_FLAGS`, an `order:` prefix, kept out of the main
  `REASONS`/`FLAGS` dicts for the same reason `INBOXKIT_REASONS` etc. are —
  `test_ledger.test_vocabulary_shape` pins those keys to
  `INGEST_STAGES | DISPATCH_STAGES`). A domain's mailboxes ride inside its
  own `buy`/`await` calls rather than getting their own row — InboxKit's own
  `mailboxes/buy` and `mailboxes/list` are already domain-batched.
- **Every stage past `check` is idempotent by design, checked with a live
  READ before any write is even considered under `--apply`:** a domain whose
  zone already exists is never re-registered (`order:already_registered`);
  DNS records/redirect rules already present are skipped
  (`order:zone_already_ready`); a token already covering every needed zone
  is left alone (`order:token_already_covers`); a domain InboxKit already
  lists as connected is skipped (`order:already_connected`); mailboxes that
  already exist are never re-bought (`order:already_bought`); a DMARC record
  already at `p=none` is left alone (`order:already_p_none`).
- **`buy` checks the wallet balance ONCE, before any purchase call, and
  stops the WHOLE stage `order:insufficient_credits`** if
  `credits_remaining < 3 * mailboxes_needed` — never places a partial order
  and runs the wallet dry mid-batch. `3` credits/mailbox came off the
  pilot's own account response
  (`tools/ingest/runs/2026-09-17-inboxkit-pilot-order.json`:
  `credits_per_google_mailbox` and `credits_per_ms_outlook_mailbox` were
  both `3`).
- **`rewrite_dmarc_policy` reproduces the pilot's own recorded before/after
  strings byte-for-byte** (`tools/ingest/runs/2026-09-18-pilot-dmarc-none.json`)
  — splits on `;`, rewrites only the tag named exactly `p` (never `sp`),
  every other tag (rua, ruf, pct, ...) passes through untouched.
- **Live-verified 2026-09-18 against the real Cloudflare API, `check` stage
  only** (`tools/ingest/runs/2026-09-18-fleet-order-check-proof.json`):

  ```
  domain  platform  registrable  registered  zone  redirect  token  connected  bought  active  dmarc
  google.com  google  false (domain_unavailable)  None  None  None  None  None  None  None  None
  nairon-fleet-order-check-2026.com  google  True  None  None  None  None  None  None  None  None
  ```

  Confirms `POST /accounts/{id}/registrar/domain-check`'s request/response
  shape and the `reason` enum on `registrable: false` live, exit 0,
  balanced. Every other vendor call this module makes (register, zone/DNS/
  ruleset, token, InboxKit connect/buy/wallet/await, DMARC rewrite) is
  confirmed only against developers.cloudflare.com / docs.inboxkit.com
  (fetched 2026-09-18) and the pilot's own recorded run reports — NEVER
  against a live call, per the hard rule above. See `fleet_order.py`'s own
  module docstring for the full certain-vs-assumed table; the one real
  unknown is the redirect ruleset's exact request body (the pilot's own
  recorded run,
  `tools/ingest/runs/2026-09-17-cloudflare-pilot-redirects.json`, holds only
  booleans — apex/www A records and "redirect_rule" existed afterward —
  never the request actually sent) and the permission-group ids a fresh
  token mint would need (`_dns_policy_for_zones` ships a placeholder;
  a real mint needs `GET /accounts/{id}/tokens/permission_groups` first).

## The cutover checklist (WP15)

`tools/ingest/cutover.py` rebuilds the WP15 go checklist as a real,
repeatable tool — its earlier generator lived in a scratchpad and is gone,
leaving only its output (`tools/ingest/runs/2026-09-15-cutover-checklist.json`).
This is the same ten items, evaluated LIVE every time, so the operator swarm
(`context/process/09-agent-operator.md`) can print the checklist any day
without re-deriving it by hand.

```bash
python3 -m tools.ingest.cutover                    # dry, default label
python3 -m tools.ingest.cutover --label first       # tools/ingest/runs/<date>-cutover-first.json
python3 -m tools.ingest.cutover --strict            # exit 1 when go is False, not just unbalanced
python3 -m tools.ingest.cutover --channel linkedin  # only the linkedin/both rows (email: the mirror)
python3 -m tools.ingest.cutover --selftest          # fixtures only, no network
```

**The rows are channel-tagged** — `('email', ...)`, `('linkedin', ...)` or
`('both', ...)` in `CHECKS`: the ten original email/both items plus two
LinkedIn items, "Planner LinkedIn block present with today's P" (the four
` LinkedIn`-suffixed rows in the Outreach Planner's month tab) and
"LinkedIn go recorded in loop-ledger.md" (see "LinkedIn: the engine"
above). `--channel linkedin` runs only the `linkedin`/`both` rows,
`--channel email` the mirror, and the default `all` runs every row.
`report['go_by_channel']` breaks the single `go` boolean down to
`{'email': ..., 'linkedin': ...}`, each computed only over the rows tagged
that channel or `'both'` that actually ran this pass — a channel with no
rows in the run reports `None`, never a false `True`. This is what lets
one channel's cutover read green while the other's stays blocked.

**Read-only, unconditionally** — there is no `--apply` flag in this file at
all; it never activates a campaign, pushes a lead, edits `.env`, or writes
the sheet. One ledger stage, `checklist`, one row per go item; a row that
isn't `ok` stops with a closed reason naming who owns the fix
(`reasons.CUTOVER_REASONS`): `cutover:blocked_jay` (mailboxes/credentials —
the fleet and warmup-age items), `cutover:blocked_luka` (only Luka edits
`.env`, creates `SLACK_WEBHOOK_URL`, or records the go), `cutover:blocked_
orchestrator` (a redeploy, a `schema apply`, an export — the operator can do
it itself), `cutover:failing` (the check ran and came back red).
`cutover:unverified` is a FLAG (`reasons.CUTOVER_FLAGS`), never a stop — a
row that couldn't be evaluated live still passes the ledger, but the
report's top-level `go` boolean (true only when every row is literally
`ok`) still counts it as not ready.

- **Routing (item 3) judges the LIVE email rows only** (`judge_routing`
  over the reconcile report's `by_status["Live"]`; Status column,
  2026-09-30). Only Live rows route leads, so Planning rows are reported in
  the detail beside them and never decide the go, and Archived rows are
  only counted. Zero Live email rows is `cutover:blocked_luka` (flipping a
  row to Live is his call). A Live row failing ROUTING is
  `cutover:failing`; Live rows short only on `check:not_configured` (no
  senders yet) are `cutover:blocked_jay`, the fleet gap, not a routing
  defect (`routing_verdict`'s docstring). A pre-Status reconcile report
  (no `by_status`) reads `unverified`, never a guess.
- **The webhook read (item 5) is wrapped and undocumented, live-confirmed
  2026-09-16 against subscription 855794.** `GET /webhook/{id}` returns
  `{"ok": true, "data": {...}}`, not the fields at top level; `event_type_map`
  is `{EVENT_NAME: bool}`, not a list; there is no literal `association_type`
  string on read, only a numeric `selected_target` — this subscription was
  created with `association_type: "user"` (decisions.md 2026-09-15 23:51)
  and reads back `selected_target: 1`, so `1` is treated as `"user"` on that
  one confirmed data point, not a documented mapping. Zero deliveries in the
  last 24h is `cutover:unverified` (no traffic yet, the fleet is empty), not
  `cutover:failing` — a real config problem (wrong host, wrong association,
  a missing required event) still is.
- **Item 4 and item 10 share one fleet read** (`_Ctx.fleet`, memoized) —
  `SmartleadProvider.accounts(warmup_stats=True)` is not called twice per
  run. Item 4 is `fleet.smartlead_pool`'s own bar (reputation included);
  item 10 is the age gate alone (`days_in_warmup >= 14`), independent of
  reputation, per this unit's own instruction.
- **`--selftest` lives inside this file, not a sibling `test_cutover.py`** —
  this package's allowed file list was `cutover.py` alone. It exercises
  `run()`'s own plumbing (the ledger, the flag/stop split, `go`, balance)
  against fake check functions, never the real live checks.

## The weekly deliverability collector (2026-09-29)

`deliverability.py` re-measures, the same way every week, everything the
hand audit `context/research/deliverability-audit-2026-09-28.md` measured.
The `deliverability-report` skill (`.claude/skills/deliverability-report/`)
runs it, drills into every red and amber, and writes the verdict.

```bash
python3 -m tools.ingest.test_deliverability          # fixtures only, no network
python3 -m tools.ingest.deliverability --selftest    # same suite via the CLI
set -a && . ./.env && set +a && python3 -m tools.ingest.deliverability \
    [--days 7] [--label deliverability] [--skip-inboxkit] [--skip-dns] \
    [--bounce-sample 50] [--workspace <InboxKit workspace id>]
```

Writes `runs/<UTC date>-<label>.json` (ledger + `report.snapshot`, every raw
metric so next week can diff) and `runs/<same stem>.md` (data tables:
summary, domains, platform daily trend, worst 10 by hard % and spam-save %,
bounce anatomy, campaigns, placement tests, week-over-week, findings by
reason). Exit 0 when every stage balances, red findings included; 1 when a
stage does not balance; 2 when a key is missing or the Smartlead read fails.

- **Read-only, enforced in code.** Smartlead: `accounts()`, `campaigns()`,
  `analytics()` only (a test asserts no write method name appears in the
  file). InboxKit: `InboxKitMCP.call` refuses any tool outside
  `READ_ONLY_TOOLS` (`list_inboxes`, `get_mailbox_insights`,
  `get_mailboxes_health`, `get_inbox_placement_tests`) and any `confirm`
  argument, so the paid `run_inbox_placement_test` cannot be reached.
- **Four stages, `reasons.DELIV_*` (`deliv:` prefix).** `controls` (the two
  blocklist control queries), `domains` (fleet sending domains from the
  Smartlead accounts minus `exclude_domains`, plus `brand_domains`),
  `mailboxes` (every fleet mailbox in Smartlead), `campaigns` (every
  campaign not DRAFTED or with lifetime sends). Red = stop, amber = flag. A
  row with several red findings stops on the first by the module's
  `*_PRECEDENCE` tuple; the rest ride in `detail` and in the row's own
  `stops` list in the snapshot. `deliv:dns_lookup_failed` and
  `deliv:warmup_stats_failed` were added beyond the brief because the
  ledger law forbids a stop without a code.
- **Thresholds live only in `fleet_config.json` → `deliverability`.**
  `load_config` raises if the block or a key is missing; nothing defaults in
  code. Bands: a percentage ABOVE red is red, ABOVE amber is amber (so 3.0 %
  hard bounce on a 3/8 band is green); a reputation BELOW red is red.
- **The window is the last N COMPLETE UTC dates; today is excluded** (on
  2026-09-29 with 7 days: 09-22..09-28). InboxKit `trends` is asked for
  `period = days`, bounce events for `days + 1` (its "last N days" counts
  from now), then both are cut to the window dates. Smartlead's
  `stats_by_date` is cut the same way.
- **The system resolver drops queries.** Tailscale MagicDNS
  (100.100.100.100) timed out on roughly half of a burst of `dig` calls on
  2026-09-29, then answered on retry. `DigResolver` retries 3 times and a
  lookup that never answers is `ok: False` → `deliv:dns_lookup_failed` (or
  "unverified" for a blocklist), never an empty answer read as "record
  missing" or "not listed". Do not point it at 1.1.1.1/8.8.8.8: Spamhaus
  answers public resolvers with 127.255.255.254 and SURBL with 127.0.0.1,
  which this module reads as unverified.
- **Blocklist interpretation.** DBL: 127.0.1.x listed, 127.255.255.x
  refused (unverified). SURBL multi: 127.0.0.x listed except .1, which
  means the resolver is blocked (unverified). Each list's control is judged
  separately; a failed control turns that list's clean answers into
  "unverified" for every domain (a real 127.0.1.x listing still stops).
- **InboxKit is spoken to over its MCP endpoint by plain HTTP**
  (`https://mcp.inboxkit.com/mcp`): `initialize` (protocol 2025-03-26), the
  `mcp-session-id` response header, `notifications/initialized`, then
  `tools/call`; responses are SSE. `User-Agent: Mozilla/5.0` is required
  (403 without). Four workers, 4 attempts with 1/2/4 s backoff; a call that
  still fails is counted in `report.inboxkit.failures`, never raised.
  `health` rows are keyed by `mailbox_id`, which is the same id as
  `list_inboxes`' `mailbox_uid`. Bounce events are deduplicated by
  `message_id`; the NDR `body_text` is dropped before anything is stored.
- **Bounce events are sampled**: every mailbox amber/red on hard bounces (or
  InboxKit health warning/critical), plus the `--bounce-sample` mailboxes
  per platform with the most window bounces. Emergency codes
  (`emergency_codes`, matched on `bounce_enhanced_code`) are therefore only
  seen on sampled mailboxes; a blocked tenant bounces enough to be sampled.
- **An emergency code is OWN-SIDE (stop `deliv:emergency_code`) or REMOTE
  (amber flag `deliv:remote_ip_refused`)** — coordinator's rule,
  2026-09-29, after three isolated 5.7.708s on 09-27/28 turned out to be
  single recipients' tenants (Chile CHLP298, Spain ESPP292) refusing our IP,
  not the 09-18..20 block of our own tenant. Only
  `emergency_remote_classifiable_codes` (5.7.708, 5.7.750, 5.7.703) can be
  remote; 5.1.8, 5.7.705 and the Google codes are always own-side. A
  classifiable hit is own-side when the same mailbox logged that code to
  >= `emergency_own_side_min_domains` (3) recipient domains that UTC day;
  otherwise own-side when the NDR's generating region equals the mailbox's
  own region, remote when they differ, and own-side "unclassified" (fail
  safe) when either region can't be read. `ndr_regions` reads the
  generating region from `bounce_reporting_mta` (else the body's
  "Generating server:" line) and the sender region from the LAST
  `Received:` header of the original headers (chronologically the first
  hop, the MAPI submission). **Not the first `Received:` line**: in a
  remote NDR that hop is inside the recipient's forest and would read as
  "same region". Region tokens differ per tenant, never assume one for the
  fleet: naironwave sends from INDPRD01, naironhq from INDP287. A mailbox's
  own region is also learned from its other NDRs (`learn_own_region`) for
  a body without original headers. The anatomy table shows own-side and
  remote counts per emergency-class code.
- **Campaign counts are lifetime on Smartlead**, strings on the wire
  (`"0"`). The week delta subtracts the previous snapshot's lifetime counts
  for the same campaign; with no previous snapshot (or a campaign new since
  then) the basis is `lifetime` and the table says so. The previous
  snapshot is the newest `runs/*-deliverability*.json` carrying
  `report.snapshot` whose run started on an EARLIER UTC date (a same-day
  re-run is not last week). Settings drift is computed for every campaign,
  DRAFTED ones included (shown in the markdown); it is a ledger stop only
  for campaigns that arrived.
- **Secrets.** A Smartlead account row carries `password` and
  `imap_password`; `smartlead_facts` copies named fields only, and a test
  asserts neither key nor the InboxKit key reaches the JSON.
