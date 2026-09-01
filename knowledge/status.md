# Where we are — verified 2026-08-31

The doc to open after a gap. What is live, what is not, and what to do next.
Every state claim below was checked against the live system that day, not
recalled.

This is status for **GTM operations as a whole**. The outreach machine is one
system; ingest is one tool (`tools/ingest/`). Operating picture:
`knowledge/context.md`. Knowledge map: `knowledge/README.md`.

**One-line answer: the outreach machine is built and deployed end to end; the
account and contact layers that feed it are measured and unbuilt.**

Companions: `knowledge/context.md` (ICP, TAM, bottleneck) ·
`knowledge/systems.md` (how the machine works) · `knowledge/history/build-log.md` ·
`knowledge/history/session-2026-08-13.md` (account sprint) ·
`knowledge/history/session-contact-sourcing.md` (contacts sprint) ·
`knowledge/outreach/flowcharts.html` (11 diagrams).

---

## 1 · The three efforts, and how they meet

There have been three distinct pushes, and confusing them is the main way to get
lost:

| | **Outreach machine** | **Account layer** | **Contact layer** |
|---|---|---|---|
| When | 2026-08-04 → 08-12 | 2026-08-13 | 2026-08-12 → 08-13 |
| Question | *How does a lead become a sent email?* | *Where do in-ICP companies come from?* | *How do we get 10 people per account instead of 1.5?* |
| Outcome | **Built, deployed, verified** | **Measured, nothing built** | **Measured, nothing built** |
| Log | this doc + `build-log.md` | `session-log-2026-08-13.md` | `session-log-contact-sourcing.md` |

They meet at one number. The machine works, but the CRM holds **~11 sendable
people** — because account coverage is 9% of the 6,724-company TAM and the held
base is 97% already-contacted. **A perfect pipeline with nothing in the top of
it.**

Two independent sprints then measured the two ways to fill it — more *accounts*,
or more *people at the accounts we hold* — and both stopped at the build
boundary. Neither wrote code.

---

## 2 · Timeline of the outreach-machine session

### Phase 1 · Foundation (before dispatch was thinkable)

Migrated off Close on 08-03, pivoted the niche Solar → Property Management on
08-04, then made the CRM trustworthy enough to route on:

- Instantly historical backfill — **61,606 messages, 37,440 people**
- `niche` + `sub_niche` migrated to multi-select — **20,608 records**
- Niche classification — **8,386 companies, ~$12, 20 minutes, 84 parallel
  agents**. Multi-select because `kw.com` is Franchise *and* Brokerage;
  single-select was silently mislabelling dual-arm firms
- `do_not_contact` correction — **140 people fixed**. They were blocked because
  their *email* bounced, which is a fact about an address, not a decision by a
  human. 150 of them had live LinkedIn profiles

### Phase 2 · Ingest — six stations

Built and tested against a real 1,995-row scraper file, then applied to
production.

```
1,980 people matched, 0 created        336 duplicate companies prevented
1,992 of 1,995 titles by lookup table  3 to a model
245 alternate domains learned          18 refused as shared brand domains
```

Five silent bugs found along the way — none threw an error, each would have
quietly written wrong records. `csv.Sniffer` shredding 2,000 rows into 2,374.
Stripping `www.` from LinkedIn URLs killing every lookup. `c[eftoi]o` matching
the "coo" inside "coordinator". The resolver cache never remembering misses.
3.2s/row resolution (106 minutes per file) fixed with `preload()`.

### Phase 3 · The three unblockers — 08-10

- **Applied the pending writes.** Until then every run had been a dry run,
  which is why the Campaign queue list didn't exist. 7 records created, 343
  updated, 1 failure (a uniqueness guardrail doing its job)
- **crm@ BCC on all 21 campaigns** — every one was empty. Then *proved* it with
  a live send: `Bcc` header correctly stripped, real SMTP hops,
  `dkim=pass spf=pass arc=pass`. Also discovered Attio's forwarding address
  can't work for us — it only accepts mail from workspace users, and the 200+
  sending mailboxes aren't
