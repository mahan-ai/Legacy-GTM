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
from tools.planner import accounts, models, pairs  # noqa: E402

FAILURES: list[str] = []


# -------------------------------------------- a fake outreach_copy (W1's;
# not on this branch yet) for the freshness gate (CONTEXT.md §3.14 Picker).
# Every test that doesn't exercise the gate itself gets a config that is
# always FRESH with no pairs-preflight gaps, through this module-wide
# default; a gate-specific test saves/restores `pk._load_outreach_copy`
# around its own fake.


class FakeConfigError(Exception):
    def __init__(self, code: str, detail: str = ''):
        super().__init__(f'{code}: {detail}')
        self.code = code
        self.detail = detail


class FakeCfg:
    """Just enough of `outreach_copy.OutreachCopy` for `freshness_gate`
    (`.version`) and `pairs.preflight_gaps` (`.coverage()`)."""

    def __init__(self, version='oc-fake00000', coverage=None):
        self.version = version
        self._coverage = coverage or {}

    def coverage(self):
        return self._coverage


class FakeOutreachCopy:
    """A module-like namespace: `require_fresh(client)` and `ConfigError`,
    the two names `freshness_gate` reads off it.

    Finding 3 (verifier, W2 fix round): `require_fresh` records the
    `client` it was called with (`self.received_client`), so a test can
    assert `freshness_gate` actually handed it the outreach-copy client —
    `outreach_copy_cli.default_client()` — and not, say, this file's own
    planner-sheet `GsheetsCLI`. Ignoring the argument (the old behaviour)
    would let `pick.py` pass the wrong client and every test here would
    still pass."""
    ConfigError = FakeConfigError

    def __init__(self, cfg=None, error=None):
        self._cfg, self._error = cfg, error
        self.received_client = None

    def require_fresh(self, client):
        self.received_client = client
        if self._error is not None:
            raise self._error
        return self._cfg if self._cfg is not None else FakeCfg()


def _always_fresh_outreach_copy():
    return FakeOutreachCopy(FakeCfg())


# `outreach_copy_cli.default_client()` (CONTEXT.md §4.2): the client bound
# to the outreach-copy sheet (1wXhVf7yY5whP6cWdYVqyMYGA09vVfwzip6xINK9RON8),
# distinct from the planner-sheet client `pk.sheet_mod.GsheetsCLI` builds
# for `read_campaigns`. A single module-level instance, so a test can
# assert `is` on the object `freshness_gate` actually passed through —
# `outreach_copy_cli` is not on this branch yet (W1 adds it this round),
# so this fake stands in for it entirely.
_FAKE_OUTREACH_COPY_CLIENT = SimpleNamespace(sheet_id='1wXhVf7yY5whP6cWdYVqyMYGA09vVfwzip6xINK9RON8')


def _fake_outreach_copy_cli():
    return SimpleNamespace(default_client=lambda: _FAKE_OUTREACH_COPY_CLIENT)


pk._load_outreach_copy = _always_fresh_outreach_copy
pk._load_outreach_copy_cli = _fake_outreach_copy_cli

KEYS = ['at', 'label', 'plan_date', 'in_icp', 'never_picked', 'never_picked_by_band', 'definition']


def check(label, got, want):
    ok = got == want
    print(f"  {'PASS' if ok else 'FAIL'}  {label}" + ('' if ok else f'\n        got  {got!r}\n        want {want!r}'))
    if not ok:
        FAILURES.append(label)


def rid(n: int) -> str:
    return f'00000000-0000-4000-8000-{n:012d}'


def company(n: int, size: str, *, icp: str | None = None, domain: bool = True,
            found_at: str | None = None) -> dict:
    values = {'name': [{'value': f'co{n}'}], 'niche': [{'option': {'title': 'Property Management'}}],
              'sub_niche': [{'option': {'title': 'Third-party PM'}}]}
    if size:                    # None: no employee_range at all
        values['employee_range'] = [{'option': {'title': size}}]
    if domain:
        values['domains'] = [{'domain': f'co{n}.com'}]
    if icp:
        values['icp_status'] = [{'option': {'title': icp}}]
    if found_at:                # people_found_at set: the finder already has a bank, 'searched' (F6/F6.3)
        values['people_found_at'] = [{'value': found_at}]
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
    return pk.rank(None, UNIVERSE, n, date(2026, 10, 6), [], None)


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
            check('dry: candidates file has no start marker (just the config version)',
                  sorted(doc), ['outreach_copy_version', 'refill_accounts'])
            check('dry: never syncs', syncs, [])
            check('dry: never commits', commits, [])
            check('dry: the Attio identity write is not run', any('tools.ingest.run' in c for c in calls), False)
            sys.argv = ['pick.py', '--label', 'mk', '--batches', 'b1,b2', '--apply']
            with redirect_stdout(io.StringIO()):
                code = pk.main()
            doc = json.load(open(cfile))
            check('apply: exit 0', code, 0)
            check('apply: marker keys', sorted(doc),
                  ['batches', 'outreach_copy_version', 'refill_accounts', 'started'])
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
        doc = pk.pool('r10', '2026-10-06', cos, pk.rank(None, uni, len(cos), date(2026, 10, 6), [], None))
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
            check('rule 10 pick: the batch is filled to 25 (2 at 51-250)',
                  'b1: 25 accounts (51-250: 2 · 11-50: 23' in out, True)
    finally:
        pk.accounts_mod, pk.sheet_mod, pk.Attio, pk.subprocess = saved


