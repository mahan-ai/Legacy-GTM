# AGENTS.md — how to work in gtm-hub

Read this first. Then `knowledge/README.md`, then `knowledge/context.md`.
Code lives under `tools/`. Do not start from ingest.

## What this repo is

**gtm-hub is Nairon's shared go-to-market operations repo.** The whole GTM
team works here. Agents work here.

```
knowledge/     GTM brain — who we sell to, how work flows, what we measured
tools/         plumbing — each subdirectory is one tool
prototypes/    experiments, not product
```

Ingest is `tools/ingest/`. It is one tool. It is not the organising idea of
this tree.

## What this repo is not

- **Not the agent runtime.** Hive holds judgement. Zero agent implementations
  live here; this repo exposes tools a Hive agent *calls*.
- **Not the decision layer.** Notion holds ICPs, campaigns, and copy.
- **Not the CRM.** Attio holds facts.

## The four systems

| System | Owns |
|---|---|
| **Attio** | facts |
| **Notion** | decisions (ICP, campaigns, required variables) |
| **Hive** | judgement (which segment → which campaign) |
| **this repo** | operating knowledge + plumbing |

Code enforces only law and physics: opt-out, cooling-off, open channel, open
enrollment. It never compiles “in ICP” into a field.

## How to orient

| If you need… | Open |
|---|---|
| Market, ICP, TAM, bottleneck | `knowledge/context.md` |
| Map of all knowledge | `knowledge/README.md` |
| Outreach machine, end to end | `knowledge/systems.md` |
| Live vs designed vs unbuilt | `knowledge/status.md` |
| The 29 roles we source | `knowledge/sourcing/target-roles.md` |
| Ingest tool | `tools/ingest/` + `knowledge/outreach/ingest.md` |
| How to add a tool | `tools/README.md` |
| Notion KB conventions | `knowledge/conventions/notion.md` |

History (`knowledge/history/`) is evidence. Do not reconstruct current state
from session logs.

## Tools

| Tool | Path | What it does |
|---|---|---|
| **ingest** | `tools/ingest/` | CSV → Attio → campaign queue; dispatch; webhook ingress. UI in `tools/ingest/web/`. |

```bash
python3 -m tools.ingest.run inspect leads.csv
python3 -m tools.ingest.run run leads.csv          # dry run
python3 -m tools.ingest.test_ingest
```

When you add a tool, it is a new directory under `tools/`. Do not fold new GTM
work into `tools/ingest/` because that package already exists.

## Hard rules (all tools)

1. Facts in Attio, decisions in Notion, judgement in Hive.
2. Dry-run by default. Forgetting `--apply` must be a no-op.
3. Never `PUT /records?matching_attribute=` in Attio. Use `tools/ingest/attio.py`:
   `merge()`, `append_multiselect()`, `create()`.
4. Match before create.
5. A bounce blocks the channel, not the person.
6. LinkedIn URLs keep `www.`.
7. Do not `--apply`, deploy, or push to Instantly/HeyReach unless a human asked.

## Secrets

Typical names (never commit `.env`):

`ATTIO_API_KEY` · `INSTANTLY_API_KEY` · `HEYREACH_API_KEY` · `NOTION_API_KEY` ·
`OPENROUTER_API_KEY` · `APP_PASSWORD` · `WEBHOOK_SECRET`

AWS credentials for the ingest Lambda/S3 path are not always in Cloud Agent
environments. CLI dry-run against Attio does not need them.
