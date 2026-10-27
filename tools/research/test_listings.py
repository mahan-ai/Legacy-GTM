"""
Tests for the listing researcher (listings.py, R5) and the facts file
(facts.py, R1). Fixtures in fixtures/listings/ are real research from the
50-account test on 2026-10-05 (context/research/data/listing-dom-50-raw/ and
the second-source run for Blair, Pioneer and Oak Ranch), converted to the
response shape, plus one malformed account and one missing account. All five
with_days fixtures are 74-158 days, so the 70-day rule makes them none in
LST-4; LST-6 and LST-11 use copies re-aged under 70 days (aged()) to keep
the days-signal and downgrade coverage. Every fixture listing is a home or
apartment community, so each carries "residential": true; LST-13 covers a
commercial listing and an undated listing not confirmed live (bug sweep
2026-10-09, bug 8).

    python3 -m tools.research.test_listings

No network (sockets are patched to raise). No writes outside
tempfile.TemporaryDirectory().
"""
from __future__ import annotations

import copy
import json
import os
import socket
import sys
import tempfile
from contextlib import contextmanager
from datetime import date, timedelta

from . import facts as facts_mod
from . import listings
from . import state as state_mod
from .reasons import FLAGS, REASONS

FIX = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'fixtures', 'listings')
TODAY = '2026-10-05'
FAILURES: list[str] = []

TX = '91c0a3a3-8be5-453a-b114-c5c06ecd4da5'
BLAIR = '7f0538cd-c73e-4719-87be-a3c24cc2650e'
PIONEER = '70e23bb2-af5f-4f63-bc21-9b1af5a3dbdf'
AHF = '9bdd9aaf-cba3-4216-a0e4-b45cbe55c229'
JHL = '65ab1cee-7179-47d0-a2bc-fd2551fc6bdb'
OAK = 'e52bc31a-d506-4808-8be2-a9e9fdd325ff'
APEX = '505db713-cffe-46c8-a536-ecee846ebd53'
ADAPT = '788f39ba-fb49-4a28-9b3d-68d51818ab4d'
CCL = 'cc2c1b07-9756-4ce8-80c3-555f8fb4b5ee'


def check(label: str, got, want) -> None:
    if got != want:
        FAILURES.append(f'{label}: got {got!r}, want {want!r}')


def raises(fn) -> Exception | None:
    try:
        fn()
    except Exception as e:  # noqa: BLE001 - the test wants any exception
        return e
    return None


@contextmanager
def no_network():
    def boom(*a, **k):
        raise AssertionError('network call attempted')
    saved = (socket.socket.connect, socket.create_connection)
    socket.socket.connect = boom
    socket.create_connection = boom
    try:
        yield
    finally:
        socket.socket.connect, socket.create_connection = saved


def fixture(name: str) -> str:
    return os.path.join(FIX, name)


def response_obj(batch_file: str, account_id: str) -> dict:
    with open(fixture(batch_file)) as f:
        data = json.load(f)
    return copy.deepcopy(next(a for a in data['accounts'] if a['account_id'] == account_id))


def days_ago(n: int) -> str:
    return (date.fromisoformat(TODAY) - timedelta(days=n)).isoformat()


def aged(obj: dict, days: int) -> dict:
    """obj with its listing moved to `days` old, listed_date kept consistent
    (a fixture without a date, like Zumper's count, stays without one)."""
    obj['listing']['days'] = days
    if obj['listing'].get('listed_date'):
        obj['listing']['listed_date'] = days_ago(days)
    return obj


def stage_of(report: dict) -> dict:
    return next(s for s in report['stages'] if s['name'] == listings.STAGE)


def stops(report: dict) -> dict[str, str]:
    return {s['id']: s['reason'] for s in stage_of(report)['stopped']}


def by_name(facts: list[dict], account_id: str) -> dict[str, dict]:
    return {f['name']: f for f in facts if f['account_id'] == account_id}


# ------------------------------------------------------------------ LST-1

def test_load_accounts() -> None:
    rows = listings.load_accounts(fixture('accounts.csv'))
    check('LST-1 csv rows', len(rows), 9)
    check('LST-1 csv first row', rows[0], {'account_id': TX, 'domain': 'texasbmg.com',
                                           'name': 'Bay Property Management Group Austin',
                                           'names': None})
    rows = listings.load_accounts(fixture('facts-needed.json'))
    check('LST-1 facts-needed rows', len(rows), 5)
    check('LST-1 facts-needed names kept', rows[2]['names'], ['l3_first_name'])
    check('LST-1 facts-needed has no firm name', rows[0]['name'], '')
    with tempfile.TemporaryDirectory() as tmp:
        plan = os.path.join(tmp, 'plan.json')
        with open(plan, 'w') as f:
            json.dump({'date': TODAY, 'accounts': [
                {'record_id': 'r1', 'name': 'Firm', 'domain': 'https://www.Firm.com/about'}]}, f)
        rows = listings.load_accounts(plan)
    check('LST-1 plan JSON row', rows, [{'account_id': 'r1', 'domain': 'firm.com',
                                         'name': 'Firm', 'names': None}])


# ------------------------------------------------------------------ LST-2

