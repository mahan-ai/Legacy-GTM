"""
Tests for the find path's CLI (unit U3): the accounts reader, merge, the C1
files, the ledgered report, and the `__main__` dispatch. Stdlib only, no
network (urlopen is replaced before anything runs), every run into a
temporary directory:

    python3 -m tools.finder.test_find

Same FAILURES-list style as `test_finder.py`. The fixture batch is
`fixtures/find/` (alpha: every label/extract bucket; beta: no LinkedIn page
and a redirect; gamma: a failed pull and the Exa fallback; delta: nothing
anywhere; plus a missing company, an unparseable line and a repeat).
"""
from __future__ import annotations

import ast
import contextlib
import csv
import fnmatch
import io
import json
import os
import sys
import tempfile
import urllib.request


def _no_network(*args, **kwargs):
    raise AssertionError('network call in test')


urllib.request.urlopen = _no_network

from . import __main__ as cli  # noqa: E402
from . import find as find_mod  # noqa: E402
from . import find_fixtures, merge as merge_mod  # noqa: E402
from .accounts import load_for_find, read_accounts_file  # noqa: E402
from .budget import Budget  # noqa: E402
from .config import load as load_config  # noqa: E402
from .model import FixtureModel, ModelError  # noqa: E402
from .http import Page  # noqa: E402
from . import cap as cap_mod  # noqa: E402
from .models import Account, ApifyRun, FoundPerson, SourceRecord  # noqa: E402
from . import pulls as pulls_mod  # noqa: E402
from .pulls import LEGACY_KEYS, active_keys, pull_input, run_pulls  # noqa: E402
from ..ingest.ledger import Ledger  # noqa: E402
from .reasons import FIND_FLAGS, FIND_REASONS  # noqa: E402

FAILURES: list[str] = []
_HERE = os.path.dirname(os.path.abspath(__file__))
_FIX = os.path.join(_HERE, 'fixtures', 'find')
_ACCOUNTS_TXT = os.path.join(_FIX, 'accounts.txt')
_REPO = os.path.dirname(os.path.dirname(_HERE))
_ACTOR = 'harvestapi~linkedin-company-employees'

ALPHA_ID = '11111111-aaaa-4aaa-8aaa-000000000001'
DELTA_ID = '44444444-dddd-4ddd-8ddd-000000000004'


def check(label: str, got, want) -> None:
    if got != want:
        FAILURES.append(f"{label}\n     got  {got!r}\n     want {want!r}")


def _quiet(fn, *args, **kwargs):
    """Runs fn with stdout/stderr captured; returns (result, stderr text)."""
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        result = fn(*args, **kwargs)
    return result, err.getvalue()


def _batch(tmp: str, *, label: str = 'fx', clients: dict | None = None, **kwargs):
    kwargs.setdefault('accounts_file', _ACCOUNTS_TXT)
    if clients is None:
        kwargs.setdefault('fixtures_dir', _FIX)
    (code, report), err = _quiet(find_mod.find_batch, label=label, runs_directory=tmp,
                                 clients=clients, **kwargs)
    return code, report, err


def _rows(path: str) -> tuple[list[str], list[dict]]:
    with open(path, newline='') as f:
        reader = csv.DictReader(f)
        return list(reader.fieldnames or []), list(reader)


def _stage(report: dict, name: str) -> dict:
    return next(s for s in report['stages'] if s['name'] == name)


def _stops(report: dict, name: str) -> dict[str, str]:
    return {s['id']: s['reason'] for s in _stage(report, name)['stopped']}


def _flags(report: dict, name: str) -> set[tuple[str, str]]:
    return {(f['id'], f['reason']) for f in _stage(report, name)['flags']}


def _fixture_clients(**overrides) -> dict:
    clients = find_fixtures.build_fixture_clients(_FIX, load_config())
    clients.update(overrides)
    return clients


# The rollback (`persona_pulls.active` = the five pulls of 2026-10-12).
PULL_KEYS = LEGACY_KEYS
KEYS = active_keys(load_config())       # what `find` runs today: ('M',)

# 2026-10-23 Exa cost trim (context/process/19-exa-cost-trim.md): the tests
# written before it pin the repair's old behaviour (every `exa_repair` switch
# off); test_exa_repair_* turn each one on.
LEGACY_REPAIR = {'own_domain_only': False, 'skip_without_homepage_link': False,
                 'skip_when_site_found_people': False}
_real_find_load = find_mod.load_config


def _legacy_repair_load(*args, **kwargs):
    cfg = _real_find_load(*args, **kwargs)
    cfg['exa_repair'] = dict(LEGACY_REPAIR)
    return cfg


find_mod.load_config = _legacy_repair_load


@contextlib.contextmanager
def _active(keys):
    """`find` with `persona_pulls.active` = keys (the rollback is the five)."""
    real = find_mod.load_config

    def patched(*args, **kwargs):
        cfg = real(*args, **kwargs)
        cfg['persona_pulls']['active'] = list(keys)
        return cfg

    find_mod.load_config = patched
    try:
        yield
    finally:
        find_mod.load_config = real


@contextlib.contextmanager
def _bank_caps(per_level, per_account):
    """`find` with other bank caps than config.json's. The fixture's alpha
    has 8 C-suite people; the test that reads every one of them (merge,
    site emails, bank links) lifts the cap, the test_bank_cap* tests cover it."""
    real = find_mod.load_config

    def patched(*args, **kwargs):
        cfg = real(*args, **kwargs)
        cfg.update(bank_per_level_cap=per_level, bank_per_account_cap=per_account)
        return cfg

    find_mod.load_config = patched
    try:
        yield
    finally:
        find_mod.load_config = real


# --------------------------------------------------------------- accounts


def test_read_accounts_file() -> None:
    refs, dups = read_accounts_file(_ACCOUNTS_TXT)
    check('fixture txt: one ref per distinct line', [r['domain'] for r in refs],
          ['alpha-pm.com', 'beta-homes.com', 'gamma-rentals.com', 'delta-realty.com',
           'missing-co.com', None])
    check('fixture txt: one duplicate counted', dups, 1)
    check('fixture txt: the kept alpha row knows it repeated', refs[0].get('repeats'), 1)
    check('fixture txt: UUID field is the record id', refs[0]['record_id'], ALPHA_ID)
    check('fixture txt: unparseable line keeps its raw text', refs[-1].get('raw'), 'not a domain')

    cohort = os.path.join(_REPO, 'tools', 'planner', 'runs', '2026-09-15-cohort.txt')
    if os.path.exists(cohort):
        refs, dups = read_accounts_file(cohort)
        check('cohort txt: 25 accounts', len(refs), 25)
        check('cohort txt: first row', refs[0],
              {'domain': 'renewinginc.com', 'record_id': '0da96d5a-46cb-4ab1-9146-36a533d5da74'})
        check('cohort txt: name column never read as a domain',
              any(r['domain'] is None for r in refs), False)

    with tempfile.TemporaryDirectory() as tmp:
        def write(name: str, text: str) -> str:
            path = os.path.join(tmp, name)
            with open(path, 'w') as f:
                f.write(text)
            return path

        tsv = write('c.tsv', '# header comment\n\nrec-x\thttps://www.Acme.com/\n'
                             '0da96d5a-46cb-4ab1-9146-36a533d5da74,beta.com,Beta Co\n')
        refs, _ = read_accounts_file(tsv)
        check('tsv: scheme and www stripped, non-UUID field never a record id', refs[0],
              {'domain': 'acme.com', 'record_id': None})
        check('tsv: comma split works too', refs[1]['record_id'],
              '0da96d5a-46cb-4ab1-9146-36a533d5da74')

        csv1 = write('a.csv', 'record_id,company_domain,people_found\nr1,acme.com,3\nr2,beta.com,0\n'
                              'r3,acme.com,1\n')
        refs, dups = read_accounts_file(csv1)
        check('csv company_domain: rows', [(r['record_id'], r['domain']) for r in refs],
              [('r1', 'acme.com'), ('r2', 'beta.com')])
        check('csv company_domain: duplicate counted', dups, 1)
        csv2 = write('b.csv', 'domain\nacme.com\n')
        check('csv domain column', read_accounts_file(csv2)[0], [{'domain': 'acme.com',
                                                                  'record_id': None}])
        bad = write('bad.csv', 'name\nAcme\n')
        _expect_value_error('csv with no domain column', bad)

        refill = write('refill.json', json.dumps({'refill_accounts': [
            {'record_id': 'r1', 'name': 'Acme', 'domain': 'acme.com', 'benched_emailable': 0},
            {'record_id': 'r2', 'name': 'Beta', 'domain': 'beta.com'}], 'reverify_people': []}))
        check('refill json', read_accounts_file(refill)[0],
              [{'domain': 'acme.com', 'record_id': 'r1'}, {'domain': 'beta.com', 'record_id': 'r2'}])
        objs = write('o.json', json.dumps({'accounts': [{'company_domain': 'acme.com'}]}))
        check('accounts json with company_domain', read_accounts_file(objs)[0],
              [{'domain': 'acme.com', 'record_id': None}])
        strings = write('s.json', json.dumps(['acme.com', 'https://beta.com/x']))
        check('json list of strings', [r['domain'] for r in read_accounts_file(strings)[0]],
              ['acme.com', 'beta.com'])

        _expect_value_error('only comments', write('empty.txt', '# nothing\n\n'))
        _expect_value_error('missing file', os.path.join(tmp, 'nope.txt'))
        _expect_value_error('broken json', write('broken.json', '{'))


def _expect_value_error(label: str, path: str) -> None:
    try:
        read_accounts_file(path)
    except ValueError:
        return
    FAILURES.append(f'{label}: expected ValueError')


def test_load_for_find() -> None:
    clients = _fixture_clients()
    refs = [{'domain': 'beta-homes.com', 'record_id': None},
            {'domain': 'missing-co.com', 'record_id': None},
            {'domain': None, 'record_id': None, 'raw': 'x'}]
    pairs = load_for_find(clients['attio'], refs)
    beta = pairs[0][1]
    check('company with no LinkedIn page is still an account', beta is not None, True)
    check('its LinkedIn is None', beta.linkedin if beta else 'n/a', None)
    check('name read from Attio', beta.name if beta else None, 'Beta Homes')
    check('missing company -> None', pairs[1][1], None)
    check('no domain -> None, and Attio not asked', pairs[2][1], None)
    check('Attio asked only for real domains', [c[2] for c in clients['attio'].calls],
          ['beta-homes.com', 'missing-co.com'])


# ------------------------------------------------------------------ merge


def _acct(domain: str = 'm.com') -> Account:
    return Account(record_id='rec-m', name='M Co', domain=domain, linkedin=None,
                   employee_range=None, sub_niche=[], sweep_state=None, catch_all=None,
                   email_convention=None)


def _rec(account, source, first, last, title, persona, *, linkedin=None, seq=0):
    return SourceRecord(account=account, source=source, first_name=first, last_name=last,
                        job_title=title, linkedin=linkedin, seq=seq, persona=persona,
                        persona_source='rule')


def test_merge_people() -> None:
    a = _acct()
    li_ceo = _rec(a, 'linkedin', 'John', 'Smith', 'CEO', 'C-suite',
                  linkedin='https://www.linkedin.com/in/john-smith-1')
    li_head = _rec(a, 'linkedin', 'John', 'Smith', 'Director of Leasing', 'Head of leasing',
                   linkedin='https://www.linkedin.com/in/john-smith-2')
    web_john = _rec(a, 'website', 'John', 'Smith', 'Leasing Manager', 'Leasing manager')
    web_ann = _rec(a, 'website', 'Ann', 'Lee', 'President', 'C-suite')
    li_ann = _rec(a, 'linkedin', 'Ann', 'Lee', 'Chief Executive Officer', 'C-suite',
                  linkedin='https://www.linkedin.com/in/ann-lee')
    li_nourl = _rec(a, 'linkedin', 'Zed', 'Zulu', 'Leasing Agent', 'Leasing agent', seq=7)
    web_zed = _rec(a, 'website', 'Zed', 'Zulu', 'Leasing Consultant', 'Leasing agent')

    ledger = Ledger('finder', FIND_REASONS, FIND_FLAGS)
    stage = ledger.stage('merge')
    people = merge_mod.merge_people([li_ceo, li_head, web_john, web_ann, li_ann, li_nourl, web_zed],
                                    stage)
    stage.balance()
    by_name = {}
    for p in people:
        by_name.setdefault(p.full_name, []).append(p)
    check('two profiles, one name at one account: one person', len(by_name['John Smith']), 1)
    ceo = by_name['John Smith'][0]
    check('the better-persona profile is the identity', (ceo.persona, ceo.linkedin),
          ('C-suite', 'https://www.linkedin.com/in/john-smith-1'))
    check('the duplicate profile and the website record join it',
          ceo.record_ids, [li_ceo.ledger_id, li_head.ledger_id, web_john.ledger_id])
    check('found_via order', ceo.found_via, 'linkedin, website')
    d = stage.to_dict()
    flags = {(f['id'], f['reason']) for f in d['flags']}
    check('same_name flag on the second profile',
          (li_head.ledger_id, 'merge:same_name_two_profiles') in flags, True)
    check('persona_conflict flag on the primary',
          (li_ceo.ledger_id, 'merge:persona_conflict') in flags, True)
    ann = by_name['Ann Lee'][0]
    check('equal persona: the firm page title wins', ann.job_title, 'President')
    check('LinkedIn record is the primary', ann.ledger_id, li_ann.ledger_id)
    check('LinkedIn URL kept', ann.linkedin, 'https://www.linkedin.com/in/ann-lee')
    zed = by_name['Zed Zulu'][0]
    check('LinkedIn without URL and website group by name', zed.record_ids,
          [li_nourl.ledger_id, web_zed.ledger_id])
    check('no URL -> linkedin None', zed.linkedin, None)
    stops = {s['id']: (s['reason'], s['detail']) for s in d['stopped']}
    check('secondary records stop merge:duplicate with the primary id',
          stops, {li_head.ledger_id: ('merge:duplicate', li_ceo.ledger_id),
                  web_john.ledger_id: ('merge:duplicate', li_ceo.ledger_id),
                  web_ann.ledger_id: ('merge:duplicate', li_ann.ledger_id),
                  web_zed.ledger_id: ('merge:duplicate', li_nourl.ledger_id)})
    check('output order: persona, then title priority (CEO before President), then name',
          [(p.persona, p.full_name) for p in people],
          [('C-suite', 'John Smith'), ('C-suite', 'Ann Lee'),
           ('Leasing agent', 'Zed Zulu')])
    check('level and role_type from persona.py', (ceo.target_level, ceo.role_type),
          ('L4', 'Executive / Owner'))

    b = _acct('b.com')
    later = _rec(b, 'website', 'Bea', 'Bee', 'Owner', 'C-suite')
    ledger2 = Ledger('finder', FIND_REASONS, FIND_FLAGS)
    out = merge_mod.merge_people([li_ann, later], ledger2.stage('merge'),
                                 account_order=['b.com', 'm.com'])
    check('accounts in input order', [p.account.domain for p in out], ['b.com', 'm.com'])


