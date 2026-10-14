# treg bake-off — plan (2026-10-13)

**Question:** on the same 20 accounts, does a people finder built on treg's vendors beat ours on
volume, quality, data depth, cost or speed, and is any single treg vendor worth adding as a step
in our pipeline?

**Most likely useful outcome:** not "switch to treg" but "add vendor X as one step in `find` or
`contact`". The design measures each vendor's added value for exactly that reason.

Background: `treg-people-search-2026-10-13.md` (desk research). Prices and hit rates below are
treg's live catalog API (`/catalog/endpoints/<id>`, read 2026-10-13). Our baselines are October
run reports: find ≈ $0.09/account, 6–9 target people/account, ~65 s/account; contact: 840 found
verified of ~2,160 picks (39%), $0.019 per found email.

---

## 1. The design in one picture

```
            20 accounts: fresh, In-ICP, 10 × 11-50 + 10 × 51-250
                                  │
          identity (ours, free) → shared input: domain, name, company LinkedIn URL
                 ┌────────────────┴────────────────┐
          ARM A: ours                         ARM B: treg
   find: 4 LinkedIn pulls (Apify)        discovery: Icypeas · Hunter domain search
        + team pages + Exa repair              · Findymail employees (+1 if the pilot earns it)
                 │                                  │
         persona.py label  ◄──── same judge ────►  persona.py label
                 │                                  │
   contact: convention → Findymail →    emails: Hunter-found → Kitt → Tomba → Hunter finder
     Prospeo → AMF → Icypeas → Enrow      (ALSO run on Arm A's people = the email head-to-head)
     → vulnv                                        │
                 └────────────────┬────────────────┘
                  REFEREE: tools neither arm used
        emails: MillionVerifier + BounceBan + our MX catch-all probe
        people: LinkedIn current-job check + blind web audit
                                  │
     compare A · B · A+B (the combined result, worked out on paper, no extra spend)
     on volume · quality · depth · cost · speed · reliability
```

## 2. Why it's built this way

- **Same accounts, same input, same judge.** Both arms start from the identity station's output
  and both arms' titles go through our `personas.json` rules. A difference in "who counts" can
  then only come from the data, not from different labeling.
- **Explicit vendors, never treg's routed `treg.*` endpoints.** The routed endpoints bill misses
  across up to 16 child vendors and hide which vendor answered. We want each vendor's
  contribution so we can lift one into our pipeline.
- **HarvestAPI excluded from Arm B.** It is the same LinkedIn data our Apify pulls already buy;
  including it would make Arm B a clone of Arm A.
- **Email head-to-head on the same people.** Arm B's email steps run on Arm A's people too. That
  is the only clean comparison of email finders (same names in, different vendors out). Arm A's
  email steps can't run on Arm B-only people without banking them first, so that direction is
  skipped.
- **A referee neither arm owns.** Arm A filters by vulnv; Kitt's finds include Kitt's own
  verification. Grading either arm with its own verifier would flatter it. MillionVerifier
  ($0.0018) and BounceBan ($0.004, catch-all specialist) grade every email from both arms.
- **A pooled truth set.** Each account's truth = everyone either arm found, deduped
  (`merge.py` name keys), each person confirmed or rejected by the referee. Each arm's recall is
  its share of the confirmed pool. This is the standard way to measure recall when nobody has
  the full answer key.
- **Rules written before the run.** Thresholds in §6 are fixed before any data comes back, so
  results can't move the goalposts.

## 3. Arm B: the treg system ("where treg fits")

treg fits the stations that buy data: discovery, email, verification. It does not fit our free
stations (identity, team-page reading, persona labeling, merge), so Arm B reuses ours there.

| Station | Vendor via treg | Price (catalog) | Catalog hit rate | Why it's in |
|---|---|---|---|---|
| Discovery | `icypeas.people.search` | $0.0004 per row | 38% | Cheapest; LinkedIn-derived index; filters by company website + title |
| Discovery | `hunter.companies.emails` | $0.0025 per person | 35% | Different source (web crawl, not LinkedIn); returns emails with the names; may reach small firms with weak LinkedIn |
| Discovery | `findymail.search.employees` | $0.0198 per person | 32% | Domain + exact titles; was subscription-walled for us |
| Discovery (pilot decides) | `aiark.people.search` or `crustdata.people.search` | $0.0026 per success / $0.009 per row | 22% / 37% | Only kept if the pilot shows target people the others missed |
| Email | `trykitt.people.email.find` | $0.005 per find, misses free | 38% | Cheapest finder; resolves catch-all inside the find |
| Email | `tomba.people.email.find` | $0.0089 per find | 21% | Second step after Kitt |
| Email | `hunter.people.email.find` | $0.0245 per find, misses free | 9% | Last step |

