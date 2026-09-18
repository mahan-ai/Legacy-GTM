"""
Proves `smoke.py` offline (WPU11a U2): plan mode opens no socket, calls
nothing, writes no file, imports nothing networked, and the ledger it
builds in memory really does balance against the real `tools/ingest`
modules. A plain assert-and-count harness, matching this tool's convention
of a script with asserts rather than pytest (see `test_reasons.py`).

Run as `python3 tools/linkedin/deploy/test_smoke.py` — same sys.path shim
as `smoke.py` itself, since this is a script, not a module.
"""
import os
import sys

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
sys.path.insert(0, REPO_ROOT)

import contextlib
import io
import shutil
import socket
import subprocess
import tempfile

from tools.linkedin.deploy import smoke

DEPLOYMENT = "fine-ladybug-452"
RUNS_DIR = os.path.join(REPO_ROOT, "tools", "linkedin", "runs")
ENV_PATH = os.path.join(REPO_ROOT, ".env")


def _capture_plan(as_json: bool = False) -> str:
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        rc = smoke.run_plan(DEPLOYMENT, as_json=as_json)
    assert rc == 0, f"run_plan returned {rc}, expected 0"
    return buf.getvalue()


def check_plan_text_content(failures: list[str]) -> None:
    """Case 1: all six variable names, both call lines, the ledger line."""
    output = _capture_plan()
    for var in smoke.DECLARED_VARS:
        if var not in output:
            failures.append(f"plan output missing declared variable {var!r}")
    if "call 1 ·" not in output:
        failures.append("plan output missing 'call 1 ·' line")
    if "call 2 ·" not in output:
        failures.append("plan output missing 'call 2 ·' line")
    expected_ledger_line = "stage select: arrived 2 = passed 0 + stopped 2"
    if expected_ledger_line not in output:
        failures.append(f"plan output missing ledger line {expected_ledger_line!r}")


def check_no_credential_printed(failures: list[str]) -> None:
    """Case 2: no value >=8 chars from `.env` appears in the plan output."""
    output = _capture_plan()
    try:
        with open(ENV_PATH) as f:
            env_text = f.read()
    except OSError:
        return  # no .env in this environment — nothing to check against
    for line in env_text.splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        _, _, value = line.partition("=")
        value = value.split("#", 1)[0].strip().strip('"').strip("'")
        if len(value) >= 8 and value in output:
            failures.append(f".env value of length {len(value)} appears in plan output")


def check_expected_report_balances(failures: list[str]) -> None:
    """Case 3: the expected report balances, is unapplied, and the select
    stage shows arrived 2, passed 0, stopped 2, both stops control:dry_run."""
    report = smoke.expected_dry_run_report()
    if report["balanced"] is not True:
        failures.append("expected_dry_run_report()['balanced'] is not True")
    if report["applied"] is not False:
        failures.append("expected_dry_run_report()['applied'] is not False")
    stages = {s["name"]: s for s in report["stages"]}
    select = stages.get("select")
    if select is None:
        failures.append("expected_dry_run_report() has no 'select' stage")
        return
    if select["arrived"] != 2:
        failures.append(f"select arrived {select['arrived']!r}, expected 2")
    if select["passed"] != 0:
        failures.append(f"select passed {select['passed']!r}, expected 0")
    if len(select["stopped"]) != 2:
        failures.append(f"select stopped {len(select['stopped'])!r} rows, expected 2")
    for stop in select["stopped"]:
        if stop["reason"] != "control:dry_run":
            failures.append(f"select stop {stop['id']!r} has reason {stop['reason']!r}, expected control:dry_run")


def check_plan_opens_no_socket(failures: list[str]) -> None:
    """Case 4: monkeypatch socket.socket and subprocess.run to raise, then
    run the plan in-process and confirm it still completes and returns 0."""

    def _boom_socket(*args, **kwargs):
        raise AssertionError("plan mode opened a socket")

    def _boom_subprocess(*args, **kwargs):
        raise AssertionError("plan mode called subprocess.run")

    original_socket = socket.socket
    original_run = subprocess.run
    socket.socket = _boom_socket
    subprocess.run = _boom_subprocess
    try:
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            rc = smoke.run_plan(DEPLOYMENT, as_json=False)
    finally:
        socket.socket = original_socket
        subprocess.run = original_run
    if rc != 0:
        failures.append(f"run_plan returned {rc} under monkeypatched socket/subprocess, expected 0")


def check_plan_imports_nothing_networked(failures: list[str]) -> None:
    """Case 5: after running the plan in-process, tools.linkedin.engine_client
    (WPU9's facade — the only thing this file lazily imports on --run) must
    never have been imported."""
    sys.modules.pop("tools.linkedin.engine_client", None)
    _capture_plan()
    if "tools.linkedin.engine_client" in sys.modules:
        failures.append("plan mode imported tools.linkedin.engine_client")


def check_plan_writes_nothing(failures: list[str]) -> None:
    """Case 6: tools/linkedin/runs/ is byte-for-byte the same directory
    listing before and after a plan run."""
    if not os.path.isdir(RUNS_DIR):
        os.makedirs(RUNS_DIR, exist_ok=True)
    before = sorted(os.listdir(RUNS_DIR))
    _capture_plan()
    _capture_plan(as_json=True)
    after = sorted(os.listdir(RUNS_DIR))
    if before != after:
        failures.append(f"tools/linkedin/runs/ changed by plan mode: before={before} after={after}")


