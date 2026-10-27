"""Offline tests for the Batches tab hooks of the Claude Code batch steps:
the approved / LinkedIn-queued markers and where each step syncs the tab
(approve_drafts.py, linkedin_approve_queue.py, bank.py, find.sh, dispatch.sh),
plus v5's contact-stop result and its resume (batch-to-review-v5.js under node,
with fake agents).
Attio, the queue, the finder, dispatch and batch_log.py are fakes; the shell
scripts run in a throwaway git repo. Nothing real is read or written.

    PYTHONPATH=. python3 context/process/workflows/batch/test_batch_hooks.py
"""
from __future__ import annotations

import copy
import csv
import importlib.util
import io
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from contextlib import redirect_stdout
from datetime import date
from types import SimpleNamespace

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.abspath(os.path.join(HERE, '..', '..', '..', '..')))
from tools.ingest.attio import Attio  # noqa: E402

FAILURES: list[str] = []
TODAY = date.today().isoformat()
SYNC_ARGS = ['sync', '--apply', '--quiet', '--min-interval-s', '120']
# round_dispatch.py (Cursor) reads approve_drafts.py's per-batch line with this
APPROVED_LINE = r'^{b} (approved now|would approve) (\d+) \| read-back (\{{.*\}})\s*$'


def check(label, got, want):
    ok = got == want
    print(f"  {'PASS' if ok else 'FAIL'}  {label}" + ('' if ok else f'\n        got  {got!r}\n        want {want!r}'))
    if not ok:
        FAILURES.append(label)


def load(name):
    spec = importlib.util.spec_from_file_location(name, os.path.join(HERE, f'{name}.py'))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


class Root:
    """A temp repo root as cwd (the steps use paths relative to it)."""

    def __enter__(self):
        self.old, self.dir = os.getcwd(), tempfile.mkdtemp(prefix='batch-hooks-test-')
        for d in ('tools/planner/runs', 'tools/finder/runs', 'tools/research/runs'):
            os.makedirs(os.path.join(self.dir, d))
        os.chdir(self.dir)
        return self.dir

    def __exit__(self, *exc):
        os.chdir(self.old)
        shutil.rmtree(self.dir, ignore_errors=True)


def wj(path, doc):
    os.makedirs(os.path.dirname(path) or '.', exist_ok=True)
    with open(path, 'w') as f:
        json.dump(doc, f)


def fake_attio(store):
    class FakeAttio:
        value = staticmethod(Attio.value)

        def __init__(self, dry_run=True):
            self.dry_run = dry_run

        def by_ids(self, obj, ids):
            return {i: copy.deepcopy(store[i]) for i in ids if i in store}

        def merge(self, obj, rid, values):
            if not self.dry_run:
                for k, v in values.items():
                    store[rid]['values'][k] = [{'option': {'title': v}}]
    return FakeAttio


def person(review_email=None, hook_status=None, first='Ann', last='Lee', hook=None):
    v = {'name': [{'first_name': first, 'last_name': last}]}
    if review_email:
        v['review_email'] = [{'value': review_email}]
    if hook_status:
        v['hook_status'] = [{'option': {'title': hook_status}}]
    if hook:
        v['outreach_hook'] = [{'value': hook}]
    return {'values': v}


def markers(kind):
    d = 'tools/ingest/runs'
    return sorted(f for f in os.listdir(d) if f.endswith(f'-{kind}.json')) if os.path.isdir(d) else []


# ------------------------------------------------------------------ approve_drafts.py

def test_approve_marker_and_sync():
    ad = load('approve_drafts')
    store = {'e1': person('a@x.com', 'draft'), 'e2': person('b@x.com', 'approved'),
             'e3': person(None, 'draft'), 'e4': person('d@x.com', 'rejected'), 'e5': person('e@x.com', 'rejected')}
    syncs: list = []
    ad.Attio = fake_attio(store)
    ad.log_sync = lambda: syncs.append(markers('approved'))
    with Root():
        wj('tools/planner/runs/2026-10-06-ht-b1-final-plan.json',
           {'picks': [{'record_id': r, 'channel': 'Email'} for r in ('e1', 'e2', 'e3', 'e4')]
            + [{'record_id': 'l1', 'channel': 'LinkedIn'}]})
        wj('tools/planner/runs/2026-10-06-ht-b2-final-plan.json', {'picks': []})
        wj('tools/planner/runs/2026-10-06-ht-b3-final-plan.json', {'picks': [{'record_id': 'e5', 'channel': 'Email'}]})
        buf = io.StringIO()
        with redirect_stdout(buf):
            ad.main(['2026-10-06', 'ht-b1', 'ht-b2', 'ht-b3'])
        check('dry: no marker, no sync', (markers('approved'), syncs), ([], []))
        m = re.search(APPROVED_LINE.format(b='ht-b1'), buf.getvalue(), re.M)
        check('dry: the line round_dispatch.py parses', bool(m) and m.group(1, 2), ('would approve', '1'))
        buf = io.StringIO()
        with redirect_stdout(buf):
            code = ad.main(['2026-10-06', 'ht-b1', 'ht-b2', 'ht-b3', '--apply'])
        check('apply: exit 0', code, 0)
        m = re.search(APPROVED_LINE.format(b='ht-b1'), buf.getvalue(), re.M)
        check('apply: the line round_dispatch.py parses', bool(m) and (m.group(1, 2), m.group(3)),
              (('approved now', '1'), "{'approved': 2, 'rejected': 1}"))
        names = [f'{TODAY}-ht-b1-approved.json']
        check('apply: a marker only for a batch with approved emails, named <today>-<batch>-approved.json '
              '(none for an empty batch or one with every draft held)', markers('approved'), names)
        doc = json.load(open(f'tools/ingest/runs/{names[0]}'))
        check('marker keys (counts only)', sorted(doc), ['approved', 'at', 'batch', 'of'])
        check('marker: approved = read-back approved, of = rendered review emails',
              (doc['batch'], doc['approved'], doc['of']), ('ht-b1', 2, 3))
        check('marker: at is UTC ISO', doc['at'].endswith('Z') and doc['at'][10] == 'T', True)
        check('apply: synced once, after every marker was written', syncs, [names])