Dropped on the evidence: LeadMagic people search ($0.025 per person, 10% hit rate) and Exa
people search (our 2026-09-10 test: 13% of its names verified).

**Arm B, step by step, per account:**

1. Discovery: all vendors in parallel. Titles come from one shared file built from
   `config.json` `persona_pulls`, so both arms ask for the same titles. Per-persona result caps
   match ours: C-suite 50, ops 15, leasing managers+ 10, agents 5.
2. Label with `persona.py`, merge with `merge.py` (one person per LinkedIn URL / name key), tag
   every row with every vendor that returned it.
3. Emails: a Hunter domain-search email with confidence ≥ 90 is used as found. Everyone else goes
   Kitt → Tomba → Hunter finder, stopping at the first find.
4. The same email steps run on Arm A's people (the head-to-head).

**Every treg call carries:**

- `Cache-Control: no-cache`: live data, not treg's stored answers
- `X-Treg-Route-Max-Cost`: a hard ceiling per call
- `Idempotency-Key`: a retry can't pay twice

It logs: `X-Treg-Call-Id`, `X-Treg-Cost-Micro`, `X-Treg-Cache` and latency.

**Two settings for the run:**

- Turn treg's answer archive off for our team (`treg org archive off`) so prospects' data isn't
  stored there.
- Any vendor returning zero people on 5 straight accounts raises an alarm at the top of the
  report.

## 4. Arm A: ours, as it runs in production, with one change

1. `python3 -m tools.finder find --accounts-file exp20.txt --label bake-A` (writes CSVs only)
2. Bank the found people through `tools.ingest`. This is the normal production step and writes
   Attio. It's needed because `contact` only takes Attio person record ids.
3. `contact` **dry run** on a picks file listing **every** target person at the 20 accounts, not
   just the planner's 1 per level. A dry run makes no Attio writes and no campaign-queue posts,
   but the vendor lookups still cost money.
   - Why everyone: both arms are compared at full depth.
   - The production-shaped number (best pick per level) is worked out from the same data
     afterwards.

## 5. What we measure (the axes)

The headline number is **sequence-ready leads per account**: confirmed target people with a
referee-valid email, shown by level. The cost headline is **dollars per sequence-ready lead**.

| Axis | Metrics |
|---|---|
| Volume | target people per account by level (L1–L4); found by A only / B only / both; recall against the pooled truth set; accounts with ≥1 L3/L4 found; accounts where nobody was found |
| Quality | precision (share of found people the referee confirms: real, currently at the account, right persona); wrong-company rate; referee-valid email rate; catch-all share; email agreement on the same people |
| Data depth | share with a public LinkedIn URL (needed by the LinkedIn engine), with an email, with a referee-valid email; extra fields returned free (location, seniority, start date, phone) |
| Cost | $ per account · per confirmed target person · per valid email · per sequence-ready lead; split by station; the extra cost per extra lead of A+B over A |
| Speed | wall clock for all 20 (both arms started at the same minute); per-account median and slowest 5%; per-station time |
| Reliability | failed calls, treg "provider out of capacity" errors, refusals, retries, by vendor |

Quality is checked two ways:

- **Automated:** every person with a LinkedIn URL gets a current-job read (Apify profile
  scraper, $0.004). Do they still work at the account, and does their title match the persona?
- **Blind audit:** every person only one arm found, plus 20% of the people both found, goes to a
  Claude subagent that doesn't know which arm found them. It checks the company site, LinkedIn
  and Exa against a fixed rubric (real person? currently at this company? which persona?) and
  must cite a URL for every verdict.

Caveat on the LinkedIn check: our arm's people come from LinkedIn, so they pass that check
almost automatically. The blind audit is the referee that isn't tilted toward us.

## 6. Rules fixed before the run

- **R1, add a treg discovery vendor to `find`:** it adds ≥ 15% more confirmed L2–L4 people across
  the 20 accounts than Arm A alone, at ≤ $0.05 per added confirmed person, with precision ≥ 85%.
- **R2, add a treg email vendor to `contact`:** on Arm A's own people, it lifts referee-valid
  emails by ≥ 10% over our waterfall, at ≤ $0.03 per added valid email, and ≥ 90% of what it
  returns is referee-valid.
- **R3, replace our system:** only if B ≥ A on sequence-ready L2–L4 leads per account, AND B's
  cost per lead ≤ A's, AND B's precision is within 5 points of A's.
- **R4, reliability gate:** a vendor with > 5% treg-side failures in the run can't become a
  production step, whatever its numbers.
