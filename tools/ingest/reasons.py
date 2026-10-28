"""
The closed reason vocabulary for every station in tools/ingest and
tools/dispatch (context/process/e2e-tests.md, "the law").

Data only, no logic beyond two small helpers. A new way to drop a row means
adding the code here first; an unknown code is a LedgerError, not a silent
bucket. `ledger.py` is the enforcement; this module is the list it enforces.
"""

INGEST_STAGES = ('clean', 'match', 'enrich', 'screen', 'write', 'queue', 'stamp')
DISPATCH_STAGES = ('dispatch', 'route', 'preflight', 'push')

# Codes screen.py FLAGS a row with and queue.py STOPS it with. A
# suppression was never a stop at `screen`: the row keeps going, it is
# still written and enriched (that was always the design), so stopping it
# at `screen` counted the same row twice — once stopped at `screen`, once
# passed at `write`. The row's ONE terminal bucket is `queue`: suppressed
# means "written, not queued", and that is where the code lands.
SCREEN_SUPPRESSION = frozenset({
    'screen:do_not_contact', 'screen:contact_status', 'screen:no_channel',
    'screen:cooling_off', 'screen:running_campaign', 'screen:in_play',
    'screen:open_deal', 'gate:niche', 'gate:size',
    'screen:account_blocked', 'screen:account_engaged',
    'screen:account_in_sequence', 'screen:account_cooling',
    'screen:account_exhausted', 'screen:slice_active', 'screen:account_cap',
})

