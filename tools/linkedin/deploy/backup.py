"""
The weekly export + retention job itself (WPU13 U1; PRD §3.7 step 4, §9.6,
review F10). `backup.sh` is the thin, portable front door — bash 3.2 safe,
does the fast production-shaped-argument scan before Python is even
started — and execs straight into this file for everything else: sha256,
ISO-week naming, per-table row counts and a ledger-backed report all need
Python, not bash.

Split off `deploy.sh`'s original `run_backup`/`prune_backups` (WPU11 U1,
2026-09-19) because that pass already found and fixed one real defect —
`npx convex export --path` refuses an EXISTING path, but only AFTER taking
the server-side snapshot, so a same-day re-run against the straight-to-
target design burned a real export and produced no file
(`tools/linkedin/runs/2026-09-19-wpu11-backup-live.json`). The fix there
(stage in a hidden sibling directory, `os.replace` into place once the
export has actually succeeded) is preserved here and is why `_run_apply`
below never writes anything at the final `<week_stem>.zip` path until the
`npx convex export` subprocess has already exited 0.

Three invariants this whole file exists to hold, all from review F10 and
round two F7 (PRD §3.7, §9.6):

  1. Never inside a git work tree. `resolve_backup_dir` checks this BEFORE
     any directory is created and before any `npx` call — a full export
     carries every message body, and `git add` must never be able to reach
     one, ever, even by accident.
  2. Exactly RETENTION (8) weekly snapshots survive a write. There is no
     point-in-time recovery on this plan and Convex's own manual backups
     keep only 7 days and 2 snapshots — this bounded retention is the whole
     recovery story, and it has to be provably bounded, not merely usually
     bounded.
  3. Nothing sensitive is ever printed: no path, no snapshot stem, no
     secret value. The CLI's own success/failure output is checked against
     this in `test_backup.py`; this file never builds a message from a real
     path or from a subprocess's captured stdout/stderr, which is exactly
     the channel a real `npx convex export` error would use to say the
     path back to us.

Invoked as a script (`python3 tools/linkedin/deploy/backup.py --dry-run`),
not a module — the sys.path shim below is the same trick `smoke.py` uses,
for the same reason: `from tools...` imports need the repo root on
`sys.path` when there is no package context to resolve them from.
"""
import os
import sys

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
sys.path.insert(0, REPO_ROOT)

import hashlib
import json
import re
import shutil
import subprocess
import time
import zipfile
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Mapping

from tools.linkedin.deploy.smoke import parse_deployment
from tools.linkedin.deploy.reasons import BACKUP_REASONS, BACKUP_FLAGS, RUN_REFUSALS
from tools.ingest.ledger import Ledger, LedgerError
from tools.ingest.report import write_report

# ── public contract (U2 and U3 import these exactly) ────────────────────────

BACKUP_DIR_ENV = "LINKEDIN_BACKUP_DIR"
DEFAULT_BACKUP_DIR = os.path.join(os.path.expanduser("~"), "backups", "linkedin-engine")
RETENTION = 8
# Test seam: an int epoch-ms string that fixes "now" for ISO-week naming, so
# two --apply runs in the same test can land in the same week deliberately
# (case c) or in different weeks deliberately (case b's pre-seeded history).
NOW_ENV = "LINKEDIN_BACKUP_NOW_MS"
# Test seam: when set, the run report is written there via
# write_report(directory=...) instead of the real tools/linkedin/runs/.
RUNS_DIR_ENV = "LINKEDIN_BACKUP_RUNS_DIR"


class BackupRefused(Exception):
    """Raised the moment a run cannot safely continue — a refusal, never a
    crash. `code` is always one of the closed `RUN_REFUSALS` vocabulary
    (reasons.py), which is what makes this exception's `code` attribute as
    trustworthy as a ledger stop reason, even though refusals here happen
    before any `Ledger` stage exists to record them."""

    def __init__(self, code: str, message: str) -> None:
        if code not in RUN_REFUSALS:
            raise LedgerError(
                f"backup: refusal code {code!r} is not in RUN_REFUSALS; add it to reasons.py first"
            )
        super().__init__(message)
        self.code = code
        self.message = message