- **Sample size:** 20 accounts (~150–250 people) detects big differences (≥ 1.5×), not small
  ones. Anything within ±15% is a tie; extend to 50 accounts before acting on it.

## 7. Account selection

- 20 accounts from the In-ICP pool:
  - never searched (`people_found_at` empty), not in any open batch
  - pre-check verdict `in_icp`
  - 10 × 11–50 and 10 × 51–250
- Drawn at random with a recorded seed, so it can be re-run.
- Fresh accounts, so neither arm (nor treg's archive) has seen them. Whatever we pay to find gets
  kept ("bank everyone found").
- 2 more accounts, outside the 20, for the pilot.

## 8. Build and run

| # | Step | Who | Time | Spend |
|---|---|---|---|---|
| 0 | Sign up at treg.to, top up $20 (auto top-up off), put the token in `.env` as `TREG_TOKEN` | Luka | 10 min | $20 prepaid |
| 1 | One hand-made live call per endpoint; archive off; check whether a `contact` dry run's finds are reused on a later apply | Claude | 30 min | < $0.50 |
| 2 | Flowchart of both arms in `context/flowcharts.html` for sign-off (repo rule: diagrams before code) | Claude → Luka | 30 min | — |
| 3 | Build the harness in `tools/finder/bakeoff/`: Arm B runner, referee, compare. Reuses `persona.py`, `merge.py`, `mxprobe.py`, the Apify seam. Ledgered report, `--cap-usd`, fixtures, no Attio writes. Deleted or promoted after the readout | Claude | 2–3 h | — |
| 4 | Pilot on 2 accounts; pick the 4th discovery vendor | Claude | 30 min | ~$1 |
| 5 | Run both arms on the 20, same start time | Claude | ~1 h | ~$4 A + ~$10 B |
| 6 | Referee: verifiers, LinkedIn reads, blind audit | Claude | 1–2 h | ~$3 |
| 7 | Readout: `context/research/treg-bakeoff-2026-10-XX.md` (tables per axis, per-vendor added value, verdict against R1–R4) | Claude → Luka | 1 h | — |

**Total:** about one working day of agent time, about $20 of spend, about 30 minutes of Luka's
time (sign up, flowchart sign-off, readout).

## 9. Defaults (Luka can override any)

- **Arm A's people get banked during the run.** It's the normal production step, and `contact`
  needs it.
- **Arm B's people are held until the readout.** After it, bank the referee-confirmed ones
  through ingest, so nothing we paid for is lost. Not banked automatically, because it's a new
  data source in the CRM.
- **No send test.** Email quality is judged by the referee. A bounce test (sending to both arms'
  emails, tagged by arm) is a later, optional step.
- **Out of scope:** phones (never paid for), LinkedIn presence verdicts, opener research,
  dispatch.

## 10. Step 1 results: hand tests (2026-10-13, $0.19 of the $1 promo)

Test account `signaturemanagementcorp.com`. Our system found 14 target people there and graded 4
emails Verified.

| Endpoint | Result | Cost | Time |
|---|---|---|---|
| `icypeas.people.search` | 8 target people with public LinkedIn URLs and locations; 2 agents we didn't have. **The domain filter returns 0; it needs the LinkedIn company name** (free `.count` route to find the right name) | $0.003 | 1.8 s |
| `hunter.companies.emails` | 6 named people with titles, emails and public LinkedIn URLs, 1 senior person we didn't have; flags the domain accept-all | $0.049 | 1–3 s |
| `findymail.search.employees` | 2 presidents only; the retry hit a treg 503 ("database pool saturated", not billed) | $0.020 | 25 s |
| `crustdata.people.search` | first row a retired person; needs title filters | $0.027 | 1 s |
| `aiark.people.search` | treg fixes it at 1 result per call → dropped from discovery | — | — |
| `trykitt.people.email.find` | kscott@ found, "valid-risky" (Barracuda gateway) | $0.005 | 20 s |
| `tomba.people.email.find` | mmiller@ found, but its title is stale ("director revenue management") | $0.0089 | 24 s |
| `hunter.people.email.find` | ahanes@ found, but it's a pattern guess ("generated") and was billed anyway; one try hit the treg 503 | $0.0245 | 3 s |
| `millionverifier.people.email.verify` | kscott@ = catch_all / risky | $0 | 4 s |
| `bounceban.people.email.verify` | kscott@ = deliverable, score 99, accept-all domain | $0.004 | 1.5 s |

- The domain is catch-all, but our system graded 4 addresses there Verified. Our MX catch-all
  probe is off by default. The referee step will show how common this is.
- Team settings: answer archive off (`archive_opt_out_at` 2026-10-13); overflow relay left on.
- Still open: whether a `contact` dry run's paid finds are reused on a later `--apply`.
