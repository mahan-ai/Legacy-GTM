# September 2026 — supply filled, first sends, and the pre-flight rebuild

The month the machine stopped being idle. August ended with a deployed pipeline
and ~11 sendable people. September filled the top of the funnel, sent the first
real emails through it, broke them in two instructive ways, and rebuilt dispatch
so those breaks cannot recur.

Written 2026-09-09. Every state claim below was checked against Attio,
Instantly, or the session transcripts on that day.

**The month in five lines:**

1. **Supply exists now.** A mass Instantly SuperSearch pull plus a website
   classification swarm put **1,033 verified ICP accounts** into Attio, and the
   held base grew to **1,893 ICP-size PM companies / 2,174 people**.
2. **The machine sent.** Three podcast batches (10 + 10 + 10) and one advisor
   batch went out through `dispatch`. Real replies came back.
3. **Two silent defects burned the first sends** — Instantly's step-delay
   semantics and a cross-lane double-enrollment. Both are now impossible.
4. **Dispatch was rebuilt** around a pre-flight gate and size-aware reads. The
   Attio→Instantly leg went from ~25 minutes detached to **3.5 minutes
   foreground**, with zero post-push fixes.
5. **The constraint moved again.** Sending is not the constraint, and neither is
   dispatch. It is now **research throughput and L3/L4 supply**.

---

## 1 · Supply — the TAM mass pull (09-01 → 09-02)

The August question was "where do in-ICP companies come from?". It was answered
by buying them in one pull rather than crawling for them.

- **Instantly SuperSearch mass pull** against the 10–250-employee band, one
  lead per company, `skip_owned_leads` on. Raw: `data/tam-pull-2026-09-01.csv`.
- **Classification swarm** over company websites — Sonnet agents, one per
  batch — producing `third_party_pm` / `owner_operator` / `review`.
  Result: `data/tam-icp-accounts-2026-09-02.csv`, 1,090 rows.
- **Imported 1,033 verified ICP accounts** into Attio (commit `83294bd`).

**The decision that shaped the ICP:** owner-operators are *in*. They were being
excluded as "not a PM company", but Rule 3 segments them — an owner-operator
manages its own doors and has the same leasing, maintenance, and reporting
work. Only the owner-facing use cases don't apply. `sub_niche` became the
carrier for that distinction, with options `Third-party PM` and
`Owner-operator` added to Attio.

**A 50-firm site study on 09-06** settled a second question: the operator model
*is* discoverable from a website (44 of 50 stated it explicitly). The old
`PM-General` bucket was classifier laziness, not genuine ambiguity.

Two further account lanes ran in parallel sessions and left evidence here:

| File | What it is | Rows |
|---|---|---|
| `data/tam-apm-directory-2026-09-05.csv` | APM directory sweep, re-verified | 1,082 |
| `data/tam-maps-pilot-2026-09-07.csv` | Google Maps pilot — 132 icp, 154 owner-operator, 136 not-PM | 612 |
| `data/tam-maps-wave1-2026-09-08.csv` | Maps wave 1 — 543 icp, 310 owner-operator, 544 already in Attio | 4,397 |

The Maps lane's headline number is the **not_pm rate: 2,433 of 4,397 (55%)**.
Maps is a cheap but dirty source; the classification step is not optional.

---

## 2 · The outreach lanes and the copy system (09-03 → 09-07)

Three lanes were defined against the same account base, split by seniority:

| Lane | Who | Why personalised |
|---|---|---|
| **Podcast** | L4 owners, L3 leaders | An invite to be a guest. Needs a real artifact per person |
| **Mentorship / advisor** | L4, L3 | An ask for advice. Same research cost |
| **Content advice** | L1, L2 | Volume lane, theme-level personalisation |

`target_level` (L1–L4) was added to people and enriched from job titles by
regex in `enrich.py`, with the model tail only for what the table can't answer.
**Regional Property Manager was re-levelled L3 → L2** on Luka's correction.

**The copy system became three skills**, all outside the repo in
`~/.claude/skills/`:

