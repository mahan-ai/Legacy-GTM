"""
Tests for `deliverability.py` — fixtures only, from
`tools/ingest/fixtures/deliverability/` (captured from the live Smartlead,
InboxKit MCP and `dig` shapes on 2026-09-29, domains and recipients
anonymised). No test reaches a network: Smartlead is a fake built on the
real `smartlead.to_account` / `assemble_campaign` / `analytics_row`, InboxKit
is the REAL `InboxKitMCP` over a fake transport that serves SSE, and DNS is a
fake resolver reading `dns_answers.json`.

Harness shape copied from `test_inboxkit_export.py`: a module-level
`check(label, got, want)` collecting into `FAILURES`, a `TESTS` tuple, and
`main()` returning 1 if anything failed.

    python3 -m tools.ingest.test_deliverability
"""
from __future__ import annotations

import contextlib
import io
import json
import os
import re
import tempfile
import urllib.error
from datetime import date

from . import deliverability as dv
from .reasons import DELIV_FLAGS, DELIV_REASONS, DELIV_STAGES
from .smartlead import analytics_row, assemble_campaign, enrich_warmup, to_account

FAILURES: list[str] = []
CHECKS = [0]
FIXTURES = os.path.join(os.path.dirname(os.path.abspath(__file__)), "fixtures", "deliverability")
TODAY = date(2026, 9, 29)
WINDOW = ["2026-09-22", "2026-09-23", "2026-09-24", "2026-09-25", "2026-09-26", "2026-09-27", "2026-09-28"]


def check(label: str, got, want) -> None:
    CHECKS[0] += 1
    if got != want:
        FAILURES.append(f"{label}\n     got  {got!r}\n     want {want!r}")


def _fixture(name: str):
    with open(os.path.join(FIXTURES, name)) as f:
        return json.load(f) if name.endswith(".json") else f.read()


CFG = dv.load_config()


# ══════════════════════════════════════════════════════════════ fakes

class _FakeSmartlead:
    """Only the three READ methods the collector calls."""

    def __init__(self, accounts=None, campaigns=None, analytics=None):
        self._accounts = accounts if accounts is not None else _fixture("smartlead_accounts.json")
        self._campaigns = campaigns if campaigns is not None else _fixture("smartlead_campaigns.json")
        self._analytics = analytics if analytics is not None else _fixture("smartlead_analytics.json")

    def accounts(self, *, warmup_stats=True):
        out = {}
        for item in self._accounts:
            acct = to_account(item["raw"], enrich_warmup(item["raw"], item["warmup_stats"], today=TODAY))
            out[acct.email] = acct
        return out

    def campaigns(self):
        return [assemble_campaign(row, [], []) for row in self._campaigns]

    def analytics(self):
        rows = []
        for camp in self.campaigns():
            raw = self._analytics.get(str(camp.id))
            if raw is not None:
                rows.append(analytics_row(camp, raw))
        return rows


class _FakeTransport:
    """Speaks InboxKit's MCP over SSE from `inboxkit_responses.json`.
    `fail` maps (tool, uid-or-action) -> how many attempts raise first."""

    def __init__(self, responses=None, fail=None):
        self.responses = responses or _fixture("inboxkit_responses.json")
        self.fail = dict(fail or {})
        self.sent: list[tuple[dict, str | None]] = []

    def _sse(self, obj) -> str:
        return "event: message\ndata: " + json.dumps(obj) + "\n\n"

    def __call__(self, body, session_id):
        self.sent.append((body, session_id))
        method = body.get("method")
        if method == "initialize":
            return ({"Content-Type": "text/event-stream", "mcp-session-id": "sess-1"},
                    self._sse({"result": {"protocolVersion": dv.MCP_PROTOCOL}, "jsonrpc": "2.0", "id": body["id"]}))
        if method == "notifications/initialized":
            return {"content-type": "text/event-stream"}, ""
        name, args = body["params"]["name"], body["params"]["arguments"]
        key = (name, args.get("uid") or args.get("action"))
        if self.fail.get(key, 0) > 0:
            self.fail[key] -= 1
            raise urllib.error.URLError("The read operation timed out")
        if name == "get_mailbox_insights":
            payload = self.responses[args["action"]][args["uid"]]
        elif name in ("list_inboxes", "get_mailboxes_health"):
            payload = self.responses[name][str(args.get("page", 1))]
        else:
            payload = self.responses[name]
        text = json.dumps(payload)
        return ({"content-type": "text/event-stream"},
                self._sse({"result": {"content": [{"type": "text", "text": text}]}, "jsonrpc": "2.0", "id": body["id"]}))


class _FakeResolver:
    def __init__(self, overrides=None, https=None):
        data = _fixture("dns_answers.json")
        self.queries = dict(data["queries"])
        self.queries.update(overrides or {})
        self.https_map = dict(data["https"])
        self.https_map.update(https or {})
        self.asked: list[str] = []

    def query(self, name, rtype):
        self.asked.append(f"{name} {rtype}")
        return self.queries.get(f"{name} {rtype}", {"ok": True, "lines": []})

    def https(self, domain):
        return self.https_map.get(domain, {"ok": False, "status": None, "location": ""})


def _mcp(fail=None):
    return dv.InboxKitMCP("test-key", "ws-test", transport=_FakeTransport(fail=fail), sleep=lambda s: None)


