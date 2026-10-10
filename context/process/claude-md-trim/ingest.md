# tools/ingest/CLAUDE.md trim proposal

**Current:** 4,414 lines / ~313,000 chars / ~78,000 tokens.
**Proposed:** ~245 lines / ~21,000 chars / ~5,300 tokens (~93% token cut).

This is a READ-ONLY proposal. No files were edited.

## Section table

| Section (heading, lines) | Lines | Category | Reason |
|---|---|---|---|
| Title + state block (1–105, excl. module table) | ~95 | CONDENSE → 15 | Mostly a dated status narrative ("corrected 2026-09-16...", "blocked on people not code"). Keep only: sending provider = Smartlead, LinkedIn = Unipile engine, where blockers are tracked. Commands blocks (63–104) KEEP, trimmed. |
| Module table (106–157) | 52 | KEEP | Exactly the "module map, one line per module" the task asks to preserve. Already tight. |
| Test modules list (159–178) | 20 | CONDENSE → 3 | "No counts here on purpose" is the only durable rule; the rest is a point-in-time red-test note. Keep the rule, drop the enumeration (code dir is one `ls test_*.py` away) and the stale red-test callout. |
| Dry-run-by-default note (179–180) | 2 | KEEP | Hard invariant, already 1 line. |
| Campaigns tab: Status/header-resolved cols (182–223) | 42 | CONDENSE → 6 | Real invariants (columns by header text, Status enum, Archived never written) buried in migration narrative ("Luka replaced TRUE/FALSE on 2026-09-30..."). Keep the rule, cut the history. |
| The sending provider (224–264) | 41 | CONDENSE → 8 | `Campaign.status` vocabulary + `delay_after_days` convention are load-bearing (caused a real double-send bug twice). The rest is which-file-does-what detail already in the module table. |
| THE FLIP (WP15) (265–320) | 56 | DELETE | Fully resolved, one-time operator action, already done. The only live fact ("`.env` sets `SENDING_PROVIDER`, never commit it") is one line, folded into "sending provider" above. |
| New enrollment fields (321–339) | 19 | CONDENSE → 3 | Current schema fact (provider + id-slug per enrollment) worth 2 lines; the "why it's not a gap" justification is narrative. |
| The Smartlead provider / WP11 (340–488) | 149 | CONDENSE → 26 | Genuine vendor-API gotchas not derivable from reading code casually (query-param auth, delay inversion, BCC = intersection, schedule read/write field mismatch, STOPPED irreversible, write-verify by value not truthiness). Strip "LIVE-VERIFIED 2026-09-15", run-id citations, and resolved-question narration. |
| WP12 — 35 campaigns in Smartlead (489–867) | 379 | MOVE-history → `context/history/ingest-bugfix-log.md`; CONDENSE 12 lines stay | Four stacked "review fixes" passes, each a dated bug post-mortem with regression-test citations. Spot-checked: `ALL_DAYS`/`days_of_the_week`, `match:ambiguous_name`, ids-not-written-on-incomplete-build are all covered by `campaign_reconcile --selftest` / `test_copy_doc`. Keep only the still-true operating facts (copy doc path, variable rename rule, variant-policy default, activation never happens here). |
| WPL2 — dispatch by channel (868–1092) | 225 | CONDENSE → 26 | This is current architecture (email+LinkedIn in one `execute()`), not historical — keep the mechanism (reserved routing keys, channel-aware stage 1, payload shape, enrollment id-slug rule) and cut "2026-10-08 the planner now fills LinkedIn for real" narrative framing. |
| LinkedIn: the engine (1093–1188) | 96 | CONDENSE → 14 | Current state (HeyReach retired, routing, copy source, legacy columns). Cut the "steps outside this repo, still open" / retirement-day narrative to one line. |
| People bank C2/C10 + contact step + fixtures (1189–1449) | 261 | MOVE-docs → `tools/ingest/docs/people-bank.md` | This is a contract spec (duplicates `context/process/15-process-upgrade-build.md` / `03-ingest-people.md`), not something an agent needs loaded on every turn. Keep 6 lines: input file shapes, persona-set-once rule, dry run still pays vendors. |
| Ledger and run report (1450–1507) | 58 | CONDENSE → 14 | `screen` flags-not-stops / terminal stop moved to `queue` is a genuinely non-obvious invariant (two stages can double-count a row if violated). Keep the rule; cut the "fixed 2026-09-15" story. |
| dispatch section (1508–1633) | 126 | CONDENSE → 26 | `routing.json`'s `people` allowlist, `--max-push` semantics, and the exit-code table are load-bearing operational contracts. Cut the 791-people incident narrative and "corrected 2026-09-16" framing. |
| Research facts and approval R4/R7 (1634–1726) | 93 | MOVE-docs → `tools/ingest/docs/review-approval.md` | Full feature spec for the approval gate. Keep 10 lines: the two fields, the gate, "until schema apply, every gated pick holds". |
| AI classification (1727–1761) | 35 | CONDENSE → 9 | Keep the "deterministic first, model for the tail" rule + commands; cut the benchmark table (reproducible via `bench_models.py`, not a fact to memorize). |
| Size-aware reads (1762–1780) | 19 | KEEP | Already tight, genuinely non-obvious (read patterns that avoid O(n) scans). |
| Things that will bite you again (1781–2191) | 411 | MOVE-history (bulk) + CONDENSE (evergreen) → 20 | Spot-checked 5 "Fixed" entries (`test_vocabulary_shape`, `test_screen_slice_active_unclassified_pair`, `test_account_state_never_sent_is_ignored`, `test_bcc_write_detects_full_overwrite...`, `test_limits_apply_writes_message_per_day...`) — all exist and guard the fix. Dated "Fixed 2026-09-15 (review)" entries → DELETE/history. The handful of truly evergreen gotchas (Attio PUT clears fields, csv.Sniffer unreliable, LinkedIn URL keeps `www.` and is case-sensitive, schema is create-only, reserved TLDs 400) stay. |
| Instantly-era gotchas (2192–2365) | 174 | MOVE-docs → `tools/ingest/docs/instantly-legacy.md` | Section explicitly says "read this as history, not as how mail goes out today." Only still-useful fact for a live agent: InstantlyProvider is dead code paths kept for historical reads only. |
| Webhooks, event ingress, completion sweep WP14 (2366–2736) | 371 | CONDENSE → 35 | Current mechanism (route order of ops, HMAC verify, auth-mode table, category map, sweep duration rule) is load-bearing; interleaved "review fixes 2026-09-15" and the one-off `enrollment_repair` incident (already run, done) are history. |
| Fast reply (2737–3609) | 873 | MOVE-docs → `tools/ingest/docs/fast-reply.md` | The single biggest cut. A full running product spec (Slack threading, auto-send gating, Cal.com booking, chase cadence, referrals, sheet schema, env vars, dev/prod diff table). Keep 8 lines pointing to the doc + module map (already covers `reply_agent.py`/`cal.py`/`chase.py`/`referrals.py`). |
| docs/ index (3610–3617) | 8 | KEEP, update | Add the 4 new doc files below. |
| The fleet WP13 (3618–4060) | 443 | CONDENSE → 24 | Same pattern: current rules (Google-only pool, per-platform warmup thresholds, `fleet limits`, ESP-matching gotcha, credentials CSV never committed) worth keeping; 6 stacked "review fixes" passes → history. |
| The InboxKit export (4061–4151) | 91 | CONDENSE → 15 | Keep command + the 3 live-vendor gotchas (platform enum bigger than docs, empty-string 400, bare User-Agent 403) — these will bite again since they're vendor quirks, not code logic. Cut the pilot-run narrative. |
| Fleet order (4152–4231) | 80 | KEEP (mostly) → 15 | **"HARD RULE: never run with `--apply`"** — real, non-refundable money. This is exactly the category that must stay prominent. Trim the live-verification play-by-play only. |
| Cutover checklist WP15 (4232–4306) | 75 | CONDENSE → 13 | Keep: read-only always, channel-tagged go, who-owns-the-blocker codes. Cut webhook-read reverse-engineering narrative. |
| Weekly deliverability collector (4307–4414) | 108 | CONDENSE → 20 | Keep real vendor-semantics gotchas (DNS resolver flakiness, blocklist response codes, emergency-code own-side-vs-remote classification, secrets never logged). Cut the live-run verification narrative. |

