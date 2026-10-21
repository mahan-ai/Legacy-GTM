"""Step 1 of a batch round: pick fresh accounts for N batches, pre-check them,
and pin one cohort file per batch.

    python3 context/process/workflows/batch/pick.py --label loop-oct10 \
        --batches b21,b22,b23,b24 [--plan-date 2026-10-06] [--apply]

- Ranks the whole universe with the planner's own `accounts.pick_accounts`
  (its gates, ranking and size bands, uncapped), then drops every account
  already in any cohort file, frozen final plan or finder accounts CSV
  (never re-pick, never re-search) BEFORE taking candidates (`fresh_bands`;
  bug hunt 2026-10-21: ranking a top 400 first let used accounts fill the
  window, so a pick found 0 fresh while the pool held thousands).
- Takes 12 accounts at 51-250 + 13 at 11-50 per batch (Luka, 2026-10-08), plus
  spares, and runs the identity + ICP pre-check on them (about $0.0002 an
  account). Out verdicts and unverified identities are dropped; a short band
  fills from the other band, so each batch still gets 25 (the other band's
  spares are pre-checked for the slots the short band cannot fill).
- Size (Luka, 2026-10-21, account-mapping.md Rule 10): an icp_status In ICP
  account is in size at any vendor employee_range below 251-1K; an account
  with a blank icp_status needs 11-50 or 51-250. The band is
  `accounts.size_band`: 51-250 big, everything else (11-50, 1-10, blank)
  the 11-50 side. A pick's `employee_range` below is that band.
- `--apply` writes the pre-check's names and ICP verdicts to Attio (blank
  icp_status only) and pins the cohorts. Without it nothing is written.

Writes tools/planner/runs/<plan-date>-<label>-<bN>-cohort.txt and
tools/planner/runs/<plan-date>-<label>-find.txt ("<bN> <domain>" per line,
the input of find.sh). The pre-check reads its candidates from
tools/planner/runs/<plan-date>-<label>-candidates.json; with --apply that file
also names the batches ("batches": ["<label>-b21", ...]) and when the pick
started ("started", UTC ISO). The planner sheet's Batches tab (batch_log.py)
is synced right after it is written (the batches show as Picking accounts)
and again once the cohorts are pinned (Finding people).

Coexistence rule 2 (both batch systems pick from one pool): right after the
cohorts, the finder job list, the candidates file and the pool json are
written, --apply commits exactly those files plus the pre-check's run files
and pushes them to main, before the sync and before find.sh, so no other
batch on either system picks these accounts. It is the same commit round.py
makes for a Cursor pick (batch-cursor/batch.py commit_and_push), and never
`git add -A`. Only from a checkout on main; elsewhere (a Cursor VM's cursor/...
branch, where round.py commits right after) nothing is committed.
--no-push commits without pushing. A failed commit or push prints one loud
line and never fails the pick: push those files yourself before find.sh.

The pool json (what batch_log's Daily tab reads for "accounts never
picked"): every --apply pick writes
tools/planner/runs/<today>-<label>-pool.json, counted after its own cohorts
are written. --pool-only counts it without picking:

    python3 context/process/workflows/batch/pick.py --label pool-oct15 --pool-only [--apply]

- in_icp: the size-eligible universe (niche Property Management;
  `accounts.size_band`: In ICP below 251-1K, or 11-50/51-250 when
  unverified) minus icp_status Out - .../Unreachable/Borderline.
- never_picked: every account pick_accounts would return, uncapped (the
  same list the pick takes its candidates from), minus used_ids(). Dry prints the
  numbers; --apply writes the json (no Attio write, no sheet sync).
"""
from __future__ import annotations

import argparse
import csv
import glob
import importlib.util
import json
import os
import re
import subprocess
import sys
from datetime import date, datetime, timezone

from tools.ingest.attio import Attio
from tools.ingest.ledger import Ledger
from tools.planner import accounts as accounts_mod, fill, reasons, sheet as sheet_mod
from tools.planner.accounts import size_band

BIG, SMALL = 12, 13          # 51-250 / 11-50 accounts per batch
SPARE = 1.25                 # pre-check this many candidates per needed slot
BANDS = ('51-250', '11-50')
UUID = re.compile(r'[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}')
POOL_DEF = ('never_picked = accounts pick_accounts would return (its own gate), uncapped, not in any earlier '
            'cohort/final plan/finder accounts CSV (used_ids); a pick writes it after its own cohorts')
