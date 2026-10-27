"""
`python3 -m tools.ingest.outreach_copy export|check|show` — the Outreach
Copy CLI (CFG-3, `loops/sales-hook-magnet/CONTEXT.md` §3.4). `export` reads
the sheet, validates it with `outreach_copy.build()`, and on success writes
`context/strategy/outreach-copy.yaml` plus (with `--apply`) the two S3
copies and a git commit; `check` tells a batch whether the committed file
is still fresh against the live sheet; `show` reads the committed file
offline.

Every external effect goes through one swappable seam, `Deps` (`_real_deps`
builds the real one; tests build a fake one, so nothing here ever shells
out, hits the network, or touches git/S3/Sheets in a test run). stdlib
only, relative imports only — the same Lambda-safety rule as
`outreach_copy.py`, since this file ships in the same `tools/ingest` zip.
"""
from __future__ import annotations

import argparse
import hashlib
import importlib.util
import json
import os
import subprocess
import sys
from dataclasses import dataclass

from . import outreach_copy as oc

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, '..', '..'))
CURSOR_BATCH_PY = os.path.join(ROOT, 'context', 'process', 'workflows', 'batch-cursor', 'batch.py')
GSHEETS_BIN = os.environ.get('GSHEETS_BIN') or os.path.expanduser('~/bin/gsheets')

# The 2 paths `--apply`'s guard requires clean before it writes anything
# (CONTEXT.md §3.4 F3/F5.6; A28): the committed YAML itself, and the run
# report directory the export's own report lands in.
GUARD_PATHS = (oc.YAML_PATH, 'tools/ingest/runs')


# ------------------------------------------------------------------- deps

@dataclass
class Deps:
    """Everything that touches a live system, in one swappable bundle.
    `run` is the one subprocess seam for `git` and `aws` — a test replaces
    it with a fake and nothing here ever shells out for real. `run` takes
    `(args, input_text=None)`; `input_text` is piped to the child's stdin,
    which the S3 upload needs for `aws s3api put-object --body -`."""
    run: callable
    sheet_client: object = None    # `.get(a1) -> rows`; None when --fixtures is used
    commit_and_push: callable = None   # (files, title) -> str
    bucket: callable = None            # () -> str


class _Result:
    __slots__ = ('returncode', 'stdout', 'stderr')

    def __init__(self, returncode=0, stdout='', stderr=''):
        self.returncode = returncode
        self.stdout = stdout
        self.stderr = stderr


def _real_run(args: list, input_text: str | None = None) -> _Result:
    p = subprocess.run(args, cwd=ROOT, capture_output=True, text=True, timeout=120, input=input_text)
    return _Result(p.returncode, p.stdout, p.stderr)


class _GsheetsClient:
    """Shells out to `~/bin/gsheets get <sheet_id> <range>` (never the
    Sheets MCP, never a personal token — `gsheets-crm-helper` memory). The
    only sheet-read path in this file; `export --fixtures` never builds
    one at all."""

    def __init__(self, run, binary=GSHEETS_BIN, sheet_id=oc.SHEET_ID):
        self._run = run
        self.binary = binary
        self.sheet_id = sheet_id

    def get(self, a1: str) -> list:
        r = self._run([self.binary, 'get', self.sheet_id, a1])
        if r.returncode != 0:
            raise RuntimeError((r.stderr or 'gsheets get failed').splitlines()[0] if r.stderr else 'gsheets get failed')
        return json.loads(r.stdout)


def _real_bucket(run) -> str:
    env_bucket = os.environ.get('INGEST_BUCKET')
    if env_bucket:
        return env_bucket
    r = run(['aws', 'sts', 'get-caller-identity', '--query', 'Account', '--output', 'text'])
    return 'gtm-hub-ingest-' + r.stdout.strip()


def _real_commit_and_push(run, files: list, title: str) -> str:
    """Loads `batch-cursor/batch.py` by path (a script, not a package) and
    calls its `commit_and_push` — the same `git_mod()` pattern
    `context/process/workflows/batch/pick.py:111` uses, so a pick and an
    export commit exactly the same way."""
    spec = importlib.util.spec_from_file_location('batch_cursor_batch_for_oc', CURSOR_BATCH_PY)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod.commit_and_push(files, title, push=True, target='main')


def real_deps() -> Deps:
    return Deps(run=_real_run, sheet_client=_GsheetsClient(_real_run),
                commit_and_push=lambda files, title: _real_commit_and_push(_real_run, files, title),
                bucket=lambda: _real_bucket(_real_run))


