"""
tools/linkedin/daily.py — the committed daily artefact and the external
missing-heartbeat watchdog for the LinkedIn engine (PRD §3.8, review F10,
F11; `tools/CLAUDE.md`, the ledger law).

WHAT THIS FILE DOES AND NOTHING MORE. `internal.report.daily` (Convex, a
separate unit) rolls the day's `runs` documents into the exact shape
`tools/ingest/report.py::build_report` already produces. WPU9's facade
serves that roll-up at `GET /report/daily`. This module pulls it through
`EngineClient.report_daily(date)` and writes it, VERBATIM — no re-shaping,
no re-deriving numbers — to `tools/linkedin/runs/<date>-<label>.json`
(default label `daily`, so `<date>-daily.json`). Printing is not
persisting (`tools/CLAUDE.md`): the ledger's own render only ever reaches
a terminal or Slack; this write is the durable record.

ONE FILE PER DAY, OVERWRITTEN ON RE-RUN. Unlike `report.py::write_report`'s
`-2`/`-3` collision suffix (built for many runs a day), a day's report is
one idempotent artefact, not a new run — re-pulling the same date is
expected (a retry after a stale heartbeat, a re-check before standup) and
must land on the exact same file, not a new one next to it. "Committing
one file per run to git is forbidden; a runs document per run, a git file
per day."

THE COMMITTED ARTEFACT IS THIS FILE AND NOTHING ELSE (review F10). A full
database export is never written by this module and never belongs in git:
an export carries every message body, and permanent git history would
keep prospect conversations forever, silently outliving the `messages`
table's own 12-month expiry. A full export — the recovery data F10 asked
for — goes outside git entirely, to an access-restricted location with
bounded retention; this CLI has no code path that produces one.

THE EXTERNAL WATCHDOG (review F11, PRD §3.8 "the missing-heartbeat check
is external, and it has to be"). An alert scheduled inside an unavailable
Convex deployment cannot announce that deployment's own outage, so this
one check runs here, in Python, on the operator's machine: `GET
/report/daily` that is unreachable, or whose heartbeat is older than
`HEARTBEAT_MAX_AGE_HOURS`, is one Slack line, no retry, no repair sweep —
matching S31's "an alert is one attempt" for the Convex-side alerts this
module does not own. WPU16 (decisions.md 2026-09-24): the line posts
through the Nairon Slack app — `chat.postMessage`, `Authorization: Bearer
SLACK_BOT_TOKEN`, `{channel: SLACK_ALERTS_CHANNEL, text}` — and counts as
delivered only when the response BODY says `ok: true` (Slack answers 200
with `ok: false` on not_in_channel, invalid_auth, ...). An undelivered
line is named on stderr with Slack's error code; the token never is. No new observability platform is bought or built
here (G3, PRD §3.8): nothing schedules `daily.py` itself — it is step 0 of
the operator's daily loop (`context/process/09-agent-operator.md`), and
its own absence is noticed because the loop did not run, not because a
watchdog fired.

THERE IS NO `--apply` FLAG HERE. This CLI has no write path a rehearsal
flag would gate — the one network write it can make is a single Slack
POST, controlled by `--dry-run`/`--no-dry-run` (default: dry, matching the
loop-wide "dry run is the default" rule) — so a second, redundant apply
switch would only invite confusion about what it applies to.

Python 3.14 standard library only. No third-party import, no network call
in any test (`test_daily.py` swaps `daily.CLIENT_FACTORY`, the same
module-attribute test seam `tools/ingest/report.py`'s `RUNS_DIR` and
`tools/linkedin/test_probe.py`'s `contract.RUNS_DIR` already use, and
injects a fake `opener` into `notify_slack`).
"""
from __future__ import annotations

import argparse
import json
import os
import re
import sys
import urllib.error
import urllib.request
from collections.abc import Callable
from datetime import datetime, timedelta, timezone

from tools.ingest import report as report_mod
from tools.linkedin.engine_client import EngineClient, EngineRejected, EngineUnknown

TOOL_NAME = "linkedin"

# Older than this and a heartbeat is stale, not just quiet (PRD §3.8, F11).
# Not 24h: the loop does not run every calendar day, and 26h gives one
# missed run's worth of slack before this fires.
HEARTBEAT_MAX_AGE_HOURS = 26

# ─────────────────────────────────────────────────────────── the fake facade

