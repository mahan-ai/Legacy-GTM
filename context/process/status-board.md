# Status board — every node, CRM to Instantly (2026-09-14)

Status vocabulary: **Built** runs today unchanged · **Needs modification**
built, one bounded change for the sweep process · **Designed** decided and
written, no code · **TBD** a decision Luka still has to make before design
is complete.

## 1 · CRM schema (`01-crm-schema.md`)

| Node | Status | Note |
|---|---|---|
| Accounts: domains, linkedin, employee_range, niche, sub_niche, icp_status | Built | size still weak on TAM imports |
| Account sweep state + next_sweep date | Designed | reuse `account_status` with new options or add `sweep_state` |
| Account email convention + catch-all result | Designed | written by the finder, read by the convention step |
| People: name components, email, email_verification, job_title, target_level, role_type, seniority, outreach_track, hook, evidence, do_not_contact | Built | |
| People: slice | Designed | function × seniority × approach, one value |
| People: bench flag + sweep number | Designed | |
| People: hook_status (draft / approved / rejected) | Designed | the contract between Personalize and the Gate |
| email_verification: catch-all value | Designed | third state next to Verified / Invalid |
| Campaign Enrollments object + event writes | Built | |
| Campaign queue list | Built | |
| Deals auto-created on positive reply | Designed | WP9; positive reply → Engaged + Attio task + Slack DM |

## 2 · Find people (`02-find-people.md`)

| Node | Status | Note |
|---|---|---|
| Roster (Apify, by company LinkedIn URL) | Designed | measured; scripts lost with the scratchpad |
| Rank (classify, slice, slug resolve, employer check) | Designed | classifier exists in `enrich.py`; ranking and resolve measured, not coded |
| Convention (learn, build, verify) | Designed | measured 46%; no code |
| Finders (Findymail, Prospeo, Anymailfinder) | Designed | adapters written and smoke-tested, lost; Prospeo funded, Findymail plan TBD until utilization confirmed |
| Verify and hand off (Apify verifier, CSV to ingest) | Designed | verifier measured 217/218; hand-off format is the existing ingest CSV |

## 3 · Ingest people (`03-ingest-people.md`)

| Node | Status | Note |
|---|---|---|
| Clean (map + normalize) | Needs modification | one `Mapping` entry for the finder CSV with slice and bench columns |
| Match (resolve + learn domains) | Built | |
| Enrich (title → level, role, seniority) | Needs modification | emit the slice |
| Write and queue (screen, ICP gate, write, queue) | Needs modification | account-level screen (4 active, distinct slices, account state); write catch-all state, convention, bench; queue people without email as bench |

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
| Discover (six query shapes, evidence pack) | Designed | the manual swarm works today; this is the cheap replacement |
| Identify and tier (Haiku, rule) | Designed | |
| Write (Sonnet, 10 per call, the two skills) | Designed | skills are Built and in use |
| Judge (regex + model, one rewrite) | Designed | |
| Approve (stamp, hook_status, Luka's sample review) | Designed | stamping exists as a per-batch script; review practised in Attio |

## 6 · Instantly, the dispatch (`06-instantly-dispatch.md`)

| Node | Status | Note |
|---|---|---|
| Gate (pre-flight campaign + lead checks) | Needs modification | add lead-cap guard, account state, hook_status, catch-all cap, bench re-verify; no seed step, no capacity refusal |
| Enroll and push (row → insert → dequeue) | Built | |
| Send (Instantly pacing, BCC to Attio) | Needs modification | mailboxes on the 8 sales campaigns; podcast built |
| Events back (8 webhooks → Attio) | Needs modification | start the 21-day cooldown on `campaign_completed`; write E to the planner |
| Lead cap | Decided: export then delete leads of non-PM DONE/Paused campaigns | WP6 |

## Totals

| Status | Count |
|---|---|
| Built | 8 |
| Needs modification | 8 |
| Designed | 19 |
| TBD | 0, all decided 2026-09-14 (`decisions.md`) |

Not on this board yet: post-reply system, 3-week sweep as its own section,
find accounts system. The sweep's logic is already inside Pick accounts and
Events back.
