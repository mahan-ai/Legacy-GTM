"""Tests for WPU13 U3's restore rehearsal driver. No network. `Runner` is
always `ScriptedRunner` below (via `RUNNER_FACTORY`), so no real `npx` call
is ever made — every response is scripted by argv prefix (+ deployment).
Real U1 (`backup.py`) and U2 (`quarantine.py`, `evidence.py`, `proofs.py`,
`reasons.py`) are imported and exercised for real: only the subprocess
boundary is faked. `restore.Attio` is likewise faked (`FakeAttio` below) for
the identical reason — `step4_reconcile` calls `Attio.query()` for real the
moment `ATTIO_API_KEY` is set in the fixture `.env`, which every
`RestoreTestCase` does, so without this seam every test that reaches step 4
would make a genuine HTTPS call to Attio's live API carrying the sentinel
key as a bearer token. `backup_dir` and `HOME` both live under a per-test
temp directory. Run: `python3 -m tools.linkedin.deploy.test_restore`.
"""
from __future__ import annotations

import hashlib
import io
import json
import os
import shutil
import sys
import tempfile
import types
import unittest
import zipfile
from contextlib import redirect_stdout, redirect_stderr

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(
    os.path.abspath(__file__)))))
if REPO_ROOT not in sys.path:
    sys.path.insert(0, REPO_ROOT)

from tools.linkedin.deploy import restore  # noqa: E402
from tools.linkedin.deploy import backup  # noqa: E402
from tools.ingest import report as report_mod  # noqa: E402
from tools.ingest.attio import AttioError  # noqa: E402

SENTINEL_UNIPILE = "SENTINEL-UNIPILE-KEY-DO-NOT-LEAK"
SENTINEL_SLACK = "SENTINEL-SLACK-DO-NOT-LEAK"
SENTINEL_ATTIO = "SENTINEL-ATTIO-DO-NOT-LEAK"

# Per-test Attio response registry; cleared in `RestoreTestCase.setUp`'s
# cleanup so one test's fixture data can never leak into the next.
FAKE_ATTIO_RESPONSES: dict[str, list[dict]] = {}


class FakeAttio:
    """Stand-in for `tools.ingest.attio.Attio`: makes no network call, ever.
    `query(obj)` answers whatever this test registered in
    `FAKE_ATTIO_RESPONSES[obj]`, or `[]` for an object nothing registered —
    the same "nothing found" shape a real empty query returns."""

    def __init__(self, api_key: str | None = None, dry_run: bool = True) -> None:
        if not api_key:
            raise AttioError("ATTIO_API_KEY is not set")
        self.dry_run = dry_run

    def query(self, obj: str, filter: dict | None = None, limit: int = 500) -> list[dict]:
        return list(FAKE_ATTIO_RESPONSES.get(obj, []))


# ------------------------------------------------------------------- fixtures

def write_table_zip(path: str, tables: dict[str, list[dict]]) -> None:
    """The same `<table>/documents.jsonl` shape a real Convex export uses,
    and `quarantine.read_snapshot_tables`/`write_quarantined_snapshot` read."""
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as z:
        for table, rows in tables.items():
            body = "".join(json.dumps(r, separators=(",", ":")) + "\n" for r in rows)
            z.writestr(f"{table}/documents.jsonl", body)


def make_backup_snapshot(backup_dir: str, tables: dict[str, list[dict]],
                          export_started_at_ms: int = 1_700_000_000_000) -> str:
    """Writes a real snapshot zip + `.meta.json` sidecar into `backup_dir`,
    the same shape `backup.list_snapshots`/`find_snapshot` read, and returns
    the `snap-xxxxxxxxxxxx` id `--snapshot-id` should be given."""
    stem = "2026-W01-fixture-target"
    zip_path = os.path.join(backup_dir, f"{stem}.zip")
    write_table_zip(zip_path, tables)
    sha = hashlib.sha256()
    with open(zip_path, "rb") as f:
        sha.update(f.read())
    sha_hex = sha.hexdigest()
    meta = {"schemaVersion": 1, "exportStartedAtMs": export_started_at_ms, "sha256": sha_hex}
    with open(os.path.join(backup_dir, f"{stem}.meta.json"), "w") as f:
        json.dump(meta, f)
    return backup.snapshot_id(sha_hex)


EMPTY_TABLES = {"enrollments": [], "outbox": [], "control": [], "slots": [], "dayPlans": []}

# One IN_FLIGHT invite, resolved by a provider read in step 4.
HAPPY_SNAPSHOT_TABLES = {
    "enrollments": [
        {"_id": "enr1", "_creationTime": 1, "enrollmentId": "campA#p1", "seatId": "seat1",
         "personId": "p1", "campaignId": "campA", "state": "invite_sending",
         "nextStepId": "invite", "nextDueAt": None, "withdrawDueAt": None},
    ],
    "outbox": [
        {"_id": "obx1", "actionKey": "campA#p1#invite", "seatId": "seat1", "state": "claimed",
         "attemptId": "att-1", "claimedAt": 1_700_000_000_100},
    ],
    "control": [
        {"_id": "ctl1", "scope": "global", "paused": False, "dryRun": False,
         "engagedBy": "someone-else", "engagedAt": 1_700_000_000_000},
    ],
    "slots": [
        {"_id": "slotA", "seatId": "seat1", "planId": "planA", "state": "open", "at": 1},
    ],
    "dayPlans": [
        {"_id": "planA", "seatId": "seat1", "localDate": "2024-01-01", "drawnAt": 1,
         "superseded": False},
    ],
}

# Post-import, pre-reconcile: matches step 2's re-applied control and the
# quarantine `write_quarantined_snapshot` would have produced.
HAPPY_VERIFY1_TABLES = {
    "enrollments": [
        {"_id": "enr1", "enrollmentId": "campA#p1", "state": "invite_sending",
         "quarantineState": "quarantined", "quarantineReason": "sequence:restore_quarantine",
         "quarantinedAt": 1_700_003_600_000},
    ],
    "outbox": [
        {"_id": "obx1", "actionKey": "campA#p1#invite", "state": "quarantined",
         "noRetry": True, "attemptId": "att-1"},
    ],
}

# Post-reconcile + post-regenerate: the one quarantined step was delivered
# (provider read), the snapshot's open slot is expired-not-replayed, and a
# fresh day plan (not the snapshot's) was drawn.
def happy_verify2_tables():
    return {
        "enrollments": [
            {"_id": "enr1", "enrollmentId": "campA#p1", "state": "invite_sent",
             "quarantineState": "quarantined", "quarantineReason": "sequence:restore_quarantine"},
        ],
        "outbox": [
            {"_id": "obx1", "actionKey": "campA#p1#invite", "state": "sent",
             "attemptId": "restore-poll-1"},
        ],
        "actionEvents": [],
        "slots": [
            {"_id": "slotA", "state": "expired", "consumedAt": None},
        ],
        "dayPlans": [
            {"_id": "planA", "seatId": "seat1", "localDate": "2024-01-01", "drawnAt": 1,
             "superseded": True},
            {"_id": "planB", "seatId": "seat1", "localDate": "2024-01-02",
             "drawnAt": 9_999_999_999_999, "superseded": False},
        ],
    }


LIVE_STATUS_PAUSED = json.dumps({
    "global": {"paused": True, "dryRun": False, "engagedAt": 1_700_003_500_000,
               "engagedBy": "someone"},
    "seats": [{"seatId": "seat1", "openSlots": 0, "activeAttemptId": None,
               "localDate": "2024-01-02"}],
})

TARGET_STATUS_REAPPLIED = json.dumps({
    "global": {"paused": True, "dryRun": True, "engagedBy": "luka", "engagedAt": 9_999_999_999_999},
    "seats": [],
})

