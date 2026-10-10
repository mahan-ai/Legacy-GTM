"""
cutover — the WP15/WPL4 go checklist, as a real ledger tool.

The go checklist a human (or the operator swarm, `context/process/
09-agent-operator.md`) reads before a cutover is called done used to be a
one-off report (`tools/ingest/runs/2026-09-15-cutover-checklist.json`) whose
generator lived in a scratchpad and is gone. This module rebuilds it as a
station that prints the checklist any day: one ledger stage, `checklist`,
whose rows are CHANNEL-TAGGED (`'email'`, `'linkedin'` or `'both'`) so the
LinkedIn cutover can read green while the email cutover is still blocked on
Jay's mailboxes, and the reverse. The ten original rows are the go items
from `context/process/10-smartlead-migration.md` §6 and
`context/process/decisions.md` (2026-09-15/16); two vendor-neutral LinkedIn
rows (`context/process/11-linkedin-heyreach.md` §4, decisions.md 2026-09-16
18:16) sit alongside them:

    Planner LinkedIn block present with today's P
    LinkedIn go recorded in loop-ledger.md

The LinkedIn channel is the LinkedIn engine (Unipile + Convex,
`tools/linkedin/`, provider `unipile`). HeyReach retired 2026-09-24
(decisions.md 2026-09-24 17:26), and its three rows (seats, routing,
webhooks) went with it.

Every item is evaluated LIVE — no cached answer, no assumption — and every
row that isn't `ok` carries a closed reason naming who owns the fix (the
four owner codes are the same for every row, whichever channel it belongs
to):

    cutover:blocked_jay          needs mailboxes/credentials from Jay's platform
    cutover:blocked_luka         needs Luka: a go, a URL, an .env edit
    cutover:blocked_orchestrator something the operator can still do itself
    cutover:failing              a check that ran and came back red

`cutover:unverified` is a FLAG, not a stop (`reasons.CUTOVER_FLAGS`) — a row
that could not be evaluated (no key, no network, a dependency down) still
`pass_on`s the ledger (it isn't blocked on anyone), but is flagged so the
report says exactly why it couldn't be proven. `report['go']` is `True`
only when every row that RAN has status literally `ok` — an unverified row
never counts, flag or not. `report['go_by_channel']` breaks that same
question down to `{'email': ..., 'linkedin': ...}`, each computed only over
the rows tagged that channel or `'both'` that actually ran this pass; a
channel with no rows in the run reports `None`, never `True`.

This tool is READ-ONLY, unconditionally: there is no `--apply` flag anywhere
in this file. It never activates a campaign, never pushes a lead, never
writes `.env`, never edits the sheet. Every write happens once, by hand, per
`tools/ingest/docs/smartlead.md`'s "THE FLIP (WP15)" section.

    python3 -m tools.ingest.cutover                    # dry, default label, all rows
    python3 -m tools.ingest.cutover --label first       # tools/ingest/runs/<date>-cutover-first.json
    python3 -m tools.ingest.cutover --channel linkedin  # only linkedin + both rows
    python3 -m tools.ingest.cutover --strict            # exit 1 when go (of the rows that ran) is False
    python3 -m tools.ingest.cutover --selftest          # fixtures only, no network

Exit code is about the RUN, not the checklist: 0 whenever the ledger
balances (a red checklist is information, the tool doing its job), 1 when a
stage doesn't balance OR (with `--strict`) when `go` is False — and `go`
itself is keyed to whichever `--channel` filtered the row set, so
`--channel linkedin --strict` exits 1 until the LinkedIn rows specifically
are green, independent of the email rows' state.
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
from unittest import mock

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
    (`tools/ingest/docs/smartlead.md`, "THE FLIP"); the Lambda side is a plain
    redeploy the orchestrator can run itself — so the two failure modes name
    different owners."""
    env_value = os.environ.get("SENDING_PROVIDER", "")
    if env_value != "smartlead":
        return ("blocked_luka",
                f".env SENDING_PROVIDER={env_value or '(unset)'!r}, not 'smartlead' — "
                f"only Luka edits .env by hand (tools/ingest/docs/smartlead.md, THE FLIP)")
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


