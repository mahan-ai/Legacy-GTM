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
                  cost=None, applied=None, extra=None, ledger_errors=None) -> dict:
    """Pure: assembles the run report shape from a ledger that has already
    run. Never mutates the ledger, never touches disk.

    `ledger_errors` are `LedgerError`s the caller already swallowed to keep a
    broken invariant from interrupting the real pipeline work (a `flag()` or
    `stop()` call passed a code missing from `reasons.py`, say) — a stage hit
    that never leaves the stage itself unbalanced, so `stg.balance()` below
    would call the run clean. Folding them in here, before the report is
    persisted, is what keeps the printed truth and the persisted truth from
    disagreeing (context/process/e2e-tests.md)."""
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
    return {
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
                  directory: str | None = None, ledger_errors=None) -> tuple[str | None, dict]:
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
                           ledger_errors=ledger_errors)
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
