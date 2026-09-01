# CLAUDE.md

Guidance for agents working in this repository. **Start at `AGENTS.md`.**
This file is coding conventions and the ingest tool's commands — not a
description of what gtm-hub is.

## Purpose

gtm-hub is Nairon's **shared GTM operations repo**: operating context for the
whole company, plus the tools that run GTM. Ingest is the first tool. More
tools belong under `tools/<name>/` (see `tools/README.md`), not as new
stations inside `ingest/`.

Agent orientation: `AGENTS.md` → `docs/README.md` → `docs/gtm-context.md`.

## Intended stack

Confirmed by Luka, not yet the shape of most of the tree:

- **Frontend:** TanStack Start (+ Router/Query, etc.)
- **UI components:** shadcn exclusively
- **Backend:** Convex
- **Auth:** Better Auth via `@convex-dev/better-auth`

## Where things get deployed

Standing preference, 2026-08-05: **microservices on AWS, frontends on Vercel.**
Do not reach for Railway / Fly / Render.

The ingest CLI is deliberately **not** deployed — it runs on demand when a
lead list arrives. Dispatch, webhooks, and the uploader job API run on Lambda
`gtm-ingest` behind Vercel `gtm-ingest.vercel.app`.

---

## ingest/ — one tool, not the centre

Turns a scraper CSV into reviewed, deduplicated, enriched Attio records. Six
stations, specified in `docs/ingest-flow.md`.

```bash
python3 -m ingest.run inspect leads.csv # headers + chosen mapping, no API calls
python3 -m ingest.run clean leads.csv # Station 1 only, every drop with a reason
python3 -m ingest.run match leads.csv # Stations 1-2 against Attio, read-only
python3 -m ingest.run run leads.csv # all six stations, DRY RUN
python3 -m ingest.run run leads.csv --apply # the only thing that writes
```

Needs `ATTIO_API_KEY` in the environment (`set -a && source .env && set +a`).
No dependencies outside the standard library — `urllib`, `csv`, `dataclasses`.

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
| `attio.py` | — | The only module that talks to Attio. Reuse this from new tools |
| `bench_models.py` | — | Scores a candidate model against ground truth before you trust it |

**Everything is dry-run by default.** `Attio(dry_run=True)` is the constructor
default, so a caller who forgets gets a no-op rather than a surprise mutation.

### dispatch — the queue goes out, a Hive agent decides

**Zero agent code in this repo** — gtm-hub is plumbing a Hive agent calls as
tools. The agent routes *segments* (never individual leads), reads campaign
context from Notion at run time, and returns Instantly campaign ids. Even split
across several ids = A/B; enrollment history blocks re-entering a use case
(last token of the campaign name). Overflow is deliberate. v1 is email-only.
Spec: `docs/hive-dispatch-agent.md`.

```bash
python3 -m ingest.dispatch prepare # segment payload, read-only
python3 -m ingest.dispatch execute routing.json # dry run
python3 -m ingest.dispatch execute routing.json --apply
# deployed: POST /api/dispatch-prepare · POST /api/dispatch-execute · GET /api/status?job=
```

### AI classification — deterministic first, model for the tail

Every classifier here runs a lookup table first and reaches a model only for
what the table couldn't answer. On the real Ample Leads file that meant
**1,992 of 1,995** titles resolved with no network call, and 3 rows going to a
model.

```bash
OPENROUTER_API_KEY=sk-or-... # optional — no key just leaves blanks
# OPENROUTER_MODEL is a config value; swap freely, do not hard-code it
python3 -m ingest.run run leads.csv --no-llm # skip the tail entirely
python3 -m ingest.bench_models 60 # score a candidate before switching
```

**The model tail is optional by construction.** No key, no network, or a
malformed response and the rows stay blank and flagged.

**Niche classification deliberately does NOT use the cheap tier.** Benchmarked
against 8,386 companies already classified by Claude Sonnet 5:

| Model | Agreement |
|---|---|
| qwen3.7-flash | 79% |
| qwen3-30b-a3b | 64% |
| gemma-3-12b | 33% |

They fail the same way — one value where two apply (`kw.com`: Franchise + Real
Estate Brokerage → Franchise). Multi-value detection is the entire reason
`niche` became a multi-select. Seniority is one value from a five-item list,
so that is what runs on the cheap tier.

### Things that will bite you again

- **Never use `PUT /records?matching_attribute=` to write.** It clears every
  field you omit. Cost us data twice. `attio.py` exposes three named methods:
  `merge()` (PUT by id — safe default), `append_multiselect()` (PATCH —
  appends, and cannot un-append), `create()`.
- **Don't trust `csv.Sniffer`.** It returned `doublequote=False` on a real
  Ample Leads export, shredding quoted description fields: 2,000 rows parsed
  as 2,374, columns slid sideways, 108 emails arrived as English words. We
  sniff the delimiter only.
- **LinkedIn URLs must keep `www.`** — all 277 sampled Attio records store
  `https://www.linkedin.com/...`. Canonicalising to a bare host makes every
  LinkedIn lookup miss, silently degrading the cascade to email-only.
- **Cache misses, not just hits.** `dict.get(k) is None` re-queries every
  unmatched key forever.
- **Screening must not block on enrollment row status.** 10,118 rows sit at
  `Active` because campaigns were paused, not completed. Block on a *running
  campaign*; with no campaign-state feed, fall back to recency (`--stale-days`).

## docs/

The knowledge map is `docs/README.md`. The operating picture is
`docs/gtm-context.md`. Do not treat `docs/ingest-flow.md` as the root of the
repo.

Diagrams are how design gets verified here before anything is built.
`docs/flowcharts.html` is the viewer for the outreach machine.

When a new tool is added, link it from `docs/README.md` and `tools/README.md`,
and add its commands here only if agents will run them often.
