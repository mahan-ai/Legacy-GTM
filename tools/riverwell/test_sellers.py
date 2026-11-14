"""Riverwell seller batches selftest: fake sheets and Smartlead, no network.

  python3 -m tools.riverwell.test_sellers
  python3 -m tools.riverwell.sellers --selftest
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import os
import tempfile
from types import SimpleNamespace

from tools.ingest import report as report_mod
from tools.ingest.smartlead import lead_body
from tools.riverwell import sellers as s

NOW = dt.datetime(2026, 11, 13, 18, 0, tzinfo=dt.timezone.utc)
SRC_HDR = ["Company", "Website", "Company LinkedIn", "City", "State/Province", "Country", "Staff", "Founded",
           "Industry", "What they do", "Contact", "Title", "Email", "Email found by", "Contact LinkedIn",
           "Contact found via", "Check before sending", "Batch"]
TAB_HDR = ["contact id", "company id", "company", "name", "role", "email", "linkedin url", "owner", "status",
           "next touch", "notes", "source", "side", "market", "linkedin seat", "subject 1", "email 1", "email 2",
           "email 3", "linkedin note", "linkedin message 1", "linkedin message 2", "approved", "email result",
           "email campaign", "linkedin result", "linkedin campaign", "linkedin order key", "website"]
TPL = {"subject": "records at {company}",
       "email_1": "Hi {first_name},\n\n{company} has {staff} staff and {years} years of records. Companies like "
                  "yours license data for {range}.\n\nLuka",
       "email_2": "{first_name}, a quick follow-up on {company}.\n\nLuka"}


def src(company, website, contact, title, email, **kw):
    base = {"Company": company, "Website": website, "City": "Austin", "State/Province": "Texas",
            "Country": "United States", "Staff": "120", "Founded": "1990",
            "What they do": f"{company} is a freight brokerage based in Texas.", "Contact": contact, "Title": title,
            "Email": email, "Check before sending": ""}
    base.update(kw)
    return [base.get(h, "") for h in SRC_HDR]


def templates_tab(status="draft", **over):
    rows = [["project", "subject", "email_1", "email_2", "status", "notes"]]
    for p in s.PROJECTS:
        t = {**TPL, **over.get(p.code, {})}
        rows.append([p.tab, t["subject"], t["email_1"], t["email_2"], over.get(p.code, {}).get("status", status), ""])
    return rows


class FakeSheets:
    def __init__(self, sources=None, templates=None, contacts=None, dev=None):
        self.tabs = {(s.SELL_SIDE, "Templates"): templates or templates_tab(),
                     (s.SELL_SIDE, "Contacts"): contacts or [list(TAB_HDR)],
                     (s.SELL_SIDE, "Dev"): dev or [list(TAB_HDR)]}
        for p in s.PROJECTS:
            self.tabs[(s.LISTS_SHEET, p.tab)] = [list(SRC_HDR)] + (sources or {}).get(p.code, [])
        self.writes = []

    def get(self, sid, rng):
        return [list(r) for r in self.tabs.get((sid, rng.split("!")[0].strip("'")), [])]

    def append_rows(self, sid, tab, rows):
        self.writes.append(("append", sid, tab))
        self.tabs[(sid, tab)].extend(rows)

    def update_cells(self, sid, tab, cells):
        self.writes.append(("update", sid, tab))
        grid = self.tabs[(sid, tab)]
        for r, c, v in cells:
            while len(grid[r - 1]) <= c:
                grid[r - 1].append("")
            grid[r - 1][c] = v


class FakeSL:
    def __init__(self, holding=None, history=None, campaigns=None, mailboxes=(), refuse=False):
        self.holding_map = {e: set(c) for e, c in (holding or {}).items()}
        self.history = history or {}
        self.camps = [SimpleNamespace(id=i, name=n) for i, n in (campaigns or [])]
        self.mailboxes, self.refuse = mailboxes, refuse
        self.lookups, self.added = [], []

    def campaigns_holding(self, emails):
        self.lookups += list(emails)
        return {e: set(self.holding_map[e]) for e in emails if e in self.holding_map}

    def _resolve_lead_id(self, email):
        return f"lead-{email}"

    def _request(self, method, path, body=None, params=None):
        lead = path.split("/leads/")[1].split("/")[0].removeprefix("lead-")
        return {"history": self.history.get(lead, [])}

    def campaigns(self):
        return self.camps

    def accounts(self, warmup_stats=True):
        return {m: object() for m in self.mailboxes}

    def add_lead(self, cid, lead):
        self.added.append((cid, lead))
        return not self.refuse


def build(io, sl, mode="dev", per_project=60, recipients=(), start=1):
    sources = s.read_sources(io, 2026)
    header, tab_rows = s.read_tab(io, s.SELL_SIDE, s.MODE_TAB[mode])
    ledger, rows, refused = s.build_batch(sources, s.load_templates(io), tab_rows, sl, mode=mode,
                                          per_project=per_project, recipients=s.dev_recipients(list(recipients), start),
                                          now=NOW)
    return ledger, rows, refused, sources


def built(rows):
    return [r for r in rows if r["status"] == "built"]


def stops(ledger, stage=None):
    out = {}
    for st in ledger.to_dict():
        if stage and st["name"] != stage:
            continue
        for x in st["stopped"]:
            out.setdefault(x["reason"], []).append(x["id"])
    return out


def ns(**kw):
    base = {"per_project": 60, "mode": "dev", "test_recipients": "", "test_start": 1, "apply": False,
            "verdicts": None, "limit": None, "go_by": None, "n": 10, "seed": 1}
    base.update(kw)
    return argparse.Namespace(**base)


def big_sources(n=70):
    out = {}
    for p in s.PROJECTS:
        rows = []
        for i in range(n):
            d = f"{p.code.lower()}{i}.com"
            rows.append(src(f"Co {p.code} {i} LLC", d, f"Ann Lee{i}", "President", f"ann{i}@{d}"))
            rows.append(src(f"Co {p.code} {i} LLC", d, f"Bo Ray{i}", "CFO", f"bo{i}@{d}"))
        out[p.code] = rows
    return out


def quiet(fn, *args, **kw):
    """A command's own printout stays out of the test output."""
    import contextlib
    import io as io_mod
    with contextlib.redirect_stdout(io_mod.StringIO()):
        return fn(*args, **kw)


