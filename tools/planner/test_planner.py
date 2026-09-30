"""
tools/planner/test_planner.py — the package's one entry point:

    python3 -m tools.planner.test_planner

Stdlib only, no network, no subprocess, never `apply=True`. This file does
two things, in order:

  1. Runs the four unit suites this package already has —
     `test_sheet_writeback` (U1: models/reasons/sheet/writeback),
     `test_accounts_fill` (U2: accounts/fill), `test_route_run`
     (U3: route/research/run/CLI), `test_loop` (the daily batch driver) —
     each is its own process-free `main()` / `run_all()`, called here so one
     command proves the whole package green and one failing suite still
     reports its own failures by name.
  2. Adds the one check none of the three owns: the CANONICAL fixture
     universe named in the work-package spec — `fixtures/attio_accounts.json`,
     `attio_people.json`, `attio_enrollments.json`, `campaigns_tab.json` —
     carried all the way from `pick_accounts` through `fill` through
     `route.route_picks` through `research.research_list`. `test_accounts_
     fill.py` stops at fill by design (fill is its own unit, see that
     file's own docstring); `test_route_run.py`'s `test_plan_full_fixture_
     dry_batch` reaches route AND research but over a SECOND, purpose-built
     synthetic universe (`_build_fixture_universe`, its own docstring
     explains why — it needs every accounts:*/fill:* reason reachable in
     ONE pass, which the canonical fixture's own precedence choices don't
     allow). So nothing before this file ever sent `p-exhausted-uc`,
     `p-oo-content`, or the three `p-hook-*` rows through route or research
     at all — this closes that gap, landing each of those ids in the exact
     bucket `context/process/decisions.md` / the work-package spec says it
     must.

VERIFIED OPEN ISSUE (2026-09-15, found running this file, not guessed):
`test_canonical_fixtures_reach_route_and_research` currently FAILS, and the
fix is not this test's to make — it is a real gap in `route.py`'s size
match, confirmed against the schema doc, not a fixture typo:

  - `context/process/01-crm-schema.md` sec employee_range: the Attio field
    is a fixed SYSTEM select, options `1-10, 11-50, 51-250, 251-1K, ...` —
    `"11-250"` IS NOT ONE OF THEM and can never be a real company's value.
  - Every real account fixture here legitimately carries `11-50`
    (`fixtures/attio_accounts.json`), because that is the only value a real
    Attio company can hold at this size — `tools.planner.accounts.
    load_universe`'s own default query sizes are `('11-50', '51-250')`,
    the same two bands `tools/ingest/qualify.py`'s ICP gate enforces.
  - Every live row on the Campaigns tab carries `employee_range = "11-250"`
    literally (`fixtures/campaigns_tab.json`, and confirmed for production
    by `04-decision-layer.md`'s own routing table: "size | company
    employee_range | 11-250 today").
  - `route._row_applies`'s size check is exact string equality
    (`row.employee_range == key.size`), with no case for a coarser band on
    one side matching a narrower one on the other. `"11-50" != "11-250"`
    for EVERY real account, always — so `matching_rows()` returns
    `route:no_live_row` before a row is ever considered a candidate, which
    masks whatever the row's OWN actual defect is (`p-oo-content`'s real
    defect is its sub-niche; `p-exhausted-uc`'s is its enrollment history —
    neither ever gets evaluated because size fails first).
  - Every prior route test in `test_route_run.py` built its own synthetic
    `PersonPick` with `employee_range='11-250'` by hand (matching the tab
    literally, never a real Attio option) — that is why this gap never
    showed up before this file sent real fixture accounts through
    `route.route_picks`.
  - Net effect: with the Campaigns tab and Attio schema exactly as they are
    today, `tools.planner plan` routes NOBODY, ever, against real data —
    confirmed by direct debugging, not inferred. This needs a decision from
    Luka (does `"11-250"` mean "matches any employee_range", the way a
    blank size cell already does — or does the tab need one row per real
    band?) before `route.py` can be changed; this test is left asserting
    the INTENDED outcome (`04-decision-layer.md` node 5, and the
    fixture-required reasons for `p-oo-content` / `p-exhausted-uc`) rather
    than weakened to match the bug.
"""
from __future__ import annotations

import dataclasses
import json
import os
import sys

from tools.ingest.attio import Attio
from tools.ingest.ledger import Ledger, LedgerError

from . import reasons, research, route, sheet
from .accounts import pick_accounts
from .fill import LaneBudget, fill

from . import test_accounts_fill as _taf
from . import test_loop as _tl
from . import test_route_run as _trr
from . import test_sheet_writeback as _tsw

FAILURES: list[str] = []
_FIXTURES = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'fixtures')


def check(label: str, got, want) -> None:
    if got != want:
        FAILURES.append(f"{label}\n     got  {got!r}\n     want {want!r}")


def check_in(label: str, needle, haystack) -> None:
    if needle not in haystack:
        FAILURES.append(f"{label}\n     {needle!r} not in {haystack!r}")


def _campaign_rows() -> list:
    with open(os.path.join(_FIXTURES, 'campaigns_tab.json')) as f:
        ranges = json.load(f)
    # The fixture's ids live in the `Instantly id` column; pin the provider
    # explicitly rather than letting it inherit SENDING_PROVIDER from the
    # shell — the same class of environment leak WP10's ledger records (a
    # test reaching a live vendor because a key was exported).
    return sheet.read_campaigns(sheet.FixtureSheet(ranges), provider='instantly')


