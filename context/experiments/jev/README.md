# Jev as a typed decision layer — experiment, 2026-09-17

**Question:** can TypeSafe Jev sit on the leftover-English tail of gtm-hub
(title classify, identify, judge) without replacing the lookup tables, and
does it produce the same decisions as the current OpenRouter / Sonnet path
on **read data**?

**Answer, measured:** title tail, almost — same Attio options when Jev
answers, more blanks, ~5× faster, zero type errors. Identify and judge,
no — same typed schema, different choices. Jev over-calls identity
collisions, does not recover Sonnet's artifact kinds, and would pass hooks
Sonnet marked rewrite. Regex still gates.

This folder is the trial: the write-up, the row-level CSVs, and copies of
the three ingest run reports. The client and harness stay with the tools:

| Piece | Path |
|---|---|
| TypeSafe client | `tools/ingest/jev.py` |
| Live harness | `tools/ingest/bench_jev.py` |
| Offline tests | `tools/ingest/test_jev.py` (10 cases) |
| Title-tail seam | `tools/ingest/llm.fill_tail(..., classifier=)` + `ingest.run --classifier jev` |
| Identify seam | `tools/research/identify.decide()` |
| Judge seam | `tools/research/judge.decide()` |
| Canonical run reports | `tools/ingest/runs/2026-09-17-jev-bench*.json` |
| This folder's copies | [`runs/`](runs/), [`data/`](data/) |

Nothing in this trial wrote to Attio (`applied: false`, `Attio(dry_run=True)`).
The TypeSafe key lived in the environment only and was scrubbed out of skip
reasons so it cannot land in a report.

---

## 1. Verdict in one table

**VERIFIED** 2026-09-17, live Attio + real finder rosters + stamped research
runs. Canonical report: [`runs/2026-09-17-jev-bench-jev.json`](runs/2026-09-17-jev-bench-jev.json).
Live model id returned by the API: `jev-1.13.0` (requested `jev-latest`).

| Station | Sample | Existing path | Jev | Same output? |
|---|---|---|---|---|
| classify (title tail) | **187 unique titles** (100 live Attio people + 87 finder). 141 regex-complete, **46 tail** | Regex 59% seniority / 73% role vs stored Attio labels. OpenRouter on the tail: 46/46 resolved, **91% seniority (21/23) / 73% role (32/44)**, 60.7s, 0 type errors | 44/46 resolved, 2 abstain, 0 type errors, **12.1s**. Vs Attio: **78% seniority (18/23) / 61% role (27/44)**. When both answered: matched OpenRouter **38/39 seniority, 35/37 role** | **Yes, when it answers.** Completeness is the difference, not the label. |
| identify | 20 unique people — every stamped `identify-01.json` on disk | Sonnet schema 20/20 | Schema 20/20, 4.93s, $0.0028. Identity **12/20 (60%)**. Kind **1/20 (5%)**, and **0/11** on confirmed=confirmed rows. Title match 18/20 | **No.** Same enum, different person / artifact calls. |
| judge | 28 unique hooks across those runs | regex flagged 2; Sonnet 19 rewrite / 9 pass; 27/28 regex-clear after Sonnet | Schema 28/28, 6.50s, $0.0010. Jev 10 rewrite / 18 pass. Verdict **17/28 (61%)**. 10 Sonnet-rewrite hooks Jev would pass. Regex still forced rewrite on the 2 flagged hooks | **No.** Same enum, Jev is more lenient. |

Identify / judge cannot hit n=100: only 20 unique stamped identify responses
and 28 judge responses exist on disk. The 100-title floor applies to classify,
which is the station with a live Attio population.

---

## 2. Why this was tried

gtm-hub already has a rule for leftover English: **table first, model for
the tail**. Paying per row for an answer a regex already knows is the
thing to avoid. On a real Ample Leads file that meant 1,992 of 1,995 titles
resolved with no network call.

The tail still goes to a chat model:

1. **Title classify** — OpenRouter JSONL (`tools/ingest/llm.py`, batch 60)
   fills `seniority` / `role_type` the lookup table in `enrich.py` left blank.
2. **Identify** — a Hive prompt-file worker (Sonnet) returns
   `confirmed|collision|unknown`, an artifact kind, and free-text
   `what` / `theme` / `provenance`.
3. **Judge** — `regex_judge` first, then Sonnet pass/rewrite, then
   `regex_judge` again on whatever came back.

