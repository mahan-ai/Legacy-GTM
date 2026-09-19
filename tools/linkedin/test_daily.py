"""
`python3 -m tools.linkedin.test_daily` — the house self-test style used by
`test_reasons.py` / `test_timezones.py`: a plain script with asserts, a
`main()` that counts checks and exits non-zero on failure, no pytest, no
network anywhere (every case here drives `daily.run()` with a fake client
and, where a Slack line would post, a fake `opener` — never a real socket).

Covers the unit spec's required cases: a balanced report writes the exact
bytes and exits 0; an unbalanced stage still writes the file, prints the
ledger, and exits 1; a second run for the same date overwrites rather than
creating a `-2` file; a missing route posts exactly one Slack line and
writes nothing; a 27h-old heartbeat posts and exits 1; a 25h-old heartbeat
posts nothing and exits 0; `--dry-run` posts nothing anywhere; the
fake-facade report round-trips through the writer unchanged; the webhook
URL never leaks to stdout/stderr/the file; and a `stops`-keyed stage is
called out as a contract break, not silently treated as balanced.
"""
from __future__ import annotations

import contextlib
import copy
import io
import json
import os
import sys
import tempfile
from datetime import datetime, timedelta, timezone

from tools.linkedin import daily
from tools.linkedin.engine_client import EngineRejected, EngineUnknown

DATE = "2026-09-17"
FIXTURE_WEBHOOK_URL = "https://hooks.slack.example/services/T00/B00/faketoken0000nevershown"


def _fail(failures: list[str], msg: str) -> None:
    failures.append(msg)


@contextlib.contextmanager
def _isolated_runs():
    """Swaps `report.RUNS_DIR` (the seam `daily.write_daily_report` reads
    through `report_mod.runs_dir`) for a fresh tempdir, restored even if
    the block raises. Never touches the real `tools/linkedin/runs/`."""
    from tools.ingest import report as report_mod
    original = report_mod.RUNS_DIR
    with tempfile.TemporaryDirectory() as tmp:
        report_mod.RUNS_DIR = tmp
        try:
            yield tmp
        finally:
            report_mod.RUNS_DIR = original


@contextlib.contextmanager
def _captured_output():
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        yield out, err


@contextlib.contextmanager
def _env_webhook(url: str):
    original = os.environ.get("SLACK_WEBHOOK_URL")
    os.environ["SLACK_WEBHOOK_URL"] = url
    try:
        yield
    finally:
        if original is None:
            os.environ.pop("SLACK_WEBHOOK_URL", None)
        else:
            os.environ["SLACK_WEBHOOK_URL"] = original


class _FakeClient:
    """`report_daily(date) -> dict`, the one method a real facade or
    `FakeFacade` exposes — returns a fixed, caller-supplied report."""

    def __init__(self, report: dict) -> None:
        self._report = report
        self.calls: list[str] = []

    def report_daily(self, date: str) -> dict:
        self.calls.append(date)
        return self._report


class _RaisingClient:
    def __init__(self, exc: Exception) -> None:
        self._exc = exc

    def report_daily(self, date: str) -> dict:
        raise self._exc


class _FakeOpener:
    """Records every call instead of touching the network — the injection
    seam `notify_slack(..., opener=...)` and `engine_client.Opener` share."""

    def __init__(self) -> None:
        self.calls: list[tuple[str, bytes]] = []

    def __call__(self, request, timeout) -> None:
        self.calls.append((request.full_url, request.data or b""))


def _fresh_report(date: str = DATE) -> dict:
    """A balanced, fully populated report with a fresh heartbeat — built
    from `daily`'s own fake-facade generator so it matches the real
    contract shape (C) exactly, then used as the seed every test mutates."""
    return daily._build_fake_report(date, "daily-rollup")


def _set_heartbeat_age(report: dict, hours: float) -> dict:
    report = copy.deepcopy(report)
    now_ms = int(datetime.now(timezone.utc).timestamp() * 1000)
    report["report"]["heartbeat"]["generatedAtMs"] = now_ms - int(hours * 3_600_000)
    return report


def _read(path: str) -> str:
    with open(path, "r") as f:
        return f.read()


# ---------------------------------------------------------------------------
# 1. Balanced report: exact bytes, exit 0
# ---------------------------------------------------------------------------

