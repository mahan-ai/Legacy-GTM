"""DS-5 (sales hook x magnet): dispatch's per-lead path, the per-push
read-back and pause, the retired-campaign fence and the persisted report.
Fixtures only (a fake Attio and a fake Smartlead), no network:

    python3 -m tools.ingest.test_sales_dispatch

Imports the shared fakes from test_ingest.py (safe: its tests run only under
its own `__main__` guard), as test_dispatch_cap.py does.
"""
from __future__ import annotations

import copy
import json
import os
import sys
import tempfile

from . import dispatch, sales_send as ss, smartlead
from .dispatch import (CHANNELS_KEY, PEOPLE_KEY, PERSON_CAMPAIGN_KEY, PERSON_CHANNEL_KEY, Dispatcher,
                       assign, per_lead_lines, segment_key, use_case_token, verdict)
from .referrals import to_field
from .test_ingest import (_ICP, _FakeAttio, _FakeInstantly, _FakeUnipile, _campaign, _company,
                          _li_campaign, _person)
from .test_run_isolation import isolated_runs, real_runs_snapshot

FAILURES: list[str] = []


def check(label: str, got, want) -> None:
    if got != want:
        FAILURES.append(f"{label}\n     got  {got!r}\n     want {want!r}")


def html(text: str) -> str:
    """referrals.to_field's html branch: what smartlead.html_field returns
    (DS-4, W5a). Installed on `smartlead` below when W5a is not merged yet."""
    return to_field(text, "html")


if not hasattr(smartlead, "html_field"):
    smartlead.html_field = html

B = "loop-oct26-b1"
EM = chr(0x2014)
MAG_NAME = "sales/Leasing/L4/C-suite/11-250/magnet"
MAG_L1 = "sales/Leasing/L1/Agent/11-250/magnet"
PER_LEAD_STEPS = [{"steps": [
    {"type": "email", "delay": 3, "delay_unit": "days",
     "variants": [{"subject": "{{subject_1}}", "body": "{{email_1}}"}]},
    {"delay": 5, "delay_unit": "days", "variants": [{"subject": "", "body": "{{email_2}}"}]},
    {"delay": 0, "delay_unit": "days", "variants": [{"subject": "", "body": "{{email_3}}"}]},
]}]


def _mag(cid="c-mag", name=MAG_NAME) -> dict:
    return _campaign(id=cid, name=name, sequences=copy.deepcopy(PER_LEAD_STEPS))


CAMPAIGNS = {
    "c-mag": _mag(),
    "c-mag1": _mag("c-mag1", MAG_L1),
    # A per-lead copy campaign under a name outside the pause fence.
    "c-odd": _mag("c-odd", "sales/Leasing/L4/C-suite/11-250/magnet-copy"),
    "c-pod": _campaign(id="c-pod", name="podcast/Leasing/L4/C-suite/11-250/guest-invite"),
    "c-con": _campaign(id="c-con", name="content/Leasing/L4/C-suite/11-250/advice", sequences=[{"steps": [
        {"type": "email", "delay": 3, "delay_unit": "days",
         "variants": [{"subject": "a thought for {{firstName}}", "body": "Hi {{firstName}}, no research."}]},
        {"delay": 5, "delay_unit": "days", "variants": [{"subject": "re", "body": "..."}]},
        {"delay": 0, "delay_unit": "days", "variants": [{"subject": "re", "body": "..."}]}]}]),
    "4086413": _campaign(id="4086413", name="sales/Leasing/L4/C-suite/11-250/slow-listing", sequences=[{"steps": [
        {"type": "email", "delay": 3, "delay_unit": "days",
         "variants": [{"subject": "{{listing_name}}", "body": "Hi {{firstName}}, {{listing_name}}."}]},
        {"delay": 5, "delay_unit": "days", "variants": [{"subject": "re", "body": "..."}]},
        {"delay": 0, "delay_unit": "days", "variants": [{"subject": "re", "body": "..."}]}]}]),
}
LI_CAMPAIGNS = {"c-li": _li_campaign("c-li", "li/podcast/L4/Owner/no-note")}
REQ = {"c-mag": list(ss.PER_LEAD_VARS), "c-mag1": list(ss.PER_LEAD_VARS), "c-odd": list(ss.PER_LEAD_VARS),
       "c-pod": ["firstName", "outreach_hook"], "c-con": ["firstName"],
       "4086413": ["firstName", "listing_name"], "c-li": ["first_name", "outreach_hook"]}
NAME = {cid: c["name"] for cid, c in CAMPAIGNS.items()}


