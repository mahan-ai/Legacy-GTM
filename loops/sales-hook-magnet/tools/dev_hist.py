"""HISTORY for the dev e2e leads: status + SENT/REPLY counts per lead in the dev magnet and readback-check campaigns (read-only)."""
import sys; sys.path.insert(0, '.')
from tools.ingest.smartlead import SmartleadProvider
s = SmartleadProvider(dry_run=True)
for cid in (4253789, 4253795):
    c = s._request('GET', f'/campaigns/{cid}')
    print(f"{cid} {c.get('name')} {c.get('status')}")
    r = s._request('GET', f'/campaigns/{cid}/leads', params={'offset': 0, 'limit': 50})
    for x in (r.get('data', r) if isinstance(r, dict) else r):
        lid = x.get('lead', {}).get('id'); h = s._request('GET', f'/campaigns/{cid}/leads/{lid}/message-history')
        hist = h.get('history', h) if isinstance(h, dict) else h
        sent = [m for m in hist if m.get('type') == 'SENT']; rep = [m for m in hist if m.get('type') == 'REPLY']
        last = sent[-1].get('time', '')[:16] if sent else ''
        print(f"   {x.get('lead', {}).get('email', '')[:40]:40} {x.get('status'):10} sent {len(sent)} last {last} replies {len(rep)}")
