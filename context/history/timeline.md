# The complete record — 2026-08-03 → 09-09

Everything that happened, consolidated from the session logs into one
chronological account. Sections 1–8 were written 2026-08-31 and describe the
state on that day. **Section 9 carries the story forward through September**;
where the two disagree, September wins. **10-15 and 10-16 are at the end**
(09-17 → 10-14 is not consolidated here yet; its sources are listed there).

**The whole thing in six lines:**

1. An outreach machine was **built and deployed** end to end — CSV in,
   personalised email out, events back. It works.
2. It had **nothing to work on**. On 08-31 the CRM held ~11 sendable people.
3. Two sprints measured the two ways to fill it — more **accounts**, or more
   **people at accounts we already hold**. Both produced hard numbers and
   neither wrote code.
4. **September filled it**: a TAM mass pull plus a classification swarm added
   1,033 verified ICP accounts, and owner-operators joined the ICP.
5. **September sent through it**, broke it twice in instructive ways, and
   rebuilt dispatch around a pre-flight gate that makes both breaks impossible.
6. The constraint has moved off sending entirely. It is now **research cost per
   hook** and **the thinness of the L3/L4 pool**.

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

> **Historical.** Sections 6–8 record the 08-31 state and are kept as the
> snapshot the September work started from. For current state read
> `status.md`, and for what changed read section 9 below.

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

---

# 9 · September — supply, first sends, and the rebuild

Written 2026-09-09, verified against Attio and Instantly that day. Full detail
in `session-log-2026-09.md`; this is the chronology.

## 09-01 → 09-02 · The TAM mass pull

The August fork (accounts lane vs contacts lane) was resolved by doing the
accounts lane in one purchase instead of a crawl. An Instantly SuperSearch mass
pull over the 10–250-employee band, one lead per company, then a Sonnet swarm
classifying company websites into `third_party_pm` / `owner_operator` /
`review`. **1,033 verified ICP accounts imported** to Attio.

**The ICP itself changed here.** Owner-operators had been excluded as "not a PM
company". They manage their own doors and carry the same leasing, maintenance
and reporting work, so they are in — as a `sub_niche`, not as a separate niche.
Only the owner-facing use cases don't apply. A 50-firm site study on 09-06
confirmed the operator model is discoverable from a website in 44 of 50 cases,
which retired the old `PM-General` bucket as classifier laziness.

Two parallel account lanes left evidence in `context/research/data/`: an APM
directory sweep (1,082 rows) and two Google Maps waves (612 + 4,397 rows). The
Maps lesson is its **55% not-PM rate** — cheap source, mandatory classification.

## 09-03 → 09-07 · Lanes, levels, and the copy system

Three lanes were defined over the same accounts, split by seniority:
podcast and mentorship for L3/L4 (personalised, one researched artifact each),
content advice for L1/L2 (volume, theme-level). `target_level` L1–L4 was added
to people and enriched regex-first from job titles; Regional Property Manager
was re-levelled L3 → L2 on Luka's correction.

The copy system settled into three skills outside the repo: `human-copy`
(voice, AI-tell ban list), `outreach-hooks` (the hook method, 19 calibration
hooks, angle diversity, the no-company-names frame rule, generalized-topic
anatomy) and `google-docs-crm` (writing Docs and Sheets as crm@).

**The rule that cost three rewrite rounds to find:** the specific artifact is
for *choosing* the person, not for *saying* to them. Naming their company reads
as surveillance and lowers the frame. Batch 4 later passed review with zero
rewrites because the skill had absorbed those rounds.

Batches: podcast batch 2 (10, Sep 3), batch 3 (10, Sep 7), advisor batch 1
(4, Sep 7).

## 09-07 → 09-08 · Two silent defects

**Step delays.** Instantly's step `delay` means *days to wait after this step*,
not before it — the MCP schema says "before" and is wrong. Campaigns built
`[0, 3, 5]` sent steps 1 and 2 twenty minutes apart and the breakup on day 3.
Corrected to `[3, 5, 0]`. Alongside it: the BCC field is `bcc_list`, not the
legacy `bcc` key, and without it sends never reach Attio's email sync while
enrollment counters keep moving — invisible until someone opens the Emails tab.

