# tools/ingest — lead ingest pipeline

## State on 2026-09-16

- **Sending provider is Smartlead.** `SENDING_PROVIDER=smartlead` is set in
  `.env` and in the Lambda's environment; the flip already happened, it is
  not a future step. Instantly gets no writes ever again. Its history
  stays readable through `InstantlyProvider`, but nothing pushes leads or
  edits campaigns there anymore.
- **Live:** all 35 campaigns exist in Smartlead with tab ids in column K
  (`campaign_reconcile --provider smartlead`); webhook ingress is the
  Vercel proxy (`POST /api/webhook?source=smartlead&k=...`) because the
  Lambda's own Function URL is blocked account-wide; the completion sweep
  (`sweep_completed.py`) replaces Instantly's `campaign_completed` event,
  which Smartlead does not publish.
- **Operator entry points:** `campaign_reconcile.py --provider smartlead`
  (routing + config, `--routing-only` for the e2e check), `fleet.py`
  (connect / warm / bcc / report / oauth-status), `instantly_setup.py
  --provider smartlead` (pool, BCC, staggered starts; the name is
  historical, the tool is two-provider), `events.py` (webhook ingress),
  `sweep_completed.py` (daily completion sweep), `enrollment_repair.py`
  (one-off cohort repair, done), `cutover.py` (the go checklist, read-only),
  `dispatch.py` (`prepare` / `execute`, `--max-push N` for the pilot cap).
- **Tests, all green except one selftest currently in flux (LinkedIn work
  landing — see the bullet below for why):** `test_provider` 59,
  `test_smartlead` 38, `test_copy_doc` **84** (re-run 2026-09-17,
  superseding the 56 below — Smartlead-doc coverage plus real LinkedIn
  coverage, all passing), `test_fleet` 31, `test_preflight` 23,
  `test_schema` 36, `test_ledger` 3, `test_ingest` 202, `test_account_state`
  12, `test_dispatch_cap` 5. Selftests, all green: `instantly_setup
  --selftest`, `events --selftest`, `sweep_completed --selftest`,
  `enrollment_repair --selftest` (37), `cutover --selftest` (38, channel-tagged: 10
  email/both + 5 LinkedIn items — re-run 2026-09-17, up from the 9-check WP15-only
  count this file used to report).
  `campaign_reconcile --selftest` (223 checks) is the one exception —
  re-run 2026-09-17 it exits 1 on a single stale assertion, not a design
  gap; see below.
- **Run-report convention:** every station writes
  `tools/ingest/runs/<date>-<label>.json` (`--label`, default the input's
  basename); printing to stdout is never persisting. A run that doesn't
  balance (`arrived = passed + stopped`) still writes its report and exits 1.
- **Blocked on people, not code:** mailboxes from Jay's platform (fleet is
  built, Smartlead holds 0 accounts as of the last check) and Luka's go for
  the first live push, recorded in `context/process/loop-ledger.md`. See
  that file's hand-off report and `context/process/decisions.md` for the
  full decision trail.