def test_approve_marker_write_fails():
    """The flip already happened: a marker that can't be written prints one
    line, the step still exits 0, prints round_dispatch's line, and syncs."""
    ad = load('approve_drafts')
    store = {'e1': person('a@x.com', 'draft')}
    syncs: list = []
    ad.Attio = fake_attio(store)
    ad.log_sync = lambda: syncs.append('sync')
    with Root():
        wj('tools/planner/runs/2026-10-06-ht-b1-final-plan.json', {'picks': [{'record_id': 'e1', 'channel': 'Email'}]})
        os.makedirs('tools/ingest')
        with open('tools/ingest/runs', 'w') as f:      # a file where the runs dir should be: the write fails
            f.write('')
        buf = io.StringIO()
        with redirect_stdout(buf):
            code = ad.main(['2026-10-06', 'ht-b1', '--apply'])
        out = buf.getvalue()
        check('approve, marker write fails: exit 0', code, 0)
        check('approve, marker write fails: Attio flipped', Attio.value(store['e1'], 'hook_status'), 'approved')
        check('approve, marker write fails: one batch_log line',
              [x.split(' (')[0] for x in out.splitlines() if x.startswith('batch_log:')], ['batch_log: marker not written'])
        check('approve, marker write fails: the line round_dispatch.py parses',
              bool(re.search(APPROVED_LINE.format(b='ht-b1'), out, re.M)), True)
        check('approve, marker write fails: still synced', syncs, ['sync'])


def test_approve_relay_line():
    """--approval: the relay line Cursor's dispatch requires (round_dispatch
    refuse_approval). A clean line naming the round and exactly these batches
    flips them; anything else refuses (exit 1) before Attio is even opened:
    no read, no write, no marker, no sync. Without --approval: unchanged."""
    ad = load('approve_drafts')
    store: dict = {}
    opened: list = []
    syncs: list = []
    base = fake_attio(store)

    class CountingAttio(base):
        def __init__(self, dry_run=True):
            opened.append(dry_run)
            super().__init__(dry_run)
    ad.Attio = CountingAttio
    ad.log_sync = lambda: syncs.append('sync')
    good = 'Luka approved round rx, batches b1,b2: "approved all"'
    refused = (
        ('loose word, not the relay line', ['--approval', 'approved'], 'is not the relay line'),
        ('another round', ['--approval', 'Luka approved round rx2, batches b1,b2: "approved"'], 'names round rx2'),
        ('fewer batches than run', ['--approval', 'Luka approved round rx, batches b1: "approved"'],
         'is not the list Luka approved'),
        ('a hold word', ['--approval', 'Luka approved round rx, batches b1,b2: "approved, but hold b2"'], '"hold"'),
        ('a negation', ['--approval', 'Luka approved round rx, batches b1,b2: "don\'t send b2 yet"'], 'negation'),
        ('--approval with no line', ['--approval'], 'no approval text'),
    )
    with Root():
        for b, rid in (('rx-b1', 'e1'), ('rx-b2', 'e2')):
            store[rid] = person(f'{rid}@x.com', 'draft')
            wj(f'tools/planner/runs/2026-10-06-{b}-final-plan.json', {'picks': [{'record_id': rid, 'channel': 'Email'}]})
        for what, extra, why in refused:
            opened.clear()
            buf = io.StringIO()
            with redirect_stdout(buf):
                code = ad.main(['2026-10-06', 'rx-b1', 'rx-b2', '--apply'] + extra)
            out = buf.getvalue()
            check(f'--approval {what}: refused, exit 1, says why', (code, out.startswith('REFUSED:'), why in out),
                  (1, True, True))
            check(f'--approval {what}: Attio never opened, nothing flipped, no marker, no sync',
                  (opened, [Attio.value(store[r], 'hook_status') for r in ('e1', 'e2')], markers('approved'), syncs),
                  ([], ['draft', 'draft'], [], []))
        buf = io.StringIO()
        with redirect_stdout(buf):
            code = ad.main(['2026-10-06', 'rx-b1', 'ry-b1', '--apply', '--approval', good])
        check('--approval with batches of two rounds: refused before Attio',
              (code, 'not one round' in buf.getvalue(), opened), (1, True, []))
        saved = ad.ROUND_DISPATCH_PY
        ad.ROUND_DISPATCH_PY = '/nonexistent/round_dispatch.py'
        try:
            buf = io.StringIO()
            with redirect_stdout(buf):
                code = ad.main(['2026-10-06', 'rx-b1', 'rx-b2', '--apply', '--approval', good])
            check('--approval, check cannot load: fails closed before Attio',
                  (code, 'could not run' in buf.getvalue(), opened), (1, True, []))
        finally:
            ad.ROUND_DISPATCH_PY = saved
        buf = io.StringIO()
        with redirect_stdout(buf):
            code = ad.main(['2026-10-06', 'rx-b1', 'rx-b2', '--apply', f'--approval={good}'])
        check('--approval=<clean line>: exit 0, both batches flipped',
              (code, [Attio.value(store[r], 'hook_status') for r in ('e1', 'e2')]), (0, ['approved', 'approved']))
        check('--approval=<clean line>: the relay text is not read as a batch',
              [x.split()[0] for x in buf.getvalue().splitlines() if ' | read-back ' in x], ['rx-b1', 'rx-b2'])
        store['e1'] = person('e1@x.com', 'draft')
        buf = io.StringIO()
        with redirect_stdout(buf):
            code = ad.main(['2026-10-06', 'rx-b1', '--apply', '--approval',
                            'Luka approved round rx, batches rx-b1: "go"'])
        check('--approval <clean line> (full batch names): exit 0, flipped and the round_dispatch line printed',
              (code, Attio.value(store['e1'], 'hook_status'),
               bool(re.search(APPROVED_LINE.format(b='rx-b1'), buf.getvalue(), re.M))), (0, 'approved', True))


