"""Seller batches from a lead CSV instead of Mahan's project tabs (2026-11-24).

`sellers.py` builds from Mahan's lists sheet. The batches since 17 Nov come from the lead builds in
~/Projects/riverwell-gtm (batch 3, the Exa list), as one CSV per batch. This adds the three things the
committed `sellers.py` lacks, and reuses everything else from it (templates, fill, the code rules, the
checker verdicts, the Contacts tab writer, the ledger codes):

1. CSV input (`project` = manufacturing | contractors | engineering | freight | games).
2. The Templates tab's subject cell holds three subjects ("A: ...", "B: ...", "C: ..."): each project's
   rows rotate A, B, C in pick order, and the row keeps its `subject_variant`.
3. The short signature the 855 sellers loaded 17-21 Nov carry (`SHORT_SIGNATURE`, plain text, turned into
   HTML by `smartlead.html_field` like the body), not `signature/luka-signature.html`.

    python3 -m tools.riverwell.sellers_csv build CSV --label A24 [--apply]   # dry: no sheet write
    python3 -m tools.riverwell.sellers check BUILD.json --verdicts DIR [--apply]   # unchanged
    python3 -m tools.riverwell.sellers_csv sample CHECK.json --n 10
    python3 -m tools.riverwell.sellers_csv send CHECK.json --go-by NAME [--limit N] [--hold FILE] [--apply]

`--hold FILE`: one `contact_id reason` per line, passed rows Mahan held back. They are not added, and
their Contacts row turns `held` with `email_result` = `held:<reason>`. Every id must be a passed row of
the batch, or the send refuses.

    python3 -m tools.riverwell.sellers_csv rebuild IDS.txt [--apply]   # then check, sample, send as above

`rebuild` (2026-11-26, Luka's 258 built 17 Nov and never loaded): rows already in the Contacts tab,
built or checked but never added, get today's templates. Each id keeps its contact id; its facts come
from its row in Mahan's lists (read only, matched by email). `--apply` rewrites the row's subject,
emails, variant and status in place, so the old text can never be sent. Every id must be an unsent
`built`/`checked` row whose email is in the lists once, under the project its id names, in the US.

Real mode only (the Contacts tab, the seller's own address, approved templates). Every send goes to
`riverwell/sellers` (US, America/Chicago hours); a row outside the US is refused at build.
"""
from __future__ import annotations

import argparse
import csv
import datetime as dt
import os
import random
import re
import sys

from tools.ingest import report as report_mod
from tools.ingest.ledger import Ledger
from tools.riverwell import sellers as S
from tools.riverwell.outreach import bare_domain
from tools.riverwell.reasons import SELLERS_REASONS

MODE = "real"
TAB = S.MODE_TAB[MODE]                   # Contacts
CAMPAIGN = S.CAMPAIGN_US                 # riverwell/sellers
SHORT_SIGNATURE = "Luka Erić\nManaging Director, Riverwell\nNew York · Dubai"
OWNER = "mahan"                          # seller GTM is Mahan's since 2026-11-24 (call with Luka, 23 Nov)

# The CSV's `project` word -> the Templates tab's project name.
PROJECT_OF = {
    "manufacturing": "Manufacturers and distributors",
    "contractors": "Contractors and trades",
    "engineering": "Engineering firms",
    "freight": "Freight brokers and 3PLs",
    "games": "Game studios",
}
NEED_COLUMNS = ("project", "first_name", "last_name", "title", "email", "company", "website", "staff",
                "city", "state", "founded", "years")
_VARIANT = re.compile(r"^\s*([A-Z])\s*:\s*(.+?)\s*$")
_LABEL = re.compile(r"^[A-Z0-9]{2,6}$")
REBUILDABLE = ("built", "checked")       # a Contacts status that has never been added to Smartlead


# ─────────────────────────────────────────────────────────────── pure parts

