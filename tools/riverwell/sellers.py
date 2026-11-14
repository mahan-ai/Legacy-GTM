"""Riverwell seller batches (2026-11-13, loops/riverwell-sellers-v1/PRD.md):
300 to 800 sellers a day from Mahan's 5 project tabs.

  build   picks --per-project rows from each project tab, fills the project's
          template from the Templates tab, writes the batch file
  check   code rules on every built row + the checker agents' verdicts
  sample  N random passed emails, as the recipient reads them (for Mahan)
  send    adds the passed rows of a checked batch to Smartlead

  python3 -m tools.riverwell.sellers build [--per-project 60] [--mode dev|real]
      [--test-recipients a@x,b@y] [--test-start N] [--apply]
  python3 -m tools.riverwell.sellers check BATCH.json [--verdicts FILE_OR_DIR] [--apply]
  python3 -m tools.riverwell.sellers sample BATCH.json [--n 10] [--seed S]
  python3 -m tools.riverwell.sellers send BATCH.json [--limit N] [--go-by NAME] [--apply]
  python3 -m tools.riverwell.sellers --selftest

Everything is dry by default; `--apply` is the only thing that writes, and it
writes only the mode's own tab of the Sell-side sheet (`Dev` in dev mode,
`Contacts` in real mode). Mahan's lists sheet is read-only, always. Dev mode
uses real company data and TEST recipient addresses only; the seller's real
address stays in the batch JSON under `real_email` and nowhere else.

Google reads and writes go through `~/bin/gsheets` (acts as crm@naironai.com).
Smartlead campaigns are resolved by exact name at send time, never by id.
Stdlib only.
"""
from __future__ import annotations

import argparse
import csv
import datetime as dt
import glob
import hashlib
import json
import os
import random
import re
import subprocess
import sys
from collections import OrderedDict
from dataclasses import dataclass
from pathlib import Path

from tools.ingest import report as report_mod
from tools.ingest.ledger import Ledger
from tools.riverwell.outreach import bare_domain, history_items, norm_key
from tools.riverwell.reasons import SELLERS_REASONS, VARIABLES

HERE = Path(__file__).resolve().parent
SIGNATURE_HTML = HERE / "signature" / "luka-signature.html"
SIGNATURE_TXT = HERE / "signature" / "luka-signature.txt"
GSHEETS = os.path.expanduser("~/bin/gsheets")
TOOL = "riverwell"

LISTS_SHEET = "1p1tCFwqojjm65iXwfYavt4dthLxMkjrm045JZ45uT3s"    # Mahan's lists: READ-ONLY
SELL_SIDE = "1YV4A6QoPDkMNDP6qeIdMiZg1OFOAi1cMIlIQOn1srg4"      # Templates, Contacts, Dev
TEMPLATES_TAB = "Templates"
MODE_TAB = {"dev": "Dev", "real": "Contacts"}

PER_PROJECT = 60          # rows per project per batch (Luka 2026-11-13)
DAILY_TARGET = 300        # new sellers a day until Luka changes it
STAGGER_DAYS = 7          # next executive at a company: first opener this old, nobody replied
DEV_SEND_CAP = 10         # dev sends per run

CAMPAIGN_US = "riverwell/sellers"
CAMPAIGN_ME = "riverwell/sellers-me"     # outside US/Canada, Asia/Dubai hours
CAMPAIGN_DEV = "riverwell/dev-sellers"
HOME_COUNTRIES = {"united states", "united states of america", "usa", "us", "u.s.", "u.s.a.", "america",
                  "canada", "ca"}

TEST_RECIPIENT = re.compile(r"^luka\+rw-test-\d+@naironai\.com$")


@dataclass(frozen=True)
class Project:
    tab: str
    code: str
    range: str      # quoted as a range for companies like theirs, never a figure for theirs
    band: str       # the staff band the range is for ("" = none)


PROJECTS = (
    Project("Freight brokers and 3PLs", "FB", "$280K to $650K", "60 to 150 staff"),
    Project("Manufacturers and distributors", "MD", "$300K to $1.2M", "60 to 200 staff"),
    Project("Engineering firms", "EF", "$150K to $450K", "50 to 150 staff"),
    Project("Contractors and trades", "CT", "$275K to $450K", ""),
    Project("Game studios", "GS", "$100K to $1M", ""),      # advertised only
)
PROJECT_BY_TAB = {p.tab: p for p in PROJECTS}

SOURCE_COLUMNS = ("company", "website", "city", "state/province", "country", "staff", "founded",
                  "what_they_do", "contact", "title", "email", "check_before_sending")
BLURB_CHARS = 400         # of Mahan's "What they do", kept on a batch row for the checker
TEMPLATE_FIELDS = ("subject", "email_1", "email_2")
TEMPLATE_STATUS = {"dev": ("draft", "approved"), "real": ("approved",)}

BATCH_FIELDS = ("contact_id", "project", "company", "company_full", "domain", "name", "first_name", "title",
                "title_rank", "real_email", "recipient", "campaign", "real_campaign", "staff", "founded", "years",
                "city", "state", "country", "subject", "email_1", "email_2", "status", "reason")


class Refused(Exception):
    """The whole command refuses (nothing written, nothing sent)."""


# ─────────────────────────────────────────────────────────────── Google Sheets

def guard_write(sid: str, tab: str) -> None:
    """Every sheet write passes here: only the Sell-side Dev or Contacts tab,
    never Mahan's lists sheet, never Templates."""
    if sid == LISTS_SHEET:
        raise Refused("never write Mahan's lists sheet")
    if sid != SELL_SIDE or tab not in MODE_TAB.values():
        raise Refused(f"writes go only to the Sell-side Dev or Contacts tab, not {tab!r}")


class GSheets:
    """`~/bin/gsheets` as a subprocess. Writes go through `gsheets batch`
    (JSON on stdin, string values, so no formula is ever interpreted)."""

    def __init__(self, binary: str = GSHEETS, run=subprocess.run):
        self.binary, self._run = binary, run
        self._ids: dict[tuple[str, str], int] = {}

    def _call(self, args: list[str], stdin: str | None = None) -> str:
        p = self._run([self.binary, *args], input=stdin, capture_output=True, text=True, timeout=300)
        if p.returncode != 0:
            raise RuntimeError(f"gsheets {args[0]} failed: {(p.stderr or p.stdout or '').strip()[-300:]}")
        return p.stdout

    def get(self, sid: str, rng: str) -> list[list[str]]:
        return json.loads(self._call(["get", sid, rng]) or "[]")

    def _sheet_id(self, sid: str, tab: str) -> int:
        if (sid, tab) not in self._ids:
            self._ids[(sid, tab)] = int(self._call(["sheet-id", sid, tab]).strip())
        return self._ids[(sid, tab)]

    @staticmethod
    def _cells(values: list[str]) -> dict:
        return {"values": [{"userEnteredValue": {"stringValue": str(v)}} for v in values]}

    def append_rows(self, sid: str, tab: str, rows: list[list[str]]) -> None:
        guard_write(sid, tab)
        if not rows:
            return
        gid = self._sheet_id(sid, tab)
        reqs = [{"appendCells": {"sheetId": gid, "rows": [self._cells(r) for r in rows],
                                 "fields": "userEnteredValue"}}]
        self._call(["batch", sid], stdin=json.dumps(reqs))

    def update_cells(self, sid: str, tab: str, cells: list[tuple[int, int, str]]) -> None:
        """cells = (sheet row number, 1-based; column index, 0-based; value)."""
        guard_write(sid, tab)
        if not cells:
            return
        gid = self._sheet_id(sid, tab)
        reqs = [{"updateCells": {"range": {"sheetId": gid, "startRowIndex": r - 1, "endRowIndex": r,
                                           "startColumnIndex": c, "endColumnIndex": c + 1},
                                 "rows": [self._cells([v])], "fields": "userEnteredValue"}}
                for r, c, v in cells]
        self._call(["batch", sid], stdin=json.dumps(reqs))


