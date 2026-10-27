"""
Tests for `accounts.py` (nodes 2/3) and `fill.py` (node 4, C6). Stdlib only,
zero network:

    python3 -m tools.planner.test_accounts_fill

Every record and row is built in Python (no fixture files): one universe of
five accounts run through `pick_accounts` + `fill` with the live-shaped
Campaigns rows of 2026-10-05, where each person lands in a known bucket,
plus small isolated scenarios for the buckets that cannot share that run
(`fill:in_sequence` and `fill:account_cap` need an account already in
sequence, `fill:no_share` needs a zero-share tab, `fill:over_daily_total`
needs a tiny daily total).
"""
from __future__ import annotations

import dataclasses
import importlib
import json
import os
import tempfile
from datetime import date

from tools.ingest.account_state import AccountView, account_view
from tools.ingest.attio import Attio
from tools.ingest.ledger import Ledger, LedgerError

from . import fill as fill_mod
from .accounts import (
    benched_emailable, flag_unqueued, load_universe, pick_accounts, pick_cohort, read_cohort,
    size_band, size_split, size_targets,
)
from .fill import (
    FillResult, bank_candidates, fill, has_replied, last_contacted, load_persona_fn,
    UNRANKED, load_rank_fn, needs_contact, resolve_persona, screen_person, title_rank,
    tried_magnets, tried_use_cases,
)
from .models import (
    ACCOUNT_FACT_NAMES, MAGNET_USE_CASE, STATUS_ARCHIVED, STATUS_LIVE, STATUS_PLANNING, AccountPick,
    CampaignRow,
)
from .reasons import FLAGS, REASONS

FAILURES: list[str] = []
TODAY = date(2026, 10, 5)
REMAINING = {'Email': 440, 'LinkedIn': 30}
_PRIORITY = {'C-suite': ['CEO', 'Owner']}


def substring_rank(lists: dict[str, list[str]]):
    """A stand-in for `tools.finder.persona.title_priority`: the index of
    the first fragment the title contains, the list length when none does."""
    def rank(persona: str, title: str) -> int:
        entries = lists.get(persona) or []
        text = (title or '').casefold()
        return next((i for i, e in enumerate(entries) if e.casefold() in text), len(entries))
    return rank


PRIORITY = substring_rank(_PRIORITY)
_SUB = ('Third-party PM', 'Owner-operator', 'Multifamily', 'Single Family')


def check(label: str, got, want) -> None:
    if got != want:
        FAILURES.append(f"{label}\n     got  {got!r}\n     want {want!r}")


# ------------------------------------------------------------ record builders


def _opt(title):
    return [{'option': {'title': title}}]


def _val(value):
    return [{'value': value}]


def _company(rid: str, domain: str | None, *, found_at: str | None = '2026-10-01',
             sub_niche: str = 'Third-party PM', size: str = '11-50',
             people_found: int | None = None, icp_status: str | None = 'In ICP') -> dict:
    values = {'name': _val(rid), 'niche': _opt('Property Management'),
              'employee_range': _opt(size), 'sub_niche': _opt(sub_niche)}
    if domain:
        values['domains'] = [{'domain': domain}]
    if found_at:
        values['people_found_at'] = _val(found_at)
    if people_found is not None:
        values['people_found'] = _val(people_found)
    if icp_status:
        values['icp_status'] = _opt(icp_status)
    return {'id': {'record_id': rid}, 'values': values}


def _person(rid: str, company: str, *, persona=None, title=None, level=None, role=None,
            email=None, verification=None, verified_on=None, dnc=False, contact_status=None,
            last_contacted_on=None, checked_at=None, linkedin=None, slice_value=None,
            last_replied=None) -> dict:
    values: dict = {'name': [{'full_name': rid}], 'company': [{'target_record_id': company}]}
    if persona:
        values['persona'] = _opt(persona)
    if title:
        values['job_title'] = _val(title)
    if level:
        values['target_level'] = _opt(level)
    if role:
        values['role_type'] = _opt(role)
    if email:
        values['email_addresses'] = [{'email_address': email}]
    if verification:
        values['email_verification'] = [{'option': {'title': verification},
                                          'active_from': verified_on}]
    if dnc:
        values['do_not_contact'] = _val(True)
    if contact_status:
        values['contact_status'] = _opt(contact_status)
    if last_contacted_on:
        values['last_contacted'] = _val(last_contacted_on)
    if checked_at:
        values['contact_checked_at'] = _val(checked_at)
    if linkedin:
        values['linkedin'] = _val(linkedin)
    if slice_value:
        values['slice'] = _val(slice_value)
    if last_replied:
        values['last_replied'] = _val(last_replied)
    return {'id': {'record_id': rid}, 'values': values}


def _enrollment(rid: str, company: str, person: str, campaign_name: str = 'x', *,
                enrolled=None, outcome=None, replied=None, contacted=None, magnet_id=None) -> dict:
    values: dict = {'company': [{'target_record_id': company}],
                    'person': [{'target_record_id': person}],
                    'campaign_name': _val(campaign_name)}
    if contacted:
        values['last_contacted'] = _val(contacted)
    if enrolled:
        values['enrolled_date'] = _val(enrolled)
    if outcome:
        values['outcome'] = _val(outcome)
    if replied:
        values['replied_date'] = _val(replied)
    if magnet_id:
        values['magnet_id'] = _val(magnet_id)
    return {'id': {'record_id': rid}, 'values': values}


# --------------------------------------------------------------- the rows


def _row(row: int, approach: str, use_case: str, level: str, share, *, status=STATUS_LIVE,
         departments=('Leasing',), campaign_id: str | None = None) -> CampaignRow:
    segment = {'L4': 'C-suite', 'L3': 'Head', 'L2': 'Manager', 'L1': 'Agent'}[level]
    if campaign_id is None:
        campaign_id = '' if status == STATUS_PLANNING else f'cid-{row}'
    return CampaignRow(
        name=f'{approach}/Leasing/{level}/{segment}/11-250/{use_case}',
        campaign_id=campaign_id, niche='Property Management', sub_niches=_SUB,
        target_level=level, persona=segment, employee_range='11-250', use_case=use_case,
        required_vars=('firstName',), status=status, approach=approach,
        function=', '.join(departments), row=row, channel='Email', target_levels=(level,),
        status_raw=status, share=None if share is None else float(share),
        share_raw='' if share is None else str(share), departments=tuple(departments),
    )


def live_rows() -> list[CampaignRow]:
    """The Campaigns tab as it reads on 2026-10-05 (C5)."""
    return [
        _row(2, 'sales', 'leasing-service', 'L4', 50, campaign_id='cid-l4-sales'),
        _row(3, 'sales', 'lead-response', 'L3', 90, departments=('Leasing', 'Operations'),
             campaign_id='cid-l3-sales'),
        _row(4, 'sales', 'lead-response', 'L2', 70),
        _row(5, 'sales', 'lead-response', 'L1', 70),
        _row(6, 'podcast', 'guest-invite', 'L4', 20, status=STATUS_PLANNING),
        _row(7, 'podcast', 'guest-invite', 'L3', 10),
        _row(8, 'mentorship', 'advice', 'L4', 20),
        _row(9, 'content', 'leasing-time', 'L4', 10),
        _row(10, 'content', 'leasing-time', 'L2', 30, status=STATUS_PLANNING),
        _row(11, 'content', 'leasing-time', 'L1', 30),
        _row(12, 'sales', 'old-angle', 'L4', None, status=STATUS_ARCHIVED),
    ]


# ------------------------------------------------------------ persona rules


_TITLES = {
    'CEO': ('C-suite', 'ceo'), 'Owner': ('C-suite', 'owner'),
    'Leasing Manager': ('Leasing manager', 'leasing_manager'),
    'Regional Director': ('Regional boss', 'regional'),
}


def fake_persona_fn(title: str):
    """Stands in for `tools.finder.persona.persona_for_title` (C7)."""
    if title == 'Chief Operating Officer':
        raise RuntimeError('rules crashed')
    return _TITLES.get(title, (None, 'no_match'))


# ------------------------------------------------------------- the universe
#
# Where every person lands with max_per_level 1 and REMAINING (the U3 list):

EXPECTED = {
    # acct-rich: searched, a fresh verified CEO on file
    'p-a-ceo': 'pick',                      # C-suite, best-ranked -> R2
    'p-a-owner': 'fill:level_taken',        # C-suite via title, L4 already taken
    'p-a-hol': 'pick',                      # Head of leasing, no email -> R3, needs_contact
    'p-a-lm': 'pick',                       # Leasing manager via title, stale email -> R4, reverify
    'p-a-agent': 'fill:no_persona',         # title rules read it and said no
    'p-a-dnc': 'fill:person_suppressed',
    # acct-second: searched, catch-all domain
    'p-b-ceo': 'fill:held_planning',        # C-suite, allotted to Planning R6
    'p-b-coo': 'fill:level_taken',          # title rules crashed -> level + role -> C-suite
    'p-b-hoo': 'fill:catch_all_cap',        # catch-all on file, the account's one is used
    'p-b-hol': 'pick',                      # takes the L3 slot the catch-all could not
    'p-b-replied': 'fill:replied',
    'p-b-recent': 'fill:contacted_recently',
    'p-b-unk': 'fill:no_persona',           # rules returned a persona that does not exist
    # acct-third: searched, bank only (no emails at all)
    'p-c-owner': 'pick',                    # C-suite via title -> R8
    'p-c-exh': 'fill:exhausted_use_cases',  # already got the only L3 Operations angle
    'p-c-l2ops': 'fill:no_row',             # Leasing manager in Operations: no L2 row takes it
    'p-c-lookup': 'fill:lookup_failed',     # lookup failed 15 days ago
    'p-c-agent': 'pick',                    # old failed lookup (65 days) -> R5
}


def universe():
    companies = [
        _company('acct-rich', 'rich.example.com'),
        _company('acct-second', 'second.example.com'),
        _company('acct-third', 'third.example.com', found_at='2026-10-02'),
        _company('acct-never', 'never.example.com', found_at=None),
        _company('acct-empty', 'empty.example.com', found_at='2026-09-01'),
    ]
    people = [
        _person('p-a-ceo', 'acct-rich', persona='C-suite', title='CEO', level='L4',
                role='Executive / Owner', email='ceo@rich.example.com',
                verification='Verified', verified_on='2026-10-01'),
        _person('p-a-owner', 'acct-rich', title='Owner', level='L4', role='Executive / Owner'),
        _person('p-a-hol', 'acct-rich', persona='Head of leasing', title='Director of Leasing',
                level='L3', role='Leasing', linkedin='https://linkedin.com/in/hol'),
        _person('p-a-lm', 'acct-rich', title='Leasing Manager', level='L2', role='Leasing',
                email='lm@rich.example.com', verification='Verified', verified_on='2026-08-01',
                slice_value='Leasing/L2/sales'),
        _person('p-a-agent', 'acct-rich', title='Leasing Consultant', level='L1', role='Leasing'),
        _person('p-a-dnc', 'acct-rich', persona='Leasing agent', level='L1', role='Leasing',
                dnc=True),

        _person('p-b-ceo', 'acct-second', persona='C-suite', title='CEO', level='L4',
                role='Executive / Owner', email='ceo@second.example.com',
                verification='Catch-all', verified_on='2026-09-20'),
        _person('p-b-coo', 'acct-second', title='Chief Operating Officer', level='L4',
                role='Operations', email='coo@second.example.com', verification='Verified',
                verified_on='2026-09-25'),
        _person('p-b-hoo', 'acct-second', persona='Head of operations', title='VP Operations',
                level='L3', role='Operations', email='hoo@second.example.com',
                verification='Catch-all', verified_on='2026-09-25'),
        _person('p-b-hol', 'acct-second', persona='Head of leasing', title='Head of Leasing',
                level='L3', role='Leasing'),
        _person('p-b-replied', 'acct-second', persona='Leasing manager', level='L2',
                role='Leasing'),
        _person('p-b-recent', 'acct-second', persona='Leasing agent', level='L1', role='Leasing',
                last_contacted_on='2026-08-01'),
        _person('p-b-unk', 'acct-second', title='Regional Director', level='L3',
                role='Operations'),

        _person('p-c-owner', 'acct-third', title='Owner', level='L4', role='Executive / Owner'),
        _person('p-c-exh', 'acct-third', persona='Head of operations', level='L3',
                role='Operations'),
        _person('p-c-l2ops', 'acct-third', persona='Leasing manager', level='L2',
                role='Operations'),
        _person('p-c-lookup', 'acct-third', persona='Leasing agent', level='L1', role='Leasing',
                checked_at='2026-09-20'),
        _person('p-c-agent', 'acct-third', persona='Leasing agent', level='L1', role='Leasing',
                checked_at='2026-08-01', linkedin='https://linkedin.com/in/agent'),
    ]
    enrollments = [
        _enrollment('enr-b-replied', 'acct-second', 'p-b-replied',
                    'sales/Leasing/L2/Manager/11-250/lead-response',
                    enrolled='2026-04-20', replied='2026-05-01'),
        _enrollment('enr-c-exh', 'acct-third', 'p-c-exh',
                    'sales/Ops/L3/Head/11-250/lead-response',
                    enrolled='2026-05-01', outcome='Completed - no reply'),
    ]
    return companies, people, enrollments


