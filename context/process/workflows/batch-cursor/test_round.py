"""Offline tests for round.py: a temp repo with fake tools (batch.py, pick.py,
find.sh, bank.py, the finder, the sweep) at their real paths, so round.py runs
its real subprocesses, detached batch processes and background prepare
against fakes. Nothing is paid, nothing touches git, Attio or the network.

    python3 context/process/workflows/batch-cursor/test_round.py
"""
from __future__ import annotations

import contextlib
import importlib.util
import io
import json
import os
import shutil
import signal
import subprocess
import sys
import tempfile
import time

HERE = os.path.dirname(os.path.abspath(__file__))
ROUND_PY = os.path.join(HERE, 'round.py')
L, D, T = 'cursor-tr', '2026-10-06', '2026-10-13'
RUNS = 'tools/planner/runs'
FAILURES: list[str] = []


def check(label, got, want):
    if got != want:
        FAILURES.append(f'{label}: got {got!r}, want {want!r}')


# ------------------------------------------------------------------ the fake repo

FAKE_BATCH = r'''
"""Fake batch.py: the contract's module API (env, batch_files, commit_and_push,
git_lock, plan_lock) and a CLI (check, init, run) scripted by scenario.json."""
import argparse, contextlib, fcntl, glob, json, os, sys, time
from datetime import datetime, timezone

ROOT = os.environ['ROUND_ROOT']
RUNS = 'tools/planner/runs'
PIPE = {'prepare': ('contact', ['listings']), 'contact': ('hooks-write', ['openers', 'identify']),
        'hooks-write': ('hooks-judge', ['write']), 'hooks-judge': ('finish', ['judge']),
        'finish': (None, ['report'])}
COUNTS = {'listings': 2, 'openers': 1, 'identify': 5, 'write': 1, 'judge': 1}


def now():
    return datetime.now(timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')


def env():
    e = dict(os.environ)
    e['PYTHONPATH'] = ROOT
    e['PYTHONUNBUFFERED'] = '1'
    return e


def batch_files(s):
    out = set()
    for pat in (f"tools/*/runs/*{s['B']}*", f"tools/*/runs/*{s['B']}*/**", f"{RUNS}/{s['plan_date']}-{s['label']}-*"):
        out.update(os.path.relpath(x, ROOT) for x in glob.glob(os.path.join(ROOT, pat), recursive=True)
                   if os.path.isfile(x))
    return sorted(out)


def commit_and_push(files, title, body='', push=True, target='main'):
    with open(os.path.join(ROOT, 'commits.jsonl'), 'a') as f:
        f.write(json.dumps({'title': title, 'files': files, 'push': push, 'target': target}) + '\n')
    call_log(f'commit {title}')          # in calls.log too: a commit's order against the syncs
    return 'committed (fake)'


@contextlib.contextmanager
def _flock(path):
    with open(path, 'a+') as f:
        fcntl.flock(f, fcntl.LOCK_EX)
        try:
            yield
        finally:
            fcntl.flock(f, fcntl.LOCK_UN)


def git_lock():
    return _flock(os.environ['GIT_LOCK_PATH'])


def plan_lock():
    return _flock(os.environ['PLAN_LOCK_PATH'])


def call_log(line):
    with open(os.path.join(ROOT, 'calls.log'), 'a') as f:
        f.write(line + '\n')


def scenario():
    with open(os.path.join(ROOT, 'scenario.json')) as f:
        return json.load(f)


def state_rel(s):
    return f"{RUNS}/{s['plan_date']}-{s['B']}-cursor-state.json"


def save(s):
    p = os.path.join(ROOT, state_rel(s))
    with open(p + '.tmp', 'w') as f:
        json.dump(s, f, indent=1)
    os.replace(p + '.tmp', p)


def mark(s, stage, status, **extra):
    st = s['stages'].setdefault(stage, {})
    st['status'] = status
    st['started' if status == 'running' else 'ended'] = now()
    st.update(extra)
    s['current'] = stage
    save(s)


def cmd_init(argv):
    ap = argparse.ArgumentParser()
    for k in ('--label', '--batch', '--today', '--plan-today', '--plan-date', '--max-rounds', '--budget',
              '--sheet-snapshot'):
        ap.add_argument(k)
    for k in ('--skip-sweep', '--round', '--linkedin', '--no-push', '--force'):
        ap.add_argument(k, action='store_true')
    a = ap.parse_args(argv)
    B = f'{a.label}-{a.batch}'
    call_log(f"init {B}{' round' if a.round else ''}{' linkedin' if a.linkedin else ''}"
             f"{' skip-sweep' if a.skip_sweep else ''}")
    s = {'label': a.label, 'batch': a.batch, 'B': B, 'plan_date': a.plan_date, 'today': a.today,
         'plan_today': a.plan_today, 'budget': float(a.budget), 'max_rounds': int(a.max_rounds),
         'final': {k: f'{RUNS}/{a.plan_date}-{B}-final-{k}.json' for k in ('plan', 'routing', 'research')},
         'stages': {}, 'tasks': [], 'next': 'prepare', 'current': None, 'round': a.round, 'linkedin': a.linkedin,
         'presence': {}, 'contact': {'rounds': 0, 'spend': 0.0, 'found': 0, 'failed': 0, 'by_round': [], 'notes': []},
         'summary': None, 'created': now()}
    save(s)
    with open(os.environ['BATCH_POINTER'], 'w') as f:
        json.dump({'state': state_rel(s), 'B': B}, f)
    return 0


def cmd_run(stage):
    with open(os.environ['BATCH_POINTER']) as f:
        rel = json.load(f)['state']
    with open(os.path.join(ROOT, rel)) as f:
        s = json.load(f)
    B, b = s['B'], s['batch']
    sc_all = scenario()
    cfg = sc_all.get(b, {})
    sc = cfg.get(stage, {})
    ap = os.path.join(ROOT, f'fake-attempts-{B}.json')
    att = json.load(open(ap)) if os.path.exists(ap) else {}
    n = att[stage] = att.get(stage, 0) + 1
    json.dump(att, open(ap, 'w'))
    call_log(f'run {B} {stage} {n}')
    if stage != s['next']:
        print(f"next stage is {s['next']}, not {stage}")
        return 2
    mark(s, stage, 'running', pid=os.getpid())
    s['tasks'] = []
    save(s)
    if n <= sc.get('die', 0):
        os._exit(9)                     # a lost process: the state still says running
    sl = sc.get('sleep', sc_all.get('sleep', 0.05))
    if isinstance(sl, list):
        sl = sl[min(n, len(sl)) - 1]
    time.sleep(sl)
    if n <= sc.get('fail', 0):
        mark(s, stage, 'failed', error=f'scripted failure {n} of {stage}')
        print(f'FAILED {stage}')
        return 1
    nxt, kinds = PIPE[stage]
    tasks = []
    for kind in kinds:
        if kind == 'report':
            tasks.append({'kind': 'report', 'prompts': []})
            continue
        d = os.path.join(ROOT, 'tools/research/runs', f"{s['today']}-{B}-{kind}")
        os.makedirs(os.path.join(d, 'prompts'), exist_ok=True)
        os.makedirs(os.path.join(d, 'responses'), exist_ok=True)
        ps = []
        for i in range(1, cfg.get('tasks', {}).get(kind, COUNTS[kind]) + 1):
            p = os.path.join(d, 'prompts', f'{kind}-{i:02d}.md')
            with open(p, 'w') as f:
                f.write(f"{kind} prompt {i} for {B}\nWrite the JSON to: "
                        f"{os.path.join(d, 'responses', f'{kind}-{i:02d}.json')}\n")
            ps.append(p)
        if ps:
            tasks.append({'kind': kind, 'prompts': ps})
    if stage == 'contact':
        with open(os.path.join(ROOT, s['final']['plan']), 'w') as f:
            json.dump({'picks': [1, 2]}, f)
        s['contact'].update(rounds=3, spend=0.84)
    s['tasks'], s['next'] = tasks, nxt
    mark(s, stage, 'done')
    return 0


def main(argv):
    if argv[0] == 'check':
        call_log('check ' + ' '.join(argv[1:]))
        if '--out' in argv:          # the preflight findings round_report (and step_hiring) read
            with open(os.path.join(ROOT, argv[argv.index('--out') + 1]), 'w') as f:
                json.dump({'vendor_health': {'flags': scenario().get('vendor_flags', [])},
                           'outreach_copy': {'live_hooks': scenario().get('live_hooks', [])},
                           'ready': not scenario().get('check_exit')}, f)
        return int(scenario().get('check_exit', 0))
    if argv[0] == 'init':
        return cmd_init(argv[1:])
    if argv[0] == 'run':
        return cmd_run(argv[1])
    return 2


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
'''

COMMON = r'''
import json, os, re, sys
from datetime import datetime, timezone
ROOT = os.environ['ROUND_ROOT']
DAY = datetime.now(timezone.utc).strftime('%Y-%m-%d')
SC = json.load(open(os.path.join(ROOT, 'scenario.json')))
def log(line):
    open(os.path.join(ROOT, 'calls.log'), 'a').write(line + '\n')
def slug(x):
    return re.sub(r'[^a-z0-9]+', '-', x.lower())
'''

