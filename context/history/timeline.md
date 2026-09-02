# The complete record — 2026-08-03 → 08-31

Everything that happened, consolidated from four session logs into one
chronological account. Written 2026-08-31; every state claim verified against
the live system that day.

**The whole thing in five lines:**

1. An outreach machine was **built and deployed** end to end — CSV in,
   personalised email out, events back. It works.
2. It has **nothing to work on**. The CRM holds ~11 sendable people.
3. Two sprints then measured the two ways to fill it — more **accounts**, or
   more **people at accounts we already hold**. Both produced hard numbers.
4. **Neither wrote a line of code.** Both stopped at the same
   measurement→build boundary.
5. **None of the last three weeks is committed to git**, and the first piece of
   evidence has already been lost.

Source documents: `status.md` (state after a gap) · `build-log.md` (what each
piece cost to learn) · `account-effort-timeline.md` (accounts, full arc) ·
`session-log-2026-08-13.md` (the account sprint day) ·
`session-log-contact-sourcing.md` (contacts) · `system.md` (architecture) ·
`flowcharts.html` (11 diagrams).

---

## 1 · The map

Three efforts. Confusing them is the main way to get lost.

| | **Outreach machine** | **Account layer** | **Contact layer** |
|---|---|---|---|
| When | 08-04 → 08-12 | 08-12 → 08-13 | 08-12 → 08-13 |
| Question | How does a lead become a sent email? | Where do in-ICP companies come from? | How do we get 10 people per account instead of 1.5? |
| Result | **Built · deployed · verified** | **Measured, nothing built** | **Measured, nothing built** |
| Spend | — | ~$3 | ~$3 |

They form a complete map of the problem: one machine and two supply lanes that
feed it. The machine is done. Both lanes are costed and unbuilt.

---

## 2 · Timeline

### 08-03 → 08-04 · Foundation

Migrated off Close. Pivoted the niche Solar → **Property Management**, driven by
the Rentwell deal and a TAM pass. Then made the CRM trustworthy enough to route
on:

- Instantly historical backfill — **61,606 messages, 37,440 people**
- `niche` + `sub_niche` → multi-select — **20,608 records**
- Niche classification — **8,386 companies, ~$12, 20 min, 84 parallel agents**.
  Multi-select because `kw.com` is Franchise *and* Brokerage; single-select was
  silently mislabelling dual-arm firms
- `do_not_contact` correction — **140 people freed**. They were blocked because
  their *email* bounced — a fact about an address, not a decision by a human.
  150 of them had live LinkedIn profiles

### 08-05 → 08-09 · Ingest, six stations

Built against a real 1,995-row scraper file, then applied to production.

```
1,980 people matched, 0 created        336 duplicate companies prevented
1,992 of 1,995 titles by lookup table  3 reached a model
245 alternate domains learned          18 refused as shared brand domains
```

Five silent bugs — none threw an error, each would have quietly written wrong
records: `csv.Sniffer` shredding 2,000 rows into 2,374 · stripping `www.` from
LinkedIn URLs killing every lookup · `c[eftoi]o` matching the "coo" inside
"coordinator" · the resolver cache never remembering misses · 3.2s/row
resolution (106 min/file) fixed with `preload()`.

### 08-10 · The three unblockers

- **Applied the pending writes.** Every run until then had been a dry run —
  which is why the Campaign queue list didn't exist. 7 created, 343 updated
- **crm@ BCC on all 21 campaigns**, every one previously empty. Then *proved* it
  with a live send: `Bcc` header stripped, real SMTP hops,
  `dkim=pass spf=pass arc=pass`. Also found Attio's forwarding address can't
  work for us — it only accepts mail from workspace users, and the 200+ sending
  mailboxes aren't
- **Disabled the Close-era n8n workflow** still routing positive replies into
  the CRM we'd left. JSON archived first

### 08-11 · Dispatch

`prepare` (queue → segment cards) and `execute` (routing → enrollment rows →
push). Verified live: 4 routed, split 2/2, out-of-ICP segment left queued, zero
writes in dry run.

**The design changed four times, every time because you rejected a stored
judgement in favour of a stored fact:**

1. Stored `size_band` → raw `employee_range` — *"that ICP can change, very
   frequently"*
2. Custom bands → Attio's own buckets — deleted a whole workstream
3. ICP gate in code → **no gate at all** — *"Notion is the decision layer"*
4. A `notion.py` client → **deleted**; it hard-wired a weekly-changing schema

The architecture in one line: **Attio holds facts · Notion holds decisions ·
Hive holds judgement · this repo holds plumbing.**

