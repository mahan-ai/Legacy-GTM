# 14 · Review pack: the LinkedIn engine implementation plan, for the architect

You have not seen this repo before. This pack gives you what you need to critique the
implementation plan for Nairon's own LinkedIn outreach engine, built on Unipile's raw API
primitives with a Convex backend. Nothing in this engine is commercialised; it is internal
tooling for two people's own LinkedIn accounts. Your job is not to approve or reject the
business idea. It is to find the holes in the engineering plan before code gets written against
it: wrong invariants, races the design hand-waves past, a boundary that leaks, an estimate that
is fiction, a single point of failure nobody named.

---


> **For an AI reviewer:** use the single bundle `context/process/review/linkedin-engine-review-bundle-2026-09-17.md` (1.26 MB, 14,400 lines, 23 documents inlined in full, with the review request and the JSON output schema at the top). This pack is the human-facing index of the same material.

## 1 · One-page brief

**What is being built.** A sequencer for LinkedIn outreach (connection request, then up to three
follow-up messages) that Nairon owns end to end, instead of renting one. It runs on Unipile
(a vendor that exposes LinkedIn's raw actions over an API: send invite, send message, list
relations, webhook on events) with zero built-in campaign logic, pacing, or sequencing.
Everything above the raw call (who gets contacted, how fast, what happens on a reply, how a
restriction is handled) is code this repo now owns.

**Why.** Three forcing facts:
- The incumbent, HeyReach, costs $158/month for two seats and owns the pacing, the sequence
  tree, and the accept-detection logic. Its own published ceiling (200/week) is a rate no
  credible practitioner runs anywhere near, and there is no way to turn it down from inside a
  vendor's UI-driven campaign object.
- Per-lead sender routing, custom stop rules, and Nairon's own ledger (the same "every row is
  accounted for" discipline that governs the email pipeline) are hard or impossible to express
  inside a vendor's campaign object.
- Unipile is the most credible vendor at the primitive layer and costs EUR 49/month flat for up
  to ten accounts. A build here is a control decision, not a cost decision: a comparable
  sequencer already exists as a $19/month product built on the same primitives.

**The runtime and boundary decision.** The engine runs on **Convex**, a transactional
TypeScript backend. Python (the existing ingest pipeline) keeps deciding *who* gets contacted
and *what the words are*; Convex decides *whether, when, and how* the action actually happens.
They meet at five HTTP routes guarded by a shared secret, plus one Unipile-webhook route guarded
by Unipile's own HMAC. This reverses an earlier design (Lambda + DynamoDB) once the swarm found
that Convex's mutations are real ACID transactions, which removes the need to hand-build a
lease-and-lock protocol for "one write in flight per seat, ever."

**The safety thesis, in five sentences.** LinkedIn publishes no numeric caps and punishes two
distinct things: behavioral bursts and multiple concurrent live sessions on one account. A
component called the governor is the sole gate on every write, drawing a randomised daily quota,
enforcing a rolling weekly ceiling, and answering only `allow`, `defer`, or `halt` for every
single action, with every answer logged. The single most expensive mistake identified anywhere
in the research is retrying through a wall: once flagged, LinkedIn treats retries as escalation,
so the entire design chooses to halt and page a human rather than ever retry an ambiguous
failure. Detection is poll-first by design: the webhook is treated as an accelerator only, never
a dependency, because Unipile's own docs say the connection-accepted event can silently lag up
to eight hours or simply never arrive. Because being too slow costs a slower quarter and being
too fast costs a seat for a month, every default in the plan leans slow.

**The rollout plan.** Mahan's throwaway LinkedIn seat runs the canary alone at 5 invites/day,
ramping over four weeks to 16/day, with a battery of stop conditions (any checkpoint, any 429,
accept rate under 20%) that reset the seat to week 1. Only after that seat holds the steady band
cleanly for two weeks does Mahan's real seat join; only after his real seat holds two more clean
weeks does Luka's seat (currently on HeyReach) start migrating, at 8/day, not at HeyReach's prior
40/day. HeyReach stays live and paid throughout, so a rollback costs one re-activation, not a
rebuild.

**Current status.** Nothing is built except a Convex project scaffold pointed at
`tools/linkedin/convex/`, with no schema, no governor, and no functions in code today. The 2,801
line PRD and twelve work-package specs (WPU1 through WPU12, 21.5 engineering days) were
completed and "wave 1" (the governor, the schema/control skeleton, and the Unipile transport
mock) was declared launched on 2026-09-17, the same day this review pack was requested. You are
reviewing a plan, not a diff.

