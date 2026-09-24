"""WPU13 U3: the restore rehearsal driver (PRD 3.7's eight-step restore,
steps 1-6 rehearsed here; step 7 is release, always withheld by rule; step 8
is this rehearsal itself).

This is the operator's instrument for a REAL restore too, never a one-off
script: every write to the restored data goes through the engine's own
verbs (`control:pause`, `control:setDryRun`,
`reconcile:applyQuarantineResolution`, `plan:redrawDay`), and provider
reconciliation is the engine's own `poll:run` (PRD 5.5's reconcilePass),
never a bespoke query against Unipile. This driver only sequences those
calls, checks their answers with U2's pure proofs, and writes down what
happened. U1 (`backup.py`) and U2 (`quarantine.py`, `evidence.py`,
`proofs.py`, `reasons.py`) do all of the actual analysis; this file owns
every network/subprocess call and the report.

**Why quarantine, not rollback** (PRD 3.3, review F7). The outbox row's
existence IS the idempotency guarantee: restoring an older snapshot deletes
outbox rows for messages that were really delivered, and a restore also
excludes environment variables and pending scheduled functions, so neither
control state nor execution state survives a restore intact. The quarantine
is built from the enrollment and the calendar (`quarantine.select_quarantine`),
never from attempt rows, precisely because the attempts are what the
restore deletes.

**The isolated target is a local Convex backend, never a cloud deployment**
(decisions.md 2026-09-24 17:14, answered by Luka). `--create-target` starts
one (`localtarget.LocalBackend`: the CLI's own `convex-local-backend`
binary, bound to 127.0.0.1, inside this run's workdir) and every call
against it is addressed as a self-hosted deployment
(`CONVEX_SELF_HOSTED_URL` + `CONVEX_SELF_HOSTED_ADMIN_KEY`, written by
`write_target_env`). The first live run proved `CONVEX_DEPLOYMENT=local:
<target>` unusable: the CLI treats a `local:` deployment as part of the
linked cloud project and failed step 0 asking the control plane about it.
Fallback, not this file's concern to guess at further: a Convex preview
deployment with a deploy key Luka creates by hand, only if a local backend
cannot run the six steps.

**The rehearsal never points at fine-ladybug-452** beyond the backup's own
read-only export. `--live local-standin` stands up a second local backend,
restored verbatim from the same snapshot and paused by hand with
`control:pause`, as the live deployment step 1 reads. A real restore passes
the real live deployment instead.

**The rehearsal makes NO LinkedIn action, real or read** (decisions.md,
same entry, OI-1/OI-3): the target never holds the real Unipile key, and
the "gap" between the snapshot and the restore -- deliveries that really
happened in between -- is simulated from a checked-in FakeUnipile fixture
(`fixtures/unipile/fake/gap_deliveries.json`, `_load_fake_unipile_deliveries`),
never a live Unipile call. `poll:run` still runs, with only the placeholder
key ever in place, because it is PRD 5.5's own reconcilePass code path and
this package's own rule is that a restore is a reconciliation, never a
one-off script -- it just cannot be the thing that proves a delivery really
happened when there is no real account to poll.

Exit codes: 0 pass, 1 unbalanced or a proof failed, 2 run-level refusal,
3 live not paused / attempt in flight, 64 usage.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import secrets
import shutil
import subprocess
import sys
import time
from dataclasses import dataclass, field
from datetime import datetime, timezone

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(
    os.path.abspath(__file__)))))
if REPO_ROOT not in sys.path:
    sys.path.insert(0, REPO_ROOT)

# ---------------------------------------------------------------- U1 / U2 seams
#
# Owned by sibling units of this same package (U1: backup.py; U2:
# quarantine.py, evidence.py, proofs.py, reasons.py). Imported by the exact
# names and call shapes those units publish, never reimplemented here.
from tools.linkedin.deploy import backup  # noqa: E402
from tools.linkedin.deploy import quarantine  # noqa: E402
from tools.linkedin.deploy import evidence  # noqa: E402
from tools.linkedin.deploy import proofs  # noqa: E402
from tools.linkedin.deploy import gapseed  # noqa: E402
from tools.linkedin.deploy import localtarget  # noqa: E402
from tools.linkedin.deploy.reasons import RESTORE_REASONS, RESTORE_FLAGS  # noqa: E402
from tools.linkedin.deploy.smoke import parse_deployment  # noqa: E402

from tools.ingest.ledger import Ledger, LedgerError  # noqa: E402
from tools.ingest.report import write_report, now_iso  # noqa: E402
from tools.ingest.attio import Attio, AttioError  # noqa: E402

DEV_DEPLOYMENT = "fine-ladybug-452"

# Convex CLI 1.46's own `--deployment` flag (confirmed against `npx convex
# env get --help`'s own "Global Options" text, and against the CLI's
# bundled source, `cli.bundle.cjs`) accepts exactly five shapes: a real
# deployment name, a `project:reference`/`team:project:reference` string,
# the literal words `dev`/`prod`, or the literal word `local` -- "your
# LOCAL dev deployment," singular, one per Convex project. There is no way
# to address an arbitrarily-named local backend by passing `--target`'s
# own string to `--deployment`: that string is not a deployment name
# (`joyful-capybara-123`), not `dev`/`prod`/`local`, and not a real
# reference, so the CLI would resolve it as an unknown preview-deployment
# reference and fail. `--target`'s value is still meaningful -- the
# isolation marker (`ENGINE_RESTORE_TARGET`) and the operator-facing
# label everywhere else in this file and its report -- but the literal
# string every `--deployment` flag against THE isolated target must carry
# is always this constant (review finding: `--local --deployment <target>`
# on `convex dev`, and every later plain `--deployment <target>` on `env`/
# `run`/`import`/`export`, were both wrong for the same underlying reason).
#
# 2026-09-24 live run: `--deployment local` is wrong on the wire too (the
# CLI resolves it against the linked cloud project). The literal stays this
# driver's own vocabulary for "the isolated target" -- every argv below
# carries it, and the tests route on it -- and `Runner` realises it: a call
# carrying `--deployment local` runs against the local backend step 0
# registered, with the pair dropped and the self-hosted URL/admin key in
# that one call's environment. `LIVE_STANDIN` works the same way for the
# rehearsal's live stand-in.
TARGET_DEPLOYMENT_SELECTOR = "local"
LIVE_STANDIN = "local-standin"
FUNCTIONS_DIR = os.path.join(REPO_ROOT, "tools", "linkedin", "convex")
CONVEX_CONFIG_PATH = os.path.join(FUNCTIONS_DIR, "convex.config.ts")

AGENT_NAMES = frozenset({"agent", "engine", "swarm", "system"})
ENV_LOCAL_PATH = os.path.join(REPO_ROOT, ".env.local")
ENV_PATH = os.path.join(REPO_ROOT, ".env")

# The seven declared variables (PRD 3.7; WPU16 replaced SLACK_WEBHOOK_URL
# with SLACK_BOT_TOKEN + SLACK_ALERTS_CHANNEL). A push fails with
# MissingEnvironmentVariables unless every one exists on the target, so each
# gets a placeholder there; `test_restore` pins this list against
# `convex.config.ts`. Never printed.
_ENGINE_ENV_VARS = (
    "UNIPILE_API_KEY",
    "UNIPILE_DSN",
    "UNIPILE_WEBHOOK_SECRET",
    "ENGINE_FACADE_KEY",
    "SLACK_BOT_TOKEN",
    "SLACK_ALERTS_CHANNEL",
    "ATTIO_API_KEY",
)

# Never the real DSN: a provider base URL on the discard port of the
# target's own machine, so even a stray call fails locally.
PLACEHOLDER_DSN = "http://127.0.0.1:9/restore-disabled"


def placeholder_env() -> dict[str, str]:
    """Placeholder values for every declared variable; none is real."""
    return {
        "UNIPILE_API_KEY": "restore-disabled-" + secrets.token_hex(32),
        "UNIPILE_DSN": PLACEHOLDER_DSN,
        "UNIPILE_WEBHOOK_SECRET": secrets.token_hex(32),
        "ENGINE_FACADE_KEY": secrets.token_hex(32),
        "SLACK_BOT_TOKEN": "restore-disabled-" + secrets.token_hex(24),
        "SLACK_ALERTS_CHANNEL": "restore-disabled",
        "ATTIO_API_KEY": "restore-disabled-" + secrets.token_hex(32),
    }

# Same scan deploy.sh/backup.py run before any npx call.
_PROD_KEY_RE = re.compile(r"^(prod|production|project):", re.IGNORECASE)
_PROD_WORD_RE = re.compile(r"^(prod|production)$", re.IGNORECASE)
_DEPLOY_KEY_LINE_RE = re.compile(r"^\s*CONVEX_DEPLOY_KEY\s*=\s*(.*)$", re.MULTILINE)

_SNAPSHOT_TABLES = ("enrollments", "outbox", "control", "slots", "dayPlans", "actionEvents")


class RestoreRefusal(Exception):
    """A run-level refusal (exit 2) or a live-state refusal (exit 3)."""

    def __init__(self, reason: str, message: str, exit_code: int = 2):
        super().__init__(message)
        self.reason = reason
        self.exit_code = exit_code


class RestoreFailure(Exception):
    """A step failed a proof or an npx call did not succeed (exit 1)."""

    def __init__(self, reason: str, message: str):
        super().__init__(message)
        self.reason = reason


# ------------------------------------------------------------------ Runner seam

class Runner:
    """The one place an `npx` call is actually made. Tests swap this out via
    `RUNNER_FACTORY` so nothing in this file ever shells out in a test run.

    `env_file`, when given, is loaded as `KEY=VALUE` lines (the house
    `set -a` semantics) and merged over a copy of the ambient environment
    for THIS call only — pinned into the one call's own environment rather
    than trusted from the ambient shell, the same rule deploy.sh follows.
    stdout/stderr are captured, never echoed, so a secret that leaks into a
    command's own output never reaches a terminal or a log.

    A call aimed at a registered LOCAL backend (`--deployment local` or
    `--deployment local-standin`, or `--env-file` naming that backend's own
    env file) runs from the backend's isolated workspace, with the selector
    pair dropped and the self-hosted URL and admin key in its environment;
    ambient `CONVEX_*` selectors are scrubbed so nothing else can win. A
    local selector with no backend registered never reaches `npx` at all:
    it fails closed here.
    """

    def __init__(self) -> None:
        self.backends: dict[str, "localtarget.LocalBackend"] = {}

    def register(self, selector: str, backend: "localtarget.LocalBackend") -> None:
        self.backends[selector] = backend

    def run(self, argv: list[str], *, env_file: str | None = None) -> subprocess.CompletedProcess:
        argv = list(argv)
        backend = None
        if "--deployment" in argv:
            i = argv.index("--deployment")
            selector = argv[i + 1] if i + 1 < len(argv) else ""
            if selector in (TARGET_DEPLOYMENT_SELECTOR, LIVE_STANDIN):
                backend = self.backends.get(selector)
                if backend is None:
                    return subprocess.CompletedProcess(
                        ["npx", *argv], 2, "", f"no local backend registered for {selector}")
                del argv[i:i + 2]
        elif "--env-file" in argv:
            path = argv[argv.index("--env-file") + 1]
            backend = next((b for b in self.backends.values() if b.env_file == path), None)
        if backend is not None:
            return subprocess.run(["npx", *argv], cwd=backend.workspace, capture_output=True,
                                  text=True, env=backend.call_env())
        env = os.environ.copy()
        if env_file:
            env.update(load_env_file(env_file))
        return subprocess.run(
            ["npx", *argv], cwd=REPO_ROOT, capture_output=True, text=True, env=env,
        )


RUNNER_FACTORY = Runner
# Test seam, like RUNNER_FACTORY: how step 0 brings a local backend up.
BACKEND_FACTORY = localtarget.LocalBackend.start


def load_env_file(path: str) -> dict[str, str]:
    """Parse a `KEY=VALUE` file the way `set -a && . ./file && set +a` would
    for the simple, quoting-free lines this repo's `.env` files use. Never
    logs a path or a value. A missing file reads back `{}`, the same
    tolerance `main()` already gives a missing `.env`/`.env.local` when it
    reads their raw text (review finding: this function itself used to
    raise `FileNotFoundError` on the exact same missing-`.env` case,
    escaping uncaught since it runs a few lines after that tolerant read)."""
    out: dict[str, str] = {}
    try:
        f = open(path)
    except FileNotFoundError:
        return out
    with f:
        for line in f:
            line = line.strip()
            if not line or line.startswith("#"):
                continue
            if line.startswith("export "):
                line = line[len("export "):]
            if "=" not in line:
                continue
            key, _, value = line.partition("=")
            key, value = key.strip(), value.strip()
            if len(value) >= 2 and value[0] == value[-1] and value[0] in ("'", '"'):
                value = value[1:-1]
            out[key] = value
    return out


def _npx_argv_ok(argv: list[str]) -> bool:
    has_target = "--deployment" in argv or "--env-file" in argv
    banned = {"--select", "deploy", "--prod"}
    if any(a in banned for a in argv):
        return False
    if any(isinstance(a, str) and "control:resume" in a for a in argv):
        return False
    return has_target


def run_npx(runner: Runner, argv: list[str], *, env_file: str | None = None) -> subprocess.CompletedProcess:
    if not _npx_argv_ok(argv):
        raise AssertionError(f"restore.py: unsafe npx argv shape: {argv!r}")
    return runner.run(argv, env_file=env_file)


def _parse_json_stdout(stdout: str) -> dict:
    try:
        return json.loads(stdout)
    except (json.JSONDecodeError, ValueError):
        return {}


def _parse_json_stdout_list(stdout: str) -> list:
    """Same as `_parse_json_stdout`, for a Convex call whose own `returns`
    validator is `v.array(...)` -- the CLI's stdout is a bare JSON array,
    never a `{"rows": [...]}` envelope."""
    try:
        parsed = json.loads(stdout)
    except (json.JSONDecodeError, ValueError):
        return []
    return parsed if isinstance(parsed, list) else []


def _now_ms() -> int:
    return int(time.time() * 1000)


# --------------------------------------------------------------------- CLI args

@dataclass
class Args:
    target: str
    live: str
    snapshot_id: str
    by: str
    plan: bool
    create_target: bool
    reconcile_key: bool
    gap_fixture: str | None = None


def parse_args(argv: list[str]) -> Args:
    parser = argparse.ArgumentParser(prog="restore.py", add_help=True, exit_on_error=False)
    parser.add_argument("--target", required=True)
    parser.add_argument("--live", required=True)
    parser.add_argument("--snapshot-id", required=True, dest="snapshot_id")
    parser.add_argument("--by", required=True)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--plan", action="store_true")
    mode.add_argument("--run", action="store_true")
    parser.add_argument("--create-target", action="store_true", dest="create_target")
    parser.add_argument("--reconcile-key", action="store_true", dest="reconcile_key")
    parser.add_argument("--gap-fixture", dest="gap_fixture", default=None)
    try:
        ns = parser.parse_args(argv)
    except (argparse.ArgumentError, SystemExit) as exc:
        raise RestoreRefusal("usage", str(exc), exit_code=64) from None
    return Args(target=ns.target, live=ns.live, snapshot_id=ns.snapshot_id, by=ns.by,
                plan=not ns.run, create_target=ns.create_target, reconcile_key=ns.reconcile_key,
                gap_fixture=ns.gap_fixture)


# ----------------------------------------------------------- run-level refusals

def _scan_prod_deploy_key(text: str) -> bool:
    for m in _DEPLOY_KEY_LINE_RE.finditer(text):
        value = m.group(1).split("#", 1)[0].strip()
        if value and _PROD_KEY_RE.match(value):
            return True
    return False


def check_refusals(args: Args, env_local_text: str, dotenv_text: str) -> tuple[str, "backup.Snapshot"]:
    """Every RUN-LEVEL refusal, in the order the spec fixes, all before any
    npx call is made. Returns `(backup_dir, snapshot)` on success."""
    if not args.by or args.by.strip() in AGENT_NAMES:
        raise RestoreRefusal("usage", "--by must be a human name, not empty or an agent", 64)

    if args.target == DEV_DEPLOYMENT:
        raise RestoreRefusal("restore:target_is_dev",
                              f"target must not be the dev deployment ({DEV_DEPLOYMENT})")

    env_local_target = parse_deployment(env_local_text)
    if env_local_target and args.target == env_local_target:
        raise RestoreRefusal("restore:target_is_env_local",
                              "target must not be the .env.local CONVEX_DEPLOYMENT value")

    for value in (args.target, args.live):
        if _PROD_WORD_RE.match(value.strip()) or _PROD_KEY_RE.match(value.strip()):
            raise RestoreRefusal("restore:target_is_prod", "target/live must never be prod-shaped")
    if _scan_prod_deploy_key(dotenv_text) or _scan_prod_deploy_key(env_local_text):
        raise RestoreRefusal("restore:target_is_prod", "a prod:/project: CONVEX_DEPLOY_KEY is present")

    if args.target == args.live:
        raise RestoreRefusal("restore:target_is_dev", "target must not equal live")

    try:
        backup_dir = backup.resolve_backup_dir(REPO_ROOT, os.environ)
    except backup.BackupRefused as exc:
        raise RestoreRefusal(exc.code, exc.message) from None

    snapshot = backup.find_snapshot(backup_dir, args.snapshot_id)
    if snapshot is None:
        raise RestoreRefusal("restore:snapshot_not_found",
                              "snapshot id not found in the resolved backup dir")
    return backup_dir, snapshot


# --------------------------------------------------------------------- workdir

@dataclass
class Workdir:
    path: str
    restore_zip: str
    verify1_zip: str
    verify2_zip: str
    target_env: str


def make_workdir(backup_dir: str) -> Workdir:
    path = os.path.join(backup_dir, f".rehearsal-{os.getpid()}")
    os.makedirs(path, mode=0o700, exist_ok=False)
    os.chmod(path, 0o700)
    return Workdir(
        path=path,
        restore_zip=os.path.join(path, "restore.zip"),
        verify1_zip=os.path.join(path, "verify-1.zip"),
        verify2_zip=os.path.join(path, "verify-2.zip"),
        target_env=os.path.join(path, "target.env"),
    )


def write_target_env(workdir: Workdir, backend: "localtarget.LocalBackend") -> None:
    """The env file every target call and the code push select the
    isolated target with: the local backend's self-hosted URL (always
    127.0.0.1) and its admin key, mode 0600 inside the workdir, never
    printed. Never `CONVEX_DEPLOYMENT`: `local:<name>` is a cloud-project
    form (the 2026-09-24 step-0 failure) and would also collide with the
    repo's own `.env.local`."""
    localtarget.write_env_file(workdir.target_env, backend.url, backend.admin_key)


