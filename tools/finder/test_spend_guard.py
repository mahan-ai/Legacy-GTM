"""
Tests for the spend guard (tools/finder/spend_guard.py) and the find step that
runs it first (context/process/workflows/batch/find.sh, 2026-10-16):

- Apify under $10 left this cycle -> refuse; a failed read -> warn only;
  Findymail without capacity -> warn only; the CLI's lines and exit code.
- find.sh: syntax, a refuse stops it before any account runs, a warn / a
  guard that crashed / no guard at all never does, SPEND_GUARD=0 skips it,
  and FIND_PARALLEL (default 16, the older P= still read) caps the accounts
  in flight.

Stdlib only, no network: the balance reads are a fake `http`, find.sh runs in
a throwaway git repo with a fake finder, a fake batch_log.py and fake guards.

    python3 -m tools.finder.test_spend_guard
"""
from __future__ import annotations

import contextlib
import glob
import io
import os
import shutil
import subprocess
import sys
import tempfile
import urllib.request


def _no_network(*args, **kwargs):
    raise AssertionError('network call in test')


urllib.request.urlopen = _no_network  # every test below must stay off the network

from . import spend_guard  # noqa: E402

FAILURES: list[str] = []
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
FIND_SH = os.path.join(ROOT, 'context/process/workflows/batch/find.sh')
KEYS = {'APIFY_TOKEN': 'apify-secret-token', 'FINDYMAIL_API_KEY': 'findymail-secret-key'}


def check(label: str, got, want) -> None:
    ok = got == want
    print(f"  {'PASS' if ok else 'FAIL'}  {label}" + ('' if ok else f'\n        got  {got!r}\n        want {want!r}'))
    if not ok:
        FAILURES.append(label)


# ------------------------------------------------------------ the guard

def apify_body(cap: float, used: float) -> dict:
    return {'data': {'monthlyUsageCycle': {'startAt': '2026-10-06T00:00:00.000Z',
                                           'endAt': '2026-11-05T23:59:59.999Z'},
                     'limits': {'maxMonthlyUsageUsd': cap, 'maxConcurrentActorJobs': 128},
                     'current': {'monthlyUsageUsd': used, 'activeActorJobCount': 0}}}


def findymail_body(credits: int, has_capacity=None) -> dict:
    body = {'credits': credits, 'verifier_credits': 0, 'pricing': 'x', 'email': 'x', 'id': 1}
    if has_capacity is not None:
        body['has_capacity'] = has_capacity
    return body


class FakeHttp:
    """daily_review's reader shape, `(method, url, headers, body) -> (status,
    parsed, error)`, answering by host; records every call."""

    def __init__(self, apify=(200, apify_body(199, 162.64), None),
                 findymail=(200, findymail_body(500, True), None)):
        self.answers = {'api.apify.com': apify, 'app.findymail.com': findymail}
        self.calls: list[tuple] = []

    def __call__(self, method, url, headers, body=None):
        self.calls.append((method, url, dict(headers)))
        for host, answer in self.answers.items():
            if host in url:
                if isinstance(answer, Exception):
                    raise answer
                return answer
        raise AssertionError(f'unexpected read {url}')


def run_cli(env, http) -> tuple[int, str]:
    out = io.StringIO()
    with contextlib.redirect_stdout(out):
        code = spend_guard.main([], env=env, http=http)
    return code, out.getvalue()


def test_apify_under_10_refuses() -> None:
    got = spend_guard.check(KEYS, FakeHttp(apify=(200, apify_body(199, 190), None)))
    check('$9 left: refuse, ok False', (got['ok'], got['apify_left_usd'], len(got['refuse'])), (False, 9.0, 1))
    check('the refuse says how much is left and when it resets',
          ('$9.00 left' in got['refuse'][0], '2026-11-05' in got['refuse'][0]), (True, True))
    check('a healthy Findymail adds nothing', (got['warn'], got['findymail_has_capacity']), ([], True))
    code, out = run_cli(KEYS, FakeHttp(apify=(200, apify_body(199, 190), None)))
    check('CLI: exit 1 and one REFUSE line', (code, out.count('spend guard: REFUSE '), out.count('\n')), (1, 1, 1))


