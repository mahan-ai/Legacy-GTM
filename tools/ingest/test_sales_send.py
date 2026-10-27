"""DS-1 (sales hook x magnet): `tools/ingest/sales_send.py`, the pieces the
per-lead render, approval, dispatch, read-back and operator CLI share.
Fixtures only, no network:

    python3 -m tools.ingest.test_sales_send
"""
from __future__ import annotations

import json
import os
import sys
import tempfile

from . import account_state, dispatch, sales_send as ss
from .referrals import to_field

FAILURES: list[str] = []


def check(label: str, got, want) -> None:
    if got != want:
        FAILURES.append(f"{label}\n     got  {got!r}\n     want {want!r}")


MAG = "sales/Leasing/L4/C-suite/11-250/magnet"
BATCH = "loop-oct26-b1"
EM, EN = chr(0x2014), chr(0x2013)
BODY = "Hi Mia,\n\nI run a small property management company. Just say yes and I'll send it.\n\nBest,\nLuka"


def html(text: str) -> str:
    """The html form Smartlead's custom fields get (referrals.to_field's html
    branch, which smartlead.html_field reproduces byte for byte, DS-4)."""
    return to_field(text, "html")


def _sv(**kw) -> dict:
    sv = {"_campaign": MAG, "_hook_id": "H93", "_magnet_id": "90", "_config_version": "oc-3f9a1c2e7d",
          "_batch": BATCH, "subject_1": "leasing calls", "email_1": BODY,
          "email_2": "Mia, one more thing on leasing calls at Atrium.",
          "email_3": "Last note from me, Mia. Happy to send it whenever it suits."}
    sv.update(kw)
    return sv


def _person(status="approved", review_email=None, sv=None, rid="m1") -> dict:
    sv = _sv() if sv is None else sv
    text = review_email if review_email is not None else ss.format_review_email(
        MAG, "H93 Who I am x 90 Walkthrough link", "pass; reads well", sv["subject_1"], sv["email_1"])
    values = {"send_vars": [{"value": json.dumps(sv)}], "review_email": [{"value": text}]}
    if status:
        values["hook_status"] = [{"option": {"title": status}}]
    return {"id": {"record_id": rid}, "values": values}


def _hold(person, sv=None, *, batch=BATCH, rendered=("m1",), sent=frozenset(), campaign=MAG):
    return ss.per_lead_hold(person, _sv() if sv is None else sv, campaign, sent_magnets=sent,
                            batch=batch, rendered_ids=set(rendered))


# ---------------------------------------------------------------- the parse

def test_parse() -> None:
    text = ss.format_review_email(MAG, "H93 x 90", "pass", "leasing calls", BODY)
    check("format: the 3 headers, blank, Subject, blank, body",
          text.split("\n")[:6], [f"Campaign: {MAG}", "Pair: H93 x 90", "Verifier: pass", "",
                                 "Subject: leasing calls", ""])
    check("round trip: format then parse", ss.parse_review_email(text), ("leasing calls", BODY))
    check("no header lines at all", ss.parse_review_email(f"Subject: s\n\n{BODY}"), ("s", BODY))
    check("Variant A header skipped", ss.parse_review_email(f"Campaign: c\nVariant A\nSubject: s\n\nb"), None)
    check("Variant A: line skipped", ss.parse_review_email(f"Campaign: c\nVariant A: x\nSubject: s\n\nb"),
          ("s", "b"))
    check("case-insensitive headers and Subject",
          ss.parse_review_email("CAMPAIGN: c\npair: p\nverifier: v\n\nsubject:  hi there \n\nbody"),
          ("hi there", "body"))
    crlf = text.replace("\n", "\r\n") + "   \r\n"
    check("CRLF becomes LF, lines right-stripped", ss.parse_review_email(crlf), ("leasing calls", BODY))
    check("no Subject line: None", ss.parse_review_email(f"Campaign: c\n\n{BODY}"), None)
    check("empty subject: None", ss.parse_review_email("Campaign: c\n\nSubject:   \n\nbody"), None)
    check("empty body: None", ss.parse_review_email("Campaign: c\n\nSubject: s\n\n   \n"), None)
    check("None and blank: None", (ss.parse_review_email(None), ss.parse_review_email("")), (None, None))
    edit = text.replace("I run a small", "Quick one? I run a small, small, small")
    check("a Luka-style edit parses to his words, byte for byte",
          ss.parse_review_email(edit)[1], BODY.replace("I run a small", "Quick one? I run a small, small, small"))
    body_with_header_words = "Campaign: is a word Luka may type.\n\nPair: so is this. {{oops}}"
    check("header-like lines and braces INSIDE the body are his words, kept",
          ss.parse_review_email(f"Subject: s\n\n{body_with_header_words}"), ("s", body_with_header_words))
    note = "pass; reason one\nreason two;\r\nreason three"
    t = ss.format_review_email(MAG, "H93\nx 90", note, "leasing calls", BODY)
    check("F13.9: a 3-reason note holding newlines is flattened to one Verifier line",
          t.split("\n")[:3], [f"Campaign: {MAG}", "Pair: H93 x 90", "Verifier: pass; reason one reason two; reason three"])
    check("F13.9: and the parse still returns the subject and body", ss.parse_review_email(t),
          ("leasing calls", BODY))