class TabWriter:
    """Writes the mode's own tab and nothing else: `Dev` in dev mode,
    `Contacts` in real mode. The tab comes from the mode, never a caller."""

    def __init__(self, io, mode: str):
        if mode not in MODE_TAB:
            raise Refused(f"unknown mode {mode!r}")
        self.io, self.mode, self.tab = io, mode, MODE_TAB[mode]

    def append(self, rows: list[list[str]]) -> None:
        guard_write(SELL_SIDE, self.tab)
        self.io.append_rows(SELL_SIDE, self.tab, rows)

    def update(self, cells: list[tuple[int, int, str]]) -> None:
        guard_write(SELL_SIDE, self.tab)
        self.io.update_cells(SELL_SIDE, self.tab, cells)


def read_tab(io, sid: str, tab: str) -> tuple[list[str], list[dict]]:
    """(normalised header, rows). Columns are found by header text, never by
    position; every row keeps its sheet row number as `_row`."""
    values = io.get(sid, f"'{tab}'!A1:AZ")
    if not values:
        return [], []
    header = [norm_key(h) for h in values[0]]
    rows = []
    for i, raw in enumerate(values[1:]):
        rec = {h: str(raw[j] if j < len(raw) and raw[j] is not None else "").strip()
               for j, h in enumerate(header) if h}
        rec["_row"] = i + 2
        rows.append(rec)
    return header, rows


# ─────────────────────────────────────────────────────────────── pure parts

_LEGAL = {"inc", "incorporated", "llc", "l.l.c", "ltd", "limited", "co", "corp", "corporation", "company",
          "group", "groupe", "holdings", "lp", "l.p", "llp", "plc", "pc", "p.c", "pllc", "gmbh", "sa", "s.a",
          "ag", "bv", "nv", "pty", "a.s", "a.ş", "aş"}


def _legal(word: str) -> bool:
    return word.lower().strip(" .,&").rstrip(".") in _LEGAL


# Words nobody says when they name a company ("Kirsch Transportation Services"
# is "Kirsch Transportation"). Luka 2026-10-12: never a company's entire name.
# The industry word stays ("Edge Logistics", "Wahoo Studios"): without it many
# names mean nothing. A tail after an adjective stays too ("BCI Integrated
# Solutions", "American Contracting and Environmental Services").
_TAIL = {"services", "service", "solutions", "international", "enterprises", "industries", "associates"}
_JOINERS = {"&", "and", "+"}


def _drop_tail(words: list[str]) -> list[str]:
    while len(words) > 1 and words[-1].lower().strip(".,") in _TAIL:
        before = words[-2].lower().strip(".,")
        if before in _JOINERS:
            if len(words) < 3:
                break
            words = words[:-2]
        elif before in ("of", "the") or before.endswith(("al", "ed", "ic", "ive", "ary")):
            break
        else:
            words = words[:-1]
    return words


def short_company(full: str, blurb: str = "") -> str:
    """The name people say: legal suffixes (Inc, LLC, Ltd, Co, Corp,
    Corporation, Company, Group, Holdings, L.P. ...) and anything after a
    comma, ' - ', ' | ', ' / ' or in parentheses dropped; 'The' dropped. Like
    tools/ingest/reply_text.short_company_name, but without its property-
    management words ('Services', 'Properties' stay: "Hammond Services").
    An all-caps name takes the blurb's casing when the blurb has one
    ("GASBARRE" -> "Gasbarre"), else words of 4+ letters are title-cased."""
    name = re.sub(r"\s+", " ", str(full or "")).strip()
    if not name:
        return ""
    name = re.sub(r"\s*[(\[][^)\]]*[)\]]", "", name).strip()
    name = re.split(r"\s+(?:-|–|—|\||/|•)\s+", name)[0]
    name = re.split(r"(?i)[\s,]+(?:d/?b/?a|doing business as)\b", name)[0]
    name = name.split(",")[0].strip()
    name = re.sub(r"(?i)^the\s+", "", name)
    words = name.split(" ")
    while len(words) > 1 and (_legal(words[-1]) or words[-1] in ("&", "and")):
        words = words[:-1]
    words = _drop_tail(words)
    short = " ".join(words).strip(" ,.-&")
    if len(short) < 2:
        return re.sub(r"\s+", " ", str(full)).strip()
    if short.isupper() and any(c.isalpha() for c in short):
        m = re.search(r"(?<!\w)" + re.escape(short) + r"(?!\w)", blurb or "", re.IGNORECASE)
        if m and not m.group(0).isupper():
            return m.group(0)
        if " " in short:
            short = " ".join(w.title() if len(w) >= 4 and w.isalpha() else w for w in short.split(" "))
    return short


def full_name_forms(full: str, short: str) -> list[str]:
    """Forms of the full name an email must not use (longer than the short
    name and not equal to it)."""
    full = re.sub(r"\s+", " ", str(full or "")).strip()
    bare = re.sub(r"\s*[(\[][^)\]]*[)\]]", "", full).strip()
    forms = {full, bare}
    for base in (bare, bare.split(",")[0].strip()):
        words = base.split(" ")
        while words:
            forms.add(" ".join(words).strip(" ,"))
            if len(words) > 1 and (_legal(words[-1]) or words[-1] in ("&", "and")):
                words = words[:-1]
            else:
                break
    return sorted({f for f in forms if f and len(f) > len(short) and f.lower() != short.lower()},
                  key=len, reverse=True)


def first_name(contact: str) -> str:
    """'' when the first word is empty, an initial or carries a period
    (the row is then held)."""
    parts = str(contact or "").split()
    if not parts:
        return ""
    first = parts[0]
    if "." in first or len(first.strip("'-")) <= 1:
        return ""
    if first.isupper() or first.islower():
        first = "-".join(p.capitalize() for p in first.split("-"))
    return first


def last_name(contact: str) -> str:
    return " ".join(str(contact or "").split()[1:])


def title_rank(title: str) -> int:
    """1 owner/CEO/President/founder/managing principal/studio head; 2 COO and
    VP/Director/Head of Operations; 3 CFO/Controller/finance head; 4 IT, CAD,
    BIM, CTO/CIO, technical director, engineering head; 5 anything else."""
    t = " " + re.sub(r"[^a-z0-9]+", " ", str(title or "").lower()) + " "
    t = re.sub(r" vice president | vice pres | vicepresident ", " vp ", t)
    t = t.replace(" svp ", " vp ").replace(" evp ", " vp ")
    if re.search(r" (owner|ceo|chief executive|president|founder|cofounder|managing principal|studio head|"
                 r"head of studio|studio director) ", t):
        return 1
    if re.search(r" (coo|chief operating|chief operations) ", t) or (
            " operations " in t and re.search(r" (vp|director|head|chief) ", t)):
        return 2
    if re.search(r" (cfo|chief financial|controller|comptroller) ", t) or (
            " finance " in t and re.search(r" (vp|director|head|chief) ", t)):
        return 3
    if re.search(r" (it|cad|bim|cio|cto|chief information|chief technology|information technology|"
                 r"technical director) ", t) or (
            " engineering " in t and re.search(r" (vp|director|head|manager) ", t)):
        return 4
    return 5


