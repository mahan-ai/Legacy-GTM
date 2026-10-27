"""
Tests for `tools/test_all.py`'s own exit code (F26.4: the mutation-check
target is `main`'s final `return`). `run()` is monkeypatched so this suite
never spawns the real suite list (no subprocesses, no network, instant).

Harness shape copied from `tools.ingest.test_copy_doc`: a module-level
`check(label, got, want)` collecting into `FAILURES`, a `TESTS` tuple,
`main()` returns 1 if anything failed.

    python3 -m tools.test_test_all
"""
from __future__ import annotations

import sys

from . import test_all as ta

FAILURES: list[str] = []


def check(label: str, got, want) -> None:
    if got != want:
        FAILURES.append(f"{label}\n     got  {got!r}\n     want {want!r}")


def _verdict(name: str, *, passed: bool, new=(), crashed=None) -> ta.SuiteVerdict:
    return ta.SuiteVerdict(name=name, passed=passed, new=list(new),
                           crashed_unexplained=crashed, returncode=0 if passed else 1)


def _patch_run(monkeypatch_value):
    """Returns a stand-in for `ta.run` that always returns
    `monkeypatch_value` (the 5-tuple `run()` normally returns), and a
    restore function. No `unittest.mock` (stdlib-only is the repo rule for
    everything this far down the ingest package, and this test keeps the
    same discipline rather than reaching for a library this module never
    needed before)."""
    original = ta.run

    def fake_run(*, fast: bool):
        return monkeypatch_value

    ta.run = fake_run
    return original


def test_all_green_exits_0_in_full_mode() -> None:
    verdicts = [_verdict("suite.a", passed=True)]
    original = _patch_run((verdicts, {"base_sha": "x"}, [], "/tmp/report.json", True))
    try:
        rc = ta.main([])
    finally:
        ta.run = original
    check("ALL GREEN, full mode: exit 0", rc, 0)


def test_not_green_new_failure_exits_nonzero_in_full_mode() -> None:
    verdicts = [_verdict("suite.a", passed=False, new=["some check"])]
    original = _patch_run((verdicts, {"base_sha": "x"}, [], "/tmp/report.json", False))
    try:
        rc = ta.main([])
    finally:
        ta.run = original
    check("NOT GREEN (new failure), full mode: exit non-zero", rc != 0, True)


def test_not_green_new_failure_exits_nonzero_in_fast_mode() -> None:
    """The exact regression this fix closes (F26.4): a `--fast` run used
    to print NOT GREEN and still exit 0 (`return 0 if args.fast else 1`),
    a sales-magnet run printed 'NOT GREEN: 95 passed, 2 new failed ...'
    then exited 0. `--fast` must never change whether a non-ALL-GREEN
    summary exits non-zero; it only ever decides which suites run."""
    verdicts = [_verdict("suite.a", passed=False, new=["some check"])]
    original = _patch_run((verdicts, {"base_sha": "x"}, [], "/tmp/report.json", False))
    try:
        rc = ta.main(["--fast"])
    finally:
        ta.run = original
    check("NOT GREEN (new failure), --fast mode: exit non-zero (the regression)", rc != 0, True)


def test_not_green_unexplained_crash_exits_nonzero_in_fast_mode() -> None:
    verdicts = [_verdict("suite.a", passed=False, crashed="boom")]
    original = _patch_run((verdicts, {"base_sha": "x"}, [], "/tmp/report.json", False))
    try:
        rc = ta.main(["--fast"])
    finally:
        ta.run = original
    check("NOT GREEN (unexplained crash), --fast mode: exit non-zero", rc != 0, True)


def test_not_green_stale_pin_exits_nonzero_in_fast_mode() -> None:
    verdicts = [_verdict("suite.a", passed=True)]
    stale = [("suite.a", "an old label")]
    original = _patch_run((verdicts, {"base_sha": "x"}, stale, "/tmp/report.json", False))
    try:
        rc = ta.main(["--fast"])
    finally:
        ta.run = original
    check("NOT GREEN (stale pin entry), --fast mode: exit non-zero", rc != 0, True)


def test_all_green_still_exits_0_in_fast_mode() -> None:
    """`--fast` keeps its one real job: ALL GREEN still exits 0, in both
    modes alike. The fix only removes the `args.fast` branch that let a
    NOT-GREEN summary through; it never flips a clean run to non-zero."""
    verdicts = [_verdict("suite.a", passed=True)]
    original = _patch_run((verdicts, {"base_sha": "x"}, [], "/tmp/report.json", True))
    try:
        rc = ta.main(["--fast"])
    finally:
        ta.run = original
    check("ALL GREEN, --fast mode: exit 0", rc, 0)


TESTS = (
    test_all_green_exits_0_in_full_mode,
    test_not_green_new_failure_exits_nonzero_in_full_mode,
    test_not_green_new_failure_exits_nonzero_in_fast_mode,
    test_not_green_unexplained_crash_exits_nonzero_in_fast_mode,
    test_not_green_stale_pin_exits_nonzero_in_fast_mode,
    test_all_green_still_exits_0_in_fast_mode,
)


def main(argv: list[str] | None = None) -> int:
    for fn in TESTS:
        fn()

    if FAILURES:
        print(f"{len(FAILURES)} FAILED\n")
        for f in FAILURES:
            print(f"  - {f}\n")
        return 1
    print(f"all {len(TESTS)} test_all exit-code tests passed")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
