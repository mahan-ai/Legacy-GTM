"""
Tests for email and LinkedIn in parallel (Luka, 2026-10-08): the daily
split by channel totals, the L4/L3-only guard, the presence gate, a failed
email lookup that no longer blocks LinkedIn, the exclusivity rules, and the
artifacts dispatch and the batch workflow read (routing.json's channel
maps, contact.json, research.json, presence-needed). Stdlib only, zero
network:

    python3 -m tools.planner.test_channels
"""
from __future__ import annotations

import copy
import dataclasses
import json
import os
import sys
import tempfile
from datetime import date, datetime, timezone

from tools.ingest.account_state import account_view
from tools.ingest.attio import Attio
from tools.ingest.ledger import Ledger, LedgerError

from . import __main__ as cli
from . import accounts as accounts_mod
from . import allocate, facts as facts_mod, reasons, research, route, run, sheet
from .fill import fill
from .models import (
    LINKEDIN, LINKEDIN_ACCOUNT_CAP, PRESENCE_FACT, STATUS_ARCHIVED, STATUS_LIVE, STATUS_PLANNING,
    AccountPick, Fact, PersonPick,
)
from .test_accounts_fill import (
    PRIORITY, TODAY, _account, _company, _enrollment, _grouped, _person, _row, fake_persona_fn,
    live_rows,
)

FAILURES: list[str] = []
NOW = datetime(2026, 10, 5, 12, tzinfo=timezone.utc)
URL = 'https://www.linkedin.com/in/'
_ALLOC = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'fixtures', 'allocation_oct_2026')


def check(label: str, got, want) -> None:
    if got != want:
        FAILURES.append(f"{label}\n     got  {got!r}\n     want {want!r}")


# ------------------------------------------------------------ builders


def _li_row(row: int, level: str, share=100, *, status=STATUS_LIVE,
            departments=('Leasing', 'Operations')):
    base = _row(row, 'podcast', 'guest-invite', level, share, status=status,
                departments=departments, campaign_id=f'li-{row}')
    return dataclasses.replace(base, channel=LINKEDIN, name=f'li/{base.name}',
                               required_vars=('firstName', 'outreach_hook'))


def li_rows() -> list:
    """The two LinkedIn rows the go-live plan recommends: podcast, L4 and L3."""
    return [_li_row(20, 'L4'), _li_row(21, 'L3')]


def _presence(**verdicts) -> facts_mod.FactsIndex:
    """A FactsIndex holding `linkedin_presence` = verdict per record id."""
    exp = datetime(2026, 11, 1, tzinfo=timezone.utc)
    return facts_mod.FactsIndex(person={
        rid: {PRESENCE_FACT: Fact(value=v, expires_at='2026-11-01', expires=exp,
                                  found_at='2026-10-05')}
        for rid, v in verdicts.items()})


def _fill(accounts, *, rows, remaining, facts=None, max_per_level=1):
    stage = Ledger('t', reasons.REASONS, reasons.FLAGS).stage('fill')
    result = fill(accounts, stage, today=TODAY, rows=rows, max_per_level=max_per_level,
                  remaining=dict(remaining), rank_fn=PRIORITY, persona_fn=fake_persona_fn,
                  facts=facts)
    stage.balance()
    return stage, result


def _where(stage, result) -> dict:
    """{record id: 'Email:<row>' / 'LinkedIn:<row>' / stop reason}."""
    out = {s.id: s.reason for s in stage._stopped}
    out.update({p.record_id: f'{p.channel}:{p.campaign_row}' for p in result.picks})
    return out


def _ceo(rid, acct, *, title='CEO', linkedin=True, email=None, checked_at=None):
    return _person(rid, acct, persona='C-suite', title=title, level='L4', role='Executive / Owner',
                   linkedin=f'{URL}{rid}' if linkedin else None, email=email,
                   verification='Verified' if email else None,
                   verified_on='2026-10-01' if email else None, checked_at=checked_at)


def _head(rid, acct, *, persona='Head of leasing', role='Leasing', linkedin=True):
    return _person(rid, acct, persona=persona, title='Director', level='L3', role=role,
                   linkedin=f'{URL}{rid}' if linkedin else None)


def _three_accounts():
    return [
        _account('acct-1', [_ceo('a1-ceo', 'acct-1', email='a@acme.com'),
                            _ceo('a1-ceo2', 'acct-1', title='President', linkedin=False,
                                 email='b@acme.com'),
                            _head('a1-hol', 'acct-1'),
                            _person('a1-lm', 'acct-1', persona='Leasing manager', level='L2',
                                    role='Leasing', linkedin=f'{URL}a1-lm')]),
        _account('acct-2', [_ceo('a2-ceo', 'acct-2'), _head('a2-hol', 'acct-2')]),
        _account('acct-3', [_ceo('a3-ceo', 'acct-3')]),
    ]


_STRONG_ALL = dict.fromkeys(('a1-ceo', 'a1-hol', 'a1-lm', 'a2-ceo', 'a2-hol', 'a3-ceo'), 'strong')


# --------------------------------------------------- 6: the channel split