def test_prepare_csv() -> None:
    with tempfile.TemporaryDirectory() as tmp, no_network():
        res = listings.prepare(fixture('accounts.csv'), 'fx', TODAY, root=tmp)
        run = res['run']
        check('LST-2 two prompts for nine accounts', len(res['prompts']), 2)
        check('LST-2 prompt paths', [os.path.basename(p) for p in res['prompts']],
              ['listings-01.md', 'listings-02.md'])
        text = open(res['prompts'][0]).read()
        for needle in (run.response_path('listings', 1), TX, 'texasbmg.com',
                       'exactly 5 entries', 'Listed for rent', 'ZIP', 'never'.upper(),
                       'Zumper', 'HotPads', 'select:mcp__claude_ai_Exa__web_fetch_exa',
                       'mcp__exa__', 'name collisions', '"batch": 1',
                       'the 2-bed at Hillcrest Apartments', f'Today is {TODAY}',
                       # the 70-day rule, numbers tied to the constants decide() enforces
                       f'UNDER {listings.MAX_DAYS} days', 'abandoned or unleasable',
                       'not even by name', f'{listings.MIN_DAYS} to {listings.MAX_DAYS - 1} days',
                       f'under {listings.MAX_DAYS} days, and how many days',
                       # bug 8: residential is asked for, undated listings need a confirmed live
                       '"residential": true', '`residential`: required, true or false',
                       'office, retail, medical, industrial',
                       'An address listing with no `listed_date` is only used when this is true'):
            check(f'LST-2 prompt 1 contains {needle!r}', needle in text, True)
        # cost research 2026-10-24: the text budget, same numbers as .cursor/agents/batch-listings.md
        for needle in (f'at most {listings.EXA_BUDGET} Exa calls per firm',
                       f'maxCharacters at most {listings.PAGE_CHARS} per URL',
                       'read the highlights', 'Never fetch the same URL twice',
                       'Check up to 12 of the oldest-looking listings', 'batches of 6-8 URLs'):
            check(f'LST-2 prompt 1 contains {needle!r}', needle in text, True)
        check('LST-2 defaults: 12 calls (above the measured 8.7/firm), 6000 chars, lean on',
              (listings.EXA_BUDGET, listings.PAGE_CHARS, listings.LEAN), (12, 6000, True))
        check('LST-2 no placeholder left', any(x in text for x in ('__EXA__', '__LEAN__', '__CHARS__')), False)
        old = listings.method_text(exa=6, lean=False)
        check('LST-2 LISTINGS_LEAN=0 drops the text rules', ('Page text' in old, 'at most 6 Exa calls per firm' in old),
              (False, True))
        agent = open(os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..',
                                  '.cursor', 'agents', 'batch-listings.md')).read()
        check('LST-2 the Cursor agent file says the same numbers',
              (f'At most {listings.EXA_BUDGET} Exa calls per account' in agent,
               f'maxCharacters\n  at most {listings.PAGE_CHARS} per URL' in agent), (True, True))
        check('LST-2 step 6 no longer says pick the oldest, full stop',
              '**Pick the oldest attributable live listing**' in text, False)
        text2 = open(res['prompts'][1]).read()
        check('LST-2 prompt 2 names its own response path',
              run.response_path('listings', 2) in text2, True)
        check('LST-2 prompt 2 has 4 firms', 'exactly 4 entries' in text2, True)
        st = run.load()
        check('LST-2 state kind', st['kind'], 'listings')
        check('LST-2 state today', st['today'], TODAY)
        check('LST-2 batches', [len(b) for b in st['batches']['listings']], [5, 4])
        stg = stage_of(res['report'])
        check('LST-2 ledger arrived', stg['arrived'], 9)
        check('LST-2 ledger passed', stg['passed'], 9)
        check('LST-2 balanced', res['report']['balanced'], True)
        check('LST-2 report written beside the run', os.path.dirname(res['report_path']), tmp)
        check('LST-2 report name', os.path.basename(res['report_path']).endswith(
            '-fx-listings-prepare.json'), True)


# ------------------------------------------------------------------ LST-3

def test_prepare_facts_needed() -> None:
    with tempfile.TemporaryDirectory() as tmp, no_network():
        res = listings.prepare(fixture('facts-needed.json'), 'fn', TODAY, root=tmp)
        stg = stage_of(res['report'])
        check('LST-3 arrived', stg['arrived'], 5)
        check('LST-3 passed', stg['passed'], 2)
        check('LST-3 stops', stops(res['report']), {
            JHL: 'listings:not_needed',
            f'{TX}@row-4': 'listings:duplicate',
            'row-5': 'listings:bad_input'})
        check('LST-3 balanced', res['report']['balanced'], True)
        text = open(res['prompts'][0]).read()
        check('LST-3 missing name asks the researcher to find it',
              'find it from the domain' in text, True)
        check('LST-3 not_needed account is not prompted', JHL in text, False)

        res2 = listings.ingest(res['run'], [], root=tmp)
        stg2 = stage_of(res2['report'])
        check('LST-3 ingest carries prepare stops (arrived)', stg2['arrived'], 5)
        check('LST-3 ingest stops', sorted(stops(res2['report']).values()),
              sorted(['listings:not_needed', 'listings:duplicate', 'listings:bad_input',
                      'listings:no_response', 'listings:no_response']))
        check('LST-3 ingest balanced', res2['report']['balanced'], True)
        check('LST-3 empty facts file still written', facts_mod.load_facts(res2['facts_path']), [])


# ------------------------------------------------------------------ LST-4

def test_ingest_fixtures() -> None:
    with tempfile.TemporaryDirectory() as tmp, no_network():
        prep = listings.prepare(fixture('accounts.csv'), 'fx', TODAY, root=tmp)
        res = listings.ingest(prep['run'].run_id,
                              [fixture('listings-01.json'), fixture('listings-02.json')], root=tmp)
        check('LST-4 no error', res['error'], None)
        stg = stage_of(res['report'])
        check('LST-4 arrived', stg['arrived'], 9)
        check('LST-4 passed', stg['passed'], 7)
        check('LST-4 stops', stops(res['report']),
              {ADAPT: 'listings:bad_shape', CCL: 'listings:no_response'})
        check('LST-4 arrived = passed + stopped',
              stg['arrived'], stg['passed'] + len(stg['stopped']))
        check('LST-4 balanced', res['report']['balanced'], True)
        old = [TX, BLAIR, PIONEER, OAK, APEX]  # the five with_days fixtures, 74-158 days
        check('LST-4 flags: the five 70+ day listings are too_old',
              sorted((f['id'], f['reason']) for f in stg['flags']),
              sorted((a, 'listings:too_old') for a in old))
        check('LST-4 facts path', os.path.basename(res['facts_path']),
              f"{prep['run'].run_id}-facts.json")

        facts = facts_mod.load_facts(res['facts_path'])
        check('LST-4 facts count (6 none x1, 1 no_days x2)', len(facts), 8)
        cats = {f['account_id']: f['value'] for f in facts if f['name'] == 'listing_category'}
        check('LST-4 categories', cats, {TX: 'none', BLAIR: 'none', PIONEER: 'none',
                                         OAK: 'none', APEX: 'none', AHF: 'no_days',
                                         JHL: 'none'})
        for aid in old:
            check(f'LST-4 too_old {aid[:8]}: category only, no name or days',
                  sorted(by_name(facts, aid)), ['listing_category'])
        tx = by_name(facts, TX)
        check('LST-4 too_old noted in category evidence',
              '[researcher said with_days; 75 days is 70 or more: may be abandoned, never used]'
              in tx['listing_category']['evidence'], True)
        check('LST-4 category is derived (no url)', tx['listing_category']['source_url'], '')
        check('LST-4 domain carried from the accounts file',
              tx['listing_category']['domain'], 'texasbmg.com')
        ahf = by_name(facts, AHF)
        check('LST-4 community: name only', sorted(ahf), ['listing_category', 'listing_name'])
        check('LST-4 community name', ahf['listing_name']['value'], 'Tall Timbers Apartments')
        check('LST-4 none: category only', sorted(by_name(facts, JHL)), ['listing_category'])
        rep = res['report']['report']
        check('LST-4 report by_category', rep['by_category'],
              {'with_days': 0, 'no_days': 1, 'none': 6})
        check('LST-4 report rows keep the claim',
              {r['account_id']: (r['claimed'], r['flags']) for r in rep['accounts']}[OAK],
              ('with_days', ['listings:too_old']))
        check('LST-4 stopped rows keep detail',
              all(s['detail'] for s in stage_of(res['report'])['stopped']), True)
        check('LST-4 report name', os.path.basename(res['report_path']).endswith(
            '-fx-listings-ingest.json'), True)