def _new_stage(name: str):
    return Ledger('planner_e2e', reasons.REASONS, reasons.FLAGS).stage(name)


# ---------------------------------------------------------------- (2) above


def test_canonical_fixtures_reach_route_and_research() -> None:
    attio = _taf._build_attio()
    accounts_stage = _new_stage('accounts')
    picked, _refill = pick_accounts(attio, 7, today=_taf.TODAY, stage=accounts_stage)
    accounts_stage.balance()

    # Same one-row trim `test_accounts_fill.test_fill_comprehensive_run`
    # uses, and for the identical documented reason (a Catch-all landing on
    # the account's 4th and last slot always reads `fill:account_cap`,
    # never `fill:catch_all_cap` — that reason gets its own isolated test
    # there). Irrelevant to route/research; kept only so this run's `fill`
    # output matches the one already proven balanced in that file.
    fill_accounts = []
    for account in picked:
        if account.record_id == 'acct-full':
            trimmed = tuple(p for p in account.people if Attio.record_id(p) != 'p-l2-catch2')
            account = dataclasses.replace(account, people=trimmed)
        fill_accounts.append(account)

    fill_stage = _new_stage('fill')
    budget = LaneBudget(dict(_taf.GENEROUS_BUDGET))
    picks, _reverify = fill(fill_accounts, budget, fill_stage, today=_taf.TODAY)
    fill_stage.balance()

    rows = _campaign_rows()
    route_stage = _new_stage('route')
    routed, _table = route.route_picks(picks, rows, route_stage)
    route_stage.balance()

    route_stopped = {s['id']: s['reason'] for s in route_stage.to_dict()['stopped']}
    routed_ids = {r.pick.record_id for r in routed}

    # KNOWN FAILING as of 2026-09-15 — see this module's docstring,
    # "VERIFIED OPEN ISSUE": route.py's size check requires an exact string
    # match between the Campaigns tab's employee_range ("11-250", never a
    # legal Attio option per 01-crm-schema.md) and the account's real value
    # ("11-50" here) — a match that can never succeed against real data, so
    # every check below currently observes `route:no_live_row` instead of
    # its intended reason. Left asserting the INTENDED behavior on purpose;
    # do not loosen these to match the bug.
    check("p-exhausted-uc -> route:exhausted_use_cases (both live Ops L3 use "
          "cases already sit in its enrollment history)",
          route_stopped.get('p-exhausted-uc'), 'route:exhausted_use_cases')
    check("p-oo-content -> route:sub_niche_excluded (the content row lists "
          "only Third-party PM; the account is Owner-operator)",
          route_stopped.get('p-oo-content'), 'route:sub_niche_excluded')
    check("p-thin-leasing -> route:no_live_row (Leasing/L2 sales row is Planning, not Live)",
          route_stopped.get('p-thin-leasing'), 'route:no_live_row')
    check("p-l2-catch -> route:no_live_row (same Leasing/L2 row, same reason)",
          route_stopped.get('p-l2-catch'), 'route:no_live_row')

    for rid in ('p-l4-pod', 'p-l4-men', 'p-l3-sales', 'p-thin-nodemand',
                'p-hook-approved', 'p-hook-rejected', 'p-hook-blank'):
        check(f"{rid} routes cleanly (a live row exists for its slice)", rid in routed_ids, True)

    research_stage = _new_stage('research')
    _person_list, stamps = research.research_list(routed, research_stage)
    research_stage.balance()
    research_dict = research_stage.to_dict()
    research_stopped = {s['id']: s['reason'] for s in research_dict['stopped']}
    research_flags = {f['id']: f['reason'] for f in research_dict['flags']}

    check("p-hook-approved passes research (never stopped)",
          'p-hook-approved' in research_stopped, False)
    check("... and carries research:already_approved",
          research_flags.get('p-hook-approved'), 'research:already_approved')
    check("p-hook-rejected -> research:hook_rejected",
          research_stopped.get('p-hook-rejected'), 'research:hook_rejected')
    check("p-hook-blank -> research:hook_pending (hook_status absent)",
          research_stopped.get('p-hook-blank'), 'research:hook_pending')

    stamped_ids = {s['record_id'] for s in stamps}
    check_in("p-hook-blank gets a hook_status stamp (tools/research never wrote one)",
             'p-hook-blank', stamped_ids)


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
    rc_sheet = _run_sibling('test_sheet_writeback (U1)', _tsw)
    rc_fill = _run_sibling('test_accounts_fill (U2)', _taf)
    rc_route = _run_sibling('test_route_run (U3)', _trr)
    rc_loop = _run_sibling('test_loop (daily driver)', _tl)

    print("=== test_planner: canonical fixtures -> route/research ===")
    for test in TESTS:
        try:
            test()
        except LedgerError as e:
            FAILURES.append(f"{test.__name__} raised LedgerError: {e}")
        except Exception as e:  # noqa: BLE001
            FAILURES.append(f"{test.__name__} raised {type(e).__name__}: {e}")

    if FAILURES or rc_sheet or rc_fill or rc_route or rc_loop:
        print(f"\n{len(FAILURES)} FAILURE(S) surfaced directly in test_planner.py:")
        for f in FAILURES:
            print(f"- {f}")
        return 1

    print(f"\nOK — test_sheet_writeback, test_accounts_fill, test_route_run, test_loop "
          f"all green, plus {len(TESTS)} canonical-fixture route/research check(s)")
    return 0


if __name__ == '__main__':
    sys.exit(main())
