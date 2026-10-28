"""
Attio lead lists (Luka, 2026-10-09: "everything setup on attio to see
interested leads and replied leads there"; decisions.md 2026-10-09, "Chase
system for replied leads"). Luka's two people lists are the live view of
every lead conversation:

- `replied_leads` (aa60b0e1…): every HUMAN reply (not an auto-reply, not
  empty).
- `interested_leads` (52472da9…): intent yes, later or question. An entry,
  once there, is only ever updated (a later "soft no" shows on it).

One entry per person per list, the person found in Attio by email. Nothing
here deletes or renames an entry, an attribute or an option (the same
create-only posture as `schema.py`: an Attio option title can only be
archived by a human in the UI).

**The contract** the reply agent, the chase and the unsubscribe call:

    sync_lead(state, *, email, attio=None, now=None, extra=None) -> dict

`state` is the fast-reply thread state (`reply-threads/<email>.json`, or a
stub with `lead_email` / `campaign_name`). The values come from
`derive(state)`, then `extra` on top (keys = the attribute slugs in
`ATTRIBUTES`; `extra` always wins; "" clears an attribute). It upserts the
`replied_leads` entry, and the `interested_leads` entry when the intent is
yes / later / question (or one already exists). It never raises: a failure
logs `kind=lead_lists_failed` and returns `{"ok": False}`. A person not in
Attio gets no entry (`kind=lead_lists_skipped`).

The derived chase view (`chase()`) is the chase's own `chase.plan` (one
definition of the cadence: touch n due `chase.OFFSETS[n-1]` = 2 / 5 / 10 /
20 days after OUR ANSWER to their latest reply, a weekend moved to the
Friday before), in the lists' words. First match wins:
- intent unsubscribed or opted out -> Stopped - unsubscribed; intent hard
  no -> Closed - said no
- a Cal.com booking on the thread -> Booked (next step the call, due its day)
- the plan stopped: opted out / unsubscribed in Smartlead -> Stopped -
  unsubscribed, a second no -> Closed - said no; our objection reply sent
  -> Closed - said no; touch 4 sent -> Closed - no answer after 4
- an open draft (an answer or a touch waiting for Send) -> Waiting on Luka,
  "Send the draft in Slack"
- their reply unanswered (or an Unsubscribe? card pending) -> Waiting on
  Luka, "Reply to them"
- their date not yet followed up -> Scheduled, "Follow-up on their date"
- otherwise -> Scheduled, "Follow-up <n> if no reply", due the plan's date
`touch` is the plan's touches sent since their last reply (`extra` wins).
The chase passes its own status words (`chase.sync_extra`); they are mapped
here, at the sync boundary (`attio_status`: Chasing / Waiting for their
date -> Scheduled, Waiting on our answer or a draft pending -> Waiting on
Luka, Stopped -> Stopped - unsubscribed or Closed - said no). Only options
that exist are written. "Stopped - unsubscribed" is sticky: a later sync
keeps it unless `extra` sets `chase_status` itself.

    python3 -m tools.ingest.lead_lists schema [--apply]
    python3 -m tools.ingest.lead_lists backfill [--since 2026-10-06] [--apply]
    python3 -m tools.ingest.lead_lists --selftest      # fakes only, no network
"""
from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
import time
import urllib.parse
import urllib.request
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

from . import chase as chase_mod

REPLIED_LIST = "aa60b0e1-fba6-4458-afcb-fed5611e58b0"
INTERESTED_LIST = "52472da9-bbab-4c1c-9403-3b4d3f26073f"
LISTS = {"replied_leads": REPLIED_LIST, "interested_leads": INTERESTED_LIST}

INTENTS = ("yes", "later", "question", "soft no", "objection", "other", "hard no", "unsubscribed")
POSITIVE_INTENTS = frozenset({"yes", "later", "question"})
LANES = ("sales", "podcast", "mentorship", "content")
WAITING = "Waiting on Luka"
SCHEDULED = "Scheduled"
BOOKED = "Booked"
CLOSED_QUIET = "Closed - no answer after 4"
CLOSED_NO = "Closed - said no"
STOPPED = "Stopped - unsubscribed"
CHASE_STATUSES = (WAITING, SCHEDULED, BOOKED, CLOSED_QUIET, CLOSED_NO, STOPPED)
# The chase's status words (chase.py) -> the Chase status options above.
# Stopped is split by why (`attio_status`); a draft pending is Waiting on Luka.
CHASE_TO_ATTIO = {chase_mod.CHASING: SCHEDULED, chase_mod.WAITING_DATE: SCHEDULED,
                  chase_mod.WAITING_ANSWER: WAITING, chase_mod.BOOKED: BOOKED,
                  chase_mod.SAID_NO: CLOSED_NO, chase_mod.NO_ANSWER: CLOSED_QUIET,
                  # A magnet owed pauses the chase (Luka, 2026-10-25): the
                  # Chase status field has no "waiting on a magnet" option of
                  # its own, so it reads the same as any other Luka-side wait.
                  chase_mod.MAGNET: WAITING}
# (The cadence itself is `chase.OFFSETS`, Luka 2026-10-09: touch n is due
# 2 / 5 / 10 / 20 days after our answer; read through `chase.plan`.)
PREVIEW_CHARS = 280
CLEAR = ""

ATTRIBUTES: list[dict] = [
    {"api_slug": "last_message_at", "title": "Last message from them", "type": "timestamp", "options": [],
     "description": "When they last wrote to us."},
    {"api_slug": "last_message_preview", "title": "Preview", "type": "text", "options": [],
     "description": "Their last reply, their words only (no signature or quoted history)."},
    {"api_slug": "intent", "title": "Intent", "type": "select", "options": list(INTENTS),
     "description": "What their last reply means."},
    {"api_slug": "lane", "title": "Lane", "type": "select", "options": list(LANES),
     "description": "The campaign's lane."},
    {"api_slug": "campaign", "title": "Campaign", "type": "text", "options": [],
     "description": "The Smartlead campaign they replied to."},
    {"api_slug": "touch", "title": "Touch (0-4)", "type": "number", "options": [],
     "description": "0 = they just replied; 1-4 = our follow-ups since, unanswered."},
    {"api_slug": "next_step", "title": "Next step", "type": "text", "options": [],
     "description": "What happens next in this conversation."},
    {"api_slug": "next_step_due", "title": "Next step due", "type": "date", "options": [],
     "description": "When the next step is due."},
    {"api_slug": "chase_status", "title": "Chase status", "type": "select", "options": list(CHASE_STATUSES),
     "description": "Where the chase stands."},
    {"api_slug": "last_touch_at", "title": "Last email from us", "type": "timestamp", "options": [],
     "description": "When we last emailed them in this thread."},
    {"api_slug": "slack_thread", "title": "Slack thread", "type": "text", "options": [],
     "description": "The lead's Slack thread in #alerts (permalink)."},
]
SLUGS = {a["api_slug"]: a for a in ATTRIBUTES}

# Backfill sources (2026-10-09).
SHEET_ID = "1lmqrTyC8lY5zuK_Le3rF7MsioZdEZ6jtYEtHe_fH8fU"
SHEET_RANGE = "'Replies'!A1:O200"
STATE_BUCKET = "gtm-hub-ingest-751127636682"
STATE_PREFIX = "prod/reply-threads/"
CAL_BOOKINGS = "https://api.cal.com/v2/bookings"
RUNS_DIR = Path(__file__).parent / "runs"
# The sheet's Type column for a reply nobody wrote by hand.
AUTO_SHEET_TYPES = frozenset({"out of office", "left company", "address closed", "bounce",
                              "empty reply", "referral", "auto-reply", "auto reply"})
SHEET_INTENTS = {"yes": "yes", "later": "later", "question": "question", "other": "other",
                 "soft no": "soft no", "not interested": "soft no", "hard no": "hard no",
                 "hard no (second no)": "hard no", "unsubscribed": "unsubscribed"}
# Smartlead categories that mean an auto-reply (events.AUTO_REPLY_CATEGORIES + Wrong Person).
AUTO_CATEGORIES = frozenset({"out of office", "sender originated bounce", "wrong person"})
JEV_INTENTS = {"interested": "yes", "meeting_request": "yes", "question": "question",
               "not_interested": "soft no", "unsubscribe": "hard no", "other_human": "other"}


# ─────────────────────────────────────────────────────────────── helpers

def _default_log(**fields) -> None:
    print("fastreply " + json.dumps(fields, default=str, sort_keys=True), flush=True)


