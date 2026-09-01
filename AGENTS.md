# AGENTS.md — how to work in gtm-hub

Read this first. Then `docs/README.md`. Then `docs/gtm-context.md` if you need
the market, ICP, and CRM picture. Do **not** start from `ingest/` — that is one
tool, not the repo.

## What this repo is

**gtm-hub is Nairon's shared go-to-market operations repo.** Everyone on GTM
works here. Agents work here. It holds:

1. **Context** — how GTM actually operates: who we sell to, which systems own
   what, what is live, what we already measured and must not re-derive.
2. **Tools** — small, named pieces of plumbing that move data or enforce
   safety. Ingest is the first. More will be added as siblings, not as
   extensions of ingest.

This is **not** an ingest-centric product. A lead CSV pipeline happening to be
the first code in the tree does not make it the centre of GTM.

## What this repo is not

- **Not the agent runtime.** Hive holds judgement and agent code. Zero agent
  implementations live here. This repo exposes tools a Hive agent *calls*.
- **Not the decision layer.** Notion holds ICPs, campaigns, and copy. Do not
  compile targeting rules into code.
- **Not the CRM.** Attio holds facts — who exists, what we know, what we have
  done. Read and write facts; never store a conclusion that will change when
  strategy changes.

## The four systems (memorize this)

| System | Owns | Changes |
|---|---|---|
| **Attio** | facts | constantly |
| **Notion** | decisions (ICP, campaigns, required variables) | weekly, by hand |
| **Hive** | judgement (which segment → which campaign) | per run |
| **this repo** | plumbing and GTM operating knowledge | when we add a tool or learn something durable |

Code in this repo enforces only **law and physics**: opt-out, cooling-off, an
open channel, an open enrollment. It never decides that a 900-person company is
out of scope.

## How to orient

| If you need… | Open |
|---|---|
| What this company sells into, TAM, roles, current bottleneck | `docs/gtm-context.md` |
| Map of every doc, by job | `docs/README.md` |
| How the outreach machine works end to end | `docs/system.md` |
| Current live vs designed vs unbuilt | `docs/status.md` |
| The ingest *tool* (CLI, stations, traps) | `ingest/` + `docs/ingest-flow.md` |
| How to add the next tool | `tools/README.md` |
| Stack, deploy, coding conventions | `CLAUDE.md` |
| Notion KB conventions (hubs, page types) | `Notion.md` |

Historical session logs and bake-offs are evidence, not the operating manual.
Prefer `docs/gtm-context.md` and `docs/status.md` over reconstructing state from
`docs/session-log-*.md`.

## Tools that live here today

| Tool | Path | What it does |
|---|---|---|
| **ingest** | `ingest/` | CSV → clean → match Attio → enrich → screen → write → campaign queue. Dispatch and webhook ingress live beside it today. |
| **ingest UI** | `web/` | Password-gated uploader for the ingest tool. Not the GTM homepage. |

Deployables for ingest: Lambda `gtm-ingest`, Vercel `gtm-ingest.vercel.app`.
See `docs/system.md` §10.

When you add a tool, follow `tools/README.md`. Do not fold new GTM work into
`ingest/` just because that package already exists.

## Hard rules (all tools)

1. **Facts in Attio, decisions in Notion, judgement in Hive.** If you are about
   to store a conclusion (`size_band`, “in ICP”), store the input instead
   (`employee_range`).
2. **Dry-run by default.** A caller who forgets `--apply` (or equivalent) must
   get a no-op, never a production mutation.
3. **Never `PUT /records?matching_attribute=` in Attio.** It clears omitted
   fields. Use `ingest/attio.py`’s named methods: `merge()`,
   `append_multiselect()`, `create()`.
4. **Match before create.** Domain is not a unique key. People have two emails.
5. **A bounce blocks the channel, not the person.** Dead inbox ≠ `do_not_contact`.
6. **LinkedIn URLs keep `www.`** — Attio stores `https://www.linkedin.com/...`.
7. **Do not deploy, `--apply`, or push to Instantly/HeyReach** unless a human
   explicitly asked. Prefer dry-run.

## Secrets

Loaded into agent environments; never commit `.env`. Typical names:

`ATTIO_API_KEY` · `INSTANTLY_API_KEY` · `HEYREACH_API_KEY` · `NOTION_API_KEY` ·
`OPENROUTER_API_KEY` · `APP_PASSWORD` · `WEBHOOK_SECRET`

AWS credentials for the ingest Lambda/S3 path are **not** always present in
Cloud Agent environments. The CLI dry-run against Attio does not need them.

## Tests

```bash
python3 -m ingest.test_ingest    # offline ingest regressions; no network
```

There is no Playwright suite. A live ingest e2e hits production Attio — dry-run
only unless asked to apply.
