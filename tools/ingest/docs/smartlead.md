# Smartlead: the Campaigns tab, the sending provider and the 35 campaigns

What it covers: the Campaigns tab's Status and header-resolved columns, the `SendingProvider` interface, THE FLIP (WP15), the enrollment fields, `SmartleadProvider` (WP11), and WP12 (`campaign_reconcile.py --provider smartlead` + `copy_doc.py`).
Moved verbatim from `tools/ingest/CLAUDE.md` on 2026-10-10; the rules an agent needs every turn stay in that file.
"Above" and "below" in the moved text refer to sections of the old single file; the `## Docs` table at the end of `tools/ingest/CLAUDE.md` says where each one lives now.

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
  fields, not the union.** Smartlead has no per-campaign BCC; `REQUIRED_BCC` (`luka+crm@riverwelldata.com` since 2026-12-02)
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
  2026-10-21 (Luka: "lets remove the if its not a fit line"): the line is off
  every email again, copy doc and referral fields (`referrals.without_opt_out`).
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
- **One analytics scan per dispatch run (2026-10-16).** `analytics()` is
  1 + one GET per campaign (59 campaigns on 2026-10-12). Dispatch reads it
  once, for the lead cap. `reports_invitations = False` tells dispatch's
  end-of-run invitations count to skip this provider (an email provider
  sends no invitations, and `analytics_row` carries no such field); True
  restores the second scan.
- **Run-report facts (2026-10-16, contract C2).** `throttled` counts the
  429s `_request` retried and then got through (a call that still failed
  raised and is not counted). `ratelimit_min_remaining` is the lowest
  `x-ratelimit-remaining` any response carried (our key's header says 200
  a minute), None until one did. Dispatch copies both into its report per
  provider name (`docs/dispatch.md`, "Fewer calls per batch").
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

## Attio schema for enrollments (WP11)

Moved verbatim from the general gotchas list at the end of "Things that will bite you again" in `tools/ingest/CLAUDE.md`.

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
