"""Riverwell seller send check (Mahan, 2026-12-06: the 40/40/20 rule).

Runs once a day before the seller window opens (08:00 America/Chicago).
Three jobs:

1. Caps. Capacity is the daily limits of the connected mailboxes on
   riverwell/sellers. Main contacts get a fixed share of it (`main_share_pct`,
   40, never above `main_share_max_pct`, 50): riverwell/sellers
   max_new_leads_per_day. Every follow-up due today goes first (that
   campaign's follow_up_percentage is 100). Second contacts fill the rest:
   riverwell/sellers-second max_new_leads_per_day = capacity - mains -
   follow-ups due. Follow-ups parked on the Microsoft mailboxes are not
   counted: they cannot use the Google capacity.
2. Second-contact timing. A second or third contact waits in
   riverwell/sellers-second as PAUSED until every main contact at the
   company has finished its sequence (follow-up sent, or bounced) and the
   last of those emails is `second_wait_days` (4) calendar days old, and the
   last extra contact emailed there is `extra_contact_gap_days` (7) old. Then
   it is resumed, one per company at a time.
3. Company reply guard. A real reply (out-of-office and bounce notices are
   not) or an unsubscribe from anyone at the company, in either campaign,
   keeps every not-yet-emailed second contact there paused for good.

A company is the email domain or the company name: either one matching is
the same company (each free-mail address is its own domain).
Settings come from the "Report settings" tab, the same as the daily report.

Dry run by default: prints the plan. --apply sets the caps and pauses or
resumes leads. Each run writes runs/<day>-riverwell-send-check.json (counts,
lead ids and reasons; no addresses).

    python3 -m tools.ingest.riverwell_send_check            # today's plan (US day)
    python3 -m tools.ingest.riverwell_send_check --apply    # ... and do it
    python3 -m tools.ingest.riverwell_send_check --apply --leads-only   # leave the caps alone

In prod EventBridge `gtm-ingest-riverwell-send-check` invokes gtm-ingest at
12:30 and 13:30 UTC with {"kind": "riverwell_send_check", "apply": true}:
16:30 and 17:30 Dubai, before the window opens (14:00 UTC in winter, 13:00
in summer). The second run catches leads loaded in between; running twice
changes nothing that the first run already set.
Never prints a key or a Smartlead mailbox object.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import sys
from datetime import date, datetime, timedelta, timezone

from . import riverwell_daily as D

FREE_MAIL = {"gmail.com", "googlemail.com", "yahoo.com", "hotmail.com", "outlook.com", "live.com",
             "msn.com", "aol.com", "icloud.com", "me.com", "mac.com", "comcast.net", "att.net",
             "sbcglobal.net", "verizon.net", "bellsouth.net", "protonmail.com", "proton.me"}
WAITING = ("STARTED", "PAUSED")       # a lead Smartlead has not emailed yet in a one-step campaign


def company_of(email: str) -> str:
    email = (email or "").strip().lower()
    domain = email.rsplit("@", 1)[-1]
    return email if domain in FREE_MAIL else domain


def keys_of(email: str, company: str = "") -> list[str]:
    """A company is known by its email domain and by its name, so a second
    contact at ageiss.com still finds its main at ageiss-inc.com."""
    name = re.sub(r"[^a-z0-9]", "", (company or "").lower())
    return [company_of(email)] + ([f"name:{name}"] if name else [])


def us_date(t: datetime) -> date:
    return (t + D.chicago_offset(t)).date()


# ── the plan (pure) ──────────────────────────────────────────────────────────
def caps(capacity: int, followups_due: int, main_queued: int, settings: dict[str, str]) -> dict:
    share = min(D.num(settings, "main_share_pct"), D.num(settings, "main_share_max_pct"))
    mains = min(int(capacity * share / 100 + 0.5), int(capacity * D.num(settings, "main_share_max_pct") / 100))
    mains_expected = min(mains, main_queued)          # a short main queue leaves room for seconds
    second = max(0, capacity - mains_expected - followups_due)
    return {"capacity": capacity, "main_share_pct": share, "main_cap": mains, "main_queued": main_queued,
            "followups_due": followups_due, "second_cap": second}


def company_state(main_rows: list[dict], second_rows: list[dict], replied_rows: list[dict],
                  paused_in_main: set[str] = frozenset(), names: dict[str, str] | None = None) -> dict[str, dict]:
    """Per company: whether it is stopped, whether a main still waits for its
    follow-up, the last main email and the last extra-contact email.
    `paused_in_main`: leads paused in the main campaign. Those that were
    emailed there are the second contacts sent before 6 Dec (one email, no
    follow-up), so they count as extra contacts, not mains. `names`: email ->
    company name, for the name key."""
    out: dict[str, dict] = {}
    names = names or {}

    def states(email: str) -> list[dict]:
        e = email.strip().lower()
        return [out.setdefault(k, {"stop": "", "main_pending": False, "main_last": None,
                                   "extra_last": None, "mains": 0}) for k in keys_of(e, names.get(e, ""))]
    for r in replied_rows:
        if (r.get("lead_category") or "") not in D.AUTO_REPLY and r.get("lead_email"):
            for s in states(r["lead_email"]):
                s["stop"] = "company_replied"
    by_main: dict[str, list[dict]] = {}
    extra_rows = list(second_rows)
    for r in main_rows:
        if r.get("sent_time") and r.get("lead_email"):
            if r["lead_email"].lower() in paused_in_main:
                extra_rows.append(r)
            else:
                by_main.setdefault(r["lead_email"].lower(), []).append(r)
    for email, rows in by_main.items():
        unsub = any(r.get("is_unsubscribed") for r in rows)
        last = max(D.parse_ts(r["sent_time"]) for r in rows)
        finished = any(int(r.get("sequence_number") or 0) >= 2 for r in rows) or any(r.get("is_bounced") for r in rows)
        for s in states(email):
            s["mains"] += 1
            if unsub and not s["stop"]:
                s["stop"] = "company_unsubscribed"
            s["main_last"] = max(filter(None, (s["main_last"], last)))
            s["main_pending"] = s["main_pending"] or not finished
    for r in extra_rows:
        if r.get("sent_time") and r.get("lead_email"):
            t = D.parse_ts(r["sent_time"])
            for s in states(r["lead_email"]):
                if r.get("is_unsubscribed") and not s["stop"]:
                    s["stop"] = "company_unsubscribed"
                s["extra_last"] = max(filter(None, (s["extra_last"], t)))
    return out


def merged(companies: dict[str, dict], keys: list[str]) -> dict:
    found = [companies[k] for k in keys if k in companies]
    if not found:
        return {}
    return {"stop": next((s["stop"] for s in found if s["stop"]), ""),
            "mains": sum(s["mains"] for s in found),
            "main_pending": any(s["main_pending"] for s in found),
            "main_last": max((s["main_last"] for s in found if s["main_last"]), default=None),
            "extra_last": max((s["extra_last"] for s in found if s["extra_last"]), default=None)}


def plan_seconds(leads: list[dict], emailed: set[str], companies: dict[str, dict], day: date,
                 settings: dict[str, str]) -> list[dict]:
    """One decision per not-yet-emailed lead in the second campaign:
    {id, status, want: active|paused, reason, action: resume|pause|none}."""
    wait = int(D.num(settings, "second_wait_days"))
    gap = int(D.num(settings, "extra_contact_gap_days"))
    out, chosen = [], set()
    # an already-active lead keeps its company's slot; then the oldest lead id
    order = sorted((l for l in leads if (l.get("status") or "").upper() in WAITING
                    and (l.get("email") or "").lower() not in emailed),
                   key=lambda l: ((l.get("status") or "").upper() != "STARTED", int(l.get("id") or 0)))
    for l in order:
        keys = keys_of(l["email"], l.get("company") or "")
        s = merged(companies, keys)
        if s.get("stop"):
            reason = s["stop"]
        elif not s.get("mains"):
            reason = "no_main_emailed"
        elif s.get("main_pending"):
            reason = "main_follow_up_not_sent"
        elif (day - us_date(s["main_last"])).days < wait:
            reason = "main_email_too_recent"
        elif s.get("extra_last") and (day - us_date(s["extra_last"])).days < gap:
            reason = "colleague_emailed_recently"
        elif chosen.intersection(keys):
            reason = "one_per_company"
        else:
            reason = "ok"
            chosen.update(keys)
        status = (l.get("status") or "").upper()
        want = "active" if reason == "ok" else "paused"
        action = ("resume" if want == "active" and status == "PAUSED"
                  else "pause" if want == "paused" and status == "STARTED" else "none")
        out.append({"id": l.get("id"), "status": status, "want": want, "reason": reason, "action": action})
    return out


# ── reads ────────────────────────────────────────────────────────────────────
def campaign_leads(sl: D.Smartlead, cid: str) -> list[dict]:
    """Every lead in the campaign: {id, email, status}. 100 a page."""
    out, offset = [], 0
    while True:
        d = sl._get(f"/campaigns/{cid}/leads", limit=100, offset=offset) or {}
        page = d.get("data") or []
        out += [{"id": (r.get("lead") or {}).get("id"), "email": ((r.get("lead") or {}).get("email") or "").lower(),
                 "company": (r.get("lead") or {}).get("company_name") or "", "status": r.get("status") or ""}
                for r in page]
        offset += 100
        if not page or offset >= int(d.get("total_leads") or 0):
            return out


def current_cap(sl: D.Smartlead, cid: str) -> int | None:
    c = sl._get(f"/campaigns/{cid}") or {}
    v = c.get("max_leads_per_day")
    return int(v) if v is not None else None


def build(day: date, settings: dict[str, str], sl: D.Smartlead) -> dict:
    main_id, second_id = settings["seller_campaign_id"], settings["seller_second_campaign_id"]
    main_rows, second_rows = sl.stats(main_id), sl.stats(second_id)
    replied = sl.stats(main_id, email_status="replied") + sl.stats(second_id, email_status="replied")
    paused_main = sl.lead_emails(main_id, "PAUSED")
    waiting = D.followups_waiting(main_rows, {(r.get("lead_email") or "").lower() for r in replied} | paused_main,
                                  D.step_delays(sl.sequences(main_id)), day)
    parked_before = D.parse_cutoff(settings.get("seller_parked_before", ""))
    due = [w for w in waiting if not (parked_before and w["first_sent"] and w["first_sent"] < parked_before)]
    mbox = D.mailbox_stats(sl.accounts(main_id))
    queued = int(((sl.analytics(main_id) or {}).get("campaign_lead_stats") or {}).get("notStarted") or 0)
    c = caps(mbox["capacity"], len(due), queued, settings)
    c["now"] = {"main": current_cap(sl, main_id), "second": current_cap(sl, second_id)}
    emailed = {(r.get("lead_email") or "").lower() for r in second_rows if r.get("sent_time")}
    seconds = campaign_leads(sl, second_id)
    names = {l["email"]: l["company"] for l in campaign_leads(sl, main_id) + seconds}
    decisions = plan_seconds(seconds, emailed,
                             company_state(main_rows, second_rows, replied, paused_main, names), day, settings)
    return {"day": day.isoformat(), "main_campaign": main_id, "second_campaign": second_id,
            "caps": c, "mailboxes_down": len(mbox["down"]), "seconds": decisions}


# ── writes ───────────────────────────────────────────────────────────────────
def apply_plan(p: dict, sl_write, set_caps: bool = True) -> dict:
    """`sl_write`: a live tools.ingest.smartlead provider. Caps first, then leads.
    `set_caps=False` (--leads-only) leaves both caps as they are."""
    done = {"caps": {}, "paused": 0, "resumed": 0, "failed": []}
    c = p["caps"]
    for key, cid, want in (("main", p["main_campaign"], c["main_cap"]), ("second", p["second_campaign"], c["second_cap"])):
        if set_caps and c["now"].get(key) != want:
            r = sl_write.update_campaign(cid, {"max_new_leads_per_day": want})
            done["caps"][key] = {"from": c["now"].get(key), "to": want, "unverified": r.get("unverified") or []}
    for d in p["seconds"]:
        if d["action"] == "none":
            continue
        try:
            sl_write._request("POST", f"/campaigns/{p['second_campaign']}/leads/{d['id']}/{d['action']}")
            done["paused" if d["action"] == "pause" else "resumed"] += 1
        except Exception as e:   # noqa: BLE001 — keep going, report each failure
            done["failed"].append({"id": d["id"], "action": d["action"], "error": type(e).__name__})
    return done


# ── run ──────────────────────────────────────────────────────────────────────
def summary_text(p: dict, done: dict | None) -> str:
    c, s = p["caps"], p["seconds"]
    count = lambda **kw: sum(1 for d in s if all(d[k] == v for k, v in kw.items()))
    reasons: dict[str, int] = {}
    for d in s:
        if d["want"] == "paused":
            reasons[d["reason"]] = reasons.get(d["reason"], 0) + 1
    lines = [f"Riverwell send check for {p['day']} (US day)",
             f"  capacity {c['capacity']}: mains {c['main_cap']} ({c['main_share_pct']:.0f}%, {c['main_queued']:,} queued), "
             f"follow-ups due {c['followups_due']}, second contacts {c['second_cap']}",
             f"  caps now: main {c['now'].get('main')}, second {c['now'].get('second')}",
             f"  second contacts not yet emailed: {len(s)}: {count(want='active')} go, "
             f"{count(want='paused')} wait; to resume {count(action='resume')}, to pause {count(action='pause')}"]
    lines += [f"    waiting: {n} {r.replace('_', ' ')}" for r, n in sorted(reasons.items(), key=lambda x: -x[1])]
    if p.get("mailboxes_down"):
        lines.append(f"  ⚠ {p['mailboxes_down']} mailbox(es) down on the main campaign")
    if done is not None:
        lines.append(f"  APPLIED: caps {done['caps'] or 'unchanged'}, paused {done['paused']}, "
                     f"resumed {done['resumed']}, failed {len(done['failed'])}")
    else:
        lines.append("  DRY RUN: nothing changed. Re-run with --apply.")
    return "\n".join(lines)


def write_run(p: dict, done: dict | None) -> str:
    runs = os.path.join(os.path.dirname(os.path.abspath(__file__)), "runs")
    os.makedirs(runs, exist_ok=True)
    path = os.path.join(runs, f"{p['day']}-riverwell-send-check.json")
    with open(path, "w") as f:
        json.dump({**p, "applied": done}, f, indent=1, default=str)
    return path


def run(day: date | None = None, apply: bool = False, env: dict | None = None,
        now: datetime | None = None, set_caps: bool = True) -> dict:
    env = dict(os.environ) if env is None else env
    day = day or D.chicago_now(now or datetime.now(timezone.utc)).date()
    settings, source = D.load_settings()
    p = build(day, settings, D.Smartlead(env.get("SMARTLEAD_API_KEY", "")))
    done = None
    if apply:
        from . import provider
        done = apply_plan(p, provider.get(dry_run=False, name="smartlead"), set_caps)
    return {"ok": not (done and done["failed"]), "plan": p, "applied": done, "settings_source": source,
            "text": summary_text(p, done)}


def run_from_env(apply: bool = False, day: str | None = None) -> dict:
    """The Lambda entry: {"kind": "riverwell_send_check", "apply": bool, "date"?: "YYYY-MM-DD"}."""
    r = run(date.fromisoformat(day) if day else None, apply=apply)
    c = r["plan"]["caps"]
    print("riverwell_send_check " + json.dumps({"ok": r["ok"], "day": r["plan"]["day"], "caps": c,
                                                 "applied": r["applied"]}, default=str), flush=True)
    return {"ok": r["ok"], "day": r["plan"]["day"], "caps": c, "applied": r["applied"]}


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="python3 -m tools.ingest.riverwell_send_check")
    ap.add_argument("--date", help="US day YYYY-MM-DD (default: today in Chicago)")
    ap.add_argument("--apply", action="store_true", help="set the caps and pause/resume leads")
    ap.add_argument("--leads-only", action="store_true", help="pause/resume leads, leave both caps as they are")
    a = ap.parse_args(argv)
    r = run(date.fromisoformat(a.date) if a.date else None, apply=a.apply, set_caps=not a.leads_only)
    print(r["text"])
    print(f"run file: {write_run(r['plan'], r['applied'])}")
    return 0 if r["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())