## Proposed skeleton (full text)

```markdown
# tools/ingest — lead ingest pipeline

Turns a scraper CSV into reviewed, deduplicated, enriched Attio records. Six
stations (docs/ingest-flow.md), plus `stamp` when a finder run passes an
accounts file. Also home to the dispatch queue and webhook event ingress.
Not deployed as a service for bulk work — the CLI runs on demand; the same
code ships as the `gtm-ingest` Lambda for n8n/Hive calls (one resolver, two
callers).

**State:** sending provider is Smartlead (`SENDING_PROVIDER=smartlead` in
`.env` and the Lambda env — Instantly gets no writes, ever, but its history
stays readable through `InstantlyProvider`). LinkedIn goes only through the
LinkedIn engine (Unipile + Convex, `tools/linkedin/`, provider `unipile`) —
HeyReach is retired. Fast reply is live in prod (Slack-thread-per-lead).
Blockers (mailboxes, go signals) are tracked in `context/process/loop-ledger.md`
and `context/process/decisions.md`, not here.

```bash
python3 -m tools.ingest.run inspect leads.csv
python3 -m tools.ingest.run clean   leads.csv
python3 -m tools.ingest.run match   leads.csv
python3 -m tools.ingest.run run     leads.csv            # dry run
python3 -m tools.ingest.run run     leads.csv --apply    # the only thing that writes
```

```bash
# People bank (C2): bank the finder's persona CSV, stamp searched accounts
python3 -m tools.ingest.run run PEOPLE.csv --source finder --accounts-file ACCOUNTS.csv [--apply]
python3 -m tools.ingest.run identity IDENTITY.csv [--apply]   # C10 identity-only corrections
python3 -m tools.finder.contact --picks PATH --label L        # C4: emails for picks only (dry = vendors still paid)
```

```bash
python3 -m tools.ingest.qualify sweep [--apply]     # re-check Campaign queue vs icp.json
python3 -m tools.ingest.schema check|apply|backfill-slice [--apply]   # Attio attributes (create-only, never deletes)
```

**ICP gate** (`qualify.py` + `icp.json`): everything is always written to
Attio; the gate only decides who enters the Campaign queue. Deterministic
rule over record facts; AI writes facts, the gate reads them. Edit
`icp.json`, run the sweep.

Needs `ATTIO_API_KEY` (`set -a && source .env && set +a`). No deps outside
stdlib. Deploy: `./tools/ingest/deploy/deploy.sh` (idempotent, plain zip).
**Everything is dry-run by default** — `Attio(dry_run=True)` is the
constructor default.

| Module | Station | Notes |
|---|---|---|
| ... (keep the existing 52-row table verbatim — it is already the correct shape) ... | | |

**Tests:** no check counts are quoted in this file on purpose — they go
stale. Run `pytest tools/ingest -q`, or `python3 -m tools.ingest.<name>` /
`--selftest` for the CLIs with no sibling `test_*.py`. Read the suite's own
summary line.

## The Campaigns tab: Status and header-resolved columns

- Columns are found by **header text, never position** (case/space/underscore/
  hyphen-insensitive). A missing required header raises before any row is
  read. `CURRENT_HEADER` is a fallback only, never the live source of truth.
- `Status`: Live / Planning / Archived (anything starting `archiv`/`archiev`
  normalises to Archived; blank/unknown → Planning, flagged). Live and
  Planning rows reconcile alike; only Live routes leads.
- **Archived rows are never written, fetched, checked, or reported as
  orphans** — in any tool that touches the tab.

## The sending provider

One switch, `SENDING_PROVIDER` in `.env` (today: `smartlead`). Everything
that sends mail goes through `provider.py`'s `SendingProvider` interface —
no vendor client is ever called directly outside `provider.get()`.

- **`Campaign.status` is our own vocabulary** (`draft|active|paused|
  completed|stopped|unhealthy|unknown`), never a vendor int/string.
- **`Step.delay_after_days` is ALWAYS days-to-wait-AFTER a step, last step
  0** — regardless of the vendor's own convention. This is the exact bug
  class (`[0,3,5]` vs `[3,5,0]`) that double-sent two real campaigns. Each
  provider converts at its own boundary; `preflight.delays_ok` never learns
  which vendor is behind it.
- A judge never sees a vendor dict — `campaign()`/`campaigns()`/`accounts()`
  return normalised dataclasses.
- New enrollments write `provider` (select) + the campaign id into that
  provider's own slug (`smartlead_campaign_id` / `instantly_campaign_id`,
  never both). `unipile` has no slug — `campaign_name` is the identity.
- Rollback is one `.env` line back to `instantly`; old enrollment rows and
  Instantly history stay fully readable either way.

## The Smartlead provider (`smartlead.py`)

Vendor-API gotchas that are not visible from reading the code casually (no
`--apply` flag — the only live write path is `--smoke`'s throwaway
`zz-smoke-<date>` campaign):

- **`api_key` is a query parameter, never a header** — never log a built URL;
  go through `redact()`.
- **Delay inversion lives only here.** Ours = days-after; Smartlead's
  `delay_in_days` = days-BEFORE. `to_smartlead_delays` / its inverse are the
  only conversion sites — a second one anywhere else reintroduces the bug.
- **A campaign's BCC is the INTERSECTION of its senders' `bcc`, not the
  union.** One mailbox without it breaks the whole campaign.
- **`activate()` pauses, edits, resumes** (sequences can't be edited while
  ACTIVE) — the resume always runs even if the edit raises.
- **`STOPPED` is permanent and refused in code.** `unsubscribe_lead` is
  IRREVERSIBLE and called only from the one sanctioned path.
- **`POST /campaigns/{id}/schedule` takes the WHOLE schedule object**, and
  the READ and WRITE endpoints use **different field names** for the same
  data (`_current_schedule_for_write` is the one translation point). A
  campaign with no schedule yet has nothing to merge from.
- **A write's read-back must compare by value, never `bool(x) != bool(y)`**
  — two different non-empty values both read "changed" under truthiness.
- **`verify_webhook` fails closed** on a missing signature or secret.
- **The five fleet-only methods are intentionally not on the shared
  `SendingProvider` Protocol** (Instantly has no equivalent).
- Custom-fields cap is NOT enforced (`CUSTOM_FIELD_CAP = None`) — re-measure
  if a plan ever behaves differently.

## WP12 — the 35 campaigns in Smartlead (`campaign_reconcile.py` + `copy_doc.py`)

- Copy source: `context/strategy/campaign-copy-review-2026-09-15.md` (join
  key = the `###` heading = the tab `name`, exact match, never fuzzy).