class _Smartlead(_FakeInstantly):
    """A fake Smartlead: `add_lead` stores the lead as Smartlead would (the 4
    per-lead fields through html_field, subject raw), `GET /leads/?email=`
    reads it back, `pause_lead` records. Knobs: `alter` {email: {field:
    stored value}} changes a field after the push; `invisible_first`
    {emails} answers None on the first read; `read_fail` {emails} always
    raises; `pause_fail` {emails} returns False from pause_lead."""

    def __init__(self, campaigns, *, dry_run=False, alter=None, invisible_first=(), read_fail=(),
                 pause_fail=(), **kw):
        super().__init__(campaigns, dry_run=dry_run, **kw)
        self.name = "smartlead"
        self.payloads: dict[str, tuple[str, dict]] = {}
        self.leads: dict[str, dict] = {}
        self.alter = alter or {}
        self.invisible_first = set(invisible_first)
        self.read_fail = set(read_fail)
        self.pause_fail = set(pause_fail)
        self.paused: list[tuple[str, str]] = []
        self.reads: list[str] = []

    def add_lead(self, cid, lead):
        self.payloads[lead["email"]] = (cid, copy.deepcopy(lead))
        ok = super().add_lead(cid, lead)
        if not self.dry_run:
            fields = {k: (v if k == "subject_1" else smartlead.html_field(v)) if k in ss.PER_LEAD_VARS else v
                      for k, v in (lead.get("custom_variables") or {}).items()}
            fields.update(self.alter.get(lead["email"], {}))
            self.leads[lead["email"]] = {"id": len(self.leads) + 1, "email": lead["email"],
                                         "campaign_id": cid, "custom_fields": fields}
        return ok

    def _request(self, method, path, body=None, params=None):
        assert (method, path) == ("GET", "/leads/"), (method, path)
        email = params["email"]
        self.reads.append(email)
        if email in self.read_fail:
            raise RuntimeError("Smartlead 503")
        if email in self.invisible_first:
            self.invisible_first.discard(email)
            return None
        return self.leads.get(email)

    def pause_lead(self, cid, email):
        self.paused.append((cid, email))
        if email in getattr(self, "pause_decode", ()):
            # PROBE-0: a 2xx whose body is not JSON (`_request`'s json.loads).
            raise json.JSONDecodeError("Expecting value", "OK", 0)
        return email not in self.pause_fail


# ------------------------------------------------------------------ people

def _sv(**kw) -> dict:
    sv = {"_campaign": MAG_NAME, "_hook_id": "H93", "_magnet_id": "90", "_config_version": "oc-3f9a1c2e7d",
          "_batch": B, "subject_1": "leasing calls", "email_1": "Hi {first},\n\nI run leasing calls. Just say yes.\n\nBest,\nLuka",
          "email_2": "{first}, one more thing on leasing calls at Atrium.",
          "email_3": "Last note from me, {first}. Happy to send it whenever it suits."}
    sv.update(kw)
    return sv


def _pl(rid, *, status="approved", company=None, review_email=None, note="pass; reads well", **sv_kw):
    """A per-lead person as review render + Luka's approval leave them."""
    first = rid.replace("-", "").title()
    person = _person(rid, first, "X", f"{rid}@x.example", company=company or f"co-{rid}", hook=None,
                     hook_status=None)
    sv = _sv(**sv_kw)
    for k in ("email_1", "email_2", "email_3"):
        sv[k] = sv[k].replace("{first}", first)
    text = review_email if review_email is not None else ss.format_review_email(
        sv["_campaign"], "H93 Who I am x 90 Walkthrough link", note, sv["subject_1"], sv["email_1"])
    person["values"]["send_vars"] = [{"value": json.dumps(sv)}]
    person["values"]["review_email"] = [{"value": text}]
    if status:
        person["values"]["hook_status"] = [{"option": {"title": status}}]
    return person


def _pod(rid, company=None):
    return _person(rid, rid.title(), "Pod", f"{rid}@x.example", company=company or f"co-{rid}",
                   hook="loved your episode")


def _con(rid):
    return _person(rid, rid.title(), "Con", f"{rid}@x.example", company=f"co-{rid}", hook=None)


def _li(rid):
    return _person(rid, rid.title(), "Li", None, verified=None, company=f"co-{rid}", hook="loved your episode",
                   linkedin=f"https://www.linkedin.com/in/{rid}", location=("WA", "US"))


def _enr(pid, cid, *, outcome="Active", magnet=None, name=None):
    values = {"person": [{"target_record_id": pid}],
              "campaign_name": [{"value": name or NAME.get(cid, cid)}],
              "smartlead_campaign_id": [{"value": cid}], "provider": [{"value": "smartlead"}],
              "outcome": [{"option": {"title": outcome}}]}
    if magnet:
        values["magnet_id"] = [{"value": magnet}]
    return {"id": {"record_id": f"enr-{pid}-{cid}"}, "values": values}


