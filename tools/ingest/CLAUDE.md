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

**The ICP gate** (`qualify.py` + `icp.json`): everything is always written to
Attio; the gate only decides who enters the Campaign queue. Deterministic rule
over record facts (niche, size band, target level) — AI writes the facts, the
gate reads them, a missing fact flags instead of failing. ICP changed = edit
`icp.json`, run the sweep. Attio auto-enrichment keeps changing company facts
in the background, so re-run the sweep periodically.

Needs `ATTIO_API_KEY` in the environment (`set -a && source .env && set +a`).
No dependencies outside the standard library — `urllib`, `csv`, `dataclasses`.
Tests: `python3 -m tools.ingest.test_ingest` (no network).
Deploy: `./tools/ingest/deploy/deploy.sh` (idempotent; plain zip, no Docker).

| Module | Station | Notes |
|---|---|---|
| `sources.py` | 1 | Per-source column maps. Adding a source = one `Mapping` entry |
| `normalize.py` | 1 | The 13 clean checks; DENY drops the row, MODIFY repairs it |
| `resolve.py` | 2 | Match cascade — **one resolver, two callers** (CSV + n8n webhooks) |
| `screen.py` | 4 | Eligibility. Suppressed people are still written and enriched |
| `write.py` | 5 | Company first, merge-safe, fills blanks only unless `--overwrite` |
| `queue.py` | 6 | Campaign queue list; agent picks a campaign per *segment* |
| `llm.py` | 3 | The model tail, via OpenRouter. Optional by construction |
| `dispatch.py` | — | Drains the queue: `prepare` (segments out) / `execute` (routing in) |
| `preflight.py` | — | Campaign + lead pre-flight, run inside `execute`; pure judges over fetched facts |
| `attio.py` | — | The only module that talks to Attio |
| `bench_models.py` | — | Scores a candidate model against ground truth before you trust it |

**Everything is dry-run by default.** `Attio(dry_run=True)` is the constructor
default, so a caller who forgets gets a no-op rather than a surprise mutation.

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
# deployed: POST /api/dispatch-prepare · POST /api/dispatch-execute · GET /api/status?job=
```

**Pre-flight runs inside every execute**, dry run and apply alike. Campaign
checks (exists, Active/Paused, step delays, BCC, named senders, copy) and lead
checks (verified email, single first name, one person per company, not already
in any Instantly campaign, ICP, `{{outreach_hook}}` present when the copy uses
it). Refusal is per target: a failing campaign receives nobody, a failing lead
is held and listed under `report.preflight`, a lead Instantly already holds is
dequeued. The CLI exits 1 on any failure.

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

## docs/

| File | What it is |
|---|---|
| `ingest-flow.md` | **Source of truth for the pipeline.** Six stations, every decision rule, field-conflict policy, suppression logic, open items, decisions log |
| `hive-dispatch-agent.md` | Living contract with the Hive dispatch agent: the two JSON contracts, safety rules, and the agent runbook (§5) |
| `hive-gtm-hub-spec.md` | Handoff spec for the hive repo — `gtm_hub` toolkit registry entries, decision record, acceptance criteria. Hive-side work is out of scope in gtm-hub sessions |
| `heyreach-notes.md` | Verified HeyReach ↔ Attio findings — webhook events, payload shape, API limits |