HERE = os.path.dirname(os.path.abspath(__file__))
CURSOR_BATCH_PY = os.path.join(HERE, '..', 'batch-cursor', 'batch.py')
COMMIT_BODY = 'Run files only, written by context/process/workflows/batch/pick.py (coexistence rule 2).'
_GIT = None


def log_sync() -> None:
    """Refresh the planner sheet's Batches tab (batch_log.py) after this step
    changed a batch. Throttled to one sync per 120 s (a skipped call leaves one
    trailing sync behind, so the last change still shows). Fault tolerant: a
    failed sync prints one line and never changes this step's exit code (the
    log must never stop a batch)."""
    here = os.path.dirname(os.path.abspath(__file__))
    root = os.path.abspath(os.path.join(here, '..', '..', '..', '..'))
    env = dict(os.environ, PYTHONPATH=os.pathsep.join(x for x in (root, os.environ.get('PYTHONPATH')) if x))
    if not os.path.exists(os.path.join(here, 'batch_log.py')):
        print('batch_log: batch_log.py not found, Batches tab not synced')
        return
    sys.stdout.flush()           # this step's own lines first, then the sync's
    try:
        subprocess.run([sys.executable, os.path.join(here, 'batch_log.py'), 'sync', '--apply', '--quiet',
                        '--min-interval-s', '120'],
                       cwd=root, env=env, timeout=900)
    except Exception as e:  # noqa: BLE001
        print(f'batch_log: sync not run ({type(e).__name__}: {e})')


def git_mod():
    """Cursor's batch.py, loaded by path (a script, not a package): its
    commit_and_push is the one round.py commits a Cursor pick with."""
    global _GIT
    if _GIT is None:
        spec = importlib.util.spec_from_file_location('batch_cursor_batch', os.path.abspath(CURSOR_BATCH_PY))
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        _GIT = mod
    return _GIT


def pick_files(label: str, plan_date: str, batches: list[str], pool_path: str) -> list[str]:
    """The pick's files, the set round.py pick_files() pushes for a Cursor
    pick: the cohorts, the finder job list, the candidates file, the pool json
    and the pre-check's run files (this label's only)."""
    paths = [f'tools/planner/runs/{plan_date}-{label}-{b}-cohort.txt' for b in batches] + [
        f'tools/planner/runs/{plan_date}-{label}-find.txt', f'tools/planner/runs/{plan_date}-{label}-candidates.json',
        pool_path]
    for pat in (f'tools/finder/runs/*-{label}-precheck*', f'tools/ingest/runs/*-{label}-precheck*'):
        paths += glob.glob(pat)
    return sorted({p for p in paths if os.path.isfile(p)})


def commit_pick(label: str, paths: list[str], push: bool = True) -> str:
    """Coexistence rule 2: commit exactly `paths` and push them to main
    (batch.commit_and_push: one git lock, upstream merged in when it moved,
    never a stash, never `git add -A`; unchanged files commit nothing). Only
    from main: on any other branch nothing is committed (a Cursor VM's
    cursor/... branch, where round.py commits next; a side branch must never
    push to main). Fault tolerant: anything but a clean push prints one loud
    line and returns; it never fails the pick."""
    try:
        g = git_mod()
        branch = g.git('rev-parse', '--abbrev-ref', 'HEAD').stdout.strip()
        if branch != 'main':
            out = f'on branch {branch or "?"}, not main: nothing committed (round.py commits a Cursor pick itself)'
        else:
            rel = [os.path.relpath(os.path.realpath(p), os.path.realpath(g.ROOT)) for p in paths]
            out = g.commit_and_push(rel, f'{label}: accounts picked', COMMIT_BODY, push=push, target='main')
    except Exception as e:  # noqa: BLE001 - git must never fail the pick
        out = f'commit failed: {type(e).__name__}: {e}'[:300]
    if out == 'committed and pushed to main' or (not push and out == 'committed (no push)'):
        print(f'git: pick files {out} ({len(paths)} files)')
    elif out == 'nothing new to commit':
        print('git: pick files unchanged, nothing to commit')
    else:
        print(f'!!! PICK FILES NOT ON GITHUB ({out}). Commit and push them to main before find.sh, '
              f'or another batch can pick these accounts: {" ".join(paths)}')
    return out


