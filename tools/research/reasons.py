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
                   'openers',
                   # Sales hook x magnet (2026-10-26): the email 1 writer
                   # (email1.py), its verifier (email1_verify.py) and the
                   # hiring-signal research (hiring.py). Their own runs.
                   'email1', 'verify1', 'hiring')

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
    # One row = one sales magnet pick (email1.py). Passed = an email the
    # writer wrote within the near-verbatim rule; its content-rule findings
    # ride along as the verifier's required fixes (flags), the judge.py pattern.
    'email1': frozenset({
        'email1:bad_input',         # no record_id/account_id/level, no --batch, empty campaign_ids,
                                    # --facts outside the plan's facts_paths, config or company unreadable
        'email1:duplicate',         # same record_id twice in the plan (first one kept)
        'email1:not_email',         # not an Email pick
        'email1:no_email',          # no address yet, still needs a contact lookup
        'email1:no_pair_fits',      # no Live hook x magnet fits (or a canary pin outside the fit)
        'email1:config_copy',       # the pair's subject or magnet line cannot be filled for this person
        'email1:not_in_response',   # the response's people list is shorter or longer than its prompt
        'email1:no_response',       # person missing from every response file
        'email1:bad_shape',         # response unparseable, conflicting, or the row breaks the schema
        'email1:held_by_writer',    # the writer set "hold": the person gets no email
        # Near-verbatim (Luka 2026-10-28): email 1 is the hook's Example + the
        # magnet's Copy, changed only for facts, grammar or logic, every change listed.
        'email1:change_no_reason',  # a listed change whose reason is not facts/grammar/logic, or no why
        'email1:change_not_made',   # a listed change not in the text (from not in Example/Copy, to not
                                    # in the final text, or from == to)
        'email1:change_unlisted',   # a word differs from Example/Copy and no listed change covers it,
                                    # or a paragraph/line break moved
    }),
    # One row = one written person (email1_verify.py). Passed = verified.
    'verify1': frozenset({
        'verify1:not_in_response',  # the response's people list is shorter or longer than its prompt
        'verify1:no_response',      # person missing from every verify response file
        'verify1:bad_shape',        # unparseable, conflicting, bad verdict, or a fix missing a text
                                    # or with a malformed changes list
        'verify1:hold',             # the verifier holds the person: no email
        'verify1:fix_failed',       # the final texts still break a rule or the near-verbatim diff
                                    # (a pass with an open fix too); detail = the codes
        'verify1:fix_not_allowed',  # the verifier made a change of its own that is not grammar or logic
    }),
    # One row = one account (hiring.py, SIG-H2). Passed = the account was
    # checked (a hiring_category fact written), or skipped by a failed canary
    # (flag hiring:canary_failed, no facts: its hiring pairs are not offered).
    'hiring': frozenset({
        'hiring:bad_input',      # cohort line with no usable record id
        'hiring:duplicate',      # same record id twice across the cohort files (first one kept)
        'hiring:signal_off',     # no Live sales hook has signal hiring: nothing is read
        'hiring:no_identity',    # no domain, no name and no LinkedIn page to search with
        'hiring:cap_reached',    # the run's cap could not cover this account's worst case
        'hiring:treg_refused',   # treg refused (balance, token) or no TREG_TOKEN: no more calls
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
    # check_text findings (the verifier must fix each) plus notes. "added" =
    # more hits in the final text than in Luka's sheet text (his words are his).
    'email1': frozenset({
        'email1:says_ai',            # added ai / a.i. / artificial intelligence
        'email1:em_dash',            # an em or en dash anywhere (a grammar fix)
        'email1:full_company_name',  # the full firm name is still there after the short-name fix
        'email1:company_shortened',  # code swapped the full firm name for the short one
        'email1:unfilled_variable',  # a {{x}} other than first_name
        'email1:subject',            # empty subject, or it names the listing
        'email1:discovery_verb',     # added one of human-copy's banned discovery verbs
        'email1:banned_tell',        # added a judge.BANNED_TELLS phrase
        'email1:invented_number',    # added a digit that is not in the facts
        'email1:missing_signal',     # the hook names neither the listing nor the job title
        'email1:bad_join',           # added a question, an ask, a greeting or sign-off; an empty text
        'email1:level_detail',       # L1/L2 listing hook: added how-long detail
        'email1:pair_partial',       # a signal family was never researched: its pairs were not offered
    }),
    'verify1': frozenset({
        'verify1:fixed',             # the verifier changed the hook or magnet text
        'email1:company_shortened',  # code swapped the full firm name in the final texts
    }),
    'hiring': frozenset({
        'hiring:linkedin_differs',   # Attio's company page and the domain's page differ (the domain's is used)
        'hiring:no_linkedin',        # no company page at all: LinkedIn not read
        'hiring:linkedin_unknown',   # the LinkedIn jobs read failed: LinkedIn not read
        'hiring:indeed_unknown',     # every Indeed search came back empty after a retry, or failed
        'hiring:name_dropped',       # a name too short or too generic to match on Indeed
        'hiring:stale_only',         # only posts older than the window: category none
        'hiring:title_rejected',     # the firm's posts all failed the title rules: category none
        'hiring:canary_failed',      # the run's canary failed: account skipped, no facts
    }),
}


def ledger() -> Ledger:
    """The only constructor any module in tools/research uses."""
    return Ledger('research', REASONS, FLAGS)
