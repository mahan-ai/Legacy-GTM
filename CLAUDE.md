# CLAUDE.md

Coding conventions. **Start at `AGENTS.md`.** The GTM picture is
`knowledge/context.md`. This file is how to change code.

## Layout

```
knowledge/     operating brain — not code
tools/         one directory per tool
prototypes/    experiments
```

gtm-hub is Nairon's shared GTM operations repo. New GTM work is a new
`tools/<name>/`, not a new station inside `tools/ingest/`.

## Intended stack

- **Frontend:** TanStack Start
- **UI:** shadcn exclusively
- **Backend:** Convex
- **Auth:** Better Auth via `@convex-dev/better-auth`

Deploy: **microservices on AWS, frontends on Vercel.** Not Railway / Fly / Render.

The ingest CLI is not deployed. Dispatch, webhooks, and uploader jobs run on
Lambda `gtm-ingest` behind Vercel. Uploader: `tools/ingest/web`.

---

## tools/ingest

Turns a scraper CSV into reviewed, deduplicated, enriched Attio records.
Spec: `knowledge/outreach/ingest.md`.

```bash
python3 -m tools.ingest.run inspect leads.csv
python3 -m tools.ingest.run clean   leads.csv
python3 -m tools.ingest.run match   leads.csv
python3 -m tools.ingest.run run     leads.csv            # DRY RUN
python3 -m tools.ingest.run run     leads.csv --apply    # writes
python3 -m tools.ingest.test_ingest
```

Needs `ATTIO_API_KEY` (`set -a && source .env && set +a`). Stdlib only.

| Module | Station | Notes |
|---|---|---|
| `sources.py` | 1 | Per-source column maps |
| `normalize.py` | 1 | 13 clean checks; DENY drops, MODIFY repairs |
| `resolve.py` | 2 | Match cascade — one resolver, two callers |
| `screen.py` | 4 | Eligibility. Suppressed people are still written |
| `write.py` | 5 | Company first, merge-safe, blanks only unless `--overwrite` |
| `queue.py` | 6 | Campaign queue; agent picks a campaign per *segment* |
| `llm.py` | 3 | Model tail via OpenRouter. Optional by construction |
| `dispatch.py` | — | `prepare` / `execute` |
| `attio.py` | — | Only Attio client. Reuse from new tools |
| `bench_models.py` | — | Score a candidate model before switching |

**Dry-run by default.** `Attio(dry_run=True)` is the constructor default.

### dispatch

Zero agent code here. Hive routes *segments*, reads Notion at run time, returns
Instantly campaign ids. Spec: `knowledge/outreach/dispatch.md`.

```bash
python3 -m tools.ingest.dispatch prepare
python3 -m tools.ingest.dispatch execute routing.json
python3 -m tools.ingest.dispatch execute routing.json --apply
# deployed: POST /api/dispatch-prepare · POST /api/dispatch-execute · GET /api/status?job=
```

### Classification — table first, model for the tail

On the Ample Leads file: **1,992 of 1,995** titles needed no network call.

```bash
# OPENROUTER_API_KEY optional — no key leaves blanks
# OPENROUTER_MODEL is a config value; do not hard-code it
python3 -m tools.ingest.run run leads.csv --no-llm
python3 -m tools.ingest.bench_models 60
```

Niche does **not** use the cheap tier. vs 8,386 Sonnet-classified companies:
qwen3.7-flash 79%, qwen3-30b 64%, gemma-3-12b 33% — all picking one value
where two apply (`kw.com`: Franchise + Brokerage). Seniority is a five-item
list; that is what runs cheap.

### Things that will bite you again

- **Never `PUT /records?matching_attribute=`.** Clears omitted fields. Cost us
  data twice. `attio.py`: `merge()`, `append_multiselect()`, `create()`.
- **Don't trust `csv.Sniffer`.** It returned `doublequote=False` on a real
  Ample export and shredded quoted descriptions. Sniff the delimiter only.
- **LinkedIn URLs keep `www.`** Attio stores `https://www.linkedin.com/...`.
- **Cache misses, not just hits.** `dict.get(k) is None` re-queries forever.
- **Don't block screening on enrollment row status.** 10,118 rows sit `Active`
  because campaigns were paused. Block on a *running* campaign; else
  `--stale-days`.

When you add a tool, link it from `tools/README.md` and `knowledge/README.md`.
