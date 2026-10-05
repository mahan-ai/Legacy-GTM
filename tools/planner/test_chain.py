"""
Tests for research-driven allocation (16-research-driven-allocation.md R2-R4):
the `Fallback` chain, the facts reader, the walk, `l3_first_name`, the
facts-needed file and routing.json's `person_vars` keys. No network:

    python3 -m tools.planner.test_chain

Pure tests build rows in Python; plan tests run `run.plan` over
`fixtures/allocation_oct_2026/` (row 2 `leasing-service` -> row 14
`listing-named` -> row 9 `leasing-time`, the live chain's shape) with facts
files written to a temp directory.
"""
from __future__ import annotations

import copy
import dataclasses
import json
import os
import sys
import tempfile
from datetime import date, datetime, timezone

from tools.ingest.ledger import LedgerError

from . import __main__ as cli
from . import facts, fill, reasons, route, run, sheet
from .allocate import Candidate, allocate as allocate_fn, bad_fallbacks, resolve_chain, walk
from .models import (
    L3_FALLBACK_NAME, L3_FIRST_NAME, STATUS_ARCHIVED, STATUS_LIVE, STATUS_PLANNING, CampaignRow,
    Fact, PersonPick,
)
from .test_route_run import _fake_persona_fn

FAILURES: list[str] = []
_FIXTURES = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'fixtures')
_ALLOC = os.path.join(_FIXTURES, 'allocation_oct_2026')
_OCT5 = date(2026, 10, 5)
_SUB = ('Third-party PM', 'Owner-operator', 'Multifamily', 'Single Family')
_SLOW = 'sales/Leasing/L4/C-suite/11-250/slow-listing'
_NAMED = 'sales/Leasing/L4/C-suite/11-250/listing-named'
_CONTENT = 'content/Leasing/L4/C-suite/11-250/advice'


def check(label: str, got, want) -> None:
    if got != want:
        FAILURES.append(f"{label}\n     got  {got!r}\n     want {want!r}")


def check_true(label: str, ok: bool, detail=None) -> None:
    if not ok:
        FAILURES.append(f"{label}  (false){' — ' + repr(detail) if detail else ''}")


# ------------------------------------------------------------ pure helpers


def _row(row: int, name: str, needs: str, share, *, fallback: str = '', level: str = 'L4',
         status: str = STATUS_LIVE) -> CampaignRow:
    use_case = name.rsplit('/', 1)[-1]
    return CampaignRow(
        name=name, campaign_id=f'cid-{row}', niche='Property Management', sub_niches=_SUB,
        target_level=level, persona='Owner, CEO', employee_range='11-250', use_case=use_case,
        required_vars=tuple(v.strip() for v in needs.split(',')), status=status,
        approach=name.split('/', 1)[0], function='Leasing', row=row, target_levels=(level,),
        status_raw=status, share=None if share is None else float(share),
        share_raw='' if share is None else str(share), departments=('Leasing',),
        fallback=fallback,
    )


def _chain_rows(*, named_status: str = STATUS_LIVE) -> list[CampaignRow]:
    """The live L4 chain plus a podcast row: 2 slow-listing (50) -> 3
    listing-named (blank) -> 6 advice content (10, its own share)."""
    return [
        _row(2, _SLOW, 'firstName, listing_name, listing_days, l3_first_name', 50,
             fallback=_NAMED),
        _row(3, _NAMED, 'firstName, listing_name, l3_first_name', None, fallback=_CONTENT,
             status=named_status),
        _row(4, 'podcast/Leasing/L4/C-suite/11-250/guest-invite', 'firstName, outreach_hook', 20),
        _row(6, _CONTENT, 'firstName', 10),
    ]


def _cand(rid: str = 'p1', *, tried=(), row_ids=(2,), account='acct-1') -> Candidate:
    return Candidate(record_id=rid, account_id=account, persona='C-suite', level='L4',
                     role_type='Executive / Owner', rank_key=(0,), tried_use_cases=frozenset(tried),
                     employee_range='11-50', sub_niches=('Third-party PM',), row_ids=row_ids)


def _facts(category: str, *, l3: str = 'Holly', days_expire: str = '2026-10-07') -> dict:
    """The walk's view of one account: unexpired facts plus l3_first_name."""
    out = {L3_FIRST_NAME: Fact(value=l3)}
    exp = facts.parse_expiry('2026-10-07')
    if category in ('with_days', 'no_days'):
        out['listing_category'] = Fact(category, '2026-10-07', exp)
        out['listing_name'] = Fact('221 Lime St', '2026-10-07', exp)
    if category == 'with_days':
        out['listing_days'] = Fact('75', days_expire, facts.parse_expiry(days_expire))
    if category == 'none':
        out['listing_category'] = Fact('none', '2026-10-07', exp)
    return out


# ------------------------------------------------------------- chains


