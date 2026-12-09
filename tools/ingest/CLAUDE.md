# tools/ingest — lead ingest pipeline

**State.** Sending provider: Smartlead (`SENDING_PROVIDER=smartlead` in `.env` and the Lambda env). Instantly gets
no writes ever again; its history stays readable through `InstantlyProvider`. LinkedIn goes only through the
LinkedIn engine (Unipile + Convex, `tools/linkedin/`, provider `unipile`); HeyReach retired 2026-09-24. Replies:
fast reply (`docs/fast-reply.md`). Go decisions and blockers live in `context/process/loop-ledger.md` and
`context/process/decisions.md`. The dated state narrative: `context/history/ingest-build-history.md`.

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
gate reads them, a missing fact flags instead of failing. Size is `size_rule.size_band`
(Luka 2026-10-21, Rule 10; the planner's pick uses the same function): In ICP
passes below 251-1K, unverified accounts need `size_bands`. ICP changed = edit
`icp.json`, run the sweep. Attio auto-enrichment keeps changing company facts
in the background, so re-run the sweep periodically.

Needs `ATTIO_API_KEY` in the environment (`set -a && source .env && set +a`).
No dependencies outside the standard library — `urllib`, `csv`, `dataclasses`.
Tests: `python3 -m tools.ingest.test_ingest` and `python3 -m tools.ingest.test_schema` (both no network).
Deploy: `./tools/ingest/deploy/deploy-clean.sh <sha> prod|dev [--dry] [--switch-on]` (the only way this loop deploys: a pushed sha, built from a fresh detached worktree, dev proven first; `deploy.sh` now refuses to run on its own, outside `deploy-clean.sh`, so never invoke it directly).
Rollback: `./tools/ingest/deploy/deploy-clean.sh <sha> prod --rollback` (accepts only the one sha recorded in `loops/sales-hook-magnet/evidence/BASE-0/prod-0-sha.txt`; forces `MAGNET_REPLY=off`).

| Module | Station | Notes |
|---|---|---|
| `provider.py` | — | The `SendingProvider` interface: the normalised `Campaign`/`Account`/`Event`/`Step` dataclasses, `SEND_EVENTS`, and the `provider.get(dry_run=…)` factory selecting the email provider on `SENDING_PROVIDER`. `PROVIDERS` is `instantly`, `smartlead`, `unipile`; `get(name='unipile')` builds the LinkedIn one. No network, no vendor knowledge — this is our own vocabulary |
| `instantly.py` | — | The Instantly client, `InstantlyProvider` (`Instantly` kept as a deprecated alias); `dispatch.py` re-exports it so every existing import keeps working |
| `sources.py` | 1 | Per-source column maps — `ample_leads`, `generic`, `finder`. Adding a source = one `Mapping` entry. `finder` maps the C1 persona CSV (`persona`, `found_via`) and sets `name_identity`, so its rows may be identified by name + company domain |
| `normalize.py` | 1 | The clean checks; DENY drops the row, MODIFY repairs it. For a `name_identity` source, a row with neither email nor LinkedIn is kept when it has a name and a company domain, and same-name rows at one domain are deduped in the batch |
| `resolve.py` | 2 | Match cascade — **one resolver, two callers** (CSV + n8n webhooks). Adds the name + company tier, only for finder rows without an email |
| `screen.py` | 4 | Eligibility. Suppressed people are still written and enriched |
| `account_state.py` | 4 | Shared account state machine — Available/In sequence/Engaged/Cooling/Exhausted/Blocked, imported by `screen.py` and by `tools/planner`; pure, no network |
| `write.py` | 5 | Company first, merge-safe, fills blanks only unless `--overwrite`; each company saved once per run (`plan_company_writes`). Bank rows: persona set on first banking, `found_via` merged, `bench = true`, emails never touched |
| `queue.py` | 6 | Campaign queue list. A bank row is queued only when its record already holds a Verified or Catch-all email. `Queue.enqueue(record_id)` is the public way other tools add a person |
| `bank.py` | 7 | The `stamp` station: reads the finder's accounts file and writes `companies.people_found_at = today` and `people_found` (the count) for every searched account, zero-people accounts included |
| `llm.py` | 3 | The model tail, via OpenRouter. Optional by construction |
| `dispatch.py` | — | Drains the queue: `prepare` (segments out) / `execute` (routing in) |
| `preflight.py` | — | Campaign + lead pre-flight, run inside `execute`; pure judges over fetched facts |
| `review.py` | — | R4/R7: renders each personalized pick's email (subject + step-1 body, variables filled) into the person's `review_email`, writes its variables to `send_vars` and `hook_status = draft` when the text changed, for Luka's "To approve" view; also holds dispatch's approval gate (`push_hold`). `render ROUTING.json [--apply] [--label L]`, dry by default; its own ledger stage `review` (`reasons.REVIEW_REASONS`). See "Research facts and approval" below |
| `instantly_setup.py` | — | Configures the ten PM-lane campaigns and assigns the one shared mailbox pool. Never touches status |
| `instantly_leads_cleanup.py` | — | Exports non-PM Completed/Paused campaigns to `context/research/data/instantly-exports/`, then optionally deletes those leads to free workspace slots. Instantly-only by design (the workspace lead cap it worked around does not exist on Smartlead's plan) |
| `attio.py` | — | The only module that talks to Attio. Retries 429/5xx (Retry-After as seconds or an HTTP date, plus jitter, cap 60 s); never re-sends a record create after a 5xx or no answer (`AttioCreateUnconfirmed`); counts retried 429s (`throttled`) |
| `bench_models.py` | — | Scores a candidate model against ground truth before you trust it |
| `schema.py` | — | Attio attribute + option management. Create-only: never deletes, renames or archives. `check` reads, `apply --apply` creates, `backfill-slice` stamps the slice |
| `smartlead.py` | — | `SmartleadProvider`, the whole `SendingProvider` surface against `https://server.smartlead.ai/api/v1`, plus the `--smoke` CLI that round-trips the open API questions. Auth is a QUERY PARAMETER |
| `smartlead_categories.json` | — | Smartlead lead-category name → our event name. Configuration, not code |
| `unipile_provider.py` | — | `UnipileProvider`, the `SendingProvider` surface against the LinkedIn engine (Unipile + Convex, `tools/linkedin/`, provider `unipile`), reached only through `tools/linkedin/engine_client.py`. The only LinkedIn provider; see "LinkedIn: the engine" below |
| `render_linkedin.py` | — | Pure LinkedIn copy rendering (PRD §7.3): the rendering rules, the post-render no-brace gate, the note-length check and deterministic variant assignment. The engine sends what it renders verbatim |
| `campaign_reconcile.py` | — | Make the email provider match the Campaigns tab, and fail loudly while it doesn't. `--provider instantly\|smartlead`; LinkedIn rows are never reconciled here (an Email run excludes them by channel and lists them under `excluded_rows`). `--routing-only` for the e2e check, `--variant-policy all\|first-only\|refuse` (Smartlead only), `--content-copy doc\|placeholder` (default `doc`), `--rename-b-header` (renames the header-resolved Instantly id column's header), `--apply`, `--selftest`. Columns by header text; Archived rows stop `table:archived` and are never written, checked or reported as orphans |
| `sort_tab.py` | — | Put the Campaigns tab in reading order (Luka, 2026-10-04): Live, Planning, Archived; then level L4→L1; then approach sales, podcast, mentorship, content; then channel and name. Moves whole rows (`gsheets batch` with `moveDimension`), then clears the horizontal lines inside the data and draws one solid line under the last row of each level, so separators always match the order; columns by header. Dry run by default, `--apply` to move, `--selftest`. Run it after anything adds rows; the sheet cannot keep a custom order by itself |
| `copy_doc.py` | — | Pure parser for the campaign-copy-review doc, the verbatim source of all 35 campaigns' copy and config on Smartlead, plus a second parser (`copy_doc.parse_linkedin*`, mirroring `parse_text`/`parse`) for the LinkedIn copy doc (`copy_doc.LINKEDIN_COPY_DOC`, `context/strategy/linkedin-copy-2026-10.md` since 2026-10-08, approved by Luka; the 2026-09-16 doc is history), a different shape entirely, whose `{{token}}` copy dispatch hands the LinkedIn engine. `--validate PATH` for the Smartlead shape; `--linkedin --validate [PATH]` for the LinkedIn one (no PATH = `LINKEDIN_COPY_DOC`) |
| `outreach_copy.py` | - | The hook x magnet config (sales email 1, phase 1): reads the Hooks / Lead magnets / Hook x magnet / Follow-up assets tabs, validates every row and turns it into one small committed file, `context/strategy/outreach-copy.yaml`, that every agent reads instead of the sheet. Stdlib only, no PyYAML (absent everywhere this runs; `dumps`/`loads` hand-roll a small YAML subset and `loads` recomputes the version, so a hand edit of the committed file always raises `config:tampered`). CLI in `outreach_copy_cli.py`: `python3 -m tools.ingest.outreach_copy export [--apply]` (S3 first, then the file, then commit and push; guarded on HEAD == origin/main), `check [--path P] [--s3] [--json P]` (first line `outreach copy: FRESH oc-... (exported ...)`, `STALE ...` or `ERROR <code>: ...`), `show`. Contract: `context/strategy/outreach-copy-contract.md`, full spec `loops/sales-hook-magnet/CONTEXT.md` §3.1-§3.4 |
| `sales_send.py` | - | The per-lead sales email 1 shared pieces (hook line plus the magnet line, sent word for word as 4 lead variables): `PER_LEAD_VARS`, the hidden send_vars keys, `MAGNET_TOKEN`, `RETIRED_SALES_CAMPAIGNS`, `E2E_ADDRESS_RE`/`is_e2e`; `format_review_email`/`parse_review_email` (code only splits Subject from body, never checks Luka's own edited text); `build_send_vars`, `per_lead_vars`; dispatch's gate `per_lead_hold` (an approved email never expires); the per-push read-back `readback_lead` (re-reads the lead right after `add_lead` and pauses it on any field mismatch, `push:readback_paused`); `archive_refusal`, `review_report`. Imports only `.attio` at module level (Lambda-safe); `smartlead` and `report` are imported lazily |
| `sales_campaigns.py` | - | Operator CLI for the 4 production sales hook x magnet Smartlead campaigns and their dev twins. Dry by default; every writing subcommand needs `--apply`. `rows [--apply]` (append the 4 rows), `status --to Live\|Planning [--archive-legacy] [--apply]`, `inspect [--env prod\|dev] [--legacy] [--lead EMAIL]` (read-only), `set-magnet --person RID --magnet ID [--hook ID] [--apply]` (fixes a wrong pick before dispatch: rewrites `_magnet_id`/`_config_version`, refills email_2/3, never the Subject or body Luka approved), `activate --env prod --batch B [--batch B2] [--apply]` (refuses until a read-back shows every field equal and an applied dispatch report already pushed a per-lead send into that campaign), `readback`, `unpush --batch B [--fix [--resume]] [--apply]`, `campaigns --env dev [--apply]` (dev twins), `canary`/`canary-clean`/`exercise-plan` (the e2e exerciser), `--selftest` |
| `magnet_context.py` | - | The Outreach Copy context the reply agent needs to answer a magnet-campaign lead. Pure plumbing, stdlib only: `load(store, key)` (the latest exported YAML through `outreach_copy.loads`, 5-minute cache, falls back to the last good copy with `stale: <why>` on a failed refresh); `ref_from_records`/`ref_from_fixture` (which hook and magnet a lead got, from raw records, never `flatten_record`); `block(...)` (the prompt section added to a magnet thread, with every `[asset N]` token already replaced); `links(...)` (the sales calendar plus the asset links for the reply agent's link whitelist) |
| `magnet_list.py` | - | The "Magnet needed" Attio people list: every magnet yes lands on it, it comes off on delivery or cancel. Mirrors `bookings.py`'s shape (`LIST_SLUG`, `list_id`, `ensure_list`, `sync_booking`). `remove` is the one place in the codebase allowed to delete an entry, and refuses any slug but `magnet_needed`. `schema [--apply]`, `show`, `--selftest` |
| `canary.py` | - | Canary identification: a canary is the synthetic end-to-end exerciser, a person at the `Nairon E2E Canary` company whose email matches the e2e seed-address shape (`E2E_ADDRESS_RE`/`is_e2e`). `is_canary(email, company_name)` is the one check every canary-only path uses (`sales_campaigns canary-clean`, the `daily_review`/`batch_log` exclusions, preflight exemptions), never `is_e2e` alone (an e2e-shaped address could exist at a real company and is still a real send target). Its first commit merges before `sales_send.py`, which keeps its own separate copies of `E2E_ADDRESS_RE`/`is_e2e` rather than importing them from here. stdlib only. `--selftest` |
| `cutover.py` | — | The WP15 go checklist as a real, read-only tool. Live-evaluated items, channel-tagged (`'email'`, `'linkedin'` or `'both'`): the ten original email/both items plus two LinkedIn items (planner LinkedIn block, LinkedIn go), no `--apply` anywhere. `--channel email\|linkedin\|all` (default `all`) filters which rows run; `report['go_by_channel']` reports `{'email': ..., 'linkedin': ...}` separately. The routing row's go condition is the Live email rows (`judge_routing`); zero Live rows blocks the email go on Luka. `--strict` (exit 1 while go is false), `--min-mailboxes`, `--webhook-id`, `--label`, `--selftest` |
| `enrollment_repair.py` | — | Closes false `Active` state a failed push leaves behind. `--cohort PATH`, `--failed-run PATH`, `--since`, `--apply` (nothing in the codebase calls this for it; standing instruction is dry only), `--selftest` |
| `events.py` | — | Webhook event ingress; Instantly and Smartlead POST here. LinkedIn activity reaches Attio through the engine's own mirror, never here. `--report`, `--replay FILE`, `--label`, `--selftest` |
| `reply_agent.py` | — | Fast reply (2026-10-08): one Slack thread per lead + the OpenRouter reply agent + hybrid auto-send/draft through Smartlead `reply-email-thread`. Runs in its own Lambda (`deploy/reply_handler.py`). `--selftest` (fakes only). See "Fast reply (2026-10-08)" below |
| `cal.py` | — | Fast reply's Cal.com side (2026-10-08): per-lane calendars from `assets.json` `calendars`, the code-written availability block (`format=range` slots merged per day, 3 days, nothing inside 20 h), and bookings (`POST /v2/bookings`, accepted only on `data.status == "accepted"`). Public API, no key. `--selftest` |
| `lead_lists.py` | — | Attio `replied_leads` / `interested_leads` (2026-10-09): `sync_lead` (the contract the reply agent, chase and unsubscribe call), `schema [--apply]`, `backfill [--since] [--apply]`, `--selftest`. See "Attio lead lists" under Fast reply |
| `chase.py` | — | The chase (2026-10-09): pure scheduling (`plan`, `due_touch`), the reply reset, the touch prompt, the Cal.com bookings check; run by `reply_agent.Agent.chase`. `--selftest` (pure + the agent side) |
| `referrals.py` | — | Referral follow-up (2026-10-08): who a "left the company / talk to X" reply points to, title -> level, the rewrite prompt, the referral campaigns (`dev-referral/Ln`, `referral/Leasing/Ln`). CLI `campaigns`, `falsify`, `backfill` (dry unless `--apply`). Runs only for `REFERRAL_LANES` (default `sales`). `--selftest` |
| `pointer.py` | — | Named pointer ask (2026-10-12): who an L1/L2 or wrong-person sales reply is asked about (Attio's L3/L4 people at the company, never a property/community manager), the `pointer_pick` / `pointer_web` model contracts, the web-answer guards and the draft hint; the live flow is `reply_agent.Agent._pointer`. `REPLY_POINTER=off` disables. `--selftest` |
| `inbox_check.py` | — | Our 2-minute reply check for Microsoft senders (2026-10-08): reads the Outlook sender mailboxes of live campaigns through InboxKit (`list_email_threads`, read only), hands each lead reply Smartlead has not seen yet to `events.handle` as an EMAIL_REPLY (`fast_reply_source: inbox_check`). Runs in the ingest Lambda (kind `inbox_check`). `--env dev\|prod [--apply]`, `--selftest`. See "Microsoft senders: the 2-minute inbox check" below |
| `dev_relay.py` | — | DEV TOOLING ONLY: polls the dev Smartlead campaigns' message history and POSTs each new REPLY to the dev ingress as an EMAIL_REPLY (Smartlead never delivers dev-campaign events to campaign-level webhooks). `--once`, `--lookback-minutes`, `--state`, `--selftest`. See "Fast reply" below |
| `dev_fixtures.py` | — | `DEV_FIXTURES=1` only: people/company/enrollment from `fixtures/dev_reply_leads.json` (an exact address first, else the base address with `+tag` ignored), every Attio write recorded, never sent. No key, no network |
| `jev.py` | — | Reply triage: `classify_reply(text)` asks Jev (TypeSafe AI, `POST https://api.typesafe.ai/v1/systemone`) one choice question, `reply_type`, over a reply's text. Returns `{type, confidence, probabilities, model}` or None on any failure, never raises, never logs the key or the text. Installed as `events.REPLY_CLASSIFIER` by the Lambda. `--selftest` (fake opener), `--classify TEXT` (one live call) |
| `riverwell_daily.py` | — | The Riverwell daily GTM report (Mahan, 2026-12-05): one 🟢/🟡/🔴 checklist per US day in #daily-gtm-report (SELLERS, BUYERS with LinkedIn, NEEDS ATTENTION with owners), from Smartlead and the LinkedIn engine. Read-only apart from that one post. Targets and owners come from the "Report settings" tab of the Riverwell sell-side sheet (falls back to `DEFAULTS`), so a target changes without a deploy. Runs in the ingest Lambda (kind `riverwell_daily`, EventBridge `gtm-ingest-riverwell-daily` 00:30 UTC, prod only, `RIVERWELL_DAILY=off` disables). CLI: `[--date D] [--apply] [--test]`, `settings-tab [--apply]`. Smartlead's `sent_time` filter is loose at the end: rows are re-checked against the exact US day. Sellers = `seller_campaign_id` + `seller_second_campaign_id` (second contacts; shared mailboxes counted once). Paused leads never count as waiting. Follow-ups first emailed before `seller_parked_before` (the Microsoft mailboxes left sellers 25 Nov) are a 🟡 Parked line, not 🔴 (Mahan 2026-12-06) |
| `riverwell_send_check.py` | — | The Riverwell seller send check (Mahan, 2026-12-06, the 40/40/20 rule). WRITES Smartlead with `--apply`: sets riverwell/sellers max_new_leads_per_day to 40% of capacity (never above 50%) and riverwell/sellers-second to capacity minus mains minus follow-ups due (parked Microsoft ones not counted); keeps each not-yet-emailed second contact PAUSED until every main at the company finished its sequence (follow-up sent or bounced) 4+ days ago and the last extra contact there is 7+ days old, one per company; any real reply or unsubscribe at the company keeps them paused. A company = email domain OR company name. Settings `main_share_pct`, `main_share_max_pct`, `second_wait_days`, `extra_contact_gap_days` in the Report settings tab. Lambda kind `riverwell_send_check`, EventBridge `gtm-ingest-riverwell-send-check` 12:30 + 13:30 UTC, prod only, `RIVERWELL_SEND_CHECK=off` disables. CLI: `[--date D] [--apply] [--leads-only]` |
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

A row's "below" means a short section further down; its full text is the matching doc in `## Docs`.

**Tests** (no network): `python3 -m tools.ingest.test_<name>`, or `pytest tools/ingest -q`; a CLI with no sibling
`test_*.py` has `--selftest`. No check counts here on purpose: they go stale. Read the suite's own summary line.

**Everything is dry-run by default.** `Attio(dry_run=True)` is the constructor
default, so a caller who forgets gets a no-op rather than a surprise mutation.
Every station writes `tools/ingest/runs/<date>-<label>.json`; printing is not persisting. A run that doesn't
balance still writes its report and exits 1.

## The Campaigns tab: Status and header-resolved columns

Full text: `docs/smartlead.md`.
- **Columns are found by header text, never by position** (case, space, underscore, hyphen-insensitive). A missing
  required header, or a known header appearing twice, raises before any row is read. `CURRENT_HEADER` is only the
  default for callers with no header in hand.
- An id write-back re-reads the tab and targets the one non-Archived row with the exact `name` (a human may sort the
  tab mid-run); gone or on two rows writes nothing (`apply:row_moved_not_found` / `apply:row_ambiguous`).
- Status: `live` = Live, `archiv*`/`archiev*` = Archived, `planning` or anything else = Planning (blank/unknown
  flagged). Live and Planning reconcile alike; only Live routes leads. **Archived rows are never written:**
  `campaign_reconcile` stops them `table:archived` (never adopted, fetched, checked or reported as orphans),
  `instantly_setup` stops them `setup:archived`.

## The sending provider

Full text, with THE FLIP and the enrollment fields: `docs/smartlead.md`.
- One switch, `SENDING_PROVIDER`. The code default when it is unset is `instantly` (matters only on a machine never
  given the line). `.env` is gitignored, never committed, and no tool writes it. A per-command prefix goes AFTER
  `set -a && . ./.env && set +a`; before it, the sourced value silently overwrites it.
- **`Campaign.status` is our own vocabulary** (`draft|active|paused|completed|stopped|unhealthy|unknown`); a judge
  never sees a vendor dict.
- **`Step.delay_after_days` is ALWAYS days-to-wait-AFTER a step, last step 0**, whatever the vendor's convention;
  each provider converts at its own boundary. `[0,3,5]` vs `[3,5,0]` is the bug that double-sent both September
  campaigns.
- Enrollments write `provider` plus the id in that provider's own slug (`smartlead_campaign_id` or
  `instantly_campaign_id`, never both); `unipile` has none (`campaign_name` is the identity). Rollback = one `.env`
  line back to `instantly`; no Smartlead write touches Instantly history.

## The Smartlead provider (`smartlead.py`)

Full text: `docs/smartlead.md`. **Its own CLI has no `--apply` flag:** its only live write is `--smoke`'s throwaway
`zz-smoke-<date>` campaign.
- **`api_key` is a query parameter**: never log a built URL; go through `redact()`.
- **The delay inversion lives in exactly one place:** inside `SmartleadProvider` (`to_smartlead_delays([3,5,0]) ==
  [0,3,5]` and its inverse), never in `copy_doc.py` or anywhere else. A second site is the `[0,3,5]` bug again.
- **A campaign's BCC is the INTERSECTION of its senders' `bcc`, not the union.** BCC lives on the mailbox: one
  sender without `luka+crm@riverwelldata.com` (`REQUIRED_BCC`; `crm@naironai.com` until 2026-12-02) breaks the whole campaign's BCC.
- **The schedule's READ and WRITE endpoints use different field names for the same data** (read: nested
  `scheduler_cron_value` `tz`/`days`/`startHour`/`endHour`; write: flat `timezone`/`days_of_the_week`/`start_hour`/
  `end_hour`/...). `_current_schedule_for_write` is the one translation point; comparing write names to the raw GET
  once failed every create. The POST takes the WHOLE schedule; `days_of_the_week` is required (0 = Sunday,
  `SMARTLEAD_WEEKDAYS_MON_FRI`).
- **`STOPPED` is permanent and refused in code.** `activate()` pauses, edits, then STARTs, and the resume runs even
  when the edit raises. **`unsubscribe_lead` is IRREVERSIBLE**: only the design's path and fast reply's opt-out.
- A live copy edit goes through `resequence` (`campaign_reconcile --provider smartlead --copy-doc
  context/strategy/campaign-copy-2026-10.md`): every live step and variant id is POSTed back so mid-sequence leads
  keep their step. Without ids Smartlead writes NEW rows, so a read with no ids is refused.
- `add_lead` moves `website`/`location`/`linkedin_profile`/`phone_number` out of `custom_fields`: copy using
  `{{company_domain}}`, `{{primary_location}}`, `{{linkedin}}` or `{{phone}}` stops resolving as a custom field.
- A write's read-back compares by value, never `bool(x) != bool(y)`. `verify_webhook` fails closed.
  `FIRST_EMAIL_SENT` is refused in code (double-counts with `EMAIL_SENT`).
- One campaign read is four GETs: `provider.campaigns()` once, `campaign(cid)` only for rows with an id.

## WP12: the campaigns in Smartlead (`campaign_reconcile.py` + `copy_doc.py`)

Full text, with the review fixes and the live apply: `docs/smartlead.md`.
- Join key = the copy doc's `###` heading = the tab `name`, exact, never fuzzy. The `Instantly id` column is frozen.
- Variable renames come from `copy_doc.VAR_RENAMES` only. `{{personalization}}` has no Attio source: its leads hold
  `push:missing_variable`; never invent a value. `--variant-policy all` and `--content-copy doc` are the defaults.
- An empty id column adopts the one same-name campaign (`match:adopted_by_name`); two stop `match:ambiguous_name`;
  never create a duplicate.
- Campaigns are created DRAFTED; activating a draft and pushing leads are never this package's job.
  `--routing-only` exits 0 when routing alone is right (the e2e check).

## WPL2: dispatch by channel, email and LinkedIn in one run

Full text: `docs/dispatch.md`. `dispatch.py` routes both channels in ONE `execute()`: Email to `SENDING_PROVIDER`,
LinkedIn to `unipile`, by each tab row's `channel`.
- Reserved routing.json keys: `people`, `channels`, `person_channel`, `linkedin_provider` (ignored), `person_vars`,
  `person_vars_expire`. Every channel lookup defaults to `'Email'`. `segment.py` never learns "channel"; each person
  is routed against only their own channel's campaigns.
- The LinkedIn provider is built lazily; an all-email run never builds it. A cid the routing calls LinkedIn that
  also resolves on the email provider goes to `campaign_channel_conflicts` and is treated as Email.
- **LinkedIn payload:** `profile_url` is the `linkedin` value VERBATIM (keep `www.`); `custom_variables` is only
  `first_name`, `company_name`, `outreach_hook`. `sender_first_name` is never sent from a lead.
- `use_case_token` reads the SECOND token of a `li/...` name, so email and LinkedIn share one re-touch memory.
- A failed push closes the enrollment to `'Never sent'` and restores the company's `sweep_state` if nobody else there
  went. An `EngineUnknown` order holds (`push:held_no_rollback`): an order that may exist is never rolled back.
- Account cap per channel: `CHANNEL_ACCOUNT_CAP = {"Email": 4, "LinkedIn": 2}`. `fetch_lead_cap` stays email-only.

## LinkedIn: the engine (HeyReach retired 2026-09-24)

Full text: `docs/dispatch.md`; the engine itself: `tools/linkedin/CLAUDE.md`, `context/process/12-linkedin-engine-prd.md`.
- The tab's `LinkedIn id` column is the engine campaign id; `campaign_reconcile` never manages LinkedIn rows.
- Approved copy: `context/strategy/linkedin-copy-2026-10.md`; heading = tab row name = engine campaign name.
  `/note` and `/no-note` are two campaigns, never a variant; the engine refuses a second order per person.
- LinkedIn activity reaches Attio only through the engine's mirror, never `events.py`. `sweep_completed.py` closes
  LinkedIn rows on a fixed 21-day horizon. Retired reason codes stay declared, emitted by nothing.

## The people bank (C2) and the contact step (C4)

Full text: `docs/people-bank.md`.
- Input: the finder's `-people.csv` (no emails) and `-accounts.csv` (every searched account, zero-people
  included). `--accounts-file` turns on `stamp` and cannot combine with `--limit`.
- Match order: LinkedIn, email, then name + company (finder rows without email only, exactly one same-name person,
  no LinkedIn conflict). Ambiguous goes to review, never created.
- `persona`/`target_level`/`role_type`/`job_title` overwrite only on first banking of a bank-only person;
  after that fill-blank only. Bank rows get `bench = true` and never overwrite a person's emails or verification
  (one exception: a team-page address, banked `Unknown` on a record with no email).
- A bank row is queued only with a Verified or Catch-all email; else `queue:bench_no_verified_email`. An account
  with a failed person write is not stamped.
- **A dry contact-step run still pays the vendors.** `--fixtures DIR` or `--cap-usd 0` for a free run.

## The ledger and the run report

Full text: `docs/dispatch.md`. `clean -> match -> enrich -> screen -> write -> queue` (+ `stamp`), each
`arrived = passed + stopped`, every stop code from `reasons.py`.
- **`screen` only flags, never stops; the terminal stop is at `queue`**, same code. Stopping at `screen` too counts
  one row in two stages. `write` chains off `enrich`, not `screen`: a suppressed person is still written.
- A new way to drop a row needs a code in `reasons.py` before any station code.

## dispatch: the queue goes out, a Hive agent decides

Full text: `docs/dispatch.md`. Zero agent code here: the Hive agent (`docs/hive-dispatch-agent.md`) routes
segments and returns campaign ids.

```bash
python3 -m tools.ingest.dispatch prepare                     # segment payload, read-only
python3 -m tools.ingest.dispatch execute routing.json        # dry run
python3 -m tools.ingest.dispatch execute routing.json --apply
python3 -m tools.ingest.dispatch execute routing.json --apply --max-push 10   # pilot cap, below
python3 -m tools.ingest.preflight CAMPAIGN_ID [--routing routing.json]   # the same checks, on demand, read-only
python3 -m tools.ingest.review render routing.json          # R7: personalized emails into Attio for approval, dry
python3 -m tools.ingest.review render routing.json --apply  # writes send_vars / review_email / hook_status
```

- **`"people"` bounds the batch:** without the key, dispatch routes every queued person who shares a segment key
  with a pick (791 people once). `"people": []` routes nobody; the rest of the queue stops `dispatch:not_in_batch`.
- **`--max-push N` caps the push stage only;** the rest stop `dispatch:pilot_cap`, untouched for next run.
- **`--scope batch` is the default** (2026-10-16): only the routing's `people` are loaded; the rest of the queue
  stops `dispatch:not_in_batch` off its entry rows. `--scope queue` or `DISPATCH_SCOPE=queue` = the full read.
  A routing with no `people` key always reads the whole queue. The report's `scope` says which read ran.
- **One dry run per batch** in both batch systems (`context/process/workflows/batch/dispatch.sh`): a
  `DRY_ONLY=1` gate report from the last 60 minutes is reused and the apply goes straight on; the apply's own
  pre-flight still checks everyone before every push. `DISPATCH_ONE_DRY_RUN=0` = always dry-run first (old).
  The Cursor round runs the gate per batch right before that batch's push: a failing gate stops that batch and
  every later one; earlier batches already went.
- **An enrollment create that got a 5xx or no answer is re-read, never re-sent** (`_enrollment_made`): the
  person's enrollments are read for a row with the same campaign, provider, channel, today's date and Active.
  Found = push against it. Not found = `push:failed` with the create's error, no push, the person stays queued.
- The dispatch report carries `throttled` and `ratelimit_min_remaining` per provider (absent = 0 / not
  measured). Smartlead's analytics are read once a run, for the lead cap: the end-of-run invitations count skips
  an email provider (`SmartleadProvider.reports_invitations = False`).
- Pre-flight runs inside every execute. A failing campaign gets nobody and is routed around; a draft is pushed
  then activated, never before, and dispatch never activates.
- Up to 4 people per company per run (minus those already active), never two whose slices collide.
- Build the payload first, judge it second (`lead_payload`, then `resolve_required`): copy variable names are not
  Attio slugs. Add aliases, never rename.
- **The exit code is about the RUN**: 1 only for an unbalanced ledger, every campaign failing pre-flight, or leads
  held with nobody routed; 0 when some campaigns failed and others took the leads.

## Research facts and approval (R4/R7)

Full text: `docs/review-approval.md`.
- Exactly two person fields carry it: `send_vars` and `review_email`. `hook_status` is the one approval switch.
- A gated pick pushes only with `send_vars` for THIS campaign, unexpired, `approved`, and dispatch's own render equal
  to `review_email`; anything else holds. Run `review render --apply`, then `dispatch execute`.

## AI classification and size-aware reads

Full text: `docs/dispatch.md`.
- A lookup table first, a model only for the tail (optional: no key = blank, flagged). Niche never uses the cheap
  tier (it collapses multi-value niches). `bench_models` scores a candidate before switching.
- Dispatch reads people and companies by id in `$or` batches of 100 (`record_id $in` fails at 200); ingest preloads
  the CRM only from 200 rows. A killed run before the push leaves no partial state.

## Things that will bite you again

Full text: `docs/people-bank.md` (Attio and pipeline), `docs/dispatch.md` (dispatch). Fixed bugs and their tests:
`context/history/ingest-build-history.md`. Instantly quirks: `docs/instantly-legacy.md`.
- **Never `PUT /records?matching_attribute=` to write:** it clears every field you omit. Use `attio.py`'s `merge`,
  `append_multiselect`, `create`.
- Personal-name components need PATCH with `full_name`; via PUT they are silently ignored.
- **LinkedIn URLs keep `www.`**, and **a LinkedIn member id is case-sensitive** (`/in/ACwAA...`): match through
  `linkedin_match_key`, never a canonicalised string.
- Attio schema writes are create-only: there is no un-create, and an archived option's slug stays taken.
- Attio's `domains` 400s on bare reserved TLDs (`.example`, `.test`): use `something.example.com` in fixtures.
- Don't trust `csv.Sniffer` (sniff the delimiter only). Cache misses, not just hits.
- `Queue.enqueue(record_id)` is the one way another tool adds a person to the Campaign queue.
- `bench = False` is never written. Account state comes from recency, never from `outcome`.
- `Attio._request` has no dry-run guard: a direct write (`POST /tasks`) must check `attio.dry_run` itself.
- **A record create is never re-sent after a 5xx or no answer** (2026-10-16): `Attio.create` raises
  `AttioCreateUnconfirmed` (an `AttioError`, so every `except AttioError` still catches it); only a 429 retries
  it. Only `POST /objects/{obj}/records` counts as a create; every other POST (queries, list entries, tasks)
  keeps its retries. Re-read before trying again (dispatch does). A second POST can make a second record, e.g.
  a duplicate enrollment.
- **A 429's Retry-After is read as seconds or an HTTP date**, plus a random 0 to (1 s + a quarter of the
  Retry-After) so parallel batches don't return on the same tick, capped at 60 s. `ATTIO_RETRIES` (5) and
  `ATTIO_MAX_WAIT_S` (30) set the budget. The bank and identity run reports carry `throttled: {attio: n}`.
