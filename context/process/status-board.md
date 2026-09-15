# Status board — every node, CRM to Instantly (2026-09-14)

Status vocabulary: **Built** runs today unchanged · **Needs modification**
built, one bounded change for the sweep process · **Designed** decided and
written, no code · **TBD** a decision Luka still has to make before design
is complete.

## 1 · CRM schema (`01-crm-schema.md`)

| Node | Status | Note |
|---|---|---|
| Accounts: domains, linkedin, employee_range, niche, sub_niche, icp_status | Built | size still weak on TAM imports |
| Account sweep state + next_sweep date | Built | `sweep_state` (Available, In sequence, Engaged, Cooling, Exhausted, Blocked) + `next_sweep`, WP2 2026-09-14 |
| Account email convention + catch-all result | Built | `email_convention` text + `catch_all` select (Yes, No, Unknown), WP2 |
| People: name components, email, email_verification, job_title, target_level, role_type, seniority, outreach_track, hook, evidence, do_not_contact | Built | |
| People: slice | Built, backfill pending | `slice` text; dry backfill would set 3,960 of 21,568, held until the planner assigns approach for L4 |
| People: bench flag + sweep number | Built | `bench` checkbox + `sweep_no` number, WP2 |
| People: hook_status | Built | select none / draft / approved / rejected, WP2 |
| email_verification: catch-all value | Built | option `Catch-all` added, WP2 |
| Campaign Enrollments object + event writes | Built | |
| Campaign queue list | Built | |
| Deals auto-created on positive reply | Designed | WP9; positive reply → Engaged + Attio task + Slack DM |

## 2 · Find people (`02-find-people.md`)

| Node | Status | Note |
|---|---|---|
| Roster (Apify, by company LinkedIn URL) | Built | WP3: `tools/finder/roster.py`; live run on 3 accounts pulled 50 profiles |
| Rank (classify, slice, slug resolve, employer check) | Built | WP3: `rank.py`; reasons slice_taken, unclassified_title, unmapped_function |
| Convention (learn, build, verify) | Built | WP3: `convention.py`, learns from Attio and from the run's own finds |
| Finders (Findymail, Prospeo, Anymailfinder) | Built, two rungs unfunded | WP3: `finders.py`, pay-on-found, a refusal is never counted as not-found; Findymail free credits gone (Business not bought yet), Anymailfinder trial expired |
| Verify and hand off (Apify verifier, CSV to ingest) | Built | WP3: `verify.py`, `handoff.py`; the CSV is what WP4's finder Mapping reads |

## 3 · Ingest people (`03-ingest-people.md`)

| Node | Status | Note |
|---|---|---|
| The law: ledger, reasons, run reports on every station | Built | WP1 2026-09-14: `ledger.py`, `reasons.py`, `report.py`, 33 tests, dry run balanced, CLI exits 1 on an unbalanced run |
| Clean (map + normalize) | Built | WP4: finder Mapping with slice and bench columns |
| Match (resolve + learn domains) | Built | |
| Enrich (title → level, role, seniority) | Built | WP4: slice emitted as function/level/approach |
| Write and queue (screen, ICP gate, write, queue) | Built | WP4: `account_state.py`, account cap and slice screen, catch-all and bench written, bench kept out of the queue; 44 tests. WP6b turns the screen stop into a flag |

## 4 · Decision layer (`04-decision-layer.md`)

| Node | Status | Note |
|---|---|---|
| Demand (read P per lane from the planner) | Designed | sheet exists, crm@ helper exists |
| Pick accounts (Available state, batch of 25, refill trigger) | Designed | state machine written; depends on schema rows above |
| Fill (4 per account, distinct slices, verified, lane order) | Designed | |
| Route (Campaigns tab, `live = TRUE`, even split, use-case re-entry) | Needs modification | `dispatch prepare/execute` and the even-split logic are built; the routing file is hand-written today and the tab has 6 fixes pending; all 35 rows are FALSE |
| Research trigger (hook_status) | Designed | |
| Partnerships lane audience | Decided: dropped for now | see `decisions.md` |
| Mentorship definition | Decided: equal split of the L3/L4 pool with podcast | see `decisions.md` |
| Volume vs capacity | Decided: dispatch independent of capacity, overfill is fine; target ~15k fresh contacts a month | see `decisions.md` |

## 5 · Personalize (`05-personalize.md`)

| Node | Status | Note |
|---|---|---|
| Discover (six query shapes, evidence pack) | Built, blocked | WP7: `discover.py`; Exa account has no credits (402), acceptance against batch 4 not yet run |
| Identify and tier (Haiku, rule) | Built | WP7 |
| Write (Sonnet, 10 per call, the two skills) | Built | WP7: prompts prepared per batch; the two skills unchanged |
| Judge (regex + model, one rewrite) | Built | WP7 |
| Approve (stamp, hook_status, Luka's sample review) | Built | WP7: `stamp.py` under --apply; sample review stays in Attio |

## 6 · Instantly, the dispatch (`06-instantly-dispatch.md`)

| Node | Status | Note |
|---|---|---|
| Gate (pre-flight campaign + lead checks) | Needs modification | add lead-cap guard, account state, hook_status, catch-all cap, bench re-verify; no seed step, no capacity refusal |
| Enroll and push (row → insert → dequeue) | Built | |
| Send (Instantly pacing, BCC to Attio) | Needs modification | mailboxes on the 8 sales campaigns; podcast built |
| Events back (8 webhooks → Attio) | Needs modification | start the 21-day cooldown on `campaign_completed`; write E to the planner |
| Lead cap | Exported (14 files, 18,083 leads); delete of 15,190 non-PM leads awaits Luka's go | WP6a |

## Totals

| Status | Count |
|---|---|
| Built | 27 |
| Needs modification | 4 |
| Designed | 5 |
| TBD | 0, all decided 2026-09-14 (`decisions.md`) |

Not on this board yet: post-reply system, 3-week sweep as its own section,
find accounts system. The sweep's logic is already inside Pick accounts and
Events back.
| Campaign fleet reconcile (tab ↔ Instantly, routing e2e test) | Built | 2026-09-15: `campaign_reconcile.py`, 35 rows = 35 campaigns, 0 orphans; 3 content rows wait on copy |