# Per-stage closed set of reasons a `stop()` may cite. `match` and `enrich`
# never stop a row today (they suppress or flag, never deny) but keep their
# key so every ingest stage is addressable the same way.
#
# NOTE 2026-09-15: `preflight:one_per_company` predates the account-state
# design and allowed exactly one person per company per run. It is replaced
# by `preflight:account_cap` (up to `account_state.ACCOUNT_CAP` people per
# account per run) and `preflight:slice_collision` (two leads at the same
# company in one run whose slices collide) — see `preflight.judge_batch`.
REASONS: dict[str, frozenset[str]] = {
    'clean': frozenset({
        'clean:email_malformed',
        'clean:role_account',
        'clean:linkedin_not_profile',
        'clean:no_identifiers',
        'clean:missing_name',
        'clean:in_batch_duplicate',
        'clean:over_limit',
        # A finder name that is not one person: a placeholder, two people,
        # or a company / property page (bug sweep 2026-10-09 #11).
        'clean:not_a_person',
    }),
    'match': frozenset(),
    'enrich': frozenset(),
    # screen can no longer stop anything — see SCREEN_SUPPRESSION above.
    # NOTE (WP6b review, open issue): this is why `python3 -m
    # tools.ingest.test_ingest` raises inside `test_ledger.test_ledger_law`
    # (test_ledger.py:127 does `flagged.stop('q', 'screen:do_not_contact')`
    # on a `Stage('screen', REASONS['screen'], ...)`). Putting
    # SCREEN_SUPPRESSION back here to satisfy that call was tried and
    # reverted: `queue`'s REASONS set already carries every one of those
    # same codes (`REASONS['queue'] = {...} | SCREEN_SUPPRESSION`, needed
    # for real — `pipeline.ledger_row` does `queue.stop(row,
    # verdict.codes[0], ...)`), and test_ledger.test_vocabulary_shape
    # separately asserts every REASONS code is globally unique across
    # stages. A code cannot live in both `screen` and `queue`'s closed stop
    # lists at once without failing that check, so the empty set here is
    # correct and `queue` keeping these codes is correct — the fix belongs
    # in test_ledger.py:127 itself (a scratch code local to that test, not
    # a real REASONS['screen'] member), which is outside this task's
    # allowed files. Flagged for Luka rather than guessed at.
    'screen': frozenset(),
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
    }) | SCREEN_SUPPRESSION,
    # C2 (2026-10-05): one row per account in the finder's accounts file;
    # a pass writes companies.people_found_at = today (bank.py).
    'stamp': frozenset({
        'stamp:no_record_id',          # the accounts file row has no record id to stamp
        'stamp:duplicate',             # the same record id already arrived on an earlier row
        'stamp:no_company',            # no Attio company has this record id
        'stamp:people_write_failed',   # a person at this account failed to write; search it again
        'stamp:failed',                # the Attio read or the stamp write raised
    }),
    'dispatch': frozenset({
        'dispatch:ghost_entry',
        # The person cannot be reached on their assigned channel this run,
        # but holds a `linkedin` value — LinkedIn is a real option for them
        # later. The code `dispatch.execute` emits.
        'dispatch:waiting_for_linkedin',
        # Retired 2026-09-24 (HeyReach retired, decisions.md 2026-09-24
        # 17:26): the old spelling of `dispatch:waiting_for_linkedin`.
        # Emitted by nothing; kept ONLY so the 5 committed run reports that
        # carry it still parse against this closed vocabulary — the same
        # posture as `preflight:in_instantly` below.
        'dispatch:waiting_for_heyreach',
        'dispatch:no_channel',
        # decisions.md 2026-09-15: "batches of 25 accounts, no more." The
        # planner picks 25 accounts and at most 4 people each, but dispatch's
        # population is the WHOLE Campaign queue (3,049 entries on the day
        # this was found), and routing is by SEGMENT — so every queued person
        # sharing a segment key with a pick rode along, 791 people on a
        # 25-account batch. A routing.json carrying the planner's `people`
        # allowlist now bounds the run to the batch's own picks; everyone
        # else still ARRIVES here and stops under this code, so the ledger
        # balances and the report says how many were left for later batches.
        # A hand-written routing with no `people` key is unbounded exactly as
        # before, and this code never fires.
        'dispatch:not_in_batch',
    }),
    'route': frozenset({
        'route:unrouted_segment',
        'route:campaign_failed_preflight',
    }),
    'preflight': frozenset({
        'preflight:email',
        'preflight:first_name',
        # 2026-10-12: no usable first name at all (`normalize.
        # greeting_first_name` returned '': a lone initial like "J", or "J
        # Smith"). Held rather than greeted "Hi J,"; distinct from
        # `preflight:first_name`, a first name present but not one name.
        'preflight:no_first_name',
        # WP15 (design §1.9 row 66): `preflight:in_campaign` is the code a
        # judge now emits for "already in a live campaign on this
        # provider" — provider-neutral, so a judge never names a vendor.
        # `preflight:in_instantly` is kept ONLY so historical run reports
        # (written before this rename) still parse against this closed
        # vocabulary; nothing in this codebase emits it any more.
        'preflight:in_campaign',
        'preflight:in_instantly',
        'preflight:icp',
        'preflight:hook',
        # The account-rule cap replacing `preflight:one_per_company`
        # (2026-09-15): up to `account_state.ACCOUNT_CAP` people per account
        # per run, not one — `preflight.judge_batch`'s own same-run
        # bookkeeping (never `judge_lead`'s `gate:account_cap`, which judges
        # against CURRENTLY ACTIVE people from account_state, a different
        # question).
        'preflight:account_cap',
        # Two leads at the same company in this batch whose slices collide
        # (`account_state.slices_collide`) — the second is held here rather
        # than let both ride into the same slot.
        'preflight:slice_collision',
        # WP6b — the gate:* lead codes preflight.judge_lead refuses
        # a lead with (account state, hook review, catch-all cap, bench
        # freshness, workspace lead cap). See PREFLIGHT_CODE below.
        'gate:lead_cap',
        'gate:account_blocked',
        'gate:account_engaged',
        'gate:account_cooling',
        'gate:stale_verification',
        'gate:hook_not_approved',
        'gate:catch_all_cap',
        # Review fix (2026-09-15): `judge_lead` used to consult only
        # `ACCOUNT_STATE_TO_GATE_CODE` (Blocked/Engaged/Cooling), so an
        # account already 'In sequence' passed no matter how many people
        # were already active there or whether the incoming lead's slice
        # collided with one already active — the exact "4 leasing managers
        # at one firm" case decisions.md forbids, invisible to a lead
        # queued before the cap was hit and judged again once it was.
        # These mirror `screen._account_codes`'s already-fixed slice/cap
        # logic (screen:slice_active / screen:account_cap) at the gate
        # layer, over `AccountView.at_cap` / `slice_is_active`.
        'gate:account_cap',
        'gate:slice_active',
        # WPL2 (11-linkedin-heyreach.md, decisions.md 2026-09-16 18:16): four
        # new codes for the LinkedIn channel. Two are campaign-level
        # BLOCKING facts, never a `failures` entry on `judge_campaign` itself
        # (same precedent as `preflight:draft_needs_activation`: the
        # campaign stays routable so its people reach `preflight` and can be
        # named, rather than dying anonymously at `route` the moment a
        # campaign fails) — `Lead.campaign_codes` carries them onto each
        # person the campaign would have held, and `judge_lead` turns each
        # into its own failure here:
        #   `preflight:no_seat` — the LinkedIn campaign has no connected
        #     sender seat assigned (`campaign.senders` empty, or every
        #     assigned seat resolves to an unhealthy/missing Account).
        #   `preflight:sequence_missing` — the LinkedIn campaign's sequence
        #     is shorter than a connection request plus one message
        #     (`len(campaign.steps) < 2`).
        # The other two are ordinary per-lead failures, new because the
        # scope's own list demands it: a new way to drop a row needs its own
        # code, and reusing an Email-shaped code for either would print a
        # lie in the ledger.
        #   `preflight:no_profile_url` — a LinkedIn lead carries no
        #     `linkedin` value at all; there is nothing to push a connection
        #     request to. The LinkedIn-side replacement for `preflight:email`
        #     (which stays Email-only — `judge_lead` never runs `_email_ok`
        #     against a LinkedIn lead).
        #   `preflight:do_not_contact` — `do_not_contact is True` on the
        #     person, checked directly by `judge_lead` on BOTH channels.
        #     `screen.py` already suppresses these upstream
        #     (`screen:do_not_contact`), so this is defence in depth for
        #     whatever reaches pre-flight anyway (a stale queue entry, a
        #     record flipped after screening ran) — it needs to be able to
        #     name itself rather than borrow `preflight:email`'s name for a
        #     person who may have a perfectly fine email address.
        'preflight:no_seat',
        'preflight:sequence_missing',
        'preflight:no_profile_url',
        'preflight:do_not_contact',
        # WPU9 (context/process/12-linkedin-engine-prd.md §7.3/§7.5, WPU8's
        # own render_linkedin.py). The first three are WPU8's RENDER_STOPS,
        # folded in verbatim before render_linkedin.render_batch/render_campaign
        # is ever driven through a Stage built from this vocabulary — see
        # render_linkedin.py's own module-comment for why this fold has to
        # happen here, in this package's reasons.py, and not there.
        #   'preflight:missing_variable'     — a blank company_name or
        #     sender_first_name (render_linkedin rule 2/4).
        #   'preflight:unrendered_variable'  — the no-brace gate: a `{{` or
        #     `}}` survived rendering (render_linkedin rule 3).
        #   'preflight:note_too_long'        — the rendered invitation note
        #     exceeds NOTE_MAX_OURS (280) at pre-flight (render_linkedin
        #     rule 6, the binding half of the two-point length check).
        # The last two are this package's own new codes:
        #   'preflight:recipient_country'    — a non-US or unknown-country
        #     recipient. The ONLY timezone refusal (PRD §2.3/§7.5): a
        #     missing or unmappable US STATE defaults and passes (see
        #     FLAGS['preflight']['preflight:recipient_tz_default'] below),
        #     but a non-US or unresolved COUNTRY has no default the
        #     feasibility proof covers, so it refuses outright.
        #   'preflight:seat_cannot_pace'     — a CAMPAIGN-level blocking
        #     fact, the same precedent 'preflight:no_seat' and
        #     'preflight:sequence_missing' already set: the governor's own
        #     peek says the seat cannot possibly pace another send today.
        #     Carried onto every lead the campaign would have held via
        #     Lead.campaign_codes, never a `failures` entry on the campaign
        #     itself — the campaign stays routable so its people reach
        #     pre-flight and are named, rather than dying anonymously at
        #     `route`.
        'preflight:missing_variable',
        'preflight:unrendered_variable',
        'preflight:note_too_long',
        'preflight:recipient_country',
        'preflight:seat_cannot_pace',
    }),
    'push': frozenset({
        'push:exhausted_use_cases',
        'push:missing_variable',
        'push:already_enrolled',
        'push:failed',
        # decisions.md 2026-09-16 "Pilot plan": `--max-push N` on
        # `dispatch execute` caps how many routable people actually reach
        # the push stage this run. The code is named `dispatch:pilot_cap`
        # (a property of the whole run, not of push's own vocabulary) but
        # lives in THIS stage's closed list because push is where the cap
        # is applied — a capped person still ARRIVES at push (they already
        # passed dispatch/route/preflight; the cap is not a gate) and is
        # stopped here, before `_enroll_and_push`, so their queue entry and
        # their place in line survive untouched for the next run.
        'dispatch:pilot_cap',
        # WPU9 (review F8, round two F5): the engine client distinguishes a
        # DEFINITE rejection from an UNKNOWN submission outcome (a timeout,
        # a 5xx, a dropped connection — the HTTP response can be lost after
        # Convex has already committed the enrollment). An UNKNOWN outcome
        # stops the row here, HELD, and — the whole point of this code
        # existing separately from 'push:failed' — the enrollment is NEVER
        # rolled back to 'Never sent': a lost response after a committed
        # enrollment would otherwise leave an active engine order
        # represented as never enrolled, which could release cross-channel
        # exclusion for that person. Resolved later by retrying the same
        # deterministic orderKey or reading GET /orders/{orderKey} — never
        # by this package guessing an outcome.
        'push:held_unknown',
        # R4 (context/process/16-research-driven-allocation.md, 2026-10-05):
        # the person's `send_vars` for this campaign expired (`_expires_at`)
        # at or before push time. Held, never sent stale; the account is
        # re-researched next run. No enrollment is written.
        'push:fact_expired',
        # R7 (same doc; decisions.md 2026-10-05 "send_vars"): a pick whose
        # copy uses a per-pick variable (`dispatch.PICK_VARS`) and has no
        # `send_vars` for this campaign, a `hook_status` that is not
        # approved, or a stored `review_email` that is not this push's own
        # render (`review_pending`); or `hook_status` rejected
        # (`review_rejected`). Only the approved text is pushed.
        'push:review_pending',
        'push:review_rejected',
        # Sales hook x magnet (loops/sales-hook-magnet, 2026-10-26): the
        # per-lead path (`sales_send.per_lead_hold`, dispatch's push loop).
        #   per_lead_invalid   approved, but the email is structurally broken:
        #                      a blank hook/magnet/config id, a review_email
        #                      with no Subject line, an empty subject or body,
        #                      or an email 2/3 that is empty, holds a brace or
        #                      a dash. Never a content check on Luka's edit.
        #   magnet_already_sent  this magnet id is on one of the person's
        #                      enrollments (outcome Never sent excepted):
        #                      never the same magnet twice (Luka 2026-10-25).
        #   per_lead_stale     send_vars `_batch` is not this dispatch's
        #                      --batch, or the person is not in the batch's
        #                      newest review report (F15, F23.5).
        #   campaign_retired   an Email push into one of the 5 legacy sales
        #                      campaigns (sales_send.RETIRED_SALES_CAMPAIGNS),
        #                      approved or not (F15.12). Read-only fence.
        #   readback_paused    pushed, then the read-back right after the push
        #                      found Smartlead's text differs from the approved
        #                      text: the lead was paused before its send and
        #                      the enrollment set to Paused (ruled 2026-10-26).
        'push:per_lead_invalid',
        'push:magnet_already_sent',
        'push:per_lead_stale',
        'push:campaign_retired',
        'push:readback_paused',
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
    # screen ANNOTATES now, it never stops — every code a row can be
    # suppressed for (SCREEN_SUPPRESSION) is flagged here, plus the
    # person/company-facts-missing markers that were always flags.
    'screen': frozenset({
        'gate:new_company', 'gate:niche_unknown', 'gate:size_unknown',
        'gate:target_level_unknown',
    }) | SCREEN_SUPPRESSION,
    'write': frozenset(),
    'queue': frozenset(),
    # C10 (2026-10-05): the identity corrections ride the stamp's own PUT.
    # Flags, never stops: the account is stamped either way. Detail is
    # `<record id> old -> new`, or for a stale one what Attio holds now.
    'stamp': frozenset({
        'stamp:name_fixed',       # companies.name set to the firm's own site name
        'stamp:linkedin_fixed',   # companies.linkedin set to the page the finder found
        'stamp:name_stale',       # not written: Attio's name changed after the finder read it
        'stamp:linkedin_stale',   # not written: Attio's LinkedIn changed after the finder read it
        'stamp:binned',           # identity unverified: icp_status set to Unreachable, never picked again
        'stamp:binned_stale',     # not binned: Attio's name changed after the finder read it
        'stamp:icp_set',          # the ICP pre-check's verdict written to a blank icp_status (only the identity CSV carries one)
        'stamp:icp_stale',        # not written: icp_status was set after the finder read it blank
    }),
    'dispatch': frozenset(),
    'route': frozenset({
        # A pinned person's live segment key no longer matches the planner's
        # (an attribute changed after planning); routed by the pinned
        # campaign through a segment entry that carries it. detail = old -> new.
        'route:segment_rekeyed',
    }),
    'preflight': frozenset({
        'preflight:icp_flag',
        'preflight:verification_age_unknown',
        'preflight:account_unknown',
        # A never-sent Draft (status 0) campaign — Instantly refuses to
        # activate a campaign with no leads, so the only order is push then
        # activate (2026-09-15). Campaign-level, not lead-level: it rides in
        # `judge_campaign`'s own `flags` list and `dispatch.execute`'s
        # `report['needs_activation']`, never through `Ledger.flag()` (no
        # per-lead record id to hang it on) — registered here anyway so the
        # code lives in the same closed vocabulary as every other pre-flight
        # signal instead of floating outside it.
        'preflight:draft_needs_activation',
        # WPU9: WPU8's RENDER_FLAGS, folded in verbatim (see the matching
        # REASONS['preflight'] fold above for why this happens here).
        #   'preflight:first_name_dropped' — a step dropped the leading
        #     `{{first_name}}, ` clause because the person has no first
        #     name (render_linkedin rule 2). Informational, never a stop.
        #   'preflight:copy_unapproved'    — the campaign's copy is not
        #     marked approved. Never a stop: the Doc approval is Luka's
        #     gate, out of band, and this module must not silently refuse
        #     copy he approved elsewhere.
        # This package's own new flag:
        #   'preflight:recipient_tz_default' — the recipient's timezone
        #     came from the DEFAULT (America/Los_Angeles) rather than a
        #     real US state, for a missing or unmappable state. FLAGGED
        #     and COUNTED (PRD §7.5: "we are under-serving the west coast"
        #     as a number, not a suspicion) — never a refusal, and never a
        #     silent fallback to the seat's own Dubai zone.
        'preflight:first_name_dropped',
        'preflight:copy_unapproved',
        'preflight:recipient_tz_default',
    }),
    # 2026-09-15/16 fix: `dispatch._enroll_and_push` writes the enrollment
    # row BEFORE the provider push (load-bearing order, never to change —
    # context/process/10-smartlead-migration.md row 18). Proven live in
    # `tools/ingest/runs/2026-09-15-cohort-go.json`: every one of 55 leads
    # that reached push that day got `push:failed`, and the enrollments and
    # the accounts' apparent busy state stayed behind anyway. `execute`'s
    # rollback pass now compensates in the same run — closes the dangling
    # enrollment and, once per company with nobody else successfully
    # pushed this run, restores its prior sweep_state — and flags either
    # here, riding on the SAME row's `push:failed` stop, never replacing
    # the original reason.
    'push': frozenset({
        'push:rolled_back',        # the enrollment close and/or account restore succeeded
        'push:rollback_failed',    # the compensating write itself raised; vendor/Attio text in detail
        # WPU9: rides on the SAME row's 'push:held_unknown' stop, saying in
        # the report that the enrollment was DELIBERATELY left alone —
        # never a compensating action, and never `pending_rollbacks`.
        'push:held_no_rollback',
    }),
}

# The order preflight.judge_lead appends BARE codes; lead_cap first because
# a refused batch is the whole story (nothing else about the lead matters
# once the workspace itself is full), one_per_company last because it
# depends on who else in the same run already passed. A lead failing
# several checks at once stops under the FIRST matching code so it lands in
# exactly one bucket; the rest of the story goes in `detail`, not in a
# second stop.
# WPL2 (2026-09-16): four codes inserted, the existing relative order kept
# untouched — `do_not_contact` right after `lead_cap` (a refused person is a
# refused person before anything else about them matters), `no_profile_url`
# beside `email` (its LinkedIn counterpart: "nothing to send to"), and
# `no_seat`/`sequence_missing` right after `in_campaign` (campaign-level
# blocking facts carried onto the lead via `Lead.campaign_codes` — a person
# already in a campaign is still a person; a person whose only route has no
# seat or no sequence is functionally the same "nowhere to go" story).
#
# WPU9 (2026-09-19): three more codes inserted, every existing relative
# order kept untouched — `recipient_country` right after `no_profile_url`
# (nothing to send to / nowhere we may send: both say "this lead has no
# reachable destination"), `seat_cannot_pace` right after `no_seat` (both
# CAMPAIGN-level blocking facts carried onto the lead the same way), and
# `missing_variable`/`unrendered_variable`/`note_too_long` right after
# `hook` (all four are render-time facts from the SAME
# `render_linkedin.render_campaign` call, `hook` already being the
# pre-existing one of the four).
PREFLIGHT_PRECEDENCE = (
    'lead_cap', 'do_not_contact', 'email', 'no_profile_url', 'recipient_country',
    'no_first_name', 'first_name',
    'in_campaign', 'no_seat', 'seat_cannot_pace', 'sequence_missing',
    'account_blocked', 'account_engaged', 'account_cooling',
    'slice_active', 'account_cap',
    'stale_verification', 'icp', 'hook',
    'missing_variable', 'unrendered_variable', 'note_too_long',
    'hook_not_approved',
    'catch_all_cap', 'slice_collision', 'batch_account_cap',
)

# Bare code -> full reasons.py code. dispatch.py stops/flags a lead with a
# bare code from PREFLIGHT_PRECEDENCE; this is the map that turns it into
# the actual ledger code, because the old `f"preflight:{code}"` construction
# cannot express `gate:*`.
PREFLIGHT_CODE = {
    'email': 'preflight:email', 'first_name': 'preflight:first_name',
    'no_first_name': 'preflight:no_first_name',
    'in_campaign': 'preflight:in_campaign',
    'in_instantly': 'preflight:in_instantly', 'icp': 'preflight:icp',
    'hook': 'preflight:hook',
    # `judge_batch`'s own same-run bookkeeping — deliberately NOT the bare
    # code `account_cap` below, which is `judge_lead`'s gate check against
    # currently ACTIVE people. Two different questions, two different bare
    # codes, so the fallback `f"preflight:{code}"` construction could never
    # collide them even if this mapping were removed.
    'batch_account_cap': 'preflight:account_cap',
    'slice_collision': 'preflight:slice_collision',
    'lead_cap': 'gate:lead_cap', 'account_blocked': 'gate:account_blocked',
    'account_engaged': 'gate:account_engaged', 'account_cooling': 'gate:account_cooling',
    'stale_verification': 'gate:stale_verification',
    'hook_not_approved': 'gate:hook_not_approved',
    'catch_all_cap': 'gate:catch_all_cap',
    'account_cap': 'gate:account_cap', 'slice_active': 'gate:slice_active',
    # WPL2: bare -> full code for the four new LinkedIn codes.
    'no_seat': 'preflight:no_seat',
    'sequence_missing': 'preflight:sequence_missing',
    'no_profile_url': 'preflight:no_profile_url',
    'do_not_contact': 'preflight:do_not_contact',
    # WPU9: bare -> full code for the five new codes. Added even where the
    # old `f"preflight:{code}"` fallback would already produce the right
    # string (every one of these does), so this map reads complete rather
    # than leaving a reader to wonder whether a bare code was missed.
    'recipient_country': 'preflight:recipient_country',
    'seat_cannot_pace': 'preflight:seat_cannot_pace',
    'missing_variable': 'preflight:missing_variable',
    'unrendered_variable': 'preflight:unrendered_variable',
    'note_too_long': 'preflight:note_too_long',
}
PREFLIGHT_FLAG_CODE = {
    'icp': 'preflight:icp_flag',
    'verification_age_unknown': 'preflight:verification_age_unknown',
    'account_unknown': 'preflight:account_unknown',
    # WPU9: bare -> full flag code for the render-time flags folded from
    # render_linkedin.RENDER_FLAGS, and this package's own recipient-tz
    # default flag. `judge_lead` appends these under their BARE spelling
    # (stripping render_linkedin's own `preflight:` prefix) so every
    # dispatch-side flag lookup — `PREFLIGHT_FLAG_CODE.get(bare_code, ...)`
    # — goes through this one table exactly like every other preflight flag.
    'first_name_dropped': 'preflight:first_name_dropped',
    'copy_unapproved': 'preflight:copy_unapproved',
    'recipient_tz_default': 'preflight:recipient_tz_default',
}
# account_state.AccountView.state -> the BARE gate code preflight.judge_lead
# refuses a lead with. Deliberately only the three states decisions.md calls
# a freeze: 'In sequence', 'Exhausted' and 'Available' all pass the gate —
# the lead in hand IS the emailable person an Exhausted account lacks.
ACCOUNT_STATE_TO_GATE_CODE = {
    'Blocked': 'account_blocked', 'Engaged': 'account_engaged',
    'Cooling': 'account_cooling',
}

# account_state.AccountView.state -> the screen:* code screen.py FLAGS a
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

# ---------------------------------------------------------------- events

# The events vocabulary — SEPARATE dicts, never folded into REASONS/FLAGS:
# test_ledger.test_vocabulary_shape asserts `set(REASONS.keys()) ==
# set(INGEST_STAGES) | set(DISPATCH_STAGES)`, and test_ledger.py is out of
# scope to edit here. Follows the `instantly_leads_cleanup.VOCABULARY`
# precedent of a tool keeping its own small closed vocabulary rather than
# forcing everything through the ingest/dispatch shape.
EVENT_STAGES = ('events',)
EVENT_REASONS = {'events': frozenset({
    'events:unknown_source', 'events:ignored_event', 'events:unknown_person',
    # A reply whose person matched no address the event carries (2026-10-08,
    # audit finding #5). Unlike events:unknown_person it is never quiet: the
    # reply is alerted on Slack, because a human wrote to us and nothing
    # else would ever show it. Dev-campaign replies stay events:unknown_person.
    'events:unmatched_reply'})}
EVENT_FLAGS = {'events': frozenset({
    'events:no_company', 'events:slack_unreachable', 'events:task_not_created',
    # WP14, review fix (2026-09-15): the cross-invocation seen_store
    # (events.handle's durable half of the duplicate guard) failed open —
    # raised on `.seen()` or `.mark()` — so this delivery was treated as
    # not-yet-seen and processed normally. Visible so an S3 outage on the
    # dedupe path shows up somewhere, rather than only as a silent
    # occasional double-apply.
    'events:seen_store_unreachable',
    # 2026-09-15 23:51 decision (context/process/decisions.md): Smartlead's
    # signing-secret source is undocumented, so the webhook route runs in
    # one of two modes below the `?k=` URL-token gate. Both are pass-through
    # (never a stop) — they exist so every report shows WHICH mode a
    # delivery came in under, not to block anything.
    'events:token_only_auth',      # no SMARTLEAD_WEBHOOK_SECRET configured,
                                    # no signature header either: the URL
                                    # token is the only authentication.
    'events:signature_unverified', # no SMARTLEAD_WEBHOOK_SECRET configured,
                                    # but a signature header arrived anyway
                                    # (this is how we'll learn Smartlead
                                    # signs) — accepted on the URL token,
                                    # the signature itself is never checked.
    # Fast reply (2026-10-08): a Smartlead LEAD_CATEGORY_UPDATED while the
    # reply agent's hook is installed. The agent set (or owns) that reply's
    # category, so the status values are written and nothing else: no Attio
    # task, no Slack alert, no second engagement.
    'events:category_quiet',
    # Fast reply (2026-10-08): a reply with no text and no attachment while
    # the agent is installed. Handed off as an auto-reply; no engagement.
    'events:empty_reply',
    # failure-alerts (2026-10-09): the reply agent's hand-off raised or
    # answered False. A human reply then falls back to a Slack alert
    # (events.apply_event); this flag makes the failure visible either way.
    'events:reply_handoff_failed',
    })}

# ---------------------------------------------------------------- identity (C10)
# `python3 -m tools.ingest.run identity IDENTITY.csv`: the identity-only run
# that writes the finder's name / linkedin corrections for accounts searched
# before the identity station existed (bank.write_identity), no stamp. One
# row per account in the finder's identity CSV. Its own closed vocabulary,
# kept out of REASONS/FLAGS for the same reason EVENT_REASONS is:
# test_ledger.test_vocabulary_shape pins REASONS' keys to INGEST_STAGES |
# DISPATCH_STAGES. A pass is a row whose correction was written (or would be,
# dry).
IDENTITY_STAGES = ('identity',)
IDENTITY_REASONS = {'identity': frozenset({
    'identity:no_record_id',      # the identity row has no record id
    'identity:duplicate',         # the same record id appeared on an earlier row (first row wins, like the stamp)
    'identity:no_company',        # no Attio company has this record id
    'identity:stale',             # every correction asked for would overwrite a value changed in Attio after the finder read it
    'identity:nothing_to_write',  # keep / retry / none / an unclear verdict, or Attio already holds the value (unverified is binned)
    'identity:failed',            # the Attio read or the write raised
})}
IDENTITY_FLAGS = {'identity': frozenset({
    'identity:name_fixed',        # companies.name set to the firm's own site name
    'identity:linkedin_fixed',    # companies.linkedin set to the page the finder found
    'identity:name_stale',        # not written: Attio's name changed after the finder read it
    'identity:linkedin_stale',    # not written: Attio's LinkedIn changed after the finder read it
    'identity:binned',            # identity unverified: icp_status set to Unreachable, never picked again
    'identity:binned_stale',      # not binned: Attio's name changed after the finder read it
    'identity:icp_set',           # the ICP pre-check's verdict written to a blank icp_status (In ICP / Out - ...)
    'identity:icp_stale',         # not written: icp_status was set after the finder read it blank
})}

# ---------------------------------------------------------------- review (R7)
# `python3 -m tools.ingest.review render ROUTING.json`: renders each
# personalized pick's email (subject + step-1 body, vars filled) into the
# person's `review_email`, with its variables in `send_vars` and
# `hook_status = draft` when the text changed, for Luka's "To approve" view
# (context/process/16-research-driven-allocation.md R4/R7). One row per person
# in the routing file's `person_campaign`. Its own closed vocabulary, kept out
# of REASONS/FLAGS for the same reason IDENTITY_REASONS is. A pass is a person
# whose render Attio holds after the run (or would, dry).
REVIEW_STAGES = ('review',)
REVIEW_REASONS = {'review': frozenset({
    'review:not_email',           # the pick is on LinkedIn: review covers email copy only
    'review:no_person',           # no Attio person has this record id
    'review:no_email',            # an Email pick whose person has no email address: nothing to send it to, never rendered (2026-10-12)
    'review:do_not_contact',      # the person is marked do-not-contact: never rendered for review
    'review:no_campaign_copy',    # the campaign does not exist at the provider (e.g. a what-if placeholder id), its read failed, or it has no step-1 copy
    'review:not_personalized',    # the copy uses no per-pick variable and no {{outreach_hook}}: nothing to approve
    'review:missing_variable',    # a {{variable}} the payload cannot fill (no listing researched, no opener stamped): held, nothing written, never shown half-filled
    'review:failed',              # the Attio read or the write raised
    # Review render v2 (sales hook x magnet, F13): a per-lead campaign pick.
    'review:no_email1',           # no row for the person in the --vars verified file(s): the writer or verifier stopped them, or --vars was not given
    'review:campaign_mismatch',   # the verified row's campaign id or name is not the routed campaign's (the provider's name)
    # WAVE 4a (Luka 2026-10-28: "moving forward maximum of 10 drafts. no
    # need for more"): a pick that WOULD get a new `hook_status: draft`
    # written this run, past review.MAX_DRAFTS / --max-drafts. Never an
    # approval, a rejection or a Luka edit — those are written before the
    # cap is ever consulted. Nothing is written for this row; it stays out
    # of Attio review entirely.
    'review:over_cap',
})}
REVIEW_FLAGS = {'review': frozenset({
    'review:unchanged',           # Attio already holds this exact text; its hook_status (approved/rejected/draft) is kept
    'review:approval_kept',       # newer facts render differently, but the approved email Attio holds is still sendable (same campaign, unexpired): kept, nothing written
    'review:reset_to_draft',      # the text changed, so an earlier approved/rejected hook_status went back to draft
    'review:unfilled_variable',   # a {{variable}} the payload cannot fill is left visible in the text
    'review:luka_edit_kept',      # per-lead: Luka edited this batch's draft (subject or body differs from send_vars); kept byte for byte, nothing written, still rendered
})}

# ---------------------------------------------------------------- smoke
# `tools.ingest.smartlead --smoke` resolves the 14 open questions in
# context/process/10-smartlead-migration.md §7 against the live API. Its own
# closed vocabulary, kept out of REASONS/FLAGS for the same reason
# EVENT_REASONS is (test_ledger.test_vocabulary_shape pins those keys to the
# ingest and dispatch stages).
SMOKE_STAGES = ('questions', 'writes')
SMOKE_REASONS = {
    'questions': frozenset({
        'smoke:unresolved',      # the live API did not settle this question
        'smoke:api_error',       # the probe itself errored
        'smoke:not_attempted',   # a prerequisite failed, so it was never probed
    }),
    'writes': frozenset({
        'smoke:create_failed',
        'smoke:delete_failed',
    }),
}
SMOKE_FLAGS = {
    'questions': frozenset({'smoke:partial', 'smoke:doc_only'}),
    'writes': frozenset({'smoke:leftover_campaign'}),
}

# ---------------------------------------------------------------- fleet (WP13)
# `tools.ingest.fleet` connects, warms and surveys the Smartlead mailbox
# fleet (context/process/10-smartlead-migration.md §4). Its own closed
# vocabulary, kept out of REASONS/FLAGS for the same reason EVENT_REASONS
# and SMOKE_REASONS are: test_ledger.test_vocabulary_shape pins REASONS'
# keys to the ingest and dispatch stages.
#
# The spec named three codes up front — fleet:missing_credentials,
# fleet:already_connected, fleet:warmup_not_ready. The other codes exist
# because the ledger law forbids a stop without a code: a failed vendor
# call (connect), a duplicate CSV row (credentials), a failed warmup call
# (warm), a failed BCC backfill (bcc) and an un-connected OAuth mailbox
# (oauth) are all real stops that need their own reason rather than being
# folded into one of the three named ones.
#
# Review fixes, 2026-09-15 (WP13 package):
# - `fleet:oauth_duplicate_email` — a second row in the OAuth-expected file
#   for the same (case-folded) address used to reuse that email as the
#   ledger row id a second time; `Stage.arrive` raises on that, uncaught,
#   before `cmd_oauth_status` ever wrote a report. Mirrors
#   `fleet:duplicate_email`'s fix for the credentials CSV.
# - `fleet:bcc_write_unsafe` / `fleet:bcc_skipped_unsafe_route` — Smartlead
#   publishes no dedicated BCC route; `set_account_bcc` goes through the
#   same `/email-accounts/save` path `save_smtp_account` uses to CREATE a
#   mailbox with a full body, and whether that route merges a partial body
#   or upserts the whole object is UNVERIFIED against the live API (no
#   fleet has existed yet to test it against). `cmd_connect` and `cmd_bcc`
#   now independently prove no other field got blanked by that write
#   (`fleet._blanked_by_write`, generic and field-name-agnostic — it never
#   assumes which keys Smartlead's GET happens to return) rather than
#   trusting `set_account_bcc`'s own bcc-only read-back alone. The first row
#   this fires on stops `fleet:bcc_write_unsafe` and the run refuses to keep
#   writing the same route against the rest of the fleet — one confirmed
#   full-object-upsert would corrupt every remaining mailbox identically,
#   so continuing would compound the damage rather than merely report it.
#   `cmd_bcc` stops every subsequent row `fleet:bcc_skipped_unsafe_route`
#   (its whole job is this one write, so a refused write is a stop);
#   `cmd_connect` instead flags subsequent rows `fleet:bcc_not_set` and
#   still connects them, since account creation itself is a separate,
#   unaffected write. OPEN ISSUE for whoever owns `smartlead.py` next
#   (out of this package's file list): probe `/email-accounts/save`'s
#   partial-body semantics against one throwaway mailbox before `fleet bcc
#   --apply` ever runs against the real 150-220 box fleet, and give
#   `set_account_bcc` a body built from the account's own current fields
#   (or a real dedicated route, if Smartlead ships one) rather than `{"id",
#   "bcc"}` alone.
# - `pool:no_signature` (in `smartlead_pool`, surfaced through
#   `fleet:not_pool_ready`'s detail and through `active_pool`'s own
#   `pool:no_signature` stop in `instantly_setup.py`) — WP12 stripped
#   `{{accountSignature}}` from every campaign on the promise that "the real
#   signature goes on each mailbox in WP13"; nothing in this package wrote
#   one until now. `credentials_body` includes an optional `signature`
#   column when the CSV carries it, and `smartlead_pool` now excludes any
#   mailbox with no `signature` on the account exactly the way it already
#   excludes one with no `from_name` or no BCC — a mailbox connected before
#   this column existed, or an OAuth mailbox (this package never writes to
#   those), holds itself out of the shared pool instead of sending
#   sign-off-free mail silently. OPEN ISSUE for whoever owns `smartlead.py`
#   next: backfilling a signature onto an ALREADY-connected mailbox (the
#   OAuth boxes, or SMTP boxes connected before this column existed) needs
#   a write method there (`set_account_bcc`'s equivalent for `signature`) —
#   `fleet.py` has no such route to call, the same gap `set_account_bcc`
#   itself once was.
# - `fleet:warmup_not_ready` unchanged; `cmd_warm` itself no longer skips a
#   mailbox whose warmup was merely SWITCHED ON (`acct.warmed`) — see
#   `fleet.cmd_warm`'s own docstring-equivalent comment for why that used
#   to mean zero mailboxes ever received design §4.2's actual settings.
#
# `limits` (adopted platform-ramp plan) — `fleet limits` sets each
# connected, platform-admitted account's daily send limit along its
# platform's ramp curve (`fleet_config.json`'s `platforms` block,
# `fleet.ramp_limit`). `fleet:not_admitted` is deliberately NOT the pool's
# own `pool:warmup_incomplete` — a mailbox too young for the LIMITS ramp is
# the same fact `smartlead_pool` already gates on, but this is a different
# stage with its own arrival set (every connected account, not just the
# ones a `report` run happens to be surveying) and its own vocabulary, per
# the same "each stage owns its own closed list" rule every other FLEET_
# REASONS entry already follows. `fleet:limits_failed` is `set_daily_limit`
# raising — vendor text kept verbatim, same posture as `fleet:bcc_failed`/
# `fleet:warmup_failed`.
FLEET_STAGES = ('credentials', 'connect', 'bcc', 'warm', 'oauth', 'survey', 'seats', 'limits')
FLEET_REASONS = {
    'credentials': frozenset({
        'fleet:missing_credentials',   # a CSV row with no email or an empty required secret
        'fleet:already_connected',     # the address is already in provider.accounts()
        'fleet:duplicate_email',       # the same email appears twice in one CSV
        'fleet:imap_user_differs',     # smtp_user/imap_user (or their passwords) differ — see
                                        # fleet.imap_mismatch's docstring: Smartlead's documented
                                        # POST /email-accounts/save body has no CONFIRMED separate
                                        # IMAP credential field (verified 2026-09-17 against
                                        # api.smartlead.ai/api-reference/email-accounts/add-smtp,
                                        # api.smartlead.ai/quickstart, and the readme.io/OpenAPI
                                        # mirrors — every worked example sends ONE user_name/
                                        # password pair for both protocols), so a row that
                                        # genuinely needs a different IMAP login is stopped
                                        # rather than guessed at.
    }),
    'connect': frozenset({
        'fleet:connect_failed',        # save_smtp_account raised; vendor text kept verbatim
        'fleet:bcc_write_unsafe',      # the bcc write blanked other fields on this mailbox
    }),
    'bcc': frozenset({
        'fleet:bcc_failed',                 # set_account_bcc raised; vendor text kept verbatim
        'fleet:bcc_write_unsafe',           # the bcc write blanked other fields on this mailbox
        'fleet:bcc_skipped_unsafe_route',   # refused: an earlier row this run proved the route unsafe
    }),
    'warm': frozenset({
        'fleet:warmup_not_ready',      # the mailbox cannot be warmed (suspended/unhealthy)
        'fleet:warmup_failed',         # set_warmup raised
    }),
    'oauth': frozenset({
        'fleet:oauth_not_connected',   # expected OAuth mailbox still absent from the fleet
        'fleet:oauth_duplicate_email', # the same (case-folded) email appears twice in the file
    }),
    'survey': frozenset({
        'fleet:not_pool_ready',        # connected, but not admitted to the shared pool
    }),
    # `seats` — retired 2026-09-24 (HeyReach retired, decisions.md
    # 2026-09-24 17:26): `fleet seats` was the HeyReach seat report and is
    # gone. The stage stays declared and `prep:seat_missing` stays in it
    # ONLY so the 4 committed run reports that carry it still parse. Nothing
    # emits it.
    'seats': frozenset({
        'prep:seat_missing',       # retired: fewer than the required connected seats
    }),
    'limits': frozenset({
        'fleet:not_admitted',    # younger than its platform's min_days_in_warmup; current limit left alone
        'fleet:limits_failed',   # set_daily_limit raised; vendor text kept verbatim
    }),
}
FLEET_FLAGS = {
    'credentials': frozenset(),
    'connect': frozenset({'fleet:bcc_not_set'}),   # connected, but the BCC write did not (safely) land
    'bcc': frozenset({'fleet:bcc_already_set'}),   # already carried the required BCC; nothing written
    'warm': frozenset({'fleet:already_warm'}),     # was already switched on; config still (re)applied
    'oauth': frozenset(),
    'survey': frozenset(),
    # `seats` — retired 2026-09-24 with the stage's only command; no flag
    # of its is in any committed report, so none is kept.
    'seats': frozenset(),
    # `fleet:limit_already_set` — desired ramp limit equals the account's
    # current one; idempotent, nothing written. `fleet:no_platform_config`
    # — the account's platform (today, only 'other') has no `platforms`
    # entry in fleet_config.json at all, so there is no ramp curve to
    # compute a desired limit from; passed and flagged rather than stopped,
    # since this is not a per-account problem, it's an unconfigured
    # platform.
    'limits': frozenset({'fleet:limit_already_set', 'fleet:no_platform_config'}),
}

# ---------------------------------------------------------------- sweep (WP14)
# `tools.ingest.sweep_completed` derives the `campaign_completed` event
# Smartlead never publishes (context/process/10-smartlead-migration.md §2.6):
# it closes an Active enrollment whose sequence has run past its own
# duration plus the reply window. Its own closed vocabulary, kept out of
# REASONS/FLAGS for the same reason EVENT_REASONS, SMOKE_REASONS and
# FLEET_REASONS are: test_ledger.test_vocabulary_shape pins REASONS' keys to
# INGEST_STAGES | DISPATCH_STAGES.
SWEEP_STAGES = ('sweep', 'close')
SWEEP_REASONS = {
    'sweep': frozenset({
        'sweep:not_active',        # outcome is already terminal; nothing to close
        'sweep:replied',           # a genuinely ENGAGED interest_status (a plain replied_date
                                    # or replies count with no sentiment runs its course and
                                    # closes on schedule instead — see judge_enrollment's docstring)
        'sweep:not_sent',          # no first_sent — the sequence never started
        'sweep:window_open',       # first_sent + duration + REPLY_WINDOW_DAYS is still in the future
        'sweep:no_campaign',       # no campaign id on any provider column
        'sweep:campaign_unknown',  # the campaign could not be read, so its duration is unknowable
    }),
    'close': frozenset({'close:apply_failed'}),
}
SWEEP_FLAGS = {
    'sweep': frozenset(),
    # 'close:blocked_freeze_kept' — review fix (2026-09-15, medium): the
    # same class of bug close:engaged_freeze_kept already guards against,
    # for the OTHER account state nothing but a human ever sets. A stale
    # Active enrollment closing on a company already marked Blocked (the
    # manual DNC/off-limits escape hatch, account_state.py rule 1) used to
    # get its sweep_state silently overwritten with Cooling — the block
    # was gone for good 14 days later when the cooldown lapsed. See
    # events._campaign_completed / events._engage.
    'close': frozenset({'close:no_company', 'close:engaged_freeze_kept', 'close:blocked_freeze_kept'}),
}

# ---------------------------------------------------------------- cutover (WP15)
# `tools.ingest.cutover` prints the go checklist
# (`tools/ingest/runs/<date>-cutover[-<label>].json`) any day, live — not a
# ledger stage over rows, one row per checklist item, but every item still
# needs a closed reason for why it isn't `ok`, per the same law as
# everything else in this file. Kept out of REASONS/FLAGS for the same
# reason EVENT_REASONS, SMOKE_REASONS, FLEET_REASONS and SWEEP_REASONS are:
# test_ledger.test_vocabulary_shape pins REASONS' keys to INGEST_STAGES |
# DISPATCH_STAGES.
#
# Four owners, not one bucket: `blocked_jay` (mailboxes/credentials from
# Jay's platform — the fleet and warmup-age items live here), `blocked_luka`
# (only Luka edits .env, creates SLACK_WEBHOOK_URL, rotates a key, or
# records the go) and `blocked_orchestrator` (a redeploy, a `schema apply`,
# a manifest export — anything the operator swarm can do itself) replace
# the original two-bucket split (`blocked_fleet` folded into
# `blocked_orchestrator`) once the checklist needed to say WHO clears an
# item, not just that someone must. `cutover:unverified` stays a FLAG, never
# a stop: a row that could not be evaluated (no key, no network, a
# dependency down) is not blocked on anyone — it still `pass_on`s the
# ledger, flagged with why, and the checklist's own `go` boolean (not the
# ledger) is what keeps an unverified row from counting as ready.
CUTOVER_STAGES = ('checklist',)
CUTOVER_REASONS = {'checklist': frozenset({
    'cutover:blocked_jay',          # needs mailboxes/credentials from Jay's platform
    'cutover:blocked_luka',         # needs Luka: the go, SLACK_WEBHOOK_URL, key rotation
    'cutover:blocked_orchestrator', # something the operator can still do itself
    'cutover:failing',              # the check ran and came back red
})}
CUTOVER_FLAGS = {'checklist': frozenset({'cutover:unverified'})}  # could not be evaluated live

# ---------------------------------------------------------------- inboxkit export
# `tools.ingest.inboxkit_export` turns InboxKit's mailbox API
# (`POST /v1/api/mailboxes/list`, `GET /v1/api/mailboxes/show-credentials`)
# into `fleet.py`'s own `fleet_credentials.csv` shape — two ledger stages,
# `mailboxes` (arrived = every mailbox InboxKit listed) then `credentials`
# (arrived = the ones `mailboxes` passed). Deliberately its own small
# vocabulary, an `export:` prefix (never `fleet:`), because a row this
# module writes still has to survive `fleet connect`'s OWN checks
# (`row_problem`, `imap_mismatch`, `fleet:already_connected`, ...)
# untouched — the two tools' reasons must never collide or be confused for
# one another. Kept out of REASONS/FLAGS for the same reason EVENT_REASONS,
# SMOKE_REASONS, FLEET_REASONS, SWEEP_REASONS and CUTOVER_REASONS are:
# test_ledger.test_vocabulary_shape pins REASONS' keys to INGEST_STAGES |
# DISPATCH_STAGES.
INBOXKIT_STAGES = ('mailboxes', 'credentials')
INBOXKIT_REASONS = {
    'mailboxes': frozenset({
        'export:not_active',            # InboxKit's own `status` isn't 'active'
        'export:platform_unsupported',  # platform isn't GOOGLE or MICROSOFT — no
                                         # documented SMTP/IMAP host pair to send (AZURE,
                                         # a plain SMTP mailbox, or anything else undocumented)
    }),
    'credentials': frozenset({
        'export:no_credentials',  # show-credentials came back with no usable password/app_password
        'export:api_error',       # the show-credentials call itself raised, or reported error: true
    }),
}
INBOXKIT_FLAGS = {
    'mailboxes': frozenset(),
    'credentials': frozenset(),
}

# ---------------------------------------------------------------- fleet order (2026-09-18)
# `tools.ingest.fleet_order` turns the manual 2026-09-17 pilot steps (buy a
# domain on Cloudflare Registrar, point it at a placeholder + redirect,
# extend InboxKit's scoped DNS token to it, connect it in `user_cloudflare`
# mode, buy its mailboxes, wait for them to go active, then soften DMARC to
# `p=none`) into one ledgered, dry-run-by-default command. Its own closed
# vocabulary, an `order:` prefix, kept out of REASONS/FLAGS for the same
# reason EVENT_REASONS, SMOKE_REASONS, FLEET_REASONS, SWEEP_REASONS,
# CUTOVER_REASONS and INBOXKIT_REASONS are:
# test_ledger.test_vocabulary_shape pins REASONS' keys to INGEST_STAGES |
# DISPATCH_STAGES. One ledger row per DOMAIN at every stage (mailboxes ride
# along inside a domain's own `buy`/`await` call rather than getting their
# own row, since InboxKit's own `mailboxes/buy` and `mailboxes/list` are
# already domain-batched calls).
ORDER_STAGES = ('check', 'register', 'zone', 'token', 'connect', 'buy', 'await', 'dmarc')
ORDER_REASONS = {
    'check': frozenset({
        # Cloudflare's own `domain-check` result: `registrable: false`,
        # whatever the `reason` field named (domain_unavailable,
        # extension_not_supported[_via_api], extension_disallows_registration,
        # domain_premium) — kept as ONE code with the vendor's own reason in
        # `detail` rather than five codes, since none of the five change what
        # this tool does next (the domain simply never reaches `register`).
        'order:not_registrable',
    }),
    'register': frozenset({
        # `POST .../registrar/registrations` either raised, or 2xx'd with
        # `result.state != 'succeeded'` (the pilot's own first attempt did
        # exactly this — `state: 'failed'`, `error.code: 'billing_quote_failed'`
        # — see tools/ingest/runs/2026-09-17-cloudflare-pilot-domains.json).
        # Vendor message kept verbatim in `detail`, never paraphrased.
        'order:register_failed',
    }),
    'zone': frozenset({
        # A registered domain's zone never reached `status: active` within
        # this run's poll budget — not named by the task brief, added here
        # because the ledger law forbids a stop without a code and "the zone
        # never came up" is a real way this stage can fail.
        'order:zone_not_active',
    }),
    'token': frozenset({
        # Neither extending the existing scoped token (`PUT
        # .../tokens/{id}`) nor minting a replacement (`POST .../tokens`)
        # succeeded for this domain's zone.
        'order:token_extend_failed',
    }),
    'connect': frozenset({
        # InboxKit's `POST /v1/api/cloudflare-domains/connect` either raised,
        # or came back with this domain absent from both `domains` and
        # `skipped` (a real per-zone failure inside `results`).
        'order:connect_failed',
    }),
    'buy': frozenset({
        # Stage-level stop: `wallet.credits_remaining` (`GET
        # /v1/api/billing/wallet`) came back under `3 * mailboxes` for the
        # whole pending batch, checked ONCE before any `mailboxes/buy` call —
        # every domain still queued for `buy` this run stops here rather than
        # placing a partial order and running the wallet dry mid-batch (the
        # 2026-09-17 pilot's own `"Not enough mailbox slots available"` 400 on
        # its first `buy` call is exactly this failure mode, just caught
        # after the fact instead of before).
        'order:insufficient_credits',
        # `POST /v1/api/mailboxes/buy` itself raised or came back
        # `error: true` for this domain. Vendor message verbatim.
        'order:buy_failed',
    }),
    'await': frozenset({
        # `--wait-minutes` (or its one-shot default check) elapsed with at
        # least one of this domain's mailboxes still short of
        # `status: 'active'` on `mailboxes/list`.
        'order:not_active_yet',
    }),
    'dmarc': frozenset({
        # No `_dmarc.<domain>` TXT record yet — InboxKit writes this as part
        # of mailbox provisioning; a domain reaching this stage before that
        # finishes has nothing to soften yet.
        'order:dmarc_missing',
    }),
}
ORDER_FLAGS = {
    'check': frozenset(),
    'register': frozenset({
        'order:already_registered',  # a zone already exists for this domain — never re-register (non-refundable)
        'order:dry_run',             # --apply not passed; nothing was sent, this is a preview
    }),
    'zone': frozenset({
        'order:zone_already_ready',  # apex/www A records and the redirect rule already existed
        'order:dry_run',
    }),
    'token': frozenset({
        'order:token_already_covers',  # the scoped token's policy already names this zone
        'order:token_minted_new',      # the PUT-update path was skipped/failed; a fresh token was minted instead
        'order:dry_run',
    }),
    'connect': frozenset({
        'order:already_connected',   # InboxKit already lists this domain as a connected Cloudflare domain
        'order:dry_run',
    }),
    'buy': frozenset({
        'order:already_bought',      # `mailboxes/list` for this domain already carries every planned mailbox
        'order:dry_run',
    }),
    'await': frozenset({'order:dry_run'}),
    'dmarc': frozenset({
        'order:already_p_none',      # the TXT record already carries p=none — nothing to rewrite
        'order:dry_run',
    }),
}


# ---------------------------------------------------------------- retired vocabularies (history only)
# Vocabularies whose tool no longer exists. Each is kept, trimmed to exactly
# the codes committed run reports under tools/ingest/runs/ carry, ONLY so
# those reports still parse against a closed vocabulary (tools/CLAUDE.md,
# the ledger law). Nothing in the codebase emits any of these. Never add a
# code here; delete a set only once no committed report carries it.
#
# `tools.ingest.heyreach --smoke` — the HeyReach API smoke. HeyReach retired
# 2026-09-24 (decisions.md 2026-09-24 17:26); the LinkedIn engine
# (Unipile + Convex, tools/linkedin/, provider unipile) is the only LinkedIn
# path. Kept apart from REASONS/FLAGS for the same reason every other
# per-tool vocabulary above is: test_ledger.test_vocabulary_shape pins
# REASONS' keys to INGEST_STAGES | DISPATCH_STAGES.
HEYREACH_SMOKE_STAGES = ('questions', 'writes')
HEYREACH_SMOKE_REASONS = {
    'questions': frozenset({
        'heyreach:unresolved',      # the live API did not settle this question
        'heyreach:not_attempted',   # a prerequisite failed, or a guardrail forbade the probe
    }),
    'writes': frozenset({
        'heyreach:create_failed',   # the throwaway DRAFT could not be created
    }),
}
HEYREACH_SMOKE_FLAGS = {
    'questions': frozenset({
        'heyreach:doc_only',          # answerable only from docs, never from an API call
        'heyreach:guardrail_blocked', # the only probe that would answer it was forbidden
    }),
    'writes': frozenset(),
}


# ---------------------------------------------------------------- deliverability (2026-09-29)
# `tools.ingest.deliverability` — the weekly READ-ONLY deliverability
# collector. Reproduces context/research/deliverability-audit-2026-09-28.md
# every week: DNS + blocklists per domain, Smartlead warm-up + InboxKit
# bounce data per mailbox, Smartlead campaign analytics + settings. Its own
# closed vocabulary, a `deliv:` prefix, kept out of REASONS/FLAGS for the
# same reason every per-tool vocabulary above is:
# test_ledger.test_vocabulary_shape pins REASONS' keys to INGEST_STAGES |
# DISPATCH_STAGES. A RED finding is a stop, an AMBER finding is a flag;
# thresholds live in fleet_config.json's `deliverability` block, never here.
DELIV_STAGES = ('controls', 'domains', 'mailboxes', 'campaigns')
DELIV_REASONS = {
    'controls': frozenset({
        # A blocklist's control query (Spamhaus DBL `dbltest.com` -> 127.0.1.2,
        # SURBL `test.surbl.org` -> 127.0.0.x, x != 1) did not answer as
        # expected: that list's results this run are "unverified", never "clean".
        'deliv:blocklist_unverified',
    }),
    'domains': frozenset({
        'deliv:dbl_listed',            # Spamhaus DBL answered 127.0.1.x
        'deliv:surbl_listed',          # SURBL multi answered 127.0.0.x, x != 1
        'deliv:mx_wrong',              # MX does not match the platform (google / outlook.com)
        'deliv:spf_missing',           # no `v=spf1` TXT record
        'deliv:spf_multiple',          # more than one `v=spf1` TXT record (a permerror)
        'deliv:dkim_missing',          # Google: no 2048-bit google._domainkey; Microsoft: selector1/2 CNAME missing
        'deliv:dmarc_missing',         # no `v=DMARC1` record at _dmarc
        'deliv:dmarc_multiple',        # more than one DMARC record
        'deliv:dmarc_policy_drift',    # p= differs from expected_dmarc_policy (fleet domains only)
        'deliv:redirect_broken',       # https:// is not a 301 to redirect_to (fleet domains only)
        'deliv:ns_not_cloudflare',     # nameservers are not Cloudflare (fleet domains only)
        # Not in the 2026-09-29 brief; added because the ledger law forbids a
        # stop without a code and a resolver that times out on every retry is
        # a real way this stage fails. Never reported as "missing".
        'deliv:dns_lookup_failed',
    }),
    'mailboxes': frozenset({
        'deliv:emergency_code',        # an emergency bounce code in the window — always red
        'deliv:warmup_blocked',        # Smartlead warmup_details.blocked_reason set
        'deliv:connection_failed',     # is_smtp_success or is_imap_success false
        'deliv:warmup_not_active',     # warmup_details.status != ACTIVE
        'deliv:reputation_low',        # warm-up reputation below the red band
        'deliv:spam_saves_high',       # Smartlead spam-save % above the red band
        'deliv:hard_bounce_high',      # InboxKit hard-bounce % above the red band
        'deliv:inboxkit_critical',     # InboxKit health status `critical`
        'deliv:not_in_inboxkit',       # Smartlead mailbox with no InboxKit inbox
    }),
    'campaigns': frozenset({
        'deliv:campaign_bounce_high',       # week bounce % above the red band
        'deliv:campaign_unsubscribe_high',  # week unsubscribe % above the red band
        'deliv:campaign_settings_drift',    # plain text / ESP matching / tracking differ from expected
    }),
}
DELIV_FLAGS = {
    'controls': frozenset(),
    'domains': frozenset({
        'deliv:brand_dkim_missing',    # brand domain without DKIM: a flag, not a stop
        'deliv:blocklist_unverified',  # this domain's DBL/SURBL answer could not be trusted
    }),
    'mailboxes': frozenset({
        'deliv:reputation_amber',
        'deliv:spam_saves_amber',
        'deliv:hard_bounce_amber',
        'deliv:inboxkit_warning',      # InboxKit health status `warning`
        'deliv:inboxkit_fetch_failed', # an InboxKit call for this mailbox failed after retries
        'deliv:warmup_stats_failed',   # Smartlead /warmup-stats failed; spam saves unknown
        # A classifiable emergency code (5.7.708/5.7.750/5.7.703) generated by
        # a Microsoft region other than the sending mailbox's own, at fewer
        # recipient domains that day than the spread rule: ONE recipient's
        # tenant refused our IP, not our tenant blocked (coordinator, 2026-09-29).
        'deliv:remote_ip_refused',
    }),
    'campaigns': frozenset({
        'deliv:campaign_bounce_amber',
        'deliv:campaign_unsubscribe_amber',
        'deliv:no_campaign_sends',     # the campaign arrived but sent nothing in the window
    }),
}
