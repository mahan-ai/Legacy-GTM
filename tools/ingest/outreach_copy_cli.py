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
import tempfile
from dataclasses import dataclass

from . import outreach_copy as oc

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, '..', '..'))
CURSOR_BATCH_PY = os.path.join(ROOT, 'context', 'process', 'workflows', 'batch-cursor', 'batch.py')
GSHEETS_BIN = os.environ.get('GSHEETS_BIN') or os.path.expanduser('~/bin/gsheets')
# Where every export run report lands. One module-level seam (the same shape
# as `report.RUNS_DIR`, `test_run_isolation.py`): a test swaps it for a temp
# dir so a test run never leaves a report in the real, committed-evidence
# `tools/ingest/runs/`. Real runs never touch it.
RUNS_DIR = os.path.join(ROOT, 'tools', 'ingest', 'runs')


def _canonical_path() -> str:
    """The committed YAML's real path: `--path`-independent, the same
    precedence `outreach_copy.load()` itself uses (CONTEXT.md §3.1 "env
    OUTREACH_COPY_PATH overrides"). Every place in this file that used to
    read `oc.YAML_PATH` directly goes through this instead, so the CLI
    and the module it wraps always agree on which file is canonical."""
    return os.environ.get('OUTREACH_COPY_PATH') or oc.YAML_PATH


# ------------------------------------------------------------------- deps

@dataclass
class Deps:
    """Everything that touches a live system, in one swappable bundle.
    `run` is the one subprocess seam for `git` and `aws` — a test replaces
    it with a fake and nothing here ever shells out for real."""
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


def default_client():
    """The one client every OTHER module gets when it needs a live, read-
    only Outreach Copy sheet client — the settled cross-worker contract
    (CONTEXT.md §4.2, W1 row): W2's `pick.py` calls
    `outreach_copy.require_fresh(outreach_copy_cli.default_client())`
    before any `--apply`. `tools.planner.sheet` is imported lazily, here,
    never at module load time — this file ships in the Lambda zip
    alongside `outreach_copy.py` and must stay import-light; only a
    caller that already depends on `tools.planner` (the planner itself,
    never the Lambda) ever actually calls this function. Always
    `dry_run=True`: this client only ever reads the sheet (`require_fresh`
    calls `.get`), it never writes it."""
    from tools.planner import sheet
    return sheet.GsheetsCLI(sheet_id=oc.SHEET_ID, dry_run=True)


# ------------------------------------------------------------- local vocab

# CONTEXT.md §3.12: reserved outreach_copy reason-code vocabulary, owned by
# this file (not `tools/ingest/reasons.py`, which is W4's). Nothing in this
# module emits these two today; they exist so a vocabulary test elsewhere
# (one that walks every module's registered reason codes for shape/
# uniqueness) has something to find and register at merge, instead of the
# codes existing only in a spec table with no module behind them.
LOCAL_VOCAB = {'outreach_copy': frozenset({'outreach_copy:not_sales', 'outreach_copy:no_section'})}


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

def _report_path_for(label: str, exported_at: str) -> str:
    """The exact path `_write_report` will use for this `(label,
    exported_at)` — computed without creating anything, so the `--apply`
    guard can name this run's own report file (CONTEXT.md §3.4 "the 2
    target paths clean": the committed YAML, and this export's own
    report — never the whole `tools/ingest/runs/` directory, which every
    other export's leftover report file also lives in)."""
    date = (exported_at or oc.now_iso())[:10]
    path = os.path.join(RUNS_DIR, f'{date}-outreach-copy-{label}.json')
    n = 2
    while os.path.exists(path):
        path = os.path.join(RUNS_DIR, f'{date}-outreach-copy-{label}-{n}.json')
        n += 1
    return path


def _write_report(label: str, kind: str, payload: dict, exported_at: str | None = None) -> str:
    path = _report_path_for(label, exported_at or payload.get('exported_at') or oc.now_iso())
    os.makedirs(os.path.dirname(path), exist_ok=True)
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


# --------------------------------------------------------------------- S3

