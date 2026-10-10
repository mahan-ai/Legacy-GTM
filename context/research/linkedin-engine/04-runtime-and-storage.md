# Runtime and storage for our own LinkedIn outreach engine (2026-09-17)

**What this decides.** If we build the Unipile-backed LinkedIn sequencer costed in
`../unipile-reliability-2026-09-17.md` section 6, what does it *run on* and what does it
*remember*. Nothing else. It does not decide whether to build it, which lanes ship first,
or what the copy says.

**What it is not.** Not a vendor decision, not a spec of the sequence engine, not a
deployment. No accounts were created, no forms submitted, no infrastructure touched
while writing this.

**Read first, and assumed known here:** `../../../CLAUDE.md` (standard stack), 
`../../../tools/CLAUDE.md` (the ledger law), `../../../tools/ingest/CLAUDE.md` (the
`gtm-ingest` Lambda, `deploy/deploy.sh`, the S3 seen store, the Vercel webhook proxy),
`../unipile-reliability-2026-09-17.md` (webhook and API facts).

Every external fact below carries a URL and the date it was read. "Not found" means we
looked and did not find it.

**How this fits with `02-governor-and-pacing.md`.** That document decides the governor's
*semantics*: what a window means, in-flight reservations versus bare counters, hard blocks
(budget, working hours) versus waitable soft blocks (spacing, cooldown), how an error is
charged, and how an indeterminate write is treated. This document decides where those
semantics *live and persist*, and supplies the storage primitives they need: an atomic
conditional decrement, a timestamped append-only action log to sum a true rolling window
from, a per-seat mutex, and a fencing token. Where the two touch, **02 is authoritative on
policy and 04 is authoritative on mechanism**. Two places where that matters are called
out inline, in sections 3.2 and 8.4.

---

## 0. The operating profile, in numbers

This is a small system. Every design choice below has to be argued against these numbers,
not against a general-purpose "what if we scale" story.

| Dimension | Today | Named future | Note |
|---|---|---|---|
| Seats (LinkedIn accounts) | 2 | 5 | Unipile bills on peak simultaneously-linked accounts; EUR 49 base covers up to 10 |
| Actions per day, all seats | 30 to 75 | same order | Invitations, messages, profile fetches combined |
| Actions per seat per day | 15 to 37 | 6 to 15 | At 5 seats the per-seat rate *falls* |
| Implied spacing per seat | one action every 16 to 40 minutes | wider | Over a 10-hour working window |
| Unipile's own guidance | "space out actions randomly with intervals of ~1 minute, distributed across multiple launches during working hours" | | developer.unipile.com/v2.0/docs/provider-limits-and-restrictions (read 2026-09-17) |
| Vendor ceiling per seat per day | 80 to 100 invitations, 100 to 150 messages, 80 to 100 profile fetches | | same page |
| Tick cadence required | every 5 minutes in business hours | | ~120 ticks/weekday |
| Poll cadence required | every 4 hours | | 6 per day |
| Humans at a terminal | **zero** | zero | A Claude Code swarm operates it |
| Users of a UI | zero | unknown | No frontend is in scope here |

Two facts jump out of that table and they drive everything.

1. **We are three times under the vendor's own ceiling and our pacing gap is measured in
   tens of minutes.** Throughput is a non-issue. Nothing in this decision should be
   justified by performance.
2. **The operator is a swarm.** The scarce resource is not CPU, it is *legibility and
   control*: can an agent with no UI read the state, flip a switch, rehearse a change, and
   prove what happened. That is the axis the three designs actually differ on.

---

## 1. Requirements

Derived from the profile above plus the vendor facts in
`../unipile-reliability-2026-09-17.md`. Each row is a thing a design either does or does
not do. "Hard" means a design that misses it is disqualified, not merely worse.

| # | Requirement | Why it exists | Hard? |
|---|---|---|---|
| R1 | **One write in flight per seat**, guaranteed across retries, overlapping ticks and crashes | LinkedIn punishes machine-looking bursts; two concurrent sends on one seat is the exact pattern that gets a seat restricted | **Hard** |
| R2 | **Atomic budget decrement** against per-seat, per-action-type caps over a rolling day and a rolling week | Unipile's ceiling is a daily *and* weekly number (80 to 100/day, ~200/week invitations). A cap enforced by an `if` in code is not a cap | **Hard** |
| R3 | **Idempotent send-then-record, crash-recoverable** | Unipile documents **no idempotency key** (`../unipile-reliability-2026-09-17.md` section 6.2, package 5). A crash between "sent" and "recorded" must never become a second invitation to the same person | **Hard** |
| R4 | **Human-shaped pacing**: randomised gaps, business hours in the seat's timezone, weekdays only, per-seat daily variance | Vendor guidance above, and the whole point of owning the channel | **Hard** |
| R5 | **5-minute tick in business hours, 4-hour poll**, both dispersed | The tick is what makes the engine feel live; the poll is what makes it *correct* when webhooks are lost | **Hard** |
| R6 | **Webhook ingress**: verify HMAC over the raw body, dedupe on event id, acknowledge fast, defer all real work | Unipile v2 signs with HMAC-SHA256 over `${t}.${rawBody}` and instructs handlers to return 2xx "prior to any complex logic". Our working assumption is a 5-second budget (see 3.5) | **Hard** |
| R7 | **Kill switch inside one tick, with no deploy**, global and per seat, plus a dry-run mode | A swarm that cannot stop itself is the single largest risk in this system | **Hard** |
| R8 | **Secrets in one place, surviving a redeploy**, never in the repo | `tools/ingest` has already been bitten twice by `update-function-configuration --environment` replacing the whole environment (`tools/ingest/docs/webhooks.md`, webhook section, resolved 2026-09-15) | **Hard** |
| R9 | **Observability an agent can read**: structured logs, a daily report, Slack on exceptions | Nobody is watching a dashboard | **Hard** |
| R10 | **A run report per tick** under the ledger law: `arrived = passed + stopped`, every stop carries a code from a closed list | `tools/CLAUDE.md`. Printing is not persisting | **Hard** |
| R11 | **Local dry run with a fake Unipile and no network** | The swarm iterates dozens of times per session; each iteration must be free and offline | **Hard** |
| R12 | **One-command, non-interactive deploy** an agent can run and verify | `tools/ingest/deploy/deploy.sh` is the precedent | **Hard** |
| R13 | **Bounded blast radius**: the worst a bug can do is capped by data, not by code correctness | See R2. A runaway loop must hit a wall it cannot code its way through | **Hard** |
| R14 | Cost under roughly $10/month of infrastructure | It is an internal tool for two people | Soft |
| R15 | **Python reuse**: `ledger.py`, `report.py`, `attio.py`, `reasons.py`, `account_state.py`, `provider.py`, `copy_doc.py` already exist and already encode the law | Rewriting them is real cost and real risk, not a style preference | Soft but heavy |
| R16 | Lock-in the size of a seam, not the size of the system | | Soft |

---

## 2. The three candidates

**A. Lambda + EventBridge Scheduler + DynamoDB.** One Python Lambda (`gtm-linkedin`),
three modes (tick, poll, webhook), invoked by two EventBridge schedules and by the
existing Vercel webhook proxy. DynamoDB holds seats, enrollments, the outbox, budgets,
webhook receipts and the control row. Reuses the ingest deploy pattern, the ingest Python
modules, the S3 bucket and the Slack notifier.

**B. Convex.** TypeScript. `crons.interval` for the tick and the poll, internal mutations
for every state change (serializable transactions), internal actions for every Unipile
call, an `httpAction` at `*.convex.site` for the webhook. The repo's declared standard for
new tools. The ingest code is Python, so Convex would call Unipile directly and mirror to
Attio itself, and the ledger/report/Attio/reasons modules get reimplemented in TypeScript
or the system spans two runtimes.

**C. One always-on container.** A single Python process on Fargate (0.25 vCPU) or a $5
Lightsail box, `while True: tick(); sleep(jitter)`, with SQLite (VM) or Postgres
(container). The simplest mental model in the set: one process, one loop, one file.

---

## 3. How each one satisfies the hard requirements

This is the section that decides the answer. Each sub-section states the mechanism, not
the marketing.

### 3.1 R1: one write in flight per seat

**A. A lease on the seat row, plus a fencing token.**

```
UpdateItem  table=li_seats  key={seat_id}
  UpdateExpression:    SET lease_holder = :me,
                           lease_until  = :now_plus_90,
                           lease_epoch  = if_not_exists(lease_epoch, :zero) + :one
  ConditionExpression: attribute_not_exists(lease_until) OR lease_until < :now
```

DynamoDB evaluates the condition and the write as one atomic operation on one item
(docs.aws.amazon.com/amazondynamodb/latest/developerguide/Expressions.ConditionExpressions.html,
read 2026-09-17), so exactly one caller wins. The returned `lease_epoch` is a fencing
token: it is written into the outbox row and re-checked on the final conditional update,
so a zombie invocation that wakes up after its lease expired cannot complete a write that
a newer lease holder has already taken over. That closes the classic lease race, which a
bare TTL lock does not.

