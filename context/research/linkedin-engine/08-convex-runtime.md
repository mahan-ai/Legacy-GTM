# Convex as the runtime for the LinkedIn engine: platform facts (2026-09-17)

**What this decides.** Nothing. The runtime decision is made: Luka chose Convex on
2026-09-17 18:35 (`../../process/decisions.md`, newest entry), superseding the
Lambda-plus-DynamoDB recommendation in `04-runtime-and-storage.md` section 6. This note
supplies the *verified platform facts* that the PRD (section 3 and section 10), the WPU specs
and the wave scripts must be written against, so that no limit, guarantee or price in the
design is believed rather than read.

**What it is not.** Not a deployment, not an account, not a benchmark. No Convex project was
created and no code was run while writing this. Every external fact carries a URL and the
date it was read; where two official pages disagree, both numbers are given and the
disagreement is flagged. "Not documented" means we searched the allowed sources
(docs.convex.dev, stack.convex.dev, convex.dev/pricing, github.com/get-convex) and found
nothing, and it is stated in preference to inference.

**Read first, and assumed known here:** `04-runtime-and-storage.md` sections 1 to 3 (the
sixteen requirements and how a Convex design meets them), `02-governor-and-pacing.md`
section (e) (the governor spec, its tables, and e.8's list of what must be atomic), the
decision entry above (the Python-to-Convex boundary, the 12-month message TTL, the actions
spine kept forever, the 80-a-week seat budget with an 8-invite human reserve).

**How to read the numbers.** The engine's operating profile is 2 to 3 seats today and 5 in
the named future, 30 to 75 write actions a day in total, one write in flight per seat, a
poll every 4 hours, and roughly 150 webhook deliveries a day
(`04-runtime-and-storage.md` section 0). Every limit below is judged against that, not
against a scale story.

---

## 0. The key limits table

The numbers the design leans on, in one place. Sources and detail are in sections 1 to 8.

| Limit | Value | Where it bites us | Source |
|---|---|---|---|
| Mutation isolation | Serializable, OCC, automatic retry on conflict | The governor's reserve is a real transaction; no lock protocol to write | docs.convex.dev/database/advanced/occ, read 2026-09-17 |
| Mutation execution time | 1 second of user code (database time excluded) | The reserve mutation must stay small: read one window, write one event | docs.convex.dev/production/state/limits, read 2026-09-17 |
| Per transaction | 16 MiB read, 16 MiB written, 32,000 documents scanned, 4,096 index ranges read, 16,000 documents written | A 7-day rolling sum over ~600 event rows is two orders of magnitude inside this | same |
| Scheduled action retries | At most once, never retried by Convex | The send is ours to reconcile, never Convex's to repeat | docs.convex.dev/scheduling/scheduled-functions, read 2026-09-17 |
| Scheduled mutation retries | Exactly once, retried on internal errors | Reserve and record are safe to schedule | same |
| Concurrent scheduled jobs | 8 on S16 (Free and Starter), 256 on S256 (Professional) | We run at most one send per seat plus a poll; 8 is enough for 5 seats but is the tightest number in this table | docs.convex.dev/production/state/limits, read 2026-09-17 |
| Outstanding scheduled functions | 1,000,000 per deployment; 1,000 scheduled per mutation | A day of slots for 5 seats is under 100 | same |
| Scheduling precision | Not documented. Convex staff: "no guarantees on which time window" | Slots are "no earlier than"; the seat's pacing jitter is ours, not the scheduler's | section 2 |
| Cron timezone | UTC only; seconds granularity on `interval`; one run at a time | Seat-local business hours live in the day plan, not in the cron | docs.convex.dev/scheduling/cron-jobs, read 2026-09-17 |
| Action timeout | Actions page: 10 minutes. Limits page: 30 minutes Convex runtime, 10 minutes Node runtime | A Unipile call takes seconds; irrelevant except for the poll, which must page its work | docs.convex.dev/functions/actions and docs.convex.dev/production/state/limits, both read 2026-09-17 |
| Action memory | 64 MiB Convex runtime, 512 MiB Node runtime | Default runtime is enough; `fetch` and Web Crypto are in it | docs.convex.dev/functions/runtimes, read 2026-09-17 |
| HTTP action | Served at `<deployment>.convex.site`; response 20 MiB; raw body via `request.text()`; writes go through `ctx.runMutation` | Unipile webhook lands first-party, one hop, verified on raw bytes | docs.convex.dev/functions/http-actions, read 2026-09-17 |
| Document size | 1 MiB, 1,024 fields, nesting 16, arrays 8,192 | A stored message thread must be split per message, not one document per thread | docs.convex.dev/production/state/limits, read 2026-09-17 |
| Indexes | 32 per table, 16 fields each, `_creationTime` appended automatically | Plenty | same, and docs.convex.dev/database/reading-data/indexes, read 2026-09-17 |
| Native TTL | None. Pattern is a cron that deletes by an `expiresAt` index | We write the sweep (section 9.4) | section 5 |
| Environment variables | Per deployment; env page: 512 variables, 8 KiB per value, 512 KiB total; limits page: 1,000 variables, 40-character names | Two official pages disagree on counts; both are far above our five variables | docs.convex.dev/production/environment-variables and docs.convex.dev/production/state/limits, both read 2026-09-17 |
| Free plan caps | 1,000,000 function calls, 0.5 GB database, 1 GB database I/O, 20 GB-hours action compute per month, hard caps | Database I/O is the only one within sight (section 10) | convex.dev/pricing, read 2026-09-17 |
| Starter plan | $0 base, same included amounts, usage-priced overage, no hard caps | The recommended plan (section 10) | same |
| Professional | $25 per developer per month; 25M calls, 50 GB, 50 GB I/O, log streaming, exception reporting, daily backups | Only if we want logs streamed to Axiom or Sentry | same |
| Regions | US East (N. Virginia), EU West (Ireland); fixed at creation; EU priced 1.3x | Pick at creation; cannot move later | docs.convex.dev/production/regions, read 2026-09-17 |
| Backups | Manual snapshot on any plan (2 stored at a time on Free and Starter); daily or weekly needs Professional; 7-day retention; no point-in-time restore on serverless | Weekly `npx convex export` into the repo covers us | docs.convex.dev/database/backup-restore, read 2026-09-17 |
| Log lines | 256 per function, 4 KiB each; streaming buffer 4,096 logs flushed every 5 seconds | The run report goes in a table, not in logs | docs.convex.dev/production/state/limits, read 2026-09-17 |
| Exit path | Backend is open source (FSL, converts to Apache 2.0 after two years); self-host on Docker or binary with SQLite, Postgres or MySQL; export is a ZIP of JSONL per table | Lock-in is the function model, not the data | docs.convex.dev/self-hosting and github.com/get-convex/convex-backend, both read 2026-09-17 |

---

## 1. Transactions

| # | Fact | Source |
|---|---|---|
| 1.1 | Mutations are ACID transactions under optimistic concurrency control. Convex states its OCC "provides true serializability and will yield correct results regardless of what transactions are issued concurrently", which it contrasts explicitly with snapshot isolation | docs.convex.dev/database/advanced/occ, read 2026-09-17 |
| 1.2 | The transaction commits only if every record version in its read set is still current. On conflict the mutation is re-run automatically: "We can run several retries if necessary until we succeed". This is safe because mutations are deterministic (no `fetch`, seeded `Math.random()`, frozen `Date.now()`) | same, and docs.convex.dev/functions/runtimes, read 2026-09-17 |
| 1.3 | The exact retry count before Convex gives up is **not documented**. When retries are exhausted the caller receives: "Documents read from or written to the table X changed while this mutation was being run and on every subsequent retry" | docs.convex.dev/error, read 2026-09-17 |
| 1.4 | The same page names a single hot counter document as the canonical source of that error, and advises spreading writes across documents. At 75 writes a day per deployment, and one write in flight per seat, this does not apply | same |
| 1.5 | Per query or mutation transaction: 16 MiB data read, 16 MiB data written, 32,000 documents scanned (documents dropped by a `filter` still count as scanned), 4,096 index ranges read (calls to `db.get` and `db.query`), 16,000 documents written, 16 MiB return value | docs.convex.dev/production/state/limits, read 2026-09-17 |
| 1.6 | Query and mutation execution time: 1 second, applying "only to user code" and excluding database operations. Convex-runtime actions: 30 minutes; Node-runtime actions: 10 minutes | same |
| 1.7 | Mutation write throughput on the S16 class (Free and Starter): 4 MiB; S256 (Professional): 8 MiB | same |
| 1.8 | `Date.now()` returns the same value for the whole of a mutation's execution ("frozen when the function begins"), and `Math.random()` is a seeded generator whose seed is an implicit parameter of the run. Both hold across OCC retries because the retry is a re-run of the same deterministic function | docs.convex.dev/functions/runtimes, read 2026-09-17 |
| 1.9 | Two scheduled functions touching the same document at once: the second to commit sees a conflict and is retried by Convex; the caller only sees an error after repeated failures (1.3). Convex staff add that scheduled functions which all write to one document reduce effective parallelism and "you might get some delays" | docs.convex.dev/error, read 2026-09-17; Convex staff answer in the Discord archive, discord-questions.convex.dev/m/1279604683299622932, read 2026-09-17 (not an official doc page) |
| 1.10 | The documented pattern for "reserve, call an external API, record" is mutation, then `ctx.scheduler.runAfter(0, internal.x.action)`, then the action calls `ctx.runMutation` to record. Scheduling from a mutation "is atomic with the rest of the mutation": if the mutation commits, the action is scheduled; if it rolls back, nothing is scheduled | docs.convex.dev/scheduling/scheduled-functions, read 2026-09-17; docs.convex.dev/functions/actions, read 2026-09-17 |
| 1.11 | Scheduled mutations "are guaranteed to be executed exactly once"; Convex retries internal errors and fails only on developer errors. Scheduled actions "are not automatically retried by Convex. Thus, actions will be executed at most once, and permanently fail if there are transient errors". Convex's own recovery advice: schedule a mutation that checks whether the desired outcome was reached and, if not, schedules the action again | docs.convex.dev/scheduling/scheduled-functions, read 2026-09-17 |
| 1.12 | There is **no built-in idempotency key** for actions. The idiom on Stack is that the recording mutation checks a status field and becomes a no-op on a second call; Convex also ships `@convex-dev/action-retrier` for automatic exponential-backoff retries of actions, which we must **not** use on the send path because Unipile has no idempotency key (`04-runtime-and-storage.md` 3.3) | stack.convex.dev/background-job-management and stack.convex.dev/retry-actions, both read 2026-09-17 |
| 1.13 | An action can schedule functions, but "scheduling from actions does not depend on the outcome of the function": an action that times out after scheduling has still scheduled. Therefore anything that must be conditional on success is scheduled from the recording mutation, not from the sending action | docs.convex.dev/scheduling/scheduled-functions, read 2026-09-17 |

**What this means for 02 section e.8.** Every row of e.8's atomicity table maps to a single
mutation with no extra machinery: the reserve (re-check windows, insert the `reserved`
event, consume the slot) is one mutation; the day-plan draw is an insert-if-absent inside one
mutation; the lease is unnecessary as a *storage* construct because the mutation is the
critical section, but the fence token stays as a *data* construct so a zombie action cannot
record over a newer state (section 9.1); halt-with-first-reason-wins is a read-then-patch in
one mutation; the kill switch is read fresh because every mutation reads committed state.
The one thing the OCC page states in terms of "record versions" and not in terms of index
ranges is phantom protection on an empty range (two draws of the same day plan). True
serializability, which the page claims, rules that anomaly out; wave 1 still proves it with
a two-mutation race on a real dev deployment (open question 11.1).

---

## 2. Scheduling

| # | Fact | Source |
|---|---|---|
| 2.1 | `ctx.scheduler.runAfter(delayMs, fn, args)` and `ctx.scheduler.runAt(timestampOrDate, fn, args)` both return an `Id<"_scheduled_functions">`. A past timestamp or a zero delay means "due to execute immediately after the scheduling one completes". `runAt` accepts at most five years in the past or future | docs.convex.dev/api/interfaces/server.Scheduler, read 2026-09-17 |
| 2.2 | Precision: **not documented** on docs.convex.dev. Convex staff, asked directly: "We try pretty hard to be on time, but there are no guarantees on which time window", and lateness "is only affected by your own scheduled functions". The open-source scheduler reads due jobs in ascending timestamp order and starts each one when its time has passed and a running-jobs count is under `SCHEDULED_JOB_EXECUTION_PARALLELISM`; when behind, it logs the lag | discord-questions.convex.dev/m/1279604683299622932, read 2026-09-17 (staff answer, not a doc page); github.com/get-convex/convex-backend, crates/application/src/scheduled_jobs/mod.rs, read 2026-09-17 |
| 2.3 | Concurrency of scheduled jobs by deployment class: 8 (S16, Free and Starter), 256 (S256, Professional), 512 (D1024), 1024 (D2048) | docs.convex.dev/production/state/limits, read 2026-09-17 |
| 2.4 | A single mutation may schedule up to 1,000 functions; each scheduled argument at most 4 MiB. The scheduled-functions page says "total argument size of 8MB" per scheduling function, the limits page says 16 MiB total from a mutation; both far above a slot id | docs.convex.dev/scheduling/scheduled-functions and docs.convex.dev/production/state/limits, both read 2026-09-17 |
| 2.5 | Outstanding scheduled functions: 1,000,000 per deployment | docs.convex.dev/production/state/limits, read 2026-09-17 |
| 2.6 | Cancellation: `ctx.scheduler.cancel(id)`. A pending function will not run. A running action keeps running but anything it schedules is cancelled. Cancelling a mutation is atomic: it cancels entirely or fails because the mutation already committed. Cancelling a completed function throws | docs.convex.dev/scheduling/scheduled-functions and docs.convex.dev/api/interfaces/server.Scheduler, both read 2026-09-17 |
| 2.7 | Listing: every scheduled function is a document in the `_scheduled_functions` system table, readable with `ctx.db.system.query("_scheduled_functions")` and `ctx.db.system.get`, with `name`, `args`, `scheduledTime`, `completedTime` and `state` (`pending`, `inProgress` for actions only, `success`, `failed`, `canceled`). Results are kept 7 days after completion. The dashboard Schedules page lists and cancels them | docs.convex.dev/scheduling/scheduled-functions and docs.convex.dev/dashboard/deployments/schedules, both read 2026-09-17 |
| 2.8 | Across a deploy: scheduled functions "are stored in the database" and scheduling "is resilient against unexpected downtime or system restarts"; when a scheduled function's time arrives it runs the currently deployed code, so Convex asks that scheduled functions stay backwards compatible with arguments stored by older code | docs.convex.dev/scheduling/scheduled-functions and docs.convex.dev/production/overview, both read 2026-09-17 |
| 2.9 | Pausing the deployment (dashboard button): new function calls error, "scheduled jobs will queue and run when the deployment is resumed", cron jobs are skipped. Pushes and dashboard edits still work | docs.convex.dev/production/pause-deployment, read 2026-09-17 |
| 2.10 | Backups do not include pending scheduled functions | docs.convex.dev/database/backup-restore, read 2026-09-17 |
| 2.11 | Auth is not propagated into a scheduled function; pass what it needs as arguments | docs.convex.dev/scheduling/scheduled-functions, read 2026-09-17 |
| 2.12 | Crons are declared in `convex/crons.ts`. `crons.cron()` takes a five-field expression **interpreted in UTC**; `crons.hourly`, `daily`, `weekly`, `monthly` take `hourUTC` and `minuteUTC`; `crons.interval()` accepts seconds, minutes or hours. Leaving the minute unset lets Convex spread the run across the hour. At most one run of a given cron executes at a time; an overdue run is skipped and logged. Environment variables read in cron definitions are re-evaluated only on deploy | docs.convex.dev/scheduling/cron-jobs and docs.convex.dev/production/environment-variables, both read 2026-09-17 |
| 2.13 | Maximum number of cron jobs: **not documented** | searched docs.convex.dev/production/state/limits, read 2026-09-17 |
| 2.14 | A named article for "draw a day of slots once and schedule one function per slot" does **not** exist on Stack. The closest official material is the general "mutation persists state and schedules" idiom and the Workpool component for bounding fan-out concurrency, which we do not need at under 100 jobs a day | stack.convex.dev/advanced-serverless-queuing-with-workpool-component, read 2026-09-17 |

**What this means for the slot design.** 02 e.4 already prescribes "store all generated slots
in your database", drawn once per seat-local day. On Convex each stored slot is also one
`runAt` job, and the slot document carries the job id so the plan can be cancelled or
re-drawn. Precision is "no earlier than", which is exactly what a pacing slot needs, and the
minimum-gap check inside the reserve absorbs a late slot. The one number to design around is
2.3: on the Free and Starter class only 8 scheduled jobs run at once. Our steady state is one
send action per seat, one poll, one sweep; five seats fit, but a poll that fans out per seat
must not schedule more than a couple of concurrent actions, and the reconciler should run as
one action that pages, not one action per enrollment.

---

## 3. HTTP actions for webhooks

| # | Fact | Source |
|---|---|---|
| 3.1 | HTTP actions are served at `https://<deployment>.convex.site` (example `happy-animal-123.convex.site`), distinct from the `.convex.cloud` function endpoint. Routes are declared in `convex/http.ts`, which must have that exact name, by exporting an `httpRouter()` with `http.route({ path, method, handler })` or `pathPrefix` | docs.convex.dev/functions/http-actions, read 2026-09-17 |
| 3.2 | The system variable `CONVEX_SITE_URL` gives the deployment's `.convex.site` origin inside functions | docs.convex.dev/production/environment-variables, read 2026-09-17 |
| 3.3 | Body size: the HTTP actions page says "Request and response size is limited to 20MB"; the limits page lists "HTTP action response size 20 MiB" and notes "There is no specific limit on request size". Both cited; a Unipile event is kilobytes | docs.convex.dev/functions/http-actions and docs.convex.dev/production/state/limits, both read 2026-09-17 |
| 3.4 | Timeout: no HTTP-action-specific deadline is documented; the general action limits (1.6) apply. A recommended response-time budget is **not documented** | docs.convex.dev/functions/http-actions, read 2026-09-17 |
| 3.5 | The handler receives a standard Fetch `Request`; bodies can be read with `.text()`, `.json()`, `.blob()` and `.arrayBuffer()`. Convex's own webhook walkthrough reads `await request.text()`, verifies the signature against that string, and only then `JSON.parse`s it. Whether `.text()` is guaranteed byte-identical to the wire body is not asserted as a guarantee anywhere; it is the pattern Convex itself uses | docs.convex.dev/functions/http-actions and stack.convex.dev/webhooks-with-convex, both read 2026-09-17 |
| 3.6 | The HTTP action context has `runQuery`, `runMutation`, `runAction`, `scheduler`, `storage` and `auth`, and **no `db`**. Every documented example writes through `ctx.runMutation`. So the receipt insert is a mutation, and therefore transactional, and the httpAction is only the verifier and the dispatcher | docs.convex.dev/functions/http-actions, read 2026-09-17 |
| 3.7 | HTTP actions are not retried by Convex on error (recorded from the same page by `04-runtime-and-storage.md` 3.5 on 2026-09-17). Retries are the sender's, which for Unipile v2 means a contested ladder (`04` section 3.5) | docs.convex.dev/functions/http-actions, read 2026-09-17 |
| 3.8 | Concurrency for Convex-runtime actions and HTTP actions together: 64 on S16, 512 on S256 | docs.convex.dev/production/state/limits, read 2026-09-17 |
| 3.9 | Web Crypto (`crypto`, `SubtleCrypto`, `CryptoKey`) is in the default runtime, so HMAC-SHA256 verification runs inside the httpAction without `"use node"`. `timingSafeEqual` is a `node:crypto` function and is not available there; a constant-time compare over two `Uint8Array`s is written by hand (section 9.3) | docs.convex.dev/functions/runtimes, read 2026-09-17 |

**Ack window.** Unipile's v2 ack budget is contested (5 seconds per our earlier note, no number
on the page today; `04` section 3.5). A Convex httpAction that verifies, calls one small
mutation and returns is a single hop with no cold start ("The runtime is always up",
docs.convex.dev/functions/runtimes, read 2026-09-17), so the budget is comfortable under
every reading. All real work is scheduled from the receipt mutation, after the 2xx.

