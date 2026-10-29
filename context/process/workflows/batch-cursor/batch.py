#!/usr/bin/env python3
"""EXPERIMENTAL (2026-10-13): one 25-account batch as fixed steps, for a Cursor
cloud agent running a Grok model. The production path is unchanged:
context/process/workflows/batch/ + batch-to-review-v5.js (Claude Code).

Why a script: Cursor has no equivalent of Claude Code's Workflow tool, and on
10-12 the agents that babysat long commands (the email-lookup rounds) returned
mid-run and killed them in 5 of 7 batches. Here every fixed step is plain code
and the agent only does what needs judgment: listing research, sales email 1
(`python3 -m tools.research email1 prepare|ingest|verify-prepare|verify-ingest`),
hook research, hook writing, the judge, and the report. Each stage is idempotent,
writes its state, and checkpoint-commits this batch's run files, so a lost VM
loses nothing that was pushed.

    batch.py init  --label exp-oct13 --batch b1 --today 2026-10-13 [--plan-today D] [--round] [--linkedin] ...
    batch.py go    <stage>          # start a stage in the background, return at once
    batch.py wait  [--max-seconds 540]   # exit 0 done, 3 still running, 1 failed
    batch.py run   <stage>          # same stage in the foreground
    batch.py status                 # where the batch is and the next task
    batch.py commit                 # checkpoint commit + push of this batch's files, then a Batches tab sync
    batch.py check [--sheet-snapshot PATH] [--linkedin] [--plan-today D] [--out PATH]
                                    # secrets, python, sheet source, P for the plan day, engine, vendor health,
                                    # the spend guard, git push
    batch.py snapshot-sheet --out PATH --month 'Oct 2026'   # on a machine with gsheets

Stages, in order (status prints which comes next):
    prepare      sweep, pick (this one batch), find, bank, plan, listings prepare
                 -> task: listings
    contact      listings ingest, contact rounds, frozen final plan, last round,
                 coverage; listings prepare for uncovered accounts if any
                 -> task: listings (round 2) or email1 + identify
    contact2     only after a round-2 listings task: ingest, re-freeze, last round
                 -> task: email1 + identify
    hooks-write  ingest identify, prepare write, ingest email1, verify-prepare
                 -> task: write + verify1 (or straight to judge/finish)
    hooks-judge  ingest write, prepare judge, verify-ingest email1 -> task: judge
    finish       ingest judge, stamp hooks, render to Attio review (--vars
                 the verified email1, if any), batch-index row, summary
                 -> task: report

Round mode (DESIGN-v3, `init --round`): round.py runs the shared steps once for
4 batches (one pick, one find.sh, one bank), then 4 of these pipelines run in
parallel in ONE checkout. prepare then never picks, finds, banks or pulls; every
plan holds the plan lock (the plan files are shared) and every commit the git
lock (one index). `--linkedin` adds the presence read and the LinkedIn queue.

The planner sheet's Batches tab shows each batch's stage (batch_log.py). This
process changes the batch state, so it commits and pushes it first, then syncs
the tab in the background (sync_point): at every stage start and end, every
email-lookup round start, and the freeze. A laptop that pulls then sees what
the sheet shows. A failed sync is one line in the batch log, never a failed stage.
"""
from __future__ import annotations

import argparse
import contextlib
import fcntl
import glob
import io
import json
import math
import os
import re
import shutil
import signal
import socket
import subprocess
import sys
import tempfile
import time
from datetime import date, datetime, timedelta, timezone

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, '..', '..', '..', '..'))
W = 'context/process/workflows/batch'
X = 'context/process/workflows/batch-cursor'
RUNS = 'tools/planner/runs'
# Which batch this checkout is running. Machine-local, never committed: two
# machines running two batches would otherwise fight over one file in git.
POINTER = os.environ.get('BATCH_POINTER') or os.path.join(ROOT, RUNS, 'cursor-batch-current.json')

STAGES = ('prepare', 'contact', 'contact2', 'hooks-write', 'hooks-judge', 'finish')
MAX_ROUNDS_DEFAULT = 6        # the round cap in force (a 3-round cap is proposed, not approved)
BUDGET_DEFAULT = 2.00         # email-lookup dollars per batch, all rounds
CAP_PER_PICK = 0.10           # lookup cap per pick in a round (5-vendor waterfall)
PRESENCE_CAP_USD = '0.25'     # the LinkedIn presence read's cap, as in v5
# The first listings task also covers every account with a person still waiting
# on an email lookup (p2 contact list), not only the accounts p2 planned facts
# for. Every round 10-14..10-22 had a second listings wave of 1-4 firms per batch
# (66 firms, all of them such accounts): a found email let the re-plan move a
# podcast/mentorship/content person onto sales at an account nobody researched.
# Up front costs ~$0.4 a firm; the late wave cost ~$3 a job and 7-11 min.
# Off switch: LISTINGS_COVER_CONTACT=0 (p2 facts-needed only, listings2 as before).
LISTINGS_COVER_CONTACT = os.environ.get('LISTINGS_COVER_CONTACT', '1') != '0'
PRESENCE_POLL_S = 10          # contact waits for the background presence read...
PRESENCE_WAIT_S = 25 * 60     # ...at most this long (a read normally takes 1-3 min)
PUSH_RETRY_S = 3
CHECKPOINT_BODY = 'Run files only, written by context/process/workflows/batch-cursor/batch.py.'
LOG_SYNC_MIN_S = 120          # batch_log.py schedules one trailing sync for a call it skips


def now() -> str:
    return datetime.now(timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')


# ------------------------------------------------------------------ state

def state_path(s: dict) -> str:
    return os.path.join(ROOT, RUNS, f"{s['plan_date']}-{s['B']}-cursor-state.json")


def log_path(s: dict) -> str:
    return os.path.join(ROOT, RUNS, f"{s['plan_date']}-{s['B']}-cursor.log")


def load() -> dict:
    if not os.path.exists(POINTER):
        sys.exit('no batch initialised: run batch.py init first')
    with open(POINTER) as f:
        ptr = json.load(f)
    with open(os.path.join(ROOT, ptr['state'])) as f:
        return json.load(f)


def save(s: dict) -> None:
    s['updated'] = now()
    tmp = state_path(s) + '.tmp'
    with open(tmp, 'w') as f:
        json.dump(s, f, indent=1)
    os.replace(tmp, state_path(s))


def mark(s: dict, stage: str, status: str, **extra) -> None:
    st = s['stages'].setdefault(stage, {})
    if status == 'running':
        st.pop('error', None)      # a re-run after a failure: the old error no longer applies
    st['status'] = status
    st[{'running': 'started', 'done': 'ended', 'failed': 'ended'}.get(status, 'at')] = now()
    if status == 'running':
        st['host'] = host_id()     # round.py trusts a running pid only on the host that recorded it
    st.update(extra)
    s['current'] = stage
    save(s)


# ------------------------------------------------------------------ shell

def env() -> dict:
    """os.environ (Cursor secrets land here), plus .env when present, plus the
    oauth sheet helper on a machine with no other (sh_code adds the snapshot
    stub only when no real helper exists)."""
    e = dict(os.environ)
    dot = os.path.join(ROOT, '.env')
    if os.path.exists(dot):
        for line in open(dot):
            line = line.strip()
            if line and not line.startswith('#') and '=' in line:
                k, v = line.split('=', 1)
                e.setdefault(k.strip(), v.strip().strip('"').strip("'"))
    # Settings, not secrets: kept out of Cursor's Secrets because its scanner
    # blocks any commit containing a secret's value, and the model name is
    # written into run files (cursor-oct13r5-b5, 10-13). Same values as the box .env.
    for k, v in NON_SECRET_DEFAULTS.items():
        e.setdefault(k, v)
    # 4 parallel batches share one Attio workspace and hit 429s together: the
    # batch tools opt into more patience. The Lambdas keep attio.py's shorter
    # default (a webhook wants a fast 200; the reply agent has 300 s in all).
    for k, v in ATTIO_BATCH_RETRY.items():
        e.setdefault(k, v)
    # A Cursor VM has no ~/bin/gsheets; with a crm@ refresh token in its secrets
    # the oauth helper reads the live sheet, so no snapshot goes stale mid-day.
    if (not e.get('GSHEETS_BIN') and not os.path.exists(os.path.expanduser('~/bin/gsheets'))
            and e.get('GSHEETS_REFRESH_TOKEN')):
        e['GSHEETS_BIN'] = oauth_bin()
    e['PYTHONPATH'] = ROOT + (os.pathsep + e['PYTHONPATH'] if e.get('PYTHONPATH') else '')
    e['PYTHONUNBUFFERED'] = '1'
    return e


def oauth_bin() -> str:
    return os.path.join(ROOT, X, 'gsheets_oauth.py')


def real_sheet_bin(e: dict) -> str | None:
    """The live-sheet helper the planner would run here (it falls back to
    ~/bin/gsheets exactly like this), or None."""
    b = e.get('GSHEETS_BIN') or os.path.expanduser('~/bin/gsheets')
    return b if os.path.exists(b) else None


def sh_code(s: dict, cmd: list[str]) -> tuple[int, str]:
    """One command from the repo root; output appended to the batch log."""
    env_ = env()
    snap = s.get('sheet_snapshot')
    if snap and not real_sheet_bin(env_):        # the real sheet beats the snapshot
        env_['GSHEETS_BIN'] = os.path.join(ROOT, X, 'gsheets_replay.py')
        env_['GSHEETS_SNAPSHOT'] = os.path.join(ROOT, snap)
    with open(log_path(s), 'a') as log:
        log.write(f'\n$ {" ".join(cmd)}   [{now()}]\n')
        log.flush()
        p = subprocess.run(cmd, cwd=ROOT, env=env_, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                           text=True)
        log.write(p.stdout)
        log.write(f'[exit {p.returncode}]\n')
    return p.returncode, p.stdout


def sh(s: dict, cmd: list[str]) -> str:
    """sh_code, and a non-zero exit fails the stage with the output's tail."""
    code, out = sh_code(s, cmd)
    if code != 0:
        raise StageError(f'{" ".join(x for x in cmd[1:5] if x != "-u")} exited {code}:\n' + tail(out))
    return out


def tail(out: str, n: int = 15) -> str:
    return '\n'.join(out.strip().splitlines()[-n:])


def sh_prepare(s: dict, cmd: list[str]) -> str:
    """A research `prepare`: exit 1 with no prompt printed is a clean 'nobody
    eligible' only when it says so ('0 prompts'); anything else fails."""
    code, out = sh_code(s, cmd)
    if code == 0 or (code == 1 and not prompt_paths(out) and re.search(r'\b0 prompts?\b', out)):
        return out
    raise StageError(f'{" ".join(x for x in cmd[1:6] if x != "-u")} exited {code}:\n' + tail(out))


class StageError(RuntimeError):
    pass


def py(*args) -> list[str]:
    return [sys.executable, '-u', *args]


def log_line(s: dict, text: str) -> None:
    with open(log_path(s), 'a') as log:
        log.write(f'{text}   [{now()}]\n')


# ------------------------------------------------------------------ locks

@contextlib.contextmanager
def _flock(path: str, s: dict | None, what: str):
    """flock, not mkdir: the kernel drops it when the holder dies, so a killed
    process never leaves a stale lock. Re-entering it in the same process
    deadlocks (a second fd is a second lock), so callers take it once."""
    t0 = time.time()
    fd = os.open(path, os.O_RDWR | os.O_CREAT, 0o666)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX)
        if s and time.time() - t0 > 1:
            log_line(s, f'[{what}: waited {time.time() - t0:.0f}s]')
        yield
    finally:
        os.close(fd)


