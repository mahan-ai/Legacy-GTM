# 12 · The LinkedIn engine on Unipile (PRD)

**Version:** v1.4, Unipile v1 wire-contract pass applied (2026-09-18, section 15). **Version
1.3** was the second external review (2026-09-17, section 14). Section 13 lists the second pass
and what is still open for Luka. **Version 1.1** applied the first architect review (section 12).

**Status (2026-09-19 09:17):** built through WPU11 and running on the dev deployment fine-ladybug-452 (105 functions, four crons, smoke and race probes green, 1049 vitest, Python suites green); live contract validated on the throwaway seat (WPU3b runs 30 and 32); WPU10b dry day partially executed and parked on setup items; WPU13 restore rehearsal parked on the usage budget; stage 0 not started. Record: `context/process/loop-ledger.md` hand-off of 2026-09-19. **Scope:** internal only, Nairon's own seats, for Luka's
network building. Nothing here is commercialised (`decisions.md`, 2026-09-17 13:58).
**Provider today:** HeyReach stays in production until the canary passes (same entry).
**Component research:** `context/research/linkedin-engine/01` to `08`, plus
`context/research/unipile-prior-art-2026-09-17.md` and `unipile-reliability-2026-09-17.md`.
**Runtime:** Convex (`decisions.md`, 2026-09-17 18:35), on the verified platform facts in
note `08-convex-runtime.md`. Sections 3 and 10 are written against it; note 04's Lambda and
DynamoDB recommendation is superseded and section 3.4 maps every mechanism across.
**Integration contract:** unchanged from `11-linkedin-heyreach.md`. Only the provider changes.
**Wire contract:** Unipile **v1** (§15) — v2 is a separate beta API our key cannot reach.

Every table row below cites the note it comes from. Where two notes disagree, the row says
which one this PRD followed and why.

---

## 1 · Why and what

### 1.1 The problem

| Fact | Consequence | Source |
|---|---|---|
| HeyReach costs $158/month for our seats and owns the pacing, the sequence tree and the accept detection | We cannot change the safety numbers, the retry posture or the send rhythm. The vendor's risk appetite is not ours | decisions.md 2026-09-17 12:52; note 07 §5.1 |
| Our current config runs 40 invitations per seat per day | That is 200 a week, HeyReach's absolute ceiling and twice the number HeyReach itself auto-freezes at. No practitioner in the public record runs above about 40 | prior-art §(e), §(a) |
| Per-lead sender routing, custom stop rules and our own ledger are hard or impossible inside a vendor's campaign object | The parts we most want to control are the parts we cannot reach | prior-art §(f), 2026-02-13 entry |
| Unipile is the most credible vendor at the primitive layer (36/50) and charges EUR 49 flat for up to ten accounts | The build is about control, not cost. Somebody already sells this exact sequencer for $19/month (Ampliflow) | decisions.md 2026-09-17 12:52; prior-art §(d) |

### 1.2 The decision

Build our own sequencer on Unipile's primitives, as a headless engine that presents
itself to the existing pipeline through a `UnipileProvider` facade satisfying the
`SendingProvider` Protocol (`tools/ingest/provider.py`). **The engine runs on Convex and the
facade stays in Python** (`decisions.md`, 2026-09-17 18:35); the boundary is section 3.2. First seat is Mahan's throwaway
account, so a canary exists before any daily-driver seat is touched. 80 invitations per seat
per week is the accepted rate. HeyReach keeps running production until the canary passes.
(`decisions.md`, 2026-09-17 13:58 and 13:51.)

### 1.3 Non-goals

| Non-goal | Why | Source |
|---|---|---|
| **No frontend.** No inbox UI, no dashboard | The two senders read and reply in LinkedIn's own inbox. A public operator running the same shape says this is "workable for 2 people" and only breaks at 4 to 5 reps. We are two people | prior-art §(f); note 04 §11 |
| **No InMail** | It routes around the accept gate (the whole safety argument), adds a credit economy, and adds `INMAIL_DECLINE`/`INMAIL_ACCEPT` states the machine does not model | note 03 §(b.7) |
| **No commercial use.** Nothing from this repo is sold or operated for anyone else | Luka's scope statement. It does not change LinkedIn's restriction mechanics at all, only the blast radius | decisions.md 2026-09-17 13:58; note 07 §5.1 |
| **No sales lane on day one** | The sales pair (`li/sales/L3/Ops/*`) is created and not live today; the canary carries podcast, mentorship and content only | `11-linkedin-heyreach.md` §2; decisions.md 2026-09-17 11:28 |
| **No profile-view step, no warm-up posting automation, no withdrawal-as-incident-response** | The profile fetch already is the view; posting is a human habit, not engine scope; withdrawing during an incident does not lift a restriction and costs a 3-week re-invite lockout per person | note 03 §(b.8); note 07 §2.2 item 4 |
| **No second backend beyond Convex, and no container** | One Convex deployment plus the existing Python pipeline. The ledger law, the Attio client and the reason vocabulary stay load-bearing Python, so the boundary in section 3.2 is the whole of the split. **This row previously read "no Convex"; the 2026-09-17 18:35 decision reversed it, and section 3.1 records both the reasons and the price** | decisions.md 2026-09-17 18:35 |

### 1.4 Success criteria

**Canary (Mahan's throwaway seat), the first four weeks.**

| # | Criterion | Threshold | Source |
|---|---|---|---|
| C1 | Zero checkpoints of any of the five types across the whole canary | 0 | note 07 §4 week 1 and weeks 2 to 3 |
| C2 | Zero LinkedIn restriction notices, zero `is_locked`, zero automation-suspension banners | 0 | note 01 §3.3; note 07 §4 |
| C3 | Accept-detection loss measured, not assumed: the share of accepts found only by poll and never by webhook | measured and published; alarm over 5% delivery loss | note 07 §4 week 1; note 05 §5.5 |
| C4 | **Detection** lag measured on **controlled recipients with logged acceptance times** (§6.6), reported separately from invite-to-accept time | published from **one first accept per named controlled recipient, with n and the recipient count printed**; the named cohort is 2 accounts, so the canary's floor is 2. Nobody in the public record has ever measured it. **"200 accepts" was removed by F12, "6 controlled accepts" by round two F10, which found the recipient supply rather than the invitation supply was the binding constraint** | note 03 §(e)1; note 05 §6 test day 1 to 7; §6.6; round two F10 |
| C5 | Rolling 30-day accept rate | at or above 25% to advance the ramp, stop at 20% | prior-art §(e) accept-rate row; note 07 §4 |
| C6 | Exactly one LinkedIn artefact per intended action: no double invitation, no double message, across a deliberate crash test and a deliberate timeout | 0 duplicates | note 03 §(c.5); note 04 §3.3 |
| C7 | Every tick's ledger balances (`arrived = passed + stopped`) and the daily report is committed | 100% of ticks | `tools/CLAUDE.md`; note 04 §3.8 |

**Production (Luka's and Mahan's real seats).**

| # | Criterion | Threshold | Source |
|---|---|---|---|
| P1 | Mahan's real seat holds **the governor's steady band, 16 configured with a 13 to 16 drawn cap** (§2.3), with accept rate at or above 25% and zero checkpoints | 2 consecutive weeks | note 07 §4 week 6 to 8, **whose "15 to 20/day" this PRD does not follow**: §2.3 follows note 02's 16, and §9.5 stage 4 says 16 |
| P2 | E (invitations actually sent) meets P per LinkedIn lane through the planner's existing KPI stop | E at or above P | `11-linkedin-heyreach.md` §1; note 07 §3.5 |
| P3 | Rollback to HeyReach costs one re-activation: Luka's HeyReach campaigns are paused, never deleted, until the engine has run his real volume cleanly for two weeks | reversible | note 07 §4 last two rows |
| P4 | No behaviour change visible to the rest of the pipeline: `dispatch.py`, `preflight.py`, `cutover.py`, `sweep_completed.py`, `events.py` keep their shapes | zero signature changes | `tools/ingest/provider.py`; note 04 §6 point 2 |
| P5 | Infrastructure cost | under $1/month plus Unipile EUR 49 | note 04 §5 |

---

## 2 · The safety model, first

The pacer is the one component where a bug costs a seat rather than a sprint (note 02 preamble).
Everything else in this document is downstream of this section.

### 2.1 The threat model

LinkedIn publishes no numeric invitation cap, daily or weekly, anywhere, and names its causes
only qualitatively (prior-art §(g)1, §(f)). So the threat model is built from what the platform
punishes, not from a rulebook. There are two distinct detectors and they need different
defences.

| | **Behavioural detection** | **Session detection** |
|---|---|---|
| What it watches | Volume, rhythm, and the accept-rate signal on the account | Where the account is accessed from, and how many live access points exist |
| LinkedIn's own words | *"You've sent many invitations within a short amount of time"*; *"Many of your invitations have been ignored, left pending, or marked as spam by the recipients"*; *"If you send an excessive number of invitations and we suspect the use of an automation tool, we may suspend or restrict your account"* | **Nothing. LinkedIn has no help page describing session or location conflicts at all** |
| The strongest single piece of evidence | An operator ran 601 requests at 40/day, weekdays only, working hours, with a **49.8% accept rate**, and still hit a verification wall in week one. His own diagnosis of the tell: *"a send rhythm no human produces (bursts then exactly 30-min gaps, exactly 40 a day)"*. **His gap was 30 minutes and it was still the problem. Regularity is the tell, not gap length** | Five unrelated sources independently name concurrent sessions as a top-tier signal. 500accs: *"one of LinkedIn's strongest restriction signals because it's almost impossible for a real user to do accidentally"*. PhantomBuster: *"Run one automation per account at a time"* |
| What it means for us | A fixed daily number and a constant gap are worse than a higher number drawn randomly. Accept rate buys headroom, not immunity | Cookie auth rides the human's own session and creates no second access point. Credentials auth creates a LinkedIn-visible second session that the human can see and end |
| Our defence | The governor: drawn caps, pre-generated slots, seat-local jittered windows, holidays, a 90s floor, per-call jitter, penalty costs, a sticky halt | Cookie method for daily-driver seats, proxy country pinned to the human's, one write in flight per seat ever, and reads that never take the write lease |
| Source | prior-art §(f), §(e); note 02 §(a), §(d) | note 01 §2.3, §2.4, §2.5; note 02 §(b.1) mutex reasoning |

**The third thing LinkedIn punishes, and it is the cheapest to get wrong: retrying through a
wall.** LinkedIn's own instruction on an automation suspension is to disable the tool and wait,
and *"repeated suspensions may result in permanent restriction"*. A practitioner states the
mechanism plainly: *"retrying through them is what converts a soft warning into a hard
restriction"* (prior-art §(e), §(f); note 07 §1.1). **This is the highest-value rule in the
entire corpus and it costs two lines of code.**

**The asymmetry that sets every default.** Being 30% slower costs a slower quarter. Being 30%
too fast costs a seat for one week to one month, with no appeal path LinkedIn will discuss:
*"LinkedIn won't be able to remove invitation restrictions upon request"* and *"cannot disclose
any additional information regarding the type or reason"* (note 02 §(d); prior-art §(e)).

**What internal use changes, and what it does not** (note 07 §5.1). The automation clause of
LinkedIn's User Agreement prohibits the *activity*, not the *business model*: nothing in it is
conditioned on commercial intent, resale or scale. Internal use removes the secondary-customer
blast radius. **It changes nothing about the per-seat probability.** Buying HeyReach does not
buy compliance either; it buys a shifted blast radius and somebody else's on-call
(prior-art §(f)).

### 2.2 The invariants

These must be true after every operation. A change that breaks one is a bug regardless of what
it was trying to do. Twelve carry note 02 §(e.9)'s numbering and the last four come from the
other notes and are marked. **Three are no longer note 02's words**: I1 was rewritten by F7, I6
by F1, and I10 by the removal of the lease. Where an invariant's wording and note 02's differ,
this table is the one that binds.

| # | Invariant | Source |
|---|---|---|
| I1 | **No machine overshoot against known consumption.** Every new machine reservation is refused when known consumption plus its own cost would exceed the current allowance: the trailing 7-day sum of `cost` over rows with outcome in `reserved`/`sent`/`indeterminate` against `week_max` minus `humanReserve`, and the trailing 24-hour sum against the day's drawn cap. Rows with `source='human'` and `source='penalty'` count, and both windows are **true rolling windows off `chargeAt`, never calendar buckets and never a midnight reset**. **`chargeAt` is the effective budget timestamp, not the reservation instant** (round two F4): it is set to `reservedAt` when the row is inserted, re-anchored forward to the trusted send time when the attempt resolves, and **never moves backwards**; and an **unresolved row never ages out of either window at all**, whatever its `chargeAt`, because a charge whose outcome we do not know is the one charge that must not expire. **This is what the engine can enforce, and it is not a promise that LinkedIn's own counter stays under the ceiling**: §6.7 admits that an invitation a human sends and gets accepted inside one poll hour is never observed, and `humanReserve` is the policy allowance that absorbs that residue. The unseen remainder is declared residual risk, not a guarantee (F7) | note 02 §(e.9)1; review F7 |
| I2 | **Every decision is recorded.** `count(decision rows) == count(calls to decide())`. No path returns without writing one | note 02 §(e.9)2 |
| I3 | **The ledger balances.** For every run, at the `govern` stage, `arrived == passed + stopped`, every stop carrying a code from the closed list | note 02 §(e.9)3; `tools/CLAUDE.md` |
| I4 | **A defer always names a time, or names why it cannot.** `verdict='defer'` implies `next_eligible_at` is set, or the reason is one of the **five** where no time is knowable: `govern:seat_paused`, `govern:pending_invites_ceiling`, `govern:human_reserve_exhausted`, and, added by this pass, `govern:window_unreadable` (a failed read says nothing about when the next read succeeds) and `govern:no_window_today` **only when the recipient's cohort has zero usable hours on every day**, which §7.5 already routes to Luka as a decision. A `no_window_today` on an ordinary narrowed cohort does name a time: the next day's intersected open | note 02 §(e.9)4; second pass S15 |
| I5 | **Halt is sticky and first-reason-wins.** Once halted, no path other than an operator release changes it, and `halted_reason` records the **first** trigger | note 02 §(e.9)5 |
| I6 | **One write in flight per seat, held by an active attempt and not by serializability alone.** Each seat carries `activeAttemptId`. A reserve is allowed only when it is empty, and it is set **atomically with the outbox claim** inside the reserve mutation; it is cleared only by the conditional record of that same attempt. Serializability protects the reservation transaction, not the network call that runs after it commits, so a second reserve could otherwise succeed while the first send was still in flight, and the old current-fence wording even permitted older reserved rows (F1). **An attempt that expired or resolved uncertainly keeps blocking the seat until the reconciler or a human resolves it: a timeout alone never releases it** | note 02 §(e.9)6; note 08 §1.9; review F1 |
| I7 | **Reserved rows do not leak.** Every `reserved` row reaches a terminal outcome or is swept by the orphan reconciler within one reconcile horizon plus one poll interval | note 02 §(e.9)7 |
| I8 | **The day plan is drawn at most once per seat-local day**, enforced by a unique constraint, not by application code | note 02 §(e.9)8 |
| I9 | **Slots are consumed at most once.** `consumed_by_event_id` is set exactly once and never cleared | note 02 §(e.9)9 |
| I10 | **Reads never serialise and writes always do.** A read path that forces itself through the seat's write serialisation is a bug; a write path that does not go through the reserve mutation is a worse one | note 02 §(e.9)10; note 08 §1.9 |
| I11 | **The observed-invitation table only grows.** No delete, and `first_seen_at` is never updated after insert | note 02 §(e.9)11 |
| I12 | **The kill switch short-circuits everything.** When engaged, `decide()` returns before touching the clock, the budget or the store, and it is read fresh, never cached | note 02 §(e.9)12 |
| I13 | **A step with a `sent` outbox row is never attempted again, full stop.** The idempotency key is the row's existence, not a header, because Unipile documents no idempotency key | note 03 §(c.5); note 05 §1.2; note 04 §3.3 |
| I14 | **Nothing on the halt list ever retries automatically.** Not a checkpoint, not a CAPTCHA, not a `422`, not a repeated `429 provider/*`, not a restriction banner. Ever | note 01 §3.3; note 02 §(e.1); note 07 §2.2; prior-art §(e) |
| I15 | **The reply and do-not-contact check fails closed.** A store error on it stops the send. A missed send costs one slot; a send to someone who told us to stop costs the relationship | note 02 §(b.2), §(f.8); note 03 §(a.4)3 |
| I16 | **The poll is the source of truth, and every observation carries a freshness requirement.** No state is written only by a webhook path, and the engine must be correct if every webhook is lost. **Correct does not mean "a local read succeeded"**: a reply or suppression picture an hour old is not fresh enough to authorise a follow-up, so each observation class has a declared maximum age (§6.2), a write whose evidence is staler than that refreshes first, and **a failed refresh holds the write** (F6). **The refresh runs where a refresh can run**: inside the send *action*, immediately before `beginSend`, because an action may `fetch` and a mutation may not, so a quiet hour can never make a healthy system unsendable (round two F1) | note 04 §3.5, §6; note 05 §5.3; note 03 §(a) finding 3; review F6; round two F1 |

### 2.3 The governor is the root of trust

**One sentence of scope.** The governor answers one question: *may this seat perform this action
right now?* It does not choose who to contact, does not write copy, does not send. It owns the
budget, the clock, the lock and the halt, and it owns the audit record of every answer it gave
(note 02 §(e)).

**Two entry points over one body** (note 02 §(e.3)):

- **`peek(seat, action_type, at)`** is read-only, takes no lock, and is for planning, dry runs
  and reports.
- **`reserve(seat, action_type, our_action_id, at)`** runs **inside one mutation** and, on
  `allow`, writes the `reserved` action row **in the same transaction as the checks**. Nothing
  else may reserve.

**Three verdicts, not two: `allow`, `defer`, `halt`.** The distinction between a hard block and
a waitable soft block is what turns a governor into something a scheduler can plan against
(note 02 §(a) point 2). Budget and working hours throw immediately and are never slept on;
spacing and cooldown are waitable.

**The order of the gates, and why** (note 02 §(e.3)): group 1 kill switches and seat state
(final and free), group 2 the clock (cheap, and it sets a real next-eligible instant), group 3
the budget (the expensive query, so it goes after the cheap gates), group 4 health (invitations
only), group 5 rhythm (last, because it is the only group whose answer changes second by
second), group 6 the commit, which **re-evaluates groups 3 to 5 inside the same transaction**
because the caller may have decided on a `peek` taken minutes earlier.

#### The numbers, at 80 invitations per seat per week

Luka's accepted ceiling is 80 a week per seat (`decisions.md`, 2026-09-17 13:58;
`11-linkedin-heyreach.md` §4). Every row below is note 02 §(d), which re-verified each number
from source rather than carrying it over from the prior-art summary.

| Knob | Ship with | Hard stop | Evidence and credibility |
|---|---|---|---|
| **Invites per week, per seat** | **80**, true rolling 7 days, **minus observed human invites, minus a reserve of 8** | 90 | HeyReach help centre: *"around 100 connection requests to send per week"*. lemlist: *"LinkedIn caps invites at roughly 100 per rolling week"*. LinkedIn publishes nothing. **Medium.** This is the binding constraint |
| **Invites per day, per seat** | **16 configured max, drawn each day from 13 to 16.** `11-linkedin-heyreach.md` §4 says 15 a day against the same 80 a week; **this PRD follows note 02's 16**, which is exactly 80 over five weekdays, and records the divergence here rather than leaving two numbers live (S22) | 20 | Unipile's own 80 to 100/day is internally contradictory (80 a day for seven days is 560, not the 200/week on the same page). HeyReach's own help centre publishes both 200 actions/day and 40/day, live, today. **Medium** |
| **Messages per day, per seat** | **25** | 30 | lemlist enforces 30. At 80 invites/week and a 28.5% accept rate a seat produces about 23 accepts a week, two messages each, roughly 9 a day. **A cap of 40 can never bind on legitimate traffic; it can only fail to catch a bug.** 25 is 2.5x real need. **Medium** |
| **Profile views per day, per seat** | **30** | 50 | lemlist enforces 30. The two-call invite spends one fetch per invitation, so 16 invites costs 16 fetches. 88% margin over need. **Medium** |
| **Total actions per day, all types** | **100**, counting machine plus observed human plus withdrawals | 150 | lemlist: *"around 100-110 per day"*, the only all-types number from an enforcing vendor that is not self-contradictory. **Medium** |
| **Max pending invitations** | **alarm 250, stop sending 350** | 350 | LinkedIn (**High for the risk**) gives "too many outstanding invitations" its own restriction class with the longest published penalty, up to one month. Vendor numbers span 200 to 3,000 with no primary evidence (**Low for the number**). At 80/week, a 72% non-accept rate and a 21-day withdrawal age, **steady-state pending is about 170**, so 350 is a bug detector, not a policy |
| **Withdrawal age** | **21 days, 5 to 10 per session, oldest first, charged to the daily action budget** | never a bulk purge | Salesflow withdraws at 20 days; LinkedIn (**High**): *"After you withdraw an invitation, you won't be able to resend an invite to the same recipient for up to three weeks"*, and withdrawing does **not** lift an existing restriction. **Medium** |
| **Accept-rate floor** | **30% target. Below 25% freeze the ramp. Below 20% freeze the ramp *and* halve the drawn cap until the rate recovers. Below 15% halt.** Rolling 30 days, needs 30 invites of denominator, **and it does not gate a seat still in ramp**. **The cohort is every invitation the seat sent, withdrawn ones included** (round two F6): the only exclusion is immaturity, and maturity is a fixed rule that knows nothing about withdrawal, so clearing a backlog can never raise the measured rate. §6.7 carries the arithmetic. The three places that state this rule (here, §9.4's Slack text and §9.5's stop conditions) said three different things before this pass: halve, hold, and freeze. **This row is the one that binds, and it takes the strictest reading**, because account safety beats throughput (S7) | 15% | Expandi's published dataset: 28.5% average across **13,218,869 requests from 13,302 accounts**, May 2025 to April 2026. HeyReach requires above 20%. **Medium**, and the best-evidenced number in the corpus |
| **Quiet hours** | **Writes only, inside the campaign's own send window intersected with the seat's sanity range** (see below). Defaults when a campaign leaves the window blank: recipient-local **09:00 to 17:00, Mon to Fri**; the seat-local sanity bound is **07:00 to 23:00** in the seat's own zone, minus its holiday calendar. Open and close each jittered 30 to 45 minutes per day. **An empty intersection holds that row with a visible reason and never widens either side.** Reads unrestricted | no writes outside | Unipile says *"during working hours"* and never defines it. LinkedIn publishes **no hour-of-day rule and no weekend rule at all** (High confidence in the absence). The previous draft's 09:30 to 17:30 **seat-local** window was unworkable: both humans are in the UAE and 09:00 US Eastern is 17:00 or 18:00 in Dubai, so some cohorts had a narrow overlap and others none (F5, §7.5). **Medium**, and it is now `decisions.md` 2026-09-17 19:40 rather than a research output |
| **Gap between actions** | **Slots generated up front for the day** (see below), **90s absolute floor measured from the previous action's actual completion, never from its reservation** (round two F4), 400 to 1500 ms jitter on every outbound call, **never a constant** | 90 s | Unipile: *"Store all generated slots in your database"*. The decisive evidence is negative: the 601-request operator's 30-minute constant gap was itself the tell. **Medium** |
| **Daily quota randomisation** | **Draw the day's cap once per seat-local day from 80 to 100% of the configured max and persist it. Draw the window open offset 0 to 45 minutes. Never resume at exactly 09:30** | n/a | Waalaxy publishes the exact 80 to 100% band. Linked Helper uses 10%. InstaPy's `stochastic_flow` redraws the band itself (GPL-3.0, so design borrowed, not code). **Medium** |
| **Poll cadence** | **Relations: 4h cooldown, offset jittered, first page only, never a fixed hour. Invitations-sent: hourly at a randomised offset. Messages: hourly with an `after` cursor** | 4 relation calls/hour | Unipile: *"we do not recommend polling every hour or at fixed times, such as 8:00 AM daily"*, and its account-lifecycle page names non-randomised relation polling as **a documented cause of disconnection**. **Medium, and this one disconnects seats** |
| **Error cost multiplier** | **A rate-limit or provider error costs 5 against the day's bucket and pushes the next slot 120 s out.** Counted separately from real sends in the audit record | n/a | openclaw's own constants (`PENALTY_MULTIPLIER = 5`, `PENALTY_SPACING_BONUS_SEC = 120`). Justified by Unipile's own account-lifecycle page listing *"Too many request with reject code... (you need to handle error code and stop/adapt sequence)"* as a disconnection cause. **Medium, and note 02 flags the two constants as openclaw's own invention, unmeasured** |
| **Budget source** | **Unipile's own invitation and message history, folded into a local high-water-mark table** | n/a | printing-press's counting model, with its bug fixed: the endpoint it counts from is **pending-only**, so accepted invitations silently leave the denominator. **Medium** |
| **Checkpoint behaviour** | **Sticky halt of the seat's write lane, no automatic retry ever, page a human.** Un-halt is human-only and resumes at ramp week 1 | hard stop | LinkedIn (**High**) and PhantomBuster (**Medium**) agreeing |
| **Restriction recovery** | **The full stated period plus 48h of zero writes, then resume at ramp week 1, not at prior volume** | n/a | LinkedIn (**High** for the periods): first restriction a few hours, multiple in a day a few days, too many outstanding up to one month, *"this restriction typically lasts one week"* |

#### The cold-seat ramp

| Stage | Invites/day | Gate to advance | Source |
|---|---|---|---|
| **W1** | **5** | Accept rate at or above 25% for the stage, zero checkpoints and zero 429s in the prior 7 days | note 02 §(d); HeyReach's own schedule; `11-linkedin-heyreach.md` §4 (*"a cold seat ramps from 5 to 8 a day"*) |
| **W2** | **8** | same | note 02 §(d) |
| **W3** | **12** | same | note 02 §(d) |
| **W4+** | **16** (the configured max; the drawn cap is 13 to 16) | ramp complete, seat moves to `active` | note 02 §(d) |

**Reset rules, and they are deliberate.** Any halt, or **any pause longer than 5 consecutive
days with no writes**, resets the seat to W1. The evidence: lemlist states its ramp reset is
*"intentional"*, Expandi resets on a settings change, and a practitioner watched an account
*"go quiet for 3 weeks during a holiday push and immediately catch a restriction when we
resumed sends"* (note 02 §(d), §(e.5)). **Do not compress the ramp below four weeks.**

**Where this PRD departs from the prior-art governor table, and why.** Note 02 re-derived every
number and tightened five of them: messages 40 to 25, profile views 50 to 30, total actions 150
to 100, pending alarm/stop 400/500 to 250/350, and it added a ramp exemption to the accept-rate
floor. **This PRD follows note 02 in every case**, because note 02 read the three prior-art
governors as source rather than as summary, re-verified each vendor citation on 2026-09-17, and
found two live contradictions (HeyReach publishing both 200/day and 40/day; Unipile's newer page
having *removed* its only numeric gap guidance) that reduce how much weight those sources carry.
The one number this PRD does **not** change is 80 a week, which is Luka's accepted ceiling, not
a research output.

**One more divergence, flagged.** The prior-art table and note 07 §2.2 put withdrawals at 10 to
20 per session; note 03 edge case 2 asserts at most 20; note 02 §(d) says **5 to 10 and charged
to the daily action budget**. **Followed note 02**, because it is the only source that makes the
withdrawal sweep compete for the same budget as everything else, and a bulk withdrawal is
exactly the kind of operation that reads as a spike.

**And a withdrawal is an ordinary due step, not a job** (S33). §9.2 called it "its own weekly
schedule" and §3.6 declares four crons, none of which is that schedule, so the withdrawal had no
scheduler at all. The fix removes the missing job rather than adding a fifth cron: an enrollment in
`accept_window_closed` whose `withdrawDueAt` has passed gets `nextStepId: "withdraw"` and
`nextDueAt: withdrawDueAt`, and the tick picks it up on `by_seat_and_nextDueAt` exactly like a
message. **The 5 to 10 a session cap falls out for free**, because a day's slots are the day's
slots and a withdrawal competes for one, which is precisely what note 02 asked for. Oldest first
falls out too, because the queue is ordered by `nextDueAt`.

#### The send window is campaign configuration, and the governor intersects it per enrollment

**The rule** (`decisions.md`, 2026-09-17 19:40, Luka). The send window is not a global constant.
Every LinkedIn campaign row carries its own window, adjustable in the Campaigns tab, and the
governor evaluates that window per enrollment rather than per seat.

| Layer | Value | Who owns it |
|---|---|---|
| **The campaign's window** | `send_window_start`, `send_window_end`, `send_window_days`, all **recipient-local**. **Blank means 09:00 to 17:00, Mon to Fri** | The Campaigns tab row, read through the planner's sheet reader (WPU9) and mirrored onto the `campaigns` record (WPU2) |
| **The recipient's timezone** | Derived from the account's US state through the state-to-IANA lookup and **stored on the enrollment order** at dispatch, never re-derived at send time | The order, written once (WPU9) |
| **The seat's sanity range** | **07:00 to 23:00 in the seat's own IANA zone**, on its active days, minus its holiday calendar. This is a humane bound on a UAE-based account, not a targeting rule | The seat document, never the campaign |
| **What the governor does** | Intersects the campaign's window, evaluated in that recipient's zone, with the seat's sanity range for that date; jitters open and close; draws the day's slots inside the **narrowest** intersection the day's queue actually needs | `governor.ts` (WPU1) |
| **An empty intersection** | The row is **held with a visible reason**, `govern:no_window_today`, counted per cohort in the daily report | the ledger, not a silent skip |

**Three consequences, each a requirement.**

1. **A recipient timezone is a field, not an inference.** It rides on the enrollment order. It is
   never a silent fallback to the **seat's** zone, which is the same posture §2.5 takes on a missing
   seat timezone.

   **Where the zone actually comes from, which the previous draft never said** (G1). There is no
   state-to-IANA lookup anywhere in this repo today, and the state itself comes from the
   **company's** `primary_location` in Attio (`01-crm-schema.md`), an enrichment field that is not
   always populated. So the lookup is new code with a named home and three rules:

   | # | Rule | Why |
   |---|---|---|
   | a | **`tools/linkedin/timezones.py` is the source and `convex/timezones.ts` is a mirror**, with a test on each side that fails if they differ, exactly as `reasons.py` and `reasons.ts` already work (§3.2). Both are WPU1's files | Python writes the zone onto the order; the governor evaluates the window. Two languages, one table, or it drifts |
   | b | **A state that spans two zones resolves to its westernmost zone.** Fifteen states do: Alaska, Arizona, Florida, Idaho, Indiana, Kansas, Kentucky, Michigan, Nebraska, Nevada, North Dakota, Oregon, South Dakota, Tennessee and Texas. Arizona is `America/Phoenix`, a real IANA zone with no daylight saving, never a fixed offset | Westernmost is the conservative direction: it starts the window later, so a recipient who is really in the eastern half is contacted later in their own day rather than before it opens. The opposite choice can send at 08:00 the recipient's time |
   | c | **A missing or unmappable state defaults to `America/Los_Angeles`, flagged and counted, not refused.** `enrollments` records `recipientTzSource` as `state` or `default` and the daily report prints the default count per campaign | This is the one rule this pass changed from a refusal, and §13.4 flags it for Luka as a posture change (G1). At a Dubai seat the Pacific window is 20:00 to 23:00 Dubai, which is 12:00 to 15:00 Eastern, 11:00 to 14:00 Central, 10:00 to 13:00 Mountain and 09:00 to 12:00 Pacific. **It is provably inside every continental-US recipient's own 09:00 to 17:00 window**, so the default cannot send out of hours for anyone. Refusing instead would silently drop every lead whose company has no enriched location, which is a volume hole nobody would see |

   **A non-US or unknown-country recipient is still a pre-flight refusal**, because rule (c)'s proof
   only holds across the continental US.
2. **An unsendable row never blocks a sendable one.** The tick takes the oldest row that is
   eligible *right now* on `by_seat_and_nextDueAt`, skipping rows whose intersection is currently
   empty, so one Pacific lead cannot stall a queue of Eastern ones. A skipped row is late and
   reported, never re-anchored (§5.4).
3. **A feasibility check runs before the governor is finalised**, over the actual target states
   rather than an example. The worked table is §7.5, and it is what makes the Mountain and Pacific
   answer a decision rather than a surprise.

**Validation at campaign definition time.** A campaign is refused only when its window is empty
against **every** recipient zone its own targeting can produce. A window that merely narrows some
cohorts is accepted, because narrowing is the designed outcome and the hold is per enrollment.

### 2.4 Kill switches

Four layers, ordered by how fast an agent can pull them (note 04 §3.6; note 02 §(e.6)):

| # | Switch | Effect | Latency | Reaches |
|---|---|---|---|---|
| 1 | `control pause` (global) | Zero writes on every seat. **Reads keep running**, because losing the accept and human-activity picture the moment we stop is exactly backwards: reconciliation is not outreach | one tick, 5 minutes | every seat |
| 2 | `control seat-pause <id>` | Zero writes on one seat, reads continue. **More than 5 days paused means it resumes into ramp W1** | one tick | one seat |
| 3 | `control dry-run` | Every step runs, only the network write is skipped, and a full run report is still produced with `applied: false`. **This is the rehearsal switch and it is what makes the swarm safe to iterate** | one tick | every seat |
| 4 | The dashboard's **Pause deployment** | No function calls at all, crons skipped. **It queues scheduled jobs rather than cancelling them, so they all fire on Resume**: always engage layer 1 first and never Resume with it cleared (section 3.9) | immediate | the whole deployment |

Three rules on the kill switch itself (note 02 §(e.6)):

- **It is not reachable from application code.** A kill switch the engine can clear is not a
  kill switch. A human flips it through the `control` verb, which writes the row.
- **It is read fresh on every decision, never cached.** If the store is eventually consistent,
  the switch is read from a strongly consistent path or that store is not used for this row
  (note 02 §(e.8)).
- **It records who set it, when, and why.**

**Un-halting is deliberately annoying** and is a separate act from un-pausing: a named human, a
recorded reason, and the seat comes back at ramp W1, never at its pre-incident volume
(note 02 §(e.1), §(e.6); note 07 §2.3 step 7).

### 2.5 What "fail safe" means at every layer

| Layer | Ambiguous or broken state | Safe direction | Why that direction | Source |
|---|---|---|---|---|
| **Kill switch read** | Store unreachable | **Halt** | A stop that does not stop is the worst failure in the system | note 02 §(e.8) |
| **Budget count** | Rolling query fails or is stale | **Refuse the send** | An over-count under-sends by one; an under-count breaches a LinkedIn cap | note 04 §3.3 step 2; note 02 §(e.3) |
| **Budget reservation** | Worker dies between reserve and call | **The reserved row keeps counting against the budget** until the orphan sweeper resolves it against Unipile | Conservative by default; the alternative is a count that is silently low | note 02 §(f.5) |
| **A write that timed out** | 504 or `errors/request_timeout` on a **write** category | **`indeterminate`: charge the budget, never retry until verified** against the read side | Failing open double-sends; failing closed undercounts. Charging and verifying is the only correct answer. This is the exact bug the public 601-request run died on | note 02 §(a)3, §(e.6); note 03 §(a.2); note 04 §3.3 |
| **A read that timed out** | 504 on `profile_read` or a poll | **An ordinary failure, cost 0, retry normally** | Over-applying the indeterminate rule stalls the queue. openclaw's `isIndeterminateSend` is deliberately narrow and this narrowness is correct | note 02 §(b.1), §(f.5) |
| **Reply / do-not-contact check** | Store error on the lookup | **Fail closed: stop the row with a ledger code** | YALC fails open here on purpose, so a database blip messages someone who told you to stop. Freezing the tracker is exactly what should happen | note 02 §(b.2), §(f.8); note 03 §(a.4)3 |
| **Timezone** | Missing or invalid seat timezone | **Raise at seat creation**, never fall back to host time | openclaw falls back with a warning, which is right for a plugin and wrong for a governor: a silent fallback to the server's zone is how a seat sends at 03:00 its owner's time | note 02 §(f.3) |
| **Window arithmetic** | Overnight windows, holidays, DST | **Walk one minute at a time over an eight-day horizon** and return null (which raises) if nothing opens | Closed-form arithmetic is ugly and wrong for these cases; 11,520 iterations of a pure function is the right trade | note 02 §(e.5); openclaw `pacing.ts:176-179` |
| **Seat health unknown** | Account status not readable | **Treat as not `running`: no writes** | A seat whose health we cannot read is a seat we cannot pace | note 01 §3.3; note 02 §(e.1) trigger 1 |
| **Webhook** | Endpoint down, shared secret wrong, event lost | **Nothing breaks, because no state is written only by a webhook.** A bad shared-secret header is a 401 and nothing is written; a lost event is picked up by the next poll | v1 has no dead-letter queue, **no resend endpoint, and no delivery log at all** (`/webhooks/conversations/` is v2-only, unreachable with our key), so a lost event is permanently lost from Unipile's side. The poll is the recovery path by design | note 04 §3.5; note 05 §3, §6.1; decisions.md 2026-09-18 13:43 |
| **Duplicate webhook** | Same event delivered twice | **Dedupe on the Event Object `id` in front of any side-effecting logic**, not just in front of a database insert | A duplicate `relation.new` that slips past a naive INSERT guard can still re-trigger a "send message 1" action if the dedupe check is in the wrong layer | note 05 §6.5 |
| **Copy** | An unrendered `{{variable}}`, a missing hook, an over-length note | **Refuse the send and raise.** A missing hook on a hook lane excludes the person entirely | Unipile performs no substitution: whatever string we pass is what a real prospect reads | note 06 §3 |
| **Two workers** | Overlapping slot runs, a deploy mid-flight | **The mutation is the critical section, and the fence token rejects a zombie action's late write** | Serializable mutations mean the second reserve conflicts and is re-run, and the fence means an action that wakes after its event moved on writes nothing. A bare TTL lock closed neither | note 02 §(e.6); note 08 §1.9, §9.1 |
| **Everything else** | A bug in the caller, a retried queue message, a `while True` with a swallowed exception | **Bounded by data, not by code correctness.** The governor is the only thing that can spend budget and it spends it transactionally against a durable count, so the caller's loop rate is irrelevant | note 02 §(f.1); note 04 R13 |


---

## 3 · Architecture

### 3.1 The runtime, and why

**Chosen: Convex.** One Convex deployment owns the governor, the seat lifecycle, the sequence
state, the slot scheduling, every Unipile call, the webhook ingress, the polls, message storage
and a small Attio mirror. Python keeps the planner, the routing, the hooks, the copy parsing, the
rendering with its no-brace gate, the ledger and the reason vocabularies, and the
`UnipileProvider` facade, which hands Convex fully rendered enrollment orders over HTTP and reads
status back. Attio stays the system of record for people, companies, enrollments and activities
(`decisions.md`, 2026-09-17 18:35).

**This supersedes note 04 §6**, which scored three candidates and recommended one Python Lambda
with EventBridge Scheduler and DynamoDB. Note 04 was not wrong on its own terms; the decision
changed the terms. Six reasons, each tied to a verified platform fact in note 08 rather than to a
preference:

| # | Reason | The fact behind it | Source |
|---|---|---|---|
| 1 | **The reserve is a real transaction**, not a hand-rolled lock protocol | Mutations are ACID under optimistic concurrency control, with "true serializability", and a conflicting mutation is re-run automatically | note 08 §1.1, §1.2 |
| 2 | **One write in flight per seat falls out of the data model** | Two reserves on one seat both patch the seat document, so the second conflicts and is retried. There is no lease protocol to get wrong | note 08 §1.9, §9.1 |
| 3 | **Per-slot scheduling is native** | `ctx.scheduler.runAt` per pre-drawn slot, scheduled atomically with the mutation that drew the day; if the mutation rolls back, nothing is scheduled | note 08 §1.10, §2.1 |
| 4 | **The webhook lands first-party, one hop, verified on raw bytes** | HTTP actions at `<deployment>.convex.site`, `await request.text()`, Web Crypto in the default runtime, no cold start | note 08 §3.1, §3.5, §3.9 |
| 5 | **A deploy cannot wipe a secret** | Variables declared in `convex/convex.config.ts` are validated at deploy time, and environment is deployment state, not deploy payload | note 08 §4.8, §4.9 |
| 6 | **The dashboard is the operator view**, so there is no console to build | Data, Functions, Logs, Schedules and Deployment Settings, plus `npx convex run` and `npx convex logs` for the swarm | note 08 §7.1, §7.2 |

**What it costs, stated plainly, so nobody discovers it mid-build.**

- The governor is **re-implemented in TypeScript, not ported**. That is real work, it is why WPU1
  is first, offline and the largest package, and it is the one place where note 04's "testing
  favours the language the fixtures are in" argument still bites.
- Convex crons are **UTC only** (note 08 §2.12). Seat-local business hours therefore live in the
  day plan, never in a cron. Note 04 counted DST-aware cron as a point for EventBridge; the
  answer is that the day plan already had to own windows, jitter and holidays, so nothing moved.
- **Scheduled actions are at most once** and are never retried by Convex (note 08 §1.11). That is
  the correct pairing for a vendor with no idempotency key, and it means recovery is our
  reconciler, not a retrier. `@convex-dev/action-retrier` is explicitly **not** used on the send
  path.
- On the Free and Starter class only **8 scheduled jobs run at once** (note 08 §2.3). This is the
  tightest number in the platform and section 3.6 budgets against it.
- There is **no native TTL** (note 08 §5.5). The sweep is ours, and it is WPU2.

**Plan, region and the standard stack.** Starter, not Free, from day one: same hardware and same
included amounts, but Free stops writes when a cap is hit while Starter bills the overage, and an
engine that silently stops mid-month is exactly the failure the kill switch exists to prevent
(note 08 §7.7, §8.6, §10). Region US East, fixed at creation and not movable (note 08 §5.11).
Expected bill at our volume is $0. **Non-goal 1.3's "no Convex, no second runtime" row is
withdrawn** by the 18:35 decision and replaced by the boundary in 3.2; the repo's standard stack
(Convex, `tools/CLAUDE.md`) now covers this tool too, and the deviation that needed explaining has
gone away rather than grown.

**Deployments.** Dev is `fine-ladybug-452` (team Nairon, project gtm-hub, US East), recorded in
the git-ignored `.env.local`. Production is a separate deployment reached with
`CONVEX_DEPLOY_KEY` in `.env`. The repo root holds `package.json` and `convex.json`, and
`convex.json` points at `tools/linkedin/convex/`, so **every `npx convex` command runs from the
repo root** (`tools/linkedin/CLAUDE.md`).

**Two rules carried over from the Lambda design, because they were right about operations and not
about AWS** (note 04 §6):

- The control surface is a **named verb**, never a raw incantation:
  `npx convex run control:pause '{"scope":"global","by":"luka","reason":"..."}'`.
- A deploy must never be able to ship without a secret. On Convex that is stronger than the
  import-time assertion note 04 proposed: `convex.config.ts` declares the variables and the deploy
  fails (note 08 §4.8).

### 3.2 Components and the Python/Convex boundary

**The boundary, in one sentence.** Python decides *who* gets contacted and *what the words are*;
Convex decides *whether, when and how* the action happens and performs it.

**Convex, under `tools/linkedin/convex/`:**

| Component | Module | Responsibility | Never does | Source |
|---|---|---|---|---|
| **Governor, pure** | `governor.ts`, `pacing.ts`, `timezones.ts` | `decide(seat, actionType, now, windows, control)` as a pure function over plain inputs: six gate groups in the stated order, three verdicts, the drawn cap, the slot draw, the window and holiday walk, the accept-rate floor, the penalty cost. `timezones.ts` is the state-to-IANA lookup and the feasibility check (G1). No `ctx`, no clock, no `fetch` | Never touches the database, the network or the clock | note 02 §(e); note 08 §8.2 |
| **Governor, wrapped** | `tick.ts` | `peek` as an `internalQuery` (read-only, `now` passed in) and the reserve path inside `tick.runSlot`. Writes one `decisions` row for every answer | Never calls Unipile | note 02 §(e.3). **The previous draft named a `reserve.ts` that no work package owns**; the wrapper lives in `tick.ts`, which WPU4 does own (S20) |
| **Schema and control** | `schema.ts`, `control.ts` | The **fifteen** tables of 3.3 with validators and indexes; `pause`, `resume`, `seatPause`, `seatResume`, `setDryRun`, `halt`, `release`, `status` | `control` is the only write path to a pause or a halt | note 08 §9.5 |
| **Slot planner** | `plan.ts` | `drawDay` (insert-if-absent per seat-local date), `drawAllSeats` (the 30-minute safety cron), `cancelOpenSlots`, re-draw with a new `revision` | Never sends | note 08 §9.2 |
| **Tick** | `tick.ts` | `runSlot`: one slot run is one `internalMutation` that reads control, picks the due enrollment, calls `decide`, inserts the `reserved` event, consumes the slot, bumps the fence, schedules the send | Never `fetch`es | note 08 §9.1 |
| **Send** | `send.ts` | The one `internalAction` on the write path: per-call jitter, one `fetch`, then `record` | Never decides pacing, never writes directly | note 08 §9.1 |
| **Transport** | `unipile.ts` | A thin `fetch` wrapper over Unipile **v1** (`UNIPILE_DSN + /api/v1`, `X-API-KEY` header, `account_id` as a query param on GET/DELETE and a body field on POST) and `errors.ts`, the closed error taxonomy with its four control-flow classes | No retries of its own, no policy | note 01 §3.1; note 03 §(a.3); decisions.md 2026-09-18 13:43 |
| **Sequence** | `sequence.ts` | The per-lead state machine, due-step computation, the write-ahead outbox claim, the verifier, the nine stop rules | Never decides pacing; asks the governor | note 03 §(c) |
| **Poll and reconciler** | `poll.ts`, `detect.ts`, `reconcile.ts` | `poll.ts` pages the three polls seat by seat inside one action and **calls the reconciler on the same pass**, which is the only thing that runs it: there is no reconciler cron and no process start-up on Convex (G9). `detect.ts` is the join by `providerId` and the accept-source ranking; `reconcile.ts` is the maybe-sent resolver, the high-water-mark fold, the seat-health refresh, the Attio mirror repair and the lag and loss instrumentation | Never sends | note 05 §5; second pass G9 |
| **Webhook** | `http.ts`, `events.ts` | The `httpAction` that verifies on raw bytes and the receipt mutation that dedupes and defers | Never branches a sequence inline | note 08 §9.3 |
| **Seats** | `seats.ts` | Connect, reconnect, checkpoint handling, health reads, `governState` transitions | Never solves a checkpoint automatically | note 01 |
| **Attio mirror** | `attio.ts` | The section 8.1 transition table, written from the `record` mutation through a scheduled action | Never the system of record | note 07 §3 |
| **Orders** | `orders.ts` | The idempotent upsert on the deterministic `orderKey` and its immutable order hash, the lookup route, the cancel mutation **and its cancellation tombstone**, and the order-time dedupe of §5.7 against `by_personId_and_state` | Never sends, never decides pacing | review F8; second pass G6; round two F5 |
| **Suppression** | `suppression.ts` | `record` (the push receipt and the refresh writer, monotonic on `observedAt`), `readFor` (what `beginSend` inspects) and `refreshForPerson`, the **one Attio read `send.run` makes inline before `beginSend`** when the stored answer is staler than §6.2's budget. It is a helper the action calls, not a scheduled job, so it spends none of the eight concurrency slots | Never sends, never decides pacing, never clears a local hold | round two F1, F2 |
| **Report and alerts** | `report.ts`, `alerts.ts` | The per-run ledger document and the daily roll-up query behind `GET /report/daily`; `alerts.ts` posts to Slack | Never writes a git file | `tools/CLAUDE.md` |
| **TTL sweep** | `sweep.ts` | Deletes by `expiresAt` across the six expiring tables in bounded batches | Never deletes from a table with no `expiresAt` | note 08 §5.5 |
| **Crons and env** | `crons.ts`, `convex.config.ts` | Four crons (3.6) and the six typed environment variables (3.7) | | note 08 §2.12, §4.8 |
| **Test-only** | `fakeUnipile.ts`, `ops.ts` | The fixture response table the tests install as `fetch`; the two race probes WPU11 runs on the dev deployment | Never imported by a non-test module on a real path | §3.10, §11.2 Q19, Q20 |

**Python, unchanged where it can be:**

| Component | Module | Responsibility |
|---|---|---|
| **Provider facade** | `tools/ingest/unipile_provider.py` | `UnipileProvider` satisfying `SendingProvider` verbatim, registered in `provider._REGISTRY` as `unipile`, chosen per campaign row by column L `channel`, never by `SENDING_PROVIDER` |
| **Engine client** | `tools/linkedin/engine_client.py` | `urllib` over the ten facade routes with the `x-engine-key` header, retrying only on the deterministic `orderKey`. No SDK, no deploy key |
| **Rendering** | `tools/ingest/render_linkedin.py`, `copy_doc.py` | The four rendering rules, the post-render no-brace gate, the two-point length check, `normalizeOutboundText`, deterministic variant assignment |
| **Daily roll-up** | `tools/linkedin/daily.py` | Pulls `GET /report/daily` and writes `tools/linkedin/runs/<date>-daily.json`, committed |
| **Reused unchanged** | `ledger.py`, `report.py`, `reasons.py`, `attio.py`, `account_state.py`, `normalize.py`, `events.notify_slack` | The ledger law, the closed vocabularies and the CRM client stay exactly as they are |

**The seam: ten facade routes plus one webhook route.** All eleven are declared in
`convex/http.ts` and served at `https://<deployment>.convex.site` (note 08 §3.1). **The previous
draft listed five and the `SendingProvider` Protocol does not fit in five** (F9): `campaign()`,
`campaigns()` and `activate()` had nowhere to go against an engine-owned campaign store, and
§5.6's rule 5 needs fresh do-not-contact information rather than a local database read standing in
for Attio.

**This pass changed which ten** (S30, G14), not how many. `GET /status` is **removed**: it
duplicated `npx convex run control:status`, which §3.8 already names as the operator surface, and
nothing in Python called it. `PUT /campaigns/{campaignId}` is **added**, because §3.3 calls the
`campaigns` table a mirror of the Campaigns tab and no route wrote it. And `GET /suppression`
became `POST /suppression`, a push, because the read direction was unimplementable inside a
mutation. **Nine of the ten are needed before the first real prospect is invited in §9.5 stage 1**;
`GET /orders/holding` only binds once a second campaign is live, and it ships with the rest rather
than being deferred for half a day's saving.

**The method-to-endpoint contract.** This table is the contract, and it is written and agreed
**before WPU9 opens**. Every row names what happens when the answer does not arrive, because that
is the column the previous draft did not have.

| Protocol method | Route | Request | Response | Uncertainty handling |
|---|---|---|---|---|
| `campaigns()` | `GET /campaigns` | none | every row of the engine's own `campaigns` table (3.3): `campaignId`, `name`, `channel`, `seatId`, `live`, `sendWindow`, `status` in our normalised vocabulary | A read. Retry freely. A failure is a pre-flight refusal, never a guess |
| `campaign(id)` | `GET /campaigns/{campaignId}` | none | one campaign plus its step shape: `stepId` and `delay_after_days`, always days to wait **after** that step, last step 0 | as above |
| `activate(id)` | `POST /campaigns/{campaignId}/activate` | `{ live, by, reason }` | the campaign after the flip, with `changed: true|false` | **Idempotent by content.** A repeat with the same body returns the same state and `changed: false`. An unknown outcome is resolved by re-reading `GET /campaigns/{campaignId}`, never by flipping again blindly |
| `add_lead` / `add_leads` | `POST /orders` | one or more fully rendered orders, each carrying a **deterministic `orderKey`**, the recipient timezone, and the campaign's window | `{ orderKey, enrollmentId, created: true|false, state }` per order | **A definite rejection and an unknown submission are different answers** (F8). A 4xx carrying a code from the closed list is definite: the caller may roll that enrollment back to `Never sent`. A timeout, a 5xx or a dropped connection is **unknown**: the enrollment is **held**, and the caller retries the same `orderKey` or reads it back until a definite answer exists |
| (resolve an unknown) | `GET /orders/{orderKey}` | none | the order's current state, or **404 meaning `not_present_yet`** | **A 404 is not proof that the order was never accepted** (round two F5). The original `POST /orders` can still be executing while the lookup runs, so a read showing absence does not stop a concurrent, already-issued create from committing a second later. **A 404 therefore keeps the submission held**, and the only resolution is to retry the same immutable order under the same key until a definite answer exists. To abandon an uncertain submission instead, the operator posts `POST /orders/cancel` with that `orderKey`, which writes a **cancellation tombstone** the create mutation checks atomically, including when no enrollment exists yet |
| (write the mirror) | `PUT /campaigns/{campaignId}` | the Campaigns-tab row: name, seat, live, window, steps, variant, `note_requires_hook` | the campaign after the upsert, with `changed: true\|false` | **Added by this pass** (S30). §3.3 calls `campaigns` "a mirror of the Campaigns tab row" and the previous contract had no route that writes it, so `create_campaign`, `rename_campaign`, `update_campaign` and `set_sequence` had nowhere to land. Idempotent by content, like `activate` |
| `campaigns_holding` | `GET /orders/holding` | **person ids**, not emails | which enrollments already hold them, for the pre-flight gate | A read. **The Protocol's signature is `campaigns_holding(emails)` and the engine holds no email**, so the Python facade resolves email to `personId` against Attio before the call and the engine answers on `by_personId_and_state` (G6). The same translation covers `pause_lead(cid, email)` and `unsubscribe_lead(email)` |
| `pause_lead` / `unsubscribe_lead` / (abandon an uncertain submission) | `POST /orders/cancel` | `orderKey` or `enrollmentId`, plus a code from the closed list | the enrollment's terminal state, or `tombstoned` when no enrollment exists yet | Idempotent on `(orderKey, code)`: a cancel delivered twice is one cancellation. **A cancel for an `orderKey` with no enrollment writes a cancellation tombstone rather than 404-ing**, and the create mutation reads that tombstone in the same transaction it would create the enrollment, so a create that lands after the cancel is refused with `sequence:order_cancelled` instead of resurrecting the order (round two F5). **Late positive delivery evidence for a cancelled sequence is recorded as a fact and never restarts it** (F3) |
| suppression push | `POST /suppression` | every `do_not_contact`, unsubscribe, cross-channel email reply and open email-channel window Python knows about, each as an **explicit per-person `clear` or `suppressed` verdict** with the `asOf` of the Attio read behind it | `{ accepted, applied, rejectedAsStale, asOf }` | **Direction reversed by the second pass** (G14), **and given a liveness path by round two** (F1). Python pushes suppression on every dispatch and every event-ingress write, and the engine stores each verdict with its `observedAt`; an update carrying an older `observedAt` than the stored one is **rejected, not applied**. Because a push-only interface goes stale during an ordinary quiet hour, **the send action refreshes a stale person itself, from Attio, immediately before `beginSend`** (§3.4 step 3): an action may `fetch`, which is what made `GET /suppression` unimplementable inside the mutation. `beginSend` then reads the stored verdict and **fails closed** on anything that is not an explicit `clear` inside the §6.2 budget, stopping the row with `sequence:suppression_stale` (invariant I15). **Absence of a row is `unknown`, never `clear`.** **The payload also carries the person's open email-channel window**, which is the only way the engine can see the one-channel-per-person-per-14-days rule at all (G6) |
| `analytics` | `GET /report/daily` | a date | yesterday's ledger: per seat `arrived = passed + stopped`, every stop id and reason, budget consumption, maybe-sent rows, seat health, accept lag, webhook loss | A read |
| the webhook | `POST /unipile` | Unipile's v1 body, no HMAC signature | **200 for every authenticated delivery**, the outcome in the body (`fresh`, `duplicate`, `ignored:<reason>`, `handler_error`); 401 only for a missing or wrong secret. Unipile retries any answer that is not exactly 200, so a 202 would buy a pointless redelivery (WPU15) | v1 does not sign deliveries. Ingress verifies a shared-secret header we set on registration, constant-time, instead (decisions.md 2026-09-18 13:43; §3.5) |

**Three rules on `orderKey`, all enforced server side** (F8, round two F5).

- **It is deterministic**, computed by Python from content it already holds:
  `sha256(campaignId, personId, seatId, stepBodyHashes)`. A retry after an unknown outcome
  reproduces it exactly with no stored state, which is the only thing that makes the retry safe.
- **Reuse with different immutable content is a 409, never an overwrite.** The comparison is against
  a stored **immutable order hash**, `orderImmutableHash`, written on the enrollment at creation and
  never patched (§3.3), so the check is a field comparison rather than a re-derivation. The same key
  carrying a different campaign, person, seat or body hash is a bug in the caller, and quietly
  accepting it would let a retry send different words than the first attempt.
- **A cancellation tombstone beats a late create.** `orders.create` reads `orderTombstones` by
  `orderKey` in the same transaction that would insert the enrollment. A tombstone present means the
  create is refused with `sequence:order_cancelled` and nothing is written, which is what makes
  abandoning an uncertain submission safe even when the original `POST` is still in flight.

**A refinement of note 08 §9.6, flagged.** Note 08 counted `/unipile` among the five. This PRD
separates them: the facade routes are guarded by a shared secret Python holds, `/unipile` is
guarded by Unipile's HMAC and holds no secret of ours, and the two are built by different work
packages (WPU9 and WPU6).

**What the facade credential can and cannot do** (F9). `x-engine-key` can read every route above
and can create, look up, cancel and activate orders and campaigns. **It cannot pause, resume, halt
or release a seat, cannot write the control document, and cannot deploy anything.** The control
surface is `npx convex run control:<verb>` from a human's machine and nothing reachable with the
shared secret writes to it. Rotation is one line in `.env` plus one `npx convex env set`; the key
is read per request, so the old value stops working the moment the new one lands, and the key is
never logged.

**Why a secret header and not the Python Convex client.** `pip install convex` with
`set_admin_auth(deploy_key)` would remove the router, but a deploy key is a full-access admin
credential and would then live in the Python runtime and in `.env`. The facade keeps that key on
Luka's machine and in CI only, and the ingest pipeline's precedent is already a shared-secret
header on a first-party endpoint (note 08 §6.12, §9.6). If a deploy key turns out to be scopeable
to "run these functions only", this reverses (open question Q22).

**Where the reason vocabulary lives, and why it is in two places.** The closed stop vocabulary is
Python law (`tools/CLAUDE.md`) and the ledger that enforces it is Python. Convex needs the same
codes to stamp its rows. The rule: **`tools/linkedin/reasons.py` is the source**, and
`tools/linkedin/convex/reasons.ts` is a mirror whose only job is to be identical. A test on each
side fails if the two lists differ, and a new code is added to the Python file first, always.
Section 3.8's `govern:`, `select:`, `outbox:`, `send:`, `record:`, `events:` and `sequence:`
vocabularies are unchanged.

### 3.3 Data model

Note 04 §7 was the storage design and is superseded on **mechanism**. Note 02 §(e.2) is the
governor spec and is still authoritative on **policy**, including what a count is computed from.
The four reconciliations recorded in the previous draft all stand and none of them was about
DynamoDB:

| Question | Followed | Why, unchanged |
|---|---|---|
| Where does a count come from? | **Note 02** | Timestamped `actionEvents` rows summed over a true rolling window. Day buckets are "an entire class of clock bug". `li_budgets` stays dropped |
| Do human-sent invitations count? | **Note 02** | Yes, `source: "human"` rows folded from the hourly poll into the high-water mark. Two humans share these seats |
| Is the gap drawn at send time or planned? | **Note 02** | Slots for the whole day drawn up front and persisted. On Convex each slot is additionally one `runAt` job |
| How many enrollment states? | **Note 03** | The finer set with the `*_sending` write-ahead states, which are what prevent the double send |
| What is a seat's state? | **Both, as two fields** | `unipileStatus` is what the vendor reports, `governState` is what we allow |

**Fifteen physical tables for thirteen logical ones.** The thirteen logical tables are seats, the
actions spine, observed invitations, day plans, the outbox, the enrollment runtime, threads and
messages, webhook receipts, control, the per-run ledger, **campaigns**, which the first review
added because Unipile has no campaign object and the provider Protocol needs one (F9), and the two
round-two additions below. **The second pass corrected twelve-for-ten to thirteen-for-eleven** (S2);
**round two adds two more, each because a required representation had no declared home** (F2):

- **`suppressions`**, one row per person, holding an explicit `clear` or `suppressed` verdict with
  the `observedAt` behind it (round two F1). It cannot live on `enrollments`, because a push arrives
  for people who have no enrollment yet and a person can hold enrollments on several campaigns, and
  it cannot be an absence, because "checked and clear" and "never checked" must be different answers.
- **`orderTombstones`**, one row per abandoned `orderKey` (round two F5). It cannot live on
  `enrollments`, because the whole point is that the create mutation can check it **when no
  enrollment exists yet**.

**A new table needs a paragraph here, exactly like the fourth index does.** Anything added without
one is a bug in the schema. Two exist for reasons that are Convex's,
not ours: the day plan's slot list becomes **its own `slots` table**, because a document is capped
at 1 MiB and 8,192 array elements and because each slot must carry a cancellable scheduler job id
(note 08 §5.6, §2.1); and the governor's **`decisions`** audit record keeps its own table, as it
did in the DynamoDB draft, because invariant I2 demands one row per call to `decide()`.

**Three merges were examined in this pass and none of them holds** (S36). `decisions` into `runs`:
they are 1:1 on a slot run and 1:N on a poll run, which fans out one decision per seat per poll
type, so a merge would either lose rows or denormalise the ledger. `observedInvitations` into
`actionEvents`: the spine is append-only costed rows keyed on `chargeAt`, the high-water mark is
an upsert keyed on `(seatId, invitedUserId)` whose `firstSeenAt` is never updated (I11), and one
table cannot be both. `slots` into `dayPlans` as an array: the array cap is irrelevant at 16 slots
a day, but every cancellation would rewrite the whole plan document and the per-slot scheduler job
id has to live somewhere addressable. **The count was wrong; the shape is right.**

Rules that apply to every table (note 08 §5.1, §5.3, §5.5):

- Every field carries a validator. Schema validation is on, so a wrong insert fails at the write,
  not at a read three days later.
- Every table is queried through a named index, never through a filter over a scan. Index fields
  are queried in the order they are declared, and index names spell out their fields.
- `_id` and `_creationTime` are added automatically and `_creationTime` is appended to every
  index, so no table declares its own creation-time field.
- No table carries more than three indexes, **with exactly one named exception**: `enrollments`
  carries four, because `by_personId_and_state` is what lets `POST /orders` refuse a duplicate
  person at acceptance time and lets `GET /orders/holding` answer without a scan (G6). Each index
  is priced as another copy of the table, and at a few thousand enrollments a fourth copy is
  nothing. **A second exception needs a line here, not a quiet addition.**
- **Six tables carry `expiresAt` and a `by_expiresAt` index**, because there is no native TTL:
  `messages` (12 months), `webhookReceipts` (30 days), `decisions` (90 days), `runs` (90 days),
  and, added by this pass, `dayPlans` and `slots` (90 days), which are pure scheduling residue that
  nothing reads once superseded and which previously grew for ever with no rule at all (S3, G8).
  **The previous draft said "three tables" and named a `by_expires` index that no table declares.**
- **What is kept for ever, named exhaustively** (G8, extended by round two F1 and F5): the actions
  spine `actionEvents`, the `outbox`, `observedInvitations`, `enrollments`, `seats`, `campaigns`,
  **`suppressions`** and **`orderTombstones`**. The first three are Luka's 18:35 decision;
  `enrollments` is the audit trail §9.6 commits to keeping; `seats` and `campaigns` are
  configuration; `suppressions` is the one §9.6 already promises to keep indefinitely, because *"a
  person who objected is never re-enrolled years later because their record was archived and lost
  its flag"*; and a tombstone that expires is a tombstone that lets a cancelled order come back.
  **Everything not on one of these two lists is a bug in the schema, not an oversight in the
  sweep.**

#### `seats`

Two to five documents, always read whole.

```ts
seats: defineTable({
  seatId: v.string(),                                   // our id, e.g. "mahan-throwaway"
  unipileAccountId: v.string(), owner: v.string(), label: v.string(),
  unipileStatus: v.union(v.literal("running"), v.literal("errored"), v.literal("disconnected"),
                         v.literal("degraded"), v.literal("partial"), v.literal("paused")),
  isLocked: v.boolean(),                                // Unipile has blocked API access. Hard stop
  governState: v.union(v.literal("provisioning"), v.literal("ramping"), v.literal("active"),
                       v.literal("paused"), v.literal("halted"), v.literal("retired")),
  connectPhase: v.optional(v.union(v.literal("auth_link_sent"),  // §4.3 axis 1's `connecting`
                                   v.literal("needs_checkpoint"))),
  checkpointType: v.optional(v.string()),               // 2FA | OTP | IN_APP_VALIDATION | CAPTCHA | PHONE_REGISTER
  connectIntentExpiresAt: v.optional(v.number()),       // the 5-minute intent clock (note 01 §1.2)
  rampStage: v.number(), rampStageStartedOn: v.string(),// 1..4, seat-local date
  timezone: v.string(),                                 // IANA. "UTC+2" raises at seat creation
  holidayCalendarId: v.optional(v.string()),
  activeDays: v.array(v.number()),                      // default Mon..Fri
  caps: v.record(v.string(), v.object({                 // invite | message | profile_view | withdraw
    dayMax: v.number(), weekMax: v.optional(v.number()),//  | poll_relations | poll_invites | poll_messages
    randomisationFloorPct: v.number(),                  // 80
    hardStopDay: v.number(), hardStopWeek: v.optional(v.number()),
  })),
  humanReserve: v.number(),                             // 8 of 80 on a daily driver, 0 on the throwaway
  proxyCountry: v.string(),                             // "ae" on every seat (decisions.md 18:35, batch 4)
  nextSlotAt: v.optional(v.number()),                   // cached pointer, not the source of the gap
  lastReserveAt: v.optional(v.number()),                // audit only. NEVER the spacing input (F4)
  lastWriteAt: v.optional(v.number()),                  // the last COMPLETED write. 90s floor and 5-day dormancy
  fence: v.number(),                                    // monotonic. Replaces the lease entirely (3.4)
  activeAttemptId: v.optional(v.string()),              // THE one write in flight. Absent means the lane is free
  activeAttemptEventId: v.optional(v.id("actionEvents")),
  activeAttemptOutboxId: v.optional(v.id("outbox")),    // so status can name the row without a scan
  activeAttemptActionKey: v.optional(v.string()),       // <campaign>#<person>#<step>, for the Slack line
  activeAttemptStartedAt: v.optional(v.number()),
  activeAttemptState: v.optional(v.union(v.literal("in_flight"),
                                         v.literal("uncertain"))),  // uncertain BLOCKS until reconciled
  attemptsStarted: v.number(), attemptsResolved: v.number(),  // the bookkeeping the status query reports
  lastAttemptResolvedAt: v.optional(v.number()),
  healthCheckedAt: v.optional(v.number()),              // §6.2's 60-minute seat-health budget reads THIS
  observedInvitesAsOf: v.optional(v.number()),          // §6.2's 60-minute high-water-mark budget
  pendingInvitesAsOf: v.optional(v.number()),           // §6.2's 4-hour pending-count budget
  pollState: v.record(v.string(), v.object({            // poll_relations | poll_invites | poll_messages
    cursor: v.optional(v.string()), lastPolledAt: v.optional(v.number()),
    lastCompletedAt: v.optional(v.number()),            // the asOf a freshness check reads
    coverage: v.union(v.literal("full"), v.literal("partial"), v.literal("unknown")),
    lastDeepWalkAt: v.optional(v.number()),             // the 24-hour full cursor walk (§6.2)
  })),
  haltedAt: v.optional(v.number()), haltedReason: v.optional(v.string()),
  haltedDetail: v.optional(v.string()),                 // first reason wins
  releasedBy: v.optional(v.string()), releasedAt: v.optional(v.number()),
  releaseNote: v.optional(v.string()),
  acceptRate30d: v.number(), acceptDenominator30d: v.number(),
  pendingInvites: v.number(),
  paused: v.boolean(), pauseReason: v.optional(v.string()),
  updatedAt: v.number(),
}).index("by_seatId", ["seatId"]),
```

`unipileStatus` follows note 01 §1.5's vocabulary, which was written against v2's `Account.status`
and `is_locked` fields; note 04 §7's `credentials` is the v1 name for `disconnected`.
**v1 has neither field** — `GET /accounts/{id}` carries no top-level `status` and no `is_locked`,
only `sources[].status` (OK / STOPPED / ERROR / CREDENTIALS / PERMISSIONS / CONNECTING). The
mapping from `sources[].status` onto this table's vocabulary is WPU7's seat-health poll, a
follow-up amendment (decisions.md 2026-09-18 14:23), not redesigned here. `isLocked`,
`governState` and the halt fields are ours, not Unipile's, and `governState: "halted"` can be
true while every `source` still reads `OK`.

**`activeAttemptId` is the mutual exclusion, and the fence is now only the zombie guard** (F1,
invariant I6). The reserve mutation refuses when `activeAttemptId` is set, and sets it in the same
transaction as the outbox claim; `send.record` clears it **conditionally on it still naming that
attempt**. Three rules make it safe rather than a lock by another name:

- **A timeout never clears it.** An attempt whose outcome is unknown is patched to
  `activeAttemptState: "uncertain"` and **keeps the seat blocked** until the reconciler resolves it
  against Unipile's read side or a human releases it. A lane that frees itself on a clock is the
  bug this field exists to remove.
- **Nothing in application code can clear it except `record` and the reconciler**, and the
  reconciler only clears it after writing a terminal outcome for that attempt.
- **A seat blocked on an uncertain attempt is visible**, on `npx convex run control:status`, in the
  daily report and as one Slack line, because a silently stalled seat looks exactly like a quiet
  one.

**Where the freshness clocks live** (round two F2). §6.2 declares a maximum age for six observation
classes and the previous draft gave four of them nowhere to be stored. `healthCheckedAt`,
`observedInvitesAsOf`, `pendingInvitesAsOf` and `pollState[type].lastCompletedAt` are those clocks,
written by the poll and the reconciler, read by `beginSend` and by the reserve. `pollState` also
holds the cursor and the `coverage` flag F6 requires, which is why there is no separate cursor
table. The remaining two live where their subject lives: reply freshness on `enrollments`, and
suppression freshness on `suppressions`.

#### `actionEvents`: the append-only spine

**The only place a count comes from** (note 02 §(e.2)). Never expires. About 75 rows a day at
under 1 KB, which is roughly 27 MB a year including indexes (note 08 §5, closing note).

```ts
actionEvents: defineTable({
  seatId: v.id("seats"), actionType: v.string(),
  reservedAt: v.number(),                               // AUDIT. The instant the reserve committed
  chargeAt: v.number(),                                 // THE budget timestamp. Starts == reservedAt,
                                                        //  re-anchored FORWARD on resolution, never back
  chargeBasis: v.union(v.literal("reserved"),           // still unresolved
                       v.literal("begin_send"),         // beginSend's own commit instant
                       v.literal("provider_timestamp"), // the provider's own send time, when it gives one
                       v.literal("observed")),          // a reconciled or human-observed send time
  resolvedAt: v.optional(v.number()),                   // ABSENT means the row never ages out of a window
  completedAt: v.optional(v.number()),                  // when the one fetch returned, if it did
  attemptId: v.optional(v.string()),                    // the invocation this row belongs to
  source: v.union(v.literal("machine"), v.literal("human"), v.literal("penalty")),
  cost: v.number(),                                     // 1 normally, 5 for a penalty
  outcome: v.union(v.literal("reserved"), v.literal("sent"), v.literal("indeterminate"),
                   v.literal("failed"), v.literal("dry_run")),
  actionKey: v.optional(v.string()),                    // <campaign>#<person>#<step>. Absent means a human sent it
  fence: v.number(),
  externalId: v.optional(v.string()),                   // invitation_id or message_id, once known
  targetProviderId: v.optional(v.string()),
  errorType: v.optional(v.string()), usagePct: v.optional(v.number()),
})
  .index("by_seat_and_actionType_and_chargeAt", ["seatId", "actionType", "chargeAt"])
  .index("by_actionKey", ["actionKey"])
  .index("by_outcome_and_chargeAt", ["outcome", "chargeAt"]),
```

**Why the reservation instant is not the budget instant** (round two F4). The previous draft summed
by the reserve time and re-checked eligibility at execution. The re-check is right and is kept, but
it does not fix the accounting: a reservation executed twenty minutes late still aged its charge out
twenty minutes before the send actually happened, and the same field was feeding the spacing floor.
So the two meanings are now two fields. `reservedAt` is audit and nothing reads it for a budget.
`chargeAt` is the budget, and three rules govern it:

- **At reserve**, `chargeAt = reservedAt` and `chargeBasis = "reserved"`. The charge counts from the
  moment it is taken, which is the conservative direction for *now*.
- **While `resolvedAt` is absent the row is pinned in the window**, whatever `chargeAt` says. An
  unresolved charge is the one charge that must never expire, and in practice it also blocks the
  seat (I6), so the pin costs nothing a stuck attempt was not costing already.
- **At resolution** `chargeAt` moves **forward** to the best trusted send time available, in this
  order: the provider's own timestamp, else `beginSend`'s commit instant, else the reconciler's or
  the human's observation time; `resolvedAt` is set in the same write. A `not_sent` resolution leaves
  `chargeAt` at `reservedAt` and keeps the charge (§5.5), so it ages out from where it was taken.
  **`chargeAt` never moves backwards**, which is what makes "the window can only expire late, never
  early" a property rather than a hope.

Rolling windows are `SUM(cost)` over
`by_seat_and_actionType_and_chargeAt` with `chargeAt > now - interval` **plus every row whose
`resolvedAt` is absent, whatever its `chargeAt`**, and outcome in `reserved` / `sent` /
`indeterminate`. **`failed` does not count, `dry_run` does not count, `indeterminate` does.** The
unresolved tail is read from `by_outcome_and_chargeAt` on `reserved` and `indeterminate`, which is
the same bounded read the reconciler already makes, so the pinning rule costs one extra `.take()`
and no extra index.

**How the window is read, and the one rule that keeps it honest.** The Convex guidelines forbid
`.collect().length` and forbid an unbounded read, so the window read is
`.take(WINDOW_ROW_CAP)` with `WINDOW_ROW_CAP = 2000`, roughly three times the largest honest
7-day window at five seats. **If the take comes back full, the governor refuses the send** with
`govern:window_unreadable` rather than summing a truncated window. That is the fail-closed
direction section 2.5 already requires for a budget count, applied to the one place where a
Convex limit could silently lie. `by_outcome_and_chargeAt` exists for the reconciler, which
wants every `reserved` row older than the reconcile horizon across all seats, and it is the same
index the unresolved tail of a window read uses.

**The all-types day cap is seven reads, not one, and there is no index for one** (S26). §2.3's
"total actions per day, all types, 100" cannot be served by
`by_seat_and_actionType_and_chargeAt`, because an index is queried in the order its fields are
declared and a range on `chargeAt` needs `actionType` pinned first. The answer is **not** a fourth
index on this table: it is seven bounded reads, one per action type (`invite`, `message`,
`profile_view`, `withdraw`, `poll_relations`, `poll_invites`, `poll_messages`), summed. Each is
already being read for its own per-type cap, so the marginal cost is the three poll types, and
`WINDOW_ROW_CAP` applies to each read individually with the same fail-closed rule.

#### `observedInvitations`: the high-water mark

Never deleted, never expires. `GET /users/invite/sent` is pending-only, so a live count
undercounts by roughly the accept rate in the unsafe direction (note 02 §(a), §(c.2)).

```ts
observedInvitations: defineTable({
  seatId: v.id("seats"), invitedUserId: v.string(),     // Unipile's provider id is the natural key
  firstSeenAt: v.number(),                              // NEVER updated after insert (invariant I11)
  sentAt: v.number(),                                   // parsed_datetime from Unipile; the windows read this
  lastSeenPendingAt: v.number(),
  actionKey: v.optional(v.string()),                    // absent means a human sent it
  resolvedAt: v.optional(v.number()),
  resolution: v.optional(v.union(v.literal("accepted"), v.literal("withdrawn"), v.literal("unknown"))),
  resolutionSource: v.optional(v.string()),             // relations_poll | invitations_diff | webhook | ours | human
  withdrawnBy: v.optional(v.union(v.literal("machine"), v.literal("human"))),
  acceptConfirmedAt: v.optional(v.number()),            // positive accept evidence only. The NUMERATOR
  coverageAtLastSeen: v.union(v.literal("full"), v.literal("partial")),  // F6: a partial page is not disappearance
})
  .index("by_seat_and_invitedUserId", ["seatId", "invitedUserId"])
  .index("by_seat_and_sentAt", ["seatId", "sentAt"]),
```

**This table is the acceptance-rate cohort and the budget denominator at once, and they are not the
same query** (round two F6). The budget counts every row. The acceptance rate counts every row that
has **matured** and divides the ones with an `acceptConfirmedAt` by all of them, **withdrawn rows
included**; `withdrawnBy` and `resolutionSource` exist so withdrawals can be *reported* separately
without ever leaving the denominator. §6.7 carries the rule and the arithmetic that forced it.

#### `dayPlans` and `slots`

```ts
dayPlans: defineTable({
  seatId: v.id("seats"), localDate: v.string(),         // the seat's OWN calendar date
  revision: v.number(),                                 // a re-draw supersedes, never edits
  drawnCap: v.number(),                                 // drawn once from 80..100% of dayMax
  windowOpen: v.string(), windowClose: v.string(),      // UTC instants of the day's INTERSECTED window
  windowBasis: v.string(),                              // which campaign window and recipient zone produced it
  randomSeed: v.string(),                               // recorded, so a day is reproducible after an incident
  drawnAt: v.number(), superseded: v.boolean(),
  expiresAt: v.number(),                                // drawnAt + 90 days (G8)
})
  .index("by_seat_and_localDate_and_revision", ["seatId", "localDate", "revision"])
  .index("by_expiresAt", ["expiresAt"]),

slots: defineTable({
  planId: v.id("dayPlans"), seatId: v.id("seats"), index: v.number(),
  at: v.number(),                                       // UTC instant of the local slot time
  state: v.union(v.literal("open"), v.literal("consumed"), v.literal("expired")),
  jobId: v.optional(v.id("_scheduled_functions")),      // so a re-draw or a pause can cancel it
  consumedBy: v.optional(v.id("actionEvents")), consumedAt: v.optional(v.number()),
  expiredReason: v.optional(v.string()),                // a code from the closed list
  expiresAt: v.number(),                                // at + 90 days (G8)
})
  .index("by_plan_and_index", ["planId", "index"])
  .index("by_seat_and_state_and_at", ["seatId", "state", "at"])
  .index("by_expiresAt", ["expiresAt"]),
```

**The draw is insert-if-absent inside one mutation** on `(seatId, localDate)`: query the index,
insert when empty. Serializability is what makes two workers at the day's open produce exactly one plan
(note 08 §5.4); WPU11 proves it on the dev deployment (open question Q19). A slot is consumed at
most once and `consumedBy` is never cleared (invariant I9).

#### `enrollments`

```ts
enrollments: defineTable({
  enrollmentId: v.string(),                             // <campaignId>#<personId>, deterministic
  orderKey: v.string(),                                 // the facade's idempotency key
  seatId: v.id("seats"),                                // a lead never changes seat mid-sequence
  campaignId: v.string(), personId: v.string(), attioRecordId: v.string(),
  state: v.union(                                       // note 03 §(c.3) plus needs_human
    v.literal("planned"), v.literal("invite_sending"), v.literal("invite_sent"),
    v.literal("invite_indeterminate"), v.literal("accept_window_closed"), v.literal("connected"),
    v.literal("m1_sending"), v.literal("m1_sent"), v.literal("m2_sending"), v.literal("m2_sent"),
    v.literal("m3_sending"), v.literal("m3_sent"), v.literal("replied"), v.literal("withdrawn"),
    v.literal("completed_no_reply"), v.literal("unsubscribed"), v.literal("unreachable"),
    v.literal("paused_seat_halted"), v.literal("never_sent"), v.literal("needs_human")),
  stateSince: v.number(), updatedAt: v.number(),
  nextStepId: v.optional(v.string()), nextDueAt: v.optional(v.number()),  // the only two the tick reads
  publicIdentifier: v.string(), profileUrl: v.string(),
  providerId: v.optional(v.string()), providerIdResolvedAt: v.optional(v.number()),
  steps: v.array(v.object({ stepId: v.string(), text: v.string(), bodyHash: v.string() })),
  noteRequiresHook: v.boolean(), variantIndex: v.number(),
  orderImmutableHash: v.string(),                       // sha256 over (campaignId, personId, seatId,
                                                        //  stepBodyHashes). NEVER patched. The 409 check
  orderAcceptedAt: v.number(),
  recipientTimezone: v.string(),                        // IANA, written ONCE at dispatch (F5)
  recipientTzSource: v.union(v.literal("state"), v.literal("default")),
  recipientState: v.optional(v.string()),               // the US state the zone came from, or absent
  campaignWindowAtOrder: v.object({                     // AUDIT ONLY. The live window is on `campaigns`
    startLocal: v.string(), endLocal: v.string(),
    days: v.array(v.number()), source: v.union(v.literal("tab"), v.literal("default")),
  }),
  replyStateAsOf: v.optional(v.number()),               // §6.2's 5-minute per-conversation budget
  attributionHold: v.optional(v.object({                // F4: an unmatched outbound message, unresolved
    since: v.number(), reason: v.string(), messageId: v.optional(v.string()),
  })),
  quarantineState: v.optional(v.union(v.literal("quarantined"), v.literal("cleared"))),
  quarantineReason: v.optional(v.string()), quarantinedAt: v.optional(v.number()),
  quarantineClearedAt: v.optional(v.number()), quarantineClearedBy: v.optional(v.string()),
  invitationId: v.optional(v.string()), inviteSentAt: v.optional(v.number()),
  acceptDetectedAt: v.optional(v.number()),
  acceptSource: v.optional(v.union(v.literal("webhook"), v.literal("relations_poll"),
    v.literal("invitations_diff"), v.literal("chat_inferred"), v.literal("already_connected"))),
  relationCreatedAt: v.optional(v.number()),            // the relation's own created_at: survives the lag
  chatId: v.optional(v.string()),
  m1SentAt: v.optional(v.number()), m1MessageId: v.optional(v.string()),
  m2SentAt: v.optional(v.number()), m2MessageId: v.optional(v.string()),
  m3SentAt: v.optional(v.number()), m3MessageId: v.optional(v.string()),
  replyDetectedAt: v.optional(v.number()), replyMessageId: v.optional(v.string()),
  replyChatId: v.optional(v.string()),
  withdrawDueAt: v.optional(v.number()), withdrawnAt: v.optional(v.number()),
  attempts: v.record(v.string(), v.number()),
  lastErrorCode: v.optional(v.string()), lastErrorAt: v.optional(v.number()),
  indeterminateStep: v.optional(v.string()), indeterminateSince: v.optional(v.number()),
  verifyAttempts: v.number(),
  stopReason: v.optional(v.string()),                   // a code from reasons.py, never free text
  terminalOutcome: v.optional(v.string()), terminalReason: v.optional(v.string()),
  endedAt: v.optional(v.number()),
})
  .index("by_seat_and_nextDueAt", ["seatId", "nextDueAt"])   // the slot run's queue, bounded .take()
  .index("by_state_and_nextDueAt", ["state", "nextDueAt"])   // the poll and the daily report
  .index("by_orderKey", ["orderKey"])                        // the facade's idempotent upsert
  .index("by_personId_and_state", ["personId", "state"]),    // order-time dedupe and /orders/holding
```

`steps` holds the fully rendered copy Python posted, with `bodyHash` computed after
`normalizeOutboundText` so the verifier can compare byte for byte. It is a bounded array of three
or four short strings, which is the one array field in the schema and is nowhere near the 8,192
element or 1 MiB limits. A `providerId` older than 30 days is re-resolved; a Sales Navigator
`ACw...` id will not work on a classic send (note 03 §(b.3)).

#### `campaigns`: the minimal campaign representation

Unipile has no campaign object, so the engine owns one (F9). It is deliberately the smallest thing
that satisfies `campaign()`, `campaigns()`, `activate()` and the per-campaign send window, and it
is a **mirror of the Campaigns tab row**, never a second place to author copy.

```ts
campaigns: defineTable({
  campaignId: v.string(),                               // the Campaigns tab's column A value
  name: v.string(), channel: v.string(),                // "linkedin"
  seatId: v.id("seats"),
  live: v.boolean(),                                    // activate() flips this and nothing else
  status: v.string(),                                   // our normalised STATUSES, never a vendor word
  sendWindow: v.object({
    startLocal: v.string(), endLocal: v.string(),       // "09:00" / "17:00", RECIPIENT-local
    days: v.array(v.number()),                          // default Mon..Fri
    source: v.union(v.literal("tab"), v.literal("default")),
  }),
  steps: v.array(v.object({ stepId: v.string(), delayAfterDays: v.number() })),
  variant: v.union(v.literal("note"), v.literal("no-note")),
  noteRequiresHook: v.boolean(),                        // D8, per campaign. G5: the gate lives here
  copyApprovedAt: v.optional(v.number()),
  updatedAt: v.number(), updatedBy: v.string(),
}).index("by_campaignId", ["campaignId"]),
```

**`sendWindow` is the F5 decision in the schema.** Blank on the tab is written out explicitly at
load as `{ "09:00", "17:00", Mon..Fri, source: "default" }`, so no reader ever has to know the
default, and `source` makes "this campaign chose 08:00" distinguishable from "this campaign said
nothing". Validation at campaign definition time refuses a row **only** when the window is empty
against every recipient zone its own targeting can produce; narrowing some cohorts is accepted,
because the hold is per enrollment.

#### `suppressions`: one explicit verdict per person, never an absence

Never deleted, never expires (§9.6 keeps opt-out records indefinitely). **The engine's own answer to
"may we write to this person right now", and the round-two fix for a push-only interface that goes
stale during a quiet hour** (round two F1).

```ts
suppressions: defineTable({
  personId: v.string(),                                 // the engine holds no email address (G6)
  state: v.union(v.literal("clear"), v.literal("suppressed"), v.literal("unknown")),
  reasons: v.array(v.string()),                         // do_not_contact | unsubscribed |
                                                        //  cross_channel_reply | email_window_open
  emailWindowOpenUntil: v.optional(v.number()),         // the one-channel-per-person rule (G6)
  observedAt: v.number(),                               // the asOf of the Attio read behind the verdict.
                                                        //  MONOTONIC: an older write is rejected, not applied
  source: v.union(v.literal("push"), v.literal("engine_refresh")),
  localHold: v.boolean(),                               // a stop word we saw ourselves. Survives any clear
  localHoldReason: v.optional(v.string()), localHoldAt: v.optional(v.number()),
  releasedBy: v.optional(v.string()), releasedAt: v.optional(v.number()),
  lastRefreshAttemptAt: v.optional(v.number()),
  lastRefreshError: v.optional(v.string()),
  updatedAt: v.number(),
}).index("by_personId", ["personId"]),
```

Four rules, and each one is a finding rather than a preference:

| # | Rule | Why |
|---|---|---|
| 1 | **No row means `unknown`, and `unknown` holds the write.** "Explicitly checked and clear" and "never checked" are different answers and the payload must be able to say which | A list of suppressed people cannot distinguish the two, which is exactly what round two F1 objected to |
| 2 | **`observedAt` is monotonic.** A push or a refresh carrying an older `observedAt` than the stored row is rejected and counted, never applied | Two writers (Python's push and the engine's own refresh) race by construction, and the loser must not undo the winner |
| 3 | **`localHold` outlives any later clear.** A stop word we observed ourselves (§5.6 rule 4) sets it, and only `control:releaseSuppression`, a named human, clears it | Attio can be edited, a push can be rebuilt from a stale export, and neither may resurrect someone who told us to stop |
| 4 | **The engine may write this table from a refresh; it may never write a `clear` it did not read.** A failed refresh writes `lastRefreshError` and leaves the verdict alone | Failing closed means holding the row, not inventing an answer |

#### `orderTombstones`: abandoning an uncertain submission

Never deleted, never expires. One row per abandoned `orderKey` (round two F5).

```ts
orderTombstones: defineTable({
  orderKey: v.string(),
  by: v.string(), reason: v.string(),                   // a code from the closed list
  at: v.number(),
}).index("by_orderKey", ["orderKey"]),
```

`orders.create` reads this index **inside the same transaction** that would insert the enrollment, so
a create that arrives after the operator gave up is refused with `sequence:order_cancelled` and
writes nothing. That is the only construction that survives the race a 404 lookup cannot: the read
happens in the writer, not in the reader.

#### `outbox`

Append-heavy, never deleted, no expiry: **this key is the idempotency guarantee**, because Unipile
documents no idempotency key on any write route.

```ts
outbox: defineTable({
  actionKey: v.string(),                                // <campaignId>#<personId>#<stepId>
  seatId: v.id("seats"), actionType: v.string(), stepId: v.string(),  // invite | m1 | m2 | m3 | withdraw
  state: v.union(v.literal("claimed"), v.literal("sending"), v.literal("sent"),
                 v.literal("failed"), v.literal("released"), v.literal("needs_human"),
                 v.literal("abandoned"), v.literal("quarantined")),
  attemptId: v.string(), fence: v.number(),             // the invocation and the fence at claim time
  claimedAt: v.number(), sendingAt: v.optional(v.number()), sentAt: v.optional(v.number()),
  releasedAt: v.optional(v.number()),
  disposition: v.optional(v.string()),                  // §5.5: terminate | halt_campaign | halt_seat |
                                                        //  transition | defer | retry_once | needs_human
  delivered: v.optional(v.union(v.literal("no"), v.literal("yes"), v.literal("unknown"))),
  retriesUsed: v.number(),                              // at most 1, and only on a retry_once disposition
  noRetry: v.boolean(),                                 // PERMANENT. Set by abandonAttempt and never cleared
  attemptHistory: v.array(v.object({                    // prior attempts on this same actionKey
    attemptId: v.string(), claimedAt: v.number(), endedAt: v.number(),
    endState: v.string(), errorType: v.optional(v.string()), reason: v.optional(v.string()),
    fence: v.number(),
  })),
  providerId: v.optional(v.string()),                   // invitation_id or message_id
  errorType: v.optional(v.string()), reason: v.optional(v.string()),
  usagePct: v.optional(v.number()),                     // log unconditionally from the first send
  bodyHash: v.string(),
})
  .index("by_actionKey", ["actionKey"])
  .index("by_seat_and_sentAt", ["seatId", "sentAt"])
  .index("by_state_and_sendingAt", ["state", "sendingAt"]),   // the maybe-sent sweep
```

#### `messages`: full threads, one document per message, 12-month expiry

Batch 4 (`decisions.md`, 2026-09-17 18:35) puts full threads in the engine store with a 12-month
TTL. **A thread cannot be one document**: documents cap at 1 MiB and 8,192 array elements, and
every append would rewrite the whole document (note 08 §5.6). So the thread is an index, not a
container.

```ts
messages: defineTable({
  seatId: v.id("seats"), chatId: v.string(), messageId: v.string(),   // Message.id, the dedupe key
  enrollmentId: v.optional(v.id("enrollments")), providerId: v.optional(v.string()),
  isSender: v.boolean(), messageType: v.string(),       // MESSAGE | INVITATION | INMAIL_REPLY | ...
  text: v.string(), sentAt: v.number(), seenAt: v.optional(v.number()),
  source: v.union(v.literal("ours"), v.literal("human"), v.literal("inbound"),
                  v.literal("unresolved")),             // F4: unmatched WITH an attempt of ours in flight
  attributionResolvedAt: v.optional(v.number()),
  expiresAt: v.number(),                                // sentAt + 12 months
})
  .index("by_messageId", ["messageId"])
  .index("by_chatId_and_sentAt", ["chatId", "sentAt"])
  .index("by_expiresAt", ["expiresAt"]),
```

`source: "human"` is the negative match of section 6.7: `isSender` true on a `messageId` that is
not in our outbox. An `INVITATION` message of ours must never read as a reply.

#### `webhookReceipts`: 30-day expiry

```ts
webhookReceipts: defineTable({
  eventId: v.string(),                                  // Unipile's Event Object id, THE dedupe key
  type: v.string(), accountId: v.string(),
  raw: v.string(), receivedAt: v.number(),
  processedAt: v.optional(v.number()), webhookSeenAt: v.optional(v.number()),
  httpStatus: v.optional(v.number()), outcome: v.optional(v.string()),
  expiresAt: v.number(),                                // receivedAt + 30 days
})
  .index("by_eventId", ["eventId"])
  .index("by_expiresAt", ["expiresAt"]),
```

`webhookSeenAt` is recorded even when the poll got there first, purely for the lag measurement
(note 05 §5.5). Retention is 30 days rather than whatever the retry ladder turns out to be, so a
redelivery after our own downtime is still caught.

#### `decisions`: the governor's audit record, 90-day expiry

One document for **every** call to `decide()`, allowed or not (invariant I2).

```ts
decisions: defineTable({
  seatId: v.id("seats"), at: v.number(), actionType: v.string(),
  actionKey: v.optional(v.string()), eventId: v.optional(v.id("actionEvents")),
  verdict: v.union(v.literal("allow"), v.literal("defer"), v.literal("halt")),
  reason: v.optional(v.string()),                       // a govern: code. Absent only when allow
  nextEligibleAt: v.optional(v.number()),               // set on defer, except the three unknowable reasons
  snapshot: v.object({ day: v.number(), week: v.number(), dayCap: v.number(),
                       weekMax: v.number(), pending: v.number(), acceptRate: v.number() }),
  expiresAt: v.number(),                                // at + 90 days (open question Q21)
})
  .index("by_seat_and_at", ["seatId", "at"])
  .index("by_expiresAt", ["expiresAt"]),
```

**The run report is per run; the decision rows are the timeline.** Both exist because "why did
this seat send only 9 yesterday" needs the timeline and "did this run balance" needs the report.

#### `control`

```ts
control: defineTable({
  scope: v.string(),                                    // "global" or a seatId
  paused: v.boolean(), dryRun: v.boolean(),
  maxActionsPerTick: v.number(),                        // ALWAYS 1. `control` refuses any other value (S34)
  engagedBy: v.optional(v.string()), engagedAt: v.optional(v.number()),
  reason: v.optional(v.string()), updatedAt: v.number(),
}).index("by_scope", ["scope"]),
```

**`maxActionsPerTick` is pinned at 1 and `control` refuses any other value** (S34). It reads
like a throughput knob and it is not one: two actions in one tick on one seat is exactly the
second write in flight invariant I6 forbids, so a value above 1 would silently disable the
mutual exclusion that `activeAttemptId` exists to hold. It stays in the schema as a belt over
the braces, and turning it up is a schema change with a reason, not an operator's dial.

**Every mutation on a write path reads the global and seat control documents before anything
else** (invariant I12). Convex needs no special path for this: a mutation reads committed state
at its start and there is no cache to bypass (note 08 §7.11). `dryRun` lives here and not in an
environment variable, because a function's exported set is fixed at deploy time and an
env-conditional export is not allowed (note 08 §4.10).

#### `runs`: the per-run ledger

The Lambda design wrote one JSON file per tick to S3. On Convex the per-run ledger is a document
and the daily roll-up is the file (3.8).

**One document per run, with a `stages` array, and the previous draft could not express a run**
(S25). It carried a single `stage: v.string()` with one `arrived` and one `passed`, while §3.8
requires four stages per slot run and WPU10 has to roll the day's rows into the shape
`tools/ingest/report.py`'s `build_report` already produces, whose `stages` key is a **list** of
per-stage records. A four-entry array of small objects is nowhere near the 8,192-element cap.

```ts
runs: defineTable({
  runId: v.string(), kind: v.string(),                  // slot | poll | sweep | report | webhook
  seatId: v.optional(v.id("seats")), startedAt: v.number(), endedAt: v.number(),
  stages: v.array(v.object({                            // ONE document per run, one entry per stage
    name: v.string(),                                   // select | govern | send | record
    arrived: v.number(), passed: v.number(),
    stops: v.array(v.object({ id: v.string(), reason: v.string(),
                              detail: v.optional(v.string()) })),
  })),
  applied: v.boolean(), balanced: v.boolean(),
  expiresAt: v.number(),                                // 90 days; the daily roll-up is the durable record
}).index("by_startedAt", ["startedAt"]).index("by_expiresAt", ["expiresAt"]),
```

#### The two payloads, checked field by field against the schema

**Why this table exists** (round two F2). The revised contracts in §3.2 and §3.4 are only real if
every field they name has a validator and a home, and the previous draft had four that did not. This
is that check, and a field that cannot complete a row here is a schema bug, not a documentation gap.

**`POST /orders`, one order.**

| Field in the payload | Lands on | Validator |
|---|---|---|
| `orderKey` | `enrollments.orderKey` (and `orderTombstones.orderKey` on a cancel) | `v.string()`, unique on `by_orderKey` |
| `orderImmutableHash` | `enrollments.orderImmutableHash`, never patched | `v.string()`. A mismatch on a repeat is the 409 |
| `campaignId`, `personId`, `seatId`, `attioRecordId` | `enrollments`, same names | `v.string()` / `v.id("seats")` |
| `publicIdentifier`, `profileUrl` | `enrollments`, same names | `v.string()` |
| `steps[].stepId`, `.text`, `.bodyHash` | `enrollments.steps` | the declared object array |
| `variantIndex` | `enrollments.variantIndex` | `v.number()` |
| `noteRequiresHook` | `enrollments.noteRequiresHook`, frozen from `campaigns.noteRequiresHook` (D8, G5) | `v.boolean()` |
| `recipientTimezone`, `recipientTzSource`, `recipientState` | `enrollments`, same names | IANA string; `state` or `default`; optional string |
| `sendWindow` | `enrollments.campaignWindowAtOrder` (audit) and, through `PUT /campaigns/{id}`, `campaigns.sendWindow` (live) | the declared object |
| `acceptWindowDays`, `withdrawAfterDays` | computed into `enrollments.nextDueAt` and `withdrawDueAt` | `v.number()` |

**`beginSend`, every input it reads and where it comes from.**

| What it checks | Read from | Freshness clock |
|---|---|---|
| the attempt still owns the lane | `seats.activeAttemptId` | none: it is the current value or it is not |
| pause, seat pause, dry run | `control` by `by_scope`, global and seat | read in the same transaction |
| seat healthy, not halted, not locked | `seats.governState`, `unipileStatus`, `isLocked` | `seats.healthCheckedAt`, 60 minutes |
| suppression is an explicit `clear` | `suppressions` by `by_personId` | `suppressions.observedAt`, 15 minutes, refreshed by step 3 |
| no reply on this conversation | `messages` by `by_chatId_and_sentAt`, plus `enrollments.replyStateAsOf` | 5 minutes |
| the email-channel window is closed | `suppressions.emailWindowOpenUntil` | the same 15 minutes |
| both windows open right now | `campaigns.sendWindow` in `enrollments.recipientTimezone`, intersected with the seat's sanity range | evaluated at `beginSend`'s own `now` |
| the step is not quarantined | `enrollments.quarantineState`, `outbox.noRetry` | none: a flag, not an observation |

### 3.4 Every mechanism of the previous draft, mapped

The 2026-09-17 draft named a DynamoDB or AWS mechanism for each of note 02 §(e.8)'s atomicity
requirements. Each maps to a Convex pattern, and every row below cites the fact that makes it
safe. **Nothing in note 02 §(e.8) needs extra machinery on Convex**; most of it needs less.

| Mechanism in the previous draft | Convex pattern | Why it holds | Source |
|---|---|---|---|
| **Reserve** as a DynamoDB `transact` of budget re-check, `reserved` row and slot consume | **One `internalMutation`, `tick.runSlot`**: read control, pick the oldest *eligible* enrollment on `by_seat_and_nextDueAt`, **refuse if the seat's `activeAttemptId` is set**, check the outbox key, call the pure `decide()` over the window read, insert the `reserved` event, **claim the outbox row and set `activeAttemptId` in the same transaction**, patch the slot to `consumed`, bump the seat's `fence`, `ctx.scheduler.runAfter(0, internal.send.run, { eventId, attemptId, fence })`, insert the decision row | The mutation is the transaction, and the attempt id is what carries mutual exclusion **past** the commit, which serializability alone does not (F1). Scheduling from a mutation is atomic with it: commit and the send is scheduled, roll back and nothing is | note 08 §1.1, §1.10, §9.1; review F1 |
| **The 90-second lease with a `lease_epoch` fence token** | **No lease, and the fence is no longer doing the exclusion.** `activeAttemptId` is the mutual exclusion; `fence` stays on the seat as a **data construct** for the zombie guard, incremented on every reserve and carried into the event, the outbox row and the send action's arguments | A zombie action that wakes late finds the seat's **current** attempt is not its own and does nothing. Note 08 §9.1's sample compared the event's own fence with the action's own argument, which is always equal and detects no newer seat fence at all; the check is against the seat document (F1). A bare TTL lock never closed that race either, and neither did serializability on its own | note 08 §1.9, §9.1; note 02 §(b.4); review F1 |
| **Reserved Lambda concurrency of 1**, deliberately not used | Still not used, and now there is nothing to use. Mutual exclusion is a data property | note 04 §3.1 |
| **The send as a Lambda invocation with a 60-second timeout under a 90-second lease** | **`internalAction` in the default V8 runtime**, one `fetch`, at most once, never retried by Convex. Per-call jitter of 400 to 1500 ms inside the action | At-most-once is the correct pairing for a vendor with no idempotency key. `@convex-dev/action-retrier` is explicitly not used here | note 08 §1.11, §1.12, §4.3 |
| **Resolve an outcome**: single-row conditional update keyed on `event_id` | **`send.record` internalMutation**, idempotent and fenced: a second call returns without writing, and a call from a retired attempt writes the **fact** without touching the lane, the enrollment or the scheduler (round two F9) | note 08 §9.1; round two F9 |
| **Draw the day plan**: `PutItem ... attribute_not_exists` on `(seat_id, local_date)` | **Insert-if-absent inside one mutation**: query `by_seat_and_localDate_and_revision`, insert when empty | True serializability rules out the phantom on an empty range. WPU11 proves it with two concurrent draws on the dev deployment (Q19) | note 08 §5.4, §1 closing note |
| **One `next_slot_at` per seat, redrawn per send** | **One `runAt` job per pre-drawn slot**, its id stored on the slot so a pause or a re-draw can cancel it | Scheduling precision is "no earlier than", which is exactly what a pacing slot needs; the minimum-gap check inside the reserve absorbs a late slot | note 08 §2.2, §9.2 |
| **Halt the seat**: compare-and-set on `govern_state`, idempotent, first reason wins | **Read-then-patch in one mutation.** No compare-and-set needed | note 08 §1.1 |
| **Fold the invitation poll**: upsert on `(seat_id, invited_user_id)`, never delete | **Query `by_seat_and_invitedUserId`, insert or patch, never delete.** `firstSeenAt` is never patched | note 08 §5.4 |
| **Claim an outbox row**: conditional insert `attribute_not_exists(action_key)` | **Query `by_actionKey`, insert when empty**, inside the reserve mutation so the claim and the budget move together | note 08 §5.4 |
| **Dedupe a webhook**: `PutItem ... attribute_not_exists(event_id)` in front of any side effect | **`events.receive` internalMutation** queries `by_eventId` and inserts when absent, **then** schedules `events.process`. The dedupe sits in front of the scheduling, so a duplicate schedules nothing and cannot re-trigger "send message 1" | note 08 §9.3 |
| **Read the kill switch**: strongly consistent read, never cached | **Read the control documents first in every write path.** There is no cache layer | note 08 §7.11 |
| **DynamoDB TTL on `li_events.ttl` and `li_decisions.ttl`** | **No native TTL.** `expiresAt` plus a `by_expiresAt` index on `messages`, `webhookReceipts`, `decisions` and `runs`, swept by a daily cron that deletes in `.take(500)` batches and re-schedules itself in a fresh transaction while a batch comes back full | 500 deletes is two orders of magnitude inside the 16,000-document and 1-second limits; at our volume the continuation branch is insurance, not a path that runs | note 08 §5.5, §9.4, §1.5 |
| **EventBridge Scheduler, four schedules, flexible windows** | **Four crons** (3.6) plus one `runAt` per slot. The flexible window disappears, because slot jitter was never the scheduler's job | note 08 §2.12 |
| **A cron in `America/New_York` so AWS handles DST** | **Convex crons are UTC only.** Seat-local windows, DST, holidays and jitter live in the day plan, computed from the seat's IANA zone | note 08 §2.12; note 02 §(e.5) |
| **Lambda Function URL blocked account-wide, so ingress is the Vercel proxy** | **`httpAction` at `<deployment>.convex.site/unipile`.** The proxy hop disappears | note 08 §3.1 |
| **HMAC in the Python handler over raw bytes** | **`await request.text()` first**, `crypto.subtle` HMAC-SHA256 over `${t}.${raw}`, a hand-written constant-time compare, a 300-second age check, then one `ctx.runMutation`, then 2xx | `node:crypto.timingSafeEqual` is not in the default runtime, so the compare is written by hand. The HTTP action has no `ctx.db`, so the receipt insert is a mutation and therefore transactional | note 08 §3.5, §3.6, §3.9 |
| **Per-tick run report to `s3://<bucket>/linkedin/runs/`** | **A `runs` document per run**, rolled up daily and pulled into git by Python through `GET /report/daily`. Logs are capped at 256 lines per execution, so the report is a table and never a log | note 08 §7.4 |
| **Six DynamoDB tables created by `deploy.sh`, PITR on** | **`convex/schema.ts` pushed by `npx convex deploy`.** There is no point-in-time recovery on serverless classes, so the backup is a weekly `npx convex export` written **outside git** with bounded retention, and restored **into an isolated deployment** through the quarantine-and-reconcile procedure in 3.7, never as a straight rollback (F10, round two F7) | note 08 §5.9, §5.10; review F10; round two F7 |
| **`li_budgets` day and week counters** | Already dropped in the previous draft in favour of the actions spine. Nothing to map, and the same reasoning still applies: materialised counters would be a second source of truth | note 02 §(e.8) |

#### The write path, in six steps

**This replaces the previous draft's three-step reserve, send, record** (F1, F2), **and round two
added the sixth** (F1). The extra steps are the places the old shape was wrong: nothing carried
exclusion past the reservation's commit, nothing re-checked the world after the jitter, and the one
check that needs live evidence was being made in the one place that cannot fetch.

| # | Step | Kind | What it does, and what it refuses |
|---|---|---|---|
| 1 | **Reserve** | `internalMutation` (`tick.runSlot`) | Control read, oldest eligible enrollment, `decide()`, the `reserved` event with `chargeAt = reservedAt`, **the outbox claim and `activeAttemptId` set atomically together**, slot consumed, fence bumped, decision row. **Refuses when `activeAttemptId` is already set**, whatever its age, with `outbox:seat_attempt_in_flight` |
| 2 | **Jitter** | inside `send.run` | 400 to 1500 ms of per-call jitter. **Nothing is checked here and nothing may be**, because the world can change during it, which is exactly why steps 3 and 4 exist |
| 3 | **Refresh the evidence that can go stale** | a helper in `suppression.ts`, called **inline by `send.run`**, never scheduled as a job of its own | Reads `suppressions` for this person. If the stored verdict is an explicit `clear` inside §6.2's 15-minute budget, nothing happens. Otherwise **one Attio read for that one person**, written back through `suppression.record` under the monotonic `observedAt` rule. **A failed or timed-out refresh writes `lastRefreshError` and nothing else**, so step 4 refuses. This step exists because an action may `fetch` and a mutation may not, and because a push-only interface goes stale during an ordinary quiet hour rather than only during an outage (round two F1) |
| 4 | **`beginSend`** | `internalMutation`, conditional | Re-checks, in one transaction: the seat's `activeAttemptId` still names this attempt; global and seat control are not paused and not in dry run; the seat is healthy, not halted, not locked; **`suppressions` holds an explicit `clear` whose `observedAt` is inside the budget**, which is now a fact step 3 just refreshed rather than one a push may have abandoned; the recipient is still eligible under the nine stop rules; the step is not quarantined and carries no `noRetry`; **and both time windows are open right now for this recipient**. All pass, the outbox row moves `claimed` to `sending`, `chargeAt` is re-anchored to this commit instant with `chargeBasis: "begin_send"`, and the fetch is authorised. Any fail, the claim is released cleanly, the attempt is cleared, and the row is late, never re-anchored |
| 5 | **The one fetch** | `internalAction`, at most once | The single network write. After step 4 committed, a crash here is a **maybe-sent** by construction, and the seat stays blocked |
| 6 | **Fenced record** | `internalMutation`, idempotent | Writes the outcome, **sets `resolvedAt` and re-anchors `chargeAt` forward to the trusted send time**, advances the enrollment, **clears `activeAttemptId` conditionally on it still being this attempt**, schedules the Attio mirror on success and the alert on indeterminate or penalty. A second call returns without writing. **A call carrying a retired attempt id is not rejected outright** (round two F9): it may record the fact (the outbox row's `sent` state, the external id, the event's resolution) and it may **not** clear the lane, advance the enrollment or schedule anything |

**Why step 4 is a mutation and not a check inside the action.** An action has no transaction. Only
a mutation can read the control rows, the suppression verdict, the seat and the enrollment and
authorise the send **in one committed decision**, which is what makes "paused at 14:59:58" and
"sent at 14:59:59" impossible rather than unlikely. Step 3 is the complement, not a substitute: it
fetches the evidence, step 4 decides on it, and the two are ordered so that the decision is made on
evidence that is at most milliseconds old.

**An uncertain step 5 blocks the seat, deliberately.** A timeout, a 5xx or a dropped connection
leaves the attempt `uncertain`, the budget charged **and pinned in the window until it resolves**,
and `activeAttemptId` set. The seat sends nothing else until the reconciler resolves that attempt
against Unipile's read side or a human does (§5.5). **A seat that unblocks itself on a clock is a
seat that double-sends**, which is the exact failure the public 601-request run died on.

**And the honest limit.** Steps 1 to 4 can refuse a send. **Nothing can recall a request already
written to the socket.** Everything after step 5 is reconciliation, not prevention, which is why
§3.9's rule is that a pause blocks causing an effect and never blocks recording one.

**One deliberate departure from Convex's own agent guidelines, recorded here so a reviewer does
not file it as a defect.** The guidelines say to use `@convex-dev/rate-limiter` for per-key quotas
and cooldowns rather than hand-rolling a counter. **The governor is not a rate limiter and the
component cannot express it**: drawn daily caps persisted per seat-local day, seat-local business
hours with a holiday calendar, human-sent invitations folded into the same window, a three-verdict
answer with a `nextEligibleAt`, an audit row for every decision including the refusals, a ramp
with reset rules, and an accept-rate floor with a minimum denominator. The governor **is** the
product of this build (section 2). Every other guideline is followed, including the index rules,
the validator rules, the bounded-read rule, the no-wall-clock-in-a-query rule and the cron API.

### 3.5 The webhook path

Route `/unipile`, `POST`, in `convex/http.ts` (note 08 §9.3). Order of operations, which is the
order already tested for Smartlead with the proxy hop removed:

1. `const raw = await request.text()`. **Raw first, never `request.json()`.** With `raw` feeding
   the parser and the stored receipt there is no second serialisation to get wrong.
2. v1 deliveries are not HMAC-signed (§6.3). Read the shared-secret header we set at webhook
   registration (`x-nairon-webhook-secret`).
3. Compare it with `UNIPILE_WEBHOOK_SECRET` from the typed `env` using a hand-written
   constant-time compare. A missing or wrong secret is a 401 and nothing is written. **This is
   the only non-200 answer.**
4. Size-gate, `JSON.parse(raw)`, then narrow every field before use (the guidelines treat a
   parsed body as `unknown`). A body that is too large, unparseable, not a handled v1 event, or
   missing its account or natural id is **answered 200 with `ignored:<reason>`** and nothing is
   written: a retry would carry the same bytes, and the poll is the source of truth. This
   deliberately overrides the guidelines' "400 on a body that fails validation" (WPU15).
5. One `ctx.runMutation(internal.events.receive, ...)`, which dedupes on the derived `eventId`
   (`<event>:<account_id>:<natural id>`, since v1 carries no event id), inserts the receipt with
   `expiresAt`, and **only then** schedules `internal.events.process`.
6. **Return 200 for every authenticated delivery, with the outcome in the body**: `fresh`,
   `duplicate`, `ignored:<reason>`, or `handler_error`. Unipile's v1 webhooks retry any answer
   that is not exactly 200 (up to five times), so the earlier 202-when-fresh bought one pointless
   redelivery per event. Every answer is returned before any real work (WPU15, commit 88f52e6).

**The ack budget is comfortable under every reading of Unipile's contested 5 seconds**, because
the runtime is always up and this is one hop with no cold start (note 08's "Ack window" paragraph,
which follows its §3 table; **§3.9 is the Web Crypto fact, not the ack budget**, and this PRD cited
it wrongly here until the second pass, S17). Section
2.5's webhook row is unchanged: nothing breaks if every webhook is lost, because no state is
written only by a webhook path and the poll is the source of truth (invariant I16).

Subscribed events: `account.status.*`, `account.locked` / `unlocked`, `relation.new`,
`message.new`. `relation.new` triggers the profile-fetch confirmation, never a direct state write.

### 3.6 Scheduling, and the concurrency budget under the 8-job limit

**Four crons, all UTC** (note 08 §2.12), declared with `crons.interval` and `crons.cron` only, per
the Convex guidelines:

| Cron | Expression | Does | Source |
|---|---|---|---|
| `draw day plans` | `crons.interval({ minutes: 30 })` | For each seat, compute its local date from its IANA zone and call `drawDay`, which is insert-if-absent. **The 30-minute safety cron**: it guarantees a plan exists within 30 minutes of a seat's local day starting, and costs one index read per seat when the plan is already there. It also expires slots whose window has closed | note 08 §9.2 |
| `poll unipile` | `crons.interval({ minutes: 30 })` | **One action that pages seat by seat, and it is also the only thing that runs the reconciler** (G9). Each poll type is gated by the governor's own cooldown, so relations still run at most every 4 hours at a randomised per-seat offset, and invitations and messages hourly. The cron cadence is not the poll cadence. On the same pass, after the polls, it resolves `reserved` action events and `sending` outbox rows older than the reconcile horizon, repairs unfinished Attio mirrors, and refreshes seat health. **There is no reconciler cron and there is no process start-up on Convex**, so §5.5's "on start-up the engine sweeps" means "on the next poll pass" | note 02 §(c.3), §(d); second pass G9 |
| `sweep expired` | `crons.cron("17 3 * * *")` | Delete by `expiresAt` in `.take(500)` batches across `messages`, `webhookReceipts`, `decisions` and `runs`, re-scheduling itself while a batch comes back full | note 08 §9.4 |
| `daily report` | `crons.cron("5 4 * * *")` | Roll the day's `runs` rows into the daily report that `GET /report/daily` serves | note 04 §3.8 |

**Why the relations poll is not its own 4-hour cron.** `crons.interval({ hours: 4 })` fires at
deploy-anchored times, which is a fixed hour by another name, and Unipile's account-lifecycle page
names non-randomised relation polling as a documented cause of disconnection. Putting the cadence
in the governor as a `poll_relations` cooldown with a per-seat random offset satisfies both the
randomisation rule and the existing invariant that every poll is a budgeted action. A cron also
skips an overdue run rather than stacking it (note 08 §2.12), which is the right failure.

**The concurrency budget.** On the Starter class only **8 scheduled jobs run at once** (note 08
§2.3). This is the tightest platform number, so it is budgeted explicitly:

| Job | Steady state | Worst case at five seats |
|---|---|---|
| `tick.runSlot` mutations | 1 per seat whose slot is due at that instant | 5, and only if five seats' slots collide |
| `send.run` actions | 1 per reserve, and **never two per seat**, by the one-write-in-flight rule. The suppression refresh of §3.4 step 3 happens **inside** this action, so it adds a few hundred milliseconds and no job | 5 |
| `poll.run` | 1 | 1 |
| `sweep` / `report` | 1 | 1 |
| `events.process` | scheduled from the receipt mutation, milliseconds each | ~150 a day |

Two rules keep this inside 8 and make an overflow harmless:

- **The poll never fans out.** One action pages seat by seat and, if it approaches the action
  time limit, re-schedules itself with a cursor. The reconciler is likewise one action that pages,
  never one action per enrollment (note 08 §2, closing note; §8.3).
- **There is no cross-seat slot de-collision, and removing it for launch was deliberate** (F14).
  Spacing two seats' *scheduled start times* bounds neither how long an action runs nor when an
  independently arriving webhook job lands, so it never established the guarantee it was written
  for. It also coupled otherwise independent seat plans and made every re-draw a global operation.
  **The mechanisms that actually hold are per-seat ownership of the write lane (`activeAttemptId`),
  the fresh execution-time eligibility check in `beginSend`, bounded polling, and lateness
  reporting.** Coordination gets added only if WPU11's measured queue delay (Q20) shows a need.

**And if it overflows anyway, it costs lateness, not correctness.** A queued job runs late rather
than never, every slot run re-derives eligibility from committed state, and the minimum-gap and
window checks decide whether a late slot still sends. Nothing in the design depends on scheduled
ordering (note 08 §8.4). **How late `runAt` actually fires on this class is measured in WPU11**
(open question Q20).

**One action per seat per slot.** At about 16 invitations a seat a day there is no reason to do
two, and doing one makes every failure a single-item problem.

**Reads never take a write path's place in the queue.** Serialising reads is not safety, it is a
throughput bug; concurrent *writes* from one account are the bot-detection fingerprint, concurrent
reads are not (note 02 §(b.1), §(f.4)).

### 3.7 Secrets, environment and deploy

**Six variables, declared and typed** in `tools/linkedin/convex/convex.config.ts`, so a deploy
that would ship without one fails instead (note 08 §4.8):

```ts
// convex/convex.config.ts
export default defineApp({
  env: {
    UNIPILE_API_KEY: v.string(),        // the one v1 key; v1 has no key scoping, so this is
                                         // unscoped, internal use only, on a rotation list
    UNIPILE_DSN: v.string(),
    UNIPILE_WEBHOOK_SECRET: v.string(),
    ENGINE_FACADE_KEY: v.string(),      // the x-engine-key the Python facade sends
    SLACK_WEBHOOK_URL: v.string(),
    ATTIO_API_KEY: v.string(),
  },
});
```

Read them with `env` imported from `./_generated/server`, never `process.env`, and **never declare
`CONVEX_SITE_URL` or `CONVEX_CLOUD_URL`**: they are already on `env` and redeclaring them fails the
deploy (Convex guidelines; note 08 §3.2).

| Step | What | Source |
|---|---|---|
| 1 | Values live in `.env` on Luka's machine. `npx convex env set --from-file` pushes them into the deployment, dev and production separately; a variable a function expects must exist in every deployment | note 08 §4.6 |
| 2 | `npx convex deploy` **from the repo root**, where `convex.json` points at `tools/linkedin/convex/`. `CONVEX_DEPLOY_KEY` in the environment makes it non-interactive for CI and the swarm | note 08 §6.8; `tools/linkedin/CLAUDE.md` |
| 3 | `--smoke`: `npx convex run control:status`, then a dry-run slot on a two-person cohort, asserting the returned report balances, `applied` is false, and every declared variable reads back non-empty | note 08 §10 |
| 4 | Backups: `tools/linkedin/deploy/backup.sh` (a thin wrapper over `backup.py`) runs a weekly `npx convex export` written **outside git**, to a restricted path Luka holds (`~/backups/linkedin-engine/`), named by ISO week so the **8 retained snapshots are 8 distinct weeks**, oldest deleted on write. Every snapshot carries a `.meta.json` sidecar (the export's start and end instants, a sha256 of the export, and per-table row counts) that gives a restore its exact snapshot instant. The target path is resolved with symlinks followed and checked against being inside ANY git work tree before any directory is created, and the script refuses on the resolved path rather than the one typed. Output is limited to a `snap-<12 hex>` id and the row counts; **the export path and any secret are never printed**. Every run writes the weekly ledger report `tools/linkedin/runs/<date>-linkedin-backup.json`, and `deploy.sh --backup` now delegates to this script rather than exporting inline. There is no point-in-time recovery on serverless and Convex's own manual backups keep 7 days and 2 snapshots, so this is the retention. **A full export carries every message body, so committing one into permanent git history would keep prospect conversations for ever and silently outlive the `messages` table's own 12-month expiry** (F10). Git keeps the daily ledger reports and nothing else | note 08 §5.9, §5.10; review F10 |
| 5 | Rotation: change `.env`, `npx convex env set`, re-register the webhook secret in the Unipile dashboard. **The key is never logged**, the same rule `events.py` already follows for the Slack URL | note 04 §9.2 |

**Two credential rules this pass had to write down, because the previous draft contradicted
itself** (G13).

**The production deploy key does not live in the `.env` every agent reads.** §3.1 says production is
"reached with `CONVEX_DEPLOY_KEY` in `.env`", §3.7 says it "makes it non-interactive for CI and the
swarm", and WPU11's own constraint says "never a production deploy key". A deploy key is a
**full-access admin credential** for the deployment: it can read every table, including every
message body, and it can push code. Putting it in the file the swarm reads hands that to every agent
in every package, which is exactly the thing §3.2 built the shared-secret facade to avoid. **The
rule: `.env.local` holds the dev deployment and `npx convex dev --once` is what packages use; the
production deploy key lives in Luka's own shell or in CI and nowhere the repo's tooling reads.** Q22
stays open and would not change this even if it resolved.

**Rotating `ENGINE_FACADE_KEY` is a paused operation, not a hot swap.** §3.2 says the key is read per
request so "the old value stops working the moment the new one lands", which is true and is the
problem: between `npx convex env set` and the `.env` edit, every in-flight order post gets a 401,
and a 401 is on none of §5.5's positively-classified non-delivery lists, so each one becomes an
unknown submission that has to be resolved through `GET /orders/{orderKey}`. The procedure is
therefore three lines and takes a minute: **`control:pause` globally, set both sides, resume.** For
two seats that is strictly simpler than teaching the router to accept two keys during a window, and
it is the same posture §3.7's restore procedure already takes.

**The hazard that closed itself.** `update-function-configuration --environment` replaced the whole
Lambda environment and `tools/ingest` lost values to it twice. On Convex the environment is
deployment state rather than deploy payload, and a missing declared variable fails the deploy
(note 08 §4.8, §4.9). The mitigation is now structural rather than a script convention. **Backups
do not include environment variables or pending scheduled functions**, which is worth knowing
before a restore (note 08 §5.9, §2.10).

#### Restoring, and why a restore is never a plain rollback

**The trap** (F10). An export is a snapshot of data only. The `outbox` row's existence **is** the
idempotency guarantee (3.3), so restoring an older snapshot deletes outbox rows for messages that
were really delivered and makes those steps eligible again. And because pending scheduled
functions are excluded, restoring the data does not restore the execution either.

**And the deeper trap round two found** (F7). The ordinary reconciler starts from recorded attempts,
and a restore removes precisely the attempts it would need to examine. *"Hold every unresolved outbox
row"* therefore misses every delivery whose row no longer exists at all, which is the exact set the
restore created. Three smaller things were wrong with the old six steps too: restoring control data
can overwrite the pause, because `control` lives in the same backed-up database; zero open slot jobs
does not prove no consumed slot has a live send action attached to it; and S32's rationale rested on
"only canary data is at risk", which stopped being true when §9.5 put real prospects in stage 1.

The procedure is therefore a **quarantine and reconcile**, not a copy, and it runs in eight steps:

| # | Step | Why |
|---|---|---|
| 1 | **`control:pause` globally on the live deployment**, then confirm two things, not one: zero open slot jobs **and** zero seats carrying an `activeAttemptId` | An open slot is a send that has not started; a set attempt lane is a send that may be running right now. Only the second tells you whether a request is in flight |
| 2 | **Restore into a deployment of its own, with outbound provider access disabled**: the target holds no `UNIPILE_API_KEY`, and `control:pause` plus `dryRun` are set **by hand after the restore**, never trusted from the snapshot | The restore overwrites `control`, so a pause that came back from a backup is a pause from whenever the backup was taken. And an isolated deployment is also what keeps the one-provider-session-per-account rule true while two copies of the engine exist |
| 3 | **Quarantine every step that could have been delivered in the gap, including the ones with no surviving row.** Every enrollment whose state or `nextDueAt` falls inside the snapshot-to-now window is marked `quarantineState: "quarantined"`, and every outbox row in it is `quarantined` with `noRetry` until cleared. **The quarantine is built from the enrollment and the calendar, not from the attempt rows**, which is the whole point: the attempts are what the restore deleted | This is the round-two fix. A step whose outbox row vanished looks, to the ordinary reconciler, exactly like a step that was never attempted, and the ordinary reconciler would happily send it again |
| 4 | **Reconcile the quarantined set against provider history *and* the records that live outside the snapshot**: Unipile's sent invitations, relations, chats and messages (v1 has no webhook delivery log to reconcile against -- `/webhooks/conversations/` is v2-only, unreachable with our key), plus the committed daily ledger files under `tools/linkedin/runs/`, the dispatch reports under `tools/ingest/runs/`, and the `linkedin_activities` rows in Attio. Delivered means the step is recorded `sent` with **no second send**; provably absent means the quarantine is cleared; anything else stays quarantined as `needs_human` | The snapshot is not the only record of what happened, and the three that survive it are the only reason step 3 is recoverable rather than merely safe. **The reconciler is §5.5's existing code path, never a one-off script** |
| 5 | **Do not resume unresolved work.** A quarantined step is never released by a clock, only by step 4's evidence or by `control:resolveAttempt` | A restore that resumes on a timer is a restore that double-sends on a timer |
| 6 | Regenerate only *future* eligible work: re-draw today's day plans from scratch, never replay the snapshot's slots | Slot jobs were never in the backup, and a replayed slot is a send with no fresh eligibility check |
| 7 | Release the pause at `maxActionsPerTick = 1` and read the first daily report before restoring normal caps | The same posture as the first real run |
| 8 | **Rehearse all of this once on a deployment of its own**, and commit the rehearsal's report under `tools/linkedin/runs/`. This is **WPU13**, gated on §9.5 stage 3 (S32) | An untested restore is a plan, not a recovery |

#### How WPU13 implements the procedure

- **Step 0** (rehearsal, `--create-target`) starts the isolated target as a local Convex backend inside the run's workdir, addressed as self-hosted (`CONVEX_SELF_HOSTED_URL` plus an admin key). `CONVEX_DEPLOYMENT=local:<name>` is a cloud-project form and failed live. Step 0 also sets `control` to paused + `dryRun` before any code exists, because interval crons fire the moment code is pushed.
- **Step 1** is read-only in the tool: `control:status` reads the state, and the tool refuses to proceed unless a human has already paused the live deployment. It waits for set attempt lanes to clear on their own rather than clearing them itself. In the rehearsal, live is a stand-in restored from the same snapshot and paused by hand (`--live local-standin`), so `fine-ladybug-452` is never read.
- **Step 2** is target isolation: a fresh deployment holding zero seats and an `ENGINE_RESTORE_TARGET` marker, six placeholder variables in place of real secrets, code pushed with an `--env-file` so `.env.local` is never touched, then the export imported, then pause and `dryRun` re-applied by hand and verified, never trusted from the snapshot.
- **Step 3** is applied to the snapshot before import, so a due step is never unquarantined even for a moment. It runs off four bases — `in_flight_at_snapshot`, `due_in_gap`, `event_driven_step_possible`, `withdraw_due_in_gap` — checked against three exemptions that can clear a step immediately.
- **Step 4** works from two closed evidence lists: delivered (an engine provider read, or an Attio `linkedin_activities` row) and absent (due only after the live pause instant, or a committed daily-ledger stop with a definite not-sent code). Everything else stays `needs_human`. `applyQuarantineResolution` is the only verb that writes a resolution.
- **Step 6** is `plan:redrawDay`.
- **Step 7** is withheld by rule until WPU13 passes.

**And the rule that covers the window before WPU13 passes** (round two F7). S32 deferred the
rehearsal on the grounds that only throwaway-seat data was at risk, and §9.5 stage 1 sends real
invitations to real prospects, so that reasoning does not hold on its own. Rather than move the
rehearsal back into a one-day package, the plan takes the other branch and makes it a rule:
**until WPU13 has passed, a seat that has been restored from a snapshot does not resume sending.**
The restore itself may happen at any time; steps 1 to 6 run; and then the seat stays paused until a
human reviews the reconciliation, rather than releasing at step 7. The cost is a canary that stops
for a day. The alternative is an unrehearsed recovery procedure running against real prospects.

**Open for Luka**

- **OI-1, where the gap sends come from — ANSWERED (decisions.md 2026-09-24).** None: the rehearsal makes no LinkedIn action at all. The gap is simulated — synthetic `outbox`/`actionEvents` rows seeded on the target after import, with the target's transport answering from fixtures (`fixtures/unipile/fake/`) — never a real send from any account. Luka's separate "owned account" question was about stage 0's withdrawal probe (answered: Filip), not about this package.
- **OI-2, human pause of the live deployment.** Step 1 is read-only and refuses to proceed unless the live deployment is already paused; the rehearsal cannot pause it on Luka's behalf. A human runs `control:pause` on the live deployment by hand before the rehearsal starts.
- **OI-3, the step 2 vs step 4 provider-key contradiction.** Step 2 puts the isolated target deployment on zero provider access, holding no `UNIPILE_API_KEY`; step 4 reconciles against provider history, which needs exactly the key step 2 withholds. Recommended resolution: the provider-history read in step 4 runs from outside the isolated deployment (the existing facade or probe, on a key never pushed into the isolated deployment), so step 2's isolation is never weakened to satisfy step 4.
- **OI-4, enrollments created after the snapshot.** An enrollment that did not exist yet when the snapshot was taken has no row in the restore to quarantine or reconcile at all; it is simply absent, not merely stale. The eight-step procedure as written covers rows that existed at the snapshot instant; what happens to the ones created in the gap is open.

**Review fixes, 2026-09-24 (WPU13, restore.py/evidence.py, driver-contract pass).** Six confirmed findings fixed against the real Convex/Attio contracts (`reconcile.ts`, `control.ts`, `plan.ts`, `01-crm-schema.md`), none of them exercised live yet:

- Step 4's read of `reconcile:selectQuarantined` was reading the wrong shape (a bare array, not `{"rows": [...]}`) and the wrong id field (`enrollmentKey`, not the doc `enrollmentId`) — a failed or malformed call used to fall through to `{}` and read as "nothing is quarantined any more", clearing every row on no evidence at all (F7). A failed call now holds every row `restore:held_needs_human` instead.
- Every `reconcile:applyQuarantineResolution` call was rejected by its own validator (`enrollmentId` needs the doc id, not the human `<campaignId>#<personId>` string; `outcome` is `delivered|absent|hold`, never `"sent"`; `externalId`/`observedSentAt` are `v.optional`, which a JSON `null` still fails) — fixed, and a rejected call is now held rather than recorded as resolved.
- `control:setDryRun` needs `{dryRun, by, reason}`; a bare `{"dryRun":true}` was rejected outright, so dryRun was never actually re-applied by hand (PRD 3.7 step 2) — the proof only ever passed by accident, off whatever the snapshot's own `dryRun` happened to be.
- `plan:redrawDay`'s `seatId` is the Convex doc id, never the human `seatId` string `control:status` also returns — every redraw used to be rejected, and the regeneration proof read every seat as `missing` against a `dayPlans` table it could never match.
- `--create-target`'s code push went to the typed `--target`, not the deployment step 0 just created, because the env file naming the push's own deployment was written before step 0 swapped the name in.
- `evidence.classify_step`/`gap_orders` read `linkedin_activities`/`campaign_enrollments` as flat dicts; both are real Attio records (`{id, values: {attr: [...]}}`) — D2 could never match a real row and `gap_orders` always returned `[]`. Now reads through `Attio.value`/`Attio.record_id` and a local `_ref_ids` (the `lead`/`person` reference attributes), matching the shape `tools/ingest/events.py` already reads.

**Still open, not fixed here — OI-3 stands as written above.** `--reconcile-key` still pushes the real `UNIPILE_API_KEY` onto the isolated target, because `poll:run`'s action reads its config from its OWN deployment's env (`unipile.loadConfigFromEnv`) and there is no way to make it see a key without setting it there — the "read from outside the isolated deployment" resolution needs either a new Convex query (out of this file's edit scope) or a bespoke Unipile client this package's own docstring says never to build, and OI-3 is explicitly still Luka's call, not guessed at here. What this pass DID fix, in scope: the key no longer sits in `npx`'s own argv (visible in the process list) — it goes into a 0600 file in the run's own workdir via `convex env set --from-file`, deleted immediately after.

**Review fixes, 2026-09-24, second pass (WPU13, restore.py, driver-contract pass II).** Six more confirmed findings fixed, all against `restore.py` itself:

- A row missing from a fresh `reconcile:selectQuarantined` read was recorded as delivered by "provider read" — the prior pass's own note above called that branch "correct by construction," which was wrong: the absence is just as often a malformed/non-array CLI response, per-state `.take(cap)` pagination truncating a real quarantined row out before the quarantine filter runs, or a target-side state change, and `poll:run` cannot clear a restore quarantine at all (a quarantined outbox row is `noRetry: true` and is never selected by `selectAttempts`) while `applyQuarantineResolution` has not run yet for the row at that point. **The branch is removed.** A row absent from the read now holds (`restore:held_needs_human`), full stop — never delivered on no evidence (round two F7, again).
- A hold verdict (from `classify_step`, from a failed `selectQuarantined` call, from a rejected `applyQuarantineResolution` call, or from `--reconcile-key` never being passed) used to be recorded only in this rehearsal's own ledger — `applyQuarantineResolution` (the verb PRD 3.7 step 4 names for "anything else stays quarantined as needs_human") was never actually called for it, so the target kept the snapshot's own state and `status`/`heldEnrollments` would not show the row as needing a human at all. Every hold path now calls the verb with `outcome: "hold"`, which sets `state: needs_human` unconditionally.
- `applyQuarantineResolution`'s return value was never read past its exit code — the verb only clears the quarantine when the enrollment's OWN `nextStepId` on the target matches the `stepId` sent (e.g. an `accept_window_closed` row whose `withdraw_due_in_gap` basis assigns the synthetic step id `"withdraw"`, not necessarily the target's real `nextStepId`), and returns `enrollmentCleared: false` with nothing changed on a mismatch. A rejected match used to still be recorded as resolved. Now the response is parsed and the row holds unless `enrollmentCleared` is exactly `true`.
- A halted/retired/provisioning/seat-paused/Unipile-locked seat draws no plan at all (`plan.ts`'s `drawDayForSeat` eligibility check), but `control:status`'s `localDate` is a required field, so every seat carries one regardless of eligibility — `future_work_regenerated` could never read ineligibility off `local_dates` alone, and an ineligible seat used to read `missing` (a hard failure), making the closed reason `restore:seat_not_eligible_for_draw` unreachable. `future_work_regenerated` now also takes `ineligible_seat_ids`, which `restore.py` computes from the same fields `drawDayForSeat` itself gates on.
- The Attio-activity delivery check (D2) always passed `step_text=None`, so the m1/m2/m3 content-equality half of `classify_step` never ran even though `reconcile:selectQuarantined` already returns each due step's own `text` — any `message_sent` activity for the person after the snapshot (a human message from the mirrored seat, another campaign or seat, a HeyReach-written row) matched on person + event_type + occurred_at alone and falsely cleared the quarantine. `step4_reconcile` now keeps the full live rows from `selectQuarantined` (not just the key set) and passes the matching due step's `text` through.
- Step 5 checked only `ENGINE_RESTORED_FROM_SNAPSHOT`, a marker step 2 itself had set moments earlier — it could never fail on a real regression (a `control:resume` in between), and its one failure path used `restore:redraw_failed`, a step-6 reason. Step 5 now re-reads the target's own live `control:status` and fails under its own new reason, `restore:resumed_before_review`, if the marker is gone OR `paused` is no longer `true`.
- Steps 3 and 6's verification `npx convex export` calls never checked their exit code — a failed export still fell through into `quarantine.read_snapshot_tables`, which raises on a missing/corrupt zip, and that exception matched none of `main()`'s `except` clauses, skipping `write_report` entirely (the ledger law's "a report is written even when a stage does not balance" only holds if the failure is ever caught). Both export calls now check their return code and fail closed under the new `restore:verify_export_failed` reason before touching the zip.

`python3 -m tools.linkedin.deploy.test_restore` (41/41), `test_proofs`/`test_evidence`/`test_quarantine` (all green), `python3 -m tools.linkedin.test_backup` (9/9) and `bash tools/linkedin/deploy/test_deploy.sh` (18/18) all pass. Two new reasons added to this package's own closed list (`reasons.py`): `restore:resumed_before_review`, `restore:verify_export_failed`.

**Also newly understood, worth Luka/whoever owns `reconcile.ts` next reading before the live rehearsal runs:** `poll:run`'s reconcile pass (`selectAttempts`) only ever selects `outbox` rows in `sending`/`reserved`/`indeterminate` state — a restore-quarantined row is `quarantined` with `noRetry: true` and is never selected, so `poll:run` cannot itself clear a quarantined row's state no matter how long the real key stays on the target. The Attio-activity and daily-ledger evidence lanes are the only ones doing real reconciliation work today; a genuine provider-read clear of a restore quarantine has no live code path at all yet (OI-3 territory).

**Measured recovery time:** 26 seconds (rtoSeconds 25.88), measured 2026-09-24 by the WPU13 live rehearsal (`tools/linkedin/runs/2026-09-24-wpu13-restore-rehearsal-2.json`, narrative in the `.md` beside it). That covers steps 0 to 6 on an isolated local Convex backend, restored from the dev snapshot `snap-c25c3632fca0` (80 KB, 15 tables) with a six-row synthetic gap cohort. The live stand-in's setup (10.4 s) and the teardown are excluded. This is machine time only: a real restore adds the human review of every `needs_human` row, and the import grows with the data.

### 3.8 Observability and the daily committed report, under the ledger law

| Layer | What | Source |
|---|---|---|
| **Per run** | A real ledger with stages `select`, `govern`, `send`, `record`, built against the closed vocabulary. **Note 04 §3.8's `lease` stage is dropped**, because there is no lease; **and its `budget` stage stays renamed to `govern`**, because the budget gate is one of six gate groups inside the governor, not a stage of its own | note 04 §3.8 reconciled with note 02 §(e.7) |
| **Per run, persisted** | One `runs` document. **Not a log line**: logs cap at 256 lines per execution at 4 KiB each, and the dashboard's Logs page is for debugging, not for the ledger | note 08 §7.4 |
| **Per decision** | One structured `console.log` line per decision for the Logs page, plus the `decisions` row, which is the durable timeline | note 08 §7.1 |
| **Per day, committed** | `internal.report.daily` rolls the day's `runs` rows into the shape `build_report` already produces. `python3 -m tools.linkedin.daily` pulls it through `GET /report/daily` and writes `tools/linkedin/runs/<date>-daily.json`. **This is the file that goes in git**, and the ledger law is satisfied by the same Python `report.py` it always was | `tools/CLAUDE.md`; note 04 §3.8 |
| **Slack** | From an `internalAction` posting to `SLACK_WEBHOOK_URL`, on: a seat going `disconnected` or `errored`, a day cap hit before mid-afternoon, any row stuck in `sending`, any unbalanced ledger, any run that raised, plus the five incident texts in section 9. **Convex has no native alerting**, and log streaming and Sentry are Professional-plan features we are not buying at launch | note 08 §7.3, §7.5 |
| **Operator reads** | `npx convex run control:status`, `npx convex logs`, `npx convex run --watch` for a live query, and the dashboard's Data, Functions, Logs and Schedules pages | note 08 §7.1, §7.2, §6.9 |

**Two external write paths that can fail silently, and what closes each** (F11). The Attio mirror
and the Slack alert are scheduled actions, and a scheduled action is **at most once and is never
retried by Convex** (note 08 §1.11). The same failure model that forced the send reconciler applies
to them, so each gets a durable repair rather than a hope:

| Path | Completion record | Repair | Why not a retrier component |
|---|---|---|---|
| **Attio mirror** | Keyed on the **transition's own event id**: `actionEvents._id` for a send, the `provider_event_id` for a detection event. Success writes `mirroredAt` against that id | **The reconciler, on the poll pass** (G9), re-runs every mirror with no `mirroredAt` older than one reconcile horizon, idempotently, oldest first, bounded per run. Five consecutive failures raise one Slack line and stop that row retrying itself | Attio writes are already idempotent under our own PUT-versus-PATCH and multiselect rules, so a bounded sweep is enough and a backoff retrier would add a second scheduling system for no gain |
| **Slack alert** | `alertedAt` on the row that raised it, and **the daily report prints every row that raised an alert with no `alertedAt`** | **None. The alert is best effort and this pass removed its repair sweep** (S31) | See below |

**Which sweep, and why the mirror repair needed an owner** (G9). "The existing sweep" was ambiguous
between `sweep.ts`, which is WPU2's TTL deleter, and the reconciler, which is WPU5's. It is the
**reconciler**, on the 30-minute poll pass; `sweep.ts` only ever deletes rows past their own
`expiresAt` and never writes to a third party.

**Why the Slack alert's repair sweep is gone** (S31). The safety action is never the Slack line, it
is the halt: a seat that hits a checkpoint is already `halted` in the database and sending nothing
before any alert is attempted. Tracking per-alert delivery, retrying it in a scheduled sweep and
suppressing it after five failures is machinery for a system nobody is watching, and this one has
two operators and a committed daily report. So an alert is one attempt, its outcome is recorded on
the row, and an un-delivered alert appears in the next daily report as a named line. **The property
that mattered, "nothing is silently lost", is kept by the report; the scheduled repair path is
gone.**

**Attio's own limits, and what the mirror may do about them** (G4). Attio allows **100 reads and 25
writes a second**, and `tools/ingest/attio.py` already self-throttles at 50 and 15 with exponential
backoff on 429 and 5xx. The Convex mirror writes roughly **75 rows a day**, so the limit cannot
bind, and the rule is therefore the simple one: **the mirror never retries inline.** A 429 or a 5xx
leaves `mirroredAt` unset and returns; the reconciler picks it up on the next pass. An inline retry
loop inside an action would hold one of the eight concurrent scheduled slots for the length of its
backoff, which is a real cost for a failure mode our volume cannot produce.

**Dedupe is on `provider_event_id`, not on content** (F11). §6.5's content-based Attio activity
dedupe (`content`, or `event_type` plus `occurred_at`) predates decision D7, which added
`provider_event_id` to `linkedin_activities` as a create-only text field. **The event id is the key
from here on**; the content rule survives only as the fallback for rows written before D7.

**The missing-heartbeat check is external, and it has to be** (F11). An alert scheduled inside an
unavailable deployment cannot announce that deployment's outage. So the daily report carries a
heartbeat and **something outside Convex watches for its absence**: a `GET /report/daily` that is
missing or older than 26 hours is one Slack line **from Python**, not from the engine. That is the
whole of it. **No new observability platform is bought and none is built.**

**And the thing F11 did not say: what runs `daily.py`** (G3). Nothing schedules it. There is no cron
on anybody's laptop and this repo does not have a scheduler outside Convex. So the honest answer,
and the MVP one, is that **`python3 -m tools.linkedin.daily` is step 0 of the operator's daily loop**
(`09-agent-operator.md`), run by whoever runs the loop that day, and its absence is noticed because
the loop did not run rather than because a watchdog fired. **That is acceptable precisely because a
dead engine is a quiet engine**: an unavailable deployment sends nothing, so a missed heartbeat
costs a day of throughput, never a seat. It would stop being acceptable the day the engine could do
harm while unobserved, which on this design it cannot.

**Ledger reason vocabulary** is unchanged from the previous draft and lives in
`tools/linkedin/reasons.py`, mirrored to `convex/reasons.ts` (3.2). Three codes change and one is
added, all mechanism words:

- `lease:held_elsewhere` is **removed**. There is no lease; the equivalent outcome is an OCC
  retry, which is invisible and correct, or `outbox:already_claimed`.
- `control:paused` and `control:dry_run` stay exactly as they are and are now the first two checks
  of every write path.
- `govern:window_unreadable` is **added**, for the fail-closed case in 3.3 where the window read
  comes back at its row cap.
- Five codes are **added by the first review**: `govern:no_window_today` (the campaign window and the
  seat's sanity range do not intersect for this recipient today, F5),
  `outbox:seat_attempt_in_flight` (the seat's `activeAttemptId` is set, F1),
  `send:begin_refused` (the conditional `beginSend` refused after the jitter, F2),
  `sequence:suppression_stale` and `sequence:reply_state_stale` (an observation older than its
  freshness budget could not be refreshed, F6). All five go into `reasons.py` first.
- Four more are **added by round two**: `outbox:retry_armed` (a `released` row re-claimed under a
  new attempt id, the only permitted retry transition, F3), `sequence:order_cancelled` (a create
  refused by a cancellation tombstone, F5), `sequence:abandoned_uncertain` (a human ended an
  irreducibly uncertain attempt through `control:abandonAttempt`, F9) and
  `sequence:restore_quarantine` (a step held because a restore could not prove it undelivered, F7).
  Same rule: `reasons.py` first, then the mirror.

Stage `govern`, stops:

```
govern:kill_switch_global      govern:kill_switch_seat        govern:seat_halted
govern:seat_not_live           govern:seat_paused             govern:holiday
govern:not_a_send_day          govern:outside_business_hours  govern:week_budget_spent
govern:day_cap_spent           govern:total_actions_cap       govern:pending_invites_ceiling
govern:accept_rate_floor       govern:poll_cooldown           govern:min_gap
govern:no_slot_yet             govern:no_slots_left           govern:seat_locked
govern:human_reserve_exhausted govern:checkpoint_cooldown     govern:ramp_cap_spent
govern:window_unreadable       govern:no_window_today
```

Stage `govern`, flags (informational, never change a row's fate, so never enter `balance()`):

```
govern:cap_held_low_accept     govern:near_day_limit          govern:near_week_limit
govern:human_activity_observed govern:penalty_charged         govern:slot_pushed_by_min_gap
```

Stages `select`, `send`, `record`, `events`:

```
control:paused        control:dry_run       select:not_due        select:nothing_due
outbox:already_claimed        outbox:seat_attempt_in_flight        outbox:retry_armed
send:api_429          send:provider_429     send:checkpoint       send:rejected
send:begin_refused    record:maybe_sent
events:duplicate      events:bad_signature  events:unknown_account
```

Stage `sequence` carries note 03 §(c.8)'s eighteen codes plus **six** added by the reviews, for
**twenty-four**: `sequence:suppression_stale` and `sequence:reply_state_stale` from the freshness
rule (§6.2, F6), `sequence:channel_window_open` from the order-time dedupe (§5.7, G6), and
`sequence:order_cancelled`, `sequence:abandoned_uncertain` and `sequence:restore_quarantine` from
round two (F5, F9, F7). **The v1.1 draft said "gains two" and then "unchanged (eighteen codes)" in
consecutive lines** (S13).

The eighteen, so the count is checkable: `sequence:window_closed`, `sequence:budget_exhausted`,
`sequence:spacing`, `sequence:seat_halted`, `sequence:seat_disconnected`,
`sequence:already_connected`, `sequence:invite_pending`, `sequence:email_required`,
`sequence:unreachable`, `sequence:replied`, `sequence:do_not_contact`, `sequence:unsubscribed`,
`sequence:indeterminate`, `sequence:accept_window_expired`, `sequence:invite_withdrawn`,
`sequence:duplicate_profile`, `sequence:no_provider_id`, `sequence:copy_invalid`.

**A `defer` is not a third bucket.** Unchanged: a deferred action is *stopped for this run*, with
its reason code and its `nextEligibleAt` in the `detail` field, and it re-arrives in a later run.
The law holds exactly and the report shows every deferral with its id and reason, never only a
tally (note 02 §(e.7)).

#### What the daily report must contain, for a system that runs continuously

**Why this needed writing down** (G11). The ledger law is stated per **run**, and this engine has no
runs in the sense the rest of the repo means: `tools/ingest` runs once, balances and exits, while the
engine wakes roughly a hundred times a day and never finishes. The law still holds run by run, but a
day's worth of balanced slot runs does not answer the question the report exists to answer, which is
*did every row that should have moved today actually move, and if not, why not*. So the daily report
has two halves.

**Half one, the ledger law, restated for a continuous system.** For each stage in
`select`, `govern`, `send`, `record`, the day's `arrived` equals the day's `passed` plus `stopped`,
summed over every run of that day, with every stop listed by id and reason and never only as a
tally. **A row that was never picked up is neither passed nor stopped: it did not arrive**, and that
is exactly why half two exists. An unbalanced stage makes `daily.py` print the ledger and exit 1
(`tools/CLAUDE.md`), and the report is written anyway.

**Half two, the continuity facts a run-based ledger cannot carry.** Per seat, per day:

| Line | Why it is here |
|---|---|
| Enrollments **due** today, **sent**, **held** (by reason), and **late** with the oldest lateness in hours | The arrival number the ledger cannot produce. A row held every day for a week balances every run and is still a failure |
| Rows in **`needs_human`**, and seats blocked on an **uncertain attempt**, each named | A silently stalled seat looks exactly like a quiet one (§3.3) |
| **Days since last write**, per seat | The 5-day dormancy reset (G3). A ramp reset should never be discovered from the cap |
| **Enrollments created** and **invitations sent**, as two separate numbers | §8.3: `dispatch --max-push N` bounds the first, the governor bounds the second |
| **Human invitations observed**, and the **`resolution: unknown`** count | The human reserve is a policy allowance against a residual risk (§6.7), and the unknown count is the only signal that a human is withdrawing by hand (G2) |
| **Rows held by `govern:no_window_today`, counted per recipient cohort**, and the **`recipientTzSource: default`** count | "We are under-serving the west coast" as a number rather than a suspicion (§7.5), and how much of the list has no real state at all (G1) |
| **Webhook loss** and **detection lag**, each with its denominator printed, in separate blocks from organic invite-to-accept time | F12, §6.6 |
| **Alerts raised with no `alertedAt`** | The only thing that catches a Slack post that failed, now that its repair sweep is gone (S31) |
| **Budget consumption** against the drawn cap and the rolling week, and **maybe-sent** rows | Unchanged. The rolling figures are summed off `chargeAt`, and **unresolved rows are listed separately with their `reservedAt`**, because they are pinned in the window until they resolve (F4) |
| **Suppression refreshes attempted, refreshed, rejected as stale, and failed**, per seat, with the count of rows held by `sequence:suppression_stale` | A push-only interface failed quietly during quiet hours; this is how a failing refresh path stops being quiet (round two F1) |
| **Rows quarantined by a restore**, named, with the age of the oldest | A quarantine that nobody clears is a sequence that has silently stopped (round two F7) |
| **The acceptance cohort**: matured invitations, positively confirmed accepts, and **withdrawals as their own line**, never subtracted from the denominator | Withdrawal is a reported fact, not a denominator adjustment (round two F6) |

### 3.9 Kill switches, and the pause-deployment gotcha

Section 2.4's four layers, with their Convex mechanics. The rules on the switch itself are
unchanged: it is not reachable from application code, it is read fresh on every decision, and it
records who set it, when and why.

| # | Switch | Mechanism | Latency | Reaches |
|---|---|---|---|---|
| 1 | `control:pause` (global) | Sets `paused` on the `global` control document **and cancels every open slot's scheduled job** with `ctx.scheduler.cancel`. Reads keep running | next slot run, and immediate for anything already cancelled | every seat |
| 2 | `control:seatPause <id>` | The same on one seat's control document, cancelling that seat's open slots. **More than 5 days paused means it resumes into ramp W1** | same | one seat |
| 3 | `control:setDryRun` | `dryRun` on the global document. Every step runs, the network write is skipped, and a full run report is still produced with `applied: false`. **This is the rehearsal switch and it is what makes the swarm safe to iterate** | next slot run | every seat |
| 4 | Dashboard **Pause deployment** | New function calls error, crons are skipped, and **scheduled jobs queue rather than cancel** | immediate | the whole deployment, webhooks included |

**The gotcha, and the rule that disarms it.** Pausing the deployment does **not** cancel the day's
slot jobs; it queues them, and they all fire on Resume (note 08 §7.10). For a slot-scheduled
engine that is a burst of sends at the worst possible moment. Two things make it harmless and both
are requirements, not suggestions:

1. **Always `control:pause` before pausing the deployment, and never Resume with the control
   switch cleared.** Layer 4 is the last resort, layer 1 is the first move.
2. **Every queued slot run reads the control documents before it does anything**, so a drained
   queue expires its slots with `govern:kill_switch_global` instead of sending. The drain runs 8
   jobs at a time and each one is milliseconds (note 08 §8.7).

**What a pause must never do** (F2). `control:paused` stops **new** writes: no reserve, no
`beginSend`, no new network call. It does **not** stop `send.record`, the reconciler, the polls or
the mirror repair. A send that already left our process cannot be recalled, and refusing to write
down what happened to it is how a real delivery becomes an invisible one, which is the precise way
a short-circuit-everything rule can suppress the record of a send that already happened. **The rule
in one line: a pause blocks causing an effect, never recording one.** A stopped sequence still does
not advance while paused: recording a result writes the outcome, clears the attempt, and leaves
`nextDueAt` exactly where it was.

**Un-halting is deliberately annoying** and is a separate act from un-pausing: a named human, a
recorded reason, and the seat comes back at ramp W1, never at its pre-incident volume. `resume`
also re-draws today's plan, so a seat coming back does not inherit a plan drawn for a day it did
not work. **A seat blocked on an uncertain attempt is not un-blocked by `resume`**: that is a
reconciliation, not a pause (invariant I6).

### 3.10 Local testing, and what cannot be tested offline

**Everything except the two race questions runs offline, in memory, with no deployment**
(note 08 §6.1, §6.10).

| Layer | Tool | Detail |
|---|---|---|
| **Pure governor** | `vitest` | `decide()`, the slot draw, the window walk and the ramp are pure functions over plain inputs. A simulated business week is a loop over timestamps, not a timer, because `now` is an explicit argument. A frozen-clock week replays byte-identically from the recorded seed |
| **Convex functions** | `convex-test` + `vitest` + `@edge-runtime/vm` | `convexTest(schema, import.meta.glob("./**/*.ts"))`, then `t.mutation`, `t.query`, `t.action` and `t.run` for direct database setup. `environment: "edge-runtime"` in the vitest config. Test files live inside `convex/` |
| **HTTP actions** | `t.fetch(path, init)` | The webhook tests post a signed body, a wrong signature, a re-serialised body and a duplicate delivery. `t.fetch` is unaffected by a global `fetch` stub |
| **Unipile** | `vi.stubGlobal("fetch", ...)` | The `FakeUnipile` fixture set from 10.3 becomes the stubbed `fetch`'s response table. No network ever, in any test, in WPU1 to WPU10 |
| **Scheduled chains** | `vi.useFakeTimers()` plus `t.finishAllScheduledFunctions(vi.runAllTimers)` | Proves reserve to send to record to Attio mirror end to end without waiting |
| **Time between the steps** | `vi.setSystemTime` **between** the reserve and `beginSend` | See below. Running the chain to completion instantly is the default and it is the one that hides F2 and F7 |

**Frozen clocks, and the test that the default harness silently cannot write** (G10). A Convex
mutation's `Date.now()` is fixed for the whole transaction, in production as well as in tests, which
is why the jitter lives in the action **between** two mutations and why `decide()` takes `now` as an
argument. The trap is in the harness: `t.finishAllScheduledFunctions(vi.runAllTimers)` drains the
scheduled chain at one instant, so `beginSend` runs at the same `now` as its own reserve and **the
late-execution re-check can never fail**. That re-check is the whole of F2 and half of F7. Two rules
follow, and WPU4 carries both as named tests: every write-path mutation reads `Date.now()` **once**,
at its start, and passes it down rather than re-reading it; and at least one test advances
`vi.setSystemTime` by twenty minutes between the reserve and `beginSend`, crosses the window close
in that gap, and asserts `send:begin_refused` with the claim released and the row late rather than
re-anchored.

**The two things `convex-test` cannot prove**, because it does not simulate the OCC retry path
(note 08 §6.5): whether two concurrent `drawDay` mutations for the same seat-day produce exactly
one plan, and whether two concurrent `runSlot`s on one seat produce exactly one `reserved` event.
Both are answered on the dev deployment `fine-ladybug-452` in **WPU11**, not in wave 1, because
wave 1 is offline by constraint. They are open questions Q19 and Q20.

**The three rehearsal levels an agent uses, in order:**

1. `npx vitest run --config tools/linkedin/vitest.config.ts`: fixtures, in-memory backend,
   `FakeUnipile`. Free, instant, offline.
2. `npx convex run tick:dryRunSlot '{"seatId":"..."}'` against the **dev** deployment with
   `dryRun` engaged: real schema, real enrollments, no network write, a real report with
   `applied: false`.
3. `npx convex deploy` then the `--smoke` step: the deployed code, dry run, ledger must balance.

**Only after all three does anything real get sent, and the first real run uses
`maxActionsPerTick = 1`.**

---

## 4 · Seat lifecycle

All of this section is note 01 unless stated otherwise.

### 4.1 Connection method per seat type

| Seat type | Method | Why | Cost accepted | Source |
|---|---|---|---|---|
| **Mahan's throwaway (now)** | **Hosted Auth.** Unipile hosts the login page; our backend never sees a password, and we hold only an `account_id` | Lowest secret custody, works today, and the canary is exactly where we want the least coupling. A `disconnected` webhook pages a human with a reconnect link | One human action per disconnect | note 01 §1.1, §1.7 option 1 |
| **Daily-driver seats (Luka, Mahan real), later** | **Custom Auth, cookie method**, with `user_agent` sent verbatim and the proxy country pinned to match the human | Cookie auth **does not create a second LinkedIn session**; it rides the human's own. That removes the "two live access points on one account" condition that five independent sources name as one of LinkedIn's strongest restriction signals | If the human logs out of that browser, or its session rotates, the engine goes down with it. An incorrect `user_agent` is separately documented to disconnect the human's own browser too | note 01 §1.1, §2.2, §2.4, §2.5 point 1 |
| **Not adopted: credentials plus "Infinite login"** | Store the seat's LinkedIn password and 2FA shared secret, auto-reconnect via our own TOTP generator | Highest uptime | Stores a live copy of Luka's or Mahan's LinkedIn password in our infrastructure. A real security decision, not a free win. **D4, closed exactly that way**: password plus 2FA secret on the throwaway seat only, never on a daily driver (§11.1, WPU7's constraint). This cell still called it open (S11) | note 01 §1.4, §1.7 option 3 |

**No LinkedIn or Unipile source describes what happens when one account is accessed from two
live environments at once** (note 01 §2.3). The cookie recommendation above rests on five
independent practitioner and vendor sources, not on documentation, and note 01 labels it as
this file's own synthesis. It is a risk-weighted choice, not a proven one.

### 4.2 Proxy selection

| Rule | Detail | Source |
|---|---|---|
| The proxy is automatic and mandatory for LinkedIn, fixed per account, not rotating | Unipile's model; bring-your-own is supported | note 01 §2 preamble |
| Pin the country explicitly rather than letting Unipile infer it from the connecting IP | `config.linkedin.auto_proxy_config.country`. UAE (`ae`) is in the published country list, which matters for a Dubai-based seat owner | note 01 §2.1 |
| If the human uses a consistent city or ISP, consider a custom static proxy in that same city | So the automation's network fingerprint does not read as a second, distant location | note 01 §2.5 point 2 |
| If credentials must be used instead of cookies, the mitigation is scheduling, not architecture | Restrict writes to hours the human is unlikely to be on LinkedIn; never let a manual send and an automated send land in the same short window | note 01 §2.5 point 3 |
| Verify the assigned proxy matches, from the dashboard or an IP lookup | A throwaway-seat test, not an assumption | note 01 §"Tests" item 3 |

### 4.3 States

**Where the first two rows of axis 1 actually live** (S35). `connecting` and `needs_checkpoint` are
"our tracking" and the previous draft's schema had nowhere to put them: `unipileStatus` is Unipile's
six-value union and `governState` is our six-value lifecycle, and neither has a `connecting` member.
Rather than add a seventh state to either union, a seat that is connecting is `governState:
"provisioning"` and carries `connectPhase` (`auth_link_sent` or `needs_checkpoint`),
`checkpointType` and `connectIntentExpiresAt` (§3.3). **The state count stays at six on both axes**
and the two tracking rows get a home.

**Two axes, not one, and conflating them is a real bug.** Note 01 describes the seat's
*connection* state in Unipile's vocabulary (written against v2's `Account.status`; v1 carries the
same concepts through `sources[].status` instead, see §4.6) plus one state of ours. Note 02 §(e.1) describes
the seat's *governor* lifecycle, which is what decides whether writes are allowed. They are stored
as two fields (`unipile_status` and `govern_state`, section 3.3) because a seat can be `running`
on Unipile and `halted` for us at the same time, which is exactly what note 01's
`halted_by_governor` was describing.

**Axis 1, the connection state** (note 01):

| State | Source of truth | Meaning | Engine may send? |
|---|---|---|---|
| `connecting` | our tracking | Auth Link generated or Custom Auth intent started. 5-minute clock if a checkpoint appears | no |
| `needs_checkpoint` | sub-state of `connecting` | One of 2FA / OTP / IN_APP_VALIDATION / CAPTCHA / PHONE_REGISTER outstanding | no |
| `running` | Unipile `status` | Operational | **yes** |
| `degraded` / `partial` | Unipile `status` | Mixed status across LinkedIn products on one account. Only relevant once a seat also carries Sales Navigator or Recruiter | no, until `metadata.products_connection_status` is inspected |
| `errored` | Unipile `status` | Service interruption, proxy or provider or Unipile infra. Unipile auto-retries | no |
| `disconnected` | Unipile `status` | Credentials required. 401 `provider/invalid_authorization` on every call. No auto-recovery | no |
| `paused` | Unipile `status` | Our subscription is inactive. 403 `api/inactive_subscription`. **Not a LinkedIn signal at all** | no |
| `locked` | Unipile `is_locked` | Unipile has banned the account from its own platform | no, terminal pending Unipile support |
| `halted_by_governor` | **ours** | Our own pacer or checkpoint handler stopped this seat for a safety reason, independent of what Unipile reports. **Can be true while Unipile still says `running`** | no |

**Axis 2, the governor lifecycle** (note 02 §(e.1)). A seat is in exactly one of these.

| State | Writes | Reads | Entered by | Left by |
|---|---|---|---|---|
| `provisioning` | no | no | seat created | Unipile status reaches `running` and a first successful read |
| `ramping` | **yes, at the ramp stage's cap** | yes | from `provisioning`, from any halt release, or after a pause longer than 5 days | ramp stage 4 completed with its gates met |
| `active` | yes, at the full drawn cap | yes | ramp completed | any halt trigger, an operator pause, or the dormancy timeout |
| `paused` | no | **yes** | an operator, or a per-seat kill switch | an operator. **More than 5 days paused resumes into `ramping` stage 1** |
| `halted` | **no** | **yes** | any halt trigger. **Sticky** | **a named human only**, recorded with who, when and why. **Always resumes into `ramping` stage 1** |
| `retired` | no | no | an operator retires the seat | never |

**Reads continue in `paused` and `halted` on purpose.** If the picture goes stale the moment a
seat is stopped, we lose the accept and human-activity data exactly when we most need to know
what happened. Reconciliation is not outreach (note 02 §(e.1)).

**The halt triggers, as a closed list** (note 02 §(e.1)). Any one flips the seat to `halted`
immediately, mid-batch, and pages a human:

1. Unipile account status reports anything other than the healthy set.
2. Any LinkedIn checkpoint: `2FA`, `OTP`, `IN_APP_VALIDATION`, `CAPTCHA`, `PHONE_REGISTER`.
3. A `422 cannot_resend_yet`. **See the correction in section 5.6: the type inside the 422
   decides whether this halts the lead or the seat.**
4. Two rate-limit errors within one hour, or three within 24 hours, on the same seat.
5. Any response classifying as `account_restricted`.
6. Accept rate below 15% on a seat that is `active` and past its 30-invite denominator.
7. A reconciliation showing the seat's rolling 7-day invitation count above the hard stop,
   meaning the machine and the human together already overshot.

**Nothing on that list ever retries** (invariant I14).

### 4.4 Transitions and who acts

| From | To | Trigger | Who acts | Source |
|---|---|---|---|---|
| (none) | `connecting` | We call Create Auth Link or Start Auth Intent | Engine | note 01 §"Transitions" |
| `connecting` | `needs_checkpoint` | Unipile returns 202 with a checkpoint type | Unipile | note 01 |
| `needs_checkpoint` | `running` | Checkpoint solved inside the 5-minute intent | Human | note 01 |
| `needs_checkpoint` | (intent dies) | 5 minutes elapse unsolved. Then 408, then 400 once the intent self-destructs | Nobody; restart from `connecting` | note 01 §1.2 |
| `running` | `errored` | Proxy or provider failure | Unipile detects, auto-retries | note 01 |
| `errored` | `running` | Retry succeeds, or a human replaces a custom proxy | Unipile or human | note 01 |
| `running` | `disconnected` | Credentials revoked, session ended, or a LinkedIn-side restriction that kills the session | LinkedIn-side; Unipile reports | note 01 |
| `disconnected` | `connecting` (`reconnect`) | Hosted Auth "Create Auth Link" with `type: "reconnect"` and the existing `account_id`, which is **human-only with no automatic retry of any kind**. On the cookie path only, resubmit the newest cookie; **retry hourly for 4 hours, then ask the human** | Human on Hosted Auth; engine then human on cookies | note 01 §1.6 |
| `running` | `paused` | Org subscription lapses | Billing owner | note 01 |
| `running` | `locked` | Unipile bans the account (`api/account_restricted`, `is_locked: true`) | Unipile | note 01 |
| `locked` | (terminal) | Contact Unipile support with the provider id | Human | note 01 |
| `running` | `halted_by_governor` | A checkpoint reappears mid-session, a `422`/`429 provider/*` fires, or an unusual-activity pattern is detected | **Engine's governor, immediately, no retry** | note 01 |
| `halted_by_governor` | `running` | A human reviews the cause, confirms resolution, and clears the halt after the cool-down appropriate to the trigger | **Human, never automatic** | note 01 |

**`account.status.running` is a recovery signal, not an initial-connect signal.** The
"ready" signal for a brand-new account is `account.add`, fired once with the running account
already in the payload (note 01 §1.5).

#### What happens when the throwaway's session dies at 02:00, and who is paged

**The gap this closes** (G3). The canary runs on **Hosted Auth**, and note 01 §1.6's hourly retry
for four hours is the **cookie** path. Hosted Auth has no automatic reconnect: it needs a human in a
browser, following a link, on that account. Note 01 says nothing anywhere about time of day. So the
honest statement is the one the plan has to make rather than avoid:

- **A Hosted Auth disconnect at night is a seat that is down until somebody wakes up.** Nothing
  retries, nothing degrades gracefully, and that is fine: a disconnected seat sends nothing, every
  freshness budget in §6.2 fails its refresh and holds its write, and the failure mode is lost
  throughput, not a burned account.
- **Mahan is paged for the throwaway seat, Luka is the escalation after 24 hours**, which is the
  ownership decisions batch 3 already set (Mahan owns the seat, Luka decides halts). The Slack line
  is §9.4's "account disconnected" text.
- **The interaction that actually costs something is the 5-day dormancy reset.** §2.3 and §4.3 send a
  seat with no writes for more than 5 consecutive days back to ramp W1. A Friday-night disconnect
  noticed on Monday is three days and harmless; one noticed the following Wednesday is six and
  **silently throws away four weeks of ramp**. So the daily report prints **days since last write per
  seat**, and the Slack line fires again at day 3, naming the reset that lands at day 5. **A ramp
  reset should never be something we discover from the cap.**

### 4.5 Checkpoints and restrictions to actions

The rule governing every row: **retrying through a checkpoint is what converts a soft warning
into a hard restriction.** Every "halt" row means no automatic retry, ever, and a page to a
human (note 01 §3.3; prior-art §(e) checkpoint row).

| Signal | Where it surfaces | Time-boxed? | Action | Source |
|---|---|---|---|---|
| `2FA`, `OTP` | Connect/reconnect | Yes, 5-minute intent | Solve immediately (human). `POST /accounts/checkpoint` with the numeric `code`; `/checkpoint/resend` retriggers | note 01 §1.2, §3.3 |
| `IN_APP_VALIDATION` | Connect/reconnect | Yes, 5 minutes | Page the human to approve on their phone, or send `code: "TRY_ANOTHER_WAY"` to force a code-based method | note 01 §1.2, §3.3 |
| `CAPTCHA` | Connect/reconnect, and can recur on actions | Yes at connect | **Halt and page a human.** No automatic solve exists in the docs, and the docs themselves truncate at this section | note 01 §1.2, §3.3, open question 1 |
| `PHONE_REGISTER` | Connect/reconnect | Yes, 5 minutes | Page the human for a phone number in international format, then solve as a 2FA code | note 01 §1.2, §3.3 |
| `disconnected` status | Ongoing | No | **Halt that seat's lane, page a human.** Not retry-able | note 01 §3.3 |
| `errored`, `reason: proxy` | Ongoing | No | Retry later; Unipile auto-retries. Replace the proxy if custom. Notify on-call, no page | note 01 §3.3, §"Alerts" |
| `paused` status | Ongoing | No | Fix billing. Not a LinkedIn signal | note 01 §3.3 |
| `is_locked: true` / `api/account_restricted` | Link time or ongoing | No | **Hard stop.** Do not retry linking. Contact Unipile support with the provider id. Page immediately | note 01 §3.3, §"Alerts" |
| `429 api/too_many_requests` | Any Methods API call | Yes, `retry-after` present | Retry after the stated window. Repeated hits tighten the pacer, not just wait once | note 01 §3.3, §4.4 |
| `429 provider/too_many_requests` | Any Methods API call | **No reliable window**, because LinkedIn's own limiter already fired and Unipile cannot know when it will accept again | **Halt that seat's lane for the rest of the pacing window.** The documented remedy is to lower the Unipile limit, not to retry smarter | note 01 §3.3, §4.4 |
| `422 provider/unprocessable_entity` | Sending an invitation | No | **Halt and page a human.** See the correction in section 5.6: the *type* inside the 422 decides whether this halts the lead or the seat's week | note 01 §3.3; note 03 §(a.3) |
| Unusual-activity banner / temporary restriction | Indirectly, as `disconnected` or `errored`, or a banner the human sees | No fixed clock. A few days to roughly two weeks, first offence | **Halt and page a human** | note 01 §3.2, §3.3 |
| Identity verification hold | Indirectly, or the human sees the Persona prompt | Clock starts on submission, not on the restriction | **Halt and page a human** to complete the ID check personally. 1 to 10 business days clean; weeks on a name mismatch. **No API resolves this** | note 01 §3.2, §3.3 |
| Automation-suspension notice (LinkedIn names the tool) | A banner the human sees, or a `disconnected` status | Yes, LinkedIn prints the re-enable time in the notice | **Halt and stay halted until the printed time.** Do not reconnect early. Repeated suspensions escalate toward permanent | note 01 §3.2, §3.3; note 07 §1.1 |
| Session collision / unexpected new-device prompt | Not a distinct Unipile code; an unplanned `disconnected`, or the human logged out of their own browser | No | Treat as a design smell, not a retry-able error. Halt, investigate the schedule and method overlap, do not reconnect and continue the same pattern | note 01 §3.3 |

### 4.6 Health reads, and what they do not tell us

All read-only, none of them costs a write (note 01 §5).

| Signal | Endpoint (v1) | What it returns | Source |
|---|---|---|---|
| Connection health | `GET /api/v1/accounts/{id}` | `object: "Account"`: `id`, `name`, `type`, `created_at`, `connection_params`, `groups`, `sources[]` (each `{id, status}`, status OK/STOPPED/ERROR/CREDENTIALS/PERMISSIONS/CONNECTING). **No top-level `status` and no `is_locked`** on the live body | note 01 §5; fixtures `account_get.json`, `account_get_after.json` |
| Bulk health across seats | `GET /api/v1/accounts?limit&cursor` | `{object: "AccountList", items, cursor}`, plus live-observed `total_count` and `status_counts`, filterable by `status` or `provider` | note 01 §5; fixture `accounts_list.json` |
| Pending invitation count | `GET /api/v1/users/invite/sent?account_id&limit&cursor` | `{object: "InvitationList", items: [InvitationSent], cursor}` (flat items, not nested); no documented `total_count` on this route -- alarm on page count against the withdrawal thresholds instead | note 01 §5; fixture `invitations_sent_page.json` |
| Connection count | `GET /api/v1/users/relations?account_id&limit&cursor` | `{object: "UserRelationsList", items: [UserRelation], cursor}` (flat items); no documented `total_count` here either | note 01 §5; fixture `relations_page.json` |
| SSI | **No dedicated endpoint on v1 either.** Only the raw escape hatch (see note 01 §5's worked example) | Unparsed LinkedIn internal response. **Not a stable documented field**; it could change without a Unipile changelog entry | note 01 §5, open question 5 |
| Restriction, pushed | `account.locked` / `account.unlocked` webhooks | The closest thing to a push-based restriction signal; delivered without an HMAC signature on v1 (decisions.md 2026-09-18 13:43) | note 01 §5 |
| Restriction, pulled | **No `is_locked` field on v1.** Read `sources[].status`: `CREDENTIALS` and `PERMISSIONS` map to disconnected/needs_human, `ERROR`/`STOPPED` to errored (decisions.md 2026-09-18 14:23) | No boolean, no reason code either way | note 01 §5 |

**Not documented anywhere:** any endpoint reporting LinkedIn's own internal restriction
level, warning count or trust score. Unipile's v1 account object carries no "pending restriction"
field short of `sources[].status` actually flipping away from `OK` (note 01 §5).

### 4.7 Alerts

| Signal | Alert | Latency target | Source |
|---|---|---|---|
| `account.status.disconnected` webhook | Page the seat owner with a reconnect link. **Do not rely on the webhook alone: poll account status hourly as a backstop** -- v1 webhooks carry no delivery guarantee stronger than the retry ladder note 05 §3 records, and polling is the source of truth regardless (decisions.md 2026-09-18 13:43) | Within minutes | note 01 §"Alerts" |
| `account.status.errored`, `reason: proxy` | Notify on-call, no page | Same business day | note 01 §"Alerts" |
| `is_locked: true` / `api/account_restricted` | Page immediately, hard stop | Immediate | note 01 §"Alerts" |
| Any checkpoint beyond 2FA/OTP appearing outside the initial connect flow | Page immediately | Immediate, 5-minute clock | note 01 §"Alerts" |
| `422 provider/unprocessable_entity` or repeated `429 provider/too_many_requests` on sends | Page on-call, auto-set `halted_by_governor` | Immediate | note 01 §"Alerts" |
| Pending-invitation `total_count` crosses **250** | Notify on-call | Same business day | note 01 §"Alerts" says 400 and prior-art §(e) says 400/500; **this PRD follows §2.3's 250 alarm and 350 stop** and this row was the last place the old pair survived (S8) |
| Seat `halted_by_governor` longer than the expected cool-down with no human action | Escalate | Daily digest until cleared | note 01 §"Alerts" |

---

## 5 · Sequence engine

All of this section is note 03 unless stated otherwise. The state machine is already written
twice in public MIT code (YALC and openclaw) and **neither copy is safe to lift as-is**
(note 03 §(a)).

### 5.1 The sequence definition format

One definition per Campaigns-tab row, generated from
`context/strategy/linkedin-sequences-2026-09-16.md` by the same parser that feeds
`campaign_reconcile` (note 03 §(c.1)):

```yaml
id: li/podcast/L4/Owner/note      # matches the Campaigns tab row, column A
channel: linkedin
variant: note                     # note | no-note
seat: mahan-throwaway             # one seat per campaign; campaigns are dedicated per seat

request:
  note: "{{first_name}}, working on a podcast about AI in property management, ..."
  # omit the whole `request.note` key for variant: no-note.
  # An empty string is a DIFFERENT call from an absent field and must not be sent.
  max_chars: 300                  # Unipile's documented cap; our own gate stays at 280
  requires_hook: true             # D8, per campaign. See below (G5)

accept:
  window_days: 7                  # ACCEPT_CHECK_DAYS, 1..30
  withdraw_after_days: 21         # >= window_days
  late_accept_resumes: true       # an accept between window_days and withdrawal still starts m1

steps:
  - id: m1
    anchor: on_accept
    delay_business_days: 0
    body: "{{first_name}}, {{outreach_hook}} ..."
  - id: m2
    anchor: m1
    delay_business_days: 3
  - id: m3
    anchor: m2
    delay_business_days: 7

end:
  no_reply_grace_days: 14         # after m3, calendar days, then Completed - no reply
variables: [first_name, company_name, outreach_hook, sender_first_name]
```

**Divergence from `11-linkedin-heyreach.md`, and which this PRD follows.** That file states
the gaps as calendar days ("message 2 after 3 days"). Notes 03 §(c.1) and 06 §5 both convert
them to **business days**, because a calendar gap can land message 2 on a Saturday, forcing a
choice between a weekend send (against the quiet-hours rule) and a silent 1 to 2 day drift.
**This PRD follows notes 03 and 06: business days.** The integration itself is unchanged; only
the arithmetic is.

**Also unchanged from `11-linkedin-heyreach.md` §2:** the campaign's own accept-check wait
defaults to 7 days and is overridable 1 to 30 per spec. A 1-day wait silently ends the
sequence for anyone who accepts later, which is the exact regression that file records fixing
on 2026-09-17.

**Loader rules, each a pre-flight failure rather than a runtime surprise** (note 03 §(c.1)):

- `anchor` is `on_accept` or the id of an earlier step. No forward references, no absolute days.
- `delay_business_days` is counted **in the seat's timezone, never the lead's**, because we do
  not know the lead's timezone and Unipile does not supply one. (Note 06 §5 wants the *send
  window* gated on the intersection of seat and lead local hours; see the reconciliation in
  section 7.4. The *delay arithmetic* stays seat-local either way.)
- Every `{{variable}}` in every body, including inside `request.note`, is in the `variables`
  list and resolves non-empty at fill time. **Unipile performs no substitution.**
- Every body passes `normalizeOutboundText` (collapse `\r\n` and `\r` to `\n`, then trim)
  **before it is stored**, so the stored body and the read-back body are byte-comparable for
  the verifier. Without this the verifier is useless (note 03 §(a.2)).
- `note` length checked against 300 at load, against our own 280 at pre-flight.
- `withdraw_after_days >= accept.window_days`, and `no_reply_grace_days > 0`.
- **`request.requires_hook` is a required boolean on every `variant: note` campaign and is absent on
  every `no-note` one.** This is decision D8 and the previous draft had it in three places that did
  not agree: §11.1 said it was "carried as `note_requires_hook` in the sequence definition" and cited
  note 03 §(c.1), which never mentions it; the schema had `enrollments.noteRequiresHook`; and this
  format block had no such key (G5). The source is note 08 §9.6's order payload, not note 03. It now
  exists in all four places that need it: here, on `campaigns` (where the campaign-level decision
  belongs), on the order, and on `enrollments` (frozen at enrollment with the copy).
- **What the gate does, and when.** A `note` campaign with `requires_hook: true` and a person whose
  `outreach_hook` is empty is **excluded at pre-flight, before enrollment** (§7.3 rule 1), never held
  at send time. By the time a slot fires the copy is already rendered and frozen (§7.3 rule 7), so a
  missing hook at that point is not a hold, it is a bug that the no-brace gate would have caught
  three days earlier.

### 5.2 Per-lead runtime state

One document per `(campaign, person)` in `enrollments`, fields as in section 3.3. **This is the
only mutable state the engine owns; Attio is a mirror, never the source of truth for
scheduling** (note 03 §(c.2)).

### 5.3 Transitions onto Attio's existing outcome vocabulary

`campaign_enrollments.outcome` is a **closed select and a bad option cannot be un-created**
(`01-crm-schema.md`), so the engine's states map onto the existing nine values and carry the
detail in `step_reached`, a text field that already exists (note 03 §(c.3)).

| From | Event | To | `linkedin_activities` | Person | Enrollment |
|---|---|---|---|---|---|
| (none) | planner pick written | `planned` | none | none | create: person, company, `campaign_name`, `enrolled_date` = today, `channel` = LinkedIn, `provider` = `unipile`, `outcome` = Active |
| `planned` | pre-flight passes, write-ahead | `invite_sending` | none | none | none |
| `invite_sending` | `200 UserInvitationSent` | `invite_sent` | `connection_request_sent`, Outbound, `content` = the note or blank | `last_contacted` = today; `contact_status` Not contacted to In sequence | `last_contacted`; `first_sent` if blank; `step_reached` = `invite` |
| `invite_sending` | `422 already_connected`, or pre-flight `network_distance == FIRST_DEGREE` | `connected` | none (no invitation happened) | none yet | `step_reached` = `already_connected` |
| `invite_sending` | 504 / `errors/request_timeout` | `invite_indeterminate` | none | none | none |
| `invite_sending` | any definitely-not-sent error | `planned` or terminal | none | none | `Never sent` if terminal |
| `invite_sent` | relation appears, any source | `connected` | `connection_request_accepted`, **Inbound**, blank | **nothing** (an accept is a touch, not a reply) | `last_contacted` = today |
| `invite_sent` | `accept.window_days` passes | `accept_window_closed` | none | none | none, still Active |
| `accept_window_closed` | accept arrives, `late_accept_resumes` | `connected` | as above | nothing | as above |
| `accept_window_closed` | `withdraw_after_days` passes, withdrawal succeeds | `withdrawn` (terminal) | `connection_request_withdrawn`, Outbound, blank | `contact_status` to Contacted - no reply if still In sequence | `outcome` = **Completed - no reply**; `ended_date`; `step_reached` = `invite_withdrawn` |
| `connected` | m1 due, write-ahead | `m1_sending` | none | none | none |
| `m1_sending` | `201 ChatStarted` or `MessageSent` | `m1_sent` | `message_sent`, Outbound, content = body | `last_contacted`; `contact_status` to In sequence | `last_contacted`; `first_sent` if blank; `step_reached` = `m1` |
| `m1_sent` / `m2_sent` | next step due | `m2_sending` / `m3_sending` then `_sent` | same | same | `step_reached` = `m2` / `m3` |
| any non-terminal | inbound message, `is_sender == false` | `replied` (terminal for sending) | `every_message_reply_received`, Inbound, their text truncated to 2000 | `last_replied` = today | `replied_date`; `replies` + 1. **`outcome` stays Active** until a human classifies it (**D5, closed**: the engine never classifies sentiment) |
| `m3_sent` | `no_reply_grace_days` pass | `completed_no_reply` | none | `contact_status` to Contacted - no reply if still In sequence | `outcome` = Completed - no reply; `ended_date`; `step_reached` = `m3` |
| any | stop word in a reply | `unsubscribed` | none extra | **`do_not_contact` = true**; `contact_status` = Unsubscribed | `outcome` = Unsubscribed; `ended_date` |
| any | unreachable-class error | `unreachable` | none | none | `outcome` = **Never sent** if no touch yet, else Completed - no reply; `step_reached` = the error code |
| any non-terminal | seat halted | `paused_seat_halted` | none | none | `outcome` = **Paused**. Reverts to Active on resume |
| `planned` / `invite_sending` | dispatch rollback | `never_sent` | none | none | `outcome` = **Never sent** (the existing Dispatcher rollback path) |

Three rules on the Attio side that keep the two channels from drifting (note 03 §(c.3)):

- **Never write `Bounced` from the LinkedIn lane.** In `events.py` the email `Bounced` path
  also sets `email_verification = Invalid`, so any report reading `outcome == Bounced` as a
  deliverability signal would be poisoned. `Never sent` plus `step_reached` says the same
  thing with no schema change.
- **Never bump `emails_sent` for a LinkedIn message.** That is the email counter;
  `step_reached` carries LinkedIn progress, exactly as the HeyReach lane does today.
- **Activity dedupe is on `provider_event_id`** (**D7, closed**: the field was added to
  `linkedin_activities` as create-only text). `_activity_exists`'s old keys, `content` for
  message-bearing events and `event_type` plus `occurred_at` for the blank ones, survive only as
  the fallback for rows written before D7 (§3.8). **This bullet cited an open D8 until this pass;
  D8 is the note hook gate and D7 is closed** (S11).

### 5.4 Due-step computation, in business days and the seat's timezone

```
def due_at(anchor_utc, n_business_days, seat, campaign, recipient_tz) -> datetime_utc:
    # STEP 1. The delay arithmetic is seat-local, always (note 03 (c.1)).
    cursor = anchor_utc
    counted = 0
    while counted < n_business_days:
        cursor += 1 day
        if weekday_of(cursor, seat.tz) in seat.active_days:
            counted += 1
    # STEP 2. The sendability gate is the INTERSECTION, not the seat's own
    # window (F5). window(d) returns the campaign's send window for date d,
    # evaluated in recipient_tz, intersected with the seat's 07:00 to 23:00
    # sanity range in seat.tz, minus the seat's holidays.
    d = date_of(cursor, seat.tz)
    for _ in range(8):                             # the eight-day horizon of 2.5
        w = window(d, campaign, recipient_tz, seat)
        if w is None:                              # empty intersection for this date
            d = next_day(d); continue
        if cursor <= w.open:
            return w.open + random(0, 45 min)      # never exactly the open
        if cursor < w.close:
            return cursor                          # time of day preserved
        d = next_day(d)                            # past today's close: try tomorrow
    return None                                    # 8 days, no opening: govern:no_window_today
```

**The previous draft's version of this block read `seat.window_start` and `seat.window_end`, a
single seat-local window that F5 removed** (S10). It is rewritten here so the one piece of
executable-looking text in section 5 says what §2.3 and §7.5 say.

| Property | Rule | Why | Source |
|---|---|---|---|
| Direction | Count **forward from the anchor**, not backward from now | "N active days after the event" is the intuitive reading and the one the copy doc implies | note 03 §(c.4), §(a.1) |
| Time of day | **Preserved.** A 3-business-day delay anchored Friday 16:00 comes due Wednesday 16:00, not Wednesday 00:00 | | note 03 §(a.1) property 2 |
| Timezone | **The delay arithmetic is seat-local; the sendability gate is the intersection** (§2.3, §7.5). Every weekday and business-day count runs in the seat's IANA timezone and anchors are stored in UTC; the window comparison additionally runs in the **recipient's** zone, which rides on the enrollment order. A DST change moves both local windows, not the anchor | | note 03 §(c.4); review F5 |
| `n = 0` | Means "the next open slot", not "now". m1 on accept still waits for the window | | note 03 §(c.4) |
| Window boundary | Resume at a **random 0 to 45 minute offset**, never exactly 09:00 | InstaPy's `sleepyhead`. Resuming at exactly 09:00 every day is a pattern | note 03 §(c.4); prior-art §(e) |
| Daily budget accounting | **There is no rollover. The day's consumption is a true rolling 24-hour sum** off `chargeAt`, compared against the drawn cap belonging to the seat-local date the slot was drawn for | Invariant I1 requires rolling accounting and the v1.0 draft's "roll at local midnight" contradicted it outright (F7). YALC's `isToday` bug, comparing UTC date strings while the window is seat-local, is the thing rolling windows were written against; the answer is not a better midnight, it is no midnight. **The seat-local date still selects which day plan and which drawn cap apply. It never resets a counter** | note 03 §(a.4) item 2; note 02 §(e.2); review F7 |
| Tick selection | Rows where `next_due_at <= now` **and** the seat is `running` **and** the seat has budget in that action's bucket **and** the campaign's window intersected with the seat's sanity range is open right now **for that row's own recipient timezone**, ordered by `next_due_at` ascending so the oldest debt clears first. **An ineligible oldest row is skipped, never blocking**: the tick takes the oldest row eligible at this instant, and the skipped row is reported as held with its reason (F5) | | note 03 §(c.4); review F5 |
| Due is not sendable | A step due during a closed window, a halt or a budget exhaustion is **late, never skipped, and never re-anchored.** Lateness is a reported number, not an error | | note 03 §(c.4), §(a.1) property 4 |
| A reservation that executes late | The budget is charged at **reserve** time and stays charged, and the rolling windows read **`chargeAt`, which is the reserve instant only until the attempt resolves**. When `beginSend` runs materially later it re-anchors `chargeAt` forward to its own commit instant, and `record` re-anchors it again to the provider's own send time when one is returned; while the attempt is unresolved the row is **pinned in the window and cannot age out at all**. A late execution can therefore be refused by its own re-check, can never spend a second unit, **and can never free its slot in the rolling window before the send it paid for actually happened** | Charging at reserve and re-checking at execution stops an overshoot *now*; re-anchoring the charge at completion stops the overshoot *twenty-four hours from now*, which the previous rule did not (F7, round two F4). The 20-minute delayed-send case of §3.10 is the named test | note 02 §(f.5); review F7; round two F4 |
| Spacing after a late execution | The 90-second floor and `seats.lastWriteAt` read the previous action's **completion**, never its reservation; `lastReserveAt` exists for audit and nothing paces off it | Otherwise a reservation that executed twenty minutes late lets the next one start ninety seconds after a send that happened twenty minutes ago, which is a burst wearing a gap's clothes (round two F4) | round two F4 |

### 5.5 Write-ahead idempotency and verify-before-retry

**Unipile documents no idempotency key on any write route.** The whole guarantee is ours
(note 03 §(c.5); note 05 §1.2; note 04 §3.3).

**The key** is `(campaign_id, person_id, step_id)`, unique in `outbox`. `step_id` is one of
`invite`, `m1`, `m2`, `m3`, `withdraw`. **A step with a `sent` row is never attempted again,
full stop; the key is the row's existence, not a header.**

**The three-outcome call:**

| # | Step | Detail |
|---|---|---|
| 1 | Claim | Insert-if-absent on the outbox row, `state = claimed`, with `attempts[step] += 1` and the seat's fence at claim time, inside the reserve mutation. If the row exists, stop with `outbox:already_claimed` |
| 2 | Reserve budget | **Before the send, never after.** An over-count under-sends by one; an under-count breaches a LinkedIn cap. Day and week move together or not at all |
| 3 | Mark `sending` | Conditional on the row still being `claimed` **and** the epoch still ours. After this line a crash is a maybe-sent |
| 4 | Send | The only network write in the tick |
| 5a | Success | `sent` with the returned `invitation_id` / `message_id` / `chat_id`, advance the enrollment, mark the day's slot consumed, then mirror to Attio |
| 5b | Classified definite failure | 400 content, `422 already_connected`, `cannot_invite_attendee`, `blocked_recipient` and the rest of the not-sent set: roll back or terminate with the matching ledger code. Safe, because LinkedIn refused before doing anything |
| 5c | **Timeout** (`errors/request_timeout` or HTTP 504) | `state = <step>_indeterminate`, **charge the budget**, do not retry in this tick. openclaw's own reasoning: timed-out writes may still have landed; retrying blindly risks double-sending |

**Crash recovery.** The row is already `sending` from step 4 of §3.4, so on the next poll pass the engine sweeps
every `*_sending` row older than the call timeout plus a minute into `*_indeterminate`, **and the
seat's `activeAttemptId` stays set through that sweep** (invariant I6): the sweep changes what we
believe about the attempt, it never frees the lane. There is no window in which a delivered message
has no row. This is the exact failure a public
operator watched happen on 601 requests: the sender wrote "sent" only after the message went
out, so a crash in between double-messaged someone (note 03 §(c.5); prior-art §(f)).

**Verify before retry**, on the next tick and never inline, because Unipile's cached reads lag
30 to 60 seconds behind LinkedIn (note 03 §(a.2), §(c.5)):

| Step | Read | Match on |
|---|---|---|
| `invite` | `GET /users/invite/sent` (pending), then relations, then the profile | `invited_user_id == provider_id`; if absent from pending, `network_distance == FIRST_DEGREE` means it was sent **and** accepted |
| `m1` (start chat) | `GET /chats?after=<sending_started_at - 5 min>`, then that chat's messages | a chat whose attendee provider id matches, containing a message with `is_sender == true` and normalised text equal to our stored body |
| `m2`, `m3` | `GET /chats/{chat_id}/messages?after=<sending_started_at - 5 min>` | `is_sender == true` and normalised text equality |
| `withdraw` | `GET /users/invite/sent` | the `invitation_id` is gone |

**Found means promote** to `<step>_sent` with the discovered id and **no second send**.

**Not found does not mean not sent, and this is the change the review forced** (F3). Repeated
absence from a cached, pending-only or incompletely paginated read is weak evidence. Unipile's own
reads lag 30 to 60 seconds behind LinkedIn; `GET /users/invite/sent` is **pending-only**, so an
invitation that was sent *and accepted* is absent for the right reason; and whether that route even
paginates is still open (Q7). **Nothing in the bundle offers a bounded-consistency guarantee that
makes thirty minutes decisive**, so thirty minutes no longer authorises a retry.

| Verification outcome | What it means | What happens |
|---|---|---|
| **Positive delivery evidence** | the id is in the list, the relation exists, the chat carries our normalised body, or `network_distance == FIRST_DEGREE` | `<step>_sent`. The budget stays charged and `chargeAt` is anchored to the observed send time. **No second send, ever** |
| **Certainly not delivered** | LinkedIn or Unipile said so, or no byte of the request ever left us | **Its disposition from the table below**, which is a retry in exactly two cases and something else in all the others |
| **Everything else, including three clean absences over thirty minutes** | unknown | The attempt stays **charged and pinned in the rolling window**, the enrollment moves to **`needs_human`**, the seat's `activeAttemptId` stays held (invariant I6), and one Slack line names the row. **No automatic retry** |

**Delivery certainty is an attribute; the disposition is a separate decision** (round two F3). The
v1.2 draft conflated them: it put `blocked_recipient`, `invalid_message`, `already_connected` and
`limit_exceeded` on a list headed *"retry exactly once"*, while §5.6 rules 6 to 9 required
termination, a campaign halt, an alternate transition and a quota stop for those same four. Knowing
a request did not deliver is not permission to send it again. So every error carries two fields,
`delivered` and `disposition`, and the second is what the engine acts on:

| Error, as classified by `errors.ts` | `delivered` | Disposition | What that means |
|---|---|---|---|
| `400 errors/too_many_characters`, `422 errors/invalid_message` | no | **halt_campaign** | Every lead would hit it (§5.6 rule 7). The campaign goes not-live and no row retries |
| `422 already_connected`, or a pre-flight `network_distance == FIRST_DEGREE` | no | **transition** | The enrollment moves to `connected` **without sending**. Nothing is retried, because nothing needs to be |
| `422 cannot_resend_yet` | no | **terminate_step** | A pending invitation to this target already exists (note 03's telemetry reading). The invite step ends with `sequence:invite_pending`; the seat is untouched |
| `errors/blocked_recipient`, `cannot_invite_attendee`, `user_unreachable`, `invalid_recipient`, `resource_access_restricted`, `errors/resource_not_found` on the recipient | no | **terminate** | The lead ends `unreachable` (§5.6 rule 6). Never retried |
| `errors/limit_exceeded`, or a `429` whose response body we hold | no | **defer** | The seat's invitations stop for the rest of the rolling window (§5.6 rule 9). The step keeps its place in the queue and **no attempt is consumed**; it is a calendar event, not a failure of this row |
| repeated `429 provider/*`, any checkpoint, `account_restricted` | no | **halt_seat** | The sticky halt (§4.3). Nothing on the halt list ever retries (I14) |
| DNS failure, TLS failure, or a connection refused **before any byte of the request was written** | no | **retry_once** | Nothing reached Unipile, so nothing can have landed |
| The write-ahead row still `claimed`, never advanced to `sending` | no | **retry_once** | The process died **before** `beginSend` committed and no fetch was ever issued |
| A timeout, a 5xx, or a dropped connection after the request was written | **unknown** | **needs_human** | Charged, pinned, parked. Never retried by any code path |

**The retry list is exactly two rows long, and both of them are "the network write never happened".**
Nothing may be added to either the certainty column or the retry disposition by inference.

**How a released row becomes a new permitted attempt** (round two F3). The claim rule refuses any
existing outbox row, so a `retry_once` disposition needs a defined transition rather than a hope. It
is one conditional move inside the next reserve mutation: a row in `released` whose `disposition` is
`retry_once`, whose `retriesUsed` is 0 and whose `noRetry` is false may go back to `claimed` **under
a new `attemptId` and the seat's current fence**, appending the prior attempt to `attemptHistory`,
incrementing `retriesUsed` and stamping `outbox:retry_armed` in the ledger. Every other state, and
every second retry, is `outbox:already_claimed`. The prior attempt's evidence is never overwritten,
which is what lets a late positive from attempt 1 still resolve after attempt 2 has started.

**A timeout is on none of that list and never will be.** It is the exact failure the public
601-request run died on, and the write-ahead row is what preserves the evidence of the attempt.
**What the write-ahead row cannot supply is exactly-once delivery at a provider with no idempotency
key**, which is why the honest answer to an ambiguous send is a human, not a retry.

**Late evidence is accepted, and it restarts nothing** (F3). An invitation or message that turns up
in a later poll, days after its attempt went to `needs_human`, is recorded against the **original**
attempt: the outbox row becomes `sent` with the discovered id, the action event's `chargeAt` is
anchored to the observed send time and `resolvedAt` is set, and the whole attempt history is
preserved. If the enrollment was cancelled in the meantime, **the fact is recorded and the sequence
stays cancelled**. The engine never resurrects a sequence a human or a stop rule ended.

**And recording a fact is not the same act as owning the lane** (round two F9). The two were fused:
`record` refused anything carrying a retired attempt id as stale, which is correct for the lane and
wrong for the evidence, because the same rule that stops a zombie from advancing a sequence also
threw away a late positive from an attempt a human had already released. They are separated:

| The call carries | May write | May never write |
|---|---|---|
| the seat's **current** attempt id | everything: outcome, enrollment advance, lane cleared, mirror and alert scheduled | |
| a **retired** attempt id (abandoned, superseded, or resolved by a human) | the outbox row's terminal state, the discovered `externalId`, the action event's `resolvedAt` and re-anchored `chargeAt`, an Attio activity row for the delivery | `seats.activeAttemptId`, `enrollments.state`, `nextDueAt`, or any scheduled follow-up |

**A retired attempt can prove what it did. It can never decide what happens next.**

**What `needs_human` costs, stated plainly.** One row parked for a human is one slot and a few
minutes of attention. One automatic retry of a send that actually landed is a duplicate invitation
to a real person, from an account we are trying to keep. The asymmetry that sets every other default
in §2.1 sets this one too.

#### The runbook for a stuck row, and the two verbs it needs

**The hole this closes** (G12). Invariant I6 says an uncertain attempt blocks the seat "until the
reconciler or a human resolves it", and §5.5 sends unresolved attempts to `needs_human`. Nothing in
the previous draft let a human resolve either one. `control` had `pause`, `resume`, `seatPause`,
`seatResume`, `setDryRun`, `halt`, `release` and `status`, and none of them touches an attempt or an
enrollment. **A seat could therefore enter a state only a human can leave, with no door.**

| # | Step | Who | Command |
|---|---|---|---|
| 1 | The Slack line names the seat, the enrollment and the step. **Nothing is retried while you read it** | Mahan owns the throwaway seat, Luka owns the halt call (decisions batch 3) | |
| 2 | Read the row's own evidence first: which step, what the attempt window was, what the verifier looked for and did not find | either | `npx convex run control:status '{"seatId":"..."}'` |
| 3 | **Open LinkedIn directly on that account** and look for the artefact: the invitation in Sent, or the message in the thread. This is the only authoritative answer and no API substitutes for it | the seat owner | |
| 4 | **It is there.** Record it as sent. The outbox row becomes `sent`, the action event's `chargeAt` is anchored to the send time you actually observed in LinkedIn and `resolvedAt` is set so the row can finally age out, the enrollment advances, the seat's lane frees | either | `npx convex run control:resolveAttempt '{"attemptId":"...","outcome":"sent","externalId":"...","by":"mahan","note":"..."}'` |
| 5 | **It is not there.** Record it as not sent. The outbox row is released, the budget charge **stays** (the attempt happened even if the artefact did not), and the step becomes eligible at a later slot under a fresh reserve | either | `...resolveAttempt` with `"outcome":"not_sent"` |
| 6 | **You cannot tell**, which happens when LinkedIn shows nothing and the read side lags. **Abandon the attempt**: this is the one verb that both ends the enrollment and frees the seat, which is why step 6 could not use `resolveEnrollment` | either | `npx convex run control:abandonAttempt '{"attemptId":"...","terminal":"unreachable","by":"...","reason":"..."}'` |
| 7 | Every one of these writes who, when and why, and appears in the next daily report | | |

**Three verbs, all human-only, all recorded, none reachable from application code** (the same three
rules §2.4 puts on the kill switch).

| Verb | Ends the enrollment | Clears the lane | Keeps the charge | Retry after |
|---|---|---|---|---|
| `control:resolveAttempt` `outcome: sent` | no, it advances | **yes**, conditionally on it still naming that attempt | yes, re-anchored to the observed send time | not applicable: the step is sent |
| `control:resolveAttempt` `outcome: not_sent` | no | **yes** | yes, at `reservedAt` | yes, the step becomes eligible under a fresh reserve |
| `control:abandonAttempt` | **yes**, with a terminal outcome from the closed list | **yes** | yes | **never**: it sets `outbox.noRetry`, permanently |
| `control:resolveEnrollment` | **yes** | no, deliberately | unchanged | not applicable |
| `control:releaseSuppression` | no | no | unchanged | clears a `localHold` a human decided was wrong |

**Why `abandonAttempt` had to exist** (round two F9). The cannot-tell branch used
`resolveEnrollment`, which ends the enrollment and is the only one of the listed lane-clearing
operations it is **not**: `resolveAttempt`, `record` and the reconciler were the exclusive list. So
the branch written for a human to abandon an irreducibly uncertain attempt left the seat blocked on
the attempt it had just abandoned. The new verb does the whole act in the right order: bump the
fence so the old invocation's `beginSend` and `record` can no longer act, end the enrollment, keep
the charge, set the permanent no-retry marker, and **then** release the lane conditionally.
`resolveEnrollment` stays for the case it was actually written for, which is ending a `needs_human`
enrollment on a seat whose lane is already free.

### 5.6 The nine stop rules

Evaluated at the tick **and re-evaluated inside the conditional `beginSend` mutation, immediately
before the one fetch** (§3.4), because a reply can land in the seconds between, and because a send
action can start materially after its reservation or be paused during its own jitter (F2).
`beginSend` checks in one transaction: the seat's `activeAttemptId` still names this attempt; the
global and seat control rows are not paused and not in dry run; the seat is healthy, not halted and
not locked; **`suppressions` carries an explicit `clear` inside its freshness budget, which the send
action refreshed from Attio moments earlier in step 3 of §3.4** (round two F1); the step is not
quarantined and carries no `noRetry`; the recipient is still eligible under the rules
below; and **both time windows are open right now for this recipient**. Any one failing releases the
claim cleanly with `send:begin_refused`, and the row is late, never re-anchored.

**And the mirror-image rule, which matters more** (F2). These checks gate **causing** an effect,
never **recording** one. `send.record`, the reconciler, the polls and the mirror repair run while
paused, while halted and while stopped. A stop rule that fired between reservation and fetch
prevents the send; it must never prevent writing down a send that already happened, because
**an already-started external request cannot be recalled** and the only thing worse than an unwanted
send is an unwanted send with no record of it. Recording while paused writes the outcome and
**does not advance a stopped sequence**.

| # | Rule | Signal | Effect |
|---|---|---|---|
| 1 | **Reply** | any message on the seat with `is_sender == false` and `message_type` in {`MESSAGE`, `INMAIL_REPLY`} resolving to a non-terminal lead | `replied`, stop sending, write the reply to Attio, Slack ping |
| 2 | **Accepted then replied** | same rule. **An accept alone is explicitly not a reply**, which is already how `events.py` treats `connection_request_accepted` | no `last_replied`, no `replies` bump on the accept |
| 3 | **Reply to a pending invitation** | same rule, arriving in `invite_sent` or `accept_window_closed`. Unipile documents that a chat is created in this case without an accept | `replied`. **Crucially the later accept must not then trigger m1** |
| 4 | **Stop words** | case-insensitive, word-boundary match on the reply body: `stop`, `unsubscribe`, `remove me`, `take me off`, `do not contact`, `stop contacting` | `do_not_contact = true` on the person, enrollment `Unsubscribed`. LinkedIn has no unsubscribe mechanism, so this is our own courtesy rule on top of rule 1 |
| 5 | **`do_not_contact`** | the Attio checkbox, checked at fill and again at tick | never send; `Never sent` if no touch yet |
| 6 | **Bounce equivalents** | `errors/resource_not_found` / 404 on the profile, `errors/blocked_recipient`, `errors/user_unreachable`, `errors/invalid_recipient`, `errors/resource_access_restricted`, `errors/cannot_invite_attendee`, and `errors/no_connection_with_recipient` **after** a claimed accept | terminate the lead, never retry. `no_connection_with_recipient` additionally means the accept detection was wrong: revert to `invite_sent` once, then terminate |
| 7 | **Copy failure** | `400 errors/too_many_characters`, `422 errors/invalid_message` | halt the **campaign**, not the lead. Every lead would hit it |
| 8 | **Seat halt** | `checkpoint`, `account_restricted`, `account_disconnected`, the `account.status.disconnected`/`.errored` webhook (v1, unsigned -- shared-secret header verified instead), or repeated 429 | halt that seat's lane, page a human, **no automatic retry ever**. Non-terminal leads to `paused_seat_halted` / Attio `Paused`, `next_due_at` **frozen** |
| 9 | **Quota** | `errors/limit_exceeded`, or the invite response's `usage >= 90` | stop the seat's invitations for the rest of the rolling window. A calendar event, not a retry |

**A correction this PRD carries forward.** The prior-art governor table reads
`422 cannot_resend_yet` as the weekly-invitation-limit signal. openclaw's error map, built
from roughly 90 days of production telemetry, reads it as *a pending invitation to this target
already exists*, which is per-target, not per-week; the quota type in the same enum is
`errors/limit_exceeded`. **Both halt something, but different things: one halts the seat's
week, the other resolves one lead.** Unipile does not document which type comes back at the
weekly ceiling, so the first real 422 from a live seat must be captured and pinned in a
fixture before we trust either reading (note 03 §(a.3), open question 4). **This PRD follows
note 03 over the prior-art file**, because note 03's source is telemetry and the prior-art
file's is inference.

### 5.7 Exclusivity rules, already law in the planner

The engine inherits these and **must never create an enrollment the planner did not
authorise** (note 03 §(c.7); `tools/planner/models.py`, `fill.py`):

| Rule | Constant | Meaning |
|---|---|---|
| 2 people per account per 14 days, LinkedIn | `LINKEDIN_ACCOUNT_CAP = 2` | counted by `fill.linkedin_active` as **distinct people** with a LinkedIn enrollment inside the window whose outcome is not `Never sent` |
| One channel per person per 14 days | `CHANNEL_WINDOW_DAYS = 14` | `fill.other_channel_open` blocks a LinkedIn pick when the person has a non-`Never sent` enrollment on the other channel inside the window. An enrollment with no `channel` value reads as `Email`, never as unknown |
| 4 people per account, channel-blind | `account_state.ACCOUNT_CAP = 4` | also counts LinkedIn-active people. Conservative in the right direction: it can only bind early |
| Cross-lane exclusion | memory `cross-lane-exclusion-gap` | exclude the other lane's enrollees before any dispatch |

**The engine's own addition**, a duplicate-person rule the planner cannot see because it only
appears after provider-id resolution: two picks in one run that resolve to the same classic
`provider_id`, or a pick whose person already has a non-terminal LinkedIn state on the other
seat. Both stop with `sequence:duplicate_profile` (note 03 §(c.7), edge case 5).

#### Where each of these rules is actually enforced, and the one the engine cannot see

**The gap this closes** (G6). The previous draft enforced every rule above in the **planner**, at
fill time, and then said the engine "must never create an enrollment the planner did not authorise"
without giving the engine any way to check. A planner run and an order post are separated by a
network hop, a retry and possibly a crash, so "the planner already checked" is a hope, not a gate.
`POST /orders` now refuses at acceptance time, inside Convex, in the same mutation that would create
the enrollment:

| Rule | Enforced where | How |
|---|---|---|
| **Duplicate person across seats** | **Convex, at order acceptance** | `by_personId_and_state` on `enrollments` (§3.3's one four-index exception). A person with any non-terminal LinkedIn enrollment on any seat is refused with `sequence:duplicate_profile` |
| **Duplicate person in one dispatch batch** | **Convex, at order acceptance** | The same index. The second order in the batch loses; `orderKey` idempotency does not cover it, because two different campaigns give two different keys for one person |
| **2 people per account per 14 days, LinkedIn** | **Python, at fill time** | A company-scoped Attio query. The engine holds no company, so it genuinely cannot check this one |
| **One channel per person per 14 days** | **Both, and this is the important half** | The engine cannot see the email lane at all: those enrollments live in Attio and never reach Convex. So Python checks it at fill time **and** the `POST /suppression` push (§3.2) carries, per person, the end of any open email-channel window. `beginSend` refuses a row whose window is still open with `sequence:channel_window_open`, under the same freshness budget as the rest of suppression. **A stale suppression answer holds the send** (I15) |
| **Cross-lane exclusion** | **Python, at fill time** | Unchanged (memory `cross-lane-exclusion-gap`) |

**Why the engine gets the last word on the channel rule and not the first.** The planner's check is
minutes or hours old by the time a slot fires; the suppression push is minutes old by contract
(§6.2). Neither is authoritative on its own, and the cheap correct answer is that the planner
decides who is *eligible* and the engine decides whether that is *still* true immediately before
the one fetch, which is what `beginSend` was already for.

### 5.8 Dangerous behaviours not to port

Five from YALC, each with the line that causes it (note 03 §(a.4)):

| # | Behaviour | Why it is dangerous | Our fix |
|---|---|---|---|
| 1 | The `catch` block reverts a pending state to the prior state on **any** error, including a 504 | A timeout that actually delivered is rolled back to "not sent" and the next run sends again. This is the observed double-send | openclaw's third path: `indeterminate`, charge the budget, verify before retry |
| 2 | `isToday()` compares UTC date strings while the send window is seat-local | The daily budget rolls at UTC midnight, mid-afternoon for a US seat | **No midnight at all.** A true rolling 24-hour sum off `chargeAt` (I1, §5.4, F7, round two F4). **This cell said "roll at local midnight" until this pass, contradicting the invariant the same review wrote** (S9) |
| 3 | `hasReplied` fails **open** on a database error, deliberately, so an outage cannot freeze the tracker | Fail-open here means messaging someone who told you to stop | **Fail closed**: skip the send and stop the row with a ledger code. A missed send costs one slot; a send to someone who replied costs the relationship |
| 4 | Reply polling covers only `DM1_Sent` and `DM2_Sent` | A reply arriving while the invite is still pending, which Unipile explicitly documents as possible, is invisible | The reply watcher covers **every** non-terminal state |
| 5 | `checkReplies` compares a Unipile `account_id` against a provider `sender_id` | They are never equal, so the guard never fires and our own outbound message in a fresh chat reads as a reply | Use the Message object's `is_sender` boolean |

**One more to verify rather than reject:** `checkAcceptances` reads `rel.provider_id` off
relation items, but the documented `UserRelation` object has `member_id`, `member_urn`,
`connection_urn` and `public_identifier` and **no `provider_id`**. Either the v1 SDK
normalises it or that code path matches nothing. Confirm against a live response before
copying the join (note 03 §(a.4)).

**Also not ported:** YALC's generic YAML-driven `sequence-engine.ts`. It is the prettier
design and the unused one: calendar-day only, no send window, no rate limiter, no idempotency,
and nothing in the tracker calls it (note 03 §(a.1)).

---

## 6 · Detection: accepts and replies

All of this section is note 05 unless stated otherwise.

### 6.1 Sources of truth, ranked

| Rank | Source | Strength | Weakness |
|---|---|---|---|
| 1 | **`network_distance == FIRST_DEGREE` from a direct profile fetch** (`GET /api/v1/users/{identifier}?account_id`) | LinkedIn's own relationship state, read live, not a diff against a cached list. The strongest single-call confirmation | Costs a profile fetch from the metered pool. Use `notify: false` so it is not spent as a second visible profile view |
| 2 | **The relations list diffed against our own sent-invitation record** (`GET /api/v1/users/relations?account_id&limit&cursor`) | The standard method, and what the most-starred public Unipile campaign engine actually ships | Cursor-only pagination (confirmed live, run 30: `body.cursor` is a string), and **the endpoint Unipile attaches a disconnection warning to** |
| 3 | **`relation.new` webhook** | Free, no call | **An accelerator, never a replacement.** It is Unipile's own background poll re-surfaced to us, with a documented ceiling of up to 8 hours on v1, which is the version we run |
| 4 | **Disappearance from the sent-invitations list** | Cheap | **Weakest alone.** Disappearance does not distinguish accept from reject from expiry from withdrawal. Use it only as a trigger to run source 1 or 2 on that person |
| 5 | **`message.new` on a note-carrying invitation** | Real-time and free | Only covers the four `note` campaigns, and **a recipient can reply to the note without accepting**, so a chat existing is not proof of a connection. Confirm with source 1 before branching |

**The rule that falls out, and it is invariant I16:** no state is written only by a webhook path,
and the engine must be correct if every webhook is lost (note 05 §5.3; note 04 §3.5).

**A fact worth stating plainly, because it removes most of the pressure from this whole section.**
`relation.new` is **not a push from LinkedIn**. Unipile's own words: *"this webhook is not
real-time, as LinkedIn does not support real-time events for this action. We poll the relation
list at random intervals... the webhook event may be triggered up to 8 hours after the connection
is accepted."* We pay for Unipile's polling latency either way (note 05 §1.4).

**Superseded evidence, kept for the record:** the v2 accept-detection guide silently drops the
8-hour claim and the webhook method entirely, listing only two methods, while `relation.new` is
still a live v2 event type. This was part of the evaluation before the v1 decision (v2 (not ours),
decisions.md 2026-09-18 13:43) and does not describe our design: we run v1, where the 8-hour
ceiling and the webhook method both stand (note 05 §1.4; note 03 §(a) finding 3).

### 6.2 Poll cadences, under Unipile's limits

| Poll | Cadence | The constraint it respects | Source |
|---|---|---|---|
| **Relations** | **Every 4 hours per seat, at a randomised offset, first page only unless the cursor moved** | The "batches of 500, max 4 calls per hour" number is documented on Unipile's v2 page (not ours; directional evidence only). The behavioural rule that binds us, v1: *"we do not recommend polling every hour or at fixed times, such as 8:00 AM daily"*. Unipile's account-lifecycle page lists non-randomised relation polling as a **documented cause of disconnection** on either version | note 05 §1.1, §5.2; note 02 §(d) |
| **Sent invitations** | **Hourly at a randomised offset** | **Neither Unipile warning names this endpoint.** Unlisted routes fall under the v1 catch-all of 100 per day per account, so 24 calls is 24% of that budget. **This is a deliberate divergence from note 05 §5.2**, which puts it on the same 4-hour cadence as relations; **followed note 02 §(c.3)**, because the hourly poll is what shrinks the human blind window from four hours to one, and it is a different endpoint from the one carrying the disconnection warning | note 02 §(c.3) over note 05 §5.2 |
| **Chats and messages** | **Hourly, with `after: <last-seen-timestamp>` rather than paging the whole inbox, plus the per-conversation 5-minute refresh before any follow-up** (the freshness table below: the hourly cadence keeps the picture, it does not authorise a send) | Messaging has its own separate rate budget. **Note 05 §5.2 recommends every 15 to 30 minutes; followed note 02 §(d)'s hourly**, because the message poll now also carries the human-accounting job and shares the governor's poll budget, and `message.new` is the accelerator that makes an hour acceptable | note 02 §(d) over note 05 §5.2 |
| **Account health** | On the 4-hour poll, plus **hourly as a backstop for `disconnected`**, because polling -- not the webhook -- is the source of truth on v1 (decisions.md 2026-09-18 13:43) | note 01 §"Alerts" | note 01 |

**First page only, and what that rule is allowed to conclude** (F6). If the first page of relations
returns nothing new since the last poll, stop paging. **That is a cost decision, not a proof**:
Unipile documents no ordering or coverage guarantee on the relations list, so an unchanged first
page does not establish that nothing changed deeper in it. Page deeper when the diff shows more new
relations than one page can hold, **and additionally walk the full chain once every 24 hours per
seat**, budgeted like any other poll, so a deep change cannot hide behind a stable first page
indefinitely (note 05 §5.2).

**Cursors advance only after durable processing.** A page's cursor is persisted in the same mutation
that writes the rows that page produced, never before the fetching action returns. A crash mid-page
re-reads that page, which is free because every write on the path is idempotent.

**An incomplete invitation snapshot is `unknown`, never disappearance.** If a paginated read fails,
times out or comes back at its own row cap, the rows we did not see **keep their previous state**
and the fold records `coverage: partial` for that seat and hour. §6.1's weakest source,
"disappearance from the sent list", already only triggers a confirmation read; under partial
coverage it does not even do that.

#### Freshness requirements, per observation

**A successful local read is not the same as a fresh one** (invariant I16, F6). Each observation
class carries a maximum age. A write whose evidence is older refreshes first, and **a failed refresh
holds the write**.

| Observation | Maximum age before a write may depend on it | Refresh call | On a failed refresh |
|---|---|---|---|
| **Reply on this conversation** | **5 minutes**, before any message step | `GET /chats/{chat_id}/messages?after=<last seen>` for that one conversation, never the whole inbox | **Hold the step**, `sequence:reply_state_stale`. Late, never skipped |
| **Suppression** (`do_not_contact`, unsubscribe, cross-channel reply, open email-channel window) | **15 minutes**, before any write to that person | **Two paths, and the engine owns the second one** (round two F1). Python pushes verdicts to `POST /suppression` (§3.2) on every dispatch and every event-ingress write, which keeps the whole list warm cheaply. And **`send.run` refreshes the one person it is about to write to**, from Attio, in step 3 of §3.4, whenever the stored verdict is not an explicit `clear` inside the budget. An action may `fetch`; the mutation that reads the result may not, which is the whole reason the check and the refresh are two steps | **Fail closed**, stop the row, `sequence:suppression_stale` (invariant I15). The failure is now per person and per attempt rather than per seat: one unreachable Attio read holds one row, and a sustained Attio or Python outage holds all of them, which is still the correct direction |
| **Seat health** | **60 minutes**, before any write on that seat | `GET /api/v1/accounts/{id}`, read `sources[].status` | Treat as not `running` unless every source reads `OK`: no writes (§2.5) |
| **Accept state**, before message 1 | the accept must be confirmed by source 1 or 2 of §6.1, **at any age**. A `relation.new` alone never starts a sequence | profile fetch, `network_distance` | Hold m1 |
| **Invitation high-water mark** | **60 minutes**, before a new invitation reserve | the hourly invitations poll | Refuse the reserve. A budget count we cannot refresh is a budget count we do not have (§2.5) |
| **Pending-invitation count** | **4 hours**, before a reserve | the relations and invitations polls | Refuse the reserve |

**Why a push alone was not enough, stated as the arithmetic** (round two F1). Every refresh trigger
in the v1.2 draft was a *write*: a dispatch or an event ingress. A healthy system with neither for
fifteen minutes therefore went stale, and a stale suppression answer stops every send. That is not a
failure mode, it is Tuesday afternoon: dispatch runs once a day and events arrive when prospects
happen to act. The push stays, because it is the only way the engine learns about the email lane at
all; what round two added is that the send path can also **ask**, for exactly the one person it is
about to contact, at exactly the moment it matters.

**The race that remains, stated honestly.** A reply that lands in the seconds between the 5-minute
refresh and the fetch is caught by nothing in this design, and no polling interval closes it, because
the recipient's action and ours are genuinely concurrent. The webhook shrinks that window and does
not close it either. **What this table buys is that the gap is seconds, sized and declared, rather
than an hour and unnoticed** (which is what "hourly polling plus the webhook accelerator" actually
meant).

**Every poll is a real provider call and is budgeted.** They go through the governor as
`poll_relations`, `poll_invites` and `poll_messages` action types with their own cooldowns, which
is the one thing openclaw gets right by giving `relation_poll` its own category
(note 02 §(c.4), §(b.1)).

**A pagination trap to branch on, not assume.** LinkedIn pagination differs by product: *"Classic
and Sales navigator use `offset`, while Recruiter uses `cursor`"*, and the relations list is
cursor-only while the relation-requests list is offset-based. The poll loop branches on the
account product, it does not assume one style (note 05 §1.1, §1.2, §2.1).

### 6.3 The webhook as accelerator

| Event | On receipt | Why | Source |
|---|---|---|---|
| `relation.new` | **Do not trust the payload alone.** Immediately run the profile-fetch confirmation (source 1) rather than branching the sequence | The webhook is Unipile's own poll re-surfaced, not a live LinkedIn event | note 05 §5.3 |
| `message.new` | **Safe to trust directly.** Write the message straight to our store: `chat_id`, `sender_id`, `text`, `timestamp`, `is_sender`, `message_type` | This one is not a delayed poll, it is delivered as the message is upserted server-side | note 05 §5.3 |
| `account.status.*` | Write the seat status; on `disconnected` or `errored`, pause every enrollment on that seat and alert. `account.status.errored` carries a `reason` of `unipile` / `proxy` / `provider` | Unipile's own instruction: *"pause workflows that depend on an unavailable account"* | note 05 §3, §6.2 |
| any | **Every write path, webhook-triggered or poll-triggered, converges on the same idempotent write**, so it does not matter which gets there first | | note 05 §5.3 |

**Transport facts, settled on v1** (decisions.md 2026-09-18 13:43). **v1 deliveries are not
HMAC-signed.** The v2 page describes `unipile-signature: t=<unix_ts>,v0=<hex_hmac_sha256>` over
`${timestamp}.${raw_body}`, verified with a constant-time compare against the raw bytes before
JSON parsing -- that is v2 (not ours). On v1, ingress instead verifies a **shared-secret header
we set at webhook registration**, constant-time, in place of a signature (WPU3c's amendment to
WPU6). This gives up nothing invariant I16 needs, because no state is written only by a webhook
path either way.

The ack budget and retry ladder are **still contested among Unipile's own surfaces**, and none of
the three real deliveries pinned so far carried a ratelimit or retry-after header to settle it:
the reliability file records 5 seconds and two retries (that is the v2 number); the v1 reference
page says 30 seconds and five retries; the marketing page claims five with exponential backoff.
**Assume the strictest reading and then make the system not care**, which invariant I16 already
does. Settle it by sending a test event to a deliberately slow endpoint and timing the redelivery
live: a 20-minute experiment on day one (note 04 §3.5, §12; note 05 §3).

**There is no resend, replay, or delivery-log endpoint on v1 at all.** `GET
/webhooks/conversations/` is a v2-only route (confirmed 404 on our DSN, `webhook_conversations_404.json`);
Unipile's v1 reference has no webhook delivery-log endpoint of any kind, so even measuring loss
after the fact -- let alone replaying a missed delivery -- is unavailable to us. **A missed event
is recovered by our own poll or not at all**, which was already the design (note 05 §3, §6.1).

### 6.4 The join, by `provider_id`

| Identifier | What it is | Where it appears | Safe as a key? |
|---|---|---|---|
| **Provider internal id** (`provider_id`, `sender_id`, `attendee_provider_id`, relation `user.id`, `invited_user_id`) | LinkedIn's own internal member id, `ACoAAA...` (Classic) or `ADoAAA...` (newer) | `UserProfile.provider_id`, `Message.sender_id`, `Chat.attendee_provider_id`, `RelationRequest.user.id`, `UserRelation.user.id` | **Yes, within one LinkedIn product. This is the join key** |
| **Public identifier** | the vanity slug, e.g. `satyanadella` | `UserProfile.public_identifier`, `RelationRequest.user.public_identifier` | **No.** Stable only while the person keeps that URL, and users can change it |
| **Member URN** | a legacy numeric id | `UserProfile.member_urn`, confirmed present on the real v1 profile response and on v1 relation items (run 2026-09-18-wpu3b-30, `profile_recipient_a.json`, `relations_page.json`) | Not confirmed present on every object |
| **Attendee id** | a **chat-scoped** identifier | webhook `sender.attendee_id`, chat objects | **No.** openclaw's own warning: it is not a provider id, never pass it to an invite or a profile fetch |
| **Per-product provider ids** | *"Each user has a multiple fixed provider ID for Classic, Recruiter and Sales Navigator"* | n/a | **Not stable across products.** A Sales Navigator `ACw...` id will not work on a classic send |

**The join, concretely** (note 05 §4):

1. The finder gives a public LinkedIn URL. `GET /users/{public_identifier}` resolves it to a
   `provider_id`, which is the identity stored against the person.
2. The invitation is sent with that `provider_id`. The `RelationRequest` returned has
   `user.id == provider_id`.
3. Acceptance shows up as a `UserRelation` whose `user.id` matches, a `relation.new` payload
   whose id matches, or `network_distance: FIRST_DEGREE` on a re-fetch.
4. A chat with that person has `Chat.attendee_provider_id == provider_id`; every message in it
   has `Message.sender_id == provider_id` when it is theirs.
5. **One `provider_id` threads invitation, relation, chat and message together.** No Unipile
   object pre-joins them; the join is entirely ours.

**One thing to confirm before copying a prior-art join:** the documented `UserRelation` object
has `member_id`, `member_urn`, `connection_urn` and `public_identifier` and **no `provider_id`**,
yet YALC's accept check reads `rel.provider_id`. Either the SDK normalises it or that path
matches nothing. Verify against a live response (note 03 §(a.4)).

### 6.5 Dedupe keys

| What | Key | Where the check must sit | Source |
|---|---|---|---|
| **Webhook delivery** | the Event Object's `id` | **In front of any side-effecting logic**, not just in front of a database insert. A duplicate `relation.new` that slips past a naive INSERT guard could still re-trigger "send message 1" | note 05 §5.4, §6.5 |
| **Accept** | the person's `provider_id`, unique in the enrollment table | A `relation.new`, a relations-list diff and a profile-fetch confirmation for the same person must resolve to **one** `accept_detected_at` write, not three | note 05 §5.4 |
| **Message received** | `message_id` (v1) | Not the `(chat_id, timestamp)` pair: two messages can share a timestamp at second-level ISO precision. Unipile's own words: the message id *"can be used to prevent duplicate entries"* | note 05 §5.4; note 03 §(b.5) |
| **Our own sent message** | **none provided by Unipile.** The outbox pattern is the whole guarantee | See section 5.5 | note 05 §5.4 |
| **Attio activity row** | **`provider_event_id`** (**D7, closed**). The content and `event_type`-plus-`occurred_at` keys are the fallback for rows written before D7 only | §3.8 is the rule; this row cited an open D8 and was two decisions out of date (S11) | note 03 §(c.3); §3.8 |

**Retention:** keep seen event ids for at least a day, well past any retry ladder Unipile turns
out to run, so a redelivery after our own downtime is still caught (note 05 §5.4).

### 6.6 Measuring lag and loss, from day one

Nobody in the public record has ever published a measured `relation.new` lag. This is the single
largest unknown in the build and it is now ours to measure (note 05 §5.5; note 03 §(e)1;
prior-art §(g)4; note 02 §(g)1).

| Metric | How | Source |
|---|---|---|
| **Accept lag** | Log **both** `webhook_seen_at` and `poll_confirmed_at` per accept, even when they agree. `accept_lag = min(the two) - invite_sent_at`. Store `relation_created_at` (the relation's own `created_at`, a number) alongside, so the true accept time survives an 8-hour delay | note 05 §5.5; note 03 §(b.2) |
| **Webhook loss rate** | `(accepts confirmed only by poll) / (all accepts confirmed)`, where "only by poll" means no `relation.new` arrived within 24 hours of the poll's confirmation | note 05 §5.5 |
| **Loss versus our own failure** | **Cannot be cross-checked on v1** -- `/webhooks/conversations/` is v2-only and 404s on our DSN. Without a delivery log, "Unipile never sent it" and "Unipile sent it and our endpoint failed to ack" are indistinguishable from our side; the poll being the source of truth (invariant I16) is what makes that gap survivable rather than a blind spot | note 05 §5.5; decisions.md 2026-09-18 13:43 |
| **Ack headroom** | Log every webhook delivery we receive, successful or not, with its `event.id`, `type`, `account_id`, our processing outcome, and processing latency. **This is the dataset that answers "is the 5-second ack window actually enough for us" before it becomes an outage** | note 05 §5.5 |
| **Publish it** | In the daily report and then in this file, **as observed counts with their denominators visible, never as a promised sample size** (F12). **Until it exists, no due-step computation may depend on the webhook** | note 03 §(e)1; review F12 |

### 6.7 Human-message negative matching

Unipile **cannot** tell us whether a message came from our API call or from Luka typing in the
LinkedIn app. `is_sender: true` fires identically for both, and the docs say so explicitly:
*"Sent messages are included in message_received, they can be sent by the connected user from
another device or from API"* (note 06 fact 22; note 05 §6.3).

**The only reliable method is a negative match against our own outbox.** Every message our engine
sends is logged with the `message_id` Unipile returns synchronously at send time. A `message.new`
event with `is_sender: true` whose `message_id` is **not** in our own sent log is, by elimination,
a message a human sent directly (note 05 §6.3; note 06 §4).

| Case | Test | Effect |
|---|---|---|
| Their reply | `is_sender == false` **and** `message_type` in {`MESSAGE`, `INMAIL_REPLY`} | Stop rule 1: `replied`, cancel every remaining step |
| **Our own note echoed into the new chat** | `is_sender == true` and `message_type == INVITATION` | **Not a reply. Assert the negative in a test** |
| Our own engine message | `is_sender == true` and `message_id` **is** in our outbox | No action |
| **The human's own message** | `is_sender == true`, `message_id` is **not** in our outbox, **and no send attempt of ours on that conversation is pending or indeterminate** | **Treat exactly like a reply: cancel every remaining scheduled step for that enrollment.** A human has personally engaged; a scripted follow-up on top of it is worse than sending nothing |
| **Unmatched, with one of our own attempts in flight** | `is_sender == true`, not in our outbox, **and** an attempt on that conversation is `sending`, `indeterminate` or `needs_human` | **Unresolved, not human** (F4). Hold every follow-up for that enrollment, run the §5.5 reconciliation against that attempt, and classify only once it resolves |
| The human's hand-sent invitation | An `observed_invitation` row with `our_action_id` null | Counts against the seat's weekly budget as a `source='human'` action row |

**The naive version of this check is a real bug in the prior art**: comparing only "is the sender
our own account" and ignoring every such event would also suppress a genuine manual message from
triggering the stop. The ledger-based check is not *"is this from our account"* but *"is this a
`message_id` we ourselves generated"* (note 06 §4).

**The attribution hold, and why the negative match alone was unsafe** (F4). §5.5 writes the returned
message id in `send.record`, which happens **after** the network call returns. Unipile's
`message.new` can arrive first, and a crash between the delivery and the record makes that gap
permanent rather than momentary. Under the previous rule the engine would then read **its own
successful message** as a human takeover and cancel the sequence. The fix is to make "not in our
outbox" a conclusion rather than a first reading:

| # | Rule | Effect |
|---|---|---|
| 1 | An unmatched outbound message on a conversation with **no** pending or indeterminate attempt of ours is a human message, immediately, exactly as before | The common case is unchanged and stays instant |
| 2 | An unmatched outbound message on a conversation **with** a pending, `sending`, `indeterminate` or `needs_human` attempt is **unresolved**. Follow-ups hold conservatively; nothing is classified | Holding costs lateness; mis-classifying costs a cancelled sequence and a lost lead |
| 3 | Reconciliation resolves it. If the message's normalised text equals our stored body for that step and its timestamp sits inside the attempt window, **it is ours**: the outbox row becomes `sent` with that id and the attempt clears. Otherwise it is the human's, and rule 1 applies from then on | The same normalised-text comparison the verifier already uses (§5.5), not a new mechanism |
| 4 | Three tests are mandatory: **webhook-before-record**, **record-before-webhook**, and **delivery-then-crash** (the message lands, the process dies before `record`, the webhook arrives, the reconciler runs). WPU4 owns the first two, WPU5 the third, WPU6 drives them through `t.fetch` | Each one returned the wrong answer under the previous rule |

**And the mirror-image case for invitations:** attribution is an exact join on `invited_user_id`
against our own send log, never a timing heuristic. An invitation we cannot join to one of our sends
was sent by a human (note 02 §(c.2)) **unless one of our own invitation attempts to that person is
itself unresolved**, in which case it is unresolved too, and the same three rules apply.

**What remains genuinely unobservable, and the honest price of it.** An invitation sent and
accepted inside the same poll hour is never seen at all. Relations cannot patch the gap: a new
connection we never invited could be the human's own outbound invitation that was accepted, or an
inbound invitation the human accepted, and those spend different budgets. **There is no query
that closes this.** So do not engineer around it, reserve for it:
`machine_allowance = seat_weekly_ceiling - human_invites_observed - human_reserve`, with
`human_reserve` a flat 8 of the 80, in the config, with a comment saying exactly that
(note 02 §(c.3)).

**And call the reserve what it is** (F7). `human_reserve` is a **policy allowance against a residual
risk we cannot measure**, not a guarantee of no overshoot. Invariant I1 is enforceable over *known*
consumption, which is what the governor can actually refuse on; the unobserved remainder is declared
risk, sized by Q9's four-week audit against the LinkedIn UI's own sent-invitations view, and printed
every day as its own named line rather than folded invisibly into a budget number.

**The human who withdraws by hand, and the rule the second pass got backwards** (G2, corrected by
round two F6). `observedInvitations` never deletes a row, so an invitation that leaves the pending
list still counts against the rolling 7-day window. That is correct and deliberate: a withdrawn
invitation consumed a real LinkedIn action and withdrawing it consumes a second one. **But
disappearance does not distinguish an accept from a withdrawal** (§6.1's weakest source), and the
accept-rate floor reads the same rows.

The second pass answered that by **removing positively withdrawn rows from the accept-rate
denominator**, and that answer is wrong for a safety metric. A withdrawn invitation was still sent
and still not accepted. Removing it improves the reported rate without a single extra acceptance:
**thirty accepts from one hundred invitations is 30%, and becomes 100% the moment the other seventy
are withdrawn.** The floor at 25% gates the ramp and the floor at 15% halts the seat, so that is a
safety gate a backlog cleanup can open. Four rules replace the three:

| # | Rule |
|---|---|
| 1 | **The budget denominator keeps every row**, resolved or not. Consumption is consumption. Unchanged |
| 2 | **The acceptance denominator also keeps every row, withdrawn ones included.** A sent invitation stays in the cohort whatever happened to it afterwards, because the question the metric answers is *"of the invitations this seat sent, how many did people accept"* |
| 3 | **The numerator is positive accept evidence only**: an `acceptConfirmedAt` written from source 1 or 2 of §6.1. A disappearance is never an accept, and a `resolution: unknown` is never an accept |
| 4 | **The only exclusion is immaturity, and the maturity rule knows nothing about withdrawal.** An invitation joins the cohort once it is **7 days old** (the campaign's default accept window) **or** once it has been accepted, whichever comes first. So the rate at time *t* is: accepts with `acceptConfirmedAt` divided by invitations with `sentAt` in the trailing 30 days and `sentAt <= t - 7 days or acceptConfirmedAt set`. Fresh invitations do not drag the number down and withdrawals cannot lift it |

**And withdrawals are reported, not netted.** `withdrawnBy` and the `resolution: unknown` count per
seat are printed as their own lines in the daily report, because a rising unknown count is still the
only signal that a human is clearing their own pending pile by hand (Q9's audit is what turns it
into a number). The difference is that the report *shows* the withdrawals rather than the metric
*absorbing* them.

#### The measurement redesign, because the previous numbers were impossible

**What was wrong** (F12). The previous draft asked for 20 accepts in 48 hours and 200 by week three.
At the ramp this PRD ships, 5, 8 then 12 invitations a weekday, the first three weeks can produce
**at most 125 invitations before randomisation**, so 200 accepts cannot exist, and 20 accepts inside
48 hours at 5 a day would need an accept rate above 200%. Worse, the formula measured the wrong
thing: detection time minus invitation time is **the recipient's own response time plus our
detection delay**, and the first term is much larger and entirely outside our control.

| What we actually measure | How | Gate |
|---|---|---|
| **Detection lag** | **Controlled recipients only**: accounts we own, accepting at a wall-clock time we log ourselves, so `detection_lag = min(webhookSeenAt, pollConfirmedAt) - logged_accept_time` contains no recipient behaviour at all | **One first accept per named controlled recipient, n and the recipient count printed.** The named cohort today is **2 accounts**, so the stage-1 gate is **2 controlled accepts from 2 distinct recipients**, and it rises only when more consenting accounts are named (round two F10) |
| **Invite-to-accept time** | Organic, from real recipients, reported **in a separate block and never added to the lag number** | No gate. It is a market fact, not an engine property |
| **What a relation timestamp means** | Compare `relation.created_at` against our own logged accept time **on the controlled accepts**, before any code trusts it | Used only after that comparison passes. If it does not match, it is a discovery timestamp and gets labelled as one |
| **Webhook loss rate** | `(accepts confirmed only by poll) / (all accepts confirmed)`, **denominator printed on every report** | Reported at any denominator. One of four is printed as "1 of 4", never as 25% |
| **Organic accept rate** | the governor's own rolling 30-day rate | its existing floor (§2.3), which already carries a 30-invite minimum denominator |

**Where the controlled accepts actually come from, and why six was not reachable either** (round
two F10). F12 fixed the invitation arithmetic and left the *recipient* arithmetic alone. Stage 0
names **two** accounts we own. A controlled accept is a relationship being formed, so **each
controlled recipient supplies exactly one first accept per seat**, and two accounts cannot produce
six of them. Nor can the pair be reused freely: withdrawing an invitation costs a **three-week
re-invite lockout on that person** (§2.3, LinkedIn's own page), so a withdraw-and-re-invite loop is
not available inside a 48-hour stage at all. Removing the connection and re-inviting is available,
and it is a different measurement: the recipient has already seen us, so its accept is labelled
`controlled_repeat`, reported separately, and **never counted toward a first-accept figure**. Three
rules follow:

1. **The gate is the cohort that exists.** Detection lag publishes every controlled accept the stage
   produced, with *n* and the number of distinct recipients printed beside it. The floor is 2
   distinct recipients, which is what stage 0 has.
2. **Naming more recipients raises the gate, and nothing else does.** If Luka or Mahan supplies
   further consenting accounts before stage 0, the expected count rises with them and stage 0's
   §10.4 list repeats tests 8 and 9 once per recipient across different times of day.
3. **The sample grows during the canary, and does not block it.** Organic accepts from stages 1 and
   2 extend the latency picture in their own block with their own denominator; the controlled block
   stays the one with no recipient behaviour in it. **Nothing downstream waits on a controlled count
   the cohort cannot produce.**

**Two rules fall out.** Controlled functional evidence and organic rate evidence are **reported in
separate blocks and never averaged together**. And every gate in §9 that used to name a sample size
now names **an observed count**, so a gate is passed by what the period actually produced rather
than by a number the ramp made unreachable.

---

## 7 · Messaging and copy

All of this section is note 06 unless stated otherwise.

### 7.1 Send operations

| Step | Call (v1) | Body | Note |
|---|---|---|---|
| **Invitation** | `POST /api/v1/users/invite`, JSON | `{account_id, provider_id, message?}` -- `provider_id` from the preceding profile fetch, **never a public identifier or a profile URL**; `message` omitted entirely for `no-note` variants, present and rendered for `note` variants. Answers HTTP 201 `UserInvitationSent {invitation_id}` (no `usage` field observed on a first send, Q5 open) | **Omitting the field is not the same as sending an empty string.** There is no separate "send blank" flag. There is no v2-style `inbox_id`/`user_id` renaming on v1 |
| **Message 1** (new chat) | `POST /api/v1/chats`, multipart/form-data | `{account_id, attendees_ids: [provider_id], text}` -- repeated `attendees_ids` parts, confirmed live (run 30/32). Answers 201 `ChatStarted {chat_id, message_id}`; 422 "Recipient cannot be reached" until first degree | **v1 has no inbox-aware route at all** -- there is one Start a Chat endpoint, not the v2 `inboxes/{inbox_id}/chats/send` split, so the v2 "wrong endpoint" trap does not exist on v1 |
| **Messages 2 and 3** | `POST /api/v1/chats/{chat_id}/messages`, multipart/form-data | `{text}` only -- no `account_id` needed, the `chat_id` already names it. Answers 201 `MessageSent {message_id}` | Unipile's own advice: *"If you have the choice, always prefer the usage of `chat_id`"* |
| **Withdraw** | `DELETE /api/v1/users/invite/sent/{invitation_id}?account_id` | the id from the send response, or `items[].id` from the pending list. Answers `{object: "InvitationCanceled"}` | note 03 §(b.6) |

**On the `note` campaigns, message 1 is a send into an existing chat, not a start-chat.** An
accepted note invitation creates a chat that already contains our note, and LinkedIn allows only
one 1-to-1 chat per person, so calling start-chat would land in that same thread anyway. **The
engine always resolves `chat_id` first** (from the accept-side chat, or `GET /chats`) and falls
back to start-chat only when there is genuinely no thread (note 03 §(b.4)).

**A group-chat trap:** passing multiple ids to start-chat creates **one group chat**, not one
chat per recipient. For individual outreach to N people, call it N times (note 03 §(b.4)).

**No HTML, no Markdown, no attachments, no InMail, anywhere.** Unipile: *"It's recommended not to
use HTML or Markdown"* on every provider; the one documented exception is LinkedIn Recruiter,
which we do not run.

### 7.2 Limits to respect

| Limit | Value | Binding for us? | Source |
|---|---|---|---|
| Note length, paid/Premium | **300 characters**; a `400 errors/too_many_characters` if exceeded | No. Our longest note is 148 characters and the copy doc's own rule is 280, stricter than the platform | note 06 facts 4, 8; note 03 §(b.1) |
| Note length, free/Basic | 200 characters | Only if a seat is not on a paid plan | note 06 fact 5 |
| **Notes per month, free account** | **5.** Unipile's own words: *"only 5 invitations with custom messages are allowed per month. For a Premium paid account... without any limitations on custom messages"* | **This is an open decision, D1.** If either seat is on a free plan it breaks the four `note` campaigns inside the first day | note 06 facts 6, 7; note 03 §(b.1) |
| Message length | **Not documented by Unipile at all.** Third-party sources converge on LinkedIn's 8,000-character DM limit; none links a checkable LinkedIn page | No. Our longest message is 275 characters | note 06 fact 17; note 03 §(b.4) |
| Weekly and daily invitation volume | The governor, section 2.3 | Yes, and it is the binding one | note 02 §(d) |
| Gap between messages in a conversation | Unipile: *"ensure intervals of at least 10-20 seconds between messages"* | Subsumed by the 90-second floor | note 03 §(b.4) |

**Two Unipile pages disagree with each other on the free-account note limit** -- both read on
v2's docs (the manage-invitations page says about 150/week and 5 custom-message invites a month;
the provider-limits page says about 15 a week with a 200-character note, or 150 without). Neither
was re-read against the v1 equivalent page, so treat this as directional only. Our seats should
be paid so neither binds, but it is a clean example of why **no governor number should ever come
from a single Unipile page** (note 03 §(b.1), open question 3).

### 7.3 Rendering, and the no-brace gate

**Unipile has no template engine.** Confirmed by absence across every reference and docs page
fetched: every code sample for `message` and `text` shows a literal, fully resolved string. This
is the inverse of Instantly and Smartlead, which resolve `{{variable}}` server-side. **If we
forget to render a variable, Unipile sends the literal brace characters to a real prospect.**
That failure mode does not exist on the email channel and is new here (note 06 fact 21, §3).

| # | Rule | Behaviour on a miss | Source |
|---|---|---|---|
| 1 | **Missing `outreach_hook` on a hook lane (podcast, mentorship)** | **Do not send that person.** A blank hook renders a sentence that starts mid-thought. The pre-flight gate must check the LinkedIn hook lanes for a non-empty `outreach_hook` **before a person is ever enrolled**, not only before dispatch | note 06 §3 rule 1 |
| 2 | **Missing `first_name`** | Drop the leading `{{first_name}}, ` clause entirely and let the sentence start at the next word, capitalised. **Never substitute "there", "friend", or any filler.** First name comes from the same profile fetch that produces the provider id, so a genuine miss should be rare: log it as a data-quality signal rather than silently patching | note 06 §3 rule 2 |
| 3 | **Never leave a brace in the text.** After rendering, a hard gate: if the final string matches `\{\{|\}\}`, refuse the send and raise | Cheap insurance against a variable-name typo in a future copy edit, and the same posture as the existing resolvable-variables pre-flight for email | note 06 §3 rule 3 |
| 4 | **Missing `company_name` or `sender_first_name`** | **Exclude the person**, same as rule 1, since every sales and content message references `company_name` at least once and every message signs off with `sender_first_name` | note 06 §3 rule 4, §6 |
| 5 | **Normalise before storing** | `normalizeOutboundText`: collapse `\r\n` and `\r` to `\n`, then trim, applied to every note and body **before it is stored**, so the stored body and the read-back body are byte-comparable for the verifier | note 03 §(a.2), §(c.1) |
| 7 | **Copy is rendered once, at enrollment, and frozen** | Message 3 can fire more than ten business days after the order was accepted. If the company renames itself in between, **we send the old name, deliberately** (G7). The alternative, re-rendering at send time, would break the two things that make the send path safe: `bodyHash` is what the verifier compares a read-back message against byte for byte (§5.5), and `orderKey` includes `stepBodyHashes`, so re-rendering would either invalidate the key or silently send different words than the retry of the same key promised. **A copy change is a new campaign, never an in-place edit of a live enrollment**, and `orderKey` reuse with different immutable content is already a 409 (§3.2), which enforces it. The cost is a stale company name on a small share of follow-ups; the thing it buys is that the engine can prove what it sent | §3.2, §5.5; second pass G7 |
| 6 | **Length check at two points** | Against 300 at load (the platform cap) and against 280 at pre-flight (our own rule), so Unipile's `400 errors/too_many_characters` is never the first signal | note 06 §7 test 1; note 03 §(c.1) |

### 7.4 The variation rule

**LinkedIn publishes nothing about identical text.** Its own restriction language is qualitative.
But roughly ten independent 2026 vendor and practitioner sources, none citing a LinkedIn primary
source, converge on the same claim: identical message bodies sent to many recipients are
fingerprinted as templated bulk. **The convergence is unusual enough, and consistent enough with
LinkedIn's own "marked as spam" language, to treat the hazard as real even though nobody can
point to the rule** (note 06 fact 28, §3).

**The nuance that decides what we actually build.** Several of those sources warn that
merge-field-only personalisation does not remove the risk. PhantomBuster: *"Superficial
personalization still reads as a repetitive message sequence if structure, pitch, and timing
remain identical... Real variation requires different opening contexts and relevance triggers,
not just merge fields."*

| Lane | Today | Action | Source |
|---|---|---|---|
| **Podcast, mentorship** | Message 1 varies by `{{outreach_hook}}`, a real per-person research finding | **Nothing needed.** These are already non-identical in exactly the way the sources want | note 06 §3, §6 |
| **Sales, content** | Only `{{first_name}}` and `{{company_name}}` vary; every other word is byte-identical across the campaign | **Two pre-approved, meaning-preserving opener and closer variants per message slot** (request note, m1, m2, m3), assigned **deterministically** by a hash of the lead id modulo the variant count, so the same lead gets the same variant on a retry and the assignment is reproducible for review. **Note 06 §3 says "2 to 3"; Luka settled it at two (D10, closed)**, and this row said "2 to 3" while §11.1 and WPU8 said two (S12) | note 06 §3, §6; decisions D10 |

Two rules on the variants themselves: each must pass the same voice rules
(`outreach-copy-principles.md`, the `human-copy` skill) and go through the same per-campaign
approval in the Google Doc that the single version does today. **Timing variation layers on top;
it does not replace text variation**, because the two protect against different detectors
(note 06 §3).

**Two is a decision, not a researched optimum, and that is worth saying out loud.** No source ties
a variant count to a fingerprint-detection outcome. D10 closed it at two; if the canary ever shows
a variation-shaped problem, three is a copy edit and an approval, not a code change. **The previous
draft called this an open D9; D9 is the note-plus-message-1 re-cut and it is closed** (S12).

### 7.5 Timing

| Rule | Value | Evidence | Source |
|---|---|---|---|
| **Message 1 delay after accept detection** | **Randomised 10 to 90 minutes, as a floor.** Treat 1 to 4 hours as an easy future tuning knob | No Unipile or LinkedIn documentation addresses this at all; it is purely a human-perception question. Every practitioner source found says instant sends read as bot behaviour: *"Stop sending DMs the second someone accepts your connection request... They immediately assume you're a bot. Just wait a few hours. Or maybe send it the next day."* **No source found recommends sending instantly** | note 06 §5 |
| **Where it binds hardest** | **The four `note` campaigns.** They detect an accept in real time via `message.new`, so without an artificial delay message 1 could land in seconds. The four `no-note` campaigns already inherit up to an 8-hour random lag from Unipile's own polling, which produces the "not instant" effect for free | | note 06 §5 |
| **Business hours** | **Gate every write on the intersection of the campaign's own send window, evaluated in the recipient's timezone, and the seat's sanity range** (§2.3). The campaign's window defaults to recipient-local **09:00 to 17:00, Mon to Fri**; the seat's sanity range is **07:00 to 23:00 seat-local**. The recipient's zone comes from the account's US state through a state-to-IANA lookup and is **stored on the enrollment order**. An empty intersection holds that row with a visible reason and never blocks the others | Five independent 2026 analyses agree recipient-local beats sender-local for reply rate, and that off-hours sends carry a secondary, unquantified automation-detection risk. LinkedInsider: *"LinkedIn does not publish an enforcement policy tied specifically to send times. The practical risk is that out-of-hours sends... produce activity patterns that resemble automated bulk operations"*. **The 18:00 close written here in the previous draft contradicted the settled 17:00 and is corrected** (F5) | note 06 §5; decisions.md 2026-09-17 15:46 and 19:40; review F5 |
| **Follow-up gaps** | **3 and 7 business days**, not calendar days | A calendar gap can land message 2 on a Saturday, forcing a choice between a weekend send and a silent 1 to 2 day drift. Counting in business days keeps every follow-up Monday to Friday by construction | note 06 §5; note 03 §(c.1) |

**The one real reconciliation in this section.** Note 03 §(c.1) says delays are counted **in the
seat's timezone, never the lead's**, because we do not know the lead's timezone and Unipile does
not supply one. Note 06 §5 wants the *send window* gated on the **intersection** of the seat's
window and the lead's local hours, derived from the lead's US state, which we do hold in Attio.
**These are not in conflict once separated: the delay arithmetic is seat-local; the sendability
gate is the intersection.** This PRD follows both, split that way, with one correction from the
review: **the recipient's timezone is not re-derived at send time, it is stored on the enrollment
order at dispatch** (F5), so the gate reads a field rather than re-running a lookup that could
change under it. **The intersection logic does not exist anywhere in the repo today and is new
scope for the governor** (note 06 §5), and it is the one place where a slot drawn from the seat's
day plan can be skipped because the recipient's own window has already closed. In that case the
slot is released, not consumed, the step is late and never re-anchored (note 03 §(c.4)), and **the
tick moves on to the oldest row that is eligible right now** rather than stalling behind it.

#### The feasibility check, worked for a Dubai seat

**Why this exists.** The previous draft's feasibility example used an **Eastern-US seat**. Both our
humans are in the UAE. Asia/Dubai is UTC+4 all year with no DST, while every US zone shifts twice a
year, so 09:00 New York is 17:00 Dubai during US daylight saving and 18:00 during standard time, and
Pacific recipients start later still. Against the old 09:30 to 17:30 **seat-local** window some
cohorts had only a narrow overlap and others had **none at all, on every day of the year** (F5).
The numbers, computed once, at the settled recipient window of 09:00 to 17:00 local and the seat
sanity range of 07:00 to 23:00 Dubai:

| Recipient cohort | US offset, **DST** (Mar to Nov) | Recipient 09:00 to 17:00, in Dubai time | Intersection with 07:00 to 23:00 Dubai | Usable |
|---|---|---|---|---|
| **Eastern** | UTC-4 | **17:00 to 01:00** next day | 17:00 to 23:00 | **6 h** |
| **Central** | UTC-5 | **18:00 to 02:00** | 18:00 to 23:00 | **5 h** |
| **Mountain** | UTC-6 | **19:00 to 03:00** | 19:00 to 23:00 | **4 h** |
| **Pacific** | UTC-7 | **20:00 to 04:00** | 20:00 to 23:00 | **3 h** |

| Recipient cohort | US offset, **standard time** (Nov to Mar) | Recipient 09:00 to 17:00, in Dubai time | Intersection with 07:00 to 23:00 Dubai | Usable |
|---|---|---|---|---|
| **Eastern** | UTC-5 | **18:00 to 02:00** next day | 18:00 to 23:00 | **5 h** |
| **Central** | UTC-6 | **19:00 to 03:00** | 19:00 to 23:00 | **4 h** |
| **Mountain** | UTC-7 | **20:00 to 04:00** | 20:00 to 23:00 | **3 h** |
| **Pacific** | UTC-8 | **21:00 to 05:00** | 21:00 to 23:00 | **2 h** |

**What the table settles.**

- **Every cohort is sendable under the new rule.** The narrowest case is Pacific in standard time at
  2 hours, and at 16 invitations a day with a 90-second floor a 2-hour window holds 80 slots.
  **Capacity was never the constraint. The 17:30 seat-local close was.**
- **Nothing fires while a UAE human is asleep.** The sanity range ends at 23:00 Dubai, which is
  precisely why the west-coast cohorts are narrowed rather than run into the small hours.
- **The narrowing is visible, not silent.** A Pacific row whose day has closed shows as held with
  `govern:no_window_today`, counted per cohort in the daily report, so "we are under-serving the
  west coast" is a number rather than a suspicion.
- **A campaign can override it.** Because the window is per campaign (§2.3), a Pacific-heavy
  campaign can set 08:00 to 16:00 recipient-local and recover an hour without touching any other
  campaign or the seat.

**The check itself, and when it runs.** Before the governor is finalised, run it over **the actual
US states in the current target list**, never over an example: for each distinct state, compute the
intersection on a DST day and on a standard-time day, and emit
`state -> cohort -> usable hours -> held-by-default yes/no`. It is a pure function over the same
lookup the enrollment order uses, so it is a unit test in WPU1 against a fixture of the real state
distribution, re-run whenever the target list changes. **A cohort that comes back at zero usable
hours is a decision for Luka, never a silent hold.**

### 7.6 Human in the loop: the stop rules

| Trigger | Test | Effect | Source |
|---|---|---|---|
| **The prospect replies** | `message.new` with `is_sender: false` on a campaign chat | **Cancel every remaining scheduled step** for that enrollment (m2, m3, and the accept check if still pending) and mark it `replied` | note 06 §4; note 03 §(c.6) rule 1 |
| **The human replies by hand** | `message.new` with `is_sender: true` whose `message_id` is **not** in our own sent-message ledger | **Identical treatment: cancel every remaining step.** A human has personally engaged, and a scripted follow-up on top of that is worse than sending nothing | note 06 §4; note 05 §6.3 |
| **A stop word** | case-insensitive word-boundary match on the reply body | `do_not_contact = true` on the person, enrollment `Unsubscribed`. LinkedIn has no unsubscribe mechanism, so this is our own courtesy rule layered on top | note 03 §(c.6) rule 4 |

**Tagging chats for the humans is not possible and should not be attempted.** Unipile supports
mark-as-read/unread and mute for LinkedIn chats and nothing else: no labels, no pins, no archive,
no custom tags (label support is WhatsApp-only). Anything a human needs to see at a glance, which
lane a chat belongs to or whether it is mid-sequence or stopped, has to live in our own layer
(note 06 facts 23, 24, §4). That layer is out of scope today (section 1.3).

---

## 8 · CRM, planner and KPI

**The integration is unchanged from `11-linkedin-heyreach.md`. Only the provider changes.** Every
row below either already runs live for the HeyReach lane or is marked as designed-not-built.
Source: note 07 §3 plus `11-linkedin-heyreach.md`.

### 8.1 Attio writes per transition

| Transition | Person (`people`) | Account (`companies`) | Enrollment (`campaign_enrollments`) | `linkedin_activities` | Live today? |
|---|---|---|---|---|---|
| **Enrolled** | nothing yet | **nothing, by design** | new row: `person`, `company`, `campaign_name`, `channel = LinkedIn`, **`provider = unipile`**, `enrolled_date`, `outcome = Active` | none | Live (channel-aware since WPL2) |
| **Invited** | `last_contacted = today`; `contact_status = In sequence` **only if blank or `Not contacted`**, never downgrading a further-along status | **nothing.** `account_state.account_view()` derives `In sequence` from enrollment recency; a write here would race the computed state and could stomp a human's `Blocked` marker | `last_contacted`; `first_sent` if blank; `step_reached = invite` | `connection_request_sent`, Outbound | Live |
| **Accepted** | **nothing.** An accept is a touch, not a reply | nothing | `last_contacted = today` | `connection_request_accepted`, Inbound | Live |
| **Message sent** | `last_contacted = today` | nothing | `last_contacted`; `step_reached = m1/m2/m3` | `message_sent`, deduped on `content` | Live |
| **Replied** | `last_replied = today` | nothing | `replied_date`; `replies` incremented | `every_message_reply_received` only, since the first-reply-only variant is deliberately ignored to avoid double-counting | Live |
| **Positive tag** | `contact_status = Replied - positive` | nothing; only this person is marked | `interest_status = Interested`; `outcome = Replied - positive` | the reply row already covers it | Live, plus the shared `_engage` tail: an Attio task and a Slack DM, the same function the email path uses, so the channels cannot drift on what "positive" means. **On Unipile, nothing classifies sentiment for us (D5, closed: a human classifies, in LinkedIn)** |
| **Stopped** (seat halt, restriction) | nothing automatic | **`sweep_state = Blocked`** if the halt is account-wide and human-confirmed as a restriction. **The one write a human makes by hand**, matching the existing `Blocked` precedent (highest precedence, never auto-overwritten) | `outcome` unchanged, stays Active. A seat-level halt is an operational pause, not per-enrollment state | none | **Designed, not built.** No event today writes a seat-level halt into Attio |
| **Withdrawn** | nothing | nothing | `outcome = Completed - no reply`, `step_reached = invite_withdrawn` (note 03 §(c.3)). Note 07 §3.2 proposes a sixth outcome value `Withdrawn` instead; **D6, closed: no, it rides in `step_reached`** (S11) | `connection_request_withdrawn` | **Not built.** No withdraw call exists in the current provider or event map |
| **Completed** (normal close) | nothing | `sweep_state = Cooling`; `next_sweep` set | `outcome = Completed - no reply`; `ended_date = today` | none | Live, via the shared `_campaign_completed` helper both channels call |
| **Completed** (straggler) | nothing | `sweep_state = Cooling`; `next_sweep` set | `outcome = Completed - no reply`; `ended_date` = the sweep's **derived** completion date (`first_sent + 21 days`), never "today", so a historical backlog does not all land in a fresh cooldown dated the sweep-run day | none | Live |
| **Never sent** | nothing | nothing | `outcome = Never sent`, written by the dispatcher's own rollback | none | Live (WP15, both channels through the same `SendingProvider` contract) |

**Three guardrails carried from note 03 §(c.3), repeated because they are easy to break:** never
write `Bounced` from the LinkedIn lane (the email path also sets `email_verification = Invalid`
and would poison any deliverability report), never bump `emails_sent` for a LinkedIn message, and
reuse `_activity_exists` for activity dedupe.

### 8.2 E is invitations sent, not people enrolled

`11-linkedin-heyreach.md` already states the KPI stop as "E at or above P per LinkedIn lane".
**E counts connection requests that actually reached LinkedIn** (note 07 §3.5), for three
separable reasons:

| # | Reason | Detail |
|---|---|---|
| 1 | **An enrollment is not a guarantee of a send** | Pre-flight can refuse a person after enrollment (missing profile URL, the hook gate, a campaign not live, a seat at its daily limit) and a push can fail at the provider (`outcome = Never sent`). Counting enrollments would overstate real LinkedIn volume against a demand number whose whole purpose is to gate a safety-relevant quantity |
| 2 | **It is the only denomination the governor's own accounting makes sense in** | The budget counts from the provider's **synced invitation history**, not from our send log, specifically because a human can also invite by hand from the LinkedIn app and those count against the same weekly ceiling. An enrollment count would miss every hand-sent invitation and understate real exposure |
| 3 | **It matches how every other governor number is denominated** | The daily and weekly caps, the accept-rate floor and the pending alarm are all counted in invitations sent, never in leads picked. Denominating E in enrollments would make the planner's stop condition incomparable to the safety numbers governing the seat |

**Mechanically:** after each push, E is the count of `linkedin_activities` rows with `event_type`
in the outbound-invitation family for that lane's campaigns in the current planning window.
**On Unipile there is a better source and it is the one to use:** `observedInvitations` documents
with `sent_at` inside the window, which already includes hand-sent invitations by construction
(section 3.3; note 02 §(c.2)). Note 07 §3.5 proposes the provider's own analytics call, which on
HeyReach is `stats/GetOverallStats`; Unipile has no campaign object and therefore no equivalent,
so the high-water-mark table replaces it. **This is a divergence from note 07 and the reason is
that Unipile simply has no analytics surface to read.**

### 8.3 The planner's LinkedIn block

Unchanged from `11-linkedin-heyreach.md` §1:

| Stack point | Behaviour |
|---|---|
| Campaigns tab | column L `channel` (Email / LinkedIn), column M the provider campaign id, 8 `li/...` rows. **Column M now carries a Unipile-side campaign identity that is ours, not a vendor's**, because Unipile has no campaign object |
| Planner demand | a LinkedIn block below the email rows, its own P and E per lane |
| Pick and fill | same accounts; the person needs a `linkedin` URL; 2 people per account per 14 days; one channel per person per 14 days; round-robin between a lane's two variant rows |
| Route | rows by niche, sub-niche, level, persona, use case, plus channel. Rows with Status not Live never route |
| Hooks | identical: Sonnet writes, Opus judges, Luka sees the first two batches. Message 1 opens `{{first_name}}, {{outreach_hook}}` on podcast and mentorship |
| Dispatch | provider **per campaign row from its channel**, never from `SENDING_PROVIDER`. Enrollments carry provider, channel and the campaign id; a failed push rolls back |
| Pre-flight | campaign live, seat assigned, profile URL, not already enrolled, hook gate. **Plus, new on Unipile: the no-brace gate, the note-length gate, and a governor `peek` that refuses a push the seat cannot possibly pace today** |
| Pacing | **This is what changes.** HeyReach paced per seat and we loaded the day's quota. Unipile does not pace at all: *"We don't enforce any limits on our side."* **Our governor is the pacer**, and dispatch loads the queue while the tick meters it out |
| Events | Unipile webhooks straight to the engine's own `https://<deployment>.convex.site/unipile` route, then to Attio through the mirror, same lifecycle map. **The Vercel proxy hop is gone**: a Convex HTTP action is first-party ingress (section 3.5) |
| Sweep | step 0 of the daily loop; **21-day horizon for LinkedIn stragglers**, unchanged |
| KPI stop | E at or above P per LinkedIn lane |
| Operator | `daily-loop.js`, batches of 25, `max_push`; activation through the provider layer for LinkedIn rows |

**The one structural difference to state plainly.** HeyReach owned the sequence tree, so pushing a
lead into a campaign was the whole of dispatch. Unipile owns nothing, so **dispatch creates an
enrollment row and the engine's own tick performs every step.** `dispatch --max-push N` therefore
bounds enrollments created, not invitations sent; the governor bounds invitations sent. Those are
now two different numbers and the daily report must show both.

### 8.4 Exclusivity: 2 per account per 14 days, one channel per person

Neither rule gets a stored counter, and per the existing codebase philosophy neither should:
`account_state.py` is a computed view, not a maintained tally, precisely because a tally can drift
after a rollback, a `Never sent` or a manual Attio edit (note 07 §3.4).

| Rule | Implementation | Source |
|---|---|---|
| **One channel per person per 14 days** | At fill time, check the person's most recent enrollment across **either** channel. If `enrolled_date` (or `last_contacted`, whichever is later) is inside 14 days, skip them regardless of which channel the prior touch was on. **The design fix is to start writing the unused `next_eligible` field on `people`** (`enrolled_date + 14 days`) on every new enrollment on both channels, and read it at the fill gate. No new field, no new object: turning on a write and a read the schema has been sitting on since the sweep fields were created | note 07 §3.4; `tools/planner/fill.py` |
| **2 per account per 14 days, LinkedIn only** | At fill time, count that account's enrollment rows with `channel = LinkedIn` and `enrolled_date` inside 14 days. Cap the pick at 2. **A company-scoped query, not a stored counter** | note 07 §3.4; `models.LINKEDIN_ACCOUNT_CAP` |
| **4 per account, channel-blind** | `account_state.ACCOUNT_CAP = 4` also counts LinkedIn-active people. Conservative in the right direction | note 03 §(c.7) |
| **Cross-lane exclusion** | Exclude the other lane's enrollees before any dispatch | memory `cross-lane-exclusion-gap`; note 03 §(c.7) |
| **Cross-channel reply suppression** | **New, and worth taking from YALC's blocklist shape:** a reply to our cold *email* should suppress the LinkedIn touch for that person, matched on provider id, LinkedIn URL **or** email. **It must fail closed** (invariant I15) | note 02 §(b.2) |

### 8.5 The sweep and the cooldown

Unchanged from what runs today, and the reason it is structural rather than a missing feature
(note 07 §3.3):

- The sweep does **not** compute a per-campaign duration for LinkedIn the way it does for email,
  because a LinkedIn sequence is a branching shape: a lead who never accepts never reaches the
  message steps, so there is no single "N days" to sum.
- `sweep_completed.py` branches `is_linkedin(enrollment)` (off `channel` first, the campaign id
  second, so a legacy row survives) right after the `first_sent` check and assigns a fixed
  **`LINKEDIN_HORIZON_DAYS = 21`** regardless of how far the lead got: request plus 3 days plus
  7 days plus the 7-day reply window. Not by coincidence, that is the same 21 days used as the
  withdrawal age.
- A LinkedIn row therefore never stops on `sweep:campaign_unknown` (there is no campaign lookup
  on this path to fail) and closes on the same `due >= today` test every other row uses.
- **The 14-day cooldown itself is channel-agnostic**: `sweep_state = Cooling` and `next_sweep`
  are written by the same shared `_campaign_completed` helper for every channel. What is
  LinkedIn-specific is only the horizon used to decide *when* that close fires, not the cooldown
  mechanism that fires once it does.

**One addition the Unipile engine needs.** Because the engine now owns the sequence, it knows
exactly when a lead reaches `completed_no_reply` or `withdrawn` and fires the close itself. The
21-day sweep stays as the straggler net for enrollments the engine lost track of (a seat retired
mid-sequence, a crash that orphaned a row), not as the primary close. **This is a divergence from
the HeyReach lane, where the sweep was the primary net for two cases the vendor's
`campaign_completed` never fired for.**

---

## 9 · Incident runbook and rollout gates

All of this section is note 07 unless stated otherwise.

### 9.1 Signals, ranked by how early they arrive

| Signal | Source | What it means |
|---|---|---|
| **Checkpoint** (2FA / OTP / IN_APP_VALIDATION / CAPTCHA / PHONE_REGISTER) | Unipile account-status webhook, or a 202 on any call | **Earliest possible signal.** Not yet a restriction, but every credible source treats it with the same severity, because we cannot see which checkpoints silently precede a suspension and which do not |
| **`429 api/too_many_requests`, or LinkedIn's own `422`** | Unipile response codes | The vendor-side limiter has already fired, or LinkedIn issued its own over-limit signal. **Charged at 5x against the day's budget**, not treated as a retry-later |
| **Account status flips** to `disconnected` / `errored` / `degraded` / `partial` | The Unipile account object and the `account.status.*` webhook | Session-level failure: a checkpoint gone unanswered, a proxy failure, or LinkedIn revoking the session outright |
| **Accept-rate collapse** | Our own rolling 30-day rate per seat | A leading indicator LinkedIn does not surface. Expandi's 28.5% platform average across 13.2M requests is the denominator; multiple vendors independently treat sub-20% as a list problem or a throttle, not noise |
| **Relation-polling failure, or an unusual disconnection after a poll** | Unipile's own docs name non-randomised relation polling as a disconnection cause | **A poll cadence violation is a cause, not just a symptom** |
| **A visible LinkedIn banner or restriction notice** | Human observation in the app. **Unipile has no API surface for this** | The confirmed, human-visible event. By the time this fires, the automated signals above should already have halted the seat |

### 9.2 Automatic responses, in order

| # | Response | Detail |
|---|---|---|
| 1 | **Halt that seat's lane, immediately, no retry** | A checkpoint, a 429, a 422, or a disconnected/errored status all trigger this identically. *"Retrying through them is what converts a soft warning into a hard restriction."* **The cheapest, best-evidenced rule in the entire corpus** |
| 2 | **Do not automatically halt the other seat** | An incident is scoped to the account that triggered it, per the existing per-seat model |
| 3 | **Halt all seats** only when: the same signal class fires on two or more seats inside 24 hours, **or** a Unipile-side outage is confirmed (their status page or support), **or** Luka or Mahan says so by hand | This mirrors the existing `Blocked` precedent in `account_state.py`: the one state a human sets, highest precedence, never auto-overwritten |
| 4 | **Withdraw pending invitations: age-gated, never a bulk purge, and never as part of the incident response** | 21 days, **5 to 10 per session** (note 02 §(d); note 07 §2.2 says 10 to 20 and this PRD follows note 02, section 2.3), oldest first, spread across days, **charged to the daily action budget**. Withdrawing during an active incident does **not** lift the restriction (LinkedIn's own page says so) and costs a 3-week re-invite lockout per person. It runs on its own weekly schedule, never as a panic response. **No open-source project anywhere publishes a withdrawal policy; every public tool is a blind bulk-clicker** |
| 5 | **Log the incident to Attio and to the run report before anything returns control to a human** | An incident is a stop, with its own reason code, on the seat's row for that day. `arrived = passed + stopped` extends naturally |

### 9.3 Human steps, for Luka or Mahan

The instruction is deliberately the same regardless of who owns the seat, because LinkedIn's own
automation-suspension recovery instruction is itself a single universal step.

1. **Open the LinkedIn app or web UI directly**, not through Unipile, not through any extension,
   and read the exact banner text. This is the only place the restriction class, and often the
   exact re-enable date, actually appears.
2. **Screenshot the notice** into the incident thread. The exact wording decides which of the four
   restriction classes this is.
3. **Do not click anything promising to speed up review**, do not submit an appeal for an
   automated-activity suspension (the printed date is faster and safer, and you may appeal each
   decision **only once**), and do not log into a second LinkedIn account from the same device
   during the wait.
4. **If it is an identity-verification lock**, complete the ID check personally, from the account
   owner's own device and normal network. No API resolves this.
5. **Disconnect the seat from Unipile**, not just pause the campaign. The engine's own halt stops
   sends, but LinkedIn's instruction is to disable the *tool*, and a live connection that keeps
   polling relations still exercises the account.
6. **Reconnect only after the printed date has passed, plus 2 to 3 days of the owner using
   LinkedIn normally** (browsing, a couple of manual connections, maybe a post) before any
   automated send resumes.
7. **Ramp after an incident starts at week 1**, regardless of how long the seat had been running
   cleanly before, gated on accept rate at or above 25% and zero checkpoints in the prior 7 days
   at each step.

**On the four restriction classes** (note 07 §1.2): temporary invitation restriction (LinkedIn:
*"most restrictions will automatically be removed within one week"*, practitioner range a few
hours to a month), automated-activity suspension (*"automatically be re-enabled at the time
specified in the suspension notice"*, and the printed date is the only real clock), identity
verification lock (no LinkedIn-published timeline; practitioner range 1 to 14 days), and permanent
restriction (no published end, one appeal only). **How many incidents trigger permanent action is
not documented anywhere, including by LinkedIn.** The widely repeated "three strikes" number has
no primary source, shows up across unrelated blogs in a way that reads like citation copying, and
**should be treated as folk knowledge, not fact.** Our own stop posture is deliberately stricter
than waiting to find out, because the *second* incident is already the point at which LinkedIn's
own word "repeated" starts to apply (note 07 §1.2).

**One thing that must never trip this runbook:** the commercial-use limit on search is a monthly
quota that resets on the 1st, unrelated to invitation health (note 07 §1.3).

### 9.4 Slack texts

Plain text via the existing `events.notify_slack` and `SLACK_WEBHOOK_URL`, no retry, never logging
a credential or a URL (note 07 §2.4).

**Checkpoint or 429/422 detected:**
> :rotating_light: LinkedIn engine, seat `<seat_name>` hit a checkpoint (`<checkpoint_type>`) / rate
> signal (`<code>`) at `<time>`. Sending on this seat is halted automatically, no retry attempted.
> <@Luka> / <@Mahan>: open LinkedIn directly on this account, screenshot whatever it shows, and
> reply here with what you see. Do not reconnect the seat in Unipile until this thread is closed.

**Account disconnected or errored:**
> :warning: LinkedIn engine, seat `<seat_name>` status flipped to `<disconnected|errored|degraded>`
> at `<time>`. Halted automatically. This can be a checkpoint gone unanswered, a proxy failure, or
> LinkedIn revoking the session. <@owner>: check the LinkedIn app for a banner before doing
> anything else.

**Accept-rate collapse:**
> :chart_with_downwards_trend: LinkedIn engine, seat `<seat_name>`'s rolling 30-day accept rate is
> `<pct>`% over `<n>` invitations, under the 20% floor. Ramp frozen and tomorrow's drawn cap halved
> to `<n>`/day until it recovers (§2.3). This does not halt sending by itself, but two consecutive
> weeks under 20% escalates, and under 15% the seat halts automatically.

**Two-seat incident, escalating to an all-seats halt:**
> :sos: LinkedIn engine, the same signal (`<signal>`) fired on two seats within 24h: `<seat_a>`,
> `<seat_b>`. All LinkedIn seats halted automatically pending a shared-cause check (Unipile status,
> proxy, webhook delivery). <@Luka>: this needs a human call before anything resumes.

**Ramp step passed** (a deliberate positive signal, not only bad news):
> :white_check_mark: LinkedIn engine, seat `<seat_name>` cleared ramp step `<step>` (`<n>`/day,
> accept rate `<pct>`%, zero checkpoints in 7 days). Cap raised to `<next_n>`/day starting tomorrow.

### 9.5 The rollout table, authoritative

**This one table is the source of truth on what runs when.** It replaces both the previous gate
table and §10.4's separate 48-hour list, which contradicted each other (F13): week one said *no
messages sent yet* and *stop on any 422*, while the 48-hour list deliberately sent messages, sent
the same invitation twice in immediate succession, and invited a recipient chosen to produce an
error. Both were sensible. They were describing **two different activities filed as one**, so they
are separated here, and only one of them gates anything.

- **Stage 0 is a controlled protocol experiment.** Its job is to turn inferences into fixtures. It
  runs against accounts we own, every call is budgeted, and **it graduates nothing**.
- **Stage 1 onward is a clean observation period.** Its job is to establish that normal operation
  produces no checkpoints. **No experiment that deliberately provokes an error runs inside it**, and
  no gate requires one.
- **Real prospects receive invitations from stage 1, and messages only from stage 3** (S23). This had
  to be said explicitly because WPU12's constraint read "no real prospect receives anything until the
  week-4 gate" while stage 2's own gate needs a rolling accept rate over at least 30 invitations, and
  the 125 invitations that ramp produces cannot go to accounts we own. **The two cannot both be true
  and §9.5 is authoritative**, so the WPU12 constraint is corrected rather than the gate. The
  consequence is not cosmetic: the planner path, the exclusivity rules and the suppression push are
  all load-bearing from stage 1, not from stage 3, which is why none of the facade routes was
  deferred (§3.2).

Every gate is a **pass** condition to advance and a **fail** condition to freeze or roll back.
Nothing compresses the ramp below what the post-incident ramp already requires, because a
throwaway seat's first exposure to automation is not different in kind from a seat resuming after
an incident (note 07 §4).

| Stage | Seat(s) | Volume | Duration | Pass gate to advance | Fail / stop |
|---|---|---|---|---|---|
| **Stage 0 · controlled protocol experiments** | Mahan's throwaway, plus **every controlled recipient account named before the stage opens; two accounts we own today**, which is what sets the detection-lag gate (round two F10) | The §10.4 list, in full, including the deliberate duplicate invitation, the deliberate invalid recipient and the slow-ack webhook test | **48 hours**, and a hard stage ceiling of **10 invitations, 10 messages, 30 profile fetches** and the standard poll cadence, all of them budgeted through the governor exactly like production traffic. *"Reads and profile fetches unrestricted"* is withdrawn: a profile fetch is a metered, LinkedIn-visible action and the governor's 30/day applies here too (F13) | **This stage gates nothing.** Its output is the fixture set and the answers to Q1 to Q18. Advancing to stage 1 needs only that the seat is still healthy | Any checkpoint of any of the five types, any account status flip, or any 429 or 422 **that the list did not deliberately provoke**: the stage ends and the incident runbook runs. A 422 from test 15, which exists to capture that 422, is **data, not a failure** |
| **Stage 1 · clean observation, week 1** | Mahan's throwaway | **5 invitations a day, to real prospects picked by the planner.** Messages only to the controlled accounts already connected in stage 0; **no message to anyone else.** Reads and profile fetches run, budgeted | 7 days | Zero checkpoints. **Webhook and relation-poll delivery loss under 5%, with its denominator printed** (F12). **Detection lag published from every controlled accept the period produced, n and the distinct-recipient count printed, with a floor of 2 distinct controlled recipients** (§6.6, round two F10), reported separately from invite-to-accept time. No threshold on the lag itself: no p50 or p95 for it exists anywhere in the public record, and **no gate names a count the named cohort cannot produce** | Any checkpoint of any of the five types. Any 429 or 422. Status flips to `disconnected` or `errored`. Any visible LinkedIn banner. **No deliberate error test runs in this period at all** |
| **Stage 2 · clean observation, weeks 2 to 3** | Mahan's throwaway | **8 then 12/day**, ramping inside the period, never resetting to 5 between days (note 02's W2/W3 numbers; **note 07 §4 says "10 to 15/day" and this PRD follows note 02**, §2.3) | 14 days | Rolling accept rate at or above 25% **over an observed denominator of at least 30 invitations** (§2.3's own minimum, which the ramp does reach: 5x5 + 8x5 + 12x5 is 125 invitations). Zero checkpoints across the full 14 days. Pending invitations under 250. **No accept-count target is set, because at this ramp none is reachable** (F12) | Accept rate under 20% at any point once the denominator exists: immediate freeze at current volume, no further ramp until it recovers. Any checkpoint: immediate full stop, restart at stage 1. Pending invitations over 350 |
| **Stage 3 · week 4** | Mahan's **real** seat joins; the throwaway is retired or kept as a permanent low-volume canary | Mahan's real seat starts at **8/day**, skipping the throwaway's zero-send week, because this is an existing active account with real connection history, not a dormant or brand-new one (Unipile's *"fewer than ~150 connections may experience delivery issues"* caution does not apply to a working daily driver) | 14 days | Accept rate at or above 25%, zero checkpoints, for the full 14 days, **on Mahan's real seat specifically.** The throwaway's health does not substitute for the real seat's own track record | Any checkpoint or restriction on Mahan's real seat: the full incident runbook, not a quiet ramp-back |
| **Stage 4 · weeks 6 to 8** | Mahan's **real** seat. **Luka's seat is not connected to Unipile during this stage** | Ramps to **16/day**, the governor's steady band | 2 to 3 weeks | Mahan's seat holds 16/day with accept rate at or above 25% and zero checkpoints for **2 consecutive weeks** | Same as above for Mahan. **The previous draft's parallel read-only connection of Luka's seat is withdrawn** (F13): connecting Unipile while HeyReach is still live on that account creates a **second provider session**, which §2.1 names as a top-tier restriction signal, so a checkpoint during it could not support the conclusion the gate drew from it (*"the account itself, not the automation, is sensitive"*). It would be evidence of the test, not of the account |
| **Stage 5 · Luka leaves HeyReach, sequentially** | Luka's seat | **A sequential provider handoff, in this order and no other** (F13, tightened by round two F8): (1) pause every HeyReach campaign on Luka's seat and confirm zero HeyReach activity for 72 hours; (2) **disconnect the LinkedIn account from HeyReach itself, not just its campaigns**, and record what HeyReach's own disconnect actually does to the session it holds; (3) from Luka's own LinkedIn, open **Settings, Sign in and security, Where you're signed in**, end every session that is not his own browser, and **record whether the vendor's session appeared there at all**; (4) **only then** connect the seat to Unipile; (5) 7 days of reads and engagement only, its own clean observation week; (6) start sending at **8/day**, Mahan's proven ramp entry point, **not at HeyReach's prior 40/day**, because volume history under one vendor does not transfer | 1 week read-only, then the normal ramp | Only after Mahan's real seat has held the steady band for at least 2 consecutive weeks. **The invariant is one live provider *session*, and a paused campaign is not evidence of one** (round two F8): campaign execution and retained authentication are different things, and pausing the first says nothing about the second. Steps 2 and 3 are the only acts that bear on it, and if neither can establish that the old session is gone, **the run report records that the invariant is unproven for this handoff** rather than the plan claiming it holds | Same stop conditions. **HeyReach's campaigns and subscription are kept, paused and configured, for the whole of stages 5 and 6**, so a rollback costs one re-activation and no rebuild; what step 2 removes is the *account connection*, which HeyReach re-creates in minutes, never the campaigns. **A rollback is itself sequential**: disconnect Unipile first, then reconnect HeyReach. A checkpoint during Luka's read-only week means something to the extent that steps 2 and 3 established that Unipile is the only session on the account, and the run report says which of them actually did |
| **Stage 6 · seats 4 and 5** | Two or three more team accounts | Each new seat runs its **own** full ramp from week 1, in parallel with the others but **never skipping a tier because an earlier seat proved clean** | Staggered by team availability, not gated on a calendar | | Every stop condition above, **evaluated per seat, never pooled**: one seat's incident never resumes another seat's ramp early to compensate |

**Explicit stop conditions, at every stage without exception** (note 07 §4):

- Any checkpoint on any seat: halt that seat.
- Accept rate under 20% rolling 30 days on any seat, once its 30-invitation denominator exists:
  **freeze the ramp and halve that seat's drawn cap** until the rate recovers, and escalate to human
  review if it does not recover within 7 days. **Under 15%: halt** (note 02 §(e.1) trigger 6). §2.3's
  row is the binding statement and this line, §2.3 and §9.4's Slack text said three different things
  before the second pass (S7).
- Any restriction of any of the four classes on any seat: full incident runbook, restart that
  seat's ramp at stage 1.
- Pending invitations on any seat over **350**: stop sending on that seat until the withdrawal job
  has run and the pile is back under 250.
- The same signal firing on two or more seats within 24 hours: halt all seats.

**Three rules the separation buys, each one a rule and not a preference** (F13):

1. **No gate is passed by provoking an error.** Stage 0's deliberate duplicate and deliberate
   invalid recipient produce fixtures, not graduation evidence. Nothing downstream waits on them.
2. **Every call in every stage is budgeted**, stage 0 included. There is no "unrestricted" read
   anywhere in this document any more.
3. **One provider session per account, always.** A migration is sequential: pause the old vendor,
   **disconnect the account from it**, establish what that did to its session, and only then connect
   the new one. Overlapping them to save a week would inject the exact signal the whole safety model
   is built around, and a paused campaign is not a disconnected session (round two F8).
4. **A restored seat does not resume until the restore procedure has been rehearsed.** Until WPU13
   passes, §3.7's steps 1 to 6 may run at any time, and step 7 may not: the seat stays paused for a
   human review instead. Real prospects receive invitations from stage 1, so an unrehearsed recovery
   path is not something to discover in production (round two F7).

### 9.6 Compliance and data, in one screen

| Point | Position | Source |
|---|---|---|
| LinkedIn's User Agreement | The automation clause prohibits the **activity**, not the business model. **Nothing in it is conditioned on commercial intent, resale or scale.** Internal use is not an exemption | note 07 §5.1 |
| What internal use does change | No secondary customer risk: a commercial tool carries the detection exposure of every customer's account at once, ours carries our own 2 to 5 seats. **The blast radius changes; the per-seat probability does not** | note 07 §5.1 |
| The one-account-per-person rule | Still applies to Luka and Mahan personally. Internal use creates no special-purpose account exemption | note 07 §5.1 |
| Data minimisation | **Store what the outreach and the safety governor actually use, and nothing collected only because it was available.** Keep: the profile URL, the event type and timestamp of each touch, message content sent or received, the accept fact. **Do not add** connection count, mutual connections or post history just because Unipile can return them. A fixed, named field list, not "whatever the vendor gives us" | note 07 §5.2 |
| GDPR for US leads | The ICP is US property management, so the territorial trigger mostly does not apply. For an EU-resident contact, the same legitimate-interest basis that governs our email outreach applies identically. **The LinkedIn-specific risk is in the collection method, not the storage**, and this engine sources contacts from Attio rather than scraping LinkedIn's graph, so that exposure is avoided by construction | note 07 §5.3 |
| Retention | Activity rows and enrollment history are audit trail; keep them. A person with no reply and no meeting across 12 to 24 months of combined outreach is an archival candidate. **`do_not_contact` and opt-out records are kept indefinitely**, so a person who objected is never re-enrolled years later because their record was archived and lost its flag | note 07 §5.4 |
| Backups and retention, together | **A full database export carries every message body, so it is stored outside git, access-restricted, and retained 8 weekly snapshots and no more** (§3.7). `tools/linkedin/deploy/backup.sh` runs the export and **prints only a `snap-<12 hex>` id and row counts, never the export path and never a secret**. Committing exports into permanent git history would keep prospect conversations for ever and silently defeat the `messages` table's own 12-month expiry, which is the one retention promise this document actually makes about message content (F10). **The restore was rehearsed end to end on 2026-09-24 (WPU13): 26 s of machine time, measured recovery time in §3.7** | review F10 |

---

## 10 · Build plan for the swarm

Fourteen work packages in dependency order. **The governor is first and is fully testable with no
network and no deployment at all**, which is the point: the component where a bug costs a seat
gets built and proved before anything can reach LinkedIn. **The thirteenth, WPU3b, is new from the
review** (F15): a small, explicitly scoped contract-validation exercise on the throwaway seat that
runs **before** the packages whose fixtures assume provider fields, pagination and error shapes we
have never seen.

Specs below mirror the shape in `context/process/wp-specs.json` (`wp`, `title`, `process_files`,
`depends_on`, `scope`, `files_allowed`, `acceptance`, `constraints`, `apply_allowed`,
`estimate_days`) so a session can relaunch any package without re-deriving it. **`wp-specs.json` is
the operative spec and the blocks below are the readable summary** (S21): a swarm agent is launched
from the JSON, the two live wave scripts embed it byte for byte, and the `wave` line in each block
below is documentation rather than a field the JSON carries. Where the two differ in wording, the
JSON binds; where they differ in *substance*, that is a defect and the JSON is what gets fixed. Every package obeys
the ledger law and the swarm guardrails in `09-agent-operator.md`: batches of 25, dry run is the
default, `--apply` only where the day's go is recorded in `loop-ledger.md`, secrets from `.env` and
never printed, reports under `tools/<tool>/runs/` and committed.

**Three rules that come from the runtime and shape every package below.**

1. **Every `npx` command runs from the repo root.** `package.json` and `convex.json` live there
   and `convex.json` points at `tools/linkedin/convex/` (`tools/linkedin/CLAUDE.md`).
2. **There is no `convex test` subcommand.** `convex-test` is a Vitest library, so every
   TypeScript acceptance command is `npx vitest run --config tools/linkedin/vitest.config.ts
   <filter>` plus a `tsc --noEmit` typecheck (note 08 §6.1, §6.10).
3. **Every function file, every schema field and every index follows
   `tools/linkedin/convex/_generated/ai/guidelines.md`**: argument validators on every function,
   `internalQuery` / `internalMutation` / `internalAction` for everything the public internet must
   not call, `withIndex` instead of `filter`, bounded reads instead of `.collect()`, no wall-clock
   read inside a query, `crons.interval` and `crons.cron` only, and the two-argument
   `ctx.db.get(table, id)` and `ctx.db.delete(table, id)` forms.

**WPU2 is deliberately a skeleton.** It ships the schema, the control surface, the crons and four
no-op entry-point stubs (`plan.drawAllSeats`, `poll.run`, `sweep.run`, `report.daily`). Every later
package then **replaces exactly one file**, so no two packages inside a wave ever share an owner.
That is the same rule the wave scripts already enforce at unit level, applied at package level.

### 10.1 Dependency order and estimates

| WP | Title | Depends on | Wave | Network? | Days |
|---|---|---|---|---|---|
| **WPU1** | The governor, pure TypeScript and offline | none | 1 | **no** | 3.0 |
| **WPU2** | Schema, control, kill switch, TTL sweep, crons, the skeleton | none (parallel with WPU1) | 1 | **no** | 2.0 |
| **WPU3** | Unipile transport as actions, `FakeUnipile`, the fixture set, the error taxonomy | none (parallel) | 1 | **no** | 2.0 |
| **WPU3b** | **Contract validation on the throwaway seat**: reads plus a minimal budgeted set of writes, sanitised responses pinned as fixtures | WPU3 | **2, alone** | **yes**, the throwaway seat only | 0.5 |
| **WPU4** | The sequence engine: state machine, due-step, write-ahead outbox, fenced record, verifier, nine stop rules | WPU1, WPU2, WPU3, **WPU3b** | 3 | **no** | 3.5 |
| **WPU5** | Detection: the three polls, the reconciler, the high-water mark | WPU2, WPU3, **WPU3b** | 3 | **no** | 2.5 |
| **WPU6** | Webhook HTTP action: raw body, HMAC, dedupe, deferral | WPU2, WPU3 | 3 | **no** | 1.0 |
| **WPU7** | Seat lifecycle, checkpoints, the control surface | WPU1, WPU2 | 3 | **no** | 2.0 |
| **WPU8** | Rendering in Python, the no-brace gate, variants, the Attio mirror in TypeScript | WPU4 | 4 | **no** | 1.5 |
| **WPU9** | `UnipileProvider` facade over the ten HTTP routes, dispatch and pre-flight wiring | **WPU3b**, WPU4, WPU5, WPU8 | 4 | **no** | 2.0 |
| **WPU10** | Ledger roll-up route, the committed daily report, Slack alerts | WPU4, WPU9 | 4 | **no** | 1.0 |
| **WPU11a** | **Deploy tooling, offline**: `deploy.sh`, the `--smoke` driver's skeleton, the two race-probe functions in `ops.ts`, all written and unit-tested against a fake or an in-memory backend | WPU2, WPU7 | **4c, parallel with WPU10** | **no** | 0.5 |
| **WPU11** | Deploy: env into the deployment, `npx convex deploy`, `--smoke`, the two race probes | WPU1 to WPU10, **WPU11a** | 5 | **yes**, the dev deployment only | 1.0 |
| **WPU10b** | The whole-loop dry day on LinkedIn: one full chain run on the pinned cohort, dev deployment, FakeUnipile transport, before stage 0 opens | WPU9, WPU10, WPU11 | 5b, after WPU11 and before WPU12 | **yes**, the dev deployment only, FakeUnipile (no LinkedIn or Unipile call) | 1.0 |
| **WPU12** | Canary operations on the throwaway seat, stage 0 and the clean observation period | WPU11 | 6 | **yes**, Unipile | 2.0 build, then calendar |
| **WPU13** | **The backup restore rehearsal**, on a deployment of its own, and the export retention job | WPU11 | 7, **gated on §9.5 stage 3** | **yes**, an isolated deployment only | 1.5 |
| | **Total, as an engineering budget** | | | | **26.0** |

**The number is a budget, not a forecast** (F15). 26.0 is the coding allocation the packages sum
to. **It moved from 22.0 to 23.0 in the second pass** by exactly one day, and not because anything
grew: WPU11 was carrying a full restore rehearsal inside a one-day budget alongside the deploy
script, the environment push, the smoke run and two race probes, so the rehearsal was never costed at
all. It is now WPU13, gated on §9.5 stage 3 rather than on wave 5 (S32). **WPU11 stays at 1.0**,
which is credible for what is left in it and was not credible for what was in it before. **It moved
again from 25.5 to 26.0 when WPU11a split off**: the deploy script, the smoke skeleton and the two
race-probe functions are now written and unit-tested offline, in wave 4c, parallel with WPU10, so
wave 5 no longer waits alone on all ten prior packages to run its own authoring work — only the
actual run against the dev deployment. The extra half day is the cost of testing that tooling twice,
once offline against a fake and once for real, rather than once.

**Round two moved it from 23.0 to 25.5, across five packages, and the two and a half days are real
work rather than a buffer**: WPU2 gains two tables and about thirty fields (+0.5), WPU4 gains the inline
suppression refresh and the error-disposition table (+0.5), WPU5 gains the restore quarantine, the
acceptance-cohort maturity rule and the `chargeAt` re-anchoring (+0.5), WPU7 gains
`control:abandonAttempt`, `control:releaseSuppression` and the handoff refusal (+0.5), and WPU13
gains the quarantine proof (+0.5). Everything else absorbed its change inside its existing budget.
It is **not** a delivery date, for a reason the review put plainly: important interfaces and
recovery semantics were still unresolved when the number was written, and entire fixture-driven
components would otherwise be built against provider fields, pagination behaviour and error shapes
nobody had ever seen. Two things follow, and both are requirements:

- **Calendar ramp time is separate and is not compressible.** §9.5's rollout is 6 to 8 weeks of
  observation that no amount of engineering shortens.
- **There is a re-estimate checkpoint, and it is after WPU3b.** Once the send-state contract (§3.4,
  §5.5) and the facade contract (§3.2) are fixed against real responses, WPU4, WPU5 and WPU9 are
  re-estimated from what WPU3b found, and the new numbers replace these. **No speculative percentage
  buffer is added**, then or now: an honest re-estimate at the one point where the unknowns collapse
  beats a padded guess today.

**Why WPU3b sits alone in wave 2, and what that costs.** WPU4, WPU5 and WPU9 all depend on it, so
nothing can run beside it; **WPU4 to WPU7 therefore form wave 3**, and the two wave scripts are cut
that way. WPU6 and WPU7 could technically have run in wave 2 alongside it, but the wave is defined
by its dependency frontier rather than by what happens to fit, and a wave whose packages finish at
different gates is a wave with two gates. The cost is roughly half a day of serialisation. **It buys
the difference between fixtures we invented and fixtures the provider actually produced**, before
three packages are written against them.

**Wave 1 starts selectively, in the order round two allows** (`decisions.md`, 2026-09-17 21:36).
**WPU3 first**: the transport, the error taxonomy and the fixtures depend on none of the contested
contracts, and its one change is the certainty-versus-disposition split of §5.5, which is settled in
this version. **WPU2 next**, now that §3.3 names every field the revised contracts need rather than
implying them. **WPU1 last of the three**, because its accept-rate cohort rule (§6.7) and its
delayed-send accounting (§3.3, §5.4) are what round two changed underneath it. The three still run
in one wave once they start; what the order buys is that no package begins against a contract this
version was still moving.

**WPU3b needs a human before it can start.** Mahan connects the throwaway seat through Hosted Auth;
until that account exists in Unipile, WPU3b cannot run and wave 3 cannot open. That dependency is a
calendar item, not an engineering one, and it belongs in the plan rather than in a surprise.

**File ownership per wave, which is why the waves are cut where they are.** `convex/crons.ts` and
`convex/schema.ts` are written once, by WPU2. `convex/control.ts` is created by WPU2 (wave 1) and
extended by WPU7 (wave 3). `convex/http.ts` is created by WPU6 (wave 3) and extended by WPU9
(wave 4). `convex/plan.ts`, `poll.ts` and `report.ts` are stubbed by WPU2 and each is replaced by
exactly one later package; `convex/sweep.ts` is WPU2's and stays WPU2's, because the mirror repair
that §3.8 called "the existing sweep" lives in WPU5's reconciler, not here (G9).
`convex/timezones.ts` and `tools/linkedin/timezones.py` are WPU1's, alongside `reasons`, and follow
the same source-and-mirror rule (G1). **`convex/suppression.ts` is new from round two and is WPU4's**,
because the refresh it holds is called inline by `send.run` and by nothing else; WPU5 reports on it
and never writes it, and WPU9 only posts to the route in front of it. WPU3b writes only fixtures and run reports, and WPU13 only
deploy scripts and run reports, so both collide with nothing. **No file has two owners inside one
wave.**

**Calendar, not effort.** With the swarm running each wave in parallel that is roughly 5 to 7
working sessions of build, plus WPU3b's own half day and whatever calendar Mahan's seat connection
takes, followed by the rollout in §9.5, which is 6 to 8 weeks and is not compressible. The Convex
runtime moves work rather than removing it: WPU2 and WPU11 get cheaper (no store contract test, no
IAM, no zip, no table creation script) and WPU1 gets no cheaper, because a governor re-written in
TypeScript is still a governor.

### 10.2 The specs

```
WPU1
  title:  The governor, pure TypeScript and offline
  depends_on: []
  wave:   1
  scope:  Create tools/linkedin/ as a self-contained tool (its CLAUDE.md exists; add one row to
          tools/README.md) and stand up the TypeScript test harness: devDependencies convex-test,
          vitest and @edge-runtime/vm in the repo-root package.json, tools/linkedin/vitest.config.ts
          with environment "edge-runtime" and an explicit root of tools/linkedin, and
          tools/linkedin/convex/tsconfig.json. Implement convex/governor.ts and convex/pacing.ts as
          PURE TypeScript to PRD section 2.3 and research note 02 section (e): one decide(seat,
          actionType, now, windows, control) body behind two entry points (peek is read-only and
          takes no write path; the reserve path calls the same body inside the tick mutation), the
          six gate groups in the stated order (kill switches and seat state, clock, budget, health,
          rhythm, and the commit re-check), the three verdicts allow/defer/halt, the day-plan draw
          (cap drawn 80 to 100 percent of dayMax, the day's window computed as the INTERSECTION of
          the campaign's recipient-local send window and the seat's 07:00 to 23:00 sanity range,
          open and close jittered 30 to 45 minutes, slots drawn then min-gap swept, the random seed
          recorded; there is NO cross-seat de-collision, F14), the business-hours and holiday gate
          walking one minute at a time over an eight-day horizon in both the seat's and the
          recipient's zones, the state-to-IANA lookup itself in
          tools/linkedin/timezones.py with convex/timezones.ts as its tested mirror (westernmost
          zone for the fifteen split states, America/Phoenix for Arizona, America/Los_Angeles as the
          flagged default for a missing state, non-US refused; G1) and the timezone feasibility
          check as a pure function over it
          (PRD 7.5) with a table test over the real target states on a DST day and a
          standard-time day, the rolling 24-hour and 7-day sums computed from timestamped
          action rows and never from day buckets, the humanReserve subtraction (8 of 80 on a daily
          driver, 0 on the throwaway), the ramp stage caps 5/8/12/16, the accept-rate floor with its
          30-invite denominator and its ramp exemption, the 90-second minimum gap, the 5x penalty
          cost with the 120-second spacing bonus, and the govern:window_unreadable fail-closed path
          when the window read comes back at its row cap. NOTHING in these two files imports
          _generated/server, touches ctx, reads Date.now() or reads env: now, the window rows and
          the control flags are all arguments, which is what makes a simulated week a loop rather
          than a timer. Write the closed reason and flag vocabulary in tools/linkedin/reasons.py
          (the source of truth, Python, per tools/CLAUDE.md) and mirror it to
          convex/reasons.ts, with tools/linkedin/test_reasons.py parsing the TypeScript file and
          failing if the two lists differ in either direction. Derived from this section's
          acceptance list, the test suite must additionally prove: every invariant I1 to I12 (PRD
          section 2.2) has at least one named test; a whole-week frozen-clock simulation (note 02
          section f.9) passes and is byte-identical on replay with the same seed; decide() called
          10000 times against drawnCap 16 returns allow exactly 16 times and returns a decision
          record every single time, bounded by count and not by wall time; evaluating at 23:59 and
          00:01 UTC on the same seat-local day gives an identical 7-day rolling sum; a seat in
          America/Los_Angeles with 16 sends evaluated at 17:01 Pacific still reads 16 and returns
          govern:day_cap_spent; a seat built with timezone "UTC+2" raises while "Europe/Paris" does
          not; spring-forward and fall-back days each produce exactly one day plan with a full slot
          list; a window read returned at its row cap returns govern:window_unreadable and never a
          truncated sum; and arrived == passed + stopped on the govern stage in every test.
  files_allowed: ["tools/linkedin/convex/governor.ts", "tools/linkedin/convex/pacing.ts",
          "tools/linkedin/convex/timezones.ts", "tools/linkedin/convex/reasons.ts",
          "tools/linkedin/convex/governor.test.ts", "tools/linkedin/convex/pacing.test.ts",
          "tools/linkedin/convex/timezones.test.ts", "tools/linkedin/convex/tsconfig.json",
          "tools/linkedin/vitest.config.ts", "tools/linkedin/reasons.py",
          "tools/linkedin/timezones.py", "tools/linkedin/test_timezones.py",
          "tools/linkedin/test_reasons.py", "tools/linkedin/__init__.py",
          "tools/linkedin/CLAUDE.md", "tools/README.md", "package.json"]
  acceptance:
    - "cd <repo> && npx vitest run --config tools/linkedin/vitest.config.ts governor"
    - "cd <repo> && npx vitest run --config tools/linkedin/vitest.config.ts pacing"
    - "cd <repo> && npx tsc --noEmit -p tools/linkedin/convex/tsconfig.json"
    - "cd <repo> && python3 -m tools.linkedin.test_reasons"
  constraints:
    - "No network, no deployment, no npx convex dev, no npx convex deploy in this package"
    - "governor.ts and pacing.ts import nothing from convex/ and nothing from _generated"
    - "No day buckets anywhere. Windows are summed from timestamped rows"
    - "A new way to defer means adding the code to reasons.py FIRST, then mirroring it"
    - "Attribute openclaw-unipile (MIT) and YALC (MIT) in a module comment"
    - "Do not port: YALC's UTC isToday, its fail-open blocklist, its constant pace delay, its catch-block revert on timeout"
    - "The governor is deliberately NOT @convex-dev/rate-limiter; PRD 3.4 records why"
  apply_allowed: false
  estimate_days: 3.0
```

```
WPU2
  title:  Schema, control, kill switch, TTL sweep, crons, the skeleton
  depends_on: []
  wave:   1
  scope:  Implement convex/schema.ts as PRD section 3.3 verbatim: the FIFTEEN tables (seats,
          actionEvents, observedInvitations, dayPlans, slots, enrollments, campaigns, outbox,
          messages, webhookReceipts, decisions, control, runs, and round two's suppressions and
          orderTombstones) with a validator on every field and exactly the named indexes. The
          fields the revised contracts need are named here rather than by reference (round two F2):
          seats.activeAttemptId with activeAttemptEventId, activeAttemptOutboxId,
          activeAttemptActionKey, activeAttemptStartedAt, activeAttemptState, attemptsStarted,
          attemptsResolved and lastAttemptResolvedAt (F1), plus the freshness clocks
          healthCheckedAt, observedInvitesAsOf, pendingInvitesAsOf and the pollState record holding
          each poll type's cursor, lastCompletedAt and coverage; actionEvents carrying reservedAt
          (audit) AND chargeAt (the budget timestamp) with chargeBasis, resolvedAt, completedAt and
          attemptId, indexed by_seat_and_actionType_and_chargeAt and by_outcome_and_chargeAt (round
          two F4); enrollments carrying orderKey, orderImmutableHash, orderAcceptedAt,
          recipientTimezone, recipientTzSource, recipientState, campaignWindowAtOrder,
          replyStateAsOf, attributionHold and the four quarantine fields; outbox carrying
          disposition, delivered, retriesUsed, noRetry, releasedAt and attemptHistory, with
          abandoned and quarantined added to its state union; observedInvitations carrying
          resolutionSource, withdrawnBy, acceptConfirmedAt and coverageAtLastSeen; messages carrying
          unresolved in its source union and attributionResolvedAt; and the campaigns table with
          its sendWindow object, its noteRequiresHook flag and its blank-means-09:00-to-17:00
          default written out explicitly at load (F5, F9, G5), index fields spelled into the index name, no table over three indexes,
          expiresAt plus by_expiresAt on messages, webhookReceipts, decisions and runs, and NO
          expiry on actionEvents, outbox, observedInvitations, suppressions or orderTombstones. Implement convex/convex.config.ts
          declaring the six required environment variables (UNIPILE_API_KEY, UNIPILE_DSN,
          UNIPILE_WEBHOOK_SECRET, ENGINE_FACADE_KEY, SLACK_WEBHOOK_URL, ATTIO_API_KEY) so a deploy
          missing one fails; never declare CONVEX_SITE_URL or CONVEX_CLOUD_URL. Implement
          convex/control.ts: readControl (global plus seat, read first in every write path),
          pause, resume, seatPause, seatResume, setDryRun and a status internalQuery, with pause
          cancelling every open slot's scheduled job via ctx.scheduler.cancel so a resume is quiet
          by construction. Implement convex/sweep.ts as PRD 3.4's TTL pattern: delete by
          by_expiresAt in .take(500) batches per table and re-schedule with
          ctx.scheduler.runAfter(0, ...) while a batch comes back full. Implement convex/crons.ts
          with exactly four crons using only crons.interval and crons.cron: draw day plans every 30
          minutes, poll unipile every 30 minutes, sweep expired at 03:17 UTC, daily report at 04:05
          UTC. Ship convex/plan.ts, convex/poll.ts and convex/report.ts as NO-OP STUBS with the
          right signatures and validators so crons.ts and the later packages typecheck; WPU4, WPU5
          and WPU10 each replace exactly one of them. report.daily's stub returns a balanced empty
          report over the runs table. Contract tests with convex-test: every table accepts a valid
          document and rejects a malformed one, every index is queried at least once, the sweep
          deletes exactly the expired rows and nothing else and continues past 500, a paused
          control document is visible to the very next mutation with no cache to bypass, pause
          cancels open slot jobs, and setDryRun is readable from a mutation. Plus, from round two: a
          suppressions write carrying an older observedAt than the stored row is REJECTED and
          counted, never applied; a person with no suppressions row reads as unknown and never as
          clear; a localHold survives a later clear push; an orderTombstone is visible to a create
          in the same transaction that would insert the enrollment; and a rolling-window read
          includes a row whose resolvedAt is absent even when its chargeAt is older than the window.
  files_allowed: ["tools/linkedin/convex/schema.ts", "tools/linkedin/convex/convex.config.ts",
          "tools/linkedin/convex/control.ts", "tools/linkedin/convex/sweep.ts",
          "tools/linkedin/convex/crons.ts", "tools/linkedin/convex/plan.ts",
          "tools/linkedin/convex/poll.ts", "tools/linkedin/convex/report.ts",
          "tools/linkedin/convex/schema.test.ts", "tools/linkedin/convex/control.test.ts",
          "tools/linkedin/convex/sweep.test.ts"]
  acceptance:
    - "cd <repo> && npx vitest run --config tools/linkedin/vitest.config.ts schema"
    - "cd <repo> && npx vitest run --config tools/linkedin/vitest.config.ts control"
    - "cd <repo> && npx vitest run --config tools/linkedin/vitest.config.ts sweep"
    - "cd <repo> && npx tsc --noEmit -p tools/linkedin/convex/tsconfig.json"
  constraints:
    - "No network, no deployment, no npx convex dev or deploy in this package"
    - "Read env through the typed `env` import from ./_generated/server, never process.env"
    - "crons.hourly, crons.daily and crons.weekly are forbidden; only crons.interval and crons.cron"
    - "Never .collect() an unbounded table; .take() or paginate everywhere"
    - "actionEvents, outbox, observedInvitations, suppressions and orderTombstones carry no expiresAt and are never swept"
  apply_allowed: false
  estimate_days: 2.0
```

```
WPU3
  title:  Unipile transport as actions, FakeUnipile, the fixture set, the error taxonomy
  depends_on: []
  wave:   1
  scope:  Implement convex/unipile.ts as a thin fetch wrapper over Unipile v1 in the DEFAULT
          Convex runtime, never "use node": getProfile, sendInvitation, withdrawInvitation,
          listSentInvitations, listRelations, startChatFromInbox, sendMessage, listChats,
          listChatMessages, getAccount, listAccounts. Every call takes its base URL and key from
          the typed env import, sends 400 to 1500 ms of per-call jitter from the caller not from
          inside the wrapper, and returns a discriminated result rather than throwing a bare
          Error. Implement convex/errors.ts with the full RFC 7807 type table from note 01 section
          3.1 plus the 422 sub-type table from note 03 section (a.3), mapping each to one of a
          closed UnipileErrorCode set and to TWO INDEPENDENT ATTRIBUTES, which round two F3
          separated: `delivered` (no | unknown) and `disposition` (terminate | terminate_step |
          halt_campaign | halt_seat | transition | defer | retry_once | needs_human). Knowing a
          request did not deliver is not permission to send it again, and the previous single
          four-class taxonomy put blocked_recipient, invalid_message, already_connected and
          limit_exceeded on a retry list while PRD 5.6 required termination, a campaign halt, an
          alternate transition and a quota stop for those same four. ONLY TWO CLASSIFICATIONS CARRY
          retry_once, both of them "the network write never happened": a connection error that
          provably never reached Unipile (DNS, TLS, connection refused before any byte was written),
          and a write-ahead row still in claimed that never advanced to sending.
          isIndeterminateSend is deliberately narrow:
          only errors/request_timeout or HTTP 504, and ONLY on write categories. Implement
          convex/fakeUnipile.ts as a response table the tests install with
          vi.stubGlobal("fetch", ...); it takes the loaded fixture table as a constructor argument
          so no non-test module under convex/ reaches outside that directory. Write the fixture set
          of section 10.3 as JSON under tools/linkedin/fixtures/unipile/, loaded in tests with
          import.meta.glob("../../fixtures/unipile/*.json", { eager: true }). Derived from this
          section's acceptance list, the tests must prove: a 504 on a write classifies
          indeterminate while a 504 on profile_read classifies as an ordinary failure with cost 0;
          errors/cannot_resend_yet gives terminate_step (per target) and errors/limit_exceeded gives
          defer (the seat's invitations stop for the rolling window and NO attempt is consumed);
          every documented type maps to exactly one disposition and exactly one delivered value; no
          disposition other than retry_once appears on a certainly-not-delivered error that PRD 5.6
          terminates, halts or transitions; exactly two classifications carry retry_once, asserted by
          exhaustion over the type table (round two F3); and every
          fixture file loads and is referenced by at least one named test.
  files_allowed: ["tools/linkedin/convex/unipile.ts", "tools/linkedin/convex/errors.ts",
          "tools/linkedin/convex/fakeUnipile.ts", "tools/linkedin/fixtures/unipile/",
          "tools/linkedin/convex/unipile.test.ts", "tools/linkedin/convex/errors.test.ts"]
  acceptance:
    - "cd <repo> && npx vitest run --config tools/linkedin/vitest.config.ts errors"
    - "cd <repo> && npx vitest run --config tools/linkedin/vitest.config.ts unipile"
    - "cd <repo> && npx tsc --noEmit -p tools/linkedin/convex/tsconfig.json"
  constraints:
    - "No network. Every test replaces fetch with the fixture table"
    - "Never add \"use node\" to any file; fetch and Web Crypto are in the default runtime"
    - "No retries inside the transport. Retry policy belongs to the engine"
    - "The Unipile key and the signature value are never logged"
    - "Log the invite response's optional usage percentage unconditionally from the first send"
    - "Pin the 422 sub-type question open: the first real 422 from a live seat gets captured into a fixture before either reading is trusted"
  apply_allowed: false
  estimate_days: 2.0
```

```
WPU3b
  title:  Contract validation on the throwaway seat
  depends_on: ["WPU3"]
  wave:   2 (alone)
  scope:  The one package in this plan that talks to Unipile before the engine exists, and it is
          deliberately tiny (F15). Implement tools/linkedin/probe/contract.py: a standard-library
          urllib probe, dry run by default, that exercises the Unipile v1 surface WPU4, WPU5 and
          WPU9 are about to be written against, and pins every response as a SANITISED fixture
          under tools/linkedin/fixtures/unipile/real/. READS, all of them budgeted and none of them
          repeated more than the budget allows: GET /accounts and GET /accounts/{id} (the
          `sources[].status` shape -- v1 has no top-level status or is_locked -- plus
          connection_params); GET /users/{identifier}?account_id (provider_id shape,
          network_distance, member_urn presence); GET /users/relations?account_id&limit&cursor and
          GET /users/invite/sent?account_id&limit&cursor (Q7: does the sent list carry a cursor
          [yes, confirmed live]; Q14: is member_urn present [yes, confirmed live]; each route's
          pagination style); GET /chats and GET /chats/{id}/messages (is_sender, message_type,
          Message.id); GET /webhooks (v1 has no delivery-log route -- `/webhooks/conversations/` is
          v2-only -- so this pins the registration shape instead, not the loss-measurement shape).
          WRITES, a minimal and explicitly budgeted set, every one of them to an account we
          own: at most 2 invitations (one note, one no-note, to capture the RelationRequest shape
          and whether the response carries the usage percentage, Q5), at most 2 messages (one
          start-chat from the inbox route, one into an existing chat), at most 1 withdrawal, and at
          most 6 profile fetches. Nothing else. The probe refuses to run with a target that is not
          on its allow-list of our own accounts, refuses to exceed any budget, and writes one run
          report per invocation under tools/linkedin/runs/. Every pinned fixture is SANITISED
          before it is written: no API key, no signature, no cookie, no real prospect name, no
          third-party profile id that is not ours, and the sanitiser is itself tested. Finally,
          re-run WPU3's error-taxonomy tests against the pinned real responses and record every
          place the real shape differs from the inferred one, as a short findings list in the run
          report and as the answers to Q5, Q7, Q10 and Q14 written into PRD section 11.2. This
          package does NOT implement engine behaviour, does not touch convex/, and does not
          graduate any rollout gate: it is stage 0 of section 9.5 only in the sense that it runs on
          the same throwaway seat, and its output is fixtures.
  files_allowed: ["tools/linkedin/probe/", "tools/linkedin/fixtures/unipile/real/",
          "tools/linkedin/test_probe.py", "tools/linkedin/runs/",
          "context/process/12-linkedin-engine-prd.md"]
  acceptance:
    - "cd <repo> && python3 -m tools.linkedin.probe.contract --plan  # prints every call and its budget, makes none"
    - "cd <repo> && python3 -m tools.linkedin.test_probe  # the sanitiser, the allow-list, the budget refusal"
    - "cd <repo> && python3 -m tools.linkedin.probe.contract --apply --seat mahan-throwaway  # within budget, report persisted"
    - "cd <repo> && npx vitest run --config tools/linkedin/vitest.config.ts errors  # WPU3's taxonomy, now against real fixtures"
  constraints:
    - "Mahan connects the throwaway seat through Hosted Auth FIRST; without it this package cannot start"
    - "The controlled recipient accounts are NAMED in the probe's allow-list before it runs, and that named list is what sets stage 1's detection-lag gate: one first accept per recipient, two accounts today (round two F10)"
    - "The throwaway seat only, and every write target is an account we own, on an allow-list the probe enforces"
    - "Hard budget: 2 invitations, 2 messages, 1 withdrawal, 6 profile fetches, and the standard poll cadence. Exceeding any of them is a refusal, not a warning"
    - "Every fixture is sanitised before it is written: no key, no signature, no cookie, no real prospect data"
    - "No convex/ file is touched. This package writes fixtures, a probe and run reports"
    - "This package graduates no rollout gate and no deliberate error is provoked here; the deliberate duplicate and invalid-recipient tests belong to WPU12 stage 0"
    - "Write the answers to Q5, Q7, Q10 and Q14 into PRD section 11.2 and the differences from the inferred taxonomy into the run report"
  apply_allowed: "the throwaway seat only, within the stated call budget"
  estimate_days: 0.5
```

```
WPU4
  title:  The sequence engine
  depends_on: ["WPU1", "WPU2", "WPU3", "WPU3b"]
  wave:   3
  scope:  Implement PRD section 5 across four files. convex/plan.ts REPLACES WPU2's stub: drawDay
          as an insert-if-absent inside one mutation on (seatId, localDate), persisting the day
          plan and one slots document per slot, each slot scheduled with ctx.scheduler.runAt and
          its returned job id patched back onto the slot; drawAllSeats computing each seat's local
          date from its IANA zone; a re-draw cancelling open slot jobs and inserting a new revision.
          convex/tick.ts: runSlot as ONE internalMutation that reads control first, loads the slot
          and returns if it is not open, REFUSES with outbox:seat_attempt_in_flight when the seat's
          activeAttemptId is set whatever its age (F1), picks the oldest ELIGIBLE enrollment on
          by_seat_and_nextDueAt (skipping rows whose campaign window intersected with the seat's
          sanity range is closed right now for that row's own recipient timezone, so an unsendable
          row never blocks a sendable one, F5), refuses on an existing outbox actionKey with
          outbox:already_claimed, calls the pure decide() over the window read (.take(2000), fail
          closed on a full take), inserts the reserved actionEvents row, claims the outbox row AND
          sets activeAttemptId in the SAME transaction, patches the slot to consumed, bumps the
          seat's fence, schedules internal.send.run with { eventId, attemptId, fence }, and inserts
          the decisions row. convex/send.ts implements PRD section 3.4's SIX-step write path:
          re-load, then per-call jitter, then THE SUPPRESSION REFRESH (an inline helper in
          suppression.ts, not a scheduled job, which reads Attio for that ONE person whenever the
          stored verdict is not an explicit clear inside the 15-minute budget and writes it back
          under the monotonic observedAt rule; a failed read writes lastRefreshError and nothing
          else, round two F1), then a CONDITIONAL beginSend internalMutation that
          re-checks attempt ownership, pause and dry-run, seat health, the freshly refreshed
          suppression verdict, the quarantine and noRetry flags, the nine
          stop rules and both time windows, moves the outbox row claimed to sending and re-anchors
          chargeAt to its own commit instant (any failure
          releases the claim with send:begin_refused and the row is late, never re-anchored, F2),
          then the ONE fetch, then the idempotent fenced record mutation, which advances the
          enrollment, sets resolvedAt and re-anchors chargeAt forward to the trusted send time,
          clears activeAttemptId conditionally on it still naming this attempt,
          schedules the Attio mirror on success and the Slack alert on indeterminate or penalty. A
          record call carrying a RETIRED attempt id is not rejected outright: it may write the fact
          (the outbox terminal state, the externalId, the event's resolution) and may never clear
          the lane, advance the enrollment or schedule anything (round two F9).
          An indeterminate outcome patches activeAttemptState to uncertain and LEAVES THE SEAT
          BLOCKED; no timeout anywhere releases it. record, the reconciler and the polls run while
          paused: a pause blocks causing an effect, never recording one. convex/sequence.ts:
          the sequence definition loader with its six pre-flight rules, the per-lead state set and
          transition table, dueAt() counting forward in business days in the seat's timezone with
          the time of day preserved and the window boundary jittered 0 to 45 minutes, the daily
          daily budget as a TRUE ROLLING 24-hour sum with no midnight reset and summed off chargeAt
          rather than the reservation instant, an unresolved row pinned in the window until it
          resolves, and spacing measured from the previous action's COMPLETION (F7, round two F4),
          the six-step
          write-ahead of PRD 3.4, the crash sweep of *_sending rows older than the call timeout
          (which never frees the seat's lane), the verify-before-retry table of PRD 5.5 as the
          reviews rewrote it (positive delivery evidence promotes and never re-sends; every
          certainly-not-delivered error takes its ONE disposition from the table, which is
          retry_once in exactly two cases and terminate, terminate_step, halt_campaign, halt_seat,
          transition or defer in all the others, round two F3; EVERYTHING ELSE, three
          clean absences over thirty minutes included, stays charged and moves to needs_human with
          no automatic retry, F3; a retry_once row moves released to claimed under a NEW attemptId
          with attemptHistory appended, retriesUsed incremented and outbox:retry_armed stamped, and
          a second retry is refused; late positive evidence is recorded against the original attempt
          and never restarts a cancelled sequence), the nine stop rules re-evaluated inside
          beginSend immediately before the fetch, and the duplicate-providerId rule the planner
          cannot see. The tests must cover PRD section 5's eight edge cases verbatim, plus: a SECOND
          RESERVATION ATTEMPTED WHILE THE FIRST ACTION IS DELIBERATELY SUSPENDED is refused with
          outbox:seat_attempt_in_flight and writes nothing (F1); a pause landing between the
          reservation and the jitter makes beginSend refuse while record on an already-sent attempt
          still writes (F2); a note over 300 characters is caught at load and the campaign never
          goes live (sequence:copy_invalid); errors/limit_exceeded on an invite stops the seat's
          invitations for the rolling window while already-connected leads keep receiving messages;
          a crash between fetch and record leaves the event reserved, still charged, the seat
          blocked, and the reconciler resolves it; a timeout goes to needs_human and is NEVER
          retried automatically; WEBHOOK-BEFORE-RECORD and RECORD-BEFORE-WEBHOOK both resolve to one
          message attributed to us and never to a human takeover (F4); A DUE SEND AFTER AN OTHERWISE
          QUIET HOUR refreshes suppression inside the send action and proceeds, while an Attio
          failure during that refresh holds the row with sequence:suppression_stale and releases the
          claim (round two F1); a send reserved at T and executed at T+20 minutes charges the window
          from its ACTUAL send time and is still counted 23 hours later (round two F4);
          errors/limit_exceeded defers without consuming an attempt while a pre-request connection
          failure arms exactly one retry (round two F3); a create whose orderKey carries a
          cancellation tombstone is refused with sequence:order_cancelled (round two F5); and a
          second call to record writes nothing, while a call carrying a RETIRED attempt id writes
          the fact and never the lane (round two F9).
  files_allowed: ["tools/linkedin/convex/plan.ts", "tools/linkedin/convex/tick.ts",
          "tools/linkedin/convex/send.ts", "tools/linkedin/convex/sequence.ts",
          "tools/linkedin/convex/suppression.ts",
          "tools/linkedin/convex/plan.test.ts", "tools/linkedin/convex/tick.test.ts",
          "tools/linkedin/convex/send.test.ts", "tools/linkedin/convex/sequence.test.ts",
          "tools/linkedin/convex/suppression.test.ts", "tools/linkedin/fixtures/sequences/"]
  acceptance:
    - "cd <repo> && npx vitest run --config tools/linkedin/vitest.config.ts sequence"
    - "cd <repo> && npx vitest run --config tools/linkedin/vitest.config.ts tick"
    - "cd <repo> && npx vitest run --config tools/linkedin/vitest.config.ts send"
    - "cd <repo> && npx vitest run --config tools/linkedin/vitest.config.ts plan"
    - "cd <repo> && npx vitest run --config tools/linkedin/vitest.config.ts suppression"
    - "cd <repo> && npx tsc --noEmit -p tools/linkedin/convex/tsconfig.json"
  constraints:
    - "No network. FakeUnipile through vi.stubGlobal, scheduled chains through vi.useFakeTimers and t.finishAllScheduledFunctions"
    - "Never call Unipile outside send.ts; never decide pacing outside governor.ts"
    - "The reply and do_not_contact check FAILS CLOSED"
    - "Due is never re-anchored and never skipped. Lateness is a reported number"
    - "normalizeOutboundText runs before a body is stored, so stored and read-back bodies are byte-comparable"
    - "Never use @convex-dev/action-retrier on the send path: Unipile has no idempotency key"
    - "The budget timestamp is chargeAt, never reservedAt, and an unresolved row never ages out of a window (round two F4)"
    - "Certainty and disposition are two fields: only two classifications may carry retry_once (round two F3)"
    - "At least one test advances the clock between the reserve and beginSend; a suite that only drains the chain instantly has not tested F2, F7 or round two F4"
  apply_allowed: false
  estimate_days: 3.5
```

```
WPU5
  title:  Detection: the three polls, the reconciler, the high-water mark
  depends_on: ["WPU2", "WPU3", "WPU3b"]
  wave:   3
  scope:  Implement PRD section 6. convex/poll.ts REPLACES WPU2's stub: ONE internalAction that
          pages seat by seat and poll type by poll type, never fanning out one action per seat,
          and re-schedules itself with a cursor argument if it approaches the action time limit,
          because only 8 scheduled jobs run at once on this deployment class. Each poll type is
          gated by the governor's own cooldown as a budgeted action type (poll_relations at 4 hours
          with a randomised per-seat offset and first page only unless the cursor moved,
          poll_invites hourly, poll_messages hourly with an `after` cursor), so the 30-minute cron
          cadence is never the poll cadence. The invitations fold upserts observedInvitations on
          (seatId, invitedUserId), never deletes, never patches firstSeenAt, and sets resolution
          when a row leaves the pending list. The messages pull writes one messages document per
          message with expiresAt at 12 months and applies the is_sender / messageId negative match
          that identifies a human's hand-sent message. convex/detect.ts holds the join by
          providerId and the accept-source ranking. convex/reconcile.ts resolves reserved
          actionEvents and outbox rows in `sending` older than the reconcile horizon against
          Unipile's read side, RE-ANCHORS each resolved row's chargeAt forward to the trusted send
          time and sets resolvedAt so the row can finally age out of the rolling window (round two
          F4), sweeps due-date drift, refreshes seat health and the freshness clocks
          (healthCheckedAt, observedInvitesAsOf, pendingInvitesAsOf,
          pollState[type].lastCompletedAt), CLEARS A RESTORE QUARANTINE only on positive evidence
          from provider history or from the records that survive a snapshot, never on a clock (round
          two F7), and records the lag
          and loss instrumentation (webhookSeenAt, pollConfirmedAt, relationCreatedAt, acceptLag,
          webhook loss rate). The acceptance cohort it feeds keeps every sent invitation, withdrawn
          ones included, under a 7-day maturity rule that knows nothing about withdrawal (round two
          F6). Tests must prove: re-running the same invitation poll writes zero new
          rows, and a poll where 5 of 30 vanished does NOT reduce the count but DOES set resolution
          on those 5; 30 hand-sent invitations seeded as source human make the next 50 decide()
          calls defer with govern:week_budget_spent and a nextEligibleAt equal to the instant the
          oldest leaves the 7-day window; with the poll stubbed to lag one hour the machine's
          additional sends in that hour are at most 2; a messages response with is_sender true on
          messageIds we never sent lands as source human ONLY when no attempt of ours on that
          conversation is pending or indeterminate, and otherwise lands as unresolved with
          follow-ups held (F4); DELIVERY-THEN-CRASH, where the message lands, the process dies
          before record, the webhook arrives and the reconciler runs, resolves to our own message
          and never to a human takeover (F4); an observation older than its freshness budget forces
          a refresh and a FAILED refresh HOLDS the write with sequence:reply_state_stale or
          sequence:suppression_stale (F6); a cursor is never advanced before the rows that page
          produced are durably written; a partial or failed invitation page records coverage partial
          and leaves unseen rows in their previous state rather than reading as disappearance (F6);
          dropping every webhook for 24 hours and running only the polls recovers the correct accept
          state; poll_relations events in any rolling hour never exceed 4; an accept confirmed by
          poll with no webhook inside 24 hours is counted in the webhook loss rate WITH ITS
          DENOMINATOR PRINTED (F12); WITHDRAWING SEVENTY OF A HUNDRED PENDING INVITATIONS LEAVES THE
          MEASURED ACCEPT RATE UNCHANGED and cannot authorise a ramp increase, while the withdrawals
          appear as their own reported line (round two F6); a quarantined step is never cleared by
          elapsed time and is never re-sent without positive evidence (round two F7); a resolved
          row's chargeAt moves forward and never backwards, while an unresolved row stays in the
          window however old it is (round two F4); and the poll never schedules more than two
          concurrent jobs.
  files_allowed: ["tools/linkedin/convex/poll.ts", "tools/linkedin/convex/detect.ts",
          "tools/linkedin/convex/reconcile.ts", "tools/linkedin/convex/poll.test.ts",
          "tools/linkedin/convex/detect.test.ts", "tools/linkedin/convex/reconcile.test.ts"]
  acceptance:
    - "cd <repo> && npx vitest run --config tools/linkedin/vitest.config.ts poll"
    - "cd <repo> && npx vitest run --config tools/linkedin/vitest.config.ts detect"
    - "cd <repo> && npx vitest run --config tools/linkedin/vitest.config.ts reconcile"
    - "cd <repo> && npx tsc --noEmit -p tools/linkedin/convex/tsconfig.json"
  constraints:
    - "No network. FakeUnipile through vi.stubGlobal"
    - "Polls are budgeted actions and go through the governor with their own cooldowns"
    - "Never walk the full relations cursor chain when the first page shows nothing new"
    - "Branch pagination on the account product; do not assume one style"
    - "observedInvitations only grows; firstSeenAt is never updated after insert"
    - "One polling action that pages, never one action per seat: the concurrency limit is 8"
    - "The acceptance denominator keeps withdrawn invitations; the only exclusion is a fixed 7-day maturity rule (round two F6)"
    - "A restore quarantine is cleared by evidence or by a human, never by a clock (round two F7)"
  apply_allowed: false
  estimate_days: 2.5
```

```
WPU6
  title:  Webhook ingress as an HTTP action
  depends_on: ["WPU2", "WPU3"]
  wave:   3
  scope:  Implement convex/http.ts (creating it) with the httpRouter and the POST /unipile route,
          and convex/events.ts with the receipt and processing mutations, to PRD section 3.5. Order
          of operations: const raw = await request.text() FIRST and never request.json(); parse
          unipile-signature as t=<unix>,v0=<hex> and reject an age over 300 seconds with 401;
          HMAC-SHA256 over `${t}.${raw}` with crypto.subtle and UNIPILE_WEBHOOK_SECRET from the
          typed env import, compared with a HAND-WRITTEN constant-time compare because
          node:crypto's timingSafeEqual is not in the default runtime; JSON.parse(raw) and narrow
          every field as unknown before use, returning 400 on a body that fails validation; ONE
          ctx.runMutation to events.receive, which queries webhookReceipts by_eventId, inserts with
          expiresAt at 30 days when absent, and ONLY THEN schedules internal.events.process, so the
          dedupe sits in front of the side effect and not merely in front of the insert; return 202
          when fresh and 200 when duplicate, both before any real work. Register ALL TEN facade
          route paths of PRD section 3.2 as guarded 501 stubs so the router shape exists and WPU9
          replaces every one of them (S16: WPU6 said ten and WPU9 said five).
          Subscribe to account.status.*, account.locked/unlocked, relation.new and message.new.
          relation.new triggers the profile-fetch confirmation, never a direct state write;
          message.new is written straight to the messages table. Tests use t.fetch(path, init).
  files_allowed: ["tools/linkedin/convex/http.ts", "tools/linkedin/convex/events.ts",
          "tools/linkedin/convex/http.test.ts", "tools/linkedin/convex/events.test.ts",
          "tools/linkedin/fixtures/unipile/webhooks/"]
  acceptance:
    - "cd <repo> && npx vitest run --config tools/linkedin/vitest.config.ts http"
    - "cd <repo> && npx vitest run --config tools/linkedin/vitest.config.ts events"
    - "cd <repo> && npx tsc --noEmit -p tools/linkedin/convex/tsconfig.json"
  constraints:
    - "No network, no deployment. Every webhook test goes through t.fetch"
    - "A wrong signature returns 401 and writes nothing; a body re-serialised before verification returns 401"
    - "The same event delivered three times produces one state change and two events:duplicate"
    - "A duplicate relation.new does NOT re-trigger a send-message-1 action"
    - "A handler exception past the signature check still returns 2xx"
    - "No state is written only by a webhook path"
    - "Re-read Unipile's event-type reference before wiring subscriptions; the list is explicitly versioned and grows"
  apply_allowed: false
  estimate_days: 1.0
```

```
WPU7
  title:  Seat lifecycle, checkpoints, and the control surface
  depends_on: ["WPU1", "WPU2"]
  wave:   3
  scope:  Implement convex/seats.ts to PRD section 4: connect via Hosted Auth for the throwaway
          seat, the cookie path documented but not wired until a daily-driver seat is added, the
          proxy country pinned to "ae" on every seat (decisions.md 2026-09-17 18:35, batch 4), the
          two state axes (unipileStatus mirrored from Unipile, governState ours), the transition
          table, the checkpoint-to-action table, the health reads and the seven alerts. The connect
          path refuses a seat still flagged as connected at another provider, and a real seat's
          handoff requires an OLD-PROVIDER ACCOUNT DISCONNECT plus a recorded answer to what that
          disconnect did to the vendor's session, never a campaign pause alone (round two F8). Extend
          convex/control.ts (created by WPU2) with halt, release, the resolution verbs and the full
          status query: halt is
          idempotent and first-reason-wins, release is human-only, records who and why, always
          returns the seat to ramping stage 1 and re-draws today's plan, and status returns every
          seat's two state axes, caps, today's drawn cap, pending count, accept rate, open slots,
          reserved events older than the reconcile horizon, quarantined rows and today's counts. The
          verbs are control:resolveAttempt (sent or not_sent: clears the lane, keeps the charge),
          control:abandonAttempt (round two F9: bump the fence so the old invocation can no longer
          act, end the enrollment with a terminal outcome, keep the charge, set outbox.noRetry
          permanently, THEN release the lane conditionally), control:resolveEnrollment (ends an
          enrollment and deliberately touches no lane) and control:releaseSuppression (clears a
          localHold a human decided was wrong). The operator surface
          is `npx convex run control:<verb>` with JSON arguments, from the repo root; it is the
          ONLY supported way to touch a control document, a seat's paused flag or a halt. Tests
          must prove: a checkpoint then a 422 changes state once and keeps the CHECKPOINT as
          haltedReason; every decide() after a halt returns halt before evaluating the clock or the
          budget; release returns the seat as ramping stage 1, never active; a seat paused more
          than 5 days resumes into ramping stage 1; a seat with no writes for more than 5 days
          moves from active to ramping stage 1 at plan-draw time; pausing a seat cancels its
          open slot jobs so a resume does not fire a queued burst; ABANDONING AN UNCERTAIN ATTEMPT
          ends the enrollment, keeps the charge, sets noRetry and frees the lane, a later reserve on
          that seat then succeeds, and late positive evidence from the abandoned attempt is still
          recorded as a fact without reviving anything (round two F9); and connecting a seat whose
          old provider is paused but NOT disconnected is refused (round two F8).
  files_allowed: ["tools/linkedin/convex/seats.ts", "tools/linkedin/convex/control.ts",
          "tools/linkedin/convex/seats.test.ts", "tools/linkedin/convex/control.test.ts"]
  acceptance:
    - "cd <repo> && npx vitest run --config tools/linkedin/vitest.config.ts seats"
    - "cd <repo> && npx vitest run --config tools/linkedin/vitest.config.ts control"
    - "cd <repo> && npx tsc --noEmit -p tools/linkedin/convex/tsconfig.json"
  constraints:
    - "No network, no deployment in this package"
    - "The engine can never clear a kill switch or a halt"
    - "A checkpoint is never solved automatically; the TOTP / Infinite-Login path is not built (D4: throwaway seat only)"
    - "Reads continue while paused or halted; only writes stop"
    - "Every control verb records who set it, when and why"
    - "abandonAttempt is the only verb that both ends an enrollment and frees the lane; resolveEnrollment never frees a lane (round two F9)"
    - "A real seat is connected to Unipile only after the old provider's ACCOUNT is disconnected and the session question is answered in writing (round two F8)"
  apply_allowed: false
  estimate_days: 2.0
```

```
WPU8
  title:  Rendering in Python, the no-brace gate, variants, and the Attio mirror
  depends_on: ["WPU4"]
  wave:   4
  scope:  Rendering STAYS IN PYTHON, in tools/ingest, because the copy parser, the hook gate and
          the approval flow already live there and the engine receives fully rendered strings
          (decisions.md 2026-09-17 18:35, the boundary). Implement tools/ingest/render_linkedin.py
          to PRD sections 7.3 and 7.4: the four rendering rules, the post-render hard gate on any
          surviving brace pair, the two-point length check (300 at load, 280 at pre-flight),
          normalizeOutboundText, and deterministic variant assignment (hash of person id modulo
          variant count) for the sales and content lanes. Extend tools/ingest/copy_doc.py's parser
          to read 2 to 3 opener and closer variants per message slot from the sequences file.
          Implement convex/attio.ts as the mirror: an internalAction scheduled from send.record and
          from the detection path, writing PRD section 8.1's transition table through the Attio
          REST API with the same PUT-versus-PATCH and multiselect rules tools/ingest/attio.py
          already encodes, reading ATTIO_API_KEY from the typed env import. Attio stays the system
          of record; the mirror never reads back into engine state.
  files_allowed: ["tools/ingest/render_linkedin.py", "tools/ingest/copy_doc.py",
          "tools/ingest/test_render_linkedin.py", "tools/ingest/test_copy_doc.py",
          "tools/linkedin/convex/attio.ts", "tools/linkedin/convex/attio.test.ts",
          "tools/ingest/fixtures/"]
  acceptance:
    - "cd <repo> && python3 -m tools.ingest.test_render_linkedin"
    - "cd <repo> && python3 -m tools.ingest.test_copy_doc"
    - "cd <repo> && npx vitest run --config tools/linkedin/vitest.config.ts attio"
    - "cd <repo> && npx tsc --noEmit -p tools/linkedin/convex/tsconfig.json"
  constraints:
    - "No network. The Attio mirror's tests stub fetch"
    - "Unipile substitutes nothing. Whatever string we pass is what a real prospect reads"
    - "A missing outreach_hook on podcast or mentorship excludes the person; nothing is sent with an empty clause or a literal brace"
    - "A missing first_name drops the leading clause and capitalises the next word, with no filler"
    - "A missing company_name or sender_first_name excludes the person"
    - "Re-rendering the same lead twice picks the same variant"
    - "No Bounced outcome and no emails_sent bump is ever written from the LinkedIn lane"
    - "Variants go through the same per-campaign approval in the Google Doc as the single version"
  apply_allowed: false
  estimate_days: 1.5
```

```
WPU9
  title:  UnipileProvider over the ten HTTP routes, dispatch and pre-flight wiring
  depends_on: ["WPU3b", "WPU4", "WPU5", "WPU8"]
  wave:   4
  scope:  Implement tools/linkedin/engine_client.py: urllib over the ten facade routes of PRD
          section 3.2's method-to-endpoint contract with the x-engine-key header from
          ENGINE_FACADE_KEY, a 20-second timeout, no SDK and no deploy key. A 20-second timeout is
          an UNKNOWN outcome, never a rejection: the client retries the same deterministic orderKey
          or reads GET /orders/{orderKey}, and only a definite rejection may roll an enrollment back
          to Never sent (F8). A 404 from that lookup means NOT PRESENT YET, never never-accepted,
          because the original POST can still be committing while the lookup runs; the submission
          stays HELD and is resolved by retrying the same immutable order under the same key. To
          abandon one instead, POST /orders/cancel writes a cancellation TOMBSTONE that
          orders.create reads in the same transaction it would insert the enrollment, including when
          no enrollment exists yet (round two F5). Implement tools/ingest/unipile_provider.py satisfying the SendingProvider Protocol
          in tools/ingest/provider.py VERBATIM and register it in _REGISTRY as "unipile". The
          facade adapts the engine to OUR vocabulary, never the other way round: Campaign.status is
          our normalised STATUSES, Step.delay_after_days is ALWAYS days to wait AFTER a step with
          the last step 0. Because Unipile has no campaign object, campaign() and campaigns() are
          served from our own campaign store and activate() flips our own live flag. add_lead posts
          a fully rendered order to POST /orders; campaigns_holding answers from GET
          /orders/holding; pause_lead and unsubscribe_lead post to POST /orders/cancel with a code
          from the closed list; analytics reads GET /report/daily. Suppression is a PUSH, POST
          /suppression, carrying an explicit clear or suppressed verdict per person with the asOf of
          the Attio read behind it; the engine stores it under the monotonic observedAt rule and
          refreshes a stale person itself inside the send action, so Python never serves a GET
          /suppression and the engine never fetches Attio from a mutation (G14, round two F1). A
          missing or unmappable recipient state is the FLAGGED AND COUNTED America/Los_Angeles
          default with recipientTzSource 'default', never a refusal and never a silent fallback to
          the seat's zone (G1); a non-US or unknown country is still a pre-flight refusal.
          normalise_event maps Unipile
          events onto the eight-name SEND_EVENTS tuple. On the Convex side, extend convex/http.ts
          (created by WPU6) by replacing ALL TEN 501 stubs with real handlers behind a
          constant-time x-engine-key check (S16), and implement convex/orders.ts with the idempotent
          upsert on the deterministic orderKey, the lookup route, and the cancel mutation; reuse of
          an orderKey with different immutable content is a 409, never an overwrite (F8). At
          acceptance time, in the same mutation, refuse an order for a person already holding a
          non-terminal LinkedIn enrollment on any seat, on by_personId_and_state, with
          sequence:duplicate_profile (G6). Tests must additionally prove: a GET /orders/{orderKey}
          returning 404 while the original POST is still in flight leaves the submission HELD and
          the later commit still produces exactly one enrollment; a cancel followed by that late
          commit produces NO enrollment and sequence:order_cancelled; and an orderKey reused with a
          different orderImmutableHash is a 409 (round two F5). Wire channel-aware dispatch and pre-flight so
          a LinkedIn row routes to this provider from the Campaigns tab's column L, never from
          SENDING_PROVIDER, and so pre-flight adds the no-brace gate, the note-length gate and a
          governor peek that refuses a push the seat cannot possibly pace today.
  files_allowed: ["tools/linkedin/engine_client.py", "tools/linkedin/test_engine_client.py",
          "tools/ingest/unipile_provider.py", "tools/ingest/provider.py",
          "tools/ingest/dispatch.py", "tools/ingest/preflight.py", "tools/ingest/events.py",
          "tools/ingest/test_provider.py", "tools/ingest/fixtures/",
          "tools/linkedin/convex/http.ts", "tools/linkedin/convex/orders.ts",
          "tools/linkedin/convex/orders.test.ts"]
  acceptance:
    - "cd <repo> && python3 -m tools.linkedin.test_engine_client"
    - "cd <repo> && python3 -m tools.ingest.test_provider"
    - "cd <repo> && python3 -m tools.ingest.test_dispatch_cap"
    - "cd <repo> && python3 -m tools.ingest.test_preflight"
    - "cd <repo> && npx vitest run --config tools/linkedin/vitest.config.ts orders"
    - "cd <repo> && npx tsc --noEmit -p tools/linkedin/convex/tsconfig.json"
  constraints:
    - "No network. The Python tests run against a fake facade, never against a deployment"
    - "Every Protocol method signature is matched verbatim; WPU10 and WPU12 code against them"
    - "SENDING_PROVIDER stays smartlead; flipping it never selects unipile"
    - "A LinkedIn campaign row is never activated on an email provider; a needs_activation entry with no resolvable channel is HELD, never guessed"
    - "A failed push rolls the enrollment back to Never sent"
    - "dispatch --max-push N bounds ENROLLMENTS created; the daily report shows enrollments created and invitations sent as two separate numbers"
    - "Never a 'status' key in update_campaign; activate() is the only status write in the repo"
    - "Instantly is history: no write of any kind goes there"
    - "The facade never holds a Convex deploy key; the x-engine-key shared secret is the only credential"
    - "A 404 on the order lookup is not-present-yet and keeps the submission held; abandoning one is a cancellation tombstone, never a rollback (round two F5)"
    - "Suppression goes one way, as a push with an explicit per-person verdict and its asOf; there is no GET /suppression (round two F1, F2)"
  apply_allowed: false
  estimate_days: 2.0
```

```
WPU10
  title:  The ledger roll-up route, the committed daily report, Slack alerts
  depends_on: ["WPU4", "WPU9"]
  wave:   4
  scope:  Replace WPU2's convex/report.ts stub with the real thing: every run writes one `runs`
          document with stages select, govern, send and record against the closed vocabulary in
          convex/reasons.ts, and internal.report.daily rolls the day's runs rows into the shape
          tools/ingest/report.py's build_report already produces, plus per-seat arrived, passed and
          stopped, every stop id and reason, budget consumption, maybe-sent rows, seat health,
          enrollments created versus invitations sent as two separate numbers, accept lag with its
          denominator and its distinct-recipient count, webhook loss rate and human-sent invitations
          observed. Round two adds four lines: suppression refreshes attempted, refreshed, rejected
          as stale and failed, with the rows held by sequence:suppression_stale (F1); rows
          quarantined by a restore, named, with the age of the oldest (F7); the acceptance cohort as
          matured invitations, confirmed accepts and WITHDRAWALS AS THEIR OWN LINE rather than a
          denominator adjustment (F6); and unresolved charges listed separately with their
          reservedAt, because they are pinned in the rolling window until they resolve (F4). The daily cron already
          registered by WPU2 calls it. Implement tools/linkedin/daily.py, which pulls GET
          /report/daily through engine_client and writes tools/linkedin/runs/<date>-daily.json,
          committed: printing is not persisting, and this file is the ledger law's durable record.
          Implement convex/alerts.ts as an internalAction posting to SLACK_WEBHOOK_URL on a seat
          going disconnected or errored, a day cap hit before mid-afternoon, any row stuck in
          sending, any unbalanced ledger, any run that raised, plus the five incident texts in PRD
          section 9.4. A deferred action appears as a stop for that run with its id, its reason and
          its nextEligibleAt in detail, and the run still balances; an unbalanced stage makes the
          CLI print the ledger and exit 1, and the report is written even when a stage does not
          balance.
  files_allowed: ["tools/linkedin/convex/report.ts", "tools/linkedin/convex/alerts.ts",
          "tools/linkedin/convex/report.test.ts", "tools/linkedin/convex/alerts.test.ts",
          "tools/linkedin/daily.py", "tools/linkedin/test_daily.py", "tools/linkedin/runs/"]
  acceptance:
    - "cd <repo> && npx vitest run --config tools/linkedin/vitest.config.ts report"
    - "cd <repo> && npx vitest run --config tools/linkedin/vitest.config.ts alerts"
    - "cd <repo> && python3 -m tools.linkedin.test_daily"
    - "cd <repo> && python3 -m tools.linkedin.daily --date 2026-09-17 --dry-run --fake-facade"
    - "cd <repo> && npx tsc --noEmit -p tools/linkedin/convex/tsconfig.json"
  constraints:
    - "No network. The daily CLI test runs against a fake facade"
    - "Printing is not persisting"
    - "Never log a credential or a webhook URL"
    - "The per-run ledger is a runs document, never a log line: logs cap at 256 lines per execution"
    - "Committing one file per run to git is forbidden; a runs document per run, a git file per day"
  apply_allowed: false
  estimate_days: 1.0
```

```
WPU11a
  title:  Deploy tooling, offline: deploy.sh, the smoke skeleton, the two race-probe functions
  depends_on: ["WPU2", "WPU7"]
  wave:   4c, parallel with WPU10
  scope:  Split out of WPU11 because everything in this package is written and proven offline, so
          it can run beside WPU10 in wave 4c instead of waiting alone in wave 5 for nine other
          packages to finish; WPU11 depends on this package and does the one thing that still needs
          the real dev deployment, which is actually running what gets built here. Implement
          tools/linkedin/deploy/deploy.sh: read .env and assert the six PRD 3.7 variables are
          non-empty; read the target deployment name from CONVEX_DEPLOYMENT in .env.local; refuse
          and exit non-zero on any --prod flag before reading anything else, because the production
          deploy key never enters this repo's tooling (G13). With no --deploy flag, the default,
          print the plan (the six variable names, the target deployment, the commands that would
          run) and make no npx call at all. With --deploy, push each variable with its own
          `npx convex env set NAME VALUE` call, never --from-file, then run `npx convex deploy`,
          which fails rather than ships if convex.config.ts declares a variable the deployment does
          not hold; print the webhook URL to register in the Unipile dashboard on success. Implement
          tools/linkedin/deploy/smoke.py as the --smoke driver's skeleton: in --plan mode it prints
          the two calls a real smoke run makes (`npx convex run control:status`, then a dry-run
          two-person slot through WPU9's facade once WPU9 exists) and the balanced-report assertion
          it will apply, opening no socket. Implement the two race-probe functions in
          tools/linkedin/convex/ops.ts exactly as WPU11 will invoke them, both internalActions,
          argument-validated, never exported to a route, a slot or a cron, and both refusing to run
          unless the control document's dryRun flag already reads true. raceProbe fires two
          concurrent reservations on one seat and asserts exactly one allow and one refusal by
          activeAttemptId, and carries the review's F1 case as a required branch: hold the first
          reservation's send deliberately suspended after its reserve commits, fire a second
          reservation on the same seat, and assert it is refused with outbox:seat_attempt_in_flight
          and writes nothing (review F1). latenessProbe schedules N runAt slots and returns the
          shape the lateness distribution will fill once real jobs have fired; it justifies no
          cross-seat coordination, because none is being added (review F14). Both are exercised here
          only through convex-test, which does not simulate the OCC retry path (note 08 §6.5): this
          package proves the guard, the validators and the outcome-counting offline; it cannot prove
          the concurrency claim itself, which is exactly why WPU11 repeats both calls for real.
  files_allowed: ["tools/linkedin/deploy/", "tools/linkedin/convex/ops.ts",
          "tools/linkedin/convex/ops.test.ts"]
  acceptance:
    - "cd <repo> && bash -n tools/linkedin/deploy/deploy.sh"
    - "cd <repo> && ./tools/linkedin/deploy/test_deploy.sh"
    - "cd <repo> && python3 tools/linkedin/deploy/smoke.py --plan"
    - "cd <repo> && npx vitest run --config tools/linkedin/vitest.config.ts ops"
    - "cd <repo> && npx tsc --noEmit -p tools/linkedin/convex/tsconfig.json"
  constraints:
    - "No network and no deployment of any kind: the default deploy.sh mode and smoke.py's --plan mode make no npx call and open no socket"
    - "deploy.sh refuses any --prod flag, in any spelling, before reading .env (G13)"
    - "deploy.sh pushes each declared variable with its own npx convex env set call, never --from-file"
    - "convex/ops.ts exists for these two probes only; it is never called by a cron, a slot or a route, and both refuse to run unless dryRun already reads true"
    - "The race probe's second-reservation-while-suspended case is required, not optional (review F1)"
    - "No cross-seat de-collision is measured or added (review F14)"
  apply_allowed: false
  estimate_days: 0.5
```

```
WPU11
  title:  Deploy: run the deployment, npx convex deploy, --smoke, the two race probes
  depends_on: ["WPU1", "WPU2", "WPU3", "WPU3b", "WPU4", "WPU5", "WPU6", "WPU7", "WPU8", "WPU9", "WPU10", "WPU11a"]
  wave:   5
  scope:  WPU11a authored deploy.sh, smoke.py and ops.ts's two race-probe functions, all offline;
          this package depends on it and runs them for real against the dev deployment
          fine-ladybug-452. Run `./tools/linkedin/deploy/deploy.sh --deploy` from the REPO ROOT
          against the deployment named by CONVEX_DEPLOYMENT in .env.local, dev and production held
          separately; it fails rather than ships if convex.config.ts declares a variable the
          deployment does not hold. Then --smoke: `npx convex run control:status`, then smoke.py's
          dry-run slot on a two-person cohort through WPU9's facade, failing non-zero if the
          returned report is unbalanced, if applied is not false, or if any declared variable reads
          back empty. Print the exact webhook URL to register in the Unipile dashboard:
          https://<deployment>.convex.site/unipile. Confirm the weekly `npx convex export` step
          writes OUTSIDE git to a restricted path with 8 weekly snapshots retained (F10). The
          REHEARSED RESTORE moved out of this package in the second pass and is WPU13, gated on PRD
          9.5 stage 3 (S32). Round two corrected the rationale rather than the split: stage 1
          contacts real prospects, so "only canary data is at risk" was never true, and the rule
          that covers the gap is that UNTIL WPU13 PASSES A RESTORED SEAT DOES NOT RESUME SENDING
          (PRD 3.7, round two F7). The export runs from day one either way. Finally, invoke the two
          race-probe functions WPU11a wrote, on the DEV deployment only, and commit the evidence
          under tools/linkedin/runs/: (Q19) fire two drawDay mutations for the same seat-day inside
          one action with Promise.all and assert exactly one plan, and two runSlots on one seat and
          assert exactly one reserved event, including the F1 suspended-attempt branch; (Q20)
          schedule 100 jobs across an hour, read scheduledTime versus actual start from the
          _scheduled_functions system table, and publish the lateness distribution.
  files_allowed: ["tools/linkedin/deploy/", "tools/linkedin/convex/ops.ts",
          "tools/linkedin/runs/", "tools/linkedin/CLAUDE.md", "tools/README.md"]
  acceptance:
    - "cd <repo> && ./tools/linkedin/deploy/deploy.sh --dev --smoke"
    - "cd <repo> && npx convex run control:status"
    - "cd <repo> && npx convex run ops:raceProbe '{\"repeats\":50}'"
    - "cd <repo> && npx convex run ops:latenessProbe '{\"jobs\":100,\"spanMinutes\":60}'"
    - "cd <repo> && python3 -m tools.linkedin.test_daily"
  constraints:
    - "The DEV deployment fine-ladybug-452 only. Never --prod, never a production deploy key"
    - "No Unipile call of any kind in this package; the smoke runs with dryRun engaged"
    - "The Unipile key is the one v1 key (unscoped -- v1 has no key scoping), used by nothing else and never printed"
    - "Removing one required env var must make the deploy fail, not the next slot run"
    - "Every npx command runs from the repo root, where convex.json lives"
    - "Commit the raceProbe and latenessProbe results under tools/linkedin/runs/ and write the answers into PRD section 11.2"
    - "The production deploy key never enters the .env this repo's tooling reads; dev uses npx convex dev --once against fine-ladybug-452 (G13)"
  apply_allowed: "the dev deployment fine-ladybug-452 only"
  estimate_days: 1.0
```

```
WPU12
  title:  Canary operations on Mahan's throwaway seat
  depends_on: ["WPU11"]
  wave:   6
  scope:  Name the controlled recipient accounts BEFORE the stage opens, because the detection-lag
          gate is one first accept per named recipient and two owned accounts supply two, not six
          (round two F10). Connect the throwaway seat via Hosted Auth, pin the proxy country to "ae", register
          https://<deployment>.convex.site/unipile in the Unipile dashboard with the webhook
          secret, seed one campaign at 5 invites a day, and run the 48-hour test list in section
          10.4 followed by the week-one list. Publish the measurements (accept lag p50 and p95,
          webhook loss rate, the real per-method rate limits read off the dashboard, the first real
          422's type, and whether the invite response's usage percentage populates for LinkedIn)
          back into this file and into context/process/loop-ledger.md, and capture the first real
          422 and the first real usage response into tools/linkedin/fixtures/unipile/ so the error
          taxonomy stops being an inference.
  files_allowed: ["tools/linkedin/runs/", "tools/linkedin/fixtures/unipile/",
          "context/process/loop-ledger.md", "context/process/12-linkedin-engine-prd.md"]
  acceptance:
    - "cd <repo> && npx convex run control:status  # one seat, running, ramping stage 1, cap 5"
    - "cd <repo> && python3 -m tools.linkedin.daily --date <d>  # committed and balanced, every day of the period"
    - "Stage 0's 48 hours elapsed with zero checkpoints and zero 429s, and no 422 the list did not deliberately provoke"
    - "detection_lag published from every CONTROLLED accept the stage produced, with n and the distinct-recipient count printed and a floor of 2 distinct recipients, reported separately from invite-to-accept time (PRD 6.6, round two F10)"
    - "Webhook loss rate reported with its denominator printed, at whatever denominator the period produced"
    - "The dashboard's actual per-method rate limits are recorded in this PRD"
  constraints:
    - "The throwaway seat only. A real prospect may receive an INVITATION from stage 1 (PRD 9.5 is authoritative and its stage-2 accept-rate gate needs a 30-invitation denominator) but NO MESSAGE before stage 3; every message before then goes to an account we own (S23)"
    - "Two go rows in loop-ledger.md, canonical format, one for the pilot and one for the day's quota. Two gos, two rows"
    - "Any checkpoint of any type stops the canary and pages Luka; no retry, ever"
    - "maxActionsPerTick stays 1 for the first real run"
    - "Do not run the deliberate 429 test on this seat (section 10.4's closing note)"
    - "A real seat's handoff disconnects the old provider's ACCOUNT and records what that did to its session; a paused campaign is not evidence of a terminated session (round two F8)"
  apply_allowed: "the throwaway seat only, at 5 invitations a day"
  estimate_days: 2.0
```

```
WPU13
  title:  The backup restore rehearsal and the export retention job
  depends_on: ["WPU11"]
  wave:   7, gated on PRD 9.5 stage 3 rather than on a wave finishing
  scope:  Split out of WPU11 in the second pass (S32), because a one-day package cannot also carry
          a full restore rehearsal, and because the thing a restore protects during stages 0 to 2 is
          throwaway-seat canary data whose loss costs a re-run rather than a relationship. Two
          pieces. FIRST, the export retention job: tools/linkedin/deploy/backup.sh runs
          `npx convex export` weekly into ~/backups/linkedin-engine/ OUTSIDE git, keeps exactly 8
          weekly snapshots and deletes the oldest on write, and prints nothing sensitive (F10, PRD
          3.7 step 4, PRD 9.6). SECOND, the rehearsal: follow PRD 3.7's eight-step (steps 1 to 6
          executed, step 7 withheld by rule, step 8 is this rehearsal) restore procedure
          end to end on a DEPLOYMENT OF ITS OWN, seeded from a real export, with a deliberate gap
          between the snapshot and the restore in which invitations and messages were sent, and
          prove the five things the procedure exists for: that control:pause precedes the restore
          and that BOTH zero open slot jobs AND zero set activeAttemptIds are confirmed, because an
          open slot is a send that has not started while a set lane is one that may be running; that
          the restore lands in an ISOLATED deployment holding no Unipile key, with the pause and
          dryRun re-applied by hand afterwards rather than trusted from the snapshot, which carries
          its own control rows; that EVERY STEP THAT COULD HAVE BEEN DELIVERED IN THE GAP IS
          QUARANTINED EVEN WHEN NO ATTEMPT ROW SURVIVES, built from the enrollment and the calendar
          rather than from the attempt rows the restore deleted (round two F7); that the
          reconciliation runs against provider history AND the records outside the snapshot (the
          committed daily ledger files, the dispatch reports, the Attio activity rows), clearing a
          quarantine only on positive evidence and leaving everything else as needs_human; and that
          only FUTURE work is regenerated, with today's day plans re-drawn from
          scratch and no snapshot slot replayed. Commit the rehearsal report under
          tools/linkedin/runs/ and write the measured restore time into PRD 3.7.
  files_allowed: ["tools/linkedin/deploy/", "tools/linkedin/runs/",
          "tools/linkedin/test_backup.py", "context/process/12-linkedin-engine-prd.md"]
  acceptance:
    - "cd <repo> && ./tools/linkedin/deploy/backup.sh --dry-run"
    - "cd <repo> && ./tools/linkedin/deploy/backup.sh --apply"
    - "cd <repo> && ./tools/linkedin/deploy/restore-rehearsal.sh --run --target <isolated deployment> --live <live deployment> --snapshot-id <snap-id> --by <human> --reconcile-key"
    - "cd <repo> && python3 -m tools.linkedin.test_backup"
    - "cd <repo> && python3 -m tools.linkedin.deploy.test_restore"
  note: wp-specs.json is the operative spec for this package and must be synced to match (outside this package's files; the orchestrator's job, not this unit's)
  constraints:
    - "Never the production deployment and never the dev deployment fine-ladybug-452: the rehearsal gets a deployment of its own and is deleted afterwards"
    - "No export is ever written inside the repo, and no export path is ever committed or printed"
    - "control:pause globally before the restore, and dryRun stays engaged until step 4 has run"
    - "A restore is a reconciliation, never a rollback: the reconciler is PRD 5.5's existing code path, never a one-off script"
    - "This package runs before PRD 9.5 stage 3, when Mahan's real seat joins; it does not gate stages 0 to 2"
    - "Until this package passes, a restored seat may be reconciled and may NOT resume sending: stage 1 contacts real prospects, so the recovery path is not something to discover in production (round two F7)"
    - "A quarantine is built from the enrollment and the calendar, never from the attempt rows a restore deleted, and it is cleared by evidence or by a human and never by a clock (round two F7)"
  apply_allowed: "an isolated throwaway deployment only"
  estimate_days: 1.5
```

### 10.2b WPU10b: the whole-loop dry day on LinkedIn, and what "on the right path" means before it

**Why this package exists.** Every wave up to WPU11 proves its own component in isolation: the
governor offline, the transport against a fixture, the sequence engine against a scenario suite,
the facade against a fake, the deploy script against a smoke slot. None of that proves the pieces
fit together the way `08-whole-loop-run.md` already proved for email on WP8's 25-account cohort.
WPU10b is that same exercise, one channel over: one dry run of the entire chain, on the pinned
cohort `tools/planner/runs/2026-09-15-cohort.txt`, with the LinkedIn rows already live in the
Campaigns tab and the planner's LinkedIn block carrying today's P (Podcast 8, Mentorship 7, Sales
0 live=FALSE, Content 15, summing to 30), driven by `daily-loop.js` exactly as
`09-agent-operator.md` describes the operator running a day. The engine runs on the dev
deployment fine-ladybug-452 with `control:dry_run` engaged, and its transport is pointed at
`FakeUnipile` through a narrowly guarded deployment flag rather than a vitest mock, because this
is the first time the chain runs against a real deployment end to end and the point is to prove
the wiring, not the offline logic a second time.

**The chain, stage by stage.** Planner picks and fills the cohort's accounts, routes the
LinkedIn-eligible picks to the li/ rows, the hook gate holds anyone whose hook is not yet
approved, dispatch calls the UnipileProvider facade, orders land in Convex as enrollments, the
governor draws the day's slots and runs its decisions, `send.run`'s `beginSend` refuses the actual
network write because dry_run is engaged, fake events (an accept, a reply, one checkpoint) are
injected through the real webhook route from fixture payloads signed with the deployment's own
webhook secret, detection and the reconciler pick them up on the next poll pass, the Attio mirror
runs in dry mode, E is computed from the governor's allow verdicts and read by the KPI step, which
reads the LinkedIn block precisely as it reads the email lanes today. The daily roll-up is written
under `tools/linkedin/runs/` and the funnel table is posted stage by stage in
`08-whole-loop-run.md`'s shape: accounts, filled, routed, ordered, governed slots, would-send,
fake accepts, fake replies, stops by reason. Every stage balances under the ledger law, and the
KPI step reads the LinkedIn block.

**What green means, precisely.** The bands come from the cohort's already-measured numbers: 25
accounts arrive and 25 pass; up to 100 of the bench's candidates fill, matching the WP8 baseline;
82 of the 100 route on email, unchanged, because the email block still runs beside the LinkedIn
block in a whole-loop run; of the 100 filled picks, 95 carry a linkedin URL and are
LinkedIn-routing-eligible; orders created are capped at today's LinkedIn P sum of 30, because
dispatch loads the queue and the governor, not dispatch, meters what actually goes out. Allowed
stop reasons: `govern:no_window_today`, `fill:channel_busy`, `fill:account_cap`,
`gate:hook_not_approved`, plus the pre-existing email-side reasons the WP8 baseline already named.
Forbidden, and each a hard stop for this package's own acceptance: any reason carrying an
api-error shape (`send:api_429`, `send:provider_429`, `send:checkpoint`, `send:rejected`,
`events:bad_signature`, or any code this run was not told to expect), any stage anywhere under
`tools/*/runs/` for that date where arrived does not equal passed plus stopped, and any evidence
of a real write, because dry mode never writes.

**What "on the right path" means at each earlier milestone.** This is the checklist the swarm
follows before WPU10b closes the loop, each one a different kind of evidence for a different kind
of risk:

- **Wave 1 (WPU1, WPU2, WPU3):** the governor's own week simulation and the schema's contract
  tests. No network exists yet; the evidence is that the pure decision function and the data model
  hold under a week of synthetic pressure with no human watching.
- **WPU3b:** live Unipile responses diffed against the fixtures wave 1 to 3 were built against.
  The evidence is that the inferred shapes and the provider's real shapes agree, before three more
  packages are written on top of them.
- **Wave 3 (WPU4 to WPU7):** the scenario suite for a late accept, a reply, a checkpoint, and a
  crash between send and record. The evidence is that the sequence engine and the detection path
  survive the failure modes a live seat will actually produce, still with no network involved.
- **Wave 4, proved by this dry day:** WPU10b is not wave 4's own build gate, since it runs after
  WPU11's deploy; it is wave 4's integration proof. The facade (WPU9) and the daily report
  (WPU10) were each tested against a fake in isolation; this dry day is the evidence that they
  compose correctly with the planner, dispatch, the governor and the webhook route, on a real
  deployment, with nothing simulated except the far end of the wire.
- **Wave 5 (WPU11):** the deployed dry slot balances, from `--smoke` and the two race probes. The
  evidence is that the deployment itself, its environment and its concurrency behave once real
  infrastructure is involved, independent of whether the whole loop has been run across it yet.
- **Stage 0 and stage 1 (PRD 9.5):** the live gates. Everything above is evidence gathered with no
  LinkedIn or Unipile call in it; stage 0 is the first controlled call against the real API, and
  stage 1 is the first real prospect. Nothing in WPU10b substitutes for either.

### 10.3 The fake Unipile fixture set

`tools/linkedin/fixtures/unipile/`, JSON, one file per case, loaded into tests with
`import.meta.glob` and installed as the stubbed `fetch`'s response table, so the whole suite runs
offline and each fixture is referenced by at least one named test (note 04 §10.2; note 03 §(d);
note 02 §(f)).

| Group | Fixtures |
|---|---|
| **Profile** | `profile_third_degree.json`, `profile_first_degree.json` (the accept confirmation), `profile_not_found_404.json` |
| **Invitation** | `invite_ok.json` (with `invitation_id`), `invite_ok_with_usage_90.json` (the quota signal), `invite_422_already_connected.json`, `invite_422_cannot_resend_yet.json`, `invite_422_limit_exceeded.json`, `invite_422_cannot_invite_attendee.json`, `invite_422_blocked_recipient.json`, `invite_400_too_many_characters.json`, `invite_504_timeout.json` |
| **Lists** | `invites_sent_page.json` (pending only), `invites_sent_after_accept.json` (five rows vanished), `relations_page.json`, `relations_page_unchanged.json`, `relations_429_provider.json` |
| **Messaging** | `start_chat_ok.json` (`chat_id` plus `message_id`), `send_message_ok.json`, `send_message_504.json`, `messages_page_inbound_reply.json`, `messages_page_our_invitation_echo.json` (`message_type: INVITATION`, must NOT read as a reply), `messages_page_human_sent.json` (`is_sender: true`, `message_id` not in our outbox) |
| **Rate limits** | `429_api_too_many_requests.json` (with `retry-after`), `429_provider_too_many_requests.json` (no retry hint), `500_internal.json` |
| **Account** | `account_running.json`, `account_disconnected.json`, `account_errored_proxy.json`, `account_locked.json`, `checkpoint_2fa.json`, `checkpoint_captcha.json`, `checkpoint_try_another_way.json` |
| **Webhooks** (`fixtures/unipile/webhooks/`) | `webhook_relation_new.json`, `webhook_message_new.json`, `webhook_account_status_errored.json`, `webhook_signed_body.json` with its matching `unipile-signature` header, and **`webhook_signed_body_reserialised.json`, which must fail verification** |

**Time is a parameter.** `now`, the window rows and the control flags are arguments to the
governor; nothing in `governor.ts` or `pacing.ts` calls `Date.now()`. A full simulated business
day runs in milliseconds, which is what lets the swarm test pacing, budget rollover and the weekly
cap without waiting. Where a Convex function must be exercised end to end, `vi.useFakeTimers()`
plus `t.finishAllScheduledFunctions(vi.runAllTimers)` drives the scheduled chain (note 08 §6.2,
§6.3).

**The three rehearsal levels an agent uses, in order** (PRD 3.10):

1. `npx vitest run --config tools/linkedin/vitest.config.ts`: fixtures, in-memory backend,
   `FakeUnipile`. Free, instant, offline.
2. `npx convex run tick:dryRunSlot` against the **dev** deployment with `dryRun` engaged: real
   schema, real enrollments, no network write, a real report with `applied: false`.
3. `./tools/linkedin/deploy/deploy.sh --dev --smoke`: the deployed code, dry run, ledger must
   balance.

**Only after all three does anything real get sent, and the first real run uses
`maxActionsPerTick = 1`.**

### 10.4 Stage 0: the controlled protocol experiments, and their budget

**This is stage 0 of §9.5's rollout table, and §9.5 is authoritative** (F13). The list below is
what stage 0 runs. It **graduates nothing**: its entire output is fixtures and answers to Q1 to
Q18, and no gate anywhere in this document waits on one of these tests passing.

**Four hard rules.**

1. **A throwaway account only, and every recipient is an account we own.** No real prospect
   receives anything in this stage.
2. **Every call is budgeted through the governor**, exactly as in production. The stage ceiling is
   **10 invitations, 10 messages and 30 profile fetches** across the 48 hours, plus the standard
   poll cadence. The previous draft's *"reads and profile fetches unrestricted"* is withdrawn.

   **The one exception, and it is WPU3b** (G15). WPU3b talks to Unipile **before the governor
   exists**: it is a standard-library Python probe that does not touch `convex/` at all, so its 2
   invitations, 2 messages, 1 withdrawal and 6 profile fetches are bounded by the probe's own hard
   counters and its allow-list of accounts we own, not by `decide()`. §9.5's rule that "every call in
   every stage is budgeted through the governor" was therefore not true as written. **What makes this
   safe is not the claim, it is the arithmetic**: 2 invitations is under half of ramp W1's 5 a day,
   and the probe's writes are folded into the seat's rolling 7-day window by the first invitations
   poll as `source: "human"` rows with no `actionKey`, exactly like a hand-sent invitation. So the
   seat's first governed week starts with two invitations of consumption already on the books, which
   is correct and visible rather than invisible. The throwaway carries `humanReserve: 0`, which is
   also correct: the reserve covers **unobservable** human use, and the probe's writes are observed.
3. **The deliberately error-provoking tests (10, 15) run here and nowhere else.** They exist to
   capture a real error shape into a fixture. A 422 or a duplicate produced by one of them is
   **data**; the same code arriving outside these tests ends the stage.
4. **Nothing here runs during the clean observation period** of stage 1 onward.

The list merges note 01's read-plus-one-connect set with the detection tests note 05 needs, and
note 02's two measurement questions.

| # | Test | What it settles | Source |
|---|---|---|---|
| 1 | Connect the seat via Hosted Auth. Record which checkpoint types actually appear versus what the docs describe, and time the whole flow against the 5-minute intent window | The real connect experience, and whether CAPTCHA is reachable at all | note 01 test 1 |
| 2 | `GET /api/v1/accounts/{id}` immediately after connect | Confirms the seat is up (`sources[].status: "OK"`) without waiting for a webhook | note 01 test 2 |
| 3 | Set the proxy country to `ae` explicitly and confirm the assigned proxy matches via the dashboard or an IP lookup | Whether pinning works, not just whether the field exists. Every seat egresses from the UAE (decisions.md 2026-09-17 18:35, batch 4) | note 01 test 3 |
| 4 | Read pending invitations and relations; confirm `total_count` is present and sensible | Whether the pending-count alarm has a number to read | note 01 test 4 |
| 5 | **Read the dashboard's Rate Limits page and record the actual per-method numbers** | Unipile publishes zero concrete numbers anywhere else. **This is the only way to know our real ceilings** | note 01 test 6, §4.5 |
| 6 | **Check whether `/api/v1/users/invite/sent` returns a `cursor` field** | The OpenAPI shows only `limit` and `account_id`. At 250 pending we would be blind to the overflow and not know it | note 02 §(g)6 |
| 7 | Attempt the SSI raw-data call | Whether the escape hatch actually works or is only present in the docs | note 01 test 5 |
| 8 | Send a **no-note** invitation to a second account we control. Accept it at a logged wall-clock time | **Starts the detection-lag measurement** on a controlled recipient, which is the only way to measure detection delay without the recipient's own response time inside it (§6.6, F12). The single most-cited missing number in the corpus | note 05 day 1; review F12 |
| 9 | Send a **note-carrying** invitation to a third controlled account. Accept it; separately have a recipient reply to the note **without** accepting | Whether `message.new` really fires immediately on accept, and reproduces Unipile's own documented trap | note 05 day 1 |
| 10 | Send the identical relation request twice in immediate succession with the same `user_id` | **Whether Unipile silently dedupes or actually sends two invitations.** No idempotency key is documented either way | note 05 day 2 |
| 11 | Point the webhook at `https://<deployment>.convex.site/unipile`, subscribe to `relation.new` and `message.new`, then return 500 for 60 seconds before recovering, timing the redelivery by wall clock | **Settles the contested ack budget and retry ladder with wall-clock evidence.** v1 has no delivery log to cross-check against (`/webhooks/conversations/` is v2-only), so this test own timing is the only evidence we get. **The Vercel hop is gone, so this now measures our own endpoint and nothing else** | note 04 §12; note 05 §3 |
| 12 | ~~Call the v1 and v2 relations endpoints for the same account and diff the fields~~ **Answered (run 2026-09-18-wpu3b-30):** `member_urn` is present on the v1 profile and v1 relation items; v2 is unreachable with our key (401), so no v2 diff is possible or needed | Settled: v1 confirmed, v2 moot | note 05 day 1; decisions.md 2026-09-18 13:43 |
| 13 | Have a human send a connection request manually from the LinkedIn app while the API is live on the same account | **Confirms the human-attribution join works**: the manual invite appears in the same list and our "not in our outbox" detection flags it | note 05 day 4; note 02 §(f.6) |
| 14 | Send a message from the API, reply from the other controlled account, check `is_sender`, `is_seen`, `is_delivered`, and the read receipt | Confirms the reply-detection fields behave as documented, end to end | note 05 day 4 |
| 15 | Attempt a send against a provider id that is not a 1st-degree relation. **Capture the actual status and error type** | Unipile documents no error type for this case. Pin the real one in a fixture | note 06 §7 test 7 |
| 16 | Log the throwaway account out of LinkedIn in a browser | Confirms `account.status.disconnected` fires, that the webhook and the polled status agree, and that our pause-on-disconnect fires before any further send | note 01 test 7; note 05 day 5 |
| 17 | Reconnect via Hosted Auth with `type: reconnect` | **Confirms the `account_id` is preserved.** A veto-level test | note 01 test 8 |
| 18 | **Can a `provider_id` be cached from the finder stage, or must it be re-resolved shortly before dispatch?** | If it can be cached, the invite becomes a one-call action and the profile-view budget stops being a constraint at all. **Halves the seat's action footprint** | note 02 §(g)5 |

**Run tests 8 and 9 once per named controlled recipient, spread across different times of day and at
least two days**, which is what produces the controlled accepts §6.6 gates the detection-lag
publication on. §11.2's Q1 said "three days" against this "two days" and now says two (S28).
**"Three times each" was removed by round two F10**: a controlled recipient supplies one *first*
accept per seat, a withdrawal locks re-invitation for three weeks, and a remove-and-re-invite is a
`controlled_repeat` that is reported separately and never counted as a first accept. So the number
the stage produces is the number of distinct controlled recipients it has, which is two today, and
that is what the gate names.

**Deliberately not in the 48 hours:** forcing a `429` by polling relations faster than 4 per hour
(note 05 day 2). That test can produce a disconnection warning by Unipile's own documentation, and
running it on the seat simultaneously carrying the detection-lag measurement would poison both.
**Run it on a second throwaway seat, or after the canary has finished, never inside a clean
observation period.** This is a divergence from note 05's own ordering and the reason is stated
here so nobody quietly re-adds it.

---

## 11 · Open decisions and open questions

### 11.1 Decisions for Luka

**Twelve of the fourteen are closed.** The grill of 2026-09-17 answered D1 to D10 in batches 1 and
2, batch 3 set the Unipile workspace, the canary shape, the timing and the alerting, batch 4 set
message storage, the human reserve and the proxy egress, and the 18:35 entry set the runtime and
the Python-to-Convex boundary. All of it is in `decisions.md` under those timestamps and is
already law in sections 2 to 10 of this file. In one line each, so nobody re-opens them:

| Was | Answer | Where it now lives |
|---|---|---|
| D1 paid LinkedIn on every seat | Yes, all three seats. Note campaigns may run anywhere; the canary tests both variants | §7.2 |
| D2 API version | **Superseded 2026-09-18 (was: v2, signed webhooks, scoped keys, `retry-after`).** We are a v1 tenant; v2 is a separate beta API our key cannot reach (401). v1 has no HMAC signature (a shared-secret header on ingress instead), no scoped keys (one v1 key, rotation list), and no observed `retry-after` header. Polling stays the source of truth regardless | §6, invariant I16; §15; decisions.md 2026-09-18 13:43 |
| D3 daily-driver connection method | Cookie method, proxy pinned to the human's country, one LinkedIn-visible session | §4.1 |
| D4 infinite login | Password plus 2FA secret on the **throwaway seat only**, never a daily driver | §4.1, WPU7 constraint |
| D5 reply handling | A reply stops the sequence, pings Slack, a human answers in LinkedIn. The engine never classifies sentiment | §5.6 rule 1, §9.4 |
| D6 a `Withdrawn` Attio outcome | No. It rides in `step_reached` | §8.1 |
| D7 `provider_event_id` on `linkedin_activities` | Yes, text, create-only, for exact event dedupe | §6.5 |
| D8 hook in the invitation note | Optional per campaign, carried as `note_requires_hook` in the sequence definition | §7.3, `enrollments.noteRequiresHook` |
| D9 note plus message 1 as one block | Luka re-cuts the four note campaigns so message 1 continues the note | §7.4 |
| D10 variants per slot | Two pre-approved variants per slot on sales and content | §7.4, WPU8 |
| Batch 3 canary | 5 a day week 1 on Mahan's throwaway, Mahan owns the seat, Luka gets the Slack ping and decides halts, ramp only above a 25% accept rate | §9.5 |
| Batch 3 timing | Recipient-local 09:00 to 17:00 weekdays, message 1 after a 10 to 90 minute randomised delay | §7.5 |
| Batch 4 message storage | Full threads in the engine store, 12-month TTL; the actions spine kept forever | §3.3 `messages`, `actionEvents` |
| Batch 4 human reserve | 8 of the 80 weekly invitations on a daily driver, none on the throwaway | §2.3, `seats.humanReserve` |
| Batch 4 egress | UAE for every seat, both humans being in the UAE | §4.2, `seats.proxyCountry` |
| 18:35 runtime | Convex, with the Python-to-Convex boundary in §3.2 | §3 entire |

**Settled since, without needing a decision.** Convex plan and region: Starter, US East. The dev
deployment `fine-ladybug-452` already exists at US East, and region is permanent per deployment,
so note 08's open question 11.4 is closed by the deployment that exists (note 08 §5.11, §10).

**Two decisions are still open, and neither blocks wave 1.**

| # | Decision | Why it matters | Recommendation | Source |
|---|---|---|---|---|
| **D11** | **Do the daily-driver seats run a narrower send window than the throwaway, to avoid firing while the human is live in the app?** | There is a plausible argument that concurrent human activity is a collision signal, and an equally plausible one that it is cover. **No evidence either way was found anywhere in the corpus** | **Do not guess. Instrument.** Batch 3 already fixed the method: run the same window on the canary, log the human's own activity through the hourly message and invitation polls, and decide at the week-6 gate with our own data. What is still open is only the answer | note 02 open question 7; decisions.md 2026-09-17 15:46 |
| **D12** | **Holidays: per-seat hand-maintained, or a shared calendar?** | No prior art has holidays at all. Two humans in the same country share this system, and a seat sending on its owner's public holiday is a small, free tell to remove | **Hand-maintained per seat now.** It is a dozen dates a year for two people, and `seats.holidayCalendarId` already carries it. Revisit at seat four | note 02 §(e.5), open question 8 |

### 11.2 Open technical questions only a trial settles

None of these can be closed from documentation. Each names the test that closes it and where it
sits. **Q1 to Q18 are Unipile and LinkedIn questions** and sit in the 48-hour list in section
10.4. **Q19 to Q22 are Convex platform questions** carried over from note 08 section 11; they sit
in WPU11, on the dev deployment, because `convex-test` runs entirely in memory and cannot answer
them and because waves 1 to 3 are offline by constraint.

| # | Question | Why it is open | How the trial settles it | Source |
|---|---|---|---|---|
| **Q1** | **What is the real detection lag, p50 and p95?** | v1 states an 8-hour ceiling with no observed p50 behind it. **The v2 guide silently drops the number while keeping the event.** Nobody in the public record has ever measured it | Tests 8 and 9, run once per named controlled recipient across different times of day and **at least two days**, for **one first accept per recipient, n and the recipient count printed**, then whatever the canary's own organic accepts add in their own block, **reported as observed counts with denominators printed and never as a promised sample size**. **"200 accepts across the canary" was removed by F12 and by S5; "6 controlled accepts" was removed by round two F10**, which found that two owned recipient accounts can supply two first accepts and not six. It remains the largest single unknown in the build | note 02 §(g)1; note 03 §(e)1; note 05 open question 1; note 07 open question 2; review F12 |
| **Q2** | **Which 422 type comes back when the weekly invitation ceiling is reached?** | The prior-art table reads `cannot_resend_yet` as the weekly signal; openclaw's production telemetry reads it as a per-target duplicate refusal and puts the quota on `errors/limit_exceeded`. **Unipile documents neither.** One halts a lead, the other halts a seat's week | Capture the first real 422 from a live seat and pin it in a fixture before either reading is trusted | note 03 §(a.3), open question 4 |
| **Q3** | **Does sending the same relation request twice produce two invitations, or does Unipile dedupe?** | No idempotency key or dedupe behaviour is documented on `createRelationRequest` in either version | Test 10: send it twice in immediate succession and look | note 05 open question 3 |
| **Q4** | **What is our v1 webhook ack budget and retry count?** | Unipile's own surfaces disagree even within v1: the v1 reference page says 30s/five retries; the reliability file's 5s/two-retries number and the marketing page's five-with-backoff number are both v2 (not ours). No pinned real delivery has timed a retry yet | Test 11: return 500 from a deliberately slow endpoint for 60 seconds and time the redelivery by wall clock. **A 20-minute experiment.** The design is correct under any reading because the poll is the source of truth, but the number decides how much headroom a first-party `.convex.site` route actually has | note 04 §3.5, §12; note 05 §3; note 08's "Ack window" paragraph (S17) |
| **Q5** | **Does the invite response's `usage` percentage actually populate for LinkedIn?** | Documented as firing at 50, 75, 90 and 95, but Unipile does not say which providers emit it. **If it does populate it is a first-party quota signal that beats every vendor-consensus number in the governor table** **Answer (run 2026-09-18-wpu3b-30): still open.** A real invite response is now pinned (fixture `invite_ok_with_note.json`) and it carries no `usage` field on this first send. One absence does not settle whether the field ever populates for LinkedIn -- more sends are needed, not a guess | Log it unconditionally from every send and look after 20 invitations | note 03 §(a) finding 1, open question 5 |
| **Q6** | **Can a `provider_id` be cached from the finder stage, or must it be re-resolved shortly before dispatch?** | Unipile's outreach guide says to resolve it *"shortly before dispatch, throughout the day"* precisely because the fetch is itself a metered, visible action | Test 18. **If it can be cached the invite becomes a one-call action and the profile-view budget stops being a constraint at all, halving the seat's action footprint** | note 02 open question 5 |
| **Q7** | **Is there a pagination cursor on `/users/invite/sent`?** | **Answer (run 2026-09-18-wpu3b-30): yes.** The real `GET /api/v1/users/invite/sent` response carries a `cursor` field (a string) -- see fixture `invitations_sent_page.json`. A steady-state pending count above the page limit will not go blind | Settled: confirmed live | note 02 open question 6 |
| **Q8** | **Is the weekly window rolling, or does it reset Monday 02:00 Pacific?** | **The two vendors who enforce disagree with each other.** HeyReach says fixed, lemlist says rolling, LinkedIn says nothing. We build rolling, which is safe under both, but if it is a Monday reset we leave roughly a day of throughput on the table every week | Twelve weeks of our own data, not a test. Compare the observed restriction and warning pattern against both models | note 02 open question 2; prior-art §(g)14; note 07 open question 6 |
| **Q9** | **How big is the human blind window really?** | Section 6.7 reserves 8 of 80 for invitations sent and accepted inside the same poll hour. **That reserve is a guess** | After four weeks of canary data, compare our high-water-mark count against a full manual audit of the LinkedIn UI's own sent-invitations view and size the real gap | note 02 open question 4 |
| **Q10** | **What are our actual per-method rate limits?** | Unipile describes the mechanism in full (three levels, rolling windows, header-driven backoff) and publishes **zero concrete numbers**, pointing instead at the dashboard **Answer (run 2026-09-18-wpu3b-30/32): still open.** None of the 25 real responses now pinned carried an `x-ratelimit-*` or `retry-after` header. Stays open until a header appears live or a human records the dashboard's own numbers | Test 5: read the dashboard's Rate Limits page and record them here | note 01 §4.5, test 6 |
| **Q11** | **What error fires when messaging a non-connection without InMail?** | Not found in Unipile's documentation in either version | Test 15, then pin the real status and type in a fixture | note 06 fact 19, open question 2 |
| **Q12** | **Is cookie-based auth genuinely invisible on LinkedIn's "Where you're signed in" page?** | Corroborated only by analogy to a different vendor with the same architecture. **Unipile never confirms it** | Check directly, and **only on a throwaway seat**, before the shared-seat pattern is used on a real profile. D3 depends on it | note 01 open question 2 |
| **Q13** | **Does a 429 forced by over-polling relations really produce a disconnection warning?** | Unipile says it *"may result in disconnection for some accounts"* and names non-randomised relation polling as a disconnection cause | **Deliberately not run in the canary's week 1** (see the note at the end of section 10.4). Run it on a second throwaway seat, or at the end of the canary, never on the seat carrying the lag measurement | note 05 day 2; this PRD's divergence |
| **Q14** | **Is `member_urn` present on v1?** | Moot on v2 -- our key gets 401 there, so v2 was never in scope to test **Answer (run 2026-09-18-wpu3b-30): yes.** `member_urn` is present on the real v1 profile response (`profile_recipient_a.json`) and on real v1 relation items (`relations_page.json`) | Settled: confirmed live | note 05 open question 2 |
| **Q15** | **Is there really no resend or replay for a missed webhook delivery?** | v1 has no delivery-log route at all (`GET /webhooks/conversations/` is v2-only, confirmed 404 on our DSN) and no resend endpoint was found in either version. **If one exists, section 6.3's recovery story changes materially** | Ask Unipile support once, during the trial. A one-line answer | note 05 open question 5; decisions.md 2026-09-18 13:43 |
| **Q16** | **Which HeyReach number is real, 200 actions a day or 40?** | **Both are live in HeyReach's own help centre today.** Our incumbent's published guidance is the benchmark our numbers get compared against internally, and right now it is not a benchmark | One support email. Worth sending regardless of the migration | note 02 open question 3 |
| **Q17** | **Is withdrawal a recovery lever, or only hygiene?** | Expandi's Director of Sales: *"We had clients get back from a throttled weekly limit inside two weeks just by clearing the backlog."* LinkedIn's own page says withdrawing does **not** lift an active restriction. Those can both be true and mean different things | Measure it if we ever hit a throttle. **Do not test it deliberately** | note 02 open question 9; note 07 §2.2 |
| **Q18** | **How many incidents actually trigger LinkedIn's permanent restriction?** | Not documented anywhere, including by LinkedIn. The repeated "three strikes" figure has no primary source | **Unanswerable, and deliberately so.** Our stop posture is stricter than waiting to find out: the second incident is already where LinkedIn's own word "repeated" starts to apply | note 07 open question 1 |
| **Q19** | **Does an insert-if-absent over an empty index range conflict under OCC, as true serializability implies?** | The day-plan draw and the webhook receipt insert both rely on it, and note 02 §(e.8) calls the plan draw the most important atomicity requirement after the reserve. `convex-test` does not simulate the OCC retry path, so no offline test can answer it | **WPU11, on the dev deployment `fine-ladybug-452`:** fire two `drawDay` mutations for the same seat-day inside one action with `Promise.all` and assert exactly one plan; then two `runSlot`s on one seat and assert exactly one `reserved` event. Repeat 50 times and commit the result under `tools/linkedin/runs/` | note 08 §1 closing note, §5.4, §6.5, open question 11.1 |
| **Q20** | **How late do `runAt` jobs actually fire on the S16 (Starter) class at our load?** | Scheduling precision is **not documented**; Convex staff say only "we try pretty hard to be on time, but there are no guarantees on which time window". It sets the tolerance in the minimum-gap check and tells us whether a slot can drift into the next slot's window. Only 8 scheduled jobs run at once on this class, which is the other half of the same question | **WPU11:** schedule 100 jobs across an hour on the dev deployment, read `scheduledTime` against actual start from the `_scheduled_functions` system table, and commit the distribution under `tools/linkedin/runs/` | note 08 §2.2, §2.3, open question 11.2 |
| **Q21** | **How long do `decisions` rows live?** | Invariant I2 says every decision is recorded; nothing says forever. At roughly 100 a day it is 36k documents a year, small but the fastest-growing table, and there is no native TTL so the answer is a number in our own sweep | **Proposal, shipped in WPU2: 90 days**, swept by the daily cron, with the daily report keeping the aggregate. Revisit if an incident ever needs a timeline older than a quarter | note 08 §5.5, open question 11.5 |
| **Q22** | **Can a Convex deploy key be scoped to "run these internal functions only", with no data read or write?** | It decides whether the Python facade stays a set of HTTP routes behind a shared secret (section 3.2) or becomes the `convex` package plus a scoped key. Today a deploy key is a full-access admin credential, which is why the facade exists | Read `docs.convex.dev/cli/deploy-key-types` in full and try `npx convex deployment token create` with a minimal scope on the dev deployment, during WPU11. **If it cannot be scoped, nothing changes and this closes permanently** | note 08 §6.12, §9.6, open question 11.3 |

**Addendum, 2026-09-18 — the WPU3b `real/` fixtures were quarantined, not collected.** A review found `tools/linkedin/fixtures/unipile/real/relations_page.json`, `relation_requests_sent_page.json` (both pages), `chats_list.json`, `webhook_conversations_404.json`, and `accounts_list_500.json` on disk with no backing `tools/linkedin/runs/*.json` report, every `_call` built against the empty-account-id placeholder (`GET /api/v1//chats`, never a resolved account id), and every `headers` block empty (`{}`) — none of it a real Unipile response. Root cause: `contract.py`'s seat gate only blocked WRITES when `read:accounts:1` failed to resolve the seat, not reads, and (per `tools/linkedin/CLAUDE.md`'s own "live contract facts") `/chats` does not validate `account_id` at all, so a read against the unresolved placeholder could reach Unipile for real and get pinned. Both the gate and the taxonomy differ's separate empty-page-as-evidence bug (Q7/Q14 both drew a false negative off `{"items": []}`) are now fixed and regression-locked (`tools/linkedin/probe/test_probe.py`, `tools/linkedin/probe/test_taxonomy.py`). The six tainted files were deleted rather than left as false evidence; Q5, Q7, Q10 and Q14 above are unaffected by the taint — their answers (now updated in this section to runs 30/32, the seat's first legitimate real-fixture pass) were never derived from the tainted files. **WPU3b's real-fixture evidence still does not exist.** It cannot be collected until Mahan's throwaway seat is connected (a calendar dependency, §10.1) AND the budget-seed conflict Q5 names is resolved (Luka's call, `allowlist.Budgets.from_runs` fail-closing `2026-09-18-wpu3b-part-a.json`'s full cap) — both open before this run.

### 11.3 What would make us stop, or switch

| Trigger | Response | Source |
|---|---|---|
| Any checkpoint on Mahan's **real** seat during weeks 4 to 8 | Full incident runbook, restart that seat's ramp at week 1. **Do not quietly ramp back** | note 07 §4 |
| Any checkpoint on **Luka's** seat during its read-only week | **Pause the whole migration off HeyReach.** With the handoff now sequential (§9.5 stage 5) and the old provider's **account disconnected** rather than merely paused (round two F8), Unipile is the only live session on that account as far as anything observable can establish, so the conclusion holds to that extent: it means the account itself, not the automation, is the sensitive one. **Under the previous parallel-connection plan it did not hold**, because two provider sessions were live at once and a checkpoint would have been evidence of the test rather than of the account (F13) | note 07 §4; review F13 |
| The canary cannot hold zero checkpoints at 5 a day for a week | Stop. The problem is not the pacing, and 80 a week is not reachable on this stack | note 07 §4 |
| A LinkedIn inbox UI becomes necessary for two senders | **Not a rewrite, and now not even a mirror.** A TanStack Start frontend reads the engine's own Convex deployment directly; the engine stays as it is | note 04 §11; decisions.md 2026-09-17 18:35 |
| This ever becomes a product for customers | The engine is already on the standard stack, so what changes is scope, tenancy and the safety model, not the runtime. **Nothing here is commercialised today** (§1.3) | note 04 §11; decisions.md 2026-09-17 13:58 |
| Unipile's v1 webhooks turn out worse than documented | **No change.** The 4-hour poll is the source of truth by design. It would justify moving only the *ingress* to a first-party endpoint | note 04 §11 |
| The serializability we are relying on is not what the docs claim | **No change to the recommendation**, but it is exactly why WPU11's two race probes (Q19) are mandatory rather than optional, and why the fence token stays even though the lease is gone | note 04 §11; note 08 §1 closing note |

---

## 12 · Review resolutions (2026-09-17)

The architect review of 2026-09-17 raised fifteen findings against this plan
(`context/process/review/linkedin-engine-review-findings-2026-09-17.json`). Every one was accepted
and every one is applied in the sections named below; the decision record is `decisions.md`,
entries 19:38 and 19:40. **This table is the index, not the content**: each row says what changed
and where, and the section itself carries the reasoning.

| F | Severity | What changed | Where | Packages |
|---|---|---|---|---|
| **F1** | blocker | Serializability protects the reservation transaction, not the network call after it. **Invariant I6 is rewritten around one `activeAttemptId` per seat**, set atomically with the outbox claim and cleared only by the conditional record of that same attempt; an expired or uncertain attempt **blocks the seat until reconciled** and no timeout releases it. Note 08 §9.1's fence check compared the event's own fence with the action's own argument, which detects nothing; the check is against the seat | §2.2 I6, §3.3 `seats`, §3.4 (the reserve row, the fence row, the write path, six steps since round two) | WPU2, WPU4, WPU5, WPU11 |
| **F2** | blocker | A send can start long after its reservation or be paused during its jitter, so **a conditional `beginSend` mutation after the jitter** re-checks attempt ownership, pause and dry run, seat health, fresh suppression, the stop rules and both time windows. And the mirror rule: **a pause blocks causing an effect, never recording one**, so `record`, the reconciler, the polls and the mirror repair always run | §3.4 (the write path), §3.9, §5.6 preamble | WPU2, WPU4, WPU7 |
| **F3** | blocker | Three absences over thirty minutes do not prove non-delivery. **No automatic retry of an ambiguous send**: it stays charged and goes to **`needs_human`**. Automatic retry only on a **closed, positively classified non-delivery list**. Late positive evidence is recorded against the original attempt and never restarts a cancelled sequence | §5.5 | WPU3, WPU3b, WPU4, WPU5 |
| **F4** | major | An unmatched outbound message can be **our own**, when the webhook beats `send.record` or a crash lands between them. Unmatched messages on a conversation with a pending or indeterminate attempt are **unresolved, not human**: follow-ups hold, reconciliation decides, attribution is classified only afterwards. Three named tests are mandatory | §6.7 | WPU4, WPU5, WPU6 |
| **F5** | blocker | Both humans are in the UAE, so the old 09:30 to 17:30 **seat-local** window left some US cohorts with no overlap at all. **The send window is now per-campaign configuration** (Luka, 19:40): defaults recipient-local 09:00 to 17:00 weekdays, seat-local sanity range 07:00 to 23:00, intersected per enrollment, empty intersection **held with a visible reason**, recipient timezone **stored on the enrollment order**, an unsendable row never blocking others, and a **feasibility check over the real target states** with the Dubai worked table | §2.3 (rule and subsection), §5.4, §7.5 (feasibility table), §3.3 `campaigns` | WPU1, WPU2, WPU4, WPU9 |
| **F6** | major | Hourly polling can be locally successful and still an hour stale. **Explicit freshness requirements per observation**, a refresh before a follow-up and a hold on a failed refresh, **cursors advanced only after durable processing**, a partial invitation snapshot read as **unknown rather than disappearance**, a daily deep walk behind the first-page rule, and the remaining seconds-wide race stated honestly | §2.2 I16, §6.2 (freshness table and cursor rules) | WPU2, WPU4, WPU5, WPU9 |
| **F7** | major | The old I1 promised no overshoot including invisible human activity, which the plan itself says is unobservable. **I1 is now "refuse a machine reservation when known consumption plus its cost exceeds the allowance"**, the human reserve is labelled a policy allowance against declared residual risk, **the midnight-rollover wording is gone** and a late-executing reservation is re-checked conservatively before its fetch | §2.2 I1, §2.3, §5.4, §6.7 | WPU1, WPU4, WPU5, WPU10 |
| **F8** | major | A lost HTTP response after a committed enrollment could roll Python back to `Never sent` while the engine holds a live order. **Definite rejection and unknown submission are now different answers**: unknown is held, retried on the same **deterministic `orderKey`** or resolved through `GET /orders/{orderKey}`, and **key reuse with different immutable content is a 409** | §3.2 (contract table), §10.2 WPU9 | WPU9 |
| **F9** | major | The five routes did not implement the Protocol. **A full method-to-endpoint contract table** covering campaign reads, activation, orders, cancellation and **suppression freshness**, a **minimal `campaigns` table**, and the rule that the facade credential can never release control or deploy | §3.2, §3.3 `campaigns` | WPU2, WPU4, WPU9 |
| **F10** | major | Weekly exports committed to git were both a recovery hazard and a retention one. **Backups move outside git** with bounded retention, and a restore is a **six-step reconciliation** with sending disabled, unresolved enrollments held and only future work regenerated, **rehearsed once on an isolated deployment** | §3.7, §3.4 (backup row), §9.6 | WPU10, WPU11 |
| **F11** | major | Scheduled mirrors and alerts are at-most-once like every other action. **Mirror completion is tracked per event id and retried idempotently in the existing sweep**, dedupe moves to `provider_event_id`, and the daily report gets **one external missing-heartbeat check** from Python | §3.8 | WPU8, WPU10 |
| **F12** | major | 20 accepts in 48 hours and 200 by week three are arithmetically impossible at a 5/8/12 ramp, and the old formula measured recipient response time. **Detection lag is measured on controlled recipients with logged acceptance times**, reported separately from invite-to-accept time, and **every sample gate becomes an observed count with its denominator printed** | §6.6, §9.5, §10.2 WPU12 | WPU5, WPU10, WPU12 |
| **F13** | major | §9.5 and §10.4 contradicted each other on messages, duplicates and error tests. **One authoritative rollout table**, with **stage 0 controlled protocol experiments separated from the clean observation period**, every call budgeted, no gate passed by provoking an error, and a **sequential provider handoff** for real seats with HeyReach kept for rollback | §9.5, §10.4, §11.3 | WPU3, WPU7, WPU12 |
| **F14** | minor | Spacing scheduled start times bounds neither execution duration nor webhook arrivals. **Cross-seat slot de-collision is removed for launch**; per-seat ownership, execution-time checks, bounded polling and lateness reporting are what actually hold | §3.6, §10.2 WPU1 | WPU1, WPU2, WPU11 |
| **F15** | major | The estimate was a coding allocation with live contract validation deferred to the end. **21.5 becomes a 22.0-day engineering budget**, explicitly not a forecast, with **WPU3b, a small budgeted contract-validation exercise on the throwaway seat, running before WPU4, WPU5 and WPU9**, sanitised responses pinned as fixtures, and a **re-estimate checkpoint after WPU3b** with no speculative buffer | §10.1, §10.2 WPU3b | WPU3b, and re-estimates for WPU4, WPU5, WPU9, WPU11, WPU12 |

**What this did to the waves.** WPU3b sits **alone in wave 2** because WPU4, WPU5 and WPU9 all
depend on it, so **WPU4 to WPU7 form wave 3**, WPU8 to WPU10 wave 4, WPU11 wave 5, WPU12 wave 6 and
WPU13 wave 7, the last gated on §9.5 stage 3 rather than on a wave finishing (S32).
`workflows/wave-linkedin-engine-1.js` carries WPU1 to WPU3 and
`workflows/wave-linkedin-engine-2.js` carries WPU3b on its own.

**One thing still waiting on a human.** WPU3b cannot start until Mahan has connected the throwaway
seat through Hosted Auth. That is a calendar dependency on the critical path, and it is named here
so it is planned rather than discovered.

---

## 13 · Second pass (2026-09-17)

A second reviewer read the v1.1 plan through three lenses in order: **consistency** (where two
sections disagree), **simplification for a two-seat canary** (what this build does not need yet),
and **gaps** (what neither the plan nor the first review covered). The findings file is
`context/process/review/linkedin-engine-second-pass-2026-09-17.md` and carries the reasoning; this
table is the index, and every row marked applied is already live in the section named.

**The headline.** The first review fixed what was wrong. This pass mostly fixed what was
**inconsistent after** those fixes, which is the normal cost of fifteen changes landing at once:
eight numbers, five decision citations and one invariant list were left saying the old thing in a
second place. Four findings are real holes rather than drift, and all four are in the same family:
**a rule with no mechanism.** The reconciler had no schedule, the withdrawal had no schedule, a
`needs_human` row had no human verb, and the state-to-IANA lookup the whole send window rests on
does not exist anywhere in this repo.

### 13.1 Consistency, applied

| S | Severity | Was | Now | Where |
|---|---|---|---|---|
| **S2** | major | "Twelve physical tables for ten logical", then thirteen named in the schema and in WPU2 | **Thirteen physical for eleven logical**, and the three merges that were examined and rejected are recorded. **Round two added `suppressions` and `orderTombstones`, making it fifteen for thirteen** (§14) | §3.3, §3.2, WPU2 |
| **S3** | major | "Three tables carry `expiresAt` and a `by_expires` index"; four did, and the index is `by_expiresAt` | **Six tables**, with `dayPlans` and `slots` given a 90-day expiry they never had, and an exhaustive list of what is kept for ever | §3.3 |
| **S4** | major | Success criterion C4 gated on "at least 200 accepts", the exact number F12 had just deleted as arithmetically impossible | **6 controlled accepts**, denominator printed | §1.4 |
| **S5** | major | Open question Q1 gated on "200 accepts across the canary", the same removed number in a second place | **6 controlled accepts**, then whatever the canary's own organic accepts add | §11.2 |
| **S6** | minor | P1 said "15 to 20/day", note 07's band, against §2.3's 13 to 16 and §9.5's 16 | **The governor's band**, with the note 07 divergence recorded | §1.4 |
| **S7** | **major** | Below 20% accept rate, §2.3 said halve the cap, §9.5 said freeze the ramp, §9.4's Slack text said hold the cap. Three behaviours, one trigger | **Freeze the ramp and halve the drawn cap**, the strictest reading, because account safety beats throughput. §2.3 binds | §2.3, §9.4, §9.5 |
| **S8** | minor | §4.7 alarmed on 400 pending against §2.3's 250 alarm and 350 stop | **250**, the last place the old pair survived | §4.7 |
| **S9** | **major** | §5.8 still prescribed "roll at local midnight", which F7 had removed from every other section | **No midnight at all**, a true rolling 24-hour sum | §5.8 |
| **S10** | major | §5.4's `due_at` pseudocode, the one executable-looking block in section 5, still read a single `seat.window_start` and `seat.window_end` that F5 deleted | Rewritten against the intersected window and the eight-day horizon | §5.4 |
| **S11** | major | Five decision citations pointed at the wrong number and called three closed decisions open: sentiment cited D6 (it is D5), the activity dedupe key cited D8 (it is D7), the `Withdrawn` outcome cited D7 (it is D6) | All five corrected and marked closed | §5.3, §6.5, §8.1 |
| **S12** | major | §7.4 specified "2 to 3" variants and called the count an open D9, while §11.1 and WPU8 said two and D10 | **Two**, D10, closed | §7.4 |
| **S13** | minor | "Stage `sequence` gains two" followed immediately by "Stage `sequence` is unchanged (eighteen codes)" | **Twenty-one**, with the eighteen listed so the count is checkable | §3.8 |
| **S14** | minor | "Twelve are note 02 §(e.9) verbatim", after F1 and F7 had rewritten I1, I6 and I10 | The three rewrites are named and this table binds | §2.2 |
| **S15** | major | I4 exempts three defer reasons from naming a time; `govern:window_unreadable`, added by F-fixes, can name no time and was not on the list | **Five**, with `govern:no_window_today` exempt only in the zero-usable-hours case | §2.2 |
| **S16** | minor | WPU6 registers "ten" 501 stubs, WPU9 replaces "five" | **Ten in both** | WPU6, WPU9 |
| **S17** | minor | The webhook ack budget cited note 08 §3.9, which is the Web Crypto fact | Cited to note 08's "Ack window" paragraph | §3.5, §11.2 Q4 |
| **S19** | major | §3.3 called the slot run's enrollment query "`.first()`" while §5.4 requires skipping ineligible rows | A **bounded `.take()`** with an in-code eligibility filter, and a fourth index on `enrollments` with the exception recorded | §3.3 |
| **S20** | major | §3.2's module table named a `reserve.ts` no package owns and omitted nine files packages do build | Complete, and the governor wrapper is named as `tick.ts` | §3.2 |
| **S21** | minor | §10.2's blocks and `wp-specs.json` already differ in wording with no rule about which binds | **`wp-specs.json` is operative; §10.2 is the readable summary** | §10 |
| **S22** | minor | 16 a day here, 15 a day in `11-linkedin-heyreach.md` §4, both live | The divergence is recorded and 16 binds | §2.3 |
| **S23** | **major** | §9.5 stage 2's gate needs ≥30 invitations over 125, while WPU12 forbade any real prospect receiving anything before week 4. Both could not be true | **Invitations to real prospects from stage 1, messages only from stage 3.** §9.5 is authoritative and WPU12's constraint was the one that was wrong | §9.5, WPU12 |
| **S25** | **major** | `runs` carried one `stage: v.string()` with one `arrived`, and could not represent a four-stage run or roll up into `build_report`'s list-shaped `stages` | A `stages` array, one entry per stage | §3.3 |
| **S26** | major | §2.3's all-types day cap has no index that can serve it, and `actionEvents` is at its three-index cap | **Seven bounded per-type reads, summed.** No fourth index | §3.3 |
| **S28** | trivial | Q1 said three days, §6.6 and §10.4 said two | Two | §11.2 |

### 13.2 Simplification for a two-seat canary

Every component and every table was asked the same three questions: does the canary need it, does a
simpler form hold the same safety property, and can it be deferred to a **named** later package
without leaving a hole. Most of the plan survived that, which is the right outcome for a document
whose whole subject is a safety governor. Five cuts held.

| S | Cut | What it buys | Why it is safe |
|---|---|---|---|
| **S31** | **The Slack alert repair sweep is removed.** An alert is one attempt, its outcome is recorded on the row, and the daily report prints every row that raised an alert with no `alertedAt` | One scheduled repair path, one completion-tracking key, one five-failure suppression rule | **The safety action is the halt, never the alert.** A seat that hits a checkpoint is already `halted` in the database and sending nothing before any Slack call is attempted. The property that mattered, nothing silently lost, is kept by the report |
| **S32** | **The restore rehearsal leaves WPU11 and becomes WPU13**, gated on §9.5 stage 3. The weekly export still starts at WPU11. **Round two kept the split and rejected the reasoning** (F7): stage 1 invites real prospects, so the rule that covers the gap is that a restored seat does not resume sending until WPU13 passes, and the budget moved from 23.0 to 25.5 (§14) | The budget goes from 22.0 to **23.0** days, which is the rehearsal finally being costed rather than hidden inside a one-day package alongside the deploy script, the environment push, the smoke run and two race probes | Backups exist from day one either way. What a restore protects during stages 0 to 2 is throwaway-seat canary data, whose loss costs a re-run. The rehearsal lands before Mahan's real seat and real prospect conversations exist |
| **S33** | **The withdrawal becomes an ordinary due step** rather than "its own weekly schedule" that no cron implemented | A missing job disappears instead of a fifth cron appearing | It is strictly *more* governed than before: a withdrawal now competes for a real slot, which is exactly what note 02 asked for when it charged withdrawals to the daily budget. The 5 to 10 a session cap and the oldest-first rule both fall out of the queue |
| **S34** | **`maxActionsPerTick` is pinned at 1** and `control` refuses any other value | A footgun that reads like a throughput dial | Two actions in one tick on one seat **is** the second write in flight I6 forbids. Turning it up would silently disable `activeAttemptId` |
| **S35** | **`connecting` and `needs_checkpoint` fold into `provisioning` plus a `connectPhase` field** | Two states that had nowhere to live now have a home without a seventh member on either union | The state count stays at six on both axes and the transition table WPU7 implements becomes storable |
| **S30** | **`GET /status` is removed** from the facade and **`PUT /campaigns/{campaignId}` is added** | The route list finally matches what Python actually calls | `GET /status` duplicated `npx convex run control:status`, which §3.8 already names as the operator surface. The campaign write route was missing outright: §3.3 calls `campaigns` a mirror of the Campaigns tab and nothing wrote it |

**S36 · what was examined and deliberately not cut.** The eleven logical tables do not merge: `decisions`
into `runs` fails because a poll run fans out one decision per seat per poll type;
`observedInvitations` into `actionEvents` fails because one is a costed append-only spine and the
other an upsert whose `firstSeenAt` is never touched (I11); `slots` into `dayPlans` fails because
every cancellation would rewrite the plan document. The four crons are the right four. The six
governor lifecycle states each carry a distinct rule, and `ramping` versus `active` is load-bearing
because the accept-rate floor exempts a ramping seat. The reason vocabulary is sixty-odd codes and
that is the price of a closed list under the ledger law; the mirror test already stops it drifting.
**The one thing that genuinely could have been deferred, the whole planner-facing facade, could not
be, because S23 established that real prospects are invited from stage 1.**

### 13.3 Gaps neither the plan nor the first review covered

| G | Severity | The gap | What was applied |
|---|---|---|---|
| **G1** | **blocker** | **The state-to-IANA lookup the entire send window rests on does not exist anywhere in this repo**, has no owner file, no rule for the fifteen states that span two zones, and no answer for the very common case of a company with no enriched location | `tools/linkedin/timezones.py` as source with `convex/timezones.ts` as a tested mirror, both WPU1's. **Westernmost zone for a split state** (the conservative direction: it starts the window later, never before the recipient's own opens), `America/Phoenix` for Arizona, and `America/Los_Angeles` as a **flagged, counted default** for a missing state, which at a Dubai seat is provably inside every continental-US recipient's own 09:00 to 17:00 window. Non-US is still refused |
| **G2** | major | The high-water mark handles an invitation **disappearing**, but a human **withdrawing** one by hand is indistinguishable from an accept and silently deflates the seat's accept rate, which can trip the 20% freeze or the 15% halt on a seat behaving perfectly | The budget denominator keeps every row; the accept-rate denominator dropped a row on positive withdrawal evidence; the daily report prints the `resolution: unknown` count per seat. **The middle clause was reversed by round two F6** and §6.7 now binds: a withdrawn invitation was still sent and still not accepted, so removing it lets a backlog cleanup lift the rate through a safety gate. Withdrawals stay in the denominator and are reported on their own line (§14) |
| **G3** | major | The canary runs Hosted Auth, which has **no automatic reconnect at all** (note 01 §1.6's hourly retry is the cookie path), and nothing in the plan said who is paged or what a night-time disconnect costs | Stated plainly: a night disconnect is a seat down until morning, and that is acceptable because a disconnected seat sends nothing. **Mahan pages, Luka escalates at 24 hours.** The real cost is the **5-day dormancy reset**, so the report prints days since last write per seat and Slack fires again at day 3 |
| **G4** | minor | Attio's rate limits and the mirror's retry posture were unstated | 100 reads and 25 writes a second, against ~75 mirror writes a day, so the limit cannot bind. **The mirror never retries inline**: a 429 or 5xx leaves `mirroredAt` unset and the reconciler picks it up, because an inline backoff would hold one of the eight concurrent scheduled slots |
| **G5** | major | `note_requires_hook` (D8) existed in three places that disagreed, was cited to note 03 §(c.1) which never mentions it, and was **absent from the sequence definition format and from the order contract** | Added to §5.1's format as `request.requires_hook`, to `campaigns` where the campaign-level decision belongs, to the order, and to `enrollments`. The gate **excludes at pre-flight, before enrollment**, never holds at send time |
| **G6** | **major** | Lead deduplication lived entirely in the planner, and the engine was told never to create an unauthorised enrollment with no way to check. A planner run and an order post are separated by a hop, a retry and possibly a crash | `POST /orders` **refuses at acceptance time inside Convex** on `by_personId_and_state`. The honest limit is recorded too: the engine cannot see the email lane at all, so the one-channel-per-person rule is enforced by Python at fill time **and** re-checked at `beginSend` through an extended suppression payload |
| **G7** | minor | Copy is rendered once at enrollment and message 3 can fire ten business days later against a changed company name | Stated as a deliberate choice, with the reason: `bodyHash` and `orderKey` both depend on frozen copy, and a copy change is a new campaign rather than an in-place edit |
| **G8** | minor | The TTL rules named four tables, the prose said three, and `dayPlans`, `slots` and `enrollments` had no rule at all | Both lists are now exhaustive, and `dayPlans` and `slots` expire at 90 days as pure scheduling residue |
| **G9** | **major** | **The reconciler had no schedule.** §3.6 declares four crons and none runs it, §5.5 says it runs "on start-up" and Convex has no start-up, and §3.8's mirror repair said "the existing sweep" which was ambiguous between WPU2's TTL deleter and WPU5's reconciler | The reconciler runs on the **30-minute poll pass**, after the polls, and the mirror repair is the reconciler's, not `sweep.ts`'s |
| **G10** | major | `t.finishAllScheduledFunctions(vi.runAllTimers)` drains the chain at one instant, so `beginSend` runs at its reserve's own `now` and **the late-execution re-check that is the whole of F2 can never fail in a test** | Every write-path mutation reads `Date.now()` once and passes it down, and WPU4 carries a named test that advances the clock twenty minutes between the reserve and `beginSend`, crosses the window close, and asserts `send:begin_refused` |
| **G11** | major | The ledger law is per **run** and this engine never finishes. A day of balanced slot runs does not answer whether every row that should have moved did | The daily report is specified in two halves: the law restated per stage per day, plus nine continuity lines a run-based ledger cannot carry, including **a row that was never picked up is neither passed nor stopped: it did not arrive** |
| **G12** | **blocker** | I6 says an uncertain attempt blocks the seat until a human resolves it and §5.5 parks rows in `needs_human`. **Neither had a verb.** A seat could enter a state only a human can leave, with no door | A seven-step runbook and **two new human-only control verbs**, `control:resolveAttempt` and `control:resolveEnrollment`, both recorded, neither reachable from application code |
| **G13** | major | The production **deploy key**, a full-access admin credential that can read every message body and push code, was specified to live in the `.env` the swarm reads, while WPU11's own constraint forbade it. And `ENGINE_FACADE_KEY` rotation was specified as a hot swap that 401s every in-flight order | The prod deploy key lives in Luka's shell or CI only; packages use `npx convex dev --once`. **Facade rotation is `control:pause`, set both sides, resume**, which for two seats beats teaching the router to hold two keys |
| **G14** | **major** | `GET /suppression` was specified as the engine fetching fresh Attio data inside `beginSend`. **`beginSend` is a mutation and a Convex mutation cannot make a network call.** The route was also defined in §3.2 as Python asking the engine and in §6.2 as the engine asking Attio | **Direction reversed: `POST /suppression` is a push from Python**, stored with its `asOf`. `beginSend` reads the stored `asOf` and fails closed when it is older than the §6.2 budget. The payload also carries the person's open email-channel window (G6). **Round two kept the direction and added the liveness path it was missing** (F1): a push-only interface goes stale during an ordinary quiet hour, so the send *action*, which may `fetch`, refreshes the one person it is about to write to immediately before `beginSend` (§3.4 step 3, §14) |
| **G15** | minor | §9.5 asserts "every call in every stage is budgeted through the governor", and **WPU3b talks to Unipile before the governor exists** | Stated as the one exception, with the arithmetic that makes it safe: 2 invitations is under half of ramp W1's daily cap, and the probe's writes are folded in by the first invitations poll as `source: "human"` |

### 13.4 Open for Luka

Two decisions carry over unchanged (**D11** narrower daily-driver window, **D12** holiday calendar,
both §11.1) and neither blocks wave 1. **Three were new in this pass, and Luka closed two of them on
2026-09-17 at 21:25**: **D14 stands as decided**, full message threads kept 12 months, and **D15 is
answered**, stage 1 of the canary picks real prospects through the planner, which is what the
recommendation asked for and what §9.5 and §5.7 are already written against. **D13 is still open**
and is restated below in plain terms. None of the three blocks wave 1.

| # | Decision | The trade, in one sentence | Recommendation |
|---|---|---|---|
| **D13** | **STILL OPEN. Does the canary run the content lane, and therefore the copy-variant machinery, from stage 1?** In plain terms: three of our LinkedIn lanes are podcast, mentorship and content. The first two write a different first line for every person, so they are varied by construction. The content lane sends the same words to everyone except the name and the company. The question is whether the canary tests that third lane now, or leaves it out and tests it later | Podcast and mentorship vary by `{{outreach_hook}}` and need nothing (§7.4), so dropping the content lane from stages 1 to 3 takes WPU8's variant parser off the critical path, at the cost of the canary not exercising the one lane whose copy is byte-identical across recipients | **Run all three.** The variation hazard is the one §7.4 calls real-but-unproven, and a canary that never tests it has not tested it |
| **D14** | **CLOSED 2026-09-17 21:25: yes, 12 months, as batch 4 decided.** The question and the trade are kept here so the reasoning is not lost | Batch 4 settled this and it is Luka's to reopen: nothing in the design *reads* an old message (§1.3 has no inbox UI and the humans reply in LinkedIn), the freshness rules need days not months, and §9.6 already flags message bodies as the retention liability that forced backups out of git | **Ask.** A 90-day retention would serve every reader this design has and shrink the liability by three quarters, but the decision was made deliberately and a reviewer should not quietly undo it |
| **D15** | **CLOSED 2026-09-17 21:25: the planner picks stage 1.** The question and the trade are kept here so the reasoning is not lost | Hand-picking 25 people defers WPU8 and WPU9, 3.5 days and the whole facade interface, until after the first real LinkedIn action, so the account-safety evidence arrives sooner; running the planner proves the whole chain before volume grows | **Run the planner.** S23 established that real prospects are invited from stage 1 either way, and a hand-picked week proves the governor while leaving the exclusivity rules, the suppression push and the order contract untested at the exact moment they start to matter |

**One posture this pass changed without asking, and it should be seen.** A recipient whose company
has no US state used to be a pre-flight refusal. It is now a flagged, counted default to
`America/Los_Angeles` (G1), because that window is provably inside every continental-US recipient's
own hours and the refusal would have silently dropped every lead whose company Attio has not
enriched. It is one line to reverse if Luka prefers the refusal.

---

## 14 · Round two resolutions (2026-09-17)

A second external reviewer read the v1.2 bundle and raised ten findings
(`context/process/review/linkedin-engine-review-round-2-findings-2026-09-17.json`). **The verdict was
keep the architecture**: Convex, Python, one deployment, the headless shape and the governor all
stand, and what remained were contract and recovery gaps. **All ten are applied as proposed**, and
none of them contradicted a settled decision or an invariant, so this section carries no compatible
variant and no refusal. The reviewer's three biggest are F1, F6 and F7, and each one is a case where
the plan was correct about the direction and wrong about the mechanism.

| F | Severity | What changed | Sections | Packages |
|---|---|---|---|---|
| **F1** | major | **Suppression gets a liveness path, not just a direction.** The push stays, and the **send action refreshes the one person it is about to contact, from Attio, immediately before `beginSend`** (§3.4 step 3), because an action may `fetch` and a mutation may not. A push-only interface went stale during an ordinary quiet hour, not only during a Python outage. Suppression becomes an **explicit per-person `clear` or `suppressed` verdict with an `observedAt`** in its own table, so "checked and clear" and "never checked" are different answers; an older `observedAt` is **rejected, not applied**; a locally observed stop word is a `localHold` that survives any later clear until `control:releaseSuppression`; and a failed refresh **holds the row** | §2.2 I16, §3.2 (the module table and the `POST /suppression` row), §3.3 (`suppressions`), §3.4 (the write path, now six steps), §5.6 preamble, §6.2 | WPU2, WPU4, WPU5, WPU7, WPU9 |
| **F2** | blocker | **Every field the revised contracts need is now declared, not implied.** §3.3 gains the attempt bookkeeping and the four freshness clocks on `seats`, `reservedAt`/`chargeAt`/`chargeBasis`/`resolvedAt` on `actionEvents`, the recipient timezone with `recipientTzSource`, `orderImmutableHash` and the quarantine and attribution fields on `enrollments`, the disposition, retry and history fields on `outbox`, the resolution and cohort fields on `observedInvitations`, `unresolved` on `messages`, and the two new tables. A new subsection **checks the `POST /orders` payload and every `beginSend` input field by field against that schema**. And the superseded `GET /suppression` and missing-state-refusal clauses are **removed from the operative WPU9 spec** rather than corrected by appendix | §3.3 (every table plus the payload check), §10.2 WPU2 and WPU9 | WPU2, WPU4, WPU5, WPU9 |
| **F3** | major | **Delivery certainty and disposition are two fields, and the retry list is two rows long.** Knowing a request did not deliver is not permission to send it again: `blocked_recipient`, `invalid_message`, `already_connected` and `limit_exceeded` were on a retry list while §5.6 required termination, a campaign halt, a transition and a quota stop for those same four. Every error now carries `delivered` and one `disposition` of terminate, terminate_step, halt_campaign, halt_seat, transition, defer, retry_once or needs_human. **Only two classifications retry**, both of them "the network write never happened". The released-to-claimed transition is defined: a new `attemptId`, `attemptHistory` appended, `retriesUsed` incremented, `outbox:retry_armed` stamped, a second retry refused, prior evidence retained | §5.5, §5.6, §3.8 (the vocabulary), §10.2 WPU3 and WPU4 | WPU3, WPU4 |
| **F4** | major | **The budget timestamp is no longer the reservation instant.** `reservedAt` is audit; `chargeAt` is the budget, starting at `reservedAt`, re-anchored **forward** at `beginSend` and again at `record` to the trusted send time, and never backwards. **An unresolved row never ages out of a window at all.** Spacing and `lastWriteAt` read the previous action's **completion**, never its reservation. The 20-minute delayed-send case of §3.10 is the named test | §2.2 I1, §2.3 (the gap row), §3.3 (`actionEvents`, `seats.lastReserveAt`), §5.4 (two rows), §3.8 | WPU1, WPU2, WPU4, WPU5, WPU10 |
| **F5** | major | **A 404 on the order lookup means not present yet, never never-accepted.** The original `POST` can still be committing while the lookup runs, so an absence read does not stop a create that commits a second later. The submission stays **held** and is resolved by retrying the same immutable order under the same key. Abandoning one writes a **cancellation tombstone** that `orders.create` reads in the same transaction it would insert the enrollment, **including when no enrollment exists yet** | §3.2 (the lookup and cancel rows, the `orderKey` rules), §3.3 (`orderTombstones`), §3.8, §10.2 WPU9 | WPU2, WPU9 |
| **F6** | major | **Withdrawn invitations stay in the acceptance denominator.** The second pass removed them, and that lets a backlog cleanup raise the reported rate with no extra acceptance: thirty of a hundred becomes thirty of thirty if the other seventy are withdrawn, which can open the 25% ramp gate and lift the 15% halt. Every sent invitation stays in the cohort; the numerator is positive accept evidence only; **the sole exclusion is a fixed 7-day maturity rule that knows nothing about withdrawal**; withdrawals are printed on their own line | §2.3 (the accept-rate row), §6.7, §3.3 (`observedInvitations`), §3.8, §13.3 G2 | WPU1, WPU5, WPU10 |
| **F7** | major | **A restore quarantines what it cannot prove, including steps whose records disappeared.** The ordinary reconciler starts from recorded attempts and a restore deletes exactly those, so holding unresolved outbox rows misses every delivery whose row no longer exists. The procedure becomes eight steps: an **isolated deployment with outbound access disabled**, the pause **re-applied by hand** because `control` is in the same backup, a check on **set attempt lanes** and not only open slots, a **quarantine built from the enrollment and the calendar**, reconciliation against provider history **and the records that survive a snapshot**, no resumption of unresolved work, and a rehearsal. And because stage 1 contacts real prospects, **a restored seat does not resume sending until WPU13 passes** | §3.7 (the restore procedure), §3.4 (the backup row), §9.5 (rule 4), §3.8, §10.2 WPU11 and WPU13 | WPU5, WPU11, WPU12, WPU13 |
| **F8** | major | **The handoff disconnects the account, not just the campaigns.** Pausing campaign execution is not evidence that the vendor released its authenticated session, so the one-live-session claim was unproven. Stage 5 now pauses the campaigns, **disconnects the LinkedIn account from HeyReach**, has Luka end stray sessions from LinkedIn's own "Where you're signed in" page and **record whether the vendor's session appeared there at all**, and only then connects Unipile. Rollback is sequential in the other direction. If session termination cannot be established, **the run report records the limitation rather than the plan claiming the invariant** | §9.5 stage 5 and its three-rules list, §11.3, §10.2 WPU7 and WPU12 | WPU7, WPU12 |
| **F9** | major | **The human exit from an uncertain attempt is complete.** The cannot-tell branch used `resolveEnrollment`, which is the one lane-clearing operation it is not, so the branch written to abandon an attempt left the seat blocked on it. **`control:abandonAttempt`** bumps the fence so the old invocation cannot issue another request, ends the enrollment, keeps the charge, sets a permanent `noRetry`, then releases the lane conditionally. And **recording a fact is separated from owning the lane**: a `record` from a retired attempt may write the outcome, the external id and the re-anchored charge, and may never clear the lane, advance the enrollment or schedule anything | §3.4 (step 6 and the record row), §5.5 (the runbook and the verb table), §3.8, §10.2 WPU7 | WPU4, WPU5, WPU7 |
| **F10** | major | **The detection-lag gate is the cohort that exists.** F12 fixed the invitation arithmetic and left the recipient supply alone: a controlled recipient supplies **one first accept per seat**, two owned accounts cannot supply six, a withdrawal locks re-invitation for three weeks, and a remove-and-re-invite is a `controlled_repeat` that is reported separately and never counted as a first accept. The gate becomes **one first accept per named controlled recipient, n and the distinct-recipient count printed, floor of 2**, the named cohort is declared before stage 0 opens, and broader latency evidence accumulates during the canary instead of blocking it | §1.4 C4, §6.6, §9.5 stages 0 and 1, §10.4, §11.2 Q1, §10.2 WPU3b and WPU12 | WPU3b, WPU12 |

**What this did to the shape of the plan.** Nothing moved between packages and no wave was re-cut.
Two tables were added, `suppressions` and `orderTombstones`, taking the schema to fifteen physical
for thirteen logical. The write path went from five steps to six. Four reason codes were added,
`outbox:retry_armed`, `sequence:order_cancelled`, `sequence:abandoned_uncertain` and
`sequence:restore_quarantine`, and `reasons.py` still gets them first. One human verb was added,
`control:abandonAttempt`, and one more for suppression, `control:releaseSuppression`. **The
engineering budget went from 23.0 to 25.5 days**, half a day each on WPU2, WPU4, WPU5, WPU7 and
WPU13, and §10.1 says which half-day is which.

**And wave 1 starts selectively, in the order the reviewer allowed** (`decisions.md`, 2026-09-17
21:36): **WPU3** now, because the transport depends on none of the contested contracts; **WPU2**
once §3.3's missing fields are written, which this version does; **WPU1** last of the three, because
the acceptance-rate cohort and the delayed-send accounting are what round two changed underneath it.
§10.1 carries the same order.

---

## 15 · Unipile v1 wire contract (2026-09-18)

**What changed.** Every route, path, parameter and response-field reference in this PRD assumed
Unipile **v2** (`https://api.unipile.com/v2/{account_id}/...`, HMAC-signed webhooks, scoped keys).
Live probes against our own tenant (WPU3b, runs 30 and 32) proved that assumption wrong: our key
gets `401 api/invalid_credentials` on v2, and every v2-shaped route glued onto our v1 base 404s.
We are, and always were, a **Unipile v1 tenant** — base `UNIPILE_DSN + /api/v1`, header
`X-API-KEY`, `account_id` as a query param on GET/DELETE and a body field on POST, never a path
segment. Sections 2 through 11 above have been rewritten against v1's real routes and the 25
sanitised fixtures in `tools/linkedin/fixtures/unipile/real/`.

**Why it was wrong, and why it does not change the design.** The earlier drafts inferred v2 from
Unipile's own docs, which present v2 as the current version without stating plainly that it is a
separate, beta, differently-organised API. Nothing about the *safety model* moves: v1 lacks a
webhook signature, a `retry-after` header and a scoped key, and the design already treated the
webhook as an accelerator and polling as the source of truth (invariant I16), so those gaps are
covered by design already in place rather than by a new mechanism. What v1 does add is one
concrete amendment: ingress verifies a shared-secret header we set at webhook registration,
constant-time, in place of an HMAC signature.

**What WPU3c re-cuts.** WPU3 and its probe (`tools/linkedin/probe/http.py`) already moved to v1.
WPU3c is the follow-up package that re-cuts `convex/unipile.ts`, `fakeUnipile.ts` and the fixture
set the transport tests run against onto these same v1 shapes, before WPU4 and WPU5 build
anything on top of it (decisions.md 2026-09-18 13:43, 14:23). **Field names in code follow the
renamed-field header of `tools/linkedin/convex/unipile.ts` (WPU3c).**

**Full record:** `context/process/decisions.md`, the entries stamped 2026-09-18 13:43 ("Wire
contract is Unipile v1") and 14:23 ("WPU3c design questions, answered").

---

## Sources

The seven component notes under `context/research/linkedin-engine/`
(`01-seat-session-and-checkpoints.md`, `02-governor-and-pacing.md`,
`03-sequence-engine-and-state.md`, `04-runtime-and-storage.md`,
`05-accept-and-reply-detection.md`, `06-messaging-and-copy.md`,
`07-safety-ops-crm-and-rollout.md`, `08-convex-runtime.md`), plus
`context/research/unipile-prior-art-2026-09-17.md`,
`context/research/unipile-reliability-2026-09-17.md`,
`context/process/decisions.md` (2026-09-17 entries),
`context/process/11-linkedin-heyreach.md`,
`context/process/09-agent-operator.md`,
`context/process/01-crm-schema.md`,
`context/strategy/linkedin-sequences-2026-09-16.md`,
`tools/CLAUDE.md`, `tools/ingest/CLAUDE.md`, `tools/linkedin/CLAUDE.md`,
`tools/linkedin/convex/_generated/ai/guidelines.md`, `convex.json`, `tools/ingest/provider.py`,
`tools/planner/fill.py`, `tools/planner/models.py`, and
`context/process/wp-specs.json` for the work-package shape.

Borrowed prior art and its licences (note 02 §(b)): `CassiaResearch/openclaw-unipile` (MIT,
Copyright 2026 Cassia Research) and `Othmane-Khadri/YALC-the-GTM-operating-system` (MIT,
Copyright 2025-2026 Othmane Khadri) may be ported verbatim carrying only the copyright notice;
`mvanhorn/printing-press-library` is Apache-2.0 with a NOTICE file, and we are taking its
counting model as an idea rather than its code, so nothing attaches. InstaPy is GPL-3.0, so its
`stochastic_flow` and `sleepyhead` ideas are borrowed as design, never as code. **Attribute all
four in module comments anyway**, so the next person to read our pacer can find the prior art.
