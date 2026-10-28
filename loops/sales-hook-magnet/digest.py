#!/usr/bin/env python3
"""Read-only status digest for the sales-hook-magnet loop (F26.1).

Prints one line per acceptance criterion (F1.1 .. F26.6), grouped under
`# DS<k>` headers, a deploy-drift line, then a one-line summary.

This script never writes to the repo or to a live system. It never
flips, approves, pushes, sends or deploys anything; it only reads
loops/sales-hook-magnet/digest_checks.tsv, the loop's evidence/ files,
and (for repeat-tagged, already-flipped criteria) re-runs each row's
own read-only recheck command.

Env overrides:
  DIGEST_LOOP_DIR  the loop folder to read (evidence/, digest_checks.tsv,
                   GOAL.txt). Defaults to this script's own directory.
                   Used by test_digest.sh to point at a scratch copy.

Recheck commands may reference variables from evidence/vars.env
(B1, B2, B3, L3, CANARY_E, KEPT_CANARY_E, CID_L4..CID_L1, T, ...). That
file is parsed (KEY=VALUE lines) and merged into the recheck's
environment; it is never printed.
"""
import argparse
import csv
import datetime
import glob
import os
import re
import subprocess
import sys

RECHECK_TIMEOUT_S = 120
KEY_OUTPUT_CAP = 160
DOOR_CODES = {"D8", "D9", "D10", "F1.8a", "F10.6", "FINAL"}

# A row's expect value uses this exact idiom to mean "the command's output
# must be entirely empty (or whitespace)". \A and \Z anchor the whole string
# regardless of re.MULTILINE, so (unlike a bare '^$') it is never satisfied
# by the zero-width "empty line" that MULTILINE finds right after a trailing
# newline in otherwise non-empty output.
EMPTY_OUTPUT_EXPECT = r"\A\s*\Z"

# The idiom for "run one or more test/selftest modules and require every one
# to report success". Unlike most rows (grep/diff-style checks, many of
# which rely on a tool's own found/not-found exit convention where 0 can
# mean either "good" or "bad" depending on the row), these commands are
# python test runners whose own exit code already means 0 = every check in
# this invocation passed. For these specific rows only, a matching PASS
# also requires rc == 0, so a module that prints a failing line (but still
# contains the word "ok" or "pass" somewhere, e.g. inside "broken" or
# "hook") is never misread as PASS.
TEST_RUNNER_EXPECT = r"\b(pass|ok|passed)\b"

_VAR_TOKEN_RE = re.compile(r"\$\{([A-Za-z_][A-Za-z0-9_]*)\}|\$([A-Za-z_][A-Za-z0-9_]*)")


def expand_expect_vars(expect, vars_env):
    """Substitute $VAR / ${VAR} tokens in an expect regex with the literal,
    regex-escaped value from vars.env (or the process environment), so a
    row's expect can reference a recheck variable (F21.8's $C, etc.)
    without the bare '$' being read as a regex end-of-line anchor."""

    def repl(m):
        name = m.group(1) or m.group(2)
        val = vars_env.get(name, os.environ.get(name, ""))
        return re.escape(val)

    return _VAR_TOKEN_RE.sub(repl, expect)


def loop_dir():
    override = os.environ.get("DIGEST_LOOP_DIR")
    if override:
        return os.path.abspath(override)
    return os.path.dirname(os.path.abspath(__file__))


def read_tsv(path):
    """Read digest_checks.tsv, skipping blank lines and '#'-prefixed comment
    lines (e.g. a line citing prd-full's Re-check table for a specific row)
    before csv.DictReader ever sees them, so a comment never becomes a
    bogus criterion row.

    quoting=csv.QUOTE_NONE: several expect columns are regexes that start
    or are full of literal '"' characters (F21.3's '"commit":...', F21.8's
    '\\"$C\\"', etc). csv's default QUOTE_MINIMAL treats '"' as the quote
    character regardless of delimiter, so a field that happens to start
    with '"' gets that leading quote silently eaten (and the rest of its
    quote-balancing logic can mangle the field further) -- a tab-delimited
    file has no need for '"'-quoting at all, so it is disabled outright.
    """
    rows = []
    with open(path, newline="") as f:
        lines = [l for l in f if l.strip() and not l.lstrip().startswith("#")]
    reader = csv.DictReader(lines, delimiter="\t", quoting=csv.QUOTE_NONE)
    for r in reader:
        rows.append(r)
    return rows