def plan_lock(s: dict | None = None):
    """Every plan rewrites the shared <D>-plan/-routing/-research.json, and in a
    round 4 batches plan from one checkout: one plan at a time (also one Attio
    load at a time). Harmless for a lone batch."""
    return _flock(os.environ.get('PLAN_LOCK_PATH') or '/tmp/gtm-hub-plan.flock', s, 'plan lock')


def git_lock(s: dict | None = None):
    """4 batch processes commit from one checkout: one index, one .git/index.lock."""
    return _flock(os.environ.get('GIT_LOCK_PATH') or '/tmp/gtm-hub-git.flock', s, 'git lock')


def stage_lock_path(B: str) -> str:
    return os.path.join(os.environ.get('STAGE_LOCK_DIR') or '/tmp', f'gtm-hub-{B}-stage.flock')


def try_stage_lock(B: str) -> int | None:
    """One stage process per batch per machine, whatever the state file says:
    a stale run record in round.py (or a second `run`) must never start a
    second paid contact stage beside a live one. Returns the held fd, or None
    when another process holds it; the kernel drops it when the holder dies."""
    fd = os.open(stage_lock_path(B), os.O_RDWR | os.O_CREAT, 0o666)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        return fd
    except BlockingIOError:
        os.close(fd)
        return None


# ------------------------------------------------------------------ hosts and processes

def host_id() -> str:
    """This machine and this boot: a pid recorded on a lost VM (or before a
    reboot) is never mistaken for a live process here."""
    h = socket.gethostname()
    try:
        with open('/proc/sys/kernel/random/boot_id') as f:
            h += ':' + f.read().strip()
    except OSError:
        pass
    return h


def proc_alive(pid) -> bool:
    """alive(), but a zombie is dead: our own exited child is reaped first,
    and an orphan nobody reaps (a container whose PID 1 never waits) is
    caught by its ps state, since it still answers kill(pid, 0)."""
    try:
        if os.waitpid(int(pid), os.WNOHANG)[0]:
            return False
    except ChildProcessError:
        pass
    except (OSError, TypeError, ValueError):
        return False
    if not alive(pid):
        return False
    try:
        stat = subprocess.run(['ps', '-o', 'stat=', '-p', str(int(pid))], capture_output=True, text=True).stdout.strip()
    except OSError:
        return True
    return bool(stat) and not stat.startswith('Z')


def spawn_detached(cmd: list[str], log_rel: str) -> int:
    """Start cmd in its own session so it outlives the stage process that
    started it; its exit code lands as the log's last line."""
    with open(os.path.join(ROOT, log_rel), 'a') as log:
        log.write(f'\n$ {" ".join(cmd)}   [{now()}]\n')
        log.flush()
        p = subprocess.Popen(['sh', '-c', '"$@"; echo "[exit $?]"', 'sh', *cmd], cwd=ROOT, env=env(),
                             stdin=subprocess.DEVNULL, stdout=log, stderr=subprocess.STDOUT,
                             start_new_session=True)
    return p.pid


# ------------------------------------------------------------------ parsing (pure)

def prompt_paths(out: str) -> list[str]:
    """Every *.md path a `prepare` printed, absolute."""
    paths = []
    for m in re.finditer(r'(\S+\.md)\b', out):
        p = m.group(1)
        paths.append(p if os.path.isabs(p) else os.path.join(ROOT, p))
    return list(dict.fromkeys(paths))


def run_id(out: str, paths: list[str]) -> str | None:
    m = re.search(r'\brun (\d{4}-\d{2}-\d{2}-\S+)', out)
    if m:
        return m.group(1)
    for p in paths:
        m = re.search(r'tools/research/runs/([^/]+)/', p)
        if m:
            return m.group(1)
    return None


def facts_path(out: str) -> str | None:
    m = re.search(r'\bfacts (\S+\.json)', out)
    return m.group(1) if m else None


def round_cap(n_picks: int, spent: float, budget: float) -> float:
    """0.10 x picks, rounded UP to the cent, never past what is left."""
    cap = math.ceil(CAP_PER_PICK * n_picks * 100 - 1e-9) / 100
    left = math.floor((budget - spent) * 100 + 1e-9) / 100
    return max(0.0, min(cap, left))


def untried(picks: list[dict], tried: set[str]) -> list[dict]:
    return [p for p in picks if p.get('record_id') and p['record_id'] not in tried]


def uncovered(needed: list[dict], fact_rows: list[dict]) -> list[dict]:
    """Accounts the final plan needs facts for with no listing_category in any
    facts file (a re-plan moved a chain head onto an unresearched account)."""
    have = {f.get('account_id') for f in fact_rows if f.get('name') == 'listing_category'}
    return [a for a in needed if a.get('account_id') not in have]


# ------------------------------------------------------------------ files

def rel(*parts) -> str:
    return os.path.join(*parts)


def readj(path: str, default=None):
    full = path if os.path.isabs(path) else os.path.join(ROOT, path)
    if not os.path.exists(full):
        return default
    with open(full) as f:
        return json.load(f)


def writej(path: str, obj) -> None:
    full = path if os.path.isabs(path) else os.path.join(ROOT, path)
    with open(full, 'w') as f:
        json.dump(obj, f, indent=1)


def newest(pattern: str) -> str | None:
    hits = sorted(glob.glob(os.path.join(ROOT, pattern)), key=os.path.getmtime)
    return hits[-1] if hits else None


def gave_up_prompts() -> set[str]:
    """The repo-relative prompts round.py gave up on (env BATCH_GAVE_UP, set
    when it launches a stage); empty outside a round."""
    try:
        v = json.loads(os.environ.get('BATCH_GAVE_UP') or '[]')
    except ValueError:
        return set()
    return {str(x) for x in v} if isinstance(v, list) else set()


def all_given_up(prompts: list[str]) -> bool:
    """round.py gave up on every prompt of this task, so the stage runs with
    what exists instead of failing the batch. Prompts here are absolute (the
    VM that prepared them), the round's list repo-relative."""
    gu = gave_up_prompts()
    return bool(prompts) and all(any(p == g or p.endswith('/' + g) for g in gu) for p in prompts)


def gave_up_note(s: dict, text: str) -> None:
    """Recorded for the summary (the round report names the held picks)."""
    notes = s.setdefault('gave_up_notes', [])
    if text not in notes:
        notes.append(text)
    log_line(s, f'[{text}]')


def parseable(s: dict, files: list[str]) -> list[str]:
    """The response files that are JSON. A given-up prompt can leave a broken
    one behind; the hook ingest would crash on it, where a missing file is
    that batch's own unparseable_response stop (its picks held)."""
    good = []
    for f in files:
        try:
            with open(f) as fh:
                json.load(fh)
            good.append(f)
        except (OSError, ValueError):
            log_line(s, f'[left out {os.path.relpath(f, ROOT)}: not valid JSON]')
    return good


def contact_report(s: dict, k: str) -> dict:
    p = newest(f"tools/finder/runs/*-{s['B']}-c{k}-contact*.json")
    return readj(p, {}) if p else {}


# ------------------------------------------------------------------ steps

def _plan(s: dict, label: str, facts: list[str]) -> str:
    """The plan itself; the caller holds plan_lock."""
    cmd = py('-m', 'tools.planner', 'plan', '--cohort', s['cohort'], '--date', s['plan_date'],
             '--today', s['plan_today'], '--label', label)
    for f in facts:
        cmd += ['--facts', f]
    return sh(s, cmd)


def plan(s: dict, label: str, facts: list[str]) -> str:
    with plan_lock(s):
        return _plan(s, label, facts)


def freeze(s: dict, label: str, facts: list[str]) -> dict:
    """Plan, then copy the shared plan files to this batch's frozen copies, all
    inside ONE plan lock: a sibling batch's plan in between would overwrite the
    shared files before they are copied."""
    D, f = s['plan_date'], s['final']
    with plan_lock(s):
        _plan(s, label, facts)
        for src, dst in ((f'{RUNS}/{D}-plan.json', f['plan']), (f'{RUNS}/{D}-routing.json', f['routing']),
                         (f'{RUNS}/{D}-research.json', f['research'])):
            shutil.copyfile(os.path.join(ROOT, src), os.path.join(ROOT, dst))
        fp = readj(f['plan'], {})
        if fp.get('cohort_path') != s['cohort']:
            raise StageError(f"frozen plan's cohort_path is {fp.get('cohort_path')}, not {s['cohort']}")
    picks = fp.get('picks') or []
    return {'final_picks': len(picks), 'with_email': sum(1 for p in picks if p.get('email'))}


def merged_listing_facts(s: dict) -> str | None:
    """The single source of listing facts: the one file when only one listing
    pass ran, else the merged `{T}-{B}-listings-all-facts.json` (built once,
    reused on a restart). Shared by plan_facts and prep_writes so the planner
    and email1 prepare are handed the exact same listing facts file (F8.8)."""
    facts = s['facts']
    if not facts:
        return None
    if len(facts) == 1:
        return facts[0]
    T, B = s['today'], s['B']
    allf = f'tools/research/runs/{T}-{B}-listings-all-facts.json'
    if not os.path.exists(os.path.join(ROOT, allf)):
        merged = readj(facts[0], {})
        merged = dict(merged, facts=[r for p in facts for r in (readj(p, {}) or {}).get('facts') or []])
        writej(allf, merged)
    return allf


def plan_facts(s: dict) -> list[str]:
    """Listing facts (merged when a round-2 listings pass ran) plus the
    LinkedIn presence verdicts plus this round's hiring facts, for f1, the
    re-plans and the final plans (F8.8). Not p2 (it runs before the read).
    email1 prepare reads `email1_facts(s)` instead: it never gets presence
    (there's no hook/magnet line a LinkedIn verdict feeds), but every file it
    IS handed must still be one of this list's, or email1 stops everyone
    with email1:bad_input (CONTEXT SS4.2)."""
    out = []
    mf = merged_listing_facts(s)
    if mf:
        out.append(mf)
    if s.get('presence_facts'):
        out.append(s['presence_facts'])
    hf = hiring_facts_file(s['label'])
    if hf:
        out.append(hf)
    return out


def email1_facts(s: dict) -> list[str]:
    """The subset of plan_facts(s) email1 prepare actually reads: listing
    facts (merged) and this round's hiring facts, never LinkedIn presence
    (F8.8, F11.10)."""
    mf = merged_listing_facts(s)
    hf = hiring_facts_file(s['label'])
    return [p for p in (mf, hf) if p]


def tried_ids(s: dict) -> set[str]:
    D, B = s['plan_date'], s['B']
    ids: set[str] = set()
    for p in [f'{RUNS}/{D}-{B}-f1-contact.json'] + sorted(
            os.path.relpath(x, ROOT) for x in glob.glob(os.path.join(ROOT, RUNS, f'{D}-{B}-c*-input.json'))):
        for row in readj(p, []) or []:
            if row.get('record_id'):
                ids.add(row['record_id'])
    return ids


