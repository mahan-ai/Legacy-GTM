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
before budget or a slot is ever touched — see `models.NO_ROUTE`'s
docstring.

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
    }),
    'fill': frozenset({
        'fill:person_suppressed', 'fill:no_email', 'fill:not_verified',
        'fill:no_slice', 'fill:lane_mismatch', 'fill:slice_taken',
        'fill:account_cap', 'fill:catch_all_cap', 'fill:bench_stale',
        'fill:no_lane_demand', 'fill:no_linkedin_url', 'fill:channel_busy',
        'fill:no_route',
    }),
    'route': frozenset({
        'route:no_live_row', 'route:sub_niche_excluded',
        'route:no_campaign_id', 'route:exhausted_use_cases',
        'route:channel_mismatch', 'route:row_name_mismatch',
    }),
    'research': frozenset({
        'research:hook_pending', 'research:hook_rejected',
    }),
    'writeback': frozenset({
        'writeback:no_day_column', 'writeback:no_lane_row',
        'writeback:nothing_executed', 'writeback:already_written',
        'writeback:ambiguous_lane', 'writeback:sheet_error',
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
    'accounts': frozenset({'accounts:refill_needed'}),
    # `fill:not_in_queue` lives here, not under `accounts`, because
    # `accounts.flag_unqueued` is called with the person PICKS `fill.fill`
    # already arrived and passed (`run.py`'s `picks`, node 4's output) — the
    # `accounts` stage only ever arrives COMPANY ids (`accounts.pick_
    # accounts`'s `stage.arrive(companies)`), so a person id flagged there
    # raises `LedgerError: ... flagged but never arrived`. See `accounts.
    # flag_unqueued`'s docstring.
    'fill': frozenset({'fill:catch_all_used', 'fill:not_in_queue', 'fill:slice_derived'}),
    'route': frozenset({'route:multi_use_case', 'route:segment_merged'}),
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
    'fill:person_suppressed', 'fill:no_slice', 'fill:lane_mismatch',
    'fill:no_route', 'fill:no_email', 'fill:not_verified',
    'fill:no_linkedin_url', 'fill:channel_busy', 'fill:slice_taken',
    'fill:account_cap', 'fill:catch_all_cap', 'fill:bench_stale',
    'fill:no_lane_demand',
)
ROUTE_PRECEDENCE = (
    'route:no_live_row', 'route:channel_mismatch', 'route:row_name_mismatch',
    'route:sub_niche_excluded', 'route:no_campaign_id',
    'route:exhausted_use_cases',
)