def _parse(value) -> datetime | None:
    if isinstance(value, datetime):
        return value if value.tzinfo else value.replace(tzinfo=timezone.utc)
    if not value:
        return None
    try:
        moment = datetime.fromisoformat(str(value).strip().replace("Z", "+00:00"))
    except ValueError:
        return None
    return moment if moment.tzinfo else moment.replace(tzinfo=timezone.utc)


def _ts(value) -> str | None:
    moment = _parse(value)
    if moment is None:
        return None
    moment = moment.astimezone(timezone.utc)
    return moment.strftime("%Y-%m-%dT%H:%M:%S.") + f"{moment.microsecond // 1000:03d}Z"


def _day(value) -> str | None:
    """YYYY-MM-DD: a date string as is, a moment as its US Eastern day."""
    if isinstance(value, date) and not isinstance(value, datetime):
        return value.isoformat()
    text = str(value or "").strip()
    if re.fullmatch(r"\d{4}-\d{2}-\d{2}", text):
        return text
    moment = _parse(value)
    if moment is None:
        return None
    from .reply_agent import _et
    return _et(moment).date().isoformat()


def intent_label(value) -> str | None:
    """Any intent spelling (agent intents, objection kinds, Jev-ish words) as
    a list option, or None."""
    text = str(value or "").strip().lower().replace("_", " ")
    if text.startswith("objection"):
        return "objection"
    text = {"unsubscribe": "unsubscribed", "opt out": "unsubscribed", "not interested": "soft no",
            "hard no (second no)": "hard no"}.get(text, text)
    return text if text in INTENTS else None


def intent_for(result: dict, ev: dict) -> str | None:
    """The list intent for one reply turn of the agent: the objection kind,
    else the model's intent, else (model failed) Jev for a positive reply."""
    action = (result or {}).get("action")
    if action in chase_mod.OPTED_OUT_ACTIONS:
        return "unsubscribed"
    if action == "objection_closed":
        return "hard no"
    if action in ("hard_no", "objection_opened", "reply_opened"):
        return intent_label((result or {}).get("objection"))
    if (result or {}).get("intent"):
        return intent_label(result["intent"])
    jev = str(((ev or {}).get("reply_class") or {}).get("type") or "")
    if (ev or {}).get("is_positive") and jev in ("interested", "meeting_request", "question"):
        return JEV_INTENTS[jev]
    return None


def _safe_error(e: Exception) -> str:
    """Type, HTTP status and Attio's error code only: an Attio 400 can echo a
    value, and a reply's text never goes to a log."""
    text = str(e)
    status = re.search(r"-> (\d{3})", text)
    code = re.search(r'"code"\s*:\s*"([a-z_]+)"', text)
    return " ".join(p for p in (type(e).__name__, status.group(1) if status else "",
                                code.group(1) if code else "") if p)


# ─────────────────────────────────────────────────────────────── the view

def attio_status(status, state: dict | None) -> str | None:
    """A chase status in the lists' words, or None (no such option: never
    written, never created). The chase's words are mapped (`CHASE_TO_ATTIO`);
    Stopped is "Stopped - unsubscribed" when they opted out or Smartlead
    unsubscribed them, else "Closed - said no"; Scheduled with a draft
    waiting for Send is "Waiting on Luka"."""
    s, text = state or {}, str(status or "")
    if text == chase_mod.STOPPED:
        return STOPPED if chase_mod.stop_kind(s) == "unsubscribed" else CLOSED_NO
    mapped = CHASE_TO_ATTIO.get(text) or (text if text in CHASE_STATUSES else None)
    if mapped == SCHEDULED and s.get("open_drafts"):
        return WAITING
    return mapped


def chase(state: dict | None, *, now: datetime, touch: int = 0, intent: str | None = None) -> dict:
    """chase_status, next_step, next_step_due for this thread (rules in the
    module docstring), from `chase.plan`. "" clears next_step /
    next_step_due. `touch` is unused (the plan counts the touches)."""
    s = state or {}

    def view(status: str, step: str = CLEAR, due=None) -> dict:
        return {"chase_status": status, "next_step": step, "next_step_due": (_day(due) or CLEAR) if due else CLEAR}

    if intent == "unsubscribed" or chase_mod.is_opted_out(s):
        return view(STOPPED)
    if intent == "hard no":
        return view(CLOSED_NO)
    bookings = [b for b in s.get("bookings") or [] if isinstance(b, dict)]
    if bookings:
        last = bookings[-1]
        return view(BOOKED, f"Call {last.get('label') or ''}".strip(), last.get("start"))
    p = chase_mod.plan(s, now)
    status = attio_status(p["status"], s)
    if status in (BOOKED, STOPPED, CLOSED_QUIET) or (status == CLOSED_NO and not s.get("open_drafts")):
        return view(status)
    if s.get("open_drafts"):
        return view(WAITING, "Send the draft in Slack", _parse(s.get("last_draft_at")) or now)
    if status == WAITING or not p.get("touch"):
        return view(WAITING, "Reply to them", _parse(s.get("last_reply_at")) or now)
    if p.get("from_date") and p["touch"] == 1:
        return view(SCHEDULED, "Follow-up on their date", p["due"])
    return view(SCHEDULED, f"Follow-up {p['touch']} if no reply", p["due"])


def derive(state: dict | None, *, now: datetime, touch: int = 0, intent: str | None = None) -> dict:
    """Every attribute the thread state answers, plus the chase view."""
    from .reply_agent import lane_of, slack_thread_link
    s = state or {}
    out: dict = {}
    campaign = str(s.get("campaign_name") or "").strip()
    if campaign:
        out["campaign"] = campaign
        if lane_of(campaign):
            out["lane"] = lane_of(campaign)
    link = slack_thread_link(s.get("channel"), s.get("thread_ts"))
    if link:
        out["slack_thread"] = link
    if _parse(s.get("last_reply_at")):
        out["last_message_at"] = _ts(s["last_reply_at"])
    if _parse(s.get("last_sent_at")):
        out["last_touch_at"] = _ts(s["last_sent_at"])
    out["touch"] = chase_mod.plan(s, now)["sent"]
    out.update(chase(s, now=now, touch=touch, intent=intent))
    return out


def encode(values: dict) -> dict:
    """`entry_values` for Attio: each slug in its type's shape, "" -> []
    (cleared). A select value that is not one of its options is dropped:
    nothing here creates an option at write time."""
    out: dict = {}
    for slug, value in values.items():
        spec = SLUGS.get(slug)
        if spec is None or value is None:
            continue
        if isinstance(value, str) and value == CLEAR:
            out[slug] = []
            continue
        kind = spec["type"]
        if kind == "timestamp":
            encoded = _ts(value)
        elif kind == "date":
            encoded = _day(value)
        elif kind == "number":
            try:
                encoded = int(value)
            except (TypeError, ValueError):
                encoded = None
        elif kind == "select":
            encoded = str(value) if str(value) in spec["options"] else None
        else:
            encoded = str(value)[:PREVIEW_CHARS if slug == "last_message_preview" else 500]
        if encoded is not None:
            out[slug] = encoded
    return out


def _flat(entry_values: dict) -> dict:
    """An entry's current values, `{slug: value}` (select titles, numbers)."""
    out: dict = {}
    for slug, items in (entry_values or {}).items():
        if not items or not isinstance(items, list):
            continue
        first = items[0] if isinstance(items[0], dict) else {}
        option = first.get("option") if isinstance(first.get("option"), dict) else {}
        out[slug] = option.get("title") if option.get("title") else first.get("value")
    return out


# ──────────────────────────────────────────────────────────── Attio calls

def _entries(attio, person_id: str) -> dict[str, str]:
    """This person's entry id on each of our lists (the oldest, if a human
    added a second one)."""
    data = attio._request("GET", f"/objects/people/records/{person_id}/entries")["data"] or []
    out: dict[str, str] = {}
    for item in sorted(data, key=lambda e: str(e.get("created_at") or "")):
        list_id = str(item.get("list_id") or (item.get("id") or {}).get("list_id") or "")
        entry_id = item.get("entry_id") or (item.get("id") or {}).get("entry_id")
        if list_id in LISTS.values() and entry_id and list_id not in out:
            out[list_id] = entry_id
    return out