# ------------------------------------------------------------------ LST-5

def test_bad_files() -> None:
    with tempfile.TemporaryDirectory() as tmp, no_network():
        prep = listings.prepare(fixture('accounts.csv'), 'bad', TODAY, root=tmp)
        run = prep['run']
        broken = run.response_path('listings', 1)
        with open(broken, 'w') as f:
            f.write('{"batch": 1, "accounts": [ oops')
        res = listings.ingest(run, [broken], root=tmp)
        st = stops(res['report'])
        check('LST-5 unparseable batch 1 -> bad_shape x5',
              sorted(k for k, v in st.items() if v == 'listings:bad_shape'),
              sorted([TX, BLAIR, PIONEER, AHF, JHL]))
        check('LST-5 batch 2 never supplied -> no_response x4',
              sorted(k for k, v in st.items() if v == 'listings:no_response'),
              sorted([OAK, APEX, ADAPT, CCL]))
        check('LST-5 balanced', res['report']['balanced'], True)
        check('LST-5 file error recorded', len(res['report']['report']['file_errors']), 1)

        # Conflicting answers for one account -> bad_shape; identical repeats are fine.
        a = response_obj('listings-01.json', TX)
        b = copy.deepcopy(a)
        b['listing']['name'] = '1 Other St'
        p1 = os.path.join(tmp, 'x-01.json')
        p2 = os.path.join(tmp, 'x-02.json')
        json.dump({'batch': 1, 'accounts': [a]}, open(p1, 'w'))
        json.dump({'batch': 2, 'accounts': [b, {'domain': 'no-id.com'}]}, open(p2, 'w'))
        res = listings.ingest(run, [p1, p2], root=tmp)
        check('LST-5 conflicting answers -> bad_shape', stops(res['report'])[TX],
              'listings:bad_shape')
        check('LST-5 object without account_id counted',
              res['report']['report']['objects_without_account_id'], 1)
        json.dump({'batch': 2, 'accounts': [a]}, open(p2, 'w'))
        res = listings.ingest(run, [p1, p2], root=tmp)
        check('LST-5 identical repeat passes', TX in stops(res['report']), False)


# ------------------------------------------------------------------ LST-6

def _decide(obj: dict) -> dict:
    return listings.decide(obj, today=TODAY, account_id=obj['account_id'],
                           domain=obj.get('domain', ''))


def _flags(out: dict) -> list[str]:
    return [c for c, _ in out['flags']]


def test_downgrades() -> None:
    # TX is 75 days as researched; re-aged to 44 so each case below tests its
    # own downgrade, not the 70-day rule (LST-12).
    base = aged(response_obj('listings-01.json', TX), 44)

    o = copy.deepcopy(base)
    o['listing']['days_signal'] = None
    out = _decide(o)
    check('LST-6 no days_signal -> no_days', out['category'], 'no_days')
    check('LST-6 no days_signal flag', _flags(out), ['listings:unsupported_days'])
    check('LST-6 no_days writes name, no days',
          sorted(f['name'] for f in out['facts']), ['listing_category', 'listing_name'])
    check('LST-6 downgrade noted in evidence',
          'researcher said with_days' in out['facts'][0]['evidence'], True)

    o = copy.deepcopy(base)
    o['listing'].update(days=12, listed_date='2026-09-23')
    out = _decide(o)
    check('LST-6 under 30 days -> no_days', (out['category'], _flags(out)),
          ('no_days', ['listings:unsupported_days']))

    o = copy.deepcopy(base)
    o['listing']['source_url'] = ''
    out = _decide(o)
    check('LST-6 no source_url -> no_days', out['category'], 'no_days')
    check('LST-6 name falls back to the feed url', out['facts'][1]['source_url'],
          'https://baymanagementgroupaustin.appfolio.com/listings')

    o = response_obj('listings-01.json', AHF)
    o['category'] = 'with_days'
    o['listing'].update(days=40, days_signal='other', listed_date=None)
    out = _decide(o)
    check('LST-6 apartment-community with_days -> no_days',
          (out['category'], _flags(out)), ('no_days', ['listings:unsupported_days']))

    o = aged(response_obj('listings-01.json', BLAIR), 45)
    o['listing']['attribution'] = ''
    out = _decide(o)
    check('LST-6 unattributed with a name -> no_days',
          (out['category'], _flags(out)), ('no_days', ['listings:unattributed']))

    o = copy.deepcopy(base)
    o['listing'].update(attribution='', name='')
    out = _decide(o)
    check('LST-6 unattributed without a name -> none',
          (out['category'], _flags(out)), ('none', ['listings:unattributed']))
    check('LST-6 none writes category only', [f['name'] for f in out['facts']],
          ['listing_category'])

    o = copy.deepcopy(base)
    o['listing']['still_live_on_feed'] = False
    out = _decide(o)
    check('LST-6 not live -> none', (out['category'], _flags(out)),
          ('none', ['listings:not_live']))

    o = copy.deepcopy(base)
    o['listing']['name'] = ''
    out = _decide(o)
    check('LST-6 no name -> none', (out['category'], _flags(out)),
          ('none', ['listings:no_name']))

    o = response_obj('listings-01.json', AHF)
    o['listing']['source_url'] = ''
    out = _decide(o)
    check('LST-6 no url anywhere -> none', (out['category'], _flags(out)),
          ('none', ['listings:no_source']))

    o = copy.deepcopy(base)
    o['listing']['days'] = 50
    out = _decide(o)
    check('LST-6 days recomputed from listed_date', out['facts'][2]['value'], '44')
    check('LST-6 days_recomputed flag', _flags(out), ['listings:days_recomputed'])

    o = copy.deepcopy(base)
    o['listing']['days'] = '75'
    check('LST-6 digit-string days accepted', listings.shape_error(o), None)
    o['listing']['days'] = 'seventy'
    check('LST-6 non-integer days is bad shape',
          (listings.shape_error(o) or '').startswith('listing.days'), True)
    o = copy.deepcopy(base)
    o['listing'] = None
    check('LST-6 with_days without listing is bad shape',
          listings.shape_error(o) is not None, True)
    o['category'] = 'none'
    check('LST-6 none without listing is fine', listings.shape_error(o), None)

    for out in map(_decide, (base, response_obj('listings-01.json', AHF),
                             response_obj('listings-01.json', JHL))):
        for i, f in enumerate(out['facts']):
            facts_mod.validate_fact(f, f'LST-6 fact {i}')  # raises on a bad fact


