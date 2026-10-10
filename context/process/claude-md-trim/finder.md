# tools/finder CLAUDE.md trim proposal

**Current:** 1,090 lines / ~76,700 chars / ~19,200 tokens
**Proposed:** 75 lines / ~5,660 chars / ~1,400 tokens (–93% tokens)

## Section table

| # | Section | Lines | Count | Category | Reason |
|---|---|---|---|---|---|
| 1 | Header + two-path overview | 1-21 | 21 | CONDENSE→7 | Orientation needed; trim prose |
| 2 | `presence` command + rules | 22-86 | 65 | CONDENSE→9 | Keep command+invariants (Apify-not-Unipile, verdict-only storage); vendor pricing detail, "8 of 20 profiles" stat, open Attio-field question → MOVE-docs |
| 3 | `find` why/what | 87-101 | 15 | CONDENSE→4 | Restate purpose briefly |
| 4 | `find`/`identity`/`contact` commands + accounts-file rules | 102-145 | 44 | KEEP (trim)→~14 | Commands are load-bearing; line 125 duplicates line 124 verbatim → DELETE dup line |
| 5 | Eight stations table | 146-164 | 19 | KEEP | This *is* the module map the brief asks for |
| 6 | Closed vocabulary table + silent-failure narrative | 165-217 | 53 | MOVE-docs/history | Table mirrors `reasons.py` (code-derivable); the "181 accounts stamped searched without O/X" incident is a dated postmortem → `context/history/` |
| 7 | Outputs (C1 contract) | 218-271 | 54 | CONDENSE→pointer | Column names matter (cross-tool contract) but full prose → `docs/outputs.md` |
| 8 | Pre-check before a batch picks | 272-357 | 86 | MOVE-docs/history | Duplicates `context/process/16-account-identity-build.md` + batch-runbook workflow steps; the 2026-10-08 measured accuracy numbers are a dated experiment |
| 9 | `personas.json` strategy | 358-413 | 56 | CONDENSE→6 bullets | Cross-package contract rule is load-bearing; the rest is design rationale/essay |
| 10 | Cost model table | 414-429 | 16 | CONDENSE→6 | Useful for setting `--cap-usd`, trim prose around it |
| 11 | Gotchas (find path) | 430-614 | 185 | Mostly DELETE/MOVE-history | Domain-name-spelling heuristics are fully encoded in `identity.py` + `test_identity.py` (incl. `fixtures/identity/binned_2026-10-08.json`, `test_binned_batch_cases`) — spot-checked, tests exist. 6 live invariants kept (Apify `~`, `companyBatchMode`, async-only runs, URN/slug id mismatch, `--no-model` never-searched, model-seam note); rest is dated proof narrative |
| 12 | Fixtures (find path) | 615-650 | 36 | CONDENSE→pointer | Fixture filenames are discoverable via `ls fixtures/`; detail is test documentation, not an agent-must-know |
| 13 | Email waterfall: free checks | 651-718 | 68 | MOVE-docs/history | Dated research narrative with measured percentages (9.4%, 22%, etc.); already has a home: `context/research/reports/Pay per find email finders.md` |
| 14 | `run` path intro | 719-730 | 12 | CONDENSE→2 | One line: legacy, tested, kept for replays |
| 15 | Five stations + spine table | 731-757 | 27 | KEEP (merge into module map) | Module map content, folded into unified table |
| 16 | Commands (run path) | 758-786 | 29 | CONDENSE→6 | Keep commands, cut explanatory prose (fixtures mechanics is test doc) |
| 17 | Reason vocabulary (run path) | 787-811 | 25 | DUP/CONDENSE→2 | Table mirrors `reasons.py`; the one non-obvious rule (stop ≠ terminal) kept as an invariant |
| 18 | Two rank caps (incident report) | 812-853 | 42 | DELETE/MOVE-history | Fully dated postmortem (1,129-person cut, $4.26 spend, before/after table); caps now live in `config.json` defaults, encoded and tested (`test_roster_rank.py`) |
| 19 | Model tail on unclassified titles | 854-883 | 30 | CONDENSE→4 | Keep seniority≠band bridge + never-crashes/never-silent-spend rules |
| 20 | Gotchas (run path) | 885-1070 | 186 | Mostly DELETE/MOVE-history | Per-vendor HTTP error shapes (Prospeo 400, Anymailfinder v5.0→v5.1, Icypeas/Enrow polling) are encoded in `finders.py` adapters and guarded by per-vendor fixtures in `test_finders.py` — spot-checked, tests exist, "Fixed 2026-10-08" stories → DELETE, 1-line pointer kept. Catch-all Error-vs-Unknown distinction kept (non-obvious, affects grading correctness, no test name found guarding the distinction itself—riskiest cut, see below). `www.` LinkedIn rule → DUP of `tools/ingest/CLAUDE.md` |
| 21 | Fixtures (run path) | 1071-1090 | 20 | CONDENSE/DELETE | Pointer only; fixture inventory is test documentation |

