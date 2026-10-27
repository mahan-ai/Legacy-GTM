"""
tools/planner/pairs.py — fit and assignment for the sales hook x magnet lane
(loops/sales-hook-magnet, CONTEXT.md §3.6; PRD F7, F8).

Pure, stdlib, and imports nothing from this repo but the standard library:
not `outreach_copy`, not `models`, not `allocate`. `cfg` (an `outreach_copy.
OutreachCopy`), `rows` (planner `CampaignRow`s) and `facts` are all duck
typed — this module reads attributes off them (`cfg.live_pairs(level)`,
`cfg.hook(id)`, `hook.signal`, `row.channel`, ...) and never imports the
classes that define them. `tools/ingest/outreach_copy.py` (W1) is built in
parallel and is not on this branch yet; this module is written against its
§3.4 contract so it needs no change once that module merges. `MAGNET_USE_CASE`
below is a copy of `models.MAGNET_USE_CASE` (itself a copy of `sales_send.
MAGNET_TOKEN`) for exactly that reason — never an import, the same pattern
`models.ACCOUNT_FACT_NAMES` already sets.

What this module answers:

  - `fit(cfg, level, facts, tried_magnets, today)` — of this level's Live
    hook x magnet pairs, which ones this person could be sent right now,
    given what research knows about their account (`facts`) and what
    they've already been sent (`tried_magnets`). A family (listing, hiring)
    whose category fact was never researched is "unknown" — its pairs are
    withheld, not treated as a fit failure, so a batch that hasn't
    researched a signal yet reads as "wait for research" rather than
    "nothing fits" (the caller's `email1:pair_partial` flag).
  - `assign(items)` — one (hook, magnet) per person, best-first: colleague
    variety (two people at one account prefer different hooks, then
    different magnets), then an even split across the group's options, then
    a stable hash tie-break. The grouping and the tie-break are computed
    from each item's own `record_id`/`account_id`, never from the position
    `items` arrives in, so the result does not depend on the caller's
    order.
  - `preflight_gaps(cfg, rows)` — the pairs preflight `pick.py` runs before
    any spend: every Live magnet row's target levels must have a
    no-signal-needed ("always") pair to fall back on, or the round refuses
    before anyone is found.
  - `pair_label(cfg, h, m)` — the one human-readable rendering of a pair,
    for reports and the `Pair:` header line.
"""
from __future__ import annotations

import hashlib
from dataclasses import dataclass
from datetime import date, timedelta
from typing import Mapping, Sequence

# A copy of `tools.ingest.sales_send.MAGNET_TOKEN` / `models.MAGNET_USE_CASE`
# (CONTEXT.md §3.1): never an import, so this module never needs either
# module to exist. `test_pairs.py` test 10
# (test_magnet_use_case_matches_sales_send_when_merged) pins all three equal
# (the `sales_send` half once that module merges — it does work against
# W4's `sales_send.py`).
MAGNET_USE_CASE = 'magnet'

# The two signal families a hook can require research for (§3.5); 'none'
# needs no family and is always met.
_LISTING = 'listing'
_HIRING = 'hiring'


@dataclass(frozen=True)
class Fit:
    """`options`: every (hook_id, magnet_id) this person could be sent right
    now, sorted by hook id then magnet id. `unknown`: signal families
    (`'listing'`, `'hiring'`) a Live pair needed whose category fact was
    never researched for this account — withheld, not failed. `why`: one
    line for a report or a stop detail."""
    options: tuple[tuple[str, str], ...]
    unknown: tuple[str, ...]
    why: str


@dataclass(frozen=True)
class PairItem:
    """One person `assign` must give a (hook, magnet) to: their already
    fitting `options` (`fit(...).options`, non-empty — a person with none
    never reaches `assign`), their account (for colleague variety) and
    level (for the even-split group)."""
    record_id: str
    account_id: str
    level: str
    options: tuple[tuple[str, str], ...]