**How your critique gets consumed.** This is not a one-way readout. Findings that change a
design decision go into `context/process/decisions.md` as a dated entry; findings that change
what a work package must do or verify go into `context/process/wp-specs.json` (the WPU1–WPU12
specs) before that package is built. The two decisions still open (D11, D12, section 4 below)
and any new ones your review surfaces are meant to be closed before the wave they would affect,
not after code exists that assumed an answer.

---

## 2 · Reading order

| # | File | What it is | Why it matters | Minutes |
|---|---|---|---|---|
| 1 | `context/process/12-linkedin-engine-prd.md` (header, §1–3, §9–11) | The centrepiece: why, the safety model, the architecture, the incident runbook, the open questions | Everything else is evidence for or context around this document. Read it first and read it whole where indicated | 45 |
| 2 | `context/process/decisions.md` (2026-09-16 and 2026-09-17 entries) | The dated record of every call Luka made: vendor choice, runtime choice, the twelve grill answers (D1–D10), the boundary | The PRD cites these constantly as "already law." You need to see the actual decision, not just the PRD's summary of it | 15 |
| 3 | `context/process/11-linkedin-heyreach.md` | The integration contract: how the LinkedIn lane plugs into the existing planner/dispatch/CRM machine, unchanged by the vendor swap | The engine's job is to be a drop-in replacement at this contract. If the contract is wrong, the new engine inherits the bug | 10 |
| 4 | `context/process/13-linkedin-engine-setup.md` | The one-page runbook of external accounts Luka set up (Convex project, Unipile workspace, the throwaway seat, Slack) | Grounds the plan in what actually exists today versus what is still notional | 5 |
| 5 | `context/research/linkedin-engine/02-governor-and-pacing.md` | Component research for the safety-critical piece: verified numbers, re-derivations, the source credibility for every knob | The governor is "the one component where a bug costs a seat rather than a sprint." Worth checking its evidence, not just its conclusion | 20 |
| 6 | `context/research/linkedin-engine/08-convex-runtime.md` | Verified Convex platform facts (limits, scheduling guarantees, webhook mechanics) the runtime decision and PRD §3/§10 are written against | This is the evidentiary basis for the whole runtime pivot. If a fact here is stale or misread, §3 of the PRD inherits the error | 20 |
| 7 | `context/research/linkedin-engine/03-sequence-engine-and-state.md`, `05-accept-and-reply-detection.md` | Component research for the per-lead state machine and the accept/reply detection layer, including two ported open-source repos' actual bugs | Names the specific double-send and false-negative bugs the design claims to have fixed. Worth checking the fix, not just the claim | 25 |
| 8 | `context/research/linkedin-engine/01-seat-session-and-checkpoints.md`, `04-runtime-and-storage.md`, `06-messaging-and-copy.md`, `07-safety-ops-crm-and-rollout.md` | The remaining four component notes: seat auth/session risk, the superseded runtime design, messaging/copy rules, and the incident/rollout playbook | Each is cited throughout the PRD; skim each for its top verdict, not full text | 20 |
| 9 | `context/research/unipile-reliability-2026-09-17.md`, `unipile-prior-art-2026-09-17.md` (verdicts) | Unipile's own reliability/vendor score, and the prior art (two MIT repos) the governor and sequence engine are explicitly built from | Explains why so much of the design cites "note 02 §(e)" or "openclaw"; this is where those artifacts come from | 10 |
| 10 | `context/research/linkedin-outreach-alternatives-2026-09-17.md`, `swarmhit-…`, `aimfox-…` (verdicts) | The vendor bake-off that preceded the build decision | Confirms the build-vs-buy call was evidence-driven, not a default. Verdicts only, not full text | 10 |
| 11 | `context/process/wp-specs.json` (keys WPU1–WPU12) | The twelve buildable work packages: titles, dependency order, day estimates | This is what the 21.5-day estimate is made of. Check the shape, not the JSON syntax | 10 |
| 12 | `tools/linkedin/CLAUDE.md` | The tool's own operating rules: layout, dry-run default, where secrets live | Confirms today's actual code state: scaffold only | 3 |
| 13 | `tools/CLAUDE.md` | The ledger law every tool in this repo obeys: `arrived = passed + stopped`, every stop has a reason code, every run is a committed report | The governor's invariant I3 and the whole "balanced ledger" idea in the PRD is this law applied to a new domain. Read this to see the law it is inheriting | 3 |
| 14 | `context/system.md` (§1–3) | How the wider machine works: the four systems (Attio, Notion, Hive, gtm-hub) and their separation of concerns, and the ingest pipeline this engine plugs into | Orients you in the larger system this engine is one lane of. Without this, the PRD's constant references to "the planner," "the sweep," and "Attio's outcome vocabulary" are ungrounded | 15 |
| 15 | `context/process/09-agent-operator.md` | The operator running all of this is a Claude Code swarm of subagents, not a person at a keyboard, executing named CLI verbs in guarded batches | Explains who actually runs the code you're reviewing, and why the PRD insists on named control verbs, dry-run defaults, and committed reports rather than an interactive console | 8 |

