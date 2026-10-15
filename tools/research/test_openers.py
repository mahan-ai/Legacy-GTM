"""
Tests for the sales-opener step (openers.py). Fixtures in fixtures/openers/:
a facts file built from the 2026-10-05 listing research (TX, Blair, Atlantic
Housing, JHL, an expired Oak Ranch pass) plus one synthetic community unit
("the 2-bed at Hillcrest Apartments"), a plan-shaped people file that hits
every prepare-time stop, a CSV people file, a --copy map and one good
response batch.

    python3 -m tools.research.test_openers

No network (sockets are patched to raise). No writes outside
tempfile.TemporaryDirectory().
"""
from __future__ import annotations

import copy
import io
import json
import os
import socket
import sys
import tempfile
from contextlib import contextmanager, redirect_stdout

from . import openers
from . import state as state_mod
from .reasons import FLAGS, REASONS
from .write import SKILLS_INSTRUCTION

FIX = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'fixtures', 'openers')
TODAY = '2026-10-05'
FAILURES: list[str] = []
PROMPTED = ['p-atl', 'p-blair', 'p-hill', 'p-tx']


def check(label: str, got, want) -> None:
    if got != want:
        FAILURES.append(f'{label}: got {got!r}, want {want!r}')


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


def fx(name: str) -> str:
    return os.path.join(FIX, name)


def stage_of(report: dict, name: str = openers.STAGE) -> dict:
    return next(s for s in report['stages'] if s['name'] == name)


def stops(report: dict, name: str = openers.STAGE) -> dict[str, str]:
    return {s['id']: s['reason'] for s in stage_of(report, name)['stopped']}


def flags(report: dict, name: str = openers.STAGE) -> list[tuple[str, str]]:
    return [(f['id'], f['reason']) for f in stage_of(report, name)['flags']]


def balanced(report: dict, name: str = openers.STAGE) -> bool:
    s = stage_of(report, name)
    return s['arrived'] == s['passed'] + len(s['stopped'])


def prep(tmp: str, people: str = 'plan.json', today: str = TODAY) -> dict:
    path = people if os.path.isabs(people) else fx(people)
    return openers.prepare([fx('facts.json')], path, 'opn', today, root=tmp,
                           copy_path=fx('copy.json'))


def respond(tmp: str, run, rows: list[dict], n: int = 1) -> str:
    path = os.path.join(tmp, f'resp-{n:02d}.json')
    with open(path, 'w') as f:
        json.dump({'batch': n, 'people': rows}, f)
    return path


def good_rows() -> list[dict]:
    with open(fx('openers-01.json')) as f:
        return copy.deepcopy(json.load(f)['people'])


# ------------------------------------------------------------------ OPN-1

def test_load_people() -> None:
    plan = openers.load_people(fx('plan.json'))
    check('OPN-1 plan rows', len(plan), 12)
    check('OPN-1 first name split from full name', plan[0]['first_name'], 'Dana')
    check('OPN-1 campaign ids kept', plan[1]['campaign_ids'], ['whatif-row-5'])
    check('OPN-1 held read from hold', plan[7]['held'], True)
    queued = openers._person({'record_id': 'q', 'account_id': 'a', 'lane': 'sales',
                              'hold': False, 'queued': True})
    check('OPN-1 queued true is not held (planner: in the Campaign queue)', queued['held'], False)
    rows = openers.load_people(fx('people.csv'))
    check('OPN-1 csv rows', [r['record_id'] for r in rows], ['c-tx', 'c-jhl'])
    check('OPN-1 csv campaign -> campaign_ids', rows[0]['campaign_ids'], ['leasing-service'])


# ------------------------------------------------------------------ OPN-2