def check_env_local_parser(failures: list[str]) -> None:
    """Case 7: the literal string from tools/linkedin/CLAUDE.md parses to
    the bare deployment name, with no file on disk involved."""
    literal = "dev:fine-ladybug-452 # team: nairon, project: gtm-hub"
    name = smoke.parse_deployment_value(literal)
    if name != "fine-ladybug-452":
        failures.append(f"parse_deployment_value({literal!r}) == {name!r}, expected 'fine-ladybug-452'")


def check_deployment_pin_keeps_prefix(failures: list[str]) -> None:
    """Case 8: `resolve_deployment_pin` (review finding — `--run` never
    pinned the deployment it actually talked to) keeps the `dev:`/`local:`
    prefix `resolve_deployment`'s bare name deliberately strips, and an
    explicit override with no prefix gets a `dev:` one assumed."""
    explicit_bare = smoke.resolve_deployment_pin("some-other-deployment")
    if explicit_bare != "dev:some-other-deployment":
        failures.append(
            f"resolve_deployment_pin('some-other-deployment') == {explicit_bare!r}, "
            f"expected 'dev:some-other-deployment'"
        )
    explicit_prefixed = smoke.resolve_deployment_pin("local:already-prefixed")
    if explicit_prefixed != "local:already-prefixed":
        failures.append(
            f"resolve_deployment_pin('local:already-prefixed') == {explicit_prefixed!r}, "
            f"expected it unchanged"
        )


def check_ledger_from_facade_report_reflects_a_real_failure(failures: list[str]) -> None:
    """Case 9: `_ledger_from_facade_report` (review finding — the persisted
    smoke report used to be built from the `--plan` fixture, so a failed
    real run was recorded as balanced) replays the ACTUAL facade stages —
    an unbalanced facade report must build an unbalanced ledger, never the
    fixture's permanent `balanced: true`."""
    unbalanced_facade_report = {
        "balanced": False,
        "applied": False,
        "stages": [
            {
                "name": "select",
                "arrived": 2,
                "passed": 0,
                "stopped": [{"id": "real-person-1", "reason": "control:dry_run", "detail": ""}],
                # Only 1 of 2 arrived rows accounted for — a genuinely
                # unbalanced stage, exactly what a real failed run looks like.
            }
        ],
    }
    led = smoke._ledger_from_facade_report(unbalanced_facade_report)
    if led.balanced():
        failures.append(
            "_ledger_from_facade_report built a BALANCED ledger from an unbalanced facade report"
        )

    balanced_facade_report = {
        "balanced": True,
        "applied": False,
        "stages": [
            {
                "name": "select",
                "arrived": 2,
                "passed": 0,
                "stopped": [
                    {"id": "real-person-1", "reason": "control:dry_run", "detail": ""},
                    {"id": "real-person-2", "reason": "control:dry_run", "detail": ""},
                ],
            }
        ],
    }
    led2 = smoke._ledger_from_facade_report(balanced_facade_report)
    if not led2.balanced():
        failures.append(
            "_ledger_from_facade_report built an UNBALANCED ledger from a balanced facade report"
        )


def check_write_failure_report_persists_a_file(failures: list[str]) -> None:
    """Case 10: `_write_failure_report` (review finding — a failed smoke used
    to write no run report at all) actually writes a file, with the failure
    reason recorded in it — into a throwaway directory, never
    `tools/linkedin/runs/`, so this test leaves nothing behind."""
    tmp_dir = tempfile.mkdtemp(prefix="smoke-failure-report-test-")
    try:
        started = "2026-01-01T00:00:00Z"
        path = smoke._write_failure_report(
            "fine-ladybug-452", started, reason="call1_could_not_run", detail="boom", directory=tmp_dir
        )
        if path is None or not os.path.isfile(path):
            failures.append(f"_write_failure_report did not write a file (path={path!r})")
            return
        with open(path) as f:
            written = f.read()
        if '"reason": "call1_could_not_run"' not in written:
            failures.append("_write_failure_report's persisted file is missing the failure reason")
        if '"balanced": true' not in written:
            failures.append(
                "_write_failure_report's empty ledger should still balance vacuously (no stage ran)"
            )
    finally:
        shutil.rmtree(tmp_dir, ignore_errors=True)


CHECKS = (
    check_plan_text_content,
    check_no_credential_printed,
    check_expected_report_balances,
    check_plan_opens_no_socket,
    check_plan_imports_nothing_networked,
    check_plan_writes_nothing,
    check_env_local_parser,
    check_deployment_pin_keeps_prefix,
    check_ledger_from_facade_report_reflects_a_real_failure,
    check_write_failure_report_persists_a_file,
)


def main() -> int:
    failures: list[str] = []
    for check in CHECKS:
        check(failures)
    if failures:
        print(f"FAIL — {len(failures)} failure(s):", file=sys.stderr)
        for f in failures:
            print(f"  - {f}", file=sys.stderr)
        return 1
    print(f"PASS — {len(CHECKS)} checks ok")
    return 0


if __name__ == "__main__":
    sys.exit(main())