def _routing(people_and_cids, li=()):
    """One routing for [(person, cid)]: every person in one segment entry
    per key, pinned to their campaign; LinkedIn people on c-li."""
    plan: dict = {}
    for person, cid in people_and_cids:
        co = _company(person["values"]["company"][0]["target_record_id"], name="Atrium Management Company")
        key = segment_key(person, co)[0]
        e = plan.setdefault(key, {"campaigns": [], "require": [], "require_by_campaign": {}})
        if cid not in e["campaigns"]:
            e["campaigns"].append(cid)
            e["require_by_campaign"][cid] = REQ[cid]
    routing = dict(plan)
    routing[PEOPLE_KEY] = [p["id"]["record_id"] for p, _ in people_and_cids]
    routing[PERSON_CAMPAIGN_KEY] = {p["id"]["record_id"]: cid for p, cid in people_and_cids}
    routing[CHANNELS_KEY] = {cid: ("LinkedIn" if cid == "c-li" else "Email")
                             for _, cid in people_and_cids}
    routing[PERSON_CHANNEL_KEY] = {p["id"]["record_id"]: "LinkedIn" for p, cid in people_and_cids
                                   if cid == "c-li"}
    return routing


def _run(people_and_cids, *, enrollments=(), dry_run=False, rendered=None, batch=B, provider=None,
         report_dir=None, label="dispatch", membership=None):
    people = [p for p, _ in people_and_cids]
    companies = {}
    for p in people:
        cid_ = p["values"]["company"][0]["target_record_id"]
        companies[cid_] = _company(cid_, name="Atrium Management Company")
    attio = _FakeAttio(people, list(companies.values()), list(enrollments), dry_run=dry_run)
    sl = provider or _Smartlead(CAMPAIGNS, dry_run=dry_run, membership=membership)
    li = _FakeUnipile(LI_CAMPAIGNS, dry_run=dry_run)
    d = Dispatcher(attio, sl, icp=_ICP, linkedin_provider=li)
    sleeps: list = []
    d.sleep = sleeps.append
    rendered = {p["id"]["record_id"] for p in people} if rendered is None else rendered
    report = d.execute(_routing(people_and_cids), write_run_report=report_dir is not None,
                       report_dir=report_dir, label=label, batch=batch, rendered_ids=rendered)
    return report, attio, sl, li, sleeps


def _stage(report, name):
    return next(s for s in report["ledger"] if s["name"] == name)


def _stops(report, name="push"):
    return {r["id"]: r["reason"] for r in _stage(report, name)["stopped"]}


# ------------------------------------------------------------------ tests

def test_approved_pushes_exactly_four_keys() -> None:
    a = _pl("pa")
    report, attio, sl, li, _ = _run([(a, "c-mag")])
    check("balanced", (report["balanced"], report["unbalanced"]), (True, []))
    check("pushed", (_stage(report, "push")["passed"], _stops(report)), (1, {}))
    cid, lead = sl.payloads["pa@x.example"]
    check("into the magnet campaign", cid, "c-mag")
    check("exactly 4 custom keys, no `_` key", sorted(lead["custom_variables"]), sorted(ss.PER_LEAD_VARS))
    sv = json.loads(a["values"]["send_vars"][0]["value"])
    check("the 4 values: subject/body from the review email, emails 2-3 from send_vars",
          lead["custom_variables"],
          {"subject_1": "leasing calls", "email_1": sv["email_1"], "email_2": sv["email_2"],
           "email_3": sv["email_3"]})
    check("plain text in the payload (HTML only at the Smartlead boundary)",
          "<p>" in json.dumps(lead["custom_variables"]), False)
    check("built-in fields as usual", (lead["email"], lead["first_name"], lead["company_name"]),
          ("pa@x.example", "Pa", "Atrium Management Company"))
    check("payload == lead_payload(per_lead=True) exactly",
          lead, dispatch.lead_payload(a, _company("co-pa", name="Atrium Management Company"),
                                      send_vars=sv, per_lead=True))
    created = attio.created["pa"]
    check("the enrollment carries hook_id, magnet_id, config_version",
          (created["hook_id"], created["magnet_id"], created["config_version"], created["outcome"],
           created["smartlead_campaign_id"]), ("H93", "90", "oc-3f9a1c2e7d", "Active", "c-mag"))
    check("read back once, never paused", (sl.reads, sl.paused), (["pa@x.example"], []))
    pl = report["per_lead"]
    check("per_lead.sends carries every frozen field", pl["sends"], [{
        "record_id": "pa", "email": "pa@x.example", "campaign_id": "c-mag", "campaign": MAG_NAME,
        "hook_id": "H93", "magnet_id": "90", "config_version": "oc-3f9a1c2e7d", "subject_1": "leasing calls"}])
    check("pushed_by_lane", report["pushed_by_lane"], {"sales": 1})
    check("queue entry removed", ("delete", "e-pa") in attio.log, True)


