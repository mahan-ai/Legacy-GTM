# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## What this repo is

gtm-hub is **Nairon AI's shared go-to-market operations repo** — used by everyone
at the company, human and agent. It has exactly two jobs, and the two top-level
directories are those jobs:

1. **`context/` — the GTM brain.** Everything needed to understand how Nairon
   runs go-to-market: the system architecture, the strategy, the research and
   its evidence, the history, and call intel. An agent landing cold reads
   `context/README.md` and knows where it is.
2. **`tools/` — the GTM toolbox.** One self-contained directory per tool —
   code, docs, deploy scripts, and a tool-local CLAUDE.md together. The
   inventory lives in `tools/README.md`. The ingest pipeline is the *first*
   tool, not the center of the repo; more tools get added alongside it.

## Start here: by what you came to do

| You came to… | Read first | Then, only if needed |
|---|---|---|
| Run outbound batches (accounts → dispatched) | `context/process/batch-runbook.md` | `context/history/outbound-kpis.md` |
| Check how we're doing | `python3 -m tools.planner.daily_review` | `context/history/status.md`, latest `context/history/audit-*.md` |
| Change ingest, bank, dispatch, webhooks | `tools/ingest/CLAUDE.md` | `tools/ingest/docs/` |
| Change the finder or the email waterfall | `tools/finder/CLAUDE.md` | `tools/finder/docs/` |
| Change the planner, the sheet, routing | `tools/planner/CLAUDE.md` | `context/process/04-decision-layer.md`, `16-research-driven-allocation.md` |
| Research, hooks, openers | `tools/research/CLAUDE.md` + skills `outreach-hooks`, `human-copy` | `context/strategy/outreach-copy-principles.md` |
| Campaign copy (email or LinkedIn) | skills `human-copy`, `google-docs-crm` | `context/strategy/campaign-copy-2026-10.md`, `linkedin-copy-2026-10.md` |
| Replies, chase, booking (fast reply) | `tools/ingest/docs/fast-reply.md` | `context/reply-agent/` (voice, playbooks) |
| LinkedIn engine (seats, sends, kill switch) | `tools/linkedin/CLAUDE.md` | `tools/linkedin/convex/_generated/ai/guidelines.md` before any Convex code |
| Mailboxes, deliverability | skill `deliverability-report` | `context/history/deliverability/` |
| Strategy, ICP, Luka's rulings | `context/process/decisions.md` | `context/strategy/`, `context/system.md` |
| Hunt bugs | latest `context/history/bug-sweep-*.md` and `audit-*.md` | the tool's `runs/` reports |
| Design something new | `context/system.md` + `context/flowcharts.html` (skill `flowchart`) | |
| Find or file a Riverwell document (agreement, template, brand) | `tools/riverwell/docs/company-drive.md` | MCP `drive-luka-riverwell` |

After a gap: `context/history/status.md`, then `context/system.md`, then
`context/history/timeline.md`. Full shelf map: `context/README.md`.

## Rules for every agent here

- Everything is dry-run by default; `--apply` is the only thing that writes.
- Never print or commit `.env` values or Unipile links.
- Never run `tools.ingest.fleet_order` with `--apply` (non-refundable spend).
- Dispatch runs one batch at a time, from the main session.
- A tool's CLAUDE.md holds only commands, the module map, hard rules and live
  gotchas. Specs go in `tools/<tool>/docs/`, dated history in
  `context/history/` (2026-10-10 trim: `context/process/claude-md-trim/`).

## Ground rules

- **Adding a tool** = one `tools/<name>/` directory with its own CLAUDE.md,
  plus one row in `tools/README.md`. Nothing else moves.
- **Context lives in `context/`, not in tool directories.** A tool's own docs
  cover only that tool's spec and contracts.
- **Diagrams before code.** Design is verified visually before anything is
  built — `context/flowcharts.html`, maintained via the `flowchart` skill.
  Serve with `python3 -m http.server 8787 --directory context` for hot reload.
- **Hive-side work is out of scope** in gtm-hub sessions (Luka, 2026-08-12).
  The handoff spec is `tools/ingest/docs/hive-gtm-hub-spec.md`.

## The tools

| Tool | What it is | Runs as |
|---|---|---|
| `tools/finder/` | Finds people at an account, the email waterfall, LinkedIn presence | CLI |
| `tools/ingest/` | Banks people into Attio; queue, dispatch, webhooks, fast reply, mailbox fleet | CLI + the `gtm-ingest` and `gtm-reply-agent` Lambdas |
| `tools/planner/` | Daily demand → picks → routing; E write-back, daily review | CLI |
| `tools/research/` | Listings, hooks, openers (prompt files; the model runs in a subagent) | CLI |
| `tools/linkedin/` | Our LinkedIn sequencer on Unipile | Convex (dev `fine-ladybug-452`) |
| `tools/web-uploader/` | Browser UI for uploading lead CSVs and watching runs | Vercel |

Each tool's CLAUDE.md has its commands, module map, hard rules and gotchas —
read it before touching that tool.

## Standard stack for new tools

Confirmed by Luka, applied as tools get built:

- **Frontend:** TanStack Start (+ TanStack Router/Query) · **UI:** shadcn, exclusively
- **Backend:** Convex · **Auth:** Better Auth via `@convex-dev/better-auth`
- **Deploys:** microservices on AWS, frontends on Vercel (standing preference,
  2026-08-05). Don't reach for Railway/Fly/Render.

<!-- convex-ai-start -->

This project uses [Convex](https://convex.dev) as its backend.

When working on Convex code, **always read
`tools/linkedin/convex/_generated/ai/guidelines.md` first** for important guidelines on
how to correctly use Convex APIs and patterns. The file contains rules that
override what you may have learned about Convex from training data.

Convex agent skills for common tasks can be installed by running
`npx convex ai-files install`.

<!-- convex-ai-end -->
