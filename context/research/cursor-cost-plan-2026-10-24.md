# Cursor round cost: implementation plan, 2026-10-24

Luka, 2026-10-24: "we already hit cursor limits this week. it doesnt make sense
considering the volume of work done" → "deep research this, write up a very careful
implementation plan. then build on a separate worktree and commit your work as you go.
then tell me to test with grokbot ... run 1-2 batches to test your thesis."

Evidence: `cursor-cost-research-2026-10-24.md`, built from every Cursor usage event of the
cycle (10-13 → 10-24, 7,795 events, $1,595 API value, all inside Pro+). Each event was mapped
to its round through Grok Bot's agent list and the round-state `waves[]`. A main-session check
refitted the per-model prices from the raw events:

| Model as billed | $/1M cache read | $/1M input | $/1M output |
|---|---|---|---|
| `grok-4.7` (every batch subagent, `model: inherit`) | 1.00 | 4.00 | 12.00 |
| `grok-4.7-high-fast` (the round agent) | 0.52 | 2.40 | ~3-6 |

## Thesis

A full round costs about $80 of Cursor usage, which is $0.81 per person sent and about 10x our
vendor cost.
- **52% of the cycle's money goes to batch subagents**, and they bill at roughly 2x the round
  agent's rate.
- **Listings research is 55% of subagent spend.** Its prompt allows "about 25 Exa calls per firm",
  while the agent file says 6.
- **The round agent's own context is small:** 3.5% of the cycle.
- **Hypothesis:** pin the subagents to the standard tier, cap listings research to the agent
  file's own budget, and drop the straggler listings wave. That takes a full round to about
  $30-40 (about $0.35 per person sent), with the same steps, the same people and comparable
  output.

## Changes (each its own commit, each with an off switch or a one-line revert)

| # | Change | Where | Expected saving per full round |
|---|---|---|---|
| F1 | Pin the 5 batch subagents to standard-tier Grok (`model: grok-4.7[fast=false]`, exact id per Cursor docs `docs/subagents`) instead of `inherit` | `.cursor/agents/batch-*.md`, AGENT-round.md rule 6, DESIGN-v3 | ~$32 (40%) |
| F2 | Listings research cuts tokens, not calls (revised per the bar below): search highlights first, ≤6,000 characters per fetched page, no repeat fetches, ≤5 firms per subagent with a listings wave of up to 12; call allowance 12 per firm (above today's use) | `tools/research/listings.py` prompt text, `.cursor/agents/batch-listings.md` | ~$10-20 (estimate) |
| F3 | One listings wave covers every account, so no second single-prompt wave | round.py / batch.py wave planning | ~$3 and 7-11 min |
| F4 | Grok's status routine stops at `WAITING FOR APPROVAL` and on `DISPATCHED`/`STOPPED`; no 15-min "nothing changed" pings | `prompt-for-grok-round.md` | ~$5 |
| F5 | Measurement: `cursor_cost.py` turns an exported usage-events JSON plus a round label into $ per phase and per person sent | `context/process/workflows/batch-cursor/` | lets us test the thesis |

## Not in this build

- **Fresh agent for dispatch:** about $1-2 per round, and it changes Grok's relay.
- **Listings only after an email is found:** reorders steps, so Luka's call.
- **The daily scheduled cloud agents** ($229 this cycle, 03:00-06:00 and 15:00 UTC, on grok-4.6
  fast): not from gtm-hub. Luka checks cursor.com/agents → Automations for the owner.

## Risks and how the test catches them

- **F1 syntax wrong, or Cursor still bills Fast.** The forum reports pinned subagents billed as
  Fast in some versions. The test round's Spending events show the model and price per event.
- **F1 quality.** Same model, standard tier: quality should be unchanged. The judge hold rate
  and hook rewrites are compared with oct19a-oct22b.
- **F2 output.** Fewer day counts found. The test compares listings with a day count per account
  against recent rounds. If it drops by more than about 10 points, revert F2 alone.
- **Both systems.** The Claude Code side doesn't use `.cursor/agents`. `listings.py` is shared: F2
  changes Claude Code listings too, and it is measured the same way.

## The bar (Luka, 2026-10-24)

"output/quality, speed and token cost must all hold or improve" → hard bar:
- **Pass** = Cursor $ per person sent goes down, **and** wall time (launch to `WAITING FOR
  APPROVAL`) is at most +15% over the baseline median, **and** every quality metric is at
  least the baseline's (people sent per batch, listings with a day count per planned
  account, hooks judged pass, emails found per account; holds before approval and judge
  holds reported next to them).
- Baseline: oct19a, oct21c, oct22a, oct22b. `cursor_cost.py --events EVENTS.json --baseline
  --label <round>` prints the scorecard side by side with PASS/FAIL per line.
- Exa searches are not cut below what listings jobs use today (measured 1.8-8.7 calls per
  listings firm, all subagents included); F2 cuts page text, not calls.
- Each F-item is its own commit with an off switch and a one-line revert (`git revert
  <commit>`; switches in `context/process/workflows/batch-cursor/DESIGN-v3.md`, "v3.2 cost
  cut"). F1 carries the speed risk (standard tier is slower than Fast).

## Test (Luka runs it through Grok)

- **Run:** 1 round of 2 batches (b1,b2) on the new main.
- **Pass:**
  - Cursor $ per person sent at most half of the recent median ($0.70 → ≤ $0.35).
  - Listings day-count coverage within 10 points of oct19a-oct22b.
  - Judge holds within normal range.
  - Sends as usual.
- **Measure:**
  - Export the usage events: the main session reads them through the dashboard API.
  - Run `cursor_cost.py --label <round>`.
