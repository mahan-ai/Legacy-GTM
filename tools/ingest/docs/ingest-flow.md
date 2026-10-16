# Ingest — Living Flowchart

**Updated:** 2026-08-05 · Kept current as we build. Every decision we settle lands here.

**This is the source of truth for ingest.** Visual view: `context/flowcharts.html`
(serve with `python3 -m http.server 8787 --directory docs`).

**Legend:** ✅ built · 🔨 building · 📋 designed, not built · ⏸ blocked

---

## Two ingest modes

A file is either **people** (people plus their companies) or **companies only**
(an account list). The mode changes what's required, what runs, and where the
records end up.

| | People file | Company-only file |
|---|---|---|
| Row must have | name + (email or LinkedIn) | a resolvable domain |
| Resolves | person, and their company | company only |
| Enrich lanes | company + person | company only |
| Screening | yes — eligibility applies | **n/a**, nothing to enrol |
| Ends up in | Company, People, Campaign queue | Company only |

### Who decides the mode

**The column mapping does, once per file.** If the mapped columns include a person
identity — email, LinkedIn, or a personal name — it's a people file. If only company
fields map, it's an account list. The mode is saved alongside that source's column
map, so a known source never re-asks.

**Never per row.** A people file whose row is missing both email and LinkedIn gets
**dropped and reported**, not quietly demoted to a company record. Silently creating
a half-real account with no contact is worse than a visible drop.

**Company-only ingest never produces a campaign-queue entry** — you can't enrol a
company. Its purpose is building the account list; people get attached later by a
people file, which then matches the existing companies rather than creating them.

---

## The whole pipeline

```mermaid
flowchart TD
    CSV["📄 Scraper CSV<br/>(Ample Leads, others)"] --> S1

    subgraph ST1["1 · MAP + CLEAN 📋"]
      S1["Map columns → canonical fields<br/>(per-source table, cached)"]
      S1 --> S1b["13 normalize checks<br/>see table below"]
    end

    S1b -->|"malformed / role account /<br/>in-batch dupe"| DROP["🗑 Dropped<br/>never written"]
    S1b --> S2

    subgraph ST2["2 · MATCH 🔨"]
      S2["Resolve person:<br/>LinkedIn URL → email → name+domain"]
      S2 --> S2b{"Found?"}
      S2b -->|"yes"| KNOWN["Existing record"]
      S2b -->|"no"| NEW["New record"]
      S2b -->|"fuzzy / conflicting keys"| FLAG["🚩 Review siding<br/>never auto-merged"]
    end

    KNOWN --> S3
    NEW --> S3

    subgraph ST3["3 · ENRICH 📋"]
      S3["Merge new data onto record<br/>(field policy below)"]
      S3 --> S3b["Seniority + role_type<br/>lookup table → LLM tail"]
      S3b --> S3c["Stamp last_enriched_at"]
    end

    S3c --> S4

    subgraph ST4["4 · SCREEN 🔨"]
      S4["🚩 Flags eligibility<br/>(2026-09-15: never stops a row)"]
    end

    S4 --> S5

    subgraph ST5["5 · WRITE 🔨"]
      S5["Company first, then person<br/>PATCH (merge-safe, never PUT)<br/>stamp source / source_batch / imported_at<br/>runs on EVERY row, flagged or not"]
    end

    S5 --> S6

    subgraph ST6["6 · QUEUE 📋"]
      S6{"Eligible?<br/>(reads screen's flags)"}
    end

    S6 -->|"do-not-contact<br/>active enrollment<br/>Next Eligible in future<br/>terminal status<br/>company in deal<br/>account blocked / engaged / cooling / exhausted<br/>slice already active / account at cap"| SUPP["⛔ Suppressed<br/>record IS written + enriched<br/>just not queued<br/>(this is the row's ONE terminal stop)"]
    S6 -->|"eligible"| S6b["Add to 'Campaign queue' list<br/>Luka eyeballs before send"]

    S6b --> AGENT["🤖 Agent picks campaign<br/>(segment level, never row level)"]
    AGENT --> ENROLL["Write enrollment row FIRST<br/>then call the provider (Smartlead, or the LinkedIn engine)"]
    ENROLL --> EMPTY["Queue empties"]

    SUPP -.->|"Next Eligible passes<br/>→ auto re-enters pool"| S4
```

---

## Station 1 — Map + Clean 📋

**Multi-source mapping.** Every lead source has its own CSV schema. One mapping table per source:
1. Known source → deterministic column map, instant
2. New source → LLM reads headers once, proposes a map
3. Luka confirms → saved
4. That source is deterministic forever after

One LLM call per *new source*. Never per file, never per row.

**Ample Leads map (confirmed from real file, 2026-07-17, 2,000 rows, 47 cols):**

