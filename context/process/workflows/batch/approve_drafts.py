"""After Luka says "approved": flip every drafted email of the given batches to
approved, then read the status back.

    python3 context/process/workflows/batch/approve_drafts.py <plan_date> loop-oct09-b17 loop-oct09-b18 ... [--apply]

Only Email picks with a rendered review email whose hook_status is still the
draft value are touched; anything Luka edited or held keeps its status.
"""
import collections, json, sys
from tools.ingest.attio import Attio
from tools.ingest import dispatch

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
