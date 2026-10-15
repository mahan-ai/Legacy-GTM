"""Offline tests for pick.py's pool json (Contract 1): a fake universe run
through the planner's real pick_accounts, run files in a temp repo root.
Nothing real is read or written.

    PYTHONPATH=. python3 context/process/workflows/batch/test_pick.py
"""
from __future__ import annotations

import importlib.util
import io
import json
import os
import shutil
import sys
import tempfile
from contextlib import redirect_stdout
from datetime import date
from types import SimpleNamespace

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.abspath(os.path.join(HERE, '..', '..', '..', '..')))
spec = importlib.util.spec_from_file_location('pick', os.path.join(HERE, 'pick.py'))
pk = importlib.util.module_from_spec(spec)
spec.loader.exec_module(pk)
from tools.planner import accounts  # noqa: E402

FAILURES: list[str] = []
KEYS = ['at', 'label', 'plan_date', 'in_icp', 'never_picked', 'never_picked_by_band', 'definition']


def check(label, got, want):
    ok = got == want
    print(f"  {'PASS' if ok else 'FAIL'}  {label}" + ('' if ok else f'\n        got  {got!r}\n        want {want!r}'))
    if not ok:
        FAILURES.append(label)


def rid(n: int) -> str:
    return f'00000000-0000-4000-8000-{n:012d}'


def company(n: int, size: str, *, icp: str | None = None, domain: bool = True) -> dict:
    values = {'name': [{'value': f'co{n}'}], 'niche': [{'option': {'title': 'Property Management'}}],
              'employee_range': [{'option': {'title': size}}], 'sub_niche': [{'option': {'title': 'Third-party PM'}}]}
    if domain:
        values['domains'] = [{'domain': f'co{n}.com'}]
    if icp:
        values['icp_status'] = [{'option': {'title': icp}}]
    return {'id': {'record_id': rid(n)}, 'values': values}


# 6 + 6 never-searched survivors, then 4 the gate stops: Out / Borderline /
# Unreachable leave the In-ICP view too, a missing domain stays in it.
COMPANIES = ([company(i, '51-250') for i in range(1, 7)] + [company(i, '11-50') for i in range(7, 13)]
             + [company(13, '51-250', icp='Out - Commercial'), company(14, '11-50', icp='Borderline'),
                company(15, '11-50', icp='Unreachable'), company(16, '51-250', domain=False)])
UNIVERSE = (COMPANIES, {}, {})


class Root:
    """A temp repo root as cwd (used_ids and write_pool use relative paths)."""

    def __enter__(self):
        self.old, self.dir = os.getcwd(), tempfile.mkdtemp(prefix='pick-test-')
        for d in ('tools/planner/runs', 'tools/finder/runs'):
            os.makedirs(os.path.join(self.dir, d))
        os.chdir(self.dir)
        return self.dir

    def __exit__(self, *exc):
        os.chdir(self.old)
        shutil.rmtree(self.dir, ignore_errors=True)


def ranked(n):
    return pk.rank(None, UNIVERSE, n, '2026-10-06', [], None)


def test_rank_uncapped():
    full, capped = ranked(len(COMPANIES)), ranked(4)
    check('uncapped keeps every survivor', len(full), 12)
    check('n=4 keeps 2 a band (the pick ranks from n=400: 200 a band)', len(capped), 4)
    for band in pk.BANDS:
        f = [p.record_id for p in full if p.employee_range == band]
        c = [p.record_id for p in capped if p.employee_range == band]
        check(f'{band}: the capped list is the head of the uncapped one (same rank order)', f[:len(c)], c)


