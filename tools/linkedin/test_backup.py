"""
`python3 -m tools.linkedin.test_backup` — the house self-test style used by
`test_daily.py` / `test_reasons.py`: plain asserts, a `main()` that counts
checks and exits non-zero on failure, no pytest, no network anywhere.

Drives the REAL `backup.sh` end to end via `subprocess`, against a
throwaway "mini repo" (the same fixture shape `test_deploy.sh`'s own
`$MINI` uses, for the identical reason): `backup.py` resolves its `ROOT`
from its own file location, so the only way to point it at a fixture
`.env.local`/`.env` — with sentinel secrets we can safely assert never
leak — without ever touching the real repo's own `.env`/`.env.local` is to
run a copy of the whole small dependency chain (`backup.sh`, `backup.py`,
`smoke.py`, both `reasons.py` files, `tools/ingest/ledger.py` and
`report.py`, plus the `__init__.py`s that make them importable) inside a
tempdir. `npx` itself is stubbed — a tiny script placed first on `PATH`
that writes a real zip (with a `seats`/`messages` table shape and a
sentinel message body), logs its own argv, and reproduces the real CLI's
"refuses an existing --path" behaviour exactly (the live fact `backup.py`'s
own docstring cites: `tools/linkedin/runs/2026-09-19-wpu11-backup-live.json`).

Covers the unit spec's required cases (a)-(k): the five dir-refusal shapes
(repo root, a path under it, a not-yet-existing path under it, a symlink
into it, an unrelated git work tree); retention pruning (10 ISO-week zips +
1 legacy dated zip -> exactly 8 remain, oldest + legacy gone with their
sidecars); a same-ISO-week re-run (two --apply calls, one zip, no leftover
staging dir); a failed export (exit 4, existing snapshot untouched); file
modes (dir 700, zip 600, sidecar 600); the report file (balanced, `snap-`
ids only); the no-leak guarantee (no path, no stem, no sentinel body, no
sentinel secret, anywhere in stdout/stderr); --dry-run's "writes nothing";
the flag contract (unknown exits 64, prod-shaped exits 2); the pure helpers
(`week_stem`, `prune`, `inside_git_worktree`) called directly; and a final
repo-wide sweep proving no `.zip` was ever left inside the repo itself.
"""
from __future__ import annotations

import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile
from datetime import datetime, timezone

# FIXTURE_DEPLOYMENT_RAW carries a dev: prefix (never refused) and a name
# that could never collide with a real deployment. FIXTURE_DEPLOY_KEY is a
# dev:-prefixed value (also never refused) but still secret-shaped, so
# check (f) has something real to prove never leaks.
FIXTURE_DEPLOYMENT_RAW = "dev:fixture-deployment-452"
FIXTURE_DEPLOYMENT_BARE = "fixture-deployment-452"
FIXTURE_DEPLOY_KEY = "dev:not-a-real-deploy-key-sentinel-abc123xyz"
SENTINEL_MESSAGE_BODY = "SENTINEL-MESSAGE-BODY-9f8e7d6c5b4a"

# A fixed "now" (2026-09-24, ISO week 39) so ISO-week naming is
# deterministic across every scenario below.
FIXED_NOW_MS = int(datetime(2026, 9, 24, 12, 0, 0, tzinfo=timezone.utc).timestamp() * 1000)

# The minimal slice of the real tree backup.py's own import chain needs,
# copied verbatim into every mini repo this file builds.
_SOURCE_FILES = [
    "tools/__init__.py",
    "tools/ingest/__init__.py",
    "tools/ingest/ledger.py",
    "tools/ingest/report.py",
    "tools/linkedin/__init__.py",
    "tools/linkedin/reasons.py",
    "tools/linkedin/deploy/__init__.py",
    "tools/linkedin/deploy/backup.py",
    "tools/linkedin/deploy/backup.sh",
    "tools/linkedin/deploy/smoke.py",
    "tools/linkedin/deploy/reasons.py",
]

