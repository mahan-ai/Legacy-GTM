#!/usr/bin/env python3
"""EXPERIMENTAL (2026-10-13): the workflow engine of a Cursor round, four
25-account batches inside ONE Cursor cloud agent (DESIGN-v3.md). It plays the
part batch-to-review-v5.js plays in Claude Code: code decides what runs next,
and the agent only launches the judgment jobs this script prints.

    round.py init --label L --batches b1,b2,b3,b4 --today T [--plan-today PT] [--plan-date D]
                  [--linkedin-batch b1|none] [--max-rounds 6] [--budget 2.00] [--max-jobs 6]
                  [--sheet-snapshot PATH] [--no-push] [--force] [--takeover]
    round.py next [--max-seconds 540] [--settle 180] [--hold-all]   # the ONLY command the agent loops on
    round.py status [--json]                           # read-only
    round.py retry <bN|prepare>
    round.py report --written
    round.py dispatch --approval '<the approval line>' --batches b1,b2 [--apply]
    round.py writeback [--apply]
    round.py commit --message M

Why: on 10-13 five agents on five VMs picked the same accounts and loaded
Attio together. Here the shared steps (check, sweep, ONE pick, ONE people
search, ONE bank) run once in a background `_prepare`, then the four batch.py
pipelines run as background processes in this one checkout, and every `next`
launches what can run and prints the jobs that need a model.

Who writes what, so no two processes ever write one file: the round state
only the foreground commands here; <D>-<L>-round-prepare.json only `_prepare`;
each batch state only its own batch.py process.

The planner sheet's Batches tab (batch_log.py) shows each batch's stage and
is synced by the round itself, always after a commit and push of the state it
shows (so a laptop that pulls sees the same): after prepare's pick, find and
bank; by each batch.py process at its stage starts and ends, email rounds and
freeze; whenever `next` sees a batch stage change its own live batch.py
process is not syncing (started too); when a batch is marked failed; at the
round report (drafted and written); at the approval, every dispatch status
change and the writeback (round_dispatch.py). Every call is --min-interval-s
120: batch_log.py runs one trailing sync for a call it skips, so none is lost.
The failure exits the agent stops on (prepare FAILED, a batch marked failed, a
dispatch stopped or failed) are --min-interval-s 0: synced at once, since a
paused VM may never run a trailing sync. A failed sync is one line in the round
log, never a failed step.

`next` exits 0 = run the printed jobs (or: wait for Luka, run dispatch again, done),
1 = stop and report the error, 3 = call next again, 4 = write the round report.

Parity with the Claude Code runbook (10-15 audit): a new round's label must
start with cursor- (batch_log.py shows only loop-* and cursor-* rounds on the
Batches tab); prepare's first step, batch.py check, refuses a plan day with
no P for email (and LinkedIn with a LinkedIn batch), reads the LinkedIn
engine and writes the vendor health the report leads with
(<D>-<L>-preflight.json), all before anything is paid; and before the report
is drafted the hard rule-breakers' drafts are set to hook_status=rejected
(round_dispatch.reject_rule_breakers), which the report lists at the top.
"""
from __future__ import annotations

import argparse
import contextlib
import fcntl
import glob
import importlib.util
import json
import math
import os
import re
import signal
import socket
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone

HERE = os.path.dirname(os.path.abspath(__file__))
# ROUND_ROOT and ROUND_BATCH_PY exist for the offline tests (a temp repo with fake tools).
ROOT = os.path.abspath(os.environ.get('ROUND_ROOT') or os.path.join(HERE, '..', '..', '..', '..'))
BATCH_PY = os.path.abspath(os.environ.get('ROUND_BATCH_PY') or os.path.join(HERE, 'batch.py'))
W = 'context/process/workflows/batch'
X = 'context/process/workflows/batch-cursor'
RUNS = 'tools/planner/runs'

SUBAGENTS = {'listings': 'batch-listings', 'identify': 'batch-identify',
             'email1': 'batch-email1-writer', 'verify1': 'batch-email1-verifier',
             'write': 'batch-hook-writer', 'judge': 'batch-hook-judge'}
PRIORITY = ('listings', 'identify', 'email1', 'write', 'verify1', 'judge')
SPLITTABLE = ('listings', 'identify')   # openers/write/judge: one writer per batch keeps sentence shapes distinct
IDENTIFY_MAX = 4                        # prompts per identify job
# At most this many firms per listings subagent (a listings prompt holds up to 5
# firms, tools/research/listings.py DEFAULT_BATCH_SIZE), so each subagent's
# context stays small (cost research 2026-10-24: a 4-prompt job re-reads 20
# firms' pages on every call). To keep speed, a wave of listings jobs may run
# up to LISTINGS_MAX_JOBS subagents instead of --max-jobs: single-prompt waves
# took 15-20 min, 2-5-prompt waves 27-44 min, so ~20 prompts in 2 waves of 12
# is about today's time, where 4 waves of 6 would add ~+20 min. Cursor has no
# fixed subagent cap ("spinning up multiple dozens may run into issues").
# Off switch: LISTINGS_FIRMS_PER_JOB=0 (one job per batch, split into spare
# slots, at --max-jobs: the rule since 2026-10-13).
LISTINGS_FIRMS_PER_PROMPT = 5
LISTINGS_FIRMS_PER_JOB = int(os.environ.get('LISTINGS_FIRMS_PER_JOB') or 5)
LISTINGS_MAX_JOBS = int(os.environ.get('LISTINGS_MAX_JOBS') or 12)
MAX_ISSUES = 3                          # a prompt issued this often and still invalid is given up
ISSUE_GRACE_S = 20 * 60                 # a re-issue sooner than this, with no response written since, is not counted
TAKEOVER_QUIET_MIN = 30                 # another host active this recently may still be running the round
MAX_STAGE_ATTEMPTS = 2                  # a stage that fails or is lost twice marks its batch failed
MAX_PREPARE_LAUNCHES = 3                # a prepare process that keeps dying stops the round
FIND_FAIL_SHARE = 0.25                  # more accounts than this with no finder report = a setup problem, not a blip
FIND_CAP_USD = '0.60'                   # the per-account finder cap find.sh uses
POLL = 10                               # seconds between checks while next blocks
# A wave with jobs waits up to SETTLE_S for these running stages, which end in
# model jobs soon (cursor-oct15a: prepare 17-66 s, contact2 95-222 s,
# hooks-write and hooks-judge 2-5 s), so their jobs join it. contact (the
# email-lookup rounds, 26-43 min) never ends inside a settle and finish ends in
# the report: neither delays a wave. Off switch, the rule before 2026-10-16
# (every running stage holds, 120 s): next --hold-all --settle 120.
SETTLE_S = 180
WAVE_HOLD_STAGES = ('prepare', 'contact2', 'hooks-write', 'hooks-judge')
LABEL_PREFIX = 'cursor-'                # batch_log.py's Batches tab rows: loop-* (Claude Code) and cursor-* only
CHILDREN: dict[int, subprocess.Popen] = {}


