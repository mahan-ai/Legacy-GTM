"""
The `--smoke` driver (WPU11 U2, building on WPU11a's skeleton; PRD §3.7 step 3,
§3.10 rehearsal level 3, note 08 §4.6, §4.8, §6.5, §6.7, §6.8, §6.10).

Two calls make up a real smoke: `npx convex run control:status`, then
`run_two_person_dry_slot()` posting a two-person dry-run cohort through
WPU9's facade (`tools/linkedin/engine_client.py`, now built — this file
never hand-rolls a route, an `orderKey` or a hash; it calls the facade's own
`EngineClient`, `order_key()` and `order_immutable_hash()`). `--plan` is the
only mode this package's own acceptance exercises — it prints both calls and
the assertions a real `--run` applies, without opening a socket or importing
anything networked, which is what lets this file's own tests run with zero
deployment credentials.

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

# PRD §3.7's seven declared variables, in the order the plan prints them.
# WPU16 (decisions.md 2026-09-24): the Nairon Slack app's SLACK_BOT_TOKEN and
# SLACK_ALERTS_CHANNEL replace SLACK_WEBHOOK_URL. Must equal
# convex/convex.config.ts's env block (test_smoke.py pins it).
DECLARED_VARS: tuple[str, ...] = (
    "UNIPILE_API_KEY",
    "UNIPILE_DSN",
    "UNIPILE_WEBHOOK_SECRET",
    "ENGINE_FACADE_KEY",
    "SLACK_BOT_TOKEN",
    "SLACK_ALERTS_CHANNEL",
    "ATTIO_API_KEY",
)

# `.env.local` lives at the repo root (tools/linkedin/CLAUDE.md), never
# inside tools/linkedin/ itself.
ENV_LOCAL_PATH = os.path.join(REPO_ROOT, ".env.local")

# The fixture ids for the two-person dry run this file proves offline. Not
# real people — a ledger only needs a stable identity per row (ledger.py's
# `row_id`), and a bare string is its own id.
FIXTURE_PERSON_IDS: tuple[str, ...] = ("wpu11-smoke-person-1", "wpu11-smoke-person-2")

# The campaign and seat business ids `--run` posts the fixture cohort's real
# orders against, and the note text each order's single step hashes. Fixed,
# not read from any tab or config — this whole path never touches a real
# campaign or a real recipient. Whether a seat/campaign of these names
# exists on the dev deployment decides only whether `create` answers
# `created` or `order:malformed` (unknown seat/campaign); either way the
# ledger this file persists stops both rows `control:dry_run` (below),
# because that is what the rehearsal switch means regardless of which
# definite answer the create call itself returned.
SMOKE_CAMPAIGN_ID = "wpu11-smoke-campaign"
SMOKE_SEAT_ID = "wpu11-smoke-seat"
SMOKE_STEP_TEXT = "wpu11 smoke test note — dry run only, never delivered."

# REVIEW FIX (2026-09-19, WPU11 confirmed finding, high severity): the ONE
# `EngineRejected` code this smoke's own fixture campaign/seat are EXPECTED
# to produce on a real deployment where they were never created — a
# DEFINITE, well-formed 400 answer (`orders.ts`'s `refused(..., "order:
# malformed", "unknown seat"/"unknown campaign")`) that still proves the
# pipe connects: the facade received the order, authenticated it, looked
# the ids up, and answered structurally. Any OTHER `EngineRejected` code —
# most of all `engine:unauthorized`, the exact shape a wrong
# `ENGINE_FACADE_KEY` produces — is NOT expected here and must fail A5
# below, never look identical to the missing-fixture case it used to be
# indistinguishable from.
EXPECTED_REJECTION_CODE = "order:malformed"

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
        "         refuse control_dry_run_not_engaged (exit 1, report persisted) unless global.dryRun is True",
        "call 2 · run_two_person_dry_slot(client, now_ms) — WPU9's facade, tools/linkedin/engine_client.py",
        "         builds two orders for FIXTURE_PERSON_IDS (order_key/order_immutable_hash from the facade's",
        "         own helpers), posts each with client.submit_order(order), calls client.report_daily(),",
        "         and returns build_report()'s own shape: tool, applied, stages, balanced",
        "assertions --run applies:",
        "  A1 the returned report is balanced          report[\"balanced\"] is True",
        "  A2 applied is false                         report[\"applied\"] is False",
        "  A3 arrived == passed + stopped on every stage (ledger law, tools/CLAUDE.md)",
        "  A4 every declared variable reads back non-empty, via one `npx convex env get <NAME>` per variable,",
        "     the value captured and length-checked, NEVER printed:",
        "     " + ", ".join(DECLARED_VARS),
        "  A5 every fixture person's submit_order outcome is pipe-ok       a real success, or the one",
        f"     expected rejection code {EXPECTED_REJECTION_CODE!r} (fixture campaign/seat not created on the",
        "     target deployment) — any other rejection (e.g. engine:unauthorized) or an unresolved/unknown",
        "     outcome fails A5",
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
                "cmd": ["npx", "convex", "run", "--deployment", deployment, "control:status", json.dumps({"now": now_ms})],
                "assert": "the call returns, global is not null, global.dryRun is read and reported",
                "refuses": "control_dry_run_not_engaged, unless global.dryRun is True",
            },
            {
                "call": 2,
                "fn": "run_two_person_dry_slot(client, now_ms)",
                "dependency": "tools/linkedin/engine_client.py (WPU9's facade)",
                "does": (
                    "builds two orders for FIXTURE_PERSON_IDS via the facade's own order_key()/"
                    "order_immutable_hash(), posts each with client.submit_order(order), then "
                    "client.report_daily(); returns build_report()'s own shape"
                ),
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
            {
                "id": "A5",
                "desc": (
                    "every fixture person's submit_order outcome is pipe-ok: a real success, "
                    f"or the one expected rejection code {EXPECTED_REJECTION_CODE!r} (the fixture "
                    "campaign/seat not created on the target deployment) — any other rejection "
                    "(e.g. engine:unauthorized) or an unresolved/unknown outcome fails this"
                ),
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
    without littering `tools/linkedin/runs/`; real callers never pass it.

    REVIEW FIX (2026-09-19, WPU11 confirmed finding, medium severity): an
    empty `Ledger` has no stages, so `build_report` computed `balanced:
    true` here — the exact top-level shape A1/A2 define as a PASS
    (`balanced: true, applied: false`), on every one of these early-exit
    failure paths. A `ledger_errors` entry (report.py's own sanctioned
    path for folding a real problem into `unbalanced` without a fake
    stage) forces `balanced: false`, so a reader of the persisted JSON
    alone — not only the process exit code — can tell a failed smoke from
    a passing one."""
    ended = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
    path, _persisted = write_report(
        tool="linkedin",
        label="wpu11-smoke",
        ledger=Ledger("linkedin", REASONS, FLAGS),
        started=started,
        ended=ended,
        applied=False,
        ledger_errors=[LedgerError(f"smoke failed before any ledger stage ran: {reason}")],
        extra={"deployment": deployment, "failure": {"reason": reason, "detail": detail}},
        directory=directory,
    )
    return path