def parse_vars_env(path):
    env = {}
    if not os.path.exists(path):
        return env
    with open(path) as f:
        for line in f:
            line = line.strip()
            if not line or line.startswith("#"):
                continue
            if line.startswith("export "):
                line = line[len("export "):]
            if "=" not in line:
                continue
            k, v = line.split("=", 1)
            k = k.strip()
            v = v.strip()
            if len(v) >= 2 and v[0] == v[-1] and v[0] in "\"'":
                v = v[1:-1]
            if k:
                env[k] = v
    return env


def parse_waiting(path):
    """Lines: F#.n|<system>|<UTC ISO time>."""
    out = {}
    if not os.path.exists(path):
        return out
    with open(path) as f:
        for line in f:
            line = line.strip()
            if not line or line.startswith("#"):
                continue
            parts = line.split("|")
            if len(parts) != 3:
                continue
            crit, system, when = (p.strip() for p in parts)
            out[crit] = (system, when)
    return out


def parse_iso(ts):
    ts = ts.strip()
    try:
        if ts.endswith("Z"):
            ts = ts[:-1] + "+00:00"
        return datetime.datetime.fromisoformat(ts)
    except Exception:
        return None


def is_future(ts):
    dt = parse_iso(ts)
    if dt is None:
        return False
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=datetime.timezone.utc)
    now = datetime.datetime.now(datetime.timezone.utc)
    return dt > now


def door_approved(approvals_text, door):
    if not approvals_text:
        return False
    # a line "naming that door": the door code appears as a whole token
    pat = re.compile(r"(?<![A-Za-z0-9_.])" + re.escape(door) + r"(?![A-Za-z0-9_.])")
    for line in approvals_text.splitlines():
        if pat.search(line):
            return True
    return False


def find_verify(evidence_path, crit):
    """Return (flipped, verify_time) for evidence/<crit>.txt."""
    if not os.path.exists(evidence_path):
        return False, None
    text = open(evidence_path, errors="replace").read()
    pat = re.compile(r"^VERIFY " + re.escape(crit) + r"\b.*$", re.MULTILINE)
    m = pat.search(text)
    if not m:
        return False, None
    line = m.group(0)
    # Expected form (F26.5): "VERIFY F#.n · verifier <label> · at <UTC time>".
    # Fall back to a looser "at <time>" match for minor formatting drift
    # (missing middot, extra spacing) instead of re-trying the same split.
    time_m = re.search(r"·\s*at\s+(\S.*)$", line)
    if not time_m:
        time_m = re.search(r"\bat\s+(\S.*)$", line)
    if time_m:
        return True, time_m.group(1).strip()
    return True, None


def cap(s, n=KEY_OUTPUT_CAP):
    s = re.sub(r"\s+", " ", s or "").strip()
    if len(s) > n:
        s = s[: n - 3] + "..."
    return s


def run_recheck(cmd, cwd, env, timeout=RECHECK_TIMEOUT_S):
    try:
        # pipefail so "real_check | tail -1"-style rows report the real
        # check's exit code, not tail's (which almost always succeeds).
        # This only changes what rc *is*; only TEST_RUNNER_EXPECT rows in
        # status_for_row ever act on it.
        proc = subprocess.run(
            ["bash", "-c", "set -o pipefail; " + cmd],
            cwd=cwd,
            env=env,
            capture_output=True,
            text=True,
            timeout=timeout,
        )
        out = (proc.stdout or "") + (("\n" + proc.stderr) if proc.stderr else "")
        return proc.returncode, out
    except subprocess.TimeoutExpired:
        return 124, f"recheck timed out after {timeout}s"
    except Exception as exc:  # never crash the digest on a bad recheck
        return 1, f"recheck error: {exc}"


