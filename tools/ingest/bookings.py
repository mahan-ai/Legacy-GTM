"""
Booked conversations (Luka, 2026-10-19: "i'd expect the cal.com event booked
to have logged ... very dangerous to send follow ups when meetings are booked.
i also need a list in attio similar to interested leads with conversations
booked").

Cal.com tells us the moment a call is booked, moved or cancelled (a webhook:
`tools/web-uploader/api/cal-webhook.ts` -> the reply agent, kind "booking").
This module is the pure part:

- `parse_webhook(body)`: Cal.com's payload -> one booking dict.
- `match_lead(booking, threads)`: which lead thread it belongs to: an
  attendee's address, else the `lead` in the booking's metadata, else the
  attendee's full name when exactly one thread carries it (Joel Worcester
  booked as joel@worcester-investments.com; we had emailed joel@wc-kc.com).
- The Attio list `booked_conversations` ("Booked conversations"): one entry
  per person, the latest booking, created and updated by `sync_booking`.

    python3 -m tools.ingest.bookings schema [--apply]
    python3 -m tools.ingest.bookings --selftest
"""
from __future__ import annotations

import argparse
import re
import sys
import unicodedata
from datetime import datetime, timezone

LIST_SLUG = "booked_conversations"
LIST_NAME = "Booked conversations"
STATUSES = ("Booked", "Rescheduled", "Cancelled")
ATTRIBUTES: list[dict] = [
    {"api_slug": "meeting_at", "title": "Meeting at", "type": "timestamp", "options": [],
     "description": "When the call is (Cal.com start time)."},
    {"api_slug": "booking_status", "title": "Booking status", "type": "select", "options": list(STATUSES),
     "description": "Booked, Rescheduled or Cancelled (Cal.com)."},
    {"api_slug": "event", "title": "Event", "type": "text", "options": [],
     "description": "The Cal.com event booked (podcast-guest-call, nairon-demo-call, ...)."},
    {"api_slug": "lane", "title": "Lane", "type": "text", "options": [],
     "description": "sales, podcast, mentorship or content."},
    {"api_slug": "campaign", "title": "Campaign", "type": "text", "options": [],
     "description": "The Smartlead campaign of the conversation."},
    {"api_slug": "booked_with", "title": "Booked with", "type": "text", "options": [],
     "description": "The address they booked with (may differ from the one we emailed)."},
    {"api_slug": "booked_at", "title": "Booked at", "type": "timestamp", "options": [],
     "description": "When they booked."},
    {"api_slug": "meeting_link", "title": "Meeting link", "type": "text", "options": [],
     "description": "The video call link."},
    {"api_slug": "slack_thread", "title": "Slack thread", "type": "text", "options": [],
     "description": "The lead's fast-reply thread."},
]
EVENTS = {"BOOKING_CREATED": "Booked", "BOOKING_RESCHEDULED": "Rescheduled", "BOOKING_CANCELLED": "Cancelled",
          "BOOKING_REQUESTED": "Booked"}


def _iso(value) -> str | None:
    if not value:
        return None
    try:
        moment = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except ValueError:
        return None
    if moment.tzinfo is None:
        moment = moment.replace(tzinfo=timezone.utc)
    return moment.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.000Z")


def parse_webhook(body: dict) -> dict | None:
    """Cal.com's webhook body -> {uid, status, start, end, event, title,
    attendees [{name, email}], metadata, meeting_url, booked_at, trigger}, or
    None for a trigger we don't log (pings, meetings started, ...)."""
    body = body or {}
    trigger = str(body.get("triggerEvent") or "")
    status = EVENTS.get(trigger)
    payload = body.get("payload") if isinstance(body.get("payload"), dict) else {}
    if not status or not payload:
        return None
    attendees = [{"name": str(a.get("name") or "").strip(), "email": str(a.get("email") or "").strip().lower()}
                 for a in payload.get("attendees") or [] if isinstance(a, dict)]
    video = payload.get("videoCallData") if isinstance(payload.get("videoCallData"), dict) else {}
    meta = payload.get("metadata") if isinstance(payload.get("metadata"), dict) else {}
    return {"uid": str(payload.get("uid") or payload.get("bookingId") or ""),
            "rescheduled_from": str(payload.get("rescheduleUid") or payload.get("fromReschedule") or "") or None,
            "status": status, "trigger": trigger,
            "start": _iso(payload.get("startTime")), "end": _iso(payload.get("endTime")),
            "event": str(payload.get("type") or payload.get("eventTypeSlug") or ""),
            "title": str(payload.get("title") or ""), "attendees": attendees,
            "metadata": {str(k): str(v) for k, v in meta.items()},
            "meeting_url": str(video.get("url") or meta.get("videoCallUrl") or payload.get("location") or "") or None,
            "booked_at": _iso(body.get("createdAt")) or _iso(payload.get("createdAt"))}


