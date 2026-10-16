# Round cursor-oct15a: why it took 4 hours, where the tokens went, what to change

**Scope (Luka 2026-10-16):** the Cursor agent process only; email capacity and the prospecting plan are his and are left out.

**Next action:** give the go on the 5 "do now" fixes in section 4. Start with #1, checking email lookups 8 people at a time. It takes about half a day, plus one test call per vendor first.

**Short answer**
- Most of the 4 hours was our code waiting on vendors, one call at a time. AI took about 22% of the time. The actual sending to Smartlead took 4.7 minutes.
- About two-thirds of the tokens went to listings research. Each subagent researched up to 19 firms, and it re-sends every web page it has read at every step.
- 5 engineering fixes, same output: a round drops from 3h56 to about 2h40, and tokens drop about 40%. ESTIMATE.

## 1. Where the 4 hours went (slowest batch, b1)

| Stage | Min | Why |
|---|---|---|
| Prepare: pick 11.6, find 24.3, bank 26.2 | 63 | Find does 8 accounts at a time (find.sh:9). Bank saves to Attio one row at a time, and saved the same 94 companies 872 times (round.log:463) |
| Email lookups | 42 | Every vendor except Prospeo checks one person per call (finders.py:314,419,461) |
| AI waves (5 in a row) | 47 | Each wave took 5.5–16 min, however small. Wave 1 had subagents doing 19 firms each |
| Idle between waves | 11 | The agent waits for every subagent before it starts the next wave |
| Other batch code | 7 | |
| Report + your approval | 8 | |
| Dispatch | 57 | 16 runs, 12 of them dry runs. Each run reloads the whole 3,498-person queue: 25 min in total |
| **Total** | **236** | Code and vendors about 70%, AI 22%, idle 5% |

- No rate limits were hit. Findymail was out of credits all round. Now that it's funded, the first lookup round should find more emails.

## 2. Where the tokens went (ESTIMATE)

The repo has no token counts. These numbers come from a step-by-step model built on the measured prompt, skill and web page sizes. The real number is on Cursor's usage page, under agent bc3193f3.

| Stage | Input tokens | The waste |
|---|---|---|
| Listings research | 17.0M (~67%) | Each batch's listings go to one subagent (round.py:529), so up to 19 firms share one context. The prompt allows about 25 Exa calls per firm (listings.py:131); the agent file says 6 (batch-listings.md:27). 22% of researched accounts (19 of 85) were never used, because research runs before the email lookups |
| Identify | 3.9M | Reads the copy skill but writes no copy |
| Openers | 1.6M | Reads both skills in full (31.6 KB) but needs one 2.7 KB section |
| Write + judge | 1.2M | Reads the whole 60–85 KB plan just to find each person's lane, which the prompt already gives |
| Round agent | 1.9M | About 45 turns; fine |
| **Total** | **25.5M (19–38M)** | **About 155k per person contacted.** About $51 at Cursor's $2/M list price, before cache discounts |

- The skill-file reads (600 KB) were bigger than all 50 task prompts put together (533 KB).
- The per-person AI work is well aimed. Only 2 of 44 hooks went to someone never contacted, and 0 of 81 openers.

## 4. Optimizations, ranked

**Do now: pure engineering, same output or better**

| # | Change | Time per round | Tokens | Risk to output | Effort |
|---|---|---|---|---|---|
| 1 | Check email lookups 8 people at a time. Same vendor order, same spend | −23 min | 0 | None. Test one call per vendor first; their limits aren't in the repo | S–M |
| 2 | One listings prompt (5 firms or fewer) per subagent | About 0 at today's cap of 6 | −35% | None: same prompts | S |
| 3 | Dispatch: run the preview while you review, then one check and one push per batch. Read only the batch's own people, not the 3,498 queue | −24 to −35 min | 0 | None: the check still runs before every push | S, M for the queue read |
| 4 | Bank saves each company once. Find does 16 accounts at a time | −15 to −18 min | 0 | None | S |
| 5 | Lighter subagent inputs: put the lane in the prompt, drop the plan, read only the skill sections each job needs | −1 to −3 min per wave | −5 to −10% | Low | S |

- Combined: 3h56 → about 2h40, tokens about −40%. ESTIMATE: measured parts minus the savings.
- Both batch systems get #1, #3 and #4, because the code is shared.

**Needs your call**

| # | Change | Effect | Risk to output |
|---|---|---|---|
| 2 | Email lookups first, then listings research only for planned accounts (your 10-09 idea), and allow more than 6 subagents at once | About −25 min. About −20% listings tokens | Low. Cursor's real subagent limit is untested |
| 3 | Exa budget of 6 per firm, about 4 Zillow checks, shorter pages. Test one batch against this round's 85 answers (about $0.40) | Listings tokens several times smaller (ESTIMATE) | Fewer day counts found. Only 15 of 81 openers used one |
| 4 | Prepare round N+1 while round N runs | Hides 35–60 min per round | Changes the "one round at a time" rule |
| 5 | Drop Icypeas and Enrow | About −3 min after fix #1 | 1,216 lookups over 4 rounds found 2 emails |

## 5. Don't change these: they protect output

- **The judge.** This round it caught a deceased founder and a vacation-rental firm.
- **One batch at a time, with a check before every push.** Sending is only 4.7 min. The waste is the repeated dry runs, not the safety check.
- **Your 6 lookup rounds + final.** After fix #1, the late rounds cost about a minute each.
- **The model.** Grok and Composer bill the same pool, so a cheaper model saves nothing.
- **The per-person research steps (identify, openers, hooks).** They're well aimed. The waste is in listings research.

I checked these numbers in the files myself:
- **Times:** start 19:36:57, approval 22:34:43, 8 waves with 29 jobs (round-state.json).
- **Sent:** 50/37/32/46 people.
- **Dispatch:** 16 runs, 52.8 min, push 279 s.
- **Bank:** 872 company updates.
- **Exa limit:** the 25-vs-6 conflict.

Source: workflow round-throughput-analysis (run wf_e4d4b034-f9e), lenses time / tokens / design; spot-checked by the main session (16 dispatch runs, Exa 25-vs-6, 872 bank company updates).