- **Disabled the Close-era n8n workflow** that was still routing positive
  replies into a CRM we'd left. JSON archived first

### Phase 4 · Dispatch — 08-11

Two HTTP jobs a Hive agent calls: `prepare` (queue → segment cards) and
`execute` (routing table → enrollment rows → Instantly push). Verified live
against production: 4 routed, split 2/2 across two campaigns, the out-of-ICP
segment left queued, zero writes in dry run.

**The design changed four times, each time because you rejected a stored
judgement in favour of a stored fact:**

1. Stored `size_band` → raw `employee_range` — *"that ICP can change, very
   frequently"*
2. Custom bands → Attio's own buckets — deleted an entire workstream (no new
   attribute, no backfill of 1,805 companies)
3. ICP gate in code → **no gate at all** — *"I don't want this dispatch system
   to gate us. Notion is the decision layer"*
4. A `notion.py` client in this repo → **deleted**. It hard-wired a
   weekly-changing schema and contained `LIVE_STATUSES = (...)` — code deciding
   what "live" means, again

That's the architecture in one sentence: **Attio holds facts, Notion holds
decisions, Hive holds judgement, this repo holds plumbing.**

### Phase 5 · Variables + event ingress — 08-12

**Variables**: every non-empty Attio fact rides to Instantly as a custom
variable. Measured on a live lead: **25 variables, none of them named anywhere
in the code**. Write a new fact into Attio, reference it in copy, it works that
afternoon — a new personalisation idea is never a deploy. Plus the
missing-variable guard: campaigns declare Required variables in Notion, and
leads short of one are held and counted rather than sent broken copy.

**Event ingress**: 8 Instantly + 9 HeyReach webhooks, handled inline.
`campaign_completed` now closes enrollment rows — *that event having nothing
subscribed to it is exactly how 10,118 rows got stuck at `Active`*.

Also built the **20-row e2e test file** where every row has a job, including the
ones designed to fail. It found two real defects on its first run: blank segment
previews in dry runs, and two segment definitions that had already drifted apart.

### Phase 6 · The account sprint — 08-13

Different question, different day. In one day and ~$3, every link of the
"fill Attio with ICP accounts" chain went from estimate to measured:

```
registry firm → own domain          68%
ICP band present in SuperSearch     100% of known in-band firms
credit → lead                       1.0 exact, domain + verified email
company → clean ICP                 17.8%
────────────────────────────────────────────
credits → verified ICP account      ~6.3
majority TAM coverage               1–2 credit months, under $150
```

**Nothing was built.** 16 verified ICP accounts sit staged in
`supersearch_sample_classified.csv`, never imported. Full narrative and resume
path in `session-log-2026-08-13.md`.

### Phase 7 · The contact sprint — 08-12 → 08-13

The other half of the same emptiness. The 904 in-ICP accounts we already hold
average **1.5 people each**; 73% hold exactly one; 97% of those people have
already been contacted; and 1,019 of 1,337 have **no job title at all** — so the
gap is sourcing, not enrichment.

Measured against 40 real accounts, scored against 29 target roles (L0s excluded):

```
Exa    9.5 usable/company at 11-50 · 18.2 at 51-250 · $2.92 for 160 calls
Apify  12.8 at 11-50 · $0.09 for 10 runs
union  15.4/company — the two sources overlap only 60%
        526 of 545 net-new · ~$66 to run Exa across all 904
```

**Nothing was built**, and the raw output has already been lost to session
scratch — only `bakeoff-results.md` survives. Full narrative in
`session-log-contact-sourcing.md`.

---

## 3 · What is live right now

Checked against the running systems today:

| Thing | State |
|---|---|
| Lambda `gtm-ingest` | **Active**, last modified 2026-08-12 |
| Vercel `gtm-ingest.vercel.app` | **200** · `/api/health` 200 with key |
| Webhook endpoint | **Live** — 401 without the secret, processes events with it |
| Instantly webhooks | **8 registered, all active**, pointing at gtm-hub |
| HeyReach webhooks | **9 registered** |
| Attio `campaign_queue` list | **Exists, 10 entries** |
| Test suite | **14 tests, all passing** |