FAKE_PICK = COMMON + r'''
import argparse
ap = argparse.ArgumentParser()
ap.add_argument('--label'); ap.add_argument('--batches'); ap.add_argument('--plan-date'); ap.add_argument('--apply', action='store_true')
ap.add_argument('--today'); ap.add_argument('--accounts', type=int)
a = ap.parse_args()
log('pick')
if SC.get('pick_exit'):
    sys.exit(SC['pick_exit'])
lines = []
for b in a.batches.split(','):
    doms = [f'{b}-acc{i}.com' for i in range(SC.get('accounts', 3))]
    open(os.path.join(ROOT, f'tools/planner/runs/{a.plan_date}-{a.label}-{b}-cohort.txt'), 'w').write(
        ''.join(f'rec-{b}-{i}\t{d}\t{d}\n' for i, d in enumerate(doms)))
    lines += [f'{a.label}-{b} {d}' for d in doms]
open(os.path.join(ROOT, f'tools/planner/runs/{a.plan_date}-{a.label}-find.txt'), 'w').write('\n'.join(lines) + '\n')
open(os.path.join(ROOT, f'tools/finder/runs/{DAY}-{a.label}-precheck.json'), 'w').write('{}')
json.dump({'label': a.label, 'never_picked': 9}, open(os.path.join(ROOT, f'tools/planner/runs/{DAY}-{a.label}-pool.json'), 'w'))
'''

FAKE_FIND = COMMON + r'''
pairs = [l.split() for l in open(sys.argv[1]) if l.strip()]
log(f'find.sh {len(pairs)}')
for b, d in pairs:
    stem = os.path.join(ROOT, 'tools/finder/runs', f'{DAY}-{b}-find-{slug(d)}')
    if d in SC.get('find_fail', []):
        continue
    if d in SC.get('find_partial', []):      # died between its people CSV and its report
        open(stem + '-people.csv', 'w').write('x')
        continue
    json.dump({'report': {}}, open(stem + '.json', 'w'))
'''

FAKE_FINDER = COMMON + r'''
args = sys.argv[1:]
label = args[args.index('--label') + 1]
log(f'finder {label}')
s = slug(label).strip('-')
if [x for x in os.listdir(os.path.join(ROOT, 'tools/finder/runs')) if x.endswith(f'-{s}-people.csv')]:
    print('[find] people.csv already exists; pick a new --label')
    sys.exit(2)
if SC.get('finder_exit'):
    sys.exit(SC['finder_exit'])
json.dump({'report': {}}, open(os.path.join(ROOT, 'tools/finder/runs', f'{DAY}-{s}.json'), 'w'))
'''

FAKE_BANK = COMMON + r'''
lst = sys.argv[1]
label = os.path.basename(lst).split('-', 3)[3].rsplit('-find.txt', 1)[0]
log(f'bank {os.path.basename(lst)}')
json.dump({}, open(os.path.join(ROOT, f'tools/ingest/runs/{DAY}-{label}-bank.json'), 'w'))
'''

FAKE_SWEEP = COMMON + "log('sweep')\n"

FAKE_HIRING = COMMON + r'''
args = sys.argv[1:]
assert args and args[0] == 'hiring', args
label = args[args.index('--label') + 1]
log('hiring ' + ' '.join(args[1:]))
if SC.get('hiring_vendor_failed'):
    print('!!! VENDOR FAILED: indeed timed out on 3 of 5 accounts')
if SC.get('hiring_exit'):
    sys.exit(SC['hiring_exit'])
json.dump({'facts': []}, open(os.path.join(ROOT, f'tools/research/runs/{DAY}-{label}-facts.json'), 'w'))
'''

FAKE_BATCH_LOG = COMMON + r'''
log('batch_log ' + ' '.join(sys.argv[1:]))
sys.exit(SC.get('batch_log_exit', 0))
'''


def make_root(scenario: dict | None = None) -> str:
    root = tempfile.mkdtemp(prefix='round-test-')
    for d in (RUNS, 'tools/finder/runs', 'tools/ingest/runs', 'tools/research/runs', 'context/history',
              'context/process/workflows/batch'):
        os.makedirs(os.path.join(root, d), exist_ok=True)
    files = {'fake_batch.py': FAKE_BATCH, 'tools/__init__.py': '', 'tools/ingest/__init__.py': '',
             'tools/ingest/sweep_completed.py': FAKE_SWEEP, 'tools/finder/__init__.py': '',
             'tools/finder/__main__.py': FAKE_FINDER, 'tools/research/__init__.py': '',
             'tools/research/__main__.py': FAKE_HIRING, 'context/process/workflows/batch/pick.py': FAKE_PICK,
             'context/process/workflows/batch/bank.py': FAKE_BANK, 'fake_find.py': FAKE_FIND,
             'context/process/workflows/batch/batch_log.py': FAKE_BATCH_LOG,
             'context/process/workflows/batch/find.sh': f'#!/bin/bash\nexec "{sys.executable}" "{root}/fake_find.py" "$@"\n',
             'scenario.json': json.dumps(scenario or {})}
    for rel, body in files.items():
        with open(os.path.join(root, rel), 'w') as f:
            f.write(body)
    return root


def set_scenario(root, scenario):
    with open(os.path.join(root, 'scenario.json'), 'w') as f:
        json.dump(scenario, f)


class FakeReport:
    calls = 0

    @staticmethod
    def draft(rs, root):
        FakeReport.calls += 1
        rel = f"{RUNS}/{rs['plan_date']}-{rs['label']}-round-report.md"
        with open(os.path.join(root, rel), 'w') as f:
            f.write('# draft\n')
        return rel


class FakeDispatch:
    calls: list = []

    @staticmethod
    def dispatch(rs, save, batches, apply, approval, root, rerun=False):
        FakeDispatch.calls.append(('dispatch', list(batches), apply, approval, rerun))
        rs['approval'] = {'text': approval, 'at': now(), 'batches': list(batches)}
        rs['dispatch'] = {b: {'status': 'dry' if not apply else 'done'} for b in batches}
        save()
        return 0

    @staticmethod
    def reject_rule_breakers(rs, root, apply=True, as_of=None):
        FakeDispatch.calls.append(('reject', apply))
        rs['rule_rejects'] = {'status': 'done', 'hits': 0, 'drafts': 0, 'by_id': {}}
        return rs['rule_rejects']

    @staticmethod
    def writeback(rs, save, apply, root):
        FakeDispatch.calls.append(('writeback', apply))
        return 0


_n = 0


def now():
    return time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime())


def load_round(root):
    """A fresh round.py module bound to this temp repo."""
    global _n
    _n += 1
    os.environ.update(ROUND_ROOT=root, ROUND_BATCH_PY=os.path.join(root, 'fake_batch.py'),
                      GIT_LOCK_PATH=os.path.join(root, 'git.flock'), PLAN_LOCK_PATH=os.path.join(root, 'plan.flock'),
                      # Every test but the one that targets this directly acts as the re-exec'd
                      # process already: cmd_dispatch's F1.8b pull-then-reexec is real os.execv in
                      # production and must never fire against the test runner's own process.
                      ROUND_DISPATCH_REEXECED='1')
    os.environ.pop('ROUND_POINTER', None)
    spec = importlib.util.spec_from_file_location(f'round_under_test_{_n}', ROUND_PY)
    rp = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(rp)
    rp.POLL = 0.05
    rp._lib = lambda name: {'round_report': FakeReport, 'round_dispatch': FakeDispatch}[name]
    return rp


def call(rp, *argv) -> tuple[int, str]:
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        try:
            code = rp.main(list(argv))
        except SystemExit as e:
            print(e)
            code = 1
    return code, buf.getvalue()


def init(rp, batches='b1,b2,b3,b4', *extra):
    return call(rp, 'init', '--label', L, '--batches', batches, '--today', T, '--plan-date', D, *extra)


def job_prompts(out: str) -> list[str]:
    return [x.strip() for x in out.splitlines() if x.startswith('  tools/research/runs/') and x.strip().endswith('.md')]


def answer(root, out, bad=()):
    """The fake subagents: a valid response for every prompt of every JOB,
    except `bad` ones, which get an empty object (invalid)."""
    for p in job_prompts(out):
        resp = os.path.join(root, p.replace('/prompts/', '/responses/')[:-3] + '.json')
        with open(resp, 'w') as f:
            json.dump({} if p in bad or any(p.endswith(b) for b in bad) else {'ok': True, 'prompt': p}, f)


def drive(rp, root, *, settle='0.3', max_calls=60, bad=(), stop_on=(1, 4)):
    outs = []
    for _ in range(max_calls):
        code, out = call(rp, 'next', '--max-seconds', '15', '--settle', settle)
        outs.append((code, out))
        if code == 0 and 'NEXT: run jobs' in out:
            answer(root, out, bad)
            continue
        if code in stop_on or code not in (0, 3):
            break
    return outs


def rstate(root) -> dict:
    with open(os.path.join(root, RUNS, f'{D}-{L}-round-state.json')) as f:
        return json.load(f)


def bstate(root, b) -> dict:
    with open(os.path.join(root, RUNS, f'{D}-{L}-{b}-cursor-state.json')) as f:
        return json.load(f)


def calls(root) -> list[str]:
    p = os.path.join(root, 'calls.log')
    return open(p).read().splitlines() if os.path.exists(p) else []


def commits(root) -> list[dict]:
    p = os.path.join(root, 'commits.jsonl')
    return [json.loads(x) for x in open(p)] if os.path.exists(p) else []


def cleanup(rp):
    for p in rp.CHILDREN.values():
        if p.poll() is None:
            p.kill()
            p.wait()


@contextlib.contextmanager
def repo(scenario=None):
    root = make_root(scenario)
    rp = load_round(root)
    try:
        yield root, rp
    finally:
        cleanup(rp)
        shutil.rmtree(root, ignore_errors=True)


# ------------------------------------------------------------------ pure