def _domain(domain, *, brand=False, platform="google", overrides=None, https=None,
            dbl_verified=True, surbl_verified=True):
    resolver = _FakeResolver(overrides=overrides, https=https)
    facts = dv.collect_domain(domain, resolver, brand=brand, platform=platform)
    return dv.judge_domain(facts, CFG, dbl_verified=dbl_verified, surbl_verified=surbl_verified)


def _reasons(row, key="stops"):
    return [x["reason"] for x in row[key]]


def _run(tmp, *, smartlead=None, inboxkit=None, resolver=None, previous=True, **kw):
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf), contextlib.redirect_stderr(io.StringIO()):
        code, report, md = dv.collect(
            smartlead=smartlead or _FakeSmartlead(), inboxkit=inboxkit or _mcp(),
            resolver=resolver or _FakeResolver(), cfg=CFG, today=TODAY, days=7,
            bounce_sample=50, label=kw.pop("label", "deliverability-test"), directory=tmp,
            previous_directory=os.path.join(FIXTURES, "previous") if previous else tmp,
            started="2026-09-29T08:00:00Z", **kw)
    return code, report, md, buf.getvalue()


def _stage(report, name):
    for st in report["stages"]:
        if st["name"] == name:
            return st
    return None


# ══════════════════════════════════════════════════════════════ vocabulary + config

def test_vocabulary_shape():
    shape = re.compile(r"^deliv:[a-z0-9_]+$")
    check("vocabulary: stage keys", (set(DELIV_REASONS), set(DELIV_FLAGS)), (set(DELIV_STAGES), set(DELIV_STAGES)))
    codes = [c for s in DELIV_REASONS.values() for c in s] + [c for s in DELIV_FLAGS.values() for c in s]
    check("vocabulary: every code is deliv:-prefixed", [c for c in codes if not shape.match(c)], [])
    stops = [c for s in DELIV_REASONS.values() for c in s]
    flags = [c for s in DELIV_FLAGS.values() for c in s]
    check("vocabulary: stop codes unique across stages", len(stops), len(set(stops)))
    check("vocabulary: flag codes unique across stages", len(flags), len(set(flags)))
    check("vocabulary: precedence tuples cover exactly each stage's stops",
          (set(dv.DOMAIN_PRECEDENCE), set(dv.MAILBOX_PRECEDENCE), set(dv.CAMPAIGN_PRECEDENCE)),
          (DELIV_REASONS["domains"], DELIV_REASONS["mailboxes"], DELIV_REASONS["campaigns"]))


def test_config_block():
    check("config: thresholds come from fleet_config.json",
          (CFG["mailbox_hard_bounce_pct"], CFG["warmup_reputation_min"], CFG["window_days"]),
          ({"amber": 3, "red": 8}, {"amber": 97, "red": 95}, 7))
    with tempfile.TemporaryDirectory() as d:
        p = os.path.join(d, "fleet_config.json")
        with open(p, "w") as f:
            json.dump({"warmup": {}}, f)
        try:
            dv.load_config(p)
            raised = False
        except ValueError:
            raised = True
    check("config: a missing deliverability block raises, never defaults", raised, True)


# ══════════════════════════════════════════════════════════════ DNS

def test_dns_parsing():
    lines = ['"v=DKIM1; k=rsa; p=AAA" "BBB"', "selector1-x._domainkey.tenant.", '"v=spf1 -all"']
    check("txt_records joins split chunks and drops CNAME hops",
          dv.txt_records(lines), ["v=DKIM1; k=rsa; p=AAABBB", "v=spf1 -all"])
    check("tag_value reads the DMARC policy",
          dv.tag_value("v=DMARC1; p=quarantine; rua=mailto:x@y", "p"), "quarantine")


