"""Runs one batch's contact stage the way batch-to-review-v5.js's contact agent
does (steps 1-5 of its contact prompt), but from the main session, so a long
lookup round can't be cut off by an agent's time limit (2026-10-14: b27/b28's
contact agents were stopped mid-round twice). Plans go through planlock.sh,
the same lock the v5 workflows use. Resumable: a round with a report is never
re-run; a round with a finds log but no report re-runs under ITS label, which
reuses the finds that label already paid for (contact._SavedFinds).

    python3 context/process/workflows/batch/contact_driver.py --batch loop-oct14-b28 \
        --facts <facts.json> [--facts ...] [--plan-date 2026-10-06] --plan-today <date with P> \
        [--round1-label c1b] [--wait-for <file>] --out result.json [--apply]

Dry by default: without --apply it prints what it would run (the batch, the
round-1 input size, that round's cap, the budget left) and exits 0 before
any plan, paid lookup, file write or sync. --apply runs it.

--plan-date is the file-naming date (default 2026-10-06, as in the runbook);
--plan-today is the planner's today (v5's plan_today: the date with P on the
sheet that the v5 run being resumed was given; required, so a forgotten flag
never plans against the wrong day's demand). The cohort is
tools/planner/runs/<plan-date>-<batch>-cohort.txt. The result json (--out)
has the fields v5's contact agent returns.

The planner sheet's Batches tab (batch_log.py) is synced right before and
right after every lookup round (Progress "email round k of 6") and after the
final plan is frozen (Writing emails). Throttled to one sync per 120 s (a
skipped call leaves one trailing sync behind); a failed sync never stops the
driver.
"""
import argparse, glob, json, math, os, re, subprocess, sys
from datetime import date

HERE = os.path.dirname(os.path.abspath(__file__))
R = os.path.abspath(os.path.join(HERE, '..', '..', '..', '..'))
D, PT = '2026-10-06', date.today().isoformat()      # set from --plan-date / --plan-today in main()
RUNS = 'tools/planner/runs'
LOCK = os.path.join(HERE, 'planlock.sh')
BUDGET, PER_PICK, MAX_ROUNDS = 2.00, 0.10, 6


def env():
    e = dict(os.environ)
    path = os.path.join(R, '.env')
    if os.path.exists(path):
        for line in open(path):
            line = line.strip()
            if line and not line.startswith('#') and '=' in line:
                k, v = line.split('=', 1)
                e.setdefault(k.strip(), v.strip().strip('"').strip("'"))
    e['PYTHONPATH'] = R
    e['PYTHONUNBUFFERED'] = '1'
    return e


def log(msg):
    print(msg, flush=True)


def log_sync() -> None:
    """Refresh the planner sheet's Batches tab (batch_log.py) after this step
    changed a batch. Throttled to one sync per 120 s (a skipped call leaves one
    trailing sync behind, so the last change still shows). Fault tolerant: a
    failed sync prints one line and never changes this step's exit code (the
    log must never stop a batch)."""
    if not os.path.exists(os.path.join(HERE, 'batch_log.py')):
        print('batch_log: batch_log.py not found, Batches tab not synced')
        return
    sys.stdout.flush()           # this step's own lines first, then the sync's
    try:
        subprocess.run([sys.executable, os.path.join(HERE, 'batch_log.py'), 'sync', '--apply', '--quiet',
                        '--min-interval-s', '120'],
                       cwd=R, env=env(), timeout=900)
    except Exception as e:  # noqa: BLE001
        print(f'batch_log: sync not run ({type(e).__name__}: {e})')