def test_used_dropped_before_the_window():
    """Bug hunt 2026-10-21: the pick ranked a top 400 (200 a band) and only
    then dropped used accounts, so once 400+ used accounts led the ranking it
    found 0 fresh while the pool said thousands. Now used ids leave the
    uncapped ranking first (`fresh_bands`)."""
    cos = [company(i, '51-250') for i in range(1000, 1420)] + [company(i, '11-50') for i in range(2000, 2420)]
    uni = (cos, {}, {})
    full = pk.rank(None, uni, len(cos), date(2026, 10, 6), [], None)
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
          [p.record_id for p in pk.rank(None, uni, 400, date(2026, 10, 6), [], None) if p.record_id not in used], [])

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
            # An OPEN round (not dispatched, not archived) holds its
            # accounts back from a fresh pick (open_ids, PLN-3) — the same
            # 420-used-accounts shape the old used_ids()-forever test built,
            # now through the mechanism that replaced it.
            open('tools/planner/runs/2026-10-06-old-b1-cohort.txt', 'w').write(
                ''.join(f'{p.record_id}\tx\tx\n' for p in top))
            json.dump({'batches': ['old-b1'], 'started': '2026-10-26T08:00:00Z', 'refill_accounts': []},
                     open('tools/planner/runs/2026-10-06-old-candidates.json', 'w'))
            sys.argv = ['pick.py', '--label', 'win', '--batches', 'b1']
            buf = io.StringIO()
            with redirect_stdout(buf):
                code = pk.main()
            out = buf.getvalue()
            cand = json.load(open('tools/planner/runs/2026-10-06-win-candidates.json'))['refill_accounts']
            check('pick: exit 0', code, 0)
            check('pick: candidates exist past 420 held-back accounts, none of them held',
                  (len(cand) > 0, {c['record_id'] for c in cand} & used), (True, set()))
            check('pick: the batch fills to 25', 'b1: 25 accounts' in out, True)
    finally:
        pk.accounts_mod, pk.sheet_mod, pk.Attio, pk.subprocess = saved