def teardown_workdir(workdir: Workdir | None) -> None:
    if workdir and os.path.isdir(workdir.path):
        shutil.rmtree(workdir.path, ignore_errors=True)


# ---------------------------------------------------------------- env.local guard

def sha256_file(path: str) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        h.update(f.read())
    return h.hexdigest()


def assert_env_local_unchanged(baseline: str) -> None:
    if not os.path.exists(ENV_LOCAL_PATH):
        return
    if sha256_file(ENV_LOCAL_PATH) != baseline:
        raise RestoreFailure("restore:env_local_changed",
                              ".env.local changed during the rehearsal; it is not ours to repair")


# ------------------------------------------------------------------------ plan

PLAN_STEPS = [
    "step-0 (with --live local-standin): restore the snapshot into a second local backend and pause it by hand, as the live deployment",
    "step-0 (with --create-target): start the isolated local backend (127.0.0.1, self-hosted admin key), mark it, arm control paused + dryRun before any code",
    "step-1: read live control:status, require paused + no open slots + no active attempts",
    "step-2: mint placeholder secrets, push code, import the snapshot, re-apply pause + dryRun by hand",
    "step-3: verification export of the target, confirm the quarantine landed",
    "step-4: reconcile the quarantine against provider history and surviving records",
    "step-5: assert control:resume was never called or planned",
    "step-6: redraw today's day plans for every restored seat, verify no snapshot slot replayed",
    "step-7: never executed, always stopped restore:step7_not_run_by_rule",
]