def _s3_put(run, bucket: str, key: str, text: str):
    """`aws s3api put-object --body <path>`. The AWS CLI refuses `--body -`
    with piped stdin ("Blob values must be a path to a file.", exit 252) —
    so the body always goes through a real temp file, never stdin."""
    fd, tmp_path = tempfile.mkstemp(prefix='oc-s3-put-', suffix='.yaml')
    try:
        with os.fdopen(fd, 'w', encoding='utf-8') as f:
            f.write(text)
        return run(['aws', 's3api', 'put-object', '--bucket', bucket, '--key', key,
                     '--body', tmp_path, '--content-type', 'application/yaml'])
    finally:
        try:
            os.remove(tmp_path)
        except OSError:
            pass


def _s3_get_sha256(run, bucket: str, key: str):
    """`(returncode, sha256_or_None)`. `aws s3api get-object`'s own stdout
    is JSON metadata only — the object body is written to the destination
    FILE argument (never `-`, which would just create a file literally
    named `-`), so this downloads to a real temp file and hashes that."""
    fd, tmp_path = tempfile.mkstemp(prefix='oc-s3-get-', suffix='.yaml')
    os.close(fd)
    try:
        got = run(['aws', 's3api', 'get-object', '--bucket', bucket, '--key', key, tmp_path])
        if got.returncode != 0:
            return got.returncode, None
        with open(tmp_path, 'rb') as f:
            data = f.read()
        return 0, hashlib.sha256(data).hexdigest()
    finally:
        try:
            os.remove(tmp_path)
        except OSError:
            pass


def _s3_check(deps: Deps, text: str) -> list:
    bucket = deps.bucket()
    want = hashlib.sha256(text.encode()).hexdigest()
    lines = []
    for env in ('dev', 'prod'):
        rc, got_sha = _s3_get_sha256(deps.run, bucket, f'{env}/{oc.S3_LATEST}')
        if rc != 0:
            lines.append(f's3 {env}: missing')
        elif got_sha == want:
            lines.append(f's3 {env}: match')
        else:
            lines.append(f's3 {env}: differs')
    return lines


# ------------------------------------------------------------------- export