# ------------------------------------------------------- the fixture batch


# The five pulls (rollback): gamma's L run failed, its others were empty.
# The merged search (M): one run per page; the fixture's five entries answer
# it as their union (`find_fixtures.FixturePersonaApify`), so gamma's one run
# fails, and alpha's profiles come back once each (no duplicate_profile).
_LINKEDIN_STOPS = {
    LEGACY_KEYS: {**{f'pull:beta-homes.com:{k}': 'linkedin:no_company_linkedin' for k in PULL_KEYS},
                  **{f'pull:delta-realty.com:{k}': 'linkedin:empty' for k in PULL_KEYS},
                  'pull:gamma-rentals.com:L': 'linkedin:actor_failed',
                  'pull:gamma-rentals.com:A': 'linkedin:empty',
                  'pull:gamma-rentals.com:E': 'linkedin:empty',
                  'pull:gamma-rentals.com:O': 'linkedin:empty',
                  'pull:gamma-rentals.com:X': 'linkedin:empty'},
    ('M',): {'pull:beta-homes.com:M': 'linkedin:no_company_linkedin',
             'pull:delta-realty.com:M': 'linkedin:empty',
             'pull:gamma-rentals.com:M': 'linkedin:actor_failed'},
}
_FAILED_DETAIL = {LEGACY_KEYS: 'linkedin:L actor_failed', ('M',): 'linkedin:M actor_failed'}

EXPECTED_STOPS = {
    'account': {'acct:missing-co.com': 'account:not_in_attio',
                'acct:not a domain': 'account:no_domain'},
    'linkedin': _LINKEDIN_STOPS[LEGACY_KEYS],
    'website': {'site:delta-realty.com': 'website:no_team_page'},
    'extract': {'xr:alpha-pm.com:2': 'extract:name_not_on_page',       # Ghost Person
                'xr:alpha-pm.com:3': 'extract:title_not_on_page',      # Carl Cash, CSO
                'xr:alpha-pm.com:4': 'extract:incomplete_name',        # Daniel
                'xr:alpha-pm.com:5': 'extract:duplicate',              # Ann Able again
                'xr:alpha-pm.com:6': 'extract:no_title',               # Pat Blank
                'xr:alpha-pm.com:7': 'extract:name_not_on_page',       # Fake Person (script)
                'xr:alpha-pm.com:8': 'extract:title_not_near_name'},   # Wendy + Carl's title
    'label': {'li:alpha-pm.com:ACwAAFX0003': 'label:title_noise',
              'li:alpha-pm.com:ACwAAFX0004': 'label:board_or_advisor',
              'li:alpha-pm.com:ACwAAFX0015': 'label:not_target',        # model
              'li:alpha-pm.com:ACwAAFX0016': 'label:not_target',        # Leasing Supervisor, model
              'li:alpha-pm.com:ACwAAFX0022': 'label:not_target',        # Dir. of Property Mgmt
              'li:alpha-pm.com:ACwAAFX0030': 'label:franchise_owner',
              'li:alpha-pm.com:ACwAAFX0031': 'label:franchise_owner',   # Business Owner, model
              'li:alpha-pm.com:ACwAAFX0034': 'label:different_company',  # Bay PM owner
              'li:alpha-pm.com:ACwAAFX0035': 'label:side_business',
              'li:alpha-pm.com:ACwAAFX0038': 'label:not_current',        # Former CEO
              'li:alpha-pm.com:ACwAAFX0039': 'label:not_current',        # no position
              'li:alpha-pm.com:ACwAAFX0040': 'label:different_company',  # Other Realty
              'li:alpha-pm.com:ACwAAFX0041': 'label:no_name'},
    'merge': {'web:alpha-pm.com:ann-able': 'merge:duplicate',
              'web:alpha-pm.com:thomas-team': 'merge:duplicate'},     # = Tom Team
    # gamma's L pull failed: its other sources' people are kept, but a source
    # that could not run means the account is not marked searched (2026-10-08)
    'result': {'acct:gamma-rentals.com': 'result:source_failed'},
}

_LINKEDIN_FLAGS = {
    LEGACY_KEYS: {('linkedin', 'pull:alpha-pm.com:X', 'linkedin:duplicate_profile'),
                  ('linkedin', 'pull:beta-homes.com:E', 'linkedin:repair_none'),  # no page, none found
                  ('linkedin', 'pull:delta-realty.com:E', 'linkedin:repair_none')},  # all empty
    ('M',): {('linkedin', 'pull:beta-homes.com:M', 'linkedin:repair_none'),
             ('linkedin', 'pull:delta-realty.com:M', 'linkedin:repair_none')},
}

EXPECTED_FLAGS = {
    ('account', 'acct:alpha-pm.com', 'account:duplicate_in_file'),
    ('account', 'acct:delta-realty.com', 'account:record_id_mismatch'),
    ('website', 'site:beta-homes.com', 'website:redirected'),
    ('website', 'site:gamma-rentals.com', 'website:exa_used'),
    ('label', 'li:alpha-pm.com:ACwAAFX0014', 'label:model'),            # Resident Ambassador
    ('label', 'li:alpha-pm.com:ACwAAFX0036', 'label:model'),            # Owner, Alpha PM
    ('label', 'li:alpha-pm.com:ACwAAFX0037', 'label:model'),            # bare Partner
    ('label', 'li:alpha-pm.com:ACwAAFX0040', 'label:company_mismatch'),
    ('merge', 'li:alpha-pm.com:ACwAAFX0012', 'merge:name_variant'),     # Thomas / Tom Team
    ('merge', 'li:alpha-pm.com:ACwAAFX0002', 'merge:linkedin_from_bank'),  # Carl Cash
}

# (full_name, company_domain) -> (persona, target_level, role_type, found_via, job_title)
EXPECTED_PEOPLE = {
    ('Ann Able', 'alpha-pm.com'): ('C-suite', 'L4', 'Executive / Owner', 'linkedin, website', 'CEO'),
    ('Carl Cash', 'alpha-pm.com'): ('C-suite', 'L4', 'Finance', 'linkedin', 'Chief Financial Officer'),
    ('Chad Chair', 'alpha-pm.com'): ('C-suite', 'L4', 'Executive / Owner', 'linkedin',
                                     'Chairman & Co-Founder'),
    ('Bob Broker', 'alpha-pm.com'): ('C-suite', 'L4', 'Executive / Owner', 'linkedin', 'Broker/Owner'),
    ('Dee Desig', 'alpha-pm.com'): ('C-suite', 'L4', 'Executive / Owner', 'linkedin', 'Designated Broker'),
    ('Olive Own', 'alpha-pm.com'): ('C-suite', 'L4', 'Executive / Owner', 'linkedin', 'Owner, Alpha PM'),
    ('Pete Partner', 'alpha-pm.com'): ('C-suite', 'L4', 'Executive / Owner', 'linkedin', 'Partner'),
    ('Wendy Web', 'alpha-pm.com'): ('C-suite', 'L4', 'Executive / Owner', 'website', 'President'),
    ('Lee Lead', 'alpha-pm.com'): ('Head of leasing', 'L3', 'Leasing', 'linkedin', 'Director of Leasing'),
    ('Val Ops', 'alpha-pm.com'): ('Head of operations', 'L3', 'Operations', 'linkedin', 'VP of Operations'),
    ('Rod Region', 'alpha-pm.com'): ('Head of operations', 'L3', 'Operations', 'linkedin',
                                     'Regional Director of Operations'),
    ('Mia Manager', 'alpha-pm.com'): ('Leasing manager', 'L2', 'Leasing', 'linkedin', 'Leasing Manager'),
    ('Tom Team', 'alpha-pm.com'): ('Leasing manager', 'L2', 'Leasing', 'linkedin, website',
                                   'Leasing Team Lead'),
    ('Cora Consult', 'alpha-pm.com'): ('Leasing agent', 'L1', 'Leasing', 'linkedin', 'Leasing Consultant'),
    ('Rae Resident', 'alpha-pm.com'): ('Leasing agent', 'L1', 'Leasing', 'linkedin', 'Resident Ambassador'),
    ('Rita Rent', 'beta-homes.com'): ('Head of leasing', 'L3', 'Leasing', 'website', 'Head of Leasing'),
    ('Gale Gamma', 'gamma-rentals.com'): ('C-suite', 'L4', 'Executive / Owner', 'website',
                                          'Chief Executive Officer'),
    ('Owen Ops', 'gamma-rentals.com'): ('Head of operations', 'L3', 'Operations', 'website',
                                        'Director of Operations'),
}


def test_fixture_batch() -> None:
    """The fixture batch on today's config: the one merged search."""
    check('today the finder runs M alone', KEYS, ('M',))
    _fixture_batch(KEYS)


def test_fixture_batch_rollback() -> None:
    """`active` back to the five pulls: the finder exactly as on 2026-10-13."""
    with _active(LEGACY_KEYS):
        _fixture_batch(LEGACY_KEYS)


