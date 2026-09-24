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
fake-facade report round-trips through the writer unchanged; the bot
token never leaks to stdout/stderr/the file/the POST body; and a
`stops`-keyed stage is called out as a contract break, not silently
treated as balanced.

WPU16 (decisions.md 2026-09-24): the Slack line posts through the Nairon
Slack app (`chat.postMessage`, Bearer SLACK_BOT_TOKEN, SLACK_ALERTS_CHANNEL).
Added cases: the request shape; HTTP 200 with `ok: false` is NOT delivered
and is named on stderr; a 429 is one POST, never retried, with its
Retry-After; an unreadable body is undelivered; a missing token posts
nothing.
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
# Fixture values only — never the real app's token or channel.
FIXTURE_BOT_TOKEN = "xoxb-fixture-000000000000-faketokennevershown"
FIXTURE_CHANNEL = "C0FIXTUREALERTS"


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
def _env_slack(token: str = FIXTURE_BOT_TOKEN, channel: str = FIXTURE_CHANNEL):
    """Sets SLACK_BOT_TOKEN / SLACK_ALERTS_CHANNEL for the block, restoring
    (or removing) both afterwards. An empty string unsets the variable."""
    names = {"SLACK_BOT_TOKEN": token, "SLACK_ALERTS_CHANNEL": channel}
    originals = {name: os.environ.get(name) for name in names}
    for name, value in names.items():
        if value:
            os.environ[name] = value
        else:
            os.environ.pop(name, None)
    try:
        yield
    finally:
        for name, original in originals.items():
            if original is None:
                os.environ.pop(name, None)
            else:
                os.environ[name] = original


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


SLACK_OK_BODY = b'{"ok":true,"channel":"C0FIXTUREALERTS","ts":"1.0"}'


class _FakeOpener:
    """Records every call instead of touching the network — the
    `notify_slack(..., opener=...)` seam — and answers like Slack's
    chat.postMessage: `(status, body, headers)`, 200 `{"ok": true}` unless
    told otherwise."""

    def __init__(self, status: int = 200, body: bytes = SLACK_OK_BODY,
                 headers: dict | None = None) -> None:
        self.calls: list[tuple[str, bytes]] = []
        self.auth_headers: list[str] = []
        self._reply = (status, body, headers or {})

    def __call__(self, request, timeout):
        self.calls.append((request.full_url, request.data or b""))
        self.auth_headers.append(request.get_header("Authorization") or "")
        return self._reply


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
        with _env_slack():
            with _captured_output() as (out, err):
                rc = daily.run(date=DATE, dry_run=False, client=client, opener=opener)
        directory = daily.report_mod.runs_dir(daily.TOOL_NAME)
        if os.path.isdir(directory) and os.listdir(directory):
            _fail(failures, f"missing route: expected nothing written, found {os.listdir(directory)}")
        if rc != 1:
            _fail(failures, f"missing route: expected exit 1, got {rc}")
        if len(opener.calls) != 1:
            _fail(failures, f"missing route: expected exactly one Slack POST, got {len(opener.calls)}")
        if opener.calls and opener.calls[0][0] != daily.SLACK_POST_MESSAGE_URL:
            _fail(failures, "missing route: the one POST did not target chat.postMessage")
        # Also try the same route error as EngineRejected (a definite 4xx),
        # which the CLI treats the same way — unreachable-or-rejected.
        opener2 = _FakeOpener()
        client2 = _RaisingClient(EngineRejected("rejected", code="engine:unauthorized", status=401))
        with _env_slack():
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
        with _env_slack():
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
        with _env_slack():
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
            with _env_slack():
                with _captured_output() as (out, _err):
                    daily.run(date=DATE, dry_run=True, client=client, opener=opener)
        if opener.calls:
            _fail(failures, f"dry-run/{name}: expected no Slack POST, got {opener.calls}")
        if FIXTURE_BOT_TOKEN in out.getvalue():
            _fail(failures, f"dry-run/{name}: bot token leaked to stdout")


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
# 9. SLACK_BOT_TOKEN never appears in stdout, stderr, the written file, or
#    the POST body (it belongs in the Authorization header only). Covers the
#    undelivered paths too: ok:false and a 429 print a stderr line.
# ---------------------------------------------------------------------------