def redact_argv(argv: list[str]) -> str:
    shown = {"--deployment", "--env-file", "convex", "run", "export", "import", "env",
             "get", "set", "deployment", "create", "data", "dev", "--path", "--replace-all",
             "-y", "--typecheck", "enable", "--codegen", "disable", "--once", "--limit",
             "--format", "jsonLines", "--type", "--expiration"}
    return " ".join(["npx"] + [a if (a.startswith("-") or a in shown) else "<not shown>" for a in argv])


def print_plan(args: Args) -> None:
    print(f"restore-rehearsal plan: target={args.target} live={args.live} "
          f"snapshot={args.snapshot_id} by={args.by}")
    for step in PLAN_STEPS:
        print(f"  - {step}")
    sample_argv = [
        ["convex", "run", "control:status", "<not shown>", "--deployment", args.live],
        ["convex", "env", "get", "ENGINE_RESTORE_TARGET", "--deployment", TARGET_DEPLOYMENT_SELECTOR],
        ["convex", "data", "seats", "--limit", "1", "--format", "jsonLines", "--deployment", TARGET_DEPLOYMENT_SELECTOR],
        ["convex", "env", "set", "<not shown>", "<not shown>", "--deployment", TARGET_DEPLOYMENT_SELECTOR],
        ["convex", "dev", "--once", "--typecheck", "enable", "--codegen", "disable",
         "--env-file", "<not shown>"],
        ["convex", "import", "--deployment", TARGET_DEPLOYMENT_SELECTOR, "--replace-all", "-y", "<not shown>"],
        ["convex", "run", "control:pause", "<not shown>", "--deployment", TARGET_DEPLOYMENT_SELECTOR],
        ["convex", "run", "control:setDryRun", "<not shown>", "--deployment", TARGET_DEPLOYMENT_SELECTOR],
        ["convex", "export", "--deployment", TARGET_DEPLOYMENT_SELECTOR, "--path", "<not shown>"],
        ["convex", "run", "poll:run", "<not shown>", "--deployment", TARGET_DEPLOYMENT_SELECTOR],
        ["convex", "run", "reconcile:selectQuarantined", "<not shown>", "--deployment", TARGET_DEPLOYMENT_SELECTOR],
        ["convex", "run", "reconcile:applyQuarantineResolution", "<not shown>", "--deployment", TARGET_DEPLOYMENT_SELECTOR],
        ["convex", "run", "plan:redrawDay", "<not shown>", "--deployment", TARGET_DEPLOYMENT_SELECTOR],
    ]
    for argv in sample_argv:
        print(f"  $ {redact_argv(argv)}")


# --------------------------------------------------------------------- runstate

@dataclass
class RunState:
    args: Args
    runner: Runner
    ledger: Ledger
    started_monotonic: float
    step_seconds: dict[str, float] = field(default_factory=dict)
    proofs: dict[str, dict] = field(default_factory=dict)
    workdir: Workdir | None = None
    target_expires_at: str | None = None
    live_paused_at_ms: int | None = None
    import_done_ms: int | None = None
    now_ms: int = 0
    snapshot: object | None = None
    snapshot_export_started_at_ms: int | None = None
    transform: "quarantine.TransformResult | None" = None
    delivered_keys: set = field(default_factory=set)
    gap_orders: list[dict] = field(default_factory=list)
    rows: list[dict] = field(default_factory=list)
    control_in_snapshot: dict | None = None
    control_after_reapply: dict | None = None
    target_seats: list[dict] = field(default_factory=list)
    env_local_baseline: str = ""
    env_dict: dict = field(default_factory=dict)
    backends: list = field(default_factory=list)
    armed_at_ms: int | None = None
    gap: "gapseed.SeededGap | None" = None
    restore_source_zip: str | None = None
    target_evidence: dict = field(default_factory=dict)
    recovered_monotonic: float | None = None
    # OI-1, OI-2, OI-3 answered by Luka 2026-09-24 17:14 (decisions.md): no
    # LinkedIn action ever, dev untouched, no real Unipile key on the
    # target. OI-4 (an Attio order present in the gap with no matching
    # snapshot enrollment) is a documented, by-design limitation, not a
    # blocker: `gap_orders` reports it and writes nothing, on purpose.
    open_issues: list[str] = field(default_factory=lambda: ["OI-4"])


def _step_timer(state: RunState, name: str):
    class _Timer:
        def __enter__(self_inner):
            self_inner.start = time.monotonic()
            return self_inner

        def __exit__(self_inner, *exc):
            state.step_seconds[name] = round(time.monotonic() - self_inner.start, 3)
            return False
    return _Timer()


# ---------------------------------------------------------------------- step 0

def _backend_name(label: str) -> str:
    cleaned = re.sub(r"[^a-z0-9-]+", "-", label.lower()).strip("-")
    return (cleaned or "target")[:48]


def _arm_control_row(state: RunState, now_ms: int) -> dict:
    """The target's `control` row before any code exists: the snapshot's own
    global row (so it satisfies the schema the push will check it against)
    with `paused` and `dryRun` forced on and this operator's name on it."""
    rows = quarantine.read_snapshot_tables(state.snapshot.zip_path, ("control",))["control"]
    base = next((r for r in rows if r.get("scope") == "global"), None) or {"scope": "global"}
    row = {k: v for k, v in base.items() if not k.startswith("_")}
    row.update({
        "scope": "global", "paused": True, "dryRun": True, "maxActionsPerTick": 1,
        "engagedBy": state.args.by, "engagedAt": now_ms, "updatedAt": now_ms,
        "reason": "restore: target armed paused + dryRun before any code exists (PRD 3.7 step 2)",
    })
    return gapseed.as_convex_numbers(row)


def _set_placeholders(state: RunState, selector: str) -> dict[str, str]:
    placeholders = placeholder_env()
    for name in _ENGINE_ENV_VARS:
        run_npx(state.runner, ["convex", "env", "set", name, placeholders[name],
                                "--deployment", selector])
        assert_env_local_unchanged(state.env_local_baseline)
    return placeholders


def _start_backend(state: RunState, subdir: str, name: str, env_file: str | None = None):
    backend = BACKEND_FACTORY(os.path.join(state.workdir.path, subdir), name,
                              functions_src=FUNCTIONS_DIR, repo_root=REPO_ROOT, env_file=env_file)
    state.backends.append(backend)
    return backend


def step0_live_standin(state: RunState) -> None:
    """Rehearsal only (`--live local-standin`): the live deployment step 1
    reads, without touching fine-ladybug-452. A second local backend,
    restored VERBATIM from the same snapshot -- dev exactly as it stood at
    the snapshot instant -- with the engine's code pushed, and then paused
    by hand with the engine's own `control:pause` (OI-2: a human pauses
    live before a restore; on the stand-in this run does it, by `--by`).
    Timed as `live-standin` and kept out of `rtoSeconds`: a real restore
    has a live deployment already."""
    stage = state.ledger.stage("restore_steps")
    stage.arrive("step-0-live-standin")
    with _step_timer(state, "live-standin"):
        try:
            backend = _start_backend(state, "live-standin", "wpu13-live-standin")
        except (localtarget.LocalTargetError, OSError) as exc:
            stage.stop("step-0-live-standin", "restore:target_not_started", type(exc).__name__)
            raise RestoreFailure("restore:target_not_started", "the live stand-in did not start") from None
        state.runner.register(LIVE_STANDIN, backend)
        _set_placeholders(state, LIVE_STANDIN)
        results = [
            run_npx(state.runner, ["convex", "dev", "--once", "--typecheck", "disable",
                                    "--codegen", "disable", "--env-file", backend.env_file]),
            run_npx(state.runner, ["convex", "import", "--deployment", LIVE_STANDIN,
                                    "--replace-all", "-y", state.snapshot.zip_path]),
            run_npx(state.runner, ["convex", "run", "control:pause", json.dumps({
                "by": state.args.by,
                "reason": "rehearsal: OI-2 human pause of the live stand-in before the restore"}),
                "--deployment", LIVE_STANDIN]),
        ]
        assert_env_local_unchanged(state.env_local_baseline)
        if any(r.returncode != 0 for r in results):
            stage.stop("step-0-live-standin", "restore:target_not_started")
            raise RestoreFailure("restore:target_not_started", "the live stand-in could not be restored and paused")
    stage.pass_on("step-0-live-standin")