def plan_lead(state: dict | None, *, email: str, attio, now: datetime, extra: dict | None = None) -> dict:
    """Reads only: the person, their entries, the values and what a sync
    would do on each list. Raises on an Attio error."""
    explicit = {k: v for k, v in (extra or {}).items() if k in SLUGS and v is not None}
    if "intent" in explicit:
        label = intent_label(explicit["intent"])
        if label:
            explicit["intent"] = label
        else:
            explicit.pop("intent")
    person = attio.resolve_by("people", "email_addresses", email)
    if not person:
        return {"person_id": None}
    person_id = person["id"]["record_id"]
    entries = _entries(attio, person_id)
    current: dict = {}
    if entries.get(REPLIED_LIST):
        data = attio._request("GET", f"/lists/{REPLIED_LIST}/entries/{entries[REPLIED_LIST]}")["data"]
        current = _flat((data or {}).get("entry_values") or {})
    try:
        touch = int(explicit.get("touch", current.get("touch") or 0) or 0)
    except (TypeError, ValueError):
        touch = 0
    intent = explicit.get("intent") or intent_label(current.get("intent"))
    if "chase_status" in explicit:
        # The chase's own words, mapped at this boundary (never a new option).
        mapped = attio_status(explicit["chase_status"], state)
        if mapped:
            explicit["chase_status"] = mapped
        else:
            explicit.pop("chase_status")
    values = {**derive(state, now=now, touch=touch, intent=intent), **explicit}
    if current.get("chase_status") == STOPPED and "chase_status" not in explicit:
        # Unsubscribed stays unsubscribed unless the caller says otherwise
        # (the reply turn's own "hard no" lands after the unsubscribe's sync).
        for slug in ("chase_status", "next_step", "next_step_due"):
            values.pop(slug, None)
        if intent_label(current.get("intent")) == "unsubscribed":
            values.pop("intent", None)
    actions: dict[str, str] = {}
    for name, list_id in LISTS.items():
        if entries.get(list_id):
            actions[name] = "update"
        elif list_id == REPLIED_LIST or values.get("intent") in POSITIVE_INTENTS:
            actions[name] = "create"
    return {"person_id": person_id, "person": person, "entries": entries, "current": current,
            "values": values, "actions": actions}


def _smartlead_last_sent(email: str, campaign_id) -> str | None:
    """Our latest SENT to this lead in this campaign, from Smartlead's own
    history: the cold email included, and any reply sent before the agent
    existed (Clint, 2026-10-07). None on any failure."""
    try:
        from .smartlead import SmartleadProvider
        p = SmartleadProvider(dry_run=True)
        lead = p._request("GET", "/leads/", params={"email": email}) or {}
        lead_id = lead.get("id")
        cids = [str(c.get("campaign_id")) for c in lead.get("lead_campaign_data") or []]
        if campaign_id and str(campaign_id) in cids:
            cids = [str(campaign_id)]
        best = None
        for cid in cids:
            hist = p._request("GET", f"/campaigns/{cid}/leads/{lead_id}/message-history") or {}
            for m in hist.get("history") or []:
                t = str(m.get("time") or "")
                if str(m.get("type") or "").upper() == "SENT" and t and (best is None or t > best):
                    best = t
        return best
    except Exception:
        return None


def _with_smartlead_last_sent(state, email: str, attio, extra: dict | None) -> dict | None:
    """Luka 2026-10-12: "Last email from us" was blank for Clint (answered by
    hand before the agent) and Alison (her cold email). Fill it from
    Smartlead when the agent's own state has no later send. Real Attio only:
    tests and dry runs never call Smartlead."""
    from .attio import Attio
    if (extra or {}).get("last_touch_at") or not isinstance(attio, Attio) or getattr(attio, "dry_run", True):
        return extra
    sent = _smartlead_last_sent(email, (state or {}).get("campaign_id"))
    mine = _parse((state or {}).get("last_sent_at"))
    if sent and (mine is None or (_parse(sent) and _parse(sent) > mine)):
        return {**(extra or {}), "last_touch_at": _ts(sent)}
    return extra


def sync_lead(state: dict | None, *, email: str, attio=None, now: datetime | None = None,
              extra: dict | None = None, log=None) -> dict:
    """Upsert this lead's entries (module docstring). Never raises."""
    log = log or _default_log
    lead = str(email or "").strip().lower()
    try:
        if not lead:
            raise ValueError("no email")
        moment = now or datetime.now(timezone.utc)
        if attio is None:
            from .attio import Attio
            attio = Attio(dry_run=False)
        if chase_mod.is_ignored(state):
            # A generic-inbox referral we chose to ignore is not a conversation.
            log(kind="lead_lists_skipped", lead=lead, reason="ignored")
            return {"ok": True, "skipped": "ignored"}
        extra = _with_smartlead_last_sent(state, lead, attio, extra)
        plan = plan_lead(state, email=lead, attio=attio, now=moment, extra=extra)
        if not plan["person_id"]:
            log(kind="lead_lists_skipped", lead=lead, reason="not_in_attio")
            return {"ok": False, "reason": "not_in_attio"}
        if getattr(attio, "dry_run", False):
            return {"ok": True, "dry_run": True, "person_id": plan["person_id"],
                    "lists": plan["actions"], "values": plan["values"]}
        body = encode(plan["values"])
        written: dict[str, str] = {}
        for name, action in plan["actions"].items():
            list_id = LISTS[name]
            if action == "update":
                attio._request("PATCH", f"/lists/{list_id}/entries/{plan['entries'][list_id]}",
                               {"data": {"entry_values": body}})
                written[name] = "updated"
            else:
                attio._request("POST", f"/lists/{list_id}/entries", {"data": {
                    "parent_record_id": plan["person_id"], "parent_object": "people",
                    "entry_values": body}})
                written[name] = "created"
        log(kind="lead_lists", lead=lead, person=plan["person_id"], intent=plan["values"].get("intent"),
            chase=plan["values"].get("chase_status"), **written)
        return {"ok": True, "person_id": plan["person_id"], "lists": written, "values": plan["values"]}
    except Exception as e:
        log(kind="lead_lists_failed", lead=lead, error=_safe_error(e))
        return {"ok": False, "error": _safe_error(e)}


# ──────────────────────────────────────────────────────────────── schema

def ensure_schema(attio, *, apply: bool) -> dict:
    """Create-only: every attribute in `ATTRIBUTES` on both lists, and every
    select option. Reads first; never archives, renames or deletes. An
    attribute a human archived, or one with another type, is reported, not
    touched."""
    report: dict = {"created": [], "options_created": [], "present": [], "problems": []}
    for name, list_id in LISTS.items():
        have = {a["api_slug"]: a for a in attio._request("GET", f"/lists/{list_id}/attributes")["data"]}
        for spec in ATTRIBUTES:
            slug = spec["api_slug"]
            got = have.get(slug)
            existing: set[str] = set()
            if got is None:
                if apply:
                    attio._request("POST", f"/lists/{list_id}/attributes", {"data": {
                        "title": spec["title"], "description": spec["description"], "api_slug": slug,
                        "type": spec["type"], "is_multiselect": False, "is_required": False,
                        "is_unique": False, "default_value": None, "config": {}}})
                report["created"].append(f"{name}.{slug} ({spec['type']}) \"{spec['title']}\"")
            elif got.get("is_archived"):
                report["problems"].append(f"{name}.{slug}: archived by a human, not recreated")
                continue
            elif got.get("type") != spec["type"]:
                report["problems"].append(f"{name}.{slug}: type {got.get('type')}, wanted {spec['type']}")
                continue
            else:
                report["present"].append(f"{name}.{slug}")
                if spec["options"]:
                    options = attio._request("GET", f"/lists/{list_id}/attributes/{slug}/options")["data"]
                    existing = {o.get("title") for o in options}
            for title in spec["options"]:
                if title in existing:
                    continue
                if apply:
                    attio._request("POST", f"/lists/{list_id}/attributes/{slug}/options",
                                   {"data": {"title": title}})
                report["options_created"].append(f"{name}.{slug}: {title}")
    return report


# ────────────────────────────────────────────────────────────── backfill

def _sheet_moment(text: str) -> datetime | None:
    """'2026-10-09 09:51' (US Eastern, the sheet's format) as UTC."""
    try:
        naive = datetime.strptime(str(text or "").strip(), "%Y-%m-%d %H:%M")
    except ValueError:
        return None
    try:
        from zoneinfo import ZoneInfo
        return naive.replace(tzinfo=ZoneInfo("America/New_York")).astimezone(timezone.utc)
    except Exception:
        return naive.replace(tzinfo=timezone(timedelta(hours=-4))).astimezone(timezone.utc)


def sheet_intent(kind: str) -> str | None:
    text = str(kind or "").strip().lower()
    if text.startswith("objection"):
        return "objection"
    return SHEET_INTENTS.get(text)