Jev is a decision engine, not a chatbot. The bet was: wrap the tables,
replace the *chat-shaped* tail, keep deterministic code. Constraints the
trial held:

- Never overwrite a regex / table answer.
- Jev does not generate text (no hook rewrite, no theme, no `what`).
- No auto-merge. Facts stay in Attio; lookups stay in the planner.
- Stdlib ingest. `Attio(dry_run=True)` is the constructor default.
- Real / read data, not fixtures. Sample floor 100 unique titles.

---

## 3. What TypeSafe Jev is

**VERIFIED** from TypeSafe's own pages, fetched 2026-09-17:
[typesafe.ai](https://typesafe.ai),
[launch post 2026-09-15](https://typesafe.ai/blog/introducing-system-one-models-and-jev),
[evals.typesafe.ai](https://evals.typesafe.ai/).

TypeSafe is a lab (Diogo Almeida, Erik Gafni, Sasha Sheng) shipping a
model class they call **System One** — named after Kahneman's System 1,
trained with **Reinforcement Learning for Calibrated Decisions (RLCD)**
instead of RLHF. Jev is the first public model. The interface is
deliberately not chat:

> unstructured state in, typed probabilistic decisions out.

Three primitives (their names, used as-is in `jev.py`):

| Primitive | What it returns |
|---|---|
| **Choice** | one option from a set you defined, plus per-option probabilities and a confidence |
| **Score** | a rating against ordered levels, plus distribution and confidence |
| **Noul** | P(yes) on a boolean question |

Questions on the same `state` run in parallel. The model cannot emit a
value outside the schema you sent — TypeSafe's "zero type errors" claim
is a structural guarantee, not an eval score. It also cannot generate
strings: no prose, no rewrite, no explanation. That is the product, not
a missing feature.

First-party published numbers (TypeSafe, 2026-09-15; **CLAIMED** by them,
**VERIFIED** for price/latency on our calls — see §8):

| | TypeSafe published | This trial |
|---|---|---|
| Input | $0.042 / million tokens | used as `INPUT_USD_PER_MTOK` in `jev.py` |
| Output | free (unmetered) | — |
| End-to-end | 70–500 ms | probe 0.285 s; classify average ~263 ms/title over 46 sequential calls |
| Endpoint | `POST https://api.typesafe.ai/v1/systemone` | same, `Authorization: Bearer TYPESAFE_API_KEY` |
| Model | `jev-latest` | requested `jev-latest`; API returned `jev-1.13.0` |
| Choice cardinality | up to 255 (launch post) | our enums are 5–10 options plus `unknown` |

TypeSafe's own workflow evals compare models against a consensus of
frontier LLMs, not against verified ground truth. Independent recaps
(Every, via third-party write-ups) reported the speed/cost claims
surviving contact and accuracy sitting a notch below the frontier, on
small samples. We did not take those as evidence for gtm-hub. This
folder is the gtm-hub evidence.

**Not independently verified here:** context-window size (~32k appears in
third-party recaps, not in the launch post we fetched). Treat as
**CLAIMED**.

Jev is not deterministic. Similar inputs tend to similar answers
(TypeSafe's wording); it is not a lookup table.

---

## 4. Why not replace the regex

A deterministic classifier that already knows `VP of Leasing` is
`VP/Director` + `Leasing` is cheaper, faster, and not calibrated-guessing.
Jev around the table, not instead of it, was the design:

```
title  →  enrich.classify (regex)  →  complete?  →  write
                                      ↓ no
                                 fill_tail (OpenRouter or Jev)
```

The same wrap on judge:

```
hook  →  regex_judge  →  findings?  →  force rewrite in code
                         ↓ none
                    Jev pass/rewrite (no generated hook)
                         ↓
                    regex_judge again on whatever ingest kept
```

Offline test `test_regex_not_replaced` asserts a title the table answers
is still the table's answer even if a fake Jev would disagree.
`test_judge_decide_fake` asserts regex findings beat a Jev pass.

---

## 5. The three seams that were wired

### 5.1 Title tail — `llm.fill_tail`

`fill_tail` already had an injection seam (`classifier=`), the same one
`tools/finder/rank.classify_tail` uses. `ingest.run --classifier jev`
swaps OpenRouter for `jev.classify_titles`. Only blanks fill. One System
One call per leftover title, two Choice questions on the same state
(`seniority`, `role_type`). Options are exactly Attio's closed lists
plus `unknown`.

Attio seniority: `Owner/Founder`, `C-suite`, `VP/Director`, `Manager`, `IC`.

Attio role: `Executive / Owner`, `Operations`, `Sales & BD`, `Finance`,
`Property Management`, `Leasing`, `Maintenance / Facilities`,
`Admin / Office`, `Other`.

`picked(..., min_confidence=0.5, allow=...)` drops `unknown`, low
confidence, and any value Attio would reject. A dropped value is a
blank, not a write.

### 5.2 Identify — `identify.decide`

The Hive worker still writes prompt files and parses Sonnet JSON. The
new `decide()` is a typed half for the fields the ingest schema actually
branches on:

- Choice `identity`: `confirmed | collision | unknown`
- Noul `company_matches`, `city_matches`, `title_matches`
- Choice `artifact_kind`: `podcast | interview | news | linkedin | award | about | video | none`
- Choice `artifact_hit`: index into the evidence pack (cap 12) or `unknown`

`what`, `theme`, `provenance` stay empty — Jev cannot generate them.
`url` / `title` / `published` are copied from the chosen hit so ingest
still has a pointer. If identity is not `confirmed`, kind is forced to
`none` and the hit is dropped **in our code**, not by Jev. A skipped or
low-confidence call returns identity `unknown`.

### 5.3 Judge — `judge.decide`

Choice `verdict`: `pass | rewrite`. Noul `specific`, `voice`, `diverse`.
`hook` is always `""`. Ingest then keeps the original hook and re-runs
`regex_judge`. Regex findings force `rewrite` in code even if Jev says
pass.

Jev cannot produce a corrected hook. A `rewrite` verdict without a new
hook is a stop-for-review, not a silent fix. That is a real capability
gap against Sonnet, which returns a rewritten string.

---

## 6. Method

Harness: `python3 -m tools.ingest.bench_jev`. Dimensions, same sample
each time:

| Dimension | How it is counted |
|---|---|
| Accuracy vs stored labels | classify: Attio `seniority` / `role_type`. identify/judge: the stamped Sonnet response, not a human gold set |
| Speed | wall clock around the model call |
| Cost | TypeSafe `usage.input_tokens` × $0.042 / MTok (identify & judge). Classify USD was not summed in the harness (see §8) |
| Schema validity | value ∈ Attio / ingest enum |
| Blanks / abstain | no value after `picked()` |
| Type errors | a value the enum would reject (should be 0 if `picked` works) |

**Not mock data.** Catchall / `*.test` finder domains are skipped.
Identify / judge rows come from real research run packs
(`2026-09-15-batch-4-acc` first, then every other run with a stamped
`identify-01.json`, de-duped by person key).

Sample construction for classify:

1. Page live Attio people (`job_title` not empty, prefer `seniority`
   not empty) until 100 unique titles. Half the requested n is reserved
   for regex-incomplete titles so the tail is not drowned by `Owner`.
2. Fold in real finder `*-people.csv` titles.
3. Pad from other finder rosters until `--min-n` (default 100).

Three successive live runs, all dry:

| Report | When | Jev | Classify n | Notes |
|---|---|---|---|---|
| [`runs/2026-09-17-jev-bench.json`](runs/2026-09-17-jev-bench.json) | 05:55Z | skipped (no key) | 62 | One Attio page. Identified the key gap. |
| [`runs/2026-09-17-jev-bench-100.json`](runs/2026-09-17-jev-bench-100.json) | 06:02Z | skipped (no key) | **187** | Floor raised to 100. Existing-path numbers only. |
| [`runs/2026-09-17-jev-bench-jev.json`](runs/2026-09-17-jev-bench-jev.json) | 06:08–06:10Z | **live `jev-1.13.0`** | **187** | Both halves. This is the comparison. |

A one-title probe before the third run: `Chief Financial Officer` →
C-suite (conf 1.0) + Finance (conf 1.0), 0.285s, 778 input tokens,
~$3.3e-5. Skip reason `None`.

Offline: `python3 -m tools.ingest.test_jev` — 10 cases, no network.
`python3 -m tools.ingest.test_ingest` and
`python3 -m tools.research.test_judgment` still pass on this branch.

---

## 7. Classify results (n=187, tail=46)

Row-level: [`data/classify-all.csv`](data/classify-all.csv) (187),
[`data/classify-tail.csv`](data/classify-tail.csv) (46).

**VERIFIED** from `jev-bench-jev`:

| | Regex (all labeled) | OpenRouter (tail only) | Jev (tail only) |
|---|---|---|---|
| Resolved | 141/187 complete | 46/46 | 44/46 |
| Blank | — | 0 | 2 titles fully blank |
| Type errors | — | 0 | 0 |
| Seconds | — | 60.7 | 12.1 |
| Seniority vs Attio | 58/98 (59%) | 21/23 (91%) | 18/23 (78%) |
| Role vs Attio | 135/184 (73%) | 32/44 (73%) | 27/44 (61%) |
| Seniority among answers | — | 21 agree / 0 abstain / 2 wrong | 18 agree / 4 abstain / 1 wrong |
| Role among answers | — | 32 agree / 0 abstain / 12 wrong | 27 agree / 9 abstain / 8 wrong |
| Head-to-head vs OpenRouter | — | — | seniority 38/39, role 35/37 |

Read of those numbers:

- **When Jev speaks, it says almost the same thing OpenRouter says.**
  38/39 seniority, 35/37 role.
- **Jev abstains more.** Completeness vs Attio therefore looks worse
  (78/61 vs 91/73) even though, *among answers*, Jev was wrong less
  often on role (8 vs 12) and only once on seniority.
- The one seniority "wrong" is `Facility CIO`: Attio stores `IC`, both
  models say `C-suite`. **CLAIMED** Attio is the one that's off; not
  adjudicated.
- Regex already covers 141/187 titles. The model only sees 46. That is
  the wrap working.

Two full abstains:

| Title | Attio | Regex | OpenRouter | Jev |
|---|---|---|---|---|
| CRO Dental Peeps Network | IC / Sales & BD | C-suite / — | C-suite / Other | — / — |
| AGM | — / Operations | — / — | VP/Director / Operations | — / — |

`CRO` is Chief Revenue Officer in the table's world and a dental-network
role in Attio's. Jev refused to pick. OpenRouter followed the acronym.
Whether that is a feature depends on whether you would rather leave a
blank than write C-suite onto a row Attio has as IC.

Other tail disagreements (Jev vs OpenRouter or a blank) are in
[`data/classify-tail.csv`](data/classify-tail.csv). Typical pattern: Jev
fills seniority and leaves role blank on titles like `CTO`, `Project
Manager`, `Guest Services Manager`, `Branch Manager/avp` — function is
the harder Choice, and the 0.5 floor drops it.

OpenRouter is one JSONL batch of 46 titles (~61s). Jev is 46 sequential
HTTP calls (~12s, ~263 ms each). We did not parallelize. TypeSafe's
own API parallelizes *questions* on one state, not titles.

Classify USD was not accumulated in the harness. **Estimated** from the
probe (778 input tokens/title × 46 × $0.042/MTok) ≈ $0.0015 for the
tail. Identify + judge USD **VERIFIED** from the API usage field.

---

## 8. Identify results (n=20)

Row-level: [`data/identify.csv`](data/identify.csv).

Runs folded in, batch-4-acc first, keys de-duped:
`2026-09-15-batch-4-acc`, `b1-rehearsal-2`, `cohort-b1`,
`cohort-b1-r2`, `loop-e2e-dry-2-b1`, `loop-e2e-dry-b1`.

| | Sonnet (stamped) | Jev |
|---|---|---|
| Schema-valid identity | 20/20 | 20/20 |
| Identity agree | — | **12/20 (60%)** |
| Kind agree | — | **1/20 (5%)** |
| Title-matches agree | — | 18/20 |
| Seconds / USD | (prior Hive run) | 4.93s / $0.00277192 |
| Skipped | — | 0 |

Identity pairs:

| Sonnet → Jev | n |
|---|---|
| confirmed → confirmed | 11 |
| confirmed → collision | 7 |
| confirmed → unknown | 1 |
| collision → collision | 1 |

Jev calls collision 8 times; Sonnet called it once. The unknown row
(`1fc78ca5-…`) came back at confidence 0.31, below the 0.5 floor, so
`picked()` returned `unknown`. That is the abstain rule doing what it
was written to do.

Kind among the 11 confirmed=confirmed rows: **0/11 agree.** Jev's kinds
on those rows were `none` or `linkedin` (once `award`, once `news`)
against Sonnet's `news` / `about` / `podcast` / `interview` / `linkedin`.
The single kind-agree in the 20 is `none→none` on the confirmed→unknown
row, which is not a recovered artifact.

Part of the kind gap is **our code**: `if identity != "confirmed": kind = "none"`.
That explains every collision/unknown row. It does not explain the 11
confirmed=confirmed mismatches. Two likely causes, neither measured
apart:

1. The `artifact_kind` criteria in `identify._identify_questions` are
   the kind names themselves (`{k: k for k in ARTIFACT_KINDS}`). That
   is a weak Choice. Sonnet's prompt has the outreach-hooks skill and
   800 chars of hit text.
2. Jev cannot write `theme` / `what`. Identify as a *station* is half
   generative. The typed half is "is this the same person, and which
   hit." The generative half is "what is the story." We only compared
   the typed half, and even that did not match.

Ground truth here is Sonnet, not a human. 60% identity agreement means
"disagrees with the worker we already accepted," not "wrong about the
person." Adjudicating the 7 extra collisions is future work, not done.

---

## 9. Judge results (n=28)

Row-level: [`data/judge.csv`](data/judge.csv).

| | Sonnet | Jev |
|---|---|---|
| Schema-valid verdict | 28/28 | 28/28 |
| rewrite / pass | 19 / 9 | 10 / 18 |
| Verdict agree | — | **17/28 (61%)** |
| Regex findings (pre-model) | 2 | 2 (forced rewrite in code) |
| Seconds / USD | (prior Hive run) | 6.50s / $0.00101114 |
| Skipped | — | 0 |

Verdict pairs:

| Sonnet | Jev | n |
|---|---|---|
| rewrite | rewrite | 9 |
| pass | pass | 8 |
| rewrite | pass | **10** |
| pass | rewrite | 1 |

The 10 Sonnet-rewrite / Jev-pass hooks are the story. Regex had not
flagged them. Sonnet wanted a corrected string; Jev's Nouls did not
cross the 0.5 "not specific / not voice / not diverse" line, so
`decide()` returned pass and an empty hook. Ingest would keep the
original. Examples (original hooks, truncated):

- `john@jdpropmgmt.com` — about-page bio, "would love to hear what you make of all the ai stuff"
- `laurie.lyons@ellironres.com` — Property Playbook episode, early-career misstep
- `1fc78ca5-…` — LinkedIn, HOA board, child with autism (capitalised "That" — Sonnet rewrite; Jev pass; regex did not fire)

The one reverse miss: `eyal@dvoralife.com`, Sonnet pass, Jev rewrite
with `judge:not_specific`.

The two regex-flagged hooks (`tom@incityinc.com` and
`5ac386eb-…`) were rewrite on both sides. **VERIFIED** the table still
beats a Jev pass.

Jev cannot write the rewrite. Comparing verdicts is fair. Comparing
hook quality is not possible — there is no Jev hook. A production swap
that used Jev as the *only* judge would turn "rewrite" into
stop-for-review rather than an automatic corrected string. That is a
different station, not a drop-in.

---

## 10. "Same output basically?"

Asked after the live run. The precise answer:

- **Title tail: yes, when Jev answers.** The options written to Attio
  would be the same 38/39 + 35/37 times. The pipeline would leave more
  blanks for review (`CRO Dental Peeps Network`, `AGM`, plus partial
  role abstains).
- **Identify: no.** 8 extra collisions, 0 recovered artifact kinds on
  the rows both called confirmed. Downstream hook writing would see a
  different `artifact.kind` and often no URL.
- **Judge: no.** 10 hooks that today get a Sonnet rewrite would pass
  through with the original text.

Schema match is not decision match. Jev's whole pitch is "you will
never parse a string." We never had to. The *choices* still diverged
where the task is closer to reading a pack of web hits or judging
prose than mapping a job title onto a 5×9 grid.

---

## 11. What we did not try

- Replacing `enrich.classify` or `regex_judge` with Jev. Out of scope
  by design; the wrap is the point.
- Generating hooks, themes, or `what` with Jev. Impossible; the model
  has no string output.
- Parallel title calls. Sequential 46 × ~263 ms was already 5× OpenRouter.
- Human gold labels on identify / judge. Sonnet is the reference.
- Niche classification. Deliberately not on the cheap / fast tier in
  this pipeline (multi-select; qwen3.7-flash was 79% vs Sonnet 5 on
  8,386 already-classified companies). Not re-run here.
- Production `--classifier jev` on an ingest that writes. Dry-run only.
- Cost at fleet volume. Identify+judge on 48 people was $0.0038. Title
  tail estimated ~$0.0015. **CLAIMED** cheap enough to ignore at current
  file sizes; not a budget model.

---

## 12. Recommendation

Keep the tables. Keep `regex_judge`.

**Title tail is the fit.** Optional `--classifier jev` is already wired.
It is the same Attio write with more review blanks and much less waiting.
Swap it in for files where the regex miss rate is the current 46/187
shape and an OpenRouter round-trip is the thing you are paying for.

**Do not swap identify or judge onto Jev as they stand.** The typed
schema holds; the decisions do not match the accepted worker, and
identify still needs a generative pass for `theme` / `what`. A later
trial could (a) write real Choice criteria for artifact kind instead of
`{k: k}`, (b) adjudicate the extra collisions against a human, (c) use
Jev only as a pre-gate ("is this even the same person") and leave kind
+ theme on Sonnet.

The client stays optional by construction. No `TYPESAFE_API_KEY` and
every call is a skip, same as no `OPENROUTER_API_KEY`.

---

## 13. How to reproduce

Needs `ATTIO_API_KEY`, `OPENROUTER_API_KEY`, `TYPESAFE_API_KEY` in the
environment. Never commit the TypeSafe key. Skip reasons run through
`jev._scrub`.

```bash
python3 -m tools.ingest.test_jev
python3 -m tools.ingest.bench_jev --min-n 100 --label jev-bench-jev
```

`--no-jev` / `--no-openrouter` / `--no-attio` isolate halves. The
harness pages Attio read-only and never calls `merge` / `create`.

Offline, no keys:

```bash
python3 -m tools.ingest.test_jev
python3 -m tools.research.test_judgment
```

---

## 14. Code map

| File | What it does in this trial |
|---|---|
| `tools/ingest/jev.py` | stdlib `POST /v1/systemone`. `ask`, `choice`/`noul`/`score`, `classify_titles`, `ABSTAIN_CONFIDENCE=0.5`, `UNKNOWN`, `_scrub` |
| `tools/ingest/bench_jev.py` | live sample + comparison. Default `--min-n 100` |
| `tools/ingest/llm.py` | `fill_tail(..., classifier=)` injection seam |
| `tools/ingest/run.py` | `--classifier {openrouter,jev}` |
| `tools/ingest/enrich.py` | regex table. Not modified for Jev |
| `tools/research/identify.py` | `decide()` typed identity/kind/url |
| `tools/research/judge.py` | `decide()` pass/rewrite; regex findings force rewrite; hook always empty |
| `tools/ingest/test_jev.py` | 10 offline cases including the 100-title finder floor and key-scrub |
| `tools/research/test_judgment.py` | `test_jev_decide` |

---

## 15. Sources

**First-party TypeSafe (fetched 2026-09-17):**

- https://typesafe.ai — product page, $42/B input tokens, "not chat"
- https://typesafe.ai/blog/introducing-system-one-models-and-jev — 2026-09-15 launch, RLCD, primitives, 70–500 ms, $0.042/MTok, output free, cardinality 255
- https://evals.typesafe.ai — workflow evals (Noul / Choice / Score; consensus labels, not ground truth)
- https://typesafe.ai/manifesto — "Build Prod, Not God"

**This repo, measured 2026-09-17:**

- [`runs/2026-09-17-jev-bench.json`](runs/2026-09-17-jev-bench.json) — n=62, Jev skipped
- [`runs/2026-09-17-jev-bench-100.json`](runs/2026-09-17-jev-bench-100.json) — n=187, Jev skipped
- [`runs/2026-09-17-jev-bench-jev.json`](runs/2026-09-17-jev-bench-jev.json) — n=187, both halves live
- [`data/classify-tail.csv`](data/classify-tail.csv), [`data/identify.csv`](data/identify.csv), [`data/judge.csv`](data/judge.csv)

**Constraints that are ours, not TypeSafe's:** table-first, never overwrite
regex, no generated text, no auto-merge, facts in Attio, dry-run default,
stdlib ingest, confidence floor 0.5 implemented in `picked()`. TypeSafe
documents calibrated confidence; the 0.5 cut is our policy
(`ABSTAIN_CONFIDENCE`), tagged **VERIFIED** in code, not as a TypeSafe SLA.
