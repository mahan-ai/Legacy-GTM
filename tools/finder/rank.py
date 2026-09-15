"""
Station 2 — Rank. The ledger unit here is the PERSON, unlike roster's
account: `stage.arrive(people)` takes the whole roster, one outcome per
person.

Classification (target level, role type -> function) reuses
`tools/ingest/enrich.py` unchanged — same lookup-table-first philosophy, same
Attio option lists, no reason to duplicate it. This station adds the slice
(function/level/approach), the per-account pick with a lane-demand-aware
approach, and the URN -> public-slug resolve that only touches the ~10 picks
per account, never the whole roster (that ordering — rank before resolve —
is the entire reason this station exists before the resolve call, not after
it: resolving every roster row would pay for people nobody picked).

See context/process/02-find-people.md (stations 2-3) and
context/research/data/finder-bakeoff-2026-09-10/e6_urn_resolve.json for the
resolve output shape this station's join is built against.
"""
from __future__ import annotations

import re
import unicodedata

from .models import Person
from ..ingest.enrich import classify, target_level

FUNCTION = {
    'Operations': 'Ops', 'Property Management': 'Ops', 'Executive / Owner': 'Ops',
    'Leasing': 'Leasing', 'Maintenance / Facilities': 'Maintenance',
}
LEVEL_ORDER = ('L4', 'L3', 'L2', 'L1')
_FUNCTION_ORDER = ('Ops', 'Leasing', 'Maintenance')
_LEGAL_SUFFIXES = {
    'llc', 'inc', 'corp', 'co', 'ltd', 'group', 'properties', 'management', 'realty',
}


def _select_approach(level: str, l4_index: int, demand: dict[str, int] | None) -> str:
    """The read-only half of `choose_approach`: which lane this person
    WOULD take, given the counters as they stand right now — never
    mutates `demand`. `rank()` needs this answer before it knows whether
    the person survives the `slice_taken`/`over_account_cap` checks (the
    slice string is built from it), so the spend itself has to wait — see
    `_spend_approach`, called only for a person actually kept."""
    if level != 'L4':
        return 'sales'
    default = 'podcast' if l4_index % 2 == 0 else 'mentorship'
    if demand is None:
        return default
    for lane in ('podcast', 'mentorship'):
        if demand.get(lane, 0) > 0:
            return lane
    return default


def _spend_approach(level: str, approach: str, demand: dict[str, int] | None) -> None:
    """Mutates `demand` in place for a person already assigned `approach`
    by `_select_approach` — called exactly once per person actually
    appended to `picks`, never for one rejected by `rank:slice_taken` or
    `rank:over_account_cap`. Spending a lane counter on a person who is
    then rejected would silently under-fill that lane's demand for the
    rest of the batch (the planner asked for N podcast/mentorship picks;
    only people who are KEPT may count against that N)."""
    if demand is None:
        return
    if level != 'L4':
        if demand.get('sales', 0) > 0:
            demand['sales'] -= 1
        return
    if demand.get(approach, 0) > 0:
        demand[approach] -= 1


def choose_approach(level: str, l4_index: int, demand: dict[str, int] | None) -> str:
    """The approach half of a slice: select (`_select_approach`) then spend
    (`_spend_approach`) in one call — kept as the public, all-in-one entry
    point other callers and tests use.

    No demand: L1-L3 are always 'sales'; L4 alternates 'podcast'/'mentorship'
    by `l4_index % 2` (decisions.md: mentorship is an equal split with
    podcast). With demand: spend the lane counters — in descending priority
    for the level's eligible lanes (L4: podcast then mentorship; L1-L3:
    sales) — decrementing `demand` in place, falling back to the default
    rule the moment a lane's counter hits zero. `demand` is a dict the
    caller already copied; this function mutates it as the spending ledger.
    """
    approach = _select_approach(level, l4_index, demand)
    _spend_approach(level, approach, demand)
    return approach


def _norm(s: str | None) -> str:
    """casefold, strip accents and punctuation — the join key for both the
    name match and the loose company match below."""
    if not s:
        return ''
    s = unicodedata.normalize('NFKD', s)
    s = ''.join(c for c in s if not unicodedata.combining(c))
    return re.sub(r'[^a-z0-9]', '', s.casefold())


def _company_key(name: str | None) -> str:
    if not name:
        return ''
    s = unicodedata.normalize('NFKD', name)
    s = ''.join(c for c in s if not unicodedata.combining(c))
    s = re.sub(r'[^a-z0-9 ]', ' ', s.casefold())
    words = [w for w in s.split() if w not in _LEGAL_SUFFIXES]
    return ''.join(words)


def _company_matches(resolved: str | None, roster_company: str | None,
                      account_name: str | None) -> bool:
    key = _company_key(resolved)
    if not key:
        # Nothing to compare against — never punish a blank as a leaver.
        return True
    return key == _company_key(roster_company) or key == _company_key(account_name)


