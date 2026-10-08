"""
Tests for `summary.py`, the day's one Slack summary of the operator loop:

    python3 -m tools.planner.test_summary

Stdlib only, no network, NO SUBPROCESS. Same FAILURES-list style as
`test_loop.py`. Every fixture report is written inline into a tempdir that
`report.RUNS_DIR` points at (restored in `finally`), the sheet is a
`FixtureSheet`, and Slack is a fake `opener` that records what it was sent:
the summary must never reach the real Slack from a test, and a dry run must
never reach it at all.
"""
from __future__ import annotations

import contextlib
import io
import json
import os
import sys
import tempfile

from tools.ingest import report as report_mod
from tools.ingest.report import now_iso

from . import summary as sm
from .sheet import CAMPAIGNS_RANGE, FixtureSheet

FAILURES: list[str] = []
# The summary's own report is dated by the run's UTC start, like every run
# report, so the fixture day is today's UTC date.
DATE = now_iso()[:10]
LABEL = 'dry-1005'
PREFIX = f'{DATE}-loop-{LABEL}-'
TOKEN = 'xoxb-test-SECRET-token-123'


def check(label: str, got, want) -> None:
    if got != want:
        FAILURES.append(f"{label}\n     got  {got!r}\n     want {want!r}")


def check_true(label: str, ok: bool, detail=None) -> None:
    if not ok:
        suffix = f' — {detail!r}' if detail else ''
        FAILURES.append(f"{label}  (false){suffix}")


def check_in(label: str, needle, haystack) -> None:
    if needle not in haystack:
        FAILURES.append(f"{label}\n     {needle!r} not in {haystack!r}")


# ------------------------------------------------------------------- seams

@contextlib.contextmanager
def runs_dir():
    """A throwaway runs root for every tool; the seam is restored even when
    a test fails halfway."""
    saved = report_mod.RUNS_DIR
    with tempfile.TemporaryDirectory() as tmp:
        report_mod.RUNS_DIR = tmp
        try:
            yield tmp
        finally:
            report_mod.RUNS_DIR = saved


@contextlib.contextmanager
def slack_env(token: str | None = TOKEN, channel: str | None = 'C-ALERTS'):
    """Sets (or unsets, with None) the two Slack env vars, then restores
    exactly what was there."""
    keys = {'SLACK_BOT_TOKEN': token, 'SLACK_ALERTS_CHANNEL': channel}
    saved = {k: os.environ.get(k) for k in keys}
    try:
        for k, v in keys.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v
        yield
    finally:
        for k, v in saved.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v


class FakeSlack:
    """`notify_slack`'s opener seam: records every request, answers with a
    scripted (status, body)."""

    def __init__(self, status: int = 200, body: dict | None = None) -> None:
        self.status = status
        self.body = body if body is not None else {'ok': True}
        self.requests: list = []

    def __call__(self, request, timeout):
        self.requests.append(request)
        return self.status, json.dumps(self.body).encode('utf-8'), {}


def never_called(request, timeout):
    raise AssertionError('Slack was called on a run without --post')


def write(root: str, tool: str, name: str, content) -> str:
    directory = os.path.join(root, tool)
    os.makedirs(directory, exist_ok=True)
    path = os.path.join(directory, name)
    with open(path, 'w', encoding='utf-8') as f:
        f.write(content if isinstance(content, str) else json.dumps(content))
    return path


def csv_text(header: list[str], rows: list[list]) -> str:
    return '\n'.join(','.join(str(c) for c in r) for r in [header, *rows]) + '\n'


def stage(name: str, passed: int = 0, stopped: list[tuple[str, str]] = ()) -> dict:
    return {'name': name, 'arrived': passed + len(stopped), 'passed': passed,
            'stopped': [{'id': i, 'reason': r, 'detail': ''} for i, r in stopped], 'flags': []}


# ------------------------------------------------------------------- fixtures

SHEET_ROWS = [
    ['name', 'Status', 'Share %', 'target_level', 'channel', 'Smartlead id', 'LinkedIn id'],
    ['L4 Exec Email', 'Live', '60%', 'L4', 'Email', 'sl-1', ''],
    ['L4 Exec Alt', 'Planning', '40', 'L4', 'Email', 'sl-2', ''],
    ['L3 Leasing Head', 'Live', '100%', 'L3', 'Email', 'sl-3', ''],
    ['L1 Old', 'Archived', '', 'L1', 'Email', 'sl-9', ''],
    ['L2 Mgr LI', 'Live', '', 'L2', 'LinkedIn', '', 'li-1'],
]

PEOPLE_HEADER = ['first_name', 'last_name', 'full_name', 'job_title', 'linkedin',
                 'company_domain', 'company_name', 'persona', 'target_level', 'role_type',
                 'found_via', 'source_list']


def person(n: int, persona: str, level: str) -> list:
    return [f'F{n}', f'L{n}', f'F{n} L{n}', 'Title', '', 'acme.com', 'Acme', persona, level,
            'Leasing', 'linkedin', f'finder-persona-{DATE}']