def test_group_jobs():
    with repo() as (root, rp):
        g = lambda *a, **k: rp.group_jobs(*a, **dict({'listings_firms': 0}, **k))   # the rules before 2026-10-24
        ps = lambda tag, n: [f'{tag}-{i:02d}' for i in range(1, n + 1)]
        jobs = g([('b1', 'listings', ps('b1L', 13)), ('b2', 'listings', ps('b2L', 2)), ('b1', 'email1', ps('b1E', 5)),
                  ('b2', 'identify', ps('b2I', 9))], ['b1', 'b2'], 6)
        check('six jobs, no split needed', [(j['b'], j['kind'], len(j['prompts'])) for j in jobs],
              [('b1', 'listings', 13), ('b2', 'listings', 2), ('b2', 'identify', 3), ('b2', 'identify', 3),
               ('b2', 'identify', 3), ('b1', 'email1', 5)])
        jobs = g([('b1', 'listings', ps('b1L', 13)), ('b1', 'email1', ps('b1E', 5))], ['b1'], 4)
        check('spare slots split the biggest listings job', [len(j['prompts']) for j in jobs if j['kind'] == 'listings'],
              [4, 3, 6])
        check('every prompt once, in order', [p for j in jobs if j['kind'] == 'listings' for p in j['prompts']],
              ps('b1L', 13))
        check('email1 never split', [len(j['prompts']) for j in jobs if j['kind'] == 'email1'], [5])
        jobs = g([('b1', 'email1', ps('e', 5)), ('b1', 'write', ps('w', 4)), ('b1', 'judge', ps('j', 4))], ['b1'], 6)
        check('email1/write/judge one job each even with free slots', len(jobs), 3)
        pend = [(b, k, ps(f'{b}{k}', 1)) for b in ('b1', 'b2', 'b3', 'b4') for k in ('judge', 'write', 'email1', 'listings')]
        jobs = g(pend, ['b1', 'b2', 'b3', 'b4'], 6)
        check('over the cap: listings first, then email1, batch order',
              [(j['b'], j['kind']) for j in jobs],
              [('b1', 'listings'), ('b2', 'listings'), ('b3', 'listings'), ('b4', 'listings'), ('b1', 'email1'),
               ('b2', 'email1')])
        jobs = g([('b1', 'identify', ps('i', 9))], ['b1'], 3)
        check('identify in even chunks of 4 at most', [len(j['prompts']) for j in jobs], [3, 3, 3])
        jobs = g([('b1', 'identify', ps('i', 13))], ['b1'], 1)
        check('cap 1 keeps the first chunk', [len(j['prompts']) for j in jobs], [4])
        jobs = g([('b1', 'identify', ps('i', 5)), ('b1', 'listings', [])], ['b1'], 2)
        check('5 identify -> 3+2; an empty kind is no job', [len(j['prompts']) for j in jobs], [3, 2])
        jobs = g([('b1', 'identify', ps('i', 4))], ['b1'], 6)
        check('identify split further into spare slots', sorted(len(j['prompts']) for j in jobs), [1, 1, 1, 1])
        # LISTINGS_FIRMS_PER_JOB (cost research 2026-10-24): on by default, 5 firms = one prompt per job;
        # a listings wave may use up to LISTINGS_MAX_JOBS subagents so it stays one or two waves
        g = rp.group_jobs
        check('listings: 5 firms per job, up to 12 jobs, by default',
              (rp.LISTINGS_FIRMS_PER_JOB, rp.LISTINGS_MAX_JOBS), (5, 12))
        jobs = g([('b1', 'listings', ps('b1L', 4)), ('b2', 'listings', ps('b2L', 3)), ('b1', 'email1', ps('e', 1))],
                 ['b1', 'b2'], 6)
        check('on: one listings prompt per job, the wave widens to 7 for them; email1 wait',
              [(j['b'], j['kind'], j['prompts']) for j in jobs],
              [('b1', 'listings', ['b1L-01']), ('b1', 'listings', ['b1L-02']), ('b1', 'listings', ['b1L-03']),
               ('b1', 'listings', ['b1L-04']), ('b2', 'listings', ['b2L-01']), ('b2', 'listings', ['b2L-02']),
               ('b2', 'listings', ['b2L-03'])])
        pend = [(b, 'listings', ps(f'{b}L', 5)) for b in ('b1', 'b2', 'b3', 'b4')]
        jobs = g(pend, ['b1', 'b2', 'b3', 'b4'], 6)
        check('20 listings prompts: 12 now (LISTINGS_MAX_JOBS), 8 on the next call',
              (len(jobs), all(len(j['prompts']) == 1 for j in jobs), jobs[-1]['prompts']), (12, True, ['b3L-02']))
        jobs = g([('b1', 'listings', ps('L', 2)), ('b1', 'identify', ps('i', 4))], ['b1'], 6)
        check('a small listings wave keeps --max-jobs and still splits identify into spare slots',
              sorted((j['kind'], len(j['prompts'])) for j in jobs),
              [('identify', 1), ('identify', 1), ('identify', 1), ('identify', 1), ('listings', 1), ('listings', 1)])
        jobs = g([('b1', 'listings', ps('L', 4)), ('b1', 'email1', ps('e', 1))], ['b1'], 2, listings_firms=0)
        check('off (LISTINGS_FIRMS_PER_JOB=0): one listings job per batch at --max-jobs',
              [(j['kind'], len(j['prompts'])) for j in jobs], [('listings', 4), ('email1', 1)])
        jobs = g([('b1', 'listings', ps('L', 5))], ['b1'], 6, listings_firms=10)
        check('10 firms: chunks of 2 prompts, spare slots still split', sorted(len(j['prompts']) for j in jobs),
              [1, 1, 1, 1, 1])


def test_paths_and_responses():
    with repo() as (root, rp):
        check('a /workspace prompt path made repo-relative',
              rp.repo_rel('/workspace/tools/research/runs/r1/prompts/openers-02.md'), 'tools/research/runs/r1/prompts/openers-02.md')
        check('a path under this root', rp.repo_rel(os.path.join(root, 'tools/x.md')), 'tools/x.md')
        check('response path', rp.response_rel('tools/research/runs/r1/prompts/judge-03.md'),
              'tools/research/runs/r1/responses/judge-03.json')
        d = os.path.join(root, 'tools/research/runs/r1')
        os.makedirs(os.path.join(d, 'prompts'))
        os.makedirs(os.path.join(d, 'responses'))
        p = 'tools/research/runs/r1/prompts/write-01.md'
        resp = os.path.join(d, 'responses/write-01.json')
        check('missing response invalid', rp.response_valid(p), False)
        for body, want in (('{}', False), ('[]', False), ('not json', False), ('{"a": 1}', True), ('[1]', True)):
            open(resp, 'w').write(body)
            check(f'response {body!r}', rp.response_valid(p), want)
        check('finder slug strips dashes', rp.finder_slug('X-b1-find-a-com-'), 'x-b1-find-a-com')


# ------------------------------------------------------------------ simulated rounds