def norm_name(value) -> str:
    """'Joel  Worcester' and 'joel worcester' match; accents and dots dropped."""
    text = unicodedata.normalize("NFKD", str(value or "")).encode("ascii", "ignore").decode()
    return " ".join(re.sub(r"[^a-z ]", " ", text.lower()).split())


def match_lead(booking: dict, threads: dict[str, dict]) -> tuple[str | None, str]:
    """(lead email of the matching thread, how it matched) or (None, why
    not). `threads` = {lead email: thread state}. Email first, then the
    link's metadata, then a full name exactly one thread carries."""
    by_email = {str(k).lower(): v for k, v in (threads or {}).items()}
    for a in booking.get("attendees") or []:
        if a.get("email") and a["email"] in by_email:
            return a["email"], "email"
    lead = str((booking.get("metadata") or {}).get("lead") or "").strip().lower()
    if lead and lead in by_email:
        return lead, "link"
    for a in booking.get("attendees") or []:
        name = norm_name(a.get("name"))
        if len(name.split()) < 2:
            continue
        hits = [email for email, st in by_email.items() if norm_name(st.get("lead_name")) == name]
        if len(hits) == 1:
            return hits[0], "name"
        if len(hits) > 1:
            return None, f"name matches {len(hits)} threads"
    return None, "no thread with that address or name"


def list_id(attio, *, slug: str = LIST_SLUG) -> str | None:
    for item in attio._request("GET", "/lists").get("data") or []:
        if item.get("api_slug") == slug:
            return (item.get("id") or {}).get("list_id")
    return None


def ensure_list(attio, *, apply: bool, slug: str = LIST_SLUG, name: str = LIST_NAME,
                attributes: list[dict] | None = None) -> dict:
    """Create-only: the list, then every attribute and option (never renames
    or archives). `slug`/`name`/`attributes` default to today's Booked
    conversations list, so every existing call keeps its exact shape;
    `magnet_list.py` passes its own (RA-3)."""
    attributes = ATTRIBUTES if attributes is None else attributes
    report = {"list": "present", "created": [], "options_created": []}
    lid = list_id(attio, slug=slug)
    if lid is None:
        report["list"] = "created" if apply else "would create"
        if not apply:
            report["created"] = [a["api_slug"] for a in attributes]
            return report
        lid = attio._request("POST", "/lists", {"data": {
            "name": name, "api_slug": slug, "parent_object": "people",
            "workspace_access": "full-access", "workspace_member_access": []}})["data"]["id"]["list_id"]
    have = {a["api_slug"]: a for a in attio._request("GET", f"/lists/{lid}/attributes")["data"]}
    for spec in attributes:
        if spec["api_slug"] not in have:
            if apply:
                attio._request("POST", f"/lists/{lid}/attributes", {"data": {
                    "title": spec["title"], "description": spec["description"], "api_slug": spec["api_slug"],
                    "type": spec["type"], "is_multiselect": False, "is_required": False, "is_unique": False,
                    "default_value": None, "config": {}}})
            report["created"].append(spec["api_slug"])
        existing = set()
        if spec["options"] and spec["api_slug"] in have:
            existing = {o.get("title") for o in attio._request(
                "GET", f"/lists/{lid}/attributes/{spec['api_slug']}/options")["data"]}
        for title in spec["options"]:
            if title not in existing:
                if apply:
                    attio._request("POST", f"/lists/{lid}/attributes/{spec['api_slug']}/options",
                                   {"data": {"title": title}})
                report["options_created"].append(f"{spec['api_slug']}: {title}")
    report["list_id"] = lid
    return report


def entry_values(booking: dict, state: dict, *, lane: str | None, slack_thread: str | None) -> dict:
    values = {"meeting_at": booking.get("start"), "booking_status": booking.get("status"),
              "event": booking.get("event") or booking.get("title"), "lane": lane,
              "campaign": state.get("campaign_name"),
              "booked_with": ", ".join(a["email"] for a in booking.get("attendees") or [] if a.get("email")),
              "booked_at": booking.get("booked_at"), "meeting_link": booking.get("meeting_url"),
              "slack_thread": slack_thread}
    return {k: v for k, v in values.items() if v}


