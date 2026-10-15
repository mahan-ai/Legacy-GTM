"""Offline tests for contact_driver.py: a fake planner and a fake contact
step write their files into a temp repo root, and the Batches tab sync is a
stub. Nothing real is read or written.

    PYTHONPATH=. python3 context/process/workflows/batch/test_contact_driver.py
"""
from __future__ import annotations

import importlib.util
import io
import json
import os
import shutil
import sys
import tempfile
from contextlib import redirect_stderr, redirect_stdout
from types import SimpleNamespace

HERE = os.path.dirname(os.path.abspath(__file__))
spec = importlib.util.spec_from_file_location('contact_driver', os.path.join(HERE, 'contact_driver.py'))
cd = importlib.util.module_from_spec(spec)
spec.loader.exec_module(cd)

FAILURES: list[str] = []
B, D, PT = 'lp-b1', '2026-10-06', '2026-10-12'
RUNS = 'tools/planner/runs'


def check(label, got, want):
    ok = got == want
    print(f"  {'PASS' if ok else 'FAIL'}  {label}" + ('' if ok else f'\n        got  {got!r}\n        want {want!r}'))
    if not ok:
        FAILURES.append(label)


def picks(*ids):
    return [{'record_id': i} for i in ids]


# what each plan label's contact file holds (picks still without an email)
PLAN_CONTACT = {f'{B}-f1': picks('p1', 'p2', 'p3'), f'{B}-r1': picks('p1', 'p4'), f'{B}-r2': picks('p4'),
                f'{B}-final': picks('p4', 'p5')}


class Fake:
    """The planner (plan + freeze) and tools.finder contact, as files."""

    def __init__(self, root):
        self.root, self.events = root, []

    def w(self, rel, doc):
        path = os.path.join(self.root, rel)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, 'w') as f:
            json.dump(doc, f)

    def run(self, cmd):
        if cmd[:2] == [cd.LOCK, 'sh']:                       # the freeze
            label = cmd[3].split('--label ')[1].split()[0]
            self.events.append(('freeze', label))
            check('the freeze passes the plan dates', f'--date {D} --today {PT}' in cmd[3], True)
            self.w(f'{RUNS}/{D}-{label}-contact.json', PLAN_CONTACT[label])
            self.w(f'{RUNS}/{D}-{B}-final-plan.json', {'cohort_path': f'{RUNS}/{D}-{B}-cohort.txt',
                                                       'picks': [{'email': 'x'}, {'email': None}]})
            self.w(f'{RUNS}/{D}-{B}-final-facts-needed.json', [{'account_id': 'a1'}, {'account_id': 'a2'}])
        elif 'plan' in cmd and 'tools.planner' in cmd:
            label = cmd[cmd.index('--label') + 1]
            self.events.append(('plan', label))
            check(f'plan {label}: --date / --today from the args',
                  (cmd[cmd.index('--date') + 1], cmd[cmd.index('--today') + 1]), (D, PT))
            self.w(f'{RUNS}/{D}-{label}-contact.json', PLAN_CONTACT[label])
        elif 'contact' in cmd and 'tools.finder' in cmd:
            label = cmd[cmd.index('--label') + 1]
            self.events.append(('contact', label.rsplit('-', 1)[1]))
            self.w(f'tools/finder/runs/2026-10-12-{label}-contact.json',
                   {'cost': {'total_usd': 0.1}, 'report': {'outcome_counts': {'found_verified': 1, 'not_found': 1}}})
        else:
            raise AssertionError(f'unexpected command {cmd}')
        return ''


def run_driver(root, fake, argv):
    saved = cd.R, cd.run, cd.log_sync, cd.D, cd.PT
    cd.R, cd.run = root, fake.run
    cd.log_sync = lambda: fake.events.append(('sync',))
    buf = io.StringIO()
    try:
        with redirect_stdout(buf):
            code = cd.main(argv)
    finally:
        cd.R, cd.run, cd.log_sync, cd.D, cd.PT = saved
    return code, buf.getvalue()


def tree(root):
    return sorted(os.path.relpath(os.path.join(d, f), root) for d, _, fs in os.walk(root) for f in fs)


def test_rounds_and_syncs():
    root = tempfile.mkdtemp(prefix='contact-driver-test-')
    try:
        fake = Fake(root)
        facts = os.path.join(root, 'tools/research/runs/f-facts.json')
        fake.w('tools/research/runs/f-facts.json', {'facts': [{'account_id': 'a1', 'name': 'listing_category'}]})
        out = os.path.join(root, 'out.json')
        run_driver(root, fake, ['--batch', B, '--facts', facts, '--plan-date', D, '--plan-today', PT, '--out', out,
                                '--apply'])
        check('every round synced before and after, and the freeze synced', fake.events, [
            ('plan', f'{B}-f1'),
            ('sync',), ('contact', 'c1'), ('sync',), ('plan', f'{B}-r1'),
            ('sync',), ('contact', 'c2'), ('sync',), ('plan', f'{B}-r2'),
            ('freeze', f'{B}-final'), ('sync',),
            ('sync',), ('contact', 'c3'), ('sync',)])
        res = json.load(open(out))
        check('result: rounds, spend, finds', (res['rounds'], res['contact_spend_usd'], res['emails_found'],
                                              res['emails_failed']), (3, 0.3, 3, 3))
        check('result: final picks / with email', (res['final_picks'], res['with_email']), (2, 1))
        check('result: uncovered = facts-needed accounts with no listing_category', res['uncovered_accounts'], 1)
        check('round 2 input = untried picks only',
              json.load(open(os.path.join(root, f'{RUNS}/{D}-{B}-c2-input.json'))), picks('p4'))
        check('last round on the frozen plan = picks no round tried',
              json.load(open(os.path.join(root, f'{RUNS}/{D}-{B}-c3-input.json'))), picks('p5'))
    finally:
        shutil.rmtree(root, ignore_errors=True)