def test_open_ids_window_archive_dispatch():
    """`open_ids()` (F6/F7, Luka 2026-10-25): a round with an applied
    dispatch report, or an archived one, frees its accounts; an old-style
    cohort with no candidates file at all (started before OPEN_SINCE, or
    no candidates file naming it) holds nothing — only a genuinely OPEN
    round (its own `started` candidates file, not yet dispatched, not
    archived) holds its accounts back."""
    with Root():
        ids_a = [rid(9001), rid(9002)]
        json.dump({'batches': ['a-b1'], 'started': '2026-10-26T09:00:00Z', 'refill_accounts': []},
                 open('tools/planner/runs/2026-10-06-a-candidates.json', 'w'))
        open('tools/planner/runs/2026-10-06-a-b1-cohort.txt', 'w').write(f'{ids_a[0]}\tx\tx\n{ids_a[1]}\tx\tx\n')
        held = pk.open_ids()
        check('an open (undispatched, unarchived) round holds its cohort', set(ids_a) <= held, True)

        saved_report = pk._dispatch_applied
        pk._dispatch_applied = lambda b: True   # simulate an applied dispatch report for a-b1
        try:
            check('once dispatched, the same round no longer holds anything', pk.open_ids(), set())
        finally:
            pk._dispatch_applied = saved_report

        # An archived batch frees its accounts the same way a dispatched one does.
        ids_arch = [rid(9301)]
        json.dump({'batches': ['arch-b1'], 'started': '2026-10-26T09:30:00Z', 'refill_accounts': []},
                 open('tools/planner/runs/2026-10-06-arch-candidates.json', 'w'))
        open('tools/planner/runs/2026-10-06-arch-b1-cohort.txt', 'w').write(f'{ids_arch[0]}\tx\tx\n')
        saved_archive_path = pk.ARCHIVED_BATCHES_PATH
        tmp_archive = os.path.join(os.getcwd(), 'archived-batches-test.json')
        json.dump({'arch-b1': 'test archive'}, open(tmp_archive, 'w'))
        pk.ARCHIVED_BATCHES_PATH = tmp_archive
        try:
            check('an archived round no longer holds its accounts', pk.open_ids() & set(ids_arch), set())
        finally:
            pk.ARCHIVED_BATCHES_PATH = saved_archive_path

        # A candidates file from before OPEN_SINCE never holds (an old round).
        json.dump({'batches': ['old2-b1'], 'started': '2026-10-01T09:00:00Z', 'refill_accounts': []},
                 open('tools/planner/runs/2026-10-06-old2-candidates.json', 'w'))
        ids_old = [rid(9101)]
        open('tools/planner/runs/2026-10-06-old2-b1-cohort.txt', 'w').write(f'{ids_old[0]}\tx\tx\n')
        check('a pre-OPEN_SINCE candidates file never holds', pk.open_ids() & set(ids_old), set())

        # Before a cohort pins, the candidates file's own refill_accounts hold.
        json.dump({'batches': ['b-b1'], 'started': '2026-10-27T09:00:00Z',
                  'refill_accounts': [{'record_id': rid(9201)}, {'record_id': rid(9202)}]},
                 open('tools/planner/runs/2026-10-06-b-candidates.json', 'w'))
        check('no cohort yet: the candidates file\'s own refill_accounts hold',
              {rid(9201), rid(9202)} <= pk.open_ids(), True)


def test_canary_ids_excluded_from_pool_and_candidates():
    """F22.8: the canary company never counts in the pool, and `main()`'s
    own candidate selection drops it too (`fresh_bands(ranked_all, held |
    canary_ids(...))`, straight off `main()`)."""
    canary = company(99, '11-50')
    canary['values']['name'] = [{'value': pk.CANARY_COMPANY_NAME}]
    companies = COMPANIES + [canary]
    ids = pk.canary_ids(companies)
    check('the canary company id is found', ids, {rid(99)})
    check('a universe with no canary finds none', pk.canary_ids(COMPANIES), set())
    doc = pk.pool('lbl', '2026-10-06', companies, ranked(len(COMPANIES)))
    check('the canary company (size-eligible, blank icp_status) never inflates in_icp',
          doc['in_icp'], 13)


def test_used_accounts_are_candidates_again():
    """F6.1/F6: the 'never re-pick' rule is gone. A firm cohorted in a
    round that has since dispatched (closed, not merely open) is a fresh
    candidate again — `main()`'s own selection excludes only `open_ids()`
    (still-open rounds) plus the canary, never every id `used_ids()` has
    ever seen. `used_ids()` / `pool()`'s historical count stays exactly
    as it reads today (PLN-3 contract) — this is what proves the two are
    now unrelated."""
    fake = SimpleNamespace(load_universe=lambda attio: UNIVERSE, pick_accounts=accounts.pick_accounts)
    saved = pk.accounts_mod, pk.sheet_mod, pk.Attio, pk.subprocess

    def run(cmd, check=False, **kw):
        if cmd[2:4] == ['tools.finder', 'identity']:
            cfile, label = cmd[cmd.index('--accounts-file') + 1], cmd[cmd.index('--label') + 1]
            rows = json.load(open(cfile))['refill_accounts']
            with open(f'tools/finder/runs/2026-10-27-{label}-identity.csv', 'w') as f:
                f.write('record_id,icp_verdict,name_action,attio_icp_status\n')
                f.writelines(f"{r['record_id']},in_third_party_pm,kept,\n" for r in rows)
        return SimpleNamespace(returncode=0)

    pk.accounts_mod = fake
    pk.sheet_mod = SimpleNamespace(read_campaigns=lambda cli: [], GsheetsCLI=lambda dry_run: None)
    pk.Attio = type('NoNetworkAttio', (saved[2],), {'__init__': lambda self, dry_run=True: None})
    pk.subprocess = SimpleNamespace(run=run)
    try:
        with Root():
            # co1 (51-250) was cohorted in a round that has since dispatched:
            # used_ids() still remembers it (the historical "ever cohorted"
            # fact never changes), but open_ids() no longer holds it, so a
            # fresh pick must offer it again.
            json.dump({'batches': ['old-b1'], 'started': '2026-10-26T09:00:00Z', 'refill_accounts': []},
                     open('tools/planner/runs/2026-10-06-old-candidates.json', 'w'))
            open('tools/planner/runs/2026-10-06-old-b1-cohort.txt', 'w').write(f'{rid(1)}\tco1.com\tco1.com\n')
            saved_report, pk._dispatch_applied = pk._dispatch_applied, (lambda b: b == 'old-b1')
            try:
                check("used_ids() still remembers the old cohort (pool()'s stat, unchanged)",
                      rid(1) in pk.used_ids(), True)
                check('open_ids() no longer holds it once its round dispatched', rid(1) in pk.open_ids(), False)

                sys.argv = ['pick.py', '--label', 'again', '--batches', 'b1', '--accounts', '2']
                buf = io.StringIO()
                with redirect_stdout(buf):
                    code = pk.main()
                out = buf.getvalue()
                cand = json.load(open('tools/planner/runs/2026-10-06-again-candidates.json'))['refill_accounts']
                check('pick: exit 0', code, 0)
                check('pick: the once-cohorted, now-dispatched firm is a candidate again',
                      rid(1) in {c['record_id'] for c in cand}, True)
                check('pick: nothing is held back (its round is closed, not open)',
                      'held back as in an unsent round: 0' in out, True)
            finally:
                pk._dispatch_applied = saved_report
    finally:
        pk.accounts_mod, pk.sheet_mod, pk.Attio, pk.subprocess = saved


