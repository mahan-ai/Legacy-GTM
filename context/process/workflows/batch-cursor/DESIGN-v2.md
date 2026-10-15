# Cursor round v2: four batches in parallel, as fast as Claude Code (design, 2026-10-13)

> **SUPERSEDED (2026-10-15): never use this for a round.** This v2 design (one VM per batch) was never built; v3 replaced it. The live Cursor system is v3: Grok Bot follows `prompt-for-grok-round.md`, the cloud agent follows `AGENT-round.md`, and `DESIGN-v3.md` has the why. Kept for history only.

Status: **design, not built.** It needs Luka's go on the three decisions at the end. v1
(`batch.py`, one batch per agent) stays in place until v2 has passed one live round.

## Targets

| | Target | Claude Code on 10-09 | Cursor v1 on 10-13 |
|---|---|---|---|
| Volume per round | 4 × 25 accounts, about 150 leads | 155 leads | 58 leads (b1 20, b2 38) |
| Launch → all batches in review | ≤ 2 h | about 2 h 30 | b1 79 min alone; parallel launches collided |
| Review → all in Smartlead | ≤ 30 min | about 40 min | 15 min per batch |
| Luka's touches | launch, then one approval per round | one approval | approval per batch, plus a long evening of fixes |
| Quality bars (box prompt §3) | met per batch | met | b2 met 4 of 6 |

## What 10-13 proved

