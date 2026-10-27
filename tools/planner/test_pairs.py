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


def test_fit_listing_days_boundaries() -> None:
    """PLN-1 spec test 1's exact edges (H91's `listing_days` criterion is
    `(30, 69)`, inclusive both ends): 29 and 70 are just OUTSIDE and must
    not fit; 30 and 69 are the boundary values themselves and MUST fit.
    `test_fit_listing_known_but_out_of_range`/`..._in_range...` only use
    90 and 45 — comfortably outside/inside, so an inclusive-vs-exclusive
    off-by-one in `lo <= days <= hi` would pass unnoticed; this test
    checks the exact boundary instead."""
    def listing_days(n: int) -> dict:
        return {'listing_category': 'with_days', 'listing_name': '234 Happy Day Rd', 'listing_days': str(n)}
    check('29 (just below MIN): H91 does not fit', ('H91', '90') in pairs.fit(CFG, 'L3', listing_days(29), frozenset(), TODAY).options, False)
    check('30 (MIN itself): H91 fits', ('H91', '90') in pairs.fit(CFG, 'L3', listing_days(30), frozenset(), TODAY).options, True)
    check('69 (MAX itself): H91 fits', ('H91', '90') in pairs.fit(CFG, 'L3', listing_days(69), frozenset(), TODAY).options, True)
    check('70 (just above MAX): H91 does not fit', ('H91', '90') in pairs.fit(CFG, 'L3', listing_days(70), frozenset(), TODAY).options, False)


def test_fit_hiring_window_boundary() -> None:
    """The hiring criterion is `posted_within_days=30`: a post from exactly
    30 days ago must still fit (`posted_date >= today - 30`); one from 31
    days ago must not. `test_fit_hiring_signal` only uses an 86-day-old
    post against a fresh 6-day-old one — nowhere near the edge, so a
    `>=` -> `>` (or `within` vs `within - 1`) off-by-one would pass
    unnoticed."""
    at_30 = {'hiring_category': 'hiring', 'hiring_title': 'Leasing Agent', 'hiring_posted': '2026-09-26'}
    at_31 = {'hiring_category': 'hiring', 'hiring_title': 'Leasing Agent', 'hiring_posted': '2026-09-25'}
    check('exactly 30 days old: H92 fits', ('H92', '90') in pairs.fit(CFG, 'L3', at_30, frozenset(), TODAY).options, True)
    check('exactly 31 days old: H92 does not fit', ('H92', '90') in pairs.fit(CFG, 'L3', at_31, frozenset(), TODAY).options, False)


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