def years_in_business(founded: str, year: int) -> str:
    m = re.fullmatch(r"\s*(\d{4})\s*", str(founded or ""))
    if not m:
        return ""
    n = year - int(m.group(1))
    return str(n) if 0 < n < 300 else ""


def route(country: str) -> str:
    c = str(country or "").strip().lower()
    return CAMPAIGN_US if not c or c in HOME_COUNTRIES else CAMPAIGN_ME


_HEADS = {"company", "firm", "provider", "contractor", "studio", "developer", "manufacturer", "distributor",
          "broker", "brokerage", "forwarder", "publisher", "supplier", "carrier", "agency", "consultancy",
          "fabricator", "builder", "integrator", "producer", "maker", "wholesaler", "consultant", "shop",
          "installer", "dealer"}
_GENERIC = {"family", "owned", "operated", "and", "independent", "independently", "privately", "small",
            "national", "global", "international", "worldwide", "american", "north", "regional", "local", "full",
            "service", "services", "full-service", "full-services", "diversified", "newly", "formed", "remote",
            "first", "diverse", "robust", "licensed", "total", "triple", "certified", "world", "leading",
            "premier", "top", "best", "award-winning", "trusted", "reliable", "recognized", "renowned",
            "world-class", "innovative", "dynamic", "rapidly", "growing", "fast-growing", "proud", "successful",
            "established", "well-established", "respected", "highly", "foremost", "elite", "exceptional",
            "unique", "multifaceted", "up-and-coming", "all-remote", "top-tier", "market-leading", "iso",
            "9001", "100%", "modern", "boutique", "veteran", "woman", "women", "minority", "employee",
            "humble", "northeast", "southeast", "northwest", "southwest", "midwest", "midwestern", "western",
            "eastern", "southern", "northern"}
_STOP = re.compile(r"[,.;:!?()\[\]\"“”|•/&]|\s(?:with|that|which|who|based|headquartered|located|in|since|founded|"
                   r"specializing|specialising|serving|providing|offering|dedicated|from|across|throughout|to|"
                   r"for|of|on|at|by|focused|committed|known|whose|where|when|while|we)\s", re.IGNORECASE)
_LEAD = re.compile(r"(?:^|[.!?]\s+|\s)(?:is|are|we're|we are|as|was)\s+(?:a|an)\s+(.+)"
                   r"|^(?:a|an)\s+(.+)|\w,\s+(?:a|an)\s+(.+)", re.IGNORECASE)


def what_they_do(blurb: str) -> str:
    """Best effort: a short noun phrase from the "What they do" blurb, no
    article ("freight brokerage", "civil engineering firm", "game development
    studio"). '' when no clean phrase comes out (the row is then held if the
    template uses {what_they_do})."""
    text = re.sub(r"\s+", " ", str(blurb or "")).strip()
    m = _LEAD.search(text[:400])
    if not m:
        return ""
    rest = " " + next(g for g in m.groups() if g) + " "
    cut = _STOP.search(rest)
    words = (rest[: cut.start()] if cut else rest).split()
    phrase: list[str] = []
    for w in words:
        phrase.append(w)
        low = w.lower()
        if low in _HEADS or (low.endswith("s") and low[:-1] in _HEADS):
            break
    else:
        return ""
    while phrase and (phrase[0].lower() in _GENERIC or re.search(r"-(based|owned|focused|led|driven)$",
                                                                 phrase[0].lower())):
        phrase = phrase[1:]
    if not 2 <= len(phrase) <= 5:
        return ""
    return " ".join(w if (w.isupper() and len(w) <= 6) or re.search(r"\d", w) else w.lower() for w in phrase)


# ─────────────────────────────────────────────────────────────── templates

_TOKEN = re.compile(r"\{([^{}]*)\}")


def template_problem(tpl: dict | None, mode: str) -> str | None:
    """Why a project's template cannot be used in this mode, or None."""
    if not tpl:
        return "template_missing"
    status = tpl.get("status", "").strip().lower()
    if status not in TEMPLATE_STATUS[mode]:
        return "template_not_approved" if mode == "real" else f"template_status_{status or 'blank'}"
    for f in TEMPLATE_FIELDS:
        text = tpl.get(f, "")
        if not text.strip():
            return f"template_empty_{f}"
        unknown = [v for v in _TOKEN.findall(text) if v not in VARIABLES]
        if unknown:
            return f"template_unknown_variable:{unknown[0]}"
        if "{" in _TOKEN.sub("", text) or "}" in _TOKEN.sub("", text):
            return "template_stray_brace"
    return None


def load_templates(io) -> dict[str, dict]:
    """{project tab: template row}, matched case- and space-insensitively."""
    _, rows = read_tab(io, SELL_SIDE, TEMPLATES_TAB)
    by_key = {re.sub(r"\s+", " ", p.tab.lower()): p.tab for p in PROJECTS}
    out = {}
    for r in rows:
        tab = by_key.get(re.sub(r"\s+", " ", r.get("project", "").strip().lower()))
        if tab and tab not in out:
            out[tab] = {k: r.get(k, "") for k in ("project", *TEMPLATE_FIELDS, "status", "notes")}
    return out


def _article(word: str, value: str) -> str:
    v = value.strip().lower()
    digits = re.match(r"\d+", v)
    if digits:
        d = digits.group(0)
        an = d.startswith("8") or (len(d) in (2, 5) and d[:2] in ("11", "18"))
    else:
        an = v[:1] in "aeiou" and not v.startswith(("uni", "use", "usu", "eu", "one", "once", "u.s", "us "))
    out = "an" if an else "a"
    return out.capitalize() if word[:1].isupper() else out


def fill(text: str, values: dict[str, str]) -> tuple[str, str | None]:
    """(filled text, None) or ('', the first variable with no value). An
    'a'/'an' right before a variable agrees with the value."""
    for name in _TOKEN.findall(text):
        if not str(values.get(name) or "").strip():
            return "", name
    text = re.sub(r"\b(a|an|A|An)(\s+)\{(\w+)\}",
                  lambda m: _article(m.group(1), values[m.group(3)]) + m.group(2) + "{" + m.group(3) + "}", text)
    return _TOKEN.sub(lambda m: str(values[m.group(1)]).strip(), text), None


# ─────────────────────────────────────────────────────────────── sources

def seller_row(project: Project, rec: dict, year: int) -> dict:
    full = rec.get("company", "")
    blurb = rec.get("what_they_do", "")
    return {
        "contact_id": f"S-{project.code}-{rec['_row']:04d}", "project": project.tab, "sheet_row": rec["_row"],
        "company": short_company(full, blurb), "company_full": full,
        "domain": bare_domain(rec.get("website", "")) or "name:" + re.sub(r"\W+", "", full.lower()),
        "name": rec.get("contact", ""), "first_name": first_name(rec.get("contact", "")),
        "last_name": last_name(rec.get("contact", "")),
        "title": rec.get("title", ""), "title_rank": title_rank(rec.get("title", "")),
        "real_email": rec.get("email", "").strip().lower(),
        "staff": rec.get("staff", ""), "founded": rec.get("founded", ""),
        "years": years_in_business(rec.get("founded", ""), year),
        "city": rec.get("city", ""), "state": rec.get("state/province", ""), "country": rec.get("country", ""),
        "what_they_do": what_they_do(blurb), "flag": rec.get("check_before_sending", ""),
        "industry": rec.get("industry", ""), "blurb": blurb[:BLURB_CHARS],
        "linkedin_url": rec.get("contact_linkedin", ""),
    }