# ------------------------------------------------------------------ linkedin_approve_queue.py

def test_linkedin_queue_marker_and_sync():
    lq = load('linkedin_approve_queue')
    store = {'l1': person(first='Ann', last='Lee', hook='hi'), 'l2': person(first='P', last='Bramble', hook='hi'),
             'l3': person(first='Bo', last='Ng', hook='hi')}
    syncs: list = []
    lq.Attio = fake_attio(store)
    lq.Queue = lambda w: SimpleNamespace(enqueue=lambda rid: 'queued')
    lq.log_sync = lambda: syncs.append(markers('linkedin-queued'))
    li = lambda r: {'record_id': r, 'channel': 'LinkedIn', 'name': r, 'lane': 'podcast', 'campaign_ids': ['li-luka-x']}
    with Root():
        wj('tools/planner/runs/2026-10-06-ht-b1-final-plan.json',
           {'picks': [li('l1'), li('l2'), li('l3'), {'record_id': 'e1', 'channel': 'Email'}]})
        wj(f'tools/research/runs/{TODAY}-ht-b1-hooks/state.json',
           {'people': {'l1': {'status': 'stamped'}, 'l2': {'status': 'stamped'}, 'l3': {'status': 'written'}}})
        with redirect_stdout(io.StringIO()):
            lq.main(['2026-10-06', 'ht-b1'])
        check('dry: no marker, no sync', (markers('linkedin-queued'), syncs), ([], []))
        buf = io.StringIO()
        with redirect_stdout(buf):
            code = lq.main(['2026-10-06', 'ht-b1', '--apply'])
        check('apply: exit 0', code, 0)
        check('apply: summary line unchanged', 'ht-b1: 1 of 3 LinkedIn picks approved and queued' in buf.getvalue(), True)
        name = f'{TODAY}-ht-b1-linkedin-queued.json'
        check('apply: marker <today>-<batch>-linkedin-queued.json', markers('linkedin-queued'), [name])
        doc = json.load(open(f'tools/ingest/runs/{name}'))
        check('marker keys (counts only)', sorted(doc), ['at', 'batch', 'queued'])
        check('marker: queued = picks approved and queued', (doc['batch'], doc['queued']), ('ht-b1', 1))
        check('apply: synced once, after the marker', syncs, [[name]])


def test_linkedin_marker_write_fails():
    lq = load('linkedin_approve_queue')
    store = {'l1': person(first='Ann', last='Lee', hook='hi')}
    syncs: list = []
    lq.Attio = fake_attio(store)
    lq.Queue = lambda w: SimpleNamespace(enqueue=lambda rid: 'queued')
    lq.log_sync = lambda: syncs.append('sync')
    with Root():
        wj('tools/planner/runs/2026-10-06-ht-b1-final-plan.json',
           {'picks': [{'record_id': 'l1', 'channel': 'LinkedIn', 'name': 'l1', 'lane': 'podcast',
                       'campaign_ids': ['li-luka-x']}]})
        wj(f'tools/research/runs/{TODAY}-ht-b1-hooks/state.json', {'people': {'l1': {'status': 'stamped'}}})
        os.makedirs('tools/ingest')
        with open('tools/ingest/runs', 'w') as f:      # the write fails
            f.write('')
        buf = io.StringIO()
        with redirect_stdout(buf):
            code = lq.main(['2026-10-06', 'ht-b1', '--apply'])
        out = buf.getvalue()
        check('LinkedIn queue, marker write fails: exit 0', code, 0)
        check('LinkedIn queue, marker write fails: summary line unchanged',
              'ht-b1: 1 of 1 LinkedIn picks approved and queued' in out, True)
        check('LinkedIn queue, marker write fails: one batch_log line',
              [x.split(' (')[0] for x in out.splitlines() if x.startswith('batch_log:')], ['batch_log: marker not written'])
        check('LinkedIn queue, marker write fails: still synced', syncs, ['sync'])


# ------------------------------------------------------------------ bank.py

