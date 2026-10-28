"""
Tests for `tools.ingest.outreach_copy_cli` (CFG-3). Every external effect
(`git`, `aws`) goes through the swappable `Deps.run` seam — `FakeRun` below
is the one fake, and nothing in this file ever shells out, hits the
network, or touches the real `context/strategy/outreach-copy.yaml`,
S3 or Sheets. Every test that exports, checks or reads "the committed
YAML" points `outreach_copy.YAML_PATH` at a scratch file outside the repo
(`_scratch_yaml_path`, restored in a `finally`), and every run report goes
to a temp dir (`_report` swaps `outreach_copy_cli.RUNS_DIR`), so the suite
passes the same whether the real YAML is committed or not, and never
leaves a file in the real `tools/ingest/runs/` (where `test_ingest`, run
side by side by `test_all`, would flag it). `main()` adds a suite-wide
net (`_suite_isolation`) and fails on any test that still resolved the
real YAML path, changed its bytes, or left a file in the real runs dir.

    python3 -m tools.ingest.test_outreach_copy_cli
"""
from __future__ import annotations

import contextlib
import hashlib
import io
import json
import os
import re
import shutil
import sys
import tempfile
import types
from dataclasses import replace
from datetime import datetime, timezone

from . import outreach_copy as oc
from . import outreach_copy_cli as cli
from .fixtures.outreach_copy import builder

FAILURES: list[str] = []

BAD_AI_FIXTURE = os.path.join(cli.ROOT, 'tools', 'ingest', 'fixtures', 'outreach_copy', 'bad-ai.json')

# Captured at import time, before any test patches anything: the REAL
# committed YAML and the REAL runs dir, the two places no test may reach.
REAL_YAML_ABS = os.path.realpath(os.path.join(cli.ROOT, oc.YAML_PATH))
REAL_RUNS_DIR = os.path.realpath(cli.RUNS_DIR)


def check(label: str, got, want) -> None:
    if got != want:
        FAILURES.append(f'{label}\n     got  {got!r}\n     want {want!r}')


def check_true(label: str, cond: bool) -> None:
    if not cond:
        FAILURES.append(f'{label}: expected true')


# ------------------------------------------------------------------ fakes

class _FakeResult:
    __slots__ = ('returncode', 'stdout', 'stderr')

    def __init__(self, returncode=0, stdout='', stderr=''):
        self.returncode = returncode
        self.stdout = stdout
        self.stderr = stderr


def _arg_after(args: list, flag: str) -> str | None:
    try:
        return args[args.index(flag) + 1]
    except (ValueError, IndexError):
        return None


class FakeRun:
    """The one `_run` seam `Deps.run` swaps out. Defaults to a clean,
    up-to-date, empty-bucket world; each test tweaks only what it needs.
    Every call is recorded in `.calls` (a list of the exact `args` lists)
    so a test can assert on order, never only on the end state."""

    def __init__(self) -> None:
        self.calls: list[list] = []
        self.head = 'a' * 40
        self.origin_main = 'a' * 40          # equal to head: guard passes
        self.dirty = ''                      # empty: clean
        self.fetch_fails = False
        self.bucket_state: dict[str, str] = {}   # key -> uploaded body
        self.mismatch_keys: set[str] = set()     # get-object returns tampered body
        self.missing_keys: set[str] = set()      # get-object returns 1
        self.show_map: dict[str, str] = {}       # path (after the ':') -> file text

    def __call__(self, args: list, input_text: str | None = None) -> _FakeResult:
        self.calls.append(list(args))
        if args[:2] == ['git', 'fetch']:
            return _FakeResult(1 if self.fetch_fails else 0)
        if args[:3] == ['git', 'rev-parse', 'HEAD']:
            return _FakeResult(0, stdout=self.head + '\n')
        if args[:3] == ['git', 'rev-parse', 'origin/main']:
            return _FakeResult(0, stdout=self.origin_main + '\n')
        if args[:3] == ['git', 'status', '--porcelain']:
            # A real `git status --porcelain -- p1 p2 ...` only ever reports
            # entries under those pathspecs — so the fake filters `self.dirty`
            # (a blob of porcelain lines) down to lines naming one of the
            # given paths, proving the guard's scoping, not just its wiring.
            paths = args[args.index('--') + 1:] if '--' in args else []
            lines = [ln for ln in self.dirty.splitlines() if ln.strip()]
            if paths:
                lines = [ln for ln in lines if any(p in ln for p in paths)]
            return _FakeResult(0, stdout=('\n'.join(lines) + '\n') if lines else '')
        if args[:2] == ['git', 'show']:
            spec = args[2]
            path = spec.split(':', 1)[1] if ':' in spec else spec
            text = self.show_map.get(path)
            if text is None:
                return _FakeResult(1, stderr='fatal: path not in tree')
            return _FakeResult(0, stdout=text)
        if args[:3] == ['aws', 's3api', 'put-object']:
            key = _arg_after(args, '--key')
            body_path = _arg_after(args, '--body')
            # The real AWS CLI refuses `--body -` with piped stdin — `--body`
            # is always a real file path now, so the fake reads it from disk,
            # exactly like the real `aws` binary would.
            check_true(f'put-object --body is a real file path, never "-" ({body_path!r})',
                       body_path is not None and body_path != '-' and os.path.isfile(body_path))
            with open(body_path, encoding='utf-8') as f:
                self.bucket_state[key] = f.read()
            return _FakeResult(0)
        if args[:3] == ['aws', 's3api', 'get-object']:
            key = _arg_after(args, '--key')
            dest_path = args[-1]
            # The real CLI writes the object body to the destination FILE
            # argument, never to stdout ("-" as that argument would just
            # create a file literally named "-") — so the fake writes there.
            check_true(f'get-object destination is a real file path, never "-" ({dest_path!r})',
                       dest_path != '-' and not dest_path.startswith('--'))
            if key in self.missing_keys:
                return _FakeResult(1, stderr='NoSuchKey')
            body = self.bucket_state.get(key, '')
            if key in self.mismatch_keys:
                body += ' TAMPERED'
            with open(dest_path, 'w', encoding='utf-8') as f:
                f.write(body)
            return _FakeResult(0, stdout='{"ContentType": "application/yaml"}')
        raise AssertionError(f'FakeRun: unexpected call {args}')


class _CommitSpy:
    def __init__(self) -> None:
        self.calls: list[tuple] = []

    def __call__(self, files: list, title: str) -> str:
        self.calls.append((list(files), title))
        return f'git: committed and pushed {title}'


class _FakeSheetClient:
    def __init__(self, raw: dict) -> None:
        self._by_a1 = {a1: raw[name] for name, a1 in oc.RANGES.items()}

    def get(self, a1: str) -> list:
        return self._by_a1[a1]


def _deps(run=None, raw=None, commit=None) -> cli.Deps:
    return cli.Deps(run=run or FakeRun(), sheet_client=_FakeSheetClient(raw) if raw is not None else None,
                     commit_and_push=commit or _CommitSpy(), bucket=lambda: 'test-oc-bucket')


# ------------------------------------------------------------- scratch path