def inside_git_worktree(path: str) -> bool:
    """True if `path` sits inside a git work tree, checked with no
    subprocess and no `git` binary at all — this has to work even when the
    directory doesn't exist yet, and it must never be fooled by a symlink.

    Method: walk up to the nearest EXISTING ancestor of `path` (a
    not-yet-created backup dir has no directory of its own to inspect yet),
    take its realpath (resolving every symlink on the way), then walk up
    from there to '/' looking for a `.git` entry — a directory for a normal
    repo, a FILE for a linked worktree (`git worktree add`) or a submodule.
    Either shape means "this is inside a git work tree.\""""
    candidate = path
    while not os.path.exists(candidate):
        parent = os.path.dirname(candidate)
        if parent == candidate:
            break
        candidate = parent
    current = os.path.realpath(candidate)
    while True:
        if os.path.exists(os.path.join(current, ".git")):
            return True
        parent = os.path.dirname(current)
        if parent == current:
            return False
        current = parent


def resolve_backup_dir(repo_root: str, env: Mapping[str, str]) -> str:
    """The realpath of `env[BACKUP_DIR_ENV]` or `DEFAULT_BACKUP_DIR`.
    Refuses (never creates anything, never even checks whether the path
    exists beyond what `realpath`/`inside_git_worktree` need to) when the
    resolved path is the repo root or under it (`backup:dir_inside_repo`),
    or sits inside ANY git work tree at all, not only this one
    (`backup:dir_inside_git_worktree`) — a repo-relative symlink and a
    second git tree nested under a temp directory are both caught the same
    way, by checking the REAL path, never the one the caller typed.

    Runs before any `mkdir` and before any `npx` call, in both --dry-run
    and --apply, because a dry run that can't actually see this refusal is
    not a dry run of the thing that matters."""
    raw = env.get(BACKUP_DIR_ENV) or DEFAULT_BACKUP_DIR
    resolved = os.path.realpath(raw)
    repo_real = os.path.realpath(repo_root)
    if resolved == repo_real or resolved.startswith(repo_real + os.sep):
        raise BackupRefused(
            "backup:dir_inside_repo",
            "the backup directory resolves to the repo root or a path under it",
        )
    if inside_git_worktree(resolved):
        raise BackupRefused(
            "backup:dir_inside_git_worktree",
            "the backup directory resolves to a path inside a git work tree",
        )
    return resolved


@dataclass(frozen=True)
class Snapshot:
    stem: str
    zip_path: str
    meta: dict


def snapshot_id(sha256_hex: str) -> str:
    return "snap-" + sha256_hex[:12]


def list_snapshots(backup_dir: str) -> list[Snapshot]:
    """Top-level `*.zip` only — dotfiles (`.staging-*`, `.rehearsal-*`) and
    every subdirectory are ignored by construction, since `os.listdir` is
    already top-level-only and the name check below excludes dotfiles.
    Sorted by name ascending, which is also chronological order: legacy
    `YYYY-MM-DD-...` names and ISO-week `YYYY-Wnn-...` names both sort
    oldest-first this way ('0' < 'W' keeps every legacy name before every
    ISO-week name — see `prune`'s own note). A zip with no `<stem>.meta.json`
    sidecar is a legacy snapshot from before this job existed; its `meta` is
    `{}`, never guessed at."""
    try:
        names = os.listdir(backup_dir)
    except OSError:
        return []
    zips = sorted(
        n for n in names
        if n.endswith(".zip") and not n.startswith(".")
        and os.path.isfile(os.path.join(backup_dir, n))
    )
    result: list[Snapshot] = []
    for name in zips:
        stem = name[: -len(".zip")]
        zip_path = os.path.join(backup_dir, name)
        meta_path = os.path.join(backup_dir, stem + ".meta.json")
        meta: dict = {}
        if os.path.isfile(meta_path):
            try:
                with open(meta_path) as f:
                    meta = json.load(f)
            except (OSError, json.JSONDecodeError):
                meta = {}
        result.append(Snapshot(stem=stem, zip_path=zip_path, meta=meta))
    return result


def find_snapshot(backup_dir: str, snap_id: str) -> Snapshot | None:
    for snap in list_snapshots(backup_dir):
        sha = snap.meta.get("sha256")
        if sha and snapshot_id(sha) == snap_id:
            return snap
    return None


def latest_snapshot(backup_dir: str) -> Snapshot | None:
    snaps = list_snapshots(backup_dir)
    return snaps[-1] if snaps else None


def week_stem(now_ms: int, deployment: str) -> str:
    dt = datetime.fromtimestamp(now_ms / 1000, timezone.utc)
    iso_year, iso_week, _ = dt.isocalendar()
    return f"{iso_year}-W{iso_week:02d}-{deployment}"


