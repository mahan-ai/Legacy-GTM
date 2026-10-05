# 16 · Research-driven allocation (2026-10-05)

The build spec for the change Luka approved on 2026-10-05: which campaign a
person gets now depends on what research finds about their account, and that
varies per account and over time. Decisions behind it: `decisions.md`
commits f4faa55 (three listing categories) and 3cd31ce (allocation and
dispatch depend on research). Evidence: `context/research/listing-dom-test-2026-10-05.md`
(50 accounts: 18 listing with days, 25 listing no days, 7 no own listing).

## Luka's rules

- **Claude does all the research.** Luka approves the personalization and
  copy of each personalized email, nothing else ("not me, not a VA").
- **Three listing categories decide the sales email:** listing with days →
  slow-listing copy; listing, no days → name-drop copy; no own listing → a
  campaign with no personalization (content).
- **The planner's allocation runs after research** ("planner should be after
  research anyways").
- **Share % applies to a chain as a whole.** C-suite sales keeps its 50%;
  inside it, research decides days / no days / fallback to content.
- **One Attio field for all send-time values, never one per variable.**
  `send_vars` holds them as a bundle; `review_email` holds the filled-in
  email Luka reads (R4, R7).

## The loop, new order

```
select accounts (batch of 25) → find people (never-searched accounts only) → bank
→ RESEARCH, account facts (listing, days)            ← new stage, before allocation
→ ALLOCATE: one person per level per account, Share % per chain head,
            walk the chain to the first row whose needs are met
→ contact (emails for picks only)
→ RESEARCH, person facts (opening hooks)              ← existing tool, after picks
→ write + Luka approves personalized emails
→ dispatch (merges the pick's facts into custom_variables) → Smartlead
```

Cheap account-level research runs before allocation; expensive per-person
research runs after picks, and a failure swaps in the next-best person (the
same rule the contact step already uses).

## Contracts

**R1 · Facts file.** `tools/research/runs/<date>-<label>-facts.json`, one per
batch:

```json
{"run_id": "...", "generated_at": "2026-10-05T18:00:00Z",
 "facts": [
   {"scope": "account", "account_id": "<attio record id>", "domain": "texasbmg.com",
    "name": "listing_category", "value": "with_days",
    "source_url": "", "found_at": "2026-10-05", "expires_at": "2026-10-07", "evidence": "..."},
   {"scope": "account", "account_id": "...", "domain": "texasbmg.com",
    "name": "listing_name", "value": "221 Lime St", "source_url": "https://www.zillow.com/homes/...",
    "found_at": "2026-10-05", "expires_at": "2026-10-07", "evidence": "Listed for rent 7/22/2026; on firm feed today"},
   {"scope": "account", "account_id": "...", "domain": "texasbmg.com",
    "name": "listing_days", "value": "75", "source_url": "...", "found_at": "2026-10-05",
    "expires_at": "2026-10-07", "evidence": "today minus latest Listed-for-rent row"}
 ]}
```

`scope` is `account` or `person` (person rows carry `record_id`). `name` is
the copy variable name exactly as the copy writes it. Every fact has a
`source_url` except derived ones (`listing_category`). A fact past
`expires_at` does not exist: a fact is valid while today < `expires_at` (dead from
00:00 UTC on that date), the same rule in research (`facts_for`), the planner
and dispatch. Listing facts expire 48 h after `found_at`. Listing facts are
used as one set: the winning `listing_category` (latest `found_at`) decides,
and name/days come only from that same research pass. An account with no
unexpired `listing_category` holds on its chain head; only a researched
`none` falls to content.

**R2 · Campaigns tab.** One new column, `Fallback`: the full row name of the
next row in the chain (same level), blank at the end of a chain. `required
vars` stays the list of facts a row needs. `Share %` is set on chain heads
and standalone rows only; a row reached only as a fallback has it blank.
Campaign 1 becomes this chain:

| Row | Needs | Fallback |
|---|---|---|
| `sales/Leasing/L4/C-suite/11-250/slow-listing` (Share 50) | firstName, listing_name, listing_days, l3_first_name | `.../listing-named` |
| `sales/Leasing/L4/C-suite/11-250/listing-named` (Share blank) | firstName, listing_name, l3_first_name | `content/Leasing/L4/C-suite/11-250/leasing-time` (rename from `advice` pending Luka) |
| `content/Leasing/L4/C-suite/11-250/leasing-time` (Share 10, its own) | firstName | (blank) |

The content row keeps its own 10% for people allotted to it directly;
fallbacks land on top of that. The last token of each row name stays unique
(dispatch joins on it). L3 and L2 slow-listing rows get the same treatment
when their copy exists.

**R3 · Allocation.** Allot people to chain heads by `Share %` exactly as C6
does today. Then, per pick, walk from the head: the first row whose `required
vars` are all available for that pick (built-ins such as firstName, plus
unexpired R1 facts for its account and record) wins. The existing rule "never
a row whose use case the person already received" applies at each step. No row
fits → hold, reason `fill:no_row_fits`. The pick carries `campaign_ids =
[winning row]` and `vars = {name: value}` for every R1 fact that row needs.
`l3_first_name` is computed here from the bank: head of leasing, else head of
operations, else the literal `whoever runs leasing`.

