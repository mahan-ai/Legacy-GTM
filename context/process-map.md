# The GTM loop, mapped — current state vs desired state (2026-09-14)

One document, every box on Luka's whiteboard, with the same three tags
throughout:

- **BUILT** — code in this repo, tested, has run in production.
- **MEASURED** — ran once as a throwaway script; the numbers survive, the code
  does not.
- **DESIGNED** — exists in docs only.

Read this before writing the implementation plan. It says what exists, what
was proven, and what is still an idea. **Per-node detail lives in
`process/README.md` and its ordered files 01–06, `status-board.md`, `e2e-tests.md` and `implementation-plan.md`**; this page is the map, those
are the territory. Companions: `system.md` (architecture),
`process/01-crm-schema.md` (every Attio field), `history/status.md` (verified state).

---

## 0 · The loop in one picture

```mermaid
flowchart LR
  FA[Find accounts<br/>MEASURED] --> CRM[(Attio<br/>BUILT)]
  PL[Planner sheet<br/>demand per lane] --> SEL
  CRM --> SEL[Select accounts + people<br/>BUILT]
  SEL --> FP[Find people<br/>BUILT]
  FP --> ING[Ingest<br/>BUILT]
  ING --> CRM
  CRM --> GATE[Gate: pre-flight<br/>BUILT]
  SEL --> HOOK[Research + hook<br/>L3/L4 only, LLM<br/>BUILT, Luka reviews manually]
  HOOK --> GATE
  GATE --> SEND[Enroll, push, dequeue<br/>BUILT]
  SEND --> INST[Smartlead<br/>2026-09-16]
  INST --> EV[Events back<br/>BUILT]
  EV --> CRM
  EV --> HUM[Human: replies]
  CRM --> SWEEP[3-week sweep<br/>account state<br/>BUILT]
  SWEEP --> SEL
  SEND --> PL
```

The loop closes in two places that the whiteboard originally lacked: events
change account state, and the 3-week sweep returns accounts to Select.

**2026-09-16.** Node states above are current against `status-board.md`
(read there for per-node detail); `SEND --> INST` is drawn as `Instantly` in
the original whiteboard shape, but the live sender is Smartlead. Instantly
receives no write of any kind again (`decisions.md`, rule 12).

---

## 1 · Find accounts — MEASURED, run by hand

**What it does.** Turns the TAM (US property-management firms, 11–250 staff)
into verified ICP accounts in Attio.

**Current state.** Four pulls, each run manually in a session:

| Source | Method | Result |
|---|---|---|
| Instantly SuperSearch mass pull (09-01) | 2,500 credits, title "Property Manager", size 10–250 | 2,177 companies → website classification swarm → **1,033 verified ICP accounts imported** |
| APM directory (09-05) | sweep + re-verification | 1,082 rows |
| Google Maps pilot + wave 1 (09-07/08) | Maps + classification | 675 icp, 464 owner-operator, **55% not-PM** |
| Maps tranche 1, 7 mid-metros (09-13) | same | 587 in-ICP; base ~5,350 |

Held today: ~1,893 ICP-size PM companies with `niche`, `sub_niche`
(Third-party PM / Owner-operator), `employee_range` (weak: 4 of 50 sampled
were mis-sized).

**Desired state.** A `tools/accounts/` step that takes a source file, runs the
classification swarm, stamps sub-niche and size, imports. The classification
step is mandatory on every source (Maps is 55% noise).

**Retired.** Instantly credits for anything (Luka, 09-11; plan lapses 09-18).

---

## 2 · CRM (Attio) — BUILT

Objects: `companies`, `people`, `campaign_enrollments`, list `Campaign queue`.
Full field map with who writes each: `process/01-crm-schema.md`.

Fields the loop depends on: company `domains`, `linkedin`, `niche`,
`sub_niche`, `employee_range`; person `target_level` (L1–L4), `role_type`,
`seniority`, `email_verification` (Verified / Invalid; **needs a third
"catch-all, unconfirmed" state**), `outreach_track`, `outreach_hook`,
`outreach_evidence`, `do_not_contact`, `contact_status`; enrollment
`campaign_name`, `instantly_campaign_id` (history), `smartlead_campaign_id`,
`smartlead_lead_id`, `provider` (added 2026-09-16), `outcome`, dates.

**Gotchas that cost us data** (all in `tools/ingest/CLAUDE.md`): PUT by id
ignores name components (PATCH + `full_name` required); `record_id $in` fails
above 200 values (use `$or` batches); select options must be created before
writing; never `PUT ?matching_attribute=`.