def _grouped(companies, people, enrollments):
    ids = [Attio.record_id(c) for c in companies]

    def by_company(records):
        out = {cid: [] for cid in ids}
        for r in records:
            for e in r['values'].get('company') or []:
                if e.get('target_record_id') in out:
                    out[e['target_record_id']].append(r)
        return out

    return companies, by_company(people), by_company(enrollments)


class FakeAttio:
    """Only the reads accounts.py makes; every write is counted, never done."""

    def __init__(self, companies, people, enrollments):
        self._data = {'companies': companies, 'people': people,
                      'campaign_enrollments': enrollments}
        self.dry_run = True
        self.write_calls = 0

    def query(self, obj: str, filter: dict | None = None, limit: int = 500) -> list[dict]:
        return list(self._data.get(obj, []))

    def by_ids(self, obj: str, ids) -> dict[str, dict]:
        wanted = set(i for i in ids if i)
        return {Attio.record_id(r): r for r in self._data.get(obj, [])
                if Attio.record_id(r) in wanted}

    def referencing(self, obj: str, attribute: str, ids, target_object: str = 'people'):
        wanted = set(i for i in ids if i)
        return [r for r in self._data.get(obj, [])
                if any(e.get('target_record_id') in wanted
                       for e in (r.get('values') or {}).get(attribute) or [])]

    def merge(self, *a, **k):
        self.write_calls += 1

    def append_multiselect(self, *a, **k):
        self.write_calls += 1

    def create(self, *a, **k):
        self.write_calls += 1


def _ledger(name: str) -> Ledger:
    return Ledger(name, vocabulary=REASONS, flag_vocabulary=FLAGS)


def _run(*, max_per_level: int = 1, remaining=None, rows=None, persona_fn=fake_persona_fn):
    """pick_accounts + fill over the universe; returns everything a test reads."""
    companies, people, enrollments = universe()
    rows = rows or live_rows()
    ledger = _ledger('planner_test')
    acc_stage, fill_stage = ledger.stage('accounts'), ledger.stage('fill')
    picked, refill = pick_accounts(None, 25, today=TODAY, stage=acc_stage,
                                   universe=_grouped(companies, people, enrollments),
                                   rows=rows, persona_fn=persona_fn)
    result = fill(picked, fill_stage, today=TODAY, rows=rows, max_per_level=max_per_level,
                  remaining=dict(remaining or REMAINING), rank_fn=PRIORITY,
                  persona_fn=persona_fn)
    return acc_stage, fill_stage, picked, refill, result, people


def _buckets(stage) -> dict[str, str]:
    out = {s.id: s.reason for s in stage._stopped}
    out.update({rid: 'pick' for rid in stage._passed})
    return out


# ------------------------------------------------------- the end-to-end run


def test_fill_every_person_lands_in_its_bucket() -> None:
    acc_stage, stage, picked, _refill, result, people = _run()
    stage.balance()
    acc_stage.balance()
    check('arrived equals the people count', len(stage._arrived), len(people))
    check('every fixture person lands in its listed bucket', _buckets(stage), EXPECTED)
    check('picks are exactly the passed people',
          sorted(p.record_id for p in result.picks), sorted(stage._passed))
    check('persona_counts over every arrived person', result.persona_counts,
          {'record': 12, 'title': 3, 'level_role': 1, 'none': 2})
    detail = {s.id: s.detail for s in stage._stopped}
    check('no_persona detail names the title verdict',
          (detail['p-a-agent'], detail['p-b-unk']),
          ('title:no_match', 'title:unknown_persona:Regional boss'))
    check('held detail names the Planning row', detail['p-b-ceo'],
          'row 6 podcast/Leasing/L4/C-suite/11-250/guest-invite')
    check('level_taken detail', detail['p-a-owner'], 'L4: max 1 per account')
    check('contacted_recently detail is the date', detail['p-b-recent'], '2026-08-01')
    check('lookup_failed detail is the date', detail['p-c-lookup'], '2026-09-20')
    check('exhausted detail names the angle', detail['p-c-exh'], 'lead-response')


def test_fill_pick_fields() -> None:
    *_rest, result, _people = _run()
    by_id = {p.record_id: p for p in result.picks}
    got = {rid: (p.campaign_row, p.campaign_id, p.use_case, p.needs_contact, p.persona,
                 p.persona_source, p.company_domain) for rid, p in by_id.items()}
    check('pick fields', got, {
        'p-a-ceo': (2, 'cid-l4-sales', 'leasing-service', False, 'C-suite', 'record',
                    'rich.example.com'),
        'p-c-owner': (8, 'cid-8', 'advice', True, 'C-suite', 'title', 'third.example.com'),
        'p-a-hol': (3, 'cid-l3-sales', 'lead-response', True, 'Head of leasing', 'record',
                    'rich.example.com'),
        'p-b-hol': (3, 'cid-l3-sales', 'lead-response', True, 'Head of leasing', 'record',
                    'second.example.com'),
        'p-a-lm': (4, 'cid-4', 'lead-response', True, 'Leasing manager', 'title',
                   'rich.example.com'),
        'p-c-agent': (5, 'cid-5', 'lead-response', True, 'Leasing agent', 'record',
                      'third.example.com'),
    })
    ceo = by_id['p-a-ceo']
    check('slice comes from the row, never the record',
          (ceo.slice, ceo.lane, ceo.level, ceo.function, ceo.slice_derived),
          ('Ops/L4/sales', 'sales', 'L4', 'Ops', True))
    check('a record slice that already matches is not derived',
          (by_id['p-a-lm'].slice, by_id['p-a-lm'].slice_derived), ('Leasing/L2/sales', False))
    check('email and verified_on carried from the record',
          (ceo.email, ceo.verification, ceo.verified_on),
          ('ceo@rich.example.com', 'Verified', date(2026, 10, 1)))
    check('to_dict carries the C3 fields',
          {k: by_id['p-a-hol'].to_dict()[k] for k in ('campaign_ids', 'needs_contact', 'persona')},
          {'campaign_ids': ['cid-l3-sales'], 'needs_contact': True, 'persona': 'Head of leasing'})
    check('reverify lists the stale verified pick only',
          [(r['record_id'], r['email'], r['verified_on']) for r in result.reverify],
          [('p-a-lm', 'lm@rich.example.com', '2026-08-01')])
    check('allocation channels report',
          result.allocation['channels']['Email'],
          {'remaining': 440, 'assigned_live': 6, 'kept': 6, 'trimmed': 0})


def test_fill_flags() -> None:
    _a, stage, *_rest = _run()
    flags: dict[str, set[str]] = {}
    for f in stage._flags:
        flags.setdefault(f.reason, set()).add(f.id)
    check('persona_from_title flags', flags.get('fill:persona_from_title'),
          {'p-a-owner', 'p-a-lm', 'p-c-owner'})
    check('persona_from_level flags', flags.get('fill:persona_from_level'), {'p-b-coo'})
    check('needs_contact flags', flags.get('fill:needs_contact'),
          {'p-c-owner', 'p-a-hol', 'p-b-hol', 'p-a-lm', 'p-c-agent'})
    check('slice_derived on every pick whose record slice differs',
          flags.get('fill:slice_derived'), {'p-a-ceo', 'p-c-owner', 'p-a-hol', 'p-b-hol',
                                            'p-c-agent'})


# --------------------------------------------------------- account picking


def test_pick_accounts_ranks_bank_then_never_searched() -> None:
    acc_stage, _s, picked, refill, _r, _p = _run()
    check('bank-rich first (more levels first), then never searched',
          [p.record_id for p in picked], ['acct-third', 'acct-rich', 'acct-second', 'acct-never'])
    stopped = {s.id: (s.reason, s.detail) for s in acc_stage._stopped}
    check('searched and empty stays Exhausted', stopped,
          {'acct-empty': ('accounts:not_available', 'Exhausted')})
    by_id = {p.record_id: p for p in picked}
    check('bank fields on the pick',
          {rid: (p.bank_candidates, p.levels_with_candidates, p.fillable, p.people_found_at)
           for rid, p in by_id.items()},
          {'acct-third': (4, ('L1', 'L2', 'L3', 'L4'), 4, '2026-10-02'),
           'acct-rich': (4, ('L2', 'L3', 'L4'), 3, '2026-10-01'),
           'acct-second': (4, ('L3', 'L4'), 2, '2026-10-01'),
           'acct-never': (0, (), 0, None)})
    check('a bank-only account reads Available, not Exhausted',
          by_id['acct-third'].view.state, 'Available')
    check('benched_emailable still snapshotted',
          (by_id['acct-rich'].benched_emailable, by_id['acct-third'].benched_emailable), (2, 0))


def test_refill_lists_only_never_searched() -> None:
    acc_stage, _s, _picked, refill, _r, _p = _run()
    check('refill entries', refill, [{
        'record_id': 'acct-never', 'name': 'acct-never', 'domain': 'never.example.com',
        'employee_range': '11-50', 'people_found_at': None, 'bank_candidates': 0,
        'benched_emailable': 0, 'distinct_slices': 0, 'slices': []}])
    check('refill flag only on the never-searched account',
          [(f.id, f.detail) for f in acc_stage._flags if f.reason == 'accounts:refill_needed'],
          [('acct-never', 'never searched (people_found_at empty)')])


def test_pick_accounts_routable_row_counts_planning_not_archived() -> None:
    companies = [_company('acct-retail', 'retail.example.com', sub_niche='Commercial / Retail',
                          found_at=None)]
    planning_only = [dataclasses.replace(r, status=STATUS_PLANNING) for r in live_rows()
                     if r.status != STATUS_ARCHIVED]
    stage = _ledger('t').stage('accounts')
    pick_accounts(None, 25, today=TODAY, stage=stage, universe=_grouped(companies, [], []),
                  rows=live_rows())
    stage.balance()
    check('no Live or Planning row takes the sub-niche',
          [(s.id, s.reason) for s in stage._stopped],
          [('acct-retail', 'accounts:no_routable_row')])

    companies = [_company('acct-pm', 'pm.example.com', found_at=None)]
    stage = _ledger('t').stage('accounts')
    picked, _ = pick_accounts(None, 25, today=TODAY, stage=stage,
                              universe=_grouped(companies, [], []), rows=planning_only)
    stage.balance()
    check('Planning rows count as routable', [p.record_id for p in picked], ['acct-pm'])

    archived_only = [r for r in live_rows() if r.status == STATUS_ARCHIVED]
    stage = _ledger('t').stage('accounts')
    pick_accounts(None, 25, today=TODAY, stage=stage, universe=_grouped(companies, [], []),
                  rows=archived_only)
    check('Archived rows never count', [s.reason for s in stage._stopped],
          ['accounts:no_routable_row'])


