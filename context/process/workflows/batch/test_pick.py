"""Offline tests for pick.py's pool json (Contract 1): a fake universe run
through the planner's real pick_accounts, run files in a temp repo root.
Plus the pick-files commit (coexistence rule 2) in a throwaway git repo with
a local bare origin and a stubbed push. Nothing real is read or written.

    PYTHONPATH=. python3 context/process/workflows/batch/test_pick.py
"""
from __future__ import annotations

import importlib.util
import io
import json
import os
import shutil
import subprocess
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
              'sub_niche': [{'option': {'title': 'Third-party PM'}}]}
    if size:                    # None: no employee_range at all
        values['employee_range'] = [{'option': {'title': size}}]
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

    commits: list = []

    def commit(label, paths, push=True):
        commits.append((label, list(paths), push, len(syncs), all(os.path.isfile(p) for p in paths)))
        return 'committed and pushed to main'

    pk.accounts_mod = fake
    pk.sheet_mod = SimpleNamespace(read_campaigns=lambda cli: [], GsheetsCLI=lambda dry_run: None)
    pk.Attio = type('NoNetworkAttio', (saved[2],), {'__init__': lambda self, dry_run=True: None})
    pk.subprocess, pk.log_sync = SimpleNamespace(run=run), sync
    saved_commit, pk.commit_pick = pk.commit_pick, commit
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
            check('dry: never commits', commits, [])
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
            pool = f'tools/planner/runs/{date.today().isoformat()}-mk-pool.json'
            check('apply: the pick files are committed once, pushed (coexistence rule 2)',
                  [(c[0], c[2]) for c in commits], [('mk', True)])
            check('apply: the commit holds exactly the cohorts, find list, candidates, pool json and pre-check files',
                  commits[0][1] if commits else None,
                  sorted(['tools/planner/runs/2026-10-06-mk-b1-cohort.txt', 'tools/planner/runs/2026-10-06-mk-b2-cohort.txt',
                          'tools/planner/runs/2026-10-06-mk-find.txt', cfile, pool,
                          'tools/finder/runs/2026-10-15-mk-precheck-identity.csv']))
            check('apply: committed after every file exists, before the second sync',
                  commits[0][3:] if commits else None, (1, True))
            sys.argv = ['pick.py', '--label', 'mk2', '--batches', 'b1', '--apply', '--no-push']
            with redirect_stdout(io.StringIO()):
                pk.main()
            check('apply --no-push: committed, not pushed', [(c[0], c[2]) for c in commits[1:]], [('mk2', False)])
    finally:
        pk.accounts_mod, pk.sheet_mod, pk.Attio, pk.subprocess, pk.log_sync = saved
        pk.commit_pick = saved_commit


def test_rule10_pool_and_fill():
    """Luka, 2026-10-21 (Rule 10): In ICP accounts with a blank or 1-10 vendor
    size count on the 11-50 side, In ICP 251-1K stays out, and so does an
    unverified account with no size. A 51-250 band of 2 still fills the
    batch to 25 from the small side (its spares pre-checked too)."""
    cos = ([company(i, '51-250') for i in range(101, 103)]
           + [company(i, None, icp='In ICP') for i in range(103, 118)]
           + [company(i, '1-10', icp='In ICP') for i in range(118, 133)]
           + [company(i, '251-1K', icp='In ICP') for i in range(133, 135)]
           + [company(i, None) for i in range(135, 137)])
    uni = (cos, {}, {})
    with Root():
        doc = pk.pool('r10', '2026-10-06', cos, pk.rank(None, uni, len(cos), '2026-10-06', [], None))
        check('rule 10: in_icp counts the size-eligible only', doc['in_icp'], 32)
        check('rule 10: never picked by band (blank and 1-10 on the 11-50 side)',
              (doc['never_picked'], doc['never_picked_by_band']), (32, {'51-250': 2, '11-50': 30}))

    fake = SimpleNamespace(load_universe=lambda attio: uni, pick_accounts=accounts.pick_accounts)
    saved = pk.accounts_mod, pk.sheet_mod, pk.Attio, pk.subprocess

    def run(cmd, check=False, **kw):
        if cmd[2:4] == ['tools.finder', 'identity']:
            cfile, label = cmd[cmd.index('--accounts-file') + 1], cmd[cmd.index('--label') + 1]
            rows = json.load(open(cfile))['refill_accounts']
            with open(f'tools/finder/runs/2026-10-21-{label}-identity.csv', 'w') as f:
                f.write('record_id,icp_verdict,name_action,attio_icp_status\n')
                f.writelines(f"{r['record_id']},in_third_party_pm,kept,In ICP\n" for r in rows)
        return SimpleNamespace(returncode=0)

    pk.accounts_mod = fake
    pk.sheet_mod = SimpleNamespace(read_campaigns=lambda cli: [], GsheetsCLI=lambda dry_run: None)
    pk.Attio = type('NoNetworkAttio', (saved[2],), {'__init__': lambda self, dry_run=True: None})
    pk.subprocess = SimpleNamespace(run=run)
    try:
        with Root():
            sys.argv = ['pick.py', '--label', 'r10', '--batches', 'b1']
            buf = io.StringIO()
            with redirect_stdout(buf):
                code = pk.main()
            out = buf.getvalue()
            cand = json.load(open('tools/planner/runs/2026-10-06-r10-candidates.json'))['refill_accounts']
            check('rule 10 pick: exit 0', code, 0)
            check('rule 10 pick: the short 51-250 band\'s slots are pre-checked on the 11-50 side',
                  len(cand) >= 25, True)
            check('rule 10 pick: no 251-1K or unsized unverified account is a candidate',
                  {c['record_id'] for c in cand} & {rid(i) for i in range(133, 137)}, set())
            check('rule 10 pick: the batch is filled to 25 (2 at 51-250)', 'b1: 25 accounts (2 at 51-250)' in out, True)
    finally:
        pk.accounts_mod, pk.sheet_mod, pk.Attio, pk.subprocess = saved