def subject_variants(cell: str) -> list[tuple[str, str]]:
    """[(letter, subject template)] from the Templates subject cell. A cell
    without "A: ..." lines is one subject, variant "A"."""
    lines = [ln for ln in str(cell or "").splitlines() if ln.strip()]
    found = [m.groups() for m in (_VARIANT.match(ln) for ln in lines) if m]
    if found and len(found) == len(lines):
        letters = [f[0] for f in found]
        if len(set(letters)) != len(letters):
            raise S.Refused(f"subject cell repeats a variant letter: {letters}")
        return [(a, b) for a, b in found]
    if found:
        raise S.Refused("subject cell mixes 'A: ...' lines with plain lines")
    return [("A", str(cell or "").strip())]


def csv_row(rec: dict, *, label: str, n: int) -> dict:
    """One CSV record as a sellers.py batch source row."""
    word = rec.get("project", "").strip().lower()
    tab = PROJECT_OF.get(word)
    if not tab:
        raise S.Refused(f"unknown project {rec.get('project')!r} (known: {', '.join(PROJECT_OF)})")
    p = S.PROJECT_BY_TAB[tab]
    full = rec.get("company", "").strip()
    blurb = rec.get("blurb", "")
    email = rec.get("email", "").strip().lower()
    return {
        "contact_id": f"{label}-{p.code}-{n:04d}", "project": tab, "sheet_row": n,
        "company": S.short_company(full, blurb), "company_full": full,
        "domain": bare_domain(rec.get("website", "")) or (email.split("@")[1] if "@" in email else ""),
        "name": " ".join(x for x in (rec.get("first_name", "").strip(), rec.get("last_name", "").strip()) if x),
        "first_name": rec.get("first_name", "").strip(), "last_name": rec.get("last_name", "").strip(),
        "title": rec.get("title", "").strip(), "title_rank": S.title_rank(rec.get("title", "")),
        "real_email": email, "staff": rec.get("staff", "").strip(), "founded": rec.get("founded", "").strip(),
        "years": rec.get("years", "").strip(), "city": rec.get("city", "").strip(),
        "state": rec.get("state", "").strip(), "country": "United States",
        "what_they_do": S.what_they_do(blurb), "flag": "", "industry": rec.get("niche", ""),
        "blurb": blurb[:S.BLURB_CHARS], "linkedin_url": rec.get("person_linkedin", "").strip(),
        "source_list": rec.get("source_list", ""), "email_source": rec.get("email_source", ""),
    }


def read_csv(path: str, *, label: str) -> list[dict]:
    with open(path, newline="", encoding="utf-8") as f:
        reader = csv.DictReader(f)
        missing = [c for c in NEED_COLUMNS if c not in (reader.fieldnames or [])]
        if missing:
            raise S.Refused(f"{path}: missing column(s) {', '.join(missing)}")
        return [csv_row(rec, label=label, n=i) for i, rec in enumerate(reader, 1)]


def email_text(body: str) -> str:
    """The body as it is sent: the filled text, a blank line, the short
    signature. `smartlead.lead_body` turns it into HTML (`html_field`)."""
    return body.rstrip() + "\n\n" + SHORT_SIGNATURE


def lead_for(row: dict) -> dict:
    return {"email": row["recipient"], "first_name": row["first_name"], "last_name": row.get("last_name", ""),
            "company_name": row["company"],
            "custom_variables": {"subject_1": row["subject"], "email_1": email_text(row["email_1"]),
                                 "email_2": email_text(row["email_2"]),
                                 "subject_variant": row.get("subject_variant", "")}}


def read_ids(path: str) -> list[str]:
    """Contact ids, one per line, each once."""
    with open(path, encoding="utf-8") as f:
        ids = [ln.strip() for ln in f if ln.strip()]
    dupes = sorted({i for i in ids if ids.count(i) > 1})
    if dupes:
        raise S.Refused(f"{path}: id(s) listed twice: {', '.join(dupes[:5])}")
    return ids