def read_sources(io, year: int) -> dict[str, list[dict]]:
    out = {}
    for p in PROJECTS:
        header, recs = read_tab(io, LISTS_SHEET, p.tab)
        missing = [c for c in SOURCE_COLUMNS if c not in header]
        if missing:
            raise Refused(f"{p.tab}: missing column(s) {', '.join(missing)}")
        out[p.tab] = [seller_row(p, r, year) for r in recs]
    return out


def variables(row: dict, project: Project) -> dict[str, str]:
    return {"first_name": row["first_name"], "company": row["company"], "staff": row["staff"],
            "years": row["years"], "range": project.range, "band": project.band,
            "what_they_do": row["what_they_do"], "city": row["city"], "state": row["state"], "title": row["title"]}


# ─────────────────────────────────────────────────────────────── Smartlead, lazily

def _parse_time(value) -> dt.datetime | None:
    try:
        t = dt.datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except (TypeError, ValueError):
        return None
    return t if t.tzinfo else t.replace(tzinfo=dt.timezone.utc)


class Lookups:
    """Smartlead reads for one run, each address looked up at most once and
    only when a row is about to be picked (one GET per address)."""

    def __init__(self, sl):
        self.sl = sl
        self._holding: dict[str, set[str]] = {}
        self._domains: dict[str, str | None] = {}

    def holding(self, email: str) -> set[str]:
        email = email.strip().lower()
        if email not in self._holding:
            found = self.sl.campaigns_holding([email]) or {}
            self._holding[email] = {str(c) for c in found.get(email, set())}
        return self._holding[email]

    def colleague_block(self, domain: str, emails: list[str], now: dt.datetime) -> str | None:
        """None when a next executive may go: the first opener at the domain
        is at least STAGGER_DAYS old and nobody there replied."""
        if domain in self._domains:
            return self._domains[domain]
        sent, replied = [], False
        for email in emails:
            cids = self.holding(email)
            if not cids:
                continue
            lead_id = self.sl._resolve_lead_id(email)
            if not lead_id:
                continue
            for cid in sorted(cids):
                for item in history_items(self.sl, cid, lead_id):
                    kind = str(item.get("type") or "").upper()
                    if kind == "REPLY":
                        replied = True
                    elif kind == "SENT" and _parse_time(item.get("time")):
                        sent.append(_parse_time(item.get("time")))
        if replied:
            block = "colleague_replied"
        elif not sent:
            block = "colleague_pending"
        elif now - min(sent) < dt.timedelta(days=STAGGER_DAYS):
            block = "colleague_recent"
        else:
            block = None
        self._domains[domain] = block
        return block


def check_dev_recipient(email: str, mailboxes) -> bool:
    """A dev recipient is a luka+rw-test-N@naironai.com alias or exactly one
    of our own Smartlead mailboxes (`mailboxes()` is called only when needed)."""
    e = str(email or "").strip().lower()
    return bool(TEST_RECIPIENT.match(e)) or e in {m.lower() for m in mailboxes()}


def dev_recipients(explicit: list[str], start: int):
    """The explicit list in order, then luka+rw-test-NN@naironai.com from
    --test-start, zero-padded to 2 digits."""
    used: set[str] = set()
    for e in explicit:
        e = e.strip().lower()
        if e and e not in used:
            used.add(e)
            yield e
    n = start
    while True:
        e = f"luka+rw-test-{n:02d}@naironai.com"
        n += 1
        if e not in used:
            used.add(e)
            yield e


# ─────────────────────────────────────────────────────────────── build

def _tab_index(tab_rows: list[dict]) -> tuple[set[str], set[str], dict[str, list[str]]]:
    ids = {r.get("contact_id", "") for r in tab_rows} - {""}
    emails = {r.get("email", "").lower() for r in tab_rows} - {""}
    by_domain: dict[str, list[str]] = {}
    for r in tab_rows:
        if r.get("status", "").strip().lower() == "held":
            continue     # failed its check: no opener will ever go, the colleagues stay eligible
        email = r.get("email", "").strip().lower()
        domain = bare_domain(r.get("website", "")) or (email.split("@")[1] if "@" in email else "")
        if domain and "@" in email:
            by_domain.setdefault(domain, []).append(email)
    return ids, emails, by_domain


def pick_order(rows: list[dict]) -> list[dict]:
    """Company by company in order of first appearance, best title first."""
    groups: "OrderedDict[str, list[dict]]" = OrderedDict()
    for r in rows:
        groups.setdefault(r["domain"], []).append(r)
    return [r for g in groups.values() for r in sorted(g, key=lambda r: (r["title_rank"], r["sheet_row"]))]


def build_batch(sources: dict[str, list[dict]], templates: dict[str, dict], tab_rows: list[dict], sl, *,
                mode: str, per_project: int, recipients, now: dt.datetime) -> tuple[Ledger, list[dict], dict]:
    """(ledger, batch rows (built and held), {project: refusal}). Pure apart
    from Smartlead reads, which are lazy: only rows about to be picked."""
    ledger = Ledger("riverwell-sellers", SELLERS_REASONS)
    screen, pick = ledger.stage("screen", input="Mahan's 5 project tabs"), ledger.stage("pick", input="screen")
    refused = {p.tab: why for p in PROJECTS if (why := template_problem(templates.get(p.tab), mode))}
    tab_ids, tab_emails, tab_domains = _tab_index(tab_rows)
    look = Lookups(sl)
    candidates: dict[str, list[dict]] = {p.tab: [] for p in PROJECTS}
    for p in PROJECTS:
        for row in sources.get(p.tab, []):
            screen.arrive(row["contact_id"])
            if p.tab in refused:
                screen.stop(row["contact_id"], "template_refused", refused[p.tab])
            elif "@" not in row["real_email"]:
                screen.stop(row["contact_id"], "no_email")
            elif row["flag"]:
                screen.stop(row["contact_id"], "flagged", row["flag"][:120])
            elif row["contact_id"] in tab_ids or row["real_email"] in tab_emails:
                screen.stop(row["contact_id"], "in_tab", MODE_TAB[mode])
            else:
                screen.pass_on(row["contact_id"])
                candidates[p.tab].append(row)

    out: list[dict] = []
    built_domains: set[str] = set()
    built_emails: set[str] = set()
    for p in PROJECTS:
        tpl, built = templates.get(p.tab) or {}, 0
        for row in pick_order(candidates[p.tab]):
            cid = row["contact_id"]
            pick.arrive(cid)
            if built >= per_project:
                pick.stop(cid, "quota_full")
                continue
            if row["domain"] in built_domains:
                pick.stop(cid, "company_in_batch", row["domain"])
                continue
            if row["real_email"] in built_emails:
                pick.stop(cid, "duplicate_email")
                continue
            values = variables(row, p)
            filled, missing = {}, None
            for f in TEMPLATE_FIELDS:
                filled[f], missing = fill(tpl[f], values)
                if missing:
                    break
            real_campaign = route(row["country"])
            entry = {**{k: row.get(k, "") for k in BATCH_FIELDS}, "sheet_row": row["sheet_row"],
                     "last_name": row["last_name"], "what_they_do": row["what_they_do"],
                     "industry": row.get("industry", ""), "blurb": row.get("blurb", ""),
                     "linkedin_url": row["linkedin_url"], "real_campaign": real_campaign,
                     "campaign": CAMPAIGN_DEV if mode == "dev" else real_campaign, "recipient": "",
                     "template_status": tpl.get("status", "").strip().lower(), "subject": "", "email_1": "",
                     "email_2": ""}
            if missing:
                pick.stop(cid, f"hold_{missing}")
                out.append({**entry, "status": "held", "reason": f"hold_{missing}"})
                continue
            held_in = look.holding(row["real_email"])
            if held_in:
                pick.stop(cid, "in_smartlead", ",".join(sorted(held_in)))
                continue
            if row["domain"] in tab_domains:
                block = look.colleague_block(row["domain"], tab_domains[row["domain"]], now)
                if block:
                    pick.stop(cid, block, row["domain"])
                    continue
            pick.pass_on(cid)
            built += 1
            built_domains.add(row["domain"])
            built_emails.add(row["real_email"])
            out.append({**entry, "subject": filled["subject"], "email_1": filled["email_1"],
                        "email_2": filled["email_2"], "text_hash": text_hash(filled), "status": "built",
                        "reason": "",
                        "recipient": next(recipients) if mode == "dev" else row["real_email"]})
    return ledger, out, refused