- Variable renames come from `copy_doc.VAR_RENAMES` mechanically, never
  per-campaign. `{{accountSignature}}` is stripped (signature lives on the
  mailbox); `{{personalization}}` is a real unmapped lead variable — leads
  needing it are correctly held `push:missing_variable`; never invent a value.
- **The delay inversion happens exactly once, inside `SmartleadProvider`** —
  never in `copy_doc.py`.
- `--variant-policy all` is the default (every A/B variant kept verbatim,
  Luka's call). `--content-copy doc` is the default (real copy, not
  placeholder).
- **Activation and lead pushes never happen in this package** — campaigns
  are created DRAFTED; WP15's cutover is the only activation path.
- One Smartlead campaign read = 4 GETs — use `provider.campaigns()` once for
  the plan/orphan stage, `campaign(cid)` only for rows that resolve.

## WPL2 — dispatch by channel: email and LinkedIn in one run

`dispatch.py` routes both channels out of the SAME `execute()` call.

- Reserved routing.json keys (skipped by `normalize_routing`): `"people"`
  (batch allowlist), `"channels"` ({campaign_id: Email|LinkedIn}),
  `"person_channel"` ({person id: Email|LinkedIn}). Every lookup defaults to
  `'Email'` when absent, so pre-existing routing files behave unchanged.