# ------------------------------------------------------------------ LST-7

def _fact(**kw) -> dict:
    f = {'scope': 'account', 'account_id': 'A', 'domain': 'a.com', 'name': 'listing_name',
         'value': '1 Main St', 'source_url': 'https://x.test/1', 'found_at': '2026-10-05',
         'expires_at': '2026-10-07', 'evidence': ''}
    f.update(kw)
    return f


def test_facts_for() -> None:
    facts = [
        _fact(),
        _fact(name='listing_category', value='no_days', source_url=''),
        _fact(name='listing_days', value='75', expires_at='2026-10-04'),
        _fact(account_id='B', value='9 Elm St'),
        _fact(scope='person', record_id='P1', name='hook', value='p1 hook'),
        _fact(scope='person', record_id='P1', name='listing_name', value='person wins'),
        _fact(scope='person', record_id='P2', name='hook', value='p2 hook'),
    ]
    check('LST-7 account facts, expired one dropped',
          facts_mod.facts_for(facts, account_id='A', today='2026-10-05'),
          {'listing_name': '1 Main St', 'listing_category': 'no_days'})
    check('LST-7 dead on its expires_at date (valid while today < expires_at)',
          facts_mod.facts_for(facts, account_id='A', today='2026-10-07'), {})
    check('LST-7 everything gone after expiry',
          facts_mod.facts_for(facts, account_id='A', today='2026-10-08'), {})
    check('LST-7 person facts added, person wins a clash',
          facts_mod.facts_for(facts, account_id='A', record_id='P1', today='2026-10-05'),
          {'listing_name': 'person wins', 'listing_category': 'no_days', 'hook': 'p1 hook'})
    check('LST-7 no listing_category -> no listing set (planner holds)',
          facts_mod.facts_for(facts, account_id='B', today='2026-10-05'), {})
    later_name_only = facts + [_fact(found_at='2026-10-06', expires_at='2026-10-08', value='newer')]
    check('LST-7 a later listing_name without its own category is not mixed in',
          facts_mod.facts_for(later_name_only, account_id='A', today='2026-10-06')['listing_name'],
          '1 Main St')
    later_run = facts + [
        _fact(found_at='2026-10-06', expires_at='2026-10-08', value='newer'),
        _fact(found_at='2026-10-06', expires_at='2026-10-08', name='listing_category',
              value='with_days', source_url=''),
        _fact(found_at='2026-10-06', expires_at='2026-10-08', name='listing_days', value='40'),
        _fact(name='listing_days', value='99', found_at='2026-10-05', expires_at='2026-10-08'),
    ]
    check('LST-7 the latest category decides the whole listing set',
          facts_mod.facts_for(later_run, account_id='A', today='2026-10-06'),
          {'listing_name': 'newer', 'listing_category': 'with_days', 'listing_days': '40'})
    import tempfile, json as _json
    with tempfile.TemporaryDirectory() as tmp:
        a = facts_mod.write_facts(os.path.join(tmp, 'a-facts.json'), 'run-a', [
            _fact(found_at='2026-10-05', expires_at='2026-10-07', value='old st'),
            _fact(found_at='2026-10-05', expires_at='2026-10-07', name='listing_category',
                  value='with_days', source_url=''),
            _fact(found_at='2026-10-05', expires_at='2026-10-07', name='listing_days', value='75')])
        b = facts_mod.write_facts(os.path.join(tmp, 'b-facts.json'), 'run-b', [
            _fact(found_at='2026-10-06', expires_at='2026-10-08', value='new st'),
            _fact(found_at='2026-10-06', expires_at='2026-10-08', name='listing_category',
                  value='no_days', source_url='')])
        check('LST-7 facts_for_files takes the listing set from one run only',
              facts_mod.facts_for_files([a, b], account_id='A', today='2026-10-06'),
              {'listing_name': 'new st', 'listing_category': 'no_days'})
    check('LST-7 bad today raises',
          raises(lambda: facts_mod.facts_for(facts, account_id='A', today='10/05/2026'))
          is not None, True)
    check('LST-7 ACCOUNT_FACT_NAMES exact', facts_mod.ACCOUNT_FACT_NAMES,
          ('listing_category', 'listing_name', 'listing_days'))


# ------------------------------------------------------------------ LST-8

def test_load_facts_rejects() -> None:
    bad = {
        'scope': _fact(scope='company'),
        'listing_name without url': _fact(source_url=''),
        'non-http url': _fact(source_url='zillow.com/x'),
        'person without record_id': _fact(scope='person'),
        'account with record_id': _fact(record_id='P1'),
        'bad date': _fact(found_at='2026-13-01'),
        'expires before found': _fact(expires_at='2026-10-01'),
        'value not a string': _fact(value=75),
        'blank value': _fact(value=' '),
        'unknown key': {**_fact(), 'confidence': 'high'},
        'missing key': {k: v for k, v in _fact().items() if k != 'evidence'},
    }
    with tempfile.TemporaryDirectory() as tmp:
        for label, fact in bad.items():
            p = os.path.join(tmp, 'f.json')
            json.dump({'run_id': 'r', 'generated_at': 'x', 'facts': [fact]}, open(p, 'w'))
            e = raises(lambda: facts_mod.load_facts(p))
            check(f'LST-8 rejects {label}', isinstance(e, ValueError), True)
            check(f'LST-8 message names the file ({label})', p in str(e), True)
        for label, doc in {'duplicate': {'run_id': 'r', 'generated_at': 'x',
                                         'facts': [_fact(), _fact()]},
                           'no run_id': {'generated_at': 'x', 'facts': []},
                           'facts not a list': {'run_id': 'r', 'generated_at': 'x',
                                                'facts': {}},
                           'top level list': [_fact()]}.items():
            p = os.path.join(tmp, 'g.json')
            json.dump(doc, open(p, 'w'))
            check(f'LST-8 rejects {label}',
                  isinstance(raises(lambda: facts_mod.load_facts(p)), ValueError), True)
        p = os.path.join(tmp, 'h.json')
        open(p, 'w').write('{not json')
        check('LST-8 rejects non-JSON', isinstance(raises(lambda: facts_mod.load_facts(p)),
                                                   ValueError), True)
        check('LST-8 write_facts validates first',
              isinstance(raises(lambda: facts_mod.write_facts(
                  os.path.join(tmp, 'w.json'), 'r', [_fact(source_url='')])), ValueError), True)
        check('LST-8 write_facts wrote nothing on failure',
              os.path.exists(os.path.join(tmp, 'w.json')), False)
        good = os.path.join(tmp, 'ok.json')
        facts_mod.write_facts(good, 'r', [_fact(), _fact(name='listing_category', value='none',
                                                         source_url='')])
        check('LST-8 round trip', len(facts_mod.load_facts(good)), 2)
        check('LST-8 R1 top-level keys', sorted(json.load(open(good))),
              ['facts', 'generated_at', 'run_id'])


