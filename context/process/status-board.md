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
| Finders (Findymail, Prospeo, Anymailfinder) | Built | WP3: `finders.py`; all three funded 09-15 (5,000 / 4,820 / 10,041 credits); the "Findymail refused" of 09-14 was a Cloudflare 403 on Python's User-Agent, fixed |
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
| Demand (read P per lane from the planner) | Built | WP5: `tools/planner` demand stage; Sep 15 P set (100/100/200/100) |
| Pick accounts (Available state, batch of 25, refill trigger) | Built | WP5: `accounts.py`; live: 1,934 → 25 picked, refill list per account |
| Fill (4 per account, distinct slices, verified, lane order) | Built | WP5: `fill.py`; fills nothing until the slice backfill runs (0 of 2,174 people carried a slice on 09-15) |
| Route (Campaigns tab, Status = Live, even split, use-case re-entry) | Built | WP5: `route.py` writes dispatch's routing.json from the tab; 35 rows live since 09-15; the tab's `live` boolean was replaced by a Status column (Live / Planning / Archived) 2026-09-30 |
| Research trigger (hook_status) | Built | WP5: `research.py`; dispatch holds hook campaigns until approved (WP6b gate:hook_not_approved) |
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
| Gate (pre-flight campaign + lead checks) | Built | WP6b: 7 new gate codes, one fixture row each; live 6/6 on the podcast campaign |
| Enroll and push (row → insert → dequeue) | Built | |
| Send (Instantly pacing, BCC to Attio) | Built | 35 campaigns on the 57-inbox pool, crm@ BCC, text only (09-15) |
| Events back (8 webhooks → Attio) | Built | WP6b: `events.py` cooling (14 d), engaged + Attio task + Slack fallback; write-back via `--planner-run` |
| Lead cap | Exported (14 files, 18,083 leads); delete of 15,190 non-PM leads awaits Luka's go | WP6a |
| Campaign fleet reconcile (tab ↔ Instantly, routing e2e test) | Built | 2026-09-15: `campaign_reconcile.py`, 35 rows = 35 campaigns, 0 orphans; 3 content rows wait on copy |

## Totals

| Status | Count |
|---|---|
| Built | 35 |
| Needs modification | 0 |
| Designed | 1 |
| TBD | 0, all decided 2026-09-14 (`decisions.md`) |

Not on this board yet: post-reply system, 3-week sweep as its own section,
find accounts system. The sweep's logic is already inside Pick accounts and
Events back.

## 7 · Sending provider: Smartlead migration (`10-smartlead-migration.md`, 2026-09-16)

**Smartlead is the sending provider.** WP10–WP14 are complete; WP15 is
partial — see its row below. Instantly is kept for history only — no write
of any kind goes there again (`decisions.md`, rule 12).

| Node | Status | Note |
|---|---|---|
| Provider layer (`provider.py`, Protocol + factory) | Complete | WP10; `SENDING_PROVIDER` selects; Instantly adapter kept for history |
| Smartlead provider (`smartlead.py`) | Complete | WP11; live smoke 8/14 questions resolved; A/B variants written as `seq_variants` (probe 09-15) |
| 35 campaigns recreated in Smartlead (`campaign_reconcile --provider smartlead`) | **Done** | WP12, 2026-09-16: 35 campaigns adopted and configured (every A/B variant, plain text, Mon–Fri 09–18 Detroit), ids in column K, routing 35 of 35; senders wait for mailboxes |
| Fleet: connect, warm, BCC, shared pool, staggered schedules (`fleet.py`, `instantly_setup --provider smartlead`) | Built, waits for mailboxes | WP13; apply ran 09-16: discover 35/35, configure 35 × `setup:no_active_senders`; runs the cycle after Jay's uploads land |
| Webhooks: Lambda route, verification, dedupe, normaliser, completion sweep | **Live** | WP14, 2026-09-16: Vercel proxy → Lambda, smoke 4/4, subscription 855794 on gtm-ingest.vercel.app; token-only auth until Smartlead exposes a secret; Slack ping needs `SLACK_WEBHOOK_URL`; real deliveries need mailboxes |
| Cutover: `SENDING_PROVIDER=smartlead`, Attio fields, docs, whole-loop dry run, go checklist | **Code done; go blocked on mailboxes and Luka** | WP15, 2026-09-16: flag in `.env` and the Lambda; registry has smartlead; `preflight:in_campaign`; enrollment provider fields; planner reads column K; `tools.ingest.cutover` prints the go checklist (5 ok, 3 Jay, 2 Luka); cohort dry run 25 accounts → 100 filled → 82 routed → pre-flight stops on empty sender lists |

