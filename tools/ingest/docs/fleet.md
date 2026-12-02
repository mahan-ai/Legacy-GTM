# The mailbox fleet: Smartlead pool, InboxKit export, fleet order, cutover, deliverability

What it covers: `fleet.py` (WP13), `inboxkit_export.py`, `fleet_order.py`, `cutover.py` (WP15) and the weekly `deliverability.py` collector.
Moved verbatim from `tools/ingest/CLAUDE.md` on 2026-10-10; the rules an agent needs every turn stay in that file.
"Above" and "below" in the moved text refer to sections of the old single file; the `## Docs` table at the end of `tools/ingest/CLAUDE.md` says where each one lives now.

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
  `luka+crm@riverwelldata.com` (`REQUIRED_BCC`; `crm@naironai.com` until 2026-12-02) forever unless something else backfills it — that's
  `fleet bcc`: it walks every mailbox `provider.accounts()` already knows
  about and writes the BCC onto whichever ones don't have it yet
  (`fleet:bcc_already_set` flags the ones that already do). Run it after any
  batch of OAuth mailboxes gets clicked through in the UI.
- **The pool readiness rule lives in exactly one function**,
  `fleet.smartlead_pool()`; `instantly_setup.active_pool()` delegates to it
  on the Smartlead path. Admission needs `days_in_warmup >= 14` AND a good
  reputation AND a sender name AND `REQUIRED_BCC` on the mailbox — BCC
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
