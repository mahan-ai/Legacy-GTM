"""
The `--smoke` driver's skeleton (WPU11a U2; PRD §3.7 step 3, note 08 §4.6,
§4.8, §6.5, §6.7, §6.8, §6.10).

Two calls make up a real smoke: `npx convex run control:status`, then a
dry-run two-person slot through WPU9's facade (`tools/linkedin/engine_client.py`,
not built yet). `--plan` is the only mode this package's own acceptance
exercises — it prints both calls and the assertions a real `--run` applies,
without opening a socket or importing anything networked, which is what lets
this file's own tests run with zero deployment credentials.

The trick that makes A1-A3 provable offline: the two-person dry run's
expected ledger (two rows arrive at `select`, both stop `control:dry_run` —
already in the closed vocabulary, no new reason code needed) is built FOR
REAL in memory, through the real `tools/ingest/ledger.py` and
`tools/ingest/report.py`, in plan mode. `report["balanced"]` and
`report["applied"]` are asserted in-process before anything is printed. This
is not a guess at what a run would produce; it is the same `build_report`
every other tool's report is built from, called on fixture rows, with zero
network.

Invoked as a script (`python3 tools/linkedin/deploy/smoke.py --plan`), not a
module — the sys.path shim below is what lets `from tools...` imports work
without it.
"""
import os
import sys

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
sys.path.insert(0, REPO_ROOT)

import argparse
import json
import re
import subprocess
import time

from tools.ingest.ledger import Ledger, LedgerError
from tools.ingest.report import build_report, write_report
from tools.linkedin.reasons import REASONS, FLAGS

# PRD §3.7's six declared variables, in the order the plan prints them.
DECLARED_VARS: tuple[str, ...] = (
    "UNIPILE_API_KEY",
    "UNIPILE_DSN",
    "UNIPILE_WEBHOOK_SECRET",
    "ENGINE_FACADE_KEY",
    "SLACK_WEBHOOK_URL",
    "ATTIO_API_KEY",
)

# `.env.local` lives at the repo root (tools/linkedin/CLAUDE.md), never
# inside tools/linkedin/ itself.
ENV_LOCAL_PATH = os.path.join(REPO_ROOT, ".env.local")

# The fixture ids for the two-person dry run this file proves offline. Not
# real people — a ledger only needs a stable identity per row (ledger.py's
# `row_id`), and a bare string is its own id.
FIXTURE_PERSON_IDS: tuple[str, ...] = ("wpu11-smoke-person-1", "wpu11-smoke-person-2")

_DEPLOYMENT_LINE_RE = re.compile(r"^\s*CONVEX_DEPLOYMENT\s*=")


def parse_deployment_value(raw: str) -> str:
    """The second half of the parse: given everything after the `=` on a
    `CONVEX_DEPLOYMENT=` line — comment still attached — strip from the
    first `#`, trim, then drop a leading `dev:`/`local:` prefix.
    `dev:fine-ladybug-452 # team: nairon, project: gtm-hub` becomes
    `fine-ladybug-452`. Split out on its own so it can be proven against
    that literal string directly, with no file on disk (test_smoke.py
    case 7)."""
    value = raw.split("#", 1)[0]
    value = value.strip()
    for prefix in ("dev:", "local:"):
        if value.startswith(prefix):
            value = value[len(prefix):]
            break
    return value


def parse_deployment(text: str) -> str | None:
    """The same parse U1's `deploy.sh` does over `.env.local`: the first
    line matching `^\\s*CONVEX_DEPLOYMENT\\s*=`, strip through the `=`,
    then `parse_deployment_value` on the remainder. `None` when no such
    line exists."""
    for line in text.splitlines():
        if _DEPLOYMENT_LINE_RE.match(line):
            return parse_deployment_value(line.split("=", 1)[1])
    return None


def resolve_deployment(explicit: str | None) -> str:
    """`--deployment` wins outright; otherwise read `.env.local` the same
    way `deploy.sh` does. Raises SystemExit rather than guessing a name —
    a smoke run against the wrong deployment is worse than one that refuses
    to start."""
    if explicit:
        return explicit
    try:
        with open(ENV_LOCAL_PATH) as f:
            text = f.read()
    except OSError as exc:
        raise SystemExit(f"smoke: could not read {ENV_LOCAL_PATH}: {exc}")
    name = parse_deployment(text)
    if not name:
        raise SystemExit(f"smoke: no CONVEX_DEPLOYMENT line found in {ENV_LOCAL_PATH}")
    return name