_STUB_NPX = '''#!/usr/bin/env python3
import os, sys, zipfile

argv = sys.argv[1:]
log_path = os.environ.get("NPX_STUB_LOG")
if log_path:
    with open(log_path, "a") as fh:
        fh.write(" ".join(argv) + "\\n")

path = None
it = iter(argv)
for a in it:
    if a == "--path":
        path = next(it, None)

if path is None:
    sys.stderr.write("stub npx: no --path given\\n")
    sys.exit(1)

if os.path.exists(path):
    sys.stderr.write("Error: Path %s already exists.\\n" % path)
    sys.exit(1)

forced = os.environ.get("NPX_STUB_EXIT", "0")
if forced != "0":
    sys.stderr.write("stub npx: forced failure\\n")
    sys.exit(int(forced))

sentinel = os.environ.get("NPX_STUB_SENTINEL", "SENTINEL-MESSAGE-BODY")
with zipfile.ZipFile(path, "w") as zf:
    zf.writestr("seats/documents.jsonl", '{"id": "seat-1"}\\n{"id": "seat-2"}\\n')
    zf.writestr("messages/documents.jsonl", '{"id": "m-1", "body": "%s"}\\n' % sentinel)
sys.exit(0)
'''


def _fail(failures: list[str], msg: str) -> None:
    failures.append(msg)


def _real_repo_root() -> str:
    # tools/linkedin/test_backup.py -> repo root is two directories up.
    return os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


def _build_fixture_repo(base: str) -> str:
    """A throwaway mini repo under `base`, holding just enough of the real
    tree — copied verbatim, never edited — for `backup.py`'s own ROOT
    resolution (from its own file location) and import chain to work
    inside a tempdir instead of the real repo. Same shape as
    `test_deploy.sh`'s own `$MINI` fixture, for the identical reason."""
    root = _real_repo_root()
    mini = os.path.join(base, "mini-repo")
    for rel in _SOURCE_FILES:
        src = os.path.join(root, rel)
        dst = os.path.join(mini, rel)
        os.makedirs(os.path.dirname(dst), exist_ok=True)
        shutil.copy2(src, dst)
    os.chmod(os.path.join(mini, "tools/linkedin/deploy/backup.sh"), 0o755)

    with open(os.path.join(mini, ".env.local"), "w") as f:
        f.write(f"CONVEX_DEPLOYMENT={FIXTURE_DEPLOYMENT_RAW} # fixture, never a real deployment\n")
    with open(os.path.join(mini, ".env"), "w") as f:
        f.write("ATTIO_API_KEY=fixture-not-real\n")
        f.write(f"CONVEX_DEPLOY_KEY={FIXTURE_DEPLOY_KEY}\n")

    return mini


def _install_stub_npx(base: str) -> tuple[str, str]:
    bin_dir = os.path.join(base, "bin")
    os.makedirs(bin_dir, exist_ok=True)
    npx_path = os.path.join(bin_dir, "npx")
    with open(npx_path, "w") as f:
        f.write(_STUB_NPX)
    os.chmod(npx_path, 0o755)
    log_path = os.path.join(base, "npx.log")
    with open(log_path, "w"):
        pass
    return bin_dir, log_path


def _base_env(base: str, mini: str, npx_bin: str, npx_log: str, now_ms: int = FIXED_NOW_MS) -> dict:
    env = dict(os.environ)
    env.pop("PYTHONPATH", None)
    env.pop("CONVEX_DEPLOY_KEY", None)
    for key in list(env):
        if key.startswith("LINKEDIN_BACKUP_"):
            del env[key]
    env["HOME"] = os.path.join(base, "home")
    env["LINKEDIN_BACKUP_NOW_MS"] = str(now_ms)
    env["PATH"] = npx_bin + os.pathsep + env.get("PATH", "")
    env["NPX_STUB_LOG"] = npx_log
    return env


def _run_backup_sh(mini: str, args: list[str], env: dict) -> subprocess.CompletedProcess:
    backup_sh = os.path.join(mini, "tools", "linkedin", "deploy", "backup.sh")
    return subprocess.run(
        ["bash", backup_sh, *args], capture_output=True, text=True, env=env, timeout=90,
    )


# ── (a) the five dir-refusal shapes ─────────────────────────────────────────

