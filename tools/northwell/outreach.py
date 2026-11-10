"""Northwell outreach (Luka 2026-11-10): Grok Bot's one command for email and
LinkedIn. One sheet row per contact holds all their copy; Luka approves the
row; this command sends what was approved and stops a contact everywhere.

No Attio (Luka: "no attio for this work please. we just use google sheet").
Email goes through Nairon's Smartlead account in two campaigns whose every
email is custom per contact (`northwell/buyers` on naironpartners.com,
`northwell/sellers` on nairongroup.com + naironglobal.com); Nairon's reply
agent ignores them (tools/ingest/events.py `foreign_campaign`). LinkedIn goes
through the engine with no Attio record (`attioRecordId` "", which the engine's
Attio mirror skips).

Everything is dry by default; `--apply` is the only thing that writes.

  python3 -m tools.northwell.outreach campaigns [--live] [--apply]
  python3 -m tools.northwell.outreach send ROWS.csv [--apply]
  python3 -m tools.northwell.outreach status ROWS.csv
  python3 -m tools.northwell.outreach start --side buyers|sellers [--apply]
  python3 -m tools.northwell.outreach stop --contact ID --side buyers|sellers
      [--email E] [--order-key K] --why replied-email|replied-linkedin|manual [--apply]
  python3 -m tools.northwell.outreach --selftest

ROWS.csv is the Contacts tab of either sheet, exported by Grok. Headers are
matched case- and space-insensitively: contact id, side, market, name (or
first name + last name), company, email, linkedin url, linkedin seat,
subject 1, email 1, email 2, email 3, linkedin note, linkedin message 1,
linkedin message 2, approved. Only rows with approved = yes are sent. The
results land in tools/northwell/runs/ for Grok to copy back to the sheet:
the Smartlead campaign, the engine order key (needed by `stop`), or why a
row was skipped.
"""
from __future__ import annotations

import argparse
import csv
import datetime as dt
import json
import re
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
RUNS = HERE / "runs"
OPENHOUR_PEOPLE = HERE.parent / "linkedin" / "runs" / "uae-network-2026-11-02" / "people.csv"

# Smartlead campaigns created 2026-11-10 (drafts until `start`).
SMARTLEAD = {"buyers": ("4439088", "northwell/buyers"), "sellers": ("4439097", "northwell/sellers")}
SIDE_TO_CAMPAIGN = {"buyer": "buyers", "uae-stakeholder": "buyers", "seller": "sellers"}

# Engine campaigns, one per seat; every invite carries a note.
ENGINE = {"luka-main": "li-northwell-luka", "mahan-main": "li-northwell-mahan"}
STEPS = [
    {"stepId": "invite", "delayAfterDays": 0},
    {"stepId": "m1", "delayAfterDays": 3},
    {"stepId": "m2", "delayAfterDays": 0},
]
# Recipient-local, Mon-Fri (0=Sun).
SEND_WINDOW = {"startLocal": "09:00", "endLocal": "17:00", "days": [1, 2, 3, 4, 5]}
TIMEZONE = {"US": "America/New_York", "UAE": "Asia/Dubai"}
NOTE_MAX = 280
BY = "luka"

EMAIL_FIELDS = ("subject_1", "email_1", "email_2", "email_3")
LI_FIELDS = ("linkedin_note", "linkedin_message_1", "linkedin_message_2")
RESULT_FIELDS = ("contact_id", "email_result", "email_campaign", "linkedin_result",
                 "linkedin_campaign", "linkedin_order_key")
STATUS_FIELDS = ("contact_id", "emails_sent", "email_replied", "last_reply_at", "reply_preview",
                 "linkedin_state", "next_step")
# Engine enrollment states that mean the person answered on LinkedIn.
LI_REPLIED = ("replied",)


# ─────────────────────────────────────────────────────────────── pure parts

def norm_key(header: str) -> str:
    return re.sub(r"[\s\-]+", "_", str(header or "").strip().lower())