def sync_booking(attio, *, person_id: str, values: dict, slug: str = LIST_SLUG,
                 select_keys: tuple = ("booking_status",)) -> str:
    """Upsert this person's entry on the list; returns 'created' / 'updated'.
    `slug`/`select_keys` default to today's Booked conversations list and its
    one select field; `magnet_list.sync` passes its own (RA-3)."""
    lid = list_id(attio, slug=slug)
    if lid is None:
        raise RuntimeError(f"Attio list {slug} missing (run: python3 -m tools.ingest.bookings "
                           "schema --apply, or the matching magnet_list schema)")
    body = {k: ([{"option": v}] if k in select_keys else [{"value": v}]) for k, v in values.items()}
    found = [e for e in attio._request("POST", f"/lists/{lid}/entries/query", {"limit": 500}).get("data") or []
             if e.get("parent_record_id") == person_id]
    if found:
        attio._request("PATCH", f"/lists/{lid}/entries/{found[0]['id']['entry_id']}",
                       {"data": {"entry_values": body}})
        return "updated"
    attio._request("POST", f"/lists/{lid}/entries", {"data": {
        "parent_record_id": person_id, "parent_object": "people", "entry_values": body}})
    return "created"


def find_person(attio, emails) -> tuple[str | None, str | None]:
    """(person record id, company record id) for the first address Attio
    knows, else (None, None)."""
    for email in [e for e in emails if e]:
        rows = attio._request("POST", "/objects/people/records/query",
                              {"filter": {"email_addresses": email}, "limit": 1}).get("data") or []
        if rows:
            values = rows[0].get("values") or {}
            company = (values.get("company") or [{}])[0].get("target_record_id")
            return rows[0]["id"]["record_id"], company
    return None, None


def add_emails(attio, person_id: str, emails) -> list[str]:
    """Add the addresses they booked with to their record (Attio then links
    their calendar meetings to them). Returns the ones added."""
    rec = attio._request("GET", f"/objects/people/records/{person_id}")["data"]
    have = {str(e.get("email_address") or "").lower() for e in (rec.get("values") or {}).get("email_addresses") or []}
    new = [e for e in dict.fromkeys(str(x or "").lower() for x in emails) if e and e not in have]
    if new:
        attio._request("PATCH", f"/objects/people/records/{person_id}", {"data": {"values": {
            "email_addresses": [{"email_address": e} for e in new]}}})
    return new


def link_meeting(attio, booking: dict, person_id: str, company_id: str | None) -> str | None:
    """The Attio meeting (synced from Luka's calendar) for this booking,
    linked to the person and their company; its id, or None when the
    calendar sync has not brought it in yet."""
    import urllib.parse
    start = booking.get("start")
    for a in booking.get("attendees") or []:
        if not a.get("email"):
            continue
        query = urllib.parse.urlencode({"participants": a["email"], "limit": 50})
        for m in attio._request("GET", f"/meetings?{query}").get("data") or []:
            if _iso((m.get("start") or {}).get("datetime")) != start:
                continue
            linked = [{"object": r.get("object_slug"), "record_id": r.get("record_id")}
                      for r in m.get("linked_records") or []]
            wanted = [{"object": "people", "record_id": person_id}] + (
                [{"object": "companies", "record_id": company_id}] if company_id else [])
            missing = [w for w in wanted if w["record_id"] not in {x["record_id"] for x in linked}]
            if missing:
                attio._request("PATCH", f"/meetings/{m['id']['meeting_id']}",
                               {"data": {"linked_records": linked + missing}})
            return m["id"]["meeting_id"]
    return None


# ────────────────────────────────────────────────────────────── selftest

def _check(label: str, cond: bool, failures: list[str]) -> None:
    print(("  PASS  " if cond else "  FAIL  ") + label)
    if not cond:
        failures.append(label)


