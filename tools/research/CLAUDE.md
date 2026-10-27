# tools/research — evidence packs, hook drafting, and Attio stamping

Turns L3/L4 podcast/mentorship picks into one human opening hook per person,
grounded in a real public artifact; also runs the listings researcher (R5)
and the sales-opener writer. Seven stations (intake, discover, identify,
tier, write, judge, stamp): `context/process/05-personalize.md`.

Every `python3 -m tools.research` subcommand is its own process; the only
state carried between calls is `tools/research/runs/<run_id>/state.json`.

Full flag rationale, listings/openers stop-code taxonomy, module map, and
past-incident write-ups: `tools/research/docs/`. Ledger law
(`arrived = passed + stopped`): `tools/CLAUDE.md`.

## Hard invariants

- **No model API key in this repo, ever.** identify/write/judge only write
  prompt files and parse response files; the model work runs in a Claude
  Code subagent reading the prompt file + the `outreach-hooks`/`human-copy`
  skills. Do not wire in an OpenRouter/Anthropic key here.
- **The skills are the repo's own copies**, `.claude/skills/outreach-hooks/`
  and `.claude/skills/human-copy/` (`write.py` names the repo path): the one
  source both batch systems read (2026-10-15). Never point a prompt at
  `~/.claude/skills`.