| Their column | Our field | Note |
|---|---|---|
| First/Last/Full Name | name | 100% fill |
| Email | email_addresses | 100% fill |
| LinkedIn | linkedin | 100% fill, `http://www.` → needs https |
| Title | job_title | 100% fill |
| Seniority | seniority | only 3 values: C_suite / Founder / Owner |
| Department | role_type | 11 values: c_suite, master_operations, master_finance… |
| Industry | niche | 38 values, Real Estate dominant |
| Company Name / Domain / Website | company | domain 99.5% fill |
| Employees Count, City, State | company attrs | |
| Keywords | → sub_niche hint | free text about the business |

**`finder` map — built 2026-09-14, `tools/finder`'s own CSV.** Literal
snake_case columns only, no friendly aliases:
`first_name, last_name, job_title, email, email_verification, linkedin,
company_domain, company_name, slice, bench, target_level, role_type,
source_list, email_convention, catch_all`. Unlike Ample Leads/generic, the
finder is already authoritative on five fields ingest used to have to derive
itself — `slice`, `bench`, `email_verification`, `target_level`, `role_type`
all carry straight through to the person write (Station 6) rather than
being recomputed, and `email_convention`/`catch_all` carry onto the company.
Fixture: `fixtures/finder_sample.csv`, 12 rows covering every path.

**The 13 clean checks:**

| Check | Type |
|---|---|
| Required fields (name + email or LinkedIn) | Deny |
| Email format valid | Deny |
| Email lowercase + trim | Modify |
| Role account (info@, sales@, admin@) | Deny |
| Free provider (gmail/yahoo) → no company created | Modify |
| LinkedIn must be `/in/` profile (not `/pub/`, not company) | Deny |
| LinkedIn cleanup: https, lowercase, strip params + trailing slash | Modify |
| Domain extraction from website or email | Modify |
| Domain cleanup: strip protocol/www/path | Modify |
| Name cleanup: split, fix ALL CAPS, strip Dr./Jr./MBA | Modify |
| Job title cleanup: trim, collapse spaces, strip company suffix | Modify |
| Company name cleanup: strip Inc/LLC for matching only | Modify |
| In-batch dedupe (same person twice in one file) | Deny |

---

## Station 2 — Match 🔨

**Company rows** — ~~resolve on domain alone, the domain is the unique key~~.
**Wrong, corrected 2026-08-06.** A company is an entity; a domain is one handle
on it. Rebrands, regional sites and franchise offices mean companies genuinely
have several, and a scraper reports whichever it hit. Re-running an
already-ingested list, **336 companies looked new purely because the stored
domain differed** — Ashford Hospitality Trust held `ashfordinc.com`, the CSV said
`ahtreit.com`. Creating on a domain miss would have made 336 duplicate accounts.

### Company dedup — deterministic, and self-healing

**1. Match on *any* domain the company holds.** `domains` is already a
multiselect; it was simply unused (0 companies held more than one). Index every
domain, not the first.

**2. Fall back to the matched person's employer.** If we resolved the person
confidently by LinkedIn or email, their existing employer beats a scraped domain
string. Exact, not fuzzy.

**3. Learn the new domain — but only when it's unambiguous.** The rule is a
*count*, not a judgement:

| Domain resolves to… | Action |
|---|---|
| exactly **one** company in the batch | genuine alternate domain → **write it onto that company** |
| **several** companies | brand/franchise domain → **never write**, flag it |

Measured on the real file: **245 of 264** mismatched domains were unambiguous and
safe to learn. The other **18** were brand domains — `realtyonegroup.com` maps to
6 distinct franchise offices, `coldwellbankerhomes.com` to 3. Writing one of
those onto a single office would make every future person at *any* office resolve
to that one record: a single bad merge poisons the index permanently, which is
why the guard is a hard count rather than a similarity score.

This makes the CRM self-healing. Once `ahtreit.com` sits alongside
`ashfordinc.com`, the next run matches by domain and never reaches the fallback —
each ingest leaves matching more accurate than it found it.

**4. Validate the domain before using it as a key.** The real file contains
`cgpincrecom`, a dot lost upstream. A malformed key doesn't fail loudly, it fails
to match — and creates the company again.

Name matching is deliberately *not* a tier: "Summit Properties" in Denver and in
Tampa are different businesses. Name-only goes to review or nowhere.

**Person rows** resolve in order (first hit wins):
1. LinkedIn URL — most reliable for scraped leads
2. Email — catches people already known from email campaigns
3. Name + company domain — **fuzzy, never auto-merges, goes to review siding**

**Conflict case:** LinkedIn URL points at person A, email at person B → 🚩 review. Never guess.

**Why the cascade matters** — proven on a real record: Victor Valenzuela existed under his email with no LinkedIn URL. A LinkedIn-only match created a duplicate. A single-key resolver silently corrupts.

