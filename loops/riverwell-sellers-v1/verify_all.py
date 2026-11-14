"""The coordinator's own verification of all 7 loop items, read-only, in one run.

  set -a && . ./.env && set +a
  PYTHONPATH=. python3 loops/riverwell-sellers-v1/verify_all.py

Each item's check from LOOP.md is run against the live systems and the saved
batch reports. Prints one PASS/FAIL line per item with the numbers it read.
Nothing is written anywhere except the tools' own read-back report files.
"""
import collections, datetime, json, os, re, subprocess, sys, time, urllib.parse, urllib.request

from tools.ingest import provider
from tools.riverwell import redirects, sellers_setup
from tools.riverwell.outreach import history_items

HERE = os.path.dirname(os.path.abspath(__file__))
RUNS = os.path.join(os.path.dirname(os.path.dirname(HERE)), "tools", "riverwell", "runs")
SHA = "397c97879a6d469e49ff7d7891c2db024c6d7a27"
CHANNEL, DEV = "C0C3ZNSAL91", "4538174"
BATCH = "2026-11-13-141415"
TEST = re.compile(r"^(luka\+rw-test-\d+@naironai\.com|[a-z.]+@nairon(team|hq)\.com)$")
sl = provider.get(dry_run=True, name="smartlead")
results = []


def item(n, ok, facts):
    results.append(ok)
    print(f"ITEM {n} {'PASS' if ok else 'FAIL'} · {facts}")


def sh(*cmd):
    return subprocess.run(cmd, capture_output=True, text=True).stdout


def slack_between(start, end):
    out, cursor = [], None
    while True:
        q = {"channel": CHANNEL, "oldest": f"{start:.6f}", "latest": f"{end:.6f}", "inclusive": "true", "limit": 100}
        if cursor:
            q["cursor"] = cursor
        req = urllib.request.Request("https://slack.com/api/conversations.history?" + urllib.parse.urlencode(q),
                                     headers={"Authorization": f"Bearer {os.environ['SLACK_BOT_TOKEN']}"})
        page = json.loads(urllib.request.urlopen(req, timeout=30).read())
        out += page.get("messages", [])
        cursor = (page.get("response_metadata") or {}).get("next_cursor")
        if not cursor:
            return out


def leads_of(cid):
    rows = sl._request("GET", f"/campaigns/{cid}/leads", params={"limit": 100, "offset": 0})
    return rows if isinstance(rows, list) else (rows or {}).get("data") or []


# 1 ──────────────────────────────────────────────────────────────────────
state = sellers_setup.readback(sl)
paused = [r["status"] for r in state["nairon"]]
camps = {c["name"]: c for c in state["campaigns"]}
us, me = camps["riverwell/sellers"], camps["riverwell/sellers-me"]
ok1 = (us["mailboxes"] == 48 and me["mailboxes"] == 48 and paused == ["PAUSED"] * 6 and all(c["status"] == "DRAFTED" and not c["leads"] and c["matches_setup"]
                                         and c["daily_limits"] == [20] for c in (us, me))
       and us["schedule"]["timezone"] == "America/Chicago" and me["schedule"]["timezone"] == "Asia/Dubai"
       and us["schedule"]["days_of_the_week"] == list(range(7)) and [s[0] for s in us["sequence"]] == [0, 3]
       and [s[0] for s in me["sequence"]] == [0, 3])
item(1, ok1, f"Nairon's 6: {collections.Counter(paused)['PAUSED']} PAUSED · sellers {us['status']}, {us['leads'] or 0} leads, "
              f"{us['schedule']['timezone']} {us['schedule']['start_hour']}-{us['schedule']['end_hour']} · sellers-me {me['status']}, "
              f"{me['leads'] or 0} leads, {me['schedule']['timezone']} {me['schedule']['start_hour']}-{me['schedule']['end_hour']} · "
              f"every day · steps on day {[s[0] for s in us['sequence']]} · {us['mailboxes']} mailboxes at {us['daily_limits']} a day "
              f"(LOOP.md item 1 as amended by Luka 2026-11-14: 48)")

