"""
The closed reason vocabulary for every node in tools/planner
(context/process/e2e-tests.md, "the law").

Data only, no logic beyond the two precedence tuples. A new way to drop a
row means adding the code here first; an unknown code is a `LedgerError`
from `tools.ingest.ledger`, not a silent bucket. This module is the list
that ledger enforces, the same split `tools/ingest/reasons.py` and
`tools/finder/reasons.py` use.
"""

PLANNER_STAGES = ('demand', 'accounts', 'fill', 'route', 'research', 'writeback', 'sweep')

REASONS = {
    'demand': frozenset({
        'demand:no_demand', 'demand:lane_dropped',
        'demand:unknown_lane', 'demand:no_day_column',
    }),
    'accounts': frozenset({
        'accounts:not_available', 'accounts:no_domain',
        'accounts:over_batch',
    }),
    'fill': frozenset({
        'fill:person_suppressed', 'fill:no_email', 'fill:not_verified',
        'fill:no_slice', 'fill:lane_mismatch', 'fill:slice_taken',
        'fill:account_cap', 'fill:catch_all_cap', 'fill:bench_stale',
        'fill:no_lane_demand',
    }),
    'route': frozenset({
        'route:no_live_row', 'route:sub_niche_excluded',
        'route:no_campaign_id', 'route:exhausted_use_cases',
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
}

FILL_PRECEDENCE = (
    'fill:person_suppressed', 'fill:no_email', 'fill:not_verified',
    'fill:no_slice', 'fill:lane_mismatch', 'fill:slice_taken',
    'fill:account_cap', 'fill:catch_all_cap', 'fill:bench_stale',
    'fill:no_lane_demand',
)
ROUTE_PRECEDENCE = (
    'route:no_live_row', 'route:sub_niche_excluded',
    'route:no_campaign_id', 'route:exhausted_use_cases',
)
