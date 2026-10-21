"""
The closed reason vocabulary for every node in tools/planner
(context/process/e2e-tests.md, "the law").

Data only, no logic beyond the two precedence tuples. A new way to drop a
row means adding the code here first; an unknown code is a `LedgerError`
from `tools.ingest.ledger`, not a silent bucket. This module is the list
that ledger enforces, the same split `tools/ingest/reasons.py` and
`tools/finder/reasons.py` use.

**2026-09-16, LinkedIn (WPL2).** Three codes added:
`fill:no_linkedin_url`, `fill:channel_busy` (stage `fill`), and
`route:channel_mismatch` (stage `route`). `FILL_PRECEDENCE` also MOVED
`fill:no_slice`/`fill:lane_mismatch` ahead of `fill:no_email`/
`fill:not_verified`: with two channels, the lane (and therefore the
channel a reachability check even applies to) has to be chosen before "is
this person reachable" can be asked at all — reachability now means two
different things depending on which channel the lane resolved to, so it
cannot run first anymore. A no-email-and-no-slice person who used to stop
`fill:no_email` now stops `fill:no_slice` instead; this is an intentional
reclassification, not a loosened precedence — every existing test
asserting the old bucket was updated to the new one, none were weakened.

**2026-09-17 fix, `fill:no_route`.** `fill.choose_slice`'s "nothing
survives" fallback used to default silently to `('<lane>', 'Email')`
whenever candidates existed at all, trusting the row to stop honestly
downstream. That trust was misplaced whenever the Email lane still had
budget but no Email row was live (today's exact state): `LaneBudget.take`
would actually succeed, spending real demand and an account-cap slot on a
pick that could only ever die at `route:no_live_row` /
`route:channel_mismatch`. `fill:no_route` fires instead, immediately,
before budget or a slot is ever touched (`models.NO_ROUTE`, both retired
2026-10-05, below).

**2026-10-04, `route:row_name_mismatch`.** The Campaigns tab's `Approach`
and `copy-angle` columns are the source of truth for a row's lane and use
case, but dispatch's re-touch memory (`dispatch.use_case_token`, the
name's last token) and the copy doc still join on the campaign NAME. A
Live/Planning email row whose `Approach` differs from the name's first
token, or whose `copy-angle` differs from its last, would route people
under one use case while dispatch records another — so such a row routes
nobody, and a pick whose only matching rows are like that stops here,
with the row(s) named in the detail. Precedence: right after
`route:channel_mismatch` (it is a defect of the matched row itself, before
any account fact like sub-niche is asked).

**2026-10-05, Share % allocation (15-process-upgrade-build.md C6).** Fill
no longer chooses a lane per person; it takes banked people per persona and
splits them over the Live + Planning campaign rows by `Share %`. The old
slice/lane/channel/email codes are gone (`fill:no_email`, `not_verified`,
`no_slice`, `lane_mismatch`, `no_route`, `slice_taken`, `bench_stale`,
`no_lane_demand`, `no_linkedin_url`, `channel_busy`). Why each new code exists:

- `fill:no_persona`: persona groups people; no persona, no group, no row.
- `fill:replied` / `fill:in_sequence` / `fill:contacted_recently`: the
  90-day re-contact rule and "never two sequences at once".
- `fill:lookup_failed`: contact data only for picks, and a lookup that
  failed inside 30 days is not paid for again.
- `fill:no_row` / `fill:no_share`: the persona has no Live/Planning row at
  its level and department, or every such row's share is blank or 0.
- `fill:exhausted_use_cases`: every eligible row's copy-angle already reached
  this person.
- `fill:level_taken`: one person per level per account (the Rules tab).
- `fill:held_planning`: allotted to a Planning row, so held in the bank.
- `fill:over_daily_total`: trimmed to the channel's remaining daily total.

Flags: `fill:persona_from_title` / `fill:persona_from_level` say how a
blank persona was derived; `fill:needs_contact` marks a pick with no
sendable email yet. `accounts:refill_needed` now means the picked account
was never searched (`people_found_at` empty).

**2026-10-05, research-driven allocation (16-research-driven-allocation.md
R3).** Share % allots a person to a chain head; the walk then takes the
first row of the head's `Fallback` chain the person may take whose listing
facts are present and unexpired:

- `fill:no_row_fits` (stop, the contract's `alloc:no_row_fits`): no row in
  the chain fits (every row's copy-angle received, or a fact missing on
  each). After the caps (the person held a level slot) and before
  `fill:held_planning` (the Planning hold applies to the row the walk
  lands on).
- `fill:fell_back` (flag): the walk landed past the head; detail
  `head -> row`.
- `fill:facts_pending` (flag): a plan without `--facts` does not walk; the
  pick keeps its head, whose chain needs listing facts the research step
  has not supplied yet. With `--facts`, the same for an account the files
  give no unexpired `listing_category` (not researched, research failed,
  or expired: unknown, never "no listing"); dispatch then holds the pick
  `push:missing_variable` until the facts land.

**2026-10-08, email and LinkedIn in parallel (Luka).** Each day the
planner splits picks between the channels by the month tab's daily totals:
LinkedIn takes the batch's LinkedIn-capable people first, up to the
`LinkedIn total` remaining, and everyone else goes to the email rows. One
person per level per account still holds across both channels. Why each
new code exists:

- `fill:left_company` (stop): the presence read found the person's current
  job at another company; neither channel reaches them at this account.
  After the contact-history screens, before `fill:lookup_failed`.
- `fill:linkedin_level` (stop): the person is L2/L1 and the only rows the
  tab would give them are LinkedIn rows. LinkedIn takes L4 and L3 only,
  whatever a row's `target_level` says (Luka: "no l2 or l1").
- `fill:linkedin_presence` (stop): the person's only rows are LinkedIn
  rows and their presence verdict is not `strong` (none yet, or weak).
- `route:linkedin_level` (stop): a pick on a LinkedIn row below L3 never
  routes, the same guard at the last gate before dispatch (a hand-built
  pick, an old plan). After `route:channel_mismatch`.
- `fill:presence_needed` (flag): a LinkedIn-capable person with no
  unexpired presence verdict, listed in `<date>-<label>-presence-needed.json`
  for `python3 -m tools.finder presence`.

`fill:lookup_failed` now applies to email only: a person whose email
lookup failed may still go to LinkedIn, and stops `fill:lookup_failed`
only when LinkedIn does not take them.
"""