def selftest() -> list[str]:
    failures: list[str] = []
    hook = {"triggerEvent": "BOOKING_CREATED", "createdAt": "2026-10-16T11:23:00Z", "payload": {
        "uid": "u1", "type": "podcast-guest-call", "title": "Podcast intro", "startTime": "2026-10-20T16:20:00Z",
        "endTime": "2026-10-20T16:45:00Z", "attendees": [{"name": "Joel  Worcester",
                                                          "email": "Joel@Worcester-Investments.com"}],
        "videoCallData": {"url": "https://meet.google.com/x"}, "metadata": {}}}
    b = parse_webhook(hook)
    _check("parse: status Booked, attendee lower-cased, start in UTC, meeting link",
           b and b["status"] == "Booked" and b["attendees"][0]["email"] == "joel@worcester-investments.com"
           and b["start"] == "2026-10-20T16:20:00.000Z" and b["meeting_url"] == "https://meet.google.com/x",
           failures)
    _check("parse: cancelled / rescheduled map; a ping is ignored",
           parse_webhook({**hook, "triggerEvent": "BOOKING_CANCELLED"})["status"] == "Cancelled"
           and parse_webhook({**hook, "triggerEvent": "BOOKING_RESCHEDULED"})["status"] == "Rescheduled"
           and parse_webhook({"triggerEvent": "PING", "payload": {}}) is None, failures)
    threads = {"joel@wc-kc.com": {"lead_name": "Joel Worcester"}, "greg@x.com": {"lead_name": "Greg Paielli"},
               "a@x.com": {"lead_name": "Sam Lee"}, "b@y.com": {"lead_name": "Sam Lee"}}
    _check("match: Joel booked under another address -> his thread, by name (2026-10-19)",
           match_lead(b, threads) == ("joel@wc-kc.com", "name"), failures)
    _check("match: the address first; the link's lead metadata second",
           match_lead({"attendees": [{"name": "X", "email": "greg@x.com"}]}, threads) == ("greg@x.com", "email")
           and match_lead({"attendees": [{"name": "Nobody Here", "email": "n@n.com"}],
                           "metadata": {"lead": "Greg@x.com"}}, threads) == ("greg@x.com", "link"), failures)
    _check("match: a name two threads share, or a first name alone, never guesses",
           match_lead({"attendees": [{"name": "Sam Lee", "email": "s@s.com"}]}, threads)[0] is None
           and match_lead({"attendees": [{"name": "Joel", "email": "j@j.com"}]}, threads)[0] is None, failures)
    vals = entry_values(b, {"campaign_name": "podcast/x"}, lane="podcast", slack_thread="https://s/p1")
    _check("entry values: meeting time, status, event, who booked with, link, thread",
           vals["meeting_at"] == "2026-10-20T16:20:00.000Z" and vals["booking_status"] == "Booked"
           and vals["event"] == "podcast-guest-call" and vals["booked_with"] == "joel@worcester-investments.com"
           and vals["slack_thread"] == "https://s/p1", failures)

    class FakeAttio:
        """Just enough of `attio.Attio._request` for `list_id`/`sync_booking`."""

        def __init__(self, lists: list[dict]) -> None:
            self.lists, self.entries, self.calls = lists, [], []

        def _request(self, method: str, path: str, body: dict | None = None) -> dict:
            self.calls.append((method, path))
            if path == "/lists":
                return {"data": self.lists}
            if path.endswith("/entries/query"):
                return {"data": self.entries}
            if path.endswith("/entries") and method == "POST":
                entry = {"id": {"entry_id": f"e{len(self.entries) + 1}"},
                        "parent_record_id": body["data"]["parent_record_id"]}
                self.entries.append(entry)
                return {"data": entry}
            if "/entries/" in path and method == "PATCH":
                return {"data": {}}
            raise AssertionError(f"unexpected call: {method} {path}")

    booked = FakeAttio([{"api_slug": LIST_SLUG, "id": {"list_id": "lid-booked"}}])
    _check("list_id, no slug given: today's Booked conversations list",
           list_id(booked) == "lid-booked", failures)
    magnet_attio = FakeAttio([{"api_slug": LIST_SLUG, "id": {"list_id": "lid-booked"}},
                             {"api_slug": "magnet_needed", "id": {"list_id": "lid-magnet"}}])
    _check("list_id with an explicit slug finds a different list, never the booked one",
           list_id(magnet_attio, slug="magnet_needed") == "lid-magnet", failures)
    created = sync_booking(magnet_attio, person_id="p1",
                           values={"stage": "Needed", "magnet": "90 · TEST"}, slug="magnet_needed",
                           select_keys=("stage",))
    updated = sync_booking(magnet_attio, person_id="p1", values={"stage": "Draft in Slack"},
                           slug="magnet_needed", select_keys=("stage",))
    _check("sync_booking with slug/select_keys: a select field becomes an option, never a raw value; "
           "the second call updates the same entry",
           created == "created" and updated == "updated" and len(magnet_attio.entries) == 1
           and all(path != "/lists/lid-booked/entries" for _, path in magnet_attio.calls), failures)
    try:
        sync_booking(FakeAttio([]), person_id="p1", values={}, slug="magnet_needed")
        raised = False
    except RuntimeError as e:
        raised = "magnet_needed" in str(e)
    _check("sync_booking with no such list raises, naming the slug it looked for", raised, failures)
    print(f"\n{len(failures)} failing check(s)" if failures else "\nall bookings checks passed")
    return failures


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python3 -m tools.ingest.bookings")
    parser.add_argument("--selftest", action="store_true")
    sub = parser.add_subparsers(dest="cmd")
    s = sub.add_parser("schema", help="create the Booked conversations list (dry unless --apply)")
    s.add_argument("--apply", action="store_true")
    args = parser.parse_args(argv)
    if args.selftest:
        return 1 if selftest() else 0
    if args.cmd == "schema":
        from .attio import Attio
        print(ensure_list(Attio(dry_run=False), apply=args.apply))
        return 0
    parser.print_help()
    return 0


if __name__ == "__main__":
    sys.exit(main())
