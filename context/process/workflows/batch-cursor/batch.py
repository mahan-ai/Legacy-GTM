#!/usr/bin/env python3
"""EXPERIMENTAL (2026-10-13): one 25-account batch as fixed steps, for a Cursor
cloud agent running a Grok model. The production path is unchanged:
context/process/workflows/batch/ + batch-to-review-v5.js (Claude Code).

Why a script: Cursor has no equivalent of Claude Code's Workflow tool, and on
10-12 the agents that babysat long commands (the email-lookup rounds) returned
mid-run and killed them in 5 of 7 batches. Here every fixed step is plain code
and the agent only does what needs judgment: listing research, openers, hook
research, hook writing, the judge, and the report. Each stage is idempotent,
writes its state, and checkpoint-commits this batch's run files, so a lost VM
loses nothing that was pushed.

    batch.py init  --label exp-oct13 --batch b1 --today 2026-10-13 [--plan-today D] ...
    batch.py go    <stage>          # start a stage in the background, return at once
    batch.py wait  [--max-seconds 540]   # exit 0 done, 3 still running, 1 failed
    batch.py run   <stage>          # same stage in the foreground
    batch.py status                 # where the batch is and the next task
    batch.py commit                 # checkpoint commit + push of this batch's files
    batch.py check [--sheet-snapshot PATH]   # secrets, python, sheet source, git push
    batch.py snapshot-sheet --out PATH --month 'Oct 2026'   # on a machine with gsheets

Stages, in order (status prints which comes next):
    prepare      sweep, pick (this one batch), find, bank, plan, listings prepare
                 -> task: listings
    contact      listings ingest, contact rounds, frozen final plan, last round,
                 coverage; listings prepare for uncovered accounts if any
                 -> task: listings (round 2) or openers + identify
    contact2     only after a round-2 listings task: ingest, re-freeze, last round
                 -> task: openers + identify
    hooks-write  ingest identify, prepare write  -> task: write (or straight to judge)
    hooks-judge  ingest write, prepare judge     -> task: judge
    finish       ingest judge, stamp openers + hooks, render to Attio review,
                 batch-index row, summary  -> task: report
"""
from __future__ import annotations

import argparse
import glob
import json
import math
import os
import re
import shutil
import signal
import subprocess
import sys
import time
from datetime import datetime, timezone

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
    st['status'] = status
    st[{'running': 'started', 'done': 'ended', 'failed': 'ended'}.get(status, 'at')] = now()
    st.update(extra)
    s['current'] = stage
    save(s)


# ------------------------------------------------------------------ shell

def env() -> dict:
    """os.environ (Cursor secrets land here), plus .env when present, plus the
    sheet snapshot stub when no real gsheets helper is configured."""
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
    e['PYTHONPATH'] = ROOT + (os.pathsep + e['PYTHONPATH'] if e.get('PYTHONPATH') else '')
    e['PYTHONUNBUFFERED'] = '1'
    return e


def sh_code(s: dict, cmd: list[str]) -> tuple[int, str]:
    """One command from the repo root; output appended to the batch log."""
    env_ = env()
    snap = s.get('sheet_snapshot')
    if snap and not env_.get('GSHEETS_BIN'):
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


def contact_report(s: dict, k: str) -> dict:
    p = newest(f"tools/finder/runs/*-{s['B']}-c{k}-contact*.json")
    return readj(p, {}) if p else {}


# ------------------------------------------------------------------ steps

def plan(s: dict, label: str, facts: list[str]) -> str:
    cmd = py('-m', 'tools.planner', 'plan', '--cohort', s['cohort'], '--date', s['plan_date'],
             '--today', s['plan_today'], '--label', label)
    for f in facts:
        cmd += ['--facts', f]
    return sh(s, cmd)


def freeze(s: dict, label: str, facts: list[str]) -> dict:
    """Plan, then copy the shared plan files to this batch's frozen copies. One
    batch per checkout, so no lock: nobody else writes the shared files here."""
    plan(s, label, facts)
    D, f = s['plan_date'], s['final']
    for src, dst in ((f'{RUNS}/{D}-plan.json', f['plan']), (f'{RUNS}/{D}-routing.json', f['routing']),
                     (f'{RUNS}/{D}-research.json', f['research'])):
        shutil.copyfile(os.path.join(ROOT, src), os.path.join(ROOT, dst))
    fp = readj(f['plan'], {})
    if fp.get('cohort_path') != s['cohort']:
        raise StageError(f"frozen plan's cohort_path is {fp.get('cohort_path')}, not {s['cohort']}")
    picks = fp.get('picks') or []
    return {'final_picks': len(picks), 'with_email': sum(1 for p in picks if p.get('email'))}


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