def fresh(tmp) -> str:
    """A new runs directory for the next command (report files never collide)."""
    report_mod.RUNS_DIR = tempfile.mkdtemp(dir=tmp)
    return os.path.join(report_mod.RUNS_DIR, "riverwell")


def only(directory, suffix) -> str:
    found = [f for f in os.listdir(directory) if f.endswith(suffix)]
    assert len(found) == 1, (directory, suffix, found)
    return os.path.join(directory, found[0])


def run() -> int:
    failures: list[str] = []

    def check(label, cond):
        print(f"  {'PASS' if cond else 'FAIL'}  {label}")
        if not cond:
            failures.append(label)

    tmp = tempfile.mkdtemp(prefix="sellers-test-")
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
    print("constants")
    check("PER_PROJECT 60, DAILY_TARGET 300, 7-day stagger, dev cap 10",
          (s.PER_PROJECT, s.DAILY_TARGET, s.STAGGER_DAYS, s.DEV_SEND_CAP) == (60, 300, 7, 10))
    check("value ranges and bands per project, exactly",
          [(p.tab, p.code, p.range, p.band) for p in s.PROJECTS] == [
              ("Freight brokers and 3PLs", "FB", "$280K to $650K", "60 to 150 staff"),
              ("Manufacturers and distributors", "MD", "$300K to $1.2M", "60 to 200 staff"),
              ("Engineering firms", "EF", "$150K to $450K", "50 to 150 staff"),
              ("Contractors and trades", "CT", "$275K to $450K", ""),
              ("Game studios", "GS", "$100K to $1M", "")])

    print("columns are found by header text, never by position")
    hdr = list(reversed(SRC_HDR))
    io = FakeSheets()
    io.tabs[(s.LISTS_SHEET, "Freight brokers and 3PLs")] = [hdr, list(reversed(src("Acme Freight, Inc.", "https://www.acme.com/", "Jane Doe", "CEO", "jane@acme.com")))]
    row = s.read_sources(io, 2026)["Freight brokers and 3PLs"][0]
    check("reversed columns still read right; contact id from the tab row (S-FB-0002)",
          (row["contact_id"], row["company"], row["domain"], row["first_name"], row["real_email"], row["years"])
          == ("S-FB-0002", "Acme Freight", "acme.com", "Jane", "jane@acme.com", "36"))
    io.tabs[(s.LISTS_SHEET, "Game studios")] = [["Company", "Website"]]
    try:
        s.read_sources(io, 2026)
        check("a tab missing a column refuses", False)
    except s.Refused as e:
        check("a tab missing a column refuses", "Game studios" in str(e))

    print("60 per project, 300 a batch, Smartlead looked up lazily")
    io, sl = FakeSheets(big_sources()), FakeSL()
    ledger, rows, refused, _ = build(io, sl)
    b = built(rows)
    check("60 built in each of the 5 projects (300)", len(b) == 300 and all(
        sum(1 for r in b if r["project"] == p.tab) == 60 for p in s.PROJECTS))
    check("one GET per picked row, never the rest (300 lookups, not 700)", len(sl.lookups) == 300)
    # per tab 140 candidates: 60 built, the CFOs of the first 59 companies are company_in_batch, the
    # 60th company's CFO and the last 10 companies (20 rows) arrive after the quota is full.
    check("the rest stop as quota_full or company_in_batch",
          len(stops(ledger, "pick")["quota_full"]) == 5 * 21 and len(stops(ledger, "pick")["company_in_batch"]) == 5 * 59)
    check("ledger balances", ledger.balanced() and not refused)
    ledger2, rows2, _, _ = build(FakeSheets(big_sources()), FakeSL(), per_project=5)
    check("--per-project 5 builds 25", len(built(rows2)) == 25)

    print("skips: no email, flagged, already in the tab, duplicate email, already in Smartlead")
    srcs = {"FB": [src("A1", "a1.com", "Al One", "CEO", ""),
                   src("A2", "a2.com", "Al Two", "CEO", "al@a2.com", **{"Check before sending": "Canada"}),
                   src("A3", "a3.com", "Al Three", "CEO", "al@a3.com"),
                   src("A4", "a4.com", "Al Four", "CEO", "al@a4.com"),
                   src("A5", "a5.com", "Al Five", "CEO", "dup@x.com"),
                   src("A6", "a6.com", "Al Six", "CEO", "dup@x.com"),
                   src("A7", "a7.com", "Al Seven", "CEO", "held@a7.com"),
                   src("A8", "a8.com", "Al Eight", "CEO", "al@a8.com")]}
    dev = [list(TAB_HDR), ["S-FB-0004"] + [""] * 28]
    io, sl = FakeSheets(srcs, dev=dev), FakeSL(holding={"held@a7.com": {"999"}})
    ledger, rows, _, _ = build(io, sl, per_project=4)
    st = stops(ledger)
    check("no_email, flagged, in_tab (contact id), duplicate_email, in_smartlead each stop their row",
          st.get("no_email") == ["S-FB-0002"] and st.get("flagged") == ["S-FB-0003"]
          and st.get("in_tab") == ["S-FB-0004"] and st.get("duplicate_email") == ["S-FB-0007"]
          and st.get("in_smartlead") == ["S-FB-0008"])
    check("skipped rows are replaced by the next candidates (A4, A5, A8 built)",
          [r["contact_id"] for r in built(rows)] == ["S-FB-0005", "S-FB-0006", "S-FB-0009"])
    contacts = [list(TAB_HDR), [""] * 5 + ["al@a4.com"] + [""] * 23]
    io = FakeSheets(srcs, templates=templates_tab("approved"), contacts=contacts, dev=[list(TAB_HDR)])
    ledger, rows, _, _ = build(io, FakeSL(), mode="real")
    check("real mode: an email already in Contacts stops as in_tab", "S-FB-0005" in stops(ledger).get("in_tab", []))
    ledger, rows, _, _ = build(FakeSheets(srcs, contacts=contacts), FakeSL(), mode="dev")
    check("dev mode: Contacts rows do not count, Dev rows do (dev uses only the Dev tab)",
          "S-FB-0005" in [r["contact_id"] for r in built(rows)])

    print("one executive per company, across tabs, best title first")
    ranks = {"President & CEO": 1, "Co-Founder": 1, "Owner": 1, "Managing Principal": 1, "Studio Head": 1,
             "Vice President Operations": 2, "COO": 2, "Director of Operations": 2, "CFO": 3, "Controller": 3,
             "IT Director": 4, "CAD Manager": 4, "BIM Manager": 4, "VP Engineering": 4, "Vice President": 5,
             "General Manager": 5, "Vice President of Finance": 3, "President & COO": 1}
    bad = {t: s.title_rank(t) for t, r in ranks.items() if s.title_rank(t) != r}
    check("title ranks" + (f" -- got {bad}" if bad else ""), not bad)
    srcs = {"FB": [src("Same Co", "same.com", "Cee Eff", "CFO", "cfo@same.com"),
                   src("Same Co", "same.com", "Pat Owner", "President", "pres@same.com"),
                   src("Same Co", "same.com", "Oz Ops", "COO", "coo@same.com")],
            "MD": [src("Same Co Mfg", "https://www.same.com", "Mo Dee", "Founder", "mo@same.com")]}
    ledger, rows, _, _ = build(FakeSheets(srcs), FakeSL())
    b = built(rows)
    check("the President goes first, and nobody else at same.com in any tab",
          [r["contact_id"] for r in b] == ["S-FB-0003"] and len(stops(ledger)["company_in_batch"]) == 3)

    print("stagger: a second executive only 7+ days after the first opener and with no reply")
    srcs = {"FB": [src("Stag", "stag.com", "Pat Two", "COO", "two@stag.com")]}
    dev = [list(TAB_HDR), ["S-FB-0099", "", "Stag", "Pat One", "CEO", "luka+rw-test-50@naironai.com"]
           + [""] * 22 + ["stag.com"]]
    t = "luka+rw-test-50@naironai.com"

    def stag(history, holding=True):
        sl = FakeSL(holding={t: {"777"}} if holding else {}, history={t: history})
        ledger, rows, _, _ = build(FakeSheets(srcs, dev=dev), sl)
        return [r["contact_id"] for r in built(rows)], stops(ledger, "pick")

    old = {"type": "SENT", "time": "2026-11-05T10:00:00Z"}
    recent = {"type": "SENT", "time": "2026-11-10T10:00:00Z"}
    got, st = stag([old])
    check("first opener 8 days ago, no reply -> the next executive goes", got == ["S-FB-0002"])
    got, st = stag([recent])
    check("first opener 3 days ago -> colleague_recent", st.get("colleague_recent") == ["S-FB-0002"])
    got, st = stag([old, {"type": "REPLY", "time": "2026-11-06T10:00:00Z"}])
    check("somebody at the domain replied -> colleague_replied", st.get("colleague_replied") == ["S-FB-0002"])
    got, st = stag([], holding=False)
    check("colleague in the tab but never sent -> colleague_pending", st.get("colleague_pending") == ["S-FB-0002"])

    print("routing by country; dev mode goes to dev-sellers and records the real campaign")
    check("US, Canada, blank -> riverwell/sellers; UAE, Turkey -> riverwell/sellers-me; California included",
          [s.route(c) for c in ("United States", "Canada", "", "United Arab Emirates", "Turkey")]
          == [s.CAMPAIGN_US, s.CAMPAIGN_US, s.CAMPAIGN_US, s.CAMPAIGN_ME, s.CAMPAIGN_ME])
    srcs = {"GS": [src("Dubai Games", "dg.ae", "Omar Ali", "CEO", "omar@dg.ae", Country="United Arab Emirates"),
                   src("Cali Games", "cg.com", "Ana Cruz", "CEO", "ana@cg.com", **{"State/Province": "California"})]}
    _, rows, _, _ = build(FakeSheets(srcs), FakeSL())
    by = {r["contact_id"]: r for r in built(rows)}
    check("dev: both to riverwell/dev-sellers, real_campaign -me for Dubai, sellers for California",
          by["S-GS-0002"]["campaign"] == by["S-GS-0003"]["campaign"] == s.CAMPAIGN_DEV
          and by["S-GS-0002"]["real_campaign"] == s.CAMPAIGN_ME and by["S-GS-0003"]["real_campaign"] == s.CAMPAIGN_US)
    _, rows, _, _ = build(FakeSheets(srcs, templates=templates_tab("approved")), FakeSL(), mode="real")
    check("real: campaign = real_campaign, recipient = the seller",
          {r["contact_id"]: (r["campaign"], r["recipient"]) for r in built(rows)}
          == {"S-GS-0002": (s.CAMPAIGN_ME, "omar@dg.ae"), "S-GS-0003": (s.CAMPAIGN_US, "ana@cg.com")})

    print("template fill by code; a variable with no value holds the row")
    srcs = {"FB": [src("Fill Freight, LLC", "fill.com", "Dana Smith", "President", "dana@fill.com", Staff="147",
                       Founded="1994")],
            "EF": [src("NoYear Eng", "ny.com", "Lee Park", "President", "lee@ny.com", Founded=""),
                   src("Init Eng", "init.com", "J. Smith", "President", "j@init.com"),
                   src("Init Eng", "init.com", "Kim Ross", "COO", "kim@init.com")],
            "CT": [src("Band Works", "band.com", "Ty Fox", "Owner", "ty@band.com")]}
    over = {"FB": {"email_1": "Hi {first_name},\n\nFor {company} ({staff} staff, {years} years, {city}, {state}, "
                              "{title}) peers in {band} license for {range}.\n\nLuka"},
            "CT": {"email_1": "Hi {first_name}, {band}.\n\nLuka"}}
    ledger, rows, _, _ = build(FakeSheets(srcs, templates=templates_tab(**over)), FakeSL())
    by = {r["contact_id"]: r for r in rows}
    check("every variable filled, no brace left",
          by["S-FB-0002"]["email_1"] == "Hi Dana,\n\nFor Fill Freight (147 staff, 32 years, Austin, Texas, President) "
          "peers in 60 to 150 staff license for $280K to $650K.\n\nLuka"
          and by["S-FB-0002"]["subject"] == "records at Fill Freight")
    check("a project with no band holds a {band} template row (hold_band)", by["S-CT-0002"]["reason"] == "hold_band")
    check("blank Founded holds the row (hold_years) with status held",
          by["S-EF-0002"]["status"] == "held" and by["S-EF-0002"]["reason"] == "hold_years")
    check("an initial with a period holds the row (hold_first_name); the next executive goes",
          by["S-EF-0003"]["reason"] == "hold_first_name" and by["S-EF-0004"]["status"] == "built")
    check("held rows are in the ledger as stops", stops(ledger).get("hold_years") == ["S-EF-0002"])
    check("first names: initial, period, empty -> ''; caps fixed",
          [s.first_name(x) for x in ("J Smith", "A.J Lee", "", "JOHN DOE", "Marc-André Roy", "D'arcy Ko")]
          == ["", "", "", "John", "Marc-André", "D'arcy"])
    check("a/an agrees with the value", s.fill("an {what_they_do} and a {what_they_do}", {"what_they_do": "freight brokerage"})[0]
          == "a freight brokerage and a freight brokerage"
          and s.fill("A {what_they_do}", {"what_they_do": "engineering firm"})[0] == "An engineering firm")
    check("what they do: a short phrase or nothing",
          [s.what_they_do(x) for x in (
              "Somerset Logistics is a veteran-owned freight brokerage that has been delivering",
              "A.J Worldwide is a Global Freight Forwarding Company with headquarters in New Jersey.",
              "In 1983, the Akron Storage and Warehouse was born under Phil.",
              "We're Brainium, a mobile game company based in Portland.",
              "Heim is an Electrical, Mechanical, Telecoms, and Motors Contractor")]
          == ["freight brokerage", "freight forwarding company", "", "mobile game company", ""])

    print("templates: unknown variable or stray brace refuses the project up front; real mode needs approved")
    over = {"MD": {"email_2": "Hi {firstname},\n\nLuka"}, "EF": {"subject": "{{company}} data"}}
    srcs = {"MD": [src("M1", "m1.com", "Ann Ho", "CEO", "ann@m1.com")], "EF": [src("E1", "e1.com", "Bea Li", "CEO", "bea@e1.com")],
            "FB": [src("F1", "f1.com", "Cy Wu", "CEO", "cy@f1.com")]}
    ledger, rows, refused, _ = build(FakeSheets(srcs, templates=templates_tab(**over)), FakeSL())
    check("unknown {firstname} refuses Manufacturers; {{company}} refuses Engineering; Freight still builds",
          refused == {"Manufacturers and distributors": "template_unknown_variable:firstname",
                      "Engineering firms": "template_stray_brace"}
          and [r["contact_id"] for r in built(rows)] == ["S-FB-0002"]
          and sorted(stops(ledger)["template_refused"]) == ["S-EF-0002", "S-MD-0002"])
    ledger, rows, refused, _ = build(FakeSheets(srcs, templates=templates_tab("draft", FB={"status": "approved"})),
                                     FakeSL(), mode="real")
    check("real mode refuses every draft template (only the approved project builds)",
          set(refused) == {p.tab for p in s.PROJECTS} - {"Freight brokers and 3PLs"}
          and all(v == "template_not_approved" for v in refused.values()) and len(built(rows)) == 1)
    _, rows, refused, _ = build(FakeSheets(srcs, templates=templates_tab("draft")), FakeSL(), mode="dev")
    check("dev mode accepts draft templates", not refused and len(built(rows)) == 3)
    tpls = templates_tab()
    del tpls[-1]
    _, _, refused, _ = build(FakeSheets(srcs, templates=tpls), FakeSL())
    check("a project with no template row is refused", refused == {"Game studios": "template_missing"})

    print("short company names")
    pairs = {"Acme Freight, Inc.": "Acme Freight", "Reinke Manufacturing Co., Inc.": "Reinke Manufacturing",
             "Haltec Corporation": "Haltec", "Fortus Group, Inc": "Fortus", "EE Reed Construction, L.P.": "EE Reed Construction",
             "A2H - Engineers • Architects • Planners": "A2H", "Global Machinery Group (GMG)": "Global Machinery",
             "The Terminal Corporation": "Terminal", "Hammond Services, Inc.": "Hammond",
             "Kirsch Transportation Services, Inc.": "Kirsch Transportation", "A.J Worldwide Services": "A.J Worldwide",
             "Bowen Collins & Associates": "Bowen Collins", "Edge Logistics": "Edge Logistics",
             "BCI Integrated Solutions": "BCI Integrated Solutions", "Services Inc": "Services",
             "American Contracting and Environmental Services": "American Contracting and Environmental Services",
             "Air Power Manufacturing Solutions": "Air Power Manufacturing", "Wahoo Studios": "Wahoo Studios",
             "B & W MECHANICAL CONTRACTORS, INC.": "B & W Mechanical Contractors", "PHB, Inc.": "PHB",
             "Blue Mammoth Games, a Ubisoft Studio": "Blue Mammoth Games", "A & E Incorporated": "A & E"}
    bad = {k: s.short_company(k) for k, v in pairs.items() if s.short_company(k) != v}
    check("legal suffixes and tails dropped, the name people say kept" + (f" -- got {bad}" if bad else ""), not bad)
    check("an all-caps name takes the blurb's casing",
          s.short_company("GASBARRE", "Gasbarre Products, Inc. is an international designer") == "Gasbarre")

    print("dev recipients: test aliases or our own mailboxes, never a seller")
    gen = s.dev_recipients(["luka+rw-test-03@naironai.com", "sender@nairongroup.com"], 1)
    check("explicit list first, then the generator from --test-start, zero-padded, never twice",
          [next(gen) for _ in range(5)] == ["luka+rw-test-03@naironai.com", "sender@nairongroup.com",
                                            "luka+rw-test-01@naironai.com", "luka+rw-test-02@naironai.com",
                                            "luka+rw-test-04@naironai.com"])
    boxes = lambda: ["sender@nairongroup.com"]
    check("validation: alias ok, own mailbox ok, a seller or a lookalike refused",
          [s.check_dev_recipient(e, boxes) for e in ("luka+rw-test-7@naironai.com", "SENDER@nairongroup.com",
                                                    "jane@acme.com", "luka+rw-test-7@naironai.com.evil.com",
                                                    "luka@naironai.com")] == [True, True, False, False, False])
    io = FakeSheets({"FB": [src("F1", "f1.com", "Cy Wu", "CEO", "cy@f1.com")]})
    rc = None
    try:
        rc = quiet(s.cmd_build, ns(test_recipients="jane@acme.com"), io, FakeSL(), now=NOW)
    except s.Refused:
        rc = "refused"
    check("build refuses a non-test --test-recipients and writes nothing", rc == "refused" and not io.writes)

    print("--apply writes only the mode's tab; never Mahan's sheet; the seller's email never in Dev")
    srcs = {"FB": [src("Apply Freight", "apply.com", "Cy Wu", "CEO", "cy@apply.com")],
            "CT": [src("Build Works", "build.com", "Di Ng", "Owner", "di@build.com")]}
    io = FakeSheets(srcs)
    runs = fresh(tmp)
    rc = quiet(s.cmd_build, ns(apply=True, test_start=7), io, FakeSL(), now=NOW)
    dev_rows = io.tabs[(s.SELL_SIDE, "Dev")][1:]
    flat = json.dumps(dev_rows)
    check("dev build --apply: appended to Dev only", rc == 0 and io.writes == [("append", s.SELL_SIDE, "Dev")]
          and len(dev_rows) == 2)
    rec = dict(zip([s.norm_key(h) for h in TAB_HDR], dev_rows[0]))
    check("Dev row: email = test address, website = domain, side seller, owner luka, status built",
          rec["email"] == "luka+rw-test-07@naironai.com" and rec["website"] == "apply.com" and rec["side"] == "seller"
          and rec["owner"] == "luka" and rec["status"] == "built" and rec["contact_id"] == "S-FB-0002"
          and rec["email_1"].startswith("Hi Cy,") and rec["subject_1"] == "records at Apply Freight"
          and rec["source"].startswith("Freight brokers and 3PLs / ") and "built" in rec["notes"])
    check("the seller's real address is nowhere in the Dev tab", "cy@apply.com" not in flat and "di@build.com" not in flat)
    batch_path = only(runs, "-sellers-build-apply.json")
    with open(batch_path) as f:
        rep = json.load(f)
    with open(batch_path[:-5] + ".csv") as f:
        csv_text = f.read()
    check("batch file: balanced ledger, rows keep real_email; CSV twin has no real_email in dev",
          rep["balanced"] and rep["report"]["rows"][0]["real_email"] == "cy@apply.com"
          and "real_email" not in csv_text and "cy@apply.com" not in csv_text)
    check("summary: built 2, 0 without email, 0 flagged, max 1 executive per company",
          rep["report"]["summary"]["built"] == 2 and rep["report"]["summary"]["built_without_email"] == 0
          and rep["report"]["summary"]["built_flagged"] == 0
          and rep["report"]["summary"]["max_executives_per_company"] == 1)
    io2 = FakeSheets(srcs, templates=templates_tab("approved"))
    fresh(tmp)
    quiet(s.cmd_build, ns(apply=True, mode="real"), io2, FakeSL(), now=NOW)
    check("real build --apply: appended to Contacts only", io2.writes == [("append", s.SELL_SIDE, "Contacts")])
    io3 = FakeSheets(srcs)
    fresh(tmp)
    quiet(s.cmd_build, ns(), io3, FakeSL(), now=NOW)
    check("a dry build writes no sheet at all", io3.writes == [])
    calls = []
    g = s.GSheets(run=lambda *a, **k: calls.append(a))
    for sid, tab in ((s.LISTS_SHEET, "Freight brokers and 3PLs"), (s.SELL_SIDE, "Templates"), (s.LISTS_SHEET, "Dev")):
        try:
            g.append_rows(sid, tab, [["x"]])
            check(f"GSheets refuses a write to {tab} on {sid[:6]}", False)
        except s.Refused:
            pass
    check("GSheets refuses Mahan's sheet and the Templates tab before running anything", calls == [])
    check("a dev writer can only be the Dev tab, a real writer only Contacts",
          s.TabWriter(io, "dev").tab == "Dev" and s.TabWriter(io, "real").tab == "Contacts")

    print("check: code rules")
    base = {"contact_id": "S-FB-0002", "project": "Freight brokers and 3PLs", "status": "built", "company": "Acme",
            "company_full": "Acme Freight, Inc.", "staff": "147", "years": "32", "founded": "1994",
            "subject": "records at Acme", "email_1": "Hi Jo,\n\nAcme has 147 staff and 32 years. Peers license for "
            "$280K to $650K.\n\nLuka", "email_2": "Jo, following up on Acme.\n\nLuka"}
    check("a clean row passes", s.code_problems(base) == [])
    cases = {"em_dash": {"email_1": base["email_1"].replace("Peers", "— Peers")},
             "en_dash": {"email_2": "Jo – following up on Acme.\n\nLuka"},
             "brace": {"subject": "records at {company}"},
             "no_company_name": {"subject": "records", "email_1": "Hi Jo,\n\nhello\n\nLuka", "email_2": "x\n\nLuka"},
             "full_company_name": {"email_2": "Jo, about Acme Freight.\n\nLuka"},
             "foreign_figure": {"email_2": "Jo, Acme could get $2M.\n\nLuka"},
             "staff_mismatch": {"email_2": "Jo, Acme has 90 employees.\n\nLuka"},
             "years_mismatch": {"email_2": "Jo, Acme founded in 1990.\n\nLuka"},
             "opt_out_line": {"email_2": "Jo, Acme. Not a fit? Just reply stop.\n\nLuka"},
             "not_signed_luka": {"email_2": "Jo, Acme.\n\nBest"},
             "empty_subject": {"subject": " "},
             "empty_body": {"email_2": ""}}
    for code, over in cases.items():
        check(f"{code} caught", code in s.code_problems({**base, **over}))
    check("an en dash between digits is fine", "en_dash" not in s.code_problems({**base, "email_2": "Jo, 2019–2021 at Acme.\n\nLuka"}))
    check("the band's numbers are not a staff mismatch",
          "staff_mismatch" not in s.code_problems({**base, "email_2": "Jo, peers with 60 to 150 staff, Acme.\n\nLuka"}))

    print("check: verdicts merge; no verdict = unchecked")
    rows = [dict(base, contact_id=c) for c in ("A", "B", "C", "D")]
    rows[3]["email_1"] = "Hi — Acme\n\nLuka"
    rows.append({**base, "contact_id": "E", "status": "held", "reason": "hold_years"})
    vdir = tempfile.mkdtemp(dir=tmp)
    with open(os.path.join(vdir, "1.json"), "w") as f:
        json.dump({"A": {"pass": True, "reason": "", "text_hash": s.text_hash(rows[0])},
                   "B": {"pass": False, "reason": "claims a deal", "text_hash": s.text_hash(rows[1])}}, f)
    with open(os.path.join(vdir, "2.json"), "w") as f:
        json.dump({"D": {"pass": True, "reason": "", "text_hash": s.text_hash(rows[3])}}, f)
    ledger, out = s.check_rows(rows, s.load_verdicts(vdir))
    changed = [dict(rows[0], email_2=rows[0]["email_2"] + " One more line.")]
    _, stale = s.check_rows(changed, s.load_verdicts(vdir))
    check("a verdict for other words is stale: the changed email is unchecked, not passed",
          stale[0]["check"] == {"code": "pass", "agent": "stale", "result": "unchecked"})
    _, nohash = s.check_rows([rows[0]], {"A": {"pass": True, "reason": "", "text_hash": ""}})
    check("a verdict with no text hash never passes a row", nohash[0]["check"]["result"] == "unchecked")
    idx = s._tab_index([{"contact_id": "S-FB-0002", "email": "a@x.com", "website": "x.com", "status": "held"},
                        {"contact_id": "S-FB-0003", "email": "b@y.com", "website": "y.com", "status": "checked"}])
    check("a held tab row still blocks its own person but not its colleagues",
          "S-FB-0002" in idx[0] and "a@x.com" in idx[1] and "x.com" not in idx[2] and idx[2] == {"y.com": ["b@y.com"]})
    res = {r["contact_id"]: r["check"] for r in out}
    check("code pass + agent pass -> pass", res["A"] == {"code": "pass", "agent": "pass", "result": "pass"})
    check("agent fail -> held with the agent's reason", res["B"]["result"] == "held" and res["B"]["agent"] == "fail:claims a deal")
    check("no verdict -> unchecked (not sendable)", res["C"]["result"] == "unchecked" and res["C"]["agent"] == "missing")
    check("code fail beats an agent pass", res["D"] == {"code": "fail:em_dash", "agent": "pass", "result": "held"})
    check("held-at-build rows stay held, outside the check stage", res["E"]["result"] == "held" and ledger.balanced()
          and ledger.to_dict()[0]["arrived"] == 4)

    print("check --apply and send through files; send refuses an unchecked batch")
    io = FakeSheets({"FB": [src(f"Send Co {i}", f"send{i}.com", f"Pat Lee{i}", "CEO", f"pat{i}@send{i}.com")
                            for i in range(12)]})
    runs = fresh(tmp)
    quiet(s.cmd_build, ns(apply=True, test_start=20), io, FakeSL(), now=NOW)
    batch_path = only(runs, "-sellers-build-apply.json")
    sl = FakeSL(campaigns=[("4400001", s.CAMPAIGN_DEV)])
    try:
        quiet(s.cmd_send, ns(batch=batch_path, apply=True), io, sl)
        check("send refuses a batch that was never checked", False)
    except s.Refused:
        check("send refuses a batch that was never checked", not sl.added)
    with open(batch_path) as f:
        built_rows = [r for r in json.load(f)["report"]["rows"] if r["status"] == "built"]
    ids = [r["contact_id"] for r in built_rows]
    check("every built row carries the hash of its own text",
          all(r.get("text_hash") == s.text_hash(r) for r in built_rows))
    vfile = os.path.join(tmp, "verdicts.json")
    with open(vfile, "w") as f:
        json.dump({r["contact_id"]: {"pass": True, "reason": "", "text_hash": r["text_hash"]} for r in built_rows}, f)
    io.writes.clear()
    quiet(s.cmd_check, ns(batch=batch_path, verdicts=vfile, apply=True), io)
    checked = only(runs, "-sellers-check.json")
    check("check writes a new -sellers-check.json next to the batch (same stamp) and updates only the Dev tab",
          os.path.basename(checked) == os.path.basename(batch_path).replace("-build-apply", "-check")
          and io.writes == [("update", s.SELL_SIDE, "Dev")])
    dev_hdr = [s.norm_key(h) for h in io.tabs[(s.SELL_SIDE, "Dev")][0]]
    check("Dev status cells say checked", all(r[dev_hdr.index("status")] == "checked"
                                              for r in io.tabs[(s.SELL_SIDE, "Dev")][1:]))
    io.writes.clear()
    rc = quiet(s.cmd_send, ns(batch=checked), io, sl)
    check("dry send adds nothing and writes no sheet", rc == 0 and not sl.added and io.writes == [])
    rc = quiet(s.cmd_send, ns(batch=checked, apply=True), io, sl)
    check("dev send: hard cap 10 a run, all to riverwell/dev-sellers by name -> id",
          len(sl.added) == 10 and {c for c, _ in sl.added} == {"4400001"})
    check("dev send: recipients are the test aliases", all(s.TEST_RECIPIENT.match(l["email"]) for _, l in sl.added))
    check("send --apply writes email result / campaign / status to Dev only",
          io.writes == [("update", s.SELL_SIDE, "Dev")]
          and sum(1 for r in io.tabs[(s.SELL_SIDE, "Dev")][1:] if r[dev_hdr.index("email_result")] == "added") == 10)
    sl2 = FakeSL(campaigns=[("4400001", s.CAMPAIGN_DEV)], holding={sl.added[0][1]["email"]: {"4400001"}})
    quiet(s.cmd_send, ns(batch=checked, apply=True, limit=3), io, sl2)
    check("--limit 3 sends 3; a recipient already in a campaign is skipped",
          len(sl2.added) == 3 and sl.added[0][1]["email"] not in [l["email"] for _, l in sl2.added])
    for camps, label in (([], "missing"), ([("1", s.CAMPAIGN_DEV), ("2", s.CAMPAIGN_DEV)], "duplicated")):
        try:
            quiet(s.cmd_send, ns(batch=checked, apply=True), io, FakeSL(campaigns=camps))
            check(f"a {label} campaign name refuses", False)
        except s.Refused:
            check(f"a {label} campaign name refuses", True)

    print("signature arrives as real HTML in the Smartlead payload")
    sig = s.SIGNATURE_HTML.read_text(encoding="utf-8")
    lead = sl.added[0][1]
    body = lead_body(lead)
    cf = body["lead_list"][0]["custom_fields"]
    check("email_1/email_2 = <p> paragraphs + the unescaped signature table",
          cf["email_1"].startswith("<p>Hi Pat,</p>") and cf["email_1"].endswith(s.one_line_html(sig))
          and "&lt;table" not in cf["email_1"] and "\n" not in cf["email_1"] and "\n" not in cf["email_2"]
          and cf["email_2"].endswith(s.one_line_html(sig)) and "<table" in cf["email_2"])
    check("subject_1 plain; html_ready never reaches Smartlead",
          cf["subject_1"].startswith("records at Send Co") and "html_ready" not in json.dumps(body))
    check("text is escaped once, the signature never", s.email_html("A & B", "<b>sig</b>") == "<p>A &amp; B</p><br><b>sig</b>")
    real_sig = s.SIGNATURE_HTML.read_text(encoding="utf-8")
    body = s.email_html("Hi Jo,\n\nTwo lines\nhere.\n\nLuka", real_sig)
    check("no newline reaches Smartlead (it would turn each one into a <br> inside the signature table)",
          "\n" not in body and "\r" not in body and body.count("<br>") == 2
          and "<table" in body and "><tr><td" in body and "</table>" in body)
    check("the one-line signature keeps every image, link and word",
          all(part in s.one_line_html(real_sig) for part in
              ("https://riverwelldata.com/email/luka-eric.png", "https://riverwelldata.com/email/riverwell-logo.png",
               "mailto:luka@riverwelldata.com", "Managing Director", "New York&nbsp;&middot;&nbsp;Dubai"))
          and s.one_line_html(real_sig).count("<td") == real_sig.count("<td"))
    check("the signature file is Luka's Riverwell signature",
          "Luka Eri" in sig and "riverwelldata.com" in sig and "Managing Director" in sig)

    print("send in real mode: --go-by, approved templates, the seller's own address")
    passed = {**base, "contact_id": "R1", "recipient": "jo@acme.com", "real_email": "jo@acme.com",
              "campaign": s.CAMPAIGN_US, "template_status": "approved", "first_name": "Jo",
              "check": {"code": "pass", "agent": "pass", "result": "pass"}}
    camps = [("10", s.CAMPAIGN_US), ("11", s.CAMPAIGN_ME)]
    try:
        s.send_rows([{**passed, "template_status": "draft"}], FakeSL(campaigns=camps), mode="real", limit=None,
                    apply=True, signature_html=sig, mailboxes=list)
        check("real send refuses a row built from a draft template", False)
    except s.Refused:
        check("real send refuses a row built from a draft template", True)
    try:
        s.send_rows([passed], FakeSL(campaigns=camps), mode="real", limit=None, apply=True, signature_html=sig,
                    mailboxes=list, templates_live={"Freight brokers and 3PLs": {"status": "draft"}})
        check("real send refuses when the live template went back to draft", False)
    except s.Refused:
        check("real send refuses when the live template went back to draft", True)
    sl3 = FakeSL(campaigns=camps)
    ledger, res = s.send_rows([passed, {**passed, "contact_id": "R2", "recipient": "x@y.com", "real_email": "x@y.com",
                                        "campaign": s.CAMPAIGN_ME}], sl3, mode="real", limit=None, apply=True,
                              signature_html=sig, mailboxes=list,
                              templates_live={"Freight brokers and 3PLs": {"status": "approved"}})
    check("real send: each row to its own campaign id, resolved by name",
          [c for c, _ in sl3.added] == ["10", "11"] and ledger.balanced())
    sl4 = FakeSL(campaigns=camps)
    rows4 = [dict(passed, contact_id=c) for c in ("L1", "L2", "L3", "L4")]
    live4 = {"L1": {"flag": "", "email": passed["real_email"]},
             "L2": {"flag": "possible carrier, confirm first", "email": passed["real_email"]},
             "L3": {"flag": "", "email": "someone.else@acme.com"}}
    ledger4, res4 = s.send_rows(rows4, sl4, mode="real", limit=None, apply=True, signature_html=sig, mailboxes=list,
                                templates_live={"Freight brokers and 3PLs": {"status": "approved"}}, live=live4)
    check("send re-reads Mahan's list: a row flagged, re-addressed or removed after the build is not sent",
          [r["result"] for r in res4] == ["added", "skipped:flagged_since_build", "skipped:changed_since_build",
                                          "skipped:changed_since_build"]
          and len(sl4.added) == 1 and ledger4.balanced())
    check("live_rows maps Mahan's tabs to the flag and email of each contact id",
          s.live_rows({"T": [{"contact_id": "S-FB-0002", "flag": "union shop", "real_email": "a@b.com"}]})
          == {"S-FB-0002": {"flag": "union shop", "email": "a@b.com"}})
    with open(checked) as f:
        rep = json.load(f)
    rep["report"]["mode"] = "real"
    real_path = os.path.join(tmp, "real-check.json")
    with open(real_path, "w") as f:
        json.dump(rep, f)
    try:
        quiet(s.cmd_send, ns(batch=real_path), io, sl3)
        check("real send without --go-by refuses", False)
    except s.Refused:
        check("real send without --go-by refuses", True)
    try:
        s.send_rows([{**passed, "recipient": "jane@acme.com"}], FakeSL(campaigns=[("1", s.CAMPAIGN_DEV)]),
                    mode="dev", limit=None, apply=True, signature_html=sig, mailboxes=list)
        check("dev send refuses a non-test recipient", False)
    except s.Refused:
        check("dev send refuses a non-test recipient", True)

    print("sample: N random passed emails, read-only")
    import contextlib
    import io as io_mod
    buf = io_mod.StringIO()
    with contextlib.redirect_stdout(buf):
        rc = s.cmd_sample(ns(batch=checked, n=3, seed=7))
    text = buf.getvalue()
    check("3 emails, subject + both bodies + the text signature, no HTML",
          rc == 0 and text.count("===== ") == 3 and text.count("Subject: ") == 3 and "follow-up, 3 days later" in text
          and "Managing Director" in text and "<table" not in text)


if __name__ == "__main__":
    raise SystemExit(run())