def _fixture_batch(keys: tuple) -> None:
    with tempfile.TemporaryDirectory() as tmp, _bank_caps(99, 99):
        clients = _fixture_clients()
        code, report, _err = _batch(tmp, clients=clients)
        check('fixture batch exits 0', code, 0)
        check('report balanced', report.get('balanced'), True)
        for stage in report['stages']:
            check(f"{stage['name']} balances", stage['arrived'],
                  stage['passed'] + len(stage['stopped']))
        check('all nine stages in order', [s['name'] for s in report['stages']],
              ['account', 'identity', 'linkedin', 'website', 'extract', 'label', 'merge',
               'cap', 'result'])
        check('caps lifted: everyone merged reaches the CSV',
              (_stage(report, 'cap')['arrived'], _stage(report, 'cap')['passed']), (18, 18))
        check('identity: every searched account passes, nothing to fix in the fixture',
              (_stage(report, 'identity')['arrived'], _stage(report, 'identity')['passed'],
               _stage(report, 'identity')['flags']), (4, 4, []))
        for name, want in {**EXPECTED_STOPS, 'linkedin': _LINKEDIN_STOPS[keys]}.items():
            check(f'{name} stops ({keys})', _stops(report, name), want)
        got_flags = {(s['name'], f['id'], f['reason']) for s in report['stages'] for f in s['flags']}
        missing = sorted((EXPECTED_FLAGS | _LINKEDIN_FLAGS[keys]) - got_flags)
        check('every expected flag raised', missing, [])
        check(f'linkedin flags are exactly these ({keys})',
              {f for f in got_flags if f[0] == 'linkedin'}, _LINKEDIN_FLAGS[keys])
        check('the report names the active pulls', report['report']['pulls_active'], list(keys))
        check('a replay writes no pull cache', (report['report']['pulls_cache'],
                                                [f for f in os.listdir(tmp) if 'pulls' in f]),
              ({'path': None, 'entries': 0}, []))
        acct = _stage(report, 'account')
        check('accounts file: 6 distinct lines arrive, the repeated alpha once',
              (acct['arrived'], acct['passed']), (6, 4))
        check('passes: account 4, label 20, merge 18, result 3',
              [_stage(report, n)['passed'] for n in ('account', 'label', 'merge', 'result')],
              [4, 20, 18, 3])
        check('no account carries the retired some_sources_failed flag',
              _stage(report, 'result')['flags'], [])

        extra = report['report']
        header, rows = _rows(extra['people_csv'])
        check('people CSV header is exactly C1', tuple(header), find_mod.FIND_CSV_COLUMNS)
        check('no email column', any('email' in h for h in header), False)
        got = {(r['full_name'], r['company_domain']):
               (r['persona'], r['target_level'], r['role_type'], r['found_via'], r['job_title'])
               for r in rows}
        check('people CSV rows', got, EXPECTED_PEOPLE)
        check('one row per person', len(rows), len(EXPECTED_PEOPLE))
        ann = next(r for r in rows if r['full_name'] == 'Ann Able')
        check('URN profile URL kept when no public slug', ann['linkedin'],
              'https://www.linkedin.com/in/ACwAAFX0001')
        check('website-only person has a blank linkedin',
              next(r for r in rows if r['full_name'] == 'Wendy Web')['linkedin'], '')
        by_name = {r['full_name']: r for r in rows}
        check('URN swapped for the slug Attio already holds (Carl Cash)',
              by_name['Carl Cash']['linkedin'], 'https://www.linkedin.com/in/carl-cash-cfo')
        check('a banked URN stays the URN (Lee Lead)', by_name['Lee Lead']['linkedin'],
              'https://www.linkedin.com/in/ACwAAFX0010')
        check('a banked person with no LinkedIn changes nothing (Rae Resident)',
              by_name['Rae Resident']['linkedin'], 'https://www.linkedin.com/in/ACwAAFX0014')
        check('the banked people are read once, batched, read only',
              [c for c in clients['attio'].calls if c[0] == 'people'],
              [('people', 'company', ','.join(sorted([ALPHA_ID, DELTA_ID,
                                                       '22222222-bbbb-4bbb-8bbb-000000000002',
                                                       '33333333-cccc-4ccc-8ccc-000000000003'])))])
        check('company_name from Attio', ann['company_name'], 'Alpha Property Management')
        check('source_list', {r['source_list'] for r in rows},
              {f"finder-persona-{report['started'][:10]}"})
        check('C-suite first, then the persona table order',
              [r['persona'] for r in rows if r['company_domain'] == 'alpha-pm.com'][:8],
              ['C-suite'] * 8)
        check('gamma people still in the people CSV',
              sum(1 for r in rows if r['company_domain'] == 'gamma-rentals.com'), 2)

        header, accts = _rows(extra['accounts_csv'])
        check('accounts CSV header', tuple(header), find_mod.ACCOUNTS_CSV_COLUMNS)
        check('accounts CSV: the C1 columns stay first', tuple(header[:3]),
              ('record_id', 'company_domain', 'people_found'))
        check('accounts CSV: identity columns',
              [(r['attio_name'], r['name_action'], r['linkedin'], r['linkedin_action'])
               for r in accts],
              [('Alpha Property Management', 'keep', 'https://www.linkedin.com/company/alpha-pm',
                'keep'),
               ('Beta Homes', 'keep', '', 'none'),
               ('Delta Realty', 'keep', 'https://www.linkedin.com/company/delta-realty', 'keep')])
        check('accounts CSV: searched accounts, zero included, gamma left out (its L pull failed)',
              [(r['company_domain'], r['people_found']) for r in accts],
              [('alpha-pm.com', '15'), ('beta-homes.com', '1'), ('delta-realty.com', '0')])
        check("record id is Attio's on a mismatch", accts[2]['record_id'], DELTA_ID)
        check('gamma is not marked searched: named with the failed source and its banked people',
              extra['incomplete_accounts'],
              [{'domain': 'gamma-rentals.com', 'detail': _FAILED_DETAIL[keys],
                'people_found': 2}])
        check('no complete account has unanswered label rows', extra['partial_accounts'], [])
        check('result stop detail names the failed source',
              [s['detail'] for s in _stage(report, 'result')['stopped']], [_FAILED_DETAIL[keys]])
        check('no budget skip in the fixture batch', extra['budget_skipped'],
              {'cap_usd': load_config()['usd_per_run'], 'pulls': 0, 'by_pull': {}, 'website': 0,
               'label_rows': 0, 'accounts': []})

        calls = clients['apify'].calls
        check('only the persona actor is called', {a for a, _ in calls}, {_ACTOR})
        per_company: dict[str, list[dict]] = {}
        for _actor, payload in calls:
            per_company.setdefault(payload['companies'][0], []).append(payload)
        check(f'one run per active pull ({keys}) per company with a LinkedIn page, none for beta',
              {k: len(v) for k, v in per_company.items()},
              {'https://www.linkedin.com/company/alpha-pm': len(keys),
               'https://www.linkedin.com/company/gamma-rentals': len(keys),
               'https://www.linkedin.com/company/delta-realty': len(keys)})
        cfg = load_config()
        alpha = Account(record_id=ALPHA_ID, name='x', domain='alpha-pm.com',
                        linkedin='https://www.linkedin.com/company/alpha-pm', employee_range=None,
                        sub_niche=[], sweep_state=None, catch_all=None, email_convention=None)
        want_inputs = sorted(json.dumps(pull_input(alpha, k, cfg), sort_keys=True) for k in keys)
        got_inputs = sorted(json.dumps(p, sort_keys=True)
                            for p in per_company['https://www.linkedin.com/company/alpha-pm'])
        check('the inputs are the active persona pulls', got_inputs, want_inputs)

        cost = report['cost']
        check('cost keys', sorted(cost), sorted(['apify_usd', 'exa_usd', 'llm_usd', 'total_usd',
                                                 'accounts_searched', 'people', 'usd_per_account',
                                                 'usd_per_person']))
        check('accounts searched', cost['accounts_searched'], 4)
        check('people', cost['people'], 18)
        check('exa: site search at its reported cost + estimate, two repair searches at the '
              'estimate', cost['exa_usd'], round(0.015 + 2 * cfg['unit_cost_usd']['exa_company'], 4))
        check('repairs searched Exa for beta and delta only, nothing found, no second pulls',
              (extra['budget']['by_kind'].get('exa_company'),
               any(':r' in i for i in _stops(report, 'linkedin'))),
              (round(2 * cfg['unit_cost_usd']['exa_company'], 4), False))
        check('extract calls', extra['model']['extract_calls'], 3)
        check('persona counts', extra['persona_counts'],
              {'C-suite': 9, 'Head of leasing': 2, 'Head of operations': 3,
               'Leasing manager': 2, 'Leasing agent': 2})
        check('found_via counts', extra['found_via_counts'],
              {'linkedin': 12, 'linkedin, website': 2, 'website': 4})
        alpha_stats = next(a for a in extra['accounts'] if a['domain'] == 'alpha-pm.com')
        check('per-account pull status: the active pulls', sorted(alpha_stats['pulls']), sorted(keys))
        if keys == LEGACY_KEYS:
            check('per-account pull status', alpha_stats['pulls']['X'],
                  {'status': 'passed', 'people': 13})
        else:
            check('per-account pull status: M returned every LinkedIn profile once',
                  alpha_stats['pulls']['M'], {'status': 'passed', 'people': 27})
        check('per-account website status', alpha_stats['website'], 'passed')
        check('per-account pages', alpha_stats['pages'], ['https://alpha-pm.com/team'])
        check('report file written',
              os.path.exists(os.path.join(tmp, f"{report['run_id']}.json")), True)

        # The team page prints Ann's and Wendy's own addresses (a mailto
        # link, plain text); leasing@ and info@ are shared inboxes. C1
        # keeps no email column: they ride in the R1 facts file beside it.
        facts_path = extra['site_email_facts']
        check('site-email facts file sits beside the people CSV',
              facts_path, extra['people_csv'].replace('-people.csv', '-site-email-facts.json'))
        with open(facts_path) as f:
            facts = json.load(f)
        check('facts: one per printed personal address',
              sorted((x['full_name'], x['value'], x['scope'], x['name']) for x in facts['facts']),
              [('Ann Able', 'ann.able@alpha-pm.com', 'person', 'site_email'),
               ('Wendy Web', 'wendy@alpha-pm.com', 'person', 'site_email')])
        check('facts carry the account and the page',
              {(x['domain'], x['source_url']) for x in facts['facts']},
              {('alpha-pm.com', 'https://alpha-pm.com/team')})
        check('report counts the site emails', extra['site_emails'], 2)

        code2, report2, err = _batch(tmp, clients=_fixture_clients())
        check('label collision exits 2', code2, 2)
        check('label collision says why', 'new --label' in err, True)
        check('label collision returns no report', report2, {})
        check('label collision writes no second report',
              len([f for f in os.listdir(tmp)
                   if f.endswith('.json') and not f.endswith('-site-email-facts.json')]), 1)


def test_cli_and_guards() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        code, _ = _quiet(find_mod.main, ['--accounts-file', _ACCOUNTS_TXT, '--label', 'cli',
                                         '--fixtures', _FIX, '--runs-dir', tmp])
        check('CLI fixture run exits 0', code, 0)
        check('CLI wrote the two CSVs',
              sorted(f for f in os.listdir(tmp) if f.endswith('.csv')),
              [f'{f}-cli-{s}.csv' for f in [_today(tmp)] for s in ('accounts', 'people')])

        big = os.path.join(tmp, 'big.txt')
        with open(big, 'w') as f:
            f.write(''.join(f'acct{i}.com\n' for i in range(26)))
        code, report, err = _batch(tmp, label='big', accounts_file=big)
        check('26 accounts exit 2', code, 2)
        check('26 accounts: refused before any report', os.path.exists(
            os.path.join(tmp, f'{_today(tmp)}-big.json')), False)
        check('26 accounts: message names the cap', '25' in err, True)

        code, report, err = _batch(tmp, label='nofile', accounts_file=os.path.join(tmp, 'x.txt'))
        check('missing accounts file exits 2', code, 2)

        code, report, _ = _batch(tmp, label='one', accounts_file=None, account_domain='beta-homes.com')
        check('--account runs one account', code, 0)
        check('--account: one account searched', report['cost']['accounts_searched'], 1)

        code, report, _ = _batch(tmp, label='bad', accounts_file=None, account_domain='nodot')
        check('--account with no domain: balanced, stopped', (code, _stops(report, 'account')),
              (0, {'acct:nodot': 'account:no_domain'}))

        try:
            _quiet(find_mod.main, ['--label', 'x'])
            FAILURES.append('argparse should require --accounts-file or --account')
        except SystemExit as e:
            check('missing target is a usage error', e.code, 2)
        try:
            _quiet(find_mod.main, ['--account', 'a.com', '--accounts-file', 'f', '--label', 'x'])
            FAILURES.append('argparse should make the two targets exclusive')
        except SystemExit as e:
            check('both targets is a usage error', e.code, 2)


def _today(tmp: str) -> str:
    reports = [f for f in os.listdir(tmp) if f.endswith('-cli.json')]
    return reports[0][:10] if reports else ''


def test_no_model_path() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        clients = _fixture_clients()
        code, report, _ = _batch(tmp, label='nomodel', clients=clients, use_model=False)
        check('--no-model exits 0', code, 0)
        check('no model call at all', clients['model'].calls, [])
        check('every searched site stops model_unavailable', set(_stops(report, 'website').values()),
              {'website:model_unavailable'})
        check('nothing fetched means nothing extracted', _stage(report, 'extract')['arrived'], 0)
        label_stops = _stops(report, 'label')
        check('unknown title -> unclassified',
              label_stops.get('li:alpha-pm.com:ACwAAFX0014'), 'label:unclassified')
        check('check title stops unchecked, never banked on the rule guess',
              label_stops.get('li:alpha-pm.com:ACwAAFX0036'), 'label:unchecked')
        check('no website people', report['report']['found_via_counts'].get('website'), None)
        _, accts = _rows(report['report']['accounts_csv'])
        check('--no-model: team pages unread, so no account is marked searched', accts, [])
        _, people = _rows(report['report']['people_csv'])
        check('--no-model: the LinkedIn people are still in the people CSV',
              {r['company_domain'] for r in people}, {'alpha-pm.com'})
        check('--no-model: every account stops source_failed naming the unread website',
              {s['id']: ('website:model_unavailable' in s['detail'], s['reason'])
               for s in _stage(report, 'result')['stopped']},
              {f'acct:{d}': (True, 'result:source_failed')
               for d in ('alpha-pm.com', 'beta-homes.com', 'gamma-rentals.com',
                         'delta-realty.com')})


def test_source_failures() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        code, report, _ = _batch(tmp, label='cap', cap_usd=0.05, clients=_fixture_clients())
        check('tiny cap still exits 0 (balanced)', code, 0)
        li_stops = _stops(report, 'linkedin')
        refused = {rid.split(':')[1] for rid, r in li_stops.items() if r == 'linkedin:budget_exceeded'}
        check('tiny cap refuses later pulls', bool(refused), True)
        _, accts = _rows(report['report']['accounts_csv'])
        marked = {r['company_domain'] for r in accts}
        unsearched = {a['domain'] for a in report['report']['incomplete_accounts']}
        check('a budget-refused account is never marked searched', refused & marked, set())
        check('every budget-refused account is listed unsearched', refused - unsearched, set())
        check('the report names them under budget_skipped',
              set(report['report']['budget_skipped']['accounts']), refused)

        clients = _fixture_clients(model=FixtureModel(fail=True))
        code, report, _ = _batch(tmp, label='fail', clients=clients)
        check('failing model: website model_error',
              _stops(report, 'website').get('site:alpha-pm.com'), 'website:model_error')
        check('failing model: alpha stops source_failed naming the website failure',
              [(s['reason'], s['detail']) for s in _stage(report, 'result')['stopped']
               if s['id'] == 'acct:alpha-pm.com'],
              [('result:source_failed', 'website:model_error')])
        check('failing model: alpha is not marked searched',
              'alpha-pm.com' in {r['company_domain']
                                 for r in _rows(report['report']['accounts_csv'])[1]}, False)
        check('failing model: the people its pulls found are still in the people CSV',
              'alpha-pm.com' in {r['company_domain']
                                 for r in _rows(report['report']['people_csv'])[1]}, True)

        clients = _fixture_clients(exa_key=None)
        code, report, _ = _batch(tmp, label='noexa', clients=clients)
        site = _stops(report, 'website')
        check('no Exa key, no usual page: exa_failed',
              (site.get('site:gamma-rentals.com'), site.get('site:delta-realty.com')),
              ('website:exa_failed', 'website:exa_failed'))
        _, accts = _rows(report['report']['accounts_csv'])
        check('exa_failed: the accounts whose site search could not run are not marked searched',
              [r['company_domain'] for r in accts], ['alpha-pm.com', 'beta-homes.com'])
        check('exa_failed: delta stops source_failed naming it',
              _stops(report, 'result').get('acct:delta-realty.com'), 'result:source_failed')
        check('exa_failed: not a budget skip, so no budget warning data',
              report['report']['budget_skipped']['accounts'], [])

        clients = _fixture_clients(model=FixtureModel(available=False))
        fetched: list[str] = []
        exa_asked: list[dict] = []
        fetch, transport = clients['fetch'], clients['exa_transport']
        clients['fetch'] = lambda url: fetched.append(url) or fetch(url)
        clients['exa_transport'] = lambda u, h, b: exa_asked.append(b) or transport(u, h, b)
        code, report, _ = _batch(tmp, label='unavail', clients=clients)
        check('unavailable model stops sites before any team page or Exa site search',
              set(_stops(report, 'website').values()), {'website:model_unavailable'})
        check('unavailable model: only the identity homepages fetched, once each',
              sorted(fetched), sorted(f'https://{d}/' for d in ('alpha-pm.com', 'beta-homes.com',
                                                                 'gamma-rentals.com',
                                                                 'delta-realty.com')))
        check('unavailable model: Exa asked only for the two repairs, never a site search',
              sorted((b.get('category'), b.get('query')) for b in exa_asked),
              [('company', 'beta-homes.com'), ('company', 'delta-realty.com')])
        check('unavailable model: the site search never charged',
              report['report']['budget']['by_kind'].get('exa_search'), None)
        label_stops, flags = _stops(report, 'label'), _flags(report, 'label')
        check('unavailable model: unknown titles unclassified',
              [label_stops.get(f'li:alpha-pm.com:ACwAAFX00{n}') for n in (14, 15, 16)],
              ['label:unclassified'] * 3)
        check('unavailable model: check titles stop unchecked (fail closed)',
              [label_stops.get(f'li:alpha-pm.com:ACwAAFX00{n}') for n in (31, 34, 35, 36, 37)],
              ['label:unchecked'] * 5)
        check('unavailable model: no franchise or look-alike owner in the people CSV',
              {'Bill Biz', 'Oscar Other', 'Cre Ator', 'Olive Own', 'Pete Partner', 'Max Mismatch'}
              & {r['full_name'] for r in _rows(report['report']['people_csv'])[1]}, set())
        check('unavailable model: the mismatch row is still flagged',
              ('li:alpha-pm.com:ACwAAFX0040', 'label:company_mismatch') in flags, True)


