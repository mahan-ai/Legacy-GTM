"""Offline tests for dispatch.sh's one dry run per batch (speed-up
2026-10-16): the gate's DRY_ONLY=1 dry run, when it is from the last 60
minutes, is the batch's one dry run and the apply goes straight on; with
none (or DISPATCH_ONE_DRY_RUN=0) a dry run runs first, as before. Runs the
real script in a throwaway git repo against a fake `tools.ingest.dispatch`
and a fake batch_log.py. Nothing reaches Attio, Smartlead or the sheet.

    python3 context/process/workflows/batch/test_dispatch_sh.py
"""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import tempfile
import time

HERE = os.path.dirname(os.path.abspath(__file__))
FAILURES: list[str] = []

FAKE_DISPATCH = '''import json, os, sys
a = sys.argv[1:]
label = a[a.index('--label') + 1]
with open(os.environ['FAKE_DISPATCH_CALLS'], 'a') as f:
    f.write(json.dumps({'label': label, 'apply': '--apply' in a, 'argv': a,
                        'scope_env': os.environ.get('DISPATCH_SCOPE')}) + '\\n')
with open(f'tools/ingest/runs/2026-10-16-{label}.json', 'w') as f:
    json.dump({'applied': '--apply' in a, 'balanced': True,
               'report': {'pushed': 2, 'throttled': {'smartlead': 0},
                          'ratelimit_min_remaining': {'smartlead': 150}}}, f)
'''
FAKE_BATCH_LOG = '''import glob, json, os
with open(os.environ['FAKE_SYNC_CALLS'], 'a') as f:
    f.write(json.dumps(sorted(os.path.basename(p) for p in glob.glob('tools/ingest/runs/*.json'))) + '\\n')
'''


def check(label, got, want):
    if got != want:
        FAILURES.append(f'{label}: got {got!r}, want {want!r}')


class Repo:
    def __enter__(self):
        self.dir = tempfile.mkdtemp(prefix='dispatch-sh-')
        w = os.path.join(self.dir, 'context/process/workflows/batch')
        os.makedirs(w)
        shutil.copy(os.path.join(HERE, 'dispatch.sh'), w)
        shutil.copy(os.path.join(HERE, 'linkedin_guard.py'), w)
        files = {'context/process/workflows/batch/batch_log.py': FAKE_BATCH_LOG,
                 'tools/__init__.py': '', 'tools/ingest/__init__.py': '',
                 'tools/ingest/dispatch.py': FAKE_DISPATCH, '.env': ''}
        for rel, body in files.items():
            os.makedirs(os.path.dirname(os.path.join(self.dir, rel)), exist_ok=True)
            with open(os.path.join(self.dir, rel), 'w') as f:
                f.write(body)
        for d in ('tools/planner/runs', 'tools/ingest/runs'):
            os.makedirs(os.path.join(self.dir, d), exist_ok=True)
        for b in ('ht-b1', 'ht-b2'):
            with open(os.path.join(self.dir, f'tools/planner/runs/2026-10-06-{b}-final-routing.json'), 'w') as f:
                json.dump({'people': ['p1']}, f)
        subprocess.run(['git', 'init', '-q', self.dir], check=True)
        self.calls = os.path.join(self.dir, 'dispatch-calls.jsonl')
        self.syncs_path = os.path.join(self.dir, 'sync-calls.jsonl')
        return self

    def __exit__(self, *exc):
        shutil.rmtree(self.dir, ignore_errors=True)

    def run(self, batches, **env):
        e = dict(os.environ, FAKE_DISPATCH_CALLS=self.calls, FAKE_SYNC_CALLS=self.syncs_path, PYTHONPATH='')
        for k in ('DRY_ONLY', 'DISPATCH_ONE_DRY_RUN', 'DISPATCH_SCOPE'):
            e.pop(k, None)
        e.update(env)
        return subprocess.run(['bash', os.path.join(self.dir, 'context/process/workflows/batch/dispatch.sh'),
                               '2026-10-06'] + batches, cwd=self.dir, env=e, text=True, capture_output=True,
                              timeout=120)

    def take(self, path):
        if not os.path.exists(path):
            return []
        out = [json.loads(line) for line in open(path)]
        os.remove(path)
        return out

    def dispatches(self):
        return [(c['label'], c['apply']) for c in self.take(self.calls)]

    def syncs(self):
        return self.take(self.syncs_path)

    def clear_reports(self):
        d = os.path.join(self.dir, 'tools/ingest/runs')
        for f in os.listdir(d):
            os.remove(os.path.join(d, f))

    def plan(self, batch, channels):
        with open(os.path.join(self.dir, f'tools/planner/runs/2026-10-06-{batch}-final-plan.json'), 'w') as f:
            json.dump({'picks': [{'record_id': f'p{i}', 'channel': c} for i, c in enumerate(channels)]}, f)

    def marker(self, batch, day='2026-10-16'):
        with open(os.path.join(self.dir, f'tools/ingest/runs/{day}-{batch}-linkedin-queued.json'), 'w') as f:
            json.dump({'batch': batch, 'at': f'{day}T10:00:00Z', 'queued': 1}, f)

    def age(self, name, minutes):
        p = os.path.join(self.dir, 'tools/ingest/runs', name)
        t = time.time() - minutes * 60
        os.utime(p, (t, t))