def check_dir_refusal_scenarios(failures: list[str]) -> None:
    with tempfile.TemporaryDirectory() as base:
        mini = _build_fixture_repo(base)
        npx_bin, npx_log = _install_stub_npx(base)
        env = _base_env(base, mini, npx_bin, npx_log)

        def _assert_refused(label: str, backup_dir_value: str, must_not_exist: str | None = None) -> None:
            scenario_env = dict(env)
            scenario_env["LINKEDIN_BACKUP_DIR"] = backup_dir_value
            with open(npx_log, "w"):
                pass
            proc = _run_backup_sh(mini, ["--apply"], scenario_env)
            if proc.returncode != 3:
                _fail(failures, f"dir refusal ({label}): exited {proc.returncode}, expected 3: {proc.stderr!r}")
            if open(npx_log).read().strip():
                _fail(failures, f"dir refusal ({label}): npx was invoked")
            if must_not_exist is not None and os.path.exists(must_not_exist):
                _fail(failures, f"dir refusal ({label}): {must_not_exist} was created")

        _assert_refused("repo root", mini)
        _assert_refused("<repo>/tools/linkedin/runs", os.path.join(mini, "tools", "linkedin", "runs"))

        not_yet = os.path.join(mini, "not-yet-created", "backups")
        _assert_refused("not-yet-existing path under the repo", not_yet, must_not_exist=not_yet)

        symlink_path = os.path.join(base, "symlink-into-repo")
        os.symlink(os.path.join(mini, "somewhere-under-repo"), symlink_path)
        _assert_refused("symlink whose target is inside the repo", symlink_path)

        git_tree = os.path.join(base, "unrelated-git-tree")
        os.makedirs(os.path.join(git_tree, ".git"))
        nested = os.path.join(git_tree, "backups")
        _assert_refused("directory inside an unrelated git work tree", nested, must_not_exist=nested)


# ── (b) retention pruning ───────────────────────────────────────────────────

def check_retention_pruning(failures: list[str]) -> None:
    from tools.linkedin.deploy import backup as real_backup

    with tempfile.TemporaryDirectory() as base:
        mini = _build_fixture_repo(base)
        backup_dir = os.path.join(base, "backups")
        os.makedirs(backup_dir, mode=0o700)
        npx_bin, npx_log = _install_stub_npx(base)

        seeded_stems: list[str] = []
        for weeks_ago in range(10, 0, -1):
            ms = FIXED_NOW_MS - weeks_ago * 7 * 24 * 3600 * 1000
            stem = real_backup.week_stem(ms, FIXTURE_DEPLOYMENT_BARE)
            seeded_stems.append(stem)
            with open(os.path.join(backup_dir, f"{stem}.zip"), "wb") as f:
                f.write(b"seed")
            fake_sha = hashlib.sha256(stem.encode()).hexdigest()
            with open(os.path.join(backup_dir, f"{stem}.meta.json"), "w") as f:
                json.dump({"sha256": fake_sha}, f)

        now_year = datetime.fromtimestamp(FIXED_NOW_MS / 1000, timezone.utc).year
        legacy_stem = f"{now_year}-01-01-{FIXTURE_DEPLOYMENT_BARE}"
        with open(os.path.join(backup_dir, f"{legacy_stem}.zip"), "wb") as f:
            f.write(b"legacy")

        env = _base_env(base, mini, npx_bin, npx_log)
        env["LINKEDIN_BACKUP_DIR"] = backup_dir
        proc = _run_backup_sh(mini, ["--apply"], env)
        if proc.returncode != 0:
            _fail(failures, f"retention scenario: --apply exited {proc.returncode}: {proc.stderr!r}")
            return

        remaining = sorted(f for f in os.listdir(backup_dir) if f.endswith(".zip"))
        if len(remaining) != 8:
            _fail(failures, f"expected exactly 8 zips after retention, found {len(remaining)}: {remaining}")

        if any(name.startswith(legacy_stem) for name in os.listdir(backup_dir)):
            _fail(failures, "the legacy zip (or its sidecar) survived pruning")

        for stem in seeded_stems[:3]:  # the 3 oldest of the 10 pre-seeded weeks
            if os.path.exists(os.path.join(backup_dir, f"{stem}.zip")):
                _fail(failures, f"oldest seeded snapshot {stem}.zip survived pruning")
            if os.path.exists(os.path.join(backup_dir, f"{stem}.meta.json")):
                _fail(failures, f"oldest seeded snapshot's sidecar {stem}.meta.json survived pruning")

        newest_seeded = seeded_stems[-1]
        if not os.path.exists(os.path.join(backup_dir, f"{newest_seeded}.zip")):
            _fail(failures, f"newest seeded snapshot {newest_seeded}.zip was wrongly pruned")