- **Never a hook or opener on religion, family, health, age or ethnicity** (pageants included);
  business-only sources (Luka 2026-10-10; health added 2026-10-16: "fix all
  small open items"). The judge sends such a hook back to "rewrite". The rule
  lives in `.claude/skills/outreach-hooks/SKILL.md`.
- `stamp --apply` / `openers stamp --apply` are the only calls that write to
  Attio; every other stamp call is dry.
- `snapshot()` never auto-picks a path and never overwrites an existing
  file — pass `--snapshot` explicitly or nothing is written.
- Hooks are stored lowercase-first, except sales-tier (LinkedIn sales) hooks,
  stored capital-first: their own paragraph after "Name," (`stamp.stored_hook`,
  2026-10-19); `hook_status` is lowercase,
  `outreach_track` is title case — the Attio schema defines both exactly,
  don't "normalize" one to match the other.
- `intake.parse_source` drops `hook`/`angle`/`topic`/`evidence` from a
  `hook_snapshot` source on purpose — those are the acceptance answer key.
- Attio writes here are create-only (same rule as `tools/ingest`) — a wrong
  value needs a human fix in the UI.
- `acceptance.compare` matches by email via `acceptance._by_email`, not by
  `state['people']`'s own key (can be a record id).
- **Listings day window comes from the sheet, not a fixed number** (F9.5):
  `listings.window()` reads the union of the Live listing hooks'
  `listing_days` criteria off `outreach_copy.load()` (min, max; returned
  max is the sheet's max plus 1, exclusive). With no Live listing hook, or
  an unreadable config, it keeps the old default of 30-69 days
  (`MIN_DAYS`/`MAX_DAYS`), byte for byte. A listing past the sheet's max
  (age at or over that exclusive max) is `none`/`too_old` even if named; a
  listing at exactly the sheet's own inclusive max is not yet too old.
  Facts expire `found_at + 2 days`.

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

python3 -m tools.research openers prepare --facts FILE --people FILE --label L [--copy FILE] [--today DATE]
python3 -m tools.research openers ingest RESPONSES... --run RUN_ID
python3 -m tools.research openers stamp --run RUN_ID [--apply]

python3 -m tools.research email1 prepare --plan FINAL_PLAN --batch B [--facts FILE]... [--label L]   # hook line + magnet line, sales email 1
python3 -m tools.research email1 ingest RESPONSES... --run RUN_ID
python3 -m tools.research email1 verify-prepare --run RUN_ID
python3 -m tools.research email1 verify-ingest RESPONSES... --run RUN_ID

python3 -m tools.research hiring --cohort FILE --label L --cap-usd X [--today D] [--fixtures DIR] [--apply]   # hiring signal (SIG-H2), prints "hiring: off" and exits 0 with no Live hiring hook
```

Batch size defaults: identify 5, write/judge 10 — a larger identify batch
risks silently dropping a person (an 81KB/10-person prompt did exactly
that). Every stage's prompt now carries an explicit count-assertion line,
and `ingest()` stops the whole batch (`<stage>:not_in_response`) if the
response's `people` list is a different length than the batch — never
partially trusted. Exa budget flags (`--max-searches*`, `--contents-top-n`,
`--exa-target-usd-per-person`) and their full mechanics:
`docs/stage-flags-reference.md`.

Tests (no network): `python3 -m tools.research.test_research`, also
`test_spine`, `test_judgment`, `test_listings`, `test_openers`,
`test_discover_threads` (same results in the same order as one at a time,
the off switches, the credits stop, the downshift lag, the 2/s limiter and
`max_searches` under 8 threads).

## Module map

| Module | Stage | Notes |
|---|---|---|
| `state.py` | — | run directory + `state.json` |
| `intake.py` | intake | source parsing, Attio read-only enrichment |
| `exa.py` | — | Exa client, offline mode, per-run budget; thread-safe, `QPS` 2 searches/s per process |
| `discover.py` | discover | the six query shapes, evidence pack build; `DISCOVER_THREADS` 4 people at once |
| `identify.py` | identify | identity + artifact pick |
| `tier.py` | tier | podcast vs mentorship, 50/50 lane balance |
| `angles.py` | — | angle catalog, whole-batch assignment |
| `write.py` | write | the hook itself |
| `judge.py` | judge | `regex_judge`, lane-aware invite check |
| `stamp.py` | stamp | Attio write + snapshot |
| `acceptance.py` | — | quality gate against a run |
| `facts.py` | - | R1 facts file schema/load/write; carries both fact families now, listing (existing) and hiring (new): `hiring_category`, `hiring_title`, `hiring_board`, `hiring_city`, `hiring_posted`. `facts_for` takes the hiring facts as one set, decided by the winning `hiring_category`'s `found_at` |
| `listings.py` | listings | R5 listing researcher. Its day window is sheet-driven now, not a fixed number; see Gotchas |
| `openers.py` | openers | sales opener write + stamp |
| `email1.py`, `email1_verify.py` | email1 | sales email 1: writer prepare/ingest, verifier verify-prepare/verify-ingest. `prepare` needs `--batch` (never derived from `--label` or the plan file); `check_email1` is the one place every writer/verifier rule lives (em dash, says-ai, unfilled variable, invented number, missing signal, bad join, and more); `ingest`/`verify-ingest` write the state file and the verified file (`tools/research/runs/<run_id>-email1-verified.json`, always written, `people: {}` when nothing passed). Full I/O contract: `loops/sales-hook-magnet/CONTEXT.md` §3.8 |
| `hiring.py` | hiring | SIG-H2: the hiring signal, same pattern as `presence.py` (dry by default, `--cap-usd` spends, a canary per run). Sources: a LinkedIn-jobs lookup scoped to the company's page, an Indeed search with one retry on an empty result (empty is unknown, never "not hiring"). Window (`posted_within_days`, `title_has`, `title_not`) comes from the Live hiring hooks' criteria: the minimum `posted_within_days`, the union of `title_has`, the intersection of `title_not`. Writes `tools/research/runs/<T>-<L>-hiring-facts.json`; `docs/hiring.md` has the full contract |
| `reasons.py` | all | closed reason vocabulary |

## Gotchas

- A sales opener must never overwrite a podcast/mentorship hook (`not_sales`
  stop) or a LinkedIn pick's hook (`not_email`; `openers stamp` re-checks
  with `stamp:not_email`); email picks with no address stop `no_email`.
  L1/L2 openers get the light fact only, no day-count language.
- No-artifact people take a linkedin angle in every tier, never chatgpt
  (`angles.NO_ARTIFACT_*`). A write chunk that runs out of distinct angles
  reuses the least-used fitting one, so `write:no_angle` now means only an
  artifact kind no angle fits (2026-10-12).
- Judge's invite check is lane-aware: podcast requires the literal word
  "podcast"; mentorship forbids it anywhere, even incidentally.
- Exa's adaptive downshift (`--exa-target-usd-per-person`, default 0.20)
  only ever ratchets down, checked once per person after they're fully
  processed — never back up, never mid-person. Full mechanics:
  `docs/stage-flags-reference.md`. With threads it is read when a person is
  sent, so it reaches at most threads - 1 people later than one at a time.
- **Discover searches 4 people at once** (2026-10-16, `DISCOVER_THREADS`;
  `RESEARCH_DISCOVER_THREADS=1` = one at a time, the old behaviour). Only the
  Exa calls run on threads, and only with a client that declares
  `threadsafe` (`exa.Exa` does; a client without it, such as a call-order test
  fake, runs one person at a time).
  One person's own searches stay in shape order (the early stop reads each
  answer). Costs, the ledger, stop rows and pack files land on the calling
  thread in input order, so the outcome matches one at a time.
- **A credits refusal stops every search not yet sent.** A person already in
  flight stops at their next search; one that finished keeps their pack.
- **Exa is held to 2 searches/s per process** (`exa.QPS`; 4/s until
  2026-10-16). Exa allows 10/s per key (exa.ai/docs/reference/rate-limits).
  A Cursor round runs 4 batch processes at once on one key: 4 x 2 = 8/s,
  where 4 x 4 was 16/s, over the limit. Every attempt, retries included,
  waits its turn at the limiter. `max_searches` counts searches in flight,
  so N threads never overshoot it. `last_cost` / `last_cost_exact` are per
  thread. Raising `QPS`, or running more batch processes at once, means
  re-doing that sum (threads do not change the rate: the limiter does).
- Exa's 429s and 5xx get 5 tries (waits 1, 2, 4, 8, 15 s) and are not counted:
  research reports carry no `throttled` block. The finder's own Exa calls
  (`tools/finder`, site and company search) are outside this limiter.
- A `state['people']` entry's identity fields aren't reliably in one place
  (`intake.py` nests under `entry['person']`; some readers expect it flat) —
  unresolved cross-unit shape mismatch, don't assume one location.
- Open decision, not yet made: "Advisor" vs "Mentorship" as the same lane —
  `stamp.TRACK_BY_TIER` writes only `'Mentorship'` until Luka rules; full
  detail: `docs/known-issues.md`. A ruling needs a backfill, not a silent
  go-forward fix.

## Docs

| File | Covers |
|---|---|
| `docs/stage-flags-reference.md` | Full command/flag text: Exa budget mechanics, listings and openers stop/flag taxonomies, module map, ledger/run-report law, the model tail |
| `docs/known-issues.md` | The 16 "things that will bite you again" incident write-ups, plus the open Advisor-vs-Mentorship decision |

Read the matching doc before changing the modules it covers.