def test_domain_verdicts():
    g = _domain("naironalpha.com", platform="google")
    check("google fleet domain clean -> green, no stops", (g["verdict"], _reasons(g), g["dkim"][:6]), ("green", [], "google"))
    m = _domain("naironbeta.com", platform="microsoft")
    check("microsoft fleet domain clean -> green (selector1+2)", (m["verdict"], m["dkim"]), ("green", "selector1+selector2"))
    two_spf = _domain("naironalpha.com", overrides={"naironalpha.com TXT": {"ok": True, "lines": [
        '"v=spf1 include:_spf.google.com ~all"', '"v=spf1 include:other.example -all"']}})
    check("two v=spf1 records -> spf_multiple", _reasons(two_spf), ["deliv:spf_multiple"])
    no_spf = _domain("naironalpha.com", overrides={"naironalpha.com TXT": {"ok": True, "lines": ['"google-site-verification=abc"']}})
    check("no v=spf1 record -> spf_missing", _reasons(no_spf), ["deliv:spf_missing"])
    short = _domain("naironalpha.com", overrides={"google._domainkey.naironalpha.com TXT": {
        "ok": True, "lines": ['"v=DKIM1; k=rsa; p=' + "A" * 216 + '"']}})
    check("1024-bit google DKIM key -> dkim_missing", _reasons(short), ["deliv:dkim_missing"])
    no_sel2 = _domain("naironbeta.com", platform="microsoft",
                      overrides={"selector2._domainkey.naironbeta.com CNAME": {"ok": True, "lines": []}})
    check("microsoft without selector2 CNAME -> dkim_missing", _reasons(no_sel2), ["deliv:dkim_missing"])
    drift = _domain("naironalpha.com", overrides={"_dmarc.naironalpha.com TXT": {"ok": True, "lines": ['"v=DMARC1; p=quarantine"']}})
    check("fleet p=quarantine vs expected none -> dmarc_policy_drift", _reasons(drift), ["deliv:dmarc_policy_drift"])
    twodmarc = _domain("naironalpha.com", overrides={"_dmarc.naironalpha.com TXT": {"ok": True, "lines": [
        '"v=DMARC1; p=none"', '"v=DMARC1; p=reject"']}})
    check("two DMARC records -> dmarc_multiple", _reasons(twodmarc), ["deliv:dmarc_multiple"])
    wrong_mx = _domain("naironalpha.com", overrides={"naironalpha.com MX": {"ok": True, "lines": ["0 x.mail.protection.outlook.com."]}})
    check("google domain with an outlook MX -> mx_wrong", _reasons(wrong_mx), ["deliv:mx_wrong"])
    redirect = _domain("naironalpha.com", https={"naironalpha.com": {"ok": True, "status": 302, "location": "https://naironai.com/"}},
                       overrides={"naironalpha.com NS": {"ok": True, "lines": ["ns1.registrar.example."]}})
    check("302 redirect + foreign NS -> redirect_broken then ns_not_cloudflare",
          _reasons(redirect), ["deliv:redirect_broken", "deliv:ns_not_cloudflare"])
    timeout = _domain("naironalpha.com", overrides={"naironalpha.com TXT": {"ok": False, "lines": [], "error": "timed out"}})
    check("a TXT lookup that never answers -> dns_lookup_failed, NOT spf_missing",
          (_reasons(timeout), timeout["spf"]), (["deliv:dns_lookup_failed"], "lookup failed"))
    listed = _domain("naironalpha.com", overrides={
        "naironalpha.com.dbl.spamhaus.org A": {"ok": True, "lines": ["127.0.1.2"]},
        "naironalpha.com TXT": {"ok": True, "lines": []}})
    check("stops ordered by precedence: a listing outranks a missing SPF",
          _reasons(listed), ["deliv:dbl_listed", "deliv:spf_missing"])


def test_brand_domain_leniency():
    brand = _domain("naironai.com", brand=True, platform="")
    check("brand: DKIM missing is a flag, not a stop",
          (_reasons(brand), _reasons(brand, "flags"), brand["verdict"]),
          ([], ["deliv:brand_dkim_missing"], "amber"))
    check("brand: platform read from MX; redirect/NS not checked",
          (brand["platform"], brand["redirect"], brand["ns"]), ("google", "n/a (brand)", "n/a (brand)"))
    strict = _domain("naironai.com", brand=True, platform="",
                     overrides={"_dmarc.naironai.com TXT": {"ok": True, "lines": ['"v=DMARC1; p=reject"']}})
    check("brand: any DMARC policy is fine", _reasons(strict), [])


def test_blocklist_interpretation():
    check("DBL: no answer clean, 127.0.1.x listed, 127.255.255.254 unverified",
          [dv.classify_dbl([]), dv.classify_dbl(["127.0.1.2"]), dv.classify_dbl(["127.255.255.254"])],
          ["clean", "listed", "unverified"])
    check("SURBL: 127.0.0.1 unverified (blocked resolver), 127.0.0.2 listed, none clean",
          [dv.classify_surbl(["127.0.0.1"]), dv.classify_surbl(["127.0.0.2"]), dv.classify_surbl([])],
          ["unverified", "listed", "clean"])
    check("controls: DBL wants 127.0.1.2, SURBL wants 127.0.0.x with x != 1",
          [dv.dbl_control_ok(["127.0.1.2"]), dv.dbl_control_ok(["127.255.255.254"]),
           dv.surbl_control_ok(["127.0.0.254"]), dv.surbl_control_ok(["127.0.0.1"])],
          [True, False, True, False])
    refused = _domain("naironalpha.com", overrides={
        "naironalpha.com.dbl.spamhaus.org A": {"ok": True, "lines": ["127.255.255.254"]}})
    check("DBL 127.255.255.x on a domain -> unverified flag, NOT listed",
          (refused["dbl"], _reasons(refused), _reasons(refused, "flags")),
          ("unverified", [], ["deliv:blocklist_unverified"]))
    unverified = _domain("naironalpha.com", dbl_verified=False, surbl_verified=False)
    check("failed controls -> a clean domain reads unverified, never clean",
          (unverified["dbl"], unverified["surbl"], unverified["verdict"]), ("unverified", "unverified", "amber"))
    controls = dv.run_controls(_FakeResolver(overrides={
        "dbltest.com.dbl.spamhaus.org A": {"ok": True, "lines": ["127.255.255.254"]}}))
    check("run_controls: a refused DBL control is not ok, SURBL still is",
          (controls["dbl"]["ok"], controls["surbl"]["ok"]), (False, True))