Deliberately **not** used: Lambda reserved concurrency of 1. It would serialise the
webhook path behind the tick, and the 5-second ack budget cannot afford to queue. Mutual
exclusion is a data property here, not a concurrency setting.

**B. A mutation is the lock.** Convex mutations are serializable transactions with
optimistic concurrency control; a read-then-write of the seat document inside one mutation
either commits or is retried by Convex itself
(docs.convex.dev/error, read 2026-09-17). At our contention (one tick, a handful of seats)
conflicts are effectively zero. **This is the cleanest answer of the three, and it is
genuinely better than A**, because there is no lock protocol to get wrong.

The catch, and it is not small: the *send* cannot live in the mutation. Unipile is a
`fetch`, which means an action, and actions are not transactional. So the real shape is
`mutation(claim) -> action(send) -> mutation(record)`, which is exactly the outbox pattern
A implements by hand. Convex makes the claim and the record bulletproof and leaves the gap
between them exactly as wide as A leaves it.

**C. One process, one in-process lock.** Trivially correct *if* there is exactly one
process. That invariant is unenforced and is the design's weak point, not its strength: a
rolling Fargate deploy runs the old and new task together by design, a forgotten local
`python3 -m tools.linkedin.worker` is a second process, and a restarted task with a
detached old one is a third. To make it safe you add Postgres advisory locks, at which
point you have a database and a lock protocol anyway, with a box to patch on top. The
simplest design has the weakest guarantee on the requirement that matters most.

### 3.2 R2: atomic budget decrement with rolling windows

**A.** One item per `(seat, window, action_type)`, decremented and gated in a single
round trip:

```
UpdateItem  table=li_budgets  key={budget_key: "seat1#day#2026-09-17#invite"}
  UpdateExpression:    ADD used :one
  ConditionExpression: used < :cap
```

`ADD` on a number is an atomic counter and the condition is evaluated server-side in the
same operation (docs.aws.amazon.com/amazondynamodb/latest/APIReference/API_UpdateItem.html,
read 2026-09-17). Day and week rows are updated together with `TransactWriteItems` so a
send can never consume the day budget without consuming the week budget. TTL expires old
window rows automatically.

On *rolling* versus *calendar* windows: a calendar-day counter is not a rolling 24 hours,
and Unipile's weekly guidance is a rolling number. At 75 actions a day the honest fix is
cheap: the tick also counts the last 7 days directly off the outbox index
(`by_seat_sent`, at most a few hundred items) and takes the lower of the two allowances.
Calendar counters are the fast path, the rolling count is the truth, and the query costs
fractions of a cent.

**Deferring to `02-governor-and-pacing.md` here.** That document argues, from three prior-art
governors, that day bucketing is the source of an entire class of clock bug and that the
counters should be *timestamped events summed over a true rolling window*, full stop. The
storage model in section 7 supports that directly: `li_outbox` is an append-only
timestamped log with a `by_seat_sent` index, which is exactly the shape a true rolling sum
needs. So if 02's rule stands, `li_budgets` degrades from "the gate" to "a cached fast path
that can only ever be more conservative than the truth", and it can be dropped entirely
without touching anything else. Either way the *mechanism* is the same conditional write.
02 also specifies in-flight reservations rather than bare counters; the outbox claim in
8.4 is that reservation, held between claim and record.

**B.** A counter document plus OCC. Same guarantee, less ceremony, and Convex's own docs
warn that a single hot counter document is the canonical OCC conflict
(docs.convex.dev/error, read 2026-09-17). At 75 writes a day that warning does not apply
to us.

**C.** `UPDATE budgets SET used = used + 1 WHERE ... AND used < cap` inside a transaction.
Correct in Postgres, correct in SQLite with `BEGIN IMMEDIATE`. Fine.

All three pass. This is not a differentiator.

### 3.3 R3: idempotent send-then-record and crash recovery

This is the requirement where the vendor, not the runtime, sets the difficulty. **Unipile
documents no idempotency key**, so "retry the send" is never safe on its own.

The shape, identical in all three designs, is an outbox keyed by a deterministic action
key `(<campaign>#<person>#<step>)`:

1. **Claim.** Conditional insert of the outbox row. If the row exists, this action already
   happened or is happening. Stop, reason `outbox:already_claimed`.
2. **Reserve budget.** Before the send, never after. An over-count is safe (we under-send
   by one); an under-count is not (we breach a LinkedIn cap). Whether a *failed* send
   releases its reservation is a policy call owned by `02-governor-and-pacing.md`, which
   argues from Unipile's own account-lifecycle page that repeated reject codes are a
   documented disconnection cause, so errors should be charged rather than refunded, and an
   indeterminate write charged and never retried until verified. The mechanism below
   supports either rule by flipping one branch; the design's default is **charge, do not
   refund**, which is the conservative direction.
3. **Mark `sending`** with the lease epoch, conditional on the row still being `claimed`
   and the epoch still being ours.
4. **Send.** The only network write in the whole tick.
5. **Record**: outbox to `sent` with the provider id, enrollment advanced, seat
   `next_slot_at` pushed forward by a fresh random gap.

**Crash between 3 and 5 is the only interesting case, and no runtime solves it.** The row
sits in `sending`. It is a *maybe-sent*, and the honest handling is:

- never blind-retry it,
- let the 4-hour poll reconcile it against Unipile's own record (sent invitations list,
  chat messages) and resolve it to `sent` or `failed`,
- if the poll cannot decide, move it to `needs_human`, alert Slack, and leave it.

A: works, as described. B: works, and Convex's claim and record steps are stronger because
they are real transactions, but the gap in the middle is the same gap, and Convex
explicitly documents that scheduled **actions execute at most once and are not retried**
(docs.convex.dev/scheduling/scheduled-functions, read 2026-09-17), so the recovery code is
ours either way. C: works.

**Verdict: a wash on guarantees, a small win for B on the two endpoints.** The dominant
term is that we have to write the reconciler regardless.

### 3.4 R4 and R5: scheduling, business hours, jitter

The key design point, which applies to all three: **infrastructure jitter and pacing
jitter are different things and must not be conflated.**

- *Pacing jitter* is a product requirement (make the seat look human). It belongs in our
  data: the seat row carries `next_slot_at`, set after every send to
  `now + uniform(8, 15) minutes`, with a per-day variance factor. Nothing in the scheduler
  can express that, and nothing should try.
- *Infrastructure jitter* only disperses load so a hundred schedules do not fire at once.
  We have two schedules. It costs nothing and it is free insurance against a thundering
  top-of-the-hour.

**A.** Two EventBridge schedules plus a daily one:

| Schedule | Expression | Flexible window | Payload |
|---|---|---|---|
| `li-tick` | `cron(0/5 8-17 ? * MON-FRI *)` in `America/New_York` | FLEXIBLE, 2 minutes | `{"mode":"tick"}` |
| `li-poll` | `rate(4 hours)` | FLEXIBLE, 20 minutes | `{"mode":"poll"}` |
| `li-report` | `cron(0 23 ? * MON-FRI *)` in `America/New_York` | OFF | `{"mode":"report"}` |

EventBridge Scheduler supports cron in a named timezone and handles daylight saving
itself, invokes with 60-second precision, and delivers at least once with configurable
retries
(docs.aws.amazon.com/scheduler/latest/UserGuide/schedule-types.html and
.../managing-schedule-flexible-time-windows.html, both read 2026-09-17). At-least-once
means a tick can be delivered twice, which is exactly why R1's lease and R3's outbox exist.
Business hours and weekdays are expressed in the schedule itself, which is a genuine
simplification: the tick code does not need a calendar.

**B.** `crons.interval("li tick", { minutes: 5 }, internal.tick.run)`. Convex crons are
**UTC only**, have no flexible window, and their documented advice is to leave the minute
unset so Convex spreads runs across the hour
(docs.convex.dev/scheduling/cron-jobs, read 2026-09-17). So the seat's timezone, the
business-hours window and the weekday rule all become code, where in A they are two lines
of cron. One real Convex win here: **"at most one run of each cron job can be executing at
any moment"**, which is free tick-level mutual exclusion on top of the seat lease.

**C.** `while True:` with `sleep`. Business hours and jitter are code. Simplest to read,
and the only design where a wedged process means the schedule silently stops with nothing
else noticing.

**Verdict: a real, if modest, win for A**, because timezone-aware business hours are
declarative there and imperative everywhere else.

### 3.5 R6: webhook ingestion and dedupe

**The vendor facts, stated carefully because they are contested.**

- v2 signs with HMAC-SHA256 in a `unipile-signature: t=<unix>,v0=<hex>` header over
  `${timestamp}.${rawBody}`, with a documented `timingSafeEqual` example and a 300-second
  timestamp-age check in their own sample code. Verification must run on the **raw bytes**;
  parsing and re-serialising breaks it
  (developer.unipile.com/v2.0/docs/configure-a-webhook, read 2026-09-17).