def test_pool_counts():
    with Root():
        open('tools/planner/runs/2026-10-06-x-b1-cohort.txt', 'w').write(f'{rid(1)}\tco1.com\tco1.com\n{rid(7)}\tco7.com\tco7.com\n')
        open('tools/finder/runs/2026-10-09-x-b1-find-co2-com-accounts.csv', 'w').write(f'record_id\n{rid(2)}\n')
        open('tools/planner/runs/2026-10-06-x-b1-final-plan.json', 'w').write(json.dumps({'a': rid(8)}))
        open('tools/planner/runs/2026-10-06-x-candidates.json', 'w').write(json.dumps([rid(3)]))  # not "used"
        doc = pk.pool('lbl', '2026-10-06', COMPANIES, ranked(len(COMPANIES)))
        check('keys and order are the contract', list(doc), KEYS)
        check('in_icp = universe minus Out/Borderline/Unreachable', doc['in_icp'], 13)
        check('never_picked = survivors minus cohort, final plan and finder accounts CSV', doc['never_picked'], 8)
        check('per band', doc['never_picked_by_band'], {'51-250': 4, '11-50': 4})
        check('bands add up', sum(doc['never_picked_by_band'].values()), doc['never_picked'])
        after = pk.pool('lbl', '2026-10-06', COMPANIES, ranked(len(COMPANIES)), {rid(4), rid(9)})
        check('ids passed as out leave both counts',
              (after['in_icp'], after['never_picked'], after['never_picked_by_band']),
              (11, 6, {'51-250': 3, '11-50': 3}))
        open('tools/planner/runs/2026-10-06-x-b2-cohort.txt', 'w').write(f'{rid(5)}\tco5.com\tco5.com\n')
        check('a cohort written before the count is used', pk.pool('l', 'd', COMPANIES, ranked(16))['never_picked'], 7)
        check('at is UTC ISO', doc['at'].endswith('Z') and doc['at'][10] == 'T', True)


def test_pool_only_cli():
    fake = SimpleNamespace(load_universe=lambda attio: UNIVERSE, pick_accounts=accounts.pick_accounts)
    saved = pk.accounts_mod, pk.sheet_mod, pk.Attio
    pk.accounts_mod = fake
    pk.sheet_mod = SimpleNamespace(read_campaigns=lambda cli: [], GsheetsCLI=lambda dry_run: None)
    pk.Attio = type('NoNetworkAttio', (saved[2],), {'__init__': lambda self, dry_run=True: None})
    try:
        with Root():
            path = f'tools/planner/runs/{date.today().isoformat()}-pool-t-pool.json'
            for argv, wrote in ((['--label', 'pool-t', '--pool-only'], False),
                                (['--label', 'pool-t', '--pool-only', '--apply'], True)):
                sys.argv = ['pick.py'] + argv
                buf = io.StringIO()
                with redirect_stdout(buf):
                    code = pk.main()
                out = buf.getvalue()
                check(f"{' '.join(argv)}: exit 0", code, 0)
                check(f"{' '.join(argv)}: prints the numbers",
                      'pool: In-ICP 13, never picked 12 (51-250 6, 11-50 6)' in out, True)
                check(f"{' '.join(argv)}: json written only with --apply", os.path.exists(path), wrote)
            doc = json.load(open(path))
            check('json holds the contract numbers', (doc['label'], doc['in_icp'], doc['never_picked']), ('pool-t', 13, 12))
            check('nothing else written', sorted(os.listdir('tools/planner/runs')), [os.path.basename(path)])
            sys.argv = ['pick.py', '--label', 'x']
            try:
                with redirect_stdout(io.StringIO()), open(os.devnull, 'w') as null:
                    old_err, sys.stderr = sys.stderr, null
                    try:
                        pk.main()
                    finally:
                        sys.stderr = old_err
                code = 0
            except SystemExit as e:
                code = e.code
            check('a pick without --batches is refused', code, 2)
    finally:
        pk.accounts_mod, pk.sheet_mod, pk.Attio = saved


