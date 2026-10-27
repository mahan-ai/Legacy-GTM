"""PROBE-0 line 4 outbound leg: reply-email-thread (the Send / auto-send / chase path) to the Leg A and Leg B Google seeds."""
import sys, os, json
sys.path.insert(0, os.getcwd())
from tools.ingest.smartlead import SmartleadProvider
s = SmartleadProvider(dry_run=False)
for cid, e in [(4241510, 'lukaeric+e2e-d0-pp-g@naironapp.com'), (4241519, 'lukaeric+e2e-d0-lp-g@naironapp.com')]:
    lid = s._resolve_lead_id(e)
    h = s._request('GET', f'/campaigns/{cid}/leads/{lid}/message-history')
    rows = (h.get('history') if isinstance(h, dict) else h) or []
    rep = [r for r in rows if str(r.get('type')).upper() == 'REPLY'][-1]
    body = {"email_stats_id": rep.get('stats_id'), "email_body": "<p>Thanks for the answer, that helps. Probe outbound reply.</p>",
            "add_signature": False, "reply_message_id": rep.get('message_id'), "reply_email_time": rep.get('time'),
            "reply_email_body": rep.get('email_body') or ''}
    r = s._request('POST', f'/campaigns/{cid}/reply-email-thread', body)
    print(cid, e, 'reply-email-thread ->', json.dumps(r)[:200])
