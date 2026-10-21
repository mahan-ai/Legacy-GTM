"""
Tests for the contact step (C4, `tools/finder/contact.py`). No network,
stdlib only:

    python3 -m tools.finder.test_contact

One committed fixture world, `tools/ingest/fixtures/contact/` (attio.json,
vendors.json, picks.json), holds the nineteen WP-B picks P1..P19 and puts
each in exactly one bucket. It lives under tools/ingest/ because
tools/finder/fixtures/ belongs to another package; the same directory is
what the acceptance command passes to `--fixtures`. The main run goes
through the CLI (`main([... '--fixtures', d ...])`) exactly as an operator
would. The two catch-all control runs and the edge cases build small worlds
of their own. Write-path tests call `run_contact(apply=True, ...)`
in-process with injected fakes only, never the `--apply` flag.
"""
from __future__ import annotations

import json
import os
import tempfile
from contextlib import contextmanager

from ..ingest import report as report_mod
from ..ingest.attio import AttioError
from ..ingest.ledger import Ledger
from .config import load as load_config
from .contact import (CONTACT_STAGES, FLAGS, OUTCOMES, REASON_TO_OUTCOME, REASONS,
                      FixtureContactApify, FixtureContactAttio, FixtureQueue, PickPerson,
                      PicksError, fixture_transport, load_picks, main, parse_picks, run_contact,
                      FIXTURE_VENDOR_ENV)
from .models import Account

FAILURES: list[str] = []
TODAY = '2026-10-05'
FIXTURE_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                           'ingest', 'fixtures', 'contact')


def check(label: str, got, want) -> None:
    if got != want:
        FAILURES.append(f"{label}\n     got  {got!r}\n     want {want!r}")


def _load(name: str):
    with open(os.path.join(FIXTURE_DIR, name)) as f:
        return json.load(f)


FIXTURE_ATTIO = _load('attio.json')
FIXTURE_VENDORS = _load('vendors.json')
FIXTURE_PICKS = _load('picks.json')

# record_id -> (outcome, reason): the WP-B fixture list, P1..P19. 'found'
# is the outcome-stage pass (a paid lookup that ended in a sendable address).
EXPECTED = {
    'p01-convention': ('found_verified', 'found'),
    'p02-convention-miss': ('found_verified', 'found'),
    'p03-learned': ('found_verified', 'found'),
    'p04-not-found': ('not_found', 'contact:not_found'),
    'p05-invalid': ('invalid', 'contact:invalid'),
    'p06-catch-all': ('found_catch_all', 'found'),
    # P6 claims catchy's slot at pick time, so P7 never pays for a lookup.
    'p07-catch-all-cap': ('catch_all_cap', 'contact:catch_all_taken'),
    'p08-catch-all-taken': ('catch_all_cap', 'contact:catch_all_taken'),
    'p09-on-file-queued': ('found_verified', 'contact:on_file'),
    'p10-on-file': ('found_verified', 'contact:on_file'),
    'p11-missing': ('not_found', 'contact:no_person'),
    'p12-no-domain': ('not_found', 'contact:no_domain'),
    'p13-no-name': ('not_found', 'contact:no_name'),
    'p14-checked-recently': ('not_found', 'contact:checked_recently'),
    'p15-vendor-error': ('api_error', 'contact:api_error'),
    'p16-unverifiable': ('not_found', 'contact:unverifiable'),
    'p17-email-taken': ('not_found', 'contact:email_taken'),
    # Verified 65 days ago: re-verified, not reused as found.
    'p18-on-file-stale': ('found_verified', 'found'),
    # The account's old Catch-all says 'In sequence' but its sequence ended
    # in August: the slot is free.
    'p19-catch-all-freed': ('found_catch_all', 'found'),
}
CHECKED = {'contact_checked_at': TODAY}
# What each pick plans to write (dry) or writes (apply). None = no write.
EXPECTED_WRITES = {
    'p01-convention': {'email_addresses': ['ann.lee@alpha.example.com',
                                           'ann.lee@oldmail.example.com'],
                       'email_verification': 'Verified', 'contact_checked_at': TODAY},
    'p02-convention-miss': {'email_addresses': ['bstone@alpha.example.com'],
                            'email_verification': 'Verified', 'contact_checked_at': TODAY},
    'p03-learned': {'email_addresses': ['ned.ford@bravo.example.com'],
                    'email_verification': 'Verified', 'contact_checked_at': TODAY},
    'p04-not-found': CHECKED,
    'p05-invalid': {'contact_checked_at': TODAY, 'email_verification': 'Invalid'},
    'p06-catch-all': {'email_addresses': ['gives@catchy.example.com'],
                      'email_verification': 'Catch-all', 'contact_checked_at': TODAY},
    'p07-catch-all-cap': None,
    'p08-catch-all-taken': None,
    'p09-on-file-queued': None,
    'p10-on-file': None,
    'p11-missing': None,
    'p12-no-domain': CHECKED,
    'p13-no-name': CHECKED,
    'p14-checked-recently': None,
    'p15-vendor-error': None,
    'p16-unverifiable': CHECKED,
    'p17-email-taken': CHECKED,
    'p18-on-file-stale': {'email_verification': 'Verified', 'contact_checked_at': TODAY},
    'p19-catch-all-freed': {'email_addresses': ['pia@seqca.example.com'],
                            'email_verification': 'Catch-all', 'contact_checked_at': TODAY},
}
# Picks that reach a paid lookup (pass the pick stage).
LOOKED_UP = ['p01-convention', 'p02-convention-miss', 'p03-learned', 'p04-not-found',
             'p05-invalid', 'p06-catch-all', 'p15-vendor-error', 'p16-unverifiable',
             'p17-email-taken', 'p18-on-file-stale', 'p19-catch-all-freed']


# --------------------------------------------------------------- helpers


def _company(rid, domain=None, *, catch_all=None, convention=None):
    values = {'name': [{'value': rid}]}
    if domain:
        values['domains'] = [{'domain': domain}]
    if catch_all:
        values['catch_all'] = [{'option': {'title': catch_all}}]
    if convention:
        values['email_convention'] = [{'value': convention}]
    return {'id': {'record_id': rid}, 'values': values}


def _person(rid, first, last, company=None, *, emails=(), verification=None,
            checked=None, status=None, verified_on=None):
    values = {'name': [{'first_name': first, 'last_name': last,
                        'full_name': f'{first} {last}'.strip()}]}
    if company:
        values['company'] = [{'target_object': 'companies', 'target_record_id': company}]
    if emails:
        values['email_addresses'] = [{'email_address': e} for e in emails]
    if verification:
        values['email_verification'] = [{'option': {'title': verification}}]
        if verified_on:
            values['email_verification'][0]['active_from'] = f'{verified_on}T10:00:00.000000000Z'
    if checked:
        values['contact_checked_at'] = [{'value': checked}]
    if status:
        values['contact_status'] = [{'option': {'title': status}}]
    return {'id': {'record_id': rid}, 'values': values}


@contextmanager
def fixture_world(attio=None, vendors=None, picks=None):
    """A tempdir holding attio.json, vendors.json and picks.json, with every
    report redirected into it through the `report.RUNS_DIR` seam."""
    with tempfile.TemporaryDirectory() as d:
        for name, data in (('attio.json', attio or FIXTURE_ATTIO),
                           ('vendors.json', vendors or FIXTURE_VENDORS),
                           ('picks.json', picks if picks is not None else FIXTURE_PICKS)):
            with open(os.path.join(d, name), 'w') as f:
                json.dump(data, f)
        saved = report_mod.RUNS_DIR
        report_mod.RUNS_DIR = os.path.join(d, 'runs')
        try:
            yield d
        finally:
            report_mod.RUNS_DIR = saved


@contextmanager
def runs_redirect():
    with tempfile.TemporaryDirectory() as d:
        saved = report_mod.RUNS_DIR
        report_mod.RUNS_DIR = os.path.join(d, 'runs')
        try:
            yield d
        finally:
            report_mod.RUNS_DIR = saved


def _only_report(d: str) -> tuple[str, dict]:
    runs = os.path.join(d, 'runs', 'finder')
    names = sorted(n for n in os.listdir(runs) if n.endswith('-contact.json'))
    path = os.path.join(runs, names[-1])
    with open(path) as f:
        return path, json.load(f)


def _stage(report: dict, name: str) -> dict:
    return next(s for s in report['stages'] if s['name'] == name)


def _rows(report: dict) -> dict:
    return {r['record_id']: r for r in report['report']['rows']}


def _balanced(label: str, report: dict) -> None:
    check(f'{label}: balanced', report['balanced'], True)
    for s in report['stages']:
        check(f"{label}: {s['name']} arrived = passed + stopped",
              s['arrived'], s['passed'] + len(s['stopped']))


def _fakes(attio_data=None, vendors=None, *, dry_run=False, queue_fail=()):
    """Injected fixture clients, plus a transport that records every vendor
    request so a test can prove a pick cost nothing."""
    attio_data = attio_data or FIXTURE_ATTIO
    vendors = vendors or FIXTURE_VENDORS
    attio = FixtureContactAttio(attio_data, dry_run=dry_run)
    queue = FixtureQueue(attio_data.get('queue') or [], dry_run=dry_run, fail=queue_fail)
    inner = fixture_transport(vendors)
    sent: list[tuple[str, dict]] = []

    def transport(url, headers, body):
        sent.append((url, body))
        return inner(url, headers, body)

    return dict(attio=attio, apify=FixtureContactApify(vendors, load_config()),
                transport=transport, vendor_env=dict(FIXTURE_VENDOR_ENV),
                queue=queue), sent


def _vendor_text(fakes: dict, sent: list) -> str:
    """Everything any vendor was asked, lowercased, for 'never asked' checks."""
    return json.dumps([c[1] for c in fakes['apify'].calls] + [b for _, b in sent]).lower()


# ------------------------------------------------------------------ tests


def test_vocabulary_shape():
    check('every stage has reasons', set(REASONS), set(CONTACT_STAGES))
    check('every stage has flags', set(FLAGS), set(CONTACT_STAGES))
    for code, outcome in REASON_TO_OUTCOME.items():
        check(f'{code} maps into OUTCOMES', outcome in OUTCOMES, True)
    own = REASONS['pick'] | REASONS['outcome'] | REASONS['write'] | REASONS['queue']
    for code in own:
        if code in ('contact:on_file', 'contact:already_queued', 'contact:queue_failed'):
            continue
        check(f'{code} has an outcome', code in REASON_TO_OUTCOME, True)
    check('outcomes are the C4 six', OUTCOMES,
          ('found_verified', 'found_catch_all', 'not_found', 'invalid', 'catch_all_cap',
           'api_error'))
    Ledger('finder-contact', REASONS, FLAGS)  # constructs without a LedgerError