# ── (c) same-ISO-week re-run ────────────────────────────────────────────────

def check_same_week_rerun(failures: list[str]) -> None:
    with tempfile.TemporaryDirectory() as base:
        mini = _build_fixture_repo(base)
        backup_dir = os.path.join(base, "backups")
        npx_bin, npx_log = _install_stub_npx(base)
        env = _base_env(base, mini, npx_bin, npx_log)
        env["LINKEDIN_BACKUP_DIR"] = backup_dir

        proc1 = _run_backup_sh(mini, ["--apply"], env)
        proc2 = _run_backup_sh(mini, ["--apply"], env)
        if proc1.returncode != 0:
            _fail(failures, f"first same-week --apply exited {proc1.returncode}: {proc1.stderr!r}")
        if proc2.returncode != 0:
            _fail(failures, f"second same-week --apply exited {proc2.returncode}: {proc2.stderr!r}")

        zips = [f for f in os.listdir(backup_dir) if f.endswith(".zip")]
        if len(zips) != 1:
            _fail(failures, f"expected exactly 1 zip after two same-week applies, found {len(zips)}: {zips}")

        staging_dirs = [f for f in os.listdir(backup_dir) if f.startswith(".staging-")]
        if staging_dirs:
            _fail(failures, f"a .staging-* directory was left behind: {staging_dirs}")


# ── (c2) same-ISO-week re-run with DIFFERENT content: the replaced snapshot
#         gets its own ledger stop row, never just vanishes ────────────────

def check_same_week_rerun_records_the_replaced_snapshot(failures: list[str]) -> None:
    with tempfile.TemporaryDirectory() as base:
        mini = _build_fixture_repo(base)
        backup_dir = os.path.join(base, "backups")
        runs_dir = os.path.join(base, "runs-seam")
        npx_bin, npx_log = _install_stub_npx(base)
        env = _base_env(base, mini, npx_bin, npx_log)
        env["LINKEDIN_BACKUP_DIR"] = backup_dir
        env["LINKEDIN_BACKUP_RUNS_DIR"] = runs_dir

        proc1 = _run_backup_sh(mini, ["--apply"], env)
        if proc1.returncode != 0:
            _fail(failures, f"first same-week --apply exited {proc1.returncode}: {proc1.stderr!r}")
            return
        zips = [f for f in os.listdir(backup_dir) if f.endswith(".zip")]
        if len(zips) != 1:
            _fail(failures, f"expected exactly 1 zip after the first apply, found {zips}")
            return
        with open(os.path.join(backup_dir, zips[0]), "rb") as f:
            first_bytes = f.read()

        # A second --apply, SAME ISO week, but with different real export
        # content (a different sentinel body) -- the case the review
        # finding describes: distinct exports landing in the same week.
        env2 = dict(env)
        env2["NPX_STUB_SENTINEL"] = "SENTINEL-MESSAGE-BODY-SECOND-RUN"
        # clear any report from the first run so we can find the second's
        for f in os.listdir(runs_dir):
            os.remove(os.path.join(runs_dir, f))
        proc2 = _run_backup_sh(mini, ["--apply"], env2)
        if proc2.returncode != 0:
            _fail(failures, f"second same-week --apply exited {proc2.returncode}: {proc2.stderr!r}")
            return

        zips_after = [f for f in os.listdir(backup_dir) if f.endswith(".zip")]
        if len(zips_after) != 1:
            _fail(failures, f"expected exactly 1 zip after two same-week applies, found {zips_after}")
            return
        with open(os.path.join(backup_dir, zips_after[0]), "rb") as f:
            second_bytes = f.read()
        if first_bytes == second_bytes:
            _fail(failures, "the second apply's content is byte-identical to the first (test setup broken)")

        report_files = [f for f in os.listdir(runs_dir) if f.endswith(".json")]
        if len(report_files) != 1:
            _fail(failures, f"expected exactly 1 report file after the second apply, found {report_files}")
            return
        with open(os.path.join(runs_dir, report_files[0])) as f:
            report = json.load(f)

        replaced_stop = None
        for stage in report.get("stages", []):
            if stage.get("name") != "retention":
                continue
            for row in stage.get("stopped", []):
                if row.get("reason") == "backup:same_week_replaced":
                    replaced_stop = row
        if replaced_stop is None:
            _fail(failures, "the replaced same-week snapshot has no "
                             "backup:same_week_replaced stop row in the retention stage")
        elif not str(replaced_stop.get("id", "")).startswith("snap-"):
            _fail(failures, f"replaced-snapshot stop carries a non-snap- id: {replaced_stop}")

        if report.get("balanced") is not True:
            _fail(failures, f"report is not balanced after a same-week content replacement: "
                             f"{report.get('unbalanced')}")


