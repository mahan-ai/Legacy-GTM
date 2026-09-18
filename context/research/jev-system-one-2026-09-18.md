# Jev (TypeSafe System One) for gtm-hub — deep research (2026-09-18)

Question from Luka, off [@sarvagya_kul's thread](https://x.com/sarvagya_kul/status/2100980770206879849):
"400 companies and one candidate profile, 12 seconds, confidence scores,
mismatch detection, $0.0005" — can this replace parts of our GTM functions and
unlock new outreach capability?

Method: external research on Jev's contract, pricing, limits and independent
tests (TypeSafe's own docs are **blocked by this session's egress proxy**, so
every TypeSafe claim below is cited from a mirror — Cloudflare's model page,
Vercel's AI Gateway docs, the AI SDK provider docs, and four independent
hands-on writeups). Internal: an audit of every decision point in `tools/`.

Evidence tags: **VERIFIED** = we or a named third party ran it ·
**CLAIMED** = vendor's own number, not independently reproduced.

---

## Verdict

**Yes on the mechanism, no on "replace". Adopt Jev as a decision layer in three
named places, in shadow mode, and do not touch the send path.** Three reasons,
in order of weight.

**(1) The thing the tweet demonstrates is the thing we already do blind.**
"N companies × one profile → ranked fit + calibrated confidence + mismatch
detection" is node 2 of Find People (`02-find-people.md`) and node 4 of the
decision layer. **Coverage is not the problem** — that is the correction to make
first, because the "31% unmapped titles" figure in `02-find-people.md` is a
**2026-09-10 pre-tool measurement and is now stale**: `enrich.target_level` runs
at 99.4% coverage, the model tail resolves 12 of 12 titles per account for
**$0.0003**, and the per-account `unclassified_title` cut fell from 6.8 people to
1.8 (`tools/finder/CLAUDE.md`). **The problem is that none of it is measured and
none of it is gateable.** `tools/ingest/llm.py` returns a value or a `null`;
there is no accuracy check against ground truth after the bake-off, and no number
to threshold on, so there is no automatable middle between "trust it" and "a
human looks". Jev's whole product is that middle — and we already believe in it:
`tools/ingest/bench_models.py:8-12` scores candidate models on **over-confidence**
because "a model that is confidently wrong is worse than one that abstains."
That sentence is the Jev thesis, already written into our own bench harness.

**(2) Our real constraint is the usage window, not dollars.** The weekly Claude
Code usage limit killed a build wave at 8 of 91 agents on 09-16 and slipped
go-live a day (`loop-ledger.md`, 2026-09-17 07:01); batch 4's hook judge "died
at the session limit" (`05-personalize.md`). Every bounded judgement we move out
of a subsidized session and onto a $0.042/M endpoint is window we get back for
work only Opus can do. That is worth more to us right now than the ~$6/batch the
pipeline costs.

**(3) It is 3 days old, its benchmarks are its own homework, and it scores
*below* Opus 5 on them.** 67.8% vs Claude Opus 5's 73.1% on TypeSafe's own
four-workflow eval, against a reference policy built from other models rather
than ground truth (Kingy AI review; The Tech Society). It is early-access,
waitlisted, single-vendor, three days old, and the company says itself the
pricing may be subsidised. **Nothing on the send path, the suppression path, or
the ICP gate goes near it.** The correct posture is: shadow-mode it against our
own labels on the two classifiers where we already know we are weak, and keep
the existing logic in charge until the disagreement log says otherwise.

---

---

## 0b · Which of these actually books meetings

Asked by Luka, and it is the right filter. A meeting only ever comes from six
multipliers, and every item in this document has to name the one it moves:

```
meetings = accounts reachable
         x emailable people per account      (~2.6 measured)
         x sends that land                   (deliverability)
         x reply rate
         x share of replies that are positive
         x share of positives that become a meeting
```

**The honest starting point: we have sent nothing.** Zero meetings measured, no
email reply rate at all. The only reply evidence in the repo is **2 on 29 leads**
from the hand-built podcast batches, and **one of those two asked what the
company does rather than about the podcast** (`05-personalize.md`) — a frame
problem, not a targeting one. So everything below names a *lever*, not a
forecast. The pilot produces the first denominator; nothing here should be
prioritised on a predicted multiplier until it does.

| Lever | Items | Honest size of the effect |
|---|---|---|
| **Accounts reachable** | **C1** registry harvest, **C2** domain resolution | **The only item that can change the answer by a multiple.** We hold 1% of Texas's licensed firms and 9% of the national denominator. Every other lever is a percentage on a base this one sets |
| **Emailable people per account** | **B1**/**C7** classification, **B8** silent routing no-ops | Moves ~2.6 toward the ~4 the account cap allows. Bounded, but it compounds against C1 |
| **Reply rate** | **B6** fit-ranked accounts, **C3** intel mining, **B3** judge at full coverage, **B4** identity | The only lever on *quality*, and the one where the 2-on-29 evidence says we have a real problem to fix |
| **Positive share → meeting** | **B5** one reply classifier across three channels | Does not create replies. Stops us losing the ones we already earned — which, at 2 replies total, is currently the most expensive possible failure |
| **Nothing — they are instrumentation** | **C4** forecast funnel | Tells us which lever to pull next. Books zero meetings itself |
| **Nothing — they are insurance** | **C5** swarm guardrails, **C6** injection screening, **B7** dedupe | Protect against the one incident that costs every meeting at once: a mis-sent batch, a burned domain, an agent write nobody authorised |

**The prioritisation that falls out, and it is not the order of this document.**
C1 is the only multiple. B5 is the cheapest insurance on the scarcest asset we
have (a reply). B1 and C3 are the compounding percentages. C4, C5 and C6 are
real work that should never be justified by a meetings number — justify them as
what they are.

## 1 · What Jev actually is

Not a small LLM. It does not generate text at all. You send **state** (string,
JSON object or array) plus a map of **typed questions**; it returns one typed
answer per question, each with a probability distribution, evaluated in parallel
against the same state.

| Primitive | Question | Returns | Limits |
|---|---|---|---|
| **Noul** (`boolean` in the AI SDK) | Is this true? | a single probability 0–1. No separate confidence — the probability *is* the uncertainty | optional true/false criteria |
| **Choice** | Which one of these? | `choice`, `probabilities` for every option, `confidence` | **1–255 options** |
| **Score** | Where on this ordered rubric? | fractional `score` (can land between levels), `legend`, `probabilities`, `confidence` | **2–10 levels**, described as concrete situations not adjectives |

Three properties matter for us:

- **The answer cannot be outside the schema.** Structural, not empirical. This
  deletes a class of code we currently write by hand — `tools/ingest/llm.py`'s
  `# Never let a model invent an option Attio would reject` guard, its
  `strip("`")` fence-stripping, and its `except ValueError: pass  # one
  malformed line loses one title, not the batch`. All of that is JSON-coaxing
  that a typed endpoint makes unnecessary. **CLAIMED but structural**: it
  guarantees the *shape*, never the correctness. A billing ticket can still land
  in the technical bucket.
- **Questions are independent and parallel.** Adding a question costs its own
  tokens and almost no latency. TypeSafe calls asking everything up front
  "speculative fan-out"; their own cookbook reports 13 batched questions at
  **12.2× cheaper and 10× faster** than 13 sequential calls over a 53,777-char
  document (**CLAIMED**, most of the saving is sending the long state once).
- **Confidence is a first-class output, trained for.** RLCD
  ("Reinforcement Learning for Calibrated Decisions") optimises probabilities
  against outcomes rather than human preference, so confidence is meant to be
  meaningful *in aggregate*. **No published calibration metric against
  independent ground truth exists.** TypeSafe's own guidance is to set
  thresholds from your own labelled data.

### The numbers

| | Value | Tag |
|---|---|---|
| Price | **$0.042 / 1M input tokens, output free** | CLAIMED (vendor + Vercel Gateway list the same) |
| Latency | 70–500 ms end to end; ~100 ms typical | CLAIMED; MindStudio measured **92–214 ms** model-eval time over 8 requests — VERIFIED (third party) |
| Speed/cost vs frontier | "20–200× faster, 40–400× cheaper" | CLAIMED, vendor's own workflows, which they say sit at the high end |
| Accuracy | **67.8%** on TypeSafe's 4-workflow eval (711 cases) vs GPT-5.6 Sol 74.1%, **Claude Opus 5 73.1%**, GPT-5.6 Terra 67.8% | CLAIMED, and the "reference policy" is other models' average, not ground truth |
| Request budget | ~**32,000 tokens** (state + longest question); ~150k chars of English | CLAIMED (Cloudflare lists context window 32,000) |
| Rate limits | 250,000 tokens/sec, 1,200 req/min, "adjusting dynamically" during early access | CLAIMED |
| Version | `jev-latest` → `jev-1.13.0`; response reports the resolved id | VERIFIED (appears in every third-party response dump) |
| Availability | Early access, waitlist at typesafe.ai (reported 1–2 days); **or immediately via Vercel AI Gateway** | VERIFIED |

**Independent tests worth knowing.** 1,018 research papers classified over 24
topics for **$0.08 total, 256 ms median** (Hassan El Mghari, 1kpapers).
`rtrvr.ai` put Jev in a browser agent: LinkedIn and Amazon tasks finished **31%
and 43% faster** but cost **38% and 51% more**, because scoring large pages ate
the saving — a real, published negative result. Every's Mike Taylor: 777
judgements over 37 documents in under 0.7 s for ~$0.0025, catching 6 of 7
planted defects where Claude Fable 5.1 caught 7.

---

## 2 · Where it fits what we have built

I audited every decision point in `tools/`. They sort into three buckets.

### Bucket A — deterministic, and must stay that way

`tools/planner/route.py` (slice × lane → campaign id from the Campaigns tab),
`tools/planner/fill.py` (4 per account, distinct slices), `tools/ingest/qualify.py`
(the ICP gate over `icp.json`), `tools/ingest/preflight.py`, the account-state
table, the suppression freshness rules in the LinkedIn PRD §6.2, the ledger.

**Routing is a lookup, not a judgment** (`04-decision-layer.md` node 5). The
domain-learning safety rule is "a count, not a judgement" (`system.md` §3
station 5). These are correct as they are and Jev must not go near them — this
is precisely TypeSafe's own "if code can calculate the answer exactly, do not
call either model."

### Bucket B — where Jev is a genuine upgrade

| # | Decision | Today | Jev shape | Why it wins |
|---|---|---|---|---|
| **B1** | **Title → seniority + role_type** (the slice) | `tools/ingest/enrich.py:24-25` regex table, then `tools/ingest/llm.py` → OpenRouter `qwen/qwen3.7-flash`, JSONL prompt, temp 0, batches of 60. **Shared by `tools/finder/rank.py:174`**, so one change fixes ingest *and* roster ranking | one Choice over `SENIORITY` (5), one Choice over `ROLE_TYPE` (9), plus Nouls for the `target-roles.md` gate rules, all in one call per person | **Not coverage — calibration.** The tail resolves ~100% of what it is sent at $0.0003/account, but nothing measures whether it is *right*, and `rank.py:326-334` is reduced to a **binary** confidence proxy: it sorts `regex`-classified people ahead of `model`-classified ones for the same slot. That is a one-bit confidence signal already driving pick order — a calibrated probability is a drop-in upgrade to a mechanism that exists. And the gates in `target-roles.md` are semantic, not lexical: "Community Manager only at MF/HOA PM co", "Office Manager at ≤20-emp firms = L2–L3 ops lead", "reject CFA/AUM/fund profiles", "bare Service Manager = IT noise", "VP Real Estate = bank noise", "Managing Broker at sales brokerage = drop". A regex cannot read those; a Choice with the company record in `state` can. `enrich.py`'s own comments record the cost of trying: `c[eftoi]o` matched the "coo" in "coordinator" and **routed every Leasing Coordinator into executive campaigns** |
| **B2** | **Company → niche / sub_niche (multi-value)** | deliberately **not** automated. `llm.py`'s docstring: qwen3.7-flash 79%, qwen3-30b 64%, gemma-3-12b 33% against 8,386 Sonnet-classified companies, "all failing the same way — picking one value where two apply" | **not** a Choice. **One Noul per niche value**, fanned out in a single call: "does this company manage property for other owners?", "…operate as a real estate brokerage?", "…franchise?" | This is the highest-value finding in the audit. The measured failure is single-select collapse, and independent Nouls **structurally cannot** collapse two true values into one — each is its own probability. `kw.com` returns high on both franchise and brokerage instead of picking. It also fixes the `account-gap-strategy.md` denominator problem: 55 blank sub-niches, 238 ambiguous dual-niche firms, 254 blank `employee_range` |
| **B3** | **Hook judge** | `tools/research/judge.py`: regex for em dashes / banned tells / company names, then **one model pass per ten** — and in `context/process/workflows/daily-loop.js` the judge runs on **opus/high** for specificity, voice, angle diversity, hook×body coherence — and the same call also **rewrites** | Score per dimension + Noul per rule, per hook; **only failures go to Sonnet to rewrite** | The judge is two jobs welded together. Judging is bounded (Jev-shaped); rewriting is generation (LLM-shaped). Split them and every hook gets judged for ~$0.0001 while only the ~15% that fail cost a Sonnet call. Batch 4's judge **died at the session limit** — this is throughput, not just cost |
| **B4** | **Identity match** in personalization | `tools/research/identify.py` — writes a prompt file, a Claude Code session answers with Haiku, ten people per call: "same company, city or title?" | three Nouls per person, one call | Batch 3 **missed two stale titles** and they reached Luka's review. "Does this hit describe the same person as this record?" is the textbook Noul. It is also gateable: below threshold → the evidence pack goes to the digger tail instead of producing a hook |
| **B5** | **Reply sentiment**, all channels | **three different answers today.** Email: we consume *the provider's* sentiment off the webhook payload (`tools/ingest/events.py` §2 — `reply_received` "whose payload carries a positive sentiment"), a black box that differs between Instantly, Smartlead and HeyReach. LinkedIn: **nothing classifies it** — D5, closed: a human classifies, in LinkedIn (`12-linkedin-engine-prd.md:2805`) | one Choice (interested / not now / referral / unsubscribe / auto-reply / other) + Nouls (meeting requested, asked what we do) + Score (warmth), on our side of the wire | One classifier all three channels share, that we own, that returns a number. D5 was closed *because* a sentiment guess with no confidence is worse than a human — a calibrated probability with a high bar plus escalate-below-threshold is a materially different proposition, and worth reopening as a **question for Luka**, not a change I would make |
| **B6** | **Account ranking** — the tweet's exact shape | does not exist. `tools/planner/accounts.py` picks by state and oldest-last-touch | Score per account against the ICP rubric, fanned out; rank by score × confidence | 1,934 accounts, 21,568 people. Ranking the batch of 25 by *fit* instead of *staleness* is new capability, not a replacement (§3) |
| **B7** | **Fuzzy person match** | `resolve._person_by_name_domain` — the fuzzy tier **never auto-merges**, by design | one Noul: "are these two records the same person?" | A conservative tier that refuses to decide is the definition of a gap a calibrated probability can close *at a high threshold only*. Invariant 5 ("match before create") stays; this only moves the auto-merge bar from "never" to "never below 0.98" |
| **B8** | **Sub-niche applicability** | `route._sub_niche_applies` — a 12-token hardcoded taxonomy; **unrecognised tokens silently contribute nothing** | one Noul per campaign row: "does this company's sub-niche fit this use case?" | Silent no-ops in a routing table are the worst failure shape we have: nothing errors, leads just quietly do not route. Note this is the one Bucket-B item that touches routing, so it would be **advisory only** — a flag on the run report, never a write |

### Bucket C — where it does not fit

Hook **writing** (`tools/research/write.py`), campaign copy, the digger tail,
Slack DM text, anything needing a rationale a human will read. Jev returns a
number and no explanation — `enrich.py`'s `title_source` provenance would become
"model, p=0.93", which is fine for a CRM field and useless for an audit trail
that has to say *why*.

---

## 3 · What it unlocks that we cannot do today

Luka's second point, and I think the stronger one. Three things are currently
impossible not because we lack code but because judging 20,000 records was
uneconomic. At $0.042/M, **re-classifying every person we hold costs about
$0.30** (21,568 people × ~300 tokens ≈ 6.5M tokens). That changes what is worth
asking.

1. **Fit-ranked account selection.** Today the planner opens the 25 oldest
   Available accounts. With a Score per account against the ICP rubric — sub-niche
   fit, door-count signal, ops-maturity signal, tech-stack signal — the batch
   becomes the 25 *best* accounts, and the low-confidence tail becomes a review
   queue rather than silent noise. This is the tweet, pointed at our 1,934
   accounts instead of 400 companies.
2. **Slice backfill, at last.** 0 of 2,174 people carried a slice on 09-15 and
   the dry backfill would set only **3,960 of 21,568** (`status-board.md` §1),
   while `fill.py` "fills nothing until the slice backfill runs". Part of that
   shortfall is a decision Luka owes (the approach for L4), not a classification
   gap — so Jev does not unblock it on its own. But a one-off pass over the
   remaining 17,608 costs well under a dollar, and it is the difference between
   a backfill that covers a fifth of the CRM and one that covers most of it.
3. **Pre-send coherence check on every lead, not a sample.** Today Luka reviews
   "a random 15 per 100" (`05-personalize.md` node 8). A Noul per lead — "does
   this hook's theme actually connect to this campaign's body?", "does this hook
   name the company?" — at ~150 ms and free output tokens can run on **all** of
   them. As the ZipLyne writeup puts it, that is the actual unlock: the check you
   dropped because a second expensive model call doubled your cost.

A fourth, lower confidence: **Score-based reranking of the email waterfall**, to
decide which of 4–10 ranked names per account is worth paying a finder rung for.
Findymail/Prospeo/Anymailfinder are pay-on-found so a miss is free, which blunts
the case — park it.

---

---

## 3b · Pushing it harder — where the economics change what is possible

§3 is conservative: it makes existing judgements better. This section is the
other question — what becomes *possible* at $0.042/M and 100 ms that was not
possible at all. Three of these are dead ends already written into our own
research docs. Confidence is lower here than in §2; these are proposals, sized.

### C1 · Re-open the registry lane — the only source orthogonal to LinkedIn

`account-gap-strategy.md` is blunt: **only two things in the whole field are
genuinely orthogonal to the LinkedIn graph** — property listings (who manages
this building) and registries (who is legally licensed to do this). Everything
else, Apollo included, resolves back to the same well.

And `account-mapping.md` Round 9 closes that lane with a specific reason: *"the
Socrata registry frontier is effectively tapped at 640 firms"* — 403 TX, 215 NY,
22 CT. **The frontier is not tapped because the data does not exist. It is tapped
because only five states publish a machine-readable dataset.** The other ~45
state real-estate licence registries are public search forms: type a licence
type, page the results, read the table. No API, which is why the lane stopped.

That is exactly the shape the `browser-use/jev-ultrafast` project solved: render
the page as a numbered element table, one Jev Choice picks the operation and its
target, a small LLM types free text only when needed. Published: a real Google
Flights booking in **7.1 seconds for $0.0039**, page loads included.

Weigh the counter-evidence honestly: rtrvr's published run went **38–51% more
expensive** with Jev, because Scoring huge pages (591 actions on an Amazon search
results page) ate the saving. A state licence search form is a handful of fields
and a paginated table — the low end of that cost curve, not the high end. Still
worth a single-state pilot before believing it.

**Why this is the biggest item in this document:** we hold **1% of Texas's
licensed PM firms** (`account-mapping.md` Round 7), and the gap is ~6,121
accounts. A viable registry harvester is the only lane that does not re-draw from
the well we already drank from.

### C2 · Kill the expensive half of domain resolution

The same Round 9 test: resolving 120 registry firms to their own domain took
**four parallel Claude agents and 11 minutes wall-clock**, and got 68%. The
expensive part is not the Exa search — it is the *verification*: "is this page
the same firm, same state, same city, not a lookalike?" That is a Noul, at about
$0.0002 a firm, against an agent turn.

Same shape recurs in `convention.py` (which email pattern did we learn), in
`resolve.py`'s fuzzy tier, and in `identify.py` (batch 3 **missed two stale
titles** and they reached Luka's review). **Search-then-verify is our most common
expensive pattern, and the verify half is always Jev-shaped.**

### C3 · Mine `intel/` — 51 transcripts, 444,595 words, for about 3 cents

`context/intel/pm/` holds 51 podcast transcripts (~8,700 words each, so each one
fits inside a single 32k request). Today they are prose that a human or an agent
reads. Fan out 30 questions over each — which PM software do they name, do they
complain about maintenance coordination, do they mention door count or RPU, what
do they say pricing is, which vendor names recur, what is the stated pain — and
the whole library becomes **a structured table of what this industry actually
says about itself**, for roughly **$0.03 total**.

That table feeds copy angles, the 8 use cases in `strategy/pm-use-cases`, and the
ICP. The rule in `context/README.md` is that when the niche changes, `intel/` for
the old niche gets deleted — which means today we throw away the only primary
evidence we own, unextracted. This makes extraction cheap enough to always do
first.

### C4 · A forecast funnel, not just a measured one

Calibrated probabilities **add up**. If Jev says 200 leads have a mean reply
probability of 4%, the expected reply count is 8 — and calibration is the
property that makes that sum meaningful, which an LLM's self-reported confidence
never is. The planner already tracks **P (planned) vs E (executed)** per lane per
day (`04-decision-layer.md` node 1). This adds a third column: **expected
replies, before the batch sends.** Then the loop ledger measures forecast against
outcome, which is also the calibration check — the eval and the feature are the
same artifact.

**Caveat, and it is a real one:** calibration is claimed, not proven on our data,
and it would be claimed over a population (PM decision-makers) nothing was tuned
on. Treat the first month's forecast as an experiment, not a number to plan with.

### C5 · Mechanical guardrails on our own swarm

We run **140 `agent()` calls across 22 workflow scripts** (80 sonnet, 60 opus)
with Attio write access and, soon, send access. The guardrails are real and
serious — `goal-prompt-linkedin-engine-2026-09-18.md` lists them: no LinkedIn
action outside WPU3b's budgeted writes, no production Convex deployment, no
Instantly writes ever (rule 12), no lead push. **Today every one of those is
enforced by prompt discipline and human review.** Nothing checks mechanically.

Vercel published exactly this swap: their `fx` safety reviewer moved from GPT
Luna to Jev and got **up to 18× faster at p95 and more accurate**. A Noul before
each write — "does this action fall outside the stated guardrails?" — at ~100 ms
is affordable on every single call in a way an Opus review pass is not.

Related, and cheaper to try first: **trace auditing.** MindStudio's test had Jev
catch an agent claiming a save succeeded when the tool result said permission
denied, at 0.93. Our ledger law already requires every run report to balance;
this checks the *narrative* against the tool results, which nothing does.

### C6 · Screen scraped text before it reaches the swarm

We feed scraped LinkedIn bios, company sites and Exa page fetches into prompts
that autonomous Claude Code sessions with Attio write access then process. That
is a prompt-injection surface and we have no control on it. TypeSafe's own
cookbook covers scoring retrieved passages for hidden injections before the
answering model sees them; MindStudio's injection test held (one test, not
proof). At this price it runs on every fetched page.

### C7 · Classify against the 29 canonical roles directly

A structural note rather than a new capability. `rank.py` asks the model for one
of 5 seniority values, then bridges to L1–L4 via `SENIORITY_TO_LEVEL`, because
*"asking a model to disagree with our own rule is how a taxonomy rots"*
(`tools/finder/CLAUDE.md`). Right instinct, wrong layer: **the 29 roles in
`target-roles.md` *are* the rule.** A Choice over those 29 canonical roles plus
`other` matches a title to the taxonomy we actually maintain, and role → level
stays a pure lookup. Choice supports 255 options, so 30 is nothing. The model
never gets to invent a band; it only gets to say which of our own rows this is.

### Sizing, all of it

| | Volume | Cost |
|---|---|---|
| Whole CRM re-classified | 21,568 people × ~300 tok | **~$0.27** |
| Whole `intel/` library, 30 questions each | 51 × ~13k tok | **~$0.03** |
| Registry domain verification | 640 firms | **~$0.15** |
| Guardrail Noul on every swarm call | 140 calls × ~2k tok | **~$0.01 per wave** |
| One registry state, browser-harvested | ~200 searches × $0.004 | **~$0.80** |

The entire section costs less than one finder batch. **What it spends is
engineering time and review attention, and that is the only budget that is
actually scarce** — which is why §7's plan still starts with 300 labels, and why
C1 is a one-state pilot before it is a lane.

## 4 · What this must not break

Our invariants survive Jev cleanly, and one of them tells us exactly how to
store its output:

- **"Facts in Attio, judgements in Notion. If you're about to store a
  conclusion, store the input instead"** (`system.md` §11.6). A Jev answer is a
  judgement. Store the probability, the question id and the resolved model id
  (`jev-1.13.0`, never the `jev-latest` alias) as evidence alongside the value —
  the same discipline `title_source` already follows.
- **"Optional by construction"** (`llm.py`). No key, no network, bad response →
  rows stay blank and flagged, never a failed ingest. Any Jev client we write
  inherits that contract unchanged.
- **"A missing fact is flagged, never guessed"** (`qualify.py`). Jev's forced
  choice is precisely the risk here: MindStudio's test showed that with no
  `other` option, Jev picked "sales" for a cafeteria-hours question at 0.31
  confidence. **Every Choice we write gets an explicit `other` / `unknown`
  option and a confidence floor**, or we have rebuilt the silent-error problem.
- **Deterministic first.** Jev replaces the *model tail*, never the lookup
  table. On the Ample Leads file the table answered 1,992 of 1,995 rows with no
  network call; that stays.

---

## 5 · Integration — three paths, and one of them is already our stack

| Path | How | Fit |
|---|---|---|
| **Vercel AI Gateway** (recommended) | `experimental_evaluate` from `ai` (AI SDK **7.0.105+**), `model: 'typesafe-ai/jev'`, auth by `AI_GATEWAY_API_KEY` | **No waitlist.** Frontends already deploy on Vercel (`CLAUDE.md` standard stack), and `gtm-ingest.vercel.app` is already our webhook hop. Supports `providerOptions: { gateway: { zeroDataRetention: true } }` — **the only path advertising ZDR + no-training for non-enterprise**, which matters because our state is third-party personal data (names, titles, employers). TypeSafe direct advertises ZDR to enterprise only |
| **A ~30-line `urllib` client** (Python side) | one `POST https://api.typesafe.ai/v1/systemone` with a JSON body, exactly as `tools/ingest/llm.py:45` already does for OpenRouter | **Not** `uv add typesafe-sdk`. `tools/ingest/CLAUDE.md` is explicit: "No dependencies outside the standard library — `urllib`, `csv`, `dataclasses`." The Jev API is a single POST; the official SDK buys us typed helpers we would pay for with the first third-party dependency in the pipeline. Needs the waitlist **and** `api.typesafe.ai` unblocked — see below |
| **Cloudflare Workers AI** | `env.AI.run('typesafe/jev', {state, questions})` | Not our stack. Ignore |

**Two things that change the risk calculation:**

1. **`experimental_evaluate` is provider-agnostic.** The same question set runs
   on `anthropic.evaluationModel('claude-haiku-4-5-20251001')`,
   `openai.evaluationModel(...)` or `google.evaluationModel(...)` via an adapter.
   So **writing our decisions as typed question sets is valuable even if Jev
   loses the bake-off** — it is a one-line model swap, and it gives us the
   head-to-head on our own labelled data for free. This is the single best reason
   to start: we are adopting an *interface*, and only provisionally a vendor.
2. **Blocked from this environment.** `api.typesafe.ai`, `docs.typesafe.ai`,
   `typesafe.ai`, `console.typesafe.ai` and `ai-gateway.vercel.sh` all return 403
   at the egress proxy in Claude Code web sessions (tested 2026-09-18). Any
   prototyping happens on Luka's local Claude Code, or the domains get
   allowlisted in the environment first. **This is the first blocker, before any
   code.**

There is also an **official TypeSafe agent skill** (`github.com/typesafe-ai/skills`)
for Claude Code, which is how we'd get the swarm writing well-formed question
sets rather than guessing at the API.

---

## 6 · Risks, and what buys each one down

| Risk | Buy-down |
|---|---|
| **Forced choice produces a confident wrong answer** (measured: 0.31 confidence on an unanswerable question) | explicit `other`/`unknown` in every Choice; a confidence floor below which the row is flagged, never written |
| **Calibration is asserted, not proven on our data** | shadow mode. Log what Jev *would* have done next to what the current logic did and what turned out true. Set thresholds from that log, not from a guess |
| **3 days old, single vendor, waitlist, possibly subsidised pricing** | go through the AI SDK's `evaluate` interface so the model is a config value — exactly what `OPENROUTER_MODEL` already does for the title tail. `bench_models.py` is the precedent and should be extended, not replaced |
| **No rationale for an audit** | store the input alongside the probability (invariant 6). Never put Jev on a path where a human has to be told *why* |
| **Alias drift** (`jev-latest` moved under us) | pin and log the resolved id; thresholds are tuned per version |
| **Third-party PII to a 3-day-old vendor** | Gateway path with `zeroDataRetention: true`. Send titles, company descriptions and reply text; **do not send email addresses** — they are never load-bearing for any of these judgements |
| **It scores below Opus 5 on the only public benchmark** | it does not have to win on accuracy. It has to win on *accuracy-per-usage-window* at the places where today's alternative is a regex that gets 69% or a human sampling 15 in 100 |

---

## 7 · The plan

Shadow mode, two classifiers, two weeks, no send-path exposure.

1. **Unblock.** Waitlist signup + either allowlist `api.typesafe.ai` in the web
   environment or set `AI_GATEWAY_API_KEY` and use the Gateway. Nothing else can
   start until this is done.
2. **Label a ground truth set** — and label the right thing. Not just the
   `rank:unclassified_title` / `unmapped_function` stops (those are down to ~1.8
   people per account), but **~300 titles the qwen tail already answered**, with
   `title_source='model'`, checked by hand. That is the population nobody has
   ever measured: it resolves at ~100% and its accuracy is unknown. Plus ~200
   companies from the 8,386 already Sonnet-classified for niche. We own both
   already. This is the step that makes every number afterwards ours rather than
   TypeSafe's — and it has standalone value: it makes the *current* tail
   measurable for the first time, whatever we decide about Jev.
3. **Write the question sets**, not the integration: B1 (slice) and B2 (niche
   multi-Noul), as typed question sets behind one thin client that honours the
   `llm.py` optional-by-construction contract.
4. **Run three-way**: Jev vs the current qwen tail vs Haiku through the same
   `evaluate` interface, on the same labels. Report agreement, cost, latency,
   and — the part that matters — **whether low confidence predicts the errors**.
5. **Only then** decide. If confidence separates the errors, the classifier tail
   flips and B3/B4 follow. If it does not, we keep the question sets, run them on
   Haiku, and we have still deleted the JSONL-coaxing layer.

**Not in scope:** the send path, suppression, pre-flight, the ICP gate,
routing, and D5 (LinkedIn sentiment). B5 and B6 are proposals for Luka, not work.

**Running in parallel, because it does not depend on the labels:** the C1
one-state registry pilot (§3b). It touches no existing code, no CRM write and no
send path — it is a scraper pointed at a public licence search form, and its
whole question is "does a Jev browser loop beat 45 states of nobody harvesting
them." If it works it is worth more than everything else in this document.

---

## 8 · First step this week

One thing: **hand-label 300 titles the qwen tail already answered.** Not the
stops — the answers. Nothing has checked them since `bench_models.py` chose the
model against Sonnet labels for *niche*, and seniority/role_type has never been
scored at all. The labels are the asset: they outlive Jev, they make the current
tail measurable for the first time, and they are the only way any number above
becomes ours rather than TypeSafe's. Request Gateway access in parallel. **Do not
write a client until the labels exist.**

And do it **after** the pilot. The machine is 10 leads and one go-line away from
sending (`status.md` §4); none of this is on that critical path and none of it
should be allowed to get on it.

---

## 9 · Open questions

1. **D5** — does a calibrated probability plus a high threshold plus
   escalate-below change the "the engine never classifies sentiment" decision, or
   is the human classification step also doing work we are not counting? Luka's call.
2. Does Jev's `state` actually improve on `enrich.py`'s title-only view, i.e.
   how much of the 31% is fixed by handing it the *company* record too? Testable
   in step 4 by running the same titles with and without company context.
3. Is niche multi-Noul better than the Sonnet baseline, or only cheaper? The
   8,386 Sonnet classifications are the baseline to beat, not the regex.
4. Whether the finder waterfall reranking (§3, fourth item) is worth anything
   given misses are already free.

---

## Sources

TypeSafe's own docs were unreachable from this session; everything below is a
mirror or an independent test, read 2026-09-18.

- Cloudflare Workers AI model page for `typesafe/jev` — request/response shapes, limits, worked examples
- Vercel: AI Gateway evaluation docs, the `typesafe-ai/jev` model page, and the launch changelog (ZDR flag, `providerMetadata.typesafe.confidence`)
- AI SDK: `experimental_evaluate` docs and the `@ai-sdk/typesafe-ai` provider page (primitive limits, the Anthropic/OpenAI/Google adapters)
- Flavio Copes, "A deep dive into Jev" — token budgets, rate limits, error codes, the fan-out cookbook numbers
- MindStudio, "Jev AI Tested" — negation, injection, the forced-choice failure, 92–214 ms measured
- rtrvr.ai, "How Jev Chooses the Next Browser Action" — the published *negative* cost result
- Michał Chromiak, "Jev: Typed decisions for enterprise AI" — the code/Jev/LLM/human decision table
- Kingy AI review and The Tech Society, "What Is Jev?" — benchmark caveats, the 67.8% figure, early use cases
- @sarvagya_kul, the thread that prompted this