def listings_prepare(s: dict, accounts_path: str, label: str) -> dict:
    out = sh_prepare(s, py('-m', 'tools.research', 'listings', 'prepare', '--accounts', accounts_path,
                           '--label', label))
    paths = prompt_paths(out)
    return {'run_id': run_id(out, paths), 'prompts': paths}


def listings_ingest(s: dict, rid: str) -> str:
    files = sorted(glob.glob(os.path.join(ROOT, f'tools/research/runs/{rid}/responses/listings-*.json')))
    if not files:
        raise StageError(f'listings run {rid}: no response files yet (the listings task is not done)')
    out = sh(s, py('-m', 'tools.research', 'listings', 'ingest', *files, '--run', rid))
    fp = facts_path(out)
    if not fp:
        raise StageError('listings ingest printed no facts path')
    return fp


def prep_writes(s: dict) -> None:
    D, B, T, f = s['plan_date'], s['B'], s['today'], s['final']
    facts = s['facts']
    if len(facts) > 1:
        merged = readj(facts[0], {})
        merged = dict(merged, facts=[r for p in facts for r in (readj(p, {}) or {}).get('facts') or []])
        allf = f'tools/research/runs/{T}-{B}-listings-all-facts.json'
        writej(allf, merged)
    else:
        allf = facts[0] if facts else None
    w = s.setdefault('writes', {})
    if allf:
        out = sh_prepare(s, py('-m', 'tools.research', 'openers', 'prepare', '--facts', allf, '--people',
                               f['plan'], '--label', f'{B}-openers'))
        paths = prompt_paths(out)
        w['openers'] = {'run_id': run_id(out, paths), 'prompts': paths}
    else:
        w['openers'] = {'run_id': None, 'prompts': []}
    sh(s, py('-m', 'tools.planner', 'hookable', f['research'], '--out', f['emailable']))
    if readj(f['emailable'], []):
        out = sh_prepare(s, py('-m', 'tools.research', 'prepare', 'identify', '--from', f['emailable'],
                               '--label', f'{B}-hooks', '--max-searches', '600', '--batch-size', '5'))
        paths = prompt_paths(out)
        w['hooks'] = {'run_id': run_id(out, paths), 'identify': paths}
    else:
        w['hooks'] = {'run_id': None, 'identify': []}
    s['tasks'] = [t for t in (
        {'kind': 'openers', 'prompts': w['openers']['prompts']} if w['openers']['prompts'] else None,
        {'kind': 'identify', 'prompts': w['hooks']['identify']} if w['hooks']['identify'] else None,
    ) if t]
    s['next'] = 'hooks-write' if w['hooks']['identify'] else 'finish'
    save(s)


# ------------------------------------------------------------------ stages

def stage_prepare(s: dict) -> None:
    D, L, b, B = s['plan_date'], s['label'], s['batch'], s['B']
    if not s['skip_sweep']:
        sh(s, py('-m', 'tools.ingest.sweep_completed', '--apply'))
    if not os.path.exists(os.path.join(ROOT, s['cohort'])):
        # Other batches pick from the same pool: see every account list already on
        # GitHub first, and publish this one the moment it exists (10-13: four
        # agents launched together; a list pushed only at the end of prepare,
        # 20-40 min later, would let the next batch pick the same accounts).
        subprocess.run(['git', 'pull', '--rebase', '--autostash', '-q', 'origin', 'main'], cwd=ROOT,
                       capture_output=True, text=True)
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
    plan(s, f'{B}-p2', [])
    p2 = readj(f'{RUNS}/{D}-plan.json', {})
    s['p2_picks'] = len(p2.get('picks') or [])
    lp = listings_prepare(s, f'{RUNS}/{D}-{B}-p2-facts-needed.json', f'{B}-listings')
    s['listings'] = [lp]
    s['tasks'] = [{'kind': 'listings', 'prompts': lp['prompts']}] if lp['prompts'] else []
    s['next'] = 'contact'


