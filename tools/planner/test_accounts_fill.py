"""
Tests for unit U2: `accounts.py` (nodes 2/3) and `fill.py` (node 4).
Stdlib only, zero network:

    python3 -m tools.planner.test_accounts_fill

Same FAILURES-list style as `tools/finder/test_finder.py` and
`tools/planner/test_sheet_writeback.py`.

One synthetic universe (`fixtures/attio_accounts.json`,
`attio_people.json`, `attio_enrollments.json`) is run end to end through
`pick_accounts` + `fill` — the "dry batch" tier of `context/process/
e2e-tests.md` — plus a handful of small, hand-built scenarios for two
reasons that are structurally impossible to reach in that one shared run
without either doubling up another reason's count or fighting the
precedence order `reasons.FILL_PRECEDENCE` fixes (see the two docstrings
below, `test_fill_no_lane_demand_isolated` and
`test_fill_catch_all_cap_isolated`, for exactly why).
"""
from __future__ import annotations

import dataclasses
import json
import os
from datetime import date

from tools.ingest.account_state import account_view
from tools.ingest.attio import Attio
from tools.ingest.ledger import Ledger, LedgerError

from .accounts import benched_emailable, flag_unqueued, pick_accounts, pick_cohort, read_cohort
from .fill import (
    LaneBudget, candidates, fill, fill_account, linkedin_active,
    other_channel_open, tried_use_cases,
)
from .models import CHANNEL_WINDOW_DAYS, CampaignRow, LINKEDIN_ACCOUNT_CAP, lane_key
from .reasons import FLAGS, REASONS

FAILURES: list[str] = []
_FIXTURES = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'fixtures')
TODAY = date(2026, 9, 15)

# Generous enough that nothing in the comprehensive run is blocked by
# demand — `test_fill_no_lane_demand_isolated` is the dedicated test for
# that reason instead (see its docstring for why it can't share this run).
# Every one of these tests predates the LinkedIn channel and is really
# testing Email-only behaviour: keying the budget under `lane_key('Email',
# ...)` and never giving LinkedIn a budget entry is what keeps every pick
# on Email exactly as before — a (lane, 'LinkedIn') pair simply never has
# budget, so it's never a survivor (`fill.choose_slice`'s own docstring).
GENEROUS_BUDGET = {
    lane_key('Email', 'podcast'): 20, lane_key('Email', 'mentorship'): 20,
    lane_key('Email', 'sales'): 20, lane_key('Email', 'content'): 50,
}


def check(label: str, got, want) -> None:
    if got != want:
        FAILURES.append(f"{label}\n     got  {got!r}\n     want {want!r}")


def _load(name: str) -> list[dict]:
    with open(os.path.join(_FIXTURES, name)) as f:
        doc = json.load(f)
    return next(iter(doc.values()))


# ------------------------------------------------------------------- fakes


class FakeAttio:
    """Only `.query` / `.referencing` / `.dry_run` — exactly what
    `accounts.py` and `fill.py` promise to call against, mirroring
    `tools/finder/test_finder.py`'s `FakeAttio`. `query` treats a leaf
    condition on a field this fixture doesn't model as always-true, the
    same forgiving match `tools/finder`'s fake uses, since these fixtures
    only ever exercise `niche`/`employee_range` server-side.

    Never implements a write. Any attempt records a call instead of doing
    anything, so `test_zero_writes` has something concrete to assert on.
    """

    def __init__(self, companies: list[dict], people: list[dict], enrollments: list[dict]):
        self._data = {'companies': companies, 'people': people,
                      'campaign_enrollments': enrollments}
        self.dry_run = True
        self.write_calls = 0

    @staticmethod
    def _value(record: dict, field: str):
        entries = (record.get('values') or {}).get(field)
        if not entries:
            return None
        first = entries[0]
        return first.get('value') or (first.get('option') or {}).get('title')

    def _matches(self, record: dict, filt) -> bool:
        if not filt:
            return True
        if '$and' in filt:
            return all(self._matches(record, f) for f in filt['$and'])
        if '$or' in filt:
            return any(self._matches(record, f) for f in filt['$or'])
        for key, want in filt.items():
            got = self._value(record, key)
            if got is None:
                continue
            if got != want:
                return False
        return True

    def query(self, obj: str, filter: dict | None = None, limit: int = 500) -> list[dict]:
        return [r for r in self._data.get(obj, []) if self._matches(r, filter)]

    def by_ids(self, obj: str, ids) -> dict[str, dict]:
        wanted = set(i for i in ids if i)
        return {Attio.record_id(r): r for r in self._data.get(obj, [])
                if Attio.record_id(r) in wanted}

    def referencing(self, obj: str, attribute: str, ids, target_object: str = 'people') -> list[dict]:
        wanted = set(i for i in ids if i)
        out = []
        for record in self._data.get(obj, []):
            for entry in (record.get('values') or {}).get(attribute) or []:
                if entry.get('target_record_id') in wanted:
                    out.append(record)
                    break
        return out

    def merge(self, *a, **k):
        self.write_calls += 1

    def append_multiselect(self, *a, **k):
        self.write_calls += 1

    def create(self, *a, **k):
        self.write_calls += 1


def _build_attio() -> FakeAttio:
    return FakeAttio(_load('attio_accounts.json'), _load('attio_people.json'),
                     _load('attio_enrollments.json'))


def _empty_account_view():
    """A synthetic, always-Available view with no one active yet — for the
    two isolated scenarios below, which need to test one precedence step in
    total isolation from everything else competing for the same account's
    cap or lane budget."""
    return account_view(None, [], [], today=TODAY)


# ----------------------------------------------------------- pick_accounts


def test_pick_accounts_reasons_and_flags_and_ordering() -> None:
    attio = _build_attio()
    ledger = Ledger('planner_test', vocabulary=REASONS, flag_vocabulary=FLAGS)
    stage = ledger.stage('accounts')

    picked, refill = pick_accounts(attio, 7, today=TODAY, stage=stage)
    stage.balance()

    picked_ids = {p.record_id for p in picked}
    stopped = {s.id: s.reason for s in stage._stopped}
    detail = {s.id: s.detail for s in stage._stopped}

    expected_picked = {
        'acct-full', 'acct-thin', 'acct-owner-op', 'acct-uc',
        'acct-hook-1', 'acct-hook-2', 'acct-hook-3',
    }
    check("picks exactly the 7 untouched Available accounts", picked_ids, expected_picked)

    check("acct-in-seq -> not_available (In sequence)",
          (stopped.get('acct-in-seq'), detail.get('acct-in-seq')),
          ('accounts:not_available', 'In sequence'))
    check("acct-cooling -> not_available (Cooling)",
          (stopped.get('acct-cooling'), detail.get('acct-cooling')),
          ('accounts:not_available', 'Cooling'))
    check("acct-engaged -> not_available (Engaged)",
          (stopped.get('acct-engaged'), detail.get('acct-engaged')),
          ('accounts:not_available', 'Engaged'))
    check("acct-blocked -> not_available (Blocked)",
          (stopped.get('acct-blocked'), detail.get('acct-blocked')),
          ('accounts:not_available', 'Blocked'))
    check("acct-exhausted -> not_available (Exhausted)",
          (stopped.get('acct-exhausted'), detail.get('acct-exhausted')),
          ('accounts:not_available', 'Exhausted'))
    check("acct-nodomain -> no_domain", stopped.get('acct-nodomain'), 'accounts:no_domain')
    check("acct-spare-1 -> over_batch", stopped.get('acct-spare-1'), 'accounts:over_batch')
    check("acct-spare-2 -> over_batch", stopped.get('acct-spare-2'), 'accounts:over_batch')

    # every one of the three `accounts:*` reasons fires, each on the right rows
    reasons_seen = {s.reason for s in stage._stopped}
    check("all three accounts:* reasons appear",
          reasons_seen, {'accounts:not_available', 'accounts:no_domain', 'accounts:over_batch'})

    # flags: refill_needed fires exactly once (acct-thin), not_in_queue is
    # exercised separately below (it needs its own attio stand-in)
    refill_flags = [f for f in stage._flags if f.reason == 'accounts:refill_needed']
    check("refill_needed fires exactly once", len(refill_flags), 1)
    check("refill_needed fires on acct-thin", refill_flags[0].id, 'acct-thin')
    check("refill_candidates holds exactly the acct-thin row",
          [r['record_id'] for r in refill], ['acct-thin'])
    check("acct-thin refill detail: 2 emailable in 2 slices",
          (refill[0]['benched_emailable'], refill[0]['distinct_slices']), (2, 2))

    # spare-1 and spare-2 TIE on benched count (1 each) — this is the
    # recency tie-break, not the primary sort (see
    # test_pick_accounts_new_order_ranks_bench_over_recency below for that):
    # re-run with room for one spare and confirm the OLDER touch (spare-1,
    # touched 2026-08-20) wins the last slot over the newer one (spare-2,
    # touched 2026-08-24).
    ledger2 = Ledger('planner_test_order', vocabulary=REASONS, flag_vocabulary=FLAGS)
    stage2 = ledger2.stage('accounts')
    picked2, _ = pick_accounts(attio, 8, today=TODAY, stage=stage2)
    stage2.balance()
    picked_ids2 = {p.record_id for p in picked2}
    check("one more slot picks the OLDER-touched spare", 'acct-spare-1' in picked_ids2, True)
    check("the NEWER-touched spare still waits", 'acct-spare-2' in picked_ids2, False)


def _order_company(rid: str, domain: str, catch_all: str | None = None) -> dict:
    return {'id': {'record_id': rid}, 'values': {
        'name': [{'value': rid}],
        'niche': [{'option': {'title': 'Property Management'}}],
        'employee_range': [{'option': {'title': '11-50'}}],
        'sub_niche': [],
        'domains': [{'domain': domain}],
        'catch_all': [{'option': {'title': catch_all}}] if catch_all else [],
        'account_status': [], 'do_not_contact': [], 'sweep_state': [],
    }}


def _order_person(rid: str, company_rid: str, slice_value: str,
                  verification: str = 'Verified') -> dict:
    return {'id': {'record_id': rid}, 'values': {
        'name': [{'first_name': 'X', 'last_name': 'Y', 'full_name': 'X Y'}],
        'company': [{'target_object': 'companies', 'target_record_id': company_rid}],
        'target_level': [{'option': {'title': 'L2'}}],
        'slice': [{'value': slice_value}],
        'email_addresses': [{'email_address': f'{rid}@example.com'}],
        'email_verification': [{'option': {'title': verification},
                                'active_from': '2026-09-15T00:00:00.000000000Z'}],
        'do_not_contact': [], 'contact_status': [],
    }}