- One LinkedIn provider (`unipile`), built lazily on the first LinkedIn cid —
  an all-email run never builds it or pays its extra reads.
- The campaign gate runs once per channel with its own provider, then merges
  into one `campaigns` dict by cid. `campaign_channel_conflicts` catches the
  same id meaning two different rows across the tab's two id columns.
- Each person is routed against ONLY their own channel's slice of a mixed
  segment — a LinkedIn person's history/load bookkeeping never collides with
  an Email campaign's.
- LinkedIn payload: `lead_payload(..., channel="LinkedIn")` carries
  `profile_url` (the `linkedin` value VERBATIM — keep `www.`, never
  canonicalise) and a reduced `custom_variables` (`first_name`,
  `company_name`, `outreach_hook` only). `sender_first_name` is never sent
  from a lead payload.
- `use_case_token` reads the SECOND token of a `li/...` name (not the last) —
  ties a lane's email and LinkedIn variants to ONE re-touch memory.
- Enrollment writes `provider`/`channel`; `unipile` gets no id-slug column
  (`campaign_name` is its identity).
- Per-channel account cap: `preflight.CHANNEL_ACCOUNT_CAP = {"Email": 4,
  "LinkedIn": 2}`, `LINKEDIN_ACCOUNT_WINDOW_DAYS = 14`.

## LinkedIn: the engine (HeyReach retired 2026-09-24)

- Routing: Campaigns tab `channel` column (blank = Email). Every LinkedIn row
  → `unipile_provider.py` over `tools/linkedin/engine_client.py`.
  `campaign_reconcile` never touches LinkedIn rows — an Email run lists them
  under `excluded_rows`.
- `LinkedIn id` column = the engine campaign id; `tools/planner/sheet.py`
  reads it.
- Copy syntax is `{{token}}`, same as email. Approved copy:
  `context/strategy/linkedin-copy-2026-10.md`. A `/note` and `/no-note`
  section are two separate rows/campaigns, never a variant inside one.
- LinkedIn activity reaches Attio only through the engine's own Convex
  mirror, never through `events.py`.