def test_duplicate_profile_is_one_record() -> None:
    """Rollback: Ann Able (URN 1) comes back from pulls E and X: one record
    that remembers both pulls, and X carries the duplicate_profile flag. The
    merged search returns the same 27 profiles in one run, Ann once."""
    clients = _fixture_clients()
    attio = clients['attio']
    alpha = load_for_find(attio, [{'domain': 'alpha-pm.com', 'record_id': None}])[0][1]
    ledger = Ledger('finder', FIND_REASONS, FIND_FLAGS)
    stage = ledger.stage('linkedin')
    cfg = load_config()
    cfg['persona_pulls']['active'] = list(LEGACY_KEYS)
    records, status = run_pulls([alpha], stage, apify=clients['apify'], config=cfg,
                                budget=Budget(cfg['usd_per_run'], cfg['unit_cost_usd']))
    ann = [r for r in records if r.full_name == 'Ann Able']
    check('Ann Able is one record', len(ann), 1)
    check('her pulls are E and X', ann[0].pulls if ann else None, ['E', 'X'])
    check('company_match true for her', ann[0].company_match if ann else None, True)
    check('X flagged duplicate_profile',
          [f['reason'] for f in stage.to_dict()['flags'] if f['id'] == 'pull:alpha-pm.com:X'],
          ['linkedin:duplicate_profile'])
    check('all four alpha pulls pass', status['alpha-pm.com'],
          {k: 'passed' for k in PULL_KEYS})
    check('alpha records: 5 + 7 + 3 + 13 items, one duplicate', len(records), 27)
    check('linkedin stage balances', ledger.balanced(), True)

    ledger = Ledger('finder', FIND_REASONS, FIND_FLAGS)
    stage = ledger.stage('linkedin')
    cfg = load_config()
    merged, status = run_pulls([alpha], stage, apify=clients['apify'], config=cfg,
                               budget=Budget(cfg['usd_per_run'], cfg['unit_cost_usd']))
    check('M: the same 27 profiles, in one run', sorted(r.ledger_id for r in merged),
          sorted(r.ledger_id for r in records))
    check('M: Ann once, found by M', [r.pulls for r in merged if r.full_name == 'Ann Able'],
          [['M']])
    check('M: one row, passed, no duplicate flag', (status['alpha-pm.com'],
                                                    stage.to_dict()['flags']),
          ({'M': 'passed'}, []))


# ---------------------------------------------------- no email lookup, ever


_FORBIDDEN = {'convention', 'finders', 'verify', 'rank', 'roster', 'handoff'}


def _imported(path: str) -> set[str]:
    with open(path) as f:
        tree = ast.parse(f.read())
    names: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom):
            names.update((node.module or '').split('.'))
            names.update(a.name.split('.')[-1] for a in node.names)
        elif isinstance(node, ast.Import):
            for a in node.names:
                names.update(a.name.split('.'))
    return names


def test_no_email_modules() -> None:
    for mod in (find_mod, merge_mod, find_fixtures):
        name = mod.__name__.rsplit('.', 1)[-1]
        modules = {v.__name__.rsplit('.', 1)[-1] for v in vars(mod).values()
                   if type(v).__name__ == 'module'}
        check(f'{name}: no email module in its globals', modules & _FORBIDDEN, set())
        check(f'{name}: no email module imported anywhere in its source',
              _imported(mod.__file__) & _FORBIDDEN, set())
    cfg = load_config()
    check('fixture Apify refuses the verifier', find_fixtures.FixturePersonaApify({}, cfg).run_actor(
        cfg['apify']['verifier_actor'], {}).status, 'ERROR')


# ------------------------------------------------------------ __main__.py


def test_main_dispatch() -> None:
    code, err = _quiet(cli.main, [])
    check('no subcommand -> exit 2', code, 2)
    check('usage lists all three subcommands',
          all(f'  {c}' in err for c in ('find', 'contact', 'run')), True)
    code, _ = _quiet(cli.main, ['bogus'])
    check('unknown subcommand -> exit 2', code, 2)

    from . import run as run_mod
    original = run_mod.main
    seen = []
    run_mod.main = lambda rest: seen.append(rest) or 7
    try:
        code, _ = _quiet(cli.main, ['run', '--accounts', '3'])
    finally:
        run_mod.main = original
    check('run still dispatches to run.main', (code, seen), (7, [['--accounts', '3']]))

    original = find_mod.main
    seen = []
    find_mod.main = lambda rest: seen.append(rest) or 5
    try:
        code, _ = _quiet(cli.main, ['find', '--label', 'x'])
    finally:
        find_mod.main = original
    check('find dispatches to find.main', (code, seen), (5, [['--label', 'x']]))

    original = find_mod.identity_main
    seen = []
    find_mod.identity_main = lambda rest: seen.append(rest) or 6
    try:
        code, err = _quiet(cli.main, ['identity', '--label', 'x'])
    finally:
        find_mod.identity_main = original
    check('identity dispatches to find.identity_main', (code, seen), (6, [['--label', 'x']]))
    check('usage lists identity', '  identity' in _quiet(cli.main, [])[1], True)

    # contact.py belongs to WP-B. Whether or not it exists yet, simulate its
    # absence so the stub message is always tested.
    import tools.finder as package
    name = f'{package.__name__}.contact'
    saved_module = sys.modules.get(name, ...)
    saved_attr = package.__dict__.pop('contact', ...)
    sys.modules[name] = None
    try:
        code, err = _quiet(cli.main, ['contact', '--picks', 'p.json', '--label', 'x'])
    finally:
        if saved_module is ...:
            sys.modules.pop(name, None)
        else:
            sys.modules[name] = saved_module
        if saved_attr is not ...:
            package.contact = saved_attr
    check('missing contact.py -> exit 2', code, 2)
    check('missing contact.py -> the stub message', err.strip(),
          'contact: tools/finder/contact.py is not installed yet (WP-B builds it, contract C4)')


def test_merge_name_variants() -> None:
    """The 10-05 spelling pairs join; family members and ambiguous names do
    not (models.match_name_key, merge._variant_profile)."""
    from .models import match_name_key
    check('exact', match_name_key('tom whyte', ['tom whyte']), ('tom whyte', 'exact'))
    check('compact', match_name_key('jamesjenkins yates', ['james jenkinsyates']),
          ('james jenkinsyates', 'compact'))
    check('initial', match_name_key('thomas whyte', ['tom whyte', 'ann lee']),
          ('tom whyte', 'initial'))
    check('two candidates never guessed apart',
          match_name_key('john smith', ['jane smith', 'jim smith']), (None, None))
    check('blank key matches nothing', match_name_key(' ', ['a b']), (None, None))

    a = _acct()
    li = lambda first, last, title, persona, slug: _rec(  # noqa: E731
        a, 'linkedin', first, last, title, persona,
        linkedin=f'https://www.linkedin.com/in/{slug}')
    web = lambda first, last, title, persona: _rec(a, 'website', first, last, title, persona)  # noqa: E731
    tom, steve = li('Tom', 'Whyte', 'CFO', 'C-suite', 'ACwAAtom'), \
        li('Steve', 'Guzy', 'CFO', 'C-suite', 'ACwAAsteve')
    jy = li('James-Jenkins', 'Yates', 'Founder & CEO', 'C-suite', 'ACwAAjy')
    john = li('John', 'Smith', 'Owner', 'C-suite', 'ACwAAjohn')
    w_tom, w_steve = web('Thomas', 'Whyte', 'Chief Financial Officer', 'C-suite'), \
        web('Steven', 'Guzy', 'CFO', 'C-suite')
    w_jy = web('James', 'Jenkins-Yates', 'Founder & CEO', 'C-suite')
    w_jane = web('Jane', 'Smith', 'Leasing Agent', 'Leasing agent')
    ledger = Ledger('finder', FIND_REASONS, FIND_FLAGS)
    stage = ledger.stage('merge')
    people = merge_mod.merge_people([tom, steve, jy, john, w_tom, w_steve, w_jy, w_jane], stage)
    stage.balance()
    names = sorted((p.full_name, p.found_via) for p in people)
    check('variants join, a family member does not', names, [
        ('James-Jenkins Yates', 'linkedin, website'), ('Jane Smith', 'website'),
        ('John Smith', 'linkedin'), ('Steve Guzy', 'linkedin, website'),
        ('Tom Whyte', 'linkedin, website')])
    flags = {(f['id'], f['reason']) for f in stage.to_dict()['flags']}
    check('each variant join is flagged on the profile',
          {i for i, r in flags if r == 'merge:name_variant'},
          {tom.ledger_id, steve.ledger_id, jy.ledger_id})

    # two open profiles with the same initial and last name: no guess
    j1, j2 = li('Jon', 'Doe', 'CEO', 'C-suite', 'ACwAAj1'), li('Jim', 'Doe', 'COO', 'C-suite', 'ACwAAj2')
    ledger = Ledger('finder', FIND_REASONS, FIND_FLAGS)
    stage = ledger.stage('merge')
    people = merge_mod.merge_people([j1, j2, web('Jonathan', 'Doe', 'CEO', 'C-suite')], stage)
    check('ambiguous variant stays its own person', len(people), 3)


def test_merge_bank_links() -> None:
    """A URN (or blank) LinkedIn is swapped for the slug Attio holds, only on
    an exact or no-space name, only when one banked and one found person
    meet, and never onto a slug another found person already has."""
    a = _acct()
    urn = lambda first, last, title, slug: _rec(  # noqa: E731
        a, 'linkedin', first, last, title, 'C-suite',
        linkedin=f'https://www.linkedin.com/in/{slug}')
    recs = [urn('Ann', 'Lee', 'CEO', 'ACwAAann'), urn('Sam', 'Same', 'COO', 'ACwAAsam'),
            urn('Tom', 'Whyte', 'CFO', 'ACwAAtom'), urn('Bo', 'Slug', 'Owner', 'bo-slug'),
            _rec(a, 'website', 'Mary', 'Jenkins-Yates', 'President', 'C-suite')]
    bank = {'m.com': [('Ann', 'Lee', 'https://www.linkedin.com/in/ann-lee'),
                      ('Sam', 'Same', 'https://www.linkedin.com/in/sam-1'),
                      ('Sam', 'Same', 'https://www.linkedin.com/in/sam-2'),
                      ('Thomas', 'Whyte', 'https://www.linkedin.com/in/thomas-whyte'),
                      ('Bo', 'Slug', 'https://www.linkedin.com/in/bo-other'),
                      ('Mary', 'Jenkins Yates', 'https://www.linkedin.com/in/mary-jy'),
                      ('Old', 'Urn', 'https://www.linkedin.com/in/ACwAAold')]}
    ledger = Ledger('finder', FIND_REASONS, FIND_FLAGS)
    stage = ledger.stage('merge')
    people = merge_mod.merge_people(recs, stage, bank=bank)
    stage.balance()
    got = {p.full_name: p.linkedin for p in people}
    check('URN -> banked slug', got['Ann Lee'], 'https://www.linkedin.com/in/ann-lee')
    check('two banked people with one name: no swap', got['Sam Same'],
          'https://www.linkedin.com/in/ACwAAsam')
    check('first-initial match is too weak to swap', got['Tom Whyte'],
          'https://www.linkedin.com/in/ACwAAtom')
    check('a public slug is never replaced', got['Bo Slug'], 'https://www.linkedin.com/in/bo-slug')
    check('website-only person gets the banked slug on a no-space match',
          got['Mary Jenkins-Yates'], 'https://www.linkedin.com/in/mary-jy')
    flags = [(f['reason'], f['detail']) for f in stage.to_dict()['flags']]
    check('each swap is flagged', sorted(d for r, d in flags if r == 'merge:linkedin_from_bank'),
          ['https://www.linkedin.com/in/ACwAAann -> https://www.linkedin.com/in/ann-lee',
           'none -> https://www.linkedin.com/in/mary-jy'])


def test_bank_read_failure_stops_before_spend() -> None:
    class Broken(find_fixtures.FixtureFindAttio):
        def referencing(self, *args, **kwargs):
            raise RuntimeError('attio down')
    clients = _fixture_clients()
    clients['attio'] = Broken(clients['attio']._records)
    with tempfile.TemporaryDirectory() as tmp:
        code, report, _ = _batch(tmp, label='bankfail', clients=clients)
        check('bank read failure: balanced exit 0', code, 0)
        check('bank read failure: every found account stops',
              sorted(set(_stops(report, 'account').values())),
              ['account:bank_read_failed', 'account:no_domain', 'account:not_in_attio'])
        check('bank read failure: nothing paid', (clients['apify'].calls, clients['model'].calls),
              ([], []))
        _, accts = _rows(report['report']['accounts_csv'])
        check('bank read failure: no account marked searched', accts, [])


def test_unanswered_label_flags_account() -> None:
    """One check row the model leaves out (after the retry) stops
    `label:unchecked` (never banked on the rule's guess); the account itself
    is still marked searched, flagged `result:labels_unanswered` (I6)."""
    labels = dict(find_fixtures._load(_FIX, 'model.json', {})['labels'])
    labels.pop('Partner')
    spec = find_fixtures._load(_FIX, 'model.json', {})
    clients = _fixture_clients(model=FixtureModel(extract=spec['extract'], labels=labels))
    with tempfile.TemporaryDirectory() as tmp:
        code, report, _ = _batch(tmp, label='unanswered', clients=clients)
        check('unanswered: exit 0', code, 0)
        check('unanswered: Partner stops unchecked',
              _stops(report, 'label').get('li:alpha-pm.com:ACwAAFX0037'), 'label:unchecked')
        check('unanswered: alpha flagged with the label reason',
              [f['detail'] for f in _stage(report, 'result')['flags']
               if f['id'] == 'acct:alpha-pm.com' and f['reason'] == 'result:labels_unanswered'],
              ['label: 1 row(s) the model did not answer'])
        _, accts = _rows(report['report']['accounts_csv'])
        check('unanswered: alpha still marked searched',
              'alpha-pm.com' in {r['company_domain'] for r in accts}, True)
        check('unanswered: the row was asked twice',
              sum('"title": "Partner"' in c[1] for c in clients['model'].calls), 2)


class _RaisingApify:
    """Wraps the fixture Apify client; the pulls whose (company LinkedIn
    page, pull key) is in `fail` raise like a dropped connection."""

    def __init__(self, inner, fail: set[tuple[str, str]]) -> None:
        self.inner, self.fail = inner, fail
        self.calls = inner.calls

    def run_actor(self, actor: str, input: dict, *, timeout_s: int | None = None):
        company = (input.get('companies') or [None])[0]
        key = find_fixtures.pull_key_for_input(input, load_config())
        if (company, key) in self.fail:
            raise ConnectionError(f'fixture: {key} pull dropped')
        return self.inner.run_actor(actor, input, timeout_s=timeout_s)