def test_prepare() -> None:
    with tempfile.TemporaryDirectory() as tmp, no_network():
        res = prep(tmp)
        rep = res['report']
        check('OPN-2 no error', res['error'], None)
        check('OPN-2 one prompt', len(res['prompts']), 1)
        check('OPN-2 balanced', balanced(rep), True)
        st = stage_of(rep)
        check('OPN-2 arrived = every row', st['arrived'], 12)
        check('OPN-2 passed = prompted', st['passed'], 4)
        check('OPN-2 stops', stops(rep), {
            'p-jhl': 'openers:no_listing', 'p-oak': 'openers:no_listing',
            'p-nofacts': 'openers:no_listing', 'p-held': 'openers:held',
            'p-podcast': 'openers:not_sales', 'p-tx@row-10': 'openers:duplicate',
            'row-11': 'openers:bad_input', 'p-noacct': 'openers:bad_input'})
        check('OPN-2 no_copy flag for the name-drop pick',
              flags(rep), [('p-atl', 'openers:no_copy')])
        check('OPN-2 report on disk', os.path.exists(res['report_path']), True)
        with open(res['prompts'][0]) as f:
            text = f.read()
        check('OPN-2 prompt starts with the skills line', text.startswith(SKILLS_INSTRUCTION), True)
        check('OPN-2 skills line is the repo copy, not ~/.claude',
              '~/.claude' not in text and '.claude/skills/outreach-hooks/SKILL.md' in text, True)
        check('OPN-2 points at the opener section',
              'The opener variable: one personalized line per email' in text, True)
        for want in ('221 Lime St', 'zillow_listed_for_rent; 2026-10-05 minus listed 2026-07-22',
                     'https://www.zillow.com/homes/221-Lime-Street-Buda-TX-78610_rb/',
                     'down to $1,775', 'Tall Timbers Apartments', 'first name: Dana',
                     'job title: VP Operations', 'firm domain: texasbmg.com'):
            check(f'OPN-2 prompt carries {want!r}', want in text, True)
        check('OPN-2 body by use_case', 'we run the leasing side' in text, True)
        check('OPN-2 body by campaign id fallback', 'listings like that one in your market' in text, True)
        check('OPN-2 expired facts ignored', '5427 Paseo Nuevo' in text, False)
        check('OPN-2 response path named',
              res['run'].response_path(openers.STAGE, 1) in text, True)
        state = res['run'].load()
        check('OPN-2 allowed numbers include the street number and price',
              {'221', '75', '775'} <= set(state['people']['p-tx']['allowed_numbers']), True)


def test_prompt_rules() -> None:
    """Finding: the per-batch instructions restate rule 10 as outreach-hooks
    words it, and say pick one fact (no data recital)."""
    with tempfile.TemporaryDirectory() as tmp, no_network():
        res = prep(tmp)
        with open(res['prompts'][0]) as f:
            text = f.read()
        check('OPN-11 rule 10 wording', openers.RULE_NO_DIAGNOSIS in text, True)
        check('OPN-11 never a question', 'Never a question: no question mark anywhere.' in text, True)
        check('OPN-11 light fact for L2/L1', 'Leasing managers and leasing agents (level L2 or L1)' in text, True)
        check('OPN-11 pick one', 'Pick the one fact that makes the strongest plain observation for this '
              'firm; do not recite every fact.' in text, True)


# ------------------------------------------------------------------ OPN-3

def test_ingest_fixture() -> None:
    with tempfile.TemporaryDirectory() as tmp, no_network():
        res = prep(tmp)
        out = openers.ingest(res['run'], [fx('openers-01.json')])
        rep = out['report']
        check('OPN-3 no error', out['error'], None)
        check('OPN-3 balanced', balanced(rep), True)
        st = stage_of(rep)
        check('OPN-3 arrived carries prepare stops', st['arrived'], 12)
        check('OPN-3 all four passed', st['passed'], 4)
        check('OPN-3 carried stop keeps its code', stops(rep)['p-held'], 'openers:held')
        with open(out['openers_path']) as f:
            rows = json.load(f)
        check('OPN-3 openers file ids', sorted(r['record_id'] for r in rows), PROMPTED)
        tx = next(r for r in rows if r['record_id'] == 'p-tx')
        check('OPN-3 row shape', sorted(tx), ['account_id', 'evidence', 'facts_used', 'opener', 'record_id'])
        check('OPN-3 opener kept verbatim', tx['opener'],
              '221 Lime St has been up 75 days now, even after the cut to $1,775.')