def test_linkedin_takes_its_total_first_then_email() -> None:
    stage, result = _fill(_three_accounts(), rows=live_rows() + li_rows(),
                          remaining={'Email': 440, LINKEDIN: 3}, facts=_presence(**_STRONG_ALL))
    check('LinkedIn takes its 3 in batch order (L4 then L3 per account), email the rest',
          _where(stage, result), {
              'a1-ceo': 'LinkedIn:20', 'a1-hol': 'LinkedIn:21', 'a2-ceo': 'LinkedIn:20',
              'a2-hol': 'Email:3', 'a3-ceo': 'Email:2', 'a1-lm': 'Email:4',
              'a1-ceo2': 'fill:level_taken'})
    picks = {p.record_id: p for p in result.picks}
    check('a LinkedIn pick never needs an email lookup',
          [picks[r].needs_contact for r in ('a1-ceo', 'a1-hol', 'a2-ceo')], [False, False, False])
    check('a LinkedIn pick carries its presence verdict',
          {k: picks['a1-ceo'].to_dict()[k] for k in (PRESENCE_FACT, 'linkedin_presence_expires')},
          {PRESENCE_FACT: 'strong', 'linkedin_presence_expires': '2026-11-01'})
    check('an email pick carries none', PRESENCE_FACT in picks['a3-ceo'].to_dict(), False)
    check('reverify never lists a LinkedIn pick',
          [r['record_id'] for r in result.reverify if r['record_id'] in ('a1-ceo',)], [])
    groups = {(g['persona'], tuple(g['row_ids'])) for g in result.allocation['groups']}
    check('Share % splits each channel over its own rows',
          {('C-suite', (20,)), ('C-suite', (2, 6, 8, 9)), ('Head of leasing', (21,)),
           ('Head of leasing', (3, 7)), ('Leasing manager', (4, 10))} <= groups, True)
    split = result.allocation['channel_split']
    check('channel split report', {k: split[k] for k in
                                    ('linkedin_remaining', 'capable', 'chosen', 'picks')},
          {'linkedin_remaining': 3, 'capable': 5, 'chosen': {'Email': 3, 'LinkedIn': 3},
           'picks': {'Email': 3, 'LinkedIn': 3}})


def test_share_within_linkedin() -> None:
    """Two Live LinkedIn L4 rows at 50/50: the LinkedIn C-suite people split
    between them, the email split untouched."""
    rows = live_rows() + [_li_row(20, 'L4', 50),
                          dataclasses.replace(_li_row(22, 'L4', 50), use_case='advice',
                                              approach='mentorship')]
    accounts = [_account(f'acct-{i}', [_ceo(f's{i}', f'acct-{i}')]) for i in range(4)]
    stage, result = _fill(accounts, rows=rows, remaining={'Email': 440, LINKEDIN: 4},
                          facts=_presence(**{f's{i}': 'strong' for i in range(4)}))
    check('4 LinkedIn C-suite picks split 2 / 2', sorted(p.campaign_row for p in result.picks),
          [20, 20, 22, 22])


def test_linkedin_total_zero_is_the_email_plan() -> None:
    """Item 6's regression: LinkedIn rows on the tab but a LinkedIn total of
    0 gives exactly the plan the email rows alone give, and so does a
    LinkedIn total with no presence verdicts yet."""
    base_stage, base = _fill(_three_accounts(), rows=live_rows(),
                             remaining={'Email': 440, LINKEDIN: 0})
    want_picks = [p.to_dict() for p in base.picks]
    want_stops = [(s.id, s.reason, s.detail) for s in base_stage._stopped]
    for label, remaining, facts in (('LinkedIn total 0', {'Email': 440, LINKEDIN: 0},
                                     _presence(**_STRONG_ALL)),
                                    ('no verdicts yet', {'Email': 440, LINKEDIN: 3}, None)):
        stage, result = _fill(_three_accounts(), rows=live_rows() + li_rows(),
                              remaining=remaining, facts=facts)
        got = [p.to_dict() for p in result.picks]
        if facts is not None:   # the facts walk adds l3_first_name to vars
            for d in got:
                d['vars'] = {}
            for d in want_picks:
                d['vars'] = {}
        check(f'{label}: identical picks', got, want_picks)
        check(f'{label}: identical stops', [(s.id, s.reason, s.detail) for s in stage._stopped],
              want_stops)
    stage, result = _fill(_three_accounts(), rows=live_rows() + li_rows(),
                          remaining={'Email': 440, LINKEDIN: 3})
    check('no verdicts: the LinkedIn-capable are listed for the presence read, in order',
          [e['record_id'] for e in result.presence_needed],
          ['a1-ceo', 'a1-hol', 'a2-ceo', 'a2-hol', 'a3-ceo'])
    check('presence-needed entry', {k: result.presence_needed[0][k] for k in
                                    ('account_id', 'linkedin', 'level', 'company_domain')},
          {'account_id': 'acct-1', 'linkedin': f'{URL}a1-ceo', 'level': 'L4',
           'company_domain': 'acct-1.example.com'})
    check('each listed person is flagged', sorted(f.id for f in stage._flags
                                                 if f.reason == 'fill:presence_needed'),
          ['a1-ceo', 'a1-hol', 'a2-ceo', 'a2-hol', 'a3-ceo'])


# ------------------------------------------------------ 7: the L4/L3 guard


def test_linkedin_never_takes_l2_or_l1() -> None:
    typo = _li_row(22, 'L2')                      # a tab typo: a LinkedIn row for L2
    lm = [_person('c-lm', 'acct-c', persona='Leasing manager', level='L2', role='Leasing',
                  linkedin=f'{URL}c-lm')]
    no_email_l2 = [r for r in live_rows() if r.row not in (4, 10)]
    stage, result = _fill([_account('acct-c', lm)], rows=no_email_l2 + [typo],
                          remaining={'Email': 440, LINKEDIN: 5}, facts=_presence(**{'c-lm': 'strong'}))
    check('an L2 whose only row is a LinkedIn row stops fill:linkedin_level',
          [(s.id, s.reason, s.detail) for s in stage._stopped],
          [('c-lm', 'fill:linkedin_level', 'L2: LinkedIn row(s) 22 take L4/L3 only')])
    stage, result = _fill([_account('acct-c', lm)], rows=live_rows() + [typo],
                          remaining={'Email': 440, LINKEDIN: 5}, facts=_presence(**{'c-lm': 'strong'}))
    check('with an email row it goes to email, never LinkedIn', _where(stage, result),
          {'c-lm': 'Email:4'})
    check('the plan report lists the row', allocate.linkedin_rows_below_l3(li_rows() + [typo]),
          [{'row': 22, 'name': typo.name, 'status': 'Live', 'reason': 'fill:linkedin_level',
            'detail': 'target_level L2: LinkedIn takes L4/L3 only'}])
    cand = allocate.Candidate(record_id='x', account_id='a', persona='Leasing agent', level='L1',
                              role_type='Leasing', rank_key=(0,), has_linkedin=True)
    check('row_matches refuses L1 on a LinkedIn row listing L1',
          allocate.row_matches(cand, dataclasses.replace(_li_row(23, 'L1'))), False)


