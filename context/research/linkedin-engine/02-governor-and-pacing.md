# The governor: component research and design (2026-09-17)

The pacer is the one component of the LinkedIn engine where a bug costs a seat rather than a sprint. This
file does three things and nothing else: it reads the actual source of the three prior-art governors line by
line, it re-verifies every number in the governor table from sources rather than from the summary, and it
states the governor as a buildable spec with its failure modes and the tests that prove them.

**Scope.** Nairon's own LinkedIn outreach, internal use. Seats in order: Mahan's throwaway account first,
then Luka's and Mahan's daily drivers, four to five later. **80 invitations per seat per week is Luka's
accepted ceiling** (`../../process/11-linkedin-heyreach.md` section 4, 2026-09-17: *"80 invitations per seat
per week, 15 a day; a cold seat ramps from 5 to 8 a day"*). Every number below is tuned to that ceiling, not
to a ceiling this file invents.

**What this file is not.** It is not the storage design (separate note), not the sequence state machine, not
the send layer. It stops at the boundary where the governor says allow, defer or halt.

**Read first.** `../unipile-prior-art-2026-09-17.md` section (e) is the governor table this file verifies.
`../unipile-reliability-2026-09-17.md` section 6 is the work-package breakdown; the governor is package 3.
`../../../tools/CLAUDE.md` is the ledger law this component has to obey.

**Method.** The three repositories were read from GitHub raw and the GitHub trees API, not from their
READMEs. Unipile's API semantics were read from the OpenAPI document vendored at
`mvanhorn/printing-press-library/library/social-and-messaging/unipile/spec.json` (OpenAPI 3.0.0, `info.title`
Unipile, `info.version` 1.0, 3.76 MB, read 2026-09-17) and from Unipile's own `.md` doc pages. Every fact
carries a path with a line number or a URL with a date. **"Not documented" is written in preference to any
inference.**

---

## (a) The one-screen answer

**The three prior-art governors solve three different problems and only one of them is a governor.**

- **openclaw-unipile is the governor.** It is the only one of the three that has all of: rolling
  multi-window budgets, a timezone-aware working-hours gate, a minimum-spacing floor, per-call jitter, a
  writes-only mutex, in-flight reservations so concurrent callers cannot collectively overshoot, an error
  cost multiplier, and an indeterminate-write path that refuses to double-send. Twelve of its tests are
  about pacing specifically. **Read it, then re-express it in Python.** It is MIT, so verbatim porting is
  legally fine, but it is TypeScript against a Node SDK and its persistence model is wrong for us (below).
- **YALC is the campaign engine, and its limiter is the weakest part of it.** `src/lib/rate-limiter/index.ts`
  is 128 lines: a fixed-window token bucket with **hard-coded global constants** (`'linkedin.connect': 30`,
  `'linkedin.dm': 50`), **no weekly window at all**, and a refill boundary computed in the **server's** local
  timezone. Its one genuinely good idea is the atomic conditional decrement. Its reply blocklist is worth
  copying wholesale as a concept. Its send loop uses a **constant** delay with no jitter, which is precisely
  the tell the 601-request operator diagnosed on himself.
- **printing-press's budget.go is a counting model, 191 lines, with a hole in it that nobody has noticed.**
  Counting the seat's budget from Unipile's synced invitation history rather than from our own send log is
  the right idea and we did not have it. But the endpoint it counts from,
  `GET /api/v1/users/invite/sent`, is documented in Unipile's own OpenAPI as **"Returns a list of all
  invitations sent that are pending"**. Accepted invitations leave that list. So a rolling 7-day count taken
  from it **systematically undercounts by roughly the accept rate**, in the unsafe direction. The fix is
  cheap and is in section (c): keep a high-water-mark table, never delete a row.

**The four things to take from the code that are not in the summary table.**

1. **In-flight reservations, not just counters.** openclaw reserves the cost at gate time and releases it on
   success or failure (`src/rateLimit/index.ts:195`, `:234`, `:495`). Without this, two callers both read
   "14 used of 15" and both send. Its test at `tests/rateLimit.test.ts:150` is named exactly that.
2. **Hard blocks and soft blocks are different objects.** Budget and working hours throw immediately and are
   never slept on. Spacing and cooldown are waitable, and the caller declares its own wait budget
   (`src/rateLimit/index.ts:243-335`, `tests/affordability.test.ts:136`: *"budget exhaustion is never waited
   on, regardless of waitUpToSec"*). This distinction is what turns a governor into something a scheduler
   can plan against, and it is what produces the three-valued verdict our spec needs.
3. **A timed-out write is charged to the budget as if it succeeded.** `runner.ts:232` calls `recordSuccess`
   on a 504, flagged `indeterminate`. Failing it open would let a retry double-send; failing it closed would
   undercount. Charging it and refusing to retry until verified is the only correct answer, and it is the
   exact bug the public 601-request run died on.
4. **Unipile tells you, in their own words, that error handling is a disconnection risk.** The account
   lifecycle page lists as a LinkedIn disconnection cause: *"Too many request with with reject code
   (invalid_attendee, insufficient_credit..) (you need to handle error code and stop/adapt sequence)"*
   (`https://developer.unipile.com/docs/account-lifecycle.md`, `updatedAt` **2026-04-16**, read 2026-09-17,
   typo theirs). That is the vendor stating that a retry loop on rejects costs you the seat. It is the
   primary-source justification for charging errors against the budget.

**The one structural change to make versus all three.** All three prior-art governors persist their counters
as **day buckets**. openclaw sums UTC date strings (`src/rateLimit/storage.ts:199-218`), YALC refills at a
local-midnight boundary, budget.go counts rows against a `-24h` and `-7d` cutoff but its source table is a
mirror refreshed on a schedule. Day bucketing is why openclaw's "rolling 7 day" window is actually **7 to 8
calendar days wide depending on the hour of the UTC day** it is evaluated at. At 80 a week with two humans
sharing the seat we cannot afford that slack. **Store timestamped events and sum a true rolling window.** It
is not harder, and it removes an entire class of clock bug.

---

## (b) Findings: the three sources, read as code

| Source | Licence | The module that matters | Lines | Port verbatim? |
|---|---|---|---|---|
| **CassiaResearch/openclaw-unipile** | **MIT**, `Copyright (c) 2026 Cassia Research` | `src/rateLimit/{index,categories,pacing,storage,mutex}.ts` | 640 / 111 / 193 / 269 / 13 | **Legally yes, practically no.** Re-express in Python. The algorithm ports one for one; the persistence must not |
| **Othmane-Khadri/YALC-the-GTM-operating-system** | **MIT**, `Copyright (c) 2025-2026 Othmane Khadri` | `src/lib/rate-limiter/index.ts`, `src/lib/campaign/blocklist.ts`, `src/lib/campaign/schedule.ts` | 128 / 112 / 203 | **No for the limiter** (it is weaker than ours needs to be). **Yes for the blocklist shape** and the business-day delay helper, re-expressed |
| **printing-press-library**, `library/social-and-messaging/unipile` | **Apache-2.0**, `Copyright 2026 fuushyn and contributors`, with a `NOTICE` file | `internal/cli/budget.go`, `internal/cli/accepted.go` | 191 / 149 | **Idea only.** Apache-2.0 section 4(d) means carrying the NOTICE if we copy; we are copying an idea, not code, so nothing to carry |

All three licences permit use. **openclaw and YALC are MIT, so a verbatim port carries only the copyright
notice.** printing-press is Apache-2.0 with a NOTICE, which is a live obligation if code were copied; we are
taking the counting model, which is not copyrightable, so nothing attaches. **Attribution in a code comment
is still the right thing for all three**, because the next person to read our pacer should be able to find
the prior art.

### b.1 openclaw-unipile: the pacer, read module by module

**The quota model** is a category table, not a flat cap. `src/rateLimit/categories.ts:2-10` names seven
categories: `invitation_write`, `message_write`, `profile_read`, `search_results`, `relation_poll`,
`default`, `cached_read`. `categories.ts:13-26` gives each a rule with eight fields: `dailyLimit`,
`weeklyLimit?`, `monthlyLimit?`, `minSpacingSec`, `cooldownSec`, `workingHoursOnly`, `bypassAll`,
`serializeCalls`. `resolveCategoryRules` at `:28-107` binds them:

| Category | Day | Week | Month | Min spacing | Cooldown | Working hours | Serialised |
|---|---|---|---|---|---|---|---|
| `invitation_write` | config | **config (the only weekly window)** | config | `invitationMinSpacingSec` | 0 | **yes** | **yes** |
| `message_write` | config | none | config | 0 | 0 | **yes** | **yes** |
| `profile_read` | config, **doubled for Sales Navigator or Recruiter** | none | config | 0 | 0 | no | no |
| `search_results` | config, **clamped to 1000 for a classic account** | none | config | 0 | 0 | no | no |
| `relation_poll` | catch-all | none | catch-all | 0 | **`pollingCooldownHours * 3600`** | no | no |
| `default` | catch-all | none | catch-all | 0 | 0 | no | no |
| `cached_read` | `+Infinity` | none | none | 0 | 0 | no | no, and `bypassAll: true` |

Two things to steal from that table. **Only invitations get a weekly window**, because only invitations have
a weekly LinkedIn ceiling worth modelling. And **`cached_read` bypasses the limiter entirely**
(`categories.ts:16-19` comment: *"no mutex, no gate, no jitter, no usage tracking. Use only for endpoints
that never hit the provider"*). Reading our own mirror must not spend budget. Obvious once written down, and
easy to get wrong.

**The defaults** are in `src/configSchema.ts:29-52`: `invitationsPerDay` 80, `invitationsPerWeek` 200,
`invitationsPerMonth` 600, `profileReadsPerDay` 100, `messagesPerDay` 100, `defaultPerDay` 100,
`jitterMinMs` 400, `jitterMaxMs` 1500, `invitationMinSpacingSec` 90, `pollingCooldownHours` 4, working hours
`09:00` to `18:00`, timezone `"system"`, days `["mon","tue","wed","thu","fri"]`. **Those are Unipile's
published numbers transcribed, not measured numbers**, which matters: the mechanism is worth more than the
constants.

**Rolling windows.** `src/rateLimit/index.ts:246-295` is `hardBlockingReason`. It checks working hours, then
day, then week, then month, each as `windowTotal(sumCategoryAcrossDates(state, category, N)) + inFlight`.
`sumCategoryAcrossDates` (`storage.ts:199-218`) iterates the day-bucket map and includes a bucket when
`Date.parse(date + "T00:00:00Z") >= now - N*86400000`. **This is day-bucketed, not rolling.** Evaluate the
7-day window at 01:00 UTC and eight buckets qualify; evaluate it at 23:00 UTC and seven do. The error is in
the safe direction (it over-counts early in the day) but it is not deterministic, and the daily window
inherits a worse version of the same problem: **the daily budget resets at UTC midnight while the
working-hours gate runs in the seat's IANA timezone.** For a US Pacific seat that reset lands at **17:00
local, inside the 09:00 to 18:00 send window**. A Pacific seat can therefore spend a full fresh daily quota
in the last hour of its own working day. This is a real, specific bug shape and it is the reason our spec
pins the day boundary to the seat's local midnight.

**The working-hours gate** is `src/rateLimit/pacing.ts:123-144`, `checkWorkingHours`. It formats `now`
through `Intl.DateTimeFormat` with the configured IANA zone (`pacing.ts:73-109`), normalises the ICU
`hour12:false` midnight-is-24 quirk at `:97`, supports **overnight windows** where start is greater than end
(`:135-138`), and falls back to host time with a once-per-zone warning on an invalid timezone
(`:102-108`). `nextWorkingHoursStart` at `:180-193` finds the next open minute by **stepping one minute at a
time over an eight-day horizon** rather than doing the arithmetic, with the stated reason at `:176-179`:
*"analytic math gets ugly for overnight windows in arbitrary TZs"*. That is 11,520 iterations of a pure
function and it is the right trade. Copy the approach.

**Jitter** is `pacing.ts:17-20`, a uniform draw between `jitterMinMs` and `jitterMaxMs`, applied at
`index.ts:496` immediately after the reservation is taken and immediately before the call goes out. Note
what it is **not**: it is not the gap between invitations. It is sub-second noise on every outbound HTTP
call. The gap between invitations is the separate 90-second `minSpacingSec` floor.

**The writes-only mutex** is three parts. `src/rateLimit/mutex.ts:1-13` is a 13-line promise-chain
`AsyncMutex`. `categories.ts` sets `serializeCalls: true` on `invitation_write` and `message_write` only,
with the reasoning written at `:21-24`: *"Typically only writes, where concurrent calls from a single
account are the primary bot-detection signal."* And `src/tools/runner.ts:268` is the whole enforcement:
`return rule.serializeCalls ? ctx.limiter.runExclusive(invoke) : invoke();`. There is a second, weaker belt
at `runner.ts:161` (`executionMode: "sequential"` on write tools) with an honest comment calling the mutex
*"the source of truth across harnesses and concurrent callers"*. The test is
`tests/edgeCases.test.ts:30` (*"invitation_write calls run strictly one-at-a-time"*) paired with `:69`
(*"read categories (profile_read) do NOT serialize"*). **The mutex is in-process only**, which is fine for a
plugin and not fine for us; section (e) replaces it with a leased lock.

**The 429 and 500 cost multiplier** is `index.ts:33-34`: `PENALTY_MULTIPLIER = 5` and
`PENALTY_SPACING_BONUS_SEC = 120`. `recordFailure` at `:529-559` does three things on a penalty error: adds
**5** to the category's `penalty` counter for the day (`:538`), pushes `lastCallAt` **120 seconds into the
future** so the next spacing check has to wait it out (`:540-542`), and re-arms the polling cooldown if the
category has one (`:543-545`). `isRatePenalty` (`errors.ts:216-220`) fires on HTTP 429, 500, 502, 503, and
on the Unipile types `errors/too_many_requests`, `errors/limit_exceeded`, `errors/provider_error`. The
counter is split: `calls` and `penalty` are separate fields (`storage.ts:15-18`) and only their **sum** is
checked against the cap (`index.ts:173-175`), so the audit trail shows how much of the day's budget was
burned by real sends versus by punishment. Tests: `rateLimit.test.ts:127`, `edgeCases.test.ts:226` and
`:244`.

**The recovery map** is `skills/unipile-linkedin/references/error-codes.md`, 17 rows, plus
`src/errors.ts:11-34` which defines the 23-value `UnipileErrorCode` union that the map is keyed on. The five
rows that change control flow:

- `account_disconnected` / `checkpoint`: *"**Surface to the user.** Agent cannot fix; operator must reconnect
  via the Unipile dashboard."*
- `account_restricted`: *"LinkedIn has restricted the account. Stop, tell user."*
- `rate_limit`: *"LinkedIn itself rate-limited you. Back off far harder than our caps suggest."*
- `invitation_pending`: *"An invite from us is already pending for this target. Don't retry."*
- `timeout`, which gets its own section: *"`errorCode: "timeout"` means **indeterminate**: the write may
  have landed. Before retrying, verify"*, with a per-tool verification route and the note *"Cached reads lag
  ~30 to 60 s behind LinkedIn; wait before verifying."*

`isIndeterminateSend` (`errors.ts:206-210`) is deliberately narrow: only `errors/request_timeout` or HTTP
504, and **only on write categories**. `edgeCases.test.ts:311` asserts *"504 on profile_read is a normal
failure, not indeterminate"*. That narrowness is correct and worth preserving: treating everything
ambiguous as indeterminate would stall the queue.

**What openclaw does that we must not copy.** Persistence is a single JSON file per account written
`tmp` then `rename` (`storage.ts:136-149`, mode `0o600`), which is atomic, **but the write is debounced by
10 seconds** (`index.ts:35`, `PERSIST_DEBOUNCE_MS = 10000`, `schedulePersist` at `:221-228`). In-flight
reservations are explicitly **not persisted** (`index.ts:190-194`: *"Reset per process"*). A crash therefore
loses up to ten seconds of counted sends and every live reservation. For a local agent plugin that is a
reasonable trade. For a governor that is the only thing standing between us and a restricted seat it is not:
**our reservation must be durable before the HTTP call leaves.**

### b.2 YALC: the token bucket and the reply blocklist

**The token bucket**, `src/lib/rate-limiter/index.ts`, is 128 lines and its limits are a module-level
constant at `:14-19`:

```
const RATE_LIMITS: Record<string, number> = {
  'linkedin.connect': 30,   // per day
  'linkedin.dm': 50,        // per day (lowered from 100 during GTM-OS Day 30 announcement, restore after Apr 22)
  ...
}
```

Read that comment. The DM limit is a number somebody lowered for a marketing event and left a note to undo.
**The caps are global constants, not per-seat configuration**, so every connected LinkedIn account in the
system gets 30 a day whatever its age or history. There is **no weekly window anywhere in the file**, which
for LinkedIn is the binding constraint. And the reset boundary, `getNextMidnight()` at `:21-25`, is:

```
const tomorrow = new Date(now.getFullYear(), now.getMonth(), now.getDate() + 1)
return tomorrow.toISOString()
```

Those getters are **local to the server process**, then serialised as UTC. The bucket therefore refills at
the server's midnight, not the seat's, and moving the server moves every seat's day boundary. This is the
same class of bug as openclaw's UTC reset, arrived at from the opposite direction.

**The one thing worth taking** is `acquire()` at `:81-104`. Refill and decrement run inside one
transaction, and the decrement is conditional in SQL:

```
.where(and(..., gte(rateLimitBuckets.tokensRemaining, count)))
...
return changes > 0
```

Zero rows changed means the budget was already spent, and the caller is told no. **That is the correct
atomic reserve** and it is the shape section (e) requires, expressed in four lines. It is also the only
concurrency control in YALC: there is no mutex, so two workers can hold tokens for the same seat and send at
the same instant.

**The reply blocklist**, `src/lib/campaign/blocklist.ts`, is the better module. `hasReplied(tenantId, ident,
opts)` at `:44-111` checks three things and short-circuits on the first hit: any `campaign_leads` row for
this tenant matching the person's provider id, LinkedIn URL **or email** with `replied_at` or
`email_replied_at` set; a `lead_blocklist` row scoped `permanent`; or a `lead_blocklist` row scoped
`campaign` for this campaign. The cross-channel match on email is the good part: **a reply to our cold email
suppresses the LinkedIn touch**, which is the cross-lane exclusion problem we already have open
(`~/.claude/.../memory/cross-lane-exclusion-gap.md`). It is called before every send in the tracker at
`tracker.ts:292`, `:431`, `:498`, `:576`.

Its failure posture is declared and wrong for us. `:104-111`:

```
} catch (err) {
  console.error(`[blocklist] hasReplied(${tenantId}) lookup failed; allowing send (fail-open):`, err)
  return false
}
```

**Fail-open on a blocklist means a database blip messages someone who told you to stop.** The comment
justifies it as *"so a transient outage can't freeze the whole tracker"*. Freezing the tracker is exactly
what should happen. Ours fails closed.

**Two more things the tracker gets wrong, both instructive.** The pace delay at `tracker.ts:154-156` and
`:632` is `await delay(paceDelayMs)` where `delay` (`:991-993`) is a bare `setTimeout`, **a constant**, with
`secondsBetweenSends` defaulting to 180 (`schedule.ts:25`). Constant gaps are the diagnosed tell in the one
instrumented public failure. And the error path at `:628-635` reverts the lead from `Connect_Pending` back
to `Queued` on any exception, **including a timeout**, which reintroduces the double-send that the
`Connect_Pending`-before-the-call discipline at `:605-609` was written to prevent. YALC has the right
write-ordering and then undoes it in the catch block. There is no indeterminate state in the file.

Its daily budget, separately, is computed at `tracker.ts:561-566` from **its own rows**
(`leads.filter(l => l.connectSentAt && isToday(l.connectSentAt))`), where `isToday` (`:985-989`) compares
**UTC date strings**. So YALC runs two disagreeing counters at once: this one, and the token bucket. And
neither can see a human.

Accept detection is `checkAcceptances` at `:860-903`: `unipileService.listRelations(accountId, 500)`, build a
`Set` of `provider_id`, mark matching leads `Connected`. **No webhook, no cooldown, no randomised offset.**
The prior-art file is right that YALC polls rather than trusting `relation.new`; what it does not say is
that YALC has no guard on how often, which is the behaviour Unipile's own lifecycle page names as a
disconnection cause.

### b.3 printing-press: budget.go, and the hole in it

`internal/cli/budget.go` is 191 lines and the whole idea is in its help text at `:51-61`:

> *"Counts the invitations already sent from the local mirror and subtracts them from LinkedIn's published
> caps... Counts come from synced invitation history, so they include invitations sent from the LinkedIn UI
> as well as from this CLI. Use this command before any bulk invitation run. Do NOT treat it as LinkedIn's
> own counter; it reports what your synced history shows."*

The mechanics, `:93-143`: `dayCutoff = now - 24h`, `weekCutoff = now - 7 * 24h`, one query over
`resources WHERE resource_type = 'users-invite-sent'` pulling `json_extract(data,'$.parsed_datetime')`,
parsed as RFC3339, counted into `day` and `week`. Caps default to 100 and 200 (`:18-21`), described in the
source comment as *"Conservative LinkedIn caps published in Unipile's 'Provider Limits and Restrictions'
guide. Unipile enforces none of these; LinkedIn enforces all of them."* Status thresholds at `:175-184`:
`exhausted` at or above cap, `near-limit` at or above 80 percent, else `ok`. **This is a true rolling
window, evaluated against timestamps, not day buckets.** That part is right and is what we should copy.

**The hole.** The resource it counts is the local mirror of `GET /api/v1/users/invite/sent`. That endpoint is
documented in Unipile's own OpenAPI, `paths./api/v1/users/invite/sent.get`, as:

> `summary`: "List all invitations sent"
> `description`: **"Returns a list of all invitations sent that are pending."**

with exactly two parameters, `limit` (1 to 250) and `account_id`. **No date filter, no cursor by time, no
status filter, and no way to ask for invitations that are no longer pending.** The printing-press CLI wraps
it at `internal/cli/users_list-sent.go:20-28`, annotated `"pp:path": "/api/v1/users/invite/sent"`, and its
own one-line summary is the giveaway: *"Returns a list of all invitations sent that are pending."*

So an invitation that gets accepted **disappears from the only list the budget counts**. At the platform
average accept rate the 7-day count is low by roughly a quarter to a third, and it is low in the direction
that lets you send more. The 24-hour count is affected less only because accepts lag; the moment they land,
the invitation stops being counted for the remaining six days of the weekly window, which is when the weekly
ceiling actually binds.

**The counting model is still right.** Count from the platform's view rather than our own log. The
implementation has to change: keep a local **high-water-mark** table of every invitation ever observed
pending, never delete a row, and treat disappearance as *resolved*, not as *never happened*. Section (c) is
that design.

**And the test file is a smoke test.** `budget_test.go` is 32 lines and asserts only that `budget --help`
renders without panicking (*"Catches wiring regressions (missing AddCommand, panicking RunE on --help,
etc.)"*). There is **no behavioural test of the counting math anywhere in the package.** Treat budget.go as
a published idea, not as verified code.

The sibling command is worth reading too. `internal/cli/accepted.go:35-44` builds the post-acceptance
follow-up queue by diffing synced relations against synced conversations, and states the polling posture in
its own help text: *"Unipile's own guidance warns that polling the relations endpoint on a fixed schedule
looks like automation; this reads the local mirror instead."* Its "already talked to" test at `:86-95`
counts a person as contacted when any chat with them carries a message **in either direction**, using an
`inbound`/`outbound` split that ultimately keys on the message field `is_sender` (used directly at
`internal/cli/thread.go:107,121` and `internal/cli/digest.go:167`, the latter counting inbound as
`is_sender != '1'`). **That field is the mechanism for counting a human's hand-sent messages**, and it is
confirmed in the OpenAPI: the items schema under `paths./api/v1/messages.get.responses.200` carries
`is_sender` alongside `message_id`, `chat_id`, `account_id` and `timestamp`.

### b.4 The scoreboard

| Capability | openclaw | YALC | printing-press | Ours must |
|---|---|---|---|---|
| Per-seat configurable caps | **yes** | no, global constants | yes, CLI flags | **yes** |
| Weekly window | **yes**, invitations only | **no** | **yes**, rolling 7 d | **yes, and it is the binding one** |
| True rolling vs day buckets | day buckets (UTC) | fixed window (server local) | **true rolling** | **true rolling** |
| Day boundary in the seat's timezone | no, UTC | no, server local | n/a | **yes** |
| Working-hours gate, IANA timezone | **yes** | **yes** | n/a | yes |
| Holidays | no | no | no | **yes, and nobody has it** |
| Minimum spacing floor | **yes**, 90 s | constant 180 s, no floor concept | n/a | yes, 90 s, plus slots |
| Per-call jitter | **yes**, 400 to 1500 ms | **no** | n/a | yes |
| Randomised daily cap | **no** | no | no | **yes, and nobody has it** |
| In-flight reservations | **yes**, in memory | no | n/a | **yes, durable** |
| Concurrency control | **yes**, in-process mutex | no | n/a | **yes, leased lock** |
| Error cost multiplier | **yes**, 5x plus 120 s | no | no | yes |
| Indeterminate write handling | **yes** | **no**, reverts to queued | n/a | yes |
| Counts the human's own actions | **no** | **no** | **yes**, with the hole above | **yes, fixed** |
| Pending-invitation ceiling | no | no | no | **yes** |
| Accept-rate floor | no | no | no | **yes** |
| Kill switch | no | no | n/a | **yes** |
| Halt on checkpoint | surfaces the error, does not halt the lane | no | n/a | **yes, sticky** |
| Audit record per decision | **yes**, a 500-event ring | logs to stdout | n/a | **yes, durable, ledger law** |

Five rows have no prior art at all: holidays, a randomised daily cap on a Unipile stack, the pending ceiling,
the accept-rate floor, and the kill switch. Those are the parts we invent, and section (e) is where.

---

## (c) The human in the denominator

Two people share these seats with the machine. Luka and Mahan open LinkedIn, see someone worth knowing, and
connect. That invitation spends the same weekly budget as ours and LinkedIn does not care which of us sent
it. **A governor that counts only its own sends is measuring the wrong number**, which is printing-press's
insight and the reason their budget command exists.

### c.1 What Unipile actually exposes

All read from the vendored OpenAPI document on 2026-09-17.

| Surface | Path | Filters available | What it gives us |
|---|---|---|---|
| Invitations we and the human sent | `GET /api/v1/users/invite/sent` | `account_id`, `limit` 1 to 250. **No date filter. No status filter.** | **Pending invitations only.** `summary` "List all invitations sent", `description` **"Returns a list of all invitations sent that are pending."** Item fields include `date`, `parsed_datetime`, `invited_user_id`, `invited_user_public_id`, `invitation_text`, `inviter` |
| Messages we and the human sent | `GET /api/v1/messages` | `account_id`, **`after` and `before` as ISO 8601 UTC**, `sender_id`, `limit` 1 to 250 | Every message with **`is_sender`**, `timestamp`, `chat_id`, `message_id`, `account_id`. The `after` cursor makes this a clean incremental pull |
| Per-thread messages | `GET /api/v1/chats/{chat_id}/messages` | same `after` / `before` / `sender_id` / `limit` | Same shape, scoped to one thread |
| Connections | `GET /api/v1/users/relations` | `account_id`, `filter` by name, `limit` **1 to 1000**. **No date filter** | The accept signal, and the endpoint Unipile warns about |
| Withdraw | `DELETE /api/v1/users/invite/sent/{invitation_id}` | n/a | The withdrawal action |

Two asymmetries fall straight out of that table and they decide the design.

**Messages are easy.** `after` plus `account_id` plus `is_sender` is a complete, incremental, cheap count of
everything the seat sent, by hand or by machine. Poll hourly with `after` set to the last cursor, count items
where `is_sender` is truthy, subtract the `message_id`s our own send layer recorded, and the remainder is the
human's. No inference anywhere.

**Invitations are hard, and this is the finding.** The only list is pending-only, has no date filter, and
caps at 250 items. So:

- An invitation that is **accepted** leaves the list. It stops being counted while it is still inside the
  rolling 7-day window that actually binds.
- An invitation that is **withdrawn** leaves the list too.
- An invitation sent and accepted **between two polls** is never observed at all.
- With no date filter, every poll is a full re-read of up to 250 rows, and a seat with more than 250 pending
  needs pagination that the spec does not document a cursor for.

### c.2 The fix: a high-water-mark ledger, not a query

Do not compute the budget from the live list. **Fold the live list into a local table that only ever grows.**

```
observed_invitation
  seat_id
  invited_user_id            -- Unipile's provider id, the natural key
  first_seen_at              -- when WE first saw it pending; never updated
  sent_at                    -- parsed_datetime from Unipile, the real send time
  last_seen_pending_at       -- updated on every poll that still shows it
  our_action_id              -- null means a human sent it
  resolved_at, resolution    -- accepted | withdrawn | unknown, set when it leaves the list
```

Every poll upserts on `(seat_id, invited_user_id)`. A row that stops appearing gets `resolved_at` set and is
**kept**. The rolling windows then read `sent_at` off this table, not off the API, so accepted invitations
stay in the denominator for their full seven days. That is a table, an upsert and a two-line diff, and it
turns budget.go's idea into a correct one.

**`our_action_id IS NULL` is the human's column.** Attribution is by exact join on `invited_user_id` against
our own send log, not by timing heuristics. An invitation we cannot join to one of our sends was sent by a
human, and that is the number the machine's allowance has to shrink by.

### c.3 The blind window, sized honestly

The invitation list is the machine's only view of human invites, so the machine is wrong for exactly as long
as the poll interval. **How long that is, is a choice we should make deliberately.**

Unipile's polling warning is specifically about the **relations** list: *"batches of 500, with a limit on the
number of calls per hour, for example, a maximum of 4 calls per hour, depending on the account. This may
result in disconnection for some accounts"* (v2 limits page, `updatedAt` 2026-08-05, read 2026-09-17). Their
account lifecycle page names *"fetching profiles or list of relations every day at same hour"* as a
disconnection cause (`updatedAt` 2026-04-16). **Neither warning names the invitation list.** Unlisted routes
fall under the v1 catch-all: *"By default, limit each action to 100 per day per account"*.

So: **poll `/users/invite/sent` hourly at a randomised offset.** Twenty-four calls a day is 24 percent of the
catch-all budget, it is a different endpoint from the one Unipile warns about, and it shrinks the blind
window from four hours to one. Keep the relations poll on the strict four-hour randomised cooldown, because
that is the endpoint with the disconnection warning attached.

**What remains unobservable.** An invitation sent and accepted inside the same hour is never seen. At the
platform accept rate and an accept lag Unipile itself puts at *"up to 8 hours"*
(`developer.unipile.com/docs/detecting-accepted-invitations.md`, `updatedAt` **2026-03-31**, read
2026-09-17: *"We poll the relation list at random intervals to avoid any suspicious activity. As a result,
the webhook event may be triggered up to 8 hours after the connection is accepted"*), a same-hour accept is
rare but not impossible. **Do not engineer around it. Reserve for it.** The machine's weekly allowance is

```
machine_allowance = seat_weekly_ceiling - human_invites_observed - human_reserve
```

with `human_reserve` a flat constant (start at 8 of the 80) absorbing both the same-hour blind spot and the
up-to-one-hour reporting lag on everything else. **The reserve is the honest price of not being able to see
the whole truth, and it belongs in the config with a comment saying so.**

**Relations cannot patch the gap and it is worth saying why.** A new connection that we never invited could
be a human's outbound invitation that got accepted, or an inbound invitation the human accepted. Those spend
different budgets and the relations list cannot tell them apart. There is no query that closes this.

### c.4 What this costs

Per seat, per day: 24 invitation-list calls, 24 message-list calls, 6 relation-list calls, all against
separate per-route pools that Unipile states *"are per account, independent of the route, and do not
accumulate."* None of them is a write, none goes through the mutex, and all three are `cached_read` in
openclaw's taxonomy only if we read our own mirror instead. **They are real provider calls and they must be
budgeted**, which is the one thing openclaw gets right by giving `relation_poll` its own category and
cooldown.

---

## (d) The tuned numbers, verified and set to 80 a week

Every row below was re-verified from source on 2026-09-17, not carried over from the summary table.
Credibility: **High** = LinkedIn's own documentation. **Medium** = a vendor or operator that *enforces* the
limit and therefore eats the support cost of a restricted account. **Low** = a single practitioner, an SEO
blog, or a vendor with no exposure to the outcome.

**The asymmetry that sets every default is unchanged.** Thirty percent slower costs a slower quarter. Thirty
percent too fast costs a seat for one week to one month, and LinkedIn states plainly that it *"won't be able
to remove invitation restrictions upon request"* and *"cannot disclose any additional information regarding
the type or reason"*.

| Knob | Ship | Hard stop | Source 1 | Source 2 | Cred |
|---|---|---|---|---|---|
| **Invites per week, per seat** | **80**, true rolling 7 days, minus observed human invites, minus a reserve of 8 | 90 | HeyReach help centre: *"Each of us gets around 100 connection requests to send per week... LinkedIn resets the counter every Monday at 2 a.m. Pacific Time"* (`help.heyreach.io/en/articles/9877960`, published 2026-02-17) | lemlist help centre: *"20 invites/day is a weekly budget, not a daily one: LinkedIn caps invites at roughly 100 per rolling week"* (`help.lemlist.com/en/articles/7210709`) | Medium |
| **Invites per day, per seat** | **16 configured max, drawn each day from 13 to 16** | 20 | Unipile v1 limits: *"between 80 and 100 invitations per day, and approximately 200 per week"* (`developer.unipile.com/docs/provider-limits-and-restrictions.md`, `updatedAt` 2026-08-28). **Internally contradictory: 80 a day for seven days is 560, not 200** | HeyReach help centre, a second article: *"keep in mind that the daily action limit is 40 per account"* (`help.heyreach.io/en/articles/9932860`) | Medium |
| **Messages per day, per seat** | **25** | 30 | lemlist: *"Messages (to 1st-degree connections): 30 per day maximum"* (`help.lemlist.com/en/articles/7210709`) | Unipile v2: *"Message Sending: Between 100 and 150 per account per day"* (`developer.unipile.com/v2.0/docs/...`, `updatedAt` 2026-08-05) | Medium |
| **Profile views per day, per seat** | **30** | 50 | lemlist: *"Profile visits: 30 per day maximum"* | Unipile v1: *"~100 profiles per account per day (it's a recommendation; we don't limit your requests)"* | Medium |
| **Total actions per day, all types** | **100**, counting machine plus observed human plus withdrawals | 150 | lemlist: *"All action types combined: around 100-110 per day"* | HeyReach: *"Each of our LinkedIn accounts is allowed 200 actions per day... we freeze it until the next day"*, **contradicted by their own 40 figure above** | Medium |
| **Max pending invitations** | **alarm 250, stop sending 350** | 350 | LinkedIn (**High**): *"If you're restricted for having too many outstanding invitations - Wait for up to one month before attempting to send another invitation"*, against *"a few hours"* for a first restriction (`linkedin.com/help/linkedin/answer/a551012`) | Linked Helper 2 support: *"no more than 200 - 500 sent pending invitations"* (`support.linkedhelper.com/hc/en-us/articles/360015349559`). MeetAlfred says *"under 3,000"*. **An order of magnitude apart** | High for the risk, Low for the number |
| **Withdrawal age** | **21 days**, 5 to 10 per session, oldest first, **charged to the daily action budget** | never bulk purge | Salesflow: *"invites are withdrawn after 20 days if they haven't been accepted... Contacts with the Invitation Withdrawn status can be re-invited after 3 weeks"* (`intercom.help/salesflow/en/articles/5064943`, 2026-06-11) | LinkedIn (**High**): *"After you withdraw an invitation, you won't be able to resend an invite to the same recipient for up to three weeks"* | Medium |
| **Accept-rate floor** | **30% target. Below 25% freeze the ramp. Below 20% halve the cap. Below 15% halt.** Rolling 30 days, needs 30 invites of denominator before it can gate, **and it does not apply during ramp** | 15% | Expandi published dataset: *"13,218,869 connection requests... 13,302 active LinkedIn accounts between May 2025 and April 2026... 28.5% connection acceptance"* (`expandi.io/blog/linkedin-outreach-benchmarks-2026/`, 2026-05-19) | HeyReach: *"Ensure that your Connection Request acceptance rate is above 20%"* (`help.heyreach.io/en/articles/15128619`) | Medium |
| **Quiet hours** | **Writes only: 09:30 to 17:30 in the seat's own timezone, Mon to Fri, minus the seat's holiday calendar, with the open and close each jittered by up to 30 minutes per day.** Reads unrestricted | no writes outside | Unipile, both versions: *"during working hours"*, **never defined, no clock hours and no timezone anywhere in either document** | LinkedIn (**High confidence in the absence**): three restriction help pages checked, **no hour-of-day rule, no weekend rule, nothing** | Medium |
| **Gap between actions** | **Slots generated up front for the day** (see e.5), **90 s absolute floor**, 400 to 1500 ms jitter on every outbound call, never a constant | 90 s | Unipile v2: *"space out actions randomly with intervals of ~1 minute, distributed across multiple launches during working hours"*. **v1, the newer page, dropped this number** | Unipile outreach guide: *"distribute the invitations on working days, sending 30 to 50 invitations daily at random intervals"* and **"Store all generated slots in your database"** (`how-to-create-outreach-sequence.md`, `updatedAt` 2025-08-31) | Medium |
| **Daily quota randomisation** | **Draw the day's cap once per seat-local day from 80 to 100% of the configured max, persist it. Draw the window open offset from 0 to 45 minutes. Never resume at exactly 09:30** | n/a | Waalaxy: *"a random daily quota, ranging between 80% and 100% of your maximum limit, is set"* (`intercom.help/waalaxy/en/articles/10327318`), plus *"a 20% random variable on these delays so that the delay is never exactly the same between each action"* | Linked Helper 2: *"The gap of 10% is used by default, which means with 50 invites per 24 hours, Linked Helper will be sending from 90% till 100% of the limit"* (`support.linkedhelper.com/hc/en-us/articles/23378382591250`). We-Connect randomises the final limit *"within five actions"* | Medium |
| **Accept polling cadence** | **Relations: 4 h cooldown, offset jittered ±90 min, first page only, never a fixed hour. Invitations sent: hourly at a randomised offset. Messages: hourly with an `after` cursor** | 4 relation calls/hour | Unipile: *"we do not recommend polling every hour or at fixed times, such as 8:00 AM daily... retrieving the first page only a few times a day with randomly spaced intervals of several hours"* (v1, `updatedAt` 2026-08-28) | Unipile account lifecycle: *"Excessive, repetitive, or non-randomized requests to sensitive endpoints (such as fetching profiles or list of relations every day at same hour)... may trigger automation warnings and result in the account being disconnected"* (`updatedAt` 2026-04-16) | Medium, and this one disconnects seats |
| **Ramp, new or reactivated seat** | **W1 5/day, W2 8/day, W3 12/day, W4+ 16/day.** Each step gated on accept rate at or above 25% for the stage, zero checkpoints and zero 429s in the prior 7 days. **Any halt, or any pause longer than 5 days, resets to W1** | do not compress below 4 weeks | lemlist: *"If you pause LinkedIn invitation activity for several days, the ramp-up may reset. This is intentional"* (`help.lemlist.com/en/articles/13673146`). Expandi: *"turning the account warm-up off and on, or updating its settings, will reschedule the account's tasks and reset the progress"* | HeyReach: *"Week 1: Send 5 connection requests per day. Week 2: Increase to 10 requests per day. Weeks 3, 4, 5: Gradually raise this to 15-20"*. Aimfox is the only vendor naming a separate reactivated track: *"Always enable Warmup when connecting a new or reactivated LinkedIn account. Choose Slow (30 days) for accounts that haven't been active recently"* | Medium |
| **Checkpoint behaviour** | **Sticky halt of the seat's write lane, no automatic retry ever, page a human.** Triggers: account status not `OK`; any of Unipile's LinkedIn checkpoint types; `422 cannot_resend_yet`; 2 rate-limit errors in 1 h or 3 in 24 h; any restriction banner. **Un-halt is human-only and resumes at W1** | hard stop | LinkedIn (**High**): *"Review and disable the software or extension that automates activities. Your account will then automatically be re-enabled at the time specified on the suspension notification"*, and *"repeated suspensions may result in permanent restriction"* | PhantomBuster: *"Continuing activity after it fires adds more signals to that same pattern and risks escalating a prompt into something more serious"* (`phantombuster.com/blog/.../unusual-activity-warning-calm-playbook/`, 2026-03-17) | High and Medium agreeing |
| **Restriction recovery** | **Full stated period plus 48 h of zero writes, then resume at W1, not at prior volume** | n/a | LinkedIn (**High**): *"First restriction - Wait a few hours... Multiple restrictions in a day - Wait a few days... too many outstanding invitations - Wait for up to one month."* And on `a550555`: *"Withdrawing pending invitations will not remove the restriction"*, *"LinkedIn cannot remove or shorten the wait period"*, *"This restriction typically lasts one week"* | PhantomBuster: *"Stay fully off LinkedIn for 24-48 hours to let the pattern settle... 1-2 lightweight actions per day for the first week"* | High for periods, Medium for protocol |
| **Error cost multiplier** | **A rate-limit or provider error costs 5 against the day's bucket and pushes the next slot 120 s out.** Counted separately from real sends in the audit record | n/a | openclaw-unipile `src/rateLimit/index.ts:33-34`, `:538-542`, tests at `tests/rateLimit.test.ts:127` and `tests/edgeCases.test.ts:226` | Unipile account lifecycle, as a stated disconnection cause: *"Too many request with with reject code (invalid_attendee, insufficient_credit..) (you need to handle error code and stop/adapt sequence)"* | Medium |
| **Budget source** | **Unipile's own invitation and message history, folded into a local high-water-mark table** (section c) | n/a | printing-press `internal/cli/budget.go:51-61`: *"Counts come from synced invitation history, so they include invitations sent from the LinkedIn UI as well as from this CLI"* | Unipile OpenAPI: the endpoint is **pending-only**, which is why the high-water mark is required | Medium |

### d.1 Five numbers this file changes, and why

**Messages per day: 40 becomes 25.** Arithmetic, not caution. At 80 invites a week and the 28.5 percent
platform accept rate, a seat produces about 23 accepts a week. Two sequence messages each is 46 a week,
roughly 9 a day. **A cap of 40 can never bind on legitimate traffic; it can only ever fail to catch a bug.**
Twenty-five is 2.5x real need and it sits under lemlist's enforced 30.

**Profile views per day: 50 becomes 30.** Same reasoning. The two-call invite spends one profile fetch per
invitation, so 16 invites costs 16 fetches. Thirty is the enforced lemlist number and gives an 88 percent
margin over need.

**Total actions per day: 150 becomes 100.** The 150 was chosen to leave a human room. With the human now
*counted* rather than *guessed at* (section c), the headroom does not need to be baked into the cap.
One hundred is lemlist's figure and it is the only all-types number from an enforcing vendor that is not
self-contradictory: **HeyReach's own help centre currently publishes both 200 a day and 40 a day, in two
live articles.** When a vendor contradicts itself by 5x, neither number is evidence.

**Pending invitations: alarm 400 stop 500 becomes alarm 250 stop 350.** At 80 a week, a 72 percent
non-accept rate and a 21-day withdrawal age, **steady-state pending is about 170**. We will never approach
350 by running normally. The ceiling is therefore not a policy, it is a bug detector, and it should sit close
enough to normal to actually detect one. It is also worth noting that the vendor numbers here span 200 to
3,000 with no primary evidence behind any of them, and LinkedIn publishes nothing.

**The accept-rate floor now has an exemption.** A throwaway seat with few connections will have a poor accept
rate by construction. Applying a 20 percent halt to it would stop the pilot on day three for a reason that is
not a safety signal. **The floor does not gate a seat still in ramp**, it warns only, and it needs at least 30
invitations of denominator before it can act at all.

### d.2 Two contradictions found in the sources, which change how much weight they carry

**HeyReach contradicts itself by 5x, live, today.** `help.heyreach.io/en/articles/9877960` (published
2026-02-17) says *"Each of our LinkedIn accounts is allowed 200 actions per day"*.
`help.heyreach.io/en/articles/9932860` (marked updated within the last week as of 2026-09-17) says *"the
daily action limit is 40 per account"*. Both are HeyReach's own help centre. We cannot tell which is current.
**This is our incumbent vendor, and it means HeyReach's published numbers should carry less weight in our
governor than the prior-art file gave them.**

**Unipile walked back its own only gap number.** The v2 page (`updatedAt` 2026-08-05) is the one carrying
*"intervals of ~1 minute"* and *"a maximum of 4 calls per hour"*. The v1 page (`updatedAt` 2026-08-28, three
weeks **newer**) carries neither, replacing them with *"space out all calls rather than chaining them at
regular intervals. Use random values."* The prior-art file read this as v2 having extra detail. The dates say
something sharper: **the numeric guidance is the older guidance, and Unipile's more recent editorial choice
was to remove the numbers.** Treat both as recommendations from a vendor that states *"We don't enforce any
limits on our side."*

**And one useful proof by contrast.** LinkedIn does publish hard numbers when it wants to:
`linkedin.com/help/recruiter/answer/a497998` states *"Recruiter Lite users can view up to 2,000 unique
candidate profiles per day. The limit resets at 00:00 UTC every day."* A precise cap with a precise reset.
**The absence of any equivalent for invitations is therefore a deliberate editorial choice, not an
oversight**, which is the strongest available argument for building rolling windows: there is no published
boundary to align to.

---

## (e) The governor, as a spec

**Storage-agnostic on purpose.** The tables below are described by their key, their fields and the
operations that must be atomic. Whether they land in SQLite, Postgres or DynamoDB is the storage note's
problem. Where an operation must be atomic it says so and says why, because that is the part a storage
choice can silently break.

**One sentence of scope.** The governor answers one question: *may this seat perform this action right now?*
It does not choose who to contact, does not write copy, does not send. It owns the budget, the clock, the
lock and the halt, and it owns the audit record of every answer it gave.

### e.1 Seat states

A seat is in exactly one state. Transitions are the only way a seat changes what it can do.

| State | Writes | Reads | How it is entered | How it is left |
|---|---|---|---|---|
| `provisioning` | no | no | seat created | Unipile account status reaches `OK` and a first successful read |
| `ramping` | **yes, at the ramp stage's cap** | yes | from `provisioning`, or from any `halted` release, or after a pause longer than 5 days | ramp stage 4 completed with its gates met, to `active` |
| `active` | yes, at the full cap | yes | ramp completed | any halt trigger, an operator pause, or a dormancy timeout |
| `paused` | no | **yes** | an operator pauses the seat, or a kill switch is set for it | an operator resumes. **More than 5 days paused means it resumes into `ramping` at stage 1** |
| `halted` | **no** | **yes** | **any halt trigger.** Sticky | **a named human only**, recorded with who, when and why. **Always resumes into `ramping` at stage 1** |
| `retired` | no | no | operator retires the seat | never |

**Reads continue in `paused` and `halted` on purpose.** If the picture goes stale the moment a seat is
stopped, we lose the accept and human-activity data exactly when we most need to know what happened.
Reconciliation is not outreach.

**Halt triggers, the closed list.** Any one of these flips the seat to `halted` immediately, mid-batch, and
pages a human.

1. Unipile account status webhook reports anything other than `OK`, `CONNECTING`, `CREATION_SUCCESS`,
   `RECONNECTED` or `SYNC_SUCCESS`. The status vocabulary is Unipile's own
   (`developer.unipile.com/docs/account-lifecycle.md`, `updatedAt` 2026-04-16): `OK`, `ERROR`, `STOPPED`,
   `CREDENTIALS`, `CONNECTING`, `DELETED`, `CREATION_SUCCESS`, `RECONNECTED`, `SYNC_SUCCESS`.
2. Any LinkedIn checkpoint. Unipile documents the types as `2FA`, `OTP`, `IN_APP_VALIDATION`, `CAPTCHA`,
   `PHONE_REGISTER`.
3. A `422 cannot_resend_yet`, which Unipile names as the specific invitation-limit error.
4. Two rate-limit errors within one hour, or three within 24 hours, on the same seat.
5. Any response that classifies as `account_restricted`.
6. The accept rate falling below 15 percent on a seat that is `active` and past its denominator threshold.
7. A reconciliation showing the seat's rolling 7-day invitation count above the hard stop, meaning the
   machine and the human together already overshot.

**Nothing on that list ever retries.** This is the cheapest rule in the file and the two strongest sources
agree on it: LinkedIn instructs you to *"disable the software"* and warns that *"repeated suspensions may
result in permanent restriction"*, and PhantomBuster states that resuming *"typically recreates the same
pattern that caused it."*

### e.2 The tables

**`seat`**, keyed `seat_id`.

```
seat_id, unipile_account_id, owner, label
state                     -- the enum above
timezone                  -- IANA, e.g. "America/New_York". Never a UTC offset
holiday_calendar_id
ramp_stage                -- 1..4, meaningless unless state = 'ramping'
ramp_stage_started_on     -- seat-local date
last_write_at             -- for dormancy detection
halted_at, halted_reason, halted_detail
released_by, released_at, release_note   -- who un-halted it, and why
```

**`caps`**, keyed `(seat_id, action_type)`. Action types: `invite`, `message`, `profile_view`, `withdraw`,
`poll_relations`, `poll_invites`, `poll_messages`.

```
day_max, week_max         -- the configured maxima. week_max null for most
randomisation_floor_pct   -- 80
hard_stop_day, hard_stop_week
```

**`action_event`**, the append-only spine. **This is the only place a count comes from.**

```
event_id
seat_id, action_type
occurred_at               -- UTC instant. THE window is computed off this
source                    -- 'machine' | 'human' | 'penalty'
cost                      -- 1 normally, 5 for a penalty
outcome                   -- 'reserved' | 'sent' | 'indeterminate' | 'failed'
our_action_id             -- null for source='human'
external_id               -- Unipile's invitation id or message_id, once known
target_provider_id
```

Rolling windows are `SUM(cost) WHERE seat_id = ? AND action_type = ? AND occurred_at > now - interval AND
outcome IN ('reserved','sent','indeterminate')`. **`failed` does not count. `indeterminate` does.** No day
buckets anywhere.

**`observed_invitation`**, the high-water mark from section c.2. Never deleted.

**`day_plan`**, keyed `(seat_id, local_date)`. **The randomised cap and the slots, drawn once and persisted.**

```
local_date                -- the seat's own calendar date
drawn_cap                 -- the day's invitation cap, drawn from [floor, day_max]
window_open, window_close  -- local times, each jittered off the configured 09:30/17:30
drawn_at
slots                     -- an ordered list of local timestamps, one per unit of drawn_cap
```

**`slot`**, keyed `(seat_id, local_date, slot_index)`, or a column on `day_plan` if the store prefers.

```
slot_at, consumed_by_event_id, consumed_at, state  -- 'open' | 'consumed' | 'expired'
```

**`seat_lock`**, keyed `seat_id`. One row.

```
holder_id, fence_token    -- monotonic, incremented on every acquisition
acquired_at, expires_at   -- a LEASE, not a lock. Expiry is what survives a crash
```

**`kill_switch`**, keyed `scope` where scope is `'global'` or a `seat_id`.

```
engaged, engaged_by, engaged_at, reason
```

**`decision`**, the audit record. One row for every call to the decision function, allowed or not.

```
decision_id, at, seat_id, action_type, our_action_id
verdict                   -- 'allow' | 'defer' | 'halt'
reason                    -- a code from the closed list in e.7. Null only when verdict='allow'
next_eligible_at          -- set on 'defer', null otherwise
snapshot                  -- the window counts the decision was made on
```

### e.3 The decision function

Two entry points over one body.

- **`peek(seat, action_type, at)`** is read-only and takes no lock. For planning, dashboards and dry runs.
- **`reserve(seat, action_type, our_action_id, at)`** must hold the seat lease and, on `allow`, writes the
  `reserved` `action_event` **inside the same transaction as the checks**. Nothing else may reserve.

```
function decide(seat, action_type, at, mode):

    # ---- Group 1: final. Nothing below can rescue these. ----
    if kill_switch('global').engaged:      return HALT('govern:kill_switch_global')
    if kill_switch(seat.id).engaged:       return HALT('govern:kill_switch_seat')
    if seat.state == 'halted':             return HALT('govern:seat_halted')
    if seat.state in ('retired','provisioning'):
                                           return HALT('govern:seat_not_live')
    if seat.state == 'paused':             return DEFER(None, 'govern:seat_paused')

    if action_type is a read:              return ALLOW   # after the cooldown check in group 5 only

    # ---- Group 2: the clock. Cheap, and it sets the next-eligible time. ----
    local = at in seat.timezone            # IANA, never an offset
    plan  = day_plan_for(seat, local.date) # drawn once; see e.4
    if local.date in holidays(seat):       return DEFER(next_open(seat, local), 'govern:holiday')
    if local.weekday not in seat.active_days:
                                           return DEFER(next_open(seat, local), 'govern:not_a_send_day')
    if local.time < plan.window_open or local.time >= plan.window_close:
                                           return DEFER(next_open(seat, local), 'govern:outside_business_hours')

    # ---- Group 3: the budget. Rolling, event-sourced, human included. ----
    wk_used   = rolling(seat, action_type, 7 days, at)      # machine + human + penalty
    wk_ceil   = caps.week_max - human_reserve
    if wk_used + cost > wk_ceil:
        return DEFER(when_oldest_ages_out(seat, action_type, at), 'govern:week_budget_spent')

    day_used  = rolling(seat, action_type, 24 hours, at)
    day_cap   = plan.drawn_cap  if seat.state == 'active'
                else ramp_cap(seat.ramp_stage)              # the ramp cap wins while ramping
    if day_used + cost > day_cap:
        return DEFER(plan_next_day_open(seat), 'govern:day_cap_spent')

    total_used = rolling_all_types(seat, 24 hours, at)
    if total_used + cost > caps.total_day:
        return DEFER(plan_next_day_open(seat), 'govern:total_actions_cap')

    # ---- Group 4: health. Invitations only. ----
    if action_type == 'invite':
        if pending_count(seat) >= PENDING_STOP:
            return DEFER(None, 'govern:pending_invites_ceiling')
        rate = accept_rate_30d(seat)
        if rate.denominator >= 30 and seat.state == 'active':
            if rate.value < 0.15:  return HALT ('govern:accept_rate_floor')
            if rate.value < 0.20:  day_cap = floor(day_cap / 2)   # re-check group 3
            if rate.value < 0.25:  flag('govern:cap_held_low_accept')   # blocks the ramp, not the send

    # ---- Group 5: rhythm. The last gate, because it is the one that moves. ----
    if action_type is a poll:
        left = cooldown_remaining(seat, action_type, at)
        if left > 0: return DEFER(at + left, 'govern:poll_cooldown')

    since_last = at - last_write_at(seat)                   # ANY write, not per type
    if since_last < MIN_GAP_SECONDS:                        # 90 s, absolute
        return DEFER(last_write_at(seat) + MIN_GAP, 'govern:min_gap')

    if action_type == 'invite':
        slot = next_open_slot(plan, at)
        if slot is None:      return DEFER(plan_next_day_open(seat), 'govern:no_slots_left')
        if slot.slot_at > at: return DEFER(slot.slot_at, 'govern:no_slot_yet')

    # ---- Group 6: the lease. Only in reserve mode. ----
    if mode == 'reserve':
        if not holding_lease(seat):  return DEFER(at + 5s, 'govern:seat_locked')
        atomically:
            re-evaluate groups 3, 4 and 5    # the lease may have been held for a while
            write action_event(outcome='reserved', cost=cost)
            mark slot consumed
        sleep(uniform(400ms, 1500ms))        # per-call jitter, outside the transaction

    return ALLOW
```

**Why the order is that order.** Group 1 is final and free. Group 2 sets a next-eligible time that is a real
calendar instant, which is what makes `defer` useful to a scheduler instead of a shrug. Group 3 is the
expensive query and it goes after the cheap gates. Group 5 is last because it is the only group whose answer
changes second by second, so evaluating it early would just be re-evaluated inside the transaction anyway.

**The re-evaluation inside the transaction is not paranoia.** The lease can be held for minutes. openclaw
does the same thing after a spacing sleep (`src/rateLimit/index.ts:486-492`, comment: *"the sleep may have
crossed a working-hours boundary"*) and it is the difference between a governor and a decorative one.

### e.4 Randomisation of both caps and gaps

**The day's cap, drawn once.** On the first decision of each seat-local day, insert a `day_plan` row if
absent:

```
pct       = uniform_int(80, 100)            # the band itself, per day
drawn_cap = max(1, floor(day_max * pct / 100))
open      = 09:30 + uniform_int(0, 45) minutes
close     = 17:30 - uniform_int(0, 30) minutes
```

Persisted, so a restart at 11:00 does not redraw a fresh cap and double the day. **This is the single most
important atomicity requirement in the spec after the reserve**, and it is an insert-if-absent, not a read
then write.

Waalaxy publishes exactly the 80 to 100 band, Linked Helper uses 10 percent, We-Connect randomises within
five actions. InstaPy, nine years older and the only open implementation, goes one level further: its
`stochastic_flow` redraws **the percentage band itself** each cycle, `percent = random.randint(70, 85)`, then
`cap = random.randint(int((value+1)*percent/100), value)`. **Drawing the band per day, as above, is the same
idea at lower cost.** InstaPy is GPL-3.0, so this is a design borrowed, not code.

**The day's slots, drawn once.** Given `drawn_cap = N` and the open window:

```
draw N uniform instants in [open, close]
sort them
sweep forward: if slot[i] - slot[i-1] < MIN_GAP, push slot[i] to slot[i-1] + MIN_GAP
drop any slot pushed past close    # the cap is a ceiling, not a target
persist
```

This is Unipile's own prescribed architecture, stated as an instruction: *"Store all generated slots in your
database"*. It produces natural clustering, a first slot that is never exactly at the hour, and a schedule
that **survives a crash without redrawing**, which is the property section (f) needs. It is strictly better
than drawing a gap at send time, because a per-send gap draw cannot guarantee the day finishes and cannot be
inspected before the day starts.

**The resume offset falls out for free.** The first slot is a uniform draw inside a window whose own opening
was jittered, so the seat never resumes at a round time. That is `sleepyhead` without needing `sleepyhead`.

**Per-call jitter stays.** 400 to 1500 ms before every outbound HTTP call, applied outside the transaction.
It is sub-second noise on the wire, orthogonal to the slots, and it costs nothing.

**What must never be randomised: the hard stops.** The drawn cap varies. The hard stop does not.

### e.5 Seat-local business hours and holidays

**The timezone is the seat's, stored as an IANA name, never as an offset.** An offset is wrong twice a year.
Every clock decision, every window boundary and the day boundary itself resolve through that zone.

**The day boundary is the seat's local midnight, not UTC.** This is the openclaw bug from section b.1 fixed:
a UTC reset lands at 17:00 for a Pacific seat, inside its own send window, which lets a full fresh quota fire
in the last hour of the working day. Rolling 24-hour and 7-day windows are computed off UTC instants, which
is correct and timezone-free; only the *plan* (the drawn cap, the slots, the window) is keyed by local date.

**The next-open calculation walks minutes, it does not do arithmetic.** openclaw's reasoning at
`src/rateLimit/pacing.ts:176-179` is right: weekday filters, holidays and overnight windows make the closed
form ugly and wrong. Step one minute at a time to an eight-day horizon over a pure predicate, and return
null if nothing opens, which means the configuration is broken and should raise rather than silently stall.

**Holidays are a per-seat list of local dates, and no prior art has them.** Two humans in different places
share this system. A seat sending invitations on its owner's public holiday is a small tell and a free one to
remove. Start with a hand-maintained list per seat; it is a dozen dates a year.

**Dormancy is the mirror of holidays and it is a real risk, not a theoretical one.** The one public operator
comment on it: *"one account go quiet for 3 weeks during a holiday push and immediately catch a restriction
when we resumed sends."* lemlist and Expandi both reset their ramp on a pause, deliberately. **So: more than
5 consecutive days with no writes on a seat moves it from `active` to `ramping` at stage 1.** The check runs
at plan-draw time, once a day, off `seat.last_write_at`.

### e.6 The lock, the errors, the kill switch

**The lock is a lease, not a mutex.** openclaw's `AsyncMutex` is 13 lines and is in-process only
(`src/rateLimit/mutex.ts`), which is correct for a plugin and unusable for anything with two workers. Ours:

```
acquire(seat_id, holder_id, ttl):
    atomically: if no row, or row.expires_at <= now:
        fence_token += 1
        set holder_id, acquired_at = now, expires_at = now + ttl
        return fence_token
    return null
```

**One write in flight per seat, ever. Reads never take it.** The reasoning is openclaw's, stated in their own
comment at `src/rateLimit/categories.ts:21-24`: *"concurrent calls from a single account are the primary
bot-detection signal"* for writes, and reads are not. The TTL is what survives a crash: a worker that dies
holding the lease loses it when the lease expires, and the fence token means a revived worker's late write
is rejected rather than applied. **The fence token is the part that makes the lease safe**, and it is the
part a naive `expires_at` implementation leaves out.

**Cost accounting for errors.** A response that classifies as a rate or provider penalty (HTTP 429, 500, 502,
503, or Unipile's `errors/too_many_requests`, `errors/limit_exceeded`, `errors/provider_error`) writes an
`action_event` with `source='penalty'`, `cost=5`, `outcome='failed'`, and pushes the seat's `last_write_at`
120 seconds into the future so the minimum-gap check absorbs it. **Penalty rows count against the cap and
are visibly separate from real sends in the audit record**, which is openclaw's split of `calls` from
`penalty` and is the difference between "we sent 14 today" and "we sent 9 and were punished five times".

Outcomes, and what each does to the budget:

| Outcome | Counts against budget | May retry | Why |
|---|---|---|---|
| `sent` | yes, cost 1 | n/a | it happened |
| `indeterminate` | **yes, cost 1** | **only after verifying against `/users/invite/sent` or the chat** | a 504 or `errors/request_timeout` on a write may have landed. Charging it is conservative; retrying blind double-sends |
| `failed`, ordinary | **no** | yes, subject to every gate again | it did not happen |
| `failed`, penalty | **yes, cost 5** | **no for that seat until the gap clears** | the punishment is the point |
| `reserved`, orphaned past its TTL | yes until swept, then reconciled against Unipile | after reconciliation only | the worker died between reserve and call |

**The kill switch has two scopes and both are checked first.** Global stops writes on every seat.
Per-seat stops one. Both leave reads running, both record who set them and why, and **neither is reachable
from application code**: a kill switch that the engine can clear is not a kill switch. It is flipped by a
human through an operator command that writes the row, and read fresh on every decision, never cached.

**Un-halting is the same shape and is deliberately annoying.** A named human, a recorded reason, and the
seat comes back at ramp stage 1. The evidence for that last clause is lemlist stating the reset is
*"intentional"*, Expandi doing the same, and the practitioner who caught a restriction resuming after three
weeks quiet.

### e.7 The audit record, and the ledger law

`tools/CLAUDE.md`: *"Every station in every tool accounts for its rows: `arrived = passed + stopped`. Every
stop carries a code from the closed per-stage list in that tool's `reasons.py`."* The governor is a station.
Every action arrives at it, and every action leaves it passed or stopped with a closed reason.

**The one wrinkle, and its resolution.** The ledger has two terminal buckets and the governor has three
verdicts. `defer` is neither passed nor stopped, which would break `balance()` at
`tools/ingest/ledger.py:137-155`. The resolution is the one the ingest pipeline already uses for
suppressions: **a deferred action is *stopped for this run*, with its own reason code and its
`next_eligible_at` in the `detail` field, and it re-arrives in a later run.** Nothing special is needed, the
law holds exactly, and the run report shows every deferral with its id and its reason rather than a tally.

**The closed stop vocabulary for stage `govern`:**

```
govern:kill_switch_global      govern:kill_switch_seat        govern:seat_halted
govern:seat_not_live           govern:seat_paused             govern:holiday
govern:not_a_send_day          govern:outside_business_hours  govern:week_budget_spent
govern:day_cap_spent           govern:total_actions_cap       govern:pending_invites_ceiling
govern:accept_rate_floor       govern:poll_cooldown           govern:min_gap
govern:no_slot_yet             govern:no_slots_left           govern:seat_locked
govern:human_reserve_exhausted govern:checkpoint_cooldown     govern:ramp_cap_spent
```

**And the closed flag vocabulary** (informational, never changes a row's fate, so never enters `balance()`):

```
govern:cap_held_low_accept     govern:near_day_limit          govern:near_week_limit
govern:human_activity_observed govern:penalty_charged         govern:slot_pushed_by_min_gap
```

A new way to defer means adding the code first. An unknown code raises `LedgerError`. That is already how
`tools/ingest/reasons.py` works and the governor should reuse `tools/ingest/ledger.py` directly, as
`tools/finder` already does.

**The `decision` table is the durable half of the same record.** The run report is per run; the decision rows
are the timeline. Both exist because the question "why did this seat send only 9 yesterday" needs the
timeline, and the question "did this run balance" needs the report.

### e.8 What must be atomic, and what breaks if it is not

| Operation | Atomic unit | What breaks otherwise |
|---|---|---|
| **Reserve** | Re-check groups 3 to 5 **and** insert the `reserved` `action_event` **and** consume the slot, in one transaction | Two workers both read "15 used of 16" and both send. This is the failure the whole component exists to prevent. YALC's conditional `UPDATE ... WHERE tokens_remaining >= count` returning zero-rows-changed (`src/lib/rate-limiter/index.ts:91-102`) is the minimal correct shape |
| **Draw the day plan** | Insert-if-absent on `(seat_id, local_date)`, unique constraint enforced by the store | Two workers each draw a cap at 09:30 and the seat gets two plans and roughly double the day |
| **Acquire the lease** | Compare-and-set on `expires_at <= now`, incrementing `fence_token` in the same operation | Two holders. The fence token is what makes a stale holder's write rejectable rather than silently applied |
| **Halt the seat** | Compare-and-set on `state`, and it must be **idempotent**: halting an already-halted seat preserves the *first* reason | The second trigger overwrites the first and the human debugs the symptom instead of the cause |
| **Resolve an outcome** | Single-row update keyed on `event_id`, `reserved` to one of `sent` / `indeterminate` / `failed` | A retry writes a second event and the same send is counted twice |
| **Fold the invitation poll** | Upsert on `(seat_id, invited_user_id)`, never delete | The high-water mark stops being a high-water mark and section c.2 collapses back into budget.go's bug |
| **Read the kill switch** | Consistent read, **never cached** | A stop that does not stop. If the store is eventually consistent, read the switch from a strongly consistent path or do not use that store for this row |

**One non-requirement, stated so nobody over-builds it.** The rolling-window *sums* need not be atomic with
anything. They are read inside the reserve transaction and that is sufficient. Materialised counters are a
performance optimisation, and at five seats and a hundred actions a day **they are not needed** and would
introduce a second source of truth, which is the specific mistake YALC made by running a token bucket and a
row count that can disagree.

### e.9 The invariants

These are the statements that must be true after every operation. They are what the tests in section (f)
prove, and any change to the governor that breaks one of them is a bug regardless of what it was trying to
do.

1. **No overshoot.** For every seat, action type and instant, the sum of `cost` over `action_event` rows with
   `outcome IN ('reserved','sent','indeterminate')` in the trailing 7 days never exceeds `week_max`, and in
   the trailing 24 hours never exceeds the day's `drawn_cap`. **Including rows with `source='human'` and
   `source='penalty'`.**
2. **Every decision is recorded.** `count(decision rows) == count(calls to decide())`. There is no path
   through the function that returns without writing one.
3. **The ledger balances.** For every run, at the `govern` stage, `arrived == passed + stopped`, and every
   stop carries a code from the closed list in e.7.
4. **A defer always names a time or names why it cannot.** `verdict='defer'` implies `next_eligible_at` is
   set, **or** the reason is one of the three where no time is knowable: `govern:seat_paused`,
   `govern:pending_invites_ceiling`, `govern:human_reserve_exhausted`.
5. **Halt is sticky and first-reason-wins.** Once `state='halted'`, no code path other than an operator
   release changes it, and `halted_reason` records the **first** trigger.
6. **One write in flight per seat.** At no instant do two `action_event` rows for the same seat have
   `outcome='reserved'` with non-expired leases.
7. **Reserved rows do not leak.** Every `reserved` row reaches a terminal outcome or is swept by the
   orphan reconciler within one lease TTL plus one poll interval.
8. **The day plan is drawn at most once per seat-local day.** `count(day_plan WHERE seat_id=? AND
   local_date=?) <= 1`, enforced by a unique constraint and not by application code.
9. **Slots are consumed at most once.** A slot's `consumed_by_event_id` is set exactly once and never
   cleared.
10. **Reads never take the lease and writes always do.** A read path that acquires the lease is a bug; a
    write path that does not is a worse one.
11. **`observed_invitation` only grows.** No delete, and `first_seen_at` is never updated after insert.
12. **The kill switch short-circuits everything.** When engaged, `decide()` returns before touching the
    clock, the budget or the store, and it is read fresh.

---

## (f) Failure modes, and the test that proves each

Each row names the failure, the property that must hold, and a test that fails today if the property is not
implemented. The openclaw test file it corresponds to is named where one exists, because those are twelve
tests somebody has already written down and we should not be inventing them again.

### f.1 Runaway loop

**The failure.** A bug in the caller, a retried queue message or a `while True` with a swallowed exception
calls the send path thousands of times in a minute.

**The property.** The governor is the only thing that can spend budget, and it spends it **transactionally
against a durable count**, so the number of sends is bounded by the cap no matter how many times it is
called. The caller's loop rate is irrelevant. After the cap, every call returns `defer` with the same
`next_eligible_at`, and the decision rows make the runaway visible.

**The test.** Call `reserve()` 10,000 times in a tight loop against a seat with `drawn_cap = 16`. Assert:
exactly 16 `action_event` rows with `outcome='reserved'`; exactly 10,000 `decision` rows; 9,984 of them with
verdict `defer`; the last 9,984 all carrying `govern:day_cap_spent` or `govern:no_slots_left`; and **the
elapsed wall time is not what bounded it**, proved by running with the clock frozen.

**Second test, the one that catches the real bug.** Do the same with the store swapped for one that is
slow. Assert the count is still 16. A governor that bounds by rate rather than by count passes the first
test and fails this one.

### f.2 Retry storm after a webhook outage

**The failure.** Unipile's webhooks go quiet for six hours. When they resume, a backlog arrives at once, or
our own reconciler wakes up and tries to catch up on six hours of missed work in one batch.

**The property.** **Inbound events never spend outbound budget.** Processing a `relation.new` or a
`message.new` changes enrollment state; it does not send anything. Any send the state change implies goes
through the governor and hits the same caps as everything else. A six-hour backlog therefore drains over
days at the seat's pace, and the only thing that spikes is our own database.

**The second property.** The reconciler's own polls are budgeted and cooldown-gated like any other action
(`govern:poll_cooldown`). Catching up does not mean 24 relation calls in a minute.

**The test.** Inject 400 `relation.new` events for one seat in one second. Assert: zero writes leave in that
second; the seat's slot consumption over the following day is exactly its `drawn_cap` and no more; and
`poll_relations` events in any rolling hour never exceed 4. Then inject the same 400 events **twice** and
assert the enrollment state and the send count are identical, proving the event path is idempotent on
`event.id`.

**The third test, for the opposite failure.** Drop every webhook for 24 hours, then assert the polling
reconciler alone recovers the correct accept state. YALC does exactly this and it is why it does not use
`relation.new` at all; the polls are the floor, the webhook is the speedup.

### f.3 Clock and timezone mistakes

**The failures, all four of which exist in the prior art.** A day boundary in UTC while the window is in
local time (openclaw). A boundary in the *server's* local time (YALC's `getNextMidnight`). A "rolling" window
that is really day-bucketed and therefore 7 to 8 days wide depending on the hour (openclaw's
`sumCategoryAcrossDates`). A stored UTC offset instead of an IANA name, which is wrong for half the year.

**The properties.**
- Rolling windows are computed from UTC instants and are exactly 24 hours and exactly 7 days wide.
- The day plan is keyed by the seat's **local** date, resolved through an IANA zone.
- A DST transition does not create a day with two plans or a day with none.
- An invalid or missing timezone **raises at seat creation**, it does not fall back to host time. openclaw
  falls back with a warning (`src/rateLimit/pacing.ts:102-108`), which is right for a plugin and wrong for a
  governor: a silent fallback to the server's zone is how a seat ends up sending at 03:00 its owner's time.

**The tests.**
- Freeze the clock at 23:59 and 00:01 UTC on the same seat-local day and assert the 7-day rolling sum is
  **identical**. This is the test openclaw fails.
- For a seat in `America/Los_Angeles`, place 16 sends and then advance to 17:01 Pacific. Assert the daily
  count is still 16 and the next verdict is `govern:day_cap_spent`. This is the specific openclaw bug.
- **Spring forward**: a seat in `America/New_York` on the second Sunday in March. Assert exactly one
  `day_plan` row for that local date and that `window_open` and `window_close` are valid local times.
- **Fall back**: the first Sunday in November, where 01:30 local occurs twice. Assert a slot at 01:30 is
  consumed once, not twice. (The window starts at 09:30 so this cannot bite in production, but the helper is
  shared and the test costs nothing.)
- Create a seat with timezone `"UTC+2"` and assert it raises. Create one with `"Europe/Paris"` and assert it
  does not.

### f.4 Two workers on one seat

**The failure.** A cron overlaps its previous run, or a deploy leaves two instances live. Both read
"14 of 16 used" and both send.

**The properties.** The lease grants at most one holder. The reserve re-checks and writes in one transaction.
The fence token means a worker that lost its lease cannot apply a late write.

**The tests.**
- Two threads call `reserve()` concurrently 100 times each against a seat with `drawn_cap = 16`. Assert
  exactly 16 reserved rows. Run it 50 times to catch the race that passes once.
- Worker A acquires the lease with TTL 1 s. Sleep 2 s. Worker B acquires. Worker A then attempts a write with
  its old fence token. **Assert the write is rejected**, not applied. This is the test that separates a lease
  from a lock, and no prior-art source has it.
- Assert that two concurrent **reads** (`profile_view`, any poll) do overlap, mirroring
  `tests/edgeCases.test.ts:69`. Serialising reads is not safety, it is a throughput bug.

### f.5 Restart mid-action

**The failure.** The process dies after `reserve()` wrote the row and after the HTTP request left, but before
the response came back. The invitation may or may not have been sent.

**The properties.** The budget was already spent at reserve time, so the count is never low. The row sits at
`outcome='reserved'`, which **counts against the budget**, so the conservative side is the default. The
orphan sweeper resolves it against Unipile rather than guessing, and **nothing retries until it is
resolved**.

This is the failure the one instrumented public run died on, in the operator's own words: *"the sender wrote
'sent' to the row only after the message went out... crash in between and the message is delivered but the
row still says pending, so it sends again next run. I watched it double-message someone."*

**The tests.**
- Kill the process between `reserve()` and the call. Restart. Assert the budget count is unchanged
  (the reserved row still counts) and that the sweeper marks the row `indeterminate` rather than deleting it.
- Assert the sweeper resolves an orphan by looking the target up in `observed_invitation` (for an invite) or
  in `/api/v1/chats/{chat_id}/messages` (for a message), **and that it waits before verifying**, because
  openclaw's own note says *"Cached reads lag ~30 to 60 s behind LinkedIn"*.
- Simulate a 504 on a write. Assert `outcome='indeterminate'`, that it counts cost 1 against the budget, and
  that a retry attempt for the same `our_action_id` is refused until the row is resolved. Mirrors
  `tests/errorCode.test.ts:104` and `tests/rateLimit.test.ts:142`.
- Simulate a 504 on a **read**. Assert it is an ordinary failure, not indeterminate, and costs 0. Mirrors
  `tests/edgeCases.test.ts:311`. Over-applying the indeterminate rule stalls the queue.

### f.6 A human sends 30 invites by hand the same morning

**The failure, and it is the one most likely to actually happen.** Luka opens LinkedIn on a Monday, works a
conference list, and sends 30 invitations by hand before 10:00. The machine's weekly ceiling for that seat is
already 38 percent spent and the machine does not know.

**The properties.**
- The machine's allowance is `week_max - human_observed - human_reserve`, recomputed on every decision from
  `action_event` rows, not from a cached number.
- **The blind window is bounded and declared.** With the invitation list polled hourly, the machine can be
  wrong for at most one hour plus Unipile's own sync lag.
- Within that hour the machine can send at most `ceil(drawn_cap * 1 hour / window length)`, which at 16 a day
  over 8 hours is **2**. So the worst case is a seat at 32 invitations in a morning against an 80 weekly
  ceiling, not a seat at 60.
- Once observed, the machine defers for the rest of the week with `govern:week_budget_spent` and a
  `next_eligible_at` computed from when the oldest event ages out.
- `human_reserve` (8 of the 80) is what absorbs the residual, and it is a named config value, not a fudge.

**The tests.**
- Seed 30 `action_event` rows with `source='human'` and `occurred_at` this morning. Assert the next 50
  `reserve()` calls all return `defer` with `govern:week_budget_spent`, and that `next_eligible_at` equals
  the instant the oldest of the 30 leaves the 7-day window.
- Simulate the hourly poll returning 30 pending invitations we cannot join to any of our own sends. Assert 30
  `source='human'` rows are written, that re-running the same poll writes **zero** more (upsert on
  `(seat_id, invited_user_id)`), and that a second poll where 5 of the 30 have vanished **does not reduce the
  count** but does set `resolution` on those 5. This is the high-water-mark property and it is the one that
  fixes budget.go.
- Assert the bounded-blind-window claim directly: with the poll stubbed to lag one hour, assert the machine's
  additional sends in that hour are at most 2.
- Assert the same accounting works for messages: seed a `/api/v1/messages` response with `is_sender` true on
  rows whose `message_id` we never sent, and assert they land as `source='human'` `message` events.

### f.7 The daily quota resuming after a crash

**The failure.** The worker dies at 11:00 having used 9 of 16. It restarts at 11:05. If it redraws the day's
plan it gets a fresh 16 and the seat ends the day at 25.

**The properties.** The day plan is **drawn once per seat-local day and persisted**, and the draw is an
insert-if-absent enforced by a unique constraint, not a read-then-write in application code. The used count
comes from `action_event` rows, which survived. The remaining slots are the ones not yet marked consumed.

**The tests.**
- Draw a plan, consume 9 slots, destroy all in-memory state, restart. Assert `drawn_cap` is the same number,
  `window_open` is the same instant, exactly 7 slots remain open, and the rolling 24-hour count reads 9.
- Two processes start simultaneously at 09:30 on a seat with no plan. Assert exactly one `day_plan` row
  exists afterwards and both processes agree on its `drawn_cap`.
- Restart at 17:35, after the window has closed. Assert no plan is drawn for tomorrow early, and that the
  verdict is `govern:outside_business_hours` with `next_eligible_at` at tomorrow's jittered open.

### f.8 Four more that are cheap to test and expensive to discover

| Failure | Property | Test |
|---|---|---|
| **A penalty is not charged** | A 429 costs 5 against the day and pushes the gap 120 s | Return a 429. Assert one `source='penalty'` `cost=5` row, that the day's remaining headroom drops by 5, that the next verdict is `govern:min_gap` with `next_eligible_at` about 120 s out, and that the audit record shows real sends and penalties separately. Mirrors `tests/rateLimit.test.ts:127` and `tests/edgeCases.test.ts:244` |
| **A halt is not sticky, or loses the first reason** | `halted` is terminal until an operator release, and `halted_reason` keeps the **first** trigger | Trigger a checkpoint, then trigger a 422. Assert the state changed once, the reason is the checkpoint, and every subsequent `decide()` returns `halt` before evaluating the clock or the budget. Then release it and assert the seat comes back as `ramping` stage 1, **not** `active` |
| **The blocklist fails open** | A store error on the reply/blocklist check **stops the send** | Make the blocklist query raise. Assert the verdict is a stop, not an allow. YALC returns `false` here (`src/lib/campaign/blocklist.ts:104-111`) and messages someone who already replied |
| **Withdrawals are not budgeted** | A withdrawal is an action and spends the total-actions budget | Queue 40 withdrawals on a seat with 95 of 100 total actions used. Assert 5 proceed and 35 defer with `govern:total_actions_cap`. **No prior-art source does this**, and a withdrawal sweep is exactly the kind of bulk operation that looks like a spike |

### f.9 The one test that is not a unit test

**A frozen-clock, whole-week simulation.** Drive a seat through seven simulated days with a scripted mix of
machine sends, human invitations arriving at the hourly poll, two 429s, one weekend, one holiday, a crash on
day 3 and a restart, and a checkpoint on day 6.

Assert at the end: the 7-day rolling invitation count never exceeded 80 at any instant during the run; the
ledger balanced on every simulated run; every decision has a row; the seat is `halted` with the checkpoint as
its reason; and replaying the whole script against a fresh store produces **byte-identical** decisions when
the random seed is fixed.

That last clause is the valuable one. **A governor whose behaviour is not reproducible under a fixed seed
cannot be debugged after an incident**, and every randomisation in section e.4 must therefore draw from a
seeded generator that is recorded in the `day_plan` row.

---

## (g) Open questions

1. **The accept-detection lag has still never been measured by anyone, and it is now ours to measure.**
   Unipile states *"the webhook event may be triggered up to 8 hours after the connection is accepted"*
   (`detecting-accepted-invitations.md`, `updatedAt` 2026-03-31, read 2026-09-17) and publishes no p50.
   **First thing to instrument on the throwaway seat**, because the accept-rate floor, the withdrawal age
   and the pending ceiling all read off a number whose latency we do not know.
2. **Is the weekly window rolling or does it reset Monday 02:00 Pacific?** Still unresolved, and now sharper:
   **the two vendors who enforce disagree with each other.** HeyReach's help centre says the reset is fixed
   (*"LinkedIn resets the counter every Monday at 2 a.m. Pacific Time"*), lemlist's says rolling (*"roughly
   100 per rolling week"*), and LinkedIn says nothing. Rolling is safe under both readings, which is what the
   spec builds, but if it is in fact a Monday reset we are leaving roughly a day of throughput on the table
   every week. Measurable on our own data once we have twelve weeks of it.
3. **Which HeyReach number is real, 200 actions a day or 40?** Both are live in their own help centre today.
   This matters beyond archaeology: our incumbent's published guidance is the benchmark our own numbers get
   compared against internally, and right now it is not a benchmark. Worth one support email.
4. **What is the real cost of an invitation that is accepted inside the poll hour?** Section c.3 argues the
   residual undercount is small and reserves 8 of 80 for it. That reserve is a guess. Once the throwaway seat
   has four weeks of data, compare our high-water-mark count against a full manual audit of the LinkedIn UI's
   own sent-invitations view and size the real gap.
5. **Does the profile fetch have to happen at all?** Unipile's outreach guide says to resolve the public
   identifier to the `ACoAAA...` provider id *"shortly before dispatch, throughout the day"* because the
   fetch is itself a metered, visible action. If a provider id can be cached from the finder stage and stays
   valid, the invite becomes a one-call action and the profile-view budget stops being a constraint at all.
   **Not tested. Worth testing early**, because it halves the seat's action footprint.
6. **Is there any pagination cursor on `/api/v1/users/invite/sent`?** The OpenAPI document shows only `limit`
   (1 to 250) and `account_id`. At a steady-state pending count near 170 we are fine; at 250 we would be
   blind to the overflow and would not know it. **Not documented.** Check the actual response for a `cursor`
   field on the first real call.
7. **Should the two daily-driver seats run a narrower window than the throwaway?** The throwaway can send
   09:30 to 17:30 with nobody noticing. Luka's and Mahan's accounts are also being used by Luka and Mahan,
   and their own activity is an input the governor cannot currently see. There is a plausible argument that
   the machine should avoid firing while the human is live in the app, and an equally plausible argument that
   concurrent human activity is cover. **No evidence either way was found.** Do not guess; instrument.
8. **Holidays are per-seat and hand-maintained in this spec.** That is right for two people and wrong for
   five. No prior art exists for this at all. Revisit at seat four.
9. **Nobody has published a withdrawal policy engine, so our withdrawal pacing has no prior art to check
   against.** The spec charges withdrawals to the total-actions budget and caps them at 5 to 10 a session,
   which is reasoning rather than evidence. Expandi's Director of Sales offers the one operational datapoint
   worth chasing: *"We had clients get back from a throttled weekly limit inside two weeks just by clearing
   the backlog."* If that is real, withdrawal is a recovery lever and not only hygiene, and it deserves its
   own measurement.
10. **The 5x penalty multiplier and the 120-second spacing bonus are openclaw's numbers, and openclaw
    transcribed most of its constants from Unipile's documentation.** These two appear to be the author's own
    invention: no source anywhere in either research file derives them. They are cheap and directionally
    obviously right, and they are also unmeasured. Keep them, label them as borrowed, and do not treat them
    as evidence.
