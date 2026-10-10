# Allocation design — Fallback chain, Share % split, the LinkedIn engine and Campaigns-tab redesigns

Covers the design of node 4 (fill + allocate): the research-driven Fallback
chain walk, the Share % allocation across personas and rows, the WPL2
LinkedIn-engine redesign, and the 2026-10-04 Campaigns-tab redesign. Moved
verbatim from `tools/planner/CLAUDE.md` on 2026-10-10; the rules an agent
needs every turn stay in that file.

**2026-10-05, research-driven allocation** (R2-R4 in
`context/process/16-research-driven-allocation.md`, with the refinements
both sessions agreed; decisions.md 2026-10-05 "Three listing categories" and
"Allocation and dispatch depend on per-account research"). Which row a
person gets now depends on what listing research found for their account.
The load-bearing facts:

- **`Fallback` column** (optional header, last on the live tab;
  `CampaignRow.fallback`): the full name of the next row in a chain. The
  live L4 chain: `sales/.../slow-listing` (Share 50; needs firstName,
  listing_name, listing_days, l3_first_name) -> `sales/.../listing-named`
  (Share blank; firstName, listing_name, l3_first_name) ->
  `content/.../advice` (Share 10, its own). `allocate.resolve_chain`
  follows it; a link naming no Live/Planning row at the same level, two
  rows, or a row already in the chain ENDS the chain there (never a crash)
  and is listed under the report's `campaign_rows_bad_fallback`.
- **Share % allots to chain heads exactly as before** (a blank-share row is
  never allotted directly), so a chain's share applies to the chain as a
  whole. Then each allotment WALKS head -> Fallback: the first row the
  person may take (`row_matches`: not Archived, level, Department, size,
  sub-niche, channel; plus a copy-angle not received) whose needs within
  `models.ACCOUNT_FACT_NAMES` (`listing_category`, `listing_name`,
  `listing_days`) and `l3_first_name` are all present and unexpired wins.
  Every other required var (firstName, outreach_hook, ...) counts as
  present here and stays guarded by dispatch's required-vars hold. The
  Planning hold and the daily-total trim apply to the row the walk lands
  on. No row fits -> `fill:no_row_fits` (detail names what stopped each
  row); landing past the head flags `fill:fell_back` (`head -> row`).
- **`--facts PATH`** (repeatable): R1 files from
  `tools.research listings ingest`, read as plain JSON by `facts.py` (never
  an import of `tools/research`). A fact is valid while `as_of <
  expires_at` (a date is 00:00 UTC that day); `as_of` is now, or 00:00 UTC
  on `--date` when that is later, never earlier than now (a loop that
  crosses UTC midnight keeps its `--date`; judging at that midnight let
  facts that had expired since route a pick with stale vars). Account
  facts key by `account_id`, person facts by `record_id`; the latest
  `found_at` (then the later file) wins a duplicate. **An account's
  listing facts are one research result:** all from the file whose
  `listing_category` wins, the other files' listing rows `superseded`
  (per-name merging paired one run's `listing_name` with another's
  `listing_days`, and kept a listing a newer `none` said was gone);
  listing rows with no category in any file count `no_category`. A
  missing or non-JSON file stops the plan; an unreadable row is counted
  (`report.facts`: read = kept + superseded + expired + unreadable +
  no_category). Person facts are read and counted but never put in
  `vars`: a researched hook in `person_vars` would override Luka's inline
  Attio edit at dispatch.
- **No `--facts` = no walk.** Every pick keeps its head; one whose chain
  needs listing facts is flagged `fill:facts_pending`. That first pass
  exists to write the facts-needed file.
- **No `listing_category` = not researched, never "no listing".** R5
  writes it for every account it covers (with_days / no_days / none), so
  with `--facts` an account without an unexpired one (never researched,
  research failed, facts expired) keeps a head that needs listing facts:
  `fill:facts_pending` (detail names the account), no vars, and
  dispatch holds it `push:missing_variable`. Only a researched `none`
  falls to content. Before this (2026-10-05 review) such picks took the
  content angle with no review gate, or stopped `fill:no_row_fits` at
  L3/L2.
- **`<date>-<label>-facts-needed.json`** (every plan, `[]` when empty;
  CLI prints `facts-needed:`): `[{account_id, domain, names}]` for every
  account with a head allotment (pick, held or trimmed) whose chain needs
  any `ACCOUNT_FACT_NAMES`, names = their union in `ACCOUNT_FACT_NAMES`
  order, batch order. It does not depend on facts, so both passes write
  the same list.