def test_pick_person_ledger_id():
    acct = Account(record_id='c', name='c', domain='c.com', linkedin=None, employee_range=None,
                   sub_niche=[], sweep_state=None, catch_all=None, email_convention=None)
    check('PickPerson ledgers the record id',
          PickPerson(account=acct, first_name='A', last_name='B', record_id='rec-1').ledger_id,
          'rec-1')


def test_fixture_files():
    picks = load_picks(os.path.join(FIXTURE_DIR, 'picks.json'))
    check('fixture: nineteen picks P1..P19', [p.record_id for p in picks], list(EXPECTED))
    check('fixture: P11 is absent from Attio',
          'p11-missing' in {r['id']['record_id'] for r in FIXTURE_ATTIO['people']}, False)
    check('fixture: every pick carries exactly one campaign id',
          {len(p.campaign_ids) for p in picks}, {1})


def test_load_picks_shapes():
    with tempfile.TemporaryDirectory() as d:
        listed = os.path.join(d, 'list.json')
        with open(listed, 'w') as f:
            json.dump([{'record_id': 'a', 'campaign_id': '9'}], f)
        picks = load_picks(listed)
        check('a bare list loads', [p.record_id for p in picks], ['a'])
        check('needs_contact missing reads True', picks[0].needs_contact, True)
        check('campaign_id becomes campaign_ids', picks[0].campaign_ids, ['9'])
        check('ledger_id is the record id', picks[0].ledger_id, 'a')
        wrapped = os.path.join(d, 'wrapped.json')
        with open(wrapped, 'w') as f:
            json.dump({'picks': [{'record_id': 'b', 'campaign_ids': ['7']}]}, f)
        check('a {"picks": [...]} object loads', [p.record_id for p in load_picks(wrapped)], ['b'])
    for bad, why in ((42, 'not a list/dict'), ({'nope': []}, 'dict without picks'),
                     ([{'account_id': 'x'}], 'no record_id'),
                     ([{'record_id': 'a'}, {'record_id': 'a'}], 'duplicate')):
        try:
            parse_picks(bad)
            FAILURES.append(f'PicksError expected: {why}')
        except PicksError:
            pass
    check('needs_contact "false" string', parse_picks([{'record_id': 'a',
                                                       'needs_contact': 'false'}])[0].needs_contact,
          False)


def test_fixture_cli_dry_run():
    """The acceptance shape: the committed directory, through the CLI."""
    with runs_redirect() as d:
        code = main(['--fixtures', FIXTURE_DIR, '--picks', os.path.join(FIXTURE_DIR, 'picks.json'),
                     '--label', 't', '--today', TODAY])
        check('fixture dry run exits 0', code, 0)
        path, report = _only_report(d)
        check('report path ends -t-contact.json', path.endswith('-t-contact.json'), True)
        _balanced('fixture dry run', report)
        check('report applied is False', report['applied'], False)
        check('stages in order', [s['name'] for s in report['stages']], list(CONTACT_STAGES))
        extra = report['report']
        rows = _rows(report)
        check('one row per pick, file order', [r['record_id'] for r in extra['rows']],
              [p['record_id'] for p in FIXTURE_PICKS['picks']])
        for rid, (outcome, reason) in EXPECTED.items():
            check(f'{rid} outcome', rows[rid]['outcome'], outcome)
            check(f'{rid} reason', rows[rid]['reason'], reason)
            check(f'{rid} planned write', rows[rid]['writes'], EXPECTED_WRITES[rid])
        for r in extra['rows']:
            check(f"{r['record_id']} outcome is closed", r['outcome'] in OUTCOMES, True)
        counts = extra['outcome_counts']
        check('outcome_counts sum to the pick count', sum(counts.values()), len(EXPECTED))
        check('every outcome reachable across the fixture', counts,
              {'found_verified': 6, 'found_catch_all': 2, 'not_found': 7,
               'invalid': 1, 'catch_all_cap': 2, 'api_error': 1})
        check('replace lists every non-found pick',
              sorted(extra['replace']),
              sorted(rid for rid, (o, _) in EXPECTED.items() if not o.startswith('found_')))
        check('dry run writes nothing', [r['record_id'] for r in extra['rows'] if r['written']], [])
        check('stage counts',
              {s['name']: (s['arrived'], s['passed']) for s in report['stages']},
              {'pick': (19, 11), 'recheck': (1, 1), 'convention': (10, 3), 'finders': (7, 5),
               'verify': (8, 4), 'refind': (0, 0), 'reverify': (0, 0), 'outcome': (11, 6),
               'write': (12, 12), 'queue': (8, 7)})
        stops = {s['name']: {x['id']: x['reason'] for x in s['stopped']} for s in report['stages']}
        check('P2: convention candidate not verified', stops['convention'].get('p02-convention-miss'),
              'convention:not_verified')
        check('P4/P5/P15/P16/P17/P19: no pattern at their domains',
              sorted(i for i, r in stops['convention'].items() if r == 'convention:no_pattern'),
              ['p04-not-found', 'p05-invalid', 'p15-vendor-error', 'p16-unverifiable',
               'p17-email-taken', 'p19-catch-all-freed'])
        check('P18 (re-check) skips convention and finders',
              'p18-on-file-stale' in json.dumps([_stage(report, 'convention'),
                                                  _stage(report, 'finders')]), False)
        check('finders stops', stops['finders'],
              {'p04-not-found': 'finder:not_found', 'p15-vendor-error': 'finder:vendor_error'})
        check('verify stops', stops['verify'],
              {'p05-invalid': 'verify:invalid', 'p06-catch-all': 'verify:catch_all',
               'p16-unverifiable': 'verify:unknown', 'p19-catch-all-freed': 'verify:catch_all'})
        flags = {(f['id'], f['reason']) for f in _stage(report, 'convention')['flags']}
        check('P3: convention learned from the account', ('p03-learned', 'convention:pattern_learned')
              in flags, True)
        check('P6: catch-all domain skips the convention verify',
              sorted(i for i, r in flags if r == 'convention:catch_all_domain'),
              ['p06-catch-all'])
        check('queue: P9 already queued',
              [(s['id'], s['reason']) for s in _stage(report, 'queue')['stopped']],
              [('p09-on-file-queued', 'contact:already_queued')])
        check('queue: who passes', {rid: rows[rid]['queue'] for rid in EXPECTED if rows[rid]['queue']},
              {'p01-convention': 'queued', 'p02-convention-miss': 'queued', 'p03-learned': 'queued',
               'p06-catch-all': 'queued', 'p09-on-file-queued': 'already_present',
               'p10-on-file': 'queued', 'p18-on-file-stale': 'queued',
               'p19-catch-all-freed': 'queued'})
        check('P7 is not queued', rows['p07-catch-all-cap']['queue'], None)
        check('P17 is not queued', rows['p17-email-taken']['queue'], None)
        check('pick flags: only P18 is stale (P9/P10 verified 2026-09-20)',
              [(f['id'], f['reason'], f['detail']) for f in _stage(report, 'pick')['flags']],
              [('p18-on-file-stale', 'contact:stale_on_file', 'Verified set 65 days ago')])
        check('email sources', {rid: rows[rid]['email_source'] for rid in
                                ('p01-convention', 'p02-convention-miss', 'p03-learned',
                                 'p05-invalid', 'p06-catch-all', 'p09-on-file-queued',
                                 'p10-on-file', 'p18-on-file-stale')},
              {'p01-convention': 'convention', 'p02-convention-miss': 'findymail',
               'p03-learned': 'convention', 'p05-invalid': 'anymailfinder',
               'p06-catch-all': 'convention', 'p09-on-file-queued': 'on_file',
               'p10-on-file': 'on_file', 'p18-on-file-stale': 'on_file'})
        check('P7 cap detail names the slot holder', rows['p07-catch-all-cap']['detail'],
              'held by p06-catch-all')
        check('P8 detail names the slot holder', rows['p08-catch-all-taken']['detail'],
              'held by x-heldca-holder')
        check('P17 email_taken names the other record',
              'x-email-owner' in rows['p17-email-taken']['detail'], True)
        check('P15 detail carries the vendor stop',
              rows['p15-vendor-error']['detail'].startswith('finder:vendor_error'), True)
        check('P10 costs nothing', rows['p10-on-file']['cost_usd_est'], 0.0)
        check('P18 costs one verify', rows['p18-on-file-stale']['cost_usd_est'],
              load_config()['unit_cost_usd']['verify'])
        check('re-check block', extra['rechecked'],
              {'picks': 1, 'still_sendable': 1, 'fell_through': 0, 'replaced': 0})
        check('P18 is re-verified on the recheck stage, never the main verify',
              (_stage(report, 'recheck')['passed'],
               'p18-on-file-stale' in json.dumps(_stage(report, 'verify'))), (1, False))
        check('on-file and skipped picks cost nothing',
              {rid: rows[rid]['cost_usd_est'] for rid in EXPECTED if rid not in LOOKED_UP},
              {rid: 0.0 for rid in EXPECTED if rid not in LOOKED_UP})
        check('catch-all map: known values only, no probe needed', extra['catch_all'],
              {'alpha.example.com': 'No', 'bravo.example.com': 'No',
               'nopattern.example.com': 'No', 'catchy.example.com': 'Yes',
               'vendorerr.example.com': 'No', 'seqca.example.com': 'Yes'})
        check('no catch-all control run', extra['catch_all_control'], {})
        check('P3: learned convention write-back recorded as skipped (dry)',
              [(w['domain'], w['email_convention'], w['written'], w['skipped'])
               for w in extra['attio_writes']],
              [('bravo.example.com', 'first.last', [], ['email_convention'])])
        check('learned convention reported', extra['conventions'].get('bravo.example.com'),
              'first.last')
        check('cost block', sorted(report['cost']), ['by_kind', 'found', 'total_usd', 'usd_per_found'])
        check('cost found counts paid finds, not the re-check', report['cost']['found'], 5)
        check('a paid find is saved as it lands',
              any(n.endswith('-t-contact-finds.jsonl')
                  for n in os.listdir(os.path.join(d, 'runs', 'finder'))), True)


def test_skipped_picks_call_no_vendor():
    """P7/P8 (slot taken), P9/P10 (on file), P11-P14: zero vendor calls."""
    with tempfile.TemporaryDirectory() as d:
        fakes, sent = _fakes(dry_run=True)
        code, report = run_contact(picks=FIXTURE_PICKS['picks'], apply=False, label='t',
                                   today=TODAY, runs_directory=d, **fakes)
        check('injected dry exit 0', code, 0)
        asked = _vendor_text(fakes, sent)
        for needle, who in (('heldca.example.com', 'P8'), ('iris', 'P8'), ('jones', 'P7'),
                            ('zoe', 'P9'),
                            ('yan', 'P10'), ('nia', 'P12'), ('rae', 'P14'), ('shaw', 'P14')):
            check(f'{who}: no vendor was asked about {needle}', needle in asked, False)
        check('dry run: zero merge calls', fakes['attio'].merge_calls, [])
        check('dry run: zero queue POSTs', fakes['queue'].posts, [])