def test_resolve_chain_follows_fallbacks() -> None:
    rows = _chain_rows()
    chain, bad = resolve_chain(rows[0], rows)
    check('chain 2 -> 3 -> 6', [r.row for r in chain], [2, 3, 6])
    check('a clean chain has no bad link', bad, None)
    check('no bad fallbacks on the live shape', bad_fallbacks(rows), [])
    check('a row without Fallback is a chain of one', [r.row for r in resolve_chain(rows[2], rows)[0]],
          [4])


def test_bad_fallback_ends_the_chain_never_crashes() -> None:
    rows = _chain_rows()
    typo = [dataclasses.replace(rows[0], fallback='sales/Leasing/L4/C-suite/11-250/nope')] + rows[1:]
    chain, bad = resolve_chain(typo[0], typo)
    check('a name with no row ends the chain at the head', [r.row for r in chain], [2])
    check('... and names the link', (bad['row'], bad['fallback']),
          (2, 'sales/Leasing/L4/C-suite/11-250/nope'))

    archived = [rows[0], dataclasses.replace(rows[1], status=STATUS_ARCHIVED)] + rows[2:]
    check('an Archived target ends the chain',
          [r.row for r in resolve_chain(archived[0], archived)[0]], [2])

    other_level = [rows[0], dataclasses.replace(rows[1], target_level='L3', target_levels=('L3',))] + rows[2:]
    _chain, bad = resolve_chain(other_level[0], other_level)
    check_true('a target at another level is a bad link', bad and 'not L4' in bad['detail'], bad)

    loop = rows[:3] + [dataclasses.replace(rows[3], fallback=_SLOW)]
    chain, bad = resolve_chain(loop[0], loop)
    check('a cycle ends the chain before repeating', [r.row for r in chain], [2, 3, 6])
    check_true('... and is named', bad and bad['detail'].startswith('cycle'), bad)
    listed = bad_fallbacks(loop)
    check('bad_fallbacks lists each closing link once, by row',
          [b['row'] for b in listed], [2, 3, 6])

    self_loop = [dataclasses.replace(rows[3], fallback=_CONTENT)]
    check('a row naming itself is a cycle', [b['detail'][:5] for b in bad_fallbacks(self_loop)],
          ['cycle'])


# ------------------------------------------------------------- the walk


def test_walk_lands_on_the_first_row_whose_facts_exist() -> None:
    rows = _chain_rows()
    chain = resolve_chain(rows[0], rows)[0]
    got, _ = walk(_cand(), chain, _facts('with_days'))
    check('with days -> the head', got.row.row, 2)
    check('head: vars are the row\'s walk facts',
          got.vars, {'listing_name': '221 Lime St', 'listing_days': '75', L3_FIRST_NAME: 'Holly'})
    check('head: vars_expire is the earliest R1 expiry', got.vars_expire, '2026-10-07')
    check('head: not a fall-back', got.fell_back, False)

    got, _ = walk(_cand(), chain, _facts('no_days'))
    check('no days -> listing-named', (got.row.row, got.fell_back), (3, True))
    check('listing-named vars carry no days', got.vars,
          {'listing_name': '221 Lime St', L3_FIRST_NAME: 'Holly'})

    got, _ = walk(_cand(), chain, _facts('none'))
    check('no listing -> content', (got.row.row, got.fell_back), (6, True))
    check('content needs no walk fact: no vars, no expiry', (got.vars, got.vars_expire), ({}, None))

    got, _ = walk(_cand(), chain, _facts('with_days', days_expire='2026-10-06'))
    check('the earliest expiry wins', got.vars_expire, '2026-10-06')

    got, _ = walk(_cand(), chain, _facts('no_days', l3=L3_FALLBACK_NAME))
    check('the literal L3 name rides vars', got.vars[L3_FIRST_NAME], 'someone on your team')


def test_walk_skips_a_received_copy_angle() -> None:
    rows = _chain_rows()
    chain = resolve_chain(rows[0], rows)[0]
    got, _ = walk(_cand(tried=('listing-named',)), chain, _facts('no_days'))
    check('listing-named already received -> content', got.row.row, 6)


def test_walk_no_row_fits() -> None:
    rows = _chain_rows()
    chain = resolve_chain(rows[0], rows)[0]
    got, why = walk(_cand(tried=('advice',)), chain, _facts('none'))
    check('no row fits -> None', got, None)
    check('the reason names every row', why,
          'row 2 missing listing_name,listing_days; row 3 missing listing_name; '
          'row 6 advice already received')


