# CLAUDE.md trim (proposed and applied 2026-10-10)

**Ask (Luka):** cut the CLAUDE.md files hard, down to what matters most, and
add an index of other documents organised by what the coding agent is there
to do.

**Status: applied 2026-10-10, Luka approved.** Every line of every original
file is still in the repo, word for word: either in the new CLAUDE.md or in
the doc it moved to. A coverage script checked every content line.

| File | Before | After | Coverage |
|---|---|---|---|
| `tools/ingest/CLAUDE.md` | 4,414 lines · ~78k tok | 356 · ~8.6k | 4,041/4,041 |
| `tools/finder/CLAUDE.md` | 1,090 · ~19k | 93 · ~1.9k | 957/957 |
| `tools/planner/CLAUDE.md` | 881 · ~15k | 136 · ~2k | 806/806 |
| `tools/linkedin/CLAUDE.md` | 947 · ~15k | 101 · ~1.5k | 770/770 |
| `tools/research/CLAUDE.md` | 380 · ~6k | 109 · ~1.4k | 321/321 |
| **Total** | **7,712 · ~134k** | **795 · ~15k** | **−89%** |

The root CLAUDE.md now opens with the "start here by goal" index below.

**Where the moved text went:**
- Each tool's `docs/` folder.
- `context/history/<tool>-build-history.md`.
- Each new CLAUDE.md ends with a Docs table.

The per-file analyses next to this file are the original proposals.

## Why

- Claude Code loads a folder's CLAUDE.md into **every agent that touches that
  folder**, on every turn. The tool files hold about 134k tokens. Most of it
  is dated build history and "fixed on 2026-09-15" stories, not rules.
- **Token cost (measured, 10-08 → 10-10):**
  - The files were re-read 221M times out of 4.13B cache-read tokens. That
    is 5.4%.
  - `tools/ingest/CLAUDE.md` alone is 83% of that: 78k tokens, loaded on
    2,329 agent calls.
  - This is real money, but not the main reason to trim.
- **The main reason is focus.** A live rule such as "never `--apply`
  fleet_order: real money, non-refundable" sits in the same 4,414-line
  file as five passes of WP12 review fixes. An agent reading 78k tokens of
  history finds the rule late or not at all.
- **The root CLAUDE.md is stale.** Its tools table lists 2 tools; there
  are 6.

## The rule for what stays in a CLAUDE.md

Keep only what an agent about to run or change this tool **must** know and
can't quickly get from the code:

- commands
- a one-line-per-module map
- hard rules: the ones that lose leads, money or data if broken
- live gotchas: vendor quirks that fail silently

Everything else moves out:

- Specs and design → `tools/<tool>/docs/`.
- Dated narrative and incident numbers → `context/history/`.
- A fixed bug that a named test now guards → deleted. The test is the
  record.

## Per file

| File | Now | Proposed | Biggest moves |
|---|---|---|---|
| `tools/ingest/CLAUDE.md` | 4,414 lines · ~78k tok | ~245 lines · ~5k tok | fast reply (870 lines) → `docs/fast-reply.md`; people bank → `docs/people-bank.md`; approval gate → `docs/review-approval.md`; Instantly gotchas → `docs/instantly-legacy.md`; review-fix post-mortems → `context/history/ingest-bugfix-log.md` |
| `tools/finder/CLAUDE.md` | 1,090 · ~19k | ~75 · ~1.4k | outputs, presence, email waterfall, legacy run path → `docs/`; all six "fixed" stories have named regression tests |
| `tools/planner/CLAUDE.md` | 881 · ~15k | ~110 · ~1.9k | allocation and channel-split design → `docs/`; "live evidence" blocks → history; the writeback `went_ids` story → `docs/writeback-went-ids.md` |
| `tools/linkedin/CLAUDE.md` | 947 · ~15k | ~105 · ~1.7k | WPU11 deploy log (300 lines) → history; seat onboarding → `docs/seat-onboarding-runbook.md`; Unipile v1 routes → `docs/unipile-v1-api-notes.md` |
| `tools/research/CLAUDE.md` | 380 · ~6k | ~85 · ~1.3k | flag mechanics and incident write-ups → `docs/` |
| **Total** | **7,712 · ~134k** | **~620 · ~12k** | **−91%** |

**Nothing is deleted except fixed bugs that a test now guards.** Everything
else moves to a doc the CLAUDE.md links to, so an agent that needs it still
finds it.

## The new root CLAUDE.md: "start here by goal"

