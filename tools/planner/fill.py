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

from . import reasons
from .models import (
    BENCH_MAX_AGE_DAYS, CATCH_ALL_PER_ACCOUNT, LANE_FOR_LEVEL,
    SENDABLE_VERIFICATION, PersonPick, active_from, parse_slice, persona_for,
)

LEVEL_RANK = {'L4': 0, 'L3': 1, 'L2': 2, 'L1': 3}


class LaneBudget:
    """Today's remaining demand per lane (podcast, mentorship, sales,
    content — `decisions.md`; partnerships is dropped). Pure counter, no
    network, no Attio: node 1 builds `planned` from the sheet, this module
    only spends it.
    """

    def __init__(self, planned: dict[str, int]) -> None:
        self._planned = dict(planned)
        self._remaining = dict(planned)

    def take(self, lane: str) -> bool:
        """Decrement `lane` and return True, or return False at 0 without
        moving anything negative — a lane never listed in `planned` reads
        as already exhausted (0 remaining), never as unlimited."""
        if self._remaining.get(lane, 0) <= 0:
            return False
        self._remaining[lane] -= 1
        return True

    def remaining(self) -> dict[str, int]:
        return dict(self._remaining)

    def spent(self) -> dict[str, int]:
        return {lane: self._planned.get(lane, 0) - self._remaining.get(lane, 0)
                for lane in self._planned}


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


def derive_slice(person: dict, budget, taken_slices: list[str] = ()
                 ) -> tuple[str | None, str | None, str | None]:
    """(function, level, approach) for a person with no slice on record, or
    with a baked-in approach not even valid for their level (the re-lane
    path in `fill_account`). Function from role_type through enrich's
    FUNCTION table; an L4 with no usable role_type is an owner and reads
    as Ops.

    Approach is this plan's decision, never the record's: the first lane
    valid for the level (LANE_FOR_LEVEL order) that BOTH has demand left
    AND does not collide (`account_state.slices_collide`) with a slice
    already taken at this account. Two never-worked people at the same
    account must land on two different lanes when the level offers more
    than one — picking "first with demand" alone, with no view of what a
    sibling at the same account already holds, collapsed both Ops/L2
    people onto `Ops/L2/sales` and let the second die `fill:slice_taken`
    even though `Ops/L2/content` was free. When every lane with demand
    collides, fall back to the first lane with demand regardless, so the
    row goes on to stop honestly as `fill:slice_taken` rather than being
    silently reassigned again. When no lane has demand at all, fall back
    to the first valid lane for the level, so the row stops as
    `fill:no_lane_demand` rather than `fill:no_slice`. Pure —
    `taken_slices` is a plain list of strings, no Attio, no network."""
    level = Attio.value(person, 'target_level')
    role = Attio.value(person, 'role_type')
    function = ROLE_FUNCTION.get(role) if role else None
    if not function and level == 'L4':
        function = 'Ops'
    lanes = LANE_FOR_LEVEL.get(level, ())
    remaining = budget.remaining()
    demand_lanes = [lane for lane in lanes if remaining.get(lane, 0) > 0]

    def collides(lane: str) -> bool:
        candidate = f'{function}/{level}/{lane}'
        return any(slices_collide(candidate, taken) for taken in taken_slices)

    approach = next((lane for lane in demand_lanes if not collides(lane)), None)
    if approach is None:
        approach = demand_lanes[0] if demand_lanes else (lanes[0] if lanes else None)
    return function, level, approach