def test_allocate_walks_and_holds_on_the_landing_row() -> None:
    """Share % allots to heads exactly as before; the walk then moves the
    person, and the Planning hold applies to the row it lands on."""
    rows = _chain_rows(named_status=STATUS_PLANNING)
    cands = [_cand('a', account='acct-days'), _cand('b', account='acct-nodays'),
             _cand('c', account='acct-none'), _cand('d', account='acct-none', tried=('advice',))]
    walk_facts = {'acct-days': _facts('with_days'), 'acct-nodays': _facts('no_days'),
                  'acct-none': _facts('none')}
    alloc = allocate_fn(cands, rows, {'Email': 100}, walk_facts)
    check('picks land on the head and on content',
          {a.candidate.record_id: a.row.row for a in alloc.picks}, {'a': 2, 'c': 6})
    check('the Planning listing-named row holds b', [(a.candidate.record_id, a.row.row)
                                                    for a in alloc.held], [('b', 3)])
    check('d: no row fits', [a.candidate.record_id for a, _why in alloc.no_row_fits], ['d'])
    check('the walk report', {k: alloc.walk[k] for k in ('facts', 'fell_back', 'no_row_fits')},
          {'facts': True, 'fell_back': 2, 'no_row_fits': 1})
    check('groups still count heads (Share %)', alloc.groups[0]['rows'][0]['assigned'], 4)
    check('facts_needed: every allotted account, the chain\'s listing names',
          alloc.facts_needed, {acc: ['listing_name', 'listing_days']
                               for acc in ('acct-days', 'acct-nodays', 'acct-none')})


def test_allocate_without_facts_keeps_the_head() -> None:
    rows = _chain_rows()
    alloc = allocate_fn([_cand('a'), _cand('b', row_ids=(4,))], rows, {'Email': 100})
    by_id = {a.candidate.record_id: a for a in alloc.picks}
    check('no facts: picks keep their head', {k: a.row.row for k, a in by_id.items()},
          {'a': 2, 'b': 4})
    check('facts_pending only where the chain needs listing facts',
          {k: a.facts_pending for k, a in by_id.items()}, {'a': True, 'b': False})
    check('no facts: no vars', [a.vars for a in by_id.values()], [{}, {}])
    check('facts_needed still written without facts', alloc.facts_needed,
          {'acct-1': ['listing_name', 'listing_days']})


def test_allocate_an_unresearched_account_keeps_its_head() -> None:
    """An account with no listing_category (never researched, its research
    failed, or its facts expired) is unknown, not "no listing": its pick
    keeps a head that needs listing facts (facts_pending, dispatch holds it)
    instead of taking the content angle or stopping fill:no_row_fits. Only
    a researched `none` falls to content."""
    rows = _chain_rows() + [
        _row(10, 'sales/Leasing/L3/Head/11-250/slow-listing', 'firstName, listing_name', 90,
             level='L3')]
    l3 = Candidate(record_id='h', account_id='acct-unknown', persona='Head of leasing',
                   level='L3', role_type='Leasing', rank_key=(0,), employee_range='11-50',
                   sub_niches=('Third-party PM',), row_ids=(10,))
    cands = [_cand('a', account='acct-none'), _cand('b', account='acct-unknown'), l3,
             _cand('d', account='acct-unknown', row_ids=(4,))]
    walk_facts = {'acct-none': _facts('none'),
                  'acct-unknown': {L3_FIRST_NAME: Fact('Holly')}}   # fill adds l3 for every account
    alloc = allocate_fn(cands, rows, {'Email': 100}, walk_facts)
    by_id = {a.candidate.record_id: a for a in alloc.picks}
    check('researched none -> content; unresearched -> the head; a head needing no '
          'listing facts is unaffected', {k: a.row.row for k, a in by_id.items()},
          {'a': 6, 'b': 2, 'h': 10, 'd': 4})
    check('facts_pending only where the head needs listing facts and none exist',
          {k: a.facts_pending for k, a in by_id.items()},
          {'a': False, 'b': True, 'h': True, 'd': False})
    check('a pending pick carries no vars', (by_id['b'].vars, by_id['b'].vars_expire), ({}, None))
    check('the L3 pick with no Fallback is not stopped', alloc.no_row_fits, [])
    check('the walk report counts them', {k: alloc.walk[k] for k in
                                          ('fell_back', 'no_row_fits', 'facts_pending')},
          {'fell_back': 1, 'no_row_fits': 0, 'facts_pending': 2})
    check('the unresearched account is still in facts_needed', alloc.facts_needed['acct-unknown'],
          ['listing_name', 'listing_days'])


# ------------------------------------------------------------- facts reader


def _write(tmp: str, name: str, doc) -> str:
    path = os.path.join(tmp, name)
    with open(path, 'w') as f:
        json.dump(doc, f)
    return path


def _fact(account: str, name: str, value: str, *, expires: str = '2026-10-07',
          found: str = '2026-10-05', scope: str = 'account', record_id: str | None = None) -> dict:
    row = {'scope': scope, 'account_id': account, 'domain': f'{account}.com', 'name': name,
           'value': value, 'source_url': '', 'found_at': found, 'expires_at': expires,
           'evidence': 'test'}
    if record_id:
        row['record_id'] = record_id
    return row