def _pick(rid, level, channel, row=None) -> PersonPick:
    return PersonPick(
        record_id=rid, account_id='acct', name=rid, email='', verification='',
        verified_on=None, slice='', function='Leasing', level=level, persona='x',
        employee_range='11-50', sub_niches=('Third-party PM',), lane='podcast',
        tried_use_cases=frozenset(), person={}, company={}, channel=channel, campaign_row=row)


def test_route_blocks_linkedin_below_l3() -> None:
    rows = li_rows() + [_li_row(22, 'L2')]
    picks = [_pick('r-l4', 'L4', LINKEDIN, 20), _pick('r-l2-row', 'L2', LINKEDIN, 22),
             _pick('r-l1-free', 'L1', LINKEDIN)]
    stage = Ledger('t', reasons.REASONS, reasons.FLAGS).stage('route')
    routed, _t = route.route_picks(picks, rows, stage)
    stage.balance()
    check('route: L4 routes, the L2 assigned and the L1 field-path picks stop',
          ([r.pick.record_id for r in routed], sorted((s.id, s.reason) for s in stage._stopped)),
          (['r-l4'], [('r-l1-free', 'route:linkedin_level'),
                      ('r-l2-row', 'route:linkedin_level')]))


def test_fallback_never_changes_channel() -> None:
    head = dataclasses.replace(_li_row(20, 'L4'), fallback=live_rows()[0].name)
    chain, bad = allocate.resolve_chain(head, [head] + live_rows())
    check('a LinkedIn head falling back to an email row ends its chain',
          ([r.row for r in chain], bad and bad['detail']), ([20], 'row 2 is Email, not LinkedIn'))


# ------------------------------------------------------- 9: the presence gate


def test_presence_gate() -> None:
    accounts = [_account(f'acct-d{i}', [_ceo(f'd{i}', f'acct-d{i}')]) for i in range(1, 5)]
    tmp = tempfile.mkdtemp()
    path = os.path.join(tmp, 'presence-facts.json')
    with open(path, 'w') as f:
        json.dump({'facts': [
            {'scope': 'person', 'record_id': 'd2', 'name': PRESENCE_FACT, 'value': 'weak',
             'found_at': '2026-10-01', 'expires_at': '2026-10-31'},
            {'scope': 'person', 'record_id': 'd3', 'name': PRESENCE_FACT, 'value': 'left',
             'found_at': '2026-10-01', 'expires_at': '2026-10-31'},
            {'scope': 'person', 'record_id': 'd4', 'name': PRESENCE_FACT, 'value': 'strong',
             'found_at': '2026-09-01', 'expires_at': '2026-10-01'}]}, f)
    index = facts_mod.load([path], facts_mod.as_of(TODAY, NOW))
    one_l4_email_row = [r for r in live_rows() if r.row not in (6, 8, 9)]
    stage, result = _fill(accounts, rows=one_l4_email_row + li_rows(),
                          remaining={'Email': 440, LINKEDIN: 1}, facts=index)
    check('none -> email + listed; weak -> email; left -> stopped; expired strong = none',
          _where(stage, result),
          {'d1': 'Email:2', 'd2': 'Email:2', 'd3': 'fill:left_company', 'd4': 'Email:2'})
    check('left detail', next(s.detail for s in stage._stopped if s.id == 'd3'),
          'linkedin_presence=left: current job is at another company')
    check('presence-needed: no verdict and expired only',
          [e['record_id'] for e in result.presence_needed], ['d1', 'd4'])
    check('presence counts', result.allocation['channel_split']['presence'],
          {'strong': 0, 'weak': 1, 'left': 1, 'none': 2})

    many = [_account(f'acct-m{i}', [_ceo(f'm{i}', f'acct-m{i}')]) for i in range(6)]
    _s, result = _fill(many, rows=live_rows() + li_rows(), remaining={'Email': 440, LINKEDIN: 1},
                       facts=_presence(m0='strong'))
    check('presence-needed is capped at 3 x the LinkedIn remaining, less strong in hand',
          [e['record_id'] for e in result.presence_needed], ['m1', 'm2'])

    hops = [_head('d-hops', 'acct-h', persona='Head of operations', role='Operations')]
    leasing_only = [dataclasses.replace(r, departments=('Leasing',)) if r.row in (3, 7) else r
                    for r in live_rows()]
    stage, _r = _fill([_account('acct-h', hops)], rows=leasing_only + li_rows(),
                      remaining={'Email': 440, LINKEDIN: 1})
    check('only a LinkedIn row fits and no verdict yet: fill:linkedin_presence',
          [(s.id, s.reason) for s in stage._stopped], [('d-hops', 'fill:linkedin_presence')])
    stage, _r = _fill([_account('acct-h', hops)], rows=leasing_only + li_rows(),
                      remaining={'Email': 440, LINKEDIN: 0})
    check('... and with the LinkedIn total at 0: fill:over_daily_total',
          [(s.id, s.reason) for s in stage._stopped], [('d-hops', 'fill:over_daily_total')])


# ------------------------------------- 8: a failed lookup closes email only


