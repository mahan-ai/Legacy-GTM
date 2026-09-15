"""
cutover — the WP15 go checklist, as a real ledger tool.

The go checklist a human (or the operator swarm, `context/process/
09-agent-operator.md`) reads before the cutover is called done used to be a
one-off report (`tools/ingest/runs/2026-09-15-cutover-checklist.json`) whose
generator lived in a scratchpad and is gone. This module rebuilds it as a
station that prints the checklist any day: one ledger stage, `checklist`,
whose rows are the ten go items from `context/process/10-smartlead-migration.md`
§6 and `context/process/decisions.md` (2026-09-15/16). Every item is
evaluated LIVE — no cached answer, no assumption — and every row that isn't
`ok` carries a closed reason naming who owns the fix:

    cutover:blocked_jay          needs mailboxes/credentials from Jay's platform
    cutover:blocked_luka         needs Luka: the go, SLACK_WEBHOOK_URL, key rotation
    cutover:blocked_orchestrator something the operator can still do itself
    cutover:failing              a check that ran and came back red

`cutover:unverified` is a FLAG, not a stop (`reasons.CUTOVER_FLAGS`) — a row
that could not be evaluated (no key, no network, a dependency down) still
`pass_on`s the ledger (it isn't blocked on anyone), but is flagged so the
report says exactly why it couldn't be proven. The `go` boolean at the top
of the report is `True` only when every row's own status is literally `ok`
— an unverified row never counts toward `go`, flag or not.

This tool is READ-ONLY, unconditionally: there is no `--apply` flag anywhere
in this file. It never activates a campaign, never pushes a lead, never
writes `.env`, never edits the sheet. Every write happens once, by hand, per
`tools/ingest/CLAUDE.md`'s "THE FLIP (WP15)" section.

    python3 -m tools.ingest.cutover                    # dry, default label
    python3 -m tools.ingest.cutover --label first       # tools/ingest/runs/<date>-cutover-first.json
    python3 -m tools.ingest.cutover --strict            # exit 1 when go is False
    python3 -m tools.ingest.cutover --selftest          # fixtures only, no network

Exit code is about the RUN, not the checklist: 0 whenever the ledger
balances (a red checklist is information, the tool doing its job), 1 when a
stage doesn't balance OR (with `--strict`) when `go` is False.
"""
from __future__ import annotations

import argparse
import contextlib
import io
import json
import os
import re
import subprocess
import sys
import tempfile
import urllib.parse
from collections import Counter
from datetime import datetime, timedelta, timezone
from typing import Callable

from . import report as report_mod
from .ledger import Ledger
from .reasons import CUTOVER_FLAGS, CUTOVER_REASONS
from .smartlead import SmartleadProvider

TOOL = "ingest"
LAMBDA_FUNCTION = "gtm-ingest"
LOG_GROUP = "/aws/lambda/gtm-ingest"
AWS_REGION_DEFAULT = "us-east-1"
DEFAULT_WEBHOOK_ID = "855794"
DEFAULT_MIN_MAILBOXES = 10
MIN_WARMUP_DAYS = 14
EXPECTED_CAMPAIGN_COUNT = 35
REQUIRED_WEBHOOK_EVENTS = frozenset({
    "EMAIL_REPLY", "EMAIL_BOUNCE", "LEAD_UNSUBSCRIBED", "LEAD_CATEGORY_UPDATED",
})


def _repo_root() -> str:
    return os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


def _run_subprocess(args: list[str], *, timeout: int = 30,
                    cwd: str | None = None) -> tuple[bool, str, str]:
    """`(ok, stdout, stderr)`. Never raises — a missing binary, a timeout or
    a non-zero exit all come back as `ok=False` with the vendor/tool text
    kept verbatim, so a caller can turn ANY failed dependency into
    `cutover:unverified` instead of crashing the whole checklist over one
    unreachable subprocess."""
    try:
        proc = subprocess.run(args, capture_output=True, text=True, timeout=timeout,
                              cwd=cwd or _repo_root())
    except (OSError, subprocess.TimeoutExpired) as e:
        return False, "", str(e)
    if proc.returncode != 0:
        return False, proc.stdout, (proc.stderr or proc.stdout or f"exit {proc.returncode}")
    return True, proc.stdout, proc.stderr


