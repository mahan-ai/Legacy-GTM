"""Read-only: item 7 of the loop in one read-back. A human reply and an
auto-reply from the SAME test batch (campaign riverwell/dev-sellers), each
traced Smartlead -> prod Lambda log -> #alerts, then the real-data guards.

  PYTHONPATH=. python3 loops/riverwell-sellers-v1/verify_item7.py
"""
import datetime, json, os, re, subprocess, time, urllib.parse, urllib.request

from tools.ingest import provider
from tools.riverwell.outreach import history_items

DEV, CHANNEL = "4538174", "C0C3ZNSAL91"
# (label, test recipient, expected Lambda verdict, marker inside that reply, part of the 10-recipient batch)
CASES = (("HUMAN reply, from the 10-recipient batch", "luka@naironteam.com", "alerted, slack_sent=True", "rwtest-real-human-1113"),
         ("AUTO-reply, from the 10-recipient batch ", "luka.eric@naironteam.com", "auto_reply, no alert", "rwtest-e2e-ooo-1113"),
         ("AUTO-reply, lead added after the batch  ", "luka@naironhq.com", "auto_reply, no alert", "rwtest-clean-ooo-1114"))
sl = provider.get(dry_run=True, name="smartlead")
token = os.environ["SLACK_BOT_TOKEN"]


def slack(**params):
    req = urllib.request.Request("https://slack.com/api/conversations.history?" + urllib.parse.urlencode(params),
                                 headers={"Authorization": f"Bearer {token}"})
    for _ in range(3):
        try:
            return json.loads(urllib.request.urlopen(req, timeout=30).read())
        except Exception:
            time.sleep(2)
    return {"messages": []}


def cards_between(start: float, end: float) -> list[dict]:
    out, cursor = [], None
    while True:
        page = slack(channel=CHANNEL, oldest=f"{start:.6f}", latest=f"{end:.6f}", inclusive="true", limit=100,
                     **({"cursor": cursor} if cursor else {}))
        out += page.get("messages", [])
        cursor = (page.get("response_metadata") or {}).get("next_cursor")
        if not cursor:
            return out


def lambda_lines(start_ms: int, end_ms: int, needle: str) -> list[str]:
    out = subprocess.run(["aws", "logs", "filter-log-events", "--log-group-name", "/aws/lambda/gtm-ingest", "--region",
                          "us-east-1", "--start-time", str(start_ms), "--end-time", str(end_ms), "--filter-pattern",
                          f'"{needle}"', "--query", "events[].[timestamp,message]", "--output", "json"],
                         capture_output=True, text=True).stdout
    return [time.strftime("%Y-%m-%d %H:%M:%S", time.gmtime(t / 1000)) + " UTC  " + m.strip()
            for t, m in json.loads(out or "[]")]


rows = sl._request("GET", f"/campaigns/{DEV}/leads", params={"limit": 100, "offset": 0})
rows = rows if isinstance(rows, list) else (rows or {}).get("data") or []
by_email = {(r.get("lead") or r).get("email"): r for r in rows}
camp = sl._request("GET", f"/campaigns/{DEV}") or {}
batch = sorted((r.get("lead") or r).get("email") for r in rows if str(r.get("created_at")) < "2026-11-13T15:00:00")
print(f"Test batch: campaign {camp.get('name')} ({DEV}); the 10-recipient batch = {len(batch)} leads added before 15:00 UTC on 13 Nov; "
      f"{len(rows) - len(batch)} more lead added later")
print(f"  in the batch: luka@naironteam.com {'luka@naironteam.com' in batch}, luka.eric@naironteam.com {'luka.eric@naironteam.com' in batch}, "
      f"luka@naironhq.com {'luka@naironhq.com' in batch}")