# ------------------------------------------------------------------ fixtures

def _load_fixture_raw(path: str) -> dict:
    """`path` is a single FixtureSheet-format JSON file (`{"<A1 range>":
    rows}`) or a directory of them (merged, `tools/planner/sheet.py
    FixtureSheet.from_dir`'s rule: two files naming the same range is an
    error, never a silent shadow)."""
    if os.path.isdir(path):
        merged: dict = {}
        for name in sorted(os.listdir(path)):
            if not name.endswith('.json'):
                continue
            with open(os.path.join(path, name), encoding='utf-8') as f:
                doc = json.load(f)
            collisions = set(doc) & set(merged)
            if collisions:
                raise RuntimeError(f'{name}: range(s) {sorted(collisions)} already defined by another fixture file')
            merged.update(doc)
    else:
        with open(path, encoding='utf-8') as f:
            merged = json.load(f)
    missing = [a1 for a1 in oc.RANGES.values() if a1 not in merged]
    if missing:
        raise RuntimeError(f'fixture {path!r} is missing range(s): {missing}')
    return {name: merged[a1] for name, a1 in oc.RANGES.items()}


# --------------------------------------------------------------- reports

def _write_report(label: str, kind: str, payload: dict) -> str:
    runs_dir = os.path.join(ROOT, 'tools', 'ingest', 'runs')
    os.makedirs(runs_dir, exist_ok=True)
    date = payload.get('exported_at', oc.now_iso())[:10]
    path = os.path.join(runs_dir, f'{date}-outreach-copy-{label}.json')
    n = 2
    while os.path.exists(path):
        path = os.path.join(runs_dir, f'{date}-outreach-copy-{label}-{n}.json')
        n += 1
    with open(path, 'w', encoding='utf-8') as f:
        json.dump({'report': payload}, f, ensure_ascii=False, indent=1, sort_keys=True)
        f.write('\n')
    return path


def _problem_table(problems) -> str:
    lines = ['tab\trow\tcolumn\tseverity\tcode\tmessage\tfix']
    for p in problems:
        if p.severity != 'error':
            continue
        fix = _FIX_TEXT.get(p.code, 'fix the cell named above')
        lines.append(f'{p.tab}\t{p.row or ""}\t{p.column or ""}\t{p.severity}\t{p.code}\t{p.message}\t{fix}')
    return '\n'.join(lines)


_FIX_TEXT = {
    'oc:says_ai': 'remove "ai" / "a.i." from the text',
    'oc:em_dash': 'replace the em or en dash with a comma or period',
    'oc:row_removed': 'put the row back with Status Dropped (never delete a row: leads already sent it still need it)',
    'oc:header_missing': 'add the missing column, appended after the last existing one',
    'oc:header_repeated': 'remove the duplicate column',
}


# -------------------------------------------------------- row_removed (F3.10)

def _row_removed_problems(previous: 'oc.OutreachCopy | None', cfg: 'oc.OutreachCopy') -> list:
    if previous is None:
        return []
    problems = []
    for kind, prev_map, new_map, tab in (
        ('hook', previous.hooks, cfg.hooks, 'Hooks'),
        ('magnet', previous.magnets, cfg.magnets, 'Lead magnets'),
        ('asset', previous.assets, cfg.assets, 'Follow-up assets'),
    ):
        for row_id in prev_map:
            if row_id not in new_map:
                problems.append(oc.Problem('error', 'oc:row_removed', tab, None, '#',
                                            f'{kind} {row_id} is in the committed YAML but missing from the sheet'))
    return problems


# ------------------------------------------------------------------- export