| Finding | Evidence | Design consequence |
|---|---|---|
| A batch alone on Cursor is fast and clean | b1 took 79 min from launch to review with 0 manual saves. b2 pushed 38, 0 held | Keep `batch.py` for each batch's own steps |
| Batches that each pick and bank collide | b2–b5 launched together and picked the same 25 accounts. Four universe loads at once got Attio 429s | **Pick, people search and bank run once per round, by one agent**, as in the Claude Code round |
| Re-plans are the slow part | Every plan re-reads Attio for minutes, up to 8 times per batch. Rounds 4–6 found almost nothing (b26 rounds 3–6: 2 emails; b21–b24 c4–c7: about 0) | Cap the email-lookup rounds at 3 + final (needs Luka's go) |
| Setup drift kills runs silently | Wrong Apify token: 14 of 25 accounts lost their search. Exa ran out of credits. Settings stored as secrets blocked commits. A label clash | Preflight `check` blocks before any spend (built 10-13). Settings live in code, not in Secrets (built) |
| A relay through Grok loses facts | Wrong "they ran serially" answer. b3/b4 shown as stopped while they were still running | One status file per round on main. Grok reports only from it |
| Attio paging repeats rows under concurrent writes | b5's "fill: row ... arrived twice" | Fixed in `Attio.query` (67ace80). Plus jittered 429 backoff |

## The design

```mermaid
flowchart TD
  G[Grok Bot: launch round L] --> R
  subgraph R[Round agent, 1 Cursor VM, about 45 min]
    R1[check: secrets, Apify 40+ concurrent, Exa credits, git push, label unused] --> R2[sweep once]
    R2 --> R3[pick 4 batches in ONE ranking: no overlap possible; push the 4 account lists at once]
    R3 --> R4[people search, 8-way, all 100 accounts]
    R4 --> R5[bank once: one CRM load]
    R5 --> R6[push 'round L ready' + round-state.json]
  end
  R6 --> G2[Grok: launch 4 batch agents, batch k starts after k x 3 min]
  G2 --> B1 & B2 & B3 & B4
  subgraph B[4 batch agents in parallel, own VMs, about 60-75 min]
    B1[b1: plan, listings, contact, writing, render] 
    B2[b2: same]
    B3[b3: same]
    B4[b4: same]
  end
  B1 & B2 & B3 & B4 --> V[Luka: one review, 'approved round L']
  V --> D[Dispatch agent: approve, dry-run gate, dispatch b1..b4 one at a time, push]
  D --> W[Box: writeback for the day: the sheet login lives there]
```

1. **Round agent** (one Cursor agent): `round.py prepare --label L --batches 4`.
   - It runs `check`, the sweep, **one pick for all four batches** (one ranking, so no two
     batches can hold the same account), `find.sh` across all 100 accounts and **one bank**.
   - Then it pushes the four account lists and a `round-state.json`, and commits
     "round L ready".
2. **Four batch agents**, which Grok launches together when "round L ready" lands.
   - Each runs `batch.py` from the plan onward. Pick, people search and bank are already
     done, and v1 already skips them when their files exist.
   - Each runs on its own VM, so no plan files are shared. Batch k waits k × 3 minutes
     before its first plan, so four Attio loads never start together.
   - Each updates its row in `round-state.json` after every stage.
3. **One review per round**: Luka approves "round L" once.
4. **Dispatch agent** (a follow-up to the round agent): approve, run the dry-run gate, then
   dispatch the four batches one at a time with the fixed pre-send check, and push. Writeback
   stays on the box.
5. **Grok's whole job**: launch the round agent, launch the four batch agents on "ready",
   report from `round-state.json` every 30 min, relay Luka's approval, and launch the
   dispatch. Nothing else.

## Robustness rules, enforced in code

- **One writer per shared step:** only the round agent picks and banks, and only one
  dispatch runs at a time.
- **Preflight blocks before spend:** secrets, Apify concurrency, Exa credits, git push and
  label reuse (all built 10-13).
- **Settings are not secrets:** `SENDING_PROVIDER` and `OPENROUTER_MODEL` live in `batch.py`
  (built).
- **Lost VMs resume:** every stage is idempotent, commits its run files and resumes after a
  VM loss (built). Lookup rounds are adopted or re-run under the same label (built).
- **Attio pages are deduped** (built). Still to build: 429 backoff with jitter and 8 retries.

## Expected timeline (from 10-13 numbers)

| Step | Minutes |
|---|---|
| Round prepare (check, pick + pre-check of about 140 candidates, people search, bank) | 45 |
| 4 batches in parallel to review (plan, listings, contact capped at 3, writing, render) | 60–75 |
| Luka's review | his pace |
| Dispatch 4 batches one at a time | 20–30 |
| **Total, excluding the review** | **about 2 h 15 for about 150 leads** |

## What to build (about 3 hours, then one live round)

1. `round.py`: `check`, `prepare` (sweep, pick for N batches, find, bank, push) and
   `status` (reads `round-state.json`). It reuses `batch.py`'s helpers.
2. `batch.py`:
   - a `--round L` mode that starts at the plan and writes its row in `round-state.json`
   - a start delay
   - the round cap as an option
3. `tools/ingest/attio.py`: jittered 429 backoff with 8 retries (a production change, with a
   test).
4. `AGENT.md`: three short procedures (round agent, batch agent, dispatch agent) and the
   Grok prompt.
5. Tests: a simulated round, with pick-once, start delays and status rows.

## Decisions for Luka

1. **Cap the email-lookup rounds at 3 + one final round?** It saves about 20–30 min per batch
   and costs about 2 emails per batch.
2. **One approval per round** ("approved round L") instead of one per batch?
3. **Writing model:** stay on Grok 4.7 (included in the plan) and compare its drafts with
   Claude-written ones on this round, or use a Claude model in Cursor for the writing steps
   only (billed outside the Grok pool)?

## Research update (deep research, 2026-10-13 evening): two changes

Sources: cursor.com/docs/agent/projects and /cloud-agent/api, cursor.com/docs/sdk, staff
answers on forum.cursor.com (172009, 172103, 162544, 164007, 157584, 164696),
status.cursor.com, x.ai/news/grok-4-7.

| Finding | Effect on the design |
|---|---|
| Cursor has no deterministic workflow runtime. **Projects** (beta, Sep 10) is a model coordinator that plans turn by turn, not a script | Don't use Projects to orchestrate: the waiting would be done by a model again |
| The **Cursor SDK / Cloud Agents API** creates agents, sends follow-ups and streams status from code, billed to the same subscription pools as the IDE (`agentId` makes creates idempotent) | **The orchestrator becomes code, not Grok.** The round agent's script launches the 4 batch agents itself through the API once "round ready", waits on them in code, then reports. If launching from inside a cloud agent doesn't work (unverified), the fallback is the same small script on a GitHub Actions schedule |
| Grok Bot **is woken automatically** when an agent it delegated finishes (staff, 172009). Its box sleeps, and routines start 10–45 min late | Grok becomes a chat front-end only: it launches the round agent and is woken when the round is done. No 30-minute polling, no relaying |
| Four VMs pushing one `round-state.json` to main would race | No shared status file. Each batch keeps its own state file (already true in v1); the round script reads all four |
| A background shell isn't guaranteed to outlive the agent's turn; the VM stays up while the agent is ACTIVE | Keep v1's `go` + `wait` loop (the turn stays active). Never rely on `nohup` |
| Concurrent cloud agents: 8 on Pro, more on Pro+/Ultra (number unpublished); finished agents can still count until archived | Round agent + 4 batch agents = 5 VMs. Check the plan's cap and archive finished agents before each round |
| Grok 4.7 trails Claude on long tool-heavy work (Terminal-Bench 38% vs Opus 65%); reported failure modes are waiting for the user, over-thinking and early stops | Keep agent turns short and the heavy lifting in code (v1 already does this). A/B the writing on one round (decision 3) |
| Cloud Agents had incidents on Oct 6, Oct 9 and Oct 13 00:22–03:07 UTC | Idempotent, resumable stages (built); the round script retries a batch agent that ends in ERROR |