def _redact_k(url: str) -> str:
    """Same posture as `smartlead.redact` but for the webhook route's `k=`
    URL token — a built URL is never named in the raw."""
    return re.sub(r"([?&]k=)[^&]*", r"\1***", url)


def _lambda_environment(region: str) -> tuple[dict | None, str]:
    """`(env vars dict, "")` or `(None, error)` — one call, whichever items
    need the Lambda's environment read from it."""
    ok, out, err = _run_subprocess([
        "aws", "lambda", "get-function-configuration",
        "--function-name", LAMBDA_FUNCTION, "--region", region,
        "--query", "Environment.Variables", "--output", "json",
    ])
    if not ok:
        return None, err.strip() or "aws lambda get-function-configuration failed"
    try:
        return json.loads(out or "{}"), ""
    except json.JSONDecodeError as e:
        return None, f"could not parse aws lambda output: {e}"


def _fetch_fleet(region: str) -> tuple[dict | None, dict | None, str]:
    """`(accounts, warmup, "")` — `accounts` is `{email: Account}`, `warmup`
    is `{email: raw warmup_stats dict}`, read once and shared by the two
    items (fleet readiness, warmup age) that both need the same fleet read.
    `(None, None, error)` on any failure — no key, no network, a vendor
    error."""
    try:
        provider = SmartleadProvider(dry_run=True)
        if not provider.api_key:
            return None, None, "SMARTLEAD_API_KEY is not set"
        accounts = provider.accounts(warmup_stats=True)
    except Exception as e:
        return None, None, str(e)
    warmup = {email: (acct.raw.get("warmup_stats") or {}) for email, acct in accounts.items()}
    return accounts, warmup, ""


def _recent_deliveries(region: str) -> tuple[int | None, str]:
    """Count of CloudWatch log events for the Lambda matching "webhook
    smartlead" in the last 24h — `(None, error)` when the read itself fails,
    never when the count is legitimately zero (that is a fact about
    traffic, not about whether the read worked)."""
    since_ms = int((datetime.now(timezone.utc) - timedelta(hours=24)).timestamp() * 1000)
    ok, out, err = _run_subprocess([
        "aws", "logs", "filter-log-events",
        "--log-group-name", LOG_GROUP, "--region", region,
        "--start-time", str(since_ms), "--filter-pattern", "webhook smartlead",
        "--output", "json",
    ], timeout=60)
    if not ok:
        return None, err.strip() or "aws logs filter-log-events failed"
    try:
        data = json.loads(out or "{}")
    except json.JSONDecodeError as e:
        return None, f"could not parse aws logs output: {e}"
    return len(data.get("events") or []), ""


class _Ctx:
    """Per-run scratch: lazy, memoized reads shared across items so two
    items needing the same live fact (the Lambda env; the fleet) cost one
    network round trip, not two."""

    def __init__(self, *, min_mailboxes: int, webhook_id: str, region: str, today: str):
        self.min_mailboxes = min_mailboxes
        self.webhook_id = webhook_id
        self.region = region
        self.today = today
        self._lambda_env: tuple[dict | None, str] | None = None
        self._fleet: tuple[dict | None, dict | None, str] | None = None

    def lambda_env(self) -> tuple[dict | None, str]:
        if self._lambda_env is None:
            self._lambda_env = _lambda_environment(self.region)
        return self._lambda_env

    def fleet(self) -> tuple[dict | None, dict | None, str]:
        if self._fleet is None:
            self._fleet = _fetch_fleet(self.region)
        return self._fleet

    def recent_deliveries(self) -> tuple[int | None, str]:
        return _recent_deliveries(self.region)


# ──────────────────────────────────────────────────────────────── the items