def test_rank_uses_today():
    """`rank()` forwards the REAL day (`--today`) straight to
    `pick_accounts`, never a date derived from `--plan-date` (PLN-3: a
    real bug — every firm touched after 10-06 read `fill:in_sequence`
    forever while ranking was pinned to the plan-date label)."""
    seen: list = []

    def fake_pick_accounts(attio, n, *, today, stage, universe, rows, persona_fn, share_51_250, linkedin):
        seen.append(today)
        return [], stage
    saved_am = pk.accounts_mod
    pk.accounts_mod = SimpleNamespace(pick_accounts=fake_pick_accounts)
    try:
        pk.rank(None, UNIVERSE, 5, date(2026, 12, 25), [], None)
        check('rank() forwards the real --today, not --plan-date', seen, [date(2026, 12, 25)])
    finally:
        pk.accounts_mod = saved_am

    # End to end: main() parses --today and threads it through, never the
    # frozen 2026-10-06 plan-date default that `--pool-only` would
    # otherwise use for ranking.
    seen.clear()
    fake = SimpleNamespace(load_universe=lambda attio: UNIVERSE, pick_accounts=fake_pick_accounts)
    saved = pk.accounts_mod, pk.sheet_mod, pk.Attio
    pk.accounts_mod = fake
    pk.sheet_mod = SimpleNamespace(read_campaigns=lambda cli: [], GsheetsCLI=lambda dry_run: None)
    pk.Attio = type('NoNetworkAttio', (saved[2],), {'__init__': lambda self, dry_run=True: None})
    try:
        with Root():
            sys.argv = ['pick.py', '--label', 'tdy', '--pool-only', '--today', '2026-12-25']
            with redirect_stdout(io.StringIO()):
                pk.main()
            check("main(): --today 2026-12-25 reaches rank(), never the 2026-10-06 plan-date default",
                  seen, [date(2026, 12, 25)])
    finally:
        pk.accounts_mod, pk.sheet_mod, pk.Attio = saved


def _pick(n: int, size: str, *, found_at: str | None = None):
    """A bare `models.AccountPick`, bypassing `accounts.pick_accounts`'
    own gating (state, bank, routable row) so a test can hand `rank()`'s
    caller exactly the survivors it wants, with `people_found_at` set
    however it likes (CONTEXT.md §3.14 Picker: `fresh_bands`'
    `'searched': bool(p.people_found_at)`)."""
    return models.AccountPick(record_id=rid(n), name=f'co{n}', domain=f'co{n}.com', employee_range=size,
                              sub_niches=(), view=None, last_touch=None, benched_emailable=0, distinct_slices=0,
                              company={}, people=(), enrollments=(), people_found_at=found_at)


