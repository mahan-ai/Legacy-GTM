# 12 · The LinkedIn engine on Unipile (PRD)

**Status:** design, nothing built. **Scope:** internal only, Nairon's own seats, for Luka's
network building. Nothing here is commercialised (`decisions.md`, 2026-09-17 13:58).
**Provider today:** HeyReach stays in production until the canary passes (same entry).
**Component research:** `context/research/linkedin-engine/01` to `07`, plus
`context/research/unipile-prior-art-2026-09-17.md` and `unipile-reliability-2026-09-17.md`.
**Integration contract:** unchanged from `11-linkedin-heyreach.md`. Only the provider changes.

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

Build our own sequencer on Unipile's primitives, as a headless Python service that presents
itself to the existing pipeline through a `UnipileProvider` facade satisfying the
`SendingProvider` Protocol (`tools/ingest/provider.py`). First seat is Mahan's throwaway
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
| **No Convex, no container, no second runtime** | The ledger law, the Attio client and the reason vocabulary are load-bearing Python already; this engine is the missing half of an existing Python pipeline | note 04 §6 |

### 1.4 Success criteria

**Canary (Mahan's throwaway seat), the first four weeks.**

| # | Criterion | Threshold | Source |
|---|---|---|---|
| C1 | Zero checkpoints of any of the five types across the whole canary | 0 | note 07 §4 week 1 and weeks 2 to 3 |
| C2 | Zero LinkedIn restriction notices, zero `is_locked`, zero automation-suspension banners | 0 | note 01 §3.3; note 07 §4 |
| C3 | Accept-detection loss measured, not assumed: the share of accepts found only by poll and never by webhook | measured and published; alarm over 5% delivery loss | note 07 §4 week 1; note 05 §5.5 |
| C4 | `relation.new` lag p50 and p95 measured over at least 200 accepts | published; nobody in the public record has ever measured it | note 03 §(e)1; note 05 §6 test day 1 to 7 |
| C5 | Rolling 30-day accept rate | at or above 25% to advance the ramp, stop at 20% | prior-art §(e) accept-rate row; note 07 §4 |
| C6 | Exactly one LinkedIn artefact per intended action: no double invitation, no double message, across a deliberate crash test and a deliberate timeout | 0 duplicates | note 03 §(c.5); note 04 §3.3 |
| C7 | Every tick's ledger balances (`arrived = passed + stopped`) and the daily report is committed | 100% of ticks | `tools/CLAUDE.md`; note 04 §3.8 |

**Production (Luka's and Mahan's real seats).**

| # | Criterion | Threshold | Source |
|---|---|---|---|
| P1 | Mahan's real seat holds the steady band 15 to 20/day with accept rate at or above 25% and zero checkpoints | 2 consecutive weeks | note 07 §4 week 6 to 8 |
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
it was trying to do. Twelve are note 02 §(e.9) verbatim; the last four come from the other
notes and are marked.

| # | Invariant | Source |
|---|---|---|
| I1 | **No overshoot.** For every seat, action type and instant, the sum of `cost` over action rows with outcome in `reserved`/`sent`/`indeterminate` in the trailing 7 days never exceeds `week_max`, and in the trailing 24 hours never exceeds the day's drawn cap. **Including rows with `source='human'` and `source='penalty'`** | note 02 §(e.9)1 |
| I2 | **Every decision is recorded.** `count(decision rows) == count(calls to decide())`. No path returns without writing one | note 02 §(e.9)2 |
| I3 | **The ledger balances.** For every run, at the `govern` stage, `arrived == passed + stopped`, every stop carrying a code from the closed list | note 02 §(e.9)3; `tools/CLAUDE.md` |
| I4 | **A defer always names a time, or names why it cannot.** `verdict='defer'` implies `next_eligible_at` is set, or the reason is one of the three where no time is knowable: `govern:seat_paused`, `govern:pending_invites_ceiling`, `govern:human_reserve_exhausted` | note 02 §(e.9)4 |
| I5 | **Halt is sticky and first-reason-wins.** Once halted, no path other than an operator release changes it, and `halted_reason` records the **first** trigger | note 02 §(e.9)5 |
| I6 | **One write in flight per seat.** At no instant do two action rows for the same seat sit `reserved` with non-expired leases | note 02 §(e.9)6; note 04 §3.1 |
| I7 | **Reserved rows do not leak.** Every `reserved` row reaches a terminal outcome or is swept by the orphan reconciler within one lease TTL plus one poll interval | note 02 §(e.9)7 |
| I8 | **The day plan is drawn at most once per seat-local day**, enforced by a unique constraint, not by application code | note 02 §(e.9)8 |
| I9 | **Slots are consumed at most once.** `consumed_by_event_id` is set exactly once and never cleared | note 02 §(e.9)9 |
| I10 | **Reads never take the lease and writes always do.** A read path that takes it is a bug; a write path that does not is a worse one | note 02 §(e.9)10 |
| I11 | **The observed-invitation table only grows.** No delete, and `first_seen_at` is never updated after insert | note 02 §(e.9)11 |
| I12 | **The kill switch short-circuits everything.** When engaged, `decide()` returns before touching the clock, the budget or the store, and it is read fresh, never cached | note 02 §(e.9)12 |
| I13 | **A step with a `sent` outbox row is never attempted again, full stop.** The idempotency key is the row's existence, not a header, because Unipile documents no idempotency key | note 03 §(c.5); note 05 §1.2; note 04 §3.3 |
| I14 | **Nothing on the halt list ever retries automatically.** Not a checkpoint, not a CAPTCHA, not a `422`, not a repeated `429 provider/*`, not a restriction banner. Ever | note 01 §3.3; note 02 §(e.1); note 07 §2.2; prior-art §(e) |
| I15 | **The reply and do-not-contact check fails closed.** A store error on it stops the send. A missed send costs one slot; a send to someone who told us to stop costs the relationship | note 02 §(b.2), §(f.8); note 03 §(a.4)3 |
| I16 | **The poll is the source of truth; the webhook is only an accelerator.** No state is written only by a webhook path, and the engine must be correct if every webhook is lost | note 04 §3.5, §6; note 05 §5.3; note 03 §(a) finding 3 |

### 2.3 The governor is the root of trust

**One sentence of scope.** The governor answers one question: *may this seat perform this action
right now?* It does not choose who to contact, does not write copy, does not send. It owns the
budget, the clock, the lock and the halt, and it owns the audit record of every answer it gave
(note 02 §(e)).

**Two entry points over one body** (note 02 §(e.3)):

- **`peek(seat, action_type, at)`** is read-only, takes no lock, and is for planning, dry runs
  and reports.
- **`reserve(seat, action_type, our_action_id, at)`** holds the seat lease and, on `allow`,
  writes the `reserved` action row **inside the same transaction as the checks**. Nothing else
  may reserve.

**Three verdicts, not two: `allow`, `defer`, `halt`.** The distinction between a hard block and
a waitable soft block is what turns a governor into something a scheduler can plan against
(note 02 §(a) point 2). Budget and working hours throw immediately and are never slept on;
spacing and cooldown are waitable.

**The order of the gates, and why** (note 02 §(e.3)): group 1 kill switches and seat state
(final and free), group 2 the clock (cheap, and it sets a real next-eligible instant), group 3
the budget (the expensive query, so it goes after the cheap gates), group 4 health (invitations
only), group 5 rhythm (last, because it is the only group whose answer changes second by
second), group 6 the lease, which **re-evaluates groups 3 to 5 inside the transaction** because
the lease may have been held for minutes.

#### The numbers, at 80 invitations per seat per week

Luka's accepted ceiling is 80 a week per seat (`decisions.md`, 2026-09-17 13:58;
`11-linkedin-heyreach.md` §4). Every row below is note 02 §(d), which re-verified each number
from source rather than carrying it over from the prior-art summary.

| Knob | Ship with | Hard stop | Evidence and credibility |
|---|---|---|---|
| **Invites per week, per seat** | **80**, true rolling 7 days, **minus observed human invites, minus a reserve of 8** | 90 | HeyReach help centre: *"around 100 connection requests to send per week"*. lemlist: *"LinkedIn caps invites at roughly 100 per rolling week"*. LinkedIn publishes nothing. **Medium.** This is the binding constraint |
| **Invites per day, per seat** | **16 configured max, drawn each day from 13 to 16** | 20 | Unipile's own 80 to 100/day is internally contradictory (80 a day for seven days is 560, not the 200/week on the same page). HeyReach's own help centre publishes both 200 actions/day and 40/day, live, today. **Medium** |
| **Messages per day, per seat** | **25** | 30 | lemlist enforces 30. At 80 invites/week and a 28.5% accept rate a seat produces about 23 accepts a week, two messages each, roughly 9 a day. **A cap of 40 can never bind on legitimate traffic; it can only fail to catch a bug.** 25 is 2.5x real need. **Medium** |
| **Profile views per day, per seat** | **30** | 50 | lemlist enforces 30. The two-call invite spends one fetch per invitation, so 16 invites costs 16 fetches. 88% margin over need. **Medium** |
| **Total actions per day, all types** | **100**, counting machine plus observed human plus withdrawals | 150 | lemlist: *"around 100-110 per day"*, the only all-types number from an enforcing vendor that is not self-contradictory. **Medium** |
| **Max pending invitations** | **alarm 250, stop sending 350** | 350 | LinkedIn (**High for the risk**) gives "too many outstanding invitations" its own restriction class with the longest published penalty, up to one month. Vendor numbers span 200 to 3,000 with no primary evidence (**Low for the number**). At 80/week, a 72% non-accept rate and a 21-day withdrawal age, **steady-state pending is about 170**, so 350 is a bug detector, not a policy |
| **Withdrawal age** | **21 days, 5 to 10 per session, oldest first, charged to the daily action budget** | never a bulk purge | Salesflow withdraws at 20 days; LinkedIn (**High**): *"After you withdraw an invitation, you won't be able to resend an invite to the same recipient for up to three weeks"*, and withdrawing does **not** lift an existing restriction. **Medium** |
| **Accept-rate floor** | **30% target. Below 25% freeze the ramp. Below 20% halve the cap. Below 15% halt.** Rolling 30 days, needs 30 invites of denominator, **and it does not gate a seat still in ramp** | 15% | Expandi's published dataset: 28.5% average across **13,218,869 requests from 13,302 accounts**, May 2025 to April 2026. HeyReach requires above 20%. **Medium**, and the best-evidenced number in the corpus |
| **Quiet hours** | **Writes only, 09:30 to 17:30 seat-local, Mon to Fri, minus the seat's holiday calendar, open and close each jittered up to 30 to 45 minutes per day.** Reads unrestricted | no writes outside | Unipile says *"during working hours"* and never defines it. LinkedIn publishes **no hour-of-day rule and no weekend rule at all** (High confidence in the absence). **Medium** |
| **Gap between actions** | **Slots generated up front for the day** (see below), **90s absolute floor**, 400 to 1500 ms jitter on every outbound call, **never a constant** | 90 s | Unipile: *"Store all generated slots in your database"*. The decisive evidence is negative: the 601-request operator's 30-minute constant gap was itself the tell. **Medium** |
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

### 2.4 Kill switches

Four layers, ordered by how fast an agent can pull them (note 04 §3.6; note 02 §(e.6)):

| # | Switch | Effect | Latency | Reaches |
|---|---|---|---|---|
| 1 | `control pause` (global) | Zero writes on every seat. **Reads keep running**, because losing the accept and human-activity picture the moment we stop is exactly backwards: reconciliation is not outreach | one tick, 5 minutes | every seat |
| 2 | `control seat-pause <id>` | Zero writes on one seat, reads continue. **More than 5 days paused means it resumes into ramp W1** | one tick | one seat |
| 3 | `control dry-run` | Every step runs, only the network write is skipped, and a full run report is still produced with `applied: false`. **This is the rehearsal switch and it is what makes the swarm safe to iterate** | one tick | every seat |
| 4 | `aws scheduler update-schedule --name li-tick --state DISABLED` | No ticks at all | immediate | the whole engine |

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
| **Webhook** | Endpoint down, signature wrong, event lost | **Nothing breaks, because no state is written only by a webhook.** Bad signature is a 401 and nothing is written; a lost event is picked up by the next poll | v2 retries only twice at 2s and 12s with no dead-letter queue and **no resend endpoint**, so a lost event is permanently lost from Unipile's side. The poll is the recovery path by design | note 04 §3.5; note 05 §3, §6.1 |
| **Duplicate webhook** | Same event delivered twice | **Dedupe on the Event Object `id` in front of any side-effecting logic**, not just in front of a database insert | A duplicate `relation.new` that slips past a naive INSERT guard can still re-trigger a "send message 1" action if the dedupe check is in the wrong layer | note 05 §6.5 |
| **Copy** | An unrendered `{{variable}}`, a missing hook, an over-length note | **Refuse the send and raise.** A missing hook on a hook lane excludes the person entirely | Unipile performs no substitution: whatever string we pass is what a real prospect reads | note 06 §3 |
| **Two workers** | Overlapping ticks, a rolling deploy | **The lease grants one holder and the fence token rejects a stale holder's late write** | A bare TTL lock does not stop the zombie's final write | note 02 §(e.6); note 04 §3.1 |
| **Everything else** | A bug in the caller, a retried queue message, a `while True` with a swallowed exception | **Bounded by data, not by code correctness.** The governor is the only thing that can spend budget and it spends it transactionally against a durable count, so the caller's loop rate is irrelevant | note 02 §(f.1); note 04 R13 |


---

## 3 · Architecture

### 3.1 The runtime, and why

**Chosen: one Python Lambda (`gtm-linkedin`), EventBridge Scheduler, DynamoDB.** Note 04
scored three candidates against sixteen requirements and recommends A on four grounds
(note 04 §6):

| # | Reason | Detail | Source |
|---|---|---|---|
| 1 | The ledger law is Python, and the law is the product | `ledger.py`, `report.py`, `reasons.py`, `attio.py`, `account_state.py`, `copy_doc.py` already encode correctness we paid for twice. Reimplementing them in TypeScript is re-earning it | note 04 §6 point 1, R15 |
| 2 | This engine is the missing half of an existing Python pipeline | It terminates in a `UnipileProvider` behind the `SendingProvider` Protocol so `dispatch.py`, `preflight.py`, `cutover.py`, `sweep_completed.py` do not change shape | note 04 §6 point 2; `tools/ingest/provider.py` |
| 3 | Business hours in a named timezone are two lines of cron in A and a calendar library everywhere else | EventBridge Scheduler does DST itself; Convex crons are UTC only | note 04 §3.4, §6 point 3 |
| 4 | Cost, cold start and blast radius are identical across all three, so the tiebreaker is testing, and testing favours the language the fixtures are in | under $0.50/month | note 04 §5, §6 point 4 |

**The rule this writes down**, so the repo's standard stack is not quietly contradicted:
Convex is the standard for tools with a frontend; a headless worker extending an existing
Python pipeline follows the `tools/ingest` precedent (note 04 §6). If a LinkedIn inbox UI is
ever built, that is a separate frontend decision and the answer then is a Convex-backed
frontend reading a mirror, not a rewrite of the engine (note 04 §11).

**Two things stolen from Convex because it is better at them** (note 04 §6):

- The control surface is a **named verb**, never a raw CLI incantation:
  `python3 -m tools.linkedin.control pause|resume|dry-run|seat-pause <id>|status`.
- A deploy must never be able to wipe a secret: import-time assertion on every required
  variable, plus a post-deploy dry-run smoke invoke.

### 3.2 Components and responsibilities

| Component | Module | Responsibility | Never does | Source |
|---|---|---|---|---|
| **Governor** | `tools/linkedin/governor.py` | Answers one question: may this seat do this action right now. Two entry points, `peek` (read-only, no lock) and `reserve` (holds the lease, writes the reservation in the same transaction). Owns the budget, the clock, the lock and the halt, and writes one `li_decisions` row for every answer. Pure logic, `now` is a parameter | Never calls Unipile; never reads the clock; never chooses who to contact or writes copy | note 02 §(e); note 04 §3.2 |
| **Store** | `tools/linkedin/store.py` | Exactly `get`, `put_if_absent`, `update_if`, `add_if_under`, `transact`, `query_index`, `scan`. Two implementations, `DynamoStore` and `MemoryStore` | Nothing above those seven operations | note 04 §3.10, §10.1 |
| **Transport** | `tools/linkedin/unipile.py` | Raw `urllib` calls to Unipile: `send_invitation`, `send_message`, `start_chat`, `get_profile`, `list_sent_invitations`, `list_relations`, `list_chats`, `list_chat_messages`, `withdraw_invitation`, `get_account`. No SDK (the Python SDK is generated, beta-only, not on PyPI) | No retries of its own; no policy | note 04 §3.10, §10.1 |
| **Sequence engine** | `tools/linkedin/sequence.py` | The per-lead state machine, due-step computation, write-ahead, verify-before-retry, the nine stop rules | Never decides pacing; asks the governor | note 03 §(c) |
| **Reconciler / poll** | `tools/linkedin/poll.py` | Resolve maybe-sents, reconcile accepts, refresh seat health, sweep due-date drift | Never sends | note 04 §8.5; note 05 §5 |
| **Webhook ingress** | `tools/ingest/deploy/lambda_handler.py` (extended) plus `tools/linkedin/events_unipile.py` | Verify HMAC over raw bytes, dedupe on event id, write the receipt, return 2xx, defer all work | Never branches a sequence inline | note 04 §3.5; note 05 §3 |
| **Seat fleet** | `tools/linkedin/seats.py` | Connect, reconnect, checkpoint handling, health reads, the `halted_by_governor` state | Never solves a checkpoint automatically | note 01 §"Proposed spec section" |
| **Provider facade** | `tools/ingest/unipile_provider.py` | `UnipileProvider` satisfying `SendingProvider` verbatim, registered in `provider._REGISTRY` | Never selected by `SENDING_PROVIDER`; chosen per campaign row by column L `channel` | `tools/ingest/provider.py`; `11-linkedin-heyreach.md` §1 |
| **Control** | `tools/linkedin/control.py` | The only supported way to touch `li_control` and a seat's `paused` flag | No other write path | note 04 §3.6, §6 |
| **Reasons** | `tools/linkedin/reasons.py` | The closed stop vocabulary. A new drop path means adding the code first | Never a free-text stop | `tools/CLAUDE.md`; note 03 §(c.8) |