- `human-copy` — voice rules and the AI-tell ban list. No em dashes, sentence
  caps, keep apostrophes, no data-recital.
- `outreach-hooks` — the hook method, 19 approved calibration hooks, the angle
  catalog and the angle-diversity rule, the frame rule (**never name their
  company**), and generalized-topic anatomy (the specific artifact *selects*
  the person, the general theme is the invite).
- `google-docs-crm` — how to write Docs and Sheets as `crm@naironai.com`, and
  Luka's exact campaign-doc layout.

**The rule that took three rewrite rounds to find:** the specific detail is for
*choosing* the person, not for *saying* to them. "I studied you" is low frame.
Batch 4 passed on the first read because the skill had absorbed those rounds.

---

## 3 · The two incidents (09-07 → 09-08)

Both were silent. Both were caught by other sessions, not by the sender.

### Incident 1 · Step delays sent day-3 email 20 minutes later

Instantly's step `delay` means **"days to wait AFTER this step"**, not "before
it" — the MCP schema says "before" and is wrong. Both podcast and advisor
campaigns were built `[0, 3, 5]`, which sends steps 1 and 2 twenty minutes
apart and the breakup on day 3.

Four people on the advisor lane and every podcast batch-2 lead received it.
Corrected to `[3, 5, 0]` on both campaigns.

A second config gap surfaced with it: **the BCC field is `bcc_list` (array)**,
not the legacy `bcc` key, which is always null and either 500s or silently
no-ops. Without it, sends never reach Attio's email sync — and enrollment
counters still move via webhooks, so the gap is invisible until someone opens
the Emails tab.

### Incident 2 · Cross-lane double enrollment

Nicole Peek, Gabriele Kapp and Rick Selby were dispatched into
`podcast-invite` and `advisor-invite` inside 26 minutes, then received four
emails in under an hour. Attio's enrollment history blocks re-entry into the
*same use case* — it had no idea the other lane existed.

The root cause is architectural, not a bug: each lane's dispatch only knew its
own history. The fix had to be a check against **Instantly membership itself**.

---

## 4 · The rebuild — pre-flight and the fast path (09-08)

Built by a 28-agent workflow (design panel → judge → two implementers →
three-lens review → adversarial refutation → fix → gate), then verified live.

### `preflight.py` — refuse before the send, not after

Runs inside **every** `dispatch execute`, dry run and apply alike. Pure judges
over fetched facts, so every check is unit-testable with no network.

| Campaign checks | Lead checks |
|---|---|
| exists · status Active/Paused | verified email |
| step delays are `[…, 0]`-shaped | single-token first name |
| `bcc_list` contains crm@ | one person per company |
| named senders assigned | **not already in any Instantly campaign** |
| copy present, variables resolvable | passes the ICP gate · hook present when copy needs it |

Refusal is **per target**: a failing campaign receives nobody and its segments
stay queued; a failing lead is held and listed; a lead Instantly already holds
is dequeued. The CLI exits 1 on any failure. The cross-lane collision is
structurally impossible now.

### Size-aware reads — the 10-minute dispatch

Dispatch was walking the whole people and companies objects (~38k records) to
serve a queue of a few hundred. Now:

- `attio.by_ids()` reads queued people and their companies in `$or` batches of
  100 (`record_id $in` is rejected above 200 values; `$or` is not).
- `attio.referencing()` reads enrollment history server-side, for routed people
  only.
- Ingest indexes the CRM only from **200 rows** (`PRELOAD_THRESHOLD`); below
  that every row resolves on the live path with identical results.

### The first-name defect, fixed at the source

Attio stores a bare full-name string in `first_name` too, so emails opened
"Mitch Walters,". The real rule: **personal-name components need PATCH, and
`full_name` is required** — the same body via PUT is accepted and silently
ignored. `write.py` now sends components on create and routes updates through
the PATCH. Backfilled across 1,038 people.

### The ICP gate

`qualify.py` + `icp.json` (built by a parallel session): everything is still
written to Attio; the gate only decides who enters the Campaign queue.
Deterministic rule over record facts, a missing fact flags rather than fails.
Sweeps removed 73 then 524 out-of-band queue entries.