- `heyreach_campaign_id`/`heyreach_campaign` stay in Attio as history;
  `sweep_completed.py` is the only reader (closes LinkedIn rows on a fixed
  21-day horizon — a LinkedIn sequence has no single duration to sum).
- Full design/state: `context/process/12-linkedin-engine-prd.md`,
  `tools/linkedin/CLAUDE.md`.

## The people bank (C2) and the contact step (C4)

Full spec: `tools/ingest/docs/people-bank.md` (contracts C2/C4/C10 — the
same as `context/process/15-process-upgrade-build.md` and
`03-ingest-people.md`).

- Input: the finder's `<label>-people.csv` (no email columns) +
  `<label>-accounts.csv` (one row per searched account, zero-people included).
- `persona`/`target_level`/`role_type`/`job_title` are written **overwriting
  only the first time** a bank-only person is banked; after that, fill-blank
  only (so a human correction survives the next find run).
- A bank row joins the Campaign queue only once it holds a Verified or
  Catch-all email — everyone else waits in the bank for the planner.
- **A dry contact-step run still pays the vendors** — dry means no Attio
  writes/queue POSTs, never free lookups. Use `--fixtures DIR` or
  `--cap-usd 0` for a genuinely free run.

## The ledger and the run report

Six stations + dispatch account for every row via `ledger.py`:
`clean → match → enrich → screen → write → queue` (+ `stamp` when
`--accounts-file` is given). `arrived = passed + stopped`, enforced per
stage; a stop code always comes from `reasons.py`.

- **`write` does not chain off `screen`** — a suppressed person is still
  written and enriched.
- **`screen` only ever flags, never stops.** A suppression's one terminal
  stop is at `queue`, under the identical code. Stopping it at `screen` too
  would double-count the same row across two stages — this is the exact
  failure mode `context/process/e2e-tests.md` exists to catch. A
  `--no-queue` run (no `queue` stage) records no terminal stop for a
  suppressed row at all — correctly, since nothing was queued.
- A new way to drop a row needs a code in `reasons.py` before it needs a
  line of station code.

## dispatch — the queue goes out, a Hive agent decides

**Zero agent code in this repo.** The Hive agent routes *segments*, reads
campaign context from Notion at run time, and returns campaign ids for the
active provider. Full wiring: `docs/hive-dispatch-agent.md` (hive-side, out
of scope for edits here).

```bash
python3 -m tools.ingest.dispatch prepare
python3 -m tools.ingest.dispatch execute routing.json [--apply] [--max-push N]
python3 -m tools.ingest.preflight CAMPAIGN_ID [--routing routing.json]
python3 -m tools.ingest.review render routing.json [--apply]
```

- **`routing.json`'s `"people"` key bounds the batch, not just the routes.**
  Without it, dispatch routes every queued person sharing a segment key with
  a pick — not just the batch's own picks. `"people": []` means "routes
  nobody"; a MISSING key means unbounded (legacy hand-written tables).
- **`--max-push N` caps this run's push stage, never who's routable** — the
  rest stop `dispatch:pilot_cap` and are picked up untouched next run.
- Pre-flight runs inside every execute, dry or apply. A failed push
  compensates in the SAME run (never by reordering): the enrollment row is
  closed to `Paused`, and the account's prior `sweep_state` is restored only
  if nobody else at that company was pushed this run.
- Account cap: up to `account_state.ACCOUNT_CAP` (4) people per company per
  run, holding a second lead whose `slice` collides with one already kept.
- **Exit code is about the RUN, not the checks** — a campaign that fails
  pre-flight is routed around, not a hard stop:

  | Situation | Exit |
  |---|---|
  | unbalanced ledger | 1 |
  | every routed campaign failed pre-flight, or leads held + nobody routed | 1 |
  | some campaigns failed but others took leads, or leads held + others routed | **0** |

## Research facts and approval (R4/R7)

Full spec: `tools/ingest/docs/review-approval.md`.

- **Exactly two person fields carry it, ever:** `send_vars` (text JSON) and
  `review_email`. `hook_status` is the one approval switch — there is no
  `review_status`.
- A gated pick (copy uses a per-pick variable) pushes only when its
  `send_vars` were written for THIS campaign, have not expired, `hook_status
  == approved`, and dispatch's own render of the email equals the stored
  `review_email` — any mismatch holds, never pushes unseen text.
- Run order: `review render --apply` on the day's routing file, then
  `dispatch execute`.
- **Until `schema apply --apply` creates the two fields, every gated pick
  holds `push:review_pending`** — hook-only and plain picks push as before.

## AI classification — deterministic first, model for the tail