def step0_create_target(state: RunState) -> str:
    """decisions.md 2026-09-24 17:14: the isolated target is a LOCAL Convex
    backend -- no deploy key, no cost, no cloud deployment minted alongside
    `fine-ladybug-452`, no cloud project involved at all.

    What failed live (2026-09-24 14:41Z): this step ran `npx convex dev
    --once --env-file` with `CONVEX_DEPLOYMENT=local:<target>`, and Convex
    CLI 1.46 treats a `local:` deployment as part of the linked cloud
    project -- it asked the control plane about `<target>` ("You don't have
    access to the selected project") and then tried to prompt. Now:
    `localtarget.LocalBackend` starts the CLI's own `convex-local-backend`
    binary inside this run's workdir (127.0.0.1 only, telemetry off, every
    action `fetch` pointed at a dead local proxy, a function log kept), and
    `write_target_env` records its self-hosted URL and admin key, the form
    every CLI command accepts non-interactively. One backend per run, named
    after `--target`, deleted with the workdir.

    Born paused: before any code exists the target gets its isolation
    marker and a `control` row with `paused` and `dryRun` on, so the crons
    a code push starts (interval crons fire immediately on push -- seen on
    the first local run) never see an unpaused engine. Step 2 still
    re-applies both by hand after the import; this only closes the window
    before it."""
    stage = state.ledger.stage("restore_steps")
    stage.arrive("step-0")
    with _step_timer(state, "step-0"):
        try:
            backend = _start_backend(state, "target", _backend_name(state.args.target),
                                     env_file=state.workdir.target_env)
        except (localtarget.LocalTargetError, OSError) as exc:
            stage.stop("step-0", "restore:target_not_started", type(exc).__name__)
            raise RestoreFailure("restore:target_not_started", "local backend did not start") from None
        state.runner.register(TARGET_DEPLOYMENT_SELECTOR, backend)
        write_target_env(state.workdir, backend)

        marker = run_npx(state.runner, ["convex", "env", "set", "ENGINE_RESTORE_TARGET", "wpu13",
                                         "--deployment", TARGET_DEPLOYMENT_SELECTOR])
        arm_path = os.path.join(state.workdir.path, "arm-control.jsonl")
        with open(arm_path, "w") as f:
            f.write(json.dumps(_arm_control_row(state, _now_ms())) + "\n")
        os.chmod(arm_path, 0o600)
        arm = run_npx(state.runner, ["convex", "import", "--table", "control", "--replace", "-y",
                                      arm_path, "--deployment", TARGET_DEPLOYMENT_SELECTOR])
        state.armed_at_ms = _now_ms()
        assert_env_local_unchanged(state.env_local_baseline)
        if marker.returncode != 0 or arm.returncode != 0:
            stage.stop("step-0", "restore:target_not_started")
            raise RestoreFailure("restore:target_not_started",
                                  "the local backend did not take its marker and paused control row")
    stage.pass_on("step-0")
    print(f"local backend up: {state.args.target} (127.0.0.1 only; stopped and deleted at the end of this run)")
    return state.args.target


# ---------------------------------------------------------------------- step 1

def step1_live_status(state: RunState) -> None:
    stage = state.ledger.stage("restore_steps")
    stage.arrive("step-1")
    deadline = time.monotonic() + 600  # 10 minutes
    with _step_timer(state, "step-1"):
        while True:
            argv = ["convex", "run", "control:status", f'{{"now":{_now_ms()}}}',
                    "--deployment", state.args.live]
            result = run_npx(state.runner, argv)
            assert_env_local_unchanged(state.env_local_baseline)
            status = _parse_json_stdout(result.stdout)
            g = (status.get("global") or {})
            seats = status.get("seats", [])
            paused = bool(g.get("paused"))
            open_slots_zero = all(s.get("openSlots") == 0 for s in seats)
            attempt_free = all(s.get("activeAttemptId") is None for s in seats)
            if not paused or not open_slots_zero:
                human_cmd = (f'npx convex run control:pause '
                             f'\'{{"by":"{state.args.by}","reason":"restore"}}\' '
                             f'--deployment {state.args.live}')
                print("live is not paused. Run this by hand, then re-run the rehearsal:")
                print(f"  {human_cmd}")
                stage.stop("step-1", "restore:live_not_paused")
                raise RestoreRefusal("restore:live_not_paused", "live not paused", exit_code=3)
            if attempt_free:
                state.live_paused_at_ms = g.get("engagedAt")
                stage.pass_on("step-1")
                return
            if time.monotonic() >= deadline:
                stage.stop("step-1", "restore:live_attempt_in_flight")
                raise RestoreRefusal("restore:live_attempt_in_flight",
                                      "an attempt stayed in flight for 10 minutes", exit_code=3)
            time.sleep(30)


# ---------------------------------------------------------------------- step 2

def isolation_check(state: RunState) -> None:
    result = run_npx(state.runner, ["convex", "env", "get", "ENGINE_RESTORE_TARGET",
                                     "--deployment", TARGET_DEPLOYMENT_SELECTOR])
    if result.stdout.strip() != "wpu13":
        raise RestoreFailure("restore:target_not_isolated", "ENGINE_RESTORE_TARGET != wpu13 on the target")
    result2 = run_npx(state.runner, ["convex", "data", "seats", "--limit", "1",
                                      "--format", "jsonLines", "--deployment", TARGET_DEPLOYMENT_SELECTOR])
    if result2.stdout.strip():
        raise RestoreFailure("restore:target_not_isolated", "target already holds a seat")


def step2_restore(state: RunState) -> None:
    stage = state.ledger.stage("restore_steps")
    stage.arrive("step-2")
    with _step_timer(state, "step-2"):
        try:
            isolation_check(state)
        except RestoreFailure:
            stage.stop("step-2", "restore:target_not_isolated")
            raise

        placeholders = _set_placeholders(state, TARGET_DEPLOYMENT_SELECTOR)

        push_result = run_npx(state.runner, ["convex", "dev", "--once", "--typecheck", "enable",
                                "--codegen", "disable", "--env-file", state.workdir.target_env])
        assert_env_local_unchanged(state.env_local_baseline)
        if push_result.returncode != 0:
            stage.stop("step-2", "restore:import_failed")
            raise RestoreFailure("restore:import_failed", "code push to the target deployment failed")

        # The simulated gap (OI-1, rehearsal only): the cohort is layered
        # into this run's own copy of the snapshot, as the engine would have
        # held it at the snapshot instant, BEFORE the quarantine is computed
        # -- so step 3 decides its quarantine exactly as it would for real
        # rows.
        state.restore_source_zip = state.snapshot.zip_path
        if state.args.gap_fixture:
            seeded_zip = os.path.join(state.workdir.path, "seeded.zip")
            state.gap = gapseed.write_seeded_snapshot(
                state.snapshot.zip_path, seeded_zip, gapseed.load_cohort(state.args.gap_fixture),
                anchors={"snapshot": state.snapshot_export_started_at_ms or 0,
                         "livePaused": state.live_paused_at_ms or 0,
                         "restore": state.now_ms})
            state.restore_source_zip = seeded_zip

        transform = quarantine.write_quarantined_snapshot(
            state.restore_source_zip, state.workdir.restore_zip, restore_at_ms=state.now_ms)
        state.transform = transform

        result = run_npx(state.runner, ["convex", "import", "--deployment", TARGET_DEPLOYMENT_SELECTOR,
                                         "--replace-all", "-y", state.workdir.restore_zip])
        assert_env_local_unchanged(state.env_local_baseline)
        if result.returncode != 0:
            stage.stop("step-2", "restore:import_failed")
            raise RestoreFailure("restore:import_failed", "convex import failed")
        state.import_done_ms = _now_ms()

        pause_result = run_npx(state.runner, ["convex", "run", "control:pause",
                                json.dumps({"by": state.args.by,
                                            "reason": "restore: re-applied by hand after import (PRD 3.7 step 2)"}),
                                "--deployment", TARGET_DEPLOYMENT_SELECTOR])
        # setDryRun's real validator is {dryRun, by, reason} (control.ts) --
        # a bare {"dryRun":true} is rejected outright, so dryRun was never
        # actually re-applied by hand here; the proof below could only ever
        # pass by accident, off whatever dryRun the snapshot happened to
        # carry (review finding). PRD 3.7 step 2 / the WPU13 constraint:
        # dryRun is re-applied BY HAND after import, never trusted from the
        # snapshot.
        dry_run_result = run_npx(state.runner, ["convex", "run", "control:setDryRun",
                                json.dumps({"dryRun": True, "by": state.args.by,
                                            "reason": "restore: re-applied by hand after import (PRD 3.7 step 2)"}),
                                "--deployment", TARGET_DEPLOYMENT_SELECTOR])
        if pause_result.returncode != 0 or dry_run_result.returncode != 0:
            stage.stop("step-2", "restore:control_not_reapplied")
            raise RestoreFailure("restore:control_not_reapplied",
                                  "control:pause or control:setDryRun was rejected on the target")
        run_npx(state.runner, ["convex", "env", "set", "ENGINE_RESTORED_FROM_SNAPSHOT",
                                now_iso(), "--deployment", TARGET_DEPLOYMENT_SELECTOR])
        assert_env_local_unchanged(state.env_local_baseline)

        status_result = run_npx(state.runner, ["convex", "run", "control:status",
                                                 f'{{"now":{_now_ms()}}}', "--deployment", TARGET_DEPLOYMENT_SELECTOR])
        status = _parse_json_stdout(status_result.stdout)
        state.control_after_reapply = (status.get("global") or {})
        state.target_seats = status.get("seats", [])

        violations = proofs.control_reapplied((status.get("global") or {}), by=state.args.by,
                                               import_done_ms=state.import_done_ms)
        state.proofs["control_reapplied"] = {
            "ok": not violations,
            "detail": "; ".join(violations) or (
                f"paused + dryRun re-applied by {state.args.by} after the import; "
                f"UNIPILE_API_KEY on the target is this run's placeholder")}

        key_get = run_npx(state.runner, ["convex", "env", "get", "UNIPILE_API_KEY",
                                          "--deployment", TARGET_DEPLOYMENT_SELECTOR])
        placeholder_hash = hashlib.sha256(placeholders["UNIPILE_API_KEY"].encode()).hexdigest()
        actual_hash = hashlib.sha256(key_get.stdout.strip().encode()).hexdigest()
        if violations or actual_hash != placeholder_hash:
            stage.stop("step-2", "restore:control_not_reapplied")
            raise RestoreFailure("restore:control_not_reapplied",
                                  "control was not confirmed re-applied on the target")
        stage.pass_on("step-2")