def read_rows(path: str) -> list[dict]:
    with open(path, newline="", encoding="utf-8") as f:
        return [{norm_key(k): (v or "").strip() for k, v in row.items() if k} for row in csv.DictReader(f)]


def split_name(row: dict) -> tuple[str, str]:
    first, last = row.get("first_name", ""), row.get("last_name", "")
    if first or last:
        return first, last
    parts = row.get("name", "").split()
    return (parts[0], " ".join(parts[1:])) if parts else ("", "")


def public_identifier(url: str) -> str | None:
    m = re.search(r"linkedin\.com/in/([^/?#]+)", url or "", re.IGNORECASE)
    return m.group(1).strip("/") if m else None


def text_problem(texts: list[str]) -> str | None:
    joined = "".join(texts)
    if "—" in joined:
        return "em_dash"
    if "{" in joined or "}" in joined:
        return "unfilled_variable"
    return None


def email_problem(row: dict) -> str | None:
    if "@" not in row.get("email", ""):
        return "no_email"
    if any(not row.get(f) for f in EMAIL_FIELDS):
        return "missing_email_copy"
    if row.get("side") not in SIDE_TO_CAMPAIGN:
        return "unknown_side"
    return text_problem([row[f] for f in EMAIL_FIELDS])


def linkedin_problem(row: dict) -> str | None:
    if not public_identifier(row.get("linkedin_url", "")):
        return "no_linkedin_url"
    if row.get("linkedin_seat") not in ENGINE:
        return "unknown_seat"
    if any(not row.get(f) for f in LI_FIELDS):
        return "missing_linkedin_copy"
    if len(row["linkedin_note"]) > NOTE_MAX:
        return "note_too_long"
    if row.get("market") not in TIMEZONE:
        return "unknown_market"
    return text_problem([row[f] for f in LI_FIELDS])


def person_id(row: dict) -> str:
    return f"nw-{row['contact_id']}"


def build_lead(row: dict) -> dict:
    first, last = split_name(row)
    return {"email": row["email"].lower(), "first_name": first, "last_name": last,
            "company_name": row.get("company", ""),
            "custom_variables": {f: row[f] for f in EMAIL_FIELDS}}


def build_order(row: dict, ordered_at: int) -> dict:
    from tools.linkedin.engine_client import body_hash, order_immutable_hash, order_key
    seat = row["linkedin_seat"]
    cid, pid = ENGINE[seat], person_id(row)
    steps = [{"stepId": "invite", "text": row["linkedin_note"]},
             {"stepId": "m1", "text": row["linkedin_message_1"]},
             {"stepId": "m2", "text": row["linkedin_message_2"]}]
    hashes = [body_hash(s["text"]) for s in steps]
    return {
        "campaignId": cid,
        "personId": pid,
        "seatId": seat,
        "attioRecordId": "",
        "profileUrl": row["linkedin_url"],
        "publicIdentifier": public_identifier(row["linkedin_url"]),
        "steps": [{**s, "bodyHash": h} for s, h in zip(steps, hashes)],
        "noteRequiresHook": False,
        "variantIndex": 0,
        "recipientTimezone": TIMEZONE[row["market"]],
        "recipientTzSource": "default",
        "campaignWindow": {**SEND_WINDOW, "source": "tab"},
        "orderKey": order_key(cid, pid, seat, hashes),
        "orderImmutableHash": order_immutable_hash(cid, pid, seat, hashes),
        "orderedAt": ordered_at,
    }


def campaign_row(seat: str, copy_approved_at: int | None) -> dict:
    row = {"name": f"li/northwell/{seat.removesuffix('-main')}/note", "channel": "linkedin",
           "seatId": seat, "live": False, "steps": STEPS, "variant": "note",
           "noteRequiresHook": False, "sendWindow": SEND_WINDOW, "updatedBy": BY}
    if copy_approved_at:
        row["copyApprovedAt"] = copy_approved_at
    return row


def openhour_slugs(path: Path = OPENHOUR_PEOPLE) -> set[str]:
    if not path.exists():
        return set()
    with open(path, newline="", encoding="utf-8") as f:
        return {(r.get("public_identifier") or public_identifier(r.get("linkedin_url", "")) or "").lower()
                for r in csv.DictReader(f)} - {""}