def test_lookup_failed_still_goes_to_linkedin() -> None:
    def accts(lead=False):
        e = [_ceo('e-ceo', 'acct-e', email=None, checked_at='2026-09-28'),
             _ceo('e-ceo2', 'acct-e', title='President', linkedin=False, email='x@e.com')]
        out = [_account('acct-e', e)]
        return ([_account('acct-e0', [_ceo('e0-ceo', 'acct-e0')])] + out) if lead else out
    strong = _presence(**{'e-ceo': 'strong', 'e0-ceo': 'strong'})
    stage, result = _fill(accts(), rows=live_rows() + li_rows(),
                          remaining={'Email': 440, LINKEDIN: 1}, facts=strong)
    check('LinkedIn open: the failed-lookup L4 goes to LinkedIn, the next-best is level_taken',
          _where(stage, result), {'e-ceo': 'LinkedIn:20', 'e-ceo2': 'fill:level_taken'})
    stage, result = _fill(accts(), rows=live_rows() + li_rows(),
                          remaining={'Email': 440, LINKEDIN: 0}, facts=strong)
    check('LinkedIn total 0: lookup_failed as before, the next-best takes the slot',
          _where(stage, result), {'e-ceo': 'fill:lookup_failed', 'e-ceo2': 'Email:2'})
    check('... with the same detail as before',
          next(s.detail for s in stage._stopped if s.id == 'e-ceo'), '2026-09-28')
    stage, result = _fill(accts(lead=True), rows=live_rows() + li_rows(),
                          remaining={'Email': 440, LINKEDIN: 1}, facts=strong)
    check('LinkedIn used by an earlier account: lookup_failed, next-best to email',
          _where(stage, result), {'e0-ceo': 'LinkedIn:20', 'e-ceo': 'fill:lookup_failed',
                                  'e-ceo2': 'Email:2'})
    stage, result = _fill(accts(), rows=live_rows() + li_rows(),
                          remaining={'Email': 440, LINKEDIN: 1})
    check('no verdict yet: lookup_failed, but listed for the presence read',
          (_where(stage, result)['e-ceo'], [e['record_id'] for e in result.presence_needed]),
          ('fill:lookup_failed', ['e-ceo']))
    check('lookup_failed people counted in the split',
          _fill(accts(), rows=live_rows() + li_rows(), remaining={'Email': 440, LINKEDIN: 1},
                facts=strong)[1].allocation['channel_split']['lookup_failed_capable'], 1)


# ------------------------- a failed lookup is account supply for LinkedIn


def _lookup_failed_universe():
    """Three searched accounts whose only person had an email lookup fail on
    2026-09-28 (inside 30 days of TODAY): an L4 with a LinkedIn URL, an L2
    with one, an L4 without one."""
    companies = [_company('acct-li', 'li.example.com'), _company('acct-l2', 'l2.example.com'),
                 _company('acct-nourl', 'nourl.example.com')]
    people = [_ceo('li-ceo', 'acct-li', checked_at='2026-09-28'),
              _person('l2-lm', 'acct-l2', persona='Leasing manager', level='L2', role='Leasing',
                      linkedin=f'{URL}l2-lm', checked_at='2026-09-28'),
              _ceo('nourl-ceo', 'acct-nourl', linkedin=False, checked_at='2026-09-28')]
    return _grouped(companies, people, [])


def _pick_accounts(linkedin=None):
    stage = Ledger('t', reasons.REASONS, reasons.FLAGS).stage('accounts')
    kwargs = {} if linkedin is None else {'linkedin': linkedin}
    picked, refill = accounts_mod.pick_accounts(
        None, 25, today=TODAY, stage=stage, universe=_lookup_failed_universe(),
        rows=live_rows() + li_rows(), persona_fn=fake_persona_fn, **kwargs)
    stage.balance()
    return ([(p.record_id, p.bank_candidates, p.levels_with_candidates, p.view.state)
             for p in picked], [(x.id, x.reason, x.detail) for x in stage._stopped], refill)


def test_linkedin_on() -> None:
    """LinkedIn is on when a Live or Planning LinkedIn row is on the tab
    and the day's LinkedIn total remaining is above 0."""
    planning = [dataclasses.replace(r, status=STATUS_PLANNING) for r in li_rows()]
    archived = [dataclasses.replace(r, status=STATUS_ARCHIVED) for r in li_rows()]
    for label, rows, remaining, want in (
            ('Live LinkedIn rows, total 1', live_rows() + li_rows(), {'Email': 5, LINKEDIN: 1}, True),
            ('Planning LinkedIn rows, total 1', live_rows() + planning, {LINKEDIN: 1}, True),
            ('LinkedIn total 0', live_rows() + li_rows(), {'Email': 5, LINKEDIN: 0}, False),
            ('no LinkedIn total', live_rows() + li_rows(), {'Email': 5}, False),
            ('only Archived LinkedIn rows', live_rows() + archived, {LINKEDIN: 1}, False),
            ('no LinkedIn row', live_rows(), {LINKEDIN: 1}, False),
            ('no rows', None, {LINKEDIN: 1}, False)):
        check(f'linkedin_on: {label}', accounts_mod.linkedin_on(rows, remaining), want)


def test_lookup_failed_is_supply_only_for_linkedin() -> None:
    """Off: an account whose people all had a failed lookup reads Exhausted
    and is never picked, exactly as before. On: an L4/L3 with a LinkedIn
    URL and a failed lookup is bank, so the account is picked (fill then
    lists them for the presence read); an L2, or no URL, is still not."""
    off = _pick_accounts()
    check('off: the default call is the email-only call', _pick_accounts(linkedin=False), off)
    check('off: every account Exhausted, nothing picked', (off[0], [x[:2] for x in off[1]]),
          ([], [('acct-li', 'accounts:not_available'), ('acct-l2', 'accounts:not_available'),
                ('acct-nourl', 'accounts:not_available')]))
    check('off: the stop names the state', off[1][0][2], 'Exhausted')
    picked, stops, refill = _pick_accounts(linkedin=True)
    check('on: the L4 with a URL makes its account Available and picked',
          picked, [('acct-li', 1, ('L4',), 'Available')])
    check('on: an L2, or an L4 with no URL, is still no supply',
          [x[:3] for x in stops], [('acct-l2', 'accounts:not_available', 'Exhausted'),
                                   ('acct-nourl', 'accounts:not_available', 'Exhausted')])
    check('on: a searched account is never a refill', refill, [])
    account = _account('acct-li', [_ceo('li-ceo', 'acct-li', checked_at='2026-09-28')])
    stage, result = _fill([account], rows=live_rows() + li_rows(),
                          remaining={'Email': 440, LINKEDIN: 1})
    check('on: fill lists the picked person for the presence read, email stays closed',
          (_where(stage, result), [e['record_id'] for e in result.presence_needed]),
          ({'li-ceo': 'fill:lookup_failed'}, ['li-ceo']))


