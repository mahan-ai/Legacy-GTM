# Build log — the GTM outreach system

What was built, what it measured, and what it cost to learn. Written
2026-08-12, covering the work from the Close→Attio migration onward.

Companion docs: `context/system.md` (how it works), `context/flowcharts.html` (11
diagrams).

**Score: 22 of the original 26 tasks done.**

---

## Foundation — 1–8

Everything here was finished before the dispatch work started. It's the layer
that made the rest possible: without a clean schema and classified companies,
there is nothing to segment on.

| # | Task | Outcome |
|---|---|---|
| 1 | Attio schema — companies, people, deals, signals | Done |
| 2 | Instantly historical backfill | **61,606 messages, 37,440 people** |
| 3 | `linkedin_activities` object + Person/Company tabs | Done |
| 4 | `campaign_enrollments` + channel, heyreach id | Done |
| 5 | `Last Touched` / `Next Eligible` formulas | Verified reading `last_contacted` |
| 6 | niche + sub_niche → multi-select | **20,608 records migrated** |
| 7 | Niche classification | **8,386 companies · ~$12 · 20 min · 84 parallel agents** |
| 8 | `do_not_contact` correction | **140 fixed**, 164 blocked → 24 |

### Why niche became a multi-select (7)

Single-select was silently mislabelling firms that run two lines of business.
`kw.com` is Franchise *and* Real Estate Brokerage; picking one loses the other.
372 companies ended up multi-niche, 366 with a genuine dual arm.

The classification uses **Attio's enriched company description, not the source
file's keywords.** Measured on 2,825 companies: source keywords mention both PM
and brokerage for 66% of real-estate firms; Attio descriptions do for 2%. Every
value carries an evidence sentence, so twenty accounts can be audited in a
minute instead of trusted blindly.

### Why the do_not_contact fix mattered (8)

140 people carried `do_not_contact` because their **email** bounced — a fact
about an address, not a wish expressed by a human. 150 of the blocked had
LinkedIn profiles and were reachable that day.

The fix set `email_verification = Invalid` instead, which blocks the email
channel and leaves LinkedIn open. Deliberately **not** touched: 22
"Replied - negative" and 2 "Unsubscribed" — signals a human actually gave us.
Previous values were written to `fix_blocked_log.json` before any change, so a
bad run was reversible from disk rather than from memory.

---

## Ingest — 9–16

Six stations, built and tested against a real 1,995-row scraper file, then
applied to production.

| # | Station | Measured on the real file |
|---|---|---|
| 9 | Map + clean | 2,000 rows → 1,995 kept |
| 10 | Resolve person | **1,980 matched, 0 created** |
| 11 | Resolve company | **prevented 336 duplicates** |
| 12 | Enrich | **1,992 of 1,995 by lookup table, 3 to a model** |
| 13 | Screen | Routes around 10,118 dirty enrollment rows |
| 14 | Write | Merge-safe; 245 alternate domains learned, 18 refused |
| 15 | Queue | Campaign queue list **now live** |
| 16 | UI + Lambda + S3 | Deployed |

### The bugs this stage found — every one silent

None of these threw an error. Each would have quietly produced wrong records.

**`csv.Sniffer` returned `doublequote=False`** on a real Ample Leads export,
shredding every quoted description field: 2,000 rows parsed as 2,374, columns
slid sideways, and 108 rows arrived with an English word where the email should
be. Fix: sniff the delimiter only.

**Stripping `www.` from LinkedIn URLs killed the whole cascade.** All 277 URLs
sampled from Attio store `https://www.linkedin.com/...`. Canonicalising to a
bare host made every lookup miss, silently degrading matching to email-only —
which is how a duplicate person had been created earlier.

**`c[eftoi]o` matched the "coo" inside "coordinator"**, so every Leasing
Coordinator was classified as an executive. Widening it to `c[a-z]{1,3}o` then
swallowed "cargo" and "condo". Fixed with a literal list of the acronyms. Both
directions are now regression tests.

**The resolver cache never remembered misses.** `dict.get(k) is None` re-queried
every unmatched key forever. Fixed with a `_MISS` sentinel.

**Resolution took 3.2s/row** — 106 minutes on a 2,000-row file. Fixed with
`preload()`: index the whole CRM once (~85 calls, ~90s), then resolve in memory.