**Measured on the real Ample Leads file** (25-lead sample): 25/25 already known by email, 24/25 by LinkedIn URL, 22/25 company domains known. That whole file is already in Attio — which makes it the ideal regression test: correct output is 2,000 matched / 0 created.

---

## Station 3 — Enrich 📋

**Two lanes at different granularity.** Company attributes are enriched **once per
unique domain**, person attributes **once per lead**. A typical 2,000-row file is
only ~700 companies, so classifying niche per-lead would pay for the same answer
three times over.

| Lane | Fields | Runs |
|---|---|---|
| **Company** | `niche`, `sub_niche` | once per unique domain |
| **Person** | `seniority`, `role_type` | once per lead |

**Two independent decisions per lead.** A person can be enriched *and* suppressed in the same run — that's the normal case for anyone already contacted.

**Field conflict policy:**

| Field type | Winner | Why |
|---|---|---|
| Job title, company, seniority, employee count, location | **CSV** | External truth, changes over time |
| contact_status, do_not_contact, last_contacted, last_replied | **Attio** | Our outreach state |
| outreach_track, role_level, niche, sub_niche | **Attio** | Our judgments, not their labels |
| Any field blank in CSV | **Attio** | Blank is not information |

**Seniority / role_type** — mostly a lookup table, not an LLM:
- Ample Leads `Seniority` (C_suite/Founder/Owner) → our 5 options: pure mapping
- Ample Leads `Department` (11 values) → our role_type: pure mapping
- LLM only for PM-specific refinement from `Title` (Property Manager, Leasing, Maintenance) — batched 100 titles/call, cached by normalized title, near-zero cost after first run
- **Cache lives in Attio**: one query at run start pulls existing title→seniority pairs into memory. Self-populating, no new object.

**`niche` and `sub_niche` are multi-select** (migrated 2026-08-05 from single-select
and free text). A company that runs both a brokerage and a property management arm
gets `[Real Estate Brokerage, Property Management]` — single-select was silently
mislabelling those. "Real Estate" was renamed **Real Estate Brokerage** so it can no
longer be confused with property management.

**The bar for adding a value — "ruthlessly selected":** a niche goes on only if it is
a *core line of business*, not one item in a services list. Enforced three ways: that
instruction in the prompt, a required **evidence sentence** per value, and permission
to abstain. Blank beats guessed, because this field decides who gets contacted.

- *"leading provider of brokerage and property management services"* → both core → **two values**
- *"offers home sales, lettings, property management, and student accommodations"* → PM is one of four → **one value**

**The trap: "management" usually doesn't mean property management.** Tested on 20 real
descriptions — four said *management* but meant their own portfolio, not third-party
service:

| Description | Actually |
|---|---|
| "acquiring and **managing** high-quality retail properties" | investor, own portfolio |
| "acquisition, repurposing, and **management** of facilities" | industrial owner |
| "hands-on **management**" of business parks | fund |
| "acquiring underperforming multifamily assets, 150–700 units" | acquirer |

A keyword match tags all four Property Management. They are not. **PM means managing
property on behalf of *other* owners** — that has to be explicit in the prompt, or the
classifier pitches door-count automation to investment funds.

**Bucket contamination is the bigger prize.** In the same 20-record sample, **four were
not real estate at all** — two law firms, a mortgage insurer, and a coworking provider,
all sitting in the "Real Estate" bucket and eligible for real estate campaigns today.
One record's name and description describe two different companies. Run the classifier
over the 4,465 Real Estate records first; that's where the damage is.

**Classify from Attio's `description`, not from source fields.** Measured on 2,825
companies: source keywords mention both PM and brokerage for **66%** of real-estate
firms; Attio descriptions do for **2%**. Attio enriches ~94% of companies with a
description, so it's both higher signal and already present.

**`niche` from provenance** — batch constant when scraping one niche at a time; AI only classifies the
outliers. A mismatch between the batch niche and what the model reads is itself a
useful signal: the scrape pulled something you didn't ask for.

**`sub_niche`** — free text by decision, so the model *suggests* rather than picks
from a list. Readable on a record, not reliable for routing. Segments key on niche +
seniority + signal instead.

**`last_enriched_at`** — stamped on both lanes. Skip enrichment if under ~30 days old.

**Not enriched at ingest:** `role_level` (Decision Maker / Champion / Influencer / Gatekeeper) — those are relationship facts learned through conversation, not derivable from a title.

**Slice — emitted when the row doesn't already carry one (built 2026-09-14).**
`slice` is `function/level/approach` (01-crm-schema.md), the value the
account screen and the 4-per-account cap key on. A finder row already
carries its own slice (the CSV wins, never recomputed); everything else
gets one from `enrich.slice_for_row`:

**Approach is read from `outreach_track`, never a hardcoded value (fixed
2026-09-15).** This mirrors `schema.slice_for` exactly (01-crm-schema.md
§2) — it used to default L1-L3 to a hardcoded `"sales"` and leave L4 with
a two-token, unroutable slice, which was wrong and *permanent* for any
non-sales person: once a slice is on the record, nothing here or in
`schema.backfill_slice` ever overwrites it (`slice:already_set`). The same
two-token value also broke the "one active person per slice" cap, since
`account_state.slices_collide` treats a two-token slice as colliding with
everything at that function/level regardless of lane.

| Row has | Slice |
|---|---|
| `role_type` in FUNCTION, `target_level` set, `outreach_track` maps to a lane | `Ops\|Leasing\|Maintenance / L1-L4 / sales\|podcast\|mentorship\|content` |
| same, but `outreach_track` is blank | no slice, flagged `enrich:slice_no_outreach_track` (the research pass hasn't reached this person yet) |
| same, but `outreach_track` is a live option with no lane (e.g. "Advisor") | no slice, flagged `enrich:slice_unmapped_outreach_track` — never guessed |
| `role_type` not in FUNCTION | no slice, flagged `enrich:slice_no_function` |
| no `target_level` | no slice, flagged `enrich:slice_no_level` |

Almost every row hits `slice_no_outreach_track` today: `outreach_track` is
written by the research pass (05-personalize.md station 7), not by any
scraper, so a freshly-ingested CSV row simply hasn't been there yet. That's
expected — the slice stays unset until it has, then `schema.backfill_slice`
picks it up. A finder row that already carries its own `slice` column
skips all of this (the CSV wins, never recomputed).

Flags never block — a slice-less row is still written and enriched, same as
every other suppression-vs-denial split in this pipeline.

---

## Station 4 — Screen 🔨

Suppression ≠ rejection. **The record is always written and enriched.** Suppression only means "doesn't enter the campaign queue."

**Screen flags, it never stops (fixed 2026-09-15).** Every rule below used
to `stop` the row right here in the ledger — which was never actually true
in spirit, since the row keeps going regardless (still written, still
enriched), so counting it as a `screen` stop AND a `write` pass showed the
same person as two different terminal outcomes in the same funnel. Now
`screen` only `flag`s the codes it finds and always passes the row through
to `write`. The row's **one terminal stop is `queue`**, under the identical
code — a suppressed person is written and enriched exactly the same either
way, `queue` is just where the ledger now records "and not queued." A
`--no-queue` run creates no `queue` stage at all, so on that run a
suppressed row records no terminal stop anywhere — nothing was queued, so
there's nothing for the row to be stopped from.

| Rule | Kind | Clears when |
|---|---|---|
| do_not_contact = true | Permanent | Never. **Means exactly one thing: they asked us to stop.** Overloading it with "their email bounced" is what created a 140-person mess that couldn't self-clear |
| Terminal: Unsubscribed | Permanent | Never |
| In a **running** campaign | Temporal | Sequence ends (see below) |
| `Next Eligible` in the future | Temporal | Date passes — automatic |
| Bounced | Contextual | Suppressed via `email_verification = Invalid` — clears itself when a verified email arrives |
| Company = Meeting booked / active deal | Contextual | Deal closes |

### Closing an enrollment — previously undefined, and it bit us

**10,118 enrollments were stuck at `Active`** (June–July) because Instantly campaigns
were *paused, not completed*, so `campaign_completed` never fired. Under a naive
"active enrollment blocks" rule those 10k people were suppressed forever.

Instantly sends no per-lead completion webhook; it exposes per-lead status via API.

| Trigger | Enrollment becomes |
|---|---|
| Reply received | Replied - positive / negative, closed |
| Bounce | Bounced, closed |
| Unsubscribe | Unsubscribed, closed |
| `campaign_completed` | remaining Active → Completed - no reply |
| **Nightly reconcile** | still-Active row whose lead is no longer InSequence → closed |

**Reconcile has a 3-day grace.** Sequences have multi-day gaps between steps, so a
lead can be legitimately idle mid-sequence. Only close when the tool says
not-in-sequence **and** last activity is 3+ days old.

**Screening blocks on the campaign being live**, not on the row's status alone. A
paused campaign isn't messaging anyone, so it must not suppress anyone.

**The 90-day cooldown is global per contact** and now fully automatic via two formula attributes (✅ built and verified):

```
Last Touched = max([{Last interaction}, {Last Contacted}, max({LinkedIn Activity > Occurred At})])
Next Eligible = dateAdd({Last Touched}, 90, "days")
```

- Email → `Last interaction`, maintained by Attio's mailbox sync
- LinkedIn → activity rollup, updates the moment a row is created
- Verified: formula fields **are** filterable and sortable via API, so screening is a single filter, no code

### The account screen — built 2026-09-14

A person-level pass through the rules above never asked "is the ACCOUNT ready
for another person" — the sweep needs that, at the account level, shared with
the planner (`account_state.py`, `04-decision-layer.md`). Appended to the
**end** of `Screener.screen()`, after every person-level rule above, so no
existing suppression code moves — a row lands in exactly one of these buckets,
checked in this order (flagged on `screen`, and — for an ineligible row —
the code `queue` stops it with):

| Order | Code | Fires when |
|---|---|---|
| 1 | `screen:account_blocked` | account state is Blocked |
| 2 | `screen:account_engaged` | account state is Engaged |
| 3 | `screen:account_cooling` | account state is Cooling |
| 4 | `screen:account_exhausted` | account state is Exhausted |
| 5 | `screen:slice_active` | account fillable (Available or In sequence with room), but this row's slice already active there |
| 6 | `screen:account_cap` | account fillable, under no slice collision, but already at the 4-person cap |

A brand-new company (`company is None`) never hits any of these — no history
to suppress on. A brand-new PERSON at an *existing* company now goes through
the same check too (previously that branch returned before any account rule
ran): a fresh lead landing at a Cooling or Blocked account is suppressed same
as an existing one.

**"In sequence" never suppresses by itself (fixed 2026-09-15).**
`04-decision-layer.md` node 4 wants up to `ACCOUNT_CAP` (4) people per
account, one per slice — that rule has to keep considering an account once
it already has an active person, not only while it's untouched. Before the
fix, `_account_codes` only ran the slice/cap rule when the account read
Available; but `account_state.account_view`'s precedence puts "In sequence"
ahead of "Available" the moment there is even one recently-active person, so
an account with an active person in a colliding slice, or four already
active, always read `screen:account_in_sequence` instead — the effective
cap was ONE, never four. `AccountView.fillable` (Available, or In sequence
with room) is what `_account_codes` checks now: Blocked/Engaged/Cooling/
Exhausted still block outright, but "In sequence" alone falls through to the
same slice/cap check an Available account gets. One consequence:
`screen:account_in_sequence` stays a valid code in `reasons.py` (some other
reader of a raw `AccountView.state` may still want it) but `Screener.screen`
itself can no longer produce it — every account with an active person now
either has room (eligible) or doesn't (`slice_active` / `account_cap`).
Proven against the real code in `test_ledger_finder_stations` (rows 6, 10, 11).

---

## Station 5 — Write 🔨

1. **Companies before people** so the relationship resolves
2. **Know which PUT.** The old rule "PATCH, never PUT" was too blunt. Tested 2026-08-05:

   | Endpoint | Behaviour |
   |---|---|
   | `PUT /records?matching_attribute=…` (upsert) | **Clears omitted fields.** This is what wiped `account_status` and `niche`. Never use it |
   | `PUT /records/{record_id}` (by id) | Only touches fields you send. **Overwrites** multiselect instead of appending |
   | `PATCH /records/{record_id}` | Only touches fields you send. **Appends** to multiselect — a wrong value can never be removed |

   So multiselect corrections require PUT-by-record-id. There is no attribute-level
   write endpoint (`/attributes/{attr}/values` is GET only)
3. Stamp `source`, `source_batch` (e.g. `ampleleads-2026-08-05-propmgmt`), `imported_at`
4. Idempotent — re-running the same file updates, never duplicates
5. **Each company is saved once per run** (2026-10-16). `Writer.plan_company_writes`
   merges a company's values over all its rows before Pass 2 writes; its first row
   writes them, the rest skip (`companies_repeated`). Off: `DEDUPE_COMPANY_WRITES=0`.
   Full rules and the measurement: `docs/people-bank.md`
6. **A record create is never re-sent after a 5xx or no answer** (2026-10-16): Attio
   may have made it, so `attio.py` raises `AttioCreateUnconfirmed` and the caller
   re-reads. Only a 429 retries a create

### Catch-all, convention, and the bench flag — built 2026-09-14

Company gets `email_convention` (e.g. `first.last`) and `catch_all`
(Yes/No/Unknown) when the row carries them — the finder's own probe result,
never recomputed here. Person gets `email_verification` (now including
`Catch-all`, a fifth option alongside Verified/Risky/Invalid/Unknown) and
`slice` when the row carries them.

`bench` (checkbox) is the one write with a hard rule: **never write
`bench = False`.** Both writes stay merge-safe (`_merge_fields` fills blanks
only, unless `--overwrite`) — but merge-safe means "we fill what's blank,"
and un-benching someone is a decision, not a blank fill. `write.bench_decision(row)`
decides once, shared with the queue station below so a bench-flagged person
and a queue refusal always agree:

```
row.bench_reason set (screen.py's account/slice/cap block)     -> bench, that reason
no email at all                                                 -> bench, 'no_verified_email'
email_verification is Risky / Invalid / Unknown (source DOES
  report it, and it's explicitly bad)                           -> bench, 'no_verified_email'
email_verification is Verified or Catch-all, OR the column is
  simply absent (AMPLE_LEADS/GENERIC never populate it)          -> not benched
```

**A missing `email_verification` is not the same as a bad one (fixed
2026-09-15).** Only the finder's own CSV populates that column at all
(sources.py) — AMPLE_LEADS and GENERIC never do, so a real scraper file
leaves it `None` on every row. The rule used to require the literal string
`"Verified"`, which reads `None` as "not Verified" and benches it — every
row from a non-finder source, with no queue entries at all on the next
Ample Leads / TAM file. `None` means "we were never told," so it no longer
benches a row that otherwise has an email; only an *explicit* bad value
does. Catch-all is sendable, same as Verified — decisions.md, "Catch-all
domains: Send, capped at one per account per cycle, tracked as their own
state" — the per-account cap on catch-all sends is a dispatch-time
decision, not something `bench_decision` enforces.

`email_verification` is **not overwritten** on an existing person even under
normal merge — a bounce event that set `Invalid` must survive a fresh
`Catch-all` from a re-run of the same source file.

---

## Station 6 — Queue 📋

One list, **"Campaign queue"**, that empties. Rule: *a list is a queue that empties; a field is a fact that stays.* If a list never empties, it should have been a field plus a saved view.

Workspace currently has **zero lists** — clean start.

Permanent trace is the enrollment row + `source`/`source_batch` fields, never the list membership.

**Written and benched, not dropped — built 2026-09-14.** Station 6 used to be
useful only to people with an email; now `queue.add_outcome` checks
`write.bench_decision(row)` right after the eligibility check and BEFORE the
usual queued/already-present/no-person-record branches. A person with no
email, or an explicitly bad `email_verification` (Risky/Invalid/Unknown), is
`queue:bench_no_verified_email`: written, enriched, flagged `bench = True`,
and simply never queued for dispatch today — the sweep has a pool to draw
from once a verified (or catch-all) address turns up. A person the account/slice/cap
rule already suppressed never reaches this check at all — they failed
eligibility one line earlier as `suppressed`, which is screen.py's call, not
queue.py's.

---

## Build status — 2026-08-06

The pipeline is code now: `ingest/` in this repo. `python3 -m tools.ingest.run run leads.csv`
walks all six stations; **dry run is the default** and `--apply` is the only thing that
writes. `python3 -m tools.ingest.test_ingest` runs the regression locks.

| Station | Module | Verified against the real Ample Leads file |
|---|---|---|
| 1 Map + Clean | `sources.py`, `normalize.py` | 2,000 rows → 1,995 kept, 5 in-batch dupes, 100% email/LinkedIn/domain fill |
| 2 Match | `resolve.py` | 119/120 matched, **0 created** — 110 by LinkedIn, 9 by email, 1 conflict to review |
| 3 Enrich | `enrich.py` | 1,992/1,995 titles classified by lookup table — **zero model calls needed** |
| 4 Screen | `screen.py` | Indexes 10,118 blocking-candidate enrollments in 63s |
| 5 Write | `write.py` | Merge-safe; fills blanks only unless `--overwrite` |
| 6 Queue | `queue.py` | Creates the Campaign queue list; groups by routing segment |

### Bugs the build found — every one silent

None of these raised an error. They produced quietly wrong records, which is why
each is now a test.

| Bug | Effect if unfixed |
|---|---|
| `csv.Sniffer` returned `doublequote=False` | 2,000 rows parsed as 2,374; columns slid sideways; 108 emails arrived as English words |
| Canonicalising LinkedIn URLs without `www.` | Every LinkedIn lookup missed. Cascade silently degraded to email-only — the exact fragility that duplicated Victor Valenzuela |
| `dict.get(k) is None` as a cache check | Cached *misses* re-queried forever |
| `c[eftoi]o` for C-level acronyms | Matched the "coo" starting **coordinator** — every Leasing Coordinator classified C-suite and routed into executive campaigns. Widening to `c[a-z]{1,3}o` then swallowed "cargo" and "condo". Fixed with a literal list |
| Screener paged all 37,328 enrollments | 149s per run before a single lead was screened. Now filters server-side to the ~10k that can actually block |

### AI classification — where a model is used, and where it deliberately isn't

Every classifier is **deterministic first, model only for the tail**. On the real
file the title lookup table resolved **1,992 of 1,995** rows, so the model saw 3.
That is the design working. Paying per row for an answer a regex already knows is
the failure mode to avoid, and it's the one most pipelines walk into.

| Job | Runs on | Why |
|---|---|---|
| Seniority + role_type | lookup table → **cheap model tail** | One value from a closed list. Table wins ~99.85%; the tail is a handful of rows |
| Niche + sub-niche | **Claude Sonnet 5** | Multi-value. See below |
| New-source column map | model, once per source | Never per file, never per row |

Model access goes through **OpenRouter**, so which model is a config value
(`OPENROUTER_MODEL`) rather than a code change. `tools/ingest/bench_models.py` scores a
candidate against ground truth before you trust it — we already have 8,386
companies classified with quoted evidence, so "is the cheap one good enough" is a
measurement, not an opinion.

**The tail is optional by construction.** No key, no network, or a malformed
response leaves those rows blank and flagged. A classifier that can fail the whole
ingest is worse than one that occasionally leaves a blank.

#### Why niche stays on the expensive model — measured, 2026-08-06

| Model | Agreement with Sonnet 5 | Cost for all 8,386 |
|---|---|---|
| qwen3.7-flash | **79%** | ~$0.25 |
| qwen3-30b-a3b | 64% | ~$0.12 |
| gemma-3-12b | 33% | ~$0.11 |
| gpt-oss-20b | unparseable output after 249s | — |

Every cheap model fails the *same* way — one value where two apply:

```
kw.com              Franchise + Real Estate Brokerage  ->  Franchise
remax.com           Franchise + Real Estate Brokerage  ->  Franchise
csarealtygroup.com  Property Management + Brokerage    ->  Property Management
```

Multi-value detection is the whole reason `niche` was migrated to multi-select. A
cheap model silently reverts it to single-select — losing the brokerage-with-a-PM-arm
accounts that the migration existed to find.

And the saving isn't real: the backfill is **already done and paid for** (~$12,
one time), and steady state is ~4 genuinely new companies per 2,000-lead file —
a fraction of a cent either way. Degrading the targeting filter to save money we
aren't spending is a bad trade.