# ------------------------------------------------------------------ LST-9

def test_cli_round_trip() -> None:
    from .__main__ import main as cli
    import io
    from contextlib import redirect_stdout

    saved = state_mod._default_root
    with tempfile.TemporaryDirectory() as tmp, no_network():
        state_mod._default_root = lambda: tmp
        try:
            buf = io.StringIO()
            with redirect_stdout(buf):
                rc = cli(['listings', 'prepare', '--accounts', fixture('accounts.csv'),
                          '--label', 'cli', '--today', TODAY])
            out = buf.getvalue()
            check('LST-9 prepare exit 0', rc, 0)
            check('LST-9 prepare prints ledger', 'listings  arrived 9  passed 9' in out, True)
            run_id = out.splitlines()[0].split()[1]
            buf = io.StringIO()
            with redirect_stdout(buf):
                rc = cli(['listings', 'ingest', fixture('listings-01.json'),
                          fixture('listings-02.json'), '--run', run_id])
            out = buf.getvalue()
            check('LST-9 ingest exit 0', rc, 0)
            check('LST-9 ingest prints ledger',
                  'listings  arrived 9  passed 7  stopped 2  BALANCED' in out, True)
            check('LST-9 ingest prints the too_old downgrades',
                  'listings:too_old  (5)' in out, True)
            check('LST-9 facts file under the runs dir',
                  os.path.exists(os.path.join(tmp, f'{run_id}-facts.json')), True)
        finally:
            state_mod._default_root = saved


# ----------------------------------------------------------------- LST-10

def test_vocabulary() -> None:
    for code in ('listings:no_response', 'listings:bad_shape', 'listings:not_needed'):
        check(f'LST-10 stop code {code}', code in REASONS['listings'], True)
    for code in ('listings:unsupported_days', 'listings:unattributed', 'listings:too_old',
                 'listings:not_residential', 'listings:live_unknown'):
        check(f'LST-10 flag code {code}', code in FLAGS['listings'], True)
        check(f'LST-10 {code} is not a stop', code in REASONS['listings'], False)


# ----------------------------------------------------------------- LST-11

def test_days_signals() -> None:
    """The days-signal coverage LST-4 gave before the 70-day rule: the real
    fixtures re-aged under 70 days, through decide()."""
    outs = {aid: _decide(aged(response_obj(f, aid), d)) for f, aid, d in (
        ('listings-01.json', TX, 44), ('listings-01.json', BLAIR, 45),
        ('listings-01.json', PIONEER, 50), ('listings-02.json', OAK, 60),
        ('listings-02.json', APEX, 35))}
    for aid, out in outs.items():
        check(f'LST-11 {aid[:8]} re-aged -> with_days, no flags',
              (out['category'], _flags(out)), ('with_days', []))
        check(f'LST-11 {aid[:8]} writes category, name, days',
              sorted(f['name'] for f in out['facts']),
              ['listing_category', 'listing_days', 'listing_name'])
        for i, f in enumerate(out['facts']):
            facts_mod.validate_fact(f, f'LST-11 {aid[:8]} fact {i}')  # raises on a bad fact
    tx = by_name(outs[TX]['facts'], TX)
    check('LST-11 zillow days from listed_date', tx['listing_days']['value'], '44')
    check('LST-11 zillow evidence', tx['listing_days']['evidence'],
          f'zillow_listed_for_rent; {TODAY} minus listed {days_ago(44)}')
    check('LST-11 zillow name', tx['listing_name']['value'], '221 Lime St')
    check('LST-11 days source is the zillow page', tx['listing_days']['source_url'],
          'https://www.zillow.com/homes/221-Lime-Street-Buda-TX-78610_rb/')
    check('LST-11 found_at', tx['listing_days']['found_at'], TODAY)
    check('LST-11 expires 2 days later', tx['listing_days']['expires_at'], '2026-10-07')
    check('LST-11 category is derived (no url)', tx['listing_category']['source_url'], '')
    check('LST-11 domain carried', tx['listing_name']['domain'], 'texasbmg.com')
    blair = by_name(outs[BLAIR]['facts'], BLAIR)
    check('LST-11 MLS days', blair['listing_days']['value'], '45')
    check('LST-11 MLS signal in evidence',
          blair['listing_days']['evidence'].startswith('mls_list_date'), True)
    pioneer = by_name(outs[PIONEER]['facts'], PIONEER)
    check('LST-11 zumper days (no date, count kept)', pioneer['listing_days']['value'], '50')
    check('LST-11 zumper evidence says the count was read off the page',
          pioneer['listing_days']['evidence'],
          'zumper_days_on_market; day count read off the page')
    oak = by_name(outs[OAK]['facts'], OAK)
    check('LST-11 hotpads days', oak['listing_days']['value'], '60')
    check('LST-11 hotpads signal in evidence',
          oak['listing_days']['evidence'].startswith('hotpads_listed_date'), True)


# ----------------------------------------------------------------- LST-12