def test_find_list_skips_searched():
    """F6.1/F6.3: a re-picked firm the finder already has a bank for
    (`people_found_at` set, `searched: True` on its `fresh_bands` row) is
    not searched again — it stays in the cohort (contact rounds still
    work it) but find.txt, the finder's job list, carries only the
    never-searched rows. `pick_accounts` itself (its gate, its bank, its
    rank order) is W2's neighbour code, not PLN-3's; this stubs it so the
    test exercises only what PLN-3 touches: `fresh_bands`' `searched` key
    and `main()`'s find_lines filter on it."""
    picks = ([_pick(i, '51-250', found_at='2026-09-01') for i in (201, 202)]
             + [_pick(i, '51-250') for i in (203, 204)]
             + [_pick(i, '11-50', found_at='2026-09-01') for i in (205, 206)]
             + [_pick(i, '11-50') for i in (207, 208)])
    fake = SimpleNamespace(load_universe=lambda attio: ((), {}, {}),
                           pick_accounts=lambda *a, **kw: (picks, []))
    saved = pk.accounts_mod, pk.sheet_mod, pk.Attio, pk.subprocess

    def run(cmd, check=False, **kw):
        if cmd[2:4] == ['tools.finder', 'identity']:
            cfile, label = cmd[cmd.index('--accounts-file') + 1], cmd[cmd.index('--label') + 1]
            rows = json.load(open(cfile))['refill_accounts']
            with open(f'tools/finder/runs/2026-10-27-{label}-identity.csv', 'w') as f:
                f.write('record_id,icp_verdict,name_action,attio_icp_status\n')
                f.writelines(f"{r['record_id']},in_third_party_pm,kept,\n" for r in rows)
        return SimpleNamespace(returncode=0)

    pk.accounts_mod = fake
    pk.sheet_mod = SimpleNamespace(read_campaigns=lambda cli: [], GsheetsCLI=lambda dry_run: None)
    pk.Attio = type('NoNetworkAttio', (saved[2],), {'__init__': lambda self, dry_run=True: None})
    pk.subprocess = SimpleNamespace(run=run)
    try:
        with Root():
            # --accounts 8 (big=4, small=4) picks all 4+4 fixture rows, so
            # the cohort's contents don't depend on rank order.
            sys.argv = ['pick.py', '--label', 'srch', '--batches', 'b1', '--accounts', '8', '--apply']
            buf = io.StringIO()
            with redirect_stdout(buf):
                code = pk.main()
            check('pick: exit 0', code, 0)
            cohort_lines = open('tools/planner/runs/2026-10-06-srch-b1-cohort.txt').read().splitlines()
            cohort_domains = {line.split('\t')[1] for line in cohort_lines if line}
            find_lines = open('tools/planner/runs/2026-10-06-srch-find.txt').read().splitlines()
            find_domains = {line.rsplit(' ', 1)[1] for line in find_lines if line}
            searched = {f'co{i}.com' for i in (201, 202, 205, 206)}
            unsearched = {f'co{i}.com' for i in (203, 204, 207, 208)}
            check('cohort keeps every picked row, searched included', cohort_domains, searched | unsearched)
            check('find.txt carries none of the already-searched domains', find_domains & searched, set())
            check('find.txt carries exactly the never-searched domains', find_domains, unsearched)
    finally:
        pk.accounts_mod, pk.sheet_mod, pk.Attio, pk.subprocess = saved


def test_accounts_flag_splits_evenly():
    """`--accounts N` (F6.9): N split evenly between 51-250 and 11-50, an
    odd N giving the extra to 11-50; no flag keeps the fixed 12/13."""
    check('no flag: the fixed 12/13', pk.band_sizes(None), (pk.BIG, pk.SMALL))
    check('even split: 10 -> 5/5', pk.band_sizes(10), (5, 5))
    check('odd split: 11 -> 5 big, 6 small (extra to 11-50)', pk.band_sizes(11), (5, 6))
    check('odd split: 25 -> today\'s 12/13', pk.band_sizes(25), (12, 13))
    check('small N: 2 -> 1/1', pk.band_sizes(2), (1, 1))

    fake = SimpleNamespace(load_universe=lambda attio: UNIVERSE, pick_accounts=accounts.pick_accounts)
    saved = pk.accounts_mod, pk.sheet_mod, pk.Attio, pk.subprocess

    def run(cmd, check=False, **kw):
        if cmd[2:4] == ['tools.finder', 'identity']:
            cfile, label = cmd[cmd.index('--accounts-file') + 1], cmd[cmd.index('--label') + 1]
            rows = json.load(open(cfile))['refill_accounts']
            with open(f'tools/finder/runs/2026-10-26-{label}-identity.csv', 'w') as f:
                f.write('record_id,icp_verdict,name_action,attio_icp_status\n')
                f.writelines(f"{r['record_id']},in_third_party_pm,kept,\n" for r in rows)
        return SimpleNamespace(returncode=0)

    pk.accounts_mod = fake
    pk.sheet_mod = SimpleNamespace(read_campaigns=lambda cli: [], GsheetsCLI=lambda dry_run: None)
    pk.Attio = type('NoNetworkAttio', (saved[2],), {'__init__': lambda self, dry_run=True: None})
    pk.subprocess = SimpleNamespace(run=run)
    try:
        with Root():
            sys.argv = ['pick.py', '--label', 'sz', '--batches', 'b1', '--accounts', '4']
            buf = io.StringIO()
            with redirect_stdout(buf):
                code = pk.main()
            out = buf.getvalue()
            check('exit 0', code, 0)
            check('the 51-250/11-50 split prints 2/2', 'b1: 4 accounts (51-250: 2 · 11-50: 2' in out, True)
    finally:
        pk.accounts_mod, pk.sheet_mod, pk.Attio, pk.subprocess = saved