---

## 4. Actions calling third-party APIs

| # | Fact | Source |
|---|---|---|
| 4.1 | The actions page: "Actions time out after 10 minutes", with "contact us" for higher limits, so not self-configurable. The limits page: Convex runtime 30 minutes, Node runtime 10 minutes. Flagged as an official inconsistency; design for 10 | docs.convex.dev/functions/actions and docs.convex.dev/production/state/limits, both read 2026-09-17 |
| 4.2 | Memory: Convex runtime 64 MiB, Node runtime 512 MiB | docs.convex.dev/production/state/limits, read 2026-09-17 |
| 4.3 | The default Convex runtime is a V8 isolate "very similar to the Cloudflare Workers runtime" with no cold starts. `fetch` is available "in Actions only". Web Crypto is available. Only `process.env`, `AsyncLocalStorage` and `AsyncResource` from Node are available; anything else from Node (including `node:crypto`) requires the Node runtime | docs.convex.dev/functions/runtimes, read 2026-09-17 |
| 4.4 | The Node runtime is opted into per file with `"use node"` at the top, is restricted to actions, and Node actions accept arguments only up to 5 MiB. Node-runtime action compute is priced at twice the Convex-runtime rate on dedicated classes ($0.32 versus $0.16 per GB-hour) | docs.convex.dev/functions/runtimes and docs.convex.dev/production/state/limits, both read 2026-09-17 |
| 4.5 | Concurrent IO operations per function: 1,000 (database operations, or `fetch` calls in an action) | docs.convex.dev/production/state/limits, read 2026-09-17 |
| 4.6 | Environment variables are per deployment, set in Deployment Settings in the dashboard or with `npx convex env set NAME 'value'`, `env set --from-file .env.convex`, `env list`, `env get`, `env remove`. Dev and prod deployments hold separate values for the same name, and a variable a function expects must be added to every deployment | docs.convex.dev/production/environment-variables, read 2026-09-17 |
| 4.7 | Limits disagree between two official pages: the environment-variables page says up to 512 variables, names up to 256 characters, values up to 8 KiB, 512 KiB in total; the limits page says 1,000 variables, 40-character names, 8 KiB values. Our five variables fit either | same, and docs.convex.dev/production/state/limits, read 2026-09-17 |
| 4.8 | Variables can be **declared** in `convex/convex.config.ts` (`defineApp({ env: { UNIPILE_API_KEY: v.string(), ... } })`), which gives a typed `env` import, "validation at deploy time", and "helps prevent removing required environment variables or setting them to invalid values from the dashboard or `npx convex env remove`". A deploy with a required variable missing fails rather than shipping. This is the structural fix for the Lambda whole-environment-replace hazard in `04` 3.7, and it is stronger than the import-time assertion proposed there | docs.convex.dev/production/environment-variables, read 2026-09-17 |
| 4.9 | No sentence on docs.convex.dev says "a deploy never wipes environment variables" verbatim. What is documented: variables live in Deployment Settings, code is pushed separately, backups exclude them ("Deployment configuration and other data (code, environment variables, scheduled functions, etc.) will not be included"), and 4.8's deploy-time validation exists. Treated as: environment is deployment state, not deploy payload | docs.convex.dev/production/environment-variables and docs.convex.dev/database/backup-restore, both read 2026-09-17 |
| 4.10 | Function exports must not be conditioned on an environment variable; the callable set is fixed at deploy time. A `dry_run` flag therefore lives in a control document, not in an env var | docs.convex.dev/production/environment-variables, read 2026-09-17 |
| 4.11 | Secrets guidance is thin: environment variables are "for storing values you wouldn't want to put in code or in a table, such as an API key". Deploy keys can be minted with scoped permissions (`npx convex deployment token create`, or the dashboard). No masking, secret-scoping or rotation feature is documented as such | docs.convex.dev/production/environment-variables and docs.convex.dev/cli/deploy-key-types, both read 2026-09-17 |
| 4.12 | Egress: actions have documented egress IP addresses (the runtimes page links a Networking section). Not fetched in this pass; matters only if Unipile ever allow-lists callers, which it does not today | docs.convex.dev/functions/runtimes, read 2026-09-17 |