- The same page tells handlers to "quickly return a successful status code (2xx) prior to
  any complex logic that could cause a timeout". It does **not**, as fetched on 2026-09-17,
  state a numeric ack budget or a retry ladder.
- `../unipile-reliability-2026-09-17.md` (written the same day) records from that same URL:
  **5 seconds to acknowledge, exactly two retries, at 2 seconds and 12 seconds**. A direct
  re-read of the page today did not surface that text.
- The **v1** page is explicit and much weaker in ack terms but stronger in retries: "reply
  a status code 200 in less than 30sec as a Webhook makes five retry attempts"
  (developer.unipile.com/docs/webhooks-2, read 2026-09-17).
- Unipile's own marketing page claims "up to 5 times with exponential backoff" and 30-day
  replayable delivery logs in the dashboard
  (unipile.com/developer-real-time/, read 2026-09-17), which contradicts the stricter
  internal note.

**How to design under that uncertainty:** assume the strictest claim (5 seconds, two
retries, 14 seconds of total tolerance), and then make the system not care. The engine
must be correct if **every webhook is lost**, because Unipile separately documents that
`relation.new` can fire **up to 8 hours** after an invitation is accepted
(quoted in `../unipile-reliability-2026-09-17.md` section 3, from
developer.unipile.com/docs/detecting-accepted-invitations). A signal that can be 8 hours
late is an accelerator, never a source of truth. **The 4-hour poll is the source of truth.
The webhook only makes things feel fast.** That single sentence removes most of the
pressure from this requirement, and it is why webhook ack latency does not decide this
document.

**A.** Reuse the existing path: `POST https://gtm-ingest.vercel.app/api/webhook?source=unipile&k=<secret>`
forwarding raw bytes to the Lambda, exactly as Smartlead does today
(`tools/ingest/docs/webhooks.md`, webhook section: the Lambda's own Function URL is blocked
**account-wide**, every anonymous POST returns 403 before the function runs, and the Vercel
proxy is the designed path, not a workaround). Order of operations is already written down
and already tested there: URL token first, raw bytes second, HMAC third, `json.loads`
last; a bad signature is a 401, a handler exception past that point is still a 200.

Dedupe upgrades a known weakness. The S3 seen store in `deploy/lambda_handler.py` is two
calls, `head_object` then `put_object`, and its own docstring admits it is "not one atomic
test-and-set (S3 has none...)". In DynamoDB it becomes one:

```
PutItem  table=li_events  item={event_id, type, account_id, received_at, ttl}
  ConditionExpression: attribute_not_exists(event_id)
```

One round trip, genuinely atomic, TTL-expired after 30 days. That is a real correctness
improvement carried over from a documented gap, not a new invention.

The honest weakness: two hops (Vercel, then Lambda) inside a possible 5-second budget,
with a cold start on the Lambda leg. Python 3.12 with a stdlib-only ~100KB zip cold-starts
in well under a second, so the budget is not tight, but it is the least comfortable part of
design A.

**B.** An `httpAction` at `https://<deployment>.convex.site/unipile`. First-party, one hop,
no proxy, no blocked Function URL, raw body available via `request.text()` before parsing,
and the dedupe is a mutation, so it is transactional. **This is the strongest webhook story
of the three and it is Convex's clearest win in this document.** Convex notes HTTP actions
are not automatically retried on error, which is fine: we return 200 and defer
(docs.convex.dev/functions/http-actions, read 2026-09-17).

**C.** The container serves the endpoint itself. That means a public hostname, TLS
termination and a health check: an ALB (roughly $16/month before traffic) on Fargate, or
Caddy plus a DNS record on the Lightsail box that we then own. Or keep the Vercel proxy and
forward, which means A's two hops with none of A's other properties.

**Verdict: B wins this requirement outright, A is adequate, C adds parts.** It matters less
than it looks, because of the 8-hour lag.

### 3.6 R7: kill switch

**A.** Four layers, in order of how fast an agent can pull them:

1. `aws dynamodb update-item --table-name li_control --key '{"key":{"S":"global"}}' --update-expression 'SET paused = :t'`
   Every tick reads that one item first. Effective within one tick (5 minutes), no deploy,
   one command.
2. `paused` on a single seat row, same shape, for one bad seat.
3. `dry_run` on the control row: the tick does every step, skips only the network write,
   and still produces a full run report. This is the rehearsal switch and it is what makes
   the swarm safe to iterate.
4. `aws scheduler update-schedule --name li-tick --state DISABLED`: no ticks at all.

**B.** `npx convex run control:pause` or the dashboard. **This is the nicest operator
surface in the set**: a named, typed, argument-validated function rather than a JSON blob
on a CLI. For a swarm, "call a function by name" is a better interface than "construct an
UpdateExpression".

**C.** `systemctl stop` or set desired count to 0, or a flag row in SQLite. Works. Requires
SSH or an ECS call.

### 3.7 R8: secrets

**A.** The `.env`-to-Lambda-environment pattern from `deploy/deploy.sh`, with its scar
tissue intact: `update-function-configuration --environment` **replaces the whole
environment**, which silently wiped hand-set values twice before being fixed on
2026-09-15 by listing every var in the script. Carry the pattern and close the hole for
good: the handler asserts at import time that every required variable is non-empty, and
the deploy script ends with a dry-run smoke invoke, so a wiped secret fails the deploy
loudly instead of failing at 9am on Monday. New variables: `UNIPILE_API_KEY`,
`UNIPILE_DSN`, `UNIPILE_WEBHOOK_SECRET`, plus the existing `ATTIO_API_KEY` and
`SLACK_WEBHOOK_URL`.

**B.** `npx convex env set UNIPILE_API_KEY ...`. Deployment-independent by construction:
a code deploy cannot clobber an environment variable. **Structurally safer than A's
pattern**, and it removes a class of bug we have actually hit.

**C.** A `.env` on a box, or SSM, or ECS task-definition secrets. Fine, and on a pet box it
is one more thing that lives only there.

### 3.8 R9 and R10: observability and a run report per tick

The ledger law (`tools/CLAUDE.md`) says every run writes
`tools/<tool>/runs/<date>-<label>.json`, every stop carries a code from a closed list, and
printing is not persisting. A 5-minute tick produces roughly **2,640 runs a month**, so
committing one file per tick to git is absurd. The adaptation, and the reasoning:

- **Every tick builds a real ledger** with the stages `select`, `lease`, `budget`, `send`,
  `record`, using `ledger.py` unchanged, and a closed reason vocabulary in a new
  `tools/linkedin/reasons.py`: `control:paused`, `seat:disconnected`, `seat:outside_hours`,
  `select:not_due`, `lease:held_elsewhere`, `budget:day_cap`, `budget:week_cap`,
  `outbox:already_claimed`, `send:api_429`, `send:provider_429`, `send:checkpoint`,
  `send:rejected`, `record:maybe_sent`.
- **Every tick persists that report to S3**, at
  `s3://<bucket>/linkedin/runs/<date>/<HHMM>-tick.json`. S3 is persisting; the law's point
  is durability, not git. `report.write_report` already degrades correctly on a read-only
  Lambda filesystem (it returns `(None, report)` and sets `run_report_error`), so the S3
  sink is a small writer beside it, not a change to it.
- **The daily `li-report` run rolls the day's ticks into one committed artifact**,
  `tools/linkedin/runs/<date>-daily.json`, with the same shape `build_report` already
  produces: every seat's arrived/passed/stopped, every stop id and reason, budget
  consumption, maybe-sent rows, and seat health. That is the file a human or an agent reads
  the next morning, and it is the one that goes in git.
- **Slack** via the existing `SLACK_WEBHOOK_URL` notifier pattern in `events.py`, on:
  a seat going `disconnected`/`errored`, a day cap hit before mid-afternoon, any row stuck
  in `sending`, any unbalanced ledger, any tick that raised.

Design-specific notes:

- **A**: CloudWatch Logs gives one structured JSON line per decision, queryable with Logs
  Insights, and `aws logs tail` is agent-friendly.
- **B**: the dashboard shows logs; `npx convex logs` streams them. But **log streaming and
  exception reporting are Professional-plan features at $25 per developer per month**
  (convex.dev/pricing, read 2026-09-17). On the free plan, logs live in the dashboard, which
  is the wrong shape for a headless operator, and log lines are capped at 4 KiB with 256
  lines per function (docs.convex.dev/production/state/limits, read 2026-09-17).
- **C**: whatever we wire up. On Fargate that is CloudWatch anyway; on a VM it is journald
  plus something we build.

### 3.9 Cold start, timeout and failure behaviour