def test_luka_edit_goes_out_as_written() -> None:
    body = ("Quick one? would you want me to send it? " + "word " * 40
            + f"{{{{first_name}}}} and a dash {EM} too, AI and all.")
    text = ss.format_review_email(MAG_NAME, "H93 x 90", "pass", "AI? sure", body)
    a = _pl("pa", review_email=text)
    report, _, sl, _, _ = _run([(a, "c-mag")])
    check("F13.5: a rule-breaking edit pushes (no content checks on his body)", _stops(report), {})
    check("F13.4: his words, byte for byte", (sl.payloads["pa@x.example"][1]["custom_variables"]["subject_1"],
                                             sl.payloads["pa@x.example"][1]["custom_variables"]["email_1"]),
          ("AI? sure", body))
    note = "pass; reason one\nreason two\nreason three"
    b = _pl("pb", note=note)
    report, _, sl, _, _ = _run([(b, "c-mag")])
    check("F13.9: an approved email with a 3-reason note holding newlines pushes", _stops(report), {})


def test_holds_and_colleague_isolation() -> None:
    co = "co-shared"
    drafts = [_pl(f"d{c}", status="draft", company=co) for c in "abcd"]   # first names Da..Dd
    ok = _pl("ok", company=co)
    people = [(p, "c-mag") for p in drafts] + [(ok, "c-mag")]
    people += [(_pl("rej", status="rejected"), "c-mag"),
               (_pl("nosubj", review_email="Campaign: c\n\nHi,\n\nbody"), "c-mag"),
               (_pl("nomag", _magnet_id=""), "c-mag"),
               (_pl("braces", email_2="Hi {{company}}."), "c-mag"),
               (_pl("wrongc", _campaign="sales/Leasing/L3/Head/11-250/magnet"), "c-mag"),
               (_pl("past", _expires_at="2000-01-01T00:00:00Z"), "c-mag")]
    report, attio, sl, _, _ = _run(people)
    check("balanced", (report["balanced"], report["unbalanced"]), (True, []))
    stops = _stops(report)
    check("each hold under its code", {k: v for k, v in stops.items() if not k.startswith("d")}, {
        "rej": "push:review_rejected", "nosubj": "push:per_lead_invalid", "nomag": "push:per_lead_invalid",
        "braces": "push:per_lead_invalid", "wrongc": "push:review_pending"})
    check("drafts wait as review_pending", sorted(v for k, v in stops.items() if k.startswith("d")),
          ["push:review_pending"] * 4)
    check("F15.5: 4 drafts at one company never take the approved colleague's slot",
          ("ok@x.example" in sl.payloads, _stops(report, "preflight").get("ok")), (True, None))
    check("F13.6/F15.5: approved with past facts pushes", "past@x.example" in sl.payloads, True)
    check("nothing held was enrolled or dequeued",
          sorted(p for k, p in attio.log if k == "create"), ["ok", "past"])
    check("counters", (report["held_review"], report["held_per_lead_invalid"]), (6, 3))
    check("per_lead.held by code", report["per_lead"]["held"], {
        "push:review_pending": 5, "push:review_rejected": 1, "push:per_lead_invalid": 3})
    check("push_hold and fact_expired never ran (no fact_expired hold)", report["held_fact_expired"], 0)


def test_stale_never_sends() -> None:
    old = _pl("old", status="draft", _batch="loop-oct20-b1")
    stopped = _pl("stopped")                 # rendered in run 1, then the verifier stopped them
    fresh = _pl("fresh")
    edited_text = ss.format_review_email(MAG_NAME, "H93 x 90", "pass", "my subject", "Hi Edit,\n\nMy words.\n\nLuka")
    edited = _pl("edited", review_email=edited_text)      # luka_edit_kept: still in renders
    report, _, sl, _, _ = _run([(old, "c-mag"), (stopped, "c-mag"), (fresh, "c-mag"), (edited, "c-mag")],
                               rendered={"old", "fresh", "edited"})
    check("F23.5: an old round's draft is held per_lead_stale; a same-batch person not in this "
          "batch's newest review report is held per_lead_stale",
          {k: v for k, v in _stops(report).items()}, {"old": "push:per_lead_stale", "stopped": "push:per_lead_stale"})
    check("F13.8d: the luka_edit_kept person, approved, pushes and is not stale",
          ("edited@x.example" in sl.payloads, "fresh@x.example" in sl.payloads), (True, True))
    check("held_per_lead_stale", report["held_per_lead_stale"], 2)
    report, _, sl, _, _ = _run([(fresh, "c-mag")], batch=None)
    check("no --batch: every per-lead pick is stale (fail closed)", _stops(report), {"fresh": "push:per_lead_stale"})