TARGET_STATUS_REAPPLIED_WITH_SEAT = json.dumps({
    "global": {"paused": True, "dryRun": True, "engagedBy": "luka", "engagedAt": 9_999_999_999_999},
    # `_id` is the Convex doc id `plan:redrawDay`'s `seatId` arg and
    # `dayPlans.seatId` both actually key on -- distinct from the human
    # `seatId` string in the real engine, but given the same value here so
    # every fixture `dayPlans`/`slots` row keyed on the string "seat1"
    # stays valid without also duplicating a separate doc-id space.
    "seats": [{"_id": "seat1", "seatId": "seat1", "openSlots": 0, "activeAttemptId": None,
               "localDate": "2024-01-02"}],
})


class ScriptedRunner:
    """Fake `Runner`. `on()` rules are matched in registration order by argv
    prefix and (optionally) the `--deployment` value; `export` calls
    additionally WRITE a real zip at the `--path` argument, from
    `export_tables[<basename without .zip>]` when present."""

    def __init__(self):
        self.calls: list[tuple[list[str], str | None]] = []
        self._rules: list[tuple[tuple, str | None, object]] = []
        self.export_tables: dict[str, dict] = {}

    def on(self, prefix: tuple[str, ...], *, deployment: str | None = None,
           stdout: str = "", returncode: int = 0):
        self._rules.append((prefix, deployment,
                             types.SimpleNamespace(stdout=stdout, stderr="", returncode=returncode)))
        return self

    def run(self, argv, *, env_file=None):
        self.calls.append((list(argv), env_file))
        if argv[:2] == ["convex", "export"] and "--path" in argv:
            path = argv[argv.index("--path") + 1]
            key = os.path.splitext(os.path.basename(path))[0]
            tables = self.export_tables.get(key, self.export_tables.get("default", {}))
            write_table_zip(path, tables)
        dep = argv[argv.index("--deployment") + 1] if "--deployment" in argv else None
        for prefix, want_dep, result in self._rules:
            if tuple(argv[:len(prefix)]) != prefix:
                continue
            if want_dep is not None and dep != want_dep:
                continue
            return result
        return types.SimpleNamespace(stdout="", stderr="", returncode=0)


class RestoreTestCase(unittest.TestCase):
    TARGET = "wpu13-restore-20260924"
    # The real `--deployment` value every call against the isolated target
    # carries on the wire (review finding fix): Convex's own `--deployment`
    # flag has no way to address an arbitrarily-named local backend by
    # `--target`'s own string, only the literal word `local`. `TARGET`
    # itself stays the `--target` CLI argument's value and the isolation
    # marker/report label; `TARGET_DEPLOYMENT` is what routing rules below
    # match `--deployment` against.
    TARGET_DEPLOYMENT = restore.TARGET_DEPLOYMENT_SELECTOR
    LIVE = "fine-ladybug-452-live"
    ENV_LOCAL_DEPLOYMENT = "some-other-dev-deployment"

    snapshot_tables = EMPTY_TABLES

    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="wpu13-restore-test-")
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)

        self.backup_dir = os.path.join(self.tmp, "backups")
        os.makedirs(self.backup_dir)
        self._orig_backup_dir_env = os.environ.get(backup.BACKUP_DIR_ENV)
        os.environ[backup.BACKUP_DIR_ENV] = self.backup_dir
        self.addCleanup(self._restore_backup_env)

        self.snapshot_id = make_backup_snapshot(self.backup_dir, self.snapshot_tables)

        env_local = os.path.join(self.tmp, ".env.local")
        with open(env_local, "w") as f:
            f.write(f"CONVEX_DEPLOYMENT=dev:{self.ENV_LOCAL_DEPLOYMENT} # team: nairon\n")
        dotenv = os.path.join(self.tmp, ".env")
        with open(dotenv, "w") as f:
            f.write(f"UNIPILE_DSN=https://example.unipile.test\n"
                     f"UNIPILE_API_KEY={SENTINEL_UNIPILE}\n"
                     f"SLACK_WEBHOOK_URL={SENTINEL_SLACK}\n"
                     f"ATTIO_API_KEY={SENTINEL_ATTIO}\n")
        self._dotenv_path = dotenv
        self._env_local_path = env_local

        self._orig_env_local, self._orig_env = restore.ENV_LOCAL_PATH, restore.ENV_PATH
        restore.ENV_LOCAL_PATH, restore.ENV_PATH = env_local, dotenv
        self.addCleanup(self._restore_paths)

        self._orig_runs_dir = report_mod.RUNS_DIR
        report_mod.RUNS_DIR = os.path.join(self.tmp, "runs-root")
        self.addCleanup(setattr, report_mod, "RUNS_DIR", self._orig_runs_dir)

        self.runner = ScriptedRunner()
        self.runner.on(("convex", "run", "control:status"), deployment=self.LIVE,
                        stdout=LIVE_STATUS_PAUSED)
        self.runner.on(("convex", "env", "get", "ENGINE_RESTORE_TARGET"), deployment=self.TARGET_DEPLOYMENT,
                        stdout="wpu13")
        self.runner.on(("convex", "data", "seats"), deployment=self.TARGET_DEPLOYMENT, stdout="")
        self.runner.on(("convex", "run", "control:status"), deployment=self.TARGET_DEPLOYMENT,
                        stdout=TARGET_STATUS_REAPPLIED)
        self.runner.on(("convex", "env", "get", "UNIPILE_API_KEY"), deployment=self.TARGET_DEPLOYMENT,
                        stdout=_UNIPILE_PLACEHOLDER_ECHO)
        self.runner.on(("convex", "env", "get", "ENGINE_RESTORED_FROM_SNAPSHOT"),
                        deployment=self.TARGET_DEPLOYMENT, stdout="2026-09-24T00:00:00Z")
        # `reconcile:selectQuarantined`'s own `returns` is `v.array(...)` --
        # a bare JSON array, never a `{"rows": [...]}` envelope -- and each
        # row's human `<campaignId>#<personId>` string lands under
        # `enrollmentKey`, not `enrollmentId` (that's the Convex doc id).
        self.runner.on(("convex", "run", "reconcile:selectQuarantined"), deployment=self.TARGET_DEPLOYMENT,
                        stdout=json.dumps([]))

        self._orig_factory = restore.RUNNER_FACTORY
        restore.RUNNER_FACTORY = lambda: self.runner
        self.addCleanup(setattr, restore, "RUNNER_FACTORY", self._orig_factory)

        self._orig_attio_cls = restore.Attio
        restore.Attio = FakeAttio
        self.addCleanup(setattr, restore, "Attio", self._orig_attio_cls)
        FAKE_ATTIO_RESPONSES.clear()
        self.addCleanup(FAKE_ATTIO_RESPONSES.clear)

    def _report(self) -> dict:
        """Reads back the one report this test's run wrote."""
        runs_root = os.path.join(report_mod.RUNS_DIR, "linkedin")
        names = os.listdir(runs_root)
        with open(os.path.join(runs_root, names[0])) as f:
            return json.load(f)

    def _stopped(self, report: dict, stage_name: str) -> dict[str, str]:
        for stage in report["stages"]:
            if stage["name"] == stage_name:
                return {row["id"]: row["reason"] for row in stage["stopped"]}
        return {}

    def _restore_backup_env(self):
        if self._orig_backup_dir_env is None:
            os.environ.pop(backup.BACKUP_DIR_ENV, None)
        else:
            os.environ[backup.BACKUP_DIR_ENV] = self._orig_backup_dir_env

    def _restore_paths(self):
        restore.ENV_LOCAL_PATH, restore.ENV_PATH = self._orig_env_local, self._orig_env

    def base_argv(self, **overrides):
        args = dict(target=self.TARGET, live=self.LIVE, **{"snapshot-id": self.snapshot_id},
                    by="luka")
        args.update({k.replace("_", "-"): v for k, v in overrides.items()})
        argv = []
        for k, v in args.items():
            if v is None:
                continue
            argv += [f"--{k}", str(v)]
        return argv

    def run_main(self, extra=(), **overrides):
        argv = self.base_argv(**overrides) + list(extra)
        out, err = io.StringIO(), io.StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            code = restore.main(argv)
        return code, out.getvalue(), err.getvalue()


