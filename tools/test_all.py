"""
tools/test_all.py: TEST-0 (sales hook x magnet phase 1, F21.5). One
command that discovers and runs every test suite in this repo the way
CONTEXT.md §6.2 lists them, sandboxes each one (no network, a clean
environment), checks every failure against the BASE-0 suite pin
(`tools/test_known_failures.json`), and prints one pass/fail line.

    python3 -m tools.test_all             # full mode: every suite, vitest and finder included
    python3 -m tools.test_all --fast      # skips vitest and the tools/finder suites only; the
                                          # exit code still gates (non-zero whenever the summary
                                          # is not ALL GREEN, --fast included, F26.4)

No pytest anywhere (CONTEXT.md §6.1): every suite here is either a module
main (`python3 -m pkg.test_x`), a script (`PYTHONPATH=. python3 path/
test_x.py`), a `--selftest` flag on a live module, a bash script, or
`npx vitest run`. Each runs under `env -i PATH HOME PYTHONPATH=<sandbox>`
with a temp `sitecustomize.py` that replaces `socket.socket` so nothing
here can reach the network, even by accident. At most 6 run at once.

Suite pin (`tools/test_known_failures.json`): `{base_sha, made_at, mode,
note, known: [{suite, label, kind?}]}`. A suite's failing labels are
parsed from its own printed output (4 formats seen at base, see
`parse_fail_labels`'s docstring) or, for a crash (non-zero exit with a
traceback and no label), from the last exception line with temp paths
normalised to `<tmp>`. Every pinned label prints as KNOWN. Any OTHER
failing label (a new label inside an already-pinned module counts as
new) fails the run, and so does a non-zero exit this module cannot
explain with any pinned label, and so does a pinned label that no longer
prints at all ("pin stale": the pin needs updating, this run can't do
that for you).

Pass line, printed only when nothing above fires:
    ALL GREEN: <N> passed, 0 new failed, <k> known (BASE-0 pin) across <S> suites (report <path>)
"""
from __future__ import annotations

import argparse
import concurrent.futures
import glob
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from dataclasses import dataclass, field
from datetime import date

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PIN_PATH = os.path.join(REPO_ROOT, "tools", "test_known_failures.json")
MAX_WORKERS = 6
SUBPROCESS_TIMEOUT_S = 240

# The §6.2 "--selftest" module list, run as `python3 -m tools.ingest.<m> --selftest`.
# A module not present yet (magnet_list/magnet_context, pre-merge) is simply
# skipped, never reported as a failure for not existing.
SELFTEST_MODULES: tuple[str, ...] = (
    "reply_agent", "events", "chase", "referrals", "cal", "lead_lists", "dev_relay",
    "pointer", "inbox_check", "campaign_reconcile", "sweep_completed", "bookings", "jev",
    "cutover", "enrollment_repair", "sort_tab", "magnet_list", "magnet_context", "sales_campaigns",
)

COPY_DOC_PATH = "context/strategy/campaign-copy-2026-10.md"


# --------------------------------------------------------------------- suites

@dataclass(frozen=True)
class Suite:
    name: str                       # the pin/report key, e.g. "tools.ingest.test_smartlead"
    cmd: tuple[str, ...]
    cwd: str = REPO_ROOT
    extra_pythonpath: tuple[str, ...] = ()
    fast_skip: bool = False         # excluded from --fast (vitest, tools/finder)


def _module_name(py_path: str) -> str:
    rel = os.path.relpath(py_path, REPO_ROOT)
    return rel[:-3].replace(os.sep, ".")


def discover_module_suites() -> list[Suite]:
    """Every `tools/**/test_*.py`, run as `python3 -m <dotted.path>`.
    `tools.linkedin.test_dry_day` needs `--selftest` (CONTEXT.md §6.2's own
    note: without it, this is not a failure, it just doesn't run the
    suite, so test_all passes the flag rather than treating the bare
    invocation's refusal as a crash).

    `tools/test_all.py` itself is named `test_all.py` and sits directly
    under `tools/`, so the bare glob below would match and "discover"
    this very module as a suite of itself, spawning `python3 -m
    tools.test_all` as a child, which discovers and spawns itself again,
    without end. It is excluded by module name, never by path shape, so
    a future `tools/test_all_something.py` is still found normally."""
    suites = []
    for path in sorted(glob.glob(os.path.join(REPO_ROOT, "tools", "**", "test_*.py"),
                                 recursive=True)):
        name = _module_name(path)
        if name == "tools.test_all":
            continue
        cmd = [sys.executable, "-m", name]
        if name == "tools.linkedin.test_dry_day":
            cmd = cmd + ["--selftest"]
        fast_skip = name.startswith("tools.finder.")
        suites.append(Suite(name=name, cmd=tuple(cmd), fast_skip=fast_skip))
    return suites