def test_dig_resolver_retries():
    calls = []

    class P:
        def __init__(self, rc, out):
            self.returncode, self.stdout = rc, out

    def runner(cmd, **kw):
        calls.append(cmd)
        if len(calls) < 3:
            return P(9, ";; connection timed out; no servers could be reached\n")
        return P(0, "1 smtp.google.com.\n")

    r = dv.DigResolver(sleep=lambda s: None, runner=runner)
    check("dig: timeouts are retried and never read as an empty answer",
          (r.query("naironalpha.com", "MX"), len(calls)), ({"ok": True, "lines": ["1 smtp.google.com."]}, 3))
    dead = dv.DigResolver(sleep=lambda s: None, runner=lambda cmd, **kw: P(9, ";; connection timed out\n"))
    check("dig: a lookup that never answers is ok=False", dead.query("x.example", "TXT")["ok"], False)


# ══════════════════════════════════════════════════════════════ bands + windows

def test_bands():
    hb = CFG["mailbox_hard_bounce_pct"]
    check("band_high: above red red, above amber amber, at amber nothing, None nothing",
          [dv.band_high(9, hb), dv.band_high(5, hb), dv.band_high(3, hb), dv.band_high(None, hb)],
          ["red", "amber", None, None])
    rep = CFG["warmup_reputation_min"]
    check("band_low: below red red, below amber amber, at amber nothing",
          [dv.band_low(94, rep), dv.band_low(96, rep), dv.band_low(97, rep)], ["red", "amber", None])


def test_spam_save_window():
    check("window: the last 7 complete UTC dates, today excluded", dv.window_dates(TODAY, 7), WINDOW)
    rows = [{"date": "2026-09-21", "sent_count": 10, "save_from_spam_count": 9},
            {"date": "2026-09-24", "sent_count": 20, "save_from_spam_count": 1},
            {"date": "2026-09-25", "sent_count": 20, "save_from_spam_count": 2},
            {"date": "2026-09-29", "sent_count": 9, "save_from_spam_count": 4}]
    sent, saves, by_date = dv.spam_save_window(rows, WINDOW)
    check("spam-save window sums only window dates", (sent, saves, sorted(by_date)), (40, 3, ["2026-09-24", "2026-09-25"]))
    accts = _FakeSmartlead().accounts()
    f = dv.smartlead_facts(accts["eric@naironbeta.com"], WINDOW)
    check("smartlead_facts: 3 saves / 140 sent = 2.14 %, reputation '96%' -> 96.0, microsoft",
          (f["spam_saves"], f["sl_sent"], f["spam_save_pct"], f["reputation"], f["platform"]),
          (3, 140, 2.14, 96.0, "microsoft"))
    g = dv.smartlead_facts(accts["luka@naironalpha.com"], WINDOW)
    check("smartlead_facts: SMTP + smtp.gmail.com is google; no secret keys copied",
          (g["platform"], any("pass" in k for k in g)), ("google", False))


# ══════════════════════════════════════════════════════════════ InboxKit MCP

def test_sse_parsing():
    msgs = dv.parse_sse(_fixture("inboxkit_sse_list_inboxes.txt"))
    payload = dv.tool_payload(msgs)
    check("SSE: one JSON-RPC message; tool payload is the JSON inside content[0].text",
          (len(msgs), len(payload["data"]["inboxes"]), payload["data"]["pagination"]["pages"]), (1, 2, 2))
    try:
        dv.tool_payload([{"result": {"content": [{"type": "text", "text": '{"success": false, "message": "nope"}'}]}}])
        raised = False
    except dv.InboxKitError:
        raised = True
    check("SSE: success:false in the tool payload raises", raised, True)


def test_mcp_client_session_retry_and_guard():
    t = _FakeTransport(fail={("get_mailbox_insights", "uid-g1"): 2})
    client = dv.InboxKitMCP("k", "ws-1", transport=t, sleep=lambda s: None)
    rows = dv.ik_trends(client, "uid-g1", 7)
    init = t.sent[0][0]
    check("MCP: initialize at protocol 2025-03-26, then the session header on every call",
          (init["params"]["protocolVersion"], {sid for _, sid in t.sent[1:]}), ("2025-03-26", {"sess-1"}))
    check("MCP: two transient failures are retried, then succeed, nothing counted failed",
          (len(rows), client.failures), (9, []))
    check("MCP: workspace_id rides on every tool call",
          t.sent[-1][0]["params"]["arguments"]["workspace_id"], "ws-1")
    dead = dv.InboxKitMCP("k", "ws-1", transport=_FakeTransport(fail={("get_mailbox_insights", "uid-g2"): 99}),
                          sleep=lambda s: None)
    check("MCP: retries exhausted -> None and one counted failure, no crash",
          (dv.ik_trends(dead, "uid-g2", 7), len(dead.failures), dead.failures[0]["uid"]), (None, 1, "uid-g2"))
    blocked = []
    for name, args in (("run_inbox_placement_test", {}), ("list_inboxes", {"confirm": True})):
        try:
            client.call(name, args)
        except ValueError:
            blocked.append(name)
    check("MCP: paid/write tools and `confirm` are refused before any request",
          blocked, ["run_inbox_placement_test", "list_inboxes"])
    check("MCP: a browser User-Agent (the endpoint 403s without one)", dv.MCP_USER_AGENT, "Mozilla/5.0")
    listing = dv.ik_list_inboxes(_mcp())
    check("MCP: list_inboxes walks every page", [i["mailbox_uid"] for i in listing], ["uid-g1", "uid-g2", "uid-m1", "uid-m2"])