Reused unchanged: `tools/ingest/ledger.py`, `report.py`, `attio.py`, `account_state.py`,
`copy_doc.py`, `normalize.py`, `events.notify_slack` (note 04 §6, R15).

### 3.3 Data model

Note 04 §7 is the storage design and is authoritative on **mechanism**. Note 02 §(e.2) is the
governor spec and is authoritative on **policy**, including what a count is computed from. Note
04 §0 states that split itself and note 04 §3.2 already concedes the one place it binds. This
section is note 04's table layout with note 02's logical tables folded in and note 03's finer
state set adopted.

**The reconciliation, stated once so nobody re-opens it.**

| Question | Note 04 | Note 02 | Followed | Why |
|---|---|---|---|---|
| Where does a count come from? | `li_budgets`, calendar-day and ISO-week counters, atomically decremented | Timestamped `action_event` rows summed over a **true** rolling window; day bucketing is *"an entire class of clock bug"* | **Note 02** | Note 04 §3.2 concedes this in its own text: with 02's rule, `li_budgets` *"can be dropped entirely without touching anything else"*. **`li_budgets` is dropped.** `li_actions` replaces it |
| Do human-sent invitations count? | not modelled | yes, `source='human'` rows folded from an hourly poll into a high-water-mark table | **Note 02** | Two humans share these seats. A governor that counts only its own sends measures the wrong number |
| Is the gap drawn at send time or planned? | `next_slot_at = now + uniform(8,15) min`, set after every send | Slots for the whole day generated up front and persisted, per Unipile's own instruction *"Store all generated slots in your database"* | **Note 02** | A per-send draw cannot guarantee the day finishes and cannot be inspected before the day starts. `li_seats.next_slot_at` becomes a cached pointer at the next open slot, not the source of the gap |
| How many enrollment states? | eleven | note 03 gives a finer set with `*_sending` write-ahead and the accept-window states | **Note 03** | The write-ahead states are what prevent the double-send, and note 04 §3.3 already assumes exactly that outbox shape |
| What is a seat's state? | one `status` mirrored from Unipile | a six-value governor lifecycle (`provisioning`/`ramping`/`active`/`paused`/`halted`/`retired`) | **Both, as two fields** | They are different axes. `unipile_status` is what the vendor reports; `govern_state` is what we allow. Note 01's `halted_by_governor` is exactly this distinction and it can be true while Unipile still says `running` |

**Nine tables, not six, and not one.** Single-table DynamoDB exists to collapse round trips at
high volume; at roughly 100 actions a day it buys nothing and costs the one thing we need most,
which is an operator (human or agent) being able to scan one table and understand it. Legibility
beats index gymnastics here and that is a deliberate call (note 04 §7, §0). All tables: on-demand
capacity, point-in-time recovery on, TTL where noted.

#### `li_seats` (PK `seat_id`)

Two to five items, always scanned whole, no index. Folds note 04's `li_seats`, note 02's `seat`,
`caps` and `seat_lock`, and note 01's status vocabulary.

| Attribute | Type | Notes | Source |
|---|---|---|---|
| `seat_id` (PK) | S | our id, e.g. `mahan-throwaway` | note 04 §7 |
| `unipile_account_id`, `owner`, `label` | S | | note 02 §(e.2); note 04 §7 |
| `unipile_status` | S | `running` / `errored` / `disconnected` / `degraded` / `partial` / `paused`, mirrored from `account.status.*`. **Note 04 §7 lists `credentials`, which is the v1 name for `disconnected`; followed note 01 §1.5, the v2 vocabulary, because the engine is built on v2** | note 01 §1.5 |
| `is_locked` | BOOL | Unipile has blocked API access. Hard stop, no reason code exposed on this field | note 01 §1.5, §5 |
| `govern_state` | S | `provisioning` / `ramping` / `active` / `paused` / `halted` / `retired`. **Ours, not Unipile's** | note 02 §(e.1) |
| `ramp_stage`, `ramp_stage_started_on` | N, S | 1 to 4, meaningless unless `ramping`. Date is seat-local | note 02 §(e.2) |
| `timezone` | S | **IANA, never a UTC offset.** An offset is wrong twice a year. Missing or invalid raises at seat creation | note 02 §(e.5), §(f.3) |
| `holiday_calendar_id` | S | per-seat list of local dates. **No prior art has this** | note 02 §(e.5) |
| `active_days` | L | weekday set, default Mon to Fri | note 02 §(e.3); note 03 §(c.4) |
| `caps` | M | per action type (`invite`, `message`, `profile_view`, `withdraw`, `poll_relations`, `poll_invites`, `poll_messages`): `day_max`, `week_max`, `randomisation_floor_pct` (80), `hard_stop_day`, `hard_stop_week` | note 02 §(e.2) |
| `human_reserve` | N | 8 of the 80. **A named config value, not a fudge**: it is the honest price of a one-hour blind window on hand-sent invitations | note 02 §(c.3) |
| `next_slot_at` | N | epoch seconds, a **cached pointer** at the next open slot in today's `li_day_plans` row. Not the source of the gap | note 04 §7 reconciled with note 02 §(e.4) |
| `last_write_at` | N | any write, not per type. Drives the 90s floor and the 5-day dormancy check | note 02 §(e.2), §(e.5) |
| `lease_holder`, `lease_until`, `lease_epoch` | S, N, N | the lease and **the fencing token**. `lease_epoch` is monotonic and incremented on every acquisition | note 04 §8.3; note 02 §(e.6) |
| `halted_at`, `halted_reason`, `halted_detail` | N, S, S | **first reason wins**; halting an already-halted seat preserves the first | note 02 §(e.2), §(e.8) |
| `released_by`, `released_at`, `release_note` | S, N, S | who un-halted it and why | note 02 §(e.2) |
| `accept_rate_30d`, `accept_denominator_30d` | N, N | recomputed, never incremented. The floor cannot act below 30 of denominator | note 02 §(d), §(e.3) |
| `pending_invites` | N | last observed pending count | note 01 §5; note 02 §(d) |
| `paused`, `pause_reason` | BOOL, S | per-seat kill switch, a separate row in `li_control` mirrors it | note 04 §7 |
| `updated_at` | N | | note 04 §7 |

#### `li_actions` (PK `event_id`): **the append-only spine**

**This is the only place a count comes from** (note 02 §(e.2)). It replaces note 04's
`li_budgets`.

| Attribute | Type | Notes | Source |
|---|---|---|---|
| `event_id` (PK) | S | | note 02 §(e.2) |
| `seat_id`, `action_type` | S | | note 02 §(e.2) |
| `occurred_at` | N | **UTC instant. The window is computed off this.** No day buckets anywhere | note 02 §(e.2) |
| `source` | S | `machine` / `human` / `penalty` | note 02 §(e.2) |
| `cost` | N | 1 normally, **5 for a penalty** | note 02 §(e.2), §(e.6) |
| `outcome` | S | `reserved` / `sent` / `indeterminate` / `failed` | note 02 §(e.2) |
| `our_action_id` | S | the `li_outbox.action_key`. **Null means a human sent it** | note 02 §(e.2), §(c.2) |
| `external_id` | S | Unipile's `invitation_id` or `message_id`, once known | note 02 §(e.2) |
| `target_provider_id` | S | | note 02 §(e.2) |

**GSI `by_seat_time`**: PK `seat_id`, SK `occurred_at`. Rolling windows are
`SUM(cost) WHERE seat_id = ? AND action_type = ? AND occurred_at > now - interval AND outcome IN
('reserved','sent','indeterminate')`. **`failed` does not count. `indeterminate` does.**

#### `li_observed_invitations` (PK `seat_id#invited_user_id`): the high-water mark

**Never deleted.** This table exists because `GET /users/invite/sent` is documented
**pending-only**: an accepted invitation leaves the list, so a rolling 7-day count taken live
from it *systematically undercounts by roughly the accept rate, in the unsafe direction*. That
is the hole note 02 found in printing-press's budget module, which nobody had noticed
(note 02 §(a), §(b.3), §(c.2)).

| Attribute | Type | Notes |
|---|---|---|
| `seat_id#invited_user_id` (PK) | S | Unipile's provider id is the natural key |
| `first_seen_at` | N | when **we** first saw it pending. **Never updated after insert** |
| `sent_at` | N | `parsed_datetime` from Unipile, the real send time; the windows read this |
| `last_seen_pending_at` | N | updated on every poll that still shows it |
| `our_action_id` | S | **null means a human sent it.** Attribution is an exact join on `invited_user_id` against our own send log, never a timing heuristic |
| `resolved_at`, `resolution` | N, S | `accepted` / `withdrawn` / `unknown`, set when it leaves the list. **The row is kept** |

#### `li_day_plans` (PK `seat_id#local_date`): the drawn cap and the slots

| Attribute | Type | Notes | Source |
|---|---|---|---|
| `seat_id#local_date` (PK) | S | the seat's **own** calendar date | note 02 §(e.2) |
| `drawn_cap` | N | drawn once from 80 to 100% of `day_max` and persisted | note 02 §(e.4) |
| `window_open`, `window_close` | S | local times, jittered off 09:30 (+0 to 45 min) and 17:30 (-0 to 30 min) | note 02 §(e.4) |
| `slots` | L | ordered local timestamps, one per unit of `drawn_cap`, min-gap-swept, each with `state` (`open`/`consumed`/`expired`), `consumed_by_event_id`, `consumed_at` | note 02 §(e.2), §(e.4) |
| `random_seed` | S | **recorded**, so a day's decisions are reproducible after an incident | note 02 §(f.9) |
| `drawn_at` | N | | note 02 §(e.2) |

**The draw is an insert-if-absent enforced by a unique constraint**, not a read-then-write in
application code. Two workers starting at 09:30 must produce exactly one plan
(note 02 §(e.8), §(f.7)).

#### `li_enrollments` (PK `enrollment_id` = `<campaign_id>#<person_id>`)

| Attribute | Type | Notes | Source |
|---|---|---|---|
| `enrollment_id` (PK) | S | deterministic | note 04 §7 |
| `seat_id` | S | a lead never changes seat mid-sequence | note 03 §(c.2) |
| `campaign_id`, `person_id`, `attio_record_id` | S | | note 04 §7 |
| `state` | S | `planned`, `invite_sending`, `invite_sent`, `invite_indeterminate`, `accept_window_closed`, `connected`, `m1_sending`, `m1_sent`, `m2_sending`, `m2_sent`, `m3_sending`, `m3_sent`, `replied`, `withdrawn`, `completed_no_reply`, `unsubscribed`, `unreachable`, `paused_seat_halted`, `never_sent`, `needs_human` | note 03 §(c.3) plus note 04 §7's `needs_human` |
| `state_since`, `updated_at` | N | | note 03 §(c.2) |
| `next_step_id`, `next_due_at` | S, N | **the only two fields the tick reads** | note 03 §(c.2); note 04 §7 |
| `public_identifier`, `profile_url` | S | canonicalised via `normalize.clean_linkedin` | note 03 §(c.2) |
| `provider_id`, `provider_id_resolved_at` | S, N | classic `ACo...`/`ADo...` only; re-resolve if older than 30 days. **A Sales Navigator `ACw...` id will not work on a classic send** | note 03 §(c.2), §(b.3) |
| `invitation_id`, `invite_sent_at` | S, N | the anchor for the accept window and the withdrawal age | note 03 §(c.2) |
| `accept_detected_at`, `accept_source`, `relation_created_at` | N, S, N | source in `webhook`/`relations_poll`/`invitations_diff`/`chat_inferred`/`already_connected`. **`relation_created_at` is the relation's own `created_at`, so the true accept time survives the lag** | note 03 §(c.2); note 05 §1.1 |
| `chat_id` | S | resolved before m1, reused by m2 and m3 | note 03 §(b.4) |
| `m1_sent_at`, `m1_message_id` (and m2, m3) | N, S | | note 03 §(c.2) |
| `reply_detected_at`, `reply_message_id`, `reply_chat_id` | N, S, S | | note 03 §(c.2) |
| `withdraw_due_at`, `withdrawn_at` | N | | note 03 §(c.2) |
| `variant_index` | N | deterministic opener/closer pick, hash of person id modulo variant count | note 06 §3 |
| `attempts` | M | `{step_id: n}` | note 03 §(c.2) |
| `last_error_code`, `last_error_at` | S, N | openclaw's `UnipileErrorCode` vocabulary | note 03 §(a.3) |
| `indeterminate_step`, `indeterminate_since`, `verify_attempts` | S, N, N | the timeout path | note 03 §(c.5) |
| `stop_reason` | S | a code from `reasons.py`, never free text | note 04 §7 |
| `terminal_outcome`, `terminal_reason`, `ended_at` | S, S, N | | note 03 §(c.2) |

**GSI `by_seat_due`**: PK `seat_id`, SK `next_due_at`, projection KEYS_ONLY plus `state`. The one
query the tick makes, `Limit=1` (note 04 §7).
**GSI `by_state`**: PK `state`, SK `next_due_at`. Used by the poll and the daily report
(note 04 §7).

#### `li_outbox` (PK `action_key` = `<campaign_id>#<person_id>#<step_id>`)

Append-heavy, never deleted, no TTL: this is the audit trail, and **this key is the idempotency
guarantee**, because Unipile documents no idempotency key on any write route (note 04 §7;
note 03 §(c.5); note 05 §1.2).

| Attribute | Type | Notes |
|---|---|---|
| `action_key` (PK) | S | `step_id` in `invite` / `m1` / `m2` / `m3` / `withdraw` |
| `state` | S | `claimed` / `sending` / `sent` / `failed` / `released` / `needs_human` |
| `seat_id`, `action_type` | S | |
| `attempt_id`, `lease_epoch` | S, N | the invocation and the fencing token at claim time |
| `claimed_at`, `sending_at`, `sent_at` | N | |
| `provider_id` | S | Unipile's `invitation_id` or `message_id` |
| `error_type`, `reason` | S | the vendor type and our own reason code |
| `usage_pct` | N | the invite response's optional `usage` percentage. **Log it unconditionally from the first send**: if it populates for LinkedIn it is a first-party quota signal at 50/75/90/95 that beats every vendor-consensus number in the table above (note 03 §(a) finding 1) |
| `body_hash` | S | sha256 of what we sent, **after `normalizeOutboundText`**, so the verifier can compare byte for byte |

**GSI `by_seat_sent`**: PK `seat_id`, SK `sent_at` (note 04 §7).

#### `li_decisions` (PK `decision_id`): the governor's audit record

One row for **every** call to the decision function, allowed or not (note 02 §(e.2), invariant I2).

| Attribute | Type | Notes |
|---|---|---|
| `decision_id` (PK), `at`, `seat_id`, `action_type`, `our_action_id` | S, N, S, S, S | |
| `verdict` | S | `allow` / `defer` / `halt` |
| `reason` | S | a code from the closed `govern:` list. Null only when `allow` |
| `next_eligible_at` | N | set on `defer`, null otherwise, except the three reasons where no time is knowable |
| `snapshot` | M | the window counts the decision was made on |
| `ttl` | N | 90 days |

**The run report is per run; the decision rows are the timeline.** Both exist because "why did
this seat send only 9 yesterday" needs the timeline and "did this run balance" needs the report
(note 02 §(e.7)).

#### `li_events` (PK `event_id`): webhook receipts

Replaces the S3 seen store's two-call `head_object`/`put_object` with one genuinely atomic
`PutItem ... attribute_not_exists` (note 04 §7, §3.5).