def test_no_gate_dry_run_runs_one_first():
    with Repo() as r:
        p = r.run(['ht-b1'])
        check('no gate run: exit 0', p.returncode, 0)
        check('no gate run: the dry run, then the apply',
              r.dispatches(), [('ht-b1-dispatch-dry', False), ('ht-b1-dispatch', True)])
        check('no gate run: synced at start, after the dry run and after the apply',
              r.syncs(), [[], ['2026-10-16-ht-b1-dispatch-dry.json'],
                          ['2026-10-16-ht-b1-dispatch-dry.json', '2026-10-16-ht-b1-dispatch.json']])
        check('no gate run: the C2 fields are printed from the report',
              ('throttled {' in p.stdout, 'ratelimit_min_remaining {' in p.stdout), (True, True))


def test_gate_dry_run_is_the_one_dry_run():
    with Repo() as r:
        p = r.run(['ht-b1', 'ht-b2'], DRY_ONLY='1')
        check('gate: exit 0', p.returncode, 0)
        check('gate: one dry-check per batch, nothing applied',
              r.dispatches(), [('ht-b1-dispatch-dry-check', False), ('ht-b2-dispatch-dry-check', False)])
        check('gate: no sync (a preview writes nothing)', r.syncs(), [])
        p = r.run(['ht-b1', 'ht-b2'])
        check('apply after the gate: exit 0', p.returncode, 0)
        check('apply after the gate: no second dry run, straight to the apply',
              r.dispatches(), [('ht-b1-dispatch', True), ('ht-b2-dispatch', True)])
        check('apply after the gate: the reuse is printed',
              p.stdout.count('one dry run per batch, the gate\'s: tools/ingest/runs/2026-10-16-ht-b'), 2)
        check('apply after the gate: synced at start and after the apply, per batch',
              len(r.syncs()), 4)


def test_reuse_picks_the_newest_gate_report():
    with Repo() as r:
        r.run(['ht-b1'], DRY_ONLY='1')
        os.rename(os.path.join(r.dir, 'tools/ingest/runs/2026-10-16-ht-b1-dispatch-dry-check.json'),
                  os.path.join(r.dir, 'tools/ingest/runs/2026-10-16-ht-b1-dispatch-dry-check-2.json'))
        r.age('2026-10-16-ht-b1-dispatch-dry-check-2.json', 5)
        r.run(['ht-b1'], DRY_ONLY='1')                     # the newer one, plain name
        r.dispatches()
        p = r.run(['ht-b1'])
        check('newest gate report named', "the gate's: tools/ingest/runs/2026-10-16-ht-b1-dispatch-dry-check.json"
              in p.stdout, True)


def test_stale_gate_dry_run_is_not_reused():
    with Repo() as r:
        r.run(['ht-b1'], DRY_ONLY='1')
        r.dispatches()
        r.age('2026-10-16-ht-b1-dispatch-dry-check.json', 61)
        r.run(['ht-b1'])
        check('a gate run over 60 minutes old: a fresh dry run first',
              r.dispatches(), [('ht-b1-dispatch-dry', False), ('ht-b1-dispatch', True)])


def test_another_batchs_gate_run_does_not_count():
    with Repo() as r:
        for name in ('2026-10-16-ht-b10-dispatch-dry-check.json', '2026-10-16-xht-b1-dispatch-dry-check.json',
                     '2026-10-16-ht-b1-dispatch-dry.json'):
            with open(os.path.join(r.dir, 'tools/ingest/runs', name), 'w') as f:
                f.write('{}')
        r.run(['ht-b1'])
        check("b10's, another label's or a non-gate dry run: not this batch's gate",
              r.dispatches(), [('ht-b1-dispatch-dry', False), ('ht-b1-dispatch', True)])


