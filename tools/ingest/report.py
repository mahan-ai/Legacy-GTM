"""
Persists the ledger law: every run writes `tools/<tool>/runs/<date>-<label>.json`.
Printing is not persisting — that's how the vendor test data was lost
(context/process/e2e-tests.md).

`build_report` is pure (no filesystem); `write_report` is the only thing
that touches disk, and it writes even when the run is unbalanced, because
the evidence must survive the failure it describes. The Lambda's filesystem
is read-only (`deploy/lambda_handler.py` calls `run_pipeline` and
`Dispatcher.execute`), so a write failure there is reported, never raised.

Tool-agnostic like `ledger.py` — imports only `.ledger`, nothing else in
`tools/ingest`, so `tools/finder` can use it unmodified.
"""
from __future__ import annotations

import json
import os
import re
from datetime import datetime, timezone

from .ledger import Ledger, LedgerError

# Silent failures -> Better Stack #bugs (2026-10-24). `observe` is
# tools/observe.py on the CLI and observe.py at the Lambda zip's root.
try:
    from .. import observe
except ImportError:
    import observe


def now_iso() -> str:
    """ISO-8601 UTC, seconds precision, always ending in Z."""
    return datetime.now(timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')


def _slugify(label: str) -> str:
    slug = re.sub(r'[^a-z0-9]+', '-', label.lower()).strip('-')
    return slug or 'run'


def build_report(*, tool, label, ledger: Ledger, started: str, ended: str,
                  cost=None, applied=None, extra=None, ledger_errors=None,
                  partial=None) -> dict:
    """Pure: assembles the run report shape from a ledger that has already
    run. Never mutates the ledger, never touches disk.

    `ledger_errors` are `LedgerError`s the caller already swallowed to keep a
    broken invariant from interrupting the real pipeline work (a `flag()` or
    `stop()` call passed a code missing from `reasons.py`, say) — a stage hit
    that never leaves the stage itself unbalanced, so `stg.balance()` below
    would call the run clean. Folding them in here, before the report is
    persisted, is what keeps the printed truth and the persisted truth from
    disagreeing (context/process/e2e-tests.md).

    `partial` (review render v2, F13): when given, a top-level `partial`
    flag. A render that crashed after some Attio writes still writes its
    report, `partial: true`, and every reader refuses that batch (F23.11).
    Left out (None), the report has no such key, exactly as before."""
    stages = ledger.to_dict()
    unbalanced: list[str] = []
    for stg in ledger._stages.values():
        try:
            stg.balance()
        except LedgerError as e:
            unbalanced.append(str(e))
    if ledger_errors:
        unbalanced.extend(str(e) for e in ledger_errors)
    by_stage = {s['name']: s['seconds'] for s in stages}
    total_seconds = round(sum(by_stage.values()), 3)
    date = started[:10]
    run_id = f"{date}-{_slugify(label)}"
    built = {
        'tool': tool,
        'run_id': run_id,
        'label': label,
        'started': started,
        'ended': ended,
        'applied': applied,
        'stages': stages,
        'cost': cost or {},
        'timings': {'total_seconds': total_seconds, 'by_stage': by_stage},
        'balanced': not unbalanced,
        'unbalanced': unbalanced,
        'report': extra or {},
    }
    if partial is not None:
        built['partial'] = bool(partial)
    return built


# Test seam, resolved at CALL time by `runs_dir()` below, never at import
# time: `None` (every real CLI's actual state) reproduces the exact
# `<repo>/tools/<tool>/runs` path computed from this file's own location.
# A test suite swaps this module attribute to redirect EVERY report write —
# in this process, across every caller, since it's one shared attribute —
# into a throwaway tempdir for the duration of a `with` block (see
# `test_run_isolation.isolated_runs()`), the same seam shape as
# `tools/linkedin/test_probe.py`'s `contract.RUNS_DIR`. Nothing here changes
# what gets written or its filename — only where.
RUNS_DIR: str | None = None


def runs_dir(tool: str) -> str:
    """`<repo>/tools/<tool>/runs` — or `<RUNS_DIR>/<tool>` when the `RUNS_DIR`
    seam above has been set (tests only). Never a scratchpad, never /tmp —
    real run reports are committed to the repo (decisions.md)."""
    if RUNS_DIR is not None:
        return os.path.join(RUNS_DIR, tool)
    repo_root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    return os.path.join(repo_root, 'tools', tool, 'runs')


def write_report(*, tool, label, ledger: Ledger, started: str, ended: str,
                  cost=None, applied=None, extra=None,
                  directory: str | None = None, ledger_errors=None,
                  partial=None) -> tuple[str | None, dict]:
    """Writes the report to `<directory or runs_dir(tool)>/<date>-<label>.json`,
    slugifying the label and adding `-2`, `-3`... on a filename collision.
    `run_id` is always the actual filename stem, so it reflects any collision
    suffix even though `build_report` alone could not know one was needed.

    Writes regardless of `balanced` — the CLI decides whether to exit 1, not
    this function. On OSError (e.g. a read-only Lambda filesystem) returns
    `(None, report)` with `report['run_report_error']` set, and never raises.

    `ledger_errors` — see `build_report` — must be passed in BEFORE this
    writes, not folded in by the caller afterward: the file on disk is the
    durable truth, so it has to see the same errors the caller already knows
    about at the moment it's written.
    """
    report = build_report(tool=tool, label=label, ledger=ledger, started=started,
                           ended=ended, cost=cost, applied=applied, extra=extra,
                           ledger_errors=ledger_errors, partial=partial)
    if report.get('unbalanced'):
        # arrived != passed + stopped: rows went missing without a reason.
        observe.problem('ledger: a stage does not balance', tool=str(tool),
                        label=label, applied=applied, unbalanced=report['unbalanced'][:5])
    target_dir = directory if directory is not None else runs_dir(tool)
    date = started[:10]
    slug = _slugify(label)
    try:
        os.makedirs(target_dir, exist_ok=True)
        stem = f"{date}-{slug}"
        path = os.path.join(target_dir, f"{stem}.json")
        n = 2
        while os.path.exists(path):
            stem = f"{date}-{slug}-{n}"
            path = os.path.join(target_dir, f"{stem}.json")
            n += 1
        report['run_id'] = stem
        with open(path, 'w') as f:
            f.write(json.dumps(report, indent=1))
            f.write('\n')
        return path, report
    except OSError as e:
        report['run_report_error'] = str(e)
        return None, report


# ---------------------------------------------- one way to find a batch's report
#
# F23.7 (sales hook x magnet, 2026-10-26): every reader of a batch's review
# or dispatch report finds it here, never with `ls -t` or by mtime (Cursor
# reports arrive by git pull, and `-10` sorts before `-9`). The rules:
#
#   - only `applied: true` counts (`dry=True` selects the dry-check reports
#     instead: `<batch>-dispatch-dry-check`);
#   - the label stem is exactly `<batch>-<kind>`, plus an optional `-retry`
#     and an optional `-N` collision suffix (`write_report` adds `-2`, `-3`
#     on a same-day label collision, so a rerun is `<batch>-dispatch-2`).
#     `-dry` and `-dry-check` never count as an apply;
#   - ordered by the report's own `started`, then by N, never by mtime.
#
#     python3 -m tools.ingest.report newest --kind dispatch --batch B [--since EPOCH]
#            [--dry] [--newer-than review] [--print review.renders]
#     python3 -m tools.ingest.report all --kind dispatch --batch B

KINDS = ('review', 'dispatch')
_DATE_PREFIX = re.compile(r'^\d{4}-\d{2}-\d{2}-(?P<rest>.+)\.json$')


def _epoch(started) -> float | None:
    """`started` (ISO-8601 UTC, ending in Z) as epoch seconds, or None."""
    if not isinstance(started, str) or not started:
        return None
    try:
        return datetime.fromisoformat(started.replace('Z', '+00:00')).timestamp()
    except ValueError:
        return None


def load(path: str) -> dict:
    with open(path) as f:
        return json.load(f)


def _matches(kind: str, batch: str, *, dry: bool = False,
             directory: str | None = None) -> list[tuple[float, int, str, dict]]:
    """(started epoch, N, path, report) for every report of this batch and
    kind, in no particular order."""
    if kind not in KINDS:
        raise ValueError(f'kind must be one of {", ".join(KINDS)}, got {kind!r}')
    slug = re.escape(_slugify(batch))
    stem = (re.compile(rf'^{slug}-{kind}-dry-check(?:-(?P<n>\d+))?$') if dry else
            re.compile(rf'^{slug}-{kind}(?:-retry)?(?:-(?P<n>\d+))?$'))
    target = directory if directory is not None else runs_dir('ingest')
    try:
        names = os.listdir(target)
    except OSError:
        return []
    out = []
    for name in names:
        m = _DATE_PREFIX.match(name)
        if not m:
            continue
        s = stem.match(m.group('rest'))
        if not s:
            continue
        path = os.path.join(target, name)
        try:
            d = load(path)
        except (OSError, ValueError):
            continue
        if not isinstance(d, dict):
            continue
        if not dry and d.get('applied') is not True:
            continue
        when = _epoch(d.get('started'))
        out.append((when if when is not None else 0.0, int(s.group('n') or 1), path, d))
    return out


def all(kind: str, batch: str, *, dry: bool = False, since: float | None = None,
        directory: str | None = None) -> list[str]:      # noqa: A001 (the frozen name, F23.7)
    """Every applied report of this kind for this batch (the dry-check ones
    with `dry=True`), oldest first by `started`, then N. `since` (epoch
    seconds) drops reports that started before it."""
    rows = _matches(kind, batch, dry=dry, directory=directory)
    if since is not None:
        rows = [r for r in rows if _epoch(r[3].get('started')) is not None and r[0] >= since]
    return [path for _, _, path, _ in sorted(rows, key=lambda r: (r[0], r[1]))]


def newest(kind: str, batch: str, *, dry: bool = False, since: float | None = None,
           directory: str | None = None) -> str | None:
    """The newest report `all` would return, or None."""
    paths = all(kind, batch, dry=dry, since=since, directory=directory)
    return paths[-1] if paths else None


def dotted(d: dict, key: str):
    """`d['report'][a][b]...` for the key `a.b...`; KeyError when absent.
    Readers read under the nested `report` key, never the top level."""
    value = d['report']
    for part in key.split('.'):
        if not isinstance(value, dict) or part not in value:
            raise KeyError(key)
        value = value[part]
    return value


def main(argv=None) -> int:
    import argparse
    import sys
    p = argparse.ArgumentParser(prog='python3 -m tools.ingest.report')
    sub = p.add_subparsers(dest='cmd', required=True)
    for name in ('newest', 'all'):
        c = sub.add_parser(name)
        c.add_argument('--kind', required=True, choices=KINDS)
        c.add_argument('--batch', required=True)
        c.add_argument('--since', type=float, default=None,
                       help='epoch seconds: drop reports that started before it')
        c.add_argument('--dry', action='store_true',
                       help='the dry-check reports (<batch>-<kind>-dry-check) instead of applies')
        c.add_argument('--newer-than', dest='newer_than', choices=KINDS, default=None,
                       help="only reports that started after this kind's newest applied report")
        c.add_argument('--dir', default=None, help='the runs directory (default tools/ingest/runs)')
        if name == 'newest':
            c.add_argument('--print', dest='print_key', default=None,
                           help="also print d['report'][<dotted key>] (a list prints its length) "
                                'and the top-level partial flag')
    a = p.parse_args(argv)
    since = a.since
    if a.newer_than:
        other = newest(a.newer_than, a.batch, directory=a.dir)
        if other:
            after = _epoch(load(other).get('started'))
            if after is not None:
                since = max(since if since is not None else after + 1, after + 1)
    if a.cmd == 'all':
        for path in all(a.kind, a.batch, dry=a.dry, since=since, directory=a.dir):
            print(path)
        return 0
    path = newest(a.kind, a.batch, dry=a.dry, since=since, directory=a.dir)
    if not path:
        print(f'no {"dry-check " if a.dry else ""}{a.kind} report for {a.batch}', file=sys.stderr)
        return 1
    print(path)
    if a.print_key:
        d = load(path)
        try:
            value = dotted(d, a.print_key)
        except KeyError:
            print(f"missing key report.{a.print_key} in {path}", file=sys.stderr)
            return 1
        print(f'{a.print_key}: {len(value) if isinstance(value, list) else json.dumps(value)}')
        print(f'partial: {"true" if d.get("partial") else "false"}')
    return 0


if __name__ == '__main__':
    import sys
    sys.exit(main())