def contact_round(s: dict, k: int, input_path: str, n: int) -> dict:
    """Round k on input_path. A round already recorded is a no-op; a round
    whose report exists but was never recorded (the VM died right after it)
    is adopted; anything else runs, under the same label on a re-run, which
    reuses the finds that label already paid for (contact.py _SavedFinds)."""
    c = s['contact']
    if any(r['round'] == k for r in c['by_round']):
        return {}
    cap = round_cap(n, c['spend'], s['budget'])
    rep = contact_report(s, str(k))
    if rep:
        c['notes'].append(f'round {k}: adopted the report a lost run wrote')
    elif cap < 0.01:
        c['notes'].append(f'round {k}: skipped, the ${s["budget"]:.2f} batch budget is spent')
        return {}
    else:
        # The Batches tab's "email round k of N" (the highest round started).
        c['round_started'], c['round_started_at'] = k, now()
        save(s)
        log_line(s, f"[commit: {sync_point(s, f'email round {k} started')}]")
        sh(s, py('-m', 'tools.finder', 'contact', '--picks', input_path, '--label', f"{s['B']}-c{k}",
                 '--cap-usd', f'{cap:.2f}', '--apply'))
        rep = contact_report(s, str(k))
    cost = (rep.get('cost') or {}).get('total_usd') or 0.0
    oc = (rep.get('report') or {}).get('outcome_counts') or {}
    c['spend'] = round(c['spend'] + cost, 4)
    c['rounds'] += 1
    c['found'] += oc.get('found_verified', 0) + oc.get('found_catch_all', 0)
    c['failed'] += oc.get('not_found', 0) + oc.get('invalid', 0) + oc.get('api_error', 0)
    c['by_round'].append({'round': k, 'picks': n, 'cap': cap, 'spend': cost, 'outcomes': oc})
    save(s)
    return rep


def next_round_number(s: dict) -> int:
    nums = [int(m.group(1)) for x in glob.glob(os.path.join(ROOT, 'tools/finder/runs', f"*-{s['B']}-c*-contact*.json"))
            if (m := re.search(rf"-{re.escape(s['B'])}-c(\d+)-contact", x))]
    return max(nums, default=0) + 1


def unrecorded_inputs(s: dict) -> list[tuple[int, str]]:
    """c<k>-input files whose round never got recorded (a lost run)."""
    D, B = s['plan_date'], s['B']
    done = {r['round'] for r in s['contact']['by_round']}
    out = []
    for x in glob.glob(os.path.join(ROOT, RUNS, f'{D}-{B}-c*-input.json')):
        m = re.search(r'-c(\d+)-input\.json$', x)
        if m and int(m.group(1)) not in done:
            out.append((int(m.group(1)), os.path.relpath(x, ROOT)))
    return sorted(out)


def last_round_and_coverage(s: dict, final_label: str) -> None:
    D, B = s['plan_date'], s['B']
    lost = unrecorded_inputs(s)
    if lost:
        k, inp = lost[-1]
        contact_round(s, k, inp, len(readj(inp, []) or []))
    else:
        left = untried(readj(f'{RUNS}/{D}-{final_label}-contact.json', []) or [], tried_ids(s))
        if left:
            k = next_round_number(s)
            inp = f'{RUNS}/{D}-{B}-c{k}-input.json'
            writej(inp, left)
            contact_round(s, k, inp, len(left))     # no re-plan after it: dispatch reads the email from Attio
    rows = []
    for f in s['facts']:
        rows += (readj(f, {}) or {}).get('facts') or []
    unc = uncovered(readj(f'{RUNS}/{D}-{final_label}-facts-needed.json', []) or [], rows)
    s['uncovered_path'] = f'{RUNS}/{D}-{B}-uncovered-facts-needed.json'
    writej(s['uncovered_path'], unc)
    s['uncovered'] = len(unc)
    save(s)


def first_listings_accounts(s: dict) -> str:
    """The accounts file for the first listings task: p2's facts-needed, plus
    (LISTINGS_COVER_CONTACT) each account of the p2 contact list it lacks, with
    no names so every listing fact is wanted. The final coverage check and
    listings2 stay as the safety net."""
    D, B = s['plan_date'], s['B']
    needed = f'{RUNS}/{D}-{B}-p2-facts-needed.json'
    if not LISTINGS_COVER_CONTACT:
        return needed
    rows = list(readj(needed, []) or [])
    have = {r.get('account_id') for r in rows}
    added = 0
    for p in readj(f'{RUNS}/{D}-{B}-p2-contact.json', []) or []:
        aid = p.get('account_id') if isinstance(p, dict) else None
        if aid and aid not in have:
            have.add(aid)
            rows.append({'account_id': aid, 'domain': p.get('company_domain') or p.get('domain') or ''})
            added += 1
    if not added:
        return needed
    out = f'{RUNS}/{D}-{B}-p2-listings-accounts.json'
    writej(out, rows)
    s['listings_cover_contact'] = added
    return out


def listings_prepare(s: dict, accounts_path: str, label: str) -> dict:
    out = sh_prepare(s, py('-m', 'tools.research', 'listings', 'prepare', '--accounts', accounts_path,
                           '--label', label))
    paths = prompt_paths(out)
    return {'run_id': run_id(out, paths), 'prompts': paths}


def listings_ingest(s: dict, rid: str, prompts: list[str]) -> str | None:
    """The facts file, or None when round.py gave up on every listings prompt."""
    files = sorted(glob.glob(os.path.join(ROOT, f'tools/research/runs/{rid}/responses/listings-*.json')))
    if not files:
        if all_given_up(prompts):
            gave_up_note(s, f'listings run {rid}: every prompt given up, no listing facts')
            return None
        raise StageError(f'listings run {rid}: no response files yet (the listings task is not done)')
    out = sh(s, py('-m', 'tools.research', 'listings', 'ingest', *files, '--run', rid))
    fp = facts_path(out)
    if not fp:
        raise StageError('listings ingest printed no facts path')
    return fp


def last_exit(log_rel: str) -> int | None:
    """The exit code spawn_detached's wrapper wrote, None while it runs (or never wrote one)."""
    full = os.path.join(ROOT, log_rel)
    codes = re.findall(r'^\[exit (\d+)\]', open(full).read(), re.M) if os.path.exists(full) else []
    return int(codes[-1]) if codes else None


def presence_needed_path(s: dict) -> str:
    return f"{RUNS}/{s['plan_date']}-{s['B']}-p2-presence-needed.json"


def presence_cmd(s: dict, label: str) -> list[str]:
    return py('-m', 'tools.finder', 'presence', '--needed', presence_needed_path(s), '--label', label,
              '--cap-usd', PRESENCE_CAP_USD, '--today', s['today'])


def presence_facts_file(s: dict) -> str | None:
    """The newest facts file any presence read of this batch wrote (<B>-presence
    or the <B>-presence2 retry), repo-relative."""
    exact = re.compile(rf"\d{{4}}-\d{{2}}-\d{{2}}-{re.escape(s['B'])}-presence\d*-presence-facts\.json")
    hits = [x for x in glob.glob(os.path.join(ROOT, 'tools/finder/runs', f"*-{s['B']}-presence*-presence-facts.json"))
            if exact.fullmatch(os.path.basename(x))]
    return os.path.relpath(max(hits, key=os.path.getmtime), ROOT) if hits else None


def presence_start(s: dict) -> None:
    """In the background, so it runs alongside the listings task (v5 ran the
    two in parallel); stage_contact collects it before the f1 plan."""
    need = readj(presence_needed_path(s))
    if not isinstance(need, list):
        s['presence'] = {'skipped': f'no presence-needed list from the p2 plan ({presence_needed_path(s)})'}
        return
    if not need:
        s['presence'] = {'skipped': 'the p2 plan needs no presence read'}
        return
    fp = presence_facts_file(s)
    if fp:
        s['presence'], s['presence_facts'] = {'facts': fp, 'ok': True, 'reused': True}, fp
        return
    pr = s.get('presence') or {}
    if pr.get('pid') and pr.get('host') == host_id() and proc_alive(pr['pid']):
        return                                  # a re-run of prepare: the read is still going
    label, log = f"{s['B']}-presence", f"{RUNS}/{s['plan_date']}-{s['B']}-presence.log"
    pid = spawn_detached(presence_cmd(s, label), log)
    s['presence'] = {'pid': pid, 'host': host_id(), 'label': label, 'started': now(), 'log': log}


def presence_collect(s: dict) -> None:
    """Wait for the background read, take its facts, else retry once in the
    foreground; still nothing -> carry on without LinkedIn, as v5 does. The
    retry is a new label: the finder refuses a label whose facts file exists,
    and the 30-day cache in those files means nobody is paid for twice."""
    if not s.get('linkedin'):
        return
    pr = s.setdefault('presence', {})
    if pr.get('skipped') or 'ok' in pr:
        return
    pid = pr.get('pid')
    if pid and pr.get('host') == host_id():
        deadline = time.time() + PRESENCE_WAIT_S

        def finished() -> bool:      # the wrapper's '[exit N]' or the facts file: done, whatever ps says
            return (pr.get('log') and last_exit(pr['log']) is not None) or bool(presence_facts_file(s))
        while proc_alive(pid) and not finished() and time.time() < deadline:
            time.sleep(PRESENCE_POLL_S)
        if proc_alive(pid) and not finished():
            with contextlib.suppress(OSError):
                os.killpg(int(pid), signal.SIGTERM)
            pr['note'] = f'the presence read was still running after {PRESENCE_WAIT_S // 60} min: stopped'
    elif pid:
        pr['note'] = 'the presence read started on another machine (lost VM)'
    if pr.get('log'):
        pr['exit'] = last_exit(pr['log'])
    fp = presence_facts_file(s)
    if not fp:
        code, out = sh_code(s, presence_cmd(s, f"{s['B']}-presence2"))
        pr['retry'] = {'label': f"{s['B']}-presence2", 'exit': code, 'tail': tail(out, 4)}
        fp = presence_facts_file(s)
    if fp:
        pr['ok'], s['presence_facts'] = True, fp
    else:
        pr['ok'] = False
        pr['note'] = (pr.get('note', '') + '; ' if pr.get('note') else '') + \
            'no presence facts: LinkedIn picks wait for the next batch'
    save(s)


def hiring_facts_file(L: str) -> str | None:
    """The newest `*-{L}-hiring-facts.json` (SIG-H2, run once per round), or
    None when H2 never ran for this round (no Live hiring hook, or it's
    off). Sorted lexically: these run files are named `<today>-...`, so the
    newest sorts last."""
    hits = sorted(glob.glob(os.path.join(ROOT, 'tools/research/runs', f'*-{L}-hiring-facts.json')))
    return os.path.relpath(hits[-1], ROOT) if hits else None