def run_two_person_dry_slot(client, *, now_ms: int) -> dict:
    """Call 2 of a real smoke, for real: posts a two-person dry-run cohort
    through WPU9's facade and returns `build_report()`'s own shape.

    `client` is an `EngineClient` constructed with `dry_run=False` —
    client-side dry run would skip the POST entirely and prove nothing
    about the deployment. The rehearsal that matters is the SERVER's: the
    control document's `dryRun` flag, which `run_smoke`'s call 1
    (`control:status`) already reads back and refuses on before this
    function is ever invoked (`control_dry_run_not_engaged`, a persisted
    failure report, exit 1) — the facade's shared secret cannot read the
    control document itself (PRD §3.2, "What the facade credential can and
    cannot do"), so this function's only path to that fact is through the
    caller that already has it, never a second guess of its own.

    Two orders, one per `FIXTURE_PERSON_IDS`, built from the facade's own
    `order_key()`/`order_immutable_hash()` — never hand-rolled — and posted
    with `client.submit_order()`, the resolver that retries a single
    deterministic `orderKey` rather than a raw `create_order()` single
    attempt. `EngineRejected`/`EngineUnknown` are caught PER PERSON: one
    fixture person's outcome never stops the other's, and the real outcome
    (created, existing, rejected, or unresolved) is recorded as ledger
    `detail`, never raised past this function.

    NO NEW ENGINE REASON CODE: both rows stop at stage `select` with the
    existing closed-vocabulary code `control:dry_run` regardless of the
    real outcome above — the same code `--plan`'s fixture ledger already
    asserts (PRD §2.4 layer 3: "every step runs, only the network write is
    skipped"). That network write is the sequencer's later send, not this
    order-acceptance call, so this smoke proves the pipe connects — control
    document read, order posted, daily report read — not a full send-path
    rehearsal, which is WPU12's canary, not this package's job.

    `client.report_daily()` runs last, for the run report; a raise there is
    left to `run_smoke`'s own try/except, which still persists a report on
    every exit path (`tools/CLAUDE.md`: "printing is not persisting")."""
    from tools.linkedin import engine_client  # WPU9, lazy — only reached from --run

    started = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
    step_hash = engine_client.body_hash(SMOKE_STEP_TEXT)
    body_hashes = (step_hash,)

    led = Ledger("linkedin", REASONS, FLAGS)
    stg = led.stage("select")
    stg.arrive(FIXTURE_PERSON_IDS)
    # REVIEW FIX (2026-09-19, WPU11 confirmed finding, high severity): the
    # ledger stop code stays `control:dry_run` no matter what — that is
    # PRD §2.4 layer 3's own rule, not a place to invent a new reason code
    # — but the REAL outcome is now also captured, structurally, in
    # `order_outcomes` below, which is what lets `run_smoke`'s A5 actually
    # read whether the pipe connected instead of only folding the outcome
    # into a free-text ledger `detail` that no assertion ever looked at.
    order_outcomes: list[dict] = []
    for person_id in FIXTURE_PERSON_IDS:
        order_key = engine_client.order_key(SMOKE_CAMPAIGN_ID, person_id, SMOKE_SEAT_ID, body_hashes)
        immutable_hash = engine_client.order_immutable_hash(
            SMOKE_CAMPAIGN_ID, person_id, SMOKE_SEAT_ID, body_hashes
        )
        order = {
            "orderKey": order_key,
            "orderImmutableHash": immutable_hash,
            "campaignId": SMOKE_CAMPAIGN_ID,
            "personId": person_id,
            "seatId": SMOKE_SEAT_ID,
            "attioRecordId": f"{person_id}-attio",
            "publicIdentifier": f"{person_id}-public",
            "profileUrl": f"https://www.linkedin.com/in/{person_id}",
            "steps": [{"stepId": "smoke-step-1", "text": SMOKE_STEP_TEXT, "bodyHash": step_hash}],
            "noteRequiresHook": False,
            "variantIndex": 0,
            "recipientTimezone": "Etc/UTC",
            "recipientTzSource": "default",
            "campaignWindow": {"startLocal": "09:00", "endLocal": "17:00", "days": [1, 2, 3, 4, 5], "source": "default"},
            "orderedAt": now_ms,
        }
        try:
            result = client.submit_order(order)
            detail = (
                f"submit_order: created={result.get('created')!r} "
                f"state={result.get('state')!r} resolvedBy={result.get('resolvedBy')!r}"
            )
            # A DEFINITE, successful answer (created or a repeat "exists")
            # always proves the pipe connects.
            order_outcomes.append({
                "person_id": person_id, "pipe_ok": True,
                "outcome": "created" if result.get("created") else "exists", "detail": detail,
            })
        except engine_client.EngineRejected as exc:
            detail = f"submit_order rejected: code={exc.code!r} status={exc.status!r}"
            # Only the one code this smoke's own fixture is documented to
            # produce when it doesn't exist on the target deployment
            # counts as pipe-ok — see EXPECTED_REJECTION_CODE's own
            # comment. Every other rejection code (engine:unauthorized on
            # a wrong facade key, order:key_conflict, sequence:duplicate_
            # profile, sequence:order_cancelled) is unexpected here and
            # must fail A5.
            order_outcomes.append({
                "person_id": person_id, "pipe_ok": exc.code == EXPECTED_REJECTION_CODE,
                "outcome": f"rejected:{exc.code}", "detail": detail,
            })
        except engine_client.EngineUnknown as exc:
            detail = f"submit_order unknown: status={exc.status!r} attempts={exc.attempts!r}"
            # An UNKNOWN outcome (timeout, 5xx, unresolved after retries)
            # never proves the pipe connects — it proves the opposite.
            order_outcomes.append({
                "person_id": person_id, "pipe_ok": False, "outcome": "unknown", "detail": detail,
            })
        except Exception as exc:  # noqa: BLE001 — REVIEW FIX (2026-09-19, WPU11
            # confirmed finding, medium severity): this docstring promises
            # "PER PERSON: one fixture person's outcome never stops the
            # other's ... never raised past this function", but only
            # EngineRejected/EngineUnknown were caught — any other
            # exception (a ValueError from a bad base_url, a json error, a
            # TypeError from an unexpected response shape) used to escape
            # this loop, skip person 2 entirely, and skip `stg.stop` for
            # the person(s) that never got their outcome recorded, leaving
            # the ledger stage unbalanced AND `run_smoke`'s own broad
            # `except Exception` writing a `two_person_dry_slot_raised`
            # report with no `order_outcomes` at all — A5's own evidence
            # channel empty for the exact failure class it exists to catch.
            # Recorded as a non-pipe-ok error outcome instead, so A5 fails
            # loudly with real evidence and person 2 still gets a chance.
            detail = f"submit_order raised {exc.__class__.__name__}: {exc}"
            order_outcomes.append({
                "person_id": person_id, "pipe_ok": False, "outcome": "error", "detail": detail,
            })
        stg.stop(person_id, "control:dry_run", detail)

    daily = client.report_daily()
    ended = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
    return build_report(
        tool="linkedin",
        label="wpu11-two-person-dry-slot",
        ledger=led,
        started=started,
        ended=ended,
        applied=False,
        extra={"report_daily": daily, "order_outcomes": order_outcomes},
    )