**Not in the schema yet.** Account outreach state (Available / In sequence /
Engaged / Cooling / Exhausted) is derivable from enrollments but nothing
computes it. Person `slice` (function × seniority) and `bench` flag. Company
`email_convention`.

---

## 3 · Find people — MEASURED, not built

**What it does.** Given an account, produce senior people with verified work
emails, and write everyone found (with or without email) to the CRM.

**Current state, per step.** Every step ran once on the same 50 accounts
(2026-09-10/11); the scripts lived in a session scratchpad and are gone.

| Step | Provider | Current state | Measured |
|---|---|---|---|
| 1. Roster | Apify `harvestapi/linkedin-company-employees`, Short | MEASURED | ~30 per account, 43 of 48 covered, $0.07 per account. URLs are obfuscated URNs |
| 2. Classify + rank | title classifier in `tools/ingest/enrich.py` **(BUILT)**; ranking by hand | half built | roster mix L4 8%, L3 16%, L2 11%, L1 34%, unmapped 31% |
| 3. Resolve + employer check | Apify `harvestapi/linkedin-profile-scraper` | MEASURED | 10 of 10 URN → public slug, $0.004, catches leavers |
| 4. Convention | our code (lost); 22 domain patterns survive as JSON | MEASURED | 46% of roster names verify where a pattern is known; 11% blind guessing |
| 5. Finders, pay on found | Prospeo (paid, 5k credits), Findymail, Anymailfinder, GetProspect (keys in `.env`); adapters lost | MEASURED | on the hard residual: Findymail 20%, Prospeo 19%, Anymailfinder 18%, GetProspect 22% on 40; zero disagreements with proven addresses; each finds ~15 people per 130 the others miss |
| 6. Verify | Apify `vulnv/email-validator` | MEASURED | 217 of 218 agreement with Instantly, $0.002; 19% of TAM domains are catch-all |
| 7. Hand off | CSV into `tools/ingest` **(BUILT)** | CSV built by hand so far | |

**The funnel on 50 accounts** (all numbers from the surviving files):

| | Count | Per account |
|---|---|---|
| Roster names (Apify) | 1,449 | 29 |
| Unique names incl. Exa (Exa retired: 13% real) | 2,549 | |
| Senior, L2–L4 | 1,091 | 22 |
| Verified email after SuperSearch + convention + Apify email mode | 202 | 4.0 |
| + Prospeo, new people | 96 | |
| **Emailable senior people** | **298 (27% of senior names)** | **6.0** |
| Accounts with at least one | 39 of 50 | |
| Pushed to ingest | **0** — the bake-off wrote nothing to Attio | |

Why 27% and why it rises: three of six sources were folded in; convention
covered half the domains and every paid find seeds another; catch-all domains
(19%) are counted as failures today. Expected at steady state: 40–50% of
senior names, 8–10 emailable per account, against a cap of 4 you may contact.

**Retired from the design.** Instantly SuperSearch (credits), Exa people
search (13% real), Apify email mode below ~50 staff (4 addresses in 119
profiles), Apify Store finder actors (3 of 3 failed), Hunter free plan (50
searches counted per request, burned with no record).

**Desired state.** `tools/finder/`, one command per account batch:

1. Input gate: account Available and has a company LinkedIn URL (Exa finds a
   missing URL; 2 of 50 needed it).
2. Roster → classify → **rank per slice**, 4–10 names → resolve slug and
   employer.
3. Convention on ranked names; **loop**: every verified find from a paid rung
   re-seeds the domain and re-runs convention before the next credit.
4. Finders in measured order, each sees only the previous rung's misses,
   misses free. Apify email mode only above ~50 staff.
5. Verify; catch-all exits to its own state; **rung log** (found, verified,
   cost) per run — the log re-orders rungs monthly.
6. Write everyone to Attio via ingest, bench flagged; convention stored on
   the company.

Vendor evidence: `research/email-finder-quality-evidence-2026-09-11.md`
(nobody reaches high confidence; independent tests run at half vendor
claims), `research/contact-finder-input-compatibility-2026-09-11*.md` (our
fields vs theirs: send domain never Attio's company name; URNs accepted
nowhere; Enrow/Findymail/Wiza want one `full_name`), `research/api-access-
minimum-spend-2026-09-11.md` (only a hands-on signup proves a free API key).

---

## 4 · Ingest people — BUILT

Six stations plus the ICP gate, `tools/ingest/`, CLI `run.py`, deployed as
the `gtm-ingest` Lambda. Map (`sources.py`) → Clean (`normalize.py`, 13
checks) → Match (`resolve.py`) → Enrich (`enrich.py`, title → seniority,
role, `target_level`) → Screen (`screen.py`) → ICP gate (`qualify.py` +
`icp.json`) → Write (`write.py`, name components via PATCH) → Queue
(`queue.py`, segment key `niche / sub-niche / size / seniority / role / lane`).