| Attribute | Type | Notes |
|---|---|---|
| `event_id` (PK) | S | Unipile's Event Object `id`, **the dedupe key** |
| `type`, `account_id` | S | |
| `received_at`, `processed_at`, `webhook_seen_at` | N | `webhook_seen_at` is recorded even when the poll got there first, purely for the lag measurement (note 05 §5.5) |
| `payload` | S | raw JSON, or an S3 pointer if large |
| `ttl` | N | 30 days |

#### `li_control` (PK `scope`, `global` or a `seat_id`)

| Attribute | Type | Notes |
|---|---|---|
| `scope` (PK) | S | `global` or a seat id |
| `engaged` | BOOL | the kill switch. **Read fresh on every decision, strongly consistent, never cached** |
| `dry_run` | BOOL | do everything, skip the network write, still write a report |
| `max_actions_per_tick` | N | a hard ceiling independent of budgets, default 1 |
| `engaged_by`, `engaged_at`, `reason`, `updated_at` | S, N, S, N | |

#### What must be atomic

Note 02 §(e.8), which is the part a storage choice can silently break.

| Operation | Atomic unit | What breaks otherwise |
|---|---|---|
| **Reserve** | Re-check the budget, health and rhythm groups **and** insert the `reserved` `li_actions` row **and** consume the slot, in one transaction | Two workers both read "15 of 16 used" and both send. This is the failure the whole component exists to prevent |
| **Draw the day plan** | Insert-if-absent on `(seat_id, local_date)`, enforced by the store | Two workers each draw a cap at 09:30 and the seat gets roughly double the day |
| **Acquire the lease** | Compare-and-set on `lease_until <= now`, incrementing `lease_epoch` in the same operation | Two holders. The fence token is what makes a stale holder's write rejectable rather than silently applied |
| **Halt the seat** | Compare-and-set on `govern_state`, **idempotent**, preserving the first reason | The second trigger overwrites the first and the human debugs the symptom instead of the cause |
| **Resolve an outcome** | Single-row update keyed on `event_id`, `reserved` to `sent` / `indeterminate` / `failed` | A retry writes a second event and the same send is counted twice |
| **Fold the invitation poll** | Upsert on `(seat_id, invited_user_id)`, **never delete** | The high-water mark stops being one and the undercount bug comes back |
| **Claim an outbox row** | Conditional insert, `attribute_not_exists(action_key)` | The idempotency guarantee is gone |
| **Dedupe a webhook** | `PutItem` with `attribute_not_exists(event_id)`, **in front of any side-effecting logic** | A duplicate `relation.new` re-triggers "send message 1" |
| **Read the kill switch** | Consistent read, never cached | A stop that does not stop |

**One non-requirement, stated so nobody over-builds it.** The rolling-window sums need not be
atomic with anything: they are read inside the reserve transaction and that is sufficient.
Materialised counters are a performance optimisation that at five seats and a hundred actions a
day are not needed, and they would introduce a second source of truth, which is the specific
mistake YALC made by running a token bucket and a row count that can disagree (note 02 §(e.8)).

### 3.4 Scheduling and locking

| Schedule | Expression | Timezone | Flexible window | Does | Source |
|---|---|---|---|---|---|
| `li-tick` | `cron(0/5 8-18 ? * MON-FRI *)` | `America/New_York` | FLEXIBLE, 2 min | One action per seat per tick | note 04 §8.1 |
| `li-poll-fast` | `rate(1 hour)` | UTC | FLEXIBLE, 20 min | Fold `users/invite/sent` into the high-water mark; pull `messages?after=<cursor>` for replies and hand-sent messages; resolve maybe-sents older than 10 minutes | note 02 §(c.3), §(d) |
| `li-poll-relations` | `rate(4 hours)` | UTC | FLEXIBLE, 90 min | Relations diff, seat health refresh, due-date drift sweep | note 02 §(d); note 04 §8.5; note 05 §5.2 |
| `li-report` | `cron(0 23 ? * MON-FRI *)` | `America/New_York` | OFF | Roll the day's ticks into the committed daily report | note 04 §8.1 |

**Two divergences, flagged.**

1. Note 04 §8.1 has one `li-poll` at `rate(4 hours)`. Note 05 §5.2 wants a separate chat poll
   every 15 to 30 minutes because messaging has its own rate budget. Note 02 §(c.3) says
   invitations and messages hourly, relations on the strict 4-hour randomised cooldown, because
   **the relations endpoint is the only one Unipile attaches a disconnection warning to** and
   the invitation list is what shrinks the human blind window. **Followed note 02**: hourly for
   the two cheap lists, four-hourly for the dangerous one. Reply latency is one hour worst case,
   and the `message.new` webhook is the accelerator that makes that acceptable.
2. Note 04's tick cron is `8-17`; this PRD widens it to `8-18` so it always spans the union of
   every seat's jittered local window. **If a seat is ever added in another timezone (note 01
   §2.1 raises UAE), this cron must widen again or move to `rate(5 minutes)` with the seat row's
   window as the only gate.** The seat-row window check is a belt either way, so a misconfigured
   schedule cannot send at 3am (note 04 §8.1).

Three rules, so nobody re-litigates them (note 04 §8.1):

- **The flexible window is not the pacing jitter.** It disperses infrastructure load only. Pacing
  comes from the day's pre-drawn slots. Conflating the two produces a system whose pacing cannot
  be tested offline.
- **EventBridge Scheduler is at-least-once**, so a tick can arrive twice. Harmless by
  construction: the lease serialises and the outbox claim makes the work idempotent. A design
  needing exactly-once delivery would be a broken design.
- **Business hours, weekdays and DST live in the cron and in the seat row.** AWS handles DST for
  the named timezone; the day plan handles holidays and jitter.

**The lease and the fencing token** (note 04 §3.1, §8.3; note 02 §(e.6)). `LEASE_SECONDS = 90`,
deliberately longer than the 60-second Lambda timeout so a killed tick's lease outlives it:

```
UpdateItem  table=li_seats  key={seat_id}
  UpdateExpression:    SET lease_holder = :me, lease_until = :now_plus_90
                       ADD lease_epoch :one
  ConditionExpression: attribute_not_exists(lease_until) OR lease_until < :now
```

The returned `lease_epoch` is the fencing token, written into the outbox row at claim time and
re-checked on every subsequent conditional write, so a zombie invocation that wakes after its
lease expired cannot complete a write a newer holder already took over. **A bare TTL lock does
not close that race**, and no prior-art source has this (note 02 §(b.4), §(f.4)).

Reserved concurrency of 1 is deliberately **not** used: it would queue the webhook path behind
the tick, and mutual exclusion here is a data property, not a concurrency setting (note 04 §3.1).

**One action per seat per tick.** At about 16 invitations a seat a day against 120 ticks there is
no reason to do two, and doing one makes every failure a single-item problem (note 04 §8.2).

**Reads never take the lease.** Serialising reads is not safety, it is a throughput bug, and
openclaw's own reasoning is that concurrent *writes* from one account are the bot-detection
fingerprint while concurrent reads are not (note 02 §(b.1), §(f.4)).

### 3.5 Secrets and deploy

`./tools/linkedin/deploy/deploy.sh`, modelled line for line on `tools/ingest/deploy/deploy.sh`:
idempotent, plain zip, no Docker, no ECR (note 04 §9.1).

| Step | What | Source |
|---|---|---|
| 1 | Read `.env`, assert `UNIPILE_API_KEY`, `UNIPILE_DSN`, `UNIPILE_WEBHOOK_SECRET`, `ATTIO_API_KEY`, `WEBHOOK_SECRET`, `SLACK_WEBHOOK_URL` non-empty | note 04 §9.1, §3.7 |
| 2 | Create the six DynamoDB tables if absent, on-demand, PITR on, TTL on `li_budgets.ttl` and `li_events.ttl`, the three GSIs | note 04 §9.1 |
| 3 | `gtm-linkedin-role` with an inline policy scoped to exactly those six table ARNs plus indexes, `s3:PutObject` on `<bucket>/linkedin/*`, basic execution. **No wildcards on table names** | note 04 §9.1 |
| 4 | Zip `tools/linkedin` as the package root plus `deploy/lambda_handler.py`, same structure as the ingest zip so imports do not depend on repo layout | note 04 §9.1 |
| 5 | Lambda: `python3.12`, 512 MB, **timeout 60s** (a safety property under the 90s lease, not a performance knob). Environment written through `json.dumps` to a gitignored temp file and passed as `file://`, because the `Variables={...}` shorthand breaks on any value containing `=` and bit the ingest deploy live on 2026-09-16 | note 04 §9.1, §3.9 |
| 6 | `gtm-linkedin-scheduler-role` and the four schedules with their flexible windows | note 04 §9.1 plus §3.4 above |
| 7 | **No Function URL.** Anonymous POSTs to Lambda Function URLs are blocked account-wide in this AWS account; ingress is the Vercel proxy. Print the exact URL to register in the Unipile dashboard: `https://gtm-ingest.vercel.app/api/webhook?source=unipile&k=<WEBHOOK_SECRET>` | note 04 §9.1, §3.5 |
| 8 | `--smoke`: invoke `{"mode":"tick","force_dry_run":true}`, fail non-zero if the returned report is unbalanced, if `applied` is not false, or if any required env var came back empty | note 04 §9.1 |

**The known hazard, closed.** `update-function-configuration --environment` replaces the whole
environment and `tools/ingest` lost values to it twice. Mitigation is threefold: the script
lists every variable in one array the handler also imports as its required list; the handler
asserts non-empty at import time; step 8 fails the deploy if the assertion trips. A wiped
secret becomes a failed deploy, never a silent Monday morning (note 04 §9.2).

**Scope and rotation.** A Unipile **v2 scoped API key** used by nothing else, so a leak is
bounded to the LinkedIn seats. Never logged, the same rule `events.py` already follows for the
Slack URL. Rotation is: change `.env`, re-run `deploy.sh`, re-register the webhook secret in
the Unipile dashboard (note 04 §9.2).

### 3.6 Observability and the daily committed report, under the ledger law

A 5-minute tick produces roughly 2,640 runs a month, so committing one file per tick to git is
absurd. The adaptation, and its reasoning (note 04 §3.8):

| Layer | What | Source |
|---|---|---|
| Per tick | A real ledger with stages `select`, `lease`, `govern`, `send`, `record`, built with `ledger.py` unchanged, against the closed vocabulary in `tools/linkedin/reasons.py`. **Note 04 §3.8 names the third stage `budget`; renamed to `govern` because the budget gate is now one of six gate groups inside the governor, not a stage of its own** | note 04 §3.8 reconciled with note 02 §(e.7) |
| Per tick, persisted | `s3://<bucket>/linkedin/runs/<date>/<HHMM>-tick.json`. S3 is persisting; the law's point is durability, not git. `report.write_report` already degrades correctly on a read-only Lambda filesystem, so the S3 sink is a small writer beside it | note 04 §3.8 |
| Per day, committed | `li-report` rolls the day's ticks into `tools/linkedin/runs/<date>-daily.json` with the shape `build_report` already produces: every seat's arrived/passed/stopped, every stop id and reason, budget consumption, maybe-sent rows, seat health, accept lag, webhook loss. **This is the file that goes in git** | note 04 §3.8; `tools/CLAUDE.md` |
| Slack | Via the existing `SLACK_WEBHOOK_URL` notifier, on: a seat going `disconnected`/`errored`, a day cap hit before mid-afternoon, any row stuck in `sending`, any unbalanced ledger, any tick that raised, plus the five incident texts in section 9 | note 04 §3.8; note 07 §2.4 |
| Logs | CloudWatch, one structured JSON line per decision, queryable with Logs Insights, `aws logs tail` for the swarm | note 04 §3.8 |

**Ledger reason vocabulary**, `tools/linkedin/reasons.py`. The `govern:` stage is note 02
§(e.7) verbatim; the `select:`/`lease:`/`outbox:`/`send:`/`record:` codes are note 04 §3.8; the
`sequence:` codes are note 03 §(c.8). Note 04's `budget:day_cap` / `budget:week_cap` are dropped
in favour of note 02's `govern:day_cap_spent` / `govern:week_budget_spent`, because the budget
gate now lives in the governor and a code must be globally unique across stages.

Stage `govern`, stops:

```
govern:kill_switch_global      govern:kill_switch_seat        govern:seat_halted
govern:seat_not_live           govern:seat_paused             govern:holiday
govern:not_a_send_day          govern:outside_business_hours  govern:week_budget_spent
govern:day_cap_spent           govern:total_actions_cap       govern:pending_invites_ceiling
govern:accept_rate_floor       govern:poll_cooldown           govern:min_gap
govern:no_slot_yet             govern:no_slots_left           govern:seat_locked
govern:human_reserve_exhausted govern:checkpoint_cooldown     govern:ramp_cap_spent
```

