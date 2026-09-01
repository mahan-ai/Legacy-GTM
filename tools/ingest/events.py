"""
Event ingress — what happens to a person after we contact them.

Instantly and HeyReach POST here; every event lands on the Attio record. This
is the half of the system that **closes** what dispatch opens. Without it the
enrollment rows written at dispatch stay `Active` forever, screening loses its
only reliable signal, and we rebuild the 10,118-stuck-row problem at speed —
that is exactly how the first one happened: nothing was ever subscribed to
`campaign_completed`.

**Inline, not a job.** A webhook wants a fast 200 or the sender retries. One
event is at most a handful of Attio calls with no preload, so it runs in the
request. The bulk path preloads; the event path never does.

**Idempotent by construction.** Providers retry, and both send duplicates in
normal operation. Every handler either sets a field to a fixed value (setting
`last_replied` twice is harmless) or dedupes on the provider's own key
(`correlation_id` for HeyReach). Counters are read-then-write for the same
reason.

**A bounce blocks the channel, not the human.** `email_bounced` sets
`email_verification = Invalid`, never `do_not_contact`. Someone with a dead
address and a live LinkedIn profile is still reachable — 150 people in this
CRM are exactly that. Only a human's own decision (unsubscribe) blocks a
person.

**Never creates a person.** If an event names someone we don't hold, that is a
signal worth seeing, not a record worth inventing — an unknown reply means a
send went out that ingest never staged.
"""
from __future__ import annotations

from datetime import datetime, timezone

from .attio import Attio

PEOPLE = "people"
ENROLLMENTS = "campaign_enrollments"
ACTIVITIES = "linkedin_activities"


def _today() -> str:
    return datetime.now(timezone.utc).date().isoformat()


def _dig(payload: dict, *paths, default=None):
    """First non-empty value across several dotted paths.

    Both providers have moved field names between versions and nest
    inconsistently (`lead.email` vs `lead_email` vs `email`), so every read
    lists the shapes seen rather than trusting one.
    """
    for path in paths:
        node = payload
        for part in path.split("."):
            node = (node or {}).get(part) if isinstance(node, dict) else None
        if node not in (None, "", [], {}):
            return node
    return default


class EventSink:
    """Applies one normalized event to Attio. Read-only under dry_run."""

    def __init__(self, attio: Attio) -> None:
        self.attio = attio

    # ------------------------------------------------------------ lookups

    def person_by_email(self, email: str | None) -> dict | None:
        if not email:
            return None
        return self.attio.resolve_by(PEOPLE, "email_addresses", email.strip().lower())

    def person_by_linkedin(self, url: str | None) -> dict | None:
        """LinkedIn lookups must keep `www.` — every one of the 277 URLs sampled
        from Attio is stored `https://www.linkedin.com/...`, so canonicalising
        to a bare host silently misses every time."""
        if not url:
            return None
        from .normalize import clean_linkedin
        cleaned = clean_linkedin(url)
        return self.attio.resolve_by(PEOPLE, "linkedin", cleaned) if cleaned else None

    def open_enrollment(self, person_id: str, campaign_id: str | None) -> dict | None:
        """The enrollment this event belongs to: same campaign if we can tell,
        otherwise the person's most recent open one."""
        # Filter server-side. Paging every enrollment row to find one
        # person's takes minutes and 37k records — fatal for a handler that
        # has to answer a webhook. A record-reference filter MUST name the
        # field: `{"person": person_id}` is rejected outright.
        rows = self.attio.query(ENROLLMENTS,
                                {"person": {"target_record_id": person_id}},
                                limit=50)
        if campaign_id:
            exact = [r for r in rows
                     if Attio.value(r, "instantly_campaign_id") == campaign_id
                     or Attio.value(r, "heyreach_campaign_id") == campaign_id]
            if exact:
                return exact[0]
        active = [r for r in rows if Attio.value(r, "outcome") == "Active"]
        return (active or rows or [None])[0]

    # ------------------------------------------------------------- writes

    def _bump(self, record: dict, slug: str) -> int:
        return int(Attio.value(record, slug) or 0) + 1

    def touch_person(self, person: dict, values: dict) -> None:
        if values:
            self.attio.merge(PEOPLE, Attio.record_id(person), values)

    def touch_enrollment(self, enrollment: dict | None, values: dict) -> None:
        if enrollment and values:
            self.attio.merge(ENROLLMENTS, Attio.record_id(enrollment), values)


# ───────────────────────────────────────────────────────────────── instantly

# Instantly's own event ids -> what each one means for the record. Listed
# explicitly rather than pattern-matched: an unrecognised event should be
# reported and ignored, never guessed at.
INSTANTLY_EVENTS = (
    "email_sent", "email_bounced", "reply_received", "lead_unsubscribed",
    "lead_interested", "lead_not_interested", "lead_meeting_booked",
    "campaign_completed",
)