def test_pick_markers_and_syncs():
    """A pick (pre-check stubbed): with --apply the candidates file names the
    batches and its start time, and the Batches tab is synced twice, first
    right after that file is written (no cohort yet: Picking accounts), then
    after the cohorts are pinned. A dry run writes no marker and never syncs."""
    fake = SimpleNamespace(load_universe=lambda attio: UNIVERSE, pick_accounts=accounts.pick_accounts)
    saved = pk.accounts_mod, pk.sheet_mod, pk.Attio, pk.subprocess, pk.log_sync
    calls: list = []
    syncs: list = []

    def run(cmd, check=False, **kw):
        calls.append(cmd)
        if cmd[2:4] == ['tools.finder', 'identity']:
            cfile, label = cmd[cmd.index('--accounts-file') + 1], cmd[cmd.index('--label') + 1]
            rows = json.load(open(cfile))['refill_accounts']
            with open(f'tools/finder/runs/2026-10-15-{label}-identity.csv', 'w') as f:
                f.write('record_id,icp_verdict,name_action,attio_icp_status\n')
                f.writelines(f"{r['record_id']},in_third_party_pm,kept,\n" for r in rows)
        return SimpleNamespace(returncode=0)

    def sync():
        cand = json.load(open('tools/planner/runs/2026-10-06-mk-candidates.json'))
        syncs.append((cand.get('batches'), bool(cand.get('started')),
                      sorted(f for f in os.listdir('tools/planner/runs') if f.endswith('-cohort.txt'))))

    pk.accounts_mod = fake
    pk.sheet_mod = SimpleNamespace(read_campaigns=lambda cli: [], GsheetsCLI=lambda dry_run: None)
    pk.Attio = type('NoNetworkAttio', (saved[2],), {'__init__': lambda self, dry_run=True: None})
    pk.subprocess, pk.log_sync = SimpleNamespace(run=run), sync
    try:
        with Root():
            cfile = 'tools/planner/runs/2026-10-06-mk-candidates.json'
            sys.argv = ['pick.py', '--label', 'mk', '--batches', 'b1,b2']
            with redirect_stdout(io.StringIO()):
                code = pk.main()
            doc = json.load(open(cfile))
            check('dry: exit 0', code, 0)
            check('dry: candidates file has no start marker', sorted(doc), ['refill_accounts'])
            check('dry: never syncs', syncs, [])
            check('dry: the Attio identity write is not run', any('tools.ingest.run' in c for c in calls), False)
            sys.argv = ['pick.py', '--label', 'mk', '--batches', 'b1,b2', '--apply']
            with redirect_stdout(io.StringIO()):
                code = pk.main()
            doc = json.load(open(cfile))
            check('apply: exit 0', code, 0)
            check('apply: marker keys', sorted(doc), ['batches', 'refill_accounts', 'started'])
            check('apply: batches are full batch labels', doc['batches'], ['mk-b1', 'mk-b2'])
            check('apply: started is UTC ISO', doc['started'].endswith('Z') and doc['started'][10] == 'T', True)
            check('apply: synced twice, at pick start (no cohort yet) and after the pin',
                  syncs, [(['mk-b1', 'mk-b2'], True, []),
                          (['mk-b1', 'mk-b2'], True, ['2026-10-06-mk-b1-cohort.txt', '2026-10-06-mk-b2-cohort.txt'])])
            idx = [i for i, c in enumerate(calls) if 'tools.ingest.run' in c]
            check('apply: the Attio identity write runs once', len(idx), 1)
    finally:
        pk.accounts_mod, pk.sheet_mod, pk.Attio, pk.subprocess, pk.log_sync = saved


def test_log_sync_command():
    """log_sync runs the one shared sync line (throttled) and never raises."""
    saved = pk.subprocess
    seen: list = []

    def run(cmd, **kw):
        seen.append((cmd[1:], kw.get('timeout')))
        raise TimeoutError('slow sheet')
    pk.subprocess = SimpleNamespace(run=run)
    try:
        buf = io.StringIO()
        with redirect_stdout(buf):
            pk.log_sync()
        check('the sync command', [os.path.basename(seen[0][0][0])] + seen[0][0][1:],
              ['batch_log.py', 'sync', '--apply', '--quiet', '--min-interval-s', '120'])
        check('a failing sync prints one line and does not raise', buf.getvalue().startswith('batch_log: sync not run'), True)
    finally:
        pk.subprocess = saved


if __name__ == '__main__':
    for t in (test_rank_uncapped, test_pool_counts, test_pool_only_cli, test_pick_markers_and_syncs,
              test_log_sync_command):
        print(t.__name__)
        t()
    print(f'{len(FAILURES)} FAILED' if FAILURES else 'all pick tests passed')
    sys.exit(1 if FAILURES else 0)
