import json, sys, os
sys.path.insert(0, os.getcwd())
from tools.ingest.smartlead import SmartleadProvider
st = json.load(open(os.path.join(os.path.dirname(os.path.abspath(__file__)), 'probe0-state.json')))
s = SmartleadProvider(dry_run=False)
for name, v in st.items():
    for email in v['leads']:
        lid = s._resolve_lead_id(email)
        h = s._request('GET', f"/campaigns/{v['id']}/leads/{lid}/message-history") if lid else None
        rows = (h.get('history') if isinstance(h, dict) else h) or []
        lead = s._request('GET', '/leads/', params={'email': email}) or {}
        stt = [(d.get('campaign_id'), d.get('lead_status') or d.get('status')) for d in (lead.get('lead_campaign_data') or [])]
        print(f"{name} {v['id']} {email} lead_status={stt}")
        for m in rows:
            print('   ', m.get('type'), m.get('time'), repr(m.get('subject')), 'stats', m.get('stats_id'), 'mid', (m.get('message_id') or '')[:40], (m.get('email_body') or '')[:90].replace('\n', ' '))
