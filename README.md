# gtm-hub

Nairon's shared **go-to-market operations** repo. Everyone on GTM works here.
Agents work here.

```
knowledge/     who we sell to, how GTM runs, what we already measured
tools/         one directory per tool — ingest is the first, more will land here
prototypes/    experiments
```

Lead ingest is **one tool** (`tools/ingest/`). It is not the product.

| Start here | |
|---|---|
| **Agents** | [`AGENTS.md`](AGENTS.md) → [`knowledge/README.md`](knowledge/README.md) |
| **GTM picture** | [`knowledge/context.md`](knowledge/context.md) |
| **Outreach machine** | [`knowledge/systems.md`](knowledge/systems.md) |
| **Adding a tool** | [`tools/README.md`](tools/README.md) |

## What belongs here

**Knowledge.** Enough for a new teammate or an agent to operate without
reconstructing GTM from Slack.

**Tools.** Narrow plumbing. Each tool has a name, a boundary, and a spec.

**Not here.** Hive agent code. Notion as a database of ICPs (we document how
to read it; we do not fork it).

## Tools

| Tool | Path | Status |
|---|---|---|
| Lead ingest + dispatch + event ingress | [`tools/ingest/`](tools/ingest/) | Built, deployed. Spec: [`knowledge/outreach/ingest.md`](knowledge/outreach/ingest.md) |

Account finders, contact finders, queue refill, and the LinkedIn VIP lane are
designed. They become new directories under `tools/`, not ingest features.

```bash
python3 -m tools.ingest.run inspect leads.csv
python3 -m tools.ingest.run run     leads.csv          # dry run
python3 -m tools.ingest.run run     leads.csv --apply  # writes
python3 -m tools.ingest.test_ingest
```

Needs `ATTIO_API_KEY`. Traps and module map: [`CLAUDE.md`](CLAUDE.md).

## The four systems

Attio holds **facts**. Notion holds **decisions**. Hive holds **judgement**.
This repo holds **knowledge and plumbing**. Targeting opinions do not get
compiled into code. See [`knowledge/context.md`](knowledge/context.md).

## Stack

When a UI grows beyond a single-tool uploader:

- Frontend: TanStack Start · UI: shadcn only · Backend: Convex · Auth: Better Auth

Deployables: **microservices on AWS, frontends on Vercel.**

The ingest CLI stays on-demand. The ingest API runs as Lambda `gtm-ingest`
behind Vercel. Uploader root: `tools/ingest/web`.