def used_ids() -> set[str]:
    used: set[str] = set()
    for p in (glob.glob('tools/planner/runs/*cohort*') + glob.glob('tools/planner/runs/*-final-plan.json')
              + glob.glob('tools/finder/runs/*-accounts.csv')):
        try:
            used.update(UUID.findall(open(p).read()))
        except OSError:
            pass
    return used


def rank(attio, universe, n: int, plan_date: str, rows, persona_fn) -> list:
    """pick_accounts' survivors in rank order (its own gate and ranking).
    `n` caps the bands at n/2 each; n = the universe size keeps every
    survivor. A fresh ledger per call: a stage takes each account once."""
    stage = Ledger('planner', reasons.REASONS, reasons.FLAGS).stage('accounts')
    picked, _ = accounts_mod.pick_accounts(attio, n, today=date.fromisoformat(plan_date), stage=stage,
                                           universe=universe, rows=rows, persona_fn=persona_fn,
                                           share_51_250=50, linkedin=False)
    return picked


def fresh_bands(ranked_all: list, used: set[str]) -> dict[str, list[dict]]:
    """The never-used survivors per band, in rank order. `used` goes first:
    the candidates come from the uncapped ranking minus used ids, never
    from a capped top-N that used accounts can fill (bug hunt 2026-10-21)."""
    bands: dict[str, list[dict]] = {b: [] for b in BANDS}
    for p in ranked_all:
        if p.record_id not in used and p.employee_range in bands:
            bands[p.employee_range].append({'record_id': p.record_id, 'name': p.name, 'domain': p.domain,
                                            'employee_range': p.employee_range})
    return bands


def is_in_icp(company: dict) -> bool:
    """The pool's In-ICP count: size-eligible (`accounts.size_band`, the
    pick's own size rule) minus the icp_status values the pick's gate
    excludes (accounts._gate)."""
    icp = Attio.value(company, 'icp_status') or ''
    return bool(size_band(company)) and not (
        icp.startswith('Out') or icp in ('Unreachable', 'Borderline'))


