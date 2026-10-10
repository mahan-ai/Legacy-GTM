# Planner build history — dated narrative, live-evidence proof runs, and incident numbers

Covers the planner's dated build narrative: the original intro and its
Instantly->Smartlead correction, every read-only "Live evidence" /
dry-run proof-number block, and the sub_niche 44->14 incident numbers.
Moved verbatim from `tools/planner/CLAUDE.md` on 2026-10-10; the rules an
agent needs every turn stay in that file.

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