- **`l3_first_name`** (`fill.l3_first_name`): the first name (`first_name`,
  else the first word of `full_name`) of the account's best banked Head of
  leasing, else Head of operations (title priority, then record id), else
  the literal `whoever runs leasing`. Every banked head counts, screened
  or not (the email names them to their C-suite, it never contacts them).
  The plan doc lists it per account under `allocation.l3_first_name` when
  facts are given.
- **The pick** carries `campaign_row` / `campaign_ids` = the landing row,
  `head_row`, `vars` (`{name: value}` for every walk fact the landing row
  needs, `l3_first_name` included) and `vars_expire` (the earliest R1
  `expires_at` used; absent when none). `allocation.walk` in the plan doc
  counts `fell_back`, `no_row_fits`, `facts_pending` and each head -> row
  landing.
- **routing.json** gains two RESERVED keys, always written (`{}` when
  empty; dispatch reads the presence of `person_vars` as "R4 or later"):
  `person_vars` (`{record_id: vars}`, routed picks with vars only) and
  `person_vars_expire` (`{record_id: vars_expire}`, only picks with an
  expiring fact).
**2026-10-05, Share % allocation** (contracts C3, C5, C6 in
`context/process/15-process-upgrade-build.md`; design
`context/outbound-2026-10.html`). Node 4 is fill + allocate. The load-bearing
facts:

- **Personas group people.** Five personas, one level each
  (`models.PERSONAS` / `PERSONA_LEVEL`): C-suite L4, Head of leasing L3,
  Head of operations L3, Leasing manager L2, Leasing agent L1. A banked
  person's persona is the record's `persona`; when blank,
  `tools.finder.persona.persona_for_title(job_title)` (loaded lazily by
  `fill.load_persona_fn`); when the title is blank (`no_title`) or that
  module is missing or raises, the fallback `models.persona_from_level_role` (L4 any role → C-suite; L3 +
  Leasing / Operations → Head of leasing / operations; L2 + Leasing →
  Leasing manager; L1 + Leasing → Leasing agent; anything else →
  `fill:no_persona`). The report's `persona_derivation`
  (`record`/`title`/`level_role`/`none`) and `persona_module` say which
  source was used; read both before trusting a proof run. The tab's
  persona COLUMN is still description only and never compared.
- **Share % splits each persona over the Live + Planning rows**
  (`allocate.py`, pure). Eligible rows: the persona's level, a Department
  list containing the person's `role_type` (any department at L4), size,
  sub-niche, channel (a LinkedIn row needs a profile), share > 0, and a
  copy-angle the person has not received. Quotas are largest-remainder
  shares per (persona, eligible-row set); people are assigned best first
  by smooth weighted round-robin. Old lane tags (`slice`,
  `outreach_track`) never choose a campaign; a pick's slice is derived as
  `function/level/approach` and written under `--apply` (`fill:slice_derived`).
- **Planning shares are held.** People allotted to a Planning row stay in
  the bank (`fill:held_planning`, detail names the row), so flipping a row
  Live later does not change anyone else's split.
- **Volume is the daily total per channel** (`sheet.read_daily_totals`: P
  minus E on the month tab's `Total` row for email, `LinkedIn total` for
  LinkedIn; a missing row or blank P falls back to the lane rows' sum,
  `source: lane_sum`). The batch is trimmed to the remaining total,
  proportionally to what each row was given (`fill:over_daily_total`).
  Every channel at 0 or missing short-circuits the plan after node 1 with
  the note `no daily total: every channel total is 0 or missing`. Lane P
  still feeds the `demand` ledger (`demand:capped_by_supply`).