def _order_enrollment(rid: str, company_rid: str, person_rid: str, last_contacted: str) -> dict:
    return {'id': {'record_id': rid}, 'values': {
        'company': [{'target_object': 'companies', 'target_record_id': company_rid}],
        'person': [{'target_object': 'people', 'target_record_id': person_rid}],
        'campaign_name': [{'value': 'Ops/l2/manager/11-250/owner-reporting'}],
        'last_contacted': [{'value': last_contacted}],
        'ended_date': [], 'interest_status': [],
    }}


def test_pick_accounts_new_order_ranks_bench_over_recency() -> None:
    """The 2026-09-15 fix, isolated from the shared fixture universe so the
    counts are unambiguous: bench depth is the PRIMARY sort, oldest
    last-touch only the tie-break.

    Four synthetic accounts, none of them sharing the big fixture's people
    or enrollments:

      - `acct-case1-new`: touched 2026-08-20 (Available — see the module's
        cooldown math), 3 benched people.
      - `acct-case1-old`: never touched, 1 benched person — standing in for
        "old, almost empty" (a literal ZERO can't reach this function; see
        `pick_accounts`'s own docstring for why `account_state` forces a
        truly empty Available account to Exhausted first).
      - `acct-case2-old`: touched 2026-02-01 (older than case1-new), 2
        benched people.
      - `acct-case2-new`: touched 2026-08-20 (same date as case1-new, i.e.
        "new" relative to case2-old), 1 benched person.

    Case 1 is the actual regression: under the OLD oldest-last-touch-first
    rule, `acct-case1-old` (never touched) would have sorted before
    `acct-case1-new` (touched), exactly the dry-day defect. Case 2 checks
    the same rule the other way round — more bench wins even when the
    richer account is ALSO the older one — so the fix isn't "recency lost,"
    it's "bench count is what's being sorted on now."
    """
    old_never = _order_company('acct-case1-old', 'case1old.example.com')
    new_rich = _order_company('acct-case1-new', 'case1new.example.com')
    old_rich = _order_company('acct-case2-old', 'case2old.example.com')
    new_thin = _order_company('acct-case2-new', 'case2new.example.com')
    companies = [old_never, new_rich, old_rich, new_thin]

    people = (
        [_order_person(f'p-case1-old-{i}', 'acct-case1-old', 'Ops/L2/content') for i in range(1)]
        + [_order_person(f'p-case1-new-{i}', 'acct-case1-new', f'Ops/L2/content/{i}')
           for i in range(3)]
        + [_order_person(f'p-case2-old-{i}', 'acct-case2-old', f'Ops/L2/content/{i}')
           for i in range(2)]
        + [_order_person(f'p-case2-new-{i}', 'acct-case2-new', 'Ops/L2/content') for i in range(1)]
    )
    enrollments = [
        _order_enrollment('enr-case1-new', 'acct-case1-new', 'p-case1-new-0', '2026-08-20'),
        _order_enrollment('enr-case2-old', 'acct-case2-old', 'p-case2-old-0', '2026-02-01'),
        _order_enrollment('enr-case2-new', 'acct-case2-new', 'p-case2-new-0', '2026-08-20'),
    ]

    ids = [Attio.record_id(c) for c in companies]
    people_by_company = {cid: [] for cid in ids}
    for p in people:
        for e in (p.get('values') or {}).get('company') or []:
            people_by_company[e['target_record_id']].append(p)
    enrollments_by_company = {cid: [] for cid in ids}
    for e in enrollments:
        for c in (e.get('values') or {}).get('company') or []:
            enrollments_by_company[c['target_record_id']].append(e)

    ledger = Ledger('planner_test_order2', vocabulary=REASONS, flag_vocabulary=FLAGS)
    stage = ledger.stage('accounts')
    picked, _ = pick_accounts(None, 4, today=TODAY, stage=stage,
                              universe=(companies, people_by_company, enrollments_by_company))
    stage.balance()

    order = [p.record_id for p in picked]
    check("all 4 synthetic accounts pass (none over batch)", len(order), 4)
    check("case 1: recently-touched 3-benched outranks never-touched 1-benched",
          order.index('acct-case1-new') < order.index('acct-case1-old'), True)
    check("case 2: old 2-benched outranks new 1-benched",
          order.index('acct-case2-old') < order.index('acct-case2-new'), True)
    check("bench count is the primary key: full order is new(3), old(2), old(1), new(1)",
          order, ['acct-case1-new', 'acct-case2-old', 'acct-case1-old', 'acct-case2-new'])


def test_pick_accounts_ranks_by_fillable_bench() -> None:
    """The 2026-09-15 cohort-dry-3 fix: `pick_accounts` ranks on FILLABLE
    bench (`accounts._fillable_bench`), not raw `benched_emailable` count —
    a catch-all domain can only ever spend ONE catch-all send per cycle
    (`CATCH_ALL_PER_ACCOUNT`, decisions.md) no matter how many catch-all
    people sit on its bench, so a pile of catch-all-only people is worth
    exactly the same one fillable slot as having just one.

    Five synthetic accounts, none touched (so ties fall to the rid
    tie-break, never recency):

      - `acct-fb-verified4`: catch_all unset, 4 Verified people -> fillable 4.
      - `acct-fb-overflow`: catch_all='Yes', 4 Verified + 1 Catch-all ->
        would be 5 uncapped, must read fillable 4 (the cap).
      - `acct-fb-verified2`: catch_all unset, 2 Verified -> fillable 2.
      - `acct-fb-catchall1`: catch_all='Yes', 1 Catch-all-only person ->
        fillable 1 (0 Verified + the 1-slot bonus).
      - `acct-fb-catchall10`: catch_all='Yes', 10 Catch-all-only people ->
        STILL fillable 1 — the whole point of the fix.
    """
    verified4 = _order_company('acct-fb-verified4', 'fbverified4.example.com')
    overflow = _order_company('acct-fb-overflow', 'fboverflow.example.com', catch_all='Yes')
    verified2 = _order_company('acct-fb-verified2', 'fbverified2.example.com')
    catchall1 = _order_company('acct-fb-catchall1', 'fbcatchall1.example.com', catch_all='Yes')
    catchall10 = _order_company('acct-fb-catchall10', 'fbcatchall10.example.com', catch_all='Yes')
    companies = [verified4, overflow, verified2, catchall1, catchall10]

    people = (
        [_order_person(f'p-fbv4-{i}', 'acct-fb-verified4', f'Ops/L2/content/{i}')
         for i in range(4)]
        + [_order_person(f'p-fbov-v{i}', 'acct-fb-overflow', f'Ops/L2/content/{i}')
           for i in range(4)]
        + [_order_person('p-fbov-ca', 'acct-fb-overflow', 'Ops/L2/sales', 'Catch-all')]
        + [_order_person(f'p-fbv2-{i}', 'acct-fb-verified2', f'Ops/L2/content/{i}')
           for i in range(2)]
        + [_order_person('p-fbca1-0', 'acct-fb-catchall1', 'Ops/L2/content', 'Catch-all')]
        + [_order_person(f'p-fbca10-{i}', 'acct-fb-catchall10', 'Ops/L2/content', 'Catch-all')
           for i in range(10)]
    )

    ids = [Attio.record_id(c) for c in companies]
    people_by_company = {cid: [] for cid in ids}
    for p in people:
        for e in (p.get('values') or {}).get('company') or []:
            people_by_company[e['target_record_id']].append(p)
    enrollments_by_company = {cid: [] for cid in ids}

    ledger = Ledger('planner_test_fillable', vocabulary=REASONS, flag_vocabulary=FLAGS)
    stage = ledger.stage('accounts')
    picked, _refill = pick_accounts(
        None, 5, today=TODAY, stage=stage,
        universe=(companies, people_by_company, enrollments_by_company))
    stage.balance()

    by_id = {p.record_id: p for p in picked}
    check("all 5 synthetic accounts pass (none over batch)", len(picked), 5)

    check("verified4 reads fillable 4", by_id['acct-fb-verified4'].fillable, 4)
    check("verified2 reads fillable 2", by_id['acct-fb-verified2'].fillable, 2)
    check("catchall1 reads fillable 1", by_id['acct-fb-catchall1'].fillable, 1)
    check("catchall10 STILL reads fillable 1, not 10", by_id['acct-fb-catchall10'].fillable, 1)
    check("fillable never exceeds 4: 4 Verified + 1 Catch-all caps at 4, not 5",
          by_id['acct-fb-overflow'].fillable, 4)
    check("fillable never exceeds 4, across every pick in this run",
          all(p.fillable <= 4 for p in picked), True)

    order = [p.record_id for p in picked]
    check("a catch-all account with 10 catch-all-only people ranks BELOW "
          "a verified account with 4",
          order.index('acct-fb-verified4') < order.index('acct-fb-catchall10'), True)
    check("a verified account with 2 ranks ABOVE a catch-all account with 1 fillable",
          order.index('acct-fb-verified2') < order.index('acct-fb-catchall1'), True)

    check("to_dict carries fillable",
          by_id['acct-fb-verified4'].to_dict()['fillable'], 4)
    check("to_dict carries fillable for the capped account too",
          by_id['acct-fb-overflow'].to_dict()['fillable'], 4)


def test_read_cohort_parses_first_column_in_file_order() -> None:
    import tempfile
    with tempfile.TemporaryDirectory() as tmp:
        path = os.path.join(tmp, 'cohort.txt')
        with open(path, 'w') as f:
            f.write('acct-full\tfull.example.com\tFull Co\n')
            f.write('\n')  # blank lines are skipped
            f.write('acct-thin\tthin.example.com\tThin Co\n')
        check('read_cohort keeps file order, id column only',
              read_cohort(path), ['acct-full', 'acct-thin'])