# `UNIPILE_API_KEY` env-get is asserted against the minted placeholder's
# hash — the placeholder is random per run, so this handler recomputes the
# actual value that was just set via the recorded calls, rather than a
# fixed string. Patched onto ScriptedRunner instances in `setUp`'s
# `control:status`-adjacent rule list by having `run()` special-case it.
def _unipile_placeholder_lookup(runner: ScriptedRunner) -> str:
    for argv, _ in reversed(runner.calls):
        if argv[:4] == ["convex", "env", "set", "UNIPILE_API_KEY"]:
            return argv[4]
    return ""


_UNIPILE_PLACEHOLDER_ECHO = "__COMPUTED__"


def _patch_unipile_echo(runner: ScriptedRunner) -> None:
    original_run = runner.run

    def run(argv, *, env_file=None):
        if (argv[:4] == ["convex", "env", "get", "UNIPILE_API_KEY"]
                and "--deployment" in argv):
            runner.calls.append((list(argv), env_file))
            return types.SimpleNamespace(stdout=_unipile_placeholder_lookup(runner),
                                          stderr="", returncode=0)
        return original_run(argv, env_file=env_file)

    runner.run = run


# ----------------------------------------------------------------- refusals

class RunLevelRefusals(RestoreTestCase):
    def test_by_agent_refused(self):
        code, out, err = self.run_main(["--run"], by="agent")
        self.assertEqual(code, 64)
        self.assertEqual(self.runner.calls, [])

    def test_by_empty_refused(self):
        code, _, _ = self.run_main(["--run"], by="")
        self.assertEqual(code, 64)
        self.assertEqual(self.runner.calls, [])

    def test_target_is_dev_refused(self):
        code, _, err = self.run_main(["--run"], target=restore.DEV_DEPLOYMENT)
        self.assertEqual(code, 2)
        self.assertIn("restore:target_is_dev", err)
        self.assertEqual(self.runner.calls, [])

    def test_target_is_env_local_refused(self):
        code, _, err = self.run_main(["--run"], target=self.ENV_LOCAL_DEPLOYMENT)
        self.assertEqual(code, 2)
        self.assertIn("restore:target_is_env_local", err)
        self.assertEqual(self.runner.calls, [])

    def test_target_is_prod_word_refused(self):
        code, _, err = self.run_main(["--run"], target="prod")
        self.assertEqual(code, 2)
        self.assertIn("restore:target_is_prod", err)
        self.assertEqual(self.runner.calls, [])

    def test_live_is_prod_prefixed_refused(self):
        code, _, err = self.run_main(["--run"], live="project:team|proj")
        self.assertEqual(code, 2)
        self.assertIn("restore:target_is_prod", err)
        self.assertEqual(self.runner.calls, [])

    def test_prod_deploy_key_in_dotenv_refused(self):
        with open(self._dotenv_path, "a") as f:
            f.write("CONVEX_DEPLOY_KEY=prod:something\n")
        code, _, err = self.run_main(["--run"])
        self.assertEqual(code, 2)
        self.assertIn("restore:target_is_prod", err)
        self.assertEqual(self.runner.calls, [])

    def test_target_equals_live_refused(self):
        code, _, err = self.run_main(["--run"], target="same-one", live="same-one")
        self.assertEqual(code, 2)
        self.assertEqual(self.runner.calls, [])

    def test_unknown_snapshot_refused(self):
        code, _, err = self.run_main(["--run"], snapshot_id="snap-does-not-exist")
        self.assertEqual(code, 2)
        self.assertIn("restore:snapshot_not_found", err)
        self.assertEqual(self.runner.calls, [])


class PlanMode(RestoreTestCase):
    def test_plan_makes_zero_calls_and_exits_0(self):
        code, out, err = self.run_main(["--plan"])
        self.assertEqual(code, 0)
        self.assertEqual(self.runner.calls, [])
        self.assertIn("<not shown>", out)

    def test_default_is_plan(self):
        code, out, err = self.run_main([])
        self.assertEqual(code, 0)
        self.assertEqual(self.runner.calls, [])


class UsageAcceptance(RestoreTestCase):
    def test_usage_error_exits_64(self):
        out, err = io.StringIO(), io.StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            code = restore.main([])
        self.assertEqual(code, 64)


# --------------------------------------------------------- unexpected errors

class UnexpectedExceptionStillWritesAReport(RestoreTestCase):
    """Regression lock for the review finding: several real exception
    shapes (a live `control:status` answering `{"global": null}`, a
    missing `.env`, a malformed snapshot row) used to escape `main()`'s
    three specific `except` clauses entirely, skipping `write_report` and
    breaking "the report is written even when a stage does not balance"
    (tools/CLAUDE.md). Here: `control:status` against LIVE answers a
    literal JSON `null` for `"global"` -- a valid answer per its own
    validator -- which used to raise `AttributeError` inside
    `step1_live_status` the moment `g.get(...)` ran on `None`."""

    def test_global_null_from_live_status_is_caught_and_still_reports(self):
        self.runner._rules = [r for r in self.runner._rules
                               if r[0] != ("convex", "run", "control:status") or r[1] != self.LIVE]
        self.runner.on(("convex", "run", "control:status"), deployment=self.LIVE,
                        stdout=json.dumps({"global": None, "seats": []}))
        code, out, err = self.run_main(["--run"])
        # `(status.get("global") or {})` (this fix) reads a literal `null`
        # the same as an empty object, so this no longer raises
        # `AttributeError` at all -- it correctly refuses "live not
        # paused" (exit 3), gracefully, with a real report either way.
        self.assertEqual(code, 3)
        report = self._report()
        self.assertEqual(report["report"]["verdict"], "failed")
        self.assertTrue(report["balanced"] is not None)  # a real report, not a crash

    def test_a_genuinely_unknown_exception_is_still_caught_and_reported(self):
        # A stand-in for the other escaping shapes the finding names
        # (QuarantineError, BadZipFile, a malformed row's KeyError):
        # whatever it is, main() must still write a report and exit 1
        # rather than let a bare traceback skip it.
        original_run = self.runner.run

        def run(argv, *, env_file=None):
            if argv[:3] == ["convex", "run", "control:pause"]:
                raise RuntimeError("simulated unexpected failure")
            return original_run(argv, env_file=env_file)

        self.runner.run = run
        code, out, err = self.run_main(["--run"])
        self.assertEqual(code, 1)
        self.assertIn("UNEXPECTED", err)
        self.assertIn("RuntimeError", err)
        report = self._report()
        self.assertEqual(report["report"]["verdict"], "failed")


# --------------------------------------------------------------- live status

