# Cursor batch-round cost research (cycle 10-13 → 10-24 UTC)

Read-only study. Sources: `/tmp/cursor-events.json` (7,795 usage events, $1,594.75), round state/log/report
files on `origin/main` (`tools/planner/runs/2026-10-06-cursor-*-round-state.json`, `waves[]`, `dispatch[]`),
git log, `context/process/workflows/batch-cursor/*`, `.cursor/agents/*.md`, Grok Bot's local cloud-agent list
(`~/Library/Application Support/Grok Bot/sand-client-persistence/…cloud-agents.infos`, which names every bc- agent),
Cursor docs (URLs at the end).

## 0. Headline correction

The brief's premise was "the round agent's context grows and that's where the money goes". **The data says
otherwise.** Each `batch-*` subagent is billed as **one event inside the parent bc- conversation**, and the
subagent count matches exactly: in all 13 rounds, the number of `grok-4.7` events within 15 min of each
`waves[].at` equals that wave's JOB count (284 of 284). The other events (labelled `grok-4.7-high-fast`)
are the orchestrator: **one event per agent turn**, timestamped at the turn's start and covering
the whole turn's tool loop (launch → `WAITING FOR APPROVAL` is a single event of 3–5M tokens).

| Bucket | $ | % of $1,595 |
|---|---|---|
| Round subagents (284 jobs, 13 rounds) | 836.7 | 52.5% |
| Round orchestrators (42 turns) | 56.0 | 3.5% |
| Takeover / failed-launch agents (oct16a takeover, oct22c) | 1.7 | 0.1% |
| Daily scheduled cloud agents, **not rounds** (91 one-event bc- agents at 03:00–06:00 and 15:00 UTC, `cursor-grok-4.6-high-fast` + 3 `composer-2.5-fast`) | 229.4 | 14.4% |
| Grok Bot automations (`grok-bot-automation`, 1,058 runs) | 222.2 | 13.9% |
| Grok Bot chats / other | 121.1 | 7.6% |
| 10-13 one-batch experiments (18 bc- agents, 6 labels, most failed/retried) | 113.7 | 7.1% |
| SEO cloud agent (website, not GTM) | 14.0 | 0.9% |

