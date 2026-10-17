# Cursor agent evaluation: rounds 10-13 to 10-16a vs the Claude Code path (2026-10-16)

**Answer:** Keep Cursor as the daily production operator. It runs rounds hands-off more reliably than the Claude Code path. Its weak spot is the AI writing, not the running:
- Grok is slower on every AI job.
- It is looser with facts in hooks and openers.
- Nothing in code stops a person the round itself flagged.

Fix those three, and let Claude Code own building, fixing and the odd jobs.

**Right now:** `cursor-oct16b` is mid-round. Fix 1 below won't land in time. Before you approve, read its Out-of-ICP section: flagged people will send unless they're held.

## 1. Scorecard

| Area | Cursor (Grok 4.7) | Claude Code (v5) | Verdict |
|---|---|---|---|
| Reliability | 12/12 batches sent, 490 people (158/165/167). 0 re-issued jobs, 0 stage failures, 0 lost VMs. 2 of 3 rounds hands-off. Only time lost: 68 min on oct14a, from a code bug | 11/11 sent (451), but 4 needed a hands-on rescue (b22, b28, b29, b30). 1 of 4 rounds hands-off. Laptop sleep and contact-agent cut-offs are still open | **Cursor** (8.4 vs 6.5, my judgment score). Caveat: its recovery paths (re-issue, lost-VM takeover) have never run live |
| AI work quality | Judge results match Claude: 64% pass, 29% rewrite, 7% hold. Finds listing day counts 2–3x as often (24% vs 11.5% recently). But hooks overstated facts 11/151 (7.3%) vs 1/84 (1.2%). Re-checked the listing on writing day 5% vs 28%. Sent 2 senior-housing openers vs 0 | — | **Claude more careful; Cursor finds more day counts.** Fact-check: 6/7 confirmed on each side, 0 invented |
| Speed | 4 batches, launch → all in review: 2h18 (oct16a). Each AI job is 1.5–4x slower (first listings median 16.7 vs 6.1 min). It wins because the steps run in code and the batches run in parallel | 1 batch, pick → review: 66.5 min (b32). No 4-batch round to compare since the speed-up | **Cursor faster per round, despite the slower model** |
| Tokens | ~110–225k per person (ESTIMATE). Running the round: ~11k per person | ~150–210k per person. Running the round: ~65k per person | **About even.** Cursor wastes tokens on oversized listings jobs; Claude on Sonnet agents doing shell steps |
| Early outcomes | 522 contacted: 0 positive, 0.8% human replies, 0.77% opt-outs | 445 contacted: 3 positive, 1.6% human replies, 0.67% opt-outs | **No real signal yet.** 3 vs 0 could easily be chance. Comparing the same windows, human replies are 1.4% vs 1.3%. First fair read around 10-27 |
| Cost to run | Vendors: $12.75 for 167 sent, ~$0.08 per person. Grok tokens are metered: ESTIMATE $15–150 per round (cache hits and the Fast tier swing it 10x) | Vendors: ~$0.08 per person (b32: $2.16 for 26). Model: $0 extra (your rule) | **Equal on vendors.** Cursor's model bill is unknown. Read it off Cursor's usage page |

## 2. Where Cursor does well and falls short

**Does well**
- **Follows the rules exactly.**
  - 315 commits, none outside run files.
  - Approves only on the exact approval line.
  - On oct14a it stopped at the failed gate and never forced a send.
- **Never stalls.** 161 prompts, none sent twice, none left without an answer. It always picked the next step back up straight away.
- **Flags problems well.** Its report caught CLASS, TNWLC, Zeller and the Greentree senior listing.
- **No laptop to fall asleep.** It runs on a cloud VM.

**Falls short**
- **A flag doesn't stop a send.**
  - oct16a sent 7 people its own report had flagged: 3 at Zeller, 2 at CLASS, Chad Traugott (TNWLC) and Mick Hintz.
  - Hintz's opener was about Greentree Glen Senior, which is for "residents 62 and older".
  - Only the 2 people the judge held were stopped. I checked this one myself.
- **Hooks stretch the facts.**
  - Example: the hook said "extra rent" where the source said "extra revenue".
  - Grok's judge is checking Grok's own writing, so whatever it misses goes out.
- **Openers trust old research.** The writer rarely re-checks the listing on the day it writes. That is how the senior lines got through.
- **Slow worker.**
  - Each job takes at least ~7 min, vs ~2 on Claude.
  - One listings job can carry 22 firms; Claude's split keeps each job to about 10.
- **The Grok layer can't be audited.**
  - Grok Bot's messages to you are not in the repo.
  - oct15a was sent on "assume all is approved", which arrived 2.4 min after the report was written.

## 3. Changes, ranked

**Do now (instructions or code; output same or better)**
1. **Code:** the senior/nonprofit check reads the listing named in the opener, not only the account. This would have stopped Hintz. ~1h.
2. **Instruction:** the opener writer re-checks the listing on the day it writes. When a firm also has a normal community, it uses that one instead. This is what Claude already does.
3. **Instruction:** the hook writer may only state what the source says, in the source's own words.
4. **Code:** the first listings round covers all 25 accounts, so the slow one-firm second wave disappears.
   - −10 to −17 min per round (ESTIMATE).
   - About +$0.18 Exa per round.