def check_sending_provider(ctx: _Ctx) -> tuple[str, str]:
    """Item 1: `SENDING_PROVIDER=smartlead` in `.env` (read straight off
    `os.environ` — the caller sourced `.env` before running this tool,
    exactly like every other acceptance command in this package) AND in the
    Lambda's own environment. `.env` is only ever edited by Luka's own hand
    (`tools/ingest/CLAUDE.md`, "THE FLIP"); the Lambda side is a plain
    redeploy the orchestrator can run itself — so the two failure modes name
    different owners."""
    env_value = os.environ.get("SENDING_PROVIDER", "")
    if env_value != "smartlead":
        return ("blocked_luka",
                f".env SENDING_PROVIDER={env_value or '(unset)'!r}, not 'smartlead' — "
                f"only Luka edits .env by hand (tools/ingest/CLAUDE.md, THE FLIP)")
    lambda_env, err = ctx.lambda_env()
    if lambda_env is None:
        return "unverified", f"could not read the Lambda environment: {err}"
    lambda_value = lambda_env.get("SENDING_PROVIDER", "")
    if lambda_value != "smartlead":
        return ("blocked_orchestrator",
                f"Lambda SENDING_PROVIDER={lambda_value or '(unset)'!r}, not 'smartlead' — "
                f"redeploy with SENDING_PROVIDER=smartlead in the shell (deploy/deploy.sh)")
    return "ok", "SENDING_PROVIDER=smartlead in both .env and the Lambda"


def check_attio_schema(ctx: _Ctx) -> tuple[str, str]:
    """Item 2: `schema.check` in-process. Create-only and idempotent, so any
    gap is something the orchestrator can close itself with `schema apply
    --apply` — never a Luka or Jay blocker."""
    try:
        from .attio import Attio
        from . import schema
        rep = schema.check(Attio(dry_run=True))
    except Exception as e:
        return "unverified", f"schema.check raised: {e}"
    attrs, opts = rep["stages"][0], rep["stages"][1]
    if rep.get("ok"):
        return "ok", f"{attrs['passed']} attributes, {opts['passed']} options present, 0 missing"
    gaps = [s["id"] for stage in rep["stages"] for s in stage["stopped"]]
    return ("blocked_orchestrator",
            f"{len(gaps)} gap(s): {', '.join(gaps)} — run schema apply --apply")


def check_routing(ctx: _Ctx) -> tuple[str, str]:
    """Item 3: `campaign_reconcile --provider smartlead --routing-only`.
    ROUTING (is every tab row one correctly named campaign with matching
    copy) is the ok/not-ok bar. CONFIGURED (can it also currently send —
    senders, BCC, schedule) is recorded as detail only, because a routing-
    correct-but-not-yet-sendable tab is exactly WP12's documented, expected
    state while WP13's fleet is empty — see `routing_verdict`'s docstring.
    When routing itself is short of 35/35, that is a real defect
    (`cutover:failing`); when routing is clean but configured is short
    PURELY on `check:not_configured` (no senders/BCC yet), that is the fleet
    gap, `cutover:blocked_jay`; any other configured shortfall is a genuine
    defect, `cutover:failing`."""
    from . import campaign_reconcile

    argv = ["--provider", "smartlead", "--routing-only", "--label", "cutover-routing"]
    out, err = io.StringIO(), io.StringIO()
    exc: Exception | None = None
    try:
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            campaign_reconcile.main(argv)
    except Exception as e:
        exc = e
    combined = out.getvalue() + err.getvalue()

    if exc is not None:
        ok, sub_out, sub_err = _run_subprocess(
            [sys.executable, "-m", "tools.ingest.campaign_reconcile", *argv], timeout=180)
        combined = sub_out + sub_err
        if not ok:
            return ("unverified",
                    f"campaign_reconcile failed in-process ({exc}) and by subprocess: "
                    f"{sub_err.strip()[:300]}")

    match = re.search(r"wrote (\S+\.json)", combined)
    if not match:
        return "unverified", "campaign_reconcile ran but printed no report path to parse"
    try:
        with open(match.group(1)) as f:
            cr_report = json.load(f)
        routing = cr_report["report"]["routing"]
        configured = cr_report["report"]["configured"]
    except (OSError, KeyError, json.JSONDecodeError) as e:
        return "unverified", f"could not read {match.group(1)}: {e}"

    detail = (f"routing {routing['passed']}/{routing['total']}; "
              f"configured {configured['passed']}/{configured['total']}")
    if configured["reasons"]:
        detail += " (" + ", ".join(f"{k} x{v}" for k, v in sorted(configured["reasons"].items())) + ")"

    if routing["total"] != EXPECTED_CAMPAIGN_COUNT or routing["passed"] != routing["total"]:
        return "failing", detail
    if configured["passed"] == configured["total"]:
        return "ok", detail
    if set(configured["reasons"]) <= {"check:not_configured"}:
        return "blocked_jay", detail
    return "failing", detail