Stage `govern`, flags (informational, never change a row's fate, so never enter `balance()`):

```
govern:cap_held_low_accept     govern:near_day_limit          govern:near_week_limit
govern:human_activity_observed govern:penalty_charged         govern:slot_pushed_by_min_gap
```

Stages `select`, `lease`, `send`, `record`, `events`:

```
control:paused        control:dry_run       select:not_due        select:nothing_due
lease:held_elsewhere  outbox:already_claimed
send:api_429          send:provider_429     send:checkpoint       send:rejected
record:maybe_sent
events:duplicate      events:bad_signature  events:unknown_account
```

Stage `sequence`:

```
sequence:window_closed      sequence:budget_exhausted   sequence:spacing
sequence:seat_halted        sequence:seat_disconnected  sequence:already_connected
sequence:invite_pending     sequence:email_required     sequence:unreachable
sequence:replied            sequence:do_not_contact     sequence:unsubscribed
sequence:indeterminate      sequence:accept_window_expired
sequence:invite_withdrawn   sequence:duplicate_profile  sequence:no_provider_id
sequence:copy_invalid
```

**A `defer` is not a third bucket.** The ledger has two terminal buckets and the governor has
three verdicts, which would break `balance()`. The resolution is the one the ingest pipeline
already uses for suppressions: **a deferred action is *stopped for this run*, with its reason
code and its `next_eligible_at` in the `detail` field, and it re-arrives in a later run.** The
law holds exactly and the report shows every deferral with its id and reason, never only a tally
(note 02 §(e.7)).

---

## 4 · Seat lifecycle

All of this section is note 01 unless stated otherwise.

### 4.1 Connection method per seat type

| Seat type | Method | Why | Cost accepted | Source |
|---|---|---|---|---|
| **Mahan's throwaway (now)** | **Hosted Auth.** Unipile hosts the login page; our backend never sees a password, and we hold only an `account_id` | Lowest secret custody, works today, and the canary is exactly where we want the least coupling. A `disconnected` webhook pages a human with a reconnect link | One human action per disconnect | note 01 §1.1, §1.7 option 1 |
| **Daily-driver seats (Luka, Mahan real), later** | **Custom Auth, cookie method**, with `user_agent` sent verbatim and the proxy country pinned to match the human | Cookie auth **does not create a second LinkedIn session**; it rides the human's own. That removes the "two live access points on one account" condition that five independent sources name as one of LinkedIn's strongest restriction signals | If the human logs out of that browser, or its session rotates, the engine goes down with it. An incorrect `user_agent` is separately documented to disconnect the human's own browser too | note 01 §1.1, §2.2, §2.4, §2.5 point 1 |
| **Not adopted: credentials plus "Infinite login"** | Store the seat's LinkedIn password and 2FA shared secret, auto-reconnect via our own TOTP generator | Highest uptime | Stores a live copy of Luka's or Mahan's LinkedIn password in our infrastructure. A real security decision, not a free win. **Recommendation: test it on the throwaway seat only, never adopt it for a daily-driver seat without Luka's explicit word** (open decision D4) | note 01 §1.4, §1.7 option 3 |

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

**Two axes, not one, and conflating them is a real bug.** Note 01 describes the seat's
*connection* state in Unipile's own v2 vocabulary plus one state of ours. Note 02 §(e.1) describes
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
| `disconnected` | `connecting` (`reconnect`) | Hosted Auth "Create Auth Link" with `type: "reconnect"` and the existing `account_id`. On the cookie path, resubmit the newest cookie; **retry hourly for 4 hours, then ask the human** | Human | note 01 §1.6 |
| `running` | `paused` | Org subscription lapses | Billing owner | note 01 |
| `running` | `locked` | Unipile bans the account (`api/account_restricted`, `is_locked: true`) | Unipile | note 01 |
| `locked` | (terminal) | Contact Unipile support with the provider id | Human | note 01 |
| `running` | `halted_by_governor` | A checkpoint reappears mid-session, a `422`/`429 provider/*` fires, or an unusual-activity pattern is detected | **Engine's governor, immediately, no retry** | note 01 |
| `halted_by_governor` | `running` | A human reviews the cause, confirms resolution, and clears the halt after the cool-down appropriate to the trigger | **Human, never automatic** | note 01 |

**`account.status.running` is a recovery signal, not an initial-connect signal.** The
"ready" signal for a brand-new account is `account.add`, fired once with the running account
already in the payload (note 01 §1.5).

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

| Signal | Endpoint | What it returns | Source |
|---|---|---|---|
| Connection health | `GET /v2/accounts/{account_id}` | `status`, `is_locked`, `metadata.products_connection_status`, `metadata.auto_proxy_country` | note 01 §5 |
| Bulk health across seats | `GET /v2/accounts/` | Same fields for every account, filterable by `status` or `provider` | note 01 §5 |
| Pending invitation count | `GET /v2/{account_id}/users/me/relation-requests?type=sent` | Paginated pending list; `total_count` where the provider supports it. **This is the field to alarm on** | note 01 §5 |
| Connection count | `GET /v2/{account_id}/users/me/relations` | `total_count` gives the seat's total relations | note 01 §5 |
| SSI | **No dedicated endpoint.** Only the raw escape hatch, `POST /v2/{account_id}/linkedin/` with `request_url: .../sales-api/salesApiSsi` and `force_api: true` | Unparsed LinkedIn internal response. **Not a stable documented field**; it could change without a Unipile changelog entry | note 01 §5, open question 5 |
| Restriction, pushed | `account.locked` / `account.unlocked` webhooks | The closest thing to a push-based restriction signal | note 01 §5 |
| Restriction, pulled | `is_locked` on the Account object | Boolean only. **No reason code on this field** | note 01 §5 |

**Not documented anywhere:** any endpoint reporting LinkedIn's own internal restriction
level, warning count or trust score. Unipile's account object carries no "pending restriction"
field short of it actually flipping to `disconnected`, `errored` or `is_locked` (note 01 §5).

### 4.7 Alerts

| Signal | Alert | Latency target | Source |
|---|---|---|---|
| `account.status.disconnected` webhook | Page the seat owner with a reconnect link. **Do not rely on the webhook alone: poll account status hourly as a backstop**, because v2 retries only twice | Within minutes | note 01 §"Alerts" |
| `account.status.errored`, `reason: proxy` | Notify on-call, no page | Same business day | note 01 §"Alerts" |
| `is_locked: true` / `api/account_restricted` | Page immediately, hard stop | Immediate | note 01 §"Alerts" |
| Any checkpoint beyond 2FA/OTP appearing outside the initial connect flow | Page immediately | Immediate, 5-minute clock | note 01 §"Alerts" |
| `422 provider/unprocessable_entity` or repeated `429 provider/too_many_requests` on sends | Page on-call, auto-set `halted_by_governor` | Immediate | note 01 §"Alerts" |
| Pending-invitation `total_count` crosses 400 | Notify on-call | Same business day | note 01 §"Alerts"; prior-art §(e) |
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

### 5.2 Per-lead runtime state

One row per `(campaign, person)` in `li_enrollments`, fields as in section 3.3. **This is the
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
| any non-terminal | inbound message, `is_sender == false` | `replied` (terminal for sending) | `every_message_reply_received`, Inbound, their text truncated to 2000 | `last_replied` = today | `replied_date`; `replies` + 1. **`outcome` stays Active** until a human classifies it (open decision D6) |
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
- **Activity dedupe reuses `_activity_exists`:** `content` for message-bearing events,
  `event_type` plus `occurred_at` for the blank ones (accept, no-note request, withdrawal).
  We now have a better key (`message_id` / `invitation_id`) but `linkedin_activities` has
  nowhere to persist it (open decision D8).

### 5.4 Due-step computation, in business days and the seat's timezone

```
def due_at(anchor_utc, n_business_days, seat) -> datetime_utc:
    cursor = anchor_utc
    counted = 0
    while counted < n_business_days:
        cursor += 1 day
        if weekday_of(cursor, seat.tz) in seat.active_days:
            counted += 1
    local = cursor in seat.tz                      # time of day preserved from the anchor
    if local.time < seat.window_start:
        local = local.date at window_start + random(0, 45 min)
    elif local.time >= seat.window_end:
        local = next_active_day(local, seat) at window_start + random(0, 45 min)
    return local in UTC
```

| Property | Rule | Why | Source |
|---|---|---|---|
| Direction | Count **forward from the anchor**, not backward from now | "N active days after the event" is the intuitive reading and the one the copy doc implies | note 03 §(c.4), §(a.1) |
| Time of day | **Preserved.** A 3-business-day delay anchored Friday 16:00 comes due Wednesday 16:00, not Wednesday 00:00 | | note 03 §(a.1) property 2 |
| Timezone | Every weekday and window comparison runs in the seat's IANA timezone; anchors are stored in UTC. A DST change moves the local window, not the anchor | | note 03 §(c.4) |
| `n = 0` | Means "the next open slot", not "now". m1 on accept still waits for the window | | note 03 §(c.4) |
| Window boundary | Resume at a **random 0 to 45 minute offset**, never exactly 09:00 | InstaPy's `sleepyhead`. Resuming at exactly 09:00 every day is a pattern | note 03 §(c.4); prior-art §(e) |
| Daily budget rollover | **Local midnight in the seat's timezone**, never UTC midnight | This is YALC's `isToday` bug: it compares UTC date strings while the window is seat-local, so for a US seat the budget rolls mid-afternoon. One line | note 03 §(a.4) item 2 |
| Tick selection | Rows where `next_due_at <= now` **and** the seat is `running` **and** the seat has budget in that action's bucket **and** the window is open, ordered by `next_due_at` ascending so the oldest debt clears first | | note 03 §(c.4) |
| Due is not sendable | A step due during a closed window, a halt or a budget exhaustion is **late, never skipped, and never re-anchored.** Lateness is a reported number, not an error | | note 03 §(c.4), §(a.1) property 4 |

### 5.5 Write-ahead idempotency and verify-before-retry

**Unipile documents no idempotency key on any write route.** The whole guarantee is ours
(note 03 §(c.5); note 05 §1.2; note 04 §3.3).

**The key** is `(campaign_id, person_id, step_id)`, unique in `li_outbox`. `step_id` is one of
`invite`, `m1`, `m2`, `m3`, `withdraw`. **A step with a `sent` row is never attempted again,
full stop; the key is the row's existence, not a header.**

**The three-outcome call:**

| # | Step | Detail |
|---|---|---|
| 1 | Claim | Conditional insert of the outbox row, `state = claimed`, with `attempts[step] += 1` and the lease epoch. If the row exists, stop with `outbox:already_claimed` |
| 2 | Reserve budget | **Before the send, never after.** An over-count under-sends by one; an under-count breaches a LinkedIn cap. Day and week move together or not at all |
| 3 | Mark `sending` | Conditional on the row still being `claimed` **and** the epoch still ours. After this line a crash is a maybe-sent |
| 4 | Send | The only network write in the tick |
| 5a | Success | `sent` with the returned `invitation_id` / `message_id` / `chat_id`, advance the enrollment, mark the day's slot consumed, then mirror to Attio |
| 5b | Classified definite failure | 400 content, `422 already_connected`, `cannot_invite_attendee`, `blocked_recipient` and the rest of the not-sent set: roll back or terminate with the matching ledger code. Safe, because LinkedIn refused before doing anything |
| 5c | **Timeout** (`errors/request_timeout` or HTTP 504) | `state = <step>_indeterminate`, **charge the budget**, do not retry in this tick. openclaw's own reasoning: timed-out writes may still have landed; retrying blindly risks double-sending |

**Crash recovery.** The row is already `sending` from step 3, so on start-up the engine sweeps
every `*_sending` row older than the call timeout plus a minute into `*_indeterminate`. There
is no window in which a delivered message has no row. This is the exact failure a public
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

Found means promote to `<step>_sent` with the discovered id and **no second send**. Not found
after **3 verification attempts spanning at least 30 minutes** means retry exactly once. A
second timeout on the retry halts the lead with `sequence:indeterminate` and pages a human. It
never tries a third time.

### 5.6 The nine stop rules

Evaluated at the tick **and re-evaluated immediately before every write**, because a reply can
land in the seconds between (note 03 §(c.6)).

| # | Rule | Signal | Effect |
|---|---|---|---|
| 1 | **Reply** | any message on the seat with `is_sender == false` and `message_type` in {`MESSAGE`, `INMAIL_REPLY`} resolving to a non-terminal lead | `replied`, stop sending, write the reply to Attio, Slack ping |
| 2 | **Accepted then replied** | same rule. **An accept alone is explicitly not a reply**, which is already how `events.py` treats `connection_request_accepted` | no `last_replied`, no `replies` bump on the accept |
| 3 | **Reply to a pending invitation** | same rule, arriving in `invite_sent` or `accept_window_closed`. Unipile documents that a chat is created in this case without an accept | `replied`. **Crucially the later accept must not then trigger m1** |
| 4 | **Stop words** | case-insensitive, word-boundary match on the reply body: `stop`, `unsubscribe`, `remove me`, `take me off`, `do not contact`, `stop contacting` | `do_not_contact = true` on the person, enrollment `Unsubscribed`. LinkedIn has no unsubscribe mechanism, so this is our own courtesy rule on top of rule 1 |
| 5 | **`do_not_contact`** | the Attio checkbox, checked at fill and again at tick | never send; `Never sent` if no touch yet |
| 6 | **Bounce equivalents** | `errors/resource_not_found` / 404 on the profile, `errors/blocked_recipient`, `errors/user_unreachable`, `errors/invalid_recipient`, `errors/resource_access_restricted`, `errors/cannot_invite_attendee`, and `errors/no_connection_with_recipient` **after** a claimed accept | terminate the lead, never retry. `no_connection_with_recipient` additionally means the accept detection was wrong: revert to `invite_sent` once, then terminate |
| 7 | **Copy failure** | `400 errors/too_many_characters`, `422 errors/invalid_message` | halt the **campaign**, not the lead. Every lead would hit it |
| 8 | **Seat halt** | `checkpoint`, `account_restricted`, `account_disconnected`, the v2 `account.status.disconnected`/`.errored` webhook, or repeated 429 | halt that seat's lane, page a human, **no automatic retry ever**. Non-terminal leads to `paused_seat_halted` / Attio `Paused`, `next_due_at` **frozen** |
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

### 5.8 Dangerous behaviours not to port

Five from YALC, each with the line that causes it (note 03 §(a.4)):

| # | Behaviour | Why it is dangerous | Our fix |
|---|---|---|---|
| 1 | The `catch` block reverts a pending state to the prior state on **any** error, including a 504 | A timeout that actually delivered is rolled back to "not sent" and the next run sends again. This is the observed double-send | openclaw's third path: `indeterminate`, charge the budget, verify before retry |
| 2 | `isToday()` compares UTC date strings while the send window is seat-local | The daily budget rolls at UTC midnight, mid-afternoon for a US seat | Roll at local midnight |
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
| 1 | **`network_distance == FIRST_DEGREE` from a direct profile fetch** (`GET /v2/{account_id}/users/{user_id}`) | LinkedIn's own relationship state, read live, not a diff against a cached list. The strongest single-call confirmation | Costs a profile fetch from the metered pool. Use `notify: false` so it is not spent as a second visible profile view |
| 2 | **The relations list diffed against our own sent-invitation record** (`GET /v2/{account_id}/users/me/relations`) | The standard method, and what the most-starred public Unipile campaign engine actually ships | Cursor-only pagination, and **the endpoint Unipile attaches a disconnection warning to** |
| 3 | **`relation.new` webhook** | Free, no call | **An accelerator, never a replacement.** It is Unipile's own background poll re-surfaced to us, with a documented ceiling of up to 8 hours on v1 and an undocumented interval on v2 |
| 4 | **Disappearance from the sent-invitations list** | Cheap | **Weakest alone.** Disappearance does not distinguish accept from reject from expiry from withdrawal. Use it only as a trigger to run source 1 or 2 on that person |
| 5 | **`message.new` on a note-carrying invitation** | Real-time and free | Only covers the four `note` campaigns, and **a recipient can reply to the note without accepting**, so a chat existing is not proof of a connection. Confirm with source 1 before branching |

**The rule that falls out, and it is invariant I16:** no state is written only by a webhook path,
and the engine must be correct if every webhook is lost (note 05 §5.3; note 04 §3.5).

**A fact worth stating plainly, because it removes most of the pressure from this whole section.**
`relation.new` is **not a push from LinkedIn**. Unipile's own words: *"this webhook is not
real-time, as LinkedIn does not support real-time events for this action. We poll the relation
list at random intervals... the webhook event may be triggered up to 8 hours after the connection
is accepted."* We pay for Unipile's polling latency either way (note 05 §1.4).

**And one that should stop anyone designing around the webhook on v2:** the v2 accept-detection
guide **silently drops the 8-hour claim and drops the webhook method entirely**, listing only two
methods, while `relation.new` is still a live v2 event type. Both read 2026-09-17 (note 05 §1.4;
note 03 §(a) finding 3).

### 6.2 Poll cadences, under Unipile's limits

| Poll | Cadence | The constraint it respects | Source |
|---|---|---|---|
| **Relations** | **Every 4 hours per seat, at a randomised offset, first page only unless the cursor moved** | v2: relations come *"in batches of 500, with a limit on the number of calls per hour, for example, a maximum of 4 calls per hour, depending on the account. **This may result in disconnection for some accounts**"*. v1, as a behavioural rule: *"we do not recommend polling every hour or at fixed times, such as 8:00 AM daily"*. Unipile's account-lifecycle page lists non-randomised relation polling as a **documented cause of disconnection** | note 05 §1.1, §5.2; note 02 §(d) |
| **Sent invitations** | **Hourly at a randomised offset** | **Neither Unipile warning names this endpoint.** Unlisted routes fall under the v1 catch-all of 100 per day per account, so 24 calls is 24% of that budget. **This is a deliberate divergence from note 05 §5.2**, which puts it on the same 4-hour cadence as relations; **followed note 02 §(c.3)**, because the hourly poll is what shrinks the human blind window from four hours to one, and it is a different endpoint from the one carrying the disconnection warning | note 02 §(c.3) over note 05 §5.2 |
| **Chats and messages** | **Hourly, with `after: <last-seen-timestamp>` rather than paging the whole inbox** | Messaging has its own separate rate budget. **Note 05 §5.2 recommends every 15 to 30 minutes; followed note 02 §(d)'s hourly**, because the message poll now also carries the human-accounting job and shares the governor's poll budget, and `message.new` is the accelerator that makes an hour acceptable | note 02 §(d) over note 05 §5.2 |
| **Account health** | On the 4-hour poll, plus **hourly as a backstop for `disconnected`**, because v2 webhooks retry only twice | note 01 §"Alerts" | note 01 |

**First page only, unless the cursor moved.** If the first page of relations returns nothing new
since the last poll, stop. Do not walk the full cursor chain every cycle. Page deeper only when
the diff shows more new relations than one page can hold, which at our volumes will be rare
(note 05 §5.2).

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

**Transport facts, and the one that is contested.** v2 signs with
`unipile-signature: t=<unix_ts>,v0=<hex_hmac_sha256>` over `${timestamp}.${raw_body}`, verified
with a constant-time compare **against the raw bytes before JSON parsing** (whitespace changes,
key reordering or re-serialising break it), with a 300-second timestamp-age window in Unipile's
own sample. v1 is a plain shared-secret header, no signature (note 05 §3; note 04 §3.5).

The ack budget and retry ladder are **contested between three Unipile surfaces**: the reliability
file records 5 seconds and two retries at 2s and 12s; a direct re-read of the same page on
2026-09-17 shows only *"quickly return a successful status code (2xx) prior to any complex
logic"* with no numbers; the v1 page says 30 seconds and five retries; the marketing page claims
five with exponential backoff and a 30-day replayable log. **Assume the strictest (5 seconds, two
retries) and then make the system not care**, which invariant I16 already does. Settle it by
sending a test event to a deliberately slow endpoint and reading the dashboard's delivery log:
a 20-minute experiment on day one (note 04 §3.5, §12; note 05 §3).

**There is no resend or replay action.** `GET /v2/webhooks/conversations/` is real and readable
(filterable by `endpoint_id`, and by `event_id`, returning `http_status`, `response_body`,
`first_attempt`, `created_at`, `event_type` per attempt), which is enough to **measure** webhook
loss. But no endpoint to re-trigger a past delivery was found anywhere in the reference or
guides. **A missed event is recovered by our own poll or not at all** (note 05 §3, §6.1).

### 6.4 The join, by `provider_id`

| Identifier | What it is | Where it appears | Safe as a key? |
|---|---|---|---|
| **Provider internal id** (`provider_id`, `sender_id`, `attendee_provider_id`, relation `user.id`, `invited_user_id`) | LinkedIn's own internal member id, `ACoAAA...` (Classic) or `ADoAAA...` (newer) | `UserProfile.provider_id`, `Message.sender_id`, `Chat.attendee_provider_id`, `RelationRequest.user.id`, `UserRelation.user.id` | **Yes, within one LinkedIn product. This is the join key** |
| **Public identifier** | the vanity slug, e.g. `satyanadella` | `UserProfile.public_identifier`, `RelationRequest.user.public_identifier` | **No.** Stable only while the person keeps that URL, and users can change it |
| **Member URN** | a legacy numeric id | `UserProfile.member_urn`, confirmed on v1, **not confirmed on v2** | Not confirmed present on every object |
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
| **Message received** | `Message.id` (v2) / `message_id` (v1) | Not the `(chat_id, timestamp)` pair: two messages can share a timestamp at second-level ISO precision. Unipile's own words: the message id *"can be used to prevent duplicate entries"* | note 05 §5.4; note 03 §(b.5) |
| **Our own sent message** | **none provided by Unipile.** The outbox pattern is the whole guarantee | See section 5.5 | note 05 §5.4 |
| **Attio activity row** | `content` where there is one, `event_type` plus `occurred_at` for the blank events | The current `linkedin_activities` schema has nowhere to persist a provider id (open decision D8) | note 03 §(c.3) |

**Retention:** keep seen event ids for at least a day, not just the 14-second v2 retry ladder, so
a redelivery after our own downtime is still caught (note 05 §5.4).

### 6.6 Measuring lag and loss, from day one

Nobody in the public record has ever published a measured `relation.new` lag. This is the single
largest unknown in the build and it is now ours to measure (note 05 §5.5; note 03 §(e)1;
prior-art §(g)4; note 02 §(g)1).

| Metric | How | Source |
|---|---|---|
| **Accept lag** | Log **both** `webhook_seen_at` and `poll_confirmed_at` per accept, even when they agree. `accept_lag = min(the two) - invite_sent_at`. Store `relation_created_at` (the relation's own `created_at`, a number) alongside, so the true accept time survives an 8-hour delay | note 05 §5.5; note 03 §(b.2) |
| **Webhook loss rate** | `(accepts confirmed only by poll) / (all accepts confirmed)`, where "only by poll" means no `relation.new` arrived within 24 hours of the poll's confirmation | note 05 §5.5 |
| **Loss versus our own failure** | Cross-check against `GET /v2/webhooks/conversations/?event_id=...`, which distinguishes *"Unipile never sent it"* from *"Unipile sent it and our endpoint failed to ack"* (the latter shows a non-2xx `http_status`) | note 05 §5.5 |
| **Ack headroom** | Log every webhook delivery we receive, successful or not, with its `event.id`, `type`, `account_id`, our processing outcome, and processing latency. **This is the dataset that answers "is the 5-second ack window actually enough for us" before it becomes an outage** | note 05 §5.5 |
| **Publish it** | The first 200 accepts, as a p50 and p95, in the daily report and then in this file. **Until it exists, no due-step computation may depend on the webhook** | note 03 §(e)1 |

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
| **The human's own message** | `is_sender == true` and `message_id` is **not** in our outbox | **Treat exactly like a reply: cancel every remaining scheduled step for that enrollment.** A human has personally engaged; a scripted follow-up on top of it is worse than sending nothing |
| The human's hand-sent invitation | An `observed_invitation` row with `our_action_id` null | Counts against the seat's weekly budget as a `source='human'` action row |

**The naive version of this check is a real bug in the prior art**: comparing only "is the sender
our own account" and ignoring every such event would also suppress a genuine manual message from
triggering the stop. The ledger-based check is not *"is this from our account"* but *"is this a
`message_id` we ourselves generated"* (note 06 §4).

**And the mirror-image case for invitations:** attribution is an exact join on `invited_user_id`
against our own send log, never a timing heuristic. An invitation we cannot join to one of our
sends was sent by a human (note 02 §(c.2)).

**What remains genuinely unobservable, and the honest price of it.** An invitation sent and
accepted inside the same poll hour is never seen at all. Relations cannot patch the gap: a new
connection we never invited could be the human's own outbound invitation that was accepted, or an
inbound invitation the human accepted, and those spend different budgets. **There is no query
that closes this.** So do not engineer around it, reserve for it:
`machine_allowance = seat_weekly_ceiling - human_invites_observed - human_reserve`, with
`human_reserve` a flat 8 of the 80, in the config, with a comment saying exactly that
(note 02 §(c.3)).

---

## 7 · Messaging and copy

All of this section is note 06 unless stated otherwise.

### 7.1 Send operations

| Step | Call | Body | Note |
|---|---|---|---|
| **Invitation** | `POST /v2/{account_id}/users/me/relation-requests` | `user_id` = the `ACo...`/`ADo...` provider id from the preceding profile fetch, **never a public identifier or a profile URL**; `message` omitted entirely for `no-note` variants, present and rendered for `note` variants | **Omitting the field is not the same as sending an empty string.** There is no separate "send blank" flag |
| **Message 1** (new chat) | `POST /v2/{account_id}/inboxes/{inbox_id}/chats/send`, `inbox_id` e.g. `CLASSIC_PRIMARY` | `users_ids` = the same provider id, `text` = rendered message 1 | **LinkedIn needs the inbox-aware endpoint, not the generic Start a Chat.** Both take nearly identical bodies and both appear in the docs' general messaging guide before the LinkedIn-specific page clarifies the split. This is a real implementation trap |
| **Messages 2 and 3** | `POST /v2/{account_id}/chats/{chat_id}/messages/send` | `text` = rendered message, no `quote_id`, no attachments | Unipile's own advice: *"If you have the choice, always prefer the usage of `chat_id`"* |
| **Withdraw** | `POST /v2/{account_id}/users/me/relation-requests/{request_id}/cancel` (v1: `DELETE /api/v1/users/invite/sent/{invitation_id}`) | the id from the send response, or `items[].id` from the pending list | note 03 §(b.6) |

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

**Two Unipile pages disagree with each other on the free-account note limit** (the v2
manage-invitations page says about 150/week and 5 custom-message invites a month; the v2
provider-limits page says about 15 a week with a 200-character note, or 150 without). Our seats
should be paid so neither binds, but it is a clean example of why **no governor number should
ever come from a single Unipile page** (note 03 §(b.1), open question 3).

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
| **Sales, content** | Only `{{first_name}}` and `{{company_name}}` vary; every other word is byte-identical across the campaign | **2 to 3 pre-approved, meaning-preserving opener and closer variants per message slot** (request note, m1, m2, m3), assigned **deterministically** by a hash of the lead id modulo the variant count, so the same lead gets the same variant on a retry and the assignment is reproducible for review | note 06 §3, §6 |

Two rules on the variants themselves: each must pass the same voice rules
(`outreach-copy-principles.md`, the `human-copy` skill) and go through the same per-campaign
approval in the Google Doc that the single version does today. **Timing variation layers on top;
it does not replace text variation**, because the two protect against different detectors
(note 06 §3).

**Open: how many variants is enough.** The 2 to 3 is a starting point, not a researched optimum;
no source ties a variant count to a fingerprint-detection outcome (open decision D9).

### 7.5 Timing

| Rule | Value | Evidence | Source |
|---|---|---|---|
| **Message 1 delay after accept detection** | **Randomised 10 to 90 minutes, as a floor.** Treat 1 to 4 hours as an easy future tuning knob | No Unipile or LinkedIn documentation addresses this at all; it is purely a human-perception question. Every practitioner source found says instant sends read as bot behaviour: *"Stop sending DMs the second someone accepts your connection request... They immediately assume you're a bot. Just wait a few hours. Or maybe send it the next day."* **No source found recommends sending instantly** | note 06 §5 |
| **Where it binds hardest** | **The four `note` campaigns.** They detect an accept in real time via `message.new`, so without an artificial delay message 1 could land in seconds. The four `no-note` campaigns already inherit up to an 8-hour random lag from Unipile's own polling, which produces the "not instant" effect for free | | note 06 §5 |
| **Business hours** | **Gate every write on the intersection of the seat's own window and the lead's local 09:00 to 18:00 Mon to Fri**, derived from the lead's known US state via a state-to-IANA lookup. Queue to the next day that intersection exists rather than sending in a window that satisfies only one side | Five independent 2026 analyses agree recipient-local beats sender-local for reply rate, and that off-hours sends carry a secondary, unquantified automation-detection risk. LinkedInsider: *"LinkedIn does not publish an enforcement policy tied specifically to send times. The practical risk is that out-of-hours sends... produce activity patterns that resemble automated bulk operations"* | note 06 §5 |
| **Follow-up gaps** | **3 and 7 business days**, not calendar days | A calendar gap can land message 2 on a Saturday, forcing a choice between a weekend send and a silent 1 to 2 day drift. Counting in business days keeps every follow-up Monday to Friday by construction | note 06 §5; note 03 §(c.1) |

**The one real reconciliation in this section.** Note 03 §(c.1) says delays are counted **in the
seat's timezone, never the lead's**, because we do not know the lead's timezone and Unipile does
not supply one. Note 06 §5 wants the *send window* gated on the **intersection** of the seat's
window and the lead's local hours, derived from the lead's US state, which we do hold in Attio.
**These are not in conflict once separated: the delay arithmetic is seat-local; the sendability
gate is the intersection.** This PRD follows both, split that way. **The intersection logic does
not exist anywhere in the repo today and is new scope for the governor** (note 06 §5), and it is
the one place where a slot drawn from the seat's day plan can be skipped because the lead's own
window has already closed. In that case the slot is released, not consumed, and the step is late,
never re-anchored (note 03 §(c.4)).

**A seat in Eastern time messaging a lead in Pacific time has roughly a four-hour overlap**
(the seat's noon to 4pm is the lead's 9am to 1pm); a seat and lead in the same zone overlap
fully. At 16 invitations a day against a four-hour worst-case overlap the slot plan still fits,
but the day plan should draw its slots inside the **narrowest** intersection the day's queue
actually needs, not the widest (note 06 §5, this PRD's inference from note 02 §(e.4)).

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
| **Positive tag** | `contact_status = Replied - positive` | nothing; only this person is marked | `interest_status = Interested`; `outcome = Replied - positive` | the reply row already covers it | Live, plus the shared `_engage` tail: an Attio task and a Slack DM, the same function the email path uses, so the channels cannot drift on what "positive" means. **On Unipile, nothing classifies sentiment for us (open decision D6)** |
| **Stopped** (seat halt, restriction) | nothing automatic | **`sweep_state = Blocked`** if the halt is account-wide and human-confirmed as a restriction. **The one write a human makes by hand**, matching the existing `Blocked` precedent (highest precedence, never auto-overwritten) | `outcome` unchanged, stays Active. A seat-level halt is an operational pause, not per-enrollment state | none | **Designed, not built.** No event today writes a seat-level halt into Attio |
| **Withdrawn** | nothing | nothing | `outcome = Completed - no reply`, `step_reached = invite_withdrawn` (note 03 §(c.3)). **Note 07 §3.2 proposes a sixth outcome value `Withdrawn` instead; open decision D7** | `connection_request_withdrawn` | **Not built.** No withdraw call exists in the current provider or event map |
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
**On Unipile there is a better source and it is the one to use:** `li_observed_invitations` rows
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
| Route | rows by niche, sub-niche, level, persona, use case, plus channel. Live-FALSE rows never route |
| Hooks | identical: Sonnet writes, Opus judges, Luka sees the first two batches. Message 1 opens `{{first_name}}, {{outreach_hook}}` on podcast and mentorship |
| Dispatch | provider **per campaign row from its channel**, never from `SENDING_PROVIDER`. Enrollments carry provider, channel and the campaign id; a failed push rolls back |
| Pre-flight | campaign live, seat assigned, profile URL, not already enrolled, hook gate. **Plus, new on Unipile: the no-brace gate, the note-length gate, and a governor `peek` that refuses a push the seat cannot possibly pace today** |
| Pacing | **This is what changes.** HeyReach paced per seat and we loaded the day's quota. Unipile does not pace at all: *"We don't enforce any limits on our side."* **Our governor is the pacer**, and dispatch loads the queue while the tick meters it out |
| Events | Unipile webhooks through the same Vercel proxy to the same Lambda to Attio, same lifecycle map |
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
> `<pct>`%, under the 20% stop floor. Daily cap held at current level, no further increase, pending
> review. This does not halt sending by itself, only blocks a ramp step, but two consecutive weeks
> under 20% escalates to a full halt.

**Two-seat incident, escalating to an all-seats halt:**
> :sos: LinkedIn engine, the same signal (`<signal>`) fired on two seats within 24h: `<seat_a>`,
> `<seat_b>`. All LinkedIn seats halted automatically pending a shared-cause check (Unipile status,
> proxy, webhook delivery). <@Luka>: this needs a human call before anything resumes.

**Ramp step passed** (a deliberate positive signal, not only bad news):
> :white_check_mark: LinkedIn engine, seat `<seat_name>` cleared ramp step `<step>` (`<n>`/day,
> accept rate `<pct>`%, zero checkpoints in 7 days). Cap raised to `<next_n>`/day starting tomorrow.

### 9.5 The rollout gate table

Every gate is a **pass** condition to advance and a **fail** condition to freeze or roll back.
Nothing compresses the ramp below what the post-incident ramp already requires, because a
throwaway seat's first exposure to automation is not different in kind from a seat resuming after
an incident (note 07 §4).

| Stage | Seat(s) | Volume | Duration | Pass gate to advance | Fail / stop |
|---|---|---|---|---|---|
| **Week 1** | Mahan's throwaway | **5 invites/day.** Reads and profile fetches unrestricted; **no messages sent yet** | 7 days | Zero checkpoints. Webhook and relation-poll delivery loss under 5%. **Accept lag measured and logged**, even with no threshold yet, because no p50 or p95 for it exists anywhere in the public record | Any checkpoint of any of the five types. Any 429 or 422. Status flips to `disconnected` or `errored`. Any visible LinkedIn banner |
| **Weeks 2 to 3** | Mahan's throwaway | **8 then 12/day**, ramping inside the period, never resetting to 5 between days (note 02's W2/W3 numbers; **note 07 §4 says "10 to 15/day" and this PRD follows note 02**, section 2.3) | 14 days | Rolling accept rate at or above 25% for the period. Zero checkpoints across the full 14 days. Pending invitations under 250 (the alarm threshold) | Accept rate under 20% at any point: immediate freeze at current volume, no further ramp until it recovers. Any checkpoint: immediate full stop, restart at week 1. Pending invitations over 350 |
| **Week 4** | Mahan's **real** seat joins; the throwaway is retired or kept as a permanent low-volume canary | Mahan's real seat starts at **8/day**, skipping the throwaway's zero-send week, because this is an existing active account with real connection history, not a dormant or brand-new one (Unipile's *"fewer than ~150 connections may experience delivery issues"* caution does not apply to a working daily driver) | 14 days | Accept rate at or above 25%, zero checkpoints, for the full 14 days, **on Mahan's real seat specifically.** The throwaway's health does not substitute for the real seat's own track record | Any checkpoint or restriction on Mahan's real seat: the full incident runbook, not a quiet ramp-back |
| **Weeks 6 to 8** | Mahan's real seat ramps to **16/day** (the governor's steady band). **Luka's seat is connected to Unipile in parallel but stays on reads and engagement only, no automated sends**, starting its own week-1 clock | 2 to 3 weeks, overlapping | Mahan's seat holds 16/day with accept rate at or above 25% and zero checkpoints for **2 consecutive weeks**. Luka's seat passes its own week-1 read-only gate | Same as above for Mahan. **For Luka's seat: any checkpoint during the read-only phase pauses the whole migration off HeyReach**, because it means the account itself, not the automation, is the sensitive one |
| **Luka leaves HeyReach** | Luka's seat | Starts at **8/day**, Mahan's proven ramp entry point, **not at HeyReach's prior 40/day**, because volume history under one vendor does not transfer to a new one | | Only after Mahan's real seat has held the steady band for at least 2 consecutive weeks, since this is the point where Luka's own outbound stops flowing through a proven vendor | Same stop conditions, **plus: HeyReach campaigns for Luka's seat are paused, not deleted**, until the engine has run Luka's real volume cleanly for at least 2 weeks, so a rollback costs one re-activation |
| **Seats 4 and 5** | Two or three more team accounts | Each new seat runs its **own** full ramp from week 1, in parallel with the others but **never skipping a tier because an earlier seat proved clean** | Staggered by team availability, not gated on a calendar | | Every stop condition above, **evaluated per seat, never pooled**: one seat's incident never resumes another seat's ramp early to compensate |