def test_magnet_repeat_never_sent_and_already_enrolled() -> None:
    rep = _pl("rep")
    ns = _pl("ns")
    again = _pl("again")
    enrolled = _pl("enr")
    enrollments = [_enr("rep", "c-mag1", magnet="90", outcome="Completed"),
                   _enr("ns", "c-mag1", magnet="90", outcome="Never sent"),
                   _enr("again", "c-mag", magnet="90", outcome="Never sent"),
                   _enr("enr", "c-mag", magnet="91", outcome="Active")]
    report, attio, sl, _, _ = _run([(rep, "c-mag"), (ns, "c-mag"), (again, "c-mag"), (enrolled, "c-mag")],
                                   enrollments=enrollments)
    stops = _stops(report)
    check("F15.5: a magnet already sent is held push:magnet_already_sent", stops.get("rep"),
          "push:magnet_already_sent")
    check("F15.14: a Never sent row with the same magnet blocks nothing", "ns@x.example" in sl.payloads, True)
    check("F15.14: a person whose only enrollment in C is Never sent is pushed into C again "
          "(never the already_enrolled path)", ("again@x.example" in sl.payloads, stops.get("again")), (True, None))
    check("already enrolled in C: push:already_enrolled, as today", stops.get("enr"), "push:already_enrolled")
    check("held_magnet_repeat", report["held_magnet_repeat"], 1)
    h = Dispatcher(attio, sl, icp=_ICP)._history({"rep", "ns", "again", "enr"})
    check("F15.14: _history skips Never sent for ids, tokens and magnets",
          (h["ns"], h["again"]["campaign_ids"], h["rep"]["magnets"], h["enr"]["magnets"]),
          ({"tokens": set(), "campaign_ids": set(), "magnets": set()}, set(), {"90"}, {"91"}))
    rows = [_enr("t", "c-pod", name="podcast/Leasing/L4/C-suite/11-250/guest-invite", outcome="Never sent"),
            _enr("t", "c-con", name="content/Leasing/L4/C-suite/11-250/advice")]
    attio2 = _FakeAttio([], [], rows)
    h = Dispatcher(attio2, sl, icp=_ICP)._history({"t"})
    check("F15.14: a Never sent row adds no use-case token", h["t"]["tokens"], {"advice"})


def test_use_case_token_and_assign() -> None:
    check("use_case_token: .../magnet -> None", use_case_token(MAG_NAME), None)
    check("use_case_token: .../slow-listing", use_case_token("sales/Leasing/L4/C-suite/11-250/slow-listing"),
          "slow-listing")
    check("use_case_token: li/podcast/L4/luka/note -> podcast", use_case_token("li/podcast/L4/luka/note"), "podcast")
    check("assign([{'magnet'}], [('c1', None)]) == ['c1']", assign([{"magnet"}], [("c1", None)]), ["c1"])


def test_retired_campaigns_are_fenced() -> None:
    legacy = _person("leg", "Leg", "X", "leg@x.example", company="co-leg", hook=None, hook_status=None)
    sv = {"listing_name": "44 North Road", "_campaign": NAME["4086413"], "_expires_at": "2000-01-01T00:00:00Z"}
    legacy["values"]["send_vars"] = [{"value": json.dumps(sv)}]
    legacy["values"]["review_email"] = [{"value": "anything"}]
    legacy["values"]["hook_status"] = [{"option": {"title": "approved"}}]
    draft = _person("legd", "Legd", "X", "legd@x.example", company="co-legd", hook=None, hook_status=None)
    report, attio, sl, _, _ = _run([(legacy, "4086413"), (draft, "4086413"), (_pl("pa"), "c-mag")])
    check("F15.12: an approved legacy-sales person with a past _expires_at is held push:campaign_retired",
          _stops(report), {"leg": "push:campaign_retired", "legd": "push:campaign_retired"})
    check("F15.12: 0 pushes into the retired campaign, nothing enrolled there",
          ([e for e, (cid, _) in sl.payloads.items() if cid == "4086413"],
           [p for k, p in attio.log if k == "create" and p.startswith("leg")]), ([], []))
    check("held_campaign_retired and per_lead.held", (report["held_campaign_retired"],
                                                       report["per_lead"]["held"].get("push:campaign_retired")), (2, 2))
    check("every one of the 5 legacy ids is fenced",
          sorted(ss.RETIRED_SALES_CAMPAIGNS), ["4086413", "4086417", "4091651", "4091654", "4091659"])