def rebuild_rows(ids: list[str], tab_rows: list[dict], sources: dict[str, list[dict]]) -> list[dict]:
    """Each id's row for `build_rows`, from its source row in Mahan's lists
    (`sellers.read_sources`), matched by email. Refuses the whole rebuild
    unless every id is an unsent built/checked Contacts row whose email is in
    the lists once, under the project its id names, in a riverwell/sellers market."""
    where = {r.get("contact_id"): r for r in tab_rows}
    by_email: dict[str, list[dict]] = {}
    for recs in sources.values():
        for r in recs:
            by_email.setdefault(r["real_email"], []).append(r)
    out, bad = [], []
    for cid in ids:
        t = where.get(cid)
        if not t or t.get("status", "").strip().lower() not in REBUILDABLE or t.get("email_result", "").strip():
            bad.append(f"{cid} is not an unsent built/checked {TAB} row")
            continue
        found = by_email.get(t.get("email", "").strip().lower(), [])
        if len(found) != 1:
            bad.append(f"{cid}: its email is in Mahan's lists {len(found)} times")
            continue
        src = found[0]
        parts = cid.split("-")
        if len(parts) < 3 or S.PROJECT_BY_TAB[src["project"]].code != parts[-2]:
            bad.append(f"{cid}: Mahan's lists have it under {src['project']}")
            continue
        if S.route(src["country"]) != CAMPAIGN:
            bad.append(f"{cid}: {src['country']} is not a {CAMPAIGN} market")
            continue
        out.append({**src, "contact_id": cid, "source_list": "Mahan's lists", "email_source": ""})
    if bad:
        raise S.Refused(f"cannot rebuild {len(bad)} row(s): " + "; ".join(bad[:5]))
    return out


def build_rows(rows: list[dict], templates: dict[str, dict], tab_rows: list[dict], look, *,
               now: dt.datetime, rebuild: frozenset[str] = frozenset()) -> tuple[Ledger, list[dict], dict]:
    """(ledger, batch rows, {project: refusal}). `look` is a `sellers.Lookups`
    (or a fake with `holding(email)` and `colleague_block(domain, emails, now)`):
    an address already in any Smartlead campaign is skipped, and a company
    already in the Contacts tab follows sellers.py's stagger rule. An id in
    `rebuild` is its own row in the tab (`rebuild_rows`), so `in_tab` does not
    stop it."""
    ledger = Ledger("riverwell-sellers", SELLERS_REASONS)
    screen, pick = ledger.stage("screen", input="lead CSV"), ledger.stage("pick", input="screen")
    refused = {}
    variants = {}
    for p in S.PROJECTS:
        why = S.template_problem(templates.get(p.tab), MODE)
        if why:
            refused[p.tab] = why
            continue
        try:
            variants[p.tab] = subject_variants(templates[p.tab]["subject"])
        except S.Refused as e:
            refused[p.tab] = f"template_subject:{e}"
    tab_ids, tab_emails, tab_domains = S._tab_index(tab_rows)
    out: list[dict] = []
    seen_domains: set[str] = set()
    seen_emails: set[str] = set()
    turn = {tab: 0 for tab in variants}
    for row in rows:
        cid = row["contact_id"]
        screen.arrive(cid)
        if row["project"] in refused:
            screen.stop(cid, "template_refused", refused[row["project"]])
            continue
        if "@" not in row["real_email"]:
            screen.stop(cid, "no_email")
            continue
        if row.get("flag"):
            screen.stop(cid, "flagged", row["flag"][:120])
            continue
        if cid not in rebuild and (cid in tab_ids or row["real_email"] in tab_emails):
            screen.stop(cid, "in_tab", TAB)
            continue
        screen.pass_on(cid)
        pick.arrive(cid)
        if row["domain"] in seen_domains:
            pick.stop(cid, "company_in_batch", row["domain"])
            continue
        if row["real_email"] in seen_emails:
            pick.stop(cid, "duplicate_email")
            continue
        tpl = templates[row["project"]]
        letter, subject_tpl = variants[row["project"]][turn[row["project"]] % len(variants[row["project"]])]
        values = S.variables(row, S.PROJECT_BY_TAB[row["project"]])
        filled, missing = {}, None
        for f, text in (("subject", subject_tpl), ("email_1", tpl["email_1"]), ("email_2", tpl["email_2"])):
            filled[f], missing = S.fill(text, values)
            if missing:
                break
        entry = {**{k: row.get(k, "") for k in S.BATCH_FIELDS}, "sheet_row": row["sheet_row"],
                 "last_name": row["last_name"], "what_they_do": row["what_they_do"], "industry": row["industry"],
                 "blurb": row["blurb"], "linkedin_url": row["linkedin_url"], "real_campaign": CAMPAIGN,
                 "campaign": CAMPAIGN, "recipient": "", "template_status": tpl.get("status", "").strip().lower(),
                 "subject": "", "email_1": "", "email_2": "", "subject_variant": "",
                 "source_list": row["source_list"], "email_source": row["email_source"]}
        if missing:
            pick.stop(cid, f"hold_{missing}")
            out.append({**entry, "status": "held", "reason": f"hold_{missing}"})
            continue
        held_in = look.holding(row["real_email"])
        if held_in:
            pick.stop(cid, "in_smartlead", ",".join(sorted(held_in)))
            continue
        others = [e for e in tab_domains.get(row["domain"], []) if e != row["real_email"]]   # a rebuild's own row
        if others:
            block = look.colleague_block(row["domain"], others, now)
            if block:
                pick.stop(cid, block, row["domain"])
                continue
        pick.pass_on(cid)
        turn[row["project"]] += 1
        seen_domains.add(row["domain"])
        seen_emails.add(row["real_email"])
        built = {**entry, **filled, "subject_variant": letter, "status": "built", "reason": "",
                 "recipient": row["real_email"]}
        built["text_hash"] = S.text_hash(built)
        out.append(built)
    return ledger, out, refused


