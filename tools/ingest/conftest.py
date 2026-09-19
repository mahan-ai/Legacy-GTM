"""pytest-only guard, mirrored on top of the `main()`-level isolation each
test_*.py file already applies for its own `python3 -m tools.ingest.test_X`
entry point.

pytest collects and calls `test_*` functions directly — it never goes
through a file's own `main()`, so the `isolated_runs()` wrapping inside
each `main()` (test_preflight.py, test_dispatch_cap.py, test_provider.py,
test_fleet.py, test_ingest.py's `_no_real_run_reports()`) does not cover
`pytest tools/ingest -q`. This is the one place that also covers that path,
for every test under this directory, with no per-test-file change needed.

Real run reports under tools/ingest/runs/ are committed evidence
(tools/CLAUDE.md's ledger law) — a test leaking one there is what this
whole file exists to make impossible.
"""
from __future__ import annotations

import pytest

from .test_run_isolation import isolated_runs, real_runs_snapshot


@pytest.fixture(autouse=True)
def _isolate_report_writes():
    """Every test function pytest calls under this directory runs with
    `report.RUNS_DIR` redirected to a fresh tempdir — restored after each
    test, so tests never share one tempdir's leftover files."""
    with isolated_runs():
        yield


@pytest.fixture(scope="session", autouse=True)
def _guard_real_runs_dir_untouched():
    """Belt-and-suspenders: snapshot the REAL tools/ingest/runs/ directory
    once for the whole pytest session and assert it is byte-for-byte
    unchanged at the end — so a test that bypasses the fixture above (an
    explicit `directory=` pointed at the real path, say) fails the whole
    session loudly instead of leaving a file next to committed evidence."""
    before = real_runs_snapshot()
    yield
    after = real_runs_snapshot()
    assert after == before, (
        "a pytest test under tools/ingest wrote to the REAL "
        f"tools/ingest/runs/ directory: new files {sorted(after - before)}, "
        f"missing files {sorted(before - after)}"
    )