def check_fleet(ctx: _Ctx) -> tuple[str, str]:
    """Item 4: the fleet report's own pool math (`fleet.smartlead_pool`) —
    ok once at least `min_mailboxes` are pool-ready (connected, warm,
    named, signed, carrying the required BCC); else it's the mailbox
    shortage, Jay's."""
    from . import fleet

    accounts, warmup, err = ctx.fleet()
    if accounts is None:
        return "unverified", f"could not read the Smartlead fleet: {err}"
    config = fleet.load_config()
    pool_cfg = config.get("pool") or {}
    pool, _exclusions = fleet.smartlead_pool(
        accounts, warmup,
        min_days=pool_cfg.get("min_days_in_warmup", MIN_WARMUP_DAYS),
        good_reputation=tuple(pool_cfg.get("good_reputation", ("good", "excellent"))),
        min_reputation_percent=float(pool_cfg.get("min_reputation_percent", 90)),
    )
    detail = f"{len(pool)} of {len(accounts)} mailboxes pool-ready with BCC"
    if len(pool) >= ctx.min_mailboxes:
        return "ok", detail
    return "blocked_jay", detail + f" (need >= {ctx.min_mailboxes})"


def check_webhook(ctx: _Ctx) -> tuple[str, str]:
    """Item 5: the live subscription, read straight from Smartlead. Config
    problems (wrong association, wrong host, missing events) are
    `cutover:failing` — those are real defects, fixable without Jay or
    Luka. A config that checks out but has seen zero deliveries in the last
    24h is `cutover:unverified`, not failing — there is genuinely no
    traffic to observe yet while the fleet is empty (item 4)."""
    provider = SmartleadProvider(dry_run=True)
    if not provider.api_key:
        return "unverified", "SMARTLEAD_API_KEY is not set"
    try:
        sub = provider._request("GET", f"/webhook/{ctx.webhook_id}")
    except Exception as e:
        return "unverified", f"could not read webhook {ctx.webhook_id}: {e}"
    if not sub:
        return "failing", f"webhook {ctx.webhook_id} does not exist"

    row = sub[0] if isinstance(sub, list) and sub else sub
    if isinstance(row, dict) and isinstance(row.get("data"), dict):
        # `GET /webhook/{id}` wraps the real fields under `data`
        # (`{"ok": true, "data": {...}}`) — live-confirmed 2026-09-16 against
        # subscription 855794. Undocumented anywhere; unwrap defensively.
        row = row["data"]
    if not isinstance(row, dict):
        return "unverified", f"unexpected webhook response shape: {type(row).__name__}"

    assoc = row.get("association_type") or row.get("associationType")
    selected_target = row.get("selected_target")
    # The create param is `association_type: "user"|"client"|"campaign"`, but
    # the READ shape carries no such string on this subscription — only a
    # numeric `selected_target` (research: smartlead-webhooks-2026-09-15.md
    # #2b names a "legacy numeric 1/2/3" encoding whose order Smartlead never
    # documents). Subscription 855794 was created with association_type
    # "user" (decisions.md 2026-09-15 23:51) and reads back selected_target=1
    # — on that one confirmed data point, 1 is treated as "user" here.
    assoc_ok = assoc == "user" or (assoc is None and selected_target == 1)
    url = row.get("webhook_url") or row.get("url") or ""
    event_map = row.get("event_type_map")
    if isinstance(event_map, dict):
        events = {k for k, v in event_map.items() if v}
    else:
        events = set(row.get("categories") or row.get("event_types") or row.get("events") or [])
    missing_events = REQUIRED_WEBHOOK_EVENTS - events
    host = urllib.parse.urlparse(url).hostname or ""

    problems = []
    if not assoc_ok:
        problems.append(f"association_type={assoc!r} selected_target={selected_target!r}, want 'user'")
    if host != "gtm-ingest.vercel.app":
        problems.append(f"host={host!r}, want gtm-ingest.vercel.app")
    if missing_events:
        problems.append(f"missing events {sorted(missing_events)}")
    if problems:
        return "failing", "; ".join(problems) + f" (url {_redact_k(url)})"

    deliveries, derr = ctx.recent_deliveries()
    if deliveries is None:
        return "unverified", f"webhook config ok (url {_redact_k(url)}) but deliveries unknown: {derr}"
    if deliveries == 0:
        return ("unverified",
                f"webhook {ctx.webhook_id} configured correctly (url {_redact_k(url)}) "
                f"but 0 deliveries in the last 24h — no traffic yet")
    return "ok", f"webhook {ctx.webhook_id} configured correctly, {deliveries} deliveries in the last 24h"