def summarize(rows: list[dict], ledger: Ledger, sources: dict[str, list[dict]]) -> dict:
    built = [r for r in rows if r["status"] == "built"]
    flags = {r["contact_id"]: r["flag"] for rs in sources.values() for r in rs}
    emails = {r["contact_id"]: r["real_email"] for rs in sources.values() for r in rs}
    per_company: dict[str, int] = {}
    for r in built:
        per_company[r["domain"]] = per_company.get(r["domain"], 0) + 1
    held: dict[str, int] = {}
    for r in rows:
        if r["status"] == "held":
            held[r["reason"]] = held.get(r["reason"], 0) + 1
    stops: dict[str, int] = {}
    for stage in ledger.to_dict():
        for s in stage["stopped"]:
            key = f"{stage['name']}:{s['reason']}"
            stops[key] = stops.get(key, 0) + 1
    return {
        "built": len(built),
        "per_project": {p.tab: sum(1 for r in built if r["project"] == p.tab) for p in PROJECTS},
        "built_without_email": sum(1 for r in built if "@" not in emails.get(r["contact_id"], "")),
        "built_flagged": sum(1 for r in built if flags.get(r["contact_id"])),
        "max_executives_per_company": max(per_company.values(), default=0),
        "held_by_reason": dict(sorted(held.items())),
        "stops_by_reason": dict(sorted(stops.items())),
        "by_campaign": {c: sum(1 for r in built if r["campaign"] == c) for c in sorted({r["campaign"] for r in built})},
        "by_real_campaign": {c: sum(1 for r in built if r["real_campaign"] == c)
                             for c in sorted({r["real_campaign"] for r in built})},
    }


def tab_record(row: dict, *, batch_id: str, build_date: str) -> dict:
    """A built row on the Contacts header (the email column is the recipient:
    a test address in dev mode, never the seller's)."""
    return {"contact_id": row["contact_id"], "company": row["company"], "name": row["name"], "role": row["title"],
            "email": row["recipient"], "linkedin_url": row.get("linkedin_url", ""), "owner": "luka",
            "status": "built", "notes": f"{batch_id} built {build_date}",
            "source": f"{row['project']} / {batch_id}", "side": "seller", "market": row.get("country", ""),
            "subject_1": row["subject"], "email_1": row["email_1"], "email_2": row["email_2"],
            "website": row["domain"] if not row["domain"].startswith("name:") else ""}


def append_built(writer: TabWriter, header: list[str], rows: list[dict], *, batch_id: str, build_date: str) -> int:
    need = ("contact_id", "email", "status", "notes", "subject_1", "email_1", "email_2", "website")
    missing = [c for c in need if c not in header]
    if missing:
        raise Refused(f"{writer.tab} tab has no column(s) {', '.join(missing)}")
    built = [r for r in rows if r["status"] == "built"]
    recs = [tab_record(r, batch_id=batch_id, build_date=build_date) for r in built]
    writer.append([[rec.get(h, "") for h in header] for rec in recs])
    return len(recs)


# ─────────────────────────────────────────────────────────────── check

_FIGURE = re.compile(r"\$\s?\d[\d,]*(?:\.\d+)?\s?(?:million|thousand|billion|[KkMmBb](?![a-z]))?")
_STAFF = re.compile(r"(\d[\d,]*)\s*(?:-\s*|\s)?(?:staff|employees|people|person|team members|strong)\b",
                    re.IGNORECASE)
_YEARS = re.compile(r"(\d+)\s*\+?\s*(?:-\s*)?years?\b", re.IGNORECASE)
_FOUNDED = re.compile(r"(?:founded|since|established|started)\s+(?:in\s+)?(\d{4})", re.IGNORECASE)
_OPT_OUT = re.compile(r"unsubscrib|reply\s+[\"'“]?stop|opt[\s-]?out|not\s+a\s+fit\s*\?|not\s+interested\s*\?|"
                      r"remove\s+you\s+from|rather\s+not\s+hear|no\s+longer\s+(?:wish|want)\s+to\s+hear|"
                      r"let\s+me\s+know\s+if\s+you'?d\s+rather\s+not|just\s+reply\s+[\"'“]?(?:no|remove)",
                      re.IGNORECASE)


def _figure(s: str) -> str:
    s = re.sub(r"\s+", "", s).upper()
    return s.replace("THOUSAND", "K").replace("MILLION", "M").replace("BILLION", "B")


def _signed_luka(text: str) -> bool:
    lines = [ln.strip() for ln in str(text or "").splitlines() if ln.strip()]
    return any(re.search(r"\bLuka\b", ln) for ln in lines[-2:])


def code_problems(row: dict) -> list[str]:
    """Every code rule a built row fails, in a fixed order (empty = pass)."""
    p = PROJECT_BY_TAB[row["project"]]
    subject, e1, e2 = row.get("subject", ""), row.get("email_1", ""), row.get("email_2", "")
    whole = "\n".join((subject, e1, e2))
    out = []
    if "—" in whole:
        out.append("em_dash")
    if re.search(r"(?<!\d)–|–(?!\d)", whole):
        out.append("en_dash")
    if "{" in whole or "}" in whole:
        out.append("brace")
    short = row.get("company", "")
    if not short or not re.search(r"(?<!\w)" + re.escape(short) + r"(?!\w)", whole, re.IGNORECASE):
        out.append("no_company_name")
    if any(re.search(r"(?<!\w)" + re.escape(f) + r"(?!\w)", whole, re.IGNORECASE)
           for f in full_name_forms(row.get("company_full", ""), short)):
        out.append("full_company_name")
    allowed = {_figure(x) for x in _FIGURE.findall(p.range)}
    if any(_figure(f) not in allowed for f in _FIGURE.findall(whole)):
        out.append("foreign_figure")
    staff_ok = {str(row.get("staff", "")).replace(",", "")} | set(re.findall(r"\d+", p.band))
    if any(n.replace(",", "") not in staff_ok for n in _STAFF.findall(whole)):
        out.append("staff_mismatch")
    if any(n != str(row.get("years", "")) for n in _YEARS.findall(whole)) or any(
            y != str(row.get("founded", "")).strip() for y in _FOUNDED.findall(whole)):
        out.append("years_mismatch")
    if _OPT_OUT.search(whole):
        out.append("opt_out_line")
    if not (_signed_luka(e1) and _signed_luka(e2)):
        out.append("not_signed_luka")
    if not subject.strip():
        out.append("empty_subject")
    if not e1.strip() or not e2.strip():
        out.append("empty_body")
    return out