PLANNER_STAGES = ('demand', 'accounts', 'fill', 'route', 'research', 'writeback', 'sweep',
                  'batches', 'lanes')

REASONS = {
    'demand': frozenset({
        'demand:no_demand', 'demand:lane_dropped',
        'demand:unknown_lane', 'demand:no_day_column',
    }),
    'accounts': frozenset({
        'accounts:not_available', 'accounts:no_domain',
        'accounts:over_batch',
        # `--cohort PATH` (Luka, 2026-09-15): a cohort id `pick_cohort`
        # cannot even find in Attio — never used for a found-but-unusable
        # account, which still reads `accounts:not_available` exactly like
        # `pick_accounts` (same account-state machine, same detail).
        'accounts:cohort_unavailable',
        # An account whose sub-niche values can route to no LIVE
        # Campaigns-tab row at all (`route._sub_niche_applies` checked
        # against every live row) would only ever reach
        # `route:sub_niche_excluded` downstream, after it has already spent
        # one of this batch's slots for zero output. Node 2 refuses it
        # before it can occupy a slot (`accounts._has_routable_row`,
        # 2026-09-15).
        'accounts:no_routable_row',
        # The people search found nobody at this account (`companies.
        # people_found` = 0, written by the ingest stamp). Luka, 2026-10-05:
        # never spend time on it again until someone clears the mark.
        'accounts:nobody_found',
        # Binned: the account's identity could not be confirmed (or the TAM
        # classifier could not reach it), `companies.icp_status` =
        # Unreachable. Luka, 2026-10-05: "just bin them ... so we dont run
        # the account again."
        'accounts:unreachable',
        # `companies.icp_status` starts with "Out" (Out - Commercial, Out -
        # HOA, Out - Not PM, ...): not a target account (2026-10-06).
        'accounts:out_of_icp',
        # `companies.icp_status` is not exactly "In ICP" (blank,
        # Unclassified, Borderline): never selected for a batch (Luka,
        # 2026-10-06: "it must be in-icp only").
        'accounts:not_in_icp',
        # No size band (`accounts.size_band`, Luka 2026-10-21): an In ICP
        # account a vendor range calls 251-1K or above, or an unverified
        # (blank icp_status) account not sized 11-50 or 51-250.
        'accounts:out_of_size',
    }),
    'fill': frozenset(),  # set from FILL_PRECEDENCE below, the one ordered list
    'route': frozenset({
        'route:no_live_row', 'route:sub_niche_excluded',
        'route:no_campaign_id', 'route:exhausted_use_cases',
        'route:channel_mismatch', 'route:row_name_mismatch', 'route:linkedin_level',
        # `route:segment_conflict` and `route:no_e_row` were stops until the
        # 2026-10-05 integration pass: dispatch now takes each pick's one
        # campaign from routing.json's `person_campaign` map, and a lane with
        # no month-tab row is a FLAG (demand is the channel's daily total;
        # write-back stops `writeback:no_lane_row` for that lane's E).
    }),
    'research': frozenset({
        'research:hook_pending', 'research:hook_rejected',
    }),
    'writeback': frozenset({
        'writeback:no_day_column', 'writeback:no_lane_row',
        'writeback:nothing_executed', 'writeback:already_written',
        'writeback:ambiguous_lane', 'writeback:sheet_error',
        # 2026-10-15: the month tab's E cells are SUMIFS formulas over the
        # Batches tab (batch_log.py); a value written there would replace one.
        'writeback:e_is_formula',
    }),
    'sweep': frozenset({
        'sweep:not_dispatched', 'sweep:no_company',
        'sweep:already_in_sequence', 'sweep:failed',
    }),
    # The daily driver (`loop.py`) is itself a ledgered tool: one row per
    # batch, one row per live lane. A batch dies at exactly one of its four
    # steps — refill, ingest, plan, dispatch — plus the catch-all a child
    # report that does not balance gets, because an unbalanced child is a
    # leak, not a failed step (context/process/e2e-tests.md, "the law").
    'batches': frozenset({
        'loop:refill_failed', 'loop:ingest_failed', 'loop:plan_failed',
        'loop:dispatch_failed', 'loop:unbalanced',
    }),
    # A live lane that ends the day short says WHY the loop stopped feeding
    # it: it simply ran out of day (`loop:kpi_short`), it ran out of people
    # (`loop:supply_exhausted`), or it hit the batch ceiling
    # (`loop:max_batches`). Detail is always "E/P".
    'lanes': frozenset({
        'loop:kpi_short', 'loop:supply_exhausted', 'loop:max_batches',
        # `loop --cohort` (Luka, 2026-09-15): a cohort is one batch by
        # definition, so a lane that ends the day short after that single
        # batch says WHY in cohort terms, not `loop:max_batches` (there was
        # never a batch ceiling in play) or `loop:kpi_short` (the loop
        # never kept going to try to close the gap).
        'loop:cohort_done',
    }),
}