def tab_record(row: dict, *, batch_id: str, build_date: str) -> dict:
    rec = S.tab_record(row, batch_id=batch_id, build_date=build_date)
    rec.update({"owner": OWNER, "market": "United States", "subject_variant": row.get("subject_variant", ""),
                "name": row.get("name", "")})
    return rec


def append_built(io, header: list[str], rows: list[dict], *, batch_id: str, build_date: str) -> int:
    need = ("contact_id", "email", "status", "notes", "subject_1", "email_1", "email_2", "website",
            "subject_variant")
    missing = [c for c in need if c not in header]
    if missing:
        raise S.Refused(f"{TAB} tab has no column(s) {', '.join(missing)}")
    recs = [tab_record(r, batch_id=batch_id, build_date=build_date) for r in rows if r["status"] == "built"]
    S.TabWriter(io, MODE).append([[rec.get(h, "") for h in header] for rec in recs])
    return len(recs)


def update_rebuilt(io, header: list[str], tab_rows: list[dict], rows: list[dict], *, batch_id: str,
                   build_date: str) -> int:
    """Rewrites each rebuilt row in place: a built row gets the new subject,
    emails and variant (status `built`, so it needs a fresh check); a held row
    turns `held`, so its old text never goes. Returns the rows written."""
    need = ("contact_id", "status", "notes", "subject_1", "email_1", "email_2", "subject_variant", "source")
    missing = [c for c in need if c not in header]
    if missing:
        raise S.Refused(f"{TAB} tab has no column(s) {', '.join(missing)}")
    where = {r.get("contact_id"): r for r in tab_rows}
    cells, n = [], 0
    for r in rows:
        t = where.get(r["contact_id"])
        if not t:
            continue
        if r["status"] == "built":
            vals = {"subject_1": r["subject"], "email_1": r["email_1"], "email_2": r["email_2"],
                    "subject_variant": r["subject_variant"], "status": "built",
                    "notes": f"{batch_id} rebuilt {build_date} with the current templates",
                    "source": f"{r['project']} / {batch_id}"}
        else:
            vals = {"status": "held", "notes": f"{batch_id} rebuild {build_date}: {r['reason']}"}
        cells += [(t["_row"], header.index(c), v) for c, v in vals.items()]
        n += 1
    S.TabWriter(io, MODE).update(cells)
    return n