---

## 5 · Batch 4 — the end-to-end proof (09-08)

Ten L4 owners, researched, judged, ingested, stamped, reviewed in Attio,
dispatched. **Zero post-push fixes.**

| Step | Batch 3 (09-07) | Batch 4 (09-08) |
|---|---|---|
| Ingest `--apply`, 10 rows | ~5 min | **113 s** |
| Dispatch prepare | ~7 min | **94 s** |
| Dispatch execute (incl. pre-flight) | ~10 min, detached | **116 s** |
| Post-push repairs | first names, 3 defects found next day | **none** |

Pre-flight verdict: campaign green on all six checks, 10 leads checked, 0
failures, 0 held, 2 "size unknown" flags (passing by design). All 10 arrived
carrying `{{outreach_hook}}` with single-token first names.

Detail: `context/strategy/podcast-pilot-batch-4.md`.

---

## 6 · What the research economics actually are (09-09)

Measured from the session transcripts, not estimated. Batch 4, 15 leads
researched to produce 10 hooks:

| Step | Who | Wall | Tokens processed | Output |
|---|---|---|---|---|
| Select + launch | main session (Fable) | 6 min | 17.4M | 42k |
| Research, 1 agent per lead | 15 × Sonnet | 5 min | 14.0M | 62k |
| Batch judge | 1 agent, died at session limit | 13 min + 3h51 stall | 0.75M | 65k |
| Judge inline + ingest + stamp | main session | 4 min | 10.8M | 26k |
| **Total** | | **28 min** | **43M** | **195k** |

**The finding that matters: two thirds of the tokens are the main session**,
re-reading a ~900k context on every turn. The Sonnet researchers are a third.
The researchers are not the problem — using the orchestrating session as the
per-lead worker is.

Second finding: the 182 Exa searches those agents ran collapse to **six query
shapes** (name+company, +interview, +podcast, +LinkedIn, +news/award, nickname
variant). The "adaptive" research is mostly a fixed recipe.

**Designed, not yet built** — `tools/research/`, five stations, same pattern as
ingest: script-side discovery (zero model tokens, Exa key already in `.env`) →
Haiku identity match → Sonnet writes 10 hooks at once with angles assigned
across the batch → regex-then-model judge → Sonnet digger only for the ~15%
with an empty evidence pack. Projected ~5k tokens per hook against ~100k
today, and 300 leads in ~25 minutes.

---

## 7 · The supply picture, measured 09-09

Against the Outreach Planner's daily order (Podcast 100 · Mentorship 100 ·
Sales 200 · Partnerships 100 · Content advice 100):

| | Count |
|---|---|
| ICP-size PM companies (11–250) in Attio | 1,893 |
| People at them | 2,174 |
| Already enrolled somewhere | 1,345 |
| **Free and verified** | **782** |
| of which L4 / L3 / L2 / L1 | **3 / 11 / 95 / 671** |
| ICP companies with no free verified person | 1,111 |

**Every lane is supply-bound.** Podcast and mentorship want 200 L3/L4 per day
against 14 in stock. Sales wants 200 L2/L3 personas against ~106, almost none
in leasing or maintenance titles. Only content advice has depth.

So the planner's first job is not routing, it is **restocking**: for each lane
short of its number, pull people from ICP accounts that hold no free person for
that lane. Design in progress; three questions are open for Luka (what the
Partnerships lane's audience is, whether mentorship is its own pool or the
"no strong artifact" remainder of L3/L4, and whether 600/day is held against a
1,839/day fleet cap once 3-step sequences stack).

---

## 8 · Live state, checked 2026-09-09

| Thing | State |
|---|---|
| `PM/2026-09/podcast-invite` | **Active** · 29 leads · 30 contacted · 2 replies · 0 bounces |
| `PM/2026-09/advisor-invite` | **Paused** after the incidents · 2 leads |
| 8 sales campaigns (Leasing/Maintenance/Ops) | **Draft**, no mailboxes assigned |
| Attio `campaign_queue` | 2,817 entries |
| Ingest test suite | **20 tests, all passing** |
| Instantly fleet | 225 inboxes · 29 domains · ~1,839 sends/day |