@dataclass(frozen=True)
class Gap:
    """One campaign row/level `preflight_gaps` found with no always-fit
    Live pair to fall back on."""
    persona: str
    level: str
    row: int
    name: str
    detail: str


def _listing_known(facts: Mapping[str, str]) -> bool:
    return 'listing_category' in facts


def _hiring_known(facts: Mapping[str, str]) -> bool:
    return 'hiring_category' in facts


def _listing_signal_met(criteria: Mapping[str, object], facts: Mapping[str, str]) -> bool:
    if facts.get('listing_category') != 'with_days':
        return False
    if not str(facts.get('listing_name') or '').strip():
        return False
    lo, hi = criteria.get('listing_days', (1, 365))
    try:
        days = int(facts.get('listing_days'))
    except (TypeError, ValueError):
        return False
    return lo <= days <= hi


def _hiring_signal_met(criteria: Mapping[str, object], facts: Mapping[str, str], today: date) -> bool:
    if facts.get('hiring_category') != 'hiring':
        return False
    if not str(facts.get('hiring_title') or '').strip():
        return False
    within = criteria.get('posted_within_days')
    posted = facts.get('hiring_posted')
    if within is None or not posted:
        return False
    try:
        posted_date = date.fromisoformat(str(posted))
    except ValueError:
        return False
    return posted_date >= today - timedelta(days=int(within))


def _signal_met(hook, facts: Mapping[str, str], today: date) -> tuple[bool, str | None]:
    """(met, unknown_family). `unknown_family` is set only when the
    signal's OWN category fact is absent from `facts` (never researched);
    a known-but-not-matching fact is a plain miss, not unknown."""
    signal = getattr(hook, 'signal', 'none')
    if signal == 'none':
        return True, None
    if signal == _LISTING:
        if not _listing_known(facts):
            return False, _LISTING
        return _listing_signal_met(hook.criteria, facts), None
    if signal == _HIRING:
        if not _hiring_known(facts):
            return False, _HIRING
        return _hiring_signal_met(hook.criteria, facts, today), None
    return False, None  # an unrecognised signal never fits (outreach_copy would have refused it Live)


def _magnet_needs_listing(magnet) -> bool:
    return 'listing_name' in magnet.placeholders or 'listing_days' in magnet.criteria


def _magnet_met(magnet, facts: Mapping[str, str]) -> tuple[bool, str | None]:
    """Rules 4-5: the magnet's own placeholders are available, and any
    `listing_days` criterion of its own holds."""
    if not _magnet_needs_listing(magnet):
        return True, None
    if not _listing_known(facts):
        return False, _LISTING
    category = facts.get('listing_category')
    if category not in ('with_days', 'no_days'):
        return False, None
    if 'listing_name' in magnet.placeholders and not str(facts.get('listing_name') or '').strip():
        return False, None
    if 'listing_days' in magnet.criteria:
        lo, hi = magnet.criteria['listing_days']
        try:
            days = int(facts.get('listing_days'))
        except (TypeError, ValueError):
            return False, None
        if not (lo <= days <= hi):
            return False, None
    return True, None


def fit(cfg, level: str, facts: Mapping[str, str], tried_magnets: frozenset[str], today: date) -> Fit:
    """Every Live pair of `level` this person could be sent right now
    (Fit rules 1-5, CONTEXT.md §3.6)."""
    options: list[tuple[str, str]] = []
    unknown: set[str] = set()
    for pair in cfg.live_pairs(level):
        if pair.magnet_id in tried_magnets:
            continue
        hook, magnet = cfg.hook(pair.hook_id), cfg.magnet(pair.magnet_id)
        sig_ok, sig_unknown = _signal_met(hook, facts, today)
        if sig_unknown:
            unknown.add(sig_unknown)
        if not sig_ok:
            continue
        mag_ok, mag_unknown = _magnet_met(magnet, facts)
        if mag_unknown:
            unknown.add(mag_unknown)
        if not mag_ok:
            continue
        options.append((hook.id, magnet.id))
    options.sort()
    if options:
        why = f'{len(options)} fitting pair(s)'
    elif unknown:
        why = 'unknown: ' + ','.join(sorted(unknown))
    else:
        why = 'no fitting pair'
    return Fit(options=tuple(options), unknown=tuple(sorted(unknown)), why=why)