Every classifier runs a lookup table first; a model only answers what the
table couldn't (on a real file: 1,992 of 1,995 titles resolved with zero
network calls). **Niche classification deliberately skips the cheap tier**
— cheap models collapse multi-value niches to one value, and the backfill
is done so there's little left to save by switching. Seniority (one value
from five) runs on the cheap tier.

```bash
OPENROUTER_API_KEY=sk-or-...              # optional — no key just leaves blanks
python3 -m tools.ingest.run run leads.csv --no-llm
python3 -m tools.ingest.bench_models 60   # score a candidate before switching
```

## Size-aware reads

- Dispatch reads the queue, then people+companies by id in `$or` batches of
  100 (`record_id $in` is rejected above 200). Enrollment history is read
  only for routed people, server-side filtered.
- Ingest indexes the CRM (`Resolver.preload`) only above `PRELOAD_THRESHOLD`
  (200 rows); `--no-preload` forces the live path at any size.
- A killed run before the push step leaves no partial state; enrollment
  history blocks re-entry on re-run.

## Things that will bite you again

- **`Queue.enqueue(record_id)` is the ONE way another tool adds a person to
  the Campaign queue** — do not POST list entries by hand from elsewhere.
- **`bench = False` is never written.** Ingest only ever sets the flag;
  taking someone off the bench is the planner's job.
- **Account state is computed from recency, never from `outcome`** — an
  enrollment can sit `Active` for months after its campaign was paused.
- **Never use `PUT /records?matching_attribute=` to write** — it clears
  every field you omit. `attio.py`'s three named methods (`merge`,
  `append_multiselect`, `create`) exist so this can't be forgotten.
- **Don't trust `csv.Sniffer`** — it has returned `doublequote=False` on a
  real export and shredded quoted fields. Sniff the delimiter only.
- **LinkedIn URLs must keep `www.`** and **a LinkedIn member id is
  case-sensitive** (`/in/ACwAA...`) — public slugs lowercase, member ids
  don't. Match through `linkedin_match_key`, never a canonicalised string.
- **Attio schema writes are create-only — there is no un-create.** A wrong
  option title can only be archived by a human, and the slug stays taken.
- **Attio's `domains` attribute 400s on bare reserved TLDs** (`.example`,
  `.test`, `.invalid`) — use `something.example.com` in fixtures, never a
  bare placeholder domain.
- **Cache misses, not just hits** — `dict.get(k) is None` re-queries forever
  if you don't cache the miss too.

Legacy Instantly-API gotchas (dead sending path, kept for historical reads
only): `tools/ingest/docs/instantly-legacy.md`.

## Webhooks, event ingress and the completion sweep

Ingress is the Vercel proxy (`POST /api/webhook?source=smartlead&k=...`),
not the Lambda Function URL — blocked account-wide for anonymous POSTs.

- **Order of operations matters:** `?k=` gate first (cheap), then raw body
  bytes (decode base64 first; never `json.dumps(json.loads(body))` — that
  changes the bytes the HMAC covers), then HMAC verify, then `json.loads`.
  A bad signature is **401, never 200**. Any later handler exception is
  still a 200 (a 500 makes the provider retry forever on an unparseable
  payload).
- Smartlead's signing-secret source is undocumented — `verify_webhook_request`
  supports 4 modes (secret+sig / secret+no-sig / no-secret+no-sig(token-only)
  / no-secret+sig(unverified)); the last two are flagged, never 500s.
- **One subscription at `association_type: 'user'`, never per-campaign** —
  a per-campaign scheme is exactly what left `campaign_completed`
  unsubscribed on Instantly for months. Never subscribe `FIRST_EMAIL_SENT`
  (double-counts with `EMAIL_SENT`).
- Retries/dedupe need durable cross-invocation state (`seen_store`) — each
  Lambda invocation builds its own fresh `Ledger`, so the ledger alone does
  not make a retry a no-op.
- Category map (`smartlead_categories.json`): edit the JSON, no deploy of
  code needed, key = exact Smartlead UI category name. Unmapped =
  `events:ignored_event`, never a guess.
- **Completion sweep rule:** an `Active` enrollment with no reply closes
  when `first_sent + sum(step.delay_after_days) + REPLY_WINDOW_DAYS(7)` is
  past — duration always comes from the campaign's own steps, never
  hardcoded. Campaign id resolution is per-era (`_resolve_campaigns` routes
  Smartlead ids to `SmartleadProvider`, Instantly ids to `InstantlyProvider`).
  A LinkedIn row never resolves a campaign here.
- Bounce payload field names are unknown (`EMAIL_BOUNCE`) — only the event
  NAME is mapped; confirm against a real bounce before adding a field read.

## Fast reply, chase, referrals, objections, unsubscribe

