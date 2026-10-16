# 18 — Batch speed-up (2026-10-16)

**Status:**
- Built and committed 2026-10-16 in `2175ed94` (Luka: "Go"). It covers both batch systems:
  Claude Code `loop-*` rounds and Cursor `cursor-*` rounds. The commit says all 70 offline
  suites pass.
- Live test 1 (email lookups, a dry run) came in at 1.7 s per person, with 0 hidden 429s and 0
  Prospeo 400s. Findymail refused because it is unfunded.
- Live test 2 (Claude Code batch `loop-oct16-b32`) is still running. Live test 3 (a full 4-batch
  Cursor round) has not run yet.
- The `attio.py` change is **not deployed** to the prod Lambdas (section 7).

**Next action:** when `loop-oct16-b32` has dispatched, fill section 6. Then run test 3: one full
4-batch Cursor round. It passes at 2h40 or less, with the same yield per account and no credit
alarms.

**The rule this leaves for every future agent:** run in parallel only where the vendor's
documented limit leaves room (section 3). Where it doesn't (Attio, Smartlead), make fewer calls.
Every change has an off switch (section 4). Use one for a single run, and say so in the batch
report.

---

## 1 · The problem

Round `cursor-oct15a` (4 batches, 165 people sent: 50/37/32/46) took **3h56**. Source:
`context/research/cursor-round-analysis-2026-10-16.md`.

| Stage (slowest batch, b1) | Min | Why |
|---|---|---|
| Prepare: pick 11.6, find 24.3, bank 26.2 | 63 | Find ran 8 accounts at a time. The bank saved 94 companies 872 times |
| Email lookups | 42 | Every vendor except Prospeo checked one person per call |
| AI waves (5 in a row) | 47 | Each wave 5.5–16 min. A wave waited for stages that had no jobs to add |
| Idle between waves | 11 | |
| Dispatch | 57 | 16 runs, 12 of them dry runs. Every run loaded the whole 3,498-person queue (about 25 min in total) |
| Other + report + approval | 15 | |
| **Total** | **236** | Code and vendors about 70%, AI 22%, idle 5% |

- **Tokens:** about 25.5M input (an ESTIMATE from a model of the round; the repo holds no token
  counts). About 67% went to listings research.
- **Scope (Luka 2026-10-16):** the optimisation covers the agent process only. Email capacity and
  the prospecting plan are his and were left out.

## 2 · Evidence

- `context/research/cursor-round-analysis-2026-10-16.md`: where the 3h56 went, where the tokens
  went, the ranked fixes, and what must not change. Workflow run `wf_e4d4b034-f9e`.
- `context/research/parallelization-plan-2026-10-16.md`: each vendor's documented limit, the gaps
  and the build plan. Workflow run `wf_0027a1e2-322`: 6 vendor-research agents, plus a gap finder
  and a planner.
- The plan's verdict: rate limits don't block us, but **one bug came first**. A 429 ("slow down")
  was read as "out of credits", and three in a row switched a funded vendor off for the rest of
  the run.

## 3 · Vendor limits and what we run now

Limits come from the plan doc (§1), with its source links. "Now" is what the code does after
`2175ed94`.