def test_age_window() -> None:
    base = response_obj('listings-01.json', TX)  # per-address, zillow, live, attributed

    def at(age: int, **listing) -> dict:
        o = aged(copy.deepcopy(base), age)
        o['listing'].update(listing)
        return _decide(o)

    out = at(70)
    check('LST-12 exactly 70 days -> none + too_old',
          (out['category'], _flags(out)), ('none', ['listings:too_old']))
    check('LST-12 too_old detail', out['flags'][0][1],
          '70 days is 70 or more: may be abandoned, never used')
    check('LST-12 too_old writes category only', [f['name'] for f in out['facts']],
          ['listing_category'])
    check('LST-12 too_old noted in evidence',
          'researcher said with_days; 70 days is 70 or more' in out['facts'][0]['evidence'], True)
    out = at(69)
    check('LST-12 69 days -> with_days', (out['category'], _flags(out)), ('with_days', []))
    check('LST-12 69 days written', out['facts'][2]['value'], '69')
    out = at(30)
    check('LST-12 30 days -> with_days', (out['category'], _flags(out)), ('with_days', []))
    out = at(29)
    check('LST-12 under 30 still -> no_days', (out['category'], _flags(out)),
          ('no_days', ['listings:unsupported_days']))

    o = copy.deepcopy(base)
    o['category'] = 'no_days'
    o['listing'].update(days=None, days_signal=None, listed_date=days_ago(80))
    out = _decide(o)
    check('LST-12 no_days claim listed 80 days back -> none + too_old',
          (out['category'], _flags(out)), ('none', ['listings:too_old']))
    check('LST-12 no_days too_old writes no name', [f['name'] for f in out['facts']],
          ['listing_category'])
    o['listing'].update(days=90, listed_date=None)
    out = _decide(o)
    check('LST-12 no_days claim, undated 90-day count -> none + too_old',
          (out['category'], _flags(out)), ('none', ['listings:too_old']))
    o['listing'].update(days=None, listed_date=None)
    out = _decide(o)
    check('LST-12 undated no_days listing -> still no_days',
          (out['category'], _flags(out)), ('no_days', []))
    check('LST-12 undated no_days keeps its name',
          sorted(f['name'] for f in out['facts']), ['listing_category', 'listing_name'])

    out = at(80, days=44)
    check('LST-12 listed_date wins over the model days for age',
          (out['category'], _flags(out)), ('none', ['listings:too_old']))
    out = at(10, listed_date=days_ago(-5), days=75)
    check('LST-12 listed_date after today: age falls back to days',
          (out['category'], _flags(out)), ('none', ['listings:too_old']))
    o = aged(copy.deepcopy(base), 75)
    o['category'] = 'none'
    out = _decide(o)
    check('LST-12 a none claim is never flagged too_old',
          (out['category'], _flags(out)), ('none', []))


# ----------------------------------------------------------------- LST-13

def test_residential_and_live() -> None:
    """Bug sweep 2026-10-09, bug 8: a commercial listing, or an undated
    address listing nobody saw on the feed today, never reaches a sales
    email. Both end as none (content); a residential dated live one passes."""
    base = aged(response_obj('listings-01.json', TX), 44)  # per-address, dated, live, residential

    out = _decide(copy.deepcopy(base))
    check('LST-13 residential dated live listing -> with_days',
          (out['category'], _flags(out)), ('with_days', []))

    o = copy.deepcopy(base)
    o['listing']['residential'] = False
    out = _decide(o)
    check('LST-13 commercial listing -> none', (out['category'], _flags(out)),
          ('none', ['listings:not_residential']))
    check('LST-13 commercial writes category only', [f['name'] for f in out['facts']],
          ['listing_category'])
    check('LST-13 commercial noted in evidence',
          'listing is commercial, not residential' in out['facts'][0]['evidence'], True)
    o['category'] = 'no_days'
    check('LST-13 commercial no_days claim -> none', _decide(o)['category'], 'none')

    for label, value in (('missing', None), ('a string', 'yes')):
        o = copy.deepcopy(base)
        if value is None:
            del o['listing']['residential']
        else:
            o['listing']['residential'] = value
        out = _decide(o)
        check(f'LST-13 residential {label} -> none', (out['category'], _flags(out)),
              ('none', ['listings:not_residential']))

    # Undated address listing, live unknown: Pioneer (Zumper count, no date)
    # and a no_days claim with no date at all.
    o = aged(response_obj('listings-01.json', PIONEER), 50)
    o['listing']['still_live_on_feed'] = None
    out = _decide(o)
    check('LST-13 undated with_days, live null -> none', (out['category'], _flags(out)),
          ('none', ['listings:live_unknown']))
    check('LST-13 live_unknown writes category only', [f['name'] for f in out['facts']],
          ['listing_category'])
    o = copy.deepcopy(base)
    o['category'] = 'no_days'
    o['listing'].update(days=None, days_signal=None, listed_date=None, still_live_on_feed=None)
    out = _decide(o)
    check('LST-13 undated no_days, live null -> none', (out['category'], _flags(out)),
          ('none', ['listings:live_unknown']))
    o['listing'].pop('still_live_on_feed')
    check('LST-13 undated no_days, live missing -> none', _decide(o)['category'], 'none')
    o['listing']['still_live_on_feed'] = True
    check('LST-13 undated no_days, live true -> no_days',
          (_decide(o)['category'], _flags(_decide(o))), ('no_days', []))

    # Unchanged on purpose: a dated listing (age is bounded) and an apartment
    # community (units live on the community site) keep the old live rule.
    o = aged(response_obj('listings-01.json', BLAIR), 45)  # dated, live null in the research
    check('LST-13 dated listing, live null -> still with_days',
          (_decide(o)['category'], _flags(_decide(o))), ('with_days', []))
    o = response_obj('listings-01.json', AHF)  # apartment-community, undated, live null
    check('LST-13 apartment community, undated live null -> still no_days',
          (_decide(o)['category'], _flags(_decide(o))), ('no_days', []))

    # End to end: both bad answers land in the facts file as none.
    with tempfile.TemporaryDirectory() as tmp, no_network():
        prep = listings.prepare(fixture('accounts.csv'), 'b8', TODAY, root=tmp)
        tx = copy.deepcopy(base)
        tx['listing']['residential'] = False
        pioneer = aged(response_obj('listings-01.json', PIONEER), 50)
        pioneer['listing']['still_live_on_feed'] = None
        blair = aged(response_obj('listings-01.json', BLAIR), 45)
        path = os.path.join(tmp, 'listings-01.json')
        json.dump({'batch': 1, 'accounts': [tx, pioneer, blair]}, open(path, 'w'))
        res = listings.ingest(prep['run'], [path], root=tmp)
        cats = {f['account_id']: f['value'] for f in res['facts'] if f['name'] == 'listing_category'}
        check('LST-13 ingest: commercial and undated-unknown are none, residential live passes',
              cats, {TX: 'none', PIONEER: 'none', BLAIR: 'with_days'})
        check('LST-13 ingest: flags carried to the report',
              sorted((f['id'], f['reason']) for f in stage_of(res['report'])['flags']),
              sorted([(TX, 'listings:not_residential'), (PIONEER, 'listings:live_unknown')]))
        check('LST-13 ingest balanced', res['report']['balanced'], True)


# ------------------------------------------------------------ LST-14 (F9.4, F9.5)

# sha256 of `method_text()` (12 calls, lean, 6000 chars) as it stood before
# F9.4 (origin/sales-magnet 2026-10-27): with no Live listing hook the
# prompt must stay today's text, byte for byte.
METHOD_SHA_BEFORE_F94 = '941323c02590e7bd'
WINDOW_WORDS = ('UNDER 70', '70+', '30-69', '30 to 69')