class _ExtractFailsFor(FixtureModel):
    """The fixture model, except the team-page extraction errors for the
    named domains (the labelling calls still answer)."""

    def __init__(self, domains: set[str], **kwargs) -> None:
        super().__init__(**kwargs)
        self.domains = domains

    def chat(self, system: str, user: str):
        lines = (user or '').splitlines()
        if lines and lines[0].strip() == 'TASK: extract_people' and len(lines) > 1 \
                and any(f'({d})' in lines[1] for d in self.domains):
            self.calls.append(('extract_people', user))
            raise ModelError('fixture: extraction failed')
        return super().chat(system, user)


def _model_spec() -> dict:
    return find_fixtures._load(_FIX, 'model.json', {})


def test_one_source_failing_keeps_the_people() -> None:
    """Alpha's team-page model errors and its L pull raises. Alpha keeps
    every person its E/O/X pulls found (the people CSV, so they are banked),
    but it is NOT marked searched: it stops result:source_failed naming both
    failed sources and stays out of the accounts CSV, so the planner sends
    it back to find (2026-10-08; I6 had stamped it searched for good)."""
    spec = _model_spec()
    clients = _fixture_clients(model=_ExtractFailsFor({'alpha-pm.com'}, extract=spec['extract'],
                                                      labels=spec['labels']))
    clients['apify'] = _RaisingApify(clients['apify'],
                                     {('https://www.linkedin.com/company/alpha-pm', 'L')})
    with tempfile.TemporaryDirectory() as tmp, _active(LEGACY_KEYS):
        code, report, _ = _batch(tmp, label='onefails', clients=clients)
        check('one source failing: exit 0', code, 0)
        check('one source failing: balanced', report.get('balanced'), True)
        check('alpha L pull stops actor_failed',
              _stops(report, 'linkedin').get('pull:alpha-pm.com:L'), 'linkedin:actor_failed')
        check('alpha website stops model_error',
              _stops(report, 'website').get('site:alpha-pm.com'), 'website:model_error')
        _, accts = _rows(report['report']['accounts_csv'])
        check('alpha (and gamma, its L pull failed) out of the accounts CSV',
              [r['company_domain'] for r in accts], ['beta-homes.com', 'delta-realty.com'])
        _, people = _rows(report['report']['people_csv'])
        alpha = {r['full_name'] for r in people if r['company_domain'] == 'alpha-pm.com'}
        # the bank cap keeps the best 3 of alpha's 8 C-suite people (owner,
        # owner, founder) and both heads of operations
        check("alpha keeps its E/O/X people (Bob Broker, Olive Own, Chad Chair, Val Ops)",
              {'Bob Broker', 'Olive Own', 'Chad Chair', 'Val Ops'} - alpha, set())
        # 2026-10-12: leasing is two pulls; the failed L (managers) pull's
        # manager is absent, the agent pull (A) still finds the consultant
        check("the failed L pull's manager is absent (Lee Lead)",
              {'Lee Lead'} & alpha, set())
        check("the A pull still finds the consultant (Cora Consult)",
              {'Cora Consult'} & alpha, {'Cora Consult'})
        check('the unsearched entry counts the people alpha still banks',
              next(a['people_found'] for a in report['report']['incomplete_accounts']
                   if a['domain'] == 'alpha-pm.com'), len(alpha))
        check('alpha has no website people', any(r['company_domain'] == 'alpha-pm.com'
                                                 and r['found_via'] == 'website' for r in people),
              False)
        check('alpha stops naming both failed sources',
              [s['detail'] for s in _stage(report, 'result')['stopped']
               if s['id'] == 'acct:alpha-pm.com'],
              ['linkedin:L actor_failed; website:model_error'])
        check('alpha and gamma stop at result, the rest pass', _stops(report, 'result'),
              {'acct:alpha-pm.com': 'result:source_failed',
               'acct:gamma-rentals.com': 'result:source_failed'})

    # the merged search is one run: when it fails, LinkedIn found nobody
    clients = _fixture_clients(model=_ExtractFailsFor({'alpha-pm.com'}, extract=spec['extract'],
                                                      labels=spec['labels']))
    clients['apify'] = _RaisingApify(clients['apify'],
                                     {('https://www.linkedin.com/company/alpha-pm', 'M')})
    with tempfile.TemporaryDirectory() as tmp:
        code, report, _ = _batch(tmp, label='onefails-m', clients=clients)
        check('M failing: balanced exit 0', (code, report.get('balanced')), (0, True))
        check('M failing: alpha stops naming both failed sources',
              [s['detail'] for s in _stage(report, 'result')['stopped']
               if s['id'] == 'acct:alpha-pm.com'],
              ['linkedin:M actor_failed; website:model_error'])
        _, people = _rows(report['report']['people_csv'])
        check('M failing: alpha has nobody to bank',
              [r for r in people if r['company_domain'] == 'alpha-pm.com'], [])


def test_every_source_failing_drops_the_account() -> None:
    """Delta's pulls raise and its website has no usual page and no Exa
    key, so no source answered: delta stops result:source_failed and stays
    out of the accounts CSV (searched again later). So does gamma (L pull
    failed, website exa_failed, E/O/X answered empty): one source that could
    not run is enough."""
    clients = _fixture_clients(exa_key=None)
    delta = 'https://www.linkedin.com/company/delta-realty'
    clients['apify'] = _RaisingApify(clients['apify'], {(delta, k) for k in KEYS})
    with tempfile.TemporaryDirectory() as tmp:
        code, report, _ = _batch(tmp, label='allfail', clients=clients)
        check('every source failing: exit 0', code, 0)
        check('every source failing: balanced', report.get('balanced'), True)
        check('gamma and delta stop at result', _stops(report, 'result'),
              {'acct:gamma-rentals.com': 'result:source_failed',
               'acct:delta-realty.com': 'result:source_failed'})
        check('delta detail names every failed source',
              [a for a in report['report']['incomplete_accounts']
               if a['domain'] == 'delta-realty.com'],
              [{'domain': 'delta-realty.com',
                'detail': '; '.join([f'linkedin:{k} actor_failed' for k in KEYS]
                                    + ['website:exa_failed']),
                'people_found': 0}])
        _, accts = _rows(report['report']['accounts_csv'])
        check('gamma and delta out of the accounts CSV, the rest in',
              [r['company_domain'] for r in accts], ['alpha-pm.com', 'beta-homes.com'])

    clients = _fixture_clients(apify=None, model=FixtureModel(available=False))
    with tempfile.TemporaryDirectory() as tmp:
        code, report, _ = _batch(tmp, label='nothing', clients=clients)
        check('no Apify and no model: balanced exit 0', code, 0)
        _, accts = _rows(report['report']['accounts_csv'])
        check('no Apify and no model: no account marked searched', accts, [])
        check('no Apify and no model: every searched account stops source_failed',
              sorted(set(_stops(report, 'result').values())), ['result:source_failed'])
        check('no Apify and no model: four accounts unsearched',
              len(report['report']['incomplete_accounts']), 4)


def test_budget_stop_is_not_searched() -> None:
    """The 2026-10-07/08 loop batches: `--cap-usd 0.10` per account. At the
    true prices (2026-10-14 audit: $0.02 a run, $0.0025 a profile) the gate
    affords E and L ($0.07 priced) and O ($0.025) but not A ($0.0325) or X
    ($0.0375). The people E, L and the team page found are kept (people CSV,
    banked), the account is NOT
    marked searched (out of the accounts CSV, so the ingest stamp never
    writes people_found_at and the planner sends it back to find), and find
    prints one loud WARNING naming the skipped pulls."""
    with tempfile.TemporaryDirectory() as tmp, _active(LEGACY_KEYS):
        code, report, err = _batch(tmp, label='cap10', accounts_file=None,
                                   account_domain='alpha-pm.com', cap_usd=0.10,
                                   clients=_fixture_clients())
        check('cap 0.10: exit 0', code, 0)
        check('cap 0.10: balanced', report.get('balanced'), True)
        li = _stops(report, 'linkedin')
        check('cap 0.10: E, L and O run, A and X refused by the budget',
              {k: li.get(f'pull:alpha-pm.com:{k}') for k in PULL_KEYS},
              {'E': None, 'L': None, 'A': 'linkedin:budget_exceeded', 'O': None,
               'X': 'linkedin:budget_exceeded'})
        check('cap 0.10: alpha stops result:source_failed naming both pulls',
              [(s['id'], s['reason'], s['detail']) for s in _stage(report, 'result')['stopped']],
              [('acct:alpha-pm.com', 'result:source_failed',
                'linkedin:A budget_exceeded; linkedin:X budget_exceeded')])
        header, accts = _rows(report['report']['accounts_csv'])
        check('cap 0.10: the accounts CSV is written, header only (nothing to stamp)',
              (tuple(header), accts), (find_mod.ACCOUNTS_CSV_COLUMNS, []))
        _, people = _rows(report['report']['people_csv'])
        names = {r['full_name'] for r in people}
        check('cap 0.10: E, L and team-page people still in the people CSV (banked)',
              {'Ann Able', 'Lee Lead', 'Wendy Web'} - names, set())
        check('cap 0.10: the unsearched entry counts them',
              report['report']['incomplete_accounts'],
              [{'domain': 'alpha-pm.com',
                'detail': 'linkedin:A budget_exceeded; linkedin:X budget_exceeded',
                'people_found': len(people)}])
        check('cap 0.10: budget_skipped in the report', report['report']['budget_skipped'],
              {'cap_usd': 0.1, 'pulls': 2, 'by_pull': {'A': 1, 'X': 1}, 'website': 0,
               'label_rows': 0, 'accounts': ['alpha-pm.com']})
        warnings = [line for line in err.splitlines() if line.startswith('[find] WARNING')]
        check('cap 0.10: one WARNING line', len(warnings), 1)
        line = warnings[0] if warnings else ''
        check('cap 0.10: the warning names the cap, the pulls and the account count',
              ('$0.10 budget cap' in line, '2 LinkedIn pull(s) (A 1, X 1)' in line,
               '1 account(s) are NOT marked searched' in line, '$0.165 an account' in line),
              (True, True, True, True))

    with tempfile.TemporaryDirectory() as tmp:
        _code, _report, err = _batch(tmp, label='nocap', accounts_file=None,
                                     account_domain='alpha-pm.com', clients=_fixture_clients())
        check('no budget stop: no WARNING line', '[find] WARNING' in err, False)

    # M is priced at 22 x $0.0025 + $0.02 = $0.075: it fits $0.10, not $0.05
    with tempfile.TemporaryDirectory() as tmp:
        _code, report, err = _batch(tmp, label='cap10m', accounts_file=None,
                                    account_domain='alpha-pm.com', cap_usd=0.10,
                                    clients=_fixture_clients())
        check('M at cap 0.10: runs', _stops(report, 'linkedin').get('pull:alpha-pm.com:M'), None)
    with tempfile.TemporaryDirectory() as tmp:
        _code, report, err = _batch(tmp, label='cap05m', accounts_file=None,
                                    account_domain='alpha-pm.com', cap_usd=0.05,
                                    clients=_fixture_clients())
        check('M at cap 0.05: refused by the budget, the account not marked searched',
              (_stops(report, 'linkedin').get('pull:alpha-pm.com:M'),
               [a['detail'] for a in report['report']['incomplete_accounts']]),
              ('linkedin:budget_exceeded', ['linkedin:M budget_exceeded']))
        line = next((ln for ln in err.splitlines() if ln.startswith('[find] WARNING')), '')
        check('M at cap 0.05: the warning prices the one pull',
              ('1 LinkedIn pull(s) (M 1)' in line, 'The 1 pull(s) alone are priced at $0.075' in line),
              (True, True))


def test_answers_of_nobody_still_count_as_searched() -> None:
    """`linkedin:empty` and `website:no_people` are answers: the source ran
    and the firm has nobody there. Beta (no company LinkedIn page; the
    model reads its team page and names nobody) and delta (four empty
    pulls, no team page) are marked searched with 0 people."""
    spec = _model_spec()
    extract = {d: rows for d, rows in spec['extract'].items() if d != 'beta-homes.com'}
    clients = _fixture_clients(model=FixtureModel(extract=extract, labels=spec['labels']))
    with tempfile.TemporaryDirectory() as tmp:
        code, report, _ = _batch(tmp, label='nobody', clients=clients)
        check('nobody: exit 0', code, 0)
        site = _stops(report, 'website')
        check('beta website: no_people; delta: no_team_page',
              (site.get('site:beta-homes.com'), site.get('site:delta-realty.com')),
              ('website:no_people', 'website:no_team_page'))
        check('delta pulls: all empty',
              {_stops(report, 'linkedin').get(f'pull:delta-realty.com:{k}') for k in KEYS},
              {'linkedin:empty'})
        _, accts = _rows(report['report']['accounts_csv'])
        found = {r['company_domain']: r['people_found'] for r in accts}
        check('beta and delta marked searched with 0 people',
              (found.get('beta-homes.com'), found.get('delta-realty.com')), ('0', '0'))
        check('neither stops at result',
              {'acct:beta-homes.com', 'acct:delta-realty.com'} & set(_stops(report, 'result')),
              set())


# ------------------------------------------------- bug sweep 2026-10-09


def test_unreadable_site_is_not_searched() -> None:
    """Bug 14: delta's site answers nothing at all (dower.com, preasinc.com:
    15 of 15 fetches failed) and Exa finds nothing. It stops
    website:unreadable, a source that could not run: delta stops
    result:source_failed and stays out of the accounts CSV (searched again),
    where it used to read website:no_team_page and be stamped for good."""
    clients = _fixture_clients()
    base = clients['fetch']
    clients['fetch'] = lambda url: (Page(status=0, url=url, text='')
                                    if 'delta-realty.com' in url else base(url))
    with tempfile.TemporaryDirectory() as tmp:
        code, report, _ = _batch(tmp, label='unreadable', clients=clients)
        check('unreadable: balanced exit 0', (code, report.get('balanced')), (0, True))
        check('delta website: unreadable',
              _stops(report, 'website').get('site:delta-realty.com'), 'website:unreadable')
        check('delta stops result:source_failed naming it',
              [a['detail'] for a in report['report']['incomplete_accounts']
               if a['domain'] == 'delta-realty.com'], ['website:unreadable'])
        _, accts = _rows(report['report']['accounts_csv'])
        check('delta out of the accounts CSV',
              [r['company_domain'] for r in accts], ['alpha-pm.com', 'beta-homes.com'])