**Cross-lane double enrollment.** Three people were dispatched into both the
podcast and advisor campaigns inside 26 minutes and received four emails in
under an hour. Attio's enrollment history blocks re-entry into the same *use
case*; it had no knowledge of the other lane. The fix had to check Instantly
membership itself.

Both were caught by parallel sessions, not by the session that sent.

## 09-08 · The rebuild

A 28-agent workflow (design panel → judge → two implementers → three-lens
review → adversarial refutation → fix → gate) produced:

- **`preflight.py`**, running inside every `dispatch execute`. Campaign checks
  (exists, status, delays, `bcc_list`, senders, copy) and lead checks (verified
  email, single first name, one per company, **not already in any Instantly
  campaign**, ICP, hook present). Refusal is per target; the CLI exits 1.
- **Size-aware reads.** `attio.by_ids()` and `attio.referencing()` read only
  what the queue names, in `$or` batches of 100. Ingest preloads the CRM only
  above 200 rows.
- **Name components on create**, via PATCH with `full_name` required — the same
  body over PUT is accepted and silently ignored, which is how "Mitch Walters,"
  opened real emails. Backfilled over 1,038 people.

Plus the ICP gate (`qualify.py` + `icp.json`) from a parallel session, whose
sweeps removed 597 out-of-band queue entries.

## 09-08 · Batch 4, the end-to-end proof

Ten L4 owners through the whole chain with **zero post-push fixes**. Ingest
113 s, prepare 94 s, pre-flight plus execute 116 s — against ~25 minutes of
detached runs and three next-day defects on batch 3. Pre-flight passed all six
campaign checks and held nobody.

## 09-09 · Measuring the next constraint

Token accounting from the transcripts showed a researched hook costs ~100k
tokens, and that **two thirds of a batch's tokens are the orchestrating session
re-reading its own ~900k context** — not the Sonnet researchers. The 182 Exa
searches those agents ran collapse to six query shapes.

A supply snapshot the same day found 1,893 ICP-size PM companies, 2,174 people,
782 free and verified — but only **14 of them L3 or L4**, against a daily plan
that asks for 200. Both a cheap research pipeline (`tools/research/`) and a
daily planner with an account-restock step (`tools/planner/`) are designed and
unbuilt, blocked on three product questions in `status.md` §6.

## 09-10→13 · Mid-metro tranche 1, and the yield curve shows itself

Seven mid-metros (Austin, Orlando, Las Vegas, Seattle, San Diego, Nashville,
Raleigh) through the full chain: 4,200 places pulled for $16.71 — every metro
maxed the 600-place cap — 3,001 fresh after dedupe (71% net-new), classified
by five 25-agent swarm waves (~10.5M tokens), **587 new in-ICP accounts, 968
PM-space companies imported and stamped in Attio, zero stamp errors**.

The run survived three infrastructure failures without losing a dollar or a
row: a full disk mid-pull (the in-flight Vegas run was recovered server-side
from Apify by run id), a purged scratchpad that ate every script (rebuilt from
the repo dataset and by reading the stamp schema off live Attio records), and
an Attio 400 wall — `niche`/`sub_niche` are multi-selects and demand arrays.

The signal worth keeping: **mid-metro yield is ~20% of fresh domains, half the
mega-metro pilot's 47%**. Vegas and Nashville slices ran thick with realtors,
vendors, and single-community apartment sites. 715 domains (24%) bounced as
unreachable — mostly Cloudflare — a browser-retry pool that's still unspent.
Dataset of record: `research/data/tam-maps-tranche1-2026-09-09.csv`.

## 09-14 · The outbound loop, decided in one sitting and built the same day

- Luka's grill answered every open question (lane volume, the account/reply/
  slice rules, vendor spend, swarm authority) in one sitting; folded into the
  build plan and committed together (`bc16cd5`).