- **The prod Lambdas still run the old `attio.py`** (create re-sent after a 5xx, Retry-After seconds only) until
  their next deploy, which gtm-hub-78 owns. Never deploy `gtm-ingest` / `gtm-reply-agent` from a batch session.
- The bank saves each company once per run (`Writer.plan_company_writes`); `DEDUPE_COMPANY_WRITES=0` restores
  one write per row. The run report's `company_writes` block counts `created`/`updated`/`unchanged` once per
  company and `repeated` for the rows that found their company already saved.
- `deploy.sh` replaces the Lambda's whole environment: a var survives a deploy only if `$ENVVARS` lists it.

## Webhooks, event ingress and the completion sweep

Full text: `docs/webhooks.md`. Ingress is the AWS API Gateway `gtm-webhooks` (`POST /webhook/{source}?k=...`, one
route, made by `deploy/webhook-gateway.sh`) since 2026-11-13; the Vercel proxy no longer exists and the Lambda's
Function URL is blocked account-wide. Cal.com's webhook, the Slack buttons and the uploader used that proxy and are
not on the gateway yet.
- **Order:** `?k=` gate, raw bytes (never `json.dumps(json.loads(body))`), HMAC, then `json.loads`. A bad signature
  is 401, never 200; a later handler error is still 200 (a 500 retries forever).
