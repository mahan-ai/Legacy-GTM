"""
tools/planner/fill.py — node 4, `context/process/04-decision-layer.md`.

Turns one picked account's roster into up to `account_state.ACCOUNT_CAP`
people, each in a distinct slice, spending the day's lane demand as it goes.
`reasons.FILL_PRECEDENCE` is the closed order this module implements —
first match wins, so a person lands in exactly one bucket. The order is
deliberately front-loaded with cheap, per-person facts (suppressed, no
email, not verified, no slice, wrong lane) before it ever touches
per-account state (slice collision, cap) or spend (catch-all cap, lane
budget), so a bad record never gets credit for consuming demand it was
never going to use.

Every candidate ARRIVES at `stage` — the ledger law applies to people here
exactly as it does in `tools/ingest`.
"""
from __future__ import annotations

from datetime import date

from tools.ingest.account_state import slices_collide
from tools.ingest.attio import Attio
from tools.ingest import account_state
from tools.ingest.dispatch import use_case_token
from tools.ingest.enrich import FUNCTION as ROLE_FUNCTION

from . import reasons, route
from .models import (
    BENCH_MAX_AGE_DAYS, CATCH_ALL_PER_ACCOUNT, CHANNEL_WINDOW_DAYS, CHANNELS,
    LANE_FOR_LEVEL, LINKEDIN, LINKEDIN_ACCOUNT_CAP, NO_ROUTE, SENDABLE_VERIFICATION,
    PersonPick, active_from, lane_key, parse_slice, persona_for,
)

LEVEL_RANK = {'L4': 0, 'L3': 1, 'L2': 2, 'L1': 3}


class LaneBudget:
    """Today's remaining demand, keyed by `models.lane_key(channel, lane)`
    — never a bare lane string (Email 'podcast' and LinkedIn 'podcast' are
    two lanes with two separate budgets). Pure counter, no network, no
    Attio: node 1 builds `planned` from the sheet (already lane_key-keyed),
    this module only spends it.
    """

    def __init__(self, planned: dict[str, int]) -> None:
        self._planned = dict(planned)
        self._remaining = dict(planned)

    def take(self, channel: str, lane: str) -> bool:
        """Decrement `(channel, lane)` and return True, or return False at
        0 without moving anything negative — a (channel, lane) never
        listed in `planned` reads as already exhausted (0 remaining),
        never as unlimited."""
        key = lane_key(channel, lane)
        if self._remaining.get(key, 0) <= 0:
            return False
        self._remaining[key] -= 1
        return True

    def remaining(self) -> dict[str, int]:
        return dict(self._remaining)

    def spent(self) -> dict[str, int]:
        return {key: self._planned.get(key, 0) - self._remaining.get(key, 0)
                for key in self._planned}


def tried_use_cases(person_id: str, enrollments: list[dict]) -> frozenset[str]:
    """Every `use_case_token` this person has already been through, read
    off enrollment rows whose `person` reference targets them. Lowercased,
    Nones dropped — a Close-era enrollment with no slash in its campaign
    name can't block anything (`dispatch.use_case_token`'s own docstring).

    An enrollment at `account_state.NEVER_SENT_OUTCOME` ('Never sent') is
    skipped entirely — dispatch wrote the row before its provider push
    failed, so no email for that use case ever went out
    (`tools.ingest.account_state`'s module docstring, 2026-09-16 addition).
    Counting it as tried would permanently exhaust a use case nobody was
    ever actually sent; the same fact `account_state.account_view` already
    applies when deriving a company's state, so `pick.tried_use_cases`
    stays consistent with it end to end (`route.route_picks` is the only
    reader)."""
    tokens: set[str] = set()
    for enrollment in enrollments:
        if Attio.value(enrollment, 'outcome') == account_state.NEVER_SENT_OUTCOME:
            continue
        targets = [entry.get('target_record_id')
                   for entry in (enrollment.get('values') or {}).get('person') or []]
        if person_id not in targets:
            continue
        token = use_case_token(Attio.value(enrollment, 'campaign_name'))
        if token:
            tokens.add(token.lower())
    return frozenset(tokens)


