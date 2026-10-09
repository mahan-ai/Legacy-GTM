"""After a batch: approve (Luka 2026-10-09: the judge's pass is the approval for
LinkedIn) and queue every LinkedIn pick whose hook this run stamped, so the next
dispatch hands them to the engine. Nothing else queues LinkedIn picks (planner
CLAUDE.md open issue). Usage: python3 context/process/workflows/linkedin_approve_queue.py <plan_date> <batch> [--apply]"""
import json, sys
from tools.ingest.attio import Attio
from tools.ingest import dispatch
from tools.ingest.queue import Queue

plan_date, batch = sys.argv[1], sys.argv[2]
apply = '--apply' in sys.argv
plan = json.load(open(f'tools/planner/runs/{plan_date}-{batch}-final-plan.json'))['picks']
st = json.load(open(f'tools/research/runs/2026-10-09-{batch}-hooks/state.json')) if len(sys.argv) < 5 else json.load(open(sys.argv[4]))
stamped = {k for k, p in st['people'].items() if p.get('status') == 'stamped'}
li = [x for x in plan if x['channel'] == 'LinkedIn']
r, w = Attio(dry_run=True), Attio(dry_run=not apply)
recs = r.by_ids('people', [x['record_id'] for x in li]) if li else {}
q = Queue(w)
n = 0
for x in li:
    hook = Attio.value(recs.get(x['record_id']) or {}, 'outreach_hook')
    if x['record_id'] in stamped and hook:
        w.merge('people', x['record_id'], {dispatch.HOOK_STATUS: dispatch.APPROVED})
        print('approved+queued', x['name'], x['lane'], x['campaign_ids'][0], q.enqueue(x['record_id']))
        n += 1
    else:
        print('skip (held or no fresh hook)', x['name'], x['lane'])
print(f'{batch}: {n} of {len(li)} LinkedIn picks approved and queued' + ('' if apply else ' (dry run)'))