def _verdict_text(v: dict | None) -> str:
    if not v:
        return "0 rows"
    routing, configured = v["routing"], v["configured"]
    text = (f"routing {routing['passed']}/{routing['total']}; "
            f"configured {configured['passed']}/{configured['total']}")
    if configured["reasons"]:
        text += " (" + ", ".join(f"{k} x{n}"
                                 for k, n in sorted(configured["reasons"].items())) + ")"
    return text


def judge_routing(cr: dict) -> tuple[str, str]:
    """The go verdict over one `campaign_reconcile` report body
    (`report["report"]`). Only Live rows route leads (Status column,
    2026-09-30), so the go condition is the LIVE email rows alone
    (`by_status["Live"]`); Planning rows are reported beside them and never
    decide the go, and Archived rows are only counted.

        no Live email row          blocked_luka   flipping a row to Live is his call
        a Live row fails ROUTING   failing        not one correctly named campaign
        every Live row CONFIGURED  ok
        short only on not_configured  blocked_jay  no senders/BCC yet (the fleet)
        anything else              failing
    """
    by_status = cr.get("by_status")
    if not isinstance(by_status, dict) or "Live" not in by_status:
        return ("unverified",
                "campaign_reconcile report carries no by_status verdict (pre-Status report?)")
    live, planning = by_status.get("Live"), by_status.get("Planning")
    counts = cr.get("status_counts") or {}
    detail = (f"Live: {_verdict_text(live)} | Planning: {_verdict_text(planning)} | "
              f"Archived: {counts.get('Archived', 0)} skipped")
    live_routing, live_configured = live["routing"], live["configured"]
    if live_routing["total"] == 0:
        return ("blocked_luka",
                "0 Live email rows on the Campaigns tab: the email go needs at least one "
                "row's Status set to Live (a human decision) | " + detail)
    if live_routing["passed"] != live_routing["total"]:
        return "failing", detail
    if live_configured["passed"] == live_configured["total"]:
        return "ok", detail
    if set(live_configured["reasons"]) <= {"check:not_configured"}:
        return "blocked_jay", detail
    return "failing", detail


def check_routing(ctx: _Ctx) -> tuple[str, str]:
    """Item 3: `campaign_reconcile --provider smartlead --routing-only`, read
    back from its report and judged by `judge_routing`: the go condition is
    every LIVE email row being one correctly named, configured campaign;
    Planning rows are reported separately; zero Live rows blocks the email
    go on Luka. CONFIGURED short purely on `check:not_configured` (no
    senders/BCC yet) is the fleet gap, `cutover:blocked_jay`, exactly as
    before the Status column — see `routing_verdict`'s docstring."""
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
        tail = combined.strip().splitlines()[-1:] or [""]
        return ("unverified",
                f"campaign_reconcile ran but printed no report path to parse: {tail[0][:300]}")
    try:
        with open(match.group(1)) as f:
            cr_report = json.load(f)
        body = cr_report["report"]
    except (OSError, KeyError, json.JSONDecodeError) as e:
        return "unverified", f"could not read {match.group(1)}: {e}"
    return judge_routing(body)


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
        platforms_allowed=pool_cfg.get("platforms_allowed"),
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


# ─────────────────────────────────────────────────────────── LinkedIn items