def discover_script_suites() -> list[Suite]:
    """`context/process/workflows/batch/test_*.py` and `batch-cursor/test_*.py`,
    run as scripts (`PYTHONPATH=.`, never `-m`. CONTEXT.md §6.1: these
    read `PLAN_LOCK_PATH`/`DISPATCH_LOCK_PATH` only inside their own
    `main()`, and under `-m` or pytest those aren't set)."""
    suites = []
    for sub in ("context/process/workflows/batch", "context/process/workflows/batch-cursor"):
        for path in sorted(glob.glob(os.path.join(REPO_ROOT, sub, "test_*.py"))):
            rel = os.path.relpath(path, REPO_ROOT)
            name = rel[:-3].replace(os.sep, ".")
            suites.append(Suite(name=name, cmd=(sys.executable, path),
                                extra_pythonpath=(REPO_ROOT,)))
    return suites


def discover_bash_suites() -> list[Suite]:
    """`tools/linkedin/deploy/test_deploy.sh` and any `tools/ingest/deploy/
    test_*.sh` (empty glob until those land, never an error)."""
    suites = []
    paths = [os.path.join(REPO_ROOT, "tools/linkedin/deploy/test_deploy.sh")]
    paths += sorted(glob.glob(os.path.join(REPO_ROOT, "tools/ingest/deploy/test_*.sh")))
    for path in paths:
        if not os.path.isfile(path):
            continue
        rel = os.path.relpath(path, REPO_ROOT)
        suites.append(Suite(name=rel, cmd=("bash", path)))
    return suites


def discover_selftest_suites() -> list[Suite]:
    suites = []
    for m in SELFTEST_MODULES:
        if not os.path.isfile(os.path.join(REPO_ROOT, "tools", "ingest", f"{m}.py")):
            continue  # not merged yet; never a failure for not existing
        suites.append(Suite(name=f"tools.ingest.{m} --selftest",
                            cmd=(sys.executable, "-m", f"tools.ingest.{m}", "--selftest")))
    return suites


def discover_misc_suites() -> list[Suite]:
    suites = [
        Suite(name="tools.ingest.copy_doc --validate",
             cmd=(sys.executable, "-m", "tools.ingest.copy_doc", "--validate", COPY_DOC_PATH)),
    ]
    if os.path.isdir(os.path.join(REPO_ROOT, "tools", "linkedin", "node_modules")):
        suites.append(Suite(name="tools/linkedin vitest", cmd=("npx", "vitest", "run"),
                            cwd=os.path.join(REPO_ROOT, "tools", "linkedin"), fast_skip=True))
    return suites


def discover_suites() -> list[Suite]:
    suites = (discover_module_suites() + discover_script_suites() + discover_bash_suites()
             + discover_selftest_suites() + discover_misc_suites())
    # Defensive, always on (not just in a test): this module must never
    # discover and spawn itself (the fork-bomb this once was). A second,
    # independent guard beside the name check in discover_module_suites.
    assert all(s.name != "tools.test_all" for s in suites), \
        "tools.test_all discovered itself as a suite, this would spawn itself forever"
    return suites


# ----------------------------------------------------------------- sandboxing

_SITECUSTOMIZE = """\
import socket as _socket

class _BlockedSocket(_socket.socket):
    def connect(self, *a, **k):
        raise OSError("tools.test_all: network disabled in the test sandbox")
    def connect_ex(self, *a, **k):
        raise OSError("tools.test_all: network disabled in the test sandbox")

_socket.socket = _BlockedSocket
"""