# ---------------------------------------------------------------------- step 3

def step3_verify_quarantine(state: RunState) -> None:
    stage = state.ledger.stage("restore_steps")
    stage.arrive("step-3")
    q_stage = state.ledger.stage("quarantine")
    with _step_timer(state, "step-3"):
        export_result = run_npx(state.runner, ["convex", "export", "--deployment", TARGET_DEPLOYMENT_SELECTOR,
                                                 "--path", state.workdir.verify1_zip])
        if export_result.returncode != 0:
            stage.stop("step-3", "restore:verify_export_failed")
            raise RestoreFailure("restore:verify_export_failed",
                                  "verification export of the target failed")
        after = quarantine.read_snapshot_tables(state.workdir.verify1_zip, _SNAPSHOT_TABLES)
        transform = state.transform
        violations = proofs.quarantine_landed(after, transform.quarantined)
        state.proofs["quarantine_landed"] = {
            "ok": not violations,
            "detail": "; ".join(violations) or (
                f"{len(transform.quarantined)} quarantined enrollment(s) and "
                f"{len(transform.outbox_quarantined)} outbox row(s) landed quarantined; "
                f"{len(transform.exempt)} exempt")}

        for row in transform.quarantined:
            q_stage.arrive(row.ledger_id)
            q_stage.pass_on(row.ledger_id)
            q_stage.flag(row.ledger_id,
                         "quarantine:outbox_row_quarantined" if row.has_surviving_outbox_row
                         else "quarantine:no_surviving_outbox_row")
        for enrollment_key, code in transform.exempt:
            q_stage.arrive(enrollment_key)
            q_stage.stop(enrollment_key, code)

        if violations:
            stage.stop("step-3", "restore:quarantine_mismatch")
            raise RestoreFailure("restore:quarantine_mismatch",
                                  "quarantine did not land as the transform predicted")
        stage.pass_on("step-3")


# ---------------------------------------------------------------------- step 4

# FakeUnipile (OI-1, decisions.md 2026-09-24 17:14): a checked-in fixture
# standing in for a live Unipile provider read, so the rehearsal never
# makes a real LinkedIn action of any kind. Shape: a JSON list of
# `{"enrollmentKey", "stepId", "externalId"?, "observedAtMs"?}` objects,
# one per action the fixture says was actually delivered during the gap.
FAKE_UNIPILE_DIR = os.path.join(REPO_ROOT, "tools", "linkedin", "deploy", "fixtures", "unipile", "fake")
FAKE_UNIPILE_PATH_ENV = "LINKEDIN_RESTORE_FAKE_UNIPILE_PATH"


def _load_fake_unipile_deliveries() -> list[dict]:
    """Missing or unparsable -> `[]` (nothing simulated as delivered), never
    an exception -- a rehearsal with an empty fixture still runs steps 1-6
    for real; the verdict just ends 'partial' on `restore:gap_had_no_sends`
    exactly as it would with `--reconcile-key` never passed at all."""
    path = os.environ.get(FAKE_UNIPILE_PATH_ENV) or os.path.join(FAKE_UNIPILE_DIR, "gap_deliveries.json")
    try:
        with open(path) as f:
            data = json.load(f)
    except (OSError, json.JSONDecodeError):
        return []
    return data if isinstance(data, list) else []


def _fake_provider_read(row: "quarantine.QuarantineRow", step_id: str, deliveries: list[dict],
                         window_start_ms: int) -> "evidence.Evidence | None":
    """D1 (provider read), simulated: the first fixture entry naming this
    row's own `(enrollmentKey, stepId)` whose `observedAtMs` (when given)
    falls on or after the snapshot's own export start -- the same
    window-start bound `evidence.classify_step`'s D2/A2 rules use. `None`
    when nothing in the fixture names this action; the caller falls
    through to `evidence.classify_step`'s record-based rules exactly as it
    would with no simulated provider read at all."""
    action_key = f"{row.enrollment_key}#{step_id}"
    for d in deliveries:
        if d.get("enrollmentKey") != row.enrollment_key or d.get("stepId") != step_id:
            continue
        observed = d.get("observedAtMs")
        if observed is not None and observed < window_start_ms:
            continue
        return evidence.Evidence(kind="provider_read", action_key=action_key,
                                  external_id=d.get("externalId"), observed_at_ms=observed,
                                  source="unipile:fake_fixture")
    return None


def _hold_row(state: RunState, r_stage, row: "quarantine.QuarantineRow", evidence_note: str) -> None:
    """Writes the hold verdict to the ENGINE, not only to this rehearsal's
    own ledger (review finding: a hold used to be recorded only here, and
    `applyQuarantineResolution` -- the one verb PRD 3.7 step 4 names as
    the way "anything else stays quarantined as needs_human" -- was never
    called for it, so the target kept whatever state the snapshot carried
    with only `quarantineState` set, and `status`/`heldEnrollments` would
    not show the row as needing a human at all). The verb's `hold` branch
    sets `state: needs_human` unconditionally -- it never gates on
    `nextStepId` matching the way `delivered`/`absent` do -- so this call
    is expected to succeed whenever the row has a `next_step_id` to name.
    A row with none (nothing due at all) has nothing for the verb to hold
    against and is recorded in this rehearsal's own ledger only. Never
    raises: a failure to write the hold does not change this row's own
    outcome, which is `restore:held_needs_human` either way."""
    key = f"{row.enrollment_key}#{row.next_step_id}"
    if row.next_step_id:
        run_npx(state.runner, ["convex", "run", "reconcile:applyQuarantineResolution", json.dumps({
            "enrollmentId": row.enrollment_doc_id,
            "stepId": row.next_step_id,
            "outcome": "hold",
            "evidence": evidence_note,
            "by": state.args.by,
            "now": state.now_ms,
        }), "--deployment", TARGET_DEPLOYMENT_SELECTOR])
    # `applyQuarantineResolution`'s hold branch overwrites the enrollment's
    # `state` with `needs_human` and keeps no record of the prior state
    # (connected, m1_sent, ...) -- fixing that on the Convex document
    # itself needs a change to reconcile.ts's hold branch, outside this
    # package's file list (review finding, flagged as an open issue for
    # whoever owns that file). What this driver CAN do, and now does: keep
    # the row's own pre-hold position in the one place PRD 3.7's own rule
    # says a row is kept, not just a tally -- the committed run report.
    # `state.rows` and the stop detail below carry `row.state`/`basis`/
    # `next_step_id` so a human resolving `needs_human` by hand knows
    # exactly where the sequence actually was, even though the restored
    # document itself no longer says so.
    detail = json.dumps({"priorState": row.state, "nextStepId": row.next_step_id, "basis": row.basis})
    r_stage.stop(key, "restore:held_needs_human", detail)
    state.rows.append({
        "key": key, "basis": row.basis, "outcome": "held",
        "priorState": row.state, "nextStepId": row.next_step_id,
        "evidenceKind": None, "evidenceSource": evidence_note,
    })


