"""
tools/planner/test_pairs.py — offline tests for `pairs.py` (CONTEXT.md §3.6,
F7, F8). Stdlib only, no network, no Attio, no real `outreach_copy` (it is
not on this branch yet — a tiny duck-typed `FakeCfg` stands in for
`OutreachCopy`, matching its §3.4 contract: `hook(id)`, `magnet(id)`,
`live_pairs(level)`, `coverage()`).

    python3 -m tools.planner.test_pairs
"""
from __future__ import annotations

import sys
from dataclasses import dataclass, field
from datetime import date
from types import SimpleNamespace

from . import pairs

FAILURES: list[str] = []


def check(label: str, got, want) -> None:
    ok = got == want
    print(f"  {'PASS' if ok else 'FAIL'}  {label}" + ('' if ok else f'\n        got  {got!r}\n        want {want!r}'))
    if not ok:
        FAILURES.append(label)


# --------------------------------------------------------------- fake config


@dataclass(frozen=True)
class Hook:
    id: str
    name: str = ''
    signal: str = 'none'
    criteria: dict = field(default_factory=dict)
    levels: tuple = ('L4', 'L3', 'L2', 'L1')


@dataclass(frozen=True)
class Magnet:
    id: str
    name: str = ''
    placeholders: tuple = ('first_name', 'company')
    criteria: dict = field(default_factory=dict)
    levels: tuple = ('L4', 'L3', 'L2', 'L1')


@dataclass(frozen=True)
class Pair:
    hook_id: str
    magnet_id: str
    levels: tuple
    always: bool = False


class FakeCfg:
    """Just enough of `outreach_copy.OutreachCopy` for `pairs.py`: the 4
    methods it calls, never more."""

    def __init__(self, hooks, magnets, live_pairs):
        self._hooks = {h.id: h for h in hooks}
        self._magnets = {m.id: m for m in magnets}
        self._pairs = list(live_pairs)

    def hook(self, hid):
        return self._hooks.get(hid)

    def magnet(self, mid):
        return self._magnets.get(mid)

    def live_pairs(self, level=None):
        out = [p for p in self._pairs if level is None or level in p.levels]
        return sorted(out, key=lambda p: (p.hook_id, p.magnet_id))

    def coverage(self):
        cov: dict[str, dict[str, list[str]]] = {}
        for p in self._pairs:
            hook, magnet = self._hooks[p.hook_id], self._magnets[p.magnet_id]
            always = (hook.signal == 'none' and not hook.criteria
                      and set(magnet.placeholders) <= {'first_name', 'company'} and not magnet.criteria)
            for level in p.levels:
                bucket = cov.setdefault(level, {'always': [], 'with_facts': []})
                bucket['always' if always else 'with_facts'].append(f'{p.hook_id}x{p.magnet_id}')
        return cov


LEVELS = ('L4', 'L3', 'L2', 'L1')
H_DIRECT = Hook('H90', 'Direct', 'none', {}, LEVELS)
H_LISTING = Hook('H91', 'Slow listing', 'listing', {'listing_days': (30, 69)}, ('L4', 'L3', 'L2'))
H_HIRING = Hook('H92', 'Hiring leasing agents', 'hiring',
               {'posted_within_days': 30, 'title_has': ('leasing agent',)}, ('L4', 'L3', 'L2'))
M_NOWORK = Magnet('90', 'Walkthrough link', ('first_name', 'company'), {}, LEVELS)
M_LISTING = Magnet('91', 'Listing-named', ('first_name', 'company', 'listing_name'), {}, ('L4', 'L3', 'L2'))
CFG = FakeCfg(
    hooks=[H_DIRECT, H_LISTING, H_HIRING], magnets=[M_NOWORK, M_LISTING],
    live_pairs=[Pair('H90', '90', LEVELS), Pair('H90', '91', ('L4', 'L3', 'L2')),
                Pair('H91', '90', ('L4', 'L3', 'L2')), Pair('H91', '91', ('L4', 'L3', 'L2')),
                Pair('H92', '90', ('L4', 'L3', 'L2'))])
TODAY = date(2026, 10, 26)


def test_fit_no_signal_always_fits() -> None:
    f = pairs.fit(CFG, 'L1', {}, frozenset(), TODAY)
    check('L1: only H90 reaches this level', f.options, (('H90', '90'),))
    check('no unknown family', f.unknown, ())
    check('why names the count', f.why, '1 fitting pair(s)')


def test_fit_listing_unknown_when_never_researched() -> None:
    f = pairs.fit(CFG, 'L3', {}, frozenset(), TODAY)
    check('only the no-placeholder magnet fits with no facts at all', set(f.options), {('H90', '90')})
    check('both families withheld (H92 is also live at L3)', f.unknown, ('hiring', 'listing'))