def test_plan_passes_linkedin_on() -> None:
    """`run.plan` hands account picking `linkedin_on(rows, remaining)`:
    on with a Live LinkedIn row and a LinkedIn total, off at total 0."""
    seen: list = []
    original = accounts_mod.pick_accounts

    def spy(*args, **kwargs):
        seen.append(kwargs.get('linkedin'))
        return original(*args, **kwargs)

    run.accounts_mod.pick_accounts = spy
    try:
        for total in ('1', '0'):
            with tempfile.TemporaryDirectory() as tmp:
                _plan_with_linkedin(tmp, li_total=total)
    finally:
        run.accounts_mod.pick_accounts = original
    check('plan: LinkedIn total 1 -> on, 0 -> off', seen, [True, False])


# ------------------------------------------------------ 10: exclusivity


def test_one_channel_at_a_time() -> None:
    """An active LinkedIn enrollment is a live sequence (`fill:in_sequence`);
    a LinkedIn touch inside 90 days blocks email too
    (`fill:contacted_recently`); LinkedIn never takes more than 2 people an
    account, even when the Rules tab allows 2 per level."""
    people = [_ceo('f-ceo', 'acct-f'), _head('f-hol', 'acct-f')]
    enrollments = [
        _enrollment('enr-1', 'acct-f', 'f-ceo', 'li/podcast/L4/C-suite/11-250/guest-invite',
                    enrolled='2026-10-01'),
        _enrollment('enr-2', 'acct-f', 'f-hol', 'li/podcast/L3/Head/11-250/guest-invite',
                    enrolled='2026-08-01', contacted='2026-08-20', outcome='Completed')]
    company = _company('acct-f', 'acct-f.example.com')
    view = account_view(company, people, enrollments, today=TODAY)
    check('the live LinkedIn enrollment makes the person active', view.active_person_ids,
          ('f-ceo',))
    acct = AccountPick(record_id='acct-f', name='acct-f', domain='acct-f.example.com',
                       employee_range='11-50', sub_niches=('Third-party PM',), view=view,
                       last_touch=None, benched_emailable=0, distinct_slices=0, company=company,
                       people=tuple(people), enrollments=tuple(enrollments))
    stage, result = _fill([acct], rows=live_rows() + li_rows(),
                          remaining={'Email': 440, LINKEDIN: 5},
                          facts=_presence(**{'f-ceo': 'strong', 'f-hol': 'strong'}))
    check('in a LinkedIn sequence / touched on LinkedIn inside 90 days: neither channel',
          _where(stage, result), {'f-ceo': 'fill:in_sequence', 'f-hol': 'fill:contacted_recently'})

    many = [_ceo(f'g-ceo{i}', 'acct-g', email=f'{i}@g.com') for i in range(3)]
    many += [_head(f'g-hol{i}', 'acct-g') for i in range(2)]
    stage, result = _fill([_account('acct-g', many)], rows=live_rows() + li_rows(),
                          remaining={'Email': 440, LINKEDIN: 10}, max_per_level=2,
                          facts=_presence(**{p['id']['record_id']: 'strong' for p in many}))
    got = _where(stage, result)
    check(f'LinkedIn takes at most {LINKEDIN_ACCOUNT_CAP} an account, the rest go to email',
          (sum(1 for v in got.values() if v.startswith('LinkedIn')),
           sum(1 for v in got.values() if v.startswith('Email'))), (2, 2))
    check('two per level across both channels, account cap 4',
          sorted(v for v in got.values() if v.startswith('fill:')), ['fill:level_taken'])


# ---------------------------------------- the artifacts (run.plan end to end)


def _plan_with_linkedin(tmp: str, facts_paths=None, li_total: str = '1'):
    """`run.plan` over the allocation fixture with two Live LinkedIn rows,
    `LinkedIn total` 1, LinkedIn URLs on p-ceo and p-hol; returns the report
    and the artifacts as parsed JSON."""
    ranges = copy.deepcopy(sheet.FixtureSheet.from_dir(_ALLOC).ranges)
    for row in ranges["'Oct 2026'!A1:BM20"]:
        if row and row[0] == 'LinkedIn total':
            row[9] = li_total
    tab = ranges[sheet.CAMPAIGNS_RANGE]
    header = tab[0]
    for level, seg in (('L4', 'C-suite'), ('L3', 'Head')):
        cells = dict.fromkeys(header, '')
        cells.update({'name': f'li/podcast/{level}/{seg}/11-250/guest-invite', 'Status': 'Live',
                      'Approach': 'podcast', 'Share %': '100', 'copy-angle': 'guest-invite',
                      'Department': 'Leasing, Operations', 'niche': 'Property Management',
                      'target_level': level, 'Employee_range': '11-250',
                      'required vars': 'firstName, outreach_hook', 'channel': 'LinkedIn',
                      'LinkedIn id': f'li-{level.lower()}-podcast'})
        tab.append([cells[h] for h in header])
    attio = cli._FixtureAttio(_ALLOC)
    for p in attio._by_object['people']:
        if Attio.record_id(p) in ('p-ceo', 'p-hol'):
            p['values']['linkedin'] = [{'value': f'{URL}{Attio.record_id(p)}'}]
    saved = (run.fill.load_persona_fn, run.fill.load_rank_fn, os.environ.get('SENDING_PROVIDER'))
    run.fill.load_persona_fn = lambda: (fake_persona_fn, 'test-stub')
    run.fill.load_rank_fn = lambda: (None, 'test stub')
    os.environ['SENDING_PROVIDER'] = 'smartlead'
    try:
        report = run.plan(attio=attio, sheet=sheet.FixtureSheet(ranges), today=date(2026, 10, 5),
                          accounts=25, out_dir=tmp, report_dir=tmp, label='li',
                          facts_paths=facts_paths, facts_now=NOW)
    finally:
        run.fill.load_persona_fn, run.fill.load_rank_fn = saved[0], saved[1]
        if saved[2] is None:
            os.environ.pop('SENDING_PROVIDER', None)
        else:
            os.environ['SENDING_PROVIDER'] = saved[2]
    docs = {}
    for key in ('plan', 'routing', 'research', 'contact', 'presence_needed'):
        with open(report['artifacts'][key]) as f:
            docs[key] = json.load(f)
    return report, docs


