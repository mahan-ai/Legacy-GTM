"""Pick the bake-off's accounts the way a real batch does, without writing Attio.

    PYTHONPATH=. python3 -m tools.finder.bakeoff.pick_accounts --label treg-bake [--n 20] [--pilot 2] [--apply]

Same pool and order as `context/process/workflows/batch/pick.py`: the
planner's own `accounts.pick_accounts(n=400)`, minus every account any earlier
cohort, final plan or finder accounts CSV used; then the identity + ICP
pre-check (`python3 -m tools.finder identity`, ~$0.0002 an account, CSV
only); Out verdicts and unverified names dropped. Half 51-250, half 11-50
(Luka, 2026-10-08). The pilot accounts come from the same pool and are never
in the main set.

`--apply` writes (local files only, never Attio):
- `tools/finder/runs/bakeoff/<label>/accounts.txt` and `pilot.txt`
- `tools/planner/runs/<today>-<label>-bakeoff-cohort.txt`, so the next real
  batch's pick never re-searches these accounts (`pick.used_ids` reads every
  `*cohort*` file).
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

UUID = re.compile(r'[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}')


def used_ids() -> set[str]:
    used: set[str] = set()
    for p in (glob.glob('tools/planner/runs/*cohort*') + glob.glob('tools/planner/runs/*-final-plan.json')
              + glob.glob('tools/finder/runs/*-accounts.csv')
              + glob.glob('tools/finder/runs/bakeoff/*/*.txt')):
        try:
            used.update(UUID.findall(open(p).read()))
        except OSError:
            pass
    return used


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument('--label', required=True)
    ap.add_argument('--n', type=int, default=20)
    ap.add_argument('--pilot', type=int, default=2)
    ap.add_argument('--plan-date', default='2026-10-06')
    ap.add_argument('--apply', action='store_true')
    a = ap.parse_args()

    attio = Attio(dry_run=True)
    rows = sheet_mod.read_campaigns(sheet_mod.GsheetsCLI(dry_run=True))
    persona_fn, _ = fill.load_persona_fn()
    stage = Ledger('planner', reasons.REASONS, reasons.FLAGS).stage('accounts')
    picked, _ = accounts_mod.pick_accounts(attio, 400, today=date.fromisoformat(a.plan_date), stage=stage,
                                           rows=rows, persona_fn=persona_fn, share_51_250=50, linkedin=False)
    used = used_ids()
    bands: dict[str, list[dict]] = {'51-250': [], '11-50': []}
    for p in picked:
        if p.record_id not in used and p.employee_range in bands:
            bands[p.employee_range].append({'record_id': p.record_id, 'name': p.name, 'domain': p.domain,
                                            'employee_range': p.employee_range})
    half = (a.n + a.pilot) // 2 + 1
    want = int(half * 1.4) + 2   # ~25% fail the pre-check
    cand = bands['51-250'][:want] + bands['11-50'][:want]
    print(f"fresh ranked: 51-250 {len(bands['51-250'])}, 11-50 {len(bands['11-50'])}; pre-checking {len(cand)}")
    out_dir = f'tools/finder/runs/bakeoff/{a.label}'
    os.makedirs(out_dir, exist_ok=True)
    cfile = os.path.join(out_dir, 'candidates.json')
    json.dump({'refill_accounts': cand}, open(cfile, 'w'), indent=1)

    pre = f'{a.label}-precheck'
    subprocess.run([sys.executable, '-m', 'tools.finder', 'identity', '--accounts-file', cfile,
                    '--label', pre, '--runs-dir', out_dir], check=True)
    ident = sorted(glob.glob(os.path.join(out_dir, f'*-{pre}-identity.csv')))[-1]
    verdict = {r['record_id']: r for r in csv.DictReader(open(ident))}

    def ok(x):
        r = verdict.get(x['record_id'])
        st = (r or {}).get('attio_icp_status') or ''
        return bool(r) and not r['icp_verdict'].startswith('out_') and r['name_action'] != 'unverified' \
            and not st.startswith(('Out', 'Unreachable'))
    big = [x for x in cand if x['employee_range'] == '51-250' and ok(x)]
    small = [x for x in cand if x['employee_range'] == '11-50' and ok(x)]
    print(f'passing pre-check: 51-250 {len(big)}, 11-50 {len(small)}')
    k = a.n // 2
    pilot_n = a.pilot // 2
    main_set = big[:k] + small[:a.n - k]
    pilot = big[k:k + pilot_n] + small[a.n - k:a.n - k + (a.pilot - pilot_n)]
    if len(main_set) < a.n or len(pilot) < a.pilot:
        print(f'short: main {len(main_set)}/{a.n}, pilot {len(pilot)}/{a.pilot}', file=sys.stderr)
    for name, group in (('accounts', main_set), ('pilot', pilot)):
        print(f'{name}: ' + ', '.join(f"{x['domain']} ({x['employee_range']})" for x in group))
    if a.apply:
        for name, group in (('accounts', main_set), ('pilot', pilot)):
            with open(os.path.join(out_dir, f'{name}.txt'), 'w') as f:
                f.write(''.join(f"{x['domain']}\t{x['record_id']}\n" for x in group))
        pin = f'tools/planner/runs/{date.today().isoformat()}-{a.label}-bakeoff-cohort.txt'
        with open(pin, 'w') as f:
            f.write(''.join(f"{x['record_id']}\t{x['domain']}\t{x['domain']}\n" for x in main_set + pilot))
        print('wrote', out_dir, 'and the pin', pin)
    return 0


if __name__ == '__main__':
    sys.exit(main())