# ══════════════════════════════════════════════════════════════ bounces

def test_bounce_anatomy():
    raw = _fixture("inboxkit_responses.json")["bounce-events"]
    g2 = raw["uid-g2"]["data"]["events"]
    check("dedupe: one event per message_id", (len(g2), len(dv.dedupe_events(g2))), (6, 5))
    m1 = dv.events_in_window(dv.dedupe_events(raw["uid-m1"]["data"]["events"]), WINDOW)
    hits = dv.classify_emergency(m1, CFG)
    check("emergency: 5.7.705 in window found; 5.7.708 on 2026-09-19 is outside the window",
          [(h["code"], h["date"], h["side"]) for h in hits], [("5.7.705", "2026-09-24", "own")])
    check("emergency: 5.1.1 / 5.1.2 are not emergencies",
          dv.classify_emergency([{"bounce_enhanced_code": "5.1.1"}, {"bounce_enhanced_code": "5.1.2"}], CFG), [])
    by_mb = {"luka@naironalpha.com": dv.events_in_window(raw["uid-g1"]["data"]["events"], WINDOW),
             "eric@naironalpha.com": dv.events_in_window(raw["uid-g2"]["data"]["events"], WINDOW)}
    a = dv.bounce_anatomy(by_mb, CFG)
    check("anatomy: events, -wup share, recipient domains, repeat addresses",
          (a["events"], a["hard"], a["soft"], a["wup"], a["wup_share_pct"], a["recipient_domains"], a["repeat_addresses"]),
          (6, 5, 1, 4, 66.67, 4, [["linda-wup@pool-one.example", 3]]))
    check("anatomy: codes histogram", a["codes"], {"5.1.1": 4, "5.1.2": 1, "4.4.3": 1})


def _ndr(code, to, day, *, shape="own", mta=None, body=True):
    """One Microsoft bounce event as ik_bounce_events leaves it: regions
    parsed from the NDR body, the body itself dropped."""
    name = {"own": "ndr_own_side_india.txt", "remote": "ndr_remote_chile.txt"}.get(shape)
    ev = {"message_id": f"<{code}-{to}-{day}>", "to": to, "received_at": f"{day}T06:00:00Z",
          "event_type": "bounce_hard", "bounce_enhanced_code": code,
          "bounce_reporting_mta": mta if mta is not None else
          {"own": "pn2pr01mb8781.indprd01.prod.outlook.com",
           "remote": "scvp298mb0031.chlp298.prod.outlook.com"}.get(shape, ""),
          "body_text": _fixture(name) if (name and body) else ""}
    ev["generating_region"], ev["sender_region"] = dv.ndr_regions(ev)
    ev.pop("body_text")
    return ev


def test_emergency_side_classification():
    own_ev = {"bounce_reporting_mta": "", "body_text": _fixture("ndr_own_side_india.txt")}
    remote_ev = {"bounce_reporting_mta": "", "body_text": _fixture("ndr_remote_chile.txt")}
    check("regions: generating from the 'Generating server:' line, sender from the LAST Received hop",
          (dv.ndr_regions(own_ev), dv.ndr_regions(remote_ev)), (("INDPRD01", "INDPRD01"), ("CHLP298", "INDPRD01")))
    burst = [_ndr("5.7.708", f"x@burst{i}.example", "2026-09-19") for i in range(4)]
    hits = dv.classify_emergency(burst, CFG)
    stops, _ = dv.judge_mailbox({"warmup_status": "ACTIVE", "emergency": [h for h in hits if h["side"] == "own"]}, CFG)
    check("09-19 burst shape: own region, 4 recipient domains that day -> own-side, emergency stop",
          ({h["side"] for h in hits}, hits[0]["basis"], [s[0] for s in stops]),
          ({"own"}, "spread: 4 recipient domains that day", ["deliv:emergency_code"]))
    spread_only = [_ndr("5.7.708", f"x@far{i}.example", "2026-09-27", shape="remote") for i in range(3)]
    check("spread rule alone: 3 recipient domains in a day is own-side even from a foreign region",
          {h["side"] for h in dv.classify_emergency(spread_only, CFG)}, {"own"})
    one = dv.classify_emergency([_ndr("5.7.708", "joan@remote-prospect.example", "2026-09-27", shape="remote")], CFG)
    remote = [h for h in one if h["side"] == "remote"]
    stops, flags = dv.judge_mailbox({"warmup_status": "ACTIVE", "remote_refused": remote}, CFG)
    check("09-27 shape: Chile generating server, one recipient domain -> remote, amber flag not a stop",
          (one[0]["side"], one[0]["basis"], stops, [f[0] for f in flags]),
          ("remote", "region CHLP298 != sender INDPRD01", [], ["deliv:remote_ip_refused"]))
    check("remote flag detail names the recipient domain and the date",
          ("remote-prospect.example" in flags[0][1], "2026-09-27" in flags[0][1]), (True, True))
    blind = dv.classify_emergency([_ndr("5.7.708", "a@one.example", "2026-09-27", shape=None)], CFG)
    stops, _ = dv.judge_mailbox({"warmup_status": "ACTIVE", "emergency": blind}, CFG)
    check("unparseable region, one domain -> own-side (fail safe) and the detail says unclassified",
          (blind[0]["side"], [s[0] for s in stops], "unclassified" in stops[0][1]),
          ("own", ["deliv:emergency_code"], True))
    learned = _ndr("5.7.708", "b@two.example", "2026-09-27", shape="remote")
    learned["sender_region"] = None  # this NDR's body carried no original headers
    check("sender region learned from the mailbox's other NDRs",
          (dv.learn_own_region([_ndr("5.1.2", "c@three.example", "2026-09-26")]),
           dv.classify_emergency([learned], CFG, own_region="INDPRD01")[0]["side"]), ("INDPRD01", "remote"))
    for code in ("5.1.8", "5.7.705"):
        h = dv.classify_emergency([_ndr(code, "d@four.example", "2026-09-27", shape="remote")], CFG)
        check(f"{code} from a foreign region is still own-side (tenant/sender block by definition)",
              (h[0]["side"], h[0]["basis"]), ("own", "always own-side"))
    g = dv.classify_emergency([{"bounce_enhanced_code": "4.7.28", "to": "e@five.example",
                                "received_at": "2026-09-27T01:00:00Z", "bounce_reporting_mta": "googlemail.com"}], CFG)
    check("Google 4.7.28 unchanged: always own-side", g[0]["side"], "own")


