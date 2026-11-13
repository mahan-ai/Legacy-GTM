"""Read-only: what Smartlead has sent and received for every lead in
riverwell/dev-sellers (loop items 6 and 7).

  python3 loops/riverwell-sellers-v1/dev_history.py [--show EMAIL]
"""
import re, sys, html
from tools.ingest import provider
from tools.riverwell.outreach import history_items

def text_of(body):
    t = re.sub(r"(?i)<br\s*/?>|</p>|</tr>|</td>", "\n", body or "")
    t = html.unescape(re.sub(r"<[^>]+>", "", t))
    return "\n".join(line.strip() for line in t.splitlines() if line.strip())

sl = provider.get(dry_run=True, name="smartlead")
cid = next(c.id for c in sl.campaigns() if c.name == "riverwell/dev-sellers")
resp = sl._request("GET", f"/campaigns/{cid}/leads", params={"limit": 100, "offset": 0})
rows = resp if isinstance(resp, list) else (resp or {}).get("data") or []
show = sys.argv[sys.argv.index("--show") + 1] if "--show" in sys.argv else None
sent_n = reply_n = 0
for row in rows:
    lead = row.get("lead") or row
    items = history_items(sl, cid, str(lead.get("id")))
    sent = [i for i in items if str(i.get("type")).upper() == "SENT"]
    replies = [i for i in items if str(i.get("type")).upper() == "REPLY"]
    sent_n += bool(sent); reply_n += bool(replies)
    print(f"{lead.get('email'):32} status {row.get('status'):11} sent {len(sent)} "
          f"{[(str(i.get('time'))[:19], i.get('from')) for i in sent]} replies {[str(i.get('time'))[:19] for i in replies]}")
    if show and lead.get("email") == show:
        for i in items:
            body = i.get("email_body") or ""
            print(f"--- {i.get('type')} {i.get('time')} from {i.get('from')} to {i.get('to')} · subject {i.get('subject')!r}")
            print(f"    html tags in body: <table> {body.count('<table')}, <img> {body.count('<img')}, "
                  f"escaped '&lt;table' {body.count('&lt;table')}, images from {sorted(set(re.findall(r'src=\"(https://[^/\"]+)', body)))}")
            print(text_of(body))
print(f"{len(rows)} leads · {sent_n} with an email sent · {reply_n} with a reply")