@contextlib.contextmanager
def _scratch_yaml_path():
    """Points `outreach_copy.YAML_PATH` (and therefore every `oc.load()` /
    `oc.YAML_PATH`-relative check inside the CLI) at a throwaway file
    outside the repo for the duration of the `with` block, then restores
    it — so an apply-path test can never write the real committed file.

    Also force-clears `OUTREACH_COPY_PATH` from the environment for the
    duration: `_canonical_path()` (and `oc.load()`) check that env var
    FIRST, ahead of `oc.YAML_PATH`, so a session that happens to have it
    set (an operator's shell, a prior test, CI) would silently make every
    test in this file that relies on the patched `oc.YAML_PATH` read or
    write THAT path instead — never noticing, since nothing here asserts
    against the ambient environment. Restored exactly as found."""
    tmp_dir = tempfile.mkdtemp(prefix='oc-cli-test-')
    rel = os.path.relpath(os.path.join(tmp_dir, 'outreach-copy.yaml'), cli.ROOT)
    old = oc.YAML_PATH
    old_env = os.environ.pop('OUTREACH_COPY_PATH', None)
    oc.YAML_PATH = rel
    try:
        yield rel
    finally:
        oc.YAML_PATH = old
        if old_env is not None:
            os.environ['OUTREACH_COPY_PATH'] = old_env
        shutil.rmtree(tmp_dir, ignore_errors=True)


@contextlib.contextmanager
def _tmpdir(prefix: str = 'oc-cli-test-'):
    """A fresh private temp dir per test, never a fixed name in /tmp:
    several worktrees run this suite at the same time on one machine."""
    d = tempfile.mkdtemp(prefix=prefix)
    try:
        yield d
    finally:
        shutil.rmtree(d, ignore_errors=True)


# -------------------------------------------------------------- run reports

@contextlib.contextmanager
def _report(label: str):
    """Points `outreach_copy_cli.RUNS_DIR` at a fresh temp dir for the
    block and yields the exact path this label's report will land at. A
    run report is a real, intentional side effect of every `export` call
    (CONTEXT.md §3.4), never something to fake, but a test run must never
    write it into the real `tools/ingest/runs/` (committed evidence, and
    `test_ingest`'s leak guard sees it when suites run side by side)."""
    old = cli.RUNS_DIR
    with _tmpdir('oc-cli-test-runs-') as d:
        cli.RUNS_DIR = d
        try:
            date = datetime.now(timezone.utc).strftime('%Y-%m-%d')
            yield os.path.join(d, f'{date}-outreach-copy-{label}.json')
        finally:
            cli.RUNS_DIR = old


def _read_report(path: str) -> dict:
    with open(path, encoding='utf-8') as f:
        return json.load(f)['report']


# --------------------------------------------------------------- 1. dry run

def test_dry_run_writes_nothing_and_calls_no_git_or_aws():
    run = FakeRun()
    b = builder.test_set_stage_1_2()
    with _scratch_yaml_path(), _report('cfgtest-dry') as report_path:
        rc = cli.main(['export', '--label', 'cfgtest-dry'], deps=_deps(run=run, raw=b.raw()))
        check('dry run exit code', rc, 0)
        check('dry run never shells out', run.calls, [])
        check_true('dry run writes no report-adjacent repo file',
                   not os.path.isfile(oc.YAML_PATH))
        check_true('dry run report exists', os.path.isfile(report_path))
        report = _read_report(report_path)
        check('dry report applied', report.get('applied'), False)
        check('dry report ok', report.get('ok'), True)
        check('dry report state', report.get('state'), 'new')
        check_true('dry report has a version', str(report.get('version')).startswith('oc-'))


# --------------------------------------------------------- 2. apply, in order

def test_apply_order_s3_before_write_before_commit():
    b = builder.test_set_stage_1_2()
    cfg, _ = oc.build(b.raw(), oc.now_iso())
    run = FakeRun()
    spy = _CommitSpy()
    with _scratch_yaml_path(), _report('cfgtest-apply') as report_path:
        rc = cli.main(['export', '--apply', '--label', 'cfgtest-apply'], deps=_deps(run=run, raw=b.raw(), commit=spy))
        check('apply exit code', rc, 0)
        check_true('scratch yaml now exists', os.path.isfile(oc.YAML_PATH))
        written = oc.load(oc.YAML_PATH)
        check('written version matches build', written.version, cfg.version)

        kinds = [tuple(c[:3]) if c[0] == 'aws' else tuple(c[:2]) for c in run.calls]
        check('call 1: git fetch', kinds[0], ('git', 'fetch'))
        check('call 2: rev-parse HEAD', kinds[1], ('git', 'rev-parse'))
        check('call 2 target', run.calls[1][2], 'HEAD')
        check('call 3: rev-parse origin/main', run.calls[2][2], 'origin/main')
        check('call 4: git status', kinds[3], ('git', 'status'))
        guard_paths = run.calls[3][run.calls[3].index('--') + 1:]
        check('guard scopes to exactly 2 target paths', len(guard_paths), 2)
        check('guard target 1 is the YAML', guard_paths[0], oc.YAML_PATH)
        check_true("guard target 2 is THIS run's own report path, never the whole runs/ dir",
                   guard_paths[1] != 'tools/ingest/runs' and guard_paths[1].endswith('.json'))
        s3_kinds = kinds[4:]
        check('4 S3 calls (put/get x dev/prod)', len(s3_kinds), 4)
        check_true('put before get for dev', s3_kinds[0] == ('aws', 's3api', 'put-object')
                   and s3_kinds[1] == ('aws', 's3api', 'get-object'))
        check_true('put before get for prod', s3_kinds[2] == ('aws', 's3api', 'put-object')
                   and s3_kinds[3] == ('aws', 's3api', 'get-object'))
        dev_key = _arg_after(run.calls[4], '--key')
        prod_key = _arg_after(run.calls[6], '--key')
        check('dev key', dev_key, f'dev/{oc.S3_LATEST}')
        check('prod key', prod_key, f'prod/{oc.S3_LATEST}')
        check_true('S3 body was actually piped (not empty stdin)', len(run.bucket_state[dev_key]) > 100)

        check('commit_and_push called exactly once', len(spy.calls), 1)
        files, title = spy.calls[0]
        check('commit files', files, [oc.YAML_PATH, os.path.relpath(report_path, cli.ROOT)])
        check_true('commit title names the version', cfg.version in title)

        report = _read_report(report_path)
        check('apply report applied', report['applied'], True)
        check('apply report ok', report['ok'], True)
        check('apply report version', report['version'], cfg.version)


# ---------------------------------------------------- 3. idempotent re-apply

def test_idempotent_second_apply_prints_up_to_date_and_skips_commit():
    """A2 regression: the committed file was built with a deliberately OLD
    `exported_at` (never "now") — `version`/`fingerprint` don't depend on
    it, but the literal dumped TEXT does. The re-check must compare S3
    against the COMMITTED file's own bytes, never a freshly rebuilt dump
    (which would carry a brand-new `exported_at` every single call and
    make an already-matching S3 copy register as "differs" forever)."""
    b = builder.test_set_stage_1_2()
    cfg, _ = oc.build(b.raw(), '2020-01-01T00:00:00Z')
    text = oc.dumps(cfg)
    run = FakeRun()
    spy = _CommitSpy()
    with _scratch_yaml_path() as yaml_path, _report('cfgtest-idem') as report_path:
        with open(os.path.join(cli.ROOT, yaml_path), 'w', encoding='utf-8') as f:
            f.write(text)
        run.bucket_state[f'dev/{oc.S3_LATEST}'] = text
        run.bucket_state[f'prod/{oc.S3_LATEST}'] = text

        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            rc = cli.main(['export', '--apply', '--label', 'cfgtest-idem'],
                           deps=_deps(run=run, raw=b.raw(), commit=spy))
        out = buf.getvalue()
        check('idempotent exit code', rc, 0)
        check('no commit on an unchanged export', len(spy.calls), 0)
        check_true('still re-checks S3 on an unchanged export',
                   any(c[:3] == ['aws', 's3api', 'get-object'] for c in run.calls))
        check_true('never re-guards git on an unchanged export',
                   not any(c[:2] == ['git', 'fetch'] for c in run.calls))
        check_true('an S3 copy that matches the COMMITTED file never false-alarms as "differs"',
                   's3 dev: match' in out and 's3 prod: match' in out)
        check_true('never prints "differs" when nothing actually changed', 'differs' not in out)

        report = _read_report(report_path)
        check('idempotent report state', report['state'], 'unchanged')
        check('idempotent report applied', report['applied'], True)


