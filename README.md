# gtm-hub

Nairon's shared **go-to-market operations** repo. The whole GTM team works here.
Agents work here. It is the home for GTM operating knowledge and for the tools
that run that operation — ingest, dispatch, sourcing, and whatever we build
next.

Lead ingest is **one tool**. It is not the product, and it is not the organising
idea of this repository.

| Start here | |
|---|---|
| **Agents** | [`AGENTS.md`](AGENTS.md) then [`docs/README.md`](docs/README.md) |
| **GTM picture** | [`docs/gtm-context.md`](docs/gtm-context.md) — ICP, TAM, CRM state, who owns what |
| **Outreach machine** | [`docs/system.md`](docs/system.md) — how a lead becomes a sent email |
| **Adding a tool** | [`tools/README.md`](tools/README.md) |

## What belongs here

**Context.** Enough for a new teammate or an agent to operate without
reconstructing GTM from Slack: who we sell to, which systems hold facts vs
decisions vs judgement, what is live, what we already measured.

**Tools.** Narrow plumbing. Each tool has a name, a boundary, and a spec. New
GTM work becomes a new tool (or a new finder in front of an existing pipe), not
another module stuffed into ingest.

**Not here.** Hive agent implementations (those live in the hive repo). Notion
as a database of ICPs (Notion stays the decision layer; we document how to read
it, we do not fork it).

## Tools

| Tool | Path | Status |
|---|---|---|
| Lead ingest + dispatch + event ingress | [`ingest/`](ingest/) | Built, deployed. Spec: [`docs/ingest-flow.md`](docs/ingest-flow.md) |
| Ingest uploader | [`web/`](web/) | Live at `gtm-ingest.vercel.app` |

More tools will land under the convention in [`tools/README.md`](tools/README.md).
Account finders, contact finders, queue refill, and the LinkedIn VIP lane are
already designed; they are the next tools, not ingest features.

### Ingest (the first tool)

Turns a scraper CSV into reviewed, deduplicated, enriched Attio records, then
stages eligible people on the Campaign queue. Dry-run by default.

```bash
python3 -m ingest.run inspect leads.csv
python3 -m ingest.run run     leads.csv          # dry run
python3 -m ingest.run run     leads.csv --apply  # the only command that writes
python3 -m ingest.test_ingest                    # offline tests
```

Needs `ATTIO_API_KEY`. Full commands and traps: [`CLAUDE.md`](CLAUDE.md).

## The four systems

Attio holds **facts**. Notion holds **decisions**. Hive holds **judgement**.
This repo holds **plumbing** and the **operating manual**. Targeting opinions
do not get compiled into code. See [`docs/gtm-context.md`](docs/gtm-context.md).

## Stack

Application work (when a UI grows beyond a single-tool uploader):

- Frontend: TanStack Start · UI: shadcn only · Backend: Convex · Auth: Better Auth (`@convex-dev/better-auth`)

Deployables:

- **Microservices on AWS, frontends on Vercel.** Not Railway / Fly / Render.

Bulk ingest stays a CLI run on demand. The ingest API (dispatch, webhooks,
uploader jobs) is Lambda `gtm-ingest` behind Vercel.

## Knowledge

Everything in [`docs/`](docs/README.md) is GTM context for humans and agents.
Session logs and bake-offs are evidence; `gtm-context.md` and `status.md` are
the current picture.