5. **Code:** split listings work evenly across the 6 subagent slots, so the biggest job drops from 22 firms to 15.
   - −2 to −4 min per round (ESTIMATE).
   - −10% listings tokens (ESTIMATE).
6. **Code + instruction:** put each person's channel and campaign into the write and judge prompts, so they stop reading the 3,000-line plan. This is the already-approved fix #5. −1.3M tokens per round.
7. **Code:** commit the Exa call log and the agent's final message to the repo, so job times and what Grok relays can be checked.

**Needs your call**
1. **Early approvals:** should the round code refuse an approval sent before the report was read? You said auto-approval is "not yet"; today only the prompt enforces that.
2. **Out-flagged accounts:** hold the colleagues until you confirm them. Today, "Luka decides" in practice means they get sent.
3. **Subagent cap:** allow more than 6 subagents, one prompt each.
   - Listings tokens −57–65% (ESTIMATE).
   - Cursor's real limit is untested.
4. **Exa budget per firm** (the prompt allows ~25, the agent file says 6). Cutting it saves tokens but loses the day counts, which are Cursor's one quality edge.
5. **A different model for the judge only**, so Grok isn't checking Grok. Test it on one batch first.
6. **A faster way to compare quality:** for each draft, note whether you held it, edited it or passed it, by system. Comparing on replies would need ~6,700 contacts per system.

## 4. How to split the work (both stay)

- **Cursor owns the daily production round** (4 batches, 100 accounts).
  - It's the steadier hands-off runner.
  - It frees your laptop.
- **Claude Code owns building and fixing the shared tools.**
  - Every fix Cursor needed was made in a Claude Code session: `ca7f4d02` (the oct14a gate) and `a985907e` (parity).
  - The tools stay shared, so both paths keep working.
- **Claude Code owns the odd jobs.**
  - Single or experimental batches, new lanes and copy tests.
  - The LinkedIn dryRun check, because the Cursor VM can't read it.
  - Audits like this one.

I re-checked these numbers myself:
- 490 sent across 12 batches.
- The 7 flagged people who were sent.
- 11/151 vs 1/84 overstated hooks, and the judge results.
- 2h18 (oct16a, 4 batches) vs 66.5 min (b32, 1 batch).
- 3 vs 0 positives, recomputed from the outcome lens's 10-16 Attio pull rather than a fresh pull.

Key files:
- /Users/lukaeric/.superset/projects/gtm-hub/tools/planner/runs/2026-10-06-cursor-oct16a-round-report.md
- /Users/lukaeric/.superset/projects/gtm-hub/tools/planner/runs/2026-10-06-cursor-oct16a-b4-final-plan.json
- /Users/lukaeric/.superset/projects/gtm-hub/tools/research/runs/2026-10-16-cursor-oct16a-b4-listings/responses/listings-02.json
- /Users/lukaeric/.superset/projects/gtm-hub/context/process/18-batch-speedup.md
- /Users/lukaeric/.superset/projects/gtm-hub/context/research/round2-optimization-2026-10-16.md
- /private/tmp/claude-501/-Users-lukaeric--superset-projects-gtm-hub/83df51df-a750-4a64-80c1-9b6275797037/scratchpad/rows.json

Source: workflow cursor-agent-performance-eval (run wf_7c43d5d1-216), lenses reliability / quality (incl. a 12-fact Exa fact-check) / efficiency / early outcomes; the synthesizer re-checked the key numbers.

---

## Addendum: cursor-oct16b (2026-10-17)

**Answer:** No, the 10-16 evaluation did not include oct16b. It was committed at 19:53Z, 15 min after oct16b launched. Adding oct16b doesn't change the verdict. Cursor is still the steadier runner and still looser with facts. One thing is now clearer: every person the report left for you to decide was sent.

## What oct16b adds
- **It ran cleanly.** Both batches sent, 90 people in total (b1 46 of 46, b2 44 of 48). No failed stages and no re-sent prompts. One VM ran the whole round, including the 9h39 wait overnight.
- **Fewer hooks overstated the facts.** 1 of 22 did (Tammy Caudle), and the judge rewrote it.
- **The writer still doesn't re-check listings.** 0 of 56 openers looked at their listing again on the day they were written.
- **New miss: a nonprofit housing account got emails.** 2 people at Community Roots Housing were sent lines about an income-restricted (50% AMI) studio at Africatown Plaza.
  - The report never flagged it. Attio already had the account as "In ICP", so the pre-check skipped it.
  - "Out" is my reading of the run files. I did not check it on the web.
- **Small code bug.** The step that auto-rejects rule-breakers ran but caught 0 people.
  - It only reads hold reasons that start with a label and a colon. The judge wrote "Deceased." and "Gone from the company." instead.
  - No harm this time: both people had no hook, so the send step held them anyway.