def check_sweep_scheduled(ctx: _Ctx) -> tuple[str, str]:
    """Item 6: does the daily loop actually carry the sweep as step 0."""
    path = os.path.join(_repo_root(), "context", "process", "workflows", "daily-loop.js")
    try:
        with open(path) as f:
            text = f.read()
    except OSError as e:
        return "unverified", f"could not read {path}: {e}"
    if "day:sweep" in text:
        return "ok", "daily-loop step 0"
    return "blocked_orchestrator", "no day:sweep step found in context/process/workflows/daily-loop.js"


def check_instantly_export(ctx: _Ctx) -> tuple[str, str]:
    """Item 7: the Instantly history export is archived before that account
    is ever touched again."""
    path = os.path.join(_repo_root(), "context", "research", "data",
                        "instantly-exports", "_manifest.json")
    if not os.path.exists(path):
        return ("blocked_orchestrator",
                f"{path} does not exist — run instantly_leads_cleanup --apply")
    try:
        with open(path) as f:
            manifest = json.load(f)
    except (OSError, json.JSONDecodeError) as e:
        return "unverified", f"could not read {path}: {e}"
    count = len(manifest) if isinstance(manifest, dict) else 0
    if count:
        return "ok", f"{count} files archived in {path}"
    return "blocked_orchestrator", f"{path} exists but lists no files"


def check_slack(ctx: _Ctx) -> tuple[str, str]:
    """Item 8: `SLACK_WEBHOOK_URL` in `.env` and in the Lambda. Missing from
    `.env` is Luka's (only he creates the incoming webhook at
    api.slack.com/apps); present in `.env` but missing from the Lambda is a
    plain redeploy, the orchestrator's own job."""
    env_value = os.environ.get("SLACK_WEBHOOK_URL", "")
    if not env_value:
        return ("blocked_luka",
                "SLACK_WEBHOOK_URL not set in .env — create at api.slack.com/apps "
                "-> Incoming Webhooks")
    lambda_env, err = ctx.lambda_env()
    if lambda_env is None:
        return "unverified", f"could not read the Lambda environment: {err}"
    if not lambda_env.get("SLACK_WEBHOOK_URL"):
        return ("blocked_orchestrator",
                "SLACK_WEBHOOK_URL is in .env but not in the Lambda — redeploy")
    return "ok", "SLACK_WEBHOOK_URL set in .env and in the Lambda"


def check_cutover_go(ctx: _Ctx) -> tuple[str, str]:
    """Item 9: only Luka can record the go; this only ever reads for it."""
    path = os.path.join(_repo_root(), "context", "process", "loop-ledger.md")
    try:
        with open(path) as f:
            lines = f.readlines()
    except OSError as e:
        return "unverified", f"could not read {path}: {e}"
    for line in lines:
        low = line.lower()
        if "cutover go" in low and "recorded" in low and ctx.today in line:
            return "ok", line.strip()
    return "blocked_luka", f"no loop-ledger.md line dated {ctx.today} recording the cutover go"


