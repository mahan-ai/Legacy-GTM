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

## Reading order for context

1. `context/history/status.md` — verified current state and resume order
2. `context/system.md` — the end-to-end architecture and the seven invariants
3. `context/history/timeline.md` — the complete record of everything so far

Full shelf map: `context/README.md`.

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

## The tools today

| Tool | What it is | Runs as |
|---|---|---|
| `tools/ingest/` | Lead ingest pipeline + campaign dispatch + event ingress | CLI on demand + the `gtm-ingest` Lambda |
| `tools/web-uploader/` | Browser UI for uploading lead CSVs and watching runs | Vercel |

Each tool's CLAUDE.md has its commands, module map, and hard-won gotchas —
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
