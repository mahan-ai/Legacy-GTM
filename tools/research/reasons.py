"""
The closed reason vocabulary for tools/research (context/process/e2e-tests.md,
"the law"). Mirrors tools/ingest/reasons.py's shape exactly.

Data only. A new way to drop a row means adding the code here first; an
unknown code raises LedgerError, not a silent bucket. `ledger.py` (imported
from tools/ingest, never copied) is the enforcement; this module is the list
it enforces.
"""
from __future__ import annotations

from ..ingest.ledger import Ledger

RESEARCH_STAGES = ('intake', 'discover', 'identify', 'tier', 'write', 'judge', 'stamp',
                   # Account-level listing research (listings.py, spec
                   # context/process/16-research-driven-allocation.md R5). Its
                   # own runs, never part of the seven-station hook pipeline;
                   # listed here so one vocabulary covers every research stage.
                   'listings',
                   # The sales-opener step (openers.py): one opener per sales
                   # pick from the listing facts. Its own runs too.
                   'openers')

# Per-stage closed set of reasons a `stop()` may cite. `tier` never stops a
# row (it only moves lanes, decisions.md "mentorship: equal split with
# podcast") but keeps its key so every research stage is addressable the
# same way.
REASONS: dict[str, frozenset[str]] = {
    'intake': frozenset({
        'intake:hook_approved',
        'intake:other_lane',
        'intake:not_target_level',
        'intake:duplicate',
        'intake:no_name',
        'intake:no_company',
    }),
    'discover': frozenset({
        'discover:empty_pack',
        'discover:api_error',
        'discover:budget_exhausted',
        'discover:no_query',
        'discover:credits_exhausted',
    }),
    'identify': frozenset({
        'identify:no_match',
        'identify:collision',
        'identify:unparseable_response',
        'identify:not_in_response',
    }),
    'tier': frozenset(),
    'write': frozenset({
        'write:no_angle',
        'write:refused',
        'write:unparseable_response',
        'write:not_in_response',
    }),
    'judge': frozenset({
        'judge:rewrite_failed',
        'judge:unparseable_response',
        'judge:not_in_response',
        'judge:hold',               # verdict hold: the person must get no email (reason in detail)
    }),
    'stamp': frozenset({
        'stamp:no_person_record',
        'stamp:hook_missing',
        'stamp:write_failed',
        # openers stamp only: a LinkedIn pick's outreach_hook is its LinkedIn
        # message (hook pipeline), never a sales opener (2026-10-12).
        'stamp:not_email',
    }),
    # One row = one account. Passed = the account got a listing_category fact
    # (with_days, no_days and none are all passes).
    'listings': frozenset({
        'listings:not_needed',    # facts-needed row asks for no listing fact; never prompted
        'listings:bad_input',     # accounts-file row with no account id, or neither domain nor name
        'listings:duplicate',     # same account id twice in the accounts file (first one kept)
        'listings:no_response',   # account missing from every response file
        'listings:bad_shape',     # response unparseable, or the account object breaks the schema
    }),
    # One row = one person. Passed = an opener that cleared every check.
    'openers': frozenset({
        'openers:bad_input',        # people row with no record_id or no account_id
        'openers:duplicate',        # same record_id twice in the people file (first one kept)
        'openers:held',             # plan pick with hold true (queued true is the normal case)
        'openers:held_by_writer',   # response row carries "hold": "<reason>": never stamped
        'openers:not_sales',        # pick in another lane: never overwrite a podcast/mentorship hook
        'openers:not_email',        # LinkedIn pick: its copy uses only outreach_hook (the hook pipeline's)
        'openers:no_email',         # email pick with no address that still needs a contact lookup
        'openers:no_listing',       # no live listing_category with_days/no_days: route to content
        'openers:no_response',      # person missing from every response file
        'openers:bad_shape',        # response unparseable, conflicting, or the row breaks the schema
        'openers:em_dash',          # contains an em or en dash
        'openers:too_long',         # more than 2 sentences or 45 words
        'openers:missing_listing',  # the listing name is not in the opener
        'openers:invented_number',  # a digit run not found in that account's facts
        'openers:discovery_verb',   # human-copy's banned discovery verbs
        'openers:question',         # a question mark: the body asks the one question
        'openers:level_detail',     # L2/L1 opener says how long or a count (light fact only)
    }),
}

# Informational markers. A flag never affects balance() and a row may carry
# several. Every stage key from REASONS is present here too, even when empty.
FLAGS: dict[str, frozenset[str]] = {
    'intake': frozenset({'intake:no_city', 'intake:no_record'}),
    'discover': frozenset({'discover:partial_shapes'}),
    'identify': frozenset({'identify:stale_title', 'identify:no_artifact'}),
    'tier': frozenset({'tier:moved_to_mentorship'}),
    'write': frozenset(),
    'judge': frozenset({
        'judge:em_dash',
        'judge:company_named',
        'judge:capitalised_opener',
        'judge:too_long',
        'judge:banned_tell',
        'judge:discovery_verb',
        'judge:duplicate_opener',
        'judge:no_invite',
        # mentorship-tier hook names the podcast — the invite belongs to the
        # wrong lane (a podcast ask on an advisor/mentorship row). Distinct
        # from judge:no_invite (no ask at all): this one DID ask, just for
        # the wrong thing.
        'judge:wrong_lane_invite',
        # sales tier (LinkedIn sales picks, 2026-10-09): the hook asks
        # something (the message after it carries the one ask), or it
        # pitches (AI, tours, the offer).
        'judge:sales_ask',
        'judge:sales_pitch',
        'judge:model_reject',
        'judge:rewritten',
        'judge:dropped_to_mentorship',
    }),
    'stamp': frozenset({'stamp:dry_run'}),
    # Downgrades: the account still passes, on a lower category.
    'listings': frozenset({
        'listings:unsupported_days',  # with_days without an explicit 30+ days signal + source_url -> no_days
        'listings:too_old',           # listing up 70+ days (may be abandoned) -> none, whatever was claimed
        'listings:unattributed',      # listing not tied to the firm -> no_days (none without a name)
        'listings:not_live',          # listing no longer on the firm's feed -> none
        'listings:live_unknown',      # undated address listing not confirmed on the feed today -> none
        'listings:not_residential',   # residential not true (commercial, or not answered) -> none
        'listings:no_name',           # with_days/no_days but no listing name -> none
        'listings:no_source',         # listing name with no source URL at all -> none
        'listings:days_recomputed',   # model's days disagreed with today - listed_date; the date won
    }),
    'openers': frozenset({
        'openers:same_shape',  # first 3 words identical to another opener in the batch
        'openers:no_copy',     # --copy given but no body for this person's use case / campaign
    }),
}


def ledger() -> Ledger:
    """The only constructor any module in tools/research uses."""
    return Ledger('research', REASONS, FLAGS)