def _config(tmp: str, spans: list[str], name: str = 'oc.yaml',
            others: tuple = ()) -> str:
    """An outreach copy YAML (builder -> build -> dumps, never hand-written)
    with one Live listing hook per `listing_days` span, plus one Live
    no-signal hook so a no-listing config still exports. `others` adds
    (span, status) listing hooks that are not Live (Idea, Dropped): the
    window must ignore them."""
    from ..ingest import outreach_copy as oc
    from ..ingest.fixtures.outreach_copy.builder import SheetBuilder
    b = SheetBuilder()
    hooks = []
    b.hook('sales', 'H90', 'TEST direct', subject='quick note', status='Live', signal_text='None',
           levels='L4, L3', how_to_write='Be direct.', example='This is a cold email.', signal='none',
           reply_notes='Say who we are.')
    hooks.append('H90')
    for i, span in enumerate(spans, start=1):
        hid = f'H9{i}'
        b.hook('sales', hid, f'TEST listing {i}', subject='leasing calls', status='Live',
               signal_text='a slow listing', levels='L4, L3', criteria=f'listing_days: {span}',
               how_to_write='Name the listing.', example='Your listing has been up a while.',
               signal='listing', reply_notes='Apologize if it is not theirs.')
        hooks.append(hid)
    for i, (span, status) in enumerate(others, start=1):
        b.hook('sales', f'H8{i}', f'TEST {status} listing {i}', subject='leasing calls', status=status,
               signal_text='a slow listing', levels='L4, L3', criteria=f'listing_days: {span}',
               how_to_write='Name the listing.', example='Your listing has been up a while.',
               signal='listing', reply_notes='Apologize if it is not theirs.')
    b.magnet('sales', '90', 'TEST walkthrough', status='Live', what_they_get='A link to a demo.',
             copy='I can send you a short walkthrough of how it works.',
             email_2='{{first_name}}, still happy to send that walkthrough over whenever you want it.',
             email_3='Last note, the walkthrough link is ready whenever you want to take a look.',
             reply_context='Send the demo link.', levels='L4, L3')
    b.matrix_column('sales', '90', 'TEST walkthrough')
    for hid in hooks:
        b.matrix_row('sales', hid, hid, {'90': 'TRUE'})
    cfg, problems = oc.build(b.raw(), '2026-10-26T00:00:00Z')
    errors = [str(pr) for pr in problems if pr.severity == 'error']
    if cfg is None or errors:
        raise AssertionError(f'test config does not build: {errors}')
    path = os.path.join(tmp, name)
    with open(path, 'w') as f:
        f.write(oc.dumps(cfg))
    return path


def _prompt(res: dict) -> str:
    with open(res['prompts'][0]) as f:
        return f.read().replace(res['run'].run_id, 'RUN')


def test_window_from_config() -> None:
    """F9.4: research uses the sheet's window; F9.5: no prompt carries the
    old window when the sheet sets another one."""
    import hashlib
    with tempfile.TemporaryDirectory() as tmp, no_network():
        check('LST-14 method text unchanged with the default window',
              hashlib.sha256(listings.method_text(exa=12, lean=True, chars=6000).encode())
              .hexdigest()[:16], METHOD_SHA_BEFORE_F94)

        wide = _config(tmp, ['14-120'], 'wide.yaml')
        check('LST-14 one Live hook 14-120 -> window 14 up to 121',
              listings.window(wide)[:2], (14, 121))
        res = listings.prepare(fixture('accounts.csv'), 'wide', TODAY, root=tmp, config_path=wide)
        texts = [open(p).read() for p in res['prompts']]
        check('LST-14 prompt says 14 to 120 days', all('14 to 120 days' in t for t in texts), True)
        check('LST-14 prompt says under 121 days', 'under 121 days, and how many days' in texts[0], True)
        for word in WINDOW_WORDS:
            check(f'F9.5 no prompt file contains {word!r}', any(word in t for t in texts), False)
        check('LST-14 state keeps the window', res['run'].load()['window']['max_days'], 121)

        base = response_obj('listings-01.json', TX)
        young, old = aged(copy.deepcopy(base), 20), aged(copy.deepcopy(base), 100)
        young['account_id'], old['account_id'] = TX, BLAIR
        path = os.path.join(tmp, 'resp-01.json')
        with open(path, 'w') as f:
            json.dump({'batch': 1, 'accounts': [young, old]}, f)
        out = listings.ingest(res['run'], [path], root=tmp)
        cats = {f['account_id']: f['value'] for f in out['facts'] if f['name'] == 'listing_category'}
        check('LST-14 14-120: a 20-day listing is with_days and a 100-day one is kept',
              (cats.get(TX), cats.get(BLAIR)), ('with_days', 'with_days'))
        days = {f['account_id']: f['value'] for f in out['facts'] if f['name'] == 'listing_days'}
        check('LST-14 14-120: the days are kept', (days.get(TX), days.get(BLAIR)), ('20', '100'))

        two = _config(tmp, ['30-69', '60-90'], 'two.yaml')
        check('LST-14 hooks 30-69 and 60-90 -> window 30 to 90', listings.window(two)[:2], (30, 91))
        res2 = listings.prepare(fixture('accounts.csv'), 'two', TODAY, root=tmp, config_path=two)
        check('LST-14 two hooks: prompt says 30 to 90 days', '30 to 90 days' in _prompt(res2), True)

        none = _config(tmp, [], 'none.yaml')
        check('LST-14 no Live listing hook -> 30/70', listings.window(none)[:2], (30, 70))
        from ..ingest import outreach_copy as oc
        idea = _config(tmp, [], 'idea.yaml', others=(('14-120', 'Idea'), ('10-200', 'Dropped')))
        check('LST-14 the Idea and Dropped listing hooks are in the config',
              sorted((h.status, tuple(h.criteria['listing_days'])) for h in oc.load(idea).hooks.values()
                     if h.signal == 'listing'), [('dropped', (10, 200)), ('idea', (14, 120))])
        check('LST-14 only Idea/Dropped listing hooks (14-120, 10-200) -> 30/70',
              listings.window(idea)[:2], (30, 70))
        res_idea = listings.prepare(fixture('accounts.csv'), 'idea', TODAY, root=tmp, config_path=idea)
        mixed = _config(tmp, ['30-69'], 'mixed.yaml', others=(('14-120', 'Idea'), ('10-200', 'Dropped')))
        check('LST-14 Live 30-69 plus Idea 14-120 and Dropped 10-200 -> 30/70',
              listings.window(mixed)[:2], (30, 70))
        check('LST-14 missing config -> 30/70',
              listings.window(os.path.join(tmp, 'absent.yaml'))[:2], (30, 70))
        res3 = listings.prepare(fixture('accounts.csv'), 'none', TODAY, root=tmp, config_path=none)
        res4 = listings.prepare(fixture('accounts.csv'), 'none', TODAY, root=tmp,
                                config_path=os.path.join(tmp, 'absent.yaml'))
        check('LST-14 no Live listing hook: prompt byte for byte the default one',
              _prompt(res3), _prompt(res4))
        check('LST-14 only Idea/Dropped listing hooks: prompt byte for byte the default one',
              _prompt(res_idea), _prompt(res4))
        check('LST-14 the CLI prints the sheet window', listings.render(res, 'prepare')[0].split('\n')[1],
              f"window 14 to 120 days ({res['window']['source']})")
        check('LST-14 no Live listing hook: printed, no warning',
              'WARNING' in listings.render(res3, 'prepare')[0], False)
        check('LST-14 unreadable config: the CLI warns it fell back to 30/70',
              listings.render(res4, 'prepare')[0].split('\n')[1].startswith(
                  'WARNING: outreach copy config not readable, default window 30 to 69 days (default ('), True)
        check('LST-14 default prompt keeps the old window words',
              all(w in _prompt(res3) for w in ('UNDER 70 days', '70+ days', '30 to 69 days')), True)
        old_out = listings.ingest(res3['run'], [path], root=tmp)
        cats = {f['account_id']: f['value'] for f in old_out['facts'] if f['name'] == 'listing_category'}
        check('LST-14 default window: 20 days is no_days and 100 days is none',
              (cats.get(TX), cats.get(BLAIR)), ('no_days', 'none'))