def test_full_round():
    with repo({'b1': {'tasks': {'openers': 3}}}) as (root, rp):
        rp.LISTINGS_FIRMS_PER_JOB = 0   # the --max-jobs cap rules below; per-job listings chunks: test_group_jobs
        FakeReport.calls = 0
        code, out = init(rp, 'b1,b2,b3,b4', '--max-jobs', '3')
        check('init exit', code, 0)
        check('init prints the next step', out.strip().splitlines()[-1].startswith('NEXT: run'), True)
        for b in ('b1', 'b2', 'b3', 'b4'):
            check(f'{b} state exists', os.path.exists(os.path.join(root, RUNS, f'{D}-{L}-{b}-cursor-state.json')), True)
            check(f'{b} pointer', json.load(open(os.path.join(root, '.cursor-round', f'{L}-{b}.json')))['B'], f'{L}-{b}')
        check('batch.py init in round mode, linkedin on the first batch only',
              [c for c in calls(root) if c.startswith('init')],
              [f'init {L}-b1 round linkedin skip-sweep', f'init {L}-b2 round skip-sweep',
               f'init {L}-b3 round skip-sweep', f'init {L}-b4 round skip-sweep'])
        outs = drive(rp, root, settle='1.0')
        code, out = outs[-1]
        check('round ends at the report', code, 4)
        check('says write the report', out.strip().splitlines()[-1], 'NEXT: write the round report')
        check('every output ends with a NEXT line', all(o.strip().splitlines()[-1].startswith('NEXT: ') for _, o in outs), True)
        rs = rstate(root)
        check('report drafted once', (rs['report']['status'], FakeReport.calls), ('drafted', 1))
        for b in ('b1', 'b2', 'b3', 'b4'):
            bs = bstate(root, b)
            check(f'{b} in review', (bs['next'], bs['stages']['finish']['status']), (None, 'done'))
        c = calls(root)
        check('shared steps once each', [x.split()[0] for x in c if x.split()[0] in ('check', 'sweep', 'pick', 'find.sh', 'bank')],
              ['check', 'sweep', 'pick', 'find.sh', 'bank'])
        check('check asked for P on the plan day, linkedin, and a preflight file',
              [x for x in c if x.startswith('check')], [f'check --plan-today {T} --out {RUNS}/{D}-{L}-preflight.json '
                                                        f'--linkedin'])
        pf = json.load(open(os.path.join(root, RUNS, f'{D}-{L}-round-prepare.json')))
        check('the check step records the preflight file', (pf['steps']['check'].get('preflight'),
                                                              pf['steps']['check'].get('vendor_flags')),
              (f'{RUNS}/{D}-{L}-preflight.json', 0))
        check('the hard rule-breakers were rejected before the report draft',
              rs.get('rule_rejects', {}).get('status'), 'done')
        check('bank got the find.txt', [x for x in c if x.startswith('bank')], [f'bank {D}-{L}-find.txt'])
        cm = commits(root)
        picked = [x for x in cm if x['title'] == f'{L} (cursor round): accounts picked']
        check('account lists committed right after the pick', len(picked), 1)
        if picked:
            check('the pick commit holds all 4 cohorts and the find list',
                  sorted(f for f in picked[0]['files'] if f.endswith(('cohort.txt', 'find.txt'))),
                  sorted([f'{RUNS}/{D}-{L}-b{i}-cohort.txt' for i in range(1, 5)] + [f'{RUNS}/{D}-{L}-find.txt']))
            pools = [f for f in picked[0]['files'] if f.endswith('-pool.json')]
            check('the pick commit holds the pool json (dated the real day, not the plan date)',
                  (len(pools), pools and pools[0].startswith(f'{RUNS}/{D}-')), (1, False))
            check('pick commit comes before prepare done',
                  cm.index(picked[0]) < [x['title'] for x in cm].index(f'{L} (cursor round): prepare done'), True)
        check('every next commits with the round title', all(x['title'].startswith(f'{L} (cursor round): ') for x in cm), True)
        waves = rs['waves']
        check('no wave over max-jobs 3', max(len(w['jobs']) for w in waves) <= 3, True)
        check('wave 1 = the first three batches\' listings (priority + cap)',
              [(j['batch'], j['kind']) for j in waves[0]['jobs']],
              [(f'{L}-b1', 'listings'), (f'{L}-b2', 'listings'), (f'{L}-b3', 'listings')])
        check('b4 listings waited for the next wave', (f'{L}-b4', 'listings') in
              [(j['batch'], j['kind']) for j in waves[1]['jobs']], True)
        op = [j for w in waves for j in w['jobs'] if j['kind'] == 'openers' and j['batch'] == f'{L}-b1']
        check('b1 openers issued as one job of 3', [len(j['prompts']) for j in op], [3])
        idj = [j for w in waves for j in w['jobs'] if j['kind'] == 'identify']
        check('identify jobs at most 4 prompts', all(len(j['prompts']) <= 4 for j in idj), True)
        listing_out = next(o for _, o in outs if 'subagent batch-listings' in o)
        check('listings jobs have no plan yet', 'plan none yet' in listing_out, True)
        opener_out = next(o for _, o in outs if 'subagent batch-openers' in o)
        check('opener jobs name the frozen plan', f'plan {RUNS}/{D}-{L}-b1-final-plan.json' in opener_out
              or f'-final-plan.json' in opener_out, True)
        check('JOB line format', any(l.startswith(f'JOB 1 | subagent batch-listings | batch {L}-b1 | today {T} | plan ')
                                     for l in outs[0][1].splitlines()), True)
        code, out = call(rp, 'report', '--written')
        check('report --written', (code, out.strip().splitlines()[-1]), (0, "NEXT: wait for Luka's approval"))
        code, out = call(rp, 'next', '--max-seconds', '2')
        check('after the report: wait for approval', (code, out.strip().splitlines()[-1]), (0, "NEXT: wait for Luka's approval"))
        FakeDispatch.calls = []
        line = f'Luka approved round {L}, batches b1,b2,b4: "yes, hold b3"'
        code, out = call(rp, 'dispatch', '--approval', line)
        check('dispatch without --batches refused, nothing routed', (code, 'name the batches' in out, FakeDispatch.calls),
              (1, True, []))
        code, out = call(rp, 'dispatch', '--approval', line, '--batches', f'{L}-b1,b2,b4')
        check('dispatch dry run routed with exactly the named batches (both name forms)', (code, FakeDispatch.calls),
              (0, [('dispatch', ['b1', 'b2', 'b4'], False, line, False)]))
        check('dispatch result saved through save()', sorted(rstate(root)['dispatch']), ['b1', 'b2', 'b4'])
        code, out = call(rp, 'next', '--max-seconds', '2')
        check('approved but not dispatched: next says run dispatch again',
              (code, out.strip().splitlines()[-1], 'b3' in out.split('not dispatched yet:')[1].split('.')[0]),
              (0, 'NEXT: run the dispatch section again', False))
        code, out = call(rp, 'dispatch', '--apply', '--batches', 'b1')
        check('--apply without approval refused', code, 1)
        code, out = call(rp, 'dispatch', '--approval', line, '--batches', 'b1,b2,b4', '--apply')
        code, out = call(rp, 'next', '--max-seconds', '2')
        check('every approved batch dispatched: next says done', (code, out.strip().splitlines()[-1]), (0, 'NEXT: done'))
        code, out = call(rp, 'status')
        check('status prints the approval and each dispatch', ('batches b1,b2,b4' in out, f'dispatch {L}-b1: done' in out),
              (True, True))
        code, out = call(rp, 'status', '--json')
        check('status --json parses', json.loads(out)['round']['label'], L)


def test_settle_merges_close_finishers():
    sc = {'b1': {'prepare': {'sleep': 0.05}}, 'b2': {'prepare': {'sleep': 1.0}}, 'b3': {'prepare': {'sleep': 1.5}},
          'b4': {'prepare': {'sleep': 8.0}}}
    for settle, want in (('3.0', ['b1', 'b2', 'b3']), ('0', ['b1'])):
        with repo(sc) as (root, rp):
            init(rp)
            code, out = call(rp, 'next', '--max-seconds', '12', '--settle', settle)
            check(f'settle {settle}: jobs returned', (code, out.strip().splitlines()[-1]), (0, 'NEXT: run jobs'))
            w = rstate(root)['waves']
            check(f'settle {settle}: wave 1 batches', sorted({j['batch'][len(L) + 1:] for j in w[0]['jobs']}) if w else None,
                  want)


def test_wave_holders():
    """Only stages that end in jobs soon hold a wave (2026-10-16): contact (the
    email lookups) and finish (the report) never do; --hold-all is the old rule."""
    with repo() as (root, rp):
        views = [{'b': 'b1', 'action': 'running', 'stage': 'contact'},
                 {'b': 'b2', 'action': 'running', 'stage': 'contact2'},
                 {'b': 'b3', 'action': 'running', 'stage': 'finish'},
                 {'b': 'b4', 'action': 'jobs', 'stage': 'hooks-write'},
                 {'b': 'b5', 'action': 'running', 'stage': 'hooks-write'},
                 {'b': 'b6', 'action': 'running', 'stage': 'prepare'},
                 {'b': 'b7', 'action': 'running', 'stage': 'hooks-judge'},
                 {'b': 'b8', 'action': 'review', 'stage': None}]
        check('holders: the stages that end in jobs soon', rp.wave_holders({'action': 'done'}, views),
              ['b2 contact2', 'b5 hooks-write', 'b6 prepare', 'b7 hooks-judge'])
        check('lookups and finish alone hold nothing', rp.wave_holders({'action': 'done'}, views[:1] + views[2:4]), [])
        check('--hold-all: every running stage and the round prepare, as before',
              rp.wave_holders({'action': 'running'}, views, hold_all=True),
              ['round prepare', 'b1 contact', 'b2 contact2', 'b3 finish', 'b5 hooks-write', 'b6 prepare',
               'b7 hooks-judge'])
        check('default settle 180 s', rp.SETTLE_S, 180)


def test_lookups_never_hold_a_wave():
    """b1's contact ends in jobs while b2's contact (the email lookups) runs on:
    the wave goes at once, not after the settle. --hold-all waits the settle."""
    sc = {'b2': {'contact': {'sleep': 8.0}}}
    for extra, held in (((), False), (('--hold-all',), True)):
        with repo(sc) as (root, rp):
            init(rp, 'b1,b2')
            code, out = call(rp, 'next', '--max-seconds', '12', '--settle', '3', *extra)
            check(f'{extra}: wave 1', (code, len(rstate(root)['waves'])), (0, 1))
            answer(root, out)
            t0 = time.time()
            code, out = call(rp, 'next', '--max-seconds', '12', '--settle', '3', *extra)
            took = time.time() - t0
            w = rstate(root)['waves']
            check(f'{extra}: wave 2 issued', (code, len(w)), (0, 2))
            check(f'{extra}: wave 2 is b1 only (b2 still looking up)',
                  sorted({(j['batch'][len(L) + 1:], j['kind']) for j in w[-1]['jobs']}),
                  [('b1', 'identify'), ('b1', 'openers')])
            check(f'{extra}: b2 contact still running', bstate(root, 'b2')['stages']['contact']['status'], 'running')
            if held:
                check('--hold-all waited the whole settle', (took >= 2.9, w[-1]['held_s']), (True, 3))
            else:
                check('the lookups did not hold the wave', (took < 2.5, w[-1]['held_s']), (True, 0))


def test_reissue_then_give_up():
    with repo() as (root, rp):
        init(rp, 'b1')
        bad = ('listings-02.md',)
        outs = drive(rp, root, bad=bad, max_calls=6, stop_on=(1, 4))
        rs = rstate(root)
        p = f'tools/research/runs/{T}-{L}-b1-listings/prompts/listings-02.md'
        issued = sum(1 for w in rs['waves'] for j in w['jobs'] if p in j['prompts'])
        check('the bad prompt was issued 3 times', (issued, rs['prompt_attempts'].get(p)), (3, 3))
        check('then given up', p in rs['gave_up'], True)
        check('the good prompt issued once', rs['prompt_attempts'].get(p.replace('-02', '-01')), 1)
        check('the batch moved on with what exists', 'contact' in bstate(root, 'b1')['stages'], True)
        check('give-up logged', 'gave up on' in open(os.path.join(root, RUNS, f'{D}-{L}-round.log')).read(), True)