def prep_writes(s: dict) -> None:
    D, B, L, T, f = s['plan_date'], s['B'], s['label'], s['today'], s['final']
    w = s.setdefault('writes', {})
    # email1 prepare always runs (idempotent: a restart re-runs it and gets the
    # same label/run back). --batch is required (F11.10): every --facts here
    # must be one plan_facts(s) also handed the final plan, or email1 stops
    # everyone with email1:bad_input (CONTEXT SS4.2).
    e1_cmd = ['-m', 'tools.research', 'email1', 'prepare', '--plan', f['plan'], '--label', f'{B}-email1',
              '--batch', B]
    for fp in email1_facts(s):
        e1_cmd += ['--facts', fp]
    out = sh_prepare(s, py(*e1_cmd))
    paths = prompt_paths(out)
    w['email1'] = {'run_id': run_id(out, paths), 'prompts': paths, 'verify': [], 'ingested': False,
                   'verified': False, 'skipped': None}
    sh(s, py('-m', 'tools.planner', 'hookable', f['research'], '--out', f['emailable']))
    if readj(f['emailable'], []):
        out = sh_prepare(s, py('-m', 'tools.research', 'prepare', 'identify', '--from', f['emailable'],
                               '--label', f'{B}-hooks', '--max-searches', '600', '--batch-size', '5'))
        paths = prompt_paths(out)
        w['hooks'] = {'run_id': run_id(out, paths), 'identify': paths}
    else:
        w['hooks'] = {'run_id': None, 'identify': []}
    s['tasks'] = [t for t in (
        {'kind': 'email1', 'prompts': w['email1']['prompts']} if w['email1']['prompts'] else None,
        {'kind': 'identify', 'prompts': w['hooks']['identify']} if w['hooks']['identify'] else None,
    ) if t]
    s['next'] = 'hooks-write' if (w['hooks']['identify'] or w['email1']['prompts']) else 'finish'
    save(s)


# ------------------------------------------------------------------ stages

def round_outputs_missing(s: dict) -> list[str]:
    """What a round's shared prepare (round.py) must have written for this
    batch. The finder reports are required only when this round's find.txt
    (never-searched firms, round-wide) actually has a line for this batch
    (`'<B> <domain>'`, `B` already being `label-batch`): a batch where
    every firm is a re-pick (never searched) gets no line and needs no
    finder report, and waiting on one that was never going to exist would
    stall prepare forever. The bank report is required only when find.txt
    has at least one non-empty line, round-wide: when every account in the
    round was a re-pick, find.txt exists but is empty, bank.py runs as a
    no-op and never writes a report (W2e), and waiting on one that was
    never going to exist would stall prepare forever too. Either way, an
    unwritten find.txt is unknown, not empty, and keeps both defaulting to
    required (back-compat)."""
    D, L, B = s['plan_date'], s['label'], s['B']
    miss = []
    if not os.path.exists(os.path.join(ROOT, s['cohort'])):
        miss.append(f"the cohort {s['cohort']}")
    find_list = os.path.join(ROOT, RUNS, f'{D}-{L}-find.txt')
    needs_find = True        # unknown (find.txt not written yet) defaults to required, as before
    needs_bank = True        # same default; round-wide, not just this batch's line
    if os.path.exists(find_list):
        with open(find_list) as fh:
            lines = [line for line in fh if line.strip()]
        needs_find = any(line.split(' ', 1)[0] == B for line in lines)
        needs_bank = bool(lines)
    if needs_find and not glob.glob(os.path.join(ROOT, 'tools/finder/runs', f'*-{B}-find-*.json')):
        miss.append(f'finder reports tools/finder/runs/*-{B}-find-*.json')
    if needs_bank and not glob.glob(os.path.join(ROOT, 'tools/ingest/runs', f'*-{L}-bank*.json')):
        miss.append(f'the bank report tools/ingest/runs/*-{L}-bank*.json')
    return miss


def stage_prepare(s: dict) -> None:
    D, B = s['plan_date'], s['B']
    if s.get('round'):
        # The round picked, found and banked all 4 batches once; a batch doing
        # any of it again would re-pick or re-pay (10-13: parallel picks).
        miss = round_outputs_missing(s)
        if miss:
            raise StageError('round prepare has not finished: ' + '; '.join(miss))
    else:
        prepare_alone(s)
    with plan_lock(s):
        _plan(s, f'{B}-p2', [])
        p2 = readj(f'{RUNS}/{D}-plan.json', {})     # read under the lock: a sibling's plan overwrites it
    s['p2_picks'] = len(p2.get('picks') or [])
    lp = listings_prepare(s, first_listings_accounts(s), f'{B}-listings')
    s['listings'] = [lp]
    s['tasks'] = [{'kind': 'listings', 'prompts': lp['prompts']}] if lp['prompts'] else []
    if s.get('linkedin'):
        presence_start(s)
    s['next'] = 'contact'


def prepare_alone(s: dict) -> None:
    """v1, one batch on its own: sweep, pick, find and bank it here."""
    D, L, b, B = s['plan_date'], s['label'], s['batch'], s['B']
    if not s['skip_sweep']:
        sh(s, py('-m', 'tools.ingest.sweep_completed', '--apply'))
    if not os.path.exists(os.path.join(ROOT, s['cohort'])):
        # Other batches pick from the same pool: see every account list already on
        # GitHub first, and publish this one the moment it exists (10-13: four
        # agents launched together; a list pushed only at the end of prepare,
        # 20-40 min later, would let the next batch pick the same accounts).
        with git_lock(s):
            merge_upstream('main')
        # --apply straight away: a dry run pre-checks every candidate too and
        # burns the pre-check label, so --apply then refuses it (10-12).
        sh(s, py(f'{W}/pick.py', '--label', L, '--batches', b, '--plan-date', D, '--apply'))
        print(checkpoint(s, 'accounts picked'))
    find_list = f'{RUNS}/{D}-{L}-find.txt'
    have = glob.glob(os.path.join(ROOT, 'tools/finder/runs', f'*-{B}-find-*.json'))
    if not have:
        sh(s, ['bash', f'{W}/find.sh', find_list])
    bank_reports = glob.glob(os.path.join(ROOT, 'tools/ingest/runs', f'*-{L}-bank*.json'))
    if not bank_reports:
        sh(s, py(f'{W}/bank.py', find_list, '--apply'))


def stage_contact(s: dict) -> None:
    D, B = s['plan_date'], s['B']
    lp = s['listings'][0]
    if lp['run_id'] and lp['prompts'] and not s['facts'] and not lp.get('ingested'):
        fp = listings_ingest(s, lp['run_id'], lp['prompts'])
        lp['ingested'] = True
        s['facts'] = [fp] if fp else []
        save(s)
    c = s['contact']
    c.setdefault('replanned', 0)
    if not c.get('f1_done'):
        presence_collect(s)
        plan(s, f'{B}-f1', plan_facts(s))
        c['f1_done'] = True
        save(s)
    while not c.get('rounds_closed'):
        done = c['rounds_attempted']
        if done > c.get('replanned', 0):           # a round ran but its re-plan did not (restart)
            plan(s, f'{B}-r{done}', plan_facts(s))
            c['replanned'] = done
            save(s)
        k = done + 1
        if k > s['max_rounds'] or c['spend'] >= s['budget'] - 0.005:
            break
        src = f'{RUNS}/{D}-{B}-f1-contact.json' if k == 1 else f'{RUNS}/{D}-{B}-r{k - 1}-contact.json'
        inp = src if k == 1 else f'{RUNS}/{D}-{B}-c{k}-input.json'
        if k > 1 and os.path.exists(os.path.join(ROOT, inp)):
            left = readj(inp, []) or []              # round k started before a lost run: same input again
        else:
            left = readj(src, []) or []
            if k > 1:
                left = untried(left, tried_ids(s))
                if left:
                    writej(inp, left)
        if not left:
            break
        contact_round(s, k, inp, len(left))
        c['rounds_attempted'] = k
        save(s)
    c['rounds_closed'] = True
    save(s)
    c.update(freeze(s, f'{B}-final', plan_facts(s)))
    save(s)
    log_line(s, f"[commit: {sync_point(s, 'final plan frozen')}]")
    last_round_and_coverage(s, f'{B}-final')
    if s['uncovered']:
        lp2 = listings_prepare(s, s['uncovered_path'], f'{B}-listings2')
        s['listings'].append(lp2)
        if lp2['prompts']:
            s['tasks'] = [{'kind': 'listings', 'prompts': lp2['prompts']}]
            s['next'] = 'contact2'
            return
    prep_writes(s)


def stage_contact2(s: dict) -> None:
    B = s['B']
    lp2 = s['listings'][-1]
    if lp2['run_id'] and not lp2.get('ingested') and len(s['facts']) < len(s['listings']):
        fp = listings_ingest(s, lp2['run_id'], lp2['prompts'])
        lp2['ingested'] = True
        if fp:
            s['facts'].append(fp)
        save(s)
    s['contact'].update(freeze(s, f'{B}-final2', plan_facts(s)))
    save(s)
    log_line(s, f"[commit: {sync_point(s, 'final plan frozen again')}]")
    last_round_and_coverage(s, f'{B}-final2')
    prep_writes(s)


def _hooks_write(s: dict) -> list[dict]:
    """The old stage_hooks_write body: ingest identify, prepare write. Never
    touches s['tasks'] / s['next']: the caller combines this with
    _email1_to_verify's task. [] with no identify prompts at all (email1
    alone can now reach this stage)."""
    hk = s['writes']['hooks']
    if not hk.get('identify'):
        return []
    rid = hk['run_id']
    files = parseable(s, sorted(glob.glob(os.path.join(ROOT, f'tools/research/runs/{rid}/responses/identify-*.json'))))
    if not files:
        if not all_given_up(hk['identify']):
            raise StageError('no identify responses yet (the identify task is not done)')
        gave_up_note(s, 'identify: every prompt given up, no hooks this batch (email1 and content still go)')
        hk.update(write=[], judge=[], skipped='every identify prompt given up')
        return []
    sh(s, py('-m', 'tools.research', 'ingest', 'identify', *files, '--run', rid))
    out = sh_prepare(s, py('-m', 'tools.research', 'prepare', 'write', '--run', rid))
    paths = prompt_paths(out)
    hk['write'] = paths
    if not paths:
        hk['judge'] = []
    return [{'kind': 'write', 'prompts': paths}] if paths else []


def _email1_to_verify(s: dict) -> list[dict]:
    """Ingests the email1 writer's responses, then `verify-prepare`, giving
    a `verify1` task. [] with no email1 prompts at all. With no responses
    yet: StageError, unless every prompt was given up, which is a note, not
    a failure (podcast/advice/content and LinkedIn still go without it)."""
    e1 = s['writes'].get('email1') or {}
    if not e1.get('prompts'):
        return []
    rid = e1['run_id']
    files = parseable(s, sorted(glob.glob(os.path.join(ROOT, f'tools/research/runs/{rid}/responses/email1-*.json'))))
    if not files:
        if not all_given_up(e1['prompts']):
            raise StageError('no email1 responses yet (the email1 task is not done)')
        gave_up_note(s, 'email1: every prompt given up, no sales email 1 this batch '
                        '(podcast, advice, content and LinkedIn still go)')
        e1.update(verify=[], ingested=False, skipped='every email1 prompt given up')
        return []
    sh(s, py('-m', 'tools.research', 'email1', 'ingest', *files, '--run', rid))
    e1['ingested'] = True
    out = sh_prepare(s, py('-m', 'tools.research', 'email1', 'verify-prepare', '--run', rid))
    paths = prompt_paths(out)
    e1['verify'] = paths
    return [{'kind': 'verify1', 'prompts': paths}] if paths else []


def stage_hooks_write(s: dict) -> None:
    s['tasks'] = _hooks_write(s) + _email1_to_verify(s)
    s['next'] = 'hooks-judge' if s['tasks'] else 'finish'