def test_off_switch_always_dry_runs_first():
    with Repo() as r:
        r.run(['ht-b1'], DRY_ONLY='1')
        r.dispatches()
        r.run(['ht-b1'], DISPATCH_ONE_DRY_RUN='0')
        check('DISPATCH_ONE_DRY_RUN=0: the dry run again, then the apply (the old three)',
              r.dispatches(), [('ht-b1-dispatch-dry', False), ('ht-b1-dispatch', True)])


def test_scope_reaches_dispatch():
    with Repo() as r:
        r.run(['ht-b1'])
        calls = r.take(r.calls)
        check('default: no --scope flag passed (dispatch.py defaults to batch)',
              [('--scope' in c['argv'], c['scope_env']) for c in calls], [(False, None), (False, None)])
        r.clear_reports()
        r.run(['ht-b1'], DISPATCH_SCOPE='queue')
        check('DISPATCH_SCOPE=queue reaches every dispatch run (the off switch)',
              [c['scope_env'] for c in r.take(r.calls)], ['queue', 'queue'])


def test_linkedin_not_queued_warns_but_dispatches():
    with Repo() as r:
        r.plan('ht-b1', ['LinkedIn', 'Email', 'LinkedIn'])
        p = r.run(['ht-b1'])
        warn = '!!! WARNING linkedin-not-queued: ht-b1 has 2 LinkedIn picks'
        check('guard: exit 0 (warn only)', p.returncode, 0)
        check('guard: the dispatch still runs (dry run, then apply)',
              r.dispatches(), [('ht-b1-dispatch-dry', False), ('ht-b1-dispatch', True)])
        check('guard: warned before the dispatch and after its summary', p.stdout.count(warn), 2)
        check('guard: the fix command is named',
              'linkedin_approve_queue.py 2026-10-06 ht-b1 --apply' in p.stdout, True)
        check('guard: nothing queued, no marker written',
              [f for f in os.listdir(os.path.join(r.dir, 'tools/ingest/runs')) if 'linkedin-queued' in f], [])
        r.clear_reports()
        p = r.run(['ht-b1'], DRY_ONLY='1')
        check('guard: DRY_ONLY gate shows it too', p.stdout.count(warn), 2)


def test_linkedin_queued_or_none_is_quiet():
    with Repo() as r:
        r.plan('ht-b1', ['LinkedIn'])
        r.marker('ht-b1', day='2026-10-12')               # applied on an earlier day: still counts
        r.plan('ht-b2', ['Email', 'Email'])               # no LinkedIn picks
        p = r.run(['ht-b1', 'ht-b2'])
        check('guard: queued batch and email-only batch are quiet', 'linkedin-not-queued' in p.stdout, False)
        check('guard: both dispatched', len(r.dispatches()), 4)


def test_linkedin_other_batchs_marker_does_not_count():
    with Repo() as r:
        r.plan('ht-b1', ['LinkedIn'])
        r.marker('ht-b10')
        r.marker('xht-b1')
        p = r.run(['ht-b1'])
        check("guard: b10's or another label's marker is not ht-b1's",
              p.stdout.count('WARNING linkedin-not-queued: ht-b1 has 1 LinkedIn pick '), 2)


def test_shell_syntax():
    p = subprocess.run(['bash', '-n', os.path.join(HERE, 'dispatch.sh')], capture_output=True, text=True)
    check('bash -n dispatch.sh', (p.returncode, p.stderr), (0, ''))


TESTS = [test_no_gate_dry_run_runs_one_first, test_gate_dry_run_is_the_one_dry_run,
         test_reuse_picks_the_newest_gate_report, test_stale_gate_dry_run_is_not_reused,
         test_another_batchs_gate_run_does_not_count, test_off_switch_always_dry_runs_first,
         test_scope_reaches_dispatch, test_linkedin_not_queued_warns_but_dispatches,
         test_linkedin_queued_or_none_is_quiet, test_linkedin_other_batchs_marker_does_not_count,
         test_shell_syntax]


def main() -> int:
    for t in TESTS:
        t()
    for n in ('ht-b1', 'ht-b1-dry', 'ht-b2', 'ht-b2-dry'):
        try:
            os.remove(f'/tmp/gtm-disp-{n}.log')
        except OSError:
            pass
    if FAILURES:
        print(f'{len(FAILURES)} FAILED')
        for f in FAILURES:
            print('  -', f)
        return 1
    print(f'all {len(TESTS)} dispatch.sh tests passed')
    return 0


if __name__ == '__main__':
    sys.exit(main())