def test_pick_accounts_nobody_found_is_skipped() -> None:
    # Luka, 2026-10-05: an account the people search came back empty on is
    # marked in Attio (people_found 0) and never gone over again.
    companies = [_company('acct-empty', 'empty.example.com', people_found=0),
                 _company('acct-found', 'found.example.com', found_at=None, people_found=3)]
    stage = _ledger('t').stage('accounts')
    picked, _ = pick_accounts(None, 25, today=TODAY, stage=stage,
                              universe=_grouped(companies, [], []), rows=live_rows())
    stage.balance()
    check('people_found 0 stops nobody_found, before any state',
          [(s.id, s.reason, s.detail) for s in stage._stopped],
          [('acct-empty', 'accounts:nobody_found', 'people_found_at 2026-10-01')])
    check('a count above 0 is never a stop', [p.record_id for p in picked], ['acct-found'])

    stage = _ledger('t').stage('accounts')
    picked, _ = pick_cohort(None, ['acct-empty'], today=TODAY, stage=stage,
                            universe=_grouped(companies[:1], [], []), rows=live_rows())
    check('the cohort picker skips it too', [s.reason for s in stage._stopped],
          ['accounts:nobody_found'])

    # Binned (icp_status Unreachable): skipped first, even with people banked.
    companies = [_company('acct-binned', 'binned.example.com', people_found=31,
                          icp_status='Unreachable')]
    stage = _ledger('t').stage('accounts')
    picked, _ = pick_accounts(None, 25, today=TODAY, stage=stage,
                              universe=_grouped(companies, [], []), rows=live_rows())
    stage.balance()
    check('icp_status Unreachable stops accounts:unreachable',
          [(s.id, s.reason) for s in stage._stopped], [('acct-binned', 'accounts:unreachable')])

    # Out of the ICP (Out - Commercial, Out - HOA, ...): never picked.
    companies = [_company('acct-out', 'out.example.com', people_found=5, icp_status='Out - HOA'),
                 _company('acct-in', 'in.example.com', found_at=None, icp_status='In ICP')]
    stage = _ledger('t').stage('accounts')
    picked, _ = pick_accounts(None, 25, today=TODAY, stage=stage,
                              universe=_grouped(companies, [], []), rows=live_rows())
    # The pool is niche + size (Luka, 2026-10-08): blank and Unclassified
    # icp_status are eligible; only Borderline (and Out/Unreachable) stop.
    companies = [_company('acct-blank', 'blank.example.com', found_at=None, icp_status=None),
                 _company('acct-uncl', 'uncl.example.com', found_at=None, icp_status='Unclassified'),
                 _company('acct-border', 'border.example.com', found_at=None, icp_status='Borderline'),
                 _company('acct-ok', 'ok.example.com', found_at=None)]
    stage2 = _ledger('t').stage('accounts')
    picked2, _ = pick_accounts(None, 25, today=TODAY, stage=stage2,
                               universe=_grouped(companies, [], []), rows=live_rows())
    check('blank and Unclassified are picked; only Borderline stops accounts:not_in_icp',
          (sorted((s.id, s.reason, s.detail) for s in stage2._stopped), sorted(p.record_id for p in picked2)),
          ([('acct-border', 'accounts:not_in_icp', 'icp_status Borderline')],
           ['acct-blank', 'acct-ok', 'acct-uncl']))
    check('icp_status Out - ... stops accounts:out_of_icp; In ICP is picked',
          ([(s.id, s.reason) for s in stage._stopped], [p.record_id for p in picked]),
          ([('acct-out', 'accounts:out_of_icp')], ['acct-in']))


def test_pick_accounts_over_batch() -> None:
    companies, people, enrollments = universe()
    stage = _ledger('t').stage('accounts')
    picked, _ = pick_accounts(None, 2, today=TODAY, stage=stage,
                              universe=_grouped(companies, people, enrollments),
                              rows=live_rows(), persona_fn=fake_persona_fn)
    stage.balance()
    check('first n by rank pass', [p.record_id for p in picked], ['acct-third', 'acct-rich'])
    check('the rest stop over_batch',
          sorted(s.id for s in stage._stopped if s.reason == 'accounts:over_batch'),
          ['acct-never', 'acct-second'])


# ------------------------------------------------- size split (2026-10-08)


def _sized(prefix: str, size: str, k: int) -> list[dict]:
    """`k` never-searched accounts of one size; they rank by record id."""
    return [_company(f'{prefix}-{i:02d}', f'{prefix}-{i:02d}.example.com', found_at=None,
                     size=size) for i in range(k)]


def _size_flags(stage) -> dict[str, str]:
    return {f.id: f.detail for f in stage._flags if f.reason == 'accounts:size_band_short'}


def test_pick_accounts_size_split_12_13() -> None:
    """Luka, 2026-10-08: half 51-250, half 11-50; 25 is 12 + 13 (the odd one
    always to 11-50). The 51-250 accounts outrank most 11-50 ones here, so a
    size-first order would take far more of them."""
    companies, people, enrollments = universe()          # 11-50, three with a bank
    companies = companies + _sized('a-big', '51-250', 20) + _sized('b-small', '11-50', 20)
    stage = _ledger('t').stage('accounts')
    picked, _ = pick_accounts(None, 25, today=TODAY, stage=stage,
                              universe=_grouped(companies, people, enrollments),
                              rows=live_rows(), persona_fn=fake_persona_fn)
    stage.balance()
    sizes = [p.employee_range for p in picked]
    check('25 = 12 x 51-250 + 13 x 11-50', (sizes.count('51-250'), sizes.count('11-50')), (12, 13))
    check('each band its best-ranked (bank first), the batch in rank order',
          [p.record_id for p in picked],
          ['acct-third', 'acct-rich', 'acct-second'] + [f'a-big-{i:02d}' for i in range(12)]
          + ['acct-never'] + [f'b-small-{i:02d}' for i in range(9)])
    check('no band short: nobody flagged size_band_short', _size_flags(stage), {})
    over = {s.id: s.detail for s in stage._stopped if s.reason == 'accounts:over_batch'}
    check('over_batch: 8 + 11, detail the size',
          (len(over), over['a-big-12'], over['b-small-09']),
          (19, 'employee_range 51-250', 'employee_range 11-50'))
    check('size_split report', size_split(picked, size_targets(25)),
          {'targets': {'51-250': 12, '11-50': 13}, 'picked': {'11-50': 13, '51-250': 12},
           'short': []})
    check('size_targets: even, all 51-250, all 11-50',
          (size_targets(24), size_targets(25, 100), size_targets(25, 0)),
          ({'51-250': 12, '11-50': 12}, {'51-250': 25, '11-50': 0}, {'51-250': 0, '11-50': 25}))


def test_pick_accounts_short_band_fills_from_other() -> None:
    """A band with too few eligible accounts: the other band fills its
    slots, best-ranked first, and every fill-in is flagged."""
    stage = _ledger('t').stage('accounts')
    picked, _ = pick_accounts(None, 25, today=TODAY, stage=stage, rows=live_rows(),
                              universe=_grouped(_sized('a-big', '51-250', 5)
                                                + _sized('b-small', '11-50', 30), [], []))
    stage.balance()
    check('51-250 short: 5 + 20', [p.record_id for p in picked],
          [f'a-big-{i:02d}' for i in range(5)] + [f'b-small-{i:02d}' for i in range(20)])
    check('the 7 fill-ins are flagged, naming the short band', _size_flags(stage),
          {f'b-small-{i:02d}': '51-250 short (5 of 12); filled from 11-50' for i in range(13, 20)})
    check('size_split says 51-250 is short', size_split(picked, size_targets(25)),
          {'targets': {'51-250': 12, '11-50': 13}, 'picked': {'51-250': 5, '11-50': 20},
           'short': ['51-250']})

    stage = _ledger('t').stage('accounts')
    picked, _ = pick_accounts(None, 25, today=TODAY, stage=stage, rows=live_rows(),
                              universe=_grouped(_sized('a-big', '51-250', 30)
                                                + _sized('b-small', '11-50', 3), [], []))
    stage.balance()
    check('11-50 short: 22 + 3', [p.employee_range for p in picked].count('51-250'), 22)
    check('... 10 fill-ins flagged', _size_flags(stage),
          {f'a-big-{i:02d}': '11-50 short (3 of 13); filled from 51-250' for i in range(12, 22)})

    stage = _ledger('t').stage('accounts')
    picked, _ = pick_accounts(None, 25, today=TODAY, stage=stage, rows=live_rows(),
                              universe=_grouped(_sized('a-big', '51-250', 2)
                                                + _sized('b-small', '11-50', 4), [], []))
    stage.balance()
    check('both short: everything picked, nobody to fill from',
          (len(picked), _size_flags(stage),
           size_split(picked, size_targets(25))['short']), (6, {}, ['51-250', '11-50']))


def _co_size(rid: str, size: str | None, icp: str | None) -> dict:
    """A never-searched account; `size=None` leaves employee_range unset."""
    c = _company(rid, f'{rid}.example.com', found_at=None, size=size or '11-50', icp_status=icp)
    if size is None:
        del c['values']['employee_range']
    return c


def test_size_rule_10() -> None:
    """Luka, 2026-10-21 (Rule 10): In ICP is in size at any vendor range
    below 251-1K, its band the 11-50 side unless the vendor says 51-250; an
    unverified account (blank icp_status) still needs 11-50 or 51-250."""
    cos = [_co_size('in-blank', None, 'In ICP'), _co_size('in-1-10', '1-10', 'In ICP'),
           _co_size('in-251', '251-1K', 'In ICP'), _co_size('in-1k', '1K-5K', 'In ICP'),
           _co_size('in-big', '51-250', 'In ICP'), _co_size('nil-nil', None, None),
           _co_size('nil-1-10', '1-10', None), _co_size('nil-small', '11-50', None),
           _co_size('uncl-1-10', '1-10', 'Unclassified')]
    check('size_band per account', {Attio.record_id(c): size_band(c) for c in cos},
          {'in-blank': '11-50', 'in-1-10': '11-50', 'in-251': None, 'in-1k': None,
           'in-big': '51-250', 'nil-nil': None, 'nil-1-10': None, 'nil-small': '11-50',
           'uncl-1-10': None})
    stage = _ledger('t').stage('accounts')
    picked, _ = pick_accounts(None, 25, today=TODAY, stage=stage,
                              universe=_grouped(cos, [], []), rows=live_rows())
    stage.balance()
    check('In ICP blank/1-10 picked on the 11-50 side, 51-250 big',
          sorted((p.record_id, p.employee_range) for p in picked),
          [('in-1-10', '11-50'), ('in-big', '51-250'), ('in-blank', '11-50'), ('nil-small', '11-50')])
    check('251-1K+ and unverified off-band accounts stop accounts:out_of_size',
          sorted((s.id, s.reason, s.detail) for s in stage._stopped),
          [('in-1k', 'accounts:out_of_size', 'employee_range 1K-5K, icp_status In ICP'),
           ('in-251', 'accounts:out_of_size', 'employee_range 251-1K, icp_status In ICP'),
           ('nil-1-10', 'accounts:out_of_size', 'employee_range 1-10, icp_status blank'),
           ('nil-nil', 'accounts:out_of_size', 'employee_range blank, icp_status blank'),
           ('uncl-1-10', 'accounts:out_of_size', 'employee_range 1-10, icp_status Unclassified')])

    # 51-250 short: In ICP small-side accounts (blank, 1-10) fill the batch to 25.
    big = _sized('a-big', '51-250', 4)
    small = ([_co_size(f'b-blank-{i:02d}', None, 'In ICP') for i in range(12)]
             + [_co_size(f'c-tiny-{i:02d}', '1-10', 'In ICP') for i in range(12)])
    stage = _ledger('t').stage('accounts')
    picked, _ = pick_accounts(None, 25, today=TODAY, stage=stage,
                              universe=_grouped(big + small, [], []), rows=live_rows())
    stage.balance()
    check('51-250 short (4): the small side fills the batch to 25',
          (len(picked), [p.employee_range for p in picked].count('51-250')), (25, 4))
    check('... the 8 fill-ins flagged, named 11-50', set(_size_flags(stage).values()),
          {'51-250 short (4 of 12); filled from 11-50'})

    class Q:
        def __init__(self):
            self.filters = []

        def query(self, obj, filter=None, limit=500):
            self.filters.append(filter)
            return list(cos)

        def referencing(self, obj, attribute, ids, target_object='people'):
            return []
    q = Q()
    companies, _p, _e = load_universe(q)
    check('load_universe reads 11-50, 51-250 or In ICP, then drops off-band accounts',
          (q.filters[0]['$and'][1], sorted(Attio.record_id(c) for c in companies)),
          ({'$or': [{'employee_range': '11-50'}, {'employee_range': '51-250'}, {'icp_status': 'In ICP'}]},
           ['in-1-10', 'in-big', 'in-blank', 'nil-small']))