def text_hash(row: dict) -> str:
    """Twelve hex characters of the email as it will be sent (subject and both
    bodies). A checker's verdict carries the hash of the text it read, so a
    verdict never passes an email whose words changed afterwards."""
    text = "\n\x1f".join(str(row.get(f) or "") for f in TEMPLATE_FIELDS)
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:12]


def load_verdicts(path: str | None) -> dict[str, dict]:
    """{contact_id: {"pass": bool, "reason": str, "text_hash": str}} from a
    JSON file or every *.json in a directory (a later file wins for the same
    id)."""
    if not path:
        return {}
    files = sorted(glob.glob(os.path.join(path, "*.json"))) if os.path.isdir(path) else [path]
    out: dict[str, dict] = {}
    for f in files:
        with open(f, encoding="utf-8") as fh:
            data = json.load(fh)
        if not isinstance(data, dict):
            raise Refused(f"{f}: verdicts must be a JSON object keyed by contact id")
        for cid, v in data.items():
            if isinstance(v, dict) and "pass" in v:
                out[str(cid)] = {"pass": v["pass"] is True, "reason": str(v.get("reason") or ""),
                                 "text_hash": str(v.get("text_hash") or "")}
    return out


def check_rows(rows: list[dict], verdicts: dict[str, dict]) -> tuple[Ledger, list[dict]]:
    ledger = Ledger("riverwell-sellers", SELLERS_REASONS)
    stage = ledger.stage("check", input="built rows")
    out = []
    for row in rows:
        if row.get("status") != "built":
            out.append({**row, "check": {"code": "not_built", "agent": "missing", "result": "held"}})
            continue
        cid = row["contact_id"]
        stage.arrive(cid)
        problems = code_problems(row)
        v = verdicts.get(cid)
        stale = v is not None and v.get("text_hash") != text_hash(row)
        if stale:
            v = None     # the verdict read other words: this email is unchecked
        agent = ("stale" if stale else "missing") if v is None else (
            "pass" if v["pass"] else f"fail:{v['reason'] or 'no reason given'}")
        code = f"fail:{problems[0]}" if problems else "pass"
        if problems:
            stage.stop(cid, problems[0], ",".join(problems))
            result = "held"
        elif v is None:
            stage.stop(cid, "unchecked")
            result = "unchecked"
        elif not v["pass"]:
            stage.stop(cid, "agent_fail", v["reason"][:200])
            result = "held"
        else:
            stage.pass_on(cid)
            result = "pass"
        out.append({**row, "check": {"code": code, "agent": agent, "result": result}})
    return ledger, out


# ─────────────────────────────────────────────────────────────── send

def one_line_html(html: str) -> str:
    """The signature with no line break in it. Smartlead turns every newline
    of a custom field into `<br>`; inside the signature's table those land
    between its rows, and a mail client lifts them out above the table as a
    tall blank gap (seen in the first dev send, 2026-11-13)."""
    html = re.sub(r">\s*\n\s*<", "><", str(html or "").strip())
    return re.sub(r"\s*\n\s*", " ", html)


def email_html(text: str, signature_html: str) -> str:
    """The plain-text body as Smartlead HTML (smartlead.html_field, the one
    conversion every per-lead path uses), one blank line, then Luka's
    signature on a single line. No newline anywhere in the result."""
    from tools.ingest.smartlead import html_field
    return html_field(text) + "<br>" + one_line_html(signature_html)


def lead_for(row: dict, signature_html: str) -> dict:
    """The add_lead payload. `html_ready` tells smartlead.lead_body the body
    fields are already HTML, so the signature's tags are not escaped."""
    return {"email": row["recipient"], "first_name": row["first_name"], "last_name": row.get("last_name", ""),
            "company_name": row["company"], "html_ready": True,
            "custom_variables": {"subject_1": row["subject"],
                                 "email_1": email_html(row["email_1"], signature_html),
                                 "email_2": email_html(row["email_2"], signature_html)}}


def resolve_campaigns(sl, names: set[str]) -> dict[str, str]:
    """{name: id} by exact name; a missing or duplicated name refuses."""
    found: dict[str, list[str]] = {n: [] for n in names}
    for c in sl.campaigns() or []:
        if c.name in found:
            found[c.name].append(str(c.id))
    for name, ids in found.items():
        if len(ids) != 1:
            raise Refused(f"Smartlead campaign {name!r}: {'missing' if not ids else f'{len(ids)} campaigns share the name'}")
    return {n: ids[0] for n, ids in found.items()}


def live_rows(sources: dict[str, list[dict]]) -> dict[str, dict]:
    """{contact_id: {"flag", "email"}} as Mahan's tabs read right now."""
    return {r["contact_id"]: {"flag": r.get("flag", ""), "email": r.get("real_email", "")}
            for rows in sources.values() for r in rows}