def test_pick_cohort_arrives_only_the_cohort_ids() -> None:
    """The `--cohort PATH` variant of node 2 (Luka, 2026-09-15 evening):
    exactly the cohort ids arrive, in file order — not the shared fixture
    universe's other 15+ companies, even though they're sitting right there
    in the same fake Attio. `acct-full` and `acct-thin` are both a real
    Available account from `test_pick_accounts_reasons_and_flags_and_
    ordering`'s own fixture; `acct-in-seq` is Available's opposite (In
    sequence); `acct-does-not-exist` has no company record at all.
    """
    attio = _build_attio()
    cohort_ids = ['acct-full', 'acct-in-seq', 'acct-does-not-exist', 'acct-thin']
    ledger = Ledger('planner_test_cohort', vocabulary=REASONS, flag_vocabulary=FLAGS)
    stage = ledger.stage('accounts')

    picked, refill = pick_cohort(attio, cohort_ids, today=TODAY, stage=stage)
    stage.balance()

    check('arrived is exactly the 4 cohort ids, no more',
          set(stage._arrived), set(cohort_ids))
    check('every OTHER Available account in the universe was never arrived',
          any(rid in stage._arrived for rid in ('acct-owner-op', 'acct-uc', 'acct-spare-1')),
          False)

    picked_ids = [p.record_id for p in picked]
    check('picked is exactly the two workable ids, in cohort file order',
          picked_ids, ['acct-full', 'acct-thin'])

    stopped = {s.id: s.reason for s in stage._stopped}
    detail = {s.id: s.detail for s in stage._stopped}
    check('acct-in-seq -> accounts:not_available (existing reason, not a cohort-only one)',
          (stopped.get('acct-in-seq'), detail.get('acct-in-seq')),
          ('accounts:not_available', 'In sequence'))
    check('acct-does-not-exist -> accounts:cohort_unavailable (new reason)',
          stopped.get('acct-does-not-exist'), 'accounts:cohort_unavailable')

    check('acct-thin still flags refill_needed, same as pick_accounts',
          [r['record_id'] for r in refill], ['acct-thin'])


def test_pick_cohort_never_reorders_by_bench_or_recency() -> None:
    """Order is the cohort FILE's order, never bench-depth or last-touch —
    the whole point of a cohort is that a human already chose the batch."""
    attio = _build_attio()
    # acct-thin (2 benched) listed BEFORE acct-full (4 benched): under
    # pick_accounts's own ranking acct-full would sort first; pick_cohort
    # must keep the file's order regardless.
    cohort_ids = ['acct-thin', 'acct-full']
    stage = Ledger('planner_test_cohort_order', vocabulary=REASONS,
                   flag_vocabulary=FLAGS).stage('accounts')
    picked, _refill = pick_cohort(attio, cohort_ids, today=TODAY, stage=stage)
    stage.balance()
    check('picked order mirrors the cohort file, not bench depth',
          [p.record_id for p in picked], ['acct-thin', 'acct-full'])


def test_benched_emailable() -> None:
    attio = _build_attio()
    people = attio.query('people')
    by_id = {Attio.record_id(p): p for p in people}
    full_people = [p for p in people
                   if any(e.get('target_record_id') == 'acct-full'
                          for e in (p.get('values') or {}).get('company') or [])]
    view = _empty_account_view()
    count, distinct, slices = benched_emailable(full_people, view)
    check("acct-full has well over 4 distinct slices (no refill flag)", distinct >= 4, True)

    thin_people = [p for p in people
                   if any(e.get('target_record_id') == 'acct-thin'
                          for e in (p.get('values') or {}).get('company') or [])]
    count, distinct, slices = benched_emailable(thin_people, view)
    check("acct-thin: 2 emailable in 2 distinct slices", (count, distinct), (2, 2))


# ------------------------------------------------------------------- fill


def test_fill_comprehensive_run() -> None:
    """One `pick_accounts` + `fill` pass over the whole fixture universe —
    the dry-batch tier. `p-l2-catch2` is deliberately dropped from the
    people list handed to `fill` for `acct-full` alone (see the comment at
    the drop site): with `reasons.FILL_PRECEDENCE` checking `account_cap`
    BEFORE `catch_all_cap` (confirmed against the real `reasons.py`,
    unit U1's file, not a guess), a Catch-all candidate who arrives at the
    exact moment the account's 4th slot is already taken always reads as
    "account at cap," never "catch-all cap" — the two reasons can never
    both fire in the same 4-slot account when the catch-all pick IS the
    4th slot. `test_fill_catch_all_cap_isolated` below demonstrates
    `fill:catch_all_cap` on its own, with headroom to spare, which is the
    only way to reach it at all.
    """
    attio = _build_attio()
    accounts_ledger = Ledger('planner_test', vocabulary=REASONS, flag_vocabulary=FLAGS)
    accounts_stage = accounts_ledger.stage('accounts')
    picked, refill = pick_accounts(attio, 7, today=TODAY, stage=accounts_stage)
    accounts_stage.balance()

    fill_accounts = []
    for account in picked:
        if account.record_id == 'acct-full':
            trimmed = tuple(p for p in account.people if Attio.record_id(p) != 'p-l2-catch2')
            account = dataclasses.replace(account, people=trimmed)
        fill_accounts.append(account)

    fill_ledger = Ledger('planner_test', vocabulary=REASONS, flag_vocabulary=FLAGS)
    fill_stage = fill_ledger.stage('fill')
    budget = LaneBudget(dict(GENEROUS_BUDGET))
    picks, reverify = fill(fill_accounts, budget, fill_stage, today=TODAY)
    fill_stage.balance()

    stopped = {s.id: s.reason for s in fill_stage._stopped}
    pick_ids = {p.record_id for p in picks}

    # every fill:* reason this run is responsible for, exactly once
    expected_singletons = {
        'p-dnc': 'fill:person_suppressed',
        'p-no-email': 'fill:no_email',
        'p-invalid': 'fill:not_verified',
        'p-no-slice': 'fill:no_slice',
        'p-wrong-lane': 'fill:lane_mismatch',   # worked L3 on mentorship, an L4-only lane since 2026-10-04
        'p-l3-dupe': 'fill:slice_taken',
        'p-l1-over': 'fill:account_cap',
        'p-stale': 'fill:bench_stale',
    }
    for rid, reason in expected_singletons.items():
        check(f"{rid} -> {reason}", stopped.get(rid), reason)

    reasons_seen = {s.reason for s in fill_stage._stopped}
    check("this run's own share of fill:* reasons, no duplicates elsewhere",
          reasons_seen, set(expected_singletons.values()))

    for rid in ('p-l4-pod', 'p-l4-men', 'p-l3-sales', 'p-l2-catch', 'p-thin-nodemand',
               'p-thin-leasing', 'p-oo-content', 'p-exhausted-uc',
               'p-hook-approved', 'p-hook-rejected', 'p-hook-blank'):
        check(f"{rid} passes fill", rid in pick_ids, True)

    check("reverify_candidates holds exactly p-stale",
          [r['record_id'] for r in reverify], ['p-stale'])

    catch_all_flags = [f for f in fill_stage._flags if f.reason == 'fill:catch_all_used']
    check("exactly one catch_all_used flag (acct-full's p-l2-catch)", len(catch_all_flags), 1)
    check("it's p-l2-catch", catch_all_flags[0].id if catch_all_flags else None, 'p-l2-catch')

    # no account ever exceeds ACCOUNT_CAP; no two picks at one account
    # carry colliding slices; at most one Catch-all per account
    by_account: dict[str, list] = {}
    for pick in picks:
        by_account.setdefault(pick.account_id, []).append(pick)
    from tools.ingest.account_state import ACCOUNT_CAP, slices_collide
    for account_id, account_picks in by_account.items():
        check(f"{account_id} within ACCOUNT_CAP", len(account_picks) <= ACCOUNT_CAP, True)
        for i, a in enumerate(account_picks):
            for b in account_picks[i + 1:]:
                check(f"{account_id}: {a.record_id} vs {b.record_id} don't collide",
                      slices_collide(a.slice, b.slice), False)
        catch_alls = [p for p in account_picks if p.verification == 'Catch-all']
        check(f"{account_id}: at most one Catch-all", len(catch_alls) <= 1, True)

    remaining = budget.remaining()
    check("LaneBudget never goes negative", all(v >= 0 for v in remaining.values()), True)
    check("spent + remaining == planned", {
        lane: remaining[lane] + budget.spent()[lane] for lane in GENEROUS_BUDGET
    }, GENEROUS_BUDGET)


def test_fill_no_lane_demand_isolated() -> None:
    """`fill:no_lane_demand` needs the shared 'sales' lane to already read 0
    at the moment a lane-valid, otherwise-clean candidate is evaluated.
    In the comprehensive run above the 'sales' lane is deliberately kept
    generous so NOTHING there is blocked by demand (that run already has
    its own required reason for every other row; adding scarcity would
    either starve `p-thin-leasing`'s "passes fill" case or double up
    `fill:no_lane_demand` across more than one row, since `p-thin-nodemand`
    (L3) is always evaluated before `p-thin-leasing` (L2) at the same
    account under `LEVEL_RANK` — whichever of the two hits an exhausted
    lane first, the other hits it right behind). So this reason gets its
    own tiny, deliberately starved scenario instead: `p-thin-nodemand`'s
    real fixture record, alone, against a 'sales' budget of zero.
    """
    attio = _build_attio()
    person = next(p for p in attio.query('people') if Attio.record_id(p) == 'p-thin-nodemand')
    account = _isolated_account('acct-thin', [person])

    ledger = Ledger('planner_test_isolated', vocabulary=REASONS, flag_vocabulary=FLAGS)
    stage = ledger.stage('fill')
    budget = LaneBudget({lane_key('Email', 'sales'): 0})
    picks, reverify = fill_account(account, budget, stage, today=TODAY)
    stage.balance()

    check("no picks", picks, [])
    check("p-thin-nodemand -> no_lane_demand once sales is spent",
          stage._stopped[0].reason if stage._stopped else None, 'fill:no_lane_demand')
    check("budget never went negative", budget.remaining()[lane_key('Email', 'sales')] >= 0, True)


def test_fill_catch_all_cap_isolated() -> None:
    """`fill:catch_all_cap` needs `catch_all_used >= CATCH_ALL_PER_ACCOUNT`
    while `taken < ACCOUNT_CAP` — i.e. room still left in the account. In
    the comprehensive run, the account's 4th and last slot IS the
    Catch-all pick (`p-l2-catch`), so the very next candidate always reads
    `account_cap` first (see that test's docstring). Give the same two
    real Catch-all records room to spare (a fresh, empty account view) and
    the intended reason for the second one shows up on its own.
    """
    attio = _build_attio()
    people_by_id = {Attio.record_id(p): p for p in attio.query('people')}
    ordered = [people_by_id['p-l2-catch'], people_by_id['p-l2-catch2']]
    account = _isolated_account('acct-full', ordered)

    ledger = Ledger('planner_test_isolated', vocabulary=REASONS, flag_vocabulary=FLAGS)
    stage = ledger.stage('fill')
    budget = LaneBudget({lane_key('Email', 'sales'): 10})
    picks, _ = fill_account(account, budget, stage, today=TODAY)
    stage.balance()

    check("exactly one pick (the first Catch-all)", [p.record_id for p in picks], ['p-l2-catch'])
    check("the second Catch-all hits catch_all_cap, not account_cap",
          stage._stopped[0].reason if stage._stopped else None, 'fill:catch_all_cap')