def step4_reconcile(state: RunState, attio: "Attio | None") -> None:
    stage = state.ledger.stage("restore_steps")
    stage.arrive("step-4")
    r_stage = state.ledger.stage("reconcile")
    g_stage = state.ledger.stage("gap_orders")
    transform = state.transform

    with _step_timer(state, "step-4"):
        if not state.args.reconcile_key:
            stage.stop("step-4", "restore:provider_reads_skipped")
            for row in transform.quarantined:
                r_stage.arrive(f"{row.enrollment_key}#{row.next_step_id}")
                _hold_row(state, r_stage, row, "restore:provider_reads_skipped")
            return

        # OI-1 / OI-3 (decisions.md 2026-09-24 17:14, answered by Luka): the
        # rehearsal makes NO LinkedIn action, real or read, and the target
        # NEVER holds the real Unipile key -- "none" and "no" respectively.
        # A real-key round trip lived here before that answer; it is gone.
        # The "gap" (deliveries that really happened between the snapshot
        # and the restore) is simulated entirely offline instead: a
        # FakeUnipile fixture (`fixtures/unipile/fake/gap_deliveries.json`,
        # `_load_fake_unipile_deliveries` below) stands in for PRD 5.5's
        # provider read (D1), which `evidence.py`'s own docstring already
        # says is "never decided" in that module -- it is U3's to run
        # directly, and "directly" is now a fixture read, never a live
        # call. `poll:run` is still invoked, with only the placeholder key
        # ever in place on the target, because it is PRD 5.5's own
        # reconcilePass code path (this package's own rule: a restore is a
        # reconciliation, never a one-off script) and it has its own
        # internal bookkeeping to do; nothing below trusts its result for
        # any delivered/absent decision.
        run_npx(state.runner, ["convex", "run", "poll:run",
                                json.dumps({"now": state.now_ms, "scheduleMirrors": False}),
                                "--deployment", TARGET_DEPLOYMENT_SELECTOR])
        fake_deliveries = _load_fake_unipile_deliveries() + (state.gap.deliveries if state.gap else [])

        # `reconcile:selectQuarantined` returns a BARE ARRAY (its own
        # `returns: v.array(quarantineRowValidator)`), never a `{"rows":
        # [...]}` envelope, and each row's Convex doc id lands under
        # `enrollmentId` while the human `<campaignId>#<personId>` string
        # (what `transform.quarantined` rows carry as `enrollment_key`)
        # lands under `enrollmentKey` (review finding: the old code read
        # both wrong). A failed call is never read as "nothing is
        # quarantined any more" (that would clear every row on no evidence
        # at all, F7) -- every quarantined row falls back to held/human.
        select_result = run_npx(state.runner, ["convex", "run", "reconcile:selectQuarantined",
                                                 json.dumps({"now": state.now_ms, "cap": 200}),
                                                 "--deployment", TARGET_DEPLOYMENT_SELECTOR])
        if select_result.returncode != 0:
            for row in transform.quarantined:
                r_stage.arrive(f"{row.enrollment_key}#{row.next_step_id}")
                _hold_row(state, r_stage, row, "restore:held_needs_human")
            if not state.delivered_keys:
                stage.stop("step-4", "restore:gap_had_no_sends")
            return

        # Kept as FULL rows, not just the key set: each live row's
        # `dueSteps[].text` is the only source of the message body D2
        # needs to check against an Attio activity's own content before
        # trusting a bare person + event_type + occurred_at match (review
        # finding: the text used to be thrown away, so any message_sent
        # activity for that person after the snapshot -- a human message
        # from the mirrored seat, another campaign or seat, a
        # HeyReach-written row -- matched and falsely cleared the
        # quarantine).
        live_rows_by_key: dict[str, dict] = {
            row.get("enrollmentKey"): row for row in _parse_json_stdout_list(select_result.stdout)
        }

        window_start_ms = state.snapshot_export_started_at_ms or 0
        daily_ledgers = evidence.load_daily_ledgers(
            os.path.join(REPO_ROOT, "tools", "linkedin", "runs"),
            _ms_to_date(window_start_ms), _ms_to_date(state.now_ms))
        dispatch_reports = evidence.load_dispatch_reports(
            os.path.join(REPO_ROOT, "tools", "ingest", "runs"),
            _ms_to_date(window_start_ms), _ms_to_date(state.now_ms))
        activities: list[dict] = []
        if attio is not None:
            try:
                activities = attio.query("linkedin_activities")
            except AttioError:
                activities = []

        for row in transform.quarantined:
            key = f"{row.enrollment_key}#{row.next_step_id}"
            r_stage.arrive(key)

            # `poll:run`'s own reconcile pass (`reconcile.ts`
            # `selectAttempts`) only ever selects `outbox` rows in
            # `sending`/`reserved`/`indeterminate` state -- a
            # restore-quarantined row is `quarantined` with `noRetry: true`
            # and is never selected, so `poll:run` cannot itself clear
            # `quarantineState` for any row this loop is looking at, and
            # `applyQuarantineResolution` (the only verb that can) has not
            # run yet for this row at this point in the loop. A row absent
            # from this FRESH `selectQuarantined` read therefore has no
            # legitimate cause here at all: it can just as easily be a
            # malformed/non-array CLI response (`_parse_json_stdout_list`'s
            # own fallback of `[]` on any parse failure), the per-state
            # `.take(cap)` truncating a real quarantined row out of a large
            # state before the quarantine filter even runs, or a state
            # change on the target between import and this read (review
            # finding, round two F7 again: every one of those used to be
            # recorded as a `unipile:poll_run` delivery on no evidence at
            # all). Held, never delivered.
            live_row = live_rows_by_key.get(row.enrollment_key)
            if live_row is None:
                _hold_row(state, r_stage, row, "restore:held_needs_human")
                continue

            step_text = None
            for due_step in live_row.get("dueSteps", []):
                if due_step.get("stepId") == row.next_step_id:
                    step_text = due_step.get("text")
                    break

            fake_evidence = _fake_provider_read(row, row.next_step_id or "",
                                                 fake_deliveries, window_start_ms)
            if fake_evidence is not None:
                verdict = evidence.Verdict(outcome="delivered", evidence=fake_evidence,
                                            flag="reconcile:delivered_provider_read")
            else:
                verdict = evidence.classify_step(
                    row, row.next_step_id or "", window_start_ms=window_start_ms,
                    live_paused_at_ms=state.live_paused_at_ms or 0,
                    daily_ledgers=daily_ledgers + dispatch_reports,
                    attio_activities=activities, step_text=step_text,
                )
            if verdict.outcome == "hold":
                _hold_row(state, r_stage, row, "restore:no_evidence")
                continue

            # `applyQuarantineResolution`'s validator (reconcile.ts):
            # `enrollmentId: v.id("enrollments")` -- the Convex DOC id
            # (`row.enrollment_doc_id`), never the `<campaignId>#<personId>`
            # string; `outcome` is the literal union `delivered|absent|hold`
            # (`verdict.outcome` already IS that spelling -- there is no
            # "sent" outcome on this verb at all); `externalId`/
            # `observedSentAt` are `v.optional`, which Convex's CLI rejects
            # outright when the JSON value is an explicit `null` rather than
            # the key being absent -- so they are only included when real
            # (review finding: the old call sent every one of these wrong,
            # and its return code was never checked, so a rejected call
            # still recorded the row as `sent` with no evidence at all).
            api_args: dict = {
                "enrollmentId": row.enrollment_doc_id,
                "stepId": row.next_step_id,
                "outcome": verdict.outcome,
                "evidence": verdict.evidence.source if verdict.evidence else "restore:no_evidence",
                "by": state.args.by,
                "now": state.now_ms,
            }
            if verdict.evidence is not None and verdict.evidence.external_id is not None:
                api_args["externalId"] = verdict.evidence.external_id
            if verdict.evidence is not None and verdict.evidence.observed_at_ms is not None:
                api_args["observedSentAt"] = verdict.evidence.observed_at_ms

            apply_result = run_npx(state.runner, ["convex", "run", "reconcile:applyQuarantineResolution",
                                    json.dumps(api_args), "--deployment", TARGET_DEPLOYMENT_SELECTOR])
            if apply_result.returncode != 0:
                _hold_row(state, r_stage, row, "restore:apply_rejected")
                continue

            # `applyQuarantineResolution` only actually clears the
            # quarantine when `enrollment.nextStepId === args.stepId` ON
            # THE TARGET (reconcile.ts) -- e.g. an `accept_window_closed`
            # row whose `withdraw_due_in_gap` basis assigns the synthetic
            # `next_step_id` "withdraw" (this rehearsal's own quarantine
            # rule), never necessarily the enrollment's real (possibly
            # undefined) `nextStepId` on the target. On a mismatch the call
            # exits 0 and changes nothing at all (`enrollmentCleared:
            # false`) -- recording the row as resolved anyway would claim
            # a state the deployment does not hold (review finding). Hold
            # instead, and let the engine's own hold write reflect it.
            apply_response = _parse_json_stdout(apply_result.stdout)
            if not apply_response.get("enrollmentCleared"):
                _hold_row(state, r_stage, row, "restore:apply_not_cleared")
                continue

            outcome = "sent" if verdict.outcome == "delivered" else "absent"
            r_stage.pass_on(key)
            if verdict.flag:
                r_stage.flag(key, verdict.flag)
            if outcome == "sent":
                state.delivered_keys.add(key)
            state.rows.append({
                "key": key, "basis": row.basis, "outcome": outcome,
                "evidenceKind": verdict.evidence.kind if verdict.evidence else None,
                "evidenceSource": verdict.evidence.source if verdict.evidence else None,
            })

        if attio is not None:
            try:
                attio_enrollments = attio.query("campaign_enrollments")
            except AttioError:
                attio_enrollments = []
        else:
            attio_enrollments = []
        snapshot_tables = quarantine.read_snapshot_tables(
            state.restore_source_zip or state.snapshot.zip_path, ("enrollments",))
        missing, _present = evidence.gap_orders(
            attio_enrollments, snapshot_tables["enrollments"], window_start_ms=window_start_ms)
        # `gap_orders` matches by person id alone (evidence.py's own
        # documented limitation -- no reliable campaign join in the
        # fixture data), but a LEDGER row's identity is a separate
        # concern: a person with two LinkedIn campaign enrollments dated
        # in the gap (two campaigns, or a re-enrollment) is two distinct
        # orders, and `Ledger.arrive` raises on the same id arriving twice
        # (review finding). The row id now carries the campaign and
        # enrolled date -- the two facts that actually distinguish one
        # order from another -- with the loop index appended as a final,
        # unconditional tie-breaker so a genuine data duplicate (same
        # person, same campaign, same date) still can never collide.
        for i, order in enumerate(missing):
            gap_id = f"{order.person_id}#{order.campaign}#{order.enrolled_date}#{i}"
            g_stage.arrive(gap_id)
            g_stage.stop(gap_id, "restore:order_missing_from_snapshot")
            state.gap_orders.append({"personId": order.person_id, "campaign": order.campaign,
                                      "enrolledDate": order.enrolled_date})

        if not state.delivered_keys:
            stage.stop("step-4", "restore:gap_had_no_sends")
            return
        stage.pass_on("step-4")