**"Fixed" gotchas checked against tests** (grep `tools/finder/test_*.py`): all six narrated "Fixed on <date>" stories have a named regression test — `test_regrade_reads_fresh` (contact), `test_no_demand_never_asserts_an_approach` + `test_no_demand_two_l4s_at_one_account_collide` (rank), `test_priority_is_the_planners_test` + `test_replay_spec_fixture` (persona), `test_binned_batch_cases` (identity). All → DELETE the narrative, kept (if at all) as a one-line invariant with the test name as the receipt.

## Proposed skeleton (75 lines)

```markdown
# tools/finder — people finder

Finds the people at an ICP account (a PM company in Attio). Three
subcommands: `find` (current path, since 2026-10-05), `contact` (C4,
emails for the planner's picks only), `run` (2026-09 email-first finder,
kept working for history/replays, no longer the loop's path). Process
specs: `context/process/02-find-people.md`,
`15-process-upgrade-build.md` (C1/C4/C7), `16-account-identity-build.md`
(C8/C9). Ledger/report law every station obeys: `tools/CLAUDE.md`.

## Commands

```bash
set -a && . ./.env && set +a
python3 -m tools.finder find --accounts-file accounts.txt --label wk41    # <=25 accounts
python3 -m tools.finder find --account acme.com --label acme
python3 -m tools.finder identity --accounts-file accounts.csv --label L   # free pre-check + ICP verdict
python3 -m tools.finder contact --picks tools/planner/runs/<date>-<label>-contact.json --label L
python3 -m tools.finder presence --needed <planner-presence-needed.json> --label L
python3 -m tools.finder run --accounts 25 --apply                         # legacy path
python3 -m tools.finder.test_find         # also: test_identity, test_persona, test_teampage,
                                           # test_sources, test_presence, test_finder,
                                           # test_roster_rank, test_convention_verify, test_finders
```
Add `--fixtures DIR` to any command for a zero-network replay.

## Module map

| Module | Role |
|---|---|
| `find.py` / `__main__.py` | `find` CLI: account→identity→linkedin→website→extract→label→merge→result |
| `identity.py` | firm name + company-LinkedIn confirmation; feeds the `icp.py` pre-check |
| `icp.py` | the `identity` command's ICP verdict stage (in/out/unclear) |
| `pulls.py` | the four persona LinkedIn pulls + one repair-on-empty |
| `teampage.py` | homepage/team-page fetch, discovery, extraction |
| `persona.py` + `personas.json` | title → persona rules (the strategy, as data) |
| `merge.py` | one person per profile; name-variant + duplicate-profile joins |
| `presence.py` | LinkedIn-invite-worthy verdict (strong / weak / left) |
| `contact.py` | C4: emails for planner picks only, incl. free checks + retries |
| `models.py` / `model.py` / `http.py` | shared spine: dataclasses, cheap-model seam, page fetch |
| `reasons.py` | closed stop/flag vocabulary for both paths |
| `config.py` / `config.json` | vendor/actor names, per-unit costs, caps, `finder_order` |
| `accounts.py` | the only module that touches Attio inside `find` (reads only) |
| `apify.py` | async Apify run→poll→dataset seam |
| `run.py` / `roster.py` / `rank.py` / `convention.py` / `finders.py` / `verify.py` | legacy `run` path: roster→rank→convention→finders→verify |
| `mxprobe.py` | domain-MX accept-all probe (email waterfall free check) |

## Hard invariants

- **`find` batches cap at 25 accounts**; a bigger file is refused before any spend.
- **One label, one run** — `find` refuses if `runs/<date>-<label>-people.csv` already exists.
- **`find` never writes Attio** — read only; banking is `tools/ingest`'s job over the people/accounts CSVs (C2). Only `run --apply` and `contact --apply` write, and only through `tools/ingest`.
- **Outputs are contract C1/C9** — exact CSV column names are depended on by `tools/ingest` and `tools/planner`; renaming a column breaks both silently. Full shapes: `docs/outputs.md`.
- **`personas.json`'s 5 persona names + 7 exclusion reasons are a cross-package contract** (C1–C7) with `tools/ingest.normalize.PERSONAS` and `tools/planner.models.PERSONAS` — add/rename a persona in all three, plus `reasons.py` and the Attio options.
- **Priority fragments are plain lowercase substrings, never regex** (`persona.title_priority` does `fragment in title.casefold()`).
- **`--no-model` / `--no-llm` never marks an account searched** — an account a source couldn't run on stops (`result:source_failed`); it's never silently stamped done.
- **A stop at `convention`, `finders`, `label` (check rows) is "no answer from this rung," not "done."** Only `verify`/`merge` identity/`result` stops are terminal for that row.
- Presence reads always go through **Apify, never Unipile seats** (a seat read burns the prospect's view budget).

## Live gotchas

- Apify actor ids use `~` not `/` in the URL path (`apify.run_actor` handles it).
- `companyBatchMode` must stay snake_case `one_by_one` — copy from `config.json`, never retype.
- Apify runs are always async (poll+dataset); `run-sync` caps at 300s and only the run object carries `usageTotalUsd`.
- Roster URNs (`ACwAA…`) never equal the resolver's output ids (`ACoAA…`) — `rank.py` joins by name within an account, never by id.
- Catch-all is decided by a 3-garbage-address control on vulnv (`convention.probe_catch_all`), not any single vendor field — a vendor's own "accept-all" answer has been wrong before.
- A vendor refusal or credit exhaustion is **not** a miss — it falls through to the next rung (`finders.classify`). Misclassifying it as `not_found` locks a person out of lookup for 30 days. Vendor response shapes are adapter-specific and covered by `test_finders.py` fixtures.
- Writing the same Attio select value back does **not** re-date it — clear then re-set to bump `active_from` (`contact._same_grade`, guarded by `test_regrade_reads_fresh`).
- Company LinkedIn URLs keep `www.` — same rule as `tools/ingest/CLAUDE.md`.

## Docs

Build narrative, measured numbers, vendor bake-offs, and dated "fixed on …"
stories live in `tools/finder/docs/` (outputs.md, presence.md,
email-waterfall.md, legacy-run-path.md) and `context/history/`, not here.
```

