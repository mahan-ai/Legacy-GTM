# How the GTM system works

Nairon's account-based outreach machine: a lead list goes in one end, a
personalised email goes out the other, and what happens next comes back and
updates the CRM. This document explains the whole thing — the shape, why each
piece is where it is, and the rules that must not be broken.

The visual companion is `context/flowcharts.html` (11 tabs, one per stage). Serve
it with `python3 -m http.server 8787 --directory docs`.

---

## 1 · The shape

```
5–10 lead sources                    scraper CSVs · licence rosters · inbound · bought lists
        │
        ▼
   INGEST  ─────────────────────────  clean · resolve · enrich · screen · write · queue
        │                             built, deployed, applied to production
        ▼
  CAMPAIGN QUEUE  (an Attio list)     who is worth contacting, decided once, with evidence
        │
        ▼
  DISPATCH  ───────────────────────   route → nominate → push
        │   ├─ email lane    segment level, autonomous  → sending provider
        │   └─ LinkedIn lane person level, you approve  → LinkedIn engine (Unipile + Convex)
        ▼
  EXECUTION  ──────────────────────   webhooks land, Attio updates, enrollments close
        │                             built, live, both providers
        ▼
  QUEUE REFILL  ───────────────────   cooling-off expires, people re-enter the queue
        └──────────────► back to the CAMPAIGN QUEUE           (designed)
```

> **Superseded in part, 2026-09-14.** The decision model below (Notion holds
> decisions, a Hive agent routes segments at run time) was the August design.
> The September design in `process/` replaces it: demand comes from the
> Outreach Planner sheet, routing is a lookup from its Campaigns tab
> (Status = Live), the only run-time judgment is the L3/L4 hook, and every
> tool obeys the ledger law in `process/e2e-tests.md`. Read `process/README.md`
> first; this file still describes the built plumbing accurately.

> **Sending provider, 2026-09-16.** Everywhere below that names Instantly as
> the destination of the email lane, the routing-id contract, or the webhook
> source, that is the mechanism this file documents (dispatch stages,
> campaign ids, event ingress), not today's vendor. The live sender is
> Smartlead; Instantly receives no write of any kind again (`decisions.md`,
> rule 12; `process/10-smartlead-migration.md`).

## 2 · The four systems and who decides what

This is the single most important idea in the design. Four systems are
involved and each owns exactly one kind of thing.

| System | Owns | Changes |
|---|---|---|
| **Attio** | **facts** — who exists, what we know, what we've done | constantly, from ingest and webhooks |
| **Notion** | **decisions** — which ICPs matter, which campaigns exist, what each targets | weekly, by hand |
| **Hive** | **judgement** — which segment goes to which campaign, who deserves a VIP slot | per run |
| **gtm-hub** (this repo) | **plumbing** — moving data, enforcing safety, calling APIs | rarely |

Three rules fall out of that split, and every design argument in this project
was ultimately settled by one of them:

**gtm-hub holds no opinion about targeting.** Nothing in this codebase knows
what an ICP is. It never decides that a 900-person company is out of scope, or
that owners shouldn't be emailed. Those live in Notion, are read at run time,
and can be changed without a deploy.

**gtm-hub contains zero agent code.** The repo is deployed plumbing that a Hive
agent calls as tools. The routing brain is configured in Hive, not committed
here.

**Code enforces only law and physics.** Its filters are: has this person opted
out, are they cooling off, is a channel physically open, is there already an
open enrollment. Those aren't opinions about fit — they're constraints that
would be wrong to violate no matter what the strategy is.

### Why this matters in practice

Adding an ICP for 500+ employee companies is: one row in Notion, one campaign
row, done. No migration, no deploy, no re-classification of 21,000 companies.

The counter-example is what we tried first: storing a `size_band` on each
company in Attio. It works until the ICP changes — then it's a data migration.
Facts are durable; judgements are not. Store the fact (`employee_range`),
compute the judgement at run time.

---

## 3 · Ingest — from CSV to reviewed record

