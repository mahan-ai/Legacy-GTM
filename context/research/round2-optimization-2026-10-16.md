# Second optimisation round: cursor-oct16a (2026-10-16)

Scope (Luka 2026-10-16): the agent process only; email capacity and the prospecting plan are his.

**Next action:** build "do now" rows 1–3 first. That's about 1 day of work. ESTIMATE: it takes 15–18 min off each round and adds 10–14 decision-makers.

**Short answer**
- Like for like, test 3 took **2h40, not 2h34** (section 1). It still meets the ≤2h40 bar, and it's 77 min (32%) faster than oct15a.
- The time saved came from code: dispatch −42 min, lookups −19, find + bank −14. **The AI part didn't get faster.** Everything after lookups grew by 3 min.
- Vendor cost was flat: **$0.076 per person contacted** (oct15a $0.078).
- Yield was flat at 1.67 per account. **The biggest leak is a bug**: the same person stored twice in Attio, which blocks 14 L3/L4 slots per round.
- I checked these against the run files myself: the timeline, b2's 10.1 min idle, $12.75, the catch-all repeats, 21 of 23 twins, the find tail and the bank preload.

## 1. Where the time went (slowest batch, minutes)

| Step | oct15a | oct16a | Change |
|---|---|---|---|
| Pick | 12.4 | 11.8 | −0.6 |
| Find | 24.4 | 15.1 | −9.3 |
| Bank | 26.2 | 21.9 | −4.3 |
| Batch prepare + first listings research | 17.3 | 15.4 | −1.9 |
| Email lookups (slowest batch) | 43.3 | 24.7 | −18.6 |
| Lookups done → all in review | 45.6 | 48.7 | **+3.1** |
| Report drafting (agent) | 5.9 | 5.2 | −0.7 |
| Approval → sent + writeback | 58.8 | 16.4 | −42.4 |
| **Process total** | **236.5** | **159.8** | **−76.7** |

Your review wait is left out: 2.4 min on oct15a, 13.3 on oct16a.

- **The 48.7 min after b2's lookups:**
  - 10.1 min idle. The next AI round left 73 s before b2 finished.
  - 6.9 min on a second listings round for **one firm** the first round skipped.
  - 29 min across 3 more AI rounds.
- **Every AI round costs 7–11 min, whatever its size.** One holding a single firm took 7.0 min.
- **Two record fixes:**
  - oct15a's launch → all in review was 2h49, not 3h10 (`18-batch-speedup.md:200`).
  - "2h34" also dropped 5.2 min of the agent drafting the report, which oct15a counted.

## 2. Cost per person contacted

| Item | $ | Per contacted |
|---|---|---|
| Apify people search | 5.67 | 0.034 |
| Email lookups (catch-all check $1.25 of it) | 4.17 | 0.025 |
| Exa, subagents + hooks | 2.33 | 0.014 |
| Other | 0.57 | 0.003 |
| **Total** | **12.75** | **0.076** |

- AI tokens: about 23.8M, or about 143k per person contacted. ESTIMATE from a model of each job's size. The real number is on Cursor's usage page; the repo doesn't have it.
- **Waste 1: the catch-all check repeats.** 228 checks on 95 domains, and every answer was "No". That's **$0.73 per round** spent on nothing (measured). A "No" isn't saved, so every lookup round checks the same domains again.
- **Waste 2: big listings jobs.** One subagent carries up to 22 firms. Token use grows faster than the work does.
- **The approved "≤5 firms per subagent" fix can't run at today's cap of 6 subagents.** The code makes one job per batch and splits it only into spare slots. 19 single-prompt jobs would need 4 listings rounds, about +20 min. It needs a higher cap first, which is your call.
- **Waste 3: oversized inputs.** Each writer and judge reads the whole 68–79 KB plan plus both skills (31.6 KB) just to find one person's lane.

## 3. Output: where good people are lost

- 167 contacted from 100 accounts: 2.02 per account at 51–250 firms, 1.37 at 11–50. 14 accounts got nobody.
- **Twin records:**
  - 23 lookups found an email but were stopped because another record already had it. All 23 were L3/L4.
  - In 21 of them, that other record was a persona-less one at the same account, almost certainly the same person. Both get blocked.
  - That left 14 L3/L4 slots empty and 4 accounts at zero. oct15a had the same pattern (18 of 21).
