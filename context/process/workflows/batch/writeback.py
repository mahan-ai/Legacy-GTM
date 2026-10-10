"""After dispatch: write the day's executed numbers (E column) for every email
AND LinkedIn lane to the planner sheet's month tab. P = planned, E = executed
(Luka). The planner reads remaining = P - E per channel, so a LinkedIn E left
blank makes every later batch see the full LinkedIn total again (10-09: 61
LinkedIn picks against a plan of 12).

    python3 context/process/workflows/batch/writeback.py <day YYYY-MM-DD> [--adjust Email:content=-2] [--apply]

Counts Attio campaign_enrollments with enrolled_date == day, by channel and
lane (first path segment of campaign_name; li/... uses the second). Anyone
dispatched and then paused before sending is subtracted with --adjust
(2026-10-09: Kearny and Hispanic Housing, `--adjust Email:content=-2`); the
flag repeats. Writes with force (E is recomputed in full every time).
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
ex = collections.Counter({models.lane_key(ch, l): n for (ch, l), n in c.items() if l in LANE})
for i, a in enumerate(sys.argv):
    if a == '--adjust':
        key, n = sys.argv[i + 1].rsplit('=', 1)
        ex[key] += int(n)
client = sh.GsheetsCLI(dry_run=not apply)
res = sh.read_demand(client, day, include_unplanned=True)
dem = res[0] if isinstance(res, tuple) else res
out = sh.write_executed(client, day, dem, {models.lane_key(d.channel, d.lane): ex.get(models.lane_key(d.channel, d.lane), 0)
                                          for d in dem}, apply=apply, force=True)
print([(o['label'], o['cell'], o['previous'], o['value'], o['written']) for o in out])