# Real reason codes from `reasons.py`'s closed vocabulary (not invented
# ones) so a report built from this fixture would pass the same stage-shape
# checks a real one does.
_FAKE_STOPS: dict[str, list[dict]] = {
    "select": [
        {"id": "enr_fake_001", "reason": "select:not_due", "detail": ""},
        {"id": "enr_fake_002", "reason": "select:not_due", "detail": ""},
    ],
    "govern": [
        {"id": "enr_fake_003", "reason": "govern:no_window_today",
         "detail": "nextEligibleAt=2026-09-18T14:00:00Z"},
        {"id": "enr_fake_004", "reason": "govern:seat_halted", "detail": ""},
    ],
    "send": [
        {"id": "enr_fake_005", "reason": "send:begin_refused", "detail": ""},
    ],
    "record": [
        {"id": "enr_fake_006", "reason": "record:maybe_sent", "detail": ""},
    ],
}
_FAKE_ARRIVED: dict[str, int] = {"select": 12, "govern": 10, "send": 8, "record": 7}


def _fake_stage(name: str) -> dict:
    stopped = _FAKE_STOPS[name]
    arrived = _FAKE_ARRIVED[name]
    return {
        "name": name,
        "arrived": arrived,
        "passed": arrived - len(stopped),
        "stopped": stopped,
        "flags": [],
        "seconds": 0.0,
    }


def _build_fake_report(date: str, label: str) -> dict:
    """Deterministic and fully populated against shape C of the unit spec
    — every key a real `GET /report/daily` answer carries, none invented.
    `report.source = "fake_facade"` and top-level `applied = False` mark
    it as not-the-real-thing at a glance. `heartbeat.generatedAtMs` is
    always "now" (not derived from `date`) so `--fake-facade` runs are
    fresh regardless of which historical date is requested — that is what
    lets the acceptance command exit 0 with no clock bookkeeping."""
    now = datetime.now(timezone.utc)
    day_start = datetime.strptime(date, "%Y-%m-%d").replace(tzinfo=timezone.utc)
    day_end = day_start + timedelta(days=1)

    stages = [_fake_stage(name) for name in ("select", "govern", "send", "record")]
    by_stage = {s["name"]: s["seconds"] for s in stages}

    report_body = {
        "date": date,
        "source": "fake_facade",
        "heartbeat": {
            "generatedAt": now.strftime("%Y-%m-%dT%H:%M:%SZ"),
            "generatedAtMs": int(now.timestamp() * 1000),
            "dayStartMs": int(day_start.timestamp() * 1000),
            "dayEndMs": int(day_end.timestamp() * 1000),
        },
        "runs": 4,
        "seats": [{
            "seatId": "seat_fake_1",
            "label": "Fake Seat",
            "health": "ok",
            "daysSinceLastWrite": 0,
            "enrollmentsDue": 12,
            "enrollmentsCreated": 12,
            "invitationsSent": 7,
            "heldByReason": {"govern:no_window_today": 1, "govern:seat_halted": 1},
            "oldestLateHours": 3.5,
            "needsHuman": [],
            "blockedOnUncertain": [],
        }],
        "budget": {
            "drawnCap": 25,
            "rollingWeek": {"consumedByChargeAt": 40, "cap": 175},
            "known": 7,
            "humanReserve": 2,
            "unobservedResidual": 1,
            "unresolvedCharges": [
                {"id": "charge_fake_1", "reservedAt": "2026-09-19T08:00:00Z"},
            ],
        },
        "holds": {"govern:no_window_today": {"by_cohort": {"pm_general": 1}}},
        "maybeSent": [],
        "quarantine": {"rows": [], "oldestAgeHours": 0},
        "suppression": {
            "attempted": 10, "refreshed": 9, "rejectedStale": 1, "failed": 0,
            "heldBySuppressionStale": 0,
        },
        "measurement": {
            "controlledDetectionLag": {"p50": None, "p95": None, "n": 0},
            "organicInviteToAccept": {"p50": None, "p95": None, "n": 0},
            "webhookLoss": {"lost": 0, "total": 0},
            "acceptanceCohort": {"matured": 0, "confirmedAccepts": 0, "withdrawals": 0},
            "humanInvitations": {"observed": 0, "resolutionUnknown": 0},
        },
        "alerts": {"raised": 0, "undelivered": []},
        "otherStages": [],
        "truncation": {"truncated": False, "notes": []},
        "notes": ["fake_facade report: no network, no credential, deterministic"],
    }

    return {
        "tool": TOOL_NAME,
        "run_id": f"{date}-{label}",
        "label": label,
        "started": f"{date}T00:00:00Z",
        "ended": f"{date}T23:59:59Z",
        "applied": False,
        "stages": stages,
        "cost": {"usd": 0.0},
        "timings": {"total_seconds": round(sum(by_stage.values()), 3), "by_stage": by_stage},
        "balanced": True,
        "unbalanced": [],
        "report": report_body,
    }