def test_plan_artifacts_carry_the_channel() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        report, docs = _plan_with_linkedin(tmp)
        check('pass 1 (no verdicts): nobody on LinkedIn', report['report']['picks_by_channel'],
              {'Email': 4, 'LinkedIn': 0})
        check('pass 1 lists the two for the presence read',
              [e['record_id'] for e in docs['presence_needed']], ['p-ceo', 'p-hol'])
        facts_path = os.path.join(tmp, 'presence-facts.json')
        with open(facts_path, 'w') as f:
            json.dump({'facts': [{'scope': 'person', 'record_id': 'p-hol', 'name': PRESENCE_FACT,
                                  'value': 'strong', 'found_at': '2026-10-05',
                                  'expires_at': '2026-11-04'}]}, f)
        report, docs = _plan_with_linkedin(tmp, [facts_path])
    check('balanced', report['balanced'], True)
    check('pass 2: picks by channel', report['report']['picks_by_channel'],
          {'Email': 3, 'LinkedIn': 1})
    check('pass 2: routed by channel', report['report']['routed_by_channel'],
          {'Email': 3, 'LinkedIn': 1})
    hol = next(p for p in docs['plan']['picks'] if p['record_id'] == 'p-hol')
    check('p-hol is the LinkedIn pick', (hol['channel'], hol['campaign_ids'], hol['needs_contact'],
                                         hol[PRESENCE_FACT]),
          ('LinkedIn', ['li-l3-podcast'], False, 'strong'))
    routing = docs['routing']
    check('routing.json person_channel (dispatch WPL2)', routing['person_channel']['p-hol'],
          'LinkedIn')
    check('routing.json channels', routing['channels'].get('li-l3-podcast'), 'LinkedIn')
    check('routing.json pins the one LinkedIn campaign', routing['person_campaign']['p-hol'],
          'li-l3-podcast')
    check('every other pick stays Email', {v for k, v in routing['person_channel'].items()
                                           if k != 'p-hol'}, {'Email'})
    check('contact.json never asks an email for a LinkedIn pick',
          'p-hol' in [p['record_id'] for p in docs['contact']], False)
    entry = next(e for e in docs['research'] if e['record_id'] == 'p-hol')
    check('research.json: the LinkedIn podcast pick is held for a hook, channel on it',
          (entry['channel'], entry['email'], entry['linkedin']), ('LinkedIn', '', f'{URL}p-hol'))
    check('hookable keeps it although it has no email',
          [e['record_id'] for e in research.hookable(docs['research'])
           if e['record_id'] == 'p-hol'], ['p-hol'])
    check('presence-needed: p-ceo only (p-hol has a verdict)',
          [e['record_id'] for e in docs['presence_needed']], ['p-ceo'])
    check('report: no LinkedIn row below L3', report['report']['campaign_rows_linkedin_level'], [])


def test_unqueued_email_pick_goes_to_contact() -> None:
    """Bug 4 (2026-10-09): a pick with a fresh verified email skips the
    lookup, but the contact step is the only one that queues, so a pick
    that is not in the Campaign queue goes to contact.json anyway (contact
    stops it `contact:on_file` for free and queues it). A LinkedIn pick
    never does: it needs no email and no email queue."""
    saved = run.accounts_mod.flag_unqueued
    run.accounts_mod.flag_unqueued = lambda attio, picks, stage: (
        [], {p.record_id for p in picks})
    try:
        with tempfile.TemporaryDirectory() as tmp:
            facts_path = os.path.join(tmp, 'presence-facts.json')
            with open(facts_path, 'w') as f:
                json.dump({'facts': [{'scope': 'person', 'record_id': 'p-hol',
                                      'name': PRESENCE_FACT, 'value': 'strong',
                                      'found_at': '2026-10-05', 'expires_at': '2026-11-04'}]}, f)
            report, docs = _plan_with_linkedin(tmp, [facts_path])
    finally:
        run.accounts_mod.flag_unqueued = saved
    check('balanced', report['balanced'], True)
    picks = {p['record_id']: p for p in docs['plan']['picks']}
    check('p-ceo: Email, email on file, not queued',
          (picks['p-ceo']['channel'], picks['p-ceo']['needs_contact'], picks['p-ceo']['queued']),
          ('Email', False, False))
    contact_ids = [c['record_id'] for c in docs['contact']]
    check('the unqueued Email pick with an email on file is in contact.json',
          'p-ceo' in contact_ids, True)
    check('the unqueued LinkedIn pick is not', 'p-hol' in contact_ids, False)
    check('contact.json = every routed Email pick (all unqueued here)', sorted(contact_ids),
          sorted(rid for rid, p in picks.items() if p['channel'] == 'Email' and p['campaign_ids']))