def stage_contact(s: dict) -> None:
    D, B = s['plan_date'], s['B']
    lp = s['listings'][0]
    if lp['run_id'] and lp['prompts'] and not s['facts']:
        s['facts'] = [listings_ingest(s, lp['run_id'])]
        save(s)
    c = s['contact']
    c.setdefault('replanned', 0)
    if not c.get('f1_done'):
        plan(s, f'{B}-f1', s['facts'])
        c['f1_done'] = True
        save(s)
    while not c.get('rounds_closed'):
        done = c['rounds_attempted']
        if done > c.get('replanned', 0):           # a round ran but its re-plan did not (restart)
            plan(s, f'{B}-r{done}', s['facts'])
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
    c.update(freeze(s, f'{B}-final', s['facts']))
    save(s)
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
    if lp2['run_id'] and len(s['facts']) < len(s['listings']):
        s['facts'].append(listings_ingest(s, lp2['run_id']))
        save(s)
    s['contact'].update(freeze(s, f'{B}-final2', s['facts']))
    save(s)
    last_round_and_coverage(s, f'{B}-final2')
    prep_writes(s)


def stage_hooks_write(s: dict) -> None:
    rid = s['writes']['hooks']['run_id']
    files = sorted(glob.glob(os.path.join(ROOT, f'tools/research/runs/{rid}/responses/identify-*.json')))
    if not files:
        raise StageError('no identify responses yet (the identify task is not done)')
    sh(s, py('-m', 'tools.research', 'ingest', 'identify', *files, '--run', rid))
    out = sh_prepare(s, py('-m', 'tools.research', 'prepare', 'write', '--run', rid))
    paths = prompt_paths(out)
    s['writes']['hooks']['write'] = paths
    if paths:
        s['tasks'] = [{'kind': 'write', 'prompts': paths}]
        s['next'] = 'hooks-judge'
    else:
        s['tasks'] = []
        s['next'] = 'finish'
        s['writes']['hooks']['judge'] = []


def stage_hooks_judge(s: dict) -> None:
    rid = s['writes']['hooks']['run_id']
    files = sorted(glob.glob(os.path.join(ROOT, f'tools/research/runs/{rid}/responses/write-*.json')))
    if not files:
        raise StageError('no write responses yet (the write task is not done)')
    sh(s, py('-m', 'tools.research', 'ingest', 'write', *files, '--run', rid))
    out = sh_prepare(s, py('-m', 'tools.research', 'prepare', 'judge', '--run', rid))
    paths = prompt_paths(out)
    s['writes']['hooks']['judge'] = paths
    s['tasks'] = [{'kind': 'judge', 'prompts': paths}] if paths else []
    s['next'] = 'finish'


def stage_finish(s: dict) -> None:
    D, B, f = s['plan_date'], s['B'], s['final']
    w = s.get('writes') or {}
    hk, op = w.get('hooks') or {}, w.get('openers') or {}
    if hk.get('judge'):
        files = sorted(glob.glob(os.path.join(ROOT, f"tools/research/runs/{hk['run_id']}/responses/judge-*.json")))
        if not files:
            raise StageError('no judge responses yet (the judge task is not done)')
        sh(s, py('-m', 'tools.research', 'ingest', 'judge', *files, '--run', hk['run_id']))
    if op.get('run_id') and op.get('prompts'):
        files = sorted(glob.glob(os.path.join(ROOT, f"tools/research/runs/{op['run_id']}/responses/openers-*.json")))
        if not files:
            raise StageError('no opener responses yet (the openers task is not done)')
        sh(s, py('-m', 'tools.research', 'openers', 'ingest', *files, '--run', op['run_id']))
        sh(s, py('-m', 'tools.research', 'openers', 'stamp', '--run', op['run_id'], '--apply'))
    if hk.get('run_id') and hk.get('identify'):
        sh(s, py('-m', 'tools.research', 'stamp', '--run', hk['run_id'], '--apply'))
    out = sh(s, py('-m', 'tools.ingest.review', 'render', f['routing'], '--label', f'{B}-review', '--apply'))
    sh(s, py('-m', 'tools.planner.batch_index', '--batch', B, '--plan-date', D, '--today', s['plan_today'],
             '--append'))
    fp = readj(f['plan'], {})
    s['summary'] = {
        'final_picks': len(fp.get('picks') or []),
        'with_email': sum(1 for p in fp.get('picks') or [] if p.get('email')),
        'contact_spend_usd': s['contact']['spend'], 'contact_rounds': s['contact']['rounds'],
        'review_render_tail': '\n'.join(out.strip().splitlines()[-12:]),
    }
    s['tasks'] = [{'kind': 'report', 'prompts': []}]
    s['next'] = None