def candidates(account) -> list[dict]:
    """The account's person records in deterministic fill order: highest
    level first (L4 to podcast/mentorship, then L3, then L2, then L1),
    Verified before Catch-all, freshest verification first, record id as
    the final tie-break so the order never depends on Attio's own paging."""
    def key(person: dict):
        level = Attio.value(person, 'target_level')
        verified_rank = 0 if Attio.value(person, 'email_verification') == 'Verified' else 1
        verified_at = active_from(person, 'email_verification') or date.min
        return (LEVEL_RANK.get(level, 9), verified_rank, -verified_at.toordinal(),
                Attio.record_id(person))
    return sorted(account.people, key=key)


def choose_slice(function: str | None, level: str | None, budget, taken_slices,
                 rows, size: str | None, sub_niches: tuple[str, ...], *,
                 lanes: tuple[str, ...] | None = None) -> tuple[str | None, str | None]:
    """(approach, channel) — the one place a lane AND a channel are chosen
    together (2026-09-16). Pass `lanes=(approach,)` to keep an
    already-valid baked approach fixed while only a channel is still
    undecided; omit `lanes` to derive the approach fresh from
    `LANE_FOR_LEVEL[level]` (the blank-slice and invalid-approach paths).

    Build the ordered pair list `[(lane, ch) for lane in lanes for ch in
    CHANNELS]` and keep only pairs that (a) have budget left
    (`models.lane_key(ch, lane)`) and (b) are `route.routable` against
    `rows` — `rows` falsy (no tab wired through, the unit-test path) reads
    as "not checked", every pair passes that half, matching
    `accounts._has_routable_row`'s own convention. Prefer, among the
    survivors, the first that does not collide with `taken_slices` (a
    LANE property, channel-independent); fall back to the first survivor
    when every one collides. This single rule is what lets the sheet switch
    a whole channel off with zero special-casing: when no row of a channel
    has Status Live (Planning or Archived never route), no pair on that
    channel is ever routable and every pick lands on the other one.

    When NOTHING survives (no (lane, channel) pair has both budget and a
    routable row), the two ways that can happen are NOT the same and must
    not be handled the same way:

    - Every pair is also out of budget: falling through is safe (`budget.
      take` can only fail), so fall back to the first candidate lane with
      the default channel (`CHANNELS[0]`, Email) and let the row stop
      HONESTLY downstream as `fill:no_lane_demand`.
    - At least one pair still has budget (e.g. no Email row is Live, so
      Email is never routable, but the Email lane still carries P on the
      sheet): falling through here would let
      `budget.take` actually SUCCEED and spend that demand — and an
      account-cap slot — on a pick nothing can ever route. Return
      `models.NO_ROUTE` as the channel instead, so `fill_account` reads it
      as a sentinel and stops the row immediately as `fill:no_route`,
      before it touches budget or a slot (2026-09-17 fix — see
      `models.NO_ROUTE`'s own docstring for the incident this closes).
    """
    candidate_lanes = lanes if lanes is not None else LANE_FOR_LEVEL.get(level, ())
    if not candidate_lanes:
        return None, None

    remaining = budget.remaining()

    def has_budget(lane: str, ch: str) -> bool:
        return remaining.get(lane_key(ch, lane), 0) > 0

    def is_routable(lane: str, ch: str) -> bool:
        if not rows:
            return True
        # Deliberately NOT the L1-content-folds-to-L2 rule
        # `route.slice_key` applies to a real pick at route time: today's
        # LinkedIn content row is L2-only by design (11-linkedin-heyreach.
        # md's 8 campaigns), and folding here would make an L1 candidate
        # read as routable on LinkedIn before that's actually a real
        # campaign for them — conservative (an L1 candidate might fall
        # back to Email content or stop honestly instead of finding a
        # LinkedIn slot that doesn't really exist for their level yet),
        # never permissive.
        key = route.SliceKey(approach=lane, function=function, level=level,
                             persona=persona_for(level, function), size=size, channel=ch)
        return route.routable(rows, key, sub_niches)

    pairs = [(lane, ch) for lane in candidate_lanes for ch in CHANNELS]
    survivors = [(lane, ch) for lane, ch in pairs if has_budget(lane, ch) and is_routable(lane, ch)]
    if not survivors:
        if any(has_budget(lane, ch) for lane, ch in pairs):
            return candidate_lanes[0], NO_ROUTE
        return candidate_lanes[0], CHANNELS[0]

    def collides(lane: str) -> bool:
        candidate = f'{function}/{level}/{lane}'
        return any(slices_collide(candidate, taken) for taken in taken_slices)

    non_colliding = [p for p in survivors if not collides(p[0])]
    ordered = non_colliding + [p for p in survivors if collides(p[0])]
    return ordered[0]