**Explicit stop conditions, at every stage without exception** (note 07 §4):

- Any checkpoint on any seat: halt that seat.
- Accept rate under 20% rolling 30 days on any seat: freeze that seat's cap, do not advance the
  ramp, escalate to human review if it does not recover within 7 days. **Under 15%: halt**
  (note 02 §(e.1) trigger 6).
- Any restriction of any of the four classes on any seat: full incident runbook, restart that
  seat's ramp at week 1.
- Pending invitations on any seat over **350**: stop sending on that seat until the withdrawal job
  has run and the pile is back under 250.
- The same signal firing on two or more seats within 24 hours: halt all seats.

### 9.6 Compliance and data, in one screen

| Point | Position | Source |
|---|---|---|
| LinkedIn's User Agreement | The automation clause prohibits the **activity**, not the business model. **Nothing in it is conditioned on commercial intent, resale or scale.** Internal use is not an exemption | note 07 §5.1 |
| What internal use does change | No secondary customer risk: a commercial tool carries the detection exposure of every customer's account at once, ours carries our own 2 to 5 seats. **The blast radius changes; the per-seat probability does not** | note 07 §5.1 |
| The one-account-per-person rule | Still applies to Luka and Mahan personally. Internal use creates no special-purpose account exemption | note 07 §5.1 |
| Data minimisation | **Store what the outreach and the safety governor actually use, and nothing collected only because it was available.** Keep: the profile URL, the event type and timestamp of each touch, message content sent or received, the accept fact. **Do not add** connection count, mutual connections or post history just because Unipile can return them. A fixed, named field list, not "whatever the vendor gives us" | note 07 §5.2 |
| GDPR for US leads | The ICP is US property management, so the territorial trigger mostly does not apply. For an EU-resident contact, the same legitimate-interest basis that governs our email outreach applies identically. **The LinkedIn-specific risk is in the collection method, not the storage**, and this engine sources contacts from Attio rather than scraping LinkedIn's graph, so that exposure is avoided by construction | note 07 §5.3 |
| Retention | Activity rows and enrollment history are audit trail; keep them. A person with no reply and no meeting across 12 to 24 months of combined outreach is an archival candidate. **`do_not_contact` and opt-out records are kept indefinitely**, so a person who objected is never re-enrolled years later because their record was archived and lost its flag | note 07 §5.4 |