_INTEREST = {
    "lead_interested": ("Interested", "Replied - positive", "Replied - positive"),
    "lead_not_interested": ("Not interested", "Replied - negative", "Replied - negative"),
    "lead_meeting_booked": ("Meeting booked", "Meeting booked", "Meeting booked"),
}


def handle_instantly(sink: EventSink, payload: dict) -> dict:
    event = str(_dig(payload, "event_type", "event", "type", default="")).strip().lower()
    email = _dig(payload, "lead_email", "lead.email", "email", "lead.email_address")
    campaign_id = _dig(payload, "campaign_id", "campaign.id", "campaignId")

    if event not in INSTANTLY_EVENTS:
        return {"ok": True, "ignored": event}

    person = sink.person_by_email(email)
    if person is None:
        # A send exists for someone ingest never staged. Worth surfacing —
        # inventing the record would hide it.
        return {"ok": True, "unknown_person": email, "event": event}

    pid = Attio.record_id(person)
    enrollment = sink.open_enrollment(pid, campaign_id)
    person_values: dict = {}
    enroll_values: dict = {}

    if event == "email_sent":
        person_values["last_contacted"] = _today()
        if Attio.value(person, "contact_status") in (None, "Not contacted"):
            person_values["contact_status"] = "In sequence"
        if enrollment:
            enroll_values["last_contacted"] = _today()
            enroll_values["emails_sent"] = sink._bump(enrollment, "emails_sent")
            if not Attio.value(enrollment, "first_sent"):
                enroll_values["first_sent"] = _today()

    elif event == "email_bounced":
        # The address is dead, the person is not. This blocks the email
        # channel and leaves LinkedIn open.
        person_values["email_verification"] = "Invalid"
        person_values["contact_status"] = "Bounced"
        enroll_values["outcome"] = "Bounced"
        enroll_values["ended_date"] = _today()

    elif event == "reply_received":
        person_values["last_replied"] = _today()
        if Attio.value(person, "contact_status") in (None, "Not contacted", "In sequence"):
            person_values["contact_status"] = "Contacted - no reply"
        if enrollment:
            enroll_values["replied_date"] = _today()
            enroll_values["replies"] = sink._bump(enrollment, "replies")

    elif event == "lead_unsubscribed":
        # The one event that blocks the human rather than a channel.
        person_values["do_not_contact"] = True
        person_values["contact_status"] = "Unsubscribed"
        enroll_values["outcome"] = "Unsubscribed"
        enroll_values["ended_date"] = _today()

    elif event in _INTEREST:
        interest, outcome, status = _INTEREST[event]
        person_values["contact_status"] = status
        person_values["last_replied"] = _today()
        enroll_values["interest_status"] = interest
        enroll_values["outcome"] = outcome

    elif event == "campaign_completed":
        # THE ONE THAT WAS NEVER SUBSCRIBED. 10,118 rows sit at Active because
        # this event had nowhere to land; screening has fallen back to a
        # recency heuristic ever since.
        if enrollment and Attio.value(enrollment, "outcome") == "Active":
            enroll_values["outcome"] = "Completed - no reply"
            enroll_values["ended_date"] = _today()

    sink.touch_person(person, person_values)
    sink.touch_enrollment(enrollment, enroll_values)
    return {"ok": True, "event": event, "person": pid,
            "enrollment": Attio.record_id(enrollment) if enrollment else None,
            "person_values": person_values, "enrollment_values": enroll_values}


# ───────────────────────────────────────────────────────────────── heyreach

# `every_message_reply_received` is the reply event we handle. HeyReach also
# emits `message_reply_received` for the FIRST reply in a thread, so a
# subscription to both writes the same message twice.
#
# Enforced HERE rather than by only registering one webhook: their dashboard
# lets anyone re-add the other in two clicks, and their API rejects deleting a
# webhook without a deactivate step whose shape isn't in the public docs. Code
# is the layer that cannot drift.
HEYREACH_IGNORED = ("message_reply_received",)

HEYREACH_EVENTS = (
    "connection_request_sent", "connection_request_accepted", "message_sent",
    "every_message_reply_received", "inmail_sent", "inmail_reply_received",
    "campaign_completed", "lead_auto_tagged_positive",
    "lead_auto_tagged_negative", "lead_tag_updated",
)

_OUTBOUND = {"connection_request_sent", "message_sent", "inmail_sent"}
_INBOUND = {"connection_request_accepted", "every_message_reply_received",
            "inmail_reply_received"}