def resolve_deployment_pin(explicit: str | None) -> str:
    """The exact `CONVEX_DEPLOYMENT` value to force into a subprocess's OWN
    environment before every real `npx convex` call in `run_smoke`, so the
    deployment this script resolved and is about to report on is the
    deployment those calls actually talk to — never left to whatever the
    Convex CLI's own `dotenv.config({path: '.env.local'})` /
    `dotenv.config()` pair happens to already have exported ambient in the
    calling shell. `resolve_deployment` above returns the BARE name (the
    `dev:`/`local:` prefix already stripped, for printing and labelling);
    this keeps that prefix intact, because the prefix is what a real
    `CONVEX_DEPLOYMENT` line in `.env.local` actually carries and what the
    CLI's own deployment-selection logic keys off. Raises SystemExit on the
    same "refuse rather than guess" grounds as `resolve_deployment` — a
    smoke run against the wrong deployment is worse than one that refuses
    to start."""
    if explicit:
        return explicit if ":" in explicit else f"dev:{explicit}"
    try:
        with open(ENV_LOCAL_PATH) as f:
            text = f.read()
    except OSError as exc:
        raise SystemExit(f"smoke: could not read {ENV_LOCAL_PATH}: {exc}")
    for line in text.splitlines():
        if _DEPLOYMENT_LINE_RE.match(line):
            value = line.split("=", 1)[1].split("#", 1)[0].strip()
            if value:
                return value
    raise SystemExit(f"smoke: no CONVEX_DEPLOYMENT line found in {ENV_LOCAL_PATH}")


def _two_person_dry_run_ledger() -> Ledger:
    """The ledger a two-person dry-run slot produces at the `select` stage:
    both rows arrive, both stop `control:dry_run` (the rehearsal switch,
    PRD §2.4 layer 3 — every step runs, only the network write is skipped).
    Built fresh each call since a `Stage` records each row's fate once."""
    led = Ledger("linkedin", REASONS, FLAGS)
    stg = led.stage("select")
    stg.arrive(FIXTURE_PERSON_IDS)
    for person_id in FIXTURE_PERSON_IDS:
        stg.stop(person_id, "control:dry_run")
    return led


def expected_dry_run_report() -> dict:
    """The `build_report` shape of the two-person dry run, proven balanced
    and unapplied in-process — this is A1-A3 checked offline, against the
    real `tools/ingest/report.py`, with no network and no deployment.

    Raises SystemExit(1) if either assertion fails, which would mean
    `ledger.py`/`report.py` themselves regressed — a bug worth stopping the
    plan over, not printing past."""
    now = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
    report = build_report(
        tool="linkedin",
        label="wpu11-smoke-plan",
        ledger=_two_person_dry_run_ledger(),
        started=now,
        ended=now,
        applied=False,
    )
    if report["balanced"] is not True:
        raise SystemExit("smoke: BUG — the expected dry-run ledger does not balance")
    if report["applied"] is not False:
        raise SystemExit("smoke: BUG — the expected dry-run report claims applied")
    return report


def _plan_text(deployment: str, now_ms: int, report: dict) -> str:
    call1_args = json.dumps({"now": now_ms})
    lines = [
        "linkedin engine smoke · PLAN ONLY (no call made, no socket opened)",
        f"target deployment: {deployment}",
        f"call 1 · npx convex run control:status '{call1_args}'",
        "         assert: the call returns, global is not null, global.dryRun is read and reported",
        "call 2 · DEPENDENCY NOT YET BUILT — WPU9's facade, tools/linkedin/engine_client.py",
        "         will be: a dry-run two-person slot posted through the facade, then the returned report",
        "         named as a dependency here, never guessed at: WPU9 owns the route, the payload and the report shape",
        "assertions --run applies:",
        "  A1 the returned report is balanced          report[\"balanced\"] is True",
        "  A2 applied is false                         report[\"applied\"] is False",
        "  A3 arrived == passed + stopped on every stage (ledger law, tools/CLAUDE.md)",
        "  A4 every declared variable reads back non-empty, via one `npx convex env get <NAME>` per variable,",
        "     the value captured and length-checked, NEVER printed:",
        "     " + ", ".join(DECLARED_VARS),
        "expected ledger of the two-person dry run:",
        "  stage select: arrived 2 = passed 0 + stopped 2, every stop control:dry_run",
        json.dumps(report, indent=1),
        "plan only: nothing was called and nothing was written.",
    ]
    return "\n".join(lines)