**Full spec:** `tools/ingest/docs/fast-reply.md`. This is a large, live-in-prod
feature (one Slack thread per lead, auto-send/draft gating, Cal.com
booking, the chase cadence, referral hand-off, objection handling,
unsubscribe). Modules: `reply_agent.py`, `cal.py`, `chase.py`,
`referrals.py`, `lead_lists.py`, `inbox_check.py`, `dev_relay.py` (module
table above has one line each). Read the doc before touching any of them —
the gating/auto-send/booking rules are not derivable from a quick code read.

## docs/

| File | What it is |
|---|---|
| `ingest-flow.md` | Source of truth for the pipeline — six stations, decision rules, suppression logic |
| `hive-dispatch-agent.md` | Living contract with the Hive dispatch agent |
| `hive-gtm-hub-spec.md` | Handoff spec for the hive repo (hive-side work is out of scope here) |
| `people-bank.md` | C2/C4/C10 spec — banking, identity corrections, the contact step |
| `review-approval.md` | R4/R7 — send_vars/review_email approval gate |
| `fast-reply.md` | The whole fast-reply system — Slack threads, auto-send, booking, chase, referrals |
| `instantly-legacy.md` | Instantly-API quirks, kept for historical-read context only |

## The fleet (Smartlead mailbox pool, `fleet.py`)

```bash
python3 -m tools.ingest.fleet connect --csv PATH [--apply] [--no-warmup]
python3 -m tools.ingest.fleet warm|bcc|limits [--apply]
python3 -m tools.ingest.fleet report|oauth-status    # always read-only
```

- **Pool is Google-only** (`fleet_config.json` → `pool.platforms_allowed`) —
  any other platform stops `pool:platform_not_allowed`, however warm.
