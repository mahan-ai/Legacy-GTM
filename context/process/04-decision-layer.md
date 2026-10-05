# 4 · Decision layer

> **This document is the historical record of the Instantly-era decision
> layer design** (routing, pre-flight, enroll/push) and remains accurate for
> the mechanism, which now runs through `provider.py`. From the cutover go
> the system sends on Smartlead, see `context/process/10-smartlead-migration.md`.
> No write of any kind goes to Instantly again (`decisions.md`, rule 12).

**Job:** turn today's demand into a list of specific people going into specific
campaigns, without breaking any of the account rules, and record what was
sent.

**State, 2026-10-05: research-driven allocation built** (the `Fallback`
chain walk over per-account listing facts, the facts-needed list, per-pick
variables in `routing.json`; build spec `16-research-driven-allocation.md`
R2-R4). **State, 2026-10-05: Share % allocation built** (personas, the Rules tab,
daily totals, one campaign per pick, the contact list; build spec
`15-process-upgrade-build.md`). **State, 2026-09-16: built.** `tools/planner` implements Read demand, Pick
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
| Planner sheet, tab for the month: the daily total per channel (`Total` row for email, `LinkedIn total` row for LinkedIn) and P per lane per day (Podcast, Mentorship, Sales, Partnerships, Content advice) | enrollment rows in Attio, written before the push |
| Campaigns tab, columns found by header: name, Status (Live / Planning / Archived), Approach, Share %, copy-angle, Department (may be a comma list), niche, sub-niche, target_level, persona (description only), Employee_range, required vars, Smartlead id (routing key when Status = Live), Instantly id (history), channel, LinkedIn id, Fallback (optional) | leads in the sending provider with every Attio fact as a variable, plus each pick's researched facts (`person_vars`) |
| The batch's facts file from listing research (`--facts`, R1: listing category, listing name, days on market per account, each with an expiry) | the facts-needed list: accounts whose picks' chains need listing research, the researcher's input |
| Rules tab of the planner sheet: key/value rows (`Max people per level per account`, default 1) | the contact list: picks with no sendable email yet, for the contact step |
| Attio: accounts with state and `people_found_at`, the people bank (persona, target_level, role_type, email state, `contact_checked_at`), enrollment history | E per lane per day written back to the planner |
| The two lane skills for L3/L4 hooks (see `05-personalize.md`) | held and refused people, with the reason, in the run report |

## The nodes, designed state