**Runtime choice.** Everything the engine does fits the default runtime: `fetch` to Unipile,
`crypto.subtle` for the webhook HMAC, no native modules. Stay off `"use node"` entirely; it
adds cold starts, halves the memory to timeout ratio and doubles the compute rate for no
capability we need.

---

## 5. Data

| # | Fact | Source |
|---|---|---|
| 5.1 | Schema is declared in `convex/schema.ts` with `defineSchema({ table: defineTable({...}) })` and validators from `convex/values` (`v.string()`, `v.number()`, `v.id("table")`, `v.union(v.literal(...))`, `v.optional(...)`, `v.object`, `v.array`). `_id` and `_creationTime` are added automatically. Schema is optional; once declared, every insert and patch is validated at runtime unless `schemaValidation: false` is passed | docs.convex.dev/database/schemas, read 2026-09-17 |
| 5.2 | A schema push must match existing data; Convex refuses a schema the data violates. The documented safe migrations are add-optional-then-backfill-then-require, and widen-to-union-then-narrow | docs.convex.dev/production/overview, read 2026-09-17 |
| 5.3 | Indexes: `.index("by_seat_time", ["seatId", "occurredAt"])` on the table definition; queried with `.withIndex("by_seat_time", q => q.eq("seatId", id).gt("occurredAt", t))`. `_creationTime` is appended to every index. Limits: 32 indexes per table, 16 fields per index, 64-character names, no `_`-prefixed fields. Each index is priced as another copy of the table | docs.convex.dev/database/reading-data/indexes and docs.convex.dev/production/state/limits, both read 2026-09-17 |
| 5.4 | No unique constraint feature is documented. Uniqueness is enforced by an insert-if-absent inside one mutation (query the index, insert if empty), which serializability makes safe (section 1, closing note) | docs.convex.dev/database/advanced/occ, read 2026-09-17 |
| 5.5 | **No native TTL.** No auto-expiring documents on docs.convex.dev. The documented shape is a cron that queries an index on an expiry field and deletes in batches; `@convex-dev/action-cache` implements TTL for cached action results only, itself swept by a daily cron | docs.convex.dev/scheduling/cron-jobs, read 2026-09-17; convex.dev/components/action-cache, read 2026-09-17 |
| 5.6 | Document limits: 1 MiB, 1,024 fields, field names 64 characters, nesting depth 16, 8,192 array elements; no top-level `_` fields except the system ones | docs.convex.dev/production/state/limits, read 2026-09-17 |
| 5.7 | Tables: 10,000 per deployment on every plan | same |
| 5.8 | Database storage: Free 0.5 GB hard cap; Starter 0.5 GB included then $0.22 per GB-month; Professional 50 GB included then $0.20. Database I/O ("document and index data transferred between Convex functions and the underlying database"): Free 1 GB per month hard cap; Starter 1 GB then $0.22 per GB; Professional 50 GB then $0.20. File storage: Free and Starter 1 GB, Professional 100 GB. On Free, "new mutations that attempt to commit more insertions or updates may fail" once a cap is hit | docs.convex.dev/production/state/limits and convex.dev/pricing, both read 2026-09-17 |
| 5.9 | Backups: "a consistent snapshot of your table data made at the time of your request", taken from the dashboard ("Backup Now") or as the same ZIP with `npx convex export --path <dir>`; `<table>/documents.jsonl` per table; imported with `npx convex import`. Manual backups are kept 7 days; Free and Starter store at most two per deployment at a time. Periodic daily (kept 7 days) or weekly (kept 14 days) backups require Professional. Restore is destructive. Backups exclude code, environment variables and pending scheduled functions | docs.convex.dev/database/backup-restore and docs.convex.dev/cli/reference/export, both read 2026-09-17 |
| 5.10 | Point-in-time recovery: **not offered** on serverless classes; backups are snapshots on request or on a daily or weekly schedule. Dedicated classes (D1024, D2048) get automatic physical backups every 24 hours | docs.convex.dev/database/backup-restore and docs.convex.dev/production/state/limits, both read 2026-09-17 |
| 5.11 | Regions: US East (N. Virginia) and EU West (Ireland), chosen when the deployment is created in the dashboard (CLI region selection "coming soon"); a team default can be set. An existing deployment cannot change region; the path is export and import into a new deployment. EU pricing is 1.3x | docs.convex.dev/production/regions and docs.convex.dev/production/state/limits, both read 2026-09-17 |
| 5.12 | Self-hosting: the backend, dashboard, CLI and clients are open source at github.com/get-convex/convex-backend under the Functional Source License (each release becomes Apache 2.0 after two years). Runs from Docker or a prebuilt binary; SQLite by default, Postgres or MySQL optional, S3 for files. The self-hosted README says it supports "all the free-tier features" and that the cloud product is what is "optimized for scale" | docs.convex.dev/self-hosting and github.com/get-convex/convex-backend (self-hosted/README.md), both read 2026-09-17 |
| 5.13 | Streaming export (change feed) is a Professional feature, authenticated with `Authorization: Convex <deploy key>` | convex.dev/pricing and docs.convex.dev/http-api, both read 2026-09-17 |