- **LinkedIn, the second channel, re-checked 2026-09-17: further along
  than the 2026-09-16 snapshot below said, still not wired end to end.**
  `context/process/11-linkedin-heyreach.md` and this file's "WPL3" section
  below (after WP12) specify `campaign_reconcile --provider heyreach` and a
  second `copy_doc.py` parser for
  `context/strategy/linkedin-sequences-2026-09-16.md`. As last observed
  (2026-09-16), `copy_doc.py`'s LinkedIn parser had landed with no
  dedicated test coverage yet; **re-run 2026-09-17**, `python3 -m
  tools.ingest.test_copy_doc` now reports **84** checks (56 Smartlead-doc +
  28 LinkedIn), all passing — that half is genuinely done. `tools.ingest.
  heyreach` (WPL1) now exists on disk too (`heyreach.py`, `test_heyreach.
  py`, `fixtures/heyreach/`), which was not true on 2026-09-16 — and as of
  a second re-run later on 2026-09-17, **`python3 -m tools.ingest.
  test_heyreach` is green: 43 checks.** The `cmp-1` crash quoted above was
  already gone by the time of this later pass (fixed upstream of this
  note); three further bugs were found and fixed in the same pass, all
  inside `heyreach.py` alone, no test loosened to paper over them:
  `read_sequence_tree` built a `LinkedInSequence` without ever passing
  `view_profile_on_no_accept` through (always read back `False` even when
  the tree's not-accepted branch was a real `VIEW_PROFILE` node — fixed by
  checking the root's `unconditionalNode` type); `assign_accounts` called
  `self.accounts()` (a live `POST /li_account/GetAll`) unconditionally
  before its own dry-run/no-key guard, so a caller passing pure numeric
  seat ids in dry run still made a network call — fixed to skip the fleet
  fetch entirely when every entry in `emails` is already digits; and the
  golden fixture `sequence_built_4step.json` had gone stale — it was
  missing the `conditionalNode: END` this module's own build_sequence_tree
  docstring and this file's WPL1 design section both already documented
  for every MESSAGE node, so the golden fixture disagreed with the
  documented design rather than the code being wrong. Six more fixtures
  named in the WPL1 spec that did not yet exist were added with covering
  tests: `campaign_get_all.json` (the real 2-campaign list body, exercised
  by a new `campaigns()` test, distinct from the two synthetic
  `campaign_get_all_page{1,2}.json` pagination stubs), `sequence_built_
  4step_note.json` (280-char note + `view_profile_on_no_accept`, doubling
  as the regression fixture for the round-trip fix above), `add_leads_
  request_expected.json` + `add_leads_response.json` (a 2-lead push's
  golden request body and the documented response shape), `campaign_
  leads_502268.json` (drives a new `pause_lead` profile-URL-resolution
  test), and `stats_overall_502268.json` (drives a new `analytics()` test
  against the real lifetime numbers). **Live finding, `--smoke --smoke-
  write` run 2026-09-17, reproduced twice:** `POST /campaign/Create` now
  400s `{"LinkedInAccountIds":["The LinkedInAccountIds field is
  required."]}` on the empty-config throwaway `create_campaign` has always
  sent — a field this module's own docstring says is optional
  (`config["account_ids"]`, sent only when present). No campaign was ever
  created (the id never comes back on a 400), so there is no leftover to
  clean up and the ledger correctly stops the whole write phase
  `heyreach:create_failed`, blocking q4–q7 `heyreach:not_attempted` exactly
  as designed — but this is a genuine open question, not a bug this pass
  fixed: whether `create_campaign` should default to sending a known seat
  (e.g. 210622) when `config` carries none, or whether every caller must
  now supply `account_ids` explicitly, is a design call for whoever owns
  this module next (Luka, or WPL1's next iteration) — guessed at rather
  than decided, it risks silently assigning the wrong seat to a real
  campaign. Reports: `tools/ingest/runs/2026-09-17-wpl1-smoke.json`,
  `-wpl1-smoke-write.json`. `campaign_reconcile.py` has grown real internal
  heyreach support since 2026-09-16 — `id_column`/`id_index`/`channel_for`
  all branch on `"heyreach"`, the 50-char `HEYREACH_NAME_MAX` guard exists
  (`table:name_too_long`), and `VOCABULARY`/`FLAGS` already carry every
  closed-vocabulary entry the WPL3 section below describes — but **the
  CLI's own `--provider` flag still only accepts `instantly`/`smartlead`**
  (`argparse` `choices=("instantly", "smartlead")`, unchanged), so
  `campaign_reconcile --provider heyreach` cannot be invoked from the
  command line yet even though the functions it would call already know
  the word. `python3 -m tools.ingest.campaign_reconcile --selftest` still
  reports the same **223** checks as 2026-09-16, but **is no longer
  green**: re-run 2026-09-17 it exits 1 on one failure, `FAIL unknown
  provider raises: 'no exception' != 'ValueError'` — a fixture still
  asserts `id_column("heyreach")` raises `ValueError` (true before this
  landing work started), and nobody updated that one assertion once
  `id_column` grew a real `"heyreach"` branch that returns `"M"` instead of
  raising. A one-line fix for whoever finishes wiring the CLI flag, not a
  sign of a design gap. This is a moving, concurrently-edited target with
  real uncommitted work sitting in the tree as of 2026-09-17 (`git status`
  shows `campaign_reconcile.py`, `copy_doc.py`, `events.py`, `fleet.py`,
  `cutover.py`, `provider.py`, `reasons.py`, `sweep_completed.py` and their
  test files all modified, plus new `heyreach.py`/`test_heyreach.py`/
  `fixtures/heyreach/` not yet committed) — treat every number in this
  bullet as a snapshot, not a promise, and re-run the commands before
  trusting any of them again.
- **WPL2, the dispatch-side half of the LinkedIn channel, landed
  2026-09-17: `dispatch.py` routes email and LinkedIn out of the SAME
  `execute()` call.** Full design in this file's own "WPL2" section
  (below, before WPL3). `python3 -m tools.ingest.test_ingest` (202 checks,
  the WPL2 block included) and `python3 -m tools.ingest.test_dispatch_cap`
  (6 checks, cross-channel `--max-push`) both green as of this write,
  against `preflight.py`'s own concurrently-landed channel-aware API
  (`check_campaigns(channel=)`, `check_leads(linkedin_provider=)`,
  `fetch_account_views(linkedin_active_out=)`, `Gates.linkedin_active`,
  `Lead.channel`/`campaign_codes`/`identity`, `seat_report`) — this was a
  moving target while this unit worked; both sides converged to the same
  contract with no call-site guessing needed. `heyreach.py` (WPL1) already
  existed and needed no changes. Genuinely open, not this unit's file to
  fix: WPL3's `campaign_reconcile --provider heyreach` (the note two
  bullets up) is still not reachable from its own CLI, so there is no real
  HeyReach campaign id on the tab yet for a live `dispatch execute` to
  route to — the committed dry-run artifact
  (`tools/ingest/runs/2026-09-16-wpl2-dispatch-dry.json`) is fixture-based
  for exactly that reason, not a live-cohort run.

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
| `instantly_leads_cleanup.py` | — | Exports non-PM Completed/Paused campaigns to `context/research/data/instantly-exports/`, then optionally deletes those leads to free workspace slots. Instantly-only by design (the workspace lead cap it worked around does not exist on Smartlead's plan) |
| `attio.py` | — | The only module that talks to Attio |
| `bench_models.py` | — | Scores a candidate model against ground truth before you trust it |
| `schema.py` | — | Attio attribute + option management. Create-only: never deletes, renames or archives. `check` reads, `apply --apply` creates, `backfill-slice` stamps the slice |
| `smartlead.py` | — | `SmartleadProvider`, the whole `SendingProvider` surface against `https://server.smartlead.ai/api/v1`, plus the `--smoke` CLI that round-trips the open API questions. Auth is a QUERY PARAMETER |
| `smartlead_categories.json` | — | Smartlead lead-category name → our event name. Configuration, not code |
| `campaign_reconcile.py` | — | Make the sending provider match the Campaigns tab, and fail loudly while it doesn't. `--provider instantly\|smartlead` on the CLI today — `heyreach` is real internally (`id_column`/`id_index`/`channel_for`/`HEYREACH_NAME_MAX`/`VOCABULARY`/`FLAGS` already branch on it, WPL3 below) but is not yet an accepted `--provider` value on the argparse flag itself. `--routing-only` for the e2e check, `--variant-policy all\|first-only\|refuse` (Smartlead only — a HeyReach step is designed to carry exactly one variant, never truncated), `--content-copy doc\|placeholder` (default `doc`), `--apply` (designed to refuse the whole run exit 2 on `--provider heyreach` unless every LinkedIn section is marked `Approve: yes` — no flag skips this, once that path is wired up), `--selftest` (223 checks; **not currently green** — one stale heyreach-related assertion fails, see the state block above and WPL3 below) |
| `copy_doc.py` | — | Pure parser for the campaign-copy-review doc, the verbatim source of all 35 campaigns' copy and config on Smartlead, plus a second parser (`copy_doc.parse_linkedin*`, mirroring `parse_text`/`parse`) for the LinkedIn sequence doc (`context/strategy/linkedin-sequences-2026-09-16.md`), a different shape entirely (WPL3, below). `--validate PATH` for the Smartlead shape; `--linkedin --validate PATH` for the LinkedIn one |
| `cutover.py` | — | The WP15+WPL4 go checklist as a real, read-only tool. Fifteen live-evaluated items, channel-tagged (`'email'`, `'linkedin'` or `'both'`) — ten original email/both items plus five LinkedIn items (`11-linkedin-heyreach.md` §4), no `--apply` anywhere. `--channel email\|linkedin\|all` (default `all`) filters which rows run; `report['go_by_channel']` reports `{'email': ..., 'linkedin': ...}` separately. `--strict` (exit 1 while go is false), `--min-mailboxes`, `--webhook-id`, `--selftest` (40 checks) |
| `enrollment_repair.py` | — | Closes false `Active` state a failed push leaves behind. `--cohort PATH`, `--failed-run PATH`, `--since`, `--apply` (nothing in the codebase calls this for it; standing instruction is dry only), `--selftest` |
| `events.py` | — | Webhook event ingress; Instantly and Smartlead (and HeyReach) POST here. `--report`, `--replay FILE`, `--selftest` |
| `fleet.py` | — | Smartlead mailbox pool management, plus (WPL4 unit B) the LinkedIn seat report. Subcommands `connect --csv PATH [--apply]`, `warm [--apply]`, `bcc [--apply]`, `report`, `oauth-status`, `seats` (report/oauth-status/seats always read-only) |
| `sweep_completed.py` | — | Deterministic completion sweep, provider-agnostic; replaces the `campaign_completed` event Smartlead never sends. `--apply`, `--limit N`, `--provider`, `--selftest` |
| `fix_blocked.py` | — | One-off: separates "bad email address" (`do_not_contact`) from "this person opted out" |
| `qualify.py` | — | The ICP gate CLI. `sweep [--apply]` re-checks the Campaign queue against `icp.json` |
| `segment.py` | 6 | Segment key and variable flattening: one definition, two callers (queue building and dispatch's lead payload) |
| `enrich.py` | 3 | Station 3 (company/person facts): niche, sub_niche, signal, slice; feeds `screen.py`'s account rule |
| `pipeline.py` | — | The six stations as one callable, returning a structured report. The CLI renders it, the Lambda serialises it |
| `ledger.py` | — | The ledger law itself: `arrived = passed + stopped`, closed reason per stop, no row vanishes or passes twice |
| `report.py` | — | Persists the ledger law to `tools/ingest/runs/<date>-<label>.json`. Printing is not persisting |
| `reasons.py` | — | The closed reason vocabulary for every station in this package |
| `run.py` | — | The `run` CLI entry point: `inspect` / `clean` / `match` / `run` (see command block above) |

**Test modules** (all green as of 2026-09-16, run with `python3 -m tools.ingest.<name>`, no network):

| Test module | Checks |
|---|---|
| `test_provider.py` | 59 |
| `test_smartlead.py` | 38 |
| `test_copy_doc.py` | 84 |
| `test_fleet.py` | 31 |
| `test_preflight.py` | 23 |
| `test_schema.py` | 36 |
| `test_ledger.py` | 3 |
| `test_ingest.py` | 202 |
| `test_account_state.py` | 12 |
| `test_dispatch_cap.py` | 5 |

Plus the CLIs whose own fixture suites live behind `--selftest` rather than a
sibling `test_*.py` file: `campaign_reconcile --selftest` (223 checks),
`instantly_setup --selftest`, `events --selftest`, `sweep_completed
--selftest`, `enrollment_repair --selftest` (37), `cutover --selftest` (38,
channel-tagged: 10 email/both + 5 LinkedIn items).

**LinkedIn coverage: `test_copy_doc.py` is done, `campaign_reconcile
--selftest` is not yet green.** WPL3 adds LinkedIn coverage to both suites
rather than open new files, matching how Smartlead's variant and schedule
fixtures were folded into the same two suites in WP12. **Re-observed
2026-09-17** (both commands actually re-run at the end of this write, per
this file's own rule to never quote an invented count): `test_copy_doc`
reports **84** (56 Smartlead-doc + 28 LinkedIn), all passing — that half is
done. `campaign_reconcile --selftest` still reports the same **223**
checks it did on 2026-09-16, but the count is no longer the whole story:
it now **fails**, exit 1, `FAIL unknown provider raises: 'no exception' !=
'ValueError'` — a fixture still asserts `id_column("heyreach")` raises
`ValueError` (true before this landing work started), and nobody updated
it once `id_column`/`id_index`/`channel_for` grew real `"heyreach"`
branches. The reconcile side has real internal heyreach support now —
`HEYREACH_NAME_MAX`, the `VOCABULARY`/`FLAGS` entries the WPL3 section
below documents, `build_heyreach_config`, `view_from_heyreach` — but the
CLI's `--provider` flag itself still only accepts `instantly`/`smartlead`,
so none of it is reachable from the command line yet, and the one failing
assertion means `--selftest` cannot be called green even for what has
landed. `tools.ingest.heyreach` (WPL1) also now exists on disk — as of a
later re-run the same day, **`python3 -m tools.ingest.test_heyreach` is
green, 43 checks** (see the WPL1 state note above and "The HeyReach
provider (WPL1)" section below for the three bugs this pass fixed and the
live `--smoke --smoke-write` finding it surfaced). Re-run all three
commands before trusting any count in this section again
— this whole package is mid-flight with real uncommitted changes in the
working tree as of 2026-09-17.

**Everything is dry-run by default.** `Attio(dry_run=True)` is the constructor
default, so a caller who forgets gets a no-op rather than a surprise mutation.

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

## WP12 — the 35 campaigns in Smartlead

`campaign_reconcile.py`'s `--provider smartlead` path extends the same
name-keyed, idempotent reconciler that already does this job for Instantly;
`copy_doc.py` is the new module supplying its content. Read
`context/process/10-smartlead-migration.md` §3.2 for the full design; the
load-bearing facts for anyone editing either module:

- **Column K, never column M.** The design (§3.1) proposed the Smartlead id
  at column M; the standing instruction (2026-09-16) moved it to **K**,
  header `Smartlead id`, immediately after J (`live`) rather than skipping
  two columns. `campaign_reconcile.id_column()` selects it from the provider
  name exactly as `provider.resolved_name()`/`SENDING_PROVIDER` already
  selects the client. **WP15's equivalent read in `tools/planner/sheet.py`
  (design §1.9 row 67) must use K too** — this note exists so WP15 does not
  re-derive M from the design doc.
- **Column B (`instantly_id`) is frozen and is NEVER written by the
  smartlead path** — not a data cell, not the header. The B1 header rename
  is behind `--rename-b-header`, default off; every run prints B1's current
  value instead. History stays readable and a rollback stays a one-line env
  change.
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
  rows fails `check:vars_missing`. The tab's column I is never written by
  this tool.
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

`dispatch.py` routes both channels out of the SAME `execute()` call. Read
`context/process/11-linkedin-heyreach.md` for the full design and
`decisions.md`'s 2026-09-16 18:16 entry (plus its 18:18 amendment) for
Luka's grill answers. The load-bearing facts:

- **Three reserved top-level keys in a routing.json, not one.** Beside the
  existing `"people"` (the batch allowlist): `"channels"`
  (`{campaign_id: "Email" | "LinkedIn"}`, `dispatch.CHANNELS_KEY`) says which
  provider owns a given campaign id THIS run; `"person_channel"`
  (`{person record id: "Email" | "LinkedIn"}`, `dispatch.
  PERSON_CHANNEL_KEY`) says which channel a given person is assigned to.
  `normalize_routing` skips all three. **Every lookup against either map
  defaults to `'Email'`** when the key is absent or the id/person is
  missing from it — so every routing.json written before 2026-09-16, and
  every hand-written table with no `channels`/`person_channel` key at all,
  behaves byte for byte as it always did (regression-locked by
  `test_wpl2_routing_reserved_keys_regression`). `segment.py` is
  DELIBERATELY untouched: the segment key stays the same six
  " / "-joined parts, and never learns the word "channel" — one segment
  can (and, on a live day, will) legitimately hold both an Email person
  and a LinkedIn person at once, since niche/sub_niche/size/seniority/
  role/outreach_track say nothing about which platform reaches them.
- **`Dispatcher.linkedin_provider` is lazy.** A constructor keyword,
  `None` by default; `_ensure_linkedin_provider()` builds it via
  `sending_provider.get(name="heyreach", dry_run=self.attio.dry_run)` the
  FIRST time `execute()` actually finds a cid under `channel_for(cid) ==
  "LinkedIn"` in the routing's `channels` map. An all-email run never
  calls this and therefore never needs `HEYREACH_API_KEY` in the
  environment at all — the same "a provider only speaks up when it's
  actually in play" posture the whole package already holds for
  `SENDING_PROVIDER`. `Dispatcher.channel_for(cid)` / `.provider_for(cid)`
  are the two public lookups everything else in `execute()` (and any
  future caller) uses instead of re-deriving the answer.
- **The campaign gate runs twice, once per channel, then merges.**
  `cids_all` (every campaign id any segment's routing entry names) splits
  into `email_cids`/`li_cids` by `channel_for`; `preflight.check_campaigns`
  is called once per non-empty list, each with its own `channel=` kwarg
  and its own provider, and the two judged dicts merge into ONE `campaigns`
  dict keyed by cid — everything downstream (`live_plan`, the push loop,
  the report) reads that one merged dict and never has to know which call
  produced which entry. **`campaign_channel_conflicts`** (a new report
  key): if a cid the routing calls LinkedIn also resolves to a real
  campaign on the EMAIL provider (a Campaigns-tab defect — the same
  literal id used for two different rows, column K and column M
  colliding), it is recorded there and treated as Email for the rest of
  the run — never silently pushed to the vendor the tab's OTHER column
  meant. Checked only when there IS a LinkedIn cid to check (an all-email
  run never makes this extra read, and never force-builds the LinkedIn
  provider to do it) and only in the email→LinkedIn direction (checking
  every email cid against HeyReach too would force-build the LinkedIn
  provider on every run, exactly what an all-email run must never do).
- **Stage 1 (`dispatch`) is channel-aware, same codes, same meanings.**
  `ch = person_channels.get(q.record_id, "Email")`; reachable is
  `_email_ok(person)` for Email, `bool(Attio.value(person, "linkedin"))`
  for LinkedIn. `dispatch:waiting_for_heyreach` and `dispatch:no_channel`
  are UNCHANGED codes with their exact pre-WPL2 meanings: a person the run
  cannot reach on their OWN assigned channel who nonetheless carries a
  `linkedin` value is still `waiting_for_heyreach` (LinkedIn is a real
  option for them, just not this run's assignment); neither reach existing
  at all is `no_channel`. No new dispatch-stage code exists or is needed.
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
  byte, because `profileUrl` is HeyReach's own identity key — and
  `"channel": "LinkedIn"`. `custom_variables` is REPLACED with a reduced
  set (`dispatch.LINKEDIN_CUSTOM_VARS = ("outreach_hook",)`): `first_name`
  and `company_name` read back off the payload's own built-ins, plus
  `outreach_hook` from `flatten()` only when the person actually has one
  — never the other ~25 keys a full `flatten()` would send. **`
  sender_first_name` is never sent from here** — it is HeyReach's OWN
  sender variable, filled from the seat pairing at push time
  (`preflight.NON_LEAD_COPY_TOKENS` carries the matching exclusion so the
  required-variable guard never demands it from a lead). `resolve_required`
  / `missing_required` are UNCHANGED and still judge whichever payload was
  actually built — one resolver, so a lead is never held for a fact the
  guard thinks it has, or the reverse, on either channel.
- **The provider contract with `heyreach.py` (WPL1), verbatim, proven
  live by `test_heyreach.py`.** Dispatch hands `HeyReachProvider.add_lead
  (cid, lead)` OUR vocabulary — `{profile_url, first_name, last_name,
  company_name, email, custom_variables: {name: value}}`, the SAME shape
  `add_lead` already takes for Email — and the provider translates it to
  HeyReach's `accountLeadPairs[].lead` shape (`profileUrl`, `firstName`,
  `lastName`, `companyName`, `emailAddress`, `customUserFields:
  [{name, value}]`) and pairs it with a seat id. The provider adapts to
  us, never the reverse; `dispatch.py` has no idea HeyReach's field names
  exist.
- **`_enroll_and_push(q, cid, name, payload=None, *, provider=None,
  channel="Email")`.** `provider` defaults to `self.provider` (every
  pre-WPL2 call site omitted it and keeps behaving identically); the
  per-channel push loop passes `self.provider_for(pick)` and the person's
  own channel explicitly. The enrollment row writes `provider:
  <provider.name>`, `channel: channel`, and
  `enrollment_id_slug(provider.name)` -> the campaign id — a HeyReach push
  writes `heyreach_campaign_id` and NEVER touches `instantly_campaign_id`
  or `smartlead_campaign_id`, the same discipline that already keeps a
  Smartlead push off Instantly's own column. Write-then-push order is
  UNCHANGED and load-bearing; `PushFailed`/the rollback pass (close the
  dangling enrollment to `'Never sent'`, restore the company's prior
  `sweep_state` when nobody else at that company succeeded this run) is
  proven for a HeyReach push too by `test_wpl2_heyreach_push_failure_
  rollback`. **`self._history` now reads each enrollment ROW's OWN
  `provider` field** (falling back to the run's default provider only for
  a legacy row written before that field existed) to pick which id-slug
  column to read — the pre-WPL2 version assumed one provider for the
  whole run, which would have silently ignored half of a mixed run's own
  history.
- **`report["pushed"]` sums every provider actually used this run**
  (`sum(p.pushes_skipped for p in used)`, subtracted from `routed`; `0`
  only when EVERY used provider is dry) — `used` is `[self.provider]` plus
  `[self.linkedin_provider]` when a LinkedIn campaign was actually in play
  this run. `needs_activation` entries gained a `"channel"` field so the
  go step knows which provider's own activation call applies (HeyReach's
  `StartCampaign` for a LinkedIn draft, the email provider's `activate()`
  otherwise) — a draft LinkedIn campaign is pushed then activated exactly
  like an email draft, never before.
- **Pre-flight wiring**, all on the API `preflight.py` (U2, landed
  2026-09-16) actually exposes: `check_campaigns(provider, cids, strict=,
  channel=)`; `fetch_account_views(..., linkedin_active_out=)` feeds
  `Gates(linkedin_active=)`; `check_leads(provider, leads, icp=, gates=,
  strict=, linkedin_provider=)` fetches membership from BOTH providers
  and merges by identity (`Lead.identity`: lowercased email for Email,
  `preflight.linkedin_key(...)` for LinkedIn); `preflight.fetch_lead_cap`
  keeps being computed from the EMAIL provider only — HeyReach publishes
  no such cap, and this must never move. `preflight.seat_report(self.
  linkedin_provider)` rides into the report's `preflight.seats` key
  whenever a LinkedIn campaign was in play this run (never on an
  all-email run, same "don't ask a question that wasn't in play" rule as
  the conflict check above). `capacity` (the email fleet's own daily-send
  read) is untouched — its shape is read elsewhere and must not move.
- **The new pre-flight codes** (U2's `reasons.py`/`preflight.py`; read
  them there, this file only summarises — never edit that vocabulary from
  here): `preflight:no_seat` and `preflight:sequence_missing` are
  CAMPAIGN-level blocking facts (`judge_campaign`'s own `blocking_codes`,
  never a `failures` entry — the same "flag, don't fail the campaign
  outright" precedent `preflight:draft_needs_activation` set) carried onto
  every lead the campaign would have held via `Lead.campaign_codes` — the
  dispatch-side half of this is the intersection computed in the
  `leads`-building loop: the bare codes EVERY live option for that lead
  shares, the same "only when every option would hold them" rule
  `cannot_go` already uses. `preflight:no_profile_url` is LinkedIn's
  counterpart to `preflight:email` — a LinkedIn lead with no `linkedin`
  value at all. `preflight:do_not_contact` runs on BOTH channels, ahead of
  everything else (defence in depth behind `screen.py`'s own upstream
  suppression). `preflight.CHANNEL_ACCOUNT_CAP` (`{"Email": 4,
  "LinkedIn": 2}`) and `LINKEDIN_ACCOUNT_WINDOW_DAYS` (14) are the
  per-channel account-cap facts `judge_batch` now reads instead of one
  fixed number for every channel.
- **Tests.** `test_ingest.py`'s WPL2 block (`_FakeHeyReach`/
  `_RejectingHeyReach` beside `_FakeInstantly`/`_RejectingInstantly`,
  `_li_campaign()` beside `_campaign()`, `_person(..., linkedin=,
  do_not_contact=)`): `test_wpl2_use_case_token_linkedin`,
  `test_wpl2_linkedin_payload_shape`,
  `test_wpl2_routing_reserved_keys_regression`,
  `test_wpl2_mixed_channel_dispatch_one_run` (one execute() call, one
  segment, both channels, both providers, enrollment shapes, ledger
  balance, `waiting_for_heyreach` no longer fires for a reachable LinkedIn
  person), `test_wpl2_segment_channel_filtering`,
  `test_wpl2_heyreach_push_failure_rollback`,
  `test_wpl2_preflight_codes_reachable` (the four new codes, called
  directly against `preflight.judge_lead`/`judge_campaign`).
  `test_dispatch_cap.py` gained `test_dispatch_max_push_cap_spans_channels`
  — `--max-push` ranks every channel's push candidates together, in ONE
  pass, over the whole run; the cap is a property of the run, never of a
  channel. A dry run against fixtures (mirroring the mixed-channel test
  byte for byte) is committed at
  `tools/ingest/runs/2026-09-16-wpl2-dispatch-dry.json`.

## WPL3 — the 8 LinkedIn campaigns in HeyReach

`campaign_reconcile.py`'s `--provider heyreach` path extends the same
name-keyed, idempotent reconciler that already does this job for Instantly
and Smartlead; `copy_doc.py` grows a second, independent parser for the
LinkedIn sequence doc. Read `context/process/11-linkedin-heyreach.md` for
the full design and `context/process/decisions.md`'s 2026-09-16 18:16 entry
(plus its 18:18 amendment) for Luka's grill answers. **Landing status
re-observed 2026-09-17, superseding the 2026-09-16 snapshot below:**
`copy_doc.py`'s LinkedIn parser (WPL3 Unit 1 — `parse_linkedin`/
`parse_linkedin_text`/`parse_linkedin_lenient`/`parse_linkedin_text_lenient`,
the `LinkedInSpec` dataclass, `--linkedin --validate`) **has landed and has
real test coverage now**: `python3 -m tools.ingest.test_copy_doc` reports
**84** checks, all passing (56 Smartlead-doc + 28 LinkedIn) — on 2026-09-16
this suite still reported 56, no dedicated LinkedIn coverage yet; that gap
is closed. `tools.ingest.heyreach` (WPL1) now exists on disk
(`heyreach.py`, `test_heyreach.py`, `fixtures/heyreach/` — none of which
were there on 2026-09-16), and as of a later 2026-09-17 pass its suite is
green: `python3 -m tools.ingest.test_heyreach` reports 43 checks, all
passing (see "The HeyReach provider (WPL1)" section below for the bugs
fixed and the live-smoke finding). On the reconcile side, `campaign_reconcile.py`
has grown substantial internal heyreach support since 2026-09-16 —
`id_column`/`id_index`/`channel_for` branch on `"heyreach"`, the
`HEYREACH_NAME_MAX` 50-char guard exists, `VOCABULARY`/`FLAGS` already
carry every closed-vocabulary entry this section documents below,
`build_heyreach_config`/`view_from_heyreach` exist — but **the CLI's own
`--provider` flag still only accepts `instantly`/`smartlead`**
(`argparse choices=("instantly", "smartlead")`, unchanged), so
`campaign_reconcile --provider heyreach` cannot be invoked from the
command line yet, and `python3 -m tools.ingest.campaign_reconcile
--selftest` — still 223 checks, the same total as 2026-09-16 — now
**fails**: `FAIL unknown provider raises: 'no exception' != 'ValueError'`,
a fixture that predates `id_column`'s real heyreach branch and was never
updated once that branch stopped raising. None of this is a design gap;
it is a status snapshot of code sitting uncommitted in the working tree as
of 2026-09-17 (`git status` shows `campaign_reconcile.py`, `copy_doc.py`,
`events.py`, `fleet.py`, `cutover.py`, `provider.py`, `reasons.py`,
`sweep_completed.py` and their test files modified, plus the new
heyreach files untracked). Everything below is the design this unit was
asked to record for whoever finishes landing WPL1 and the rest of WPL3 —
read each bullet's own "landed" vs "designed" framing (updated where this
re-check found it stale) rather than assuming the section is all one or
the other, and re-run the three commands above before trusting any count
in this write again. The load-bearing facts:

- **Column L is the switch, column M is the id.** The Campaigns tab's
  `channel` column (`Email` | `LinkedIn`, blank = `Email`) selects the
  provider per row — the same job `SENDING_PROVIDER` does at the whole-run
  level for Instantly/Smartlead, but per-row instead, because both channels
  route out of the same tab at once. Column M, header `HeyReach id`, holds
  the HeyReach campaign id for a LinkedIn row exactly as column K holds
  Smartlead's. **Columns B (Instantly, frozen history) and K (Smartlead)
  are never written by this path** — same posture as WP12's "column K,
  never column M" rule, mirrored. `id_column()`/`id_index()` (this file's
  "Column K, never column M" bullet above) grow a third branch for
  `"heyreach"` returning column M / `COL_HEYREACH_ID`, so every caller that
  already asks these two functions for "the provider's id column" — this
  module's own `plan()`/`check_stage`, and `tools/planner/sheet.py`'s read
  named there as WP15's job — answers correctly for all three providers
  from one place, never three separate column-letter constants scattered
  across two packages.
- **The channel filter is symmetric, and that is what protects WP12.** A
  smartlead or instantly run excludes every LinkedIn row; a heyreach run
  excludes everything else. Excluded rows never arrive at a stage — the
  same treatment a blank separator row already gets — but every excluded
  row is still named in the run report under `excluded_rows`, so "why did
  this row not show up" is answerable from the report alone. **Warning for
  whoever owns `instantly_setup.py` next:** that script still reads the tab
  through `tab_rows`, which has NOT adopted `select_channel` — its
  signature was deliberately kept 2-tuple (`(rows, count)`, no channel
  filter) for exactly this reason, so a smartlead-only script cannot
  silently start iterating LinkedIn rows the day someone adds a channel
  argument elsewhere without checking every caller first. Adopting the
  filter there is that file's owner's job, not something this doc's design
  did for them.
- **The name grammar**: `li/<approach>/<level>/<persona>/<note|no-note>`,
  a fifth token added onto the existing `Name` grammar (this file's "name
  grammar" section, `campaign_reconcile.Name`) purely for the split test —
  HeyReach's own campaign-name field caps at 50 characters (confirmed live,
  `context/research/heyreach-api-2026-09-16.md` §9's `create_campaign`
  row), well inside which every one of the 8 named campaigns in
  `11-linkedin-heyreach.md` §2 already sits (the longest,
  `li/content/L2/Manager/no-note`, is 30). A row whose assembled name
  exceeds 50 stops `table:name_too_long` — a new closed reason in
  `VOCABULARY["table"]`, alongside the existing `table:bad_name` /
  `table:duplicate_name` — rather than being silently truncated the way
  HeyReach itself might truncate it server-side.
- **The copy source and the two parsers — landed.** LinkedIn's copy lives
  in `context/strategy/linkedin-sequences-2026-09-16.md`, parsed by
  `copy_doc.parse_linkedin`/`parse_linkedin_text` (all-or-nothing, mirroring
  `parse`/`parse_text`'s own contract) and their lenient siblings
  `parse_linkedin_lenient`/`parse_linkedin_text_lenient` (one malformed
  `li/…` section never costs the other seven, matching
  `parse_lenient`/`parse_text_lenient`'s posture) into a `LinkedInSpec`
  dataclass (a tuple of `LinkedInMessage`, request first) — a genuinely
  different doc shape from the Smartlead copy-review doc `copy_doc.parse`
  already reads, not a second consumer of the same grammar, and reusing
  only `scan_tokens` (now takes `known`/`unfillable` keyword overrides so
  the LinkedIn path can accept `sender_first_name` without loosening what
  the Smartlead path calls unmapped) and `CopyDocError`:
  - `## ` section headings (the Smartlead doc uses `### `); the heading text
    IS the tab name, same join-key discipline as WP12.
  - `**Request**` / `**Message 1**` / `**Message 2**` / `**Message 3**`
    labelled fenced code blocks per section, no config table at all (no
    bcc/delay/schedule fields to parse — HeyReach's schedule and seats are
    provider-side, not copy-side) and no variant markup (HeyReach's tree
    carries exactly one variant per step; the split test here is *two whole
    campaigns*, `note` vs `no-note`, not an A/B variant inside one).
  - Tokens are **already** snake_case (`{{first_name}}`,
    `{{company_name}}`, `{{outreach_hook}}`, `{{sender_first_name}}`) —
    the Smartlead doc's `copy_doc.VAR_RENAMES` mechanical rewrite
    (`{{firstName}}` → `{{first_name}}`) has nothing to do on this doc,
    because the LinkedIn doc was written directly in the repo's own
    vocabulary rather than cloned from Instantly-era copy.
  - `{{sender_first_name}}` **survives untouched** — it is not the
    signature token (`{{accountSignature}}`) `copy_doc.strip_signature`
    strips on the Smartlead path, so that function is never called on this
    doc's text at all. **No renames, no signature strip, no transformation
    of any kind happens on this parse path** — the doc's text goes into
    `LinkedInSpec`/`LinkedInMessage` byte-for-byte (double-brace tokens
    included); the `{{token}}` → `{token}` rewrite belongs entirely to
    `heyreach.py` (below), the same one-inversion-site discipline that
    already protects Smartlead's delay math from a second silent copy.
- **Delays are `[0, 3, 7, 0]` in OUR after-semantics — landed as
  `copy_doc.LINKEDIN_DEFAULT_DELAYS = (3, 7)`.** Request = 0 (message 1
  fires the instant the connection is accepted, not on a timer — there is
  no "wait after the request" concept once acceptance itself is the
  trigger); message 1 → +3 for message 2; message 2 → +7 for message 3;
  message 3 is the last step, 0. The doc as written today carries no
  `(+N days)` label on any `**Message N**` heading (verified: every
  section's headings read plain `**Message 2**`, not `**Message 2 (+3
  days)**`), so **the parser flags every one of the 8 rows'
  `LinkedInSpec.delays_defaulted = True`** — `campaign_reconcile.copy_stage`
  (not yet landed) is expected to surface that as `copy:delay_defaulted` on
  every row, the default applied rather than refused, so the run report
  says so instead of pretending the number came from the doc. Adding an
  explicit `**Message 2 (+3 days)**` heading (the parser's `_LI_LABEL_RE`
  already accepts this form and sets `delay_explicit = True` on that
  message) is how a future edit makes a campaign's delay explicit instead
  of defaulted. **The interpretation this default landed on:** "message 2
  after 3 days → message 3 after 7 days" is read as each interval counted
  from the message before it (day 10 from acceptance, cumulative), never
  both counted from acceptance (which would put message 3 at day 7, before
  message 2's own day-3 send) — the code computes exactly this
  (`LINKEDIN_DEFAULT_DELAYS[i-1]` per gap, not per message index from zero).
  This is a reading of decisions.md's prose, not a sentence decisions.md
  states in black and white — worth Luka's eyes once volume makes the
  cumulative-vs-independent distinction matter.
- **The contract with `heyreach.py` (WPL1), verbatim.** This package speaks
  only flat `provider.Step`/`Variant` — never a HeyReach tree — going in and
  coming out. `Variant.subject` carries the node kind
  (`connection_request` | `message`) rather than an email subject line,
  since a LinkedIn step has no subject; exactly one variant per step,
  always (HeyReach has no A/B primitive inside a single campaign's
  sequence, per WPL1's own module doc above — "exactly one variant per
  step"). The branching `conditionalNode`/`unconditionalNode` tree and the
  `{{token}}` ↔ HeyReach single-brace `{token}` rewrite live **inside
  `heyreach.py` on both write and read** — the same boundary rule that
  keeps Smartlead's delay inversion in exactly one file (this file's "the
  delay inversion, both directions, lives only in `smartlead.py`" bullet,
  echoed for HeyReach in that module's own new section below).
  `Campaign.senders` carries the assigned seats (both Luka's and Mahan's,
  once connected); HeyReach's own status string is preserved unmangled in
  `Campaign.raw["status"]`, and `FAILED` (the live status the one existing
  Solar campaign carries today, §8 of the research doc) normalises to our
  `unhealthy`, the same word `preflight.judge_campaign` already judges for
  every other provider. **The defence against a WPL1 divergence:** the
  check stage compares the doc's copy against the live read-back using
  *canonicalised* tokens (both sides' `{{x}}`/`{x}` spellings folded to one
  form before comparing) and flags `check:token_syntax_normalised` rather
  than failing the row outright — so if `heyreach.py`'s rewrite ever drifts
  from what this package expects, the run report says so in plain sight
  instead of every LinkedIn row silently stopping `check:sequence_mismatch`
  for a reason that has nothing to do with the actual copy.
- **The apply order, and why it is idempotent.** Seats are fetched once per
  run, up front (`provider.accounts()`); an empty result stops the whole
  apply `apply:no_seats` — nothing is created — because a campaign with no
  seat to send from is not a real campaign yet. **This is not a
  hypothetical**: HeyReach's `li_account/GetAll` listed **0 seats on
  2026-09-16** despite seat `210622` (Luka's) demonstrably still sending on
  the live Solar campaign and visible in the inbox (research doc §3/§8) —
  two genuinely *connected* seats (Luka's reconnected, Mahan's newly added)
  is a go precondition stated in the design, not a number this package can
  verify past what the API tells it. Per-campaign the order is: create
  (DRAFT) → `set_sequence` → `assign_accounts` → read the campaign back and
  verify name, sequence and seats all match → only then write the id to
  column M. Writing the id last, after verification, is the same WP12
  lesson repeated: a campaign that dies partway through (sequence written,
  seats not yet assigned, say) is picked up and *adopted by name* on the
  next run instead of being duplicated, because an id-less row with a
  matching live campaign name is a re-entry point, not a fresh create.
  **Unchanged rows are re-examined every run** (never skipped just because
  column M is already populated) and written to only when a real diff
  shows up against the doc — the same posture WP12's `adopt` branch already
  holds for Smartlead. **A rename or a sequence write is refused against an
  IN_PROGRESS campaign**, because HeyReach reverts an edited
  SCHEDULED/active campaign back to DRAFT as a side effect of any
  `UpdateSettings`/`UpdateSequence` call (research doc §6/§9) — the exact
  same "any edit can un-pause or un-schedule the thing you're trying to
  fix" hazard class as Instantly's PATCH-pauses-active bug and Smartlead's
  ACTIVE-can't-be-edited constraint, and `heyreach.py`'s own
  pause-edit-resume wrapper (its new section below) is where that recovery
  lives, not here.
- **Two verdicts for LinkedIn**, the same split WP12 introduced for
  Smartlead and for the identical reason. **ROUTING** = the 8 LinkedIn tab
  rows are 8 correctly named HeyReach campaigns whose flattened sequence
  matches the doc per step and per note (connection note text, or its
  absence, counted like any other step's copy). **CONFIGURED** additionally
  requires at least one assigned seat — `check:not_configured` with detail
  `no_seat_assigned` — **the only reason that can fail CONFIGURED without
  failing ROUTING**, exactly mirroring how an empty Smartlead sender pool
  never broke WP12's routing number. `check:campaign_failed` (the
  provider's own status normalises to `unhealthy`) and
  `check:sequence_mismatch` (the flattened live read disagrees with the doc
  on any step or note) fail **both** verdicts — neither is a
  configuration-only gap.
- **The approval gate.** `--apply` refuses the **whole run**, exit 2,
  unless every one of the 8 LinkedIn sections in the strategy doc carries
  an `Approve: yes` line — decisions.md's 2026-09-16 18:16 entry makes
  Luka's copy approval the condition for creating these 8 campaigns at all,
  the same standing rule content-lane copy already lives under. **As
  written today, the strategy doc records approval only in the companion
  Google Doc** (linked from the loop ledger's 2026-09-16 18:22 entry) — the
  markdown file itself carries the single sentence describing that
  convention, not a single per-section `Approve: yes` line (verified by
  reading the file directly: none of its 8 sections carries one yet). **The
  unblock**: someone copies each campaign's verdict from the Google Doc
  into its own `Approve: yes` line in
  `context/strategy/linkedin-sequences-2026-09-16.md` — there is no flag,
  env var, or CLI argument anywhere in this design that skips the gate.
- **What this package never does.** No leads — `add_lead` is never called
  from anywhere in this path. No `StartCampaign` — every created campaign
  is left DRAFT, exactly like WP12 leaves Smartlead campaigns DRAFTED. No
  activation under any flag, `--apply` included. No delete — HeyReach
  publishes no campaign-delete endpoint at all (research doc §9), so this
  was never an option to begin with. No write to Instantly, ever, and no
  write to columns B, K, or J (the tab's `live` flag) — those stay exactly
  whatever the email-side tooling and Luka's own hand last set them to.
  Pushing leads and starting campaigns both need their own go rows in
  `context/process/loop-ledger.md`, the same two-gos structure
  `11-linkedin-heyreach.md` §4 lays out (pilot of 10 requests, then the
  day's block).
- **The closed vocabulary this package adds**, module-local in
  `campaign_reconcile.VOCABULARY`/`FLAGS` exactly like the nine `copy:*`/
  `apply:*`/`check:*` codes WP12 added for Smartlead — `reasons.py` is the
  ingest/dispatch station list and is deliberately untouched by any of
  this:
  - `table:name_too_long` — the assembled `li/...` name exceeds HeyReach's
    50-character cap.
  - `copy:not_approved` — the section's `Approve: yes` line is missing or
    reads anything else; also what fires the whole-run `--apply` refusal
    above.
  - `copy:note_too_long` — a connection note exceeds 300 characters, landed
    as `copy_doc.LINKEDIN_NOTE_MAX = 300` and sourced from decisions.md's
    2026-09-16 18:16 entry ("300-character note request"), **not** the
    linkedin-sequences doc's own looser prose ("a note under 280
    characters") — the two disagree by 20 characters; the code follows the
    grill decision, and every one of today's 4 note requests is well under
    either number (123–148 chars measured in the doc) so the gap has not
    mattered yet.
  - `copy:missing_message` — the doc's section is missing one of Request /
    Message 1 / Message 2 / Message 3.
  - `apply:no_seats` — zero connected seats at apply time; nothing created.
  - `check:campaign_failed` — the live campaign's normalised status is
    `unhealthy`.
  - `check:sequence_mismatch` — the flattened live read disagrees with the
    doc on a step or a note.
  - Flags (informational, never change a row's fate): `copy:delay_defaulted`
    (the `[0,3,7,0]` default was applied because the doc carries no `(+N
    days)` label — true of all 8 rows today), `copy:no_note_request` (the
    `no-note` variant's blank Request block is the intended shape, not a
    missing one), `copy:approval_unmarked` (the section has no `Approve:`
    line of either kind yet, distinct from an explicit `changes` — a
    softer signal than the hard `copy:not_approved` stop above),
    `check:token_syntax_normalised` (the WPL1 defence bullet above).
- **Runbook**, in the repo's standard `set -a && . ./.env && set +a` form,
  once WPL1/WPL2 land and the copy is approved:
  ```
  set -a && . ./.env && set +a && python3 -m tools.ingest.campaign_reconcile --provider heyreach --label wpl3-dry
  set -a && . ./.env && set +a && python3 -m tools.ingest.campaign_reconcile --provider heyreach --routing-only --label wpl3-routing
  set -a && . ./.env && set +a && python3 -m tools.ingest.campaign_reconcile --provider heyreach --apply --label wpl3-apply
  python3 -m tools.ingest.campaign_reconcile --selftest
  ```

### 2026-09-17 (test writer pass) · fixtures rebuilt to the 17-row spec, selftest green at 347, CLI already takes `--provider heyreach`

Two stale facts this file carried above, corrected on direct re-run today:

- **`--provider heyreach` already works on the CLI.** `argparse`'s
  `choices` for `--provider` is `("instantly", "smartlead", "heyreach")` —
  this was true in the working tree before this pass started, the
  "not yet an accepted value" language above describes an earlier snapshot
  that had already been overtaken.
- **`campaign_reconcile --selftest` is green, not the reported single
  stale failure.** The `id_column("heyreach")` assertion this file
  described as broken was already fixed by the time this pass started.
  What this pass actually did: `fixtures/wpl3-campaigns-tab-linkedin.csv`
  and `fixtures/wpl3-heyreach-workspace.json` were rebuilt from scratch to
  the exact 17-row scenario spec (one row per bucket: create, unchanged/
  full-pass, rename, adopt, `match:id_not_found`, `match:ambiguous_name`,
  `check:sequence_mismatch`, `check:not_configured`, a blank separator,
  `table:duplicate_name`, `table:bad_name`, `table:name_too_long`, two
  Email-channel rows proving the channel exclusion, `copy:no_section`,
  `copy:not_approved`) and `_wpl3_copy_doc_text()` (the selftest's own
  inline LinkedIn copy doc) grew the one extra section (and one
  deliberate omission) those last two rows need. The heyreach half of
  `--selftest` was rewritten around the new fixture — one dry `reconcile()`
  call now proves every one of those 17 rows lands in exactly the bucket
  the spec names, plus an apply/re-apply pass proving the 6 resolvable
  rows converge to a clean, idempotent state. Total: **347 checks, all
  green** (`python3 -m tools.ingest.campaign_reconcile --selftest`,
  re-run 2026-09-17). `fixtures/wpl3-linkedin-copy.md`/`-bad.md` (U1, read
  only by `test_copy_doc.py`, never by this CLI's selftest) were also
  rebuilt to the 8-section / 6-section shape their own spec names;
  `test_copy_doc.py` is green at **87** checks (net +3 over the 84 this
  file quotes above — three new assertions, nothing removed).
- **Live dry run, real workspace** (`set -a && . ./.env && set +a &&
  python3 -m tools.ingest.campaign_reconcile --provider heyreach --label
  wpl3-dry`, `tools/ingest/runs/2026-09-17-campaign-reconcile-wpl3-dry-2.json`):
  ledger balanced, exit 1 — all 8 real tab rows plan `create` and all 8
  stop `check:missing_id` (routing 0/8, configured 0/8), because the real
  HeyReach workspace holds none of the 8 campaigns yet. This is the
  correct, honest state of an unreconciled tab, not a test defect — no
  `--apply` was run (out of this pass's scope; the copy doc's `Approve:`
  lines are Luka's gate per the design above).

### 2026-09-17 (later same day) · Review fixes: 6 confirmed findings, all landed — 370 checks

`python3 -m tools.ingest.campaign_reconcile --selftest`: **370** checks, all
green (347 above + 23 new). `python3 -m tools.ingest.test_copy_doc`: **87**
checks, all green (one constant changed, no new assertions needed there).
Six confirmed findings from a review of this package, all fixed:

- **`create_campaign` was called without `account_ids` — every one of the
  8 creates would 400 live.** `build_heyreach_config` now takes an
  `account_ids` param and `apply_actions` passes it the exact `seats`
  tuple it already fetched (and already gates on being non-empty) before
  the create call — the fix really was one dict key, per the finding.
  `FakeHeyReach.create_campaign` now raises on a missing `account_ids`
  too, mirroring the live 400, so a regression here fails `--selftest`
  instead of shipping past it a second time.
- **The `--apply` approval gate could never be satisfied from the repo
  copy doc.** `context/strategy/linkedin-sequences-2026-09-16.md` says
  outright that its `Approve:` line lives in "the companion Google Doc",
  which this package has no integration to read — the gate was refusing
  forever, not gating anything. Split into two states
  (`linkedin_approval_gate`, now directly unit-tested): `approved is
  False` (or no section at all) always refuses, unconditionally; `approved
  is None` (no marker in THIS file — the expected, permanent state) is
  what the new `--confirm-copy-approved` flag lets an operator clear,
  after checking the real approval in the Google Doc. The flag has zero
  effect on an actual rejection — it only covers the state this repo
  structurally cannot have an opinion on.
- **The note/no-note split test was never validated.** Nothing compared a
  row's name (`li/.../note` vs `.../no-note`) to `spec.has_note` — a `/note`
  row with a blanked Request block passed clean and was flagged with a
  reason (`copy:no_note_request`) that named the WRONG arm. New stop
  `copy:note_arm_mismatch` in `linkedin_copy_stage`, checked against
  `row.parts.note` (falling back to a fresh `parse_name` for a direct/unit
  caller that skipped `table_stage`); covers both directions (a `/note`
  row with no note, and a `/no-note` row carrying one).
- **`LINKEDIN_NOTE_MAX` was 300; HeyReach's own cap is 280.** A 281-300
  char note used to clear `copy:note_too_long` clean and then die at apply
  time as `apply:api_error` instead — decisions.md 2026-09-16 18:16 says
  300, but `heyreach.py`'s `CONNECTION_NOTE_MAX` (enforced, never
  truncated) and `context/process/11-linkedin-heyreach.md` §2 both say
  280, and 280 is LinkedIn's real platform cap, so the provider that
  actually raises on this won the tie. All four real notes in the live
  doc are 123-148 chars, nowhere near either number, so nothing downstream
  changes behavior — this only closes the 20-character gap for future copy.
- **The only seat source (`li_account/GetAll`) returning 0 while a real
  seat exists left no way to reach `--apply`'s own go step.** `apply_actions`
  now accepts `heyreach_seat_ids`, sourced by `resolved_heyreach_seat_ids`
  from `--heyreach-seats` (falls back to `$HEYREACH_SEAT_IDS`) and used
  ONLY when the live fetch comes back empty. This module still picks no
  seat id of its own — WPL1's "default to a known seat?" question
  (`heyreach.py`'s docstring, this file's "Live finding" note above) stays
  exactly as open as it was; this is a config path for an operator who has
  confirmed the real connected seats in the HeyReach UI, not a guessed
  default.
- **The run report's `bad_rows` counted channel-excluded rows as bad.**
  `reconcile()`'s `run.rows` is every non-blank row BEFORE the channel
  filter; `bad_rows` was `len(run.rows) - len(run.actions)`, which folds
  the OTHER channel's healthy rows (a heyreach run's Email rows, or vice
  versa — already reported correctly in `extra["excluded_rows"]`) straight
  into "bad". On the live 35-row mixed tab a `--provider heyreach` run
  would have reported roughly 22 "bad" rows that were never bad at all.
  Now `len(run.rows) - len(run.excluded_rows) - len(run.actions)` — on the
  WPL3 17-row fixture this is the difference between the old formula's 5
  and the corrected 3 (the real table-stage failures only), both now
  pinned by `--selftest`.

### 2026-09-17 (later still) · Column N, the dedicated-seat rule — 397 checks

Decision (`context/process/decisions.md`, 2026-09-17 "Refinement"):
LinkedIn campaigns are dedicated to one seat each, not rotated across a
shared pool. The Campaigns tab gained column N, header `seat`, holding the
seat owner's first name (`Luka` or `Mahan`) for a LIVE row, blank for a row
not live yet — the real sheet already carries `Luka`/`Luka`/`Mahan` on the
three rows the "Refinement" decision names live
(`li/podcast/L4/Owner/no-note`, `li/mentorship/L4/Owner/no-note`,
`li/content/L2/Manager/no-note`), confirmed by a direct read while this
landed. `TAB_RANGE` widened to `A1:N200`; `TabRow.seat`/`COL_SEAT` (13) read
it; `tools/planner/sheet.py`'s own `CAMPAIGNS_RANGE` already covered N
(`'Campaigns!A1:N60'`) before this pass, so it needed no change — the
planner routes by name/lane, never by seat.

- **`resolve_seat_name(cell, accounts)`** (pure, new) is the one place a
  seat cell is turned into a connected-account key: exactly one connected
  seat's first name matches → that key; two seats share the first name and
  the cell is one word, or a two-word cell still doesn't pick one uniquely
  → `"ambiguous"`; nothing matches → `"missing"`. `_account_first_last`
  reads `raw['firstName']`/`raw['lastName']` (HeyReach's real
  `li_account/GetAll` shape) or falls back to splitting `Account.from_name`.
- **Four new closed reasons**, one per stage, none of them retrofitted onto
  an existing code: `table:seat_required` (a LIVE LinkedIn row's seat cell
  is blank — checked from the row alone, no network), `match:seat_ambiguous`
  (the seat cell is ambiguous among CURRENTLY connected seats — `plan()`
  takes an optional `heyreach_accounts` snapshot, fetched once in
  `reconcile()` before `plan()` runs, so this stays a pure function),
  `apply:seat_missing` (the named seat resolves to nobody connected right
  now — a readiness fact, not a data defect, checked per row inside
  `apply_actions` exactly where `apply:no_seats` already lived), and
  `check:seat_mismatch` (the live campaign's assigned accounts don't equal
  EXACTLY the one named seat — a ROUTING defect, never folded into
  `_CONFIG_ONLY_REASON`, so it fails both the routing and configured
  verdicts the way `check:name_mismatch`/`check:sequence_mismatch` already
  do). A row with NO named seat (every LinkedIn row before this column
  existed, or one genuinely not live yet) keeps the exact pre-existing
  `check:not_configured`/`no_seat_assigned` / blanket-seats-pool behaviour
  — this feature only tightens the rule where the tab actually names a
  seat, it does not retroactively demand one everywhere.
- **`apply_actions` assigns exactly one seat, per row, when the row names
  one.** The old blanket `seats` tuple (every connected account, handed to
  every create/rename/adopt/unchanged call) is now the FALLBACK for a
  blank-seat-cell row only; a named-seat row gets `account_ids = [row_seat_id]`
  everywhere the old code said `seats` — `create_campaign`, `set_sequence`'s
  sibling `assign_accounts` call, and the rename/adopt/unchanged branch's
  own `seats_needed` diff (`set(view.senders) != {row_seat_id}`, not merely
  "is it empty"). `_heyreach_problems` gained an `expected_seat` param for
  the same exact-match verification on the post-write read-back.
  `--heyreach-seats`/`HEYREACH_SEAT_IDS` (the raw-id override for `li_account/
  GetAll`'s own live 0-seat gap) carries no first-name data to resolve a
  cell against, so it deliberately disables per-row resolution and falls
  every row back to the blanket override list — unchanged behaviour for
  that path, proven by the pre-existing override selftest still passing.
- **`FakeHeyReach`'s two default seats now carry real `firstName`/
  `lastName`/`id`/`authIsValid`** (`_SEAT_DIRECTORY`: `luka@fake.li` →
  Luka Eric/1001, `mahan@fake.li` → Mahan Khan/1002; any other seat email a
  test passes gets a derived name off its local part) — the fake was
  keying `accounts()` by email alone before this, which cannot exercise a
  first-name resolution rule at all.
- **The WPL3 17-row fixture now carries three live rows.**
  `fixtures/wpl3-campaigns-tab-linkedin.csv` gained the `seat` column and
  flipped `live` to `TRUE` with `seat=Luka`/`Luka`/`Mahan` on exactly the
  three rows the real sheet already has live — two of the three (rows 4
  and 8, `hr-rename`/`hr-seq-drift`) already carried BOTH fake seats
  assigned in `wpl3-heyreach-workspace.json`, which is what turns the
  existing fixture into a live "check mismatch, apply reassigns to the one
  seat" case with zero new fixture data needed. `python3 -m
  tools.ingest.campaign_reconcile --selftest`: **397** checks, all green
  (370 above + 27 new: `resolve_seat_name` direct, `table_stage`/`plan()`
  direct, `judge_check` direct, the reworked `apply:no_seats`/
  `apply:seat_missing` split, a new "only one of two seats connected"
  scenario, and the three-live-rows single-seat-assignment proof against
  the existing pass-1/pass-2 apply run). `test_copy_doc`/`test_ledger`
  untouched, still green.
- **Live dry run** (`set -a && . ./.env && set +a && python3 -m
  tools.ingest.campaign_reconcile --provider heyreach --label
  wpl3-dry-seats`): all 8 real LinkedIn rows still plan `create` (HeyReach
  holds none of them yet) and stop `check:missing_id` — the seat rule
  never gets a chance to run against a campaign that doesn't exist, so
  this dry run looks identical to the 2026-09-17 "347 checks" entry
  above's live dry run. **Directly confirmed, read-only
  (`HeyReachProvider(...).accounts()`): 0 seats connected today**, same
  live gap this file has recorded since WPL1. An `--apply` run today (not
  run — out of this pass's scope) would create the 5 not-yet-live rows
  normally (blanket-pool fallback, unaffected) and stop each of the 3 live
  rows `apply:seat_missing` individually — "Luka"/"Mahan" name nobody
  `li_account/GetAll` currently returns — never the blanket `apply:no_seats`,
  since the pool has a real per-row name to fail against, not an empty
  pool.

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
  ingress), `provider` (select: `instantly`/`smartlead`/`heyreach`, dispatch)
  — copied verbatim from `10-smartlead-migration.md` §3.3. Same create-only
  law as every other field here; `instantly_campaign_id`/`instantly_lead_id`
  are pre-existing and were never added to DESIRED, so they stay untouched.
  Dry `apply`/`check` verified live 2026-09-15 (3 attributes + 3 options
  missing, nothing written); the real `apply --apply` is the orchestrator's
  call, after review.

## Webhooks, event ingress and the completion sweep (WP14)

**Ingress is the Vercel proxy, not the Lambda Function URL (decision
2026-09-16 00:23).** Every Smartlead delivery enters through
`POST https://gtm-ingest.vercel.app/api/webhook?source=smartlead&k=<WEBHOOK_SECRET>`
— exactly the same public entry point Instantly and HeyReach already use.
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
every column — HeyReach has no `SendingProvider` yet, so its column
honestly stops at `sweep:campaign_unknown` until one exists. Its reason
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
  instantly/heyreach behind a 200 that hides the loss).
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

## docs/

| File | What it is |
|---|---|
| `ingest-flow.md` | **Source of truth for the pipeline.** Six stations, every decision rule, field-conflict policy, suppression logic, open items, decisions log |
| `hive-dispatch-agent.md` | Living contract with the Hive dispatch agent: the two JSON contracts, safety rules, and the agent runbook (§5) |
| `hive-gtm-hub-spec.md` | Handoff spec for the hive repo — `gtm_hub` toolkit registry entries, decision record, acceptance criteria. Hive-side work is out of scope in gtm-hub sessions |
| `heyreach-notes.md` | Verified HeyReach ↔ Attio findings — webhook events, payload shape, API limits |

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
    literal `smartlead.py`/`heyreach.py` already send.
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
python3 -m tools.ingest.cutover --selftest          # fixtures only, no network
```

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

- **Routing (item 3) keys its ok/not-ok on ROUTING, not CONFIGURED** —
  `campaign_reconcile --routing-only`'s own distinction
  (`routing_verdict`'s docstring): a routing-correct, not-yet-sendable tab
  (every row failing only `check:not_configured`, i.e. no senders yet) is
  `cutover:blocked_jay`, not `cutover:failing` — that is WP12's documented,
  expected state while WP13's fleet is empty, and conflating it with a real
  routing defect (a bad name, a missing id, mismatched copy) would hide the
  actual bug class this item exists to catch.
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
  against fake check functions, never the ten real live checks.

## The HeyReach provider (WPL1)

`heyreach.py` is `HeyReachProvider`, the whole `SendingProvider` surface
against `https://api.heyreach.io/api/public` — LinkedIn, the second channel,
live 2026-09-16. Read `context/process/11-linkedin-heyreach.md` for the full
design and `context/research/heyreach-api-2026-09-16.md` for the API
research; the load-bearing facts for anyone editing this module:

- **Commands**: `python3 -m tools.ingest.test_heyreach` (fixtures only, no
  network) and `set -a && . ./.env && set +a && python3 -m
  tools.ingest.heyreach --smoke [--smoke-write]` (live). **This module has
  no `--apply` flag.** Its only write path is `--smoke-write`'s own
  `zz-smoke-<date>` DRAFT campaign, created and deleted inside one run — it
  never touches a real campaign, seat or lead.
- **The key is the HEADER `X-API-KEY`, never a query parameter.** But every
  webhook URL still goes through `redact()` before it is logged or put in a
  run report — HeyReach's 9 registered webhooks all carry `?k=<WEBHOOK_SECRET>`
  in the URL itself, so the URL is the secret here even though the API key
  isn't.
- **The identity key is `profileUrl`, never email, and it is NEVER
  canonicalised.** Attio's `linkedin` field keeps `www.`; this module does
  not strip it, lowercase it, or otherwise normalise it before comparing or
  sending it. `campaigns_holding` therefore takes profile URLs despite the
  Protocol's parameter being named `emails` — the Protocol's naming is
  Instantly/Smartlead's inheritance, not a HeyReach fit, and this module
  does not fight it by renaming the signature.
- **The delay inversion lives only in this module.** HeyReach's
  `actionDelay` on a node is the wait BEFORE that node runs; ours
  (`Step.delay_after_days`) is the wait AFTER the previous step. Converting
  between them, both directions, happens exactly here — `preflight.delays_ok`
  is never edited and never learns HeyReach's semantics, the same posture
  `smartlead.py`'s delay inversion holds.
- **The sequence is a branching TREE, not a flat list.** Read: `CHECK_IS_CONNECTION`
  → `conditionalNode` (already connected) leads straight into the MESSAGE
  chain; `unconditionalNode` (not yet connected) leads to `CONNECTION_REQUEST`,
  whose own `conditionalNode` (accepted) is where that same MESSAGE chain
  actually starts, so the shape this module builds and reads is
  CONNECTION_REQUEST → `conditionalNode` on accept → MESSAGE chain on
  `unconditionalNode` → END. A `conditionalNode` hanging off a MESSAGE node
  means "the lead replied, stop" — the branch is a reply-detector, not a
  second content path. **This reading is a documented design decision, not
  a fact HeyReach states anywhere** — it is exactly what the smoke's
  sequence round trip exists to refute or confirm. A sub-day HOUR delay
  already sitting in an existing HeyReach tree flattens to 0 days on read
  and does not round-trip; that loss is accepted, not hidden.
- **`set_sequence` always reads back what it wrote and raises
  `HeyReachSequenceMismatch` on any disagreement.** This is design risk #1
  for this package — a tree write that silently didn't take is the exact
  bug class (a step edit that never actually landed) that double-sent two
  campaigns in September. There is no "trust the 2xx" path anywhere in this
  module.
- **Only DRAFT/SCHEDULED/PAUSED campaigns accept edits**, and an edit on a
  SCHEDULED campaign reverts it to DRAFT as a side effect. `_edit_and_recover`
  pauses, edits, then resumes — exactly the shape `SmartleadProvider.activate`
  already uses for its own pause-edit-start recovery — and counts every
  resume in `self.reactivations`, the same counter every provider shares.
- **`li_account/GetAll` returns 0 seats today** while seat `210622` is
  demonstrably still attributed as the sender on the live campaign and in
  the inbox. `accounts()` returns `{}` honestly rather than synthesising a
  seat the list endpoint refuses to show — this module never invents data
  to paper over a vendor gap. Because of that gap, `assign_accounts` accepts
  raw numeric seat ids as well as emails, since an id-only seat (known from
  the campaign or the inbox, absent from `GetAll`) still has to be
  assignable.
- **`Account.daily_limit` is always 0.** HeyReach exposes no per-seat limit
  field anywhere in the API. The 40-requests-per-seat-per-day rate (Luka,
  2026-09-16 — against HeyReach's own 200-per-seat-per-week hard cap and its
  25-per-day warm recommendation) is the planner's business to enforce, not
  this module's; this module has nothing to read the limit off of even if it
  wanted to.
- **`Campaign.bcc` is always `()` and `unsubscribe_header` is always
  `False`** — neither concept exists on LinkedIn. WPL2's pre-flight must not
  apply the email BCC gate to a LinkedIn row; a HeyReach campaign failing
  that gate would be failing a check that was never meant for it.
- **`unsubscribe_lead` always returns `False` and never calls the network.**
  HeyReach has no workspace-wide suppression endpoint — only per-campaign
  `StopLeadInCampaign`. Attio's `do_not_contact` is the real mechanism for
  "never contact this person again" on LinkedIn; nothing in this module
  pretends otherwise.
- **`lead_cap` is always `None`.** HeyReach documents no workspace-wide lead
  ceiling anywhere, and `preflight.fetch_lead_cap` already reads `None` as
  "no ceiling on this plan" for exactly this reason — no special-casing
  needed on the preflight side.
- **`verify_webhook` is always `True`.** HeyReach signs nothing, ever — no
  HMAC, no signature header, on any delivery. The `?k=<WEBHOOK_SECRET>`
  token on the URL at the Vercel proxy is the only real gate; this method
  exists to satisfy the Protocol, not to check anything.
- **`normalise_event` is NOT the live ingress path.** The Lambda routes
  `source=heyreach` straight to `events.handle_heyreach`, which already
  handles all ten LinkedIn events end to end. This method only maps the
  four of those ten that have a `SEND_EVENTS` equivalent — it exists for
  Protocol conformance and for any caller that wants our vocabulary, not as
  something the webhook route actually calls.
- **A lead carrying `sender_first_name` without `sender_id` is REFUSED.**
  Signing a message as a name with no seat behind it risks a message going
  out signed by the wrong seat — this module would rather drop the lead than
  guess which seat "Luka" or "Mahan" means.
- **The rate limit is genuinely unresolved.** HeyReach's own Postman
  collection says 60 req/min; HeyReach's own blog and third-party docs say
  300 req/min, org-wide. Nothing live has settled it either way. The client
  paces at the conservative 60/min, with an env override for whenever it
  gets resolved for real.
- **Three shapes are UNVERIFIED, and the smoke exists to settle them**: the
  `UpdateSequence` body shape (this module's own reading is a 3-rung ladder
  — connection request, on-accept branch, message chain — proven or
  disproven by the round trip); the exact `StartCampaign` path; and the fact
  that HeyReach publishes NO documented campaign-delete endpoint anywhere
  checked, so a failed smoke delete leaves `zz-smoke-<date>` behind for
  MANUAL CLEANUP in the HeyReach UI rather than retrying blind against an
  endpoint that may not exist.

### 2026-09-17 · Tests green (43), one live-smoke finding open for Luka

- **`python3 -m tools.ingest.test_heyreach` is green: 43 checks, no network.**
  Three bugs fixed in `heyreach.py`, none of them a loosened test: (1)
  `read_sequence_tree` never propagated `view_profile_on_no_accept` into the
  `LinkedInSequence` it returned (always `False` on read, even when the
  tree's not-accepted branch really was `VIEW_PROFILE → END`) — fixed by
  checking the root's `unconditionalNode` type. (2) `assign_accounts` called
  `self.accounts()` (a real `POST /li_account/GetAll`) before its own
  dry-run/no-key guard, so a caller passing pure numeric seat ids made a
  network call even in dry run — fixed to skip the fleet fetch entirely
  when nothing in `emails` needs resolving. (3) the golden fixture
  `sequence_built_4step.json` was stale: missing `conditionalNode: END` on
  every MESSAGE node, contradicting both `build_sequence_tree`'s own
  docstring and this section's design bullets above — the fixture was
  brought in line with the documented design, not the other way round. Six
  more fixtures named in the WPL1 spec but missing from disk were added
  with covering tests: `campaign_get_all.json`, `sequence_built_4step_
  note.json`, `add_leads_request_expected.json`, `add_leads_response.json`,
  `campaign_leads_502268.json`, `stats_overall_502268.json`.
- **Live finding (`--smoke --smoke-write`, reproduced twice,
  `tools/ingest/runs/2026-09-17-wpl1-smoke-write.json`): `POST
  /campaign/Create` 400s `{"LinkedInAccountIds": ["The LinkedInAccountIds
  field is required."]}` on an empty `config`.** This module's own
  docstring says `accountIds` is optional, sent only when
  `config["account_ids"]` is present — that is no longer true live. No
  campaign is ever created on the 400 (no id comes back), so there is
  nothing left over to clean up in the HeyReach UI, and the ledger
  correctly stops the whole write phase `heyreach:create_failed`, blocking
  q4–q7 `heyreach:not_attempted` exactly as designed. **Open issue for
  Luka (not guessed at here):** should `create_campaign` default to
  sending a known seat (e.g. 210622, the one campaign 502268 already
  names) when `config` carries no `account_ids`, or should every caller
  now be required to supply one explicitly? Silently picking a seat risks
  assigning the wrong one to a real campaign, so this pass left the
  question open rather than guess. `--smoke` (read-only, no
  `--smoke-write`) still runs clean and balanced —
  `tools/ingest/runs/2026-09-17-wpl1-smoke.json`.

### 2026-09-17 (later same day) · Review fixes: 5 confirmed findings, all landed — 49 checks

`python3 -m tools.ingest.test_heyreach` is green: **49** checks (43 above +
6 new), no network. Five confirmed high-severity findings from a review of
this package, all fixed inside `heyreach.py` alone:

- **No `{{token}}` → `{token}` rewrite — every LinkedIn message shipped
  literal double braces.** The WPL3 contract (this file, "the WPL1
  contract" bullet a few sections up) always said the rewrite lives inside
  `heyreach.py` on both write and read; nothing implemented it.
  `to_heyreach_tokens`/`from_heyreach_tokens` (pure, each other's exact
  inverse) are now called at the one write site
  (`build_sequence_tree`, note and every message body) and the one read
  site (`read_sequence_tree`, same). `CANONICAL_MESSAGES` in
  `test_heyreach.py` moved from single-brace to our own `{{first_name}}`
  spelling — it had been testing the tree-building mechanics with input
  already in HeyReach's OWN syntax, which is exactly how the missing
  rewrite went unnoticed; the golden fixtures (`sequence_built_4step*.json`)
  needed no change since they were already the correct WIRE shape.
  `test_read_sequence_tree_on_live_branching_tree`'s expected text is now
  double-braced too, since a real read now performs the inverse rewrite.
  New: `test_token_rewrite_double_to_single_and_back`.
- **`create_campaign` sent `accountIds`; the live API's own field is
  `LinkedInAccountIds`.** Fixed the spelling. Whether the method should
  default to a known seat when `config` carries none, versus requiring
  every caller to supply one, stays the OPEN ISSUE recorded in the section
  above — not resolved by this fix, since guessing a default seat risks
  assigning the wrong one to a real campaign. New:
  `test_create_campaign_sends_linkedin_account_ids_under_the_apis_own_spelling`.
- **`sender_first_name` was never filled from the paired seat — every
  LinkedIn sign-off rendered empty.** `dispatch.py` (WPL2, this file's own
  section above) deliberately never sends it; the contract puts the fill
  here, at push time, from the seat actually paired with each lead. New
  `_fill_sender_first_name` (pure) runs once per lead inside `add_leads`,
  right after that lead's seat is chosen (round robin or explicit
  `sender_id`), inserting the seat's own first name into
  `customUserFields` at the position `lead_payload`'s own deterministic
  ordering would use — never overwriting a lead that already carries its
  own value (only possible together with an explicit `sender_id`, per the
  existing HARD INVARIANT). `accounts()` (one live `li_account/GetAll`
  call) is reached only when at least one lead in the batch actually needs
  a name resolved. `test_add_leads_batches_100_and_round_robins_seats` and
  `test_add_leads_summarizes_the_documented_response_shape` now seed
  `_accounts_cache` directly (no network) and the former asserts
  `sender_first_name` alternates with the round robin.
- **`update_campaign`'s read-back compared WRITE field names against the
  raw `GetById` body — the exact bug class `smartlead.py` spent three WP12
  review passes on, reintroduced here.** `raw` never carries `listId`
  (only `linkedInUserListId`) or a flat `timezone`/`days`/`start`/`end`
  (only nested under `campaignSchedule`, with HeyReach's own alternate
  spellings), so every routable field but `name` failed unconditionally.
  New `_read_back_value` (pure) translates a write-side field name into
  where its value actually lives on the raw body, mirroring
  `assemble_campaign`'s own read of the identical nested shape;
  `update_campaign` now compares through it. New:
  `test_read_back_value_translates_the_nested_raw_shape`,
  `test_update_campaign_verifies_against_the_nested_raw_read_shape`.
- **`_edit_and_recover` only guarded the NORMALISED `active` status, so an
  edit silently un-scheduled a SCHEDULED campaign.** `HEYREACH_STATUS`
  maps `SCHEDULED` to our own `draft` word, so the pause/resume guard —
  keyed on `campaign.status == "active"` — never fired for a SCHEDULED
  campaign at all, even though this method's own docstring already said
  "an edit on a SCHEDULED campaign reverts it to DRAFT" as a side effect
  needing recovery. Fixed: the method now also checks the RAW status for
  `SCHEDULED` and, on that branch, recovers with `StartCampaign` (the same
  call `activate()` uses, and whose own docstring notes a start outside
  the sending window legitimately reads back SCHEDULED) instead of
  Pause/Resume — no pause is needed first, since SCHEDULED already accepts
  the edit directly. Both branches still recover unconditionally in a
  `finally` and re-raise the edit's own exception afterward. New:
  `test_edit_and_recover_active_pauses_and_resumes` (regression lock for
  the pre-existing active-campaign path, which had no direct test before
  this pass), `test_edit_and_recover_scheduled_restarts_instead_of_pausing`
  (including the edit-raises case).

No test was loosened to land any of the five; `test_provider.py` (61
checks, unrelated to this pass) was re-run and stays green.

### 2026-09-17 (yet later) · Count correction (49 → 56), and why a live `--smoke-write` exit 1 is not a gate bug

`python3 -m tools.ingest.test_heyreach` is green: **56** checks (49 above +
7 more landed after that entry was written and never reflected here — a
reminder that any count in this file is a snapshot the moment it's typed,
not a promise; re-run before trusting one).

Also for the record, because a live `--smoke-write` exit 1 was read as a
regression against this file: **a non-zero exit on `--smoke-write` when a
live write fails is the correct behaviour, not a defect in the harness or
in this module.** This module's own docstring already says the
sequence-tree reading is unverified against a live write and that a
mismatch on q4/q5 is a hard smoke failure, never a soft one — the same is
true of q4–q7 landing `heyreach:not_attempted` when the write stage that
would answer them never ran at all. The ledger law (`tools/CLAUDE.md`:
`arrived = passed + stopped`) means the smoke's exit code is the honest
signal that the write path has never once succeeded live; printing green
anyway would be the actual bug. Two independent, still-open causes were
live on 2026-09-17, and fixing one is not enough on its own: (a) the
HeyReach workspace subscription itself went inactive between the 08:01 and
08:08 runs that day — `POST /campaign/Create` started 403ing "no active
subscription" on a key that had authenticated fine minutes earlier, and
read endpoints (`campaign/GetAll`, `webhook/GetAll`) still work today, so
this is a plan-level block, not a bad key, and only Luka/billing can clear
it; (b) independently of (a), `li_account/GetAll` still returns 0 seats, so
`--smoke-write` has no seat id to hand `create_campaign` until the OPEN
ISSUE recorded above (default to a known seat, e.g. 210622, or require
every caller to supply one?) gets an answer — restoring the subscription
alone would still 400 on that gap. Neither cause needed or received a
change in `provider.py`, `test_provider.py`, or `reasons.py` (this unit's
own three code files): both live entirely inside `heyreach.py`, outside
this unit's file list, and are recorded here only because the doc drift
and the exit-code question were the two parts of the previous gate failure
this unit could actually act on.

**Fixed 2026-09-17 — the accept-check delay bug (HeyReach's help centre, `context/research/linkedin-outreach-alternatives-2026-09-17.md`): the root CONNECTION_REQUEST node's own `actionDelay` always wrote `0`, so HeyReach checked "accepted?" immediately and ended the sequence for anyone who accepted even a moment later; `ACCEPT_CHECK_DAYS = 7` is now the default (HeyReach advises 7-12 days), with `LinkedInSequence.accept_wait_days` a per-spec override bounded 1..30, reported as its own element in `_flatten_for_compare` — never conflated with `request_delay_after_days` or a message delay.**
`python3 -m tools.ingest.test_heyreach` is green: 68 checks (62 + 6 new, fixtures `sequence_built_4step*.json` updated to the new default); `campaign_reconcile --selftest`'s check-stage compare (`_sequence_mismatch`, which only ever inspects `Step`-tuple delays, never the root node's own wire `actionDelay`) is untouched by this fix and stays green at 370.

## LinkedIn through HeyReach (WPL4)

Unit D's own section — the pieces units A/B/C built in this same wave
(`events.py`, `fleet.py`, `cutover.py`) plus this unit's own
`sweep_completed.py` horizon, documented together because they are one
story: how a LinkedIn enrollment is born, closed, checked and pre-flighted.
Read `context/process/11-linkedin-heyreach.md` for the design and
`context/process/decisions.md`'s 2026-09-16 18:16 entry (plus its 18:18
amendment) for Luka's grill answers; `context/research/heyreach-api-2026-09-16.md`
for the API research this all cites. Re-verify every command below before
trusting a count from it — this whole package landed with real uncommitted
work in the tree as of 2026-09-17 (the state block at the top of this file).

### (a) The event lifecycle map — `events.handle_heyreach`

One webhook route, ten LinkedIn event types (`events.HEYREACH_EVENTS`), one
ignored duplicate (`events.HEYREACH_IGNORED = ("message_reply_received",)`
— HeyReach's first-reply-only variant of the same fact
`every_message_reply_received` already reports; running both would double
every reply). In the order a lead actually moves through them:

- **`connection_request_sent` / `message_sent` / `inmail_sent` open the
  lifecycle.** Whichever outbound touch fires FIRST (a lead who is already
  a 1st-degree connection never gets a `connection_request_sent` at all)
  writes `person.last_contacted = today`, `person.contact_status = In
  sequence` (only when it was blank/`Not contacted` — never downgrades a
  further-along status), and on the enrollment: `last_contacted = today`,
  `first_sent = today` if it was still blank. **No company write happens
  here, on purpose.** `account_state.account_view()` derives `In sequence`
  from enrollment recency (`_activity` reads `last_contacted`/`first_sent`/
  `replied_date`/`enrolled_date`) — writing `first_sent` on the enrollment
  IS how the company reads `In sequence`; a `sweep_state` write in this
  branch would fight that computed state and could stomp a human's
  `Blocked` marker. This mirrors `apply_event`'s own `email_sent` branch
  exactly — the two channels open a lifecycle the identical way.
- **`connection_request_accepted` is a touch, NOT a reply.** Only
  `enrollment.last_contacted` moves. No `last_replied`, no `replied_date`,
  no `replies` bump, no `contact_status` change — accepting a request is
  not the lead saying anything back.
- **`every_message_reply_received` is the only reply event.**
  `message_reply_received` stays in `HEYREACH_IGNORED` (research §5a — the
  two events double-count the same first reply if both are subscribed).
  On a real reply: `person.last_replied = today`,
  `enrollment.replied_date = today`, `enrollment.replies` bumped. A
  `linkedin_activities` row is created for every `_OUTBOUND`/`_INBOUND`/
  `_ACCEPTED` touch (Attio has no write API for its native activity
  timeline — `tools/ingest/docs/heyreach-notes.md` — so this custom object
  is the only place a LinkedIn message/request lives). Deduped on message
  `content` when there is one; the four no-note events (no-note
  `connection_request_sent`, and `connection_request_accepted` on every
  variant — neither ever carries a message) fall back to `event_type` +
  `occurred_at` instead (`_activity_exists`) — real HeyReach deliveries
  carry no `correlation_id`/id field at all (heyreach-notes.md), and the
  fixed schema above has nowhere to persist one even when a fixture
  supplies it, so `correlation_id` was never a usable dedupe key here.
- **Both auto-tag events accept two spellings.** HeyReach's real registered
  webhooks (ids 79925/79923) fire `LEAD_AUTO_TAGGED_INTERESTED`/`_NOT_
  INTERESTED` — the August research doc's guessed
  `LEAD_AUTO_TAGGED_POSITIVE`/`_NEGATIVE` is rejected by the live API
  (400, enum-conversion error) and was never actually registered
  (2026-09-16 18:26(b)/(d)). `events.HEYREACH_EVENT_ALIASES` normalizes
  the real enum spelling onto the August one at the door, so both work and
  every branch below only ever sees one name.
- **`lead_auto_tagged_positive` -> Interested + Attio task + Slack DM.**
  HeyReach classifies reply sentiment itself — no model layer on our side.
  Sets `person.contact_status = Replied - positive`,
  `enrollment.interest_status = Interested`,
  `enrollment.outcome = Replied - positive`, then runs the same `_engage`
  tail Instantly's positive-reply path uses (Attio task on the person, a
  Slack DM via `events.notify_slack`) — one shared function, both
  providers, so the two channels cannot drift on what "positive" does.
  `lead_tag_updated` with a positive-reading tag text triggers the same
  tail as a softer, older signal.
- **`lead_auto_tagged_negative` -> Not interested, company untouched.**
  Marks the person/enrollment only (`contact_status = Replied - negative`,
  `interest_status = Not interested`, `outcome = Replied - negative`) — the
  same posture as Instantly's `lead_not_interested`: the account keeps
  running, only this person is marked.
- **`campaign_completed` -> close + 14-day cooldown.** Routed through the
  SAME shared `apply_event`/`_campaign_completed` helper the Instantly path
  uses (`handle_heyreach`'s early return for this one event, resolving its
  own enrollment/company off the person found by LinkedIn profile or
  email) — HeyReach and Smartlead/Instantly can never drift on what
  "closed" means. This is the NORMAL close for a LinkedIn row; `sweep_
  completed.py` (part (d), below) is the straggler net for the two cases
  this event never fires for.
- **`source=heyreach` is token-only forever — HeyReach signs nothing.**
  Confirmed against HeyReach's own Help Center and three independent
  receiver integrations (research §5d): no signing header, no HMAC, on any
  delivery, ever. The `?k=<WEBHOOK_SECRET>` URL token at the Vercel proxy
  (`tools/web-uploader/api/webhook.ts`) is the only real gate, permanently
  — not a stopgap waiting for HeyReach to add signing, the way Smartlead's
  unsigned window is. `HeyReachProvider.verify_webhook` always returns
  `True` to reflect exactly this: there is nothing for it to check.

### (b) `fleet seats` — the LinkedIn seat report

`python3 -m tools.ingest.fleet seats [--label NAME]` (read-only, no
`--apply` anywhere on this subcommand). One synthetic ledger row
(`seat_quorum`) carrying the overall go/no-go fact, then one row per seat
the vendor returned.

- **`MIN_LINKEDIN_SEATS = 2`** — Luka and Mahan, both connected, per
  decisions.md 2026-09-16 18:16. **`LINKEDIN_DAILY_LIMIT_PER_SEAT = 40`** —
  Luka's accepted rate against HeyReach's own 200-per-seat-per-week hard
  cap and its 25-per-day warm recommendation (both seats are cold; the risk
  is recorded and accepted, not re-litigated by this code). Used only when
  HeyReach itself exposes no per-seat numeric limit on the account object
  (the normal case today, research §2b) — a real vendor limit, when one
  exists, always wins (`row["limit_source"] == "vendor"` vs `"ours"`).
- **Three closed stop codes** (`reasons.FLEET_REASONS['seats']`), kept
  deliberately apart:
  - `prep:seat_missing` — the seat list WAS read, but fewer than
    `MIN_LINKEDIN_SEATS` usable (connected) seats came back. The quorum
    stop: "we counted, and it isn't enough."
  - `prep:seat_disconnected` — this one seat's own auth reads unhealthy.
  - `prep:seat_unreadable` — the seat list itself could not be read at all
    (the vendor call raised). Says nothing about how many seats exist —
    it says the question couldn't even be asked. Collapsing this into
    `prep:seat_missing` would hide exactly the 2026-09-16 contradiction
    below.
- **Three informational flags** (`reasons.FLEET_FLAGS['seats']`), never
  change a row's fate: `prep:seat_over_limit` (today's sends already hit
  the seat's daily limit), `prep:seat_limit_assumed` (no vendor limit
  exposed, `LINKEDIN_DAILY_LIMIT_PER_SEAT` used instead), `prep:seat_stats_unavailable`
  (today's sends could not be read — `/stats/GetOverallStats` needs
  `campaignIds`, so a workspace with zero HeyReach campaigns yet reports
  this on every seat, expected before WPL3's `--apply` runs).
- **The live 2026-09-16 gotcha, baked into `prep:seat_missing`'s own detail
  text so it survives independent of this file:** `li_account/GetAll`
  returned **0** seats while seat `210622` (Luka's) was demonstrably still
  attributed as the sender on the live campaign and visible in the inbox,
  `authIsValid: true` (research §3/§8). **Cross-check the HeyReach UI's
  LinkedIn Accounts panel by hand before concluding the seats are actually
  gone** — a zero count from this command may be the same API read gap,
  not a real zero. `seat_rows`/`cmd_seats` never invent a seat to paper
  over this; a real zero and an unreadable zero both surface honestly,
  which is exactly why the two stop codes above stay separate.

### (c) The cutover checklist's channel split

`tools/ingest/cutover.py`'s `CHECKS` tuple is now channel-tagged —
`('email', ...)`, `('linkedin', ...)`, or `('both', ...)` per row — ten
original email/both items (`context/process/decisions.md` 2026-09-15/16)
plus **five** LinkedIn items from `11-linkedin-heyreach.md` §4:

1. LinkedIn seats connected (>= 2) — reads `fleet.cmd_seats`'s own summary.
2. LinkedIn routing: 8/8 tab rows are one HeyReach campaign with an id in
   column M — `campaign_reconcile --provider heyreach --routing-only`.
3. HeyReach webhooks registered, including both auto-tag events, scoped to
   every LinkedIn campaign id (not just the old Solar campaign 502268).
4. Planner LinkedIn block present with today's P (the four ` LinkedIn`-
   suffixed rows in the Outreach Planner sheet).
5. LinkedIn go recorded in `loop-ledger.md` — a dated line containing
   "linkedin go" and "recorded"; both the pilot row and the day's-quota row
   match, so a single check reports every matching line, not just the
   first.

`python3 -m tools.ingest.cutover --channel linkedin` runs only the
`linkedin`/`both` rows; `--channel email` the mirror; the default `all`
runs every row. `report['go_by_channel']` breaks the single `go` boolean
down to `{'email': ..., 'linkedin': ...}`, each computed only over the
rows tagged that channel or `'both'` that actually ran this pass — a
channel with no rows in the run reports `None`, never a false `True`. This
is what lets the LinkedIn cutover read green while the email cutover stays
blocked on Jay's mailboxes, and the reverse. `--selftest` (40 checks,
re-run 2026-09-17, all passing) exercises the ledger/flag/`go_by_channel`
plumbing against fake check functions, never the fifteen real live checks.
Item 3's webhook-scope fixtures are now built directly off the real
2026-09-16 post-prep webhook snapshot (`tools/ingest/runs/2026-09-16-
heyreach-prep.json`) rather than derived from `REQUIRED_HEYREACH_WEBHOOK_
EVENTS` itself — the old circular fixture agreed with the constant by
construction and could never have caught either bug below.