# -------------------------------------------------------- 4. readback mismatch

def test_readback_mismatch_exits_4_and_leaves_repo_untouched():
    b = builder.test_set_stage_1_2()
    run = FakeRun()
    run.mismatch_keys = {f'dev/{oc.S3_LATEST}'}
    with _scratch_yaml_path(), _report('cfgtest-mismatch') as report_path:
        rc = cli.main(['export', '--apply', '--label', 'cfgtest-mismatch'], deps=_deps(run=run, raw=b.raw()))
        check('readback mismatch exit code', rc, 4)
        check_true('repo file never written on a mismatch', not os.path.isfile(oc.YAML_PATH))
        report = _read_report(report_path)
        check('mismatch report applied', report['applied'], False)
        check('mismatch report ok', report['ok'], False)
        check('mismatch report error', report['error'], 's3 readback mismatch')
        check('mismatch report env', report['env'], 'dev')


def test_s3_upload_failure_exits_4():
    b = builder.test_set_stage_1_2()

    class _FailPutRun(FakeRun):
        def __call__(self, args, input_text=None):
            if args[:3] == ['aws', 's3api', 'put-object']:
                self.calls.append(list(args))
                return _FakeResult(1, stderr='AccessDenied')
            return super().__call__(args, input_text)

    run = _FailPutRun()
    with _scratch_yaml_path(), _report('cfgtest-s3fail') as report_path:
        rc = cli.main(['export', '--apply', '--label', 'cfgtest-s3fail'], deps=_deps(run=run, raw=b.raw()))
        check('s3 put failure exit code', rc, 4)
        check_true('repo file never written on an upload failure', not os.path.isfile(oc.YAML_PATH))
        report = _read_report(report_path)
        check('upload-failure report error', report['error'], 's3 upload failed')


# --------------------------------------------------- 5. a Live error (F3.2)

def test_live_row_error_exits_1_and_writes_no_file():
    """BAD_AI_FIXTURE's Hooks row 3 Subject still says "ai" (2026-10-28
    ruling: that's only ever a warning now, oc:says_ai, never the blocker
    here) but also carries an em dash, which stays an error on a Live row
    (oc:em_dash) -- so the fixture still proves "a Live-row error blocks
    the export and writes nothing" (F3.2) without relying on "ai" text."""
    with _tmpdir() as tmp, _scratch_yaml_path(), _report('cfgtest-badai') as report_path:
        out_path = os.path.join(tmp, 'bad-ai.yaml')
        rc = cli.main(['export', '--fixtures', BAD_AI_FIXTURE, '--out', out_path, '--label', 'cfgtest-badai'],
                       deps=_deps())
        check('bad-ai export exit code', rc, 1)
        check_true('bad-ai export writes no --out file', not os.path.exists(out_path))
        check_true('bad-ai export writes no canonical file', not os.path.isfile(oc.YAML_PATH))
        report = _read_report(report_path)
        check('bad-ai report applied', report['applied'], False)
        check('bad-ai report ok', report['ok'], False)
        check_true('bad-ai report names oc:em_dash', any(e['code'] == 'oc:em_dash' for e in report['errors']))
        check_true('bad-ai report never names oc:says_ai as an error',
                    not any(e['code'] == 'oc:says_ai' for e in report['errors']))


# --------------------------------------------- 6. fixtures + apply refused

def test_fixtures_and_apply_together_is_refused():
    """--fixtures --apply WITHOUT --out is refused: a fixture export has no
    canonical place to write (CONTEXT.md §3.4: "a fixture export never
    reaches S3 or git")."""
    run = FakeRun()
    with _scratch_yaml_path(), _report('cfgtest-fixrefused'):
        rc = cli.main(['export', '--apply', '--fixtures', BAD_AI_FIXTURE], deps=_deps(run=run))
    check('fixtures+apply exit code', rc, 2)
    check('fixtures+apply never shells out', run.calls, [])


def _write_fixture_file(raw: dict, path: str) -> None:
    with open(path, 'w', encoding='utf-8') as f:
        json.dump({a1: raw[name] for name, a1 in oc.RANGES.items()}, f)


def test_fixtures_apply_with_out_writes_only_to_out_and_never_shells_out():
    """--fixtures --apply --out PATH IS allowed: it writes the fixture's
    built YAML to --out and nothing else ever touches S3 or git (the
    "fixture copy never reaches prod" rule) — without this, no mode ever
    actually wrote --out, so F3.2's "writes no file on error" test was
    vacuous (it would have passed even if --out were wired up to nothing)."""
    b = builder.test_set_stage_1_2()
    raw = b.raw()
    cfg, errors = oc.build(raw, oc.now_iso())
    check_true('the fixture used here builds clean', cfg is not None and not any(p.severity == 'error' for p in errors))

    run = FakeRun()
    spy = _CommitSpy()
    with _tmpdir() as tmp:
        fixture_path = os.path.join(tmp, 'good-fixture.json')
        out_path = os.path.join(tmp, 'fixture-apply-out.yaml')
        _write_fixture_file(raw, fixture_path)
        with _scratch_yaml_path(), _report('cfgtest-fixapply') as report_path:
            rc = cli.main(['export', '--fixtures', fixture_path, '--apply', '--out', out_path,
                           '--label', 'cfgtest-fixapply'], deps=_deps(run=run, commit=spy))
            check('fixtures+apply+out exit code', rc, 0)
            check_true('the --out file now exists', os.path.isfile(out_path))
            with open(out_path, encoding='utf-8') as f:
                written = oc.loads(f.read())
            check('written fixture-copy version matches the build', written.version, cfg.version)
            check('fixtures+apply+out never shells out (no S3, no git)', run.calls, [])
            check('fixtures+apply+out never commits', len(spy.calls), 0)
            check_true('the canonical file is never written', not os.path.isfile(oc.YAML_PATH))

            report = _read_report(report_path)
            check('fixture-apply report applied', report['applied'], True)
            check('fixture-apply report ok', report['ok'], True)
            check('fixture-apply report names the --out path', report['fixture_out'], out_path)


