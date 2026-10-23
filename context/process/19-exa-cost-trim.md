# 19 · Exa cost trim (2026-10-23)

**Approved by Luka, 2026-10-23:** "Okay, go ahead. Implement all of these. Write up a proper implementation plan. And then go ahead."

**Why.** GTM batches spend ~$15.7/week on Exa (dashboard, 10-17→10-23), about $0.043 per personalised email. The log audit found **$4–6/week** to cut without lowering results. That's small money: the point is to stop paying for searches that don't change anything, and to make every Exa dollar traceable. Evidence: `context/history/vendor-utilization-2026-10-22.md` §5 and the audit summarised below.

**Rule for every change (from `18-batch-speedup.md`):** each change has an off switch, and the next batch report says if one was used.

## Where the money went (rounds oct19a–oct22b, 364 emails to review)

| Bucket | $ / week |
|---|---|
| Subagent Exa via `exa_cli.py` (listings, identify, openers, judge) | $9.04 (1,707 calls) |
| Code-side hook research (`tools/research/discover.py`) | $2.52 |
| Finder LinkedIn repair (`identity.repair_linkedin`) | $2.75 (393 calls, 79% found nothing new) |
| Finder team-page fallback (`teampage.py`) | $0.76 |

What the audit ruled out: a cache across runs (~$0, repeats are rare), moving listing research after the lookups (~$0.60, and listings drive routing), and trimming `maxCharacters` ($0: Exa bills per page, not per character).

## Work packages

| WP | Change | Where | Off switch | $ / week | Outcome risk |
|---|---|---|---|---|---|
| 1 | **Agent searches return 3 results, not 5.** Code-side hook research has run on 3 since 2026-09-15 | `exa_cli.py` default `--n 3`; `AGENT.md`, `AGENT-round.md` | `--n 5` on the command | up to $1.8 | low |
| 2 | **Log every agent call, failures included, with its job, and commit the log with the round.** Today a failed call exits before logging, and the per-day log stays on the VM | `exa_cli.py` (`--job`, failure rows, per-round file `tools/research/runs/<D>-<L>-exa-calls.jsonl` picked up by `round.py`'s file list); `round_report.py` reads both file names | none needed (logging only) | $0; it's how we measure 1, 3, 4 | none |
| 3 | **Within-round repeat cache.** The same search or fetch inside 24 h is answered from a local cache, not paid twice | `exa_cli.py`, cache in `.cursor-round/exa-cache/` (machine-local, never committed) | `EXA_CACHE=0` or `--no-cache` | ≤ $0.5 | none |
| 4 | **Agents get caps and see what the code already searched.** Identify: at most 4 calls per person, never re-run a query listed under "Already searched", at most 2 wordings of one question, and the "still at the firm?" check stays. Judge: at most 1 fetch of the cited URL, no searches. Listings: the prompt's budget goes from "about 25" to 6, matching the agent file | `discover.build_pack` (`searched`), `identify.py` prompt, `listings.py` prompt, `.cursor/agents/batch-identify.md`, `batch-hook-judge.md` | revert the prompt lines (one commit) | $1.5–2.5 | **tested on the next round** (see readout) |
| 5 | **Finder repair searches only the firm's own site, 1 result.** The code already ignores every result that isn't on the account's domain | `identity.repair_linkedin`, `finder` config `exa_repair.own_domain_only` | `exa_repair.own_domain_only: false` | ~$0.8 | low; one live hand check before it's on (Exa was out of credits on 10-23) |
| 6 | **Finder repair skips Exa when it can't help.** (a) The homepage was read and carries no LinkedIn company link. (b) The firm's own website already gave people for the account. Team pages now run before the repair so (b) is known | `identity.repair_linkedin`, `find.py` order, config `exa_repair.skip_without_homepage_link`, `exa_repair.skip_when_site_found_people` | either flag `false` | $1–1.6 | **tested on the next round** |

**Two batch systems ([[two-batch-systems]]).** WP4–6 live in shared code and prompt files, so both the Cursor path and the Claude Code box path get them. WP1–3 are Cursor-only: the box path calls Exa through MCP, not `exa_cli.py`.

## Readout (the test for WP4 and WP6)

Compare the first two rounds after the change with the week before (rounds oct19a–oct22b):

| Metric | Week before | Bar |
|---|---|---|
| Exa $ per personalised email | $0.043 | lower |
| Personalised emails per batch | from round reports | no drop beyond normal variance |
| identify `artifact.kind = none` share | from hooks state | no rise of more than 5 points |
| Judge holds for "left the firm" | from judge responses | still caught (spot-check 5) |
| Finder people banked per good account | `daily_review` cumulative | no drop beyond normal variance |
| Finder `linkedin:repaired` count | ~82 / week | may fall; target-role people banked must not |

If a bar fails, flip that WP's switch and record it here.

## Order of work

1. WP2 and WP3 (logging and cache): no behaviour change.
2. WP1 (results 5 → 3).
3. WP4 (prompts and caps).
4. WP5 and WP6 (finder), with config switches.
5. Tests: `tools.finder.test_find`, `test_identity`, `test_config`, `tools.research.test_research`, `test_spine`, `test_listings`, `test_discover_threads`, `batch-cursor/test_exa_cli.py`, `test_round_report.py`.
6. Commit per WP, push to `main`, and record the result below.

## Result (2026-10-23)

| WP | Status | Switch state shipped |
|---|---|---|
| 1 Results 5 → 3 | **reverted by a live check** | off (back to 5) |
| 2 Logging (job, failures, per-round file committed) | done | on |
| 3 Within-round cache | done | on (`EXA_CACHE=0` / `--no-cache` off) |
| 4 Caps + "Already searched" | done, both batch paths (Cursor agent files; Claude Code v5 judge line; shared identify/listings prompts) | on |
| 5 Repair: own site, 1 result | built, **rejected by the live check** | **off, stays off** |
| 6a Skip when the homepage has no company link | built, **rejected by the live check** | **off, stays off** (was on in `603048f8` for ~1 h; no round ran in between) |
| 6b Skip when the website gave people | done | on, tested by the next round |

**Live check (2026-10-23, after Luka's top-up).** Eight accounts the repair had fixed in rounds since 10-21 (hnnatlanta, mpmsd, repassproperties, primeramanagement, westpointproperty, torreypinespm, fresnomanagementcompany, gpkassociates), plus 4 where it had found nothing:
- Old search (`category: company`, 3 results): **8 of 8** right LinkedIn pages, $0.007 each.
- `includeDomains` + 1 result: **0 of 8**, also $0.007 each. One result costs the same as three, so there was no saving either.
- All 8 homepages were readable and carried **no** LinkedIn company link, so WP6a would have killed every successful repair. Exa's company entries carry the link; the firm's own pages don't.
- The 4 "found nothing" accounts found nothing either way.
- Lesson: the audit inferred both from logs. One live call disproved them ([[falsify-contract-by-hand-first]]).
- **WP1 too:** the same day, `numResults` 3, 5 and 10 (and no text) each billed exactly **$0.007**. Exa's pricing is now flat per search with text included, so WP1 saved nothing and only cut evidence. `--n` is back to 5. **Exa cost is the number of calls, nothing else.** That leaves WP3 (no repeat calls), WP4 (call caps) and 6b (no repair call when the website covered the account).
- Expected saving drops to about **$2–3.5 a week**.

- Tests: every finder, research and batch-cursor suite passes. One planner test (`test_channels`, LinkedIn copy sections) fails on `origin/main` too, so it's unrelated.
- The first round after this push is the readout above. Its report shows subagent Exa split by job (`listings $x / n; identify …`).