**Total: roughly 3.5 hours** for the full pack. If you have less time, items 1, 5, 6, 9, and 13
are the load-bearing 90 minutes.

---

## 3 · What to critique

Fifteen pointed questions, each mapped to the PRD section and research note it should be checked
against.

1. **The Python/Convex trust boundary (PRD §3.2).** Five HTTP routes carry a shared secret
   (`x-engine-key`) that lives on Luka's machine and in CI. Is a static shared-secret header
   sufficient isolation for a boundary where one side (Python) can enrol arbitrary people into an
   automated outreach sequence on a real LinkedIn account? What happens if that key leaks: is
   there a revoke-and-rotate path that does not require a full redeploy? The PRD itself flags this
   as provisional pending open question Q22 (can a Convex deploy key be scoped instead); is that
   the right thing to leave open into wave 1, or should the key-scoping question be answered before
   any route ships?

2. **The reserve-send-record path under Convex's at-most-once semantics (PRD §3.4, §3.2; note 08
   §1.9–1.11).** Convex scheduled actions are explicitly *not* retried on failure. The design's
   answer to a mid-flight crash is an `indeterminate` state that a later poll must reconcile. Walk
   the actual failure window: the `reserve` mutation commits, `ctx.scheduler.runAfter(0, send.run,
   …)` is scheduled, and the process running `send.run` dies after the Unipile call lands but before
   `send.record` executes. Is there really no window where a message goes out with no local record
   of it at all, given that the action and the mutation that observes its result are two separate
   Convex primitives?

3. **The 8-concurrent-scheduled-jobs budget (PRD §3.6).** The plan asserts five seats "cannot
   collide by construction" because the day-plan draw de-collides slots within 60 seconds. But the
   budget is shared across `tick.runSlot`, `send.run`, `poll.run`, the sweep, the report, and
   `events.process` (roughly 150/day, scheduled from webhook receipts, arriving in bursts). Has
   anyone modeled the worst case where a burst of webhook deliveries lands in the same second a
   slot fires? The PRD calls an overflow "harmless, only lateness"; is that true if lateness
   pushes a send outside the recipient's local business-hours window, which the design elsewhere
   treats as a hard sendability gate?

4. **Poll-first detection versus the webhook (PRD §6, invariant I16; note 05 §1.1–1.4, §5).**
   The design's central safety claim is "the engine is correct if every webhook is lost." Is that
   actually achieved, or only for state that matters to *safety*? Specifically: message-1 timing
   depends on knowing when an accept happened (10 to 90 minutes after detection). If the webhook is
   lost and the poll only runs every 4 hours (relations) or hourly (invites), does a delayed
   detection silently violate the "not-instant" anti-bot timing rule in the other direction, i.e.
   does the fallback path accidentally make the system *safer* on timing but *worse* on inbox
   staleness, and is that trade-off actually intended or just discovered ad hoc when you read the
   two sections together?

5. **The lease-to-fence replacement (PRD §3.4; note 08 §1.9, §9.1).** The prior Lambda design used
   a 90-second lease with a fence token; Convex's design drops the lease entirely and relies on
   "the mutation is the critical section" plus a `fence` integer bumped on every reserve. This is
   asserted to be strictly safer, contingent on Convex mutations being genuinely serializable under
   optimistic concurrency control (OCC), which the PRD itself lists as **unproven** (open question
   Q19, deferred to WPU11 on the dev deployment, not tested in wave 1). Is it sound engineering
   practice to build sequence-engine and detection layers (WPU4, WPU5, waves 2 and 3) on top of a
   fencing mechanism whose core correctness property has not yet been empirically verified? Should
   Q19 be pulled forward, ahead of WPU4, rather than run in WPU11 after most of the system is built?

