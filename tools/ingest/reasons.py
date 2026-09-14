"""
The closed reason vocabulary for every station in tools/ingest and
tools/dispatch (context/process/e2e-tests.md, "the law").

Data only, no logic beyond two small helpers. A new way to drop a row means
adding the code here first; an unknown code is a LedgerError, not a silent
bucket. `ledger.py` is the enforcement; this module is the list it enforces.
"""

INGEST_STAGES = ('clean', 'match', 'enrich', 'screen', 'write', 'queue')
DISPATCH_STAGES = ('dispatch', 'route', 'preflight', 'push')

# Per-stage closed set of reasons a `stop()` may cite. `match` and `enrich`
# never stop a row today (they suppress or flag, never deny) but keep their
# key so every ingest stage is addressable the same way.
REASONS: dict[str, frozenset[str]] = {
    'clean': frozenset({
        'clean:email_malformed',
        'clean:role_account',
        'clean:linkedin_not_profile',
        'clean:no_identifiers',
        'clean:missing_name',
        'clean:in_batch_duplicate',
        'clean:over_limit',
    }),
    'match': frozenset(),
    'enrich': frozenset(),
    'screen': frozenset({
        'screen:do_not_contact',
        'screen:contact_status',
        'screen:no_channel',
        'screen:cooling_off',
        'screen:running_campaign',
        'screen:in_play',
        'screen:open_deal',
        'gate:niche',
        'gate:size',
        # The account-level state machine (account_state.py), appended last
        # in screen.py so no existing suppression code moves — see
        # SCREEN_ACCOUNT_PRECEDENCE below for the order a row can hit them.
        'screen:account_blocked',
        'screen:account_engaged',
        'screen:account_in_sequence',
        'screen:account_cooling',
        'screen:account_exhausted',
        'screen:slice_active',
        'screen:account_cap',
    }),
    'write': frozenset({
        'write:company_only',
        'write:no_company_key',
        'write:conflicting_identity',
        'write:failed',
    }),
    'queue': frozenset({
        'queue:already_present',
        'queue:no_person_record',
        'queue:failed',
        # A person written and enriched but held for the sweep pool rather
        # than sent — see write.bench_decision and queue.add_outcome.
        'queue:bench_no_verified_email',
    }),
    'dispatch': frozenset({
        'dispatch:ghost_entry',
        'dispatch:waiting_for_heyreach',
        'dispatch:no_channel',
    }),
    'route': frozenset({
        'route:unrouted_segment',
        'route:campaign_failed_preflight',
    }),
    'preflight': frozenset({
        'preflight:email',
        'preflight:first_name',
        'preflight:in_instantly',
        'preflight:icp',
        'preflight:hook',
        'preflight:one_per_company',
    }),
    'push': frozenset({
        'push:exhausted_use_cases',
        'push:missing_variable',
        'push:already_enrolled',
        'push:failed',
    }),
}

# Informational markers. A flag never affects balance() and a row may carry
# several. Every stage key from REASONS is present here too, even when empty.
FLAGS: dict[str, frozenset[str]] = {
    'clean': frozenset(),
    'match': frozenset({'match:needs_review'}),
    'enrich': frozenset({
        'enrich:unclassified_title',
        'enrich:slice_no_function',
        'enrich:slice_no_level',
        # Replaced `enrich:slice_approach_pending` (2026-09-15): that code
        # meant "L4, approach unset" specifically; approach is now required
        # at every level (enrich.slice_for_row mirrors schema.slice_for), so
        # the two real ways it can be missing get their own codes instead.
        'enrich:slice_no_outreach_track',
        'enrich:slice_unmapped_outreach_track',
    }),
    'screen': frozenset({
        'gate:new_company',
        'gate:niche_unknown',
        'gate:size_unknown',
        'gate:target_level_unknown',
    }),
    'write': frozenset(),
    'queue': frozenset(),
    'dispatch': frozenset(),
    'route': frozenset(),
    'preflight': frozenset({'preflight:icp_flag'}),
    'push': frozenset(),
}

# The order preflight.judge_lead appends codes. A lead failing several checks
# at once stops under the FIRST matching code so it lands in exactly one
# bucket; the rest of the story goes in `detail`, not in a second stop.
PREFLIGHT_PRECEDENCE = (
    'email', 'first_name', 'in_instantly', 'icp', 'hook', 'one_per_company',
)

# account_state.AccountView.state -> the screen:* code screen.py stops a
# person with when that account isn't Available. Lives here, not in
# account_state.py, so account_state stays importable by tools/planner
# without pulling in the ingest vocabulary — account_state is data-only
# about the account; the reason vocabulary is ingest's alone.
ACCOUNT_STATE_TO_CODE = {
    'Blocked': 'screen:account_blocked',
    'Engaged': 'screen:account_engaged',
    'In sequence': 'screen:account_in_sequence',
    'Cooling': 'screen:account_cooling',
    'Exhausted': 'screen:account_exhausted',
}

# The order a row can land in exactly one of the new account-level screen
# buckets: a non-Available account state first, then the same-slice-active
# rule, then the 4-per-account cap. screen.py's elif chain walks this same
# order so a row can never be double-counted across two of these codes.
SCREEN_ACCOUNT_PRECEDENCE = (
    'screen:account_blocked', 'screen:account_engaged', 'screen:account_in_sequence',
    'screen:account_cooling', 'screen:account_exhausted', 'screen:slice_active',
    'screen:account_cap',
)