def fill_account(account, budget: LaneBudget, stage, *, today: date
                 ) -> tuple[list[PersonPick], list[dict]]:
    """(picks, reverify_candidates). Node 4.

    State carried across the account: `taken_slices` seeded from
    `account.view.active_slices` (a live person still holds their slice —
    it is not up for grabs), `taken` seeded from the count of already-active
    people, `catch_all_used` starting at 0 (the cap is per CYCLE, and this
    cycle hasn't sent anyone yet).

    `reasons.FILL_PRECEDENCE` is the order below, first match wins:

      1. suppressed (`do_not_contact`, or an unreachable `contact_status`)
      2. no `email_addresses` entry
      3. `email_verification` not sendable (this is where a BLANK
         verification lands too — never treated as sendable)
      4. `slice` blank, or `parse_slice` gives no approach/level/function
      5. the slice's approach isn't valid for the person's level — the lane
         IS the slice's approach token, this only validates it, it never
         reassigns a person to a different lane
      6. the slice collides with one already taken at this account
      7. the account is already at `ACCOUNT_CAP`
      8. Catch-all and this account already used its one Catch-all slot
         this cycle
      9. the bench is stale — no `verified_on`, or verified more than
         `BENCH_MAX_AGE_DAYS` ago. HELD out of this cycle, consumes no
         demand (`decisions.md`'s $0.002 re-verify runs before dispatch,
         and holding is the only way to guarantee that without this module
         being able to verify anything itself) — and appended to
         `reverify_candidates` for `tools/finder`'s verify station.
     10. the lane has no demand left today

    Anyone who clears all ten becomes a pick: the account's running state
    advances, and a Catch-all pick also gets `fill:catch_all_used` as a
    flag (never a stop — the person still goes out).
    """
    assert reasons.FILL_PRECEDENCE[0] == 'fill:person_suppressed'  # keeps this in lockstep with reasons.py

    people = candidates(account)
    stage.arrive(people)

    taken_slices: list[str] = list(account.view.active_slices)
    taken = len(account.view.active_person_ids)
    catch_all_used = 0

    picks: list[PersonPick] = []
    reverify_candidates: list[dict] = []

    for person in people:
        rid = Attio.record_id(person)

        if (Attio.value(person, 'do_not_contact') is True
                or Attio.value(person, 'contact_status') in account_state.UNREACHABLE_CONTACT_STATUS):
            stage.stop(rid, 'fill:person_suppressed')
            continue

        email_entries = (person.get('values') or {}).get('email_addresses') or []
        if not email_entries:
            stage.stop(rid, 'fill:no_email')
            continue

        verification = Attio.value(person, 'email_verification')
        if verification not in SENDABLE_VERIFICATION:
            stage.stop(rid, 'fill:not_verified')
            continue

        slice_value = Attio.value(person, 'slice')
        function, level, approach = parse_slice(slice_value)
        derived = False
        worked = bool(tried_use_cases(rid, account.enrollments))
        if (slice_value and function and level and not worked
                and approach not in LANE_FOR_LEVEL.get(level, ())):
            # A slice on record only means "this is the lane they are worked
            # in" once they have been worked. Before that it is whatever the
            # source baked in — the finder and ingest wrote `.../sales` on
            # all 460 people of 2026-09-15, L1 and L4 included, which would
            # have benched every content, podcast and mentorship candidate as
            # fill:lane_mismatch. Function and level stand; the lane is this
            # plan's decision, from demand and from the slices already taken
            # at this account (`derive_slice`, collision-aware since
            # 2026-09-15), and is written back under --apply, but ONLY when
            # the baked approach is not even valid for this level — an
            # unworked person whose baked approach already fits their level
            # (an L4 already reading podcast, say) keeps it as is, even if it
            # happens to collide with a sibling's: this fold only fires on an
            # approach that was never valid to begin with, never on one that
            # merely collides.
            _f, _l, chosen = derive_slice(person, budget, taken_slices)
            if chosen and chosen != approach:
                approach = chosen
                slice_value = f'{function}/{level}/{approach}'
                derived = True
        if not slice_value:
            # The bench was never worked, so nobody wrote a slice: 0 of
            # 2,174 people at ICP accounts carried one on 2026-09-15. The
            # slice is function × level × approach; the first two are facts
            # on the record (role_type via enrich's FUNCTION table,
            # target_level), the approach is THIS plan's decision — the
            # first lane valid for the level that still has demand AND does
            # not collide with a slice already taken at this account
            # (`derive_slice`), falling back to the first lane with demand
            # regardless when every valid lane collides, so the row then
            # stops honestly as fill:slice_taken. The derived slice is
            # flagged, carried on the pick, and written to the person under
            # --apply (run.py), so tomorrow reads it back.
            function, level, approach = derive_slice(person, budget, taken_slices)
            if function and level and approach:
                slice_value = f'{function}/{level}/{approach}'
                derived = True
        if not slice_value or not (function and level and approach):
            stage.stop(rid, 'fill:no_slice')
            continue

        if approach not in LANE_FOR_LEVEL.get(level, ()):
            stage.stop(rid, 'fill:lane_mismatch')
            continue

        if any(account_state.slices_collide(slice_value, taken_slice)
               for taken_slice in taken_slices):
            stage.stop(rid, 'fill:slice_taken')
            continue

        if taken >= account_state.ACCOUNT_CAP:
            stage.stop(rid, 'fill:account_cap')
            continue

        if verification == 'Catch-all' and catch_all_used >= CATCH_ALL_PER_ACCOUNT:
            stage.stop(rid, 'fill:catch_all_cap')
            continue

        verified_on = active_from(person, 'email_verification')
        if verified_on is None or (today - verified_on).days > BENCH_MAX_AGE_DAYS:
            stage.stop(rid, 'fill:bench_stale')
            reverify_candidates.append({
                'record_id': rid,
                'name': Attio.value(person, 'name'),
                'email': email_entries[0].get('email_address'),
                'account_id': account.record_id,
                'verification': verification,
                'verified_on': verified_on.isoformat() if verified_on else None,
            })
            continue

        if not budget.take(approach):
            stage.stop(rid, 'fill:no_lane_demand')
            continue

        stage.pass_on(rid)
        taken += 1
        taken_slices.append(slice_value)
        if verification == 'Catch-all':
            catch_all_used += 1
            stage.flag(rid, 'fill:catch_all_used')
        if derived:
            stage.flag(rid, 'fill:slice_derived')

        picks.append(PersonPick(
            record_id=rid,
            account_id=account.record_id,
            name=Attio.value(person, 'name'),
            email=email_entries[0].get('email_address'),
            verification=verification,
            verified_on=verified_on,
            slice=slice_value,
            function=function,
            level=level,
            persona=persona_for(level, function),
            employee_range=account.employee_range,
            sub_niches=account.sub_niches,
            lane=approach,
            tried_use_cases=tried_use_cases(rid, account.enrollments),
            person=person,
            company=account.company,
            slice_derived=derived,
        ))

    return picks, reverify_candidates


def fill(accounts: list, budget: LaneBudget, stage, *, today: date
        ) -> tuple[list[PersonPick], list[dict]]:
    """`fill_account` over the accounts in pick order, accumulating both
    lists — one shared `budget` and one shared `stage` so lane demand and
    the ledger both carry state across the whole batch."""
    all_picks: list[PersonPick] = []
    all_reverify: list[dict] = []
    for account in accounts:
        picks, reverify_candidates = fill_account(account, budget, stage, today=today)
        all_picks.extend(picks)
        all_reverify.extend(reverify_candidates)
    return all_picks, all_reverify