def _plan_json_payload(deployment: str, now_ms: int, report: dict) -> dict:
    return {
        "mode": "plan",
        "deployment": deployment,
        "calls": [
            {
                "call": 1,
                "cmd": ["npx", "convex", "run", "control:status", json.dumps({"now": now_ms})],
                "assert": "the call returns, global is not null, global.dryRun is read and reported",
            },
            {
                "call": 2,
                "status": "dependency not yet built",
                "dependency": "tools/linkedin/engine_client.py (WPU9's facade)",
                "will_be": "a dry-run two-person slot posted through the facade, then the returned report",
                "note": "named as a dependency here, never guessed at: WPU9 owns the route, the payload and the report shape",
            },
        ],
        "assertions": [
            {"id": "A1", "desc": "the returned report is balanced", "check": "report[\"balanced\"] is True"},
            {"id": "A2", "desc": "applied is false", "check": "report[\"applied\"] is False"},
            {"id": "A3", "desc": "arrived == passed + stopped on every stage (ledger law, tools/CLAUDE.md)"},
            {
                "id": "A4",
                "desc": (
                    "every declared variable reads back non-empty, via one "
                    "`npx convex env get <NAME>` per variable, the value captured "
                    "and length-checked, NEVER printed"
                ),
                "variables": list(DECLARED_VARS),
            },
        ],
        "expected_report": report,
    }


def run_plan(deployment: str, as_json: bool) -> int:
    """Plan mode: opens no socket, calls nothing, writes no file. Prints,
    then returns 0."""
    now_ms = int(time.time() * 1000)
    report = expected_dry_run_report()
    if as_json:
        print(json.dumps(_plan_json_payload(deployment, now_ms, report), indent=1))
    else:
        print(_plan_text(deployment, now_ms, report))
    return 0


def _ledger_from_facade_report(facade_report: dict) -> Ledger:
    """Replays the REAL facade run's own per-stage tally into a fresh
    `Ledger`, so the report this file persists is built from what the run
    actually did, never from `_two_person_dry_run_ledger()`'s fixture (which
    is proof-of-concept plumbing for `--plan` alone — see that function's
    own docstring). `facade_report` is WPU9's own `build_report`-shaped
    contract (named, never guessed at, in the `--plan` text above): each
    stage already carries `arrived`/`passed`/`stopped` counts. A `passed`
    row carries no id in that shape, so a synthetic per-stage id stands in
    for each one — purely so this ledger's own `arrived = passed + stopped`
    law can be checked again here, independently of whatever
    `facade_report["balanced"]` itself already claims, rather than trusting
    that claim blind."""
    led = Ledger("linkedin", REASONS, FLAGS)
    for stage in facade_report.get("stages", []):
        name = stage.get("name")
        if not name:
            continue
        stg = led.stage(name)
        arrived_count = stage.get("arrived", 0)
        stopped = stage.get("stopped", [])
        passed_count = stage.get("passed", 0)
        stopped_ids = [s.get("id") or f"{name}-stopped-{i}" for i, s in enumerate(stopped)]
        passed_ids = [f"{name}-passed-{i}" for i in range(passed_count)]
        # Arrive the facade's OWN declared `arrived` count, not merely
        # `len(passed_ids) + len(stopped_ids)` — those two numbers can
        # disagree on a genuinely broken facade run, and arriving only the
        # accounted-for ids would make this replay balance by construction
        # regardless, defeating the whole point of checking it again here.
        # Any shortfall arrives as its own row that is deliberately never
        # passed or stopped, so a real "some rows never resolved" failure
        # shows up as a real unbalanced stage.
        accounted = len(stopped_ids) + len(passed_ids)
        unaccounted_ids = [f"{name}-unaccounted-{i}" for i in range(max(0, arrived_count - accounted))]
        stg.arrive(stopped_ids + passed_ids + unaccounted_ids)
        for pid in passed_ids:
            stg.pass_on(pid)
        for s, sid in zip(stopped, stopped_ids):
            stg.stop(sid, s.get("reason"), s.get("detail", ""))
    return led