def test_fill_derives_slice_when_blank() -> None:
    """Nobody on the bench carried a slice on 2026-09-15; fill must derive
    function × level from the record and take the approach from the lane
    with demand, flag it, and stop a row it cannot derive as no_slice."""
    import copy
    attio = _build_attio()
    base = next(p for p in attio.query('people') if Attio.record_id(p) == 'p-no-slice')
    derivable = copy.deepcopy(base)
    derivable['id'] = {'record_id': 'p-derive'}
    derivable['values']['role_type'] = [{'option': {'title': 'Leasing'}}]
    derivable['values']['target_level'] = [{'option': {'title': 'L2'}}]
    owner = copy.deepcopy(base)
    owner['id'] = {'record_id': 'p-derive-l4'}
    owner['values']['target_level'] = [{'option': {'title': 'L4'}}]  # no role_type: owner reads as Ops
    account = _isolated_account('acct-derive', [owner, derivable, base])

    ledger = Ledger('planner_test_isolated', vocabulary=REASONS, flag_vocabulary=FLAGS)
    stage = ledger.stage('fill')
    budget = LaneBudget({lane_key('Email', 'sales'): 0, lane_key('Email', 'content'): 5, lane_key('Email', 'podcast'): 0, lane_key('Email', 'mentorship'): 5})
    picks, _ = fill_account(account, budget, stage, today=TODAY)
    stage.balance()

    by_id = {p.record_id: p for p in picks}
    check("L2 with role_type is picked with a derived slice on the lane that has demand",
          (by_id.get('p-derive').slice if 'p-derive' in by_id else None), 'Leasing/L2/content')
    check("L4 without role_type reads as Ops and takes the L4 lane with demand",
          (by_id.get('p-derive-l4').slice if 'p-derive-l4' in by_id else None), 'Ops/L4/mentorship')
    check("derived picks are flagged", sorted(f.reason for f in stage._flags) if hasattr(stage, '_flags') else 'n/a',
          ['fill:slice_derived', 'fill:slice_derived'] if hasattr(stage, '_flags') else 'n/a')
    check("pick carries slice_derived", by_id['p-derive'].slice_derived if 'p-derive' in by_id else None, True)
    check("the L2 with no role_type still stops as no_slice",
          [s.reason for s in stage._stopped], ['fill:no_slice'])


def test_fill_relanes_a_never_worked_person_with_a_baked_in_slice() -> None:
    """The finder/ingest of 2026-09-15 wrote `.../sales` on everyone. For a
    person with no enrollment history the lane is the plan's decision ONLY
    when the baked approach is not valid for their level. Since 2026-10-04
    `sales` is a lane at every level (`LANE_FOR_LEVEL`), so a baked
    `Ops/L4/sales` or `Ops/L1/sales` simply stands; a never-worked L3
    carrying `mentorship` (no longer an L3 lane) is re-laned; a worked
    person keeps their slice."""
    import copy
    attio = _build_attio()
    base = next(p for p in attio.query('people') if Attio.record_id(p) == 'p-no-slice')
    def person(rid, level, slice_value):
        p = copy.deepcopy(base); p['id'] = {'record_id': rid}
        p['values']['target_level'] = [{'option': {'title': level}}]
        p['values']['role_type'] = [{'option': {'title': 'Operations'}}]
        p['values']['slice'] = [{'value': slice_value}]
        return p
    owner = person('p-baked-l4', 'L4', 'Ops/L4/sales')
    ic = person('p-baked-l1', 'L1', 'Ops/L1/sales')
    worked = person('p-worked-l3', 'L3', 'Ops/L3/sales')
    stale_lane = person('p-x-baked-l3', 'L3', 'Ops/L3/mentorship')  # sorts after p-worked-l3
    enrollment = {'id': {'record_id': 'enr-w'}, 'values': {
        'person': [{'target_object': 'people', 'target_record_id': 'p-worked-l3'}],
        'campaign_name': [{'value': 'sales/Ops/L3/Head/11-250/owner-reporting'}]}}
    account = _isolated_account('acct-baked', [owner, ic, worked, stale_lane])
    account = type(account)(**{**account.__dict__, 'enrollments': (enrollment,)})

    ledger = Ledger('planner_test_isolated', vocabulary=REASONS, flag_vocabulary=FLAGS)
    stage = ledger.stage('fill')
    budget = LaneBudget({lane_key('Email', 'sales'): 5, lane_key('Email', 'content'): 5, lane_key('Email', 'podcast'): 5, lane_key('Email', 'mentorship'): 5})
    picks, _ = fill_account(account, budget, stage, today=TODAY)
    stage.balance()
    by_id = {p.record_id: p for p in picks}
    check("never-worked L4 with a baked sales slice keeps it (sales is an L4 lane)",
          by_id['p-baked-l4'].slice if 'p-baked-l4' in by_id else None, 'Ops/L4/sales')
    check("never-worked L1 with a baked sales slice keeps it (sales is an L1 lane)",
          by_id['p-baked-l1'].slice if 'p-baked-l1' in by_id else None, 'Ops/L1/sales')
    check("a worked L3 keeps the sales slice",
          by_id['p-worked-l3'].slice if 'p-worked-l3' in by_id else None, 'Ops/L3/sales')
    check("never-worked L3 baked on mentorship is re-laned to the free L3 lane, podcast",
          by_id['p-x-baked-l3'].slice if 'p-x-baked-l3' in by_id else None, 'Ops/L3/podcast')
    check("only the re-laned pick carries slice_derived",
          sorted(rid for rid, p in by_id.items() if p.slice_derived), ['p-x-baked-l3'])


def _blank_slice_person(rid: str, level: str, role_type: str = 'Operations') -> dict:
    """A never-worked person with NO slice on record — the common
    2026-09-15 shape (0 of 2,174 benched people carried one) — so
    `fill_account` always runs `derive_slice` for them."""
    return {'id': {'record_id': rid}, 'values': {
        'name': [{'full_name': rid}],
        'target_level': [{'option': {'title': level}}],
        'role_type': [{'option': {'title': role_type}}],
        'slice': [],
        'email_addresses': [{'email_address': f'{rid}@example.com'}],
        'email_verification': [{'option': {'title': 'Verified'},
                                'active_from': '2026-09-15T00:00:00.000000000Z'}],
        'do_not_contact': [], 'contact_status': [],
    }}


def test_derive_slice_avoids_collision_between_never_worked_siblings() -> None:
    """Two never-worked Ops/L2 people at one account, demand open in both
    `sales` and `content`: the old `derive_slice` picked "first lane with
    demand" for both, so the second collided and died `fill:slice_taken`
    while `content` sat unused. The fix must land them on two distinct
    slices and pick both (the 85-vs-100 gap, decisions.md 2026-09-15)."""
    p1 = _blank_slice_person('p-sib-1', 'L2')
    p2 = _blank_slice_person('p-sib-2', 'L2')
    account = _isolated_account('acct-siblings', [p1, p2])

    ledger = Ledger('planner_test_isolated', vocabulary=REASONS, flag_vocabulary=FLAGS)
    stage = ledger.stage('fill')
    budget = LaneBudget({lane_key('Email', 'sales'): 5, lane_key('Email', 'content'): 5})
    picks, _ = fill_account(account, budget, stage, today=TODAY)
    stage.balance()

    by_id = {p.record_id: p for p in picks}
    check("both siblings picked", set(by_id), {'p-sib-1', 'p-sib-2'})
    check("first sibling lands on Ops/L2/sales",
          by_id.get('p-sib-1').slice if 'p-sib-1' in by_id else None, 'Ops/L2/sales')
    check("second sibling lands on the OTHER lane, Ops/L2/content",
          by_id.get('p-sib-2').slice if 'p-sib-2' in by_id else None, 'Ops/L2/content')
    check("no stops at all — both cleared distinct slices", stage._stopped, [])


def test_derive_slice_gives_l3_two_distinct_lanes() -> None:
    """Three never-worked Ops/L3 people, demand open in every lane: L3 has
    exactly two lanes since 2026-10-04 (`LANE_FOR_LEVEL['L3']` = sales,
    podcast — mentorship is C-suite only now), so the first two land on
    sales and podcast in that order and the third, with no free L3 lane
    left, stops honestly `fill:slice_taken`."""
    people = [_blank_slice_person(f'p-l3-{i}', 'L3') for i in range(3)]
    account = _isolated_account('acct-l3-triple', people)

    ledger = Ledger('planner_test_isolated', vocabulary=REASONS, flag_vocabulary=FLAGS)
    stage = ledger.stage('fill')
    budget = LaneBudget({lane_key('Email', lane): 5
                         for lane in ('sales', 'podcast', 'mentorship', 'content')})
    picks, _ = fill_account(account, budget, stage, today=TODAY)
    stage.balance()

    check("two distinct slices, sales then podcast",
          [p.slice for p in picks], ['Ops/L3/sales', 'Ops/L3/podcast'])
    check("the third L3 stops slice_taken (no mentorship/content lane at L3)",
          [(s.id, s.reason) for s in stage._stopped], [('p-l3-2', 'fill:slice_taken')])


def test_lanes_per_level() -> None:
    """Luka's 2026-09-30 plan, as `LANE_FOR_LEVEL` encodes it (fill order =
    tuple order): L4 sales, podcast, mentorship, content; L3 sales, podcast;
    L2 sales, content; L1 sales, content. Proven through `fill_account`:
    never-worked siblings at one account, demand open in all four lanes,
    land on exactly their level's lanes, in order, and nobody beyond."""
    from .models import LANE_FOR_LEVEL
    want = {'L4': ['sales', 'podcast', 'mentorship', 'content'], 'L3': ['sales', 'podcast'],
            'L2': ['sales', 'content'], 'L1': ['sales', 'content']}
    check("LANE_FOR_LEVEL is the plan", {k: list(v) for k, v in LANE_FOR_LEVEL.items()}, want)

    for level, lanes in want.items():
        people = [_blank_slice_person(f'p-{level.lower()}-{i}', level) for i in range(5)]
        account = _isolated_account(f'acct-lanes-{level}', people)
        ledger = Ledger('planner_test_isolated', vocabulary=REASONS, flag_vocabulary=FLAGS)
        stage = ledger.stage('fill')
        budget = LaneBudget({lane_key('Email', lane): 5
                             for lane in ('sales', 'podcast', 'mentorship', 'content')})
        picks, _ = fill_account(account, budget, stage, today=TODAY)
        stage.balance()
        check(f"{level}: siblings land on exactly {lanes}, in order",
              [p.lane for p in picks], lanes[:4])


