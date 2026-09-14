# Where we are — verified 2026-09-09

The doc to open after a gap. What is live right now, what changed, and what to
do next. Every state claim below was checked against Attio, Instantly, or the
running services today — not recalled.

**One-line answer: the machine is built, filled, and sending; the constraint is
now research throughput and L3/L4 supply, and the daily planner that would turn
a demand number into a batch is designed but unbuilt.**

Companions: `../process/README.md` (the build design, current vs designed per node) · `system.md` (how it works) · `timeline.md` (the complete record) ·
`session-log-2026-09.md` (this month in detail) · `build-log.md` (what each
piece cost to learn) · `flowcharts.html` (the diagrams).

---

## 1 · The arc in four sentences

**August built the machine** — six ingest stations, dispatch, event ingress,
all deployed — and then discovered it had ~11 sendable people to work on.

**Early September filled it** — a TAM mass pull plus a classification swarm put
1,033 verified ICP accounts into Attio, and owner-operators were brought into
the ICP as a sub-niche rather than excluded.

**Mid September sent through it** — three podcast batches and one advisor
batch, which surfaced two silent defects (Instantly's step-delay semantics, and
cross-lane double enrollment) that a pre-flight gate now makes impossible.

**Now the bottleneck has moved twice over**: not sending, not dispatch, but the
cost of researching a personalised hook and the thinness of the L3/L4 pool.

---

## 2 · What is live right now

| Thing | State |
|---|---|
| `PM/2026-09/podcast-invite` | **Active** · 29 leads · 30 contacted · **2 replies** · 0 bounces |
| `PM/2026-09/advisor-invite` | **Paused** after the 09-07 incidents · 2 leads |
| 8 sales campaigns (Leasing / Maintenance / Ops) | **Draft**, still no mailboxes assigned |
| Lambda `gtm-ingest` | Active |
| Vercel `gtm-ingest.vercel.app` | 200 · `/api/health` OK |
| Instantly + HeyReach webhooks | Registered and active |
| Attio `campaign_queue` | 2,817 entries |
| Ingest test suite | **20 tests, all passing** |
| Instantly fleet | 225 inboxes · 29 domains · ~1,839 sends/day |

**The one live conversation:** Bridget Goncalves replied twice, both times
asking for the Nairon PM company link rather than the podcast site. Worth
reading as frame feedback, not just a lead — the invite reads as a media pitch
and the recipient wants to know what the business actually is.

---

## 3 · The supply picture — the real constraint

Measured against Attio on 09-09:

| | Count |
|---|---|
| ICP-size PM companies (11–250 employees) | 1,893 |
| People at them | 2,174 |
| Already enrolled somewhere | 1,345 |
| **Free and verified** | **782** |
| of which L4 / L3 / L2 / L1 | **3 / 11 / 95 / 671** |
| ICP companies holding no free verified person | 1,111 |

The Outreach Planner sheet asks for 600 sends a day (Podcast 100 · Mentorship
100 · Sales 200 · Partnerships 100 · Content advice 100). **Every lane is
supply-bound.** Podcast and mentorship need 200 L3/L4 against 14 in stock.
Sales needs 200 L2/L3 personas against ~106, almost none in leasing or
maintenance titles. Only content advice has depth.

The second constraint sits next to it: **a researched hook currently costs
~100k tokens and several minutes**, because the orchestrating session does the
per-lead work. Two thirds of the tokens in a batch are the main session
re-reading its own context, not the researchers.

---

## 4 · What changed since 08-31

| Change | Effect |
|---|---|
| TAM mass pull + classification swarm | 1,033 verified ICP accounts imported |
| Owner-operators moved **into** the ICP as a sub-niche | Doubled the addressable account base |
| `target_level` L1–L4 on people, regex-first | Lane routing became possible |
| ICP gate (`qualify.py` + `icp.json`) | Queue holds only in-ICP people; 597 out-of-band entries swept |
| **`preflight.py`**, runs inside every `execute` | Campaign and lead checks; cross-lane collisions now impossible |
| Size-aware reads (`by_ids`, `referencing`, preload threshold) | Dispatch 10 min → ~2 min; ingest 10 rows in 113 s |
| Name components written on create (PATCH semantics) | No more "Mitch Walters," in the greeting |
| Three copy skills (`human-copy`, `outreach-hooks`, `google-docs-crm`) | Batch 4 passed review with zero rewrite rounds |

Full narrative and evidence: `session-log-2026-09.md`.

---

## 5 · What's built vs what isn't

| Stage | State |
|---|---|
| Ingest — 6 stations | **Built · deployed · in daily use** |
| ICP gate | **Built · swept** |
| Dispatch — prepare/execute | **Built · rebuilt for size · in daily use** |
| Pre-flight gate | **Built · runs inside every execute** |
| Event ingress — both providers | **Built · deployed** |
| Copy system (3 skills) | **Built · calibrated over 4 batches** |
| Account supply (TAM pull, classification) | **Repeatable: pull → dedupe → swarm → bank ran twice** (mega-metro wave 09-08, mid-metro tranche 1 09-13) |
| **`tools/planner/`** — daily order → batch | **Designed, not built** |
| **`tools/research/`** — cheap hook pipeline | **Designed, not built** |
| Account restock mechanism | **Designed, not built** |
| Hive agent calling the tools | Specced, never registered |
| Deal auto-create on positive reply | Not started |

---

## 6 · Resume — in order

**You, ~10 minutes — these block the planner build**

1. **Define the Partnerships lane.** 100/day is in the plan with no audience
   and therefore no supply source.
2. **Define mentorship.** Its own pool with its own criteria, or the "no strong
   public artifact" remainder of L3/L4?
3. **Confirm the daily number.** 600 new leads/day on 3-step sequences reaches
   ~1,800 sends/day by week two against a 1,839/day fleet cap. Hold 600 and
   accept the ceiling, or size to ~400?

**Then, in this order**

4. **`tools/planner/`** — read the day's order from the Outreach Planner sheet,
   fill from inventory, rank the personalisation 200, restock each short lane
   from ICP accounts, write executed counts back. Half a day.
5. **`tools/research/`** — five stations, ~5k tokens per hook instead of ~100k.
   Acceptance test: reproduce batch 4's ten approved hooks. Half a day.
6. **Fix the Campaigns tab** — the two live campaigns are missing from it, and
   seven rows carry `Employee_range` typos (11-251 … 11-257 for 11-250).
7. **Reply to Bridget Goncalves** — the only live conversation.

**Sending is still not the constraint.** ~1,839/day of capacity against 782
free verified people, 14 of whom are L3/L4. The whole game is upstream.