6. **The day-plan/slot design (PRD §3.3 `dayPlans`/`slots`, §5.4).** Slots are drawn once per
   seat-local day and each is bound to a `ctx.scheduler.runAt` job whose precision is explicitly
   undocumented by Convex ("we try pretty hard to be on time, but there are no guarantees", PRD
   open question Q20). Given that the minimum-gap floor (90 seconds) and the "never a constant gap"
   anti-fingerprinting requirement are both timing-sensitive, how much scheduling jitter can the
   design actually absorb before the *variance itself* becomes a detectable pattern, and has that
   threshold been computed anywhere, or is Q20 also a "test at WPU11" deferral for something that
   affects the core safety argument?

7. **Human reserve and hand-sent invitation accounting (PRD §2.3, §6.7).** Eight of the eighty
   weekly invitations per daily-driver seat are reserved for hand-sent human activity, and the
   design admits "an invitation sent and accepted inside the same poll hour is never seen at all…
   there is no query that closes this." Is a flat, unmeasured reserve of 8 (open question Q9, also
   unresolved) an adequate safety margin, or is this exactly the kind of number the corpus's own
   standard ("no governor number should come from inference") would reject if applied to itself?

8. **The pending-invitation ceiling (PRD §2.3, §9.5).** Alarm at 250, hard stop at 350, against a
   modeled steady-state of ~170. The vendor evidence behind the *number itself* is rated "Low" by
   the PRD's own credibility scale (only the *existence* of a restriction class is High-confidence;
   the specific threshold is not). Is building a hard stop at 350 sound when the number is
   explicitly acknowledged as a guess dressed as a threshold, and would a narrower alarm band (e.g.,
   250/300) buy meaningfully more safety margin at negligible cost to throughput?

9. **The accept-rate floor (PRD §2.3, §9.5).** 30% target, freeze the ramp under 25%, halve the
   cap under 20%, halt under 15%, sourced from Expandi's 28.5% average across 13.2M requests. Is a
   platform-wide average from a third-party vendor's aggregate customer base (unknown ICP, unknown
   copy quality, unknown seat age mix) a defensible floor for Nairon's own specific ICP and copy, or
   does this need its own baseline before the floor can be trusted to fire correctly rather than
   either freezing a perfectly healthy seat or missing a genuinely bad one?

10. **The Attio state model and E semantics (PRD §8.1, §8.2).** `E` (the KPI the planner stops
    dispatch on) is defined as invitations that "actually reached LinkedIn," read from Unipile's own
    invitation history rather than the local enrollment count, specifically because a human can also
    send invitations by hand from inside the LinkedIn app and those must count against the same
    budget. Does this create a reconciliation gap between "what the planner thinks it dispatched"
    and "what the governor thinks was sent," and if those two numbers diverge in production, is
    there a single dashboard view that shows both, or does someone have to cross-reference two
    systems by hand to notice a drift?

