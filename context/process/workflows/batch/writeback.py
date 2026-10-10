"""After dispatch: write the day's executed email numbers (E column) to the
planner sheet's month tab. P = planned, E = executed (Luka).

    python3 context/process/workflows/batch/writeback.py <day YYYY-MM-DD> [--apply]

Counts Attio campaign_enrollments with enrolled_date == day, by lane (first
path segment of campaign_name; li/... uses the second). Email lanes only;
LinkedIn sends are counted by the engine, not here. Subtract by hand anyone
dispatched and then paused before sending (2026-10-09: Kearny, Hispanic
Housing). Writes with force (E is recomputed in full every time).
"""
import collections, sys
from datetime import date
from tools.ingest.attio import Attio
from tools.planner import sheet as sh, models

day = date.fromisoformat(sys.argv[1])
apply = '--apply' in sys.argv
LANE = {'podcast': 'Podcast', 'mentorship': 'Mentorship', 'sales': 'Sales', 'content': 'Content'}
enr = [e for e in Attio(dry_run=True).query('campaign_enrollments', {'enrolled_date': {'$gte': day.isoformat()}})
       if str(Attio.value(e, 'enrolled_date') or '')[:10] == day.isoformat()]
c = collections.Counter()
for e in enr:
    name = str(Attio.value(e, 'campaign_name') or '')
    lane = name.split('/')[0].lower()
    if lane == 'li':
        lane = name.split('/')[1].lower()
    c[(Attio.value(e, 'channel') or 'Email', lane)] += 1
print(day, 'enrollments', len(enr), dict(c))
ex = {LANE[l]: n for (ch, l), n in c.items() if ch == 'Email' and l in LANE}
client = sh.GsheetsCLI(dry_run=not apply)
res = sh.read_demand(client, day, include_unplanned=True)
dem = res[0] if isinstance(res, tuple) else res
email = [d for d in dem if d.channel == 'Email']
out = sh.write_executed(client, day, email, {models.lane_key(d.channel, d.lane): ex.get(d.label, 0) for d in email},
                        apply=apply, force=True)
print([(o['label'], o['cell'], o['previous'], o['value'], o['written']) for o in out])