**The only human reply so far is Bridget Goncalves**, twice, asking for the
Nairon PM company link rather than the podcast site. That is a real signal
about the frame: the podcast invite reads as a media pitch, and the recipient
wants to know what the business is.

---

## 9 · Resume — in order

1. **Answer the three planner questions** (Partnerships audience · mentorship
   definition · 600/day vs fleet cap). Everything in step 1 of the daily
   machine depends on them.
2. **Build `tools/planner/`** — read the day's order from the Outreach Planner
   sheet, fill from inventory, rank the personalisation 200, restock the
   shortfall from accounts, write executed counts back.
3. **Build `tools/research/`** — the five-station pipeline above. Acceptance
   test: reproduce batch 4's ten hooks at judge-passing quality.
4. **Reply to Bridget Goncalves** (Luka) — the only live conversation.
5. **Fix the Campaigns tab** — the two live campaigns are missing from it, and
   seven rows carry `Employee_range` typos (11-251 … 11-257 for 11-250).

---

## 10 · The outbound loop, decided and built, then a forced migration off Instantly (09-14 → 09-16)

Two and a half days that answered every open product question in one sitting,
built the whole daily-sending machine on top of the answers, pushed a first
live batch, watched Instantly refuse it outright, and rebuilt the entire
sending layer on Smartlead in about a day. Written 2026-09-16 from
`decisions.md`, `loop-ledger.md`, `10-smartlead-migration.md`, and the git
log; every number below traces to one of those or to a run report under
`tools/*/runs/`.

### What was asked

Luka answered every TBD on the status board (lane volume, the account and
reply rules, vendor spend, swarm authority) in one grill session on 09-14, then
told the swarm to build the whole outbound loop against those answers and run
the daily loop as a Sonnet/Opus swarm operator, not a human clicking buttons.
Later, once Instantly refused to send, he told the swarm to migrate the
sending layer to Smartlead without changing anything upstream of dispatch.

### What was built

- The full outbound loop: schema fields for sweep state and catch-all
  (WP2), the ledger and run-report law on every station (WP1), the finder's
  roster/rank/convention/verify chain (WP3), ingest's write and queue stage
  (WP4), the planner's demand/pick/fill/route stages with a daily-KPI loop
  (WP5), pre-flight gates and event write-back (WP6), a five-station research
  pipeline for cheap personalised hooks (WP7), and `campaign_reconcile.py`
  putting all 35 Campaigns-tab rows live in Instantly first, then in
  Smartlead.
- The whole Smartlead migration (WP10 to WP15): a `SendingProvider` Protocol
  with `InstantlyProvider` behind it and zero behaviour change, a
  `SmartleadProvider` covering the full surface, the 35 campaigns recreated
  and adopted, the mailbox fleet tool, the webhook route with event
  normalisation and a completion sweep, and the cutover flag plus a go
  checklist tool.
- The pilot cap: `dispatch --max-push N` so the first live day can be exactly
  10 leads before the rest of the cohort follows.

### What broke, and how it was fixed

- **Instantly's lead cap.** The cohort's first live push (55 leads past
  pre-flight) came back 403 "Lead limit reached" on every single one. Root
  cause: the workspace's outreach plan was a **Free Trial** capped at 250
  leads total, not the 25,000-lead paid ceiling the guard had assumed. There
  was no paid sending plan to retry against. This is the event that forced
  the Smartlead migration.
- **Findymail's 403 misread as a credit refusal.** The finder's vendor calls
  carried no real User-Agent or Accept header; Findymail's Cloudflare front
  door returned a bare 403 that the code treated as "out of credits" when it
  was actually being blocked as a bot. Fixed by sending a real User-Agent and
  Accept on every vendor call, and by treating a bare 403 as an error rather
  than a credit refusal (`cdd15e2`).