def test_resume_after_a_killed_round():
    """Round 2 dies: the driver stops (no end-of-round sync). The re-run
    skips round 1 (its report exists, so no syncs for it) and carries on."""
    root = tempfile.mkdtemp(prefix='contact-driver-test-')
    try:
        fake = Fake(root)
        real_run = fake.run

        def dying(cmd):
            if 'contact' in cmd and cmd[cmd.index('--label') + 1] == f'{B}-c2':
                fake.events.append(('contact', 'c2'))
                raise SystemExit('FAILED (1): killed')
            return real_run(cmd)
        fake.run = dying
        argv = ['--batch', B, '--plan-date', D, '--plan-today', PT, '--out', os.path.join(root, 'out.json'), '--apply']
        try:
            run_driver(root, fake, argv)
        except SystemExit:
            pass
        check('a failed round stops the driver, no sync after it', fake.events[-2:], [('sync',), ('contact', 'c2')])
        fake.run = real_run
        fake.events.clear()
        run_driver(root, fake, argv)
        check('the re-run: round 1 not re-run or synced, round 2 on, then the freeze', fake.events, [
            ('sync',), ('contact', 'c2'), ('sync',), ('plan', f'{B}-r2'),
            ('freeze', f'{B}-final'), ('sync',),
            ('sync',), ('contact', 'c3'), ('sync',)])
    finally:
        shutil.rmtree(root, ignore_errors=True)


def test_dry_by_default():
    """No --apply: it prints what it would run and exits 0, with no plan, no
    paid lookup, no sync and no file written."""
    root = tempfile.mkdtemp(prefix='contact-driver-test-')
    try:
        fake = Fake(root)
        out = os.path.join(root, 'out.json')
        argv = ['--batch', B, '--plan-date', D, '--plan-today', PT, '--out', out]
        before = tree(root)
        code, text = run_driver(root, fake, argv)
        check('dry, nothing planned yet: exit 0', code, 0)
        check('dry, nothing planned yet: no run() call and no sync', fake.events, [])
        check('dry, nothing planned yet: no file written', tree(root), before)
        check('dry, nothing planned yet: says the first step plans f1', f'first plans {B}-f1' in text, True)
        # an f1 plan (3 picks) and one paid round exist: the dry run reports them
        fake.w(f'{RUNS}/{D}-{B}-f1-contact.json', picks('p1', 'p2', 'p3'))
        fake.w(f'tools/finder/runs/2026-10-12-{B}-c9-contact.json', {'cost': {'total_usd': 1.95}})
        before = tree(root)
        code, text = run_driver(root, fake, argv)
        check('dry: exit 0', code, 0)
        check('dry: no run() call and no sync', fake.events, [])
        check('dry: no file written (no c<k>-input, no result json)', tree(root), before)
        check('dry: prints the batch, round-1 size and cap, and the budget left',
              (f'batch {B}' in text, 'round 1 (c1): 3 picks in the input, cap $0.05' in text,
               '$1.95 of $2.00 spent, $0.05 left' in text, 'DRY RUN' in text), (True, True, True, True))
    finally:
        shutil.rmtree(root, ignore_errors=True)


def test_plan_today_required():
    root = tempfile.mkdtemp(prefix='contact-driver-test-')
    try:
        fake = Fake(root)
        try:
            with redirect_stderr(io.StringIO()):
                run_driver(root, fake, ['--batch', B, '--out', os.path.join(root, 'out.json'), '--apply'])
            code = 0
        except SystemExit as e:
            code = e.code
        check('no --plan-today: argparse error (exit 2), nothing run', (code, fake.events), (2, []))
    finally:
        shutil.rmtree(root, ignore_errors=True)


def test_no_hardcoded_paths():
    src = open(os.path.join(HERE, 'contact_driver.py')).read()
    check('repo root from __file__', cd.R, os.path.abspath(os.path.join(HERE, '..', '..', '..', '..')))
    check('plan lock beside it', cd.LOCK, os.path.join(HERE, 'planlock.sh'))
    check('no user or scratch paths in the source', ('/Users/' in src, '/private/tmp' in src), (False, False))


def test_log_sync_command():
    saved = cd.subprocess
    seen: list = []

    def run(cmd, **kw):
        seen.append(cmd[1:])
        raise OSError('no network')
    cd.subprocess = SimpleNamespace(run=run)
    try:
        buf = io.StringIO()
        with redirect_stdout(buf):
            cd.log_sync()
        check('the sync command', [os.path.basename(seen[0][0])] + seen[0][1:],
              ['batch_log.py', 'sync', '--apply', '--quiet', '--min-interval-s', '120'])
        check('a failing sync prints one line and does not raise', buf.getvalue().startswith('batch_log: sync not run'), True)
    finally:
        cd.subprocess = saved


if __name__ == '__main__':
    for t in (test_rounds_and_syncs, test_resume_after_a_killed_round, test_dry_by_default,
              test_plan_today_required, test_no_hardcoded_paths, test_log_sync_command):
        print(t.__name__)
        t()
    print(f'{len(FAILURES)} FAILED' if FAILURES else 'all contact_driver tests passed')
    sys.exit(1 if FAILURES else 0)
