"""PROBE-0 setup (hand test, Step 0): line 1 campaign dev-e2e/sales/probe and the
F14.8 legs (4 dev-e2e campaigns, 6 seeds). Own inboxes only. Writes ids to probe0-state.json.
Run from ../gtm-hub-live with .env sourced: python3 <this> [--apply]"""
import json, sys, os
sys.path.insert(0, os.getcwd())
from tools.ingest.smartlead import SmartleadProvider
from tools.ingest.provider import Step, Variant
from tools.ingest.referrals import DEV_SENDER, to_field

APPLY = "--apply" in sys.argv
STATE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "probe0-state.json")
SETTINGS = {"send_as_plain_text": True, "track_settings": ["DONT_EMAIL_OPEN", "DONT_LINK_CLICK"],
            "stop_lead_settings": "REPLY_TO_AN_EMAIL", "follow_up_percentage": 100}
SCHEDULE = {"timezone": "Etc/GMT", "days_of_the_week": [0, 1, 2, 3, 4, 5, 6], "start_hour": "00:00",
            "end_hour": "23:59", "min_time_btw_emails": 3, "max_new_leads_per_day": 50}
G_SENDER, M_SENDER = "luka.e@naironsystems.com", "luka.e@naironflow.com"

def cfg(steps, sender):
    return {"steps": steps, "settings": SETTINGS, "schedule": SCHEDULE, "senders": [sender]}

three = [Step(0, (Variant("{{subject_1}}", "{{email_1}}"),)),
         Step(0, (Variant("", "{{email_2}}"),)),
         Step(0, (Variant("", "{{email_3}}"),))]
one = [Step(0, (Variant("checking in on leasing calls", "Hi {{first_name}},\n\nQuick one: who handles leasing calls after hours at your company?\n\nBest,\nLuka"),))]

E1 = "Hi Luka,\n\nThis is the probe's first email. It has two paragraphs & a line break,\nright here.\n\nBest,\nLuka"
E2 = "Following up on my note below, this is email two of the probe.\n\nBest,\nLuka"
E3 = "Last one from me, this is email three of the probe.\n\nBest,\nLuka"
probe_lead = {"email": "lukaeric+e2e-probe1@naironapp.com", "first_name": "Luka", "last_name": "Probe",
              "company_name": "Nairon Probe",
              "custom_variables": {"subject_1": "probe one, leasing calls", "email_1": to_field(E1, "html"),
                                   "email_2": to_field(E2, "html"), "email_3": to_field(E3, "html")}}

def seed(tag):
    return {"email": f"lukaeric+e2e-d0-{tag}@naironapp.com", "first_name": "Luka", "last_name": tag.upper(),
            "company_name": "Nairon Probe"}

PLAN = [("dev-e2e/sales/probe", three, DEV_SENDER, [probe_lead]),
        ("dev-e2e/sales/probe-paused-g", one, G_SENDER, [seed("pp-g")]),
        ("dev-e2e/sales/probe-paused-m", one, M_SENDER, [seed("pp-m")]),
        ("dev-e2e/sales/probe-active-g", one, G_SENDER, [seed("lp-g"), seed("ctl-g")]),
        ("dev-e2e/sales/probe-active-m", one, M_SENDER, [seed("lp-m"), seed("ctl-m")])]

s = SmartleadProvider(dry_run=False)
existing = {c.name: c for c in s.campaigns()}
state = json.load(open(STATE)) if os.path.exists(STATE) else {}
for name, steps, sender, leads in PLAN:
    if name in existing:
        print(f"exists {existing[name].id} {name} {existing[name].status}")
        state.setdefault(name, {"id": existing[name].id, "sender": sender, "leads": [l["email"] for l in leads]})
        continue
    if not APPLY:
        print(f"would create {name} · steps {len(steps)} · sender {sender} · leads {[l['email'] for l in leads]}")
        continue
    camp = s.create_campaign(name, cfg(steps, sender))
    cid = camp.id
    added = [(l["email"], s.add_lead(cid, l)) for l in leads]
    s._set_status(cid, "START")
    print(f"created {cid} {name} · sender {sender} · leads {added} · started")
    state[name] = {"id": cid, "sender": sender, "leads": [l["email"] for l in leads]}
if APPLY:
    json.dump(state, open(STATE, "w"), indent=2)
    print("state ->", STATE)