def cmd_export(args, deps: Deps) -> int:
    if args.fixtures and args.apply:
        print('REFUSED: --apply never runs against --fixtures (fixtures never touch S3 or git)')
        return 2

    if args.fixtures:
        try:
            raw = _load_fixture_raw(args.fixtures)
        except Exception as e:
            print(f'ERROR config:sheet_unreadable: {e}')
            return 1
    else:
        try:
            raw = oc.read_sheet(deps.sheet_client)
        except Exception as e:
            print(f'ERROR config:sheet_unreadable: {e}')
            return 1

    exported_at = oc.now_iso()
    cfg, problems = oc.build(raw, exported_at)

    previous = None
    yaml_path = args.out or oc.YAML_PATH
    if os.path.isfile(oc.YAML_PATH):
        try:
            previous = oc.load(oc.YAML_PATH)
        except oc.ConfigError:
            previous = None   # a broken committed file never blocks a fresh export

    if cfg is not None:
        problems = problems + _row_removed_problems(previous, cfg)
        if any(p.severity == 'error' for p in problems):
            cfg = None

    label = args.label or 'manual'
    if cfg is None:
        print(_problem_table(problems))
        _write_report(label, 'export', {'applied': False, 'ok': False, 'started': exported_at,
                                         'errors': [p.__dict__ for p in problems if p.severity == 'error']})
        return 1

    live_hooks = [h for h in cfg.hooks.values() if h.live]
    live_magnets = [m for m in cfg.magnets.values() if m.live]
    counts = {s: sum(1 for h in cfg.hooks.values() if h.status == s) for s in ('idea', 'live', 'dropped')}
    mcounts = {s: sum(1 for m in cfg.magnets.values() if m.status == s) for s in ('idea', 'live', 'dropped')}
    pairs = cfg.live_pairs()
    print(f'outreach copy {cfg.version} · sales hooks {len(cfg.hooks)} '
          f'(live {counts["live"]} · idea {counts["idea"]} · dropped {counts["dropped"]}) · '
          f'sales magnets {len(cfg.magnets)} '
          f'(live {mcounts["live"]} · idea {mcounts["idea"]} · dropped {mcounts["dropped"]}) · '
          f'ticks {len(cfg.ticks)} · live pairs {len(pairs)}')
    print(f'live: {len(live_hooks)} hooks · {len(live_magnets)} magnets')
    for p in pairs:
        print(f'  {p.key} · levels {",".join(p.levels)}{" (always)" if p.always else ""}')
    for m in live_magnets:
        print(f'  {m.id} assets: {",".join(m.assets) if m.assets else "(none)"}')
    cov = cfg.coverage()
    print('coverage: ' + ' · '.join(f'{lvl} {"ok" if cov[lvl]["always"] else "GAP"}' for lvl in oc.LEVELS))
    for p in problems:
        if p.severity == 'warning':
            print(f'  {p}')
    if previous is not None:
        _print_diff(previous, cfg)

    new_text = oc.dumps(cfg)
    if previous is not None and previous.version == cfg.version and previous.fingerprint == cfg.fingerprint:
        same_state = 'unchanged'
    elif previous is None:
        same_state = 'new'
    else:
        same_state = 'changed'

    if not args.apply:
        bucket = '<bucket>'
        print(f'DRY RUN: would write {yaml_path} ({same_state}) and upload '
              f'to s3://{bucket}/{{dev,prod}}/{oc.S3_LATEST}')
        _write_report(label, 'export', {'applied': False, 'ok': True, 'started': exported_at, 'version': cfg.version,
                                         'state': same_state})
        return 0

    if same_state == 'unchanged':
        # Still re-check S3 before declaring it settled.
        s3_lines = _s3_check(deps, new_text)
        print(f'up to date ({cfg.version}): nothing written')
        for line in s3_lines:
            print(line)
        _write_report(label, 'export', {'applied': True, 'ok': True, 'started': exported_at, 'version': cfg.version,
                                         'state': 'unchanged'})
        return 0

    guard = _apply_guard(deps)
    if guard:
        print(guard)
        _write_report(label, 'export', {'applied': False, 'ok': False, 'started': exported_at, 'refused': guard})
        return 2

    bucket = deps.bucket()
    for env in ('dev', 'prod'):
        key = f'{env}/{oc.S3_LATEST}'
        put = deps.run(['aws', 's3api', 'put-object', '--bucket', bucket, '--key', key,
                         '--body', '-', '--content-type', 'application/yaml'], input_text=new_text)
        if put.returncode != 0:
            print(f'!!! S3 upload failed ({env}): {put.stderr.strip()[:300]}')
            _write_report(label, 'export', {'applied': False, 'ok': False, 'started': exported_at,
                                             'error': 's3 upload failed', 'env': env})
            return 4
        got = deps.run(['aws', 's3api', 'get-object', '--bucket', bucket, '--key', key, '-'])
        if got.returncode != 0 or hashlib.sha256(got.stdout.encode()).hexdigest() != hashlib.sha256(new_text.encode()).hexdigest():
            print(f'!!! S3 read-back mismatch ({env}): the repo file is untouched')
            _write_report(label, 'export', {'applied': False, 'ok': False, 'started': exported_at,
                                             'error': 's3 readback mismatch', 'env': env})
            return 4

    tmp_path = oc.YAML_PATH + '.tmp'
    abs_tmp = os.path.join(ROOT, tmp_path)
    abs_final = os.path.join(ROOT, oc.YAML_PATH)
    with open(abs_tmp, 'w', encoding='utf-8') as f:
        f.write(new_text)
    os.replace(abs_tmp, abs_final)
    reloaded = oc.load(oc.YAML_PATH)   # re-load: catches any writer/loader mismatch before it ever ships
    if reloaded.version != cfg.version:
        print('!!! OUTREACH COPY WRITE VERIFICATION FAILED (re-load gave a different version)')
        return 4

    report_path = _write_report(label, 'export', {'applied': True, 'ok': True, 'started': exported_at,
                                                    'version': cfg.version, 'state': same_state})
    result = deps.commit_and_push([oc.YAML_PATH, os.path.relpath(report_path, ROOT)],
                                   f'outreach copy export {cfg.version}')
    if 'failed' in result and 'push' in result:
        print(f'!!! OUTREACH COPY NOT ON GITHUB: {result}')
        return 3
    print(result)
    return 0


