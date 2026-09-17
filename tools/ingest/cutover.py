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
`context/process/decisions.md` (2026-09-15/16); five LinkedIn rows
(`context/process/11-linkedin-heyreach.md` §4, decisions.md 2026-09-16
18:16) sit alongside them:

    LinkedIn seats connected (>= 2)
    LinkedIn routing: 8/8 tab rows are one HeyReach campaign with an id in column M
    HeyReach webhooks registered (incl. both auto-tag events)
    Planner LinkedIn block present with today's P
    LinkedIn go recorded in loop-ledger.md

Every item is evaluated LIVE — no cached answer, no assumption — and every
row that isn't `ok` carries a closed reason naming who owns the fix (the
four owner codes are the same for every row, whichever channel it belongs
to):

    cutover:blocked_jay          needs mailboxes/credentials from Jay's platform
    cutover:blocked_luka         needs Luka: a go, a URL, connecting his own LinkedIn seat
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
`tools/ingest/CLAUDE.md`'s "THE FLIP (WP15)" section.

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
EXPECTED_CAMPAIGN_COUNT = 35
REQUIRED_WEBHOOK_EVENTS = frozenset({
    "EMAIL_REPLY", "EMAIL_BOUNCE", "LEAD_UNSUBSCRIBED", "LEAD_CATEGORY_UPDATED",
})

# LinkedIn/HeyReach (11-linkedin-heyreach.md §2, §4)
EXPECTED_LINKEDIN_CAMPAIGN_COUNT = 8
# `LEAD_AUTO_TAGGED_POSITIVE`/`_NEGATIVE` were the August research doc's
# guess — live-probed CreateWebhook on 2026-09-16 found the API rejects both
# (400, enum-conversion error) and registered the real ones instead:
# `LEAD_AUTO_TAGGED_INTERESTED` / `_NOT_INTERESTED` (webhook ids 79925/79923,
# tools/ingest/runs/2026-09-16-heyreach-prep.json; decisions.md 2026-09-16
# 18:26(b)). No webhook with either guessed eventType can ever exist in the
# workspace, so the old strings here made this check permanently
# unsatisfiable.
REQUIRED_HEYREACH_WEBHOOK_EVENTS = frozenset({
    "CONNECTION_REQUEST_SENT", "CONNECTION_REQUEST_ACCEPTED", "MESSAGE_SENT",
    "EVERY_MESSAGE_REPLY_RECEIVED", "CAMPAIGN_COMPLETED", "LEAD_TAG_UPDATED",
    "LEAD_AUTO_TAGGED_INTERESTED", "LEAD_AUTO_TAGGED_NOT_INTERESTED",
})
# The legacy Solar campaign every one of the 10 webhooks is scoped to today
# (decisions.md 2026-09-16 18:29's "webhook scope" probe). The apply rule:
# once the 8 LinkedIn campaigns exist, every webhook's `campaignIds` is
# updated to `[LEGACY_HEYREACH_CAMPAIGN_ID] + the 8 new ids` — a webhook is
# NEVER meant to go account-wide (empty `campaignIds`); that state is only
# stored today because delivery semantics for an empty scope are unproven.
LEGACY_HEYREACH_CAMPAIGN_ID = 502268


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
        self._linkedin_campaign_reconcile: tuple[dict | None, str] | None = None

    def lambda_env(self) -> tuple[dict | None, str]:
        if self._lambda_env is None:
            self._lambda_env = _lambda_environment(self.region)
        return self._lambda_env

    def fleet(self) -> tuple[dict | None, dict | None, str]:
        if self._fleet is None:
            self._fleet = _fetch_fleet(self.region)
        return self._fleet

    def linkedin_campaign_reconcile(self) -> tuple[dict | None, str]:
        if self._linkedin_campaign_reconcile is None:
            self._linkedin_campaign_reconcile = _run_linkedin_campaign_reconcile()
        return self._linkedin_campaign_reconcile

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