# ── (d) a failed export leaves any existing snapshot untouched ─────────────

def check_failed_export_leaves_snapshot_unchanged(failures: list[str]) -> None:
    with tempfile.TemporaryDirectory() as base:
        mini = _build_fixture_repo(base)
        backup_dir = os.path.join(base, "backups")
        npx_bin, npx_log = _install_stub_npx(base)
        base_env = _base_env(base, mini, npx_bin, npx_log)
        base_env["LINKEDIN_BACKUP_DIR"] = backup_dir

        setup = _run_backup_sh(mini, ["--apply"], base_env)
        if setup.returncode != 0:
            _fail(failures, f"setup --apply exited {setup.returncode}: {setup.stderr!r}")
            return
        zips = [f for f in os.listdir(backup_dir) if f.endswith(".zip")]
        if len(zips) != 1:
            _fail(failures, f"setup did not produce exactly one snapshot: {zips}")
            return
        zip_path = os.path.join(backup_dir, zips[0])
        with open(zip_path, "rb") as f:
            before = f.read()

        # A different (later) week, so the stub's own "existing --path"
        # refusal never fires — this proves backup.py's OWN exit-4 path,
        # not the stub's unrelated one.
        fail_env = dict(base_env)
        fail_env["NPX_STUB_EXIT"] = "1"
        fail_env["LINKEDIN_BACKUP_NOW_MS"] = str(FIXED_NOW_MS + 7 * 24 * 3600 * 1000)
        proc = _run_backup_sh(mini, ["--apply"], fail_env)
        if proc.returncode != 4:
            _fail(failures, f"failed export exited {proc.returncode}, expected 4: {proc.stderr!r}")

        with open(zip_path, "rb") as f:
            after = f.read()
        if before != after:
            _fail(failures, "an existing snapshot's bytes changed after a failed export")

        staging_dirs = [f for f in os.listdir(backup_dir) if f.startswith(".staging-")]
        if staging_dirs:
            _fail(failures, f"a .staging-* directory was left behind after a failed export: {staging_dirs}")


# ── (e), (f), (g): a clean successful apply — modes, no leak, the report ───