Re-run `bench_models.py` when a new cheap model lands; the decision is a number,
so it can be revisited cheaply.

### Still to do

- **Seniority's LLM tail is unbuilt** — unnecessary so far (3 titles in 1,995 fell
  through), so it stays unwritten until a file needs it.
- **Screen has no campaign-state feed.** Without one it falls back to recency
  (`--stale-days`, default 3). Pass Instantly's running-campaign set when available.
- **The resolver becomes an AWS Lambda** when n8n's event path needs it — one
  resolver, two callers. Bulk ingest stays a CLI.

## Open items

| Item | Status |
|---|---|
| 164 wrongly-blocked contacts (140 bounced + 22 soft-no) | ⏸ needs Luka's go |
| crm@ BCC routing before campaigns resume | ⏸ Luka, in Instantly. Verified from mail headers: campaign mail is **not** delivered live to crm@ — the 61,606 messages are a frozen backfill. Without BCC, new email never reaches Attio and the email half of `Last Touched` silently stops counting |
| "Instantly Positive → Close" workflow still ACTIVE | ⏸ n8n id `kgY7wKAprZ93UuFK` — first positive reply after campaigns resume lands in Close, not Attio |
| Job-change detection → Signal record | 📋 free during ingest, v2 |
| ~~sub_niche stays free text~~ | ❌ reversed 2026-08-05 — free text drifted and can't drive routing. `niche` and `sub_niche` are both **multi-select** now; see below |
| Seniority classification | 📋 the other half of Station 3; same swarm pattern as niche |