def test_apply_write_payloads():
    with tempfile.TemporaryDirectory() as d:
        fakes, _ = _fakes(dry_run=False)
        code, report = run_contact(picks=FIXTURE_PICKS['picks'], apply=True, label='t',
                                   today=TODAY, runs_directory=d, **fakes)
        check('apply exit 0', code, 0)
        _balanced('apply', report)
        people = {rid: values for obj, rid, values in fakes['attio'].merge_calls if obj == 'people'}
        check('P1: new address first, then the old ones; Verified; checked today',
              people.get('p01-convention'), EXPECTED_WRITES['p01-convention'])
        check('every person write matches the plan',
              people, {rid: v for rid, v in EXPECTED_WRITES.items() if v is not None})
        check('Invalid only on P5',
              [rid for rid, v in people.items() if v.get('email_verification') == 'Invalid'],
              ['p05-invalid'])
        check('name is never written', any('name' in v for v in people.values()), False)
        check('queue POSTs: found + on-file, minus the already queued',
              fakes['queue'].posts, ['p01-convention', 'p02-convention-miss', 'p03-learned',
                                     'p06-catch-all', 'p10-on-file', 'p18-on-file-stale',
                                     'p19-catch-all-freed'])
        companies = {rid: v for obj, rid, v in fakes['attio'].merge_calls if obj == 'companies'}
        check('company facts under apply: bravo learns its convention', companies,
              {'c-bravo': {'email_convention': 'first.last'}})
        rows = _rows(report)
        check('written flag on a found pick', rows['p01-convention']['written'], True)


def test_apply_write_failure():
    class FailingAttio(FixtureContactAttio):
        def merge(self, obj, record_id, values):
            if record_id == 'p01-convention':
                raise AttioError('PUT -> 400: synthetic')
            return super().merge(obj, record_id, values)

    with tempfile.TemporaryDirectory() as d:
        fakes, _ = _fakes(dry_run=False)
        fakes['attio'] = FailingAttio(FIXTURE_ATTIO, dry_run=False)
        code, report = run_contact(picks=FIXTURE_PICKS['picks'], apply=True, label='t',
                                   today=TODAY, runs_directory=d, **fakes)
        rows = _rows(report)
        _balanced('write failure', report)
        check('failed write on a find reads api_error', rows['p01-convention']['outcome'], 'api_error')
        check('failed write reason', rows['p01-convention']['reason'], 'contact:write_failed')
        check('a failed write is never queued', 'p01-convention' in fakes['queue'].posts, False)
        check('write stage stop', [(s['id'], s['reason']) for s in _stage(report, 'write')['stopped']],
              [('p01-convention', 'contact:write_failed')])
        check('the others still queue', fakes['queue'].posts,
              ['p02-convention-miss', 'p03-learned', 'p06-catch-all', 'p10-on-file',
               'p18-on-file-stale', 'p19-catch-all-freed'])


def test_queue_failure():
    with tempfile.TemporaryDirectory() as d:
        fakes, _ = _fakes(dry_run=False, queue_fail=('p02-convention-miss',))
        code, report = run_contact(picks=FIXTURE_PICKS['picks'], apply=True, label='t',
                                   today=TODAY, runs_directory=d, **fakes)
        _balanced('queue failure', report)
        stops = [(s['id'], s['reason'], s['detail']) for s in _stage(report, 'queue')['stopped']]
        check('queue_failed carries last_error',
              ('p02-convention-miss', 'contact:queue_failed', 'fixture: queue write refused') in stops,
              True)
        check('queue failure keeps the found outcome',
              _rows(report)['p02-convention-miss']['outcome'], 'found_verified')


def _probe_world(domain: str, catch_all, garbage: str) -> tuple[dict, dict, list]:
    """One pick at a domain whose catch-all is unknown: no convention, so
    Findymail finds the address and the control decides the grade."""
    attio = {'companies': [_company('c-probe', domain, catch_all=catch_all)],
             'people': [_person('p-probe', 'Amy', 'Bell', 'c-probe')], 'queue': []}
    address = f'amy.bell@{domain}'
    vendors = {'verify': {address: 'valid'}, 'garbage': {domain: garbage},
               'finds': {'findymail': {f'amy bell@{domain}': address}}, 'vendor_errors': []}
    return attio, vendors, [{'record_id': 'p-probe', 'account_id': 'c-probe',
                             'campaign_ids': ['1'], 'needs_contact': True}]


def test_probe_failed_run():
    attio, vendors, picks = _probe_world('probefail.example.com', None, 'failed_run')
    with fixture_world(attio, vendors, picks) as d:
        code = main(['--fixtures', d, '--picks', os.path.join(d, 'picks.json'),
                     '--label', 't', '--today', TODAY])
        _, report = _only_report(d)
        _balanced('probe failed', report)
        check('probe failed: exit 0', code, 0)
        row = _rows(report)['p-probe']
        check('probe failed: the control reads Error', report['report']['catch_all'],
              {'probefail.example.com': 'Error'})
        check('probe failed: verify stop',
              [(s['id'], s['reason']) for s in _stage(report, 'verify')['stopped']],
              [('p-probe', 'verify:catch_all_probe_failed')])
        check('probe failed: api_error / contact:api_error', (row['outcome'], row['reason']),
              ('api_error', 'contact:api_error'))
        check('probe failed: no person write', row['writes'], None)
        check("probe failed: no catch_all written to the company ('Error' never is)",
              report['report']['attio_writes'], [])


def test_probe_ok_run():
    attio, vendors, picks = _probe_world('probeok.example.com', 'Unknown', 'invalid')
    with fixture_world(attio, vendors, picks) as d:
        code = main(['--fixtures', d, '--picks', os.path.join(d, 'picks.json'),
                     '--label', 't', '--today', TODAY])
        _, report = _only_report(d)
        _balanced('probe ok', report)
        check('probe ok: exit 0', code, 0)
        row = _rows(report)['p-probe']
        check('probe ok: the control reads No', report['report']['catch_all'],
              {'probeok.example.com': 'No'})
        check('probe ok: found_verified', (row['outcome'], row['reason']), ('found_verified', 'found'))
        # bug sweep 2026-10-09 #29: vulnv alone can only ever say No, so its
        # verdict is used in the run and never stored as a fact
        check("probe ok: a vulnv-only 'No' is never written back",
              [(w['domain'], w['catch_all'], 'catch_all' in w['skipped'])
               for w in report['report']['attio_writes']],
              [('probeok.example.com', None, False)])
        check('probe ok: the control evidence is in the report',
              list(report['report']['catch_all_control']), ['probeok.example.com'])
    with tempfile.TemporaryDirectory() as d:
        fakes, _ = _fakes(attio, vendors, dry_run=False)
        run_contact(picks=picks, apply=True, label='t', today=TODAY, runs_directory=d, **fakes)
        companies = {rid: v for obj, rid, v in fakes['attio'].merge_calls if obj == 'companies'}
        check("probe ok under apply, no MX answer: no catch_all written to the company",
              companies.get('c-probe', {}).get('catch_all'), None)
    for mx, want in ((['reject', 'unknown', 'unknown'], 'No'), (['unknown'] * 3, None)):
        with tempfile.TemporaryDirectory() as d:
            fakes, _ = _fakes(attio, vendors, dry_run=False)
            run_contact(picks=picks, apply=True, label='t', today=TODAY, runs_directory=d,
                        mx_probe=lambda domain, addresses, mx=mx: list(mx), **fakes)
            companies = {rid: v for obj, rid, v in fakes['attio'].merge_calls
                         if obj == 'companies'}
            check(f"probe ok under apply, MX {mx}: catch_all written {want}",
                  companies.get('c-probe', {}).get('catch_all'), want)


def test_vendor_errors_never_lock_a_pick_out():
    """2026-10-08: a vendor's error answer (Prospeo's documented 400
    INSUFFICIENT_CREDITS, a 500, a 401) is a refusal or an error, never a
    miss, so a pick that no vendor ever answered ends api_error and writes
    no contact_checked_at (the 30-day lockout). Misses beside a refusal
    are not stamped either (2026-10-21: a refusal leaves the lookup
    incomplete). Every vendor
    answer is in the row and counted by status in the report."""
    domain = 'errs.example.com'
    attio = {'companies': [_company('c-errs', domain, catch_all='No')],
             'people': [_person('p-errors', 'Eve', 'Err', 'c-errs'),
                        _person('p-miss', 'Max', 'Miss', 'c-errs')], 'queue': []}
    vendors = {'verify': {}, 'garbage': {}, 'finds': {}, 'vendor_errors': []}
    picks = [{'record_id': rid, 'account_id': 'c-errs', 'campaign_ids': ['1'],
              'needs_contact': True} for rid in ('p-errors', 'p-miss')]
    from .http import Response

    def transport(url, headers, body):
        if 'prospeo.io' in url:   # one call answers both picks
            return Response(status=400, body={'error': True, 'error_code': 'INSUFFICIENT_CREDITS'},
                            text='{"error": true, "error_code": "INSUFFICIENT_CREDITS"}')
        miss = 'Max' in json.dumps(body)
        if 'findymail' in url:
            return (Response(status=200, body={'contact': None}, text='') if miss else
                    Response(status=500, body={'message': 'Server Error'}, text=''))
        return (Response(status=200, body={'email': None, 'email_status': 'not_found'}, text='')
                if miss else Response(status=401, body={'error': 'unauthorized',
                                                        'message': 'Missing or invalid API key.'},
                                      text=''))

    with tempfile.TemporaryDirectory() as d:
        fakes, _ = _fakes(attio, vendors, dry_run=True)
        fakes['transport'] = transport
        code, report = run_contact(picks=picks, apply=False, label='t', today=TODAY,
                                   runs_directory=d, **fakes)
        _balanced('vendor errors', report)
        check('vendor errors: exit 0', code, 0)
        rows = _rows(report)
        check('no vendor answered: api_error, never not_found',
              (rows['p-errors']['outcome'], rows['p-errors']['reason']),
              ('api_error', 'contact:api_error'))
        check('no vendor answered: the finder stop names the refusal',
              rows['p-errors']['detail'], 'finder:credits_exhausted')
        check('no vendor answered: no contact_checked_at (no 30-day lockout)',
              rows['p-errors']['writes'], None)
        # 2026-10-21: Prospeo's INSUFFICIENT_CREDITS is a refusal, so even
        # the other rungs' misses leave the lookup incomplete: not stamped.
        check('misses beside a refusal: api_error, not stamped',
              (rows['p-miss']['outcome'], rows['p-miss']['writes']), ('api_error', None))
        check('every vendor answer is on the row, with its status',
              [(c['vendor'], c['http_status'], c['verdict']) for c in rows['p-errors']['vendor_calls']],
              [('findymail', 500, 'error'), ('prospeo', 400, 'refused'),
               ('anymailfinder', 401, 'error')])
        check('the report counts answers by vendor and status',
              report['report']['vendor_http_status'],
              {'findymail': {'200 not_found': 1, '500 error': 1},
               'prospeo': {'400 refused': 2},
               'anymailfinder': {'200 not_found': 1, '401 error': 1}})