class LiveStatus(RestoreTestCase):
    def test_live_not_paused_exits_3_prints_human_command_no_write(self):
        self.runner._rules = [r for r in self.runner._rules
                               if r[0] != ("convex", "run", "control:status") or r[1] != self.LIVE]
        self.runner.on(("convex", "run", "control:status"), deployment=self.LIVE,
                        stdout=json.dumps({"global": {"paused": False}, "seats": []}))
        code, out, err = self.run_main(["--run"])
        self.assertEqual(code, 3)
        self.assertIn("control:pause", out)
        self.assertIn(f"--deployment {self.LIVE}", out)
        for argv, _ in self.runner.calls:
            self.assertEqual(argv[:3], ["convex", "run", "control:status"])

    def test_attempt_in_flight_clears_within_wait_then_proceeds(self):
        class FakeClock:
            def __init__(self):
                self.t = 0.0

            def monotonic(self):
                return self.t

            def sleep(self, seconds):
                self.t += seconds

        clock = FakeClock()
        orig_monotonic, orig_sleep = restore.time.monotonic, restore.time.sleep
        restore.time.monotonic, restore.time.sleep = clock.monotonic, clock.sleep
        self.addCleanup(lambda: setattr(restore.time, "monotonic", orig_monotonic))
        self.addCleanup(lambda: setattr(restore.time, "sleep", orig_sleep))

        responses = [
            json.dumps({"global": {"paused": True, "engagedAt": 1},
                        "seats": [{"seatId": "s1", "openSlots": 0, "activeAttemptId": "att-1",
                                   "localDate": "2024-01-02"}]}),
            json.dumps({"global": {"paused": True, "engagedAt": 1},
                        "seats": [{"seatId": "s1", "openSlots": 0, "activeAttemptId": None,
                                   "localDate": "2024-01-02"}]}),
        ]
        state = {"n": 0}
        self.runner._rules = [r for r in self.runner._rules
                               if r[0] != ("convex", "run", "control:status") or r[1] != self.LIVE]
        original_run = self.runner.run

        def run(argv, *, env_file=None):
            if argv[:3] == ["convex", "run", "control:status"] and self.LIVE in argv:
                self.runner.calls.append((list(argv), env_file))
                idx = min(state["n"], len(responses) - 1)
                state["n"] += 1
                return types.SimpleNamespace(stdout=responses[idx], stderr="", returncode=0)
            return original_run(argv, env_file=env_file)

        self.runner.run = run
        code, out, err = self.run_main(["--run"])
        self.assertNotIn("restore:live_not_paused", err)
        self.assertNotIn("restore:live_attempt_in_flight", err)

    def test_attempt_never_clears_exits_3(self):
        class FakeClock:
            def __init__(self):
                self.t = 0.0

            def monotonic(self):
                return self.t

            def sleep(self, seconds):
                self.t += seconds

        clock = FakeClock()
        restore.time.monotonic, restore.time.sleep = clock.monotonic, clock.sleep
        import time as real_time
        self.addCleanup(lambda: setattr(restore.time, "monotonic", real_time.monotonic))
        self.addCleanup(lambda: setattr(restore.time, "sleep", real_time.sleep))

        self.runner._rules = [r for r in self.runner._rules
                               if r[0] != ("convex", "run", "control:status") or r[1] != self.LIVE]
        self.runner.on(("convex", "run", "control:status"), deployment=self.LIVE,
                        stdout=json.dumps({
                            "global": {"paused": True, "engagedAt": 1},
                            "seats": [{"seatId": "s1", "openSlots": 0,
                                       "activeAttemptId": "att-stuck", "localDate": "2024-01-02"}],
                        }))
        code, out, err = self.run_main(["--run"])
        self.assertEqual(code, 3)
        self.assertIn("restore:live_attempt_in_flight", err)


# --------------------------------------------------------------- isolation

class Isolation(RestoreTestCase):
    def test_marker_missing_no_import(self):
        self.runner._rules = [r for r in self.runner._rules
                               if r[0] != ("convex", "env", "get", "ENGINE_RESTORE_TARGET")]
        self.runner.on(("convex", "env", "get", "ENGINE_RESTORE_TARGET"), deployment=self.TARGET_DEPLOYMENT,
                        stdout="")
        code, out, err = self.run_main(["--run"])
        self.assertEqual(code, 1)
        self.assertIn("restore:target_not_isolated", err)
        self.assertFalse(any(a[:2] == ["convex", "import"] for a, _ in self.runner.calls))

    def test_seats_present_no_import(self):
        self.runner._rules = [r for r in self.runner._rules
                               if r[0] != ("convex", "data", "seats")]
        self.runner.on(("convex", "data", "seats"), deployment=self.TARGET_DEPLOYMENT,
                        stdout='{"seatId":"s1"}\n')
        code, out, err = self.run_main(["--run"])
        self.assertEqual(code, 1)
        self.assertIn("restore:target_not_isolated", err)
        self.assertFalse(any(a[:2] == ["convex", "import"] for a, _ in self.runner.calls))


# ------------------------------------------------------------ create-target

class CreateTarget(RestoreTestCase):
    """decisions.md 2026-09-24 17:14: the isolated target is a LOCAL Convex
    backend, named outright by `--target` -- unlike a cloud
    `deployment create`, there is no server-minted name to swap in, and
    `write_target_env` always names the same deployment `step0_create_target`
    just started."""

    def test_create_target_starts_local_backend_before_isolation_check(self):
        _patch_unipile_echo(self.runner)

        captured: dict[str, str | None] = {}
        original_run = self.runner.run

        def run(argv, *, env_file=None):
            if argv[:2] == ["convex", "dev"] and "--env-file" in argv:
                path = argv[argv.index("--env-file") + 1]
                captured["deployment"] = restore.load_env_file(path).get("CONVEX_DEPLOYMENT")
            return original_run(argv, env_file=env_file)

        self.runner.run = run
        code, out, err = self.run_main(["--run", "--create-target"])
        self.assertEqual(code, 0, err)
        # the code push always targets `local:<--target>` -- step 0 never
        # mints a different name to swap in.
        self.assertEqual(captured.get("deployment"), f"local:{self.TARGET}")

        argvs = [a for a, _ in self.runner.calls]

        def first_index(pred):
            return next((i for i, a in enumerate(argvs) if pred(a)), None)

        local_backend_idx = first_index(lambda a: a[:3] == ["convex", "dev", "--once"]
                                         and "--env-file" in a)
        isolation_marker_idx = first_index(
            lambda a: a[:2] == ["convex", "env"] and a[2] == "get"
            and a[3] == "ENGINE_RESTORE_TARGET")
        self.assertIsNotNone(local_backend_idx)
        self.assertLess(local_backend_idx, isolation_marker_idx)
        # no expiration concept for a local backend, and no dashboard to
        # delete anything in.
        report = self._report()
        self.assertIsNone(report["report"]["targetExpiresAt"])
        self.assertIn("local backend", report["report"]["teardown"])

    def test_local_backend_start_failure_is_ledgered_not_just_raised(self):
        # Regression lock for the review finding: a step-0 failure used to
        # raise before any `restore_steps` row for it ever existed, so the
        # committed report showed no stopped row and no reason for why the
        # run died. `step0_create_target` now arrives/stops "step-0" like
        # every other step.
        self.runner.on(("convex", "dev", "--once"), returncode=1)
        code, out, err = self.run_main(["--run", "--create-target"])
        self.assertEqual(code, 1)
        self.assertIn("restore:import_failed", err)
        report = self._report()
        self.assertEqual(self._stopped(report, "restore_steps").get("step-0"),
                          "restore:import_failed")
        self.assertEqual(report["report"]["verdict"], "failed")


# ----------------------------------------------------------------- call order

class CallOrder(RestoreTestCase):
    def test_call_order_and_argv_safety(self):
        _patch_unipile_echo(self.runner)
        code, out, err = self.run_main(["--run"])
        argvs = [a for a, _ in self.runner.calls]

        def first_index(pred):
            return next((i for i, a in enumerate(argvs) if pred(a)), None)

        env_set_idxs = [i for i, a in enumerate(argvs) if a[:3] == ["convex", "env", "set"]
                         and a[3] in ("UNIPILE_API_KEY", "UNIPILE_WEBHOOK_SECRET",
                                      "ENGINE_FACADE_KEY", "SLACK_WEBHOOK_URL",
                                      "ATTIO_API_KEY", "UNIPILE_DSN")
                         and self.TARGET_DEPLOYMENT in a]
        self.assertEqual(len(env_set_idxs), 6)
        dev_once_idx = first_index(lambda a: a[:2] == ["convex", "dev"])
        import_idx = first_index(lambda a: a[:2] == ["convex", "import"])
        pause_idx = first_index(lambda a: a[:3] == ["convex", "run", "control:pause"])
        dry_run_idx = first_index(lambda a: a[:3] == ["convex", "run", "control:setDryRun"])
        marker_idx = first_index(lambda a: a[:4] == ["convex", "env", "set",
                                                       "ENGINE_RESTORED_FROM_SNAPSHOT"])
        poll_idx = first_index(lambda a: a[:3] == ["convex", "run", "poll:run"])

        self.assertLess(max(env_set_idxs), dev_once_idx)
        self.assertLess(dev_once_idx, import_idx)
        self.assertLess(import_idx, pause_idx)
        self.assertLess(pause_idx, dry_run_idx)
        self.assertLess(dry_run_idx, marker_idx)
        self.assertIsNone(poll_idx)  # no --reconcile-key: poll:run never called

        for a, env_file in self.runner.calls:
            self.assertTrue("--deployment" in a or "--env-file" in a, a)
            self.assertNotIn("--select", a)
            self.assertNotIn("--prod", a)
            self.assertNotIn("deploy", a)
            self.assertFalse(any("control:resume" in str(x) for x in a), a)

        live_calls = [a for a, _ in self.runner.calls if self.LIVE in a and a[:2] == ["convex", "run"]]
        for a in live_calls:
            self.assertEqual(a[2], "control:status")


