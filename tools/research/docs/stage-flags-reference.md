# tools/research — stage commands, flag mechanics, module map, and the model tail

Covers: every subcommand's full flag rationale (Exa budget math, the adaptive
downshift), the listings and sales-openers stop/flag taxonomies, the module
map, the ledger/run-report law, and the "no model API key" model tail.
Moved verbatim from tools/research/CLAUDE.md on 2026-10-10; the rules an
agent needs every turn stay in that file.

---

# tools/research — evidence packs, hook drafting, and Attio stamping

Turns L3/L4 podcast and mentorship picks into one human-sounding opening
hook per person, grounded in a real public artifact, and lands it where
dispatch can pick it up as `{{outreach_hook}}`. Seven stations, specified in
`context/process/05-personalize.md`: intake, discover, identify, tier,
write, judge, stamp.

Every `python3 -m tools.research` subcommand is its own process. The only
thing that carries state from one invocation to the next is
`tools/research/runs/<run_id>/state.json` (`state.py`'s job) — a run is
resumable across however many `prepare`/`ingest` calls it takes to walk it
through each stage.

## Commands

```bash
python3 -m tools.research prepare --from context/strategy/data-hook-drafts-batch-4.json --label batch-4
# starts a fresh run: intake -> discover over the source file, then the requested
# stage's own prepare() ('identify' by default — the first stage a fresh run needs)

python3 -m tools.research prepare identify --run 2026-09-14-batch-4
# resumes an existing run and (re-)prepares just that one stage

python3 -m tools.research prepare write  --run RUN_ID --batch-size 10
python3 -m tools.research prepare judge  --run RUN_ID
# --batch-size N        people per model call. No CLI-wide default — an
#                       explicit N always wins, otherwise each stage's own
#                       prepare() default applies: identify 5 (its prompt
#                       carries every evidence hit's full text and hit 81 KB
#                       for 10 people, silently dropping the last one — see
#                       "things that will bite you again" below), write and
#                       judge 10 (no evidence text in either prompt, stayed
#                       under 3 KB for the same 10 people)
# --max-searches N      Exa search budget for the whole run, default 200 (prepare only)
# --max-searches-per-person N   per-person cap on discover's up-to-six query
#                        shapes, default 3 (was 4 until 2026-09-15's Exa
#                        spend cut — decisions.md 21:13; prepare only).
#                        Independent of the cap, discover also stops a
#                        person early once two shapes have already turned
#                        up strong evidence (a hit on their own domain, or
#                        a hit whose title names them directly) — enough
#                        evidence beats more evidence.
# --max-chars N          contents.text.maxCharacters sent to Exa per hit,
#                        default 900 (prepare only; was a hardcoded 1200)
# --contents-top-n N     numResults sent to Exa per search — the number of
#                        results that come back WITH contents text, since
#                        Exa returns contents for every result it hands back
#                        (prepare only, default 3, was 5 until 2026-09-15's
#                        Exa spend cut)
# --exa-target-usd-per-person N   target average Exa spend per person for
#                        the whole run, default 0.20 (prepare only).
#                        discover() tracks the running average exa_usd per
#                        person processed so far; once at least 5 people
#                        are done and that average tops this target, every
#                        remaining person in the run is downshifted to
#                        numResults=2 and a 2-search-per-person cap,
#                        regardless of --contents-top-n / --max-searches-
#                        per-person — a one-way latch for the rest of the
#                        run, never a step back up even if the average
#                        later drops. `prepare`'s own summary line
#                        (`exa: $X.XX total, $Y.YYY/person (target
#                        $0.20), adapted at person N` or `not adapted`)
#                        always says whether it fired.
# --offline             discover with no live Exa calls (fixtures/tests)
# --no-attio            intake skips the Attio read-only enrichment pass (prepare only)

python3 -m tools.research ingest identify tools/research/runs/RUN_ID/responses/identify-01.json --run RUN_ID
python3 -m tools.research ingest write    tools/research/runs/RUN_ID/responses/write-*.json     --run RUN_ID
python3 -m tools.research ingest judge    tools/research/runs/RUN_ID/responses/judge-01.json     --run RUN_ID
# parses one stage's model response file(s) back into state.json — one file per
# batch prepare() wrote a prompt for (a shell glob works when a stage ran more
# than one batch); each file is the single {"stage":...,"batch":n,"people":[...]}
# object the prompt asked the model to write, never a hand-wrapped list

python3 -m tools.research stamp --run RUN_ID                 # dry run
python3 -m tools.research stamp --run RUN_ID --apply          # the only thing that writes to Attio
python3 -m tools.research stamp --run RUN_ID --snapshot context/strategy/data-hook-drafts-<label>.json
# --snapshot PATH        also write the review-artifact JSON to PATH (never auto-written
#                        without this flag — see "things that will bite you again" below)

python3 -m tools.research report --run RUN_ID                 # re-render the run report, no new work

python3 -m tools.research acceptance --run RUN_ID --against context/strategy/data-hook-drafts-batch-4.json
# a QUALITY GATE, not a reproduction test (decisions.md 2026-09-15 16:00):
# PASS needs every stage this run persisted a report for to balance, every
# person who reached judge to have ended judged/stamped (after rewrites),
# distinct openers, and no company named. Artifact/angle overlap against
# the approved answer key is still computed and shown in acceptance.md as
# reported numbers only ("overlap with batch 4: artifact 3/10, angle
# 0/10") — angles are a deterministic whole-batch allocation from artifact
# kinds, so matching the approved batch's angle is coincidence, not
# signal. Never writes to Attio. Prints the stage table, all four gate
# results and the verdict line; exits 1 on FAILED.
```

Model calls for identify/write/judge are never made by this tool — it only
prepares prompt files and parses response files. See "the model tail" below.

## Listings (account facts before allocation)

Spec: `context/process/16-research-driven-allocation.md` (R1 facts file, R5
listing researcher). Separate runs from the hook pipeline, same model tail.

```bash
python3 -m tools.research listings prepare --accounts FILE --label L   # CSV / plan JSON / facts-needed JSON
python3 -m tools.research listings ingest tools/research/runs/RUN_ID/responses/listings-*.json --run RUN_ID
```

- `prepare` writes one prompt per 5 accounts (`prompts/listings-NN.md`, the
  full research method + the exact response path); a subagent researches
  with Exa and writes `responses/listings-NN.json`. No network from Python.
- `ingest` writes the R1 facts file `runs/<run_id>-facts.json`
  (`facts.py`: `load_facts`, `facts_for`, `write_facts`,
  `ACCOUNT_FACT_NAMES`) and `runs/<date>-<label>-listings-ingest.json`.
  The planner reads the facts file as plain JSON: its shape is the contract,
  validated on write and on load.
- Ledger stage `listings`, one row per account. Passed = got a
  `listing_category` (with_days / no_days / none all pass). Stops:
  `not_needed`, `bad_input`, `duplicate` (prepare, carried into ingest),
  `no_response`, `bad_shape`. Weak evidence never stops an account, it
  lowers the category with a flag: `unsupported_days` (no signal, under 30
  days, no source URL, or an apartment-community operator) and
  `unattributed` -> no_days; `too_old`, `not_live`, `no_name`, `no_source`
  -> none.
- The days window is 30 to 69 (`MIN_DAYS`, `MAX_DAYS`). The researcher picks
  the oldest live listing up UNDER 70 days, never an older one, not even by
  name: a listing up 70+ days may be abandoned or unleasable (Luka,
  2026-10-06). `decide()` enforces it on every claim, with_days or no_days:
  age = today minus `listed_date`, else `days`; 70+ -> none with `too_old`.
  An undated listing is still `no_days`.
- When the response gives `listed_date`, Python recomputes the days from it
  and ignores the model's arithmetic (`days_recomputed` flag if off by >1).
- Facts expire `found_at + 2 days` (the run's today). Run listings inside
  the same loop run as dispatch.

## Sales openers (one personalized line per sales email)

Luka, 2026-10-06; rules in the outreach-hooks section "The opener variable".
Reads the listings facts file, same model tail, its own runs.

```bash
python3 -m tools.research openers prepare --facts FACTS.json --people PLAN.json --label L [--copy COPY.json] [--today D]
python3 -m tools.research openers ingest tools/research/runs/RUN_ID/responses/openers-*.json --run RUN_ID
python3 -m tools.research openers stamp --run RUN_ID            # dry: prints what would be written
```

- `--people`: plan JSON (`picks`) or CSV (record_id, account_id, first_name,
  job_title, persona, company_domain, campaign). `--facts` repeats; values
  come from `facts.facts_for_files` (expiry and the one-listing-set rule
  are never re-implemented here). `--copy`: `{use_case or campaign id: body}`,
  looked up by use_case, then each campaign id.
- Stops at prepare (carried into ingest): `bad_input`, `duplicate`, `held`
  (a pick with `hold` true; `queued` true is the normal case: in the Campaign queue), `not_sales` (another lane: a sales opener must never
  overwrite a podcast/mentorship hook), `not_email` (a `channel: LinkedIn`
  pick: its copy uses only `outreach_hook`, the hook pipeline's), `no_email`
  (empty `email` and `needs_contact` true: no address to send to; a CSV row
  without these columns passes), `no_listing` (category none,
  missing or expired: the person goes to content). At ingest: `no_response`,
  `bad_shape`, `em_dash`, `too_long` (>2 sentences or >45 words),
  `discovery_verb` (human-copy's full list incl. read and "caught my
  attention/eye"), `missing_listing`, `invented_number` (a digit run in no
  fact value or evidence for the account; street numbers and "2-bed" count),
  `question` (any "?": the body asks the one question), `level_detail` (an
  L2/L1 opener with a digit outside the listing name, or how-long words:
  since, days, weeks, months, a month name, price cut/drop; Luka 2026-10-06,
  leasing managers and agents get the light fact only).
  Flags: `same_shape` (first 3 words shared in a batch), `no_copy`.
- `ingest` writes `runs/<run_id>-openers.json` (passed rows only).
- `stamp` writes `outreach_hook` = the opener EXACTLY as written (never
  `stamp.lowercase_first`: a sales opener is its own paragraph) and
  `hook_status = draft`. Dry builds no Attio client; only `--apply` calls Attio.
  A LinkedIn pick (channel in the run state, or in the plan file named by
  `state['source']`) stops `stamp:not_email` and is never written.

## Module map

| Module | Stage(s) | Owner | Notes |
|---|---|---|---|
| `state.py` | — | Unit A | `RunDir` (the run directory + `state.json`), `Person`, `stop_row`, `open_run`/`find_run` |
| `intake.py` | 1 intake | Unit A | source parsing (`hook_snapshot` / `person_list` / `id_list`), Attio read-only enrichment, the intake ledger stage |
| `exa.py` | — | Unit A | the Exa client, offline mode, per-run search budget |
| `discover.py` | 2 discover | Unit A | the six query shapes, evidence pack build + write |
| `identify.py` | 3 identify | Unit B | prompt/response for identity + artifact pick |
| `tier.py` | 4 tier | Unit B | podcast vs mentorship, the 50/50 lane balance |
| `angles.py` | — | Unit B | the angle catalog, `assign_angles` (whole-batch assignment before writing) |
| `write.py` | 5 write | Unit B | prompt/response for the hook itself |
| `judge.py` | 6 judge | Unit B | `regex_judge`, `opener_key`, prompt/response for the model pass |
| `stamp.py` | 7 stamp | **this unit** | Attio write + the `data-hook-drafts` snapshot |
| `acceptance.py` | — | **this unit** | quality gate (balance + judge pass + openers + no company) against a run, batch-4 overlap reported only, + `acceptance.md` |
| `facts.py` | — | listings | R1 facts file: schema, `load_facts` / `facts_for` / `write_facts`, `ACCOUNT_FACT_NAMES` |
| `listings.py` | listings | listings | R5 listing researcher: accounts in, prompts out, responses in, facts out |
| `openers.py` | openers, stamp | openers | sales openers: facts + picks in, prompts out, responses in, checks, openers file, Attio stamp |
| `reasons.py` | all | shared | the closed reason vocabulary, `reasons.ledger()` |
| `__main__.py` | — | Unit A | the CLI wiring above |
| `test_research.py` | — | **this unit** | the one aggregator the wave gate runs |

## The ledger and the run report

Same law as `tools/ingest` (`context/process/e2e-tests.md`): `arrived =
passed + stopped`, every stop a code from `reasons.REASONS`, every run
writes `tools/research/runs/<date>-<label>-<cmd>.json` via
`tools.ingest.report.write_report` (imported, never copied — same as
`ledger.py`). The seven stages — `intake, discover, identify, tier, write,
judge, stamp` — are `reasons.RESEARCH_STAGES`; `reasons.ledger()` is the one
constructor every module in this package uses, so the vocabulary can never
drift between a stage's own module and the CLI that runs it.

## The model tail — no API key in this repo, by design

Identify, write and judge never call a model from Python. Each exposes
`prepare(run, state, *, batch_size=...) -> list[str]` (default 5 for
identify, 10 for write and judge — see the `--batch-size` note above;
writes prompt files, returns their paths, no network) and `ingest(run, state, responses, stage)
-> dict` (reads response JSON files already written to disk, applies the
stage's stops/flags, never touches a model). The model work itself runs
inside a Claude Code subagent reading the prompt file and the two skills it
names (`outreach-hooks`, `human-copy`), which then writes its answer to the
exact response path the prompt specifies. This is Luka's constraint: this
tool never holds a model API key. It is also the difference between this
package and `tools/ingest/llm.py`, which does call OpenRouter directly —
that tail is optional and cheap; this one is where the actual copy gets
written, and it stays inside the same subsidized Claude Code session doing
the orchestrating.