def test_fit_listing_known_but_out_of_range() -> None:
    facts = {'listing_category': 'with_days', 'listing_name': '234 Happy Day Rd', 'listing_days': '90'}
    f = pairs.fit(CFG, 'L3', facts, frozenset(), TODAY)
    check('H91 pairs do not fit (90 > 69); H90x91 fits now (listing_name known)',
          set(f.options), {('H90', '90'), ('H90', '91')})
    check('listing is known now (just failing); only hiring stays unknown', f.unknown, ('hiring',))


def test_fit_listing_in_range_adds_the_listing_hook() -> None:
    facts = {'listing_category': 'with_days', 'listing_name': '234 Happy Day Rd', 'listing_days': '45'}
    f = pairs.fit(CFG, 'L3', facts, frozenset(), TODAY)
    check('H91 pairs now fit too', set(f.options),
          {('H90', '90'), ('H90', '91'), ('H91', '90'), ('H91', '91')})


def test_fit_magnet_needs_listing_name_even_under_the_direct_hook() -> None:
    """Rule 4 is the MAGNET's own requirement, independent of the hook's
    signal: magnet 91 names the listing, so H90 x 91 needs a listing fact
    too (no_days counts, with_days counts; neither present -> withheld)."""
    f = pairs.fit(CFG, 'L3', {}, frozenset(), TODAY)
    check('H90x91 withheld (needs listing_name, never researched)', ('H90', '91') in f.options, False)
    facts = {'listing_category': 'no_days', 'listing_name': '234 Happy Day Rd'}
    f2 = pairs.fit(CFG, 'L3', facts, frozenset(), TODAY)
    check('no_days + a name satisfies the magnet placeholder', ('H90', '91') in f2.options, True)
    check('still no hiring/listing hook met -> only the direct hook pairs', set(f2.options),
          {('H90', '90'), ('H90', '91')})


def test_fit_hiring_signal() -> None:
    old = {'hiring_category': 'hiring', 'hiring_title': 'Leasing Agent', 'hiring_posted': '2026-08-01'}
    fresh = {'hiring_category': 'hiring', 'hiring_title': 'Leasing Agent', 'hiring_posted': '2026-10-20'}
    f_old = pairs.fit(CFG, 'L3', old, frozenset(), TODAY)
    f_fresh = pairs.fit(CFG, 'L3', fresh, frozenset(), TODAY)
    check('posted too long ago: H92 does not fit', ('H92', '90') in f_old.options, False)
    check('posted within the window: H92 fits', ('H92', '90') in f_fresh.options, True)
    f_unresearched = pairs.fit(CFG, 'L3', {}, frozenset(), TODAY)
    check('hiring never researched -> unknown (with listing, both withheld)',
          set(f_unresearched.unknown), {'listing', 'hiring'})


def test_fit_tried_magnets_excluded() -> None:
    f = pairs.fit(CFG, 'L1', {}, frozenset({'90'}), TODAY)
    check('the only L1 pair is excluded once its magnet was already sent', f.options, ())
    check('no fitting pair, and nothing unknown either', (f.unknown, f.why), ((), 'no fitting pair'))


def test_assign_colleague_variety() -> None:
    """Two people at the same account, both fitting the same two hooks:
    they take different hooks (and, downstream, different magnets)."""
    items = [pairs.PairItem('p1', 'acct-1', 'L1', (('H90', '90'),)),
             pairs.PairItem('p2', 'acct-1', 'L3', (('H90', '90'), ('H90', '91'), ('H91', '90'), ('H91', '91')))]
    # p1 can only ever take H90 (its one option); p2 fits both H90 and H91 at L3.
    items2 = [pairs.PairItem('a', 'acct-2', 'L3', (('H90', '90'), ('H91', '90'))),
             pairs.PairItem('b', 'acct-2', 'L3', (('H90', '90'), ('H91', '90')))]
    out = pairs.assign(items2)
    check('both assigned', set(out), {'a', 'b'})
    check('colleagues at the same account take different hooks', len({out['a'][0], out['b'][0]}), 2)


def test_assign_even_split_and_magnet_choice() -> None:
    items = [pairs.PairItem(f'p{i}', f'acct-{i}', 'L1',
                           (('H90', '90'), ('H90', '91'))) for i in range(20)]
    out = pairs.assign(items)
    check('every person assigned', len(out), 20)
    hooks_used = {h for h, _m in out.values()}
    check('only H90 is a candidate here', hooks_used, {'H90'})
    magnets_used = [m for _h, m in out.values()]
    counts = {m: magnets_used.count(m) for m in set(magnets_used)}
    check('20 distinct accounts: an even split over the two magnets', sorted(counts.values()), [10, 10])


