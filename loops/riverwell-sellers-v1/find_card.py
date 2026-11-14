"""Read-only: find a card in #alerts by a marker string (loop item 7).

  python3 loops/riverwell-sellers-v1/find_card.py MARKER [--wait MINUTES] [--channel ID]
Prints the card's Slack ts, header and fields, or says none carries the marker.
"""
import json, os, sys, time, urllib.parse, urllib.request

def history(channel, token, oldest):
    q = urllib.parse.urlencode({"channel": channel, "limit": 30})   # newest 30; `oldest` once returned nothing
    req = urllib.request.Request("https://slack.com/api/conversations.history?" + q,
                                 headers={"Authorization": f"Bearer {token}"})
    with urllib.request.urlopen(req, timeout=20) as r:
        return json.loads(r.read())

marker = sys.argv[1]
wait = float(sys.argv[sys.argv.index("--wait") + 1]) if "--wait" in sys.argv else 0
channel = sys.argv[sys.argv.index("--channel") + 1] if "--channel" in sys.argv else "C0C3ZNSAL91"
token = os.environ["SLACK_BOT_TOKEN"]
oldest = str(time.time() - 3 * 3600)
deadline = time.time() + wait * 60
while True:
    try:
        h = history(channel, token, oldest)
    except Exception as e:                      # a cut-short read: try again on the next pass
        h = {"ok": True, "messages": [], "_error": type(e).__name__}
    if not h.get("ok"):
        sys.exit(f"slack: {h.get('error')}")
    hits = [m for m in h.get("messages", []) if marker in json.dumps(m)]
    if hits or time.time() >= deadline:
        break
    time.sleep(20)
if not hits:
    print(f"no message in {channel} carries {marker!r} ({len(h.get('messages', []))} messages read, "
          f"{time.strftime('%H:%M:%S', time.gmtime())} UTC)")
    sys.exit(1)
for m in hits:
    header = next((b["text"]["text"] for b in m.get("blocks", []) if b.get("type") == "header"), "")
    fields = [f["text"].replace("\n", ": ") for b in m.get("blocks", []) if b.get("type") == "section"
              for f in b.get("fields", [])]
    words = next((b["text"]["text"] for b in m.get("blocks", []) if b.get("type") == "section" and "text" in b), "")
    print(f"card ts {m['ts']} ({time.strftime('%H:%M:%S', time.gmtime(float(m['ts'])))} UTC) in {channel} · header {header!r}")
    for f in fields:
        print("   " + f[:150])
    print("   " + words[:260])
print(f"{len(hits)} card(s) carry {marker!r}")
