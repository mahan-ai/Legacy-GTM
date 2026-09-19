"""Shared test seam: no test in tools/ingest may ever write into the REAL
`tools/ingest/runs/` directory. Run reports there are committed evidence
(tools/CLAUDE.md's ledger law) — a test run leaking a synthetic report next
to them is indistinguishable from a real one without re-deriving history by
hand.

Mirrors `tools/linkedin/test_probe.py`'s `_isolated_dirs()` /
`_REAL_RUNS_DIR` pattern: swap the one module-level seam (`report.RUNS_DIR`)
for the duration of a `with` block, restore it in `finally` even if the
block raises, and capture the REAL path once here, at import time —
before any test in any suite could have touched `report.RUNS_DIR` — so the
end-of-suite guard always checks the actual repo directory regardless of
what `report.RUNS_DIR` happens to hold when the guard runs (a bug that
leaves it pointed at a stale tempdir must never make the guard silently
compare that tempdir against itself).
"""
from __future__ import annotations

import contextlib
import os
import tempfile

from . import report

# Captured now, at import time, while `report.RUNS_DIR` is still its real
# default (`None`) — the one path every guard in every test module compares
# against.
REAL_INGEST_RUNS_DIR = report.runs_dir("ingest")


@contextlib.contextmanager
def isolated_runs():
    """Redirects every `report.write_report` call made anywhere in this
    process for the duration of the block — across every module, since
    `report.RUNS_DIR` is one shared attribute — into a fresh tempdir.
    Restored in `finally` even if the block raises, so one failing test can
    never leave a later test writing into a stale tempdir, still less the
    real directory. Yields the tempdir path."""
    original = report.RUNS_DIR
    with tempfile.TemporaryDirectory() as tmp:
        report.RUNS_DIR = tmp
        try:
            yield tmp
        finally:
            report.RUNS_DIR = original


def real_runs_snapshot() -> set[str]:
    """Filenames currently under the REAL `tools/ingest/runs/` directory —
    read straight off `REAL_INGEST_RUNS_DIR`, the path captured at import
    time, never through `report.runs_dir()` (which would answer wrong if
    `report.RUNS_DIR` happened to still be swapped when this is called)."""
    if not os.path.isdir(REAL_INGEST_RUNS_DIR):
        return set()
    return set(os.listdir(REAL_INGEST_RUNS_DIR))