def write_full_day(root: str) -> None:
    """One dry batch exercising every kind, every stop reason and the
    unbalanced flag; the numbers in `test_full_dry_day` follow from it."""
    p = PREFIX
    # planner: a superseded plan, a balanced re-run, an unbalanced final,
    # the picks, a plan artifact, and one file of no known kind.
    write(root, 'planner', p + 'b1-p1.json', {'balanced': True, 'cost': {'llm_usd': 9.0}})
    write(root, 'planner', p + 'b1-p1-2.json', {'balanced': True, 'cost': {}})
    write(root, 'planner', p + 'b1-final.json', {'balanced': False, 'run_id': 'final-run-id'})
    write(root, 'planner', p + 'b1-p1-contact.json', {'picks': []})
    write(root, 'planner', p + 'notes.json', {'x': 1})
    write(root, 'planner', p + 'b1-picks.json', {'picks': [
        {'record_id': 'p1', 'level': 'L4', 'campaign_ids': ['sl-1'], 'needs_contact': False},
        {'record_id': 'p2', 'level': 'L4', 'campaign_ids': ['sl-1'], 'needs_contact': True},
        {'record_id': 'p3', 'level': 'L4', 'campaign_ids': ['sl-1'], 'needs_contact': True},
        {'record_id': 'p4', 'level': '', 'target_level': 'L3', 'campaign_ids': ['sl-3']},
        # What-if-live: a Planning row has no provider id yet, only a name.
        {'record_id': 'p5', 'level': 'L4', 'campaign_ids': [''], 'campaign_name': 'L4 Exec Alt'},
        {'record_id': 'p6', 'level': 'L3', 'campaign_ids': []},
        {'record_id': 'p7', 'level': 'L3', 'campaign_ids': ['unknown-id']},
    ]})
    # Noise that is not this day's loop.
    write(root, 'planner', '2026-01-01-loop-dry-1005-b1-p1.json', {'balanced': True})
    write(root, 'planner', f'{DATE}-loop-other-b1-p1.json', {'balanced': True})
    write(root, 'planner', p + 'b1-p1.jsonl', '{}')

    # finder: two find runs (two cost shapes), one unreadable, the CSVs,
    # and two contact steps (one with a run report, one without).
    write(root, 'finder', p + 'b1-find-acme-com.json', {'balanced': True, 'cost': {'total_usd': 0.5}})
    write(root, 'finder', p + 'b1-find-beta-io.json',
          {'balanced': True, 'cost': {'apify_usd': 0.2, 'exa_usd': 0.05, 'calls': 7}})
    write(root, 'finder', p + 'b1-find-bad-com.json', '{not json')
    write(root, 'finder', p + 'b1-find-acme-com-people.csv', csv_text(PEOPLE_HEADER, []))
    write(root, 'finder', p + 'b1-people.csv', csv_text(PEOPLE_HEADER, [
        person(0, 'C-suite', 'L4'), person(1, 'Head of leasing', 'L3'),
        person(2, 'C-suite', 'L4'), person(3, 'Leasing agent', 'L1'), person(4, '', '')]))
    write(root, 'finder', p + 'b1-accounts.csv', csv_text(
        ['record_id', 'company_domain', 'people_found'],
        [['rec1', 'acme.com', 3], ['rec2', 'beta.io', 2], ['', 'gamma.org', 0],
         ['rec1', 'acme.com', 3]]))
    write(root, 'finder', p + 'b1-c1-contact.json', {'balanced': True, 'report': {'rows': [
        {'id': 'p1', 'outcome': 'found_verified', 'cost': 0.1},
        {'id': 'p2', 'outcome': 'found_verified', 'cost': 0.1},
        {'id': 'p3', 'outcome': 'found_catch_all', 'cost': 0.1},
        {'id': 'p4', 'outcome': 'not_found', 'cost': 0.1},
        {'id': 'p5', 'outcome': 'invalid', 'cost': 0.1},
        {'id': 'p6', 'outcome': 'catch_all_cap', 'cost': 0.1},
        {'id': 'p7', 'outcome': 'api_error', 'cost': 0.1},
        {'id': 'p8', 'outcome': 'mystery_code', 'cost': 0.0},
    ]}})
    write(root, 'finder', p + 'b1-c1.json', {'balanced': True, 'cost': {'total_usd': 0.3}})
    write(root, 'finder', p + 'b1-c2-contact.json',
          {'rows': [{'id': 'p9', 'outcome': 'not_found', 'cost_usd': 0.02}]})

    # ingest: the bank (row 3 stopped at clean; row 0 only at queue, which
    # still counts as banked) and a superseded dispatch.
    write(root, 'ingest', p + 'b1-bank.json', {'balanced': True, 'applied': False, 'stages': [
        stage('clean', 4, [('row:3', 'clean:no_name')]),
        stage('queue', 3, [('row:0', 'queue:no_verified_email')]),
    ]})
    write(root, 'ingest', p + 'b1-dispatch.json', {'balanced': True, 'applied': False,
                                                   'stages': [stage('push', 9)]})
    write(root, 'ingest', p + 'b1-dispatch-2.json', {
        'balanced': True, 'applied': False, 'cost': {'instantly_pushes': 3},
        'report': {'pushed': 0},
        'stages': [
            stage('gate', 3, [('a', 'gate:hook_not_approved'), ('b', 'gate:hook_not_approved')]
                  + [(f'n{i}', 'dispatch:not_in_batch') for i in range(5)]),
            stage('push', 3, [('c', 'preflight:no_email')]),
        ]})

    # research: one openers run and its prompt folder (a directory, skipped).
    write(root, 'research', p + 'b1.json', {'balanced': True, 'cost': {'openrouter_usd': 0.04}})
    os.makedirs(os.path.join(root, 'research', p + 'b1', 'prompts'), exist_ok=True)


# ------------------------------------------------------------------- tests

def test_classify() -> None:
    d, lab = DATE, LABEL
    table = [
        ('planner', 'b1-p1.json', ('plan', 1, 'p1', 0)),
        ('planner', 'b2-r3-2.json', ('plan', 2, 'r3', 2)),
        ('planner', 'b1-final.json', ('plan', 1, 'final', 0)),
        ('planner', 'b1-picks.json', ('picks', 1, '', 0)),
        ('planner', 'b1-p1-contact.json', ('plan_artifact', 1, 'p1-contact', 0)),
        ('planner', 'notes.json', ('unknown', None, '', 0)),
        ('finder', 'b1-find-acme-com.json', ('find', 1, 'acme-com', 0)),
        ('finder', 'b1-find-acme-com-2.json', ('find', 1, 'acme-com', 2)),
        ('finder', 'b1-find-acme-com-people.csv', ('find_csv', 1, 'acme-com', 0)),
        ('finder', 'b1-find-acme-com-accounts.csv', ('find_csv', 1, 'acme-com', 0)),
        ('finder', 'b1-people.csv', ('people_csv', 1, '', 0)),
        ('finder', 'b1-accounts.csv', ('accounts_csv', 1, '', 0)),
        ('finder', 'b1-c2-contact.json', ('contact', 1, 'c2', 0)),
        ('finder', 'b1-c2-contact-3.json', ('contact', 1, 'c2', 3)),
        ('finder', 'b1-c1.json', ('contact_run', 1, 'c1', 0)),
        ('finder', 'b1-c1-2.json', ('contact_run', 1, 'c1', 2)),
        ('finder', 'b1-whatever.json', ('unknown', None, '', 0)),
        ('ingest', 'b1-bank.json', ('bank', 1, '', 0)),
        ('ingest', 'b1-bank-2.json', ('bank', 1, '', 2)),
        ('ingest', 'b1-dispatch.json', ('dispatch', 1, '', 0)),
        ('ingest', 'b3-dispatch-2.json', ('dispatch', 3, '', 2)),
        ('ingest', 'b1.json', ('unknown', None, '', 0)),
        ('research', 'b1.json', ('research', 1, '', 0)),
        ('research', 'b4-openers.json', ('research', 4, 'openers', 0)),
    ]
    for tool, rest, want in table:
        check(f'classify {tool}/{rest}', sm.classify(tool, PREFIX + rest, d, lab), want)
    check('classify slugifies the label',
          sm.classify('planner', PREFIX + 'b1-p1.json', d, 'Dry 1005'), ('plan', 1, 'p1', 0))
    for name in ('2026-01-01-loop-dry-1005-b1-p1.json', f'{d}-loop-other-b1-p1.json',
                 PREFIX + 'summary.json', PREFIX + 'summary-2.json', PREFIX + 'b1-p1.jsonl',
                 PREFIX + 'b1-p1.txt', f'{d}-dry-1005-b1-p1.json'):
        check(f'classify None {name}', sm.classify('planner', name, d, lab), None)


def _stage(result: dict, name: str) -> dict | None:
    return next((s for s in result['ledger'] if s['name'] == name), None)