- One subscription at `association_type: 'user'`, never per campaign; never subscribe `FIRST_EMAIL_SENT`.
- Each invocation has a fresh `Ledger`: retries dedupe only through `seen_store` (S3, fails open, flagged).
- An event's person is `sl_lead_email` first, `to_email` last; an unmatched reply alerts #alerts.
- Category map `smartlead_categories.json` (exact UI name; unmapped = `events:ignored_event`): edit, redeploy.
- An event never overwrites a `Blocked` company's `sweep_state`.
- The completion sweep closes an `Active` row with no positive reply at `first_sent + sum(delays) + 7` days, from
  the campaign's own steps. Bounce payload fields are unknown: only the event name is mapped.

## Fast reply, chase, referrals, objections, unsubscribe

**Full spec: `docs/fast-reply.md`. Read it before touching** `reply_agent.py`, `cal.py`, `chase.py`,
`referrals.py`, `lead_lists.py`, `inbox_check.py`, `dev_relay.py`: the gating, auto-send and booking rules are not
derivable from a quick read. Its header still says "Deployed to DEV only", but later entries record prod use.
- `is_opted_out(state)` is the check every send and chase path must honour.
- Category 4 (Do Not Contact) is never written by code. Column N of the reply sheet is Luka's: never written.
- Every reply CCs `REPLY_CC`; leave the CC as it is. Kill switch (fast reply only, not the whole Lambda): `FAST_REPLY=off ./tools/ingest/deploy/deploy-clean.sh <sha> prod`. The caller's own shell sets `FAST_REPLY`; no sha carries it. `<sha>` is normally the sha already running in prod (deploy-clean.sh's prod guard 2 refuses any other sha that dev does not already run), so this is a redeploy of the current sha with the switch flipped, never run `deploy.sh` by hand (see Deploy/Rollback above).