**336 phantom company creates.** "Domain is the unique key" doesn't survive real
data — on a list already ingested, 336 companies looked new purely because the
scraper reported a different domain than Attio stored (`ahtreit.com` vs
`ashfordinc.com`). Fixed with a second resolution tier: the matched person's
existing employer.

### AI classification — the economics

Every classifier runs a deterministic table first. On the real file that meant
**1,992 of 1,995 titles resolved with zero network calls.** Paying per row for
an answer a regex already knows is the thing to avoid.

Niche deliberately does **not** use the cheap tier. Benchmarked against 8,386
companies already classified by Sonnet:

| Model | Agreement |
|---|---|
| qwen3.7-flash | 79% |
| qwen3-30b-a3b | 64% |
| gemma-3-12b | 33% |

All three fail the same way — one value where two apply. Multi-value detection
is the entire reason `niche` became a multi-select, and a cheap model silently
reverts it. Seniority is different (one value from a five-item list), so that
runs on the cheap tier.

---

## The three that unblocked sending — 17, 18, 19

All three closed on 2026-08-10.

### 17 · Apply the pending changes

Every run until then had been a dry run, which is why the Campaign queue list
didn't exist. Applied to production:

```
companies  3 created · 161 updated · 1,830 unchanged
people     4 created · 182 updated · 1,798 unchanged · 10 held for review
filled     182 role_type · 177 seniority · 167 job_title · 161 source_list
failures   1 — a domain uniqueness conflict (the guardrail working)
```

### 18 · crm@ BCC in Instantly — and proving it

Set `bcc_list = ["crm@naironai.com"]` on **all 21 campaigns**. Every one was
empty. The 12 paused legacy campaigns were included deliberately, so nobody can
resume one and send un-logged.

Then actually tested it, because the path had never run — all 61,606 messages
in crm@ arrived via the Gmail API backfill, not one over SMTP. A one-lead
campaign to an owned mailbox produced:

```
To           lukaeric.v@naironaihub.com
Bcc header   ABSENT — Instantly stripped it correctly
Delivered-To crm@naironai.com
Received[1]  outbound.protection.outlook.com → mx.google.com   ← real SMTP
Auth-Results dkim=pass · spf=pass · arc=pass
Spam         0
```

**Deliverability answer, with the mechanism:** BCC lives in the SMTP envelope
(`RCPT TO`), not the delivered message. The prospect's server never sees the
address, so their spam filter cannot score it. Authentication is unaffected —
SPF checks the envelope sender, DKIM signs the body, DMARC checks `From:`
alignment; adding an envelope *recipient* is orthogonal to all three. The
prospect still sees themselves in `To:` with fully personalised content, so
none of the usual "BCC is bad" signals (no visible recipient, identical content
fingerprint, shared Message-ID) apply.

The one real risk is crm@ bouncing, which would charge a bounce to the sending
mailbox. Measured: Google Workspace, 0 in Spam, ~2.2 GB/year projected against
a 2 TB pool. Not a realistic failure mode.

Also discovered: Attio's forwarding address (`nairon-ai@attio.email`) **cannot**
be used — it only accepts mail from addresses associated with a workspace user,
and the 200+ sending mailboxes aren't. The crm@ mailbox-sync route is the only
one that works at that mailbox count.

### 19 · Disable the Close-era n8n workflow

`kgY7wKAprZ93UuFK` — "Instantly Positive → Close" — was still active and still
routing positive replies into a CRM migrated away from on 2026-08-03. All three
Close-era workflows are now inactive. The full JSON was archived to
`docs/n8n-archive/` first, so the change is reversible and the Attio rebuild has
a spec.

---

## Dispatch — 20

Built, deployed and verified end to end on 2026-08-11.

```
POST /api/dispatch-prepare  → segment cards
POST /api/dispatch-execute  → enrollment rows + Instantly push + report
```

Verified live against production, dry run:

```
routed 4          split 2/2 across two campaigns          ← even A/B
unrouted          the 10K-50K segment, still queued       ← state, not exclusion
unknown ids       none — both validated against Instantly
pushed 0          dry run suppressed every write
```

### The design arguments that shaped it

The design changed four times, each time because a stored judgement was
replaced by a stored fact.

