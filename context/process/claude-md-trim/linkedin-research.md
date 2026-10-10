# tools/linkedin/CLAUDE.md

**Current: 947 lines, ~15k tokens. Proposed: ~105 lines, ~1,700 tokens (~11%).**

## Section table

| Lines | ~Lines | Section | Category | Reason |
|---|---|---|---|---|
| 1-2 | 2 | Title | KEEP | One-line purpose |
| 3-43 | 41 | "Two live bugs fixed 2026-10-09" (providerId resolution, m-step delay direction) | CONDENSE + MOVE-docs | Mechanism is genuinely load-bearing for anyone touching `send.ts`/`sequence.ts`, but the walk-through is a fixed-bug narrative → one gotcha line + full detail to `docs/known-fixes.md` |
| 44-120 | 77 | "Two real seats" intro, governor limits, proxy/premium rules, Slack pings | CONDENSE | Real invariants (caps, proxy check, premium gate) buried in dated status prose ("Done 2026-10-08 night...") → extract invariants, drop status narrative (MOVE-history) |
| 122-331 | 210 | Steps 1-5b: connect/verify/deploy/register seat, create 12 campaigns | MOVE-docs | One-time onboarding runbook with dated "DONE 2026-10-08" tables and specific seat ids/handles. Reusable procedure → `docs/seat-onboarding-runbook.md`; dated completion record → `context/history/` |
| 332-371 | 40 | Steps 6, 6b: set daily invites, change proxy country | CONDENSE | The two commands + the "when it bites" timing rule are live operational knowledge → keep as Commands + one gotcha; drop surrounding narrative |
| 372-423 | 52 | Step 7: go/no-go checklist | MOVE-docs | One-time launch checklist, already executed → `docs/seat-onboarding-runbook.md` |
| 424-447 | 24 | After a halt; "Not used for these seats" | CONDENSE | "Lower the number before releasing, no ramp anymore" is a real operational rule → one-liner; the rest (which seat ids no longer exist) is historical cleanup → MOVE-history |
| 448-748 | 301 | WPU11 deploy log: Q19/Q20 probes, env-removal proof, webhook proof, backup proof, 4 "review-fixes" passes | MOVE-history / DELETE | Pure dated build narrative with measured numbers and bug-fix stories, fully superseded; evidence already lives in `runs/*.json` and git log. Biggest single cut in the file. |
| 749-759 | 11 | Layout | KEEP | Where code lives, how to run commands, dev vs prod deployment — can't be quickly derived |
| 760-766 | 7 | Rules | KEEP | Dry-run default, secrets location, Slack-via-app-not-webhook — hard invariants |
| 767-786 | 20 | Commands | KEEP | Exactly the command reference the task asks to preserve |
| 788-859 | 72 | Seat onboarding (WPU17): registerSeat/rebindCampaigns/removeSyntheticSeat for a throwaway seat | MOVE-docs | Explicitly marked "Superseded on 2026-10-08" in its own text; still-live code paths worth keeping as reference → `docs/seat-onboarding-runbook.md`, not daily-driver CLAUDE.md |
| 861-869 | 9 | Module map | KEEP (condense) | Already near the target shape; trim prose per row to one line |
| 871-921 | 51 | Live contract facts (Unipile v1 route table, pagination envelope, DSN quirks) | MOVE-docs | Reusable API reference, not narrative, but too detailed for a loaded-every-turn file → `docs/unipile-v1-api-notes.md`; keep 3 highest-risk lines (v1-not-v2, DSN scheme, pagination shape) in Gotchas |
| 922-947 | 26 | Gotchas | KEEP | Exactly the "hard invariants / live gotchas" category the task wants to keep |

Spot-checked: `convex/livefix.test.ts`, `ops.test.ts` (asserts `"ops"` never in `crons.ts`), `test_deploy.sh` exist and encode what the narrative sections describe — safe to point to rather than narrate.

## Proposed skeleton

