# LinkedIn engine, second-pass review (2026-09-17)

**Target:** `context/process/12-linkedin-engine-prd.md` at v1.1, the version that had just applied
all fifteen findings of the first architect review
(`review/linkedin-engine-review-findings-2026-09-17.json`, resolutions in `decisions.md` 19:38 and
19:40). **Result:** the PRD is now v1.2 and carries a §13 that indexes every change below.

**Lens, and how it differs from the first reviewer's.** The first review asked *is this design
correct*. This one asks three narrower questions in order: **is the document consistent with
itself** now that fifteen changes have landed at once; **does a two-seat canary need all of this**;
and **what did neither pass look at**. The owner's stated priorities set the tie-breaks: a
stripped-down MVP he opts into complexity from, simple and understandable systems, nothing
engineered for scale it does not have, and **account safety above throughput** wherever those two
pull apart.

**The one-paragraph verdict.** The plan is sound and the first review did its job. What this pass
mostly found is the ordinary cost of fifteen changes landing together: **eight numbers, five
decision citations and one invariant list were left saying the old thing in a second place**, and
one of those (`§5.8` still prescribing "roll at local midnight") directly contradicts an invariant
the same review had just rewritten. Four findings are real holes rather than drift, and they share
a shape worth naming: **a rule with no mechanism.** The reconciler had no schedule. The withdrawal
had no schedule. A row parked in `needs_human` had no human verb. And the state-to-IANA lookup that
the entire send-window design rests on **does not exist anywhere in this repository**. Two more are
in a second family: **a route that cannot be implemented as specified** (`GET /suppression` inside a
mutation) and **a credential rule that contradicts itself** (the production deploy key).

**Counts.** 24 consistency findings, 6 simplifications applied plus 1 examined-and-kept analysis,
15 gaps. 3 decisions requested from Luka. **Nothing was cut that trades safety**, and the two places
where a cut would have traded safety are listed as decisions instead.

---

## Lens 1 · Consistency

Every finding here is a place where two sections of the same document disagree. Each is fixed in
place, and each fix says in the PRD itself what it used to say, so a reader who remembers the old
number is not left wondering which is current.

### S1 · trivial · header
**Problem.** No version line, so a reader cannot tell v1.1 from v1.2, and §12 and §13 both exist
without either announcing which one is later.
**Change applied.** `**Version:** v1.2, second pass (2026-09-17)` at the top, naming §13 as this
pass and §12 as the first.

### S2 · major · §3.2, §3.3, WPU2
**Problem.** §3.3's heading reads "Twelve physical tables for ten logical ones" and then lists ten
logical tables that omit `runs`; §3.2's module table says "the twelve tables of 3.3"; the schema
blocks below declare **thirteen**; and WPU2's spec says "the twelve tables" followed by thirteen
names in parentheses. Four places, three different implied counts.
**Change applied.** **Thirteen physical for eleven logical**, everywhere, with `runs` added to the
logical list where it belongs. The three merges that would have got the count back down were
examined and recorded as rejected, with reasons (see S36).

### S3 · major · §3.3
**Problem.** "Three tables carry `expiresAt` and a `by_expires` index." Four tables carried it
(`messages`, `webhookReceipts`, `decisions`, `runs`), **the index is spelled `by_expiresAt`** in
every schema block and in §3.4, and no table anywhere declares a `by_expires`.
**Change applied.** Corrected to **six** tables, because this pass also gave `dayPlans` and `slots`
a 90-day expiry they never had (G8), and the index name is spelled correctly. An **exhaustive**
list of what is kept for ever now sits next to it, with the rule that anything on neither list is a
schema bug.