# ------------------------------------------------------------------ OPN-4

BAD = {
    'openers:em_dash': ('p-tx', '221 Lime St — 75 days and counting.'),
    'openers:too_long': ('p-tx', ' '.join(['221 Lime St'] + ['word'] * 50)),
    'openers:missing_listing': ('p-tx', 'Your Austin rental has been up 75 days.'),
    'openers:invented_number': ('p-tx', '221 Lime St has been sitting 60 days.'),
    'openers:discovery_verb': ('p-tx', 'Saw that 221 Lime St is still listed.'),
}


def _one(tmp: str, rid: str, opener: str) -> dict:
    res = prep(tmp)
    rows = [r for r in good_rows() if r['record_id'] != rid]
    rows.append({'record_id': rid, 'opener': opener, 'facts_used': [], 'evidence': ''})
    out = openers.ingest(res['run'], [respond(tmp, res['run'], rows)])
    return out


def test_stop_codes() -> None:
    for code, (rid, opener) in BAD.items():
        with tempfile.TemporaryDirectory() as tmp, no_network():
            out = _one(tmp, rid, opener)
            check(f'OPN-4 {code}', stops(out['report']).get(rid), code)
            check(f'OPN-4 {code} balanced', balanced(out['report']), True)
    with tempfile.TemporaryDirectory() as tmp, no_network():
        out = _one(tmp, 'p-tx', '221 Lime St is up. It has been 75 days. Still there.')
        check('OPN-4 too_long by sentences', stops(out['report']).get('p-tx'), 'openers:too_long')
    # no_response: one person absent from every file
    with tempfile.TemporaryDirectory() as tmp, no_network():
        res = prep(tmp)
        rows = [r for r in good_rows() if r['record_id'] != 'p-hill']
        out = openers.ingest(res['run'], [respond(tmp, res['run'], rows)])
        check('OPN-4 no_response', stops(out['report']).get('p-hill'), 'openers:no_response')
        check('OPN-4 no_response balanced', balanced(out['report']), True)
    # bad_shape: unreadable file, conflicting duplicates, opener not a string
    with tempfile.TemporaryDirectory() as tmp, no_network():
        res = prep(tmp)
        bad = os.path.join(tmp, 'openers-01.json')
        with open(bad, 'w') as f:
            f.write('{not json')
        out = openers.ingest(res['run'], [bad])
        check('OPN-4 bad_shape unreadable file', set(stops(out['report'])[r] for r in PROMPTED),
              {'openers:bad_shape'})
        check('OPN-4 bad file balanced', balanced(out['report']), True)
    with tempfile.TemporaryDirectory() as tmp, no_network():
        res = prep(tmp)
        rows = good_rows()
        rows.append({**rows[0], 'opener': '221 Lime St, 75 days in.'})
        rows[1]['opener'] = 42
        out = openers.ingest(res['run'], [respond(tmp, res['run'], rows)])
        check('OPN-4 bad_shape duplicate record_id conflict', stops(out['report']).get('p-tx'),
              'openers:bad_shape')
        check('OPN-4 bad_shape opener not a string', stops(out['report']).get('p-blair'),
              'openers:bad_shape')


def test_discovery_verbs() -> None:
    person = {'listing_name': '221 Lime St', 'allowed_numbers': ['221']}
    for opener in ('Saw 221 Lime St is still up.', 'Read that 221 Lime St is still up.',
                   'Noticed 221 Lime St is still up.', 'Came across 221 Lime St on Zillow.',
                   'Caught 221 Lime St on Zillow.', 'Stumbled on 221 Lime St on Zillow.',
                   'Checked out 221 Lime St on Zillow.', 'I noticed 221 Lime St is still up.',
                   'Just saw 221 Lime St is still up.', 'i just read 221 Lime St is still up.',
                   '221 Lime St caught my eye.', '221 Lime St caught my attention.'):
        codes = [c for c, _ in openers.check_opener(opener, person)]
        check(f'OPN-4 discovery verb {opener!r}', 'openers:discovery_verb' in codes, True)
    for opener in ('221 Lime St is still up.', 'Reading the listing, 221 Lime St is still up.'):
        codes = [c for c, _ in openers.check_opener(opener, person)]
        check(f'OPN-4 not a discovery verb {opener!r}', codes, [])