def test_fit_magnet_withholds_listing_name_when_category_is_none() -> None:
    """Rule 4's category half (CONTEXT.md §3.6 rule 4: a magnet needing
    `listing_name` is available only when `listing_category` in
    {with_days, no_days}). `listing_category == 'none'` is a KNOWN fact
    (never unknown/unresearched), so a stray non-blank `listing_name`
    alongside it must still withhold magnet 91 — this is the case
    mutation M26 (dropping the category check in `_magnet_met`) needs to
    be caught by: without the check, a non-blank name alone would satisfy
    the placeholder regardless of category."""
    facts = {'listing_category': 'none', 'listing_name': 'should not happen but is present'}
    f = pairs.fit(CFG, 'L3', facts, frozenset(), TODAY)
    check('H90x91 withheld: category is none, not with_days/no_days', ('H90', '91') in f.options, False)
    check('H90 (no listing_name placeholder) still fits', ('H90', '90') in f.options, True)
    check('listing itself is known (category present) -> only hiring stays unknown',
          set(f.unknown), {'hiring'})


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
    they take different hooks."""
    items2 = [pairs.PairItem('a', 'acct-2', 'L3', (('H90', '90'), ('H91', '90'))),
             pairs.PairItem('b', 'acct-2', 'L3', (('H90', '90'), ('H91', '90')))]
    out = pairs.assign(items2)
    check('both assigned', set(out), {'a', 'b'})
    check('colleagues at the same account take different hooks', len({out['a'][0], out['b'][0]}), 2)


def _sha(text: str) -> str:
    """Mirrors `pairs._digest` (sha256 hexdigest) exactly, so the two
    cross-group colleague tests below can search for record ids that make
    the hash tie-break alone (rule 3) pick the SAME hook/magnet for two
    colleagues — isolating rule 1 (`colleague already has this`) as the
    only thing that can still force them apart."""
    import hashlib
    return hashlib.sha256(text.encode()).hexdigest()


def test_assign_colleague_variety_hooks_cross_group() -> None:
    """Rule 1 (a colleague at this account already has this hook) is the
    ONLY term that can separate two colleagues in DIFFERENT (level,
    hooks) groups — rule 2 (the group's even-split count) starts at 0
    independently in each group, so it never does this by itself (unlike
    same-group colleagues, where the count alone already differs once the
    first person is assigned). `rid_a` is processed first (groups sort by
    (level, hooks), and 'L2' < 'L3'); `rid_b` is built so that, absent the
    colleague term, ITS OWN hash would also pick `rid_a`'s hook — proving
    any difference comes from rule 1, not chance."""
    hooks = ('H90', 'H91')
    rid_a = 'acct-colleague-a'
    winner = hooks[0] if _sha(f'{rid_a}|{hooks[0]}') < _sha(f'{rid_a}|{hooks[1]}') else hooks[1]
    rid_b = next(f'acct-colleague-b-{i}' for i in range(2000)
                if (hooks[0] if _sha(f'acct-colleague-b-{i}|{hooks[0]}')
                    < _sha(f'acct-colleague-b-{i}|{hooks[1]}') else hooks[1]) == winner)
    items = [pairs.PairItem(rid_a, 'acct-colleagues', 'L2', (('H90', 'Z'), ('H91', 'Z'))),
             pairs.PairItem(rid_b, 'acct-colleagues', 'L3', (('H90', 'Z'), ('H91', 'Z')))]
    out = pairs.assign(items)
    check(f'without the colleague term both would hash to {winner} (the adversarial setup)',
          (out[rid_a][0] == winner), True)
    check('with it, the second colleague is forced to the OTHER hook',
          out[rid_b][0], hooks[0] if winner == hooks[1] else hooks[1])


def test_assign_colleague_variety_magnets_cross_group() -> None:
    """The same proof, one level down: two colleagues who land on the
    SAME hook (there is only one candidate hook, so hook choice is moot)
    but sit in different (level, hook, magnets) magnet-groups still take
    different magnets, forced by rule 1 at the magnet stage."""
    h, magnets = 'H90', ('M1', 'M2')
    rid_a = 'acct-mcolleague-a'
    winner = magnets[0] if _sha(f'{rid_a}|{h}x{magnets[0]}') < _sha(f'{rid_a}|{h}x{magnets[1]}') else magnets[1]

    def _winner_for(rid: str) -> str:
        return magnets[0] if _sha(f'{rid}|{h}x{magnets[0]}') < _sha(f'{rid}|{h}x{magnets[1]}') else magnets[1]
    rid_b = next(f'acct-mcolleague-b-{i}' for i in range(2000) if _winner_for(f'acct-mcolleague-b-{i}') == winner)
    items = [pairs.PairItem(rid_a, 'acct-mcolleagues', 'L2', (('H90', 'M1'), ('H90', 'M2'))),
             pairs.PairItem(rid_b, 'acct-mcolleagues', 'L3', (('H90', 'M1'), ('H90', 'M2')))]
    out = pairs.assign(items)
    check('both land on the one candidate hook', {out[rid_a][0], out[rid_b][0]}, {h})
    check(f'without the colleague term both would hash to magnet {winner} (the adversarial setup)',
          out[rid_a][1], winner)
    check('with it, the second colleague is forced to the OTHER magnet',
          out[rid_b][1], magnets[0] if winner == magnets[1] else magnets[1])


def test_assign_even_split_over_hooks() -> None:
    """PLN-1 spec test 6: the even-split rule (rule 2) applies to the HOOK
    choice too, not just the magnet choice downstream of it. 12 people,
    one account each (no colleague-rule interaction), offered the same
    two hooks under one magnet: exactly 6 take each; 7 people differ by
    at most 1 (4/3)."""
    items12 = [pairs.PairItem(f'h{i}', f'acct-h{i}', 'L1', (('H90', '90'), ('H91', '90'))) for i in range(12)]
    out12 = pairs.assign(items12)
    check('every person assigned', len(out12), 12)
    hooks_used = [h for h, _m in out12.values()]
    counts12 = {h: hooks_used.count(h) for h in set(hooks_used)}
    check('12 distinct accounts: an even 6/6 split over the two hooks', sorted(counts12.values()), [6, 6])

    items7 = [pairs.PairItem(f'g{i}', f'acct-g{i}', 'L1', (('H90', '90'), ('H91', '90'))) for i in range(7)]
    out7 = pairs.assign(items7)
    hooks_used7 = [h for h, _m in out7.values()]
    counts7 = {h: hooks_used7.count(h) for h in set(hooks_used7)}
    check('7 people: the split differs by at most 1 (4/3)', sorted(counts7.values()), [3, 4])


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
    """Each of these rows' default `target_level` ('L1') has NO coverage
    at all under `narrow` (its only pair is live at L4/L3/L2) — so if any
    one of the four guards (channel == Email, use_case == MAGNET_USE_CASE,
    status == Live, share > 0) were missing, THAT row alone would produce
    a gap. Using `CFG` here would be vacuous: CFG's H90 always-pair covers
    every level, so these rows would report no gap whether or not the
    guards exist at all."""
    narrow = FakeCfg(hooks=[H_LISTING, H_HIRING], magnets=[M_NOWORK],
                     live_pairs=[Pair('H91', '90', ('L4', 'L3', 'L2'))])
    rows = [_row(use_case='intro'), _row(channel='LinkedIn'), _row(status='Planning'), _row(share=0)]
    check('none of these are the preflight\'s concern (narrow: no L1 coverage at all)',
          pairs.preflight_gaps(narrow, rows), [])
    # Sanity: an unguarded L1 row against this same narrow cfg DOES gap —
    # proving the [] above comes from the guards, not from narrow's shape.
    check('a plain Live/Email/magnet/share>0 L1 row against narrow DOES gap',
          len(pairs.preflight_gaps(narrow, [_row()])), 1)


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
    test_fit_listing_days_boundaries, test_fit_hiring_window_boundary,
    test_fit_magnet_needs_listing_name_even_under_the_direct_hook,
    test_fit_magnet_withholds_listing_name_when_category_is_none, test_fit_hiring_signal,
    test_fit_tried_magnets_excluded, test_assign_colleague_variety,
    test_assign_colleague_variety_hooks_cross_group, test_assign_colleague_variety_magnets_cross_group,
    test_assign_even_split_over_hooks,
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
