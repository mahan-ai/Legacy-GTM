# Session log — contact sourcing (the people lane)

**2026-08-12 → 08-13.** The third effort, alongside the outreach machine and the
account sprint. One question:

> The 904 in-ICP property-management accounts already in Attio hold **1.5 people
> each**. How do we get them to 10, what does it cost, and what breaks?

**Outcome: answered and measured. Nothing built, nothing deployed.**

Companions: `status.md` (whole-project state) · `bakeoff-results.md` (the numbers)
· `target-roles.md` (the 29 roles) · `prospecting-systems.md` (the ledger).

---

## 1 · How the question changed three times

The scope moved as you corrected it, and each move mattered:

| # | Framing | Who changed it |
|---|---|---|
| 1 | "Bring the leads into the system" | opening ask |
| 2 | Two input lines — **find accounts** vs **find people at accounts** | you |
| 3 | People only, **all roles not just leasing** — managers, CFOs, COOs, VP Ops, maintenance | you |
| 4 | **No emails.** Name + title + company + LinkedIn; a separate waterfall resolves the address | you |

Move 4 is the one that reorganised everything downstream — see §5.

---

## 2 · Timeline

### Phase 1 · Census — what's actually in the CRM

Pulled every company and person out of Attio into local JSON (read-only,
~20,988 companies · 37,444 people) rather than reasoning from the TAM sheet.

```
PM companies                       1,805
in-ICP (11-50 · 51-250)              904      582 + 322
people at those 904                1,337      = 1.48 per company
companies holding exactly 1 person   662      73% of the base
```

Three findings that redirected the work:

- **1,019 of 1,337 people have no job title at all** — not an unclassified
  title, an empty field. So the "enrich backfill" I opened by recommending was
  worth ~34 people, not 1,053. It is a **sourcing** problem, not a labelling one.
- **280 of 284 classified people are Owner/Founder or C-suite.** Zero Property
  Managers, zero Leasing, zero Maintenance — the three departments every one of
  the 8 campaigns is written for.
- **97% have already been contacted** (1,298 of 1,337). The base isn't
  unenriched, it's burnt.

### Phase 2 · The systems ledger

First draft split the work into 12 systems. You pushed back — *"some of these
are universal across all… you need to qualify regardless"* — which was right.
Rewritten into three layers where **only one multiplies per source**:

```
FIND     F1 account finders · F2 contact finders        ← the only per-source layer
PIPE     qualify · resolve · enrich · verify · write    ← one, regardless of source
CONTROL  ledger · selector · scheduler · scorecard ·
         coverage meter · refresh                        ← one, regardless of source
```

11 systems, 3 already built (resolve, enrich, write+queue). Adding a source is
an adapter entry, never a project — the `sources.py` pattern that already exists.

Also specified the state model you asked for: `last_prospected`,
`prospecting_status` (Never/Done/Partial/**Dry**/Blocked), 180-day cooldown, and
a priority rule of *targetable minus held* rather than oldest-first.

### Phase 3 · Research — F1, then F2

**F1 account finders** (`account-finders.md`) — six families. The gate that
splits them is *does the source carry company size*, because 65% of US PM firms
are under 5 employees. Also established that **Google Maps is contractually
unusable** for list-building (Maps ToS §3.2.3 plus the Additional Terms ban on
building mailing lists), which was not a cost question but a licence one.

**F2 contact finders** (`contact-finders.md`, `people-sourcing-playbook.md`) —
46 vendors across roster APIs, LinkedIn scrapers, own-seat tools, agentic
search, and done-for-you shops. Plus how the TAM agencies actually fulfil:
write-to-table, dedupe by domain before enrichment, a primary gate that kills
60–80%, rank-and-select per company, field-level waterfalls.

### Phase 4 · The role dictionary

You pointed me at the *Roles & Synonyms* tab. Loaded 39 roles, **dropped the 10
L0s** on your instruction, leaving **29 targets** across 6 departments
(`target-roles.md`). They collapse into three query clusters — Ops & Leadership,
Leasing & Growth, Maintenance & Finance — which is what the bake-off ran on.

Dropping the L0s also corrected my own arithmetic: removing Bookkeeper and AP/AR
took the "hard to reach" set from ~31,700 down to ~26,000.

### Phase 5 · Blocker check before testing

You called the plan naive, correctly. Ran the input requirements against real
data instead of assuming:

```
have a domain                 904 of 904   100%    ← every strategy needs this
have a LinkedIn company URL   892 of 904    99%
people held who have LinkedIn         69%          ← substrate ceiling proxy
need to reach 10 per company       +7,703
```

And found the thing that would have broken the queries: **79% of in-ICP
companies (711 of 904) have the domain string as their company name** in Attio.
Name-based search was dead on arrival without a resolution step.

### Phase 6 · The bake-off — 08-13

You supplied Exa and Apify keys (added to `.env`, which is gitignored — verified
before writing). Built two harnesses that write to disk so results never entered
the chat, and ran both against **the same 40 real accounts** — deliberately the
ones holding fewest people, 20 per band.

Scored strictly: a person counts only if named, with a LinkedIn URL, in a
**current** role, at the **target** company, mapping to one of the **29**
targets. L0 roles score zero.

---

## 3 · What it measured