- The loop ledger was created as the build loop's memory outside any session,
  the thing every step reads before acting and appends after (`d5cbf73`);
  work-package specs for waves 2 and 3 followed (`2288e61`).
- Wave 1 shipped in parallel: WP2 schema (`sweep_state`, `catch_all`, `slice`,
  `bench`, `hook_status` and the enrollment event fields created in Attio, 31
  schema tests plus 20 ingest tests green, `eac75fb`); WP6a Instantly setup
  (campaign config, a shared sender pool across 224 inboxes, lead exports,
  Campaigns tab hygiene, `a972fcf`), during which the gate surfaced an
  incident: an `email_list` PATCH had paused both live campaigns without ever
  restoring status; WP1 "the law" (ledger, reasons, a run report on every
  station, 33 tests, fixture dry run balanced, `774a883`).
- Wave 1 closed and pushed; wave 2 (WP3 finder, WP4 ingest, WP7 research)
  launched the same night, spilling past midnight into 09-15.

## 09-15 · 35 campaigns live, batches capped at 25, Instantly hits its ceiling

- Wave 2 closed: WP3 finder (roster, rank, convention, three finders, verify;
  88 tests), WP4 ingest modifications, and WP7 research plus a content copy
  draft, all in one commit (`7329273`); WP7's acceptance run stopped on Exa
  `NO_MORE_CREDITS`, given its own stop reason the same day (`d6ab993`).
- Non-PM lead cleanup: 11 Instantly campaigns exported (18,083 leads) then
  15,190 leads deleted, three PM-named lists kept by name (`b3de050`,
  `2ff4cfd`, and the completed run reported later at 11:37, `9c5e0fa`).
- `campaign_reconcile.py` built: the Campaigns tab reconciled against
  Instantly, 10 renames plus 25 creates, ids written back, a routing e2e test
  added (`978cc29`); the tab became the campaign authority for setup and
  cleanup (`28d7459`). By day's end all 35 rows were live per Luka's
  authority, with content copy loaded into the three content campaigns and
  routing checked 35 of 35 (`4404027`, `38c8db0`).
- Decision: **batches of 25 accounts, no more**, the daily KPI stays the
  target but the loop runs in capped batches until each lane's E reaches its
  P; enforced as a CLI refusal in the finder and planner (`ba9b18c`). The
  operator was named as a Claude Code session running a Sonnet/Opus swarm
  through `workflows/daily-loop.js` and `workflows/hook-swarm.js`
  (`0340bb1`).
- **Blocker, Apify:** the org's Starter plan cap (`maxMonthlyUsageUsd` 100)
  disabled every Actor mid-batch; Luka upgraded to Scale ($199/mo) and the
  finder resumed (ledger 09-15 13:45 and 14:25; no separate commit).
- Root cause fixed: `rank._select_approach` had been defaulting every person
  to the `sales` slice with no demand file, and ingest trusted any non-empty
  CSV slice; the finder now emits function/level only and ingest derives the
  approach itself (`1a4e174`). A Draft campaign was wrongly treated as a
  pre-flight failure; it now flags `draft_needs_activation` and reports
  `needs_activation` for the go step instead (`3c342ab`).
- The push guard's required variables were checked against Attio's slugs
  instead of the lead payload Instantly actually receives; fixed to the
  union of the tab's vars and what the copy uses, with a `location` alias
  (`5e0deb9`, `0cac808`). The old one-per-company rule was replaced with an
  account cap (up to 4 per account, distinct slices) (`bae8b9d`).
- The catch-all detector had zero true positives: it trusted the wrong
  vendor's accept-all flag. Rewritten to decide catch-all only by `vulnv`'s
  garbage-address control; the cohort's five flagged companies were false
  positives, corrected (`a9b7270`).
- WP7 acceptance was redefined as a quality gate (every stage balanced, the
  judge passes, openers stay distinct, no company named) rather than exact
  reproduction of a prior batch, and passed 10 of 10 (`92059f9`).