**Stored `size_band` → raw `employee_range`.** The first design bucketed
companies into the ICP's bands. Rejected: *"that ICP can change, very
frequently — we like to test different ICPs with different campaigns."* Storing
a band bakes today's strategy into the CRM.

**Custom bands → Attio's own buckets.** Rather than add a numeric
`employee_count` and backfill 1,805 companies, the ICP definition moved to
Attio's existing `employee_range` (`11-50`, `51-250`). This deleted an entire
workstream. 8 ICPs, 16 Notion campaigns and 8 Instantly campaigns were renamed
to `11-250` to match.

**ICP gate in code → no gate at all.** The next version filtered the queue to
in-ICP people. Rejected: *"I don't want this dispatch system to gate us. Notion
is the decision layer."* Now "no campaign matched" is a **state** — the person
stays queued, and the day a 500+ campaign is written in Notion they route with
no deploy.

**A Notion client in this repo → none.** A `notion.py` module was written to
read the campaign registry, then deleted: it hard-wired a schema that changes
weekly and contained `LIVE_STATUSES = ("Planning", "Active")` — code deciding
what "live" means, again. The agent reads Notion itself; the only contract is an
Instantly campaign id.

### Measured facts that settled arguments

- **Capacity is not the constraint at the email layer.** 225 sending accounts,
  ~1,840 emails/day. At 2–4 emails per contact that's ~613 new contacts/day.
- **Segment collapse is real.** 286 queued people → 6 segments (~50:1).
- **8 of 16 campaigns are dispatchable** — the L1 mirrors exist in Notion but
  have no copy and no Instantly campaign.
- **All 8 live campaigns have `email_list = []`.** Zero sending accounts
  assigned. Dispatch could route perfectly and nothing would send. Still open.

---

## Variables — 30

Every non-empty Attio fact now rides to Instantly as a `custom_variable`.
Measured on a live queued lead: **25 variables**, none of them named in code.

```
{{seniority}}                  C-suite
{{job_title}}                  Evp/COO
{{company_employee_range}}     11-50
{{company_primary_location}}   Bethesda
{{company_estimated_arr_usd}}  $1M-$10M
… 20 more
```

Plus the **missing-variable guard**: a campaign declares Required variables in
Notion, the agent carries them into the routing table, and `execute()` holds any
lead short of one — counted, still queued, routed the day the fact arrives.

### Two defects the e2e test file caught immediately

A 20-row test file was built where **every row has a job**, including the ones
designed to fail (role account, in-batch duplicate, LinkedIn-only, out-of-ICP,
missing city, a title only a model can classify). Real PM domains from Attio, so
company resolution matches instead of creating.

First dry run found two real bugs:

**Dry-run segment preview was blank.** Every segment read
`no-seniority / no-role` despite Station 3 classifying 18/18 — in a dry run
`write_person()` returns `None` for a new person, so the segment was read off
nothing. You couldn't preview segments for a genuinely new list, which is
exactly when you'd want to.

**Two segment definitions had drifted.** `queue.py` and `dispatch.py` each had
their own, and they already disagreed — one carried `employee_range`, the other
didn't. Both now delegate to `tools/ingest/segment.py`.

Confirmed fixed on the same file:

```
before   5  Property Management / PM - General / no-seniority / no-role
after    2  Property Management / PM - General / 51-250 / C-suite / Operations
```

---

## Event ingress — 21, 22

Built and live on 2026-08-12, both providers.

```
Instantly   8 webhooks registered, all active
HeyReach    9 webhooks registered
endpoint    POST /api/webhook?source=…&k=…
```

`campaign_completed` now closes enrollment rows. **That event having nothing
subscribed to it is exactly how 10,118 rows got stuck at `Active`** — dispatch
opens them, this closes them.

### Three things the build caught

**The handler was paging 37k enrollment rows per webhook.** Fatal for something
that has to answer in seconds. An Attio record-reference filter must name its
field: `{"person": id}` is rejected outright, `{"person": {"target_record_id":
id}}` works. Minutes → 1.4s.

**Both HeyReach reply variants got registered**, which duplicates every first
reply. Their delete requires a deactivate step whose shape isn't in the public
docs; after four attempts I stopped guessing and **put the guard in the handler
instead** — their dashboard can re-add a webhook in two clicks, but code can't
drift.