def test_budget_cap_zero():
    with runs_redirect() as d:
        code = main(['--fixtures', FIXTURE_DIR, '--picks', os.path.join(FIXTURE_DIR, 'picks.json'),
                     '--label', 't', '--today', TODAY, '--cap-usd', '0'])
        _, report = _only_report(d)
        rows = _rows(report)
        _balanced('cap 0', report)
        check('cap 0: exit 0', code, 0)
        check('cap 0: nothing spent', report['cost']['total_usd'], 0.0)
        for rid in LOOKED_UP:
            check(f'cap 0: {rid} budget_exceeded', (rows[rid]['outcome'], rows[rid]['reason']),
                  ('api_error', 'contact:budget_exceeded'))
            check(f'cap 0: {rid} not written', rows[rid]['writes'], None)
        check('cap 0: on-file still found at $0', rows['p10-on-file']['outcome'], 'found_verified')
    with tempfile.TemporaryDirectory() as d:
        fakes, sent = _fakes(dry_run=True)
        run_contact(picks=FIXTURE_PICKS['picks'], apply=False, label='t', cap_usd=0,
                    today=TODAY, runs_directory=d, **fakes)
        check('cap 0: zero verifier runs', fakes['apify'].calls, [])
        check('cap 0: zero finder requests', sent, [])


def _enrollment(rid, person, company, last_contacted):
    return {'id': {'record_id': rid}, 'values': {
        'person': [{'target_object': 'people', 'target_record_id': person}],
        'company': [{'target_object': 'companies', 'target_record_id': company}],
        'outcome': [{'option': {'title': 'Active'}}],
        'last_contacted': [{'value': last_contacted}]}}


def test_edge_world():
    """Behaviours outside P1..P19 that the vocabulary still promises: the
    stale needs_contact flag, the catch-all slot held only by a sequence
    that is active by pre-flight's rule (not by a stale 'In sequence'
    status), and one address found for two picks in one run."""
    attio = {
        'companies': [_company('c-a', 'a.example.com', catch_all='No', convention='first.last'),
                      _company('c-ca', 'ca.example.com', catch_all='Yes'),
                      _company('c-ca2', 'ca2.example.com', catch_all='Yes'),
                      _company('c-b', 'b.example.com', catch_all='No')],
        'people': [
            _person('e-stale', 'Lou', 'Nash', 'c-a'),
            _person('e-onfile-ca', 'Jon', 'Lowe', 'c-ca', emails=['jon@ca.example.com'],
                    verification='Catch-all', verified_on='2026-09-25'),
            _person('e-holder', 'Kay', 'Moss', 'c-ca', emails=['kay@ca.example.com'],
                    verification='Catch-all', verified_on='2026-09-25'),
            _person('e-onfile-ca2', 'Ben', 'Hart', 'c-ca2', emails=['ben@ca2.example.com'],
                    verification='Catch-all', verified_on='2026-09-25'),
            _person('e-old-seq', 'Liz', 'Pope', 'c-ca2', emails=['liz@ca2.example.com'],
                    verification='Catch-all', verified_on='2026-07-01', status='In sequence'),
            _person('e-twin-1', 'Al', 'Ray', 'c-b'),
            _person('e-twin-2', 'Al', 'Raye', 'c-b'),
        ],
        'enrollments': [_enrollment('n-1', 'e-holder', 'c-ca', '2026-10-01'),
                        _enrollment('n-2', 'e-old-seq', 'c-ca2', '2026-08-01')],
        'queue': [],
    }
    vendors = {'verify': {'lou.nash@a.example.com': 'valid', 'al@b.example.com': 'valid'},
               'garbage': {}, 'finds': {'findymail': {'al ray@b.example.com': 'al@b.example.com',
                                                      'al raye@b.example.com': 'al@b.example.com'}},
               'vendor_errors': []}
    picks = [{'record_id': 'e-stale', 'account_id': 'c-a', 'needs_contact': False},
             {'record_id': 'e-onfile-ca', 'account_id': 'c-ca', 'needs_contact': False},
             {'record_id': 'e-onfile-ca2', 'account_id': 'c-ca2', 'needs_contact': False},
             {'record_id': 'e-twin-1', 'account_id': 'c-b'},
             {'record_id': 'e-twin-2', 'account_id': 'c-b'}]
    with fixture_world(attio, vendors, picks) as d:
        main(['--fixtures', d, '--picks', os.path.join(d, 'picks.json'), '--label', 't',
              '--today', TODAY])
        _, report = _only_report(d)
        _balanced('edge', report)
        rows = _rows(report)
        check('stale needs_contact flagged and looked up',
              ([(f['id'], f['reason']) for f in _stage(report, 'pick')['flags']],
               rows['e-stale']['outcome']),
              ([('e-stale', 'contact:needs_contact_stale')], 'found_verified'))
        check('on-file Catch-all, slot held by an active enrollment: catch_all_taken, no write',
              (rows['e-onfile-ca']['outcome'], rows['e-onfile-ca']['reason'],
               rows['e-onfile-ca']['detail'], rows['e-onfile-ca']['writes']),
              ('catch_all_cap', 'contact:catch_all_taken', 'held by e-holder', None))
        check("a stale 'In sequence' status (sequence ended in August) holds no slot",
              (rows['e-onfile-ca2']['outcome'], rows['e-onfile-ca2']['reason']),
              ('found_catch_all', 'contact:on_file'))
        check('first of two picks with one address keeps it',
              rows['e-twin-1']['outcome'], 'found_verified')
        check('the second is email_taken, naming the first',
              (rows['e-twin-2']['reason'], 'e-twin-1' in rows['e-twin-2']['detail']),
              ('contact:email_taken', True))


def test_known_catch_all_one_lookup():
    """Three lookups at a known catch_all=Yes account: only the first pays;
    the other two stop at pick, write nothing, and no vendor hears of them."""
    attio = {'companies': [_company('c-k', 'k.example.com', catch_all='Yes')],
             'people': [_person('k1', 'Ada', 'Ames', 'c-k'), _person('k2', 'Bea', 'Bolt', 'c-k'),
                        _person('k3', 'Cy', 'Cole', 'c-k')], 'queue': []}
    vendors = {'verify': {'ada@k.example.com': 'valid', 'bea@k.example.com': 'valid',
                          'cy@k.example.com': 'valid'},
               'garbage': {}, 'vendor_errors': [],
               'finds': {'findymail': {'ada ames@k.example.com': 'ada@k.example.com',
                                       'bea bolt@k.example.com': 'bea@k.example.com',
                                       'cy cole@k.example.com': 'cy@k.example.com'}}}
    picks = [{'record_id': r, 'account_id': 'c-k', 'campaign_ids': ['1']} for r in ('k1', 'k2', 'k3')]
    with tempfile.TemporaryDirectory() as d:
        fakes, sent = _fakes(attio, vendors, dry_run=False)
        code, report = run_contact(picks=picks, apply=True, label='t', today=TODAY,
                                   runs_directory=d, **fakes)
        _balanced('known catch-all', report)
        rows = _rows(report)
        check('known catch-all: outcomes',
              {r: (rows[r]['outcome'], rows[r]['reason'], rows[r]['writes'] is None)
               for r in rows},
              {'k1': ('found_catch_all', 'found', False),
               'k2': ('catch_all_cap', 'contact:catch_all_taken', True),
               'k3': ('catch_all_cap', 'contact:catch_all_taken', True)})
        asked = _vendor_text(fakes, sent)
        check('known catch-all: no vendor asked about k2/k3',
              ('bolt' in asked, 'cole' in asked), (False, False))
        check('known catch-all: only k1 written',
              [rid for _, rid, _ in fakes['attio'].merge_calls], ['k1'])


def test_probed_catch_all_cap():
    """An account whose catch-all is learned by this run's control: both
    picks pay, the second address is graded Catch-all and capped, and the
    cap writes nothing (no 30-day lockout: the lookup did not fail)."""
    attio = {'companies': [_company('c-u', 'u.example.com')],
             'people': [_person('u1', 'Dee', 'Dunn', 'c-u'), _person('u2', 'Eli', 'Earl', 'c-u')],
             'queue': []}
    vendors = {'verify': {'dee@u.example.com': 'valid', 'eli@u.example.com': 'valid'},
               'garbage': {'u.example.com': 'valid'}, 'vendor_errors': [],
               'finds': {'findymail': {'dee dunn@u.example.com': 'dee@u.example.com',
                                       'eli earl@u.example.com': 'eli@u.example.com'}}}
    picks = [{'record_id': r, 'account_id': 'c-u', 'campaign_ids': ['1']} for r in ('u1', 'u2')]
    with fixture_world(attio, vendors, picks) as d:
        main(['--fixtures', d, '--picks', os.path.join(d, 'picks.json'), '--label', 't',
              '--today', TODAY])
        _, report = _only_report(d)
        _balanced('probed catch-all', report)
        rows = _rows(report)
        check('probed: the control reads Yes', report['report']['catch_all'], {'u.example.com': 'Yes'})
        check('probed: first keeps the slot', (rows['u1']['outcome'], rows['u1']['reason']),
              ('found_catch_all', 'found'))
        check('probed: second is capped, writes nothing, names the holder',
              (rows['u2']['outcome'], rows['u2']['reason'], rows['u2']['writes'],
               rows['u2']['detail']),
              ('catch_all_cap', 'contact:catch_all_cap', None, 'held by u1'))