```markdown
# tools/linkedin — Nairon's LinkedIn engine on Unipile (Convex runtime)

Convex functions live in `convex/` (repo `convex.json` points `functions` here).
Run every `npx convex …` command from the repo root. Dev deployment:
`fine-ladybug-452`. Production is reached only via `CONVEX_DEPLOY_KEY` in
`.env` — never run a bare `npx convex deploy` here (dev push is
`npx convex dev --once`).

Before any Convex work: read `convex/_generated/ai/guidelines.md` first.

Seat onboarding runbook, Unipile v1 API reference, and past bugfix write-ups:
`tools/linkedin/docs/`. Dated build/operational history: `context/history/`.

## Hard invariants

- Dry run is the default; no LinkedIn action happens without the governor's
  decision record. `control:setDryRun` flips it; `control:pause` stops every
  write on every seat (reads continue) — the kill switch.
- Governor caps per seat: 16 invites/day, 80/week (minus 8/week human
  reserve), 25 messages/day, 30 profile views/day, a 90s send gap. Any halt
  (checkpoint, 429/422, status flip, accept rate <15%) requires
  `control:release` with a named human — there is no ramp-back.
- Every control verb's `by` must name a real human; `agent`/`engine`/
  `swarm`/`system`/empty are refused.
- A seat's proxy country is checked hourly; a mismatch auto-pauses that
  seat's sending and pages #alerts. Never register a seat on a proxy outside
  its expected country.
- A `note` campaign order is refused on a seat without Premium.
- Secrets live only in `.env`/`.env.local` or the Convex deployment env —
  never print a Unipile hosted-auth link, API key, or webhook secret
  anywhere, run reports included.
- Slack alerts go through the Nairon Slack app (`SLACK_BOT_TOKEN` +
  `SLACK_ALERTS_CHANNEL`), never an incoming webhook; delivery = the
  response body's `ok`, not HTTP status.
- `crons.ts` must never contain the substring `"ops"` (`ops.test.ts` asserts
  this) — `ops.ts`'s probes stay test/ops-only.
- `_generated/api.d.ts` is stale until the next real deploy — reach a new
  module with `makeFunctionReference("module:function")`, not
  `internal.<module>.<function>`.
- We are a Unipile **v1** tenant; v2 is a different API and 401s here.
  Pagination is `{object, items, cursor}`. `UNIPILE_DSN` already carries its
  scheme — build URLs through `normalizeBaseUrl()`. v1 webhooks are not
  HMAC-signed; polling is the source of truth. Full route table:
  `docs/unipile-v1-api-notes.md`.
- `campaigns.steps[].delayAfterDays` is the wait AFTER a step, not before —
  `sequence.ts messageStepsFromCampaignSteps` does the shift. Get this
  backwards and the schedule misfires silently.

## Module map

| Module | What it does |
|---|---|
| `convex/governor.ts` | root of trust: `decide()` behind peek/reserve |
| `convex/seats.ts` | roster, caps, proxy-country + premium checks |
| `convex/pacing.ts` | day-plan draw: cap, jittered window, slots |
| `convex/sequence.ts` | step sequencing, provider-id resolution |
| `convex/send.ts` / `tick.ts` | the send path and the scheduler tick |
| `convex/orders.ts` | campaign/order intake from the facade |
| `convex/control.ts` | operator verbs (seat register/pause/caps) |
| `convex/alerts.ts` | prospect-reply/accept Slack pings |
| `convex/unipile.ts` / `http.ts` | Unipile v1 client + webhook ingress |
| `convex/timezones.ts`, `reasons.ts` | mirrors of the `.py` source files |
| `convex/ops.ts` | test-only race/lateness probes, never route-reachable |

## Commands

- `npx vitest run --config tools/linkedin/vitest.config.ts governor|pacing|timezones`
- `npx tsc --noEmit -p tools/linkedin/convex/tsconfig.json`
- `./tools/linkedin/deploy/deploy.sh` — plan only (default)
- `./tools/linkedin/deploy/deploy.sh --deploy` — push to dev; refuses if any declared env var is missing
- `./tools/linkedin/deploy/deploy.sh --smoke` — status + dry-run two-person slot
- `./tools/linkedin/deploy/deploy.sh --backup` — snapshot to `$HOME/backups/linkedin-engine/`, never touches git
- `npx convex run control:status '{"now":<epoch ms>}'`
- `npx convex run control:registerSeat '{...}'` — adopt a seat; see `docs/seat-onboarding-runbook.md`
- `npx convex run control:setSeatDailyInvites '{"seatId":...,"invitesPerDay":N,"by":...}'` (0-16)
- `npx convex run control:setSeatProxyCountry '{"seatId":...,"country":"GB","by":...}'`
- `npx convex run control:setDryRun '{"dryRun":false,"by":...,"reason":...}'`

## Gotchas

- `reasons.py`/`timezones.py` are the source; the `.ts` files are mirrors — edit `.py` first.
- `governor.ts`/`pacing.ts` touch no `_generated`, `ctx`, `Date.now()`, or `env` — that's what makes a simulated week a loop, not a timer.
- No day buckets, no midnight reset: 24h/7d windows are rolling sums off `chargeAt`.
- No cross-seat slot de-collision — adding one is a defect (PRD review F14).
- The governor is deliberately not `@convex-dev/rate-limiter` (PRD §3.4).
```