def test_hookable_cli() -> None:
    entries = [{'record_id': 'a', 'email': 'a@x.com', 'channel': 'Email'},
               {'record_id': 'b', 'email': '', 'channel': 'Email'},
               {'record_id': 'c', 'email': '', 'channel': 'LinkedIn'},
               {'record_id': 'd', 'email': 'd@x.com'}]
    check('hookable: email OR LinkedIn', [e['record_id'] for e in research.hookable(entries)],
          ['a', 'c', 'd'])
    with tempfile.TemporaryDirectory() as tmp:
        src, out = os.path.join(tmp, 'research.json'), os.path.join(tmp, 'hookable.json')
        with open(src, 'w') as f:
            json.dump(entries, f)
        check('CLI exit 0', cli.main(['hookable', src, '--out', out]), 0)
        with open(out) as f:
            check('CLI wrote the same list', [e['record_id'] for e in json.load(f)],
                  ['a', 'c', 'd'])



# ------------------------------------------- the 50/50 note test (2026-10-08)

# The live Campaigns tab's header as read on 2026-10-08, in its order. Every
# reader resolves columns by header text; the order only says how the rows
# below were written.
TAB_HEADER = ['name', 'Status', 'Approach', 'Share %', 'copy-angle', 'Offer', 'Department',
              'niche', 'sub-niche', 'target_level', 'persona', 'Employee_range',
              'required vars', 'Smartlead id', 'Instantly id', 'channel', 'LinkedIn id', 'seat',
              'Fallback']
NOTE_TEST_LANES = (('sales', 9), ('podcast', 8), ('mentorship', 8))
NOTE_TEST_SEATS = (('luka', 'luka-main'), ('mahan', 'mahan-main'))


def engine_campaign_id(name: str) -> str:
    """`li/sales/L4/luka/no-note` -> `li-sales-l4-luka-no-note`, the engine
    campaign id convention the 2026-09 drafts used."""
    return name.lower().replace('/', '-')


def note_test_tab_rows(status: str = 'Planning', *, with_ids: bool = False) -> list[dict]:
    """The 12 LinkedIn rows of the 50/50 note test, exactly as written to the
    Campaigns tab on 2026-10-08: lane x sender x note/no-note. One row per
    sender because one engine campaign binds one seat. Share % sums to 100
    over the LinkedIn rows, and a lane's note and no-note rows always carry
    the same number, so the note test is 50/50 inside every lane and
    sender. `LinkedIn id` stays blank until the engine campaigns exist."""
    out = []
    for lane, share in NOTE_TEST_LANES:
        for sender, seat in NOTE_TEST_SEATS:
            for variant in ('no-note', 'note'):
                name = f'li/{lane}/L4/{sender}/{variant}'
                out.append({
                    'name': name, 'Status': status, 'Approach': lane, 'Share %': str(share),
                    'copy-angle': lane, 'Offer': '30-day-voice-agent' if lane == 'sales' else '',
                    'Department': 'Leasing, Operations', 'niche': 'Property Management',
                    'sub-niche': 'Third-party PM, Owner-operator, Multifamily, Single Family',
                    'target_level': 'L4,L3',
                    'persona': 'C-suite, Head of leasing, Head of operations',
                    'Employee_range': '11-250', 'required vars': 'first_name, outreach_hook',
                    'Smartlead id': '', 'Instantly id': '', 'channel': 'LinkedIn',
                    'LinkedIn id': engine_campaign_id(name) if with_ids else '',
                    'seat': seat, 'Fallback': ''})
    return out


def _note_rows(status: str = 'Planning', *, with_ids: bool = False, first_row: int = 60):
    """The note-test rows parsed by `sheet.read_campaigns` itself, renumbered
    from `first_row` so they never collide with `live_rows()`'s 2-11."""
    cells = note_test_tab_rows(status, with_ids=with_ids)
    tab = [TAB_HEADER] + [[c[h] for h in TAB_HEADER] for c in cells]
    rows = sheet.read_campaigns(sheet.FixtureSheet({sheet.CAMPAIGNS_RANGE: tab}),
                                provider='smartlead')
    return [dataclasses.replace(r, row=first_row + i) for i, r in enumerate(rows)]


def test_note_test_tab_rows_parse() -> None:
    from tools.ingest import copy_doc

    rows = _note_rows()
    check('12 LinkedIn rows', len(rows), 12)
    check('the row names are the approved copy sections, one to one',
          sorted(r.name for r in rows), sorted(copy_doc.parse_linkedin()))
    for r in rows:
        lane = r.name.split('/')[1]
        check(f'{r.name}: parsed shape',
              (r.channel, r.approach, r.use_case, r.variant, r.target_levels, r.departments,
               r.status, r.name_mismatch, r.required_vars),
              (LINKEDIN, lane, lane, r.name.rsplit('/', 1)[1], ('L4', 'L3'),
               ('Leasing', 'Operations'), 'Planning', '', ('first_name', 'outreach_hook')))
    check('Share % sums to 100 over the LinkedIn rows', sum(r.share for r in rows), 100.0)
    by_name = {r.name: r for r in rows}
    for lane, _share in NOTE_TEST_LANES:
        for sender, _seat in NOTE_TEST_SEATS:
            base = f'li/{lane}/L4/{sender}'
            check(f'{base}: note and no-note carry the same Share %',
                  by_name[f'{base}/note'].share, by_name[f'{base}/no-note'].share)
    check('no LinkedIn row below L3', allocate.linkedin_rows_below_l3(rows), [])
    check('no broken Fallback', allocate.bad_fallbacks(rows), [])