def test_stale_on_file():
    """Sendable addresses on file older than 30 days (or undated) are
    re-verified, never reported as found as they stand; 30 days is still
    fresh; a stale Catch-all claims its account's slot at pick time. A
    rejected one (s-invalid) falls through to a lookup (I7, 2026-10-05)."""
    attio = {
        'companies': [_company('c-s', 's.example.com', catch_all='No'),
                      _company('c-y', 'y.example.com', catch_all='Yes')],
        'people': [
            _person('s-invalid', 'Fay', 'Fox', 'c-s', emails=['fay@s.example.com'],
                    verification='Verified', verified_on='2026-08-01'),
            _person('s-nodate', 'Gil', 'Gray', 'c-s', emails=['gil@s.example.com'],
                    verification='Verified'),
            _person('s-30days', 'Hal', 'Hunt', 'c-s', emails=['hal@s.example.com'],
                    verification='Verified', verified_on='2026-09-05'),
            _person('s-ca-stale', 'Ivy', 'Irwin', 'c-y', emails=['ivy@y.example.com'],
                    verification='Catch-all', verified_on='2026-08-01'),
            _person('s-ca-next', 'Joe', 'Jett', 'c-y'),
        ],
        'queue': [],
    }
    vendors = {'verify': {'fay@s.example.com': 'invalid', 'gil@s.example.com': 'valid',
                          'ivy@y.example.com': 'valid'},
               'garbage': {}, 'finds': {}, 'vendor_errors': []}
    picks = [{'record_id': r, 'campaign_ids': ['1']} for r in
             ('s-invalid', 's-nodate', 's-30days', 's-ca-stale', 's-ca-next')]
    with tempfile.TemporaryDirectory() as d:
        fakes, sent = _fakes(attio, vendors, dry_run=False)
        code, report = run_contact(picks=picks, apply=True, label='t', today=TODAY,
                                   runs_directory=d, **fakes)
        check('stale: exit 0', code, 0)
        _balanced('stale', report)
        rows = _rows(report)
        check('stale: outcomes',
              {r: (rows[r]['outcome'], rows[r]['reason']) for r in rows},
              {'s-invalid': ('not_found', 'contact:not_found'),
               's-nodate': ('found_verified', 'found'),
               's-30days': ('found_verified', 'contact:on_file'),
               's-ca-stale': ('found_catch_all', 'found'),
               's-ca-next': ('catch_all_cap', 'contact:catch_all_taken')})
        check('stale: flags', [(f['id'], f['detail']) for f in _stage(report, 'pick')['flags']],
              [('s-invalid', 'Verified set 65 days ago'), ('s-nodate', 'Verified with no date'),
               ('s-ca-stale', 'Catch-all set 65 days ago')])
        people = {rid: v for obj, rid, v in fakes['attio'].merge_calls if obj == 'people'}
        check('stale: writes (the address itself is never rewritten)', people,
              {'s-invalid': {'contact_checked_at': TODAY, 'email_verification': 'Invalid'},
               's-nodate': {'email_verification': 'Verified', 'contact_checked_at': TODAY},
               's-ca-stale': {'email_verification': 'Catch-all', 'contact_checked_at': TODAY}})
        check('stale: queue', fakes['queue'].posts, ['s-nodate', 's-30days', 's-ca-stale'])
        # The re-verify is one run over the three stale addresses; Fay's
        # fall-through then tries the convention gil@/hal@ teach ('first',
        # which rebuilds her dead address and is rejected again) and the
        # waterfall, which finds nothing.
        check('stale: the recheck run, then the convention verify for the fall-through',
              [sorted(c[1]['emails']) for c in fakes['apify'].calls],
              [['fay@s.example.com', 'gil@s.example.com', 'ivy@y.example.com'],
               ['fay@s.example.com']])
        check('stale: the finders are asked about the fall-through only',
              sorted({json.dumps(body, sort_keys=True).count('Fay') > 0 for _, body in sent}),
              [True])


def test_stale_invalid_falls_through():
    """I7 (2026-10-05): a stale on-file address is re-verified first; when
    vulnv rejects it the pick is NOT left at `invalid` (pre-flight would
    hold it `gate:stale_verification` forever): the dead address is dropped,
    teaches no convention, and the pick is looked up through the waterfall.
    Found: the new address goes first, the dead one is removed. Not found:
    `Invalid` is still written so the stale grade is never re-checked."""
    attio = {
        'companies': [_company('c-f', 'f.example.com', catch_all='No')],
        'people': [
            _person('f-moved', 'Max', 'Moe', 'c-f',
                    emails=['ned.old@f.example.com', 'max@other.example.com'],
                    verification='Verified', verified_on='2026-08-01'),
            _person('f-gone', 'Ned', 'Nye', 'c-f', emails=['ned@f.example.com'],
                    verification='Catch-all', verified_on='2026-07-01'),
        ],
        'queue': [],
    }
    vendors = {'verify': {'ned.old@f.example.com': 'invalid', 'ned@f.example.com': 'invalid',
                          'max.moe@f.example.com': 'valid'},
               'garbage': {}, 'vendor_errors': [],
               'finds': {'findymail': {'max moe@f.example.com': 'max.moe@f.example.com'}}}
    picks = [{'record_id': 'f-moved', 'account_id': 'c-f', 'campaign_ids': ['1'],
              'needs_contact': True},
             {'record_id': 'f-gone', 'account_id': 'c-f', 'campaign_id': '2',
              'needs_contact': True}]
    with tempfile.TemporaryDirectory() as d:
        fakes, sent = _fakes(attio, vendors, dry_run=False)
        code, report = run_contact(picks=picks, apply=True, label='t', today=TODAY,
                                   runs_directory=d, **fakes)
        check('fall-through: exit 0', code, 0)
        _balanced('fall-through', report)
        rows = _rows(report)
        check('fall-through: outcomes',
              {r: (rows[r]['outcome'], rows[r]['reason']) for r in rows},
              {'f-moved': ('found_verified', 'found'), 'f-gone': ('not_found', 'contact:not_found')})
        check('fall-through: recheck stops and flags',
              ([(s['id'], s['reason']) for s in _stage(report, 'recheck')['stopped']],
               [(f['id'], f['reason']) for f in _stage(report, 'recheck')['flags']]),
              ([('f-moved', 'verify:invalid'), ('f-gone', 'verify:invalid')],
               [('f-moved', 'contact:recheck_fell_through'),
                ('f-gone', 'contact:recheck_fell_through')]))
        check('fall-through: a rejected address teaches no convention',
              [(s['id'], s['reason']) for s in _stage(report, 'convention')['stopped']],
              [('f-moved', 'convention:no_pattern'), ('f-gone', 'convention:no_pattern')])
        check('fall-through: the new address came from the waterfall',
              (rows['f-moved']['email'], rows['f-moved']['email_source'],
               rows['f-moved']['recheck_invalid']),
              ('max.moe@f.example.com', 'findymail', 'ned.old@f.example.com'))
        people = {rid: v for obj, rid, v in fakes['attio'].merge_calls if obj == 'people'}
        check('fall-through: writes (dead address dropped; Invalid kept on a miss)', people,
              {'f-moved': {'email_addresses': ['max.moe@f.example.com', 'max@other.example.com'],
                           'email_verification': 'Verified', 'contact_checked_at': TODAY},
               'f-gone': {'contact_checked_at': TODAY, 'email_verification': 'Invalid'}})
        check('fall-through: only the found pick is queued', fakes['queue'].posts, ['f-moved'])
        check('fall-through: re-check block', report['report']['rechecked'],
              {'picks': 2, 'still_sendable': 0, 'fell_through': 2, 'replaced': 1})
        check('fall-through: verify runs (the recheck, then the found address)',
              [sorted(c[1]['emails']) for c in fakes['apify'].calls],
              [['ned.old@f.example.com', 'ned@f.example.com'], ['max.moe@f.example.com']])
        check('fall-through: both picks carry their one campaign id (old campaign_id read)',
              {r: rows[r]['campaign_ids'] for r in rows}, {'f-moved': ['1'], 'f-gone': ['2']})
        unit = load_config()['unit_cost_usd']
        check('fall-through: the found pick pays two verifies and its find',
              rows['f-moved']['cost_usd_est'],
              round(2 * unit['verify'] + unit.get('findymail_find', 0.0), 6))


def test_pending_site_email():
    """2026-10-08: a team-page address ingest banked as `Unknown` (or any
    address on file with no grade) at the account's own domain is checked
    with vulnv before any paid finder. Valid: used, nothing paid, only the
    grade and the check date written, and its pattern teaches the
    colleagues looked up in the same run. Invalid: falls through and the
    dead address is dropped. Not confirmed: falls through, never Invalid."""
    attio = {
        'companies': [_company('c-p', 'p.example.com', catch_all='No'),
                      _company('c-q', 'q.example.com', catch_all='No')],
        'people': [
            _person('p-ok', 'Ann', 'Lee', 'c-p', emails=['ann@p.example.com'],
                    verification='Unknown'),
            _person('p-bad', 'Bob', 'Ray', 'c-p', emails=['bob.r@p.example.com'],
                    verification='Unknown'),
            _person('p-colleague', 'Cal', 'Fox', 'c-p'),
            _person('q-unsure', 'Cy', 'Doe', 'c-q', emails=['cy@q.example.com']),
            _person('q-elsewhere', 'Di', 'Ng', 'c-q', emails=['di@gmail.com'],
                    verification='Unknown'),
        ],
        'queue': [],
    }
    vendors = {'verify': {'ann@p.example.com': 'valid', 'bob.r@p.example.com': 'invalid',
                          'bob@p.example.com': 'invalid', 'cal@p.example.com': 'valid',
                          'cy@q.example.com': 'error', 'bob.ray@p.example.com': 'valid'},
               'garbage': {}, 'vendor_errors': [],
               'finds': {'findymail': {'bob ray@p.example.com': 'bob.ray@p.example.com'}}}
    picks = [{'record_id': rid, 'account_id': rid.startswith('p') and 'c-p' or 'c-q',
              'campaign_ids': ['1'], 'needs_contact': True}
             for rid in ('p-ok', 'p-bad', 'p-colleague', 'q-unsure', 'q-elsewhere')]
    with tempfile.TemporaryDirectory() as d:
        fakes, sent = _fakes(attio, vendors, dry_run=False)
        code, report = run_contact(picks=picks, apply=True, label='t', today=TODAY,
                                   runs_directory=d, **fakes)
        check('pending: exit 0', code, 0)
        _balanced('pending', report)
        rows = _rows(report)
        check('pending: outcomes and sources',
              {r: (rows[r]['outcome'], rows[r]['email'], rows[r]['email_source']) for r in rows},
              {'p-ok': ('found_verified', 'ann@p.example.com', 'on_file'),
               'p-bad': ('found_verified', 'bob.ray@p.example.com', 'findymail'),
               'p-colleague': ('found_verified', 'cal@p.example.com', 'convention'),
               'q-unsure': ('not_found', None, None),
               'q-elsewhere': ('not_found', None, None)})
        check('pending: flagged at pick (an address at another domain is not pending)',
              sorted(f['id'] for f in _stage(report, 'pick')['flags']
                     if f['reason'] == 'contact:pending_on_file'),
              ['p-bad', 'p-ok', 'q-unsure'])
        check('pending: the first verify run is the three on-file addresses',
              sorted(fakes['apify'].calls[0][1]['emails']),
              ['ann@p.example.com', 'bob.r@p.example.com', 'cy@q.example.com'])
        check('pending: invalid and unconfirmed fall through',
              sorted((f['id'], f['detail'].split(';')[0]) for f in _stage(report, 'recheck')['flags']
                     if f['reason'] == 'contact:recheck_fell_through'),
              [('p-bad', 'bob.r@p.example.com rejected'),
               ('q-unsure', 'cy@q.example.com not confirmed')])
        check('pending: the confirmed address taught the colleague the pattern',
              [f['detail'] for f in _stage(report, 'convention')['flags']
               if f['reason'] == 'convention:pattern_learned'], ['first'])
        people = {rid: v for obj, rid, v in fakes['attio'].merge_calls if obj == 'people'}
        check('pending: writes', people, {
            'p-ok': {'email_verification': 'Verified', 'contact_checked_at': TODAY},
            'p-bad': {'email_addresses': ['bob.ray@p.example.com'],
                      'email_verification': 'Verified', 'contact_checked_at': TODAY},
            'p-colleague': {'email_addresses': ['cal@p.example.com'],
                            'email_verification': 'Verified', 'contact_checked_at': TODAY},
            'q-unsure': {'contact_checked_at': TODAY},
            'q-elsewhere': {'contact_checked_at': TODAY}})
        check('pending: findymail asked only for the rows nothing free resolved',
              sorted(b['name'] for u, b in sent if 'findymail' in u),
              ['Bob Ray', 'Cy Doe', 'Di Ng'])
        check('pending: report block', report['report']['pending_on_file'],
              {'picks': 3, 'used': 1, 'fell_through': 2})