def test_full_dry_day() -> None:
    with runs_dir() as root, slack_env():
        write_full_day(root)
        sheet = FixtureSheet({CAMPAIGNS_RANGE: SHEET_ROWS})
        code, res = sm.run(DATE, LABEL, sheet=sheet, kpi={'email': {'P': 50, 'E': 3},
                                                         'linkedin': {'P': 20, 'E': 0}},
                           stop='KPI met', opener=never_called)
        check('full day: exit 0', code, 0)
        check('full day: balanced', res['balanced'], True)
        reports = _stage(res, 'reports')
        check('full day: arrived', reports['arrived'], 19)
        check('full day: passed', reports['passed'], 15)
        stopped = {(s['id'], s['reason'], s['detail']) for s in reports['stopped']}
        check('full day: stopped buckets', stopped, {
            (f'planner/{PREFIX}b1-p1.json', 'summary:superseded', f'{PREFIX}b1-p1-2.json'),
            (f'ingest/{PREFIX}b1-dispatch.json', 'summary:superseded', f'{PREFIX}b1-dispatch-2.json'),
            (f'planner/{PREFIX}notes.json', 'summary:unknown_kind', ''),
            (f'finder/{PREFIX}b1-find-bad-com.json', 'summary:unreadable', 'JSONDecodeError'),
        })
        check('full day: flags', [(f['id'], f['reason'], f['detail']) for f in reports['flags']],
              [(f'planner/{PREFIX}b1-final.json', 'summary:report_unbalanced', 'final-run-id')])
        check('full day: no post stage', _stage(res, 'post'), None)

        s = res['summary']
        check('applied', s['applied'], False)
        check('batches', s['batches'], 1)
        check('accounts searched', (s['accounts_searched'], s['accounts_zero_found']), (3, 1))
        check('people found', s['people_found'], 5)
        check('banked by persona', s['banked_by_persona'],
              {'C-suite': 2, 'Head of leasing': 1, 'unlabelled': 1})
        check('banked total/label', (s['banked_total'], s['banked_label']), (4, 'would bank'))
        check('picks total/still', (s['picks_total'], s['still_need_email']), (7, 2))
        check('picks rows', [(r['key'], r['level'], r['picks'], r['pct_of_level'], r['share'],
                              r['status']) for r in s['picks_by_campaign']], [
            ('L4 Exec Email', 'L4', 3, 75, 60, 'Live'),
            ('L4 Exec Alt', 'L4', 1, 25, 40, 'Planning'),
            ('L3 Leasing Head', 'L3', 1, 33, 100, 'Live'),
            ('unknown-id', 'L3', 1, 33, None, None),
            ('L2 Mgr LI', 'L2', 0, 0, None, 'Live'),
            ('(no campaign)', 'L3', 1, 33, None, None),
        ])
        check('emails', s['emails'], {'found_verified': 2, 'found_catch_all': 1, 'not_found': 2,
                                      'invalid': 1, 'catch_all_cap': 1, 'api_error': 1,
                                      'mystery_code': 1})
        check('pushed', (s['pushed'], s['pushed_label']), (3, 'would push'))
        check('held', s['held_by_reason'], {'gate:hook_not_approved': 2, 'preflight:no_email': 1})
        check('spend', s['spend_usd'], {'find': 0.75, 'contact': 0.32, 'openers': 0.04,
                                        'other': 0.0, 'total': 1.11})
        check('unbalanced/unreadable/unknown',
              (s['unbalanced_reports'], s['unreadable'], s['unknown']),
              (['final-run-id'], [f'finder/{PREFIX}b1-find-bad-com.json'],
               [f'planner/{PREFIX}notes.json']))
        check('shares_error', s['shares_error'], None)

        text = res['text']
        for line in (
            f'Outbound loop {DATE} ({LABEL}): DRY RUN, nothing sent',
            'Batches: 1 · stopped: KPI met',
            'Accounts searched: 3 (1 found nobody)',
            'People: 5 found, 4 would bank: C-suite 2 · Head of leasing 1 · unlabelled 1',
            'Picks: 7 (2 still need an email)',
            # 2026-10-08: picks per channel; a LinkedIn row's % is of its
            # level on LinkedIn (Share % applies within each channel).
            'Picks by channel: Email 7 · LinkedIn 0',
            '  L4 L4 Exec Email: 3 picks = 75% of L4 · share 60%',
            '  L4 L4 Exec Alt: 1 picks = 25% of L4 · share 40% (Planning, held)',
            '  L3 L3 Leasing Head: 1 picks = 33% of L3 · share 100%',
            '  L3 unknown-id: 1 picks = 33% of L3 · share n/a',
            '  L2 L2 Mgr LI: 0 picks = 0% of LinkedIn L2 · share n/a',
            '  no campaign: 1',
            'Emails: 3 found (2 verified, 1 catch-all) · 4 failed (2 not found, 1 invalid, '
            '1 catch-all cap) · 1 error · mystery_code 1',
            'Would push: 3',
            'Held: gate:hook_not_approved 2 · preflight:no_email 1',
            'Spend: $1.11 (find $0.75 · contact $0.32 · openers $0.04)',
            'KPI: email E 3 / P 50 · LinkedIn E 0 / P 20',
            'Reports: 1 unbalanced: final-run-id; 1 unreadable; 1 unknown',
        ):
            check_in('render line', line, text.splitlines())
        check_true('render: no archived row', 'L1 Old' not in text)

        path = res['path']
        check('report path', os.path.basename(path), f'{PREFIX}summary.json')
        with open(path, encoding='utf-8') as f:
            doc = json.load(f)
        check('report applied', doc['applied'], False)
        check('report slack', doc['report']['slack'], None)
        check('report text', doc['report']['text'], text)
        check('report balanced', doc['balanced'], True)


def test_second_run() -> None:
    with runs_dir() as root, slack_env():
        write_full_day(root)
        _, first = sm.run(DATE, LABEL, opener=never_called)
        code, second = sm.run(DATE, LABEL, opener=never_called)
        check('second run: exit 0', code, 0)
        check('second run: path', os.path.basename(second['path']), f'{PREFIX}summary-2.json')
        ids = [s['id'] for s in _stage(second, 'reports')['stopped']]
        check('second run: same arrivals', _stage(second, 'reports')['arrived'],
              _stage(first, 'reports')['arrived'])
        check_true('second run: first summary never arrives',
                   not any('summary' in i for i in ids))


def test_post_ok() -> None:
    with runs_dir() as root, slack_env():
        write_full_day(root)
        fake = FakeSlack(200, {'ok': True, 'ts': '1.2'})
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = sm.main(['--date', DATE, '--label', LABEL, '--no-sheet', '--post'], opener=fake)
        check('post ok: exit 0', code, 0)
        check('post ok: one request', len(fake.requests), 1)
        req = fake.requests[0]
        check('post ok: url', req.full_url, 'https://slack.com/api/chat.postMessage')
        check_true('post ok: bearer header',
                   (req.get_header('Authorization') or '').startswith('Bearer '))
        body = json.loads(req.data.decode('utf-8'))
        check('post ok: body keys', sorted(body), ['channel', 'text'])
        check('post ok: channel', body['channel'], 'C-ALERTS')
        check_true('post ok: text is the summary', body['text'].startswith('Outbound loop '))
        check_in('post ok: stderr', 'slack: posted', err.getvalue())
        stdout = out.getvalue()
        check_in('post ok: stdout report line', 'summary report: ', stdout)
        report_path = stdout.strip().splitlines()[-1].split('summary report: ', 1)[1]
        with open(report_path, encoding='utf-8') as f:
            raw = f.read()
        doc = json.loads(raw)
        post_stage = next(s for s in doc['stages'] if s['name'] == 'post')
        check('post ok: post stage', (post_stage['arrived'], post_stage['passed'],
                                      post_stage['stopped']), (1, 1, []))
        check('post ok: report applied', doc['applied'], True)
        check('post ok: report slack', doc['report']['slack'], {'ok': True, 'status': 200,
                                                                'error': None})
        check_true('token never in stdout/stderr', TOKEN not in stdout + err.getvalue())
        check_true('token never in the report', TOKEN not in raw)


def test_post_not_in_channel() -> None:
    with runs_dir() as root, slack_env():
        write_full_day(root)
        fake = FakeSlack(200, {'ok': False, 'error': 'not_in_channel'})
        err = io.StringIO()
        with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(err):
            code = sm.main(['--date', DATE, '--label', LABEL, '--no-sheet', '--post'], opener=fake)
        check('not_in_channel: exit 1', code, 1)
        check_in('not_in_channel: stderr', 'slack: NOT delivered (not_in_channel)', err.getvalue())
        code2, res = sm.run(DATE, LABEL, post=True, opener=fake, write_run_report=False)
        st = _stage(res, 'post')
        check('not_in_channel: stop', st['stopped'],
              [{'id': f'slack:{DATE}-loop-{LABEL}', 'reason': 'summary:post_failed',
                'detail': 'not_in_channel'}])
        check('not_in_channel: ledger still balanced', res['balanced'], True)
        check('not_in_channel: run exit 1', code2, 1)


