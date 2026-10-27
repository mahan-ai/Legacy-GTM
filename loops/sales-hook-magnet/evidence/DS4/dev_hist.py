"""HISTORY for the dev e2e leads: status + SENT rows per lead in the dev magnet and readback-check campaigns."""
import sys; sys.path.insert(0,'.')
from tools.ingest.smartlead import SmartleadProvider
s=SmartleadProvider(dry_run=True)
for cid in (4253789, 4253795):
    c=s._request('GET',f'/campaigns/{cid}')
    print(f"{cid} {c.get('name')} {c.get('status')}")
    r=s._request('GET',f'/campaigns/{cid}/leads', params={'offset':0,'limit':50})
    for x in (r.get('data',r) if isinstance(r,dict) else r):
        lid=x.get('lead',{}).get('id'); h=s._request('GET', f'/campaigns/{cid}/leads/{lid}/message-history')
        hist=h.get('history',h) if isinstance(h,dict) else h
        sent=[f"{m.get('type')} {m.get('time')} seq{m.get('email_seq_number')}" for m in hist]
        print(f"   {x.get('lead',{}).get('email')} {x.get('status')} | {sent}")