for label, email, expect, marker in CASES:
    row = by_email[email]
    lead = row.get("lead") or row
    items = history_items(sl, DEV, str(lead["id"]))
    sent = next(i for i in items if str(i.get("type")).upper() == "SENT")
    reply = next(i for i in items if str(i.get("type")).upper() == "REPLY" and marker in (i.get("email_body") or ""))
    words = re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", reply.get("email_body") or "")).strip()
    at = datetime.datetime.fromisoformat(str(reply["time"]).replace("Z", "+00:00"))
    lines = [x for x in lambda_lines(int(at.timestamp() * 1000), int(at.timestamp() * 1000) + 3 * 3600_000,
                                     f"reply from {email}") if expect in x] or \
        lambda_lines(int(at.timestamp() * 1000), int(at.timestamp() * 1000) + 3 * 3600_000, f"reply from {email}")
    msgs = cards_between(at.timestamp(), at.timestamp() + 3 * 3600)   # cards posted after this reply was sent
    mine = [m for m in msgs if marker in json.dumps(m)]
    print(f"\n{label} · test recipient {email} · company row: {lead.get('company_name')}")
    print(f"  1 Smartlead: opener SENT {str(sent['time'])[:19]} from {sent.get('from')}; REPLY {str(reply['time'])[:19]}: \"{words[:90]}\"")
    print(f"  2 prod Lambda log: {lines[0] if lines else 'NO LINE FOUND'}")
    print(f"    expected verdict '{expect}': {'YES' if lines and expect in lines[0] else 'NO'}")
    if mine:
        m = mine[0]
        header = next((b["text"]["text"] for b in m.get("blocks", []) if b.get("type") == "header"), "")
        print(f"  3 #alerts: {len(mine)} card · ts {m['ts']} ({time.strftime('%Y-%m-%d %H:%M:%S', time.gmtime(float(m['ts'])))} UTC) · header {header!r} · names this recipient: {email in json.dumps(m)} · campaign riverwell/dev-sellers on it: {'riverwell/dev-sellers' in json.dumps(m)}")
    else:
        print(f"  3 #alerts: 0 cards carry this reply's text ({marker}); {len(msgs)} messages read in the 3 hours after it")

print("\nReal-data guards")
gs = os.path.expanduser("~/bin/gsheets")
real = set()
for tab in ("Freight brokers and 3PLs", "Manufacturers and distributors", "Engineering firms", "Contractors and trades",
            "Game studios"):
    v = json.loads(subprocess.run([gs, "get", "1p1tCFwqojjm65iXwfYavt4dthLxMkjrm045JZ45uT3s", f"'{tab}'!A1:R1100"],
                                  capture_output=True, text=True).stdout)
    v = v.get("values", v) if isinstance(v, dict) else v
    ie = v[0].index("Email")
    real |= {r[ie].strip().lower() for r in v[1:] if len(r) > ie and r[ie].strip()}
for name, cid in (("riverwell/sellers", "4439097"), ("riverwell/sellers-me", "4538171"), ("riverwell/dev-sellers", DEV)):
    stats = (sl._request("GET", f"/campaigns/{cid}/statistics", params={"limit": 100, "offset": 0}) or {}).get("data") or []
    leads = sl._request("GET", f"/campaigns/{cid}/leads", params={"limit": 100, "offset": 0})
    leads = leads if isinstance(leads, list) else (leads or {}).get("data") or []
    everyone = {(s.get("lead_email") or "").lower() for s in stats} | {((l.get("lead") or l).get("email") or "").lower() for l in leads}
    print(f"  {name:22} status {(sl._request('GET', f'/campaigns/{cid}') or {}).get('status'):8} leads {len(leads):2} · "
          f"emails sent {len(stats):2} · addresses that are real sellers in Mahan's lists: {len(everyone & real)} of {len(real)}")
v = json.loads(subprocess.run([gs, "get", "1YV4A6QoPDkMNDP6qeIdMiZg1OFOAi1cMIlIQOn1srg4", "Contacts!A1:A200"],
                              capture_output=True, text=True).stdout)
v = v.get("values", v) if isinstance(v, dict) else v
print(f"  Sell-side Contacts tab: {len(v) - 1} data row ({', '.join(r[0] for r in v[1:])}); at kickoff: 1 (SEED-S); rows added: {len(v) - 2}")