## Niche + sub-niche — built and run, 2026-08-05

Both fields migrated single-select → multi-select (Attio can't flip
`is_multiselect`, so: rename old to `*_legacy`, create fresh, copy across).
20,608 records migrated, originals still in `niche_legacy` — **the whole thing
is revertible with one script**.

Then all **8,386** candidate companies (Property Management, Real Estate
Brokerage, Other — the buckets a property manager could hide in) were classified
by a swarm of 84 Sonnet 5 subagents reading the Attio `description`. ~20 min, ~$12.

| | Before | After |
|---|---|---|
| Property Management | 1,488 | **1,805** |
| Real Estate Brokerage | 4,464 | 3,132 |
| Other | 2,731 | 4,163 |
| Records with 2+ niches | 0 | **372** |
| Brokerage **and** PM (the dual arms) | 0 | **366** |
| Records with a sub-niche | 0 | **1,659** |

**1,391 companies left the brokerage bucket** because they were never brokerages
— investors holding their own portfolios, developers, law firms, a title agency,
a tax-prep firm. All were eligible for real estate campaigns that morning.

**867 rows abstained** rather than guess. Of those, the 248 leaning PM plus 604
confirmed PMs with no stated property type became sub-niche `PM - General` — we
know they manage property, we don't know what kind, and without a sub-niche they
match no campaign filter and are silently never contacted. The other **619 stay
unwritten** in `niche_review.csv`; they lean Other/Brokerage and include one
record named CBRE whose description is for Babson College.