# ─────────────────────────────────────────────────────────────── the work

def send_rows(rows: list[dict], sl, engine, *, openhour: set[str], now_ms: int) -> list[dict]:
    """One result per approved row. Email and LinkedIn are independent: a
    row with only an email (or only a LinkedIn URL) sends that channel."""
    approved = [r for r in rows if r.get("approved", "").lower() in ("yes", "y", "approved", "true")]
    emails = [r["email"].lower() for r in approved if "@" in r.get("email", "")]
    holding = sl.campaigns_holding(emails) if emails else {}
    ours = {cid for cid, _ in SMARTLEAD.values()}
    li_held = engine.holding([person_id(r) for r in approved if r.get("contact_id")]) if approved else {}
    results = []
    for row in approved:
        res = dict.fromkeys(RESULT_FIELDS, "")
        res["contact_id"] = row.get("contact_id", "")
        if not res["contact_id"]:
            res["email_result"] = res["linkedin_result"] = "skipped:no_contact_id"
            results.append(res)
            continue

        if row.get("email"):
            problem = email_problem(row)
            side = SIDE_TO_CAMPAIGN.get(row.get("side", ""))
            in_campaigns = {str(c) for c in holding.get(row["email"].lower(), set())}
            if problem:
                res["email_result"] = f"skipped:{problem}"
            elif in_campaigns - ours:
                res["email_result"] = "excluded:in_nairon_campaign"
            elif SMARTLEAD[side][0] in in_campaigns:
                res["email_result"], res["email_campaign"] = "already_enrolled", SMARTLEAD[side][1]
            else:
                ok = sl.add_lead(SMARTLEAD[side][0], build_lead(row))
                res["email_result"] = "added" if ok else "error:add_lead_refused"
                res["email_campaign"] = SMARTLEAD[side][1]

        if row.get("linkedin_url"):
            problem = linkedin_problem(row)
            if problem:
                res["linkedin_result"] = f"skipped:{problem}"
            elif public_identifier(row["linkedin_url"]).lower() in openhour:
                res["linkedin_result"] = "excluded:openhour_list"
            elif li_held.get(person_id(row)):
                res["linkedin_result"] = "already_ordered"
            else:
                from tools.linkedin.engine_client import EngineRejected
                order = build_order(row, now_ms)
                res["linkedin_campaign"], res["linkedin_order_key"] = order["campaignId"], order["orderKey"]
                try:
                    engine.submit_order(order)
                    res["linkedin_result"] = "ordered"
                except EngineRejected as e:
                    res["linkedin_result"] = f"refused:{e.code}"
        results.append(res)
    return results


def stop_contact(sl, engine, *, side: str, email: str | None, order_key: str | None, why: str) -> dict:
    """A reply on one channel stops the other; `manual` stops both. The
    channel they replied on already stopped itself (Smartlead stops on a
    reply, the engine on a LinkedIn reply)."""
    out = {"email": "", "linkedin": ""}
    if why in ("replied-linkedin", "manual"):
        if email:
            out["email"] = "paused" if sl.pause_lead(SMARTLEAD[side][0], email.lower()) else "not_found"
        else:
            out["email"] = "no_email"
    if why in ("replied-email", "manual"):
        if order_key:
            code = "sequence:replied" if why == "replied-email" else "sequence:order_cancelled"
            engine.cancel_order(code=code, by=BY, order_key=order_key, detail=f"northwell stop: {why}")
            out["linkedin"] = "cancelled"
        else:
            out["linkedin"] = "no_order_key"
    return out


def tally(results: list[dict]) -> dict[str, int]:
    counts: dict[str, int] = {}
    for r in results:
        for key in ("email_result", "linkedin_result"):
            if r[key]:
                k = f"{key.split('_')[0]}:{r[key].split(':')[0]}"
                counts[k] = counts.get(k, 0) + 1
    return counts