class ReconcileKeyFlag(RestoreTestCase):
    def test_without_reconcile_key_stops_provider_reads_skipped_partial(self):
        _patch_unipile_echo(self.runner)
        code, out, err = self.run_main(["--run"])
        self.assertEqual(code, 0)
        self.assertIn("partial", out)
        self.assertFalse(any(a[:3] == ["convex", "run", "poll:run"] for a, _ in self.runner.calls))

    def test_with_reconcile_key_never_sets_the_real_unipile_key(self):
        # decisions.md 2026-09-24 17:14 (OI-3, answered "no"): the target
        # NEVER holds the real Unipile key, with or without
        # --reconcile-key. `poll:run` still runs (PRD 5.5's reconcilePass,
        # the engine's own code path), but only with the placeholder
        # already in place from step 2 -- there is no real-key round trip
        # left to swap in and back out.
        _patch_unipile_echo(self.runner)
        real_key = restore.load_env_file(self._dotenv_path)["UNIPILE_API_KEY"]
        code, out, err = self.run_main(["--run", "--reconcile-key"])
        self.assertEqual(code, 0, err)
        set_calls = [a for a, _ in self.runner.calls
                     if a[:4] == ["convex", "env", "set", "UNIPILE_API_KEY"] and self.TARGET_DEPLOYMENT in a]
        self.assertEqual(len(set_calls), 1)  # step 2's one placeholder set, never a second
        self.assertNotEqual(set_calls[0][4], real_key)
        self.assertFalse(any("--from-file" in a for a, _ in self.runner.calls))
        self.assertTrue(any(a[:3] == ["convex", "run", "poll:run"] for a, _ in self.runner.calls))


class FakeUnipileGapDelivery(RestoreTestCase):
    """OI-1 (decisions.md 2026-09-24 17:14): the "gap" is simulated via a
    FakeUnipile fixture, never a live Unipile call. A row the fixture names
    is recorded delivered, with the `reconcile:delivered_provider_read`
    flag `reasons.py` already reserves for exactly this evidence kind."""

    snapshot_tables = HAPPY_SNAPSHOT_TABLES

    def setUp(self):
        super().setUp()
        _patch_unipile_echo(self.runner)
        self.runner.export_tables["verify-1"] = HAPPY_VERIFY1_TABLES
        self.runner.export_tables["verify-2"] = happy_verify2_tables()
        self.runner._rules = [r for r in self.runner._rules
                               if r[0] != ("convex", "run", "control:status") or r[1] != self.TARGET_DEPLOYMENT]
        self.runner.on(("convex", "run", "control:status"), deployment=self.TARGET_DEPLOYMENT,
                        stdout=TARGET_STATUS_REAPPLIED_WITH_SEAT)
        self.runner._rules = [r for r in self.runner._rules
                               if r[0] != ("convex", "run", "reconcile:selectQuarantined")]
        self.runner.on(("convex", "run", "reconcile:selectQuarantined"), deployment=self.TARGET_DEPLOYMENT,
                        stdout=json.dumps([{
                            "enrollmentId": "enr1", "enrollmentKey": "campA#p1",
                            "dueSteps": [{"stepId": "invite", "text": ""}],
                        }]))
        self.runner.on(("convex", "run", "reconcile:applyQuarantineResolution"), deployment=self.TARGET_DEPLOYMENT,
                        stdout=json.dumps({"state": "delivered", "stepCleared": True,
                                            "enrollmentCleared": True, "stop": None}))

        fixture_path = os.path.join(self.tmp, "fake_gap_deliveries.json")
        with open(fixture_path, "w") as f:
            json.dump([{"enrollmentKey": "campA#p1", "stepId": "invite",
                        "externalId": "fake-ext-1", "observedAtMs": 1_700_000_500_000}], f)
        os.environ[restore.FAKE_UNIPILE_PATH_ENV] = fixture_path
        self.addCleanup(os.environ.pop, restore.FAKE_UNIPILE_PATH_ENV, None)

    def test_fixture_delivery_clears_the_row_with_provider_read_flag(self):
        code, out, err = self.run_main(["--run", "--reconcile-key"])
        self.assertEqual(code, 0, err)
        report = self._report()
        self.assertEqual(report["report"]["verdict"], "passed")
        rows = report["report"]["rows"]
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["key"], "campA#p1#invite")
        self.assertEqual(rows[0]["outcome"], "sent")
        self.assertEqual(rows[0]["evidenceKind"], "provider_read")
        for stage in report["stages"]:
            if stage["name"] == "reconcile":
                flags = {f["id"]: f["reason"] for f in stage["flags"]}
                self.assertEqual(flags.get("campA#p1#invite"), "reconcile:delivered_provider_read")
        # never a real network call, never the real key -- the fixture is
        # local, checked-in, and read via a plain file open.
        self.assertNotIn(SENTINEL_UNIPILE, out + err)


# --------------------------------------------------------------- env-local guard

class EnvLocalGuard(RestoreTestCase):
    def test_env_local_changed_mid_run_stops(self):
        _patch_unipile_echo(self.runner)
        original_run = self.runner.run
        state = {"n": 0}

        def run(argv, *, env_file=None):
            state["n"] += 1
            if state["n"] == 2:
                with open(self._env_local_path, "a") as f:
                    f.write("# tampered\n")
            return original_run(argv, env_file=env_file)

        self.runner.run = run
        code, out, err = self.run_main(["--run"])
        self.assertEqual(code, 1)
        self.assertIn("restore:env_local_changed", err)


# ------------------------------------------------------------------ secrecy

class Secrecy(RestoreTestCase):
    def test_sentinels_and_backup_dir_never_appear(self):
        _patch_unipile_echo(self.runner)
        code, out, err = self.run_main(["--run"])
        combined = out + err
        for sentinel in (SENTINEL_UNIPILE, SENTINEL_SLACK, SENTINEL_ATTIO, self.backup_dir):
            self.assertNotIn(sentinel, combined)

        runs_root = os.path.join(report_mod.RUNS_DIR, "linkedin")
        if os.path.isdir(runs_root):
            for name in os.listdir(runs_root):
                with open(os.path.join(runs_root, name)) as f:
                    text = f.read()
                for sentinel in (SENTINEL_UNIPILE, SENTINEL_SLACK, SENTINEL_ATTIO, self.backup_dir):
                    self.assertNotIn(sentinel, text)


# ------------------------------------------------------------------ workdir

class WorkdirCleanup(RestoreTestCase):
    def test_removed_on_success(self):
        _patch_unipile_echo(self.runner)
        self.run_main(["--run"])
        self.assertEqual([e for e in os.listdir(self.backup_dir) if e.startswith(".rehearsal-")], [])

    def test_removed_on_exception(self):
        self.runner._rules = [r for r in self.runner._rules
                               if r[0] != ("convex", "env", "get", "ENGINE_RESTORE_TARGET")]
        self.runner.on(("convex", "env", "get", "ENGINE_RESTORE_TARGET"), deployment=self.TARGET_DEPLOYMENT,
                        stdout="")
        code, _, _ = self.run_main(["--run"])
        self.assertEqual(code, 1)
        self.assertEqual([e for e in os.listdir(self.backup_dir) if e.startswith(".rehearsal-")], [])


# --------------------------------------------------------------- happy path