def _facts_doc(categories: dict[str, str], expires: str = '2026-10-07') -> dict:
    """An R1 file: listing_category always, listing_name for with_days and
    no_days, listing_days for with_days (the R5 rule)."""
    rows = []
    for acc, cat in categories.items():
        rows.append(_fact(acc, 'listing_category', cat, expires=expires))
        if cat in ('with_days', 'no_days'):
            rows.append(_fact(acc, 'listing_name', f'{acc} Unit 4B', expires=expires))
        if cat == 'with_days':
            rows.append(_fact(acc, 'listing_days', '75', expires=expires))
    return {'run_id': 'test', 'generated_at': '2026-10-05T18:00:00Z', 'facts': rows}


def test_parse_expiry_and_as_of() -> None:
    utc = timezone.utc
    check('a date is 00:00 UTC that day', facts.parse_expiry('2026-10-07'),
          datetime(2026, 10, 7, tzinfo=utc))
    check('an ISO datetime with Z', facts.parse_expiry('2026-10-07T18:00:00Z'),
          datetime(2026, 10, 7, 18, tzinfo=utc))
    check('a naive datetime reads UTC', facts.parse_expiry('2026-10-07T18:00:00'),
          datetime(2026, 10, 7, 18, tzinfo=utc))
    check('garbage is None', [facts.parse_expiry(v) for v in ('', 'soon', None, '2026-13-01')],
          [None] * 4)
    now = datetime(2026, 10, 5, 15, 30, tzinfo=utc)
    check('as_of: today is now', facts.as_of(date(2026, 10, 5), now), now)
    check('as_of: a past --date is still now, never earlier', facts.as_of(date(2026, 10, 3), now),
          now)
    check('as_of: a future --date is its midnight', facts.as_of(date(2026, 10, 7), now),
          datetime(2026, 10, 7, tzinfo=utc))


def test_load_filters_expiry_and_indexes_by_subject() -> None:
    when = datetime(2026, 10, 5, 12, tzinfo=timezone.utc)
    with tempfile.TemporaryDirectory() as tmp:
        first = _write(tmp, 'a.json', {'facts': [
            _fact('acct-1', 'listing_name', 'Old Name', found='2026-10-04'),
            _fact('acct-1', 'listing_days', '75', expires='2026-10-05'),          # expired at 00:00
            _fact('acct-1', 'listing_category', 'with_days', expires='2026-10-05T18:00:00Z'),
            _fact('acct-1', 'outreach_hook', 'saw your talk', scope='person', record_id='p-9'),
            {'scope': 'account', 'account_id': 'acct-1', 'name': 'listing_name', 'value': ''},
            'not an object',
        ]})
        second = _write(tmp, 'b.json', {'facts': [
            _fact('acct-1', 'listing_category', 'no_days', found='2026-10-05'),
            _fact('acct-1', 'listing_name', 'New Name', found='2026-10-05'),
        ]})
        index = facts.load([first, second], when)
        bad = _write(tmp, 'bad.json', {'nope': []})
        try:
            facts.load([bad], when)
            FAILURES.append('a file with no facts list did not raise')
        except ValueError:
            pass
    check('account facts by account_id; the later run wins a found_at tie',
          {k: f.value for k, f in index.account['acct-1'].items()},
          {'listing_name': 'New Name', 'listing_category': 'no_days'})
    check('person facts by record_id', index.person['p-9']['outreach_hook'].value, 'saw your talk')
    check('summary counts every row', {k: index.summary[k] for k in
                                       ('read', 'kept', 'superseded', 'expired', 'unreadable',
                                        'no_category')},
          {'read': 8, 'kept': 3, 'superseded': 2, 'expired': 1, 'unreadable': 2,
           'no_category': 0})


def _run(account: str, category: str, *, found: str, expires: str, name: str = '',
         days: str = '') -> dict:
    """One listing research result for one account, as R5 writes it."""
    rows = [_fact(account, 'listing_category', category, found=found, expires=expires)]
    if name:
        rows.append(_fact(account, 'listing_name', name, found=found, expires=expires))
    if days:
        rows.append(_fact(account, 'listing_days', days, found=found, expires=expires))
    return {'run_id': f'run-{found}', 'generated_at': f'{found}T18:00:00Z', 'facts': rows}