def cmd_export(args, deps: Deps) -> int:
    if args.fixtures and args.apply and not args.out:
        print('REFUSED: --fixtures --apply needs --out (a fixture export never reaches S3 or git)')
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

    canonical_path = _canonical_path()
    previous = None
    if os.path.isfile(canonical_path):
        try:
            previous = oc.load(canonical_path)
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
                                         'errors': [p.__dict__ for p in problems if p.severity == 'error']},
                       exported_at=exported_at)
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

    display_path = args.out if (args.fixtures and args.out) else canonical_path

    if not args.apply:
        if args.fixtures:
            # A fixture run never reaches S3 or git (`--apply` with
            # `--fixtures` writes only to `--out`) — the dry-run line must
            # never promise an S3 upload that will never happen.
            print(f'DRY RUN: would write {display_path} ({same_state}); fixtures never reach S3 or git')
        else:
            bucket = '<bucket>'
            print(f'DRY RUN: would write {display_path} ({same_state}) and upload '
                  f's3://{bucket}/{{dev,prod}}/{oc.S3_LATEST}')
        _write_report(label, 'export', {'applied': False, 'ok': True, 'started': exported_at, 'version': cfg.version,
                                         'state': same_state}, exported_at=exported_at)
        return 0

    # ---- --apply from here ----

    if args.fixtures:
        # A fixture copy never reaches S3 or git — it writes only to --out,
        # which `cmd_export`'s top check already guaranteed is set.
        out_dir = os.path.dirname(os.path.abspath(args.out))
        if out_dir:
            os.makedirs(out_dir, exist_ok=True)
        tmp_out = args.out + '.tmp'
        with open(tmp_out, 'w', encoding='utf-8') as f:
            f.write(new_text)
        os.replace(tmp_out, args.out)
        with open(args.out, encoding='utf-8') as f:
            reloaded = oc.loads(f.read())
        if reloaded.version != cfg.version:
            print('!!! FIXTURE WRITE VERIFICATION FAILED (re-load gave a different version)')
            return 4
        print(f'FIXTURE APPLY: wrote {args.out} ({same_state}); S3 and git untouched (fixtures never reach prod)')
        _write_report(label, 'export', {'applied': True, 'ok': True, 'started': exported_at,
                                         'version': cfg.version, 'state': same_state, 'fixture_out': args.out},
                      exported_at=exported_at)
        return 0

    if same_state == 'unchanged':
        # Still re-check S3 before declaring it settled — against the
        # COMMITTED file's own bytes (`previous`), never `new_text`: this
        # call's freshly-built `cfg` always carries a brand-new
        # `exported_at` (this function's own `oc.now_iso()`), which would
        # make an S3 copy that already matches the committed file register
        # as "differs" on every single re-run, since `version`/
        # `fingerprint` being unchanged says nothing about the literal
        # dumped text matching byte for byte.
        s3_lines = _s3_check(deps, oc.dumps(previous))
        print(f'up to date ({cfg.version}): nothing written')
        for line in s3_lines:
            print(line)
        _write_report(label, 'export', {'applied': True, 'ok': True, 'started': exported_at, 'version': cfg.version,
                                         'state': 'unchanged'}, exported_at=exported_at)
        return 0

    report_path_predicted = _report_path_for(label, exported_at)
    guard_paths = [canonical_path, os.path.relpath(report_path_predicted, ROOT)]
    guard = _apply_guard(deps, guard_paths)
    if guard:
        print(guard)
        _write_report(label, 'export', {'applied': False, 'ok': False, 'started': exported_at, 'refused': guard},
                      exported_at=exported_at)
        return 2

    bucket = deps.bucket()
    for env in ('dev', 'prod'):
        key = f'{env}/{oc.S3_LATEST}'
        put = _s3_put(deps.run, bucket, key, new_text)
        if put.returncode != 0:
            print(f'!!! S3 upload failed ({env}): {put.stderr.strip()[:300]}')
            _write_report(label, 'export', {'applied': False, 'ok': False, 'started': exported_at,
                                             'error': 's3 upload failed', 'env': env}, exported_at=exported_at)
            return 4
        rc, got_sha = _s3_get_sha256(deps.run, bucket, key)
        if rc != 0 or got_sha != hashlib.sha256(new_text.encode()).hexdigest():
            print(f'!!! S3 read-back mismatch ({env}): the repo file is untouched')
            _write_report(label, 'export', {'applied': False, 'ok': False, 'started': exported_at,
                                             'error': 's3 readback mismatch', 'env': env}, exported_at=exported_at)
            return 4

    tmp_path = canonical_path + '.tmp'
    abs_tmp = os.path.join(ROOT, tmp_path)
    abs_final = os.path.join(ROOT, canonical_path)
    os.makedirs(os.path.dirname(abs_final), exist_ok=True)
    with open(abs_tmp, 'w', encoding='utf-8') as f:
        f.write(new_text)
    os.replace(abs_tmp, abs_final)
    reloaded = oc.load(canonical_path)   # re-load: catches any writer/loader mismatch before it ever ships
    if reloaded.version != cfg.version:
        print('!!! OUTREACH COPY WRITE VERIFICATION FAILED (re-load gave a different version)')
        return 4

    report_path = _write_report(label, 'export', {'applied': True, 'ok': True, 'started': exported_at,
                                                    'version': cfg.version, 'state': same_state},
                                 exported_at=exported_at)
    result = deps.commit_and_push([canonical_path, os.path.relpath(report_path, ROOT)],
                                   f'outreach copy export {cfg.version}')
    if 'failed' in result:
        print(f'!!! OUTREACH COPY NOT ON GITHUB: {result}')
        return 3
    print(result)
    return 0


# Fields whose VALUE is never printed in a diff (long or multi-line prose):
# the summary names only that the field changed, same shape as the
# engineering-spec example ("magnet 24: copy changed; H1: status idea->live").
_DIFF_TERSE_FIELDS = frozenset({
    'copy', 'how_to_write', 'example', 'reply_notes', 'signal_text', 'criteria_text',
    'email_2', 'email_3', 'reply_context', 'what_they_get', 'what', 'when', 'who',
})


def _print_diff(previous: 'oc.OutreachCopy', cfg: 'oc.OutreachCopy') -> None:
    # The frame comes from the code (EMAIL_1_FRAME), never the sheet: a
    # frame-only re-export changes every email 1 and no row, so the diff
    # must say so or it would read as "nothing moved".
    if previous.email_1_frame != cfg.email_1_frame:
        print(f'  ~ email_1_frame {previous.email_1_frame!r}->{cfg.email_1_frame!r}')
    for kind, prev_map, new_map in (
        ('hook', previous.hooks, cfg.hooks),
        ('magnet', previous.magnets, cfg.magnets),
        ('asset', previous.assets, cfg.assets),
    ):
        for row_id in sorted(set(prev_map) | set(new_map), key=oc._id_num):
            old, new = prev_map.get(row_id), new_map.get(row_id)
            if old is None:
                print(f'  + {kind} {row_id}')
            elif new is None:
                print(f'  - {kind} {row_id}')
            elif old != new:
                parts = []
                for field in old.__dataclass_fields__:
                    ov, nv = getattr(old, field), getattr(new, field)
                    if ov == nv:
                        continue
                    if field in _DIFF_TERSE_FIELDS:
                        parts.append(f'{field} changed')
                    else:
                        parts.append(f'{field} {ov!r}->{nv!r}')
                print(f'  ~ {kind} {row_id}: ' + '; '.join(parts))