def _hooks_judge(s: dict) -> list[dict]:
    """The old stage_hooks_judge body. [] with no write prompts (either none
    were ever assigned, or identify's give-up already set write=[])."""
    hk = s['writes']['hooks']
    if not hk.get('write'):
        return []
    rid = hk['run_id']
    files = parseable(s, sorted(glob.glob(os.path.join(ROOT, f'tools/research/runs/{rid}/responses/write-*.json'))))
    if not files:
        if not all_given_up(hk.get('write') or []):
            raise StageError('no write responses yet (the write task is not done)')
        gave_up_note(s, 'write: every prompt given up, no hooks written this batch')
        hk['judge'] = []
        return []
    sh(s, py('-m', 'tools.research', 'ingest', 'write', *files, '--run', rid))
    out = sh_prepare(s, py('-m', 'tools.research', 'prepare', 'judge', '--run', rid))
    paths = prompt_paths(out)
    hk['judge'] = paths
    return [{'kind': 'judge', 'prompts': paths}] if paths else []


def _email1_verified(s: dict) -> list[dict]:
    """Ingests the verifier's responses (`verify-ingest`); always terminal
    (never hands back a further subagent task). [] with no verify1 prompts."""
    e1 = s['writes'].get('email1') or {}
    if not e1.get('verify'):
        return []
    rid = e1['run_id']
    files = parseable(s, sorted(glob.glob(os.path.join(ROOT, f'tools/research/runs/{rid}/responses/verify1-*.json'))))
    if not files:
        if not all_given_up(e1['verify']):
            raise StageError('no verify1 responses yet (the verify1 task is not done)')
        gave_up_note(s, 'verify1: every prompt given up, no sales email 1 verified this batch')
        e1['verified'] = False
        return []
    sh(s, py('-m', 'tools.research', 'email1', 'verify-ingest', *files, '--run', rid))
    e1['verified'] = True
    return []


def stage_hooks_judge(s: dict) -> None:
    s['tasks'] = _hooks_judge(s) + _email1_verified(s)
    s['next'] = 'finish'


def stage_finish(s: dict) -> None:
    D, B, f = s['plan_date'], s['B'], s['final']
    w = s.get('writes') or {}
    hk, e1 = w.get('hooks') or {}, w.get('email1') or {}
    if hk.get('judge'):
        files = parseable(s, sorted(glob.glob(os.path.join(
            ROOT, f"tools/research/runs/{hk['run_id']}/responses/judge-*.json"))))
        if files:
            sh(s, py('-m', 'tools.research', 'ingest', 'judge', *files, '--run', hk['run_id']))
        elif all_given_up(hk['judge']):
            gave_up_note(s, 'judge: every prompt given up, no hook passed the judge this batch')
        else:
            raise StageError('no judge responses yet (the judge task is not done)')
    if hk.get('run_id') and hk.get('identify') and not hk.get('skipped'):
        sh(s, py('-m', 'tools.research', 'stamp', '--run', hk['run_id'], '--apply'))
    render_args = ['-m', 'tools.ingest.review', 'render', f['routing'], '--label', f'{B}-review', '--apply']
    verified_vars = None
    if e1.get('run_id'):
        cand = f"tools/research/runs/{e1['run_id']}-email1-verified.json"
        if os.path.exists(os.path.join(ROOT, cand)):
            verified_vars = cand
            render_args += ['--vars', cand]
    out = sh(s, py(*render_args))
    if s.get('linkedin') and not s.get('linkedin_queued'):
        # The judge's pass is LinkedIn's approval (Luka 10-09); the script needs
        # this batch's hooks run. Once only: a re-run of finish must not re-queue.
        if glob.glob(os.path.join(ROOT, f'tools/research/runs/*-{B}-hooks/state.json')):
            q = sh(s, py(f'{W}/linkedin_approve_queue.py', D, B, '--apply'))
            s['linkedin_queued'], s['linkedin_queue_tail'] = True, tail(q, 8)
        else:
            s['linkedin_queue_tail'] = 'no hooks run for this batch: nothing to queue'
        save(s)
    sh(s, py('-m', 'tools.planner.batch_index', '--batch', B, '--plan-date', D, '--today', s['plan_today'],
             '--append'))
    fp = readj(f['plan'], {})
    s['summary'] = {
        'final_picks': len(fp.get('picks') or []),
        'with_email': sum(1 for p in fp.get('picks') or [] if p.get('email')),
        'contact_spend_usd': s['contact']['spend'], 'contact_rounds': s['contact']['rounds'],
        'review_render_tail': '\n'.join(out.strip().splitlines()[-12:]),
    }
    s['summary']['email1'] = {
        'prompts': len(e1.get('prompts') or []), 'ingested': bool(e1.get('ingested')),
        'verified': bool(e1.get('verified')), 'skipped': e1.get('skipped'),
        'vars_applied': verified_vars,
    }
    if s.get('gave_up_notes'):
        s['summary']['gave_up'] = s['gave_up_notes']
    if s.get('linkedin'):
        pr = s.get('presence') or {}
        s['summary']['presence'] = {k: pr[k] for k in ('ok', 'skipped', 'note') if k in pr}
        s['summary']['linkedin_queue'] = s.get('linkedin_queue_tail')
    s['tasks'] = [{'kind': 'report', 'prompts': []}]
    s['next'] = None


RUNNERS = {'prepare': stage_prepare, 'contact': stage_contact, 'contact2': stage_contact2,
           'hooks-write': stage_hooks_write, 'hooks-judge': stage_hooks_judge, 'finish': stage_finish}


# ------------------------------------------------------------------ git checkpoint

def batch_files(s: dict) -> list[str]:
    """Only this batch's run files and the shared index; never `git add -A`."""
    D, L, B = s['plan_date'], s['label'], s['B']
    pats = [f'tools/*/runs/*{B}*', f'tools/*/runs/*{B}*/**', f'{RUNS}/{D}-{L}-*', f'{RUNS}/*{L}-precheck*',
            f'tools/finder/runs/*{L}-precheck*', f'tools/ingest/runs/*{L}-*', 'context/history/batch-index.jsonl',
            f'{RUNS}/[0-9][0-9][0-9][0-9]-[0-9][0-9]-[0-9][0-9]-{L}-pool.json']   # named by the real day
    if s.get('sheet_snapshot'):
        pats.append(s['sheet_snapshot'])
    out = []
    for p in pats:
        out += [os.path.relpath(x, ROOT) for x in glob.glob(os.path.join(ROOT, p), recursive=True) if os.path.isfile(x)]
    return sorted(set(out))


def git(*args) -> subprocess.CompletedProcess:
    return subprocess.run(['git', *args], cwd=ROOT, text=True, capture_output=True)


def merge_upstream(target: str) -> str | None:
    """Fetch `target` and merge it in when it moved: None when HEAD now holds
    it, else why not. Never a stash or a rebase: in a round 4 batch processes,
    the presence read and round.py write tracked files in this one checkout
    the whole time, and --autostash resets them to HEAD and can fail to put
    them back (reviewer repro, 10-13: a sibling's state silently reverted).
    A merge needs no clean tree: git refuses, touching nothing, when upstream
    changed a file that is dirty here, and run files have unique names. The
    caller holds git_lock."""
    if git('fetch', '-q', 'origin', target).returncode != 0:
        return 'fetch failed'
    if git('merge-base', '--is-ancestor', 'FETCH_HEAD', 'HEAD').returncode == 0:
        return None
    # A merge refuses an index that differs from HEAD; anything staged here is
    # a leftover of a failed commit (its owner re-adds it). Index only: the
    # files on disk are not touched.
    git('reset', '-q')
    m = git('merge', '--no-edit', '-q', 'FETCH_HEAD')
    if m.returncode != 0:
        git('merge', '--abort')            # never leave the shared checkout mid-merge
        return 'merge refused: ' + ' '.join((m.stderr + ' ' + m.stdout).split())[:300]
    return None


def commit_and_push(files: list[str], title: str, body: str = '', push: bool = True, target: str = 'main') -> str:
    """Commit exactly `files` and push, all under the git lock (in a round 4
    batch processes share one index). Only the files staged here go into the
    commit, so anything another process left staged stays out of it. When
    upstream moved, it is merged in first (merge_upstream: never a stash);
    a refused merge is retried, and the commit stays local for the next push."""
    if not files:
        return 'nothing to commit'
    with git_lock():
        git('--literal-pathspecs', 'add', '--', *files)
        staged = [p for p in git('--literal-pathspecs', 'diff', '--cached', '--name-only', '-z', '--',
                                 *files).stdout.split('\0') if p]
        if not staged:
            return 'nothing new to commit'
        c = git('--literal-pathspecs', 'commit', '-m', title, *(['-m', body] if body else []), '--', *staged)
        if c.returncode != 0:
            # Full text, one line: Cursor's secret scanner names the file it objects to.
            return 'commit failed: ' + ' '.join((c.stderr + ' ' + c.stdout).split())[:1500]
        if not push:
            return 'committed (no push)'
        err = ''
        for i in range(3):
            if i:
                time.sleep(PUSH_RETRY_S)
            why = merge_upstream(target)
            # A failed fetch (no such branch upstream yet, a network blip): try the push anyway.
            if why and why != 'fetch failed':
                err = why
                continue
            p = git('push', '-q', 'origin', f'HEAD:{target}')
            if p.returncode == 0:
                return f'committed and pushed to {target}'
            err = p.stderr
        return f'committed, push to {target} failed: {err.strip()[:200]}'


def checkpoint(s: dict, msg: str) -> str:
    push = not s.get('no_push')
    target = 'main' if s.get('push_main') or not push else git('rev-parse', '--abbrev-ref', 'HEAD').stdout.strip()
    return commit_and_push(batch_files(s), f"{s['B']} (cursor experiment): {msg}", CHECKPOINT_BODY,
                           push=push, target=target)


def log_sync(s: dict, min_s: int = LOG_SYNC_MIN_S) -> None:
    """The planner sheet's Batches tab (batch_log.py), in the background so a
    stage never waits on the sheet or Attio. Its output goes to the batch log
    with no '[exit N]' line: a failed sync must never read as a failed stage
    there. min_s 0 = sync now, unthrottled (a failure the agent stops on).
    Never raises."""
    try:
        if not os.path.exists(os.path.join(ROOT, W, 'batch_log.py')):
            log_line(s, '[batch_log: batch_log.py not found, Batches tab not synced]')
            return
        cmd = py(f'{W}/batch_log.py', 'sync', '--apply', '--quiet', '--min-interval-s', str(min_s))
        with open(log_path(s), 'a') as log:
            log.write(f'\n$ {" ".join(cmd)}   [{now()}]\n')
            log.flush()
            subprocess.Popen(cmd, cwd=ROOT, env=env(), stdin=subprocess.DEVNULL, stdout=log,
                             stderr=subprocess.STDOUT, start_new_session=True)
    except Exception as e:  # noqa: BLE001 - the log must never stop a batch
        with contextlib.suppress(Exception):
            log_line(s, f'[batch_log: sync not run ({type(e).__name__}: {e})]')


def sync_point(s: dict, msg: str, min_s: int = LOG_SYNC_MIN_S) -> str:
    """Commit and push this batch's files, THEN sync the Batches tab: the state
    the sheet shows is on GitHub first, so a laptop's sync agrees with it."""
    try:
        out = checkpoint(s, msg)
    except Exception as e:  # noqa: BLE001 - a failed commit is retried by the next one
        out = f'commit failed: {type(e).__name__}: {e}'[:300]
    log_sync(s, min_s)
    return out