class _AnswersApify:
    """Wraps the fixture Apify client; a (company page, pull key) in
    `answers` returns those items instead."""

    def __init__(self, inner, answers: dict[tuple[str, str], list[dict]]) -> None:
        self.inner, self.answers = inner, answers
        self.calls = inner.calls

    def run_actor(self, actor: str, input: dict, *, timeout_s: int | None = None):
        company = (input.get('companies') or [None])[0]
        key = find_fixtures.pull_key_for_input(input, load_config())
        if (company, key) in self.answers:
            self.calls.append((actor, input))
            return ApifyRun(actor=actor, status='SUCCEEDED', items=self.answers[(company, key)],
                            usd=0.01)
        return self.inner.run_actor(actor, input, timeout_s=timeout_s)


def _stranger(first: str, title: str, company: str = 'Vision Realty Kauai') -> dict:
    return {'firstName': first, 'lastName': 'Stranger',
            'linkedinUrl': f'https://www.linkedin.com/in/ACwAAST{first}',
            'currentPositions': [{'title': title, 'companyName': company,
                                  'companyLinkedinUrl': 'https://www.linkedin.com/company/vision-realty'}]}


def test_exa_repair_skip_when_site_found_people() -> None:
    """2026-10-23 (context/process/19-exa-cost-trim.md): with
    `exa_repair.skip_when_site_found_people`, team pages run before the
    repair, and an account whose website already gave people is not
    repaired (flag linkedin:repair_skipped); an account the website didn't
    cover still is."""
    real = find_mod.load_config

    def patched(*args, **kwargs):
        cfg = real(*args, **kwargs)
        cfg['exa_repair'] = dict(LEGACY_REPAIR, skip_when_site_found_people=True)
        return cfg

    find_mod.load_config = patched
    try:
        with tempfile.TemporaryDirectory() as tmp:
            code, report, _ = _batch(tmp, label='repair-skip', clients=_fixture_clients())
    finally:
        find_mod.load_config = real
    check('repair-skip: balanced exit 0', (code, report.get('balanced')), (0, True))
    flags = _flags(report, 'linkedin')
    check('repair-skip: beta (website gave people) skipped',
          (f'pull:beta-homes.com:{KEYS[0]}', 'linkedin:repair_skipped') in flags, True)
    check('repair-skip: delta (no website people) still repairs',
          (f'pull:delta-realty.com:{KEYS[0]}', 'linkedin:repair_none') in flags, True)


def test_wrong_company_page_repairs() -> None:
    """Bug 21: delta's company page is the wrong firm's (elpasotxrentalmanager
    pointed at ep-vision-realty: 11 rows label:different_company, 0 people,
    stamped). Every LinkedIn row is at another company, so the pulls count
    as empty and the repair runs: the homepage names the right page and the
    four pulls run once more on it. One row at the account is enough to
    keep the page (no repair)."""
    delta_page = 'https://www.linkedin.com/company/delta-realty'
    right_page = 'https://www.linkedin.com/company/delta-realty-group'
    home = (f'<html><head><title>Delta Realty</title></head><body>'
            f'<a href="{right_page}">LinkedIn</a></body></html>')
    for label, items, repaired in (
            ('strangers only', [_stranger('Olga', 'Owner'), _stranger('Lenny', 'Leasing Manager')],
             True),
            ('one at delta', [_stranger('Olga', 'Owner'),
                              _stranger('Dee', 'Owner', company='Delta Realty')], False)):
        clients = _fixture_clients()
        clients['apify'] = _AnswersApify(clients['apify'], {(delta_page, KEYS[0]): items})
        base = clients['fetch']
        clients['fetch'] = lambda url: (Page(status=200, url=url, text=home)
                                        if url == 'https://delta-realty.com/' else base(url))
        with tempfile.TemporaryDirectory() as tmp:
            code, report, _ = _batch(tmp, label=f'wrongpage-{repaired}', clients=clients)
            check(f'{label}: balanced exit 0', (code, report.get('balanced')), (0, True))
            check(f'{label}: repaired flag',
                  (f'pull:delta-realty.com:{KEYS[0]}', 'linkedin:repaired')
                  in _flags(report, 'linkedin'),
                  repaired)
            check(f'{label}: second pulls on the right page',
                  sorted(k for k in _stops(report, 'linkedin')
                         if k.startswith('pull:delta-realty.com:') and k.endswith(':r')),
                  sorted(f'pull:delta-realty.com:{k}:r' for k in KEYS) if repaired else [])

    check('M empty: repairs', find_mod._needs_repair({'M': 'linkedin:empty'}, (), ('M',)), True)
    check('M with no page: repairs', find_mod._needs_repair(
        {'M': 'linkedin:no_company_linkedin'}, (), ('M',)), True)
    check('M passed: no repair', find_mod._needs_repair({'M': 'passed'}, (), ('M',)), False)
    # the five pulls (rollback)
    check('pulls all empty: still repairs', find_mod._needs_repair(
        {k: 'linkedin:empty' for k in PULL_KEYS}, (), PULL_KEYS), True)
    rows = [SourceRecord(account=_acct('d.com'), source='linkedin', first_name='A',
                         last_name='B', job_title='Owner', company_match=False)]
    some = {**{k: 'linkedin:empty' for k in PULL_KEYS}, 'E': 'passed'}
    check('strangers only: repairs', find_mod._needs_repair(some, rows, PULL_KEYS), True)
    check('a pull that could not run: no repair',
          find_mod._needs_repair({**some, 'X': 'linkedin:budget_exceeded'}, rows, PULL_KEYS),
          False)
    check('a row of unknown company: no repair', find_mod._needs_repair(
        some, rows + [SourceRecord(account=_acct('d.com'), source='linkedin', first_name='C',
                                   last_name='D', job_title='CEO', company_match=None)],
        PULL_KEYS), False)


_UENI = 'srgpromgmt-com.ueniweb.com'
_UENI_ID = '55555555-eeee-4eee-8eee-000000000005'


def test_site_builder_account_is_stamped() -> None:
    """Bug 22: an account whose only domain is a ueniweb.com page stops
    account:no_domain and is never searched; it now goes to the accounts CSV
    with people_found 0 (its Attio record found by the host), so the bank
    stamps it and the planner's accounts:nobody_found gate skips it. Other
    text with no domain is never stamped."""
    records = find_fixtures._load(_FIX, 'accounts.json', [])
    ueni = {'id': {'record_id': _UENI_ID},
            'values': {'domains': [{'domain': _UENI}], 'name': [{'value': 'SRG PM'}]}}
    with tempfile.TemporaryDirectory() as tmp:
        attio = find_fixtures.FixtureFindAttio(records + [ueni])
        code, report, _ = _batch(tmp, label='ueni', accounts_file=None,
                                 account_domain=f'https://{_UENI}/',
                                 clients=_fixture_clients(attio=attio))
        check('ueniweb: balanced, still stopped no_domain', (code, _stops(report, 'account')),
              (0, {f'acct:https://{_UENI}/': 'account:no_domain'}))
        check('ueniweb: nothing searched, nothing spent',
              (report['cost']['accounts_searched'], report['report']['budget']['spent_usd']),
              (0, 0.0))
        _, accts = _rows(report['report']['accounts_csv'])
        check('ueniweb: one accounts CSV row, people_found 0',
              [(r['record_id'], r['company_domain'], r['people_found'], r['name_action'])
               for r in accts], [(_UENI_ID, _UENI, '0', '')])

        lines = os.path.join(tmp, 'cohort.txt')
        with open(lines, 'w') as f:
            f.write(f'{_UENI_ID}\t{_UENI}\nother-site.ueniweb.com\nnot a domain\n')
        code, report, _ = _batch(tmp, label='ueni-file', accounts_file=lines,
                                 clients=_fixture_clients(attio=attio))
        _, accts = _rows(report['report']['accounts_csv'])
        check('cohort file: the file record id is used; unknown host and bad text not written',
              [(r['record_id'], r['company_domain'], r['people_found']) for r in accts],
              [(_UENI_ID, _UENI, '0')])

        code, report, _ = _batch(tmp, label='ueni-nodot', accounts_file=None,
                                 account_domain='nodot', clients=_fixture_clients(attio=attio))
        check('bad text: no accounts CSV row', _rows(report['report']['accounts_csv'])[1], [])

    # The same company also listed by a real domain (searched, or failed and
    # left out to be retried): its own outcome decides, never a 0 row here.
    real = Account(record_id=_UENI_ID, name='SRG PM', domain='srg-pm.com', linkedin=None,
                   employee_range=None, sub_niche=[], sweep_state=None, catch_all=None,
                   email_convention=None)
    pairs = [({'domain': None, 'record_id': _UENI_ID, 'raw': _UENI}, None),
             ({'domain': 'srg-pm.com', 'record_id': None}, real)]
    check('ueniweb: a company also listed by its real domain gets no 0 row',
          find_mod._site_builder_rows(find_fixtures.FixtureFindAttio([ueni]), pairs), [])
    pairs = [({'domain': None, 'record_id': _UENI_ID, 'raw': _UENI}, None),
             ({'domain': None, 'record_id': _UENI_ID, 'raw': f'https://{_UENI}/'}, None)]
    check('ueniweb: one row per company',
          len(find_mod._site_builder_rows(find_fixtures.FixtureFindAttio([ueni]), pairs)), 1)


# ------------------------------------------------------------- the bank cap


_PERSONA_OF = {'L4': 'C-suite', 'L2': 'Leasing manager', 'L1': 'Leasing agent'}


def _found(account: Account, name: str, title: str, level: str, *, persona: str | None = None,
           found_via: str = 'linkedin', email: str | None = None) -> FoundPerson:
    first, last = name.split(' ', 1)
    return FoundPerson(account=account, first_name=first, last_name=last, job_title=title,
                       linkedin=f'https://www.linkedin.com/in/{first}-{last}'.lower(),
                       persona=persona or _PERSONA_OF[level], target_level=level,
                       role_type='Leasing', found_via=found_via,
                       record_ids=[f'li:{account.domain}:{first}{last}'], email=email)


def _big_account() -> list[FoundPerson]:
    """40 people at one account: 4 L4, 5 L3, 6 L2, 25 L1 (the big-firm L
    pull of October), each level with a known best-first answer."""
    a = _acct('big-pm.com')
    people = [
        # L4: owner (0), president (4), CFO (13) beat partner (16)
        _found(a, 'Pat Partner', 'Partner', 'L4'),
        _found(a, 'Cy Cfo', 'CFO', 'L4'),
        _found(a, 'Ola Owner', 'Owner', 'L4'),
        _found(a, 'Pru President', 'President', 'L4'),
        # L3: SVP (2) and VP (5) first; at "director of" (7) Head of leasing
        # beats Head of operations (persona order); "leasing director" (8) last
        _found(a, 'Dot Opsdir', 'Director of Operations', 'L3', persona='Head of operations'),
        _found(a, 'Rex Regional', 'Regional Leasing Director', 'L3', persona='Head of leasing'),
        _found(a, 'Lia Leasedir', 'Director of Leasing', 'L3', persona='Head of leasing'),
        _found(a, 'Vin Vp', 'VP of Leasing', 'L3', persona='Head of leasing'),
        _found(a, 'Sam Svp', 'SVP of Operations', 'L3', persona='Head of operations'),
        # L2: title first (a "leasing manager" beats a "team lead" on both
        # sources), then found_via: both, LinkedIn, website
        _found(a, 'Tia Teamlead', 'Leasing Team Lead', 'L2', found_via='linkedin, website'),
        _found(a, 'Zed Web', 'Leasing Manager', 'L2', found_via='website'),
        _found(a, 'Ula Lead', 'Leasing Lead', 'L2'),
        _found(a, 'Amy Li', 'Leasing Manager', 'L2', found_via='linkedin'),
        _found(a, 'Vic Lead', 'Leasing Lead', 'L2'),
        _found(a, 'Max Both', 'Leasing Manager', 'L2', found_via='linkedin, website'),
        # L1: consultant (0); among agents (1) a printed address first, then name
        _found(a, 'Bea Agent', 'Leasing Agent', 'L1'),
        _found(a, 'Abe Agent', 'Leasing Agent', 'L1'),
        _found(a, 'Cal Agent', 'Leasing Agent', 'L1', email='cal@big-pm.com'),
        _found(a, 'Yan Consult', 'Leasing Consultant', 'L1'),
    ]
    people += [_found(a, f'Spec Ialist{i:02d}', 'Leasing Specialist', 'L1') for i in range(11)]
    people += [_found(a, f'Asso Ciate{i:02d}', 'Leasing Associate', 'L1') for i in range(10)]
    return people


def _small_account() -> list[FoundPerson]:
    a = _acct('small-pm.com')
    return [_found(a, 'Ida Owner', 'Owner', 'L4'),
            _found(a, 'Hal Head', 'Director of Leasing', 'L3', persona='Head of leasing'),
            _found(a, 'Opal Ops', 'VP of Operations', 'L3', persona='Head of operations'),
            _found(a, 'Lou Agent', 'Leasing Agent', 'L1', found_via='website')]


def _cap_ledger() -> Ledger:
    ledger = Ledger('finder', FIND_REASONS, FIND_FLAGS)
    ledger.stage('cap')
    return ledger