def _ms_to_date(ms: int) -> str:
    return datetime.fromtimestamp(ms / 1000, tz=timezone.utc).strftime("%Y-%m-%d")


# ---------------------------------------------------------------------- step 5

def step5_no_resume(state: RunState) -> None:
    """PRD 3.7 step 5: quarantined work is not resumed by a clock or by
    anything but a human review. Re-reads the TARGET's own live state
    rather than trusting a marker this same rehearsal set moments earlier
    in step 2 (review finding: checking only that self-set marker cannot
    fail on any real regression) -- `control:status` is asked again, and a
    resume is caught by `paused` no longer being true, exactly the signal
    `control:resume` would have flipped."""
    stage = state.ledger.stage("restore_steps")
    stage.arrive("step-5")
    with _step_timer(state, "step-5"):
        marker = run_npx(state.runner, ["convex", "env", "get", "ENGINE_RESTORED_FROM_SNAPSHOT",
                                         "--deployment", TARGET_DEPLOYMENT_SELECTOR])
        status_result = run_npx(state.runner, ["convex", "run", "control:status",
                                                 f'{{"now":{_now_ms()}}}', "--deployment", TARGET_DEPLOYMENT_SELECTOR])
        status = _parse_json_stdout(status_result.stdout)
        g = (status.get("global") or {})
        if not marker.stdout.strip() or g.get("paused") is not True:
            stage.stop("step-5", "restore:resumed_before_review")
            raise RestoreFailure("restore:resumed_before_review",
                                  "control:resume was called (or the restore marker was lost) "
                                  "before human review of the quarantine")
        stage.pass_on("step-5")


# ---------------------------------------------------------------------- step 6

def step6_regenerate(state: RunState) -> None:
    stage = state.ledger.stage("restore_steps")
    stage.arrive("step-6")
    regen_stage = state.ledger.stage("regenerate")
    transform = state.transform
    with _step_timer(state, "step-6"):
        # Eligibility is read at redraw time, not trusted from step 2's
        # read: step 4's `poll:run` runs in between and may move a seat
        # (with only placeholder credentials on the target, its provider
        # reads fail), and `drawDayForSeat` decides on the seat as it is now.
        fresh = _parse_json_stdout(run_npx(state.runner, [
            "convex", "run", "control:status", f'{{"now":{_now_ms()}}}',
            "--deployment", TARGET_DEPLOYMENT_SELECTOR]).stdout).get("seats")
        if isinstance(fresh, list) and fresh:
            state.target_seats = fresh
        # `plan:redrawDay`'s `seatId` is `v.id("seats")` -- the Convex DOC
        # id (`control:status`'s own `_id`), never the human `seatId`
        # string (`statusSeatValidator.seatId: v.string()`) -- and
        # `dayPlans.seatId` in the schema is the same doc id, which is what
        # `future_work_regenerated` groups by below. The old code used the
        # human string for both, so every redraw was rejected by the
        # validator and every seat then read "missing" against a `dayPlans`
        # table it could never match (review finding).
        seat_ids = [s["_id"] for s in state.target_seats]
        local_dates = {s["_id"]: s.get("localDate") for s in state.target_seats
                       if s.get("localDate")}
        # `plan:redrawDay` (via `drawDayForSeat`) draws NO plan at all for a
        # seat that is halted, retired, provisioning, operator-paused or
        # Unipile-locked (plan.ts eligibility check) -- `control:status`'s
        # `localDate` is a required field, so every seat has one regardless
        # of eligibility, and `future_work_regenerated` cannot read
        # ineligibility off `local_dates` alone (review finding). Read it
        # here, off the same fields `drawDayForSeat` itself gates on.
        ineligible_seat_ids = {
            s["_id"] for s in state.target_seats
            if s.get("governState") in ("provisioning", "halted", "retired")
            or s.get("paused") is True
            or s.get("isLocked") is True
        }
        for seat_id, local_date in local_dates.items():
            redraw_result = run_npx(state.runner, ["convex", "run", "plan:redrawDay", json.dumps({
                "seatId": seat_id, "localDate": local_date, "reason": "govern:kill_switch_global",
            }), "--deployment", TARGET_DEPLOYMENT_SELECTOR])
            if redraw_result.returncode != 0:
                stage.stop("step-6", "restore:redraw_failed")
                raise RestoreFailure("restore:redraw_failed", f"plan:redrawDay was rejected for seat {seat_id}")

        export_result = run_npx(state.runner, ["convex", "export", "--deployment", TARGET_DEPLOYMENT_SELECTOR,
                                                 "--path", state.workdir.verify2_zip])
        if export_result.returncode != 0:
            stage.stop("step-6", "restore:verify_export_failed")
            raise RestoreFailure("restore:verify_export_failed",
                                  "verification export of the target failed")
        after = quarantine.read_snapshot_tables(state.workdir.verify2_zip, _SNAPSHOT_TABLES)

        # `plan:redrawDay` only ever expires open slots belonging to the
        # ONE `(seat, localDate)` plan it redraws for that seat -- an open
        # slot from an earlier local date on the same seat is untouched by
        # it and correctly stays `open` (review finding: requiring every
        # snapshot-open slot everywhere to read `expired` failed a restore
        # that replayed nothing). Scope the "must be expired" half of the
        # proof to exactly the slots whose SNAPSHOT plan matches the
        # seat's CURRENT `localDate` -- the plan actually being redrawn.
        snapshot_slots_and_plans = quarantine.read_snapshot_tables(
            state.restore_source_zip or state.snapshot.zip_path, ("slots", "dayPlans"))
        snapshot_plan_local_date = {p["_id"]: p.get("localDate")
                                     for p in snapshot_slots_and_plans["dayPlans"]}
        must_expire_slot_ids = {
            row["_id"] for row in snapshot_slots_and_plans["slots"]
            if row.get("state") == "open"
            and snapshot_plan_local_date.get(row.get("planId")) == local_dates.get(row.get("seatId"))
        }

        replay_violations = proofs.no_snapshot_slot_replayed(
            after, open_slot_ids=transform.open_slot_ids_in_snapshot,
            import_done_ms=state.import_done_ms, must_expire_slot_ids=must_expire_slot_ids)
        draw_result = proofs.future_work_regenerated(
            after, snapshot_plan_ids=transform.plan_ids_in_snapshot, seat_ids=seat_ids,
            local_dates=local_dates, import_done_ms=state.import_done_ms,
            ineligible_seat_ids=ineligible_seat_ids)
        send_violations = proofs.no_second_send(
            after, state.delivered_keys, import_done_ms=state.import_done_ms)

        state.proofs["no_snapshot_slot_replayed"] = {
            "ok": not replay_violations,
            "detail": "; ".join(replay_violations) or (
                f"{len(must_expire_slot_ids)} snapshot-open slot(s) in today's plan read expired, never "
                f"consumed; no slot consumed after the import")}
        state.proofs["future_work_regenerated"] = {"ok": all(v == "drawn" or v == "ineligible"
                                                               for v in draw_result.values()),
                                                     "detail": json.dumps(draw_result)}
        state.proofs["no_second_send"] = {
            "ok": not send_violations,
            "detail": "; ".join(send_violations) or (
                f"{len(state.delivered_keys)} delivered step(s), each with exactly one sent outbox row; "
                f"no machine send reserved or claimed after the import")}

        for seat_id in seat_ids:
            regen_stage.arrive(seat_id)
            outcome = draw_result.get(seat_id, "missing")
            if outcome == "drawn":
                regen_stage.pass_on(seat_id)
            elif outcome == "ineligible":
                regen_stage.stop(seat_id, "restore:seat_not_eligible_for_draw")
            else:
                regen_stage.stop(seat_id, "restore:redraw_failed")

        if send_violations:
            stage.stop("step-6", "restore:second_send_detected")
            raise RestoreFailure("restore:second_send_detected", "a second send was detected")
        if replay_violations:
            stage.stop("step-6", "restore:snapshot_slot_replayed")
            raise RestoreFailure("restore:snapshot_slot_replayed", "a snapshot slot was replayed")
        if any(v == "missing" for v in draw_result.values()):
            stage.stop("step-6", "restore:redraw_failed")
            raise RestoreFailure("restore:redraw_failed", "future work was not regenerated for every seat")
        stage.pass_on("step-6")


# ---------------------------------------------------------------------- step 7

def step7_never_run(state: RunState) -> None:
    stage = state.ledger.stage("restore_steps")
    stage.arrive("step-7")
    stage.stop("step-7", "restore:step7_not_run_by_rule")
    state.step_seconds["step-7"] = 0.0


# ------------------------------------------------------------ target evidence

def _record_target_evidence(state: RunState) -> None:
    """What the target's own function log says ran, from the local
    backend's log sink: every function execution by name, and the
    `born_paused` proof -- nothing executed before step 0 armed `control`
    paused + dryRun."""
    target = state.runner.backends.get(TARGET_DEPLOYMENT_SELECTOR) \
        if hasattr(state.runner, "backends") else None
    if target is None:
        return
    executions = target.function_executions()
    by_path: dict[str, int] = {}
    for e in executions:
        by_path[e["path"]] = by_path.get(e["path"], 0) + 1
    early = [e for e in executions if state.armed_at_ms is None or (e["at"] or 0) < state.armed_at_ms]
    state.proofs["born_paused"] = {
        "ok": not early,
        "detail": (f"{len(executions)} function executions on the target, none before control was "
                   f"armed paused + dryRun" if not early else
                   f"{len(early)} executions before control was armed: "
                   + ", ".join(sorted({e['path'] for e in early}))),
    }
    state.target_evidence = {
        "functionExecutions": len(executions),
        "byFunction": dict(sorted(by_path.items())),
        "sendFunctionsRun": sorted(p for p in by_path if p and p.startswith("send:")),
        "functionsDigest": localtarget.functions_digest(os.path.join(target.workspace, "convex")),
    }