| | A | B | C |
|---|---|---|---|
| Cold start | Python 3.12, stdlib-only zip around 100 KB (the ingest zip is ~40 KB, "no third-party Python dependencies", `deploy/deploy.sh`). Sub-second. Only matters on the webhook leg | No cold start of this shape; actions time out at 10 minutes; Convex runtime 64 MiB, Node runtime 512 MiB (docs.convex.dev/functions/actions, read 2026-09-17) | None. The process is always warm |
| Timeout we would set | tick **60s**, poll **300s**, webhook **10s** | platform 10 min | n/a |
| Why the tick timeout is short | A tick that runs longer than a minute is a bug, and a 60s timeout under a 90s lease means a killed invocation's lease always outlives it. The timeout is a safety property, not a performance knob | same reasoning applies but must be enforced in code | the loop can hang forever with nothing to kill it |
| Worst failure mode | A tick throws, the lease expires in 90s, the next tick picks up. Self-healing | An action fails, is **not retried**, and the recovery mutation must notice. Documented and designed for | The process wedges. **Nothing notices.** Needs an external liveness check we would have to build |

### 3.10 R11: local dry run and testing for the swarm

This is where the swarm actually lives, so it gets detail.

**Two seams, and only two:**

1. `UnipileTransport`: one object with `send_invitation`, `send_message`, `get_profile`,
   `list_sent_invitations`, `list_chat_messages`, `get_account`. The real one does raw HTTP
   (no SDK: Unipile's Python SDK is generated, unreleased, beta-only and not on PyPI,
   per `../unipile-reliability-2026-09-17.md` section on SDKs). `FakeUnipile` replays JSON
   fixtures and can be told to fail.
2. `Store`: the narrow set of operations the engine uses, and nothing more:
   `put_if_absent`, `update_if`, `add_if_under`, `transact`, `query_index`, `get`. Two
   implementations, `DynamoStore` and `MemoryStore`.

**The contract that makes this trustworthy:** `MemoryStore` must reject exactly what
DynamoDB rejects. The same scenario matrix runs against both, so a test that passes
in-memory means something. That is the single decision that makes an offline test suite
honest rather than decorative.

**Time is a parameter.** `now` is passed into every function; nothing in the engine calls
`time.time()`. A full simulated business day, 120 ticks, runs in milliseconds, which means
the swarm can test pacing, budget rollover and the weekly cap without waiting.

**The scenario matrix that must exist** (every one of these is a real failure mode from
sections 3.1 to 3.5):

| Scenario | Must produce |
|---|---|
| Two ticks enter the same seat concurrently | exactly one send; the loser stops with `lease:held_elsewhere` |
| Crash after `sending`, before `sent` | zero further sends; the row reconciles or lands in `needs_human` |
| 100 attempts against a cap of 20 | exactly 20 sends, 80 stops with `budget:day_cap` |
| The same webhook delivered three times | one state change, two `events:duplicate` |
| Webhook with a wrong signature | 401, and nothing written |
| Webhook body re-serialised before verification | 401 (proves we verify raw bytes) |
| `control.paused = true` | zero sends, a written report, stop code `control:paused` |
| `dry_run = true` | an identical report with `applied: false` |
| Seat goes `account.status.errored` | every enrollment on that seat pauses; Slack fires |
| A day rolls over mid-run | new budget row, old one untouched |
| Every test | `arrived = passed + stopped` on every stage |

Design-specific: **A and C test identically and offline, in the language the fixtures and
the ledger are already written in.** B tests with `convex-test` or against a dev
deployment, which is good tooling, but the fixtures, the reason vocabulary and the ledger
assertions all have to be rebuilt in TypeScript first.

### 3.11 R12: a deploy an agent can run

**A.** `./tools/linkedin/deploy/deploy.sh`, modelled line for line on the ingest script:
idempotent, creates what is missing, updates what exists, no Docker, no ECR, plain zip.
It creates six DynamoDB tables, the IAM role and inline policy, the Lambda, the scheduler
role, three schedules, and finishes with `--smoke`: a dry-run tick invocation that fails
the deploy if the returned ledger is unbalanced or a required env var is empty. One
command, no prompts, exit code 0 or 1. The swarm already knows this script's shape.

**B.** `npx convex deploy`. Shorter and better, honestly. One command, typed, with a
dashboard showing the result.

**C.** `docker build && aws ecs update-service` (plus an ECR repo, a task definition, a
cluster, a log group), or `scp` and `systemctl restart` on a VM. The most steps, and the
only one that needs a container registry.

### 3.12 R13: blast radius

What is the worst this thing can do if it misbehaves.

| Failure | A | B | C |
|---|---|---|---|
| Runaway loop | Stopped by the conditional budget write. Bounded at the cap, not by code | Same | Same |
| Double-send on one seat | Prevented by lease + fencing token + outbox claim | Prevented by transactions + outbox | **Possible** if two processes run |
| Silent stall | A missed schedule shows as a missing tick report; the daily report shows zero actions | Convex logs a skipped cron run | **Silent.** The worst of the three |
| Wrong copy sent | Not an infrastructure problem. This is why `dry_run` and a copy pre-flight exist. Highest real-world blast radius in the whole system | same | same |
| Credential compromise | The Unipile key is full control of the LinkedIn seats. Mitigate with v2's **scoped API keys** and a key used by nothing else | same, secrets in Convex | same, secrets on a box |
| Vendor-side punishment | Bounded by caps set well under Unipile's stated 80 to 100 per day | same | same |

Worth stating plainly: **the infrastructure blast radius of all three is small, and the
copy blast radius is large.** Nothing in this document protects us from sending the wrong
message to the right person. The dry-run switch and a pre-flight on copy do.

---

## 4. Comparison table

Scores are 0 to 5 against this system and this operator, not in the abstract.

| # | Requirement | A: Lambda + EventBridge + DynamoDB | B: Convex | C: Container + SQL |
|---|---|---|---|---|
| R1 | Per-seat mutual exclusion | **4** conditional lease + fencing token, correct but hand-rolled | **5** serializable transactions, nothing to get wrong | **2** correct only if exactly one process, and that is unenforced |
| R2 | Atomic budgets, rolling windows | **5** `ADD` + condition in one call, TTL, transact for day+week | **5** OCC counter | **4** SQL transaction, fine |
| R3 | Idempotent send, crash recovery | **4** outbox + reconciler | **4** same outbox, stronger endpoints | **4** same |
| R4 | Human-shaped pacing | **5** `next_slot_at` in the seat row | **5** same | **5** same |
| R5 | Tick and poll scheduling | **5** timezone cron, DST handled, flexible window, at-least-once | **3** UTC only, no window, business hours become code; but one cron run at a time is a bonus | **3** a sleep loop; correct, invisible when it stops |
| R6 | Webhook ack, verify, dedupe | **3** two hops inside a possibly 5s budget; atomic dedupe | **5** first-party endpoint, one hop, transactional dedupe | **2** needs an ALB or our own TLS |
| R7 | Kill switch, no deploy | **4** one item, four layers | **5** a named function via `convex run` |  **3** SSH or an ECS call |
| R8 | Secrets that survive a deploy | **3** works, but the whole-environment replace has bitten us twice | **5** environment is deploy-independent | **3** a file on a box |
| R9 | Observability for a headless operator | **4** CloudWatch, `logs tail`, Slack | **3** free tier is dashboard-only; streaming and exceptions cost $25/dev/mo | **3** we build it |
| R10 | Run report per tick under the ledger law | **5** `ledger.py`/`report.py` used unchanged, S3 per tick, daily roll-up committed | **2** the law and its enforcement are Python; reimplementation in TS is new, untested code | **5** same as A |
| R11 | Offline dry run and fake vendor | **5** existing fixtures, existing conventions, `--selftest` precedent | **3** good tooling, all fixtures and assertions rebuilt | **5** same as A |
| R12 | One-command deploy | **4** a longer script, but the exact shape already in the repo | **5** `npx convex deploy` | **2** registry, task def, cluster, or a box |
| R13 | Bounded blast radius | **5** | **5** | **3** silent stall, possible double-process |
| R14 | Cost per month | **5** under $1 | **5** $0 free, $25/dev if we want streaming logs | **3** $5 to $30 plus a database |
| R15 | Python reuse | **5** everything reused as-is | **1** ledger, report, Attio client, reasons, account_state, copy parser all rewritten or split across two runtimes | **5** everything reused |
| R16 | Lock-in the size of a seam | **4** the `Store` interface is ~200 lines to port | **2** the function model, the scheduler, the database and the router are all Convex | **5** portable anywhere |
| | **Where each one wins** | scheduling, reuse, testing, cost, report law | transactions, webhooks, secrets, deploy UX, kill-switch UX | mental model only |

---

## 5. Cost per month at our scale

Volumes used: 120 ticks per weekday x 22 weekdays = **2,640 ticks**, 6 polls per day =
**180**, 30 daily reports, and roughly **4,500 webhook deliveries** (75 actions a day
generating a couple of events each). Total Lambda invocations around **7,350 per month**.

**A. Lambda + EventBridge Scheduler + DynamoDB**