Measured: 10 rows in 113 s; 1,033 companies and 1,019 people imported with
zero dupes; 20 tests pass. Full station table in `history/session-log-2026-09.md`.

**Gap for the loop.** Ingest has no notion of slice or bench; the queue is
"eligible people", not "eligible people per account per slice".

---

## 5 · Decision layer — half BUILT, the half before routing is DESIGNED

| Row | Step | State | Deterministic today? |
|---|---|---|---|
| 1 | Read demand from the planner | DESIGNED | no, read by hand |
| 2 | Pick Available accounts | DESIGNED | no, chosen in a session |
| 3 | Sweep the queue (`dispatch.py prepare`) | BUILT | yes; 2,817 entries, 10 people in 94 s |
| 4 | Segment (`segment.py`) | BUILT | yes; 25 variables ride to Instantly |
| 5 | Route segment → campaign ids | hand-written `routing.json`; Campaigns tab DESIGNED | no |
| 6 | Cap and slice: 4 active per account, one per slice, other lanes excluded | DESIGNED; only one-per-company-per-run exists | no |
| 7 | Campaign gate (`preflight.py`): exists, status, delays `[3,5,0]`, `bcc_list`, senders, copy | BUILT | yes |
| 8 | History: use cases tried, campaigns in | BUILT | yes; re-entry blocked by the campaign name's last token |
| 9 | Lead gate: verified email, single first name, one per company, not already in a live campaign (`preflight:in_campaign`, provider-neutral since 2026-09-16, covers Smartlead, was Instantly-only), ICP, hook present | BUILT | yes; batch 4: 10 checked, 0 held |
| 10 | Assign, even split, re-touch rule | BUILT | yes, pure function |
| 11 | Research + hook, L3/L4 | skills + Sonnet swarm, manual | LLM, by design |
| 12 | Enroll row → push → dequeue | BUILT | yes; batch 4: 10 pushed, 116 s, 0 post-push fixes |
| 13 | Events back (`events.py`) | BUILT | yes; 8 webhooks live |
| 14 | Write executed counts to the planner, account state | DESIGNED | no |

**Desired shape: three deterministic stages and one judgment.**

- **Select** (rows 1, 2, 5, 6, 14 as one function over Attio facts and two
  config files): demand per lane from the planner; Available accounts; up to
  4 people per account across distinct slices with a verified email; slice ×
  lane → campaign id from the Campaigns tab; write executed counts back.
- **Gate** = pre-flight, as built.
- **Send** = enroll, push, dequeue, events, as built.
- **Judgment** = the hook, and a human reviews it in Attio. The August idea of
  an agent routing segments by reading Notion is retired: routing is a lookup.

**Rules the Select stage encodes** (Luka, 09-13): one company may have up to 4
people active at once, only if each is a different slice (function, seniority
or approach); two leasing managers at one firm is a no; open deals, live
threads and DNC skip; 3 weeks after a sequence the account may be swept for
the next 4.

---

## 6 · Personalize — skills BUILT, tool DESIGNED

**Current.** Three skills outside the repo: `human-copy` (voice, AI-tell ban
list), `outreach-hooks` (method, 19 approved hooks, angle diversity, never name
their company, generalize the topic), `google-docs-crm`. Research runs as a
Sonnet swarm from a session; hooks are stamped to `outreach_hook` and reviewed
by Luka in Attio. Batch 4 passed with zero rewrites.

**Measured cost.** ~43M tokens per batch of 10–15, two thirds of it the
orchestrating session re-reading its own context; ~100k tokens per hook. The
182 Exa searches the agents ran collapse to six query shapes.

**Desired.** `tools/research/`: scripted discovery (six fixed queries, zero
model tokens) → Haiku identity match → Sonnet writes 10 hooks at once with
angles assigned across the batch → regex-then-model judge → digger agent only
for empty evidence packs. Projected ~5k tokens per hook; 300 leads in ~25 min.

---

## 7 · Instantly — BUILT, config invariants enforced

**2026-09-16.** This section is the Instantly-era record of these config
invariants and fleet numbers; the code enforcing them still runs unchanged,
now through `provider.py`, and the live sending provider is Smartlead
(`process/10-smartlead-migration.md`). Instantly receives no further writes.

Campaigns: `PM/2026-09/podcast-invite` Active (29 leads, 2 replies),
`PM/2026-09/advisor-invite` Paused, 8 sales campaigns in Draft with no
mailboxes. Fleet: 225 inboxes, 29 domains, ~1,839 sends/day. Lead cap 18,712
of 25,000.