def send_rows(rows: list[dict], sl, *, mode: str, limit: int | None, apply: bool, signature_html: str,
              mailboxes, templates_live: dict[str, dict] | None = None,
              live: dict[str, dict] | None = None) -> tuple[Ledger, list[dict]]:
    """Adds every `result: pass` row to its campaign (dry: adds nothing).
    Refuses before sending anything when a rule is broken. `live` is Mahan's
    list as it reads at send time (`live_rows`): a row he flagged, removed or
    re-addressed after the build is skipped, whatever the check file says."""
    passed = [r for r in rows if (r.get("check") or {}).get("result") == "pass"]
    if mode == "dev":
        cap = DEV_SEND_CAP if limit is None else min(limit, DEV_SEND_CAP)
        bad = [r["contact_id"] for r in passed if not check_dev_recipient(r.get("recipient", ""), mailboxes)
               or r.get("recipient", "").lower() == r.get("real_email", "").lower()]
        if bad:
            raise Refused(f"dev recipients must be test addresses or our own mailboxes: {', '.join(bad[:5])}")
        names = {CAMPAIGN_DEV}
    else:
        cap = limit
        drafts = sorted({r["project"] for r in passed
                         if r.get("template_status") != "approved"
                         or (templates_live is not None
                             and (templates_live.get(r["project"]) or {}).get("status", "").strip().lower() != "approved")})
        if drafts:
            raise Refused(f"real sends need approved templates: {', '.join(drafts)}")
        wrong = [r["contact_id"] for r in passed if r.get("recipient") != r.get("real_email")
                 or r.get("campaign") not in (CAMPAIGN_US, CAMPAIGN_ME)]
        if wrong:
            raise Refused(f"real rows must go to the seller in riverwell/sellers or -me: {', '.join(wrong[:5])}")
        names = {r["campaign"] for r in passed}
    ids = resolve_campaigns(sl, names) if passed else {}
    ledger = Ledger("riverwell-sellers", SELLERS_REASONS)
    stage = ledger.stage("send", input="checked batch")
    results, sent = [], 0
    for row in rows:
        cid = row["contact_id"]
        stage.arrive(cid)
        res = {"contact_id": cid, "recipient": row.get("recipient", ""), "campaign": "", "result": ""}
        if (row.get("check") or {}).get("result") != "pass":
            stage.stop(cid, "not_passed", (row.get("check") or {}).get("result", ""))
            res["result"] = "skipped:not_passed"
        elif cap is not None and sent >= cap:
            stage.stop(cid, "over_limit")
            res["result"] = "skipped:over_limit"
        elif live is not None and (live.get(cid) or {}).get("flag"):
            stage.stop(cid, "flagged_since_build", live[cid]["flag"][:120])
            res["result"] = "skipped:flagged_since_build"
        elif live is not None and (live.get(cid) or {}).get("email") != row.get("real_email"):
            stage.stop(cid, "changed_since_build", "gone from the list" if cid not in live else "email changed")
            res["result"] = "skipped:changed_since_build"
        else:
            campaign = CAMPAIGN_DEV if mode == "dev" else row["campaign"]
            res["campaign"] = campaign
            held = sl.campaigns_holding([row["recipient"]]).get(row["recipient"].lower())
            if held:
                stage.stop(cid, "in_smartlead", ",".join(sorted(map(str, held))))
                res["result"] = "skipped:in_smartlead"
            elif not apply:
                stage.pass_on(cid)
                sent += 1
                res["result"] = "dry:would_add"
            elif sl.add_lead(ids[campaign], lead_for(row, signature_html)):
                stage.pass_on(cid)
                sent += 1
                res["result"] = "added"
            else:
                stage.stop(cid, "add_refused")
                res["result"] = "error:add_lead_refused"
        results.append(res)
    return ledger, results


# ─────────────────────────────────────────────────────────────── files

def load_batch(path: str) -> dict:
    with open(path, encoding="utf-8") as f:
        d = json.load(f)
    if not isinstance(d, dict) or not isinstance((d.get("report") or {}).get("rows"), list):
        raise Refused(f"{path} is not a sellers batch file")
    return d


def write_csv(json_path: str, rows: list[dict], *, mode: str) -> str:
    fields = [f for f in BATCH_FIELDS if not (mode == "dev" and f == "real_email")]
    out = json_path[:-5] + ".csv"
    with open(out, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=fields, extrasaction="ignore")
        w.writeheader()
        w.writerows(rows)
    return out


def _stamp(started: str) -> str:
    return started[11:19].replace(":", "")


# ─────────────────────────────────────────────────────────────── commands

def cmd_build(a, io, sl, *, now: dt.datetime | None = None, directory: str | None = None) -> int:
    now = now or dt.datetime.now(dt.timezone.utc)
    started = report_mod.now_iso()
    mode = a.mode
    explicit = [e for e in (a.test_recipients or "").split(",") if e.strip()]
    if mode == "real" and explicit:
        raise Refused("--test-recipients is for dev mode only")
    if mode == "dev":
        bad = [e for e in explicit if not check_dev_recipient(e, lambda: sl.accounts(warmup_stats=False))]
        if bad:
            raise Refused(f"not a test address or one of our mailboxes: {', '.join(bad)}")
    batch_id = f"{started[:10]}-{_stamp(started)}"
    templates = load_templates(io)
    sources = read_sources(io, now.year)
    header, tab_rows = read_tab(io, SELL_SIDE, MODE_TAB[mode])
    ledger, rows, refused = build_batch(sources, templates, tab_rows, sl, mode=mode, per_project=a.per_project,
                                        recipients=dev_recipients(explicit, a.test_start), now=now)
    summary = summarize(rows, ledger, sources)
    appended = 0
    if a.apply and ledger.balanced():
        appended = append_built(TabWriter(io, mode), header, rows, batch_id=batch_id, build_date=started[:10])
    path, rep = report_mod.write_report(
        tool=TOOL, label=f"{_stamp(started)}-sellers-build-{'apply' if a.apply else 'dry'}", ledger=ledger,
        started=started, ended=report_mod.now_iso(), applied=bool(a.apply), directory=directory,
        extra={"kind": "sellers-build", "batch_id": batch_id, "mode": mode, "tab": MODE_TAB[mode],
               "per_project": a.per_project, "daily_target": DAILY_TARGET, "refused_projects": refused,
               "templates": templates, "appended": appended, "summary": summary, "rows": rows})
    csv_path = write_csv(path, rows, mode=mode) if path else None
    print(f"batch {batch_id} · mode {mode} · {MODE_TAB[mode]} tab · per project {a.per_project}"
          f" (daily target {DAILY_TARGET})")
    for tab, why in refused.items():
        print(f"  REFUSED project {tab}: {why}")
    print(f"rows built: {summary['built']}")
    for tab, n in summary["per_project"].items():
        print(f"  {tab}: {n}")
    print(f"built without email: {summary['built_without_email']} (must be 0)")
    print(f"built flagged 'check before sending': {summary['built_flagged']} (must be 0)")
    print(f"max executives per company: {summary['max_executives_per_company']} (must be 1)")
    print(f"campaigns: {summary['by_campaign']} · real-mode routing: {summary['by_real_campaign']}")
    print("held rows by reason: " + (", ".join(f"{k} {v}" for k, v in summary["held_by_reason"].items()) or "none"))
    print("stops by reason: " + ", ".join(f"{k} {v}" for k, v in summary["stops_by_reason"].items()))
    print(ledger.render().split("\n-- ")[0])
    print(f"report: {path}" + (f" (+ {os.path.basename(csv_path)})" if csv_path else ""))
    if not ledger.balanced():
        print(ledger.render())
        return 1
    print(f"APPLIED: {appended} rows appended to the {MODE_TAB[mode]} tab." if a.apply
          else "DRY RUN: nothing was written to any sheet. Re-run with --apply.")
    return 0