def test_used_dropped_before_the_window():
    """Bug hunt 2026-10-21: the pick ranked a top 400 (200 a band) and only
    then dropped used accounts, so once 400+ used accounts led the ranking it
    found 0 fresh while the pool said thousands. Now used ids leave the
    uncapped ranking first (`fresh_bands`)."""
    cos = [company(i, '51-250') for i in range(1000, 1420)] + [company(i, '11-50') for i in range(2000, 2420)]
    uni = (cos, {}, {})
    full = pk.rank(None, uni, len(cos), '2026-10-06', [], None)
    # the top 210 of each band used: more than the old window's 200 a band
    top = [p for band in pk.BANDS for p in [q for q in full if q.employee_range == band][:210]]
    used = {p.record_id for p in top}
    bands = pk.fresh_bands(full, used)
    check('fresh_bands: no used account is a candidate',
          {x['record_id'] for b in bands.values() for x in b} & used, set())
    check('fresh_bands: every unused survivor stays, per band, in rank order',
          [x['record_id'] for b in pk.BANDS for x in bands[b]],
          [p.record_id for b in pk.BANDS for p in full if p.employee_range == b and p.record_id not in used])
    check('the fixture reproduces the bug: the old capped window holds no fresh account',
          [p.record_id for p in pk.rank(None, uni, 400, '2026-10-06', [], None) if p.record_id not in used], [])

    fake = SimpleNamespace(load_universe=lambda attio: uni, pick_accounts=accounts.pick_accounts)
    saved = pk.accounts_mod, pk.sheet_mod, pk.Attio, pk.subprocess

    def run(cmd, check=False, **kw):
        if cmd[2:4] == ['tools.finder', 'identity']:
            cfile, label = cmd[cmd.index('--accounts-file') + 1], cmd[cmd.index('--label') + 1]
            rows = json.load(open(cfile))['refill_accounts']
            with open(f'tools/finder/runs/2026-10-21-{label}-identity.csv', 'w') as f:
                f.write('record_id,icp_verdict,name_action,attio_icp_status\n')
                f.writelines(f"{r['record_id']},in_third_party_pm,kept,\n" for r in rows)
        return SimpleNamespace(returncode=0)

    pk.accounts_mod = fake
    pk.sheet_mod = SimpleNamespace(read_campaigns=lambda cli: [], GsheetsCLI=lambda dry_run: None)
    pk.Attio = type('NoNetworkAttio', (saved[2],), {'__init__': lambda self, dry_run=True: None})
    pk.subprocess = SimpleNamespace(run=run)
    try:
        with Root():
            open('tools/planner/runs/2026-10-06-old-b1-cohort.txt', 'w').write(
                ''.join(f'{p.record_id}\tx\tx\n' for p in top))
            sys.argv = ['pick.py', '--label', 'win', '--batches', 'b1']
            buf = io.StringIO()
            with redirect_stdout(buf):
                code = pk.main()
            out = buf.getvalue()
            cand = json.load(open('tools/planner/runs/2026-10-06-win-candidates.json'))['refill_accounts']
            check('pick: exit 0', code, 0)
            check('pick: candidates exist past 420 used accounts, none of them used',
                  (len(cand) > 0, {c['record_id'] for c in cand} & used), (True, set()))
            check('pick: the batch fills to 25', 'b1: 25 accounts' in out, True)
    finally:
        pk.accounts_mod, pk.sheet_mod, pk.Attio, pk.subprocess = saved