def test_post_not_configured() -> None:
    with runs_dir() as root, slack_env(token=None):
        write_full_day(root)
        fake = FakeSlack()
        code, res = sm.run(DATE, LABEL, post=True, opener=fake, write_run_report=False)
        check('not_configured: exit 1', code, 1)
        check('not_configured: opener never called', fake.requests, [])
        check('not_configured: detail', _stage(res, 'post')['stopped'][0]['detail'],
              'not_configured')


def test_no_post_never_calls_slack() -> None:
    with runs_dir() as root, slack_env():
        write_full_day(root)
        out = io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(io.StringIO()):
            code = sm.main(['--date', DATE, '--label', LABEL, '--no-sheet'], opener=never_called)
        check('no post: exit 0', code, 0)
        check_true('no post: token not printed', TOKEN not in out.getvalue())
        _, res = sm.run(DATE, LABEL, opener=never_called, write_run_report=False)
        check('no post: no post stage', _stage(res, 'post'), None)
        check('no post: slack None', res['slack'], None)


def test_sheet_error() -> None:
    with runs_dir() as root:
        write_full_day(root)
        code, res = sm.run(DATE, LABEL, sheet=FixtureSheet({}), opener=never_called,
                           write_run_report=False)
        check('sheet error: exit 0', code, 0)
        check_true('sheet error: shares_error set', bool(res['summary']['shares_error']))
        check_in('sheet error: share n/a', '  L4 sl-1: 3 picks = 75% of L4 · share n/a',
                 res['text'].splitlines())


def test_applied_dispatch() -> None:
    with runs_dir() as root:
        write(root, 'finder', PREFIX + 'b1-people.csv',
              csv_text(PEOPLE_HEADER, [person(0, 'C-suite', 'L4')]))
        write(root, 'ingest', PREFIX + 'b1-bank.json',
              {'balanced': True, 'applied': True, 'stages': [stage('clean', 1)]})
        write(root, 'ingest', PREFIX + 'b1-dispatch.json', {
            'balanced': True, 'applied': True, 'report': {'pushed': 5},
            'stages': [stage('push', 5)]})
        code, res = sm.run(DATE, LABEL, opener=never_called, write_run_report=False)
        check('applied: exit 0', code, 0)
        lines = res['text'].splitlines()
        check('applied: header', lines[0], f'Outbound loop {DATE} ({LABEL}): LIVE')
        check_in('applied: pushed', 'Pushed: 5', lines)
        check_in('applied: banked', 'People: 1 found, 1 banked: C-suite 1', lines)


def test_empty_runs_dir() -> None:
    with runs_dir():
        err = io.StringIO()
        with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(err):
            code = sm.main(['--date', DATE, '--label', LABEL, '--no-sheet', '--no-report'],
                           opener=never_called)
        check('empty: exit 1', code, 1)
        check_in('empty: message', f'no loop reports for {DATE} / {LABEL}', err.getvalue())


def test_no_label_day() -> None:
    """`--date` alone finds every loop that left batch files that day and
    prints one summary each; files of no known kind never invent a label."""
    with runs_dir() as root:
        write_full_day(root)
        write(root, 'ingest', f'{DATE}-loop-other-b1-dispatch.json',
              {'balanced': True, 'applied': False, 'stages': []})
        write(root, 'finder', f'{DATE}-loop-stray-notes.json', {'balanced': True})
        write(root, 'finder', '2026-01-01-loop-old-b1-dispatch.json', {'balanced': True})
        check('no label: labels', sm.day_labels(DATE), [LABEL, 'other'])
        out = io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(io.StringIO()):
            code = sm.main(['--date', DATE, '--no-sheet', '--no-report'], opener=never_called)
        check('no label: exit 0', code, 0)
        check_in('no label: first loop', f'Outbound loop {DATE} ({LABEL}): DRY RUN, nothing sent',
                 out.getvalue().splitlines())
        check_in('no label: second loop', f'Outbound loop {DATE} (other): DRY RUN, nothing sent',
                 out.getvalue().splitlines())


def test_no_label_empty() -> None:
    """An empty day seen with `--date` alone is an answer, not an error,
    and it still persists a balanced report."""
    with runs_dir() as root:
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = sm.main(['--date', DATE, '--no-sheet'], opener=never_called)
        check('no label empty: exit 0', code, 0)
        check_in('no label empty: text', f'Outbound loop {DATE}: no loop ran (no loop reports on disk)',
                 out.getvalue().splitlines())
        check('no label empty: stderr', err.getvalue(), '')
        path = os.path.join(root, 'planner', f'{DATE}-loop-summary.json')
        check_true('no label empty: report written', os.path.isfile(path), path)
        if os.path.isfile(path):
            with open(path, encoding='utf-8') as f:
                check('no label empty: report balanced', json.load(f).get('balanced'), True)
        check('no label empty: own report invents no label', sm.day_labels(DATE), [])


def test_post_needs_label() -> None:
    with runs_dir() as root, slack_env():
        write_full_day(root)
        with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
            try:
                sm.main(['--date', DATE, '--post', '--no-sheet', '--no-report'],
                        opener=never_called)
                code = 0
            except SystemExit as e:
                code = e.code
        check('post without label: usage error', code, 2)


def test_metrics() -> None:
    check('spend total_usd wins', sm.spend_usd({'cost': {'total_usd': 1.5, 'a_usd': 9}}), 1.5)
    check('spend *_usd sum', sm.spend_usd({'cost': {'a_usd': 1, 'b_usd': 0.5, 'n': 4}}), 1.5)
    check('spend contact rows', sm.spend_usd({'rows': [{'outcome': 'x', 'cost': 0.25},
                                                       {'outcome': 'y', 'cost_usd': 0.25}]}), 0.5)
    check('spend non-dict', sm.spend_usd(['x']), 0.0)
    check('outcomes via report.picks',
          dict(sm.contact_outcomes({'report': {'picks': [{'outcome': 'not_found'}]}})),
          {'not_found': 1})
    check('outcomes via picks', dict(sm.contact_outcomes({'picks': [{'outcome': 'invalid'}]})),
          {'invalid': 1})
    check('pushed applied', sm.pushed({'applied': True, 'report': {'pushed': 4}}), (4, 'pushed'))
    check('pushed dry', sm.pushed({'applied': False, 'stages': [stage('push', 2)]}),
          (2, 'would push'))
    shares = sm.read_shares(FixtureSheet({CAMPAIGNS_RANGE: [
        ['Name', 'status', 'Share_%', 'target-level', 'Channel', 'smartlead id', 'linkedin_id'],
        ['Row A', 'live', ' 25 % ', 'l4', '', 'id-a', '']]}))
    check('read_shares: header match + parse', {k: (v['name'], v['status'], v['share'], v['level'])
                                                 for k, v in shares.items()},
          {'Row A': ('Row A', 'Live', 25, 'L4'), 'id-a': ('Row A', 'Live', 25, 'L4'),
           'row:2': ('Row A', 'Live', 25, 'L4')})


