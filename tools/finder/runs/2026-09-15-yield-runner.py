"""
The 2026-09-15 yield measurement: run tools/finder over the pinned 25-account
cohort, 6 accounts at a time, and aggregate what each one actually yielded.

The cohort is `tools/planner/runs/2026-09-15-cohort.txt` (record id, domain,
name — tab separated) and NOTHING else: this is a measurement of one cohort,
so the runner reads that file rather than re-picking accounts from Attio,
and refuses a domain that is not in it.

One OS process per account, never one process with 25 accounts in it: an
account is the unit of the measurement, `--account DOMAIN` is the unit the
CLI already supports, and a per-account process means a per-account run
report, a per-account budget cap, and one account's crash costing only that
account.

    python3 tools/finder/runs/2026-09-15-yield-runner.py            # run + aggregate
    python3 tools/finder/runs/2026-09-15-yield-runner.py --aggregate  # aggregate only
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor

REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(
    os.path.abspath(__file__)))))
COHORT = os.path.join(REPO, 'tools', 'planner', 'runs', '2026-09-15-cohort.txt')
RUNS = os.path.join(REPO, 'tools', 'finder', 'runs')
PARALLEL = 6
CAP_USD = '3'
DATE = '2026-09-15'


def cohort_domains() -> list[str]:
    out = []
    with open(COHORT) as f:
        for line in f:
            parts = line.rstrip('\n').split('\t')
            if len(parts) >= 2 and parts[1].strip():
                out.append(parts[1].strip())
    return out


def report_path(domain: str) -> str:
    slug = domain.replace('.', '-')
    return os.path.join(RUNS, f'{DATE}-yield-{slug}.json')


def run_one(domain: str) -> dict:
    started = time.time()
    cmd = [sys.executable, '-u', '-m', 'tools.finder', 'run', '--account', domain,
           '--apply', '--label', f'yield-{domain}', '--cap-usd', CAP_USD]
    proc = subprocess.run(cmd, cwd=REPO, capture_output=True, text=True)
    return {'domain': domain, 'exit': proc.returncode, 'seconds': round(time.time() - started, 1),
            'stderr': proc.stderr[-2000:], 'stdout_tail': proc.stdout[-1500:]}


def aggregate(domains: list[str]) -> dict:
    rows, missing = [], []
    totals = {'roster': 0, 'picked': 0, 'verified': 0, 'catch_all': 0, 'emailable': 0}
    stage_totals: dict[str, dict[str, int]] = {}
    stops: dict[str, int] = {}
    spend = 0.0
    llm_spend = 0.0
    for domain in domains:
        path = report_path(domain)
        if not os.path.exists(path):
            missing.append(domain)
            continue
        doc = json.load(open(path))
        rep = doc['report']
        stats = next((a for a in rep['accounts'] if a['domain'] == domain), None)
        if stats is None:
            stats = {'domain': domain, 'roster': 0, 'picked': 0, 'verified': 0,
                     'catch_all': 0, 'emailable': 0}
        row = dict(stats)
        row['usd'] = doc['cost']['total_usd']
        row['balanced'] = doc['balanced']
        row['llm_filled'] = (rep.get('llm') or {}).get('people_filled', 0)
        row['llm_skipped'] = (rep.get('llm') or {}).get('skipped')
        rows.append(row)
        for key in totals:
            totals[key] += stats.get(key, 0)
        spend += doc['cost']['total_usd']
        llm_spend += doc['cost'].get('llm_usd', 0.0)
        for stage in doc['stages']:
            bucket = stage_totals.setdefault(stage['name'],
                                             {'arrived': 0, 'passed': 0, 'stopped': 0})
            # `stopped` is the LIST of stopped rows (id + reason + detail),
            # never a tally — the tools/ law: a stop keeps its id.
            bucket['arrived'] += stage['arrived']
            bucket['passed'] += stage['passed']
            bucket['stopped'] += len(stage['stopped'])
            for stop in stage['stopped']:
                stops[stop['reason']] = stops.get(stop['reason'], 0) + 1
    # Exact buckets, not "5+": the outcome question is "how many accounts
    # reached 4", and a collapsed tail hides both the misses and the wins.
    distribution: dict[str, int] = {}
    for row in rows:
        distribution[str(row['emailable'])] = distribution.get(str(row['emailable']), 0) + 1
    distribution = dict(sorted(distribution.items(), key=lambda kv: int(kv[0])))
    return {
        'accounts': len(rows), 'missing': missing, 'rows': rows, 'totals': totals,
        'stages': stage_totals, 'stops': stops, 'spend_usd': round(spend, 4),
        'llm_usd': round(llm_spend, 6),
        'usd_per_emailable': round(spend / totals['emailable'], 4) if totals['emailable'] else None,
        'usd_per_verified': round(spend / totals['verified'], 4) if totals['verified'] else None,
        'emailable_per_account': round(totals['emailable'] / len(rows), 2) if rows else 0,
        'accounts_at_or_above_4': sum(1 for r in rows if r['emailable'] >= 4),
        'unbalanced': [r['domain'] for r in rows if not r['balanced']],
        'distribution': distribution,
    }


def main() -> int:
    domains = cohort_domains()
    if '--aggregate' not in sys.argv:
        print(f'running {len(domains)} cohort accounts, {PARALLEL} at a time', flush=True)
        with ThreadPoolExecutor(max_workers=PARALLEL) as pool:
            for result in pool.map(run_one, domains):
                print(f"[{result['domain']}] exit={result['exit']} "
                      f"{result['seconds']}s", flush=True)
                if result['exit'] != 0:
                    print(result['stderr'][-800:], flush=True)
    summary = aggregate(domains)
    out = os.path.join(RUNS, f'{DATE}-yield-summary.json')
    with open(out, 'w') as f:
        json.dump(summary, f, indent=1)
    print(json.dumps({k: v for k, v in summary.items() if k != 'rows'}, indent=1))
    print(f'wrote {out}')
    return 0


if __name__ == '__main__':
    sys.exit(main())