# ------------------------------------------------------------------ commands

def cmd_init(a) -> int:
    B = f'{a.label}-{a.batch}'
    in_round = bool(getattr(a, 'round', False))
    s = {'label': a.label, 'batch': a.batch, 'B': B, 'plan_date': a.plan_date, 'today': a.today,
         'plan_today': a.plan_today or a.today, 'cohort': f'{RUNS}/{a.plan_date}-{a.label}-{a.batch}-cohort.txt',
         'max_rounds': a.max_rounds, 'budget': a.budget, 'skip_sweep': a.skip_sweep or in_round,
         'sheet_snapshot': a.sheet_snapshot, 'no_push': a.no_push, 'push_main': not a.no_push_main,
         'round': in_round, 'linkedin': bool(getattr(a, 'linkedin', False)), 'presence': {},
         'final': {k: f'{RUNS}/{a.plan_date}-{B}-final-{k}.json' for k in ('plan', 'routing', 'research')},
         'stages': {}, 'facts': [], 'listings': [], 'tasks': [], 'next': 'prepare', 'current': None,
         'contact': {'rounds': 0, 'rounds_attempted': 0, 'spend': 0.0, 'found': 0, 'failed': 0, 'by_round': [],
                     'notes': []},
         'summary': {}, 'created': now()}
    s['final']['emailable'] = f'{RUNS}/{a.plan_date}-{B}-final-research-emailable.json'
    # One label = one batch: the pre-check, the finder job list and the bank are
    # named by the label, so a second batch on it would be refused by the finder
    # (cursor-oct13-b2, 10-13) or silently skip its bank. A round owns its label
    # and its 4 sibling cohorts, so the guard does not apply there.
    used = [] if in_round else (
        glob.glob(os.path.join(ROOT, 'tools/finder/runs', f'*-{a.label}-precheck*'))
        + glob.glob(os.path.join(ROOT, 'tools/ingest/runs', f'*-{a.label}-bank*'))
        + glob.glob(os.path.join(ROOT, RUNS, f'{a.plan_date}-{a.label}-b*-cohort.txt')))
    used = [u for u in used if f'{a.label}-{a.batch}-cohort' not in u]
    if used and not a.force:
        print(f'label {a.label} is already used by another batch ({os.path.relpath(used[0], ROOT)}): '
              f'every batch needs a new --label, e.g. {a.label}-2')
        return 1
    if os.path.exists(state_path(s)) and not a.force:
        print(f'state exists: {os.path.relpath(state_path(s), ROOT)} (use --force to start over)')
        return 1
    save(s)
    os.makedirs(os.path.dirname(POINTER), exist_ok=True)     # a round's pointers live in .cursor-round/
    writej(POINTER, {'state': os.path.relpath(state_path(s), ROOT), 'B': B})
    print(f'initialised {B}{" (round mode)" if in_round else ""}; next stage: prepare')
    return 0


def run_stage(stage: str) -> int:
    s = load()
    if stage not in RUNNERS:
        print(f'unknown stage {stage}; stages: {", ".join(STAGES)}')
        return 2
    if s.get('next') and stage != s['next'] and (s['stages'].get(stage) or {}).get('status') != 'failed':
        print(f'next stage is {s["next"]}, not {stage}')
        return 2
    lock = try_stage_lock(s['B'])
    if lock is None:
        print(f"stage already running: another process on this machine runs a stage of {s['B']}")
        return 2
    try:
        s['tasks'] = []            # saved by mark: the committed state never shows the last stage's tasks as open
        mark(s, stage, 'running', pid=os.getpid())
        try:
            print(sync_point(s, f'{stage} started'))
            RUNNERS[stage](s)
            mark(s, stage, 'done')
        except Exception as e:  # noqa: BLE001 - every failure is recorded, then re-raised as exit 1
            mark(s, stage, 'failed', error=str(e)[:2000])
            print(sync_point(s, f'{stage} FAILED'))
            print(f'FAILED {stage}: {e}')
            return 1
        # outside the except: a sync or status print that throws must never re-mark a finished stage failed
        print(sync_point(s, f'{stage} done'))
        status_print(s)
        return 0
    finally:
        os.close(lock)


def cmd_go(a) -> int:
    s = load()
    lp = log_path(s)
    with open(lp, 'a') as log:
        p = subprocess.Popen([sys.executable, '-u', os.path.abspath(__file__), 'run', a.stage], cwd=ROOT,
                             stdout=log, stderr=subprocess.STDOUT, start_new_session=True)
    print(f'started {a.stage} in the background (pid {p.pid}); poll with: python3 {X}/batch.py wait')
    return 0


def alive(pid) -> bool:
    try:
        os.kill(int(pid), 0)
        return True
    except (OSError, TypeError, ValueError):
        return False


def cmd_wait(a) -> int:
    deadline = time.time() + a.max_seconds
    while True:
        s = load()
        st = s['stages'].get(s.get('current') or '', {})
        if st.get('status') == 'done':
            status_print(s)
            return 0
        if st.get('status') == 'failed':
            status_print(s)
            return 1
        if st.get('status') == 'running' and not alive(st.get('pid')):
            mark(s, s['current'], 'failed', error='the stage process is gone (VM restart or kill); run it again')
            # Like every failure: on GitHub, then on the sheet (Failed, not Stalled 3 h later). Synced
            # at once (min 0): the agent may stop here, and a throttled call's trailing sync may never run.
            print(sync_point(s, f"{s['current']} FAILED (process gone)", min_s=0))
            status_print(load())
            return 1
        if time.time() >= deadline:
            print(f"still running: {s.get('current')} (started {st.get('started')}); call wait again")
            return 3
        time.sleep(15)


def status_print(s: dict) -> None:
    cur = s.get('current')
    st = s['stages'].get(cur or '', {})
    print(f"batch {s['B']} | stage {cur}: {st.get('status')} | next stage: {s.get('next')}")
    if st.get('error'):
        print(f"error: {st['error']}")
    c = s['contact']
    print(f"contact: {c['rounds']} rounds, ${c['spend']:.2f} of ${s['budget']:.2f}, {c['found']} found")
    if s.get('linkedin'):
        pr = s.get('presence') or {}
        state = ('skipped: ' + pr['skipped'] if pr.get('skipped') else 'ok' if pr.get('ok')
                 else 'NOT read: ' + pr.get('note', '') if pr.get('ok') is False
                 else 'running' if pr.get('pid') else 'not started')
        print(f'linkedin presence: {state}')
    for t in s.get('tasks') or []:
        print(f"TASK {t['kind']}: {len(t['prompts'])} prompt file(s)")
        for p in t['prompts']:
            print(f'  {os.path.relpath(p, ROOT)}')


def cmd_status(a) -> int:
    status_print(load())
    return 0


def cmd_commit(a) -> int:
    """The agent's own commits (report, approved, dispatched): files, then the Batches tab."""
    print(sync_point(load(), a.message))
    return 0


# TZ: a Cursor VM runs on UTC; the laptop, the Batches/Daily tabs and Attio's enrolled_date
# all count London days, so every step here runs on London time (audit 2026-10-15).
NON_SECRET_DEFAULTS = {'SENDING_PROVIDER': 'smartlead', 'OPENROUTER_MODEL': 'qwen/qwen3.7-flash',
                       'TZ': 'Europe/London'}
ATTIO_BATCH_RETRY = {'ATTIO_RETRIES': '8', 'ATTIO_MAX_WAIT_S': '150'}

REQUIRED_ENV = ('ATTIO_API_KEY', 'APIFY_TOKEN', 'OPENROUTER_API_KEY', 'OPENROUTER_MODEL', 'FINDYMAIL_API_KEY',
                'PROSPEO_API_KEY', 'ANYMAILFINDER_API_KEY', 'EXA_API_KEY',   # Icypeas/Enrow left finder_order 10-16
                'SENDING_PROVIDER', 'SMARTLEAD_API_KEY')


ENGINE_ENV = ('ENGINE_URL', 'ENGINE_FACADE_KEY')


def code_import(name: str):
    """A repo module (tools.*), imported from the code next to this file (not
    ROOT, which the tests point at a temp dir)."""
    import importlib
    code_root = os.path.abspath(os.path.join(HERE, '..', '..', '..', '..'))
    if code_root not in sys.path:
        sys.path.insert(0, code_root)
    return importlib.import_module(name)


def outreach_copy_check(e: dict, reader) -> tuple[str, dict, int]:
    """Runs CFG-3's own `outreach_copy_cli check --json` in process (loaded
    from the real code root via `code_import`, so it works whatever
    `batch.ROOT` a test points at). `reader` is this call's own sheet
    client (None with no sheet source: that alone makes it ERROR
    config:sheet_unreadable, same as every other sheet-backed check here).
    Returns (first printed line, the --json record, exit code); a test
    patches this one function rather than faking a subprocess."""
    oc_cli = code_import('tools.ingest.outreach_copy_cli')

    def _run(args, input_text=None):
        p = subprocess.run(args, cwd=ROOT, env=e, capture_output=True, text=True, timeout=120, input=input_text)
        return oc_cli._Result(p.returncode, p.stdout, p.stderr)
    deps = oc_cli.Deps(run=_run, sheet_client=reader)
    fd, out_path = tempfile.mkstemp(suffix='.json')
    os.close(fd)
    buf = io.StringIO()
    try:
        with contextlib.redirect_stdout(buf):
            rc = oc_cli.main(['check', '--json', out_path], deps=deps)
        rec = readj(out_path, {})
    finally:
        try:
            os.unlink(out_path)
        except OSError:
            pass
    text = buf.getvalue().strip()
    first = text.splitlines()[0] if text else 'outreach copy: not read (no output)'
    return first, rec, rc


def sheet_ids() -> tuple[str, str]:
    """The planner's sheet id and Campaigns range."""
    sheet_mod = code_import('tools.planner.sheet')
    return sheet_mod.DEFAULT_SHEET_ID, sheet_mod.CAMPAIGNS_RANGE


def redact(text: str) -> str:
    """First line of a helper's stderr, with anything token-shaped cut out."""
    line = next((x.strip() for x in (text or '').splitlines() if x.strip()), '')
    return re.sub(r'[A-Za-z0-9_\-./+=]{24,}', '[redacted]', line)[:160]


def sheet_status(e: dict, snapshot: str | None) -> tuple[str, bool]:
    """Which sheet the planner reads here, the same way sh_code decides, and
    for the oauth helper one read-only probe (a refresh token can be revoked)."""
    b = real_sheet_bin(e)
    if b and b == oauth_bin():
        sid, rng = sheet_ids()
        try:
            p = subprocess.run([b, 'get', sid, rng], cwd=ROOT, env=e, capture_output=True, text=True, timeout=90)
        except (OSError, subprocess.TimeoutExpired) as ex:
            return f'oauth helper: probe FAILS ({type(ex).__name__})', False
        if p.returncode != 0:
            return f'oauth helper: probe FAILS (exit {p.returncode}: {redact(p.stderr)})', False
        return 'oauth helper (read probe ok)', True
    if b:
        return 'real gsheets helper', True
    if snapshot and os.path.exists(os.path.join(ROOT, snapshot)):
        return f'snapshot {snapshot}', True
    return 'NONE (pass --sheet-snapshot, or set GSHEETS_REFRESH_TOKEN for the oauth helper)', False