### What made it accurate

- Agents never touch Attio. They read a chunk, write JSON; a validating program
  does every write. A bad classifier run costs tokens, not CRM data.
- Every row carries a **quoted evidence phrase** from the description. No quote
  available is itself the signal to abstain.
- The **"management ≠ property management"** rule, stated explicitly: PM means
  managing on behalf of *other* owners. An investor managing its own portfolio is
  not a prospect.
- …and the inverse guard, added after calibration caught it: *"says management,
  doesn't say for whom"* is low confidence, **not** a confident rejection. A wrong
  `Other` is invisible — that company is simply never contacted again.

### Gotchas worth keeping

- **Chunk files must be JSONL.** Pretty-printed JSON ran ~1,600 lines; agents
  couldn't read one in a single call, so they re-read files and shelled out to
  paginate — doubling context for nothing.
- **Cap the effort.** At default effort, 150 classifications burned the entire
  64k output ceiling on thinking (~380 tokens/row on a closed-list lookup) and
  got truncated before writing anything. 100 rows at `effort: low` fixed it.
- **The model returns row numbers, never record ids.** A UUID it never types is a
  UUID it can't mistype; the writer joins ids back on its side.
- **Workflow args arrived as a JSON string, not an array** — `Array.isArray`
  failed and a run silently fell back to a 3-chunk default. 3 agents instead of
  84, no error. Default to "everything" so a lost argument under-specifies nothing.