# 2 ──────────────────────────────────────────────────────────────────────
hosts = redirects.check()
now_dns = []
for d in redirects.DOMAINS:
    now_dns.append(f"## {d}")
    for label, name, kind in (("MX:", d, "MX"), ("TXT:", d, "TXT"), ("DMARC:", f"_dmarc.{d}", "TXT"),
                              ("DKIM google:", f"google._domainkey.{d}", "TXT")):
        now_dns.append(label)
        now_dns += sorted(x for x in sh("dig", "+short", "+time=4", "+tries=2", kind, name).splitlines() if x)
before = [x for x in open(os.path.join(HERE, "evidence", "dns-before.txt")).read().splitlines() if x]
same = sorted(before) == sorted(now_dns)
item(2, all(h["ok"] for h in hosts) and same,
     f"{sum(h['ok'] for h in hosts)} of {len(hosts)} hosts on {len(redirects.DOMAINS)} domains answer 301 -> {redirects.TARGET} · "
     f"MX/SPF/DMARC/DKIM now vs evidence/dns-before.txt: {'identical' if same else 'DIFFERENT'} ({len(now_dns)} lines)")

# 3 ──────────────────────────────────────────────────────────────────────
commit = sh("aws", "lambda", "get-function-configuration", "--function-name", "gtm-ingest", "--region", "us-east-1",
            "--query", "Environment.Variables.GTM_COMMIT", "--output", "text").strip()
synth = slack_between(1794578960.0, 1794578990.0)
card = [m for m in synth if m["ts"] == "1794578967.279589"]
header = next((b["text"]["text"] for m in card for b in m.get("blocks", []) if b.get("type") == "header"), "")
ooo = [m for m in synth if "rwtest-prod-ooo-20261113-140935" in json.dumps(m)]
selftest = sh(sys.executable, "-m", "tools.ingest.events", "--selftest")
ok3 = commit == SHA and header == "Riverwell reply" and not ooo and "all checks passed" in selftest
item(3, ok3, f"prod gtm-ingest runs {commit} · synthetic human reply: card ts 1794578967.279589, header {header!r} · "
              f"synthetic out-of-office: {len(ooo)} messages · events selftest: {selftest.count('  PASS')} PASS, "
              f"{'all checks passed' if 'all checks passed' in selftest else 'NOT all passed'}")

# 4 ──────────────────────────────────────────────────────────────────────
tests = sh(sys.executable, "-m", "tools.riverwell.test_sellers")
build = json.load(open(os.path.join(RUNS, f"{BATCH}-sellers-build-dry.json")))
rows = [r for r in build["report"]["rows"] if r["status"] == "built"]
per = collections.Counter(r["project"] for r in rows)
dom = collections.Counter(r["domain"] for r in rows)
noemail = sum(1 for r in rows if "@" not in (r.get("real_email") or ""))
flagged = build["report"]["summary"]["built_flagged"]
ok4 = ("all checks passed" in tests and len(rows) == 300 and set(per.values()) == {60} and len(per) == 5 and not noemail
       and not flagged and max(dom.values()) == 1 and build["applied"] is False and build["balanced"])
item(4, ok4, f"builder tests: {tests.count('  PASS')} PASS, {'all checks passed' if 'all checks passed' in tests else 'NOT all passed'} · "
              f"dry build {BATCH}: {len(rows)} rows, {dict(per.most_common()) and sorted(per.values())} per project · without email {noemail} · "
              f"flagged {flagged} · most executives at one company {max(dom.values())} · written to a sheet: {build['applied']}")

# 5 ──────────────────────────────────────────────────────────────────────
chk = json.load(open(os.path.join(RUNS, f"{BATCH}-sellers-check.json")))["report"]["rows"]
res = collections.Counter(r["check"]["result"] for r in chk)
held = [r for r in chk if r["check"]["result"] == "held"]
reasoned = sum(1 for r in held if r["check"]["agent"].startswith("fail:") and len(r["check"]["agent"]) > 12)
ok5 = res["pass"] + res["held"] == 300 and not res["unchecked"] and reasoned == len(held) and res["held"] > 0
item(5, ok5, f"checker agents on {BATCH}: {len(chk)} read · pass {res['pass']} · held {res['held']} · unchecked {res['unchecked']} · "
              f"held rows carrying a reason {reasoned} of {len(held)} · a held row cannot be sent (send takes result == pass only)")

