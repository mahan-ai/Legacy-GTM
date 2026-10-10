## tools/planner/CLAUDE.md trim proposal

**Current:** 881 lines / ~15,000 tokens, 6 headings, read-only audit (no files touched).
**Proposed skeleton:** ~110 lines / ~1,900 tokens (~87% cut).

Spot-checked against source: `models.LINKEDIN_ACCOUNT_CAP = 2` (models.py:34), `accounts.size_targets` exists (accounts.py:336), `loop.py`'s `LOOP_NOT_PORTED` / exit-2 refusal confirmed (__main__.py, loop.py:280-289). Every module already carries its own docstring restating its node's job (models.py, sheet.py, accounts.py, fill.py, allocate.py, facts.py, route.py, research.py, writeback.py, loop.py, run.py, __main__.py, batch_index.py, daily_review.py, summary.py all have 3-6 line headers) — so the dated prose in CLAUDE.md duplicates what the code already says, confirming most of it is safe to cut or move rather than genuinely load-bearing.

### Section table

| Lines | ~Lines | Category | Reason |
|---|---|---|---|
| 1-13 | 13 | CONDENSE | Intro + "corrected 2026-09-16" provider note — keep 3 lines of orientation, drop the correction narrative |
| 14-90 | 77 | MOVE-docs (channel-split.md) + CONDENSE | Email/LinkedIn-parallel mechanics; code (`fill._choose_per_level`, `test_channels.py`) encodes the behavior — keep 4 invariant bullets, move worked examples/edge cases |
| 91-124 | 34 | MOVE-docs (channel-split.md) | 50/50 note-test row layout — a copy/config fact, not a rule an agent must know to run the tool |
| 125-142 | 18 | CONDENSE | 12+13 size split — this IS a hard invariant; keep one tight bullet, drop the rationale quote and worked arithmetic |
| 144-246 | 103 | MOVE-docs (allocation-design.md) + CONDENSE | Fallback-chain walk design + 3 "Live evidence" proof-run paragraphs (227-245) — proof-run numbers are pure dated narrative → MOVE-history |
| 247-394 | 148 | MOVE-docs (allocation-design.md) + CONDENSE | Share % allocation design, incl. two large "Live evidence" blocks (371-393) → MOVE-history; keep Rules/caps/routing invariants |
| 395-446 | 52 | MOVE-docs (allocation-design.md) + MOVE-history | WPL2 LinkedIn-engine redesign narrative + dry-run evidence (437-446) → history |
| 448-493 | 46 | MOVE-docs (allocation-design.md) + MOVE-history | Campaigns-tab redesign narrative + live evidence (482-493) → history; the header-matching invariant survives into Gotchas |
| 495-512 | 18 | KEEP | Node table + spine — exactly the module map an agent needs |
| 514-535 | 22 | KEEP (trim 2) | Commands — core use cases; drop one redundant cohort-walk example line |
| 537-541 | 5 | CONDENSE | `daily_review.py`/`batch_index.py` one-paragraph-each → already near the "one line per module" ideal, just shorten |
| 542-561 | 20 | CONDENSE/DUP | Test module list — `test_planner.py` runs them, names are DUP of `ls *.py`; keep a 3-line pointer |
| 563-575 | 13 | KEEP (trim) | Artifact filenames written by `plan`/`writeback` — load-bearing for anyone building on top |
| 577-709 | 133 | MOVE-docs (loop-driver.md) + CONDENSE | NOT-PORTED loop: keep the "refuses, use daily-loop.js" fact + 5-step summary (~10 lines); move the full `went_ids`/dispatch-shape postmortem and the stale test-fixture note — genuinely useful but a debugging narrative, not an invariant to re-read every turn |
| 711-739 | 29 | CONDENSE | Reason vocabulary table — keep as pointer to `reasons.py`, drop the fully-enumerated code lists (DUP of the file) |
| 745-881 | 137 | KEEP (invariants) + MOVE-history (incident evidence) | Gotchas mix real live rules (header-matching, ragged sheet reads, `Never sent` exception, `write_report` label collision, `routing.json` allowlist) with incident number-dumps (sub_niche 44→14, went_ids 2026-09-16 postmortem) → split |

### Skeleton (proposed, ~110 lines)