def _apply_guard(deps: Deps, paths=None) -> str | None:
    """`paths` defaults to just the canonical YAML — `cmd_export` always
    passes the real 2 target paths (CONTEXT.md §3.4 F3/F5.6; A28): the
    committed YAML itself, and this export's own run report. Scoped to
    exactly those paths, never the whole `tools/ingest/runs/` directory —
    another export's leftover, already-committed-elsewhere report file
    must never block this one."""
    if paths is None:
        paths = [_canonical_path()]
    fetch = deps.run(['git', 'fetch', '-q', 'origin'])
    if fetch.returncode != 0:
        return f'REFUSED: git fetch origin failed: {fetch.stderr.strip()[:200]}'
    head = deps.run(['git', 'rev-parse', 'HEAD']).stdout.strip()
    origin_main = deps.run(['git', 'rev-parse', 'origin/main']).stdout.strip()
    if head != origin_main:
        return f'REFUSED: HEAD ({head[:10]}) is not origin/main ({origin_main[:10]}): git pull --ff-only'
    dirty = deps.run(['git', 'status', '--porcelain', '--'] + list(paths)).stdout.strip()
    if dirty:
        return f'REFUSED: target path(s) are dirty: git pull --ff-only (or commit first)\n{dirty}'
    return None


# -------------------------------------------------------------------- check

def cmd_check(args, deps: Deps) -> int:
    try:
        cfg = oc.load(args.path)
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
    # The same test `require_fresh` refuses on (one source, never a second
    # copy here): the sheet fingerprint, AND the committed file's
    # email_1_frame against the code's EMAIL_1_FRAME. A frame changed in
    # code leaves the fingerprint equal, yet every email 1 is still built
    # from the file's old frame, so that export is STALE too.
    stale = oc.stale_reason(cfg, fp)
    exit_code = 0
    if stale:
        behind_hint = _behind_origin_hint(deps, fp)
        if behind_hint:
            print(behind_hint)
            _write_json(args.json, {'status': 'behind', 'version': cfg.version})
            return 2
        print(f'outreach copy: STALE {cfg.version} ({stale})')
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
        'status': 'stale' if stale else 'fresh', 'version': cfg.version,
        'exported_at': cfg.exported_at, 'fingerprint': cfg.fingerprint, 'error_code': None,
        'live_pairs': [p.key for p in pairs], 'coverage': cov,
        'live_hooks': [{'id': h.id, 'signal': h.signal} for h in cfg.hooks.values() if h.live],
    })
    return exit_code


def _behind_origin_hint(deps: Deps, live_fingerprint: str) -> str | None:
    """F5.6: before STALE, check whether origin/main already holds a newer
    export than the local checkout, one that is itself fresh by
    `oc.stale_reason` (this sheet's fingerprint and the code's frame), so a
    pull really ends the staleness. Uses the canonical path (never
    `--path`) on both sides: this is a "is my checkout behind" signal,
    independent of whatever file `check --path` was asked about. A local
    canonical file that is missing or broken (`config:missing` /
    `config:tampered`) counts as behind too, rather than crashing this
    check — that is exactly the shape of "origin has an export this
    checkout never pulled"."""
    canonical_path = _canonical_path()
    deps.run(['git', 'fetch', '-q', 'origin'])
    shown = deps.run(['git', 'show', f'origin/main:{canonical_path}'])
    if shown.returncode != 0 or not shown.stdout.strip():
        return None
    try:
        origin_cfg = oc.loads(shown.stdout)
    except oc.ConfigError:
        return None
    if oc.stale_reason(origin_cfg, live_fingerprint):
        return None   # origin's export is no fresher: a pull would not help
    try:
        local_cfg = oc.load(canonical_path)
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
    try:
        cfg = oc.load(args.path)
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