def check_success_modes_report_and_no_leak(failures: list[str]) -> None:
    from tools.linkedin.deploy import backup as real_backup

    with tempfile.TemporaryDirectory() as base:
        mini = _build_fixture_repo(base)
        backup_dir = os.path.join(base, "backups")
        runs_dir = os.path.join(base, "runs-seam")
        npx_bin, npx_log = _install_stub_npx(base)
        env = _base_env(base, mini, npx_bin, npx_log)
        env["LINKEDIN_BACKUP_DIR"] = backup_dir
        env["LINKEDIN_BACKUP_RUNS_DIR"] = runs_dir

        proc = _run_backup_sh(mini, ["--apply"], env)
        if proc.returncode != 0:
            _fail(failures, f"clean --apply exited {proc.returncode}: {proc.stderr!r}")
            return

        # (e) modes
        if (os.stat(backup_dir).st_mode & 0o777) != 0o700:
            _fail(failures, "backup dir is not mode 700")
        zips = [f for f in os.listdir(backup_dir) if f.endswith(".zip")]
        if len(zips) != 1:
            _fail(failures, f"expected exactly 1 zip after a clean apply, found {len(zips)}")
        else:
            zip_path = os.path.join(backup_dir, zips[0])
            if (os.stat(zip_path).st_mode & 0o777) != 0o600:
                _fail(failures, "snapshot zip is not mode 600")
            meta_path = zip_path[: -len(".zip")] + ".meta.json"
            if not os.path.isfile(meta_path):
                _fail(failures, "no sidecar written")
            elif (os.stat(meta_path).st_mode & 0o777) != 0o600:
                _fail(failures, "sidecar is not mode 600")

        # (g) report
        report_files = [f for f in os.listdir(runs_dir) if f.endswith(".json")] if os.path.isdir(runs_dir) else []
        if len(report_files) != 1:
            _fail(failures, f"expected exactly 1 report file in the runs seam dir, found {len(report_files)}")
        else:
            with open(os.path.join(runs_dir, report_files[0])) as f:
                report = json.load(f)
            if report.get("balanced") is not True:
                _fail(failures, f"report is not balanced: {report.get('unbalanced')}")
            if report.get("applied") is not True:
                _fail(failures, "report does not claim applied: true")
            snap_id = report.get("report", {}).get("snapshotId", "")
            if not str(snap_id).startswith("snap-"):
                _fail(failures, f"snapshotId does not start with snap-: {snap_id!r}")
            if report.get("report", {}).get("pruned"):
                _fail(failures, "expected no pruned snapshots on a clean first run")
            for stage in report.get("stages", []):
                if stage.get("name") != "retention":
                    continue
                for row in stage.get("stopped", []):
                    if not str(row.get("id", "")).startswith("snap-"):
                        _fail(failures, f"retention stage carries a non-snap- id: {row}")

        # (f) no leak: backup dir path, week stem, sentinel message body,
        # and the fixture CONVEX_DEPLOY_KEY secret must never appear.
        combined = (proc.stdout or "") + (proc.stderr or "")
        if backup_dir in combined:
            _fail(failures, "the backup dir path leaked into stdout/stderr")
        stem = real_backup.week_stem(FIXED_NOW_MS, FIXTURE_DEPLOYMENT_BARE)
        if stem in combined:
            _fail(failures, "the snapshot stem leaked into stdout/stderr")
        if SENTINEL_MESSAGE_BODY in combined:
            _fail(failures, "the sentinel message body leaked into stdout/stderr")
        if FIXTURE_DEPLOY_KEY in combined:
            _fail(failures, "the fixture CONVEX_DEPLOY_KEY secret leaked into stdout/stderr")


# ── (h) --dry-run writes nothing ────────────────────────────────────────────

def check_dry_run_writes_nothing(failures: list[str]) -> None:
    with tempfile.TemporaryDirectory() as base:
        mini = _build_fixture_repo(base)
        backup_dir = os.path.join(base, "backups")
        runs_dir = os.path.join(base, "runs-seam")
        npx_bin, npx_log = _install_stub_npx(base)
        env = _base_env(base, mini, npx_bin, npx_log)
        env["LINKEDIN_BACKUP_DIR"] = backup_dir
        env["LINKEDIN_BACKUP_RUNS_DIR"] = runs_dir

        proc = _run_backup_sh(mini, ["--dry-run"], env)
        if proc.returncode != 0:
            _fail(failures, f"--dry-run exited {proc.returncode}, expected 0: {proc.stderr!r}")
        if os.path.exists(backup_dir):
            _fail(failures, "--dry-run created the backup directory")
        if os.path.isdir(runs_dir) and os.listdir(runs_dir):
            _fail(failures, "--dry-run wrote a report")
        if open(npx_log).read().strip():
            _fail(failures, "--dry-run invoked the stub npx")

        # no flag at all is the same default
        proc_default = _run_backup_sh(mini, [], env)
        if proc_default.returncode != 0:
            _fail(failures, f"no-flag run exited {proc_default.returncode}, expected 0 (default is --dry-run)")
        if os.path.exists(backup_dir):
            _fail(failures, "the no-flag default run created the backup directory")