def test_batch_tables() -> None:
    """Luka, 2026-10-06: every summary ends with the listing groups and the
    plan by campaign, in Campaigns-tab order."""
    shares = sm.read_shares(FixtureSheet({CAMPAIGNS_RANGE: [
        ['name', 'Status', 'Share %', 'target_level', 'channel', 'Smartlead id'],
        ['sales/Leasing/L4/C-suite/11-250/slow-listing', 'Planning', '50', 'L4', 'Email', ''],
        ['sales/Leasing/L4/C-suite/11-250/listing-named', 'Planning', '', 'L4', 'Email', ''],
        ['content/Leasing/L4/C-suite/11-250/advice', 'Planning', '10', 'L4', 'Email', ''],
        ['sales/Leasing/L3/Head/11-250/slow-listing', 'Planning', '90', 'L3', 'Email', ''],
        ['old/a', 'Archieved', '', 'L4', 'Email', '']]}))
    picks = [{'campaign_row': 2, 'account_id': 'a1'}, {'campaign_row': 3, 'account_id': 'a2'},
             {'campaign_row': 3, 'account_id': 'a3'}, {'campaign_row': 5, 'account_id': 'a1'},
             {'campaign_ids': [], 'account_id': 'a4'}]
    people, accounts, rows = sm.plan_table([{'picks': picks}], shares)
    check('plan table: tab order, sales split by version, zero rows kept, leftovers last',
          (people, accounts, rows),
          (5, 4, [('C-suite sales · with days', 1), ('C-suite sales · no days', 2),
                  ('C-suite content', 0), ('L3 sales slow-listing', 1), ('No campaign', 1)]))
    research = [{'report': {'by_category': {}, 'accounts': [
        {'account_id': 'a1', 'category': 'with_days'}, {'account_id': 'a2', 'category': 'no_days'},
        {'account_id': 'a3', 'category': 'none'}]}}, {'report': {'something': 1}}]
    needed = [[{'account_id': 'a1', 'names': ['listing_name']},
               {'account_id': 'a9', 'names': ['listing_name']}]]
    check('listing groups: one count per account, not researched when a plan needed it',
          sm.listing_groups(research, needed),
          [('1 · Listing with days', 1), ('2 · Listing, no days', 1),
           ('3 · No listing of their own (goes to content)', 1), ('Not researched', 1)])
    text = sm._tables({'listing_groups': sm.listing_groups(research, needed),
                       'plan_people': people, 'plan_accounts': accounts, 'plan_rows': rows})
    check('render ends with both tables', (text[1], text[-3].split()[0] if len(text) > 3 else ''),
          ('*Listing groups*', 'L3'))
    check_in('plan line', '*Plan: 5 people across 4 accounts*', '\n'.join(text))

    # Share check (Luka: "tell me for the people if that fits the share per campaign")
    alloc = {'groups': [
        {'persona': 'C-suite', 'size': 10, 'rows': [
            {'name': 'sales/Leasing/L4/C-suite/11-250/slow-listing', 'share': 50, 'quota': 5, 'assigned': 5},
            {'name': 'content/Leasing/L4/C-suite/11-250/advice', 'share': 10, 'quota': 1, 'assigned': 1}]},
        {'persona': 'Head of operations', 'size': 3, 'rows': [
            {'name': 'sales/Leasing/L3/Head/11-250/slow-listing', 'share': 90, 'quota': 3, 'assigned': 3}]}],
        'walk': {'landed': [
            {'head': 'sales/Leasing/L4/C-suite/11-250/slow-listing', 'row': 'sales/Leasing/L4/C-suite/11-250/slow-listing', 'count': 2},
            {'head': 'sales/Leasing/L4/C-suite/11-250/slow-listing', 'row': 'sales/Leasing/L4/C-suite/11-250/listing-named', 'count': 2},
            {'head': 'sales/Leasing/L4/C-suite/11-250/slow-listing', 'row': 'content/Leasing/L4/C-suite/11-250/advice', 'count': 1},
            {'head': 'content/Leasing/L4/C-suite/11-250/advice', 'row': 'content/Leasing/L4/C-suite/11-250/advice', 'count': 1},
            {'head': 'sales/Leasing/L3/Head/11-250/slow-listing', 'row': 'sales/Leasing/L3/Head/11-250/slow-listing', 'count': 2}]}}
    rows2, gaps = sm.share_check([{'report': {'allocation': alloc}}], shares)
    check('share check: target, allotted, final, final % of level, tab order',
          [(r['label'], r['share'], r['allotted'], r['final'], r['final_pct']) for r in rows2],
          [('C-suite sales · with days', 50, 5, 2, 33), ('C-suite sales · no days', None, 0, 2, 33),
           ('C-suite content', 10, 1, 2, 33), ('L3 sales slow-listing', 90, 3, 2, 100)])
    check('share check: a gap line per cause',
          [g.split(':')[0] for g in gaps],
          ['Head of operations', 'C-suite sales · with days', 'L3 sales slow-listing'])
    check_in('fallback gap names the chain', "the head's share covers its whole chain", gaps[1])
    check_in('lost gap names the code', 'fill:no_row_fits', gaps[2])
    check('share check without allocation data is empty', sm.share_check([{'report': {}}], shares),
          ([], []))


def test_pick_shapes() -> None:
    """C3 writes `campaign_ids` (one-item list); older plans wrote a single
    `campaign_id`; a what-if pick on a Planning row carries the placeholder
    `whatif-row-<n>` and its `campaign_row`. All land on the right sheet row."""
    with sending_provider():
        shares = sm.read_shares(FixtureSheet({CAMPAIGNS_RANGE: T1_SHEET}))
    check('pick: campaign_ids list', sm._pick_key({'campaign_ids': ['c-sales-l4']}, shares), SALES_L4)
    check('pick: old campaign_id', sm._pick_key({'campaign_id': 'c-pod-l4'}, shares), POD_L4)
    check('pick: empty list falls back to campaign_id',
          sm._pick_key({'campaign_ids': [], 'campaign_id': 'c-sales-l2'}, shares), SALES_L2)
    check('pick: what-if placeholder id -> its row',
          sm._pick_key({'campaign_ids': ['whatif-row-4']}, shares), MENTOR_L4)
    check('pick: campaign_row wins', sm._pick_key({'campaign_row': 7, 'campaign_ids': []}, shares),
          CONTENT_L2)
    check('pick: archived row is not a share row',
          sm._pick_key({'campaign_row': 8, 'campaign_ids': ['c-old']}, shares), 'c-old')
    check('pick: nothing', sm._pick_key({'campaign_ids': []}, shares), sm.NO_CAMPAIGN)
    rows, still = sm.picks_by_campaign([{'picks': [
        {'level': 'L4', 'campaign_id': 'c-sales-l4', 'needs_contact': True},
        {'level': 'L4', 'campaign_ids': ['whatif-row-4'], 'campaign_row': 4}]}], shares)
    by = {r['name']: r['picks'] for r in rows}
    check('picks_by_campaign: both shapes counted on their rows',
          (by[SALES_L4], by[MENTOR_L4], still, sm.NO_CAMPAIGN in by), (1, 1, 1, False))


# ------------------------------------------------------------------- t1 day
# The WP-D acceptance fixture: day 2026-10-05, label t1, on a live-shaped
# Campaigns tab. Every file below arrives at `reports` and lands in exactly
# one bucket; the expected numbers are written out, never recomputed.

T1_DATE = '2026-10-05'
T1_LABEL = 't1'
T1 = f'{T1_DATE}-loop-{T1_LABEL}-'
SALES_L4 = 'sales/Leasing/L4/C-suite/11-250/speed-to-lead'
POD_L4 = 'podcast/Leasing/L4/C-suite/11-250/guest-invite'
MENTOR_L4 = 'mentorship/Leasing/L4/C-suite/11-250/mentor-ask'
CONTENT_L4 = 'content/Leasing/L4/C-suite/11-250/newsletter'
SALES_L2 = 'sales/Leasing/L2/Leasing manager/11-250/speed-to-lead'
CONTENT_L2 = 'content/Leasing/L2/Leasing manager/11-250/newsletter'
ARCHIVED = 'sales/Ops/L3/Head/11-250/owner-reporting'

# The live tab's header (sheet.py CAMPAIGN_HEADERS + both id columns, Offer,
# seat and Share %), in an order that is not the one summary.py asks for.
LIVE_HEADER = ['name', 'Status', 'Share %', 'Approach', 'Offer', 'copy-angle', 'Department',
               'niche', 'sub-niche', 'target_level', 'persona', 'Employee_range',
               'required vars', 'Instantly id', 'Smartlead id', 'channel', 'LinkedIn id', 'seat']


