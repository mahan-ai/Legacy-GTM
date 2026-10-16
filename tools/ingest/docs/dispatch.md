# Dispatch: channels, LinkedIn, the ledger, the queue going out

What it covers: WPL2 (email and LinkedIn in one `execute()`), what ingest does for the LinkedIn engine, the ledger and run report, dispatch (routing.json, `--max-push`, pre-flight, rollback, exit codes), AI classification, size-aware reads, and the dispatch and pre-flight gotchas.
Moved verbatim from `tools/ingest/CLAUDE.md` on 2026-10-10; the rules an agent needs every turn stay in that file.
"Above" and "below" in the moved text refer to sections of the old single file; the `## Docs` table at the end of `tools/ingest/CLAUDE.md` says where each one lives now.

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

### Fewer calls per batch (speed-up, 2026-10-16)

**Why.** Dispatch took 57 of cursor-oct15a's 236 minutes on the slowest
batch: 16 runs, 12 of them dry runs, and every run loaded the whole
3,498-person queue (90-100 s a run, 25 min in all). The push itself was
4.7 min (`context/research/cursor-round-analysis-2026-10-16.md`). Smartlead
and Attio get fewer calls, never more parallel ones
(`context/research/parallelization-plan-2026-10-16.md`). Luka's go:
2026-10-16, "Go". Commit `2175ed94`.

**`--scope batch|queue`** (`execute(scope=...)`, `dispatch.SCOPES`).
- `batch`, the default: the queue's entry rows are read as always (one
  request per 500 entries, `_queue_entries`), and every entry still arrives
  at the `dispatch` stage. Only the routing's `people` and their companies
  are loaded (`_load_queued`). Everyone else stops `dispatch:not_in_batch`
  off their entry row, never read.
- Routes, holds and pushes are the same as the full read. One report
  difference: a deleted record queued for another batch counts as
  `not_in_batch`, not `dispatch:ghost_entry`, because it is never read.
- `queue`: the full read, the pre-2026-10-16 behaviour and the off switch.
  `--scope queue`, or `DISPATCH_SCOPE=queue` in the environment, which also
  reaches `dispatch.sh` and `round_dispatch.py` (they call dispatch without
  the flag).
- A routing with no `people` key has no batch to scope to and always reads
  the whole queue. The report's `scope` says which read ran.
- Tests: `python3 -m tools.ingest.test_dispatch_scope`.

**One dry run per batch** (`context/process/workflows/batch/dispatch.sh`,
both batch systems).
- The dry run before an apply never gated anything: the apply's own
  pre-flight runs every check before every push either way.
- `DRY_ONLY=1 dispatch.sh` writes the gate's dry run
  (`<date>-<batch>-dispatch-dry-check*.json`). When a batch has one from the
  last 60 minutes, the apply reuses it and goes straight on (prints
  `one dry run per batch, the gate's: <file>`). Without one, a dry run runs
  first, as before.
- The Cursor round (`round_dispatch.py`): `--apply` per batch is
  approve_drafts, then the gate (`DRY_ONLY=1`, checked in code), then
  `dispatch.sh`. The gate runs right before that batch's push, so a failing
  gate stops that batch and every later one; the earlier batches already
  went. The dry preview no longer runs the gate, only approve_drafts.
- `DISPATCH_ONE_DRY_RUN=0` restores the old three dry runs (the preview's
  gate, the apply's gate, dispatch.sh's own).
- Tests: `python3 context/process/workflows/batch/test_dispatch_sh.py`.

**An enrollment create is never sent twice** (`_enroll_and_push`,
`_enrollment_made`). `Attio.create` raises `AttioCreateUnconfirmed` after a
5xx or no answer (`tools/ingest/CLAUDE.md`, "Things that will bite you
again"): Attio may have made the row, and a second POST could make a
duplicate enrollment. Dispatch then makes one read of the person's
enrollments for a row with this `campaign_name`, `provider`, `channel`,
today's `enrolled_date` and `outcome` Active.
- Found: the push goes ahead against it, and a push failure rolls it back
  as usual.
- Not found (or the read fails): the create's own error is raised again.
  The row stops `push:failed` with that error, nothing is pushed, and the
  person stays in the queue.
- Tests: `python3 -m tools.ingest.test_enroll_unconfirmed`.

**Smartlead's analytics are read once a run.** `preflight.fetch_lead_cap`
reads them for the lead cap (1 + one GET per campaign: 59 campaigns on
2026-10-12). The end-of-run invitations count skips an email provider that
says it has none (`SmartleadProvider.reports_invitations = False`) and notes
`smartlead: email provider, no invitations count (not read)`. True restores
the second scan.

**Vendor pressure in the report** (contract C2). The run report carries:
- `throttled`: `{provider name: 429s retried and then got through}`
  (`SmartleadProvider.throttled`; a call that still failed raised and is not
  counted).
- `ratelimit_min_remaining`: `{provider name: the lowest
  x-ratelimit-remaining any response carried}`. Our Smartlead key's header
  says 200 a minute; the plan's canary pass mark is 80 or more left.
- A provider that keeps no such count (test doubles, the LinkedIn engine
  today) is absent: absent = 0 / not measured.
- Tests: `python3 -m tools.ingest.test_smartlead_rate`.

**Measured.** cursor-oct15a (before): 16 dispatch runs, 52.8 min, push 279 s.

MEASURED RESULTS (loop-oct16-b32, 2026-10-16):
- dispatch runs per batch (dry + apply), minutes: 1 + 1; gate 1.8 min, apply 2.9 min (cursor-oct15a: 52.8 min for 4 batches)
- `scope: batch`; `not_in_batch` 3,333 of 3,360 queue rows stopped without per-person work; `throttled` {smartlead: 0}; `ratelimit_min_remaining.smartlead` 133
- pushed 26 (20 email + 6 LinkedIn), held 1 (preflight:hook, listing gone); enrollments vs Attio: `batch_log.py verify` 0 mismatches; no `AttioCreateUnconfirmed`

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
  is rejected at 200 values, `$or` is not). Since 2026-10-16 (`--scope
  batch`, the default) only the batch's own `people` are read by id; the
  rest of the queue is decided off its entry rows. Enrollment history is read
  for the *routed* people only, filtered server-side on the person reference
  (`attio.referencing`). `execute` on a ~2,800-person queue was about a
  minute instead of ten with the whole-queue read. Nothing walks the whole
  people or companies object.
- **Ingest** indexes the CRM (`Resolver.preload`) only from
  `PRELOAD_THRESHOLD` rows (200, in `resolve.py`); under that, every row
  resolves on the live query paths, same results. `--no-preload` still
  forces the live path at any size. The fuzzy name tier queries one
  `$contains` per distinct name (misses cached), never the whole object.

Re-runs stay safe either way: a killed run before the push step leaves no
partial state, and enrollment history blocks re-entry.

## Things that will bite you again: dispatch and pre-flight entries

Moved verbatim from the "Things that will bite you again" section of `tools/ingest/CLAUDE.md`; the fixed-bug entries went to `context/history/ingest-build-history.md`.

- **`preflight:in_campaign` (WP15) is the provider-neutral spelling of "this
  person is already in a live campaign on this provider."** It replaces
  `in_instantly` as the code the pipeline actually emits going forward.
  `preflight:in_instantly` stays in the closed vocabulary — it is never
  removed — but only so historical run reports (anything written before the
  cutover) keep parsing; it is never emitted again after the flip. A person
  whose enrollment already carries a live campaign id for the chosen
  provider (Smartlead: `smartlead_campaign_id`; Instantly history is not
  consulted for a Smartlead push) is the one this code stops.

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