def check_balanced_writes_exact_bytes(failures: list[str]) -> None:
    report = _fresh_report()
    client = _FakeClient(report)
    with _isolated_runs():
        with _captured_output() as (out, _err):
            rc = daily.run(date=DATE, dry_run=True, client=client)
        if rc != 0:
            _fail(failures, f"balanced report: expected exit 0, got {rc}")
        path = os.path.join(daily.report_mod.runs_dir(daily.TOOL_NAME), f"{DATE}-daily.json")
        if not os.path.exists(path):
            _fail(failures, f"balanced report: {path} was not written")
            return
        expected = json.dumps(report, indent=1) + "\n"
        actual = _read(path)
        if actual != expected:
            _fail(failures, "balanced report: written bytes are not byte-for-byte build_report's format")
        if "wrote " not in out.getvalue():
            _fail(failures, "balanced report: expected a summary line on stdout")


# ---------------------------------------------------------------------------
# 2. Unbalanced stage: file still written, ledger printed, exit 1
# ---------------------------------------------------------------------------

def check_unbalanced_still_writes_and_prints_ledger(failures: list[str]) -> None:
    report = copy.deepcopy(_fresh_report())
    # Break `select`: passed count no longer accounts for arrived - stopped.
    report["stages"][0]["passed"] = 3
    report["balanced"] = False
    report["unbalanced"] = ["select: arrived 12 != passed 3 + stopped 2"]
    client = _FakeClient(report)
    with _isolated_runs():
        with _captured_output() as (out, _err):
            rc = daily.run(date=DATE, dry_run=True, client=client)
        if rc != 1:
            _fail(failures, f"unbalanced report: expected exit 1, got {rc}")
        path = os.path.join(daily.report_mod.runs_dir(daily.TOOL_NAME), f"{DATE}-daily.json")
        if not os.path.exists(path):
            _fail(failures, "unbalanced report: file must still be written (ledger law)")
        printed = out.getvalue()
        if "select  arrived 12  passed 3  stopped 2  UNBALANCED" not in printed:
            _fail(failures, f"unbalanced report: rendered ledger line missing from stdout: {printed!r}")
        if "-- select stopped, by reason --" not in printed:
            _fail(failures, "unbalanced report: expected a 'stopped, by reason' block")
        if "select: arrived 12 != passed 3 + stopped 2" not in printed:
            _fail(failures, "unbalanced report: expected the unbalanced string echoed to stdout")


# ---------------------------------------------------------------------------
# 3. Second run for the same date overwrites, never `-daily-2.json`
# ---------------------------------------------------------------------------

def check_same_date_overwrites(failures: list[str]) -> None:
    report_a = _fresh_report()
    report_b = copy.deepcopy(report_a)
    report_b["run_id"] = "2026-09-17-daily-rollup-second"
    with _isolated_runs():
        with _captured_output():
            daily.run(date=DATE, dry_run=True, client=_FakeClient(report_a))
            daily.run(date=DATE, dry_run=True, client=_FakeClient(report_b))
        directory = daily.report_mod.runs_dir(daily.TOOL_NAME)
        names = sorted(os.listdir(directory))
        if names != [f"{DATE}-daily.json"]:
            _fail(failures, f"same-date re-run: expected exactly one file, got {names}")
            return
        on_disk = json.loads(_read(os.path.join(directory, f"{DATE}-daily.json")))
        if on_disk.get("run_id") != "2026-09-17-daily-rollup-second":
            _fail(failures, "same-date re-run: file was not overwritten with the second pull")


# ---------------------------------------------------------------------------
# 4. Missing/unreachable route: exactly one Slack line, nothing written
# ---------------------------------------------------------------------------