def _magnet_row(**kw):
    base = dict(persona='C-suite', row=1, name='sales/Leasing/L4/C-suite/11-250/magnet',
               channel='Email', use_case=pairs.MAGNET_USE_CASE, status='Live', share=10.0,
               target_level='L4', target_levels=())
    base.update(kw)
    return SimpleNamespace(**base)


def test_freshness_gate():
    """`freshness_gate` (CONTEXT.md §3.14 Picker): a ConfigError or a
    pairs-preflight gap refuses on `--apply` (exit-worthy: `ok=False`),
    the same lines prefixed `WARNING (dry run continues): ` on a dry run
    (which still goes on), and a clean pass prints `outreach copy: FRESH
    <v>`."""
    saved = pk._load_outreach_copy
    try:
        stale_oc = FakeOutreachCopy(error=FakeConfigError('config:stale', 'export is stale'))
        pk._load_outreach_copy = lambda: stale_oc
        buf = io.StringIO()
        with redirect_stdout(buf):
            ok, cfg = pk.freshness_gate([], apply=True)
        out = buf.getvalue()
        check('ConfigError + apply: refused', ok, False)
        check('ConfigError + apply: cfg is None', cfg, None)
        check('ConfigError + apply: the exact REFUSED line, no WARNING prefix',
              ('REFUSED: outreach copy config:stale: export is stale' in out, 'WARNING' in out), (True, False))
        check('ConfigError + apply: names the fix', 'outreach_copy export --apply' in out, True)
        check("ConfigError + apply: require_fresh got outreach_copy_cli's client (M23)",
              stale_oc.received_client is _FAKE_OUTREACH_COPY_CLIENT, True)

        buf = io.StringIO()
        with redirect_stdout(buf):
            ok, _cfg = pk.freshness_gate([], apply=False)
        check('ConfigError + dry: continues (ok=True)', ok, True)
        check('ConfigError + dry: WARNING prefix', 'WARNING (dry run continues): REFUSED' in buf.getvalue(), True)

        pk._load_outreach_copy = lambda: FakeOutreachCopy(FakeCfg(coverage={'L4': {'always': [], 'with_facts': []}}))
        rows = [_magnet_row()]
        buf = io.StringIO()
        with redirect_stdout(buf):
            ok, cfg = pk.freshness_gate(rows, apply=True)
        out = buf.getvalue()
        check('gaps + apply: refused', ok, False)
        check('gaps + apply: pairs preflight REFUSED', 'pairs preflight: REFUSED' in out, True)
        check('gaps + apply: one gap line naming the row', 'row 1' in out, True)
        check('gaps + apply: the Fix line',
              'Fix: tick a Live pair that needs no signal for that level, or set that magnet row to Planning' in out,
              True)

        buf = io.StringIO()
        with redirect_stdout(buf):
            ok, _cfg = pk.freshness_gate(rows, apply=False)
        out = buf.getvalue()
        check('gaps + dry: continues (ok=True)', ok, True)
        check('gaps + dry: every line carries the WARNING prefix',
              all(line.startswith('WARNING (dry run continues): ') for line in out.splitlines() if line), True)

        clean_oc = FakeOutreachCopy(FakeCfg())
        pk._load_outreach_copy = lambda: clean_oc
        buf = io.StringIO()
        with redirect_stdout(buf):
            ok, cfg = pk.freshness_gate([], apply=True)
        check('clean pass: ok', ok, True)
        check('clean pass: FRESH line', buf.getvalue().strip(), f'outreach copy: FRESH {cfg.version}')
        check("clean pass: require_fresh got outreach_copy_cli's client, not the planner-sheet one",
              clean_oc.received_client is _FAKE_OUTREACH_COPY_CLIENT, True)
    finally:
        pk._load_outreach_copy = saved