def plain_text(html: str) -> str:
    text = re.sub(r"<br\s*/?>|</p>", "\n", html or "", flags=re.IGNORECASE)
    text = re.sub(r"<[^>]+>", "", text)
    return re.sub(r"\s+", " ", text).strip()


def email_status(sl, campaign_name: str, email: str) -> dict:
    """Sent and reply counts from Smartlead's message history (types SENT and
    REPLY, the shape tools/ingest/dev_relay.py reads)."""
    cid = next((c for c, n in SMARTLEAD.values() if n == campaign_name), None)
    lead_id = sl._resolve_lead_id(email.lower()) if cid else None
    if not lead_id:
        return {"emails_sent": "", "email_replied": "not_found", "last_reply_at": "", "reply_preview": ""}
    data = sl._request("GET", f"/campaigns/{cid}/leads/{lead_id}/message-history") or {}
    items = [i for i in (data.get("history") if isinstance(data, dict) else data) or [] if isinstance(i, dict)]
    sent = [i for i in items if str(i.get("type") or "").upper() == "SENT"]
    replies = sorted((i for i in items if str(i.get("type") or "").upper() == "REPLY"),
                     key=lambda i: str(i.get("time") or ""))
    last = replies[-1] if replies else {}
    return {"emails_sent": str(len(sent)), "email_replied": "yes" if replies else "no",
            "last_reply_at": str(last.get("time") or ""), "reply_preview": plain_text(last.get("email_body", ""))[:300]}


def status_rows(rows: list[dict], sl, engine) -> list[dict]:
    """Where each sent contact stands, and the stop Grok should run when a
    reply on one channel has not yet stopped the other."""
    out = []
    for row in rows:
        if not (row.get("email_campaign") or row.get("linkedin_order_key")):
            continue
        st = dict.fromkeys(STATUS_FIELDS, "")
        st["contact_id"] = row.get("contact_id", "")
        if row.get("email_campaign") and row.get("email"):
            st.update(email_status(sl, row["email_campaign"], row["email"]))
        if row.get("linkedin_order_key"):
            order = engine.get_order(row["linkedin_order_key"])
            st["linkedin_state"] = (order or {}).get("state") or "not_found"
        li_replied = st["linkedin_state"] in LI_REPLIED
        li_running = st["linkedin_state"] not in ("", "not_found") and not li_replied \
            and not st["linkedin_state"].startswith("ended")
        if st["email_replied"] == "yes" and li_running:
            st["next_step"] = "stop --why replied-email"
        elif li_replied and st["email_replied"] == "no":
            st["next_step"] = "stop --why replied-linkedin"
        elif st["email_replied"] == "yes" or li_replied:
            st["next_step"] = "draft the answer"
        out.append(st)
    return out