def t1_row(name, status, share, level, smartlead_id='') -> list:
    approach = name.split('/', 1)[0]
    return [name, status, share, approach, '', 'speed-to-lead', 'Leasing', 'Property Management',
            'Third-party PM', level, 'C-suite', '11-250', 'firstName', '', smartlead_id, 'Email',
            '', '']


T1_SHEET = [
    LIVE_HEADER,
    t1_row(SALES_L4, 'Live', '50%', 'L4', 'c-sales-l4'),
    t1_row(POD_L4, 'Live', '20', 'L4', 'c-pod-l4'),
    t1_row(MENTOR_L4, 'Planning', '20%', 'L4'),
    t1_row(CONTENT_L4, 'Planning', '10', 'L4'),
    t1_row(SALES_L2, 'Live', '70%', 'L2', 'c-sales-l2'),
    t1_row(CONTENT_L2, 'Planning', '30', 'L2'),
    t1_row(ARCHIVED, 'Archieved', '', 'L3', 'c-old'),   # the live tab's own typo
]

T1_PICKS = [
    {'record_id': 'A', 'level': 'L4', 'persona': 'C-suite', 'campaign_ids': ['c-sales-l4'],
     'needs_contact': True},
    {'record_id': 'B', 'level': 'L4', 'persona': 'C-suite', 'campaign_ids': ['c-sales-l4'],
     'needs_contact': False},
    {'record_id': 'C', 'level': 'L4', 'persona': 'C-suite', 'campaign_ids': ['c-pod-l4'],
     'needs_contact': False},
    {'record_id': 'D', 'level': 'L2', 'persona': 'Leasing manager',
     'campaign_ids': ['c-sales-l2'], 'needs_contact': False},
    {'record_id': 'E', 'level': 'L3', 'persona': 'Head of leasing', 'campaign_ids': [],
     'needs_contact': False},
]


@contextlib.contextmanager
def sending_provider(name: str = 'smartlead'):
    """`read_shares` picks the id column from SENDING_PROVIDER; pin it so a
    developer's shell cannot change which column the fixture is read by."""
    saved = os.environ.get('SENDING_PROVIDER')
    os.environ['SENDING_PROVIDER'] = name
    try:
        yield
    finally:
        if saved is None:
            os.environ.pop('SENDING_PROVIDER', None)
        else:
            os.environ['SENDING_PROVIDER'] = saved


class RecordingRaiser:
    """An opener that records the call and then raises: proof that a path
    never reached Slack is `calls == 0`, not a swallowed exception."""

    def __init__(self) -> None:
        self.calls = 0

    def __call__(self, request, timeout):
        self.calls += 1
        raise AssertionError('Slack opener reached')


def write_t1_day(root: str) -> None:
    p = T1
    # planner
    write(root, 'planner', p + 'b1-p1.json', {'balanced': True, 'run_id': 'p1-run'})
    write(root, 'planner', p + 'b1-p1-contact.json', {'picks': [T1_PICKS[0]]})
    write(root, 'planner', p + 'b1-final.json', {'balanced': True, 'run_id': 'final-run'})
    write(root, 'planner', p + 'b1-picks.json', {'picks': T1_PICKS})
    write(root, 'planner', p + 'b1-r1.json', '{"balanced": true, ')
    write(root, 'planner', p + 'summary.json', {'balanced': True, 'summary': {}})
    write(root, 'planner', f'{T1_DATE}-loop-other-b1-p1.json', {'balanced': True})
    write(root, 'planner', f'2026-10-04-loop-{T1_LABEL}-b1-p1.json', {'balanced': True})
    # finder
    write(root, 'finder', p + 'b1-find-acme-com.json',
          {'balanced': True, 'run_id': 'find-acme-run', 'cost': {'total_usd': 0.15}})
    write(root, 'finder', p + 'b1-find-beta-com.json',
          {'balanced': False, 'run_id': 'find-beta-run', 'cost': {'total_usd': 0.12}})
    # The per-account CSV duplicates rows of the merged one; counting it
    # would show 7 people found instead of 5.
    write(root, 'finder', p + 'b1-find-acme-com-people.csv', csv_text(PEOPLE_HEADER, [
        person(10, 'C-suite', 'L4'), person(11, 'C-suite', 'L4')]))
    write(root, 'finder', p + 'b1-people.csv', csv_text(PEOPLE_HEADER, [
        person(0, 'C-suite', 'L4'), person(1, 'C-suite', 'L4'),
        person(2, 'Head of leasing', 'L3'), person(3, 'Leasing manager', 'L2'),
        person(4, 'Leasing agent', 'L1')]))
    write(root, 'finder', p + 'b1-accounts.csv', csv_text(
        ['record_id', 'company_domain', 'people_found'],
        [['rec-acme', 'acme.com', 5], ['rec-beta', 'beta.com', 0]]))
    write(root, 'finder', p + 'b1-c1-contact.json', {
        'balanced': True, 'run_id': 'c1-run', 'cost': {'total_usd': 0.08},
        'report': {'rows': [
            {'id': 'A', 'outcome': 'found_verified'},
            {'id': 'B', 'outcome': 'found_verified'},
            {'id': 'C', 'outcome': 'found_catch_all'},
            {'id': 'D', 'outcome': 'not_found'},
            {'id': 'E', 'outcome': 'invalid'},
            {'id': 'F', 'outcome': 'catch_all_cap'},
            {'id': 'G', 'outcome': 'api_error'},
        ]}})
    # ingest
    write(root, 'ingest', p + 'b1-bank.json', {'balanced': True, 'applied': False, 'stages': [
        stage('clean', 4, [('row:4', 'clean:in_batch_duplicate')]),
        stage('write', 3, [('row:1', 'write:conflicting_identity')]),
        stage('queue', 0, [('row:0', 'queue:no_verified_email'),
                           ('row:2', 'queue:no_verified_email'),
                           ('row:3', 'queue:no_verified_email')]),
    ]})
    write(root, 'ingest', p + 'b1-dispatch.json', {'balanced': True, 'applied': False,
                                                  'stages': [stage('push', 9)]})
    write(root, 'ingest', p + 'b1-dispatch-2.json', {
        'balanced': True, 'applied': False, 'report': {'pushed': 0},
        'stages': [
            stage('batch', 6, [(f'n{i}', 'dispatch:not_in_batch') for i in range(10)]),
            stage('preflight', 4, [('x1', 'preflight:hook'), ('x2', 'preflight:hook')]),
            stage('gate', 3, [('x3', 'gate:hook_not_approved')]),
            stage('push', 3),
        ]})
    write(root, 'ingest', p + 'b1-weird.json', {'balanced': True})
    # research
    write(root, 'research', p + 'b1-prepare.json', {'balanced': True, 'cost': {'exa_usd': 0.03}})


T1_PASSED = {
    'planner': ['b1-p1.json', 'b1-p1-contact.json', 'b1-final.json', 'b1-picks.json'],
    'finder': ['b1-find-acme-com.json', 'b1-find-beta-com.json', 'b1-find-acme-com-people.csv',
               'b1-people.csv', 'b1-accounts.csv', 'b1-c1-contact.json'],
    'ingest': ['b1-bank.json', 'b1-dispatch-2.json'],
    'research': ['b1-prepare.json'],
}
T1_STOPPED = {
    (f'ingest/{T1}b1-dispatch.json', 'summary:superseded', f'{T1}b1-dispatch-2.json'),
    (f'ingest/{T1}b1-weird.json', 'summary:unknown_kind', ''),
    (f'planner/{T1}b1-r1.json', 'summary:unreadable', 'JSONDecodeError'),
}