# ─────────────────────────────────────────────────────────── LinkedIn items

def check_linkedin_seats(ctx: _Ctx) -> tuple[str, str]:
    """LinkedIn item 1: at least two HeyReach seats connected (Luka's and
    Mahan's — decisions.md 2026-09-16 18:16). Only Luka and Mahan can
    connect their own LinkedIn accounts inside HeyReach, so anything short
    of `ready` is `blocked_luka`, never the orchestrator's to fix."""
    from . import fleet

    try:
        provider = fleet.heyreach_provider(dry_run=True)
    except fleet.SeatProviderUnavailable as e:
        return "unverified", str(e)

    rows, summary = fleet.seat_rows(provider)

    if summary.get("error"):
        return "unverified", f"could not read the HeyReach seat list: {summary['error']}"

    if summary.get("ready"):
        # `fleet.seat_rows` emits `sends_today`, never `sent_today` — the
        # old key here always read None, so the 'ok' detail line never
        # actually named a real send count.
        seat_lines = "; ".join(
            f"{row.get('email')}  {row.get('sends_today')}/{row.get('daily_limit')}" for row in rows
        )
        detail = f"{summary['connected']} of {summary['required']} LinkedIn seats connected"
        if seat_lines:
            detail += " — " + seat_lines
        return "ok", detail

    detail = (f"{summary.get('connected', 0)} of {summary.get('required', '?')} LinkedIn seats "
              f"connected — only Luka and Mahan can connect their own LinkedIn accounts in HeyReach")
    if summary.get("total") == 0:
        detail += (". li_account/GetAll read 0 on 2026-09-16 while seat 210622 was still "
                   "attributed on the campaign and in the inbox with authIsValid: true, so a "
                   "zero here is cross-checked by hand in the HeyReach UI before it is believed.")
    return "blocked_luka", detail


def _run_linkedin_campaign_reconcile() -> tuple[dict | None, str]:
    """Runs `campaign_reconcile --provider heyreach --routing-only` exactly
    once and returns `(report, error)` — `report is None` on any failure,
    with `error` naming it. Pulled out of `check_linkedin_routing` so
    `check_heyreach_webhooks` can read the SAME live campaign ids off the
    SAME run (via `_Ctx.linkedin_campaign_reconcile`'s memoization) rather
    than each independently deriving them and risking the two checks
    disagreeing."""
    from . import campaign_reconcile

    argv = ["--provider", "heyreach", "--routing-only", "--label", "cutover-linkedin-routing"]
    out, err = io.StringIO(), io.StringIO()
    exc: BaseException | None = None
    try:
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            campaign_reconcile.main(argv)
    except (Exception, SystemExit) as e:
        # `campaign_reconcile`'s own argparse calls `sys.exit(2)` on an
        # unrecognised `--provider` choice — exactly what happens today,
        # since heyreach support there is a sibling package's job, not yet
        # landed. `SystemExit` is not an `Exception`, so it must be caught
        # explicitly or it kills this whole process instead of falling
        # through to the subprocess retry below.
        exc = e
    combined = out.getvalue() + err.getvalue()

    if exc is not None:
        ok, sub_out, sub_err = _run_subprocess(
            [sys.executable, "-m", "tools.ingest.campaign_reconcile", *argv], timeout=180)
        combined = sub_out + sub_err
        if not ok:
            return (None,
                    f"campaign_reconcile has no heyreach support yet, or failed ({exc}); "
                    f"subprocess: {sub_err.strip()[:300]}")

    match = re.search(r"wrote (\S+\.json)", combined)
    if not match:
        return None, "campaign_reconcile ran but printed no report path to parse"
    try:
        with open(match.group(1)) as f:
            cr_report = json.load(f)
    except (OSError, json.JSONDecodeError) as e:
        return None, f"could not read {match.group(1)}: {e}"
    return cr_report, ""