**What this means for the tables in 02 e.2.** All seven tables port one to one, with two
adjustments. First, `messages` (full threads, 12-month TTL) must be one document per
message, not per thread, because of 5.6. Second, every table with an expiry carries an
`expiresAt` number and an index on it, because 5.5 makes the sweep ours. The `action_event`
spine has no expiry (decision 2026-09-17 18:35) and its size is trivial: 75 events a day at
under 1 KB each is about 27 MB a year including indexes.

---

## 6. Testing and dev

| # | Fact | Source |
|---|---|---|
| 6.1 | `convex-test` is an in-memory mock of the Convex backend for Vitest: `const t = convexTest(schema, modules)`, then `t.mutation(api.x.y, args)`, `t.query`, `t.action`, `t.run(ctx => ...)` for direct database setup, `t.fetch(path, init)` for HTTP actions | docs.convex.dev/testing/convex-test, read 2026-09-17 |
| 6.2 | Scheduled functions in tests: use Vitest fake timers (`vi.useFakeTimers()`, `vi.advanceTimersByTime()`, `vi.runAllTimers()`) with `t.finishInProgressScheduledFunctions()` for one hop or `t.finishAllScheduledFunctions(vi.runAllTimers)` for a chain | same |
| 6.3 | Time control: there is no Convex-specific clock API; `vi.useFakeTimers()` mocks `Date` as well, which is how `Date.now()` is steered. Our own rule from `04` 10.3 stands regardless: `now` is an explicit argument of the governor's decision function, so a simulated day is a loop over timestamps and needs no timer mocking at all | same |
| 6.4 | Action mocking: `vi.stubGlobal("fetch", vi.fn(...))` around `t.action(...)` replaces the network; `t.fetch` for HTTP actions is unaffected by the global stub. The `FakeUnipile` fixture set from `04` 10.2 becomes the stubbed `fetch`'s response table | same |
| 6.5 | The OCC retry path is **not** something `convex-test` documents simulating; race scenarios from `04` 3.10 need a real dev deployment (open question 11.1) | same |
| 6.6 | `npx convex dev` creates the project on first run, pushes code and regenerates `convex/_generated`, then watches the filesystem and re-pushes on every change; it targets a cloud dev deployment or a local backend. `--run` and `--once` exist for scripted use | docs.convex.dev/cli/reference/dev, read 2026-09-17 |
| 6.7 | Preview deployments: created by `npx convex deploy` when `CONVEX_DEPLOY_KEY` holds a **preview** deploy key; the branch name is auto-detected on Vercel, Netlify, Cloudflare Pages and GitHub Actions or passed with `--preview-name`. They expire after 5 days on Free and Starter, 14 on Professional and above | docs.convex.dev/production/multiple-deployments, read 2026-09-17 |
| 6.8 | Non-interactive deploy: `CONVEX_DEPLOY_KEY` lets every `npx convex` command run with no browser login against the deployment the key belongs to. Keys are minted in the dashboard or with `npx convex deployment token create`, with scoped permissions | docs.convex.dev/cli/deploy-key-types, read 2026-09-17 |
| 6.9 | Non-interactive operator calls: `npx convex run module:fn '{"json": "args"}'` runs a function by name with JSON arguments on dev, `--prod`, or `--deployment <name>`; `--inline-query` evaluates a read-only query from the shell; `--watch` streams a query's result | docs.convex.dev/cli/reference/run, read 2026-09-17 |
| 6.10 | Tests run with plain `vitest` (or `npx vitest run` in CI); no deployment is needed because `convex-test` is entirely in memory. Convex's testing overview points at GitHub Actions as the standard CI shape | docs.convex.dev/testing/overview, read 2026-09-17 |
| 6.11 | Python client: the official `convex` package (github.com/get-convex/convex-py, Apache 2.0) offers `ConvexClient(url).query(name, args)`, `.mutation`, `.action` and `.subscribe`; `set_auth(token)` for a user token from an auth provider; `set_admin_auth(admin_key)` to call internal functions with a deploy key. The README example uses `.query` and `.mutation`; the package description states actions are supported | github.com/get-convex/convex-py, read 2026-09-17 |
| 6.12 | Plain HTTP without any client: `POST https://<deployment>.convex.cloud/api/query`, `/api/mutation`, `/api/action` with `{"path": "module:fn", "args": {...}, "format": "json"}`, or `POST /api/run/{module/fn}`; the docs show a Python `requests` example. Optional user auth is `Authorization: Bearer <token>`. Deployment-admin auth `Authorization: Convex <deploy key>` is documented for streaming export and import | docs.convex.dev/http-api, read 2026-09-17 |
| 6.13 | HTTP actions at `*.convex.site` are ordinary HTTP endpoints callable from `curl`, `urllib` or anything else, with whatever authentication we implement in the handler | docs.convex.dev/functions/http-actions, read 2026-09-17 |

**Which Python path.** Section 9.6 recommends HTTP actions with our own secret header, not
the Python client with a deploy key: a deploy key is a full-access admin credential
(6.12: "gives full read and write access to your Convex data"), and the ingest precedent is
already a shared-secret header on a first-party endpoint. Whether a deploy key can be scoped
down to "run these functions only" is open question 11.3; if it can, the `convex` package
becomes the simpler facade.

---

## 7. Observability and operations