| Line | Calculation | Monthly |
|---|---|---|
| Lambda requests | 7,350 against a 1,000,000 free tier | **$0.00** |
| Lambda duration | 7,350 x ~2s x 0.5 GB = ~7,350 GB-s against a 400,000 GB-s free tier (aws.amazon.com/lambda/pricing/, read 2026-09-17) | **$0.00** |
| EventBridge Scheduler | ~2,850 invocations against **14,000,000 free per month**, then $1.00/M (aws.amazon.com/eventbridge/pricing/, read 2026-09-17) | **$0.00** |
| DynamoDB writes | ~31,000 WRU at **$0.625 per million** (aws.amazon.com/dynamodb/pricing/, read 2026-09-17) | **$0.02** |
| DynamoDB reads | ~25,000 RRU at **$0.125 per million** | **$0.01** |
| DynamoDB storage | far under 1 GB, on-demand billed per GB-month. Note the 25 GB free tier is **provisioned mode only**, so assume we pay | **~$0.25** |
| S3 (tick reports) | ~2,900 small PUTs, kilobytes of storage | **~$0.05** |
| CloudWatch Logs | a few MB ingested | **~$0.05** |
| **Total infrastructure** | | **under $0.50** |

**B. Convex**

| Line | Calculation | Monthly |
|---|---|---|
| Function calls | ~10 per tick x 2,850 ticks/polls = ~28,500 against **1,000,000 free** (convex.dev/pricing, read 2026-09-17) | **$0.00** |
| Action compute | far under the free **20 GB-hours** | **$0.00** |
| Storage, I/O, egress | far under free limits | **$0.00** |
| **Free plan total** | | **$0.00** |
| If we want log streaming and exception reporting | Professional, **$25 per developer per month** | **$25+** |

**C. Container**

| Option | Calculation | Monthly |
|---|---|---|
| Fargate 0.25 vCPU / 0.5 GB, always on | 0.25 x $0.000011244 x 2,592,000s = $7.29 CPU; 0.5 x $0.000001235 x 2,592,000s = $1.60 memory (aws.amazon.com/fargate/pricing/, read 2026-09-17) | **~$8.90** |
| Public IPv4 for that task | ~$0.005/hr | **~$3.60** |
| Durable database (SQLite on Fargate dies with the task) | RDS smallest, or an external Postgres | **$0 to $15** |
| ALB if we terminate the webhook ourselves | | **~$16** |
| Or: Lightsail, 0.5 GB / 2 vCPU / 20 GB SSD / 1 TB transfer with a public IPv4 (aws.amazon.com/lightsail/pricing/, read 2026-09-17) | | **$5.00** |
| **Realistic total** | | **$5 to $30** |

Vendor cost is identical in all three and dwarfs all of it: **Unipile EUR 49 per month**
base covering up to 10 accounts, unchanged since November 2024
(`../unipile-reliability-2026-09-17.md`, pricing section, Wayback-traced 2026-09-17).

**Cost does not decide this.** The spread between the cheapest and the dearest option is
about the price of one lunch a month.

---

## 6. Recommendation

### Build it as A: one Python Lambda, EventBridge Scheduler, DynamoDB.

Not because it scores highest on every row, it does not. Because of four things that
matter for *this* system and *this* operator, and one rule that keeps it consistent with
the repo's standard rather than an exception to it.

**1. The ledger law is Python, and the law is the product.**
`ledger.py` and `report.py` are deliberately tool-agnostic (their own docstrings say so,
so `tools/finder` can import them unchanged). `reasons.py` is a closed vocabulary with
`LedgerError` enforcement. `attio.py` encodes three write semantics we have "lost data to
twice". `account_state.py` is a shared state machine already imported by two tools.
`copy_doc.py` has 84 passing tests. Choosing Convex means reimplementing all of that in
TypeScript, or running two runtimes for one small worker. **The reimplementation is not
typing effort, it is re-earning correctness we already paid for.** That is the single
heaviest term in the decision.

**2. The engine is the missing half of an existing Python pipeline, not a new product.**
The Unipile build (`../unipile-reliability-2026-09-17.md` section 6) is a pacer, an
enrollment state machine, an outbox and a reconciler, terminating in a `UnipileProvider`
that satisfies the `SendingProvider` Protocol so `dispatch.py`, `preflight.py`,
`cutover.py` and `sweep_completed.py` do not change shape. Those callers are Python. A
TypeScript engine behind a Python Protocol means an HTTP boundary in the middle of one
tool, for no benefit.

**3. Business hours in a named timezone are two lines of cron in A and a calendar library
in B.** `cron(0/5 8-17 ? * MON-FRI *)` with `America/New_York` and DST handled by AWS is
the whole of R4's scheduling half. Convex crons are UTC-only, so weekday and
working-window logic moves into code that we then have to test against DST. This is small
but it is real, and it points the same way as everything else.

**4. Cost, cold start and blast radius are all effectively solved and identical**, so the
tiebreakers are exactly the four above plus testing, and testing also favours the language
the fixtures are already in.

**The rule that keeps this consistent with the standard stack.** The root `CLAUDE.md`
names Convex, TanStack Start, shadcn and Better Auth together, as one stack, for tools
with a frontend and users. Every part of that stack except Convex is a frontend concern.
**This engine has no UI, no users, no auth and no reactivity**, which is most of what
Convex is for. So the rule to write down is: *Convex is the standard for tools with a
frontend; a headless worker that extends an existing Python pipeline follows the ingest
precedent.* `tools/web-uploader` remains the Vercel frontend; if a LinkedIn inbox UI is
ever built, it is a frontend decision made then, and that is the one thing that could put
Convex back on the table (section 11).

**Two things to steal from B, because it is better at them.**

- **Make the control surface a named operation, not a raw CLI incantation.** Ship
  `python3 -m tools.linkedin.control pause|resume|dry-run|seat-pause <id>|status` as the
  only supported way to touch the control row. The swarm calls a verb, not an
  `UpdateExpression`. That is Convex's best ergonomic idea and it costs us twenty lines.
- **Do not let a deploy be able to wipe a secret.** Keep the ingest pattern, but add the
  import-time assertion on every required variable and the post-deploy dry-run smoke
  invoke, so the failure is loud and immediate instead of silent until Monday morning.

**And one thing to accept from B's strongest row.** Our webhook path is two hops through
Vercel under a possibly 5-second ack budget. We accept that, because a signal that Unipile
itself says can arrive 8 hours late cannot be a source of truth. **The 4-hour poll is the
source of truth; the webhook is an accelerator.** If that assumption ever breaks, the fix
is a Convex or Vercel-native ingress in front of the same DynamoDB tables, which is a
webhook-path change, not a runtime change.

---

## 7. Data model for the recommended design

**Six small tables, not one single-table design.** Single-table DynamoDB exists to collapse
round trips at high volume; at 75 actions a day it buys nothing and costs the one thing we
need most, which is an operator (human or agent) being able to `scan` one table and
understand it. Legibility beats index gymnastics here, and that is a deliberate call.

All tables: on-demand capacity, point-in-time recovery on, TTL where noted.

### `li_seats`
The seat, its caps, its pacing state and its lock. One item per LinkedIn account.

| Attribute | Type | Notes |
|---|---|---|
| `seat_id` (**PK**) | S | our id, e.g. `luka` |
| `unipile_account_id` | S | the vendor's account id |
| `status` | S | `running` / `disconnected` / `errored` / `credentials` , mirrored from `account.status.*` |
| `paused` | BOOL | per-seat kill switch |
| `timezone` | S | IANA, e.g. `America/New_York` |
| `hours_start`, `hours_end` | N | local hours, belt to the cron's braces |
| `caps` | M | `{invite_day, invite_week, message_day, profile_day}` |
| `next_slot_at` | N | epoch seconds. **The pacing gate** |
| `lease_holder` | S | the invocation id currently holding the seat |
| `lease_until` | N | epoch seconds |
| `lease_epoch` | N | **the fencing token**, monotonically increasing |
| `last_action_at`, `updated_at` | N | |

No index. Two to five items, always scanned whole.

### `li_enrollments`
One person in one campaign, and where they are in it.

| Attribute | Type | Notes |
|---|---|---|
| `enrollment_id` (**PK**) | S | `<campaign_id>#<person_id>`, deterministic |
| `seat_id` | S | which seat owns this person |
| `campaign_id`, `person_id`, `attio_record_id` | S | |
| `state` | S | `queued` / `invite_sent` / `accepted` / `msg_1` / `msg_2` / `msg_3` / `completed` / `replied` / `stopped` / `failed` / `needs_human` |
| `step_index` | N | |
| `next_due_at` | N | epoch seconds; when this person is eligible for their next step |
| `linkedin_urn`, `chat_id` | S | vendor handles once known |
| `stop_reason` | S | a code from `reasons.py`, never free text |
| `updated_at` | N | |

**GSI `by_seat_due`**: PK `seat_id`, SK `next_due_at`, projection KEYS_ONLY plus `state`.
This is the one query the tick makes: "the next person due on this seat", `Limit=1`.

**GSI `by_state`**: PK `state`, SK `next_due_at`. Used by the poll and the daily report.

### `li_outbox`
The at-most-once record of every action we have ever attempted. Append-heavy, never
deleted, no TTL: this is the audit trail.