def test_stale_config_refuses_apply():
    """F5.3: `pick.py --apply` refuses on a stale config before any
    candidates file is written and before Attio is ever built."""
    saved_oc = pk._load_outreach_copy
    saved = pk.sheet_mod, pk.Attio, pk.subprocess, pk.accounts_mod
    built: list = []

    pk._load_outreach_copy = lambda: FakeOutreachCopy(error=FakeConfigError('config:stale', 'export is stale'))
    pk.sheet_mod = SimpleNamespace(read_campaigns=lambda cli: [], GsheetsCLI=lambda dry_run: None)
    pk.Attio = type('SpyAttio', (saved[1],), {'__init__': lambda self, dry_run=True: built.append(1)})
    pk.subprocess = SimpleNamespace(run=lambda *a, **kw: built.append('subprocess') or SimpleNamespace(returncode=0))
    pk.accounts_mod = SimpleNamespace(load_universe=lambda attio: UNIVERSE, pick_accounts=accounts.pick_accounts)
    try:
        with Root():
            sys.argv = ['pick.py', '--label', 'stale', '--batches', 'b1', '--apply']
            buf = io.StringIO()
            with redirect_stdout(buf):
                code = pk.main()
            out = buf.getvalue()
            check('stale config + apply: exit 2', code, 2)
            check('stale config + apply: the REFUSED line',
                  'REFUSED: outreach copy config:stale: export is stale' in out, True)
            check('stale config + apply: no candidates file is written',
                  os.path.exists('tools/planner/runs/2026-10-06-stale-candidates.json'), False)
            check('stale config + apply: Attio is never built', built, [])
    finally:
        pk._load_outreach_copy = saved_oc
        pk.sheet_mod, pk.Attio, pk.subprocess, pk.accounts_mod = saved


def test_preflight_gap_refuses_before_precheck():
    """F7.1: a coverage gap refuses before the identity pre-check
    subprocess runs — no paid call is made for a round that would refuse
    anyway — and before any candidates file is written."""
    saved_oc = pk._load_outreach_copy
    saved = pk.sheet_mod, pk.Attio, pk.subprocess, pk.accounts_mod
    built: list = []

    pk._load_outreach_copy = lambda: FakeOutreachCopy(FakeCfg(coverage={'L4': {'always': [], 'with_facts': []}}))
    pk.sheet_mod = SimpleNamespace(read_campaigns=lambda cli: [_magnet_row()], GsheetsCLI=lambda dry_run: None)
    pk.Attio = type('SpyAttio', (saved[1],), {'__init__': lambda self, dry_run=True: built.append('attio')})
    pk.subprocess = SimpleNamespace(run=lambda *a, **kw: built.append('subprocess') or SimpleNamespace(returncode=0))
    pk.accounts_mod = SimpleNamespace(load_universe=lambda attio: UNIVERSE, pick_accounts=accounts.pick_accounts)
    try:
        with Root():
            sys.argv = ['pick.py', '--label', 'gap', '--batches', 'b1', '--apply']
            buf = io.StringIO()
            with redirect_stdout(buf):
                code = pk.main()
            out = buf.getvalue()
            check('preflight gap + apply: exit 2', code, 2)
            check('preflight gap + apply: pairs preflight REFUSED', 'pairs preflight: REFUSED' in out, True)
            check('preflight gap + apply: no candidates file is written',
                  os.path.exists('tools/planner/runs/2026-10-06-gap-candidates.json'), False)
            check('preflight gap + apply: the identity subprocess is never called', built, [])
    finally:
        pk._load_outreach_copy = saved_oc
        pk.sheet_mod, pk.Attio, pk.subprocess, pk.accounts_mod = saved


def test_pool_only_skips_gate():
    """`--pool-only` skips the freshness gate entirely (CONTEXT.md §3.14
    Picker: 'skipped for --pool-only') — a stale or broken config never
    even reaches `outreach_copy`, let alone blocks the pool count."""
    saved_oc = pk._load_outreach_copy
    gate_calls: list = []

    def boom():
        gate_calls.append(1)
        raise FakeConfigError('config:stale', 'should never be reached')
    pk._load_outreach_copy = boom

    fake = SimpleNamespace(load_universe=lambda attio: UNIVERSE, pick_accounts=accounts.pick_accounts)
    saved = pk.accounts_mod, pk.sheet_mod, pk.Attio
    pk.accounts_mod = fake
    pk.sheet_mod = SimpleNamespace(read_campaigns=lambda cli: [], GsheetsCLI=lambda dry_run: None)
    pk.Attio = type('NoNetworkAttio', (saved[2],), {'__init__': lambda self, dry_run=True: None})
    try:
        with Root():
            sys.argv = ['pick.py', '--label', 'pogate', '--pool-only']
            buf = io.StringIO()
            with redirect_stdout(buf):
                code = pk.main()
            out = buf.getvalue()
            check('pool-only: exit 0 even with a broken config', code, 0)
            check('pool-only: the freshness gate (and outreach_copy) is never touched', gate_calls, [])
            check('pool-only: still prints the pool line', 'pool: In-ICP' in out, True)
    finally:
        pk._load_outreach_copy = saved_oc
        pk.accounts_mod, pk.sheet_mod, pk.Attio = saved