So the machine is genuinely deployed and answering. Two things it is **not**:

**Nothing has ever been sent through it.** All 8 PM campaigns still have
`email_list = []` — zero sending accounts assigned — and sit in draft
(`status=0`). Dispatch could route perfectly and no email would leave.

**No Hive agent is calling it.** The tools are deployed and specced
(`hive-gtm-hub-spec.md`) but not registered, so the daily loop has never run.

---

## 4 · The risk worth fixing first

**Everything built since 2026-08-11 is uncommitted.**

```
last commit   2026-08-11  "Add lead ingest pipeline, web uploader, Lambda deploy…"

untracked     tools/ingest/dispatch.py · tools/ingest/events.py · tools/ingest/segment.py
              web/api/{dispatch-prepare,dispatch-execute,webhook,health}.ts
              14 docs · 4 evidence CSVs
modified      lambda_handler.py · deploy.sh · queue.py · run.py · pipeline.py
              test_ingest.py · flowcharts.html · _lambda.ts · CLAUDE.md
```

The deployed Lambda is running code that exists **only on this laptop**. So do
the 16 verified ICP accounts and every measurement from the account sprint. A
disk failure loses three weeks of work and a live production service at the same
time.

**That is a two-minute fix and it should happen before anything else.**

---

## 5 · What's built vs what isn't

| Stage | State |
|---|---|
| Ingest — 6 stations | **Built · deployed · applied to production** |
| Campaign queue | **Live**, 10 entries |
| Dispatch — prepare/execute | **Built · deployed · verified end to end** |
| Variables + missing-variable guard | **Built · deployed** |
| Event ingress — both providers | **Built · deployed · webhooks registered** |
| Queue refill | Designed only (tab 11) |
| LinkedIn VIP lane | Designed only (tab 8) |
| Account classify station | Measured, **not built** |
| First account import (16 ready) | **Not done** |
| Contact finder station (F2) | Measured, **not built** |
| Deal auto-create on positive reply | Not started |
| HeyReach historical backfill | Not started |

Original 26-task list: **22 done.** The four open are queue refill, the 10,118
stuck enrollments (now a one-off backfill, since the closer exists), deal
auto-create, and the HeyReach backfill.

---

## 6 · Resume — in order

**Me, 2 minutes**
1. **Commit everything.** Three weeks of code and evidence exist in one place.

**You, ~10 minutes**
2. **Assign mailboxes** to the 8 PM campaigns in Instantly. Nothing can send
   until this happens. ~225 warmed accounts available; ~6 per campaign covers
   the volume
3. **Check Instantly billing** — the API showed 15,086 credits but null plan
   metadata on 08-31. The account-layer economics assume the 20k-credit plan
   renews
4. **Subscribe to the free Data Axle PM dataset** in AWS Data Exchange —
   a 5-minute console click, outstanding since 08-13

**Then pick one lane** — they're independent, and this is the real fork:

| Lane | What it does | Cost | State |
|---|---|---|---|
| **Accounts** | Build the classify station, import the 16 verified accounts, start moving 9% coverage | ~2 h + credits | Measured 08-13 |
| **Contacts** | Build the F2 station: 904 held accounts from 1.5 → ~14 people each | ~1 day + **~$66–165** | Measured 08-13 |
| **Sending** | Wire Hive, run the daily loop on what's already queued | ~1 h | Deployed, idle |

**Sending is not the constraint** — ~1,840 emails/day of capacity against ~11
sendable people. It's a choice between the two supply lanes.

**Contacts is the cheaper and better-evidenced lane.** It has measured unit
economics ($0.005 per usable person), works on accounts already in the CRM, and
needs no new TAM coverage to pay off: 904 accounts × ~14 people ≈ 12,000 leads
in the three departments the campaigns are actually written for. Accounts is the
strategically larger lane but every new account starts empty — it needs the
contacts station to be worth anything.

The old open question — *"are the people there and unlabelled, or never
sourced?"* — **is now answered.** 1,019 of 1,337 have no job title at all, so an
enrich backfill is worth ~34 people. It was never a labelling problem.