- **Live push failed at Instantly.** The cohort's first `--apply` push (94 in
  batch, 81 routed, 55 passed pre-flight) returned 403 "Lead limit reached"
  on every lead (`697433f`, `24b5efd`). Diagnosis: the workspace's outreach
  plan was a **Free Trial**, capped at 250 leads total, not the paid
  25,000-lead plan the guard assumed. A write-back bug that had credited 8
  sends and moved 7 accounts to "In sequence" despite zero pushes was found
  and reverted the same night (`8cf171d`, fixed later at `93f6d6a`).
- Side research into outreach platforms recommended staying on Instantly's
  Hypergrowth plan ($97/mo); Luka rejected it over a separate wrongful $400
  charge and chose to leave Instantly for Smartlead instead (decision carried
  into 09-16, research in `context/research/outreach-platforms-2026-09-16.md`).

## 09-16 · The Smartlead migration, built end to end, cutover blocked on mailboxes

- Migration designed the same night: 72 Instantly touchpoints across 16
  files, six work packages (WP10 to WP15) behind a `SendingProvider`
  Protocol (`f41b450`); Luka supplied the Smartlead API key and chose Pro
  ($94/mo, 30,000 contacts) with plain text over the unsubscribe link.
- WP10 provider layer: `provider.py` plus `InstantlyProvider`, 59 tests, a
  parity dry run matching the pre-refactor behaviour field for field
  (`c8ed03a`).
- WP11 `SmartleadProvider`: 33 to 38 tests, a live smoke campaign resolving 8
  of 14 open API questions (rename via settings, the delay inversion,
  25 custom fields, rate limit 200/window) (`6a495b9`). A follow-up probe on
  a throwaway campaign proved A/B variants write as `seq_variants` with
  `variant_distribution_type: MANUAL_EQUAL` (`0cf193d`).
- WP12, the 35 campaigns: a copy-doc parser (56 tests, `3c020a6`) and an
  extended `campaign_reconcile.py`. First apply created all 35 but the
  schedule write failed on a missing `days_of_the_week` (`2462eeb`); fixed,
  plus a same-name adopt path (`match:adopted_by_name`) so a second apply
  never duplicates (`eaa31d8`). Adopt-and-configure run: 35 of 35, ids in
  column K, verify stops only on the empty sender list (`e4c4a6d`). Routing
  and configuration were split into two verdicts, `--routing-only` added,
  selftest 223 ok (`cdfc009`).
- WP13 fleet: `fleet.py` (connect, warm, BCC, report, OAuth status), 31
  tests, shared pool and staggered schedules wired into
  `instantly_setup --provider smartlead` (`fc4a013`); apply against 0
  mailboxes stops all 35 at `setup:no_active_senders`, waiting on Jay.
- WP14 webhooks: the Lambda route, HMAC verification when a secret exists,
  `X-Request-Id` dedupe, event normalisation, and the completion sweep
  (`10b9d50`, `f36a18f`). The Lambda's own Function URL turned out to be
  blocked account-wide (403 before invoke); ingress moved to the Vercel
  proxy already used by Instantly and HeyReach, smoke 4/4, subscription
  `855794` repointed (`7293e09`, live commit that day).
- WP15 cutover: `.env` actually flips `SENDING_PROVIDER=smartlead` (a review
  caught that the flag had never been written, which would have breached
  "no writes to Instantly" on the next live batch); Attio gains
  `Never sent` as an enrollment outcome; a failed push now rolls back in the
  same run instead of leaving a stuck enrollment (`f3dc4e9`).
- Cohort repair: the 09-15 Instantly failure had left 55 enrollments stuck
  and 22 of 25 cohort accounts wrongly aged into "In sequence"; closed as
  `Never sent` and released, 37 selftest checks (`1482bab`); `account_state`
  taught to ignore `Never sent` rows, 12 tests (`9406cab`); the planner's
  fill logic likewise (`03a3c0d`). Cohort re-plans back to the WP8 baseline:
  25 accounts, 100 filled, 82 routed.