def test_bank_syncs_at_start_and_end():
    bk = load('bank')
    events: list = []
    people = f'tools/finder/runs/{TODAY}-ht-people.csv'

    def run(cmd, **kw):
        events.append(('ingest', '--apply' in cmd))
        return SimpleNamespace(returncode=0)
    bk.subprocess = SimpleNamespace(run=run)
    bk.log_sync = lambda: events.append(('sync', os.path.exists(people)))
    with Root():
        with open('tools/planner/runs/2026-10-06-ht-find.txt', 'w') as f:
            f.write('ht-b1 a.com\n')
        for kind, header, row in (('people', ['record_id', 'name'], ['p1', 'Ann']), ('accounts', ['domain'], ['a.com'])):
            with open(f'tools/finder/runs/ht-b1-find-a-com-{kind}.csv', 'w', newline='') as f:
                csv.writer(f).writerows([header, row])
        wj('tools/finder/runs/2026-10-15-ht-b1-find-a-com.json',
           {'cost': {'total_usd': 0.2}, 'report': {'people_csv': 'tools/finder/runs/ht-b1-find-a-com-people.csv',
                                                   'accounts_csv': 'tools/finder/runs/ht-b1-find-a-com-accounts.csv'}})
        for argv, want in ((['tools/planner/runs/2026-10-06-ht-find.txt'], [('ingest', False)]),
                           (['tools/planner/runs/2026-10-06-ht-find.txt', '--apply'],
                            [('sync', True), ('ingest', True), ('sync', True)])):
            events.clear()
            sys.argv = ['bank.py'] + argv
            with redirect_stdout(io.StringIO()):
                code = bk.main()
            check(f"bank {'apply' if '--apply' in argv else 'dry'}: exit 0", code, 0)
            check(f"bank {'apply' if '--apply' in argv else 'dry'}: "
                  f"{'sync at start (combined CSV written) and at end' if '--apply' in argv else 'no sync'}",
                  events, want)


# ------------------------------------------------------------------ the shell scripts

FAKE_BATCH_LOG = '''import glob, json, os, sys
rec = {'argv': sys.argv[1:], 'exit_lines': 0,
       'reports': sorted(os.path.basename(p) for p in glob.glob('tools/ingest/runs/*.json'))}
log = os.environ.get('FAKE_FIND_LOG')
if log and os.path.exists(log):
    rec['exit_lines'] = sum(1 for line in open(log) if ' exit ' in line)
with open(os.environ['FAKE_SYNC_CALLS'], 'a') as f:
    f.write(json.dumps(rec) + '\\n')
print('batch_log: fake sync')
'''
FAKE_FINDER = '''import sys
a = sys.argv[1:]
sys.exit(3 if a[a.index('--account') + 1].startswith('bad') else 0)
'''
FAKE_DISPATCH = '''import json, sys
from datetime import datetime, timezone
a = sys.argv[1:]
label = a[a.index('--label') + 1]
with open(f'tools/ingest/runs/2026-10-15-{label}.json', 'w') as f:
    json.dump({'applied': '--apply' in a, 'balanced': True,
               'started': datetime.now(timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ'),
               'report': {'pushed': 2}}, f)
'''


class Repo:
    """A throwaway git repo with the real script, a fake batch_log.py and fake
    tools modules. dispatch.sh (F15.11, F23.8, F23.11, F24.1, 2026-10-26) also
    runs `tools.ingest.sales_send gate` for real before any dry run, so this
    carries the REAL tools/ingest/{sales_send,report,ledger,attio}.py and
    tools/observe.py too (test_dispatch_sh.py's own Repo does the same)."""

    def __init__(self, script):
        self.script = script

    def __enter__(self):
        self.dir = tempfile.mkdtemp(prefix='batch-hooks-sh-')
        w = os.path.join(self.dir, 'context/process/workflows/batch')
        os.makedirs(w)
        shutil.copy(os.path.join(HERE, self.script), w)
        shutil.copy(os.path.join(HERE, 'linkedin_guard.py'), w)
        with open(os.path.join(w, 'batch_log.py'), 'w') as f:
            f.write(FAKE_BATCH_LOG)
        root = os.path.abspath(os.path.join(HERE, '..', '..', '..', '..'))
        os.makedirs(os.path.join(self.dir, 'tools/ingest'), exist_ok=True)
        for rel in ('tools/ingest/sales_send.py', 'tools/ingest/report.py', 'tools/ingest/ledger.py',
                    'tools/ingest/attio.py', 'tools/observe.py'):
            shutil.copy(os.path.join(root, rel), os.path.join(self.dir, rel))
        for rel, body in (('tools/__init__.py', ''), ('tools/finder/__init__.py', ''),
                          ('tools/finder/__main__.py', FAKE_FINDER), ('tools/ingest/__init__.py', ''),
                          ('tools/ingest/dispatch.py', FAKE_DISPATCH), ('.env', '')):
            os.makedirs(os.path.dirname(os.path.join(self.dir, rel)), exist_ok=True)
            with open(os.path.join(self.dir, rel), 'w') as f:
                f.write(body)
        for d in ('tools/planner/runs', 'tools/ingest/runs'):
            os.makedirs(os.path.join(self.dir, d), exist_ok=True)
        subprocess.run(['git', 'init', '-q', self.dir], check=True)
        self.calls = os.path.join(self.dir, 'sync-calls.jsonl')
        return self

    def run(self, args, **env):
        e = dict(os.environ, FAKE_SYNC_CALLS=self.calls, PYTHONPATH='', **env)
        p = subprocess.run(['bash', os.path.join(self.dir, 'context/process/workflows/batch', self.script)] + args,
                           cwd=self.dir, env=e, text=True, capture_output=True, timeout=120)
        return p

    def syncs(self):
        if not os.path.exists(self.calls):
            return []
        out = [json.loads(line) for line in open(self.calls)]
        os.remove(self.calls)
        return out

    def __exit__(self, *exc):
        shutil.rmtree(self.dir, ignore_errors=True)