def test_export_multi_paragraph_copy_writes_and_reloads_byte_identical():
    """Wave 4a (Luka 2026-10-28), through the CLI: a sheet whose H90
    Example is 3 paragraphs and whose Live magnet 92 Copy is 2 paragraphs
    (raw cells with a trailing space at each line end) exports with 0
    errors; the written file keeps every blank line, reloads byte-identical,
    carries the separate-paragraph frame, and `check` on it is FRESH."""
    raw = builder.test_set_wave_4a().raw()
    run = FakeRun()
    with _tmpdir() as tmp:
        fixture_path = os.path.join(tmp, 'wave-4a-fixture.json')
        out_path = os.path.join(tmp, 'wave-4a-out.yaml')
        _write_fixture_file(raw, fixture_path)
        with _scratch_yaml_path(), _report('cfgtest-paragraphs'):
            buf = io.StringIO()
            with contextlib.redirect_stdout(buf):
                rc = cli.main(['export', '--fixtures', fixture_path, '--apply', '--out', out_path,
                               '--label', 'cfgtest-paragraphs'], deps=_deps(run=run))
            check('multi-paragraph export exit code', rc, 0)
            check('multi-paragraph export never shells out', run.calls, [])
            with open(out_path, encoding='utf-8') as f:
                text = f.read()
            back = oc.loads(text)
            check('written H90 example keeps its 3 paragraphs', back.hook('H90').example, builder.H90_EXAMPLE)
            check('written magnet 92 copy keeps its 2 paragraphs', back.magnet('92').copy, builder.MAGNET_92_COPY)
            check('written frame is the wave-4a frame', back.email_1_frame,
                  'Hi {{first_name}},\n\n{{hook}}\n\n{{magnet}}\n\nBest,\nLuka')
            check('reload then dump is byte-identical to the written file', oc.dumps(back), text)

            buf2 = io.StringIO()
            with contextlib.redirect_stdout(buf2):
                rc2 = cli.main(['check', '--path', out_path], deps=_deps(run=FakeRun(), raw=raw))
            check('check on the multi-paragraph export exit code', rc2, 0)
            check_true(f'check says FRESH ({buf2.getvalue().splitlines()[:1]})',
                       buf2.getvalue().startswith(f'outreach copy: FRESH {back.version}'))


# ------------------------------------------------- 7. the --apply guard (F3.6)

def test_apply_guard_refuses_behind_ahead_and_dirty():
    with _scratch_yaml_path() as yaml_path:
        _apply_guard_cases(yaml_path)


def _apply_guard_cases(yaml_path: str) -> None:
    # behind: local HEAD is an older commit than origin/main
    run = FakeRun()
    run.head, run.origin_main = 'local' + '0' * 35, 'origin' + '1' * 34
    guard = cli._apply_guard(_deps(run=run))
    check_true('behind: refused', guard is not None and guard.startswith('REFUSED:'))
    check_true('behind: names the pull hint', 'git pull --ff-only' in guard)

    # ahead: local HEAD has a commit origin/main doesn't (still HEAD != origin/main)
    run2 = FakeRun()
    run2.head, run2.origin_main = 'ahead' + '2' * 35, 'origin' + '3' * 34
    guard2 = cli._apply_guard(_deps(run=run2))
    check_true('ahead: refused', guard2 is not None and guard2.startswith('REFUSED:'))
    check_true('ahead: names the pull hint', 'git pull --ff-only' in guard2)

    # dirty: HEAD == origin/main, but the guarded paths have uncommitted changes
    run3 = FakeRun()
    run3.head = run3.origin_main = 'clean' + '4' * 35
    run3.dirty = f' M {yaml_path}\n'
    guard3 = cli._apply_guard(_deps(run=run3))
    check_true('dirty: refused', guard3 is not None and guard3.startswith('REFUSED:'))
    check_true('dirty: names the paths', 'dirty' in guard3)

    # the pass case, for contrast: clean and equal never refuses
    run4 = FakeRun()
    run4.head = run4.origin_main = 'clean' + '5' * 35
    check('clean and equal: no refusal', cli._apply_guard(_deps(run=run4)), None)

    # a fetch failure also refuses (never silently assumes "clean")
    run5 = FakeRun()
    run5.fetch_fails = True
    guard5 = cli._apply_guard(_deps(run=run5))
    check_true('fetch failure: refused', guard5 is not None and guard5.startswith('REFUSED:'))


def test_apply_guard_scopes_dirty_check_to_its_2_target_paths_only():
    """CONTEXT.md §3.4: "the 2 target paths clean" means the YAML and THIS
    export's own report, never the whole tools/ingest/runs/ directory —
    every OTHER export (dry run included) leaves its own untracked report
    there, and none of those may ever block this one."""
    run = FakeRun()
    run.head = run.origin_main = 'clean' + '6' * 35
    run.dirty = ('?? tools/ingest/runs/2026-10-26-outreach-copy-other-run.json\n'
                 ' M tools/planner/sheet.py\n')
    guard = cli._apply_guard(_deps(run=run),
                              ['context/strategy/outreach-copy.yaml',
                               'tools/ingest/runs/2026-10-27-outreach-copy-thisrun.json'])
    check('an unrelated dirty file elsewhere never blocks the guard', guard, None)

    run2 = FakeRun()
    run2.head = run2.origin_main = 'clean' + '7' * 35
    run2.dirty = ' M context/strategy/outreach-copy.yaml\n'
    guard2 = cli._apply_guard(_deps(run=run2),
                               ['context/strategy/outreach-copy.yaml',
                                'tools/ingest/runs/2026-10-27-outreach-copy-thisrun.json'])
    check_true('the YAML itself being dirty still refuses', guard2 is not None and guard2.startswith('REFUSED:'))


# ------------------------------------------------------- 8. row_removed (F3.10)

def test_row_removed_detected_at_cli_level():
    prev = builder.SheetBuilder()
    prev.magnet('sales', '90', 'Keep', status='Idea', copy='kept magnet')
    prev.magnet('sales', '77', 'Will be removed', status='Idea', copy='about to vanish')
    prev_cfg, prev_problems = oc.build(prev.raw(), oc.now_iso())
    prev_errors = [p for p in prev_problems if p.severity == 'error']
    check_true('previous fixture builds clean', prev_cfg is not None and not prev_errors)

    new = builder.SheetBuilder()
    new.magnet('sales', '90', 'Keep', status='Idea', copy='kept magnet')
    # magnet 77 is simply gone, never Dropped — the thing oc:row_removed exists to catch.

    with _scratch_yaml_path() as yaml_path, _report('cfgtest-rowrm') as report_path:
        with open(os.path.join(cli.ROOT, yaml_path), 'w', encoding='utf-8') as f:
            f.write(oc.dumps(prev_cfg))

        rc = cli.main(['export', '--label', 'cfgtest-rowrm'], deps=_deps(raw=new.raw()))
        check('row_removed export exit code', rc, 1)
        check_true('previous file left exactly as it was',
                   oc.load(oc.YAML_PATH).version == prev_cfg.version)
        report = _read_report(report_path)
        removed = [e for e in report['errors'] if e['code'] == 'oc:row_removed']
        check_true('oc:row_removed fires once for magnet 77', len(removed) == 1)
        check_true('names magnet 77', '77' in removed[0]['message'])
        check_true('kept magnet 90 is not flagged', not any('90' in e['message'] for e in removed))


# ------------------------------------------------------ 9. check exit codes