**Case mismatch.** Webhooks were registered `UPPERCASE`, the docs list them
lowercase. Every LinkedIn event would have silently fallen through as
unrecognised. Both providers are now normalised at the door.

14 tests, all green, each one locking a real failure mode.

---

## Still open

| # | Part | Owner |
|---|---|---|
| 32 | **Assign mailboxes** to the 8 campaigns — all have `email_list = []` | **Luka, 5 min** |
| 31 | **Wire Hive** — toolkit, account, agent, routine (`hive-gtm-hub-spec.md`) | **Luka, ~1 hr** |
| 28 | **Enrich backfill** — 1,053 people at in-ICP companies have no role/seniority | Me, ~1 hr |
| 23 | Queue refill | Designed (tab 11) |
| — | LinkedIn VIP lane | Designed (tab 8) |
| 24 | 10,118 stuck enrollments | **Now a one-off backfill** — the closer exists |
| 25 | Deal auto-create on positive reply | Not started |
| 26 | HeyReach historical backfill | Not started |
| 29 | Source the l1/l2 personas | Not started |

### The number that matters most

Of 1,337 people at in-ICP Property Management companies, **79% have no role or
seniority at all**, and every single one that *is* classified is an owner or
executive — the one persona explicitly stripped of campaigns.

The sendable population today is roughly **11 people**.

Two different problems wear that one coat. The **enrichment gap** is cheap to
close — the lookup table resolved 1,992 of 1,995 titles with no model calls, so
running it over the 1,053 is an afternoon. The **sourcing gap** is not:
coordinators, managers and supervisors were never scraped, and no amount of
enrichment conjures them.

Until the backfill runs, nobody can say which one it is — and they need
completely different responses. That's the single highest-value hour left.

---

## September — sending, and the defects sending revealed

Written 2026-09-09. The August log ends with a machine that had never sent.
These are the pieces built once it did, and what each cost to learn.

### 33 · The step-delay semantics — two campaigns burned

Instantly's step `delay` means **"days to wait AFTER this step"**. The MCP
schema documents it as "before", and that is wrong. A 3-step sequence built
`[0, 3, 5]` sends steps 1 and 2 about twenty minutes apart and the breakup on
day 3. The correct shape for invite → 3d → context → 5d → breakup is
`[3, 5, 0]`.

Cost: every lead in podcast batch 2 and all four advisor leads received a
follow-up before they could have read the first email. Nothing errored, no
counter looked wrong, and it took a second session reading raw send timestamps
to see it.

**The general lesson, which is the third instance of it in this repo:** a
vendor field whose meaning is documented but not enforced needs a *seed test*,
not a careful read. Every new sequence now gets one send to a seed address
before any real lead enters.

### 34 · `bcc_list`, and the counter that lies

The BCC field is `bcc_list` (an array). The campaign object also carries a
legacy `bcc` key that is always null; PATCHing it either 500s or silently
no-ops. Without `bcc_list`, sends never reach Attio's email sync — while
enrollment counters keep advancing, because those come from webhooks. The gap
is invisible until a human opens the Emails tab.

**Lesson:** when two systems report the same thing by different paths, a
disagreement between them is the only cheap detector. Pre-flight now asserts
the BCC directly rather than trusting the counters.

### 35 · Cross-lane double enrollment — the architectural one

Three people were dispatched into the podcast and advisor campaigns within 26
minutes and received four emails in under an hour. Attio's enrollment history
blocks re-entry into the same **use case** (last token of the campaign name).
It worked exactly as designed. It simply had no way to know another lane
existed.

This was not fixable inside the enrollment model, because every lane writes its
own history and reads only its own. The fix had to test the shared substrate:
**does Instantly already hold this email in any campaign?**

**Lesson:** memory that lives in one lane cannot enforce a constraint that
spans lanes. Check the place the constraint actually binds.

### 36 · `preflight.py` — refuse before, not repair after

371 lines, built by a 28-agent workflow, running inside **every**
`dispatch execute` (dry run and apply alike). Six campaign checks and six lead
checks, written as pure judges over already-fetched facts so all of it is
unit-testable with no network.

The design decision worth keeping: **refusal is per target, never global.** A
failing campaign receives nobody and its segments stay queued for the next run;
a failing lead is held and named in the report; a lead Instantly already holds
is dequeued rather than pushed. A batch is never abandoned because one row is
bad, and nothing is silently dropped.