def write_results(results: list[dict], label: str) -> Path:
    """The run report (tools/CLAUDE.md: every run writes runs/<date>-<label>.json)
    plus a CSV twin Grok copies back into the sheet."""
    RUNS.mkdir(parents=True, exist_ok=True)
    stem = RUNS / f"{dt.datetime.now().strftime('%Y-%m-%d-%H%M%S')}-{label}"
    fields = STATUS_FIELDS if label == "status" else RESULT_FIELDS
    with open(f"{stem}.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=fields)
        w.writeheader()
        w.writerows(results)
    with open(f"{stem}.json", "w", encoding="utf-8") as f:
        counts = {} if label == "status" else tally(results)
        json.dump({"label": label, "arrived": len(results), "counts": counts, "rows": results}, f, indent=1)
    return Path(f"{stem}.csv")


# ─────────────────────────────────────────────────────────────── CLI

def _clients(apply: bool):
    from tools.ingest import provider
    from tools.linkedin.engine_client import EngineClient
    return provider.get(dry_run=not apply, name="smartlead"), EngineClient(dry_run=not apply)


def cmd_campaigns(live: bool, apply: bool) -> None:
    _, engine = _clients(apply)
    approved_at = int(time.time() * 1000) if live else None
    for seat, cid in ENGINE.items():
        print(f"{'saving' if apply else 'would save'} {cid} ({seat}){', live' if live else ', not live'}")
        if apply:
            engine.put_campaign(cid, campaign_row(seat, approved_at))
            if live:
                engine.activate_campaign(cid, live=True, by=BY, reason="Northwell launch (Luka 2026-11-10)")


def cmd_send(path: str, apply: bool) -> None:
    sl, engine = _clients(apply)
    results = send_rows(read_rows(path), sl, engine, openhour=openhour_slugs(),
                        now_ms=int(time.time() * 1000))
    if not apply:
        for r in results:
            for key in ("email_result", "linkedin_result"):
                if r[key] in ("added", "ordered"):
                    r[key] = f"dry:{r[key]}"
    out = write_results(results, "send-" + ("apply" if apply else "dry"))
    counts = tally(results)
    print(f"{len(results)} approved rows · " + ", ".join(f"{k} {v}" for k, v in sorted(counts.items())))
    print(f"results: {out}")
    if not apply:
        print("DRY RUN: nothing was sent. Re-run with --apply.")


def cmd_status(path: str) -> None:
    sl, engine = _clients(False)
    results = status_rows(read_rows(path), sl, engine)
    out = write_results(results, "status")
    for r in results:
        if r["next_step"]:
            print(f"{r['contact_id']}: {r['next_step']} · email replied {r['email_replied']} · "
                  f"linkedin {r['linkedin_state']} · {r['reply_preview'][:80]}")
    print(f"{len(results)} contacts checked, {sum(1 for r in results if r['next_step'])} need action")
    print(f"results: {out}")


def cmd_start(side: str, apply: bool) -> None:
    sl, _ = _clients(apply)
    cid, name = SMARTLEAD[side]
    camp = sl.campaign(cid)
    if camp is None or camp.name != name:
        sys.exit(f"REFUSED: campaign {cid} is not {name}")
    print(f"{name}: {camp.status} -> {'starting' if apply else 'would start'}")
    if apply:
        sl.activate(cid)


def cmd_stop(a) -> None:
    sl, engine = _clients(a.apply)
    out = stop_contact(sl, engine, side=a.side, email=a.email, order_key=a.order_key, why=a.why)
    print(f"{a.contact}: email {out['email'] or '-'} · linkedin {out['linkedin'] or '-'}"
          + ("" if a.apply else " (DRY RUN)"))


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="tools.northwell.outreach")
    p.add_argument("--selftest", action="store_true")
    sub = p.add_subparsers(dest="cmd")
    c = sub.add_parser("campaigns"); c.add_argument("--live", action="store_true"); c.add_argument("--apply", action="store_true")
    s = sub.add_parser("send"); s.add_argument("rows"); s.add_argument("--apply", action="store_true")
    stt = sub.add_parser("status"); stt.add_argument("rows")
    st = sub.add_parser("start"); st.add_argument("--side", required=True, choices=list(SMARTLEAD)); st.add_argument("--apply", action="store_true")
    sp = sub.add_parser("stop")
    sp.add_argument("--contact", required=True)
    sp.add_argument("--side", required=True, choices=list(SMARTLEAD))
    sp.add_argument("--email")
    sp.add_argument("--order-key")
    sp.add_argument("--why", required=True, choices=["replied-email", "replied-linkedin", "manual"])
    sp.add_argument("--apply", action="store_true")
    a = p.parse_args(argv)
    if a.selftest:
        from tools.northwell.test_outreach import run
        return run()
    if a.cmd == "campaigns":
        cmd_campaigns(a.live, a.apply)
    elif a.cmd == "send":
        cmd_send(a.rows, a.apply)
    elif a.cmd == "status":
        cmd_status(a.rows)
    elif a.cmd == "start":
        cmd_start(a.side, a.apply)
    elif a.cmd == "stop":
        cmd_stop(a)
    else:
        p.print_help()
    return 0


if __name__ == "__main__":
    from tools import observe
    sys.exit(observe.run(main, tool="northwell.outreach"))
