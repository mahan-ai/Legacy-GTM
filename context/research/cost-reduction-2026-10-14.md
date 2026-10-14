# Cost reduction: where a round's money goes, and how to cut it (2026-10-14)

Asked by Luka after round cursor-oct14a: the people search looked too expensive. Four research
agents produced the evidence:
- an Apify billing audit (read-only API)
- the batched-pull design, with one live probe costing $0.07
- outside pricing research
- a pipeline-wide waste audit over the run files

Nothing was built. **VERIFIED** = read from Apify's API or our run files. **ESTIMATE** = derived.

## 1. What a round really costs (cursor-oct14a: 98 accounts, 158 pushed)

| Paid step | Logged by us | Really billed | Source |
|---|---|---|---|
| People search (Apify harvestapi company-employees, 510 runs) | $9.34 | **$12.38** (VERIFIED) | Apify `chargedEventCounts`: 495 starts × $0.02 + 992 profiles × $0.0025 |
| Email verify + catch-all probes (Apify vulnv, 60 runs) | $0.77 | **$1.73** (VERIFIED) | Apify `usageTotalUsd` |
| Email finders (Findymail 1.16, Anymailfinder 0.28, Prospeo 0.12, Enrow 0.10, Icypeas 0.04) | $1.70 | $1.70 | contact reports |
| Hook research Exa, code side (103 searches) | $0.72 | $0.72 | hooks `state.json` |
| Exa used by Cursor subagents (listings, identify, opener checks) | **not logged** | $1.2–6 (ESTIMATE) | 55 prompts, about 154 cited URLs |
| Presence (b1), finder Exa + LLM, pre-check | $0.43 | $0.45 | run reports |
| **Total** | **$12.96** | **about $18–23** | |

What that comes to:
- **Per account:** about $0.18–0.23. Luka's "$0.25 per account" was close; our logs said $0.13.
- **Per pushed lead:** about $0.11–0.15.

**Why the logs are low:** Apify reports $0 when a run first finishes. The charges land 3–10 s
later, after `apify.run_actor` has already read the cost. `pulls.py` then falls back to an
estimate with stale prices: $0.01 per start instead of $0.02, and $0.004 per profile instead of
$0.0025. The 10-12 Claude Code round shows the same gap: $15.83 logged against $23.80 billed.

**The Apify plan:** Scale, $199/month. $137 of it was used by day 8 of the cycle (10-06..11-05),
so it runs out around day 11–12.

## 2. People search: the batched pull (the biggest lever)

### What costs the money

- **We start one Apify run per account per search.** There are 5 searches per account:
  - E: executives
  - L: leasing managers and directors
  - A: leasing agents
  - O: operations
  - X: owners and C-suite
- **Every run pays a $0.02 start fee.** That's 80% of the bill.
- **192 of the 510 runs (38%) returned nobody,** and each still paid the fee.
  - O was empty in 68 of 102 runs.
  - L was empty in 60.

### What the live probe showed (one run, 5 companies, X search, $0.07)

- **One start fee for 5 companies.** The 5 single runs cost $0.165; the batched run cost $0.07.
- **Results matched closely:**
  - 3 of 5 companies returned the same or similar people.
  - One company gained a President.
  - **One company listed by a numeric LinkedIn id returned 0** in the batch, against 6 singly.
- **Apify doesn't say which company a person was found for.** Every item lists all 5 companies.
  Attribution has to come from the person's current job: company name first, then the LinkedIn
  company id, then a distinctive name word. That matched all 20 people.
- **Batching has two limits** (vendor readme):
  - `one_by_one` mode still charges a start fee per company, so it saves nothing.
  - Only `all_at_once` shares one fee. It allows at most 10 companies per run; past that,
    LinkedIn search "will miss some profiles".
- **The cap works differently in a batch.** `all_at_once` has no per-company cap, only a cap for
  the whole run.