def test_lost_process_relaunched():
    sc = {'b1': {'prepare': {'die': 1}}, 'b2': {'prepare': {'sleep': [30, 0.05]}}}
    with repo(sc) as (root, rp):
        init(rp, 'b1,b2')
        code, out = call(rp, 'next', '--max-seconds', '6', '--settle', '0.3')
        rs = rstate(root)
        check('a dead pid is relaunched in the same call', rs['runs']['b1']['attempts'].get('prepare'), 2)
        check('b1 reached its jobs', (code, 'batch-listings' in out), (0, True))
        check('relaunch logged as lost', 'after it lost' in open(os.path.join(root, RUNS, f'{D}-{L}-round.log')).read(), True)
        # b2 is still in its 30 s first attempt: the VM is lost and the round
        # resumes on another machine (the old pid is gone, the host differs)
        pid = rs['runs']['b2']['pid']
        os.kill(pid, signal.SIGKILL)
        rs['runs']['b2']['host'] = 'old-vm'
        with open(os.path.join(root, RUNS, f'{D}-{L}-round-state.json'), 'w') as f:
            json.dump(rs, f)
        answer(root, out)
        code, out = call(rp, 'next', '--max-seconds', '6', '--settle', '0.3')
        rs = rstate(root)
        check('a stage recorded on another host is relaunched', rs['runs']['b2']['attempts'].get('prepare'), 2)
        check('b2 relaunched here', rs['runs']['b2']['host'] != 'old-vm', True)
        check('fake saw attempt 2', f'run {L}-b2 prepare 2' in calls(root), True)


def test_failed_stage_retry_once_then_failed():
    with repo({'b2': {'contact': {'fail': 3}}}) as (root, rp):
        FakeReport.calls = 0
        init(rp)
        outs = drive(rp, root)
        code, out = outs[-1]
        rs = rstate(root)
        check('round still reaches the report', code, 4)
        check('b2 marked failed after 2 attempts', (rs['runs']['b2']['failed'], rs['runs']['b2']['attempts'].get('contact')),
              (True, 2))
        check('the others are in review', [bstate(root, b)['stages']['finish']['status'] for b in ('b1', 'b3', 'b4')],
              ['done'] * 3)
        check('the failure is printed with the retry command', f'b2 FAILED at contact' in out and 'round.py retry b2' in out,
              True)
        code, out = call(rp, 'retry', 'b2')
        rs = rstate(root)
        check('retry clears the mark and counters', (code, rs['runs']['b2']['failed'], rs['runs']['b2']['attempts']),
              (0, False, {}))
        check('retry re-opens the report', rs['report']['status'], 'pending')
        outs = drive(rp, root)
        check('after the retry b2 reaches review', bstate(root, 'b2')['stages']['finish']['status'], 'done')
        check('fake contact ran 4 times (2 + retry: fail, then pass)',
              [x for x in calls(root) if x.startswith(f'run {L}-b2 contact')][-1], f'run {L}-b2 contact 4')
        check('report drafted again', (outs[-1][0], FakeReport.calls), (4, 2))


def test_init_resume_regenerates_pointers():
    with repo() as (root, rp):
        init(rp, 'b1,b2')
        shutil.rmtree(os.path.join(root, '.cursor-round'))
        os.remove(os.path.join(root, RUNS, f'{D}-{L}-b2-cursor-state.json'))   # an init that died half way
        code, out = call(rp, 'init', '--label', L, '--batches', 'b1,b2', '--today', '2026-10-14', '--plan-date', D)
        check('init on an existing round resumes', (code, out.splitlines()[0]), (0, f'resumed round {L}'))
        check('saved settings kept', 'kept the saved round' in out and rstate(root)['today'] == T, True)
        check('pointers regenerated', [os.path.exists(os.path.join(root, '.cursor-round', x))
                                       for x in ('current.json', f'{L}-b1.json', f'{L}-b2.json')], [True] * 3)
        check('never re-inits an existing batch state; completes the missing one',
              [c.split()[1] for c in calls(root) if c.startswith('init')], [f'{L}-b1', f'{L}-b2', f'{L}-b2'])
        code, out = call(rp, 'status')
        check('status works after the resume', (code, out.startswith(f'ROUND {L}')), (0, True))


def test_prepare_skips_what_exists():
    with repo() as (root, rp):
        init(rp, 'b1,b2')
        day = time.strftime('%Y-%m-%d', time.gmtime())
        lines = []
        for b in ('b1', 'b2'):
            open(os.path.join(root, RUNS, f'{D}-{L}-{b}-cohort.txt'), 'w').write(f'rec-{b}\t{b}-x.com\t{b}-x.com\n')
            json.dump({}, open(os.path.join(root, 'tools/finder/runs', f'{day}-{L}-{b}-find-{b}-x-com.json'), 'w'))
            lines.append(f'{L}-{b} {b}-x.com')
        json.dump({}, open(os.path.join(root, 'tools/ingest/runs', f'{day}-{L}-bank.json'), 'w'))
        # no find.txt: a pick that died after the cohorts; prepare rebuilds it
        code, out = call(rp, 'next', '--max-seconds', '6', '--settle', '0.2')
        pf = json.load(open(os.path.join(root, RUNS, f'{D}-{L}-round-prepare.json')))
        check('prepare done', pf['status'], 'done')
        check('no pick, find or bank ran', [x for x in calls(root) if x.split()[0] in ('pick', 'find.sh', 'finder', 'bank')], [])
        check('check and sweep ran once', [x.split()[0] for x in calls(root) if x.split()[0] in ('check', 'sweep')],
              ['check', 'sweep'])
        check('find list rebuilt from the cohorts', open(os.path.join(root, RUNS, f'{D}-{L}-find.txt')).read().split('\n')[:2],
              lines)
        check('todo is empty', open(os.path.join(root, RUNS, f'{D}-{L}-find-todo.txt')).read(), '')
        check('steps recorded as skipped', (pf['steps']['pick'].get('skipped') is not None,
                                            pf['steps']['bank'].get('skipped') is not None), (True, True))
        check('cohorts still pushed', any(x['title'].endswith('accounts picked') for x in commits(root)), True)
        # a second prepare (retry or new VM) skips every step, check included (same host)
        before = len(calls(root))
        rs = rstate(root)
        pf['status'] = 'retry'
        json.dump(pf, open(os.path.join(root, RUNS, f'{D}-{L}-round-prepare.json'), 'w'))
        with contextlib.redirect_stdout(io.StringIO()):
            rp.cmd_prepare_bg(type('A', (), {'state': f'{RUNS}/{D}-{L}-round-state.json'}))
        check('a rerun on the same host runs nothing', [x for x in calls(root)[before:] if not x.startswith('commit ')],
              [])
        check('rerun done', json.load(open(os.path.join(root, RUNS, f'{D}-{L}-round-prepare.json')))['status'], 'done')
        del rs


def test_pick_gets_today_and_accounts_check_pulls_first():
    """ORC-CUR, F1.8b: step_pick passes --today (PLN-3's real-day ranking)
    and --accounts when the round asked for one; step_check's own return
    records a pull attempt (it pulls before anything is paid, same as
    step_pick already did)."""
    with repo() as (root, rp):
        init(rp, 'b1,b2', '--accounts', '10')
        day = time.strftime('%Y-%m-%d', time.gmtime())
        for b in ('b1', 'b2'):
            json.dump({}, open(os.path.join(root, 'tools/finder/runs', f'{day}-{L}-{b}-find-{b}-acc0-com.json'), 'w'))
            json.dump({}, open(os.path.join(root, 'tools/finder/runs', f'{day}-{L}-{b}-find-{b}-acc1-com.json'), 'w'))
            json.dump({}, open(os.path.join(root, 'tools/finder/runs', f'{day}-{L}-{b}-find-{b}-acc2-com.json'), 'w'))
        call(rp, 'next', '--max-seconds', '6', '--settle', '0.2')
        log_text = open(os.path.join(root, RUNS, f'{D}-{L}-round.log')).read()
        pick_line = next(x for x in log_text.splitlines() if x.startswith('$') and 'pick.py' in x)
        check('pick.py got --today', f'--today {T}' in pick_line, True)
        check('pick.py got --accounts 10', '--accounts 10' in pick_line, True)
        pf = json.load(open(os.path.join(root, RUNS, f'{D}-{L}-round-prepare.json')))
        # step_check runs in a real subprocess (_prepare), so a monkeypatched
        # git_pull in this process can't be observed there (M6: step_check
        # never calling git_pull must still fail this test). This fixture's
        # root has no .git, so a real call to batch.merge_upstream's own
        # git_pull deterministically returns exactly this string; a mutant
        # that drops the call would need to hardcode this same value to
        # survive, which 'pull' in d (the old, trivially-true check) let
        # through.
        check("check's own step carries git_pull's real result, not just the key",
              pf['steps']['check'].get('pull'), 'no git checkout here')