### (d) The 21-day LinkedIn sweep horizon

`sweep_completed.py`'s straggler net for LinkedIn, covering only what
`campaign_completed` (part (a), above) never fires for: a connection
request nobody ever accepted (no acceptance, no messages, no completion —
the lead just goes quiet) and a campaign that finishes without ever
POSTing the event. Every OTHER LinkedIn row closes on the webhook, not
this sweep.

**Why a per-campaign duration is impossible for this channel, not just
unbuilt.** Every email row's close depends on `sequence_duration_days`
summing that campaign's own `Step.delay_after_days` — a 3-step podcast
campaign is 8 days, a 1-step sales campaign is 0. HeyReach's sequence is a
**branching tree** (`conditionalNode`/`unconditionalNode`,
`context/research/heyreach-api-2026-09-16.md` §6: `CHECK_IS_CONNECTION` ->
`CONNECTION_REQUEST` -> a `conditionalNode` on acceptance -> the MESSAGE
chain), not this module's flat `Step` tuple, and a lead who never accepts
the connection request never reaches messages 1–3 at all. There is no
single "this campaign takes N days" number to read for a row that may
never even enter the message chain — reading a HeyReach campaign's steps
the way an email campaign's steps are read would answer a question that
has no single answer for every lead.

So `is_linkedin(enrollment)` (the `channel` select first, `heyreach_campaign_id`
second — either alone is enough, so a legacy row written before the
channel field existed is still judged as LinkedIn) branches `judge_enrollment`
right after the `first_sent` check, BEFORE the `campaign_id`/`campaigns.get(...)`
lookups: a LinkedIn row with no campaign id on any column still stops
`sweep:no_campaign` (the same missing-fact reason an email row gets); a
LinkedIn row with an id gets `duration_days = LINKEDIN_SEQUENCE_DAYS` (14)
and `due = first_sent + LINKEDIN_HORIZON_DAYS` (21), judged against the
same `due >= today` test every row uses. **`LINKEDIN_HORIZON_DAYS = 21`**
is request + 3 + 7 + the 7-day reply window (`decisions.md` /
`11-linkedin-heyreach.md` §1) — and, not by coincidence, HeyReach's own
connection-request withdrawal window (`toBeWithdrawnAfterDays: 21`,
research §6), so a still-pending request is never closed by this sweep
before HeyReach itself gives up on it. A LinkedIn row can therefore never
stop `sweep:campaign_unknown` — there is no campaign lookup on this path
to fail.

`_resolve_campaigns` skips the `heyreach_campaign_id` slug entirely (never
added to `candidates`, so never a call, never even a dict key) — LinkedIn
never needs a campaign read, so this sweep gains no dependency on
`heyreach.py`'s own readiness (its test suite is not green as of
2026-09-17) and spends zero calls resolving an id whose answer `judge_
enrollment` would throw away regardless. `_SLUG_PROVIDER_NAME` still names
`"heyreach"` for that slug (kept for shape — every slug this module knows
about names a provider) and `_build_slug_providers` still tries to build
one (successfully, now that `heyreach.py` exists and is registered in
`provider._REGISTRY`) — but what it builds is never consulted, on purpose.
No new reason codes: the sweep reuses the existing `sweep:*` vocabulary
(`no_campaign`, `window_open`, `not_active`, `replied`, `not_sent`)
unchanged — `reasons.py` is unit B's file and untouched here.