def _print_diff(previous: 'oc.OutreachCopy', cfg: 'oc.OutreachCopy') -> None:
    for kind, prev_map, new_map in (('hook', previous.hooks, cfg.hooks), ('magnet', previous.magnets, cfg.magnets)):
        for row_id in sorted(set(prev_map) | set(new_map), key=oc._id_num):
            old, new = prev_map.get(row_id), new_map.get(row_id)
            if old is None:
                print(f'  + {kind} {row_id}')
            elif new is None:
                print(f'  - {kind} {row_id}')
            elif old != new:
                print(f'  ~ {kind} {row_id}')


def _s3_check(deps: Deps, text: str) -> list:
    bucket = deps.bucket()
    want = hashlib.sha256(text.encode()).hexdigest()
    lines = []
    for env in ('dev', 'prod'):
        got = deps.run(['aws', 's3api', 'get-object', '--bucket', bucket, '--key', f'{env}/{oc.S3_LATEST}', '-'])
        if got.returncode != 0:
            lines.append(f's3 {env}: missing')
        elif hashlib.sha256(got.stdout.encode()).hexdigest() == want:
            lines.append(f's3 {env}: match')
        else:
            lines.append(f's3 {env}: differs')
    return lines


def _apply_guard(deps: Deps) -> str | None:
    fetch = deps.run(['git', 'fetch', '-q', 'origin'])
    if fetch.returncode != 0:
        return f'REFUSED: git fetch origin failed: {fetch.stderr.strip()[:200]}'
    head = deps.run(['git', 'rev-parse', 'HEAD']).stdout.strip()
    origin_main = deps.run(['git', 'rev-parse', 'origin/main']).stdout.strip()
    if head != origin_main:
        return f'REFUSED: HEAD ({head[:10]}) is not origin/main ({origin_main[:10]}): git pull --ff-only'
    dirty = deps.run(['git', 'status', '--porcelain', '--'] + list(GUARD_PATHS)).stdout.strip()
    if dirty:
        return f'REFUSED: target path(s) are dirty: git pull --ff-only (or commit first)\n{dirty}'
    return None


# -------------------------------------------------------------------- check

def cmd_check(args, deps: Deps) -> int:
    path = args.path or oc.YAML_PATH
    try:
        cfg = oc.load(path)
    except oc.ConfigError as e:
        print(f'outreach copy: ERROR {e.code}: {e.detail}')
        _write_json(args.json, {'status': 'error', 'error_code': e.code})
        return 1

    try:
        raw = oc.read_sheet(deps.sheet_client)
    except Exception as e:
        print(f'outreach copy: ERROR config:sheet_unreadable: {e}')
        _write_json(args.json, {'status': 'error', 'error_code': 'config:sheet_unreadable'})
        return 1

    fp = oc.fingerprint(raw)
    exit_code = 0
    if fp != cfg.fingerprint:
        behind_hint = _behind_origin_hint(deps, fp)
        if behind_hint:
            print(behind_hint)
            _write_json(args.json, {'status': 'behind', 'version': cfg.version})
            return 2
        print(f'outreach copy: STALE {cfg.version} (sheet fingerprint differs from the committed export)')
        exit_code = 2
    else:
        print(f'outreach copy: FRESH {cfg.version} (exported {cfg.exported_at})')

    pairs = cfg.live_pairs()
    cov = cfg.coverage()
    print(f'live sales pairs: {len(pairs)} ({", ".join(p.key for p in pairs)})')
    print('coverage: ' + ' · '.join(f'{lvl} {"ok" if cov[lvl]["always"] else "GAP"}' for lvl in oc.LEVELS))

    if args.s3:
        text = oc.dumps(cfg)
        for line in _s3_check(deps, text):
            print(line)
            if 'match' not in line:
                exit_code = 2

    _write_json(args.json, {
        'status': 'fresh' if fp == cfg.fingerprint else 'stale', 'version': cfg.version,
        'exported_at': cfg.exported_at, 'fingerprint': cfg.fingerprint, 'error_code': None,
        'live_pairs': [p.key for p in pairs], 'coverage': cov,
        'live_hooks': [{'id': h.id, 'signal': h.signal} for h in cfg.hooks.values() if h.live],
    })
    return exit_code