### S4 and S5 · major · §1.4 C4, §11.2 Q1
**Problem.** F12 removed the "200 accepts" sample gate as arithmetically impossible at a 5/8/12
ramp, and rewrote §6.6 and §9.5 around 6 controlled accepts. **It survived in two other places**:
success criterion C4 ("measured over at least 200 accepts") and open question Q1 ("then 200 accepts
across the canary"). C4 is a *success criterion*, which is exactly the kind of row somebody later
reads as the gate.
**Change applied.** Both now name 6 controlled accepts with the denominator printed, and both say
what they used to say so the correction is visible.

### S6 · minor · §1.4 P1
**Problem.** P1 gates production on "the steady band 15 to 20/day", which is note 07 §4's number.
§2.3 ships 16 configured with a 13 to 16 drawn cap, and §9.5 stage 4 says 16. The PRD elsewhere
states explicitly that it follows note 02 over note 07 on ramp volumes.
**Change applied.** P1 names the governor's band and records the note 07 divergence in the same row.

### S7 · **major** · §2.3, §9.4, §9.5
**Problem.** One trigger, three behaviours. Accept rate below 20%: §2.3's governor table says
**halve the cap**; §9.5's stop conditions say **freeze the cap and do not advance the ramp**;
§9.4's Slack text says **"daily cap held at current level, no further increase"**. An implementer
reading any one of the three ships a different engine.
**Change applied.** Settled on **freeze the ramp and halve the drawn cap**, the strictest of the
three, in all three places, with §2.3 named as binding. The tie-break is the owner's: account
safety above throughput, and halving is the reading that errs toward the account.

### S8 · minor · §4.7
**Problem.** §4.7's alert table fires "pending-invitation `total_count` crosses 400", which is note
01's and prior-art's number. §2.3 settled on alarm 250 and stop 350 and §9.5's stop conditions use
350. §4.7 was the last place the old pair survived.
**Change applied.** 250, with the divergence from note 01 recorded.

### S9 · **major** · §5.8
**Problem.** §5.8's "dangerous behaviours not to port" table, row 2, prescribes **"Roll at local
midnight"** as our fix for YALC's UTC `isToday` bug. F7 removed midnight rollover from the design
entirely, and §5.4 says so in the strongest terms available ("the answer is not a better midnight,
it is no midnight"). The table that exists specifically to stop somebody porting a bug was
prescribing the thing invariant I1 forbids.
**Change applied.** "No midnight at all. A true rolling 24-hour sum off `occurredAt`."

### S10 · major · §5.4
**Problem.** §5.4's `due_at` block is the one piece of executable-looking code in section 5, and it
reads `seat.window_start` and `seat.window_end`, the single seat-local window F5 deleted. Every
prose paragraph around it describes the intersected campaign-and-recipient window instead.
**Change applied.** Rewritten in two labelled steps: the delay arithmetic seat-local (note 03's
rule, unchanged), then the sendability gate as the intersection over the eight-day horizon,
returning null into `govern:no_window_today`.

### S11 · major · §4.1, §5.3 (x2), §6.5, §8.1 (x2)
**Problem.** Six decision citations, all wrong, and four of them call a **closed** decision open.
The sentiment-classification question cites D6 (it is D5, closed). The activity-dedupe-key question
cites D8 (it is D7, closed, and §3.8 already says so). The `Withdrawn` Attio outcome cites D7 (it is
D6, closed). Infinite login cites "open decision D4" (D4 is closed: throwaway seat only).
**Change applied.** All six corrected and marked closed, each naming what it used to cite.

### S12 · major · §7.4, §11.1, WPU8
**Problem.** §7.4's lane table specifies "**2 to 3** pre-approved variants per message slot" and
then a paragraph calls the count "open decision D9". §11.1 says D9 is the note-plus-message-1 re-cut
(closed) and **D10** settled variants at **two** (closed). WPU8's constraints say two.
**Change applied.** Two, D10, closed, everywhere, with the note 06 "2 to 3" divergence recorded and
the honest note that two is a decision rather than a researched optimum.

### S13 · minor · §3.8
**Problem.** Two consecutive lines: "Stage `sequence` gains two, both from the freshness rule" then
"Stage `sequence` is unchanged (eighteen codes, note 03 §(c.8))".
**Change applied.** **Twenty-one** (eighteen from note 03, plus the two freshness codes and
`sequence:channel_window_open` from G6), with the eighteen listed by name so the count is checkable
rather than asserted.

### S14 · minor · §2.2
**Problem.** The invariant preamble says "Twelve are note 02 §(e.9) verbatim". After the first
review, **I1 was rewritten by F7, I6 by F1, and I10 by the removal of the lease** (note 02's I10 is
"reads never take the lease"). The word "verbatim" is now false and invites somebody to resolve a
future disagreement by going back to note 02.
**Change applied.** The three rewrites are named and the table is declared binding over note 02.

### S15 · major · §2.2 I4
**Problem.** I4 exempts exactly three defer reasons from having to name a `next_eligible_at`. The
first review added `govern:window_unreadable` (a read that came back at its row cap) and
`govern:no_window_today`. **A failed read says nothing about when the next read will succeed**, so
`govern:window_unreadable` cannot name a time and violates I4 as written.
**Change applied.** Five exempt reasons, with `govern:no_window_today` exempt only in the
zero-usable-hours case that §7.5 already routes to Luka; an ordinary narrowed cohort does name a
time, which is tomorrow's open.

### S16 · minor · WPU6, WPU9
**Problem.** WPU6 registers "the ten facade route paths as guarded 501 stubs"; WPU9 replaces "the
five 501 stubs". Five routes would silently stay 501 in production.
**Change applied.** Ten in both, in the PRD blocks and in `wp-specs.json`.

### S17 · minor · §3.5, §11.2 Q4
**Problem.** The webhook ack budget is cited to note 08 **§3.9**. Note 08 §3.9 is the Web Crypto
availability fact (`crypto.subtle` present, `timingSafeEqual` absent). The ack-budget discussion is
in an unnumbered "Ack window" paragraph after note 08's §3 table.
**Change applied.** Both citations corrected. §3.4's HMAC row, which cites §3.9 for the crypto fact,
is correct and was left alone.

### S19 · major · §3.3
**Problem.** The `enrollments` schema comments `by_seat_and_nextDueAt` as "the one query a slot run
makes, `.first()`". §5.4 and §3.4 both require the tick to **skip** rows whose recipient window is
closed right now, so that one Pacific lead cannot stall a queue of Eastern ones. `.first()` returns
exactly one row and cannot skip.
**Change applied.** A bounded `.take()` with an in-code eligibility filter, and a **fourth index**,
`by_personId_and_state`, which G6 needs anyway. The "no table over three indexes" rule now carries
exactly one named exception with the reason, and a note that a second exception needs a line rather
than a quiet addition.

### S20 · major · §3.2
**Problem.** The component table names a **`reserve.ts` that no work package owns** (WPU4 owns
`tick.ts`, `send.ts`, `plan.ts`, `sequence.ts`), and omits nine files packages do build:
`pacing.ts`, `detect.ts`, `reconcile.ts`, `orders.ts`, `alerts.ts`, `sweep.ts`, `fakeUnipile.ts`,
`ops.ts` and the new `timezones.ts`. The table is the map a reader uses to check that every file has
one owner, so an incomplete map defeats its own purpose.
**Change applied.** Complete, with the governor wrapper named as `tick.ts` and `sweep.ts`
distinguished from the reconciler (which matters for G9).

### S21 · minor · §10
**Problem.** `wp-specs.json`'s WPU1 scope and the PRD §10.2 WPU1 block already differ in substance,
not just wording (the JSON carries the feasibility-table test detail the PRD block does not), and
nothing says which one a swarm agent is launched from.
**Change applied.** **`wp-specs.json` is operative; §10.2 is the readable summary.** Wording
differences are acceptable, substantive ones are a defect and the JSON is what gets fixed. This is
the cheap answer: the alternative is keeping fourteen long blocks byte-identical by hand.

### S22 · minor · §2.3
**Problem.** `11-linkedin-heyreach.md` §4, which the PRD cites for the 80-a-week ceiling and the
cold-seat ramp in the same table, says **15 a day**. §2.3 ships 16. Both documents are live.
**Change applied.** The divergence is recorded in the row and 16 binds (it is exactly 80 across five
weekdays).

### S23 · **major** · §9.5, WPU12
**Problem.** §9.5 stage 2's pass gate is a rolling accept rate at or above 25% "over an observed
denominator of at least 30 invitations", and the PRD computes the ramp's own arithmetic to show 125
invitations are available. WPU12's constraint reads **"A throwaway account only. NO real prospect
receives anything until the week-4 gate."** We do not own 125 LinkedIn accounts. The two cannot both
be true.
**Change applied.** §9.5 is declared authoritative (it already was, by F13), so **WPU12's constraint
was the one that was wrong**: real prospects receive **invitations** from stage 1 and **messages**
only from stage 3. This is not cosmetic. It means the planner path, the exclusivity rules and the
suppression push are load-bearing from stage 1, which is why lens 2 did **not** defer any facade
route.

### S25 · **major** · §3.3 `runs`, WPU10
**Problem.** `runs` declares a single `stage: v.string()` with one `arrived`, one `passed` and one
`stops` array. §3.8 specifies **four stages per slot run** (`select`, `govern`, `send`, `record`),
and WPU10 must roll the day's rows into the shape `tools/ingest/report.py`'s `build_report` already
produces, whose `stages` key is a **list** of per-stage records. The schema cannot represent a run.
**Change applied.** A `stages` array, one entry per stage, each with its own `arrived`, `passed` and
`stops`. Four small objects is nowhere near the 8,192-element cap.

### S26 · major · §2.3, §3.3
**Problem.** §2.3's "total actions per day, all types: 100" gate has no index that can serve it.
`actionEvents` declares `by_seat_and_actionType_and_occurredAt`, and a Convex index is queried in
the order its fields are declared, so a range on `occurredAt` requires `actionType` pinned first.
`actionEvents` is already at the three-index cap.
**Change applied.** **Seven bounded per-action-type reads, summed** (`invite`, `message`,
`profile_view`, `withdraw`, and the three poll types), not a fourth index. Six of the seven are
already being read for their own per-type caps, so the marginal cost is three, and `WINDOW_ROW_CAP`'s
fail-closed rule applies to each read individually.

### S28 · trivial · §11.2 Q1
**Problem.** Q1 says tests 8 and 9 repeat "at three times of day on three days"; §6.6 and §10.4 say
"three times of day and at least two days".
**Change applied.** Two days, in both directions, with a cross-reference.

### Also checked and found consistent
The four crons against WPU2's spec; the six typed environment variables against
`convex.config.ts`'s declaration and WPU2; the ramp stages 5/8/12/16 against §9.5's stage volumes;
C5's accept-rate thresholds against §2.3; the withdrawal age of 21 days against `LINKEDIN_HORIZON_DAYS`
and the sequence YAML; the 8-scheduled-job limit against note 08 §2.3 and Q20's "S16 (Starter)";
the backup retention of 8 weekly snapshots against note 08 §5.9's "7 days and 2 snapshots" (the PRD
correctly diverges and says so); the guidelines' `crons.interval`/`crons.cron`-only rule (the PRD is
right and note 08's own code samples are not); the guidelines' two-argument `ctx.db.get(table, id)`
form (the PRD is right and note 08's pseudocode is not); and the estimate table summing to its
stated total.

---

## Lens 2 · Simplification for a two-seat canary

Every component and every table was asked three questions: **does the canary need it**, **does a
simpler form hold the same safety property**, and **can it be deferred to a named later package
without leaving a hole**. Most of the plan survived, which is the right outcome for a document whose
entire subject is a safety governor. Six cuts held. Two candidates would have traded safety and are
in §"Decisions requested" instead.

### S30 · applied · §3.2
**The facade route list changed membership, not size.** `GET /status` is **removed**: it returned
control rows, seat states, drawn caps and a governor `peek`, all of which `npx convex run
control:status` already returns, and §3.8 already names that command as the operator surface.
Nothing in Python called it. `PUT /campaigns/{campaignId}` is **added**, which is not a
simplification but a hole the count was hiding: §3.3 calls `campaigns` "a mirror of the Campaigns
tab row" and **no route wrote it**, leaving `create_campaign`, `rename_campaign`, `update_campaign`
and `set_sequence` with nowhere to land.
**Why no route was deferred.** The obvious cut was to defer the whole planner-facing half until
stage 3. S23 killed it: real prospects are invited from stage 1, so exclusivity, suppression and the
order contract are all load-bearing from stage 1.

### S31 · applied · §3.8
**The Slack alert repair sweep is removed.** F11 gave alerts a completion key, an idempotent
re-run in a scheduled sweep, and a five-consecutive-failure suppression rule. That is machinery for
a system nobody is watching. This one has two operators and a committed daily report.
**Why it is safe.** The safety action is never the Slack line, it is the halt. A seat that hits a
checkpoint is already `halted` in the database and sending nothing **before any Slack call is
attempted**. An alert is now one attempt, its outcome is `alertedAt` on the row that raised it, and
the daily report prints every row that raised an alert with no `alertedAt`. The property that
mattered, nothing silently lost, is kept by the report; the scheduled repair path is gone.
**What was kept.** The Attio mirror's repair stays, because a stale CRM row feeds exclusion
decisions and therefore does touch safety.

### S32 · applied · §3.7, WPU11, new WPU13
**The restore rehearsal leaves WPU11 and becomes WPU13, gated on §9.5 stage 3.** WPU11 was budgeted
at 1.0 day and carried the deploy script, the environment push into two deployments, the `--smoke`
run, a weekly export step, **a full six-step disaster-recovery rehearsal** and two race probes. The
rehearsal was never costed.
**Why it is safe.** The weekly export still starts at WPU11, so backups exist from day one either
way. What a restore protects during stages 0 to 2 is throwaway-seat canary data, whose loss costs a
re-run rather than a relationship. WPU13 lands before Mahan's real seat and real prospect
conversations exist, which is the first moment the data is irreplaceable.
**Cost.** The engineering budget goes from 22.0 to 23.0 days. That is the rehearsal being costed,
not scope growing.

### S33 · applied · §2.3, §3.6
**The withdrawal becomes an ordinary due step.** §9.2 says the withdrawal job "runs on its own
weekly schedule"; §3.6 declares four crons and **none of them is that schedule**. So the withdrawal
had no scheduler at all.
**The fix removes the missing job rather than adding a fifth cron.** An enrollment in
`accept_window_closed` whose `withdrawDueAt` has passed gets `nextStepId: "withdraw"` and
`nextDueAt: withdrawDueAt`, and the tick picks it up on `by_seat_and_nextDueAt` exactly like a
message.
**Why it is strictly better.** It is *more* governed than before: note 02's whole argument for 5 to
10 per session was that a withdrawal should compete for the same budget as everything else, and a
withdrawal that consumes a real slot does precisely that. Both "5 to 10 a session" and "oldest
first" now fall out of the queue rather than needing their own rules.

### S34 · applied · §3.3 `control`
**`maxActionsPerTick` is pinned at 1 and `control` refuses any other value.** It sits on the control
document as "a hard ceiling independent of budgets, default 1" and reads like a throughput dial.
**Two actions in one tick on one seat is exactly the second write in flight invariant I6 forbids**,
so turning it up would silently disable the mutual exclusion `activeAttemptId` exists to hold. It
stays in the schema as a belt over the braces; raising it is a schema change with a reason, not an
operator's dial.

### S35 · applied · §3.3 `seats`, §4.3
**`connecting` and `needs_checkpoint` fold into `provisioning` plus a `connectPhase` field.** §4.3
axis 1 lists nine connection states, two of which are labelled "our tracking", and the schema had
nowhere to put them: `unipileStatus` is Unipile's six-value union and `governState` is our six-value
lifecycle. WPU7 implements the transition table and could not have stored two of its states.
**The state count stays at six on both axes** and the two rows get a home in `connectPhase`,
`checkpointType` and `connectIntentExpiresAt`.

### S36 · examined, no change · §3.3
**The eleven logical tables do not merge, and here is why each candidate fails.**

| Candidate | Why it fails |
|---|---|
| `decisions` into `runs` | They are 1:1 on a slot run and **1:N on a poll run**, which fans out one decision per seat per poll type. A merge would either lose rows or denormalise the ledger |
| `observedInvitations` into `actionEvents` | One is a costed append-only spine keyed on `occurredAt`; the other is an upsert keyed on `(seatId, invitedUserId)` whose `firstSeenAt` is **never** updated (I11). One table cannot be both |
| `slots` into `dayPlans` as an array | The 8,192-element cap is irrelevant at 16 slots a day, but **every cancellation would rewrite the whole plan document**, and the per-slot scheduler job id has to live somewhere addressable so a pause or a re-draw can cancel it |
| `control` as one document | Two rows. Saves nothing and costs the per-seat scope |

**The count was wrong; the shape is right.** That is the honest answer, and inventing a merge to
hit a lower number would have made the schema worse.

### Also examined and deliberately kept
**The four crons** are the right four, and the two real cron problems were missing jobs rather than
surplus ones (G9, S33). **The six governor lifecycle states** each carry a distinct rule, and
`ramping` versus `active` is load-bearing because the accept-rate floor exempts a ramping seat.
**The reason vocabulary** is sixty-odd codes across six stages; that is the price of a closed list
under the ledger law, and the `reasons.py`-to-`reasons.ts` mirror test already stops it drifting.
Cutting the six informational `govern:` flags was considered and rejected: `ledger.py`'s `flag()`
is a shared repo mechanism, and removing them is churn rather than simplification. **The `campaigns`
table** is already the minimum that satisfies four Protocol methods plus the per-campaign send
window. **`webhookReceipts`' 30-day retention** is longer than §6.5's "at least a day" and stays,
because it is a tiny table and the extra 29 days buy redelivery after our own downtime.

---

## Lens 3 · Gaps neither pass covered

### G1 · **blocker** · §2.3, §7.5, WPU1
**The state-to-IANA lookup that the entire send-window design rests on does not exist anywhere in
this repository.** F5 made the recipient's timezone the load-bearing input to every window
decision, and both §2.3 and §7.5 say it is "derived from the account's US state through the
state-to-IANA lookup", as though naming an existing thing. A grep of `tools/` finds no such table
and no `zoneinfo` use at all. Three sub-gaps behind it:
1. **No owner file.** The lookup is needed in **Python** (WPU9 writes the zone onto the order) and
   in **TypeScript** (the governor evaluates the window). Two languages, one table, exactly like
   `reasons.py` and `reasons.ts`, and nobody had assigned it.
2. **No rule for split states.** Fifteen states span two zones: Alaska, Arizona, Florida, Idaho,
   Indiana, Kansas, Kentucky, Michigan, Nebraska, Nevada, North Dakota, Oregon, South Dakota,
   Tennessee, Texas. Arizona additionally does not observe daylight saving.
3. **No answer for a missing state.** The state comes from the **company's** `primary_location`
   in Attio, an enrichment field that is not always populated, and §2.3 said a missing state is "a
   pre-flight refusal, never a silent fallback".

**Change applied.** `tools/linkedin/timezones.py` is the source, `convex/timezones.ts` the tested
mirror, both WPU1's, with the same mirror-test pattern `reasons` already uses. **Split states
resolve to their westernmost zone**, which is the conservative direction: it opens the window later,
so a recipient who is really in the eastern half is contacted later in their own day rather than
before their day opens. Arizona is `America/Phoenix`, a real IANA zone, never a fixed offset.

**And one posture change, which is the interesting part.** A missing state now defaults to
`America/Los_Angeles`, **flagged and counted**, rather than refusing. The arithmetic is why: from a
Dubai seat, the Pacific window of 09:00 to 17:00 intersected with the seat's 07:00 to 23:00 sanity
range is 20:00 to 23:00 Dubai, which is **12:00 to 15:00 Eastern, 11:00 to 14:00 Central, 10:00 to
13:00 Mountain and 09:00 to 12:00 Pacific**. It is provably inside every continental-US recipient's
own 09:00 to 17:00 window, so the default cannot send out of hours for anybody. The refusal would
have silently dropped every lead whose company Attio has not enriched, which is a volume hole nobody
would have seen. A non-US or unknown country is still refused, because the proof only holds across
the continental US. **This is flagged for Luka in §13.4 as a posture change, and it is one line to
reverse.**

### G2 · major · §6.7
**The high-water mark handles an invitation disappearing; it does not handle a human withdrawing
one.** `observedInvitations` never deletes, so a row that leaves the pending list still counts
against the rolling 7-day budget, which is correct: a withdrawn invitation consumed a real LinkedIn
action. But §6.1 already establishes that **disappearance does not distinguish an accept from a
withdrawal**, and the accept-rate floor reads the same rows. A human clearing their own pending pile
by hand therefore deflates the seat's measured accept rate and **can trip the 20% freeze or the 15%
halt on a seat that is behaving perfectly**.
**Change applied.** Three rules. The budget denominator keeps every row. The accept-rate denominator
drops a row **only on positive withdrawal evidence** (Unipile reported it, or the withdrawal was
ours); a bare `resolution: unknown` stays in, because treating an unknown as a withdrawal is how a
seat talks itself out of its own floor. And the daily report prints the `resolution: unknown` count
per seat, which is the only signal available that a human is withdrawing by hand. Q9's four-week
audit is what turns it into a number.

### G3 · major · §4.1, §4.4, §4.7
**Who is paged when the throwaway's session dies at 02:00, and what it costs.** The canary runs
**Hosted Auth**, and note 01 §1.6's "retry hourly for 4 hours, then ask the human" is the **cookie**
path. Hosted Auth has **no automatic reconnect of any kind**: it needs a human, in a browser, on
that account. Note 01 says nothing anywhere about time of day, and neither did the PRD.
**Change applied.** Stated plainly rather than avoided. A night-time Hosted Auth disconnect is a
seat down until somebody wakes up, and that is acceptable because a disconnected seat sends nothing:
every freshness budget in §6.2 fails its refresh and holds its write, so the failure mode is lost
throughput, not a burned account. **Mahan is paged for the throwaway, Luka escalates at 24 hours**,
which is the ownership decisions batch 3 already set.
**And the interaction that actually costs something.** §2.3 and §4.3 reset a seat with no writes for
more than 5 consecutive days to ramp W1. A Friday-night disconnect noticed on Monday is three days
and harmless; one noticed the following Wednesday is six and **silently throws away four weeks of
ramp**. So the daily report prints **days since last write per seat**, and the Slack line fires again
at day 3 naming the reset that lands at day 5. A ramp reset should never be discovered from the cap.

### G4 · minor · §3.8, WPU5, WPU8
**Attio's rate limits and the mirror's retry posture were unstated.** `tools/ingest/attio.py`
already encodes them: **100 reads and 25 writes a second**, self-throttled to 50 and 15, with
exponential backoff on 429 and 5xx across 5 attempts. The Convex mirror (`attio.ts`) inherits none
of that, and F11 gave it a repair sweep without a rate-limit or retry rule.
**Change applied.** At roughly **75 mirror writes a day** the limit cannot bind, so the rule is the
simple one: **the mirror never retries inline.** A 429 or 5xx leaves `mirroredAt` unset and returns;
the reconciler picks it up on the next pass. An inline backoff inside an action would hold one of
the **eight** concurrent scheduled slots for the length of its wait, which is a real cost for a
failure mode our volume cannot produce.

### G5 · major · §5.1, §7.3, §11.1, §3.3
**The `note_requires_hook` gate existed in three places that disagreed and was missing from the two
that matter.** §11.1's D8 row says it is "carried as `note_requires_hook` in the sequence
definition" and points at §7.3; the schema has `enrollments.noteRequiresHook`; §7.3's rendering
rules never mention it; **§5.1's sequence-definition format has no such key**; and **§3.2's order
contract does not carry it**. The citation is also wrong: note 03 §(c.1) never mentions it, and its
own open question 9 leaves the hook-covers-the-note question unresolved. The real source is note 08
§9.6's order-payload sketch.
**Change applied.** `request.requires_hook` added to §5.1's format with a loader rule; `noteRequiresHook`
added to the `campaigns` table, where a per-campaign decision belongs; carried on the order; and
frozen onto `enrollments` with the copy. The gate **excludes at pre-flight, before enrollment**
(§7.3 rule 1), never holds at send time, because by the time a slot fires the copy is already
rendered and frozen and a missing hook at that point is a bug the no-brace gate should have caught
three days earlier.

### G6 · **major** · §5.7, §8.4, WPU9
**Lead deduplication lived entirely in the planner, and the engine was told never to create an
unauthorised enrollment with no way to check.** §5.7 says "the engine inherits these and must never
create an enrollment the planner did not authorise", and then every rule is implemented at fill
time in Python. A planner run and an order post are separated by a network hop, a retry and possibly
a crash, so "the planner already checked" is a hope. There was also **no index** that could have
answered the question: `enrollments` carried three indexes, none on `personId`.
**Change applied.** A table naming where each rule is enforced, and `POST /orders` now refuses **at
acceptance time inside Convex**, in the same mutation that would create the enrollment, on the new
`by_personId_and_state` index: a person with any non-terminal LinkedIn enrollment on **any** seat is
refused with `sequence:duplicate_profile`, and so is the second of two orders for one person inside
one dispatch batch (which `orderKey` idempotency does **not** cover, because two campaigns give one
person two different keys).
**And the honest limit, recorded rather than papered over.** The engine cannot see the email lane at
all: those enrollments live in Attio and never reach Convex. So the one-channel-per-person-per-14-days
rule is enforced by Python at fill time **and** re-checked at `beginSend` through an extended
suppression payload that carries the end of any open email-channel window, under the same freshness
budget, failing closed. The planner decides who is eligible; the engine decides whether that is
still true immediately before the one fetch, which is what `beginSend` was already for.

### G7 · minor · §7.3
**A variable that goes stale between rendering and sending.** Python renders every step's copy at
enrollment, and `enrollments.steps` freezes it with a `bodyHash`. Message 3 can fire more than ten
business days later. If the company renames itself in between, we send the old name, and nothing in
the PRD said so.
**Change applied.** Recorded as a deliberate choice with its reason: re-rendering at send time would
break the two things that make the send path provable. `bodyHash` is what the verifier compares a
read-back message against byte for byte (§5.5), and `orderKey` includes `stepBodyHashes`, so
re-rendering would either invalidate the key or silently send different words than a retry of that
key promised. **A copy change is a new campaign, never an in-place edit of a live enrollment**, and
`orderKey` reuse with different immutable content is already a 409, which enforces it. The cost is a
stale company name on a small share of follow-ups.

### G8 · minor · §3.3, §9.6
**Three tables had no retention rule at all.** The TTL discussion named four expiring tables and
said "three", and the actions spine, the outbox and observed invitations are declared kept for ever.
That leaves `dayPlans`, `slots`, `enrollments`, `seats` and `campaigns` with **no rule stated in
either direction**. `slots` grows at roughly 16 per seat per day.
**Change applied.** Two exhaustive lists. `dayPlans` and `slots` expire at 90 days as pure
scheduling residue that nothing reads once superseded (each gains a `by_expiresAt` index and stays
inside the three-index rule). `enrollments`, `seats` and `campaigns` are kept for ever, which §9.6
already promised for enrollment history. **Anything on neither list is a schema bug, not a sweep
oversight.**

### G9 · **major** · §3.6, §3.8, §5.5, WPU5
**The reconciler had no schedule.** §3.6 declares four crons and none of them runs it. §5.5 says
"on start-up the engine sweeps every `*_sending` row older than the call timeout" and **Convex has
no start-up**. §3.8's F11 mirror repair says "the existing sweep re-runs every mirror", which is
ambiguous between `sweep.ts` (WPU2's TTL deleter, which only deletes rows past `expiresAt`) and
`reconcile.ts` (WPU5's). Under the ambiguous reading the mirror repair had **no owning file at
all**, since `sweep.ts` is not in WPU8's or WPU10's `files_allowed`.
**Change applied.** The reconciler runs on the **30-minute poll pass**, after the polls, called from
`poll.run`. §5.5's "on start-up" now means "on the next poll pass". The mirror repair is the
reconciler's, explicitly, and `sweep.ts` only ever deletes.

### G10 · major · §3.10, WPU4
**The test harness cannot write the test that F2 exists for.**
`t.finishAllScheduledFunctions(vi.runAllTimers)` drains the scheduled chain **at one instant**, so
`beginSend` runs at the same `now` as its own reserve and the late-execution re-check can never
fail. That re-check is the whole of F2 and half of F7. A suite written the obvious way would be
green and would have tested neither.
**Change applied.** Two rules, both carried as WPU4 constraints. Every write-path mutation reads
`Date.now()` **once**, at its start, and passes it down rather than re-reading it (which also matches
the production fact that a Convex mutation's clock is fixed for the transaction, and is why the
jitter lives in the action *between* two mutations). And at least one named test advances
`vi.setSystemTime` by twenty minutes between the reserve and `beginSend`, crosses the recipient's
window close inside that gap, and asserts `send:begin_refused` with the claim released and the row
late rather than re-anchored.

### G11 · major · §3.8, WPU10
**The ledger law is stated per run, and this engine never finishes.** `tools/ingest` runs once,
balances and exits. The engine wakes roughly a hundred times a day for ever. The law still holds run
by run, but **a day of balanced slot runs does not answer the question the report exists to
answer**, which is whether every row that should have moved today actually moved.
**Change applied.** The daily report is specified in two halves. **Half one**, the law restated: for
each of `select`, `govern`, `send`, `record`, the day's `arrived` equals the day's `passed` plus
`stopped`, summed over every run, every stop by id and reason, and the clarifying rule that **a row
never picked up is neither passed nor stopped, because it did not arrive**. **Half two**, nine
continuity lines a run-based ledger cannot carry: due/sent/held-by-reason/late with the oldest
lateness in hours; `needs_human` rows and seats blocked on an uncertain attempt, each named; days
since last write per seat (G3); enrollments created versus invitations sent as two numbers; human
invitations observed and the `resolution: unknown` count (G2); rows held by `govern:no_window_today`
per cohort and the `recipientTzSource: default` count (G1); webhook loss and detection lag with
denominators, in separate blocks from organic invite-to-accept time (F12); alerts with no
`alertedAt` (S31); and budget consumption.

### G12 · **blocker** · §5.5, §3.9, WPU7
**A `needs_human` row had no human verb, and a seat could enter a state only a human can leave with
no door.** Invariant I6 says an uncertain attempt "keeps blocking the seat until the reconciler or a
human resolves it". §5.5 parks unresolved attempts in `needs_human`. §3.3 says nothing in
application code may clear `activeAttemptId` except `record` and the reconciler. And `control`'s
verb list is `pause`, `resume`, `seatPause`, `seatResume`, `setDryRun`, `halt`, `release`, `status`,
**none of which touches an attempt or an enrollment**. `release` un-halts a seat; it explicitly does
not un-block an uncertain attempt (§3.9 says so). So a genuinely ambiguous send stops that seat for
ever.
**Change applied.** A seven-step runbook in §5.5 (who, what to look at, what to open, which button),
and **two new human-only control verbs**. `control:resolveAttempt` records what LinkedIn itself
shows: `sent` promotes the outbox row with the discovered id and keeps the action event's original
`occurredAt` so the rolling window stays honest; `not_sent` releases the claim and **leaves the
budget charged**, because the attempt happened even if the artefact did not. `control:resolveEnrollment`
ends a parked enrollment with a terminal outcome from the closed list, sends nothing and never
un-cancels a sequence. Both record who, when and why, and neither is reachable from application
code, which is the same three rules §2.4 puts on the kill switch.

### G13 · major · §3.1, §3.2, §3.7, WPU11
**Two credential rules, one self-contradictory and one unworkable.**
**The deploy key.** §3.1 says production is "reached with `CONVEX_DEPLOY_KEY` in `.env`", §3.7 says
that "makes it non-interactive for CI and the swarm", and WPU11's own constraint says "never a
production deploy key". A Convex deploy key is a **full-access admin credential**: it can read every
table including every message body, and it can push code. Putting it in the file the swarm reads
hands that to every agent in every package, which is exactly what §3.2 built the shared-secret
facade to avoid.
**Change applied.** `.env.local` holds the dev deployment and packages use `npx convex dev --once`;
**the production deploy key lives in Luka's own shell or in CI and nowhere this repo's tooling
reads.** Q22 stays open and would not change this if it resolved.
**The facade secret rotation.** §3.2 says the key is read per request so "the old value stops working
the moment the new one lands", which is true and is the problem: between `npx convex env set` and
the `.env` edit, every in-flight order post gets a 401, and **a 401 is on none of §5.5's
positively-classified non-delivery lists**, so each becomes an unknown submission needing resolution
through `GET /orders/{orderKey}`.
**Change applied.** Rotation is **`control:pause`, set both sides, resume**. For two seats that is a
minute and is strictly simpler than teaching the router to accept two keys during a window.

### G14 · **major** · §3.2, §6.2
**`GET /suppression` cannot be implemented as specified, and the route was defined in two opposite
directions.** §3.2's contract table defines it as Python asking the engine ("every suppression **the
engine knows**"). §6.2's freshness table defines it as the engine's refresh call, "which reads Attio
rather than a local mirror". And §3.4 step 3 puts the suppression check inside **`beginSend`, which
is a mutation**, and a Convex mutation cannot make a network call. Under §6.2's reading the check is
unimplementable; under §3.2's reading I15's fail-closed-on-fresh-Attio-data promise is not kept.
**Change applied.** **Direction reversed: `POST /suppression` is a push from Python**, sent on every
dispatch and every event-ingress write, carrying each suppression with the `asOf` of the Attio read
behind it. The engine stores it; `beginSend` reads the stored `asOf` and **fails closed** when it is
older than §6.2's 15-minute budget, stopping the row with `sequence:suppression_stale`. The payload
also carries each person's open email-channel window, which is the only way the engine can see the
one-channel rule at all (G6).
**And the consequence, stated in §6.2 rather than hidden.** "Fails closed" here means the seat stops
writing to anyone once the push is 15 minutes stale, which is the correct direction and is also **the
one place in the design where an outage in Python stops the engine**.

### G15 · minor · §9.5, §10.4, WPU3b
**WPU3b's writes are not under the governor, while §9.5 asserts that every call in every stage is.**
F13 made "every call in every stage is budgeted" a rule and wrote "there is no 'unrestricted' read
anywhere in this document any more". F15 then added WPU3b, a standard-library Python probe that runs
**before the governor exists** and touches no file under `convex/`. Its 2 invitations, 2 messages, 1
withdrawal and 6 profile fetches are bounded by the probe's own hard counters and allow-list, not by
`decide()`.
**Change applied.** Recorded as the one stated exception, with the arithmetic that makes it safe
rather than the claim that it is not an exception: 2 invitations is under half of ramp W1's 5 a day,
and the probe's writes are folded into the seat's rolling 7-day window by the **first invitations
poll**, as `source: "human"` rows with no `actionKey`, exactly like a hand-sent invitation. So the
seat's first governed week starts with two invitations of consumption already on the books, which is
correct and now visible. The throwaway's `humanReserve: 0` is also correct, because the reserve
covers **unobservable** human use and these writes are observed.

---

## Decisions requested from Luka

None of the three blocks wave 1. Two carried-over decisions (**D11** narrower daily-driver window,
**D12** holiday calendar) are unchanged and still open.

### D13 · Does the canary run the content lane, and therefore the copy-variant machinery, from stage 1?
**The trade in one sentence.** Podcast and mentorship vary by `{{outreach_hook}}` and need no
variant machinery at all (§7.4), so dropping the content lane from stages 1 to 3 takes WPU8's
variant parser and deterministic assignment off the critical path, at the cost of the canary never
exercising the one lane whose copy is byte-identical across recipients.
**Recommendation: run all three.** The variation hazard is the one §7.4 itself calls real but
unproven, and a canary that never tests it has not tested it.

### D14 · Does the engine really keep full message threads for 12 months?
**The trade in one sentence.** This is Luka's own batch-4 decision, so a reviewer should not quietly
undo it, but **nothing in this design reads an old message**: §1.3 has no inbox UI and both senders
read and reply in LinkedIn's own inbox, the freshness rules need days rather than months, and §9.6
already names message bodies as the retention liability that forced backups out of git.
**Recommendation: ask.** A 90-day retention would serve every reader this design actually has and
shrink the liability by three quarters.

### D15 · Does §9.5 stage 1 run through the planner, or does Luka hand-pick the first week's cohort?
**The trade in one sentence.** Hand-picking 25 people defers WPU8 and WPU9, 3.5 days and the whole
facade interface, until after the first real LinkedIn action, so the account-safety evidence arrives
sooner; running the planner proves the whole chain before volume grows.
**Recommendation: run the planner.** S23 established that real prospects are invited from stage 1
either way, and a hand-picked week would prove the governor while leaving the exclusivity rules, the
suppression push and the order contract untested at the exact moment they start to matter.

### One posture change applied without asking, flagged so it is seen
A recipient whose company has no US state used to be a **pre-flight refusal**. It is now a **flagged,
counted default** to `America/Los_Angeles` (G1), because that window is provably inside every
continental-US recipient's own hours and the refusal would have silently dropped every lead whose
company Attio has not enriched. It is one line to reverse if Luka prefers the refusal.

---

## What was changed, and validation

**Files edited.** `context/process/12-linkedin-engine-prd.md` (v1.1 to v1.2, with a new §13 and a
version line), `context/process/wp-specs.json` (WPU entries only; WPU13 added),
`context/process/workflows/wave-linkedin-engine-1.js` and
`context/process/workflows/wave-linkedin-engine-2.js` (the `const args` line only). Nothing was
committed and no network call was made.

**Package changes, and where they land.** WPU1 gains `timezones.py` and `timezones.ts` with their
mirror test (G1). WPU2 gains the thirteenth table, the `stages` array on `runs`, the fourth index on
`enrollments`, the six expiring tables, the `connectPhase` fields, `noteRequiresHook` on `campaigns`
and the `maxActionsPerTick` pin. WPU3b gains the stated governor exception. WPU4 gains the withdrawal
as a due step and the clock-advance test. WPU5 gains the reconciler's schedule and the mirror-repair
ownership. WPU6 and WPU9 agree on ten routes. WPU7 gains the two human verbs. WPU9 gains order-time
dedupe, the suppression push and the email-to-person translation. WPU10 gains the daily-report
contract and loses the alert repair sweep. WPU11 loses the restore rehearsal and gains the two
credential constraints. WPU12's no-real-prospect constraint is corrected. **WPU13 is new.**
Budget 22.0 to **23.0 days**, which is the rehearsal being costed rather than scope growing.

**Validation run.**

```
1. python list-field checks
   14 WPU specs, list fields typed, keys match wp, deps resolve, acceptance non-empty: PASS
   WPU estimate total: 23.0 days
   scope: 16 non-WPU specs and all top-level keys byte-identical to HEAD: True

2. node parse of both wave scripts
   PASS wave-linkedin-engine-1.js   meta+body parse, args JSON ok, specs = [WPU1, WPU2, WPU3]
   PASS wave-linkedin-engine-2.js   meta+body parse, args JSON ok, specs = [WPU3b]
   control: the committed HEAD version parses identically under the same check

3. byte-equal embedded specs
   wave-linkedin-engine-1.js  WPU1 True   WPU2 True   WPU3 True
   wave-linkedin-engine-2.js  WPU3b True
   repo / date / common_reads preserved in both scripts: True

4. no em dash in anything this pass wrote
   PRD 0 | review 0 | wave-1 0 | wave-2 0 | wp-specs WPU entries 0
   (the 12 em dashes in wp-specs.json are pre-existing, in the WP11 to WP15 email specs)

5. every S/G finding id cited in the PRD body is indexed in section 13: none missing
```

`wp-specs.json` was re-serialised at its original `indent=1`, so the diff is 87 insertions and 24
deletions confined to WPU entries rather than a whole-file reformat.

The wave scripts are workflow-tool scripts, not ES modules: they combine an `export const meta`
header with a top-level body that uses `await` and `return` against an injected `args`. An `import`
of them fails on `Illegal return statement`, which is a property of the file format and not of these
edits, so the parse check evaluates the header as a module and the body as an async function body.
The committed HEAD version is checked the same way as a control and passes identically.