def _write_failure_report(
    deployment: str, started: str, *, reason: str, detail: str, directory: str | None = None
) -> str | None:
    """A failed smoke still writes a run report — `tools/CLAUDE.md`: "Every
    run writes `tools/<tool>/runs/<date>-<label>.json` — printing is not
    persisting", and "the report is written even when a stage does not
    balance". These early failures (call 1 itself never completed, or
    WPU9's facade doesn't exist yet) never reach a real ledger stage at
    all, so the persisted ledger is empty — honestly reporting that nothing
    ran — rather than inventing a stage to make one up. The failure itself
    is what's recorded, in `extra`, which is what makes it survivable
    evidence instead of terminal scrollback that dies with the process.
    `directory` is test-only — `report.write_report`'s own override,
    passed through so `test_smoke.py` can prove this writes a real file
    without littering `tools/linkedin/runs/`; real callers never pass it."""
    ended = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
    path, _persisted = write_report(
        tool="linkedin",
        label="wpu11-smoke",
        ledger=Ledger("linkedin", REASONS, FLAGS),
        started=started,
        ended=ended,
        applied=False,
        extra={"deployment": deployment, "failure": {"reason": reason, "detail": detail}},
        directory=directory,
    )
    return path


def run_smoke(deployment: str, deployment_pin: str, as_json: bool) -> int:
    """The real smoke — exercised by WPU11 only, never by this package's
    acceptance. Call 1 over `npx convex run`; call 2 through the lazily
    imported facade (never at module import time, so plan mode and every
    other package's tests never pay for it); A1-A4; then a persisted report,
    written whether or not the run passed (report.py's own rule — the CLI
    decides the exit code, not the write) — INCLUDING every early failure
    path below, per `tools/CLAUDE.md`'s "printing is not persisting".

    `deployment_pin` is forced into every real subprocess call's own
    environment as `CONVEX_DEPLOYMENT`, so the deployment this function
    prints and reports on (`deployment`, the bare name `resolve_deployment`
    already resolved) is provably the SAME one `npx convex` actually talks
    to — never left to whatever `.env.local`/`.env` the Convex CLI's own
    dotenv loading happens to already have exported ambient in the calling
    shell (review: "a smoke run against the wrong deployment is worse than
    one that refuses to start")."""
    started = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
    now_ms = int(time.time() * 1000)
    call_env = dict(os.environ, CONVEX_DEPLOYMENT=deployment_pin)

    try:
        call1 = subprocess.run(
            ["npx", "convex", "run", "control:status", json.dumps({"now": now_ms})],
            cwd=REPO_ROOT, capture_output=True, text=True, timeout=120, env=call_env,
        )
    except (OSError, subprocess.SubprocessError) as exc:
        print(f"smoke: call 1 (control:status) could not run — {exc}", file=sys.stderr)
        path = _write_failure_report(deployment, started, reason="call1_could_not_run", detail=str(exc))
        print(f"smoke: report written to {path}", file=sys.stderr)
        return 1
    if call1.returncode != 0:
        detail = call1.stderr.strip()
        print(f"smoke: call 1 (control:status) failed:\n{detail}", file=sys.stderr)
        path = _write_failure_report(deployment, started, reason="call1_failed", detail=detail)
        print(f"smoke: report written to {path}", file=sys.stderr)
        return 1
    try:
        status = json.loads(call1.stdout)
    except json.JSONDecodeError:
        print("smoke: call 1 (control:status) did not return JSON", file=sys.stderr)
        path = _write_failure_report(
            deployment, started, reason="call1_not_json", detail=call1.stdout.strip()[:500]
        )
        print(f"smoke: report written to {path}", file=sys.stderr)
        return 1
    glob = status.get("global") if isinstance(status, dict) else None
    if glob is None:
        print("smoke: call 1 — global is null", file=sys.stderr)
        path = _write_failure_report(deployment, started, reason="call1_global_null", detail="")
        print(f"smoke: report written to {path}", file=sys.stderr)
        return 1
    print(f"call 1 · control:status returned · global.dryRun = {glob.get('dryRun')!r}")

    try:
        from tools.linkedin import engine_client  # WPU9, lazy on purpose
    except ImportError as exc:
        print(
            "smoke: call 2 unavailable — WPU9 (tools/linkedin/engine_client.py) is not built yet",
            file=sys.stderr,
        )
        path = _write_failure_report(
            deployment, started, reason="facade_missing", detail=str(exc)
        )
        print(f"smoke: report written to {path}", file=sys.stderr)
        return 1

    # WPU9 owns the route, the payload and the report shape (see the
    # --plan text): this call posts a dry-run two-person slot and returns a
    # report already shaped like build_report()'s output — tool, applied,
    # stages, balanced — which is what lets A1-A3 below read it exactly the
    # way every other tool's report is read.
    facade_report = engine_client.dry_run_two_person_slot()

    a1 = facade_report.get("balanced") is True
    a2 = facade_report.get("applied") is False
    a3 = all(
        stage.get("arrived") == stage.get("passed", 0) + len(stage.get("stopped", []))
        for stage in facade_report.get("stages", [])
    )

    a4 = True
    for name in DECLARED_VARS:
        try:
            env_get = subprocess.run(
                ["npx", "convex", "env", "get", name],
                cwd=REPO_ROOT, capture_output=True, text=True, timeout=60, env=call_env,
            )
        except (OSError, subprocess.SubprocessError):
            print(f"smoke: A4 — could not read back {name}", file=sys.stderr)
            a4 = False
            continue
        # Length only, checked and never echoed — the value itself never
        # appears in a print, a log line or the persisted report.
        value_len = len(env_get.stdout.strip())
        if env_get.returncode != 0 or value_len == 0:
            print(f"smoke: A4 — {name} did not read back non-empty", file=sys.stderr)
            a4 = False

    ended = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
    passed = a1 and a2 and a3 and a4
    # The persisted ledger is built from the REAL facade report (above),
    # never from the `--plan`-only fixture — a failed run's ledger no
    # longer reads "balanced: true" over two invented people just because
    # `_two_person_dry_run_ledger()` always balances by construction. WPU9
    # (`engine_client.py`) does not exist yet, so its stage names/reasons
    # are not guessable here — if a future facade ever emits a stage or
    # reason outside this package's own closed vocabulary, that is folded
    # in as a `ledger_errors` entry (report.py's own sanctioned path for
    # exactly this) rather than crashing the run before ANY report is
    # written, which would reopen the same "evidence dies with the
    # process" gap this fix exists to close.
    try:
        report_ledger = _ledger_from_facade_report(facade_report)
        ledger_errors = None
    except LedgerError as exc:
        report_ledger = Ledger("linkedin", REASONS, FLAGS)
        ledger_errors = [exc]
    path, persisted = write_report(
        tool="linkedin",
        label="wpu11-smoke",
        ledger=report_ledger,
        started=started,
        ended=ended,
        applied=facade_report.get("applied", False),
        ledger_errors=ledger_errors,
        extra={
            "deployment": deployment,
            "facade_report": facade_report,
            "assertions": {"A1": a1, "A2": a2, "A3": a3, "A4": a4},
        },
    )

    result = {"mode": "run", "deployment": deployment, "passed": passed, "report_path": path}
    if as_json:
        print(json.dumps(result, indent=1))
    else:
        print(f"smoke {'PASSED' if passed else 'FAILED'} · report written to {path}")

    return 0 if passed else 1


def build_arg_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="smoke.py",
        description="linkedin engine smoke driver (PRD §3.7 step 3)",
    )
    parser.add_argument("--plan", action="store_true", help="print the plan only (default)")
    parser.add_argument("--run", action="store_true", help="run the real smoke (WPU11 only)")
    parser.add_argument("--deployment", default=None, help="override the target deployment name")
    parser.add_argument("--json", action="store_true", help="print one JSON object instead of text")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_arg_parser().parse_args(argv)
    deployment = resolve_deployment(args.deployment)
    if args.run:
        deployment_pin = resolve_deployment_pin(args.deployment)
        return run_smoke(deployment, deployment_pin, as_json=args.json)
    return run_plan(deployment, as_json=args.json)


if __name__ == "__main__":
    sys.exit(main())
