"""
tools/planner/test_planner.py — the package's one entry point:

    python3 -m tools.planner.test_planner

Stdlib only, no network, no subprocess, never `apply=True`. This file does
two things, in order:

  1. Runs the six unit suites this package has — `test_sheet_writeback`
     (models/reasons/sheet/writeback), `test_allocate` (the Share %
     allocator), `test_chain` (the Fallback chain walk, facts, facts-needed,
     person_vars), `test_accounts_fill` (accounts/fill), `test_route_run`
     (route/research/run/CLI over `fixtures/allocation_oct_2026/`),
     `test_loop` (the daily batch driver), `test_channels` (email and
     LinkedIn in parallel, 2026-10-08) — each is its own process-free
     `main()` / `run_all()`, called here so one command proves the whole
     package green and one failing suite still reports its own failures by
     name.
  2. Adds the one check none of them owns: the CANONICAL fixture universe
     (`fixtures/attio_accounts.json`, `attio_people.json`,
     `attio_enrollments.json`, `campaigns_tab.json`, `sheet_sep_2026.json`,
     read-only) carried through `run.plan` — accounts, fill + allocate,
     route, research — under the 2026-10-05 semantics, with the persona
     module absent (`persona_fn=None`, the level + role fallback). The
     canonical people predate personas and role types, so only the L4
     people get one (C-suite); that is the point: the fallback is visible
     and every other person stops with a declared reason.
"""
from __future__ import annotations

import copy
import json
import os
import sys
import tempfile
from datetime import date

from tools.ingest.ledger import LedgerError

from . import __main__ as cli
from . import run, sheet

from . import test_accounts_fill as _taf
from . import test_allocate as _tal
from . import test_chain as _tch
from . import test_channels as _tcn
from . import test_loop as _tl
from . import test_route_run as _trr
from . import test_sheet_writeback as _tsw

FAILURES: list[str] = []
_FIXTURES = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'fixtures')
_SEP15 = date(2026, 9, 15)
_SEP_TAB = "'Sep 2026'!A1:BM20"
_SEP15_P = 29          # the Sep 15 P column (index) on the canonical month tab
_PODCAST_ROW = 'podcast/L4/Owner/11-250/podcast'


def check(label: str, got, want) -> None:
    if got != want:
        FAILURES.append(f"{label}\n     got  {got!r}\n     want {want!r}")


def check_in(label: str, needle, haystack) -> None:
    if needle not in haystack:
        FAILURES.append(f"{label}\n     {needle!r} not in {haystack!r}")


def _canonical_ranges() -> dict:
    """The canonical fixture ranges, copied, with two in-memory patches:
    the Sep 15 `Total` P set to 20 (the daily total drives volume now), and
    a `Share %` column the 2026-09 tab never had — 100 on the L4 podcast
    row, blank elsewhere — so the C-suite group has one shared row."""
    ranges = copy.deepcopy(sheet.FixtureSheet.from_dir(_FIXTURES).ranges)
    for row in ranges[_SEP_TAB]:
        if row and row[0] == 'Total':
            row[_SEP15_P] = '20'
    grid = ranges[sheet.CAMPAIGNS_RANGE]
    width = len(grid[0])
    grid[0] = grid[0] + ['Share %']
    for row in grid[1:]:
        row.extend([''] * (width - len(row)))
        row.append('100' if row and row[0] == _PODCAST_ROW else '')
    return ranges


def _stage(report: dict, name: str) -> dict:
    return next(s for s in report['stages'] if s['name'] == name)


# The canonical people's buckets with persona_fn=None, read off the fixture
# data: only `target_level` L4 derives a persona (C-suite); no canonical
# person has a persona or role_type on record.
_PICKS = {'p-l4-men', 'p-hook-approved', 'p-hook-rejected', 'p-hook-blank'}
_FILL_STOPS = {
    'p-l4-pod': 'fill:level_taken',      # same account as p-l4-men; the record id breaks the tie
    'p-dnc': 'fill:person_suppressed',   # do_not_contact, checked before persona
}
_RESEARCH = {
    'p-hook-rejected': 'research:hook_rejected',
    'p-hook-blank': 'research:hook_pending',
    'p-l4-men': 'research:hook_pending',
}