class FakeFacade:
    """`--fake-facade`'s substitute for `EngineClient`: same one method,
    `report_daily(date) -> dict`, no network, no `ENGINE_URL`/
    `ENGINE_FACADE_KEY`. Exists so the acceptance command runs clean on a
    laptop with no `.env` sourced at all."""

    def __init__(self, *, label: str = "daily-rollup") -> None:
        self._label = label

    def report_daily(self, date: str) -> dict:
        return _build_fake_report(date, self._label)


# Test seam, resolved at CALL time in `main()`, same shape as
# `tools/ingest/report.py`'s `RUNS_DIR` and `test_probe.py`'s
# `contract.RUNS_DIR`: real runs never touch this, `test_daily.py` swaps it
# to hand `run()` an `EngineClient` wired to a `FakeOpener` (to exercise the
# unreachable-route and stale/fresh-heartbeat paths against the REAL
# client code, as opposed to `--fake-facade`'s canned report).
def _default_client() -> EngineClient:
    return EngineClient(dry_run=True)


CLIENT_FACTORY: Callable[[], object] = _default_client


# ─────────────────────────────────────────────────────────── slack watchdog

# The Nairon Slack app's Web API route (WPU16). A constant, never read from
# the environment: only the token and the channel are configuration.
SLACK_POST_MESSAGE_URL = "https://slack.com/api/chat.postMessage"


def _default_slack_opener(request: urllib.request.Request, timeout: int) -> tuple[int, bytes, dict]:
    """`urlopen`, returning `(status, body, headers)`; an HTTP error
    response (a 429, a 5xx) is still a definite answer and comes back the
    same way. A transport failure raises and `notify_slack` records it as
    `network_error`."""
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            return response.getcode(), response.read(), dict(response.headers.items())
    except urllib.error.HTTPError as exc:
        headers = dict(exc.headers.items()) if exc.headers is not None else {}
        return exc.code, exc.read(), headers


def _slack_error_code(raw) -> str:
    """Slack's error codes are short snake_case strings; anything else is
    cut to that alphabet and 64 characters."""
    code = re.sub(r"[^A-Za-z0-9_]", "", raw)[:64] if isinstance(raw, str) else ""
    return code or "slack_error_unspecified"


def _retry_after_seconds(headers: dict) -> int | None:
    for key, value in headers.items():
        if key.lower() == "retry-after":
            try:
                seconds = float(str(value).strip())
            except ValueError:
                return None
            return round(seconds) if seconds >= 0 else None
    return None


def notify_slack(text: str, *, token: str | None = None, channel: str | None = None,
                 opener=None) -> dict:
    """POSTs `{"channel": channel, "text": text}` to Slack's
    `chat.postMessage` with `Authorization: Bearer <SLACK_BOT_TOKEN>`
    (`token`/`channel` override the env, for tests). 5-second timeout, ONE
    attempt, no retry. NEVER raises: the safety action here is the
    print/exit code, never the Slack line (S31: "an alert is one attempt").

    Returns `{"ok", "status", "error", "retry_after"}`. `ok` is the response
    BODY's `ok` and nothing else — Slack answers HTTP 200 with `ok: false`
    on not_in_channel, channel_not_found, invalid_auth. A 429 is
    `ok: False, error: "ratelimited"` with its Retry-After, never retried.
    The token is never logged, printed or returned. `opener(request,
    timeout) -> (status, body, headers)` is the test seam; tests pass one
    instead of touching the network."""
    token = token if token is not None else os.environ.get("SLACK_BOT_TOKEN", "")
    channel = channel if channel is not None else os.environ.get("SLACK_ALERTS_CHANNEL", "")
    result = {"ok": False, "status": None, "error": None, "retry_after": None}
    if not token or not channel:
        result["error"] = "not_configured"
        return result
    request = urllib.request.Request(
        SLACK_POST_MESSAGE_URL,
        data=json.dumps({"channel": channel, "text": text}).encode("utf-8"),
        headers={
            "Content-Type": "application/json; charset=utf-8",
            "Authorization": f"Bearer {token}",
        },
        method="POST",
    )
    try:
        status, raw, headers = (opener or _default_slack_opener)(request, 5)
    except Exception:
        result["error"] = "network_error"
        return result
    result["status"] = status
    if status == 429:
        result["error"] = "ratelimited"
        result["retry_after"] = _retry_after_seconds(headers or {})
        return result
    try:
        body = json.loads(raw)
    except (TypeError, ValueError):
        body = None
    if not isinstance(body, dict) or not isinstance(body.get("ok"), bool):
        result["error"] = "unreadable_body"
        return result
    if body["ok"]:
        result["ok"] = True
        return result
    result["error"] = _slack_error_code(body.get("error"))
    return result