def prune(backup_dir: str, retention: int = RETENTION) -> list[Snapshot]:
    """Deletes the oldest-by-name zips beyond `retention`, together with
    their `.meta.json` sidecars, and returns what it deleted.

    Legacy dated names (`YYYY-MM-DD-...`) sort before ISO-week names
    (`YYYY-Wnn-...`) because `'0' < 'W'` in an ASCII/name sort — so a mixed
    history prunes every legacy snapshot before touching a single ISO-week
    one, which is the intended migration path off the old naming scheme,
    not an accident to guard against."""
    snaps = list_snapshots(backup_dir)
    if len(snaps) <= retention:
        return []
    to_delete = snaps[: len(snaps) - retention]
    deleted: list[Snapshot] = []
    for snap in to_delete:
        try:
            os.remove(snap.zip_path)
        except OSError:
            pass
        meta_path = os.path.join(backup_dir, snap.stem + ".meta.json")
        try:
            os.remove(meta_path)
        except OSError:
            pass
        deleted.append(snap)
    return deleted


# ── CLI internals ────────────────────────────────────────────────────────

_DEPLOYMENT_LINE_RE = re.compile(r"^\s*CONVEX_DEPLOYMENT\s*=")
_DEPLOY_KEY_LINE_RE = re.compile(r"^\s*CONVEX_DEPLOY_KEY\s*=")


def _raw_prefix(raw_value: str) -> str:
    """Everything before the first ':' in a `CONVEX_DEPLOYMENT=` value
    (comment and surrounding whitespace stripped first), or `''` when there
    is no ':' at all — the "none" case is a bare deployment name with no
    prefix, which is exactly as safe as `dev:`/`local:` (deploy.sh's own
    PREFIX/DEPLOYMENT split treats it the same way)."""
    value = raw_value.split("#", 1)[0].strip()
    if ":" in value:
        return value.split(":", 1)[0]
    return ""


def _extract_assigned_value(raw_line: str) -> str:
    val = raw_line.split("=", 1)[1] if "=" in raw_line else raw_line
    val = val.split("#", 1)[0].strip()
    if len(val) >= 2 and val[0] == val[-1] and val[0] in ("'", '"'):
        val = val[1:-1]
    return val


def _grep_deploy_key(path: str) -> str | None:
    """Reads one file line by line looking for `CONVEX_DEPLOY_KEY=...` —
    never `source`s or `exec`s the file, so nothing else in it is ever
    evaluated and no other secret it holds ever enters this process."""
    try:
        with open(path) as f:
            for line in f:
                if _DEPLOY_KEY_LINE_RE.match(line):
                    return _extract_assigned_value(line)
    except OSError:
        return None
    return None


def _deploy_key_is_dangerous(value: str | None) -> bool:
    if not value:
        return False
    prefix = value.split(":", 1)[0].strip().lower()
    return prefix in ("prod", "project")


def _resolve_target_deployment(root: str, env: Mapping[str, str]) -> str:
    """PRD §3.7's own refusal, reproduced here rather than shared with
    `deploy.sh` (this file needs no secret at all, and `deploy.sh` sources
    `.env` — this file must never do that): read `CONVEX_DEPLOYMENT` from
    `.env.local`, refuse if its prefix is anything but `dev:`/`local:`/none,
    then refuse again if a `CONVEX_DEPLOY_KEY` — in the ambient shell, in
    `.env.local`, or in `.env` — starts with `prod:` or `project:`. Every
    file is grepped line by line; none is ever sourced."""
    env_local_path = os.path.join(root, ".env.local")
    try:
        with open(env_local_path) as f:
            text = f.read()
    except OSError as exc:
        raise BackupRefused("backup:prod_refused", f"could not read .env.local: {exc}")

    raw_line = None
    for line in text.splitlines():
        if _DEPLOYMENT_LINE_RE.match(line):
            raw_line = line.split("=", 1)[1]
            break
    if raw_line is None:
        raise BackupRefused("backup:prod_refused", "no CONVEX_DEPLOYMENT line found in .env.local")

    prefix = _raw_prefix(raw_line)
    if prefix not in ("dev", "local", ""):
        raise BackupRefused(
            "backup:prod_refused",
            f"CONVEX_DEPLOYMENT prefix {prefix!r} is not dev:/local:/none",
        )

    deployment = parse_deployment(text)
    if not deployment:
        raise BackupRefused("backup:prod_refused", "CONVEX_DEPLOYMENT in .env.local is empty")

    candidates = [env.get("CONVEX_DEPLOY_KEY")]
    for fname in (".env.local", ".env"):
        candidates.append(_grep_deploy_key(os.path.join(root, fname)))
    for val in candidates:
        if _deploy_key_is_dangerous(val):
            raise BackupRefused(
                "backup:prod_refused",
                "a CONVEX_DEPLOY_KEY starts with prod: or project:",
            )

    return deployment