def test_find_sh_syncs():
    with Repo('find.sh') as r:
        lst = 'tools/planner/runs/2026-10-06-hooktest-find.txt'
        log = os.path.join(r.dir, 'tools/planner/runs/2026-10-06-hooktest-find-find.log')
        with open(os.path.join(r.dir, lst), 'w') as f:
            f.write('hooktest-b1 a.com\nhooktest-b1 bad.com\nhooktest-b2 c.com\n')
        lock = os.path.join(r.dir, 'sync.lock')
        p = r.run([lst], P='1', FIND_SYNC_LOCK=lock, FAKE_FIND_LOG=log)
        calls = r.syncs()
        check('find.sh: exit 0', p.returncode, 0)
        check('find.sh: every sync is the one throttled line', {tuple(c['argv']) for c in calls}, {tuple(SYNC_ARGS)})
        check('find.sh: a sync after every account, then one at the end',
              [c['exit_lines'] for c in calls], [1, 2, 3, 3])
        lines = open(log).read().splitlines()
        check('find.sh: the find log holds only the exit lines (sync output kept out)',
              [bool(re.fullmatch(r'hooktest-b\d \S+ exit \d+', x)) for x in lines], [True, True, True])
        check('find.sh: summary line', 'finder: 2 ok / 1 failed' in p.stdout, True)
        check('find.sh: only the final sync prints', p.stdout.count('batch_log: fake sync'), 1)
        check('find.sh: the sync lock is released', os.path.exists(lock), False)
        os.mkdir(lock)                                  # a sync already running: per-account syncs skip
        os.remove(log)
        r.run([lst], P='1', FIND_SYNC_LOCK=lock, FAKE_FIND_LOG=log)
        check('find.sh: lock held -> only the final sync', [c['exit_lines'] for c in r.syncs()], [3])
    for n in ('hooktest-b1-find-a-com', 'hooktest-b1-find-bad-com', 'hooktest-b2-find-c-com'):
        try:
            os.remove(f'/tmp/gtm-hub-{n}.log')
        except OSError:
            pass


def test_dispatch_sh_syncs():
    with Repo('dispatch.sh') as r:
        wj(os.path.join(r.dir, 'tools/planner/runs/2026-10-06-ht-b1-final-routing.json'), {})
        p = r.run(['2026-10-06', 'ht-b1', 'ht-b9'])
        calls = r.syncs()
        check('dispatch.sh: exit 0', p.returncode, 0)
        check('dispatch.sh: a batch with no routing is skipped, no sync for it', 'ht-b9: no ' in p.stdout, True)
        check('dispatch.sh: every sync is the one throttled line', {tuple(c['argv']) for c in calls}, {tuple(SYNC_ARGS)})
        check('dispatch.sh: synced at start, after the dry run (apply starts) and after the apply',
              [c['reports'] for c in calls],
              [[], ['2026-10-15-ht-b1-dispatch-dry.json'],
               ['2026-10-15-ht-b1-dispatch-dry.json', '2026-10-15-ht-b1-dispatch.json']])
        for f in os.listdir(os.path.join(r.dir, 'tools/ingest/runs')):
            os.remove(os.path.join(r.dir, 'tools/ingest/runs', f))
        p = r.run(['2026-10-06', 'ht-b1'], DRY_ONLY='1')
        check('DRY_ONLY=1: exit 0', p.returncode, 0)
        check('DRY_ONLY=1: the dry run ran (its dry-check report exists)',
              sorted(os.listdir(os.path.join(r.dir, 'tools/ingest/runs'))), ['2026-10-15-ht-b1-dispatch-dry-check.json'])
        check('DRY_ONLY=1: no sync at all (a preview writes nothing)', r.syncs(), [])
        check('DRY_ONLY=1: no batch_log line printed', 'batch_log:' in p.stdout, False)
    for n in ('ht-b1', 'ht-b1-dry'):
        try:
            os.remove(f'/tmp/gtm-disp-{n}.log')
        except OSError:
            pass


# ------------------------------------------------------------------ batch-to-review-v5.js