def test_bank_cap_big_account() -> None:
    """The October shape: 40 candidates (25 L1 leasing agents, 6 L2, 5 L3,
    4 L4) bank at most 3 a level and 12 in all, chosen by rank; every cut
    person stops with a cap code naming them; the ledger balances."""
    big, small = _big_account(), _small_account()
    check('the big account has 40 candidates: 4 L4, 5 L3, 6 L2, 25 L1',
          [sum(1 for p in big if p.target_level == lvl) for lvl in ('L4', 'L3', 'L2', 'L1')],
          [4, 5, 6, 25])
    cfg = load_config()
    check('config: no bank cap by default (Luka 2026-10-12: bank everyone found)',
          (cfg['bank_per_level_cap'], cfg['bank_per_account_cap']), (None, None))
    ledger = _cap_ledger()
    kept, cut_rows = cap_mod.cap_people(big + small, ledger.stage('cap'), per_level=3,
                                        per_account=12)
    big_kept = [p for p in kept if p.account.domain == 'big-pm.com']
    by_level = {lvl: [p.full_name for p in big_kept if p.target_level == lvl]
                for lvl in ('L4', 'L3', 'L2', 'L1')}
    check('big: 12 banked', len(big_kept), 12)
    check('big: L4 by title priority (owner, president, CFO; partner cut)', by_level['L4'],
          ['Cy Cfo', 'Ola Owner', 'Pru President'])
    check('big: L3 SVP, VP, then Head of leasing before Head of operations', by_level['L3'],
          ['Lia Leasedir', 'Vin Vp', 'Sam Svp'])
    check('big: L2 title before found_via, then both > LinkedIn > website', by_level['L2'],
          ['Zed Web', 'Amy Li', 'Max Both'])
    check('big: L1 consultant, then the agent with a printed address, then by name',
          by_level['L1'], ['Abe Agent', 'Cal Agent', 'Yan Consult'])
    check('kept people stay in input order', kept, [p for p in big + small if p in kept])

    stage = ledger.stage('cap').to_dict()
    stops = {s['id']: s for s in stage['stopped']}
    check('28 cut, every one with a cap code', len(stops), 28)
    check('cut by level: 1 L4, 2 L3, 3 L2, 22 L1',
          [sum(1 for r in cut_rows if r['target_level'] == lvl) for lvl in ('L4', 'L3', 'L2', 'L1')],
          [1, 2, 3, 22])
    check('every cut stops cap:over_level_cap (3 x 4 levels = 12, the account cap never binds)',
          {s['reason'] for s in stops.values()}, {'cap:over_level_cap'})
    pat = stops['li:big-pm.com:PatPartner']
    check('the stop names the person, title, persona and level, then the limit',
          pat['detail'], 'Pat Partner | Partner | C-suite L4; L4: 3 already kept')
    check('the report rows carry name, title and level',
          next(r for r in cut_rows if r['id'] == 'li:big-pm.com:DotOpsdir'),
          {'domain': 'big-pm.com', 'id': 'li:big-pm.com:DotOpsdir',
           'full_name': 'Dot Opsdir', 'job_title': 'Director of Operations',
           'persona': 'Head of operations', 'target_level': 'L3', 'found_via': 'linkedin',
           'linkedin': 'https://www.linkedin.com/in/dot-opsdir', 'reason': 'cap:over_level_cap'})
    check('cut rows and ledger stops are the same people',
          sorted(r['id'] for r in cut_rows), sorted(stops))
    check('ledger: arrived 44 = passed 16 + stopped 28',
          (stage['arrived'], stage['passed'], len(stage['stopped'])), (44, 16, 28))
    check('ledger balances', ledger.balanced(), True)

    # the small account is under both caps: unchanged, in order, no stops
    check('small account unchanged', [p for p in kept if p.account.domain == 'small-pm.com'],
          small)
    check('small account: no stops', [i for i in stops if 'small-pm.com' in i], [])


def test_bank_cap_account_cap_takes_turns() -> None:
    """With 5 a level allowed, the 12-a-account cap binds: levels take
    turns (every level's best before any level's second), so the deep L1
    level never crowds out the others; the extra people stop
    cap:over_account_cap."""
    ledger = _cap_ledger()
    kept, cut_rows = cap_mod.cap_people(_big_account(), ledger.stage('cap'), per_level=5,
                                        per_account=12)
    check('12 banked, 3 per level',
          [sum(1 for p in kept if p.target_level == lvl) for lvl in ('L4', 'L3', 'L2', 'L1')],
          [3, 3, 3, 3])
    reasons = {}
    for row in cut_rows:
        reasons.setdefault(row['reason'], []).append(row['target_level'])
    check('over the level cap: L2 x1, L1 x20', sorted(reasons['cap:over_level_cap']),
          ['L1'] * 20 + ['L2'])
    check('over the account cap: each level fourth (and fifth) best',
          sorted(reasons['cap:over_account_cap']), ['L1', 'L1', 'L2', 'L2', 'L3', 'L3', 'L4'])
    check('account-cap detail names the limit',
          {s['detail'].split('; ')[-1] for s in ledger.stage('cap').to_dict()['stopped']
           if s['reason'] == 'cap:over_account_cap'}, {'12 already kept at the account'})
    check('ledger balances', ledger.balanced(), True)


def test_bank_cap_limits() -> None:
    """The caps come from config.json and must be whole numbers >= 1: a 0
    would bank nobody and stamp the account as having nobody to find. A bad
    value stops the batch before any spend (exit 2)."""
    check('config limits', cap_mod.limits({'bank_per_level_cap': 3,
                                           'bank_per_account_cap': 12}), (3, 12))
    check('null = no cap', cap_mod.limits({'bank_per_level_cap': None,
                                           'bank_per_account_cap': None}), (None, None))
    for bad in (0, -1, '3', 2.5, True):
        try:
            cap_mod.limits({'bank_per_level_cap': bad, 'bank_per_account_cap': 12})
        except ValueError:
            continue
        FAILURES.append(f'limits accepted bank_per_level_cap={bad!r}')
    with tempfile.TemporaryDirectory() as tmp, _bank_caps(0, 12):
        clients = _fixture_clients()
        code, report, err = _batch(tmp, label='badcap', clients=clients)
        check('a bad cap exits 2 with no report', (code, report), (2, {}))
        check('a bad cap says which key', 'bank_per_level_cap' in err, True)
        check('a bad cap spends nothing', clients['apify'].calls, [])


def test_bank_cap_fixture_batch() -> None:
    """The fixture batch at config.json's caps: alpha's 8 C-suite people
    bank as the best 3 (two owners, a founder), the 5 others stop
    cap:over_level_cap and are listed in the report; the accounts CSV
    counts what was banked."""
    with tempfile.TemporaryDirectory() as tmp, _bank_caps(3, 12):
        code, report, _ = _batch(tmp, label='capped', clients=_fixture_clients())
        check('capped batch exits 0, balanced', (code, report.get('balanced')), (0, True))
        cap = _stage(report, 'cap')
        check('cap: 18 arrive, 13 pass, 5 stop', (cap['arrived'], cap['passed'],
                                                   len(cap['stopped'])), (18, 13, 5))
        check('the 5 cut are alpha C-suite, all over_level_cap',
              {(s['reason'], s['detail'].split(' | ')[-1].split(';')[0]) for s in cap['stopped']},
              {('cap:over_level_cap', 'C-suite L4')})
        extra = report['report']
        _, rows = _rows(extra['people_csv'])
        alpha_l4 = [r['full_name'] for r in rows
                    if r['company_domain'] == 'alpha-pm.com' and r['target_level'] == 'L4']
        check('alpha banks the best 3 executives', alpha_l4,
              ['Bob Broker', 'Olive Own', 'Chad Chair'])
        block = extra['bank_cap']
        check('bank_cap block', {k: block[k] for k in ('per_level', 'per_account', 'found',
                                                        'banked', 'cut', 'by_reason')},
              {'per_level': 3, 'per_account': 12, 'found': 18, 'banked': 13, 'cut': 5,
               'by_reason': {'cap:over_level_cap': 5}})
        check('bank_cap lists every cut person by name, title and level',
              sorted((p['full_name'], p['job_title'], p['target_level']) for p in block['people']),
              [('Ann Able', 'CEO', 'L4'), ('Carl Cash', 'Chief Financial Officer', 'L4'),
               ('Dee Desig', 'Designated Broker', 'L4'), ('Pete Partner', 'Partner', 'L4'),
               ('Wendy Web', 'President', 'L4')])
        check('bank_cap names the account it touched', block['accounts'],
              [{'domain': 'alpha-pm.com', 'found': 15, 'banked': 10}])
        _, accts = _rows(extra['accounts_csv'])
        check('accounts CSV people_found = the banked rows',
              [(r['company_domain'], r['people_found']) for r in accts],
              [('alpha-pm.com', '10'), ('beta-homes.com', '1'), ('delta-realty.com', '0')])
        alpha_stats = next(a for a in extra['accounts'] if a['domain'] == 'alpha-pm.com')
        check('per-account stats: found vs banked',
              (alpha_stats['people_found'], alpha_stats['people_banked']), (15, 10))
        check('cost counts the banked people', report['cost']['people'], 13)


def test_default_banks_everyone() -> None:
    """Luka, 2026-10-12: "bank everyone found, searches are just limited".
    At config.json's defaults (null caps) every person found is banked:
    the cap stage passes all 18 fixture people and cuts nobody."""
    with tempfile.TemporaryDirectory() as tmp:
        code, report, _ = _batch(tmp, label='uncapped', clients=_fixture_clients())
        check('uncapped batch exits 0, balanced', (code, report.get('balanced')), (0, True))
        cap = _stage(report, 'cap')
        check('cap: 18 arrive, 18 pass, 0 stop', (cap['arrived'], cap['passed'],
                                                   len(cap['stopped'])), (18, 18, 0))
        _, rows = _rows(report['report']['people_csv'])
        alpha_l4 = [r for r in rows if r['company_domain'] == 'alpha-pm.com' and r['target_level'] == 'L4']
        check('alpha banks all 8 executives', len(alpha_l4), 8)


# ------------------------------------- the merged search (Luka, 2026-10-14)


_ALPHA_PAGE = 'https://www.linkedin.com/company/alpha-pm'
# (title, the five-pull key that used to find it) -> who labelling says it is
_M_PEOPLE = [
    ('Owner', 'X'), ('President', 'X'), ('CEO', 'E'), ('Founder', 'X'), ('Principal', 'X'),
    ('Chief Operating Officer', 'E'), ('CIO', 'E'),
    ('Director of Leasing', 'L'), ('Head of Leasing', 'L'), ('VP of Leasing', 'L'),
    ('VP of Operations', 'O'), ('Director of Operations', 'O'),
    ('Leasing Manager', 'L'), ('Leasing Team Lead', 'L'),
    ('Leasing Agent', 'A'), ('Leasing Consultant', 'A'), ('Leasing Specialist', 'A'),
    # a title list matches loosely ("Leasing", "Operations"): these come back too
    ('Property Manager', 'L'), ('Community Manager', 'L'), ('Regional Property Manager', 'O'),
]


def _m_item(i: int, title: str) -> dict:
    return {'firstName': f'P{i:02d}', 'lastName': 'Person',
            'linkedinUrl': f'https://www.linkedin.com/in/ACwAAM{i:04d}',
            'currentPositions': [{'title': title, 'companyName': 'Alpha Property Management',
                                  'companyLinkedinUrl': _ALPHA_PAGE}]}


class _KeyedApify:
    """Answers each run by its pull key; a live-looking client when `live`
    (`takes_max_charge`: the pull cache reads and writes for it only)."""

    def __init__(self, answers: dict[str, list[dict]], *, live: bool = False,
                 usd: float = 0.07) -> None:
        self.answers, self.usd = answers, usd
        self.takes_max_charge = live
        self.calls: list[tuple[str, dict]] = []

    def run_actor(self, actor: str, input: dict, *, timeout_s: int | None = None,
                  max_charge_usd: float | None = None) -> ApifyRun:
        self.calls.append((actor, input))
        key = find_fixtures.pull_key_for_input(input, load_config())
        items = [dict(i, _meta={'query': {'currentJobTitles': ['...']}})
                 for i in self.answers.get(key, [])]
        return ApifyRun(actor=actor, status='SUCCEEDED', items=items,
                        usd=self.usd if items else 0.02, run_id=f'run-{len(self.calls)}')


def _labelled(cfg: dict, apify) -> dict[str, tuple]:
    alpha = load_for_find(_fixture_clients()['attio'], [{'domain': 'alpha-pm.com',
                                                         'record_id': None}])[0][1]
    ledger = Ledger('finder', FIND_REASONS, FIND_FLAGS)
    records, _status = run_pulls([alpha], ledger.stage('linkedin'), apify=apify, config=cfg,
                                 budget=Budget(10.0, cfg['unit_cost_usd']))
    kept = find_mod.persona_mod.label_records(records, ledger.stage('label'), model=None,
                                              config=cfg)
    stops = {s['id']: s['reason'] for s in ledger.stage('label').to_dict()['stopped']}
    out = {}
    for r in records:
        persona = r.persona if r in kept else None
        out[r.job_title] = (persona, find_mod.persona_mod.level_for(persona) if persona else None,
                            stops.get(r.ledger_id))
    return out


def test_merged_pull_labels_as_before() -> None:
    """What M returns is labelled from the title alone, exactly as when the
    five pulls found the same people: owners C-suite L4, heads of leasing
    and operations L3, leasing managers L2, agents L1, and property or
    community managers never a target (label:not_target)."""
    items = [_m_item(i, title) for i, (title, _key) in enumerate(_M_PEOPLE)]
    merged = _labelled(load_config(), _KeyedApify({'M': items}))
    by_key: dict[str, list[dict]] = {}
    for item, (_title, key) in zip(items, _M_PEOPLE):
        by_key.setdefault(key, []).append(item)
    legacy_cfg = load_config()
    legacy_cfg['persona_pulls']['active'] = list(LEGACY_KEYS)
    five = _labelled(legacy_cfg, _KeyedApify(by_key))
    check('M labels every title as the five pulls did', merged, five)
    want = {
        **{t: ('C-suite', 'L4', None) for t in ('Owner', 'President', 'CEO', 'Founder',
                                                 'Principal', 'Chief Operating Officer', 'CIO')},
        **{t: ('Head of leasing', 'L3', None) for t in ('Director of Leasing', 'Head of Leasing',
                                                         'VP of Leasing')},
        **{t: ('Head of operations', 'L3', None) for t in ('VP of Operations',
                                                            'Director of Operations')},
        **{t: ('Leasing manager', 'L2', None) for t in ('Leasing Manager', 'Leasing Team Lead')},
        **{t: ('Leasing agent', 'L1', None) for t in ('Leasing Agent', 'Leasing Consultant',
                                                       'Leasing Specialist')},
        **{t: (None, None, 'label:not_target') for t in ('Property Manager', 'Community Manager',
                                                          'Regional Property Manager')},
    }
    check('personas and levels from M', merged, want)


# ------------------------------------- the repeat-search cache (2026-10-14)


def _cache_run(tmp: str, label: str, apify) -> tuple[int, dict]:
    clients = _fixture_clients(apify=apify)
    code, report, _ = _batch(tmp, label=label, accounts_file=None, account_domain='alpha-pm.com',
                             clients=clients)
    return code, report


def _pulls_files(tmp: str) -> list[str]:
    return sorted(f for f in os.listdir(tmp) if f.endswith(('-pulls.jsonl', '-pulls.json')))