def test_readback_mismatch_pauses_only_that_lead() -> None:
    people = [(_pl("pa"), "c-mag"), (_pl("pb"), "c-mag"), (_pl("pc", _campaign=MAG_L1), "c-mag1"),
              (_pod("pod1"), "c-pod"), (_con("con1"), "c-con"), (_li("li1"), "c-li")]
    sl = _Smartlead(CAMPAIGNS, alter={"pb@x.example": {"email_2": html("someone else's text")}})
    report, attio, sl, li, _ = _run(people, provider=sl)
    check("balanced", (report["balanced"], report["unbalanced"]), (True, []))
    check("F15.11: the altered lead is held push:readback_paused; nobody else is",
          _stops(report), {"pb": "push:readback_paused"})
    check("F15.11: paused in Smartlead, only that lead, in its campaign", sl.paused, [("c-mag", "pb@x.example")])
    check("F15.11: enrollment outcome set to Paused",
          [m for m in attio.merges if m[0] == "campaign_enrollments"],
          [("campaign_enrollments", "enr-new-pb", {"outcome": "Paused"})])
    check("F15.11: per_lead.paused names the field", report["per_lead"]["paused"],
          [{"email": "pb@x.example", "field": "email_2"}])
    check("F15.11: PER-LEAD paused 1", "PER-LEAD paused 1" in per_lead_lines(report, apply=True), True)
    check("F15.11: the podcast, content and LinkedIn picks and the other sales leads still push",
          (sorted(sl.payloads), [u for k, u in li.log if k == "add_lead_li"]),
          (["con1@x.example", "pa@x.example", "pb@x.example", "pc@x.example", "pod1@x.example"],
           ["https://www.linkedin.com/in/li1"]))
    check("exit 0: a paused lead is a Luka hold, not a failure", verdict(report)[0], 0)
    check("the paused lead was enrolled and dequeued (it stays enrolled, fixed by unpush)",
          (("create", "pb") in attio.log, ("delete", "e-pb") in attio.log), (True, True))
    check("pushed_by_lane counts what went", report["pushed_by_lane"],
          {"sales": 2, "podcast": 1, "content": 1, "li/podcast": 1})


def test_readback_retry_and_fail_closed() -> None:
    sl = _Smartlead(CAMPAIGNS, invisible_first={"pa@x.example"})
    report, _, sl, _, sleeps = _run([(_pl("pa"), "c-mag")], provider=sl)
    check("F15.11: a lead not visible on the first read passes on the 5-second retry",
          (_stops(report), sleeps, sl.paused, sl.reads), ({}, [5], [], ["pa@x.example", "pa@x.example"]))
    sl = _Smartlead(CAMPAIGNS, read_fail={"pa@x.example"})
    report, attio, sl, _, sleeps = _run([(_pl("pa"), "c-mag")], provider=sl)
    check("F15.11: a read that fails twice pauses the lead (fail closed)",
          (_stops(report), sleeps, sl.paused, report["per_lead"]["paused"]),
          ({"pa": "push:readback_paused"}, [5], [("c-mag", "pa@x.example")],
           [{"email": "pa@x.example", "field": "unreadable"}]))


def test_failed_pause_halts_per_lead_pushes() -> None:
    people = [(_pl("pa"), "c-mag"), (_pl("pb"), "c-mag"), (_pod("pod1"), "c-pod")]
    sl = _Smartlead(CAMPAIGNS, alter={"pa@x.example": {"subject_1": "changed"}}, pause_fail={"pa@x.example"})
    report, attio, sl, _, _ = _run(people, provider=sl)
    stops = _stops(report)
    check("F15.11: a failed pause stops that lead push:failed with a !!! detail",
          (stops.get("pa"), next(r["detail"] for r in _stage(report, "push")["stopped"] if r["id"] == "pa")[:3]),
          ("push:failed", "!!!"))
    check("F15.11: no further per-lead lead is pushed", ("pb@x.example" in sl.payloads, stops.get("pb")),
          (False, "push:failed"))
    check("F15.11: other lanes still go", "pod1@x.example" in sl.payloads, True)
    lines = per_lead_lines(report, apply=True)
    check("F15.11: a line starting !!! names the lead", [l for l in lines if l.startswith("!!!")
                                                         and "pa@x.example" in l] != [], True)
    code, err = verdict(report)
    check("F15.11: exit non-zero, !!! on stderr", (code, any(l.startswith("!!!") for l in err)), (1, True))


def test_pause_tolerates_a_non_json_2xx_body() -> None:
    sl = _Smartlead(CAMPAIGNS, alter={"pa@x.example": {"email_2": "x"}})
    sl.pause_decode = {"pa@x.example"}
    report, _, sl, _, _ = _run([(_pl("pa"), "c-mag"), (_pl("pb"), "c-mag")], provider=sl)
    check("PROBE-0: a pause answered 2xx with a non-JSON body is a pause, not a failure",
          (_stops(report), report["per_lead"]["pause_failed"], "pb@x.example" in sl.payloads, verdict(report)[0]),
          ({"pa": "push:readback_paused"}, [], True, 0))
    sl = _Smartlead(CAMPAIGNS, read_fail={"pa@x.example"})
    sl.pause_decode = {"pa@x.example"}
    report, _, sl, _, _ = _run([(_pl("pa"), "c-mag")], provider=sl)
    check("an unreadable lead whose pause raises a decode error fails closed (!!!)",
          (len(report["per_lead"]["pause_failed"]), verdict(report)[0]), (1, 1))


