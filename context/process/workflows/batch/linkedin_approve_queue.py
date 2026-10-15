"""After a batch: approve (Luka 2026-10-09: the judge's pass is the approval for
LinkedIn) and queue every LinkedIn pick whose hook this run stamped, so the next
dispatch hands them to the engine. Nothing else queues LinkedIn picks (planner
CLAUDE.md open issue).

    python3 context/process/workflows/batch/linkedin_approve_queue.py <plan_date> <batch> [--apply] [--state PATH]

<batch> is the full batch label (e.g. loop-oct09-b17). The hooks run's
state.json is found as the newest tools/research/runs/*-<batch>-hooks/state.json
unless --state is given. A pick also needs a real first and last name: an
initial-only first name ("P David Bramble") would greet "Hi P". With --apply
the planner sheet's Batches tab is then synced (batch_log.py).
"""
import glob, json, os, subprocess, sys
from tools.ingest.attio import Attio
from tools.ingest import dispatch
from tools.ingest.queue import Queue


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


plan_date, batch = sys.argv[1], sys.argv[2]
apply = '--apply' in sys.argv
if '--state' in sys.argv:
    state_path = sys.argv[sys.argv.index('--state') + 1]
else:
    found = sorted(glob.glob(f'tools/research/runs/*-{batch}-hooks/state.json'), key=os.path.getmtime)
    if not found:
        sys.exit(f'no hooks state.json for {batch}')
    state_path = found[-1]
plan = json.load(open(f'tools/planner/runs/{plan_date}-{batch}-final-plan.json'))['picks']
st = json.load(open(state_path))
stamped = {k for k, p in st['people'].items() if p.get('status') == 'stamped'}
li = [x for x in plan if x['channel'] == 'LinkedIn']
r, w = Attio(dry_run=True), Attio(dry_run=not apply)
recs = r.by_ids('people', [x['record_id'] for x in li]) if li else {}
q = Queue(w)
n = 0
for x in li:
    rec = recs.get(x['record_id']) or {}
    nm = ((rec.get('values') or {}).get('name') or [{}])[0]
    first, last = (nm.get('first_name') or '').strip(), (nm.get('last_name') or '').strip()
    hook = Attio.value(rec, 'outreach_hook')
    if x['record_id'] in stamped and hook and len(first.strip('.')) > 1 and last:
        w.merge('people', x['record_id'], {dispatch.HOOK_STATUS: dispatch.APPROVED})
        print('approved+queued', x['name'], x['lane'], x['campaign_ids'][0], q.enqueue(x['record_id']))
        n += 1
    else:
        print('skip', x['name'], '| stamped', x['record_id'] in stamped, '| hook', bool(hook), '| name', repr(first), repr(last))
print(f'{batch}: {n} of {len(li)} LinkedIn picks approved and queued' + ('' if apply else ' (dry run)'))
if apply:
    log_sync()