11. **The incident runbook and the pause-deployment gotcha (PRD §9, §3.9).** The design explicitly
    flags that Convex's dashboard "Pause deployment" button *queues* scheduled jobs rather than
    cancelling them, so resuming fires every queued slot at once, the opposite of a safe pause,
    unless the operator remembers to engage `control:pause` first, every time, in that order. Is
    encoding a critical safety ordering as "a rule a human must remember" (PRD's own words: "always…
    and never…") an acceptable design for an emergency-response path, where by definition the
    operator is under pressure and likely to reach for the most obvious button? Should the dashboard
    pause be hidden or guarded in tooling rather than relied on as documentation?

12. **The rollout gates and canary volumes (PRD §9.5).** Four to eight weeks of calendar time
    before Luka's own seat migrates off HeyReach, with volumes (5 → 8 → 12 → 16/day) reset to week 1
    on any halt or any pause over five days. Given that this calendar cost is explicitly
    "not compressible," what is the actual cost of a false-positive halt (a governor bug that
    over-triggers, not a real LinkedIn restriction): does one bad deploy during week 3 cost a
    single day's fix, or does it cost a full ramp reset and weeks of calendar time, and if the
    latter, how much design and test effort has gone into distinguishing "our bug halted this" from
    "LinkedIn actually restricted this" so the reset doesn't fire on a false alarm?

13. **The 21.5-day estimate (PRD §10.1).** The governor (WPU1, 3.0 days) is "re-implemented in
    TypeScript, not ported," explicitly the most complex single component and the one place the
    runtime switch bought no savings. The sequence engine (WPU4, 3.0 days) depends on three prior
    packages and is where two previously-shipped open-source products (YALC, openclaw) are known to
    have shipped real bugs (a rollback-on-timeout double-send, a UTC/local-midnight budget bug, a
    fail-open reply check) that this design must avoid porting. Does 3.0 days for a from-scratch
    sequence engine that must correctly avoid five named classes of bugs from prior art, plus write
    tests proving each is avoided, look realistic, or does the estimate assume the hard design
    thinking (already done in note 03) is the only cost and the implementation is mechanical?

14. **Single points of failure and outage behavior (implicit across §3, §9; note 08).** Name them
    explicitly and check the plan against each: (a) Convex itself down: does every seat correctly
    fail to nothing (no writes) rather than fail open? (b) Unipile itself down: same question,
    plus: does the poll-based reconciler correctly distinguish "Unipile is down" from "our
    connection to Unipile is down" from "the seat itself is disconnected," given all three produce
    similar symptoms? (c) the single Convex deployment carries governor, sequence state, and message
    history for every seat, is there any blast-radius isolation between seats sharing one
    deployment, or does one seat's incident (e.g., a bug that halts globally per invariant I5, "halt
    is sticky and first-reason-wins") risk taking down a healthy seat's cadence too?

15. **Secrets, key rotation, and the decision not to build a UI (PRD §3.7; §1.3 non-goals).** Six
    typed environment variables are declared once in `convex.config.ts`; rotation is a manual
    `.env` edit plus `npx convex env set` plus re-registering the webhook secret with Unipile. Is
    this rotation path exercised anywhere before it is needed in an emergency (e.g., a leaked
    `ENGINE_FACADE_KEY`), or is the first real rotation going to happen under incident pressure? And
    on the no-UI decision: the two senders read and reply in LinkedIn's own inbox, with the
    design's own evidence citing a public operator who called this "workable for 2 people" and
    breaking at 4 to 5, and given seats 4 and 5 are explicitly in scope for this design (PRD §9.5,
    "Seats 4 and 5"), is deferring the UI decision to "whenever it becomes necessary" adequate, or
    does the plan need a trigger condition and a rough design sketch now, before the fifth seat
    makes the no-UI non-goal obsolete mid-flight?

---

## 4 · Open decisions and open questions still on the table

**Two decisions Luka has not closed** (PRD §11.1), neither of which blocks wave 1 but both of
which should be closed before the wave that depends on them:

| # | Decision | The question | PRD's recommendation |
|---|---|---|---|
| **D11** | Daily-driver seat send window | Should the daily-driver seats (Luka's, Mahan's real seat) run a narrower send window than the throwaway, to avoid firing while the human is live in the LinkedIn app at the same time? No evidence either way exists in the corpus | Do not guess: instrument the canary's activity polls and decide at the week-6 gate with real data |
| **D12** | Holiday calendar | Per-seat hand-maintained holiday list, or one shared calendar? No prior art has holidays at all | Hand-maintained per seat now (a dozen dates/year for two people); revisit at seat four |

**The open technical questions (PRD §11.2, Q1–Q22)** are questions no amount of documentation
reading can answer; each names a specific trial that closes it. The architect review should
flag whether any of these are being deferred *past* the point where deferring them is safe:

- **Q1–Q18** are Unipile/LinkedIn behavioral unknowns (real webhook lag, which HTTP error code
  fires at the weekly ceiling, whether cookie auth is truly invisible on LinkedIn's own
  "where you're signed in" page, whether a duplicate send is deduped by Unipile or not). All sit
  in the 48-hour throwaway-seat test list (PRD §10.4), i.e., after wave 1 through 4 are built and
  deployed, not before.
- **Q19 and Q20** are Convex platform unknowns specifically about the fencing/serializability
  claim (does an insert-if-absent over an empty index range actually conflict under Convex's OCC,
  as "true serializability" implies) and scheduling precision (how late does a `runAt` job
  actually fire). Both are deferred to WPU11, near the end of the build, because `convex-test`
  cannot simulate the OCC retry path offline. **This is question 5 above in a different form: is
  it sound to build three waves of functionality on an unverified correctness primitive?**
- **Q21** (how long `decisions` rows live) and **Q22** (can a Convex deploy key be scoped down)
  are lower-stakes and already have working defaults (90-day TTL; the facade pattern as a
  fallback), so these are reasonable to leave open.

---

## 5 · Appendix

### Glossary

| Term | Meaning in this design |
|---|---|
| **Seat** | One LinkedIn account connected through Unipile: today Mahan's throwaway account, later Luka's and Mahan's real daily-driver accounts, and eventually up to five total |
| **Slot** | A single pre-scheduled instant, drawn once per seat per local day, at which the engine is allowed to attempt one action for that seat. The day's whole slate of slots is "the day plan" |
| **Governor** | The single component that decides `allow`, `defer`, or `halt` for every action, on every seat, before anything is sent. Owns the budget, the clock, the lock, and the halt state. Never chooses who to contact or writes copy |
| **Enrollment** | One `(campaign, person)` pairing's runtime state as it moves through the sequence (planned → invite sent → connected → message 1 → … → terminal). The only mutable state the engine itself owns; Attio is a mirror, never the source of truth for scheduling |
| **Outbox** | The append-only table that is the entire idempotency guarantee for sending, because Unipile documents no idempotency key on any write route. A step with a row marked `sent` is never attempted again, full stop |
| **High-water mark** | The running count of observed invitations (machine-sent plus human-sent) folded from Unipile's own invitation history, used because that history is pending-only and would otherwise silently undercount as invitations get accepted |
| **Ledger law** | The whole-repo rule (`tools/CLAUDE.md`): every run accounts for `arrived = passed + stopped`, every stop carries a closed-vocabulary reason code, and every run's report is a committed file, never just a log line |
| **Closed reason** | A stop code drawn from a fixed, versioned vocabulary (e.g., `govern:day_cap_spent`, `sequence:duplicate_profile`). An unrecognized code is a hard error, not a warning, by design |
| **Dry run default** | The engine's default posture: every step runs, every check fires, but the actual network write to Unipile is skipped and the run report is produced with `applied: false`. Real sends require an explicit switch and, per the swarm's operating rules, a recorded "go" from Luka |
| **Go row** | The literal record, in `context/process/loop-ledger.md`, of Luka's authorization for a specific volume of real sends on a specific date. No live push happens without one |

### Commit hashes (relevant history)

From `git log --oneline -25` on `main`, filtered to commits touching the PRD, the research notes,
`decisions.md`, or the work-package specs:

```
4a4f3ed  LinkedIn engine PRD on Convex (architecture and build plan rewritten),
         WPU1-WPU12 specs regenerated, wave scripts with TypeScript guard,
         test toolchain (vitest, convex-test, typescript)
ad714d6  Finding: naironai.com has no SPF or DKIM and DMARC p=none; fix before wave 1
b89a690  Engine research 08: Convex runtime facts and patterns (limits, scheduling,
         webhooks, kill switch, facade)
1e60cd0  Ledger: Convex dev deployment and Unipile workspace in place; key rotation list
7d1bfc3  Convex agent guidance: guidelines under tools/linkedin/convex/_generated/ai,
         Convex skills for the swarm (.claude/skills/convex-*), root CLAUDE.md pointer
933d977  LinkedIn engine scaffold: Convex project pointed at tools/linkedin/convex
         (root convex.json), generated bindings, tool CLAUDE.md and inventory row;
         dev deployment fine-ladybug-452
261b9b1  LinkedIn engine setup runbook for Luka (Convex, Unipile, throwaway seat, Slack); ledger
570cee5  Decision: the LinkedIn engine runs on Convex; boundary with the Python
         pipeline; batch 4 answers
7c0e93e  Decisions: LinkedIn engine grill batch 3 (Unipile plan, canary, timing, alerts)
cc4b575  Decisions: LinkedIn engine grill batches 1 and 2 (D1-D10)
eeac9e2  Ledger: LinkedIn engine ready to build
a6114e0  LinkedIn engine: WPU1-WPU12 specs (from PRD section 10) and wave scripts 1
         (governor, store, transport) and 2 (sequence, detection, webhook, seat lifecycle)
4368ad2  PRD: Nairon's own LinkedIn engine on Unipile (12-linkedin-engine-prd.md);
         README rows for docs 11 and 12
```

Earlier commits not listed here (the seven component-research notes 01–07, the HeyReach
integration work WPL1–WPL4, and the vendor bake-off research) sit further back in history and are
covered by the reading-order table in section 2 rather than repeated here.