class GitRepo:
    """A throwaway work repo on main with a bare origin, as cwd and as the
    root Cursor's batch.py commits in. No global git config, no GitHub."""

    ENV = dict(GIT_CONFIG_GLOBAL=os.devnull, GIT_CONFIG_NOSYSTEM='1', GIT_AUTHOR_NAME='t', GIT_AUTHOR_EMAIL='t@x',
               GIT_COMMITTER_NAME='t', GIT_COMMITTER_EMAIL='t@x')

    def __enter__(self):
        self.old_cwd, self.old_env = os.getcwd(), {k: os.environ.get(k) for k in list(self.ENV) + ['GIT_LOCK_PATH']}
        self.tmp = os.path.realpath(tempfile.mkdtemp(prefix='pick-git-'))
        os.environ.update(self.ENV, GIT_LOCK_PATH=os.path.join(self.tmp, 'git.flock'))
        self.bare, self.work, self.other = (os.path.join(self.tmp, x) for x in ('origin.git', 'work', 'other'))
        self.g(self.tmp, 'init', '-q', '--bare', '-b', 'main', self.bare)
        self.g(self.tmp, 'init', '-q', '-b', 'main', self.work)
        self.g(self.work, 'remote', 'add', 'origin', self.bare)
        self.write('seed.txt', 'seed')
        self.g(self.work, 'add', 'seed.txt')
        self.g(self.work, 'commit', '-q', '-m', 'seed')
        self.g(self.work, 'push', '-q', 'origin', 'main')
        self.g(self.tmp, 'clone', '-q', self.bare, self.other)
        self.mod = pk.git_mod()
        self.saved = self.mod.ROOT, self.mod.git, self.mod.PUSH_RETRY_S
        self.mod.ROOT, self.mod.PUSH_RETRY_S = self.work, 0
        self.calls: list = []
        real = self.saved[1]

        def spy(*a):
            self.calls.append(a)
            return real(*a)
        self.mod.git = spy
        os.chdir(self.work)
        return self

    def g(self, cwd, *a):
        return subprocess.run(['git', *a], cwd=cwd, capture_output=True, text=True, check=True).stdout

    def write(self, rel, body='x', root=None):
        p = os.path.join(root or self.work, rel)
        os.makedirs(os.path.dirname(p), exist_ok=True)
        with open(p, 'w') as f:
            f.write(body)
        return rel

    def __exit__(self, *exc):
        self.mod.ROOT, self.mod.git, self.mod.PUSH_RETRY_S = self.saved
        os.chdir(self.old_cwd)
        for k, v in self.old_env.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v
        shutil.rmtree(self.tmp, ignore_errors=True)