## Decisions log

| Decision | Rationale |
|---|---|
| n8n, not an Attio SDK app | Luka's agents can edit n8n workflows; an SDK app would be invisible to them |
| Enrich separate from Resolve | Batching makes enrichment ~100x cheaper; LLM outage must never block a write |
| Suppress ≠ Deny | A contacted person is real data — write them, just don't queue them |
| 90-day global per contact | Simpler than per-channel; cascades belong inside one campaign sequence |
| Replied-negative = 90-day cooldown, not permanent | Reaching out again after 90+ days is fine |
| Agent decides at segment level | Sees counts by segment, never individual rows — "the driver doesn't ride in the passenger side" |
| Not Attio AI attributes for enrichment | ~250k credits/month needed vs 10k on Pro — about $2.4k/mo |
| Receiver *updates* an existing enrollment, never creates one | By the time any event fires, the person and their Active enrollment already exist — ingest put them there. An event for an unknown person is an anomaly worth logging, not a normal path |
| Enrichment runs for held-back people too | Enrich and screen are independent decisions. Someone you can't contact is still worth keeping current |
| `last_enriched_at` under 30 days → skip enrichment | Repeat scrapes of the same list shouldn't re-pay for the same answers |
| Sub-niche not routable | Free text by choice, and existing values already drift ("Installer-Both", "Single-Family Rental"). Segments key on niche + seniority + signal instead |
| **2026-09-14 — seven `screen:*` account codes** (`account_blocked`, `account_engaged`, `account_in_sequence`, `account_cooling`, `account_exhausted`, `slice_active`, `account_cap`) and one `queue:bench_no_verified_email` code, added to `reasons.py` | `decisions.md` ("Slice", "Reply window / cooldown", "Bench freshness"), `04-decision-layer.md` ("Account state, the table the sweep and the selector share") — the account-sweep rules already decided, now enforced in code rather than by hand |
| **2026-09-15 — review fix-up: `bench_decision` no longer requires the literal string `"Verified"`, `enrich.slice_for_row` reads `outreach_track` instead of a hardcoded `"sales"`, `AccountView.fillable` replaces `available` in `screen._account_codes`** | Same-day review of the 2026-09-14 work found all three wrong: a missing `email_verification` column (every non-finder source) benched every row; the hardcoded approach was the exact bug the WP2 review already fixed once in `schema.py`, just not carried into ingest; and "In sequence" blocking outright made `screen:slice_active`/`screen:account_cap` unreachable and the real account cap ONE, not four |
| **2026-09-15 — WP6b: `screen` flags a suppressed row instead of stopping it; `queue` is now the row's one terminal stop, under the identical code** | A suppressed row was never actually stopped in spirit — it keeps going, still written and enriched — so stopping it at `screen` and passing it at `write` showed the same person as two different outcomes in the funnel. `pipeline.ledger_row` now calls `screen.pass_on(row)` unconditionally and flags every code the screener found (`reasons.SCREEN_SUPPRESSION`); `queue.stop(row, verdict.codes[0], ...)` is the one place a suppressed row now stops. A `--no-queue` run creates no `queue` stage, so it records no terminal stop for these rows at all |
