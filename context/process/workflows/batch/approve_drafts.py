"""After Luka says "approved": flip every drafted email of the given batches to
approved, then read the status back.

    python3 context/process/workflows/batch/approve_drafts.py <plan_date> loop-oct09-b17 loop-oct09-b18 ... [--apply]

Only Email picks with a rendered review email whose hook_status is still the
draft value are touched; anything Luka edited or held keeps its status. With
--apply the planner sheet's Batches tab is then synced (batch_log.py).
"""
import collections, json, os, subprocess, sys
from tools.ingest.attio import Attio
from tools.ingest import dispatch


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


plan_date, batches = sys.argv[1], [a for a in sys.argv[2:] if not a.startswith('--')]
apply = '--apply' in sys.argv
w, r = Attio(dry_run=not apply), Attio(dry_run=True)
tot = collections.Counter()
for b in batches:
    picks = json.load(open(f'tools/planner/runs/{plan_date}-{b}-final-plan.json'))['picks']
    ids = [p['record_id'] for p in picks if p['channel'] == 'Email']
    recs = r.by_ids('people', ids)
    n = 0
    for rid in ids:
        rec = recs.get(rid) or {}
        if Attio.value(rec, dispatch.REVIEW_EMAIL) and Attio.value(rec, dispatch.HOOK_STATUS) == dispatch.DRAFT:
            w.merge('people', rid, {dispatch.HOOK_STATUS: dispatch.APPROVED})
            n += 1
    after = r.by_ids('people', ids)
    c = collections.Counter(Attio.value(after[i], dispatch.HOOK_STATUS) or 'none'
                            for i in ids if Attio.value(after.get(i) or {}, dispatch.REVIEW_EMAIL))
    tot.update(c)
    print(b, 'approved now' if apply else 'would approve', n, '| read-back', dict(c))
print('TOTAL', dict(tot))
if apply:
    log_sync()
