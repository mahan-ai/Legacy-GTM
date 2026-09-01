# Prospecting systems ledger

The machine that fills the top of the funnel. F1, F2, and the control layer
are **future tools** (`tools/README.md`), not new stations inside ingest.

Two inputs:

```
find companies   →  Attio companies
find people at companies we hold  →  Attio people  →  Campaign queue
```

No single database has everything, so the *finding* is many sources. But
everything after the finding is the same work no matter where the row came
from — you qualify, dedupe, enrich, verify and write identically whether the
name arrived from a licence file, a team page or a bought list.

**So only one layer multiplies per source. Everything else is built once.**

That's already the shape of `tools/ingest/`: `sources.py` holds one `Mapping` per
source, and stations 1–6 are universal. Prospecting is not a new pipeline —
it's new finders in front of the pipe that exists, plus a control layer that
decides what to work on.

Status: **BUILT** · **PARTIAL** · **NEW**.

---

## The ledger

### Layer 1 — FIND · the only layer that multiplies

| # | System | Scope | What it does | Status |
|---|---|---|---|---|
| F1 | **Account finders** | one per source | Emit company rows from a source. Licence files, map data, software footprints, bought lists, directories. | NEW |
| F2 | **Contact finders** | one per source | Given a domain, emit people rows. Team pages, licence rosters, roster APIs, search, job posts. | NEW |

Every finder emits the **same row shape**. That single contract is what keeps
the next two layers universal — and it's why a new source is an adapter, never
a project.

### Layer 2 — PIPE · one, regardless of source

| # | System | What it does | Status |
|---|---|---|---|
| P1 | **Qualify** | Company: is it PM, what sub-niche, what size, in ICP? Person: real human, right role, in scope? | PARTIAL |
| P2 | **Resolve** | Match before create — 20,988 companies, 37,444 people. Never duplicate. | BUILT |
| P3 | **Enrich** | Title → seniority/role. Description → niche. Deterministic first, model for the tail. | BUILT |
| P4 | **Verify** | Email deliverable, person still employed there. Two different checks. | PARTIAL |
| P5 | **Write + queue** | Merge-safe, fills blanks only, eligible people land on the Campaign queue. | BUILT |

### Layer 3 — CONTROL · one, regardless of source

| # | System | What it does | Status |
|---|---|---|---|
| C1 | **Prospecting ledger** | Per-account state: last prospected, what came back, what's still missing. Stops us re-running the same account forever. | NEW |
| C2 | **Work selector** | Picks the next N accounts. Cooldown filter + priority rule. | NEW |
| C3 | **Scheduler** | Runs on a cadence, at fixed volume, inside a cost ceiling. | NEW |
| C4 | **Evidence + source scorecard** | Every row carries which finder produced it. Rolls up to hit-rate and cost per source, so a bad finder dies with data. | NEW |
| C5 | **Coverage meter** | Where the gap is — accounts held vs TAM, people held vs targetable, which roles missing per account. Points C2. | NEW |
| C6 | **Refresh** | People churn and companies change. Re-run the 37,444 on a cycle, not just new rows. | NEW |

Nine systems to build. Three exist. Two of the nine are the finders; the other
seven are built once and never again.

---

## C1 — the state model

Fields on the **company** record:

```
last_prospected        date     when the finders last ran
prospecting_status     option   Never · Done · Partial · Dry · Blocked
people_found_last_run  number   0 means the finders came back empty
```

Re-prospect rule: `last_prospected <= today - 180d`.

`Dry` is a separate state from cooled-off. An account the finders failed twice
should sink down the queue, not retry at full cost every six months forever.

## C2 — the priority rule

Cooldown alone gives "oldest first", which spends the same budget on a 12-person
firm and a 200-person one. The gap should drive it, not the date:

```
priority = (targetable people at this size) − (people we already hold)
           in-ICP, not in cooldown, not Dry
```

A 51-250 account holding 1 person is worth ~50 leads. An 11-50 holding 6 is
worth ~7. Same run cost.

---

## Source candidates

Not a decision — the search space. Each becomes one finder, and each gets scored
by C4 on real accounts before it's trusted.

### Company finders

Researched 2026-08-12 — full write-up with sources, costs and legal posture in
**`knowledge/sourcing/account-finders.md`**. Six families:

| Family | Size signal | Cost | Legal |
|---|---|---|---|
| Statutory registries (FL/TX/CA/AZ/CO licence + HOA files) | No | Free | Cleanest |
| Software footprint (CT logs, Bloomberry, BuiltWith) | Bloomberry: yes | Free–low | Clean |
| Listing platforms (Apartments.com management endpoint) | **Portfolio size** | API/proxy fees | Grey |
| Hiring signals (TheirStack, Crustdata, LinkUp, Adzuna) | **Yes** | API credits | Clean |
| Purchased lists (Openmart, PublicLeads, Data Axle) | Claimed | $9–$105 | Clean |
| Google Maps | No | ~$49/1k | **ToS prohibits list-building** |

### People finders

Researched 2026-08-12 — full write-up in **`knowledge/sourcing/contact-finders.md`**.

The split that organises it: **who works there** (name + title) is the hard
part; **how to reach them** is derived, and costs cents.

| Family | Gives | Cost | Note |
|---|---|---|---|
| **State licence rosters** | Name + employer, **no title** | Free | ~44 states; salesperson licences mean line-level PMs are in the file. ~90K of 146K in-ICP targetable |
| **Team pages** | Name + title | ~$0.01/company | Most reliable at sub-200 employees. Emails on these pages are almost never real |
| **Roster APIs** | Name + title + LinkedIn | 20 people per credit (LeadMagic) | Department/seniority filters matter more than price |
| **Exa `category:people`** | Structured name/title/company/dates | **$7/1k requests** | ~$19 for the whole 904-account base |
| **Property-side** | On-site and leasing-office staff | API fees | Apartments.com, job posts, BBB, review signatures |
| **Email pattern + verify** | The contact | ~$0.003–0.012 | Learn the convention once per company, then it's free |
| **X / Twitter** | Bio-keyword profile search | $0.01/1k profiles | Wrong audience — PM staff aren't there |

---

## Open questions

1. Where does `employee_range` come from for a net-new company? Without it, P1
   can't decide ICP membership and C2 can't prioritise.
2. ~~Do licence rosters list line-level PMs?~~ **ANSWERED 2026-08-12: yes, in
   ~44 states.** A salesperson licence is sufficient for PM work under a broker,
   so line staff are in the file — and FL/TX/AZ/OR carry employer linkage. But
   the file has **no job title**, which dispatch segments on.
3. Cascade stop rule — N people per account, or N per department? Exa Websets
   exposes `maxPeoplePerCompany` for exactly this; our own cascade needs the
   same knob.
4. Does a person need a verified email to enter Attio, or do we hold the name
   and resolve contact later?
5. Companies or people first: 13% account coverage vs 6% people-depth coverage.
