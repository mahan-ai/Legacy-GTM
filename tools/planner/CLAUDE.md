# tools/planner — today's demand to picked, filled, routed people

Turns the Outreach Planner sheet's daily demand into specific people going
into specific campaigns on the active sending provider, without breaking any
account rule, and writes back what actually went. **Corrected 2026-09-16:**
this said "Instantly campaigns" when the sending provider was Instantly;
the provider is Smartlead now (see `tools/ingest/CLAUDE.md`'s State block),
and this module was already provider-neutral in code (`sheet.read_campaigns`
selects the id column by provider), just not in this sentence. Designed in
`context/process/04-decision-layer.md` and `06-instantly-dispatch.md`
(both written for Instantly and not yet updated for Smartlead); decisions in
`context/process/decisions.md`.

**2026-10-08, email and LinkedIn in parallel, on different people** (Luka;
memory `email-linkedin-parallel-channels`, go-live plan items 6-11).
`fill.py` (`_choose_per_level`) and `allocate.py`; tests
`test_channels.py`. The load-bearing facts:

- **The split.** The month tab's `LinkedIn total` remaining (P - E) is the
  day's LinkedIn number; no ramp logic. Inside each account (batch order)
  and level, LinkedIn goes first: the best LinkedIn-capable people take
  the level's slots on LinkedIn until the remaining is used, then the
  rest are taken for email exactly as before. One person per level per
  account holds across both channels; LinkedIn takes at most
  `LINKEDIN_ACCOUNT_CAP` (2) an account. Each chosen person is allocated
  over their own channel's rows only, so Share % splits each channel on
  its own. LinkedIn order is title priority, persona, record id (the
  email-on-file tie-break is an email cost). A LinkedIn pick allotted to
  a Planning LinkedIn row is held and still uses that day's slot.
- **LinkedIn-capable** = L4/L3 persona, a `linkedin` URL, a Live/Planning
  LinkedIn row that fits (`row_matches`), and an unexpired `strong`
  `linkedin_presence` person fact from `--facts`. `weak` goes to email;
  `left` stops `fill:left_company` on both channels.
- **L4/L3 only, a hard guard** (`models.LINKEDIN_LEVELS`). `allocate.
  _channel_matches` never matches an L2/L1 to a LinkedIn row whatever its
  `target_level` says; an L2/L1 whose only rows are LinkedIn rows stops
  `fill:linkedin_level`; a LinkedIn pick below L3 stops
  `route:linkedin_level`; the report lists every such row under
  `campaign_rows_linkedin_level`. A `Fallback` to the other channel ends
  the chain (`campaign_rows_bad_fallback`).
- **A failed email lookup closes email only.** `fill:lookup_failed` now
  stops a person only when LinkedIn does not take them (same detail).
- **...and such a person is account supply while LinkedIn is on**
  (2026-10-08). `accounts.linkedin_on(rows, remaining)`: a Live or
  Planning LinkedIn row on the tab AND the `LinkedIn total` remaining
  above 0. Then `fill.bank_candidates(linkedin=True)` keeps an L4/L3 with
  a LinkedIn URL whose only stop is `fill:lookup_failed`
  (`fill.linkedin_supply`), so an account whose remaining people only
  LinkedIn can take is Available (the `incoming_emailable` rescue in
  `accounts._assess`), not Exhausted, and reaches a batch; fill then
  lists them in presence-needed. No presence check at picking (presence
  is the second pass). Off, the email-only bank byte for byte;
  `account_state.py` is unchanged (it stays email-only and standalone).
  Tests `test_channels.py`: `test_linkedin_on`,
  `test_lookup_failed_is_supply_only_for_linkedin`,
  `test_plan_passes_linkedin_on`.
- **Presence is a two-pass, like listing facts.** Every plan writes
  `<date>-<label>-presence-needed.json`: the people a LinkedIn row fits
  with no unexpired verdict, in LinkedIn order, capped at 3 x the
  LinkedIn remaining less the `strong` verdicts in hand (flag
  `fill:presence_needed`). `python3 -m tools.finder presence --needed
  <it> --label L` reads them through Apify and writes
  `tools/finder/runs/<date>-<label>-presence-facts.json`; the next plan
  takes it with `--facts`. No verdict = not on LinkedIn today (email if
  they can; `fill:linkedin_presence` when only LinkedIn rows fit).
- **Exclusivity is the old rules, now pinned** (`test_one_channel_at_a_time`):
  an active LinkedIn enrollment stops `fill:in_sequence`; any touch inside
  90 days, either channel, stops `fill:contacted_recently`.
- **Artifacts.** Picks carry `channel`, LinkedIn picks `needs_contact:
  false` and `linkedin_presence` (+ `_expires`); routing.json's
  `person_channel` / `channels` / `person_campaign` carry them to
  dispatch (WPL2, unchanged); `contact.json` and `reverify` never list
  them; research.json entries carry `channel` and `linkedin`, and
  `python3 -m tools.planner hookable <research.json> --out PATH` keeps
  entries with an email OR on LinkedIn (the batch workflow's hook input).
  Report: `picks_by_channel`, `routed_by_channel`, `presence_needed`,
  `allocation.channel_split`; the CLI prints `picks by channel:` and
  `presence-needed:`; the Slack summary prints `Picks by channel:` and
  computes each row's "% of level" within its channel; `batch_index`
  rows carry `picks.by_channel`.
- **LinkedIn total 0 = the email plan, byte for byte** (routing, contact,
  research, refill, facts-needed and every fill stop identical on the
  fixtures; the plan doc only gains `presence_needed_path` and
  `allocation.channel_split`).
- **The batch workflow** (`batch-to-review-v3.js`, session d67b67e4's
  `workflows/scripts/`) needs three edits, none in this repo: after the
  p2 plan, run `tools.finder presence` on `<D>-<B>-p2-presence-needed.json`
  (in parallel with the listing researchers); add its facts file to every
  later plan's `--facts`; and in Prep step 3 replace "entries whose email
  is non-empty" with `python3 -m tools.planner hookable <final-research>
  --out <final-research-emailable>`. Openers need no change (`openers
  prepare` reads every sales pick, any channel). **Built 2026-10-08** as
  `batch-to-review-v4.js` in session ded05168's scratchpad (`linkedin/`,
  generated from v3 by `make_v4.py`), plus two more edits: the presence
  read passes `--today <T>` so its facts file name is predictable, and the
  hook rules say a pick on Mahan's seat (`-mahan-` in its campaign id)
  speaks as Mahan ("our podcast", never "my podcast").

**2026-10-08, The 50/50 note test** (Luka: a 50/50 test of connection
requests with a note vs without). Tests: `test_channels.py`'s
`test_note_test_*`. The load-bearing facts:

- **Two rows per lane per sender, never a variant.** The Campaigns tab
  carries 12 LinkedIn rows, `li/<sales|podcast|mentorship>/L4/<luka|mahan>/
  <no-note|note>`, one per approved copy section
  (`context/strategy/linkedin-copy-2026-10.md`). One row per sender because
  one engine campaign binds one seat. A request-step variant inside one
  campaign cannot carry the test: `copy_doc` refuses a variant on a blank
  request and a variant whose tokens differ from variant 1's.
- **Every row:** Status Planning (until Luka flips it), channel LinkedIn,
  Approach and copy-angle = the lane, Department `Leasing, Operations`,
  target_level `L4,L3`, persona `C-suite, Head of leasing, Head of
  operations`, required vars `first_name, outreach_hook`, `seat`
  `luka-main` / `mahan-main` (description only), `LinkedIn id` blank until
  the engine campaigns exist (id convention `li-sales-l4-luka-no-note`).
- **Share %:** sales 9, podcast 8, mentorship 8 on every row, so 100 over
  the LinkedIn rows and the note and no-note rows of a lane and sender
  always equal. Lane weights are a proposal for Luka.
- **How even it is.** Within one persona group and one plan, note and
  no-note are exactly equal on an even count. An odd count leaves one over,
  and it goes to the row that sorts first: no-note, then luka, then sales
  (ties go to the lower sheet row; `sort_tab` orders by name). Below 12
  people of one persona in a plan, rows also fill in tab order, so sales
  comes first and mentorship last (10 C-suite: sales 4, podcast 4,
  mentorship 2; luka 6, mahan 4). Nothing rotates between days.
- **One person, one request.** Each pick gets one row (C3) and dispatch is
  pinned to its one campaign (`person_campaign`). The engine refuses a
  second order for the same person on any seat (`sequence:duplicate_profile`).
  Both variants of a lane are one use case (`dispatch.use_case_token` gives
  the lane), so a person who got either variant never gets the other later
  (`fill:exhausted_use_cases` once all three lanes are used).

**2026-10-08, every batch is half 51-250, half 11-50** (Luka: "i cant burn
through 51-250 in the next few weeks only. need the 11-50 to test copy
on"). `pick_accounts` ranks exactly as before, then each size band takes
its best-ranked accounts up to its target (`accounts.size_targets`): 51-250
gets floor(n x share / 100), 11-50 the rest, so 25 = 12 + 13 (the odd one
always to 11-50, the band being spent; no state carried between batches).
The share is the Rules tab's `51-250 share of each batch` (0-100, `%`
optional; default 50 while the row is missing, as it is today). A band
with too few eligible accounts is filled from the other, best-ranked
first, and each fill-in flags `accounts:size_band_short` (detail `51-250
short (5 of 12); filled from 11-50`). The picked keep rank order, never
size-first; `accounts:over_batch`'s detail is the account's size. The plan
doc and run report carry `size_split` (`targets`, `picked` per size,
`short`, `share_51_250`, `share_source`) and the CLI prints `accounts by
size: ...`. `--cohort` keeps its exact list (`targets: null`), so in the
daily loop the split happens at p1 (`--accounts 25`) and every
cohort-pinned step after it inherits it; `batch_index`'s `account_sizes`
already shows the split.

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
- **Live evidence** (read-only, `--what-if-live --date 2026-10-05`, the 25
  accounts of `tools/finder/runs/2026-10-05-proof2-find-accounts.csv`):
  `runs/2026-10-05-rda-accept.json` (no facts): 45 picks, 20
  `fill:facts_pending` (C-suite slow-listing 10, L3 slow-listing 7, L2
  slow-listing 3), facts-needed 16 accounts (10 need name + days, 6 name
  only). `runs/2026-10-05-rda-accept-facts.json` (a HAND-MADE facts file:
  2 accounts with days, 2 no days, 1 none; not research output): of the 10
  C-suite slow-listing allotments 2 stay on slow-listing, 2 fall back to
  listing-named, 6 to content advice (1 `none` + 5 accounts with no facts);
  8 `fill:no_row_fits` (L3/L2 slow-listing picks at accounts with no
  `listing_name`: those rows have no Fallback); 37 picks, 6 in
  `person_vars`; 3 of the 5 accounts have no banked head, so their
  `l3_first_name` is the literal. **Superseded by the review fix:**
  `runs/2026-10-05-rda-fix-facts.json` (same cohort and facts file): 45
  picks, 0 `fill:no_row_fits`, 13 `fill:facts_pending` (the 5 C-suite
  allotments at unresearched accounts stay on slow-listing, plus 8 L3/L2
  slow-listing picks); C-suite slow-listing chain 7 slow-listing (2 with
  vars), 2 listing-named, 1 content (the researched `none`); 6 in
  `person_vars`.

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
- **Live evidence** (read-only, `--date 2026-10-05`): `runs/2026-10-05-wpc-dry.json`:
  balanced; 25 accounts picked, all never searched (`find_accounts` 25);
  196 people arrived at fill; 0 picks, because all 10 rows are Planning:
  55 `fill:held_planning`, 106 `fill:no_persona`, 23 `fill:no_row` (every
  one a Head of operations: the live L3 rows list Department `Leasing`
  only), 11 `fill:level_taken`, 1 `fill:contacted_recently`. Persona
  sources: 90 from the title (`tools.finder.persona` loaded), 106 none (82
  `not_target`, 16 unknown title, 8 no title), 0 on record.
  `runs/2026-10-05-wpc-whatif-3.json` (`--what-if-live`, after the WP-C
  review fixes; the bank had grown to 256 people at fill): 37 picks, 31 routed,
  each segment one campaign. Split vs Share %: C-suite 19 → row 2 sales 9
  (50%), row 6 podcast 4 (20%), row 8 mentorship 4 (20%), row 9 content 2
  (10%); Head of leasing 7 → row 3 sales 6 (90%), row 7 podcast 1 (10%);
  Leasing manager 4 → row 4 sales 3 (70%), row 10 content 1 (30%); Leasing
  agent 7 → row 5 sales 5 (70%), row 11 content 2 (30%). 0 held, 0
  trimmed. Route stops 5 `route:no_e_row` (every Email content pick: the
  Oct tab has no `Content advice` row) and 1 `route:segment_conflict` (a
  C-suite podcast pick sharing a sales pick's segment). 8 contact picks;
  research holds 3. Persona sources: 80 title, 176 none (108
  `not_target`, 48 unknown title, 16 blank title with no level or role).
  The earlier `2026-10-05-wpc-whatif.json` (55 picks) predates the fixes:
  it ranked no titles, merged 12 segments and overwrote the day's
  plan.json and routing.json (regenerated since by a real dry plan).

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
- **Live dry-run evidence** (`tools/planner/runs/2026-09-17-wpl2-linkedin-dry.json`,
  read against the live sheet with `--date 2026-09-16`, the pinned cohort):
  112 people filled, every one of them on LinkedIn (as expected — every
  email campaign row was `live=FALSE` then, under the old TRUE/FALSE
  column the `Status` column has since replaced). Zero routed: 48 stop
  `route:no_campaign_id` (a live, matching LinkedIn row whose column M was
  still blank on that date), 60 stop
  `route:no_live_row` (mostly sales-lane picks — both LinkedIn sales rows
  are `live=FALSE` per the 18:18 amendment), 4 stop `route:channel_mismatch`.
  Zero routed is the CORRECT outcome of this run, not a defect.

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
- **Live evidence** (read-only, 2026-10-04): the live tab parses 10
  Planning + 35 Archived email + 8 Archived LinkedIn rows, no mismatches;
  every Planning row's `Smartlead id` is still blank. An in-memory what-if
  on the pinned cohort for 2026-10-02 (Planning rows flipped Live in
  memory, placeholder ids) routed 43: C-suite podcast 18, C-suite sales 5,
  L3 sales 7, L3 podcast 2, L2 sales 5, L1 sales 6. 168 Ops/Maintenance
  people below L4 stop `fill:no_route` (correct), and 9 C-suite people
  whose slice on record from earlier plans says `mentorship` stop
  `fill:no_lane_demand` (no mentorship P that day). With the real blank
  ids all 43 stop `route:no_campaign_id`. (`fill:no_route` and
  `fill:no_lane_demand` are retired codes; the 2026-10-05 block replaces
  this fill.)

## The nodes

| # | Node | Module | Ledger unit |
|---|---|---|---|
| 1 | Demand + daily totals + Rules | `sheet.read_demand`, `sheet.read_daily_totals`, `sheet.read_rules` / `max_per_level` | `demand` |
| 2 | Pick accounts | `accounts.py` (bank candidates first, never searched next) | `accounts` |
| 3 | Refill trigger | `accounts.py` (`accounts:refill_needed` = never searched) | `accounts` (flag) |
| 4 | Fill + allocate | `fill.py` (screening, one per level, `l3_first_name`) + `allocate.py` (Share % split, the chain walk) + `facts.py` (the R1 reader) | `fill` |
| 5 | Route | `route.py`, the one assigned row over `sheet.read_campaigns` | `route` |
| 6 | Research trigger | `research.py` | `research` |
| 9 | Write-back | `writeback.py`, driven off `dispatch execute`'s report | `writeback` |
| — | Sweep (`sweep_state`) | `writeback.py` | `sweep` |
| — | Daily driver | `loop.py` | `batches` · `lanes` |

The spine every node imports: `models.py` (dataclasses + lookup tables),
`reasons.py` (the closed vocabulary), `sheet.py` (the only module that
talks to Google Sheets). `run.py` wires nodes 1-6 and writes the
artifacts; `__main__.py` is the CLI.

## Commands

```bash
set -a && . ./.env && set +a
python3 -m tools.planner plan --accounts 25                 # dry run
python3 -m tools.planner plan --accounts 25 --what-if-live --label whatif   # Planning rows read Live, dry only
python3 -m tools.planner plan --accounts 25 --apply          # writes to Attio + the sheet
python3 -m tools.planner plan --date 2026-10-05 --fixtures tools/planner/fixtures/allocation_oct_2026 --no-report
python3 -m tools.planner writeback tools/ingest/runs/<date>-dispatch.json         # dry run
python3 -m tools.planner writeback tools/ingest/runs/<date>-dispatch.json --apply
python3 -m tools.planner loop                                # REFUSES (exit 2) until ported; the day runs via daily-loop.js
python3 -m tools.planner plan --cohort tools/planner/runs/<date>-cohort.txt --label cohort-dry
python3 -m tools.planner plan --cohort <cohort> --label b1-p2 --facts tools/research/runs/<date>-<label>-facts.json   # walk the chains
python3 -m tools.finder presence --needed tools/planner/runs/<date>-b1-p2-presence-needed.json --label b1-presence   # paid, ~$0.005/person
python3 -m tools.planner plan --cohort <cohort> --label b1-f1 --facts <listing facts> --facts tools/finder/runs/<date>-b1-presence-presence-facts.json
python3 -m tools.planner hookable tools/planner/runs/<date>-research.json --out <path>   # email OR LinkedIn
python3 -m tools.planner.test_planner                        # every suite, no network
python3 -m tools.planner.batch_index --batch <label> --plan-date <D> --today <T> [--append]   # one summary row per batch, below
python3 -m tools.planner.batch_index --selftest               # fixtures only, no network
python3 -m tools.planner.daily_review [--date D] [--write] [--slack]   # the daily outbound review; dry = prints only
python3 -m tools.planner.test_daily_review                    # its fixture tests, no network
```

| Module | What it does |
|---|---|
| `daily_review.py` | The daily outbound review (Luka, 2026-10-07/08), read-only toward every vendor and Attio. Opens with vendor health: per paid vendor (Findymail, Prospeo, Anymailfinder, Icypeas, Enrow, vulnv, Apify, Exa, OpenRouter) calls, finds, refusals, errors with HTTP status and $ over 24h and 7 days, from the contact reports' `vendor_calls` (since 1600692; older reports add finds and $ only, shown as `57+` calls), the find runs, the hooks state, the live Apify run list and OpenRouter's `/key`; live balances from each vendor's free read plus the InboxKit wallet. Red flags lead: calls with zero finds, any refusal or error, a failed balance read, a balance under its floor or a bad plan, a renewal within 10 days. Then north-star pace (Attio positive enrollments/people from `count_from`, ICP-eligible, vs the straight line to 100 by 2026-12-31, and people sequenced per day vs the needed pace), batch KPIs since the last review and cumulative (the KPI file's definitions via `fill.screen_person`, by size band and channel, email find rate by rung, vendor $ per sequenced lead from `batch_index.build_row`), one bottleneck line vs the baseline, open tests, and the two batch tables. Floors, renewals, open tests, the baseline and T1–T3 live in `context/history/review-watchlist.json`. Writes only its run report (`<date>-daily-review.json`) and, with `--write`, one block in `context/history/outbound-kpis.md` (newest first, atomic replace, one per day); "since the last review" = batches not covered by the newest report that wrote its block |
| `batch_index.py` | One summary row per outbound batch (`build_row`), read from the run files already on disk across `tools/finder`, `tools/planner`, `tools/research` and `tools/ingest` for one `<batch>` label — accounts + sizes from the frozen `<plan_date>-<batch>-final-plan.json`, finder/contact/review spend and outcomes, `listing_groups` from the facts files the plan named, `picks`/`share_check` from the plan's own `allocation`, openers/hooks research counts, `minutes_by_step` from each step's own timestamps. Every field is `null` when its source file doesn't exist yet — a batch mid-run is a valid, partial row. `--append` adds it as one line to `context/history/batch-index.jsonl` (append-mode only, refuses a second row for the same batch label); without it, prints the row as JSON |

**Test modules** (all green as of 2026-10-05 after the WP-C fixes, run
via `python3 -m tools.planner.test_planner`, no network):
`test_sheet_writeback.py` 55, `test_allocate.py` 18, `test_chain.py` 21
(the Fallback chain walk, facts reader, facts-needed, `person_vars`; added
2026-10-05), `test_accounts_fill.py` 47, `test_route_run.py` 47 (counts as of
2026-10-08, the size split),
`test_loop.py` 20, `test_channels.py` 18 (email + LinkedIn, the 50/50 note test and failed lookups as LinkedIn supply, 2026-10-08),
plus 1 canonical-fixture check in `test_planner.py` itself (the umbrella
runner, not a separate suite). Run separately:
`python3 -m tools.planner.test_summary` (24) and
`python3 -m tools.planner.batch_index --selftest`. `fixtures/allocation_oct_2026/` is the allocation fixture (the live
Oct 2026 month tab, the live Campaigns header with `Share %`, the Rules
tab, four accounts whose people each land in one declared bucket; since
2026-10-05 a `Fallback` column and the chain row 2 -> row 14
`listing-named` -> row 9 content, row 2 needing the listing facts); the
tests patch it in memory, never on disk.
`fixtures/campaigns_oct_2026/campaigns_tab.json` is a verbatim read-only
snapshot of the live tab (2026-10-04); it lives in its own directory so
`FixtureSheet.from_dir(fixtures/)` never sees two files naming the same
range.

`plan` (not `--what-if-live`) writes `tools/planner/runs/<date>-plan.json`, `<date>-routing.json`,
`<date>-research.json`, `<date>-refill.json` (`refill_accounts`: picked
accounts never searched; `reverify_people`) and
`<date>-<label>-contact.json` (the routed picks with `needs_contact`, the
contact step's input) and `<date>-<label>-facts-needed.json` (the listing
researcher's input, the 2026-10-05 research block); `writeback` reads a persisted
dispatch report (`tools.ingest.report.build_report`'s shape) plus the plan
doc it was run against. Each lane's E goes to the row whose column-A label
matches in a fresh read of the month tab taken right before that write
(`sheet.locate_e_cell`, E column re-resolved from the fresh header), never
the row `read_demand` saw; a label that is gone or on two rows writes
nothing and stops `writeback:no_lane_row` / `writeback:ambiguous_lane`
(detail `row_moved_not_found` / `row_ambiguous`).

## `loop` — the daily driver (NOT PORTED: the CLI refuses)

**2026-10-05: `python3 -m tools.planner loop` exits 2 without doing
anything** (`__main__.LOOP_NOT_PORTED`). Everything below describes the
pre-persona driver: it has no contact step and stops on lane E >= P
instead of the daily total. Since the I4 fix (2026-10-05) it makes **no
vendor call**: the old paid `tools.finder run --account ... --cap-usd 2`
refill and its ingest are gone (step 2). The day runs through
`context/process/workflows/daily-loop.js`. `loop.run_loop` and
`test_loop.py` stay as the starting point of a port.

    python3 -m tools.planner loop [--apply] [--max-batches 20] [--label L]
                                  [--date YYYY-MM-DD] [--fixtures DIR] [--no-report]

A day is a LOOP of 25-account batches, never one big run (Luka,
2026-09-15). One batch is five steps:

1. `plan` dry, **in process** (`run.plan`, one Attio and one sheet client
   for the whole day — the loop never shells out to itself).
2. **Find needed** (I4, 2026-10-05): the picked accounts the plan's
   `refill_accounts` names (never searched, `people_found_at` empty) are
   LISTED, never searched: the batch row's `find_needed`
   (`{record_id, name, domain}`), the report's top-level `find_needed`
   (once per account across the day) and `find_command`, and one console
   line for the operator. No child, no vendor, no re-plan; finding people
   is `python3 -m tools.finder find --accounts-file ...` plus the C2 ingest
   with `--accounts-file`, which the daily loop runs.
3. `plan` with the loop's own apply flag — this batch's `routing.json`.
4. `tools.ingest.dispatch execute <routing.json> --planner-run <plan run id>`
   (its pre-flight runs inside it).
5. KPI: P and E re-read from the sheet, and the day stops when every live
   lane has `E >= P`.

It also stops when two consecutive batches route nobody new (supply
exhausted), at `--max-batches` (default 20), or hard on any child that
exits non-zero or any child report that does not balance. Exit 1 on a hard
stop or an unbalanced ledger, 0 otherwise.

Artifacts: `tools/planner/runs/<date>-loop[-<label>].json` (the loop's own
ledgered report, one row per batch) plus
`tools/planner/runs/<date>-loop[-<label>]/batch-<n>/<step>/` holding each
in-process plan's own artifacts and run report.

**`--cohort PATH`** (Luka, 2026-09-15 evening): the accounts stage does not
pick — it takes exactly the cohort file's company record ids, in file
order (`accounts.read_cohort`, `accounts.pick_cohort`), and every other
Available account is never even arrived; a missing or unworkable id stops
`accounts:cohort_unavailable` / `accounts:not_available` so the ledger
still balances against the cohort's own size. Fill, route, research,
refill, dispatch and write-back are unchanged — with a cohort, the refill
list is simply the cohort's own under-4 accounts. `plan --cohort` records
`cohort_path` and `cohort_ids` in both `<date>-plan.json` and the run
report. `loop --cohort` runs exactly ONE batch on the cohort and stops
(a cohort is one batch by definition, never a seed for more batches); a
lane still short after that batch gets `loop:cohort_done`, not
`loop:kpi_short`/`loop:max_batches`. Refused at the CLI, like
`--accounts > 25`, when the cohort file names more than `BATCH_CAP` ids.

**`--max-push` is a `dispatch execute` flag, not a `loop.py` flag** (Luka,
2026-09-16 "Pilot plan"). `tools.planner.loop` has no `--max-push` argument
of its own; the pilot cap is passed in by the `daily-loop.js` workflow,
which appends `--max-push N` to the dispatch step only when its own
`max_push` argument is set, leaving `plan`/refill/research untouched. The
first N routable people (batch-allowlist order) reach push; the rest stop
`dispatch:pilot_cap` and are picked up by the next run. See
`tools/ingest/CLAUDE.md`'s dispatch section for the mechanics.

Gotchas that are not obvious:

- **Dry costs nothing.** The loop calls no vendor (I4); nothing in a dry
  loop writes anything. `loop:refill_failed` / `loop:ingest_failed` /
  `loop:refill_incomplete` stay in `reasons.py` but can no longer fire.
- **Dry E is `sheet + carry`; apply E is `max(sheet, baseline + carry)`.**
  A successful write-back already put the number in the sheet; adding the
  carry on top would double it.
- **A person is counted once per day, not once per batch.** A dry loop
  writes no `sweep_state`, so `pick_accounts` returns the same 25 accounts
  every batch; the loop dedupes by person record id, which is also what
  makes "routed nobody new" a true end-of-supply signal.
- **E is the SMALLER of two numbers, never the optimistic one — and
  `writeback.went_ids` is now the ONLY place that decides it** (fixed
  2026-09-16; `loop.py` used to re-derive its own cap, `_clamp_to_dispatch`,
  and that's gone). `went_ids` builds a candidate the only way either
  shape of a dispatch report allows (plan picks minus every id a stage
  explicitly stopped, minus `picks_not_in_queue`) and then GATES it hard
  against dispatch's own positive counts — `pushed`, and the `push` stage's
  own `passed` when a persisted report's `stages` are actually present —
  forcing `went` empty outright when either reads zero, and capping to the
  smaller number otherwise. `loop.py` just calls `went_ids` and trusts it;
  `by_campaign` folded to lanes is still on every batch row
  (`executed_by_lane_cross_check`) but purely as a read-only diagnostic.
- **The live `--apply --planner-run` hot path hands `went_ids` a report
  with NO `stages` key at all — this is not a bug in `went_ids`, it's the
  actual shape `dispatch.py` produces.** `Dispatcher.execute`'s `_finish`
  calls `planner_writeback(planner_run, rep, ...)` BEFORE it ever sets
  `rep['ledger']` (that assignment, and `write_report`'s own `stages` list,
  both happen AFTER). So on this shape there is never any per-stage id
  detail to subtract against — only the top-level counters. The 2026-09-16
  incident (`tools/ingest/runs/2026-09-15-cohort-go.json`: 55 leads reached
  `push`, all `push:failed`, `pushed: 0`) went over exactly this shape, so
  the OLD bare subtraction had nothing to subtract and returned every one
  of that day's 8 plan picks as "went" — E got written and 7 companies
  flipped to "In sequence" for a push that sent nothing, both reverted by
  hand. `went_ids`'s `pushed <= 0` gate (checked off the top-level counter,
  which IS present in both shapes) closes this regardless of whether
  `stages` exists. **If `dispatch.py` is ever touched to fix the ordering
  itself** (call `planner_writeback` after `rep['ledger']` is set, or hand
  it the persisted `built` dict instead of the in-progress `rep`),
  `went_ids` gets strictly MORE precise for free — it already prefers the
  `push` stage's own `passed` count the moment `stages` is present.
- **A known, pre-existing fallout of the above** (2026-09-16):
  `test_route_run.py`'s `test_writeback()` feeds a canned
  `fixtures/dispatch_report.json` (ids `person-p1`..`person-p5`) against a
  DIFFERENTLY-GENERATED plan doc from `test_plan_full_fixture_dry_batch()`
  (real ids like `a1-p08`) — the two share no ids at all. Before this fix
  that meant the bare subtraction always fell back to "credit every plan
  pick" (4 sales sends), which happened to mismatch the fixture's preset
  `E=2` and exercise `writeback:already_written`. After this fix, `went`
  is correctly capped at `dispatch_report.json`'s own `pushed: 2`, so only
  2 sales sends are credited — which now MATCHES the preset `E=2` (no
  conflict, `already_written` never fires). This is the more correct
  outcome, not a regression in `went_ids`; the test's own fixture pairing
  needs a matching update (either a dispatch report built off that plan's
  real ids, or a different preset `E`) — not made here because it lives in
  `tools/planner/test_route_run.py`, whoever next touches that file should
  close it.
- **`--planner-run` is passed, but `dispatch.planner_writeback` currently
  cannot find a callable**: `tools/planner/__init__.py` is empty, so
  `getattr(tools.planner, 'writeback')` misses and the dispatch report
  records `{"called": false, …}`. Until that is wired, an `--apply` day
  still needs `python3 -m tools.planner writeback <dispatch report> --apply`
  to put E in the sheet — the loop's carry-forward keeps the KPI honest in
  the meantime.

## The reason vocabulary

| Stage | Reasons |
|---|---|
| `demand` | `demand:no_demand` · `demand:lane_dropped` · `demand:unknown_lane` · `demand:no_day_column` |
| `accounts` | `accounts:unreachable` · `accounts:out_of_icp` · `accounts:not_in_icp` · `accounts:nobody_found` · `accounts:not_available` · `accounts:no_domain` · `accounts:over_batch` · `accounts:cohort_unavailable` · `accounts:no_routable_row` |
| `fill` | `fill:person_suppressed` · `fill:no_persona` · `fill:replied` · `fill:in_sequence` · `fill:contacted_recently` · `fill:left_company` · `fill:lookup_failed` · `fill:no_row` · `fill:linkedin_level` · `fill:linkedin_presence` · `fill:no_share` · `fill:exhausted_use_cases` · `fill:level_taken` · `fill:catch_all_cap` · `fill:account_cap` · `fill:no_row_fits` · `fill:held_planning` · `fill:over_daily_total` (this IS `FILL_PRECEDENCE`'s order, not an alphabetised list) |
| `route` | `route:no_live_row` · `route:channel_mismatch` · `route:linkedin_level` · `route:row_name_mismatch` · `route:sub_niche_excluded` · `route:no_campaign_id` · `route:exhausted_use_cases` (this IS `ROUTE_PRECEDENCE`'s order; `route:no_e_row` is a flag, `route:segment_conflict` retired) |
| `research` | `research:hook_pending` · `research:hook_rejected` |
| `writeback` | `writeback:no_day_column` · `writeback:no_lane_row` · `writeback:nothing_executed` · `writeback:already_written` · `writeback:ambiguous_lane` · `writeback:sheet_error` |
| `sweep` | `sweep:not_dispatched` · `sweep:no_company` · `sweep:already_in_sequence` · `sweep:failed` |
| `batches` | `loop:refill_failed` · `loop:ingest_failed` · `loop:plan_failed` · `loop:dispatch_failed` · `loop:unbalanced` |
| `lanes` | `loop:kpi_short` · `loop:supply_exhausted` · `loop:max_batches` · `loop:cohort_done` (detail is always `E/P`) |

Flags (never affect `balance()`): `demand:capped_by_supply` (a lane's
picks below its P) · `accounts:refill_needed` (picked, never searched) ·
`accounts:size_band_short` (picked into a short size band's slot) ·
`fill:catch_all_used` · `fill:not_in_queue` · `fill:slice_derived` ·
`fill:persona_from_title` · `fill:persona_from_level` · `fill:needs_contact` ·
`fill:fell_back` (the walk landed past the chain head; detail `head -> row`) ·
`fill:facts_pending` (no `--facts`, or no unexpired `listing_category` for
the account: the pick kept its head, whose chain needs listing facts) ·
`fill:presence_needed` (listed in presence-needed: a LinkedIn row fits,
no unexpired presence verdict) ·
`route:multi_use_case` · `route:segment_merged` · `research:already_approved` ·
`writeback:overwrote` · `loop:refill_incomplete` (a refill ran but one or
more of its targeted accounts still hadn't reached 4 distinct
benched-emailable slices afterward — the finder just didn't find enough;
never a stop).

`FILL_PRECEDENCE` and `ROUTE_PRECEDENCE` in `reasons.py` fix the order a row
can hit those two stages' reasons — first match wins, so a row lands in
exactly one bucket.

## Gotchas

- **`pick_accounts` ranks by the people bank, not by verified emails.** The
  key is `(0 if bank candidates else 1 if never searched else 2,
  -levels covered, last_send is not None, last_send or date.min, rid)`:
  an account whose banked, not-yet-contacted target people cover more
  levels wins, a never-searched account comes next (it goes to Find People
  and is listed in the refill output), oldest last-touch breaks ties.
  `AccountPick.fillable` is the number of levels covered,
  `bank_candidates` and `levels_with_candidates` say why; `pick_cohort`
  never re-ranks but records the same fields. `benched_emailable` and
  `distinct_slices` are still recorded because `loop.py` snapshots them.
- **A row's Department is a comma list** (`CampaignRow.departments`);
  blank means WILDCARD (and a five-token name like
  `podcast/L4/Owner/11-250/podcast` has no function segment to fall back
  to). The allocator compares it to the person's `role_type`
  (`Operations`, `Leasing`, `Executive / Owner`, ...); route's field path
  checks membership of the pick's function. Neither matches a name prefix.
  An L4 person is never filtered on Department at all.
- **Use case is the `copy-angle` column, and it must equal the name's last
  token** on every Live/Planning email row, because
  `tools.ingest.dispatch.use_case_token()` reads an enrollment's
  `campaign_name` and the re-entry check can only compare against that. A
  disagreement is `route:row_name_mismatch`, never a silent pick of one or
  the other.
- **`fill.tried_use_cases` ignores any enrollment whose `outcome` is
  `Never sent`** (`account_state.NEVER_SENT_OUTCOME`, matching the same
  exception `account_state.account_view` already carries). A push that
  wrote the enrollment row and then failed before the vendor accepted the
  lead must not count as "already tried this use case", the exact
  cohort-repair incident from 2026-09-15/16 (55 dead Instantly
  enrollments). Every OTHER enrollment, including `Paused`, still counts.
- **Persona groups people; the persona COLUMN is never compared.** The
  column is a human description (`Owner, CEO, COO, CFO, President`;
  `Leasing Manager`) and the name's persona segment (`C-suite`, `Head`) is
  a label. The person's persona (record, title, or level + role fallback)
  decides which group they are split in; the row's level and Department
  decide which rows the group can use.
- **Every Campaigns-tab column is found by HEADER, never by position**
  (2026-09-30, after Luka inserted `Status` at column B and every column
  from B to J shifted right). `sheet.campaign_columns` matches the header
  row case-insensitively, trimmed, with spaces/underscores/hyphens read as
  equal, against `sheet.CAMPAIGN_HEADERS` plus the provider's id header;
  a required header that is missing or repeated raises `SheetError`
  naming it. So the next human column move either keeps working or stops
  the run loudly — it can never silently route off the wrong column.
  Required headers (2026-10-04): name, Status, Approach, copy-angle,
  Department, niche, sub-niche, target_level, persona, Employee_range,
  required vars, channel, LinkedIn id, plus the provider's id column.
  `Offer` and `seat` are not read. `CAMPAIGNS_RANGE` is `Campaigns!A1:Z500`
  (54 rows x 17 columns today).
- **The campaign-id column is provider-selected.** `sheet.read_campaigns`
  reads `Instantly id` under `SENDING_PROVIDER=instantly` and `Smartlead
  id` under `smartlead` (`sheet.EMAIL_ID_HEADERS`); `provider=None` (the
  default) resolves from `SENDING_PROVIDER` in the environment, same as
  every other caller in this repo, and an unknown provider raises
  `SheetError`. `Instantly id` is frozen and never written on the
  Smartlead path, so old Instantly ids stay readable there for history; a
  row whose id cell is blank or absent yields an empty `campaign_id`,
  never a crash (route stops it `route:no_campaign_id`). **A LinkedIn row
  is the one exception**: its id ALWAYS comes from `LinkedIn id` (the
  LinkedIn engine's campaign ids since 2026-09-24), regardless of
  `SENDING_PROVIDER`, which selects the EMAIL provider only.
- **The sheet read is ragged — never index blind.** The Google Sheets API
  truncates trailing empty cells, so a Campaigns row can arrive with only
  its first dozen cells (no `LinkedIn id`, no `seat`) and a demand row can
  be shorter than the header. Every column read in `sheet.py` is
  bounds-checked.
- **The bench-age clock is the `active_from` on the person's
  `email_verification` value entry** (`models.active_from`), because Attio
  has no dedicated verification-date attribute — every value entry on every
  attribute carries `active_from`, verified live 2026-09-15, and this is
  the only field that means "when was this decided."
- **`write_report(label='plan')` would collide with `<date>-plan.json`.**
  The ledger report for the `plan` command uses the default label
  `planner` (`<date>-planner.json`), keeping the run report and the plan
  doc as two separate files with two separate names.
- **Only a row with Status `Live` routes** (Luka, 2026-09-30 — the
  `Status` column replaced the old TRUE/FALSE `live` column). The cell is
  normalised by `models.parse_status`: trimmed and case-insensitive,
  `live` -> Live, anything starting `archiv`/`archiev` -> Archived (the
  tab literally says `Archieved`), `planning`, blank or anything else ->
  Planning. Planning and Archived never route. `CampaignRow.status` holds
  the normalised value, `status_raw` the cell as typed (so a report can
  show an unrecognised value), and `CampaignRow.live` is derived from
  `status` — every existing `row.live` caller kept working. **As of
  2026-10-04 no row is Live**: the 10 new email rows (now sheet rows 2-11)
  are Planning with blank `Smartlead id`s, and all 35 old email rows and 8
  LinkedIn rows are Archived, so nothing routes until someone flips a row
  to `Live` (and its id is filled). Don't "fix" that by loosening the
  filter; fix the tab.
- **The planner writes `routing.json` but does NOT put anyone in the
  Campaign queue.** `tools.ingest.dispatch.execute` pushes whoever is
  already in the queue, using the routed segment `routing.json` hands it —
  the planner and the queue are two separate inputs to `execute`, not one
  pipeline. Open issue for whoever wires the CLI: decide how a planner pick
  reaches the queue before `execute` is expected to push it. Since
  2026-09-15 dispatch at least reports the gap: an allowlisted pick missing
  from the queue lands in the dispatch report's `picks_not_in_queue`.
- **`sub_niche` is two taxonomies in one Attio multiselect, not one flat
  set** (`route._sub_niche_applies`, fixed 2026-09-15). Values split into
  OPERATOR MODEL (`Third-party PM`, `Owner-operator`) and ASSET CLASS
  (`Residential - Multifamily`, `Residential - Single Family`, `Commercial
  / Retail`, `Short-Term Rental`, `HOA / Community Association`, `Student
  Housing`, plus `PM - General` — the old classifier's catch-all meaning
  "asset class never set"). The Campaigns tab mixes both freely in one cell
  and spells the asset class shorter (`Multifamily`, not `Residential -
  Multifamily`). A flat set intersection excluded an account whenever its
  only value sat in a taxonomy the row never mentioned, or used the
  longer Attio spelling — the first live dry plan
  (`2026-09-15-pick-order-dry`) stopped 44 of 81 picks
  `route:sub_niche_excluded`. The fix: for each taxonomy the ROW actually
  constrains, the account must share a value in that taxonomy OR have no
  known value there at all (unknown never excludes, in either direction;
  `PM - General` counts as unknown asset class); a taxonomy the row never
  mentions never constrains. Re-run same-day on the identical 81 picks
  (`2026-09-15-subniche-dry`): `route:sub_niche_excluded` fell from 44 to
  14, a strict subset of the original 44 — 15 were `PM - General` only, 7
  were `Residential - Multifamily` only, 8 more carried a mix that included
  one of those two, and the remaining 14 are genuine `Commercial / Retail`
  accounts against rows that list only `Multifamily` (a real, intended
  exclusion). The stop's `detail` now carries `sub_niche_failed=<tokens>`
  alongside the slice key, so an operator can read which taxonomy and
  which values actually mismatched.
- **`routing.json` carries the batch allowlist** (`route.with_people`,
  2026-09-15): one reserved top-level `"people"` key holding the sorted
  record ids of `plan.json`'s ROUTED `picks` (2026-10-05: a pick stopped at
  route is left off, or it would ride a segment another pick routed) —
  built from the SAME list, so the plan and the allowlist cannot disagree.
  `writeback.went_ids` never credits a pick whose `campaign_ids` is `[]`. It is what makes "batches of 25
  accounts, no more" true at dispatch: routing is by SEGMENT but dispatch's
  population is the whole Campaign queue, so before this a 25-account batch
  routed 791 people who merely shared a segment key with a pick. Everyone
  outside it stops `dispatch:not_in_batch`. Never hand-edit the key out of
  a routing.json to "get more sends" — that is the defect, not a lever.