# find.sh runs 16 accounts at once, and each account's finder starts its own
# Apify runs (one merged LinkedIn search per company since 37148445, plus the
# email verifier; the finder allows up to 50 of its own at once). The floor
# stays at 40: the account in the box .env allows 128. On 10-13 the Cursor
# secret held another account's token (limit 5) and 14 of 25 accounts lost
# their whole search.
APIFY_MIN_CONCURRENT = 40


def apify_concurrency(limits: dict | None):
    """The account's concurrent-run limit from GET /v2/users/me/limits
    (data.limits): Apify calls it maxConcurrentActorJobs; the older name
    maxConcurrentActorRuns is read too. None when the answer has neither."""
    lim = limits if isinstance(limits, dict) else {}
    v = lim.get('maxConcurrentActorJobs', lim.get('maxConcurrentActorRuns'))
    return v if isinstance(v, (int, float)) and not isinstance(v, bool) else None


def apify_check(limits: dict | None) -> tuple[str, bool]:
    """(line, ok). No limit in the answer is NOT ready: before 10-15 the check
    read a field Apify never sends and passed every token (cursor-oct14a)."""
    conc = apify_concurrency(limits)
    if conc is None:
        return ('apify: the limits answer has no concurrent-runs limit (maxConcurrentActorJobs): '
                'cannot tell this token can run the people search; use the account in the box .env'), False
    if conc < APIFY_MIN_CONCURRENT:
        return (f'apify: concurrent runs limit {conc:g}, under {APIFY_MIN_CONCURRENT}: '
                f'use the account in the box .env'), False
    return f'apify: concurrent runs limit {conc:g}', True


class SheetReader:
    """Read-only `get` over the gsheets helper the planner uses here (the
    same choice sh_code makes: a real helper beats the snapshot). `sheet_id`
    defaults to the planner sheet (sheet_ids()); callers reading a different
    sheet, e.g. the Outreach Copy sheet, pass it explicitly."""

    def __init__(self, binary: str, env_: dict, sheet_id: str | None = None) -> None:
        self.binary, self.env, self.sheet_id = binary, env_, sheet_id

    def get(self, a1: str) -> list:
        sid = self.sheet_id or sheet_ids()[0]
        cmd = ([sys.executable] if self.binary.endswith('.py') else []) + [self.binary, 'get', sid, a1]
        p = subprocess.run(cmd, cwd=ROOT, env=self.env, capture_output=True, text=True, timeout=120)
        if p.returncode != 0:
            raise RuntimeError(f'exit {p.returncode}: {redact(p.stderr)}')
        return json.loads(p.stdout)


def sheet_reader(e: dict, snapshot: str | None, sheet_id: str | None = None) -> SheetReader | None:
    b = real_sheet_bin(e)
    if b:
        return SheetReader(b, e, sheet_id=sheet_id)
    if snapshot and os.path.exists(os.path.join(ROOT, snapshot)):
        return SheetReader(os.path.join(HERE, 'gsheets_replay.py'),
                           dict(e, GSHEETS_SNAPSHOT=os.path.join(ROOT, snapshot)), sheet_id=sheet_id)
    return None


def demand_check(client, plan_today: str, linkedin: bool) -> tuple[list[str], list[str], dict]:
    """(lines, channels with no P, record) for the plan day, from the
    planner's own reader (sheet.read_demand: a lane whose P is blank or 0 is
    demand:no_demand, so it counts as blank). The runbook's rule ('Before the
    round' 3): the day needs P for email, and for LinkedIn when the round has
    a LinkedIn batch; if not, ask Luka which date. Pick, find and bank run
    before the first plan, so a day with no P would pay for zero picks."""
    sheet_mod = code_import('tools.planner.sheet')
    day = date.fromisoformat(plan_today)
    tab = sheet_mod.month_tab(day)
    demands, stops = sheet_mod.read_demand(client, day)
    by: dict[str, list] = {'Email': [], 'LinkedIn': []}
    for d in demands:
        by.setdefault(d.channel, []).append(d)
    need = ['Email'] + (['LinkedIn'] if linkedin else [])
    missing = [ch for ch in need if not by.get(ch)]
    no_day = any(r == 'demand:no_day_column' for _, r in stops)
    lines = []
    if no_day:
        lines.append(f"plan day {plan_today}: the '{tab}' tab has no column for that day")
    for ch in ('Email', 'LinkedIn'):
        ds = by.get(ch) or []
        what = (f"P {sum(d.planned for d in ds)} (" + ', '.join(f'{d.label} {d.planned}' for d in ds) + ')'
                if ds else 'no P')
        lines.append(f"plan day {plan_today}, {ch}: {what}" + ('' if ch in need else ' (no LinkedIn batch: not needed)'))
    if missing:
        lines.append(f"plan day {plan_today} has no planned (P) number for {' or '.join(missing)} on the '{tab}' tab "
                     f"(an empty column is zero demand): ask Luka which date to plan from, never guess, then start a "
                     f"new round with --plan-today <that date>. Nothing was paid.")
    rec = {'plan_today': plan_today, 'tab': tab, 'no_day_column': no_day, 'missing': missing,
           'planned': {ch: {d.label: d.planned for d in ds} for ch, ds in by.items()}}
    return lines, missing, rec


ENGINE_PAUSED = ('govern:kill_switch_global', 'govern:kill_switch_seat')


def engine_verdict(body: dict | None) -> tuple[list[str], list[str], dict]:
    """(lines, problems, record) from the engine facade's GET /campaigns
    (key-guarded, the one status read a VM can make). The runbook's check
    ('Before the round' 5) is dryRun=false, seats live, nothing paused: the
    route gives each campaign's `live` flag and its seat's governor verdict
    (seatCapacity: canPace, reason = a kill switch, halted, locked or not
    live), so paused and seats are checked here. dryRun is on no facade
    route (control:status is internal): reported, never guessed."""
    camps = [c for c in ((body or {}).get('campaigns') or []) if isinstance(c, dict)]

    def seat_of(c):
        sc = c.get('seatCapacity') if isinstance(c.get('seatCapacity'), dict) else {}
        return c.get('seatId') or sc.get('seatId') or '?', sc
    seats: dict[str, dict] = {}
    for c in camps:
        sid, sc = seat_of(c)
        seats.setdefault(sid, sc)
    live = [c for c in camps if c.get('live') is True]
    live_seats = sorted({seat_of(c)[0] for c in live})
    problems = []
    if any(sc.get('reason') == 'govern:kill_switch_global' for sc in seats.values()):
        problems.append('the global kill switch is on: every seat is paused')
    if not live:
        problems.append('no LinkedIn campaign is live')
    blocked = [(s, (seats.get(s) or {}).get('reason') or 'cannot send') for s in live_seats
               if not (seats.get(s) or {}).get('canPace')]
    problems += [f'seat {s} behind a live campaign cannot send ({why})' for s, why in blocked
                 if why != 'govern:kill_switch_global']
    pacing = [s for s in live_seats if (seats.get(s) or {}).get('canPace')]
    lines = [f"linkedin engine: {len(live)} of {len(camps)} campaigns live; seats sending: {', '.join(pacing) or 'none'}"
             + ('; blocked: ' + ', '.join(f'{s} ({w})' for s, w in blocked) if blocked else ''),
             'linkedin engine: dryRun is not readable from here (control:status has no facade route): '
             'the box or the laptop runs control:status for dryRun=false']
    rec = {'campaigns': len(camps), 'live': len(live), 'seats_sending': pacing,
           'blocked': [{'seat': s, 'reason': w} for s, w in blocked], 'dry_run': 'not readable from the facade',
           'problems': problems}
    return lines, problems, rec


def engine_check(e: dict) -> tuple[list[str], list[str], dict]:
    ec = code_import('tools.linkedin.engine_client')
    client = ec.EngineClient(base_url=e.get('ENGINE_URL'), api_key=e.get('ENGINE_FACADE_KEY'), timeout=30)
    return engine_verdict(client.list_campaigns())


def vendor_health(e: dict, http=None, now_: datetime | None = None) -> dict:
    """The daily review's vendor part only (runbook 'Before the round' 2;
    Luka 10-08: a paid vendor with zero finds, refusals, errors or a low
    balance leads the message): the balances plus the last 24 h / 7 days of
    usage from the run reports and the Apify run list, and daily_review's
    own red_flags over them. Read-only, a few free GETs; never the slow
    Attio part of the review. A balance whose key is not a batch secret
    (InboxKit) is left out, not flagged."""
    dr = code_import('tools.planner.daily_review')
    http = http or dr._http
    clock = now_ or datetime.now(timezone.utc)
    since7 = clock - timedelta(days=7)
    watch = dr._read_json(os.path.join(ROOT, dr.WATCHLIST_PATH)) or {}
    reports = dr.load_reports(ROOT, since7, clock)
    balances = dr.read_balances(e, http)
    skipped = [v for v, b in balances.items() if not b.get('ok') and dr.BALANCE_READS[v][0] not in REQUIRED_ENV
               and not e.get(dr.BALANCE_READS[v][0])]
    for v in skipped:
        balances.pop(v)
    runs, vulnv_id, err = dr.read_apify_runs(e, since7, http)
    notes = [f'Apify run list unavailable ({err}): Apify and vulnv from the run reports only'] if err else []
    notes += [f'{dr.LABEL.get(v, v)}: no key on this machine (not a batch vendor), not read' for v in skipped]
    usage = {w: dr.vendor_usage(reports, since=clock - delta, apify_runs=runs, vulnv_actor_id=vulnv_id)
             for w, delta in dr.WINDOWS}
    for u in usage.values():
        u.pop('_untracked_contact_reports', None)
    return {'as_of': clock.strftime('%Y-%m-%d %H:%M UTC'), 'flags': dr.red_flags(usage, balances, watch, clock.date()),
            'table': dr.render_vendor_table(usage, balances, None), 'notes': notes}


def spend_check(e: dict) -> dict:
    """The spend guard (tools/finder/spend_guard.py, contract C1) over this
    machine's secrets: {'ok', 'apify_left_usd', 'findymail_has_capacity',
    'refuse', 'warn'}. A guard that cannot run is a warn, never a refuse
    (C1: a flaky balance read never blocks a round)."""
    try:
        return code_import('tools.finder.spend_guard').check(e)
    except Exception as ex:  # noqa: BLE001
        return {'ok': True, 'apify_left_usd': None, 'findymail_has_capacity': None, 'refuse': [],
                'warn': [f'spend guard not run ({type(ex).__name__}: {redact(str(ex))})']}