So "round agents $1,251 / 78%" mixes three things: real rounds ($894), the daily scheduled agents
($229, not in Grok Bot's round list, not committing to gtm-hub) and the 10-13 experiments ($114).

## 1. Price per token, fitted from the data (exact fits)

| Model label in events | cache read $/1M | input $/1M | output $/1M | fit error |
|---|---|---|---|---|
| `grok-4.7` (all subagents) | **1.00** | **4.00** | **12.00** | 0.0% |
| `grok-4.7-high-fast` (orchestrator) | ~0.50 | ~2.00 | ~6.00 | 8% (a few mixed events) |
| `cursor-grok-4.6-high-fast` (daily agents) | 1.00 | 4.00 | 12.00 | 0.1% |
| `grok-bot-automation` / `grok-bot-default` | 0.50 | 2.00 | 6.00 | 0.0% |

Cursor's published rates (models-and-pricing): Grok 4.7 standard $2 in / $0.5 cache / $6 out;
**Grok 4.7 Fast and Grok 4.7 500k (long-context) both $4 / $1 / $12.** So:

- **The subagents bill at the Fast / 500k rate, 2x standard.** The orchestrator, labelled "high-fast",
  bills at the standard rate. The labels look swapped; Cursor's forum confirms a known issue where custom
  subagents run and bill as Fast even with Fast off, and the "High Fast" label not matching what ran
  (forum.cursor.com/t/…/173996). Cloud agents also let you pick a context window ("a larger context
  window can increase … costs", docs/cloud-agent); the 500k tier is the same $4/$1/$12.
  Either way, `model: inherit` (`.cursor/agents/*.md:4`) is putting every subagent on the 2x tier.
- Split of subagent $: cache reads 67%, uncached input 21%, output 13%. 92% of tokens are cache reads:
  the cost is the subagent's growing context being re-sent on every tool call.

## 2. Q1 — Phases per round (bc- agent ↔ label confirmed by Grok Bot's agent names)

| Round | bc- agent | $ total | subagent $ (jobs) | first listings wave $ | orchestrator $ (turns) | pushed | model $/person |
|---|---|---|---|---|---|---|---|
| oct14a | bc-75a7eb1f | 109.2 | 102.7 (29) | 38.0 | 6.5 (3) | 158 | 0.69 |
| oct15a | bc-754d9778 | 87.5 | 81.6 (29) | 29.5 | 5.9 (3) | 165 | 0.53 |
| oct16a | bc-27cf13f5 (+takeover bc-28654a10 $1.4) | 88.7 | 84.1 (28) | 28.7 | 3.2 (2) | 167 | 0.53 |
| oct16b | bc-851a2bca | 70.6 | 67.6 (19) | 36.7 | 3.0 (2) | 90 | 0.78 |
| oct19a | bc-e3ab64fb | 100.0 | 91.4 (28) | 36.9 | 8.6 (7) | 142 | 0.70 |
| oct19b | bc-3ad1facb | 60.8 | 55.4 (20) | 24.1 | 5.4 (5) | 49 | 1.24 |
| oct20a | bc-533948b7 | 31.8 | 28.9 (9) | 15.3 | 2.9 (2) | 27 | 1.18 |
| oct21a | bc-2d48bc20 | 34.6 | 32.1 (12) | 19.7 | 2.5 (3) | 22 | 1.57 |
| oct21b | bc-763ef546 | 76.8 | 73.4 (27) | 28.1 | 3.4 (5) | 39 | 1.97 |
| oct21c | bc-828c868f | 73.7 | 69.8 (26) | 29.3 | 3.9 (4) | 56 | 1.32 |
| oct22a | bc-e1bfd94a | 66.2 | 62.0 (26) | 23.5 | 4.3 (3) | 51 | 1.30 |
| oct22b | bc-e1ba0f71 | 84.7 | 79.6 (25) | 31.9 | 5.1 (2) | 134 | 0.63 |
| oct22c | bc-15885a41 | 0.3 | – | – | 0.3 | 0 | – |
| oct23a | bc-2ae92175 (errored mid-wave) | 9.5 | 8.2 (6) | 8.2 | 1.3 (1) | 0 | – |
| **Total** | | **894** | **837 (284)** | **350** | **56 (42)** | **1,100** | **0.81** |

Model cost is **$0.81 per person pushed**, about 10x the vendor cost ($0.076/person, round2-optimization doc).

### Per job kind (all rounds)

| Kind | jobs | prompts | ~$ per job | ~$ total | % of subagent $ |
|---|---|---|---|---|---|
| listings, first wave | 77 | ~170 | 4.5 | 350 | 42% |
| listings, later waves | 36 | ~22 | 3.1 | 111 | 13% |
| identify | 58 | 81 | 2.5 | 143 | 17% |
| judge | 37 | 48 | 2.5 | 91 | 11% |
| write | 37 | 48 | 2.1 | 78 | 9% |
| openers | 41 | 73 | 1.5 | 63 | 7% |

(Later-wave figures from a least-squares fit over 78 waves; pure single-kind waves agree:
listings 3.25, judge 2.86, write 1.68, openers 1.75 per job.)

**Listings research = ~$461, 55% of subagent spend.** Every round also has a wave-2 single listings job
(1 prompt, $1–5, total ~$36), the "second listings round for one firm" already flagged in
`round2-optimization-2026-10-16.md` fix #2 and still present in all 12 rounds.

### Example: oct19a (bc-e3ab64fb, 13:37–21:32 UTC)

| Phase | When (UTC) | Events | Tokens | $ |
|---|---|---|---|---|
| Orchestrator turn 1: init, prepare/pick/find/bank polling, 7 waves launched, report written | 13:37 (one event) | 1 | 4.08M (out 43K) | 2.59 |
| Wave 1: 6 listings (16 prompts) | 14:36 | 6 | 29.4M | 36.92 |
| Wave 2: 1 listings (1 prompt) | 15:03 | 1 | 0.8M | 1.07 |
| Wave 3: 4 jobs | 15:07 | 4 | 5.9M | 8.60 |
| Wave 4: 6 jobs | 15:16 | 6 | 13.3M | 18.07 |
| Wave 5: 6 jobs | 15:30 | 6 | 9.3M | 13.67 |
| Wave 6: 3 jobs | 15:37 | 3 | 5.0M | 7.25 |
| Wave 7: 2 judges | 15:45 | 2 | 4.3M | 5.89 |
| Waiting for approval (15:57 → 17:17) | | 0 | 0 | 0 |
| Dispatch turn (approval) | 17:16 | 1 | 1.89M | 1.51 |
| 3 re-approval turns for b4 (5 "approval for b4" commits, 15 dispatch dry runs) | 19:19–21:19 | 3 | 1.45M | 0.93 |
| b4 dispatch + writeback | 21:21–21:32 | 2 | 6.71M | 3.60 |
| **Total** | | 35 | 82M | 100.0 |

### Context growth in the orchestrator

- The orchestrator's whole first turn (prepare → report) is 2.6–5.2M tokens, $1.7–3.3, over ~15–20
  `next` calls, 6–8 waves and the report. Its context is only ~100–200K at the end (a follow-up turn with
  ~1K output costs 0.15–0.40M tokens = 1–3 model calls on that context).
- Dispatch follow-ups re-read that context on every tool call: 1.9–4.2M tokens per dispatch turn ($1.3–2.6).
- The orchestrator is 6% of round cost. Its context growth is real but small money.

## 3. Q2 — The `round.py next` loop

- `next` blocks up to `--max-seconds 540` (round.py:1440), polling every 10 s (POLL, :93), and holds a
  wave up to `SETTLE_S = 180` s for prepare/contact2/hooks-write/hooks-judge (:100–101, :1027–1037).
  AGENT-round.md:50 sets the terminal wait to 600,000 ms for that reason.
- Output per call (round.py `show`/`print_jobs`, :767–789, :1038–1050): one `ROUND …` line, 4 batch lines,
  0–6 `JOB` lines each followed by 1–4 prompt paths, a `commit:` line, one instruction line, the `NEXT:`
  line. About 150–250 tokens for a "call next again", 400–900 for a 6-JOB wave. `finish_round`
  (:923–963) adds the report path and rule-breaker line.
- Calls per round: commits show 2–8 "call next again" timeouts plus 4–8 wave calls per round
  (e.g. oct19a 7+7, oct15a 8+8). ~15–20 `next` outputs ≈ 10K tokens added in total. Negligible.
- What piles into the orchestrator context: AGENT-round.md (13 KB ≈ 3.5K tok), every `next` output,
  the subagents' final messages, the report draft (25–53 KB ≈ 7–15K tok; report files in `rs/`),
  and dispatch output (gate checks + `[agent]` lines). Total stays ~100–200K.

## 4. Q3 — Subagent returns

- The `.cursor/agents/*.md` prompts already ask for short returns: listings "a one-line summary"
  (batch-listings.md:43–44); others "files written, and every flag/hold with the person and reason".
  Cursor docs: "Intermediate output stays in the subagent. The parent only sees the final summary."
- So returns are maybe 100–1,000 tokens each, ~5–20K per round into the orchestrator. Making them
  one line saves well under $1 per round. **Not a lever.**
- The lever is inside the subagent: a listings job is 3–7M tokens because it runs a long tool loop on a
  growing context. The listings prompt (`tools/research/listings.py:131`) still says "about 25 Exa calls
  per firm", 5 firms per prompt, Zillow fetches "in batches of 6-8 URLs, maxCharacters ~6000", up to
  12 listings per firm; the agent file says "At most 6 Exa calls per account" (batch-listings.md:36).
  A first-wave job carries 1–4 prompts (5–20 firms) in one context. Inputs are small (prompt 6.8 KB,
  plan 57 KB, both skills 31.9 KB); the fetched pages are what fill the context.

## 5. Q4 — Restart per phase

- Already supported: re-running the same `round.py init` "adopts the round from main and rebuilds this
  VM's pointers" (AGENT-round.md:130–133; round.py:860–885); `--takeover` only if another host was active
  within 30 min (`TAKEOVER_QUIET_MIN`, :88; :866–871). `after_report` (:976–995) tells a new agent
  "run the dispatch section again". oct16a's takeover agent (bc-28654a10) did exactly this for $1.42.
- Split = agent A (launch → `WAITING FOR APPROVAL`), then a **fresh** agent B launched with the same launch
  text + the approval line + "run the dispatch section". B starts at ~20K context instead of 100–200K.
- What breaks: (1) AGENT-round.md:121–126 tells a new agent to ignore the approval printed by `next` and ask
  for it to be relayed again — fine, B gets it in its launch message, but the text should say the launch
  message counts. (2) The VM: everything `round.py` needs is committed to main by each step (state, plans,
  responses); B's `init` rebuilds pointers, which works. (3) Re-adoption within 30 min of A's last heartbeat
  needs `--takeover` or waiting. (4) Grok Bot's prompt (prompt-for-grok-round.md:98–116) relays to "the same
  agent"; it would need one line.
- **Saving: ~$1–2 per round** (dispatch turns cost $1.3–2.6 at ~150K context; a fresh agent ~$0.3–0.6).
  ~2% of round cost. Worth doing only if it is free to do.

## 6. Q5 — Model

- Orchestrator only follows `NEXT:` lines and fills one report section. It already bills at the standard
  rate; Composer 2.5 ($0.5 in / $0.2 cache / $2.5 out) would cut its $4/round to ~$1.5. Small.
- Subagents: `model: inherit` → billed at $4/$1/$12. Pinning a standard, 256k variant in the frontmatter,
  e.g. `model: grok-4.7[fast=false]` (docs/subagents "Model parameters"; context option e.g. `[context=…]`),
  halves subagent cost: **~$418 over these 13 rounds, ~$32 per full round.** Same model, no quality change
  expected. Test one round and read the Spending tab: the forum reports pinned subagents still billing as
  Fast in some versions (fix landed, "update Cursor").
- A cheaper model for listings/identify (Composer 2.5: cache $0.2 vs $1.0) would cut those jobs ~4–5x,
  but it changes the researcher. Earlier docs said "Grok and Composer bill the same pool, so a cheaper
  model saves nothing" (cursor-round-analysis §5): **that is wrong** — the pool is drawn at each model's
  rate (models-and-pricing: "Different models draw from the pool at different rates").

## 7. Q6 — Grok Bot

- Automation "gtm-hub rounds 15-min status" (id `cursor-oct13-b1-30-min-status`) is one of ~23 Grok Bot
  routines (pre-call reminders every 15 min, Keylead sweeps, reflections, scoreboards…). Grok Bot
  automations total $222 (1,058 runs, $0.21/run, ~$19/day).
- Inside round windows the automation spend runs at ~$1.35/h vs a $0.38/h baseline (10-18, no rounds):
  **~$1/h attributable to rounds, ~$60–70 for the cycle, ~$5 per round**, most of it during overnight
  approval waits (oct14a 10h, oct16b 11.5h, oct21c 12.3h; transcript shows "oct21c is still waiting for
  your approval. Nothing has changed." repeated every 15 min).
- What Grok needs: nothing on a timer. prompt-for-grok-round.md:65 already says "You are woken
  automatically when the agent's turn ends — you never poll it." Status on request is free from the
  Batches tab. Stop the routine at `WAITING FOR APPROVAL` (or drop it) → ~$5/round.

## 8. Q7 — Other waste

- **Daily scheduled cloud agents: $229 (14%)**, 7–9 per day at 03:00, 04:00 (×3, 3–6M tokens), 05:00 (×2),
  06:00, 15:00 UTC, every day incl. no-round days, all on `cursor-grok-4.6-high-fast` at the Fast rate.
  Not in Grok Bot's cloud-agent list, no gtm-hub commits. Most likely Cursor Automations (Automations run
  "at each model's maximum supported context window", docs/cloud-agent/automations). Owner unknown:
  check cursor.com/agents → Automations. Switching them to standard Grok 4.6 halves them (~$115/cycle);
  deleting unneeded ones saves all of it.
- **10-13 experiments: $114** for 18 agents across 6 labels (oct13-b1 "relaunch", "run 3"; r2–r5 each with
  "retry"/"retry 2"); 2 batches dispatched. One-off.
- **Re-approvals:** oct19a had 5 "approval for b4" commits, 15 dispatch dry runs, 7 orchestrator turns
  ($8.6 vs ~$4 typical) → ~$4 wasted.
- **Errored/failed rounds:** oct23a errored mid listings wave ($9.5, nothing sent); oct22c prepare failed
  ($0.3); oct21b prepare failed twice before running (small). oct16a needed a takeover ($1.4).
- **Low-yield rounds pay full research cost:** oct21b spent $77 to push 39 people ($1.97/person); listings
  are researched for every account before the email lookups decide who is reachable (cursor-round-analysis:
  22% of researched accounts never used).
- **Wave-2 single listings job** in every round (~$3 each, ~$36 total, +7–11 min).

## 9. Fix options, ranked by $ saved per full round (~$80 today)

| # | Fix | Est. saving / full round | Cycle saving (13 rounds) | Effort / risk |
|---|---|---|---|---|
| 1 | Pin subagents to the standard tier: `model: grok-4.7[fast=false]` in the 5 `.cursor/agents/*.md` | ~$32 (40%) | ~$418 | 5 files, 1 line each. Verify in Spending tab on one round |
| 2 | Listings budget: make the prompt's "about 25 Exa calls per firm" match the agent file's 6, fewer/shorter Zillow fetches, ≤5 firms per job | ~$10–20 (listings tokens several x smaller, ESTIMATE) | ~$130–260 | Small code change; may lose some day counts (Luka's call, flagged 10-16) |
| 3 | Listings only for accounts with a found email (lookups first) | ~$5–10 | ~$65–130 | Reorders steps: Luka's call (his 10-09 idea) |
| 4 | Stop the Grok 15-min status routine at `WAITING FOR APPROVAL` | ~$5 | ~$65 | One instruction to Grok |
| 5 | First listings round covers all 25 accounts (no wave-2 single job) | ~$3 + 7–11 min | ~$36 | 1 h, already ranked do-now on 10-16 |
| 6 | Fresh agent for dispatch | ~$1–2 | ~$20 | Doc lines in AGENT-round.md + Grok prompt |
| 7 | One-line subagent returns | <$1 | <$10 | Not worth it |
| — | Daily scheduled agents (not rounds) | — | $115–229/cycle | Find owner in Cursor Automations; standard tier or delete |

Fixes 1+2+4+5 together: a full round from ~$80 to roughly $30–40 (ESTIMATE), model cost per person from
$0.81 to ~$0.35.

## Sources

- https://cursor.com/docs/models-and-pricing — Grok 4.7 $2/$0.5/$6; Fast and 500k $4/$1/$12; pool drawn at each model's rate
- https://cursor.com/help/models-and-usage/available-models — Grok 4.7 standard vs Fast rates
- https://cursor.com/docs/cloud-agent — billed at the selected model's rate; selectable context window raises cost
- https://cursor.com/docs/cloud-agent/automations — automations use the max context window, billed as cloud agents
- https://cursor.com/docs/cloud-agent/api/endpoints — launch can set `model.id` + `params`; `customSubagents[].model`; `GET /v1/agents/{id}/usage` includes subagents
- https://cursor.com/docs/subagents — `model: inherit` or model ID with `[fast=false]`, `[context=…]`; parent sees only the final summary; each request bills at the model that ran
- https://forum.cursor.com/t/fast-mode-utilization-despite-instructions/173996 — custom-agent helpers running/billing as Fast; "High Fast" label mismatch
- https://forum.cursor.com/t/subagent-fast-model-doesnt-work/149755 — `fast` no longer a valid subagent model value
- https://cursor.com/blog/improved-token-efficiency — every turn resends the whole request; subagents start fresh; caching of stable prefix
- https://forum.cursor.com/t/how-to-reduce-cache-reads/133006 — keep threads focused; simpler models for simpler tasks
- https://cursor.com/docs/account/pricing/request-based-legacy — Max Mode is legacy-only (API rate +20%), not relevant on the current plan