### 08-12 · Variables, event ingress — and the pivot to supply

**Variables**: every non-empty Attio fact rides to Instantly as a custom
variable. Measured live: **25 variables, none named anywhere in the code**. A
new personalisation idea is never a deploy.

**Event ingress**: 8 Instantly + 9 HeyReach webhooks. `campaign_completed` now
closes enrollment rows — *that event having nothing subscribed to it is exactly
how 10,118 rows got stuck at `Active`*.

Then the question changed: *how do we bring leads into the system?* A read-only
census of Attio — **20,988 companies, 37,444 people** — produced the number that
governs everything since:

```
PM companies held                    1,805
in ICP employee bands                  904
people at those accounts             1,337   = 1.48 per company
accounts holding exactly one person    662   = 73%
people with NO job title at all      1,019   of 1,337
classified people who are Owner/C-suite 280   of 284
Property Managers / Leasing / Maintenance  ZERO
already contacted                    1,298   = 97%
```

And the denominator was wrong: 301 of the 904 aren't residential PM.
**Comparable is 603 against a 6,724 TAM — 9% coverage, not 13%.**

### 08-12 → 08-13 · Two sprints in parallel

Both asked how to fill the machine. Both measured. Neither built.

---

## 3 · The account lane — measured

*Full arc in `account-effort-timeline.md`; sprint day in
`session-log-2026-08-13.md`.*

**Research** produced a 68-vendor catalogue and six source families. Two
licence findings mattered more than any price: **Google Maps is contractually
banned** for list-building (ToS §3.2.3), and **NARPM's directory prohibits
copying for solicitation**. Four vendors in current listicles are dead
(Persana, Koala, Datanyze, Proxycurl).

**Then the reframe that changed the plan** — nobody sells the 6,724; it's a
Census *count*, not a roster. So sources are commodity candidate mass, and
**the verification layer is the moat**: only a firm's own website can tell you
whether it's a third-party residential manager in band.

**The measured chain:**

| Link | Number |
|---|---|
| Registry firm → own domain | **68%** (95% CI 60–77) |
| ICP band present in SuperSearch | **100%** of known in-band firms |
| Credit → lead | **1.0 exact**, domain + verified email included |
| Lead → distinct company | ~0.9 |
| Company → clean ICP | **17.8%** (+12.2% borderline) |
| **Credits → verified ICP account** | **~6.3** |
| Net-new rate vs held base | ≥85% |

**Majority TAM coverage ≈ 1–2 months of Instantly credits already being paid
for**, under $150 of new cash.

Two findings worth keeping: **Rule 3 is the highest-value filter in the
system** — owner-operators plus commercial firms are **47%** of the pool, and a
title filter alone would have written Vornado and 20 Greystar-class operators
into Attio labelled "ICP." And **the `employeeCount` filter is silently ignored
by Instantly's API**, echoed back empty — size gating is entirely ours.

**Ready and unused: 16 verified ICP accounts** in
`supersearch_sample_classified.csv`. Zero have been imported. Coverage is still
9%.

---

## 4 · The contact lane — measured

*Full narrative in `session-log-contact-sourcing.md`.*

The other half of the same emptiness. You reframed the scope three times, and
the last move reorganised everything: **no emails** — the contract is
`first_name · last_name · job_title · company · linkedin_url`, with a separate
waterfall resolving addresses later. That demoted state licence rosters (they
carry no job title) and promoted roster/scrape routes.

**The bake-off** — Exa vs Apify, same 40 real accounts, scored strictly against
**29 target roles** (the 10 L0s dropped on your instruction):

| Arm | Band | Usable / company | Spend |
|---|---|---|---|
| Exa | 11-50 | **9.5** | |
| Exa | 51-250 | **18.2** | |
| Exa | all | **14.0** | **$2.92** |
| Apify | 11-50 | **12.8** | **$0.09** |
| **Union** | 11-50 | **15.4** | |

- **526 of 545 finds are net-new** — 3.5% already in Attio
- The two sources agree on 60% and each finds a distinct 40%. **Union beats
  either alone by 1.25×**
- Extrapolated to all 904 accounts: **~$66 with Exa alone**, ~$165 for both,
  against a need of 7,703 people

**The blocker that would have broken it:** 79% of in-ICP companies have the
domain string as their company *name* in Attio. Name-based search was dead on
arrival — the fix is joining on the LinkedIn company URL, which Attio holds for
892 of 904.

---

## 5 · Where I was wrong