def test_pull_cache_write_and_hit() -> None:
    """A live M run that found people is written to the run's own
    `<date>-<label>-pulls.jsonl` (batching off), and the next find of the
    page, a relaunch under a new label, takes it from there: no run, $0,
    linkedin:cached, the same people."""
    check('batching is off', load_config()['persona_pulls']['batch']['enabled'], False)
    items = [_m_item(i, title) for i, (title, _key) in enumerate(_M_PEOPLE)]
    with tempfile.TemporaryDirectory() as tmp:
        first = _KeyedApify({'M': items}, live=True, usd=0.07)
        code, report = _cache_run(tmp, 'wk41-find-alpha-pm-com', first)
        day = report['started'][:10]
        name = f'{day}-wk41-find-alpha-pm-com-pulls.jsonl'
        check('run 1: exit 0, one run', (code, len(first.calls)), (0, 1))
        check('run 1: the cache file carries the run label', _pulls_files(tmp), [name])
        # bank.py, round.py finder_report, round_report.py and batch.py find
        # reports by these globs: a cache file must never be taken for one
        globs = ('*-wk41-find-alpha-pm-com*.json', '*-wk41-find-*.json', '*wk41*.json')
        check('run 1: no report glob of either batch system matches the cache',
              [g for g in globs if fnmatch.fnmatch(name, g)], [])
        check('run 1: the report itself still matches them',
              all(fnmatch.fnmatch(f"{report['run_id']}.json", g) for g in globs), True)
        check('run 1: the report points at it',
              report['report']['pulls_cache'], {'path': os.path.join(tmp, name), 'entries': 1})
        check('run 1: no aside file left', [f for f in os.listdir(tmp) if f.endswith('.tmp')], [])
        report_path = os.path.join(tmp, f"{report['run_id']}.json")
        check('run 1: the report is written after the cache (the newest file of its label)',
              os.path.getmtime(report_path) >= os.path.getmtime(os.path.join(tmp, name)), True)
        with open(os.path.join(tmp, name)) as f:
            doc = json.load(f)
        entry = next(iter(doc['entries'].values()))
        check('run 1: the entry, in prepull\'s format',
              (doc['kind'], entry['company'], entry['key'], entry['run_id'], entry['usd'],
               entry['label'], len(entry['items']), any('_meta' in i for i in entry['items'])),
              ('finder-pulls-cache', 'linkedin.com/company/alpha-pm', 'M', 'run-1', 0.07,
               f'{day}-wk41-find-alpha-pm-com', len(items), False))
        check('run 1: charged the run', report['cost']['apify_usd'], 0.07)
        _, people1 = _rows(report['report']['people_csv'])

        again = _KeyedApify({'M': items}, live=True, usd=0.07)
        code, report2 = _cache_run(tmp, 'wk41-find-alpha-pm-com-2', again)
        check('run 2 (a relaunch): exit 0, no run', (code, len(again.calls)), (0, 0))
        check('run 2: flagged linkedin:cached', [
            (f['id'], f['reason']) for f in _stage(report2, 'linkedin')['flags']],
            [('pull:alpha-pm.com:M', 'linkedin:cached')])
        detail = next((f['detail'] for f in _stage(report2, 'linkedin')['flags']), '')
        check('run 2: the detail names the bill and where it is',
              (detail.startswith('run run-1 fetched '),
               detail.endswith(f'$0.0700 billed on {day}-wk41-find-alpha-pm-com, $0 here')),
              (True, True))
        check('run 2: $0 for the pull (cost identity: the bill stays on run 1)',
              (report2['cost']['apify_usd'],
               report['cost']['apify_usd'] + report2['cost']['apify_usd']), (0.0, 0.07))
        check('run 2: writes no cache of its own', (report2['report']['pulls_cache'],
                                                     _pulls_files(tmp)),
              ({'path': None, 'entries': 0}, [name]))
        _, people2 = _rows(report2['report']['people_csv'])
        check('run 2: the same people as run 1', people2, people1)

        # a corrupt file and a foreign one beside it change nothing
        for junk, body in (('junk', '{"entries": {'), ('foreign', '[1, 2, 3]'),
                           ('odd', '{"entries": {"x": {"items": "no"}}}')):
            for suffix in ('-pulls.jsonl', '-pulls.json'):
                with open(os.path.join(tmp, f'{day}-{junk}{suffix}'), 'w') as f:
                    f.write(body)
        third = _KeyedApify({'M': items}, live=True)
        code, report3 = _cache_run(tmp, 'wk41-find-alpha-pm-com-3', third)
        check('corrupt and foreign files ignored: still a hit',
              (code, len(third.calls), report3['cost']['apify_usd']), (0, 0, 0.0))

        # past cache_ttl_days: a miss, searched (and cached) again
        with open(os.path.join(tmp, name)) as f:
            doc = json.load(f)
        for e in doc['entries'].values():
            e['fetched_at'] = '2000-01-01T00:00:00Z'
        with open(os.path.join(tmp, name), 'w') as f:
            json.dump(doc, f)
        fourth = _KeyedApify({'M': items}, live=True)
        code, report4 = _cache_run(tmp, 'wk41-find-alpha-pm-com-4', fourth)
        check('older than cache_ttl_days: searched again and cached again',
              (code, len(fourth.calls), report4['report']['pulls_cache']['entries']), (0, 1, 1))


def test_pull_cache_what_is_never_cached() -> None:
    """An empty answer, a run that reached its charge ceiling, a replay
    (fixture client) and the rollback's pulls under other filters: nothing
    is written that a later find could wrongly reuse."""
    with tempfile.TemporaryDirectory() as tmp:
        empty = _KeyedApify({}, live=True)
        _code, report = _cache_run(tmp, 'empty', empty)
        check('an empty answer is not cached', (report['report']['pulls_cache']['entries'],
                                                _pulls_files(tmp)), (0, []))
    with tempfile.TemporaryDirectory() as tmp:
        items = [_m_item(i, 'Owner') for i in range(3)]
        # the soft cap is the run's ceiling: a bill at it may have cut the run short
        broke = _KeyedApify({'M': items}, live=True, usd=0.20)
        clients = _fixture_clients(apify=broke)
        _code, report, _ = _batch(tmp, label='ceiling', accounts_file=None,
                                  account_domain='alpha-pm.com', clients=clients, cap_usd=0.20)
        check('a run at its charge ceiling: capped, not cached',
              ([(f['reason'], f['detail']) for f in _stage(report, 'linkedin')['flags']],
               report['report']['pulls_cache']['entries']),
              ([('linkedin:capped', '3 items: the run reached its $0.20 charge ceiling')], 0))
    with tempfile.TemporaryDirectory() as tmp:
        items = [_m_item(i, 'Owner') for i in range(3)]
        _code, report = _cache_run(tmp, 'replay', _KeyedApify({'M': items}, live=False))
        check('a replay or stand-in client never writes the cache',
              (report['report']['pulls_cache']['entries'], _pulls_files(tmp)), (0, []))
    with tempfile.TemporaryDirectory() as tmp:
        items = [_m_item(i, 'Owner') for i in range(3)]
        _cache_run(tmp, 'm-first', _KeyedApify({'M': items}, live=True))
        with _active(LEGACY_KEYS):
            five = _KeyedApify({'X': items}, live=True)
            _code, report = _cache_run(tmp, 'five-after', five)
        check("the rollback's pulls never hit M's entry (other key, other filters)",
              (len(five.calls), [f['reason'] for f in _stage(report, 'linkedin')['flags']
                                 if f['reason'] == 'linkedin:cached']), (5, []))


def _ceiling_run(spent: float, n_items: int, usd: float, *, ttl: float | None = None):
    """One live M run for alpha-pm.com on a $0.50 budget with `spent`
    already charged (a repair after an empty first pass and Exa: $0.027):
    (linkedin flags, cache sink, budget)."""
    cfg = load_config()
    if ttl is not None:
        cfg['persona_pulls']['cache_ttl_days'] = ttl
    alpha = load_for_find(_fixture_clients()['attio'], [{'domain': 'alpha-pm.com',
                                                         'record_id': None}])[0][1]
    ledger = Ledger('finder', FIND_REASONS, FIND_FLAGS)
    budget = Budget(0.50, cfg['unit_cost_usd'])
    budget.charge('exa_company', usd=spent)
    items = [_m_item(i, 'Leasing Agent') for i in range(n_items)]
    sink: dict = {}
    run_pulls([alpha], ledger.stage('linkedin'), apify=_KeyedApify({'M': items}, live=True, usd=usd),
              config=cfg, budget=budget, cache_sink=sink, label='ceiling')
    flags = [(f['reason'], f['detail']) for f in ledger.stage('linkedin').to_dict()['flags']]
    return flags, sink, budget


def test_ceiling_after_earlier_spend() -> None:
    """Apify stops before the profile that would go over the ceiling, so a
    run cut short bills up to one profile ($0.0025) under it. With $0.027
    spent the ceiling is $0.473: 181 profiles bill $0.4725 and the 182nd
    would not fit. That run is flagged capped and never cached; a run that
    ended well under it is cached as before."""
    flags, sink, _ = _ceiling_run(0.027, 181, 0.4725)
    check('181 items at $0.4725 of a $0.473 ceiling: capped, not cached',
          (flags, sink),
          ([('linkedin:capped', '181 items: the run reached its $0.47 charge ceiling')], {}))
    flags, sink, _ = _ceiling_run(0.0063, 189, 0.4925)
    check('189 items at $0.4925 of a $0.4937 ceiling: capped, not cached',
          ([r for r, _ in flags], sink), (['linkedin:capped'], {}))
    flags, sink, _ = _ceiling_run(0.027, 50, 0.145)
    check('50 items at $0.145: under the ceiling, not capped, cached',
          (flags, len(sink)), ([], 1))


def test_cache_ttl_zero_turns_it_off() -> None:
    """`cache_ttl_days` 0 is the rollback's exact pre-2026-10-14 behaviour:
    nothing written, and a fresh entry on disk is never read."""
    _flags, sink, _ = _ceiling_run(0.0, 50, 0.145, ttl=0)
    check('ttl 0: a live run is not put in the cache sink', sink, {})
    items = [_m_item(i, title) for i, (title, _key) in enumerate(_M_PEOPLE)]
    with tempfile.TemporaryDirectory() as tmp:
        _cache_run(tmp, 'ttl-first', _KeyedApify({'M': items}, live=True))
        check('a fresh cache file exists', len(_pulls_files(tmp)), 1)
        real = find_mod.load_config

        def patched(*args, **kwargs):
            cfg = real(*args, **kwargs)
            cfg['persona_pulls']['cache_ttl_days'] = 0
            return cfg

        find_mod.load_config = patched
        try:
            again = _KeyedApify({'M': items}, live=True)
            code, report = _cache_run(tmp, 'ttl-zero', again)
        finally:
            find_mod.load_config = real
        check('ttl 0: searched live, not cached, nothing new written',
              (code, len(again.calls), report['report']['pulls_cache']['entries'],
               len(_pulls_files(tmp))), (0, 1, 0, 1))


def test_cache_entry_must_match_its_id() -> None:
    """An entry filed under page A's id but describing page B (a hand edit
    or a foreign file) is skipped: it would answer A with B's people."""
    cfg = load_config()
    fhash = pulls_mod.filter_hash('M', cfg)
    page_a, page_b = 'linkedin.com/company/alpha-pm', 'linkedin.com/company/beta-pm'
    now = pulls_mod._now_iso()

    def entry(company: str) -> dict:
        return {'company': company, 'key': 'M', 'filters': fhash, 'run_id': 'r', 'usd': 0.07,
                'fetched_at': now, 'items': [_m_item(0, 'Owner')]}

    with tempfile.TemporaryDirectory() as tmp:
        pulls_mod.write_cache(os.path.join(tmp, f'{now[:10]}-x-pulls.jsonl'),
                              {pulls_mod.cache_entry_id(page_a, 'M', fhash): entry(page_b),
                               pulls_mod.cache_entry_id(page_b, 'M', fhash): entry(page_b)},
                              label='x', ttl_days=3, written=now)
        got = pulls_mod.load_cache(tmp, ttl_days=3)
        check('only the entry whose id matches its own page, key and filters is read',
              sorted(got), [pulls_mod.cache_entry_id(page_b, 'M', fhash)])


def test_failed_cache_write_leaves_no_aside_file() -> None:
    """A write that fails part way removes its `.tmp` aside file (it carries
    the batch label, so batch-cursor's run-file glob would commit it) and
    still raises, so `find` records the error."""
    with tempfile.TemporaryDirectory() as tmp:
        path = os.path.join(tmp, '2026-10-14-b1-find-x-pulls.jsonl')
        try:
            pulls_mod.write_cache(path, {'id': {'items': [object()]}}, label='b1', ttl_days=3,
                                  written='2026-10-14T00:00:00Z')
            raised = False
        except TypeError:
            raised = True
        check('the failed write raised, and left nothing behind', (raised, os.listdir(tmp)),
              (True, []))


TESTS = (
    test_read_accounts_file, test_load_for_find, test_merge_people, test_fixture_batch,
    test_fixture_batch_rollback, test_cli_and_guards, test_no_model_path, test_source_failures,
    test_no_email_modules,
    test_main_dispatch, test_duplicate_profile_is_one_record, test_merge_name_variants,
    test_merge_bank_links, test_bank_read_failure_stops_before_spend,
    test_unanswered_label_flags_account, test_one_source_failing_keeps_the_people,
    test_every_source_failing_drops_the_account, test_budget_stop_is_not_searched,
    test_answers_of_nobody_still_count_as_searched, test_unreadable_site_is_not_searched,
    test_exa_repair_skip_when_site_found_people, test_wrong_company_page_repairs, test_site_builder_account_is_stamped,
    test_bank_cap_big_account, test_bank_cap_account_cap_takes_turns, test_bank_cap_limits,
    test_bank_cap_fixture_batch, test_default_banks_everyone, test_merged_pull_labels_as_before,
    test_pull_cache_write_and_hit, test_pull_cache_what_is_never_cached,
    test_ceiling_after_earlier_spend, test_cache_ttl_zero_turns_it_off,
    test_cache_entry_must_match_its_id, test_failed_cache_write_leaves_no_aside_file,
)


def main() -> int:
    for fn in TESTS:
        try:
            fn()
        except Exception as error:  # one broken test must not hide the others
            FAILURES.append(f'{fn.__name__} raised {type(error).__name__}: {error}')
    if FAILURES:
        print(f"{len(FAILURES)} FAILED\n")
        for f in FAILURES:
            print(f"  - {f}\n")
        return 1
    print(f"all {len(TESTS)} find tests passed")
    return 0


if __name__ == '__main__':
    sys.exit(main())