| # | Fact | Source |
|---|---|---|
| 7.1 | Dashboard pages: Data (browse and edit tables, run ad hoc queries), Functions (list, run with arguments, per-function invocations, errors, cache hits, execution time), Logs (live, filtered by text, function, status, severity, grouped by request id), Schedules (pending scheduled runs, cancel, cron history), Deployment Settings (environment variables, integrations, pause deployment, CLI and agent permission scoping) | docs.convex.dev/dashboard/deployments/data, /functions, /logs, /schedules, /deployment-settings, all read 2026-09-17 |
| 7.2 | `npx convex logs` tails deployment logs from the terminal (recorded from the CLI docs by `04` 3.8 on 2026-09-17). `npx convex run --watch` streams a query's result | docs.convex.dev/cli and docs.convex.dev/cli/reference/run, read 2026-09-17 |
| 7.3 | Log streaming destinations: Axiom, Datadog, PostHog, or a custom webhook signed with HMAC-SHA256. Exception reporting: Sentry (paste a DSN in the dashboard), PostHog error tracking, Datadog error tracking. Both are Professional-plan features | docs.convex.dev/production/integrations/log-streams and /exception-reporting, and convex.dev/pricing, all read 2026-09-17 |
| 7.4 | Log limits: 256 lines per function execution, 4 KiB per line, additional lines dropped; the streaming buffer holds 4,096 logs flushed every 5 seconds | docs.convex.dev/production/state/limits, read 2026-09-17 |
| 7.5 | Native alerting: **none**. Convex's guidance is to stream to Axiom, Datadog or Sentry and alert there. An application-level alternative is an action that posts to a Slack incoming webhook, which is what `events.py` already does for the ingest tool | stack.convex.dev/observability-in-production and stack.convex.dev/log-streams-common-uses, both read 2026-09-17 |
| 7.6 | Rate limits per second: **not documented**. Convex publishes concurrency ceilings instead: S16 (Free and Starter) 16 queries, 16 mutations, 64 Convex-runtime actions and HTTP actions, 64 Node actions, 8 scheduled jobs, 1,000 concurrent sessions; S256 (Professional) 256, 256, 512, 256, 256, 10,000 | docs.convex.dev/production/state/limits, read 2026-09-17 |
| 7.7 | Plans: Free ($0, hard caps); Starter ($0 base, "pay as you go", same included amounts, usage-priced overage); Professional $25 per developer per month, developers 1 to 20, deployments 300; Business from $2,500 a month. Free and Starter allow 1 to 6 developers and 40 deployments | convex.dev/pricing and docs.convex.dev/production/state/limits, both read 2026-09-17 |
| 7.8 | Included per month, Free and Starter versus Professional: function calls 1,000,000 ($2.20 per extra million) versus 25,000,000 ($2); action compute 20 GB-hours ($0.33 per extra) versus 250 ($0.30); database storage 0.5 GB ($0.22 per GB) versus 50 GB ($0.20); database I/O 1 GB ($0.22 per GB) versus 50 GB ($0.20); file storage 1 GB versus 100 GB; egress 1 GB ($0.132 per GB) versus 50 GB ($0.12). "Explicit client calls, scheduled executions, subscription updates, and file accesses count as function calls." Query and mutation compute is free on serverless | same |
| 7.9 | Professional adds: log streaming, exception reporting, daily backups, custom domains, HIPAA and SOC 2 reports, streaming data exports, the management API, email support | convex.dev/pricing, read 2026-09-17 |
| 7.10 | Kill switch idiom: an application-level `flags` (or `control`) table read by the functions that must honour it; Stack's feature-gating article is that pattern. There is no platform feature for pausing one function. The platform-level stop is "Pause deployment" in Deployment Settings, documented as "a big red stop button" for "an action that is blowing through a third-party API quota": new calls error, scheduled jobs queue and **run on resume**, crons are skipped | stack.convex.dev/feature-gating and docs.convex.dev/production/pause-deployment, both read 2026-09-17 |
| 7.11 | Every mutation reads committed state at its start, so a control document is never stale inside a mutation; there is no cache layer to bypass. This satisfies e.8's "consistent read, never cached" row without a special path | docs.convex.dev/database/advanced/occ, read 2026-09-17 |

**The resume flood.** 7.10 has a sharp edge for a slot-scheduled engine: pausing the
deployment does not cancel the day's slot jobs, it queues them, and they all fire on resume.
So the deployment pause is the last resort, and the first thing after it is our own
`paused` flag (section 9.5), which every queued slot run reads before doing anything. Section
9.5 also cancels the pending slot jobs of a paused seat, so a resume is quiet by construction.

---

## 8. Risks

| # | Fact | Source |
|---|---|---|
| 8.1 | Lock-in: the data exits as JSONL per table (5.9); the backend can be self-hosted running "the same fully up-to-date code the cloud service uses" (5.12). What does not port is the function model: `ctx.db`, `ctx.scheduler`, `httpRouter`, `crons`, validators and generated types are Convex APIs. No "migrate off Convex to X" guide exists; self-hosting is the documented exit | docs.convex.dev/self-hosting and github.com/get-convex/convex-backend, both read 2026-09-17 |
| 8.2 | The seam we keep small: the governor's decision function is pure TypeScript over plain inputs (02 e.3 is already written that way), the Unipile client is a `fetch` wrapper, and the Python side speaks HTTP to a five-route facade (9.6). The Convex-specific surface is the schema, the mutations that wrap the pure functions, `crons.ts` and `http.ts` | this document, sections 9.1 to 9.6 |
| 8.3 | Long-running work: actions cap at 10 minutes on the actions page (30 on the limits page for the Convex runtime); 1 second of user code per mutation. The poll must page (one seat per action, or a cursor argument re-scheduled), never loop over everything in one run | docs.convex.dev/functions/actions and docs.convex.dev/production/state/limits, both read 2026-09-17 |
| 8.4 | Ordering between scheduled functions: documented only as "due to execute" at or after the time; the open-source scheduler dispatches in ascending timestamp order subject to the concurrency limit. No ordering guarantee is stated in the docs. Our design does not depend on order: every slot run re-derives eligibility from committed state | docs.convex.dev/api/interfaces/server.Scheduler and github.com/get-convex/convex-backend (scheduled_jobs/mod.rs), both read 2026-09-17 |
| 8.5 | Clock skew: **not documented**. What is documented is that `Date.now()` is frozen per function execution and `performance.timeOrigin` is the deploy timestamp; the scheduler runs off the backend's own clock. Seat-local business hours are computed from the seat's IANA zone (02 e.5) and every window has a jittered edge, so a few seconds of skew is invisible | docs.convex.dev/functions/runtimes, read 2026-09-17 |
| 8.6 | Free-plan hard caps stop writes ("new mutations ... may fail") when hit mid-month; database I/O at 1 GB a month is the only cap within an order of magnitude of our usage (section 10). Starter removes the hard stop | docs.convex.dev/production/state/limits, read 2026-09-17 |
| 8.7 | Scheduled-job concurrency of 8 on S16 (2.3): a burst of queued jobs (for example after a deployment pause) drains at 8 at a time; each slot run is milliseconds, so the drain is fast, and each one re-checks the control flag, so it is also harmless | docs.convex.dev/production/state/limits, read 2026-09-17 |
| 8.8 | Two official pages disagree on three numbers (action timeout 4.1, environment-variable limits 4.7, scheduled-argument total 2.4) and on whether HTTP requests have a size cap (3.3). None of the four touches a number we depend on, but they show the docs drift; the limits page is the newer format and is treated as primary | sections 2 to 4 |
| 8.9 | Status page: status.convex.dev exists with per-component history and an incident log | status.convex.dev and status.convex.dev/history, read 2026-09-17 |
| 8.10 | Public postmortem: "How Convex Took Down T3 Chat: June 1, 2025 Postmortem" describes roughly six hours of degradation for one large customer (about 09:45 to 12:27 Pacific), caused by search-index compaction invalidation storms, an under-tuned client backoff and a tooling bug that left the deployment on free-tier hardware. We use no search indexes and no reactive clients, so neither mechanism applies to us, but it is the one documented multi-hour incident | news.convex.dev/how-convex-took-down-t3-chat-june-1-2025-postmortem, read 2026-09-17 (Convex's own news site, outside the strict source list) |
| 8.11 | A second reported incident (about 30 minutes of elevated server errors for a subset of backends after a 20x traffic spike) appears in a Discord answer that points at the status page; it is undated in the excerpt and was not independently confirmed on the status history in this pass | discord-questions.convex.dev, read 2026-09-17; **not independently verified** |
| 8.12 | Preview and dev deployments on Free and Starter expire after 5 days of preview life (6.7); dev deployments are per team member and permanent. The production deployment is what the engine runs on | docs.convex.dev/production/multiple-deployments and docs.convex.dev/production/overview, both read 2026-09-17 |

**What an outage does to us.** A slot that fires during an outage is a scheduled function,
and scheduled functions are durable and run late rather than never (2.8). The governor's
minimum-gap and window checks decide whether a late slot still sends. A webhook that arrives
during an outage is lost unless Unipile retries, and the 4-hour poll is the source of truth
by design (`04` 3.5). So an outage costs us throughput for its duration and nothing else, and
that was already the design's stance under Lambda.

---

## 9. Convex design patterns for this engine

Pseudocode, not code: names follow 02 e.2, validators are abbreviated, and error handling is
shown only where it carries a design point. Every write path below begins by reading the
control document and ends by writing a `decision` row, per e.9 invariants 2 and 12; both are
elided after the first pattern for brevity.

### 9.1 Reserve, send, record

The shape is `internalMutation` (reserve, atomic with scheduling the send) then
`internalAction` (the one `fetch`) then `internalMutation` (record, idempotent). Facts 1.10
to 1.13 make the first and last steps exactly-once and the middle step at-most-once, which
is the correct pairing for a vendor with no idempotency key.

```ts
// schema.ts (excerpt)
actionEvents: defineTable({
  seatId: v.id("seats"), actionType: v.string(), actionKey: v.string(),   // <campaign>#<person>#<step>
  occurredAt: v.number(), source: v.union(v.literal("machine"), v.literal("human"), v.literal("penalty")),
  cost: v.number(), outcome: v.string(),          // reserved | sent | indeterminate | failed
  fence: v.number(), externalId: v.optional(v.string()), errorType: v.optional(v.string()),
})
  .index("by_seat_type_time", ["seatId", "actionType", "occurredAt"])
  .index("by_action_key", ["actionKey"]),

// tick.ts: one slot run = the governor's reserve(), then schedule the send
export const runSlot = internalMutation({
  args: { slotId: v.id("slots") },
  handler: async (ctx, { slotId }) => {
    const now = Date.now();                                   // frozen for this transaction (1.8)
    const slot = await ctx.db.get(slotId);
    if (!slot || slot.state !== "open") return;               // cancelled, consumed, or plan replaced
    const seat = await ctx.db.get(slot.seatId);
    const ctl = await readControl(ctx, seat._id);             // global + seat rows, fresh (7.11)
    if (ctl.paused) return expire(ctx, slot, "govern:kill_switch_" + ctl.scope);

    const enrol = await nextDue(ctx, seat._id, now);          // by_seat_due index, first()
    if (!enrol) return expire(ctx, slot, "select:nothing_due");
    const actionKey = `${enrol.campaignId}#${enrol.personId}#${enrol.stepIndex}`;
    if (await ctx.db.query("actionEvents").withIndex("by_action_key", q => q.eq("actionKey", actionKey)).first())
      return expire(ctx, slot, "outbox:already_claimed");

    const verdict = decide(seat, "invite", now, windows(await recentEvents(ctx, seat._id, now)));  // pure, 02 e.3
    if (verdict.kind !== "allow") return expire(ctx, slot, verdict.reason, verdict.nextEligibleAt);

    const fence = seat.fence + 1;                             // the fencing token, a data construct
    const eventId = await ctx.db.insert("actionEvents", { seatId: seat._id, actionType: "invite", actionKey,
      occurredAt: now, source: "machine", cost: 1, outcome: "reserved", fence });
    await ctx.db.patch(slot._id, { state: "consumed", consumedBy: eventId });
    await ctx.db.patch(seat._id, { fence, lastWriteAt: now });                 // every reserve writes the seat:
    await ctx.scheduler.runAfter(0, internal.send.run, { eventId, fence });    // two reserves on one seat conflict, one is retried (1.9)
    await ctx.db.insert("decisions", { seatId: seat._id, at: now, verdict: "allow", eventId });
  },
});