Six stations, `python3 -m tools.ingest.run`. Full spec in `tools/ingest/docs/ingest-flow.md`;
flowchart tabs 2–6.

### Station 1 · Map + clean

Per-source column maps (`sources.py`), then 13 clean checks (`normalize.py`).
DENY drops the row with a reason, MODIFY repairs it.

Drops that matter: role accounts (`info@`), free-email domains (so we never
create a company called "gmail.com"), in-batch duplicates, rows with no
identifier at all.

### Station 2 · Resolve — match before create

The cascade is **LinkedIn URL → email → name + domain (review only)**.
Conflicting identities go to a review siding; they are never merged
automatically, because merging two real people is the one mistake that can't be
undone by looking at the data later.

Companies resolve in two tiers: by domain, then **by the matched person's
existing employer**. That second tier is load-bearing — on a real file, 336
companies looked new purely because the scraper reported a different domain
than Attio stored. Creating on a domain miss alone would have produced 336
duplicate accounts.

Bulk runs `preload()` the whole CRM once (~90s) rather than paying three
lookups per row (3.2s/row ≈ 106 minutes on a 2,000-row file). The event path
never preloads.

### Station 3 · Enrich — deterministic first, model for the tail

Job title → seniority and role type; company description → niche and sub-niche.
Every classifier runs a lookup table first and reaches a model only for what the
table couldn't answer.

On a real 1,995-row file: **1,992 resolved with no network call**, 3 went to a
model. Paying per row for an answer a regex already knows is the thing to avoid.

The model tail is **optional by construction** — no API key, no network, or a
malformed response and the rows stay blank and flagged. A classifier that can
fail the whole ingest is worse than one that occasionally leaves a blank.

Niche deliberately does **not** run on the cheap tier. Benchmarked against 8,386
companies already classified by Sonnet: qwen3.7-flash 79%, qwen3-30b 64%,
gemma-3-12b 33% — all failing the same way, picking one value where two apply.

### Station 4 · Screen — eligibility

Blocks on: opted out, terminal contact status, cooling off (`next_eligible`),
open enrollment in a running campaign.

**Suppressed people are still written and enriched** — they just aren't queued.
A held person is a record we improved, not a row we dropped.

### Station 5 · Write — merge-safe