def _stop_backends(state: RunState) -> str:
    backends = list(state.backends)
    if not backends:
        return "no local backend was started"
    for backend in backends:
        try:
            if backend.is_running():
                backend.settle_log()
            backend.stop()
        except Exception:  # noqa: BLE001 -- teardown must reach every backend
            pass
    alive = [b.name for b in backends if b.is_running()]
    if alive:
        return f"STILL RUNNING: {', '.join(alive)} -- stop them by hand"
    return (f"{len(backends)} local backend(s) stopped; their databases, workspaces and logs were "
            f"deleted with the workdir")


# ------------------------------------------------------------------------ main

def _verdict(state: RunState, ledger_errors: list[LedgerError]) -> str:
    """'passed' iff steps 1-6 passed and step 7 stopped by rule; 'partial'
    when step 4 stopped provider_reads_skipped or gap_had_no_sends; else
    'failed'."""
    if ledger_errors:
        return "failed"
    stages = {s["name"]: s for s in state.ledger.to_dict()}
    restore_steps = stages.get("restore_steps")
    if restore_steps is None:
        return "failed"
    stopped = {row["id"]: row["reason"] for row in restore_steps["stopped"]}
    if stopped.get("step-7") != "restore:step7_not_run_by_rule":
        return "failed"
    partial_ok = stopped.get("step-4") in ("restore:provider_reads_skipped", "restore:gap_had_no_sends")
    for step in ("step-1", "step-2", "step-3", "step-5", "step-6"):
        if step in stopped:
            return "failed"
    if "step-4" in stopped and not partial_ok:
        return "failed"
    return "partial" if "step-4" in stopped else "passed"


class _FixtureAttio:
    """The gap fixture's `linkedin_activities` rows, served in `Attio.query`'s
    own shape. With `--gap-fixture` the rehearsal never calls Attio at all:
    the synthetic people exist nowhere else, and the run makes no network
    call."""

    def __init__(self, activities: list[dict]):
        self._activities = activities

    def query(self, obj: str, filter: dict | None = None, limit: int = 500) -> list[dict]:
        return list(self._activities) if obj == "linkedin_activities" else []


def _attio_for(state: "RunState") -> "Attio | _FixtureAttio | None":
    if state.args.gap_fixture:
        return _FixtureAttio(state.gap.attio_activities if state.gap else [])
    return _make_attio(state.env_dict)


def _make_attio(env_dict: dict[str, str]) -> "Attio | None":
    key = env_dict.get("ATTIO_API_KEY") or os.environ.get("ATTIO_API_KEY")
    if not key:
        return None
    try:
        return Attio(api_key=key, dry_run=True)
    except AttioError:
        return None


def main(argv: list[str] | None = None) -> int:
    argv = sys.argv[1:] if argv is None else argv
    try:
        args = parse_args(argv)
    except RestoreRefusal as exc:
        print(f"REFUSED [{exc.reason}]: {exc}", file=sys.stderr)
        return exc.exit_code

    try:
        with open(ENV_LOCAL_PATH) as f:
            env_local_text = f.read()
    except OSError:
        env_local_text = ""
    try:
        with open(ENV_PATH) as f:
            dotenv_text = f.read()
    except OSError:
        dotenv_text = ""

    try:
        backup_dir, snapshot = check_refusals(args, env_local_text, dotenv_text)
    except RestoreRefusal as exc:
        print(f"REFUSED [{exc.reason}]: {exc}", file=sys.stderr)
        return exc.exit_code

    if args.plan:
        print_plan(args)
        return 0

    runner = RUNNER_FACTORY()
    started_iso = now_iso()
    ledger = Ledger("linkedin", vocabulary=RESTORE_REASONS, flag_vocabulary=RESTORE_FLAGS)
    state = RunState(args=args, runner=runner, ledger=ledger, started_monotonic=time.monotonic())
    state.env_local_baseline = sha256_file(ENV_LOCAL_PATH) if os.path.exists(ENV_LOCAL_PATH) else ""
    ledger_errors: list[LedgerError] = []
    exit_code = 0
    verdict = "failed"

    try:
        state.snapshot = snapshot
        state.snapshot_export_started_at_ms = snapshot.meta.get("exportStartedAtMs")
        state.workdir = make_workdir(backup_dir)

        # `target.env` is written by step 0 once the local backend is up
        # (`write_target_env`); without `--create-target` no backend is
        # registered and every target call fails closed in `Runner`.
        if args.live == LIVE_STANDIN:
            step0_live_standin(state)
        if args.create_target:
            step0_create_target(state)

        state.env_dict = load_env_file(ENV_PATH)
        state.now_ms = _now_ms()

        step1_live_status(state)
        step2_restore(state)
        step3_verify_quarantine(state)
        step4_reconcile(state, _attio_for(state))
        step5_no_resume(state)
        step6_regenerate(state)
        state.recovered_monotonic = time.monotonic()
        step7_never_run(state)

        verdict = _verdict(state, ledger_errors)
        exit_code = 0
    except RestoreRefusal as exc:
        print(f"REFUSED [{exc.reason}]: {exc}", file=sys.stderr)
        exit_code = exc.exit_code
        verdict = "failed"
    except RestoreFailure as exc:
        print(f"FAILED [{exc.reason}]: {exc}", file=sys.stderr)
        exit_code = 1
        verdict = "failed"
    except LedgerError as exc:
        ledger_errors.append(exc)
        exit_code = 1
        verdict = "failed"
    except Exception as exc:  # noqa: BLE001 -- see docstring below
        # Review finding: several real exception shapes escape the three
        # specific clauses above -- `quarantine.QuarantineError`,
        # `zipfile.BadZipFile`, a `KeyError` on a malformed row's `_id`,
        # and an `AttributeError` from a status answer whose own
        # `"global"` key is explicitly `null` (a valid `control:status`
        # return) -- each of which used to skip `write_report` entirely,
        # breaking "the report is written even when a stage does not
        # balance" (tools/CLAUDE.md). This is the last-resort catch that
        # rule needs: never a substitute for handling a KNOWN failure mode
        # with its own reason code above, only a backstop so an unknown
        # one still leaves a report and a non-zero exit instead of a bare
        # traceback and nothing on disk.
        print(f"UNEXPECTED [{type(exc).__name__}]: {exc}", file=sys.stderr)
        exit_code = 1
        verdict = "failed"
    finally:
        # Stop first, then read the target's function log: the backend
        # writes its log sink lazily, and a read while it runs misses the
        # last calls.
        teardown = _stop_backends(state)
        _record_target_evidence(state)
        teardown_workdir(state.workdir)

    ended_iso = now_iso()
    total_seconds = round(time.monotonic() - state.started_monotonic, 3)
    # Recovery ends when step 6 has regenerated future work; teardown is not
    # recovery. The live stand-in is rehearsal scaffolding (a real restore
    # already has a live deployment), so its setup is not recovery time
    # either.
    recovered_at = state.recovered_monotonic or time.monotonic()
    rehearsal_setup_seconds = state.step_seconds.get("live-standin", 0.0)
    rto_seconds = round(recovered_at - state.started_monotonic - rehearsal_setup_seconds, 3)
    extra = {
        "verdict": verdict,
        "target": args.target,
        "targetExpiresAt": state.target_expires_at,
        "live": args.live,
        "snapshotId": args.snapshot_id,
        "snapshotExportStartedAt": (
            datetime.fromtimestamp(state.snapshot_export_started_at_ms / 1000, tz=timezone.utc)
            .strftime("%Y-%m-%dT%H:%M:%SZ") if state.snapshot_export_started_at_ms else None
        ),
        "livePausedAt": state.live_paused_at_ms,
        "restoreStartedAt": started_iso,
        "importDoneAt": state.import_done_ms,
        "gapHours": (
            round((state.now_ms - state.snapshot_export_started_at_ms) / 3_600_000, 2)
            if state.snapshot_export_started_at_ms and state.now_ms else None
        ),
        "controlInSnapshot": state.transform.control_in_snapshot if state.transform else None,
        "controlAfterReapply": state.control_after_reapply,
        "proofs": state.proofs,
        "rtoSeconds": rto_seconds,
        "rtoMeasures": ("wall clock from the driver's start to the end of step 6, including step 0 "
                        "(starting the isolated target); excludes the live stand-in's setup and teardown"),
        "totalSeconds": total_seconds,
        "rehearsalSetupSeconds": rehearsal_setup_seconds,
        "stepSeconds": state.step_seconds,
        "rows": state.rows,
        "gapOrders": state.gap_orders,
        "teardown": teardown,
        "gapCohort": state.gap.cohort if state.gap else [],
        "targetEvidence": state.target_evidence,
        "openIssues": state.open_issues,
    }

    path, report = write_report(
        tool="linkedin", label="wpu13-restore-rehearsal", applied=not args.plan,
        ledger=ledger, started=started_iso, ended=ended_iso,
        extra=extra, ledger_errors=ledger_errors or None,
    )
    print(f"ledger balanced: {report['balanced']}")
    print(f"verdict: {verdict}")
    if not report["balanced"]:
        exit_code = 1
    return exit_code


if __name__ == "__main__":
    raise SystemExit(main())