def _linkedin_campaign_ids(cr_report: dict) -> set[int]:
    """The live ids of the 8 `li/...` campaigns, read off the plan a
    routing-only `campaign_reconcile` run already resolved (`resolved_id`
    when the row IS one, or `tab_id` for whatever the column-M id already
    reads) — the tab is the routing authority (decisions.md 2026-09-15), so
    this reuses its own resolution rather than re-deriving ids a second
    way. Empty before the 8 campaigns exist, which is expected, not an
    error: nothing here NEEDS an id yet."""
    ids: set[int] = set()
    for row in (cr_report.get("report", {}) or {}).get("plan", []):
        cid = row.get("resolved_id") or row.get("tab_id")
        if cid:
            try:
                ids.add(int(cid))
            except (TypeError, ValueError):
                pass
    return ids


def check_linkedin_routing(ctx: _Ctx) -> tuple[str, str]:
    """LinkedIn item 2: `campaign_reconcile --provider heyreach --routing-only`
    — exact same mechanics as `check_routing`, over the 8 `li/...` campaigns
    instead of the 35 email ones. ROUTING is the ok/not-ok bar; CONFIGURED
    is recorded in the detail only — the 8 campaigns are created Draft and
    activated only on Luka's go, so a Draft campaign here is the expected
    state, never a defect on its own."""
    cr_report, err = ctx.linkedin_campaign_reconcile()
    if cr_report is None:
        return "unverified", err
    try:
        routing = cr_report["report"]["routing"]
        configured = cr_report["report"]["configured"]
    except KeyError as e:
        return "unverified", f"malformed campaign_reconcile report: missing {e}"

    detail = (f"routing {routing['passed']}/{routing['total']}; "
              f"configured {configured['passed']}/{configured['total']}")
    if configured.get("reasons"):
        detail += " (" + ", ".join(f"{k} x{v}" for k, v in sorted(configured["reasons"].items())) + ")"

    if routing["total"] != EXPECTED_LINKEDIN_CAMPAIGN_COUNT or routing["passed"] != routing["total"]:
        return "failing", detail
    return "ok", detail