def pool(label: str, plan_date: str, companies: list[dict], ranked_all: list, out=()) -> dict:
    """The pool json (Contract 1). `ranked_all` is rank(n=universe size);
    `out` is optional ids to leave out of both counts. A pick passes none:
    only some pre-check rejects get binned in Attio (bank.identity_values marks
    unverified names and out_ verdicts on a blank icp_status, not missing
    identity rows or accounts already 'In ICP'), so the rest come straight back
    on the next pick and belong in the pool (review 2026-10-15). used_ids() is
    read now, so a pick's own new cohorts already count as used."""
    out = set(out)
    used = used_ids() | out
    never = [p for p in ranked_all if p.record_id not in used]
    return {'at': datetime.now(timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ'), 'label': label, 'plan_date': plan_date,
            'in_icp': sum(1 for c in companies if is_in_icp(c) and Attio.record_id(c) not in out),
            'never_picked': len(never),
            'never_picked_by_band': {b: sum(1 for p in never if p.employee_range == b) for b in BANDS},
            'definition': POOL_DEF}


def write_pool(doc: dict) -> str:
    path = f"tools/planner/runs/{date.today().isoformat()}-{doc['label']}-pool.json"
    json.dump(doc, open(path, 'w'), indent=1)
    return path


def pool_line(doc: dict) -> str:
    by = doc['never_picked_by_band']
    return (f"In-ICP {doc['in_icp']}, never picked {doc['never_picked']} "
            f"(51-250 {by['51-250']}, 11-50 {by['11-50']})")


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument('--label', required=True)
    ap.add_argument('--batches', help='comma list, e.g. b21,b22,b23,b24 (required unless --pool-only)')
    ap.add_argument('--plan-date', default='2026-10-06')
    ap.add_argument('--pool-only', action='store_true',
                    help='count the fresh pool, pick nothing; --apply writes the pool json only')
    ap.add_argument('--apply', action='store_true')
    ap.add_argument('--no-push', action='store_true',
                    help="--apply commits the pick's files but does not push them (a caller that pushes itself)")
    a = ap.parse_args()
    if not a.pool_only and not a.batches:
        ap.error('--batches is required (or --pool-only)')

    attio = Attio(dry_run=True)
    rows = sheet_mod.read_campaigns(sheet_mod.GsheetsCLI(dry_run=True))
    persona_fn, _ = fill.load_persona_fn()
    universe = accounts_mod.load_universe(attio)     # one read, shared by both rankings
    ranked_all = rank(attio, universe, len(universe[0]), a.plan_date, rows, persona_fn)
    if a.pool_only:
        doc = pool(a.label, a.plan_date, universe[0], ranked_all)
        print(f"pool: {pool_line(doc)} -> {write_pool(doc) if a.apply else '(dry run)'}")
        return 0

    batches = a.batches.split(',')
    n = len(batches)
    bands = fresh_bands(ranked_all, used_ids())
    want = {'51-250': int(BIG * n * SPARE) + 2, '11-50': int(SMALL * n * SPARE) + 2}
    for b, other in (('51-250', '11-50'), ('11-50', '51-250')):   # a short band's slots
        want[other] += max(0, want[b] - len(bands[b]))            # go to the other band
    cand = bands['51-250'][:want['51-250']] + bands['11-50'][:want['11-50']]
    print(f"fresh ranked: 51-250 {len(bands['51-250'])}, 11-50 {len(bands['11-50'])}; pre-checking {len(cand)}")
    print(f"fresh pool before this pick (uncapped): {pool_line(pool(a.label, a.plan_date, universe[0], ranked_all))}")
    cfile = f'tools/planner/runs/{a.plan_date}-{a.label}-candidates.json'
    cdoc = {'refill_accounts': cand}
    if a.apply:      # the start marker: these batches show as Picking accounts until their cohorts exist
        cdoc.update(batches=[f'{a.label}-{b}' for b in batches],
                   started=datetime.now(timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ'))
    with open(cfile, 'w') as f:      # closed before the sync and the pre-check read it
        json.dump(cdoc, f, indent=1)
    if a.apply:
        log_sync()

    pre = f'{a.label}-precheck'
    subprocess.run([sys.executable, '-m', 'tools.finder', 'identity', '--accounts-file', cfile, '--label', pre], check=True)
    ident = sorted(glob.glob(f'tools/finder/runs/*-{pre}-identity.csv'))[-1]
    if a.apply:
        subprocess.run([sys.executable, '-m', 'tools.ingest.run', 'identity', ident, '--label', pre, '--apply'], check=True)
    verdict = {r['record_id']: r for r in csv.DictReader(open(ident))}

    def ok(x):
        r = verdict.get(x['record_id'])
        st = (r or {}).get('attio_icp_status') or ''
        return bool(r) and not r['icp_verdict'].startswith('out_') and r['name_action'] != 'unverified' \
            and not st.startswith(('Out', 'Unreachable'))
    big = [x for x in cand if x['employee_range'] == '51-250' and ok(x)]
    small = [x for x in cand if x['employee_range'] == '11-50' and ok(x)]
    print(f'passing pre-check: 51-250 {len(big)}, 11-50 {len(small)}')

    find_lines = []
    for b in batches:
        take_b, big = big[:BIG], big[BIG:]
        take_s, small = small[:SMALL], small[SMALL:]
        short = BIG + SMALL - len(take_b) - len(take_s)
        if short:                                 # a short band fills from the other
            extra = (big or small)[:short]
            big, small = (big[short:], small) if big else (big, small[short:])
            take_b += [x for x in extra if x['employee_range'] == '51-250']
            take_s += [x for x in extra if x['employee_range'] == '11-50']
        cohort = take_b + take_s
        path = f'tools/planner/runs/{a.plan_date}-{a.label}-{b}-cohort.txt'
        if a.apply:
            open(path, 'w').write(''.join(f"{x['record_id']}\t{x['domain']}\t{x['domain']}\n" for x in cohort))
        find_lines += [f"{a.label}-{b} {x['domain']}" for x in cohort]
        print(f'{b}: {len(cohort)} accounts ({len(take_b)} at 51-250) -> {path if a.apply else "(dry run)"}')
    if a.apply:
        out = f'tools/planner/runs/{a.plan_date}-{a.label}-find.txt'
        open(out, 'w').write('\n'.join(find_lines) + '\n')
        print('finder job list:', out)
        # after the cohorts exist (used_ids reads them), before the sync that reads it
        doc = pool(a.label, a.plan_date, universe[0], ranked_all)
        pool_path = write_pool(doc)
        print(f'pool after this pick: {pool_line(doc)} -> {pool_path}')
        # coexistence rule 2: on GitHub before the sync and before find.sh
        commit_pick(a.label, pick_files(a.label, a.plan_date, batches, pool_path), push=not a.no_push)
        log_sync()
    return 0


if __name__ == '__main__':
    sys.exit(main())
