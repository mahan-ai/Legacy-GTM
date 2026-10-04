# 4 · Decision layer

> **This document is the historical record of the Instantly-era decision
> layer design** (routing, pre-flight, enroll/push) and remains accurate for
> the mechanism, which now runs through `provider.py`. From the cutover go
> the system sends on Smartlead, see `context/process/10-smartlead-migration.md`.
> No write of any kind goes to Instantly again (`decisions.md`, rule 12).

**Job:** turn today's demand into a list of specific people going into specific
campaigns, without breaking any of the account rules, and record what was
sent.

**State, 2026-09-16: built.** `tools/planner` implements Read demand, Pick
accounts, Fill, Route and Research trigger (WP5); routing is generated from
the Campaigns tab, not hand-written, and reads the sending provider's id from
column K (Smartlead) with Instantly's id kept in column C as history
(`status-board.md` §4). The paragraphs and tables below describe the design
as written on 2026-09-14 and are otherwise still accurate. Since 2026-09-30
the tab has a Status column (B: Live / Planning / Archived) in place of the
old TRUE/FALSE `live` column; only Status = Live rows route.

## Inputs and outputs

| In | Out |
|---|---|
| Planner sheet, tab for the month: P per lane per day (Podcast, Mentorship, Sales, Partnerships, Content advice) | enrollment rows in Attio, written before the push |
| Campaigns tab, columns found by header: name, Status (Live / Planning / Archived), Approach, copy-angle, Department, niche, sub-niche, target_level, persona (description only), Employee_range, required vars, Smartlead id (routing key when Status = Live), Instantly id (history), channel, LinkedIn id | leads in the sending provider with every Attio fact as a variable |
| Attio: accounts with state, people with slice, email state, enrollment history | E per lane per day written back to the planner |
| The two lane skills for L3/L4 hooks (see `05-personalize.md`) | held and refused people, with the reason, in the run report |

## The nodes, designed state

| # | Node | What happens | Current | Designed |
|---|---|---|---|---|
| 1 | Read demand | today's P per lane from the planner; how many accounts to open = demand ÷ expected yield per account (~2.6 emailable, ~3 dispatched) | read by eye | one read of the sheet via the crm@ helper |
| 2 | Pick accounts | only **Available** accounts (state table below); batches of 25; oldest last-touch first | chosen in a session | a query over Attio facts, no new object |
| 3 | Refill trigger | an account with fewer than 4 benched emailable people in distinct slices goes to Find People first | by hand | automatic, per account |
| 4 | Fill per account | up to 4 people, one per **slice** (function × seniority × approach), verified email only, in lane-demand order, each level only to its own lanes: L4 (C-suite, any department) sales, podcast, mentorship, content; L3 sales, podcast; L2 and L1 sales, content | by hand | deterministic selector; "two leasing managers at one firm" is impossible by construction |
| 5 | Route | slice × lane → sending-provider campaign id (the `Smartlead id` column; `Instantly id` kept as history), from the Campaigns tab where Status = Live | hand-written `routing.json` per run | generated from the sheet; routing is a lookup, not a judgment |
| 6 | Research trigger | people routed to podcast or mentorship go to Personalize and come back with an approved hook; everyone else proceeds | by hand | a status on the person: hook draft / approved / rejected |
| 7 | Pre-flight | campaign: exists, Active or Paused, delays `[3, 5, 0]`, `bcc_list` crm@, senders, copy present. Lead: verified email, single first name, one per company per run, **not already in a live campaign** (`preflight:in_campaign`, provider-neutral since 2026-09-16), ICP, hook present when the copy needs it | **built**, per target refusal, exits 1 | add: account not Engaged or Cooling; hook status approved; slice not already active at that account |
| 8 | Enroll, push, dequeue | enrollment row first, then the sending-provider insert (Instantly historically, Smartlead today), then queue removal; a killed run leaves no partial state | **built**, 10 pushed in 116 s | unchanged |
| 9 | Write back | E per lane for today; account state flips to In sequence | not done | one write to the planner, one to Attio |

## Account state, the table the sweep and the selector share

Computed from enrollment rows; no new object. Five fields are still missing
from the schema for it to be a query (`01-crm-schema.md`).

| State | Rule | Picked by node 2? |
|---|---|---|
| Available | no live sequence, cooldown over, at least 1 benched emailable person | yes |
| In sequence | someone from the account is inside a sequence or its 7-day reply window | no |
| Engaged | a positive reply or open deal exists; whole account frozen, a human owns it | no |
| Cooling | last sequence ended fewer than 14 days ago | no |
| Exhausted | no benched emailable people left | no, goes to node 3 first |
| Blocked | account-level do-not-contact | never |

The sweep is not its own dispatch path: it flips Cooling to Available and
node 2 picks the account up in the normal flow, about three weeks after the
first send (8-day sequence, 7-day window, 14-day cooldown).

## Routing: the Campaigns tab is the routing table and the slice definition

The planner's `Campaigns` tab (sheet `1kQGmoW1n1RA4n_nzf9867MzVTI272-hhx_TMU48no90`)
lists every destination as one row. **Only rows with Status = Live exist to the
router.** A slice whose rows are all Planning or Archived has nowhere to go, so
its people stay benched and the lane's demand cannot be filled through it. On
2026-09-14 every row was FALSE under the old `live` boolean (the tab's
present-day equivalent: not Live), so the router would dispatch nobody.

Each row's columns are the slice definition; the campaign name is a label
that must agree with them:

```
approach / function / level / persona / size / use-case      (name, as a label)
sales    / Leasing  / L4    / C-suite / 11-250 / leasing-service
content  / Leasing  / L1    / Agent   / 11-250 / leasing-time
```

| Column | Maps to | Notes |
|---|---|---|
| Approach | lane; person `outreach_track` | sales, podcast, mentorship, content; must equal the name's first token |
| Department | person `role_type` | Ops ↔ Operations / Property Management / Executive; Leasing ↔ Leasing; Maintenance ↔ Maintenance / Facilities. Filters L3, L2 and L1 rows only: an L4 (C-suite) row reaches executives in any department, and its Department says what the campaign is about |
| target_level | person `target_level` | L4 C-suite, L3 head, L2 manager, L1 agent; may hold a comma list |
| persona | nothing | description only ("Owner, CEO, COO, CFO, President", "Leasing Manager"); never compared |
| Employee_range | company `employee_range` | 11-250 today, a band that contains the gate's 11-50 and 51-250 |
| copy-angle | re-entry key | the use case; must equal the name's last token, because dispatch's re-entry block and the copy doc read the name |
| niche, sub-niche | company `niche`, `sub_niche` | operator model and asset class, each checked only where the row names one |
| Offer, seat | nothing | not read by routing |
| Smartlead id | destination, routing key | blank on all 10 new rows on 2026-10-04 |
| Instantly id | destination, history | |
| channel, LinkedIn id | channel; LinkedIn destination | LinkedIn rows keep the `li/<lane>/.../note` (or `no-note`) name grammar |
| required vars | pre-flight | `firstName`; `outreach_hook` on the C-suite sales, podcast and mentorship rows; `listing_name` on the slow-listing rows |

A Live or Planning email row whose Approach or copy-angle disagrees with
its name routes nobody, and every pick that only fits it stops
`route:row_name_mismatch` with the row named; Archived rows are exempt.

**Node 5 in one sentence:** for a picked person, find the Live rows whose
columns match their lane, level, department (below L4) and size, keep the
ones whose sub-niche applies and whose name agrees with its columns, and
hand dispatch the list of campaign ids; several live use cases under one
slice are an even split, and a use case the person has already been
through is skipped.

### Fixes the tab needs before it can drive routing

The 2026-09-14 review of the old rows, all Archived since 2026-09-30;
kept as history.

1. Paste the two live campaign ids into the podcast and mentorship rows: `67ddb0cb-0c08-4829-a05d-6a653f47fe83`, `98fdb0d1-7236-499d-9efd-561041d30ee0`.
2. Give the non-sales rows a last token, e.g. `podcast/L4/Owner/11-250/podcast-invite`, or the re-entry block keys on `11-250`.
3. Add `outreach_hook` to required vars on every podcast and mentorship row.
4. Persona at L2 maintenance: rows 23 to 25 say Coordinator, row 39 says Supervisor; in `target-roles.md` Maintenance Supervisor is L2 and Coordinator is L1. Pick one.
5. Spelling: `Maintence` on rows 30, 35, 39.
6. Flip Status to Live only for campaigns that pass pre-flight's campaign checks; today the 8 sales campaigns are drafts with no mailboxes.

## Lanes, as the tab lays them out

Leasing and C-suite only (Luka, 2026-09-30): operations, property
managers and maintenance get no campaign. Ten email rows, all Planning on
2026-10-04:

| Level | Who | Lanes (rows) | Personalised |
|---|---|---|---|
| L4 | C-suite in any department | sales (leasing-service), podcast (guest-invite), mentorship (advice), content (leasing-time) | sales, podcast and mentorship need `outreach_hook` |
| L3 | head of leasing | sales (slow-listing), podcast (guest-invite) | podcast |
| L2 | leasing manager | sales (slow-listing), content (leasing-time) | no |
| L1 | leasing agent | sales (follow-up-intro), content (leasing-time) | no |
| partnerships | none on the tab | dropped (decided 09-14) | |

Volume per lane comes from the planner sheet's P numbers, not from
per-level percentages.

## What one batch of 25 accounts produces, run one

| Stage | Count |
|---|---|
| Accounts with a roster | 22 of 25 |
| Ranked into the waterfall | ~250 |
| Verified emails | ~90 |
| Accounts with at least one emailable person | ~20 |
| **Dispatched** | **~70**: ~10 L4 to podcast/mentorship, ~22 L3 to Ops, ~20 L2 to Leasing and Maintenance, ~18 L1 to content |
| Benched, emailable but blocked by the slice or cap rule | ~20 |
| Cost | ~$6 |

Sweep two, three weeks later: ~45 from the bench before refill. 5,000
accounts: 200 batches, ~23 working days at 600 sends a day, which is when the
first accounts come due again. Steady state supports ~800 sends a day.

## Decisions, all taken 2026-09-14

Partnerships dropped; mentorship is an equal split with podcast; dispatch volume is independent of sending capacity (the sending provider schedules); same person in a second lane only after 90 days and a non-reply; 7-day reply window, 14-day cooldown. Full list in `decisions.md`.

## Build

`tools/planner/`: nodes 1 to 6 and 9 as one deterministic module over Attio
facts and two config files (planner sheet, Campaigns tab). Pre-flight and
send stay in `tools/ingest/dispatch.py`. About one day, after the five schema
fields exist. The August idea of an agent routing segments by reading Notion
is retired: routing is a lookup.