def test_note_test_split_50_50_one_request_each() -> None:
    """Equal Share % on each note / no-note pair splits LinkedIn picks evenly,
    and every pick gets exactly one row, so exactly one request. An odd
    group leaves one over; it goes to the row that sorts first (no-note,
    luka, sales), because ties go to the lower sheet row."""
    from collections import Counter

    note_rows = _note_rows(STATUS_LIVE, with_ids=True)
    by_row = {r.row: r for r in note_rows}
    for n, want_variant, want_seat in ((12, {'no-note': 6, 'note': 6}, {'luka': 6, 'mahan': 6}),
                                       (8, {'no-note': 4, 'note': 4}, {'luka': 4, 'mahan': 4}),
                                       (3, {'no-note': 2, 'note': 1}, {'luka': 2, 'mahan': 1})):
        accounts = [_account(f'acct-{i}', [_ceo(f'n{i}', f'acct-{i}')]) for i in range(n)]
        stage, result = _fill(accounts, rows=live_rows() + note_rows,
                              remaining={'Email': 440, LINKEDIN: n},
                              facts=_presence(**{f'n{i}': 'strong' for i in range(n)}))
        li = [p for p in result.picks if p.channel == LINKEDIN]
        check(f'n={n}: every C-suite pick is on LinkedIn', len(li), n)
        check(f'n={n}: one pick per person', len({p.record_id for p in li}), n)
        check(f'n={n}: each pick has exactly one note-test row and one campaign id',
              all(p.campaign_row in by_row and p.campaign_id ==
                  engine_campaign_id(by_row[p.campaign_row].name) for p in li), True)
        check(f'n={n}: note / no-note', dict(Counter(by_row[p.campaign_row].variant for p in li)),
              want_variant)
        check(f'n={n}: seats', dict(Counter(by_row[p.campaign_row].name.split('/')[3]
                                            for p in li)), want_seat)
        if n == 12:
            check('n=12: every row exactly once', sorted(p.campaign_row for p in li),
                  sorted(by_row))


def test_note_test_one_variant_per_person() -> None:
    """Both variants of a lane are one use case (the lane), so a person who
    got either variant from either seat is never allotted the other later."""
    from tools.ingest.dispatch import use_case_token

    for lane, _share in NOTE_TEST_LANES:
        tokens = {use_case_token(f'li/{lane}/L4/{sender}/{variant}')
                  for sender, _seat in NOTE_TEST_SEATS for variant in ('note', 'no-note')}
        check(f'{lane}: every variant and seat is one use case', tokens, {lane})
    rows = _note_rows(STATUS_LIVE, with_ids=True)
    cand = allocate.Candidate(record_id='t1', account_id='a1', persona='C-suite', level='L4',
                              role_type='Executive / Owner', rank_key=(0,), has_linkedin=True,
                              tried_use_cases=frozenset({'podcast'}))
    got, reason, _detail = allocate.eligible_rows(cand, rows, LINKEDIN)
    check('after a podcast request (either variant): no podcast row is left', reason, None)
    check('only sales and mentorship rows remain', sorted({r.approach for r in got}),
          ['mentorship', 'sales'])
    done = dataclasses.replace(cand, tried_use_cases=frozenset({'podcast', 'sales', 'mentorship'}))
    check('all three lanes received: exhausted', allocate.eligible_rows(done, rows, LINKEDIN)[1],
          'fill:exhausted_use_cases')


def test_note_test_planning_rows_hold_and_total_zero_is_the_email_plan() -> None:
    """The rows go on the tab as Planning: a LinkedIn pick allotted to one is
    held, and with `LinkedIn total` 0 the plan is the email plan exactly."""
    base_stage, base = _fill(_three_accounts(), rows=live_rows(),
                             remaining={'Email': 440, LINKEDIN: 0})
    stage, result = _fill(_three_accounts(), rows=live_rows() + _note_rows(),
                          remaining={'Email': 440, LINKEDIN: 0}, facts=_presence(**_STRONG_ALL))
    got = [p.to_dict() for p in result.picks]
    want = [p.to_dict() for p in base.picks]
    for d in got + want:   # the facts walk adds l3_first_name to vars
        d['vars'] = {}
    check('LinkedIn total 0: identical picks', got, want)
    check('LinkedIn total 0: identical stops',
          [(x.id, x.reason, x.detail) for x in stage._stopped],
          [(x.id, x.reason, x.detail) for x in base_stage._stopped])
    stage, result = _fill(_three_accounts(), rows=live_rows() + _note_rows(),
                          remaining={'Email': 440, LINKEDIN: 3}, facts=_presence(**_STRONG_ALL))
    held = sorted(x.id for x in stage._stopped if x.reason == 'fill:held_planning')
    check('LinkedIn total 3, rows Planning: the LinkedIn picks are held, nobody routes there',
          (held, [p.record_id for p in result.picks if p.channel == LINKEDIN]),
          (['a1-ceo', 'a1-hol', 'a2-ceo'], []))

TESTS = [
    test_linkedin_takes_its_total_first_then_email,
    test_share_within_linkedin,
    test_linkedin_total_zero_is_the_email_plan,
    test_linkedin_never_takes_l2_or_l1,
    test_route_blocks_linkedin_below_l3,
    test_fallback_never_changes_channel,
    test_presence_gate,
    test_lookup_failed_still_goes_to_linkedin,
    test_linkedin_on,
    test_lookup_failed_is_supply_only_for_linkedin,
    test_plan_passes_linkedin_on,
    test_one_channel_at_a_time,
    test_plan_artifacts_carry_the_channel,
    test_unqueued_email_pick_goes_to_contact,
    test_hookable_cli,
    test_note_test_tab_rows_parse,
    test_note_test_split_50_50_one_request_each,
    test_note_test_one_variant_per_person,
    test_note_test_planning_rows_hold_and_total_zero_is_the_email_plan,
]


def main() -> int:
    for test in TESTS:
        try:
            test()
        except LedgerError as e:
            FAILURES.append(f"{test.__name__} raised LedgerError: {e}")
        except Exception as e:  # noqa: BLE001
            import traceback
            FAILURES.append(f"{test.__name__} raised {type(e).__name__}: {e}\n"
                            f"{traceback.format_exc()}")
    if FAILURES:
        print(f"{len(FAILURES)} FAILURE(S)")
        for f in FAILURES:
            print(f"- {f}")
        return 1
    print(f"OK — {len(TESTS)} channel tests")
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