## Scorecard: before and after oct16b

| Measure | Evaluation (to oct16a) | With oct16b | Claude Code |
|---|---|---|---|
| Batches sent | 12 of 12 | 14 of 14 | 11 of 11 |
| People sent | 490 | 580 | 451 |
| Re-sent prompts / failed stages / lost VMs | 0 / 0 / 0 (161 prompts) | 0 / 0 / 0 (189 prompts) | 4 batches needed a rescue |
| Rounds that ran hands-off | 2 of 3 | 3 of 4 | 1 of 4 |
| Reliability score (my judgment) | 8.4 | 8.8 | 6.5 |
| Hooks that overstate the source | 11/151 (7.3%) | 12/173 (6.9%) | 1/84 (1.2%) |
| Listing re-checked on writing day | 13/268 (5%) | 13/324 (4.0%) | 50/181 (28%) |
| Report said Out, still sent | 7 | 7 (0 new) | n/a |
| Judge pass / rewrite / hold | 64.2 / 28.5 / 7.3% | 63.6 / 28.9 / 7.5% | 64.3 / 28.6 / 7.1% |
| Launch to all in review | 2h18 (4 batches) | 1h36 (2 batches) | 66.5 min (1 batch) |
| First listings job, median | 16.7 min | 16.5 min | 6.1 min |
| Tokens per person (ESTIMATE) | 110–225k | 100–195k (oct16b alone 75–127k) | 150–210k |
| Vendor cost per person | ~$0.08 | $0.078 (oct16b $6.91 / 90 = $0.077) | ~$0.08 |

- Running half as many batches cut round time by only 31%.
- Each AI wave seems to have a minimum: about 15 min for the first wave, and 5–7 min for a wave with only one job.

## Were flagged people held or sent?
**They were sent.** The hard stops were held. Everyone marked "Luka decides" went out on your "All approved".

| Group | People | Result |
|---|---|---|
| Borderline or unclear accounts (Argo, Partnership, Sherman, unitedpropertymgt, Terrus, Pivotal) | 12 | all sent |
| Email domain differs from the account (Aleman, Rosenthal) | 2 | both sent |
| Judge holds: Mark Moody (deceased), Joel Altman (sold the firm) | 2 | held |
| No email (Justin Wilson) or no opener (Nathan Martinez) | 2 | held |
| Out by the ICP rule but never flagged (Community Roots) | 2 | sent |

- You approved at 06:57Z, 9h39 after the report was written. So this was not an early approval.
- You approved all 75 drafts and rejected none.

## Do any recommendations change?
- **Overall verdict: no change.** Cursor runs the daily round. Claude Code builds and fixes the tools.
- **Call #2 (hold "Luka decides" people until you confirm them): stronger case.** All 14 went out on "All approved".
- **Fix 1 (the senior/nonprofit check): widen it.**
  - Also scan the listing text for "income-restricted" or "AMI".
  - Run it even when Attio already says In ICP.
  - That would have stopped the 2 Community Roots emails.
- **Fix 2 (writer re-checks the listing on writing day): more important now.** 0 of 56 openers were re-checked.
- **Fix 5 (split listings jobs evenly): keep it for tokens, drop the time saving.**
  - Smaller jobs roughly halved tokens per firm.
  - They did not save time: jobs of 10 firms or fewer took 15.4 min, against 14.4 min with 22.
- **New fix 8:** the auto-reject should read the whole judge reason, not just a leading label. About 30 min (ESTIMATE).
- **Everything else stands:** fixes 3, 4, 6 and 7, and calls 1 and 3–6.

**Watch today:** InboxKit's 143 mailboxes were prepaid only until 10-17 17:28Z, and auto top-up is off. I did not check whether they were renewed.

**Too early to judge:** replies, since these emails went out this morning.

**I re-checked these myself:**
- 90 sent (46 + 44), from the two dispatch files.
- The 14 flagged people who were sent and the 4 who were held, by matching the final plans against the send step's holds.
- The judge mix of 13 pass / 7 rewrite / 2 hold, and the 1 overstated hook, from the judge files.
- The approval and report times, and the auto-reject code.

Files:
- /Users/lukaeric/.superset/projects/gtm-hub/tools/planner/runs/2026-10-06-cursor-oct16b-round-report.md
- /Users/lukaeric/.superset/projects/gtm-hub/tools/planner/runs/2026-10-06-cursor-oct16b-round-state.json
- /Users/lukaeric/.superset/projects/gtm-hub/tools/ingest/runs/2026-10-17-cursor-oct16b-b2-dispatch.json
- /Users/lukaeric/.superset/projects/gtm-hub/tools/research/runs/2026-10-16-cursor-oct16b-b1-hooks/responses/judge-01.json
- /Users/lukaeric/.superset/projects/gtm-hub/context/process/workflows/batch-cursor/round_report.py (`hold_rules`, line 505)

Source: workflow cursor-eval-addendum-oct16b (run wf_6152a50c-c37).