# ── (i) the flag contract ───────────────────────────────────────────────────

def check_unknown_and_prod_flags(failures: list[str]) -> None:
    with tempfile.TemporaryDirectory() as base:
        mini = _build_fixture_repo(base)
        npx_bin, npx_log = _install_stub_npx(base)
        env = _base_env(base, mini, npx_bin, npx_log)
        env["LINKEDIN_BACKUP_DIR"] = os.path.join(base, "backups")

        proc = _run_backup_sh(mini, ["--nope"], env)
        if proc.returncode != 64:
            _fail(failures, f"unknown flag exited {proc.returncode}, expected 64")

        for flag in ("--prod", "--PROD", "--production", "-prod", "--prod=1"):
            with open(npx_log, "w"):
                pass
            proc = _run_backup_sh(mini, [flag], env)
            if proc.returncode != 2:
                _fail(failures, f"prod-shaped flag {flag!r} exited {proc.returncode}, expected 2")
            if open(npx_log).read().strip():
                _fail(failures, f"prod-shaped flag {flag!r} still invoked npx")


# ── (j) pure helpers, called directly ───────────────────────────────────────

def check_pure_helpers_directly(failures: list[str]) -> None:
    from tools.linkedin.deploy import backup as b

    ms = int(datetime(2026, 1, 5, tzinfo=timezone.utc).timestamp() * 1000)
    stem = b.week_stem(ms, "dep")
    if not stem.startswith("2026-W") or not stem.endswith("-dep"):
        _fail(failures, f"week_stem produced an unexpected stem: {stem!r}")

    with tempfile.TemporaryDirectory() as tmp:
        git_tree = os.path.join(tmp, "tree")
        os.makedirs(os.path.join(git_tree, ".git"))
        nested = os.path.join(git_tree, "a", "b", "c")
        if not b.inside_git_worktree(nested):
            _fail(failures, "inside_git_worktree missed a hand-made .git directory ancestor")
        clean = os.path.join(tmp, "clean", "a", "b")
        if b.inside_git_worktree(clean):
            _fail(failures, "inside_git_worktree false-positived on a plain temp tree")

    with tempfile.TemporaryDirectory() as tmp:
        for name in ("2020-01-01-dep.zip", "2026-W01-dep.zip", "2026-W02-dep.zip"):
            with open(os.path.join(tmp, name), "wb"):
                pass
        deleted = b.prune(tmp, retention=2)
        deleted_stems = sorted(s.stem for s in deleted)
        if deleted_stems != ["2020-01-01-dep"]:
            _fail(failures, f"prune deleted the wrong stem(s): {deleted_stems}, expected the legacy one only")
        remaining = sorted(f for f in os.listdir(tmp) if f.endswith(".zip"))
        if remaining != ["2026-W01-dep.zip", "2026-W02-dep.zip"]:
            _fail(failures, f"prune left the wrong files: {remaining}")


# ── (k) no .zip was ever left inside the real repo ──────────────────────────

def check_no_zip_anywhere_in_repo(failures: list[str]) -> None:
    root = _real_repo_root()
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = [d for d in dirnames if d not in ("node_modules", ".git")]
        for name in filenames:
            if name.endswith(".zip"):
                _fail(failures, f"a .zip file exists inside the repo: {os.path.join(dirpath, name)}")


def main() -> int:
    failures: list[str] = []
    checks = [
        check_dir_refusal_scenarios,
        check_retention_pruning,
        check_same_week_rerun,
        check_same_week_rerun_records_the_replaced_snapshot,
        check_failed_export_leaves_snapshot_unchanged,
        check_success_modes_report_and_no_leak,
        check_dry_run_writes_nothing,
        check_unknown_and_prod_flags,
        check_pure_helpers_directly,
        # last: proves nothing above it ever wrote a .zip into the real repo
        check_no_zip_anywhere_in_repo,
    ]
    for check in checks:
        check(failures)

    if failures:
        print(f"FAIL: {len(failures)} check(s) failed in test_backup", file=sys.stderr)
        for failure in failures:
            print(f"  - {failure}", file=sys.stderr)
        return 1

    print(f"PASS: {len(checks)} check(s) OK (tools/linkedin/deploy/backup.py)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