def test_derive_slice_falls_back_to_slice_taken_when_every_lane_collides() -> None:
    """Two never-worked Ops/L2 people, but ONLY `sales` has demand this
    cycle (content is fully spent): the first takes `Ops/L2/sales`, and the
    second — with no non-colliding lane left to fall back to — must land on
    the SAME slice and stop honestly as `fill:slice_taken`, not silently
    vanish or double-book the lane."""
    p1 = _blank_slice_person('p-clash-1', 'L2')
    p2 = _blank_slice_person('p-clash-2', 'L2')
    account = _isolated_account('acct-clash', [p1, p2])

    ledger = Ledger('planner_test_isolated', vocabulary=REASONS, flag_vocabulary=FLAGS)
    stage = ledger.stage('fill')
    budget = LaneBudget({lane_key('Email', 'sales'): 5, lane_key('Email', 'content'): 0})
    picks, _ = fill_account(account, budget, stage, today=TODAY)
    stage.balance()

    check("only the first sibling is picked", [p.record_id for p in picks], ['p-clash-1'])
    check("it takes Ops/L2/sales", picks[0].slice, 'Ops/L2/sales')
    check("the second stops slice_taken, not no_slice or silently dropped",
          [s.reason for s in stage._stopped], ['fill:slice_taken'])


# ------------------------------------------------------- LinkedIn / channel


def _channel_person(rid: str, level: str, *, role_type: str = 'Operations',
                    email: str | None = 'x@example.com', verification: str | None = 'Verified',
                    linkedin: str | None = None) -> dict:
    """Like `_blank_slice_person`, but with full control over email vs
    LinkedIn reachability — exactly what the channel tests below need to
    isolate."""
    values: dict = {
        'name': [{'full_name': rid}],
        'target_level': [{'option': {'title': level}}],
        'role_type': [{'option': {'title': role_type}}],
        'slice': [],
        'do_not_contact': [], 'contact_status': [],
    }
    if email is not None:
        values['email_addresses'] = [{'email_address': email}]
    else:
        values['email_addresses'] = []
    if verification is not None:
        values['email_verification'] = [{'option': {'title': verification},
                                         'active_from': '2026-09-15T00:00:00.000000000Z'}]
    if linkedin is not None:
        values['linkedin'] = [{'value': linkedin}]
    return {'id': {'record_id': rid}, 'values': values}


def _channel_enrollment(record_id: str, person_id: str, channel: str, enrolled_date: str, *,
                        outcome: str | None = None) -> dict:
    values: dict = {
        'person': [{'target_record_id': person_id}],
        'channel': [{'option': {'title': channel}}],
        'enrolled_date': [{'value': enrolled_date}],
    }
    if outcome is not None:
        values['outcome'] = [{'value': outcome}]
    return {'id': {'record_id': record_id}, 'values': values}


def _isolated_account_full(record_id: str, people: list[dict], enrollments: tuple = ()):
    """`_isolated_account`, plus real `enrollments` — the LinkedIn/channel
    tests need `account.enrollments` populated to exercise
    `fill.other_channel_open` / `fill.linkedin_active`."""
    from .models import AccountPick
    return AccountPick(
        record_id=record_id, name=record_id, domain=None, employee_range='11-50',
        sub_niches=(), view=_empty_account_view(), last_touch=None,
        benched_emailable=len(people), distinct_slices=0,
        company={'id': {'record_id': record_id}, 'values': {}},
        people=tuple(people), enrollments=tuple(enrollments),
    )


_LINKEDIN_SALES_ROW = CampaignRow(
    name='li/sales/L3/Ops/no-note', campaign_id='hr-sales', niche='Property Management',
    sub_niches=(), target_level='L3', persona='Department Head', employee_range='11-50',
    use_case='sales-general', required_vars=(), status='Live', approach='sales', function=None,
    row=1, channel='LinkedIn', variant='no-note', target_levels=('L3',),
    personas=('Department Head',),
)
_EMAIL_SALES_ROW = CampaignRow(
    name='sales/Ops/L3/Head/11-50/sales-general', campaign_id='cid-sales',
    niche='Property Management', sub_niches=(), target_level='L3', persona='Department Head',
    employee_range='11-50', use_case='sales-general', required_vars=(), status='Live',
    approach='sales', function=None, row=2, channel='Email', target_levels=('L3',),
    personas=('Department Head',),
)


def test_fill_linkedin_url_no_email_fills_linkedin_lane() -> None:
    """A person with a LinkedIn URL and no email at all, on a tab whose
    only live row for this slice is LinkedIn, fills the LinkedIn lane —
    the LinkedIn-block launch's core scenario (today every Email row is
    not Live, so this is the everyday case, not an edge case)."""
    person = _channel_person('p-li-only', 'L3', email=None, verification=None,
                             linkedin='linkedin.com/in/p-li-only')
    account = _isolated_account_full('acct-li', [person])
    budget = LaneBudget({lane_key('LinkedIn', 'sales'): 5})

    ledger = Ledger('planner_test_isolated', vocabulary=REASONS, flag_vocabulary=FLAGS)
    stage = ledger.stage('fill')
    picks, _ = fill_account(account, budget, stage, today=TODAY, rows=[_LINKEDIN_SALES_ROW])
    stage.balance()

    check("the person is picked", [p.record_id for p in picks], ['p-li-only'])
    check("channel is LinkedIn", picks[0].channel, 'LinkedIn')
    check("lane is sales", picks[0].lane, 'sales')
    check("the pick carries the LinkedIn URL", picks[0].linkedin, 'linkedin.com/in/p-li-only')
    check("arrived == passed + stopped", len(stage._arrived), len(stage._passed) + len(stage._stopped_ids))


def test_fill_no_email_on_an_email_only_tab() -> None:
    """The SAME kind of person (no email, has a LinkedIn URL) on a tab
    whose only live row for this slice is EMAIL: Email is the only lane
    with budget, so it's the only survivor and the chosen channel — and a
    person with no email address at all stops `fill:no_email`, exactly
    today's behaviour, byte-for-byte."""
    person = _channel_person('p-no-email-2', 'L3', email=None, verification=None,
                             linkedin='linkedin.com/in/p-no-email-2')
    account = _isolated_account_full('acct-email-only', [person])
    budget = LaneBudget({lane_key('Email', 'sales'): 5})

    ledger = Ledger('planner_test_isolated', vocabulary=REASONS, flag_vocabulary=FLAGS)
    stage = ledger.stage('fill')
    picks, _ = fill_account(account, budget, stage, today=TODAY, rows=[_EMAIL_SALES_ROW])
    stage.balance()

    check("nobody picked", picks, [])
    check("stops fill:no_email (Email was the only channel with budget)",
         stage._stopped[0].reason if stage._stopped else None, 'fill:no_email')


def test_fill_no_linkedin_url_on_a_linkedin_only_tab() -> None:
    """A person with an email but no LinkedIn URL, on a tab whose only
    live row for this slice is LinkedIn (LinkedIn is the only lane with
    budget): stops `fill:no_linkedin_url`, never `fill:no_email` — Email
    reachability is never even asked because Email was never the chosen
    channel."""
    person = _channel_person('p-no-url', 'L3', email='p-no-url@example.com',
                             verification='Verified', linkedin=None)
    account = _isolated_account_full('acct-li-only', [person])
    budget = LaneBudget({lane_key('LinkedIn', 'sales'): 5})

    ledger = Ledger('planner_test_isolated', vocabulary=REASONS, flag_vocabulary=FLAGS)
    stage = ledger.stage('fill')
    picks, _ = fill_account(account, budget, stage, today=TODAY, rows=[_LINKEDIN_SALES_ROW])
    stage.balance()

    check("nobody picked", picks, [])
    check("stops fill:no_linkedin_url", stage._stopped[0].reason if stage._stopped else None,
         'fill:no_linkedin_url')


def test_fill_channel_busy_email_open_blocks_linkedin() -> None:
    """A person otherwise headed for LinkedIn (LinkedIn is the only lane
    with budget, they carry a URL) but with an OPEN Email enrollment from
    3 days ago (well inside the 14-day window, `models.CHANNEL_WINDOW_
    DAYS`) stops `fill:channel_busy` — one channel per person per 14 days,
    decisions.md."""
    person = _channel_person('p-busy-1', 'L3', email='p-busy-1@example.com',
                             verification='Verified', linkedin='linkedin.com/in/p-busy-1')
    enrolled = (TODAY - __import__('datetime').timedelta(days=3)).isoformat()
    enrollment = _channel_enrollment('enr-busy-1', 'p-busy-1', 'Email', enrolled)
    account = _isolated_account_full('acct-busy-1', [person], (enrollment,))
    budget = LaneBudget({lane_key('LinkedIn', 'sales'): 5})

    ledger = Ledger('planner_test_isolated', vocabulary=REASONS, flag_vocabulary=FLAGS)
    stage = ledger.stage('fill')
    picks, _ = fill_account(account, budget, stage, today=TODAY, rows=[_LINKEDIN_SALES_ROW])
    stage.balance()

    check("nobody picked", picks, [])
    check("stops fill:channel_busy", stage._stopped[0].reason if stage._stopped else None,
         'fill:channel_busy')

    # the pure helper directly, no ledger needed
    check("other_channel_open() itself says True",
         other_channel_open('p-busy-1', [enrollment], 'LinkedIn', TODAY), True)
    check("...but False for the SAME channel (Email chosen, Email already open)",
         other_channel_open('p-busy-1', [enrollment], 'Email', TODAY), False)