FLAGS = {
    'demand': frozenset({'demand:capped_by_supply'}),
    # The picked account was never searched (`people_found_at` empty, C3).
    # `accounts:size_band_short` (Luka, 2026-10-08: each batch is half
    # 51-250, half 11-50): a band had fewer eligible accounts than its
    # target, so this account took one of its slots; detail names the band.
    'accounts': frozenset({'accounts:refill_needed', 'accounts:size_band_short'}),
    # `fill:not_in_queue` lives here, not under `accounts`, because
    # `accounts.flag_unqueued` is called with the person PICKS `fill.fill`
    # already arrived and passed (`run.py`'s `picks`, node 4's output) — the
    # `accounts` stage only ever arrives COMPANY ids (`accounts.pick_
    # accounts`'s `stage.arrive(companies)`), so a person id flagged there
    # raises `LedgerError: ... flagged but never arrived`. See `accounts.
    # flag_unqueued`'s docstring.
    'fill': frozenset({'fill:catch_all_used', 'fill:not_in_queue', 'fill:slice_derived',
                       'fill:persona_from_title', 'fill:persona_from_level',
                       'fill:needs_contact', 'fill:fell_back', 'fill:facts_pending',
                       'fill:presence_needed'}),
    # `route:no_e_row`: the pick routes, but its lane has no row on the
    # month tab, so write-back cannot record its E (`writeback:no_lane_row`).
    'route': frozenset({'route:multi_use_case', 'route:segment_merged', 'route:no_e_row'}),
    'research': frozenset({'research:already_approved'}),
    'writeback': frozenset({'writeback:overwrote'}),
    'sweep': frozenset(),
    # A refill that ran but left one or more of its TARGETED accounts still
    # under 4 distinct benched-emailable slices after the finder ran (the
    # vendor simply didn't find enough for that account) — informational
    # only, never a stop: the batch's before/after counts already carry the
    # real numbers, this flag is what makes "didn't reach 4" greppable
    # across a day of batches (decisions.md, 2026-09-15 outcome target).
    'batches': frozenset({'loop:refill_incomplete'}),
    'lanes': frozenset(),
}

FILL_PRECEDENCE = (
    'fill:person_suppressed', 'fill:no_persona', 'fill:replied', 'fill:in_sequence',
    'fill:contacted_recently', 'fill:left_company', 'fill:lookup_failed', 'fill:no_row',
    'fill:linkedin_level', 'fill:linkedin_presence', 'fill:no_share',
    'fill:exhausted_use_cases', 'fill:level_taken', 'fill:catch_all_cap', 'fill:account_cap',
    'fill:no_row_fits', 'fill:held_planning', 'fill:over_daily_total',
)
REASONS['fill'] = frozenset(FILL_PRECEDENCE)
ROUTE_PRECEDENCE = (
    'route:no_live_row', 'route:channel_mismatch', 'route:linkedin_level',
    'route:row_name_mismatch',
    'route:sub_niche_excluded', 'route:no_campaign_id',
    'route:exhausted_use_cases',
)