## Moves

- `docs/known-fixes.md` — the providerId-resolution and m-step-delay-direction bug narratives (lines 3-43), plus the 2026-09-19 review-fixes passes (lines 573-747).
- `docs/seat-onboarding-runbook.md` — Steps 1-7 generic procedure (122-423), After-a-halt / Not-used notes (424-447), and the WPU17 throwaway-seat verbs (788-859).
- `docs/unipile-v1-api-notes.md` — the full v1 route table and contract facts (871-921).
- `context/history/` — all dated "DONE 2026-10-08" status tables, the WPU11 deploy log (448-748), and the "Not used" historical cleanup notes.

## 3 riskiest cuts

1. **The bugfix narrative (3-43).** Cutting detail on why providerId resolves live and why delay direction is inverted risks reintroducing both bugs. *Call: keep, don't cut — only the one-liner replaces the walk-through; full mechanism moves to `docs/known-fixes.md`, referenced by name so the next agent knows to read it before editing `send.ts`/`sequence.ts`.*
2. **Unipile v1 route table (871-921).** This caught a real, previously-wrong assumption ("v2 is only a docs label" — false). Losing it risks an agent writing a v2-shaped call that 401s. *Call: safe to move — the three highest-risk facts (v1-not-v2, DSN scheme, pagination envelope) stay in Gotchas; the full table is reference material looked up only when writing a new `unipile.ts` call, not needed every turn.*
3. **WPU17 seat-onboarding verbs (788-859).** Marked superseded, but `registerSeat`/`rebindCampaigns`/`removeSyntheticSeat` are still live code and could be needed again for a new synthetic/test seat. *Call: safe to move to docs — it's already flagged superseded in its own text, and the daily-driver path (kept) is what's actually used today.*

---

# tools/research/CLAUDE.md

**Current: 380 lines, ~6k tokens. Proposed: ~85 lines, ~1,300 tokens (~22%).**

## Section table