# ----------------------------------------------------------------- the fill

def _build(**kw):
    args = dict(campaign_name=MAG, hook_id="H93", magnet_id="90", config_version="oc-1", batch=BATCH,
                subject_1="{{first_name}}, leasing calls", email_1="Hi {{first_name}},\n\nline. {{ first_name }}!",
                email_2_template="{{firstName}}, at {{company}} about {{listing_name}}.",
                email_3_template="Bye {{first_name}}.",
                values={"first_name": "David", "company": "Atrium", "listing_name": "234 Happy Day Rd"})
    args.update(kw)
    return ss.build_send_vars(**args)


def test_fill() -> None:
    sv, unfilled = _build()
    check("keys exactly the frozen send_vars keys", sorted(sv), sorted(ss.SEND_VARS_KEYS))
    check("frozen key list", sorted(ss.SEND_VARS_KEYS),
          ['_batch', '_campaign', '_config_version', '_hook_id', '_magnet_id', 'email_1', 'email_2',
           'email_3', 'subject_1'])
    check("subject and email_1: first name filled", (sv["subject_1"], sv["email_1"]),
          ("David, leasing calls", "Hi David,\n\nline. David!"))
    check("email_2: first name, short company, listing", sv["email_2"], "David, at Atrium about 234 Happy Day Rd.")
    check("nothing unfilled", unfilled, [])
    check("ids and batch as strings", (sv["_hook_id"], sv["_magnet_id"], sv["_batch"], sv["_campaign"]),
          ("H93", "90", BATCH, MAG))
    check("never an _expires_at", "_expires_at" in sv, False)
    sv, unfilled = _build(subject_1="leasing at {{company}}")
    check("subject_1 gets only {{first_name}}: a {{company}} there is left and listed",
          (sv["subject_1"], unfilled), ("leasing at {{company}}", ["company"]))
    sv, unfilled = _build(email_2_template="Hi {{company_name}} team.")
    check("{{company_name}} (the full name) is never a fill source", unfilled, ["company_name"])
    sv, unfilled = _build(values={"first_name": "", "company": "Atrium"})
    check("a blank value leaves the token and lists it", "first_name" in unfilled, True)
    sv, unfilled = _build(email_3_template="Bye {{RANDOM|a|b}}.")
    check("a brace that is not a token is listed too", unfilled, ["{{"])
    sv, _ = _build(email_2_template="{{company}} rocks.", values={"first_name": "Al", "company": "Atrium"})
    check("company fills from values only", sv["email_2"], "Atrium rocks.")
    pv = ss.per_lead_vars(ss.format_review_email(MAG, "p", "n", "edited subject", "edited body"), _sv())
    check("per_lead_vars: exactly the 4 keys, from the review email and send_vars",
          (sorted(pv), pv["subject_1"], pv["email_1"], pv["email_2"]),
          (sorted(ss.PER_LEAD_VARS), "edited subject", "edited body", _sv()["email_2"]))
    try:
        ss.per_lead_vars("no subject here", _sv())
        check("per_lead_vars raises on an unparseable review_email", "no raise", "ValueError")
    except ValueError:
        pass
    check("followup_problems", [ss.followup_problems(t) for t in
                                ("fine.", "", "a {{b}}", f"a {EM} b", f"a {EN} b", "x }} y")],
          [[], ["empty"], ["leftover braces"], ["dash"], ["dash"], ["leftover braces"]])
    check("enrollment_values", ss.enrollment_values(_sv()),
          {"hook_id": "H93", "magnet_id": "90", "config_version": "oc-3f9a1c2e7d"})
    check("enrollment_magnet", (ss.enrollment_magnet({"values": {"magnet_id": [{"value": " 24 "}]}}),
                                ss.enrollment_magnet({"values": {}})), ("24", ""))