def test_canonical_fixtures_reach_route_and_research() -> None:
    saved = (run.fill.load_persona_fn, run.fill.load_rank_fn, os.environ.get('SENDING_PROVIDER'))
    run.fill.load_persona_fn = lambda: (None, 'missing: test')
    run.fill.load_rank_fn = lambda: (None, 'test stub')
    # The canonical tab's ids live in the `Instantly id` column.
    os.environ['SENDING_PROVIDER'] = 'instantly'
    attio = cli._FixtureAttio(_FIXTURES)
    try:
        with tempfile.TemporaryDirectory() as tmp:
            report = run.plan(attio=attio, sheet=sheet.FixtureSheet(_canonical_ranges()),
                              today=_SEP15, accounts=25, out_dir=tmp, report_dir=tmp,
                              label='canonical')
            with open(report['artifacts']['plan']) as f:
                plan_doc = json.load(f)
    finally:
        run.fill.load_persona_fn, run.fill.load_rank_fn = saved[0], saved[1]
        if saved[2] is None:
            os.environ.pop('SENDING_PROVIDER', None)
        else:
            os.environ['SENDING_PROVIDER'] = saved[2]

    check('canonical: balanced', report.get('balanced'), True)
    for stage in report['stages']:
        check(f"canonical: {stage['name']} arrived == passed + stopped", stage['arrived'],
              stage['passed'] + len(stage['stopped']))
    check('canonical: Email total patched in memory',
          report['report']['daily_totals']['Email']['remaining'], 20)
    check('canonical: no Rules tab -> default', report['report']['max_per_level_source'],
          'default: row missing')

    fill = _stage(report, 'fill')
    stops = {s['id']: s['reason'] for s in fill['stopped']}
    picks = {p['record_id']: p for p in plan_doc['picks']}
    check('canonical: the four C-suite picks', set(picks), _PICKS)
    check('canonical: each pick has one campaign id (the podcast row)',
          {p['campaign_ids'][0] if len(p['campaign_ids']) == 1 else None for p in picks.values()},
          {'cid-podcast'})
    check('canonical: route arrived = the picks', _stage(report, 'route')['arrived'], len(_PICKS))
    for rid, want in _FILL_STOPS.items():
        check(f'canonical: {rid} -> {want}', stops.get(rid), want)
    others = {rid: reason for rid, reason in stops.items() if rid not in _FILL_STOPS}
    check('canonical: everyone else has no persona (no L4, no role_type)',
          set(others.values()), {'fill:no_persona'})
    check('canonical: each arrived person in exactly one bucket',
          fill['arrived'], len(stops) + fill['passed'])
    check('canonical: fill arrived 37 people at the 10 picked accounts',
          (fill['arrived'], _stage(report, 'accounts')['passed']), (37, 10))
    check('canonical: persona derivation (fallback only)', report['report']['persona_derivation'],
          {'record': 0, 'title': 0, 'level_role': 5, 'none': 32})
    flags = {(f['id'], f['reason']) for f in fill['flags']}
    for rid in _PICKS | {'p-l4-pod'}:
        check_in(f'canonical: {rid} flagged persona_from_level',
                 (rid, 'fill:persona_from_level'), flags)

    route_stage = _stage(report, 'route')
    check('canonical: every pick routes to the one shared row',
          (route_stage['passed'], route_stage['stopped']), (len(_PICKS), []))

    research = _stage(report, 'research')
    got = {s['id']: s['reason'] for s in research['stopped']}
    check('canonical: research buckets', got, _RESEARCH)
    check_in('canonical: p-hook-approved passes with research:already_approved',
             ('p-hook-approved', 'research:already_approved'),
             {(f['id'], f['reason']) for f in research['flags']})
    stamped = {s['record_id'] for s in report['report']['stamps']}
    check_in('canonical: p-hook-blank gets a hook_status stamp', 'p-hook-blank', stamped)


TESTS = [
    test_canonical_fixtures_reach_route_and_research,
]


# --------------------------------------------------------------- (1) above


def _run_sibling(label: str, module) -> int:
    print(f"=== {label} ===")
    entry = getattr(module, 'main', None) or getattr(module, 'run_all')
    rc = entry()
    if rc != 0:
        FAILURES.append(f"{label}: reported failures above (its own FAILURES list)")
    return rc


def main() -> int:
    rc_sheet = _run_sibling('test_sheet_writeback (spine)', _tsw)
    rc_alloc = _run_sibling('test_allocate (allocator)', _tal)
    rc_chain = _run_sibling('test_chain (chain walk)', _tch)
    rc_fill = _run_sibling('test_accounts_fill (accounts/fill)', _taf)
    rc_route = _run_sibling('test_route_run (route/run/CLI)', _trr)
    rc_loop = _run_sibling('test_loop (daily driver)', _tl)
    rc_chan = _run_sibling('test_channels (email + LinkedIn split)', _tcn)

    print("=== test_planner: canonical fixtures -> route/research ===")
    for test in TESTS:
        try:
            test()
        except LedgerError as e:
            FAILURES.append(f"{test.__name__} raised LedgerError: {e}")
        except Exception as e:  # noqa: BLE001
            FAILURES.append(f"{test.__name__} raised {type(e).__name__}: {e}")

    if FAILURES or rc_sheet or rc_alloc or rc_chain or rc_fill or rc_route or rc_loop or rc_chan:
        print(f"\n{len(FAILURES)} FAILURE(S) surfaced directly in test_planner.py:")
        for f in FAILURES:
            print(f"- {f}")
        return 1

    print(f"\nOK — test_sheet_writeback, test_allocate, test_chain, test_accounts_fill, test_route_run, test_loop, "
          f"test_channels all green, plus {len(TESTS)} canonical-fixture route/research check(s)")
    return 0


if __name__ == '__main__':
    sys.exit(main())