| Lines | ~Lines | Section | Category | Reason |
|---|---|---|---|---|
| 1-14 | 14 | Header, purpose, state.json note | KEEP (condense) | Needed orientation |
| 15-95 | 81 | Commands: prepare/ingest/stamp/report/acceptance with full flag rationale | CONDENSE | Commands are load-bearing; the paragraph-length rationale per flag (Exa budget math, adaptive-downshift mechanics) → `docs/stage-flags-reference.md` |
| 96-98 | 3 | "Model calls... see model tail" pointer | KEEP | One-line pointer |
| 100-136 | 37 | Listings commands + day-window logic + stop codes | CONDENSE | Commands + the 30-69 day rule kept (it's a silent-correctness invariant); full stop-code taxonomy → docs |
| 138-169 | 32 | Sales openers commands + stop/flag taxonomy | CONDENSE | Same pattern — commands kept, full stop list → docs |
| 171-192 | 22 | Module map | KEEP | Already exactly the "one line each" format the task wants |
| 193-203 | 11 | Ledger and run report law | DUP (`tools/CLAUDE.md`) | `arrived = passed + stopped` is already the repo-wide law stated in `tools/CLAUDE.md`; reduce to a one-line pointer |
| 204-219 | 16 | "No API key in this repo" model tail | KEEP (condense) | Hard constraint, must stay |
| 221-380 | 160 | "Things that will bite you again" — 16 war-story bullets | SPLIT | Each bullet has a real invariant buried in a fixed-bug/incident narrative. See breakdown below. |

### Breakdown of the 16 "bite you again" bullets

| Bullet (topic) | Category | Call |
|---|---|---|
| Cost-recompute double-counting (223-235) | MOVE-docs | One-liner kept: "don't recompute `exa_usd` after `discover()` returns." Incident detail → `docs/known-issues.md` |
| Search-cap/early-stop independence (237-244) | CONDENSE | One-liner kept, test-fixture detail → docs |
| "Never add a model API key" (246-250) | DUP (within file) | Merge into the Model Tail section above |
| intake drops hook/angle/topic/evidence (252-257) | KEEP | Real invariant protecting the acceptance answer key |
| Hooks stored lowercase-first (259-264) | KEEP | Live template contract |
| `hook_status` lowercase vs `outreach_track` title case (266-270) | KEEP | Real Attio footgun |
| Attio writes create-only (272-276) | DUP (`tools/ingest/CLAUDE.md`) | One-line pointer only |
| Run reports vs run directory naming (278-286) | CONDENSE | Minor, mergeable into header note |
| Advisor vs Mentorship open issue (288-296) | MOVE-history | Pending decision, not a stable rule → `context/process/decisions.md` |
| snapshot() never auto-overwrites (298-305) | KEEP | Safety invariant |
| People-entry identity fields not in one place (307-315) | MOVE-docs | Flagged as unresolved cross-unit issue, not a settled rule → `docs/known-issues.md` |
| acceptance.compare matches by email (317-324) | KEEP (one-liner) | Real correctness trap for anyone extending `acceptance.py` |
| 81KB batch silently dropped a person (326-339) | MOVE-docs | Keep the resulting rule (batch-size defaults, count-assertion), move the incident story |
| acceptance is a quality gate not reproduction (341-348) | DUP (within file) | Already stated in Commands section's `acceptance` description |
| Exa adaptive downshift ratchet (350-361) | CONDENSE | One-liner kept, full field-name detail → docs |
| judge lane-aware invite check (363-380) | MOVE-docs | Keep the resulting rule, move the incident/fix narrative |

Spot-checked: `reasons.py` (`RESEARCH_STAGES`, `ledger()`), `facts.py` (`ACCOUNT_FACT_NAMES`) exist and encode what several bullets narrate.

## Proposed skeleton

```markdown
# tools/research — evidence packs, hook drafting, and Attio stamping

Turns L3/L4 podcast/mentorship picks into one human opening hook per person,
grounded in a real public artifact; also runs the listings researcher (R5)
and the sales-opener writer. Seven stations (intake, discover, identify,
tier, write, judge, stamp): `context/process/05-personalize.md`.

Every `python3 -m tools.research` subcommand is its own process; the only
state carried between calls is `tools/research/runs/<run_id>/state.json`.

Full flag rationale, listings/openers stop-code taxonomy, and past-incident
write-ups: `tools/research/docs/`. Ledger law (`arrived = passed + stopped`):
`tools/CLAUDE.md`.

## Hard invariants

- **No model API key in this repo, ever.** identify/write/judge only write
  prompt files and parse response files; the model work runs in a Claude
  Code subagent. Do not wire in an OpenRouter/Anthropic key here.
- `stamp --apply` / `openers stamp --apply` are the only calls that write to
  Attio; every other stamp call is dry.
- `snapshot()` never auto-picks a path and never overwrites an existing
  file — pass `--snapshot` explicitly or nothing is written.
- Hooks are stored lowercase-first; `hook_status` is lowercase,
  `outreach_track` is title case — the Attio schema defines both exactly,
  don't "normalize" one to match the other.
- `intake.parse_source` drops `hook`/`angle`/`topic`/`evidence` from a
  `hook_snapshot` source on purpose — those are the acceptance answer key.
- Attio writes here are create-only (same rule as `tools/ingest`) — a wrong
  value needs a human fix in the UI.
- `acceptance.compare` matches by email via `acceptance._by_email`, not by
  `state['people']`'s own key (can be a record id).
- Listings day window is 30-69 days; a 70+ day listing is `none`/`too_old`
  even if named. Facts expire `found_at + 2 days`.

## Commands

```bash
python3 -m tools.research prepare --from FILE --label L
python3 -m tools.research prepare identify|write|judge --run RUN_ID [--batch-size N]
python3 -m tools.research ingest identify|write|judge RESPONSES... --run RUN_ID
python3 -m tools.research stamp --run RUN_ID [--apply] [--snapshot PATH]
python3 -m tools.research report --run RUN_ID
python3 -m tools.research acceptance --run RUN_ID --against FILE   # quality gate, exits 1 on FAILED

python3 -m tools.research listings prepare --accounts FILE --label L
python3 -m tools.research listings ingest RESPONSES... --run RUN_ID

python3 -m tools.research openers prepare --facts FILE --people FILE --label L
python3 -m tools.research openers ingest RESPONSES... --run RUN_ID
python3 -m tools.research openers stamp --run RUN_ID [--apply]
```

Batch size defaults: identify 5, write/judge 10 (a larger identify batch can
silently drop a person — every stage's `ingest()` now checks response length
against the batch). Exa budget flags (`--max-searches*`, `--contents-top-n`,
`--exa-target-usd-per-person`) and their full mechanics: `docs/stage-flags-reference.md`.

## Module map

| Module | Stage | Notes |
|---|---|---|
| `state.py` | — | run directory + `state.json` |
| `intake.py` | intake | source parsing, Attio read-only enrichment |
| `exa.py` | — | Exa client, offline mode, per-run budget |
| `discover.py` | discover | the six query shapes, evidence pack build |
| `identify.py` | identify | identity + artifact pick |
| `tier.py` | tier | podcast vs mentorship, 50/50 lane balance |
| `angles.py` | — | angle catalog, whole-batch assignment |
| `write.py` | write | the hook itself |
| `judge.py` | judge | `regex_judge`, lane-aware invite check |
| `stamp.py` | stamp | Attio write + snapshot |
| `acceptance.py` | — | quality gate against a run |
| `facts.py` | — | R1 facts file schema/load/write |
| `listings.py` | listings | R5 listing researcher |
| `openers.py` | openers | sales opener write + stamp |
| `reasons.py` | all | closed reason vocabulary |

## Gotchas

- A sales opener must never overwrite a podcast/mentorship hook (`not_sales`
  stop); L1/L2 openers get the light fact only, no day-count language.
- Judge's invite check is lane-aware: podcast requires the literal word
  "podcast"; mentorship forbids it anywhere, even incidentally.
- A `state['people']` entry's identity fields aren't reliably in one place
  (`intake.py` nests under `entry['person']`; some readers expect it flat) —
  unresolved cross-unit shape mismatch, don't assume one location.
- Open decision, not yet made: "Advisor" vs "Mentorship" as the same lane —
  `stamp.TRACK_BY_TIER` writes only `'Mentorship'` until Luka rules
  (`context/process/decisions.md`); a ruling needs a backfill.
```

## Moves

- `docs/stage-flags-reference.md` — full Exa-budget flag mechanics (discover's adaptive downshift, per-person caps, cost accounting) from the Commands section.
- `docs/known-issues.md` — the cost-recompute bug, the 81KB-batch-drop incident, the judge lane-aware fix narrative, the identity-field cross-unit mismatch.
- `context/process/decisions.md` — Advisor vs Mentorship open decision (likely already partially there, given several bullets already cite it).

## 3 riskiest cuts

1. **The 81KB-batch-drop incident (326-339).** This is the kind of thing that looks like paranoia until it bites someone again. *Call: keep the resulting rule (batch-size defaults + count-assertion check) in Hard Invariants/Commands; move only the incident narrative to docs — the rule, not the story, is what prevents recurrence.*
2. **Identity-field cross-unit mismatch (307-315).** Explicitly flagged as unresolved and "belongs on whoever owns those files to reconcile" — not a stable fact, closer to an open bug ticket. *Call: move to docs as a known-issue, but keep one Gotcha line, since it silently causes wrong behavior if a new reader assumes one shape.*
3. **Exa adaptive-downshift ratchet mechanics (350-361).** Dense but genuinely non-obvious (one-way, checked only after a person completes, different denominator from the CLI's own average). *Call: cut to one line + doc pointer — it's real but only relevant to someone editing `discover.py` or debugging a cost report, not every agent turn.*
