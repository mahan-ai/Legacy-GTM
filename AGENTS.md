> **HOLD (Luka, 2026-10-25): do not run any rounds until the sales relaunch.** Sales email is being redesigned (`context/process/decisions.md`, 2026-10-25). A round now would park sales picks and mark their firms used for good. Lift this only when Luka says sales is relaunched.
>
> Exception: a test round Luka launches himself ("Luka launches round <label>"), quoted in the chat that runs it.
>
> Phase 1 live 2026-10-29: hook x magnet plumbing; rounds held until phase 2 content (Luka 2026-10-29: "Accept all, go live").

# AGENTS.md

gtm-hub is Nairon AI's shared go-to-market repo. The full guide for agents is
`CLAUDE.md` at the repo root; this file holds the rules every agent here must
follow, for tools (Cursor) that load AGENTS.md and may not load CLAUDE.md.

## Rules for every agent here

- Everything is dry-run by default; `--apply` is the only thing that writes.
- Never print or commit `.env` values or Unipile links.
- Never run `tools.ingest.fleet_order` with `--apply` (non-refundable spend).
- Dispatch runs one batch at a time, from the main session. There are two
  batch systems (Claude Code `loop-*` rounds, Cursor `cursor-*` rounds): never
  dispatch while the other one is dispatching.
- Never `git add -A`; commit only your own files.
- Sales email 1 copy (the hook line and the magnet line) comes only from
  `context/strategy/outreach-copy.yaml` plus its contract doc
  (`context/strategy/outreach-copy-contract.md`); never hand-write or
  improvise a hook or magnet line outside that sheet export.

## Batch rounds on Cursor

- Grok Bot's prompt: `context/process/workflows/batch-cursor/prompt-for-grok-round.md`.
- The round agent's procedure: `context/process/workflows/batch-cursor/AGENT-round.md`.
- One round at a time across both systems: the check is in
  `prompt-for-grok-round.md` §1 (the planner sheet's Batches tab).
- `AGENT.md` and `prompt-for-grok.md` in that folder are the superseded v1
  single-batch design: never use them for a round.

<!-- convex-ai-start -->

This project uses [Convex](https://convex.dev) as its backend.

When working on Convex code, **always read
`tools/linkedin/convex/_generated/ai/guidelines.md` first** for important guidelines on
how to correctly use Convex APIs and patterns. The file contains rules that
override what you may have learned about Convex from training data.

Convex agent skills for common tasks can be installed by running
`npx convex ai-files install`.

<!-- convex-ai-end -->