def derive_slice(person: dict, budget, taken_slices: list[str] = (), *,
                 rows=None, account=None
                 ) -> tuple[str | None, str | None, str | None, str | None]:
    """(function, level, approach, channel) for a person with no slice on
    record, or with a baked-in approach not even valid for their level (the
    re-lane path in `fill_account`). Function from role_type through
    enrich's FUNCTION table; an L4 with no usable role_type is an owner and
    reads as Ops.

    Approach AND channel are this plan's decision, never the record's —
    `choose_slice` (above) does the actual work, over every lane valid for
    the level and both channels at once. Pure — `taken_slices` is a plain
    list of strings, `rows`/`account` are read-only, no Attio write, no
    network."""
    level = Attio.value(person, 'target_level')
    role = Attio.value(person, 'role_type')
    function = ROLE_FUNCTION.get(role) if role else None
    if not function and level == 'L4':
        function = 'Ops'
    size = account.employee_range if account is not None else None
    sub_niches = account.sub_niches if account is not None else ()
    approach, channel = choose_slice(function, level, budget, taken_slices, rows,
                                     size, sub_niches)
    return function, level, approach, channel


def other_channel_open(person_id: str, enrollments, channel: str, today: date) -> bool:
    """True when `person_id` has any enrollment (from `account.enrollments`,
    matched on the `person` reference) whose `channel` differs from the
    chosen `channel`, whose `outcome` is not
    `account_state.NEVER_SENT_OUTCOME`, and whose `enrolled_date` is within
    `models.CHANNEL_WINDOW_DAYS` days of `today` — decisions.md's "one
    channel per person per 14 days." A pure, unit-testable helper: no
    Attio, no network.

    An enrollment with no `channel` value at all (every enrollment written
    before this package) reads as `'Email'`, the same default every other
    part of this package gives a missing channel — never as "unknown",
    which would make it invisible to this check."""
    for enr in enrollments:
        targets = [e.get('target_record_id')
                  for e in (enr.get('values') or {}).get('person') or []]
        if person_id not in targets:
            continue
        enr_channel = Attio.value(enr, 'channel') or 'Email'
        if enr_channel == channel:
            continue
        if Attio.value(enr, 'outcome') == account_state.NEVER_SENT_OUTCOME:
            continue
        enrolled = account_state.as_date(Attio.value(enr, 'enrolled_date'))
        if enrolled is None or (today - enrolled).days > CHANNEL_WINDOW_DAYS:
            continue
        return True
    return False


def linkedin_active(account, today: date) -> int:
    """The number of DISTINCT people at `account` with a LinkedIn
    enrollment inside the `models.CHANNEL_WINDOW_DAYS` window and a
    non-`Never sent` outcome — the LinkedIn half of the per-account cap
    (`models.LINKEDIN_ACCOUNT_CAP`, 2 per 14 days).

    Note: the Email side of the cap (`account.view.active_person_ids`,
    `tools.ingest.account_state.AccountView`) is CHANNEL-BLIND — it counts
    every recently-active person regardless of channel, `tools/ingest/
    account_state.py` being out of this package's file list — so the Email
    seed also counts LinkedIn-active people. That is conservative, never
    permissive: it can only make the Email cap bind a LITTLE early, never
    let either cap bind late."""
    ids: set[str] = set()
    for enr in account.enrollments:
        if Attio.value(enr, 'outcome') == account_state.NEVER_SENT_OUTCOME:
            continue
        if (Attio.value(enr, 'channel') or 'Email') != LINKEDIN:
            continue
        enrolled = account_state.as_date(Attio.value(enr, 'enrolled_date'))
        if enrolled is None or (today - enrolled).days > CHANNEL_WINDOW_DAYS:
            continue
        for pid in (e.get('target_record_id')
                   for e in (enr.get('values') or {}).get('person') or []):
            if pid:
                ids.add(pid)
    return len(ids)