def check_linkedin_plan_block(ctx: _Ctx) -> tuple[str, str]:
    """LinkedIn item 1: the planner's LinkedIn demand block (the four rows
    whose label ends in ' LinkedIn' — Podcast/Mentorship/Sales/Content) is
    present in today's month tab with at least one live P. Read through the
    planner's OWN sheet client (`tools.planner.sheet`) so no credential
    handling is duplicated here; a bare read failure is `unverified`, a
    missing or empty block is `blocked_orchestrator` — the sheet columns
    and the block itself are the agent's job (11-linkedin-heyreach.md §3),
    never Luka's or Jay's."""
    try:
        from tools.planner import sheet
    except Exception as e:
        return "unverified", f"could not import tools.planner.sheet: {e}"

    try:
        today = datetime.strptime(ctx.today, "%Y-%m-%d").date()
        tab = sheet.month_tab(today)
        client = sheet.GsheetsCLI()
        rows = client.get(f"'{tab}'!A1:BM16")
    except Exception as e:
        return "unverified", f"could not read the planner sheet: {e}"

    header = rows[0] if rows else []
    cols = sheet.day_columns(header, today)
    if cols is None:
        return "unverified", f"no column for {ctx.today} in the {tab!r} tab header"
    p_col, _e_col = cols
    p_idx = sheet._col_index(p_col)

    found: dict[str, int | None] = {}
    for row in rows[2:] if len(rows) > 2 else []:
        label = (row[0] if row else "") or ""
        if not label.endswith(" LinkedIn"):
            continue
        p_raw = row[p_idx] if p_idx < len(row) else ""
        text = str(p_raw).strip()
        try:
            found[label] = int(text) if text else 0
        except ValueError:
            found[label] = None

    if len(found) < 4:
        return ("blocked_orchestrator",
                f"only {len(found)} of 4 LinkedIn rows found in the {tab!r} tab "
                f"({', '.join(sorted(found)) or 'none'}) — the sheet block is the agent's job")
    if not any((v or 0) > 0 for v in found.values()):
        return ("blocked_orchestrator",
                "all 4 LinkedIn rows present but none has P > 0 today: "
                + ", ".join(f"{k} -> {v}" for k, v in found.items()))
    return "ok", ", ".join(f"{k} -> {v}" for k, v in found.items())


def check_linkedin_go(ctx: _Ctx) -> tuple[str, str]:
    """LinkedIn item 2: only Luka can record the LinkedIn go; this only
    ever reads for it. Two gos are expected on a go day — the pilot and the
    day's quota (decisions.md 2026-09-16 18:16, "Go") — so every matching
    line is returned, not just the first."""
    path = os.path.join(_repo_root(), "context", "process", "loop-ledger.md")
    try:
        with open(path) as f:
            lines = f.readlines()
    except OSError as e:
        return "unverified", f"could not read {path}: {e}"
    matches = [line.strip() for line in lines
               if "linkedin go" in line.lower() and "recorded" in line.lower() and ctx.today in line]
    if matches:
        return "ok", "; ".join(matches)
    return ("blocked_luka",
            f"no loop-ledger.md line dated {ctx.today} recording the LinkedIn go — canonical row: "
            f"| {ctx.today} | linkedin go recorded | <scope>, <N> connection requests, "
            f"Unipile engine | Luka |")


CHECKS: tuple[tuple[str, str, Callable[[_Ctx], tuple[str, str]]], ...] = (
    ("email", "SENDING_PROVIDER=smartlead in .env and the Lambda", check_sending_provider),
    ("both", "Attio schema: 0 missing", check_attio_schema),
    ("email", "Routing: every Live email tab row is one correctly named, configured campaign",
     check_routing),
    ("email", "Fleet: mailboxes pool-ready with BCC", check_fleet),
    ("email", "Webhook subscription live with real deliveries", check_webhook),
    ("both", "sweep_completed scheduled", check_sweep_scheduled),
    ("email", "Instantly export archived", check_instantly_export),
    ("email", "SLACK_WEBHOOK_URL set (.env and the Lambda)", check_slack),
    ("email", "Cutover go recorded in loop-ledger.md", check_cutover_go),
    ("email", f"Mailbox warmup age (>= {MIN_WARMUP_DAYS} days)", check_mailbox_warmup),
    ("linkedin", "Planner LinkedIn block present with today's P", check_linkedin_plan_block),
    ("linkedin", "LinkedIn go recorded in loop-ledger.md", check_linkedin_go),
)


# ─────────────────────────────────────────────────────────────────── run