def test_apify_at_or_over_10_passes() -> None:
    got = spend_guard.check(KEYS, FakeHttp(apify=(200, apify_body(199, 189), None)))
    check('exactly $10 left: not under $10, ok', (got['ok'], got['apify_left_usd'], got['refuse']), (True, 10.0, []))
    got = spend_guard.check(KEYS, FakeHttp())
    check('$36.36 left: ok, nothing to say', (got['ok'], got['apify_left_usd'], got['refuse'], got['warn']),
          (True, 36.36, [], []))
    code, out = run_cli(KEYS, FakeHttp())
    check('CLI: exit 0, one ok line naming what is left',
          (code, out.strip()), (0, 'spend guard: ok (Apify $36.36 left, Findymail has capacity)'))


def test_failed_reads_warn_only() -> None:
    for label, answer in (('network error', (None, None, 'URLError: <urlopen error timed out>')),
                          ('HTTP 401', (401, {'error': {'type': 'token-not-valid'}}, None)),
                          ('unexpected answer', (200, {'data': {'limits': {}}}, None)),
                          ('reader raised', OSError('connection reset'))):
        got = spend_guard.check(KEYS, FakeHttp(apify=answer))
        check(f'Apify {label}: warn, never refuse', (got['ok'], got['refuse'], got['apify_left_usd'], len(got['warn'])),
              (True, [], None, 1))
        check(f'Apify {label}: the warn names the read', got['warn'][0].startswith('Apify balance not read'), True)
    http = FakeHttp()
    got = spend_guard.check({'FINDYMAIL_API_KEY': 'k'}, http)
    check('no APIFY_TOKEN: warn, no Apify read made',
          (got['ok'], 'APIFY_TOKEN not set' in got['warn'][0], [u for _, u, _ in http.calls if 'apify' in u]),
          (True, True, []))
    code, out = run_cli(KEYS, FakeHttp(apify=(None, None, 'URLError: down'),
                                       findymail=(None, None, 'URLError: down')))
    check('CLI: both reads failed -> exit 0, two warn lines and an ok line',
          (code, out.count('spend guard: warn '), out.count('spend guard: ok (Apify not read)')), (0, 2, 1))


def test_findymail_no_capacity_warns() -> None:
    got = spend_guard.check(KEYS, FakeHttp(findymail=(200, findymail_body(-8822, False), None)))
    check('the 10-16 read (balance -8822, has_capacity false): warn, still ok',
          (got['ok'], got['refuse'], got['findymail_has_capacity'], len(got['warn'])), (True, [], False, 1))
    check('the warn says the waterfall skips it', 'waterfall skips it' in got['warn'][0], True)
    got = spend_guard.check(KEYS, FakeHttp(findymail=(200, findymail_body(0), None)))
    check('no has_capacity field, balance 0: no capacity', (got['findymail_has_capacity'], len(got['warn'])), (False, 1))
    got = spend_guard.check(KEYS, FakeHttp(findymail=(200, findymail_body(120, False), None)))
    check('credits left but has_capacity false: no capacity', got['findymail_has_capacity'], False)
    got = spend_guard.check(KEYS, FakeHttp(findymail=(500, None, None)))
    check('Findymail read failed: unknown capacity, warn', (got['ok'], got['findymail_has_capacity'], len(got['warn'])),
          (True, None, 1))
    code, out = run_cli(KEYS, FakeHttp(findymail=(200, findymail_body(-8822, False), None)))
    check('CLI: exit 0 with the warn line', (code, out.count('spend guard: warn Findymail')), (0, 1))
    got = spend_guard.check(KEYS, FakeHttp(apify=(200, apify_body(199, 190), None),
                                           findymail=(200, findymail_body(-1, False), None)))
    check('both short: one refuse (Apify), one warn (Findymail)', (got['ok'], len(got['refuse']), len(got['warn'])),
          (False, 1, 1))