def check_missing_route_posts_and_writes_nothing(failures: list[str]) -> None:
    opener = _FakeOpener()
    client = _RaisingClient(EngineUnknown("engine transport error: URLError"))
    with _isolated_runs():
        with _env_webhook(FIXTURE_WEBHOOK_URL):
            with _captured_output() as (out, err):
                rc = daily.run(date=DATE, dry_run=False, client=client, opener=opener)
        directory = daily.report_mod.runs_dir(daily.TOOL_NAME)
        if os.path.isdir(directory) and os.listdir(directory):
            _fail(failures, f"missing route: expected nothing written, found {os.listdir(directory)}")
        if rc != 1:
            _fail(failures, f"missing route: expected exit 1, got {rc}")
        if len(opener.calls) != 1:
            _fail(failures, f"missing route: expected exactly one Slack POST, got {len(opener.calls)}")
        if opener.calls and FIXTURE_WEBHOOK_URL not in opener.calls[0][0]:
            _fail(failures, "missing route: the one POST did not target the configured webhook")
        # Also try the same route error as EngineRejected (a definite 4xx),
        # which the CLI treats the same way — unreachable-or-rejected.
        opener2 = _FakeOpener()
        client2 = _RaisingClient(EngineRejected("rejected", code="engine:unauthorized", status=401))
        with _env_webhook(FIXTURE_WEBHOOK_URL):
            with _captured_output():
                rc2 = daily.run(date=DATE, dry_run=False, client=client2, opener=opener2)
        if rc2 != 1 or len(opener2.calls) != 1:
            _fail(failures, "missing route (rejected variant): expected exit 1 and one Slack POST")


# ---------------------------------------------------------------------------
# 5/6. Heartbeat age: 27h stale, 25h fresh
# ---------------------------------------------------------------------------

def check_stale_heartbeat_27h(failures: list[str]) -> None:
    report = _set_heartbeat_age(_fresh_report(), 27)
    opener = _FakeOpener()
    client = _FakeClient(report)
    with _isolated_runs():
        with _env_webhook(FIXTURE_WEBHOOK_URL):
            with _captured_output():
                rc = daily.run(date=DATE, dry_run=False, client=client, opener=opener)
        path = os.path.join(daily.report_mod.runs_dir(daily.TOOL_NAME), f"{DATE}-daily.json")
        if not os.path.exists(path):
            _fail(failures, "27h heartbeat: file must still be written")
        if rc != 1:
            _fail(failures, f"27h heartbeat: expected exit 1, got {rc}")
        if len(opener.calls) != 1:
            _fail(failures, f"27h heartbeat: expected exactly one Slack POST, got {len(opener.calls)}")


def check_fresh_heartbeat_25h(failures: list[str]) -> None:
    report = _set_heartbeat_age(_fresh_report(), 25)
    opener = _FakeOpener()
    client = _FakeClient(report)
    with _isolated_runs():
        with _env_webhook(FIXTURE_WEBHOOK_URL):
            with _captured_output():
                rc = daily.run(date=DATE, dry_run=False, client=client, opener=opener)
        if rc != 0:
            _fail(failures, f"25h heartbeat: expected exit 0, got {rc}")
        if opener.calls:
            _fail(failures, f"25h heartbeat: expected no Slack POST, got {opener.calls}")


# ---------------------------------------------------------------------------
# 7. --dry-run posts nothing, in every path above
# ---------------------------------------------------------------------------

def check_dry_run_posts_nothing_anywhere(failures: list[str]) -> None:
    scenarios = [
        ("missing route", _RaisingClient(EngineUnknown("boom"))),
        ("stale heartbeat", _FakeClient(_set_heartbeat_age(_fresh_report(), 27))),
        ("unbalanced", _FakeClient(_unbalanced_report())),
    ]
    for name, client in scenarios:
        opener = _FakeOpener()
        with _isolated_runs():
            with _env_webhook(FIXTURE_WEBHOOK_URL):
                with _captured_output() as (out, _err):
                    daily.run(date=DATE, dry_run=True, client=client, opener=opener)
        if opener.calls:
            _fail(failures, f"dry-run/{name}: expected no Slack POST, got {opener.calls}")
        if FIXTURE_WEBHOOK_URL in out.getvalue():
            _fail(failures, f"dry-run/{name}: webhook URL leaked to stdout")


def _unbalanced_report() -> dict:
    report = copy.deepcopy(_fresh_report())
    report["stages"][0]["passed"] = 3
    report["balanced"] = False
    report["unbalanced"] = ["select: arrived 12 != passed 3 + stopped 2"]
    return report


# ---------------------------------------------------------------------------
# 8. Fake-facade report round-trips through the writer unchanged
# ---------------------------------------------------------------------------