class HappyPathAndProofs(RestoreTestCase):
    snapshot_tables = HAPPY_SNAPSHOT_TABLES

    def setUp(self):
        super().setUp()
        _patch_unipile_echo(self.runner)
        self.runner.export_tables["verify-1"] = HAPPY_VERIFY1_TABLES
        self.runner.export_tables["verify-2"] = happy_verify2_tables()
        self.runner._rules = [r for r in self.runner._rules
                               if r[0] != ("convex", "run", "control:status") or r[1] != self.TARGET_DEPLOYMENT]
        self.runner.on(("convex", "run", "control:status"), deployment=self.TARGET_DEPLOYMENT,
                        stdout=TARGET_STATUS_REAPPLIED_WITH_SEAT)

        # campA#p1's invite is genuinely delivered: `reconcile:selectQuarantined`
        # still names it (a row's absence from that read is never delivery
        # evidence any more -- review finding), and a real Attio
        # `linkedin_activities` row (D2) is what actually clears it.
        # `applyQuarantineResolution`'s response must say `enrollmentCleared:
        # true`, or the row now holds regardless of the verdict (review
        # finding: the old code never looked at this field at all).
        self.runner._rules = [r for r in self.runner._rules
                               if r[0] != ("convex", "run", "reconcile:selectQuarantined")]
        self.runner.on(("convex", "run", "reconcile:selectQuarantined"), deployment=self.TARGET_DEPLOYMENT,
                        stdout=json.dumps([{
                            "enrollmentId": "enr1", "enrollmentKey": "campA#p1",
                            "dueSteps": [{"stepId": "invite", "expectedAt": 1_700_000_000_050,
                                          "text": ""}],
                        }]))
        self.runner.on(("convex", "run", "reconcile:applyQuarantineResolution"), deployment=self.TARGET_DEPLOYMENT,
                        stdout=json.dumps({"state": "delivered", "stepCleared": True,
                                            "enrollmentCleared": True, "stop": None}))
        FAKE_ATTIO_RESPONSES["linkedin_activities"] = [{
            "id": {"workspace_id": "ws1", "object_id": "obj-linkedin-activities", "record_id": "rec1"},
            "values": {
                "lead": [{"target_object": "people", "target_record_id": "p1"}],
                "event_type": [{"option": {"id": "opt1", "title": "connection_request_sent"}}],
                "occurred_at": [{"value": "2023-11-14T22:15:23.456Z"}],
                "content": [],
                "provider_event_id": [{"value": "aeid-1"}],
            },
        }]

    def test_balanced_report_verdict_passed_rto_positive(self):
        code, out, err = self.run_main(["--run", "--reconcile-key"])
        self.assertEqual(code, 0, err)
        self.assertIn("passed", out)
        runs_root = os.path.join(report_mod.RUNS_DIR, "linkedin")
        names = os.listdir(runs_root)
        self.assertEqual(len(names), 1)
        with open(os.path.join(runs_root, names[0])) as f:
            report = json.load(f)
        self.assertTrue(report["balanced"])
        self.assertGreater(report["report"]["rtoSeconds"], 0)
        self.assertEqual(report["report"]["verdict"], "passed")

    def test_second_send_detected(self):
        bad = happy_verify2_tables()
        bad["outbox"].append({"_id": "obx2", "actionKey": "campA#p1#invite", "state": "sent",
                               "attemptId": "restore-poll-2"})
        self.runner.export_tables["verify-2"] = bad
        code, out, err = self.run_main(["--run", "--reconcile-key"])
        self.assertEqual(code, 1)
        self.assertIn("restore:second_send_detected", err)

    def test_snapshot_slot_replayed(self):
        bad = happy_verify2_tables()
        bad["slots"] = [{"_id": "slotA", "state": "consumed", "consumedAt": 9_999_999_999_998}]
        self.runner.export_tables["verify-2"] = bad
        code, out, err = self.run_main(["--run", "--reconcile-key"])
        self.assertEqual(code, 1)
        self.assertIn("restore:snapshot_slot_replayed", err)


# ------------------------------------------------------- reason-code coverage
#
# Every remaining `restore:*` reason with no test above: step 2's
# import-failure and control-not-reapplied branches, step 3's mismatch,
# step 4's gap-had-no-sends and its gap-orders sibling, step 5's marker
# check, and step 6's ineligible-seat / no-fresh-plan branches. Each test
# below drives exactly one branch and asserts the one reason it must
# produce, per this package's own "each fixture row lands in exactly one
# bucket with the expected reason" rule.

class Step2ImportFailed(RestoreTestCase):
    def test_import_failed(self):
        self.runner.on(("convex", "import"), deployment=self.TARGET_DEPLOYMENT, returncode=1)
        code, out, err = self.run_main(["--run"])
        self.assertEqual(code, 1)
        self.assertIn("restore:import_failed", err)
        self.assertFalse(any(a[:3] == ["convex", "run", "control:pause"] for a, _ in self.runner.calls))


class Step2ControlKeyNotReapplied(RestoreTestCase):
    def test_unipile_key_not_placeholder_stops_control_not_reapplied(self):
        # No _patch_unipile_echo(): the scripted UNIPILE_API_KEY read-back
        # stays the literal "__COMPUTED__" stub, which can never hash-equal
        # the real per-run placeholder step 2 just set -- proving the read-
        # back check itself, independent of the four control:status fields
        # `proofs.control_reapplied` also checks (next test).
        code, out, err = self.run_main(["--run"])
        self.assertEqual(code, 1)
        self.assertIn("restore:control_not_reapplied", err)


class Step2ControlFieldsNotReapplied(RestoreTestCase):
    def test_dry_run_not_set_stops_control_not_reapplied(self):
        _patch_unipile_echo(self.runner)
        self.runner._rules = [r for r in self.runner._rules
                               if r[0] != ("convex", "run", "control:status") or r[1] != self.TARGET_DEPLOYMENT]
        self.runner.on(("convex", "run", "control:status"), deployment=self.TARGET_DEPLOYMENT,
                        stdout=json.dumps({"global": {"paused": True, "dryRun": False,
                                                       "engagedBy": "luka",
                                                       "engagedAt": 9_999_999_999_999},
                                            "seats": []}))
        code, out, err = self.run_main(["--run"])
        self.assertEqual(code, 1)
        self.assertIn("restore:control_not_reapplied", err)


class Step3QuarantineMismatch(RestoreTestCase):
    snapshot_tables = HAPPY_SNAPSHOT_TABLES

    def test_verify_export_disagrees_with_the_transform(self):
        _patch_unipile_echo(self.runner)
        # verify-1 shows campA#p1 NOT actually quarantined on the target,
        # even though write_quarantined_snapshot chose to quarantine it.
        self.runner.export_tables["verify-1"] = {
            "enrollments": [{"_id": "enr1", "enrollmentId": "campA#p1", "state": "invite_sending"}],
            "outbox": [{"_id": "obx1", "actionKey": "campA#p1#invite", "state": "claimed"}],
        }
        code, out, err = self.run_main(["--run"])
        self.assertEqual(code, 1)
        self.assertIn("restore:quarantine_mismatch", err)


class Step4GapHadNoSends(RestoreTestCase):
    snapshot_tables = HAPPY_SNAPSHOT_TABLES

    def setUp(self):
        super().setUp()
        _patch_unipile_echo(self.runner)
        self.runner.export_tables["verify-1"] = HAPPY_VERIFY1_TABLES
        self.runner.export_tables["verify-2"] = happy_verify2_tables()
        self.runner._rules = [r for r in self.runner._rules
                               if r[0] != ("convex", "run", "control:status") or r[1] != self.TARGET_DEPLOYMENT]
        self.runner.on(("convex", "run", "control:status"), deployment=self.TARGET_DEPLOYMENT,
                        stdout=TARGET_STATUS_REAPPLIED_WITH_SEAT)
        # reconcile:selectQuarantined says campA#p1 is STILL quarantined (no
        # provider-read delivery), and there is no Attio activity, no daily
        # ledger stop and no due-after-pause fact anywhere -> classify_step
        # must hold, never guess absent -> delivered_keys stays empty.
        self.runner._rules = [r for r in self.runner._rules
                               if r[0] != ("convex", "run", "reconcile:selectQuarantined")]
        self.runner.on(("convex", "run", "reconcile:selectQuarantined"), deployment=self.TARGET_DEPLOYMENT,
                        stdout=json.dumps([{"enrollmentId": "enr1", "enrollmentKey": "campA#p1"}]))

    def test_nothing_delivered_stops_gap_had_no_sends_and_holds_the_row(self):
        code, out, err = self.run_main(["--run", "--reconcile-key"])
        self.assertEqual(code, 0, err)
        self.assertIn("partial", out)
        report = self._report()
        self.assertEqual(self._stopped(report, "restore_steps").get("step-4"),
                          "restore:gap_had_no_sends")
        self.assertEqual(self._stopped(report, "reconcile").get("campA#p1#invite"),
                          "restore:held_needs_human")
        self.assertEqual(report["report"]["verdict"], "partial")