Every defect in 33, 34 and 35 is now one of those checks.

### 37 · Size-aware reads — 10 minutes to 2

Dispatch was walking the whole people and companies objects — ~38,000 records —
to serve a queue of a few hundred. Reads now scale with the work:

- `attio.by_ids()` — `$or` batches of 100. (`record_id $in` is rejected above
  200 values; `$or` is not.)
- `attio.referencing()` — enrollment history filtered server-side on the person
  reference, for routed people only.
- Ingest preloads the CRM only above **200 rows**; below that every row
  resolves on the live path with identical results.

Measured: ingest 10 rows **113 s**, `prepare` **94 s**, pre-flight plus
`execute` **116 s**. The whole Attio→Instantly leg now runs in the foreground.

### 38 · Personal-name components need PATCH

Attio stores a bare full-name string into `first_name` as well, so dispatch
pushed "Mitch Walters" as the first name and real emails opened
"Mitch Walters,". The rule: `name: [{first_name, last_name, full_name}]`
applies via **PATCH**, `full_name` is required, and the identical body sent via
PUT is accepted and silently ignored.

`write.py` now writes components on create and routes updates through the
PATCH. Backfilled across 1,038 people.

**Lesson:** "accepted" is not "applied". An API that returns 200 for a no-op
needs a read-back on the first write, not on the hundredth.

### 39 · What a researched hook actually costs

Token accounting across two batches, taken from the session transcripts:

| | Per batch of 10–15 |
|---|---|
| Tokens processed | ~43M |
| Output tokens | ~195k |
| Per finished hook | ~100k processed |
| Share spent by the **orchestrating session** | **~two thirds** |

The Sonnet research agents are a third of the cost. The expensive part is the
main session re-reading a ~900k context on every turn while it babysits
per-lead work. And the 182 Exa searches those agents ran collapse to **six
query shapes**, so the "adaptive" research is mostly a fixed recipe.

**Lesson, and the design of `tools/research/`:** put the recipe in a script,
give the model only the judgement, and never let the orchestrator hold the
per-item loop. Projected ~5k tokens per hook.

---

## Still open — 2026-09-09

| Part | State |
|---|---|
| **`tools/planner/`** — daily order → filled batch → restock | Designed, blocked on 3 product questions (`status.md` §6) |
| **`tools/research/`** — five-station cheap hook pipeline | Designed |
| Account restock from ICP accounts with no free person | Designed |
| Mailboxes on the 8 sales campaigns | Still `email_list = []` |
| Wire Hive | Specced, never registered |
| Deal auto-create on positive reply | Not started |
| HeyReach historical backfill | Not started |

### The number that matters most, now

Of 2,174 people at ICP-size PM companies, **782 are free and verified — and 14
of them are L3 or L4**, against a daily plan asking for 200. The August version
of this section said the sendable population was ~11 people and the question
was enrichment versus sourcing. Enrichment is now done and the answer was
sourcing. The same question has simply moved up a level: we hold plenty of
property managers and almost no owners, and only the owners qualify for the
lanes that need a researched hook.

---

## The outbound loop and the Smartlead migration, 09-14 → 09-16

Six work packages built the daily-sending machine (WP1-WP9), then a live push
was refused outright by Instantly's plan limits and six more work packages
(WP10-WP15) rebuilt the entire sending layer on Smartlead, in code, in about
one day. Written 2026-09-16 from `loop-ledger.md`, `10-smartlead-migration.md`,
and the git log.

### 40 · `provider.py` - one `SendingProvider` Protocol behind every campaign write

Every place `dispatch.py`, `preflight.py`, `instantly_setup.py`, and
`campaign_reconcile.py` talked to Instantly directly now goes through a
Protocol, with `InstantlyProvider` as the first implementation and zero
behaviour change proven by a parity dry run matching the pre-refactor report
field for field. `SENDING_PROVIDER` in `.env` selects the implementation.

Tests: `test_provider.py`, 59 tests. Commit `c8ed03a`.

### 41 · `smartlead.py` - the second provider, and the delay inversion caught before it shipped