# ------------------------------------------------------------------ OPN-5

def test_good_openers_pass() -> None:
    hill = {'listing_name': 'the 2-bed at Hillcrest Apartments',
            'allowed_numbers': openers.allowed_numbers({'listing_name': {
                'value': 'the 2-bed at Hillcrest Apartments', 'evidence': ''}})}
    check('OPN-5 the 2-bed at Hillcrest', openers.check_opener('the 2-bed at Hillcrest is still open.', hill), [])
    elm = {'listing_name': '14 Elm St', 'allowed_numbers': openers.allowed_numbers({
        'listing_name': {'value': '14 Elm St', 'evidence': ''},
        'listing_days': {'value': '47', 'evidence': 'zillow_listed_for_rent'}})}
    check('OPN-5 sitting 47 days', openers.check_opener('14 Elm St has been sitting 47 days.', elm), [])
    check('OPN-5 St. abbreviation is not a sentence end',
          openers.check_opener('14 Elm St. has been sitting 47 days. Still open today.', elm), [])
    check('OPN-5 Street spelled out', openers.check_opener('14 Elm Street is still open.', elm), [])
    check('OPN-5 60 days not in facts',
          [c for c, _ in openers.check_opener('14 Elm St has been sitting 60 days.', elm)],
          ['openers:invented_number'])
    nmain = {'listing_name': '123 N Main St', 'allowed_numbers': ['123']}
    check('OPN-5 directional street', openers.check_opener('123 N Main is still listed.', nmain), [])
    check('OPN-5 wrong street', [c for c, _ in openers.check_opener('123 Oak is still listed.', nmain)],
          ['openers:missing_listing'])


# ------------------------------------------------------------------ OPN-12

def test_question_and_level_gates() -> None:
    """Luka, 2026-10-06: an opener is never a question, and a leasing manager
    or agent gets the light fact only (no how-long, no counts)."""
    facts = {'listing_name': {'value': '829 Blue Hill Ln', 'evidence': ''},
             'listing_days': {'value': '40', 'evidence': 'zillow_listed_for_rent'}}
    base = {'listing_name': '829 Blue Hill Ln', 'allowed_numbers': openers.allowed_numbers(facts)}
    codes = lambda o, p: [c for c, _ in openers.check_opener(o, p)]
    check('OPN-12 a question stops', codes('Is 829 Blue Hill Ln still open?', {**base, 'level': 'L4'}),
          ['openers:question'])
    check('OPN-12 L4 may give the days', codes('829 Blue Hill Ln has been up 40 days.', {**base, 'level': 'L4'}), [])
    check('OPN-12 L3 may give the month',
          codes('829 Blue Hill Ln has been up for rent since late August.', {**base, 'level': 'L3'}), [])
    for lvl in ('L2', 'L1', 'l2'):
        check(f'OPN-12 {lvl} light fact passes',
              codes('829 Blue Hill Ln is up for rent over in Atlanta.', {**base, 'level': lvl}), [])
        check(f'OPN-12 {lvl} day count stops',
              codes('829 Blue Hill Ln has been up 40 days.', {**base, 'level': lvl}), ['openers:level_detail'])
        check(f'OPN-12 {lvl} month stops',
              codes('829 Blue Hill Ln has been up since late August.', {**base, 'level': lvl}),
              ['openers:level_detail'])
    check('OPN-12 L2 price cut stops',
          codes('829 Blue Hill Ln just had a price cut.', {**base, 'level': 'L2'}), ['openers:level_detail'])
    check('OPN-12 L2 street digits are not a count',
          codes('829 Blue Hill Ln is listed on Zillow right now.', {**base, 'level': 'L2'}), [])
    check('OPN-12 no level: no light-fact rule',
          codes('829 Blue Hill Ln has been up 40 days.', base), [])


# ------------------------------------------------------------------ OPN-6

