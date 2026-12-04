"""Riverwell seller batches from a lead CSV: selftest with fakes, no network.

  python3 -m tools.riverwell.test_sellers_csv
  python3 -m tools.riverwell.sellers_csv --selftest
"""
from __future__ import annotations

import csv
import datetime as dt
import os
import tempfile

from tools.ingest import report as report_mod
from tools.ingest.smartlead import lead_body
from tools.riverwell import sellers as S
from tools.riverwell import sellers_csv as C

NOW = dt.datetime(2026, 11, 24, 9, 0, tzinfo=dt.timezone.utc)
TPL = {"subject": "A: Order records at {company}\nB: AI companies are buying manufacturing data\nC: Any offers yet?",
       "email_1": "Hi {first_name},\n\nCurious about {company}? Companies with 60 to 200 staff are getting offers "
                  "between $300K and $1.2M.\n\nLuka",
       "email_2": "Hi {first_name},\n\nAfter {years} years in business, {company} has data.\n\nLuka",
       "status": "approved"}
CSV_HDR = ["batch", "niche", "project", "first_name", "last_name", "title", "email", "company", "website", "staff",
           "city", "state", "founded", "years", "founded_from", "person_linkedin", "company_linkedin",
           "email_source", "source_list", "confirmed_on_linkedin", "blurb"]


def templates(**over):
    return {p.tab: {"project": p.tab, **TPL, **over.get(p.code, {})} for p in S.PROJECTS}


def rec(i, project="manufacturing", **kw):
    base = {"batch": "A", "niche": "mfg", "project": project, "first_name": f"Ann{i}", "last_name": "Lee",
            "title": "CEO", "email": f"ann{i}@co{i}.com", "company": f"Acme{i} Industries, Inc.",
            "website": f"https://www.co{i}.com", "staff": "120", "city": "Austin", "state": "TX",
            "founded": "1990", "years": "36", "source_list": "Exa list", "email_source": "findymail",
            "blurb": f"Acme{i} makes parts."}
    base.update(kw)
    return base


class FakeLook:
    def __init__(self, held=(), blocks=None):
        self.held, self.blocks, self.calls = set(held), dict(blocks or {}), []

    def holding(self, email):
        self.calls.append(email)
        return {"999"} if email in self.held else set()

    def colleague_block(self, domain, emails, now):
        return self.blocks.get(domain)


class FakeSL:
    def __init__(self, held=(), refuse=()):
        self.held, self.refuse, self.added = set(held), set(refuse), []

    def campaigns_holding(self, emails):
        return {e.lower(): {"4439097"} for e in emails if e.lower() in self.held}

    def add_lead(self, cid, lead):
        if lead["email"] in self.refuse:
            return False
        self.added.append((cid, lead))
        return True


def run() -> int:
    failures: list[str] = []

    def check(label, cond):
        print(f"  {'PASS' if cond else 'FAIL'}  {label}")
        if not cond:
            failures.append(label)

    tmp = tempfile.mkdtemp(prefix="sellers-csv-test-")
    old_runs, report_mod.RUNS_DIR = report_mod.RUNS_DIR, tmp
    old_off = os.environ.get("OBSERVE_OFF")
    os.environ["OBSERVE_OFF"] = "1"
    try:
        _run(check, tmp)
    finally:
        report_mod.RUNS_DIR = old_runs
        if old_off is None:
            os.environ.pop("OBSERVE_OFF", None)
    print("\nall checks passed" if not failures else f"\n{len(failures)} FAILED")
    return 1 if failures else 0