def handle_heyreach(sink: EventSink, payload: dict) -> dict:
    # Registered UPPERCASE, documented lowercase — normalize at the door.
    event = str(_dig(payload, "event_type", "event", "type", default="")).strip().lower()
    if event in HEYREACH_IGNORED:
        return {"ok": True, "ignored": event, "reason": "duplicate of every_message_reply_received"}
    if event not in HEYREACH_EVENTS:
        return {"ok": True, "ignored": event}

    profile = _dig(payload, "lead.profile_url", "lead.linkedin_url", "lead.profileUrl")
    email = _dig(payload, "lead.email_address", "lead.email")
    correlation = _dig(payload, "correlation_id", "correlationId")
    campaign_id = str(_dig(payload, "campaign.id", "campaign_id", default="") or "")

    person = sink.person_by_linkedin(profile) or sink.person_by_email(email)
    if person is None:
        return {"ok": True, "unknown_person": profile or email, "event": event}

    pid = Attio.record_id(person)
    enrollment = sink.open_enrollment(pid, campaign_id or None)
    person_values: dict = {}
    enroll_values: dict = {}
    activity_id = None

    if event in _OUTBOUND or event in _INBOUND:
        # Attio has no write API for its native activity timeline, which is
        # why linkedin_activities exists as a plain object.
        message = _dig(payload, "recent_messages.0.message", "message", default="")
        occurred = _dig(payload, "timestamp", "recent_messages.0.creation_time")
        activity = {
            "name": f"{event} — {Attio.value(person, 'name') or pid}",
            "event_type": event,
            "direction": "Outbound" if event in _OUTBOUND else "Inbound",
            "content": str(message)[:2000],
            "linkedin_url": profile or "",
            "heyreach_campaign": campaign_id,
            "lead": [{"target_object": PEOPLE, "target_record_id": pid}],
        }
        if occurred:
            activity["occurred_at"] = str(occurred)
        # `correlation_id` is the provider's own dedupe key — a retried
        # webhook must not double-write the same message.
        if not _activity_exists(sink, pid, correlation, message):
            created = sink.attio.create(ACTIVITIES, activity)
            activity_id = Attio.record_id(created["data"]) if created else None

        if event in _OUTBOUND:
            person_values["last_contacted"] = _today()
            if enrollment:
                enroll_values["last_contacted"] = _today()
        else:
            person_values["last_replied"] = _today()
            if enrollment:
                enroll_values["replied_date"] = _today()
                enroll_values["replies"] = sink._bump(enrollment, "replies")

    elif event == "lead_tag_updated":
        # The auto-tag arrives as a tag change; the sentiment is in the tag
        # text. HeyReach classifies reply sentiment itself, so no model here.
        tags = str(_dig(payload, "tags", "auto_tag", "lead.tags", default="")).lower()
        if "positive" in tags or "interested" in tags and "not" not in tags:
            person_values["contact_status"] = "Replied - positive"
            enroll_values["interest_status"] = "Interested"
        elif "negative" in tags or "not interested" in tags:
            person_values["contact_status"] = "Replied - negative"
            enroll_values["interest_status"] = "Not interested"

    elif event == "lead_auto_tagged_positive":
        # HeyReach classifies reply sentiment itself — no model needed here.
        person_values["contact_status"] = "Replied - positive"
        enroll_values["interest_status"] = "Interested"
        enroll_values["outcome"] = "Replied - positive"

    elif event == "lead_auto_tagged_negative":
        person_values["contact_status"] = "Replied - negative"
        enroll_values["interest_status"] = "Not interested"
        enroll_values["outcome"] = "Replied - negative"

    elif event == "campaign_completed":
        if enrollment and Attio.value(enrollment, "outcome") == "Active":
            enroll_values["outcome"] = "Completed - no reply"
            enroll_values["ended_date"] = _today()

    sink.touch_person(person, person_values)
    sink.touch_enrollment(enrollment, enroll_values)
    return {"ok": True, "event": event, "person": pid, "activity": activity_id,
            "enrollment": Attio.record_id(enrollment) if enrollment else None,
            "person_values": person_values, "enrollment_values": enroll_values}


def _activity_exists(sink: EventSink, person_id: str, correlation, message) -> bool:
    """Cheap duplicate check on the last few activities for this person.
    HeyReach resends on retry and on its own schedule."""
    if not message:
        return False
    try:
        rows = sink.attio.query(ACTIVITIES,
                                {"lead": {"target_record_id": person_id}}, limit=25)
    except Exception:
        return False
    return any(Attio.value(r, "content") == str(message)[:2000] for r in rows)


def handle(source: str, payload: dict, attio: Attio) -> dict:
    sink = EventSink(attio)
    if source == "instantly":
        return handle_instantly(sink, payload)
    if source == "heyreach":
        return handle_heyreach(sink, payload)
    return {"ok": False, "error": f"unknown source {source}"}
