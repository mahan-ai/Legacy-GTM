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
import json
import shutil
import socket
import subprocess
import tempfile
import urllib.parse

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
    """Case 1: all seven variable names, both call lines, the ledger line."""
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


def check_deployment_pin_flag_carries_real_prefix(failures: list[str]) -> None:
    """Case 8b (review finding — `deploy.sh` strips the real `dev:`/`local:`
    prefix before ever handing smoke.py a `--deployment` value, so a
    `local:` deployment used to be silently re-pinned to a DIFFERENT
    `dev:` one in every real npx subprocess): `--deployment-pin` lets a
    caller state the exact prefixed value directly, bypassing the
    dev:-assuming guess entirely — this is what `deploy.sh`'s own
    `run_smoke()` now passes through as `$RAW_VALUE`."""
    args = smoke.build_arg_parser().parse_args(
        ["--run", "--deployment", "my-backend", "--deployment-pin", "local:my-backend"]
    )
    if args.deployment_pin != "local:my-backend":
        failures.append(f"--deployment-pin did not parse through: {args.deployment_pin!r}")
    # And omitting it entirely still falls back to the old dev:-assuming
    # guess, for a direct caller that never had a real prefix to carry.
    args_default = smoke.build_arg_parser().parse_args(["--run", "--deployment", "my-backend"])
    if args_default.deployment_pin is not None:
        failures.append(f"--deployment-pin default should be None, got {args_default.deployment_pin!r}")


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
    `tools/linkedin/runs/`, so this test leaves nothing behind.

    Also (review finding, second pass): the persisted shape must NOT be
    identical to a pass. An empty ledger has no stages, so `balanced` would
    read `true` by construction unless `_write_failure_report` folds the
    failure itself in as a `ledger_errors` entry — the same shape A1/A2
    define as PASS, on a run that never even reached the ledger."""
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
        if '"balanced": false' not in written:
            failures.append(
                "_write_failure_report's persisted report reads 'balanced': true — "
                "identical in shape to a pass, which is the review finding this case guards"
            )
    finally:
        shutil.rmtree(tmp_dir, ignore_errors=True)


# ------------------------------------------------- run_two_person_dry_slot,
# and run_smoke's real (--run) path, all with a stubbed opener/subprocess
# and zero network.

def _fake_orders_and_daily_opener():
    """A FakeOpener-shaped callable (`EngineClient`'s injected `Opener`):
    every POST /orders is accepted (201, echoing the posted orderKey), and
    GET /report/daily answers a balanced fixture. No network, no retries
    needed — the first attempt always resolves definitely."""

    def opener(request, timeout):
        method = request.get_method()
        path = urllib.parse.urlsplit(request.full_url).path
        if method == "POST" and path == "/orders":
            body = json.loads(request.data.decode("utf-8"))
            payload = {
                "orderKey": body["orderKey"],
                "enrollmentId": f"{body['campaignId']}#{body['personId']}",
                "created": True,
                "state": "planned",
            }
            return 201, json.dumps(payload).encode("utf-8")
        if method == "GET" and path == "/report/daily":
            payload = {"balanced": True, "date": "2026-09-19", "seats": []}
            return 200, json.dumps(payload).encode("utf-8")
        raise AssertionError(f"test opener: unexpected request {method} {path}")

    return opener


class _FakeCompletedProcess:
    """The two attributes `run_smoke` reads off a real `subprocess.run`
    result — `returncode` and `stdout` (and `stderr`, read on failure)."""

    def __init__(self, returncode: int = 0, stdout: str = "", stderr: str = "") -> None:
        self.returncode = returncode
        self.stdout = stdout
        self.stderr = stderr


def _fake_subprocess_run(dry_run_value: bool):
    """Answers `run_smoke`'s two subprocess shapes: `control:status` (call
    1, `global.dryRun` set to `dry_run_value`) and `env get NAME` (A4,
    always a non-empty fake value — never the point of these two tests, so
    always made to pass). Anything else is a bug in the test, not a real
    failure to swallow."""

    def fake_run(cmd, **kwargs):
        if "control:status" in cmd:
            payload = json.dumps({"now": 0, "global": {"dryRun": dry_run_value}})
            return _FakeCompletedProcess(returncode=0, stdout=payload)
        if "env" in cmd and "get" in cmd:
            return _FakeCompletedProcess(returncode=0, stdout="fake-value-not-real\n")
        raise AssertionError(f"test fake_run: unexpected command {cmd}")

    return fake_run


@contextlib.contextmanager
def _patched_subprocess_run(fake_run):
    original = smoke.subprocess.run
    smoke.subprocess.run = fake_run
    try:
        yield
    finally:
        smoke.subprocess.run = original


@contextlib.contextmanager
def _patched_run_two_person_dry_slot(fake_fn):
    original = smoke.run_two_person_dry_slot
    smoke.run_two_person_dry_slot = fake_fn
    try:
        yield
    finally:
        smoke.run_two_person_dry_slot = original


def _run_smoke_quietly(tmp_dir: str) -> int:
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf), contextlib.redirect_stderr(buf):
        return smoke.run_smoke(DEPLOYMENT, f"dev:{DEPLOYMENT}", as_json=False, directory=tmp_dir)


def check_run_two_person_dry_slot_success(failures: list[str]) -> None:
    """Case 11: a fake opener returning two accepted orders and a balanced
    daily report — zero network — proves `run_two_person_dry_slot` itself,
    called directly, not through `run_smoke`: balanced True, applied
    False, select arrives 2 / passes 0 / stops 2, every stop
    `control:dry_run` (no new reason code, per the unit brief)."""
    from tools.linkedin import engine_client

    client = engine_client.EngineClient(
        base_url="https://fake.engine.test", api_key="test-facade-key",
        dry_run=False, opener=_fake_orders_and_daily_opener(),
    )
    report = smoke.run_two_person_dry_slot(client, now_ms=1_700_000_000_000)
    if report.get("balanced") is not True:
        failures.append(f"run_two_person_dry_slot()['balanced'] == {report.get('balanced')!r}, expected True")
    if report.get("applied") is not False:
        failures.append(f"run_two_person_dry_slot()['applied'] == {report.get('applied')!r}, expected False")
    stages = {s["name"]: s for s in report.get("stages", [])}
    select = stages.get("select")
    if select is None:
        failures.append("run_two_person_dry_slot() report has no 'select' stage")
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
    order_outcomes = report.get("report", {}).get("order_outcomes", [])
    if len(order_outcomes) != 2:
        failures.append(f"order_outcomes has {len(order_outcomes)!r} entries, expected 2")
    elif not all(o.get("pipe_ok") is True for o in order_outcomes):
        failures.append(f"a real 201 create should be pipe_ok, got {order_outcomes!r}")


def _order_status_opener(status: int, body: dict):
    """A FakeOpener answering POST /orders with a fixed `status`/`body` and
    GET /report/daily with a balanced fixture — used to prove
    `run_two_person_dry_slot`'s order-outcome classification (review
    finding: nothing used to read the order outcome at all)."""

    def opener(request, timeout):
        method = request.get_method()
        path = urllib.parse.urlsplit(request.full_url).path
        if method == "POST" and path == "/orders":
            return status, json.dumps(body).encode("utf-8")
        if method == "GET" and path == "/report/daily":
            payload = {"balanced": True, "date": "2026-09-19", "seats": []}
            return 200, json.dumps(payload).encode("utf-8")
        raise AssertionError(f"test opener: unexpected request {method} {path}")

    return opener


def check_order_malformed_is_pipe_ok(failures: list[str]) -> None:
    """Case 11b (review finding): `order:malformed` (the fixture campaign/
    seat not existing on the target deployment — this module's own
    documented, expected shape, since nothing creates them) is a DEFINITE,
    well-formed answer and must be recorded pipe_ok — the pipe reached the
    facade, authenticated, and got a structural answer back."""
    from tools.linkedin import engine_client

    client = engine_client.EngineClient(
        base_url="https://fake.engine.test", api_key="test-facade-key", dry_run=False,
        opener=_order_status_opener(
            400, {"outcome": "refused", "code": "order:malformed", "detail": "unknown seat"}
        ),
    )
    report = smoke.run_two_person_dry_slot(client, now_ms=1_700_000_000_000)
    order_outcomes = report.get("report", {}).get("order_outcomes", [])
    if len(order_outcomes) != 2:
        failures.append(f"order_outcomes has {len(order_outcomes)!r} entries, expected 2")
        return
    if not all(o.get("pipe_ok") is True for o in order_outcomes):
        failures.append(f"order:malformed should be pipe_ok, got {order_outcomes!r}")


def check_engine_unauthorized_is_not_pipe_ok(failures: list[str]) -> None:
    """Case 11c (review finding's own concrete failure example): a 401 —
    `engine:unauthorized`, the exact shape a wrong `ENGINE_FACADE_KEY`
    produces — must NOT be recorded pipe_ok. Before this fix it was
    indistinguishable from `order:malformed` because nothing read the
    outcome at all."""
    from tools.linkedin import engine_client

    client = engine_client.EngineClient(
        base_url="https://fake.engine.test", api_key="wrong-key", dry_run=False,
        opener=_order_status_opener(401, {}),
    )
    report = smoke.run_two_person_dry_slot(client, now_ms=1_700_000_000_000)
    order_outcomes = report.get("report", {}).get("order_outcomes", [])
    if len(order_outcomes) != 2:
        failures.append(f"order_outcomes has {len(order_outcomes)!r} entries, expected 2")
        return
    if any(o.get("pipe_ok") for o in order_outcomes):
        failures.append(f"engine:unauthorized must never be pipe_ok, got {order_outcomes!r}")


def _build_facade_report_with_order_outcomes(pipe_ok_values: list[bool]) -> dict:
    """Assembles a `run_two_person_dry_slot()`-shaped report by hand — real
    ledger, real `build_report` — with `order_outcomes` set directly, so
    `run_smoke`'s A5 gating can be tested without a real HTTP round trip."""
    led = smoke.Ledger("linkedin", smoke.REASONS, smoke.FLAGS)
    stg = led.stage("select")
    stg.arrive(smoke.FIXTURE_PERSON_IDS)
    for person_id in smoke.FIXTURE_PERSON_IDS:
        stg.stop(person_id, "control:dry_run", "test")
    return smoke.build_report(
        tool="linkedin", label="wpu11-two-person-dry-slot", ledger=led,
        started="2026-01-01T00:00:00Z", ended="2026-01-01T00:00:01Z", applied=False,
        extra={"order_outcomes": [
            {"person_id": pid, "pipe_ok": ok, "outcome": "x", "detail": ""}
            for pid, ok in zip(smoke.FIXTURE_PERSON_IDS, pipe_ok_values)
        ]},
    )


def check_run_smoke_a5_fails_on_bad_order_outcome(failures: list[str]) -> None:
    """Case 11d (review finding — nothing read the order outcome, so
    passed=True by construction regardless): A5 must fail the whole smoke
    when one fixture person's order outcome was NOT pipe_ok, even when
    A1-A4 all read clean."""
    bad_report = _build_facade_report_with_order_outcomes([True, False])
    tmp_dir = tempfile.mkdtemp(prefix="smoke-a5-fail-test-")
    try:
        with _patched_subprocess_run(_fake_subprocess_run(True)), \
             _patched_run_two_person_dry_slot(lambda client, *, now_ms: dict(bad_report)):
            rc = _run_smoke_quietly(tmp_dir)
        if rc != 1:
            failures.append(f"run_smoke returned {rc} with a non-pipe_ok order outcome, expected 1 (A5)")
        written = sorted(name for name in os.listdir(tmp_dir) if name.endswith(".json"))
        if not written:
            failures.append("run_smoke wrote no report for the A5-failure case")
        else:
            with open(os.path.join(tmp_dir, written[0])) as f:
                content = f.read()
            if '"A5": false' not in content:
                failures.append("persisted report does not record A5 as false")
    finally:
        shutil.rmtree(tmp_dir, ignore_errors=True)


def check_run_smoke_passes_when_order_outcomes_all_pipe_ok(failures: list[str]) -> None:
    """Case 11e — the mirror of 11d: all-pipe_ok order outcomes (e.g. both
    fixture people hit the expected order:malformed) must not sink an
    otherwise-clean smoke."""
    good_report = _build_facade_report_with_order_outcomes([True, True])
    tmp_dir = tempfile.mkdtemp(prefix="smoke-a5-pass-test-")
    try:
        with _patched_subprocess_run(_fake_subprocess_run(True)), \
             _patched_run_two_person_dry_slot(lambda client, *, now_ms: dict(good_report)):
            rc = _run_smoke_quietly(tmp_dir)
        if rc != 0:
            failures.append(f"run_smoke returned {rc} with all-pipe_ok order outcomes, expected 0")
    finally:
        shutil.rmtree(tmp_dir, ignore_errors=True)


def check_run_smoke_refuses_when_server_dry_run_not_engaged(failures: list[str]) -> None:
    """Case 12: `control:status` returning `global.dryRun = false` must
    make `run_smoke` exit 1 AND persist a report — before anything is
    posted, since the facade's shared secret cannot read the control
    document itself and `run_smoke` is the only place this can be
    checked (PRD §3.2)."""
    tmp_dir = tempfile.mkdtemp(prefix="smoke-refusal-report-test-")
    try:
        with _patched_subprocess_run(_fake_subprocess_run(False)):
            rc = _run_smoke_quietly(tmp_dir)
        if rc != 1:
            failures.append(f"run_smoke returned {rc} when server dryRun is false, expected 1")
        written = sorted(name for name in os.listdir(tmp_dir) if name.endswith(".json"))
        if not written:
            failures.append(f"run_smoke wrote no report file when refusing (tmp dir has {os.listdir(tmp_dir)})")
            return
        with open(os.path.join(tmp_dir, written[0])) as f:
            content = f.read()
        if '"reason": "control_dry_run_not_engaged"' not in content:
            failures.append("persisted refusal report is missing reason control_dry_run_not_engaged")
    finally:
        shutil.rmtree(tmp_dir, ignore_errors=True)


def check_run_smoke_unbalanced_facade_report_persists_a_real_ledger(failures: list[str]) -> None:
    """Case 13: a facade report claiming `arrived: 3` with only 2 accounted
    rows must fail A3, exit 1, still persist a report, and the persisted
    ledger must show a REAL unbalanced stage — the `-unaccounted-` row
    `_ledger_from_facade_report` adds when it re-verifies the facade's own
    (here, falsely optimistic) `balanced: true` claim — never a
    balanced-by-construction one. `run_two_person_dry_slot` itself always
    arrives exactly `len(FIXTURE_PERSON_IDS)`, so this shape is only
    reachable by monkeypatching it, standing in for a genuinely broken
    facade run."""
    broken_report = {
        "tool": "linkedin",
        "applied": False,
        "stages": [
            {
                "name": "select",
                "arrived": 3,
                "passed": 0,
                "stopped": [
                    {"id": "real-person-1", "reason": "control:dry_run", "detail": ""},
                    {"id": "real-person-2", "reason": "control:dry_run", "detail": ""},
                ],
            }
        ],
        "balanced": True,  # the facade's own false claim — never trusted blind
    }
    tmp_dir = tempfile.mkdtemp(prefix="smoke-unbalanced-report-test-")
    try:
        with _patched_subprocess_run(_fake_subprocess_run(True)), \
             _patched_run_two_person_dry_slot(lambda client, *, now_ms: dict(broken_report)):
            rc = _run_smoke_quietly(tmp_dir)
        if rc != 1:
            failures.append(f"run_smoke returned {rc} for an unbalanced facade report, expected 1")
        written = sorted(name for name in os.listdir(tmp_dir) if name.endswith(".json"))
        if not written:
            failures.append(f"run_smoke wrote no report file for the unbalanced case (tmp dir has {os.listdir(tmp_dir)})")
            return
        with open(os.path.join(tmp_dir, written[0])) as f:
            content = f.read()
        if '"balanced": false' not in content:
            failures.append(
                "persisted unbalanced-case report claims balanced overall — "
                "the real ledger re-verify (_ledger_from_facade_report) was bypassed"
            )
        if "-unaccounted-" not in content:
            failures.append(
                "persisted unbalanced-case report has no -unaccounted- row — "
                "looks balanced by construction, not a real re-verify"
            )
    finally:
        shutil.rmtree(tmp_dir, ignore_errors=True)


def check_no_dry_run_two_person_slot_reference(failures: list[str]) -> None:
    """Case 14: AttributeError regression guard — `engine_client.py` has no
    module-level `dry_run_two_person_slot`, and never should be called as
    if it did."""
    smoke_path = os.path.join(REPO_ROOT, "tools", "linkedin", "deploy", "smoke.py")
    with open(smoke_path) as f:
        source = f.read()
    if "dry_run_two_person_slot" in source:
        failures.append("smoke.py still references dry_run_two_person_slot (the bug this unit fixes)")


def check_declared_vars_match_convex_config(failures: list[str]) -> None:
    """WPU16: A4 reads back exactly what `convex/convex.config.ts` declares
    — the Nairon Slack app's SLACK_BOT_TOKEN and SLACK_ALERTS_CHANNEL, never
    the retired SLACK_WEBHOOK_URL. Parsed from the config file's own env
    block, so the two lists cannot drift apart silently."""
    import re

    config_path = os.path.join(REPO_ROOT, "tools", "linkedin", "convex", "convex.config.ts")
    with open(config_path) as f:
        source = f.read()
    block = re.search(r"env:\s*\{(.*?)\}", source, re.DOTALL)
    if block is None:
        failures.append("convex.config.ts: no env block found")
        return
    declared = set(re.findall(r"^\s*([A-Z_]+)\s*:", block.group(1), re.MULTILINE))
    if declared != set(smoke.DECLARED_VARS):
        failures.append(
            f"smoke.DECLARED_VARS {sorted(smoke.DECLARED_VARS)} != convex.config.ts env {sorted(declared)}"
        )
    for name in ("SLACK_BOT_TOKEN", "SLACK_ALERTS_CHANNEL"):
        if name not in smoke.DECLARED_VARS:
            failures.append(f"smoke.DECLARED_VARS is missing {name}")
    if "SLACK_WEBHOOK_URL" in smoke.DECLARED_VARS or "SLACK_WEBHOOK_URL" in declared:
        failures.append("SLACK_WEBHOOK_URL is still declared (retired by WPU16)")
    if len(smoke.DECLARED_VARS) != len(set(smoke.DECLARED_VARS)):
        failures.append("smoke.DECLARED_VARS carries a duplicate name")


CHECKS = (
    check_plan_text_content,
    check_no_credential_printed,
    check_expected_report_balances,
    check_plan_opens_no_socket,
    check_plan_imports_nothing_networked,
    check_plan_writes_nothing,
    check_env_local_parser,
    check_deployment_pin_keeps_prefix,
    check_deployment_pin_flag_carries_real_prefix,
    check_ledger_from_facade_report_reflects_a_real_failure,
    check_write_failure_report_persists_a_file,
    check_run_two_person_dry_slot_success,
    check_order_malformed_is_pipe_ok,
    check_engine_unauthorized_is_not_pipe_ok,
    check_run_smoke_a5_fails_on_bad_order_outcome,
    check_run_smoke_passes_when_order_outcomes_all_pipe_ok,
    check_run_smoke_refuses_when_server_dry_run_not_engaged,
    check_run_smoke_unbalanced_facade_report_persists_a_real_ledger,
    check_no_dry_run_two_person_slot_reference,
    check_declared_vars_match_convex_config,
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