def _resolve_now_ms(env: Mapping[str, str]) -> int:
    raw = env.get(NOW_ENV)
    if raw:
        return int(raw)
    return int(time.time() * 1000)


def _snapshot_ledger_id(snap: Snapshot) -> str:
    """The retention stage's row id for one already-on-disk snapshot: the
    real `snap-xxxxxxxxxxxx` id when a sidecar exists, or a `legacy-` id
    hashed from the zip's own bytes (computed BEFORE any deletion, so a
    pruned legacy zip still gets a real, stable id in the ledger rather
    than vanishing from the record it was pruned from)."""
    sha = snap.meta.get("sha256")
    if sha:
        return snapshot_id(sha)
    h = hashlib.sha256()
    with open(snap.zip_path, "rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return f"legacy-{h.hexdigest()[:12]}"


def _print_dry_run(deployment: str, backup_dir: str, now_ms: int) -> None:
    print(f"target deployment: {deployment}")
    print("backup dir: resolved, outside every git work tree")
    snaps = list_snapshots(backup_dir)
    stem = week_stem(now_ms, deployment)
    existing_stems = {s.stem for s in snaps}
    projected_total = len(snaps) if stem in existing_stems else len(snaps) + 1
    would_prune = max(0, projected_total - RETENTION)
    print(f"retention: {len(snaps)} retained now of {RETENTION}, {would_prune} would be pruned")
    print(f"npx convex export --deployment {deployment} --path <staging, not shown>")
    print("dry run: nothing was written")


def _run_apply(root: str, deployment: str, backup_dir: str, now_ms: int, env: Mapping[str, str]) -> int:
    started = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
    led = Ledger("linkedin", vocabulary=BACKUP_REASONS, flag_vocabulary=BACKUP_FLAGS)
    export_stage = led.stage("export")
    export_stage.arrive(deployment)

    os.makedirs(backup_dir, exist_ok=True)
    os.chmod(backup_dir, 0o700)

    stage_dir = os.path.join(backup_dir, f".staging-{os.getpid()}")
    shutil.rmtree(stage_dir, ignore_errors=True)
    os.makedirs(stage_dir)
    os.chmod(stage_dir, 0o700)

    stem = week_stem(now_ms, deployment)
    staged_zip = os.path.join(stage_dir, f"{stem}.zip")

    export_started_at_ms = int(time.time() * 1000)
    try:
        proc = subprocess.run(
            ["npx", "convex", "export", "--deployment", deployment, "--path", staged_zip],
            cwd=root, capture_output=True, text=True,
        )
        export_ok = proc.returncode == 0
    except (OSError, subprocess.SubprocessError):
        export_ok = False
    export_ended_at_ms = int(time.time() * 1000)

    if not export_ok:
        shutil.rmtree(stage_dir, ignore_errors=True)
        # Never fold the subprocess's own stdout/stderr in here — the real
        # `npx convex export` CLI echoes the path on some failures, and
        # that text would otherwise ride straight into a report this repo
        # commits (tools/CLAUDE.md: reports are committed evidence).
        export_stage.stop(deployment, "backup:export_failed", "npx convex export exited non-zero")
        ended = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
        write_report(
            tool="linkedin", label="linkedin-backup", ledger=led,
            started=started, ended=ended, applied=True,
            directory=env.get(RUNS_DIR_ENV),
            extra={
                "deployment": deployment,
                "exportSeconds": round((export_ended_at_ms - export_started_at_ms) / 1000, 3),
            },
        )
        print("backup: export failed", file=sys.stderr)
        return 4

    export_stage.pass_on(deployment)

    sha256 = hashlib.sha256()
    with open(staged_zip, "rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            sha256.update(chunk)
    sha_hex = sha256.hexdigest()
    size_bytes = os.path.getsize(staged_zip)

    table_counts: dict[str, int] = {}
    with zipfile.ZipFile(staged_zip) as zf:
        for name in zf.namelist():
            m = re.match(r"^([^/]+)/documents\.jsonl$", name)
            if not m:
                continue
            with zf.open(name) as fh:
                table_counts[m.group(1)] = sum(1 for _ in fh)

    meta = {
        "schemaVersion": 1,
        "deployment": deployment,
        "exportStartedAtMs": export_started_at_ms,
        "exportEndedAtMs": export_ended_at_ms,
        "sha256": sha_hex,
        "bytes": size_bytes,
        "tableCounts": table_counts,
    }

    final_zip = os.path.join(backup_dir, f"{stem}.zip")
    final_meta = os.path.join(backup_dir, f"{stem}.meta.json")

    # A same-ISO-week re-run replaces this week's own snapshot in place
    # (both writes below): `final_meta` is overwritten first, then
    # `os.replace(staged_zip, final_zip)` overwrites the zip. Capture the
    # REPLACED snapshot's own ledger id now, before either file is
    # touched, so the ledger law (arrived = passed + stopped) holds for
    # the row this write is about to make vanish from disk (review
    # finding: it used to just disappear, with no ledger row at all,
    # every earlier same-week snapshot silently gone with it).
    replaced_id: str | None = None
    if os.path.isfile(final_zip):
        old_meta: dict = {}
        if os.path.isfile(final_meta):
            try:
                with open(final_meta) as f:
                    old_meta = json.load(f)
            except (OSError, json.JSONDecodeError):
                old_meta = {}
        replaced_id = _snapshot_ledger_id(Snapshot(stem=stem, zip_path=final_zip, meta=old_meta))

    with open(final_meta, "w") as f:
        json.dump(meta, f, indent=1)
        f.write("\n")
    os.chmod(final_meta, 0o600)

    os.replace(staged_zip, final_zip)
    os.chmod(final_zip, 0o600)

    shutil.rmtree(stage_dir, ignore_errors=True)

    # Retention: every snapshot present right after the write (this one
    # included) gets a stable id, computed BEFORE pruning touches anything.
    all_snaps = list_snapshots(backup_dir)
    ids_by_stem = {s.stem: _snapshot_ledger_id(s) for s in all_snaps}
    retention_stage = led.stage("retention")
    # The replaced id only arrives separately when it's genuinely gone --
    # a byte-identical re-export (same sha256) is still present under
    # `ids_by_stem[stem]` and needs no second row.
    same_week_replaced = replaced_id is not None and replaced_id != ids_by_stem.get(stem)
    arrival_ids = list(ids_by_stem.values())
    if same_week_replaced:
        arrival_ids.append(replaced_id)
    retention_stage.arrive(arrival_ids)

    pruned = prune(backup_dir, RETENTION)
    pruned_stems = {s.stem for s in pruned}

    for stem_, rid in ids_by_stem.items():
        if stem_ in pruned_stems:
            retention_stage.stop(rid, "backup:pruned_over_retention")
        else:
            retention_stage.pass_on(rid)
    if same_week_replaced:
        retention_stage.stop(replaced_id, "backup:same_week_replaced")

    retained_ids = [rid for stem_, rid in ids_by_stem.items() if stem_ not in pruned_stems]
    pruned_ids = [rid for stem_, rid in ids_by_stem.items() if stem_ in pruned_stems]
    if same_week_replaced:
        pruned_ids.append(replaced_id)

    ended = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
    _path, report = write_report(
        tool="linkedin", label="linkedin-backup", ledger=led,
        started=started, ended=ended, applied=True,
        directory=env.get(RUNS_DIR_ENV),
        extra={
            "deployment": deployment,
            "snapshotId": snapshot_id(sha_hex),
            "exportSeconds": round((export_ended_at_ms - export_started_at_ms) / 1000, 3),
            "retained": len(retained_ids),
            "retentionCap": RETENTION,
            "pruned": pruned_ids,
            "tableCounts": table_counts,
        },
    )

    if not report["balanced"]:
        print("backup: ledger unbalanced; see the run report", file=sys.stderr)
        return 1

    print("backup: applied")
    print(f"snapshot id: {snapshot_id(sha_hex)}")
    print(f"retained: {len(retained_ids)} of {RETENTION}")
    print(f"pruned: {len(pruned_ids)}")
    return 0


def main(argv: list[str] | None = None) -> int:
    argv = sys.argv[1:] if argv is None else list(argv)

    mode = "dry-run"
    for arg in argv:
        if arg == "--dry-run":
            mode = "dry-run"
        elif arg == "--apply":
            mode = "apply"
        else:
            print("usage: backup.py [--dry-run | --apply]", file=sys.stderr)
            return 64

    env = os.environ
    root = REPO_ROOT

    try:
        deployment = _resolve_target_deployment(root, env)
    except BackupRefused as exc:
        print(f"REFUSED ({exc.code}): {exc.message}", file=sys.stderr)
        return 2

    now_ms = _resolve_now_ms(env)

    try:
        backup_dir = resolve_backup_dir(root, env)
    except BackupRefused as exc:
        print(f"REFUSED ({exc.code}): {exc.message} (review F10)", file=sys.stderr)
        return 3

    if mode == "dry-run":
        _print_dry_run(deployment, backup_dir, now_ms)
        return 0

    return _run_apply(root, deployment, backup_dir, now_ms, env)


if __name__ == "__main__":
    sys.exit(main())