def test_fill_channel_busy_mirror_linkedin_open_blocks_email() -> None:
    """The mirror case: a person headed for Email (Email is the only lane
    with budget) with an open LinkedIn enrollment 3 days old stops
    `fill:channel_busy` too — the rule is symmetric."""
    person = _channel_person('p-busy-2', 'L3', email='p-busy-2@example.com',
                             verification='Verified', linkedin='linkedin.com/in/p-busy-2')
    enrolled = (TODAY - __import__('datetime').timedelta(days=3)).isoformat()
    enrollment = _channel_enrollment('enr-busy-2', 'p-busy-2', 'LinkedIn', enrolled)
    account = _isolated_account_full('acct-busy-2', [person], (enrollment,))
    budget = LaneBudget({lane_key('Email', 'sales'): 5})

    ledger = Ledger('planner_test_isolated', vocabulary=REASONS, flag_vocabulary=FLAGS)
    stage = ledger.stage('fill')
    picks, _ = fill_account(account, budget, stage, today=TODAY, rows=[_EMAIL_SALES_ROW])
    stage.balance()

    check("nobody picked", picks, [])
    check("stops fill:channel_busy (mirror case)",
         stage._stopped[0].reason if stage._stopped else None, 'fill:channel_busy')


def test_fill_channel_busy_older_than_window_does_not_block() -> None:
    """An open enrollment on the other channel OLDER than the 14-day
    window is no longer 'busy' — the person is reachable again."""
    person = _channel_person('p-busy-3', 'L3', email='p-busy-3@example.com',
                             verification='Verified', linkedin='linkedin.com/in/p-busy-3')
    enrolled = (TODAY - __import__('datetime').timedelta(days=CHANNEL_WINDOW_DAYS + 1)).isoformat()
    enrollment = _channel_enrollment('enr-busy-3', 'p-busy-3', 'Email', enrolled)
    account = _isolated_account_full('acct-busy-3', [person], (enrollment,))
    budget = LaneBudget({lane_key('LinkedIn', 'sales'): 5})

    ledger = Ledger('planner_test_isolated', vocabulary=REASONS, flag_vocabulary=FLAGS)
    stage = ledger.stage('fill')
    picks, _ = fill_account(account, budget, stage, today=TODAY, rows=[_LINKEDIN_SALES_ROW])
    stage.balance()

    check("the person IS picked once the other channel's window has lapsed",
         [p.record_id for p in picks], ['p-busy-3'])
    check("channel is LinkedIn", picks[0].channel if picks else None, 'LinkedIn')


def test_fill_linkedin_account_cap_email_unaffected() -> None:
    """`models.LINKEDIN_ACCOUNT_CAP` (2) caps LinkedIn independently of the
    Email cap (4, `account_state.ACCOUNT_CAP`): the third LinkedIn pick at
    one account stops `fill:account_cap` while a fourth pick going to
    Email at the SAME account still passes — two separate counters, not
    one shared one."""
    li_people = [
        _channel_person('p-cap-li-1', 'L3', role_type='Operations',
                        email=None, verification=None, linkedin='linkedin.com/in/1'),
        _channel_person('p-cap-li-2', 'L3', role_type='Leasing',
                        email=None, verification=None, linkedin='linkedin.com/in/2'),
        _channel_person('p-cap-li-3', 'L3', role_type='Maintenance / Facilities',
                        email=None, verification=None, linkedin='linkedin.com/in/3'),
    ]
    email_person = _channel_person('p-cap-email-4', 'L2', role_type='Operations',
                                   email='p-cap-email-4@example.com', verification='Verified')
    account = _isolated_account_full('acct-cap', li_people + [email_person])

    li_row = _LINKEDIN_SALES_ROW
    content_row = CampaignRow(
        name='content/Ops/L2/Manager/11-50/content', campaign_id='cid-content',
        niche='Property Management', sub_niches=(), target_level='L2', persona='Manager',
        employee_range='11-50', use_case='content', required_vars=(), status='Live',
        approach='content', function=None, row=3, channel='Email', target_levels=('L2',),
        personas=('Manager',),
    )
    budget = LaneBudget({
        lane_key('LinkedIn', 'sales'): 10,
        lane_key('Email', 'content'): 10,
    })

    ledger = Ledger('planner_test_isolated', vocabulary=REASONS, flag_vocabulary=FLAGS)
    stage = ledger.stage('fill')
    picks, _ = fill_account(account, budget, stage, today=TODAY, rows=[li_row, content_row])
    stage.balance()

    by_id = {p.record_id: p for p in picks}
    check("the first two LinkedIn picks pass", {'p-cap-li-1', 'p-cap-li-2'} <= set(by_id), True)
    check("the third LinkedIn pick stops account_cap",
         {s.id: s.reason for s in stage._stopped}.get('p-cap-li-3'), 'fill:account_cap')
    check("the Email pick at the SAME account still passes", 'p-cap-email-4' in by_id, True)
    check("the Email pick's channel is Email", by_id['p-cap-email-4'].channel, 'Email')
    check("arrived == passed + stopped",
         len(stage._arrived), len(stage._passed) + len(stage._stopped_ids))


def test_fill_precedence_no_slice_beats_no_email() -> None:
    """`reasons.py`'s 2026-09-16 reorder: a person with NO slice on record
    AND no email/LinkedIn reachability at all stops `fill:no_slice`, never
    `fill:no_email` — the lane has to be chosen (and fail to be chosen)
    before reachability is even asked. Underivable here because there is
    no `role_type` and the level isn't L4 (the only level that defaults a
    blank role_type to Ops)."""
    person = _channel_person('p-unreachable-no-slice', 'L2', role_type='',
                             email=None, verification=None, linkedin=None)
    person['values']['role_type'] = []   # no role_type at all -> function stays None
    account = _isolated_account_full('acct-unreachable', [person])
    budget = LaneBudget({lane_key('Email', 'sales'): 5, lane_key('Email', 'content'): 5})

    ledger = Ledger('planner_test_isolated', vocabulary=REASONS, flag_vocabulary=FLAGS)
    stage = ledger.stage('fill')
    picks, _ = fill_account(account, budget, stage, today=TODAY)
    stage.balance()

    check("nobody picked", picks, [])
    check("stops fill:no_slice, not fill:no_email",
         stage._stopped[0].reason if stage._stopped else None, 'fill:no_slice')


def test_linkedin_active_and_other_channel_open_pure_helpers() -> None:
    """Direct unit coverage of the two new pure helpers, independent of
    `fill_account`."""
    from .models import AccountPick
    recent = (TODAY - __import__('datetime').timedelta(days=2)).isoformat()
    stale = (TODAY - __import__('datetime').timedelta(days=CHANNEL_WINDOW_DAYS + 5)).isoformat()
    never_sent = _channel_enrollment('enr-ns', 'p-x', 'LinkedIn', recent, outcome='Never sent')
    live_one = _channel_enrollment('enr-live', 'p-y', 'LinkedIn', recent)
    old_one = _channel_enrollment('enr-old', 'p-z', 'LinkedIn', stale)
    email_one = _channel_enrollment('enr-email', 'p-w', 'Email', recent)

    account = AccountPick(
        record_id='acct-helper', name='acct-helper', domain=None, employee_range='11-50',
        sub_niches=(), view=_empty_account_view(), last_touch=None, benched_emailable=0,
        distinct_slices=0, company={'id': {'record_id': 'acct-helper'}, 'values': {}},
        people=(), enrollments=(never_sent, live_one, old_one, email_one),
    )
    check("linkedin_active counts only the live, non-Never-sent, in-window LinkedIn row",
         linkedin_active(account, TODAY), 1)
    check("other_channel_open finds the Email row for p-w when LinkedIn is chosen",
         other_channel_open('p-w', account.enrollments, 'LinkedIn', TODAY), True)
    check("other_channel_open ignores the Never-sent row for p-x",
         other_channel_open('p-x', account.enrollments, 'Email', TODAY), False)
    check("other_channel_open ignores the stale row for p-z",
         other_channel_open('p-z', account.enrollments, 'Email', TODAY), False)
    check("a stranger's id gets nothing", other_channel_open('nobody', account.enrollments,
                                                             'Email', TODAY), False)


def _wpl2_person(rid: str) -> dict:
    """One of the WPL2 fixture people (2026-09-17 addition) loaded straight
    off `fixtures/attio_people.json` — never hand-built inline — so this
    suite exercises the actual fixture data the FIXTURES REQUIRED spec
    asked for, not a re-derived stand-in."""
    people = _load('attio_people.json')
    return next(p for p in people if Attio.record_id(p) == rid)


def _wpl2_enrollments(*rids: str) -> list[dict]:
    enrollments = _load('attio_enrollments.json')
    by_id = {Attio.record_id(e): e for e in enrollments}
    return [by_id[rid] for rid in rids]


def _wpl2_account(rid: str, people: list[dict], enrollments: list[dict] = ()):
    """An `AccountPick` over WPL2 fixture people/enrollments, with a REAL
    `account_state.account_view()` computed from them (not the always-
    empty stand-in `_isolated_account_full` uses) — so `taken_slices`/
    `taken['Email']` reflect the fixture's own enrollment history exactly
    as the real pipeline would derive them."""
    from .models import AccountPick
    company = {'id': {'record_id': rid}, 'values': {'name': [{'value': rid}]}}
    view = account_view(company, people, enrollments, today=TODAY)
    return AccountPick(
        record_id=rid, name=rid, domain=None, employee_range='11-50',
        sub_niches=(), view=view, last_touch=None, benched_emailable=len(people),
        distinct_slices=0, company=company, people=tuple(people),
        enrollments=tuple(enrollments),
    )


def _wpl2_fill_one(person_rid: str, *, budget_pairs: dict, enrollment_rids: tuple[str, ...] = ()):
    """Runs `fill_account` over exactly one WPL2 fixture person, isolated
    at their own account — the same one-person-per-call pattern
    `test_fill_channel_busy_*` already uses, so each of the six FIXTURES
    REQUIRED scenarios ((a)-(f)) gets its own unambiguous, deterministic
    channel choice via the budget it's handed, with zero cross-person
    lane-budget interference."""
    person = _wpl2_person(person_rid)
    enrollments = _wpl2_enrollments(*enrollment_rids)
    account = _wpl2_account(f'acct-wpl2-{person_rid}', [person], enrollments)
    budget = LaneBudget(budget_pairs)
    ledger = Ledger('planner_test_wpl2', vocabulary=REASONS, flag_vocabulary=FLAGS)
    stage = ledger.stage('fill')
    picks, _ = fill_account(account, budget, stage, today=TODAY, rows=None)
    stage.balance()
    stop = stage._stopped[0].reason if stage._stopped else None
    return picks, stop