class Step4GapOrders(RestoreTestCase):
    snapshot_tables = HAPPY_SNAPSHOT_TABLES

    def setUp(self):
        super().setUp()
        _patch_unipile_echo(self.runner)
        self.runner.export_tables["verify-1"] = HAPPY_VERIFY1_TABLES
        self.runner.export_tables["verify-2"] = happy_verify2_tables()
        self.runner._rules = [r for r in self.runner._rules
                               if r[0] != ("convex", "run", "control:status") or r[1] != self.TARGET_DEPLOYMENT]
        self.runner.on(("convex", "run", "control:status"), deployment=self.TARGET_DEPLOYMENT,
                        stdout=TARGET_STATUS_REAPPLIED_WITH_SEAT)

    def test_attio_enrollment_absent_from_snapshot_is_reported_never_written(self):
        # Real Attio record shape (Attio.query()'s own return): reference
        # attributes carry `target_record_id`, a select's value sits under
        # `option.title`, and there is no flat `person_id`/`campaign_id`.
        FAKE_ATTIO_RESPONSES["campaign_enrollments"] = [
            {"id": {"workspace_id": "ws1", "object_id": "obj-campaign-enrollments", "record_id": "ceX"},
             "values": {
                 "person": [{"target_object": "people", "target_record_id": "p_new"}],
                 "campaign_name": [{"value": "campX"}],
                 "channel": [{"option": {"id": "copt1", "title": "LinkedIn"}}],
                 "enrolled_date": [{"value": "2023-11-14"}],
             }},
        ]
        code, out, err = self.run_main(["--run", "--reconcile-key"])
        self.assertEqual(code, 0, err)
        report = self._report()
        self.assertEqual(self._stopped(report, "gap_orders").get("p_new#campX#2023-11-14#0"),
                          "restore:order_missing_from_snapshot")
        self.assertEqual(report["report"]["gapOrders"],
                          [{"personId": "p_new", "campaign": "campX", "enrolledDate": "2023-11-14"}])
        # "reported, nothing written" (reasons.py's own definition): no
        # write of any kind names this person.
        self.assertFalse(any("p_new" in str(a) for a, _ in self.runner.calls))

    def test_two_gap_orders_for_the_same_person_never_crash_the_ledger(self):
        # Regression lock (review finding): `gap_orders` matches by person
        # id alone, but two DISTINCT orders for that same person (two
        # campaigns, or a re-enrollment) must not collapse into one
        # `Ledger.arrive` call -- that used to raise "row ... arrived
        # twice" and fail the whole run.
        FAKE_ATTIO_RESPONSES["campaign_enrollments"] = [
            {"id": {"workspace_id": "ws1", "object_id": "obj-campaign-enrollments", "record_id": "ceX"},
             "values": {
                 "person": [{"target_object": "people", "target_record_id": "p_dup"}],
                 "campaign_name": [{"value": "campX"}],
                 "channel": [{"option": {"id": "copt1", "title": "LinkedIn"}}],
                 "enrolled_date": [{"value": "2023-11-14"}],
             }},
            {"id": {"workspace_id": "ws1", "object_id": "obj-campaign-enrollments", "record_id": "ceY"},
             "values": {
                 "person": [{"target_object": "people", "target_record_id": "p_dup"}],
                 "campaign_name": [{"value": "campY"}],
                 "channel": [{"option": {"id": "copt1", "title": "LinkedIn"}}],
                 "enrolled_date": [{"value": "2023-11-15"}],
             }},
        ]
        code, out, err = self.run_main(["--run", "--reconcile-key"])
        self.assertEqual(code, 0, err)
        report = self._report()
        stopped = self._stopped(report, "gap_orders")
        self.assertEqual(stopped.get("p_dup#campX#2023-11-14#0"), "restore:order_missing_from_snapshot")
        self.assertEqual(stopped.get("p_dup#campY#2023-11-15#1"), "restore:order_missing_from_snapshot")
        self.assertEqual(
            sorted(report["report"]["gapOrders"], key=lambda r: r["campaign"]),
            [{"personId": "p_dup", "campaign": "campX", "enrolledDate": "2023-11-14"},
             {"personId": "p_dup", "campaign": "campY", "enrolledDate": "2023-11-15"}],
        )


class Step4AbsentFromSelectHoldsNeverDelivers(RestoreTestCase):
    """Regression lock for the review finding (round two F7 again): a row
    missing from a FRESH `reconcile:selectQuarantined` read is never
    treated as delivered -- it can be a malformed/non-array CLI response,
    per-state pagination truncating a real quarantined row out before the
    quarantine filter runs, or a state change on the target, and
    `applyQuarantineResolution` (the only verb that can really clear a
    restore quarantine) has not run yet at this point. Even a real,
    matching Attio activity must not rescue it -- the row is held before
    evidence is ever consulted."""

    snapshot_tables = HAPPY_SNAPSHOT_TABLES

    def setUp(self):
        super().setUp()
        _patch_unipile_echo(self.runner)
        self.runner.export_tables["verify-1"] = HAPPY_VERIFY1_TABLES
        self.runner.export_tables["verify-2"] = happy_verify2_tables()
        self.runner._rules = [r for r in self.runner._rules
                               if r[0] != ("convex", "run", "control:status") or r[1] != self.TARGET_DEPLOYMENT]
        self.runner.on(("convex", "run", "control:status"), deployment=self.TARGET_DEPLOYMENT,
                        stdout=TARGET_STATUS_REAPPLIED_WITH_SEAT)
        # Default `reconcile:selectQuarantined` rule (set in RestoreTestCase)
        # returns an empty array -- campA#p1 is absent from it.
        FAKE_ATTIO_RESPONSES["linkedin_activities"] = [{
            "id": {"workspace_id": "ws1", "object_id": "obj-linkedin-activities", "record_id": "rec1"},
            "values": {
                "lead": [{"target_object": "people", "target_record_id": "p1"}],
                "event_type": [{"option": {"id": "opt1", "title": "connection_request_sent"}}],
                "occurred_at": [{"value": "2023-11-14T22:15:23.456Z"}],
                "content": [],
                "provider_event_id": [{"value": "aeid-1"}],
            },
        }]

    def test_absent_row_is_held_not_delivered_even_with_matching_attio_evidence(self):
        code, out, err = self.run_main(["--run", "--reconcile-key"])
        self.assertEqual(code, 0, err)
        report = self._report()
        self.assertEqual(self._stopped(report, "reconcile").get("campA#p1#invite"),
                          "restore:held_needs_human")
        self.assertEqual(self._stopped(report, "restore_steps").get("step-4"),
                          "restore:gap_had_no_sends")
        # A held row is now KEPT in the committed report, not dropped (fix
        # for the review finding: the engine's own document loses the
        # row's pre-hold position, so this report is the one place a human
        # resolving `needs_human` can still see it).
        rows = report["report"]["rows"]
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["key"], "campA#p1#invite")
        self.assertEqual(rows[0]["outcome"], "held")
        # A hold verdict is written to the engine, never only this
        # rehearsal's own ledger.
        hold_calls = [a for a, _ in self.runner.calls
                      if a[:3] == ["convex", "run", "reconcile:applyQuarantineResolution"]
                      and json.loads(a[3]).get("outcome") == "hold"]
        self.assertEqual(len(hold_calls), 1)