**Correction to the first estimate given to Luka:** $12.38 → about $2.90 was wrong. The realistic
figure is **$12.38 → about $6.40 (−49%)**, for three reasons:
- the 10-company limit
- keeping the leasing-agent search one company per run
- guarded single-company fallbacks

### Recommended design: batch up front, cache per account

```mermaid
flowchart LR
  F[find.txt: the round's accounts] --> P[NEW prepull: E, L, O, X searches, 10 accounts per run]
  P --> C[(cache: runs/date-label-pulls.json, per account + search + filters, 3 days)]
  F --> S[find.sh: per-account finder, unchanged]
  C -->|hit: use cached people, charge a share| S
  S -->|miss or guard tripped: single search as today| A[Apify single run]
  S --> B[bank.py, round.py, batch.py: unchanged]
```

**How it works:**
1. A new step, `python3 -m tools.finder prepull --list <find.txt>`, runs at the top of find.sh.
   - It runs the E, L, O and X searches in batched runs of up to 10 accounts.
   - It writes one cache file.
2. The per-account finder reads the cache before paying.
   - **On a hit,** it uses the cached people and records its share of the run's cost.
   - **On a miss,** it does a single search exactly as today.
3. **Fails safe.** If the prepull step fails, the round behaves and costs exactly as today. Report
   names, find.sh's per-account runs, bank.py, round.py and the Claude Code workflow don't change,
   so both systems keep working.
4. **Agents (A) stay one company per run.** Their 5-person cap is the only cap that actually limits
   results: it bit 64 times in 337 reports.

**Guards:** if a guard trips, that account is simply searched singly.
- A failed run is not cached.
- A run whose log names a bad company page is re-run without that company.
- A run that hits its total cap is not cached.
- An account with zero results across all 4 batched searches is searched singly.
- Numeric-id company pages are never batched.
- A person whose account can't be identified is counted, never banked.

**Also fix:** the cost logging. Wait for Apify's charges to settle, compute cost from the events
times their prices, and set `maxTotalChargeUsd` on every run.

| Per 100-account round | Today | After |
|---|---|---|
| Start fees | $9.90 | about $3.90 (batched $0.80, single fallbacks $0.50, agents $1.90, repairs $0.70) |
| Profiles | $2.48 | $2.48 |
| **People search** | **$12.38** | **about $6.40** |

**Optional:** also batch the agent search at 11–50 firms (about $5.50), or everywhere (about $4.60).
Batching everywhere changes the 5-agent cap into a shared cap per run.

**Before turning it on:** one live 10-account check, batched against single runs, about $1.20.
**Build:** about 3–4 h of agent work, with offline tests built from the probe's fixtures.

## 3. Other cuts, ranked by $ per 100-account round

| # | Cut | Today | Saves | Effort | Risk / ruling needed |
|---|---|---|---|---|---|
| 1 | **Log the subagents' Exa calls and cap them.** Add `--run` logging to `exa_cli.py`. Prompts use it instead of the MCP. Cap at 6 calls, 3 results, 900 characters. Today `listings.py:131` says "about 25 calls per firm" while `.cursor/agents/batch-listings.md` says 6 | $1.2–6 unseen | $0.5–5 | S | none; it also prevents surprises like the 10-13 Exa outage |
| 2 | **Reuse a finder result by domain, not by label.** A relaunch re-searches under a new label and reuses nothing | $0 this round; $2.2–3.6 per relaunched round (63 repeat searches 10-05..10-14 cost $5.88) | all of it | S | none |
| 3 | **Cache the catch-all probe per domain.** It re-probes every domain on every lookup round: 170 probes on 94 domains. A "No" grades the same as no probe at all | $1.02 | $0.46 | S | none. Dropping the probe entirely saves $1.02 but needs a ruling (`decisions.md:69`) |
| 4 | **Reuse paid finds from a lost lookup run.** Claude Code path only: the 10-12 round paid 106 people twice | about $1 when it happens | all of it | S | none |
| 5 | **Fix the finder crash on duplicate repair results.** birgorealty and naiemoryhill lost their people and get paid for again | $0.43 | $0.43–0.86, plus 10–25 people recovered | S | none |
| 6 | **Drop the Icypeas and Enrow lookup steps** | $0.14 | $0.14 | S | Luka's call (added 10-08). All-time: 67 paid finds, 3 sendable |
| 7 | **Stop verifying convention guesses twice** | $0.15 | $0.15 | S | none |
| — | Lookup rounds 4–6: 2–5× more per email, but 60–66% of that is the re-probing in cut 3 | $0.16 | about $0.10 after cut 3 | — | keep 6 rounds (Luka) |
| — | Changing the waterfall order: misses are free, and Findymail is already first and cheapest | | at most $0.06 | — | not worth it |