def _t1_run(**kw):
    with sending_provider():
        return sm.run(T1_DATE, T1_LABEL, sheet=FixtureSheet({CAMPAIGNS_RANGE: T1_SHEET}), **kw)


def test_t1_buckets() -> None:
    """Every t1 fixture file arrives once and lands in exactly one bucket."""
    with runs_dir() as root, slack_env():
        write_t1_day(root)
        kinds = {(i.tool, i.name): i.kind for i in sm.load_inputs(T1_DATE, T1_LABEL)}
        for name in (f'{T1}summary.json', f'{T1_DATE}-loop-other-b1-p1.json',
                     f'2026-10-04-loop-{T1_LABEL}-b1-p1.json'):
            check_true(f't1: {name} never arrives', ('planner', name) not in kinds)
        want_kinds = {
            ('planner', T1 + 'b1-p1.json'): 'plan', ('planner', T1 + 'b1-p1-contact.json'): 'plan_artifact',
            ('planner', T1 + 'b1-final.json'): 'plan', ('planner', T1 + 'b1-picks.json'): 'picks',
            ('planner', T1 + 'b1-r1.json'): 'plan',
            ('finder', T1 + 'b1-find-acme-com.json'): 'find',
            ('finder', T1 + 'b1-find-beta-com.json'): 'find',
            ('finder', T1 + 'b1-find-acme-com-people.csv'): 'find_csv',
            ('finder', T1 + 'b1-people.csv'): 'people_csv',
            ('finder', T1 + 'b1-accounts.csv'): 'accounts_csv',
            ('finder', T1 + 'b1-c1-contact.json'): 'contact',
            ('ingest', T1 + 'b1-bank.json'): 'bank', ('ingest', T1 + 'b1-dispatch.json'): 'dispatch',
            ('ingest', T1 + 'b1-dispatch-2.json'): 'dispatch', ('ingest', T1 + 'b1-weird.json'): 'unknown',
            ('research', T1 + 'b1-prepare.json'): 'research',
        }
        check('t1: kinds', kinds, want_kinds)

        code, res = _t1_run(opener=RecordingRaiser(), write_run_report=False)
        check('t1: exit 0', code, 0)
        check('t1: ledger balanced', res['balanced'], True)
        st = _stage(res, 'reports')
        passed_ids = {f'{t}/{T1}{n}' for t, names in T1_PASSED.items() for n in names}
        stopped = {(s['id'], s['reason'], s['detail']) for s in st['stopped']}
        check('t1: arrived', st['arrived'], 16)
        check('t1: passed', st['passed'], len(passed_ids))
        check('t1: stopped', stopped, T1_STOPPED)
        stopped_ids = {s[0] for s in stopped}
        check('t1: buckets disjoint and exhaustive',
              (passed_ids & stopped_ids, len(passed_ids | stopped_ids)), (set(), 16))
        check('t1: flags', [(f['id'], f['reason'], f['detail']) for f in st['flags']],
              [(f'finder/{T1}b1-find-beta-com.json', 'summary:report_unbalanced', 'find-beta-run')])
        check('t1: no post stage', _stage(res, 'post'), None)


def test_t1_summary() -> None:
    with runs_dir() as root, slack_env():
        write_t1_day(root)
        code, res = _t1_run(opener=RecordingRaiser(), write_run_report=False)
        check('t1 summary: exit 0', code, 0)
        s = res['summary']
        check('t1: applied', s['applied'], False)
        check('t1: accounts', (s['accounts_searched'], s['accounts_zero_found']), (2, 1))
        check('t1: people found', s['people_found'], 5)
        check('t1: banked', (s['banked_by_persona'], s['banked_total'], s['banked_label']),
              ({'C-suite': 1, 'Head of leasing': 1, 'Leasing manager': 1}, 3, 'would bank'))
        check('t1: picks', (s['picks_total'], s['still_need_email']), (5, 1))
        check('t1: picks rows', [(r['name'], r['level'], r['picks'], r['pct_of_level'],
                                  r['share'], r['status']) for r in s['picks_by_campaign']], [
            (SALES_L4, 'L4', 2, 67, 50, 'Live'),
            (MENTOR_L4, 'L4', 0, 0, 20, 'Planning'),
            (POD_L4, 'L4', 1, 33, 20, 'Live'),
            (CONTENT_L4, 'L4', 0, 0, 10, 'Planning'),
            (SALES_L2, 'L2', 1, 100, 70, 'Live'),
            (CONTENT_L2, 'L2', 0, 0, 30, 'Planning'),
            ('(no campaign)', 'L3', 1, 100, None, None),
        ])
        check('t1: emails', s['emails'], {'found_verified': 2, 'found_catch_all': 1,
                                          'not_found': 1, 'invalid': 1, 'catch_all_cap': 1,
                                          'api_error': 1})
        check('t1: pushed', (s['pushed'], s['pushed_label']), (3, 'would push'))
        check('t1: held', s['held_by_reason'], {'preflight:hook': 2, 'gate:hook_not_approved': 1})
        check('t1: spend', s['spend_usd'], {'find': 0.27, 'contact': 0.08, 'openers': 0.03,
                                            'other': 0.0, 'total': 0.38})
        check('t1: unbalanced reports', s['unbalanced_reports'], ['find-beta-run'])
        check('t1: shares_error', s['shares_error'], None)

        lines = res['text'].splitlines()
        check('t1: header', lines[0], f'Outbound loop {T1_DATE} ({T1_LABEL}): DRY RUN, nothing sent')
        for line in (
            'Batches: 1',
            'Accounts searched: 2 (1 found nobody)',
            'People: 5 found, 3 would bank: C-suite 1 · Head of leasing 1 · Leasing manager 1',
            'Picks: 5 (1 still need an email)',
            f'  L4 {SALES_L4}: 2 picks = 67% of L4 · share 50%',
            f'  L4 {POD_L4}: 1 picks = 33% of L4 · share 20%',
            f'  L4 {MENTOR_L4}: 0 picks = 0% of L4 · share 20% (Planning, held)',
            f'  L4 {CONTENT_L4}: 0 picks = 0% of L4 · share 10% (Planning, held)',
            f'  L2 {SALES_L2}: 1 picks = 100% of L2 · share 70%',
            f'  L2 {CONTENT_L2}: 0 picks = 0% of L2 · share 30% (Planning, held)',
            '  no campaign: 1',
            'Emails: 3 found (2 verified, 1 catch-all) · 3 failed (1 not found, 1 invalid, '
            '1 catch-all cap) · 1 error',
            'Would push: 3',
            'Held: preflight:hook 2 · gate:hook_not_approved 1',
            'Spend: $0.38 (find $0.27 · contact $0.08 · openers $0.03)',
            'Reports: 1 unbalanced: find-beta-run; 1 unreadable; 1 unknown',
        ):
            check_in('t1 render line', line, lines)
        check_true('t1: archived row excluded', ARCHIVED not in res['text'])
        check_true('t1: not_in_batch excluded from Held', 'not_in_batch' not in res['text'])


def test_t1_report_and_rerun() -> None:
    """The summary persists its own report and a re-run never ingests it."""
    with runs_dir() as root, slack_env():
        write_t1_day(root)
        _, first = _t1_run(opener=RecordingRaiser())
        check_true('t1 report: written', bool(first['path']) and os.path.isfile(first['path']))
        # Dated by the run's UTC start (write_report), labelled for t1; on the
        # fixture day the previous summary fixture already holds the plain
        # name, so the new report takes -2 rather than overwrite it.
        today = now_iso()[:10]
        check('t1 report: name', os.path.basename(first['path'] or ''),
              f'{today}-loop-t1-summary' + ('-2' if today == T1_DATE else '') + '.json')
        with open(first['path'], encoding='utf-8') as f:
            doc = json.load(f)
        check('t1 report: balanced', doc['balanced'], True)
        check('t1 report: applied', doc['applied'], False)
        check('t1 report: text', doc['report']['text'], first['text'])
        _, second = _t1_run(opener=RecordingRaiser(), write_run_report=False)
        check('t1 rerun: same arrivals', _stage(second, 'reports')['arrived'], 16)