def test_commit_pick_live_branch():
    """`commit_pick` (Luka 2026-10-25/26): any branch whose upstream is
    origin/main commits and pushes — the live worktree's branch is named
    `live`, never `main`. A branch with no upstream at all stays excluded,
    whatever its name."""
    with GitRepo() as r:
        r.g(r.work, 'checkout', '-q', '-b', 'live')
        r.g(r.work, 'branch', '--set-upstream-to=origin/main', 'live')
        files = [r.write('tools/planner/runs/2026-10-06-lv-b1-cohort.txt', 'c')]
        buf = io.StringIO()
        with redirect_stdout(buf):
            out = pk.commit_pick('lv', files)
        check('commit_pick: live (tracking origin/main) commits and pushes', out, 'committed and pushed to main')
        check('commit_pick: origin got it', r.g(r.bare, 'log', '-1', '--format=%s', 'main').strip(),
              'lv: accounts picked')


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
        # A plain `push` sets no upstream; the real gtm-hub checkout (and
        # the live worktree's `live` branch) tracks origin/main, so the
        # fixture does too (`commit_pick`'s rule is the upstream, not the
        # branch's name).
        self.g(self.work, 'branch', '--set-upstream-to=origin/main', 'main')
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

        r.g(r.work, 'checkout', '-q', '-b', 'side')   # no upstream at all
        files5 = [r.write('tools/planner/runs/2026-10-06-gt5-b1-cohort.txt', 'c5')]
        head = r.g(r.work, 'rev-parse', 'HEAD')
        out, printed = run('gt5', files5)
        check('commit_pick: no upstream -> nothing committed, loud line',
              (out.startswith('on branch side, upstream is not origin/main'), r.g(r.work, 'rev-parse', 'HEAD'),
               printed.startswith('!!! PICK FILES NOT ON GITHUB')), (True, head, True))

        # Finding 4 (verifier, W2 fix round): the contract names this case
        # explicitly ("a cursor/... branch tracking some other remote
        # branch and must stay excluded"), and M19 (`_tracks_origin_main`
        # loosened to `returncode == 0`, so ANY upstream counts) survived
        # mutation because only the "no upstream at all" shape was tested.
        # Here HEAD has a real upstream, just not origin/main.
        r.g(r.work, 'checkout', '-q', 'main')
        r.g(r.work, 'branch', 'cursor/x')
        r.g(r.work, 'push', '-q', 'origin', 'cursor/x')
        r.g(r.work, 'checkout', '-q', '-b', 'cursor/y')
        r.g(r.work, 'branch', '--set-upstream-to=origin/cursor/x', 'cursor/y')
        files6 = [r.write('tools/planner/runs/2026-10-06-gt6-b1-cohort.txt', 'c6')]
        head = r.g(r.work, 'rev-parse', 'HEAD')
        out, printed = run('gt6', files6)
        check('commit_pick: upstream tracks another remote branch (origin/cursor/x, not origin/main) -> excluded',
              (out.startswith('on branch cursor/y, upstream is not origin/main'), r.g(r.work, 'rev-parse', 'HEAD'),
               printed.startswith('!!! PICK FILES NOT ON GITHUB')), (True, head, True))
        check('commit_pick: that upstream rejection never reaches origin',
              'gt6: accounts picked' in r.g(r.bare, 'log', '--format=%s', 'main'), False)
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
              test_rule10_pool_and_fill, test_used_dropped_before_the_window,
              test_open_ids_window_archive_dispatch, test_canary_ids_excluded_from_pool_and_candidates,
              test_used_accounts_are_candidates_again, test_rank_uses_today, test_find_list_skips_searched,
              test_accounts_flag_splits_evenly, test_freshness_gate,
              test_stale_config_refuses_apply, test_preflight_gap_refuses_before_precheck,
              test_pool_only_skips_gate,
              test_commit_pick_git, test_commit_pick_live_branch,
              test_log_sync_command):
        print(t.__name__)
        t()
    print(f'{len(FAILURES)} FAILED' if FAILURES else 'all pick tests passed')
    sys.exit(1 if FAILURES else 0)