# ----------------------------------------------------------------- the gate

def test_hold_branches_and_order() -> None:
    ok = _person()
    check("approved, fresh, rendered: None (it goes)", _hold(ok), None)
    past = _sv(_expires_at="2000-01-01T00:00:00Z")
    check("approved with a past _expires_at: None (never read)", _hold(_person(sv=past), past), None)
    cases = [
        ("1 no send_vars", _person(), {}, {}, "push:review_pending"),
        ("1 send_vars for another campaign", _person(), _sv(_campaign="sales/x/slow-listing"), {},
         "push:review_pending"),
        ("2 rejected", _person(status="rejected"), None, {}, "push:review_rejected"),
        ("3 stale: another batch", _person(), _sv(_batch="loop-oct20-b1"), {}, "push:per_lead_stale"),
        ("3 stale: not in rendered_ids", _person(), None, {"rendered": ()}, "push:per_lead_stale"),
        ("3 stale: no --batch at all", _person(), None, {"batch": None}, "push:per_lead_stale"),
        ("4 draft", _person(status="draft"), None, {}, "push:review_pending"),
        ("4 none (reject_drafts)", _person(status="none"), None, {}, "push:review_pending"),
        ("4 blank status", _person(status=None), None, {}, "push:review_pending"),
        ("5 blank _hook_id", _person(), _sv(_hook_id=""), {}, "push:per_lead_invalid"),
        ("5 missing _magnet_id", _person(), {k: v for k, v in _sv().items() if k != "_magnet_id"}, {},
         "push:per_lead_invalid"),
        ("5 blank _config_version", _person(), _sv(_config_version=" "), {}, "push:per_lead_invalid"),
        ("6 no Subject line", _person(review_email="Campaign: c\n\n" + BODY), None, {},
         "push:per_lead_invalid"),
        ("6 empty body", _person(review_email="Subject: s\n\n"), None, {}, "push:per_lead_invalid"),
        ("7 leftover braces in email 2", _person(), _sv(email_2="Hi {{company}}."), {}, "push:per_lead_invalid"),
        ("7 empty email 3", _person(), _sv(email_3=""), {}, "push:per_lead_invalid"),
        ("7 em dash in email 2", _person(), _sv(email_2=f"a {EM} b."), {}, "push:per_lead_invalid"),
        ("8 magnet already sent", _person(), None, {"sent": frozenset({"90"})}, "push:magnet_already_sent"),
    ]
    for label, person, sv, kw, want in cases:
        got = _hold(person, sv, **kw)
        check(f"hold {label}", got[0] if got else None, want)
    order = [
        ("rejected beats stale", _person(status="rejected"), _sv(_batch="old"), "push:review_rejected"),
        ("stale beats draft (an old round's draft is named stale, F23.5)", _person(status="draft"),
         _sv(_batch="old"), "push:per_lead_stale"),
        ("draft beats invalid ids", _person(status="draft"), _sv(_hook_id=""), "push:review_pending"),
        ("invalid ids beat a broken Subject", _person(review_email="no subject"), _sv(_hook_id=""),
         "push:per_lead_invalid"),
        ("invalid beats magnet repeat", _person(), _sv(email_2=""), "push:per_lead_invalid"),
    ]
    for label, person, sv, want in order:
        got = _hold(person, sv, sent=frozenset({"90"}))
        check(f"order: {label}", got[0] if got else None, want)
    check("the why names the batch on stale", "loop-oct20-b1" in _hold(_person(), _sv(_batch="loop-oct20-b1"))[1],
          True)