def test_judge_mailbox():
    base = {"warmup_status": "ACTIVE", "reputation": 100.0, "smtp_ok": True, "imap_ok": True,
            "spam_save_pct": 0.0, "hard_pct": 1.0, "ik_listed": True}
    stops, flags = dv.judge_mailbox({**base, "hard_pct": 10.0, "hard": 14, "outgoing": 140}, CFG)
    check("mailbox: 10 % hard bounce -> hard_bounce_high stop", [s[0] for s in stops], ["deliv:hard_bounce_high"])
    stops, flags = dv.judge_mailbox({**base, "hard_pct": 5.0}, CFG)
    check("mailbox: 5 % hard bounce -> amber flag only", ([s[0] for s in stops], [f[0] for f in flags]),
          ([], ["deliv:hard_bounce_amber"]))
    stops, _ = dv.judge_mailbox({**base, "hard_pct": 10.0, "emergency": [{"code": "5.7.705", "date": "2026-09-24", "to": "x@y"}]}, CFG)
    check("mailbox: an emergency code outranks every other stop", stops[0][0], "deliv:emergency_code")
    stops, _ = dv.judge_mailbox({**base, "imap_ok": False}, CFG)
    check("mailbox: imap false -> connection_failed", [s[0] for s in stops], ["deliv:connection_failed"])
    s1, _ = dv.judge_mailbox({**base, "ik_listed": False}, CFG)
    s2, _ = dv.judge_mailbox({**base, "ik_listed": None}, CFG)
    check("mailbox: not_in_inboxkit only when the listing succeeded",
          ([s[0] for s in s1], s2), (["deliv:not_in_inboxkit"], []))
    _, flags = dv.judge_mailbox({**base, "health_status": "warning", "reputation": 96.0}, CFG)
    check("mailbox: InboxKit warning + reputation 96 -> two amber flags",
          sorted(f[0] for f in flags), ["deliv:inboxkit_warning", "deliv:reputation_amber"])


# ══════════════════════════════════════════════════════════════ campaigns + week-over-week

def test_campaign_rules():
    check("arrival: DRAFTED with no sends stays out; DRAFTED with sends or ACTIVE arrives",
          [dv.campaign_arrives("DRAFTED", 0), dv.campaign_arrives("DRAFTED", 5), dv.campaign_arrives("ACTIVE", 0)],
          [False, True, True])
    cur = {"sent": 300, "replies": 12, "bounces": 10, "unsubscribes": 2}
    check("delta: week against the previous lifetime counts",
          dv.campaign_delta(cur, {"sent": 100, "replies": 4, "bounces": 2, "unsubscribes": 1}),
          ({"sent": 200, "replies": 8, "bounces": 8, "unsubscribes": 1}, "week"))
    check("delta: no previous -> lifetime, said so", dv.campaign_delta(cur, None), (cur, "lifetime"))
    exp = CFG["expected_campaign_settings"]
    good = {"send_as_plain_text": True, "enable_ai_esp_matching": True, "track_settings": ["DONT_LINK_CLICK", "DONT_EMAIL_OPEN"]}
    bad = {"send_as_plain_text": False, "enable_ai_esp_matching": True, "track_settings": ["DONT_EMAIL_OPEN"]}
    check("settings: order-insensitive match; drift names each field",
          (dv.settings_drift(good, exp), len(dv.settings_drift(bad, exp))), ([], 2))
    stops, flags = dv.judge_campaign({"sent": 200, "replies": 8, "bounces": 8, "unsubscribes": 1}, [], CFG)
    check("campaign: 4 % bounce -> campaign_bounce_high", ([s[0] for s in stops], flags), (["deliv:campaign_bounce_high"], []))
    _, flags = dv.judge_campaign({"sent": 0, "replies": 0, "bounces": 0, "unsubscribes": 0}, [], CFG)
    check("campaign: arrived but sent 0 -> no_campaign_sends flag", [f[0] for f in flags], ["deliv:no_campaign_sends"])