**R3 refinements (agreed between the two sessions, 2026-10-05).**
- The chain walk checks only facts that exist before allocation:
  `ACCOUNT_FACT_NAMES = ('listing_category', 'listing_name', 'listing_days')`
  (defined in `tools/research/facts.py`, copied in the planner) plus
  `l3_first_name` (computed by the planner, never missing). Every other
  required var (e.g. `outreach_hook`, researched after picks) counts as
  present at allocation and stays guarded by dispatch's required-vars hold.
- Order inside the loop: `plan` (no `--facts`) writes
  `<date>-<label>-facts-needed.json` = `[{account_id, domain, names:[...]}]`
  for every account with a head-allotted pick whose chain needs listing
  facts → `listings prepare --accounts <that file>` → subagents →
  `listings ingest` → `plan --facts <facts.json>` walks the chains.
- The planner reads the facts file as plain JSON (no import of
  `tools/research`); R1's shape is the contract, validated on write.

**R4 · Dispatch (revised, Luka 2026-10-05: "the writing agent should send
the variables to attio and the dispatch just dispatches all together... i
dont want additional fields in attio for every variable").** ONE person
field, `send_vars` (text): a JSON object of variable name → value for that
person's email, plus `_expires_at` (the earliest R1 `expires_at` among its
vars) and `_campaign` (the routed row name). Keys starting with `_` are never
sent. Dispatch ignores `send_vars` whose `_campaign` is not the person's
routed campaign (hold `push:review_pending`), so old-cycle variables can't
ride a different email. Confirmed by Luka 2026-10-05 ("Yes, build it"). The writing/render
step writes it; dispatch expands it into `custom_variables` (its keys win over
`flatten()` on a clash) and `required_for` counts its keys as present. Dispatch holds
`push:fact_expired` when now >= `_expires_at` (00:00 UTC). New variables in future
campaigns go into the same field: no new Attio field per variable. (Replaces
the earlier `person_vars` / `person_vars_expire` in the routing file; the
planner still reads the R1 facts file for the chain walk.)

**R5 · Listing researcher** (`tools/research`, model tail like the hook
pipeline). `python3 -m tools.research listings prepare --accounts FILE
--label L` writes one prompt file per batch of up to 5 accounts (the method below);
subagents answer one JSON response each; `python3 -m tools.research listings
ingest RESPONSES --run RUN` validates them and writes R1 facts:
`listing_category` always, `listing_name` for `with_days` and `no_days`,
`listing_days` for `with_days` only. Method, from the 50-account test:

1. The firm's own live feed (AppFolio `<sub>.appfolio.com/listings`,
   Buildium, Rent Manager, Rentvine, ShowMojo, own site).
2. Per address, Zillow `zillow.com/homes/<street>-<city>,-<ST>-<zip>_rb/`
   via Exa. Days = today minus the latest "Listed for rent" row (never the
   days-on-Zillow counter, which resets). Check the page's city matches.
3. No Zillow page: MLS mirrors' "List Date" → Zumper "Days on market" →
   HotPads "Listed <date>" (no year printed: lower confidence, say so).
4. Attribution: the listing names the firm or matches its feed and template.
5. Apartment communities: no days exist; name the most specific open thing
   (a unit, a floor plan, the community) → `no_days`.
6. Nothing live of their own → `none`.

Run only for accounts whose picks could reach a row needing listing facts
(cost), and inside the same loop run as dispatch (48 h expiry).

## Ownership

| Part | Owner |
|---|---|
| R1 schema + validator, R5 listing researcher | gtm-hub-5d (copy/research session) |
| R2 sheet rows + Fallback column, R3 allocation, R4 dispatch, loop wiring in `daily-loop.js` | gtm-hub-b3 (loop session) |

**R7 · Approval in Attio (Luka, 2026-10-05: "Attio view").** Every
personalized email (any pick whose copy uses a researched fact or a hook) is
rendered (subject + step-1 body with its vars filled in) and written to the
person in Attio as one review-only field, `review_email` (text), shown in
the same Attio view Luka already uses for hooks. Approval reuses the existing
switch: `hook_status` (draft / approved / rejected), which pre-flight already
enforces (`preflight.py`, "must be 'approved'") and the planner already
routes (`tools/planner/research.py`); it now applies to every personalized
pick, not only hook copy. A rejected pick is released (re-research next run).
Guard: "approved" means approved for THIS text. For listing-personalized
picks, `review render` sets `hook_status = draft` whenever the rendered text
differs from the stored `review_email` (or none was stored), and dispatch
pushes only when `hook_status = approved` AND its own render equals the
stored `review_email` (else `push:review_pending`). Hook-only picks keep
today's rule; a first render never resets an existing hook approval. The send itself still uses
the batch vars (R4), never the review text. Edits: hooks keep today's flow
(edit `outreach_hook` inline); a wrong listing fact is a reject. Owner: the
loop session (render from the campaign copy pre-flight already fetches,
Attio write, dispatch gate).
