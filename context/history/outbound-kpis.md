# Outbound KPIs

The numbers the daily batch review tracks, one dated block per review, newest
first. North star: **100 conversations by end of 2026** (a conversation = an
in-ICP person replying with interest, any campaign; Luka, 2026-10-07).
Costs are variable vendor cost only: no Claude tokens, no fixed stack
(Luka, 2026-10-08). Target roles are leasing-related only: C-suite (L4),
head of leasing or operations (L3), leasing manager (L2), leasing agent (L1).

Definitions:

- **Selected**: accounts a batch picked (25 per batch).
- **Bad**: `icp_status` Out, Unreachable or Borderline at review time.
- **Empty**: eligible, but no target-role person banked.
- **Good**: selected minus bad minus empty.
- **Found**: target-role people banked at the account.
- **Email-contactable**: sequenced + verified email on the bench + expected
  from not-yet-looked-up people at the measured find rate.
- **Sequenced**: pushed to Smartlead (in sequence, replied or recently contacted).

## 2026-10-09 — first two batches on the new process (loop-oct08-b11, b12)

New process: 12 + 13 size split, account pre-check, full-depth finder ($0.20 cap),
fixed waterfall (Findymail → Prospeo → Anymailfinder → Icypeas → Enrow) after the
convention step, plan lock for parallel batches (`context/process/workflows/batch/batch-to-review-v5.js`).
Source: `context/history/batch-index.jsonl` and the batches' final plans. Numbers
are to Attio review, before Luka's approval and dispatch.

| Per 25-account batch | b1–b10 avg | b11 | b12 |
|---|---|---|---|
| 51–250 accounts | 2.4 | 12 | 12 |
| Leasing-role people found | 79 (4.1 / account) | 186 (7.4) | 196 (7.8) |
| Picks in the final plan | 24 | 46 | 51 |
| Picks with a verified email | 17 | 44 | 47 |
| Email find rate (lookups that ran) | 43% | 59% | 64% |
| Personalized emails into review | 13 | 39 (2 rejected) | 39 (2 rejected) |
| Vendor spend | $1.19 | $2.86 | $2.91 |
| Spend per emailable pick | $0.07 | $0.065 | $0.062 |

- By size: 11–50 accounts gave 4.1 people and 1.5 emailable picks each (baseline
  3.3 found, ~0.8 sequenced per account); 51–250 gave 11.5 people and 2.2 emailable
  picks each.
- Where the emails came from (b11 + b12): convention (the domain's known pattern)
  49, Findymail 32, on file 5, Anymailfinder 2, Prospeo 1, Icypeas 0, Enrow 0.
- Icypeas + Enrow on the 189 hardest leftovers (three-vendor misses): 1 verified
  each; 6 new sendable emails in total from that pool at $0.094 each (Enrow
  charges finds only: 5 credits for 5 finds).
- Recover run (loop-oct08-rc1..rc3, 57 past accounts with open slots, no
  re-search): 62 picks, 58 with an email, 39 personalized emails into review
  (3 rejected), $0.66.

## 2026-10-08 baseline (10 dispatched batches: T1–T3 of 10-06, loop-oct07-b1..b7)

Source: Attio read-only through the planner's own screening
(`fill.screen_person`), the run files under `tools/*/runs/`, and Smartlead.
b8–b10 are planned but not dispatched (63 people await Luka's approval).

| Accounts | Count | Share |
|---|---|---|
| Selected | 249 | 100% |
| Bad | 36 | 14% |
| Empty | 29 | 12% |
| Good | 184 (182 unique) | 74% |

| Per good account | Value | Detail |
|---|---|---|
| Found (target roles) | **5.6** | L4 2.24 · L3 0.53 · L2 0.30 · L1 2.54 |
| · capped search (b1–b7, $0.10/account) | 3.5 | two of four LinkedIn pulls skipped |
| · full-depth search (T1–T3) | 11.4 | L4 3.1 · L3 0.94 · L2 0.65 · L1 6.7 |
| · 11–50 employees | 3.3 | |
| · 51–250 employees | 14.1 | |
| Email-contactable | **~2.5** | 1.04 sequenced + 0.42 ready + ~1.10 expected |
| Sequenced | **1.04** | 0.76 per selected account; 18.9 per 25-account batch (range 12–27) |
| No email, on LinkedIn | 0.93 | LinkedIn-channel candidates, before the 500+/active bar |

| Rates and cost | Value |
|---|---|
| Email find rate, pre-fix | 40% of lookups; 51% of lookups that ran (73 stopped by budget) |
| Email find rate, post-fix | ~60% estimated (b10: 18 of 30); Prospeo + Anymailfinder recovered 45 of 287 (15.7%) of Findymail's misses |
| Variable cost per sequenced lead | $0.07 capped search · $0.13 full depth |
| Recovered by the 10-08 waterfall re-run | 45 emails from 287 failed lookups, $1.23 |

**Original plan, for comparison.** ~29 targetable people per account
(`context/strategy/account-gap-strategy.md`, August: every office role, every
size); ~30-person LinkedIn rosters and 8.4 emailable per account on the 09-15
cohort (`context/history/finder-build-history.md`, "the rank-cap postmortem"; the broader role set). The gap to 5.6 is
the leasing-only role set, the $0.10 search cap, the 11–50 account mix, and
leasing agents' thin LinkedIn presence.