Invariants pre-flight enforces (both burned us on Sep 7): step `delay` means
days AFTER a step, so a 3-step sequence is `[3, 5, 0]`; BCC is `bcc_list`,
never `bcc`; named senders assigned; copy present.

**Capacity math.** 600 new leads/day on 3-step sequences reaches ~1,800
sends/day by week two, at the fleet cap. Decide 600 vs ~400, or add inboxes.

---

## 8 · Events and post-reply — BUILT, human step DESIGNED

`events.py` handles `email_sent`, `email_bounced` (email → Invalid, channel
blocked, person not), `reply_received`, `lead_unsubscribed` (DNC), interest
events, `campaign_completed` (closes the enrollment row; this event was never
subscribed before, 10,118 rows sat Active).

**Desired.** Reply → account state Engaged, frozen, handed to a human; the
human's outcome (meeting, deal, not now) written back. Bounce and unsubscribe
already flow; sequence-complete should start the 3-week cooldown.

---

## 9 · The 3-week sweep and account state — DESIGNED

Account state is a computed view over enrollment rows, no new object:

| State | Rule |
|---|---|
| Available | no live sequence, cooldown elapsed, ≥1 qualified unenrolled person |
| In sequence | someone from the account is inside a sequence or its 14-day reply window |
| Engaged | a positive reply exists; whole account frozen, human owns it |
| Cooling | last sequence ended < 21 days ago |
| Exhausted | no qualified unenrolled people → finder refill trigger |

The sweep is not a dispatch path: it flips the account to Available and the
main loop picks it up. Bench under 4 → finder runs for that account only.

---

## 10 · Planner, BUILT (2026-09-16, was DESIGNED on 09-14)

`Outreach Planner` (sheet `1kQGmoW1n1RA4n_nzf9867MzVTI272-hhx_TMU48no90`):
monthly tabs with P/E per lane per day; `Campaigns` tab (name, Instantly id
in column B as history, Smartlead id in column K as the live routing key,
niche, sub-niche, level, persona, size, use case, required vars, live);
`Instantly Capacity`. The known issues listed on 09-14 (missing podcast/advisor
rows, all rows `live = FALSE`) are resolved: 35 rows, all live, 35/35 routed
(`status-board.md`).

Built: Select reads P and the Campaigns tab (`tools/planner`); Send writes E.

---

## 11 · What to expect once it is all built

| Scale | People found | Dispatched | Benched | Cost |
|---|---|---|---|---|
| One batch of 25 accounts, run one | ~250 ranked, ~90 verified emails | ~70 across 4 lanes | ~20 emailable + ~160 names without email | ~$6 |
| Sweep two, 3 weeks later | from bench, refill as needed | ~45 | | |
| 5,000 accounts, first pass | | ~14,000 | ~4,000 | ~$1,200 usage + ~$100/mo subscriptions |
| Steady state | | supports ~800 sends/day | | |

The number trusted least: 35% send-ready on run one. The first real batch
replaces it.

---

## 12 · Gaps, ranked for the implementation plan

1. **`tools/finder/`** — the seven steps plus the five additions. Everything
   upstream of the queue depends on it. ~2 days.
2. **Select** — demand + account state + cap/slice + routing from the
   Campaigns tab + planner write-back. Turns the decision layer deterministic.
   ~1 day.
3. **Account state + bench + slice fields** in Attio (see `process/01-crm-schema.md`).
   Half a day, done with 2.
4. **`tools/research/`** — the cheap hook pipeline. ~1 day. Until then hooks
   stay a swarm.
5. **Accounts tool** — classification swarm as a repeatable step; Campaigns
   tab hygiene; mailboxes on the 8 sales campaigns; the 600-vs-400 capacity
   decision.

---

## 13 · Evidence index

- `research/people-finder-bakeoff-2026-09-10.md` + `research/data/finder-bakeoff-2026-09-10/` — every finder number above, raw.
- `research/email-finder-quality-evidence-2026-09-11.md`, `email-waterfall-providers-2026-09.md`, `super-waterfall-payg-2026-09-11.md`, `paid-api-entry-tiers-2026-09-11.md`, `free-tier-api-access-2026-09-11.md`, `api-access-minimum-spend-2026-09-11.md`, `contact-data-vendors-discovery-2026-09-11.md`, `contact-finder-input-compatibility-2026-09-11*.md` — vendors.
- `history/session-log-2026-09.md` — the month; `history/build-log.md` items 33–39 — what each defect cost.
- `strategy/podcast-pilot-batch-{2,3,4}.md`, `strategy/advisor-pilot-batch-1.md` — the sends.
- `tools/ingest/CLAUDE.md` — every gotcha that will bite again.