def test_same_shape() -> None:
    with tempfile.TemporaryDirectory() as tmp, no_network():
        res = prep(tmp)
        rows = good_rows()
        rows[0]['opener'] = 'Still open today, 221 Lime St is at 75 days.'
        rows[1]['opener'] = 'Still open today, 8014 Cote Ct is at 74 days.'
        out = openers.ingest(res['run'], [respond(tmp, res['run'], rows)])
        check('OPN-6 same_shape flags both', sorted(flags(out['report'])),
              [('p-blair', 'openers:same_shape'), ('p-tx', 'openers:same_shape')])
        check('OPN-6 flagged rows still pass', stage_of(out['report'])['passed'], 4)


# ------------------------------------------------------------------ OPN-7

class _Fake:
    def __init__(self):
        self.calls: list = []

    def merge(self, obj, rid, values):
        self.calls.append((obj, rid, dict(values)))
        return {'data': {}}


class _Boom:
    def merge(self, *a, **k):
        raise AssertionError('Attio called on a dry run')


def test_stamp() -> None:
    with tempfile.TemporaryDirectory() as tmp, no_network():
        res = prep(tmp)
        openers.ingest(res['run'], [fx('openers-01.json')])
        dry = openers.stamp(res['run'], apply=False, attio=_Boom())
        check('OPN-7 dry no error', dry['error'], None)
        blair = next(w for w in dry['writes'] if w['record_id'] == 'p-blair')
        check('OPN-7 case kept (no lowercase_first)', blair['outreach_hook'],
              '8014 Cote Ct is still open, and the MLS has it at 74 days.')
        check('OPN-7 hook_status draft', {w['hook_status'] for w in dry['writes']}, {'draft'})
        check('OPN-7 only two fields', sorted(blair), ['hook_status', 'outreach_hook', 'record_id'])
        check('OPN-7 dry flags', {r for _, r in flags(dry['report'], openers.STAMP_STAGE)},
              {'stamp:dry_run'})
        check('OPN-7 dry applied false', dry['report'].get('applied'), False)
        check('OPN-7 dry balanced', balanced(dry['report'], openers.STAMP_STAGE), True)
        text, rc = openers.render(dry, 'stamp')
        check('OPN-7 dry prints DRY RUN', 'DRY RUN: 4 Attio writes suppressed' in text, True)
        check('OPN-7 dry exit 0', rc, 0)
        fake = _Fake()
        app = openers.stamp(res['run'], apply=True, attio=fake)
        check('OPN-7 apply writes exactly the opener',
              ('people', 'p-blair', {'outreach_hook': '8014 Cote Ct is still open, and the MLS has it at 74 days.',
                                     'hook_status': 'draft'}) in fake.calls, True)
        check('OPN-7 apply count', len(fake.calls), 4)


# ------------------------------------------------------------------ OPN-8

def test_empty_and_bad_input() -> None:
    with tempfile.TemporaryDirectory() as tmp, no_network():
        empty = os.path.join(tmp, 'empty.json')
        with open(empty, 'w') as f:
            json.dump({'picks': []}, f)
        res = prep(tmp, empty)
        check('OPN-8 empty: report written', bool(res['report_path']) and os.path.exists(res['report_path']), True)
        check('OPN-8 empty: zero prompts', res['prompts'], [])
        check('OPN-8 empty: exit 1', openers.render(res, 'prepare')[1], 1)
        out = openers.ingest(res['run'], [])
        check('OPN-8 empty ingest: report written', os.path.exists(out['report_path']), True)
        check('OPN-8 empty ingest: openers file is []', out['openers'], [])

        badfacts = os.path.join(tmp, 'facts-bad.json')
        with open(badfacts, 'w') as f:
            f.write('{"run_id": "x"')
        res = openers.prepare([badfacts], fx('plan.json'), 'bad', TODAY, root=tmp)
        check('OPN-8 bad facts: error recorded', 'not JSON' in (res['error'] or ''), True)
        check('OPN-8 bad facts: report written', os.path.exists(res['report_path']), True)
        check('OPN-8 bad facts: report carries the error',
              'prepare_error' in res['report'].get('report', res['report']) or
              'prepare_error' in json.dumps(res['report']), True)
        check('OPN-8 bad facts: exit 1', openers.render(res, 'prepare')[1], 1)

        nocol = os.path.join(tmp, 'people.csv')
        with open(nocol, 'w') as f:
            f.write('name,domain\nX,x.com\n')
        res = prep(tmp, nocol)
        check('OPN-8 csv without record_id: exit 1', openers.render(res, 'prepare')[1], 1)

        res = prep(tmp, today='2026-10-07')
        check('OPN-8 all facts expired: every person stopped, no prompt', res['prompts'], [])
        check('OPN-8 all expired: balanced', balanced(res['report']), True)


