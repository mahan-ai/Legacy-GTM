"""Step 3 of a batch round: save every batch's finder results in ONE ingest run.

    python3 context/process/workflows/batch/bank.py tools/planner/runs/<plan-date>-<label>-find.txt [--apply]

Every bank run first loads the whole CRM (~38k people, 8-10 minutes) to
match duplicates, so four batches banked separately cost four loads; one
combined run costs one. Concatenates each account's newest finder report
(people CSV, accounts CSV, team-page email facts) into
tools/finder/runs/<date>-<label>-people.csv (+ -accounts.csv,
-site-email-facts.json beside it, which the bank reads by stem), then runs
`tools.ingest.run run ... --source finder --accounts-file ...`.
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
        for key, sink in (('people_csv', ppl), ('accounts_csv', accs)):
            p = body.get(key)
            if p and os.path.exists(p):
                with open(p) as fh:
                    rd = csv.DictReader(fh)
                    if key == 'people_csv':
                        hp = hp or rd.fieldnames
                    else:
                        ha = ha or rd.fieldnames
                    sink.extend(rd)
        sf = body.get('site_email_facts')
        if sf and os.path.exists(sf):
            facts.append(json.load(open(sf)))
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
    return subprocess.run(cmd).returncode


if __name__ == '__main__':
    sys.exit(main())