def test_load_takes_an_accounts_listing_facts_from_one_run() -> None:
    """Two runs never mix: the newest listing_category's file supplies every
    listing fact. Per-name merging paired one run's name with another's
    days, or kept a listing a newer `none` said was gone."""
    when = datetime(2026, 10, 5, 12, tzinfo=timezone.utc)
    rows = _chain_rows()
    chain = resolve_chain(rows[0], rows)[0]
    old = _run('acct-1', 'with_days', found='2026-10-04', expires='2026-10-06',
               name='221 Lime St', days='70')
    with tempfile.TemporaryDirectory() as tmp:
        old_path = _write(tmp, 'old.json', old)
        nodays = _write(tmp, 'new.json', _run('acct-1', 'no_days', found='2026-10-05',
                                              expires='2026-10-07', name='The Oaks Apartments'))
        none = _write(tmp, 'none.json', _run('acct-1', 'none', found='2026-10-05',
                                             expires='2026-10-07'))
        orphan = _write(tmp, 'orphan.json', {'facts': [
            _fact('acct-2', 'listing_name', 'No Category Rd'),
            _fact('acct-2', 'listing_days', '40'),
            _fact('acct-2', 'region', 'TX'),
        ]})
        mixed = facts.load([old_path, nodays], when)
        reverse = facts.load([nodays, old_path], when)
        gone = facts.load([old_path, none], when)
        no_cat = facts.load([orphan], when)

    def values(index, acc='acct-1'):
        return {k: f.value for k, f in index.account.get(acc, {}).items()}

    check('newer no_days run: its name, never the old run\'s days', values(mixed),
          {'listing_category': 'no_days', 'listing_name': 'The Oaks Apartments'})
    check('file order does not matter, found_at decides', values(reverse), values(mixed))
    got, _ = walk(_cand(account='acct-1'), chain,
                  {**mixed.account['acct-1'], L3_FIRST_NAME: Fact('Holly')})
    check('... so the walk lands on listing-named, not slow-listing with 70 days',
          (got.row.row, got.vars), (3, {'listing_name': 'The Oaks Apartments',
                                        L3_FIRST_NAME: 'Holly'}))
    check('the old run\'s rows are superseded', {k: mixed.summary[k] for k in
                                                ('kept', 'superseded')},
          {'kept': 2, 'superseded': 3})

    check('newer none run: the old listing is gone', values(gone), {'listing_category': 'none'})
    got, _ = walk(_cand(account='acct-1'), chain,
                  {**gone.account['acct-1'], L3_FIRST_NAME: Fact('Holly')})
    check('... so the walk lands on content', (got.row.row, got.vars), (6, {}))

    check('listing rows with no listing_category are skipped; other facts stay',
          values(no_cat, 'acct-2'), {'region': 'TX'})
    check('... counted no_category', {k: no_cat.summary[k] for k in
                                      ('read', 'kept', 'no_category')},
          {'read': 3, 'kept': 1, 'no_category': 2})


def test_old_tab_without_fallback_reads_blank() -> None:
    with open(os.path.join(_FIXTURES, 'campaigns_tab.json')) as f:
        ranges = json.load(f)
    rows = sheet.read_campaigns(sheet.FixtureSheet(ranges), provider='instantly')
    check('a tab without a Fallback column: every fallback blank', {r.fallback for r in rows}, {''})


# ------------------------------------------------------------- l3_first_name


def _person(rid: str, *, first: str | None = None, full: str = '', title: str = '') -> dict:
    name = {'full_name': full}
    if first is not None:
        name['first_name'] = first
    return {'id': {'record_id': rid},
            'values': {'name': [name], 'job_title': [{'value': title}] if title else []}}


def test_l3_first_name() -> None:
    hol = _person('p-2', first='Holly', full='Holly Leasing')
    hops = _person('p-1', full='Hope Ops')
    check('head of leasing wins over head of operations',
          fill.l3_first_name([(hops, 'Head of operations'), (hol, 'Head of leasing')], None),
          'Holly')
    check('head of operations when no head of leasing (first word of full_name)',
          fill.l3_first_name([(hops, 'Head of operations')], None), 'Hope')
    check('nobody -> the literal', fill.l3_first_name([], None), L3_FALLBACK_NAME)
    check('a head with no name at all is skipped',
          fill.l3_first_name([(_person('p-3'), 'Head of leasing')], None), L3_FALLBACK_NAME)
    rank = {'VP of Leasing': 0, 'Leasing Director': 1}
    a = _person('p-a', first='Ann', title='Leasing Director')
    b = _person('p-b', first='Bea', title='VP of Leasing')
    check('best by title priority, then record id',
          fill.l3_first_name([(a, 'Head of leasing'), (b, 'Head of leasing')],
                             lambda persona, title: rank[title]), 'Bea')
    gone = _person('p-g', first='Gus', title='VP of Leasing')
    gone['values']['email_verification'] = [{'option': {'title': 'Invalid'}}]
    dnc = _person('p-d', first='Dee', title='VP of Leasing')
    dnc['values']['do_not_contact'] = [{'value': True}]
    check('a head whose email bounced (likely left) or who is do-not-contact is never named',
          fill.l3_first_name([(gone, 'Head of leasing'), (dnc, 'Head of leasing'),
                              (hops, 'Head of operations')], None), 'Hope')


# ------------------------------------------------------------- routing keys