def run_smoke(deployment: str, deployment_pin: str, as_json: bool, *, directory: str | None = None) -> int:
    """The real smoke — exercised by WPU11 only, never by this package's
    acceptance. Call 1 over `npx convex run`; the rehearsal gate on
    `global.dryRun`; call 2 through the lazily imported facade (never at
    module import time, so plan mode and every other package's tests never
    pay for it); A1-A4; then a persisted report, written whether or not the
    run passed (report.py's own rule — the CLI decides the exit code, not
    the write) — INCLUDING every early failure path below, per
    `tools/CLAUDE.md`'s "printing is not persisting".

    `directory` is test-only — threaded to every `_write_failure_report`
    call and the final `write_report` call below, so `test_smoke.py` can
    prove every one of run_smoke's exit paths writes a real file without
    littering `tools/linkedin/runs/`; real callers never pass it.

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
            ["npx", "convex", "run", "--deployment", deployment, "control:status", json.dumps({"now": now_ms})],
            cwd=REPO_ROOT, capture_output=True, text=True, timeout=120, env=call_env,
        )
    except (OSError, subprocess.SubprocessError) as exc:
        print(f"smoke: call 1 (control:status) could not run — {exc}", file=sys.stderr)
        path = _write_failure_report(deployment, started, reason="call1_could_not_run", detail=str(exc), directory=directory)
        print(f"smoke: report written to {path}", file=sys.stderr)
        return 1
    if call1.returncode != 0:
        detail = call1.stderr.strip()
        print(f"smoke: call 1 (control:status) failed:\n{detail}", file=sys.stderr)
        path = _write_failure_report(deployment, started, reason="call1_failed", detail=detail, directory=directory)
        print(f"smoke: report written to {path}", file=sys.stderr)
        return 1
    try:
        status = json.loads(call1.stdout)
    except json.JSONDecodeError:
        print("smoke: call 1 (control:status) did not return JSON", file=sys.stderr)
        path = _write_failure_report(
            deployment, started, reason="call1_not_json", detail=call1.stdout.strip()[:500],
            directory=directory,
        )
        print(f"smoke: report written to {path}", file=sys.stderr)
        return 1
    glob = status.get("global") if isinstance(status, dict) else None
    if glob is None:
        print("smoke: call 1 — global is null", file=sys.stderr)
        path = _write_failure_report(deployment, started, reason="call1_global_null", detail="", directory=directory)
        print(f"smoke: report written to {path}", file=sys.stderr)
        return 1
    print(f"call 1 · control:status returned · global.dryRun = {glob.get('dryRun')!r}")

    # The rehearsal gate, right here, before anything is posted (PRD §3.10
    # rehearsal level 3: "dry run, ledger must balance"). The facade's
    # shared secret cannot read the control document itself (§3.2), so
    # `run_smoke` — the only caller with `glob` in hand — is the one place
    # this can be checked at all; `run_two_person_dry_slot` is never
    # invoked unless this already reads True.
    if glob.get("dryRun") is not True:
        print(
            f"smoke: refusing — control document dryRun is not engaged (dryRun={glob.get('dryRun')!r})",
            file=sys.stderr,
        )
        path = _write_failure_report(
            deployment, started, reason="control_dry_run_not_engaged",
            detail=f"global.dryRun={glob.get('dryRun')!r}", directory=directory,
        )
        print(f"smoke: report written to {path}", file=sys.stderr)
        return 1

    try:
        from tools.linkedin import engine_client  # WPU9, lazy on purpose
    except ImportError as exc:
        print(
            f"smoke: call 2 unavailable — could not import tools.linkedin.engine_client (WPU9's facade): {exc}",
            file=sys.stderr,
        )
        path = _write_failure_report(
            deployment, started, reason="facade_missing", detail=str(exc), directory=directory,
        )
        print(f"smoke: report written to {path}", file=sys.stderr)
        return 1

    # REVIEW FIX (2026-09-19, WPU11 confirmed finding, high severity): the
    # facade base URL is `https://<deployment>.convex.site` (the resolved
    # bare deployment name, http.ts's FACADE_ROUTES mounted at that host's
    # root — `/orders`, `/report/daily`, never `/unipile`, which is the
    # webhook ingress route, a different mount entirely). `ENGINE_URL` is
    # not one of PRD §3.7's seven declared variables and is never exported by
    # deploy.sh, so leaving `base_url` unset let `EngineClient` fall back to
    # `os.environ.get("ENGINE_URL")` — empty — and `_do_request` then built
    # a relative `urllib.request.Request("/orders", ...)`, which raises
    # `ValueError: unknown url type` before a single HTTP request is made.
    # Derived here, from the same `deployment` this function already
    # resolved and reports on, never from a new env var.
    facade_base_url = f"https://{deployment}.convex.site"
    client = engine_client.EngineClient(base_url=facade_base_url, dry_run=False)
    try:
        facade_report = run_two_person_dry_slot(client, now_ms=now_ms)
    except Exception as exc:  # noqa: BLE001 — never lose the evidence to an unhandled raise
        print(f"smoke: call 2 (run_two_person_dry_slot) raised — {exc}", file=sys.stderr)
        path = _write_failure_report(
            deployment, started, reason="two_person_dry_slot_raised", detail=str(exc), directory=directory,
        )
        print(f"smoke: report written to {path}", file=sys.stderr)
        return 1

    # `run_two_person_dry_slot` already returns a report shaped like
    # `build_report()`'s own output — tool, applied, stages, balanced —
    # which is what lets A1-A3 below read it exactly the way every other
    # tool's report is read.
    a1 = facade_report.get("balanced") is True
    a2 = facade_report.get("applied") is False
    a3 = all(
        stage.get("arrived") == stage.get("passed", 0) + len(stage.get("stopped", []))
        for stage in facade_report.get("stages", [])
    )

    # A5 (review finding — nothing read the order outcome, so A1-A3 were
    # true by construction and `passed` could never fail): every fixture
    # person's `submit_order` outcome must be pipe-ok — a real success, or
    # the one EXPECTED rejection code the module docstring documents
    # (order:malformed, the fixture campaign/seat not existing on the
    # target deployment). An empty or short list (a facade report that
    # never reached `run_two_person_dry_slot`'s own order loop at all)
    # fails closed, not vacuously true.
    order_outcomes = facade_report.get("report", {}).get("order_outcomes", [])
    a5 = len(order_outcomes) == len(FIXTURE_PERSON_IDS) and all(
        o.get("pipe_ok") is True for o in order_outcomes
    )

    a4 = True
    for name in DECLARED_VARS:
        try:
            env_get = subprocess.run(
                ["npx", "convex", "env", "get", "--deployment", deployment, name],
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

    if not a5:
        print(
            f"smoke: A5 — an order outcome did not prove the pipe connects: {order_outcomes!r}",
            file=sys.stderr,
        )

    ended = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
    passed = a1 and a2 and a3 and a4 and a5
    # The persisted ledger is built from the REAL facade report (above),
    # never from the `--plan`-only fixture — a failed run's ledger no
    # longer reads "balanced: true" over two invented people just because
    # `_two_person_dry_run_ledger()` always balances by construction. Even
    # though `run_two_person_dry_slot` only ever emits this package's own
    # closed vocabulary today, a future change to it is not trusted blind:
    # a stage or reason outside `reasons.py` is folded in as a
    # `ledger_errors` entry (report.py's own sanctioned path for exactly
    # this) rather than crashing the run before ANY report is written,
    # which would reopen the same "evidence dies with the process" gap
    # this fix exists to close.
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
        directory=directory,
        extra={
            "deployment": deployment,
            "facade_report": facade_report,
            "assertions": {"A1": a1, "A2": a2, "A3": a3, "A4": a4, "A5": a5},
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
    parser.add_argument("--deployment", default=None, help="override the target deployment name (bare, no prefix)")
    parser.add_argument(
        "--deployment-pin", default=None,
        help=(
            "the exact prefixed CONVEX_DEPLOYMENT value (e.g. 'dev:foo' or 'local:foo') to force into "
            "every real npx subprocess — deploy.sh passes this through from .env.local's own RAW_VALUE "
            "so a 'local:' deployment is never silently re-pinned to 'dev:' (review finding). When "
            "omitted, resolve_deployment_pin's own dev:-assuming guess applies, for direct callers that "
            "never had a real prefix to carry"
        ),
    )
    parser.add_argument("--json", action="store_true", help="print one JSON object instead of text")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_arg_parser().parse_args(argv)
    deployment = resolve_deployment(args.deployment)
    if args.run:
        deployment_pin = args.deployment_pin or resolve_deployment_pin(args.deployment)
        return run_smoke(deployment, deployment_pin, as_json=args.json)
    return run_plan(deployment, as_json=args.json)


if __name__ == "__main__":
    sys.exit(main())