def check_heyreach_webhooks(ctx: _Ctx) -> tuple[str, str]:
    """LinkedIn item 3: every required HeyReach webhook event is registered,
    scoped to every LinkedIn campaign id (never account-wide — decisions.md
    2026-09-16 18:29's webhook-scope probe found `campaignIds: []`'s
    delivery semantics unproven and ruled it out; the apply rule is every
    webhook's `campaignIds` becomes `[LEGACY_HEYREACH_CAMPAIGN_ID] + the 8
    new li ids`), pointed at this repo's own Vercel ingress. Any gap is the
    orchestrator's own job to close (11-linkedin-heyreach.md §3 assigns
    webhook registration to the agent, never to Luka or Jay).

    The 8 new ids come from `check_linkedin_routing`'s own campaign_reconcile
    run (`ctx.linkedin_campaign_reconcile`, memoized so both checks read the
    SAME live resolution) — before those 8 campaigns exist, `_linkedin_
    campaign_ids` is legitimately empty, so this only demands the legacy id
    for now and grows the requirement exactly as the campaigns get created,
    never inventing ids ahead of what routing has actually resolved."""
    from . import fleet

    try:
        provider = fleet.heyreach_provider(dry_run=True)
    except fleet.SeatProviderUnavailable as e:
        return "unverified", str(e)
    if not hasattr(provider, "_request"):
        return "unverified", "the HeyReach client has no _request method"
    try:
        resp = provider._request("POST", "/webhooks/GetAllWebhooks", {"offset": 0, "limit": 100})
    except Exception as e:
        return "unverified", f"could not read HeyReach webhooks: {e}"

    rows = resp.get("items") if isinstance(resp, dict) else resp
    rows = [r for r in (rows or []) if isinstance(r, dict)]

    by_event: dict[str, list[dict]] = {}
    for row in rows:
        by_event.setdefault(row.get("eventType"), []).append(row)

    cr_report, cr_err = ctx.linkedin_campaign_reconcile()
    li_ids = _linkedin_campaign_ids(cr_report) if cr_report is not None else set()
    expected_ids = {LEGACY_HEYREACH_CAMPAIGN_ID} | li_ids

    problems: list[str] = []
    missing = sorted(e for e in REQUIRED_HEYREACH_WEBHOOK_EVENTS if e not in by_event)
    if missing:
        problems.append(f"missing required event(s): {', '.join(missing)}")

    unscoped: list[str] = []
    for event in sorted(REQUIRED_HEYREACH_WEBHOOK_EVENTS):
        for row in by_event.get(event, []):
            url = row.get("webhookUrl") or ""
            parsed = urllib.parse.urlparse(url)
            host = parsed.hostname or ""
            source = urllib.parse.parse_qs(parsed.query).get("source", [""])[0]
            if host != "gtm-ingest.vercel.app" or source != "heyreach":
                problems.append(
                    f"{event} url is {_redact_k(url)!r}, want host gtm-ingest.vercel.app "
                    f"with source=heyreach")
            campaign_ids = set(row.get("campaignIds") or [])
            missing_ids = sorted(expected_ids - campaign_ids)
            if missing_ids:
                unscoped.append(f"{event} scope {sorted(campaign_ids)} is missing {missing_ids}")
    if unscoped:
        problems.append("webhook scope missing required campaign id(s): " + "; ".join(unscoped))

    if problems:
        detail = "; ".join(problems)
    else:
        detail = (f"all {len(REQUIRED_HEYREACH_WEBHOOK_EVENTS)} required events registered, "
                  f"scoped to {sorted(expected_ids)}, on gtm-ingest.vercel.app")
        if not li_ids:
            detail += (f" (only the legacy campaign — {cr_err or 'the 8 li campaigns do not '
                       'resolve yet'}, so nothing further is required of scope YET)")

    if "MESSAGE_REPLY_RECEIVED" in by_event:
        detail += ("; MESSAGE_REPLY_RECEIVED is still registered — it is the first-reply-only "
                   "duplicate events.HEYREACH_IGNORED discards, and it should be removed in the "
                   "HeyReach UI")

    if problems:
        return "blocked_orchestrator", detail
    return "ok", detail