```markdown
# tools/planner — today's demand to picked, filled, routed people

Turns the Outreach Planner sheet's daily demand into specific people in
specific campaigns on the active sending provider (Smartlead email,
Unipile LinkedIn engine), without breaking an account rule, and writes
back what went. Design docs: `context/process/04-decision-layer.md`,
`15-process-upgrade-build.md`, `16-research-driven-allocation.md`.
Build history and worked examples: `tools/planner/docs/`,
`context/history/`.

## The nodes

| # | Node | Module | Ledger unit |
|---|---|---|---|
| 1 | Demand + daily totals + Rules | `sheet.read_demand` / `read_daily_totals` / `read_rules` | `demand` |
| 2 | Pick accounts | `accounts.py` (bank candidates first, never-searched next) | `accounts` |
| 3 | Refill trigger | `accounts.py` (`accounts:refill_needed`) | `accounts` (flag) |
| 4 | Fill + allocate | `fill.py` + `allocate.py` (Share % split, Fallback chain) + `facts.py` (R1 reader) | `fill` |
| 5 | Route | `route.py` (one assigned row over `sheet.read_campaigns`) | `route` |
| 6 | Research trigger | `research.py` | `research` |
| 9 | Write-back | `writeback.py`, driven off dispatch's report | `writeback` |
| — | Sweep | `writeback.py` (`sweep_state`) | `sweep` |
| — | Daily driver | `loop.py` — NOT PORTED, CLI refuses; day runs via `daily-loop.js` | `batches`/`lanes` |
| — | Batch summary / review | `batch_index.py`, `daily_review.py` | — |

Spine: `models.py` (dataclasses/lookup tables), `reasons.py` (closed
reason vocabulary), `sheet.py` (only module that talks to Sheets, via
`~/bin/gsheets` only). `run.py` wires nodes 1-6; `__main__.py` is the CLI.

## Commands

    set -a && . ./.env && set +a
    python3 -m tools.planner plan --accounts 25                  # dry run
    python3 -m tools.planner plan --accounts 25 --apply          # writes Attio + sheet
    python3 -m tools.planner plan --accounts 25 --what-if-live --label whatif
    python3 -m tools.planner plan --cohort <path> --label <L> --facts <facts.json>
    python3 -m tools.finder presence --needed <plan>-presence-needed.json --label <L>
    python3 -m tools.planner writeback tools/ingest/runs/<date>-dispatch.json [--apply]
    python3 -m tools.planner hookable <research.json> --out <path>
    python3 -m tools.planner loop ...             # REFUSES (exit 2); see daily-loop.js
    python3 -m tools.planner.test_planner         # all suites, no network
    python3 -m tools.planner.batch_index --batch <label> --plan-date <D> --today <T> [--append]
    python3 -m tools.planner.daily_review [--date D] [--write] [--slack]

Batch runbook (how to run a full round): `context/process/batch-runbook.md`,
driven by `context/process/workflows/batch/batch-to-review-v5.js`.

## Hard invariants

- **The planner never writes the sheet except E write-back.** `--apply`
  writes Attio + routing files only; `writeback` is the only path that
  writes sheet cells, resolved fresh by label at write time.
- **Demand is per channel via `models.lane_key(channel, lane)`.** Never
  use a bare lane string as a dict key — email `podcast` and LinkedIn
  `podcast` are different sheet cells and different budgets.
- **LinkedIn is L4/L3 only**, capped `LINKEDIN_ACCOUNT_CAP` (2)/account,
  needs an unexpired `strong` presence fact (two-pass via `--facts`).
- **Every batch is size-split 12+13** (51-250/11-50 of 25), ranked order
  preserved, never size-first (`accounts.size_targets`, Rules tab share).
- **A pick may walk its `Fallback` chain** to the first row whose
  required facts (from `--facts`) are present and unexpired; no
  `--facts` = no walk, pick keeps its head.
- **One campaign per pick, enforced at dispatch too** via
  `campaign_row`/`campaign_ids`/`person_campaign`.
- **Only Status `Live` rows route**; Campaigns-tab columns are read by
  HEADER, never position; LinkedIn id always comes from `LinkedIn id`,
  never the email provider column.
- **`routing.json`'s `people` key is the batch allowlist** — never
  hand-edit it out to "get more sends."
- **`copy-angle` must equal the row name's last token**, or nobody routes
  (`route:row_name_mismatch`) — dispatch's re-touch memory joins on NAME.
- **`sub_niche` is two taxonomies in one multiselect** (operator model +
  asset class); a row only constrains a taxonomy it mentions, and no
  known value there never excludes.

## Gotchas

- Sheets rows are ragged (trailing empty cells truncated) — every read in
  `sheet.py` is bounds-checked, never index-blind.
- `fill.tried_use_cases` ignores `outcome == 'Never sent'` enrollments —
  a push that wrote the row then failed must not block a retry.
- Plan's own ledger report uses label `planner`, not `plan` (would
  collide with `<date>-plan.json`).
- `--planner-run` can't find a writeback callable yet
  (`tools/planner/__init__.py` empty) — `--apply` still needs a manual
  `writeback --apply` to land E in the sheet.
- `loop.py` is NOT PORTED (exit 2, no contact step, no vendor call); kept
  as a port starting point. E is always
  `min(dispatch's own pushed count, plan picks)` via `writeback.went_ids`
  — never a bare subtraction (see `tools/planner/docs/writeback-went-ids.md`
  for why that matters).

## Reason vocabulary

Closed per-stage codes live in `reasons.py`; `FILL_PRECEDENCE` /
`ROUTE_PRECEDENCE` fix first-match-wins order. Stages: `demand`,
`accounts`, `fill`, `route`, `research`, `writeback`, `sweep`, `loop`
(batches/lanes). Read `reasons.py` for the current code list rather than
duplicating it here.

## Tests

`python3 -m tools.planner.test_planner` runs every suite (no network).
Separately: `test_summary.py`, `batch_index.py --selftest`. Fixtures:
`fixtures/allocation_oct_2026/` (allocation + Fallback chain),
`fixtures/campaigns_oct_2026/` (verbatim tab snapshot, own directory so
`FixtureSheet.from_dir` sees no overlapping ranges).
```

### Moves — destination files (none created, per read-only scope)

- `tools/planner/docs/channel-split.md` — email/LinkedIn-parallel mechanics (14-90), 50/50 note-test row layout (91-124), size-split worked arithmetic (125-142 narrative).
- `tools/planner/docs/allocation-design.md` — Fallback-chain design (144-246), Share % allocation design (247-394), WPL2 LinkedIn-engine redesign (395-446), Campaigns-tab redesign (448-493) — minus the invariants already lifted into CLAUDE.md.
- `context/history/timeline.md` (or a new dated session log) — every "Live evidence" / dry-run proof-number paragraph (227-245, 371-393, 437-446, 482-493), the sub_niche 44→14 incident numbers (846-870), the `went_ids` 2026-09-16 double-count postmortem and stale-test-fixture note (656-702).
- `tools/planner/docs/loop-driver.md` — full NOT-PORTED loop mechanics (5 steps, `--cohort`, `--max-push`) plus the `went_ids`/dispatch-shape deep-dive (577-709), condensed to ~10 lines in CLAUDE.md.

### Three riskiest cuts

1. **`went_ids` / dispatch-report-shape postmortem (656-709, ~50 lines) → MOVE, not DELETE.** This is genuinely subtle (why `dispatch.py`'s call order means `stages` is absent on the hot path, why the old bare subtraction once credited 55 failed sends as "went"). My call: move it whole to `docs/writeback-went-ids.md` and keep only the one-line invariant ("E is always `min(pushed, plan picks)` via `went_ids`, never a bare subtraction") — anyone touching `writeback.py` or `dispatch.py`'s call order needs the full story, but not on every agent turn.
2. **sub_niche two-taxonomy rule's incident evidence (846-870, ~25 lines) → MOVE-history, keep the rule.** The *rule* ("a row only constrains a taxonomy it mentions; unknown never excludes") is a hard invariant I kept verbatim-ish. The *evidence* (44→14 picks, which values caused which drops) is a one-time validation, safe to move — low risk since the rule text alone fully specifies the behavior for future code.
3. **The NOT-PORTED loop's 5-step mechanics (591-613, ~23 lines) → CONDENSE to a pointer, not full MOVE.** This describes what the daily driver is *supposed* to do (plan → find-needed → plan-apply → dispatch → KPI-check), which is architecturally relevant even though the code is dead. My call: keep a terse one-line summary in CLAUDE.md (already in the skeleton's Gotchas) but move the step-by-step detail to `docs/loop-driver.md`, since whoever ports it will need to read the code anyway and the code docstring (loop.py:1-6+) already restates the same facts.