def plain_email(row: dict) -> str:
    return (f"To: {row.get('first_name')} ({row.get('title')}, {row.get('company')}) · {row.get('project')}"
            f" · subject {row.get('subject_variant')} · {row.get('source_list', '')}\n"
            f"Subject: {row['subject']}\n\n{email_text(row['email_1'])}\n\n"
            f"--- follow-up, 3 days later (same thread) ---\n\n{email_text(row['email_2'])}\n")


def read_hold(path: str) -> dict[str, str]:
    """{contact_id: reason} from a hold file (`contact_id reason` per line)."""
    hold: dict[str, str] = {}
    with open(path, encoding="utf-8") as f:
        for ln in f:
            parts = ln.split()
            if not parts:
                continue
            if len(parts) != 2 or parts[0] in hold:
                raise S.Refused(f"{path}: each line is one `contact_id reason`, each id once: {ln.strip()!r}")
            hold[parts[0]] = parts[1]
    return hold


def send_rows(rows: list[dict], sl, *, apply: bool, limit: int | None, campaign_id: str,
              templates_live: dict[str, dict], hold: dict[str, str] | None = None) -> tuple[Ledger, list[dict]]:
    """Adds every `result: pass` row to riverwell/sellers (dry: adds nothing).
    Refuses before sending anything when a rule is broken."""
    passed = [r for r in rows if (r.get("check") or {}).get("result") == "pass"]
    drafts = sorted({r["project"] for r in passed if r.get("template_status") != "approved"
                     or (templates_live.get(r["project"]) or {}).get("status", "").strip().lower() != "approved"})
    if drafts:
        raise S.Refused(f"real sends need approved templates: {', '.join(drafts)}")
    wrong = [r["contact_id"] for r in passed
             if r.get("recipient") != r.get("real_email") or r.get("campaign") != CAMPAIGN]
    if wrong:
        raise S.Refused(f"rows must go to the seller in {CAMPAIGN}: {', '.join(wrong[:5])}")
    hold = hold or {}
    strays = sorted(set(hold) - {r["contact_id"] for r in passed})
    if strays:
        raise S.Refused(f"--hold names rows that are not passed rows of this batch: {', '.join(strays[:5])}")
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
        elif cid in hold:
            stage.stop(cid, "held_by_owner", hold[cid])
            res["result"] = f"held:{hold[cid]}"
        elif limit is not None and sent >= limit:
            stage.stop(cid, "over_limit")
            res["result"] = "skipped:over_limit"
        else:
            res["campaign"] = CAMPAIGN
            held = sl.campaigns_holding([row["recipient"]]).get(row["recipient"].lower())
            if held:
                stage.stop(cid, "in_smartlead", ",".join(sorted(map(str, held))))
                res["result"] = "skipped:in_smartlead"
            elif not apply:
                stage.pass_on(cid)
                sent += 1
                res["result"] = "dry:would_add"
            elif sl.add_lead(campaign_id, lead_for(row)):
                stage.pass_on(cid)
                sent += 1
                res["result"] = "added"
            else:
                stage.stop(cid, "add_refused")
                res["result"] = "error:add_lead_refused"
        results.append(res)
    return ledger, results


# ─────────────────────────────────────────────────────────────── commands

def cmd_build(a, io, sl) -> int:
    if not _LABEL.match(a.label or ""):
        raise S.Refused("--label must be 2-6 capital letters or digits (it starts every contact id)")
    started = report_mod.now_iso()
    batch_id = f"{started[:10]}-{S._stamp(started)}-{a.label}"
    templates = S.load_templates(io)
    rows = read_csv(a.csv, label=a.label)
    header, tab_rows = S.read_tab(io, S.SELL_SIDE, TAB)
    ledger, out, refused = build_rows(rows, templates, tab_rows, S.Lookups(sl),
                                      now=dt.datetime.now(dt.timezone.utc))
    appended = 0
    if a.apply and ledger.balanced():
        appended = append_built(io, header, out, batch_id=batch_id, build_date=started[:10])
    return _build_report(a, ledger, rows, out, refused, templates, started=started, batch_id=batch_id,
                         label=a.label, source_file=os.path.abspath(a.csv), written=appended,
                         done=f"{appended} rows appended to the {TAB} tab")


