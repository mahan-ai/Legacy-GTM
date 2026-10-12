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

## 2026-10-12 — first round of four dispatched end to end (loop-oct12-b21, b23, b24)

First full round of 4 × 25 accounts, and the first round taken all the way from
fresh accounts to Smartlead from the box. **b22 is not in these numbers**: its
contact step backgrounded a round behind a Monitor task and the workflow's exit
killed the process, so it never froze a final plan and was never dispatched
(`resumeFromRunId` cannot recover it — both attempts are journalled as completed
with an incomplete payload). LinkedIn ran in b21 only, per the 10-09 fix, and its
8 picks were deliberately left unqueued. Source: `context/history/batch-index.jsonl`,
the batches' final plans, and the three `*-dispatch.json` run reports.

| Per 25-account batch | b11–b12 avg | b21 | b23 | b24 |
|---|---|---|---|---|
| 51–250 accounts | 12 | 12 | 10 (+1 unknown) | 12 |
| Leasing-role people found | 191 (7.6 / account) | 246 (9.8) | 162 (6.8) | 233 (9.3) |
| Picks in the final plan | 48.5 | 54 | 43 | 44 |
| Picks with a verified email | 45.5 | 45 | 43 | 43 |
| Email find rate (lookups that ran) | 61.5% | 62% | 63% | 53% |
| Personalized emails into review | 39 | 32 | 29 | 26 |
| **Dispatched to Smartlead** | — | **42** | **41** | **38** |
| Vendor spend | $2.89 | $3.53 | $2.96 | $3.26 |
| Spend per emailable pick | $0.064 | $0.078 | $0.069 | $0.076 |
| **Spend per dispatched email** | — | **$0.084** | **$0.072** | **$0.086** |

- **121 emails dispatched** (42 + 41 + 38), every batch matching its dry-run gate
  to the lead: `routed == pushed == enrollments_created`, all ledgers balanced,
  zero failures and zero rollbacks. Smartlead's own lead count went 710 → 831,
  +121. E written for 12 Oct: Sales 61, Content 34, Podcast 18, Mentorship 8.
- **Vendor spend for the three dispatched batches: $9.74** (finder $7.12 ·
  contact $2.08 · Exa hooks $0.55), or **$0.081 per email actually sent**.
  Every batch stayed inside the $4.50 bar. b22 spent a further ~$2.25 for nothing
  dispatched.
- Contact ran 7–8 rounds per batch with **0 vendor errors**. Waterfall cost split
  across the three: Findymail $1.00, catch-all probes $0.60, Anymailfinder $0.22,
  verification $0.14, Enrow $0.05, Icypeas $0.04, Prospeo $0.03. Per-vendor
  *find* counts are not broken out in this round's reports, only cost by kind.
- **Bars missed.** Picks in the final plan came in under the ≥48 bar on b23 (43)
  and b24 (44), and people banked missed ≥190 on b23 (162). Both are supply, not
  spend: b24's contact used $0.78 of a $2.00 ceiling with 0 `budget_exceeded`,
  and b23 needed no contact round at all because find had already emailed every
  pick. With 19–22 of 25 accounts carrying a usable listing and a 3–4 person cap
  per company, there were not 48 eligible people to pick. b21 cleared it at 54.
- The round produced **87 personalized emails into review** against a target of
  "about 150 new email leads" — the 4-batch round was sized for ~150 and lost
  b22, so it landed at 121 dispatched.
- **20 picks never went out, all correctly.** 10 held at pre-flight (b21 3,
  b23 2, b24 5 — all `hook`/`no_first_name`, i.e. never drafted so never
  approved), 2 content picks with no email address, and b21's 8 LinkedIn picks,
  which stay unqueued because `linkedin_approve_queue.py --apply` was not run.
  `li-podcast-l4-mahan-no-note` is also still `Draft`, so that lane needs both a
  queue approval and an activation before it can send.
- **Two copy/data defects caught at the gate, one fixed.** b24 record `2fed115a`
  (buchbinderwarren.com) had its Attio name stored reversed — `first_name`
  "Buchbinder", `last_name` "Susan" — so `greeting_first_name` returned
  "Buchbinder" and `real_first_name` returned True, meaning **pre-flight does not
  hold it**: it would have sent "Hi Buchbinder,". Luka ruled fix-and-send; the
  name was corrected, the row re-rendered to "Hi Susan," and re-approved, and it
  went out in the 38. A sweep of all 55 rendered rows in b23+b24 and all 32 in
  b21 found this as the only greeting defect. The second is Anna De Rosa (b21),
  a content pick whose email domain is `cbre.com` under a `woodbranch.com`
  account — a different company, not a sibling brand; the 10-09 fix only rejects
  foreign-*country* domains. Luka approved all, so she was dispatched.
- **`pick.py --apply` wrote 88 `icp_status` verdicts from a non-deterministic
  classifier.** Run twice on the same 129 candidates minutes apart, 7 verdicts
  flipped. tjbc.com (The John Buck Company, "vertically integrated commercial
  real estate") flipped `out_commercial` → `in_icp`, was pinned into b21 and had
  `icp_status = "In ICP"` written to Attio. It cost a slot and produced one pick,
  held as deceased. Attio still carries that wrong verdict; unchanged, as §6
  forbids changing `icp_status` on judgement alone.
- **The dispatch itself failed once before it succeeded.** The first live run died
  on `TimeoutError` in `preflight.check_campaigns` → `provider.accounts()`, which
  issues one `/email-accounts/{id}/warmup-stats` request per mailbox (143 serial
  requests, 60s timeout each). It failed *before* the enroll/push loop, so it sent
  nothing and left no enrollment rows — verified against Attio and against
  Smartlead's unchanged 710-lead count. A probe returned 143 mailboxes in 60.8s
  and the re-run went clean. That pre-flight read is the most fragile thing in
  front of a dispatch and cost one full attempt in a day.
- Time per batch (minutes): listings 7–134 (b24 7.2, b21 134, b23 134), contact
  78–116, openers 64–85, find 6–11, review 0.6–1.7. Listings and contact remain
  the long poles, and listings is now bimodal rather than merely slow.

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