def test_hiring_step_runs_only_when_h2_is_live():
    """ORC-CUR: step_hiring is skipped ($0) with no Live hiring hook, runs
    once per round and commits right after (like pick/find/bank) when one
    is Live, is skipped again on a resume (the facts file is its own
    lock), and a vendor failure is a red flag on the result, never a
    PrepError."""
    with repo({'live_hooks': [{'id': 'H1', 'signal': 'listing'}]}) as (root, rp):
        init(rp, 'b1,b2')
        day = time.strftime('%Y-%m-%d', time.gmtime())
        for b in ('b1', 'b2'):
            json.dump({}, open(os.path.join(root, 'tools/finder/runs', f'{day}-{L}-{b}-find-{b}-acc0-com.json'), 'w'))
            json.dump({}, open(os.path.join(root, 'tools/finder/runs', f'{day}-{L}-{b}-find-{b}-acc1-com.json'), 'w'))
            json.dump({}, open(os.path.join(root, 'tools/finder/runs', f'{day}-{L}-{b}-find-{b}-acc2-com.json'), 'w'))
        call(rp, 'next', '--max-seconds', '6', '--settle', '0.2')
        pf = json.load(open(os.path.join(root, RUNS, f'{D}-{L}-round-prepare.json')))
        check('H1 (listing) is not H2: hiring skipped', pf['steps']['hiring'].get('skipped') is not None, True)
        check('hiring.py never ran', [x for x in calls(root) if x.startswith('hiring')], [])
    with repo({'live_hooks': [{'id': 'H2', 'signal': 'hiring'}]}) as (root, rp):
        init(rp, 'b1,b2')
        day = time.strftime('%Y-%m-%d', time.gmtime())
        for b in ('b1', 'b2'):
            json.dump({}, open(os.path.join(root, 'tools/finder/runs', f'{day}-{L}-{b}-find-{b}-acc0-com.json'), 'w'))
            json.dump({}, open(os.path.join(root, 'tools/finder/runs', f'{day}-{L}-{b}-find-{b}-acc1-com.json'), 'w'))
            json.dump({}, open(os.path.join(root, 'tools/finder/runs', f'{day}-{L}-{b}-find-{b}-acc2-com.json'), 'w'))
        call(rp, 'next', '--max-seconds', '6', '--settle', '0.2')
        pf = json.load(open(os.path.join(root, RUNS, f'{D}-{L}-round-prepare.json')))
        check('H2 (hiring) is Live: hiring ran', pf['steps']['hiring'].get('skipped'), None)
        check('hiring ran once, cohort per batch, capped and labelled',
              [x for x in calls(root) if x.startswith('hiring')],
              [f'hiring --cohort {RUNS}/{D}-{L}-b1-cohort.txt --cohort {RUNS}/{D}-{L}-b2-cohort.txt '
               f'--label {L}-hiring --cap-usd 0.1 --apply'])
        check('hiring facts file written', os.path.exists(os.path.join(root, 'tools/research/runs',
                                                                        f'{day}-{L}-hiring-facts.json')), True)
        check('committed right after, like pick/find/bank',
              'hiring done' in open(os.path.join(root, RUNS, f'{D}-{L}-round.log')).read(), True)
        # a resume: the facts file is its own lock, hiring.py never runs again
        before = len(calls(root))
        pf['status'] = 'retry'
        json.dump(pf, open(os.path.join(root, RUNS, f'{D}-{L}-round-prepare.json'), 'w'))
        with contextlib.redirect_stdout(io.StringIO()):
            rp.cmd_prepare_bg(type('A', (), {'state': f'{RUNS}/{D}-{L}-round-state.json'}))
        check('no second hiring run', [x for x in calls(root)[before:] if x.startswith('hiring')], [])


def test_hiring_vendor_failure_is_a_red_flag_never_a_prep_error():
    with repo({'live_hooks': [{'id': 'H2', 'signal': 'hiring'}], 'hiring_vendor_failed': True}) as (root, rp):
        init(rp, 'b1')
        day = time.strftime('%Y-%m-%d', time.gmtime())
        json.dump({}, open(os.path.join(root, 'tools/finder/runs', f'{day}-{L}-b1-find-b1-acc0-com.json'), 'w'))
        json.dump({}, open(os.path.join(root, 'tools/finder/runs', f'{day}-{L}-b1-find-b1-acc1-com.json'), 'w'))
        json.dump({}, open(os.path.join(root, 'tools/finder/runs', f'{day}-{L}-b1-find-b1-acc2-com.json'), 'w'))
        code, out = call(rp, 'next', '--max-seconds', '6', '--settle', '0.2')
        pf = json.load(open(os.path.join(root, RUNS, f'{D}-{L}-round-prepare.json')))
        check('prepare still finishes (not failed)', pf['status'], 'done')
        check('the vendor failure is on the step as a red flag',
              any('VENDOR FAILED' in f for f in pf['steps']['hiring'].get('red_flags') or []), True)


def test_dispatch_pulls_then_reexecs_before_loading_round_dispatch():
    """F1.8b: a stale VM's cmd_dispatch must see a just-merged archive
    refusal, so it pulls and replaces itself with a fresh process before
    round_dispatch.py is ever loaded — never dispatching in the same
    process that was already running when the merge landed."""
    with repo() as (root, rp):
        init(rp, 'b1,b2')
        FakeDispatch.calls = []
        before_commits = len(commits(root))
        reexeced = []
        rp.reexec_self = lambda argv: reexeced.append(argv)
        pulled = []
        rp.git_pull = lambda: (pulled.append(1), 'pulled')[1]
        os.environ.pop('ROUND_DISPATCH_REEXECED', None)
        try:
            line = f'Luka approved round {L}, batches b1: "go"'
            code, out = call(rp, 'dispatch', '--approval', line, '--batches', 'b1')
            check('pulled before anything else', pulled, [1])
            check('reexec_self got this exact dispatch call back', reexeced,
                  [['dispatch', '--batches', 'b1', '--approval', line]])
            check('round_dispatch never loaded (the fake exec never returns there)', FakeDispatch.calls, [])
            check('nothing committed in this process either', len(commits(root)), before_commits)
            check('cmd_dispatch returns 1 here only because our fake reexec_self returned '
                  '(prod os.execv never does)', code, 1)
        finally:
            os.environ['ROUND_DISPATCH_REEXECED'] = '1'
        # the "child" process (env var now set, same as every other test's default): runs for real
        FakeDispatch.calls = []
        code, out = call(rp, 'dispatch', '--approval', line, '--batches', 'b1')
        check('the re-exec\'d process dispatches normally', (code, FakeDispatch.calls),
              (0, [('dispatch', ['b1'], False, line, False)]))


def test_source_failed_counts_as_a_failed_search():
    with repo({}) as (root, rp):
        d = os.path.join(root, 'tools/finder/runs')
        os.makedirs(d, exist_ok=True)
        stop = {'reason': 'result:source_failed', 'detail': 'apify: 402 limit reached'}
        json.dump({'stages': [{'name': 'result', 'stopped': [stop]}]},
                  open(os.path.join(d, f'2026-10-15-{L}-b1-find-acc1-com.json'), 'w'))
        json.dump({'stages': [{'name': 'label', 'stopped': [{'reason': 'label:not_target'}]}]},
                  open(os.path.join(d, f'2026-10-15-{L}-b1-find-acc2-com.json'), 'w'))
        check('a source_failed report is named with its reason', rp.source_failed(f'{L}-b1', 'acc1.com'),
              'apify: 402 limit reached')
        check('a normal report is not', rp.source_failed(f'{L}-b1', 'acc2.com'), None)
        check('no report: None (the no-report count covers it)', rp.source_failed(f'{L}-b1', 'acc9.com'), None)


def test_find_retry_and_prepare_failure():
    sc = {'find_fail': ['b1-acc1.com'], 'find_partial': ['b2-acc0.com']}
    with repo(sc) as (root, rp):
        init(rp, 'b1,b2')
        code, out = call(rp, 'next', '--max-seconds', '8', '--settle', '0.2')
        pf = json.load(open(os.path.join(root, RUNS, f'{D}-{L}-round-prepare.json')))
        check('prepare done after the retries', pf['status'], 'done')
        f = pf['steps']['find']
        check('every account searched by find.sh first', (f['accounts'], f['searched']), (6, 6))
        check('retried: base label, and -r2 where a partial run blocks the label',
              sorted(r['label'] for r in f['retried']),
              sorted([f'{L}-b1-find-b1-acc1-com', f'{L}-b2-find-b2-acc0-com-r2']))
        check('nothing left failed', f['failed'], [])
    sc = {'find_fail': [f'b{i}-acc{j}.com' for i in (1, 2) for j in range(3)], 'finder_exit': 1}
    with repo(sc) as (root, rp):
        init(rp, 'b1,b2')
        code, out = call(rp, 'next', '--max-seconds', '8', '--settle', '0.2')
        check('too many accounts without a report fails prepare', (code, out.strip().splitlines()[-1]),
              (1, 'NEXT: stop and report this error'))
        check('the error is printed', 'failed the people search after a retry' in out, True)
        check('bank never ran', [x for x in calls(root) if x.startswith('bank')], [])
        code, out = call(rp, 'next', '--max-seconds', '2', '--settle', '0.2')
        check('a failed prepare stays failed until retry', code, 1)
        set_scenario(root, {})
        code, out = call(rp, 'retry', 'prepare')
        check('retry prepare', code, 0)
        code, out = call(rp, 'next', '--max-seconds', '8', '--settle', '0.2')
        pf = json.load(open(os.path.join(root, RUNS, f'{D}-{L}-round-prepare.json')))
        check('prepare done after retry', (code, pf['status']), (0, 'done'))
        check('pick not repeated on the retry', [x for x in calls(root) if x == 'pick'], ['pick'])
    with repo({'check_exit': 1}) as (root, rp):
        init(rp, 'b1')
        code, out = call(rp, 'next', '--max-seconds', '5', '--settle', '0.2')
        check('a failed check stops before any spend', (code, [x for x in calls(root) if x in ('sweep', 'pick')]), (1, []))
        check('check failure named', 'batch.py check is not OK' in out, True)