def newest_test_all_report():
    paths = sorted(glob.glob("tools/ingest/runs/*-test-all.json"))
    return paths[-1] if paths else None


def human_age(path):
    try:
        mtime = os.path.getmtime(path)
    except OSError:
        return "unknown age"
    secs = max(0, int(datetime.datetime.now().timestamp() - mtime))
    if secs < 90:
        return f"{secs}s ago"
    mins = secs // 60
    if mins < 90:
        return f"{mins}m ago"
    hours = mins // 60
    if hours < 48:
        return f"{hours}h ago"
    return f"{hours // 24}d ago"


QUICK_REPORT_STALE_HOURS = 24


def _new_failed_from_summary(summary):
    """Parse 'N new failed' out of a summary string. Returns None if the
    phrase isn't present. Anchored on the digit run so '10 new failed'
    is never read as containing '0 new failed' (a substring, not a
    zero count)."""
    m = re.search(r"(\d+)\s+new failed", summary)
    if not m:
        return None
    return int(m.group(1))


def quick_test_all_status():
    path = newest_test_all_report()
    if not path:
        return "FAIL", "no tools/ingest/runs/*-test-all.json report found"
    import json

    try:
        d = json.load(open(path))
    except Exception as exc:
        return "FAIL", f"unreadable report {path}: {exc}"
    summary = d.get("summary") or d.get("line") or ""
    if not summary:
        passed = d.get("passed")
        new_failed = d.get("new_failed", d.get("new failed"))
        known = d.get("known")
        suites = d.get("suites")
        if passed is not None:
            summary = (
                f"ALL GREEN: {passed} passed, {new_failed} new failed, "
                f"{known} known (BASE-0 pin) across {suites} suites"
            )
    zero = new_failed_zero(d)
    if not zero and summary:
        parsed = _new_failed_from_summary(summary)
        zero = parsed == 0

    secs = None
    try:
        secs = max(0, int(datetime.datetime.now().timestamp() - os.path.getmtime(path)))
    except OSError:
        pass
    stale = secs is not None and secs > QUICK_REPORT_STALE_HOURS * 3600

    if stale:
        status = "FAIL"
        note = f" -- stale (>{QUICK_REPORT_STALE_HOURS}h old); run the full suite"
    elif zero:
        status = "PASS"
        note = ""
    else:
        status = "FAIL"
        note = ""
    return status, f"{summary} (report {path}) {human_age(path)}{note}"


def new_failed_zero(d):
    for key in ("new_failed", "new failed"):
        if key in d:
            try:
                return int(d[key]) == 0
            except Exception:
                return False
    return False


def build_env(base_env, vars_env):
    env = dict(base_env)
    env.update(vars_env)
    return env


def status_for_row(row, evidence_dir, waiting, approvals_text, vars_env, quick, repo_cwd):
    crit = row["criterion"]
    ds = row["ds"]
    tag = row["tag"]
    door = row["door"]
    recheck = row["recheck"]
    expect = row["expect"]

    if tag == "withdrawn":
        return None  # printed nowhere, counted nowhere

    ev_path = os.path.join(evidence_dir, f"{crit}.txt")
    flipped, verify_time = find_verify(ev_path, crit)

    if flipped:
        if tag == "recorded":
            return "RECORDED", crit, (verify_time or "unknown time")
        # tag == repeat: run the recheck
        if crit == "F21.5" and quick:
            status, detail = quick_test_all_status()
            return status, crit, detail
        cmd = recheck
        if quick and "npx vitest run" in cmd:
            # Never claim this suite passed when it was never run.
            return "TODO", crit, "not verified this run: vitest skipped in --quick"
        env = build_env(dict(os.environ), vars_env)
        rc, out = run_recheck(cmd, repo_cwd, env)
        # A leading '!' means "this pattern must be ABSENT" (F10.6: a row
        # passes only when some error line never appears). Strip it before
        # expanding $VAR tokens or compiling the regex, then invert the
        # match below instead of just negating a bare substring check, so
        # a negative row still benefits from var-expansion and regex syntax.
        raw_expect = expect.strip()
        negate = raw_expect.startswith("!")
        expect_body = raw_expect[1:] if negate else expect
        live_expect = expand_expect_vars(expect_body, vars_env)
        try:
            m = re.search(live_expect, out, re.MULTILINE)
        except re.error:
            m = None
            matched = live_expect.strip() in out
        else:
            matched = m is not None
        content_ok = (not matched) if negate else matched
        needs_rc = expect.strip() == TEST_RUNNER_EXPECT
        ok = content_ok and (rc == 0 if needs_rc else True)
        if ok:
            if negate:
                key = f"absent: {expect_body.strip()}"
            else:
                key = m.group(0) if m else (out.strip().splitlines()[-1] if out.strip() else "")
            return "PASS", crit, cap(key)
        first_line = next((l for l in out.splitlines() if l.strip()), "(no output)")
        if not content_ok:
            if negate:
                return "FAIL", crit, cap(f"present: {first_line}")
            return "FAIL", crit, cap(first_line)
        return "FAIL", crit, cap(f"exit {rc}: {first_line}")

    # not flipped
    if crit in waiting:
        system, when = waiting[crit]
        if is_future(when):
            return "WAITING", crit, f"{system} until {when}"

    if door != "-" and door in DOOR_CODES:
        if not door_approved(approvals_text, door):
            return "GATED", crit, door

    return "TODO", crit, ds