def test_check_fresh_stale_error_and_tampered():
    b = builder.test_set_stage_1_2()
    raw = b.raw()
    cfg, _ = oc.build(raw, oc.now_iso())
    with _tmpdir() as tmp, _scratch_yaml_path():
        tmp_path = os.path.join(tmp, 'check-fresh.yaml')
        with open(tmp_path, 'w', encoding='utf-8') as f:
            f.write(oc.dumps(cfg))
        # FRESH: the live sheet (fake client) is exactly what was exported.
        rc = cli.main(['check', '--path', tmp_path], deps=_deps(run=FakeRun(), raw=raw))
        check('check fresh exit code', rc, 0)

        # STALE: the live sheet changed since that export (and origin/main
        # has nothing newer, so this is a real edit, not a behind-checkout).
        raw2 = {k: [list(r) for r in v] for k, v in raw.items()}
        for row in raw2['hooks']:
            if row and str(row[0]).strip() == 'H90':
                row[8] = (row[8] if len(row) > 8 else '') + ' edited'
        rc2 = cli.main(['check', '--path', tmp_path], deps=_deps(run=FakeRun(), raw=raw2))
        check('check stale exit code', rc2, 2)

        # ERROR: a path that doesn't exist.
        rc3 = cli.main(['check', '--path', os.path.join(tmp, 'does-not-exist.yaml')],
                       deps=_deps(run=FakeRun(), raw=raw))
        check('check missing-file exit code', rc3, 1)

        # F3.5, via the CLI: a hand edit of the committed file is tampered.
        tampered_path = tmp_path + '.tampered'
        with open(tmp_path, encoding='utf-8') as f:
            text = f.read()
        with open(tampered_path, 'w', encoding='utf-8') as f:
            f.write(text.replace('Best,', 'Best.', 1))
        rc4 = cli.main(['check', '--path', tampered_path], deps=_deps(run=FakeRun(), raw=raw))
        check('check tampered exit code', rc4, 1)

        # --s3: match on both, then a miss on prod.
        run_match = FakeRun()
        text = oc.dumps(cfg)
        run_match.bucket_state[f'dev/{oc.S3_LATEST}'] = text
        run_match.bucket_state[f'prod/{oc.S3_LATEST}'] = text
        rc5 = cli.main(['check', '--path', tmp_path, '--s3'], deps=_deps(run=run_match, raw=raw))
        check('check --s3 match exit code', rc5, 0)

        run_missing = FakeRun()
        run_missing.bucket_state[f'dev/{oc.S3_LATEST}'] = text
        run_missing.missing_keys = {f'prod/{oc.S3_LATEST}'}
        rc6 = cli.main(['check', '--path', tmp_path, '--s3'], deps=_deps(run=run_missing, raw=raw))
        check('check --s3 missing-prod exit code', rc6, 2)


def test_check_json_output_shape():
    b = builder.test_set_stage_1_2()
    raw = b.raw()
    cfg, _ = oc.build(raw, oc.now_iso())
    with _tmpdir() as tmp, _scratch_yaml_path():
        tmp_path = os.path.join(tmp, 'check-json.yaml')
        json_path = os.path.join(tmp, 'check.json')
        with open(tmp_path, 'w', encoding='utf-8') as f:
            f.write(oc.dumps(cfg))
        rc = cli.main(['check', '--path', tmp_path, '--json', json_path], deps=_deps(run=FakeRun(), raw=raw))
        check('json-mode exit code', rc, 0)
        with open(json_path, encoding='utf-8') as f:
            payload = json.load(f)
        for key in ('status', 'version', 'exported_at', 'fingerprint', 'error_code', 'live_pairs', 'coverage',
                    'live_hooks'):
            check_true(f'--json has key {key!r}', key in payload)
        check('json status', payload['status'], 'fresh')
        check('json version', payload['version'], cfg.version)
        check_true('json live_hooks has signal field', all('signal' in h for h in payload['live_hooks']))


# ---------------------------------------------------- 10. behind-origin (F5.6)

def test_behind_origin_hint_suppresses_stale():
    b_old = builder.test_set_stage_1_2()
    cfg_old, _ = oc.build(b_old.raw(), oc.now_iso())

    b_new = builder.test_set_stage_1_2()
    b_new.hook('sales', 'H98', 'TEST · Newer', subject='s', status='Idea', signal_text='x', levels='L4',
               how_to_write='w', example='x', signal='none')
    raw_new = b_new.raw()
    cfg_new, _ = oc.build(raw_new, oc.now_iso())
    check_true('the two fixtures really do differ', cfg_old.version != cfg_new.version)

    with _scratch_yaml_path() as yaml_path:
        with open(os.path.join(cli.ROOT, yaml_path), 'w', encoding='utf-8') as f:
            f.write(oc.dumps(cfg_old))   # this checkout's canonical file: the OLD export

        run = FakeRun()
        run.show_map[yaml_path] = oc.dumps(cfg_new)   # origin/main already has the NEW export

        # cmd_check with no --path: reads oc.YAML_PATH (now the scratch path),
        # against a live sheet (raw_new) that matches what origin/main already has.
        rc = cli.main(['check'], deps=_deps(run=run, raw=raw_new))
        check('behind-checkout exit code', rc, 2)
        fetch_calls = [c for c in run.calls if c[:2] == ['git', 'fetch']]
        check_true('fetched before deciding', len(fetch_calls) >= 1)


def test_behind_origin_hint_never_crashes_when_local_canonical_file_is_missing():
    """The exact shape of this repo today: nobody has ever run `export
    --apply`, so `oc.YAML_PATH` does not exist locally. If origin/main
    somehow already had a matching export (this checkout just never
    pulled it), `_behind_origin_hint` must say so, never raise."""
    b = builder.test_set_stage_1_2()
    raw = b.raw()
    cfg, _ = oc.build(raw, oc.now_iso())
    with _scratch_yaml_path() as yaml_path:
        check_true('scratch canonical file does not exist', not os.path.isfile(yaml_path))
        run = FakeRun()
        run.show_map[yaml_path] = oc.dumps(cfg)
        hint = cli._behind_origin_hint(_deps(run=run), cfg.fingerprint)
        check_true('a missing local file with a matching origin export is "behind", not a crash',
                   hint is not None and 'git pull --ff-only' in hint)


# ------------------------------- 10b. a frame changed in code (wave 4a, Luka 2026-10-28)

# The email 1 frame before wave 4a: hook and magnet joined in one paragraph.
OLD_FRAME = 'Hi {{first_name}},\n\n{{hook}} {{magnet}}\n\nBest,\nLuka'


def _old_frame_export(cfg: 'oc.OutreachCopy') -> str:
    """`cfg` (built from the sheet today) as a committed export made before
    the frame changed: the same rows and the same sheet fingerprint, the old
    frame, and the version recomputed the way `loads` recomputes it, so the
    file loads (it is not tampered) and only the frame is behind the code."""
    version = 'oc-' + hashlib.sha256(
        oc._version_canon(cfg.hooks, cfg.magnets, cfg.assets, cfg.ticks, OLD_FRAME).encode()).hexdigest()[:10]
    return oc.dumps(replace(cfg, email_1_frame=OLD_FRAME, version=version))