def run(*, label: str | None, min_mailboxes: int = DEFAULT_MIN_MAILBOXES,
        webhook_id: str = DEFAULT_WEBHOOK_ID, region: str | None = None,
        channel: str = "all",
        checks: tuple[tuple[str, str, Callable[[_Ctx], tuple[str, str]]], ...] | None = None,
        directory: str | None = None) -> dict:
    """One checklist pass. Every item is evaluated live; nothing here writes
    to Attio, Smartlead, the sheet or `.env`. `channel` filters
    `items` to rows tagged `'both'` or the requested channel — `'all'`
    (the default) runs every row. Returns the persisted report dict (with
    `run_path`, `go` and `go_by_channel` attached)."""
    started = report_mod.now_iso()
    region = region or os.environ.get("AWS_REGION", AWS_REGION_DEFAULT)
    today = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    ctx = _Ctx(min_mailboxes=min_mailboxes, webhook_id=webhook_id, region=region, today=today)
    all_items = checks if checks is not None else CHECKS
    items = all_items if channel == "all" else tuple(
        row for row in all_items if row[0] in ("both", channel)
    )

    led = Ledger("cutover", vocabulary=CUTOVER_REASONS, flag_vocabulary=CUTOVER_FLAGS)
    stage = led.stage("checklist")
    rows: list[dict] = []

    for row_channel, item, fn in items:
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
        rows.append({"item": item, "channel": row_channel, "status": status, "detail": detail})

    go = all(r["status"] == "ok" for r in rows)

    def _go_for(ch: str) -> bool | None:
        # Computed over the rows that actually ran this pass, never a fact
        # about the full CHECKS tuple — a channel this run never touched
        # (e.g. `--channel linkedin` and the caller asks about 'email' with
        # no 'both' rows in play either) has nothing to be green or red
        # about, so it reports None rather than a misleading True.
        subset = [r for r in rows if r["channel"] in ("both", ch)]
        return all(r["status"] == "ok" for r in subset) if subset else None

    go_by_channel = {"email": _go_for("email"), "linkedin": _go_for("linkedin")}

    ended = report_mod.now_iso()
    run_label = "cutover" if not label else f"cutover-{label}"
    path, rep = report_mod.write_report(
        tool=TOOL, label=run_label, ledger=led, started=started, ended=ended,
        applied=False, extra={"checklist": rows}, directory=directory,
    )
    rep["go"] = go
    rep["go_by_channel"] = go_by_channel
    if path:
        with open(path, "w") as f:
            f.write(json.dumps(rep, indent=1))
            f.write("\n")
    rep["run_path"] = path
    return rep


def _print_table(rows: list[dict]) -> None:
    item_width = max((len(r["item"]) for r in rows), default=4)
    channel_width = max((len(r.get("channel", "")) for r in rows), default=len("channel"))
    for r in rows:
        print(f"{r.get('channel', ''):<{channel_width}}  {r['item']:<{item_width}}  "
              f"{r['status']:<18}  {r['detail']}")
    counts = Counter(r["status"] for r in rows)
    print("\ntotals: " + ", ".join(f"{k}={v}" for k, v in sorted(counts.items())))


# ─────────────────────────────────────────────────────────────── selftest

def _selftest_ctx(today: str = "2026-09-16") -> _Ctx:
    return _Ctx(min_mailboxes=1, webhook_id="x", region="us-east-1", today=today)