def test_pause_fence() -> None:
    sl = _Smartlead(CAMPAIGNS, alter={"po@x.example": {"email_1": "x"}})
    odd = _pl("po", _campaign=NAME["c-odd"])
    report, _, sl, _, _ = _run([(odd, "c-odd"), (_pl("pb"), "c-mag")], provider=sl)
    check("F15.11: the fence refuses a campaign outside the 4 magnet names and dev-e2e/: pause never called",
          (sl.paused, report["per_lead"]["pause_failed"][0]["why"].startswith("the pause fence refused")),
          ([], True))
    check("F15.11: and the refusal halts like a failed pause", (verdict(report)[0], "pb@x.example" in sl.payloads),
          (1, False))
    dev = _mag("c-dev", "dev-e2e/sales/readback-check")
    camps = {**CAMPAIGNS, "c-dev": dev}
    REQ["c-dev"] = list(ss.PER_LEAD_VARS)
    NAME["c-dev"] = dev["name"]
    sl = _Smartlead(camps, alter={"pd@x.example": {"email_3": "x"}})
    report, _, sl, _, _ = _run([(_pl("pd", _campaign=dev["name"]), "c-dev")], provider=sl)
    check("F15.11: a dev-e2e/ campaign may be paused", (sl.paused, _stops(report)),
          ([("c-dev", "pd@x.example")], {"pd": "push:readback_paused"}))


def test_one_dispatch_carries_every_lane_byte_identical() -> None:
    lanes = [(_pod("pod1"), "c-pod"), (_con("con1"), "c-con"), (_li("li1"), "c-li")]
    alone, _, sl_alone, li_alone, _ = _run(copy.deepcopy(lanes))
    mixed, _, sl_mixed, li_mixed, _ = _run(copy.deepcopy(lanes) + [(_pl("pa"), "c-mag"), (_pl("pd", status="draft"), "c-mag")])
    check("F23.2: one run pushes podcast, content, LinkedIn and per-lead picks",
          sorted(sl_mixed.payloads), ["con1@x.example", "pa@x.example", "pod1@x.example"])
    check("F20/F23.2: the podcast payload is byte-identical to a podcast-only run",
          json.dumps(sl_mixed.payloads["pod1@x.example"], sort_keys=True),
          json.dumps(sl_alone.payloads["pod1@x.example"], sort_keys=True))
    check("the content payload is byte-identical",
          json.dumps(sl_mixed.payloads["con1@x.example"], sort_keys=True),
          json.dumps(sl_alone.payloads["con1@x.example"], sort_keys=True))
    check("the LinkedIn payload is byte-identical",
          json.dumps(li_mixed.add_lead_payloads, sort_keys=True), json.dumps(li_alone.add_lead_payloads, sort_keys=True))
    check("a podcast-only run carries no per-lead lines", per_lead_lines(alone, apply=True), [])


def test_dry_run_and_summary_lines() -> None:
    people = [(_pl("pa"), "c-mag"), (_pl("pr", status="rejected"), "c-mag"), (_pod("pod1"), "c-pod")]
    report, attio, sl, _, _ = _run(people, dry_run=True)
    check("dry: nothing read back, nothing paused", (sl.reads, sl.paused), ([], []))
    check("dry: per_lead.sends lists the would-push", [s["record_id"] for s in report["per_lead"]["sends"]], ["pa"])
    lines = per_lead_lines(report, apply=False)
    check("F15.1: the DRY_ONLY gate line",
          "PER-LEAD 1 would push · rejected 1 · invalid 0 · magnet repeat 0 · stale 0 · campaign_retired 0"
          in lines, True)
    check("the DS-5 summary line and the paused line",
          (lines[0], lines[2]), ("PER-LEAD 1 would push · held review 0 · invalid 0 · magnet repeat 0",
                                 "PER-LEAD paused 0"))