def test_keys_ride_in_headers_only() -> None:
    http = FakeHttp(apify=(401, {'error': {'message': 'bad token'}}, None),
                    findymail=(200, findymail_body(-1, False), None))
    code, out = run_cli(KEYS, http)
    check('the reads are the free GETs', sorted((m, u) for m, u, _ in http.calls),
          [('GET', 'https://api.apify.com/v2/users/me/limits'), ('GET', 'https://app.findymail.com/api/credits')])
    check('keys only in the Authorization header', sorted(h.get('Authorization') for _, _, h in http.calls),
          ['Bearer apify-secret-token', 'Bearer findymail-secret-key'])
    check('no key in any url or printed line',
          any(k in out or any(k in u for _, u, _ in http.calls) for k in KEYS.values()), False)


# ------------------------------------------------------------ find.sh

FAKE_BATCH_LOG = 'print("batch_log: fake sync")\n'
# Records each account and how many were in flight when it started.
FAKE_FINDER = '''import os, sys, time
a = sys.argv[1:]
d = a[a.index('--account') + 1]
box = os.environ['FAKE_INFLIGHT']
mine = os.path.join(box, d)
open(mine, 'w').close()
n = len(os.listdir(box))
with open(os.environ['FAKE_FINDER_LOG'], 'a') as f:
    f.write(f'{d} {n}\\n')
time.sleep(float(os.environ.get('FAKE_FIND_S', '0')))
os.remove(mine)
'''
GUARDS = {
    'refuse': 'print("spend guard: REFUSE Apify has $9.00 left of this cycle\'s cap"); raise SystemExit(1)',
    'warn': 'print("spend guard: warn Findymail has no capacity (balance -8822): the waterfall skips it")',
    'ok': 'print("spend guard: ok (Apify $36.36 left, Findymail has capacity)")',
    'crash': 'raise RuntimeError("guard bug")',
}


class Repo:
    """A throwaway git repo holding the real find.sh, a fake finder and
    batch_log.py, and (unless `guard` is None) a fake spend guard that marks
    when it ran."""

    def __init__(self, guard: str | None):
        self.guard = guard

    def __enter__(self):
        self.dir = tempfile.mkdtemp(prefix='spend-guard-find-')
        w = os.path.join(self.dir, 'context/process/workflows/batch')
        os.makedirs(w)
        shutil.copy(FIND_SH, w)
        files = {'context/process/workflows/batch/batch_log.py': FAKE_BATCH_LOG,
                 'tools/__init__.py': '', 'tools/finder/__init__.py': '',
                 'tools/finder/__main__.py': FAKE_FINDER, '.env': ''}
        if self.guard is not None:
            files['tools/finder/spend_guard.py'] = (
                'import os\nopen(os.environ["FAKE_GUARD_RAN"], "w").close()\n' + GUARDS[self.guard] + '\n')
        for rel, body in files.items():
            os.makedirs(os.path.dirname(os.path.join(self.dir, rel)), exist_ok=True)
            with open(os.path.join(self.dir, rel), 'w') as f:
                f.write(body)
        os.makedirs(os.path.join(self.dir, 'tools/planner/runs'))
        os.makedirs(os.path.join(self.dir, 'inflight'))
        subprocess.run(['git', 'init', '-q', self.dir], check=True)
        self.finder_log = os.path.join(self.dir, 'finder-calls.txt')
        self.guard_ran = os.path.join(self.dir, 'guard-ran')
        return self

    def run(self, accounts: int, **env):
        lst = os.path.join(self.dir, 'tools/planner/runs/2026-10-16-sgtest-find.txt')
        with open(lst, 'w') as f:
            f.write(''.join(f'sgtest-b1 a{i}.com\n' for i in range(accounts)))
        for p in (self.finder_log, self.guard_ran):
            if os.path.exists(p):
                os.remove(p)
        e = {k: v for k, v in os.environ.items() if k not in ('P', 'FIND_PARALLEL', 'SPEND_GUARD')}
        e.update(PYTHONPATH='', FAKE_INFLIGHT=os.path.join(self.dir, 'inflight'),
                 FAKE_FINDER_LOG=self.finder_log, FAKE_GUARD_RAN=self.guard_ran,
                 FIND_SYNC_LOCK=os.path.join(self.dir, 'sync.lock'), **env)
        p = subprocess.run(['bash', os.path.join(self.dir, 'context/process/workflows/batch/find.sh'), lst],
                           cwd=self.dir, env=e, text=True, capture_output=True, timeout=120)
        return p

    def finder_calls(self) -> list[tuple[str, int]]:
        if not os.path.exists(self.finder_log):
            return []
        return [(d, int(n)) for d, n in (line.split() for line in open(self.finder_log))]

    def find_log(self) -> str:
        return os.path.join(self.dir, 'tools/planner/runs/2026-10-16-sgtest-find-find.log')

    def __exit__(self, *exc):
        shutil.rmtree(self.dir, ignore_errors=True)
        for p in glob.glob('/tmp/gtm-hub-sgtest-b1-find-*.log'):
            os.remove(p)