def test_wpl2_fixture_person_a_linkedin_url_no_email_fills() -> None:
    """(a) linkedin URL, no email address at all — forced onto LinkedIn
    (Email:sales has no budget) and fills cleanly, no email needed."""
    picks, stop = _wpl2_fill_one('p-wpl2-a', budget_pairs={lane_key('LinkedIn', 'sales'): 5})
    check("(a) picked", [p.record_id for p in picks], ['p-wpl2-a'])
    check("(a) channel is LinkedIn", picks[0].channel if picks else None, 'LinkedIn')
    check("(a) no stop", stop, None)


def test_wpl2_fixture_person_b_verified_email_no_linkedin_fills() -> None:
    """(b) verified email, no linkedin — forced onto Email and fills."""
    picks, stop = _wpl2_fill_one('p-wpl2-b', budget_pairs={lane_key('Email', 'sales'): 5})
    check("(b) picked", [p.record_id for p in picks], ['p-wpl2-b'])
    check("(b) channel is Email", picks[0].channel if picks else None, 'Email')
    check("(b) no stop", stop, None)


def test_wpl2_fixture_person_c_both_email_and_linkedin_fills() -> None:
    """(c) both an email and a linkedin URL — reachable on either channel;
    with both lanes budgeted, Email wins the tie (CHANNELS' own order) and
    the pick still succeeds."""
    picks, stop = _wpl2_fill_one(
        'p-wpl2-c', enrollment_rids=('enr-wpl2-legacy-li',),
        budget_pairs={lane_key('Email', 'sales'): 5, lane_key('LinkedIn', 'sales'): 5})
    check("(c) picked", [p.record_id for p in picks], ['p-wpl2-c'])
    check("(c) reachable on either channel, defaults Email on the tie",
         picks[0].channel if picks else None, 'Email')
    check("(c) no stop", stop, None)


def test_wpl2_fixture_person_d_email_open_blocks_linkedin() -> None:
    """(d) both, plus an Email enrollment 3 days old (outcome Active):
    forced onto LinkedIn (only LinkedIn:podcast has budget) and stopped
    `fill:channel_busy` by the open Email enrollment."""
    picks, stop = _wpl2_fill_one(
        'p-wpl2-d', enrollment_rids=('enr-wpl2-d',),
        budget_pairs={lane_key('LinkedIn', 'podcast'): 5})
    check("(d) nobody picked", picks, [])
    check("(d) stops fill:channel_busy", stop, 'fill:channel_busy')


def test_wpl2_fixture_person_e_linkedin_open_blocks_email() -> None:
    """(e) both, plus a LinkedIn enrollment 3 days old (outcome Active):
    forced onto Email (only Email:podcast has budget) and stopped
    `fill:channel_busy` by the open LinkedIn enrollment — the mirror of
    (d)."""
    picks, stop = _wpl2_fill_one(
        'p-wpl2-e', enrollment_rids=('enr-wpl2-e',),
        budget_pairs={lane_key('Email', 'podcast'): 5})
    check("(e) nobody picked", picks, [])
    check("(e) stops fill:channel_busy", stop, 'fill:channel_busy')


def test_wpl2_fixture_person_f_never_sent_linkedin_is_not_channel_busy() -> None:
    """(f) both, plus a LinkedIn enrollment 3 days old with outcome 'Never
    sent': forced onto Email and must NOT stop `fill:channel_busy` — a
    failed push never opened the LinkedIn channel in the first place."""
    picks, stop = _wpl2_fill_one(
        'p-wpl2-f', enrollment_rids=('enr-wpl2-f',),
        budget_pairs={lane_key('Email', 'podcast'): 5})
    check("(f) picked (Never sent doesn't count as channel_busy)",
         [p.record_id for p in picks], ['p-wpl2-f'])
    check("(f) channel is Email", picks[0].channel if picks else None, 'Email')
    check("(f) no stop", stop, None)


def test_wpl2_fixture_l1_and_maintenance_l2_personas() -> None:
    """The L1 person and the Maintenance L2 (persona Supervisor override)
    person both fill cleanly on the content lane — proof the content-lane
    persona list is exercised by real fixture people, not just by
    `route.slice_key`'s own unit test."""
    l1_picks, l1_stop = _wpl2_fill_one(
        'p-wpl2-l1', budget_pairs={lane_key('Email', 'content'): 5})
    check("L1 person picked", [p.record_id for p in l1_picks], ['p-wpl2-l1'])
    check("L1 person's persona is None (PERSONA_FOR_LEVEL['L1'])",
         l1_picks[0].persona if l1_picks else 'missing', None)
    check("L1 no stop", l1_stop, None)

    maint_picks, maint_stop = _wpl2_fill_one(
        'p-wpl2-maint-l2', budget_pairs={lane_key('Email', 'content'): 5,
                                        lane_key('LinkedIn', 'content'): 5})
    check("Maintenance L2 person picked", [p.record_id for p in maint_picks],
         ['p-wpl2-maint-l2'])
    check("Maintenance L2 persona is the Supervisor override",
         maint_picks[0].persona if maint_picks else 'missing', 'Supervisor')
    check("Maintenance L2 no stop", maint_stop, None)


def test_wpl2_fixture_linkedin_account_cap_from_prior_enrollments() -> None:
    """FIXTURES REQUIRED: 'At least one company must carry two people
    already LinkedIn-active inside 14 days so a third LinkedIn pick stops
    fill:account_cap while a fourth Email pick still passes.' Unlike
    `test_fill_linkedin_account_cap_email_unaffected` (which reaches the
    cap via two successful picks INSIDE the same fill call), the two
    LinkedIn-active people here are PRIOR history — two ghost enrollment
    rows in `fixtures/attio_enrollments.json` the account's real
    `account_state.account_view()` already counts before this batch's own
    candidates are ever considered."""
    ghosts = _wpl2_enrollments('enr-wpl2-cap-ghost1', 'enr-wpl2-cap-ghost2')
    li_candidate = _wpl2_person('p-wpl2-cap-li3')
    email_candidate = _wpl2_person('p-wpl2-cap-email4')
    account = _wpl2_account('acct-wpl2-li-cap', [li_candidate, email_candidate], ghosts)

    check("fixture: the account already reads 2 LinkedIn-active from history",
         linkedin_active(account, TODAY), 2)

    # Deliberately DIFFERENT lanes for the two candidates (sales vs
    # podcast — the only two L3 lanes since 2026-10-04; this was mentorship
    # vs podcast before) so each one's budget is fully decoupled from the
    # other's —
    # `LaneBudget` is keyed by (channel, lane) only, never by function, so
    # sharing one lane between a LinkedIn-only and an Email-only candidate
    # would let `choose_slice`'s own Email-first tie-break silently steer
    # BOTH onto Email whenever both channels had budget on the same lane.
    budget = LaneBudget({lane_key('LinkedIn', 'sales'): 5, lane_key('Email', 'podcast'): 5})
    ledger = Ledger('planner_test_wpl2', vocabulary=REASONS, flag_vocabulary=FLAGS)
    stage = ledger.stage('fill')
    picks, _ = fill_account(account, budget, stage, today=TODAY, rows=None)
    stage.balance()

    by_id = {p.record_id: p for p in picks}
    stopped = {s.id: s.reason for s in stage._stopped}
    check("the 3rd LinkedIn pick stops fill:account_cap",
         stopped.get('p-wpl2-cap-li3'), 'fill:account_cap')
    check("the 4th Email pick at the same account still passes",
         'p-wpl2-cap-email4' in by_id, True)
    check("the Email pick's channel is Email",
         by_id.get('p-wpl2-cap-email4').channel if 'p-wpl2-cap-email4' in by_id else None,
         'Email')


def test_pick_accounts_no_routable_row() -> None:
    """An account whose only known sub-niche value is `Commercial / Retail`
    against a tab whose only live row constrains asset class to
    `Multifamily` can never route (`route._sub_niche_applies`) — node 2
    must refuse it before it can occupy one of this batch's slots
    (`accounts:no_routable_row`, 2026-09-15). A `PM - General` account
    (the old classifier's "asset class unknown" catch-all, never an
    exclusion) is still picked."""
    from .models import CampaignRow

    retail = _order_company('acct-retail', 'retail.example.com')
    retail['values']['sub_niche'] = [{'option': {'title': 'Commercial / Retail'}}]
    general = _order_company('acct-general', 'general.example.com')
    general['values']['sub_niche'] = [{'option': {'title': 'PM - General'}}]
    companies = [retail, general]

    people = [
        _order_person('p-retail', 'acct-retail', 'Ops/L2/content'),
        _order_person('p-general', 'acct-general', 'Ops/L2/content'),
    ]
    ids = [Attio.record_id(c) for c in companies]
    people_by_company: dict[str, list] = {cid: [] for cid in ids}
    for p in people:
        for e in (p.get('values') or {}).get('company') or []:
            if e['target_record_id'] in people_by_company:
                people_by_company[e['target_record_id']].append(p)
    enrollments_by_company = {cid: [] for cid in ids}

    live_row = CampaignRow(
        name='sales/Ops/L2/Manager/11-50/test', campaign_id='cid-test',
        niche='Property Management', sub_niches=('Multifamily',), target_level='L2',
        persona='Manager', employee_range='11-50', use_case='test',
        required_vars=(), status='Live', approach='sales', function='Ops', row=1,
    )

    ledger = Ledger('planner_test_routable', vocabulary=REASONS, flag_vocabulary=FLAGS)
    stage = ledger.stage('accounts')
    picked, _refill = pick_accounts(
        None, 5, today=TODAY, stage=stage,
        universe=(companies, people_by_company, enrollments_by_company),
        rows=[live_row])
    stage.balance()

    picked_ids = {p.record_id for p in picked}
    check("Commercial / Retail account is never picked", 'acct-retail' in picked_ids, False)
    check("PM - General account is still picked", 'acct-general' in picked_ids, True)

    stopped = {s.id: s.reason for s in stage._stopped}
    check("acct-retail stops accounts:no_routable_row",
          stopped.get('acct-retail'), 'accounts:no_routable_row')


def _isolated_account(record_id: str, people: list[dict]):
    from .models import AccountPick
    return AccountPick(
        record_id=record_id, name=record_id, domain=None, employee_range='11-50',
        sub_niches=(), view=_empty_account_view(), last_touch=None,
        benched_emailable=len(people), distinct_slices=0,
        company={'id': {'record_id': record_id}, 'values': {}},
        people=tuple(people), enrollments=(),
    )