def selftest() -> int:
    """Fixtures only, no network, no live vendor call: fake items exercise
    `run()`'s own plumbing (the ledger, the flag/stop split, `go`,
    `go_by_channel`, `--channel` filtering, balance); `check_linkedin_go`
    runs against a temp `loop-ledger.md`."""
    failures: list[str] = []

    def _check(label: str, condition: bool) -> None:
        print(f"  {'PASS' if condition else 'FAIL'}  {label}")
        if not condition:
            failures.append(label)

    def _make_ok(i: int):
        def _fn(ctx: _Ctx) -> tuple[str, str]:
            return "ok", f"fake ok {i}"
        return _fn

    print("CHECKS: the LinkedIn rows are the two vendor-neutral items")
    _check("CHECKS carries exactly check_linkedin_plan_block and check_linkedin_go "
           "as its linkedin rows",
           [fn for ch, _item, fn in CHECKS if ch == "linkedin"]
           == [check_linkedin_plan_block, check_linkedin_go])

    with tempfile.TemporaryDirectory() as d:
        print("all-ok checklist, one row per channel")
        ok_checks = (
            ("email", "fake email item", _make_ok(0)),
            ("linkedin", "fake linkedin item", _make_ok(1)),
            ("both", "fake both item", _make_ok(2)),
        )
        rep = run(label="selftest-ok", checks=ok_checks, directory=d)
        _check("all-ok run balances", rep["balanced"])
        _check("all-ok run: go is True", rep["go"] is True)
        _check("every row dict carries 'channel'",
               all("channel" in r for r in rep["report"]["checklist"]))
        _check("go_by_channel email True (email + both both ok)",
               rep["go_by_channel"]["email"] is True)
        _check("go_by_channel linkedin True (linkedin + both both ok)",
               rep["go_by_channel"]["linkedin"] is True)

        print("one blocked_jay on the email row")

        def _blocked(ctx: _Ctx) -> tuple[str, str]:
            return "blocked_jay", "fake: waiting on Jay"

        mixed_checks = ok_checks + (("email", "fake blocked item", _blocked),)
        rep2 = run(label="selftest-blocked", checks=mixed_checks, directory=d)
        _check("blocked run balances", rep2["balanced"])
        _check("blocked run: go is False", rep2["go"] is False)
        _check("go_by_channel email False (the blocked row is tagged email)",
               rep2["go_by_channel"]["email"] is False)
        _check("go_by_channel linkedin stays True (an email-only failure never touches it)",
               rep2["go_by_channel"]["linkedin"] is True)
        stopped = rep2["stages"][0]["stopped"]
        _check("blocked item stops cutover:blocked_jay",
               any(s["id"] == "fake blocked item" and s["reason"] == "cutover:blocked_jay"
                   for s in stopped))

        print("a failing subprocess (unverified, still passes the ledger)")

        def _bad_subprocess(ctx: _Ctx) -> tuple[str, str]:
            ok, _out, err = _run_subprocess(["/no/such/binary-xyz-cutover-selftest"])
            if not ok:
                return "unverified", f"subprocess failed: {err}"
            return "ok", "unexpected success"

        unverified_checks = ok_checks + (("linkedin", "fake unverified item", _bad_subprocess),)
        rep3 = run(label="selftest-unverified", checks=unverified_checks, directory=d)
        _check("unverified run balances", rep3["balanced"])
        _check("unverified run: go is False (an unverified row is not ok)", rep3["go"] is False)
        _check("go_by_channel linkedin False (the unverified row is tagged linkedin)",
               rep3["go_by_channel"]["linkedin"] is False)
        flags = rep3["stages"][0]["flags"]
        _check("unverified item flags cutover:unverified with the subprocess error",
               any(f["id"] == "fake unverified item" and f["reason"] == "cutover:unverified"
                   and "subprocess failed" in f["detail"] for f in flags))

        print("--channel linkedin runs only linkedin + both rows")
        rep4 = run(label="selftest-channel-linkedin", checks=mixed_checks,
                   channel="linkedin", directory=d)
        items_ran = {r["item"] for r in rep4["report"]["checklist"]}
        _check("linkedin filter drops the email-only rows",
               items_ran == {"fake linkedin item", "fake both item"})
        _check("linkedin filter run balances", rep4["balanced"])
        _check("linkedin filter: go reflects only the filtered rows (both ok here)",
               rep4["go"] is True)

        print("a channel with no rows in this run reports None, never True")
        linkedin_only = (("linkedin", "fake linkedin-only item", _make_ok(9)),)
        rep5 = run(label="selftest-no-matching-rows", checks=linkedin_only,
                   channel="email", directory=d)
        _check("no matching rows for the requested channel -> empty checklist",
               rep5["report"]["checklist"] == [])
        _check("go_by_channel email is None with no rows",
               rep5["go_by_channel"]["email"] is None)
        _check("go_by_channel linkedin is also None (nothing ran)",
               rep5["go_by_channel"]["linkedin"] is None)

        print("check_linkedin_go: with and without a dated 'linkedin go recorded' line")
        this_module = sys.modules[__name__]
        proc_dir = os.path.join(d, "context", "process")
        os.makedirs(proc_dir, exist_ok=True)
        ledger_path = os.path.join(proc_dir, "loop-ledger.md")
        with open(ledger_path, "w") as f:
            f.write("| 2026-09-01 | old | nothing to do with linkedin | Luka |\n")
        with mock.patch.object(this_module, "_repo_root", lambda: d):
            ctx = _selftest_ctx()
            status, detail = check_linkedin_go(ctx)
            _check("no dated line -> blocked_luka", status == "blocked_luka")
            _check("blocked_luka detail carries the canonical row format",
                   "linkedin go recorded" in detail and "| Luka |" in detail)
            _check("the canonical row names the Unipile engine",
                   "connection requests, Unipile engine | Luka |" in detail)

            with open(ledger_path, "a") as f:
                f.write("| 2026-09-16 08:00 | go | LinkedIn go recorded: pilot, 10 connection "
                        "requests | Luka |\n")
                f.write("| 2026-09-16 09:00 | go | LinkedIn go recorded: the day's quota | Luka |\n")
            status, detail = check_linkedin_go(ctx)
            _check("two dated lines (pilot + day's quota) -> ok", status == "ok")
            _check("both matching lines land in the detail", detail.count("2026-09-16") == 2)

        print("judge_routing: Live email rows are the go condition, Planning is reported apart")

        def _v(rp, rt, cp, ct, reasons=None, rreasons=None):
            return {"routing": {"passed": rp, "total": rt, "reasons": rreasons or {}},
                    "configured": {"passed": cp, "total": ct, "reasons": reasons or {}}}

        def _body(live, planning, archived=45):
            return {"by_status": {"Live": live, "Planning": planning},
                    "status_counts": {"Live": live["routing"]["total"],
                                      "Planning": planning["routing"]["total"],
                                      "Archived": archived}}

        today = _body(_v(0, 0, 0, 0), _v(0, 10, 0, 10, {"check:missing_id": 10},
                                         {"check:missing_id": 10}))
        status, detail = judge_routing(today)
        _check("zero Live email rows -> blocked_luka (the 2026-09-30 tab)", status == "blocked_luka")
        _check("...with a clear detail naming the Live requirement",
               "0 Live email rows" in detail and "Status set to Live" in detail)
        _check("...and Planning plus Archived still reported",
               "Planning: routing 0/10" in detail and "Archived: 45 skipped" in detail)
        planning_broken = _body(_v(2, 2, 2, 2), _v(0, 10, 0, 10, {"check:missing_id": 10},
                                                   {"check:missing_id": 10}))
        _check("Live all green -> ok even while every Planning row fails (Planning never "
               "decides the go)", judge_routing(planning_broken)[0] == "ok")
        _check("Live short only on not_configured -> blocked_jay",
               judge_routing(_body(_v(3, 3, 0, 3, {"check:not_configured": 3}),
                                   _v(0, 0, 0, 0)))[0] == "blocked_jay")
        _check("a Live row failing routing -> failing",
               judge_routing(_body(_v(2, 3, 2, 3, {"check:name_mismatch": 1},
                                      {"check:name_mismatch": 1}), _v(0, 0, 0, 0)))[0]
               == "failing")
        _check("a Live configured shortfall that isn't not_configured -> failing",
               judge_routing(_body(_v(3, 3, 2, 3, {"check:vars_missing": 1}),
                                   _v(0, 0, 0, 0)))[0] == "failing")
        _check("a pre-Status report (no by_status) -> unverified, never a guess",
               judge_routing({"routing": {"passed": 35, "total": 35, "reasons": {}}})[0]
               == "unverified")

        print("check_routing reads the reconcile report it just wrote")
        from . import campaign_reconcile as _cr
        fake_report_path = os.path.join(d, "fake-reconcile.json")
        with open(fake_report_path, "w") as f:
            json.dump({"report": today}, f)

        def _fake_main(argv):
            print(f"wrote {fake_report_path}", file=sys.stderr)
            return 1

        with mock.patch.object(_cr, "main", _fake_main):
            status, detail = check_routing(_selftest_ctx())
        _check("check_routing -> blocked_luka on the zero-Live report",
               status == "blocked_luka" and "Planning: routing 0/10" in detail)
        _check("the routing row's label no longer promises a fixed 35",
               any(fn is check_routing and "Live" in item and "35" not in item
                   for _ch, item, fn in CHECKS))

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
    parser.add_argument("--channel", choices=("email", "linkedin", "all"), default="all",
                        help="only rows tagged this channel or 'both' (default: all)")
    parser.add_argument("--strict", action="store_true",
                        help="exit 1 when go (of the rows that ran) is False")
    parser.add_argument("--selftest", action="store_true", help="fixtures only, no network")
    args = parser.parse_args(argv)

    if args.selftest:
        return selftest()

    rep = run(label=args.label, min_mailboxes=args.min_mailboxes, webhook_id=args.webhook_id,
              channel=args.channel)
    _print_table(rep["report"]["checklist"])
    print(f"\ngo: {rep['go']}")
    print(f"go_by_channel: {rep['go_by_channel']}")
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
