# 09 · Operating the loop as an agent

The operator of this system is a Claude Code session running a swarm of
subagents (Sonnet and Opus) through dynamic workflows. Nothing here assumes a
human at a terminal. A human sets the day's KPI in the planner sheet and gives
the go; the agent runs the day.

## What the agent must know before touching anything

1. `tools/CLAUDE.md` — the ledger law. Every tool is a ledger; every stop has a
   reason; a report that does not balance is a finding, not noise.
2. `context/process/decisions.md` — overrides older text. Today's hard rules:
   batches of 25 accounts, no more; keep running batches until every lane's
   E reaches its P; dry run is the default; `--apply` only where the day's go
   is recorded in `loop-ledger.md`.
3. `context/process/loop-ledger.md` — the memory outside any session. Read the
   State table first; append an entry after every step. Ledger and git win
   over anything remembered.
4. `context/process/08-whole-loop-run.md` — the chain, step by step, and the
   funnel table shape.

## The day, as the agent runs it

Launch `context/process/workflows/daily-loop.js` with the Workflow tool:

    args: { repo: <abs path>, date: <YYYY-MM-DD>, apply: <true only with a
            recorded go>, max_batches: 20, label: <short label> }

Before any LinkedIn push: `python3 -m tools.ingest.cutover --channel linkedin`
must show the LinkedIn rows ok (the planner's LinkedIn block and the go). It
is a read-only check the agent runs itself, on top of `daily-loop.js`'s own
steps, not something the workflow enforces for you. LinkedIn sends only
through the LinkedIn engine (Unipile + Convex, `tools/linkedin/`, provider
`unipile`); its seats and pacing are the engine's own
(`12-linkedin-engine-prd.md` §2.3 and §4). `fleet seats` was HeyReach-only
and went with it (HeyReach retired 2026-09-24, decisions.md 2026-09-24 17:26).

Per batch it does, through the tools' CLIs and nothing else:

| Step | Command (each is a ledger with a run report) | Model work |
|---|---|---|
| Sweep (step 0, once per day) | `python3 -m tools.ingest.sweep_completed --apply` | none |
| Plan 25 | `python3 -m tools.planner plan --accounts 25 --label loop-<label>-b<n>` | none |
| Refill if short | `python3 -m tools.finder run --account <domain> --apply` on the plan's refill list (≤25, 6 in parallel), concat CSVs, `python3 -m tools.ingest.run run <csv> --source finder --no-llm --apply`, plan again | none |
| Plan, apply | same plan with `--apply` (derived slices, hook stamps) | none |
| Hooks | `python3 -m tools.research prepare identify --from <research.json>` → subagents write responses → `ingest identify` → `prepare write` → subagents → `ingest write` → `prepare judge` → Opus subagents → `ingest judge` → `stamp --apply` (defaults carry the Exa spend cut: 3 results/3 searches per person, auto-downshifting to 2/2 once the run's average cost per person tops $0.20 after the first 5 people) | Sonnet writes, Opus judges, one subagent per prompt file |
| Dispatch | `python3 -m tools.ingest.dispatch execute <routing.json> --apply --planner-run <id>` (pre-flight inside; hook-lane leads are held by `gate:hook_not_approved` until stamped) | none |
| Dispatch, pilot cap | add `--max-push <N>` to bound this run's push stage to the first N routable people (`dispatch:pilot_cap`); everyone else stays queued for the next run (decisions.md 2026-09-16 "Pilot plan") | none |
| KPI | read P and E per lane from the sheet; stop when every live lane has E ≥ P, when two batches routed nobody, or when a report does not balance | none |

`python3 -m tools.planner loop` is the in-process driver for the deterministic
part of the same loop (plan → refill → dispatch → KPI); the workflow wraps it
because the hook step needs subagents.

## Guardrails the agent enforces on itself

- Batch size is 25. The CLIs refuse more; do not work around them.
- Never activate a campaign, never delete in the sending provider, never push
  a lead past a pre-flight failure. A gate stop is the system working.
- Any campaign edit pauses it on the sending provider (rename included);
  after an edit check status and re-activate only with a go.
- Instantly is history: no write of any kind goes there again
  (`decisions.md`, rule 12). Live sends run on Smartlead —
  `context/process/10-smartlead-migration.md`.
- LinkedIn campaigns are never activated on the email provider. A
  `needs_activation` entry with no channel (and no channel resolvable from
  the batch's own routing file either) is held, never guessed — activating
  a campaign on the wrong provider is unrecoverable.
- LinkedIn's go is recorded as two rows in `loop-ledger.md`, canonical
  format, one for the pilot and one for the day's quota:

      | <date> | linkedin go recorded | pilot, 10 connection requests, Unipile engine | Luka |
      | <date> | linkedin go recorded | day's quota, <N> connection requests, Unipile engine | Luka |

  Two gos, two rows — the pilot's go never covers the rest of the day.
- Vendor spend is reported per run; soft cap $0.10 per dispatched person.
- Secrets come from `.env` and are never printed. Reports live under
  `tools/<tool>/runs/` and are committed; nothing lives in a scratchpad.
- Every batch ends with one ledger entry: numbers, report paths, commit hash.

## What "the e2e test passed" means for the agent

One full day run, dry or live, where every run report under `tools/*/runs/`
dated that day balances, every batch produced its routing and dispatch
reports, hook-lane leads were held until approved and released after, the
funnel table in `08-whole-loop-run.md` is filled from the reports, and the
KPI stop fired for the right reason (met, supply exhausted, or max batches),
recorded in the ledger.

## Handing back to the human

Post one message: the funnel table, spend, the KPI table (E/P per lane), what
stopped the loop, and anything that needs a decision. Then stop.
