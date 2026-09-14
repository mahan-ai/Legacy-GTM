# 5 · Personalize

**Job:** for the L3 and L4 lanes only, podcast and mentorship, produce one
human-sounding opening hook per person, grounded in a real public artifact,
and store it where dispatch can pick it up as `{{outreach_hook}}`.

**State: rules built, process practised, tool designed.** The rules live in
two skills, `outreach-hooks` and `human-copy`. Four batches have been produced
by a Claude session by hand. The tool that would make it one command,
`tools/research/`, is a design from 2026-09-09 with no code.

## The nodes

| # | Node | What happens | Current | Designed |
|---|---|---|---|---|
| 1 | Select | L3/L4 headed for podcast or mentorship; nobody already in another lane | me querying Attio per batch | arrives from the decision layer with lane and slice |
| 2 | Discover | public evidence per person: podcast appearance, interview, talk, post, award | one Sonnet agent per person, ~4 Exa searches and a fetch, ~100k tokens | a script runs the six query shapes on the Exa key, saves an evidence pack, zero model tokens |
| 3 | Identify and pick | confirm same company, city, title; choose the best artifact; fetch it | inside the same agent; missed two stale titles on batch 3 | Haiku, ten people per call, identity by rule |
| 4 | Tier | artifact found = podcast; none = mentorship | the agent's judgment | a rule on the evidence pack |
| 5 | Write | provenance, the thing, the general theme as the invite | agent draft, then polished in the main session, the expensive part | Sonnet, ten hooks per call, angles assigned across the batch first |
| 6 | Judge | diversity, banned tells, company names, specificity, hook × body coherence | inline in the main session | regex first, then one Sonnet pass per ten; one rewrite, else drop to mentorship |
| 7 | Stamp | `outreach_track`, `outreach_hook`, `outreach_evidence`, snapshot JSON in `../strategy/` | a script per batch | the tool writes them plus a hook status: draft, approved, rejected |
| 8 | Review | Luka reads hooks in Attio, go or rewrite | all of them; 8 min for 10 on batch 4, 20 min and 3 rounds on batch 3 | a random 15 per 100; approval flips the status; rejects return to node 5 as a pattern |
| 9 | Copy | subject, bodies A/B/C, steps 2 and 3, one page each; bodies bridge the hook's theme to the show; delays `[3, 5, 0]`; hooks rotate independently of bodies | Google Doc via `google-docs-crm` plus the live campaign | unchanged, per campaign not per person |
| 10 | Hand off | pre-flight refuses anyone whose copy needs a hook and has none | **built** | add: refuse unless hook status is approved |

## The rules, as encoded in the skills

1. **Provenance first**: how Luka came across them ("i was on chatgpt looking for…"). Never "I studied you".
2. **The specific selects, the general invites**: the artifact proves the person is real and interesting; the invite is the theme the artifact is an example of ("building a business out of a downturn", not "$5 a month a house").
3. **Never name their company.** Topics, places, projects, publications only. Naming the company reads as surveillance and lowers the frame.
4. **One angle per person from the catalog**, assigned before writing, so a batch does not open ten emails the same way.
5. **Voice**: sentence caps, keep apostrophes, no em dashes, no data recital, no forced question, lowercase first word because the template is `{{firstName}}, {{outreach_hook}}`.

## Measured

| | Batch 3, Sep 7 | Batch 4, Sep 8 |
|---|---|---|
| Researched → sent | 12 → 10, 2 rejected for stale titles | 15 → 10, 13 podcast tier |
| Agent time | ~7 min | ~5 min research, 13 min judge that died at the session limit |
| Tokens | | ~43M processed, ~195k output; two thirds spent by the orchestrating session |
| Luka's review | 20 min, 3 rewrite rounds | 8 min, 0 rounds |
| Replies so far | | 2 on 29 leads; one asked for the company link, not the podcast |

The 182 Exa searches the agents ran collapse to six query shapes: name plus
company, plus interview, plus podcast, plus LinkedIn, plus news or award,
nickname variant. The "adaptive" research is mostly a fixed recipe.

## The tool, designed state: `tools/research/`

One command per batch, inside Claude Code (Luka's constraint: subsidized
tokens), schedulable as a nightly headless run. Three stages and one
judgment: **collect → decide → write**, with the model used only where
judgment is needed.

| # | Node | Module | What happens | Expected, per 100 picks |
|---|---|---|---|---|
| 1 | Intake | `research.intake` | picks arrive from the decision layer with lane and slice; anyone in another lane or with an approved hook already is dropped | 100 in, ~95 to research |
| 2 | Discover | `research.discover`, Exa API key | the six query shapes per person (name + company, + interview, + podcast, + LinkedIn, + news or award, nickname variant), top hits saved as an evidence pack of ~3k tokens | ~600 searches, ~$4, zero model tokens, ~3 min in parallel |
| 3 | Identify and pick | `research.identify`, Haiku, 10 people per call | confirm same company, city, title; discard collisions; pick the best artifact; fetch its page | ~10 calls, ~40k tokens each; ~15% of packs come back empty |
| 4 | Tier | `research.tier`, rule | artifact with a confident identity match = podcast; otherwise mentorship; empty pack goes to node 8 | ~70 podcast, ~15 mentorship, ~15 empty |
| 5 | Write | `research.write`, Sonnet, 10 hooks per call, `outreach-hooks` + `human-copy` as the prompt | assign one angle per person across the batch first, then write: provenance, the thing, the general theme as the invite; never the company name; lowercase first word | ~10 calls, ~120k tokens each |
| 6 | Judge | `research.judge`, regex then Sonnet per 10 | regex: em dashes, company names, capitalised opener, length, banned tells. Model: specificity, voice, angle diversity across the batch, hook × body coherence. One rewrite on fail, then drop a tier | ~15 rewrites, ~5 dropped to mentorship |
| 7 | Stamp | `research.stamp`, Attio | `outreach_track`, `outreach_hook`, `outreach_evidence`, `hook_status = draft`; snapshot JSON in `context/strategy/` | 100 writes, ~1 min |
| 8 | Digger tail | `research.dig`, Sonnet agent | today's adaptive research, only for empty packs; may promote to podcast tier | ~15 people, the only expensive step left |
| 9 | Review | Luka in Attio | a random 15 per 100; approve flips `hook_status`; a reject is treated as a pattern and sends that angle back through node 5 for the batch | ~10 min |
| 10 | Hand off | `preflight.py`, **built** | dispatch refuses a podcast or mentorship lead unless `hook_status = approved` | |

**Projected per 100 picks:** ~1.3M tokens against ~29M today, about 12
minutes of machine time, one Exa bill of ~$4. Per 300 a day: ~25 minutes,
inside one usage window.

**Hook status is the contract with the decision layer:** none → draft →
approved | rejected. Only approved reaches Instantly.

**Acceptance test before it touches a campaign:** run it on batch 4's 15
researched people and match the 10 approved hooks at judge-passing quality,
with no company names and distinct angles.

**Copy stays per campaign, not per person:** subject, bodies A/B/C, steps 2
and 3 in the campaign doc; bodies bridge the hook's theme to the show; hooks
rotate independently. The one frame fix waiting: the first human reply asked
for the company, not the podcast, so the body needs one line that says what
Nairon is.

## Open

1. The frame signal from the one human reply: the invite reads as media, the recipient wanted to know the business. A copy question for node 9.
2. Whether mentorship is its own pool or the "no strong artifact" remainder (decision layer, open question 2).