---

## 10 · Build plan for the swarm

Twelve work packages in dependency order. **The governor is first and is fully testable with no
network at all**, which is the point: the component where a bug costs a seat gets built and proved
before anything can reach LinkedIn.

Specs below mirror the shape in `context/process/wp-specs.json` (`wp`, `title`, `scope`,
`files_allowed`, `acceptance`, `constraints`, `apply_allowed`) so a session can relaunch any
package without re-deriving it. Every package obeys the ledger law and the swarm guardrails in
`09-agent-operator.md`: batches of 25, dry run is the default, `--apply` only where the day's go
is recorded in `loop-ledger.md`, secrets from `.env` and never printed, reports under
`tools/<tool>/runs/` and committed.

### 10.1 Dependency order and estimates

| WP | Title | Depends on | Network needed? | Days |
|---|---|---|---|---|
| **WPU1** | The governor, pure and offline | none | **no** | 3.0 |
| **WPU2** | `Store`: `MemoryStore`, `DynamoStore`, and the contract test | none (parallel with WPU1) | DynamoDB only for the contract test's second half | 1.5 |
| **WPU3** | `UnipileTransport`, `FakeUnipile`, the fixture set, the error taxonomy | none (parallel) | **no** | 2.0 |
| **WPU4** | The sequence engine: states, due-step, write-ahead, verifier, stop rules | WPU1, WPU2, WPU3 | **no** | 3.0 |
| **WPU5** | Detection: the three polls, the reconciler, the high-water-mark table | WPU2, WPU3 | **no** | 2.0 |
| **WPU6** | Webhook ingress: signature, dedupe, deferral | WPU2, WPU3 | **no** | 1.0 |
| **WPU7** | Seat lifecycle, checkpoints, and the `control` CLI | WPU1, WPU2 | **no** | 1.5 |
| **WPU8** | Copy rendering, the no-brace gate, variants, the Attio mirror | WPU4 | **no** | 1.5 |
| **WPU9** | `UnipileProvider`: the `SendingProvider` facade, registry, pre-flight and dispatch wiring | WPU4, WPU5, WPU8 | **no** | 2.0 |
| **WPU10** | Ledger, per-tick S3 report, the committed daily roll-up, Slack | WPU1, WPU4 | **no** | 1.0 |
| **WPU11** | `deploy.sh`, IAM, four schedules, `--smoke` | WPU1 to WPU10 | **yes**, AWS | 1.5 |
| **WPU12** | Canary operations: connect the throwaway seat, run the 48-hour test list, publish the measurements | WPU11 | **yes**, Unipile | 2.0 build, then calendar |
| | **Total engineering** | | | **22.0** |

**Calendar, not effort.** WPU1 to WPU3 run in parallel in one wave, then WPU4 to WPU7 in a second,
then WPU8 to WPU10 in a third, then WPU11 and WPU12. **With the swarm running each wave in
parallel that is roughly 5 to 7 working sessions of build**, followed by the rollout calendar in
section 9.5, which is 6 to 8 weeks and is not compressible. This lands inside the 15 to 22 day
parity estimate the reliability file gave, with the 3 to 5 day reduction the prior art buys
(prior-art §(a)).

### 10.2 The specs

```
WPU1
  title:  The governor, pure and offline
  scope:  Create tools/linkedin/ as a self-contained tool with its own CLAUDE.md and one row in
          tools/README.md. Implement governor.py exactly to section 2.3 and note 02 section (e):
          peek() and reserve() over one decide() body, six gate groups in the stated order, the
          three verdicts allow/defer/halt, the closed govern: reason and flag vocabularies in
          tools/linkedin/reasons.py, the day-plan draw (cap drawn 80 to 100 percent of day_max,
          window open and close jittered, slots drawn then min-gap-swept then persisted, the
          random seed recorded), the seat-local business-hours and holiday gate walking one
          minute at a time over an eight-day horizon, the rolling 24-hour and 7-day sums computed
          from timestamped action rows and never from day buckets, the human_reserve subtraction,
          the ramp stage caps 5/8/12/16, the accept-rate floor with its 30-invite denominator and
          its ramp exemption, the 90-second minimum gap, the 5x penalty cost with the 120-second
          spacing bonus, and the lease acquire/release with a monotonic fence token. Every
          function takes `now` as a parameter; nothing reads the clock. Every randomisation draws
          from a seeded generator recorded in the day plan. Reuse tools/ingest/ledger.py and
          report.py unchanged, as tools/finder already does.
  files_allowed: ["tools/linkedin/", "tools/README.md"]
  acceptance:
    - "python3 -m tools.linkedin.test_governor  # all green, no network"
    - "Every invariant I1 to I12 has at least one named test asserting it"
    - "The whole-week frozen-clock simulation (note 02 f.9) passes and is byte-identical on a replay with the same seed"
    - "reserve() called 10000 times against drawn_cap=16 produces exactly 16 reserved rows, 10000 decision rows, and is bounded by count not by wall time (proved with the clock frozen)"
    - "The same test with a deliberately slow store still produces exactly 16"
    - "Freezing the clock at 23:59 and 00:01 UTC on the same seat-local day gives an identical 7-day rolling sum"
    - "A seat in America/Los_Angeles with 16 sends and the clock advanced to 17:01 Pacific still reads 16 and returns govern:day_cap_spent"
    - "Creating a seat with timezone 'UTC+2' raises; 'Europe/Paris' does not"
    - "Spring-forward and fall-back days each produce exactly one day_plan row"
    - "Two threads calling reserve() 100 times each against drawn_cap=16 produce exactly 16 reserved rows, over 50 repeats"
    - "A holder whose lease expired and whose fence token moved has its late write rejected, not applied"
    - "Two concurrent reads do overlap (serialising reads is a throughput bug, not safety)"
    - "arrived == passed + stopped on the govern stage in every test"
  constraints:
    - "No network, no clock reads, no os.environ reads inside the governor"
    - "No day buckets anywhere. Windows are summed from timestamped rows"
    - "A new way to defer means adding the code to reasons.py FIRST; an unknown code raises LedgerError"
    - "Attribute openclaw-unipile (MIT) and YALC (MIT) in a module comment; the printing-press counting model is an idea, not code, so nothing attaches"
    - "Do not port: YALC's UTC isToday, its fail-open blocklist, its constant pace delay, its catch-block revert on timeout"
  apply_allowed: false
```

```
WPU2
  title:  Store: MemoryStore, DynamoStore, and the contract test
  scope:  Implement tools/linkedin/store.py with exactly seven operations: get, put_if_absent,
          update_if, add_if_under, transact, query_index, scan. Two implementations, MemoryStore
          and DynamoStore. Define the nine tables and three GSIs of section 3.3 as data, in one
          module, so deploy.sh and the stores read the same definition. The contract test is the
          deliverable: ONE scenario matrix runs against both stores and MemoryStore must reject
          exactly what DynamoDB rejects. Without that, offline tests are theatre.
  files_allowed: ["tools/linkedin/store.py", "tools/linkedin/tables.py", "tools/linkedin/test_store.py"]
  acceptance:
    - "python3 -m tools.linkedin.test_store             # MemoryStore, no network, all green"
    - "python3 -m tools.linkedin.test_store --dynamo    # same matrix against a scratch table set"
    - "put_if_absent on an existing key raises the same error type in both stores"
    - "add_if_under at the cap raises in both; at cap-1 succeeds in both"
    - "transact is all-or-nothing in both"
    - "update_if with a stale fence token fails in both"
  constraints:
    - "No operation beyond the seven. A store method the engine does not need is a store method that will be misused"
    - "The table definitions live in exactly one place"
  apply_allowed: false
```

```
WPU3
  title:  UnipileTransport, FakeUnipile, the fixture set, the error taxonomy
  scope:  Implement tools/linkedin/unipile.py as raw urllib against Unipile v2 (no SDK: the
          Python SDK is generated, beta-only and not on PyPI). Methods: get_profile,
          send_invitation, withdraw_invitation, list_sent_invitations, list_relations,
          start_chat_from_inbox, send_message, list_chats, list_chat_messages, get_account,
          list_accounts. Implement tools/linkedin/errors.py with the full RFC 7807 type table
          from note 01 section 3.1 plus the 422 sub-type table from note 03 section (a.3), mapping
          each to one of a closed UnipileErrorCode set and to one of four control-flow classes:
          definite-failure, indeterminate, halt-the-lead, halt-the-seat. isIndeterminateSend is
          deliberately narrow: only errors/request_timeout or HTTP 504, and ONLY on write
          categories. Implement FakeUnipile replaying JSON fixtures from tools/linkedin/fixtures/
          and able to be told to fail with any fixture error.
  files_allowed: ["tools/linkedin/unipile.py", "tools/linkedin/errors.py", "tools/linkedin/fake_unipile.py", "tools/linkedin/fixtures/", "tools/linkedin/test_errors.py"]
  acceptance:
    - "python3 -m tools.linkedin.test_errors  # every documented type maps to exactly one class"
    - "A 504 on a write classifies indeterminate; a 504 on profile_read classifies as an ordinary failure with cost 0"
    - "errors/cannot_resend_yet classifies halt-the-lead (per-target), errors/limit_exceeded classifies halt-the-seat-week"
    - "Every fixture file loads and every fixture is referenced by at least one test"
  constraints:
    - "No retries inside the transport. Retry policy belongs to the engine"
    - "The Unipile key and the signature value are never logged"
    - "Log the invite response's optional `usage` percentage unconditionally from the first send"
    - "Pin the 422 sub-type question open: the first real 422 from a live seat gets captured into a fixture before either reading is trusted"
  apply_allowed: false
```

```
WPU4
  title:  The sequence engine
  scope:  Implement tools/linkedin/sequence.py to section 5: the sequence YAML loader with its six
          pre-flight rules, the per-lead state set, the transition table, due_at() counting forward
          in business days in the seat's timezone with the time of day preserved and the window
          boundary jittered 0 to 45 minutes, the daily budget rolling at seat-local midnight, the
          five-step write-ahead with its three outcomes, the crash sweep of *_sending rows older
          than the call timeout, the verify-before-retry table (3 attempts over at least 30
          minutes, then exactly one retry, then sequence:indeterminate and a page), the nine stop
          rules re-evaluated immediately before every write, and the duplicate-provider_id rule
          the planner cannot see.
  files_allowed: ["tools/linkedin/sequence.py", "tools/linkedin/schedule.py", "tools/linkedin/tick.py", "tools/linkedin/reasons.py", "tools/linkedin/test_sequence.py", "tools/linkedin/fixtures/"]
  acceptance:
    - "python3 -m tools.linkedin.test_sequence  # no network"
    - "python3 -m tools.linkedin.tick --selftest"
    - "Edge case 1: accept at D9 with window_days=7 -> accept_window_closed at D7 with the enrollment still Active, connected at D9, m1 scheduled for the next open slot. With window_days=1 the sequence does NOT silently end for a D2 accepter"
    - "Edge case 2: no accept by D21 -> exactly one withdraw call, outcome Completed - no reply, step_reached invite_withdrawn, a 21-day re-entry block; 300 leads past the age produce at most 10 withdrawals in one tick"
    - "Edge case 3: reply to the invitation note before accepting -> replied, sending stops, and the later accept does NOT trigger m1. Our own INVITATION message does NOT register as a reply"
    - "Edge case 4: FIRST_DEGREE at pre-flight and 422 already_connected both reach connected with accept_source=already_connected, no invitation budget token consumed on the pre-flight path, no connection_request_sent row"
    - "Edge case 5: two picks resolving to one provider_id -> the second stops sequence:duplicate_profile with Never sent and the ledger balances"
    - "Edge case 6: m2 due Friday 19:30 rolls to Monday 09:00 to 09:45, state unchanged, recorded as a stop not a failure, and the offset differs across two consecutive Mondays"
    - "Edge case 7: a checkpoint with 40 leads mid-sequence -> zero retries, all 40 to paused_seat_halted with Attio Paused, next_due_at FROZEN not advanced; on resume, delays recompute from the ORIGINAL anchors and the resume day sends no more than that day's cap"
    - "Edge case 8: 504 on m2 -> m2_indeterminate, budget charged, no retry this tick; verifier finds the message and promotes with exactly one message on LinkedIn; three failed verifications then one retry then sequence:indeterminate; a kill between the call and the success write is swept to indeterminate on restart"
    - "A note over 300 characters is caught at load; the campaign never goes live; sequence:copy_invalid"
    - "errors/limit_exceeded on an invite stops the seat's invitations for the rolling window while already-connected leads keep receiving messages"
  constraints:
    - "Never call Unipile directly; go through the transport and the governor"
    - "The reply and do_not_contact check FAILS CLOSED"
    - "Due is never re-anchored and never skipped. Lateness is a reported number"
    - "normalizeOutboundText runs before a body is stored, so stored and read-back bodies are byte-comparable"
  apply_allowed: false
```

```
WPU5
  title:  Detection: the three polls, the reconciler, the high-water-mark table
  scope:  Implement tools/linkedin/poll.py to section 6: the hourly invitations-sent fold into
          li_observed_invitations (upsert on (seat_id, invited_user_id), never delete, resolution
          set when a row leaves the pending list), the hourly messages pull with an `after` cursor
          and the is_sender / message_id negative match that identifies a human's hand-sent
          message, the four-hourly relations diff at a randomised offset reading the first page
          only unless the cursor moved, the seat-health refresh, the maybe-sent resolver for
          li_outbox rows in `sending` older than 10 minutes, the due-date drift sweep, and the
          lag and loss instrumentation (webhook_seen_at, poll_confirmed_at, relation_created_at,
          accept_lag, webhook loss rate).
  files_allowed: ["tools/linkedin/poll.py", "tools/linkedin/detect.py", "tools/linkedin/test_poll.py", "tools/linkedin/fixtures/"]
  acceptance:
    - "python3 -m tools.linkedin.test_poll  # no network"
    - "Re-running the same invitation poll writes zero new rows; a poll where 5 of 30 vanished does NOT reduce the count but DOES set resolution on those 5"
    - "30 hand-sent invitations seeded as source=human -> the next 50 reserve() calls all defer with govern:week_budget_spent and next_eligible_at equals the instant the oldest leaves the 7-day window"
    - "With the poll stubbed to lag one hour, the machine's additional sends in that hour are at most 2"
    - "A /messages response with is_sender true on message_ids we never sent lands as source=human message events"
    - "Dropping every webhook for 24 hours and running only the polls recovers the correct accept state"
    - "poll_relations events in any rolling hour never exceed 4"
    - "An accept confirmed by poll with no webhook inside 24 hours is counted in the webhook loss rate"
  constraints:
    - "Polls are budgeted actions and go through the governor with their own cooldowns"
    - "Never walk the full relations cursor chain when the first page shows nothing new"
    - "Branch pagination on the account product; do not assume one style"
    - "li_observed_invitations only grows; first_seen_at is never updated after insert"
  apply_allowed: false
```