def test_week_over_week():
    path, snap = dv.find_previous_snapshot(os.path.join(FIXTURES, "previous"), "2026-09-29")
    check("previous: newest earlier-dated snapshot; same-day and snapshot-less runs skipped",
          (os.path.basename(path), snap["today"]), ("2026-09-22-deliverability.json", "2026-09-22"))
    with tempfile.TemporaryDirectory() as d:
        check("previous: none in an empty runs dir", dv.find_previous_snapshot(d, "2026-09-29"), (None, None))
    wow = dv.week_over_week({"google": {"hard_pct": 7.5, "spam_save_pct": 0.0, "min_reputation": 99.0, "red": 1, "amber": 1}},
                            snap["platform_summary"])
    g = {r["metric"]: r for r in wow if r["platform"] == "google"}
    check("wow: change = this week minus previous", (g["hard_pct"]["change"], g["red"]["change"], g["amber"]["change"]),
          (-1.5, 0, 1))
    check("wow: no previous snapshot -> no rows", dv.week_over_week({"google": {}}, None), [])


# ══════════════════════════════════════════════════════════════ end to end

def test_end_to_end():
    with tempfile.TemporaryDirectory() as tmp:
        mcp = _mcp(fail={("get_mailbox_insights", "uid-m2"): 1})
        code, report, md, out = _run(tmp, inboxkit=mcp)
        check("e2e: exit 0 and balanced, with red findings present", (code, report["balanced"]), (0, True))
        arrived = {n: (_stage(report, n)["arrived"], _stage(report, n)["passed"], len(_stage(report, n)["stopped"]))
                   for n in DELIV_STAGES}
        check("e2e: ledger per stage (arrived, passed, stopped); brand mailbox excluded",
              arrived, {"controls": (2, 2, 0), "domains": (3, 3, 0), "mailboxes": (5, 1, 4), "campaigns": (2, 0, 2)})
        stops = {s["id"]: s["reason"] for s in _stage(report, "mailboxes")["stopped"]}
        check("e2e: mailbox stops", stops, {"eric@naironalpha.com": "deliv:hard_bounce_high",
                                            "luka@naironbeta.com": "deliv:emergency_code",
                                            "eric@naironbeta.com": "deliv:spam_saves_high",
                                            "sam@naironbeta.com": "deliv:not_in_inboxkit"})
        cstops = {s["id"]: s["reason"] for s in _stage(report, "campaigns")["stopped"]}
        check("e2e: campaign stops (week delta bounce, settings drift)",
              cstops, {"3964402": "deliv:campaign_bounce_high", "3964403": "deliv:campaign_settings_drift"})
        extra = report["report"]
        snap = extra["snapshot"]
        rows = {r["id"]: r for r in extra["campaign_rows"]}
        check("e2e: campaign bases (week vs lifetime) and the DRAFTED drift still reported",
              (rows["3964402"]["basis"], rows["3964402"]["delta"]["sent"], rows["3964403"]["basis"],
               rows["3964404"]["arrived"], len(rows["3964404"]["drift"])), ("week", 200, "lifetime", False, 1))
        ps = snap["platform_summary"]
        check("e2e: platform summary (hard %, spam-save %, min reputation, red/amber)",
              [(p, ps[p]["hard_pct"], ps[p]["spam_save_pct"], ps[p]["min_reputation"], ps[p]["red"], ps[p]["amber"])
               for p in ("google", "microsoft")],
              [("google", 7.5, 0.0, 99.0, 1, 1), ("microsoft", 1.43, 0.71, 96.0, 3, 0)])
        check("e2e: one transient InboxKit failure retried, zero counted",
              (extra["inboxkit"]["failures"], extra["inboxkit"]["calls"] > 0), (0, True))
        ms = snap["bounce_anatomy"]["microsoft"]
        check("e2e: microsoft anatomy: in-window 5.7.705 own-side, 09-27 5.7.708 remote, 09-19 burst out of window",
              ([(e["mailbox"], e["code"]) for e in ms["emergency"]],
               [(e["mailbox"], e["code"], e["recipient_domain"]) for e in ms["remote_refused"]],
               ms["code_sides"], ms["repeat_addresses"]),
              ([("luka@naironbeta.com", "5.7.705")], [("eric@naironbeta.com", "5.7.708", "remote-prospect.example")],
               {"5.7.705": {"own": 1, "remote": 0}, "5.7.708": {"own": 0, "remote": 1}},
               [["karl-wup@pool-three.example", 2]]))
        m2_flags = sorted(f["reason"] for f in snap["mailboxes"]["eric@naironbeta.com"]["flags"])
        check("e2e: the remote refusal is an amber flag on its mailbox",
              m2_flags, ["deliv:inboxkit_warning", "deliv:remote_ip_refused", "deliv:reputation_amber"])
        wow = {(r["platform"], r["metric"]): r["change"] for r in extra["week_over_week"]}
        check("e2e: week-over-week against the 2026-09-22 snapshot",
              (extra["previous_snapshot"].endswith("previous/2026-09-22-deliverability.json"),
               wow[("google", "hard_pct")], wow[("microsoft", "min_reputation")]), (True, -1.5, -2.0))
        with open(md) as f:
            text = f.read()
        check("e2e: markdown codes table carries own-side / remote columns",
              ("| Platform | Code | Count | Own-side | Remote |" in text, "| microsoft | 5.7.708 | 1 | 0 | 1 |" in text),
              (True, True))
        sections = ["## Summary", "## Domains", "## Platform daily trend", "## Worst 10 mailboxes by hard-bounce %",
                    "## Worst 10 mailboxes by spam-save %", "## Bounce anatomy", "## Campaigns", "## Placement tests",
                    "## Week-over-week", "## Findings by reason"]
        check("e2e: markdown beside the JSON with every section",
              (os.path.splitext(md)[0] == os.path.join(tmp, "2026-09-29-deliverability-test"),
               [s for s in sections if s not in text]), (True, []))
        with open(os.path.join(tmp, "2026-09-29-deliverability-test.json")) as f:
            raw = f.read()
        check("e2e: no secret-shaped key reaches the JSON", ('"password"' in raw, '"imap_password"' in raw, "test-key" in raw),
              (False, False, False))
        findings = text.split("## Findings by reason")[1]
        check("e2e: findings name mailboxes by address and domains by name",
              ("| mailboxes | deliv:hard_bounce_high | red | 1 | eric@naironalpha.com |" in findings,
               "| domains | deliv:brand_dkim_missing | amber | 1 | naironai.com |" in findings), (True, True))
        check("e2e: printed summary names the controls and both files",
              ("controls: verified" in out, out.count("wrote ")), (True, 2))