def test_check_old_frame_export_with_unchanged_sheet_is_stale():
    """`check` says STALE and exits 2 exactly when `require_fresh` would
    refuse: an export whose email_1_frame is not the code's EMAIL_1_FRAME
    is stale even though the sheet (and so the fingerprint) never changed.
    The control, the same sheet exported with today's frame, is FRESH."""
    raw = builder.test_set_stage_1_2().raw()
    cfg, _ = oc.build(raw, oc.now_iso())
    check_true('the code frame is the wave-4a frame (else this test proves nothing)', oc.EMAIL_1_FRAME != OLD_FRAME)
    old_text = _old_frame_export(cfg)
    old = oc.loads(old_text)
    check('the old-frame export loads with its own frame', old.email_1_frame, OLD_FRAME)
    check('same sheet: the fingerprint is equal', old.fingerprint, oc.fingerprint(raw))
    with _tmpdir() as tmp, _scratch_yaml_path():
        old_path = os.path.join(tmp, 'old-frame.yaml')
        new_path = os.path.join(tmp, 'new-frame.yaml')
        json_path = os.path.join(tmp, 'check.json')
        with open(old_path, 'w', encoding='utf-8') as f:
            f.write(old_text)
        with open(new_path, 'w', encoding='utf-8') as f:
            f.write(oc.dumps(cfg))

        # require_fresh refuses the old-frame file on this unchanged sheet ...
        try:
            oc.require_fresh(_FakeSheetClient(raw), old_path)
            refused = None
        except oc.ConfigError as e:
            refused = e.code
        check('require_fresh refuses the old-frame export', refused, 'config:stale')

        # ... so check says STALE, exits 2, and its --json says stale.
        run = FakeRun()
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            rc = cli.main(['check', '--path', old_path, '--json', json_path], deps=_deps(run=run, raw=raw))
        out = buf.getvalue()
        check('old-frame check exit code', rc, 2)
        first = out.splitlines()[0] if out else ''
        check_true(f'old-frame check first line is STALE ({first!r})',
                   first.startswith(f'outreach copy: STALE {old.version} '))
        check_true(f'the STALE line names the frame ({first!r})', 'email_1_frame' in first)
        check_true('no FRESH line anywhere', 'FRESH' not in out)
        with open(json_path, encoding='utf-8') as f:
            check('old-frame --json status', json.load(f)['status'], 'stale')

        # The control: today's frame on the same sheet passes both.
        check('require_fresh passes the new-frame export',
              oc.require_fresh(_FakeSheetClient(raw), new_path).version, cfg.version)
        buf2 = io.StringIO()
        with contextlib.redirect_stdout(buf2):
            rc2 = cli.main(['check', '--path', new_path, '--json', json_path], deps=_deps(run=FakeRun(), raw=raw))
        check('new-frame check exit code', rc2, 0)
        check_true('new-frame check first line is FRESH',
                   buf2.getvalue().startswith(f'outreach copy: FRESH {cfg.version}'))
        with open(json_path, encoding='utf-8') as f:
            check('new-frame --json status', json.load(f)['status'], 'fresh')


def test_behind_origin_hint_on_a_frame_only_change():
    """F5.6 on a frame change: local canonical file has the old frame, the
    sheet is unchanged. origin/main holding the re-export (today's frame,
    same fingerprint) means a pull fixes it: the behind hint, no STALE.
    origin/main holding the same old-frame file: a pull would not help, so
    STALE."""
    raw = builder.test_set_stage_1_2().raw()
    cfg, _ = oc.build(raw, oc.now_iso())
    old_text = _old_frame_export(cfg)
    with _scratch_yaml_path() as yaml_path:
        with open(os.path.join(cli.ROOT, yaml_path), 'w', encoding='utf-8') as f:
            f.write(old_text)

        run = FakeRun()
        run.show_map[yaml_path] = oc.dumps(cfg)          # origin/main: re-exported with the new frame
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            rc = cli.main(['check'], deps=_deps(run=run, raw=raw))
        check('frame-only, origin re-exported: exit code', rc, 2)
        check_true(f'frame-only, origin re-exported: the behind hint ({buf.getvalue()[:120]!r})',
                   'git pull --ff-only' in buf.getvalue())
        check_true('frame-only, origin re-exported: no STALE line', 'STALE' not in buf.getvalue())

        run2 = FakeRun()
        run2.show_map[yaml_path] = old_text               # origin/main: the same old-frame file
        buf2 = io.StringIO()
        with contextlib.redirect_stdout(buf2):
            rc2 = cli.main(['check'], deps=_deps(run=run2, raw=raw))
        check('frame-only, origin also old: exit code', rc2, 2)
        check_true(f'frame-only, origin also old: STALE ({buf2.getvalue()[:120]!r})',
                   buf2.getvalue().startswith('outreach copy: STALE '))
        check_true('frame-only, origin also old: no behind hint', 'git pull' not in buf2.getvalue())


def test_export_dry_run_diff_prints_a_frame_change():
    """A re-export whose only change is the frame (code, not sheet) must say
    so in the dry-run diff: no row moved, yet every email 1 changes. The
    control, a committed file already on today's frame, prints no frame
    line."""
    raw = builder.test_set_stage_1_2().raw()
    cfg, _ = oc.build(raw, oc.now_iso())
    for label, committed, want_line in (('old frame committed', _old_frame_export(cfg), True),
                                        ('new frame committed', oc.dumps(cfg), False)):
        with _scratch_yaml_path() as yaml_path, _report('cfgtest-framediff') as report_path:
            with open(os.path.join(cli.ROOT, yaml_path), 'w', encoding='utf-8') as f:
                f.write(committed)
            run = FakeRun()
            buf = io.StringIO()
            with contextlib.redirect_stdout(buf):
                rc = cli.main(['export', '--label', 'cfgtest-framediff'], deps=_deps(run=run, raw=raw))
            out = buf.getvalue()
            check(f'{label}: dry run exit code', rc, 0)
            check(f'{label}: dry run never shells out', run.calls, [])
            frame_lines = [ln for ln in out.splitlines() if 'email_1_frame' in ln]
            if want_line:
                check(f'{label}: one diff line names the frame change', frame_lines,
                      [f'  ~ email_1_frame {OLD_FRAME!r}->{oc.EMAIL_1_FRAME!r}'])
                check_true(f'{label}: the dry run says changed', '(changed)' in out)
                check_true(f'{label}: no row diff (only the frame moved)', not re.search(r'^  [~+-] (hook|magnet|asset) ',
                                                                                        out, re.M))
            else:
                check(f'{label}: no frame line', frame_lines, [])
                check_true(f'{label}: the dry run says unchanged', '(unchanged)' in out)
            check(f'{label}: report state', _read_report(report_path)['state'],
                  'changed' if want_line else 'unchanged')


# --------------------------------------------------------------- 11. show

def test_show_is_offline_and_respects_level_and_version_only():
    b = builder.test_set_stage_1_2()
    cfg, _ = oc.build(b.raw(), oc.now_iso())
    with _tmpdir() as tmp:
        tmp_path = os.path.join(tmp, 'show.yaml')
        with open(tmp_path, 'w', encoding='utf-8') as f:
            f.write(oc.dumps(cfg))
        rc = cli.main(['show', '--path', tmp_path, '--version-only'])
        check('show --version-only exit code', rc, 0)
        rc2 = cli.main(['show', '--path', tmp_path, '--level', 'L1'])
        check('show --level L1 exit code', rc2, 0)
        rc3 = cli.main(['show', '--path', os.path.join(tmp, 'does-not-exist.yaml')])
        check('show missing-file exit code', rc3, 1)


# ------------------------------------------ 13. commit failure exits 3 (A.4)

def test_commit_failure_without_the_word_push_still_exits_3():
    """`batch.commit_and_push` returns 'commit failed: ...' when the COMMIT
    itself fails (a pre-commit hook, say) — that string never contains the
    word 'push'. The old check (`'failed' in result and 'push' in result`)
    missed it and exited 0 with the YAML written locally but never on
    GitHub. A push failure ('committed, push to main failed: ...') still
    exits 3 too, since it also just needs 'failed' anywhere in the result."""
    b = builder.test_set_stage_1_2()

    def _failing_commit(files, title):
        return 'commit failed: pre-commit hook rejected a file'

    run = FakeRun()
    with _scratch_yaml_path(), _report('cfgtest-commitfail') as report_path:
        rc = cli.main(['export', '--apply', '--label', 'cfgtest-commitfail'],
                       deps=_deps(run=run, raw=b.raw(), commit=_failing_commit))
        check('commit-failure exit code', rc, 3)
        check_true('the YAML was still written locally (S3 and the write already succeeded)',
                   os.path.isfile(oc.YAML_PATH))
        _read_report(report_path)   # just proves the report exists and parses