| Arm | Band | n | **Usable / company** | Spend | Per person |
|---|---|---|---|---|---|
| **Exa** | 11-50 | 19 | **9.5** | | |
| **Exa** | 51-250 | 20 | **18.2** | | |
| **Exa** | all | 39 | **14.0** | **$2.92** | $0.0054 |
| **Apify** | 11-50 | 9 | **12.8** | **$0.09** | $0.0008 |
| **Union** | 11-50 | 9 | **15.4** | | |

- **526 of 545 Exa finds are net-new** — 3.5% already in Attio.
- The two sources agree on 60% and each finds a distinct 40%. **Union beats
  either alone by 1.25x.** One company returned nothing from Exa and 15 from
  Apify, so single-source failure is real.
- **1,420 per-query hits → 811 unique people** (1.75x duplication). Three
  clusters genuinely add people rather than repeating.
- Extrapolated to all 904 accounts: **~$66 Exa alone** for ~11,900 net-new
  against a need of 7,703. **~$165 for both.**

---

## 4 · Five things I had wrong, corrected by data

1. **"Run the enrich backfill first — highest-value hour left."** Worth ~34
   people. 1,019 rows have no title to enrich.
2. **"10 per company at 11-50 is above the findability ceiling; expect 6–7."**
   Measured 9.5 / 12.8 / 15.4.
3. **"Maintenance and finance — ~26,000 people with no good source."** Both arms
   returned ~2.1 maintenance+finance people per company.
4. **"State licence rosters are the largest and cheapest people source."** They
   carry **no job title**, so under your output contract they emit nothing
   usable. Demoted to a completeness cross-check.
5. **"Exa's people benchmark doesn't cover this ICP, treat as unknown."** It
   works here — 67–68% of everything returned is an on-target role.

---

## 5 · The decisions that hold

**Email is out of scope for the finder.** Contract is `first_name · last_name ·
job_title · company · linkedin_url`. This is what demoted licence rosters and
promoted the two roster/scrape routes.

**Join on the LinkedIn company URL, not the company name.** Name matching was
36% of matches and produced at least one confirmed wrong resolution
(`acmhoa.com` → "Lakewood Realty Co"). Attio holds the company LinkedIn URL for
892 of 904 accounts and Apify returns `companyLinkedinUrl` on every position —
that removes the whole failure class.

**Rank and select per company; never take everyone.** Your 29-role × 5-band
dictionary is the scoring function.

**Don't trust vendor seniority fields.** Take the raw title string and run it
through our own classifier, which already resolves 1,992 of 1,995 with no model
call.

---

## 6 · Blockers found — all real, all measured

| # | Blocker | Consequence |
|---|---|---|
| 1 | **Apify free tier = 10 runs total**, 25 items per run | Cut the Apify arm off at 10 of 20 companies; every Apify company was 11-50. Scale needs a paid plan |
| 2 | Apify returns **obfuscated LinkedIn URNs** (`/in/ACwAAD1Vs…`) | Fine for dedupe; may not resolve in the email waterfall |
| 3 | **79% of in-ICP companies have no real name** | A company-resolution call ($0.007) is mandatory before people queries |
| 4 | Name-based company matching | 36% of matches; ≥1 confirmed wrong. Fixed by joining on LinkedIn URL |
| 5 | Apify "all at once" mode caps at 20 companies, degrades above 10 | One run per company |
| 6 | Some accounts may not belong in the ICP | `12oaks.com` → "12 Oaks Senior Living", `ajbconsulting.biz` → "AJB Consulting". Part of the small-band gap is data quality |

---

## 7 · Current state

**Built: nothing.** This lane produced measurement and design, no code in
`tools/ingest/`. No station, no adapter, no scheduled job. Everything below is a
document or a key.

| Artefact | State |
|---|---|
| `prospecting-systems.md` — 11-system ledger | Written, uncommitted |
| `account-finders.md` — F1, six families | Written, uncommitted |
| `contact-finders.md` — F2 | Written, uncommitted |
| `people-sourcing-playbook.md` — 46 vendors + agency fulfilment | Written, uncommitted |
| `target-roles.md` — the 29 targets | Written, uncommitted |
| `bakeoff-results.md` — measured results | Written, uncommitted |
| `EXA_API_KEY`, `APIFY_TOKEN` in `.env` | Present, gitignored, working |
| **The 545 people the bake-off found** | **Lost** — see below |

### The evidence is already gone

The raw bake-off output — 811 scored people, the 6.2 MB Exa response file, the
Attio census — lived in session scratch and **has been deleted**. Only
`bakeoff-results.md` survives. Re-running costs $2.92 and ~20 minutes, so this
is cheap to recover, but it is a concrete demonstration of the risk `status.md`
flags: **three weeks of work sits uncommitted on one laptop, and the first thing
to disappear already has.**

---

## 8 · Resume

1. **Commit.** Six docs from this lane are untracked, alongside everything else.
2. **Decide the lane** — this work is the *contacts* lane, a third option
   alongside the Accounts and Sending lanes in `status.md` §6. It is the
   cheapest of the three (~$66–165 in data) and the only one with measured unit
   economics.
3. **If contacts:** build the F2 station — resolve company → 3 cluster queries →
   classify titles against the 29 roles → dedupe on LinkedIn URL → merge-safe
   write via the existing `write.py`. Roughly a day.
4. **Still untested:** Apollo's 0-credit people search (no key); whether a 4th
   query cluster keeps adding people; title accuracy against live profiles;
   Apify yield at 51-250.