- **E has a home for every lane that gets sends.** The `Total` row's E is a
  SUM over the lane rows, and Share % sends to lanes with no P (the Oct
  tab's Mentorship). Write-back reads every lane row, P filled or blank
  (`sheet.read_demand(include_unplanned=True)`), and writes E on each that
  got sends; sends on a lane with no row stop `writeback:no_lane_row`
  (`lane:<channel>:<lane>`). At plan time `sheet.e_lanes` lists the lanes
  with a row (report `e_lanes`). **Integration pass (2026-10-05):** a pick
  on any other lane still ROUTES by its campaign and is only FLAGGED
  `route:no_e_row` (demand is the channel's daily total). Open: the Oct
  tab has no `Content advice` row, so content sends are not in the Total
  row's E and the day's remaining does not fall for them until Luka adds
  that row.
- **The Rules tab** (`Rules!A1:B50`, key/value rows):
  `Max people per level per account`, default 1 when the tab or row is
  missing (report `max_per_level`, `max_per_level_source`, `rules_note`).
  Within a level, best first: the finder's own
  `tools.finder.persona.title_priority(persona, job_title)` (loaded lazily
  by `fill.load_rank_fn`; it normalises the title and matches the
  `personas.json` priority REGEXES, so never compare those as substrings),
  then an email already on file, then persona order, then record id.
  Report `rank_module` says whether the ranker loaded; without it every
  title ranks 0. The 4-per-account
  cap (`fill:account_cap`) and one catch-all per account
  (`fill:catch_all_cap`) still apply.
- **Exactly one campaign per pick (C3), at dispatch too.** Every pick
  carries `campaign_row`; `route.route_picks` checks only that row
  (`route._route_assigned`, `ROUTE_PRECEDENCE` order) and returns its one
  id, use case and required vars. A pick with no assigned row keeps the
  field-matching path. Banked people have no seniority, so an L3 and an L1
  at same-size accounts can share one dispatch segment. **Integration pass
  (2026-10-05):** both route; routing.json carries the reserved key
  `person_campaign` (`{record_id: campaign_id}`, every routed pick with one
  id) and each segment entry carries `require_by_campaign`
  (`{cid: [vars]}`). `tools/ingest/dispatch.py` narrows each person to
  their one campaign (`narrow_to_person`; a pinned campaign that failed
  the campaign gate stops `route:campaign_failed_preflight`, never
  re-routed) and reads each campaign's own vars (`required_for`). A
  routing file without either key keeps the old even split.
  `route:segment_conflict` is retired. A pick dict's campaign field is
  `campaign_ids` (a one-item list, `[]` when unrouted) everywhere:
  `models.PersonPick.to_dict`, plan.json, contact.json; readers stay
  tolerant of the old `campaign_id`.
- **contact.json** (`runs/<date>-<label>-contact.json`, always written,
  `[]` when empty): a JSON array of the plan's pick dicts with
  `needs_contact` true and one campaign id, held-for-research picks
  included. `needs_contact` is true unless a Verified or Catch-all email
  verified within 30 days is on file; a stale email stays on the pick, so
  the contact step verifies it before paying for a lookup.
- **Refill means never searched.** `refill.json`'s `refill_accounts` lists
  the picked accounts whose `people_found_at` is empty (flag
  `accounts:refill_needed`, detail `never searched (people_found_at
  empty)`); `reverify_people` lists picks whose on-file email is older
  than 30 days. Report `find_accounts` is the refill count.
- **Nobody found = skipped, first** (Luka, 2026-10-05). The ingest stamp
  writes `companies.people_found` (the finder's count); a 0 stops
  `accounts:nobody_found` in `_gate` before any state check, in both
  pickers. `_people_found` reads the raw value because `Attio.value` chains
  shapes with `or` and returns None for a stored 0. To search such an
  account again, fix its data and clear `people_found` and `people_found_at`.
  `companies.icp_status = Unreachable` (binned: identity not confirmed)
  stops `accounts:unreachable` before that, even with people banked.
- **In ICP only** (Luka, 2026-10-06: "when doing the batches it must be
  in-icp only. so the premise should start with 25 qualified accounts per
  batch"; "icp also means not long term rental"). `_gate` stops every
  account whose `companies.icp_status` is not exactly `In ICP` before the
  ranking: Unreachable (`accounts:unreachable`), any `Out - ...`
  (`accounts:out_of_icp`), and blank / Unclassified / Borderline
  (`accounts:not_in_icp`). A batch is the first 25 In ICP accounts. Test
  fixtures carry `icp_status: In ICP`.
- **Bank-only accounts read Available.** Banked people carry no email, so
  `account_state.account_view` alone would read every bank-only account
  Exhausted. `accounts.py` recomputes the view with
  `incoming_emailable = bank candidates + 1 if never searched`; no change
  to `tools/ingest`. Accounts with bank candidates rank first (more levels
  covered first), then never-searched accounts, then the rest.
- **`--what-if-live`** (dry-run only): every Planning row reads Live in
  memory with placeholder id `whatif-row-<n>` where its id is blank; the
  plan doc and report list them under `what_if_rows`. The CLI exits 2 and
  `run.plan` raises `ValueError` when it is combined with `--apply`. Its
  plan, routing, research and refill files are
  `<date>-whatif-<label>-*.json`, never the day's `<date>-plan.json` /
  `<date>-routing.json` that dispatch and its write-back read.
- **The LinkedIn per-account cap (2)** is enforced in fill since
  2026-10-08; the one-channel-per-14-days rule is covered by
  `fill:in_sequence` + the 90-day `fill:contacted_recently` (both pinned in
  `test_channels.py`).
**2026-09-16, LinkedIn (WPL2) — channel-aware from top to bottom.** A
second channel, LinkedIn, landed alongside Email —
`context/process/11-linkedin-heyreach.md` is the original (since
superseded) channel design, the 2026-09-16 18:16 entry (and its 18:18
amendment) in `decisions.md` is the grill. LinkedIn now sends only
through the LinkedIn engine (Unipile + Convex, `tools/linkedin/`, provider
`unipile`), designed in `context/process/12-linkedin-engine-prd.md`;
HeyReach retired 2026-09-24 (decisions.md 2026-09-24 17:26). The planner
never names a LinkedIn provider: it fills and routes by the Campaigns
tab's `channel` column, and dispatch sends every LinkedIn row to the one
LinkedIn provider. The load-bearing facts for anyone editing this package
next:

- **`models.lane_key(channel, lane) -> f'{channel}:{lane}'` is THE key** for
  lane demand, executed counts and the loop's KPI state — a bare lane
  string must never be used as one of those dict keys. Email `'podcast'` and LinkedIn `'podcast'` are two different lanes
  with two different P/E cells on the sheet (rows 3 and 12) and two
  different budgets; folding them onto one key would let one channel
  silently spend the other's demand or credit the other's E cell.
  `writeback.executed_by_lane`'s and
  `loop._went_by_lane`'s return dicts, and `sheet.write_executed`'s lookup
  into `executed`.
- **`route:channel_mismatch`**: a Live row structurally matches the pick
  but belongs to the other channel — never the generic `route:no_live_row`,
  which means no row matches at all.
- **`route.with_people(table, pick_dicts, routed)` gained a required third
  argument** and two new RESERVED top-level keys in `routing.json`,
  alongside `people`: `channels` (`{campaign_id: channel}`) and
  `person_channel` (`{person record id: channel}`), built from `routed`
  (node 5's own output) so dispatch can choose a provider per campaign row
  without re-reading the sheet. Both are skipped for a `Routed` whose pick
  has no `record_id` yet, same as `people`; dispatch tolerates their
  absence, so an old routing.json with neither key still works.
- **A pick's channel is its assigned row's `channel`** (the 2026-10-05
  block); fill no longer chooses a lane or a channel per person.
- **A LinkedIn row's use case comes from the `copy-angle` column** (named
  `use-case` until 2026-10-04), falling back to its own variant token
  (`'note'`/`'no-note'`) only when that cell is blank or `'-'`. (Email
  rows read `copy-angle` too since 2026-10-04, guarded by the name check
  below.) A LinkedIn campaign's id comes from the `LinkedIn id` column (the
  LinkedIn engine's campaign id) regardless of `SENDING_PROVIDER`, which
  selects the EMAIL provider only.
**2026-10-04, the redesigned Campaigns tab.** Luka added `Approach`,
`Offer` and `Department`, renamed `use-case` to `copy-angle`, and planned
10 new email campaigns (Leasing + C-suite only, decisions.md 2026-09-30).
The load-bearing facts:

- **The columns are the source of truth; the name is a label that must
  agree.** An email row's lane is `Approach`, its use case `copy-angle`,
  its function `Department` (a blank or `-` cell falls back to the name).
  Dispatch's re-touch memory (`dispatch.use_case_token`, the name's LAST
  token) and the copy doc still join on the NAME, so a Live/Planning email
  row whose `Approach` differs from the name's first token, or whose
  `copy-angle` differs from its last, carries `CampaignRow.name_mismatch`
  and routes nobody: `route:row_name_mismatch` (detail names the row), and
  the plan report lists every such row under `campaign_rows_name_mismatch`
  even when no pick reached it. Archived rows are exempt (the old ones say
  `11-250/owner-reporting` or `-`). `route.routable` counts a mismatched
  row as routable (like a blank id), so the stop is loud at route.
- **C-suite rows match executives in ANY department**
  (`models.ANY_FUNCTION_LEVELS = ('L4',)`). Our data files every
  executive under function Ops while the four L4 rows say Department
  Leasing; on an L4 row the Department says what the campaign is about,
  not who receives it. L3/L2/L1 rows filter on Department, so a person
  below L4 whose `role_type` is not listed has no row and stops
  `fill:no_row`.
- **The persona column is description only.** `route._row_applies`
  filters on Status Live, approach, level, Department (below L4), size;
  sub-niche and channel are checked in `matching_rows`. The column
  ("Owner, CEO, COO, CFO, President", "Leasing Manager") is never compared;
  the person's persona groups people at fill (the 2026-10-05 block).
- **Hooks are unchanged.** Node 6 still holds podcast/mentorship picks
  only (`research.RESEARCH_LANES`). The C-suite sales row requires
  `outreach_hook`; the planner does not hold or stamp those picks, so
  dispatch's required-variable check is the gate that holds them until an
  opener process for sales exists (Luka has not defined one).
