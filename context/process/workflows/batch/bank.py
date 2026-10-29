"""Step 3 of a batch round: save every batch's finder results in ONE ingest run.

    python3 context/process/workflows/batch/bank.py tools/planner/runs/<plan-date>-<label>-find.txt [--apply]

Every bank run first loads the whole CRM (~38k people, 8-10 minutes) to
match duplicates, so four batches banked separately cost four loads; one
combined run costs one. Concatenates each account's newest finder report
(people CSV, accounts CSV, team-page email facts) into
tools/finder/runs/<date>-<label>-people.csv (+ -accounts.csv,
-site-email-facts.json beside it, which the bank reads by stem), then runs
`tools.ingest.run run ... --source finder --accounts-file ...`. An --apply
bank syncs the planner sheet's Batches tab (batch_log.py) twice: when it
starts (the combined CSVs are written: Saving to CRM) and when it ends (the
bank report is written: the batches' people-found numbers show there).

Exit codes: 0 when there is nothing to bank because every account was a
quiet re-pick (find list empty) or because ingest ran and (for however many
accounts) returned its own code; 1 only when every searched account's
finder report is missing a people CSV outright (no report file, or the
LedgerError shape that writes neither CSV) — a real finder failure, loud on
purpose. A header-only people CSV (a report ran clean and just found 0
people for that account) is NOT a failure: the combined CSVs still get
written and `tools.ingest.run` still launches, so ingest can stamp
people_found=0 and bin the account Unreachable instead of it being
re-searched (and re-paid for) next round.
"""
from __future__ import annotations

import csv
import glob
import json
import os
import re
import subprocess
import sys
from datetime import date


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


def slug(d: str) -> str:
    return re.sub(r'[^a-z0-9]+', '-', d.lower())


def main() -> int:
    listfile = sys.argv[1]
    apply = '--apply' in sys.argv
    pairs = [l.split() for l in open(listfile) if l.strip()]
    label = os.path.basename(listfile).split('-', 3)[3].rsplit('-find.txt', 1)[0]
    ppl, accs, facts, missing, spend = [], [], [], [], 0.0
    hp = ha = None
    for batch, domain in pairs:
        reports = sorted(glob.glob(f'tools/finder/runs/*-{batch}-find-{slug(domain)}*.json'), key=os.path.getmtime)
        reports = [r for r in reports if not r.endswith(('-site-email-facts.json',))]
        if not reports:
            missing.append(domain)
            continue
        rep = json.load(open(reports[-1]))
        spend += (rep.get('cost') or {}).get('total_usd') or 0
        body = rep.get('report') or {}
        had_people_csv = False
        for key, sink in (('people_csv', ppl), ('accounts_csv', accs)):
            p = body.get(key)
            if p and os.path.exists(p):
                with open(p) as fh:
                    rd = csv.DictReader(fh)
                    if key == 'people_csv':
                        hp = hp or rd.fieldnames
                        had_people_csv = True
                    else:
                        ha = ha or rd.fieldnames
                    sink.extend(rd)
        # A report with no usable people_csv (the LedgerError shape: find.py
        # writes neither CSV and exits 1) is a real finder failure for this
        # domain, same as no report file at all — name it below, not a quiet
        # re-pick.
        if not had_people_csv:
            missing.append(domain)
        sf = body.get('site_email_facts')
        if sf and os.path.exists(sf):
            facts.append(json.load(open(sf)))
    if not pairs:
        print('bank: 0 people to bank (every account re-picked: bank reused, not searched again); '
              'nothing banked')
        sys.stdout.flush()
        return 0
    if hp is None:
        # Every domain in `pairs` ended up in `missing` (no report file, or a
        # report with neither CSV) — a real finder failure, not the quiet
        # re-pick case above. Loud and non-zero; never "nothing banked".
        print(f'bank: FAILED — no finder report gave a people CSV for {missing} '
              f'({len(pairs)} account(s) searched, 0 usable reports)')
        sys.stdout.flush()
        return 1
    base = f'tools/finder/runs/{date.today().isoformat()}-{label}'
    with open(f'{base}-people.csv', 'w', newline='') as fh:
        w = csv.DictWriter(fh, fieldnames=hp)
        w.writeheader()
        w.writerows(ppl)
    with open(f'{base}-accounts.csv', 'w', newline='') as fh:
        w = csv.DictWriter(fh, fieldnames=ha)
        w.writeheader()
        w.writerows(accs)
    if facts:
        merged = dict(facts[0])
        merged['facts'] = [x for f in facts for x in f.get('facts', [])]
        json.dump(merged, open(f'{base}-site-email-facts.json', 'w'), indent=1)
    print(f'{len(pairs)} accounts, missing {missing}, people {len(ppl)}, accounts rows {len(accs)}, '
          f'team-page facts {sum(len(f.get("facts", [])) for f in facts)}, finder spend ${spend:.2f}')
    cmd = [sys.executable, '-u', '-m', 'tools.ingest.run', 'run', f'{base}-people.csv', '--source', 'finder',
           '--accounts-file', f'{base}-accounts.csv', '--label', f'{label}-bank'] + (['--apply'] if apply else [])
    if apply:
        log_sync()       # bank start: the combined people CSV now exists
    rc = subprocess.run(cmd).returncode
    if apply:
        log_sync()
    return rc


if __name__ == '__main__':
    sys.exit(main())