- **Exa cost per hook ran high.** Adaptive caps were added: 3 results per
  search, 3 searches per person, early stop after two strong hits, and a
  one-way downshift to 2 results once the running average passes $0.20 a
  person. Every research report now states cost per person.
- **Smartlead's multi-variant write shape was undocumented and wrong twice.**
  The first attempt sent the GET response's field name (`sequence_variants`)
  and a bare `variant_label`; both 400'd. A probe on a throwaway campaign
  proved the write shape is `seq_variants` plus
  `variant_distribution_type: MANUAL_EQUAL`.
- **Schedule writes needed `days_of_the_week`.** The first campaign-creation
  apply created all 35 campaigns and then failed every schedule write with
  400 `days_of_the_week is required`, leaving 35 campaigns with no id
  written back. Fixed by adding the field (Smartlead numbers Sunday as 0);
  read-back verifies through `scheduler_cron_value`.
- **Adopt-by-name, so a retry never duplicates.** Because the schedule
  failure above left 35 real campaigns with an empty tab column, the fix
  above alone would have created 35 more on the next apply. The match stage
  now adopts an existing same-name campaign when the tab id is empty
  (`match:adopted_by_name`), and stops on an ambiguous double match rather
  than guessing.
- **The Lambda's own Function URL is blocked account-wide.** Every anonymous
  POST to it returned 403 `AccessDeniedException` from AWS before the
  function ran, even though a SigV4-signed call reached it fine and the
  resource policy was correct. Rather than chase an account-level SCP,
  ingress moved to the Vercel proxy already carrying Instantly and HeyReach
  traffic.
- **`deploy.sh`'s environment shorthand.** The `--environment
  Variables={...}` CLI shorthand breaks on any value containing `=` (the
  Instantly key ends in base64 padding); the deploy that day used
  `--environment file://env.json` by hand as a workaround, and `deploy.sh`
  itself needs the same fix.
- **A failed push left no way back.** The Instantly rejection above wrote
  enrollment rows for leads that were never actually sent, and a separate
  write-back bug credited 8 sends against zero pushes. `Dispatcher` now
  rolls a failed push back in the same run: the enrollment closes as
  `Never sent` and the company's prior sweep state is restored unless
  someone else at that company did get pushed.
- **`Never sent` had to be invisible to state and planning, not just to the
  send.** Without a fix, `account_state.account_view()` and the planner's
  `fill.tried_use_cases` would have read those closed-but-never-sent
  enrollments as real activity, locking 22 of the cohort's 25 accounts out
  until the 7-day window passed on its own. Both were taught to ignore any
  enrollment whose outcome is `Never sent`; the cohort re-plans to the WP8
  baseline (100 filled, 82 routed) once they were fixed.

### Decisions taken

- Batches of 25 accounts, no more; the daily KPI is still the target, batches
  repeat until each lane's E reaches its P.
- Catch-all decided only by `vulnv`'s garbage-address control, after the old
  detector was found to have zero true positives.
- Research acceptance redefined as a quality gate (every stage balanced, the
  judge passes, distinct openers, no company named) rather than exact
  reproduction of a prior batch.
- Leave Instantly for Smartlead entirely; Instantly is kept for history only,
  no further writes of any kind.
- Smartlead plan: Pro ($94/mo, 30,000 contacts); plain text over the
  one-click unsubscribe link (mutually exclusive on Smartlead, permanent per
  campaign).
- The first live day is a 10-lead pilot at US morning, not the full cohort
  batch; the rest follows only if the pilot looks good.

### Spend

- **09-15: about $60** for roughly 455 emailable contacts, across Findymail
  (356 credits), Anymailfinder (20), Prospeo (~24), Apify ($10.93), and Exa
  (~$26), the last being the line that was subsequently capped.
- **09-16: no vendor spend.** No finder or research runs; Smartlead Pro
  ($94/mo) is the only new recurring cost, already active.

### What's next

Mailboxes from Jay, the cutover go from Luka, `SLACK_WEBHOOK_URL`, and a key
rotation are the only things standing between the current state and the first
real send. Full resume order in `status.md`.