## 8 · Second channel: LinkedIn (HeyReach retired 2026-09-24; see §9)

| Node | Status | Note |
|---|---|---|
| Campaigns tab: channel column L, LinkedIn campaign id column M, 8 `li/` rows (sales pair Status not Live), email rows Status not Live | Built | 2026-09-16; column M holds the LinkedIn engine's campaign ids (decisions.md 2026-09-24 17:26), read by position; planner sheet LinkedIn block rows 11–16 with P per day. The tab's `live` boolean (old column J) was replaced by a Status column (B: Live / Planning / Archived) 2026-09-30 |
| Channel-aware planner, dispatch by campaign channel, LinkedIn pre-flight | Built | WPL2; live dry run filled 112 LinkedIn picks; now serving the LinkedIn engine (Unipile + Convex, `tools/linkedin/`, provider `unipile`) |
| HeyReach provider, HeyReach campaign reconcile, HeyReach lifecycle (webhooks, seat report, seat and webhook cutover rows), first HeyReach day | Retired | HeyReach retired 2026-09-24 (decisions.md 2026-09-24 17:26) and its code removed; LinkedIn now runs only through the engine, see §9. The 21-day LinkedIn sweep horizon (`sweep_completed.py`) and the daily loop's LinkedIn steps stay, channel-level |

## 9 · Nairon's own LinkedIn engine on Unipile and Convex (`12-linkedin-engine-prd.md`, 2026-09-18)

| Node | Status | Note |
|---|---|---|
| Governor (pure TypeScript, 12 invariants, week simulation) | Built | WPU1, 153 tests |
| Schema, control table, kill switch, TTL sweep, crons | Built | WPU2, 15 tables, 110 tests |
| Unipile transport, error taxonomy, fake and fixtures | Built | WPU3, 45 tests |
| Webhook ingress (HMAC, dedupe, deferral) | Built | WPU6, 101 tests |
| Seat lifecycle and control verbs | Built | WPU7, 132 tests; three deviations flagged |
| Contract validation on the throwaway seat | Built | WPU3b; live run 30: reads 11/11, 2 invitations sent, 14 real fixtures; Unipile v1 is the wire contract |
| Transport re-cut to v1, ingress shared-secret header | Built | WPU3c, 186 tests; project 570 |
| Detection (accept join, reconcile, polls) | Built | WPU5, 97 tests |
| Sequence engine | Built | WPU4, 178 tests incl. the three send-path gate conditions |
| Send-path integration test, one owner | Built | WPU4i; 7 module findings → WPU4f |
| Send-path follow-up (ledger rows, reconcile of indeterminate rows, detection mirror) | Built | WPU4f; 11/11 integration scenarios green |
| Rendering and Attio mirror | Built | WPU8, 165 tests |
| Facade and dispatch wiring (UnipileProvider, engine client, ten routes) | Built | WPU9 |
| Roll-up and Slack, daily artefact, withdrawn mirror | Built | WPU10, 150 tests |
| Deploy tooling (deploy.sh, smoke skeleton, race probes) | Built | WPU11a, 29 assertions; nothing deployed yet |
| Deployed to the dev deployment with smoke, race and lateness probes, one webhook | Built | WPU11; 105 functions; webhook envelope still unpinned |
| Whole-loop dry day | Parked | WPU10b: mechanics proven dry; sheet demand, campaign ids and test_dry_day.py outstanding |
| Restore rehearsal | Parked | WPU13, usage budget |
| Canary (stage 0 then stage 1) | Designed | WPU12; after WPU10b resume and Luka's go |
