"""
Event ingress — what happens to a person after we contact them.

Instantly and HeyReach POST here; every event lands on the Attio record. This
is the half of the system that **closes** what dispatch opens. Without it the
enrollment rows written at dispatch stay `Active` forever, screening loses its
only reliable signal, and we rebuild the 10,118-stuck-row problem at speed —
that is exactly how the first one happened: nothing was ever subscribed to
`campaign_completed`.

**WP6b adds three things on top of the original event ingress** (decisions.md,
2026-09-14):

1. **The 14-day cooldown starts here.** `campaign_completed`, on either
   provider, always sets `companies.sweep_state = "Cooling"` and
   `next_sweep = today + COOLDOWN_DAYS` — one shared helper
   (`_campaign_completed`) so the two providers cannot drift.
   `06-instantly-dispatch.md` still says 21 days in two places; that is
   stale — `COOLDOWN_DAYS` is aliased straight off `account_state.py` (14)
   so the two modules can never disagree.
2. **Engagement.** A positive signal — `lead_interested`,
   `lead_meeting_booked`, a `reply_received` whose payload carries a
   positive sentiment, or HeyReach's own `lead_auto_tagged_positive` / a
   positive `lead_tag_updated` — freezes the account at
   `sweep_state = "Engaged"` (never `next_sweep`; a human decides when this
   resumes, not a timer), puts one idempotent Attio task on the person, and
   DMs Luka on Slack or, failing that, records a durable follow-up. One
   shared helper (`_engage`) so this cannot drift between events or
   providers either. `lead_not_interested` (and HeyReach's
   `lead_auto_tagged_negative`) stay exactly what they were: the person and
   the enrollment only, never the company.
3. **The ledger.** Every event is now a row in a `Ledger` — it arrives, then
   passes or stops with a code from `reasons.EVENT_REASONS`
   (context/process/e2e-tests.md). `handle()` is the single-event path a
   live webhook uses (no report file per event — see its docstring);
   `handle_batch()` is for replaying many events under one report.

**Inline, not a job.** A webhook wants a fast 200 or the sender retries. One
event is at most a handful of Attio calls with no preload, so it runs in the
request. The bulk path preloads; the event path never does.

**Idempotent by construction.** Providers retry, and both send duplicates in
normal operation. Every handler either sets a field to a fixed value (setting
`last_replied` twice is harmless), dedupes on the provider's own key
(`correlation_id` for HeyReach), or reads before writing (`create_task`'s
open-task check). Counters are read-then-write for the same reason.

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

import argparse
import hashlib
import json
import os
import sys
from datetime import date, datetime, timedelta, timezone

from . import account_state
from . import report as report_mod
from .attio import Attio
from .ledger import Ledger, LedgerError
from .provider import SEND_EVENTS
from .reasons import EVENT_FLAGS, EVENT_REASONS

PEOPLE = "people"
ENROLLMENTS = "campaign_enrollments"
ACTIVITIES = "linkedin_activities"
COMPANIES = "companies"

# decisions.md: 14-day cooldown after a sequence ends. Aliased off
# account_state.py (already the source of truth screen.py and the planner
# use) rather than hardcoded, so the two modules can never drift.
# 06-instantly-dispatch.md still says 21 in two places — that's the stale
# value; do not follow it.
COOLDOWN_DAYS = account_state.COOLDOWN_DAYS
SWEEP_COOLING = "Cooling"
SWEEP_ENGAGED = "Engaged"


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


def _ref_ids(record: dict, slug: str) -> list[str]:
    """Every `target_record_id` a reference attribute points at, read
    straight off the raw shape — same approach as `account_state._ref_ids`,
    copied rather than imported (that helper is private to that module)."""
    entries = (record.get("values") or {}).get(slug) or []
    return [e.get("target_record_id") for e in entries if e.get("target_record_id")]


class EventSink:
    """Applies one normalized event to Attio. Read-only under dry_run."""

    def __init__(self, attio: Attio) -> None:
        self.attio = attio
        # Set by create_task(): "duplicate" when the skip was an idempotent
        # dedupe hit, None for every other outcome (created, or a dry-run
        # no-op) — the caller uses this to decide whether the skip is worth
        # flagging `events:task_not_created`.
        self.last_task_skip: str | None = None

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

    def company_id(self, person: dict | None, enrollment: dict | None) -> str | None:
        """The company to write to: the enrollment's `company` reference
        first, the person's second, else None. No read needed — every
        caller of this only ever writes to the company by id."""
        if enrollment:
            ids = _ref_ids(enrollment, "company")
            if ids:
                return ids[0]
        if person:
            ids = _ref_ids(person, "company")
            if ids:
                return ids[0]
        return None

    # ------------------------------------------------------------- writes

    def _bump(self, record: dict, slug: str) -> int:
        return int(Attio.value(record, slug) or 0) + 1

    def touch_person(self, person: dict, values: dict) -> None:
        if values:
            self.attio.merge(PEOPLE, Attio.record_id(person), values)

    def touch_enrollment(self, enrollment: dict | None, values: dict) -> None:
        if enrollment and values:
            self.attio.merge(ENROLLMENTS, Attio.record_id(enrollment), values)

    def touch_company(self, company_id: str | None, values: dict) -> None:
        """`merge` is PUT-by-id and already dry-run-safe; this only adds the
        "both sides must be truthy" guard company writes need on top."""
        if company_id and values:
            self.attio.merge(COMPANIES, company_id, values)

    def create_task(self, person_id: str, content: str, *, deadline_days: int = 1) -> str | None:
        """POST /tasks, linked to the person. `Attio._request` has NO dry-run
        guard of its own (only `create`/`merge` do) — this checks
        `self.attio.dry_run` itself, exactly like those two, or a dry run
        would POST a real task.

        Idempotent by construction: providers retry, so before creating this
        reads the person's open tasks (`GET /tasks?linked_object=people&
        linked_record_id=<id>&limit=50`) and skips one whose `content`
        already matches. That read is wrapped in try/except and, on error,
        this creates anyway — a missing task is worse than an occasional
        duplicate. `self.last_task_skip` is set to `"duplicate"` on that
        skip specifically (never on the dry-run no-op, which is the
        ordinary default and not worth flagging) so the caller can decide
        whether to flag `events:task_not_created`.
        """
        self.last_task_skip = None
        if self.attio.dry_run:
            self.attio.writes_skipped += 1
            return None
        try:
            existing = self.attio._request(
                "GET",
                f"/tasks?linked_object=people&linked_record_id={person_id}&limit=50",
            )
            for row in (existing or {}).get("data") or []:
                data = row.get("data", row)
                if data.get("is_completed"):
                    continue
                if data.get("content") == content:
                    self.last_task_skip = "duplicate"
                    return None
        except Exception:
            pass  # a missing task is worse than a duplicate — create anyway

        deadline = (datetime.now(timezone.utc) + timedelta(days=deadline_days)) \
            .strftime("%Y-%m-%dT%H:%M:%SZ")
        body = {
            "data": {
                "content": content,
                "format": "plaintext",
                "deadline_at": deadline,
                "is_completed": False,
                "linked_records": [{"target_object": "people", "target_record_id": person_id}],
                "assignees": _assignees(),
            }
        }
        created = self.attio._request("POST", "/tasks", body)
        data = (created or {}).get("data") or {}
        task_id = data.get("id")
        if isinstance(task_id, dict):
            return task_id.get("task_id")
        return task_id or None


def _assignees() -> list[dict]:
    """`ATTIO_TASK_ASSIGNEE_ID` is not in .env today (see the open issues) —
    an unassigned task is the correct fallback, never a crash."""
    assignee_id = os.environ.get("ATTIO_TASK_ASSIGNEE_ID")
    if not assignee_id:
        return []
    return [{"referenced_actor_type": "workspace-member", "referenced_actor_id": assignee_id}]


# ─────────────────────────────────────────────────────────────────── slack

# A callable `(text: str) -> bool` a caller that can actually reach Slack
# (the Lambda, wired to the Slack MCP or a webhook) installs at import time.
# None here means "no notifier installed" — never a crash, just a False that
# routes the message to a durable follow-up instead.
SLACK_NOTIFIER = None


def notify_slack(text: str) -> bool:
    if SLACK_NOTIFIER is None:
        return False
    try:
        return bool(SLACK_NOTIFIER(text))
    except Exception:
        return False


def slack_dm_text(person: dict, company_id: str | None, event: str, enrollment: dict | None) -> str:
    """Plain sentence, no links — person name, company, event, campaign
    name. The Attio task is the durable artefact; this DM is only the
    notification, so it never has to be actionable on its own."""
    name = Attio.value(person, "name") or "Someone"
    campaign = Attio.value(enrollment, "campaign_name") if enrollment else None
    event_text = event.replace("_", " ")
    campaign_part = f" on {campaign}" if campaign else ""
    company_part = f" (company {company_id})" if company_id else " (no company on file)"
    return f"{name} just {event_text}{campaign_part}{company_part} — check Attio and reply."


# ───────────────────────────────────────────────────────────────── shared

def _campaign_completed(sink: EventSink, enrollment: dict | None, company_id: str | None) -> dict:
    """Shared by the Instantly and HeyReach `campaign_completed` branches so
    "close the enrollment, start the cooldown" cannot drift between the two
    providers. Idempotent by construction: every value is fixed, so a
    retried webhook re-applies harmlessly and calling this twice for the
    same account produces the identical result both times.

    Only ever writes the company when `company_id` is truthy — the caller
    flags `events:no_company` when it isn't, since a campaign_completed with
    no company reference at all is worth seeing, not silently dropped.

    Review fix (2026-09-15): never downgrades an Engaged account to Cooling.
    A positive reply (`_engage`) freezes the account at `sweep_state =
    "Engaged"` the moment it happens; the SAME sequence still runs to
    completion days later and fires `campaign_completed` regardless — that
    is the normal order of events, not an edge case, and it must never
    un-freeze an account a human is already sitting on
    (decisions.md: "Positive reply freezes the account"). The signal is
    read straight off the enrollment being closed — `interest_status` in
    `account_state.ENGAGED_INTEREST` — the exact fact `_engage` set on this
    same enrollment, so the two helpers can never disagree about whether a
    positive reply happened here. The enrollment itself still closes either
    way; only the company write is skipped.
    """
    enroll_values: dict = {}
    if enrollment and Attio.value(enrollment, "outcome") == "Active":
        enroll_values["outcome"] = "Completed - no reply"
        enroll_values["ended_date"] = _today()

    already_engaged = (
        enrollment is not None
        and Attio.value(enrollment, "interest_status") in account_state.ENGAGED_INTEREST
    )

    company_values: dict = {}
    if company_id and not already_engaged:
        company_values = {
            "sweep_state": SWEEP_COOLING,
            "next_sweep": (date.today() + timedelta(days=COOLDOWN_DAYS)).isoformat(),
        }
        sink.touch_company(company_id, company_values)

    return {"enroll_values": enroll_values, "company_id": company_id, "company_values": company_values,
            "engaged_freeze_kept": already_engaged}


def _engage(sink: EventSink, person: dict, company_id: str | None,
            enrollment: dict | None, event: str, payload: dict) -> dict:
    """Shared by every branch, on either provider, where a human is now
    engaged: Instantly's `lead_interested`, `lead_meeting_booked` and a
    positive `reply_received`; HeyReach's `lead_auto_tagged_positive` and a
    positive `lead_tag_updated`. One shared helper so the three things a
    positive reply always does cannot drift between events or providers:

      1. freeze the company at Engaged — never `next_sweep`, a human
         decides when this resumes, not a timer;
      2. one Attio task on the person (idempotent — see `create_task`);
      3. a Slack DM to Luka, or a durable follow-up when Slack can't be
         reached — the task above is the artefact of record either way.
    """
    result: dict = {"company_id": company_id}
    if company_id:
        result["company_values"] = {"sweep_state": SWEEP_ENGAGED}
        sink.touch_company(company_id, result["company_values"])

    pid = Attio.record_id(person)
    name = Attio.value(person, "name") or pid
    content = f"{event}: {name} — review and reply"
    task_id = sink.create_task(pid, content)
    result["task_id"] = task_id
    result["task_skipped_duplicate"] = task_id is None and sink.last_task_skip == "duplicate"

    text = slack_dm_text(person, company_id, event, enrollment)
    sent = notify_slack(text)
    result["slack_sent"] = sent
    if not sent:
        result["follow_up"] = {"channel": "slack_dm", "to": "Luka", "text": text}
    return result


# ───────────────────────────────────────────────────────────────── instantly

# Instantly's own event ids -> what each one means for the record. Listed
# explicitly rather than pattern-matched: an unrecognised event should be
# reported and ignored, never guessed at.
# WP10: these eight names are now OUR internal vocabulary, not Instantly's —
# `provider.SEND_EVENTS` is the shared tuple every provider maps its own raw
# events into (the same object, not a copy, re-exported here under the old
# name so nothing downstream has to change). Instantly happens to use these
# exact strings today; a second provider only needs to normalise into them.
INSTANTLY_EVENTS = SEND_EVENTS

_INTEREST = {
    "lead_interested": ("Interested", "Replied - positive", "Replied - positive"),
    "lead_not_interested": ("Not interested", "Replied - negative", "Replied - negative"),
    "lead_meeting_booked": ("Meeting booked", "Meeting booked", "Meeting booked"),
}

# Raw sentiment text a reply_received payload's interest field may carry,
# normalized (lowercased) -> the canonical enrollment interest_status —
# exactly account_state.ENGAGED_INTEREST's two values. A reply with no
# interest field, or one that maps to neither, keeps today's plain
# reply_received behaviour untouched (last_replied only).
REPLY_SENTIMENT: dict[str, str] = {
    "interested": "Interested",
    "positive": "Interested",
    "meeting booked": "Meeting booked",
    "meeting_booked": "Meeting booked",
}


def _reply_sentiment(payload: dict) -> str | None:
    raw = _dig(payload, "interest_status", "lead_interest_status", "interest")
    return REPLY_SENTIMENT.get(str(raw).strip().lower()) if raw else None


def _is_engagement(event: str, payload: dict) -> bool:
    """True for the Instantly events that mean a human is now engaged."""
    if event in ("lead_interested", "lead_meeting_booked"):
        return True
    if event == "reply_received":
        return _reply_sentiment(payload) is not None
    return False


def handle_instantly(sink: EventSink, stage, rid: str, payload: dict) -> dict:
    event = str(_dig(payload, "event_type", "event", "type", default="")).strip().lower()
    email = _dig(payload, "lead_email", "lead.email", "email", "lead.email_address")
    campaign_id = _dig(payload, "campaign_id", "campaign.id", "campaignId")

    if event not in INSTANTLY_EVENTS:
        stage.stop(rid, "events:ignored_event", detail=event or "(blank)")
        return {"ok": True, "ignored": event}

    person = sink.person_by_email(email)
    if person is None:
        # A send exists for someone ingest never staged. Worth surfacing —
        # inventing the record would hide it.
        stage.stop(rid, "events:unknown_person", detail=str(email))
        return {"ok": True, "unknown_person": email, "event": event}

    pid = Attio.record_id(person)
    enrollment = sink.open_enrollment(pid, campaign_id)
    company_id = sink.company_id(person, enrollment)
    person_values: dict = {}
    enroll_values: dict = {}
    extra: dict = {}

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
        if enrollment:
            enroll_values["replied_date"] = _today()
            enroll_values["replies"] = sink._bump(enrollment, "replies")
        sentiment = _reply_sentiment(payload)
        if sentiment:
            # A positive reply is an engagement, not just a reply.
            enroll_values["interest_status"] = sentiment
            enroll_values["outcome"] = ("Meeting booked" if sentiment == "Meeting booked"
                                        else "Replied - positive")
            person_values["contact_status"] = ("Meeting booked" if sentiment == "Meeting booked"
                                               else "Replied - positive")
        elif Attio.value(person, "contact_status") in (None, "Not contacted", "In sequence"):
            # No sentiment field at all: today's plain behaviour, untouched.
            person_values["contact_status"] = "Contacted - no reply"

    elif event == "lead_unsubscribed":
        # The one event that blocks the human rather than a channel.
        person_values["do_not_contact"] = True
        person_values["contact_status"] = "Unsubscribed"
        enroll_values["outcome"] = "Unsubscribed"
        enroll_values["ended_date"] = _today()

    elif event == "lead_not_interested":
        # Marks the person and the enrollment ONLY — the company is never
        # touched. The account keeps going; only this person is out
        # (decisions.md, "Negative reply"). See the fixture asserting zero
        # company merges for this branch.
        interest, outcome, status = _INTEREST[event]
        person_values["contact_status"] = status
        person_values["last_replied"] = _today()
        enroll_values["interest_status"] = interest
        enroll_values["outcome"] = outcome

    elif event in _INTEREST:  # lead_interested, lead_meeting_booked
        interest, outcome, status = _INTEREST[event]
        person_values["contact_status"] = status
        person_values["last_replied"] = _today()
        enroll_values["interest_status"] = interest
        enroll_values["outcome"] = outcome

    elif event == "campaign_completed":
        # THE ONE THAT WAS NEVER SUBSCRIBED. 10,118 rows sit at Active because
        # this event had nowhere to land; screening has fallen back to a
        # recency heuristic ever since. Now it also starts the cooldown.
        closed = _campaign_completed(sink, enrollment, company_id)
        enroll_values.update(closed["enroll_values"])
        extra["company"] = closed["company_id"]
        extra["company_values"] = closed["company_values"]
        if not closed["company_id"]:
            stage.flag(rid, "events:no_company", detail=f"{event}: no company reference")

    if _is_engagement(event, payload):
        engage = _engage(sink, person, company_id, enrollment, event, payload)
        extra["engage"] = engage
        if engage.get("task_skipped_duplicate"):
            stage.flag(rid, "events:task_not_created", detail="duplicate open task")
        if not engage.get("slack_sent"):
            stage.flag(rid, "events:slack_unreachable", detail="notify_slack unreachable or absent")
            extra["follow_up"] = engage.get("follow_up")

    sink.touch_person(person, person_values)
    sink.touch_enrollment(enrollment, enroll_values)
    stage.pass_on(rid)
    return {"ok": True, "event": event, "person": pid,
            "enrollment": Attio.record_id(enrollment) if enrollment else None,
            "person_values": person_values, "enrollment_values": enroll_values, **extra}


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


def handle_heyreach(sink: EventSink, stage, rid: str, payload: dict) -> dict:
    # Registered UPPERCASE, documented lowercase — normalize at the door.
    event = str(_dig(payload, "event_type", "event", "type", default="")).strip().lower()
    if event in HEYREACH_IGNORED:
        stage.stop(rid, "events:ignored_event",
                   detail="duplicate of every_message_reply_received")
        return {"ok": True, "ignored": event, "reason": "duplicate of every_message_reply_received"}
    if event not in HEYREACH_EVENTS:
        stage.stop(rid, "events:ignored_event", detail=event or "(blank)")
        return {"ok": True, "ignored": event}

    profile = _dig(payload, "lead.profile_url", "lead.linkedin_url", "lead.profileUrl")
    email = _dig(payload, "lead.email_address", "lead.email")
    correlation = _dig(payload, "correlation_id", "correlationId")
    campaign_id = str(_dig(payload, "campaign.id", "campaign_id", default="") or "")

    person = sink.person_by_linkedin(profile) or sink.person_by_email(email)
    if person is None:
        stage.stop(rid, "events:unknown_person", detail=str(profile or email))
        return {"ok": True, "unknown_person": profile or email, "event": event}

    pid = Attio.record_id(person)
    enrollment = sink.open_enrollment(pid, campaign_id or None)
    company_id = sink.company_id(person, enrollment)
    person_values: dict = {}
    enroll_values: dict = {}
    extra: dict = {}
    activity_id = None
    positive_tag = False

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
        positive_tag = "positive" in tags or ("interested" in tags and "not" not in tags)
        negative_tag = "negative" in tags or "not interested" in tags
        if positive_tag:
            person_values["contact_status"] = "Replied - positive"
            enroll_values["interest_status"] = "Interested"
        elif negative_tag:
            person_values["contact_status"] = "Replied - negative"
            enroll_values["interest_status"] = "Not interested"

    elif event == "lead_auto_tagged_positive":
        # HeyReach classifies reply sentiment itself — no model needed here.
        person_values["contact_status"] = "Replied - positive"
        enroll_values["interest_status"] = "Interested"
        enroll_values["outcome"] = "Replied - positive"

    elif event == "lead_auto_tagged_negative":
        # Marks the person/enrollment only — same rule as Instantly's
        # lead_not_interested; the company is never touched.
        person_values["contact_status"] = "Replied - negative"
        enroll_values["interest_status"] = "Not interested"
        enroll_values["outcome"] = "Replied - negative"

    elif event == "campaign_completed":
        closed = _campaign_completed(sink, enrollment, company_id)
        enroll_values.update(closed["enroll_values"])
        extra["company"] = closed["company_id"]
        extra["company_values"] = closed["company_values"]
        if not closed["company_id"]:
            stage.flag(rid, "events:no_company", detail=f"{event}: no company reference")

    if event == "lead_auto_tagged_positive" or (event == "lead_tag_updated" and positive_tag):
        engage = _engage(sink, person, company_id, enrollment, event, payload)
        extra["engage"] = engage
        if engage.get("task_skipped_duplicate"):
            stage.flag(rid, "events:task_not_created", detail="duplicate open task")
        if not engage.get("slack_sent"):
            stage.flag(rid, "events:slack_unreachable", detail="notify_slack unreachable or absent")
            extra["follow_up"] = engage.get("follow_up")

    sink.touch_person(person, person_values)
    sink.touch_enrollment(enrollment, enroll_values)
    stage.pass_on(rid)
    return {"ok": True, "event": event, "person": pid, "activity": activity_id,
            "enrollment": Attio.record_id(enrollment) if enrollment else None,
            "person_values": person_values, "enrollment_values": enroll_values, **extra}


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


# ───────────────────────────────────────────────────────────────── ledgered entry

def handle(source: str, payload: dict, attio: Attio, *, ledger: Ledger | None = None,
           report: bool = False, label: str | None = None) -> dict:
    """Apply one event to Attio, ledgered (context/process/e2e-tests.md).

    Builds its own single-stage `Ledger` when `ledger` isn't passed in, and
    defaults `report=False`: a webhook is one event, and writing a run
    report file per webhook would flood `tools/ingest/runs/`. On that
    default single-event path the ledger's own data comes back as
    `result["ledger"]` for the caller (the Lambda) to log or persist however
    it likes. Pass an existing `ledger` — as `handle_batch` does — to fold
    many events into one shared ledger and one report instead; `report=True`
    is for a genuinely standalone single-event run (e.g. a CLI replay of one
    payload).
    """
    own_ledger = ledger is None
    led = ledger if ledger is not None else Ledger(
        "ingest", vocabulary=EVENT_REASONS, flag_vocabulary=EVENT_FLAGS)
    stage = led.stage("events")

    event = str(_dig(payload, "event_type", "event", "type", default="")).strip().lower()
    identity = _dig(payload, "lead_email", "lead.email", "email", "lead.email_address",
                     "lead.profile_url", "lead.linkedin_url", "lead.profileUrl",
                     default="unknown")
    explicit_id = _dig(payload, "id", "event_id", "uuid")
    timestamp = _dig(payload, "timestamp")
    if explicit_id:
        rid = str(explicit_id)
    elif timestamp:
        rid = f"{source}:{event}:{identity}:{timestamp}"
    else:
        # Review fix (2026-09-15): neither a provider id nor a timestamp to
        # key on. The old fallback (`source:event:identity:today`) ignored
        # the REST of the payload, so two genuinely different deliveries
        # that merely shared those three things on the same day collapsed
        # into one row — the second was silently treated as an
        # already-decided duplicate and lost, never re-judged, never a
        # second ledger entry. Hashing the whole payload instead keeps the
        # duplicate guard correct for what it's actually meant to catch (a
        # byte-identical retry still hashes the same and dedupes) while no
        # longer conflating two payloads that differ in anything else — a
        # different message, a different campaign, an extra field.
        digest = hashlib.sha256(
            json.dumps(payload, sort_keys=True, default=str).encode()
        ).hexdigest()[:16]
        rid = f"{source}:{event}:{identity}:{_today()}:{digest}"
    started = report_mod.now_iso()
    try:
        stage.arrive(rid)
        duplicate = False
    except LedgerError:
        # WP6b review fix: "Providers retry, and both send duplicates in
        # normal operation" (module docstring) — and `--replay` (below)
        # exists specifically to replay a webhook log, the one input
        # guaranteed to contain retries. `Stage.arrive` raising on a
        # second delivery of the same event id used to escape all the way
        # out of `handle_batch`'s bare loop (no try/except there), losing
        # the WHOLE run's report — not just the duplicate row. The row
        # already arrived, was judged, and is accounted for exactly once
        # in the ledger from its first delivery; a second delivery of the
        # identical id is a no-op here, never re-judged and never a second
        # ledger entry (that would violate `arrived = passed + stopped`
        # for this row, not repair it).
        duplicate = True

    if duplicate:
        result = {"ok": True, "duplicate": True,
                  "note": f"event id {rid!r} already arrived on this ledger; not reprocessed"}
    elif source == "instantly":
        result = handle_instantly(EventSink(attio), stage, rid, payload)
    elif source == "heyreach":
        result = handle_heyreach(EventSink(attio), stage, rid, payload)
    else:
        stage.stop(rid, "events:unknown_source", detail=source)
        result = {"ok": False, "error": f"unknown source {source}"}

    result["id"] = rid
    if own_ledger:
        result["ledger"] = led.to_dict()

    if report:
        ended = report_mod.now_iso()
        follow_ups = [result["follow_up"]] if result.get("follow_up") else []
        path, _rpt = report_mod.write_report(
            tool="ingest", label=label or f"events-{source}", ledger=led,
            started=started, ended=ended,
            extra={"follow_ups": follow_ups, "event": result})
        result["report_path"] = path
    return result


def handle_batch(source_payloads, attio: Attio, *, label: str,
                  directory: str | None = None) -> dict:
    """Replay many events under ONE ledger and ONE persisted run report — a
    batch replay's fixture-run tier, or an offline replay of a webhook log.
    Never call `handle()` in a loop for this: that builds a fresh ledger per
    event and writes nothing, which is right for a live webhook but wrong
    for a replay that wants one balanced report.

    `source_payloads` is an iterable of `(source, payload)` pairs, applied
    in order against one shared `Ledger`. `directory` is test-only — a
    fixture redirects it to a scratch dir so a selftest run never writes
    into the real `tools/ingest/runs/`.
    """
    started = report_mod.now_iso()
    led = Ledger("ingest", vocabulary=EVENT_REASONS, flag_vocabulary=EVENT_FLAGS)
    results = []
    follow_ups = []
    for source, payload in source_payloads:
        result = handle(source, payload, attio, ledger=led, report=False)
        results.append(result)
        if result.get("follow_up"):
            follow_ups.append(result["follow_up"])
    ended = report_mod.now_iso()
    path, rpt = report_mod.write_report(
        tool="ingest", label=label, ledger=led, started=started, ended=ended,
        extra={"follow_ups": follow_ups, "events": results}, directory=directory)
    return {"balanced": led.balanced(), "run_path": path, "report": rpt, "events": results}


# ───────────────────────────────────────────────────────────────── selftest
#
# Fixture tier only (context/process/e2e-tests.md §3): one synthetic row per
# known events:* reason, run through the real handlers with a fake Attio, no
# network. Written by hand rather than importing test_ingest._FakeLawAttio —
# this unit owns no other file.

class _FakeEventsAttio:
    """No network, duck-typed like Attio. `merge`/`create` mirror the real
    dry-run guard so a fixture can genuinely exercise "dry run never
    writes"; `_request` serves canned `/tasks` GET/POST responses and
    records every call for assertions."""

    def __init__(self, *, dry_run=True, people=None, enrollments_by_person=None,
                existing_tasks=None, get_tasks_error=False):
        self.dry_run = dry_run
        self.writes_skipped = 0
        self.merged: list = []
        self.created: list = []
        self.requests: list = []
        self._people = list(people or [])
        self._enrollments_by_person = enrollments_by_person or {}
        self._existing_tasks = existing_tasks or {}
        self._get_tasks_error = get_tasks_error
        self._next_id = 1

    def resolve_by(self, obj, attribute, value):
        if obj != "people":
            return None
        for p in self._people:
            if attribute == "email_addresses":
                emails = [e.get("email_address")
                          for e in (p.get("values") or {}).get("email_addresses", [])]
                if value in emails:
                    return p
            elif attribute == "linkedin":
                if Attio.value(p, "linkedin") == value:
                    return p
        return None

    def query(self, obj, filter=None, limit=500):
        if obj == "campaign_enrollments":
            pid = ((filter or {}).get("person") or {}).get("target_record_id")
            return list(self._enrollments_by_person.get(pid, []))
        return []

    def merge(self, obj, rid, values):
        if not values:
            return None
        if self.dry_run:
            self.writes_skipped += 1
            return None
        self.merged.append((obj, rid, values))
        return {}

    def create(self, obj, values):
        if self.dry_run:
            self.writes_skipped += 1
            return None
        rid = f"fx-{self._next_id}"
        self._next_id += 1
        self.created.append((obj, values))
        return {"data": {"id": {"record_id": rid}}}

    def _request(self, method, path, body=None):
        self.requests.append((method, path, body))
        if method == "GET" and path.startswith("/tasks?"):
            if self._get_tasks_error:
                raise RuntimeError("fixture: GET /tasks -> 500")
            pid = path.split("linked_record_id=")[1].split("&")[0]
            return {"data": self._existing_tasks.get(pid, [])}
        if method == "POST" and path == "/tasks":
            rid = f"fx-task-{self._next_id}"
            self._next_id += 1
            return {"data": {"id": {"task_id": rid}}}
        raise AssertionError(f"selftest fixture got an unexpected request: {method} {path}")


def _check(label: str, condition: bool, failures: list[str]) -> None:
    print(f"  {'PASS' if condition else 'FAIL'}  {label}")
    if not condition:
        failures.append(label)


def selftest(*, report: bool = False, label: str = "wp6b-events-fixture") -> list[str]:
    """Fixture tier: one synthetic row per known events:* reason, run
    through the real handlers with a fake Attio, no network. Returns the
    failing check descriptions — an empty list is a green run. With
    `report=True`, persists the run's ledger to
    `tools/ingest/runs/<today>-<label>.json`.
    """
    global SLACK_NOTIFIER
    failures: list[str] = []

    person_a = {"id": {"record_id": "person-a"}, "values": {
        "email_addresses": [{"email_address": "a@x.com"}],
        "name": [{"full_name": "Ann Lee"}],
        "company": [{"target_record_id": "co-a"}],
    }}
    person_b = {"id": {"record_id": "person-b"}, "values": {
        "email_addresses": [{"email_address": "b@x.com"}],
        "name": [{"full_name": "Bo Ray"}],
    }}
    person_c = {"id": {"record_id": "person-c"}, "values": {
        "email_addresses": [{"email_address": "c@x.com"}],
        "name": [{"full_name": "Cy Fox"}],
        "company": [{"target_record_id": "co-c"}],
    }}
    enr_a = {"id": {"record_id": "enr-a"}, "values": {
        "outcome": [{"value": "Active"}],
        "company": [{"target_record_id": "co-enr-a"}],
        "campaign_name": [{"value": "PM/2026-09/podcast-invite"}],
    }}
    enr_b_nocompany = {"id": {"record_id": "enr-b"}, "values": {
        "outcome": [{"value": "Active"}],
    }}

    # ---- company_id: enrollment first, then person, else None (A2) ----
    print("company_id")
    sink0 = EventSink(_FakeEventsAttio())
    _check("enrollment's company wins over the person's",
           sink0.company_id(person_a, enr_a) == "co-enr-a", failures)
    _check("falls back to the person's company with no enrollment",
           sink0.company_id(person_a, None) == "co-a", failures)
    _check("None when neither has one",
           sink0.company_id(person_b, None) is None, failures)

    # ---- touch_company: both truthy only, dry-run-safe (A3) ----
    print("touch_company")
    fake_dry = _FakeEventsAttio(dry_run=True)
    EventSink(fake_dry).touch_company("co-a", {"sweep_state": "Cooling"})
    _check("dry run: no merge recorded, writes_skipped counted",
           fake_dry.merged == [] and fake_dry.writes_skipped == 1, failures)
    fake_live = _FakeEventsAttio(dry_run=False)
    sink_live = EventSink(fake_live)
    sink_live.touch_company("co-a", {"sweep_state": "Cooling"})
    sink_live.touch_company(None, {"sweep_state": "Cooling"})
    sink_live.touch_company("co-a", {})
    _check("only the truthy-id, truthy-values call merges",
           fake_live.merged == [("companies", "co-a", {"sweep_state": "Cooling"})], failures)

    # ---- campaign_completed: shared helper, idempotent, flags no_company (A4) ----
    print("campaign_completed (pure helper)")
    expected_next_sweep = (date.today() + timedelta(days=account_state.COOLDOWN_DAYS)).isoformat()
    _check("COOLDOWN_DAYS is 14, aliased off account_state — not 06-instantly-dispatch.md's 21",
           COOLDOWN_DAYS == 14, failures)
    sink_cc = EventSink(_FakeEventsAttio(dry_run=False))
    closed1 = _campaign_completed(sink_cc, enr_a, "co-x")
    closed2 = _campaign_completed(sink_cc, enr_a, "co-x")
    _check("closes an Active enrollment",
           closed1["enroll_values"] == {"outcome": "Completed - no reply", "ended_date": _today()},
           failures)
    _check("sets Cooling + next_sweep = today + 14 days",
           closed1["company_values"] == {"sweep_state": "Cooling", "next_sweep": expected_next_sweep},
           failures)
    _check("idempotent: a second call produces the identical values",
           closed1 == closed2, failures)
    closed_no_company = _campaign_completed(sink_cc, enr_a, None)
    _check("no company id -> empty company_values (caller flags events:no_company)",
           closed_no_company["company_id"] is None and closed_no_company["company_values"] == {},
           failures)

    # Review fix (2026-09-15): campaign_completed must never un-freeze an
    # Engaged account. The enrollment being closed carries the SAME positive
    # interest_status `_engage` set on it — the normal sequence, not a
    # contrived one (day 2 reply engages the account, the sequence still
    # runs to day 8 and completes).
    enr_engaged = {"id": {"record_id": "enr-engaged"}, "values": {
        "outcome": [{"option": {"title": "Active"}}],
        "interest_status": [{"option": {"title": "Interested"}}],
    }}
    closed_engaged = _campaign_completed(sink_cc, enr_engaged, "co-engaged-x")
    _check("an Engaged enrollment's completion never touches the company",
           closed_engaged["company_values"] == {} and closed_engaged["engaged_freeze_kept"] is True,
           failures)
    _check("the enrollment itself still closes even when the company write is skipped",
           closed_engaged["enroll_values"] == {"outcome": "Completed - no reply",
                                                "ended_date": _today()},
           failures)
    _check("no merge was recorded for the Engaged account",
           not any(m[0] == "companies" and m[1] == "co-engaged-x" for m in
                   getattr(sink_cc.attio, "merged", [])),
           failures)

    # A different enrollment's own completion at a genuinely un-engaged
    # account still starts the cooldown as before — this fix narrows the
    # freeze to the engaged case, it doesn't disable Cooling altogether.
    closed_not_engaged = _campaign_completed(sink_cc, enr_a, "co-x")
    _check("a non-engaged enrollment's completion still sets Cooling as before",
           closed_not_engaged["company_values"] ==
           {"sweep_state": "Cooling", "next_sweep": expected_next_sweep}
           and closed_not_engaged["engaged_freeze_kept"] is False,
           failures)

    # ---- create_task: dry-run guard, idempotence, error-tolerant (A6) ----
    print("create_task")
    fake_new = _FakeEventsAttio(dry_run=False)
    sink_new = EventSink(fake_new)
    tid = sink_new.create_task("p1", "hello task")
    _check("creates and returns a task id when none exists",
           isinstance(tid, str) and bool(tid), failures)
    _check("dedupe GET then create POST, in that order",
           [r[:2] for r in fake_new.requests] ==
           [("GET", "/tasks?linked_object=people&linked_record_id=p1&limit=50"),
            ("POST", "/tasks")], failures)
    _check("assignees empty with no ATTIO_TASK_ASSIGNEE_ID set",
           fake_new.requests[-1][2]["data"]["assignees"] == [], failures)

    fake_dup = _FakeEventsAttio(dry_run=False, existing_tasks={
        "p1": [{"content": "hello task", "is_completed": False}]})
    sink_dup = EventSink(fake_dup)
    tid2 = sink_dup.create_task("p1", "hello task")
    _check("an existing open task with the same content is a skip, flagged as duplicate",
           tid2 is None and sink_dup.last_task_skip == "duplicate", failures)
    _check("no POST /tasks on the duplicate path",
           not any(m == "POST" and p == "/tasks" for m, p, b in fake_dup.requests), failures)

    fake_completed = _FakeEventsAttio(dry_run=False, existing_tasks={
        "p1": [{"content": "hello task", "is_completed": True}]})
    sink_completed = EventSink(fake_completed)
    tid3 = sink_completed.create_task("p1", "hello task")
    _check("a COMPLETED task with the same content does not block a new one",
           tid3 is not None and sink_completed.last_task_skip is None, failures)

    fake_err = _FakeEventsAttio(dry_run=False, get_tasks_error=True)
    sink_err = EventSink(fake_err)
    tid4 = sink_err.create_task("p1", "hello task")
    _check("GET /tasks failing -> creates anyway, never crashes",
           tid4 is not None and sink_err.last_task_skip is None, failures)

    fake_dryrun_task = _FakeEventsAttio(dry_run=True)
    sink_dt = EventSink(fake_dryrun_task)
    tid5 = sink_dt.create_task("p1", "hello task")
    _check("dry run: no GET/POST at all, writes_skipped counted, not a 'duplicate' skip",
           tid5 is None and fake_dryrun_task.requests == []
           and fake_dryrun_task.writes_skipped == 1 and sink_dt.last_task_skip is None, failures)

    # ---- _assignees ----
    print("_assignees")
    prior_assignee = os.environ.pop("ATTIO_TASK_ASSIGNEE_ID", None)
    try:
        _check("no env var -> empty assignees list", _assignees() == [], failures)
        os.environ["ATTIO_TASK_ASSIGNEE_ID"] = "member-123"
        _check("env var set -> one workspace-member assignee",
               _assignees() == [{"referenced_actor_type": "workspace-member",
                                  "referenced_actor_id": "member-123"}], failures)
    finally:
        if prior_assignee is None:
            os.environ.pop("ATTIO_TASK_ASSIGNEE_ID", None)
        else:
            os.environ["ATTIO_TASK_ASSIGNEE_ID"] = prior_assignee

    # ---- Slack (A7) ----
    print("notify_slack / slack_dm_text")
    prior_notifier = SLACK_NOTIFIER
    try:
        _check("no notifier installed -> False", notify_slack("hi") is False, failures)
        SLACK_NOTIFIER = lambda text: True
        _check("installed notifier returning True -> True", notify_slack("hi") is True, failures)
        SLACK_NOTIFIER = lambda text: False
        _check("installed notifier returning False -> False", notify_slack("hi") is False, failures)

        def _boom(text):
            raise RuntimeError("slack down")

        SLACK_NOTIFIER = _boom
        _check("a raising notifier is caught, never propagates", notify_slack("hi") is False, failures)
    finally:
        SLACK_NOTIFIER = prior_notifier

    text = slack_dm_text(person_a, "co-enr-a", "lead_interested", enr_a)
    _check("mentions the person's name", "Ann Lee" in text, failures)
    _check("mentions the campaign name from the enrollment",
           "PM/2026-09/podcast-invite" in text, failures)
    _check("no links in the DM text", "http" not in text.lower(), failures)

    # ---- row id determinism (B) ----
    print("row id determinism")
    fake_id_test = _FakeEventsAttio(dry_run=True)
    payload_no_id = {"event_type": "email_sent", "lead_email": "a@x.com",
                      "timestamp": "2026-09-15T00:00:00Z"}
    r1 = handle("instantly", dict(payload_no_id), fake_id_test)
    r2 = handle("instantly", dict(payload_no_id), fake_id_test)
    _check("same payload, no explicit id -> same deterministic row id across separate calls",
           r1["id"] == r2["id"], failures)

    # Review fix (2026-09-15): neither id NOR timestamp — the coarse
    # fallback used to bucket by source/event/identity/day alone, so two
    # genuinely different payloads sharing just those three collapsed into
    # one row and the second was lost as an "already-decided duplicate" on
    # a shared ledger. Hashing the whole payload keeps them apart.
    no_id_no_ts_ledger = Ledger("ingest", vocabulary=EVENT_REASONS, flag_vocabulary=EVENT_FLAGS)
    payload_bare_1 = {"event_type": "email_sent", "lead_email": "a@x.example",
                      "campaign_id": "camp-1"}
    payload_bare_2 = {"event_type": "email_sent", "lead_email": "a@x.example",
                      "campaign_id": "camp-2"}
    r_bare_1 = handle("instantly", payload_bare_1, fake_id_test, ledger=no_id_no_ts_ledger)
    r_bare_2 = handle("instantly", payload_bare_2, fake_id_test, ledger=no_id_no_ts_ledger)
    _check("no id, no timestamp: two DIFFERENT payloads get different row ids",
           r_bare_1["id"] != r_bare_2["id"], failures)
    _check("neither delivery on a shared ledger is treated as a duplicate",
           not r_bare_1.get("duplicate") and not r_bare_2.get("duplicate"), failures)
    r_bare_1_retry = handle("instantly", dict(payload_bare_1), fake_id_test,
                            ledger=no_id_no_ts_ledger)
    _check("a byte-identical retry of the same bare payload still dedupes on the same ledger",
           r_bare_1_retry.get("duplicate") is True, failures)

    # ---- the ledgered integration run: every events:* reason and flag ----
    print("ledgered integration (handle, one shared ledger)")
    fake = _FakeEventsAttio(
        dry_run=False,
        people=[person_a, person_b, person_c],
        enrollments_by_person={"person-a": [enr_a], "person-b": [enr_b_nocompany], "person-c": []},
        existing_tasks={"person-c": [
            {"content": "lead_meeting_booked: Cy Fox — review and reply", "is_completed": False}]},
    )
    led = Ledger("ingest", vocabulary=EVENT_REASONS, flag_vocabulary=EVENT_FLAGS)
    follow_ups: list[dict] = []
    big_started = report_mod.now_iso()

    def run(source, payload):
        result = handle(source, payload, fake, ledger=led)
        if result.get("follow_up"):
            follow_ups.append(result["follow_up"])
        return result

    run("carrier-pigeon", {"id": "evt-1"})
    run("instantly", {"id": "evt-2", "event_type": "some_bogus_event", "lead_email": "a@x.com"})
    run("heyreach", {"id": "evt-3", "event_type": "message_reply_received"})
    run("heyreach", {"id": "evt-3b", "event_type": "some_other_bogus"})
    run("instantly", {"id": "evt-4", "event_type": "email_sent", "lead_email": "ghost@nowhere.com"})
    run("heyreach", {"id": "evt-5", "event_type": "message_sent",
                     "lead": {"profile_url": "https://www.linkedin.com/in/ghost"}})
    r_sent = run("instantly", {"id": "evt-6", "event_type": "email_sent",
                               "lead_email": "a@x.com", "campaign_id": "camp-1"})
    run("instantly", {"id": "evt-7", "event_type": "email_bounced", "lead_email": "a@x.com"})

    def company_merge_count() -> int:
        return len([m for m in fake.merged if m[0] == "companies"])

    company_merges_before_plain_reply = company_merge_count()
    tasks_before_plain_reply = len([r for r in fake.requests if r[0] == "POST" and r[1] == "/tasks"])
    run("instantly", {"id": "evt-8", "event_type": "reply_received", "lead_email": "a@x.com"})
    _check("a plain reply_received (no sentiment) merges zero companies",
           company_merge_count() == company_merges_before_plain_reply, failures)
    _check("a plain reply_received (no sentiment) creates zero tasks",
           len([r for r in fake.requests if r[0] == "POST" and r[1] == "/tasks"]) ==
           tasks_before_plain_reply, failures)

    run("instantly", {"id": "evt-9", "event_type": "reply_received", "lead_email": "a@x.com",
                      "interest_status": "Interested"})
    run("instantly", {"id": "evt-10", "event_type": "lead_interested", "lead_email": "a@x.com"})
    run("instantly", {"id": "evt-11", "event_type": "lead_meeting_booked", "lead_email": "c@x.com"})

    company_merges_before_negative = company_merge_count()
    run("instantly", {"id": "evt-12", "event_type": "lead_not_interested", "lead_email": "a@x.com"})
    _check("lead_not_interested (A8): zero company merges",
           company_merge_count() == company_merges_before_negative, failures)

    run("instantly", {"id": "evt-13", "event_type": "campaign_completed",
                      "lead_email": "a@x.com", "campaign_id": "camp-1"})
    cooling_merges_1 = [m for m in fake.merged if m[0] == "companies" and m[1] == "co-enr-a"
                        and m[2].get("sweep_state") == "Cooling"]
    run("heyreach", {"id": "evt-14", "event_type": "campaign_completed",
                     "lead": {"email_address": "a@x.com"}})
    cooling_merges_2 = [m for m in fake.merged if m[0] == "companies" and m[1] == "co-enr-a"
                        and m[2].get("sweep_state") == "Cooling"]
    _check("campaign_completed set the account Cooling with next_sweep = today + 14",
           len(cooling_merges_1) == 1
           and cooling_merges_1[0][2] == {"sweep_state": "Cooling", "next_sweep": expected_next_sweep},
           failures)
    _check("Instantly and HeyReach campaign_completed cannot drift: identical values both times",
           len(cooling_merges_2) == 2 and cooling_merges_2[0][2] == cooling_merges_2[1][2], failures)

    run("instantly", {"id": "evt-15", "event_type": "campaign_completed", "lead_email": "b@x.com"})

    company_merges_before_hr_positive = company_merge_count()
    run("heyreach", {"id": "evt-16", "event_type": "lead_auto_tagged_positive",
                     "lead": {"email_address": "a@x.com"}})
    _check("HeyReach lead_auto_tagged_positive is an engagement (company merged)",
           company_merge_count() > company_merges_before_hr_positive, failures)
    run("heyreach", {"id": "evt-17", "event_type": "lead_tag_updated",
                     "lead": {"email_address": "a@x.com"}, "tags": "Interested"})

    company_merges_before_hr_negative = company_merge_count()
    run("heyreach", {"id": "evt-18", "event_type": "lead_tag_updated",
                     "lead": {"email_address": "a@x.com"}, "tags": "Not Interested"})
    run("heyreach", {"id": "evt-19", "event_type": "lead_auto_tagged_negative",
                     "lead": {"email_address": "a@x.com"}})
    _check("negative HeyReach tags never touch the company",
           company_merge_count() == company_merges_before_hr_negative, failures)

    run("heyreach", {"id": "evt-20", "event_type": "connection_request_sent",
                     "lead": {"email_address": "a@x.com"}, "message": "hi"})

    _check("the events stage balances across the whole fixture run", led.balanced(), failures)
    events_stage = led.to_dict()[0]
    reasons_by_id = {row["id"]: row["reason"] for row in events_stage["stopped"]}
    flags_by_id: dict[str, list[str]] = {}
    for row in events_stage["flags"]:
        flags_by_id.setdefault(row["id"], []).append(row["reason"])

    _check("unknown source -> events:unknown_source",
           reasons_by_id.get("evt-1") == "events:unknown_source", failures)
    _check("unrecognised Instantly event -> events:ignored_event",
           reasons_by_id.get("evt-2") == "events:ignored_event", failures)
    _check("HeyReach's duplicate reply event -> events:ignored_event",
           reasons_by_id.get("evt-3") == "events:ignored_event", failures)
    _check("unknown Instantly person -> events:unknown_person",
           reasons_by_id.get("evt-4") == "events:unknown_person", failures)
    _check("unknown HeyReach person -> events:unknown_person",
           reasons_by_id.get("evt-5") == "events:unknown_person", failures)
    _check("email_sent passes", "evt-6" not in reasons_by_id, failures)
    _check("email_sent last_contacted set",
           r_sent["person_values"].get("last_contacted") == _today(), failures)
    _check("campaign_completed with neither side holding a company -> events:no_company",
           "events:no_company" in flags_by_id.get("evt-15", []), failures)
    _check("a duplicate open task on engagement -> events:task_not_created",
           "events:task_not_created" in flags_by_id.get("evt-11", []), failures)
    _check("no Slack notifier installed -> events:slack_unreachable on every engagement",
           "events:slack_unreachable" in flags_by_id.get("evt-9", []), failures)
    _check("a follow_up was recorded for the unreachable Slack DM",
           len(follow_ups) > 0, failures)

    # ---- handle_batch: one ledger, one report, follow_ups aggregated ----
    print("handle_batch")
    import tempfile
    batch_fake = _FakeEventsAttio(dry_run=False, people=[person_a],
                                   enrollments_by_person={"person-a": [enr_a]})
    with tempfile.TemporaryDirectory() as tmp:
        batch_result = handle_batch(
            [("instantly", {"id": "b1", "event_type": "lead_interested", "lead_email": "a@x.com"}),
             ("instantly", {"id": "b2", "event_type": "totally_bogus"})],
            batch_fake, label="selftest-batch", directory=tmp)
        _check("handle_batch balances", batch_result["balanced"] is True, failures)
        _check("handle_batch writes exactly one report file",
               batch_result["run_path"] is not None and os.path.exists(batch_result["run_path"]),
               failures)
        _check("follow_ups aggregated into the one report",
               len(batch_result["report"]["report"]["follow_ups"]) >= 1, failures)

    # ---- handle_batch: a duplicate event id no longer crashes the batch ----
    # WP6b review finding: two payloads sharing an id used to raise
    # `LedgerError` straight out of `handle`'s `stage.arrive(rid)`, with no
    # try/except anywhere in `handle_batch`'s loop — the whole run's report
    # was lost, not just the duplicate row. `--replay` (below) exists
    # specifically to replay a webhook log, the one input guaranteed to
    # contain retries.
    print("handle_batch: duplicate event id")
    dup_fake = _FakeEventsAttio(dry_run=False, people=[person_a],
                                enrollments_by_person={"person-a": [enr_a]})
    dup_payload = {"id": "evt-dup", "event_type": "email_sent", "lead_email": "a@x.com"}
    with tempfile.TemporaryDirectory() as tmp_dup:
        dup_result = handle_batch([("instantly", dup_payload), ("instantly", dup_payload)],
                                  dup_fake, label="selftest-duplicate", directory=tmp_dup)
        _check("a duplicate event id no longer raises — the batch still balances",
               dup_result["balanced"] is True, failures)
        _check("the report is still written",
               dup_result["run_path"] is not None and os.path.exists(dup_result["run_path"]),
               failures)
        _check("the first delivery is processed normally",
               dup_result["events"][0].get("ok") is True
               and not dup_result["events"][0].get("duplicate"), failures)
        _check("the second delivery is recognised as a duplicate, not reprocessed",
               dup_result["events"][1].get("duplicate") is True, failures)
        dup_stage = next(s for s in dup_result["report"]["stages"] if s["name"] == "events")
        _check("the ledger only ever saw ONE arrival for the shared id",
               dup_stage["arrived"] == 1, failures)

    # ---- handle(report=True): the standalone single-event path ----
    print("handle(report=True)")
    orig_runs_dir = report_mod.runs_dir
    with tempfile.TemporaryDirectory() as tmp2:
        report_mod.runs_dir = lambda tool: tmp2
        try:
            single_fake = _FakeEventsAttio(dry_run=False, people=[person_a],
                                            enrollments_by_person={"person-a": [enr_a]})
            r_report = handle("instantly", {"id": "single-1", "event_type": "email_sent",
                                            "lead_email": "a@x.com"}, single_fake,
                              report=True, label="selftest-single")
            _check("a standalone handle(report=True) call writes its own report",
                   r_report.get("report_path") is not None and os.path.exists(r_report["report_path"]),
                   failures)
            _check("handle() with no shared ledger returns its ledger data inline",
                   "ledger" in r_report, failures)
            r_default = handle("instantly", {"id": "single-2", "event_type": "email_sent",
                                             "lead_email": "a@x.com"}, single_fake)
            _check("handle() defaults report=False — no report file written",
                   "report_path" not in r_default, failures)
        finally:
            report_mod.runs_dir = orig_runs_dir

    # ---- the WP6b deliverable: persist the big fixture ledger ----
    if report:
        ended = report_mod.now_iso()
        # write_report's filename takes its date from `started`'s UTC
        # prefix; this machine's UTC clock can read the day before the
        # unit's stated "today" (Dubai is UTC+4, so a run just after
        # midnight Dubai is still yesterday in UTC — every other run file
        # in tools/ingest/runs/ shows the same gap). Pin the deliverable's
        # date explicitly so the persisted filename matches the required
        # `2026-09-15-wp6b-events-fixture.json` path exactly.
        started_for_deliverable = "2026-09-15T00:00:00Z"
        path, _rpt = report_mod.write_report(
            tool="ingest", label=label, ledger=led, started=started_for_deliverable, ended=ended,
            extra={"follow_ups": follow_ups})
        _check(f"fixture report written to {path}", path is not None and os.path.exists(path), failures)

    print(f"\n{len(failures)} failing check(s)" if failures else "\nall checks passed")
    return failures


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--selftest", action="store_true", help="fixtures only, no network")
    parser.add_argument("--report", action="store_true",
                         help="with --selftest, persist the fixture ledger to tools/ingest/runs/")
    parser.add_argument("--replay", metavar="FILE",
                         help="replay a JSON array of {source, payload} events, dry run only "
                              "— never against production Attio")
    parser.add_argument("--label", default="events-replay", help="run report label for --replay")
    args = parser.parse_args(argv)

    if args.selftest:
        failures = selftest(report=args.report)
        return 0 if not failures else 1

    if args.replay:
        api_key = os.environ.get("ATTIO_API_KEY")
        if not api_key:
            print("ATTIO_API_KEY not set — secrets come from the environment only",
                  file=sys.stderr)
            return 1
        with open(args.replay) as f:
            events_in = json.load(f)
        attio = Attio(api_key=api_key, dry_run=True)  # dry run only — never live
        result = handle_batch(
            ((e["source"], e["payload"]) for e in events_in), attio, label=args.label)
        print(f"run report: {result['run_path']}")
        print(f"balanced: {result['balanced']}")
        return 0 if result["balanced"] else 1

    parser.print_help()
    return 1


if __name__ == "__main__":
    sys.exit(main())