def test_size_rule_10_reaches_allocate_and_route() -> None:
    """Bug hunt 2026-10-21: `allocate.row_matches` and `route._row_applies`
    compare the pick's `employee_range` against a row's '11-250', and a raw
    vendor '1-10' never fits that. They never see the raw range: the pick
    stamps `size_band`'s band (11-50 for In ICP 1-10/blank), for both
    `pick_accounts` and `pick_cohort`, so an In ICP 1-10 CEO is allotted a
    row and routes. In ICP 251-1K and unverified 1-10 never reach fill."""
    from . import allocate, route as route_mod
    cos = [_company('r10-tiny', 'tiny.example.com', size='1-10', icp_status='In ICP'),
           _co_size('r10-blank', None, 'In ICP'),
           _company('r10-251', 'big.example.com', size='251-1K', icp_status='In ICP'),
           _company('r10-nil', 'nil.example.com', size='1-10', icp_status=None)]
    people = [_person(f'p-{Attio.record_id(c)}', Attio.record_id(c), persona='C-suite', title='CEO',
                      level='L4', role='Executive / Owner', email=f'ceo@{Attio.record_id(c)}.example.com',
                      verification='Verified', verified_on='2026-10-01') for c in cos]
    rows = [r for r in live_rows() if r.row == 2]     # the one L4 Email row, 11-250
    for how in ('pick_accounts', 'pick_cohort'):
        ledger = _ledger('planner_test')
        acc_stage, fill_stage = ledger.stage('accounts'), ledger.stage('fill')
        uni = _grouped(cos, people, [])
        if how == 'pick_accounts':
            picked, _ = pick_accounts(None, 25, today=TODAY, stage=acc_stage, universe=uni,
                                      rows=rows, persona_fn=fake_persona_fn)
        else:
            picked, _ = pick_cohort(None, [Attio.record_id(c) for c in cos], today=TODAY,
                                    stage=acc_stage, universe=uni, rows=rows,
                                    persona_fn=fake_persona_fn)
        # pick_cohort keeps its exact list (10088378): the off-size two are
        # picked with their raw range and their people stop fill:no_row.
        check(f'{how}: In ICP 1-10/blank picked as 11-50',
              sorted((p.record_id, p.employee_range) for p in picked),
              [('r10-blank', '11-50'), ('r10-tiny', '11-50')] if how == 'pick_accounts' else
              [('r10-251', '251-1K'), ('r10-blank', '11-50'), ('r10-nil', '1-10'), ('r10-tiny', '11-50')])
        result = fill(picked, fill_stage, today=TODAY, rows=rows, max_per_level=1,
                      remaining=dict(REMAINING), rank_fn=PRIORITY, persona_fn=fake_persona_fn)
        stops = {s.id: s.reason for s in fill_stage._stopped}
        check(f'{how}: the In ICP 1-10 and blank CEOs are never fill:no_row',
              (stops.get('p-r10-tiny'), stops.get('p-r10-blank')), (None, None))
        got = sorted(pp.person_id if hasattr(pp, 'person_id') else Attio.record_id(pp.person)
                     for pp in result.picks)
        check(f'{how}: both CEOs picked', got, ['p-r10-blank', 'p-r10-tiny'])
        row2 = rows[0]
        for pp in result.picks:
            check(f'{how}: {Attio.record_id(pp.person)} carries the 11-50 band and routes to the 11-250 row',
                  (pp.employee_range, route_mod._row_applies(row2, route_mod.slice_key(pp))),
                  ('11-50', True))
    # The raw vendor range is what would fail: proof the band stamp is the fix.
    raw = allocate.Candidate(record_id='x', account_id='a', persona='C-suite', level='L4',
                             role_type='Executive / Owner', rank_key=(0,), employee_range='1-10')
    check('a raw 1-10 would not fit the 11-250 row (why the pick stamps the band)',
          (allocate.row_matches(raw, rows[0]),
           allocate.row_matches(dataclasses.replace(raw, employee_range='11-50'), rows[0])),
          (False, True))


def test_pick_cohort_has_no_size_split() -> None:
    """`--cohort` keeps its exact list: a cohort of 20 51-250 accounts is
    picked whole, in file order, with no size flag."""
    companies = _sized('a-big', '51-250', 20)
    cohort_ids = [Attio.record_id(c) for c in reversed(companies)]
    stage = _ledger('t').stage('accounts')
    picked, _ = pick_cohort(None, cohort_ids, today=TODAY, stage=stage,
                            universe=_grouped(companies, [], []), rows=live_rows())
    stage.balance()
    check('every cohort account, in file order', [p.record_id for p in picked], cohort_ids)
    check('no size flag on a cohort', _size_flags(stage), {})
    check('size_split with no targets is never short', size_split(picked, None),
          {'targets': None, 'picked': {'51-250': 20}, 'short': []})


# ------------------------------------------------------------------ cohort


def test_read_cohort_parses_first_column_in_file_order() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        path = os.path.join(tmp, 'cohort.txt')
        with open(path, 'w') as f:
            f.write('acct-full\tfull.example.com\tFull Co\n')
            f.write('\n')
            f.write('acct-thin\tthin.example.com\tThin Co\n')
        check('read_cohort keeps file order, id column only',
              read_cohort(path), ['acct-full', 'acct-thin'])


def test_pick_cohort_arrives_only_the_cohort_ids() -> None:
    companies, people, enrollments = universe()
    cohort_ids = ['acct-never', 'acct-empty', 'acct-missing', 'acct-rich']
    stage = _ledger('t').stage('accounts')
    picked, refill = pick_cohort(None, cohort_ids, today=TODAY, stage=stage,
                                 universe=_grouped(companies, people, enrollments),
                                 rows=live_rows(), persona_fn=fake_persona_fn)
    stage.balance()
    check('arrived is exactly the cohort ids', list(stage._arrived), cohort_ids)
    check('picked keeps file order', [p.record_id for p in picked], ['acct-never', 'acct-rich'])
    stopped = {s.id: (s.reason, s.detail) for s in stage._stopped}
    check('cohort stops', stopped, {
        'acct-empty': ('accounts:not_available', 'Exhausted'),
        'acct-missing': ('accounts:cohort_unavailable', 'no company record for this id')})
    check('refill lists the never-searched cohort account only',
          [r['record_id'] for r in refill], ['acct-never'])


def test_pick_cohort_never_reorders() -> None:
    companies, people, enrollments = universe()
    cohort_ids = ['acct-second', 'acct-rich', 'acct-third']
    stage = _ledger('t').stage('accounts')
    picked, _ = pick_cohort(None, cohort_ids, today=TODAY, stage=stage,
                            universe=_grouped(companies, people, enrollments), rows=live_rows())
    stage.balance()
    check('picked order mirrors the cohort file, not bank depth',
          [p.record_id for p in picked], cohort_ids)


def test_benched_emailable() -> None:
    _c, people, _e = universe()
    rich = [p for p in people if p['values']['company'][0]['target_record_id'] == 'acct-rich']
    view = account_view(None, [], [], today=TODAY)
    check('two emailable, one slice on record (dnc and no-email excluded)',
          benched_emailable(rich, view), (2, 1, ['Leasing/L2/sales']))


# --------------------------------------------------------- isolated buckets


def _view(active: tuple[str, ...] = ()) -> AccountView:
    return AccountView(state='In sequence' if active else 'Available', next_sweep=None,
                       reason='test', active_person_ids=active, active_slices=(),
                       verified_people=0, catch_all_people=0, last_send=None,
                       sequence_end=None)


def _account(rid: str, people: list[dict], *, active=(), enrollments=()) -> AccountPick:
    return AccountPick(
        record_id=rid, name=rid, domain=f'{rid}.example.com', employee_range='11-50',
        sub_niches=('Third-party PM',), view=_view(tuple(active)), last_touch=None,
        benched_emailable=0, distinct_slices=0, company=_company(rid, f'{rid}.example.com'),
        people=tuple(people), enrollments=tuple(enrollments))


def _fill_isolated(accounts, *, rows=None, max_per_level=1, remaining=None):
    stage = _ledger('t').stage('fill')
    result = fill(accounts, stage, today=TODAY, rows=rows or live_rows(),
                  max_per_level=max_per_level, remaining=remaining or dict(REMAINING),
                  rank_fn=PRIORITY, persona_fn=fake_persona_fn)
    stage.balance()
    return stage, result


def test_fill_in_sequence_and_account_cap() -> None:
    active = ('p-s-1', 'p-s-2', 'p-s-3', 'p-s-4')
    people = [_person('p-s-1', 'acct-s', persona='C-suite', level='L4'),
              _person('p-s-new', 'acct-s', persona='Head of leasing', level='L3', role='Leasing')]
    stage, result = _fill_isolated([_account('acct-s', people, active=active)])
    check('in_sequence, then account_cap at 4 active', _buckets(stage),
          {'p-s-1': 'fill:in_sequence', 'p-s-new': 'fill:account_cap'})
    check('no picks', result.picks, [])


def test_fill_no_share() -> None:
    rows = [dataclasses.replace(r, share=0.0 if r.row == 3 else None) if r.row in (3, 7) else r
            for r in live_rows()]
    people = [_person('p-ns', 'acct-ns', persona='Head of leasing', level='L3', role='Leasing')]
    stage, _r = _fill_isolated([_account('acct-ns', people)], rows=rows)
    check('every eligible row has no share', [(s.id, s.reason, s.detail) for s in stage._stopped],
          [('p-ns', 'fill:no_share', 'rows 3,7')])


def test_fill_over_daily_total() -> None:
    accounts = [_account(f'acct-t{i}', [_person(f'p-t{i}', f'acct-t{i}', persona='Leasing agent',
                                                 level='L1', role='Leasing')])
                for i in (1, 2)]
    stage, result = _fill_isolated(accounts, remaining={'Email': 1, 'LinkedIn': 30})
    check('one kept, one trimmed', _buckets(stage),
          {'p-t1': 'pick', 'p-t2': 'fill:over_daily_total'})
    check('trim detail', [s.detail for s in stage._stopped], ['Email: remaining 1'])
    check('the kept one is on R5', [p.campaign_row for p in result.picks], [5])


def test_fill_max_per_level_two() -> None:
    people = [_person(f'p-m{i}', 'acct-m', persona='C-suite', title='CEO', level='L4')
              for i in (1, 2, 3)]
    stage, result = _fill_isolated([_account('acct-m', people)], max_per_level=2)
    check('two C-suite get through, the third is level_taken', _buckets(stage),
          {'p-m1': 'pick', 'p-m2': 'fill:held_planning', 'p-m3': 'fill:level_taken'})
    check('the level_taken detail names the rule', [s.detail for s in stage._stopped
                                                     if s.reason == 'fill:level_taken'],
          ['L4: max 2 per account'])
    check('the pick went to R2', [p.campaign_row for p in result.picks], [2])


def test_fill_catch_all_flag_and_persona_fn_none() -> None:
    """With no title rules the fallback is level + role only; an on-file
    catch-all pick is flagged."""
    people = [_person('p-x', 'acct-x', title='Owner', level='L4', role='Executive / Owner',
                      email='o@x.example.com', verification='Catch-all',
                      verified_on='2026-10-01'),
              _person('p-y', 'acct-x', title='Leasing Manager', level='L2', role='Operations')]
    stage = _ledger('t').stage('fill')
    result = fill([_account('acct-x', people)], stage, today=TODAY, rows=live_rows(),
                  max_per_level=1, remaining=dict(REMAINING))
    stage.balance()
    check('level_role for the owner, none for an L2 in Operations', result.persona_counts,
          {'record': 0, 'title': 0, 'level_role': 1, 'none': 1})
    check('buckets', _buckets(stage), {'p-x': 'pick', 'p-y': 'fill:no_persona'})
    check('no_persona detail', [s.detail for s in stage._stopped], ['level_role:L2/Operations'])
    check('catch_all_used flag', [f.id for f in stage._flags if f.reason == 'fill:catch_all_used'],
          ['p-x'])
    check('an on-file fresh catch-all needs no contact', result.picks[0].needs_contact, False)