Proposed replacement for "Reading order" and "The tools today". The rest
of the root file stays as it is.

```markdown
## Start here: by what you came to do

| You came to… | Read first | Then, only if needed |
|---|---|---|
| Run outbound batches (accounts → dispatched) | `context/process/batch-runbook.md` | `context/history/outbound-kpis.md` |
| Check how we're doing | `python3 -m tools.planner.daily_review` | `context/history/status.md`, `outbound-kpis.md` |
| Change ingest, bank, dispatch, webhooks | `tools/ingest/CLAUDE.md` | `tools/ingest/docs/` (ingest-flow, people-bank, review-approval) |
| Change the finder or the email waterfall | `tools/finder/CLAUDE.md` | `tools/finder/docs/`, `context/research/email-waterfall-providers-2026-09.md` |
| Change the planner, the sheet, routing | `tools/planner/CLAUDE.md` | `context/process/04-decision-layer.md`, `16-research-driven-allocation.md` |
| Research, hooks, openers | `tools/research/CLAUDE.md` + skills `outreach-hooks`, `human-copy` | `context/strategy/outreach-copy-principles.md` |
| Campaign copy (email or LinkedIn) | skills `human-copy`, `google-docs-crm` | `context/strategy/campaign-copy-2026-10.md`, `linkedin-copy-2026-10.md` |
| Replies, chase, booking (fast reply) | `tools/ingest/docs/fast-reply.md` | `context/reply-agent/` (voice, playbooks) |
| LinkedIn engine (seats, sends, kill switch) | `tools/linkedin/CLAUDE.md` | `tools/linkedin/convex/_generated/ai/guidelines.md` before any Convex code |
| Mailboxes, deliverability | skill `deliverability-report` | `context/history/deliverability/` |
| Strategy, ICP, Luka's rulings | `context/process/decisions.md` | `context/strategy/`, `context/system.md` |
| Hunt bugs | latest `context/history/bug-sweep-*.md` | the tool's `runs/` reports |
| Design something new | `context/system.md` + `context/flowcharts.html` (skill `flowchart`) | |

## Rules for every agent here

- Everything is dry-run by default; `--apply` is the only thing that writes.
- Never print or commit `.env` values or Unipile links.
- Never run `tools.ingest.fleet_order` with `--apply` (non-refundable spend).
- Dispatch runs one batch at a time, from the main session.
- Hive-side work is out of scope (spec: `tools/ingest/docs/hive-gtm-hub-spec.md`).

## The tools

| Tool | What it is |
|---|---|
| `tools/finder/` | finds people at an account, the email waterfall, presence |
| `tools/ingest/` | banks people into Attio; queue, dispatch, webhooks, fast reply, fleet |
| `tools/planner/` | daily demand → picks → routing; E write-back, daily review |
| `tools/research/` | listings, hooks, openers (prompt files; model runs in a subagent) |
| `tools/linkedin/` | our LinkedIn sequencer (Convex + Unipile) |
| `tools/web-uploader/` | browser UI for lead CSV uploads (Vercel) |
```

## The riskiest cuts, and the calls made

1. **Smartlead quirks:**
   - The schedule's read and write endpoints use different field names.
   - BCC is the intersection of the senders' BCCs, not their union.
   - The delay inversion lives in one place only.

   **Kept** in ingest's CLAUDE.md. Each one has caused a real incident.
2. **`screen` flags, `queue` stops.** **Kept** as a rule. It is
   counterintuitive, and getting it wrong double-counts rows.
3. **Fleet-order "never `--apply`".** **Kept**, as its own flagged paragraph
   and in the root rules.
4. **Instantly gotchas.** **Moved, not deleted.** `InstantlyProvider` is
   still the rollback path.
5. **Finder catch-all Error vs Unknown.** No test pins this distinction.
   **Keep 2–3 lines**, not one.
6. **LinkedIn providerId and step-delay fixes.** One line each stays. The
   full mechanism moves to `docs/known-fixes.md`, named in the file so the
   next agent reads it before touching `send.ts` or `sequence.ts`.

## How to apply (if Luka says go)

- One session, about 1–2 hours.
- One agent per file, in parallel. Each:
  - moves its sections verbatim into the named docs
  - replaces its CLAUDE.md with the proposed text
  - greps that every hard rule in the old file appears in the new file or
    in a linked doc
  - runs the tool's tests (docs only, so they should be unchanged)
- Then swap in the root index.
- Commit file by file, so any one file can be reverted alone.