def rank(people: list[Person], stage, *, apify, demand: dict[str, int] | None,
         picks_per_account: int, budget, config: dict) -> list[Person]:
    stage.arrive(people)

    for person in people:
        person.target_level = target_level(person.job_title)
        person.role_type = classify(person.job_title).role_type
        person.function = FUNCTION.get(person.role_type)

    demand_copy = dict(demand) if demand is not None else None
    l4_index = 0
    level_rank = {lvl: i for i, lvl in enumerate(LEVEL_ORDER)}
    function_rank = {fn: i for i, fn in enumerate(_FUNCTION_ORDER)}

    by_account: dict[str, list[Person]] = {}
    account_order: list[str] = []
    for person in people:
        key = person.account.domain
        if key not in by_account:
            by_account[key] = []
            account_order.append(key)
        by_account[key].append(person)

    picks: list[Person] = []
    # (start, end) into `picks`, per account in `account_order` — the
    # window the profile-resolve join below matches back onto, since the
    # single resolve call concatenates every account's picks in this order.
    account_windows: list[tuple[int, int]] = []

    for key in account_order:
        roster = by_account[key]
        ordered = sorted(
            enumerate(roster),
            key=lambda pair: (
                level_rank.get(pair[1].target_level, len(LEVEL_ORDER)),
                function_rank.get(pair[1].function, len(_FUNCTION_ORDER)),
                pair[0],
            ),
        )
        taken_slices: set[str] = set()
        account_picks = 0
        start = len(picks)

        for _, person in ordered:
            if not person.first_name or not person.last_name:
                stage.stop(person, 'rank:no_name')
                continue
            if person.target_level is None:
                stage.stop(person, 'rank:unclassified_title')
                continue
            if person.function is None:
                stage.stop(person, 'rank:unmapped_function')
                continue

            # No `--demand` file: this run has no lane-demand signal at all,
            # so the approach is UNKNOWN, not a guess. Emitting a lane here
            # (2026-09-15 defect) meant every no-demand run stamped
            # `.../sales` on L1-L4 alike and ingest wrote it to Attio
            # verbatim — a lane the finder never decided. The slice stays
            # two tokens (`function/level`); `account_state.slices_collide`
            # already treats a short slice as colliding with any longer one
            # that shares its prefix, so the taken-slices check below still
            # blocks a second person in the same function+level at this
            # account exactly as it did before.
            if demand_copy is None:
                approach = None
                person.approach = None
                person.slice = f'{person.function}/{person.target_level}'
            else:
                approach = _select_approach(person.target_level, l4_index, demand_copy)
                person.approach = approach
                person.slice = f'{person.function}/{person.target_level}/{approach}'

            if person.slice in taken_slices:
                stage.stop(person, 'rank:slice_taken')
                continue
            if account_picks >= picks_per_account:
                stage.stop(person, 'rank:over_account_cap')
                continue

            # Only now — the person is actually kept — spend the lane
            # counter and advance the L4 alternation. A person rejected by
            # either check above never touches `demand_copy` or `l4_index`.
            # Both are no-ops when there was no demand to begin with.
            if demand_copy is not None:
                _spend_approach(person.target_level, approach, demand_copy)
                if person.target_level == 'L4':
                    l4_index += 1

            taken_slices.add(person.slice)
            account_picks += 1
            picks.append(person)

        account_windows.append((start, len(picks)))

    if not picks:
        return []

    if budget.would_exceed('profile_resolve', len(picks)):
        for person in picks:
            stage.stop(person, 'rank:budget_exceeded')
        return []

    run = apify.run_actor(config['apify']['profile_actor'], {
        'profileIds': [p.urn for p in picks],
        'profileScraperMode': config['apify']['profile_mode'],
    })
    budget.charge('profile_resolve', n=len(picks), usd=run.usd)

    if run.status != 'SUCCEEDED':
        for person in picks:
            stage.flag(person, 'rank:resolve_failed')
        if config.get('drop_on_resolve_failure'):
            for person in picks:
                stage.stop(person, 'rank:resolve_failed')
            return []
        for person in picks:
            stage.pass_on(person)
        return picks

    results: list[Person] = []
    for start, end in account_windows:
        window_people = picks[start:end]
        window_items = run.items[start:end]

        by_name: dict[str, list[int]] = {}
        for idx, item in enumerate(window_items):
            key = _norm(item.get('firstName')) + '|' + _norm(item.get('lastName'))
            by_name.setdefault(key, []).append(idx)

        for local_idx, person in enumerate(window_people):
            key = _norm(person.first_name) + '|' + _norm(person.last_name)
            candidates = by_name.get(key, [])
            item = None
            if len(candidates) == 1:
                item = window_items[candidates[0]]
            elif len(candidates) > 1 and local_idx < len(window_items):
                # Ambiguous name match within the account — fall back to the
                # dataset index, since `profileIds` and the dataset items
                # are positionally aligned for one run.
                item = window_items[local_idx]

            if item is None:
                stage.flag(person, 'rank:slug_unresolved')
                stage.pass_on(person)
                results.append(person)
                continue

            positions = item.get('currentPosition') or []
            resolved_company = positions[0].get('companyName') if positions else None
            if not _company_matches(resolved_company, person.roster_company,
                                     person.account.name):
                stage.stop(person, 'rank:left_company')
                continue

            linkedin_url = item.get('linkedinUrl')
            if not linkedin_url and item.get('publicIdentifier'):
                linkedin_url = f"https://www.linkedin.com/in/{item['publicIdentifier']}"
            person.linkedin = linkedin_url or person.linkedin

            stage.pass_on(person)
            results.append(person)

    return results