def test_label_reuse_refused():
    cases = ((f'tools/finder/runs/2026-10-13-{L}-precheck.json', 'a pre-check of this label'),
             (f'{RUNS}/{D}-{L}-b9-cohort.txt', 'a non-round batch cohort'),
             (f'tools/ingest/runs/2026-10-13-{L}-bank.json', 'a bank of this label'),
             (f'tools/finder/runs/2026-10-13-x-{L}-b1-find-x-com.json', 'a label it is the tail of'),
             (f'{RUNS}/2026-10-01-{L}-round-state.json', 'another round of this label'))
    for rel, why in cases:
        with repo() as (root, rp):
            open(os.path.join(root, rel), 'w').write('{}')
            code, out = init(rp, 'b1')
            check(f'refused: {why}', (code, 'already used' in out), (1, True))
            check(f'nothing written: {why}', os.path.exists(os.path.join(root, RUNS, f'{D}-{L}-round-state.json')), False)
            code, out = init(rp, 'b1', '--force')
            check(f'--force overrides: {why}', code, 0)
    with repo() as (root, rp):
        open(os.path.join(root, f'tools/finder/runs/2026-10-13-{L}2-precheck.json'), 'w').write('{}')
        check('a longer label sharing the prefix is not a collision', init(rp, 'b1')[0], 0)
        check('bad --linkedin-batch refused', call(rp, 'init', '--label', 'zz', '--batches', 'b1', '--today', T,
                                                  '--linkedin-batch', 'b7')[0], 2)
    with repo() as (root, rp):
        # batch_log.py builds Batches tab rows for loop-* and cursor-* labels only
        code, out = call(rp, 'init', '--label', 'oct15a', '--batches', 'b1', '--today', T, '--plan-date', D)
        check('a label without cursor- is refused', (code, '--label must start with cursor-' in out), (2, True))
        check('nothing written for it', os.path.exists(os.path.join(root, RUNS, f'{D}-oct15a-round-state.json')), False)
        check('--force does not override the prefix',
              call(rp, 'init', '--label', 'oct15a', '--batches', 'b1', '--today', T, '--force')[0], 2)


def test_second_next_waits_for_the_first():
    import fcntl
    with repo() as (root, rp):
        init(rp, 'b1')
        with open(os.path.join(root, '.cursor-round', 'round.lock'), 'a+') as held:
            fcntl.flock(held, fcntl.LOCK_EX)      # a first next still running (Cursor stopped waiting on it)
            t0 = time.time()
            code, out = call(rp, 'next', '--max-seconds', '1.5', '--settle', '0')
            fcntl.flock(held, fcntl.LOCK_UN)
        check('a second next waits, then says call again', (code, out.strip().splitlines()[-1]), (3, 'NEXT: call next again'))
        check('it said why', 'another round.py command is running' in out, True)
        check('the wait counts against --max-seconds', time.time() - t0 < 4, True)
        check('it launched nothing', [x for x in calls(root) if x.startswith(('check', 'run'))], [])


def test_live_stage_never_launched_twice():
    """The round's run record is stale (killed between launch and save, or
    reverted): the batch's own record of a live stage process on this host
    still reads as running, so no second paid stage is launched."""
    with repo() as (root, rp):
        init(rp, 'b1')
        live = __import__('subprocess').Popen([sys.executable, '-c', 'import time; time.sleep(30)',
                                               os.path.join(root, 'fake_batch.py'), 'run', 'contact'])
        try:
            p = os.path.join(root, RUNS, f'{D}-{L}-b1-cursor-state.json')
            bs = json.load(open(p))
            bs.update(next='contact', current='contact')
            bs['stages'] = {'prepare': {'status': 'done'}, 'contact': {'status': 'running', 'pid': live.pid,
                                                                       'host': rp.host_id()}}
            json.dump(bs, open(p, 'w'))
            rs = rstate(root)
            for rec in ({'stage': None, 'pid': None}, {'stage': 'prepare', 'pid': 1}):
                rs['runs']['b1'].update(rec)
                v = rp.batch_view(rs, 'b1', rp.host_id())
                check(f"run record {rec['stage']}: a live stage reads as running", (v['action'], v.get('stage')),
                      ('running', 'contact'))
            bs['stages']['contact']['host'] = 'other-vm:boot'
            json.dump(bs, open(p, 'w'))
            check('another host\'s pid is not trusted', rp.batch_view(rs, 'b1', rp.host_id())['action'] != 'running', True)
        finally:
            live.kill()
            live.wait()


def test_quick_recall_does_not_burn_issues():
    """next called again before any subagent wrote a response re-prints the
    jobs without counting; a response written since, or the grace window
    passing, counts."""
    with repo({'b1': {'tasks': {'listings': 1}}}) as (root, rp):
        init(rp, 'b1')
        p = f'tools/research/runs/{T}-{L}-b1-listings/prompts/listings-01.md'
        for i in range(4):
            code, out = call(rp, 'next', '--max-seconds', '8', '--settle', '0.2')
            check(f'call {i + 1}: jobs printed', (code, p in out), (0, True))
        rs = rstate(root)
        check('four quick calls count as one issue, nothing given up', (rs['prompt_attempts'].get(p), rs['gave_up']),
              (1, []))
        resp = os.path.join(root, p.replace('/prompts/', '/responses/')[:-3] + '.json')
        open(resp, 'w').write('{}')                    # a real attempt that came back invalid
        call(rp, 'next', '--max-seconds', '4', '--settle', '0.2')
        check('a response written since counts', rstate(root)['prompt_attempts'].get(p), 2)
        rs = rstate(root)
        rs['prompt_issued'][p] -= rp.ISSUE_GRACE_S + 1
        os.remove(resp)
        json.dump(rs, open(os.path.join(root, RUNS, f'{D}-{L}-round-state.json'), 'w'))
        call(rp, 'next', '--max-seconds', '4', '--settle', '0.2')
        check('past the grace window it counts', rstate(root)['prompt_attempts'].get(p), 3)


def test_takeover_guard():
    with repo() as (root, rp):
        init(rp, 'b1,b2')
        sp = os.path.join(root, RUNS, f'{D}-{L}-round-state.json')
        rs = rstate(root)
        rs.update(updated_by='other-vm:boot', updated=now())
        json.dump(rs, open(sp, 'w'))
        code, out = init(rp, 'b1,b2')
        check('another VM active just now: init refuses', (code, out.strip().splitlines()[-1]),
              (1, 'NEXT: stop and report this error (another VM may still be running this round)'))
        check('it says how to take over', '--takeover' in out, True)
        code, out = init(rp, 'b1,b2', '--takeover')
        check('--takeover resumes', (code, f'resumed round {L} (takeover)' in out), (0, True))
        rs = rstate(root)
        rs.update(updated_by='other-vm:boot', updated='2026-01-01T00:00:00Z')
        json.dump(rs, open(sp, 'w'))
        check('quiet for long: a plain resume', init(rp, 'b1,b2')[0], 0)
        bp = os.path.join(root, RUNS, f'{D}-{L}-b2-cursor-state.json')
        bs = json.load(open(bp))
        bs.update(current='contact', updated=now())
        bs['stages']['contact'] = {'status': 'running', 'pid': 1, 'host': 'other-vm:boot'}
        json.dump(bs, open(bp, 'w'))
        code, out = init(rp, 'b1,b2')
        check('a batch stage running on another VM just now: refused', (code, 'b2 contact running' in out), (1, True))


def test_batches_tab_synced():
    """The round keeps the Batches tab current itself, always with
    --min-interval-s 120 and always after a commit of what it shows: prepare
    syncs after pick, find and bank; next syncs on any batch stage change
    (starts too); the report draft is committed, then synced. A sync that
    fails changes nothing in the round."""
    throttled = 'batch_log sync --apply --quiet --min-interval-s 120'
    with repo({'batch_log_exit': 1}) as (root, rp):
        init(rp, 'b1,b2')
        outs = drive(rp, root)
        check('round still reaches the report with a failing sync', outs[-1][0], 4)
        time.sleep(0.5)                      # the background syncs are detached
        c = calls(root)
        syncs = [x for x in c if x.startswith('batch_log ')]
        check('every sync is the throttled one', set(syncs), {throttled})
        prep = tuple(f'commit {L} (cursor round): {x}' for x in ('accounts picked', 'pick done', 'find done',
                                                                  'bank done'))
        seq = [x if x.startswith('commit ') else x.split()[0] for x in c
               if x in prep or x.split()[0] in ('pick', 'find.sh', 'bank', 'batch_log')]
        check('prepare: pick, find and bank each committed, then synced', seq[:10],
              ['pick', f'commit {L} (cursor round): accounts picked', f'commit {L} (cursor round): pick done',
               'batch_log', 'find.sh', f'commit {L} (cursor round): find done', 'batch_log',
               'bank', f'commit {L} (cursor round): bank done', 'batch_log'])
        check('stage changes synced too (after the 3 prepare syncs)', len(syncs) > 5, True)
        rs = rstate(root)
        check('progress recorded in the round state', (rs['batch_log']['stages_done'], rs['batch_log']['changes'] > 2),
              (10, True))
        drafted = next(i for i, x in enumerate(c) if x.startswith(f'commit {L} (cursor round): report drafted'))
        check('the report draft is committed, then synced', any(x == throttled for x in c[drafted + 1:]), True)
    with repo() as (root, rp):
        os.remove(os.path.join(root, 'context/process/workflows/batch/batch_log.py'))
        init(rp, 'b1')
        outs = drive(rp, root)
        check('no batch_log.py: the round runs anyway', outs[-1][0], 4)
        has_line = 'batch_log.py not found' in open(os.path.join(root, RUNS, f'{D}-{L}-round.log')).read()
        check('and says so in the round log', has_line, True)