def cmd_rebuild(a, io, sl) -> int:
    started = report_mod.now_iso()
    batch_id = f"{started[:10]}-{S._stamp(started)}-RB"
    templates = S.load_templates(io)
    ids = read_ids(a.ids)
    header, tab_rows = S.read_tab(io, S.SELL_SIDE, TAB)
    rows = rebuild_rows(ids, tab_rows, S.read_sources(io, int(started[:4])))
    ledger, out, refused = build_rows(rows, templates, tab_rows, S.Lookups(sl),
                                      now=dt.datetime.now(dt.timezone.utc), rebuild=frozenset(ids))
    seen = {r["contact_id"] for r in out}
    stopped = [{"contact_id": cid, "status": "held", "reason": "stopped at rebuild, see the run report"}
               for cid in ids if cid not in seen]
    written = 0
    if a.apply and ledger.balanced():
        written = update_rebuilt(io, header, tab_rows, out + stopped, batch_id=batch_id, build_date=started[:10])
    return _build_report(a, ledger, rows, out, refused, templates, started=started, batch_id=batch_id,
                         label="rebuild", source_file=os.path.abspath(a.ids), written=written,
                         done=f"{written} {TAB} rows rewritten in place")


def _build_report(a, ledger, rows, out, refused, templates, *, started, batch_id, label, source_file, written,
                  done) -> int:
    built = [r for r in out if r["status"] == "built"]
    per_project: dict[str, int] = {}
    per_variant: dict[str, int] = {}
    for r in built:
        per_project[r["project"]] = per_project.get(r["project"], 0) + 1
        per_variant[f"{r['project']} {r['subject_variant']}"] = per_variant.get(f"{r['project']} {r['subject_variant']}", 0) + 1
    path, _ = report_mod.write_report(
        tool=S.TOOL, label=f"{S._stamp(started)}-sellers-build-csv-{label}-{'apply' if a.apply else 'dry'}",
        ledger=ledger, started=started, ended=report_mod.now_iso(), applied=bool(a.apply),
        extra={"kind": "sellers-build", "source": "csv", "csv": source_file, "batch_id": batch_id,
               "rebuild": label == "rebuild", "mode": MODE, "tab": TAB, "refused_projects": refused,
               "templates": templates, "appended": 0 if label == "rebuild" else written,
               "rewritten": written if label == "rebuild" else 0, "per_project": per_project,
               "per_variant": per_variant, "rows": out})
    print(f"batch {batch_id} · from {os.path.basename(source_file)} · {len(rows)} rows in")
    for tab, why in refused.items():
        print(f"  REFUSED project {tab}: {why}")
    print(f"built: {len(built)} · held: {sum(1 for r in out if r['status'] == 'held')}")
    for tab, n in sorted(per_project.items()):
        print(f"  {tab}: {n}  (" + ", ".join(f"{k.split()[-1]} {v}" for k, v in sorted(per_variant.items())
                                             if k.startswith(tab)) + ")")
    print(ledger.render().split("\n-- ")[0])
    print(f"report: {path}")
    if not ledger.balanced():
        print(ledger.render())
        return 1
    print(f"APPLIED: {done}." if a.apply
          else f"DRY RUN: nothing was written to the {TAB} tab. Re-run with --apply.")
    return 0


def cmd_sample(a) -> int:
    rows = [r for r in S.load_batch(a.batch)["report"]["rows"] if (r.get("check") or {}).get("result") == "pass"]
    if not rows:
        print("no passed rows in this batch (run `sellers check` with the agents' verdicts first)")
        return 1
    picked = random.Random(a.seed).sample(rows, min(a.n, len(rows)))
    for i, r in enumerate(picked, 1):
        print(f"===== {i} of {len(picked)} · {r['contact_id']}")
        print(plain_email(r))
    return 0