def test_candidates_order() -> None:
    attio = _build_attio()
    people = attio.query('people')
    full_people = tuple(p for p in people
                        if any(e.get('target_record_id') == 'acct-full'
                               for e in (p.get('values') or {}).get('company') or []))
    account = _isolated_account('acct-full', list(full_people))
    ordered = candidates(account)
    levels = [Attio.value(p, 'target_level') for p in ordered]
    check("L4s come before L3s before L2s before L1s",
          levels == sorted(levels, key=lambda lv: {'L4': 0, 'L3': 1, 'L2': 2, 'L1': 3}.get(lv, 9)),
          True)


def test_tried_use_cases() -> None:
    enrollments = _load('attio_enrollments.json')
    uc_enrollments = [e for e in enrollments
                      if any(p.get('target_record_id') == 'p-exhausted-uc'
                             for p in (e.get('values') or {}).get('person') or [])]
    tokens = tried_use_cases('p-exhausted-uc', uc_enrollments)
    check("both live Ops L3 use cases show up, lowercased",
          tokens, frozenset({'owner-reporting', 'triage-escalation'}))
    check("a stranger's id gets nothing", tried_use_cases('nobody-here', uc_enrollments),
          frozenset())


def _ns_enrollment(record_id: str, person_id: str, campaign_name: str, *,
                   outcome: str | None = None) -> dict:
    """A minimal enrollment row for outcome-filtering tests — same shape
    the fixtures use, with an optional `outcome` field bolted on (most of
    `attio_enrollments.json`'s rows carry none at all)."""
    values: dict = {
        'person': [{'target_record_id': person_id}],
        'company': [{'target_record_id': 'acct-ns'}],
        'campaign_name': [{'value': campaign_name}],
    }
    if outcome is not None:
        values['outcome'] = [{'value': outcome}]
    return {'id': {'record_id': record_id}, 'values': values}


def test_tried_use_cases_ignores_never_sent() -> None:
    """A 2026-09-15 provider push that failed after dispatch already wrote
    the enrollment row leaves `outcome == 'Never sent'`
    (`tools.ingest.account_state.NEVER_SENT_OUTCOME`) — no email for that
    use case ever went out, so it must not count as tried. A person with
    ONLY a Never-sent enrollment for owner-reporting reads as having tried
    nothing."""
    enrollments = [_ns_enrollment('enr-ns-1', 'p-ns', 'sales/Ops/L3/Head/11-250/owner-reporting',
                                  outcome='Never sent')]
    check("Never-sent-only history: nothing counts as tried",
          tried_use_cases('p-ns', enrollments), frozenset())


def test_tried_use_cases_completed_still_counts() -> None:
    """Every other outcome (including no `outcome` field at all, the
    common case) behaves exactly as before this fix — recency and any real
    completion still mark a use case tried."""
    enrollments = [_ns_enrollment('enr-c-1', 'p-c', 'sales/Ops/L3/Head/11-250/owner-reporting',
                                  outcome='Completed')]
    check("a Completed enrollment still counts as tried",
          tried_use_cases('p-c', enrollments), frozenset({'owner-reporting'}))


def test_tried_use_cases_mixed_history_keeps_only_the_real_one() -> None:
    """Mixed history: one real (Completed) enrollment for owner-reporting,
    one failed-push (Never sent) enrollment for triage-escalation — only
    the real one should count as tried."""
    enrollments = [
        _ns_enrollment('enr-m-1', 'p-mix', 'sales/Ops/L3/Head/11-250/owner-reporting',
                      outcome='Completed'),
        _ns_enrollment('enr-m-2', 'p-mix', 'sales/Ops/L3/Head/11-250/triage-escalation',
                      outcome='Never sent'),
    ]
    check("mixed history: only the Completed use case is tried",
          tried_use_cases('p-mix', enrollments), frozenset({'owner-reporting'}))


def test_lane_budget() -> None:
    sales_key = lane_key('Email', 'sales')
    content_key = lane_key('Email', 'content')
    budget = LaneBudget({sales_key: 2, content_key: 0})
    check("first take succeeds", budget.take('Email', 'sales'), True)
    check("second take succeeds", budget.take('Email', 'sales'), True)
    check("third take fails, never goes negative", budget.take('Email', 'sales'), False)
    check("remaining never negative", budget.remaining()[sales_key], 0)
    check("a (channel, lane) never in `planned` reads as exhausted, not unlimited",
          budget.take('Email', 'podcast'), False)
    check("a lane never in `planned` under the OTHER channel is exhausted too",
          budget.take('LinkedIn', 'sales'), False)
    check("spent tracks what was actually taken", budget.spent(),
          {sales_key: 2, content_key: 0})


def test_flag_unqueued_swallows_exceptions() -> None:
    """The main `FakeAttio` has no `_request`, so `Queue._already_queued()`
    raises — `flag_unqueued` must swallow that and flag nobody, never
    crash the run (it is diagnostics, per its own docstring). Arrives its
    id on the `fill` stage, never `accounts` — `flag_unqueued` checks
    PERSON picks, and only `fill`/`route` ever arrive those (see
    `flag_unqueued`'s own docstring for why `accounts` would raise)."""
    attio = _build_attio()
    ledger = Ledger('planner_test', vocabulary=REASONS, flag_vocabulary=FLAGS)
    stage = ledger.stage('fill')
    stage.arrive(['p-l4-pod'])

    class Pick:
        record_id = 'p-l4-pod'

    notes, missing = flag_unqueued(attio, [Pick()], stage)
    check("a note comes back instead of a crash", len(notes) >= 1, True)
    check("no missing ids reported when the read itself failed", missing, set())
    check("nobody gets flagged when the read itself failed",
          [f for f in stage._flags if f.reason == 'fill:not_in_queue'], [])


def test_flag_unqueued_flags_missing() -> None:
    attio = _build_attio()

    def fake_request(method, path, body=None):
        if path == '/lists':
            return {'data': [{'api_slug': 'campaign_queue',
                              'id': {'list_id': 'list-1'}, 'name': 'Campaign queue'}]}
        if path == '/lists/list-1/entries/query':
            return {'data': [{'parent_record_id': 'p-l4-pod'}]}
        raise AssertionError(f'unexpected call {method} {path}')

    attio._request = fake_request  # type: ignore[attr-defined]

    ledger = Ledger('planner_test', vocabulary=REASONS, flag_vocabulary=FLAGS)
    stage = ledger.stage('fill')
    stage.arrive(['p-l4-pod', 'p-l4-men'])

    class Pick:
        def __init__(self, rid):
            self.record_id = rid

    notes, missing = flag_unqueued(attio, [Pick('p-l4-pod'), Pick('p-l4-men')], stage)
    check("no notes on a clean read", notes, [])
    check("missing ids returned for downstream (writeback) use", missing, {'p-l4-men'})
    flagged = {f.id for f in stage._flags if f.reason == 'fill:not_in_queue'}
    check("only the missing one is flagged", flagged, {'p-l4-men'})


def test_zero_writes() -> None:
    attio = _build_attio()
    ledger = Ledger('planner_test', vocabulary=REASONS, flag_vocabulary=FLAGS)
    stage = ledger.stage('accounts')
    picked, refill = pick_accounts(attio, 25, today=TODAY, stage=stage)
    stage.balance()

    fill_ledger = Ledger('planner_test', vocabulary=REASONS, flag_vocabulary=FLAGS)
    fill_stage = fill_ledger.stage('fill')
    budget = LaneBudget(dict(GENEROUS_BUDGET))
    fill(picked, budget, fill_stage, today=TODAY)
    fill_stage.balance()

    check("the fake recorded zero write calls", attio.write_calls, 0)


TESTS = [
    test_fill_relanes_a_never_worked_person_with_a_baked_in_slice,
    test_fill_derives_slice_when_blank,
    test_derive_slice_avoids_collision_between_never_worked_siblings,
    test_derive_slice_gives_l3_two_distinct_lanes,
    test_lanes_per_level,
    test_derive_slice_falls_back_to_slice_taken_when_every_lane_collides,
    test_fill_linkedin_url_no_email_fills_linkedin_lane,
    test_fill_no_email_on_an_email_only_tab,
    test_fill_no_linkedin_url_on_a_linkedin_only_tab,
    test_fill_channel_busy_email_open_blocks_linkedin,
    test_fill_channel_busy_mirror_linkedin_open_blocks_email,
    test_fill_channel_busy_older_than_window_does_not_block,
    test_fill_linkedin_account_cap_email_unaffected,
    test_fill_precedence_no_slice_beats_no_email,
    test_linkedin_active_and_other_channel_open_pure_helpers,
    test_pick_accounts_no_routable_row,
    test_pick_accounts_reasons_and_flags_and_ordering,
    test_pick_accounts_new_order_ranks_bench_over_recency,
    test_pick_accounts_ranks_by_fillable_bench,
    test_read_cohort_parses_first_column_in_file_order,
    test_pick_cohort_arrives_only_the_cohort_ids,
    test_pick_cohort_never_reorders_by_bench_or_recency,
    test_benched_emailable,
    test_fill_comprehensive_run,
    test_fill_no_lane_demand_isolated,
    test_fill_catch_all_cap_isolated,
    test_candidates_order,
    test_tried_use_cases,
    test_tried_use_cases_ignores_never_sent,
    test_tried_use_cases_completed_still_counts,
    test_tried_use_cases_mixed_history_keeps_only_the_real_one,
    test_lane_budget,
    test_flag_unqueued_swallows_exceptions,
    test_flag_unqueued_flags_missing,
    test_zero_writes,
    test_wpl2_fixture_person_a_linkedin_url_no_email_fills,
    test_wpl2_fixture_person_b_verified_email_no_linkedin_fills,
    test_wpl2_fixture_person_c_both_email_and_linkedin_fills,
    test_wpl2_fixture_person_d_email_open_blocks_linkedin,
    test_wpl2_fixture_person_e_linkedin_open_blocks_email,
    test_wpl2_fixture_person_f_never_sent_linkedin_is_not_channel_busy,
    test_wpl2_fixture_l1_and_maintenance_l2_personas,
    test_wpl2_fixture_linkedin_account_cap_from_prior_enrollments,
]


def main() -> int:
    for test in TESTS:
        try:
            test()
        except LedgerError as e:
            FAILURES.append(f"{test.__name__} raised LedgerError: {e}")
        except Exception as e:  # noqa: BLE001
            FAILURES.append(f"{test.__name__} raised {type(e).__name__}: {e}")

    if FAILURES:
        print(f"{len(FAILURES)} FAILURE(S)")
        for f in FAILURES:
            print(f"- {f}")
        return 1
    print(f"OK — {len(TESTS)} tests")
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