V5_HARNESS = r"""
const fs = require('fs')
const src = fs.readFileSync(process.argv[2], 'utf8').replace(/^export const meta/m, 'const meta')
const AsyncFunction = Object.getPrototypeOf(async function () {}).constructor
const wf = new AsyncFunction('args', 'agent', 'parallel', 'phase', 'log', src)
const FIND = { find_spend_usd: 1.2, searched: 25, people_found: 210, banked: 190, picks: 60,
  listings_run_id: 'run1', listing_prompts: ['/r/p1.md'], notes: '' }
const CONTACT = { contact_spend_usd: 0.5, rounds: 3, emails_found: 10, emails_failed: 2, budget_exceeded: 0,
  final_picks: 40, with_email: 30, uncovered_accounts: 0, uncovered_path: '', notes: '' }
const base = { repo: '/r', plan_date: '2026-10-06', today: '2026-10-15', plan_today: '2026-10-12', batch: 'loop-x-b1',
  cohort: 'tools/planner/runs/2026-10-06-loop-x-b1-cohort.txt', planlock: '/r/planlock.sh', skip_sweep: true }
const run = async (args, answers) => {
  const labels = [], logs = [], calls = []
  const agent = async (prompt, o) => {
    labels.push(o.label)
    calls.push({ label: o.label, prompt })
    const k = Object.keys(answers).find(a => o.label === a || o.label.startsWith(a + '-'))
    if (k === undefined) throw new Error('unexpected agent ' + o.label)
    return answers[k]
  }
  let result, error = null
  try {
    result = await wf(args, agent, (fs) => Promise.all(fs.map(f => f())), () => {}, (m) => logs.push(m))
  } catch (e) { error = String(e) }
  return { result, error, labels, logs, calls }
}
;(async () => {
  // the contact agent comes back empty twice: the stop carries what the relaunch needs
  const a = await run(Object.assign({}, base, { linkedin: true }), { 'find+bank+plan': FIND, presence: { ok: true, notes: '' },
    'listings-r1': { written: true, notes: '' },
    'listings-ingest': { facts_path: 'tools/research/runs/f-facts.json', notes: '' }, 'contact+final': null,
    'contact+final-continue': null })
  // linkedin left out: LinkedIn is off (one LinkedIn batch per round, like Cursor's round.py), so no
  // presence agent runs (the fake has no 'presence' answer: calling it would throw)
  const c = await run(base, { 'find+bank+plan': FIND, 'listings-r1': { written: true, notes: '' },
    'listings-ingest': { facts_path: 'tools/research/runs/f-facts.json', notes: '' }, 'contact+final': null,
    'contact+final-continue': null })
  // the full v5 happy path (ORC-CC, F11.10, F12.1, F12.4): email1 replaces
  // openers, and the two agent labels are 'email1-write'/'email1-verify'.
  const d = await run(base, { 'find+bank+plan': FIND, 'listings-r1': { written: true, notes: '' },
    'listings-ingest': { facts_path: 'tools/research/runs/f-facts.json', notes: '' },
    'contact+final': CONTACT,
    'prep-writes': { email1_run_id: '2026-10-15-loop-x-b1-email1', email1_prompts: ['/r/e1-01.md'],
      hooks_run_id: '2026-10-15-loop-x-b1-hooks', identify_prompts: ['/r/id-01.md'], notes: '' },
    'email1-write': { ok: true, judge_prompts: ['/r/verify1-01.md'], notes: '' },
    'email1-verify': { ok: true, notes: '' },
    'hooks-identify': { written: true, notes: '' },
    'hooks-write': { ok: true, judge_prompts: ['/r/judge-01.md'], notes: '' },
    'hooks-judge': { ok: true, notes: '' },
    'stamp+render+report': { report_markdown: '# report', review_rows_written: 5, spend_usd: 1.5,
      index_appended: true, notes: '' } })
  // same happy path, plus a hiring facts file (F8.8): email1 prepare must carry
  // one --facts per file (listing + hiring), never merged, and every
  // tools.planner plan call inside the contact+final prompt must carry it too.
  const e = await run(Object.assign({}, base, { hiring_facts: 'tools/research/runs/H-hiring-facts.json' }), {
    'find+bank+plan': FIND, 'listings-r1': { written: true, notes: '' },
    'listings-ingest': { facts_path: 'tools/research/runs/f-facts.json', notes: '' },
    'contact+final': CONTACT,
    'prep-writes': { email1_run_id: '2026-10-15-loop-x-b1-email1', email1_prompts: ['/r/e1-01.md'],
      hooks_run_id: '2026-10-15-loop-x-b1-hooks', identify_prompts: ['/r/id-01.md'], notes: '' },
    'email1-write': { ok: true, judge_prompts: ['/r/verify1-01.md'], notes: '' },
    'email1-verify': { ok: true, notes: '' },
    'hooks-identify': { written: true, notes: '' },
    'hooks-write': { ok: true, judge_prompts: ['/r/judge-01.md'], notes: '' },
    'hooks-judge': { ok: true, notes: '' },
    'stamp+render+report': { report_markdown: '# report', review_rows_written: 5, spend_usd: 1.5,
      index_appended: true, notes: '' } })
  // empty email1_prompts (every sales pick held, or none this batch): email1()
  // must return null without ever calling email1-write/email1-verify (M3).
  const f = await run(base, { 'find+bank+plan': FIND, 'listings-r1': { written: true, notes: '' },
    'listings-ingest': { facts_path: 'tools/research/runs/f-facts.json', notes: '' },
    'contact+final': CONTACT,
    'prep-writes': { email1_run_id: '2026-10-15-loop-x-b1-email1', email1_prompts: [],
      hooks_run_id: '2026-10-15-loop-x-b1-hooks', identify_prompts: ['/r/id-01.md'], notes: '' },
    'hooks-identify': { written: true, notes: '' },
    'hooks-write': { ok: true, judge_prompts: ['/r/judge-01.md'], notes: '' },
    'hooks-judge': { ok: true, notes: '' },
    'stamp+render+report': { report_markdown: '# report', review_rows_written: 5, spend_usd: 1.5,
      index_appended: true, notes: '' } })
  // the relaunch with presence_ok, facts_path from the stop, the driver's json, and a find without
  // listing_prompts (one built by hand): it must not crash on the find log line
  const r = a.result || {}
  const find = Object.assign({}, FIND); delete find.listing_prompts
  const b = await run(Object.assign({}, base, { resume_from: 'contact', find, presence_ok: r.presence_ok,
    facts_path: r.facts_path, contact: CONTACT }), { 'prep-writes': null })
  // uncovered_accounts > 0 (F8.8): drives the final-replan (final2) path -- listings2-prep,
  // listings-r2-*, listings2-ingest, then a second contactPrompt call labeled 'final-replan'.
  // Also carries hiring facts, so final2's own plan call is checked too (frozen f1/final/final2 list).
  const CONTACT_U = Object.assign({}, CONTACT, { uncovered_accounts: 2,
    uncovered_path: 'tools/planner/runs/2026-10-06-loop-x-b1-final-uncovered-facts-needed.json' })
  const g = await run(Object.assign({}, base, { hiring_facts: 'tools/research/runs/H-hiring-facts.json' }), {
    'find+bank+plan': FIND, 'listings-r1': { written: true, notes: '' },
    'listings-ingest': { facts_path: 'tools/research/runs/f-facts.json', notes: '' },
    'contact+final': CONTACT_U,
    'listings2-prep': { notes: '{"run_id": "run2", "prompts": ["/r/p2.md"]}' },
    'listings-r2': { written: true, notes: '' },
    'listings2-ingest': { facts_path: 'tools/research/runs/f2-facts.json', notes: '' },
    'final-replan': CONTACT,
    'prep-writes': { email1_run_id: '2026-10-15-loop-x-b1-email1', email1_prompts: ['/r/e1-01.md'],
      hooks_run_id: '2026-10-15-loop-x-b1-hooks', identify_prompts: ['/r/id-01.md'], notes: '' },
    'email1-write': { ok: true, judge_prompts: ['/r/verify1-01.md'], notes: '' },
    'email1-verify': { ok: true, notes: '' },
    'hooks-identify': { written: true, notes: '' },
    'hooks-write': { ok: true, judge_prompts: ['/r/judge-01.md'], notes: '' },
    'hooks-judge': { ok: true, notes: '' },
    'stamp+render+report': { report_markdown: '# report', review_rows_written: 5, spend_usd: 1.5,
      index_appended: true, notes: '' } })
  console.log(JSON.stringify({ a, b, c, d, e, f, g, FIND }))
})()
"""


