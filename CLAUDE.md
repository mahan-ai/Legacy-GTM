# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Purpose

gtm-hub is intended to be a hub for Nairon AI's go-to-market activities — a home for whatever
micro-services GTM work needs, built on Nairon's standard tech stack.

## Intended stack

Confirmed by Luka, not yet scaffolded:
- **Frontend:** TanStack Start (+ its ecosystem — TanStack Router/Query, etc.)
- **UI components:** shadcn, exclusively — no other component libraries
- **Backend:** Convex
- **Auth:** Better Auth, via its Convex integration (`@convex-dev/better-auth`)

## Where things get deployed

Standing preference, stated 2026-08-05: **microservices on AWS, frontends on Vercel.**
That's orthogonal to the stack above — that list is what the *application* is built
with, this is where deployables live. Don't reach for Railway/Fly/Render.

The bulk ingest below is deliberately **not** deployed: it's a CLI run on demand when a
lead list arrives. The Match resolver becomes an AWS Lambda when n8n needs to call it
(one resolver, two callers — see below).

## ingest/ — lead ingest pipeline

The first real code in the repo. Turns a scraper CSV into reviewed, deduplicated,
enriched Attio records. Six stations, specified in `docs/ingest-flow.md`.

```bash
python3 -m ingest.run inspect leads.csv    # headers + chosen mapping, no API calls
python3 -m ingest.run clean   leads.csv    # Station 1 only, every drop with a reason
python3 -m ingest.run match   leads.csv    # Stations 1-2 against Attio, read-only
python3 -m ingest.run run     leads.csv    # all six stations, DRY RUN
python3 -m ingest.run run     leads.csv --apply   # the only thing that writes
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
| `attio.py` | — | The only module that talks to Attio |
| `bench_models.py` | — | Scores a candidate model against ground truth before you trust it |

**Everything is dry-run by default.** `Attio(dry_run=True)` is the constructor default,
so a caller who forgets gets a no-op rather than a surprise mutation.

### dispatch — the queue goes out, a Hive agent decides

**Zero agent code in this repo** — gtm-hub is deployed plumbing a Hive agent
calls as tools. The agent routes *segments* (never individual leads), reads
campaign context from Notion itself at run time (Notion is the decision layer;
nothing about ICPs is compiled in), and returns Instantly campaign ids — the
one stable contract. Even split across several ids = A/B; enrollment history
blocks re-entering a use case (last token of the campaign name). Overflow is
deliberate: everything routed is pushed, Instantly's own limits pace the
sending. v1 is email-only. Full wiring spec: `docs/hive-dispatch-agent.md`.

```bash
python3 -m ingest.dispatch prepare                     # segment payload, read-only
python3 -m ingest.dispatch execute routing.json        # dry run
python3 -m ingest.dispatch execute routing.json --apply
# deployed: POST /api/dispatch-prepare · POST /api/dispatch-execute · GET /api/status?job=
```

### AI classification — deterministic first, model for the tail

Every classifier here runs a lookup table first and reaches a model only for what
the table couldn't answer. On the real Ample Leads file that meant **1,992 of 1,995**
titles resolved with no network call at all, and 3 rows going to a model. Paying
per row for an answer a regex already knows is the thing to avoid.

```bash
OPENROUTER_API_KEY=sk-or-...              # optional — no key just leaves blanks
OPENROUTER_MODEL=qwen/qwen3.7-flash       # swap freely; it's a config value
python3 -m ingest.run run leads.csv --no-llm   # skip the tail entirely
python3 -m ingest.bench_models 60              # score a candidate before switching
```

**The model tail is optional by construction.** No key, no network, or a malformed
response and the rows stay blank and flagged. A classifier that can fail the whole
ingest is worse than one that occasionally leaves a blank.

**Niche classification deliberately does NOT use the cheap tier.** Benchmarked
against 8,386 companies already classified by Claude Sonnet 5:

| Model | Agreement |
|---|---|
| qwen3.7-flash | 79% |
| qwen3-30b-a3b | 64% |
| gemma-3-12b | 33% |

They fail the same way — one value where two apply (`kw.com`: Franchise + Real
Estate Brokerage → Franchise). Multi-value detection is the entire reason `niche`
became a multi-select; a cheap model silently reverts it. And there's nothing to
save: the backfill is done, and steady state is a handful of new companies per
file. Seniority is different — one value from a five-item list — so that's what
runs on the cheap tier.

### Things that will bite you again

- **Never use `PUT /records?matching_attribute=` to write.** It clears every field you
  omit. Cost us data twice. `attio.py` exposes three named methods so the difference
  can't be forgotten: `merge()` (PUT by id — safe default), `append_multiselect()`
  (PATCH — appends, and cannot un-append), `create()`.
- **Don't trust `csv.Sniffer`.** It returned `doublequote=False` on a real Ample Leads
  export, shredding quoted description fields: 2,000 rows parsed as 2,374, columns slid
  sideways, 108 emails arrived as English words. We sniff the delimiter only.
- **LinkedIn URLs must keep `www.`** — all 277 sampled Attio records store
  `https://www.linkedin.com/...`. Canonicalising to a bare host makes every LinkedIn
  lookup miss, silently degrading the cascade to email-only.
- **Cache misses, not just hits.** `dict.get(k) is None` re-queries every unmatched key
  forever.
- **Screening must not block on enrollment row status.** 10,118 rows sit at `Active`
  because campaigns were paused, not completed. Block on a *running campaign*; with no
  campaign-state feed, fall back to recency (`--stale-days`).

### docs/

| File | What it is |
|---|---|
| `timeline.md` | **The complete record.** All three efforts consolidated — machine, accounts, contacts — with the measured numbers, the corrections, and the lane decision |
| `status.md` | Verified current state after a gap: what's live, what's deployed vs not, resume order |
| `account-effort-timeline.md` | The account lane in full — Rounds 1–13, vendor research, estimate-revision log |
| `session-log-2026-08-13.md` | The account sprint day — narrative and resume path |
| `session-log-contact-sourcing.md` | The contact lane — census, 29 roles, the Exa/Apify bake-off |
| `system.md` | **Start here for architecture.** How the whole system works end to end — the four-system split (Attio facts / Notion decisions / Hive judgement / this repo plumbing), every stage, and the seven invariants |
| `build-log.md` | What was built, what it measured, and what each bug cost to learn. The decisions log for the whole project |
| `ingest-flow.md` | **Source of truth for the lead ingest pipeline.** Six stations, every decision rule, field-conflict policy, suppression logic, open items, and a decisions log with reasoning |
| `flowcharts.html` | Zoomable diagram viewer for the same system. Self-contained; open it directly, or serve with `python3 -m http.server 8787 --directory docs` for hot reload while editing |
| `heyreach-notes.md` | Verified HeyReach ↔ Attio findings — webhook events, payload shape, API limits, and why LinkedIn activity can't be a native Attio activity |
| `hive-dispatch-agent.md` | Living contract between this repo and the Hive dispatch agent: the two JSON contracts, safety rules, and the agent runbook (§5) |
| `hive-gtm-hub-spec.md` | **Handoff spec for the hive repo** — the `gtm_hub` direct-toolkit registry entries, decision record, acceptance criteria. Hive-side work is out of scope in gtm-hub sessions (Luka, 2026-08-12) |

Diagrams are how design gets verified here before anything is built. The `flowchart`
skill covers the viewer's conventions and its Mermaid gotchas.

When the first service is added, add build/lint/test commands and the service
architecture here.