def run(cmd):
    log('$ ' + ' '.join(cmd))
    p = subprocess.run(cmd, cwd=R, env=env(), text=True, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
    log('\n'.join(p.stdout.strip().splitlines()[-6:]))
    if p.returncode != 0:
        raise SystemExit(f'FAILED ({p.returncode}): {" ".join(cmd)}')
    return p.stdout


def readj(rel, default=None):
    p = os.path.join(R, rel)
    return json.load(open(p)) if os.path.exists(p) else default


def plan_cmd(B, cohort, label, facts):
    cmd = [sys.executable, '-m', 'tools.planner', 'plan', '--cohort', cohort, '--date', D, '--today', PT, '--label', label]
    for f in facts:
        cmd += ['--facts', f]
    return cmd


def contact_reports(B):
    return sorted(p for p in glob.glob(f'{R}/tools/finder/runs/*-{B}-c*-contact*.json')
                  if re.search(r'-c\d+[a-z]?-contact(-\d+)?\.json$', p))


def report_for(B, label_suffix):
    hits = [p for p in contact_reports(B) if re.search(rf'-{re.escape(B)}-{label_suffix}-contact(-\d+)?\.json$', p)]
    return json.load(open(sorted(hits, key=os.path.getmtime)[-1])) if hits else None


def tried(B):
    ids = {r.get('record_id') for r in readj(f'{RUNS}/{D}-{B}-f1-contact.json', []) or []}
    for p in glob.glob(f'{R}/{RUNS}/{D}-{B}-c*-input.json'):
        ids |= {r.get('record_id') for r in json.load(open(p)) or []}
    return {i for i in ids if i}


def spent(B):
    return round(sum((json.load(open(p)).get('cost') or {}).get('total_usd') or 0 for p in contact_reports(B)), 4)


def cap_for(n, B):
    cap = math.ceil(PER_PICK * n * 100 - 1e-9) / 100
    left = math.floor((BUDGET - spent(B)) * 100 + 1e-9) / 100
    return max(0.0, min(cap, left))


def contact(B, picks_path, suffix, n):
    if report_for(B, suffix):
        log(f'{suffix}: report exists, not re-run')
        return
    cap = cap_for(n, B)
    if cap < 0.01:
        log(f'{suffix}: skipped, the ${BUDGET:.2f} batch budget is spent')
        return
    log_sync()                   # round start: its input file exists
    run([sys.executable, '-u', '-m', 'tools.finder', 'contact', '--picks', picks_path, '--label', f'{B}-{suffix}',
         '--cap-usd', f'{cap:.2f}', '--apply'])
    log_sync()                   # round end: its report exists


def dry_run(B, cohort, facts, a):
    """What --apply would run, read-only: no plan, lookup, write or sync."""
    f1 = readj(f'{RUNS}/{D}-{B}-f1-contact.json')
    n1 = len(f1 or [])
    done = [os.path.basename(p) for p in contact_reports(B)]
    left = max(0.0, round(BUDGET - spent(B), 2))
    log(f'contact_driver DRY RUN (nothing run; add --apply to run it): batch {B}, plan date {D}, plan today {PT}')
    log(f'  cohort {cohort}' + ('' if os.path.exists(os.path.join(R, cohort)) else '  (MISSING)'))
    log(f'  facts {", ".join(facts) or "(none)"}')
    if f1 is None:
        log(f'  round 1: no f1 plan yet, --apply first plans {B}-f1 (under the plan lock)')
    else:
        log(f'  round 1 ({a.round1_label}): {n1} picks in the input, cap ${cap_for(n1, B):.2f}'
            + (' (report exists, not re-run)' if report_for(B, a.round1_label) else ''))
    log(f'  budget: ${spent(B):.2f} of ${BUDGET:.2f} spent, ${left:.2f} left; up to {MAX_ROUNDS} rounds, '
        f'then the frozen final plan and one last round')
    log(f'  contact reports already written: {len(done)}' + (f' ({", ".join(done)})' if done else ''))
    if a.wait_for:
        log(f'  waits for {a.wait_for} before the final plan')
    log(f'  result would go to {a.out}')
    return 0


def main(argv=None):
    global D, PT
    ap = argparse.ArgumentParser()
    ap.add_argument('--batch', required=True)
    ap.add_argument('--facts', action='append', default=[])
    ap.add_argument('--plan-date', default='2026-10-06', help='the file-naming date (default 2026-10-06)')
    ap.add_argument('--plan-today', required=True,
                    help="the planner's today (v5's plan_today: a date with P on the sheet)")
    ap.add_argument('--round1-label', default='c1')
    ap.add_argument('--out', required=True)
    ap.add_argument('--wait-for', help='before the final plan, wait until this file exists (the previous '
                    'round\'s writeback marker), so the final allocation reads the true P - E')
    ap.add_argument('--apply', action='store_true',
                    help='run it: plans, paid email lookups (written to Attio), files, syncs. Without it: '
                    'print what would run and exit')
    a = ap.parse_args(argv)
    D, PT = a.plan_date, a.plan_today
    B = a.batch
    cohort = f'{RUNS}/{D}-{B}-cohort.txt'
    facts = [os.path.relpath(f, R) if os.path.isabs(f) else f for f in a.facts]
    if not a.apply:
        return dry_run(B, cohort, facts, a)
    if not readj(f'{RUNS}/{D}-{B}-f1-contact.json'):
        run([LOCK] + plan_cmd(B, cohort, f'{B}-f1', facts))
    rounds = 0
    for k in range(1, MAX_ROUNDS + 1):
        if k == 1:
            inp, suffix = f'{RUNS}/{D}-{B}-f1-contact.json', a.round1_label
            n = len(readj(inp, []) or [])
        else:
            src = readj(f'{RUNS}/{D}-{B}-r{k - 1}-contact.json', []) or []
            inp, suffix = f'{RUNS}/{D}-{B}-c{k}-input.json', f'c{k}'
            left = readj(inp) if os.path.exists(os.path.join(R, inp)) else None
            if left is None:
                t = tried(B)
                left = [r for r in src if r.get('record_id') and r['record_id'] not in t]
                if left:
                    json.dump(left, open(os.path.join(R, inp), 'w'), indent=1)
            n = len(left)
            if not n:
                log(f'round {k}: no untried pick, rounds done')
                break
        if spent(B) >= BUDGET - 0.005:
            log('budget spent, rounds done')
            break
        contact(B, inp, suffix, n)
        rounds = k
        if not os.path.exists(os.path.join(R, f'{RUNS}/{D}-{B}-r{k}-contact.json')):
            run([LOCK] + plan_cmd(B, cohort, f'{B}-r{k}', facts))
    if a.wait_for:
        import time
        if not os.path.exists(a.wait_for):
            log(f'waiting for {a.wait_for} before the final plan')
        while not os.path.exists(a.wait_for):
            time.sleep(20)
    # final plan, frozen inside ONE lock hold
    fp = {k: f'{RUNS}/{D}-{B}-final-{k}.json' for k in ('plan', 'routing', 'research')}
    inner = ' '.join(plan_cmd(B, cohort, f'{B}-final', facts))
    run([LOCK, 'sh', '-c', f'{inner} && cp {RUNS}/{D}-plan.json {fp["plan"]} && cp {RUNS}/{D}-routing.json '
                           f'{fp["routing"]} && cp {RUNS}/{D}-research.json {fp["research"]}'])
    final = readj(fp['plan'], {})
    if final.get('cohort_path') != cohort:
        raise SystemExit(f'freeze raced: cohort_path {final.get("cohort_path")}')
    log_sync()                   # the final plan is frozen: Writing emails
    # last round on the frozen plan, no re-plan after it
    left = [r for r in readj(f'{RUNS}/{D}-{B}-final-contact.json', []) or [] if r.get('record_id') not in tried(B)]
    if left:
        nums = [int(m.group(1)) for p in contact_reports(B) if (m := re.search(rf'-{re.escape(B)}-c(\d+)', p))]
        k = max(nums, default=0) + 1
        inp = f'{RUNS}/{D}-{B}-c{k}-input.json'
        json.dump(left, open(os.path.join(R, inp), 'w'), indent=1)
        contact(B, inp, f'c{k}', len(left))
        rounds += 1
    # coverage
    rows = [f for p in facts for f in (readj(p, {}) or {}).get('facts') or []]
    have = {f.get('account_id') for f in rows if f.get('name') == 'listing_category'}
    unc = [x for x in readj(f'{RUNS}/{D}-{B}-final-facts-needed.json', []) or [] if x.get('account_id') not in have]
    unc_path = f'{RUNS}/{D}-{B}-uncovered-facts-needed.json'
    json.dump(unc, open(os.path.join(R, unc_path), 'w'), indent=1)
    found = failed = bex = 0
    for p in contact_reports(B):
        oc = ((json.load(open(p)).get('report') or {}).get('outcome_counts')) or {}
        found += oc.get('found_verified', 0) + oc.get('found_catch_all', 0)
        failed += oc.get('not_found', 0) + oc.get('invalid', 0) + oc.get('api_error', 0)
        bex += oc.get('budget_exceeded', 0)
    picks = final.get('picks') or []
    out = {'contact_spend_usd': spent(B), 'rounds': rounds, 'emails_found': found, 'emails_failed': failed,
           'budget_exceeded': bex, 'final_picks': len(picks), 'with_email': sum(1 for p in picks if p.get('email')),
           'uncovered_accounts': len(unc), 'uncovered_path': unc_path,
           'notes': f'contact stage run by contact_driver.py from the main session (agent time limits cut off the v5 contact agent twice)'}
    json.dump(out, open(a.out, 'w'), indent=1)
    log('RESULT ' + json.dumps(out))


if __name__ == '__main__':
    sys.exit(main())