LAMBDA_SAFE_KEYS = {"GTM_COMMIT", "MAGNET_REPLY", "REPLY_AUTOSEND", "CALL_PREP"}


def lambda_commit(fn):
    try:
        proc = subprocess.run(
            [
                "aws",
                "lambda",
                "get-function-configuration",
                "--function-name",
                fn,
                "--query",
                "Environment.Variables.GTM_COMMIT",
                "--output",
                "text",
            ],
            capture_output=True,
            text=True,
            timeout=30,
        )
        val = (proc.stdout or "").strip()
        if proc.returncode != 0 or not val or val.lower() == "none":
            return None
        return val
    except Exception:
        return None


def is_ancestor(sha, repo_cwd, ref="origin/main"):
    try:
        proc = subprocess.run(
            ["git", "merge-base", "--is-ancestor", sha, ref],
            cwd=repo_cwd,
            capture_output=True,
            text=True,
            timeout=30,
        )
        return proc.returncode == 0
    except Exception:
        return False


SHA40_RE = re.compile(r"^[0-9a-f]{40}$")


def parse_last_prod_deploy(lines):
    """Return (sha, mode) for the LAST deploys.txt line that targets prod,
    or None if there is no prod line at all. dev lines are ignored outright
    (this check is only about the prod Lambdas gtm-ingest/gtm-reply-agent).

    Two line shapes are accepted:
      - the real format the prod deploy script appends (CONTEXT.md §7 step
        11): '<UTC ts> <env> <sha> <forward|rollback>', e.g.
        '2026-10-28T14:59:18Z prod c0a41431...  forward'. The sha is the
        40-hex third token; the mode is the fourth token.
      - the older test-fixture format, kept for existing fixtures: a line
        whose first token is a 40-hex sha and that mentions 'prod'
        somewhere (e.g. '<sha>  deploy to prod'). Such a line is treated
        as a rollback line only if it also mentions 'rollback' (mirrors
        the original single-sha rollback fixtures); otherwise forward.
    """
    last = None
    for line in lines:
        tokens = line.split()
        if not tokens:
            continue
        if (
            len(tokens) >= 4
            and tokens[1] in ("prod", "dev")
            and SHA40_RE.match(tokens[2])
            and tokens[3] in ("forward", "rollback")
        ):
            if tokens[1] == "prod":
                last = (tokens[2], tokens[3])
            continue
        if SHA40_RE.match(tokens[0]) and "prod" in line.lower():
            mode = "rollback" if "rollback" in line.lower() else "forward"
            last = (tokens[0], mode)
    return last