# --------------------------------------- 14. OUTREACH_COPY_PATH env var (A.6)

def test_cli_honors_outreach_copy_path_env_var():
    """`check`/`show` with no `--path`, and `export`'s own previous-version
    / row_removed lookup, must all resolve to `OUTREACH_COPY_PATH` exactly
    the way `outreach_copy.load()` itself does — the CLI must never read
    `oc.YAML_PATH` directly and skip the env var."""
    b = builder.test_set_stage_1_2()
    raw = b.raw()
    cfg, _ = oc.build(raw, oc.now_iso())
    tmp = tempfile.mkdtemp(prefix='oc-cli-test-')
    tmp_path = os.path.join(tmp, 'envpath.yaml')
    with open(tmp_path, 'w', encoding='utf-8') as f:
        f.write(oc.dumps(cfg))
    old_env = os.environ.get('OUTREACH_COPY_PATH')
    os.environ['OUTREACH_COPY_PATH'] = tmp_path
    try:
        rc = cli.main(['show', '--version-only'])
        check('show --version-only via env var (no --path) exit code', rc, 0)

        rc2 = cli.main(['check'], deps=_deps(run=FakeRun(), raw=raw))
        check('check via env var (no --path) exit code', rc2, 0)
    finally:
        if old_env is None:
            os.environ.pop('OUTREACH_COPY_PATH', None)
        else:
            os.environ['OUTREACH_COPY_PATH'] = old_env
        shutil.rmtree(tmp, ignore_errors=True)


# -------------------------------- 15. diff by field + dry-run wording (A.1/A.2)

def test_dry_run_wording_and_diff_names_the_changed_field():
    """Two of the "smaller deviations": the dry-run line says 'upload
    s3://...', never 'upload to s3://...' (CONTEXT.md §3.4's exact text);
    and the diff names the changed FIELD, not only '~ hook H90' with no
    way to tell what moved."""
    b_prev = builder.test_set_stage_1_2()
    raw_prev = b_prev.raw()
    cfg_prev, _ = oc.build(raw_prev, oc.now_iso())

    raw_new = {k: [list(r) for r in v] for k, v in raw_prev.items()}
    for row in raw_new['hooks']:
        if row and str(row[0]).strip() == 'H90':
            row[8] = 'A brand new how-to-write text for H90, long enough to matter.'
    cfg_new, _ = oc.build(raw_new, oc.now_iso())
    check_true('the two fixtures really do differ', cfg_prev.version != cfg_new.version)

    with _scratch_yaml_path() as yaml_path, _report('cfgtest-diffwording') as report_path:
        with open(os.path.join(cli.ROOT, yaml_path), 'w', encoding='utf-8') as f:
            f.write(oc.dumps(cfg_prev))

        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            rc = cli.main(['export', '--label', 'cfgtest-diffwording'], deps=_deps(run=FakeRun(), raw=raw_new))
        out = buf.getvalue()
        check('dry run exit code', rc, 0)
        check_true('says "upload s3://", never "upload to s3://"',
                   'upload s3://' in out and 'upload to s3://' not in out)
        check_true('diff names the changed field (how_to_write), not just "~ hook H90"',
                   'how_to_write changed' in out)
        _read_report(report_path)


# ------------------------------------------- 12. the deploy.sh IAM grep (CFG-3)

def test_deploy_sh_names_outreach_copy_once_ra6_merges():
    """A grep test that `deploy.sh` names `${REPLY_STATE_PREFIX}outreach-copy/*`
    in the GetObject and ListBucket statements (CFG-3's own test list).
    `deploy.sh` is W7's file (RA-6), not ours, and the spec says this check
    'passes after RA-6 merges' — so until that line exists, this prints a
    note and returns rather than failing the suite over someone else's
    not-yet-merged work."""
    path = os.path.join(cli.ROOT, 'tools', 'ingest', 'deploy', 'deploy.sh')
    try:
        with open(path, encoding='utf-8') as f:
            text = f.read()
    except OSError:
        print('  deploy.sh not found; skipped')
        return
    if '${REPLY_STATE_PREFIX}outreach-copy/*' not in text:
        print('  deploy.sh has no outreach-copy IAM line yet (pending W7 RA-6); skipped, not failed')
        return
    # deploy.sh builds its IAM policy document as a quoted shell string, so
    # every JSON quote inside it is backslash-escaped (`\"s3:GetObject\"`,
    # not `"s3:GetObject"`). The reply role also grants a *separate*,
    # standalone GetObject statement for outreach-copy/* (distinct from the
    # array-form `"Action":["s3:GetObject","s3:PutObject"]` statement that
    # covers the other reply-state prefixes), and the outreach-copy prefix
    # sits in the reply role's ListBucket condition, not the unrelated
    # ingest role's. `\\?"` matches the quote whether or not it is escaped.
    # The window must look past the closing `}` of `${REPLY_STATE_PREFIX}`
    # itself (a shell variable, not the JSON statement's end) to the one
    # that actually closes the statement, so it requires outreach-copy/*
    # to show up before that closing brace rather than stopping early.
    get_block = re.search(
        r'\\?"Action\\?"\s*:\s*\\?"s3:GetObject\\?"[\s\S]{0,300}?outreach-copy/\*[\s\S]{0,80}?\}',
        text)
    list_block = re.search(
        r'\\?"Action\\?"\s*:\s*\\?"s3:ListBucket\\?"[\s\S]{0,700}?outreach-copy/\*[\s\S]{0,60}?\}\}',
        text)
    check_true('GetObject statement names outreach-copy/*',
               bool(get_block) and 'outreach-copy/*' in get_block.group(0))
    check_true('ListBucket condition names outreach-copy/*',
               bool(list_block) and 'outreach-copy/*' in list_block.group(0))


# --------------------------------------- 16. default_client() (W1/W2 contract)

def test_default_client_lazily_binds_the_outreach_copy_sheet():
    """CONTEXT.md §4.2's settled cross-worker contract: W2's `pick.py`
    calls `outreach_copy.require_fresh(outreach_copy_cli.default_client())`
    before any `--apply`. `tools.planner` must never be imported until
    this function actually runs — proven here with a FAKE
    `tools.planner.sheet` module injected into `sys.modules`, so this test
    never imports the real planner package, never shells out to
    `~/bin/gsheets`, and would fail loudly if `default_client` ever moved
    the import to module scope."""
    calls: list = []

    class _FakeGsheetsCLI:
        def __init__(self, sheet_id=None, dry_run=None):
            calls.append({'sheet_id': sheet_id, 'dry_run': dry_run})
            self.sheet_id = sheet_id
            self.dry_run = dry_run

    fake_sheet_mod = types.ModuleType('tools.planner.sheet')
    fake_sheet_mod.GsheetsCLI = _FakeGsheetsCLI
    fake_planner_pkg = types.ModuleType('tools.planner')
    fake_planner_pkg.sheet = fake_sheet_mod

    old_planner = sys.modules.get('tools.planner')
    old_sheet = sys.modules.get('tools.planner.sheet')
    sys.modules['tools.planner'] = fake_planner_pkg
    sys.modules['tools.planner.sheet'] = fake_sheet_mod
    try:
        check_true('default_client exists and is callable', callable(cli.default_client))
        client = cli.default_client()
        check_true('default_client returns the (fake) GsheetsCLI', isinstance(client, _FakeGsheetsCLI))
        check('default_client binds the Outreach Copy sheet id', client.sheet_id, oc.SHEET_ID)
        check('default_client is read-only (dry_run=True)', client.dry_run, True)
        check('GsheetsCLI constructed exactly once', len(calls), 1)
    finally:
        if old_planner is None:
            sys.modules.pop('tools.planner', None)
        else:
            sys.modules['tools.planner'] = old_planner
        if old_sheet is None:
            sys.modules.pop('tools.planner.sheet', None)
        else:
            sys.modules['tools.planner.sheet'] = old_sheet