def _alert(text: str, *, dry_run: bool, opener=None) -> None:
    """Every Slack line in this module goes through here: under
    `--dry-run` (the default) it's printed instead of posted, in every
    path that would otherwise post — the missing-route line and the
    stale-heartbeat line alike. A line Slack did not accept is named on
    stderr with Slack's error code (never the token); the exit code is
    already non-zero on every path that posts."""
    if dry_run:
        print(text)
        return
    outcome = notify_slack(text, opener=opener)
    if not outcome["ok"]:
        retry = f", retry after {outcome['retry_after']}s" if outcome["retry_after"] is not None else ""
        print(f"slack: heartbeat line NOT delivered ({outcome['error']}{retry}); no retry", file=sys.stderr)


# ─────────────────────────────────────────────────────────────── the ledger

def _render_ledger(stages: list[dict]) -> str:
    """Mirrors `tools/ingest/ledger.py::Ledger.render()` exactly, but over
    the plain dicts a fetched report carries instead of live `Stage`
    objects — there is no `Ledger` instance here, only its already-
    computed shape."""
    lines: list[str] = []
    for stage in stages:
        arrived = stage.get("arrived", 0)
        passed = stage.get("passed", 0)
        stopped = stage.get("stopped", [])
        status = "BALANCED" if arrived == passed + len(stopped) else "UNBALANCED"
        lines.append(
            f"{stage.get('name', '?')}  arrived {arrived}  passed {passed}  "
            f"stopped {len(stopped)}  {status}"
        )
    for stage in stages:
        stopped = stage.get("stopped", [])
        if not stopped:
            continue
        by_reason: dict[str, list[str]] = {}
        for s in stopped:
            by_reason.setdefault(s.get("reason", "?"), []).append(s.get("id", "?"))
        lines.append(f"-- {stage.get('name', '?')} stopped, by reason --")
        for reason, ids in by_reason.items():
            shown = ", ".join(ids[:5])
            lines.append(f"  {reason}  ({len(ids)})  {shown}")
    return "\n".join(lines)


def _render_summary(report: dict) -> str:
    date = (report.get("report") or {}).get("date", "?")
    lines = [f"{report.get('tool')} daily report {date} — balanced, run_id={report.get('run_id')}"]
    for stage in report.get("stages", []):
        lines.append(
            f"  {stage.get('name', '?')}  arrived {stage.get('arrived', 0)}  "
            f"passed {stage.get('passed', 0)}  stopped {len(stage.get('stopped', []))}"
        )
    return "\n".join(lines)


def _stage_shape_problems(stages: list[dict]) -> list[str]:
    """The contract (unit spec C) names the key `stopped`, never `stops` —
    `build_report` never emits the latter, so a report carrying it is a
    break between this unit and whatever produced the report, not a
    business-logic issue this module can render around."""
    problems = []
    for stage in stages:
        name = stage.get("name", "?") if isinstance(stage, dict) else "?"
        if not isinstance(stage, dict) or "stopped" in stage:
            continue
        if "stops" in stage:
            problems.append(
                f"stage '{name}': carries 'stops' instead of 'stopped' — "
                f"contract break with build_report's stage shape"
            )
        else:
            problems.append(f"stage '{name}': missing the 'stopped' key")
    return problems


def _heartbeat_age_hours(generated_at_ms) -> float | None:
    if not isinstance(generated_at_ms, int) or isinstance(generated_at_ms, bool):
        return None
    now_ms = int(datetime.now(timezone.utc).timestamp() * 1000)
    return (now_ms - generated_at_ms) / 3_600_000


# ─────────────────────────────────────────────────────────────── persisting