def test_commit_pick_git():
    """commit_pick: exactly the pick's files, committed and pushed to main
    (the commit round.py makes for a Cursor pick), never `git add -A`;
    unchanged files commit nothing; a failed push, another branch or a
    broken git module print one loud line and never raise."""
    def run(label, paths, push=True):
        buf = io.StringIO()
        with redirect_stdout(buf):
            out = pk.commit_pick(label, paths, push=push)
        return out, buf.getvalue()

    with GitRepo() as r:
        files = [r.write('tools/planner/runs/2026-10-06-gt-b1-cohort.txt', 'c'),
                 r.write('tools/planner/runs/2026-10-06-gt-find.txt', 'f'),
                 r.write('tools/finder/runs/2026-10-15-gt-precheck-identity.csv', 'i')]
        r.write('seed.txt', 'someone else is editing this')          # dirty tracked file: not ours
        r.write('tools/planner/runs/other-batch.json', 'o')
        r.g(r.work, 'add', 'tools/planner/runs/other-batch.json')    # staged by another session: not ours
        out, printed = run('gt', files)
        check('commit_pick: committed and pushed to main', out, 'committed and pushed to main')
        check('commit_pick: one quiet line', printed.strip(), 'git: pick files committed and pushed to main (3 files)')
        check('commit_pick: the commit holds exactly the pick files',
              sorted(r.g(r.work, 'show', '--name-only', '--format=', 'HEAD').split()), sorted(files))
        check('commit_pick: title "<label>: accounts picked"', r.g(r.bare, 'log', '-1', '--format=%s', 'main').strip(),
              'gt: accounts picked')
        check('commit_pick: the other session\'s staged file stays staged, the dirty one dirty',
              (r.g(r.work, 'diff', '--cached', '--name-only').split(), r.g(r.work, 'diff', '--name-only').split()),
              (['tools/planner/runs/other-batch.json'], ['seed.txt']))
        check('commit_pick: never git add -A / add .',
              [c for c in r.calls if c and c[0] in ('add', '--literal-pathspecs') and ('-A' in c or '.' in c[1:])], [])
        r.g(r.work, 'rm', '-q', '--cached', 'tools/planner/runs/other-batch.json')
        head = r.g(r.work, 'rev-parse', 'HEAD')
        out, printed = run('gt', files)
        check('commit_pick: unchanged files -> skipped, no new commit',
              (out, printed.strip(), r.g(r.work, 'rev-parse', 'HEAD')),
              ('nothing new to commit', 'git: pick files unchanged, nothing to commit', head))
        r.g(r.other, 'pull', '-q', 'origin', 'main')
        r.write('b.txt', 'upstream', root=r.other)                     # the other system pushed meanwhile
        r.g(r.other, 'add', 'b.txt')
        r.g(r.other, 'commit', '-q', '-m', 'upstream')
        r.g(r.other, 'push', '-q', 'origin', 'main')
        files2 = [r.write('tools/planner/runs/2026-10-06-gt2-b1-cohort.txt', 'c2')]
        out, _ = run('gt2', files2)
        check('commit_pick: upstream moved -> merged in and pushed', out, 'committed and pushed to main')
        check('commit_pick: origin holds both', r.g(r.bare, 'log', '--no-merges', '--format=%s', 'main').split('\n')[:2],
              ['gt2: accounts picked', 'upstream'])
        files3 = [r.write('tools/planner/runs/2026-10-06-gt3-b1-cohort.txt', 'c3')]
        out, printed = run('gt3', files3, push=False)
        check('commit_pick push=False: committed, origin unchanged',
              (out, r.g(r.bare, 'log', '-1', '--no-merges', '--format=%s', 'main').strip()),
              ('committed (no push)', 'gt2: accounts picked'))
        check('commit_pick push=False: one quiet line', printed.startswith('git: pick files committed (no push)'), True)

        real = r.mod.git                                              # stubbed git: every push is rejected

        def no_push(*a):
            if a and a[0] == 'push':
                return SimpleNamespace(returncode=1, stdout='', stderr='rejected (stub)')
            return real(*a)
        r.mod.git = no_push
        files4 = [r.write('tools/planner/runs/2026-10-06-gt4-b1-cohort.txt', 'c4')]
        out, printed = run('gt4', files4)
        check('commit_pick: push fails -> returned, not raised', out.startswith('committed, push to main failed'), True)
        check('commit_pick: push fails -> one loud line naming the files and find.sh',
              (printed.count('\n'), printed.startswith('!!! PICK FILES NOT ON GITHUB'),
               'before find.sh' in printed, files4[0] in printed), (1, True, True, True))
        r.mod.git = real

        r.g(r.work, 'checkout', '-q', '-b', 'side')
        files5 = [r.write('tools/planner/runs/2026-10-06-gt5-b1-cohort.txt', 'c5')]
        head = r.g(r.work, 'rev-parse', 'HEAD')
        out, printed = run('gt5', files5)
        check('commit_pick: not on main -> nothing committed, loud line',
              (out.startswith('on branch side, not main'), r.g(r.work, 'rev-parse', 'HEAD'),
               printed.startswith('!!! PICK FILES NOT ON GITHUB')), (True, head, True))
        r.g(r.work, 'checkout', '-q', 'main')

    saved = pk._GIT, pk.CURSOR_BATCH_PY
    pk._GIT, pk.CURSOR_BATCH_PY = None, '/nonexistent/batch.py'
    try:
        out, printed = run('gt6', ['x.txt'])
        check('commit_pick: git module missing -> loud line, no raise',
              (out.startswith('commit failed'), printed.startswith('!!! PICK FILES NOT ON GITHUB')), (True, True))
    finally:
        pk._GIT, pk.CURSOR_BATCH_PY = saved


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
              test_rule10_pool_and_fill, test_used_dropped_before_the_window, test_commit_pick_git, test_log_sync_command):
        print(t.__name__)
        t()
    print(f'{len(FAILURES)} FAILED' if FAILURES else 'all pick tests passed')
    sys.exit(1 if FAILURES else 0)