RUNNERS = {'prepare': stage_prepare, 'contact': stage_contact, 'contact2': stage_contact2,
           'hooks-write': stage_hooks_write, 'hooks-judge': stage_hooks_judge, 'finish': stage_finish}


# ------------------------------------------------------------------ git checkpoint

def batch_files(s: dict) -> list[str]:
    """Only this batch's run files and the shared index; never `git add -A`."""
    D, L, B = s['plan_date'], s['label'], s['B']
    pats = [f'tools/*/runs/*{B}*', f'tools/*/runs/*{B}*/**', f'{RUNS}/{D}-{L}-*', f'{RUNS}/*{L}-precheck*',
            f'tools/finder/runs/*{L}-precheck*', f'tools/ingest/runs/*{L}-*', 'context/history/batch-index.jsonl']
    if s.get('sheet_snapshot'):
        pats.append(s['sheet_snapshot'])
    out = []
    for p in pats:
        out += [os.path.relpath(x, ROOT) for x in glob.glob(os.path.join(ROOT, p), recursive=True) if os.path.isfile(x)]
    return sorted(set(out))


def checkpoint(s: dict, msg: str) -> str:
    files = batch_files(s)
    if not files:
        return 'nothing to commit'
    g = lambda *a, **k: subprocess.run(['git', *a], cwd=ROOT, text=True, capture_output=True, **k)
    g('add', '--', *files)
    if g('diff', '--cached', '--quiet').returncode == 0:
        return 'nothing new to commit'
    c = g('commit', '-m', f"{s['B']} (cursor experiment): {msg}", '-m',
          'Run files only, written by context/process/workflows/batch-cursor/batch.py.')
    if c.returncode != 0:
        # Full text, one line: Cursor's secret scanner names the file it objects to.
        return 'commit failed: ' + ' '.join((c.stderr + ' ' + c.stdout).split())[:1500]
    if s.get('no_push'):
        return 'committed (no push)'
    branch = g('rev-parse', '--abbrev-ref', 'HEAD').stdout.strip()
    target = 'main' if s.get('push_main') else branch
    for _ in range(3):
        g('pull', '--rebase', '--autostash', '-q', 'origin', target)
        p = g('push', '-q', 'origin', f'HEAD:{target}')
        if p.returncode == 0:
            return f'committed and pushed to {target}'
        time.sleep(3)
    return f'committed, push to {target} failed: {p.stderr.strip()[:200]}'


# ------------------------------------------------------------------ commands