| # | Node | What happens | Current | Designed |
|---|---|---|---|---|
| 1 | Read demand | the daily total per channel, P minus E on the `Total` (email) and `LinkedIn total` rows; a missing row or blank P falls back to the sum of that channel's lane rows (reported); lane P still feeds the demand ledger and write-back; the Rules tab's `Max people per level per account`; accounts to open = remaining ÷ ~2.6, a number in the report only | read by eye | one read of the sheet via the crm@ helper |
| 2 | Pick accounts | only **Available** accounts (state table below); batches of 25; accounts with banked, not-yet-contacted target people first (more levels covered first), then accounts never searched, then the rest; oldest last-touch breaks ties | chosen in a session | a query over Attio facts, no new object |
| 3 | Refill trigger | a picked account whose `people_found_at` is empty (never searched) goes to Find People: it is listed in the refill output | by hand | automatic, per account |
| 4 | Fill + allocate | banked people at the picked accounts with a persona (on record, else from the title, else from level + role type, which also covers a blank title); not do-not-contact, not in a live sequence, not replied, not contacted in 90 days, no failed lookup in 30 days; at most the Rules value per level per account, best first (the finder's title priority from `personas.json`, then an email on file, then record id); each persona split over its Live + Planning chain heads by `Share %`; each pick then walks its head's `Fallback` chain to the first row whose listing facts exist for the account (no facts file, or no listing category for the account: no walk, the head stays); people landing on Planning rows held; trimmed to the channel's remaining daily total; an email is not required (the contact step finds it for picks only) | by hand | deterministic; one person per level per account, so no two colleagues share a campaign |
| 5 | Route | the one row fill assigned → its sending-provider campaign id (the `Smartlead id` column; `Instantly id` kept as history), checked again: Status Live, channel, name agrees with its columns, sub-niche, id present, copy-angle not already received, the lane has a row on the month tab (`route:no_e_row`), and the dispatch segment is not already held by another campaign (`route:segment_conflict`) | hand-written `routing.json` per run | generated from the sheet; exactly one campaign per pick, at dispatch too |
| 6 | Research trigger | people routed to podcast or mentorship go to Personalize and come back with an approved hook; everyone else proceeds | by hand | a status on the person: hook draft / approved / rejected |
| 7 | Pre-flight | campaign: exists, Active or Paused, delays `[3, 5, 0]`, `bcc_list` crm@, senders, copy present. Lead: verified email, single first name, one per company per run, **not already in a live campaign** (`preflight:in_campaign`, provider-neutral since 2026-09-16), ICP, hook present when the copy needs it | **built**, per target refusal, exits 1 | add: account not Engaged or Cooling; hook status approved; slice not already active at that account |
| 8 | Enroll, push, dequeue | enrollment row first, then the sending-provider insert (Instantly historically, Smartlead today), then queue removal; a killed run leaves no partial state | **built**, 10 pushed in 116 s | unchanged |
| 9 | Write back | E for today on every lane row that got sends, P filled or blank (the `Total` row's E sums the lane rows); a lane with sends and no row stops `writeback:no_lane_row`; account state flips to In sequence | not done | one write to the planner, one to Attio |

## Account state, the table the sweep and the selector share

Computed from enrollment rows; no new object. Five fields are still missing
from the schema for it to be a query (`01-crm-schema.md`).

| State | Rule | Picked by node 2? |
|---|---|---|
| Available | no live sequence, cooldown over, and at least 1 emailable person, or at least 1 banked target person not yet contacted, or never searched (`people_found_at` empty) | yes |
| In sequence | someone from the account is inside a sequence or its 7-day reply window | no |
| Engaged | a positive reply or open deal exists; whole account frozen, a human owns it | no |
| Cooling | last sequence ended fewer than 14 days ago | no |
| Exhausted | already searched, no emailable person and no banked target person left to contact | no |
| Blocked | account-level do-not-contact | never |

The sweep is not its own dispatch path: it flips Cooling to Available and
node 2 picks the account up in the normal flow, about three weeks after the
first send (8-day sequence, 7-day window, 14-day cooldown).

## Routing: the Campaigns tab is the routing table and the slice definition

The planner's `Campaigns` tab (sheet `1kQGmoW1n1RA4n_nzf9867MzVTI272-hhx_TMU48no90`)
lists every destination as one row. **Live and Planning rows take part in the
split; only Live rows send.** Fill splits each persona's people over the Live
and Planning rows at its level by `Share %`; the people allotted to a Planning
row are held in the bank (`fill:held_planning`), so flipping a row Live later
does not change anyone else's split. Archived rows never take part. A
`--what-if-live` dry run reads every Planning row as Live in memory, with a
placeholder id, to show what the split would send.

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
| Share % | the split | each persona's people are divided over its eligible Live + Planning rows in proportion to this cell (largest remainder); blank, `-` or 0 takes nobody; blank on Archived rows |
| Department | person `role_type` | a comma list (`Leasing, Operations`); the person's `role_type` must be one of the values. Filters L3, L2 and L1 rows only: an L4 (C-suite) row reaches executives in any department, and its Department says what the campaign is about |
| target_level | person `target_level` | L4 C-suite, L3 head, L2 manager, L1 agent; may hold a comma list |
| persona | nothing | description only ("Owner, CEO, COO, CFO, President", "Leasing Manager"); never compared. The person's persona (C-suite, Head of leasing, Head of operations, Leasing manager, Leasing agent) groups people; the row's level and Department decide which rows a group can use |
| Employee_range | company `employee_range` | 11-250 today, a band that contains the gate's 11-50 and 51-250 |
| copy-angle | re-entry key | the use case; must equal the name's last token, because dispatch's re-entry block and the copy doc read the name |
| niche, sub-niche | company `niche`, `sub_niche` | operator model and asset class, each checked only where the row names one |
| Offer, seat | nothing | not read by routing |
| Smartlead id | destination, routing key | blank on all 10 new rows on 2026-10-04 |
| Instantly id | destination, history | |
| channel, LinkedIn id | channel; LinkedIn destination | LinkedIn rows keep the `li/<lane>/.../note` (or `no-note`) name grammar |
| required vars | the chain walk; pre-flight | `firstName`; `outreach_hook` on the podcast and mentorship rows; `listing_name`, `listing_days`, `l3_first_name` on the C-suite slow-listing row; `listing_name` on the listing-named and L3/L2 slow-listing rows. The walk checks only the listing facts and `l3_first_name`; dispatch holds a lead missing any other |
| Fallback | the chain | the full name of the next row in the chain (same level), blank at its end; a row reached only as a fallback has a blank `Share %` |

A Live or Planning email row whose Approach or copy-angle disagrees with
its name routes nobody, and every pick that only fits it stops
`route:row_name_mismatch` with the row named; Archived rows are exempt.

**Chains: research decides the row inside a share (2026-10-05).** Luka's
three listing categories decide the C-suite sales email: a listing with
days on market gets the slow-listing copy, a listing without days the
listing-named copy, no listing of their own a campaign with no
personalization (content). On the tab that is one chain:

| Row | Share % | Needs | Fallback |
|---|---|---|---|
| `sales/Leasing/L4/C-suite/11-250/slow-listing` | 50 | firstName, listing_name, listing_days, l3_first_name | `.../listing-named` |
| `sales/Leasing/L4/C-suite/11-250/listing-named` | blank | firstName, listing_name, l3_first_name | `content/.../advice` |
| `content/Leasing/L4/C-suite/11-250/advice` | 10 (its own) | firstName | blank |

`Share %` splits people over chain heads exactly as before, so the 50%
applies to the chain as a whole. Each pick then walks from its head: the
first row the person may take (level, Department, size, sub-niche,
channel, a copy-angle not received) whose listing facts exist and have not
expired for the account wins. An account the facts file has no unexpired
listing category for was not researched (or its research failed or
expired), which is not "no listing": its picks keep their heads, flagged
`fill:facts_pending`, and dispatch holds them for the missing listing
variables instead of sending them content. An account's listing facts
always come from one research run (the newest listing category's), never
mixed across runs. Facts are judged at the plan's real time, never
earlier. `l3_first_name` is computed from the bank:
the head of leasing's first name, else the head of operations', else
"whoever runs leasing". Nothing fits: `fill:no_row_fits`, the person stays
banked. Landing past the head is flagged `fill:fell_back`. A Fallback that
names no Live or Planning row at the same level, or loops, ends the chain
there and is listed in the plan report (`campaign_rows_bad_fallback`).

The loop plans twice per batch: a first plan without facts writes
`<date>-<label>-facts-needed.json` (accounts whose picks' chains need
listing facts, and which facts); listing research answers for those
accounts only; the second plan (`--facts`) walks the chains. Listing facts
expire 48 hours after they are found, so research runs in the same loop
run as dispatch. Each routed pick's facts travel in `routing.json`
(`person_vars`, with the earliest expiry in `person_vars_expire`) and
reach the sending provider as lead variables; nothing is written to Attio.

**Nodes 4 and 5 in one sentence:** for each persona, find the Live and
Planning rows at its level whose Department lists the person's role type
(any department at L4), whose size and sub-niche apply and whose copy-angle
the person has not received; split the persona's people over those rows by
`Share %`, best people spread evenly; walk each pick's chain to the first
row its account's research supports; hold the Planning share; and route each
remaining pick to exactly its one row's campaign id.

**Why route has two more stops.** Dispatch routes by segment
(`niche / sub_niche / size / seniority / role_type / outreach_track`) and
gives each person the least-loaded campaign among the segment's ids, so two
picks in one segment with different rows would be split evenly there,
whatever their `Share %`, and the union of required vars would hold a sales
pick on a podcast row's `outreach_hook`. The first pick in a segment claims
it; a later pick on another row stops `route:segment_conflict` and stays
banked for the next batch. `routing.json`'s `people` allowlist holds routed
picks only, so a stopped pick cannot ride a segment another pick routed.
This stop goes away when dispatch takes each person's campaign from the plan
ahead of the segment table. Second, a pick whose lane has no row on the
month tab (the Oct 2026 tab has no `Content advice` row) stops
`route:no_e_row`: write-back could never record its send, so the `Total`
row's remaining would never fall and later batches would overshoot the
daily total.

A `--what-if-live` run writes its plan, routing, research and refill files
as `<date>-whatif-<label>-*.json`, never the day's `<date>-plan.json` /
`<date>-routing.json` that dispatch and its write-back read.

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

Leasing, operations heads and C-suite (Luka, 2026-10-05 personas):
property managers and maintenance get no campaign. Ten email rows, all
Planning on 2026-10-05:

| Level | Who | Lanes (rows) | Personalised |
|---|---|---|---|
| L4 | C-suite in any department | sales (leasing-service), podcast (guest-invite), mentorship (advice), content (leasing-time) | sales, podcast and mentorship need `outreach_hook` |
| L3 | head of leasing; head of operations where a row's Department lists Operations | sales (slow-listing), podcast (guest-invite) | podcast |
| L2 | leasing manager | sales (slow-listing), content (leasing-time) | no |
| L1 | leasing agent | sales (follow-up-intro), content (leasing-time) | no |
| partnerships | none on the tab | dropped (decided 09-14) | |

Volume is the month tab's daily total per channel (the `Total` row for
email, `LinkedIn total` for LinkedIn), split by `Share %` within each
persona. A batch is trimmed to the channel's remaining total, keeping each
row's best people in proportion to what the split gave it.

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