def check_bot_token_never_leaks(failures: list[str]) -> None:
    stale = lambda: _FakeClient(_set_heartbeat_age(_fresh_report(), 27))  # noqa: E731
    scenarios = [
        ("balanced, no-dry-run", _FakeClient(_fresh_report()), False, _FakeOpener()),
        ("unbalanced, no-dry-run", _FakeClient(_unbalanced_report()), False, _FakeOpener()),
        ("stale heartbeat, no-dry-run", stale(), False, _FakeOpener()),
        ("missing route, no-dry-run", _RaisingClient(EngineUnknown("boom")), False, _FakeOpener()),
        ("balanced, dry-run", _FakeClient(_fresh_report()), True, _FakeOpener()),
        ("stale heartbeat, slack ok:false", stale(), False,
         _FakeOpener(body=b'{"ok":false,"error":"invalid_auth"}')),
        ("stale heartbeat, slack 429", stale(), False,
         _FakeOpener(status=429, body=b'{"ok":false,"error":"ratelimited"}', headers={"Retry-After": "30"})),
    ]
    for name, client, dry_run, opener in scenarios:
        with _isolated_runs() as tmp:
            with _env_slack():
                with _captured_output() as (out, err):
                    daily.run(date=DATE, dry_run=dry_run, client=client, opener=opener)
            for root, _dirs, files in os.walk(tmp):
                for name_ in files:
                    text = _read(os.path.join(root, name_))
                    if FIXTURE_BOT_TOKEN in text:
                        _fail(failures, f"{name}: bot token leaked into a written file")
            if FIXTURE_BOT_TOKEN in out.getvalue():
                _fail(failures, f"{name}: bot token leaked to stdout")
            if FIXTURE_BOT_TOKEN in err.getvalue():
                _fail(failures, f"{name}: bot token leaked to stderr")
        for _url, body in opener.calls:
            if FIXTURE_BOT_TOKEN.encode() in body:
                _fail(failures, f"{name}: bot token leaked into the POST body")


# ---------------------------------------------------------------------------
# 11. The request is chat.postMessage: Bearer token header, {channel, text}
# ---------------------------------------------------------------------------

def check_request_is_chat_post_message(failures: list[str]) -> None:
    opener = _FakeOpener()
    with _env_slack():
        outcome = daily.notify_slack("heartbeat line", opener=opener)
    if outcome != {"ok": True, "status": 200, "error": None, "retry_after": None}:
        _fail(failures, f"request shape: expected a delivered outcome, got {outcome!r}")
    if len(opener.calls) != 1:
        _fail(failures, f"request shape: expected exactly one POST, got {len(opener.calls)}")
        return
    url, body = opener.calls[0]
    if url != "https://slack.com/api/chat.postMessage":
        _fail(failures, f"request shape: expected chat.postMessage, got {url!r}")
    if opener.auth_headers[0] != f"Bearer {FIXTURE_BOT_TOKEN}":
        _fail(failures, "request shape: Authorization header is not 'Bearer <SLACK_BOT_TOKEN>'")
    if json.loads(body) != {"channel": FIXTURE_CHANNEL, "text": "heartbeat line"}:
        _fail(failures, f"request shape: body is not {{channel, text}}: {body!r}")


# ---------------------------------------------------------------------------
# 12. HTTP 200 with ok:false is NOT delivered (the 2026-09-24 finding), and
#     the stale-heartbeat run names it on stderr with Slack's error code
# ---------------------------------------------------------------------------