def _make_sandbox_dir() -> str:
    d = tempfile.mkdtemp(prefix="gtm-test-all-")
    with open(os.path.join(d, "sitecustomize.py"), "w", encoding="utf-8") as f:
        f.write(_SITECUSTOMIZE)
    return d


def _run_one(suite: Suite, sandbox_dir: str) -> dict:
    env = {"PATH": os.environ.get("PATH", "/usr/bin:/bin"),
          "HOME": os.environ.get("HOME", "/tmp")}
    pythonpath = [sandbox_dir, *suite.extra_pythonpath]
    env["PYTHONPATH"] = os.pathsep.join(pythonpath)
    try:
        proc = subprocess.run(["env", "-i"] + [f"{k}={v}" for k, v in env.items()] + list(suite.cmd),
                              cwd=suite.cwd, capture_output=True, text=True,
                              timeout=SUBPROCESS_TIMEOUT_S)
        return {"name": suite.name, "returncode": proc.returncode,
               "stdout": proc.stdout, "stderr": proc.stderr, "timed_out": False}
    except subprocess.TimeoutExpired as e:
        return {"name": suite.name, "returncode": None,
               "stdout": (e.stdout or ""), "stderr": (e.stderr or ""), "timed_out": True}
    finally:
        pass


# ------------------------------------------------------------------- parsing

_HEADER_RES = (
    re.compile(r"^\s*(\d+)\s+FAILURE\(S\).*$"),
    re.compile(r"^\s*(\d+)\s+FAILED\s*$"),
    re.compile(r"^\s*FAIL:\s*(\d+)\s+check\(s\)\s+failed"),
)
_LABEL_UNDER_HEADER_RE = re.compile(r"^\s*-\s+(.+?)\s*$")
_STANDALONE_FAIL_RE = re.compile(r"^FAIL\s+(.+?)\s*$")
_TMP_PATH_RE = re.compile(
    r"(?:/private)?/var/folders/[^/'\"\s]+/[^/'\"\s]+/T/tmp[^/'\"\s]*"
    r"|/tmp/tmp[^/'\"\s]*")


def parse_fail_labels(output: str) -> list[str]:
    """The 3 non-crash formats, in one pass over `output`'s lines:

    1. `- <label>` lines following a bare `N FAILURE(S)` header (canary.py,
       sales_campaigns.py's own CLI style). The header tolerates trailing
       prose after `FAILURE(S)` (`tools.planner.test_planner`'s own final
       header reads "1 FAILURE(S) surfaced directly in test_planner.py:").
    2. `  - <label>` lines following a bare `N FAILED` header
       (test_review.py/test_smartlead.py/test_copy_doc.py's style: `check()`
       collects into `FAILURES`, `main()` prints the count then one `  - `
       line per entry. Each entry may itself hold embedded `got`/`want`
       continuation lines, which are never mistaken for a new label since
       they don't start with `-`).
    3. `  - <label>` following `FAIL: N check(s) failed ...`
       (tools/linkedin/test_daily.py's family).
    4. Standalone `FAIL <label>` lines with NO grouping header at all
       (campaign_reconcile.py's inline `check()`, printed to stderr one
       line per failing check, no summary block), matched everywhere in
       the output, not just after a header, but never matching format 3's
       `FAIL:` header line itself (the word boundary after `FAIL` requires
       whitespace, not a colon). Collected separately from the headered
       blocks below and never cleared by one, since a headerless suite by
       definition never prints a header to clear against.

    A module that chains a sub-test's own main (`test_planner.py` runs
    `test_channels()` as one of its steps, printing that sub-test's own
    complete "N FAILURE(S)" / "- label" block verbatim) then prints its OWN
    final header afterward ("N FAILURE(S) surfaced directly in <module>.
    py:"). Only the LAST headered block in the output is kept. Each new
    header replaces whatever bullets were collected under a previous one,
    so the nested sub-test's echoed bullet never leaks into the enclosing
    suite's own label set; `tools.planner.test_channels`, run as its own
    separate suite, is where that bullet is correctly pinned instead.

    Labels are de-duplicated within each collection, order preserved."""
    block_labels: list[str] = []
    standalone_labels: list[str] = []
    in_block = False
    for line in output.splitlines():
        if any(h.match(line) for h in _HEADER_RES):
            in_block = True
            block_labels = []
            continue
        if in_block:
            m = _LABEL_UNDER_HEADER_RE.match(line)
            if m:
                label = m.group(1)
                if label not in block_labels:
                    block_labels.append(label)
                continue
        m2 = _STANDALONE_FAIL_RE.match(line)
        if m2:
            label = m2.group(1)
            if label not in standalone_labels:
                standalone_labels.append(label)
    labels: list[str] = []
    seen: set[str] = set()
    for label in block_labels + standalone_labels:
        if label not in seen:
            seen.add(label)
            labels.append(label)
    return labels