def test_assign_order_independent() -> None:
    items = [pairs.PairItem(f'p{i}', f'acct-{i % 4}', 'L3',
                           (('H90', '90'), ('H90', '91'), ('H91', '90'), ('H91', '91'))) for i in range(9)]
    forward = pairs.assign(items)
    backward = pairs.assign(list(reversed(items)))
    import random
    shuffled = list(items)
    random.Random(7).shuffle(shuffled)
    scrambled = pairs.assign(shuffled)
    check('reversed input gives the same assignment', backward, forward)
    check('shuffled input gives the same assignment', scrambled, forward)


def test_assign_no_options_is_skipped() -> None:
    items = [pairs.PairItem('p1', 'acct-1', 'L1', ()), pairs.PairItem('p2', 'acct-1', 'L1', (('H90', '90'),))]
    out = pairs.assign(items)
    check('a person with no fitting options gets no assignment', 'p1' in out, False)
    check('the one with a fit still gets one', out.get('p2'), ('H90', '90'))


def _row(**kw):
    base = dict(persona='Leasing agent', row=1, name='sales/Leasing/L1/Agent/11-250/magnet',
               channel='Email', use_case=pairs.MAGNET_USE_CASE, status='Live', share=10.0,
               target_level='L1', target_levels=())
    base.update(kw)
    return SimpleNamespace(**base)


def test_preflight_gaps_empty_when_every_level_has_an_always_pair() -> None:
    rows = [_row(target_level='L4'), _row(target_level='L3'), _row(target_level='L2'), _row(target_level='L1')]
    check('every level covered by H90 (always, LEVELS)', pairs.preflight_gaps(CFG, rows), [])


def test_preflight_gaps_flags_a_level_with_no_always_pair() -> None:
    narrow = FakeCfg(hooks=[H_LISTING, H_HIRING], magnets=[M_NOWORK],
                     live_pairs=[Pair('H91', '90', ('L4', 'L3', 'L2'))])
    rows = [_row(target_level='L4')]
    gaps = pairs.preflight_gaps(narrow, rows)
    check('one gap, naming the row and level', [(g.row, g.level) for g in gaps], [(1, 'L4')])
    check('the fix detail says why', 'no Live hook x magnet that needs no signal' in gaps[0].detail, True)


def test_preflight_gaps_skips_non_magnet_or_non_live_rows() -> None:
    rows = [_row(use_case='intro'), _row(channel='LinkedIn'), _row(status='Planning'), _row(share=0)]
    check('none of these are the preflight\'s concern', pairs.preflight_gaps(CFG, rows), [])


def test_pair_label() -> None:
    check('label shape', pairs.pair_label(CFG, 'H91', '91'), 'H91 Slow listing x 91 Listing-named')


def test_magnet_use_case_matches_sales_send_when_merged() -> None:
    """PLN-1 test 10: `pairs.MAGNET_USE_CASE` (a copy, never an import)
    must equal `models.MAGNET_USE_CASE`, and, once `tools.ingest.
    sales_send` (W4) merges onto this branch, its own `MAGNET_TOKEN` too
    — the one string every "is this a magnet row/campaign" check in the
    loop keys off. Skipped, not failed, while sales_send.py isn't here
    yet."""
    from . import models
    check('pairs.MAGNET_USE_CASE == models.MAGNET_USE_CASE', pairs.MAGNET_USE_CASE, models.MAGNET_USE_CASE)
    try:
        from tools.ingest.sales_send import MAGNET_TOKEN
    except Exception:  # noqa: BLE001 - sales_send.py is W4's, built in parallel, not merged yet
        print('  SKIP  sales_send.MAGNET_TOKEN: tools.ingest.sales_send not merged yet')
        return
    check('pairs.MAGNET_USE_CASE == sales_send.MAGNET_TOKEN', pairs.MAGNET_USE_CASE, MAGNET_TOKEN)


TESTS = [
    test_fit_no_signal_always_fits, test_fit_listing_unknown_when_never_researched,
    test_fit_listing_known_but_out_of_range, test_fit_listing_in_range_adds_the_listing_hook,
    test_fit_magnet_needs_listing_name_even_under_the_direct_hook, test_fit_hiring_signal,
    test_fit_tried_magnets_excluded, test_assign_colleague_variety,
    test_assign_even_split_and_magnet_choice, test_assign_order_independent,
    test_assign_no_options_is_skipped, test_preflight_gaps_empty_when_every_level_has_an_always_pair,
    test_preflight_gaps_flags_a_level_with_no_always_pair,
    test_preflight_gaps_skips_non_magnet_or_non_live_rows, test_pair_label,
    test_magnet_use_case_matches_sales_send_when_merged,
]


def main() -> int:
    for t in TESTS:
        print(t.__name__)
        t()
    print(f'{len(FAILURES)} FAILED' if FAILURES else 'all pairs tests passed')
    return 1 if FAILURES else 0


if __name__ == '__main__':
    sys.exit(main())