def test_with_people_writes_person_vars() -> None:
    def pick(rid, vars_, expire):
        return PersonPick(record_id=rid, account_id='a', name=rid, email='', verification='',
                          verified_on=None, slice='', function='Ops', level='L4', persona='C-suite',
                          employee_range='11-50', sub_niches=(), lane='sales',
                          tried_use_cases=frozenset(), person={}, company={}, campaign_row=2,
                          campaign_id=f'cid-{rid}', vars=vars_, vars_expire=expire)
    from .models import Routed
    routed = [Routed(pick('p1', {'listing_name': 'X', 'l3_first_name': 'H'}, '2026-10-07'),
                     ('cid-p1',), ('slow-listing',), ()),
              Routed(pick('p2', {'l3_first_name': 'H'}, None), ('cid-p2',), ('named',), ()),
              Routed(pick('p3', {}, None), ('cid-p3',), ('advice',), ())]
    dicts = [{'record_id': r.pick.record_id, 'channel': 'Email'} for r in routed]
    out = route.with_people({}, dicts, routed)
    check('person_vars: only routed picks with vars', out['person_vars'],
          {'p1': {'listing_name': 'X', 'l3_first_name': 'H'}, 'p2': {'l3_first_name': 'H'}})
    check('person_vars_expire: only picks with an expiring fact', out['person_vars_expire'],
          {'p1': '2026-10-07'})
    empty = route.with_people({}, [], [])
    check('both keys always present, {} when empty',
          (empty['person_vars'], empty['person_vars_expire']), ({}, {}))
    check('to_dict: vars always, vars_expire only when set',
          ('vars_expire' in routed[0].pick.to_dict(), 'vars_expire' in routed[2].pick.to_dict(),
           routed[2].pick.to_dict()['vars']), (True, False, {}))


# ------------------------------------------------------------- plan, end to end


def _alloc_ranges() -> dict:
    return copy.deepcopy(sheet.FixtureSheet.from_dir(_ALLOC).ranges)


_NOON = datetime(2026, 10, 5, 12, tzinfo=timezone.utc)


def _plan(*, facts_docs=None, ranges=None, what_if_live: bool = False,
          facts_now: datetime = _NOON) -> tuple:
    """`run.plan` over the allocation fixture with stubbed persona/rank
    functions, facts judged at `facts_now` (never the clock); returns
    (report, plan_doc, routing, facts_needed)."""
    saved = (run.fill.load_persona_fn, run.fill.load_rank_fn, os.environ.get('SENDING_PROVIDER'))
    run.fill.load_persona_fn = lambda: (_fake_persona_fn, 'test-stub')
    run.fill.load_rank_fn = lambda: (None, 'test stub')
    os.environ['SENDING_PROVIDER'] = 'smartlead'
    try:
        with tempfile.TemporaryDirectory() as tmp:
            paths = [_write(tmp, f'facts-{i}.json', d) for i, d in enumerate(facts_docs or [])]
            report = run.plan(attio=cli._FixtureAttio(_ALLOC),
                              sheet=sheet.FixtureSheet(ranges or _alloc_ranges()),
                              today=_OCT5, accounts=25, out_dir=tmp, report_dir=tmp,
                              label='chain', what_if_live=what_if_live,
                              facts_paths=paths or None, facts_now=facts_now)
            docs = []
            for key in ('plan', 'routing', 'facts_needed'):
                with open(report['artifacts'][key]) as f:
                    docs.append(json.load(f))
            check('facts-needed file name', os.path.basename(report['artifacts']['facts_needed']),
                  '2026-10-05-chain-facts-needed.json')
    finally:
        run.fill.load_persona_fn, run.fill.load_rank_fn = saved[0], saved[1]
        if saved[2] is None:
            os.environ.pop('SENDING_PROVIDER', None)
        else:
            os.environ['SENDING_PROVIDER'] = saved[2]
    check_true('plan balanced', report.get('balanced'), report.get('unbalanced'))
    return (report, *docs)


def _fill(report: dict) -> dict:
    return next(s for s in report['stages'] if s['name'] == 'fill')


def _flags(report: dict, reason: str) -> dict:
    return {f['id']: f['detail'] for f in _fill(report)['flags'] if f['reason'] == reason}


def test_plan_without_facts_is_facts_pending_and_writes_facts_needed() -> None:
    report, plan_doc, routing, needed = _plan()
    picks = {p['record_id']: p for p in plan_doc['picks']}
    check('no facts: picks keep their heads', {k: p['campaign_row'] for k, p in picks.items()},
          {'p-ceo': 2, 'p-hol': 3, 'p2-hops': 3, 'p2-agent': 5})
    check('facts_pending: picks whose chain needs listing facts',
          sorted(_flags(report, 'fill:facts_pending')), ['p-ceo', 'p-hol', 'p2-hops'])
    check('no walk, nobody fell back', _flags(report, 'fill:fell_back'), {})
    check('picked accounts, in batch order', [a['record_id'] for a in plan_doc['accounts']],
          ['acct-a2', 'acct-a1', 'acct-a4'])
    check('facts-needed: head-allotted accounts (batch order), their chains\' listing names', needed, [
        {'account_id': 'acct-a2', 'domain': 'betaprops.com', 'names': ['listing_name']},
        {'account_id': 'acct-a1', 'domain': 'acme-pm.com', 'names': ['listing_name', 'listing_days']},
    ])
    check('report: facts off, facts_needed counted',
          (report['report']['facts'], report['report']['facts_needed']), (None, 2))
    check('routing: person_vars present and empty', (routing['person_vars'],
                                                     routing['person_vars_expire']), ({}, {}))
    check('report: no bad fallbacks on the fixture', report['report']['campaign_rows_bad_fallback'],
          [])