**People search, vendor by vendor (re-checked 10-14 after Luka asked).** Per 100 accounts,
for about 1,000 LinkedIn-quality profiles across our 5 searches:

| Route | Price | About $ per 100 accounts | Verdict |
|---|---|---|---|
| HarvestAPI data via Apify, today (one run per account per search) | $0.02 a run + $0.0025 a profile | $12.38 (VERIFIED) | the waste is the start fees |
| **Same, batched (section 2)** | same | **about $6.40** (floor about $3.30 with perfect batching) | **cheapest LinkedIn-quality route** |
| HarvestAPI lead search via Treg (`harvestapi.linkedin.leads.search`), or bought direct from HarvestAPI | $0.10 per page of 25 rows (Treg passes the provider's rate). Direct buys are prepaid top-ups that expire after a year | about $6–8 batched, plus about $10 more if agents stay one company per call | dearer: $0.004 a row against Apify's $0.0025, with no saving on the agent singles. It's the same search the Apify actor uses (HarvestAPI docs) |
| HarvestAPI basic profile search (`harvestapi.linkedin.profile.search`) | $0.004 per call | — | **unusable:** title searches come back as anonymous "LinkedIn Member" rows (HarvestAPI's own guide) |
| Non-LinkedIn people search via Treg (Icypeas $0.00038, LeadMagic $0.00125, Hunter $0.00245 a row) | per row | $0.5–2 raw, plus a LinkedIn current-job check at $0.004 a person | cheapest raw, but noisy: 39 of 42 wrong extras in the bake-off came from these. Fit: an L4 add-on gated by a current-job check, about $0.06 an account. Not a replacement |
| Public-index Apify actors (generous_fog, apt_marble, $2 per 1,000) | per profile | about $2 | built from Google's index, not LinkedIn's search; precision untested. Not recommended |

**About our Apify price:** we pay $0.0025 a profile. The actor's base label says "$4 per 1k", so our
Scale plan (Silver tier) probably buys a discount. **Leaving the $199 plan would likely raise the
profile price** (exact tier prices are unpublished).

**Correction to the pricing research:** it named "route people search through HarvestAPI direct or
Treg" as the biggest lever. That's wrong once the costs are worked out per profile, for two reasons:
- The $0.004 endpoint it cited is the basic search, which can't see titled profiles.
- Lead search costs more per row than the batched Apify path.

**Outside options (pricing research), none better than the above:**
- **An Apify plan upgrade** doesn't remove the start fee.
- **HarvestAPI's direct API** has no start fee, but its prepaid credits expire after a year, which
  breaks the billing rule.
- **Treg's HarvestAPI lead search** is $0.10 a call: dearer per account than our batched pull.
- **Our email waterfall** already sits at or near the best pay-as-you-go price for every vendor.

**Treg's role stays volume, not cost:** per the bake-off, an L4 add-on gated by a current-job check,
at about $0.06 an account.

## 4. After all the cuts

| | Today (true) | After cuts 2.1 + 3.1–3.7 |
|---|---|---|
| Round (100 accounts) | about $18–23 | **about $10–11** |
| Per account | $0.18–0.23 | about $0.11 |
| Per pushed lead | $0.11–0.15 | about $0.07 |
| People search to load the remaining ~1,100 In-ICP accounts (once) | about $140 | about $70 |

## 5. Decisions for Luka

1. Build the batched pull (prepull + cache) and the cost-logging fix, for both systems?
2. Batch the agent search at 11–50 firms too (−$0.90 a round; the 5-agent cap becomes a shared cap for 10 small firms)?
3. Drop the Icypeas and Enrow lookup steps (−$0.14 a round)?
4. Catch-all probe: cache it per domain (no ruling needed), or drop it entirely (−$1.02; reverses `decisions.md:69`)?
5. The prepull handles a whole round's accounts in one step. It doesn't bank or write CSVs. OK as an exception to "25 per batch"?

## Vendor health note (same day)

Prospeo answered HTTP 400 INTERNAL_ERROR on every call in batch b4 (106 errors across lookup
rounds c1–c5), and on none in b1–b3. Its account is healthy: STARTER plan, 1,930 credits left,
renews 2026-11-08 (read 10-14). This is the known intermittent Prospeo 400. It cost nothing (a miss
is free), but probably lost a few finds in b4.

Sources:
- Apify API: actor-runs and per-run `chargedEventCounts`, read-only, 10-14.
- Probe run `KzLvTtTmiAMs1mcum`, with evidence in `/private/tmp/claude-501/batched-pull-research/` (session-local).
- `tools/finder/runs/*cursor-oct14a*`, `tools/research/runs/*cursor-oct14a*`, `tools/ingest/runs/*cursor-oct14a*`.
- Pricing pages: apify.com/harvestapi/linkedin-company-employees, docs.apify.com (pay-per-event), docs.harvestapi.io, exa.ai/docs/reference/pricing, and vendor pricing pages.

## 6. Live test of batching (2026-10-14, 10 accounts, $1.54 billed) — FAILED the bar, kept OFF

Built and tested the same day (`tools/finder/prepull.py`, `persona_pulls.batch.enabled: false`).
10 cursor-oct14a accounts (5 at 51–250, 5 at 11–50) were searched both ways, today, for E, L, O
and X. Matched by LinkedIn profile id.

| | Single (today's way) | Batched |
|---|---|---|
| People found (9 batchable pages) | 102 | 85 (**recall 85%**; the bar was 95%) |
| Accounts that lost everyone | — | 0 |
| Wrong-account matches | — | 0 |
| Cost for these 10 accounts (E, L, O, X) | $1.09 | $0.44 if every search is cached (−60%); $0.91 as built (−17%) |

- **The loss is real, not LinkedIn drift.** Two single searches a day apart agreed on 96 of 98
  people. About half the missing profiles are at other firms, so labelling would drop them anyway.
  But about 6 real people were lost, clustered in the owner/C-suite search:
  - RedPeak's founder, Mark Windhager (both profiles)
  - Gerard Diaz
  - Ginger Benz
  - Jake Colson
  - Giancarlo Gonzalez
  - LaMar Moore
- **Why "as built" saves only 17%.** One unmatched person blocks the cache for every company in
  that run. The executive search almost always returns some LinkedIn noise (people at unrelated
  firms), so its accounts fall back to single searches.
- **Verdict.** Losing founders isn't worth about $5 a round. People search stays on single runs.
  It might be worth a later re-test with these changes:
  - 5 companies per run
  - the owner search kept single
  - the unmatched-person guard relaxed to people who plausibly belong to the run's companies

  Each test costs about $1.

**What shipped instead:**
- **Truthful costs:** Apify's real bill is read after it settles, at true prices, with a spend
  ceiling on every run.
- **Exa logging:** every call the Cursor subagents make through `exa_cli.py` is logged
  (`tools/research/runs/exa-calls-<date>.jsonl`) and counted in the round report.