def _digest(text: str) -> str:
    return hashlib.sha256(text.encode()).hexdigest()


def assign(items: Sequence[PairItem]) -> dict[str, tuple[str, str]]:
    """One (hook_id, magnet_id) per `record_id`. Deterministic: grouping
    and tie-breaks are computed from each item's own ids, so a shuffled
    `items` gives the same result. Hook choice first (colleague variety,
    then an even split over the group's hooks, then a hash tie-break);
    magnet choice the same, scoped to the chosen hook's fitting magnets."""
    by_id = {it.record_id: it for it in items if it.options}

    # ---- hook choice, grouped by (level, the candidate hook set) ----
    hook_groups: dict[tuple[str, tuple[str, ...]], list[str]] = {}
    for it in by_id.values():
        hooks = tuple(sorted({h for h, _m in it.options}))
        hook_groups.setdefault((it.level, hooks), []).append(it.record_id)

    chosen_hook: dict[str, str] = {}
    colleague_hooks: dict[str, set[str]] = {}
    for (level, hooks), rids in sorted(hook_groups.items()):
        counts = {h: 0 for h in hooks}
        for rid in sorted(rids, key=_digest):
            it = by_id[rid]
            colleagues = colleague_hooks.get(it.account_id, set())
            h = min(hooks, key=lambda h: (1 if h in colleagues else 0, counts[h], _digest(f'{rid}|{h}')))
            counts[h] += 1
            colleague_hooks.setdefault(it.account_id, set()).add(h)
            chosen_hook[rid] = h

    # ---- magnet choice, grouped by (level, chosen hook, candidate magnets) ----
    magnet_groups: dict[tuple[str, str, tuple[str, ...]], list[str]] = {}
    for rid, it in by_id.items():
        h = chosen_hook[rid]
        magnets = tuple(sorted({m for hh, m in it.options if hh == h}))
        magnet_groups.setdefault((it.level, h, magnets), []).append(rid)

    out: dict[str, tuple[str, str]] = {}
    colleague_magnets: dict[str, set[str]] = {}
    for (level, h, magnets), rids in sorted(magnet_groups.items()):
        counts = {m: 0 for m in magnets}
        for rid in sorted(rids, key=_digest):
            it = by_id[rid]
            colleagues = colleague_magnets.get(it.account_id, set())
            m = min(magnets, key=lambda m: (1 if m in colleagues else 0, counts[m], _digest(f'{rid}|{h}x{m}')))
            counts[m] += 1
            colleague_magnets.setdefault(it.account_id, set()).add(m)
            out[rid] = (h, m)
    return out


def preflight_gaps(cfg, rows) -> list:
    """Every Live, Email, `MAGNET_USE_CASE`, shared campaign row whose
    target levels are missing an always-fit Live pair (`cfg.coverage()`).
    `pick.py` refuses to spend on a round while this is non-empty."""
    gaps: list[Gap] = []
    coverage = cfg.coverage()
    for row in rows:
        if row.channel != 'Email' or row.use_case != MAGNET_USE_CASE or row.status != 'Live':
            continue
        if not (row.share or 0) > 0:
            continue
        for level in (row.target_levels or (row.target_level,)):
            always = (coverage.get(level) or {}).get('always') or []
            if not always:
                gaps.append(Gap(persona=row.persona, level=level, row=row.row, name=row.name,
                                detail='no Live hook x magnet that needs no signal'))
    return gaps


def pair_label(cfg, h: str, m: str) -> str:
    """`'H1 Slow listing x 24 Get your listings leased quicker'`."""
    hook, magnet = cfg.hook(h), cfg.magnet(m)
    return f'{hook.id} {hook.name} x {magnet.id} {magnet.name}'