class EntryAttio(FixtureContactAttio):
    """`email_verification` as Attio stores it (probed live 2026-10-08 on a
    real person): writing the option the select already holds keeps its
    value entry and `active_from`; `[]` clears it; any other option opens a
    new entry dated now."""

    def merge(self, obj, record_id, values):
        super().merge(obj, record_id, values)
        record = self.by_ids(obj, [record_id]).get(record_id)
        grade = values.get('email_verification')
        if record is None or grade is None:
            return None
        held = record['values'].get('email_verification') or []
        if grade == []:
            record['values']['email_verification'] = []
        elif not held or held[0]['option']['title'] != grade:
            record['values']['email_verification'] = [
                {'option': {'title': grade}, 'active_from': f'{TODAY}T12:00:00.000000000Z'}]
        return None


def test_regrade_reads_fresh():
    """2026-10-08: a stale Verified re-verified Verified was written back
    with the same option, Attio kept the August entry, and pre-flight held
    12 approved picks `gate:stale_verification` ("set 66 days ago") on the
    day they were re-checked. A grade equal to the one held is cleared, then
    written, so it reads 0 days old; a changed grade needs no clear."""
    from datetime import date
    from ..ingest.preflight import verification_age_days
    attio = {
        'companies': [_company('c-r', 'r.example.com', catch_all='No')],
        'people': [
            # re-verified on file, same grade
            _person('r-same', 'Ron', 'Reed', 'c-r', emails=['ron@r.example.com'],
                    verification='Verified', verified_on='2026-08-01'),
            # old address rejected, a new one found Verified: same grade too
            _person('r-moved', 'Sue', 'Ray', 'c-r', emails=['sue.old@r.example.com'],
                    verification='Verified', verified_on='2026-08-01'),
            # Catch-all re-graded Verified: the grade changes, one write
            _person('r-changed', 'Tia', 'Tam', 'c-r', emails=['tia@r.example.com'],
                    verification='Catch-all', verified_on='2026-08-01'),
        ],
        'queue': [],
    }
    vendors = {'verify': {'ron@r.example.com': 'valid', 'tia@r.example.com': 'valid',
                          'sue.ray@r.example.com': 'valid'},
               'garbage': {}, 'vendor_errors': [],
               'finds': {'findymail': {'sue ray@r.example.com': 'sue.ray@r.example.com'}}}
    picks = [{'record_id': r, 'campaign_ids': ['1']} for r in ('r-same', 'r-moved', 'r-changed')]
    with tempfile.TemporaryDirectory() as d:
        fakes, _ = _fakes(attio, vendors, dry_run=False)
        fakes['attio'] = EntryAttio(attio, dry_run=False)
        code, report = run_contact(picks=picks, apply=True, label='t', today=TODAY,
                                   runs_directory=d, **fakes)
        check('regrade: exit 0', code, 0)
        _balanced('regrade', report)
        rows = _rows(report)
        check('regrade: all three found Verified',
              {r: (rows[r]['outcome'], rows[r]['reason']) for r in rows},
              {r: ('found_verified', 'found') for r in ('r-same', 'r-moved', 'r-changed')})
        after = fakes['attio'].by_ids('people', list(rows))
        check("regrade: pre-flight's age reads 0 days for every re-graded pick",
              {r: verification_age_days(after[r], date.fromisoformat(TODAY)) for r in after},
              {'r-same': 0, 'r-moved': 0, 'r-changed': 0})
        calls: dict[str, list] = {}
        for obj, rid, values in fakes['attio'].merge_calls:
            if obj == 'people':
                calls.setdefault(rid, []).append(list(values))
        check('regrade: a same grade is cleared first; a changed grade is one write', calls,
              {'r-same': [['email_verification'], ['email_verification', 'contact_checked_at']],
               'r-moved': [['email_verification'],
                           ['email_addresses', 'email_verification', 'contact_checked_at']],
               'r-changed': [['email_verification', 'contact_checked_at']]})
        check('regrade: write flags', [f['id'] for f in _stage(report, 'write')['flags']],
              ['r-same', 'r-moved'])


def test_reverify_age_matches_preflight():
    from ..ingest.preflight import STALE_VERIFICATION_DAYS
    from .contact import STALE_DAYS
    check('STALE_DAYS is pre-flight\'s limit', STALE_DAYS, STALE_VERIFICATION_DAYS)


def test_duplicate_record_id():
    picks = [{'record_id': 'p01-convention'}, {'record_id': 'p01-convention'}]
    with fixture_world(picks=picks) as d:
        code = main(['--fixtures', d, '--picks', os.path.join(d, 'picks.json'),
                     '--label', 't', '--today', TODAY])
        check('duplicate record_id exits 1', code, 1)
        _, report = _only_report(d)
        check('duplicate: report carries the error', 'duplicate' in report['report'].get('error', ''),
              True)
        check('duplicate: empty ledger', all(s['arrived'] == 0 for s in report['stages']), True)


def test_apply_with_fixtures_refused():
    with fixture_world() as d:
        code = main(['--fixtures', d, '--picks', os.path.join(d, 'picks.json'), '--apply'])
        check('--apply with --fixtures exits 2', code, 2)
        check('--apply with --fixtures writes nothing', os.path.exists(os.path.join(d, 'runs')),
              False)


def test_needs_contact_missing():
    picks = [{'record_id': 'p01-convention', 'account_id': 'c-alpha'}]
    with fixture_world(picks=picks) as d:
        main(['--fixtures', d, '--picks', os.path.join(d, 'picks.json'), '--label', 't',
              '--today', TODAY])
        _, report = _only_report(d)
        row = report['report']['rows'][0]
        check('needs_contact missing reads True', row['needs_contact_in_plan'], True)
        check('needs_contact missing: no stale flag', _stage(report, 'pick')['flags'], [])
        check('needs_contact missing: looked up', row['outcome'], 'found_verified')


def test_setup_failure():
    class BrokenAttio(FixtureContactAttio):
        def by_ids(self, obj, ids):
            raise AttioError('POST /objects/people/records/query -> 500')

    with tempfile.TemporaryDirectory() as d:
        fakes, _ = _fakes(dry_run=True)
        fakes['attio'] = BrokenAttio(FIXTURE_ATTIO)
        code, report = run_contact(picks=FIXTURE_PICKS['picks'][:3], apply=False, label='t',
                                   today=TODAY, runs_directory=d, **fakes)
        check('setup failure exits 1', code, 1)
        check('setup failure: report written', any(n.endswith('-t-contact.json')
                                                   for n in os.listdir(d)), True)
        check('setup failure: every pick contact:setup_failed / api_error',
              {(r['reason'], r['outcome']) for r in report['report']['rows']},
              {('contact:setup_failed', 'api_error')})
        check('setup failure: pick stage balances', report['balanced'], True)


def test_invalid_find_gets_the_later_vendors():
    """Bug sweep 2026-10-09 #10. A fresh find vulnv rejects goes once more
    through the vendors after the one that found it (all of them for a
    pattern guess); Invalid and the lockout are written only when that
    fails too. A vendor's find vulnv rejects at an accept-all domain is
    Unknown, with no lockout."""
    attio = {'companies': [_company('c-ref', 'refind.example.com', catch_all='No'),
                           _company('c-rep', 'repeat.example.com', catch_all='No'),
                           _company('c-cay', 'cay.example.com', catch_all='Yes',
                                    convention='first.last'),
                           _company('c-cay2', 'cay2.example.com', catch_all='Yes')],
             'people': [_person('p-later', 'Pam', 'Reed', 'c-ref'),
                        _person('p-repeat', 'Ray', 'Dunn', 'c-rep'),
                        _person('p-guess', 'Sam', 'Cole', 'c-cay'),
                        _person('p-ca', 'Tia', 'Ross', 'c-cay2')], 'queue': []}
    vendors = {'verify': {'pam@refind.example.com': 'invalid',
                          'pam.reed@refind.example.com': 'valid',
                          'ray@repeat.example.com': 'invalid',
                          'sam.cole@cay.example.com': 'invalid',
                          'scole@cay.example.com': 'valid',
                          'tia.ross@cay2.example.com': 'invalid'},
               'garbage': {}, 'vendor_errors': [],
               'finds': {'findymail': {'pam reed@refind.example.com': 'pam@refind.example.com',
                                       'ray dunn@repeat.example.com': 'ray@repeat.example.com',
                                       'sam cole@cay.example.com': 'scole@cay.example.com',
                                       'tia ross@cay2.example.com': 'tia.ross@cay2.example.com'},
                         'anymailfinder': {
                             'pam reed@refind.example.com': 'pam.reed@refind.example.com',
                             'ray dunn@repeat.example.com': 'ray@repeat.example.com'}}}
    picks = [{'record_id': r, 'campaign_ids': ['1']}
             for r in ('p-later', 'p-repeat', 'p-guess', 'p-ca')]
    with tempfile.TemporaryDirectory() as d:
        fakes, _ = _fakes(attio, vendors, dry_run=True)
        code, report = run_contact(picks=picks, apply=False, label='t', today=TODAY,
                                   runs_directory=d, **fakes)
        _balanced('second pass', report)
        check('second pass: exit 0', code, 0)
        rows = _rows(report)
        check('second pass: outcomes',
              {r: (rows[r]['outcome'], rows[r]['reason'], rows[r]['email']) for r in rows},
              {'p-later': ('found_verified', 'found', 'pam.reed@refind.example.com'),
               'p-repeat': ('invalid', 'contact:invalid', 'ray@repeat.example.com'),
               'p-guess': ('found_catch_all', 'found', 'scole@cay.example.com'),
               'p-ca': ('not_found', 'contact:unconfirmed', 'tia.ross@cay2.example.com')})
        check('second pass: writes',
              {r: rows[r]['writes'] for r in rows},
              {'p-later': {'email_addresses': ['pam.reed@refind.example.com'],
                           'email_verification': 'Verified', 'contact_checked_at': TODAY},
               'p-repeat': {'contact_checked_at': TODAY, 'email_verification': 'Invalid'},
               'p-guess': {'email_addresses': ['scole@cay.example.com'],
                           'email_verification': 'Catch-all', 'contact_checked_at': TODAY},
               'p-ca': None})
        check('second pass: p-later asked only the vendors after findymail',
              [c['vendor'] for c in rows['p-later']['vendor_calls']],
              ['findymail', 'prospeo', 'anymailfinder'])
        check('second pass: a pattern guess starts at the first vendor',
              [c['vendor'] for c in rows['p-guess']['vendor_calls']], ['findymail'])
        check('second pass: the dead address answered again is screened out',
              [(f['id'], f['detail']) for f in _stage(report, 'refind')['flags']
               if f['reason'] == 'finder:rejected_find'],
              [('p-repeat', 'anymailfinder ray@repeat.example.com: '
                            'the address vulnv just rejected')])
        check('second pass: stage counts',
              {n: (_stage(report, n)['arrived'], _stage(report, n)['passed'])
               for n in ('refind', 'reverify')},
              {'refind': (3, 2), 'reverify': (2, 1)})
        check('second pass: report block', report['report']['second_pass'],
              {'picks': 3, 'found': 2})