def test_no_content_checks_on_luka_edits() -> None:
    """A5: no code checks on Luka's approved body; only the Subject split."""
    rule_breaker = ("Quick one? would you want me to send it? " + "word " * 40 + "{{first_name}} "
                    f"Campaign: not a header here {EM} and an em dash too.")
    text = ss.format_review_email(MAG, "p", "n", "AI subject? sure", rule_breaker)
    check("a rule-breaking approved edit goes (None)", _hold(_person(review_email=text)), None)
    check("and its words are sent exactly", ss.per_lead_vars(text, _sv())["email_1"], rule_breaker)


# ------------------------------------------------------------- the names

def test_names_and_constants() -> None:
    check("SV_CAMPAIGN pinned to dispatch", ss.SV_CAMPAIGN, dispatch.SV_CAMPAIGN)
    check("person field names pinned to dispatch",
          (ss.SEND_VARS, ss.REVIEW_EMAIL, ss.HOOK_STATUS, ss.DRAFT, ss.APPROVED, ss.REJECTED),
          (dispatch.SEND_VARS, dispatch.REVIEW_EMAIL, dispatch.HOOK_STATUS, dispatch.DRAFT,
           dispatch.APPROVED, dispatch.REJECTED))
    check("Never sent pinned", (ss.NEVER_SENT, account_state.NEVER_SENT_OUTCOME,
                                dispatch.PUSH_FAILED_ENROLLMENT_OUTCOME), ("Never sent",) * 3)
    check("MAGNET_TOKEN", ss.MAGNET_TOKEN, "magnet")
    check("PER_LEAD_VARS", ss.PER_LEAD_VARS, ("subject_1", "email_1", "email_2", "email_3"))
    check("hidden keys", (ss.SV_HOOK, ss.SV_MAGNET, ss.SV_CONFIG, ss.SV_BATCH),
          ("_hook_id", "_magnet_id", "_config_version", "_batch"))
    try:
        from . import copy_doc
        if hasattr(copy_doc, "PER_LEAD_TOKENS"):
            check("copy_doc.PER_LEAD_TOKENS pinned equal (W5)", tuple(copy_doc.PER_LEAD_TOKENS),
                  ss.PER_LEAD_VARS)
    except ImportError:
        pass
    check("RETIRED_SALES_CAMPAIGNS: the 5 legacy ids", sorted(ss.RETIRED_SALES_CAMPAIGNS),
          ["4086413", "4086417", "4091651", "4091654", "4091659"])
    check("the 4 prod magnet campaigns", ss.PROD_MAGNET_CAMPAIGNS,
          ("sales/Leasing/L4/C-suite/11-250/magnet", "sales/Leasing/L3/Head/11-250/magnet",
           "sales/Leasing/L2/Manager/11-250/magnet", "sales/Leasing/L1/Agent/11-250/magnet"))
    magnet = {n: ss.is_magnet_campaign(n) for n in (
        MAG, "sales/Leasing/L1/Agent/11-250/magnet", "dev-e2e/sales/magnet", "sales/x/MAGNET",
        "dev-e2e/sales/render-check", "dev-e2e/sales/readback-check", "sales/Leasing/L4/C-suite/11-250/slow-listing",
        "li/sales/L4/luka/note", "", None)}
    check("is_magnet_campaign on prod and dev names", magnet, {
        MAG: True, "sales/Leasing/L1/Agent/11-250/magnet": True, "dev-e2e/sales/magnet": True,
        "sales/x/MAGNET": True, "dev-e2e/sales/render-check": False, "dev-e2e/sales/readback-check": False,
        "sales/Leasing/L4/C-suite/11-250/slow-listing": False, "li/sales/L4/luka/note": False, "": False,
        None: False})
    check("dispatch.use_case_token is None for a magnet campaign (never the source)",
          dispatch.use_case_token(MAG), None)
    pause = {n: ss.pause_allowed(n) for n in ss.PROD_MAGNET_CAMPAIGNS + (
        "dev-e2e/sales/readback-check", "dev-e2e/sales/magnet", "sales/Leasing/L4/C-suite/11-250/slow-listing",
        "sales/other/magnet", "podcast/Leasing/L4/C-suite/11-250/guest-invite", "", None)}
    check("pause fence: the 4 names and dev-e2e/ only",
          [n for n, ok in pause.items() if ok],
          list(ss.PROD_MAGNET_CAMPAIGNS) + ["dev-e2e/sales/readback-check", "dev-e2e/sales/magnet"])
    good = ["lukaeric+e2e-s1-l4@naironapp.com", "luka.eric+e2e-d1-rb@naironteam.com",
            "luka+e2e-s2-a@naironworks.com", "lukaeric+e2e-x@getnairon.com", "LukaEric+E2E-S1-L4@NaironApp.com"]
    bad = ["lukaeric+s1@naironapp.com", "lukaeric+e2e-s1@gmail.com", "someone@example.com",
           "luka2+e2e-s1@naironapp.com", "lukaeric+e2e-@naironapp.com", "lukaeric+e2e-s1@naironapp.com.evil.com",
           "lukaeric+e2e-" + "a" * 49 + "@naironapp.com", "", None]
    check("E2E_ADDRESS_RE positive cases", [e for e in good if not ss.is_e2e(e)], [])
    check("E2E_ADDRESS_RE negative cases", [e for e in bad if ss.is_e2e(e)], [])
    check("uses_per_lead_copy", (ss.uses_per_lead_copy({"subject_1", "email_1", "email_2", "email_3"}),
                                 ss.uses_per_lead_copy(["email_1"]),
                                 ss.uses_per_lead_copy({"firstName", "outreach_hook"}),
                                 ss.uses_per_lead_copy(None)), (True, True, False, False))
    per_lead = {"seg / a": {"campaigns": ["c1"], "require": ["subject_1", "email_1", "email_2", "email_3"]},
                "people": ["p1"], "person_campaign": {"p1": "c1"}}
    by_cid = {"seg / a": {"campaigns": ["c1"], "require": ["firstName"],
                          "require_by_campaign": {"c1": ["email_1"]}}}
    legacy = {"seg / a": ["c1"], "seg / b": {"campaigns": ["c2"], "require": ["firstName", "outreach_hook"]},
              "people": ["subject_1"]}
    check("routing_has_per_lead", (ss.routing_has_per_lead(per_lead), ss.routing_has_per_lead(by_cid),
                                   ss.routing_has_per_lead(legacy), ss.routing_has_per_lead(None)),
          (True, True, False, False))