// send.ts: the only fetch in the write path. At most once (1.11). Default runtime (4.3).
export const run = internalAction({
  args: { eventId: v.id("actionEvents"), fence: v.number() },
  handler: async (ctx, { eventId, fence }) => {
    const order = await ctx.runQuery(internal.send.load, { eventId });
    if (order.outcome !== "reserved" || order.fence !== fence) return;     // re-entry or zombie: do nothing
    if (order.dryRun) return ctx.runMutation(internal.send.record, { eventId, fence, outcome: "dry_run" });
    await sleep(400 + Math.random() * 1100);                                  // per-call jitter, 02 e.4
    let out;
    try { out = await unipile.sendInvitation(order); }                       // fetch, 1 call
    catch (e) { return ctx.runMutation(internal.send.record, { eventId, fence, ...classify(e) }); }  // failed | penalty | indeterminate
    await ctx.runMutation(internal.send.record, { eventId, fence, outcome: "sent", externalId: out.id });
  },
});

// record: idempotent and fenced. A second call, or a stale fence, is a no-op.
export const record = internalMutation({
  args: { eventId: v.id("actionEvents"), fence: v.number(), outcome: v.string(), externalId: v.optional(v.string()), errorType: v.optional(v.string()) },
  handler: async (ctx, a) => {
    const ev = await ctx.db.get(a.eventId);
    if (!ev || ev.outcome !== "reserved" || ev.fence !== a.fence) return;
    await ctx.db.patch(ev._id, { outcome: a.outcome, externalId: a.externalId, errorType: a.errorType });
    if (a.outcome === "penalty") await ctx.db.insert("actionEvents", { ...penaltyRow(ev), cost: 5 });   // 02 e.6
    if (a.outcome === "sent") { await advanceEnrollment(ctx, ev); await ctx.scheduler.runAfter(0, internal.attio.mirror, { eventId: ev._id }); }
    if (a.outcome === "indeterminate" || a.outcome === "penalty") await ctx.scheduler.runAfter(0, internal.alerts.slack, { eventId: ev._id });
  },
});
```

The crash case from `04` 3.3 is unchanged: an action that dies between `fetch` and `record`
leaves the event `reserved`, which counts against the budget (02 e.6, charged not refunded),
and the poll (9.4's sibling, the reconciler) resolves rows older than one lease TTL against
Unipile's sent list. Nothing ever re-runs `send.run` for the same event; a new attempt is a
new event with a new fence.

### 9.2 Slot scheduling: one `runAt` per pre-drawn slot

02 e.4's day plan, drawn once per seat-local day, with each slot also a scheduled job.

```ts
// plan.ts
export const drawDay = internalMutation({
  args: { seatId: v.id("seats"), localDate: v.string() },     // seat-local YYYY-MM-DD, computed by the caller from the IANA zone
  handler: async (ctx, a) => {
    const existing = await ctx.db.query("dayPlans").withIndex("by_seat_date", q => q.eq("seatId", a.seatId).eq("localDate", a.localDate)).unique();
    if (existing) return existing._id;                        // insert-if-absent; serializability makes the race safe (1.1, 5.4)
    const seat = await ctx.db.get(a.seatId);
    const pct = 80 + Math.floor(Math.random() * 21);          // seeded per run, stable across OCC retries (1.8)
    const cap = Math.max(1, Math.floor(seat.caps.invite.dayMax * pct / 100));
    const [open, close] = jitteredWindow(seat, a.localDate);  // 09:30 + [0,45] min, 17:30 - [0,30] min, in the seat's zone
    const times = drawSlots(cap, open, close, MIN_GAP_MS);    // uniform, sorted, pushed apart, dropped past close
    const planId = await ctx.db.insert("dayPlans", { seatId: a.seatId, localDate: a.localDate, drawnCap: cap, open, close, drawnAt: Date.now() });
    for (const [i, at] of times.entries()) {
      const slotId = await ctx.db.insert("slots", { planId, seatId: a.seatId, index: i, at, state: "open" });
      const jobId = await ctx.scheduler.runAt(at, internal.tick.runSlot, { slotId });   // atomic with this commit (1.10)
      await ctx.db.patch(slotId, { jobId });
    }
    return planId;
  },
});

// crons.ts: UTC-only, so the cron is a safety net that is a no-op when the plan exists
crons.interval("draw day plans", { minutes: 30 }, internal.plan.drawAllSeats, {});   // computes each seat's local date, calls drawDay
crons.interval("poll unipile", { hours: 4 }, internal.poll.run, {});                 // 8 jobs at a time on S16 (2.3): one action, paged per seat
crons.daily("sweep expired", { hourUTC: 3, minuteUTC: 17 }, internal.sweep.run, {});
crons.daily("daily report", { hourUTC: 4, minuteUTC: 5 }, internal.report.daily, {});
```

Why a cron plus a chain and not a cron alone: the 30-minute cron guarantees a plan exists
within 30 minutes of a seat's local day starting, and because the draw is insert-if-absent
it costs one index read when the plan is already there (about 48 calls a day per seat, out of
a million). A re-draw (seat halted, cap changed) cancels the open slots' `jobId`s with
`ctx.scheduler.cancel` (2.6) and inserts a replacement plan with a new `revision`.

### 9.3 Webhook receipt: verify on raw bytes, insert once, defer everything

```ts
// http.ts
const http = httpRouter();
http.route({ path: "/unipile", method: "POST", handler: httpAction(async (ctx, req) => {
  const raw = await req.text();                                             // raw first, never req.json() (3.5)
  const sig = parseSignature(req.headers.get("unipile-signature") ?? ""); // t=<unix>,v0=<hex>
  if (!sig || Math.abs(Date.now() / 1000 - sig.t) > 300) return new Response("stale", { status: 401 });
  const expected = await hmacHex(process.env.UNIPILE_WEBHOOK_SECRET!, `${sig.t}.${raw}`);   // crypto.subtle, default runtime (3.9)
  if (!constantTimeEqual(expected, sig.v0)) return new Response("bad signature", { status: 401 });
  const body = JSON.parse(raw);
  const fresh = await ctx.runMutation(internal.events.receive, {            // the only write; transactional (3.6)
    eventId: body.event_id, type: body.event, accountId: body.account_id, raw, receivedAt: Date.now() });
  return new Response(null, { status: fresh ? 202 : 200 });                 // 2xx either way, before any real work
})});
export default http;

// events.ts
export const receive = internalMutation({
  args: { eventId: v.string(), type: v.string(), accountId: v.string(), raw: v.string(), receivedAt: v.number() },
  handler: async (ctx, a) => {
    if (await ctx.db.query("webhookReceipts").withIndex("by_event_id", q => q.eq("eventId", a.eventId)).first()) return false;  // duplicate
    const id = await ctx.db.insert("webhookReceipts", { ...a, expiresAt: a.receivedAt + 30 * 864e5 });
    await ctx.scheduler.runAfter(0, internal.events.process, { receiptId: id });   // accept, reply, account.status, all after the ack
    return true;
  },
});