def test_shared_inbox_is_not_a_find():
    """Bug sweep 2026-10-09 #17: Findymail returned whisperhollow@ for Marci
    Patton and it was queued. A vendor's address with no trace of the name
    (or a role word) is screened out before verify; the next vendor is
    asked."""
    attio = {'companies': [_company('c-s', 's.example.com', catch_all='No')],
             'people': [_person('p-s', 'Marci', 'Patton', 'c-s')], 'queue': []}
    vendors = {'verify': {'whisperhollow@s.example.com': 'valid',
                          'marci.patton@s.example.com': 'valid'},
               'garbage': {}, 'vendor_errors': [],
               'finds': {'findymail': {'marci patton@s.example.com': 'whisperhollow@s.example.com'},
                         'anymailfinder': {'marci patton@s.example.com':
                                           'marci.patton@s.example.com'}}}
    with tempfile.TemporaryDirectory() as d:
        fakes, _ = _fakes(attio, vendors, dry_run=True)
        code, report = run_contact(picks=[{'record_id': 'p-s', 'campaign_ids': ['1']}],
                                   apply=False, label='t', today=TODAY, runs_directory=d, **fakes)
        _balanced('shared inbox', report)
        row = _rows(report)['p-s']
        check('shared inbox: the next vendor found her own address',
              (row['outcome'], row['email'], row['email_source']),
              ('found_verified', 'marci.patton@s.example.com', 'anymailfinder'))
        check('shared inbox: flagged on the finders stage',
              [f['reason'] for f in _stage(report, 'finders')['flags']], ['finder:rejected_find'])


def test_find_abroad_is_not_this_person():
    """Audit 2026-10-10 fix 10: ryangreer@mcgrath.com.au was sent for
    McGrath Property Group of Madison, WI. A find in another country than
    the account's domain is a miss: the next vendor is asked."""
    attio = {'companies': [_company('c-m', 'mcgrathpg.com', catch_all='No')],
             'people': [_person('p-m', 'Ryan', 'Greer', 'c-m')], 'queue': []}
    vendors = {'verify': {'ryangreer@mcgrath.com.au': 'valid', 'ryan@mcgrathpg.com': 'valid'},
               'garbage': {}, 'vendor_errors': [],
               'finds': {'findymail': {'ryan greer@mcgrathpg.com': 'ryangreer@mcgrath.com.au'},
                         'anymailfinder': {'ryan greer@mcgrathpg.com': 'ryan@mcgrathpg.com'}}}
    with tempfile.TemporaryDirectory() as d:
        fakes, _ = _fakes(attio, vendors, dry_run=True)
        code, report = run_contact(picks=[{'record_id': 'p-m', 'campaign_ids': ['1']}],
                                   apply=False, label='t', today=TODAY, runs_directory=d, **fakes)
        _balanced('find abroad', report)
        row = _rows(report)['p-m']
        check('find abroad: the home address from the next vendor',
              (row['outcome'], row['email'], row['email_source']),
              ('found_verified', 'ryan@mcgrathpg.com', 'anymailfinder'))
        check('find abroad: flagged on the finders stage',
              [f['reason'] for f in _stage(report, 'finders')['flags']],
              ['finder:foreign_domain'])
        check('find abroad: never verified',
              'mcgrath.com.au' in json.dumps(fakes['apify'].calls), False)


def test_vendor_error_stamps_when_the_rest_missed():
    """Audit 2026-10-10 fix 1, revising bug sweep 2026-10-09 #15. b17's 19
    dead slots: Prospeo answered 400 INTERNAL_ERROR (twice: the batch is
    retried once) and every other rung said not found. That miss is
    complete: stamped, so the planner refills the slot (unstamped, the pick
    came back every run). Still never stamped: a lookup no vendor answered
    (a true outage), or one where a vendor that answered found an address
    (the errored vendor could still have changed the result)."""
    attio = {'companies': [_company('c-e', 'e.example.com', catch_all='No')],
             'people': [_person('p-e', 'Eva', 'Lund', 'c-e')], 'queue': []}
    vendors = {'verify': {}, 'garbage': {}, 'finds': {}, 'vendor_errors': []}
    picks = [{'record_id': 'p-e', 'campaign_ids': ['1']}]
    from .http import Response
    internal = Response(status=400, body={'error': True, 'error_code': 'INTERNAL_ERROR'},
                        text='{"error": true, "error_code": "INTERNAL_ERROR"}')
    server = Response(status=500, body={'message': 'Server Error'}, text='')
    asked: list[str] = []

    def transport(url, headers, body):
        asked.append(url)
        if 'prospeo.io' in url:
            return internal
        if 'findymail' in url:
            return Response(status=200, body={'contact': None}, text='')
        return Response(status=200, body={'email': None, 'email_status': 'not_found'}, text='')

    def run(transport_fn):
        """apply=True against the in-memory fakes: what Attio would get."""
        with tempfile.TemporaryDirectory() as d:
            fakes, _ = _fakes(attio, vendors, dry_run=False)
            fakes['transport'] = transport_fn
            code, report = run_contact(picks=picks, apply=True, label='t', today=TODAY,
                                       runs_directory=d, **fakes)
            people = {rid: v for obj, rid, v in fakes['attio'].merge_calls if obj == 'people'}
            return report, _rows(report)['p-e'], people.get('p-e')

    # one vendor errors, the others say not found: stamped
    report, row, written = run(transport)
    _balanced('one vendor error', report)
    check('one vendor error: prospeo asked twice', sum('prospeo.io' in u for u in asked), 2)
    check('one vendor error, the rest not found: not_found, stamped',
          (row['outcome'], row['reason'], row['writes']), ('not_found', 'contact:not_found', CHECKED))
    check('one vendor error: contact_checked_at written under apply', written, CHECKED)
    check('one vendor error: the error stays visible on the row',
          [(c['vendor'], c['http_status'], c['verdict']) for c in row['vendor_calls']],
          [('findymail', 200, 'not_found'), ('prospeo', 400, 'error'),
           ('anymailfinder', 200, 'not_found')])

    # every vendor errors: a true outage, api_error, nothing written
    report, row, written = run(lambda url, headers, body:
                               internal if 'prospeo.io' in url else server)
    _balanced('every vendor error', report)
    check('every vendor errors: api_error, not stamped',
          (row['outcome'], row['reason'], row['writes'], written),
          ('api_error', 'contact:api_error', None, None))
    check('every vendor errors: the detail names the stop',
          row['detail'].startswith('finder:vendor_error'), True)

    # a vendor errors and another finds an address vulnv rejects: the
    # errored vendor might have had a better one, so no Invalid, no stamp
    def transport_found(url, headers, body):
        if 'findymail' in url:
            return server
        if 'prospeo.io' in url:
            ids = [r['identifier'] for r in body.get('data') or []]
            return Response(status=200, body={
                'error': False, 'not_matched': [], 'invalid_datapoints': [],
                'matched': [{'identifier': i, 'person': {'email': {
                    'status': 'VERIFIED', 'revealed': True, 'email': 'eva@e.example.com'}}}
                    for i in ids]}, text='')
        return Response(status=200, body={'email': None, 'email_status': 'not_found'}, text='')

    report, row, written = run(transport_found)
    _balanced('error then a rejected find', report)
    check('error, then a find vulnv rejects: api_error, nothing written',
          (row['outcome'], row['reason'], written), ('api_error', 'contact:api_error', None))
    check('error, then a find vulnv rejects: the detail names the error',
          'findymail http_500' in row['detail'], True)

    # Prospeo's invalid_datapoints is a standing answer ("cannot try this
    # record"), not an outage: the others' misses still stamp, or the pick
    # would come back every run
    def transport_idp(url, headers, body):
        if 'prospeo.io' in url:
            ids = [r['identifier'] for r in body.get('data') or []]
            return Response(status=200, body={'error': False, 'matched': [], 'not_matched': [],
                                              'invalid_datapoints': ids}, text='')
        return transport(url, headers, body)

    report, row, written = run(transport_idp)
    check('invalid_datapoints: a miss elsewhere still stamps',
          (row['outcome'], row['reason'], row['writes']),
          ('not_found', 'contact:not_found', CHECKED))

    # Bug hunt 2026-10-21: Findymail out of credits (HTTP 402) while Prospeo
    # and Anymailfinder miss. The best rung never tried: incomplete,
    # api_error, nothing stamped (it was stamped and locked out 30 days).
    def transport_402(url, headers, body):
        if 'findymail' in url:
            return Response(status=402, body={'error': 'Not enough credits'},
                            text='{"error": "Not enough credits"}')
        if 'prospeo.io' in url:
            ids = [r['identifier'] for r in body.get('data') or []]
            return Response(status=200, body={'error': False, 'matched': [], 'invalid_datapoints': [],
                                              'not_matched': ids}, text='')
        return Response(status=200, body={'email': None, 'email_status': 'not_found'}, text='')

    report, row, written = run(transport_402)
    _balanced('findymail 402', report)
    check('findymail 402, the rest not found: api_error, not stamped',
          (row['outcome'], row['reason'], row['writes'], written),
          ('api_error', 'contact:api_error', None, None))
    check('findymail 402: the detail names the refusal',
          'findymail refused: http_402' in row['detail'], True)
    check('findymail 402: every rung answered as expected',
          [(c['vendor'], c['http_status'], c['verdict']) for c in row['vendor_calls']],
          [('findymail', 402, 'refused'), ('prospeo', 200, 'not_found'),
           ('anymailfinder', 200, 'not_found')])