## The fleet (`fleet.py`), InboxKit export, cutover, deliverability

Full text: `docs/fleet.md`.
- `fleet connect|warm|bcc|limits [--apply]`; `report`/`oauth-status` are read-only.
- **The campaign pool is Google + Microsoft** (`pool.platforms_allowed`, since 2026-10-19). The pool rule lives only
  in `fleet.smartlead_pool()` (warm-up days per platform, reputation, sender name, signature, BCC). Pool assignment
  only ADDS senders; removing one is `DELETE /campaigns/{id}/email-accounts` (`email_account_ids`).
- `instantly_setup` reports an empty pool (`pool:no_signature`) while the Campaigns tab holds LinkedIn rows: they
  have no email copy section, so the signature rule switches on. Known gap, 2026-10-19.
- BCC is set once per mailbox, never per campaign; `fleet bcc` backfills it. OAuth mailboxes are connected by hand.
- BCC and daily-limit updates go to `POST /email-accounts/{id}`; the create route `/email-accounts/save` needs a
  full body (even with an `id`) and `warmup_enabled`.
- `fleet_credentials.csv` is gitignore-enforced and never logged. ESP matching is a preference, not a filter.
- `inboxkit_export.py` is dry unless `--write`; credentials never print. InboxKit: omit an empty `platform`, send a
  real User-Agent, `AZURE`/`SMTP` stop `export:platform_unsupported`.