| Attribute | Type | Notes |
|---|---|---|
| `action_key` (**PK**) | S | `<campaign_id>#<person_id>#<step_index>`. **This is the idempotency key** |
| `state` | S | `claimed` / `sending` / `sent` / `failed` / `released` / `needs_human` |
| `seat_id`, `action_type` | S | `invite` / `message` / `profile` |
| `attempt_id` | S | uuid of the invocation that claimed it |
| `lease_epoch` | N | the fencing token at claim time |
| `claimed_at`, `sending_at`, `sent_at` | N | |
| `provider_id` | S | Unipile's id for the sent thing |
| `error_type`, `reason` | S | `api/too_many_requests`, `provider/unprocessable_entity`, ... and our own reason code |
| `body_hash` | S | sha256 of what we sent, so the report can prove what went out without storing copy twice |

**GSI `by_seat_sent`**: PK `seat_id`, SK `sent_at`. Serves the rolling 7-day count and the
daily report in one query.

### `li_budgets`
One item per window, atomically decremented.

| Attribute | Type | Notes |
|---|---|---|
| `budget_key` (**PK**) | S | `<seat_id>#day#<YYYY-MM-DD>#<action_type>` or `<seat_id>#week#<ISO week>#<action_type>` |
| `used` | N | atomic counter |
| `cap` | N | copied from the seat at first write, so a mid-day cap change never retroactively unblocks |
| `ttl` | N | **TTL attribute**, set to the window end plus 14 days |

### `li_events`
Webhook receipts. Replaces the S3 seen store with a real atomic test-and-set.

| Attribute | Type | Notes |
|---|---|---|
| `event_id` (**PK**) | S | Unipile's event id |
| `type`, `account_id` | S | |
| `received_at`, `processed_at` | N | |
| `payload` | S | the raw JSON, or an S3 pointer if it is large |
| `ttl` | N | **TTL**, 30 days |

Dedupe is `PutItem ... ConditionExpression: attribute_not_exists(event_id)`. One call.

### `li_control`
One item. The kill switch and the rehearsal switch.

| Attribute | Type | Notes |
|---|---|---|
| `key` (**PK**) | S | always `global` |
| `paused` | BOOL | |
| `dry_run` | BOOL | do everything, skip the network write, still write a report |
| `max_actions_per_tick` | N | a hard ceiling independent of budgets, default 1 |
| `pause_reason`, `paused_by`, `updated_at` | S/N | |

---

## 8. Scheduling and locking, in detail

### 8.1 The three schedules

| Name | Expression | Timezone | Flexible window | Payload |
|---|---|---|---|---|
| `li-tick` | `cron(0/5 8-17 ? * MON-FRI *)` | `America/New_York` | FLEXIBLE, 2 min | `{"mode":"tick"}` |
| `li-poll` | `rate(4 hours)` | UTC | FLEXIBLE, 20 min | `{"mode":"poll"}` |
| `li-report` | `cron(0 23 ? * MON-FRI *)` | `America/New_York` | OFF | `{"mode":"report"}` |

Three things to be explicit about.

- **The flexible window is not the pacing jitter.** It disperses infrastructure load only.
  Human-shaped pacing comes from `next_slot_at` on the seat row. Conflating them would
  produce a system whose pacing you cannot test offline.
- **EventBridge Scheduler is at-least-once**, so a tick can arrive twice, and with a
  2-minute flexible window two deliveries can land close together or slightly out of
  order. Both are harmless, and they are harmless *by construction*: the seat lease
  serialises them and the outbox claim makes the work idempotent. A design that needed
  exactly-once delivery from the scheduler would be a broken design.
- **Business hours live in the cron, weekday rules live in the cron, DST lives in AWS.**
  The tick code re-checks `hours_start`/`hours_end` from the seat row as a cheap belt, so a
  misconfigured schedule cannot send at 3am.

### 8.2 The tick

```python
def tick(now, store, unipile, ledger):
    ctrl = store.get("li_control", "global")
    stage = ledger.stage("select")

    if ctrl.paused:
        stage.arrive("tick"); stage.stop("tick", "control:paused")
        return finish(ledger)

    for seat in store.scan("li_seats"):
        stage.arrive(seat.seat_id)

        if seat.paused:                  stage.stop(seat.seat_id, "seat:paused");        continue
        if seat.status != "running":     stage.stop(seat.seat_id, "seat:disconnected");  continue
        if not in_hours(seat, now):      stage.stop(seat.seat_id, "seat:outside_hours"); continue
        if now < seat.next_slot_at:      stage.stop(seat.seat_id, "select:not_due");     continue

        stage.passx(seat.seat_id)
        epoch = acquire(store, seat, now, ledger)     # 8.3
        if epoch is None:
            continue                                  # stopped as lease:held_elsewhere
        try:
            work_one(store, unipile, seat, epoch, now, ctrl, ledger)   # 8.4
        finally:
            release(store, seat, epoch)

    return finish(ledger)     # builds the report, writes it to S3, returns it
```

Note the loop does **one action per seat per tick**, not a batch. At 15 to 37 actions per
seat per day against 120 ticks, there is no reason to ever do two, and doing one makes
every failure mode a single-item problem.

### 8.3 Acquire and release

```python
LEASE_SECONDS = 90          # > the 60s Lambda timeout, so a killed tick's lease outlives it

def acquire(store, seat, now, ledger):
    try:
        item = store.update_if(
            table="li_seats", key=seat.seat_id,
            set={"lease_holder": INVOCATION_ID, "lease_until": now + LEASE_SECONDS},
            add={"lease_epoch": 1},
            condition="attribute_not_exists(lease_until) OR lease_until < :now",
            values={":now": now},
            returning="ALL_NEW")
        return item["lease_epoch"]                 # the fencing token
    except ConditionFailed:
        ledger.stage("lease").stop(seat.seat_id, "lease:held_elsewhere")
        return None

def release(store, seat, epoch):
    # Only the holder may release. A zombie whose lease was stolen fails here and that is correct.
    store.update_if(table="li_seats", key=seat.seat_id,
                    remove=["lease_until", "lease_holder"],
                    condition="lease_epoch = :e", values={":e": epoch},
                    ignore_condition_failure=True)
```

**Why the fencing token and not just a TTL lock.** A Lambda can be paused by the platform,
lose its lease to the timeout, and resume mid-flight while a newer tick already holds the
seat. A pure TTL lock does not stop the zombie's final write. The epoch does: every write
the zombie attempts is conditional on `lease_epoch = :e`, and the epoch has moved.

### 8.4 One action, end to end

```python
def work_one(store, unipile, seat, epoch, now, ctrl, ledger):
    e = store.query_first("li_enrollments", index="by_seat_due",
                          pk=seat.seat_id, sk_lte=now)
    if not e:
        ledger.stage("select").stop(seat.seat_id, "select:nothing_due"); return

    key = f"{e.campaign_id}#{e.person_id}#{e.step_index}"
    action_type = step_type(e)
    b = ledger.stage("budget"); b.arrive(key)

    # 1. CLAIM. The idempotency gate. Nothing before this line touches the network.
    try:
        store.put_if_absent("li_outbox", {
            "action_key": key, "state": "claimed", "seat_id": seat.seat_id,
            "action_type": action_type, "attempt_id": INVOCATION_ID,
            "lease_epoch": epoch, "claimed_at": now})
    except ConditionFailed:
        b.stop(key, "outbox:already_claimed"); return

    # 2. BUDGET, before the send. An over-count under-sends; an under-count breaches a cap.
    #    Day and week move together or not at all.
    try:
        store.transact([
            AddIfUnder("li_budgets", f"{seat.seat_id}#day#{day(now)}#{action_type}",  cap=seat.caps[action_type + "_day"]),
            AddIfUnder("li_budgets", f"{seat.seat_id}#week#{week(now)}#{action_type}", cap=seat.caps[action_type + "_week"]),
        ])
    except ConditionFailed as exc:
        store.update("li_outbox", key, set={"state": "released", "reason": exc.code})
        b.stop(key, exc.code)          # budget:day_cap or budget:week_cap
        return

    # 2b. Rolling truth, not just calendar windows.
    if rolling_7d_count(store, seat, action_type, now) >= seat.caps[action_type + "_week"]:
        store.update("li_outbox", key, set={"state": "released", "reason": "budget:rolling_week"})
        b.stop(key, "budget:rolling_week"); return

    b.passx(key)
    s = ledger.stage("send"); s.arrive(key)

    if ctrl.dry_run:
        store.update("li_outbox", key, set={"state": "released", "reason": "control:dry_run"})
        s.flag(key, "control:dry_run"); s.passx(key)
        bump_slot(store, seat, epoch, now); return

    # 3. MARK SENDING, fenced. After this line a crash is a maybe-sent.
    store.update_if("li_outbox", key, set={"state": "sending", "sending_at": now},
                    condition="#s = :claimed AND lease_epoch = :e",
                    values={":claimed": "claimed", ":e": epoch})

    # 4. SEND. The only network write in the tick.
    try:
        resp = unipile.send(seat.unipile_account_id, e, action_type)
    except RateLimited as exc:                      # api/ or provider/too_many_requests
        # Budget is NOT refunded. See 3.3 note 2 and 02-governor-and-pacing.md: Unipile
        # documents repeated reject codes as a disconnection cause, so an error costs a slot.
        store.update("li_outbox", key, set={"state": "failed", "error_type": exc.type})
        s.stop(key, "send:api_429" if exc.unipile_side else "send:provider_429")
        backoff_seat(store, seat, epoch, exc.retry_after or 900); return
    except ProviderRejected as exc:
        store.update("li_outbox", key, set={"state": "failed", "error_type": exc.type})
        s.stop(key, "send:rejected"); return
    except Timeout:                                  # indeterminate: it may have been sent
        store.update("li_outbox", key, set={"state": "sending", "flag": "indeterminate"})
        s.stop(key, "record:maybe_sent")              # the poll resolves it; never retried blind
        return

    s.passx(key)

    # 5. RECORD. Idempotent: re-running these is harmless.
    r = ledger.stage("record"); r.arrive(key)
    store.update("li_outbox", key, set={"state": "sent", "provider_id": resp.id, "sent_at": now})
    store.update("li_enrollments", e.enrollment_id, set=advance(e, now))
    bump_slot(store, seat, epoch, now)
    mirror_to_attio(e, action_type, resp)           # tools/ingest/attio.py, unchanged
    r.passx(key)


def bump_slot(store, seat, epoch, now):
    gap = random.uniform(8 * 60, 15 * 60) * daily_variance(seat, now)   # +/- 20%
    store.update_if("li_seats", seat.seat_id, set={"next_slot_at": now + gap},
                    condition="lease_epoch = :e", values={":e": epoch})
```