```
WPU6
  title:  Webhook ingress
  scope:  Extend the existing Vercel proxy route and tools/ingest/deploy/lambda_handler.py for
          source=unipile, and implement tools/linkedin/events_unipile.py. Order of operations is
          the one already tested for Smartlead: URL token first, raw bytes second, HMAC third,
          json.loads last. Verify unipile-signature: t=,v0= as HMAC-SHA256 over
          `${timestamp}.${raw_body}` with a constant-time compare against the RAW bytes and a
          300-second age check. Dedupe with PutItem ... attribute_not_exists(event_id) IN FRONT OF
          any side-effecting logic. Return 2xx inside the strictest assumed budget (5 seconds) and
          defer all real work. Subscribe to account.status.*, account.locked/unlocked,
          relation.new, message.new.
  files_allowed: ["tools/linkedin/events_unipile.py", "tools/ingest/deploy/lambda_handler.py", "tools/web-uploader/api/webhook.ts", "tools/linkedin/test_events.py", "tools/linkedin/fixtures/"]
  acceptance:
    - "python3 -m tools.linkedin.test_events"
    - "A wrong signature returns 401 and writes nothing"
    - "A body re-serialised before verification returns 401 (proves we verify raw bytes)"
    - "The same event delivered three times produces one state change and two events:duplicate"
    - "A duplicate relation.new does NOT re-trigger a send-message-1 action (the dedupe sits in front of the side effect, not in front of the insert)"
    - "relation.new triggers a profile-fetch confirmation, never a direct state write"
    - "message.new is written straight to the store"
    - "A handler exception past the signature check still returns 200"
  constraints:
    - "No Function URL. Anonymous POSTs to Lambda Function URLs are blocked account-wide; the Vercel proxy is the designed path"
    - "No state is written only by a webhook path"
    - "Re-read Unipile's event-type reference before wiring subscriptions; the list is explicitly versioned and grows"
  apply_allowed: false
```

```
WPU7
  title:  Seat lifecycle, checkpoints, and the control CLI
  scope:  Implement tools/linkedin/seats.py to section 4 (connect via Hosted Auth for the
          throwaway, the cookie path documented but not wired until a daily-driver seat is added,
          proxy country pinned, the two state axes, the transition table, the checkpoint-to-action
          table, the health reads, the seven alerts) and tools/linkedin/control.py as the ONLY
          supported way to touch li_control or a seat's paused flag:
          `control pause|resume|dry-run|seat-pause <id>|seat-resume <id>|halt <id> <reason>|release
          <id> <who> <note>|status`. Un-halt is human-only, records who and why, and always
          returns the seat to ramp stage 1.
  files_allowed: ["tools/linkedin/seats.py", "tools/linkedin/control.py", "tools/linkedin/test_seats.py"]
  acceptance:
    - "python3 -m tools.linkedin.test_seats"
    - "python3 -m tools.linkedin.control status  # prints every seat, both state axes, caps, today's drawn cap, pending count, accept rate"
    - "A checkpoint then a 422 changes state once and keeps the CHECKPOINT as halted_reason"
    - "Every decide() after a halt returns halt before evaluating the clock or the budget"
    - "release() returns the seat as ramping stage 1, never active"
    - "A seat paused more than 5 days resumes into ramping stage 1"
    - "A seat with no writes for more than 5 days moves from active to ramping stage 1 at plan-draw time"
  constraints:
    - "The engine can never clear a kill switch or a halt"
    - "A checkpoint is never solved automatically; the TOTP/Infinite-Login path is not built (open decision D4)"
    - "Reads continue while paused or halted; only writes stop"
  apply_allowed: false
```

```
WPU8
  title:  Copy rendering, the no-brace gate, variants, the Attio mirror
  scope:  Implement tools/linkedin/render.py to section 7.3 and 7.4: the four rendering rules, the
          post-render `\{\{|\}\}` hard gate, the two-point length check (300 at load, 280 at
          pre-flight), normalizeOutboundText, and deterministic variant assignment (hash of person
          id modulo variant count) for the sales and content lanes. Extend copy_doc.py's parser to
          read 2 to 3 opener/closer variants per message slot from the sequences file. Implement
          tools/linkedin/mirror.py writing the section 8.1 transition table through
          tools/ingest/attio.py unchanged.
  files_allowed: ["tools/linkedin/render.py", "tools/linkedin/mirror.py", "tools/ingest/copy_doc.py", "tools/linkedin/test_render.py"]
  acceptance:
    - "python3 -m tools.linkedin.test_render"
    - "python3 -m tools.ingest.test_copy_doc  # still green, 84+ tests"
    - "A missing outreach_hook on podcast/mentorship excludes the person; nothing is sent with an empty clause or a literal brace"
    - "A missing first_name drops the leading clause and capitalises the next word, with no filler"
    - "A missing company_name or sender_first_name excludes the person"
    - "Re-rendering the same lead twice picks the same variant"
    - "A note rendered over 280 characters is refused by pre-flight before Unipile's own 400 can fire"
    - "No Bounced outcome and no emails_sent bump is ever written from the LinkedIn lane"
  constraints:
    - "Unipile substitutes nothing. Whatever string we pass is what a real prospect reads"
    - "Variants go through the same per-campaign approval in the Google Doc as the single version"
  apply_allowed: false
```

```
WPU9
  title:  UnipileProvider, the SendingProvider facade
  scope:  Implement tools/ingest/unipile_provider.py satisfying the SendingProvider Protocol in
          tools/ingest/provider.py verbatim, and register it in _REGISTRY as "unipile". The facade
          adapts the engine to OUR vocabulary, never the other way round: Campaign.status is our
          normalised STATUSES, Step.delay_after_days is ALWAYS days to wait AFTER a step with the
          last step 0. Because Unipile has no campaign object, `campaign()` and `campaigns()` are
          served from our own campaign store and `activate()` flips our own live flag. add_lead
          creates an li_enrollments row; campaigns_holding answers from our store; pause_lead and
          unsubscribe_lead write our stop rules. normalise_event maps Unipile events onto the
          eight-name SEND_EVENTS tuple. Wire channel-aware dispatch and pre-flight so a LinkedIn
          row routes to this provider from the Campaigns tab's column L, never from
          SENDING_PROVIDER.
  files_allowed: ["tools/ingest/unipile_provider.py", "tools/ingest/provider.py", "tools/ingest/dispatch.py", "tools/ingest/preflight.py", "tools/ingest/events.py", "tools/ingest/test_provider.py", "tools/ingest/fixtures/"]
  acceptance:
    - "python3 -m tools.ingest.test_provider   # green, including the new unipile rows"
    - "python3 -m tools.ingest.test_dispatch_cap && python3 -m tools.ingest.test_preflight"
    - "provider.get(name='unipile') builds UnipileProvider; an unknown name still raises ProviderError"
    - "SENDING_PROVIDER stays smartlead; flipping it never selects unipile"
    - "A LinkedIn campaign row is never activated on an email provider; a needs_activation entry with no resolvable channel is HELD, never guessed"
    - "A failed push rolls the enrollment back to Never sent"
    - "dispatch --max-push N bounds ENROLLMENTS created; the daily report shows enrollments created and invitations sent as two separate numbers"
  constraints:
    - "Every Protocol method signature is matched verbatim; U2, U3 and U4 code against them"
    - "Never a 'status' key in update_campaign; activate() is the only status write in the repo"
    - "Instantly is history: no write of any kind goes there"
  apply_allowed: false
```

```
WPU10
  title:  Ledger, the per-tick S3 report, the committed daily roll-up, Slack
  scope:  Every tick builds a real ledger with stages select, lease, govern, send, record using
          tools/ingest/ledger.py unchanged and the closed vocabulary in tools/linkedin/reasons.py,
          persists it to s3://<bucket>/linkedin/runs/<date>/<HHMM>-tick.json, and the li-report run
          rolls the day into tools/linkedin/runs/<date>-daily.json with the shape build_report
          already produces plus: per-seat arrived/passed/stopped, every stop id and reason, budget
          consumption, maybe-sent rows, seat health, enrollments created vs invitations sent,
          accept lag p50/p95, webhook loss rate, human-sent invitations observed. Slack via the
          existing notify_slack on the five texts in section 9.4 plus: a seat going
          disconnected/errored, a day cap hit before mid-afternoon, any row stuck in sending, any
          unbalanced ledger, any tick that raised.
  files_allowed: ["tools/linkedin/report_sink.py", "tools/linkedin/daily.py", "tools/linkedin/runs/", "tools/linkedin/test_report.py"]
  acceptance:
    - "python3 -m tools.linkedin.test_report"
    - "python3 -m tools.linkedin.daily --date <d> --dry-run  # writes a balanced daily report"
    - "A deferred action appears as a stop for that run with its id, its reason and its next_eligible_at in detail, and the run still balances"
    - "An unbalanced stage makes the CLI print the ledger and exit 1"
    - "The report is written even when a stage does not balance"
  constraints:
    - "Printing is not persisting"
    - "Never log a credential or a webhook URL"
    - "Committing one file per tick to git is forbidden; S3 per tick, git per day"
  apply_allowed: false
```

```
WPU11
  title:  deploy.sh, IAM, the four schedules, --smoke
  scope:  Implement tools/linkedin/deploy/deploy.sh to section 3.5, modelled line for line on
          tools/ingest/deploy/deploy.sh: idempotent, plain zip, no Docker, no ECR. Nine DynamoDB
          tables on-demand with PITR and TTL where noted, three GSIs, gtm-linkedin-role with an
          inline policy scoped to exactly those table ARNs plus indexes and s3:PutObject on
          <bucket>/linkedin/* with NO wildcards on table names, the Lambda on python3.12 at 512MB
          with a 60-second timeout, the environment written through json.dumps to a gitignored
          temp file and passed as file://, gtm-linkedin-scheduler-role and the four schedules with
          their flexible windows, and --smoke.
  files_allowed: ["tools/linkedin/deploy/", "tools/linkedin/CLAUDE.md", "tools/README.md"]
  acceptance:
    - "./tools/linkedin/deploy/deploy.sh --smoke  # exit 0, report balanced, applied:false"
    - "Re-running the script twice changes nothing and still exits 0"
    - "Removing one required env var makes the deploy fail non-zero at the smoke step, not at the next tick"
    - "The printed webhook URL is the Vercel proxy URL with the source and token query string"
    - "aws dynamodb describe-table shows PITR on and TTL enabled on li_budgets-equivalent windows and li_events"
  constraints:
    - "No Function URL"
    - "The handler asserts every required variable non-empty at import time"
    - "The Unipile key is a v2 SCOPED key used by nothing else"
    - "The env is written as one JSON file, never sed'ed, because the Variables={...} shorthand breaks on any value containing '='"
  apply_allowed: true
```

```
WPU12
  title:  Canary operations on Mahan's throwaway seat
  scope:  Connect the throwaway seat via Hosted Auth, pin the proxy country, register the webhook
          endpoint, seed one campaign at 5 invites a day, and run the 48-hour test list in section
          10.4 followed by the week-one list. Publish the measurements (accept lag p50/p95,
          webhook loss rate, the real per-method rate limits read off the dashboard, the first real
          422's type) back into this file and into context/process/loop-ledger.md.
  files_allowed: ["tools/linkedin/runs/", "context/process/loop-ledger.md", "context/process/12-linkedin-engine-prd.md", "tools/linkedin/fixtures/"]
  acceptance:
    - "python3 -m tools.linkedin.control status shows one seat, running, ramping stage 1, cap 5"
    - "48 hours elapsed with zero checkpoints, zero 429s, zero 422s"
    - "Every tick report for the period is in S3 and every daily report is committed and balances"
    - "accept_lag p50 and p95 published from at least 20 accepts (200 by the end of week 3)"
    - "The dashboard's actual per-method rate limits are recorded in this PRD"
  constraints:
    - "A throwaway account only. NO real prospect receives anything until the week-4 gate"
    - "Two go rows in loop-ledger.md, canonical format, one for the pilot and one for the day's quota. Two gos, two rows"
    - "Any checkpoint of any type stops the canary and pages Luka; no retry, ever"
  apply_allowed: true
```

### 10.3 The fake Unipile fixture set

`tools/linkedin/fixtures/`, JSON, one file per case, so the whole suite runs offline and each
fixture is referenced by at least one named test (note 04 §10.2; note 03 §(d); note 02 §(f)).

| Group | Fixtures |
|---|---|
| **Profile** | `profile_third_degree.json`, `profile_first_degree.json` (the accept confirmation), `profile_not_found_404.json` |
| **Invitation** | `invite_ok.json` (with `invitation_id`), `invite_ok_with_usage_90.json` (the quota signal), `invite_422_already_connected.json`, `invite_422_cannot_resend_yet.json`, `invite_422_limit_exceeded.json`, `invite_422_cannot_invite_attendee.json`, `invite_422_blocked_recipient.json`, `invite_400_too_many_characters.json`, `invite_504_timeout.json` |
| **Lists** | `invites_sent_page.json` (pending only), `invites_sent_after_accept.json` (five rows vanished), `relations_page.json`, `relations_page_unchanged.json`, `relations_429_provider.json` |
| **Messaging** | `start_chat_ok.json` (`chat_id` + `message_id`), `send_message_ok.json`, `send_message_504.json`, `messages_page_inbound_reply.json`, `messages_page_our_invitation_echo.json` (`message_type: INVITATION`, must NOT read as a reply), `messages_page_human_sent.json` (`is_sender: true`, `message_id` not in our outbox) |
| **Rate limits** | `429_api_too_many_requests.json` (with `retry-after`), `429_provider_too_many_requests.json` (no retry hint), `500_internal.json` |
| **Account** | `account_running.json`, `account_disconnected.json`, `account_errored_proxy.json`, `account_locked.json`, `checkpoint_2fa.json`, `checkpoint_captcha.json`, `checkpoint_try_another_way.json` |
| **Webhooks** | `webhook_relation_new.json`, `webhook_message_new.json`, `webhook_account_status_errored.json`, `webhook_signed_body.json` with its matching `unipile-signature` header, and **`webhook_signed_body_reserialised.json`, which must fail verification** |

**Time is a parameter.** `now` is passed into every function; nothing in the engine calls
`time.time()`. A full simulated business day of 120 ticks runs in milliseconds, which is what lets
the swarm test pacing, budget rollover and the weekly cap without waiting (note 04 §10.3).

**The three rehearsal levels an agent uses, in order** (note 04 §10.5):

1. `--selftest`: fixtures, `MemoryStore`, `FakeUnipile`. Free, instant, offline.
2. `python3 -m tools.linkedin.tick --dry-run`: real DynamoDB, real enrollments, **no network
   write**. Produces a real report with `applied: false`.
3. `deploy.sh --smoke`: the deployed Lambda, dry run, ledger must balance.

**Only after all three does anything real get sent, and the first real run uses
`max_actions_per_tick = 1`.**

### 10.4 The throwaway-seat live test list, first 48 hours

**Two hard rules: a throwaway account only, and no real prospect receives anything.** The list
merges note 01's read-plus-one-connect set with the detection tests note 05 needs, and note 02's
two measurement questions.

| # | Test | What it settles | Source |
|---|---|---|---|
| 1 | Connect the seat via Hosted Auth. Record which checkpoint types actually appear versus what the docs describe, and time the whole flow against the 5-minute intent window | The real connect experience, and whether CAPTCHA is reachable at all | note 01 test 1 |
| 2 | `GET /v2/accounts/{id}` immediately after connect | Confirms `running` without waiting for a webhook | note 01 test 2 |
| 3 | Set the proxy country explicitly and confirm the assigned proxy matches via the dashboard or an IP lookup | Whether pinning works, not just whether the field exists | note 01 test 3 |
| 4 | Read pending invitations and relations; confirm `total_count` is present and sensible | Whether the pending-count alarm has a number to read | note 01 test 4 |
| 5 | **Read the dashboard's Rate Limits page and record the actual per-method numbers** | Unipile publishes zero concrete numbers anywhere else. **This is the only way to know our real ceilings** | note 01 test 6, §4.5 |
| 6 | **Check whether `/api/v1/users/invite/sent` returns a `cursor` field** | The OpenAPI shows only `limit` and `account_id`. At 250 pending we would be blind to the overflow and not know it | note 02 §(g)6 |
| 7 | Attempt the SSI raw-data call | Whether the escape hatch actually works or is only present in the docs | note 01 test 5 |
| 8 | Send a **no-note** invitation to a second account we control. Accept it at a logged wall-clock time | **Starts the accept-lag measurement**, the single most-cited missing number in the corpus | note 05 day 1 |
| 9 | Send a **note-carrying** invitation to a third controlled account. Accept it; separately have a recipient reply to the note **without** accepting | Whether `message.new` really fires immediately on accept, and reproduces Unipile's own documented trap | note 05 day 1 |
| 10 | Send the identical relation request twice in immediate succession with the same `user_id` | **Whether Unipile silently dedupes or actually sends two invitations.** No idempotency key is documented either way | note 05 day 2 |
| 11 | Register the webhook endpoint, subscribe to `relation.new` and `message.new`, then return 500 for 60 seconds before recovering. Then query `GET /v2/webhooks/conversations/` | **Settles the contested ack budget and retry ladder with wall-clock evidence**, and confirms the delivery log reflects failed attempts | note 04 §12; note 05 day 3 |
| 12 | Call the v1 and v2 relations endpoints for the same account and diff the fields | Whether `member_urn` is present on v2 | note 05 day 1 |
| 13 | Have a human send a connection request manually from the LinkedIn app while the API is live on the same account | **Confirms the human-attribution join works**: the manual invite appears in the same list and our "not in our outbox" detection flags it | note 05 day 4; note 02 §(f.6) |
| 14 | Send a message from the API, reply from the other controlled account, check `is_sender`, `is_seen`, `is_delivered`, and the read receipt | Confirms the reply-detection fields behave as documented, end to end | note 05 day 4 |
| 15 | Attempt a send against a provider id that is not a 1st-degree relation. **Capture the actual status and error type** | Unipile documents no error type for this case. Pin the real one in a fixture | note 06 §7 test 7 |
| 16 | Log the throwaway account out of LinkedIn in a browser | Confirms `account.status.disconnected` fires, that the webhook and the polled status agree, and that our pause-on-disconnect fires before any further send | note 01 test 7; note 05 day 5 |
| 17 | Reconnect via Hosted Auth with `type: reconnect` | **Confirms the `account_id` is preserved.** A veto-level test | note 01 test 8 |
| 18 | **Can a `provider_id` be cached from the finder stage, or must it be re-resolved shortly before dispatch?** | If it can be cached, the invite becomes a one-call action and the profile-view budget stops being a constraint at all. **Halves the seat's action footprint** | note 02 §(g)5 |

