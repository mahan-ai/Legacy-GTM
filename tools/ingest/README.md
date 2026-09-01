# ingest

One GTM tool: scraper CSV → cleaned, matched, enriched Attio records →
Campaign queue. Dispatch drains the queue; webhooks write events back.

This is not the GTM app. Repo orientation: [`../../AGENTS.md`](../../AGENTS.md).
Spec: [`../../knowledge/outreach/ingest.md`](../../knowledge/outreach/ingest.md).

```bash
# from repo root
python3 -m tools.ingest.run inspect leads.csv
python3 -m tools.ingest.run clean   leads.csv
python3 -m tools.ingest.run match   leads.csv    # Attio, read-only
python3 -m tools.ingest.run run     leads.csv    # dry run
python3 -m tools.ingest.run run     leads.csv --apply
python3 -m tools.ingest.test_ingest
python3 -m tools.ingest.dispatch prepare
python3 -m tools.ingest.dispatch execute routing.json          # dry run
python3 -m tools.ingest.dispatch execute routing.json --apply
```

Needs `ATTIO_API_KEY`. OpenRouter is optional (classification tail).
Everything is dry-run until `--apply`.

| Path | What |
|---|---|
| `*.py` | Pipeline (stdlib only) |
| `web/` | Password-gated uploader. Vercel root for this UI. |
| `deploy/` | Lambda package + deploy script |

Module map and Attio traps: [`../../CLAUDE.md`](../../CLAUDE.md).