def cmd_check(a, io) -> int:
    batch = load_batch(a.batch)
    rep = batch["report"]
    mode = rep.get("mode")
    if mode not in MODE_TAB:
        raise Refused(f"{a.batch}: unknown mode {mode!r}")
    started = report_mod.now_iso()
    ledger, rows = check_rows(rep["rows"], load_verdicts(a.verdicts))
    counts: dict[str, int] = {}
    for r in rows:
        if r["status"] == "built":
            key = r["check"]["result"]
            if key == "held":
                key = "held:" + (r["check"]["code"][5:] if r["check"]["code"] != "pass" else "agent_fail")
            counts[key] = counts.get(key, 0) + 1
    updated = 0
    if a.apply:
        header, tab_rows = read_tab(io, SELL_SIDE, MODE_TAB[mode])
        if "status" not in header or "notes" not in header:
            raise Refused(f"{MODE_TAB[mode]} tab has no status/notes column")
        where = {r.get("contact_id"): r for r in tab_rows}
        cells = []
        for r in rows:
            t = where.get(r["contact_id"])
            if r["status"] != "built" or not t:
                continue
            res = r["check"]["result"]
            why = r["check"]["code"] if r["check"]["code"] != "pass" else r["check"]["agent"]
            cells.append((t["_row"], header.index("status"), "checked" if res == "pass" else res))
            cells.append((t["_row"], header.index("notes"),
                          f"{rep.get('batch_id')} built; check {started[:10]}: {res}"
                          + ("" if res == "pass" else f" ({why})")))
        TabWriter(io, mode).update(cells)
        updated = len(cells) // 2
    stem = os.path.basename(a.batch).split("-sellers-")[0]
    stamp = stem[11:] if re.match(r"\d{4}-\d{2}-\d{2}-", stem) else _stamp(started)
    path, _ = report_mod.write_report(
        tool=TOOL, label=f"{stamp}-sellers-check", ledger=ledger, started=started, ended=report_mod.now_iso(),
        applied=bool(a.apply), directory=os.path.dirname(os.path.abspath(a.batch)),
        extra={**{k: v for k, v in rep.items() if k != "rows"}, "kind": "sellers-check", "checked": True,
               "batch_file": os.path.abspath(a.batch), "verdicts": a.verdicts or "", "counts": counts,
               "rows": rows})
    print(f"checked {sum(1 for r in rows if r['status'] == 'built')} built rows of {rep.get('batch_id')} ({mode})")
    print(f"passed: {counts.get('pass', 0)} · unchecked (no verdict): {counts.get('unchecked', 0)}")
    held = {k: v for k, v in counts.items() if k.startswith("held:")}
    print("held by reason: " + (", ".join(f"{k[5:]} {v}" for k, v in sorted(held.items())) or "none"))
    print(f"report: {path}")
    if a.apply:
        print(f"APPLIED: status/notes updated on {updated} rows of the {MODE_TAB[mode]} tab.")
    return 0 if ledger.balanced() else 1


def plain_email(row: dict, signature_txt: str) -> str:
    sig = signature_txt.strip()
    return (f"To: {row.get('first_name')} ({row.get('title')}, {row.get('company')}) · {row.get('project')}\n"
            f"Subject: {row['subject']}\n\n{row['email_1'].strip()}\n\n{sig}\n\n"
            f"--- follow-up, 3 days later (same thread) ---\n\n{row['email_2'].strip()}\n\n{sig}\n")


def cmd_sample(a) -> int:
    rows = [r for r in load_batch(a.batch)["report"]["rows"] if (r.get("check") or {}).get("result") == "pass"]
    if not rows:
        print("no passed rows in this batch (run check with the agents' verdicts first)")
        return 1
    sig = SIGNATURE_TXT.read_text(encoding="utf-8")
    picked = random.Random(a.seed).sample(rows, min(a.n, len(rows)))
    for i, r in enumerate(picked, 1):
        print(f"===== {i} of {len(picked)} · {r['contact_id']}")
        print(plain_email(r, sig))
    return 0


def cmd_send(a, io, sl) -> int:
    batch = load_batch(a.batch)
    rep = batch["report"]
    mode = rep.get("mode")
    if rep.get("kind") != "sellers-check" or not rep.get("checked") or any(
            "check" not in r for r in rep["rows"]):
        raise Refused(f"{a.batch} was never checked: run `check` first and send the -sellers-check.json file")
    if mode not in MODE_TAB:
        raise Refused(f"unknown mode {mode!r}")
    if mode == "real" and not (a.go_by or "").strip():
        raise Refused("real sends need --go-by NAME (who approved the sample)")
    templates_live = load_templates(io) if mode == "real" else None
    started = report_mod.now_iso()
    # Mahan's list is read again now: the batch may be hours old.
    live = live_rows(read_sources(io, dt.datetime.now().year))
    ledger, results = send_rows(rep["rows"], sl, mode=mode, limit=a.limit, apply=a.apply,
                                signature_html=SIGNATURE_HTML.read_text(encoding="utf-8"),
                                mailboxes=lambda: sl.accounts(warmup_stats=False), templates_live=templates_live,
                                live=live)
    updated = 0
    if a.apply:
        header, tab_rows = read_tab(io, SELL_SIDE, MODE_TAB[mode])
        cols = [c for c in ("email_result", "email_campaign", "status") if c in header]
        where = {r.get("contact_id"): r for r in tab_rows}
        cells = []
        for res in results:
            t = where.get(res["contact_id"])
            # Only what this run did: a re-run never overwrites an earlier "added".
            if not t or res["result"].startswith("skipped:"):
                continue
            vals = {"email_result": res["result"], "email_campaign": res["campaign"],
                    "status": "added" if res["result"] == "added" else t.get("status", "")}
            cells += [(t["_row"], header.index(c), vals[c]) for c in cols]
            updated += 1
        TabWriter(io, mode).update(cells)
    path, _ = report_mod.write_report(
        tool=TOOL, label=f"{_stamp(started)}-sellers-send-{'apply' if a.apply else 'dry'}", ledger=ledger,
        started=started, ended=report_mod.now_iso(), applied=bool(a.apply),
        extra={"kind": "sellers-send", "batch_file": os.path.abspath(a.batch), "batch_id": rep.get("batch_id"),
               "mode": mode, "go_by": a.go_by or "", "limit": a.limit, "results": results})
    counts: dict[str, int] = {}
    for r in results:
        counts[r["result"]] = counts.get(r["result"], 0) + 1
    print(f"send {rep.get('batch_id')} ({mode}{', go by ' + a.go_by if a.go_by else ''}): "
          + ", ".join(f"{k} {v}" for k, v in sorted(counts.items())))
    print(f"report: {path}")
    print(f"APPLIED: {updated} rows written back to the {MODE_TAB[mode]} tab." if a.apply
          else "DRY RUN: nothing was added to Smartlead. Re-run with --apply.")
    return 0 if ledger.balanced() else 1


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="tools.riverwell.sellers")
    p.add_argument("--selftest", action="store_true")
    sub = p.add_subparsers(dest="cmd")
    b = sub.add_parser("build")
    b.add_argument("--per-project", type=int, default=PER_PROJECT)
    b.add_argument("--mode", choices=list(MODE_TAB), default="dev")
    b.add_argument("--test-recipients", default="")
    b.add_argument("--test-start", type=int, default=1)
    b.add_argument("--apply", action="store_true")
    c = sub.add_parser("check")
    c.add_argument("batch")
    c.add_argument("--verdicts")
    c.add_argument("--apply", action="store_true")
    s = sub.add_parser("sample")
    s.add_argument("batch")
    s.add_argument("--n", type=int, default=10)
    s.add_argument("--seed", type=int, default=None)
    d = sub.add_parser("send")
    d.add_argument("batch")
    d.add_argument("--limit", type=int)
    d.add_argument("--go-by")
    d.add_argument("--apply", action="store_true")
    a = p.parse_args(argv)
    if a.selftest:
        from tools.riverwell.test_sellers import run
        return run()
    if a.cmd is None:
        p.print_help()
        return 0
    try:
        if a.cmd == "sample":
            return cmd_sample(a)
        io = GSheets()
        if a.cmd == "check":
            return cmd_check(a, io)
        from tools.ingest import provider
        sl = provider.get(dry_run=not a.apply, name="smartlead")
        if a.cmd == "build":
            return cmd_build(a, io, sl)
        return cmd_send(a, io, sl)
    except Refused as e:
        print(f"REFUSED: {e}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    from tools import observe
    sys.exit(observe.run(main, tool="riverwell.sellers"))