def _run(check, tmp):
    print("subject variants")
    v = C.subject_variants(TPL["subject"])
    check("three variants A, B, C in order", [x[0] for x in v] == ["A", "B", "C"])
    check("variant text has no 'A:' prefix", v[0][1] == "Order records at {company}")
    check("a plain subject is one variant A", C.subject_variants("records at {company}") == [("A", "records at {company}")])
    for bad in ("A: x\nA: y", "A: x\nplain line"):
        try:
            C.subject_variants(bad)
            check(f"refuses {bad!r}", False)
        except S.Refused:
            check(f"refuses {bad!r}", True)

    print("csv rows")
    r = C.csv_row(rec(1), label="A24", n=7)
    check("contact id = label-code-number", r["contact_id"] == "A24-MD-0007")
    check("project word maps to the Templates project", r["project"] == "Manufacturers and distributors")
    check("company is the short name", r["company"] == "Acme1" and r["company_full"] == "Acme1 Industries, Inc.")
    check("domain is the bare website", r["domain"] == "co1.com")
    check("email lowercased, US market", r["real_email"] == "ann1@co1.com" and r["country"] == "United States")
    try:
        C.csv_row(rec(1, project="bakeries"), label="A24", n=1)
        check("unknown project refuses", False)
    except S.Refused:
        check("unknown project refuses", True)
    path = os.path.join(tmp, "in.csv")
    with open(path, "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=[h for h in CSV_HDR if h != "years"])
        w.writeheader()
    try:
        C.read_csv(path, label="A24")
        check("a CSV without years refuses", False)
    except S.Refused:
        check("a CSV without years refuses", True)

    print("build")
    rows = [C.csv_row(rec(i), label="A24", n=i) for i in range(1, 8)]
    rows.append(C.csv_row(rec(8, email="ann1@co1.com", website="co1.com"), label="A24", n=8))     # same company
    rows.append(C.csv_row(rec(9, years=""), label="A24", n=9))                                   # no years
    rows.append(C.csv_row(rec(10, email="held@co10.com"), label="A24", n=10))                    # in Smartlead
    rows.append(C.csv_row(rec(11, email="old@co11.com"), label="A24", n=11))                     # already in tab
    rows.append(C.csv_row(rec(12, website="co12.com"), label="A24", n=12))                       # colleague recent
    rows.append(C.csv_row(rec(13, project="games"), label="A24", n=13))                          # template refused
    tab = [{"contact_id": "B3-MD-0001", "email": "old@co11.com", "website": "co11.com", "status": "added"},
           {"contact_id": "B3-MD-0002", "email": "boss@co12.com", "website": "co12.com", "status": "added"}]
    look = FakeLook(held={"held@co10.com"}, blocks={"co12.com": "colleague_recent"})
    ledger, out, refused = C.build_rows(rows, templates(GS={"status": "draft"}), tab, look, now=NOW)
    built = [x for x in out if x["status"] == "built"]
    check("ledger balances", ledger.balanced())
    check("7 built", len(built) == 7)
    check("variants rotate A,B,C,A,B,C,A", [x["subject_variant"] for x in built] == list("ABCABCA"))
    check("subject A filled with the short name", built[0]["subject"] == "Order records at Acme1")
    check("subject B is its own text", built[1]["subject"] == "AI companies are buying manufacturing data")
    check("recipient is the seller, campaign riverwell/sellers",
          all(x["recipient"] == x["real_email"] and x["campaign"] == "riverwell/sellers" for x in built))
    check("text_hash set and matches sellers.text_hash", all(x["text_hash"] == S.text_hash(x) for x in built))
    report = ledger.render()
    for code in ("company_in_batch", "hold_years", "in_smartlead", "in_tab", "colleague_recent", "template_refused"):
        check(f"stop {code} recorded", code in report)
    check("held row kept in the batch with its reason",
          any(x["status"] == "held" and x["reason"] == "hold_years" for x in out))
    check("games refused (draft template)", "Game studios" in refused)
    check("Smartlead looked up only rows about to be picked", "held@co10.com" in look.calls
          and "old@co11.com" not in look.calls)
    check("every built row passes the code rules", all(not S.code_problems(x) for x in built))

    print("the email as sent")
    t = C.email_text("Hi Ann,\n\nBody.\n\nLuka")
    check("short signature after a blank line", t.endswith("Luka\n\nLuka Erić\nManaging Director, Riverwell\nNew York · Dubai"))
    body = lead_body(C.lead_for(built[0]))
    e1 = body["lead_list"][0]["custom_fields"]["email_1"]
    check("same HTML as the 855: <p> paragraphs, <br> in the signature",
          e1.endswith("<p>Luka</p><p>Luka Erić<br>Managing Director, Riverwell<br>New York · Dubai</p>"))
    check("subject_1 and subject_variant ride as custom fields",
          body["lead_list"][0]["custom_fields"]["subject_1"] == "Order records at Acme1"
          and body["lead_list"][0]["custom_fields"]["subject_variant"] == "A")
    check("no brace and no em dash in what is sent", "{" not in e1 and "—" not in e1)
    rec_tab = C.tab_record(built[0], batch_id="b", build_date="2026-11-24")
    check("Contacts record: owner mahan, variant, full name, US",
          rec_tab["owner"] == "mahan" and rec_tab["subject_variant"] == "A" and rec_tab["name"] == "Ann1 Lee"
          and rec_tab["market"] == "United States")

    print("send")
    checked = [{**x, "check": {"result": "pass"}} for x in built]
    checked[1]["check"] = {"result": "held"}
    live = templates()
    sl = FakeSL(held={checked[2]["recipient"]})
    ledger, res = C.send_rows(checked, sl, apply=False, limit=None, campaign_id="4439097", templates_live=live)
    check("dry: ledger balances, nothing added", ledger.balanced() and not sl.added)
    check("dry: 5 would add, 1 not passed, 1 in Smartlead",
          sorted(r["result"] for r in res).count("dry:would_add") == 5
          and any(r["result"] == "skipped:not_passed" for r in res)
          and any(r["result"] == "skipped:in_smartlead" for r in res))
    sl = FakeSL(refuse={checked[3]["recipient"]})
    ledger, res = C.send_rows(checked, sl, apply=True, limit=4, campaign_id="4439097", templates_live=live)
    check("apply: limit 4 counts adds only, refused add recorded", ledger.balanced()
          and len(sl.added) == 4 and any(r["result"] == "error:add_lead_refused" for r in res)
          and any(r["result"] == "skipped:over_limit" for r in res))
    check("apply: every add goes to the campaign id given", all(cid == "4439097" for cid, _ in sl.added))
    sl = FakeSL()
    held_id = checked[0]["contact_id"]
    ledger, res = C.send_rows(checked, sl, apply=True, limit=2, campaign_id="4439097", templates_live=live,
                              hold={held_id: "staff_out_of_range"})
    by_id = {r["contact_id"]: r["result"] for r in res}
    check("hold: the row is not added, keeps its reason, does not use the limit", ledger.balanced()
          and by_id[held_id] == "held:staff_out_of_range" and len(sl.added) == 2
          and all(lead["email"] != checked[0]["recipient"] for _, lead in sl.added)
          and "held_by_owner" in ledger.render())
    for label, bad in (("an unknown id", {"A24-MD-9999": "x"}), ("a row that did not pass", {checked[1]["contact_id"]: "x"})):
        sl = FakeSL()
        try:
            C.send_rows(checked, sl, apply=True, limit=None, campaign_id="x", templates_live=live, hold=bad)
            check(f"hold: {label} refuses before any add", False)
        except S.Refused:
            check(f"hold: {label} refuses before any add", not sl.added)
    hp = os.path.join(tmp, "hold.txt")
    with open(hp, "w") as f:
        f.write(f"{held_id} staff_out_of_range\n\n")
    check("hold file: id and reason per line", C.read_hold(hp) == {held_id: "staff_out_of_range"})
    for bad in (f"{held_id}\n", f"{held_id} a\n{held_id} b\n"):
        with open(hp, "w") as f:
            f.write(bad)
        try:
            C.read_hold(hp)
            check(f"hold file refuses {bad!r}", False)
        except S.Refused:
            check(f"hold file refuses {bad!r}", True)
    print("rebuild (rows already in the tab, never added)")

    def src(i, project="Manufacturers and distributors", country="United States", flag=""):
        rec = {"_row": i, "company": f"Bolt{i} Works, Inc.", "website": f"https://bolt{i}.com", "city": "Austin",
               "state/province": "TX", "country": country, "staff": "120", "founded": "1990",
               "what_they_do": f"Bolt{i} makes parts.", "contact": f"Bo{i} Ray", "title": "CEO",
               "email": f"bo{i}@bolt{i}.com", "check_before_sending": flag}
        return S.seller_row(S.PROJECT_BY_TAB[project], rec, 2026)

    sources = {p.tab: [] for p in S.PROJECTS}
    for i, kw in ((1, {}), (2, {}), (3, {"project": "Engineering firms"}), (4, {"country": "Germany"}),
                  (6, {"flag": "ask Mahan"})):
        s = src(i, **kw)
        sources[s["project"]].append(s)
    tab = [{"_row": 10 + i, "contact_id": f"S-MD-{i:04d}", "email": f"bo{i}@bolt{i}.com", "website": f"bolt{i}.com",
            "status": st, "email_result": er, "subject_1": "old", "email_1": "old", "email_2": "old"}
           for i, st, er in ((1, "checked", ""), (2, "added", "added"), (3, "checked", ""), (4, "checked", ""),
                             (5, "checked", ""), (6, "checked", ""))]
    got = C.rebuild_rows(["S-MD-0001"], tab, sources)
    check("rebuild: matched by email, keeps the contact id", len(got) == 1 and got[0]["contact_id"] == "S-MD-0001"
          and got[0]["real_email"] == "bo1@bolt1.com" and got[0]["years"] == "36")
    for cid, why in (("S-MD-0002", "a row already added"), ("S-MD-0003", "a row the lists file under another project"),
                     ("S-MD-0004", "a row outside the US"), ("S-MD-0005", "a row whose email is not in the lists"),
                     ("S-MD-0099", "an id not in the tab")):
        try:
            C.rebuild_rows(["S-MD-0001", cid], tab, sources)
            check(f"rebuild refuses {why}", False)
        except S.Refused:
            check(f"rebuild refuses {why}", True)
    rows = C.rebuild_rows(["S-MD-0001", "S-MD-0006"], tab, sources)
    look = FakeLook(blocks={"bolt1.com": "colleague_pending"})
    ledger, out, _ = C.build_rows(rows, templates(), tab, look, now=NOW, rebuild=frozenset({"S-MD-0001", "S-MD-0006"}))
    built = [x for x in out if x["status"] == "built"]
    check("rebuild: in_tab and its own tab row do not stop it; a flagged row stops", ledger.balanced()
          and [x["contact_id"] for x in built] == ["S-MD-0001"] and "flagged" in ledger.render()
          and "in_tab" not in ledger.render() and "colleague" not in ledger.render())
    check("rebuild: new text from today's templates", built[0]["subject"] == "Order records at " + built[0]["company"]
          and built[0]["text_hash"] == S.text_hash(built[0]) and built[0]["recipient"] == "bo1@bolt1.com")
    ledger, out, _ = C.build_rows(rows[:1], templates(), tab, FakeLook(), now=NOW)
    check("without rebuild the same row stops in_tab", not out and "in_tab" in ledger.render())

    class FakeIO:
        def __init__(self):
            self.cells = []

        def update_cells(self, sid, tab_name, cells):
            self.cells += [(sid, tab_name, c) for c in cells]

    hdr = ["contact_id", "email", "status", "notes", "source", "subject_1", "email_1", "email_2", "subject_variant"]
    fio = FakeIO()
    n = C.update_rebuilt(fio, hdr, tab, built + [{"contact_id": "S-MD-0006", "status": "held", "reason": "flagged"}],
                         batch_id="b", build_date="2026-11-26")
    got = {(r, hdr[c]): v for _, _, (r, c, v) in fio.cells}
    check("update_rebuilt: rewrites in place in Contacts, built row needs a fresh check", n == 2
          and all(t == "Contacts" for _, t, _ in fio.cells)
          and got[(11, "subject_1")] == built[0]["subject"] and got[(11, "status")] == "built"
          and got[(11, "subject_variant")] == "A" and got[(16, "status")] == "held"
          and (16, "email_1") not in got and not any(r == 12 for r, _ in got))
    for label, bad_live, bad_rows in (
            ("a template turned draft since the build refuses", templates(MD={"status": "draft"}), checked),
            ("a row aimed elsewhere refuses", live, [{**checked[0], "campaign": "riverwell/buyers"}])):
        try:
            C.send_rows(bad_rows, FakeSL(), apply=True, limit=None, campaign_id="x", templates_live=bad_live)
            check(label, False)
        except S.Refused:
            check(label, True)


if __name__ == "__main__":
    raise SystemExit(run())