The whole `SendingProvider` surface against Smartlead's API: exponential
backoff on 429, the assembled campaign object, the account-level BCC, and
critically the **delay inversion** - Smartlead's delay is measured before a
step, the reverse of Instantly's after - the exact class of bug that had
double-sent both September campaigns. A live smoke campaign resolved 8 of 14
open questions about Smartlead's self-contradicting docs (rename endpoint,
delay direction, custom-field cap, rate limits). A later probe on a
throwaway campaign proved multi-variant steps write as `seq_variants` with
`variant_distribution_type: MANUAL_EQUAL`, not the GET field name
(`sequence_variants`) tried first.

Tests: `test_smartlead.py`, 38 tests (grew from an initial 33 as the variant
and lead-cap fixes landed). Commits `6a495b9`, `0cf193d`, `465b617`.

### 42 · `copy_doc.py` - parsing the 35-campaign copy doc into a write payload

New module that reads `campaign-copy-review-2026-09-15.md` (35 sections, one
per campaign, verbatim copy plus config) into the structure
`campaign_reconcile.py` writes to Smartlead, so the campaign content itself
never gets retyped by hand.

Tests: 56 tests. Commit `3c020a6`.

### 43 · `campaign_reconcile.py` - the Smartlead path, a routing verdict, and adopt-by-name

Extended with a `--provider smartlead` path covering copy, match, apply,
check, and orphan stages. Two defects found live and fixed in sequence: the
first apply run created all 35 campaigns then failed every schedule write on
a missing `days_of_the_week` field, leaving 35 real campaigns with no id
written back; the fix added the field and a **match-by-name adopt path**
(`match:adopted_by_name`) so the next apply adopts those 35 instead of
creating 35 more, stopping only on an ambiguous double match. The tool now
also reports two separate verdicts instead of one: **routing** (id in the
tab, campaign exists, exact name, copy per variant, required vars) and
**configured** (senders, BCC, plain text) - so "35 of 35 routed" and "0 of 35
configured because there are no mailboxes yet" can both be true and both be
reported honestly.

Tests: selftest 223 ok (grew from 172 at first Smartlead-path commit, then
189 after the variant fix). Commits `3c020a6`, `2462eeb`, `eaa31d8`,
`e4c4a6d`, `cdfc009`.

### 44 · `fleet.py` - connect, warm, pool, BCC, stagger, provider-neutral

New module for mailbox operations: OAuth connect for M365/Google, SMTP
connect for the rest, warmup status, the shared-pool assignment across all 35
campaigns, BCC to `crm@naironai.com`, and staggered per-campaign start times.
`instantly_setup.py` gained a `--provider smartlead` mode that calls it. Live
against Smartlead's 0 mailboxes, every campaign stops cleanly at
`setup:no_active_senders` rather than half-configuring.

Tests: 31 tests, selftest 173 ok. Commit `fc4a013`.

### 45 · Webhooks: the Lambda route, `sweep_completed.py`, and `webhook.ts` gain a second source

`events.py` and the Lambda handler gained a Smartlead event map (normalising
three separate vocabularies into one), HMAC-SHA256 verification when a
signing secret exists (token-only otherwise, flagged rather than silently
unverified), and `X-Request-Id` as the dedupe key against replay. A new
`sweep_completed.py` closes campaigns deterministically on a 14-day cooldown,
since Smartlead has no `campaign_completed` event to listen for. The Lambda's
own Function URL turned out to be blocked account-wide (403
`AccessDeniedException` before the function ever runs, confirmed against a
working SigV4 call); `tools/web-uploader/api/webhook.ts` on Vercel became the
ingress instead, exactly like the existing Instantly/HeyReach routes, smoke
4/4 through the real proxy URL.

Tests: `events.py --selftest` and `sweep_completed.py --selftest`, both
green (no total test count stated); live route smoke 4/4. Commits `10b9d50`,
`f36a18f`, `7293e09`.

### 46 · Schema additions - three provider fields and one new outcome

`campaign_enrollments` gained `smartlead_campaign_id`, `smartlead_lead_id`,
and `provider` (instantly / smartlead / heyreach), all create-only against
production Attio, plus a `Never sent` option on the existing `outcome`
select (needed once a failed push had to be closeable without ever having
sent an email).