def plan_backfill(*, since: date, sheet_rows: list, threads: dict, smartlead: list[dict], now: datetime,
                  classify=None, bookings=None, do_not_contact=None) -> tuple[list[dict], list[dict]]:
    """(leads to write, leads left out with why). A lead is human when the
    agent opened a thread for it, else when a sheet row reads human, else
    (Smartlead only) when the text is not empty, the Smartlead category is
    not an auto-reply and Jev does not read an auto-reply. Its latest reply
    (Smartlead first, else the sheet) gives the time and preview."""
    from .reply_text import html_to_text, reply_body, split_name
    start = datetime(since.year, since.month, since.day, tzinfo=timezone.utc)
    leads: dict[str, dict] = {}

    def lead(email: str) -> dict:
        return leads.setdefault(email, {"email": email, "name": "", "campaign": "", "campaign_id": "",
                                        "sheet": [], "replies": [], "category": "", "unsubscribed": False,
                                        "thread": None, "sheet_link": ""})

    for row in (sheet_rows or [])[1:]:
        row = list(row) + [""] * (15 - len(row))
        email = str(row[3] or "").strip().lower()
        moment = _sheet_moment(row[0])
        if not email or not moment or moment < start:
            continue
        item = lead(email)
        item["name"] = item["name"] or row[1]
        item["campaign"] = item["campaign"] or row[4]
        if str(row[12]).startswith("https://"):
            item["sheet_link"] = row[12]
        item["sheet"].append({"at": moment, "type": str(row[7] or "").strip().lower(), "text": row[6]})
    for email, state in (threads or {}).items():
        moments = [_parse(state.get(k)) for k in ("last_reply_at", "opened_at")]
        if not any(m and m >= start for m in moments):
            continue
        item = lead(email.lower())
        item["thread"] = state
        item["name"] = item["name"] or state.get("lead_name") or ""
        item["campaign"] = state.get("campaign_name") or item["campaign"]
        item["campaign_id"] = str(state.get("campaign_id") or "")
    for sl in smartlead or []:
        replies = [r for r in sl.get("replies") or [] if (_parse(r.get("time")) or start) >= start]
        if not replies:
            continue
        item = lead(str(sl["email"]).lower())
        item["name"] = item["name"] or sl.get("name") or ""
        item["campaign"] = item["campaign"] or sl.get("campaign") or ""
        item["campaign_id"] = item["campaign_id"] or str(sl.get("campaign_id") or "")
        item["category"] = str(sl.get("category") or "").strip().lower()
        item["unsubscribed"] = item["unsubscribed"] or bool(sl.get("unsubscribed"))
        item["replies"] += [{"at": _parse(r.get("time")), "text": html_to_text(r.get("text"))}
                            for r in replies]

    rows, left_out = [], []
    for email, item in sorted(leads.items()):
        first, last = split_name(item["name"])
        latest_sl = max((r for r in item["replies"] if r["at"]), key=lambda r: r["at"], default=None)
        human_rows = [r for r in item["sheet"] if r["type"] not in AUTO_SHEET_TYPES]
        jev_intent = None
        if item["thread"] and chase_mod.is_ignored(item["thread"]):
            left_out.append({"email": email, "why": "ignored (generic inbox referral)"})
            continue
        if item["thread"]:
            why = "thread"
        elif human_rows:
            why = "sheet"
        elif item["sheet"]:
            left_out.append({"email": email, "why": f"auto-reply (sheet: {item['sheet'][-1]['type']})"})
            continue
        else:
            text = reply_body(latest_sl["text"], first, last) if latest_sl else ""
            if not text.strip():
                left_out.append({"email": email, "why": "empty reply"})
                continue
            if item["category"] in AUTO_CATEGORIES:
                left_out.append({"email": email, "why": f"auto-reply (Smartlead: {item['category']})"})
                continue
            answer = classify(text) if classify else None
            if not answer:
                left_out.append({"email": email, "why": "unclassified (no Jev answer), check by hand"})
                continue
            if answer.get("type") in ("out_of_office", "left_company", "bounce_or_block", "auto_response") and \
                    float(answer.get("confidence") or 0) >= 0.6:
                left_out.append({"email": email, "why": f"auto-reply (Jev: {answer.get('type')})"})
                continue
            why, jev_intent = "jev", JEV_INTENTS.get(str(answer.get("type")))
        if latest_sl:
            at, text = latest_sl["at"], latest_sl["text"]
        else:
            newest = max(human_rows or item["sheet"], key=lambda r: r["at"])
            at, text = newest["at"], newest["text"]
        state = dict(item["thread"] or {"lead_email": email, "lead_name": item["name"],
                                        "campaign_name": item["campaign"], "campaign_id": item["campaign_id"]})
        objection = state.get("objection") or {}
        unsubscribed = item["unsubscribed"] or bool(do_not_contact and do_not_contact(email))
        if unsubscribed:
            intent = "unsubscribed"
        elif state.get("kind") == "objection" and objection.get("closed_at"):
            intent = "hard no"
        elif state.get("kind") == "objection" and objection.get("type"):
            intent = intent_label(objection["type"])
        elif human_rows:
            intent = sheet_intent(max(human_rows, key=lambda r: r["at"])["type"])
        else:
            intent = jev_intent
        booked = [b for b in (bookings(email) if bookings else []) if b.get("start")]
        if booked and not state.get("bookings"):
            state["bookings"] = booked
        extra = {"last_message_at": _ts(at), "touch": 0,
                 "last_message_preview": reply_body(text, first, last)[:PREVIEW_CHARS]}
        if intent:
            extra["intent"] = intent
        if not state.get("thread_ts") and item["sheet_link"]:
            extra["slack_thread"] = item["sheet_link"]
        if unsubscribed:
            extra.update(chase_status=STOPPED, next_step=CLEAR, next_step_due=CLEAR)
        rows.append({"email": email, "name": item["name"], "why": why, "intent": intent,
                     "state": state, "extra": extra,
                     "view": {**derive(state, now=now, touch=0, intent=intent), **extra}})
    return rows, left_out


def smartlead_replies(since: date, *, sl=None, sleep=time.sleep) -> list[dict]:
    """Every lead with a REPLY since `since` in a live campaign (not
    archived, not drafted, not dev-*): one statistics read per campaign,
    then one lead lookup + one message-history read per replied lead, a
    pause between calls (Smartlead rate-limits; `_request` backs off on 429)."""
    if sl is None:
        from .smartlead import SmartleadProvider
        sl = SmartleadProvider(dry_run=True)
    camps = sl._request("GET", "/campaigns")
    camps = camps if isinstance(camps, list) else (camps or {}).get("data") or []
    found: dict[tuple[str, str], dict] = {}
    for camp in camps:
        name = str(camp.get("name") or "")
        if camp.get("status") in ("ARCHIVED", "DRAFTED") or name.startswith("dev-"):
            continue
        offset = 0
        while True:
            page = sl._request("GET", f"/campaigns/{camp['id']}/statistics",
                               params={"email_status": "replied", "limit": 100, "offset": offset})
            data = (page or {}).get("data") or []
            for row in data:
                if str(row.get("reply_time") or "") >= since.isoformat():
                    key = (str(row.get("lead_email") or "").lower(), str(camp["id"]))
                    item = found.setdefault(key, {"email": key[0], "campaign_id": key[1], "campaign": name,
                                                  "name": row.get("lead_name"), "replies": []})
                    item["category"] = row.get("lead_category")
                    item["unsubscribed"] = bool(row.get("is_unsubscribed"))
            if len(data) < 100:
                break
            offset += 100
        sleep(0.5)
    for (email, cid), item in found.items():
        lead = sl._request("GET", "/leads/", params={"email": email}) or {}
        if lead.get("id"):
            history = (sl._request("GET", f"/campaigns/{cid}/leads/{lead['id']}/message-history") or {})
            item["replies"] = [{"time": h.get("time"), "text": h.get("email_body") or ""}
                               for h in history.get("history") or []
                               if str(h.get("type") or "").upper() == "REPLY"]
        sleep(0.5)
    return list(found.values())


def s3_threads(bucket: str = STATE_BUCKET, prefix: str = STATE_PREFIX, run=subprocess.run) -> dict[str, dict]:
    """The prod thread states, read with the aws CLI (no boto3 locally)."""
    listing = run(["aws", "s3api", "list-objects-v2", "--bucket", bucket, "--prefix", prefix,
                   "--output", "json"], capture_output=True, text=True, check=True)
    out: dict[str, dict] = {}
    for obj in json.loads(listing.stdout or "{}").get("Contents") or []:
        body = run(["aws", "s3", "cp", f"s3://{bucket}/{obj['Key']}", "-"],
                   capture_output=True, text=True, check=True)
        state = json.loads(body.stdout or "null") or {}
        email = state.get("lead_email") or urllib.parse.unquote(obj["Key"].rsplit("/", 1)[-1][:-5])
        out[str(email).lower()] = state
    return out