def check_http_200_ok_false_is_undelivered(failures: list[str]) -> None:
    for code in ("not_in_channel", "channel_not_found", "invalid_auth"):
        opener = _FakeOpener(body=json.dumps({"ok": False, "error": code}).encode())
        with _env_slack():
            outcome = daily.notify_slack("line", opener=opener)
        if outcome != {"ok": False, "status": 200, "error": code, "retry_after": None}:
            _fail(failures, f"200 ok:false {code}: expected undelivered with the error, got {outcome!r}")
        if len(opener.calls) != 1:
            _fail(failures, f"200 ok:false {code}: expected exactly one POST, got {len(opener.calls)}")

    opener = _FakeOpener(body=b'{"ok":false,"error":"not_in_channel"}')
    with _isolated_runs():
        with _env_slack():
            with _captured_output() as (_out, err):
                rc = daily.run(date=DATE, dry_run=False,
                               client=_FakeClient(_set_heartbeat_age(_fresh_report(), 27)), opener=opener)
    if rc != 1:
        _fail(failures, f"200 ok:false in a run: expected exit 1, got {rc}")
    if "NOT delivered (not_in_channel)" not in err.getvalue():
        _fail(failures, f"200 ok:false in a run: stderr does not name the undelivered line: {err.getvalue()!r}")

    # An HTTP 200 whose body is not Slack's shape is not delivered either.
    for raw in (b"ok", b"<html></html>", b'{"ok":"true"}', b"{}"):
        with _env_slack():
            outcome = daily.notify_slack("line", opener=_FakeOpener(body=raw))
        if outcome["ok"] or outcome["error"] != "unreadable_body":
            _fail(failures, f"200 body {raw!r}: expected unreadable_body, got {outcome!r}")


# ---------------------------------------------------------------------------
# 13. A 429 is one POST, never retried, recorded with its Retry-After
# ---------------------------------------------------------------------------

def check_429_is_not_retried(failures: list[str]) -> None:
    opener = _FakeOpener(status=429, body=b'{"ok":false,"error":"ratelimited"}', headers={"Retry-After": "30"})
    with _env_slack():
        with _captured_output() as (_out, err):
            daily._alert("line", dry_run=False, opener=opener)
    if len(opener.calls) != 1:
        _fail(failures, f"429: expected exactly one POST (no retry), got {len(opener.calls)}")
    if "NOT delivered (ratelimited, retry after 30s)" not in err.getvalue():
        _fail(failures, f"429: stderr does not carry the Retry-After: {err.getvalue()!r}")
    with _env_slack():
        outcome = daily.notify_slack("line", opener=opener)
    if outcome != {"ok": False, "status": 429, "error": "ratelimited", "retry_after": 30}:
        _fail(failures, f"429: unexpected outcome {outcome!r}")


# ---------------------------------------------------------------------------
# 14. No token or no channel: no POST at all, and never a raise
# ---------------------------------------------------------------------------

def check_missing_token_posts_nothing(failures: list[str]) -> None:
    for token, channel in (("", FIXTURE_CHANNEL), (FIXTURE_BOT_TOKEN, "")):
        opener = _FakeOpener()
        with _env_slack(token=token, channel=channel):
            outcome = daily.notify_slack("line", opener=opener)
        if opener.calls:
            _fail(failures, f"missing config: expected no POST, got {len(opener.calls)}")
        if outcome.get("error") != "not_configured" or outcome.get("ok"):
            _fail(failures, f"missing config: expected not_configured, got {outcome!r}")

    def exploding_opener(request, timeout):
        raise OSError("connection refused")

    with _env_slack():
        outcome = daily.notify_slack("line", opener=exploding_opener)
    if outcome.get("error") != "network_error" or outcome.get("ok"):
        _fail(failures, f"transport failure: expected network_error, got {outcome!r}")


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
        check_bot_token_never_leaks,
        check_stops_key_is_a_contract_break,
        check_request_is_chat_post_message,
        check_http_200_ok_false_is_undelivered,
        check_429_is_not_retried,
        check_missing_token_posts_nothing,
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