async function hmacHex(secret: string, msg: string) {
  const key = await crypto.subtle.importKey("raw", new TextEncoder().encode(secret), { name: "HMAC", hash: "SHA-256" }, false, ["sign"]);
  return hex(new Uint8Array(await crypto.subtle.sign("HMAC", key, new TextEncoder().encode(msg))));
}
function constantTimeEqual(a: string, b: string) {           // node:crypto's timingSafeEqual is not in the default runtime (3.9)
  if (a.length !== b.length) return false;
  let diff = 0; for (let i = 0; i < a.length; i++) diff |= a.charCodeAt(i) ^ b.charCodeAt(i);
  return diff === 0;
}
```

The test from `04` 3.10 that re-serialises the body before verification must still produce a
401; with `req.text()` feeding both the HMAC and the parser there is no second
serialisation to get wrong.

### 9.4 TTL sweep: a cron that deletes by an `expiresAt` index, in bounded batches

```ts
// sweep.ts. Tables with expiry: webhookReceipts (30 days), messages (12 months), decisions (90 days, open question 11.5).
// actionEvents never expire (decision 2026-09-17 18:35).
export const run = internalMutation({
  args: { table: v.optional(v.string()) },
  handler: async (ctx, { table }) => {
    const now = Date.now();
    for (const t of table ? [table] : ["webhookReceipts", "messages", "decisions"]) {
      const batch = await ctx.db.query(t).withIndex("by_expires", q => q.lt("expiresAt", now)).take(500);   // well under 16,000 writes and 1 s (1.5, 1.6)
      for (const d of batch) await ctx.db.delete(d._id);
      if (batch.length === 500) await ctx.scheduler.runAfter(0, internal.sweep.run, { table: t });         // continue in a fresh transaction
    }
  },
});
```

At our volume a day's expiries are a few hundred rows, so the continuation branch is
insurance, not a path that runs.

### 9.5 Kill switch: a control table read fresh by every write path, flipped by a named verb

```ts
// control.ts. Rows: { scope: "global" | <seatId>, paused, dryRun, by, reason, updatedAt }. Read in every mutation before anything else (e.9 #12).
export const pause = internalMutation({
  args: { scope: v.string(), by: v.string(), reason: v.string() },
  handler: async (ctx, a) => {
    await upsertControl(ctx, a.scope, { paused: true, by: a.by, reason: a.reason, updatedAt: Date.now() });
    if (a.scope !== "global") await cancelOpenSlots(ctx, a.scope);          // ctx.scheduler.cancel on each open slot's jobId (2.6)
    else for (const seat of await ctx.db.query("seats").collect()) await cancelOpenSlots(ctx, seat._id);
  },
});
export const resume = internalMutation({ /* paused: false; halted seats resume only into ramping stage 1 (02 e.1); re-draw today's plan */ });
export const setDryRun = internalMutation({ /* dryRun: true | false on the global row; send.run honours it (9.1) */ });
export const status = internalQuery({ /* control rows, seat states, open slots, reserved events older than the lease TTL, today's counts */ });
```

Operator surface, from a shell or the swarm:

```
npx convex run control:pause '{"scope":"global","by":"luka","reason":"checkpoint on seat 2"}' --prod
npx convex run control:status --prod
npx convex run control:resume '{"scope":"global","by":"luka","note":"seat 2 released by Mahan"}' --prod
```

Three layers, fastest first: (1) `control:pause`, effective at the next slot run and quiet
because the open slots are cancelled; (2) per-seat pause, same shape; (3) the dashboard's
Pause deployment, which stops everything including webhooks and queues (not cancels) any
remaining jobs, so it is always followed by `control:pause` before Resume. `dryRun` is the
rehearsal switch and lives here, not in an environment variable (4.10).

### 9.6 Python facade: five HTTP routes with a dedicated secret

```ts
// http.ts (continued). Python's UnipileProvider posts fully rendered enrollment orders and reads status back.
const guard = (req: Request) => constantTimeEqual(req.headers.get("x-engine-key") ?? "", process.env.ENGINE_FACADE_KEY!);
http.route({ path: "/orders", method: "POST", handler: httpAction(async (ctx, req) => {
  if (!guard(req)) return new Response(null, { status: 401 });
  const order = await req.json();                       // { order_key, seat_id, campaign_id, person, steps: [{type, text}], note_requires_hook, ... }
  const r = await ctx.runMutation(internal.orders.upsert, order);   // idempotent on order_key: a repeat returns the existing enrollment
  return Response.json(r);                              // { enrollment_id, state, created: boolean }
})});
http.route({ path: "/orders/cancel", method: "POST", handler: /* stop an enrollment, reason from the closed list */ });
http.route({ path: "/status", method: "GET", handler: /* ctx.runQuery(internal.control.status) */ });
http.route({ path: "/report/daily", method: "GET", handler: /* yesterday's ledger: arrived = passed + stopped per seat, every stop code */ });
http.route({ path: "/unipile", method: "POST", handler: /* 9.3 */ });
```

```python
# tools/linkedin/engine_client.py (the Python side; urllib, no SDK, same as the Unipile transport rule in 04 10.1)
def post_order(order: dict) -> dict:
    req = urllib.request.Request(f"{ENGINE_URL}/orders", data=json.dumps(order).encode(), method="POST",
                                 headers={"content-type": "application/json", "x-engine-key": ENGINE_FACADE_KEY})
    with urllib.request.urlopen(req, timeout=20) as r: return json.load(r)