def sheet_rows(run=subprocess.run) -> list:
    """The Replies tab, via Luka's crm@ helper (`~/bin/gsheets`)."""
    done = run([os.path.expanduser("~/bin/gsheets"), "get", SHEET_ID, SHEET_RANGE],
               capture_output=True, text=True, check=True)
    return json.loads(done.stdout or "[]")


def cal_bookings(email: str, *, key: str | None = None) -> list[dict]:
    """Accepted Cal.com bookings with this attendee (team + personal)."""
    key = key or os.environ.get("CAL_API_KEY", "")
    if not key:
        return []
    url = CAL_BOOKINGS + "?" + urllib.parse.urlencode({"attendeeEmail": email, "take": 50})
    request = urllib.request.Request(url, headers={"Authorization": f"Bearer {key}",
                                                   "cal-api-version": "2024-08-13",
                                                   "User-Agent": "gtm-hub-lead-lists/1.0"})
    with urllib.request.urlopen(request, timeout=30) as response:
        data = json.load(response).get("data") or []
    return [{"start": b.get("start"), "label": f"{str(b.get('start') or '')[:10]} ({b.get('title')})",
             "uid": b.get("uid")} for b in data if b.get("status") == "accepted"]


# ───────────────────────────────────────────────────────────────── CLI

def cmd_schema(args) -> int:
    from .attio import Attio
    report = ensure_schema(Attio(dry_run=not args.apply), apply=args.apply)
    verb = "created" if args.apply else "would create"
    for line in report["created"]:
        print(f"  {verb}: {line}")
    for line in report["options_created"]:
        print(f"  {verb} option: {line}")
    for line in report["problems"]:
        print(f"  PROBLEM: {line}")
    print(f"{len(report['created'])} attribute(s) and {len(report['options_created'])} option(s) {verb}; "
          f"{len(report['present'])} already there; {len(report['problems'])} problem(s)")
    return 1 if report["problems"] else 0


def cmd_backfill(args) -> int:
    from .attio import Attio
    from . import jev
    since = date.fromisoformat(args.since)
    now = datetime.now(timezone.utc)
    attio = Attio(dry_run=not args.apply)
    print(f"reading sources since {since} (sheet, prod thread states, Smartlead, Cal.com) ...", flush=True)
    persons: dict[str, dict | None] = {}

    def person(email: str):
        if email not in persons:
            persons[email] = attio.resolve_by("people", "email_addresses", email)
        return persons[email]

    def dnc(email: str) -> bool:
        p = person(email)
        return bool(p and attio.value(p, "do_not_contact") is True)

    rows, left_out = plan_backfill(
        since=since, sheet_rows=sheet_rows(), threads=s3_threads(), smartlead=smartlead_replies(since),
        now=now, classify=lambda text: jev.classify_reply(text, timeout=10), bookings=cal_bookings,
        do_not_contact=dnc)
    record: dict = {"since": since.isoformat(), "apply": bool(args.apply), "at": _ts(now),
                    "left_out": left_out, "leads": []}
    print(f"\n{len(rows)} human lead(s), {len(left_out)} left out")
    for out in left_out:
        print(f"  left out: {out['email']}: {out['why']}")
    print()
    written = 0
    for row in rows:
        if args.apply:
            result = sync_lead(row["state"], email=row["email"], attio=attio, now=now, extra=row["extra"])
            lists = result.get("lists") or {}
            ok = result.get("ok")
            values = result.get("values") or row["view"]
            written += len(lists)
            outcome = ", ".join(f"{k} {v}" for k, v in lists.items()) or result.get("reason") or result.get("error")
        else:
            plan = plan_lead(row["state"], email=row["email"], attio=attio, now=now, extra=row["extra"])
            ok = bool(plan["person_id"])
            values = plan.get("values") or row["view"]
            outcome = ", ".join(f"{k} {v}" for k, v in (plan.get("actions") or {}).items()) \
                if ok else "not in Attio: no entry"
        print(f"  {row['name'] or row['email']} <{row['email']}> [{row['why']}]")
        for slug in ("intent", "lane", "campaign", "touch", "chase_status", "next_step", "next_step_due",
                     "last_message_at", "last_touch_at", "slack_thread", "last_message_preview"):
            if values.get(slug) not in (None, ""):
                shown = str(values[slug]).replace("\n", " ")
                print(f"      {slug}: {shown[:110]}")
        print(f"      -> {'' if ok else 'NOT WRITTEN: '}{outcome}")
        record["leads"].append({"email": row["email"], "intent": values.get("intent"),
                                "chase_status": values.get("chase_status"),
                                "next_step": values.get("next_step"), "next_step_due": values.get("next_step_due"),
                                "outcome": outcome, "ok": ok})
    print(f"\n{'entries written' if args.apply else 'dry run, nothing written'}: {written if args.apply else 0}")
    RUNS_DIR.mkdir(exist_ok=True)
    label = "lead-lists-backfill" + ("" if args.apply else "-dry")
    path = RUNS_DIR / f"{now.date().isoformat()}-{label}.json"
    path.write_text(json.dumps(record, indent=1, default=str) + "\n")
    print(f"run record: {path}")
    return 0


# ───────────────────────────────────────────────────────────── selftest

class _FakeAttio:
    """Attio's list and record-entry endpoints in memory, every call kept."""

    def __init__(self, people: dict[str, str] | None = None, dnc: set | None = None) -> None:
        self.dry_run = False
        self.people = dict(people or {})
        self.dnc = set(dnc or ())
        self.attrs: dict[str, dict[str, dict]] = {lid: {} for lid in LISTS.values()}
        self.options: dict[tuple[str, str], list[dict]] = {}
        self.entries: dict[str, dict[str, dict]] = {lid: {} for lid in LISTS.values()}
        self.calls: list[tuple] = []
        self.fail = ""
        self._n = 0

    @staticmethod
    def value(record: dict, slug: str):
        items = (record.get("values") or {}).get(slug) or []
        return items[0].get("value") if items else None

    def resolve_by(self, obj: str, attribute: str, value: str):
        self.calls.append(("RESOLVE", value, None))
        if self.fail:
            raise RuntimeError(f"GET /objects/people -> 503: {self.fail}")
        pid = self.people.get(value)
        if not pid:
            return None
        return {"id": {"record_id": pid},
                "values": {"do_not_contact": [{"value": True}] if value in self.dnc else []}}

    def _request(self, method: str, path: str, body=None):
        self.calls.append((method, path, body))
        if self.fail:
            raise RuntimeError(f"{method} {path} -> 503: {self.fail}")
        parts = path.strip("/").split("/")
        if parts[0] == "objects" and parts[-1] == "entries":
            pid = parts[3]
            return {"data": [{"list_id": lid, "list_api_slug": "x", "entry_id": eid, "created_at": e["created"]}
                             for lid, entries in self.entries.items() for eid, e in entries.items()
                             if e["parent"] == pid]}
        lid = parts[1]
        if parts[2] == "attributes":
            if len(parts) == 3 and method == "GET":
                return {"data": list(self.attrs[lid].values())}
            if len(parts) == 3:
                spec = body["data"]
                self.attrs[lid][spec["api_slug"]] = {"api_slug": spec["api_slug"], "type": spec["type"],
                                                     "title": spec["title"], "is_archived": False}
                return {"data": spec}
            slug = parts[3]
            if slug not in self.attrs[lid]:
                raise RuntimeError(f"{method} {path} -> 404: not_found")
            if method == "GET":
                return {"data": self.options.get((lid, slug), [])}
            if any(o["title"] == body["data"]["title"] for o in self.options.get((lid, slug), [])):
                raise RuntimeError(f"{method} {path} -> 400: duplicate option")
            self.options.setdefault((lid, slug), []).append({"title": body["data"]["title"]})
            return {"data": body["data"]}
        # entries
        if method == "POST":
            self._n += 1
            eid = f"e{self._n}"
            self.entries[lid][eid] = {"parent": body["data"]["parent_record_id"], "created": f"t{self._n:03d}",
                                      "values": {}}
            self._apply(lid, eid, body["data"]["entry_values"])
            return {"data": {"id": {"entry_id": eid}}}
        eid = parts[3]
        if method == "PATCH":
            self._apply(lid, eid, body["data"]["entry_values"])
            return {"data": {}}
        values = self.entries[lid][eid]["values"]
        return {"data": {"entry_values": {
            slug: ([{"option": {"title": v}}] if SLUGS[slug]["type"] == "select" else [{"value": v}])
            for slug, v in values.items()}}}

    def _apply(self, lid: str, eid: str, entry_values: dict) -> None:
        for slug, value in entry_values.items():
            if slug not in self.attrs[lid]:
                raise RuntimeError(f"PATCH entries -> 400: unknown attribute {slug}")
            if value == []:
                self.entries[lid][eid]["values"].pop(slug, None)
            else:
                self.entries[lid][eid]["values"][slug] = value

    def entry(self, list_id: str, person_id: str) -> dict | None:
        found = [e["values"] for e in self.entries[list_id].values() if e["parent"] == person_id]
        return found[0] if found else None

    def count(self, list_id: str, person_id: str) -> int:
        return sum(1 for e in self.entries[list_id].values() if e["parent"] == person_id)

    def writes(self) -> list:
        return [c for c in self.calls if c[0] in ("POST", "PATCH", "PUT", "DELETE")]