(Draft written to scratchpad only, at `/private/tmp/.../scratchpad/skeleton.md` — repo untouched, per read-only instruction.)

## Moves (destinations for everything cut)

- `tools/finder/docs/outputs.md` — full C1/C9 column semantics, role_type/department mapping, `found_via`/`source_list` detail (from §7).
- `tools/finder/docs/presence.md` — Apify field names, pricing, "still at the account" evidence rules, the open Attio-field proposal (from §2).
- `tools/finder/docs/email-waterfall.md` — the three free-check narrative, measured hit rates (from §13); cross-link to `context/research/reports/Pay per find email finders.md` (already exists).
- `tools/finder/docs/legacy-run-path.md` — full run-path gotchas, vendor HTTP-shape details, catch-all Error/Unknown mechanics (from §20).
- `context/history/` — the silent-failure audit (§6, 181-account incident), the rank-cap postmortem (§18, 1,129-person cut), the pre-check batch-accuracy measurement (§8), all "Fixed 2026-xx-xx" stories.
- Already covered elsewhere, just drop: `context/process/02-find-people.md`, `15-process-upgrade-build.md`, `16-account-identity-build.md` (§8's workflow steps duplicate these); `tools/CLAUDE.md` (ledger law, §6/§17's "stop is not done" general pattern).

## Three riskiest cuts

1. **Pre-check batch workflow steps (§8, 86 lines → gone except 1 pointer).** This is the only place the exact 5-step loop sequence (plan → pre-check → apply → re-plan → pin, max 3 rounds) is written out in one place near the code. It does live in `context/process/16-account-identity-build.md` and the batch-runbook, so it's genuinely DUP — but if those docs drift from `daily-loop.js`'s actual wiring, an agent editing `icp.py` loses the only cross-reference. **Call: cut, but the implementer should diff this section against `16-account-identity-build.md` first and port over anything the process doc is missing** (e.g., the "not wired yet" note) before deleting.

2. **Vendor error-classification detail (§20, Prospeo/Anymailfinder/Icypeas/Enrow HTTP shapes, ~130 lines → 1 line).** This is the single most expensive bug class in the file's own history (Prospeo's 400 body silently became `not_found` for a real stretch; Anymailfinder's v5.1 field rename cost 9,976 untouched credits). It's genuinely encoded in `finders.py` + `test_finders.py` fixtures now, so DELETE is defensible — but it's also the part most likely to recur the exact same way with a new vendor or a vendor API version bump, and the fix pattern ("read before an adapter parses, refusal falls through, only an answer is a miss") is a design principle, not just a bug fix. **Call: keep the one-line invariant in "Live gotchas" as drafted, but also keep the principle sentence ("only a vendor's answer can be a miss") rather than just a pointer — it's cheap (1 line) and it's the thing a new-vendor PR will get wrong.**

3. **Catch-all Error vs Unknown semantics (§20, kept as a 1-line invariant).** No test name was found that pins specifically the `'Error'` (control run failed outright) vs `'Unknown'` (control ran, inconclusive) distinction and its effect on `verify:catch_all_probe_failed` vs the person keeping vulnv's own verdict — only `test_regrade_reads_fresh` and the general convention/verify test files were confirmed, not a named test for this exact branch. **Call: this is the one place I'd keep slightly more than the skeleton's one line — it silently changes whether a person gets written back to Attio as Verified vs stays un-stamped, and I did not verify a regression lock exists. Worth a 2-3 line gotcha, not zero.**