def cmd_check(a) -> int:
    """Before anything is paid: secret names present (values never printed),
    Python, a sheet source, P on the plan day (--plan-today), the LinkedIn
    engine (--linkedin), Apify and Exa, vendor health, the spend guard, and
    that git can push. --out writes the findings as JSON (round.py puts the
    vendor health at the top of the round report). Vendor red flags are
    reported, never a reason to stop: the Claude Code side reads them first,
    then runs. The spend guard's refuse (Apify under $10 left this cycle:
    every Apify call, the prod reply agent's too, fails once the cap is
    spent) is NOT READY; its warns (Findymail with no capacity, a balance not
    read) are printed in the vendor block and kept as vendor-health notes."""
    import urllib.error
    import urllib.request
    e, bad = env(), []
    plan_today, linkedin = getattr(a, 'plan_today', None), bool(getattr(a, 'linkedin', False))
    rec: dict = {'at': now(), 'plan_today': plan_today, 'linkedin': linkedin}
    missing = [k for k in REQUIRED_ENV if not e.get(k)]
    print(f'secrets: {"all " + str(len(REQUIRED_ENV)) + " set" if not missing else "MISSING " + ", ".join(missing)}')
    bad += missing
    if e.get('SENDING_PROVIDER') and e['SENDING_PROVIDER'] != 'smartlead':
        print('SENDING_PROVIDER must be smartlead')
        bad.append('SENDING_PROVIDER')
    print(f'python: {sys.version.split()[0]}')
    try:                                   # batch_log and the reply dates need the zone database
        from zoneinfo import ZoneInfo
        ZoneInfo('Europe/London'), ZoneInfo('America/New_York')
        print(f"time zone: {e.get('TZ') or 'machine default'} (zone data present)")
    except Exception as ex:  # noqa: BLE001
        print(f'time zone: zone data missing ({type(ex).__name__}): pip install tzdata')
        bad.append('tzdata')
    if sys.version_info < (3, 10):
        bad.append('python>=3.10')
    where, ok = sheet_status(e, a.sheet_snapshot)
    print(f'sheet: {where}')
    if not ok:
        bad.append('sheet')
    reader = sheet_reader(e, a.sheet_snapshot) if ok else None
    # The outreach copy check reads the Outreach Copy sheet (oc.SHEET_ID), never
    # the planner sheet `reader` above reads (demand_check's own job): a mixed-up
    # reader fetches the wrong tabs and every check comes back sheet_unreadable.
    oc_reader = None
    if ok:
        try:
            oc_sheet_id = code_import('tools.ingest.outreach_copy').SHEET_ID
            oc_reader = sheet_reader(e, a.sheet_snapshot, sheet_id=oc_sheet_id)
        except Exception:  # noqa: BLE001 - fail closed: outreach_copy_check treats None as unreadable
            oc_reader = None
    try:
        oc_line, oc_rec, oc_rc = outreach_copy_check(e, oc_reader)
    except Exception as ex:  # noqa: BLE001 - fail closed: a crash is still 'bad', never a stop
        oc_line, oc_rec, oc_rc = f'outreach copy: not read ({type(ex).__name__}: {redact(str(ex))})', {}, 1
    print(oc_line)
    rec['outreach_copy'] = oc_rec
    if oc_rc != 0:
        bad.append('outreach copy')
    live_hooks = oc_rec.get('live_hooks') or []
    h2_live = any(h.get('signal') == 'hiring' for h in live_hooks)
    if 'live_hooks' not in oc_rec:
        # the check never produced a record at all (crash, unreadable sheet):
        # H2's status is unknown, never "not Live". A stale-but-read record
        # (oc_rc != 0 with its own live_hooks list) still reports normally.
        print('treg: not checked (outreach copy unreadable, H2 status unknown)')
    elif h2_live and not e.get('TREG_TOKEN'):
        print('treg: TREG_TOKEN MISSING (H2 is Live)')
        bad.append('TREG_TOKEN')
    elif h2_live:
        print('treg: ok (H2 is Live)')
    else:
        print('treg: not needed (H2 not Live)')
    if plan_today:
        if reader is None:
            print(f'plan day {plan_today}: not checked (no sheet source)')
            lines, miss, d = [], ['sheet'], {'error': 'no sheet source'}
        else:
            try:
                lines, miss, d = demand_check(reader, plan_today, linkedin)
            except Exception as ex:  # noqa: BLE001 - an unreadable day is not a day with P
                lines, miss = [f'plan day {plan_today}: the planner sheet read failed ({type(ex).__name__}: '
                               f'{redact(str(ex))})'], ['unreadable']
                d = {'error': lines[0]}
        for line in lines:
            print(line)
        rec['demand'] = d
        if miss:
            bad.append('plan_today')
    if linkedin:
        miss = [k for k in ENGINE_ENV if not e.get(k)]
        print(f'linkedin engine: {"ENGINE_URL and ENGINE_FACADE_KEY set" if not miss else "MISSING " + ", ".join(miss)}')
        bad += miss
        if not miss:
            try:
                lines, problems, d = engine_check(e)
            except Exception as ex:  # noqa: BLE001 - the key or the route failed: not ready, never guessed
                lines, problems, d = [], [f'GET /campaigns failed ({type(ex).__name__})'], {}
            for line in lines + [f'linkedin engine: {p}' for p in problems]:
                print(line)
            rec['linkedin_engine'] = dict(d, problems=problems)
            if problems:
                bad.append('linkedin engine')
    try:
        req = urllib.request.Request('https://api.apify.com/v2/users/me/limits',
                                     headers={'Authorization': f"Bearer {e.get('APIFY_TOKEN', '')}"})
        lim = (json.load(urllib.request.urlopen(req, timeout=30)).get('data') or {}).get('limits') or {}
        line, ok = apify_check(lim)
        print(line)
        if not ok:
            bad.append('APIFY_TOKEN')
    except Exception as ex:  # noqa: BLE001
        print(f'apify: limits not readable ({type(ex).__name__})')
        bad.append('APIFY_TOKEN')
    # Listing and hook research need Exa: on 10-13 its credits ran out mid-day
    # and every research call came back 402 NO_MORE_CREDITS.
    try:
        req = urllib.request.Request('https://api.exa.ai/search', method='POST',
                                     data=json.dumps({'query': 'property management', 'numResults': 1}).encode(),
                                     headers={'x-api-key': e.get('EXA_API_KEY', ''), 'Content-Type': 'application/json'})
        urllib.request.urlopen(req, timeout=30).read()
        print('exa: credits ok')
    except urllib.error.HTTPError as ex:
        print(f'exa: HTTP {ex.code} {"(out of credits: top up at dashboard.exa.ai)" if ex.code == 402 else ""}')
        bad.append('EXA_API_KEY')
    except Exception as ex:  # noqa: BLE001
        print(f'exa: not reachable ({type(ex).__name__})')
        bad.append('EXA_API_KEY')
    try:
        vh = vendor_health(e)
    except Exception as ex:  # noqa: BLE001 - vendor health is a report, never a reason to stop
        vh = {'error': f'{type(ex).__name__}: {redact(str(ex))}', 'flags': [], 'table': [], 'notes': []}
    print(f"vendor health: {len(vh['flags'])} red flag(s)" if not vh.get('error')
          else f"vendor health: not read ({vh['error']})")
    for f in vh['flags']:
        print(f'  RED FLAG {f}')
    sg = spend_check(e)
    for line in sg['refuse']:
        print(f'  SPEND GUARD REFUSES: {line}')
    for line in sg['warn']:
        print(f'  spend guard warns: {line}')
    if sg['ok']:                           # the Apify figure prints even next to a warn
        left = sg.get('apify_left_usd')
        print(f'  spend guard: ok (Apify ${left:.2f} left this cycle)' if isinstance(left, (int, float))
              else '  spend guard: ok')
    if not sg['ok']:
        bad.append('spend guard: ' + '; '.join(sg['refuse']))
    vh['notes'] = list(vh.get('notes') or []) + [f'Spend guard: {w}' for w in sg['warn']]
    rec['vendor_health'], rec['spend_guard'] = vh, sg
    push = subprocess.run(['git', 'push', '--dry-run', '-q', 'origin', 'HEAD:main'], cwd=ROOT, text=True,
                          capture_output=True)
    print(f'git push to main: {"ok" if push.returncode == 0 else "FAILS: " + push.stderr.strip()[:160]}')
    rec.update(bad=bad, ready=not bad)
    if getattr(a, 'out', None):
        full = a.out if os.path.isabs(a.out) else os.path.join(ROOT, a.out)
        os.makedirs(os.path.dirname(full), exist_ok=True)
        writej(full, rec)
    print('check: OK' if not bad else f'check: NOT READY ({", ".join(bad)})')
    return 0 if not bad else 1


def cmd_snapshot(a) -> int:
    """Run where the real gsheets helper works (box or laptop): saves the three
    ranges the planner reads, so a cloud agent needs no Google login."""
    sys.path.insert(0, ROOT)
    from tools.planner import sheet as sheet_mod
    cli = sheet_mod.GsheetsCLI(dry_run=True)
    ranges = [sheet_mod.CAMPAIGNS_RANGE, sheet_mod.RULES_RANGE, sheet_mod.DEMAND_RANGE_FMT.format(tab=a.month)]
    snap = {'sheet_id': cli.sheet_id, 'taken': now(), 'ranges': {r: cli.get(r) for r in ranges}}
    writej(a.out, snap)
    print(f'wrote {a.out}: ' + ', '.join(f'{r} ({len(v)} rows)' for r, v in snap['ranges'].items()))
    return 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    sub = ap.add_subparsers(dest='cmd', required=True)
    i = sub.add_parser('init')
    i.add_argument('--label', required=True)
    i.add_argument('--batch', required=True)
    i.add_argument('--today', required=True)
    i.add_argument('--plan-today')
    i.add_argument('--plan-date', default='2026-10-06')
    i.add_argument('--max-rounds', type=int, default=MAX_ROUNDS_DEFAULT)
    i.add_argument('--budget', type=float, default=BUDGET_DEFAULT)
    i.add_argument('--skip-sweep', action='store_true')
    i.add_argument('--sheet-snapshot')
    i.add_argument('--no-push', action='store_true')
    i.add_argument('--no-push-main', action='store_true')
    i.add_argument('--force', action='store_true')
    i.add_argument('--round', action='store_true', help="round mode: round.py picks, finds and banks")
    i.add_argument('--linkedin', action='store_true', help='presence read + LinkedIn approve/queue')
    for name in ('go', 'run'):
        p = sub.add_parser(name)
        p.add_argument('stage', choices=STAGES)
    wt = sub.add_parser('wait')
    wt.add_argument('--max-seconds', type=int, default=540)
    sub.add_parser('status')
    cm = sub.add_parser('commit')
    cm.add_argument('--message', default='checkpoint')
    ck = sub.add_parser('check')
    ck.add_argument('--sheet-snapshot')
    ck.add_argument('--linkedin', action='store_true',
                    help='also check the LinkedIn engine (and require LinkedIn P on --plan-today)')
    ck.add_argument('--plan-today', help='refuse when this day has no P for email (and LinkedIn with --linkedin)')
    ck.add_argument('--out', help='also write the findings as JSON here (round.py reads the vendor health)')
    sn = sub.add_parser('snapshot-sheet')
    sn.add_argument('--out', required=True)
    sn.add_argument('--month', required=True, help="the planner tab, e.g. 'Oct 2026'")
    a = ap.parse_args(argv)
    if a.cmd == 'run':
        return run_stage(a.stage)
    return {'init': cmd_init, 'go': cmd_go, 'wait': cmd_wait, 'status': cmd_status, 'commit': cmd_commit,
            'check': cmd_check, 'snapshot-sheet': cmd_snapshot}[a.cmd](a)


if __name__ == '__main__':
    signal.signal(signal.SIGPIPE, signal.SIG_DFL)
    sys.exit(main())