# ------------------------------------------------------------- the read-back

class _Lead:
    """A fake Smartlead read: `rows` is the sequence of answers to
    `GET /leads/?email=` (a dict row, None, or an Exception to raise)."""

    def __init__(self, *rows):
        self.rows = list(rows)
        self.reads = 0

    def _request(self, method, path, body=None, params=None):
        assert (method, path) == ("GET", "/leads/") and params and params.get("email")
        self.reads += 1
        row = self.rows.pop(0) if self.rows else None
        if isinstance(row, Exception):
            raise row
        return row


def _fields(pv: dict, **override) -> dict:
    out = {"subject_1": pv["subject_1"], **{k: html(pv[k]) for k in ("email_1", "email_2", "email_3")}}
    out.update(override)
    return {"id": 77, "email": "m1@x.example", "custom_fields": out}


def test_readback() -> None:
    pv = ss.per_lead_vars(ss.format_review_email(MAG, "p", "n", "R&D <subject>",
                                                 "Tom & Jerry <b>bold\n\n\n\nnew para"), _sv())
    sleeps: list = []
    p = _Lead(_fields(pv))
    r = ss.readback_lead(p, "m1@x.example", pv, html=html, sleep=sleeps.append)
    check("equal: ok, no retry", (r["ok"], r["field"], r["tries"], sleeps, r["keys"], r["underscore_keys"]),
          (True, None, 1, [], 4, []))
    check("equal is html_field equality for & < and a triple blank line, raw subject",
          (r["fields"], html("a & b <c")), ({k: True for k in ss.PER_LEAD_VARS}, "<p>a &amp; b &lt;c</p>"))
    p = _Lead(_fields(pv, email_2=html("altered")))
    r = ss.readback_lead(p, "m1@x.example", pv, html=html, sleep=sleeps.append)
    check("one altered field: not ok, names it, no retry", (r["ok"], r["field"], r["tries"], sleeps),
          (False, "email_2", 1, []))
    p = _Lead(_fields(pv, email_1=pv["email_1"]))
    r = ss.readback_lead(p, "m1@x.example", pv, html=html, sleep=sleeps.append)
    check("plain text where html is expected is a mismatch (byte for byte)", (r["ok"], r["field"]),
          (False, "email_1"))
    p = _Lead(_fields(pv, subject_1=html(pv["subject_1"])))
    r = ss.readback_lead(p, "m1@x.example", pv, html=html, sleep=sleeps.append)
    check("the subject is compared raw", r["field"], "subject_1")
    sleeps.clear()
    p = _Lead(None, _fields(pv))
    r = ss.readback_lead(p, "m1@x.example", pv, html=html, sleep=sleeps.append)
    check("not visible first: one retry after 5 s, then equal", (r["ok"], r["tries"], sleeps, p.reads),
          (True, 2, [5], 2))
    sleeps.clear()
    p = _Lead(RuntimeError("503"), RuntimeError("503"))
    r = ss.readback_lead(p, "m1@x.example", pv, html=html, sleep=sleeps.append)
    check("a read that fails twice fails closed", (r["ok"], r["field"], r["tries"], sleeps, "503" in r["error"]),
          (False, "unreadable", 2, [5], True))
    p = _Lead({"data": [{"id": 1, "custom_fields": None}]}, {"data": []})
    r = ss.readback_lead(p, "m1@x.example", pv, html=html, sleep=lambda s: None)
    check("no custom_fields twice: unreadable", (r["ok"], r["field"]), (False, "unreadable"))
    p = _Lead({"data": [_fields(pv, _campaign=MAG)]})
    r = ss.readback_lead(p, "m1@x.example", pv, html=html, sleep=lambda s: None)
    check("a `_` key is reported (READBACK prints _keys), the 4 fields still decide",
          (r["ok"], r["underscore_keys"]), (True, ["_campaign"]))

    class _Reader:
        def lead_by_email(self, email):
            return _fields(pv)
    check("a provider with lead_by_email is read through it",
          ss.readback_lead(_Reader(), "m1@x.example", pv, html=html)["ok"], True)