### 8.5 The 4-hour poll

The poll is the system's conscience. It does four things, in this order:

1. **Resolve maybe-sents.** Every `li_outbox` row in `sending` older than 10 minutes:
   check Unipile's own record (sent invitations, chat messages) for the person. Resolve to
   `sent` or `failed`. If undecidable, set `needs_human` and fire Slack. **Never retry
   blind**, because Unipile has no idempotency key.
2. **Reconcile accepts.** Diff `relation-requests?type=sent` against our own invite record.
   This exists because `relation.new` can lag up to 8 hours by Unipile's own documentation,
   and because their webhook retry ladder is weak or unclear (section 3.5).
3. **Refresh seat health.** `GET /accounts`; write `status` back to `li_seats`; on
   `disconnected` or `errored`, pause every enrollment on that seat and alert. Unipile's
   docs require exactly this: "pause workflows that depend on an account".
4. **Sweep due-date drift.** Anything in `li_enrollments` whose `next_due_at` is more than
   a day past with no outbox row gets re-queued or stopped with a reason.

Scheduled as `rate(4 hours)` with a 20-minute flexible window, so the diff against
LinkedIn's relation list happens at an irregular time of day, which is also the behaviour
Unipile recommends ("random intervals").

---

## 9. Deploy and secrets plan

### 9.1 `./tools/linkedin/deploy/deploy.sh`

Modelled directly on `tools/ingest/deploy/deploy.sh`: idempotent, creates what is missing,
updates what exists, plain zip, **no Docker, no ECR**. Steps:

1. Read `.env` (`set -a; . ./.env; set +a`), assert `UNIPILE_API_KEY`, `UNIPILE_DSN`,
   `UNIPILE_WEBHOOK_SECRET`, `ATTIO_API_KEY`, `APP_PASSWORD`, `WEBHOOK_SECRET`.
2. Create the six DynamoDB tables if absent, on-demand billing, PITR on, TTL enabled on
   `li_budgets.ttl` and `li_events.ttl`, the three GSIs.
3. Create `gtm-linkedin-role` with an inline policy scoped to exactly those six table ARNs
   plus their indexes, `s3:PutObject` on `<bucket>/linkedin/*`, and basic execution. **No
   wildcards on table names.**
4. Zip `tools/linkedin` as the package root plus `deploy/lambda_handler.py`, the same
   structure the ingest zip uses so imports do not depend on repo layout.
5. Create or update the Lambda: `python3.12`, **512 MB**, **timeout 60s** (the tick's
   safety property, section 3.9), environment written through `json.dumps` to a gitignored
   temp file and passed as `file://` (the `Variables={...}` shorthand breaks on any value
   containing `=`, which bit the ingest deploy live on 2026-09-16).
6. Create `gtm-linkedin-scheduler-role` and the three schedules with their flexible windows.
7. **No Function URL.** Anonymous POSTs to Lambda Function URLs are blocked account-wide in
   this AWS account; ingress is the Vercel proxy. Print the exact URL to register in the
   Unipile dashboard: `https://gtm-ingest.vercel.app/api/webhook?source=unipile&k=<WEBHOOK_SECRET>`.
8. `--smoke`: invoke `{"mode":"tick","force_dry_run":true}`, fail the deploy non-zero if
   the returned report is unbalanced, if `applied` is not false, or if any required env var
   came back empty.

### 9.2 Secrets

- **Source of truth:** `.env` at the repo root, gitignored, as today.
- **Delivery:** Lambda environment variables, written as one JSON file, never sed'ed.
- **The known hazard, closed:** `update-function-configuration --environment` replaces the
  whole environment. `tools/ingest` lost values to this twice. Mitigation here is threefold:
  the script lists every variable in one array that the handler also imports as its required
  list; the handler asserts non-empty at import time; step 8 fails the deploy if the
  assertion trips. **A wiped secret becomes a failed deploy, never a silent Monday morning.**
- **Scope:** a Unipile **v2 scoped API key** used by nothing else, so a leak is bounded to
  the LinkedIn seats and revocation does not break another tool.
- **Never logged.** The Slack notifier already follows this rule in `events.py` (never logs
  the webhook URL); carry the same rule for the Unipile key and the signature value.
- **Rotation:** change `.env`, re-run `deploy.sh`, re-register the webhook secret in the
  Unipile dashboard. Two minutes, one command, no console.

---

## 10. Local test plan

**Principle: the swarm must be able to run a full simulated business day, offline, in under
a second, and have the result mean something.**

### 10.1 The two seams

- `UnipileTransport` (real: raw `urllib`, no SDK) and `FakeUnipile` (fixture-driven).
- `Store` with exactly `get`, `put_if_absent`, `update_if`, `add_if_under`, `transact`,
  `query_index`, `scan`; implemented by `DynamoStore` and `MemoryStore`.

**The contract test is the important part.** One scenario file runs against both stores,
and `MemoryStore` must fail exactly the conditions DynamoDB fails. Without that, offline
tests are theatre.

### 10.2 Fixtures (`tools/linkedin/fixtures/`)

JSON captured or hand-built, one file per case: invitation accepted; `429`
`api/too_many_requests` with `retry-after`; `429` `provider/too_many_requests` with no
retry hint; `provider/unprocessable_entity`; a checkpoint (`TRY_ANOTHER_WAY`);
`account.status.errored` with `reason: proxy`; `relation.new`; `message.new`; a
signed webhook body with its matching `unipile-signature` header; the same body with the
signature computed over a re-serialised version, which must fail.

### 10.3 Time

`now` is a parameter everywhere. Nothing in the engine reads the clock. A day of ticks is a
loop over 120 integers.

### 10.4 The suite

`python3 -m tools.linkedin.test_engine` (no network, following the `test_ingest` /
`test_smartlead` convention) plus `python3 -m tools.linkedin.tick --selftest`, matching the
existing `events --selftest` / `cutover --selftest` pattern. The scenario matrix is the one
in section 3.10, and every test asserts `arrived = passed + stopped` on every stage.

### 10.5 The three rehearsal levels an agent uses

1. `--selftest`: fixtures, `MemoryStore`, `FakeUnipile`. Free, instant, offline.
2. `python3 -m tools.linkedin.tick --dry-run`: real DynamoDB, real enrollments, no network
   write. Produces a real report with `applied: false`.
3. `deploy.sh --smoke`: the deployed Lambda, dry run, ledger must balance.

Only after all three does anything real get sent, and the first real run uses
`max_actions_per_tick = 1` with a two-person cohort.

---

## 11. Risks, and what would make me switch