# ------------------------------------------------------------------ OPN-9

def test_cli_round_trip() -> None:
    from .__main__ import main as cli

    saved = state_mod._default_root
    with tempfile.TemporaryDirectory() as tmp, no_network():
        state_mod._default_root = lambda: tmp
        try:
            buf = io.StringIO()
            with redirect_stdout(buf):
                rc = cli(['openers', 'prepare', '--facts', fx('facts.json'), '--people', fx('plan.json'),
                          '--label', 'cli', '--today', TODAY, '--copy', fx('copy.json')])
            out = buf.getvalue()
            check('OPN-9 prepare exit 0', rc, 0)
            check('OPN-9 prepare ledger', 'openers  arrived 12  passed 4  stopped 8' in out, True)
            run_id = out.splitlines()[0].split()[1]
            buf = io.StringIO()
            with redirect_stdout(buf):
                rc = cli(['openers', 'ingest', fx('openers-01.json'), '--run', run_id])
            out = buf.getvalue()
            check('OPN-9 ingest exit 0', rc, 0)
            check('OPN-9 ingest ledger', 'openers  arrived 12  passed 4  stopped 8  BALANCED' in out, True)
            check('OPN-9 openers file', os.path.exists(os.path.join(tmp, f'{run_id}-openers.json')), True)
            buf = io.StringIO()
            with redirect_stdout(buf):
                rc = cli(['openers', 'stamp', '--run', run_id])
            out = buf.getvalue()
            check('OPN-9 stamp dry exit 0', rc, 0)
            check('OPN-9 stamp dry line', 'DRY RUN: 4 Attio writes suppressed' in out, True)
        finally:
            state_mod._default_root = saved


# ----------------------------------------------------------------- OPN-10

def test_vocabulary() -> None:
    for code in ('bad_input', 'duplicate', 'held', 'held_by_writer', 'not_sales', 'not_email',
                 'no_email', 'no_listing', 'no_response', 'bad_shape', 'em_dash', 'too_long',
                 'missing_listing', 'invented_number', 'discovery_verb', 'question', 'level_detail'):
        check(f'OPN-10 stop code openers:{code}', f'openers:{code}' in REASONS['openers'], True)
    check('OPN-10 stop code stamp:not_email', 'stamp:not_email' in REASONS['stamp'], True)
    for code in ('openers:same_shape', 'openers:no_copy'):
        check(f'OPN-10 flag {code}', code in FLAGS['openers'], True)
        check(f'OPN-10 {code} is not a stop', code in REASONS['openers'], False)


# ----------------------------------------------------------------- OPN-13