def cmd_send(a, io, sl) -> int:
    rep = S.load_batch(a.batch)["report"]
    if rep.get("kind") != "sellers-check" or not rep.get("checked") or rep.get("source") != "csv" or any(
            "check" not in r for r in rep["rows"]):
        raise S.Refused(f"{a.batch} is not a checked CSV batch: run `sellers check` on the build file first")
    if not (a.go_by or "").strip():
        raise S.Refused("real sends need --go-by NAME (who approved the sample)")
    started = report_mod.now_iso()
    templates_live = S.load_templates(io)
    ids = S.resolve_campaigns(sl, {CAMPAIGN})
    ledger, results = send_rows(rep["rows"], sl, apply=a.apply, limit=a.limit, campaign_id=ids[CAMPAIGN],
                                templates_live=templates_live, hold=read_hold(a.hold) if a.hold else None)
    updated = 0
    if a.apply:
        header, tab_rows = S.read_tab(io, S.SELL_SIDE, TAB)
        cols = [c for c in ("email_result", "email_campaign", "status") if c in header]
        where = {r.get("contact_id"): r for r in tab_rows}
        cells = []
        for res in results:
            t = where.get(res["contact_id"])
            if not t or res["result"].startswith("skipped:"):
                continue
            vals = {"email_result": res["result"], "email_campaign": res["campaign"],
                    "status": "added" if res["result"] == "added" else
                    "held" if res["result"].startswith("held:") else t.get("status", "")}
            cells += [(t["_row"], header.index(c), vals[c]) for c in cols]
            updated += 1
        S.TabWriter(io, MODE).update(cells)
    path, _ = report_mod.write_report(
        tool=S.TOOL, label=f"{S._stamp(started)}-sellers-send-csv-{'apply' if a.apply else 'dry'}", ledger=ledger,
        started=started, ended=report_mod.now_iso(), applied=bool(a.apply),
        extra={"kind": "sellers-send", "source": "csv", "batch_file": os.path.abspath(a.batch),
               "batch_id": rep.get("batch_id"), "mode": MODE, "go_by": a.go_by, "limit": a.limit,
               "hold_file": os.path.abspath(a.hold) if a.hold else "", "campaign": CAMPAIGN, "results": results})
    counts: dict[str, int] = {}
    for r in results:
        counts[r["result"]] = counts.get(r["result"], 0) + 1
    print(f"send {rep.get('batch_id')} (go by {a.go_by}): " + ", ".join(f"{k} {v}" for k, v in sorted(counts.items())))
    print(f"report: {path}")
    print(f"APPLIED: {updated} rows written back to the {TAB} tab." if a.apply
          else "DRY RUN: nothing was added to Smartlead. Re-run with --apply.")
    return 0 if ledger.balanced() else 1


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="tools.riverwell.sellers_csv")
    p.add_argument("--selftest", action="store_true")
    sub = p.add_subparsers(dest="cmd")
    b = sub.add_parser("build")
    b.add_argument("csv")
    b.add_argument("--label", required=True)
    b.add_argument("--apply", action="store_true")
    r = sub.add_parser("rebuild")
    r.add_argument("ids")
    r.add_argument("--apply", action="store_true")
    s = sub.add_parser("sample")
    s.add_argument("batch")
    s.add_argument("--n", type=int, default=10)
    s.add_argument("--seed", type=int, default=None)
    d = sub.add_parser("send")
    d.add_argument("batch")
    d.add_argument("--limit", type=int)
    d.add_argument("--go-by")
    d.add_argument("--hold")
    d.add_argument("--apply", action="store_true")
    a = p.parse_args(argv)
    if a.selftest:
        from tools.riverwell.test_sellers_csv import run
        return run()
    if a.cmd is None:
        p.print_help()
        return 0
    try:
        if a.cmd == "sample":
            return cmd_sample(a)
        io = S.GSheets()
        from tools.ingest import provider
        sl = provider.get(dry_run=not (a.cmd == "send" and a.apply), name="smartlead")
        if a.cmd == "build":
            return cmd_build(a, io, sl)
        if a.cmd == "rebuild":
            return cmd_rebuild(a, io, sl)
        return cmd_send(a, io, sl)
    except S.Refused as e:
        print(f"REFUSED: {e}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    from tools import observe
    sys.exit(observe.run(main, tool="riverwell.sellers_csv"))