# --------------------------------------------------------------- helpers


def test_resolve_persona_branches() -> None:
    p = _person('p', 'a', title='Owner', level='L3', role='Leasing')
    check('title wins over level+role', resolve_persona(p, fake_persona_fn),
          ('C-suite', 'title', 'owner'))
    check('no persona_fn -> level+role', resolve_persona(p, None),
          ('Head of leasing', 'level_role', ''))
    crash = _person('p', 'a', title='Chief Operating Officer', level='L4')
    check('a crash falls to level+role', resolve_persona(crash, fake_persona_fn),
          ('C-suite', 'level_role', ''))
    rec = _person('p', 'a', persona='Leasing agent', title='CEO')
    check('record wins', resolve_persona(rec, fake_persona_fn), ('Leasing agent', 'record', ''))
    bogus = _person('p', 'a', persona='Intern', level='L9')
    check('unknown record persona and no rules', resolve_persona(bogus, None),
          (None, 'none', 'level_role:L9/None'))


def test_title_rank() -> None:
    pri = substring_rank({'C-suite': ['CEO', 'Owner', 'President']})
    check('first matching entry, case-insensitive',
          title_rank('Co-Owner & President', 'C-suite', pri), 1)
    check('no match ranks after the list', title_rank('Partner', 'C-suite', pri), 3)
    check('no list ranks 0', title_rank('anything', 'Leasing agent', pri), 0)
    check('blank title', title_rank(None, 'C-suite', pri), 3)
    check('no rank fn ranks 0', title_rank('CEO', 'C-suite', None), 0)

    def boom(persona, title):
        raise ValueError('bad persona')
    check('a crash ranks last', title_rank('CEO', 'C-suite', boom), UNRANKED)


def test_contact_history_helpers() -> None:
    p = _person('p-h', 'a', last_contacted_on='2026-03-01')
    enrs = [_enrollment('e1', 'a', 'p-h', enrolled='2026-06-10'),
            _enrollment('e2', 'a', 'p-h', enrolled='2026-09-30', outcome='Never sent'),
            _enrollment('e3', 'a', 'someone-else', enrolled='2026-10-01')]
    check('last_contacted: max over record + own sent enrollments',
          last_contacted(p, 'p-h', enrs), date(2026, 6, 10))
    check('no history -> None', last_contacted(_person('q', 'a'), 'q', []), None)
    check('not replied', has_replied(p, 'p-h', enrs), False)
    check('contact_status positive', has_replied(
        _person('r', 'a', contact_status='Meeting booked'), 'r', []), True)
    check('last_replied set', has_replied(_person('r', 'a', last_replied='2025-01-01'), 'r', []),
          True)
    check('enrollment outcome Replied - negative', has_replied(
        _person('r', 'a'), 'r', [_enrollment('e', 'a', 'r', outcome='Replied - negative')]), True)
    check('a Never-sent reply never counts', has_replied(
        _person('r', 'a'), 'r', [_enrollment('e', 'a', 'r', outcome='Never sent',
                                             replied='2026-01-01')]), False)
    fresh = _person('n', 'a', email='n@a.com', verification='Verified', verified_on='2026-09-10')
    check('fresh verified -> no contact needed', needs_contact(fresh, TODAY), False)
    check('stale verified -> contact', needs_contact(
        _person('n', 'a', email='n@a.com', verification='Verified', verified_on='2026-09-01'),
        TODAY), True)
    check('invalid -> contact', needs_contact(
        _person('n', 'a', email='n@a.com', verification='Invalid', verified_on='2026-10-01'),
        TODAY), True)
    check('no email -> contact', needs_contact(_person('n', 'a'), TODAY), True)


def test_needs_contact_matches_preflight_stale_gate() -> None:
    """I7 (2026-10-05): every address pre-flight would hold
    `gate:stale_verification` must reach the contact step, so the planner's
    age rule is pre-flight's exactly: same field (`email_verification`
    active_from), same limit, same strict `>`. An undated grade (pre-flight
    only flags it) is re-checked too, the safe side."""
    from datetime import timedelta
    from tools.ingest.preflight import STALE_VERIFICATION_DAYS, verification_age_days
    from .models import BENCH_MAX_AGE_DAYS
    check('planner limit is pre-flight limit', BENCH_MAX_AGE_DAYS, STALE_VERIFICATION_DAYS)
    for grade in ('Verified', 'Catch-all'):
        for days in (0, 29, 30, 31, 65):
            p = _person('s', 'a', email='s@a.com', verification=grade,
                        verified_on=(TODAY - timedelta(days=days)).isoformat())
            held = verification_age_days(p, TODAY) > STALE_VERIFICATION_DAYS
            check(f'{grade} {days} days: needs_contact iff pre-flight holds it',
                  needs_contact(p, TODAY), held)
    undated = _person('s', 'a', email='s@a.com', verification='Verified')
    check('undated grade: re-checked', (verification_age_days(undated, TODAY),
                                        needs_contact(undated, TODAY)), (None, True))
    *_rest, result, _people = _run()
    stale = {p.record_id: p.needs_contact for p in result.picks if p.verification == 'Verified'
             and p.verified_on and (TODAY - p.verified_on).days > STALE_VERIFICATION_DAYS}
    check('a stale Verified pick in the fixture world carries needs_contact', stale,
          {'p-a-lm': True})


def test_screen_person_precedence_and_bank_candidates() -> None:
    both = _person('p-z', 'a', persona='C-suite', dnc=True, last_contacted_on='2026-10-01')
    check('suppressed beats everything', screen_person(
        both, [], set(), today=TODAY, persona_fn=None).stop, 'fill:person_suppressed')
    s = screen_person(_person('p-q', 'a', contact_status='Bounced'), [], set(), today=TODAY,
                      persona_fn=None)
    check('unreachable status detail', (s.stop, s.detail),
          ('fill:person_suppressed', 'contact_status=Bounced'))
    recent_and_active = _person('p-r', 'a', persona='Head of leasing',
                                last_contacted_on='2026-10-01')
    check('in_sequence beats contacted_recently', screen_person(
        recent_and_active, [], {'p-r'}, today=TODAY, persona_fn=None).stop, 'fill:in_sequence')
    checked_with_email = _person('p-e', 'a', persona='Leasing agent', checked_at='2026-10-01',
                                 email='e@a.com', verification='Catch-all',
                                 verified_on='2026-10-01')
    s = screen_person(checked_with_email, [], set(), today=TODAY, persona_fn=None)
    check('a recent check that found a sendable email is not a failed lookup',
          (s.stop, s.level), (None, 'L1'))
    view = _view(('p-r',))
    got = bank_candidates([both, recent_and_active, checked_with_email], [], view, today=TODAY,
                          persona_fn=None)
    check('bank_candidates keeps the unstopped only', [c.record_id for c in got], ['p-e'])


def test_title_rank_uses_the_finder_regexes() -> None:
    """The real `personas.json` priority lists are regexes over a normalised
    title; the planner ranks with the finder's own `title_priority`, so an
    owner beats a partner and a leasing manager beats a team lead."""
    fn, note = load_rank_fn()
    check('rank fn loads from the finder', note, 'tools.finder.persona.title_priority')
    if fn is None:
        return
    owner = title_rank('Owner', 'C-suite', fn)
    check('owner ranks first among C-suite', owner, 0)
    check('CFO ranks behind the owner', title_rank('CFO', 'C-suite', fn) > owner, True)
    check('a bare Partner ranks behind the CFO',
          title_rank('Partner', 'C-suite', fn) > title_rank('CFO', 'C-suite', fn), True)
    check('Leasing Manager ranks first in its persona',
          title_rank('Leasing Manager', 'Leasing manager', fn), 0)
    check('VP of Leasing beats the list end',
          title_rank('VP of Leasing', 'Head of leasing', fn)
          < title_rank('Leasing Strategist', 'Head of leasing', fn), True)


def test_load_persona_fn_never_raises() -> None:
    original = importlib.import_module

    def boom(name, *a, **k):
        if name == 'tools.finder.persona':
            raise ModuleNotFoundError("No module named 'tools.finder.persona'")
        return original(name, *a, **k)

    fill_mod.importlib.import_module = boom
    try:
        fn, note = load_persona_fn()
    finally:
        fill_mod.importlib.import_module = original
    check('missing module -> (None, note)',
          (fn, note), (None, "missing: ModuleNotFoundError: No module named 'tools.finder.persona'"))


# --------------------------------------------------------- tried_use_cases


def test_tried_use_cases() -> None:
    enrs = [_enrollment('e1', 'a', 'p-u', 'sales/Ops/L3/Head/11-250/owner-reporting'),
            _enrollment('e2', 'a', 'p-u', 'sales/Ops/L3/Head/11-250/Triage-Escalation'),
            _enrollment('e3', 'a', 'other', 'sales/Ops/L3/Head/11-250/lead-response')]
    check('both of the person\'s use cases, lowercased', tried_use_cases('p-u', enrs),
          frozenset({'owner-reporting', 'triage-escalation'}))
    check("a stranger's id gets nothing", tried_use_cases('nobody', enrs), frozenset())


def test_tried_use_cases_ignores_never_sent() -> None:
    enrs = [_enrollment('e', 'a', 'p-ns', 'sales/Ops/L3/Head/11-250/owner-reporting',
                        outcome='Never sent')]
    check('Never-sent-only history: nothing counts as tried',
          tried_use_cases('p-ns', enrs), frozenset())


def test_tried_use_cases_completed_still_counts() -> None:
    enrs = [_enrollment('e', 'a', 'p-c', 'sales/Ops/L3/Head/11-250/owner-reporting',
                        outcome='Completed')]
    check('a Completed enrollment still counts as tried',
          tried_use_cases('p-c', enrs), frozenset({'owner-reporting'}))


def test_tried_use_cases_mixed_history_keeps_only_the_real_one() -> None:
    enrs = [_enrollment('e1', 'a', 'p-mix', 'sales/Ops/L3/Head/11-250/owner-reporting',
                        outcome='Completed'),
            _enrollment('e2', 'a', 'p-mix', 'sales/Ops/L3/Head/11-250/triage-escalation',
                        outcome='Never sent')]
    check('mixed history: only the Completed use case is tried',
          tried_use_cases('p-mix', enrs), frozenset({'owner-reporting'}))


# ------------------------------------------------- sales hook x magnet (F8, F22.8)


def test_tried_magnets() -> None:
    enrs = [_enrollment('e1', 'a', 'p-m', 'sales/Leasing/L4/C-suite/11-250/magnet', magnet_id='90'),
            _enrollment('e2', 'a', 'p-m', 'sales/Leasing/L4/C-suite/11-250/magnet', magnet_id='91'),
            _enrollment('e3', 'a', 'other', 'sales/Leasing/L4/C-suite/11-250/magnet', magnet_id='90')]
    check('both of the person\'s magnet ids', tried_magnets('p-m', enrs), frozenset({'90', '91'}))
    check("a stranger's id gets nothing", tried_magnets('nobody', enrs), frozenset())


def test_tried_magnets_ignores_never_sent() -> None:
    enrs = [_enrollment('e', 'a', 'p-ns', 'sales/Leasing/L4/C-suite/11-250/magnet', magnet_id='90',
                        outcome='Never sent')]
    check('Never-sent-only history: no magnet counts as tried', tried_magnets('p-ns', enrs), frozenset())


def test_tried_magnets_blank_or_missing_id_never_counts() -> None:
    enrs = [_enrollment('e1', 'a', 'p-b', 'sales/Leasing/L4/C-suite/11-250/magnet'),  # no magnet_id at all
            _enrollment('e2', 'a', 'p-b', 'sales/Leasing/L4/C-suite/11-250/magnet', magnet_id='  ')]
    check('a blank or absent magnet_id is never a tried magnet', tried_magnets('p-b', enrs), frozenset())