def test_find_sh_syntax() -> None:
    p = subprocess.run(['bash', '-n', FIND_SH], capture_output=True, text=True)
    check('find.sh: bash -n passes', (p.returncode, p.stderr), (0, ''))


def test_find_sh_refuse_stops_before_any_account() -> None:
    with Repo('refuse') as r:
        p = r.run(3)
        check('refuse: exit 1', p.returncode, 1)
        check('refuse: the guard ran', os.path.exists(r.guard_ran), True)
        check('refuse: prints why, then says it did not start',
              ("spend guard: REFUSE Apify has $9.00 left" in p.stdout,
               'finder: not started, the spend guard refused' in p.stdout), (True, True))
        check('refuse: no account searched, no find log, no sync',
              (r.finder_calls(), os.path.exists(r.find_log()), 'batch_log' in p.stdout), ([], False, False))
        p = r.run(3, SPEND_GUARD='0')
        check('SPEND_GUARD=0: guard skipped, every account searched',
              (p.returncode, os.path.exists(r.guard_ran), len(r.finder_calls())), (0, False, 3))


def test_find_sh_warn_and_broken_guard_never_block() -> None:
    for guard, line in (('warn', 'spend guard: warn Findymail has no capacity'),
                        ('ok', 'spend guard: ok (Apify $36.36 left'),
                        ('crash', 'spend guard: warn did not run (exit 1: RuntimeError: guard bug); not blocking'),
                        (None, 'spend guard: warn did not run (exit 1: ')):
        with Repo(guard) as r:
            p = r.run(3)
            name = guard or 'no guard module'
            check(f'{name}: exit 0, every account searched', (p.returncode, len(r.finder_calls())), (0, 3))
            check(f'{name}: the guard line printed once', p.stdout.count(line), 1)
            check(f'{name}: summary line', 'finder: 3 ok / 0 failed' in p.stdout, True)
            check(f'{name}: no traceback printed', 'Traceback' in p.stdout + p.stderr, False)


def test_find_sh_parallel() -> None:
    with Repo('ok') as r:
        p = r.run(24, FAKE_FIND_S='1.5')
        most = max(n for _, n in r.finder_calls())
        check('default: all 24 searched', (p.returncode, len(r.finder_calls())), (0, 24))
        check('default: more than 8 and at most 16 in flight', 8 < most <= 16, True)
        r.run(12, FAKE_FIND_S='1', FIND_PARALLEL='8')
        most = max(n for _, n in r.finder_calls())
        check('FIND_PARALLEL=8 (the off switch): at most 8 in flight', (len(r.finder_calls()), most <= 8, most > 1),
              (12, True, True))
        r.run(3, FAKE_FIND_S='0.2', P='1')
        check('the older P=1 still runs them one at a time', [n for _, n in r.finder_calls()], [1, 1, 1])
        r.run(3, FAKE_FIND_S='0.2', P='1', FIND_PARALLEL='3')
        check('FIND_PARALLEL wins over P', max(n for _, n in r.finder_calls()) > 1, True)


def main() -> int:
    for name, fn in list(globals().items()):
        if name.startswith('test_') and callable(fn):
            print(name)
            fn()
    if FAILURES:
        print(f'\n{len(FAILURES)} FAILED')
        for f in FAILURES:
            print(f'  - {f}')
        return 1
    print('\nall spend guard / find.sh tests passed')
    return 0


if __name__ == '__main__':
    sys.exit(main())