Company first (a person's company reference needs a record that exists), then
person. Existing values are never clobbered by scraped data: a field is only
filled when currently blank, unless `--overwrite`.

Also learns alternate domains: **a domain that resolves to exactly one company
in the batch is that company's alternate domain; one that resolves to several is
a brand domain and is refused.** The safety rule is a count, not a judgement.
Measured: 245 learned, 18 refused.

### Station 6 · Queue

Eligible people land on the **Campaign queue** Attio list. Nothing sends from
here. The list is created on first `--apply` only — creating it in a dry run
would be a schema change from a command that promises to change nothing.

---

## 4 · The Campaign queue

An **Attio list** whose parent object is People. Not a filter, not a view —
real membership you can open, sort and eyeball in the CRM.

Membership means: *staged for outreach, not yet contacted.*

```
Campaign queue entry   waiting room
campaign_enrollments   the send record, written the instant we dispatch
```

Five to ten sources fill it through ingest. Dispatch drains it. Keeping "who is
worth contacting" in ingest — where the evidence is — means dispatch never has
to re-derive it from a filter that would drift out of sync.

---

## 5 · Dispatch

Two HTTP jobs a Hive agent calls. `tools/ingest/dispatch.py`; flowchart tabs 7–9.

```
POST /api/dispatch-prepare  → job id → poll → segment payload
POST /api/dispatch-execute  → job id → poll → report
GET  /api/status?job=
```

### prepare — segments, not people

The queue is grouped on the facts campaigns actually discriminate on:

```
niche / sub_niche / employee_range / seniority / role_type
```

**~2,000 people collapse to a few dozen segment cards.** Measured collapse on a
real batch: 286 people → 6 segments. Each card carries counts, sample job
titles, and **variable coverage** — which variables only some of the segment
has, so the agent can see the gaps before routing.

The agent routes segments, never rows. Routing per person is unauditable (you
can't explain why one lead went one way and an identical one went another) and
turns ~30 decisions into 2,000.

### The agent's job

Given a segment card, it reads Notion — campaigns, their ICP (Role, Level, Size
tiers, Segment), their use case (Pain, ROI Logic) — and answers four questions
per campaign:

1. Status live, and does it have an Instantly/Smartlead link?
2. Does the niche match? *Never stretch; unsure is a no.*
3. Is the size bucket inside the ICP's Size tiers?
4. **Is this the same human?** The card says `C-suite / Operations`, the ICP
   says `Director of Operations, L3`. Zero shared strings — a grep finds
   nothing, but the answer is obviously yes.

Question 4 is the only reason this step needs a model at all. Everything
mechanical was extracted into code deliberately.

It returns **provider campaign ids**, the one stable contract (Instantly
historically; Smartlead from 2026-09-16, `process/10-smartlead-migration.md`).
Notion structure never enters the code, so it can be restructured freely.

### execute — the rules code enforces

```
validate ids against the provider     unknown ids leave their segment queued
even split across several ids        an A/B test, not an ambiguity
re-touch block                       nobody re-enters a use case they've had
missing-variable guard               short leads held, counted, re-routed later
enrollment row FIRST, then push      load-bearing, see below
remove from the queue
```

**The ordering is the most important line in dispatch.** Push first and a send
exists with no enrollment row — invisible to screening, so tomorrow's sweep
queues the same person again. Row first errs the safe way: a row with no push
shows in the report, and a surviving queue entry self-heals on the next run.

The **re-touch rule** needs no agent memory: the use case is the last token of
the campaign name (`Ops/l3/ops-leader/11-250/triage-escalation` →
`triage-escalation`), and the person's enrollment history *is* the memory.
Everyone exhausted is counted in `exhausted_use_cases` — a rising number is the
signal to write new copy.

### Overflow is deliberate

Everything routed is pushed. There is no capacity arithmetic in this module,
because Instantly's own per-campaign limits already pace the sending over days
or weeks. A second pacer would only disagree with the first.

Measured capacity: 225 sending accounts, ~1,840 emails/day.

---

## 6 · Variables — how copy gets personalised

Flowchart tab 9. `tools/ingest/segment.py`.

Every non-empty Attio fact rides along as an Instantly `custom_variable`:

```
person attributes  bare        {{seniority}} · {{job_title}}
company attributes prefixed    {{company_city}} · {{company_employee_range}}
multi-selects                  comma-joined (Instantly rejects arrays)
blank values                   omitted entirely, never sent empty
```

Prefixing matters: `name` exists on both a person and a company, and a silent
collision puts the wrong value in a greeting.

**Code never learns which variables exist.** Measured on a live queued lead: 25
variables, not one of them named anywhere in the codebase. Write a new fact into
Attio — say `leasing_response_days` from a stage-0 research agent — reference
`{{company_leasing_response_days}}` in copy, and it works that afternoon. **A
new personalisation idea is never a deploy.**

### The missing-variable guard

An absent variable is a routing decision; an empty one is a broken sentence. So:

1. The campaign declares **Required variables** in Notion, written when you
   write the copy
2. The agent carries that list into the routing table
3. `execute()` **holds** any lead short of one — counted as
   `missing_variables: {company_city: 43}`, still queued, routed the day the
   fact arrives

---

## 7 · Two channels, two lanes  *(designed, not built)*

Flowchart tabs 7 and 8.

LinkedIn is **not** a fallback for dead email addresses. It's a parallel motion
for a different persona, and the same person can be in both at once. Only
`do_not_contact` crosses channels.

| | Email | LinkedIn |
|---|---|---|
| Grain | segment level | **person level** |
| Selection | everything eligible | agent nominates, **you approve** |
| Autonomy | autonomous after trial | gate is permanent |
| Target | all six personas | CEO/COO of large PM firms |
| Pacing | Smartlead (Instantly historically) | the LinkedIn engine's governor (`process/12-linkedin-engine-prd.md` §2.3) |

The campaign's **Channel** field in Notion picks which API gets the push.
Nothing else in code needs to know.

### Why row-by-row is right here and wrong for email

2,000 email leads a day collapse to ~30 segment cards because no single row is
worth a thought. A VIP slot is the inverse: few rows, each worth real judgement.
**Same agent, same queue — the volume decides the grain.**

The nomination runs in three stages so it stays tractable: Notion's criteria
narrow the field mechanically (the agent can't read 27,000 LinkedIn profiles),
then people are fetched for the surviving segments only, then the agent
nominates individually with a one-line reason. That sentence is what gets
approved, and it's what makes a bad pattern visible in a week rather than a
quarter.

---

## 8 · Execution — what comes back

`tools/ingest/events.py`; flowchart tab 10. **Built and live for both email providers.**

```
POST /api/webhook?source=instantly&k=<secret>
POST /api/webhook?source=smartlead&k=<secret>
```

LinkedIn events never come through this ingress: Unipile webhooks go to the
LinkedIn engine on Convex (`tools/linkedin/`), not to the Lambda. HeyReach
retired 2026-09-24 (decisions.md 2026-09-24 17:26).

**2026-09-16.** Smartlead deliveries are the live path (Instantly gets no
further traffic). Ingress is the Vercel proxy shown above
(`tools/web-uploader/api/webhook.ts`) invoking the Lambda by name; the
Lambda's own Function URL is blocked account-wide and is not a reachable
target on its own.

Handled **inline, not as a job** — a webhook wants a fast 200 or the sender
retries. One event is a handful of Attio calls with no preload, ~1.5s.

| Event | What it writes |
|---|---|
| `email_sent` | `last_contacted`, enrollment counters, `first_sent` |
| `email_bounced` | `email_verification = Invalid` |
| `reply_received` | `last_replied`, replies++ |
| `lead_unsubscribed` | `do_not_contact` |
| `lead_interested` / `not_interested` / `meeting_booked` | interest status + outcome |
| **`campaign_completed`** | **closes an Active enrollment** |
| LinkedIn engine sends/accepts/replies | `linkedin_activities` row + touch dates, written by the engine's Attio mirror (`tools/linkedin/convex/attio.ts`), not by `events.py`; the per-transition writes are `process/12-linkedin-engine-prd.md` §8.1 |

### Three rules

**A bounce blocks the channel, not the human.** `email_bounced` sets
`email_verification = Invalid`, never `do_not_contact`. Someone with a dead
address and a live LinkedIn profile is still reachable — 150 people in this CRM
are exactly that. Only a human's own decision (unsubscribe) blocks a person.

**Never create a person.** An event naming someone we don't hold is a signal
worth seeing — it means a send went out that ingest never staged. Inventing the
record would hide it.

**`campaign_completed` is why this exists.** 10,118 enrollment rows sat at
`Active` because nothing was ever subscribed to that event. Screening fell back
to a recency heuristic. Dispatch opens rows; this closes them.

### The two touch dates

```
last_contacted   moves on the email_sent webhook — what actually went out
last_touched     the later of contacted/replied  (Attio formula)
next_eligible    last_touched + 90 days          (Attio formula)
```

An enrollment row means *enrolled*, not *emailed*. A lead sitting in Instantly's
queue for three weeks is accurately "not yet contacted" while still being
protected from double-enrolment.

---

## 9 · Queue refill  *(designed, not built)*

Flowchart tab 11. Closes the loop.

```
daily, before dispatch
  query Attio  next_eligible <= today     server-side, ~1.6s — never a scan
  drop  opted out / terminal status
  drop  no channel open at all
  drop  already queued, or enrollment still Active
  add   → CAMPAIGN QUEUE
```

Pure code, no agent, no capacity maths. Every drop is a fact.

It deliberately does **not** check whether someone has heard every angle — that
would require knowing which campaigns exist, and Notion owns that. Dispatch's
re-touch rule handles it.

Measured 2026-08-12: 48 people due, 1 re-queueable. The backlog isn't here yet —
`next_eligible` is `last_touched + 90d` and the Instantly backfill pushed the
wave to **late October, ~2,100/week**. The machine idles until then.

---

## 10 · Where it runs

```
ingest CLI          local, on demand when a lead list arrives
Lambda gtm-ingest   us-east-1 · python3.12 · 2GB · 15min · stdlib only, no deps
S3                  job state — uploads/<job>.csv, reports/<job>.json
Vercel              gtm-ingest.vercel.app — holds AWS creds + the passwords
Hive                the agent, the daily routine, the approval gates
```

The browser and Hive never reach AWS directly. Vercel checks the password and
invokes the Lambda, so the only way to reach the CRM writer is through a route
that already authenticated.

Two secrets, deliberately separate: `APP_PASSWORD` for the dispatch API,
`WEBHOOK_SECRET` for event ingress. A webhook URL gets pasted into third-party
dashboards and appears in their logs; leaking it must not expose dispatch.

**Everything is dry-run by default.** `Attio(dry_run=True)` is the constructor
default, `apply` defaults to false in the Lambda, the Vercel route and the CLI.
A caller who forgets gets a no-op, not a surprise mutation of 20,000 records.

---

## 11 · Invariants — the things that must not break

1. **Enrollment row before the push.** Reverse it and screening goes blind.
2. **Never `PUT /records?matching_attribute=`.** It clears every field you omit.
   Cost us data twice. `attio.py` exposes three named methods so the difference
   can't be forgotten.
3. **LinkedIn URLs keep `www.`** — all 277 sampled Attio records store
   `https://www.linkedin.com/...`. Canonicalising to a bare host makes every
   lookup miss and silently degrades the cascade to email-only.
4. **A bounce blocks the channel, not the person.**
5. **Match before create.** Domain is not a unique key; people have two emails.
6. **Facts in Attio, judgements in Notion.** If you're about to store a
   conclusion, store the input instead.
7. **Segment level for bulk, person level only where a row is worth it.**

---

## 12 · What's built and what isn't

| Stage | State |
|---|---|
| Ingest, stations 1–6 | **Built · deployed · applied to production** |
| Campaign queue | **Live** |
| Dispatch — prepare/execute | **Built · deployed · verified end to end** |
| Variables + missing-variable guard | **Built · deployed** |
| Event ingress — Instantly + Smartlead (2026-09-16, live path) | **Built · deployed · webhooks registered** |
| Queue refill | Designed (tab 11) |
| LinkedIn VIP lane | Designed (tab 8) |
| Deal auto-create on positive reply | Not started |

### To actually run it

> **Superseded, 2026-09-16.** Item 1 below is the pre-migration snapshot (8
> Instantly campaigns). Today there are 35 campaigns configured in Smartlead
> waiting on mailboxes from Jay, not on an Instantly assignment
> (`process/jay-mailbox-handoff.md`, `process/10-smartlead-migration.md`).

1. **Assign mailboxes** to the 8 Instantly campaigns — all currently have
   `email_list = []`, so nothing can send
2. **Wire Hive** — toolkit, account, agent, routine
   (`tools/ingest/docs/hive-gtm-hub-spec.md`)
3. **Run the enrich backfill** — 1,053 people at in-ICP companies have no role
   or seniority, which is what makes the sendable population ~11 today

---

## 13 · Where to read more

| File | What |
|---|---|
| `context/flowcharts.html` | 11 diagrams, one per stage — the visual source of truth |
| `tools/ingest/docs/ingest-flow.md` | Ingest spec: every decision rule, field-conflict policy, decisions log |
| `tools/ingest/docs/hive-dispatch-agent.md` | The contract with the Hive agent + the agent's runbook |
| `tools/ingest/docs/hive-gtm-hub-spec.md` | Handoff spec for the hive repo |
| `context/history/build-log.md` | What was built, when, and what it cost to learn |
| `CLAUDE.md` | Commands, module map, and the traps that will bite again |
