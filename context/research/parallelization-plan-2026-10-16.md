# Can the vendors take the parallel load? (2026-10-16)

**Answer: yes, but one code bug and two money gaps come first.**
- Rate limits don't block us. Every vendor we'd run in parallel has 5–30× headroom at the proposed numbers.
- **Bug:** when a vendor keeps saying "slow down" (a 429), our code reads it as "out of credits" (`tools/finder/finders.py:72`). Three in a row switch that vendor off for the rest of the run. This has to be fixed before anything runs in parallel.
- **Money 1:** Findymail can't look anyone up right now. The free read on 10-16 showed balance −8,822 and `has_capacity:false`. The analysis line "now that it's funded" is wrong.
- **Money 2:** Apify has $36.36 left of its $199 monthly cap, about 5 rounds. After that every Apify call fails until 11-05, including the prod reply agent's.
- **Attio and Smartlead:** don't add parallel calls. Fixes 3 and 4 remove calls instead, so their risk goes down.

## 1. Per vendor

| Vendor | Documented limit | Our plan | Safe for us | Bulk endpoint? | Do | Risk if wrong |
|---|---|---|---|---|---|---|
| Findymail | 300 at once ([docs](https://app.findymail.com/docs)). Header shows 5,000; that it's per minute is UNVERIFIED | Repo disagrees (decisions.md:34 vs :56); unfunded | 8 per batch (32 per round, 11% of cap) | No (only webhooks, which we ruled out) | Parallel single calls, after funding | False "out of credits"; people go to costlier vendors |
| Prospeo | Starter: 5/s, 300/min, 2,000/day, counted per person ([docs](https://prospeo.io/api-docs/rate-limits)) | Starter, 1,855 credits | 4 bulk calls of up to 50 (1 per batch) | Yes, already used | Keep as is. Fix the number-only LinkedIn URL bug | About 10 emails per round |
| Anymailfinder | No rate limit ([docs](https://anymailfinder.com/email-finder-api/docs)) | 9,820 credits | 8 per batch | Yes, but async and slower | Parallel single calls | Low; misses are free |
| Icypeas | 30 result reads/min ([docs](https://api-doc.icypeas.com/how-works/rate_limits/)) | Basic $19; balance UNVERIFIED | 1 at a time across the key | Yes | Drop from the waterfall | Lose about 0.5 emails per round |
| Enrow | 10 starts/s per key ([docs](https://docs.enrow.io/rate-limits)) | Start $17, 900 credits | 4 per batch | Yes | Drop from the waterfall | Same as Icypeas |
| Apify | Scale: 128 runs at once ([docs](https://docs.apify.com/platform/limits)) | Scale, $36.36 left | 16 per find step, 64 account-wide | "All at once" mode failed recall | Find step 8 → 16 | Spend cap stops all Apify calls |
| OpenRouter | No cap on paid models ([docs](https://openrouter.ai/docs/api-reference/limits)) | Pay-as-you-go, $5.39 left | 32 in flight | Batch API takes up to 24h | As is; top up | Every key fails if the balance goes negative |
| Attio | 100 reads/s, 25 writes/s, plus a shared budget for heavy filtered queries per 10 s ([docs](https://docs.attio.com/rest-api/guides/rate-limiting)) | Pro (from memory; UNVERIFIED in repo) | Simple calls: up to 10 writes/s. Heavy queries: 1 per process, at most 2 processes | No | Fewer calls, not more | A 429 storm like 10-13, which also hits the prod Lambdas |
| Smartlead | Pro 120/min ([docs](https://api.smartlead.ai/guides/rate-limits)); our key's header shows 200/min | Pro $94 | 1 dispatch, up to 3 in flight, 120/min | 400-lead add, but no per-lead result | One-lead pushes, in order; fewer runs | Shared key breaks the prod reply agent |
| Exa | 10 searches/s ([docs](https://exa.ai/docs/reference/rate-limits)) | Pay-as-you-go | 4 threads per batch, client limit lowered 4/s → 2/s | Page fetches take many URLs | OK | Fewer listing facts, silently |

**Exa catch (mine, not in the research):** 4 batches × the current 4/s limit is 16 searches/s, above Exa's 10. Lowering the per-process limit to 2/s caps it at 8/s.

**Cheap checks for the UNVERIFIED parts**
- **Findymail per-minute window:** read the free `/api/credits` `x-ratelimit-remaining` before and after canary 1. $0.
- **Prospeo counting per person:** repeat one lookup for someone found in the last 90 days (free) and read `x-minute-request-left`. $0, but it's a real lookup call, so it needs Luka's go.
- **Smartlead hourly cap:** log the lowest `x-ratelimit-remaining` in each dispatch report. $0.
- **Attio's Retry-After format:** can't be tested without causing a 429. Parse both the date and the seconds form.

## 2. Extra gaps worth doing
1. A 429 stops counting as "out of credits" (`finders.py:72`). That person moves to the next vendor. Do this first.
2. Count quietly retried 429s per vendor in every run report (`http.py`, `apify.py`, `smartlead.py`). Without this, the canary can't prove there was no hidden throttling.
3. Drop Icypeas and Enrow (`config.json:11`, `config.py:130`). They produced 2 sendable emails in 4 rounds. Saves 8–16 min on the slowest batch and $0.63 per round.
4. Prospeo: send the company LinkedIn URL only when it uses a name, not a number (`finders.py:362`). This fixes the 171 "400 errors".
5. Attio: read Retry-After as a date (`attio.py:154`). Stop retrying record creates after a server error, which can create duplicate enrollments.
6. Spend guard: refuse to start a round if Apify has under $10 left or Findymail shows no capacity. In both batch systems.
7. Cursor wave timing (`round.py`): only stages that produce jobs hold a wave open, for up to 180 s. Saves 6–7 min.
8. ICP check 8 → 32 at once (`config.json:91`). Saves about 3.5 min.

## 3. Implementation plan

**Phase 0: Luka, about 10 min, no code.** Fund Findymail (pass: the free read shows `has_capacity:true`). Decide on the Apify cap: raise it, or stop until 11-05. Top up OpenRouter. Cancel the Icypeas and Enrow renewals.

**Phase 1: safety fixes (gaps 1, 2, 5, 6).** These are plain bug fixes; rollback is reverting the commit.

**Phase 2: speed.**

| Change | Files | Number and backoff | Offline test | Rollback |
|---|---|---|---|---|
| Lookups 8 at a time, Findymail and Anymailfinder only. Results handled in input order | finders.py, handoff.py | 8. Keep the 4 retries (0.5 → 4 s), add jitter, honour Retry-After up to 30 s | Fake vendor with delays and 429s: same results in the same order, never more than 8 in flight, the stop after 3 refusals still works | per-vendor `max_concurrent: 1` |
| Drop Icypeas and Enrow | config.json, config.py | — | test_config | restore `finder_order` |
| Prospeo URL fix | finders.py | On a 429, wait once for the minute to reset (up to 60 s) | fixture with a number-only URL | revert |
| Find 16 accounts at once | workflows/batch/find.sh:9 (used by both systems) | P=16. Keep Apify retries at 1/2/4/8/15 s | test_apify | `P=8` |
| ICP check 32 at once | config.json:91 | 32 | test_find | 8 |
| Bank saves each company once | ingest/write.py | Writes stay in order, 15/s limit | test_bank: one update per company | `dedupe_company_writes:false` |
| Dispatch reads only the batch's people; reads the lead cap once; 1 dry run instead of 3 | dispatch.py, smartlead.py, dispatch.sh | One push at a time | test_dispatch_cap: same routes as a full read | `--scope queue` |
| Cursor waves; research discover step 4 threads | round.py, discover.py, exa.py | 4 threads, 2/s | test_round, test_research | `discover_threads:1` |

**Live canaries, run from the main session.** The baseline is cursor-oct15a. Findymail timings compare to cursor-oct14a's first lookup rounds (587–870 s), because Findymail was out of credits on 10-15.
1. **One dry contact run on oct15a-b1's 39 people.** Cost about $1 or less. Pass: lookup stage at or under 250 s (it was 682 s), finds at least the baseline, zero "out of credits" flags, zero final 429s.
2. **One real 25-account batch on the Claude Code path.** Normal batch cost, about $2 of Apify. Pass:
   - Apify: at most 16 runs at once, all succeeded.
   - Bank: company updates equal the number of companies.
   - Attio: zero 429s.
   - Dispatch: one dry run plus the real run; Smartlead remaining stays at 80 or more.
   - Sequenced per account: at least oct15a's.
3. **Full 4-batch round on the Cursor path.** Pass: 2h40 or less (target about 2h15, vs 3h56), the same per-account yields, no credit alarms.

## 4. How the build runs
Each track is one Sonnet agent in its own worktree. It edits only its own files; if it needs a test file another track owns, it creates a new one.

| Track | Owns | Length |
|---|---|---|
| T1 Finder | finders.py, http.py, handoff.py, config.json, config.py, test_finders, test_config, test_contact | ~2h |
| T2 People search | find.sh, apify.py (including the spend-guard function), test_apify | ~45m |
| T3 Bank + Attio | write.py, run.py, attio.py, test_bank, test_ingest | ~1.5h |
| T4 Dispatch | dispatch.py, smartlead.py, workflows/batch/dispatch.sh, test_dispatch_cap, test_smartlead | ~2h |
| T5 Cursor round | round.py, batch.py, discover.py, exa.py, test_round, test_batch, test_research | ~1.5h |

- **All 5 tracks run at once.** The one contract between them is fixed up front: T2's `spend_left()` signature, which T5 calls from `batch.py`.
- **A reviewer per track tries to break it**, about 40 min each:
  - 429-storm fixtures;
  - results coming back out of order;
  - one company appearing in two rows;
  - a person queued by another batch.
- **Integration check, about 30 min:** config keys both batch systems read, the new retried-429 report field that the daily review and round report read, and `--scope` as used by both `dispatch.sh` and `batch.py`.
- **Verifier, about 20 min:** runs every finder, ingest, research and batch suite.
- **Main session:** merges, then runs canaries 1 → 2 → 3 in order and writes the measured comparison against oct15a.
- **Where Luka's go is needed:** Phase 0 money, the Prospeo header check, canary 2's dispatch approval, and deploying `attio.py` to the prod Lambdas (a separate step, later).
- **Total:** about 7–8h, mostly unattended. That's about 2.5h of building, 1.5h of checks, and about 3.5h of canaries, most of it the full round.

## 5. What we deliberately don't do
- No bulk or webhook endpoints at Findymail, Anymailfinder or Enrow.
- No splitting Prospeo into smaller calls.
- No parallel bank writes to Attio (gap 3) and no parallel Smartlead pushes. Measure after fixes 3 and 4 first.
- No early listings (gap 2, the medium-effort one) unless canary 3 shows that wait still matters.
- No shared rate-limiter service, no fallback models, no OpenRouter Batch API.
- No switching off the qwen model's reasoning without a $0.03 replay of past verdicts and Luka's go.

Source: workflow parallelization-research-and-plan (run wf_0027a1e2-322): 6 vendor-research agents (Exa + official docs + free account reads + repo history), 1 gap finder, 1 planner. Builds on context/research/cursor-round-analysis-2026-10-16.md.