def test_scratch_yaml_path_ignores_ambient_outreach_copy_path_env_var():
    """A1/F5 isolation bug: `_canonical_path()` checks `OUTREACH_COPY_PATH`
    BEFORE `oc.YAML_PATH`, so if that env var happened to be set in the
    ambient environment, `_scratch_yaml_path()` patching `oc.YAML_PATH`
    would be silently bypassed by every other test in this file — and,
    worse, could make a test write INTO whatever real file that env var
    names. Proven directly here, with the env var deliberately set to a
    decoy path for the duration."""
    decoy_dir = tempfile.mkdtemp(prefix='oc-cli-test-decoy-')
    decoy_path = os.path.join(decoy_dir, 'decoy-outreach-copy.yaml')
    old_env = os.environ.get('OUTREACH_COPY_PATH')
    os.environ['OUTREACH_COPY_PATH'] = decoy_path
    try:
        with _scratch_yaml_path() as yaml_path:
            check('the env var is cleared for the duration of the scratch block',
                  os.environ.get('OUTREACH_COPY_PATH'), None)
            check('_canonical_path() resolves to the patched YAML_PATH, never the decoy',
                  cli._canonical_path(), yaml_path)
            check_true('the decoy path is never touched', not os.path.isfile(decoy_path))
        check('the env var is restored exactly as it was found after the block',
              os.environ.get('OUTREACH_COPY_PATH'), decoy_path)
    finally:
        if old_env is None:
            os.environ.pop('OUTREACH_COPY_PATH', None)
        else:
            os.environ['OUTREACH_COPY_PATH'] = old_env
        shutil.rmtree(decoy_dir, ignore_errors=True)


FAILURE_TESTS = (
    test_dry_run_writes_nothing_and_calls_no_git_or_aws,
    test_apply_order_s3_before_write_before_commit,
    test_idempotent_second_apply_prints_up_to_date_and_skips_commit,
    test_readback_mismatch_exits_4_and_leaves_repo_untouched,
    test_s3_upload_failure_exits_4,
    test_live_row_error_exits_1_and_writes_no_file,
    test_fixtures_and_apply_together_is_refused,
    test_fixtures_apply_with_out_writes_only_to_out_and_never_shells_out,
    test_apply_guard_refuses_behind_ahead_and_dirty,
    test_apply_guard_scopes_dirty_check_to_its_2_target_paths_only,
    test_row_removed_detected_at_cli_level,
    test_check_fresh_stale_error_and_tampered,
    test_check_json_output_shape,
    test_behind_origin_hint_suppresses_stale,
    test_behind_origin_hint_never_crashes_when_local_canonical_file_is_missing,
    test_show_is_offline_and_respects_level_and_version_only,
    test_commit_failure_without_the_word_push_still_exits_3,
    test_cli_honors_outreach_copy_path_env_var,
    test_dry_run_wording_and_diff_names_the_changed_field,
    test_deploy_sh_names_outreach_copy_once_ra6_merges,
    test_default_client_lazily_binds_the_outreach_copy_sheet,
    test_scratch_yaml_path_ignores_ambient_outreach_copy_path_env_var,
    test_export_multi_paragraph_copy_writes_and_reloads_byte_identical,
    test_check_old_frame_export_with_unchanged_sheet_is_stale,
    test_behind_origin_hint_on_a_frame_only_change,
    test_export_dry_run_diff_prints_a_frame_change,
)


# ------------------------------------------------------ suite-wide isolation

def _is_real_yaml(p: str | None) -> bool:
    if not p:
        return False
    return REAL_YAML_ABS in (os.path.realpath(p), os.path.realpath(os.path.join(cli.ROOT, p)))


def _sha(path: str) -> str | None:
    try:
        with open(path, 'rb') as f:
            return hashlib.sha256(f.read()).hexdigest()
    except OSError:
        return None


def _real_runs_files() -> set:
    """Only this suite's own report names: another suite's leak is that
    suite's failure, never this one's."""
    try:
        return {n for n in os.listdir(REAL_RUNS_DIR) if '-outreach-copy-' in n}
    except OSError:
        return set()


@contextlib.contextmanager
def _suite_isolation(current: list):
    """The net under every test's own `_scratch_yaml_path` / `_report`.
    Spies on the two places the CLI resolves the committed YAML
    (`cli._canonical_path`, `oc.load`) and records any test that still
    resolves the REAL repo file, whether or not that file exists today (a
    test that forgets `_scratch_yaml_path` fails here on every checkout,
    not only once a real export lands). Points `cli.RUNS_DIR` at a suite
    temp dir, so a test that forgets `_report` still never writes the real
    runs dir. Yields a list that holds every leak once the block exits."""
    leaks: list = []
    real_canonical, real_load = cli._canonical_path, oc.load
    old_runs = cli.RUNS_DIR
    yaml_sha = _sha(REAL_YAML_ABS)
    runs_before = _real_runs_files()

    def spy_canonical():
        p = real_canonical()
        if _is_real_yaml(p):
            leaks.append(f'{current[0]}: resolved the REAL committed YAML via _canonical_path() ({p}); '
                         f'wrap the test in _scratch_yaml_path()')
        return p

    def spy_load(path=None):
        p = path or os.environ.get('OUTREACH_COPY_PATH') or oc.YAML_PATH
        if _is_real_yaml(p):
            leaks.append(f'{current[0]}: read the REAL committed YAML via oc.load() ({p}); '
                         f'wrap the test in _scratch_yaml_path()')
        return real_load(path)

    with _tmpdir('oc-cli-test-suite-runs-') as suite_runs:
        cli._canonical_path, oc.load, cli.RUNS_DIR = spy_canonical, spy_load, suite_runs
        try:
            yield leaks
        finally:
            cli._canonical_path, oc.load, cli.RUNS_DIR = real_canonical, real_load, old_runs
            stray = sorted(os.listdir(suite_runs))
            if stray:
                leaks.append(f'a test wrote a run report outside its own _report() block: {stray}')
    if _sha(REAL_YAML_ABS) != yaml_sha:
        leaks.append(f'the REAL committed YAML changed during the suite: {REAL_YAML_ABS}')
    new_runs = sorted(_real_runs_files() - runs_before)
    if new_runs:
        leaks.append(f'a test wrote to the REAL tools/ingest/runs/: {new_runs}')


def main() -> int:
    current = ['(suite)']
    with _suite_isolation(current) as leaks:
        for fn in FAILURE_TESTS:
            current[0] = fn.__name__
            try:
                fn()
            except Exception as e:   # one crash is a labeled FAIL, never a suite crash
                FAILURES.append(f'{fn.__name__}: crashed: {type(e).__name__}: {e}')
    FAILURES.extend(leaks)
    if FAILURES:
        print(f'{len(FAILURES)} FAILED\n')
        for f in FAILURES:
            print(f'  - {f}\n')
        return 1
    print('all outreach_copy_cli tests passed')
    return 0


if __name__ == '__main__':
    sys.exit(main())