# ------------------------------------------------- archive and review report

def test_archive_and_review_report() -> None:
    from . import report as report_mod
    with tempfile.TemporaryDirectory() as d:
        arch = os.path.join(d, "archived-batches.json")
        check("no archive file: nothing archived", ss.archive_refusal(["b1"], arch), None)
        json.dump({"cursor-oct23a-b1": "retired whole", "e2e-s1-x": "stage 1 exerciser"}, open(arch, "w"))
        check("an archived batch is refused with the frozen line", ss.archive_refusal(["cursor-oct23a-b1"], arch),
              "REFUSED: cursor-oct23a-b1 is archived (retired whole); nothing read or sent")
        check("a call naming several batches is refused whole",
              ss.archive_refusal(["loop-b1", "e2e-s1-x"], arch),
              "REFUSED: e2e-s1-x is archived (stage 1 exerciser); nothing read or sent")
        check("live batches pass", ss.archive_refusal(["loop-b1", "loop-b2"], arch), None)
        open(arch, "w").write("{not json")
        check("an unreadable archive refuses (fail closed)",
              (ss.archive_refusal(["loop-b1"], arch) or "").startswith("REFUSED: archived-batches.json unreadable"),
              True)
        check("the real archive path is the batch workflow's",
              ss.ARCHIVE_PATH.endswith(os.path.join("context", "process", "workflows", "batch",
                                                    "archived-batches.json")), True)

        runs = os.path.join(d, "runs")
        os.makedirs(runs)

        def write(name, **doc):
            json.dump(doc, open(os.path.join(runs, name), "w"))
        check("no review report: missing", ss.review_report(BATCH, runs)[2], "missing")
        write(f"2026-10-26-{BATCH}-review.json", applied=True, started="2026-10-26T10:00:00Z", partial=True,
              report={"review": {"renders": [{"record_id": "m1"}]}})
        check("partial: true is partial", ss.review_report(BATCH, runs)[2], "partial")
        write(f"2026-10-26-{BATCH}-review-2.json", applied=True, started="2026-10-26T11:00:00Z",
              report={"review": None})
        check("a report with no renders list is partial", ss.review_report(BATCH, runs)[2], "partial")
        write(f"2026-10-26-{BATCH}-review-3.json", applied=True, started="2026-10-26T12:00:00Z", partial=False,
              report={"review": {"renders": [{"record_id": "m1"}, {"record_id": "m2"}]}})
        path, doc, problem = ss.review_report(BATCH, runs)
        check("complete: the newest, its rendered_ids", (os.path.basename(path), problem, ss.rendered_ids(doc)),
              (f"2026-10-26-{BATCH}-review-3.json", None, {"m1", "m2"}))
        write(f"2026-10-26-{BATCH}-review-4.json", applied=False, started="2026-10-26T13:00:00Z",
              report={"review": {"renders": []}})
        check("a dry render never becomes the newest", os.path.basename(ss.review_report(BATCH, runs)[0]),
              f"2026-10-26-{BATCH}-review-3.json")

        plans = os.path.join(d, "plans")
        os.makedirs(plans)
        json.dump({"seg": {"campaigns": ["c1"], "require": list(ss.PER_LEAD_VARS)}},
                  open(os.path.join(plans, f"2026-10-06-{BATCH}-final-routing.json"), "w"))
        json.dump({"seg": {"campaigns": ["c2"], "require": ["firstName"]}},
                  open(os.path.join(plans, "2026-10-06-pod-b2-final-routing.json"), "w"))
        json.dump({"nobody": "here"}, open(arch, "w"))
        saved = report_mod.RUNS_DIR
        report_mod.RUNS_DIR = None
        try:
            code, lines = ss.gate("2026-10-06", [BATCH, "pod-b2"], runs=plans, directory=runs, archive_path=arch)
            check("gate: a complete review report passes; no per-lead picks passes", code, 0)
            check("gate: says why", [l.split(":")[0] for l in lines], [BATCH, "pod-b2"])
            code, lines = ss.gate("2026-10-06", ["new-b9"], runs=plans, directory=runs, archive_path=arch)
            check("gate: no routing file is a line, never a refusal", (code, "no readable" in lines[0]), (0, True))
            json.dump({"seg": {"campaigns": ["c1"], "require": ["email_1"]}},
                      open(os.path.join(plans, "2026-10-06-new-b9-final-routing.json"), "w"))
            code, lines = ss.gate("2026-10-06", ["new-b9"], runs=plans, directory=runs, archive_path=arch)
            check("gate: per-lead picks and no review report: the frozen refusal, exit 2", (code, lines),
                  (2, ["REFUSED: new-b9 has per-lead drafts but no matching review report: "
                       "re-run review render --apply"]))
            json.dump({"pod-b2": "scrapped"}, open(arch, "w"))
            code, lines = ss.gate("2026-10-06", [BATCH, "pod-b2"], runs=plans, directory=runs, archive_path=arch)
            check("gate: an archived batch refuses the whole call, exit 2", (code, lines),
                  (2, ["REFUSED: pod-b2 is archived (scrapped); nothing read or sent"]))
        finally:
            report_mod.RUNS_DIR = saved


TESTS = (test_parse, test_fill, test_hold_branches_and_order, test_no_content_checks_on_luka_edits,
         test_names_and_constants, test_readback, test_archive_and_review_report)


def main() -> int:
    for t in TESTS:
        t()
    if FAILURES:
        print(f"{len(FAILURES)} FAILED\n")
        for f in FAILURES:
            print(f"  - {f}\n")
        return 1
    print("all sales_send tests passed")
    return 0


if __name__ == "__main__":
    sys.exit(main())