def test_plan_with_facts_walks_each_chain() -> None:
    """acct-a1 listing with days: p-ceo stays on the head; p-hol (L3 row 3,
    listing_name) fits. acct-a2 no days: p2-hops fits row 3 on the name."""
    report, plan_doc, routing, needed = _plan(
        facts_docs=[_facts_doc({'acct-a1': 'with_days', 'acct-a2': 'no_days'})])
    picks = {p['record_id']: p for p in plan_doc['picks']}
    check('with days: p-ceo keeps the head row', (picks['p-ceo']['campaign_row'],
                                                 picks['p-ceo']['campaign_ids']),
          (2, ['cid-l4-sales']))
    check('p-ceo vars: listing facts + the account\'s head of leasing', picks['p-ceo']['vars'],
          {'listing_name': 'acct-a1 Unit 4B', 'listing_days': '75', 'l3_first_name': 'Holly'})
    check('p-ceo vars_expire', picks['p-ceo'].get('vars_expire'), '2026-10-07')
    check('l3_first_name per account (acct-a4 has nobody: the literal)',
          plan_doc['allocation']['l3_first_name'],
          {'acct-a1': 'Holly', 'acct-a2': 'Hal', 'acct-a4': 'someone on your team'})
    check('routing person_vars = the routed picks with vars', routing['person_vars'], {
        'p-ceo': picks['p-ceo']['vars'], 'p-hol': {'listing_name': 'acct-a1 Unit 4B'},
        'p2-hops': {'listing_name': 'acct-a2 Unit 4B'}})
    check('routing person_vars_expire', routing['person_vars_expire'],
          {'p-ceo': '2026-10-07', 'p-hol': '2026-10-07', 'p2-hops': '2026-10-07'})
    check('with facts: nothing pending', _flags(report, 'fill:facts_pending'), {})
    check('facts-needed is the same list with or without facts', [n['account_id'] for n in needed],
          ['acct-a2', 'acct-a1'])
    check('report: facts summary', {k: report['report']['facts'][k] for k in ('kept', 'expired')},
          {'kept': 5, 'expired': 0})


def test_plan_no_days_falls_back_to_listing_named() -> None:
    report, plan_doc, routing, _ = _plan(facts_docs=[_facts_doc({'acct-a1': 'no_days'})])
    picks = {p['record_id']: p for p in plan_doc['picks']}
    check('no days: p-ceo lands on row 14 listing-named', (picks['p-ceo']['campaign_row'],
                                                          picks['p-ceo']['head_row'],
                                                          picks['p-ceo']['campaign_ids']),
          (14, 2, ['cid-l4-named']))
    check('fell_back flag names head -> row', _flags(report, 'fill:fell_back'),
          {'p-ceo': 'sales/Leasing/L4/C-suite/11-250/leasing-service -> '
                    'sales/Leasing/L4/C-suite/11-250/listing-named'})
    check('p-ceo vars: name, no days', picks['p-ceo']['vars'],
          {'listing_name': 'acct-a1 Unit 4B', 'l3_first_name': 'Holly'})
    check('routing pins p-ceo to the landing row', routing['person_campaign']['p-ceo'],
          'cid-l4-named')
    check('acct-a2 was not researched: p2-hops keeps its head row 3, never fill:no_row_fits',
          (picks['p2-hops']['campaign_row'], picks['p2-hops']['vars'],
           {s['id']: s['reason'] for s in _fill(report)['stopped']}.get('p2-hops')),
          (3, {}, None))
    check('... flagged facts_pending, naming the account', _flags(report, 'fill:facts_pending'),
          {'p2-hops': 'row 3 sales/Leasing/L3/Head/11-250/slow-listing: no unexpired '
                      'listing_category for acct-a2, the chain was not walked'})
    check('... and not in person_vars (dispatch holds it for listing_name)',
          'p2-hops' in routing['person_vars'], False)


def test_plan_no_listing_falls_back_to_content() -> None:
    """acct-a1 researched `none` sends p-ceo to the content row."""
    report, plan_doc, routing, _ = _plan(facts_docs=[_facts_doc({'acct-a1': 'none'})])
    picks = {p['record_id']: p for p in plan_doc['picks']}
    check('none: p-ceo lands on content row 9', (picks['p-ceo']['campaign_row'],
                                                picks['p-ceo']['campaign_ids']),
          (9, ['cid-l4-content']))
    check('none: content needs no walk fact', (picks['p-ceo']['vars'],
                                              'vars_expire' in picks['p-ceo']), ({}, False))
    check('none: p-ceo absent from person_vars', 'p-ceo' in routing['person_vars'], False)
    stops = {s['id']: (s['reason'], s['detail']) for s in _fill(report)['stopped']}
    check('none: p-hol (row 3, no fallback) fits no row', stops['p-hol'][0], 'fill:no_row_fits')
    check_true('none: the stop names the missing fact', 'missing listing_name' in stops['p-hol'][1],
               stops['p-hol'][1])