```

The alternative is `pip install convex` with `ConvexClient(url).set_admin_auth(deploy_key)`
calling `internal.orders.upsert` directly (6.11). It removes the router but puts a
full-access deploy key into the Python runtime and `.env`; the facade keeps that key on
Luka's machine and in CI only. Open question 11.3 could reverse this.

---

## 10. Plan and cost recommendation

**Plan: Starter, not Free, from day one; Professional only for a named reason.**

- Free and Starter are the same hardware and the same included amounts; the difference is
  that Free stops writes when a cap is hit and Starter bills the overage (7.7, 8.6). A LinkedIn
  engine that silently stops mid-month because a database I/O meter filled is exactly the
  failure the kill-switch design exists to prevent, so the $0-base plan with no hard cap is
  the right one. Expected overage at our usage is zero or cents.
- Professional ($25 per developer per month, 7.7) buys log streaming to Axiom or a webhook,
  exception reporting to Sentry, daily backups and 256 concurrent scheduled jobs. None is
  needed at launch: the run report and the decision rows are tables, alerts go to Slack from
  an action (7.5), and a weekly `npx convex export` committed under `tools/linkedin/runs/`
  is the backup (5.9). Upgrade the day a second developer needs shared logs or the day an
  incident would have been shorter with Sentry; that is one dashboard click, no migration.
- Region: US East (N. Virginia). EU West is 1.3x on every meter, and no residency requirement
  has been stated; prospects are US property managers and the operators are in the UAE, so
  neither region is "local". The choice is permanent per deployment (5.11), so it is open
  question 11.4 for Luka before he creates the deployment.

**Expected monthly usage against the Starter included amounts.** Volumes: 75 send actions a
day, 3 function calls each; 6 polls a day; ~150 webhooks a day at 2 calls each; 48 plan-draw
calls a day per seat at 3 seats; a daily sweep and report; the operator's status reads.

| Meter | Estimate | Included | Headroom |
|---|---|---|---|
| Function calls | ~25,000 a month | 1,000,000 | 40x |
| Database I/O | rolling-window reads dominate: ~600 event rows at ~300 B per reserve, ~0.2 MB, times 2,250 reserves = ~0.4 GB; everything else ~0.1 GB; **~0.5 GB** | 1 GB | 2x, the tightest meter; see the note below |
| Database storage | events ~2 MB a month, messages under 20 MB a year, receipts churn at 30 days | 0.5 GB | over 10x |
| Action compute | 2,250 sends at ~2 s at 64 MiB = ~0.1 GB-hour, plus webhooks and polls | 20 GB-hours | over 100x |
| Egress | Unipile responses and Slack posts, a few MB | 1 GB | over 100x |
| **Bill** | | | **$0** at Starter; overage on I/O, if any, at $0.22 per GB |

The database I/O note: the estimate assumes the reserve sums the 7-day window by reading
its rows (02 e.8 says materialised counters are a non-requirement at our scale). If the
meter ever matters, the fix that keeps a single source of truth is to keep the window read
on an index whose range is exactly the window (`by_seat_type_time`, 9.1) and to keep
event documents small; a per-day cached sum is the second step and is explicitly optional.

**Build plan implications for the PRD (section 3 and section 10) and the WPU specs.**

1. One Convex project, one production deployment, US East, Starter; Luka creates it and puts
   `CONVEX_DEPLOY_KEY` (a production deploy key for CI and the swarm) in `.env`; the
   swarm never sees Luka's login.
2. `convex/convex.config.ts` declares `UNIPILE_API_KEY`, `UNIPILE_DSN`,
   `UNIPILE_WEBHOOK_SECRET`, `ENGINE_FACADE_KEY`, `SLACK_WEBHOOK_URL`, `ATTIO_API_KEY` as
   required (4.8), so a deploy with one missing fails instead of shipping.
3. Schema from 02 e.2 plus `slots`, `webhookReceipts`, `messages`, `decisions`, `control`,
   each with the indexes named in section 9; `expiresAt` on the three expiring tables.
4. Test suite in `convex-test` with `vitest`: the `04` 3.10 scenario matrix minus the two
   concurrency rows, which run against a dev deployment in wave 1 (11.1).
5. Deploy is `npx convex deploy` with the key in the environment; the smoke step is
   `npx convex run control:status --prod` followed by a dry-run slot on a two-person cohort.
6. The Python `UnipileProvider` targets the five facade routes (9.6) and nothing else.

---

## 11. Open questions

| # | Question | Why it matters | How to settle it |
|---|---|---|---|
| 11.1 | Does an insert-if-absent over an empty index range conflict under OCC (phantom protection), as true serializability implies? | The day-plan draw (9.2) and the receipt insert (9.3) both rely on it; 02 e.8 calls the plan draw the most important atomicity requirement after the reserve | Wave 1, dev deployment: fire two `drawDay` mutations for the same seat-day within the same millisecond from an action with `Promise.all`; assert one plan. Also two `runSlot`s on one seat; assert one `reserved` event |
| 11.2 | How late do `runAt` jobs actually fire on S16 at our load? | Sets the tolerance in the minimum-gap check and tells us whether a slot can drift into the next slot's window | Wave 1: schedule 100 jobs across an hour on the dev deployment, record `scheduledTime` versus start time from `_scheduled_functions`; commit the distribution under `tools/linkedin/runs/` |
| 11.3 | Can a deploy key be scoped to "run these internal functions only", with no data read or write? | Decides whether the Python facade is HTTP actions plus a secret (9.6) or the `convex` package plus a scoped key | Read docs.convex.dev/cli/deploy-key-types in full and try `npx convex deployment token create` with a minimal scope on the dev deployment |
| 11.4 | Region: US East or EU West? | Permanent per deployment; EU is 1.3x on every meter | Luka's call before he creates the deployment; recommendation is US East |
| 11.5 | Retention of `decisions` rows | e.9 #2 says every decision is recorded; nothing says forever. At ~100 rows a day it is 36k rows a year, which is small, but it is the fastest-growing table | Proposal: 90 days, swept by 9.4; the daily report keeps the aggregate |
| 11.6 | Which of the two official numbers is right for the action timeout (10 versus 30 minutes) and the environment-variable limits (512 versus 1,000)? | Neither changes our design; both are docs drift worth knowing | Ask in Convex Discord or observe on the dev deployment; record the answer here |
| 11.7 | Unipile's real ack window and retry ladder | Carried over from `04` 3.5, still contested | The 20-minute slow-endpoint experiment on day one of the Unipile workspace, now pointed at the `.convex.site` route |
| 11.8 | Does the `convex` Python package's `.action()` exist in the current release? | Only if 11.3 flips the facade decision | `pip show convex` and the package's `__init__` on the day we need it |

---

## 12. Sources

| What | Where | Read |
|---|---|---|
| OCC, serializability ("true serializability", contrasted with snapshot isolation), automatic retries, determinism | docs.convex.dev/database/advanced/occ | 2026-09-17 |
| OCC exhaustion error text; hot-document warning | docs.convex.dev/error | 2026-09-17 |
| All numeric limits: transactions, execution time, scheduling, concurrency by class, documents, indexes, environment variables, logs, plan resources | docs.convex.dev/production/state/limits | 2026-09-17 |
| `Date.now()` frozen per execution, seeded `Math.random()`, default runtime APIs (`fetch` in actions, Web Crypto, no `node:crypto`), Node runtime opt-in | docs.convex.dev/functions/runtimes | 2026-09-17 |
| Actions: "time out after 10 minutes", memory, `fetch` | docs.convex.dev/functions/actions | 2026-09-17 |
| Scheduled functions: durability, atomic scheduling from mutations, `_scheduled_functions`, states, 7-day result retention, cancel semantics, exactly-once mutations, at-most-once actions, recovery advice | docs.convex.dev/scheduling/scheduled-functions | 2026-09-17 |
| Scheduler API: `runAfter`, `runAt`, five-year bound, cancel semantics | docs.convex.dev/api/interfaces/server.Scheduler; github.com/get-convex/convex-js src/server/scheduler.ts | 2026-09-17 |
| Scheduler internals: ascending dispatch, parallelism bound, lag logging, system-error retry with backoff for mutations | github.com/get-convex/convex-backend crates/application/src/scheduled_jobs/mod.rs | 2026-09-17 |
| Scheduling precision: "no guarantees on which time window" (Convex staff) | discord-questions.convex.dev/m/1279604683299622932 (not a doc page) | 2026-09-17 |
| Crons: UTC only, `interval` in seconds, one run at a time, skipped runs logged, spread across the hour | docs.convex.dev/scheduling/cron-jobs | 2026-09-17 |
| Scheduled functions run current code after a deploy; backwards-compatible arguments; schema change rules; Starter and Professional framing | docs.convex.dev/production/overview | 2026-09-17 |
| Pause deployment semantics | docs.convex.dev/production/pause-deployment | 2026-09-17 |
| HTTP actions: `.convex.site`, `http.ts`, `httpRouter`, body methods, 20 MB, `ctx.runMutation`, no `db`, not retried | docs.convex.dev/functions/http-actions | 2026-09-17 |
| Webhook walkthrough: `request.text()` then verify then parse | stack.convex.dev/webhooks-with-convex | 2026-09-17 |
| Environment variables: dashboard and CLI, per deployment, declared in `convex.config.ts` with deploy-time validation, limits, no conditional exports, `CONVEX_SITE_URL` | docs.convex.dev/production/environment-variables | 2026-09-17 |
| Deploy keys, scoping, preview keys | docs.convex.dev/cli/deploy-key-types; docs.convex.dev/production/multiple-deployments | 2026-09-17 |
| `npx convex run`, `--prod`, `--inline-query`, `--watch` | docs.convex.dev/cli/reference/run | 2026-09-17 |
| `npx convex dev` | docs.convex.dev/cli/reference/dev | 2026-09-17 |
| Schema and validators, optional but enforced | docs.convex.dev/database/schemas | 2026-09-17 |
| Indexes and `withIndex` | docs.convex.dev/database/reading-data/indexes | 2026-09-17 |
| No native TTL; cron deletion pattern; action-cache component TTL | docs.convex.dev/scheduling/cron-jobs; convex.dev/components/action-cache | 2026-09-17 |
| Backups, export, retention, plan gating, exclusions, no PITR on serverless | docs.convex.dev/database/backup-restore; docs.convex.dev/cli/reference/export | 2026-09-17 |
| Regions | docs.convex.dev/production/regions | 2026-09-17 |
| Self-hosting, FSL licence, storage back ends, "all the free-tier features" | docs.convex.dev/self-hosting; github.com/get-convex/convex-backend | 2026-09-17 |
| `convex-test`: in-memory backend, fake timers, `finishAllScheduledFunctions`, `vi.stubGlobal("fetch")`, `t.fetch` | docs.convex.dev/testing/convex-test; docs.convex.dev/testing/overview | 2026-09-17 |
| Python client: query, mutation, action, subscribe, `set_auth`, `set_admin_auth` | github.com/get-convex/convex-py | 2026-09-17 |
| HTTP API: `/api/query`, `/api/mutation`, `/api/action`, `/api/run`, Bearer and `Convex <deploy key>` auth | docs.convex.dev/http-api | 2026-09-17 |
| Dashboard pages | docs.convex.dev/dashboard/deployments/data, /functions, /logs, /schedules, /deployment-settings | 2026-09-17 |
| Log streams (Axiom, Datadog, PostHog, webhook) and exception reporting (Sentry, PostHog, Datadog) | docs.convex.dev/production/integrations/log-streams; docs.convex.dev/production/integrations/exception-reporting | 2026-09-17 |
| No native alerting; alert through the sink | stack.convex.dev/observability-in-production; stack.convex.dev/log-streams-common-uses | 2026-09-17 |
| Feature-flag table idiom | stack.convex.dev/feature-gating | 2026-09-17 |
| Action retry component and idempotent-record idiom | stack.convex.dev/retry-actions; stack.convex.dev/background-job-management | 2026-09-17 |
| Workpool component for bounded fan-out | stack.convex.dev/advanced-serverless-queuing-with-workpool-component | 2026-09-17 |
| Pricing: Free, Starter, Professional, Business; included amounts and overage rates; feature matrix | convex.dev/pricing | 2026-09-17 |
| Status page and history | status.convex.dev; status.convex.dev/history | 2026-09-17 |
| June 1, 2025 postmortem | news.convex.dev/how-convex-took-down-t3-chat-june-1-2025-postmortem (Convex's news site) | 2026-09-17 |
| The requirements, the earlier Convex reads, the scenario matrix, the Unipile facts | `04-runtime-and-storage.md`, `02-governor-and-pacing.md`, `../unipile-reliability-2026-09-17.md` | repo, 2026-09-17 |
| The runtime decision and the Python-to-Convex boundary | `../../process/decisions.md`, entry 2026-09-17 18:35 | repo, 2026-09-17 |

**Facts flagged as contested or single-sourced, so nobody builds on them:** the action
timeout (10 versus 30 minutes, two official pages); the environment-variable limits (two
official pages); scheduling precision (a staff Discord answer and the source code, no doc);
the second outage report (8.11, unverified); byte-for-byte fidelity of `request.text()`
(shown by Convex's own example, never stated as a guarantee).