Tests: `test_schema.py`, 36 tests; `schema check` reached 12/12 attributes,
26/26 options. Commits `90a25da` (the first three attributes), `f3dc4e9`
(`Never sent`).

### 47 · Dispatch - provider fields on push, rollback on failure, and the pilot cap

Three changes to `dispatch.py` in sequence. First, every push now writes the
provider's own campaign and lead ids onto the enrollment row instead of only
Instantly's. Second, and the more load-bearing fix: when a provider push
fails **after** the enrollment row was already written, `Dispatcher` now
compensates inside the same run rather than leaving a phantom row - the
enrollment closes as `Never sent` and the company's prior sweep state is
restored unless someone else at that company was pushed (`push:rolled_back`
/ `push:rollback_failed`). Third, `--max-push N` caps a run to the first N
routable leads in routing order for the pilot; the rest stop
`dispatch:pilot_cap` and stay queued, identity intact.

Tests: ingest suite 202 (covers the rollback path), plus 5 dedicated cap
tests for `--max-push`. Commits `f3dc4e9`, `b1dfd4b`.

### 48 · `enrollment_repair.py` - cleaning up after a push that never should have counted

New module, built specifically to undo the damage from the 09-15 Instantly
push that Instantly refused end to end: it closes the 55 stuck enrollments as
`Never sent` and releases the companies whose `sweep_state` had wrongly
advanced, in a crash-safe, ledgered, idempotent way (the first run crashed
on an Attio 400 clearing `next_sweep`; the tool now persists a report even on
an interrupted run, and a second run resumes cleanly).

Tests: 37 selftest checks. Commit `1482bab`.

### 49 · `cutover.py` - the go checklist as a tool, not a memory

New module, `python3 -m tools.ingest.cutover`, that evaluates ten live items
against the real state of `.env`, Attio, and Smartlead (provider flag set,
schema present, webhook live, fleet mailboxes pool-ready, `SLACK_WEBHOOK_URL`
set, the go line itself recorded) and prints who each open item is blocked
on. Read-only; `--strict` exits 1 while go is false.

No unit test count stated in the ledger; proven live against the real
account, persisting a ledgered report each run. Commit `014a324`.

### 50 · `account_state.py` - a `Never sent` enrollment counts for nothing

`account_view()` derives a company's sweep state (Available, In sequence,
Engaged, Cooling) from its enrollment history; without this fix, the 22
cohort accounts closed by the repair above would have stayed locked out
until the ordinary 7-day window passed on its own, even though no email was
ever sent to them. An enrollment with `outcome = Never sent` now contributes
nothing to that computation.

Tests: 12 tests. Commit `9406cab`.

### 51 · Planner fill rule - `tried_use_cases` ignores `Never sent` too

The same blind spot existed one layer up: the planner's fill stage was
reading `Never sent` enrollments as evidence a use case had already been
tried for that person, so it would never re-offer them a lane. Fixed
alongside the account-state rule; the cohort re-plans to the WP8 baseline
(25 accounts, 100 filled, 82 routed) once both fixes landed.

Tests: proven against the planner suite (spine 35, accounts_fill 25,
route_run 19, loop 25 - no count specific to this one rule stated in the
ledger). Commit `03a3c0d`.

### 52 · `workflows/daily-loop.js` - cohort mode, activation through the provider, and the pilot arg

The operator's own script gained `--cohort` (one exact batch of accounts,
then stop), activation of campaigns routed through the provider layer rather
than hardcoded to Instantly, and a `max_push` argument matching dispatch's
new pilot cap.

No unit test module (it is the operator's workflow script, not a library);
proven by repeated dry runs through the real `workflows/*.js` harness,
most recently the cancelled dry e2e on the cohort (`wf_e9a1dcec-7b2`).
Commit `0df882d`.

### 53 · `deploy.sh` - the environment-variable bug that forced a manual deploy

The `--environment Variables={...}` shorthand breaks silently on any value
containing an `=` character, which the Instantly API key's base64 padding
does; the WP14 Lambda deploy that carried the Smartlead and Slack env had to
be run by hand with `--environment file://env.json` instead. `deploy.sh`
itself needs the same fix, tracked as an open WP15 item.

No test module (an ops script); the workaround was proven by the live deploy
it shipped. Commit `f36a18f` (env-carrying change), fix tracked, not yet
landed in the script itself.