def fill_account(account, budget: LaneBudget, stage, *, today: date,
                 rows: list | None = None
                 ) -> tuple[list[PersonPick], list[dict]]:
    """(picks, reverify_candidates). Node 4.

    `rows` is the SAME `sheet.read_campaigns` list `run.plan` already
    holds — this module never reads the sheet itself. `None` (the
    default, kept for every caller that doesn't wire the tab through, e.g.
    a unit test) means "not checked": every (lane, channel) pair reads as
    routable, matching `accounts._has_routable_row`'s own convention — this
    gate is additive, never the reason an unwired caller starts filling
    nothing at all.

    State carried across the account: `taken_slices` seeded from
    `account.view.active_slices` (a live person still holds their slice —
    it is not up for grabs, on EITHER channel: distinct slices stay shared
    across channels, decisions.md — one podcast person per account
    whatever the channel), `taken` seeded PER CHANNEL from the count of
    already-active people (`{'Email': ..., 'LinkedIn': ...}`, see
    `linkedin_active`'s own docstring for why the Email seed is
    conservative), `catch_all_used` starting at 0 (the cap is per CYCLE,
    Email only, and this cycle hasn't sent anyone yet).

    `reasons.FILL_PRECEDENCE` is the order below, first match wins — moved
    2026-09-16 so the lane (and therefore the channel) is chosen BEFORE
    reachability is even asked (`reasons.py`'s own module comment has the
    full reasoning):

      1. suppressed (`do_not_contact`, or an unreachable `contact_status`)
      2. `slice` blank and underivable, or `parse_slice` gives no
         approach/level/function
      3. the slice's approach isn't valid for the person's level — the lane
         IS the slice's approach token, this only validates it, it never
         reassigns a person to a different lane
      4. no (lane, channel) pair for this slice is both budgeted AND
         routable, yet at least one still has budget — `choose_slice`
         signals this with `models.NO_ROUTE` rather than defaulting to
         Email, so the row stops here instead of spending that budget and
         an account-cap slot on a pick nothing can ever route
         (2026-09-17 fix)
      5. Email chosen, no `email_addresses` entry
      6. Email chosen, `email_verification` not sendable (a BLANK
         verification lands here too — never treated as sendable)
      7. LinkedIn chosen, `Attio.value(person, 'linkedin')` is empty
      8. the person has an OPEN enrollment on the OTHER channel inside the
         14-day window (`other_channel_open`) — one channel per person
      9. the slice collides with one already taken at this account
         (channel-blind — the same slice on either channel still collides)
     10. the account is already at the CHOSEN CHANNEL's cap (4 Email, 2
         LinkedIn — `models.LINKEDIN_ACCOUNT_CAP`)
     11. Email only: Catch-all and this account already used its one
         Catch-all slot this cycle
     12. Email only: the bench is stale — no `verified_on`, or verified
         more than `BENCH_MAX_AGE_DAYS` ago. HELD out of this cycle,
         consumes no demand, and appended to `reverify_candidates` for
         `tools/finder`'s verify station. A LinkedIn pick needs no
         verified email at all, so this check never applies to one.
     13. the (channel, lane) has no demand left today — the honest
         no-survivor case (2. above), where every pair was ALSO out of
         budget, still lands here rather than at 4.

    Anyone who clears all thirteen becomes a pick: the account's running
    state advances, and an Email Catch-all pick also gets
    `fill:catch_all_used` as a flag (never a stop — the person still goes
    out).
    """
    assert reasons.FILL_PRECEDENCE[0] == 'fill:person_suppressed'  # keeps this in lockstep with reasons.py

    people = candidates(account)
    stage.arrive(people)

    taken_slices: list[str] = list(account.view.active_slices)
    taken: dict[str, int] = {
        'Email': len(account.view.active_person_ids),
        LINKEDIN: linkedin_active(account, today),
    }
    caps = {'Email': account_state.ACCOUNT_CAP, LINKEDIN: LINKEDIN_ACCOUNT_CAP}
    catch_all_used = 0

    picks: list[PersonPick] = []
    reverify_candidates: list[dict] = []

    for person in people:
        rid = Attio.record_id(person)

        if (Attio.value(person, 'do_not_contact') is True
                or Attio.value(person, 'contact_status') in account_state.UNREACHABLE_CONTACT_STATUS):
            stage.stop(rid, 'fill:person_suppressed')
            continue

        slice_value = Attio.value(person, 'slice')
        function, level, approach = parse_slice(slice_value)
        derived = False
        channel: str | None = None
        worked = bool(tried_use_cases(rid, account.enrollments))
        if (slice_value and function and level and not worked
                and approach not in LANE_FOR_LEVEL.get(level, ())):
            # A slice on record only means "this is the lane they are worked
            # in" once they have been worked. Before that it is whatever the
            # source baked in — the finder and ingest wrote `.../sales` on
            # all 460 people of 2026-09-15, L1 and L4 included, which would
            # have benched every content, podcast and mentorship candidate as
            # fill:lane_mismatch. Function and level stand; the lane AND
            # channel are this plan's decision, from demand, routability and
            # the slices already taken at this account (`derive_slice`,
            # collision-aware since 2026-09-15), and the lane is written
            # back under --apply, but ONLY when the baked approach is not
            # even valid for this level — an unworked person whose baked
            # approach already fits their level (an L4 already reading
            # podcast, say) keeps it as is, even if it happens to collide
            # with a sibling's: this fold only fires on an approach that was
            # never valid to begin with, never on one that merely collides.
            _f, _l, chosen_lane, chosen_channel = derive_slice(
                person, budget, taken_slices, rows=rows, account=account)
            if chosen_lane and chosen_lane != approach:
                approach = chosen_lane
                slice_value = f'{function}/{level}/{approach}'
                derived = True
                channel = chosen_channel
        if not slice_value:
            # The bench was never worked, so nobody wrote a slice: 0 of
            # 2,174 people at ICP accounts carried one on 2026-09-15. The
            # slice is function × level × approach; the first two are facts
            # on the record (role_type via enrich's FUNCTION table,
            # target_level), the approach AND channel are THIS plan's
            # decision — the first (lane, channel) pair valid for the level
            # that still has demand, is routable, and does not collide with
            # a slice already taken at this account (`derive_slice`),
            # falling back to the first lane with demand regardless when
            # every valid lane collides, so the row then stops honestly as
            # fill:slice_taken. The derived slice is flagged, carried on
            # the pick, and written to the person under --apply (run.py),
            # so tomorrow reads it back.
            function, level, approach, channel = derive_slice(
                person, budget, taken_slices, rows=rows, account=account)
            if function and level and approach:
                slice_value = f'{function}/{level}/{approach}'
                derived = True
        if not slice_value or not (function and level and approach):
            stage.stop(rid, 'fill:no_slice')
            continue

        if approach not in LANE_FOR_LEVEL.get(level, ()):
            stage.stop(rid, 'fill:lane_mismatch')
            continue

        if channel is None:
            # The approach was already valid on the record (baked or
            # worked) — channel still needs deciding for THIS pick.
            # `lanes=(approach,)` keeps the lane fixed and only searches
            # the channel dimension.
            _approach, channel = choose_slice(
                function, level, budget, taken_slices, rows,
                account.employee_range, account.sub_niches, lanes=(approach,))

        if channel == NO_ROUTE:
            # `choose_slice` found budget somewhere for this slice but no
            # routable destination for any of it — stop here, before
            # reachability, collision, cap or budget are even checked, so
            # this candidate never spends demand or an account-cap slot on
            # a pick that could only ever die downstream as
            # `route:no_live_row` / `route:channel_mismatch` (2026-09-17
            # fix; see `models.NO_ROUTE`'s docstring for the incident).
            stage.stop(rid, 'fill:no_route')
            continue

        email_entries = (person.get('values') or {}).get('email_addresses') or []
        verification = Attio.value(person, 'email_verification')

        if channel == LINKEDIN:
            if not Attio.value(person, 'linkedin'):
                stage.stop(rid, 'fill:no_linkedin_url')
                continue
        else:
            if not email_entries:
                stage.stop(rid, 'fill:no_email')
                continue
            if verification not in SENDABLE_VERIFICATION:
                stage.stop(rid, 'fill:not_verified')
                continue

        if other_channel_open(rid, account.enrollments, channel, today):
            stage.stop(rid, 'fill:channel_busy')
            continue

        if any(account_state.slices_collide(slice_value, taken_slice)
               for taken_slice in taken_slices):
            stage.stop(rid, 'fill:slice_taken')
            continue

        if taken.get(channel, 0) >= caps.get(channel, 0):
            stage.stop(rid, 'fill:account_cap')
            continue

        if (channel != LINKEDIN and verification == 'Catch-all'
                and catch_all_used >= CATCH_ALL_PER_ACCOUNT):
            stage.stop(rid, 'fill:catch_all_cap')
            continue

        verified_on = active_from(person, 'email_verification')
        if channel != LINKEDIN:
            if verified_on is None or (today - verified_on).days > BENCH_MAX_AGE_DAYS:
                stage.stop(rid, 'fill:bench_stale')
                reverify_candidates.append({
                    'record_id': rid,
                    'name': Attio.value(person, 'name'),
                    'email': email_entries[0].get('email_address') if email_entries else None,
                    'account_id': account.record_id,
                    'verification': verification,
                    'verified_on': verified_on.isoformat() if verified_on else None,
                })
                continue

        if not budget.take(channel, approach):
            stage.stop(rid, 'fill:no_lane_demand')
            continue

        stage.pass_on(rid)
        taken[channel] = taken.get(channel, 0) + 1
        taken_slices.append(slice_value)
        if channel != LINKEDIN and verification == 'Catch-all':
            catch_all_used += 1
            stage.flag(rid, 'fill:catch_all_used')
        if derived:
            stage.flag(rid, 'fill:slice_derived')

        picks.append(PersonPick(
            record_id=rid,
            account_id=account.record_id,
            name=Attio.value(person, 'name'),
            email=(email_entries[0].get('email_address') if email_entries else ''),
            verification=verification,
            verified_on=verified_on,
            slice=slice_value,
            function=function,
            level=level,
            persona=persona_for(level, function),
            employee_range=account.employee_range,
            sub_niches=account.sub_niches,
            lane=approach,
            channel=channel,
            linkedin=Attio.value(person, 'linkedin'),
            tried_use_cases=tried_use_cases(rid, account.enrollments),
            person=person,
            company=account.company,
            slice_derived=derived,
        ))

    return picks, reverify_candidates


def fill(accounts: list, budget: LaneBudget, stage, *, today: date,
        rows: list | None = None
        ) -> tuple[list[PersonPick], list[dict]]:
    """`fill_account` over the accounts in pick order, accumulating both
    lists — one shared `budget` and one shared `stage` so lane demand and
    the ledger both carry state across the whole batch. `rows` passes
    straight through to every `fill_account` call — see that function's
    own docstring for what `None` means."""
    all_picks: list[PersonPick] = []
    all_reverify: list[dict] = []
    for account in accounts:
        picks, reverify_candidates = fill_account(account, budget, stage, today=today, rows=rows)
        all_picks.extend(picks)
        all_reverify.extend(reverify_candidates)
    return all_picks, all_reverify