# 6 ──────────────────────────────────────────────────────────────────────
dev = leads_of(DEV)
emails = sorted((r.get("lead") or r).get("email") for r in dev)
stats = (sl._request("GET", f"/campaigns/{DEV}/statistics", params={"limit": 100, "offset": 0}) or {}).get("data") or []
senders = sorted({a.get("from_email") for a in sl._request("GET", f"/campaigns/{DEV}/email-accounts") or []})
lid = sl._resolve_lead_id("luka.eric@naironteam.com")
opener = next(i for i in history_items(sl, DEV, lid) if str(i.get("type")).upper() == "SENT")
body = opener.get("email_body") or ""
has = {"range $280K to $650K": "$280K to $650K" in body, "their size (147 people)": "147 people" in body,
       "signature as HTML": "<table" in body and "&lt;table" not in body and "riverwelldata.com/email/" in body,
       "Luka Erić, Managing Director": "Managing Director" in body}
gaps, pushed = [], []       # never replied: due 3 days after the opener; out-of-office: moved to the return date
for r in dev:
    if r.get("status") != "INPROGRESS":
        continue
    mp = r.get("campaign_lead_map_id")
    det = (sl._request("GET", f"/leads/{mp}/sequence-details") or {}).get("data") or []
    box = ((sl._request("GET", f"/master-inbox/{mp}") or {}).get("data") or [{}])[0]
    nxt = box.get("lead_next_timestamp_to_send")
    sent = next((d.get("sent_time") for d in det if d.get("status") == "SENT"), None)
    drafted = any(d.get("status") == "DRAFTED" for d in det)
    f = lambda t: datetime.datetime.fromisoformat(t.replace("Z", "+00:00"))
    if box.get("is_ooo_automated_push_lead"):
        pushed.append(f"{(r.get('lead') or r).get('email')} -> {str(nxt)[:10]}")
    else:
        gaps.append(round((f(nxt) - f(sent)).total_seconds() / 86400, 2) if sent and nxt and drafted else None)
ok6 = (len(dev) == 11 and all(TEST.match(e) for e in emails) and len(stats) == len(dev) and all(has.values()) and len(senders) == 2
       and gaps and all(g == 3.0 for g in gaps))
item(6, ok6, f"riverwell/dev-sellers on {len(senders)} mailboxes: {len(dev)} test recipients, {len(stats)} openers sent, every address a "
              f"test address: {all(TEST.match(e) for e in emails)} (LOOP.md item 6 as amended by Luka 2026-11-14: 11) · opener to "
              f"luka.eric@naironteam.com, subject {opener.get('subject')!r}: " + ", ".join(f"{k} {'yes' if v else 'NO'}" for k, v in has.items())
              + f" · follow-up queued {gaps} days after the opener on the {len(gaps)} leads that never replied"
              + (f" · out-of-office lead's follow-up moved by Smartlead to its return date: {pushed}" if pushed else ""))

# 7 ──────────────────────────────────────────────────────────────────────
out7 = sh(sys.executable, os.path.join(HERE, "verify_item7.py"))
human_ok = "alerted, slack_sent=True': YES" in out7 and "1 card · ts 1794587562.523229" in out7
auto_ok = out7.count("auto_reply, no alert': YES") == 2 and out7.count("0 cards carry this reply's text") == 2
guards = re.findall(r"real sellers in Mahan's lists: (\d+) of", out7)
added = re.search(r"rows added: (-?\d+)", out7)
ok7 = human_ok and auto_ok and guards == ["0", "0", "0"] and added and added.group(1) == "0"
real = {c: len(leads_of(c)) for c in ("4439097", "4538171")}
item(7, ok7 and not any(real.values()),
     f"same test batch · human reply (luka@naironteam.com): prod log 'alerted, slack_sent=True' and card ts 1794587562.523229: {human_ok} · "
     f"auto-replies (luka.eric@naironteam.com in the batch, luka@naironhq.com added later): prod log 'auto_reply, no alert' and 0 cards for both: {auto_ok} · real sellers among any lead or recipient "
     f"{guards} · leads in riverwell/sellers and -me {list(real.values())} · Contacts rows added {added.group(1) if added else '?'}")

print(f"\n{sum(results)} of {len(results)} items PASS · checked {time.strftime('%Y-%m-%d %H:%M:%S', time.gmtime())} UTC by the coordinator")
sys.exit(0 if all(results) else 1)