def test_v5_contact_stop_and_resume():
    node = shutil.which('node')
    if not node:
        print('  SKIP  node not installed: v5 harness not run')
        return
    d = tempfile.mkdtemp(prefix='v5-harness-')
    try:
        h = os.path.join(d, 'harness.js')
        with open(h, 'w') as f:
            f.write(V5_HARNESS)
        p = subprocess.run([node, h, os.path.join(HERE, 'batch-to-review-v5.js')], capture_output=True, text=True,
                           timeout=60)
        check('v5 harness: node exit 0', (p.returncode, p.stderr[-300:]), (0, ''))
        if p.returncode:
            return
        out = json.loads(p.stdout)
        a, b = out['a'], out['b']
        check('v5: contact incomplete twice -> no crash', a['error'], None)
        check('v5: the stop returns find, presence_ok and facts_path for the relaunch',
              a.get('result'), {'stop': 'contact step incomplete twice', 'ct': None, 'find': out['FIND'],
                            'presence_ok': True, 'facts_path': 'tools/research/runs/f-facts.json'})
        check('v5 resume: a find without listing_prompts does not crash', b['error'], None)
        check('v5 resume: skips find, listings and contact agents, goes on to prep', b['labels'], ['prep-writes'])
        check('v5 resume: logs 0 listing prompts', any('; 0 listing prompts' in x for x in b['logs']), True)
        check('v5 resume: reaches prep (the next stop)', (b.get('result') or {}).get('stop'), 'prep failed')
        c = out['c']
        check('v5: linkedin left out -> no crash', c['error'], None)
        check('v5: linkedin left out -> no presence agent (LinkedIn off unless linkedin: true)',
              'presence' in c['labels'], False)
        check('v5: linkedin left out -> presence_ok false in the stop', (c.get('result') or {}).get('presence_ok'), False)
        check('v5: linkedin: true -> the presence agent runs', 'presence' in a['labels'], True)
        dd = out['d']
        check('v5 full run: no crash', dd['error'], None)
        check('v5 full run: reaches the report (the happy path)', (dd.get('result') or {}).get('final'),
              {'report_markdown': '# report', 'review_rows_written': 5, 'spend_usd': 1.5,
               'index_appended': True, 'notes': ''})
        want_labels = {'prep-writes', 'email1-write', 'email1-verify', 'hooks-identify', 'hooks-write',
                      'hooks-judge', 'stamp+render+report'}
        check('v5 full run: email1-write and email1-verify run, in parallel with the hooks pipeline; no openers',
              (want_labels <= set(dd['labels']), 'openers' in dd['labels']), (True, False))
        prompts = {c['label']: c['prompt'] for c in dd['calls']}
        check('v5 full run: email1 prepare carries --batch B (F11.10)',
              'email1 prepare' in prompts['prep-writes'] and '--batch loop-x-b1' in prompts['prep-writes'], True)
        check('v5 full run: email1 prepare uses --plan, never --people (ORC-CC)',
              ('--plan tools/planner/runs/2026-10-06-loop-x-b1-final-plan.json' in prompts['prep-writes'],
               '--people' in prompts['prep-writes']), (True, False))
        check('v5 full run: email1 prepare never combines facts files into one (F8.8)',
              'listings-all-facts.json' in prompts['prep-writes'], False)
        check('v5 full run: review render carries --vars <verified file>',
              '--vars tools/research/runs/2026-10-15-loop-x-b1-email1-email1-verified.json'
              in prompts['stamp+render+report'], True)
        check('v5 full run: review --vars is gated on the file existing, never unconditional',
              '[ -f tools/research/runs/2026-10-15-loop-x-b1-email1-email1-verified.json ]'
              in prompts['stamp+render+report'], True)
        check('v5 full run: email1_tables.py is invoked with --batch, never a positional batch (ORC-CC)',
              'email1_tables.py --batch loop-x-b1' in prompts['stamp+render+report'], True)
        check('v5 full run: the campaign table reads allocation.groups, never a hardcoded campaign list',
              'C-suite sales, C-suite podcast' in prompts['stamp+render+report'], False)
        check('v5 full run: no agent prompt hard-codes the listing window (F9.5)',
              any(s in p for p in prompts.values() for s in ('UNDER 70', '70+', '30-69', '30 to 69')), False)
        check('v5 full run: the listing agent reads the window from its own prompt only, never a '
              "second source like the sheet file itself (F9: 'the window in your prompt')",
              ('window in your prompt' in prompts['listings-r1-1'],
               'outreach-copy.yaml' in prompts['listings-r1-1']), (True, False))

        ee = out['e']
        check('v5 + hiring facts: no crash', ee['error'], None)
        promptsE = {c['label']: c['prompt'] for c in ee['calls']}
        check('v5 + hiring facts: email1 prepare carries one --facts per file (listing + hiring), no merge',
              promptsE['prep-writes'].count('--facts tools/research/runs/'), 2)
        check('v5 + hiring facts: the hiring facts path is one of them',
              'tools/research/runs/H-hiring-facts.json' in promptsE['prep-writes'], True)
        # F8.8 names the frozen interface as 'f1, final and final2' (p2 is deliberately excluded).
        # Proving 'every plan call carries it' means every actual 'tools.planner plan' command
        # SEGMENT in the prompt carries the path, not just that the path appears >=2 times
        # somewhere in the prompt (which a single call repeating it, or one call missing it while
        # another repeats it twice, would also satisfy).
        PLAN_CMD_TXT = 'python3 -m tools.planner plan'
        contactFinalTxt = promptsE['contact+final']
        idxs = [i for i in range(len(contactFinalTxt)) if contactFinalTxt.startswith(PLAN_CMD_TXT, i)]
        check('v5 + hiring facts: the contact+final prompt carries exactly 3 tools.planner plan calls '
              '(f1, r<k>, final; F8.8)', len(idxs), 3)
        segs = [contactFinalTxt[idxs[i]:idxs[i + 1] if i + 1 < len(idxs) else None] for i in range(len(idxs))]
        check('v5 + hiring facts: every tools.planner plan call SEGMENT in the contact+final prompt '
              'carries it, f1 included (F8.8)',
              [('tools/research/runs/H-hiring-facts.json' in s) for s in segs], [True, True, True])

        ff = out['f']
        check('v5: empty email1_prompts -> no crash', ff['error'], None)
        check('v5: empty email1_prompts -> email1-write/verify never called (M3)',
              ('email1-write' in ff['labels'], 'email1-verify' in ff['labels']), (False, False))
        check('v5: empty email1_prompts -> the hooks pipeline still runs', 'hooks-write' in ff['labels'], True)

        gg = out['g']
        check('v5 + uncovered_accounts>0: no crash', gg['error'], None)
        check('v5 + uncovered_accounts>0: drives the final-replan (final2) path (F8.8 names f1/final/final2)',
              'final-replan' in gg['labels'], True)
        check('v5 + uncovered_accounts>0: reaches the report (final2 does not stall the pipeline)',
              (gg.get('result') or {}).get('final'),
              {'report_markdown': '# report', 'review_rows_written': 5, 'spend_usd': 1.5,
               'index_appended': True, 'notes': ''})
        promptsG = {c['label']: c['prompt'] for c in gg['calls']}
        finalReplanTxt = promptsG['final-replan']
        idxsG = [i for i in range(len(finalReplanTxt)) if finalReplanTxt.startswith(PLAN_CMD_TXT, i)]
        check('v5 + uncovered_accounts>0: final-replan has exactly 1 tools.planner plan call (just the freeze)',
              len(idxsG), 1)
        check('v5 + uncovered_accounts>0: final2\'s own plan call carries the hiring facts too (F8.8)',
              'tools/research/runs/H-hiring-facts.json' in finalReplanTxt, True)
    finally:
        shutil.rmtree(d, ignore_errors=True)


def test_shell_syntax():
    for s in ('find.sh', 'dispatch.sh', 'planlock.sh'):
        check(f'bash -n {s}', subprocess.run(['bash', '-n', os.path.join(HERE, s)]).returncode, 0)


if __name__ == '__main__':
    for t in (test_approve_marker_and_sync, test_approve_marker_write_fails, test_approve_relay_line,
              test_linkedin_queue_marker_and_sync,
              test_linkedin_marker_write_fails, test_bank_syncs_at_start_and_end,
              test_find_sh_syncs, test_dispatch_sh_syncs, test_v5_contact_stop_and_resume, test_shell_syntax):
        print(t.__name__)
        t()
    print(f'{len(FAILURES)} FAILED' if FAILURES else 'all batch hook tests passed')
    sys.exit(1 if FAILURES else 0)