# ------------------------------------------------------------ LST-15 (F10.8, facts side)

def _hfact(name: str, value: str, found: str, url: str = 'https://www.indeed.com/viewjob?jk=1') -> dict:
    return {'scope': 'account', 'account_id': TX, 'domain': 'texasbmg.com', 'name': name,
            'value': value, 'source_url': '' if name == 'hiring_category' else url,
            'found_at': found, 'expires_at': facts_mod.expires_for(found), 'evidence': 'job post'}


def test_hiring_fact_set() -> None:
    """The hiring facts are one set, like the listing facts: the winning
    hiring_category decides, and title, board and posted come only from
    that same pass, in one file and across files."""
    check('LST-15 hiring_category is derived', 'hiring_category' in facts_mod.DERIVED_NAMES, True)
    check('LST-15 the hiring set names', facts_mod.HIRING_FACT_NAMES,
          ('hiring_category', 'hiring_title', 'hiring_board', 'hiring_city', 'hiring_posted'))
    with tempfile.TemporaryDirectory() as tmp, no_network():
        none_only = [_hfact('hiring_category', 'none', '2026-10-04')]
        path = facts_mod.write_facts(os.path.join(tmp, 'none.json'), 'r-none', none_only)
        check('LST-15 hiring_category none with no source_url round-trips',
              facts_mod.load_facts(path)[0]['value'], 'none')
        # Both passes are alive on TODAY (old expires 10-06, new 10-07), so only
        # the "latest found_at decides the whole set" rule keeps them apart.
        old = [_hfact('hiring_category', 'hiring', '2026-10-04'),
               _hfact('hiring_title', 'Leasing Agent', '2026-10-04'),
               _hfact('hiring_board', 'Indeed', '2026-10-04'),
               _hfact('hiring_posted', '2026-09-30', '2026-10-04')]
        new = [_hfact('hiring_category', 'hiring', TODAY),
               _hfact('hiring_title', 'Leasing Consultant', TODAY),
               _hfact('hiring_board', 'LinkedIn', TODAY)]
        hiring = lambda d: {k: v for k, v in d.items() if k in facts_mod.HIRING_FACT_NAMES}
        newest = {'hiring_category': 'hiring', 'hiring_title': 'Leasing Consultant',
                  'hiring_board': 'LinkedIn'}
        check('LST-15 precondition: the old pass alone is still alive on TODAY',
              hiring(facts_mod.facts_for(old, account_id=TX, today=TODAY)),
              {'hiring_category': 'hiring', 'hiring_title': 'Leasing Agent',
               'hiring_board': 'Indeed', 'hiring_posted': '2026-09-30'})
        for label, mixed in (('old first', old + new), ('new first', new + old)):
            check(f'LST-15 one file ({label}): the later pass wins whole, no posted from the old pass',
                  hiring(facts_mod.facts_for(mixed, account_id=TX, today=TODAY)), newest)
        p_old = facts_mod.write_facts(os.path.join(tmp, 'old.json'), 'r-old', old)
        p_new = facts_mod.write_facts(os.path.join(tmp, 'new.json'), 'r-new', new)
        for label, paths in (('new file first', [p_new, p_old]), ('old file first', [p_old, p_new])):
            check(f'LST-15 two files ({label}): the set comes from the latest pass only',
                  hiring(facts_mod.facts_for_files(paths, account_id=TX, today=TODAY)), newest)
        orphan = [_hfact('hiring_title', 'Leasing Agent', '2026-10-04')]
        check('LST-15 a title with no category is never taken',
              facts_mod.facts_for(orphan, account_id=TX, today=TODAY), {})


TESTS = [test_load_accounts, test_prepare_csv, test_prepare_facts_needed, test_ingest_fixtures,
         test_bad_files, test_downgrades, test_facts_for, test_load_facts_rejects,
         test_cli_round_trip, test_vocabulary, test_days_signals, test_age_window,
         test_residential_and_live, test_window_from_config,
         test_hiring_fact_set]


def main() -> int:
    # The default window must not depend on whichever outreach copy YAML this
    # checkout holds: tests that pass no config read a path that is never there.
    # Restored afterwards: test_research runs this in-process before other suites.
    saved = os.environ.get('OUTREACH_COPY_PATH')
    os.environ['OUTREACH_COPY_PATH'] = os.path.join(tempfile.gettempdir(), 'no-such-outreach-copy.yaml')
    try:
        for fn in TESTS:
            try:
                fn()
            except Exception as e:  # noqa: BLE001 - a crash is a failure, not an abort
                FAILURES.append(f'{fn.__name__} raised {type(e).__name__}: {e}')
    finally:
        if saved is None:
            os.environ.pop('OUTREACH_COPY_PATH', None)
        else:
            os.environ['OUTREACH_COPY_PATH'] = saved
    if FAILURES:
        print(f'{len(FAILURES)} FAILED')
        for f in FAILURES:
            print(f'  - {f}')
        return 1
    print('all listings tests passed (LST-1..15)')
    return 0


if __name__ == '__main__':
    sys.exit(main())