Five corrections, each made by data rather than argument. The pattern is the
finding.

| I claimed | Measured | Why I was wrong |
|---|---|---|
| "Run the enrich backfill — the highest-value hour left" | Worth **~34 people**, not 1,053 | 1,019 of 1,337 have **no job title at all**. Nothing to enrich |
| "10 people per company is above the findability ceiling; expect 6–7" | **9.5 / 12.8 / 15.4** | Guessed at a ceiling instead of testing one |
| "Maintenance and finance — ~26,000 people with no good source" | ~2.1 per company from both arms | Assumed absence without querying |
| "Licence rosters are the largest, cheapest people source" | Emit **nothing usable** | They carry no job title |
| "Exa's benchmark doesn't cover this ICP" | 67–68% on-target | Read a benchmark instead of running one |

The account lane kept the same log. **Every estimate shrank when measured** —
coverage 13%→9%, registry lane "44 states"→3, sweep yield 1,800–2,700→800–1,500
— until Round 9's 68% became the first projection to survive contact with a
live system.

Two structural mistakes, both mid-effort: four "independent" approaches were
proposed when **three shared the LinkedIn substrate**; and vendors were
researched before checking assets already owned (the Instantly credits, the
Ample Leads mapping, Apify).

---

## 6 · What is live right now

Verified 2026-08-31 against running systems:

| Thing | State |
|---|---|
| Lambda `gtm-ingest` | **Active**, last modified 08-12 |
| Vercel `gtm-ingest.vercel.app` | **200** · `/api/health` 200 with key |
| Webhook endpoint | **Live** — 401 without the secret, processes events with it |
| Instantly webhooks | **8 registered, all active** |
| HeyReach webhooks | **9 registered** |
| Attio `campaign_queue` | **Exists, 10 entries** |
| Test suite | **14 passing** |

**Two things it is not.** Nothing has ever been *sent* — all 8 PM campaigns
still have `email_list = []` and sit in draft. And no Hive agent is calling the
tools, so the daily loop has never run.

### Not built

Queue refill (designed) · LinkedIn VIP lane (designed) · account classify
station · `supersearch` source mapping · contact finder station · first account
import · deal auto-create · HeyReach historical backfill.

Original 26-task list: **22 done.**

---

## 7 · The risk

**Everything since 2026-08-11 is uncommitted.**

```
last commit  2026-08-11
untracked    ingest/{dispatch,events,segment}.py · 4 Vercel routes
             16 docs · 4 evidence CSVs
modified     lambda_handler.py · deploy.sh · queue.py · run.py
             pipeline.py · test_ingest.py · flowcharts.html · _lambda.ts
```

The deployed Lambda runs code that exists **only on this laptop**. So do the 16
verified ICP accounts and every measurement above.

**This is not hypothetical.** The contact sprint's raw output — 811 scored
people, the 6.2 MB Exa response, the Attio census — lived in session scratch
and **has already been deleted**. Only the summary survives. It's $2.92 to
re-run, so the loss is cheap; the demonstration is not.

---

## 8 · What to do

**Me · 2 minutes**
1. **Commit everything.** Before anything else.

**You · ~15 minutes**
2. **Assign mailboxes** to the 8 PM campaigns — nothing can send until this
   happens. ~225 warmed accounts available, ~6 per campaign covers the volume
3. **Check Instantly billing** — on 08-31 the API showed 15,086 credits but
   null plan metadata. The account economics assume the 20k plan renews
4. **Subscribe to Data Axle's free PM dataset** in AWS Data Exchange —
   outstanding since 08-13

**Then one lane.** All three are independent; this is the real fork:

| Lane | What it does | Cost | Evidence |
|---|---|---|---|
| **Contacts** | 904 held accounts from 1.5 → ~14 people each | ~1 day + **$66–165** | Measured, unit economics |
| **Accounts** | Classify station + import; start moving 9% coverage | ~2 h + credits | Measured, 16 ready |
| **Sending** | Wire Hive, run the loop on what's queued | ~1 h | Deployed, idle |

**Sending is not the constraint** — ~1,840 emails/day of capacity against ~11
sendable people.

**Contacts is the strongest first move.** It is the cheapest, has measured unit
economics ($0.005 per usable person), works on accounts already in the CRM, and
lands people in the three departments every one of the 8 campaigns is written
for — where we currently hold **zero**. 904 × ~14 ≈ 12,000 leads.

Accounts is the strategically larger lane, but every new account arrives empty:
it needs the contacts station to be worth anything. Build contacts first, then
accounts feeds it.
