"""Step 1 of a batch round: pick fresh accounts for N batches, pre-check them,
and pin one cohort file per batch.

    python3 context/process/workflows/batch/pick.py --label loop-oct10 \
        --batches b21,b22,b23,b24 [--plan-date 2026-10-06] [--apply]

- Ranks with the planner's own `accounts.pick_accounts(n=400)` (its gates,
  ranking and size bands), then drops every account already in any cohort
  file, frozen final plan or finder accounts CSV (never re-pick, never
  re-search).
- Takes 12 accounts at 51-250 + 13 at 11-50 per batch (Luka, 2026-10-08), plus
  spares, and runs the identity + ICP pre-check on them (about $0.0002 an
  account). Out verdicts and unverified identities are dropped; a short band
  fills from the other band.
- `--apply` writes the pre-check's names and ICP verdicts to Attio (blank
  icp_status only) and pins the cohorts. Without it nothing is written.

Writes tools/planner/runs/<plan-date>-<label>-<bN>-cohort.txt and
tools/planner/runs/<plan-date>-<label>-find.txt ("<bN> <domain>" per line,
the input of find.sh). With --apply the planner sheet's Batches tab is then
synced (batch_log.py), so the new batches show as Picked.
"""
from __future__ import annotations

import argparse
import csv
import glob
import json
import os
import re
import subprocess
import sys
from datetime import date

from tools.ingest.attio import Attio
from tools.ingest.ledger import Ledger
from tools.planner import accounts as accounts_mod, fill, reasons, sheet as sheet_mod

BIG, SMALL = 12, 13          # 51-250 / 11-50 accounts per batch
SPARE = 1.25                 # pre-check this many candidates per needed slot
UUID = re.compile(r'[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}')


def log_sync() -> None:
    """Refresh the planner sheet's Batches tab (batch_log.py) after this step
    changed a batch. Fault tolerant: a failed sync prints one line and never
    changes this step's exit code (the log must never stop a batch)."""
    here = os.path.dirname(os.path.abspath(__file__))
    root = os.path.abspath(os.path.join(here, '..', '..', '..', '..'))
    env = dict(os.environ, PYTHONPATH=os.pathsep.join(x for x in (root, os.environ.get('PYTHONPATH')) if x))
    if not os.path.exists(os.path.join(here, 'batch_log.py')):
        print('batch_log: batch_log.py not found, Batches tab not synced')
        return
    sys.stdout.flush()           # this step's own lines first, then the sync's
    try:
        subprocess.run([sys.executable, os.path.join(here, 'batch_log.py'), 'sync', '--apply', '--quiet'],
                       cwd=root, env=env, timeout=900)
    except Exception as e:  # noqa: BLE001
        print(f'batch_log: sync not run ({type(e).__name__}: {e})')


def used_ids() -> set[str]:
    used: set[str] = set()
    for p in (glob.glob('tools/planner/runs/*cohort*') + glob.glob('tools/planner/runs/*-final-plan.json')
              + glob.glob('tools/finder/runs/*-accounts.csv')):
        try:
            used.update(UUID.findall(open(p).read()))
        except OSError:
            pass
    return used


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument('--label', required=True)
    ap.add_argument('--batches', required=True, help='comma list, e.g. b21,b22,b23,b24')
    ap.add_argument('--plan-date', default='2026-10-06')
    ap.add_argument('--apply', action='store_true')
    a = ap.parse_args()
    batches = a.batches.split(',')
    n = len(batches)

    attio = Attio(dry_run=True)
    rows = sheet_mod.read_campaigns(sheet_mod.GsheetsCLI(dry_run=True))
    persona_fn, _ = fill.load_persona_fn()
    stage = Ledger('planner', reasons.REASONS, reasons.FLAGS).stage('accounts')
    picked, _ = accounts_mod.pick_accounts(attio, 400, today=date.fromisoformat(a.plan_date), stage=stage,
                                           rows=rows, persona_fn=persona_fn, share_51_250=50, linkedin=False)
    used = used_ids()
    bands = {'51-250': [], '11-50': []}
    for p in picked:
        if p.record_id not in used and p.employee_range in bands:
            bands[p.employee_range].append({'record_id': p.record_id, 'name': p.name, 'domain': p.domain,
                                            'employee_range': p.employee_range})
    want = {'51-250': int(BIG * n * SPARE) + 2, '11-50': int(SMALL * n * SPARE) + 2}
    cand = bands['51-250'][:want['51-250']] + bands['11-50'][:want['11-50']]
    print(f"fresh ranked: 51-250 {len(bands['51-250'])}, 11-50 {len(bands['11-50'])}; pre-checking {len(cand)}")
    cfile = f'tools/planner/runs/{a.plan_date}-{a.label}-candidates.json'
    json.dump({'refill_accounts': cand}, open(cfile, 'w'), indent=1)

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
        log_sync()
    return 0


if __name__ == '__main__':
    sys.exit(main())