def check_mailbox_warmup(ctx: _Ctx) -> tuple[str, str]:
    """Item 10: from the SAME fleet read item 4 used, count mailboxes whose
    `days_in_warmup` has reached 14 — the age gate alone, independent of
    reputation (fleet readiness, item 4, already folds reputation in)."""
    accounts, _warmup, err = ctx.fleet()
    if accounts is None:
        return "unverified", f"could not read the Smartlead fleet: {err}"
    days_by_email: dict[str, int] = {}
    for email, acct in accounts.items():
        stats = acct.raw.get("warmup_stats") or {}
        try:
            days_by_email[email] = int(stats.get("days_in_warmup"))
        except (TypeError, ValueError):
            continue
    mature = sum(1 for d in days_by_email.values() if d >= MIN_WARMUP_DAYS)
    if mature >= ctx.min_mailboxes:
        return "ok", f"{mature} of {len(accounts)} mailboxes have >= {MIN_WARMUP_DAYS} days warmup"
    if days_by_email:
        newest_days = min(days_by_email.values())
        remaining = max(0, MIN_WARMUP_DAYS - newest_days)
        detail = (f"{mature} of {len(accounts)} mailboxes have >= {MIN_WARMUP_DAYS} days warmup "
                  f"(need >= {ctx.min_mailboxes}); newest mailbox is at {newest_days}d, "
                  f"{remaining}d remaining")
    else:
        detail = (f"{mature} of {len(accounts)} mailboxes have >= {MIN_WARMUP_DAYS} days warmup; "
                  f"no warmup stats available")
    return "blocked_jay", detail


CHECKS: tuple[tuple[str, Callable[[_Ctx], tuple[str, str]]], ...] = (
    ("SENDING_PROVIDER=smartlead in .env and the Lambda", check_sending_provider),
    ("Attio schema: 0 missing", check_attio_schema),
    (f"Routing: {EXPECTED_CAMPAIGN_COUNT}/{EXPECTED_CAMPAIGN_COUNT} tab rows are one "
     f"correctly named campaign", check_routing),
    ("Fleet: mailboxes pool-ready with BCC", check_fleet),
    ("Webhook subscription live with real deliveries", check_webhook),
    ("sweep_completed scheduled", check_sweep_scheduled),
    ("Instantly export archived", check_instantly_export),
    ("SLACK_WEBHOOK_URL set (.env and the Lambda)", check_slack),
    ("Cutover go recorded in loop-ledger.md", check_cutover_go),
    (f"Mailbox warmup age (>= {MIN_WARMUP_DAYS} days)", check_mailbox_warmup),
)


# ─────────────────────────────────────────────────────────────────── run

def run(*, label: str | None, min_mailboxes: int = DEFAULT_MIN_MAILBOXES,
        webhook_id: str = DEFAULT_WEBHOOK_ID, region: str | None = None,
        checks: tuple[tuple[str, Callable[[_Ctx], tuple[str, str]]], ...] | None = None,
        directory: str | None = None) -> dict:
    """One checklist pass. Every item is evaluated live; nothing here writes
    to Attio, Smartlead, the sheet or `.env`. Returns the persisted report
    dict (with `run_path` and `go` attached)."""
    started = report_mod.now_iso()
    region = region or os.environ.get("AWS_REGION", AWS_REGION_DEFAULT)
    today = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    ctx = _Ctx(min_mailboxes=min_mailboxes, webhook_id=webhook_id, region=region, today=today)
    items = checks if checks is not None else CHECKS

    led = Ledger("cutover", vocabulary=CUTOVER_REASONS, flag_vocabulary=CUTOVER_FLAGS)
    stage = led.stage("checklist")
    rows: list[dict] = []

    for item, fn in items:
        stage.arrive(item)
        try:
            status, detail = fn(ctx)
        except Exception as e:
            status, detail = "unverified", f"check raised: {e}"
        if status == "ok":
            stage.pass_on(item)
        elif status == "unverified":
            stage.pass_on(item)
            stage.flag(item, "cutover:unverified", detail)
        else:
            stage.stop(item, f"cutover:{status}", detail)
        rows.append({"item": item, "status": status, "detail": detail})

    go = all(r["status"] == "ok" for r in rows)
    ended = report_mod.now_iso()
    run_label = "cutover" if not label else f"cutover-{label}"
    path, rep = report_mod.write_report(
        tool=TOOL, label=run_label, ledger=led, started=started, ended=ended,
        applied=False, extra={"checklist": rows}, directory=directory,
    )
    rep["go"] = go
    if path:
        with open(path, "w") as f:
            f.write(json.dumps(rep, indent=1))
            f.write("\n")
    rep["run_path"] = path
    return rep


def _print_table(rows: list[dict]) -> None:
    width = max((len(r["item"]) for r in rows), default=4)
    for r in rows:
        print(f"{r['item']:<{width}}  {r['status']:<18}  {r['detail']}")
    counts = Counter(r["status"] for r in rows)
    print("\ntotals: " + ", ".join(f"{k}={v}" for k, v in sorted(counts.items())))