def test_rendered_ids_from_the_review_report_and_persisted_fields() -> None:
    before = real_runs_snapshot()
    with isolated_runs() as tmp:
        runs = os.path.join(tmp, "ingest")
        os.makedirs(runs, exist_ok=True)
        json.dump({"applied": True, "started": "2026-10-26T10:00:00Z", "partial": False,
                   "report": {"review": {"renders": [{"record_id": "pa"}, {"record_id": "pb"}]}}},
                  open(os.path.join(runs, f"2026-10-26-{B}-review.json"), "w"))
        people = [(_pl("pa"), "c-mag"), (_pl("pb"), "c-mag"), (_pl("px"), "c-mag"), (_pod("pod1"), "c-pod")]
        sl = _Smartlead(CAMPAIGNS, alter={"pb@x.example": {"email_2": "x"}})
        report, *_ = _run(people, provider=sl, rendered=None, report_dir=runs, label=f"{B}-dispatch")
        # rendered=None in _run means "every person"; run again reading the report.
        people2 = [(_pl("pa"), "c-mag"), (_pl("px"), "c-mag")]
        p2 = [p for p, _ in people2]
        attio = _FakeAttio(p2, [_company(f"co-{x}", name="Atrium Management Company") for x in ("pa", "px")], [],
                           dry_run=False)
        d = Dispatcher(attio, _Smartlead(CAMPAIGNS), icp=_ICP, linkedin_provider=_FakeUnipile(LI_CAMPAIGNS))
        d.sleep = lambda s: None
        rep2 = d.execute(_routing(people2), write_run_report=False, batch=B)
        check("rendered_ids read from report.newest('review', batch) when not passed",
              (_stops(rep2), rep2["per_lead"]["review_report"].endswith(f"{B}-review.json")),
              ({"px": "push:per_lead_stale"}, True))
        from . import report as report_mod
        path = report_mod.newest("dispatch", B)
        d_ = json.load(open(path))
        r = d_["report"]
        check("F23.10: the applied report holds per_lead.sends with every frozen field",
              sorted(r["per_lead"]["sends"][0]), sorted(["record_id", "email", "campaign_id", "campaign", "hook_id",
                                                         "magnet_id", "config_version", "subject_1"]))
        check("F23.10: held, paused and pushed_by_lane under report",
              (r["per_lead"]["paused"], r["pushed_by_lane"], r["batch"]),
              ([{"email": "pb@x.example", "field": "email_2"}], {"sales": 2, "podcast": 1}, B))
        check("F23.10: nothing per-lead at the top level", ("per_lead" in d_, "pushed_by_lane" in d_), (False, False))
        check("the label <B>-dispatch", os.path.basename(path), f"{report['run_report'].split('/')[-1]}")
    check("never touched the real runs directory", real_runs_snapshot(), before)


def test_rerun_pushes_only_the_fixed_straggler() -> None:
    before = real_runs_snapshot()
    with isolated_runs() as tmp:
        runs = os.path.join(tmp, "ingest")
        broken = _pl("pz", review_email="Campaign: c\n\nHi Pz,\n\nno subject line")
        people = [(_pl("pa"), "c-mag"), (_pl("pb"), "c-mag"), (broken, "c-mag")]
        sl = _Smartlead(CAMPAIGNS)
        report1, attio1, sl, _, _ = _run(people, provider=sl, report_dir=runs, label=f"{B}-dispatch")
        check("run 1: the broken Subject is held per_lead_invalid", _stops(report1), {"pz": "push:per_lead_invalid"})
        fixed = _pl("pz")
        enrollments = [{"id": {"record_id": f"enr-new-{pid}"}, "values": {
            "person": [{"target_record_id": pid}], "campaign_name": [{"value": MAG_NAME}],
            "smartlead_campaign_id": [{"value": "c-mag"}], "provider": [{"value": "smartlead"}],
            "outcome": [{"option": {"title": "Active"}}], "magnet_id": [{"value": "90"}]}}
            for pid in ("pa", "pb")]
        sl2 = _Smartlead(CAMPAIGNS)
        report2, _, sl2, _, _ = _run([(_pl("pa"), "c-mag"), (_pl("pb"), "c-mag"), (fixed, "c-mag")],
                                     enrollments=enrollments, provider=sl2, report_dir=runs, label=f"{B}-dispatch")
        check("F23.9: the rerun pushes only the fixed straggler; the rest are already_enrolled",
              (sorted(sl2.payloads), _stops(report2)),
              (["pz@x.example"], {"pa": "push:already_enrolled", "pb": "push:already_enrolled"}))
        from . import report as report_mod
        check("F23.9: the rerun is written <B>-dispatch-2 and report.all returns both",
              [os.path.basename(p)[11:] for p in report_mod.all("dispatch", B)],
              [f"{B}-dispatch.json", f"{B}-dispatch-2.json"])
    check("never touched the real runs directory", real_runs_snapshot(), before)


TESTS = (
    test_approved_pushes_exactly_four_keys,
    test_luka_edit_goes_out_as_written,
    test_holds_and_colleague_isolation,
    test_stale_never_sends,
    test_magnet_repeat_never_sent_and_already_enrolled,
    test_use_case_token_and_assign,
    test_retired_campaigns_are_fenced,
    test_readback_mismatch_pauses_only_that_lead,
    test_readback_retry_and_fail_closed,
    test_failed_pause_halts_per_lead_pushes,
    test_pause_tolerates_a_non_json_2xx_body,
    test_pause_fence,
    test_one_dispatch_carries_every_lane_byte_identical,
    test_dry_run_and_summary_lines,
    test_rendered_ids_from_the_review_report_and_persisted_fields,
    test_rerun_pushes_only_the_fixed_straggler,
)


def main() -> int:
    for t in TESTS:
        t()
    if FAILURES:
        print(f"{len(FAILURES)} FAILED\n")
        for f in FAILURES:
            print(f"  - {f}\n")
        return 1
    print("all sales dispatch tests passed")
    return 0


if __name__ == "__main__":
    sys.exit(main())