class Step3VerifyExportFailed(RestoreTestCase):
    """Regression lock for the review finding: an unchecked verification
    export exit code let a raised exception (e.g. a corrupt/missing zip)
    escape every `except` clause in `main()`, skipping `write_report`
    entirely -- the ledger law's "a report is written even when a stage
    does not balance" holds only if the failure is ever caught."""

    snapshot_tables = HAPPY_SNAPSHOT_TABLES

    def test_export_failure_is_a_clean_failure_with_a_report(self):
        _patch_unipile_echo(self.runner)
        self.runner.on(("convex", "export"), deployment=self.TARGET_DEPLOYMENT, returncode=1)
        code, out, err = self.run_main(["--run"])
        self.assertEqual(code, 1)
        self.assertIn("restore:verify_export_failed", err)
        report = self._report()  # would raise (KeyError/FileNotFoundError) if no report was written
        self.assertEqual(report["report"]["verdict"], "failed")
        self.assertEqual(self._stopped(report, "restore_steps").get("step-3"),
                          "restore:verify_export_failed")


class Step5ResumedBeforeReview(RestoreTestCase):
    """Regression lock for the review finding: step 5 used to check only a
    marker this same rehearsal set moments earlier in step 2, which cannot
    fail on any real regression, and its one failure path used a step-6
    reason code. Step 5 now re-reads the target's own live `control:status`
    and fails under its own reason either way."""

    snapshot_tables = HAPPY_SNAPSHOT_TABLES

    def test_marker_not_set_stops_resumed_before_review(self):
        _patch_unipile_echo(self.runner)
        self.runner.export_tables["verify-1"] = HAPPY_VERIFY1_TABLES
        self.runner._rules = [r for r in self.runner._rules
                               if r[0] != ("convex", "env", "get", "ENGINE_RESTORED_FROM_SNAPSHOT")]
        self.runner.on(("convex", "env", "get", "ENGINE_RESTORED_FROM_SNAPSHOT"),
                        deployment=self.TARGET_DEPLOYMENT, stdout="")
        code, out, err = self.run_main(["--run", "--reconcile-key"])
        self.assertEqual(code, 1)
        self.assertIn("restore:resumed_before_review", err)
        self.assertFalse(any(a[:2] == ["convex", "run"] and "plan:redrawDay" in a
                              for a, _ in self.runner.calls))

    def test_control_resumed_stops_resumed_before_review(self):
        # The marker is still set (step 2 ran fine); a `control:resume`
        # between step 2 and step 5 is what this proof exists to catch, and
        # the old marker-only check could never see it at all.
        _patch_unipile_echo(self.runner)
        self.runner.export_tables["verify-1"] = HAPPY_VERIFY1_TABLES
        self.runner._rules = [r for r in self.runner._rules
                               if r[0] != ("convex", "run", "control:status") or r[1] != self.TARGET_DEPLOYMENT]
        status_calls = {"n": 0}
        original_run = self.runner.run

        def run(argv, *, env_file=None):
            if argv[:3] == ["convex", "run", "control:status"] and self.TARGET_DEPLOYMENT in argv:
                status_calls["n"] += 1
                # step 2's own confirm-read stays reapplied; step 5's later
                # read (the one after it) reflects a resume in between.
                stdout = (TARGET_STATUS_REAPPLIED_WITH_SEAT if status_calls["n"] <= 1
                          else json.dumps({"global": {"paused": False, "dryRun": True,
                                                       "engagedBy": "luka",
                                                       "engagedAt": 9_999_999_999_999},
                                            "seats": [{"_id": "seat1", "seatId": "seat1",
                                                       "openSlots": 0, "activeAttemptId": None,
                                                       "localDate": "2024-01-02"}]}))
                self.runner.calls.append((list(argv), env_file))
                return types.SimpleNamespace(stdout=stdout, stderr="", returncode=0)
            return original_run(argv, env_file=env_file)

        self.runner.run = run
        code, out, err = self.run_main(["--run", "--reconcile-key"])
        self.assertEqual(code, 1)
        self.assertIn("restore:resumed_before_review", err)


class Step6SeatIneligibleAndNoFreshPlan(RestoreTestCase):
    snapshot_tables = HAPPY_SNAPSHOT_TABLES

    TWO_SEAT_STATUS = json.dumps({
        "global": {"paused": True, "dryRun": True, "engagedBy": "luka",
                   "engagedAt": 9_999_999_999_999},
        "seats": [
            {"_id": "seat1", "seatId": "seat1", "openSlots": 0, "activeAttemptId": None,
             "localDate": "2024-01-02"},
            {"_id": "seat2", "seatId": "seat2", "openSlots": 0,
             "activeAttemptId": None},  # no localDate: provisioning
        ],
    })

    def setUp(self):
        super().setUp()
        _patch_unipile_echo(self.runner)
        self.runner.export_tables["verify-1"] = HAPPY_VERIFY1_TABLES
        self.runner.export_tables["verify-2"] = happy_verify2_tables()
        self.runner._rules = [r for r in self.runner._rules
                               if r[0] != ("convex", "run", "control:status") or r[1] != self.TARGET_DEPLOYMENT]
        self.runner.on(("convex", "run", "control:status"), deployment=self.TARGET_DEPLOYMENT,
                        stdout=self.TWO_SEAT_STATUS)

    def test_seat_with_no_local_date_is_ineligible_seat_with_one_drawn(self):
        code, out, err = self.run_main(["--run", "--reconcile-key"])
        self.assertEqual(code, 0, err)
        report = self._report()
        regen = self._stopped(report, "regenerate")
        self.assertEqual(regen.get("seat2"), "restore:seat_not_eligible_for_draw")
        self.assertNotIn("seat1", regen)
        # step-6 itself still passes: an ineligible seat is not a failure.
        self.assertNotIn("step-6", self._stopped(report, "restore_steps"))

    def test_no_fresh_plan_for_an_eligible_seat_stops_redraw_failed(self):
        bad = happy_verify2_tables()
        bad["dayPlans"] = [
            {"_id": "planA", "seatId": "seat1", "localDate": "2024-01-01",
             "drawnAt": 1, "superseded": True},
        ]
        self.runner.export_tables["verify-2"] = bad
        code, out, err = self.run_main(["--run", "--reconcile-key"])
        self.assertEqual(code, 1)
        self.assertIn("restore:redraw_failed", err)


class Step6IneligibleByGovernStateNotJustMissingLocalDate(RestoreTestCase):
    """Regression lock for the review finding: a halted/retired/provisioning/
    seat-paused/Unipile-locked seat draws NO plan at all (`plan.ts`'s
    `drawDayForSeat`), but `control:status`'s `localDate` is a required
    field, so every seat carries one regardless of eligibility -- reading
    eligibility off `local_dates` alone can never fire and an ineligible
    seat used to read `missing` (a hard failure) instead of `ineligible`."""

    snapshot_tables = HAPPY_SNAPSHOT_TABLES

    HALTED_SEAT_STATUS = json.dumps({
        "global": {"paused": True, "dryRun": True, "engagedBy": "luka",
                   "engagedAt": 9_999_999_999_999},
        "seats": [
            {"_id": "seat1", "seatId": "seat1", "openSlots": 0, "activeAttemptId": None,
             "localDate": "2024-01-02", "governState": "halted"},
        ],
    })

    def setUp(self):
        super().setUp()
        _patch_unipile_echo(self.runner)
        self.runner.export_tables["verify-1"] = HAPPY_VERIFY1_TABLES
        bad = happy_verify2_tables()
        bad["dayPlans"] = []  # a halted seat draws nothing at all
        self.runner.export_tables["verify-2"] = bad
        self.runner._rules = [r for r in self.runner._rules
                               if r[0] != ("convex", "run", "control:status") or r[1] != self.TARGET_DEPLOYMENT]
        self.runner.on(("convex", "run", "control:status"), deployment=self.TARGET_DEPLOYMENT,
                        stdout=self.HALTED_SEAT_STATUS)

    def test_halted_seat_with_a_local_date_reads_ineligible_not_missing(self):
        code, out, err = self.run_main(["--run", "--reconcile-key"])
        self.assertEqual(code, 0, err)
        report = self._report()
        regen = self._stopped(report, "regenerate")
        self.assertEqual(regen.get("seat1"), "restore:seat_not_eligible_for_draw")
        self.assertNotIn("step-6", self._stopped(report, "restore_steps"))


if __name__ == "__main__":
    unittest.main()