def test_plan_expired_facts_keep_the_head() -> None:
    """Expired facts do not exist, so the account reads as not researched
    (not as `none`): p-ceo and p-hol keep their heads, facts_pending. Also
    the clock: a plan for a past `--date` judges facts at the real time,
    so facts that expired since then are gone (they used to count as valid
    at 00:00 on `--date` and route the pick with stale vars)."""
    cases = (('expired at --date', _facts_doc({'acct-a1': 'with_days'}, expires='2026-10-05'), _NOON),
             ('expired since --date', _facts_doc({'acct-a1': 'with_days'}),
              datetime(2026, 10, 7, 10, tzinfo=timezone.utc)))
    for label, doc, now in cases:
        report, plan_doc, routing, _ = _plan(facts_docs=[doc], facts_now=now)
        picks = {p['record_id']: p for p in plan_doc['picks']}
        check(f'{label}: p-ceo and p-hol keep their heads, no vars',
              {k: (picks[k]['campaign_row'], picks[k]['vars']) for k in ('p-ceo', 'p-hol')},
              {'p-ceo': (2, {}), 'p-hol': (3, {})})
        check(f'{label}: flagged facts_pending', sorted(_flags(report, 'fill:facts_pending')),
              ['p-ceo', 'p-hol', 'p2-hops'])
        check(f'{label}: nothing stopped fill:no_row_fits',
              [s['id'] for s in _fill(report)['stopped'] if s['reason'] == 'fill:no_row_fits'], [])
        check(f'{label}: no stale vars or expiry reach routing',
              (routing['person_vars'], routing['person_vars_expire']), ({}, {}))
        check(f'{label}: the facts summary counts them expired',
              (report['report']['facts']['expired'], report['report']['facts']['as_of']),
              (3, now.isoformat()))


def test_plan_lists_a_bad_fallback() -> None:
    ranges = _alloc_ranges()
    grid = ranges[sheet.CAMPAIGNS_RANGE]
    col = grid[0].index('Fallback')
    grid[-1][col] = 'content/Leasing/L4/C-suite/11-250/gone'
    report, plan_doc, _routing, _ = _plan(ranges=ranges,
                                         facts_docs=[_facts_doc({'acct-a1': 'none'})])
    check('report lists the bad link', [(b['row'], b['fallback'])
                                        for b in report['report']['campaign_rows_bad_fallback']],
          [(14, 'content/Leasing/L4/C-suite/11-250/gone')])
    stops = {s['id']: s['reason'] for s in _fill(report)['stopped']}
    check('the chain ends at row 14: p-ceo with no listing fits no row', stops.get('p-ceo'),
          'fill:no_row_fits')


def test_reasons_declare_the_new_codes() -> None:
    check('fill:no_row_fits sits after the caps, before the Planning hold',
          reasons.FILL_PRECEDENCE[reasons.FILL_PRECEDENCE.index('fill:no_row_fits') - 1:
                                  reasons.FILL_PRECEDENCE.index('fill:no_row_fits') + 2],
          ('fill:account_cap', 'fill:no_row_fits', 'fill:held_planning'))
    check('the two flags are declared', {'fill:fell_back', 'fill:facts_pending'}
          <= reasons.FLAGS['fill'], True)


TESTS = [
    test_resolve_chain_follows_fallbacks,
    test_bad_fallback_ends_the_chain_never_crashes,
    test_walk_lands_on_the_first_row_whose_facts_exist,
    test_walk_skips_a_received_copy_angle,
    test_walk_no_row_fits,
    test_allocate_walks_and_holds_on_the_landing_row,
    test_allocate_without_facts_keeps_the_head,
    test_allocate_an_unresearched_account_keeps_its_head,
    test_parse_expiry_and_as_of,
    test_load_filters_expiry_and_indexes_by_subject,
    test_load_takes_an_accounts_listing_facts_from_one_run,
    test_old_tab_without_fallback_reads_blank,
    test_l3_first_name,
    test_with_people_writes_person_vars,
    test_plan_without_facts_is_facts_pending_and_writes_facts_needed,
    test_plan_with_facts_walks_each_chain,
    test_plan_no_days_falls_back_to_listing_named,
    test_plan_no_listing_falls_back_to_content,
    test_plan_expired_facts_keep_the_head,
    test_plan_lists_a_bad_fallback,
    test_reasons_declare_the_new_codes,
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
        print(f"{len(FAILURES)} FAILURE(S):")
        for f in FAILURES:
            print(f"- {f}")
        return 1
    print(f"all {len(TESTS)} chain-walk tests passed")
    return 0


if __name__ == '__main__':
    sys.exit(main())