def check_linkedin_plan_block(ctx: _Ctx) -> tuple[str, str]:
    """LinkedIn item 4: the planner's LinkedIn demand block (the four rows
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
    """LinkedIn item 5: only Luka can record the LinkedIn go; this only
    ever reads for it. Two gos are expected today — the 10-request pilot
    and the day's quota (decisions.md 2026-09-16 18:16, "Go") — so every
    matching line is returned, not just the first."""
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
            f"| {ctx.today} | linkedin go recorded | pilot, 10 connection requests, HeyReach | Luka |")


CHECKS: tuple[tuple[str, str, Callable[[_Ctx], tuple[str, str]]], ...] = (
    ("email", "SENDING_PROVIDER=smartlead in .env and the Lambda", check_sending_provider),
    ("both", "Attio schema: 0 missing", check_attio_schema),
    ("email", f"Routing: {EXPECTED_CAMPAIGN_COUNT}/{EXPECTED_CAMPAIGN_COUNT} tab rows are one "
     f"correctly named campaign", check_routing),
    ("email", "Fleet: mailboxes pool-ready with BCC", check_fleet),
    ("email", "Webhook subscription live with real deliveries", check_webhook),
    ("both", "sweep_completed scheduled", check_sweep_scheduled),
    ("email", "Instantly export archived", check_instantly_export),
    ("email", "SLACK_WEBHOOK_URL set (.env and the Lambda)", check_slack),
    ("email", "Cutover go recorded in loop-ledger.md", check_cutover_go),
    ("email", f"Mailbox warmup age (>= {MIN_WARMUP_DAYS} days)", check_mailbox_warmup),
    ("linkedin", "LinkedIn seats connected (>= 2)", check_linkedin_seats),
    ("linkedin", "LinkedIn routing: 8/8 tab rows are one HeyReach campaign with an id in column M",
     check_linkedin_routing),
    ("linkedin", "HeyReach webhooks registered (incl. both auto-tag events)", check_heyreach_webhooks),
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
    to Attio, Smartlead, HeyReach, the sheet or `.env`. `channel` filters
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


def _patched_fleet(**overrides):
    """Stacks `unittest.mock.patch.object(fleet, name, value, create=True)`
    for each override and returns the `contextlib.ExitStack` — `create=True`
    because `heyreach_provider` / `seat_rows` / `SeatProviderUnavailable`
    may not exist on `fleet` yet (a sibling unit's file, never edited here);
    the patch still restores cleanly (removing the attribute again) whether
    or not it existed before."""
    from . import fleet as fleet_mod
    stack = contextlib.ExitStack()
    for name, value in overrides.items():
        stack.enter_context(mock.patch.object(fleet_mod, name, value, create=True))
    return stack


def selftest() -> int:
    """Fixtures only, no network, no live vendor call: fake items exercise
    `run()`'s own plumbing (the ledger, the flag/stop split, `go`,
    `go_by_channel`, `--channel` filtering, balance); `check_linkedin_seats`
    and `check_heyreach_webhooks` run against monkeypatched `fleet` stubs;
    `check_linkedin_go` runs against a temp `loop-ledger.md`."""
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

        print("check_linkedin_seats: ready / not ready (incl. total=0 warning) / error / no provider")

        class _NoOpProvider:
            pass

        with _patched_fleet(
            heyreach_provider=lambda dry_run=True: _NoOpProvider(),
            # `sends_today` — the real key `fleet.seat_rows` emits
            # (fleet.py). A stub using the WRONG key (`sent_today`, the old
            # bug) would make this assertion pass for the wrong reason: the
            # detail would always read 'None/40' and the test would never
            # notice, exactly the failure mode that let the bug ship.
            seat_rows=lambda provider: (
                [{"email": "luka@nairon.ai", "sends_today": 5, "daily_limit": 40},
                 {"email": "mahan@nairon.ai", "sends_today": 2, "daily_limit": 40}],
                {"connected": 2, "required": 2, "ready": True, "total": 2, "error": None},
            ),
        ):
            status, detail = check_linkedin_seats(_selftest_ctx())
            _check("ready seats -> ok", status == "ok")
            _check("ready detail names both seats' real send count, not None",
                   "luka@nairon.ai" in detail and "5/40" in detail and "None" not in detail)

        with _patched_fleet(
            heyreach_provider=lambda dry_run=True: _NoOpProvider(),
            seat_rows=lambda provider: (
                [{"email": "luka@nairon.ai", "sends_today": 0, "daily_limit": 40}],
                {"connected": 1, "required": 2, "ready": False, "total": 1, "error": None},
            ),
        ):
            status, detail = check_linkedin_seats(_selftest_ctx())
            _check("not-ready seats -> blocked_luka", status == "blocked_luka")

        with _patched_fleet(
            heyreach_provider=lambda dry_run=True: _NoOpProvider(),
            seat_rows=lambda provider: (
                [], {"connected": 0, "required": 2, "ready": False, "total": 0, "error": None},
            ),
        ):
            status, detail = check_linkedin_seats(_selftest_ctx())
            _check("zero total -> blocked_luka", status == "blocked_luka")
            _check("zero total carries the research §3 cross-check warning",
                   "authIsValid" in detail and "210622" in detail)

        with _patched_fleet(
            heyreach_provider=lambda dry_run=True: _NoOpProvider(),
            seat_rows=lambda provider: (
                [], {"connected": 0, "required": 2, "ready": False, "total": 0,
                     "error": "HeyReach 500"},
            ),
        ):
            status, detail = check_linkedin_seats(_selftest_ctx())
            _check("seat_rows error -> unverified", status == "unverified" and "HeyReach 500" in detail)

        class _Unavailable(Exception):
            pass

        with _patched_fleet(SeatProviderUnavailable=_Unavailable,
                            heyreach_provider=mock.Mock(side_effect=_Unavailable("no HEYREACH_API_KEY"))):
            status, detail = check_linkedin_seats(_selftest_ctx())
            _check("SeatProviderUnavailable -> unverified", status == "unverified")

        print("check_heyreach_webhooks: the REAL 2026-09-16 post-prep snapshot, "
              "before/after the 8 li campaigns exist")

        def _webhook_row(event: str, webhook_id: int, campaign_ids=(502268,)) -> dict:
            return {
                "id": webhook_id, "eventType": event,
                "webhookUrl": "https://gtm-ingest.vercel.app/api/webhook?source=heyreach&k=SECRET",
                "campaignIds": list(campaign_ids),
            }

        class _FakeHeyReachClient:
            def __init__(self, rows: list[dict]) -> None:
                self._rows = rows

            def _request(self, method, path, body=None):
                return {"totalCount": len(self._rows), "items": self._rows}

        # The real 10 webhooks left standing after the 2026-09-16 prep run
        # (tools/ingest/runs/2026-09-16-heyreach-prep.json's
        # `webhooks_audit_existing` + `webhooks_register_autotag` +
        # `webhooks_remove_duplicate` stages) — built from those recorded
        # ids/eventTypes directly, NOT derived from
        # `REQUIRED_HEYREACH_WEBHOOK_EVENTS` itself, so this fixture can
        # actually disagree with the constant the way live HeyReach did.
        # Every one is still scoped to just the legacy campaign; the 8 new
        # li campaigns don't exist yet.
        real_2026_09_16 = [
            _webhook_row("CONNECTION_REQUEST_SENT", 68153),
            _webhook_row("CONNECTION_REQUEST_ACCEPTED", 68154),
            _webhook_row("MESSAGE_SENT", 68155),
            _webhook_row("EVERY_MESSAGE_REPLY_RECEIVED", 68156),
            _webhook_row("INMAIL_SENT", 68158),
            _webhook_row("INMAIL_REPLY_RECEIVED", 68159),
            _webhook_row("CAMPAIGN_COMPLETED", 68160),
            _webhook_row("LEAD_TAG_UPDATED", 68161),
            _webhook_row("LEAD_AUTO_TAGGED_INTERESTED", 79925),
            _webhook_row("LEAD_AUTO_TAGGED_NOT_INTERESTED", 79923),
        ]

        def _cr_report(resolved_ids: list[int] | None) -> dict:
            """A minimal routing-only campaign_reconcile report: 8 li rows,
            `resolved_id` set once the campaign exists, `None` (still
            `action: create`) before it does."""
            ids = resolved_ids or [None] * 8
            return {"report": {"plan": [
                {"row": i + 2, "name": f"li/campaign-{i}", "action": "unchanged" if rid else "create",
                 "resolved_id": rid, "tab_id": rid}
                for i, rid in enumerate(ids)
            ]}}

        li_not_created = _cr_report(None)
        li_created = _cr_report([900001, 900002, 900003, 900004, 900005, 900006, 900007, 900008])

        with _patched_fleet(heyreach_provider=lambda dry_run=True: _FakeHeyReachClient(real_2026_09_16)):
            ctx = _selftest_ctx()
            ctx._linkedin_campaign_reconcile = (li_not_created, "")
            status, detail = check_heyreach_webhooks(ctx)
            _check("real snapshot, li campaigns not created yet, both real enum names "
                   "present -> ok (the bug: the OLD guessed enum names made this "
                   "permanently unsatisfiable)", status == "ok")
            _check("no missing-event complaint (both real auto-tag events are registered)",
                   "missing required event" not in detail)

        with _patched_fleet(heyreach_provider=lambda dry_run=True: _FakeHeyReachClient(real_2026_09_16)):
            ctx = _selftest_ctx()
            ctx._linkedin_campaign_reconcile = (li_created, "")
            status, detail = check_heyreach_webhooks(ctx)
            _check("li campaigns now created but webhook scope still only [502268] "
                   "-> blocked_orchestrator (scope was never extended)",
                   status == "blocked_orchestrator")
            _check("all 8 new li ids are named as missing from scope",
                   all(str(cid) in detail for cid in range(900001, 900009)))

        extended = [_webhook_row(r["eventType"], r["id"],
                                 campaign_ids=[502268, *range(900001, 900009)])
                   for r in real_2026_09_16]
        with _patched_fleet(heyreach_provider=lambda dry_run=True: _FakeHeyReachClient(extended)):
            ctx = _selftest_ctx()
            ctx._linkedin_campaign_reconcile = (li_created, "")
            status, detail = check_heyreach_webhooks(ctx)
            _check("scope extended to legacy + all 8 new ids -> ok", status == "ok")

        account_wide = [_webhook_row(r["eventType"], r["id"], campaign_ids=())
                        for r in real_2026_09_16]
        with _patched_fleet(heyreach_provider=lambda dry_run=True: _FakeHeyReachClient(account_wide)):
            ctx = _selftest_ctx()
            ctx._linkedin_campaign_reconcile = (li_not_created, "")
            status, detail = check_heyreach_webhooks(ctx)
            _check("account-wide (empty campaignIds) is NOT treated as correct — decisions.md "
                   "2026-09-16 18:29 ruled that state out, unproven delivery semantics",
                   status == "blocked_orchestrator")

        with _patched_fleet(heyreach_provider=lambda dry_run=True: _FakeHeyReachClient(
            [r for r in real_2026_09_16
             if r["eventType"] not in ("LEAD_AUTO_TAGGED_INTERESTED", "LEAD_AUTO_TAGGED_NOT_INTERESTED")]
        )):
            ctx = _selftest_ctx()
            ctx._linkedin_campaign_reconcile = (li_not_created, "")
            status, detail = check_heyreach_webhooks(ctx)
            _check("both real auto-tag events actually missing -> blocked_orchestrator, "
                   "named by their real enum spelling",
                   status == "blocked_orchestrator"
                   and "LEAD_AUTO_TAGGED_INTERESTED" in detail
                   and "LEAD_AUTO_TAGGED_NOT_INTERESTED" in detail)

        with_dup = real_2026_09_16 + [_webhook_row("MESSAGE_REPLY_RECEIVED", 68157)]
        with _patched_fleet(heyreach_provider=lambda dry_run=True: _FakeHeyReachClient(with_dup)):
            ctx = _selftest_ctx()
            ctx._linkedin_campaign_reconcile = (li_not_created, "")
            status, detail = check_heyreach_webhooks(ctx)
            _check("the duplicate never changes the verdict", status == "ok")
            _check("the duplicate is still named in the detail",
                   "MESSAGE_REPLY_RECEIVED" in detail and "HEYREACH_IGNORED" in detail)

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

            with open(ledger_path, "a") as f:
                f.write("| 2026-09-16 08:00 | go | LinkedIn go recorded: pilot, 10 connection "
                        "requests | Luka |\n")
                f.write("| 2026-09-16 09:00 | go | LinkedIn go recorded: the day's quota | Luka |\n")
            status, detail = check_linkedin_go(ctx)
            _check("two dated lines (pilot + day's quota) -> ok", status == "ok")
            _check("both matching lines land in the detail", detail.count("2026-09-16") == 2)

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