def crash_label(output: str) -> str | None:
    """The last non-blank line of `output`, temp paths normalised to
    `<tmp>`, when `output` holds a Python traceback, else `None`."""
    if "Traceback (most recent call last):" not in output:
        return None
    lines = [ln for ln in output.splitlines() if ln.strip()]
    if not lines:
        return None
    return _TMP_PATH_RE.sub("<tmp>", lines[-1])


# --------------------------------------------------------------------- pin

def load_pin(path: str = PIN_PATH) -> dict:
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def _pin_index(pin: dict) -> dict[str, set[str]]:
    idx: dict[str, set[str]] = {}
    for entry in pin.get("known", []):
        idx.setdefault(entry["suite"], set()).add(entry["label"])
    return idx


@dataclass
class SuiteVerdict:
    name: str
    passed: bool                    # exit 0, no unexplained failure
    known: list[str] = field(default_factory=list)
    new: list[str] = field(default_factory=list)
    crashed_unexplained: str | None = None
    returncode: int | None = None
    timed_out: bool = False


def judge_suite(result: dict, pin_index: dict[str, set[str]]) -> SuiteVerdict:
    name = result["name"]
    rc = result["returncode"]
    combined = (result.get("stdout") or "") + "\n" + (result.get("stderr") or "")
    if result.get("timed_out"):
        return SuiteVerdict(name=name, passed=False, returncode=None, timed_out=True,
                            crashed_unexplained="timed out")
    if rc == 0:
        return SuiteVerdict(name=name, passed=True, returncode=0)

    known_labels = pin_index.get(name, set())
    labels = parse_fail_labels(combined)
    if labels:
        known = [l for l in labels if l in known_labels]
        new = [l for l in labels if l not in known_labels]
        return SuiteVerdict(name=name, passed=not new, known=known, new=new, returncode=rc)

    label = crash_label(combined)
    if label is not None and label in known_labels:
        return SuiteVerdict(name=name, passed=True, known=[label], returncode=rc)
    return SuiteVerdict(name=name, passed=False, returncode=rc,
                        crashed_unexplained=label or "non-zero exit, no label found")


def pin_stale_entries(pin_index: dict[str, set[str]], verdicts: list[SuiteVerdict],
                      ran_suite_names: set[str]) -> list[tuple[str, str]]:
    """Pinned `(suite, label)` pairs never seen as KNOWN in this run, for a
    suite that DID run. A pinned entry whose suite wasn't run at all this
    time (an untouched `--fast` skip) is never "stale". It was simply not
    checked."""
    seen_known = {(v.name, label) for v in verdicts for label in v.known}
    stale = []
    for suite, labels in pin_index.items():
        if suite not in ran_suite_names:
            continue
        for label in labels:
            if (suite, label) not in seen_known:
                stale.append((suite, label))
    return stale


# ------------------------------------------------------------------- reporting

def _today() -> str:
    return date.today().isoformat()


def write_report(path: str, *, verdicts: list[SuiteVerdict], pin: dict, fast: bool,
                 stale: list[tuple[str, str]], all_green: bool) -> None:
    os.makedirs(os.path.dirname(path), exist_ok=True)
    doc = {
        "tool": "test_all", "mode": "fast" if fast else "full", "pin_base_sha": pin.get("base_sha"),
        "suites": [{"name": v.name, "passed": v.passed, "known": v.known, "new": v.new,
                   "returncode": v.returncode, "timed_out": v.timed_out,
                   "crashed_unexplained": v.crashed_unexplained} for v in verdicts],
        "pin_stale": [{"suite": s, "label": l} for s, l in stale],
        "all_green": all_green,
    }
    with open(path, "w", encoding="utf-8") as f:
        json.dump(doc, f, indent=2, sort_keys=False)
        f.write("\n")


