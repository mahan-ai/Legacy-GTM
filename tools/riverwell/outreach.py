"""Riverwell outreach (Luka 2026-11-10; named Northwell until 2026-11-11): Grok Bot's one command for email and
LinkedIn. One sheet row per contact holds all their copy; Luka approves the
row; this command sends what was approved and stops a contact everywhere.

No Attio (Luka: "no attio for this work please. we just use google sheet").
Email goes through Nairon's Smartlead account in two campaigns whose every
email is custom per contact (`riverwell/buyers` on naironpartners.com,
`riverwell/sellers` on nairongroup.com + naironglobal.com); Nairon's reply
agent ignores them (tools/ingest/events.py `foreign_campaign`). LinkedIn goes
through the engine with no Attio record (`attioRecordId` "", which the engine's
Attio mirror skips).

Everything is dry by default; `--apply` is the only thing that writes.

  python3 -m tools.riverwell.outreach campaigns [--live] [--apply]
  python3 -m tools.riverwell.outreach send ROWS.csv [--apply]
  python3 -m tools.riverwell.outreach find-emails ROWS.csv [--apply] [--cap-usd N]
  python3 -m tools.riverwell.outreach status ROWS.csv
  python3 -m tools.riverwell.outreach network (--linkedin URL | --company NAME) [--seat luka-main|mahan-main]
  python3 -m tools.riverwell.outreach reply --contact ID --side buyers|sellers --email E
      (--text T | --text-file F) [--cc E] [--apply]
  python3 -m tools.riverwell.outreach start --side buyers|sellers [--apply]
  python3 -m tools.riverwell.outreach stop --contact ID --side buyers|sellers
      [--email E] [--order-key K] --why replied-email|replied-linkedin|manual [--apply]
  python3 -m tools.riverwell.outreach --selftest

ROWS.csv is the Contacts tab of either sheet, exported by Grok. Headers are
matched case- and space-insensitively: contact id, side, market, name (or
first name + last name), company, email, linkedin url, linkedin seat,
subject 1, email 1, email 2, email 3, linkedin note, linkedin message 1,
linkedin message 2, approved. Only rows with approved = yes are sent. The
results land in tools/riverwell/runs/ for Grok to copy back to the sheet:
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
SMARTLEAD = {"buyers": ("4439088", "riverwell/buyers"), "sellers": ("4439097", "riverwell/sellers")}
SIDE_TO_CAMPAIGN = {"buyer": "buyers", "uae-stakeholder": "buyers", "seller": "sellers"}

# Engine campaigns, one per seat; every invite carries a note.
ENGINE = {"luka-main": "li-riverwell-luka", "mahan-main": "li-riverwell-mahan"}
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
EMAIL_RESULT_FIELDS = ("contact_id", "email", "email_verification", "email_source", "result")
REPLY_FIELDS = ("contact_id", "email", "campaign", "their_reply_at", "from_mailbox", "result")
NETWORK_FIELDS = ("seat", "kind", "target", "target_name", "degree", "shared", "person", "headline", "linkedin_url")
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
    return f"rw-{row['contact_id']}"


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
    row = {"name": f"li/riverwell/{seat.removesuffix('-main')}/note", "channel": "linkedin",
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
            engine.cancel_order(code=code, by=BY, order_key=order_key, detail=f"riverwell stop: {why}")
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
    # By side, so a row still holding a pre-rename name (northwell/buyers) resolves too.
    cid = SMARTLEAD.get(str(campaign_name or "").rsplit("/", 1)[-1], (None,))[0]
    lead_id = sl._resolve_lead_id(email.lower()) if cid else None
    if not lead_id:
        return {"emails_sent": "", "email_replied": "not_found", "last_reply_at": "", "reply_preview": ""}
    items = history_items(sl, cid, lead_id)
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


def history_items(sl, cid: str, lead_id: str) -> list[dict]:
    data = sl._request("GET", f"/campaigns/{cid}/leads/{lead_id}/message-history") or {}
    return [i for i in (data.get("history") if isinstance(data, dict) else data) or [] if isinstance(i, dict)]


def reply_target(items: list[dict]) -> tuple[dict | None, str]:
    """(their latest reply, why there is none). Its ids are what
    reply-email-thread needs to answer inside the same thread, from the
    mailbox that emailed them (the shape tools/ingest/reply_agent.py `_gather`
    builds). An answer of ours already after it (or still queued) is refused,
    so a second run never sends twice."""
    replies = [i for i in items if str(i.get("type") or "").upper() == "REPLY"
               and i.get("stats_id") and i.get("message_id")]
    if not replies:
        return None, "no_reply_in_thread"
    last = max(replies, key=lambda i: str(i.get("time") or ""))
    after = [i for i in items if str(i.get("type") or "").upper() == "SENT"
             and (not i.get("time") or str(i["time"]) > str(last.get("time") or ""))]
    if after:
        return None, "already_answered"
    return {"stats_id": last["stats_id"], "message_id": last["message_id"], "time": str(last.get("time") or ""),
            "email_body": last.get("email_body") or "", "to": str(last.get("to") or "")}, ""


def reply_contact(sl, *, side: str, email: str, text: str, cc: str = "", apply: bool) -> dict:
    """Send Luka's approved answer to the contact's latest email reply, in the
    same thread. Dry (apply False) reads Smartlead and sends nothing."""
    from tools.ingest.reply_agent import text_to_html
    cid, name = SMARTLEAD[side]
    res = {"email": email, "campaign": name, "their_reply_at": "", "from_mailbox": "", "result": ""}
    problem = "empty_text" if not text.strip() else text_problem([text])
    if problem:
        return {**res, "result": f"refused:{problem}"}
    lead_id = sl._resolve_lead_id(email.strip().lower())
    if not lead_id:
        return {**res, "result": "refused:not_in_smartlead"}
    target, why = reply_target(history_items(sl, cid, lead_id))
    if not target:
        return {**res, "result": f"refused:{why}"}
    res.update(their_reply_at=target["time"], from_mailbox=target["to"])
    if not apply:
        return {**res, "result": "dry:would_send"}
    body = {"email_stats_id": target["stats_id"], "email_body": text_to_html(text), "add_signature": False,
            "reply_message_id": target["message_id"], "reply_email_time": target["time"],
            "reply_email_body": target["email_body"]}
    if cc.strip():
        body["cc"] = cc.strip()
    sl._request("POST", f"/campaigns/{cid}/reply-email-thread", body=body)
    return {**res, "result": "sent"}


DEGREE = {"FIRST_DEGREE": "1st", "SECOND_DEGREE": "2nd", "THIRD_DEGREE": "3rd", "OUT_OF_NETWORK": "out of network"}


def network_lookup(engine, *, seat: str, kind: str, target: str, wait_max_s: int = 120, sleep=time.sleep) -> dict:
    """One warm-path lookup through the engine (tools/linkedin/convex/network.ts).
    A `too_soon` refusal (lookups are 60 s apart per seat) waits it out once
    when the wait is short; every other refusal comes straight back."""
    answer = engine.network_lookup(seat, kind, target, "grok")
    retry = answer.get("retryAfterSeconds") or 0
    if answer.get("status") == "refused" and answer.get("reason") == "too_soon" and 0 < retry <= wait_max_s:
        sleep(retry + 1)
        answer = engine.network_lookup(seat, kind, target, "grok")
    return answer


def network_rows(answer: dict) -> list[dict]:
    """One row per connection found (or one row saying none), for the run CSV."""
    base = {"seat": answer.get("seat", ""), "kind": answer.get("kind", ""), "target": answer.get("target", ""),
            "target_name": answer.get("name", ""), "degree": DEGREE.get(answer.get("distance", ""), answer.get("distance", "")),
            "shared": answer.get("sharedCount", "")}
    people = answer.get("people") or []
    if not people:
        return [{**base, "person": "", "headline": "", "linkedin_url": ""}]
    return [{**base, "person": p.get("name", ""), "headline": p.get("headline", ""),
             "linkedin_url": f"https://www.linkedin.com/in/{p['publicIdentifier']}" if p.get("publicIdentifier") else ""}
            for p in people]


def bare_domain(value: str) -> str:
    v = re.sub(r"^https?://", "", (value or "").strip().lower()).split("/")[0]
    return v.removeprefix("www.")


def email_targets(rows: list[dict]) -> list[dict]:
    """Rows that still need an email: a contact id, a first and last name, a
    company domain (a `domain` or `website` column), and no email yet."""
    out = []
    for row in rows:
        first, last = split_name(row)
        domain = bare_domain(row.get("domain") or row.get("website") or "")
        if row.get("contact_id") and not row.get("email") and first and last and "." in domain:
            out.append({**row, "_first": first, "_last": last, "_domain": domain})
    return out


def find_emails(targets: list[dict], *, cap_usd: float | None = None, stations=None) -> tuple[list[dict], float]:
    """The finder's own email chain, station for station as tools/finder/contact.py
    runs it, without Attio: catch-all probe, the company's pattern, Findymail ->
    Prospeo -> Anymailfinder, the vulnv check, one more vendor for a rejected find.
    Only a Verified or Catch-all address is returned as found."""
    import os
    from tools.finder import convention, finders, verify as verify_mod
    from tools.finder.apify import ApifyClient
    from tools.finder.budget import Budget
    from tools.finder.config import load as load_config
    from tools.finder.contact import FLAGS, REASONS, PickPerson, _not_personal, _second_pass
    from tools.finder.http import urllib_transport
    from tools.finder.models import Account
    from tools.ingest.ledger import Ledger
    from tools.ingest.write import SENDABLE_VERIFICATION

    cfg = load_config()
    budget = Budget(cfg["usd_per_run"] if cap_usd is None else cap_usd, cfg["unit_cost_usd"])
    ledger = Ledger("riverwell-emails", REASONS, FLAGS)
    apify = ApifyClient()
    accounts: dict[str, Account] = {}
    people = []
    for t in targets:
        acct = accounts.setdefault(t["_domain"], Account(
            record_id=f"rw-acct:{t['_domain']}", name=t.get("company") or t["_domain"], domain=t["_domain"],
            linkedin=None, employee_range=None, sub_niche=[], sweep_state=None, catch_all=None,
            email_convention=None, known_emails=[]))
        people.append(PickPerson(account=acct, first_name=t["_first"], last_name=t["_last"],
                                 job_title=t.get("role") or None, linkedin=t.get("linkedin_url") or None,
                                 record_id=person_id(t)))
    calls: list = []
    catch_all = convention.probe_catch_all(list(accounts), apify=apify, config=cfg, budget=budget, evidence={})
    with_email, no_email = convention.apply_convention(people, ledger.stage("convention"), apify=apify,
                                                       config=cfg, budget=budget, catch_all=catch_all)
    vendors = finders.build_vendors(cfg, os.environ, transport=urllib_transport)
    found, _ = finders.run_waterfall(no_email, ledger.stage("finders"), vendors=vendors, on_found=lambda f: None,
                                     budget=budget, config=cfg, calls=calls, screen=_not_personal)
    verified = verify_mod.verify(with_email + found, ledger.stage("verify"), apify=apify, config=cfg,
                                 budget=budget, catch_all=catch_all)
    _, reverified = _second_pass(with_email + found, ledger=ledger, vendors=vendors, cfg=cfg, budget=budget,
                                 apify=apify, catch_all=catch_all, on_found=lambda f: None, calls=calls)
    good = {p.record_id: p for p in list(verified) + list(reverified)
            if p.email and p.email_verification in SENDABLE_VERIFICATION}
    results = []
    for t, p in zip(targets, people):
        g = good.get(p.record_id)
        if g:
            results.append({"contact_id": t["contact_id"], "email": g.email, "email_verification": g.email_verification,
                            "email_source": g.email_source or "", "result": "found"})
        else:
            grade = p.email_verification or ""
            results.append({"contact_id": t["contact_id"], "email": "", "email_verification": grade,
                            "email_source": p.email_source or "",
                            "result": f"not_sendable:{grade}" if p.email else "not_found"})
    return results, round(budget.spent_usd, 4)


def write_results(results: list[dict], label: str) -> Path:
    """The run report (tools/CLAUDE.md: every run writes runs/<date>-<label>.json)
    plus a CSV twin Grok copies back into the sheet."""
    RUNS.mkdir(parents=True, exist_ok=True)
    stem = RUNS / f"{dt.datetime.now().strftime('%Y-%m-%d-%H%M%S')}-{label}"
    fields = (STATUS_FIELDS if label == "status" else EMAIL_RESULT_FIELDS if label.startswith("emails")
              else REPLY_FIELDS if label.startswith("reply") else NETWORK_FIELDS if label.startswith("network")
              else RESULT_FIELDS)
    with open(f"{stem}.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=fields)
        w.writeheader()
        w.writerows(results)
    with open(f"{stem}.json", "w", encoding="utf-8") as f:
        counts = {} if label == "status" or label.startswith(("emails", "reply", "network")) else tally(results)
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
                engine.activate_campaign(cid, live=True, by=BY, reason="Riverwell launch (Luka 2026-11-10; renamed from Northwell 2026-11-12)")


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


def cmd_find_emails(path: str, apply: bool, cap_usd: float | None) -> None:
    targets = email_targets(read_rows(path))
    print(f"{len(targets)} contacts need an email (name + company domain, no email yet)")
    if not apply:
        for t in targets[:10]:
            print(f"  {t['contact_id']}: {t['_first']} {t['_last']} @ {t['_domain']}")
        print("DRY RUN: no lookups (lookups cost credits). Re-run with --apply.")
        return
    results, spent = find_emails(targets, cap_usd=cap_usd)
    out = write_results(results, "emails")
    found = sum(1 for r in results if r["result"] == "found")
    print(f"found {found} of {len(results)} · spent ${spent}")
    print(f"results: {out}")


def cmd_reply(a) -> None:
    if bool(a.text) == bool(a.text_file):
        raise SystemExit("give exactly one of --text or --text-file")
    text = a.text if a.text else Path(a.text_file).read_text(encoding="utf-8")
    sl, _ = _clients(a.apply)
    r = {"contact_id": a.contact, **reply_contact(sl, side=a.side, email=a.email, text=text, cc=a.cc or "",
                                                  apply=a.apply)}
    out = write_results([r], "reply-" + ("apply" if a.apply else "dry"))
    print(f"{a.contact} {a.email}: {r['result']}"
          + (f" (their reply {r['their_reply_at']}, from {r['from_mailbox'] or 'the mailbox that emailed them'})"
             if r["their_reply_at"] else ""))
    print(f"results: {out}")
    if r["result"].startswith("dry:"):
        print("DRY RUN: nothing was sent. Re-run with --apply.")


def cmd_network(a) -> None:
    from tools.linkedin.engine_client import EngineClient
    if bool(a.linkedin) == bool(a.company):
        raise SystemExit("give exactly one of --linkedin or --company")
    kind, target = ("person", a.linkedin) if a.linkedin else ("company", a.company)
    answer = network_lookup(EngineClient(dry_run=True), seat=a.seat, kind=kind, target=target)
    status = answer.get("status")
    if status in ("refused", "failed"):
        wait = answer.get("retryAfterSeconds")
        print(f"{status}: {answer.get('reason')}" + (f" (retry in {round(wait / 60)} min)" if wait else "")
              + f" · lookups left today on {a.seat}: {answer.get('leftToday', '?')}")
        return
    people = answer.get("people") or []
    if kind == "person":
        print(f"{answer.get('name') or target}: {DEGREE.get(answer.get('distance', ''), answer.get('distance', '?'))}"
              f" degree from {a.seat}, {answer.get('sharedCount', '?')} shared connection(s)"
              + (" (from the 7-day cache)" if status == "cached" else ""))
    else:
        print(f"{a.seat}'s connections at {target}: {len(people)}" + (" (from the 7-day cache)" if status == "cached" else ""))
    for p in people:
        print(f"  {p.get('name')} · {p.get('headline', '')[:90]} · linkedin.com/in/{p.get('publicIdentifier', '')}")
    out = write_results(network_rows(answer), "network")
    print(f"lookups left today on {a.seat}: {answer.get('leftToday', '?')} · results: {out}")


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
    p = argparse.ArgumentParser(prog="tools.riverwell.outreach")
    p.add_argument("--selftest", action="store_true")
    sub = p.add_subparsers(dest="cmd")
    c = sub.add_parser("campaigns"); c.add_argument("--live", action="store_true"); c.add_argument("--apply", action="store_true")
    s = sub.add_parser("send"); s.add_argument("rows"); s.add_argument("--apply", action="store_true")
    fe = sub.add_parser("find-emails"); fe.add_argument("rows"); fe.add_argument("--apply", action="store_true")
    fe.add_argument("--cap-usd", type=float)
    stt = sub.add_parser("status"); stt.add_argument("rows")
    nw = sub.add_parser("network")
    nw.add_argument("--linkedin")
    nw.add_argument("--company")
    nw.add_argument("--seat", default="luka-main", choices=list(ENGINE))
    rp = sub.add_parser("reply")
    rp.add_argument("--contact", required=True)
    rp.add_argument("--side", required=True, choices=list(SMARTLEAD))
    rp.add_argument("--email", required=True)
    rp.add_argument("--text")
    rp.add_argument("--text-file")
    rp.add_argument("--cc")
    rp.add_argument("--apply", action="store_true")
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
        from tools.riverwell.test_outreach import run
        return run()
    if a.cmd == "campaigns":
        cmd_campaigns(a.live, a.apply)
    elif a.cmd == "send":
        cmd_send(a.rows, a.apply)
    elif a.cmd == "find-emails":
        cmd_find_emails(a.rows, a.apply, a.cap_usd)
    elif a.cmd == "status":
        cmd_status(a.rows)
    elif a.cmd == "reply":
        cmd_reply(a)
    elif a.cmd == "network":
        cmd_network(a)
    elif a.cmd == "start":
        cmd_start(a.side, a.apply)
    elif a.cmd == "stop":
        cmd_stop(a)
    else:
        p.print_help()
    return 0


if __name__ == "__main__":
    from tools import observe
    sys.exit(observe.run(main, tool="riverwell.outreach"))