- Admission is per-platform (`platforms` block: Google 14 days warmup,
  Microsoft 21 — Microsoft's reputation signal takes longer to trust).
- **OAuth mailboxes are connected by hand in the Smartlead UI, never by
  code** — `fleet.py` only ever reports how many remain.
- **BCC is set once per mailbox, never per campaign** — a campaign's BCC is
  the intersection of its senders' (see Smartlead provider section above).
  `fleet bcc` backfills it onto any mailbox missing it.
- `fleet_credentials.csv` is gitignore-enforced (refuses to read an
  untracked path) and never logged — only addresses appear in reports.
- **ESP matching is a preference, not a hard filter** — once ESP-matched
  leads run out, surplus non-matching mailboxes still send. Keep Microsoft
  sender capacity below Microsoft-hosted lead inflow or it stops mattering.

## The InboxKit export (`inboxkit_export.py`)

```bash
python3 -m tools.ingest.inboxkit_export --workspace UID [--status active] \
    [--daily-limit N | --daily-limit-google N --daily-limit-microsoft N] [--write]
```

Dry by default; `--write` is the only thing that writes, and only to a
gitignored path. A credential never reaches a print, exception, or report.

Vendor quirks worth knowing (not in the published docs page):
- The real `platform` enum includes `AZURE`/`SMTP` beyond `GOOGLE`/
  `MICROSOFT` — unsupported platforms stop `export:platform_unsupported`
  rather than guess a host pair.
- An empty-string `platform` filter 400s — omit the param entirely, never
  send `""`.
- A bare `Python-urllib` User-Agent trips Cloudflare's bot check (403) —
  send a real UA string.

## Fleet order — Cloudflare + InboxKit domain/mailbox ordering

```bash
python3 -m tools.ingest.fleet_order check --plan p.json     # read-only, free, safe to run live
python3 -m tools.ingest.fleet_order run --plan p.json --apply   # see HARD RULE below
```

**HARD RULE for any agent working in this module: never run it with
`--apply`.** A Cloudflare domain registration is $10.46 and
non-refundable; an InboxKit mailbox purchase spends real wallet credits.
`check` is the only stage that is unconditionally safe (read-only, free).
Every stage past `check` is idempotent-by-design (checked live before any
write), and `buy` refuses the whole stage if the wallet can't cover
`3 credits × mailboxes_needed`.

## The cutover checklist (`cutover.py`)

Read-only, unconditionally — **no `--apply` flag exists in this file.**
Re-evaluates the WP15 go checklist live every time.

```bash
python3 -m tools.ingest.cutover [--channel email|linkedin|all] [--strict]
```

Rows are channel-tagged (`email`/`linkedin`/`both`); `report['go_by_channel']`
lets one channel read green while the other stays blocked. Stop codes name
who owns the fix: `cutover:blocked_jay` (fleet/mailboxes), `cutover:blocked_luka`
(`.env`, Slack webhook, the go itself), `cutover:blocked_orchestrator`
(redeploy, schema apply), `cutover:failing` (a real check failure).

## The weekly deliverability collector (`deliverability.py`)

```bash
python3 -m tools.ingest.deliverability [--days 7] [--skip-inboxkit] [--skip-dns]
```

Read-only, enforced in code (a test asserts no write-method name appears in
the file; InboxKit calls are allowlisted to 4 read tools).

- The system DNS resolver (Tailscale MagicDNS) drops queries under load —
  retries 3x; a lookup that never answers is `unverified`, never read as
  "not listed." Never point it at 1.1.1.1/8.8.8.8 — public resolvers answer
  Spamhaus/SURBL probes with their own "blocked" codes, which read as false
  listings.
- Blocklist codes are vendor-specific (DBL `127.0.1.x` = listed, SURBL
  `127.0.0.x` except `.1` = listed) — a failed control query turns that
  list's clean answers into "unverified" for every domain, never a false
  "clean."
- An emergency bounce code is own-side or remote depending on the NDR's
  generating region vs. the mailbox's own region — read the LAST
  `Received:` header for the sender's region, not the first (the first hop
  of a remote NDR sits inside the recipient's own forest).
- Thresholds live only in `fleet_config.json → deliverability` — nothing
  defaults in code. Secrets (`password`, `imap_password`) never reach the
  JSON report.
```

## Moves

| Destination | Sections moved there |
|---|---|
| `tools/ingest/docs/people-bank.md` (new) | "The people bank (C2, 2026-10-05)" + Contact step + Fixtures (1189–1449) |
| `tools/ingest/docs/review-approval.md` (new) | "Research facts and approval (R4/R7)" (1634–1726) |
| `tools/ingest/docs/fast-reply.md` (new) | "Fast reply (2026-10-08)" + prod rollout (2737–3609) — the single largest move, ~870 lines |
| `tools/ingest/docs/instantly-legacy.md` (new) | "Instantly-era gotchas" (2192–2365) |
| `context/history/ingest-bugfix-log.md` (new) | The dated "Fixed 2026-09-15/16/17/18 (review)" bug-post-mortem blocks scattered through WP12 (489–867), "Things that will bite you again" (1781–2191), Webhooks (2366–2736, the WP14 review-fix block + the `enrollment_repair` one-off incident), and The fleet (3618–4060, the 6 stacked review-fix passes) |

## The 5 riskiest cuts

1. **The Smartlead schedule read/write field-name mismatch** (buried in the
   WP12 "review fixes, third pass" narrative, lines ~705–786). It's
   genuinely non-obvious — read and write endpoints use different field
   names for the same schedule data — and if someone re-touches
   `smartlead.py`'s schedule code without knowing this, they will silently
   reintroduce the exact bug that once zeroed out every `wp12-apply` create.
   **My call: kept** — folded into the condensed "Smartlead provider"
   section ("the READ and WRITE endpoints use different field names").

2. **`screen` only flags, never stops; the terminal stop moved to `queue`**
   (1465–1481). This is counterintuitive — reading `screen.py` alone, you'd
   expect a suppression to stop there — and double-counting a row across
   two ledger stages is exactly the silent-funnel bug this already caused
   once. **My call: kept**, condensed to the rule only (dropped the
   "fixed 2026-09-15" story, which is now redundant with the rule itself).

3. **Fleet order's "never run with `--apply`" HARD RULE.** Easy to
   mentally file under "just another gotcha" and compress away, but it's
   the one entry in the whole file with real, non-refundable financial
   consequence. **My call: kept near-verbatim**, not folded into a generic
   gotchas list — it stays its own flagged paragraph.

4. **The delay-inversion rule and `BCC = intersection not union`** for
   Smartlead. Both read as "yet another vendor quirk" in a 150-line section
   that's 80% safely cuttable, but both have already caused real incidents
   (double-sent campaigns, a mailbox silently breaking a whole campaign's
   BCC). **My call: kept**, explicitly called out rather than left to
   drown among the cuttable write-verification/fleet-cache trivia in the
   same section.

5. **The Instantly-era gotchas block** (delay direction, no bulk-delete
   route, PATCH-pauses-active-campaign). Tempting to delete outright since
   "Instantly gets no writes ever again" — but `InstantlyProvider` is still
   live code (rollback path, historical enrollment reads), and if Luka ever
   rolls back with `SENDING_PROVIDER=instantly`, these facts become load-
   bearing again overnight. **My call: not deleted** — moved to
   `docs/instantly-legacy.md` rather than kept inline, since it's not
   needed on *every* turn, but it must survive somewhere discoverable, not
   be erased.