def test_writer_hold() -> None:
    """Bug sweep 2026-10-09, bug 2: a writer's hold is a field, not free text
    in notes. A held row stops before every check and is never stamped."""
    with tempfile.TemporaryDirectory() as tmp, no_network():
        res = prep(tmp)
        with open(res['prompts'][0]) as f:
            text = f.read()
        check('OPN-13 schema carries hold', '"hold": ""' in text, True)
        check('OPN-13 prompt says when to hold',
              'set "hold" to the reason and leave "opener" empty' in text
              and 'left the firm or is deceased' in text
              and 'commercial or up 70+ days' in text and 'outside the ICP' in text, True)

        rows = good_rows()
        by = {r['record_id']: r for r in rows}
        by['p-tx'].update(opener='', hold='listing is office space, not residential')
        by['p-blair'].update(opener='8014 Cote Ct — 74 days.', hold='person retired in 2025')
        by['p-hill']['hold'] = ''  # empty hold = not held
        out = openers.ingest(res['run'], [respond(tmp, res['run'], rows)])
        rep = out['report']
        check('OPN-13 balanced', balanced(rep), True)
        st = stops(rep)
        check('OPN-13 held rows stop held_by_writer',
              (st.get('p-tx'), st.get('p-blair')),
              ('openers:held_by_writer', 'openers:held_by_writer'))
        detail = {s['id']: s['detail'] for s in stage_of(rep)['stopped']}
        check('OPN-13 the reason is the stop detail', detail['p-tx'],
              'listing is office space, not residential')
        check('OPN-13 empty hold passes', 'p-hill' in st, False)
        check('OPN-13 held rows are not in the openers file',
              sorted(r['record_id'] for r in out['openers']), ['p-atl', 'p-hill'])
        dry = openers.stamp(res['run'], apply=False, attio=_Boom())
        check('OPN-13 held rows are never stamped',
              sorted(w['record_id'] for w in dry['writes']), ['p-atl', 'p-hill'])

        rows = good_rows()
        rows[0]['hold'] = True
        out = openers.ingest(res['run'], [respond(tmp, res['run'], rows)])
        detail = {s['id']: s['detail'] for s in stage_of(out['report'])['stopped']}
        check('OPN-13 hold true without a reason still holds',
              stops(out['report']).get(rows[0]['record_id']), 'openers:held_by_writer')
        check('OPN-13 no reason given is said', detail[rows[0]['record_id']],
              'hold True, no reason given')


# ----------------------------------------------------------------- OPN-14

def _plan_with(tmp: str, changes: dict[str, dict], name: str = 'plan-changed.json') -> str:
    """The fixture plan with per-record_id field overrides, written to tmp."""
    with open(fx('plan.json')) as f:
        plan = json.load(f)
    for pick in plan['picks']:
        pick.update(changes.get(pick.get('record_id'), {}))
    path = os.path.join(tmp, name)
    with open(path, 'w') as f:
        json.dump(plan, f)
    return path


def test_channel_and_email() -> None:
    """Audit 2026-10-10 fix #5: on 10-09, 44 of 194 openers went to picks that
    can never send one: 22 LinkedIn picks (their copy uses only the hook) and
    22 email picks with no address."""
    with tempfile.TemporaryDirectory() as tmp, no_network():
        plan = _plan_with(tmp, {
            'p-tx': {'channel': 'Email', 'email': 'dana@texasbmg.com', 'needs_contact': False},
            # the planner's LinkedIn pick: no email, no lookup
            'p-blair': {'channel': 'LinkedIn', 'email': None, 'needs_contact': False},
            'p-atl': {'channel': 'Email', 'email': None, 'needs_contact': True},
            # an address on file whose verification is stale: re-checked, still an opener
            'p-hill': {'channel': 'Email', 'email': 'lee@hillcrestpm.example', 'needs_contact': True},
        })
        res = prep(tmp, plan)
        rep = res['report']
        check('OPN-14 no error', res['error'], None)
        check('OPN-14 balanced', balanced(rep), True)
        st = stops(rep)
        check('OPN-14 LinkedIn pick stops not_email', st.get('p-blair'), 'openers:not_email')
        check('OPN-14 email pick with no address stops no_email', st.get('p-atl'), 'openers:no_email')
        check('OPN-14 arrived = every row', stage_of(rep)['arrived'], 12)
        check('OPN-14 only the two emailable picks prompted',
              sorted(res['run'].load()['people']), ['p-hill', 'p-tx'])
        with open(res['prompts'][0]) as f:
            text = f.read()
        check('OPN-14 no prompt block for the LinkedIn pick', '### p-blair' in text, False)
        check('OPN-14 no prompt block for the no-address pick', '### p-atl' in text, False)
        out = openers.ingest(res['run'], [fx('openers-01.json')])
        check('OPN-14 ingest carries both stops',
              (stops(out['report']).get('p-blair'), stops(out['report']).get('p-atl')),
              ('openers:not_email', 'openers:no_email'))
        check('OPN-14 ingest balanced', balanced(out['report']), True)
        check('OPN-14 neither is in the openers file',
              sorted(r['record_id'] for r in out['openers']), ['p-hill', 'p-tx'])

        # A LinkedIn pick stops whatever its email says; the CSV shape (no
        # channel, email or needs_contact column) is unaffected.
        check('OPN-14 LinkedIn with an address is still LinkedIn',
              openers.is_linkedin(openers._person({'channel': 'linkedin', 'email': 'a@b.co'})), True)
        check('OPN-14 needs_contact read from CSV text',
              openers._person({'needs_contact': 'TRUE'})['needs_contact'], True)
        csv_rows = openers.load_people(fx('people.csv'))
        check('OPN-14 CSV rows: no channel, no lookup needed',
              [(r['channel'], r['needs_contact']) for r in csv_rows], [('', False), ('', False)])