def test_t1_slack() -> None:
    with runs_dir() as root:
        write_t1_day(root)
        with slack_env():
            fake = FakeSlack(200, {'ok': True})
            code, res = _t1_run(post=True, opener=fake, write_run_report=False)
            check('t1 slack ok: exit 0', code, 0)
            check('t1 slack ok: one request', len(fake.requests), 1)
            st = _stage(res, 'post')
            check('t1 slack ok: post stage', (st['arrived'], st['passed'], st['stopped']), (1, 1, []))
            check('t1 slack ok: text sent', json.loads(fake.requests[0].data)['text'], res['text'])

            fake = FakeSlack(200, {'ok': False, 'error': 'not_in_channel'})
            code, res = _t1_run(post=True, opener=fake, write_run_report=False)
            check('t1 not_in_channel: exit 1', code, 1)
            check('t1 not_in_channel: stop', _stage(res, 'post')['stopped'],
                  [{'id': f'slack:{T1_DATE}-loop-{T1_LABEL}', 'reason': 'summary:post_failed',
                    'detail': 'not_in_channel'}])
            check('t1 not_in_channel: balanced', res['balanced'], True)

            raiser = RecordingRaiser()
            out = io.StringIO()
            with contextlib.redirect_stdout(out), contextlib.redirect_stderr(io.StringIO()), \
                    sending_provider():
                code = sm.main(['--date', T1_DATE, '--label', T1_LABEL, '--no-sheet',
                                '--no-report'], opener=raiser)
            check('t1 no --post: exit 0', code, 0)
            check('t1 no --post: opener never called', raiser.calls, 0)
            check_true('t1 no --post: token not printed', TOKEN not in out.getvalue())
        with slack_env(token=None):
            raiser = RecordingRaiser()
            code, res = _t1_run(post=True, opener=raiser, write_run_report=False)
            check('t1 not_configured: exit 1', code, 1)
            check('t1 not_configured: opener never called', raiser.calls, 0)
            check('t1 not_configured: stop', _stage(res, 'post')['stopped'],
                  [{'id': f'slack:{T1_DATE}-loop-{T1_LABEL}', 'reason': 'summary:post_failed',
                    'detail': 'not_configured'}])


def test_t1_applied() -> None:
    with runs_dir() as root:
        write_t1_day(root)
        write(root, 'ingest', T1 + 'b1-dispatch-2.json', {
            'balanced': True, 'applied': True, 'report': {'pushed': 5},
            'stages': [stage('push', 5)]})
        with open(os.path.join(root, 'ingest', T1 + 'b1-bank.json'), encoding='utf-8') as f:
            bank = json.load(f)
        bank['applied'] = True
        write(root, 'ingest', T1 + 'b1-bank.json', bank)
        code, res = _t1_run(opener=RecordingRaiser(), write_run_report=False)
        check('t1 applied: exit 0', code, 0)
        lines = res['text'].splitlines()
        check('t1 applied: header', lines[0], f'Outbound loop {T1_DATE} ({T1_LABEL}): LIVE')
        check_in('t1 applied: pushed', 'Pushed: 5', lines)
        check_in('t1 applied: banked',
                 'People: 5 found, 3 banked: C-suite 1 · Head of leasing 1 · Leasing manager 1',
                 lines)


def test_t1_what_if_live() -> None:
    """A what-if-live pick names its row (a Planning row has no provider id
    yet); the name alone must land it on that sheet row."""
    with runs_dir() as root:
        write_t1_day(root)
        picks = [dict(T1_PICKS[2], campaign_ids=[''], campaign_name=POD_L4)]
        write(root, 'planner', T1 + 'b1-picks.json', {'picks': picks})
        _, res = _t1_run(opener=RecordingRaiser(), write_run_report=False)
        rows = {r['name']: r for r in res['summary']['picks_by_campaign']}
        check('t1 what-if: on the podcast row', (rows[POD_L4]['picks'], rows[POD_L4]['share']),
              (1, 20))
        check_true('t1 what-if: no stray row', '(no campaign)' not in rows and '' not in rows)
        check_in('t1 what-if: line', f'  L4 {POD_L4}: 1 picks = 100% of L4 · share 20%',
                 res['text'].splitlines())


def test_t1_empty() -> None:
    with runs_dir():
        err = io.StringIO()
        with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(err):
            code = sm.main(['--date', T1_DATE, '--label', T1_LABEL, '--no-sheet', '--no-report'],
                           opener=RecordingRaiser())
        check('t1 empty: exit 1', code, 1)
        check_in('t1 empty: message', 'no loop reports', err.getvalue())


def test_picks_per_channel() -> None:
    """2026-10-08, email and LinkedIn in parallel: the summary counts picks
    per channel, and a row's "% of level" is of that level on its own
    channel (Share % applies within each channel)."""
    shares = {
        'L4 Email': {'name': 'L4 Email', 'status': 'Live', 'share': 100, 'level': 'L4',
                     'channel': 'Email', 'email_id': 'c-e', 'linkedin_id': ''},
        'L4 LI': {'name': 'L4 LI', 'status': 'Live', 'share': 100, 'level': 'L4',
                  'channel': 'LinkedIn', 'email_id': '', 'linkedin_id': 'c-li'},
    }
    shares['c-e'], shares['c-li'] = shares['L4 Email'], shares['L4 LI']
    docs = [{'picks': [{'level': 'L4', 'campaign_ids': ['c-e'], 'channel': 'Email'},
                       {'level': 'L4', 'campaign_ids': ['c-e'], 'channel': 'Email'},
                       {'level': 'L4', 'campaign_ids': ['c-li'], 'channel': 'LinkedIn'}]}]
    check('picks_by_channel', sm.picks_by_channel(docs), {'Email': 2, 'LinkedIn': 1})
    check('an old plan with no channel counts as Email',
          sm.picks_by_channel([{'picks': [{'level': 'L4'}]}]), {'Email': 1, 'LinkedIn': 0})
    rows, _still = sm.picks_by_campaign(docs, shares)
    check('% of level per channel', {r['name']: (r['channel'], r['pct_of_level']) for r in rows},
          {'L4 Email': ('Email', 100), 'L4 LI': ('LinkedIn', 100)})


def run_all() -> int:
    tests = [test_classify, test_full_dry_day, test_second_run, test_post_ok,
             test_post_not_in_channel, test_post_not_configured, test_no_post_never_calls_slack,
             test_sheet_error, test_applied_dispatch, test_empty_runs_dir, test_no_label_day,
             test_no_label_empty, test_post_needs_label, test_metrics, test_batch_tables,
             test_pick_shapes, test_picks_per_channel,
             test_t1_buckets, test_t1_summary, test_t1_report_and_rerun, test_t1_slack,
             test_t1_applied, test_t1_what_if_live, test_t1_empty]
    for t in tests:
        try:
            t()
        except Exception as e:  # a crash is a failure, not the end of the run
            FAILURES.append(f'{t.__name__} raised {type(e).__name__}: {e}')
    if FAILURES:
        print(f'{len(FAILURES)} FAILURE(S):')
        for f in FAILURES:
            print(' -', f)
        return 1
    print(f'test_summary: {len(tests)} tests, all passed')
    return 0


if __name__ == '__main__':
    sys.exit(run_all())