- The go checklist became a tool: `python3 -m tools.ingest.cutover`, ten live
  items with an owner each; today 5 ok, 3 blocked on Jay, 2 blocked on Luka
  (`014a324`). Hand-off report written and pushed (`b79f854`).
- Luka's pilot plan: cancel the dry e2e run, set up Smartlead mailboxes
  first, then push exactly 10 leads at US morning before the rest of the
  cohort follows. `dispatch --max-push 10` and a matching `daily-loop.js`
  argument were added, 5 cap tests (`b1dfd4b`), plus a step-by-step pilot
  runbook (`70bceee`).

## 09-17 → 10-14 · Not consolidated here yet

The record for these weeks lives in its sources:
- `context/process/decisions.md`: every Luka ruling, dated.
- `context/history/changes-2026-10-08-09.md`, `audit-2026-10-10.md`,
  `bug-sweep-2026-10-09.md`, `outbound-kpis.md` and `batch-index.jsonl`.
- The tool build histories in this folder.
- `git log --since=2026-09-17 --until=2026-10-15`.

## 10-15 · The Batches tab, a dashboard, and Cursor brought level with Claude Code

- **Batches tab live** in the planner sheet (`d05ecccc`, then `cfc8c72e`, `386d1772` and
  `4a3177d2`):
  - one row per batch per send day, and every E cell is now a SUMIFS over it
  - it went live at about 11:50 with 50 rows; 492 E cells switched to formulas
  - `verify` found 0 mismatches against Attio for 10-01..10-15
  - Nobody writes an E value again (decisions.md 2026-10-15).
- **Round 2 of loop-oct14b dispatched 79** (b30 38 on 10-14, b29 41 on 10-15; `0bc84d98`).
- **Reply playbooks** (`36d54115`, `3df0208c`):
  - A far-later reply that shows interest gets one push for the first step now (Luka on Tonya
    Tiedemann: "there is interest! dont just back down!").
  - On the podcast lane, that push is free value plus a humble ask, with no times.
- **Prospecting dashboard live** (`2e73cac0`): six cards over a hidden Daily tab that
  `batch_log.py` writes. `pick.py` now writes a pool json. Bugs in the Batches data were fixed the
  same day:
  - People found double-counted
  - Not sent missed "(cont.)" days
  - finder spend was missing
- **The morning digest stays live** (`aaa1ecd5`): each resolved draft strikes its line off (Luka:
  "these drafts waiting need to get updated when they are resolved").
- **Batch stages** (`efa24c84`): Status follows each step (Picking accounts … Sent, plus Stalled
  and Failed), with a Progress column. Both systems sync it at every step.
  `contact_driver.py` moved into the repo.
- **Cursor parity** (`a985907e`, Luka: "make sure the cursor agents can run on par"):
  - one round at a time across both systems
  - one copy-rule source (the repo's `.claude/skills`)
  - the Cursor preflight now really reads Apify's concurrency
  - rule-breakers are rejected in code
  - one approval parser
  - `AGENTS.md`, and `archived-batches.json`
- **LinkedIn:** the three Draft engine campaigns were activated on Luka's word ("activate the
  linkedin campaigns").
- **Round cursor-oct15a:** 4 batches, 165 people sent (50/37/32/46). It took **3h56**: about 70%
  was code waiting on vendors, 22% AI, and 4.7 min the actual sending.

## 10-16 · Why the round took 4 hours, and the speed-up that answers it

- **Small items** (`142d8494`, Luka: "fix all small open items"):
  - health joins the sensitive-hooks rule
  - 3 dead test batches archived off the Batches tab
- **Reply text** (`31819e94`): when Smartlead's plain-text copy stops early, the alert, Jev and the
  sheet read the HTML.
- **Dashboard conversations come from Attio** with the north star's definition: 9, where the
  reply sheet gave 7 (`6fa707ac`). The Apify zero-finds alarm now compares like with like.
- **The analysis** (`ff319934`, `context/research/cursor-round-analysis-2026-10-16.md`):
  - Where cursor-oct15a's 3h56 went: one-at-a-time email lookups (42 min), 16 dispatch runs (57
    min), the bank saving 94 companies 872 times.
  - About 67% of an estimated 25.5M tokens went to listings research.
  - Scope (Luka): the agent process only; email capacity and the prospecting plan are his.