def _behind_origin_hint(deps: Deps, live_fingerprint: str) -> str | None:
    """F5.6: before STALE, check whether origin/main already holds a newer
    export than the local checkout. Uses the canonical `oc.YAML_PATH`
    (never `--path`) on both sides: this is a "is my checkout behind"
    signal, independent of whatever file `check --path` was asked about.
    A local canonical file that is missing or broken (`config:missing` /
    `config:tampered`) counts as behind too, rather than crashing this
    check — that is exactly the shape of "origin has an export this
    checkout never pulled"."""
    deps.run(['git', 'fetch', '-q', 'origin'])
    shown = deps.run(['git', 'show', f'origin/main:{oc.YAML_PATH}'])
    if shown.returncode != 0 or not shown.stdout.strip():
        return None
    try:
        origin_cfg = oc.loads(shown.stdout)
    except oc.ConfigError:
        return None
    if origin_cfg.fingerprint != live_fingerprint:
        return None
    try:
        local_cfg = oc.load(oc.YAML_PATH)
    except oc.ConfigError:
        return 'your checkout is behind origin/main: git pull --ff-only'
    if origin_cfg.version != local_cfg.version:
        return 'your checkout is behind origin/main: git pull --ff-only'
    return None


def _write_json(path: str | None, payload: dict) -> None:
    if not path:
        return
    with open(path, 'w', encoding='utf-8') as f:
        json.dump(payload, f, ensure_ascii=False, indent=1, sort_keys=True, default=str)
        f.write('\n')


# --------------------------------------------------------------------- show

def cmd_show(args) -> int:
    path = args.path or oc.YAML_PATH
    try:
        cfg = oc.load(path)
    except oc.ConfigError as e:
        print(f'ERROR {e.code}: {e.detail}')
        return 1
    if args.version_only:
        print(cfg.version)
        return 0
    pairs = cfg.live_pairs(args.level)
    print(f'outreach copy {cfg.version} (exported {cfg.exported_at})')
    for p in pairs:
        print(f'{p.key} · levels {",".join(p.levels)}{" (always)" if p.always else ""}')
    if args.level:
        cov = cfg.coverage().get(args.level, {})
        print(f'coverage {args.level}: always {cov.get("always")} · with_facts {cov.get("with_facts")}')
    return 0


# -------------------------------------------------------------------- main

def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog='outreach_copy')
    sub = p.add_subparsers(dest='cmd', required=True)

    pe = sub.add_parser('export')
    pe.add_argument('--apply', action='store_true')
    pe.add_argument('--label', default=None)
    pe.add_argument('--fixtures', default=None)
    pe.add_argument('--out', default=None)

    pc = sub.add_parser('check')
    pc.add_argument('--path', default=None)
    pc.add_argument('--s3', action='store_true')
    pc.add_argument('--json', default=None)

    ps = sub.add_parser('show')
    ps.add_argument('--path', default=None)
    ps.add_argument('--level', default=None)
    ps.add_argument('--version-only', action='store_true')
    return p


def main(argv=None, deps: Deps | None = None) -> int:
    args = build_parser().parse_args(argv)
    if args.cmd == 'show':
        return cmd_show(args)
    deps = deps or real_deps()
    if args.cmd == 'export':
        return cmd_export(args, deps)
    if args.cmd == 'check':
        return cmd_check(args, deps)
    return 2


if __name__ == '__main__':
    sys.exit(main())