- `cutover.py` is read-only (no `--apply` exists); stop codes name who owns the fix.
- `deliverability.py` is read-only; a DNS lookup that never answers is "unverified", never "not listed". Never use
  1.1.1.1/8.8.8.8 (Spamhaus and SURBL answer them with refusal codes). Read the LAST `Received:` header of an NDR's
  original headers for the sender's region.

## Fleet order (`fleet_order.py`)

**HARD RULE for any agent working in this module: never run it with `--apply`.** A Cloudflare registration is
$10.46 and non-refundable; an InboxKit mailbox purchase spends real wallet credits. `check` is the only stage safe
to run live (read-only, free). Full text: `docs/fleet.md`.

## Docs

| File | What it is |
|---|---|
| `ingest-flow.md` | **Source of truth for the pipeline.** Six stations, every decision rule, field-conflict policy, suppression logic, open items, decisions log |
| `hive-dispatch-agent.md` | Living contract with the Hive dispatch agent: the two JSON contracts, safety rules, and the agent runbook (§5) |
| `hive-gtm-hub-spec.md` | Handoff spec for the hive repo — `gtm_hub` toolkit registry entries, decision record, acceptance criteria. Hive-side work is out of scope in gtm-hub sessions |
| `smartlead.md` | Campaigns tab; sending provider, THE FLIP, enrollment fields; `SmartleadProvider` (WP11); WP12 |
| `dispatch.md` | WPL2 channels; LinkedIn engine side; ledger; dispatch; AI classification; size-aware reads |
| `people-bank.md` | C2/C4/C10 bank, stamp, identity, contact step; the Attio and pipeline gotchas in full |
| `review-approval.md` | R4/R7 `send_vars` / `review_email` approval gate |
| `webhooks.md` | WP14 ingress, auth, triage, dedupe, categories, completion sweep, `enrollment_repair` |
| `fast-reply.md` | Fast reply end to end, and its prod rollout runbook |
| `fleet.md` | `fleet.py`, `inboxkit_export.py`, `fleet_order.py`, `cutover.py`, `deliverability.py` |
| `instantly-legacy.md` | Instantly-API quirks: historical reads and a rollback only |

Dated history and fixed bugs: `context/history/ingest-build-history.md`. **Read the matching doc before changing
the modules it covers.**