def test_fill_pick_carries_tried_magnets() -> None:
    enrs = [_enrollment('e1', 'acct-tm', 'p-tm', 'sales/Leasing/L4/C-suite/11-250/magnet', magnet_id='90')]
    people = [_person('p-tm', 'acct-tm', persona='C-suite', level='L4')]
    _stage, result = _fill_isolated([_account('acct-tm', people, enrollments=enrs)])
    check('the one pick carries its tried magnet', [p.tried_magnets for p in result.picks], [frozenset({'90'})])


def test_fill_threads_magnet_fact_names_into_allocate() -> None:
    """engineering-spec PLN-2's 'nothing else changes' promise, and the one
    hop `test_magnet_config_wiring_in_plan` (run.py's helpers, called in
    isolation) and `test_allocate.py` (allocate() called directly) cannot
    see between them: `fill()` must pass `magnet_fact_names` straight
    through to `allocate.allocate` (mutation: fill drops the kwarg before
    calling allocate). A Live magnet Email row, no --facts at all:
    facts_needed lists the 3 listing names for the account, and the pick
    is not facts_pending (PLN-2 test 1, reached through fill this time).
    With no `magnet_fact_names` passed at all (the default), the same row
    asks for nothing extra — the feature is opt-in all the way through."""
    magnet_row = dataclasses.replace(
        _row(20, 'sales', MAGNET_USE_CASE, 'L4', 50),
        required_vars=('subject_1', 'email_1', 'email_2', 'email_3'))
    people = [_person('p-fm', 'acct-fm', persona='C-suite', level='L4')]
    stage = _ledger('t-magnet').stage('fill')
    result = fill([_account('acct-fm', people)], stage, today=TODAY, rows=[magnet_row],
                  max_per_level=1, remaining=dict(REMAINING), magnet_fact_names=ACCOUNT_FACT_NAMES)
    stage.balance()
    check('one pick lands on the magnet row', [p.campaign_row for p in result.picks], [20])
    check('facts_needed lists the 3 listing names (threaded fill -> allocate -> chain_fact_names)',
          next((fn['names'] for fn in result.facts_needed if fn['account_id'] == 'acct-fm'), None),
          list(ACCOUNT_FACT_NAMES))
    check('the pick is NOT facts_pending (own required_vars never name listing facts)',
          [f.id for f in stage._flags if f.reason == 'fill:facts_pending'], [])

    no_magnet_row = dataclasses.replace(magnet_row, row=21)
    people2 = [_person('p-fm2', 'acct-fm2', persona='C-suite', level='L4')]
    stage2 = _ledger('t-magnet2').stage('fill')
    result2 = fill([_account('acct-fm2', people2)], stage2, today=TODAY, rows=[no_magnet_row],
                   max_per_level=1, remaining=dict(REMAINING))   # no magnet_fact_names: default ()
    stage2.balance()
    check('no magnet_fact_names passed -> nothing extra asked for this account',
          [fn for fn in result2.facts_needed if fn['account_id'] == 'acct-fm2'], [])


def test_fill_drops_canary_company() -> None:
    """F22.8: the canary company never arrives at `fill` at all, whatever
    account list it is handed in — not a stop, simply absent, like
    `pick.py`'s pool and candidates."""
    canary_company = _company('acct-canary', 'e2e-canary.naironai.com')
    canary_company['values']['name'] = _val('Nairon E2E Canary')
    canary = dataclasses.replace(
        _account('acct-canary', [_person('p-canary', 'acct-canary', persona='C-suite', level='L4')]),
        company=canary_company)
    real = _account('acct-real', [_person('p-real', 'acct-real', persona='C-suite', level='L4')])
    stage, result = _fill_isolated([canary, real])
    check('only the real account arrives', _buckets(stage), {'p-real': 'pick'})
    check('only the real person is picked', [p.record_id for p in result.picks], ['p-real'])


def test_fill_drops_is_e2e_email() -> None:
    """F22.8: an is_e2e seed email never arrives at `fill`, whatever
    account it is banked under."""
    people = [_person('p-real', 'acct-e', persona='C-suite', level='L4', email='bob@acme.com',
                      verification='Verified', verified_on='2026-10-01'),
              _person('p-e2e', 'acct-e', persona='C-suite', level='L4',
                      email='lukaeric+e2e-d1-l4@naironapp.com', verification='Verified',
                      verified_on='2026-10-01')]
    stage, result = _fill_isolated([_account('acct-e', people)], max_per_level=2)
    check('only the real seed arrives (the e2e seed never does)', _buckets(stage), {'p-real': 'pick'})
    check('only the real seed is picked', [p.record_id for p in result.picks], ['p-real'])


# ----------------------------------------------------------- flag_unqueued


def _build_attio() -> FakeAttio:
    return FakeAttio(*universe())


def test_flag_unqueued_swallows_exceptions() -> None:
    """The fake has no `_request`, so the queue read raises: a note comes
    back, nobody is flagged, the run is never broken."""
    stage = _ledger('t').stage('fill')
    stage.arrive(['p-a-ceo'])

    class Pick:
        record_id = 'p-a-ceo'

    notes, missing = flag_unqueued(_build_attio(), [Pick()], stage)
    check('a note comes back instead of a crash', len(notes) >= 1, True)
    check('no missing ids when the read failed', missing, set())
    check('nobody flagged when the read failed', stage._flags, [])


def test_flag_unqueued_flags_missing() -> None:
    attio = _build_attio()

    def fake_request(method, path, body=None):
        if path == '/lists':
            return {'data': [{'api_slug': 'campaign_queue',
                              'id': {'list_id': 'list-1'}, 'name': 'Campaign queue'}]}
        if path == '/lists/list-1/entries/query':
            return {'data': [{'parent_record_id': 'p-a-ceo'}]}
        raise AssertionError(f'unexpected call {method} {path}')

    attio._request = fake_request  # type: ignore[attr-defined]
    stage = _ledger('t').stage('fill')
    stage.arrive(['p-a-ceo', 'p-a-hol'])

    class Pick:
        def __init__(self, rid):
            self.record_id = rid

    notes, missing = flag_unqueued(attio, [Pick('p-a-ceo'), Pick('p-a-hol')], stage)
    check('no notes on a clean read', notes, [])
    check('missing ids returned', missing, {'p-a-hol'})
    check('only the missing one is flagged',
          {f.id for f in stage._flags if f.reason == 'fill:not_in_queue'}, {'p-a-hol'})


def test_zero_writes() -> None:
    attio = _build_attio()
    ledger = _ledger('t')
    acc_stage, fill_stage = ledger.stage('accounts'), ledger.stage('fill')
    picked, _refill = pick_accounts(attio, 25, today=TODAY, stage=acc_stage, rows=live_rows(),
                                    persona_fn=fake_persona_fn)
    result = fill(picked, fill_stage, today=TODAY, rows=live_rows(), max_per_level=1,
                  remaining=dict(REMAINING), rank_fn=PRIORITY, persona_fn=fake_persona_fn)
    acc_stage.balance()
    fill_stage.balance()
    check('load_universe path picks the same accounts', len(picked), 4)
    check('fill returns a FillResult', isinstance(result, FillResult), True)
    check('the fake recorded zero write calls', attio.write_calls, 0)


# ------------------------------------------------- the WP-C spec universe
#
# The build spec's U3 universe, as written in the WP-C task (2026-10-05):
# accounts A1-A6 against the shared campaign rows R2-R12. Separate from
# `universe()` above so neither pins the other's numbers.


def spec_rows() -> list[CampaignRow]:
    """The shared campaign rows R2-R12 (the U4 fixture tab, in Python)."""
    return [
        _row(2, 'sales', 'leasing-service', 'L4', 50, campaign_id='cid-l4-sales'),
        _row(3, 'sales', 'slow-listing', 'L3', 90, departments=('Leasing', 'Operations'),
             campaign_id='cid-l3-sales'),
        _row(4, 'sales', 'slow-listing', 'L2', 70, campaign_id='cid-l2-sales'),
        _row(5, 'sales', 'follow-up-intro', 'L1', 70, campaign_id='cid-l1-sales'),
        _row(6, 'podcast', 'guest-invite', 'L4', 20, status=STATUS_PLANNING),
        _row(7, 'podcast', 'guest-invite', 'L3', 10, campaign_id='cid-l3-podcast'),
        _row(8, 'mentorship', 'advice', 'L4', 20, campaign_id='cid-l4-mentor'),
        _row(9, 'content', 'leasing-time', 'L4', 10, campaign_id='cid-l4-content'),
        _row(10, 'content', 'leasing-time', 'L2', 30, status=STATUS_PLANNING),
        _row(11, 'content', 'leasing-time', 'L1', 30, campaign_id='cid-l1-content'),
        # Archived with '50' typed in: the sheet reads share None (C5).
        _row(12, 'sales', 'owner-report', 'L4', None, status=STATUS_ARCHIVED,
             campaign_id='3964369'),
    ]


# What `tools.finder.persona.persona_for_title` answers for these exact
# titles (checked against the real module on 2026-10-05), including a blank
# title -> (None, 'no_title'). Pinned so the test never imports WP-A's code.
_SPEC_TITLES = {
    '': (None, 'no_title'),
    'Founder': ('C-suite', 'rule'),
    'COO': ('C-suite', 'rule'),
    'Head of Property Management': (None, 'not_target'),
}


def spec_persona_fn(title: str):
    return _SPEC_TITLES.get(title, (None, 'unknown'))


def spec_universe():
    """A1 bank-rich and searched, A2 never searched with an old bank, A3
    searched and spent, A4 never searched and empty, A5 in sequence, A6 a
    catch-all domain."""
    companies = [
        _company('acct-a1', 'acme-pm.com', found_at='2026-10-01'),
        _company('acct-a2', 'betaprops.com', found_at=None),
        _company('acct-a3', 'gamma.com', found_at='2026-09-15'),
        _company('acct-a4', 'delta.com', found_at=None),
        _company('acct-a5', 'epsilon.com', found_at='2026-09-01'),
        _company('acct-a6', 'zeta.com', found_at='2026-10-01'),
    ]
    companies[5]['values']['catch_all'] = _opt('Yes')
    leasing = dict(role='Leasing')
    people = [
        _person('p-ceo', 'acct-a1', persona='C-suite', title='CEO', level='L4',
                role='Executive / Owner', email='cara@acme-pm.com', verification='Verified',
                verified_on='2026-10-01'),
        _person('p-founder', 'acct-a1', title='Founder', level='L4', role='Executive / Owner'),
        _person('p-dnc', 'acct-a1', persona='C-suite', title='President', level='L4',
                role='Executive / Owner', dnc=True),
        _person('p-hol', 'acct-a1', persona='Head of leasing', title='Director of Leasing',
                level='L3', **leasing),
        _person('p-lm-recent', 'acct-a1', persona='Leasing manager', title='Leasing Manager',
                level='L2', **leasing),
        _person('p-lm-failed', 'acct-a1', persona='Leasing manager', title='Leasing Manager',
                level='L2', checked_at='2026-09-28', **leasing),
        _person('p-lm3', 'acct-a1', persona='Leasing manager', title='Leasing Manager',
                level='L2', **leasing),
        _person('p-agent-replied', 'acct-a1', persona='Leasing agent', title='Leasing Agent',
                level='L1', **leasing),
        _person('p-hpm', 'acct-a1', title='Head of Property Management', level='L3',
                role='Property Management'),

        _person('p2-coo', 'acct-a2', title='COO', level='L4', role='Executive / Owner',
                email='cole@betaprops.com', verification='Verified', verified_on='2026-08-01'),
        _person('p2-hops', 'acct-a2', persona='Head of operations', title='VP of Operations',
                level='L3', role='Operations'),
        _person('p2-maint', 'acct-a2', level='L2', role='Maintenance / Facilities'),
        _person('p2-hol-pm', 'acct-a2', persona='Head of leasing', title='Director of Leasing',
                level='L3', role='Property Management'),
        _person('p2-agent', 'acct-a2', persona='Leasing agent', title='Leasing Consultant',
                level='L1', linkedin='https://www.linkedin.com/in/p2-agent', **leasing),

        _person('p3-ceo', 'acct-a3', persona='C-suite', title='CEO', level='L4',
                role='Executive / Owner', last_contacted_on='2026-09-20'),

        _person('p5-ceo', 'acct-a5', persona='C-suite', title='CEO', level='L4',
                role='Executive / Owner', email='eve@epsilon.com', verification='Verified',
                verified_on='2026-09-25'),

        _person('p6-ceo', 'acct-a6', persona='C-suite', title='CEO', level='L4',
                role='Executive / Owner', email='ceo@zeta.com', verification='Catch-all',
                verified_on='2026-10-01'),
        _person('p6-hol', 'acct-a6', persona='Head of leasing', title='Head of Leasing',
                level='L3', email='hol@zeta.com', verification='Catch-all',
                verified_on='2026-10-01', **leasing),
    ]
    enrollments = [
        _enrollment('enr-lm-recent', 'acct-a1', 'p-lm-recent',
                    'sales/Leasing/L2/Manager/11-250/slow-listing', contacted='2026-09-05'),
        _enrollment('enr-lm3', 'acct-a1', 'p-lm3', 'sales/Leasing/L2/Manager/11-250/slow-listing',
                    contacted='2026-05-01', outcome='Completed - no reply'),
        _enrollment('enr-agent-replied', 'acct-a1', 'p-agent-replied',
                    'sales/Leasing/L1/Agent/11-250/follow-up-intro', contacted='2026-05-20',
                    replied='2026-06-01'),
        _enrollment('enr-a5', 'acct-a5', 'p5-ceo',
                    'sales/Leasing/L4/C-suite/11-250/leasing-service', contacted='2026-10-02'),
    ]
    return companies, people, enrollments