def now() -> str:
    return datetime.now(timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')


def _load(path: str, name: str):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


batch = _load(BATCH_PY, 'batch')
batch.ROOT = ROOT       # one root for both (they only differ under the tests' ROUND_ROOT)


def _lib(name: str):
    """round_report / round_dispatch, loaded only by the commands that use
    them, so next and status never depend on them."""
    return _load(os.path.join(HERE, f'{name}.py'), name)


class PrepError(RuntimeError):
    pass


class LockBusy(RuntimeError):
    pass


# ------------------------------------------------------------------ files

def full(rel: str) -> str:
    return rel if os.path.isabs(rel) else os.path.join(ROOT, rel)


def exists(rel: str) -> bool:
    return os.path.exists(full(rel))


def readj(rel: str, default=None):
    try:
        with open(full(rel)) as f:
            return json.load(f)
    except FileNotFoundError:
        return default


def writej(rel: str, obj) -> None:
    """tmp + os.replace, so a reader never sees half a file."""
    p = full(rel)
    os.makedirs(os.path.dirname(p), exist_ok=True)
    tmp = f'{p}.{os.getpid()}.tmp'
    with open(tmp, 'w') as f:
        json.dump(obj, f, indent=1)
    os.replace(tmp, p)


def tail(out: str, n: int = 15) -> str:
    return '\n'.join((out or '').strip().splitlines()[-n:])


def file_tail(rel: str, n: int = 8) -> str:
    try:
        with open(full(rel), errors='replace') as f:
            return tail(f.read()[-20000:], n)
    except OSError:
        return ''


def slug(domain: str) -> str:
    """find.sh's and bank.py's slug of a domain."""
    return re.sub(r'[^a-z0-9]+', '-', domain.lower())


def finder_slug(label: str) -> str:
    """The finder's run-id slug of a label (tools/finder/find.py _slugify)."""
    return re.sub(r'[^a-z0-9]+', '-', label.lower()).strip('-') or 'run'


def repo_rel(p: str) -> str:
    """A prompt path as repo-relative. Prompts are written with the absolute
    path of the VM that prepared them (/workspace/... on Cursor), and a round
    can resume on another machine."""
    if not os.path.isabs(p):
        return os.path.normpath(p)
    for r in (ROOT, os.path.realpath(ROOT)):
        if p.startswith(r + os.sep):
            return os.path.relpath(p, r)
    i = p.find('/tools/research/runs/')
    return p[i + 1:] if i >= 0 else p


def minutes_since(ts: str | None) -> int | None:
    try:
        t = datetime.strptime(ts or '', '%Y-%m-%dT%H:%M:%SZ').replace(tzinfo=timezone.utc)
    except ValueError:
        return None
    return int((datetime.now(timezone.utc) - t).total_seconds() // 60)


# ------------------------------------------------------------------ round paths and state

def rs_rel(D: str, L: str) -> str:
    return f'{RUNS}/{D}-{L}-round-state.json'


def log_rel(rs: dict) -> str:
    return f"{RUNS}/{rs['plan_date']}-{rs['label']}-round.log"


def cohort_rel(rs: dict, b: str) -> str:
    return f"{RUNS}/{rs['plan_date']}-{rs['label']}-{b}-cohort.txt"


def find_rel(rs: dict) -> str:
    return f"{RUNS}/{rs['plan_date']}-{rs['label']}-find.txt"


def todo_rel(rs: dict) -> str:
    return f"{RUNS}/{rs['plan_date']}-{rs['label']}-find-todo.txt"


def batch_log_rel(rs: dict, b: str) -> str:
    return f"{RUNS}/{rs['plan_date']}-{rs['label']}-{b}-cursor.log"


def ptr_dir() -> str:
    return os.path.join(ROOT, '.cursor-round')


def current_ptr() -> str:
    return os.environ.get('ROUND_POINTER') or os.path.join(ptr_dir(), 'current.json')


def save_round(rs: dict) -> None:
    rs['updated'], rs['updated_by'] = now(), host_id()      # the heartbeat a resume on another VM reads
    writej(rs_rel(rs['plan_date'], rs['label']), rs)


def write_batch_ptr(rs: dict, b: str) -> str:
    """Regenerated before every batch.py call: a fresh VM after a lost one has none."""
    p = os.path.join(ptr_dir(), f"{rs['label']}-{b}.json")
    writej(p, {'state': rs['state_paths'][b], 'B': f"{rs['label']}-{b}"})
    return p


def write_pointers(rs: dict) -> None:
    writej(current_ptr(), {'state': rs_rel(rs['plan_date'], rs['label'])})
    for b in rs['batches']:
        write_batch_ptr(rs, b)


def load_round() -> dict:
    ptr = readj(current_ptr())
    if not ptr:
        raise SystemExit('no round on this machine: run the round.py init you started with (it resumes a round that exists)')
    rs = readj(ptr['state'])
    if rs is None:
        raise SystemExit(f"round state {ptr['state']} is missing: run round.py init again")
    return rs


def batch_state(rs: dict, b: str) -> dict | None:
    """None when missing; {'_unreadable': why} when it does not parse (a git
    conflict marker after an autostash pop is the realistic cause)."""
    try:
        return readj(rs['state_paths'][b])
    except ValueError as e:
        return {'_unreadable': f"{rs['state_paths'][b]}: {e}"}


def log_event(rs: dict, msg: str) -> None:
    with open(full(log_rel(rs)), 'a') as f:
        f.write(f'[{now()}] {msg}\n')


@contextlib.contextmanager
def round_lock(wait_s: float):
    """One foreground round.py command at a time: Cursor stops waiting on a
    terminal after ~30 s, so the agent can start a second next while the
    first still runs; two would launch every stage twice."""
    os.makedirs(ptr_dir(), exist_ok=True)
    f = open(os.path.join(ptr_dir(), 'round.lock'), 'a+')
    end, said = time.time() + wait_s, False
    while True:
        try:
            fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
            break
        except BlockingIOError:
            if not said:
                print('another round.py command is running on this machine; waiting for it to finish')
                said = True
            if time.time() >= end:
                f.close()
                raise LockBusy()
            time.sleep(1)
    try:
        yield
    finally:
        fcntl.flock(f, fcntl.LOCK_UN)
        f.close()


# ------------------------------------------------------------------ processes

def host_id() -> str:
    """Hostname plus the Linux boot id: a replacement Cursor VM can share the
    hostname, and a pid from the lost VM must never look alive."""
    h = socket.gethostname()
    try:
        with open('/proc/sys/kernel/random/boot_id') as f:
            h += ':' + f.read().strip()
    except OSError:
        pass
    return h


def alive(pid, needle: str) -> bool:
    """A process we can wait on: ours (polled, so a finished one is reaped),
    or one whose command line names `needle`. kill 0 alone is fooled by an
    unreaped orphan (a container whose PID 1 never reaps) and by pid reuse."""
    try:
        pid = int(pid)
    except (TypeError, ValueError):
        return False
    if pid in CHILDREN:
        return CHILDREN[pid].poll() is None
    try:
        os.kill(pid, 0)
    except OSError:
        return False
    try:
        out = subprocess.run(['ps', '-o', 'stat=', '-o', 'command=', '-p', str(pid)], capture_output=True,
                             text=True).stdout.strip()
    except OSError:
        return True
    if not out:
        return False
    stat, _, cmd = out.partition(' ')
    return not stat.startswith('Z') and needle in cmd


def launch(cmd: list[str], log: str, env_: dict) -> int:
    """Detached (its own session), so it outlives this command and the
    agent's terminal; output appended to `log`."""
    with open(full(log), 'a') as f:
        f.write(f'\n$ {" ".join(cmd)}   [{now()}]\n')
        f.flush()
        p = subprocess.Popen(cmd, cwd=ROOT, env=env_, stdout=f, stderr=subprocess.STDOUT,
                             stdin=subprocess.DEVNULL, start_new_session=True)
    CHILDREN[p.pid] = p
    return p.pid


def tool_env(rs: dict) -> dict:
    """batch.env(), plus the sheet snapshot stand-in when no real gsheets
    helper is configured (pick.py reads the planner sheet; same rule as batch.sh_code)."""
    e = batch.env()
    snap = rs.get('sheet_snapshot')
    if snap and not e.get('GSHEETS_BIN'):
        e['GSHEETS_BIN'] = os.path.join(ROOT, X, 'gsheets_replay.py')
        e['GSHEETS_SNAPSHOT'] = full(snap)
    return e


def py(*args) -> list[str]:
    return [sys.executable, '-u', *args]


LOG_SYNC_MIN_S = 120          # batch_log.py schedules one trailing sync for a call it skips
LOG_SYNC_TIMEOUT_S = 900      # a foreground sync (in _prepare) never hangs the round


def log_sync_cmd(min_s: int = LOG_SYNC_MIN_S) -> list[str]:
    return py(f'{W}/batch_log.py', 'sync', '--apply', '--quiet', '--min-interval-s', str(min_s))


def log_sync(rs: dict, background: bool = False, min_s: int = LOG_SYNC_MIN_S) -> None:
    """Refresh the Batches tab (batch_log.py). Never raises and never fails
    the caller: the log must not stop a round. Output goes to the round log.
    Callers commit what changed first (sync_point)."""
    try:
        if not exists(f'{W}/batch_log.py'):
            log_event(rs, 'batch_log: batch_log.py not found, Batches tab not synced')
        elif background:
            launch(log_sync_cmd(min_s), log_rel(rs), tool_env(rs))
        else:
            prep_run(rs, log_sync_cmd(min_s), timeout=LOG_SYNC_TIMEOUT_S)
    except Exception as e:  # noqa: BLE001
        try:
            log_event(rs, f'batch_log: sync not run ({type(e).__name__}: {e})')
        except Exception:  # noqa: BLE001
            pass


def sync_point(rs: dict, msg: str, files: list[str] | None = None, background: bool = True,
               min_s: int = LOG_SYNC_MIN_S) -> str:
    """Commit and push the round's files (or `files`), THEN sync the Batches
    tab: what the sheet shows is on GitHub first. min_s 0 for a failure exit."""
    out = commit(rs, msg, files)
    log_sync(rs, background=background, min_s=min_s)
    return out


def progress_sig(views: list[dict]) -> list:
    """What the Batches tab reads from each batch state: the stage, every
    stage's status and start (a relaunch is a change too) and the email round."""
    sig = []
    for v in views:
        bs = v.get('state') or {}
        st = bs.get('stages') if isinstance(bs.get('stages'), dict) else {}
        c = bs.get('contact') if isinstance(bs.get('contact'), dict) else {}
        sig.append([v['b'], bs.get('current'), bs.get('next'),
                    sorted([k, x.get('status'), x.get('started')] for k, x in st.items() if isinstance(x, dict)),
                    c.get('round_started'), len(c.get('by_round') or [])])
    return sig


def stage_live_here(bs: dict | None, me: str) -> bool:
    """The batch's current stage process is alive on this host: that batch.py
    process commits and syncs its own changes (batch.sync_point)."""
    st = ((bs or {}).get('stages') or {}).get((bs or {}).get('current') or '')
    return isinstance(st, dict) and st.get('host') == me and alive(st.get('pid'), os.path.basename(BATCH_PY))


def log_progress(rs: dict, pv: dict, views: list[dict]) -> None:
    """Any batch stage change since the last look (a start, an end, a
    failure, an email round): sync the Batches tab in the background (next
    never waits for it). The batch.py process that made the change commits it
    and syncs itself (batch.sync_point); this one is the safety net for a
    process that died before its sync, so it does not commit again, and it
    skips a change made only by batches whose stage process is still alive on
    this host (their own sync covers it: fewer syncs at once). Prepare syncs
    itself."""
    if pv['action'] != 'done':
        return
    sig = progress_sig(views)
    bl = rs.get('batch_log') or {}
    if sig != bl.get('sig'):
        old = {e[0]: e for e in bl.get('sig') or [] if isinstance(e, list) and e}
        changed = [v for v, e in zip(views, sig) if old.get(e[0]) != e]
        me = host_id()
        own = bool(changed) and all(stage_live_here(v.get('state'), me) for v in changed)
        rs['batch_log'] = {'sig': sig, 'changes': bl.get('changes', 0) + 1, 'at': now(),
                           'stages_done': sum(1 for v in views for st in ((v.get('state') or {}).get('stages')
                                                                          or {}).values()
                                              if isinstance(st, dict) and st.get('status') == 'done')}
        save_round(rs)
        if not own:
            log_sync(rs, background=True)


# ------------------------------------------------------------------ git

def round_files(rs: dict) -> list[str]:
    """Every batch's batch_files plus the round's own run files; never `git add -A`."""
    D, L = rs['plan_date'], rs['label']
    out: set[str] = set()
    for b in rs['batches']:
        bs = batch_state(rs, b)
        if bs and '_unreadable' not in bs:
            out.update(batch.batch_files(bs))
    for pat in (f'{RUNS}/{D}-{L}-*', f'tools/*/runs/*-{L}-*'):
        out.update(os.path.relpath(x, ROOT) for x in glob.glob(os.path.join(ROOT, pat)) if os.path.isfile(x))
    return sorted(x for x in out if not x.endswith('.tmp'))


def commit(rs: dict, msg: str, files: list[str] | None = None) -> str:
    try:
        files = sorted({f for f in (round_files(rs) if files is None else files)
                        if not f.endswith('.tmp') and os.path.isfile(full(f))})
        if not files:
            return 'nothing to commit'
        return batch.commit_and_push(files, f"{rs['label']} (cursor round): {msg}",
                                     'Run files only, written by context/process/workflows/batch-cursor/round.py.',
                                     push=not rs.get('no_push'))
    except Exception as e:  # noqa: BLE001 - a failed commit never stops the round; the next call commits again
        return f'commit failed: {type(e).__name__}: {e}'[:300]


def git_pull() -> str:
    """Before the pick and on a resume: see what is already on GitHub
    (coexistence rule 2). batch.merge_upstream, never a stash: the round
    state and the batch states are written while this runs."""
    if not os.path.exists(os.path.join(ROOT, '.git')):
        return 'no git checkout here'
    with batch.git_lock():
        why = batch.merge_upstream('main')
    return 'pulled' if why is None else f'pull failed: {why}'


# ------------------------------------------------------------------ prompts and jobs (pure)

def response_rel(prompt: str) -> str | None:
    """prompts/<kind>-NN.md answers in responses/<kind>-NN.json (tools/research/state.py);
    else the path the prompt names."""
    d, base = os.path.split(prompt)
    if os.path.basename(d) == 'prompts' and base.endswith('.md'):
        return os.path.join(os.path.dirname(d), 'responses', base[:-3] + '.json')
    try:
        with open(full(prompt)) as f:
            m = re.search(r'Write the JSON to:\s*(\S+)', f.read())
    except OSError:
        return None
    return repo_rel(m.group(1)) if m else None


def response_valid(prompt: str) -> bool:
    r = response_rel(prompt)
    if not r:
        return False
    try:
        with open(full(r)) as f:
            obj = json.load(f)
    except (OSError, ValueError):
        return False
    return isinstance(obj, (dict, list)) and len(obj) > 0


def _prio(kind: str) -> int:
    return PRIORITY.index(kind) if kind in PRIORITY else len(PRIORITY)


def group_jobs(pending: list[tuple[str, str, list[str]]], batches: list[str], max_jobs: int,
               listings_firms: int | None = None, listings_jobs: int | None = None) -> list[dict]:
    """pending = [(batch, kind, prompts)] -> jobs [{b, kind, prompts}]. One job
    per (batch, kind), identify in even chunks of at most 4 (5 -> 3+2, not 4+1),
    listings in chunks of at most listings_firms firms (LISTINGS_FIRMS_PER_JOB,
    0 = one job per batch); spare slots go to splitting the biggest listings or
    identify job; past the cap the order is listings > identify > openers >
    write > judge, then batch order, and the rest wait for the next call. The
    cap is max_jobs, raised up to listings_jobs (LISTINGS_MAX_JOBS) as far as
    the wave's chunked listings jobs need it."""
    lf = LISTINGS_FIRMS_PER_JOB if listings_firms is None else listings_firms
    lj = LISTINGS_MAX_JOBS if listings_jobs is None else listings_jobs
    listings_max = max(1, lf // LISTINGS_FIRMS_PER_PROMPT) if lf > 0 else 0
    jobs = []
    for b, kind, prompts in pending:
        if kind == 'identify':
            k = math.ceil(len(prompts) / IDENTIFY_MAX)
        elif kind == 'listings' and listings_max:
            k = math.ceil(len(prompts) / listings_max)
        else:
            k = min(1, len(prompts))
        start = 0
        for i in range(k):
            size = len(prompts) // k + (1 if i < len(prompts) % k else 0)
            jobs.append({'b': b, 'kind': kind, 'prompts': list(prompts[start:start + size])})
            start += size
    jobs.sort(key=lambda j: (_prio(j['kind']), batches.index(j['b']) if j['b'] in batches else len(batches)))
    if listings_max:
        max_jobs = max(max_jobs, min(lj, sum(1 for j in jobs if j['kind'] == 'listings')))
    if len(jobs) > max_jobs:
        return jobs[:max_jobs]
    while len(jobs) < max_jobs:
        cands = [j for j in jobs if j['kind'] in SPLITTABLE and len(j['prompts']) > 1]
        if not cands:
            break
        big = max(cands, key=lambda j: len(j['prompts']))     # first of the biggest = highest priority
        i, h = jobs.index(big), math.ceil(len(big['prompts']) / 2)
        jobs[i:i + 1] = [dict(big, prompts=big['prompts'][:h]), dict(big, prompts=big['prompts'][h:])]
    return jobs


# ------------------------------------------------------------------ survey (read-only) and act

def prepare_view(rs: dict, me: str) -> dict:
    pf = readj(rs['prepare_path'], {}) or {}
    pr = rs.get('prepare_run') or {}
    st = pf.get('status')
    if st == 'done':
        return {'action': 'done', 'file': pf}
    if (pr.get('host') == me and alive(pr.get('pid'), '_prepare')) or \
            (st == 'running' and pf.get('host') == me and alive(pf.get('pid'), '_prepare')):
        return {'action': 'running', 'file': pf}
    if st == 'failed':
        return {'action': 'failed', 'file': pf, 'error': pf.get('error') or 'prepare failed (no error recorded)'}
    if pr.get('attempts', 0) >= MAX_PREPARE_LAUNCHES:
        return {'action': 'failed', 'file': pf,
                'error': f"the prepare process stopped {pr['attempts']} times without finishing:\n"
                         + file_tail(log_rel(rs))}
    return {'action': 'launch', 'file': pf}


def batch_view(rs: dict, b: str, me: str) -> dict:
    """What batch b needs now: running | review | failed | launch (a stage) |
    mark_failed | jobs (prompts without a valid response) | missing | unreadable."""
    v = {'b': b, 'state': batch_state(rs, b), 'pending': {}, 'give_up': []}
    bs, run = v['state'], rs['runs'][b]
    if bs is None:
        return dict(v, action='missing')
    if '_unreadable' in bs:
        return dict(v, action='unreadable', error=bs['_unreadable'])
    if run.get('failed'):
        return dict(v, action='failed', stage=run.get('stage'), error=run.get('error'))
    nxt, stages = bs.get('next'), bs.get('stages') or {}
    if nxt is None:
        if (stages.get('finish') or {}).get('status') == 'done':
            return dict(v, action='review')
        return dict(v, action='mark_failed', stage=bs.get('current'),
                    error='the batch has no next stage but finish is not done')
    st_n = stages.get(nxt) or {}
    if st_n.get('status') == 'running' and st_n.get('host') == me and \
            alive(st_n.get('pid'), os.path.basename(BATCH_PY)):
        # the batch's own record of a live stage process, whatever the round's
        # run record says (it can be stale: never launch a second one)
        return dict(v, action='running', stage=nxt)
    S = run.get('stage')
    if S and S == nxt and run.get('pid') and (stages.get(S) or {}).get('status') != 'done':
        if run.get('host') == me and alive(run['pid'], os.path.basename(BATCH_PY)):
            return dict(v, action='running', stage=S)
        st = stages.get(S) or {}
        if st.get('status') == 'failed' and (st.get('ended') or '') >= (run.get('started') or ''):
            reason, err = 'failed', st.get('error') or 'failed (no error recorded)'
        elif st.get('status') == 'running':
            reason, err = 'lost', 'the stage process is gone (VM lost or killed)'
        else:
            reason, err = 'lost', ('the stage process exited without recording a result:\n'
                                   + file_tail(batch_log_rel(rs, b)))
        if run.get('attempts', {}).get(S, 0) >= MAX_STAGE_ATTEMPTS:
            return dict(v, action='mark_failed', stage=S, error=err)
        return dict(v, action='launch', stage=S, reason=reason, error=err)
    # a task boundary: the stage before is done, or nothing ran yet
    for t in bs.get('tasks') or []:
        if t.get('kind') == 'report':
            continue
        for p in t.get('prompts') or []:
            r = repo_rel(p)
            if r in rs['gave_up'] or response_valid(r):
                continue
            if rs['prompt_attempts'].get(r, 0) >= MAX_ISSUES:
                v['give_up'].append(r)
                continue
            v['pending'].setdefault(t['kind'], []).append(r)
    if v['pending']:
        return dict(v, action='jobs', stage=nxt)
    return dict(v, action='launch', stage=nxt, reason='next', error=None)


def survey(rs: dict) -> tuple[dict, list[dict]]:
    me = host_id()
    pv = prepare_view(rs, me)
    if pv['action'] != 'done':
        return pv, [{'b': b, 'state': batch_state(rs, b), 'pending': {}, 'give_up': [], 'action': 'waiting'}
                    for b in rs['batches']]
    return pv, [batch_view(rs, b, me) for b in rs['batches']]


def act(rs: dict, pv: dict, views: list[dict]) -> None:
    """Launch what survey says can run, give up and mark failures; the views
    are updated in place so the caller sees the launches as running."""
    me, changed, failed = host_id(), False, []
    if pv['action'] == 'launch':
        pr = rs.setdefault('prepare_run', {})
        pid = launch(py(os.path.abspath(__file__), '_prepare', '--state', rs_rel(rs['plan_date'], rs['label'])),
                     log_rel(rs), tool_env(rs))
        pr.update(pid=pid, host=me, started=now(), attempts=pr.get('attempts', 0) + 1)
        log_event(rs, f"launched the round prepare (pid {pid}, attempt {pr['attempts']})")
        pv['action'], changed = 'running', True
    for v in views:
        b, run = v['b'], rs['runs'][v['b']]
        for p in v['give_up']:
            if p not in rs['gave_up']:
                rs['gave_up'].append(p)
                log_event(rs, f'{b}: gave up on {p} after {MAX_ISSUES} issues; the next stage runs with what exists')
                changed = True
        if v['action'] == 'launch':
            S = v['stage']
            e = batch.env()
            e['BATCH_POINTER'] = write_batch_ptr(rs, b)
            e['BATCH_GAVE_UP'] = json.dumps(rs['gave_up'])     # the stage skips a kind whose prompts all gave up
            pid = launch(py(BATCH_PY, 'run', S), batch_log_rel(rs, b), e)
            run.setdefault('attempts', {})[S] = run.get('attempts', {}).get(S, 0) + 1
            run.update(stage=S, pid=pid, host=me, started=now())
            why = '' if v.get('reason') == 'next' else f" after it {v['reason']}: {tail(v.get('error') or '', 3)}"
            log_event(rs, f"{b}: launched {S} (pid {pid}, attempt {run['attempts'][S]}){why}")
            v['action'], changed = 'running', True
        elif v['action'] == 'mark_failed':
            run.update(failed=True, error=v.get('error'), stage=v.get('stage') or run.get('stage'))
            log_event(rs, f"{b}: FAILED at {run['stage']}: {tail(v.get('error') or '', 3)}")
            v['action'], changed = 'failed', True
            failed.append(b)
    if changed:
        save_round(rs)
    if failed:      # runs.<b>.failed is the round's final word: on GitHub, then on the sheet, at once
        log_event(rs, f"commit: {sync_point(rs, ', '.join(failed) + ' FAILED', min_s=0)}")


def counts_as_issue(rs: dict, p: str, t: float) -> bool:
    """An issue counts against a prompt's 3 when it is the first, when a
    response was written since the last counted one (a real attempt that came
    back invalid), or when that one is older than ISSUE_GRACE_S. A next called
    again soon with nothing written (the agent missed the JOB lines, or called
    early) re-prints the job for free instead of burning an issue."""
    last = (rs.get('prompt_issued') or {}).get(p)
    if last is None or t - last >= ISSUE_GRACE_S:
        return True
    r = response_rel(p)
    try:
        return bool(r) and os.path.getmtime(full(r)) >= last - 1     # 1 s: a coarse-mtime filesystem
    except OSError:
        return False


def wave_holders(pv: dict, views: list[dict], hold_all: bool = False) -> list[str]:
    """What keeps a wave with jobs open, up to the settle: each running stage
    in WAVE_HOLD_STAGES ('b2 contact2'). hold_all (the off switch) is the rule
    before 2026-10-16: every running stage and the round prepare."""
    out = ['round prepare'] if hold_all and pv['action'] == 'running' else []
    return out + [f"{v['b']} {v.get('stage')}" for v in views
                  if v['action'] == 'running' and (hold_all or v.get('stage') in WAVE_HOLD_STAGES)]


def issue(rs: dict, views: list[dict], held_s: float | None = None) -> list[dict]:
    """The jobs of this wave; issuing counts against each prompt's 3 issues
    (counts_as_issue). held_s: how long the wave waited for holders after
    this call first saw jobs (the wave record keeps it, to measure the settle)."""
    pending = [(v['b'], kind, ps) for v in views if v['action'] == 'jobs' for kind, ps in v['pending'].items()]
    jobs = group_jobs(pending, rs['batches'], int(rs.get('max_jobs') or 6))
    states = {v['b']: v['state'] or {} for v in views}
    for n, j in enumerate(jobs, 1):
        plan = (states[j['b']].get('final') or {}).get('plan')
        j.update(n=n, subagent=SUBAGENTS.get(j['kind'], f"batch-{j['kind']}"), batch=f"{rs['label']}-{j['b']}",
                 today=rs['today'], plan=plan if plan and exists(plan) else 'none yet')
        t = time.time()
        for p in j['prompts']:
            if counts_as_issue(rs, p, t):
                rs['prompt_attempts'][p] = rs['prompt_attempts'].get(p, 0) + 1
                rs.setdefault('prompt_issued', {})[p] = t
    rs['waves'].append({'at': now(), 'jobs': [{k: j[k] for k in ('n', 'subagent', 'batch', 'kind', 'prompts')}
                                              for j in jobs]})
    if held_s is not None:
        rs['waves'][-1]['held_s'] = round(held_s)
    save_round(rs)
    log_event(rs, f"wave {len(rs['waves'])}: {len(jobs)} jobs, {sum(len(j['prompts']) for j in jobs)} prompts")
    return jobs


# ------------------------------------------------------------------ output

def batch_line(rs: dict, v: dict) -> str:
    b, bs, run = v['b'], v.get('state') or {}, rs['runs'][v['b']]
    c = bs.get('contact') or {}
    look = f"lookups {c.get('rounds', 0)} rounds ${c.get('spend', 0) or 0:.2f} of ${rs['budget']:.2f}"
    starts = [st.get('started') for st in (bs.get('stages') or {}).values() if st.get('started')]
    age = f'batch {minutes_since(min(starts))} min' if starts else 'not started'
    a = v['action']
    if a == 'running':
        what = f"{v['stage']} running {minutes_since(run.get('started')) or 0} min"
    elif a == 'jobs':
        what = f"{v['stage']} waits on jobs (" + ', '.join(f'{k} {len(p)}' for k, p in v['pending'].items()) + ')'
    elif a == 'review':
        what = 'in review'
    elif a == 'failed':
        what = f"FAILED at {v.get('stage')}"
    elif a == 'waiting':
        what = 'waits for the round prepare'
    elif a == 'missing':
        what = 'NO STATE FILE (run round.py init again)'
    elif a == 'unreadable':
        what = f"STATE FILE UNREADABLE ({v.get('error')})"
    elif a == 'launch':
        what = f"{v['stage']} starts on the next call"
    elif a == 'mark_failed':
        what = f"FAILING at {v.get('stage')} (marked on the next call)"
    else:
        what = f"{a} {v.get('stage') or ''}".strip()
    return f'  {b} | {what} | {age} | {look}'


ACTION_WORDS = {'running': 'running', 'jobs': 'waiting on jobs', 'review': 'in review', 'failed': 'failed',
                'waiting': 'waiting for prepare', 'launch': 'starting', 'mark_failed': 'failing',
                'missing': 'missing', 'unreadable': 'unreadable'}


def show(rs: dict, pv: dict, views: list[dict]) -> None:
    pf = pv.get('file') or {}
    prep = pv['action'] if pv['action'] != 'running' else f"running (step {pf.get('step') or 'starting'})"
    counts: dict[str, int] = {}
    for v in views:
        word = ACTION_WORDS.get(v['action'], v['action'])
        counts[word] = counts.get(word, 0) + 1
    print(f"ROUND {rs['label']} | today {rs['today']} | {minutes_since(rs['created']) or 0} min in | "
          f"prepare {prep} | batches: " + ', '.join(f'{n} {k}' for k, n in counts.items()))
    for v in views:
        print(batch_line(rs, v))
    for v in views:
        if v['action'] == 'failed':
            print(f"{v['b']} FAILED at {v.get('stage')}: {tail(v.get('error') or '', 6)}\n"
                  f"  fix the cause, then run: python3 {X}/round.py retry {v['b']}")


def print_jobs(jobs: list[dict]) -> None:
    for j in jobs:
        print(f"JOB {j['n']} | subagent {j['subagent']} | batch {j['batch']} | today {j['today']} | plan {j['plan']}")
        for p in j['prompts']:
            print(f'  {p}')


def short_status(views: list[dict], lead: str = '') -> str:
    parts = [f"{v['b']} {v.get('stage') or ''} {v['action']}".replace('  ', ' ') for v in views]
    return (lead + '; ' if lead else '') + ', '.join(parts)


# ------------------------------------------------------------------ init

def label_used(L: str) -> list[str]:
    """Any run file carrying -<L>- in a runs directory. Broader than batch.py's
    guard on purpose: bank.py and batch.py match reports with loose globs
    (*-<B>-find-<slug>*), so a label that is the tail of an older one
    (oct13r inside cursor-oct13r) would adopt that round's reports."""
    hits = []
    for d in ('tools/planner/runs', 'tools/finder/runs', 'tools/ingest/runs', 'tools/research/runs'):
        hits += glob.glob(os.path.join(ROOT, d, f'*-{glob.escape(L)}-*'))
    return sorted(os.path.relpath(h, ROOT) for h in hits)


def init_batches(rs: dict) -> int:
    """batch.py init --round for every batch with no state yet (never re-init one)."""
    for b in rs['batches']:
        if exists(rs['state_paths'][b]):
            continue
        cmd = py(BATCH_PY, 'init', '--label', rs['label'], '--batch', b, '--today', rs['today'],
                 '--plan-today', rs['plan_today'], '--plan-date', rs['plan_date'],
                 '--max-rounds', str(rs['max_rounds']), '--budget', f"{rs['budget']:.2f}", '--skip-sweep', '--round')
        if b == rs.get('linkedin_batch'):
            cmd.append('--linkedin')
        if rs.get('sheet_snapshot'):
            cmd += ['--sheet-snapshot', rs['sheet_snapshot']]
        if rs.get('no_push'):
            cmd.append('--no-push')
        e = batch.env()
        e['BATCH_POINTER'] = write_batch_ptr(rs, b)
        p = subprocess.run(cmd, cwd=ROOT, env=e, capture_output=True, text=True)
        if p.returncode != 0 or not exists(rs['state_paths'][b]):
            print(f'batch.py init for {b} failed (exit {p.returncode}):\n{tail(p.stdout + p.stderr)}')
            print('NEXT: stop and report this error')
            return 1
        log_event(rs, f'{b}: batch state initialised')
    return 0


def other_host_activity(rs: dict) -> tuple[str, int] | None:
    """(what, minutes ago) when another host wrote the round state or ran a
    batch stage within TAKEOVER_QUIET_MIN, else None. A silent agent is not
    a lost VM: its detached stages may still be paying for lookups."""
    me, seen = host_id(), []
    if rs.get('updated_by') and rs['updated_by'] != me:
        seen.append((f"round state, host {rs['updated_by']}", minutes_since(rs.get('updated'))))
    for b in rs.get('batches') or []:
        bs = batch_state(rs, b) or {}
        st = (bs.get('stages') or {}).get(bs.get('current') or '') or {}
        if st.get('status') == 'running' and st.get('host') and st['host'] != me:
            seen.append((f"{b} {bs.get('current')} running on host {st['host']}", minutes_since(bs.get('updated'))))
    recent = [(w, m) for w, m in seen if m is not None and m < TAKEOVER_QUIET_MIN]
    return min(recent, key=lambda x: x[1]) if recent else None


def cmd_init(a) -> int:
    L, D = a.label, a.plan_date
    batches = [x.strip() for x in a.batches.split(',') if x.strip()]
    if not batches or len(set(batches)) != len(batches) or any(not re.fullmatch(r'[A-Za-z0-9]+', x) for x in batches):
        print(f'--batches must be distinct plain names, e.g. b1,b2,b3,b4 (got {a.batches})')
        return 2
    lb = None if a.linkedin_batch == 'none' else (a.linkedin_batch or batches[0])
    if lb and lb not in batches:
        print(f'--linkedin-batch {lb} is not one of {",".join(batches)} (or pass none)')
        return 2
    with round_lock(600):
        path = rs_rel(D, L)
        if exists(path):
            pulled = git_pull()        # the newest round state on main, before judging who runs it
            rs = readj(path)
            busy = other_host_activity(rs)
            if busy and not a.takeover:
                print(f'pull: {pulled}')
                print(f'round {L} was active on another machine {busy[1]} min ago ({busy[0]}): its VM may '
                      f'still be running it, and two VMs would pay for the same lookups twice. Resume here only '
                      f'when Cursor shows that agent terminated or errored: run this init again with --takeover.')
                print('NEXT: stop and report this error (another VM may still be running this round)')
                return 1
            write_pointers(rs)
            print(f'resumed round {L}' + (' (takeover)' if busy else ''))
            asked = dict({'batches': batches, 'today': a.today, 'linkedin_batch': lb},
                         **({'accounts': a.accounts} if a.accounts is not None else {}))
            diff = [k for k, val in asked.items() if rs.get(k) != val]
            if diff:
                print(f"note: kept the saved round's {', '.join(diff)} (a resume never changes a round)")
            fresh = [b for b in rs['batches'] if not exists(rs['state_paths'][b])]
            if init_batches(rs):
                return 1
            if fresh:
                print(f"commit: {commit(rs, 'initialised')}")
            show(rs, *survey(rs))
            print(f'NEXT: run python3 {X}/round.py next')
            return 0
        if not L.startswith(LABEL_PREFIX):
            # batch_log.py builds Batches tab rows only for loop- and cursor-
            # labels: any other round would never show on Luka's sheet.
            print(f'--label must start with {LABEL_PREFIX} (got {L}): the planner sheet\'s Batches tab shows only '
                  f'{LABEL_PREFIX}* rounds, e.g. {LABEL_PREFIX}oct15a')
            return 2
        if not a.force:
            used = label_used(L)
            if used:
                print(f'label {L} is already used ({used[0]}{f" and {len(used) - 1} more" if len(used) > 1 else ""}): '
                      f'every round needs a new --label, e.g. {L}-2')
                return 1
        rs = {'label': L, 'batches': batches, 'linkedin_batch': lb, 'plan_date': D, 'today': a.today,
              'plan_today': a.plan_today or a.today, 'max_rounds': a.max_rounds, 'budget': a.budget,
              'max_jobs': a.max_jobs, 'accounts': a.accounts, 'sheet_snapshot': a.sheet_snapshot, 'no_push': a.no_push,
              'created': now(), 'updated': now(),
              'state_paths': {b: f'{RUNS}/{D}-{L}-{b}-cursor-state.json' for b in batches},
              'prepare_path': f'{RUNS}/{D}-{L}-round-prepare.json', 'prepare_run': {},
              'runs': {b: {'stage': None, 'pid': None, 'host': None, 'started': None, 'attempts': {},
                           'failed': False, 'error': None} for b in batches},
              'prompt_attempts': {}, 'prompt_issued': {}, 'gave_up': [], 'waves': [], 'report': {'status': 'pending', 'path': None},
              'approval': None, 'dispatch': {}, 'writeback': None}
        save_round(rs)
        write_pointers(rs)
        log_event(rs, f"round initialised: {','.join(batches)}, linkedin {lb or 'none'}")
        if init_batches(rs):
            return 1
        print(f"commit: {commit(rs, 'initialised')}")
        print(f"initialised round {L}: batches {', '.join(f'{L}-{b}' for b in batches)}; "
              f"linkedin {lb or 'none'}; state {path}")
        print(f'NEXT: run python3 {X}/round.py next')
        return 0


# ------------------------------------------------------------------ next

def finish_round(rs: dict, pv: dict, views: list[dict]) -> int:
    rep = rs.setdefault('report', {'status': 'pending', 'path': None})
    drafted = False
    if rep.get('status') in (None, 'pending'):
        # Runbook steps 6-7: the hard rule-breakers' drafts are rejected before
        # Luka reads the report (it lists them). Never raises; a failure is in
        # the report, and dispatch --apply retries it and refuses until it works.
        try:
            rr = _lib('round_dispatch').reject_rule_breakers(rs, ROOT)
            log_event(rs, f"hard rule-breakers: {rr.get('hits')} found, {rr.get('drafts')} drafts, "
                          f"status {rr.get('status')}" + (f" ({rr['error']})" if rr.get('error') else ''))
        except Exception as e:  # noqa: BLE001
            rs['rule_rejects'] = {'status': 'failed', 'error': f'{type(e).__name__}: {e}'[:300], 'at': now()}
            log_event(rs, f"hard rule-breakers: rejection failed: {rs['rule_rejects']['error']}")
        save_round(rs)
        try:
            path = _lib('round_report').draft(rs, ROOT)
        except Exception as e:  # noqa: BLE001
            show(rs, pv, views)
            print(f'the round report draft failed: {type(e).__name__}: {e}')
            print(commit(rs, 'report draft FAILED'))
            print('NEXT: stop and report this error')
            return 1
        rep.update(status='drafted', path=path, drafted=now())
        save_round(rs)
        log_event(rs, f'every batch is in review or failed; report draft {path}')
        drafted = True
    show(rs, pv, views)
    print(f'commit: {commit(rs, short_status(views, "report drafted"))}')
    if drafted:
        log_sync(rs, background=True)      # after the commit: the whole round shows Waiting for you
    print(f"report draft: {rep['path']}")
    rr = rs.get('rule_rejects') or {}
    if rr:
        print(f"hard rule-breakers: {rr.get('hits', 0)} found, {rr.get('drafts', 0)} with an email draft; rejection "
              f"{rr.get('status')}" + (f" ({rr.get('error')})" if rr.get('error') else '')
              + ": the report's 'Hold these before approving' lists them")
    print(f'Fill in the draft (it says what goes where; re-check every number from the files), '
          f'then run: python3 {X}/round.py report --written')
    print('NEXT: write the round report')
    return 4


def cmd_next(a) -> int:
    t0 = time.time()       # a wait for the lock counts too: one call never outlasts the agent's terminal
    try:
        with round_lock(a.max_seconds):
            return _next(a, t0 + a.max_seconds)
    except LockBusy:
        print('NEXT: call next again')
        return 3


def after_report(rs: dict) -> int:
    """The report is written: wait for Luka, or say where dispatch stands, so
    a cut-off dispatch (or a new agent after a lost VM) knows to run it again."""
    show(rs, *survey(rs))
    ap = rs.get('approval')
    if not ap:
        print('nothing to run: the round report is written')
        print("NEXT: wait for Luka's approval")
        return 0
    approved = ap.get('batches') or []
    left = [b for b in approved if ((rs.get('dispatch') or {}).get(b) or {}).get('status') != 'done']
    if left:
        L = rs['label']
        print(f"Luka approved {', '.join(f'{L}-{b}' for b in approved)}; not dispatched yet: "
              f"{', '.join(f'{L}-{b}' for b in left)}. Approval line on record: {ap.get('text')}")
        print(f"python3 {X}/round.py dispatch --approval '<that approval line>' --batches {','.join(approved)}")
        print('NEXT: run the dispatch section again')
        return 0
    print(f"every approved batch is dispatched ({', '.join(approved)}); see round.py status for the counts")
    print('NEXT: done')
    return 0


def _next(a, deadline: float) -> int:
    rs = load_round()
    if (rs.get('report') or {}).get('status') == 'written':
        return after_report(rs)
    save_round(rs)          # the heartbeat: this VM is driving the round
    settle_until = jobs_seen = None
    while True:
        pv, views = survey(rs)
        act(rs, pv, views)
        log_progress(rs, pv, views)
        if pv['action'] == 'failed':
            show(rs, pv, views)
            print(f"round prepare FAILED: {tail(pv.get('error') or '', 15)}")
            print(f'commit: {sync_point(rs, "prepare FAILED", min_s=0)}')
            print(f'fix only an environment cause, then run: python3 {X}/round.py retry prepare')
            print('NEXT: stop and report this error')
            return 1
        if any(v['action'] == 'missing' for v in views):
            show(rs, pv, views)
            print(f'NEXT: stop and report this error (a batch state is missing: run python3 {X}/round.py init again)')
            return 1
        if any(v['action'] == 'unreadable' for v in views):
            show(rs, pv, views)
            print('NEXT: stop and report this error (a batch state file does not parse; never edit it by guesswork)')
            return 1
        if views and all(v['action'] in ('review', 'failed') for v in views):
            return finish_round(rs, pv, views)
        has_jobs = any(v['action'] == 'jobs' for v in views)
        t = time.time()
        if has_jobs:
            # On 10-13 four plans finished 20-60 s apart under the lock: a short
            # wait lets them join one wave instead of four. Only a stage that
            # ends in jobs soon holds it (WAVE_HOLD_STAGES): on 10-15 the email
            # lookups and finish held 4 of 8 waves 50-120 s for no jobs.
            if settle_until is None:
                jobs_seen, settle_until = t, min(t + a.settle, deadline)
            if not wave_holders(pv, views, a.hold_all) or t >= settle_until:
                break
        elif t >= deadline:
            show(rs, pv, views)
            print(f'commit: {commit(rs, short_status(views))}')
            print('nothing for you to run yet: stages are running in the background')
            print('NEXT: call next again')
            return 3
        time.sleep(POLL)
    jobs = issue(rs, views, held_s=time.time() - jobs_seen)
    show(rs, pv, views)
    print_jobs(jobs)
    print(f'commit: {commit(rs, short_status(views, f"{len(jobs)} jobs"))}')
    print('Launch every JOB above now, all at once: one subagent each (the subagent it names), given only its '
          'prompt files, today and plan. When every one has returned, run round.py next again.')
    print('NEXT: run jobs')
    return 0


# ------------------------------------------------------------------ _prepare (background)

def prep_run(rs: dict, cmd: list[str], env_: dict | None = None, timeout: float | None = None) -> tuple[int, str]:
    with open(full(log_rel(rs)), 'a') as log:
        log.write(f'\n$ {" ".join(cmd)}   [{now()}]\n')
        log.flush()
        p = subprocess.run(cmd, cwd=ROOT, env=env_ or tool_env(rs), stdout=subprocess.PIPE,
                           stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL, text=True, timeout=timeout)
        log.write(p.stdout)
        log.write(f'[exit {p.returncode}]\n')
    return p.returncode, p.stdout


def prep_sh(rs: dict, cmd: list[str], what: str) -> str:
    code, out = prep_run(rs, cmd)
    if code != 0:
        raise PrepError(f'{what} exited {code}:\n{tail(out)}')
    return out


def finder_report(b: str, d: str) -> str | None:
    """The same match bank.py uses: tools/finder/runs/*-<B>-find-<slug>*.json
    minus the team-page facts file."""
    hits = [x for x in glob.glob(os.path.join(ROOT, 'tools/finder/runs', f'*-{b}-find-{slug(d)}*.json'))
            if not x.endswith('-site-email-facts.json')]
    return hits[0] if hits else None


def source_failed(b: str, d: str) -> str | None:
    """Why the account's finder report stopped it as result:source_failed (a
    vendor refused or was out: Apify, OpenRouter), else None. Such an account
    has a report, so the no-report count never saw it (audit 2026-10-15)."""
    p = finder_report(b, d)
    try:
        doc = json.load(open(p)) if p else None
    except (OSError, ValueError):
        return None
    for st in (doc or {}).get('stages') or []:
        for x in (st.get('stopped') or []) if isinstance(st, dict) else []:
            if isinstance(x, dict) and x.get('reason') == 'result:source_failed':
                return str(x.get('detail') or 'source failed')[:80]
    return None


def preflight_rel(rs: dict) -> str:
    """batch.py check's findings (round_report puts the vendor health at the
    top of the round report)."""
    return f"{RUNS}/{rs['plan_date']}-{rs['label']}-preflight.json"


def step_check(rs: dict) -> dict:
    """batch.py check, first of all and before anything is paid: secrets,
    sheet, P for email (and LinkedIn with a LinkedIn batch) on the plan day,
    the LinkedIn engine, Apify, Exa, vendor health, the spend guard (Apify
    under $10 left this cycle stops the round here), git push."""
    pulled = git_pull()
    cmd = py(BATCH_PY, 'check', '--plan-today', rs.get('plan_today') or rs['today'], '--out', preflight_rel(rs)) \
        + (['--linkedin'] if rs.get('linkedin_batch') else []) \
        + (['--sheet-snapshot', rs['sheet_snapshot']] if rs.get('sheet_snapshot') else [])
    code, out = prep_run(rs, cmd)
    if code != 0:
        raise PrepError('batch.py check is not OK (nothing was paid):\n' + tail(out))
    try:
        pre = readj(preflight_rel(rs)) or {}
    except ValueError:
        pre = {}
    return {'pull': pulled, 'preflight': preflight_rel(rs) if pre else None,
            'vendor_flags': len((pre.get('vendor_health') or {}).get('flags') or [])}


def step_sweep(rs: dict) -> dict:
    prep_sh(rs, py('-m', 'tools.ingest.sweep_completed', '--apply'), 'sweep_completed')
    return {}


def pick_files(rs: dict) -> list[str]:
    """The pick's files, pushed together. The pool json is dated the pick's
    real day, not the plan date; batch_log on any machine reads it."""
    D, L = rs['plan_date'], rs['label']
    return [cohort_rel(rs, b) for b in rs['batches']] + [find_rel(rs)] + [os.path.relpath(x, ROOT) for pat in (
        f'{RUNS}/{D}-{L}-candidates.json', f'{RUNS}/[0-9][0-9][0-9][0-9]-[0-9][0-9]-[0-9][0-9]-{L}-pool.json',
        f'tools/finder/runs/*-{L}-precheck*', f'tools/ingest/runs/*-{L}-precheck*')
        for x in glob.glob(os.path.join(ROOT, pat))]


def step_pick(rs: dict) -> dict:
    D, L, bs = rs['plan_date'], rs['label'], rs['batches']
    cohorts = [cohort_rel(rs, b) for b in bs]
    if all(exists(c) for c in cohorts):
        if not exists(find_rel(rs)):        # pick died between the cohorts and the job list: rebuild it
            lines = []
            for b in bs:
                with open(full(cohort_rel(rs, b))) as f:
                    lines += [f'{L}-{b} {row.split(chr(9))[1].strip()}' for row in f if row.strip()]
            with open(full(find_rel(rs)), 'w') as f:
                f.write('\n'.join(lines) + '\n')
        # a prepare that died right after the pick never pushed them: push now
        return {'skipped': 'every cohort file exists', 'commit': commit(rs, 'accounts picked', pick_files(rs))}
    pulled = git_pull()
    cmd = [f'{W}/pick.py', '--label', L, '--batches', ','.join(bs), '--plan-date', D, '--today', rs['today']]
    if rs.get('accounts'):
        cmd += ['--accounts', str(rs['accounts'])]
    out = prep_sh(rs, py(*cmd, '--apply'), 'pick.py')
    missing = [c for c in cohorts + [find_rel(rs)] if not exists(c)]
    if missing:
        raise PrepError(f'pick.py exited 0 but wrote no {missing[0]}:\n{tail(out)}')
    # Coexistence rule 2: the account lists reach GitHub the moment they exist,
    # before the people search, so no other round can pick these accounts.
    with open(full(find_rel(rs))) as f:
        n = sum(1 for line in f if line.strip())
    return {'accounts': n, 'pull': pulled, 'commit': commit(rs, 'accounts picked', pick_files(rs))}


def retry_finds(rs: dict, missing: list[tuple[str, str]]) -> list[dict]:
    """One direct finder run per account find.sh left without a report. The
    finder refuses a label whose people CSV exists (a run that died between
    its CSV and its report), so such an account gets <label>-r2; bank.py's
    *-<B>-find-<slug>*.json still matches it."""
    env_ = tool_env(rs)

    def one(pair):
        b, d = pair
        base = label = f'{b}-find-{slug(d)}'
        n = 1
        while glob.glob(os.path.join(ROOT, 'tools/finder/runs', f'*-{finder_slug(label)}-people.csv')):
            n += 1
            label = f'{base}-r{n}'
        cmd = py('-m', 'tools.finder', 'find', '--account', d, '--label', label, '--cap-usd', FIND_CAP_USD)
        p = subprocess.run(cmd, cwd=ROOT, env=env_, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                           stdin=subprocess.DEVNULL, text=True)
        return {'account': f'{b} {d}', 'label': label, 'exit': p.returncode, 'cmd': cmd, 'out': p.stdout}

    with ThreadPoolExecutor(max_workers=min(8, len(missing))) as ex:
        results = list(ex.map(one, missing))
    with open(full(log_rel(rs)), 'a') as log:
        for r in results:
            log.write(f"\n$ {' '.join(r.pop('cmd'))}   [retry, {now()}]\n{tail(r.pop('out'), 40)}\n[exit {r['exit']}]\n")
    return results


def step_find(rs: dict) -> dict:
    with open(full(find_rel(rs))) as f:
        pairs = [tuple(line.split()[:2]) for line in f if len(line.split()) >= 2]
    missing = [(b, d) for b, d in pairs if not finder_report(b, d)]
    with open(full(todo_rel(rs)), 'w') as f:
        f.write(''.join(f'{b} {d}\n' for b, d in missing))
    out = {'accounts': len(pairs), 'searched': len(missing), 'retried': [], 'failed': []}
    if missing:
        code, said = prep_run(rs, ['bash', f'{W}/find.sh', full(todo_rel(rs))])   # its exit says nothing: the reports do
        # ...except the spend guard's refuse (contract C1): find.sh started no
        # account, and the direct retries below would spend the money it refused.
        refused = [x for x in said.splitlines() if x.startswith('spend guard: REFUSE')]
        if code == 1 and refused:
            raise PrepError(f"find.sh did not start, the spend guard refused (nothing was searched): "
                            f"{refused[0][len('spend guard: REFUSE '):]}")
        again = [(b, d) for b, d in missing if not finder_report(b, d)]
        if again:
            out['retried'] = retry_finds(rs, again)
        out['failed'] = [f'{b} {d}' for b, d in missing if not finder_report(b, d)]
    # a report that stopped its account as result:source_failed is a vendor failure too
    out['source_failed'] = [f'{b} {d} ({why})' for b, d in pairs if (why := source_failed(b, d))]
    bad = len(out['failed']) + len(out['source_failed'])
    if bad > FIND_FAIL_SHARE * max(1, len(pairs)):
        raise PrepError(f"{bad} of {len(pairs)} accounts failed the people search after a retry "
                        f"(no finder report: {len(out['failed'])}, a vendor refused or was out: "
                        f"{len(out['source_failed'])}; a vendor or setup problem, not a blip): "
                        f"{', '.join((out['failed'] + out['source_failed'])[:8])}; see {log_rel(rs)}")
    return out


def step_bank(rs: dict) -> dict:
    L = rs['label']
    if glob.glob(os.path.join(ROOT, 'tools/ingest/runs', f'*-{L}-bank*.json')):
        return {'skipped': 'a bank report exists'}
    # bank.py names its run after the job list, so it must be the find.txt, never the todo file
    out = prep_sh(rs, py(f'{W}/bank.py', find_rel(rs), '--apply'), 'bank.py')
    return {'tail': tail(out, 3)}


def step_hiring(rs: dict) -> dict:
    """SIG-H2, once per round: hiring.py only when a Live sales hook's
    signal is hiring (read from step_check's own preflight json, never
    re-read here) and only when this round hasn't already paid for it (a
    `*-{L}-hiring-facts.json` file is itself the lock, same idiom as
    step_bank's). A vendor failure is a red flag on the result, never a
    reason to stop the round (hiring.py itself still exits 0 for one)."""
    L = rs['label']
    if glob.glob(os.path.join(ROOT, 'tools/research/runs', f'*-{L}-hiring-facts.json')):
        return {'skipped': 'a hiring facts file already exists'}
    pre = readj(preflight_rel(rs)) or {}
    live_hooks = (pre.get('outreach_copy') or {}).get('live_hooks') or []
    if not any(h.get('signal') == 'hiring' for h in live_hooks):
        return {'skipped': 'no Live hiring hook (H2 not Live)'}
    cmd = ['-m', 'tools.research', 'hiring']
    for b in rs['batches']:
        cmd += ['--cohort', cohort_rel(rs, b)]
    cmd += ['--label', f'{L}-hiring', '--cap-usd', str(round(0.05 * len(rs['batches']), 2)), '--apply']
    out = prep_sh(rs, py(*cmd), 'hiring')
    flags = [line.strip() for line in out.splitlines() if 'VENDOR FAILED' in line]
    return {'tail': tail(out, 4), 'red_flags': flags}


PREP_STEPS = (('check', step_check), ('sweep', step_sweep), ('pick', step_pick), ('find', step_find),
              ('bank', step_bank), ('hiring', step_hiring))


def cmd_prepare_bg(a) -> int:
    """The shared steps, once per round, each recorded as it ends so a rerun
    (lost VM, retry) skips what is done. Writes only the prepare file."""
    rs = readj(a.state)
    pp, me = rs['prepare_path'], host_id()
    os.makedirs(ptr_dir(), exist_ok=True)
    lock = open(os.path.join(ptr_dir(), f"{rs['label']}-prepare.lock"), 'a+')
    try:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        print('another prepare of this round is running; leaving it to finish')
        return 0
    pf = readj(pp, {}) or {}
    steps = pf.setdefault('steps', {})
    pf.update(status='running', pid=os.getpid(), host=me, started=now(), ended=None, error=None)
    writej(pp, pf)
    name = None
    try:
        for name, fn in PREP_STEPS:
            st = steps.get(name) or {}
            # check is about this machine (secrets, network, git push): a new VM checks again
            if st.get('status') == 'done' and (name != 'check' or st.get('host') == me):
                continue
            pf['step'], t0 = name, now()
            writej(pp, pf)
            steps[name] = dict(fn(rs), status='done', started=t0, at=now(), host=me)
            writej(pp, pf)
            if name in ('pick', 'find', 'bank', 'hiring'):
                # the step's files and this record on GitHub first, then the Batches tab
                log_event(rs, f"{name} done; commit: {sync_point(rs, f'{name} done', background=False)}")
        name, t0 = 'commit', now()
        pf['step'] = name
        steps['commit'] = {'result': commit(rs, 'prepare done'), 'status': 'done', 'started': t0, 'at': now()}
        pf.update(status='done', step=None, ended=now())
        writej(pp, pf)
        print(f'round prepare done: {json.dumps({k: v for k, v in steps.items()}, default=str)[:600]}')
        return 0
    except Exception as e:  # noqa: BLE001 - recorded for next to print, then exit 1
        pf.update(status='failed', ended=now(), error=f'{name}: {e}'[:3000])
        writej(pp, pf)
        print(f'round prepare FAILED at {name}: {e}')
        return 1


# ------------------------------------------------------------------ other commands

def cmd_status(a) -> int:
    rs = load_round()
    pv, views = survey(rs)
    pending = [(v['b'], k, ps) for v in views if v['action'] == 'jobs' for k, ps in v['pending'].items()]
    preview = group_jobs(pending, rs['batches'], int(rs.get('max_jobs') or 6))
    if a.json:
        print(json.dumps({
            'round': {k: rs.get(k) for k in ('label', 'batches', 'linkedin_batch', 'plan_date', 'today', 'created',
                                             'updated', 'report', 'approval', 'dispatch', 'writeback')},
            'prepare': {'action': pv['action'], 'error': pv.get('error'), 'file': pv.get('file')},
            'batches': {v['b']: {'action': v['action'], 'stage': v.get('stage'), 'error': v.get('error'),
                                 'pending': v['pending'], 'run': rs['runs'][v['b']],
                                 'contact': (v.get('state') or {}).get('contact')} for v in views},
            'pending_jobs': preview, 'gave_up': rs['gave_up'], 'waves': len(rs['waves'])}, indent=1))
        return 0
    show(rs, pv, views)
    if pv['action'] == 'failed':
        print(f"round prepare FAILED: {tail(pv.get('error') or '', 15)}")
    for j in preview:
        print(f"pending: {j['kind']} for {rs['label']}-{j['b']}, {len(j['prompts'])} prompt(s)")
    for p in rs['gave_up']:
        print(f'gave up: {p}')
    rep = rs.get('report') or {}
    ap = rs.get('approval') or {}
    print(f"report: {rep.get('status')}{' ' + rep['path'] if rep.get('path') else ''}; "
          f"approval: {'yes, batches ' + ','.join(ap.get('batches') or []) if ap else 'not yet'}; "
          f"waves: {len(rs['waves'])}")
    for b, d in sorted((rs.get('dispatch') or {}).items()):
        print(f"dispatch {rs['label']}-{b}: {d.get('status')}"
              + (f", pushed {d.get('pushed')}, held {d.get('held')}" if d.get('status') == 'done' else '')
              + (f" ({d.get('error')[:200]})" if d.get('error') else ''))
    wb = rs.get('writeback') or {}
    if wb:
        print(f"writeback: {wb.get('status')} for {wb.get('day')}")
    return 0


def cmd_retry(a) -> int:
    with round_lock(600):
        rs = load_round()
        tgt = a.target
        if tgt == 'prepare':
            pv = prepare_view(rs, host_id())
            if pv['action'] == 'running':
                print('the round prepare is running; nothing to retry')
                return 1
            pf = readj(rs['prepare_path'], {}) or {}
            if pf.get('status') == 'failed':
                pf.update(status='retry', error=None, retried=now())
                writej(rs['prepare_path'], pf)
            rs['prepare_run'] = {}
        elif tgt in rs['batches']:
            B = f"{rs['label']}-{tgt}"
            rs['runs'][tgt].update(failed=False, error=None, attempts={})
            rs['prompt_attempts'] = {p: n for p, n in rs['prompt_attempts'].items() if f'-{B}-' not in p}
            rs['prompt_issued'] = {p: t for p, t in (rs.get('prompt_issued') or {}).items() if f'-{B}-' not in p}
            rs['gave_up'] = [p for p in rs['gave_up'] if f'-{B}-' not in p]
        else:
            print(f"retry what? one of: prepare, {', '.join(rs['batches'])}")
            return 2
        rep = rs.setdefault('report', {'status': 'pending', 'path': None})
        if rep.get('status') in ('drafted', 'written') and not rs.get('approval'):
            rep['status'] = 'pending'          # the round changed: the report is drafted again at the end
        save_round(rs)
        log_event(rs, f'retry {tgt}: failure and attempt counters cleared')
        print(f'cleared {tgt}; commit: {sync_point(rs, f"retry {tgt}")}')
        print(f'NEXT: run python3 {X}/round.py next')
        return 0


def cmd_report(a) -> int:
    if not a.written:
        print('usage: round.py report --written   (after you filled in the draft)')
        return 2
    with round_lock(600):
        rs = load_round()
        rep = rs.get('report') or {}
        if rep.get('status') not in ('drafted', 'written') or not rep.get('path'):
            print('no report draft yet: run round.py next until it says NEXT: write the round report')
            return 1
        if not exists(rep['path']) or os.path.getsize(full(rep['path'])) == 0:
            print(f"the report {rep['path']} is missing or empty")
            return 1
        rep.update(status='written', written=now())
        save_round(rs)
        log_event(rs, f"report written: {rep['path']}")
        print(f'commit: {sync_point(rs, "round report")}')
        print(f"report: {rep['path']}")
        print("NEXT: wait for Luka's approval")
        return 0


def _saver(rs: dict):
    def save(obj=None):
        save_round(rs if obj is None else obj)
    return save


def _dispatch_argv(a) -> list[str]:
    """Rebuilds `dispatch`'s own argv from the parsed namespace, for
    reexec_self: a stale VM must re-run the exact command it was given,
    never `sys.argv` (wrong under the test harness, which calls `main()`
    as a function, not a process)."""
    argv = ['dispatch', '--batches', a.batches or '']
    if (a.approval or '').strip():
        argv += ['--approval', a.approval]
    if a.apply:
        argv.append('--apply')
    if getattr(a, 'rerun', False):
        argv.append('--rerun')
    return argv


def reexec_self(argv: list[str]) -> None:
    """Replaces this process with a fresh one running the same command, so
    a round_dispatch.py that `git_pull` just updated loads from disk fresh,
    never the module this process already had in memory before the pull
    (F1.8b: a stale VM must see a just-merged archive refusal). Never
    returns in production; a test patches it instead of actually exec'ing."""
    os.execv(sys.executable, [sys.executable, os.path.abspath(__file__)] + argv)


def cmd_dispatch(a) -> int:
    if not os.environ.get('ROUND_DISPATCH_REEXECED'):
        pulled = git_pull()
        print(f'pull before dispatch: {pulled}')
        if pulled.startswith('pull failed'):
            # A stale VM must never dispatch on old code (F1.8b): refuse
            # rather than re-exec against a checkout that may be missing a
            # just-merged archive refusal or gate fix.
            print('REFUSED: dispatch needs a clean pull first; fix the pull and run dispatch again')
            return 1
        os.environ['ROUND_DISPATCH_REEXECED'] = '1'
        reexec_self(_dispatch_argv(a))
        return 1   # unreachable in prod; reexec_self never returns there
    with round_lock(600):
        rs = load_round()
        if a.apply and not (a.approval or '').strip():
            print("--apply needs --approval with Luka's words")
            return 1
        if a.apply and (rs.get('report') or {}).get('status') != 'written':
            print('the round report is not written yet: nothing is dispatched before Luka has read it')
            return 1
        # Always the batches Luka named: a default of 'every batch in review'
        # would send one he held ('approved, but hold b3').
        L = rs['label']
        batches = [x[len(L) + 1:] if x.startswith(L + '-') else x
                   for x in (y.strip() for y in (a.batches or '').split(',')) if x]
        if not batches:
            print(f"REFUSED: name the batches Luka approved: --batches b1,b2 (the same list as the approval line)")
            return 1
        unknown = [b for b in batches if b not in rs['batches']]
        if unknown:
            print(f"REFUSED: no such batch in round {L}: {', '.join(unknown)}")
            return 1
        code = _lib('round_dispatch').dispatch(rs, _saver(rs), batches, a.apply, a.approval, ROOT,
                                               rerun=getattr(a, 'rerun', False))
        save_round(rs)
        print(f'commit: {commit(rs, "dispatch" if a.apply else "dispatch dry run")}')
        return code


def cmd_writeback(a) -> int:
    with round_lock(600):
        rs = load_round()
        code = _lib('round_dispatch').writeback(rs, _saver(rs), a.apply, ROOT)
        save_round(rs)
        print(f'commit: {sync_point(rs, "writeback" if a.apply else "writeback dry run")}')
        return code


def cmd_commit(a) -> int:
    with round_lock(600):
        rs = load_round()
        print(commit(rs, a.message))
        return 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    sub = ap.add_subparsers(dest='cmd', required=True)
    i = sub.add_parser('init')
    i.add_argument('--label', required=True)
    i.add_argument('--batches', required=True, help='comma list, e.g. b1,b2,b3,b4')
    i.add_argument('--today', required=True)
    i.add_argument('--plan-today')
    i.add_argument('--plan-date', default='2026-10-06')
    i.add_argument('--linkedin-batch', help='the batch that also runs LinkedIn (default: the first), or none')
    i.add_argument('--max-rounds', type=int, default=6)
    i.add_argument('--budget', type=float, default=2.00)
    i.add_argument('--max-jobs', type=int, default=6)
    i.add_argument('--accounts', type=int, help='accounts per batch for pick.py (default: its own 25)')
    i.add_argument('--sheet-snapshot')
    i.add_argument('--no-push', action='store_true')
    i.add_argument('--force', action='store_true', help='skip the label guard (a resume never needs it)')
    i.add_argument('--takeover', action='store_true',
                   help='resume although another VM was active recently (only once Cursor shows it terminated)')
    n = sub.add_parser('next')
    n.add_argument('--max-seconds', type=float, default=540)
    n.add_argument('--settle', type=float, default=SETTLE_S,
                   help=f'longest a wave with jobs waits for a holding stage (default {SETTLE_S:g} s)')
    n.add_argument('--hold-all', action='store_true',
                   help='off switch: every running stage holds the wave, as before 2026-10-16 (use with --settle 120)')
    st = sub.add_parser('status')
    st.add_argument('--json', action='store_true')
    r = sub.add_parser('retry')
    r.add_argument('target', help='bN or prepare')
    rp = sub.add_parser('report')
    rp.add_argument('--written', action='store_true')
    d = sub.add_parser('dispatch')
    d.add_argument('--approval')
    d.add_argument('--batches', help="required: exactly the batches Luka approved, e.g. b1,b2,b4")
    d.add_argument('--apply', action='store_true')
    d.add_argument('--rerun', action='store_true',
                   help='re-run an already-dispatched batch (a straggler Luka fixed, F23.3)')
    wb = sub.add_parser('writeback')
    wb.add_argument('--apply', action='store_true')
    cm = sub.add_parser('commit')
    cm.add_argument('--message', required=True)
    pp = sub.add_parser('_prepare')
    pp.add_argument('--state', required=True)
    a = ap.parse_args(argv)
    try:
        return {'init': cmd_init, 'next': cmd_next, 'status': cmd_status, 'retry': cmd_retry, 'report': cmd_report,
                'dispatch': cmd_dispatch, 'writeback': cmd_writeback, 'commit': cmd_commit,
                '_prepare': cmd_prepare_bg}[a.cmd](a)
    except LockBusy:
        print('another round.py command kept running for 10 minutes; run this one again when it is done')
        return 3


if __name__ == '__main__':
    signal.signal(signal.SIGPIPE, signal.SIG_DFL)
    sys.exit(main())