- **The plan** (`99173ff5`, `context/research/parallelization-plan-2026-10-16.md`):
  - every vendor's documented limit
  - one bug first: a 429 was read as "out of credits"
  - two money gaps: Findymail unfunded; Apify at $36.36 of its $199 cap
- **The speed-up** (`2175ed94`, Luka: "Go"; Icypeas and Enrow dropped on his "Okay go"). Full
  record: `context/process/18-batch-speedup.md`.
  - email lookups 8 at a time, and a 429 is never "out of credits"
  - people search 16 accounts at once, plus a spend guard
  - the bank saves each company once
  - dispatch reads only the batch's people and makes one dry run per batch
  - Cursor waves are held only by stages with jobs
  - every report counts `throttled`
- **Live test 1** (`canary-oct16-b1c1-contact`): email lookups 13 s → 1.7 s per person, 0 hidden
  429s, 0 Prospeo 400s, $0.23.
- **Live test 2, Claude Code batch loop-oct16-b32** (`6cb11c6e`, still running at writing):
  - Find took 4.6 min for 25 accounts, about 12 min per 100 (ESTIMATE) against 24.3.
  - Bank took 10.2 min, with 24 company updates and 207 repeat saves skipped.
  - `vastland.com` failed on the old "row arrived twice" finder bug, the 8th account it has hit (13 failed reports since 10-09, its retry included).
- **"Row arrived twice" fixed, same day** (`tools/finder/find.py` `_repair_step`):
  - The cause: the LinkedIn page repair's second people pull returned people the first pull had
    already returned, so one profile reached the label stage twice and the account failed.
  - Now those repeats are dropped before labelling, and the pull is flagged
    `linkedin:duplicate_profile` with the count.
  - vastland.com re-run (`canary-oct16-fix-find-vastland-com`): balanced, 1 person, $0.008 from a
    cached pull. Finder suites pass.
  - Also fixed: Cursor's `batch.py check` no longer requires the Icypeas and Enrow keys; v5's own
    find step passes `--cap-usd 0.60`; the sheet's helper label reads "Attio read".
- **Pool after the pick:** 1,682 In-ICP accounts, 379 never picked (135 at 51–250, 244 at 11–50;
  `tools/planner/runs/2026-10-16-loop-oct16-pool.json`).
- **Auto-approval** is not a standing rule (Luka: "not yet").

## 11-02 → 11-09 · OpenHour UAE on LinkedIn: launched, measured, stopped

- **11-02:** new product line OpenHour (https://nairon.ae); the GTM method becomes Rob Snyder's
  *The Power of Pull* (`context/strategy/power-of-pull.md`). Luka's grill set the goal (8
  conversations booked by 11-16), the targets (Dubai firms 10+ staff, C-suite, directors, heads of
  leasing), his own copy (the coffee ask) and a note vs no-note A/B on luka-main and mahan-main.
- **11-02:** 364 people at 218 firms (Property Finder 10+ agents, treg HarvestAPI search, $5.25),
  banked in Attio and put on the review list "UAE network review".
- **11-03:** Luka "all approved go". Engine ceiling 16 -> 30 a day per seat; first invites 09:51.
  Note-echo bug found on Rafiq and fixed the same afternoon (`8aef94cc`).
- **11-03 → 11-06:** about 25 invites per seat per weekday; old hand-sent pending invites
  withdrawn 50 a day (105 of 212).
- **11-09 10:08 Dubai:** Luka "stop all linkedin outreach"; kill switch on. 223 invited, ~19%
  accepted, 5 real replies (all from the note arm), 0 conversations confirmed in the engine.
  Full record: `context/history/uae-openhour-linkedin-2026-11.md`.