def test_incomplete_lookups():
    """Which vendor errors keep a failed lookup unstamped (`api_error`):
    only when no vendor answered, or one that answered found an address.
    Any refusal (2026-10-21) also leaves it incomplete. Prospeo's
    invalid_datapoints is set aside; a screened-out find is that vendor's
    miss."""
    from .contact import _incomplete_lookups

    def call(pid, vendor, verdict, detail=''):
        return {'person_id': pid, 'vendor': vendor, 'verdict': verdict, 'detail': detail,
                'http_status': 200}

    calls = [
        # b17: error + misses -> complete
        call('a', 'findymail', 'not_found'), call('a', 'prospeo', 'error', 'http_400: X'),
        call('a', 'anymailfinder', 'not_found'),
        # errors only -> incomplete
        call('b', 'findymail', 'error', 'http_500: y'), call('b', 'prospeo', 'error', 'http_400: X'),
        # error + a real find -> incomplete
        call('c', 'findymail', 'error', 'http_500: y'), call('c', 'prospeo', 'found'),
        # error + a refusal + a miss -> incomplete (2026-10-21: a refusal never tried)
        call('d', 'findymail', 'refused', 'http_402: credits'),
        call('d', 'prospeo', 'error', 'http_400: X'), call('d', 'anymailfinder', 'not_found'),
        # Findymail 402 + the rest missed -> incomplete, named by the refusal
        call('h', 'findymail', 'refused', 'http_402: no credits'),
        call('h', 'prospeo', 'not_found'), call('h', 'anymailfinder', 'not_found'),
        # not sent after 3 refusals in a row (no capacity) -> incomplete
        call('i', 'findymail', 'refused', 'not sent: the vendor refused 3 calls in a row'),
        call('i', 'prospeo', 'not_found'),
        # Prospeo invalid_datapoints + misses, no refusal -> complete (2026-10-10)
        call('j', 'findymail', 'not_found'),
        call('j', 'prospeo', 'error', 'http_200: invalid_datapoints: Prospeo did not try'),
        call('j', 'anymailfinder', 'not_found'),
        # error + a screened-out find + a miss -> complete
        call('e', 'findymail', 'found', 'rejected info@x.com: shared inbox info@'),
        call('e', 'prospeo', 'error', 'http_400: X'), call('e', 'anymailfinder', 'not_found'),
        # error + invalid_datapoints only -> incomplete (nobody answered)
        call('f', 'prospeo', 'error', 'http_200: invalid_datapoints: Prospeo did not try'),
        call('f', 'anymailfinder', 'error', 'http_500: z'),
        # no error at all -> never listed
        call('g', 'findymail', 'not_found'),
    ]
    check('incomplete lookups', _incomplete_lookups(calls),
          {'b': 'findymail http_500: y', 'c': 'findymail http_500: y',
           'd': 'findymail refused: http_402: credits',
           'f': 'anymailfinder http_500: z',
           'h': 'findymail refused: http_402: no credits',
           'i': 'findymail refused: not sent: the vendor refused 3 calls in a row'})


def test_short_and_whole_names():
    """Bug sweep 2026-10-09 #18, #19. "Krystyna M": no paid lookup, but
    stamped (audit 2026-10-10 fix 1), so the planner refills the slot.
    "Jim Miller" stored whole in first_name: split and looked up."""
    attio = {'companies': [_company('c-n', 'n.example.com', catch_all='No')],
             'people': [_person('p-short', 'Krystyna', 'M.', 'c-n'),
                        _person('p-whole', 'Jim Miller', '', 'c-n')], 'queue': []}
    vendors = {'verify': {'jim.miller@n.example.com': 'valid'}, 'garbage': {},
               'vendor_errors': [],
               'finds': {'findymail': {'jim miller@n.example.com': 'jim.miller@n.example.com',
                                       'krystyna m@n.example.com': 'km@n.example.com'}}}
    picks = [{'record_id': r, 'campaign_ids': ['1']} for r in ('p-short', 'p-whole')]
    with tempfile.TemporaryDirectory() as d:
        fakes, sent = _fakes(attio, vendors, dry_run=True)
        code, report = run_contact(picks=picks, apply=False, label='t', today=TODAY,
                                   runs_directory=d, **fakes)
        _balanced('names', report)
        rows = _rows(report)
        check('short last name: stopped at pick, stamped checked',
              (rows['p-short']['outcome'], rows['p-short']['reason'], rows['p-short']['writes']),
              ('not_found', 'contact:short_last_name', CHECKED))
        check('short last name: no vendor asked', 'krystyna' in _vendor_text(fakes, sent), False)
        check('whole name in first_name: split and found',
              (rows['p-whole']['outcome'], rows['p-whole']['email']),
              ('found_verified', 'jim.miller@n.example.com'))


def test_retry_failed_skips_email_taken():
    """Bug sweep 2026-10-09 #23: --retry-failed never looks up again a
    person whose lookup this window found another person's address (a
    duplicate record); the detail names the pair. Others are retried."""
    attio = {'companies': [_company('c-t', 't.example.com', catch_all='No')],
             'people': [_person('p-twin', 'Tia', 'Wade', 'c-t', checked='2026-10-04'),
                        _person('p-retry', 'Rob', 'Tate', 'c-t', checked='2026-10-04')],
             'queue': []}
    vendors = {'verify': {}, 'garbage': {}, 'finds': {}, 'vendor_errors': []}
    picks = [{'record_id': r, 'campaign_ids': ['1']} for r in ('p-twin', 'p-retry')]
    with tempfile.TemporaryDirectory() as d:
        with open(os.path.join(d, '2026-10-04-old-contact.json'), 'w') as f:
            json.dump({'report': {'rows': [
                {'record_id': 'p-twin', 'reason': 'contact:email_taken',
                 'detail': 'tia@t.example.com is on p-owner'},
                {'record_id': 'p-retry', 'reason': 'contact:not_found', 'detail': ''}]}}, f)
        fakes, sent = _fakes(attio, vendors, dry_run=True)
        code, report = run_contact(picks=picks, apply=False, label='t', today=TODAY,
                                   runs_directory=d, retry_failed=True, **fakes)
        _balanced('retry email_taken', report)
        rows = _rows(report)
        check('retry: the twin is not looked up again',
              (rows['p-twin']['reason'], 'p-owner' in rows['p-twin']['detail'],
               rows['p-twin']['writes']),
              ('contact:checked_recently', True, None))
        asked = _vendor_text(fakes, sent)
        check('retry: no vendor asked about the twin, the other retried',
              ('wade' in asked, 'tate' in asked), (False, True))


def test_rerun_reuses_saved_finds():
    """Bug sweep 2026-10-09 #25: a second run of the same label on the same
    day reads its finds log back and never pays a vendor twice."""
    attio = {'companies': [_company('c-r', 'r.example.com', catch_all='No')],
             'people': [_person('p-r', 'Ada', 'Ames', 'c-r')], 'queue': []}
    vendors = {'verify': {'ada@r.example.com': 'valid'}, 'garbage': {}, 'vendor_errors': [],
               'finds': {'findymail': {'ada ames@r.example.com': 'ada@r.example.com'}}}
    picks = [{'record_id': 'p-r', 'campaign_ids': ['1']}]
    with tempfile.TemporaryDirectory() as d:
        fakes, sent = _fakes(attio, vendors, dry_run=True)
        run_contact(picks=picks, apply=False, label='t', today=TODAY, runs_directory=d, **fakes)
        check('first run: findymail asked', sum('findymail' in u for u, _ in sent), 1)
        fakes, sent = _fakes(attio, vendors, dry_run=True)
        code, report = run_contact(picks=picks, apply=False, label='t', today=TODAY,
                                   runs_directory=d, **fakes)
        _balanced('rerun', report)
        row = _rows(report)['p-r']
        check('rerun: findymail never asked again', sum('findymail' in u for u, _ in sent), 0)
        check('rerun: found from the saved find', (row['outcome'], row['email']),
              ('found_verified', 'ada@r.example.com'))
        check('rerun: counted as reused, not charged',
              (report['report']['reused_finds'],
               report['cost']['by_kind'].get('findymail_find', 0)),
              (1, 0))
        logs = [n for n in os.listdir(d) if n.endswith('-contact-finds.jsonl')]
        with open(os.path.join(d, logs[0])) as f:
            check('rerun: the find is logged once', len(f.readlines()), 1)


TESTS = [
    test_invalid_find_gets_the_later_vendors,
    test_shared_inbox_is_not_a_find,
    test_vendor_error_stamps_when_the_rest_missed,
    test_incomplete_lookups,
    test_find_abroad_is_not_this_person,
    test_short_and_whole_names,
    test_retry_failed_skips_email_taken,
    test_rerun_reuses_saved_finds,
    test_vocabulary_shape,
    test_pick_person_ledger_id,
    test_fixture_files,
    test_load_picks_shapes,
    test_fixture_cli_dry_run,
    test_skipped_picks_call_no_vendor,
    test_apply_write_payloads,
    test_apply_write_failure,
    test_queue_failure,
    test_probe_failed_run,
    test_probe_ok_run,
    test_vendor_errors_never_lock_a_pick_out,
    test_budget_cap_zero,
    test_edge_world,
    test_known_catch_all_one_lookup,
    test_probed_catch_all_cap,
    test_stale_on_file,
    test_stale_invalid_falls_through,
    test_pending_site_email,
    test_regrade_reads_fresh,
    test_reverify_age_matches_preflight,
    test_duplicate_record_id,
    test_apply_with_fixtures_refused,
    test_needs_contact_missing,
    test_setup_failure,
]


def main_tests() -> int:
    import contextlib
    import io
    import traceback
    for test in TESTS:
        try:
            with contextlib.redirect_stdout(io.StringIO()), \
                    contextlib.redirect_stderr(io.StringIO()):  # ledger render + expected warnings
                test()
        except Exception:
            FAILURES.append(f'{test.__name__} raised\n{traceback.format_exc()}')
    if FAILURES:
        print(f'{len(FAILURES)} FAILED')
        for failure in FAILURES:
            print(' -', failure)
        return 1
    print(f'test_contact: {len(TESTS)} tests passed')
    return 0


if __name__ == '__main__':
    raise SystemExit(main_tests())