def print_table(verdicts: list[SuiteVerdict]) -> None:
    width = max((len(v.name) for v in verdicts), default=10)
    for v in sorted(verdicts, key=lambda v: v.name):
        if v.timed_out:
            status = "TIMEOUT"
        elif v.passed and not v.known:
            status = "pass"
        elif v.passed and v.known:
            status = f"KNOWN ({len(v.known)})"
        else:
            status = f"FAIL (new {len(v.new)})" if v.new else f"FAIL ({v.crashed_unexplained})"
        print(f"{v.name:<{width}}  {status}")
        for label in v.known:
            print(f"{'':<{width}}    KNOWN: {label}")
        for label in v.new:
            print(f"{'':<{width}}    NEW FAILED: {label}")


# ------------------------------------------------------------------------ main

def run(*, fast: bool) -> tuple[list[SuiteVerdict], dict, list[tuple[str, str]], str, bool]:
    pin = load_pin()
    pin_index = _pin_index(pin)
    suites = discover_suites()
    if fast:
        suites = [s for s in suites if not s.fast_skip]
    sandbox_dir = _make_sandbox_dir()
    try:
        results: list[dict] = []
        with concurrent.futures.ThreadPoolExecutor(max_workers=MAX_WORKERS) as pool:
            futures = {pool.submit(_run_one, s, sandbox_dir): s for s in suites}
            for fut in concurrent.futures.as_completed(futures):
                results.append(fut.result())
    finally:
        shutil.rmtree(sandbox_dir, ignore_errors=True)

    by_name = {r["name"]: r for r in results}
    verdicts = [judge_suite(by_name[s.name], pin_index) for s in suites]
    ran_names = {s.name for s in suites}
    stale = pin_stale_entries(pin_index, verdicts, ran_names)

    new_failures = [l for v in verdicts for l in v.new]
    unexplained = [v for v in verdicts if v.crashed_unexplained and not v.passed]
    all_green = not new_failures and not unexplained and not stale

    report_path = os.path.join(REPO_ROOT, "tools", "ingest", "runs", f"{_today()}-test-all.json")
    write_report(report_path, verdicts=verdicts, pin=pin, fast=fast, stale=stale, all_green=all_green)
    return verdicts, pin, stale, report_path, all_green


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--fast", action="store_true",
                        help="skip vitest and tools/finder; the exit code still gates on NOT GREEN")
    args = parser.parse_args(argv)

    verdicts, pin, stale, report_path, all_green = run(fast=args.fast)
    print_table(verdicts)

    for suite, label in stale:
        print(f"pin stale: {suite}: {label!r} is pinned but no longer prints", file=sys.stderr)
    for v in verdicts:
        if v.crashed_unexplained and not v.passed:
            print(f"UNEXPLAINED: {v.name} exited {v.returncode}: {v.crashed_unexplained}",
                 file=sys.stderr)

    passed = sum(1 for v in verdicts if v.passed and not v.known)
    known_count = sum(len(v.known) for v in verdicts)
    new_count = sum(len(v.new) for v in verdicts)

    if all_green:
        print(f"ALL GREEN: {passed} passed, {new_count} new failed, {known_count} known "
             f"(BASE-0 pin) across {len(verdicts)} suites (report {report_path})")
        return 0

    print(f"NOT GREEN: {passed} passed, {new_count} new failed, {known_count} known, "
         f"{len(stale)} stale pin entries across {len(verdicts)} suites (report {report_path})")
    # F26.4 fix: this used to read `0 if args.fast else 1`, so a `--fast`
    # run printed NOT GREEN and still exited 0 (a sales-magnet run printed
    # "NOT GREEN: 95 passed, 2 new failed ..." then exited 0, silently
    # passing a caller that only checks the exit code, e.g. a CI gate or
    # another script's `&&`). `--fast` only ever decided WHICH suites run
    # (skip vitest and tools/finder); it must never decide whether a non-
    # ALL-GREEN summary is allowed to exit 0. Exit code now depends only
    # on `all_green`, in both modes.
    return 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