# ─────────────────────────────────────────────────────────────── selftest

def selftest() -> int:
    """Fixtures only, no network: fake items exercise `run()`'s own
    plumbing (the ledger, the flag/stop split, `go`, balance) without
    touching Attio, Smartlead, AWS or the sheet."""
    failures: list[str] = []

    def _check(label: str, condition: bool) -> None:
        print(f"  {'PASS' if condition else 'FAIL'}  {label}")
        if not condition:
            failures.append(label)

    def _make_ok(i: int):
        def _fn(ctx: _Ctx) -> tuple[str, str]:
            return "ok", f"fake ok {i}"
        return _fn

    with tempfile.TemporaryDirectory() as d:
        print("all-ok checklist")
        ok_checks = tuple((f"fake item {i}", _make_ok(i)) for i in range(3))
        rep = run(label="selftest-ok", checks=ok_checks, directory=d)
        _check("all-ok run balances", rep["balanced"])
        _check("all-ok run: go is True", rep["go"] is True)

        print("one blocked_jay")

        def _blocked(ctx: _Ctx) -> tuple[str, str]:
            return "blocked_jay", "fake: waiting on Jay"

        mixed_checks = ok_checks[:2] + (("fake blocked item", _blocked),)
        rep2 = run(label="selftest-blocked", checks=mixed_checks, directory=d)
        _check("blocked run balances", rep2["balanced"])
        _check("blocked run: go is False", rep2["go"] is False)
        stopped = rep2["stages"][0]["stopped"]
        _check("blocked item stops cutover:blocked_jay",
               any(s["id"] == "fake blocked item" and s["reason"] == "cutover:blocked_jay"
                   for s in stopped))

        print("a failing subprocess")

        def _bad_subprocess(ctx: _Ctx) -> tuple[str, str]:
            ok, _out, err = _run_subprocess(["/no/such/binary-xyz-cutover-selftest"])
            if not ok:
                return "unverified", f"subprocess failed: {err}"
            return "ok", "unexpected success"

        unverified_checks = ok_checks[:2] + (("fake unverified item", _bad_subprocess),)
        rep3 = run(label="selftest-unverified", checks=unverified_checks, directory=d)
        _check("unverified run balances", rep3["balanced"])
        _check("unverified run: go is False (an unverified row is not ok)", rep3["go"] is False)
        flags = rep3["stages"][0]["flags"]
        _check("unverified item flags cutover:unverified with the subprocess error",
               any(f["id"] == "fake unverified item" and f["reason"] == "cutover:unverified"
                   and "subprocess failed" in f["detail"] for f in flags))

    print(f"\n{len(failures)} failing check(s)" if failures else "\nall cutover selftest checks passed")
    return 0 if not failures else 1


# ─────────────────────────────────────────────────────────────────── CLI

def main(argv: list[str] | None = None) -> int:
    argv = sys.argv[1:] if argv is None else list(argv)
    parser = argparse.ArgumentParser(prog="python3 -m tools.ingest.cutover", description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--label", default=None, help="report is <date>-cutover[-<label>].json")
    parser.add_argument("--min-mailboxes", type=int, default=DEFAULT_MIN_MAILBOXES,
                        help="pool-ready / warm-enough threshold (default 10)")
    parser.add_argument("--webhook-id", default=DEFAULT_WEBHOOK_ID,
                        help="Smartlead webhook subscription id (default 855794)")
    parser.add_argument("--strict", action="store_true",
                        help="exit 1 when go is False (default: exit reflects only balance)")
    parser.add_argument("--selftest", action="store_true", help="fixtures only, no network")
    args = parser.parse_args(argv)

    if args.selftest:
        return selftest()

    rep = run(label=args.label, min_mailboxes=args.min_mailboxes, webhook_id=args.webhook_id)
    _print_table(rep["report"]["checklist"])
    print(f"\ngo: {rep['go']}")
    print(f"balanced: {rep['balanced']}")
    print(f"report: {rep.get('run_path')}")

    if not rep["balanced"]:
        print(rep.get("unbalanced"), file=sys.stderr)
        return 1
    if args.strict and not rep["go"]:
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