- **Finding more people doesn't help.** This round found 75 more people than oct15a (966 vs 891) for 2 more contacted. The extras were benched because their level was already filled.
- **The ceiling is one person per level per account.** 548 people were benched for it. That's your rule, so I only measured it.
- **Two quality slips went out:**
  - One senior-apartments listing email (Greentree Glen).
  - 6 people at accounts our own process had called out of ICP (CLASS, TNWLC, Zeller).

## 4. Options

**Do now: pure engineering, output same or better**

| # | Change | Min | $ / tokens | Contacted per account | Risk | Effort |
|---|---|---|---|---|---|---|
| 1 | When the email sits on a persona-less record at the same account, treat it as the same person. The usual replied, in-sequence and 90-day checks still run | 0 | −$0.33 of wasted finds | **+0.10 to +0.14** | A June record may have replied or opted out. The checks cover it; do a free 15-min Attio read of the 21 first | ½ day |
| 2 | The first listings round researches all 25 accounts in each batch (`batch.py:737`), so there's no second round | −7 to −11 | +$0.18 Exa, +11% listings tokens | same | none | 1 h |
| 3 | A batch whose lookups have frozen their final plan holds the next AI round (`round.py:101`, `:696`) | −5 to −10 (−15 to −18 with #2) | 0 | same | Other jobs wait ≤1.7 min more | 1 h |
| 4 | Catch-all check once per domain per batch, kept in run files, not Attio | 0 | −$0.73 | same | none | 1 h |
| 5 | Lighter subagent inputs (approved #5): lane in the prompt, no plan file, identify doesn't read the copy skill | −4 to −12 | −5 to −10% tokens | same | Low. Check that the judge's verdicts don't change | 2–3 h |
| 6 | Stop reading a dead website after ~200 s (`teampage.py:244`) | −3.8 | 0 | same | The 4 slowest runs found nobody | 1 h |
| 7 | Read the CRM index while find runs | −6.6 | 0 | same | Data up to 30 min old instead of 15 | 3 h |
| 8 | Run the senior/nonprofit check on the listing in the opener; list every colleague at an "Out" account in the hold table | 0 | 0 | about 7 fewer bad sends | none | 1–2 h |
| 9 | "Listing not theirs" moves the person to the next fallback; a homepage that blocks us goes through the existing Exa fallback; fix the "Day St" false alarm | 0 | ~0 | +0.02 to +0.09 | low | 1 day |

- Combined, ESTIMATE (oct16a's measured steps minus each saving):
  - Process time: 2h40 → about 2h00–2h10.
  - Contacted per account: 1.67 → about 1.80–1.90.
  - Vendor cost: $0.076 → about $0.068 per person contacted.

**Needs your call**

| # | Change | Gain | Trade-off |
|---|---|---|---|
| A | Raise the cap from 6 to 12 subagents, then ≤5 firms per listings job | First listings round 14.4 → ~9 min; listings tokens −35 to −49% (ESTIMATE) | Cursor's real limit is untested. Exa allows 10 calls/s |
| B | Fund Findymail | +3 to +6 contacted per round. Funded days found emails for 35.5% of people vs 28.3% without | Pay-as-you-go spend; balance is −8,822 |
| C | Email lookup round 1 runs during the first listings round | −5 min | Reorders the steps you set |
| D | Bank writes 4 companies at a time | −9 to −10 min | Breaks the "no parallel Attio writes" rule |
| E | Count "Director of Ops & X" titles as heads of ops | +2 to +4 L3 | A persona rule change |
| F | Auto-hold colleagues at accounts the judge calls Out | about 6 fewer bad sends | The runbook says out-of-ICP is your call |

## 5. Don't change

- **Dispatch:** 16.4 min, one batch at a time. Smartlead's rate-limit headroom is already down to 46–56 of 200.
- **The judge and the hook preflight check:** all 4 judge holds were right, and the preflight caught all 10 people with no hook.
- **The "email already taken" guard for real clashes.** Fix 1 leaves it in place.
- **People search breadth:** capping it at 40 profiles loses 3 contacted. 24 contacted people came only from websites (22 of them L3/L4).
- **Identify and write stay separate subagents,** and identify still runs after lookups.

**Not verified:** token counts and each subagent's timing (the Exa log lives only on the Cursor box), and whether any of the 21 twins replied in June.

Source: workflow round2-optimization-analysis (run wf_9d2a2559-202), lenses time / cost / output / design; spot-checked by the main session (contact:email_taken 23 across the round's contact reports; catch_all_probe $1.25).