def write_daily_report(report: dict, date: str, *, label: str = "daily") -> str:
    """Writes `report` VERBATIM — no re-derivation, no re-shaping, not even
    a rewritten `run_id` — using the same `json.dumps(report, indent=1)`
    plus trailing newline format `tools/ingest/report.py::write_report`
    writes, so the two tools' artefacts read identically byte-for-byte
    given the same dict. Written to `<runs_dir>/<date>-<label>.json`,
    overwriting any existing file for that date/label. Resolved through
    `report_mod.runs_dir(TOOL_NAME)` at call time, never cached, so a
    test's `report.RUNS_DIR = <tempdir>` redirects this the same way it
    redirects every `tools/ingest` writer."""
    directory = report_mod.runs_dir(TOOL_NAME)
    os.makedirs(directory, exist_ok=True)
    path = os.path.join(directory, f"{date}-{label}.json")
    with open(path, "w") as f:
        f.write(json.dumps(report, indent=1))
        f.write("\n")
    return path


# ────────────────────────────────────────────────────────────────── the run

def run(*, date: str, dry_run: bool, client, label: str = "daily", opener=None) -> int:
    """The whole of the CLI's logic, factored out from `main()` so
    `test_daily.py` can drive it directly with a fake client and a fake
    Slack opener — no subprocess, no network, per exit-code rule E."""
    try:
        report = client.report_daily(date)
    except (EngineUnknown, EngineRejected) as exc:
        text = (
            f"LinkedIn daily heartbeat: GET /report/daily unreachable for {date} "
            f"({exc}). No daily report written — engine may be down."
        )
        _alert(text, dry_run=dry_run, opener=opener)
        return 1

    path = write_daily_report(report, date, label=label)

    exit_code = 0
    stage_problems = _stage_shape_problems(report.get("stages", []))
    if stage_problems:
        print("contract break in report['stages']:", file=sys.stderr)
        for problem in stage_problems:
            print(f"  - {problem}", file=sys.stderr)
        exit_code = 1

    heartbeat = (report.get("report") or {}).get("heartbeat") or {}
    age_hours = _heartbeat_age_hours(heartbeat.get("generatedAtMs"))
    if age_hours is None or age_hours > HEARTBEAT_MAX_AGE_HOURS:
        shown = "unknown" if age_hours is None else f"{age_hours:.1f}"
        text = (
            f"LinkedIn daily heartbeat stale: report/daily for {date} was generated "
            f"{shown}h ago (> {HEARTBEAT_MAX_AGE_HOURS}h). File written to {path}."
        )
        _alert(text, dry_run=dry_run, opener=opener)
        exit_code = 1

    if not report.get("balanced", False):
        print(_render_ledger(report.get("stages", [])))
        for line in report.get("unbalanced", []):
            print(line)
        exit_code = 1
    elif exit_code == 0:
        print(_render_summary(report))
        print(f"wrote {path}")

    return exit_code


# ─────────────────────────────────────────────────────────────────── the CLI

def build_arg_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="python3 -m tools.linkedin.daily",
        description=(
            "Pull GET /report/daily and commit it to "
            "tools/linkedin/runs/<date>-<label>.json, or post the "
            "missing-heartbeat Slack line if it can't be pulled."
        ),
    )
    parser.add_argument("--date", default=None, help="YYYY-MM-DD, default: yesterday UTC")
    parser.add_argument(
        "--dry-run", dest="dry_run", default=True, action=argparse.BooleanOptionalAction,
        help="print Slack lines instead of posting them (default: on)",
    )
    parser.add_argument(
        "--fake-facade", action="store_true",
        help="use the in-module FakeFacade instead of a real EngineClient",
    )
    parser.add_argument(
        "--label", default="daily",
        help="filename label: tools/linkedin/runs/<date>-<label>.json (default: daily)",
    )
    return parser


def _yesterday_utc() -> str:
    return (datetime.now(timezone.utc) - timedelta(days=1)).strftime("%Y-%m-%d")


def main(argv: list[str] | None = None) -> int:
    args = build_arg_parser().parse_args(argv)
    date = args.date or _yesterday_utc()
    client = FakeFacade() if args.fake_facade else CLIENT_FACTORY()
    return run(date=date, dry_run=args.dry_run, client=client, label=args.label)


if __name__ == "__main__":
    from tools import observe  # code failures -> Better Stack (2026-10-19)
    sys.exit(observe.run(main, tool='linkedin.daily'))