def check_fake_facade_round_trips(failures: list[str]) -> None:
    facade = daily.FakeFacade()
    produced = facade.report_daily(DATE)
    client = _FakeClient(produced)
    with _isolated_runs():
        with _captured_output():
            rc = daily.run(date=DATE, dry_run=True, client=client)
        if rc != 0:
            _fail(failures, f"fake-facade round trip: expected exit 0, got {rc}")
        path = os.path.join(daily.report_mod.runs_dir(daily.TOOL_NAME), f"{DATE}-daily.json")
        on_disk = json.loads(_read(path))
        if on_disk != produced:
            _fail(failures, "fake-facade round trip: written report differs from what report_daily() produced")
        if on_disk.get("report", {}).get("source") != "fake_facade":
            _fail(failures, "fake-facade round trip: report.source must be 'fake_facade'")
        if on_disk.get("applied") is not False:
            _fail(failures, "fake-facade round trip: top-level applied must be False")


# ---------------------------------------------------------------------------
# 9. SLACK_WEBHOOK_URL never appears in stdout, stderr, or the written file
# ---------------------------------------------------------------------------

def check_webhook_url_never_leaks(failures: list[str]) -> None:
    scenarios = [
        ("balanced, no-dry-run", _FakeClient(_fresh_report()), False),
        ("unbalanced, no-dry-run", _FakeClient(_unbalanced_report()), False),
        ("stale heartbeat, no-dry-run", _FakeClient(_set_heartbeat_age(_fresh_report(), 27)), False),
        ("missing route, no-dry-run", _RaisingClient(EngineUnknown("boom")), False),
        ("balanced, dry-run", _FakeClient(_fresh_report()), True),
    ]
    for name, client, dry_run in scenarios:
        opener = _FakeOpener()
        with _isolated_runs() as tmp:
            with _env_webhook(FIXTURE_WEBHOOK_URL):
                with _captured_output() as (out, err):
                    daily.run(date=DATE, dry_run=dry_run, client=client, opener=opener)
            for root, _dirs, files in os.walk(tmp):
                for name_ in files:
                    text = _read(os.path.join(root, name_))
                    if FIXTURE_WEBHOOK_URL in text:
                        _fail(failures, f"{name}: webhook URL leaked into a written file")
            if FIXTURE_WEBHOOK_URL in out.getvalue():
                _fail(failures, f"{name}: webhook URL leaked to stdout")
            if FIXTURE_WEBHOOK_URL in err.getvalue():
                _fail(failures, f"{name}: webhook URL leaked to stderr")
        for _url, body in opener.calls:
            if FIXTURE_WEBHOOK_URL.encode() in body:
                _fail(failures, f"{name}: webhook URL leaked into the POST body")


# ---------------------------------------------------------------------------
# 10. `stops` instead of `stopped` is a contract break, not silent success
# ---------------------------------------------------------------------------

def check_stops_key_is_a_contract_break(failures: list[str]) -> None:
    report = copy.deepcopy(_fresh_report())
    broken = dict(report["stages"][0])
    broken["stops"] = broken.pop("stopped")
    report["stages"][0] = broken
    client = _FakeClient(report)
    with _isolated_runs():
        with _captured_output() as (_out, err):
            rc = daily.run(date=DATE, dry_run=True, client=client)
        if rc != 1:
            _fail(failures, f"'stops' contract break: expected exit 1, got {rc}")
        if "stops" not in err.getvalue() or "stopped" not in err.getvalue():
            _fail(failures, f"'stops' contract break: expected stderr to name both keys, got {err.getvalue()!r}")


def main() -> int:
    failures: list[str] = []
    checks = [
        check_balanced_writes_exact_bytes,
        check_unbalanced_still_writes_and_prints_ledger,
        check_same_date_overwrites,
        check_missing_route_posts_and_writes_nothing,
        check_stale_heartbeat_27h,
        check_fresh_heartbeat_25h,
        check_dry_run_posts_nothing_anywhere,
        check_fake_facade_round_trips,
        check_webhook_url_never_leaks,
        check_stops_key_is_a_contract_break,
    ]
    for check in checks:
        check(failures)

    if failures:
        print(f"FAIL: {len(failures)} check(s) failed in test_daily", file=sys.stderr)
        for failure in failures:
            print(f"  - {failure}", file=sys.stderr)
        return 1

    print(f"PASS: {len(checks)} check(s) OK (tools/linkedin/daily.py)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