def deploy_drift_line(evidence_dir, repo_cwd):
    ingest_commit = lambda_commit("gtm-ingest")
    reply_commit = lambda_commit("gtm-reply-agent")
    deploys_path = os.path.join(evidence_dir, "deploys.txt")

    def no_deploy_recorded():
        val = ingest_commit or reply_commit or "none"
        return f"deploy-drift TODO no loop deploy recorded yet (prod GTM_COMMIT {val})"

    if not os.path.exists(deploys_path):
        return no_deploy_recorded()

    lines = [l.strip() for l in open(deploys_path) if l.strip()]
    if not lines:
        return no_deploy_recorded()

    last_prod = parse_last_prod_deploy(lines)
    if last_prod is None:
        return no_deploy_recorded()
    expected_sha, mode = last_prod

    # After a recorded rollback, <prod-0 sha> is accepted instead of the
    # last prod deploy's sha (prd-full F26). prod-0 lives on
    # origin/pre-loop-prod, never on origin/main, so the ancestor check
    # below must also switch targets for this branch -- otherwise a
    # correct rollback always reads FAIL ("not an ancestor of origin/main").
    ancestor_ref = "origin/main"
    if mode == "rollback":
        p0 = os.path.join(evidence_dir, "BASE-0", "prod-0-sha.txt")
        if os.path.exists(p0):
            expected_sha = open(p0).read().strip()
            ancestor_ref = "origin/pre-loop-prod"

    problems = []
    for name, commit in (("gtm-ingest", ingest_commit), ("gtm-reply-agent", reply_commit)):
        if not commit:
            problems.append(f"{name}: GTM_COMMIT missing")
            continue
        if not is_ancestor(commit, repo_cwd, ancestor_ref):
            problems.append(f"{name}: {commit} not an ancestor of {ancestor_ref}")
            continue
        if commit != expected_sha:
            problems.append(f"{name}: {commit} != {expected_sha}")

    if problems:
        return "deploy-drift FAIL " + "; ".join(problems)
    return (
        f"deploy-drift PASS gtm-ingest={ingest_commit} · "
        f"gtm-reply-agent={reply_commit} · expected={expected_sha}"
    )


def main(argv):
    ap = argparse.ArgumentParser(add_help=False)
    ap.add_argument("--quick", action="store_true")
    args = ap.parse_args(argv)

    ldir = loop_dir()
    evidence_dir = os.path.join(ldir, "evidence")
    tsv_path = os.path.join(ldir, "digest_checks.tsv")
    repo_cwd = os.getcwd()

    rows = read_tsv(tsv_path)
    waiting = parse_waiting(os.path.join(evidence_dir, "waiting.txt"))
    approvals_path = os.path.join(evidence_dir, "approvals.md")
    approvals_text = (
        open(approvals_path, errors="replace").read() if os.path.exists(approvals_path) else ""
    )
    vars_env = parse_vars_env(os.path.join(evidence_dir, "vars.env"))

    groups = {}
    order = []
    for row in rows:
        ds = row["ds"]
        if ds not in groups:
            groups[ds] = []
            order.append(ds)
        groups[ds].append(row)

    def ds_key(d):
        m = re.match(r"DS(\d+)", d)
        return int(m.group(1)) if m else 999

    counts = {"PASS": 0, "FAIL": 0, "GATED": 0, "WAITING": 0, "RECORDED": 0, "TODO": 0}
    out_lines = []
    for ds in sorted(order, key=ds_key):
        group_lines = []
        for row in groups[ds]:
            result = status_for_row(
                row, evidence_dir, waiting, approvals_text, vars_env, args.quick, repo_cwd
            )
            if result is None:
                continue  # withdrawn
            status, crit, detail = result
            counts[status] += 1
            group_lines.append(f"{status} {crit} {cap(detail)}")
        if group_lines:
            out_lines.append(f"# {ds}")
            out_lines.extend(group_lines)

    for line in out_lines:
        print(line)

    print(deploy_drift_line(evidence_dir, repo_cwd))

    summary = (
        f"PASS {counts['PASS']} · FAIL {counts['FAIL']} · "
        f"GATED {counts['GATED']} · WAITING {counts['WAITING']} · "
        f"RECORDED {counts['RECORDED']}"
    )
    if counts["TODO"] > 0:
        summary += f" · TODO {counts['TODO']}"
    print(summary)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