# ----------------------------------------------------------------- OPN-15

def test_stamp_never_linkedin() -> None:
    """Safety net: 10-09 stamped a listing sentence into outreach_hook on 3
    LinkedIn picks, whose outreach_hook is their LinkedIn message. stamp
    stops a LinkedIn pick even when it reached the openers file."""
    with tempfile.TemporaryDirectory() as tmp, no_network():
        res = prep(tmp)  # the fixture plan has no channel: all four prompted
        openers.ingest(res['run'], [fx('openers-01.json')])
        state = res['run'].load()
        state['people']['p-blair']['channel'] = 'LinkedIn'
        res['run'].save(state)

        dry = openers.stamp(res['run'], apply=False, attio=_Boom())
        check('OPN-15 dry no error', dry['error'], None)
        check('OPN-15 LinkedIn pick stops stamp:not_email',
              stops(dry['report'], openers.STAMP_STAGE).get('p-blair'), 'stamp:not_email')
        check('OPN-15 dry balanced', balanced(dry['report'], openers.STAMP_STAGE), True)
        check('OPN-15 dry writes skip it', sorted(w['record_id'] for w in dry['writes']),
              ['p-atl', 'p-hill', 'p-tx'])
        check('OPN-15 a stop is not a failure', openers.render(dry, 'stamp')[1], 0)
        fake = _Fake()
        app = openers.stamp(res['run'], apply=True, attio=fake)
        check('OPN-15 apply never writes the LinkedIn pick',
              sorted(rid for _, rid, _ in fake.calls), ['p-atl', 'p-hill', 'p-tx'])
        check('OPN-15 apply balanced', balanced(app['report'], openers.STAMP_STAGE), True)

        # A run whose state carries no channel (prepared before the check):
        # the plan file it was prepared from decides.
        del state['people']['p-blair']['channel']
        state['source'] = _plan_with(tmp, {'p-hill': {'channel': 'LinkedIn'}})
        res['run'].save(state)
        dry = openers.stamp(res['run'], apply=False, attio=_Boom())
        check('OPN-15 plan file says LinkedIn: stopped',
              stops(dry['report'], openers.STAMP_STAGE), {'p-hill': 'stamp:not_email'})
        check('OPN-15 plan file: balanced', balanced(dry['report'], openers.STAMP_STAGE), True)


TESTS = [test_load_people, test_prepare, test_prompt_rules, test_ingest_fixture, test_stop_codes,
         test_discovery_verbs, test_good_openers_pass, test_same_shape, test_stamp,
         test_empty_and_bad_input, test_cli_round_trip, test_vocabulary, test_question_and_level_gates,
         test_writer_hold, test_channel_and_email, test_stamp_never_linkedin]


def main() -> int:
    for fn in TESTS:
        try:
            fn()
        except Exception as e:  # noqa: BLE001 - a crash is a failure, not an abort
            FAILURES.append(f'{fn.__name__} raised {type(e).__name__}: {e}')
    if FAILURES:
        print(f'{len(FAILURES)} FAILED')
        for f in FAILURES:
            print(f'  - {f}')
        return 1
    print(f'all openers tests passed (OPN-1..15, {len(TESTS)} test functions)')
    return 0


if __name__ == '__main__':
    sys.exit(main())