def _spec_run(*, accounts=None, max_per_level: int = 1, remaining=None, rows=None,
              persona_fn=spec_persona_fn, rank_fn=None):
    """pick_accounts + fill over the spec universe (or the listed accounts)."""
    companies, people, enrollments = spec_universe()
    if accounts is not None:
        companies = [c for c in companies if Attio.record_id(c) in accounts]
    rows = rows or spec_rows()
    ledger = _ledger('planner_spec')
    acc_stage, fill_stage = ledger.stage('accounts'), ledger.stage('fill')
    picked, refill = pick_accounts(None, 25, today=TODAY, stage=acc_stage,
                                   universe=_grouped(companies, people, enrollments),
                                   rows=rows, persona_fn=persona_fn)
    result = fill(picked, fill_stage, today=TODAY, rows=rows, max_per_level=max_per_level,
                  remaining=dict(remaining or REMAINING), rank_fn=rank_fn,
                  persona_fn=persona_fn)
    acc_stage.balance()
    fill_stage.balance()
    return acc_stage, fill_stage, picked, refill, result


# Where every person of the spec universe lands (max_per_level 1, REMAINING).
# Why the two that differ from the task text differ is in each comment;
# both follow from C6 arithmetic, and the isolated tests below prove the
# text's intent for each of them.
SPEC_EXPECTED = {
    'p-ceo': 'pick',                              # R2, email on file
    'p-founder': 'fill:level_taken',              # L4 slot is p-ceo's (email on file first)
    'p-dnc': 'fill:person_suppressed',
    'p-hol': 'pick',                              # R3 (90 of 90+10), needs_contact
    'p-lm-recent': 'fill:contacted_recently',
    'p-lm-failed': 'fill:lookup_failed',
    'p-lm3': 'fill:held_planning',                # tried slow-listing: R10 only, Planning
    'p-agent-replied': 'fill:replied',
    'p-hpm': 'fill:no_persona',
    'p2-coo': 'pick',                             # third C-suite in SWRR order -> R8
    'p2-hops': 'pick',                            # R3 only ('Leasing, Operations')
    'p2-maint': 'fill:no_persona',
    'p2-hol-pm': 'fill:no_row',
    'p2-agent': 'pick',                           # R5 (70 of 70+30)
    # Second C-suite in SWRR order (rank ties on email, p-ceo < p6-ceo by
    # id): the C-suite group of 3 has quota R2/R6/R8 = 1/1/1 and R6 is
    # Planning, so somebody is always held; with these ranks it is p6-ceo.
    'p6-ceo': 'fill:held_planning',
    'p6-hol': 'fill:catch_all_cap',               # A6's one catch-all went to p6-ceo
}


def test_spec_universe_every_person_lands_in_its_bucket() -> None:
    acc_stage, stage, picked, refill, result = _spec_run()
    _c, people, _e = spec_universe()
    arrived_people = [Attio.record_id(p) for p in people
                      if p['values']['company'][0]['target_record_id'] in
                      {'acct-a1', 'acct-a2', 'acct-a6'}]
    check('spec: arrived = the people of the picked accounts', sorted(stage._arrived),
          sorted(arrived_people))
    check('spec: every person lands in its one bucket', _buckets(stage), SPEC_EXPECTED)
    check('spec: no id both passed and stopped',
          set(stage._passed) & {s.id for s in stage._stopped}, set())
    detail = {s.id: s.detail for s in stage._stopped}
    check('spec: p-founder detail', detail['p-founder'], 'L4: max 1 per account')
    check('spec: p-dnc detail', detail['p-dnc'], 'do_not_contact')
    check('spec: p-lm-recent detail', detail['p-lm-recent'], '2026-09-05')
    check('spec: p-lm-failed detail', detail['p-lm-failed'], '2026-09-28')
    check('spec: p-lm3 held on row 10', detail['p-lm3'],
          'row 10 content/Leasing/L2/Manager/11-250/leasing-time')
    check('spec: p-hpm detail', detail['p-hpm'], 'title:not_target')
    check('spec: p2-hol-pm detail', detail['p2-hol-pm'],
          'Head of leasing/L3/role_type=Property Management')
    check('spec: p6-ceo held on row 6', detail['p6-ceo'],
          'row 6 podcast/Leasing/L4/C-suite/11-250/guest-invite')
    # A blank title cannot be read by the title rules, so the persona falls
    # back to target_level + role_type (fill.py docstring step 1).
    check('spec: p2-maint (no title) detail is the level+role verdict', detail['p2-maint'],
          'level_role:L2/Maintenance / Facilities')


def test_spec_universe_pick_fields() -> None:
    _a, stage, _picked, _refill, result = _spec_run()
    got = {p.record_id: (p.campaign_row, p.campaign_id, p.use_case, p.needs_contact,
                         p.persona, p.persona_source, p.company_domain) for p in result.picks}
    check('spec: pick fields', got, {
        'p-ceo': (2, 'cid-l4-sales', 'leasing-service', False, 'C-suite', 'record',
                  'acme-pm.com'),
        'p-hol': (3, 'cid-l3-sales', 'slow-listing', True, 'Head of leasing', 'record',
                  'acme-pm.com'),
        'p2-coo': (8, 'cid-l4-mentor', 'advice', True, 'C-suite', 'title', 'betaprops.com'),
        'p2-hops': (3, 'cid-l3-sales', 'slow-listing', True, 'Head of operations', 'record',
                    'betaprops.com'),
        'p2-agent': (5, 'cid-l1-sales', 'follow-up-intro', True, 'Leasing agent', 'record',
                     'betaprops.com'),
    })
    check('spec: reverify = the stale Verified pick', [r['record_id'] for r in result.reverify],
          ['p2-coo'])
    check('spec: p2-coo keeps its on-file email', next(
        p.email for p in result.picks if p.record_id == 'p2-coo'), 'cole@betaprops.com')
    flags: dict[str, set[str]] = {}
    for f in stage._flags:
        flags.setdefault(f.reason, set()).add(f.id)
    check('spec: persona_from_title', flags.get('fill:persona_from_title'),
          {'p-founder', 'p2-coo'})
    check('spec: no persona_from_level in the main run', flags.get('fill:persona_from_level'),
          None)
    check('spec: needs_contact flags', flags.get('fill:needs_contact'),
          {'p-hol', 'p2-coo', 'p2-hops', 'p2-agent'})
    check('spec: no catch_all_used (p6-ceo is held, not picked)',
          flags.get('fill:catch_all_used'), None)
    check('spec: persona_counts over every arrived person', result.persona_counts,
          {'record': 12, 'title': 2, 'level_role': 0, 'none': 2})
    groups = {(g['persona'], tuple(g['row_ids'])):
              [(r['row'], r['quota'], r['assigned']) for r in g['rows']]
              for g in result.allocation['groups']}
    check('spec: allocation groups (quota, assigned per row)', groups, {
        ('C-suite', (2, 6, 8, 9)): [(2, 1, 1), (6, 1, 1), (8, 1, 1), (9, 0, 0)],
        ('Head of leasing', (3, 7)): [(3, 1, 1), (7, 0, 0)],
        ('Head of operations', (3,)): [(3, 1, 1)],
        ('Leasing manager', (10,)): [(10, 1, 1)],
        ('Leasing agent', (5, 11)): [(5, 1, 1), (11, 0, 0)],
    })


def test_spec_universe_accounts_and_refill() -> None:
    acc_stage, _s, picked, refill, _r = _spec_run()
    check('spec: picked order (bank first by levels, then never searched)',
          [p.record_id for p in picked], ['acct-a2', 'acct-a1', 'acct-a6', 'acct-a4'])
    stopped = {s.id: (s.reason, s.detail) for s in acc_stage._stopped}
    check('spec: A3 Exhausted, A5 In sequence', stopped, {
        'acct-a3': ('accounts:not_available', 'Exhausted'),
        'acct-a5': ('accounts:not_available', 'In sequence')})
    check('spec: refill_accounts = A2 and A4', [r['record_id'] for r in refill],
          ['acct-a2', 'acct-a4'])
    check('spec: refill flags', sorted((f.id, f.detail) for f in acc_stage._flags
                                       if f.reason == 'accounts:refill_needed'),
          [('acct-a2', 'never searched (people_found_at empty)'),
           ('acct-a4', 'never searched (people_found_at empty)')])
    by_id = {p.record_id: p for p in picked}
    check('spec: A4 is Available with zero people', (by_id['acct-a4'].view.state,
                                                     by_id['acct-a4'].bank_candidates),
          ('Available', 0))
    check('spec: A2 bank (no persona for p2-maint)',
          (by_id['acct-a2'].bank_candidates, by_id['acct-a2'].levels_with_candidates),
          (4, ('L1', 'L3', 'L4')))


def test_spec_a6_alone_catch_all() -> None:
    """A6 on its own: its C-suite is the only one, so R2 takes it and the
    on-file catch-all is used; the Head of leasing hits the one-per-account
    catch-all cap."""
    _a, stage, _p, _r, result = _spec_run(accounts={'acct-a6'})
    check('A6 alone: buckets', _buckets(stage),
          {'p6-ceo': 'pick', 'p6-hol': 'fill:catch_all_cap'})
    check('A6 alone: catch_all_used on p6-ceo',
          [f.id for f in stage._flags if f.reason == 'fill:catch_all_used'], ['p6-ceo'])
    check('A6 alone: p6-ceo on R2 with its on-file address',
          [(p.campaign_row, p.email, p.needs_contact) for p in result.picks],
          [(2, 'ceo@zeta.com', False)])


def test_spec_a2_alone_persona_fn_none() -> None:
    """A2 with no title rules (WP-A's module missing): p2-coo derives
    C-suite from level + role and is A2's only C-suite, so R2 takes it."""
    _a, stage, _p, refill, result = _spec_run(accounts={'acct-a2'}, persona_fn=None)
    check('A2 alone, no rules: buckets', _buckets(stage), {
        'p2-coo': 'pick', 'p2-hops': 'pick', 'p2-maint': 'fill:no_persona',
        'p2-hol-pm': 'fill:no_row', 'p2-agent': 'pick'})
    check('A2 alone: persona_from_level on p2-coo',
          [f.id for f in stage._flags if f.reason == 'fill:persona_from_level'], ['p2-coo'])
    check('A2 alone: p2-maint detail', [s.detail for s in stage._stopped if s.id == 'p2-maint'],
          ['level_role:L2/Maintenance / Facilities'])
    by_id = {p.record_id: p for p in result.picks}
    check('A2 alone: rows and needs_contact',
          {rid: (p.campaign_row, p.needs_contact) for rid, p in by_id.items()},
          {'p2-coo': (2, True), 'p2-hops': (3, True), 'p2-agent': (5, True)})
    check('A2 alone: reverify lists p2-coo', [r['record_id'] for r in result.reverify], ['p2-coo'])
    check('A2 alone: refill lists A2', [r['record_id'] for r in refill], ['acct-a2'])
    check('A2 alone: persona_counts', result.persona_counts,
          {'record': 3, 'title': 0, 'level_role': 1, 'none': 1})