def test_end_to_end_baseline_and_skips():
    drafted = _fixture("smartlead_campaigns.json")
    for row in drafted:
        row["status"] = "DRAFTED"
    zero = {k: {**v, "sent_count": "0", "reply_count": "0", "bounce_count": "0"} for k, v in
            _fixture("smartlead_analytics.json").items()}
    with tempfile.TemporaryDirectory() as tmp:
        code, report, md, _ = _run(tmp, smartlead=_FakeSmartlead(campaigns=drafted, analytics=zero), previous=False)
        s = report["report"]["summary"]
        with open(md) as f:
            text = f.read()
        check("baseline: all DRAFTED -> campaigns arrive 0 and the report says so",
              (code, _stage(report, "campaigns")["arrived"], s["campaign_note"].startswith("no campaign sends in window"),
               "no campaign sends in window (4 campaigns: 4 DRAFTED)" in text), (0, 0, True, True))
        check("baseline: no previous snapshot -> this run is the baseline",
              (report["report"]["previous_snapshot"], report["report"]["week_over_week"],
               "this run is the baseline" in text), (None, [], True))
    with tempfile.TemporaryDirectory() as tmp:
        code, report, md, _ = _run(tmp, inboxkit=None, skip_inboxkit=True, skip_dns=True)
        check("skips: --skip-dns --skip-inboxkit -> only mailboxes and campaigns stages, still balanced",
              (code, [s["name"] for s in report["stages"]], report["report"]["skipped"]),
              (0, ["mailboxes", "campaigns"], ["inboxkit", "dns"]))


def test_unbalanced_exits_1():
    real = dv.judge_mailbox
    dv.judge_mailbox = lambda m, cfg: ([("deliv:not_a_code", "x")], [])
    try:
        with tempfile.TemporaryDirectory() as tmp:
            code, report, md, _ = _run(tmp, skip_dns=True)
            check("unbalanced: an unknown reason code -> exit 1, report still written",
                  (code, report["balanced"], os.path.exists(os.path.join(tmp, report["run_id"] + ".json"))),
                  (1, False, True))
    finally:
        dv.judge_mailbox = real


def test_read_only_source():
    with open(dv.__file__) as f:
        src = f.read()
    writes = ("set_warmup", "set_account_bcc", "set_daily_limit", "save_smtp_account", "save_oauth_account",
              "update_campaign", "activate", "add_lead", "assign_accounts", "unsubscribe_lead", "pause_lead",
              "create_campaign", "set_sequence", "rename_campaign")
    check("read-only: no Smartlead write method is ever called", [w for w in writes if f".{w}(" in src], [])
    check("read-only: the allowed InboxKit tools are reads only",
          sorted(dv.READ_ONLY_TOOLS), ["get_inbox_placement_tests", "get_mailbox_insights",
                                       "get_mailboxes_health", "list_inboxes"])


TESTS = (
    test_vocabulary_shape, test_config_block, test_dns_parsing, test_domain_verdicts,
    test_brand_domain_leniency, test_blocklist_interpretation, test_dig_resolver_retries,
    test_bands, test_spam_save_window, test_sse_parsing, test_mcp_client_session_retry_and_guard,
    test_bounce_anatomy, test_emergency_side_classification, test_judge_mailbox, test_campaign_rules, test_week_over_week,
    test_end_to_end, test_end_to_end_baseline_and_skips, test_unbalanced_exits_1, test_read_only_source,
)


def main() -> int:
    for t in TESTS:
        try:
            t()
        except Exception as e:  # a crashing test is a failure, not a stop
            FAILURES.append(f"{t.__name__} raised {type(e).__name__}: {e}")
    if FAILURES:
        print(f"{len(FAILURES)} of {CHECKS[0]} checks failed ({len(TESTS)} tests):\n")
        for f in FAILURES:
            print(f"FAIL {f}\n")
        return 1
    print(f"all {CHECKS[0]} checks passed ({len(TESTS)} tests)")
    return 0


if __name__ == "__main__":
    import sys
    sys.exit(main())