| Risk | Likelihood | What it does | Mitigation already in the design | Would it flip the recommendation? |
|---|---|---|---|---|
| Unipile webhooks are worse than documented, or v2 stays beta | **High**, the docs already contradict themselves and the marketing (section 3.5) | Accepts and replies arrive late or not at all | The 4-hour poll is the source of truth by design | **No.** This is a vendor risk, not a runtime risk |
| The Vercel-to-Lambda hop misses a 5-second ack | Medium | Some events lost | Poll reconciles; dedupe is atomic so replays are free | **No**, but it would justify moving *only the ingress* to a first-party endpoint |
| We hand-roll the lease wrong | Low to medium | Two sends on one seat, the exact thing LinkedIn punishes | Fencing token, plus the contract test suite, plus one action per seat per tick | **No**, but it is the reason section 10's concurrency scenarios are mandatory, not optional |
| A silent stall (schedule disabled, role broken) | Medium | Outreach quietly stops | Daily report shows zero actions; Slack on any tick exception; missing tick reports in S3 are visible | No |
| Seat restricted or disconnected by LinkedIn | **High**, it is the nature of the channel | A seat goes dark | `account.status.*` consumed, enrollments paused, Slack alert, hosted reconnect link | No |
| Secrets wiped by a redeploy | **Was high, now low** | Engine dies at the next tick | Import-time assertion plus post-deploy smoke | No |
| Agent operator error on raw AWS CLI | Medium | A malformed `UpdateExpression` corrupts control state | The `control` CLI verb is the only supported path | No, but it is the strongest argument Convex has |
| **A human inbox UI becomes necessary** | Medium | Two senders need to read and reply to threads | Out of scope today; package 7 in the build estimate | **Yes, partly.** A reactive multi-user UI is exactly what Convex is for. The answer then is a Convex-backed frontend reading a mirror, not a rewrite of the engine |
| Seats grow past ~10, or actions past ~500/day | Low | More contention | One lease per seat scales linearly; nothing here is a bottleneck | No |
| This becomes a product for customers | Low | Multi-tenancy, auth, billing | None of it is designed for | **Yes.** At that point the standard stack exists precisely for this and the engine gets rebuilt on it |

**The three things that would make me switch to Convex today, if any were true:**

1. If the ledger, the Attio client and the reason vocabulary were **not** already written,
   tested and load-bearing in Python. They are, so R15 dominates.
2. If the system needed a **real-time UI for humans**. It does not, and the moment it does,
   that is a separate decision about a frontend.
3. If the swarm could **not reliably operate AWS** (IAM, deploys, CLI). It already operates
   `gtm-ingest`, so this is settled by precedent rather than by argument.

**The one thing that would make me switch to a container:** if we ever needed a persistent
outbound connection (a websocket to a vendor, a long-lived browser session). Nothing in the
Unipile API needs one.

---

## 12. Sources

| What | Where | Read |
|---|---|---|
| Lambda pricing: $0.20 per million requests, $0.0000166667 per GB-second x86, free tier 1M requests and 400,000 GB-s | aws.amazon.com/lambda/pricing/ | 2026-09-17 |
| EventBridge Scheduler pricing: 14,000,000 free invocations per month, then $1.00 per million | aws.amazon.com/eventbridge/pricing/ | 2026-09-17 |
| EventBridge Scheduler: at-least-once delivery, configurable retries, flexible time windows | docs.aws.amazon.com/scheduler/latest/UserGuide/managing-schedule-retry-policy.html | 2026-09-17 |
| EventBridge Scheduler: cron with named timezone, DST handling, 60-second invocation precision | docs.aws.amazon.com/scheduler/latest/UserGuide/schedule-types.html | 2026-09-17 |
| EventBridge Scheduler: FLEXIBLE mode and `MaximumWindowInMinutes` | docs.aws.amazon.com/scheduler/latest/UserGuide/managing-schedule-flexible-time-windows.html | 2026-09-17 |
| DynamoDB on-demand: $0.625 per million writes, $0.125 per million reads (US East, N. Virginia); free tier is provisioned-mode only | aws.amazon.com/dynamodb/pricing/ and .../pricing/on-demand/ | 2026-09-17 |
| DynamoDB conditional writes: `attribute_not_exists`, condition evaluated atomically on the write | docs.aws.amazon.com/amazondynamodb/latest/developerguide/Expressions.ConditionExpressions.html | 2026-09-17 |
| DynamoDB `UpdateItem`: `ADD` atomic counters, `ConditionExpression` on update | docs.aws.amazon.com/amazondynamodb/latest/APIReference/API_UpdateItem.html | 2026-09-17 |
| DynamoDB locking guidance: optimistic (version + conditional write) vs pessimistic (TransactWriteItems, lease with heartbeat) | docs.aws.amazon.com/amazondynamodb/latest/developerguide/BestPractices_ImplementingVersionControl.html | 2026-09-17 |
| Convex pricing: Free plan 1M function calls, 20 GB-hours action compute, 0.5 GB storage; Professional $25 per developer per month adds log streaming and exception reporting | convex.dev/pricing | 2026-09-17 |
| Convex limits: actions time out at 10 minutes, Convex runtime 64 MiB / Node 512 MiB, 256 log lines per function, 4 KiB per line | docs.convex.dev/production/state/limits and docs.convex.dev/functions/actions | 2026-09-17 |
| Convex guarantees: scheduled mutations exactly once and auto-retried, **scheduled actions at most once and never retried** | docs.convex.dev/scheduling/scheduled-functions and docs.convex.dev/api/interfaces/server.Scheduler | 2026-09-17 |
| Convex crons: UTC only, no flexible window, "at most one run of each cron job can be executing at any moment" | docs.convex.dev/scheduling/cron-jobs | 2026-09-17 |
| Convex OCC write conflicts and the hot-counter warning | docs.convex.dev/error | 2026-09-17 |
| Convex HTTP actions: `*.convex.site`, raw body available, not auto-retried, 20 MB limit | docs.convex.dev/functions/http-actions | 2026-09-17 |
| Fargate pricing: $0.000011244 per vCPU-second, $0.000001235 per GB-second (US East, N. Virginia) | aws.amazon.com/fargate/pricing/ | 2026-09-17 |
| Lightsail: $5/month Linux bundle, 0.5 GB / 2 vCPU / 20 GB SSD / 1 TB transfer with public IPv4; $3.50 IPv6-only | aws.amazon.com/lightsail/pricing/ | 2026-09-17 |
| Unipile v2 webhook signature: `unipile-signature: t=,v0=`, HMAC-SHA256 over `${timestamp}.${rawBody}`, verify raw bytes, timestamp-age check (their example uses 300s), "quickly return 2xx prior to any complex logic" | developer.unipile.com/v2.0/docs/configure-a-webhook (and its `.md` form) | 2026-09-17 |
| Unipile v1 webhook retries: "reply 200 in less than 30sec as a Webhook makes five retry attempts... incremental time delay" | developer.unipile.com/docs/webhooks-2 | 2026-09-17 |
| Unipile marketing: "retry failed deliveries up to 5 times with exponential backoff", 30-day delivery logs in the dashboard | unipile.com/developer-real-time/ | 2026-09-17 |
| Unipile v2 rate limits: three levels, rolling fixed windows, `429 api/too_many_requests` vs `429 provider/too_many_requests`, `retry-after` and `x-ratelimit-*`, cached GETs do not count | developer.unipile.com/v2.0/docs/rate-limits | 2026-09-17 |
| Unipile LinkedIn ceilings: 80 to 100 invitations/day and ~200/week, 100 to 150 messages/day, 80 to 100 profile fetches/day; "space out actions randomly with intervals of ~1 minute, distributed across multiple launches during working hours" | developer.unipile.com/v2.0/docs/provider-limits-and-restrictions | 2026-09-17 |
| Unipile v2 event taxonomy (`account.status.*`, `relation.new`, `message.new`) and the v1-to-v2 mapping | developer.unipile.com/v2.0/docs/migration-webhooks | 2026-09-17 |
| Claimed v2 webhook ack budget (5 seconds) and retry ladder (2s, 12s); `relation.new` up to 8 hours late; no idempotency key; Python SDK unreleased; EUR 49 base pricing stable since Nov 2024; the 8-to-11-day MVP build estimate | `../unipile-reliability-2026-09-17.md` | 2026-09-17 |
| The `gtm-ingest` Lambda, `deploy/deploy.sh`, the S3 seen store's non-atomic test-and-set, the account-wide Function URL block, the Vercel proxy ingress, the whole-environment REPLACE hazard, the Slack notifier | `../../../tools/ingest/CLAUDE.md`, `../../../tools/ingest/deploy/` | repo, 2026-09-17 |
| The ledger law: `arrived = passed + stopped`, closed reason vocabularies, every run writes a report, printing is not persisting | `../../../tools/CLAUDE.md`, `../../../tools/ingest/ledger.py`, `report.py` | repo, 2026-09-17 |
| Standard stack for new tools; microservices on AWS, frontends on Vercel | `../../../CLAUDE.md` | repo, 2026-09-17 |

**Two facts flagged as contested rather than settled**, so nobody builds on sand:

1. **The v2 webhook ack budget and retry ladder.** `../unipile-reliability-2026-09-17.md`
   records 5 seconds and two retries (2s, 12s) from
   developer.unipile.com/v2.0/docs/configure-a-webhook. A direct re-read of that page and
   its markdown form on 2026-09-17 shows only "quickly returns a successful status code
   (2xx) prior to any complex logic", with no numbers. The v1 page says 30 seconds and five
   retries; the marketing page says five with exponential backoff and a replayable log. The
   design above assumes the strictest of these and is correct under all of them, because the
   poll is the source of truth. **Settle it by sending a test event to a deliberately slow
   endpoint and reading the dashboard's delivery log**, which is a 20-minute experiment on
   the first day of any trial.
2. **DynamoDB storage price per GB-month** was not verified in this pass. It does not move
   the total: our whole dataset is a few megabytes.