def test_progress_sig_counts_starts():
    """next's safety-net sync fires on every batch stage change it sees, a
    start included (it used to wait for a stage to finish), and on a new email
    round; never while prepare runs, never twice for the same picture."""
    with repo() as (root, rp):
        init(rp, 'b1')
        rs = rstate(root)
        seen = []
        rp.log_sync = lambda rs_, background=False, min_s=rp.LOG_SYNC_MIN_S: seen.append((background, min_s))
        st = {'current': None, 'next': 'prepare', 'stages': {}, 'contact': {'by_round': []}}
        view = lambda: [{'b': 'b1', 'state': json.loads(json.dumps(st)), 'action': 'running'}]
        rp.log_progress(rs, {'action': 'running'}, view())
        check('nothing while prepare runs', seen, [])
        rp.log_progress(rs, {'action': 'done'}, view())
        check('the first picture after prepare', len(seen), 1)
        rp.log_progress(rs, {'action': 'done'}, view())
        check('the same picture: no sync', len(seen), 1)
        st.update(current='prepare', stages={'prepare': {'status': 'running', 'started': 't1'}})
        rp.log_progress(rs, {'action': 'done'}, view())
        check('a stage start syncs', len(seen), 2)
        st['stages']['prepare'].update(status='done', ended='t2')
        st.update(next='contact')
        rp.log_progress(rs, {'action': 'done'}, view())
        st.update(current='contact')
        st['stages']['contact'] = {'status': 'running', 'started': 't3'}
        rp.log_progress(rs, {'action': 'done'}, view())
        st['contact']['round_started'] = 2
        rp.log_progress(rs, {'action': 'done'}, view())
        st['stages']['contact'].update(status='running', started='t4')      # relaunched after a lost process
        rp.log_progress(rs, {'action': 'done'}, view())
        check('a stage end, a start, an email round and a relaunch each sync', len(seen), 6)
        check('in the background, throttled 120 s', set(seen), {(True, 120)})
        check('saved in the round state', rstate(root)['batch_log']['changes'], 6)


def test_progress_skips_batches_that_sync_themselves():
    """A change made only by batches whose stage process is alive on this
    host is left to that batch.py process (it commits and syncs itself): no
    safety-net sync, the picture still recorded. Any other changed batch (a
    dead process, another VM's) still syncs."""
    with repo() as (root, rp):
        init(rp, 'b1,b2')
        rs = rstate(root)
        seen = []
        rp.log_sync = lambda rs_, background=False, min_s=rp.LOG_SYNC_MIN_S: seen.append((background, min_s))
        me = rp.host_id()
        proc = subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(30)',
                                 os.path.basename(rp.BATCH_PY)])
        try:
            st = {b: {'current': None, 'next': 'prepare', 'stages': {}, 'contact': {'by_round': []}}
                  for b in ('b1', 'b2')}
            view = lambda: [{'b': b, 'state': json.loads(json.dumps(st[b])), 'action': 'running'}
                            for b in ('b1', 'b2')]
            rp.log_progress(rs, {'action': 'done'}, view())
            check('the first picture syncs', len(seen), 1)
            st['b1'].update(current='contact')
            st['b1']['stages']['contact'] = {'status': 'running', 'started': 't1', 'pid': proc.pid, 'host': me}
            rp.log_progress(rs, {'action': 'done'}, view())
            st['b1']['contact']['round_started'] = 2
            rp.log_progress(rs, {'action': 'done'}, view())
            check('live batch.py here: its start and email round left to it', len(seen), 1)
            check('the pictures still recorded', rstate(root)['batch_log']['changes'], 3)
            st['b2'].update(current='contact')
            st['b2']['stages']['contact'] = {'status': 'running', 'started': 't2', 'pid': 1, 'host': me}
            st['b1']['contact']['round_started'] = 3
            rp.log_progress(rs, {'action': 'done'}, view())
            check('with a dead batch changed too: synced', len(seen), 2)
            st['b2']['stages']['contact'].update(pid=proc.pid, host='other-vm:boot', started='t3')
            rp.log_progress(rs, {'action': 'done'}, view())
            check('a live pid recorded by another host is not ours: synced', len(seen), 3)
            proc.kill()
            proc.wait()
            rp.log_progress(rs, {'action': 'done'}, view())
            check('the process gone, same picture: nothing', len(seen), 3)
            st['b1']['stages']['contact'].update(status='done', ended='t4')
            rp.log_progress(rs, {'action': 'done'}, view())
            check('a change after the process is gone: the safety net syncs', len(seen), 4)
            check('all in the background, throttled', set(seen), {(True, 120)})
        finally:
            if proc.poll() is None:
                proc.kill()
                proc.wait()


def test_round_sync_points_commit_first():
    """Every round-state change the Batches tab reads (a batch marked failed,
    the report drafted and written, a retry, the writeback, a failed prepare)
    is committed first, then synced."""
    with repo({'b2': {'contact': {'fail': 3}}}) as (root, rp):
        ev, where = [], {'lp': False}
        real_commit, real_lp = rp.commit, rp.log_progress
        rp.commit = lambda rs, msg, files=None: ev.append(('commit', msg)) or real_commit(rs, msg, files)

        def lp(rs, pv, views):
            where['lp'] = True
            try:
                real_lp(rs, pv, views)
            finally:
                where['lp'] = False
        rp.log_progress = lp
        rp.log_sync = lambda rs, background=False, min_s=rp.LOG_SYNC_MIN_S: ev.append(
            ('sync', 'safety net' if where['lp'] else 'point', min_s))
        init(rp, 'b1,b2')
        drive(rp, root)
        call(rp, 'report', '--written')
        call(rp, 'retry', 'b2')
        call(rp, 'writeback')
        points = [i for i, e in enumerate(ev) if e[:2] == ('sync', 'point')]
        check('every sync point straight after a commit', all(i > 0 and ev[i - 1][0] == 'commit' for i in points),
              True)
        msgs = [ev[i - 1][1] for i in points]
        check('the failed batch, the report draft, the report, the retry and the writeback',
              ([m for m in msgs if m == 'b2 FAILED'], any(m.startswith('report drafted') for m in msgs),
               msgs[-3:]), (['b2 FAILED'], True, ['round report', 'retry b2', 'writeback dry run']))
        check('the failed batch syncs at once (min 0), every other point throttled 120 s',
              sorted({(ev[i - 1][1] == 'b2 FAILED', ev[i][2]) for i in points}), [(False, 120), (True, 0)])
    with repo({'check_exit': 1}) as (root, rp):
        ev = []
        real_commit = rp.commit
        rp.commit = lambda rs, msg, files=None: ev.append(('commit', msg)) or real_commit(rs, msg, files)
        rp.log_sync = lambda rs, background=False, min_s=rp.LOG_SYNC_MIN_S: ev.append(('sync', background, min_s))
        init(rp, 'b1')
        code, out = call(rp, 'next', '--max-seconds', '5', '--settle', '0.2')
        check('a failed prepare: committed, then synced at once (min 0)', (code, ev[-2:]),
              (1, [('commit', 'prepare FAILED'), ('sync', True, 0)]))
    with repo({'check_exit': 1}) as (root, rp):
        init(rp, 'b1')
        call(rp, 'next', '--max-seconds', '5', '--settle', '0.2')
        time.sleep(0.5)                      # the background sync is detached
        check('the real call: the unthrottled sync', [x for x in calls(root) if x.startswith('batch_log ')][-1:],
              ['batch_log sync --apply --quiet --min-interval-s 0'])


def test_contract_note():
    """Not a failure: say which contract functions the real batch.py lacks
    today (another builder adds them in parallel)."""
    spec = importlib.util.spec_from_file_location('real_batch', os.path.join(HERE, 'batch.py'))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    missing = [n for n in ('env', 'batch_files', 'commit_and_push', 'git_lock', 'plan_lock') if not hasattr(mod, n)]
    if missing:
        print(f'note: the real batch.py does not have {", ".join(missing)} yet (faked here)')


TESTS = (test_group_jobs, test_paths_and_responses, test_full_round, test_settle_merges_close_finishers,
         test_wave_holders, test_lookups_never_hold_a_wave, test_reissue_then_give_up, test_lost_process_relaunched, test_failed_stage_retry_once_then_failed,
         test_init_resume_regenerates_pointers, test_prepare_skips_what_exists,
         test_pick_gets_today_and_accounts_check_pulls_first, test_hiring_step_runs_only_when_h2_is_live,
         test_hiring_vendor_failure_is_a_red_flag_never_a_prep_error,
         test_dispatch_pulls_then_reexecs_before_loading_round_dispatch, test_source_failed_counts_as_a_failed_search,
         test_find_retry_and_prepare_failure,
         test_label_reuse_refused, test_second_next_waits_for_the_first, test_live_stage_never_launched_twice,
         test_quick_recall_does_not_burn_issues, test_takeover_guard, test_batches_tab_synced,
         test_progress_sig_counts_starts, test_progress_skips_batches_that_sync_themselves,
         test_round_sync_points_commit_first, test_contract_note)


def main() -> int:
    saved = {k: os.environ.get(k) for k in ('ROUND_ROOT', 'ROUND_BATCH_PY', 'GIT_LOCK_PATH', 'PLAN_LOCK_PATH',
                                            'ROUND_POINTER')}
    try:
        for t in TESTS:
            t0 = time.time()
            n = len(FAILURES)
            try:
                t()
            except Exception as e:  # noqa: BLE001
                import traceback
                FAILURES.append(f'{t.__name__} raised {type(e).__name__}: {e}\n{traceback.format_exc()}')
            print(f"{'ok  ' if len(FAILURES) == n else 'FAIL'} {t.__name__} ({time.time() - t0:.1f}s)")
    finally:
        for k, v in saved.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v
    if FAILURES:
        print(f'{len(FAILURES)} FAILED')
        for f in FAILURES:
            print('  -', f)
        return 1
    print(f'all {len(TESTS)} round tests passed')
    return 0


if __name__ == '__main__':
    sys.exit(main())