def _check(label: str, condition: bool, failures: list[str]) -> None:
    print(f"  {'PASS' if condition else 'FAIL'}  {label}")
    if not condition:
        failures.append(label)


def selftest() -> list[str]:
    failures: list[str] = []
    now = datetime(2026, 10, 9, 15, 0, tzinfo=timezone.utc)
    logs: list[dict] = []

    def log(**fields) -> None:
        logs.append(fields)

    print("schema: create-only, idempotent")
    fa = _FakeAttio()
    dry = ensure_schema(fa, apply=False)
    _check("dry run: 22 attributes and every option reported, nothing written",
           len(dry["created"]) == 22 and len(dry["options_created"]) == 2 * (8 + 4 + 6) and not fa.writes(),
           failures)
    first = ensure_schema(fa, apply=True)
    second = ensure_schema(fa, apply=True)
    _check("apply: 11 attributes per list with their types, options on the 3 selects",
           len(first["created"]) == 22
           and all(fa.attrs[lid][a["api_slug"]]["type"] == a["type"] for lid in LISTS.values() for a in ATTRIBUTES)
           and [o["title"] for o in fa.options[(REPLIED_LIST, "chase_status")]] == list(CHASE_STATUSES)
           and fa.attrs[REPLIED_LIST]["touch"]["title"] == "Touch (0-4)", failures)
    _check("second apply creates nothing (idempotent), no DELETE ever",
           not second["created"] and not second["options_created"] and len(second["present"]) == 22
           and not any(c[0] in ("DELETE", "PUT") for c in fa.calls), failures)
    fa.attrs[INTERESTED_LIST]["lane"]["is_archived"] = True
    fa.attrs[INTERESTED_LIST]["campaign"]["type"] = "select"
    third = ensure_schema(fa, apply=True)
    _check("an archived attribute / another type is reported, never recreated or changed",
           len(third["problems"]) == 2 and not third["created"], failures)
    fa.attrs[INTERESTED_LIST]["lane"]["is_archived"] = False
    fa.attrs[INTERESTED_LIST]["campaign"]["type"] = "text"

    def fresh(**people) -> _FakeAttio:
        fake = _FakeAttio(people or {"dana@x.com": "p-dana"})
        ensure_schema(fake, apply=True)
        fake.calls.clear()
        return fake

    base = {"channel": "C0C3ZNSAL91", "thread_ts": "1791468196.496499", "lead_email": "dana@x.com",
            "campaign_name": "podcast/Leasing/L4/C-suite/11-250/guest-invite", "campaign_id": "4091646",
            "last_reply_at": "2026-10-09T13:00:00.000Z"}

    print("sync_lead: a yes answered by an auto-send")
    fa = fresh()
    state = {**base, "auto_sends": 1, "last_sent_at": "2026-10-09T13:03:30.000Z"}
    r = sync_lead(state, email="Dana@x.com", attio=fa, now=now, log=log,
                  extra={"intent": "yes", "touch": 0, "last_message_preview": "Sure, sounds interesting."})
    rep, intr = fa.entry(REPLIED_LIST, "p-dana") or {}, fa.entry(INTERESTED_LIST, "p-dana") or {}
    _check("replied_leads + interested_leads entries created for the person found by email",
           r.get("ok") and r.get("lists") == {"replied_leads": "created", "interested_leads": "created"}
           and rep == intr, failures)
    _check("values: intent, lane, campaign, touch 0, preview, Slack permalink, both timestamps",
           rep.get("intent") == "yes" and rep.get("lane") == "podcast"
           and rep.get("campaign") == base["campaign_name"] and rep.get("touch") == 0
           and rep.get("last_message_preview") == "Sure, sounds interesting."
           and rep.get("slack_thread") == "https://naironai.slack.com/archives/C0C3ZNSAL91/p1791468196496499"
           and rep.get("last_message_at") == "2026-10-09T13:00:00.000Z"
           and rep.get("last_touch_at") == "2026-10-09T13:03:30.000Z", failures)
    _check("chase (chase.plan): Scheduled, follow-up 1 two days after our answer (Fri Oct 9 -> Sun Oct 11): "
           "not the same Friday, the Monday after",
           rep.get("chase_status") == SCHEDULED and rep.get("next_step") == "Follow-up 1 if no reply"
           and rep.get("next_step_due") == "2026-10-12", failures)
    r2 = sync_lead(state, email="dana@x.com", attio=fa, now=now, log=log)
    _check("a second sync updates the same entries (PATCH), never a second entry",
           r2.get("lists") == {"replied_leads": "updated", "interested_leads": "updated"}
           and fa.count(REPLIED_LIST, "p-dana") == 1 and fa.count(INTERESTED_LIST, "p-dana") == 1
           and (fa.entry(REPLIED_LIST, "p-dana") or {}).get("intent") == "yes", failures)
    answer = state["last_sent_at"]

    def touched(n: int) -> dict:
        sent = [{"touch": i, "draft_id": f"d{i}", "drafted_at": f"2026-10-{12 + i:02d}T13:00:00Z",
                 "sent_at": f"2026-10-{12 + i:02d}T15:00:00Z", "answer_at": answer} for i in range(1, n + 1)]
        return {**state, "chase_touches": sent, "last_sent_at": sent[-1]["sent_at"], "chase_answer_at": answer}

    two = sync_lead(touched(2), email="dana@x.com", attio=fa, now=now, log=log)
    _check("touch 2 sent (the chase's record): touch 2, follow-up 3 due 10 days after OUR ANSWER "
           "(Mon Oct 19), not 10 days after touch 2",
           two.get("values", {}).get("next_step") == "Follow-up 3 if no reply"
           and (fa.entry(REPLIED_LIST, "p-dana") or {}).get("touch") == 2
           and (fa.entry(REPLIED_LIST, "p-dana") or {}).get("next_step_due") == "2026-10-19", failures)
    _check("the chase's own words are mapped at the boundary: Chasing -> Scheduled, Waiting for their date -> "
           "Scheduled, Waiting on our answer -> Waiting on Luka, a draft pending -> Waiting on Luka, Stopped "
           "(opted out) -> Stopped - unsubscribed, Stopped (a second no) -> Closed - said no; unknown: dropped",
           attio_status("Chasing", {}) == SCHEDULED and attio_status("Waiting for their date", {}) == SCHEDULED
           and attio_status("Waiting on our answer", {}) == WAITING
           and attio_status("Chasing", {"open_drafts": ["d1"]}) == WAITING
           and attio_status("Stopped", {"opted_out": {"at": "x"}}) == STOPPED
           and attio_status("Stopped", {"chase_reason": "unsubscribed in Smartlead"}) == STOPPED
           and attio_status("Stopped", {"objection": {"closed_at": "x"}}) == CLOSED_NO
           and attio_status("Booked", {}) == BOOKED and attio_status("Closed - no answer after 4", {}) == CLOSED_QUIET
           and attio_status("Something new", {}) is None, failures)
    _check("chase.MAGNET (a lead magnet is owed) maps to Waiting on Luka too: the Chase status field has no "
           "magnet option of its own (Luka, 2026-10-25)",
           attio_status(chase_mod.MAGNET, {}) == WAITING, failures)
    sync_lead(touched(2), email="dana@x.com", attio=fa, now=now, log=log,
              extra={"touch": 2, "chase_status": "Chasing", "last_touch_at": "2026-10-14T15:00:00Z"})
    _check("...the chase's sync (extra chase_status 'Chasing') writes the option 'Scheduled', never a new option",
           (fa.entry(REPLIED_LIST, "p-dana") or {}).get("chase_status") == SCHEDULED
           and [o["title"] for o in fa.options[(REPLIED_LIST, "chase_status")]] == list(CHASE_STATUSES), failures)
    sync_lead(touched(4), email="dana@x.com", attio=fa, now=now, log=log)
    _check("touch 4 sent and no answer: Closed - no answer after 4, next step cleared",
           (fa.entry(REPLIED_LIST, "p-dana") or {}).get("chase_status") == CLOSED_QUIET
           and "next_step" not in (fa.entry(REPLIED_LIST, "p-dana") or {})
           and "next_step_due" not in (fa.entry(REPLIED_LIST, "p-dana") or {}), failures)

    print("sync_lead: the chase view")
    views = {
        "draft": chase({**base, "open_drafts": ["d1"], "last_draft_at": "2026-10-09T13:01:00Z"}, now=now),
        "promise": chase({**base, "follow_up": {"date": "2026-11-02", "promised_at": "2026-10-09T14:29:42Z"},
                          "last_sent_at": "2026-10-09T14:29:42Z"}, now=now),
        "promise_answered": chase({**base, "last_reply_at": "2026-10-20T10:00:00Z",
                                   "follow_up": {"date": "2026-11-02", "promised_at": "2026-10-09T14:29:42Z"}},
                                  now=now),
        "booked": chase({**base, "bookings": [{"start": "2026-10-12T13:00:00.000Z", "label": "Mon Oct 12, 9am ET"}]},
                        now=now),
        "soft_no_sent": chase({**base, "kind": "objection", "objection": {"type": "soft_no", "sent_at": "x"}},
                              now=now),
        "re_engaged": chase({**base, "kind": "objection",
                             "objection": {"type": "soft_no", "sent_at": "x", "re_engaged_at": "y"}}, now=now),
        "hard_no": chase({"lead_email": "x"}, now=now, intent="hard no"),
        "unsub": chase({"lead_email": "x"}, now=now, intent="unsubscribed"),
        "nothing_sent": chase(base, now=now),
    }
    _check("open draft -> Waiting on Luka, send the draft, due the draft's day",
           views["draft"] == {"chase_status": WAITING, "next_step": "Send the draft in Slack",
                              "next_step_due": "2026-10-09"}, failures)
    _check("promised date -> Scheduled, Follow-up on their date, due that date (Bill 2026-11-02)",
           views["promise"] == {"chase_status": SCHEDULED, "next_step": "Follow-up on their date",
                                "next_step_due": "2026-11-02"}, failures)
    _check("they wrote again after the promise: the promise no longer drives the view",
           views["promise_answered"]["next_step"] == "Reply to them", failures)
    _check("Cal.com booking -> Booked, due the call's day",
           views["booked"] == {"chase_status": BOOKED, "next_step": "Call Mon Oct 12, 9am ET",
                               "next_step_due": "2026-10-12"}, failures)
    _check("soft no answered -> Closed - said no (no chase); re-engaged -> not closed",
           views["soft_no_sent"]["chase_status"] == CLOSED_NO
           and views["re_engaged"]["chase_status"] != CLOSED_NO, failures)
    _check("hard no -> Closed - said no; unsubscribed -> Stopped - unsubscribed; both clear the next step",
           views["hard_no"] == {"chase_status": CLOSED_NO, "next_step": "", "next_step_due": ""}
           and views["unsub"]["chase_status"] == STOPPED, failures)
    _check("replied, nothing sent, no draft -> Waiting on Luka, reply to them",
           views["nothing_sent"] == {"chase_status": WAITING, "next_step": "Reply to them",
                                     "next_step_due": "2026-10-09"}, failures)

    print("sync_lead: lists, stickiness, failures")
    fa = fresh(**{"john@x.com": "p-john", "al@x.com": "p-al", "bill@x.com": "p-bill"})
    sync_lead({**base, "lead_email": "john@x.com", "kind": "objection",
               "objection": {"type": "soft_no", "sent_at": "2026-10-09T09:52:43Z"}},
              email="john@x.com", attio=fa, now=now, log=log, extra={"intent": "soft_no", "touch": 0})
    john = fa.entry(REPLIED_LIST, "p-john") or {}
    _check("a soft no: replied_leads only (intent soft no, Closed - said no), no interested entry",
           john.get("intent") == "soft no" and john.get("chase_status") == CLOSED_NO
           and fa.entry(INTERESTED_LIST, "p-john") is None, failures)
    sync_lead({**base, "lead_email": "bill@x.com"}, email="bill@x.com", attio=fa, now=now, log=log,
              extra={"intent": "question"})
    sync_lead({**base, "lead_email": "bill@x.com"}, email="bill@x.com", attio=fa, now=now, log=log,
              extra={"intent": "objection: too small"})
    _check("an interested entry is kept and updated when a later reply is not positive",
           (fa.entry(INTERESTED_LIST, "p-bill") or {}).get("intent") == "objection"
           and fa.count(INTERESTED_LIST, "p-bill") == 1, failures)
    sync_lead({"lead_email": "al@x.com", "campaign_name": "sales/Leasing/L4/C-suite/11-250/slow-listing"},
              email="al@x.com", attio=fa, now=now, log=log,
              extra={"intent": "unsubscribed", "chase_status": STOPPED, "next_step": "", "next_step_due": ""})
    sync_lead({"lead_email": "al@x.com", "last_sent_at": "2026-10-09T14:00:00Z"}, email="al@x.com",
              attio=fa, now=now, log=log, extra={"intent": "hard no", "touch": 0})
    _check("Stopped - unsubscribed is sticky against a derived sync (status and intent kept)",
           (fa.entry(REPLIED_LIST, "p-al") or {}).get("chase_status") == STOPPED
           and (fa.entry(REPLIED_LIST, "p-al") or {}).get("intent") == "unsubscribed"
           and "next_step" not in (fa.entry(REPLIED_LIST, "p-al") or {}), failures)
    sync_lead({"lead_email": "al@x.com"}, email="al@x.com", attio=fa, now=now, log=log,
              extra={"chase_status": WAITING})
    _check("...but an explicit chase_status in extra still wins",
           (fa.entry(REPLIED_LIST, "p-al") or {}).get("chase_status") == WAITING, failures)
    calls = len(fa.calls)
    r_unknown = sync_lead(base, email="nobody@x.com", attio=fa, now=now, log=log, extra={"intent": "yes"})
    _check("a person not in Attio: no entry, ok false, logged lead_lists_skipped",
           r_unknown == {"ok": False, "reason": "not_in_attio"} and len(fa.writes()) == len(
               [c for c in fa.calls[:calls] if c[0] in ("POST", "PATCH")])
           and logs[-1].get("kind") == "lead_lists_skipped", failures)
    fa.fail = "attio down"
    try:
        r_fail = sync_lead(base, email="dana@x.com", attio=fa, now=now, log=log,
                           extra={"last_message_preview": "secret words"})
        raised = False
    except Exception:
        r_fail, raised = {}, True
    _check("Attio down: never raises, ok false, logged lead_lists_failed without any reply text",
           not raised and r_fail.get("ok") is False and logs[-1].get("kind") == "lead_lists_failed"
           and "secret words" not in json.dumps(logs), failures)
    dry_attio = fresh()
    dry_attio.dry_run = True
    r_dry = sync_lead(base, email="dana@x.com", attio=dry_attio, now=now, log=log, extra={"intent": "yes"})
    _check("an Attio(dry_run=True) never writes (plan only)",
           r_dry.get("dry_run") and not dry_attio.writes(), failures)
    _check("encode: '' clears ([]), an unknown select value is dropped, preview capped",
           encode({"next_step": "", "intent": "maybe", "touch": "3",
                   "last_message_preview": "x" * 400}) == {"next_step": [], "touch": 3,
                                                          "last_message_preview": "x" * PREVIEW_CHARS},
           failures)
    _check("intent_for: objection kinds, model intents, a second no, Jev for a failed positive turn",
           intent_for({"action": "hard_no", "objection": "hard_no"}, {}) == "hard no"
           and intent_for({"action": "objection_opened", "objection": "soft_no"}, {}) == "soft no"
           and intent_for({"action": "thread_opened", "intent": "later"}, {}) == "later"
           and intent_for({"action": "objection_closed"}, {}) == "hard no"
           and intent_for({"action": "thread_opened", "decision": "failed"},
                          {"is_positive": True, "reply_class": {"type": "question"}}) == "question"
           and intent_for({"action": "quiet"}, {"is_positive": False}) is None, failures)

    print("backfill")
    sheet = [["Date (ET)", "Lead", "Company", "Email", "Campaign", "Lane", "Their reply", "Type"],
             ["2026-10-06 17:34", "Sharee C", "PMC", "sharee@x.com", "sales/a", "sales", "I left", "left company"],
             ["2026-10-06 19:07", "Clint Thomas", "Portico", "clint@x.com", "mentorship/b", "mentorship",
              "try back next week", "later"],
             ["2026-10-07 17:58", "Greg Paielli", "", "greg@x.com", "podcast/c", "podcast", "Sure", "yes"],
             ["2026-10-08 10:32", "John Mcgeown", "", "john@x.com", "sales/d", "sales", "No thanks",
              "not interested"],
             ["2026-10-09 09:06", "Alison Sowers", "", "al@x.com", "sales/d", "sales", "Stop", "hard no"],
             ["2026-10-05 09:06", "Old One", "", "old@x.com", "sales/d", "sales", "Yes!", "yes"]]
    threads = {
        "clint@x.com": {"lead_email": "clint@x.com", "kind": "followup", "thread_ts": None,
                        "campaign_name": "mentorship/b", "opened_at": "2026-10-08T15:47:16Z",
                        "follow_up": {"date": "2026-10-13", "promised_at": "2026-10-08T15:47:16Z"}},
        "greg@x.com": {"lead_email": "greg@x.com", "channel": "C1", "thread_ts": "1.2", "campaign_name": "podcast/c",
                       "opened_at": "2026-10-08T14:03:16Z", "last_sent_at": "2026-10-08T15:02:59.935Z",
                       "open_drafts": []},
        "john@x.com": {"lead_email": "john@x.com", "kind": "objection", "campaign_name": "sales/d",
                       "opened_at": "2026-10-08T15:47:25Z", "last_reply_at": "2026-10-08T15:47:25Z",
                       "objection": {"type": "soft_no", "sent_at": "2026-10-09T09:52:43Z"}}}
    smart = [{"email": "greg@x.com", "name": "Greg", "campaign_id": "1", "campaign": "podcast/c",
              "category": "Interested", "replies": [{"time": "2026-10-07T21:58:00Z",
                                                     "text": "<p>Sure, sounds interesting.</p><p>Greg Paielli</p>"}]},
             {"email": "ooo@x.com", "name": "Jake", "campaign_id": "2", "campaign": "sales/e", "category": None,
              "replies": [{"time": "2026-10-09T15:39:18Z", "text": "I will be out of the office until Friday"}]},
             {"email": "empty@x.com", "name": "N", "campaign_id": "2", "campaign": "sales/e", "category": None,
              "replies": [{"time": "2026-10-08T13:43:06Z", "text": "<p> </p>"}]},
             {"email": "al@x.com", "name": "Alison", "campaign_id": "3", "campaign": "sales/d",
              "category": "Not Interested", "unsubscribed": True,
              "replies": [{"time": "2026-10-09T13:06:00Z", "text": "Stop"}]}]
    jev_asked: list[str] = []

    def classify(text: str) -> dict:
        jev_asked.append(text)
        return {"type": "out_of_office", "confidence": 0.97}

    rows, left = plan_backfill(since=date(2026, 10, 6), sheet_rows=sheet, threads=threads, smartlead=smart,
                               now=now, classify=classify, bookings=lambda e: [],
                               do_not_contact=lambda e: e == "al@x.com")
    by = {r["email"]: r for r in rows}
    _check("humans: Clint, Greg, John, Alison; auto-replies, empty and before --since left out",
           sorted(by) == ["al@x.com", "clint@x.com", "greg@x.com", "john@x.com"]
           and {o["email"] for o in left} == {"sharee@x.com", "ooo@x.com", "empty@x.com"}
           and "old@x.com" not in json.dumps(left), failures)
    _check("Jev asked only for the Smartlead-only non-empty reply", jev_asked == [
        "I will be out of the office until Friday"], failures)
    _check("Clint: later, Scheduled, Follow-up on their date 2026-10-13",
           by["clint@x.com"]["view"]["intent"] == "later"
           and by["clint@x.com"]["view"]["chase_status"] == SCHEDULED
           and by["clint@x.com"]["view"]["next_step"] == "Follow-up on their date"
           and by["clint@x.com"]["view"]["next_step_due"] == "2026-10-13", failures)
    _check("Greg: yes, preview his words (signature cut) from Smartlead, follow-up 1 due Sat Oct 10 (2 days "
           "after our Oct 8 answer), so Mon Oct 12 (never the Friday before)",
           by["greg@x.com"]["view"]["intent"] == "yes"
           and by["greg@x.com"]["view"]["last_message_preview"] == "Sure, sounds interesting."
           and by["greg@x.com"]["view"]["last_message_at"] == "2026-10-07T21:58:00.000Z"
           and by["greg@x.com"]["view"]["next_step_due"] == "2026-10-12", failures)
    _check("John: soft no from the objection thread, Closed - said no",
           by["john@x.com"]["view"]["intent"] == "soft no"
           and by["john@x.com"]["view"]["chase_status"] == CLOSED_NO, failures)
    _check("Alison: unsubscribed (do_not_contact), Stopped - unsubscribed",
           by["al@x.com"]["view"]["intent"] == "unsubscribed"
           and by["al@x.com"]["view"]["chase_status"] == STOPPED, failures)
    _check("touch 0 for every backfilled lead", all(r["extra"]["touch"] == 0 for r in rows), failures)
    rows_b, _ = plan_backfill(since=date(2026, 10, 6), sheet_rows=sheet, threads=threads, smartlead=smart,
                              now=now, classify=classify,
                              bookings=lambda e: [{"start": "2026-10-12T13:00:00Z", "label": "Mon"}]
                              if e == "greg@x.com" else [])
    _check("a Cal.com booking for the attendee -> Booked",
           next(r for r in rows_b if r["email"] == "greg@x.com")["view"]["chase_status"] == BOOKED, failures)
    _, left_nojev = plan_backfill(since=date(2026, 10, 6), sheet_rows=[], threads={}, smartlead=smart[1:2],
                                  now=now, classify=lambda t: None)
    _check("no Jev answer: left out for a human to check, never written",
           left_nojev and "unclassified" in left_nojev[0]["why"], failures)
    fb = fresh(**{"clint@x.com": "p-c", "greg@x.com": "p-g", "john@x.com": "p-j", "al@x.com": "p-a"})
    for row in rows:
        sync_lead(row["state"], email=row["email"], attio=fb, now=now, log=log, extra=row["extra"])
    created = len([c for c in fb.writes() if c[0] == "POST"])
    for row in rows:
        sync_lead(row["state"], email=row["email"], attio=fb, now=now, log=log, extra=row["extra"])
    _check("apply: 4 replied entries + 2 interested (Clint, Greg); a second apply only updates",
           created == 6 and len([c for c in fb.writes() if c[0] == "POST"]) == 6
           and fb.entry(INTERESTED_LIST, "p-g") and fb.entry(INTERESTED_LIST, "p-c")
           and fb.entry(INTERESTED_LIST, "p-j") is None and fb.entry(INTERESTED_LIST, "p-a") is None,
           failures)

    fi = fresh()
    ignored_state = {"lead_email": "dana@x.com", "last_reply_at": "2026-10-09T19:12:29Z", "open_drafts": [],
                     "ignored": {"at": "2026-10-09T19:12:29Z", "reason": "generic inbox referral"}}
    ri = sync_lead(ignored_state, email="dana@x.com", attio=fi, now=now, log=log)
    _check("an ignored generic-inbox referral gets no list entry (Daisey 2026-10-12)",
           ri.get("skipped") == "ignored" and not fi.writes(), failures)

    print(f"\n{len(failures)} failing check(s)" if failures else "\nall lead_lists checks passed")
    return failures


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--selftest", action="store_true", help="fakes only, no network")
    sub = parser.add_subparsers(dest="cmd")
    s = sub.add_parser("schema", help="create the list entry attributes on both lists (dry unless --apply)")
    s.add_argument("--apply", action="store_true")
    b = sub.add_parser("backfill", help="every human reply since --since into the lists (dry unless --apply)")
    b.add_argument("--since", default="2026-10-06")
    b.add_argument("--apply", action="store_true")
    args = parser.parse_args(argv)
    if args.selftest:
        return 0 if not selftest() else 1
    if args.cmd == "schema":
        return cmd_schema(args)
    if args.cmd == "backfill":
        return cmd_backfill(args)
    parser.print_help()
    return 1


if __name__ == "__main__":
    sys.exit(main())