| Vendor | Documented limit | Now | Headroom / note |
|---|---|---|---|
| Findymail | 300 at once | 8 at once per contact run (`config.json` `findymail.max_concurrent`) | 32 across 4 batches = 11% of the limit. **Untested live:** the key is unfunded (section 7) |
| Prospeo | Starter: 5/s, 300/min, 2,000/day, counted per person | Bulk calls of up to 50 people, one at a time. One wait of up to 60 s on a 429 | Unchanged shape |
| Anymailfinder | No rate limit | 8 at once per contact run | Misses are free |
| Icypeas | 30 result reads/min | **Off** (not in `finder_order`) | 1,216 lookups over 4 rounds found 2 sendable emails |
| Enrow | 10 starts/s per key | **Off** | Same as Icypeas |
| Apify | Scale plan: 128 runs at once | Find step: 16 accounts at once, about 1 run each | Real limit is money: the spend guard refuses under $10 left |
| OpenRouter | No cap on paid models | ICP pre-check: 32 calls at once | Every key fails if the balance goes negative |
| Attio | 100 reads/s, 25 writes/s, plus a shared budget for heavy queries | **No new parallel calls.** Fewer writes (bank), fewer reads (dispatch) | A 429 storm also hits the prod Lambdas |
| Smartlead | Pro: 120/min (our key's header says 200/min) | One dispatch at a time, one-lead pushes in order, one analytics scan per run | Shared key with the prod reply agent |
| Exa | 10 searches/s per key | 4 threads per process at 2/s per process | 4 Cursor batch processes × 2/s = 8/s, under the 10/s limit |

## 4 · Every change, its off switch and its old value

**How to use a switch:** set it on the command for one run, e.g.
`FIND_PARALLEL=8 context/process/workflows/batch/find.sh ...`. Don't commit a new default
without Luka.

### Email lookups (`tools/finder/`)

| Change | Where | Now | Off switch → old value |
|---|---|---|---|
| A 429 is never "out of credits" | `finders.py` (`CREDIT_STATUSES` = 402, 423; `classify`) | A 429, or error text saying rate limit or too many requests, is an **error**. The person moves to the next vendor, and the 3-refusal stop never counts it | None (bug fix). Old: 429 was a refusal, and 3 in a row switched the vendor off for the run |
| Retry-After + jitter | `http.py` (`retry_delay`, `retry_after_seconds`) | 4 retries at 0.5/1/2/4 s, each plus up to half again of random jitter. Retry-After (seconds or an HTTP date) is honoured up to 30 s | None. Old: same backoff, no jitter, Retry-After ignored |
| Findymail and Anymailfinder 8 at a time | `finders.py` `Finder.find`; `config.json` / `config.py` `max_concurrent: 8` | At most 8 calls in flight. Answers are handled on the calling thread, in input order, so a killed run loses at most 8 | `max_concurrent: 1` in `config.json` → one at a time |
| Icypeas and Enrow out | `config.json` and `config.py` `finder_order` | `["findymail", "prospeo", "anymailfinder"]`. Their config blocks and prices stay | Add `"icypeas", "enrow"` back at the end of `finder_order` |
| Prospeo never gets a numbers-only LinkedIn id | `finders.py` `company_linkedin_for_prospeo` | A company URL like `linkedin.com/company/83172963` is left out. `company_website` still names the company | None (bug fix). Old: one numeric id made Prospeo answer HTTP 400 `INTERNAL_ERROR` to the whole 50-person call (171 in the plan's count). A `400 error` in `vendor_http_status` now is a regression; `400 not_found` is Prospeo's normal `NO_MATCH` |
| Prospeo waits once on a 429 | `finders.py` `Prospeo.throttle_reset_s = 60` | After `http.py`'s retries, one wait for its per-minute window (up to 60 s, or Retry-After if shorter), then one more try | Code: `throttle_reset_s = 0`. Old: no wait |
| Polling vendors stay single | `finders.py` `PollingFinder` | Always 1 at a time, whatever the config says | — |
| ICP pre-check 32 at once | `config.json` / `config.py` `icp.max_concurrent` | 32 | `8` |

### People search and spend (`context/process/workflows/batch/find.sh`, `tools/finder/`)

| Change | Where | Now | Off switch → old value |
|---|---|---|---|
| 16 accounts at a time | `find.sh` (`P="${FIND_PARALLEL:-${P:-16}}"`) | 16 | `FIND_PARALLEL=8` (the old `P=8` still works) |
| Apify capacity refusals retried | `apify.py` (`CAPACITY_REFUSALS`) | A 429, or a 402 `actor-memory-limit-exceeded` / `concurrent-runs-limit-exceeded`, is retried on the 1/2/4/8/15 s backoff. No run was created, so a retry can't double-charge | None. Old: the 402 raised at once |
| Spend guard | `spend_guard.py` (new), called from `find.sh`, Cursor `batch.py check` and `round.py` prepare | Under $10 left of Apify's monthly cap (`APIFY_MIN_USD`) = **refuse**. `find.sh` exits 1 before any account, Cursor `check` prints NOT READY, `round.py` prepare raises. Findymail with no capacity = **warn** only (Luka 2026-10-16: "as long as it works"). A failed balance read = warn | `SPEND_GUARD=0` skips it in `find.sh`. `batch.py check` has no switch. Old: no guard |

The guard reuses `tools/planner/daily_review.py`'s balance reads, so the guard and the daily review
always agree on a balance. Run it by hand with `python3 -m tools.finder.spend_guard`: exit 1 means
a refuse.

### Bank and Attio (`tools/ingest/`)

| Change | Where | Now | Off switch → old value |
|---|---|---|---|
| Each company saved once per run | `write.py` `Writer.plan_company_writes`; `run.py` | The company's first row writes the values all its rows carry, and the later rows skip. The bank report has `company_writes: {created, updated, unchanged, repeated, once_per_run}` | `DEDUPE_COMPANY_WRITES=0` → one write per row (10-15: 872 updates for 94 companies) |
| Retry-After as seconds or a date | `attio.py` `_retry_after_seconds` | Both forms are read, plus jitter of up to a quarter more (at least up to 1 s), capped at 60 s | None. Old: seconds only |
| A record create is never re-sent after a 5xx or no answer | `attio.py` `AttioCreateUnconfirmed`; `dispatch.py` `_enrollment_made` | Only a 429 retries a create. After a 5xx or a timeout, dispatch re-reads the person's enrollments and pushes against the one Attio made. If there is none, the push fails as before | None (bug fix). Old: the create was re-sent, which could make a duplicate enrollment |

### Dispatch (`tools/ingest/`, `context/process/workflows/`)

| Change | Where | Now | Off switch → old value |
|---|---|---|---|
| Reads only the batch's people | `dispatch.py --scope` | `batch` (the default) reads the queue's entry rows but loads only the routing's `people`. Everyone else stops `dispatch:not_in_batch`, decided from their entry row | `--scope queue` or `DISPATCH_SCOPE=queue` → loads all queued people (3,498 on 10-15, 90–100 s a run) |
| One dry run per batch, Claude Code | `workflows/batch/dispatch.sh` | A `DRY_ONLY=1` report for the batch (`*-dispatch-dry-check*.json`) under 60 minutes old counts as its dry run, so the apply goes straight on. The apply's own pre-flight still checks everyone before every push | `DISPATCH_ONE_DRY_RUN=0` → always dry-run again |
| One dry run per batch, Cursor | `workflows/batch-cursor/round_dispatch.py` | The preview (`round.py dispatch` without `--apply`) checks only the approval line and `approve_drafts`, and prints `gate: not previewed`. Each batch's gate runs once, in the apply run, right before that batch's push | `DISPATCH_ONE_DRY_RUN=0` → the old three dry runs: preview gate, apply gate, and dispatch.sh's own |
| Smartlead analytics scanned once per run | `smartlead.py` `reports_invitations = False`; `dispatch.py` | The lead cap stays the run's one analytics scan (1 GET plus 1 per campaign). The end-of-run invitations count skips Smartlead, since an email provider has none | Code: `reports_invitations = True` → a second full scan |

### Cursor round and research

| Change | Where | Now | Off switch → old value |
|---|---|---|---|
| Waves held only by stages with jobs | `batch-cursor/round.py` (`SETTLE_S = 180`, `WAVE_HOLD_STAGES`) | Once a wave has jobs, only `prepare`, `contact2`, `hooks-write` and `hooks-judge` hold it open, for up to 180 s. The email lookups and `finish` never hold it. The wave record keeps `held_s` | `round.py next --hold-all --settle 120` → every running stage held, 120 s |
| Research discover 4 people at once | `tools/research/discover.py` (`DISCOVER_THREADS = 4`) | Only the Exa calls run on threads. Each person's result lands in input order (costs, ledger, packs). After a credits refusal, no new search is sent | `RESEARCH_DISCOVER_THREADS=1` → one at a time |
| Exa 2 searches/s per process | `tools/research/exa.py` (`QPS = 2.0`, thread-safe client) | 2/s. A search in flight counts against `max_searches` | Code: `QPS = 4.0` (no env switch) |

### Reports: throttling is now visible

- Each report now carries `throttled: {vendor: n}`: the 429s it retried and recovered from.
  Absent means 0. The reports are finder `find` and `contact` (via `http.py` and Apify), the bank
  (`attio`) and dispatch (`smartlead`).
- Dispatch also records `ratelimit_min_remaining`: the lowest `x-ratelimit-remaining` Smartlead
  sent during the run.
- A call that still ended on a 429 isn't counted under `throttled`. It shows in the contact
  report's `vendor_http_status`.
- The v5 contact prompt (`batch-to-review-v5.js`) now says the waterfall is 3 vendors, so zero
  finds from Icypeas or Enrow is expected.

## 5 · Live tests so far

**Test 1: email lookups.**
- **Run:** `canary-oct16-b1c1-contact`, 2026-10-16 14:19–14:21 UTC.
- **Report:** `tools/finder/runs/2026-10-16-canary-oct16-b1c1-contact.json`.
- **Setup:** a dry run, so no Attio writes, but the vendor calls were real. It used cursor-oct15a
  b1's people: 52 arrived and 22 reached the email finders.

| Measure | Result |
|---|---|
| Email lookups per person | **13 s → 1.7 s** (finders stage 38.1 s for 22 people) |
| Hidden 429s | **0** (`throttled: {}`) |
| Prospeo 400s | **0** (22 answers, all HTTP 200: 2 found, 20 not found) |
| Anymailfinder | 4 found, 18 not found, all HTTP 200 |
| Findymail | 10 × HTTP 402 refused, then 12 not sent (the 3-refusal stop). Unfunded |
| Cost | **$0.23** ($0.2254); whole run 79.6 s |

**Test 2: one real Claude Code batch, `loop-oct16-b32`.**
- **The batch:** 25 accounts, picked in `6cb11c6e`.

| Step | Result | Baseline (cursor-oct15a) |
|---|---|---|
| Find | **4.6 min** for 25 accounts (first start 14:28:42 to last end 14:33:19 UTC, 277 s, 16 at once). Mean 104 s per account, longest 179 s. No `throttled` in any find report. Scaled: **about 12 min per 100 accounts** (ESTIMATE) | 24.3 min for the round |
| Find failures | 24 of 25 exit 0. `vastland.com` exit 1 on the "row arrived twice" bug, and its retry (`find2`) failed the same way. Fixed later on 10-16 (section 7) | — |
| Bank | **10.2 min** (report window 14:35:15–14:45:27 UTC, 612 s). `company_writes`: 24 updated, **207 repeat saves skipped**, 0 created. Attio throttled 0 (`tools/ingest/runs/2026-10-16-loop-oct16-bank.json`) | 25.9 min, 872 company updates (one 4-batch bank) |
| Contact rounds, research, review, dispatch | In progress | — |

- One batch's bank time isn't like-for-like with a 4-batch bank. Most of it is the one CRM load,
  and test 3 is the real comparison.

## 6 · MEASURED RESULTS (loop-oct16-b32, dispatched 2026-10-16)

The plan's test 2 bars are in the "Pass" column. Source: the batch's run reports (find, bank, contact c1–c8,
research, dispatch-dry-check, dispatch) and `batch_log.py verify` (0 mismatches against Attio).

| Measure | Pass | loop-oct16-b32 |
|---|---|---|
| Apify runs at once / all succeeded | ≤ 16 / yes | 16 at once (25 find reports, peak overlap 16); 24 of 25 ok, the 1 failure was the "row arrived twice" bug (fixed the same day); 0 throttled |
| Bank company updates = companies | equal | 24 updated for 24 companies; 207 repeat saves skipped (cursor-oct15a: 872 for 94) |
| Attio 429s (bank + dispatch `throttled`) | 0 | 0 |
| Email rounds: time and finds per vendor | — | 8 rounds, 6.7 min in total (lookup step 15–55 s per round, vs 682 s for one oct15a round); 0 throttled; finds Prospeo 10, Anymailfinder 7; Findymail answered 402 every round (unfunded) |
| Dispatch runs (dry + real) | 1 + 1 | 1 + 1: gate 1.8 min, push 2.9 min, `scope: batch` (oct15a: 12 + 4, 52.8 min for 4 batches) |
| Smartlead `ratelimit_min_remaining` | ≥ 80 | 133 of 200 |
| Sequenced per account | ≥ oct15a's | 1.04 (26 sent / 25 accounts) vs oct15a's 1.65: below the bar on this sample. Cause: these 25 accounts had 6.8 banked target-role people each vs 9.4; every conversion step matched oct15a (picks/banked 17.6% vs 18.2%, benched level_taken 51% vs 52%, lookups failed 20% vs 22.5%), so not the speed-up. Test 3 (100 accounts) is the comparison |
| Batch time, pick → dispatched | — | pick → Attio review 66.5 min (pick 2.2, find 4.6, bank 10.2, listings + lookups + writing + render 49); then Luka's review; dispatch 4.7 min. Sent 26 of 30 picks (1 held: listing gone; 1 no email; 2 LinkedIn without a stamped hook) |
| Vendor spend | ≤ $4.50 (runbook bar) | $2.16 (find $1.39, email lookups $0.59, Exa $0.18) |

**Verdict:** every speed and safety bar passed; the sequenced-per-account bar missed on account mix, not process.

**Test 3, cursor-oct16a (full 4-batch Cursor round, 2026-10-16): passed on process time.**

| Measure | cursor-oct16a | cursor-oct15a |
|---|---|---|
| Launch → all sent + writeback | 2h53 (173 min) | 3h56 (236 min) |
| Luka's review wait (all in review → approval) | 18.7 min | ~0 (approval relayed before review ended) |
| Process time without the review wait (pass ≤ 2h40) | **2h40 like for like (2h34 if the 5.2 min report drafting is also left out) — pass** | 3h56 |
| Prepare (check, sweep, pick) | 11.7 min | 11.6 min |
| People search (100 accounts) | 15.0 min | 24.3 min |
| Bank (Attio load) | 21.8 min | 26.2 min |
| Launch → all 4 in review | 2h18 | 2h49 |
| Approval → all dispatched + writeback | 16.4 min | 57 min |
| People contacted / per account | 167 / 1.67 | 165 / 1.65 |
| Drafts in review | 121 | 113 |
| `batch_log.py verify` | 0 mismatches | 0 mismatches |

Same yield per account, no credit alarm beyond the known Findymail warning. The next round of
optimisation (time, cost, output) starts from these numbers: `context/research/round2-optimization-2026-10-16.md`.

## 7 · Known gaps

- **"label: row arrived twice" (an old finder bug): FIXED 2026-10-16.**
  - The cause: the LinkedIn page repair's second people pull returned people the first pull had
    already returned. The same profile then reached the label stage twice, the ingest ledger
    raised (`tools/ingest/ledger.py:94`), and the account's whole find failed.
  - It hit 13 reports over 8 accounts since 10-09, e.g. `2026-10-09-research-oct09-find-hifipm-com.json`,
    `2026-10-13-cursor-oct14a-b1-find-birgorealty-com.json` and
    `2026-10-15-cursor-oct15a-b3-find-landlord-net.json`, then `vastland.com` in b32 (find and
    retry). The speed-up didn't cause it: the same bug hit at 8 at a time.
  - The fix (`tools/finder/find.py` `_repair_step`): the second pull's records whose ledger id the
    first pull already returned are dropped before labelling, and the pull row is flagged
    `linkedin:duplicate_profile` with the count.
  - Verified live: `canary-oct16-fix-find-vastland-com` ends balanced with 1 person found, $0.008
    from a cached pull, flag "3 already returned by the first pull". Finder suites pass
    (test_find 34, test_finder 9, test_apify 12, test_throttle_reports 3).
  - A failed account is still retried once under `-r2`, as before, for any other failure.
- **Findymail's parallel lookups are untested live.** The key is unfunded: the free read showed
  `has_capacity:false` on 10-16, and test 1 got 402s. Until it's funded, the 8-at-once path has
  only run against fakes. When it's funded, check the first contact report's `throttled` and
  `vendor_http_status` for Findymail.
- **The Cursor gate now runs per batch.**
  - The preview no longer shows every batch's gate before anything is sent. In the apply run, a
    failing gate stops that batch and every later one, but the earlier batches have already gone
    out.
  - Before, a gate problem in b3 showed up before b1 was sent.
  - The pre-flight still runs before every push. `DISPATCH_ONE_DRY_RUN=0` brings the full preview
    back.
  - The Claude Code side still runs its `DRY_ONLY=1` preview of all batches first.
- **The prod Lambdas don't have the `attio.py` change.** `gtm-ingest` and `gtm-reply-agent` still
  run the old Attio client: Retry-After read as seconds only, and a create re-sent after a 5xx.
  Deploying them is a separate step and needs Luka's go.
- **The money limits haven't moved.** On 10-16 the plan read:
  - Apify: $36.36 left of the $199 cap (about 5 rounds; the cycle resets 11-05).
  - OpenRouter: $5.39 left.

  The spend guard now refuses a round under $10 of Apify, but funding is Luka's (plan Phase 0).
- **Three numbers are code constants only:** Exa's `QPS`, Prospeo's `throttle_reset_s` and the
  spend guard's `APIFY_MIN_USD` ($10). None has an env switch (Smartlead's `reports_invitations`
  is a code flag too).

## 8 · What was deliberately NOT done

From the plan (§5) and the analysis (§4–5):

- **No bulk or webhook endpoints** at Findymail, Anymailfinder or Enrow. **No splitting** of
  Prospeo's bulk calls.
- **No parallel Attio writes** (bank) and **no parallel Smartlead pushes.** Measure after the
  call cuts first. Dispatch stays one batch at a time across both systems.
- **No early listings research.** Email lookups first, then listings only for planned accounts,
  is Luka's 10-09 idea and needs his call. Also not done: more than 6 subagents at once, and
  preparing round N+1 while round N runs (that changes the one-round-at-a-time rule).
- **Not built from the analysis's "do now" list:**
  - #2: at most 5 firms per listings subagent (about −35% tokens).
  - #5: lighter subagent inputs (about −5 to −10% tokens).

  The Exa budget cut (6 per firm) is also open. Token savings in general are still open.
- **No shared rate-limiter service,** no fallback models, no OpenRouter Batch API. The qwen
  model's reasoning stays on until a replay of past verdicts and Luka's go.
- **Kept on purpose, because they protect output:**
  - the judge
  - one batch at a time, with a check before every push
  - Luka's 6 lookup rounds plus the final round
  - the model
  - the per-person research steps (identify, openers, hooks)

## 9 · Rules for the next agent

- **Read `throttled` in every report.** A non-zero count means a vendor pushed back.
  Several in one run means stop raising numbers.
- **Raising any number** (8 lookups, 16 finds, 32 ICP calls, 4 discover threads, 2/s Exa) needs
  the vendor-limit check in section 3 redone first, with its source.
- **Never add parallel calls to Attio or Smartlead.** Cut calls instead.
- **A spend-guard REFUSE stops the round.** Relay the line to Luka verbatim. Use `SPEND_GUARD=0`
  only on his word, since topping up Apify or raising its cap is his call.
- **When a switch is used,** name it and why in the batch report and the round report.