**Deliberately not in the 48 hours:** deliberately forcing a `429` by polling relations faster
than 4 per hour (note 05 day 2). That test can produce a disconnection warning by Unipile's own
documentation, and running it on the seat that is simultaneously carrying the accept-lag
measurement would poison both. **Run it on a second throwaway seat, or at the end of the canary,
never during week 1.** This is a divergence from note 05's own ordering and the reason is stated
here so nobody quietly re-adds it.

---

## 11 · Open decisions and open questions

### 11.1 Decisions for Luka

Collected from all seven notes plus the prior-art file, deduplicated, blocking ones first.

| # | Decision | Why it matters | Recommendation | Source |
|---|---|---|---|---|
| **D1** | **Are both seats on a paid LinkedIn plan?** | A free account allows **5 invitations with a custom note per month**. That breaks the four `note` campaigns inside the first day. Note length also drops from 300 to 200 characters | **Confirm before any `note` campaign goes live.** If either seat is free, run that seat on `no-note` variants only and treat the paid upgrade as a prerequisite, not a nice-to-have. This is the only decision that can silently break a live campaign | note 06 §2, open question 1 |
| **D2** | **v1 or v2 of the Unipile API?** | The state machine is identical either way but the reconciler is not. v2 adds HMAC-signed webhooks, scoped API keys and rate-limit headers; v2 also **removes `user_email` from the invite**, renames `provider_id` to `user_id`, switches one listing's pagination, and **drops the webhook from its own accept-detection guide** while keeping the event type live. v2 is still beta | **v2.** The signature, the scoped key and the `retry-after` headers are worth more than `user_email`, which we never use because every message follows an accepted invite. Accept that a lead LinkedIn will only let us invite by email is simply not invitable and terminates with a reason code | note 03 open question 2; decisions.md 2026-09-17 12:52 |
| **D3** | **Connection method for the two daily-driver seats, when they join** | Credentials create a **second, LinkedIn-visible session**, which is the "two live access points" condition five independent sources name as a top-tier restriction signal. Cookies ride the human's own session and create none, but the engine goes down whenever that browser's session rotates | **Cookie method, with the proxy country pinned to the human's own** and, if their ISP and city are stable, a custom static proxy there. Accept the coupling: it is the price of not running two sessions. **Nothing about this is proven** (LinkedIn publishes nothing on session conflicts) so it is a risk-weighted choice | note 01 §2.5 |
| **D4** | **"Infinite login": do we store a seat's LinkedIn password and 2FA shared secret in our own backend?** | It is the only fully automated reconnection path and Unipile documents it by name. The cost is a live copy of Luka's or Mahan's LinkedIn credential sitting in our infrastructure. A vendor selling the same pattern is candid about the blast radius: *"Anyone who can open this identity can generate valid codes"* | **Test it on the throwaway seat only. Do not adopt it for a daily-driver seat.** Page a human on every disconnect instead. This is a security decision, not a convenience one, and it should not be made by an engineer mid-build | note 01 §1.4, §1.7 |
| **D5** | **What happens on a reply, given Unipile classifies nothing?** | HeyReach auto-tagged sentiment for us and `events.py` has live branches for positive and negative. Unipile has no equivalent. Options: (a) leave `outcome = Active`, ping Slack, let the human inbox decide; (b) run our own classifier; (c) fire the existing `_engage` tail (Attio task plus Slack) on every reply | **(a), with the Slack ping.** We are two people, and the same evidence that justified deferring the inbox applies: a public operator running this exact shape calls a Slack-plus-Notion workflow *"workable for 2 people"*. A classifier is a model dependency added to a safety-critical path for no volume reason | note 03 open question 6; prior-art §(f) |
| **D6** | **Add a `Withdrawn` value to the enrollment `outcome` select?** | Attio select options **cannot be un-created**. A withdrawal currently has to be represented as `Completed - no reply` plus `step_reached = invite_withdrawn` | **No.** Overload the existing value plus `step_reached`, which says the same thing, needs no schema change and is reversible. Revisit only if the planner's re-entry logic actually needs to tell "we sent and it never converted" apart from "we pulled it back" | note 03 open question 7; note 07 open question 4 |
| **D7** | **Add a `provider_event_id` text field to `linkedin_activities`?** | Today activity dedupe is content-based with an `event_type` plus `occurred_at` fallback, because the fixed schema has nowhere to put a provider id. Unipile gives us `message_id` and `invitation_id`, which would make dedupe exact | **Yes.** Adding a field is create-only, the `schema apply` script already exists, and exact dedupe removes a whole class of duplicate-activity bug. This is the cheap half of the pair with D6 | note 03 open question 8 |
| **D8** | **Does the invitation note carry a hook?** | Today the note is a fixed one-liner per campaign and only message 1 carries `{{outreach_hook}}`. The pre-flight hook gate needs to know which | **No, keep the note fixed, and make the gate exempt it explicitly.** A researched hook inside a 280-character note leaves almost nothing for the ask, and the note is the one message a stranger reads before deciding whether to accept | note 03 open question 9 |
| **D9** | **Does message 1 read right sitting immediately under the note it repeats context from?** | On the four `note` campaigns LinkedIn keeps one 1-to-1 chat per person, so the accepted note and message 1 land in the same thread, one above the other. **A copy question, not an engineering one** | **Read the four `note` campaigns' note and message 1 as one block and edit for that.** Cheapest fix if it reads badly: open message 1 with a bridge rather than restating the context | note 03 open question 10 |
| **D10** | **How many copy variants per message slot on the sales and content lanes?** | Those two lanes are byte-identical after merge fields, which is the pattern ten independent sources call fingerprintable. No source ties a variant count to an outcome | **Start at 2 per slot, pre-approved through the same Google Doc process. Add a third only if a fingerprint signal actually appears.** Do not build a variant engine for a problem we have not observed | note 06 §3, open question 5 |
| **D11** | **Do the daily-driver seats run a narrower send window than the throwaway, to avoid firing while the human is live in the app?** | There is a plausible argument that concurrent human activity is a collision signal, and an equally plausible one that it is cover. **No evidence either way was found anywhere in the corpus** | **Do not guess. Instrument.** Run the same window on the canary, log the human's own activity through the hourly message and invitation polls, and decide at the week-6 gate with our own data | note 02 open question 7 |
| **D12** | **Holidays: per-seat hand-maintained, or a shared calendar?** | No prior art has holidays at all. Two humans in different places share this system, and a seat sending on its owner's public holiday is a small, free tell to remove | **Hand-maintained per seat now.** It is a dozen dates a year for two people. Revisit at seat four | note 02 §(e.5), open question 8 |

### 11.2 Open technical questions only a trial settles

None of these can be closed from documentation. Each names the test that closes it and where it
sits in section 10.4.

| # | Question | Why it is open | How the trial settles it | Source |
|---|---|---|---|---|
| **Q1** | **What is the real `relation.new` lag, p50 and p95?** | v1 states an 8-hour ceiling with no observed p50 behind it. **The v2 guide silently drops the number while keeping the event.** Nobody in the public record has ever measured it | Test 8, repeated at three times of day on three days, then 200 accepts across the canary. **The largest single unknown in the build; the accept-rate floor, the withdrawal age and the pending ceiling all read off a number whose latency we do not know** | note 02 §(g)1; note 03 §(e)1; note 05 open question 1; note 07 open question 2 |
| **Q2** | **Which 422 type comes back when the weekly invitation ceiling is reached?** | The prior-art table reads `cannot_resend_yet` as the weekly signal; openclaw's production telemetry reads it as a per-target duplicate refusal and puts the quota on `errors/limit_exceeded`. **Unipile documents neither.** One halts a lead, the other halts a seat's week | Capture the first real 422 from a live seat and pin it in a fixture before either reading is trusted | note 03 §(a.3), open question 4 |
| **Q3** | **Does sending the same relation request twice produce two invitations, or does Unipile dedupe?** | No idempotency key or dedupe behaviour is documented on `createRelationRequest` in either version | Test 10: send it twice in immediate succession and look | note 05 open question 3 |
| **Q4** | **Is the v2 webhook ack budget really 5 seconds with two retries?** | Three Unipile surfaces disagree: 5s/two retries (recorded), no numbers at all (a re-read of the same page today), 30s/five retries (v1), and five with exponential backoff plus a replayable log (marketing) | Test 11: return 500 from a deliberately slow endpoint for 60 seconds and read the delivery log. **A 20-minute experiment.** The design is correct under all four readings because the poll is the source of truth, but the number decides whether the Vercel hop is ever a risk | note 04 §3.5, §12; note 05 §3 |
| **Q5** | **Does the invite response's `usage` percentage actually populate for LinkedIn?** | Documented as firing at 50, 75, 90 and 95, but Unipile does not say which providers emit it. **If it does populate it is a first-party quota signal that beats every vendor-consensus number in the governor table** | Log it unconditionally from the first send and look after 20 invitations | note 03 §(a) finding 1, open question 5 |
| **Q6** | **Can a `provider_id` be cached from the finder stage, or must it be re-resolved shortly before dispatch?** | Unipile's outreach guide says to resolve it *"shortly before dispatch, throughout the day"* precisely because the fetch is itself a metered, visible action | Test 18. **If it can be cached the invite becomes a one-call action and the profile-view budget stops being a constraint at all, halving the seat's action footprint** | note 02 open question 5 |
| **Q7** | **Is there a pagination cursor on `/users/invite/sent`?** | The vendored OpenAPI shows only `limit` (1 to 250) and `account_id`. At a steady-state pending count near 170 we are fine; at 250 we would be blind to the overflow and would not know it | Test 6: check the actual response for a cursor field on the first real call | note 02 open question 6 |
| **Q8** | **Is the weekly window rolling, or does it reset Monday 02:00 Pacific?** | **The two vendors who enforce disagree with each other.** HeyReach says fixed, lemlist says rolling, LinkedIn says nothing. We build rolling, which is safe under both, but if it is a Monday reset we leave roughly a day of throughput on the table every week | Twelve weeks of our own data, not a test. Compare the observed restriction and warning pattern against both models | note 02 open question 2; prior-art §(g)14; note 07 open question 6 |
| **Q9** | **How big is the human blind window really?** | Section 6.7 reserves 8 of 80 for invitations sent and accepted inside the same poll hour. **That reserve is a guess** | After four weeks of canary data, compare our high-water-mark count against a full manual audit of the LinkedIn UI's own sent-invitations view and size the real gap | note 02 open question 4 |
| **Q10** | **What are our actual per-method rate limits?** | Unipile describes the mechanism in full (three levels, rolling windows, header-driven backoff) and publishes **zero concrete numbers**, pointing instead at the dashboard | Test 5: read the dashboard's Rate Limits page and record them here | note 01 §4.5, test 6 |
| **Q11** | **What error fires when messaging a non-connection without InMail?** | Not found in Unipile's documentation in either version | Test 15, then pin the real status and type in a fixture | note 06 fact 19, open question 2 |
| **Q12** | **Is cookie-based auth genuinely invisible on LinkedIn's "Where you're signed in" page?** | Corroborated only by analogy to a different vendor with the same architecture. **Unipile never confirms it** | Check directly, and **only on a throwaway seat**, before the shared-seat pattern is used on a real profile. D3 depends on it | note 01 open question 2 |
| **Q13** | **Does a 429 forced by over-polling relations really produce a disconnection warning?** | Unipile says it *"may result in disconnection for some accounts"* and names non-randomised relation polling as a disconnection cause | **Deliberately not run in the canary's week 1** (see the note at the end of section 10.4). Run it on a second throwaway seat, or at the end of the canary, never on the seat carrying the lag measurement | note 05 day 2; this PRD's divergence |
| **Q14** | **Is `member_urn` on the v2 relations response, or is it v1-only?** | The v1 schema shows it; the v2 reference did not surface it | Test 12: call both for the same account and diff the fields | note 05 open question 2 |
| **Q15** | **Is there really no resend or replay for a missed webhook delivery?** | `GET /v2/webhooks/conversations/` exists and is documented; no corresponding resend endpoint was found. **If one exists, section 6.3's recovery story changes materially** | Ask Unipile support once, during the trial. A one-line answer | note 05 open question 5 |
| **Q16** | **Which HeyReach number is real, 200 actions a day or 40?** | **Both are live in HeyReach's own help centre today.** Our incumbent's published guidance is the benchmark our numbers get compared against internally, and right now it is not a benchmark | One support email. Worth sending regardless of the migration | note 02 open question 3 |
| **Q17** | **Is withdrawal a recovery lever, or only hygiene?** | Expandi's Director of Sales: *"We had clients get back from a throttled weekly limit inside two weeks just by clearing the backlog."* LinkedIn's own page says withdrawing does **not** lift an active restriction. Those can both be true and mean different things | Measure it if we ever hit a throttle. **Do not test it deliberately** | note 02 open question 9; note 07 §2.2 |
| **Q18** | **How many incidents actually trigger LinkedIn's permanent restriction?** | Not documented anywhere, including by LinkedIn. The repeated "three strikes" figure has no primary source | **Unanswerable, and deliberately so.** Our stop posture is stricter than waiting to find out: the second incident is already where LinkedIn's own word "repeated" starts to apply | note 07 open question 1 |

### 11.3 What would make us stop, or switch

| Trigger | Response | Source |
|---|---|---|
| Any checkpoint on Mahan's **real** seat during weeks 4 to 8 | Full incident runbook, restart that seat's ramp at week 1. **Do not quietly ramp back** | note 07 §4 |
| Any checkpoint on **Luka's** seat during its read-only phase | **Pause the whole migration off HeyReach.** It means the account itself, not the automation, is the sensitive one | note 07 §4 |
| The canary cannot hold zero checkpoints at 5 a day for a week | Stop. The problem is not the pacing, and 80 a week is not reachable on this stack | note 07 §4 |
| A LinkedIn inbox UI becomes necessary for two senders | **Not a rewrite.** A Convex-backed frontend reading a mirror; the engine stays as it is | note 04 §11 |
| This ever becomes a product for customers | The engine gets rebuilt on the standard stack, which exists precisely for that | note 04 §11 |
| Unipile's v2 webhooks turn out worse than documented | **No change.** The 4-hour poll is the source of truth by design. It would justify moving only the *ingress* to a first-party endpoint | note 04 §11 |
| We hand-roll the lease wrong | **No change to the recommendation**, but it is exactly why section 10's concurrency scenarios are mandatory rather than optional | note 04 §11 |

---

## Sources

The seven component notes under `context/research/linkedin-engine/`
(`01-seat-session-and-checkpoints.md`, `02-governor-and-pacing.md`,
`03-sequence-engine-and-state.md`, `04-runtime-and-storage.md`,
`05-accept-and-reply-detection.md`, `06-messaging-and-copy.md`,
`07-safety-ops-crm-and-rollout.md`), plus
`context/research/unipile-prior-art-2026-09-17.md`,
`context/research/unipile-reliability-2026-09-17.md`,
`context/process/decisions.md` (2026-09-17 entries),
`context/process/11-linkedin-heyreach.md`,
`context/process/09-agent-operator.md`,
`context/process/01-crm-schema.md`,
`context/strategy/linkedin-sequences-2026-09-16.md`,
`tools/CLAUDE.md`, `tools/ingest/CLAUDE.md`, `tools/ingest/provider.py`,
`tools/planner/fill.py`, `tools/planner/models.py`, and
`context/process/wp-specs.json` for the work-package shape.

Borrowed prior art and its licences (note 02 §(b)): `CassiaResearch/openclaw-unipile` (MIT,
Copyright 2026 Cassia Research) and `Othmane-Khadri/YALC-the-GTM-operating-system` (MIT,
Copyright 2025-2026 Othmane Khadri) may be ported verbatim carrying only the copyright notice;
`mvanhorn/printing-press-library` is Apache-2.0 with a NOTICE file, and we are taking its
counting model as an idea rather than its code, so nothing attaches. InstaPy is GPL-3.0, so its
`stochastic_flow` and `sleepyhead` ideas are borrowed as design, never as code. **Attribute all
four in module comments anyway**, so the next person to read our pacer can find the prior art.