def cmd_init(a) -> int:
    B = f'{a.label}-{a.batch}'
    s = {'label': a.label, 'batch': a.batch, 'B': B, 'plan_date': a.plan_date, 'today': a.today,
         'plan_today': a.plan_today or a.today, 'cohort': f'{RUNS}/{a.plan_date}-{a.label}-{a.batch}-cohort.txt',
         'max_rounds': a.max_rounds, 'budget': a.budget, 'skip_sweep': a.skip_sweep,
         'sheet_snapshot': a.sheet_snapshot, 'no_push': a.no_push, 'push_main': not a.no_push_main,
         'final': {k: f'{RUNS}/{a.plan_date}-{B}-final-{k}.json' for k in ('plan', 'routing', 'research')},
         'stages': {}, 'facts': [], 'listings': [], 'tasks': [], 'next': 'prepare', 'current': None,
         'contact': {'rounds': 0, 'rounds_attempted': 0, 'spend': 0.0, 'found': 0, 'failed': 0, 'by_round': [],
                     'notes': []},
         'created': now()}
    s['final']['emailable'] = f'{RUNS}/{a.plan_date}-{B}-final-research-emailable.json'
    # One label = one batch: the pre-check, the finder job list and the bank are
    # named by the label, so a second batch on it would be refused by the finder
    # (cursor-oct13-b2, 10-13) or silently skip its bank.
    used = (glob.glob(os.path.join(ROOT, 'tools/finder/runs', f'*-{a.label}-precheck*'))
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
    writej(POINTER, {'state': os.path.relpath(state_path(s), ROOT), 'B': B})
    print(f'initialised {B}; next stage: prepare')
    return 0


def run_stage(stage: str) -> int:
    s = load()
    if stage not in RUNNERS:
        print(f'unknown stage {stage}; stages: {", ".join(STAGES)}')
        return 2
    if s.get('next') and stage != s['next'] and (s['stages'].get(stage) or {}).get('status') != 'failed':
        print(f'next stage is {s["next"]}, not {stage}')
        return 2
    mark(s, stage, 'running', pid=os.getpid())
    try:
        s['tasks'] = []
        RUNNERS[stage](s)
        mark(s, stage, 'done')
        print(checkpoint(s, f'{stage} done'))
        status_print(s)
        return 0
    except Exception as e:  # noqa: BLE001 - every failure is recorded, then re-raised as exit 1
        mark(s, stage, 'failed', error=str(e)[:2000])
        print(checkpoint(s, f'{stage} FAILED'))
        print(f'FAILED {stage}: {e}')
        return 1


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
    for t in s.get('tasks') or []:
        print(f"TASK {t['kind']}: {len(t['prompts'])} prompt file(s)")
        for p in t['prompts']:
            print(f'  {os.path.relpath(p, ROOT)}')


def cmd_status(a) -> int:
    status_print(load())
    return 0


def cmd_commit(a) -> int:
    print(checkpoint(load(), a.message))
    return 0


NON_SECRET_DEFAULTS = {'SENDING_PROVIDER': 'smartlead', 'OPENROUTER_MODEL': 'qwen/qwen3.7-flash'}

REQUIRED_ENV = ('ATTIO_API_KEY', 'APIFY_TOKEN', 'OPENROUTER_API_KEY', 'OPENROUTER_MODEL', 'FINDYMAIL_API_KEY',
                'PROSPEO_API_KEY', 'ANYMAILFINDER_API_KEY', 'ICYPEAS_API_KEY', 'ENROW_API_KEY', 'EXA_API_KEY',
                'SENDING_PROVIDER', 'SMARTLEAD_API_KEY')


def cmd_check(a) -> int:
    """Before anything is paid: secret names present (values never printed),
    Python, a sheet source, and that git can push."""
    e, bad = env(), []
    missing = [k for k in REQUIRED_ENV if not e.get(k)]
    print(f'secrets: {"all " + str(len(REQUIRED_ENV)) + " set" if not missing else "MISSING " + ", ".join(missing)}')
    bad += missing
    if e.get('SENDING_PROVIDER') and e['SENDING_PROVIDER'] != 'smartlead':
        print('SENDING_PROVIDER must be smartlead')
        bad.append('SENDING_PROVIDER')
    print(f'python: {sys.version.split()[0]}')
    if sys.version_info < (3, 10):
        bad.append('python>=3.10')
    real = os.path.exists(e.get('GSHEETS_BIN') or os.path.expanduser('~/bin/gsheets'))
    snap = a.sheet_snapshot and os.path.exists(os.path.join(ROOT, a.sheet_snapshot))
    print(f'sheet: {"real gsheets helper" if real else "snapshot " + a.sheet_snapshot if snap else "NONE (pass --sheet-snapshot)"}')
    if not (real or snap):
        bad.append('sheet')
    # find.sh runs 8 accounts at once, 5 LinkedIn pulls each: the Apify account
    # must allow 40 concurrent runs. On 10-13 the Cursor secret held another
    # account's token (limit 5) and 14 of 25 accounts lost their whole search.
    try:
        import urllib.error
        import urllib.request
        req = urllib.request.Request('https://api.apify.com/v2/users/me/limits',
                                     headers={'Authorization': f"Bearer {e.get('APIFY_TOKEN', '')}"})
        lim = (json.load(urllib.request.urlopen(req, timeout=30)).get('data') or {}).get('limits') or {}
        conc = lim.get('maxConcurrentActorRuns')
        print(f'apify: concurrent runs limit {conc if conc is not None else "none"}')
        if conc is not None and conc < 40:
            print('apify: this token allows fewer than 40 concurrent runs; use the account in the box .env')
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
    push = subprocess.run(['git', 'push', '--dry-run', '-q', 'origin', 'HEAD:main'], cwd=ROOT, text=True,
                          capture_output=True)
    print(f'git push to main: {"ok" if push.returncode == 0 else "FAILS: " + push.stderr.strip()[:160]}')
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