def test_spec_blank_title_falls_back_to_level_role() -> None:
    """A blank job title with the title rules present: the rules answer
    'no_title' (they had nothing to read), so the persona comes from
    target_level + role_type, exactly as with no rules at all."""
    blank_l4 = _person('p-blank', 'a', level='L4', role='Executive / Owner')
    check('blank title, rules present -> level_role',
          resolve_persona(blank_l4, spec_persona_fn), ('C-suite', 'level_role', ''))
    check('blank title, no rules -> level_role',
          resolve_persona(blank_l4, None), ('C-suite', 'level_role', ''))


def test_unknown_title_falls_back_to_level_role() -> None:
    """Reach leak 2026-10-09: a title the rules cannot place ('unknown')
    falls to target_level + role_type like a blank one, so an
    'Associate Director, Leasing' at L3 Leasing is a Head of leasing, not
    `fill:no_persona title:unknown`. A title the rules read and reject
    ('not_target') still stays rejected."""
    assoc = _person('p-assoc', 'a', title='Associate Director, Leasing', level='L3', role='Leasing')
    check('unknown title, L3 Leasing -> level_role',
          resolve_persona(assoc, spec_persona_fn), ('Head of leasing', 'level_role', ''))
    coord = _person('p-coord', 'a', title='Leasing Coordinator', level='L1', role='Leasing')
    check('unknown title, L1 Leasing -> level_role',
          resolve_persona(coord, spec_persona_fn), ('Leasing agent', 'level_role', ''))
    bare = _person('p-bare', 'a', title='Associate Director, Leasing')
    check('unknown title, no level or role -> still no persona',
          resolve_persona(bare, spec_persona_fn), (None, 'none', 'level_role:None/None'))
    rejected = _person('p-hopm', 'a', title='Head of Property Management', level='L3', role='Leasing')
    check('a not_target title stays rejected whatever the level',
          resolve_persona(rejected, spec_persona_fn), (None, 'none', 'title:not_target'))


def test_spec_max_per_level_two_at_a1() -> None:
    """Rules value 2: p-ceo and p-founder both get an L4 slot at A1. The
    two-person C-suite group splits R2 / R6 by quota, so p-founder is held
    on the Planning row; with R6 Live both are picks."""
    _a, stage, _p, _r, result = _spec_run(accounts={'acct-a1'}, max_per_level=2)
    buckets = _buckets(stage)
    check('max 2: p-ceo pick, p-founder held (not level_taken)',
          (buckets['p-ceo'], buckets['p-founder']), ('pick', 'fill:held_planning'))
    live6 = [dataclasses.replace(r, status=STATUS_LIVE, campaign_id='cid-l4-podcast')
             if r.row == 6 else r for r in spec_rows()]
    _a, stage, _p, _r, result = _spec_run(accounts={'acct-a1'}, max_per_level=2, rows=live6)
    check('max 2, R6 Live: both C-suite are picks',
          sorted((p.record_id, p.campaign_row) for p in result.picks if p.level == 'L4'),
          [('p-ceo', 2), ('p-founder', 6)])


def test_spec_email_on_file_breaks_the_tie() -> None:
    """OPEN ISSUE 4's default order: same title rank, the person with an
    email already on file wins the level slot even when the other one's
    record id sorts first."""
    people = [_person('p-aaa', 'acct-t', persona='C-suite', title='CEO', level='L4'),
              _person('p-zzz', 'acct-t', persona='C-suite', title='CEO', level='L4',
                      email='z@t.example.com', verification='Verified',
                      verified_on='2026-10-01')]
    stage, result = _fill_isolated([_account('acct-t', people)], rows=spec_rows())
    check('email on file beats record id', _buckets(stage),
          {'p-zzz': 'pick', 'p-aaa': 'fill:level_taken'})


def test_spec_in_sequence_direct() -> None:
    p = _person('p-live', 'a', persona='Head of leasing', level='L3', role='Leasing')
    s = screen_person(p, [], {'p-live'}, today=TODAY, persona_fn=spec_persona_fn)
    check('a person in view.active_person_ids', (s.stop, s.persona, s.level),
          ('fill:in_sequence', 'Head of leasing', 'L3'))


def test_spec_five_people_account_cap() -> None:
    """max_per_level 2 and five pickable people across L4-L1 at one account:
    the first four by level take the account's ACCOUNT_CAP (4) slots and
    the fifth stops `fill:account_cap`."""
    people = [
        _person('p-f1', 'acct-f', persona='C-suite', title='CEO', level='L4'),
        _person('p-f2', 'acct-f', persona='C-suite', title='COO', level='L4'),
        _person('p-f3', 'acct-f', persona='Head of leasing', level='L3', role='Leasing'),
        _person('p-f4', 'acct-f', persona='Leasing manager', level='L2', role='Leasing'),
        _person('p-f5', 'acct-f', persona='Leasing agent', level='L1', role='Leasing'),
    ]
    stage, _r = _fill_isolated([_account('acct-f', people)], rows=spec_rows(), max_per_level=2)
    buckets = _buckets(stage)
    check('the fifth person stops account_cap', buckets['p-f5'], 'fill:account_cap')
    check('the first four are past the per-account caps',
          {buckets[r] for r in ('p-f1', 'p-f2', 'p-f3', 'p-f4')} <= {'pick', 'fill:held_planning'},
          True)


def test_spec_l1_shares_blank() -> None:
    rows = [dataclasses.replace(r, share=None, share_raw='') if r.target_level == 'L1' else r
            for r in spec_rows()]
    _a, stage, _p, _r, _res = _spec_run(rows=rows)
    stops = {s.id: (s.reason, s.detail) for s in stage._stopped}
    check('L1 shares blank: the leasing agent stops no_share', stops.get('p2-agent'),
          ('fill:no_share', 'rows 5,11'))


def test_spec_remaining_one() -> None:
    """remaining Email 1: exactly one pick; every other Live assignment is
    trimmed `fill:over_daily_total`. The cut is proportional to the rows'
    assigned counts (design key 4), so the kept pick is the best-ranked
    person on the row with the most people (R3: p-hol, p2-hops)."""
    _a, stage, _p, _r, result = _spec_run(remaining={'Email': 1, 'LinkedIn': 30})
    check('one pick', [p.record_id for p in result.picks], ['p-hol'])
    trimmed = sorted(s.id for s in stage._stopped if s.reason == 'fill:over_daily_total')
    check('every other Live assignment trimmed', trimmed,
          ['p-ceo', 'p2-agent', 'p2-coo', 'p2-hops'])
    check('trim detail', {s.detail for s in stage._stopped
                          if s.reason == 'fill:over_daily_total'}, {'Email: remaining 1'})
    held = sorted(s.id for s in stage._stopped if s.reason == 'fill:held_planning')
    check('held people are never trimmed', held, ['p-lm3', 'p6-ceo'])


def test_spec_persona_counts_a1_a2() -> None:
    _a, _s, _p, _r, result = _spec_run(accounts={'acct-a1', 'acct-a2'})
    check('persona_counts over A1+A2', result.persona_counts,
          {'record': 10, 'title': 2, 'level_role': 0, 'none': 2})


def test_first_name_whole_name_in_first() -> None:
    """Bug sweep 2026-10-09 #19: "Jim Miller" stored in first_name greets "Jim"."""
    def rec(first, last):
        return {'values': {'name': [{'first_name': first, 'last_name': last}]}}
    for got, want in ((fill_mod.first_name(rec('Jim Miller', '')), 'Jim'),
                      (fill_mod.first_name(rec('Mary Ann', 'Lee')), 'Mary Ann'),
                      (fill_mod.first_name(rec('Jo', 'Xu')), 'Jo')):
        if got != want:
            FAILURES.append(f"first_name: {got!r} != {want!r}")


def test_first_name_leading_initial() -> None:
    """Test batch 2026-10-10: "C David Barton" was greeted "Hi C,". A leading
    initial uses the next real word; a lone initial gives '' (never named)."""
    def rec(first, last, full=None):
        entry = {'first_name': first, 'last_name': last}
        if full is not None:
            entry['full_name'] = full
        return {'values': {'name': [entry]}}
    for got, want in ((fill_mod.first_name(rec('C', 'Barton', 'C David Barton')), 'David'),
                      (fill_mod.first_name(rec('P David', 'Bramble', 'P David Bramble')), 'David'),
                      (fill_mod.first_name(rec('P.', 'Bramble', 'P. David Bramble')), 'David'),
                      (fill_mod.first_name(rec('J', '', 'J')), ''),
                      (fill_mod.first_name(rec('J', 'Smith', 'J Smith')), ''),
                      (fill_mod.first_name(rec('Dana', 'Whitfield', 'Dana Whitfield')), 'Dana')):
        if got != want:
            FAILURES.append(f"first_name (initial): {got!r} != {want!r}")


TESTS = [
    test_pick_accounts_nobody_found_is_skipped,
    test_spec_universe_every_person_lands_in_its_bucket,
    test_spec_universe_pick_fields,
    test_spec_universe_accounts_and_refill,
    test_spec_a6_alone_catch_all,
    test_spec_a2_alone_persona_fn_none,
    test_spec_blank_title_falls_back_to_level_role,
    test_unknown_title_falls_back_to_level_role,
    test_spec_max_per_level_two_at_a1,
    test_spec_email_on_file_breaks_the_tie,
    test_spec_in_sequence_direct,
    test_spec_five_people_account_cap,
    test_spec_l1_shares_blank,
    test_spec_remaining_one,
    test_spec_persona_counts_a1_a2,
    test_fill_every_person_lands_in_its_bucket,
    test_fill_pick_fields,
    test_fill_flags,
    test_pick_accounts_ranks_bank_then_never_searched,
    test_refill_lists_only_never_searched,
    test_pick_accounts_routable_row_counts_planning_not_archived,
    test_pick_accounts_over_batch,
    test_pick_accounts_size_split_12_13,
    test_pick_accounts_short_band_fills_from_other,
    test_size_rule_10,
    test_size_rule_10_reaches_allocate_and_route,
    test_pick_cohort_has_no_size_split,
    test_read_cohort_parses_first_column_in_file_order,
    test_pick_cohort_arrives_only_the_cohort_ids,
    test_pick_cohort_never_reorders,
    test_benched_emailable,
    test_fill_in_sequence_and_account_cap,
    test_fill_no_share,
    test_fill_over_daily_total,
    test_fill_max_per_level_two,
    test_fill_catch_all_flag_and_persona_fn_none,
    test_resolve_persona_branches,
    test_title_rank,
    test_contact_history_helpers,
    test_needs_contact_matches_preflight_stale_gate,
    test_screen_person_precedence_and_bank_candidates,
    test_title_rank_uses_the_finder_regexes,
    test_load_persona_fn_never_raises,
    test_tried_use_cases,
    test_tried_use_cases_ignores_never_sent,
    test_tried_use_cases_completed_still_counts,
    test_tried_use_cases_mixed_history_keeps_only_the_real_one,
    test_tried_magnets,
    test_tried_magnets_ignores_never_sent,
    test_tried_magnets_blank_or_missing_id_never_counts,
    test_fill_pick_carries_tried_magnets,
    test_fill_threads_magnet_fact_names_into_allocate,
    test_fill_drops_canary_company,
    test_fill_drops_is_e2e_email,
    test_flag_unqueued_swallows_exceptions,
    test_flag_unqueued_flags_missing,
    test_zero_writes,
    test_first_name_whole_name_in_first,
    test_first_name_leading_initial,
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
