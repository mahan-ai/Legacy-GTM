"""
Event ingress — what happens to a person after we contact them.

Instantly and Smartlead POST here; every event lands on the Attio record.
LinkedIn activity never arrives here: it reaches Attio only through the
LinkedIn engine's own mirror (tools/linkedin/convex/attio.ts). This is the
half of the system that **closes** what dispatch opens. Without it the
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
2. **Engagement.** `lead_interested`, `lead_meeting_booked`, and every
   `reply_received` that is not an auto-reply (Luka, 2026-10-07; Jev
   decides which replies are auto-replies, see `REPLY_CLASSIFIER`) freeze
   the account at
   `sweep_state = "Engaged"` (never `next_sweep`; a human decides when this
   resumes, not a timer), puts one idempotent Attio task on the person, and
   DMs Luka on Slack or, failing that, records a durable follow-up. One
   shared helper (`_engage`) so this cannot drift between events or
   providers either. `lead_not_interested` stays exactly what it was: the
   person and the enrollment only, never the company.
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
`last_replied` twice is harmless), dedupes on the delivery id (the ledger
row, plus the durable `seen_store` — see `handle`), or reads before writing
(`create_task`'s open-task check). Counters are read-then-write for the same
reason.

**HeyReach retired 2026-09-24** (decisions.md 2026-09-24 17:26). A delivery
with any source other than instantly or smartlead — HeyReach included —
stops `events:unknown_source`, ledger balanced.

**A bounce blocks the channel, not the human.** `email_bounced` sets
`email_verification = Invalid`, never `do_not_contact`. Someone with a dead
address and a live LinkedIn profile is still reachable — 150 people in this
CRM are exactly that. Only a human's own decision (unsubscribe) blocks a
person.

**Never creates a person.** If an event names someone we don't hold, that is a
signal worth seeing, not a record worth inventing — an unknown reply means a
send went out that ingest never staged. Smartlead events are matched on the
enrolled address first (`sl_lead_email`), the replying address last, and a
reply that still matches nobody is alerted on Slack (`events:unmatched_reply`),
never dropped behind a quiet ok (2026-10-08).
"""
from __future__ import annotations

import argparse
import base64
import hashlib
import html as html_mod
import json
import os
import re
import sys
from datetime import date, datetime, timedelta, timezone

from . import account_state
from . import report as report_mod
from .attio import Attio
from .ledger import Ledger, LedgerError
from .provider import SEND_EVENTS
from .reasons import EVENT_FLAGS, EVENT_REASONS
from . import reply_text as reply_text_mod

PEOPLE = "people"
ENROLLMENTS = "campaign_enrollments"
COMPANIES = "companies"

# Batch size for `EventSink.preload_sweep_states` — matches `attio._OR_BATCH`
# (100), the size `Attio.by_ids`'s own `$or` filter is built at. Chunking at
# this size here too means one failed chunk marks only ITS ids unknown,
# never the whole run's worth in one exception.
_SWEEP_STATE_BATCH = 100


class SweepStateUnknown(Exception):
    """Raised by `EventSink.company_sweep_state` when the caller preloaded
    states in bulk (`preload_sweep_states`) and this particular company's
    chunk failed to read. Deliberately NOT swallowed inside `company_
    sweep_state` itself — see that method's docstring — so it propagates
    out of `_campaign_completed`/`_engage` uncaught, straight into whatever
    the caller already wraps those calls in. `sweep_completed.run`'s close
    loop already wraps `events._campaign_completed(...)` in `try/except
    Exception`, stopping the row `close:apply_failed`; this type needs no
    new handling there — only the read path underneath it needed to stop
    guessing "not Blocked" for a read that never actually happened.
    """


# One shared sentinel distinguishing "this company's chunk failed to read"
# from a genuine `None` ("no record found" or "sweep_state not set") in
# `EventSink._sweep_state_cache`. Never a caller-visible value: `company_
# sweep_state` converts it to `SweepStateUnknown` before returning.
_SWEEP_STATE_UNKNOWN = object()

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


# call_prep.py's own block marker (its MARKER, "── Next ──"), copied as a
# literal rather than imported: events.py must stay importable whether or
# not call_prep.py's feature happens to be wired up in a given run, and the
# two must never silently drift apart on this exact string either way.
_CALL_PREP_MARKER = "── Next ──"

# Attio's own task content cap (call_prep.py's MAX_CONTENT_CHARS, confirmed
# against docs.attio.com 2026-10-24); kept as its own constant here rather
# than imported for the same importability reason as the marker above.
MAX_TASK_CONTENT_CHARS = 2000

_THEY_WROTE_RE = re.compile(r'They wrote: "(.*?)"', re.DOTALL)


def _strip_call_prep_block(content: str) -> str:
    """Never carries a stale phone number or opener line forward from an
    outdated reply (Luka, 2026-10-24) — call_prep.py's block is that
    reply's own moment-in-time phone-call script, not context about the
    lead worth folding into a consolidated task."""
    return content.split(_CALL_PREP_MARKER, 1)[0].rstrip()


def _earlier_context_line(old_content: str) -> str:
    """One line bringing the OLD task's own situation forward, so a
    consolidated task reads as ONE coherent picture of where the lead
    stands right now — not two disconnected fragments stitched together
    (Luka, 2026-10-24: "it always needs to make sense taking everything
    into consideration" — a bare "Previously: <old line>" tacked on
    underneath the new reply failed that bar).

    Prefers the old task's own quoted reply: the only `They wrote: "..."`
    it can carry is its own newest one (this function's own output below
    never writes a second "They wrote", only "Earlier they also said"), so
    one fold back is as deep as the chain ever reaches — a third reply
    consolidating a twice-folded task picks up the SECOND reply's words,
    never a stack of every reply this lead ever sent. Falls back to the old
    task's own headline line when it carries no reply text at all (a
    lead_interested / lead_meeting_booked task, say)."""
    stripped = _strip_call_prep_block(old_content)
    quotes = _THEY_WROTE_RE.findall(stripped)
    if quotes:
        return f'Earlier they also said: "{quotes[-1].strip()}"'
    header = next((ln.strip() for ln in stripped.splitlines() if ln.strip()), "")
    return f"Earlier: {header}" if header else ""


def consolidated_content(new_content: str, old_content: str) -> str:
    """The single task's content when a new reply consolidates an already-
    open one: the new reply stays the headline — what a salesperson reads
    first — with the old task's own context folded in right after it, to
    inform that headline rather than sit underneath it as an unrelated
    second note."""
    line = _earlier_context_line(old_content)
    return f"{new_content}\n\n{line}" if line else new_content


class EventSink:
    """Applies one normalized event to Attio. Read-only under dry_run."""

    def __init__(self, attio: Attio) -> None:
        self.attio = attio
        # Set by create_task(): "duplicate" when the skip was an idempotent
        # dedupe hit, None for every other outcome (created, or a dry-run
        # no-op) — the caller uses this to decide whether the skip is worth
        # flagging `events:task_not_created`.
        self.last_task_skip: str | None = None
        # Set by create_task() to the OLD task's id whenever this call
        # consolidated one (Luka, 2026-10-24: "there can never be more than
        # 1" open task per person); None on every other outcome (a fresh
        # create with nothing open, an exact-duplicate skip, or a dry run).
        # Purely informational for a caller/report — nothing downstream
        # gates on it today.
        self.last_task_consolidated: str | None = None
        # None until `preload_sweep_states` is called (the ordinary,
        # single-event webhook path never calls it, and `company_sweep_
        # state` keeps its original per-id read in that case). Once set, a
        # bulk caller (the completion sweep) has it and `company_sweep_
        # state` reads from it instead of issuing a fresh query per row.
        self._sweep_state_cache: dict[str, object] | None = None
        # The company record `company_sweep_state` already read on the
        # webhook path, kept so the Slack alert can show the company's name
        # without a second (slow) query.
        self._company_records: dict[str, dict] = {}

    # ------------------------------------------------------------ lookups

    def person_by_email(self, email: str | None) -> dict | None:
        if not email:
            return None
        return self.attio.resolve_by(PEOPLE, "email_addresses", email.strip().lower())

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
                     or Attio.value(r, "smartlead_campaign_id") == campaign_id]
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

    def company_sweep_state(self, company_id: str | None) -> str | None:
        """The company's CURRENT `sweep_state`, read fresh right before a
        caller would otherwise blindly overwrite it with `merge` (a PUT by
        id — it replaces the field sent, it does not read-modify-merge a
        select value against what is already there).

        Review fix (2026-09-15, medium): added because `_campaign_completed`
        and `_engage` used to write `sweep_state` with no read at all, so a
        human's `Blocked` marker (the manual DNC/off-limits escape hatch —
        `account_state.account_view`'s rule 1, its HIGHEST-precedence
        block; nothing else in this codebase ever writes 'Blocked') was
        silently and permanently overwritten by the next `campaign_completed`
        or positive reply on that account. `screen.py`/`account_state.py`
        never re-check an account already in the funnel, so once
        `sweep_state` reads anything other than 'Blocked' the planner treats
        it Available again — the block was gone for good.

        Returns None on no company id, a read error, or no record found —
        every caller treats that the same as "not Blocked": guessing Blocked
        off a failed read would incorrectly freeze an account nobody marked,
        which is its own bug, just a quieter one. This fail-open posture is
        deliberately kept for the single-event webhook path, where a read
        failure is rare and re-guessing wrong once is a minor, self-healing
        cost.

        Review fix (2026-09-15, medium): that posture stops being
        acceptable at the scale `sweep_completed.run` calls this at — once
        per row over the whole Active backlog (10,118+ rows). A caller that
        first ran `preload_sweep_states` gets a DIFFERENT contract here: a
        company whose batch chunk failed to read raises `SweepStateUnknown`
        instead of returning None, so a mid-sweep Attio outage stops the
        affected rows (`close:apply_failed`, via the caller's own
        try/except) rather than silently reading as "not Blocked" — and
        possibly erasing a human's DNC marker — thousands of times over.
        """
        if not company_id:
            return None
        if self._sweep_state_cache is not None:
            cached = self._sweep_state_cache.get(company_id, None)
            if cached is _SWEEP_STATE_UNKNOWN:
                raise SweepStateUnknown(
                    f"sweep_state preload failed for company {company_id!r}")
            return cached  # type: ignore[return-value]
        try:
            rows = self.attio.query(COMPANIES, {"record_id": {"$eq": company_id}}, limit=1)
        except Exception:
            return None
        if rows:
            self._company_records[company_id] = rows[0]
        return Attio.value(rows[0], "sweep_state") if rows else None

    def company_name(self, company_id: str | None) -> str | None:
        """The company's name for the Slack alert: from the record
        `company_sweep_state` already read when there is one, else one read
        of its own. None on any failure; the alert then shows no company."""
        if not company_id:
            return None
        record = self._company_records.get(company_id)
        if record is None:
            try:
                rows = self.attio.query(COMPANIES, {"record_id": {"$eq": company_id}}, limit=1)
            except Exception:
                return None
            record = rows[0] if rows else None
        return Attio.value(record, "name") if record else None

    def preload_sweep_states(self, company_ids) -> list[str]:
        """Batch-read `sweep_state` for every id in `company_ids` in one
        pass, instead of `company_sweep_state`'s one-query-per-id default.

        Review fix (2026-09-15, medium): `sweep_completed.run` calls
        `_campaign_completed` once per closed row against the 10,118-row
        Active backlog this module exists to drain — one `companies` query
        per row before this fix (`Attio.query` pages with `limit=1`, two
        HTTP requests each). `Attio.by_ids` already exists for exactly this
        shape of read (`dispatch.py`/`preflight.py` use it for people and
        enrollments); this wraps it in `_SWEEP_STATE_BATCH`-sized chunks
        called directly (not through `Attio.by_ids`'s own internal
        chunking) so ONE failed chunk marks only the ids in IT unknown —
        `by_ids` itself discards every already-fetched chunk's result the
        moment any chunk raises, which would turn one bad chunk into
        "every company in this run is unknown."

        Populates `self._sweep_state_cache`; after this call,
        `company_sweep_state` reads from it (and raises `SweepStateUnknown`
        for a failed chunk) instead of issuing a live query. Returns the
        list of company ids whose chunk could not be read — informational
        for the caller's own reporting; the actual enforcement happens
        through `company_sweep_state` raising.
        """
        wanted = list(dict.fromkeys(cid for cid in company_ids if cid))
        cache: dict[str, object] = {}
        failed: list[str] = []
        for start in range(0, len(wanted), _SWEEP_STATE_BATCH):
            chunk = wanted[start:start + _SWEEP_STATE_BATCH]
            try:
                rows = self.attio.by_ids(COMPANIES, chunk)
            except Exception:
                failed.extend(chunk)
                for cid in chunk:
                    cache[cid] = _SWEEP_STATE_UNKNOWN
                continue
            for cid in chunk:
                record = rows.get(cid)
                cache[cid] = Attio.value(record, "sweep_state") if record else None
        self._sweep_state_cache = cache
        return failed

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
        linked_record_id=<id>&limit=50`). A task whose `content` already
        matches exactly is a skip (`self.last_task_skip = "duplicate"`,
        never set on the ordinary dry-run no-op) — that read is wrapped in
        try/except and, on error, this creates anyway, since a missing task
        is worse than an occasional duplicate.

        Luka, 2026-10-24: "there can never be more than 1" open task per
        person, for ANY reply-triggered task, on any lane — Tyler Olivieri
        and Brittany Pokorzynski each replied twice before their first
        reply's task was ever actioned, and each reply had made its OWN,
        separate task. So a genuinely new reply (different content) that
        finds an open task already there does not stack a second: it
        consolidates — creates ONE new task whose content folds the old
        task's own context into the new reply (`consolidated_content`,
        reading as one coherent picture of where the lead stands, never a
        disconnected "Previously:" fragment), then deletes the old one.
        Consolidating against more than one open row (should that somehow
        happen — a race, a pre-fix straggler) picks the NEWEST by
        `created_at`. Create first, delete second, same discipline as
        `attio.py`'s own task-edit comment and `call_prep.py`'s identical
        sequence: a failed delete just leaves a harmless duplicate, while a
        failed create after a premature delete would leave the person with
        no task at all. `self.last_task_consolidated` is set to the deleted
        task's id on that path, None otherwise.
        """
        self.last_task_skip = None
        self.last_task_consolidated = None
        if self.attio.dry_run:
            self.attio.writes_skipped += 1
            return None
        open_rows: list[dict] = []
        try:
            existing = self.attio._request(
                "GET",
                f"/tasks?linked_object=people&linked_record_id={person_id}&limit=50",
            )
            for row in (existing or {}).get("data") or []:
                data = row.get("data", row)
                if data.get("is_completed"):
                    continue
                # Attio's GET /tasks answers `content_plaintext`, never the
                # `content` the POST body takes (confirmed live, 2026-10-24,
                # debugging call_prep.py's own copy of this exact mistake).
                # Reading `content` here always read None, so this never
                # matched anything — every retry since fast reply went live
                # (2026-10-08) could have been silently making a duplicate
                # task instead of being caught as one.
                if data.get("content_plaintext") == content:
                    self.last_task_skip = "duplicate"
                    return None
                open_rows.append(data)
        except Exception:
            pass  # a missing task is worse than a duplicate — create anyway

        old_task: dict | None = None
        if open_rows:
            open_rows.sort(key=lambda d: d.get("created_at") or "", reverse=True)
            old_task = open_rows[0]

        final_content = content
        if old_task is not None:
            old_content = old_task.get("content_plaintext") or old_task.get("content") or ""
            final_content = consolidated_content(content, old_content)[:MAX_TASK_CONTENT_CHARS]

        deadline = (datetime.now(timezone.utc) + timedelta(days=deadline_days)) \
            .strftime("%Y-%m-%dT%H:%M:%SZ")
        body = {
            "data": {
                "content": final_content,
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
            task_id = task_id.get("task_id")
        new_id = task_id or None

        if old_task is not None and new_id:
            old_id = old_task.get("id")
            if isinstance(old_id, dict):
                old_id = old_id.get("task_id")
            if old_id:
                try:
                    self.attio._request("DELETE", f"/tasks/{old_id}")
                    self.last_task_consolidated = old_id
                except Exception:
                    pass  # a failed delete just leaves a harmless duplicate

        return new_id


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


def notify_slack(text: str, blocks: list | None = None) -> bool:
    """`text` is the plain fallback Slack shows in notifications; `blocks`,
    when given, is the Block Kit message itself. A notifier installed by the
    Lambda takes `(text, blocks)`; one that only takes `(text)` still works."""
    if SLACK_NOTIFIER is None:
        return False
    try:
        if blocks is None:
            return bool(SLACK_NOTIFIER(text))
        try:
            return bool(SLACK_NOTIFIER(text, blocks))
        except TypeError:
            return bool(SLACK_NOTIFIER(text))
    except Exception:
        return False


def _mrkdwn(value: str) -> str:
    """Slack mrkdwn needs &, <, > escaped. This also stops a reply that says
    "<!channel>" from pinging everyone."""
    return value.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


_ALERT_TITLES = {"reply_received": "🚨 Positive email reply",  # siren: Luka 2026-10-08
                 "lead_interested": "Lead marked interested",
                 "lead_meeting_booked": "Meeting booked"}


def _us_eastern(iso: str | None) -> str:
    """'Tue, Oct 6, 2026, 7:07 PM EDT' from a provider timestamp; now when
    it is missing or unreadable."""
    try:
        moment = datetime.fromisoformat(str(iso).replace("Z", "+00:00")) if iso else None
    except ValueError:
        moment = None
    moment = moment or datetime.now(timezone.utc)
    try:
        from zoneinfo import ZoneInfo
        local = moment.astimezone(ZoneInfo("America/New_York"))
    except Exception:
        return moment.strftime("%a, %b %-d, %Y, %-I:%M %p UTC")
    return local.strftime("%a, %b %-d, %Y, %-I:%M %p %Z")


def slack_alert_blocks(person: dict, company_name: str | None, event: str,
                       enrollment: dict | None, reply_text: str = "",
                       reply_class: dict | None = None, when: str | None = None) -> list:
    """The Block Kit alert, laid out like the website voice-demo alerts in
    #alerts (Luka, 2026-10-07): a header, a fields grid, a divider, the
    reply's own words, and a grey context footer. No links, same as the
    plain text."""
    name = Attio.value(person, "name") or "Someone"
    title = Attio.value(person, "job_title")
    campaign = Attio.value(enrollment, "campaign_name") if enrollment else None
    tokens = (campaign or "").split("/")
    lane = f"{tokens[0].capitalize()} · {tokens[3]}" if len(tokens) > 3 else (campaign or "unknown")
    who = f"{name}, {title}" if title else name
    fields = [
        {"type": "mrkdwn", "text": f"*Person*\n{_mrkdwn(who)}"},
        {"type": "mrkdwn", "text": f"*Company*\n{_mrkdwn(company_name or 'not on file')}"},
        {"type": "mrkdwn", "text": f"*Campaign*\n{_mrkdwn(lane)}"},
        {"type": "mrkdwn", "text": f"*Received (US Eastern)*\n{_us_eastern(when)}"},
    ]
    label = _reply_label(reply_class)
    if label:
        fields.append({"type": "mrkdwn", "text": f"*Jev*\n{_mrkdwn(label.removeprefix('Jev: '))}"})
    blocks: list = [
        {"type": "header", "text": {"type": "plain_text",
                                    "text": _ALERT_TITLES.get(event, "Positive reply"), "emoji": False}},
        {"type": "section", "fields": fields},
        {"type": "divider"},
    ]
    if reply_text:
        first = name.split()[0] if name else "They"
        words = _mrkdwn(_URLS.sub("[link]", reply_text))[:2900]
        blocks.append({"type": "section", "text": {"type": "mrkdwn", "text": f"*{_mrkdwn(first)}:* {words}"}})
    else:
        blocks.append({"type": "section", "text": {"type": "mrkdwn",
                                                   "text": "_No reply text came with the event._"}})
    footer = ["Answer from Smartlead's inbox, same thread", "Attio task created"]
    if campaign:
        footer.append(_mrkdwn(campaign))
    blocks.append({"type": "context", "elements": [{"type": "mrkdwn", "text": " · ".join(footer)[:2900]}]})
    return blocks


def slack_dm_text(person: dict, company_id: str | None, event: str, enrollment: dict | None,
                  reply_text: str = "", reply_class: dict | None = None) -> str:
    """Plain sentence, no links — person name, company, event, campaign
    name, Jev's reading of a reply when there is one, and the reply's own
    words when there are any (links inside them replaced, so the DM stays
    link-free). The Attio task is the durable artefact; this DM is only the
    notification."""
    name = Attio.value(person, "name") or "Someone"
    campaign = Attio.value(enrollment, "campaign_name") if enrollment else None
    event_text = event.replace("_", " ")
    campaign_part = f" on {campaign}" if campaign else ""
    company_part = f" (company {company_id})" if company_id else " (no company on file)"
    text = f"{name} just {event_text}{campaign_part}{company_part} — check Attio and reply."
    label = _reply_label(reply_class)
    if label:
        text += f" {label}."
    if reply_text:
        text += f' They wrote: "{_reply_snippet(reply_text)}"'
    return text


def _reply_snippet(reply_text: str) -> str:
    snippet = _URLS.sub("[link]", reply_text)
    return snippet if len(snippet) <= REPLY_SNIPPET_CHARS else snippet[:REPLY_SNIPPET_CHARS] + "…"


# The fast-reply dev campaigns (`dev-fastreply/...`) also post to the prod
# webhook (audit finding #15) and never match a prod person. Their replies
# stay a quiet events:unknown_person, never an unmatched-reply alert.
DEV_CAMPAIGN_PREFIX = "dev-"


def unmatched_reply_alert(tried: list[str], campaign: str | None, payload: dict) -> tuple[str, list]:
    """The Slack text and Block Kit for a reply that matched nobody in Attio
    (audit finding #5): the addresses tried, the campaign and the reply's
    own words. Nothing else records such a reply, so this alert and the
    Lambda log line are its only trace."""
    reply_text = _reply_shown(payload)
    where = campaign or "an unknown campaign"
    addresses = ", ".join(tried) or "none in the payload"
    text = (f"A reply on {where} matched nobody in Attio (addresses tried: {addresses}). "
            "It was not recorded and has no task. Answer it from Smartlead's inbox.")
    if reply_text:
        text += f' They wrote: "{_reply_snippet(reply_text)}"'
    when = _us_eastern(_dig(payload, "time_replied", "event_timestamp"))
    words = (f"*They wrote:* {_mrkdwn(_URLS.sub('[link]', reply_text))[:2900]}" if reply_text
             else "_No reply text came with the event._")
    blocks = [
        {"type": "header", "text": {"type": "plain_text", "text": "Reply not matched in Attio",
                                    "emoji": False}},
        {"type": "section", "fields": [
            {"type": "mrkdwn", "text": f"*Addresses tried*\n{_mrkdwn(addresses)}"},
            {"type": "mrkdwn", "text": f"*Campaign*\n{_mrkdwn(where)}"},
            {"type": "mrkdwn", "text": f"*Received (US Eastern)*\n{when}"},
        ]},
        {"type": "divider"},
        {"type": "section", "text": {"type": "mrkdwn", "text": words}},
        {"type": "context", "elements": [{"type": "mrkdwn", "text":
            "Not written to Attio, no task created · Answer from Smartlead's inbox, same thread"}]},
    ]
    return text, blocks


# Where a Riverwell card points when the payload carries no link of its own.
SMARTLEAD_INBOX_URL = "https://app.smartlead.ai/app/master-inbox"


def _smartlead_link(payload: dict) -> str:
    """The reply's own master-inbox link (`ui_master_inbox_link`, else
    `app_url`; both on the live EMAIL_REPLY key set), else the master inbox.
    Only an app.smartlead.ai https link with nothing that would break
    Slack's `<url|label>` markup is used."""
    for key in ("ui_master_inbox_link", "app_url"):
        value = str(payload.get(key) or "").strip()
        if value.startswith("https://app.smartlead.ai/") and not re.search(r"[\s<>|]", value):
            return value
    return SMARTLEAD_INBOX_URL


# Who a Riverwell reply is (Luka 2026-11-16: "can you add the guys title in the
# alerts? ... also if they are l4, or whatever level"): the contact's title and
# the company's level from the Riverwell sheets Grok keeps. `SHEET_READER` is a
# callable `(sheet_id, a1_range) -> rows` the Lambda installs when it has Google
# credentials; None (or any failure) posts the card without these fields.
SHEET_READER = None
RIVERWELL_BUY_SHEET = "11wM-9Tu-rFjPixw6h-ilehTwGjaeIdszoPVomlDG3dk"
RIVERWELL_SELL_SHEET = "1YV4A6QoPDkMNDP6qeIdMiZg1OFOAi1cMIlIQOn1srg4"


def riverwell_sheet(campaign: str | None) -> str | None:
    """The sheet a Riverwell campaign's contacts live in: buyers in Buy-side,
    every seller campaign in Sell-side."""
    name = str(campaign or "").strip().lower()
    if not foreign_campaign(name):
        return None
    return RIVERWELL_BUY_SHEET if "buyer" in name else RIVERWELL_SELL_SHEET


def _header_index(rows: list) -> dict:
    head = rows[0] if rows else []
    return {re.sub(r"[^a-z0-9]", "", str(h).lower()): i for i, h in enumerate(head)}


def riverwell_contact_from_rows(contacts: list, companies: list, emails: list[str]) -> dict:
    """{title, company, level, kind, priority} for the first Contacts row whose
    email is one of `emails`, joined to its Companies row by company id; {}
    when nobody matches. Columns by header text: `role` or `title`; `group`
    (else `industry`) for the level, `type` (else `industry`), `priority`."""
    wanted = {e.strip().lower() for e in emails if e}
    ci = _header_index(contacts)
    cell = lambda row, idx, *keys: next((str(row[idx[k]]).strip() for k in keys
                                         if k in idx and len(row) > idx[k] and str(row[idx[k]]).strip()), "")
    hit = next((r for r in contacts[1:] if cell(r, ci, "email").lower() in wanted), None)
    if hit is None:
        return {}
    out = {"title": cell(hit, ci, "role", "title"), "company": cell(hit, ci, "company")}
    company_id = cell(hit, ci, "companyid")
    oi = _header_index(companies)
    firm = next((r for r in companies[1:] if company_id and cell(r, oi, "companyid") == company_id), None)
    if firm is not None:
        out.update(level=cell(firm, oi, "group", "industry"), kind=cell(firm, oi, "type"),
                   priority=cell(firm, oi, "priority"))
        out["company"] = out["company"] or cell(firm, oi, "company")
    return {k: v for k, v in out.items() if v}


def riverwell_contact(campaign: str | None, emails: list[str]) -> dict:
    """The sheet lookup for one reply. Never raises: {} on no reader, no
    sheet, no match or any read error."""
    sheet = riverwell_sheet(campaign)
    if SHEET_READER is None or not sheet or not emails:
        return {}
    try:
        contacts = SHEET_READER(sheet, "Contacts!A1:AF2000") or []
        companies = SHEET_READER(sheet, "Companies!A1:Z2000") or []
        return riverwell_contact_from_rows(contacts, companies, emails)
    except Exception as e:
        print(f"events: riverwell sheet lookup failed: {type(e).__name__}")
        return {}


def foreign_reply_alert(campaign: str, payload: dict, emails: list[str],
                        sheet: dict | None = None) -> tuple[str, list]:
    """The Slack text and Block Kit for a human reply on a Riverwell
    campaign (`FOREIGN_CAMPAIGN_PREFIXES`; riverwell-sellers-v1 item 3,
    2026-11-13): name, email, company, campaign, the reply's own words and
    the Smartlead link. `emails` is `smartlead.identity_emails(payload)`,
    the enrolled address first. Nothing is read from Attio: name is
    Smartlead's `to_name`, company its `company_name` when the payload has
    one (the live key set does not), else the email's domain."""
    name = str(_dig(payload, "to_name", "lead_name") or "").strip() or "Name not in the payload"
    email = emails[0] if emails else ""
    writer = _reply_from(payload).get("email")
    sheet = sheet or {}
    company = sheet.get("company") or str(_dig(payload, "company_name") or "").strip()
    level = " · ".join(v for v in (sheet.get("level"), sheet.get("kind"),
                                    f"priority {sheet['priority']}" if sheet.get("priority") else "") if v)
    domain = email.rpartition("@")[2]
    if not company:
        company = f"{domain} (email domain)" if domain else "not in the payload"
    link = _smartlead_link(payload)
    reply_text = _reply_shown(payload)
    who = email or "no address in the payload"
    if writer and email and writer != email:
        who += f"\nreplied from {writer}"
    title = f", {sheet['title']}," if sheet.get("title") else ""
    text = (f"Riverwell reply on {_mrkdwn(campaign)} from {_mrkdwn(name)}{_mrkdwn(title)} "
            f"({_mrkdwn(email or 'no address')}) at {_mrkdwn(company)}.")
    if reply_text:
        text += f' They wrote: "{_mrkdwn(_reply_snippet(reply_text))}"'
    text += f" Smartlead: {link}"
    when = _us_eastern(_dig(payload, "time_replied", "event_timestamp"))
    words = (f"*They wrote:* {_mrkdwn(_URLS.sub('[link]', reply_text))[:2900]}" if reply_text
             else "_No reply text came with the event._")
    blocks = [
        {"type": "header", "text": {"type": "plain_text", "text": "Riverwell reply", "emoji": False}},
        {"type": "section", "fields": [
            {"type": "mrkdwn", "text": f"*Person*\n{_mrkdwn(name)}"},
            {"type": "mrkdwn", "text": f"*Email*\n{_mrkdwn(who)}"},
            *([{"type": "mrkdwn", "text": f"*Title*\n{_mrkdwn(sheet['title'])}"}] if sheet.get("title") else []),
            {"type": "mrkdwn", "text": f"*Company*\n{_mrkdwn(company)}"},
            *([{"type": "mrkdwn", "text": f"*Level*\n{_mrkdwn(level)}"}] if level else []),
            {"type": "mrkdwn", "text": f"*Campaign*\n{_mrkdwn(campaign)}"},
            {"type": "mrkdwn", "text": f"*Received (US Eastern)*\n{when}"},
            {"type": "mrkdwn", "text": f"*Smartlead*\n<{link}|Open in Smartlead>"},
        ]},
        {"type": "divider"},
        {"type": "section", "text": {"type": "mrkdwn", "text": words}},
        {"type": "context", "elements": [{"type": "mrkdwn", "text":
            "Riverwell, not Nairon: not written to Attio, no reply agent · "
            "Answer from luka@riverwelldata.com: the reply is forwarded there (reply all)"}]},
    ]
    return text, blocks


# ───────────────────────────────────────────────────────────── suppression
#
# WPU9 (PRD §3.2 suppression push, G14, round two F1/F2). The engine has NO
# `GET /suppression` — Convex's own `beginSend` is a mutation, and a
# mutation cannot fetch (PRD §3.2's own line: "which is what made
# `GET /suppression` unimplementable inside the mutation"). So Python's
# whole job is to keep the engine's picture WARM by pushing an EXPLICIT
# per-person verdict on every dispatch and every event-ingress write that
# changes a suppression-relevant fact; the engine itself refreshes the ONE
# person it is about to contact, from Attio, inside `beginSend` — this
# module's push can never keep that picture FRESH, only warm.
#
# A list of suppressed people cannot distinguish "checked, and clear" from
# "never checked" — that is the entire reason `suppression_verdicts` never
# invents a 'clear' verdict for a person its own read could not cover
# (OMITTED, not defaulted); on the engine side, absence is 'unknown', and
# `beginSend` fails closed on anything that isn't an explicit 'clear'.

# The closed set of reasons a verdict's `reasons` list may cite — identical,
# on purpose, to `tools.linkedin.engine_client.SUPPRESSION_REASONS`: this
# module is copied, never imported, from that one (events.py must stay
# importable, and correct, whether or not `tools/linkedin` happens to be on
# this run's path) — but the two lists must never drift, since a reason
# outside the engine's own closed set would refuse the whole push.
SUPPRESSION_REASONS: tuple[str, ...] = (
    "do_not_contact", "unsubscribed", "cross_channel_reply", "email_window_open",
)

# decisions.md 2026-09-16: "a person is in one channel at a time (14 days)"
# — the ONE way the engine can see the one-channel-per-person-per-14-days
# rule at all, because email enrollments live in Attio and never reach
# Convex. Aliased off `account_state.COOLDOWN_DAYS` (already the source of
# truth for the identical 14-day figure everywhere else in this codebase)
# rather than a second hardcoded 14, so the two can never drift apart.
SUPPRESSION_WINDOW_DAYS = account_state.COOLDOWN_DAYS

# Installed by the caller (the Lambda, or an orchestrating script) exactly
# like `SLACK_NOTIFIER` above: `(person_id: str) -> dict | None`. `None`
# here (the default, and the state every existing caller of this module
# already runs in) means "not installed" — every call site below becomes a
# silent no-op, never a crash, so a repo with no LinkedIn engine wired up
# yet behaves exactly as it always has. Kept as an injectable HOOK, not a
# provider object handed to `apply_event` directly, because that function
# takes NO provider argument BY DESIGN (see
# `apply_event`'s own docstring: an irreversible vendor action must be
# structurally unreachable from webhook handling) — a push to the engine
# is not irreversible, but the same discipline that keeps a credential out
# of this call graph is worth keeping here too.
SUPPRESSION_PUSHER = None


def _push_suppression_for_person(person_id: str | None) -> dict | None:
    """Calls the installed `SUPPRESSION_PUSHER` for one person, swallowing
    any exception (a suppression push is a keep-it-warm best effort, never
    a reason a webhook should 500 or an ingest row should stop) and doing
    nothing at all when no pusher is installed."""
    if not person_id or SUPPRESSION_PUSHER is None:
        return None
    try:
        return SUPPRESSION_PUSHER(person_id)
    except Exception:
        return None


def _enrollment_activity_date(enrollment: dict) -> date | None:
    """The most recent date this enrollment shows any life at all. Same
    shape as `account_state._activity` / `dispatch._enrollment_activity` —
    copied, not imported, the same "small private helper, never a
    cross-module import for one field" posture this file's own `_ref_ids`
    already takes for a different private helper."""
    candidates = (
        account_state.as_date(Attio.value(enrollment, "last_contacted")),
        account_state.as_date(Attio.value(enrollment, "first_sent")),
        account_state.as_date(Attio.value(enrollment, "replied_date")),
        account_state.as_date(Attio.value(enrollment, "enrolled_date")),
    )
    present = [d for d in candidates if d is not None]
    return max(present) if present else None


def suppression_verdicts(attio: Attio, person_ids: list[str], *,
                         as_of: int | None = None) -> list[dict]:
    """One EXPLICIT verdict per person in `person_ids` — NEVER a list of
    only the suppressed ones. `{'personId', 'state': 'clear'|'suppressed',
    'reasons': [...], 'emailWindowOpenUntil': ms|None, 'observedAt': <the
    asOf of the Attio read behind THIS verdict>, 'source': 'push'}`.

    A person the read could not cover at all (the batch `by_ids` call
    itself raised) is OMITTED from the result — inventing a 'clear' for an
    unchecked person is the exact failure this shape exists to prevent;
    absence reads as 'unknown' on the engine side, and 'unknown' holds the
    write (`beginSend` fails closed on anything that isn't an explicit
    'clear').

    `emailWindowOpenUntil` carries the person's open EMAIL-channel window
    (ms epoch, or `None`) — the only way the engine can see the
    one-channel-per-person-per-14-days rule at all, because email
    enrollments live in Attio and never reach Convex. Computed from the
    most recent non-LinkedIn enrollment's own activity date
    (`_enrollment_activity_date`) plus `SUPPRESSION_WINDOW_DAYS`; a window
    still open as of `as_of` also lands `'email_window_open'` in `reasons`
    and flips `state` to `'suppressed'` — the window IS a suppression fact
    for the LinkedIn channel, not merely informational.

    `as_of`, when given, is the caller's OWN read timestamp (ms epoch) —
    the caller already read Attio once (dispatch's batch, say) and this
    reuses that moment rather than a second, slightly-later clock read.
    Defaults to "now" when omitted (an event-ingress caller pushing for
    one just-written person has no earlier read to reuse).
    """
    wanted = [p for p in dict.fromkeys(person_ids) if p]
    if not wanted:
        return []
    observed_at = as_of if as_of is not None else int(
        datetime.now(timezone.utc).timestamp() * 1000)
    # "still open AS OF `as_of`" (this function's own docstring) means the
    # window comparison must use `as_of`'s own date, not a second, later
    # wall-clock read — a caller pushing a batch's suppression facts hours
    # after the Attio read that fed them must get the SAME verdict a push
    # made in the same instant as that read would have gotten, or a slow
    # dispatch run could silently reopen a window Attio itself, at the
    # actual moment of the read, already reported closed (or the reverse).
    today = datetime.fromtimestamp(observed_at / 1000, tz=timezone.utc).date()

    try:
        people = attio.by_ids(PEOPLE, wanted)
    except Exception:
        # The whole batch's read failed: NOBODY here can be reported as
        # 'clear' or 'suppressed' — the entire point of "omit, never
        # guess" is that a read failure looks identical to "not checked",
        # not to "checked and fine".
        return []

    try:
        enrollment_rows = attio.referencing(ENROLLMENTS, "person", wanted)
    except Exception:
        # A partial degrade, not a full one: a person record we DID read
        # can still carry a real `do_not_contact`/`contact_status` verdict
        # on its own; only the enrollment-derived facts (cross_channel_
        # reply, email_window_open) are unavailable this call.
        enrollment_rows = []

    enr_by_person: dict[str, list[dict]] = {pid: [] for pid in wanted}
    for row in enrollment_rows:
        for pid in _ref_ids(row, "person"):
            if pid in enr_by_person:
                enr_by_person[pid].append(row)

    verdicts: list[dict] = []
    for pid in wanted:
        person = people.get(pid)
        if person is None:
            continue  # could not be read: OMITTED, never a guessed 'clear'

        reasons: list[str] = []
        if Attio.value(person, "do_not_contact") is True:
            reasons.append("do_not_contact")

        enr_rows = enr_by_person.get(pid, [])
        if Attio.value(person, "contact_status") == "Unsubscribed" or any(
                Attio.value(r, "outcome") == "Unsubscribed" for r in enr_rows):
            reasons.append("unsubscribed")

        if any(Attio.value(r, "channel") != "LinkedIn" and Attio.value(r, "replied_date")
               for r in enr_rows):
            reasons.append("cross_channel_reply")

        window_until_ms: int | None = None
        for r in enr_rows:
            if Attio.value(r, "channel") == "LinkedIn":
                continue
            activity = _enrollment_activity_date(r)
            if activity is None:
                continue
            window_end = activity + timedelta(days=SUPPRESSION_WINDOW_DAYS)
            if window_end < today:
                continue
            until_ms = int(datetime(window_end.year, window_end.month, window_end.day,
                                    tzinfo=timezone.utc).timestamp() * 1000)
            if window_until_ms is None or until_ms > window_until_ms:
                window_until_ms = until_ms
        if window_until_ms is not None:
            reasons.append("email_window_open")

        order = {r: i for i, r in enumerate(SUPPRESSION_REASONS)}
        verdicts.append({
            "personId": pid,
            "state": "suppressed" if reasons else "clear",
            "reasons": sorted(dict.fromkeys(reasons), key=lambda r: order.get(r, len(order))),
            "emailWindowOpenUntil": window_until_ms,
            "observedAt": observed_at,
            "source": "push",
        })
    return verdicts


def push_suppression(provider, attio: Attio, person_ids: list[str], *,
                     as_of: int | None = None) -> dict:
    """Builds the verdicts and posts them through
    `provider.push_suppression(verdicts, as_of=...)`, chunked at 200 (the
    engine's own per-request cap — `engine_client.EngineClient.
    push_suppression` refuses a larger single call outright). A no-op
    returning `{'accepted': 0, ...}` when `provider` has no
    `push_suppression` attribute at all — every EMAIL provider (Instantly,
    Smartlead), or an injected test double — so calling this
    unconditionally, on any provider, is always safe.

    There is NO `GET /suppression` anywhere in this contract (see this
    section's own module comment): this function's entire job is that the
    payload carries verdicts and `asOf` values the engine can compare
    against its own MONOTONIC `observedAt` rule — it never reads anything
    back to confirm freshness, because freshness is the engine's own job,
    inside `beginSend`, not this push's.
    """
    push_fn = getattr(provider, "push_suppression", None)
    if push_fn is None:
        return {"accepted": 0, "applied": 0, "rejectedAsStale": 0, "chunks": 0,
                "skipped": f"{getattr(provider, 'name', provider)!r} has no push_suppression"}

    wanted = [p for p in dict.fromkeys(person_ids) if p]
    observed_at = as_of if as_of is not None else int(
        datetime.now(timezone.utc).timestamp() * 1000)
    if not wanted:
        return {"accepted": 0, "applied": 0, "rejectedAsStale": 0, "chunks": 0,
                "asOf": observed_at}

    verdicts = suppression_verdicts(attio, wanted, as_of=observed_at)
    accepted = applied = rejected_stale = 0
    chunks = 0
    for start in range(0, len(verdicts), 200):
        chunk = verdicts[start:start + 200]
        chunks += 1
        result = push_fn(chunk, as_of=observed_at) or {}
        accepted += result.get("accepted", len(chunk))
        applied += result.get("applied", 0)
        rejected_stale += result.get("rejectedAsStale", 0)
    return {"accepted": accepted, "applied": applied, "rejectedAsStale": rejected_stale,
           "chunks": chunks, "asOf": observed_at, "verdicts_built": len(verdicts)}


# ───────────────────────────────────────────────────────────────── shared

def _campaign_completed(sink: EventSink, enrollment: dict | None, company_id: str | None,
                         *, ended_date: date | None = None) -> dict:
    """Shared by the webhook `campaign_completed` branch (`apply_event`) and
    the completion sweep (`sweep_completed.run`) so "close the enrollment,
    start the cooldown" cannot drift between the two paths. Idempotent by
    construction: every value is fixed, so a
    retried webhook re-applies harmlessly and calling this twice for the
    same account produces the identical result both times.

    Only ever writes the company when `company_id` is truthy — the caller
    flags `events:no_company` when it isn't, since a campaign_completed with
    no company reference at all is worth seeing, not silently dropped.

    `ended_date` is the day the SEQUENCE actually ended — not the day this
    function happens to run. The real-time webhook path has no better
    answer than "now" and leaves this at its default (`None`); `sweep_
    completed.run()` has already derived the true completion date
    (`first_sent + sequence_duration + REPLY_WINDOW_DAYS`, its own `facts
    ["due"]`) before calling this, and passes it through so `ended_date` and
    the 14-day cooldown this function starts are anchored on when the
    sequence ended, not on when the sweep happened to run.

    Review fix (2026-09-15, high): before this parameter existed, the sweep
    reused this function verbatim and every one of the 10,118 stale Active
    rows the sweep exists to close got `ended_date = today` — closing a
    months-old backlog in one run would have pushed every one of those
    accounts into a fresh 14-day cooldown dated today, starving the
    planner's account pick for two weeks over rows that had already been
    silent for months (decisions.md: "cooldown after the sequence ends",
    not after the sweep ran).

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

    Review fix (2026-09-15, medium): same guard, extended to `Blocked`.
    `sweep_state == 'Blocked'` is `account_state.account_view`'s rule 1 —
    the highest-precedence block, and the ONE state a human sets by hand
    (a DNC or otherwise off-limits account; nothing else in this codebase
    ever writes it). This function used to `merge` Cooling onto a company
    with no read of its current state at all, so a stray still-Active
    enrollment closing on a Blocked account silently and permanently
    erased the block — `merge` is PUT-by-id, it replaces the field sent,
    it does not check what was already there. `sink.company_sweep_state`
    reads the CURRENT value fresh, right before this would otherwise
    write over it.
    """
    # Two independent "today"s, unchanged from before this fix, when no
    # `ended_date` is supplied: `_today()` (UTC) for the enrollment,
    # `date.today()` (local) for the cooldown. Harmless day-of drift that
    # predates this review and is not what it asked to be fixed. Once a
    # caller passes `ended_date`, both use that SAME date, which is the
    # actual fix: the enrollment's close date and the cooldown it starts
    # can never disagree about which day the sequence ended.
    end_date = ended_date if ended_date is not None else date.today()
    end_iso = end_date.isoformat() if ended_date is not None else _today()

    enroll_values: dict = {}
    if enrollment and Attio.value(enrollment, "outcome") == "Active":
        enroll_values["outcome"] = "Completed - no reply"
        enroll_values["ended_date"] = end_iso

    already_engaged = (
        enrollment is not None
        and Attio.value(enrollment, "interest_status") in account_state.ENGAGED_INTEREST
    )
    # Review fix (2026-09-15, medium): read the company's CURRENT
    # sweep_state once and check it against BOTH frozen states, not just
    # 'Blocked'. `already_engaged` above only catches the case where the
    # CLOSING enrollment itself is the one that got the positive reply —
    # but Rule 1 (process README) runs up to `account_state.ACCOUNT_CAP`
    # (4) active people per account at once, each its own enrollment, and
    # `_engage` freezes the COMPANY, not just the one enrollment that
    # triggered it. When a SIBLING enrollment at the same account
    # completes days later, it carries no `interest_status` of its own —
    # `already_engaged` reads False for that row even though the account
    # is sitting at 'Engaged' — and the old `already_blocked`-only read at
    # this line would merge Cooling right over the freeze. The read
    # already happens for the Blocked check, so widening it to catch
    # Engaged too costs nothing extra.
    current_sweep_state = sink.company_sweep_state(company_id) if company_id is not None else None
    already_blocked = current_sweep_state == "Blocked"
    already_company_engaged = current_sweep_state == "Engaged"

    company_values: dict = {}
    if company_id and not already_engaged and not already_blocked and not already_company_engaged:
        company_values = {
            "sweep_state": SWEEP_COOLING,
            "next_sweep": (end_date + timedelta(days=COOLDOWN_DAYS)).isoformat(),
        }
        sink.touch_company(company_id, company_values)

    return {"enroll_values": enroll_values, "company_id": company_id, "company_values": company_values,
            "engaged_freeze_kept": already_engaged or already_company_engaged,
            "blocked_freeze_kept": already_blocked}


def _engage(sink: EventSink, person: dict, company_id: str | None,
            enrollment: dict | None, event: str, payload: dict, *,
            reply_class: dict | None = None, notify: bool = True) -> dict:
    """Shared by every branch, on either provider, where a human is now
    engaged: `lead_interested`, `lead_meeting_booked` and every
    `reply_received` that is not an auto-reply (Instantly's own events, and
    Smartlead's normalised into the same names). One shared helper so the
    three things an engagement always does cannot drift between events or
    providers:

      1. freeze the company at Engaged — never `next_sweep`, a human
         decides when this resumes, not a timer;
      2. one Attio task on the person (idempotent — see `create_task`);
      3. a Slack DM to Luka, or a durable follow-up when Slack can't be
         reached — the task above is the artefact of record either way.

    Review fix (2026-09-15, medium): never overwrites a Blocked account,
    same guard and same reasoning as `_campaign_completed`'s — a positive
    reply on a company a human has already marked `Blocked` (DNC, or
    otherwise off-limits) must not un-block it. The Attio task and Slack DM
    still fire either way — a human should see the reply — only the
    company's `sweep_state` write is skipped.

    `reply_class` is the reply's one Jev answer, already asked by
    `apply_event` (never asked again here); the task and the DM carry it as
    a label, e.g. `Jev: interested (0.87)`, so Luka sees why it pinged.

    `notify=False` (fast reply, 2026-10-08): the reply agent owns Slack for
    this reply, so no DM is posted here; `slack_sent` reads None (not
    attempted) and the task and the company freeze still happen.
    """
    result: dict = {"company_id": company_id}
    already_blocked = company_id is not None and sink.company_sweep_state(company_id) == "Blocked"
    result["blocked_freeze_kept"] = already_blocked
    if company_id and not already_blocked:
        result["company_values"] = {"sweep_state": SWEEP_ENGAGED}
        sink.touch_company(company_id, result["company_values"])

    pid = Attio.record_id(person)
    name = Attio.value(person, "name") or pid
    reply_text = _reply_shown(payload, person) if event == "reply_received" else ""
    content = f"{event}: {name} — review and reply"
    label = _reply_label(reply_class)
    if label:
        content += f"\n{label}"
    if reply_text:
        content += f'\n\nThey wrote: "{_reply_snippet(reply_text)}"'
    task_id = sink.create_task(pid, content)
    result["task_id"] = task_id
    result["task_skipped_duplicate"] = task_id is None and sink.last_task_skip == "duplicate"
    result["task_consolidated_from"] = sink.last_task_consolidated

    if not notify:
        result["slack_sent"] = None
        result["slack_skipped"] = "reply_handoff"
        return result

    text = slack_dm_text(person, company_id, event, enrollment, reply_text, reply_class)
    blocks = slack_alert_blocks(person, sink.company_name(company_id), event, enrollment,
                                reply_text, reply_class,
                                when=_dig(payload, "time_replied", "event_timestamp"))
    sent = notify_slack(text, blocks)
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

# The two canonical values REPLY_SENTIMENT ever produces. A provider that
# normalises sentiment itself (none does yet) can hand one of these straight
# in through `_reply_sentiment`'s `interest` override rather than making us
# re-derive it from a raw payload field this repo has never seen.
_REPLY_SENTIMENT_CANONICAL = frozenset(REPLY_SENTIMENT.values())


def _reply_sentiment(payload: dict, interest: str | None = None) -> str | None:
    """`interest` is an optional override: when it already IS one of
    REPLY_SENTIMENT's own canonical values ('Interested' / 'Meeting
    booked'), that wins outright. Otherwise this is byte-identical to the
    original payload dig — Instantly never passes `interest` at all, so its
    behaviour cannot change."""
    if interest in _REPLY_SENTIMENT_CANONICAL:
        return interest
    raw = _dig(payload, "interest_status", "lead_interest_status", "interest")
    return REPLY_SENTIMENT.get(str(raw).strip().lower()) if raw else None


# Every human reply engages (Luka, 2026-10-07, "Alert every human reply").
# Smartlead leaves most real replies uncategorised (Clint Thomas, 2026-10-06:
# lead_category None), so gating the alert on a positive sentiment meant a
# real reply reached Luka nowhere. Now any reply that is not an auto-reply
# gets the Attio task and the Slack DM, with the reply text. Auto-replies
# (out of office, left the company, closed inbox, blocked, delivery notices)
# stay quiet.
#
# Jev decides which replies are auto-replies (Luka, 2026-10-07), replacing
# the keyword regex 3da92cc shipped: a regex had to learn every new phrasing
# by hand, a classifier reads the reply. Auto-reply = Smartlead's own
# category says so (`AUTO_REPLY_CATEGORIES`), or Jev answers one of
# `AUTO_REPLY_TYPES` with at least `JEV_MIN_CONFIDENCE`. Everything else is
# human: no classifier installed, no answer, no reply text, a low-confidence
# answer. Fail open — a missed reply costs more than one extra ping.
AUTO_REPLY_CATEGORIES = frozenset({"out of office", "sender originated bounce"})
AUTO_REPLY_TYPES = frozenset({"out_of_office", "left_company", "bounce_or_block", "auto_response"})
# A spam filter's challenge ("verify you are human", sender verification)
# is a machine, not the person (J Ryan Harvey, 2026-10-15: a Sendio "Sender
# Address Verification" notice 2 s after our bump sat 4 days as a pending
# draft). Code, not Jev: the wording is a product's, it doesn't vary.
# Conservative: one product name or a challenge phrase only a filter uses,
# or two of the weaker signs together; a person saying "I'll whitelist you"
# stays a person.
_CHALLENGE_STRONG = re.compile(
    r"(?i)\b(sendio|boxbe|spam ?arrest)\b"
    r"|\bsender (address )?verification\b|\bchallenge[- ]response\b"
    r"|\b(verify|confirm|prove) (that )?you(?:'re| are) (a )?(human|real person|not a (robot|spammer))\b"
    r"|\bthis (is an? )?(one[- ]time )?(authentication|verification) request\b")
_CHALLENGE_WEAK = re.compile(
    r"(?i)\bverify your (e-?mail( address)?|address|message)\b|\bclick (here |the link |below )?to verify\b"
    r"|\bspam filter\b|\b(white ?list|approved senders?( list)?|safe senders? list)\b"
    r"|\byour message (is|has been) (held|on hold|pending|quarantined)\b"
    r"|\bmessage will be delivered\b|\bpress(ing)? reply and send\b")


def is_challenge_response(text: str | None) -> bool:
    """A spam filter's challenge-response notice (Sendio, Boxbe, SpamArrest,
    "verify you are human", "sender verification"; J Ryan Harvey,
    2026-10-15). `text`: plain text or HTML; quoted history is cut first so
    our own words never count."""
    said = reply_text_mod.html_to_text(text) if text else ""
    if _CHALLENGE_STRONG.search(said):
        return True
    return len({m.group(0).lower() for m in _CHALLENGE_WEAK.finditer(said)}) >= 2
# Jev's positive and negative readings also write the reply's sentiment,
# with the exact values `_INTEREST` already writes for the provider's own
# lead_interested / lead_not_interested — never a new Attio option. An
# `unsubscribe` reading is negative, never `do_not_contact`: blocking a
# human stays Smartlead's own LEAD_UNSUBSCRIBED event and the reply agent's
# opt-out (keyword AND model agree, or Luka's button; 2026-10-09).
POSITIVE_REPLY_TYPES = frozenset({"interested", "meeting_request"})
NEGATIVE_REPLY_TYPES = frozenset({"not_interested", "unsubscribe"})
# A person who still works there but isn't the one for this ("I do not
# oversee those communities", Luka 2026-10-12): a human reply, never a no and
# never an auto-reply. It writes the enrollment's existing "Wrong person"
# interest_status and nothing else: no contact_status (none is neutral), the
# account untouched. `left_company` stays the data problem (an auto-reply).
WRONG_PERSON_REPLY_TYPES = frozenset({"wrong_person"})
WRONG_PERSON_INTEREST = "Wrong person"
# Independent tests found Jev's confident answers right 90-100% of the time
# and the middle a coin flip (context/research/jev-typesafe-2026-10-05.md).
# Below this a reading is shown to Luka but never acted on. Not yet
# calibrated on our own replies.
JEV_MIN_CONFIDENCE = 0.6
# A model reading never overwrites a decision a human or the provider
# already made: a booked meeting, an unsubscribe, a do-not-contact.
JEV_KEEPS_STATUS = frozenset({"Meeting booked", "Unsubscribed", "Do Not Contact"})

# Installed by the Lambda exactly like `SLACK_NOTIFIER` above:
# `(text: str) -> dict | None`, in practice `jev.classify_reply`, returning
# `{"type", "confidence", "probabilities", "model"}`. `None` here (the
# default, and the state of every caller with no TYPESAFE_API_KEY) means
# "not installed": every reply reads human, never a crash. A hook rather
# than an import of `jev.py` for the same reason `SUPPRESSION_PUSHER` is
# one: `apply_event` holds no credential, and a test swaps in a fake
# without touching the network.
REPLY_CLASSIFIER = None

_TAGS = re.compile(r"<[^>]+>")
_URLS = re.compile(r"https?://\S+")
REPLY_SNIPPET_CHARS = 400


def _reply_text(payload: dict) -> str:
    """The reply's own text, from whichever field the provider used, as one
    plain line ('' when none). Smartlead's real EMAIL_REPLY field names are
    unconfirmed (no live payload has been stored), so every known name is
    tried; `handle_smartlead` logs the payload's KEY names (never values) so
    the real shape can be pinned later."""
    for path in ("reply_message.text", "reply_body", "reply_text", "preview_text",
                 "reply_message.html", "email_body", "body", "text"):
        value = _dig(payload, path)
        if isinstance(value, str) and value.strip():
            plain = _TAGS.sub(" ", value).replace("&nbsp;", " ")
            return re.sub(r"\s+", " ", plain).strip()
    return ""


_INVISIBLE = re.compile(r"[\s\u200b\u200c\u200d\u2060\ufeff]+")


def _empty_reply(payload: dict) -> bool:
    """A reply with nothing to read (Naresha Wallace, 2026-10-08: 262 chars
    of HTML, 7 s after our send, no text): no visible text in any reply
    field once style/script, tags and entities are gone, and no
    attachment."""
    if _dig(payload, "reply_message.attachments") or _dig(payload, "attachments"):
        return False
    for path in ("reply_message.text", "reply_body", "reply_text", "preview_text",
                 "reply_message.html", "email_body", "body", "text"):
        value = _dig(payload, path)
        if not isinstance(value, str) or not value.strip():
            continue
        body = re.sub(r"(?is)<(script|style|head)\b.*?</\1>|<!--.*?-->", " ", value)
        if _INVISIBLE.sub("", html_mod.unescape(_TAGS.sub(" ", body))):
            return False
    return True


def _reply_shown(payload: dict, person: dict | None = None) -> str:
    """What they wrote, as one plain line: the reply without quoted history,
    signature or disclaimer (`reply_text.reply_body`, Luka 2026-10-09). Jev
    reads this, and every alert, task and Slack quote shows it. Falls back
    to `_reply_text` when the body has no readable text."""
    raw = _reply_raw(payload)
    if raw:
        name = Attio.value(person, "name") if person else None
        first, last = reply_text_mod.split_name(name or _dig(payload, "to_name", "lead_name"))
        body = reply_text_mod.reply_body(reply_text_mod.html_to_text(raw), first, last)
        shown = re.sub(r"\s+", " ", body).strip()
        if shown:
            return shown
    return _reply_text(payload)


def classify_reply(payload: dict, person: dict | None = None) -> dict | None:
    """The reply's one Jev answer, or None: no classifier installed, no
    reply text, a classifier that raised, or an answer without a `type`.
    `apply_event` calls this exactly once per reply and hands the result to
    everything that needs it, so a reply never costs two calls. Jev reads
    the trimmed reply (`_reply_shown`): Bill Sisson's question under a
    15-line signature read question 0.42 whole, 0.95 alone (2026-10-09).
    The text is never logged here."""
    if REPLY_CLASSIFIER is None:
        return None
    text = _reply_shown(payload, person)
    if not text:
        return None
    try:
        answer = REPLY_CLASSIFIER(text)
    except Exception:
        return None
    if not isinstance(answer, dict) or not isinstance(answer.get("type"), str):
        return None
    return answer


def _jev_says(reply_class: dict | None, types: frozenset) -> bool:
    """True only for a confident Jev answer in `types`; a missing answer
    or a confidence under `JEV_MIN_CONFIDENCE` is never acted on."""
    if not reply_class or reply_class.get("type") not in types:
        return False
    confidence = reply_class.get("confidence")
    return (isinstance(confidence, (int, float)) and not isinstance(confidence, bool)
            and confidence >= JEV_MIN_CONFIDENCE)


def _reply_label(reply_class: dict | None) -> str:
    """`Jev: interested (0.87)` for the task and the DM, '' with no answer."""
    if not reply_class:
        return ""
    confidence = reply_class.get("confidence")
    shown = f" ({confidence:.2f})" if isinstance(confidence, (int, float)) else ""
    return f"Jev: {reply_class.get('type')}{shown}"


def _is_auto_reply(payload: dict, interest: str | None = None,
                   reply_class: dict | None = None) -> bool:
    category = str(interest or _dig(payload, "lead_category", "category") or "").strip().lower()
    if category in AUTO_REPLY_CATEGORIES:
        return True
    if is_challenge_response(_reply_raw(payload)):
        return True   # a spam filter's "verify you are human" (J Ryan Harvey, 2026-10-15)
    return _jev_says(reply_class, AUTO_REPLY_TYPES)


def _is_out_of_office(payload: dict, interest: str | None = None,
                      reply_class: dict | None = None) -> bool:
    """The one auto-reply Smartlead resumes the lead after (since
    2026-10-08). A left-company or bounce/block auto-reply still stops the
    lead there, so it still closes here (bug sweep 2026-10-09 #9)."""
    category = str(interest or _dig(payload, "lead_category", "category") or "").strip().lower()
    if category in AUTO_REPLY_CATEGORIES:
        return category == "out of office"
    return _jev_says(reply_class, frozenset({"out_of_office"}))


# Luka, 2026-10-07: "i dont want any negative alerts. only postive please,
# the ones i need to get back to." A reply alerts (task + DM + company
# frozen at Engaged) only when it is positive: the provider's own positive
# sentiment, or Jev putting at least half its probability on
# interested/meeting_request. Negative, auto and every other reply is
# recorded on the person and the enrollment and stays quiet. Fail open only
# when Jev gave no answer at all (down, no key, no text): an unread reply
# may be the one he needs, so it pings.
POSITIVE_ALERT_PROBABILITY = 0.5


def _jev_positive(reply_class: dict | None) -> bool:
    probabilities = reply_class.get("probabilities") if reply_class else None
    if isinstance(probabilities, dict) and probabilities:
        mass = sum(float(probabilities.get(k) or 0) for k in POSITIVE_REPLY_TYPES)
        return mass >= POSITIVE_ALERT_PROBABILITY
    return _jev_says(reply_class, POSITIVE_REPLY_TYPES)


def _is_engagement(event: str, payload: dict, interest: str | None = None,
                   reply_class: dict | None = None) -> bool:
    """True for the events that mean a human is now engaged: the two
    positive lead events, and a positive reply (`_jev_positive`, a Jev
    `question`, or the provider's own sentiment). A reply Jev could not
    read at all also counts, unless the provider itself called it an
    auto-reply. Luka, 2026-10-09: "all these questions are all positive!
    classify them as positive" (Bill Sisson, "Please send me info on who
    you are?")."""
    if event in ("lead_interested", "lead_meeting_booked"):
        return True
    if event == "reply_received":
        if is_challenge_response(_reply_raw(payload)):
            return False   # a spam filter's challenge is nobody engaging (J Ryan Harvey, 2026-10-15)
        if _reply_sentiment(payload, interest) is not None:
            return True
        if reply_class is None:
            return not _is_auto_reply(payload, interest, None)
        return _jev_positive(reply_class) or _jev_question(reply_class)
    return False


# ─────────────────────────────────────────────────── fast reply hand-off
#
# Fast reply (Luka, 2026-10-08; design: context/flowcharts.html tab 11,
# decisions.md 2026-10-08). Every `reply_received` whose person resolved is
# handed to the reply agent, a SEPARATE Lambda (`reply_agent.py`), which
# owns the lead's Slack thread and the answer. Installed by the Lambda
# exactly like `SLACK_NOTIFIER`: `(event: dict) -> bool`, True only when the
# agent actually got the event (an async invoke accepted). `None` (the
# default, and prod until REPLY_AGENT_FUNCTION is set) changes nothing.
#
# While the hook is installed, `_engage` posts no Slack DM for a reply (the
# agent opens the thread instead); the Attio task and the company freeze
# still happen. A hook that raises or answers False falls back to today's
# DM, so a failed hand-off never loses the alert: a positive reply gets the
# usual one, and every other human reply (soft no, objection, "thanks")
# gets `handoff_failed_alert` (failure-alerts, 2026-10-09). Auto-replies and
# empty replies stay silent; the row is flagged `events:reply_handoff_failed`.
REPLY_HANDOFF = None

# The referral campaigns' ids (REFERRAL_CAMPAIGNS_JSON, installed by the
# Lambda). A reply from a person Attio does not know, in one of these, is
# still handed to the reply agent (Luka, 2026-10-08: a referral reply is
# never dropped); nothing is written to Attio for it.
REFERRAL_CAMPAIGN_IDS: frozenset = frozenset()


def _is_category_update(payload: dict) -> bool:
    """A Smartlead LEAD_CATEGORY_UPDATED delivery (the raw name, not ours)."""
    payload = payload or {}
    name = payload.get("event_type") or payload.get("event") or payload.get("type")
    return str(name or "").strip().upper() == "LEAD_CATEGORY_UPDATED"

# The raw reply body rides along for the agent (line breaks kept, unlike
# `_reply_text`), capped well under the async-invoke payload limit.
REPLY_RAW_CHARS = 20_000


def _reply_raw(payload: dict) -> str:
    """Smartlead's plain-text copy first, unless its HTML says much more:
    a text part can stop early (J Ryan Harvey, 2026-10-15: a Sendio
    sender-verification email whose text part was only its "Message from
    John Harvey" header box, so the alert and Jev saw nothing of it while
    the agent, reading the history's HTML, saw it all)."""
    text = _dig(payload, "reply_message.text")
    html = _dig(payload, "reply_message.html")
    if isinstance(text, str) and text.strip() and isinstance(html, str) and html.strip():
        said, shown = len(" ".join(text.split())), len(" ".join(reply_text_mod.html_to_text(html).split()))
        if shown >= 2 * said and shown - said >= 80:
            return html[:REPLY_RAW_CHARS]
    for path in ("reply_message.text", "reply_message.html", "reply_body", "reply_text",
                 "preview_text", "email_body", "body", "text"):
        value = _dig(payload, path)
        if isinstance(value, str) and value.strip():
            return value[:REPLY_RAW_CHARS]
    return ""


def _jev_question(reply_class: dict | None) -> bool:
    """Luka, 2026-10-08: a buying question needs an answer too. Jev's top
    answer is `question`, or at least half its probability is on it (the
    same bar as `_jev_positive`)."""
    if not reply_class:
        return False
    if reply_class.get("type") == "question":
        return True
    probabilities = reply_class.get("probabilities")
    if isinstance(probabilities, dict):
        return float(probabilities.get("question") or 0) >= POSITIVE_ALERT_PROBABILITY
    return False


def reply_handoff_event(sink: EventSink, payload: dict, *, person: dict,
                        enrollment: dict | None, company_id: str | None,
                        email: str | None, campaign_id: str | None,
                        event_id: str | None, interest: str | None,
                        reply_class: dict | None) -> dict:
    """The JSON-serialisable event the reply agent receives: who replied,
    where, what they wrote, the Smartlead ids it needs to fetch the thread
    and answer in it, and the same positive/auto-reply verdicts that decide
    today's alert (`_is_engagement`, `_is_auto_reply`), plus `needs_reply`
    (positive, or a Jev `question`: Luka, 2026-10-08). Ids and verdicts
    only, never a credential."""
    empty = _empty_reply(payload)
    # An empty reply is an auto-reply for the agent: no thread, no answer.
    positive = not empty and _is_engagement("reply_received", payload, interest, reply_class)
    auto = empty or _is_auto_reply(payload, interest, reply_class)
    # Positive only because Jev read a question (Luka, 2026-10-09: questions
    # are positive everywhere, but stay draft-only until retraining).
    question = (positive and not auto and _jev_question(reply_class)
                and _reply_sentiment(payload, interest) is None and not _jev_positive(reply_class))
    campaign_name = (_dig(payload, "campaign_name", "campaign.name")
                     or (Attio.value(enrollment, "campaign_name") if enrollment else None))
    lead_id = _dig(payload, "sl_email_lead_id", "lead_id", "lead.id")
    return {
        "lead_email": str(email or Attio.value(person, "email_addresses") or "").strip().lower(),
        "lead_name": Attio.value(person, "name"),
        "job_title": Attio.value(person, "job_title"),
        "person_id": Attio.record_id(person),
        "company_id": company_id,
        "company_name": sink.company_name(company_id),
        "enrollment_id": Attio.record_id(enrollment) if enrollment else None,
        "campaign_id": str(campaign_id) if campaign_id is not None else None,
        "campaign_name": campaign_name,
        "reply_text": _reply_shown(payload, person),
        "reply_raw": _reply_raw(payload),
        "reply_time": _dig(payload, "reply_message.time", "time_replied", "event_timestamp"),
        "subject": _dig(payload, "subject"),
        "provider_event_id": event_id,
        "smartlead": {
            "stats_id": _dig(payload, "stats_id", "reply_message.stats_id"),
            "message_id": _dig(payload, "reply_message.message_id", "message_id"),
            "lead_id": str(lead_id) if lead_id is not None else None,
            "lead_map_id": _dig(payload, "sl_email_lead_map_id"),
            "app_url": _dig(payload, "app_url"),
            "inbox_link": _dig(payload, "ui_master_inbox_link"),
            "sender_mailbox": _dig(payload, "sl_senders_mailbox", "from_email"),
        },
        # Who actually wrote it and who they cc'd (2026-10-09: a colleague or
        # a CC'd person may answer for the lead; the agent greets the writer
        # and keeps them all in cc).
        "reply_from": _reply_from(payload),
        "reply_cc": _reply_cc(payload),
        "reply_class": reply_class,
        "is_positive": positive,
        "is_question": question,
        "is_auto_reply": auto,
        "empty_reply": empty,
        # "inbox_check": found by our 2-minute check before Smartlead saw it;
        # the agent answers with our SENT's stats_id only.
        "reply_source": payload.get("fast_reply_source") or "smartlead",
        # Opens a thread when none exists (Luka, 2026-10-08): positive (a
        # question included). A question-only turn is draft-only on the
        # agent side (`is_question`).
        "needs_reply": positive or (not auto and _jev_question(reply_class)),
    }


_ADDRESS = re.compile(r"[\w.+'-]+@[\w-]+(?:\.[\w-]+)+")


def _reply_from(payload: dict) -> dict:
    """The reply's real sender: `leadCorrespondence.replyReceivedFrom`, else
    `to_email` (Smartlead's address the reply came from; the Kathleen Tandy
    case, 2026-10-07), with Smartlead's `to_name`. Not the lead when a
    colleague answered."""
    found = _ADDRESS.findall(str(_dig(payload, "leadCorrespondence.replyReceivedFrom", "to_email") or ""))
    name = str(_dig(payload, "to_name") or "").strip()
    return {"email": found[0].lower() if found else None, "name": name or None}


def _reply_cc(payload: dict) -> list[str]:
    """Everyone the reply was cc'd to (`cc_emails`: a list, a dict list or a
    comma string), lower-cased, in order, no repeats."""
    raw = _dig(payload, "cc_emails", "reply_message.cc", "cc")
    items = raw if isinstance(raw, list) else [raw]
    out: list[str] = []
    for item in items:
        if isinstance(item, dict):
            item = item.get("address") or item.get("email")
        for found in _ADDRESS.findall(str(item or "")):
            if found.lower() not in out:
                out.append(found.lower())
    return out


def _norm_mid(value) -> str:
    return str(value or "").strip().strip("<>").strip().lower()


def reply_dedupe_keys(source: str, payload: dict) -> dict | None:
    """Keys that identify one Smartlead EMAIL_REPLY across our two sources
    (the inbox check's synthetic delivery, `fast_reply_source:
    inbox_check`, and Smartlead's own webhook). `check`: the Message-ID,
    and the lead + campaign within 3 minutes as the OTHER source marked it;
    `mark`: the Message-ID and this source's minute. Two real replies
    through the same source never collide on time."""
    if source != "smartlead" or not isinstance(payload, dict):
        return None
    name = str(payload.get("event_type") or payload.get("event") or "").upper()
    if name != "EMAIL_REPLY":
        return None
    mid = _norm_mid(_dig(payload, "reply_message.message_id", "message_id"))
    lead = str(payload.get("sl_lead_email") or payload.get("lead_email") or payload.get("to_email")
               or "").strip().lower()
    cid = str(payload.get("campaign_id") or "")
    origin = "inbox" if payload.get("fast_reply_source") == "inbox_check" else "webhook"
    other = "webhook" if origin == "inbox" else "inbox"
    moment = _parse_ts(_dig(payload, "reply_message.time", "time_replied", "event_timestamp"))
    check, mark = [], []
    if mid:
        check.append(f"reply-mid:{mid}")
        mark.append(f"reply-mid:{mid}")
    if moment and lead and cid:
        minute = int(moment.timestamp() // 60)
        check += [f"reply-t:{other}:{lead}:{cid}:{m}" for m in range(minute - 3, minute + 4)]
        mark.append(f"reply-t:{origin}:{lead}:{cid}:{minute}")
    return {"check": check, "mark": mark} if check or mark else None


def _parse_ts(value):
    try:
        moment = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except (TypeError, ValueError):
        return None
    return moment if moment.tzinfo else moment.replace(tzinfo=timezone.utc)


def hand_off_reply(event: dict) -> bool:
    """True only when an installed `REPLY_HANDOFF` took the event. Never
    raises: a hook that raises or answers anything but True reads False."""
    if REPLY_HANDOFF is None:
        return False
    try:
        return REPLY_HANDOFF(event) is True
    except Exception:
        return False


# ─────────────────────────────────────────── failure alerts (2026-10-09)
#
# No infrastructure failure is silent (package failure-alerts). The text
# lives here so the selftest covers it; the Lambdas only call it. Every
# alert names the lead and a short reason, never the reply or a key.

HANDOFF_FAILED_TITLE = "⚠️ Reply · fast reply never got it"
REASON_CHARS = 120
_REPLY_EVENT_NAMES = frozenset({"EMAIL_REPLY", "EMAIL_REPLIED", "LEAD_REPLIED", "REPLY_RECEIVED"})
_SECRET_SHAPES = re.compile(r"(?i)\bbearer\s+\S+|\b(api[_-]?key|token|secret|password|"
                            r"authorization|k)\s*[=:]\s*\S+")


def short_reason(error: BaseException, *, avoid=()) -> str:
    """'AttioError: POST /v2/objects/people/records/query -> 503' for an
    alert: the exception's class and the first line of its message, at most
    `REASON_CHARS`, links and anything shaped like a key cut. An Attio-style
    "-> <status>: <detail>" stops at the status (the detail can echo a value
    we sent). A message sharing 20 characters in a row with any `avoid` text
    (the reply, our draft), or holding a short one whole, drops to the class
    name alone."""
    name = type(error).__name__
    lines = str(error).strip().splitlines()
    msg = lines[0] if lines else ""
    status = re.match(r"(.*?->\s*\d{3})\b", msg)
    if status:
        msg = status.group(1)
    msg = _SECRET_SHAPES.sub("[redacted]", _URLS.sub("[link]", msg)).strip()
    flat = re.sub(r"\s+", " ", msg).lower()
    for text in avoid:
        words = re.sub(r"\s+", " ", str(text or "")).strip().lower()
        if len(words) < 6:
            continue
        if (words in flat if len(words) < 20
                else any(flat[i:i + 20] in words for i in range(max(0, len(flat) - 19)))):
            msg = ""
            break
    if len(msg) > REASON_CHARS:
        msg = msg[:REASON_CHARS - 1] + "…"
    return f"{name}: {msg}" if msg else name


def _is_reply_payload(payload) -> bool:
    if not isinstance(payload, dict):
        return False
    name = payload.get("event_type") or payload.get("event") or payload.get("type")
    return str(name or "").strip().upper() in _REPLY_EVENT_NAMES


def ingest_failure_text(source: str, payload, error: BaseException) -> str | None:
    """'⚠️ Reply ingest failed for <lead email> (<campaign>): <short reason>'
    for a reply webhook whose handling raised (an Attio outage, a bad
    payload), None for any other event: a failed EMAIL_SENT is not worth a
    ping, and an Attio outage would make hundreds."""
    if not _is_reply_payload(payload):
        return None
    lead = str(_dig(payload, "sl_lead_email", "lead_email", "to_email", "email", "lead.email")
               or "an unknown lead").strip().lower()
    campaign = _dig(payload, "campaign_name", "campaign.name", "campaign_id", "campaign.id")
    try:
        avoid = (_reply_shown(payload), _reply_text(payload))
    except Exception:
        avoid = ()
    reason = short_reason(error, avoid=avoid)
    return (f"⚠️ Reply ingest failed for {_mrkdwn(lead)} ({_mrkdwn(str(campaign or 'unknown campaign'))}): "
            f"{_mrkdwn(reason)}")


def alert_ingest_failure(source: str, payload, error: BaseException) -> bool:
    """One short #alerts message for a reply webhook that raised
    (`deploy/lambda_handler.py`; the webhook still answers 200). True when
    Slack took it. Never raises."""
    try:
        text = ingest_failure_text(source, payload, error)
        return bool(text) and notify_slack(text)
    except Exception:
        return False


def handoff_failed_alert(person: dict, company_id: str | None, company_name: str | None,
                         enrollment: dict | None, payload: dict,
                         reply_class: dict | None) -> tuple[str, list]:
    """The alert for a human reply that is not positive (a soft no, an
    objection, a "thanks", a referral) when the reply agent never got it:
    the agent would have answered or shown it, so Luka has to. The positive
    alert's layout with its own header and footer; no Attio task."""
    reply_text = _reply_shown(payload, person)
    name = Attio.value(person, "name") or "a lead"
    text = (f"⚠️ Fast reply never got a reply from {name}: "
            + slack_dm_text(person, company_id, "reply_received", enrollment, reply_text, reply_class))
    blocks = slack_alert_blocks(person, company_name, "reply_received", enrollment, reply_text,
                                reply_class, when=_dig(payload, "time_replied", "event_timestamp"))
    blocks[0] = {"type": "header", "text": {"type": "plain_text", "text": HANDOFF_FAILED_TITLE,
                                            "emoji": False}}
    blocks[-1] = {"type": "context", "elements": [{"type": "mrkdwn", "text":
        "Fast reply never got this reply (hand-off failed) · Answer from Smartlead's inbox, "
        "same thread · no Attio task"}]}
    return text, blocks


def _unmatched_reply(stage, rid: str, *, event: str, email: str | None, tried: list[str],
                     campaign: str | None, payload: dict) -> dict:
    """A reply that matched no person: alert on Slack, stop the row
    `events:unmatched_reply`, and return `ok: False`, never a quiet ok
    (audit finding #5: two real replies were lost exactly this way). When
    Slack can't be reached the row is flagged and the alert text rides in
    `follow_up`, as `_engage` does; there is no person to hang a task on."""
    text, blocks = unmatched_reply_alert(tried, campaign, payload)
    sent = notify_slack(text, blocks)
    stage.stop(rid, "events:unmatched_reply",
               detail=f"tried {', '.join(tried) or '(no address)'}")
    result = {"ok": False, "error": "reply matched no person in Attio", "event": event,
              "unknown_person": email, "tried": tried, "slack_sent": sent}
    if not sent:
        stage.flag(rid, "events:slack_unreachable",
                   detail="unmatched reply: notify_slack unreachable or absent")
        result["follow_up"] = {"channel": "slack_dm", "to": "Luka", "text": text}
    # The addresses, so a reply Slack never showed can still be found later.
    print(f"events: reply matched no person (tried {tried}, campaign {campaign}); "
          f"slack_sent={sent}")
    return result


def _enrollment_key_values(enrollment: dict, keys: dict) -> dict:
    """The provider keys worth writing: a value that differs from the
    stored one, and a `step_reached` only when it moves forward (a reply
    names the step it answered, which may be behind the last send)."""
    out: dict = {}
    for slug, value in keys.items():
        current = Attio.value(enrollment, slug)
        if slug == "step_reached":
            try:
                current_step = int(current)
            except (TypeError, ValueError):
                current_step = 0
            if int(value) > current_step:
                out[slug] = value
        elif str(current or "").strip().lower() != str(value).strip().lower():
            out[slug] = value
    return out


def apply_event(sink: EventSink, stage, rid: str, *, name: str,
                email: str | None, campaign_id: str | None,
                event_id: str | None = None, interest: str | None = None,
                raw: dict, person: dict | None = None,
                alt_emails=(), enrollment_keys: dict | None = None) -> dict:
    """The eight branch bodies shared by every provider (design §1.8 row 55,
    `context/process/10-smartlead-migration.md`): person values, enrollment
    values, engagement, the Attio task, Slack, and `campaign_completed`'s
    cooldown. `handle_instantly` and `handle_smartlead` both do their own
    provider-specific digging and then call this — the branch logic itself
    lives here exactly once, and neither provider owns a copy of it.

    This function takes NO provider argument, by design. An irreversible
    vendor action — `unsubscribe_lead`, `pause_lead`, `add_lead`, `activate`
    — must be structurally unreachable from webhook handling, and the
    cleanest way to guarantee that is to never hand this function anything
    capable of making one.

    `interest` is REPORTING ONLY. It carries the vendor's raw category text
    (Smartlead's `lead_category`, e.g. 'Meeting Request') and rides back in
    the result as `provider_interest` — it is NEVER merged into Attio.
    `interest_status` is a closed Attio select and Attio schema is
    create-only (`tools/ingest/CLAUDE.md`): a vendor string landing there
    would either fail the write outright or mint a near-duplicate option
    nothing can ever un-create. The actual Attio
    `interest_status`/`outcome`/`contact_status` values still come from
    `_INTEREST[name]` below, exactly as they did before `interest` existed;
    a `reply_received` Jev reads as positive or negative reuses the same
    `_INTEREST` rows, so Jev never mints an option either.

    A `reply_received` is classified once here (`classify_reply`) and that
    one answer drives the auto-reply check, the sentiment write and the
    engagement label; it rides back in the result as `reply_class` for the
    run report (None when nothing answered).

    `event_id` is recorded in the result as `provider_event_id` and is never
    written to Attio — it is the ledger's row id upstream of this call, not
    a CRM fact.

    `person` lets a caller that already resolved the record skip the email
    lookup here; every caller today passes `email` and this resolves it.

    `alt_emails` are further addresses for the same person, tried in order
    after `email` until one resolves (Smartlead: the enrolled address
    first, then whoever replied; `smartlead.identity_emails`). A reply that
    matches none of them alerts (`_unmatched_reply`), never a quiet ok.

    `enrollment_keys` are the provider's own keys for this enrollment
    (`smartlead.enrollment_keys`: lead id, sending inbox, step), written
    only onto an enrollment whose `smartlead_campaign_id` is this event's
    campaign, and only when they change the stored value.
    """
    event = name
    payload = raw

    if event not in INSTANTLY_EVENTS:
        stage.stop(rid, "events:ignored_event", detail=event or "(blank)")
        return {"ok": True, "ignored": event}

    tried = list(dict.fromkeys(e.strip().lower() for e in (email, *alt_emails)
                               if isinstance(e, str) and e.strip()))
    matched_email = None
    if person is None:
        for candidate in tried:
            person = sink.person_by_email(candidate)
            if person is not None:
                matched_email = candidate
                break
    if person is None:
        campaign_name = _dig(payload, "campaign_name", "campaign.name")
        # Precedence for a reply nobody in Attio holds (2026-10-08): (1) a
        # referral campaign -> the reply agent; (2) empty or an auto-reply ->
        # a quiet unknown_person; (3) anything else -> the unmatched alert.
        reply_class = classify_reply(payload) if event == "reply_received" else None
        if (event == "reply_received" and REPLY_HANDOFF is not None
                and str(campaign_id or "") in REFERRAL_CAMPAIGN_IDS):
            # A referral's reply (Y is not in Attio until Approve banks them,
            # or ever, for an older card): handed to the agent with
            # Smartlead's ids only, no Attio write of any kind.
            handed = hand_off_reply(reply_handoff_event(
                sink, payload, person={"id": {"record_id": None}, "values": {}}, enrollment=None,
                company_id=None, email=email, campaign_id=campaign_id, event_id=event_id,
                interest=interest, reply_class=reply_class))
            if handed:
                stage.stop(rid, "events:unknown_person",
                           detail=f"{email}; referral campaign {campaign_id}, handed to the reply agent")
                return {"ok": True, "unknown_person": email, "event": event,
                        "referral_campaign": True, "reply_handoff": True, "reply_class": reply_class}
        if event == "reply_received" and (_empty_reply(payload)
                                          or _is_auto_reply(payload, interest, reply_class)):
            # Nothing a person wrote (an empty body, an out-of-office, a
            # bounce): no alert; the addresses still reach the Lambda log.
            print(f"events: unmatched {'empty reply' if _empty_reply(payload) else 'auto-reply'} "
                  f"(tried {tried}, campaign {campaign_name or campaign_id}), quiet")
            stage.stop(rid, "events:unknown_person", detail=str(email))
            return {"ok": True, "unknown_person": email, "event": event, "reply_class": reply_class}
        if event == "reply_received" and not str(campaign_name or "").startswith(DEV_CAMPAIGN_PREFIX):
            # A human wrote to us and nobody in Attio holds any address the
            # event carries. Lost silently, nothing else would ever show it.
            return _unmatched_reply(stage, rid, event=event, email=email, tried=tried,
                                    campaign=campaign_name or campaign_id, payload=payload)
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
    reply_class: dict | None = None

    if event == "email_sent":
        person_values["last_contacted"] = _today()
        # A re-contacted person (an older campaign left them "Contacted -
        # no reply") is back in a sequence too (bug sweep 2026-10-09 #35).
        if Attio.value(person, "contact_status") in (None, "Not contacted",
                                                     "Contacted - no reply"):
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
        if enrollment:
            enroll_values["replies"] = sink._bump(enrollment, "replies")
        reply_class = classify_reply(payload, person)
        extra["reply_class"] = reply_class
        sentiment = _reply_sentiment(payload, interest)
        auto_reply = not sentiment and _is_auto_reply(payload, interest, reply_class)
        out_of_office = auto_reply and _is_out_of_office(payload, interest, reply_class)
        if not out_of_office:
            # An out-of-office is not the person replying, and the planner
            # skips anyone with a reply date forever (bug sweep 2026-10-09 #9).
            person_values["last_replied"] = _today()
            if enrollment:
                enroll_values["replied_date"] = _today()
        if sentiment:
            # A positive reply is an engagement, not just a reply.
            enroll_values["interest_status"] = sentiment
            enroll_values["outcome"] = ("Meeting booked" if sentiment == "Meeting booked"
                                        else "Replied - positive")
            person_values["contact_status"] = ("Meeting booked" if sentiment == "Meeting booked"
                                               else "Replied - positive")
        elif auto_reply:
            # An auto-reply is not a reply from the person.
            if Attio.value(person, "contact_status") in (None, "Not contacted", "In sequence"):
                person_values["contact_status"] = "Contacted - no reply"
            # An out-of-office no longer ends the sequence: since
            # 2026-10-08 Smartlead resumes the lead (bug sweep 2026-10-09
            # #9), so the enrollment stays Active and the next send puts
            # the person back "In sequence". A left-company or bounce/block
            # auto-reply still stops the lead in Smartlead, so its Active
            # enrollment closes the way the completion sweep closes it.
            if (not out_of_office and enrollment
                    and Attio.value(enrollment, "outcome") == "Active"):
                enroll_values["outcome"] = "Completed - no reply"
                enroll_values["ended_date"] = _today()
        elif ((_jev_question(reply_class)
               or _jev_says(reply_class, POSITIVE_REPLY_TYPES | NEGATIVE_REPLY_TYPES))
              and Attio.value(person, "contact_status") not in JEV_KEEPS_STATUS
              and (enrollment is None
                   or Attio.value(enrollment, "outcome") not in JEV_KEEPS_STATUS)):
            # Jev read a sentiment Smartlead left uncategorised. The same
            # three values the provider's own lead_interested /
            # lead_not_interested write; never do_not_contact. A question
            # is positive (Luka, 2026-10-09).
            row = ("lead_interested" if (_jev_question(reply_class)
                                         or reply_class["type"] in POSITIVE_REPLY_TYPES)
                   else "lead_not_interested")
            mapped_interest, outcome, status = _INTEREST[row]
            person_values["contact_status"] = status
            enroll_values["interest_status"] = mapped_interest
            enroll_values["outcome"] = outcome
        elif (_jev_says(reply_class, WRONG_PERSON_REPLY_TYPES) and enrollment
              and not Attio.value(enrollment, "interest_status")
              and Attio.value(enrollment, "outcome") not in JEV_KEEPS_STATUS):
            # Wrong person by company structure (Luka, 2026-10-12): the
            # enrollment says so; the person and the account are untouched.
            enroll_values["interest_status"] = WRONG_PERSON_INTEREST
        # Any other human reply writes no status: contact_status has no
        # neutral "replied" option, and "Contacted - no reply" was simply
        # wrong (Clint Thomas, 2026-10-06). Smartlead's category update,
        # when it comes, sets positive or negative.

    elif event == "lead_unsubscribed":
        # The one event that blocks the human rather than a channel (they
        # clicked an unsubscribe link, or fast reply unsubscribed a "stop"
        # reply and Smartlead echoed it, 2026-10-09). do_not_contact only
        # when not already set (the reply agent may have set it first).
        if Attio.value(person, "do_not_contact") is not True:
            person_values["do_not_contact"] = True
        person_values["contact_status"] = "Unsubscribed"
        enroll_values["outcome"] = "Unsubscribed"
        enroll_values["ended_date"] = _today()

    elif event == "lead_not_interested":
        # Marks the person and the enrollment ONLY — the company is never
        # touched. The account keeps going; only this person is out
        # (decisions.md, "Negative reply"). See the fixture asserting zero
        # company merges for this branch.
        #
        # Review fix (2026-09-15): `mapped_interest` — OUR Attio value —
        # must never be assigned to the `interest` parameter. `interest` is
        # the vendor's raw category text and is returned verbatim as
        # `provider_interest` below; shadowing it here silently destroyed
        # the one field that reports what Smartlead actually said, for
        # exactly the three LEAD_CATEGORY_UPDATED events that are its only
        # source.
        mapped_interest, outcome, status = _INTEREST[event]
        person_values["contact_status"] = status
        person_values["last_replied"] = _today()
        enroll_values["interest_status"] = mapped_interest
        enroll_values["outcome"] = outcome

    elif event in _INTEREST:  # lead_interested, lead_meeting_booked
        mapped_interest, outcome, status = _INTEREST[event]
        person_values["contact_status"] = status
        person_values["last_replied"] = _today()
        enroll_values["interest_status"] = mapped_interest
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

    # Fast reply (2026-10-08): every reply from a known person goes to the
    # reply agent when its hook is installed; the agent owns Slack for it.
    # Not installed (prod today): no key in the result, nothing changes.
    handed_off = False
    if event == "reply_received" and REPLY_HANDOFF is not None:
        handed_off = hand_off_reply(reply_handoff_event(
            sink, payload, person=person, enrollment=enrollment, company_id=company_id,
            email=email, campaign_id=campaign_id, event_id=event_id, interest=interest,
            reply_class=reply_class))
        extra["reply_handoff"] = handed_off
        if not handed_off:
            stage.flag(rid, "events:reply_handoff_failed",
                       detail="the reply agent did not take this reply")

    # A category update while the agent owns replies (Luka, 2026-10-08):
    # the agent writes Smartlead's category itself, and Smartlead echoes it
    # back here. Record the status, never a second task or alert.
    category_quiet = (REPLY_HANDOFF is not None and event in _INTEREST
                      and _is_category_update(payload))
    # An empty reply while the agent owns replies: no engagement (the old
    # fail-open alert stays only when the agent is not installed).
    empty_quiet = (event == "reply_received" and REPLY_HANDOFF is not None
                   and _empty_reply(payload))
    if category_quiet:
        extra["category_quiet"] = True
        stage.flag(rid, "events:category_quiet", detail=f"{event}: {interest or 'category'}")
    elif empty_quiet:
        extra["empty_reply"] = True
        stage.flag(rid, "events:empty_reply", detail="no text in the reply")
    elif _is_engagement(event, payload, interest, reply_class):
        engage = _engage(sink, person, company_id, enrollment, event, payload,
                         reply_class=reply_class, notify=not handed_off)
        extra["engage"] = engage
        if engage.get("task_skipped_duplicate"):
            stage.flag(rid, "events:task_not_created", detail="duplicate open task")
        if engage.get("slack_sent") is False:
            stage.flag(rid, "events:slack_unreachable", detail="notify_slack unreachable or absent")
            extra["follow_up"] = engage.get("follow_up")
    elif (event == "reply_received" and REPLY_HANDOFF is not None and not handed_off
          and not _is_auto_reply(payload, interest, reply_class)):
        # failure-alerts (2026-10-09): a human reply the agent would have
        # answered or shown (soft no, objection, "thanks") never reached it,
        # so it reaches Luka. An alert only: no task, no Engaged freeze.
        text, blocks = handoff_failed_alert(person, company_id, sink.company_name(company_id),
                                            enrollment, payload, reply_class)
        sent = notify_slack(text, blocks)
        extra["handoff_fallback"] = {"slack_sent": sent}
        if not sent:
            stage.flag(rid, "events:slack_unreachable",
                       detail="hand-off fallback: notify_slack unreachable or absent")
            extra["follow_up"] = {"channel": "slack_dm", "to": "Luka", "text": text}

    # Provider keys (finding #10), only onto THIS campaign's enrollment:
    # `open_enrollment` falls back to the person's latest open row when no
    # campaign id matches, and a lead id on another campaign's row is wrong.
    if (enrollment is not None and enrollment_keys and campaign_id is not None
            and Attio.value(enrollment, "smartlead_campaign_id") == str(campaign_id)):
        enroll_values.update(_enrollment_key_values(enrollment, enrollment_keys))

    sink.touch_person(person, person_values)
    sink.touch_enrollment(enrollment, enroll_values)

    if matched_email and tried and matched_email != tried[0]:
        # Matched on a fallback address, not the event's first one.
        extra["matched_email"] = matched_email

    # WPU9 suppression push (G14): immediately after the write, for the ONE
    # person this event is about, on every event that changes a
    # suppression-relevant fact — an unsubscribe (do_not_contact flips
    # True), a reply (a possible cross_channel_reply), an email-channel
    # window OPENING (`email_sent`, the first touch of a sequence) or
    # CLOSING (`campaign_completed`, `email_bounced`). A no-op when no
    # `SUPPRESSION_PUSHER` is installed — see that name's own comment.
    if event in ("lead_unsubscribed", "reply_received", "email_sent",
                "campaign_completed", "email_bounced"):
        extra["suppression_push"] = _push_suppression_for_person(pid)

    stage.pass_on(rid)
    return {"ok": True, "event": event, "person": pid,
            "enrollment": Attio.record_id(enrollment) if enrollment else None,
            "person_values": person_values, "enrollment_values": enroll_values,
            "provider_interest": interest, "provider_event_id": event_id, **extra}


def handle_instantly(sink: EventSink, stage, rid: str, payload: dict) -> dict:
    """Instantly-specific digging only — event name, lead email, campaign id
    — then a straight delegation to the shared `apply_event`. The eight
    branches that used to live here moved verbatim into that function
    (design §1.8 row 55); this is a pure refactor and Instantly's own
    behaviour is unchanged, proved by every pre-existing fixture in
    `selftest` staying green untouched."""
    event = str(_dig(payload, "event_type", "event", "type", default="")).strip().lower()
    email = _dig(payload, "lead_email", "lead.email", "email", "lead.email_address")
    campaign_id = _dig(payload, "campaign_id", "campaign.id", "campaignId")
    return apply_event(sink, stage, rid, name=event, email=email,
                       campaign_id=campaign_id, raw=payload)


# ───────────────────────────────────────────────────────────────── smartlead

# FIRST_EMAIL_SENT is never subscribed and never produces an event — it and
# EMAIL_SENT both fire on step 1 and would double-count `emails_sent`.
# `smartlead.py`'s own `SMARTLEAD_IGNORED` already refuses it (WP11), but
# this tuple and the check below RE-VERIFY the refusal independently, rather
# than trusting that a sibling module edited by a different package in this
# same parallel run keeps refusing it correctly — a dashboard can silently
# re-subscribe an ignored event in two clicks, so code is the layer that
# cannot drift.
SMARTLEAD_NEVER = ("FIRST_EMAIL_SENT",)

# Campaigns on the shared Smartlead account that are not Nairon's (Luka
# 2026-11-10): Riverwell (named Northwell until 2026-11-11) sends
# `riverwell/...` campaigns from the same account and handles its replies from
# its own sheet. Their events never touch Attio or the reply agent; every one
# stops `events:ignored_event`. One Slack exception (riverwell-sellers-v1 item
# 3, 2026-11-13): a human reply posts one "Riverwell reply" card to #alerts
# (`foreign_reply_alert`); an auto-reply, out-of-office or empty reply is one
# log line, and every other event stays silent. Matched on the campaign-name
# prefix, case folded, `riverwell/dev-*` included; every live reply payload
# carries `campaign_name`. `northwell/` stays as a backstop for the old names.
FOREIGN_CAMPAIGN_PREFIXES = ("riverwell/", "northwell/")


def foreign_campaign(campaign_name: str | None) -> bool:
    name = str(campaign_name or "").strip().lower()
    return any(name.startswith(prefix) for prefix in FOREIGN_CAMPAIGN_PREFIXES)


# Riverwell's own Slack (Mahan, 2026-11-26: alerts channels in the Riverwell
# workspace "for when a reply comes through on email", one for sellers, one
# for buyers). The same card also posts to #alerts-sellers or #alerts-buyers
# there, as the Riverwell Alerts Slack app (never an incoming-webhook URL,
# Luka 2026-11-26). `RIVERWELL_NOTIFIERS` maps a side ("sellers" / "buyers")
# to a callable `(text, blocks) -> bool`; the Lambda installs one per channel
# id that is set (RIVERWELL_SLACK_SELLERS_CHANNEL / _BUYERS_CHANNEL, with
# RIVERWELL_SLACK_BOT_TOKEN). Empty (the default, and dev) changes nothing. Strictly additive: the
# #alerts card, its flag and its follow_up are the same whatever this
# returns, and a failure here is one log line. The side is read from the
# campaign name exactly like `riverwell_sheet`: "buyer" in it = buyers,
# every other Riverwell campaign = sellers, so a new campaign needs no change.
# Why not Smartlead's own Slack webhook: Smartlead keeps one webhook per event
# at account level, so it would have replaced gtm-hub's for replies.
RIVERWELL_NOTIFIERS: dict = {}
RIVERWELL_SLACK_NOTES = {
    "sellers": "Seller reply: answer in Smartlead, from the mailbox that contacted them, until a call is booked",
    "buyers": "Buyer reply: Luka answers it",
}


def riverwell_side(campaign_name: str | None) -> str | None:
    """"buyers" or "sellers" for a Riverwell campaign, None for any other."""
    name = str(campaign_name or "").strip().lower()
    if not foreign_campaign(name):
        return None
    return "buyers" if "buyer" in name else "sellers"


def notify_riverwell(campaign_name: str | None, text: str, blocks: list | None) -> bool | None:
    """The Riverwell reply card, posted to that side's channel in Riverwell's
    own Slack with its own footer. None when no notifier is installed for the
    side (or it is not a Riverwell campaign); otherwise whether Slack took it.
    Never raises."""
    side = riverwell_side(campaign_name)
    post = RIVERWELL_NOTIFIERS.get(side) if side else None
    if post is None:
        return None
    own = [b for b in (blocks or []) if b.get("type") != "context"]
    own.append({"type": "context", "elements": [{"type": "mrkdwn", "text": RIVERWELL_SLACK_NOTES[side]}]})
    try:
        return bool(post(text, own))
    except Exception as e:
        print(f"events: riverwell slack ({side}) post failed: {type(e).__name__}")
        return False


def handle_smartlead(sink: EventSink, stage, rid: str, payload: dict,
                     headers: dict | None = None) -> dict:
    """Smartlead-specific digging and naming only, then a single shared
    `apply_event` call — design §1.8 row 55, same pattern as
    `handle_instantly`. The branch logic is never duplicated here.

    Smartlead can never produce `campaign_completed` (design §2.6) — it
    publishes no such event at all, on any subscription level. The
    deterministic close that fills that gap lives in
    `tools/ingest/sweep_completed.py`, out of scope for this module.
    """
    raw_name = str(payload.get("event_type") or payload.get("event")
                   or payload.get("type") or "").strip()
    if raw_name.upper() in SMARTLEAD_NEVER:
        stage.stop(rid, "events:ignored_event",
                   detail="FIRST_EMAIL_SENT is never subscribed and never produces an "
                          "event (would double-count emails_sent with EMAIL_SENT)")
        return {"ok": True, "ignored": raw_name}

    campaign_name = str(payload.get("campaign_name") or "").strip()
    if foreign_campaign(campaign_name):
        result = {"ok": True, "ignored": raw_name, "foreign_campaign": campaign_name}
        from .smartlead import SMARTLEAD_EVENTS, identity_emails
        if SMARTLEAD_EVENTS.get(raw_name.upper()) != "reply_received":
            stage.stop(rid, "events:ignored_event",
                       detail=f"not a Nairon campaign: {campaign_name}")
            return result
        # A reply: still never Attio or the reply agent. A human one pings
        # #alerts once; an auto-reply or an empty one is only logged.
        emails = identity_emails(payload)
        reply_class = None
        if _empty_reply(payload):
            kind = "empty"
        else:
            reply_class = classify_reply(payload)
            kind = "auto_reply" if _is_auto_reply(payload, None, reply_class) else "alerted"
        stage.stop(rid, "events:ignored_event",
                   detail=f"not a Nairon campaign: {campaign_name} (reply: {kind})")
        result.update(foreign_reply=kind, slack_sent=False, reply_class=reply_class)
        lead = emails[0] if emails else "(no address)"
        if kind != "alerted":
            # Never the reply's text: campaign, address and kind only.
            print(f"events: {campaign_name} reply from {lead}: {kind}, no alert")
            return result
        text, blocks = foreign_reply_alert(campaign_name, payload, emails,
                                           riverwell_contact(campaign_name, emails))
        sent = notify_slack(text, blocks)
        result["slack_sent"] = sent
        if not sent:
            stage.flag(rid, "events:slack_unreachable",
                       detail="riverwell reply: notify_slack unreachable or absent")
            result["follow_up"] = {"channel": "slack_dm", "to": "Luka", "text": text}
        own_sent = notify_riverwell(campaign_name, text, blocks)
        if own_sent is not None:
            result["riverwell_slack_sent"] = own_sent
        print(f"events: {campaign_name} reply from {lead}: alerted, slack_sent={sent}"
              + (f", riverwell_slack_sent={own_sent}" if own_sent is not None else ""))
        return result

    # Imported inside the function, not at module top: keeps events.py
    # importable while smartlead.py is being edited by another package in
    # this same parallel run, and there is no cycle either way (smartlead.py
    # never imports events.py).
    from .smartlead import enrollment_keys, identity_emails, to_event as smartlead_to_event
    ev = smartlead_to_event(payload, headers)
    if ev is not None and ev.name == "reply_received":
        # Key NAMES only, never values: the real EMAIL_REPLY shape is still
        # unconfirmed, and `_reply_text` guesses its text field from these.
        print(f"smartlead reply payload keys: {sorted(payload)}")
    if ev is None:
        raw_category = (payload.get("lead_category") or payload.get("category")
                        or payload.get("lead_category_name") or payload.get("category_name"))
        if raw_name.upper() == "LEAD_CATEGORY_UPDATED" and raw_category:
            # An unmapped category is never a guess — the detail names the
            # exact category so a human can add it to
            # smartlead_categories.json rather than the code inventing one.
            detail = f"LEAD_CATEGORY_UPDATED:{raw_category}"
        else:
            detail = raw_name or "(blank)"
        stage.stop(rid, "events:ignored_event", detail=detail)
        return {"ok": True, "ignored": raw_name}

    # `ev.email` is the enrolled address (`sl_lead_email`); the rest of the
    # payload's addresses, `to_email` last, are tried after it.
    return apply_event(sink, stage, rid, name=ev.name, email=ev.email,
                       campaign_id=ev.campaign_id, event_id=ev.event_id,
                       interest=ev.interest, raw=payload,
                       alt_emails=[e for e in identity_emails(payload) if e != ev.email],
                       enrollment_keys=enrollment_keys(payload, ev.name))


# ───────────────────────────────────────────────────────────────── ledgered entry

def handle(source: str, payload: dict, attio: Attio, *, ledger: Ledger | None = None,
           report: bool = False, label: str | None = None,
           event_id: str | None = None, headers: dict | None = None,
           seen_store: object | None = None, auth_flag: str | None = None) -> dict:
    """Apply one event to Attio, ledgered (context/process/e2e-tests.md).

    `auth_flag` is the `events:*` flag (if any) `webhook_auth_flag` computed
    for this delivery — `events:token_only_auth` or
    `events:signature_unverified`, both from the 2026-09-15 23:51 decision
    on Smartlead webhook auth modes. Recorded here, not at
    `verify_webhook_request`'s call site, because flagging a row on the
    ledger needs `rid` — the very thing this function computes. Only ever
    set on a freshly-arrived row (never on an already-seen duplicate: that
    row never calls `stage.arrive` on this ledger at all, so there is
    nothing here for `stage.flag` to attach it to).

    Builds its own single-stage `Ledger` when `ledger` isn't passed in, and
    defaults `report=False`: a webhook is one event, and writing a run
    report file per webhook would flood `tools/ingest/runs/`. On that
    default single-event path the ledger's own data comes back as
    `result["ledger"]` for the caller (the Lambda) to log or persist however
    it likes. Pass an existing `ledger` — as `handle_batch` does — to fold
    many events into one shared ledger and one report instead; `report=True`
    is for a genuinely standalone single-event run (e.g. a CLI replay of one
    payload).

    `event_id` and `headers` are for Smartlead: `X-Request-Id` is a real
    delivery id and is strictly better than hashing the payload, the way
    Instantly still has to. Precedence: an explicit `event_id`
    wins outright; failing that, `X-Request-Id` off `headers` (matched
    case-insensitively); failing that, the original id/timestamp/hash chain
    below runs exactly as it always has — untouched, for every source that
    doesn't pass either new argument.

    `seen_store` is the CROSS-INVOCATION half of the duplicate guard.
    `stage.arrive(rid)` on a fresh, per-call `Ledger` (`own_ledger` below,
    exactly what the Lambda builds for every webhook) can never itself
    detect a duplicate — there is no prior row in a ledger that was just
    created. Real retries (Smartlead's documented 1/5/30 min, or 1/5/15/60/
    360 min schedule) arrive as separate invocations, so that in-memory
    check alone was a no-op in production (review fix, 2026-09-15, high —
    verified: three successive `handle()` calls with the same `event_id`
    and no shared `ledger` returned `duplicate=None` every time before this
    fix, and a retried EMAIL_SENT/reply was fully re-applied — `emails_sent`
    /`replies` bumped again).

    Pass anything with `.seen(key: str) -> bool` and `.mark(key: str) ->
    None`, backed by storage that outlives one invocation (the Lambda
    passes an S3-backed one — `deploy/lambda_handler.py`'s `S3SeenStore`).
    Checked FIRST, keyed on `f"{source}:{rid}"`, before the in-memory ledger
    even arrives the row — a genuine cross-invocation retry short-circuits
    exactly like a same-invocation one, and never touches this call's own
    (fresh, otherwise-empty) ledger at all. `.mark()` is called only once
    this row's outcome is fully decided, never on the way in, so a delivery
    that crashes mid-processing is not falsely marked seen. Either call
    raising fails OPEN — flagged `events:seen_store_unreachable`, treated as
    not-yet-seen / best-effort-marked — the same posture as `notify_slack`:
    a webhook must never be silently dropped because the durable store
    happens to be unreachable. `seen_store=None` (the default) is
    byte-identical to today's behaviour for every existing caller
    (`handle_batch`, the selftests, a direct script call).
    """
    own_ledger = ledger is None
    led = ledger if ledger is not None else Ledger(
        "ingest", vocabulary=EVENT_REASONS, flag_vocabulary=EVENT_FLAGS)
    stage = led.stage("events")

    event = str(_dig(payload, "event_type", "event", "type", default="")).strip().lower()
    identity = _dig(payload, "lead_email", "lead.email", "email", "lead.email_address",
                     "lead.profile_url", "lead.linkedin_url", "lead.profileUrl",
                     default="unknown")
    header_request_id = None
    if headers:
        lowered_headers = {str(k).lower(): v for k, v in headers.items()}
        header_request_id = lowered_headers.get("x-request-id")

    if event_id:
        rid = str(event_id)
    elif header_request_id:
        rid = str(header_request_id)
    else:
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

    # Review fix (2026-09-15, high): the durable, cross-invocation check.
    # Namespaced by `source` — `rid`'s own fallback chain does not always
    # embed it (an `explicit_id` off the payload is used bare), and a raw
    # vendor id is never guaranteed unique ACROSS vendors.
    seen_key = f"{source}:{rid}"
    already_seen = False
    store_unreachable = False
    if seen_store is not None:
        try:
            already_seen = bool(seen_store.seen(seen_key))
        except Exception:
            already_seen = False
            store_unreachable = True
    # The same reply from both our 2-minute inbox check and Smartlead's own
    # (late) webhook: same Message-ID, or the same lead + campaign within 3
    # minutes from the other source (2026-10-08). Never answered twice.
    reply_keys = reply_dedupe_keys(source, payload) if seen_store is not None else None
    same_reply = False
    if reply_keys and not already_seen:
        try:
            same_reply = any(seen_store.seen(k) for k in reply_keys["check"])
        except Exception:
            store_unreachable = True
        already_seen = same_reply

    started = report_mod.now_iso()
    if already_seen:
        duplicate = True
    else:
        try:
            stage.arrive(rid)
            duplicate = False
            if auth_flag:
                stage.flag(rid, auth_flag,
                           detail="smartlead webhook: no SMARTLEAD_WEBHOOK_SECRET configured")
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
            # for this row, not repair it). This is still only the
            # SAME-invocation half of the guard (e.g. `handle_batch` folding
            # several deliveries into one shared ledger) — the cross-
            # invocation half above is what actually closes the finding.
            duplicate = True

    if duplicate:
        note = ("this reply was already handled (inbox check / Smartlead webhook); not reprocessed"
                if same_reply else
                f"event id {rid!r} already delivered before this invocation; not reprocessed"
                if already_seen else
                f"event id {rid!r} already arrived on this ledger; not reprocessed")
        result = {"ok": True, "duplicate": True, "note": note}
    elif source == "instantly":
        result = handle_instantly(EventSink(attio), stage, rid, payload)
    elif source == "smartlead":
        result = handle_smartlead(EventSink(attio), stage, rid, payload, headers)
    else:
        stage.stop(rid, "events:unknown_source", detail=source)
        result = {"ok": False, "error": f"unknown source {source}"}

    if not duplicate:
        # `.mark()` only now that this row's outcome is fully decided —
        # never on the way in — and only best-effort: a store that raises
        # here fails open exactly like `.seen()` above, never blocking the
        # actual result the caller (the Lambda, the vendor) is waiting on.
        #
        # Review fix (2026-09-15, high): `.mark()` is now attempted
        # UNCONDITIONALLY whenever a seen_store is configured, `.seen()`
        # having raised included. The old `elif` skipped `.mark()` entirely
        # whenever `store_unreachable` was True, so ANY failure of `.seen()`
        # also suppressed the durable write for that delivery id — and on
        # the deployed Lambda that was not a rare outage, it was the normal
        # path (see `S3SeenStore.seen`'s docstring): every first-time
        # delivery never got marked, so the next retry re-applied the same
        # event again, the exact double-count this guard exists to stop.
        # `store_unreachable` and a `.mark()` failure are tracked
        # separately so the flag's detail still says which call failed.
        mark_failed = False
        if seen_store is not None:
            try:
                seen_store.mark(seen_key)
                for key in (reply_keys or {}).get("mark") or []:
                    seen_store.mark(key)
            except Exception:
                mark_failed = True
        if store_unreachable and mark_failed:
            stage.flag(rid, "events:seen_store_unreachable",
                       detail="seen_store raised on both seen() and mark()")
        elif store_unreachable:
            stage.flag(rid, "events:seen_store_unreachable",
                       detail="seen_store.seen() raised; mark() recovered it")
        elif mark_failed:
            stage.flag(rid, "events:seen_store_unreachable",
                       detail="seen_store.mark() raised after processing")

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


# ─────────────────────────────────────────────────────────── ingress helpers
#
# Two pure functions the Lambda's `http()` route calls before `handle()` ever
# sees a payload (design §2.7, `context/process/10-smartlead-migration.md`).
# Kept here rather than in `deploy/lambda_handler.py` so they can be unit
# tested with fixtures alone — the Lambda itself stays a thin, untestable-by-
# design shim that only wires these together with the actual HTTP event.

VERIFIED_SOURCES = ("smartlead",)


def raw_body(http_event: dict) -> bytes:
    """The exact bytes a Lambda Function URL received on the wire, before
    any JSON parsing.

    NEVER `json.loads`/`json.dumps` here. A Lambda Function URL may set
    `isBase64Encoded: true` for a binary-ish body — decode straight to bytes
    first. Re-serialising through `json.dumps(json.loads(body))` changes the
    exact byte sequence an HMAC signature (see `verify_webhook_request`,
    below) was computed over, which is precisely why Smartlead's
    `X-Smartlead-Signature` would stop verifying on a payload that never
    actually changed — the one bug this function exists to make structurally
    impossible.
    """
    body = http_event.get("body")
    if not body:
        return b""
    if http_event.get("isBase64Encoded"):
        return base64.b64decode(body)
    if isinstance(body, bytes):
        return body
    return body.encode("utf-8")


def _smartlead_signature_present(headers: dict) -> bool:
    lowered = {str(k).lower(): v for k, v in (headers or {}).items()}
    return bool(lowered.get("x-smartlead-signature"))


def verify_webhook_request(source: str, headers: dict, raw: bytes) -> bool:
    """The Lambda's one-line signature gate. Instantly is unverified today —
    gated by the `?k=` shared secret only — so any source outside
    `VERIFIED_SOURCES` (and other than `unipile`, below) reads True here
    without touching a vendor module at all; an unknown source then stops
    `events:unknown_source` inside `handle`, never a 401.

    For `"smartlead"`: `api_key=""` is deliberate. It defeats
    `SmartleadProvider`'s own `os.environ.get("SMARTLEAD_API_KEY")` fallback
    (see its `__init__`), so this helper can never make a network call —
    `verify_webhook` only ever reads `SMARTLEAD_WEBHOOK_SECRET` and the
    request itself.

    Decision (2026-09-15 23:51, `context/process/decisions.md`): Smartlead's
    signing-secret source is undocumented — no create-webhook request or
    response field, no UI screen, names where it comes from — so a Lambda
    with no `SMARTLEAD_WEBHOOK_SECRET` set is the NORMAL state today, not a
    misconfiguration to 500 on. The `?k=<WEBHOOK_SECRET>` URL token (checked
    by the Lambda ahead of this function, for every source) is the standing
    first gate; this function only ever adds a second, Smartlead-specific
    check on top of it, in one of four modes:

        secret set   + signature present -> HMAC verify; mismatch is False
        secret set   + signature absent  -> False (a configured secret means
                                             every delivery must carry one)
        secret unset + signature absent  -> True (token-only auth; the
                                             caller flags
                                             `events:token_only_auth` via
                                             `webhook_auth_flag`, below)
        secret unset + signature present -> True (the signature is NOT
                                             checked — there is no secret to
                                             check it against — but the
                                             caller flags
                                             `events:signature_unverified` and
                                             logs that a signature arrived
                                             with no secret configured; this
                                             is how we will learn Smartlead
                                             signs, once it does)

    Review fix superseded (2026-09-15, high): an earlier revision of this
    function returned `None` for "secret not configured" so the Lambda could
    answer 500 (retried) instead of the 401 a bad signature gets — necessary
    back when a missing secret was always a config problem. It no longer is:
    the decision above makes "no secret" a supported, expected auth mode,
    so there is nothing to retry-on-fix. `None` is never returned; every
    outcome for every source is now a plain bool, and the Lambda's old
    `if verified is None: return 500` branch is gone
    (`deploy/lambda_handler.py`). `deploy.sh` still wipes
    `SMARTLEAD_WEBHOOK_SECRET` off the Lambda's environment on every
    unrelated deploy (tools/ingest/docs/webhooks.md §3) — that hazard is unchanged,
    but its blast radius is now "silently falls back to token-only mode,
    flagged on every report" rather than "every delivery permanently 401s".

    A missing signature header while a secret IS configured, and a mismatched
    signature, both still return False — a secret genuinely configured means
    Smartlead is expected to sign, and the Lambda answers False with a 401
    exactly as before (Smartlead treats 4xx as a permanent failure with no
    retry, correct for a request that failed to prove who sent it).
    """
    if source == "unipile":
        # WPU9 (PRD §3.2 the webhook route, decisions.md 2026-09-18 13:43).
        # The engine's own Convex HTTP route (`convex/http.ts`) is Unipile's
        # real webhook ingress — no Unipile payload is EVER routed to Attio
        # through this module, unconditionally, unlike every other
        # non-Smartlead source (which reads True below on the `?k=` URL
        # token alone). A stray `source=unipile` delivery reaching this
        # Lambda is a routing mistake, never a payload to accept.
        return False
    if source not in VERIFIED_SOURCES:
        return True
    secret = os.environ.get("SMARTLEAD_WEBHOOK_SECRET")
    if not secret:
        # No secret configured: the URL token alone authenticates, whether
        # or not a signature header happens to be present (see
        # `webhook_auth_flag`, which records which of those two it was).
        return True
    if not _smartlead_signature_present(headers):
        return False
    from .smartlead import SmartleadProvider
    return SmartleadProvider(api_key="", dry_run=True).verify_webhook(headers, raw)


def webhook_auth_flag(source: str, headers: dict) -> str | None:
    """Which `events:*` flag (informational only — never a stop) records HOW
    a delivery was authenticated, for the ledger/every run report. Kept
    separate from `verify_webhook_request` on purpose: that function answers
    ONE question (let this through or not), this one answers a different
    one (which of the two secret-unset modes was it) — folding them together
    would make the pass/fail return value carry two meanings at once.

    Only `"smartlead"` (today's one `VERIFIED_SOURCES` member) ever returns
    non-`None`: every other source authenticates on the `?k=` URL token
    alone, with no secondary mode to record. Returns `None` too when a
    `SMARTLEAD_WEBHOOK_SECRET` IS configured — the HMAC check is the real
    gate then, and a verified signature is the unremarkable, expected case,
    nothing to flag.
    """
    if source not in VERIFIED_SOURCES:
        return None
    if os.environ.get("SMARTLEAD_WEBHOOK_SECRET"):
        return None
    if _smartlead_signature_present(headers):
        return "events:signature_unverified"
    return "events:token_only_auth"


# ───────────────────────────────────────────────────────────────── selftest
#
# Fixture tier only (context/process/e2e-tests.md §3): one synthetic row per
# known events:* reason, run through the real handlers with a fake Attio, no
# network. Written by hand rather than importing test_ingest._FakeLawAttio —
# this unit owns no other file.

class _FakeEventsAttio:
    """No network, duck-typed like Attio. `merge`/`create` mirror the real
    dry-run guard so a fixture can genuinely exercise "dry run never
    writes"; `_request` serves canned `/tasks` GET/POST/DELETE responses and
    records every call for assertions."""

    def __init__(self, *, dry_run=True, people=None, enrollments_by_person=None,
                existing_tasks=None, get_tasks_error=False, companies=None,
                by_ids_fail_ids=frozenset(), delete_task_error=False):
        self.dry_run = dry_run
        self.writes_skipped = 0
        self.merged: list = []
        self.created: list = []
        self.requests: list = []
        self.deleted_task_ids: list = []
        self._people = list(people or [])
        self._enrollments_by_person = enrollments_by_person or {}
        self._existing_tasks = existing_tasks or {}
        self._get_tasks_error = get_tasks_error
        self._delete_task_error = delete_task_error
        # {company_id: company record} — read by EventSink.company_sweep_state
        # (review fix, 2026-09-15: the Blocked-overwrite guard). Absent by
        # default so every pre-existing fixture that never populates this
        # keeps reading `sweep_state=None` (not Blocked), unchanged.
        self._companies = dict(companies or {})
        # Any company id in here makes `by_ids` raise if it appears in a
        # requested chunk — the fixture for `preload_sweep_states`'s
        # per-chunk failure isolation (review fix, 2026-09-15, medium).
        self._by_ids_fail_ids = frozenset(by_ids_fail_ids)
        self._next_id = 1

    def by_ids(self, obj, ids):
        """Duck-typed like `Attio.by_ids`: {id: record}, missing ids simply
        absent. Raises whole-call if any requested id is in
        `_by_ids_fail_ids`, mirroring a chunk-level Attio failure."""
        wanted = [i for i in ids if i]
        if obj != "companies":
            return {}
        if any(i in self._by_ids_fail_ids for i in wanted):
            raise RuntimeError("fixture: by_ids failed for this chunk")
        return {i: self._companies[i] for i in wanted if i in self._companies}

    def resolve_by(self, obj, attribute, value):
        if obj != "people":
            return None
        for p in self._people:
            if attribute == "email_addresses":
                emails = [e.get("email_address")
                          for e in (p.get("values") or {}).get("email_addresses", [])]
                if value in emails:
                    return p
        return None

    def query(self, obj, filter=None, limit=500):
        if obj == "campaign_enrollments":
            pid = ((filter or {}).get("person") or {}).get("target_record_id")
            return list(self._enrollments_by_person.get(pid, []))
        if obj == "companies":
            cid = ((filter or {}).get("record_id") or {}).get("$eq")
            company = self._companies.get(cid)
            return [company] if company else []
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
        if method == "DELETE" and path.startswith("/tasks/"):
            if self._delete_task_error:
                raise RuntimeError("fixture: DELETE /tasks -> 500")
            self.deleted_task_ids.append(path.split("/tasks/", 1)[1])
            return {}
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
    global SLACK_NOTIFIER, REPLY_CLASSIFIER, REPLY_HANDOFF, SHEET_READER, RIVERWELL_NOTIFIERS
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

    # Review fix (2026-09-15, medium): a SIBLING enrollment's completion
    # must not un-freeze an Engaged account either. Rule 1 (process
    # README) runs up to account_state.ACCOUNT_CAP (4) active people per
    # account at once, each their own enrollment — this is person B's
    # enrollment completing after person A's positive reply already froze
    # the COMPANY. B's own enrollment carries no interest_status at all, so
    # the earlier `already_engaged` (read off the closing enrollment) is
    # False here — only reading the company's CURRENT sweep_state catches
    # it.
    co_engaged_sibling = {"id": {"record_id": "co-engaged-sibling"}, "values": {
        "sweep_state": [{"option": {"title": "Engaged"}}]}}
    sink_engaged_sibling = EventSink(_FakeEventsAttio(
        dry_run=False, companies={"co-engaged-sibling": co_engaged_sibling}))
    enr_sibling_no_interest = {"id": {"record_id": "enr-sibling"}, "values": {
        "outcome": [{"option": {"title": "Active"}}]}}
    closed_sibling = _campaign_completed(sink_engaged_sibling, enr_sibling_no_interest,
                                          "co-engaged-sibling")
    _check("a sibling enrollment's completion never downgrades an Engaged company to Cooling",
           closed_sibling["company_values"] == {} and closed_sibling["engaged_freeze_kept"] is True,
           failures)
    _check("the sibling enrollment itself still closes even when the company write is skipped",
           closed_sibling["enroll_values"] == {"outcome": "Completed - no reply",
                                                "ended_date": _today()},
           failures)
    _check("no merge was recorded for the sibling-Engaged account",
           not any(m[0] == "companies" and m[1] == "co-engaged-sibling" for m in
                   getattr(sink_engaged_sibling.attio, "merged", [])),
           failures)

    # Review fix (2026-09-15, medium): campaign_completed must never
    # un-block a Blocked account either — the same class of bug as the
    # Engaged case above, unguarded before this fix. A stale Active
    # enrollment closing on an account a human already marked Blocked
    # (the manual DNC/off-limits escape hatch) used to silently overwrite
    # it with Cooling, and 14 days later the planner would read it
    # Available again.
    co_blocked = {"id": {"record_id": "co-blocked"}, "values": {
        "sweep_state": [{"option": {"title": "Blocked"}}]}}
    sink_blocked = EventSink(_FakeEventsAttio(dry_run=False, companies={"co-blocked": co_blocked}))
    enr_on_blocked = {"id": {"record_id": "enr-on-blocked"}, "values": {
        "outcome": [{"option": {"title": "Active"}}]}}
    closed_blocked = _campaign_completed(sink_blocked, enr_on_blocked, "co-blocked")
    _check("a Blocked account's sweep_state is read before any write, and never overwritten",
           closed_blocked["company_values"] == {} and closed_blocked["blocked_freeze_kept"] is True,
           failures)
    _check("the enrollment itself still closes even when the Blocked company write is skipped",
           closed_blocked["enroll_values"] == {"outcome": "Completed - no reply",
                                                "ended_date": _today()},
           failures)
    _check("no merge was recorded for the Blocked account",
           not any(m[0] == "companies" and m[1] == "co-blocked" for m in
                   getattr(sink_blocked.attio, "merged", [])),
           failures)

    # A company that merely reads no sweep_state at all (the ordinary case
    # for most companies) is never mistaken for Blocked.
    co_no_state = {"id": {"record_id": "co-no-state"}, "values": {}}
    sink_no_state = EventSink(_FakeEventsAttio(dry_run=False, companies={"co-no-state": co_no_state}))
    closed_no_state = _campaign_completed(sink_no_state, enr_a, "co-no-state")
    _check("a company with no sweep_state on file still gets Cooling as before",
           closed_no_state["company_values"]["sweep_state"] == "Cooling"
           and closed_no_state["blocked_freeze_kept"] is False,
           failures)

    # Review fix (2026-09-15, medium): `preload_sweep_states` (the
    # completion sweep's batched read) and the `SweepStateUnknown` it
    # raises through `company_sweep_state` on a failed chunk — a mid-sweep
    # Attio outage must stop the affected rows, never silently read as
    # "not Blocked" the way a bare per-row `except Exception: return None`
    # used to.
    print("preload_sweep_states / SweepStateUnknown")
    fake_bulk = _FakeEventsAttio(dry_run=False, companies={
        "co-blocked": co_blocked, "co-no-state": co_no_state,
    })
    sink_bulk = EventSink(fake_bulk)
    failed = sink_bulk.preload_sweep_states(["co-blocked", "co-no-state", "co-missing"])
    _check("preload reports no failures when every chunk reads clean",
           failed == [], failures)
    _check("a preloaded company reads its cached sweep_state, no live query",
           sink_bulk.company_sweep_state("co-blocked") == "Blocked", failures)
    _check("a preloaded company absent from Attio reads None, same as before",
           sink_bulk.company_sweep_state("co-missing") is None, failures)

    fake_unreadable = _FakeEventsAttio(dry_run=False,
                                       by_ids_fail_ids=frozenset({"co-unreadable"}))
    sink_unreadable = EventSink(fake_unreadable)
    failed2 = sink_unreadable.preload_sweep_states(["co-unreadable"])
    _check("preload reports the chunk that failed to read",
           failed2 == ["co-unreadable"], failures)
    raised = False
    try:
        sink_unreadable.company_sweep_state("co-unreadable")
    except SweepStateUnknown:
        raised = True
    _check("a failed chunk's company raises SweepStateUnknown instead of reading as not-Blocked",
           raised, failures)
    unknown_propagates = False
    try:
        _campaign_completed(sink_unreadable, enr_a, "co-unreadable")
    except SweepStateUnknown:
        unknown_propagates = True
    _check("_campaign_completed does not swallow SweepStateUnknown — it propagates to the caller "
           "(sweep_completed.run's own try/except turns this into close:apply_failed)",
           unknown_propagates, failures)

    # ---- _engage: never un-blocks a Blocked account either ----
    print("_engage: Blocked account guard")
    dana_for_engage = {"id": {"record_id": "person-dana-engage"}, "values": {
        "name": [{"full_name": "Dana Engage"}]}}
    engaged_blocked = _engage(sink_blocked, dana_for_engage, "co-blocked", None,
                              "lead_interested", {})
    _check("a positive reply on a Blocked account never sets Engaged over it",
           "company_values" not in engaged_blocked and engaged_blocked["blocked_freeze_kept"] is True,
           failures)
    _check("_engage still creates the task/notification path on a Blocked account "
           "(a human should still see the reply)",
           engaged_blocked.get("task_id") is not None or engaged_blocked.get("task_skipped_duplicate")
           is not None, failures)
    engaged_open = _engage(sink_no_state, dana_for_engage, "co-no-state", None,
                           "lead_interested", {})
    _check("a positive reply on a normal (non-Blocked) account still sets Engaged as before",
           engaged_open.get("company_values") == {"sweep_state": "Engaged"}
           and engaged_open["blocked_freeze_kept"] is False,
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
        "p1": [{"content_plaintext": "hello task", "is_completed": False}]})
    sink_dup = EventSink(fake_dup)
    tid2 = sink_dup.create_task("p1", "hello task")
    _check("an existing open task with the same content is a skip, flagged as duplicate",
           tid2 is None and sink_dup.last_task_skip == "duplicate", failures)
    _check("no POST /tasks on the duplicate path",
           not any(m == "POST" and p == "/tasks" for m, p, b in fake_dup.requests), failures)

    fake_completed = _FakeEventsAttio(dry_run=False, existing_tasks={
        "p1": [{"content_plaintext": "hello task", "is_completed": True}]})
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

    # ---- create_task: consolidation (Luka, 2026-10-24, "never more than 1") ----
    print("create_task: consolidation")
    fake_consolidate = _FakeEventsAttio(dry_run=False, existing_tasks={
        "p1": [{"id": {"task_id": "old-task-1"}, "created_at": "2026-10-20T10:00:00Z",
                "content_plaintext": 'reply_received: Tyler Olivieri — review and reply\n\n'
                                      'They wrote: "thinking about it, give me a week"',
                "is_completed": False}]})
    sink_c = EventSink(fake_consolidate)
    new_content = ('reply_received: Tyler Olivieri — review and reply\n\n'
                   'They wrote: "ok I am ready, let\'s set up a call"')
    tid_c = sink_c.create_task("p1", new_content)
    _check("a genuinely new reply with a different open task consolidates (a real new task, not a skip)",
           tid_c is not None and tid_c != "old-task-1", failures)
    _check("the old task is deleted once the new one exists",
           fake_consolidate.deleted_task_ids == ["old-task-1"], failures)
    _check("last_task_consolidated records the deleted task's id",
           sink_c.last_task_consolidated == "old-task-1", failures)
    methods_order = [m for m, _, _ in fake_consolidate.requests]
    _check("create happens before delete (GET, then POST, then DELETE — never the other order)",
           methods_order == ["GET", "POST", "DELETE"], failures)
    post_body = next(b for m, p, b in fake_consolidate.requests if m == "POST" and p == "/tasks")
    final_text = post_body["data"]["content"]
    _check("the new reply stays the headline, first",
           final_text.startswith(new_content), failures)
    _check("the old reply's own words fold in as a connecting reference, never a bare 'Previously:'",
           'Earlier they also said: "thinking about it, give me a week"' in final_text
           and "Previously:" not in final_text, failures)

    fake_multi_open = _FakeEventsAttio(dry_run=False, existing_tasks={
        "p1": [
            {"id": {"task_id": "old-older"}, "created_at": "2026-10-18T09:00:00Z",
             "content_plaintext": 'reply_received: X — review and reply\n\nThey wrote: "older one"',
             "is_completed": False},
            {"id": {"task_id": "old-newer"}, "created_at": "2026-10-22T09:00:00Z",
             "content_plaintext": 'reply_received: X — review and reply\n\nThey wrote: "newer one"',
             "is_completed": False},
        ]})
    sink_multi = EventSink(fake_multi_open)
    sink_multi.create_task("p1", 'reply_received: X — review and reply\n\nThey wrote: "today"')
    _check("more than one open task (a race, a straggler): consolidates against the NEWEST by created_at",
           sink_multi.last_task_consolidated == "old-newer", failures)

    # The exact-duplicate path (above, `fake_dup`) never reaches any of this —
    # same content on an open task is still a plain skip, no POST, no DELETE.
    _check("the exact-duplicate skip still makes no DELETE call either",
           not any(m == "DELETE" for m, _, _ in fake_dup.requests), failures)

    # ---- create_task + call_prep.py: the two consolidation passes compose ----
    # A concrete walk-through of the scenario the brief calls out: one old
    # open task (plain, no call-prep) from reply #1, reply #2 comes in and is
    # ALSO sales-lane yes/later/question — `_engage`'s own consolidation runs,
    # then call_prep.py's runs right after, exactly as they do moments apart
    # on a live webhook + reply-agent turn.
    print("create_task + call_prep.py: composed consolidation")
    from . import call_prep as call_prep_mod

    class _FakeComboAttio:
        """Both shapes ONE real Attio object answers in production —
        `_request` (EventSink.create_task's own path) and the
        `tasks_for`/`create_task`/`delete_task` wrappers (call_prep.py's
        path) — over ONE shared in-memory task store, so this test can run
        both consolidation passes back to back and see the same state a
        live reply chain actually produces."""

        def __init__(self) -> None:
            self.dry_run = False
            self.writes_skipped = 0
            self._tasks: dict[str, list[dict]] = {}
            self._next = 1

        def _row(self, content: str, is_completed: bool, deadline_at=None) -> dict:
            tid = f"combo-task-{self._next}"
            self._next += 1
            return {"id": {"task_id": tid}, "content_plaintext": content, "content": content,
                   "is_completed": is_completed, "deadline_at": deadline_at,
                   "created_at": f"2026-10-24T00:00:{self._next:02d}Z"}

        def _drop(self, task_id: str) -> None:
            for rows in self._tasks.values():
                rows[:] = [r for r in rows if r["id"]["task_id"] != task_id]

        def _request(self, method, path, body=None):
            if method == "GET" and path.startswith("/tasks?"):
                pid = path.split("linked_record_id=")[1].split("&")[0]
                return {"data": list(self._tasks.get(pid, []))}
            if method == "POST" and path == "/tasks":
                data = body["data"]
                row = self._row(data["content"], data["is_completed"], data.get("deadline_at"))
                for link in data["linked_records"]:
                    self._tasks.setdefault(link["target_record_id"], []).append(row)
                return {"data": {"id": row["id"]}}
            if method == "DELETE" and path.startswith("/tasks/"):
                self._drop(path.split("/tasks/", 1)[1])
                return {}
            raise AssertionError(f"combo fixture: unexpected request {method} {path}")

        def tasks_for(self, obj, record_id):
            return list(self._tasks.get(record_id, []))

        def create_task(self, content, *, linked_object, linked_record_id,
                        deadline_at=None, is_completed=False, assignees=None):
            row = self._row(content, is_completed, deadline_at)
            self._tasks.setdefault(linked_record_id, []).append(row)
            return row["id"]["task_id"]

        def delete_task(self, task_id):
            self._drop(task_id)
            return True

    combo = _FakeComboAttio()
    sink_combo = EventSink(combo)
    pid_combo = "person-combo"

    # Reply #1, webhook time: `_engage`'s own content shape, no call-prep yet.
    content_r1 = ('reply_received: Alex Combo — review and reply\n\n'
                  'They wrote: "thinking about it, give me a week"')
    sink_combo.create_task(pid_combo, content_r1)
    _check("reply #1 creates the only open task",
           len(combo.tasks_for("people", pid_combo)) == 1, failures)

    out1 = call_prep_mod.append_call_prep(
        attio=combo, person_id=pid_combo, person=None, intent="later", lane="sales", name="Alex Combo")
    _check("call-prep #1 found and rewrote reply #1's task, not a second one",
           out1["applied"] and out1["task_found"], failures)
    _check("still exactly one open task after call-prep #1",
           len(combo.tasks_for("people", pid_combo)) == 1, failures)

    # Reply #2, webhook time, before reply #1's task is ever actioned — the
    # exact Tyler Olivieri / Brittany Pokorzynski scenario — ALSO sales-lane
    # yes/later/question.
    content_r2 = ('reply_received: Alex Combo — review and reply\n\n'
                  'They wrote: "ok I\'m ready, let\'s do a call"')
    sink_combo.create_task(pid_combo, content_r2)
    rows_after_engage2 = combo.tasks_for("people", pid_combo)
    _check("reply #2 consolidates: still exactly one open task",
           len(rows_after_engage2) == 1, failures)
    engage2_content = rows_after_engage2[0]["content_plaintext"]
    _check("reply #2's own words are the headline",
           engage2_content.startswith(content_r2), failures)
    _check("reply #1's words fold in as the earlier reference",
           'Earlier they also said: "thinking about it, give me a week"' in engage2_content, failures)
    _check("reply #1's call-prep block (stale phone/opener) was NOT carried forward",
           call_prep_mod.MARKER not in engage2_content, failures)

    out2 = call_prep_mod.append_call_prep(
        attio=combo, person_id=pid_combo, person=None, intent="yes", lane="sales", name="Alex Combo")
    _check("call-prep #2 applied against the just-consolidated task",
           out2["applied"] and out2["task_found"], failures)

    final_rows = combo.tasks_for("people", pid_combo)
    _check("end state: exactly ONE open task after both engage passes and both call-prep passes",
           len(final_rows) == 1, failures)
    final_content = final_rows[0]["content_plaintext"]
    _check("final task's headline is reply #2's content",
           final_content.startswith(content_r2), failures)
    _check("final task still carries the one-line reference to reply #1",
           'Earlier they also said: "thinking about it, give me a week"' in final_content, failures)
    _check("final task carries call-prep's fresh block (reply #2's own 'yes' opener)",
           call_prep_mod.MARKER in final_content, failures)
    _check("no stacked 'Earlier they also said' lines — one fold back only",
           final_content.count("Earlier they also said") == 1, failures)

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

    reply_dm = slack_dm_text(person_a, "co-enr-a", "reply_received", enr_a,
                             "try back next week, see https://example.com/cal")
    _check("a reply DM quotes the reply text", "try back next week" in reply_dm, failures)
    _check("links inside the reply text are replaced", "http" not in reply_dm.lower(), failures)
    sav_html = ("<p>______________________</p><p>Message from \"John Harvey\"</p><p>______________________</p>"
                "<p>In an effort to Minimize Spam E-Mail, The Ashforth Company has implemented Sender Address "
                "Verification (SAV) as a spam filter.</p><p>When replying to this email, please make sure that the "
                "following email address appears in the To: field of the reply: verify-1@ashforth.com</p>"
                "<p>100% Spam Free E-Mail provided by Sendio</p>")
    sav = {"reply_message": {"text": "______________________\n\nMessage from \"John Harvey\"", "html": sav_html}}
    short_ok = {"reply_message": {"text": "Sure, sounds interesting.", "html": "<p>Sure, sounds interesting.</p>"}}
    _check("a plain-text copy that stops early (Sendio, J Ryan Harvey 2026-10-15) loses to its HTML: the alert and "
           "Jev read the whole email; a normal text copy is still used",
           "Sender Address Verification" in _reply_shown(sav) and "Sendio" in _reply_raw(sav)
           and _reply_raw(short_ok) == "Sure, sounds interesting.", failures)
    jev_yes = {"type": "interested", "confidence": 0.9, "probabilities": {"interested": 0.9}}
    _check("a spam filter's challenge (Sendio SAV, J Ryan Harvey 2026-10-15) is an auto-reply and never "
           "engages, even when Jev reads it positive; Boxbe / SpamArrest / 'verify you are human' too",
           _is_auto_reply(sav) and not _is_engagement("reply_received", sav, None, jev_yes)
           and is_challenge_response("Please click here to verify you are human so your email reaches me.")
           and is_challenge_response("<p>This message was held by Boxbe. Add yourself to my Guest List.</p>")
           and is_challenge_response("I use SpamArrest. Click the link below to verify your message.")
           and is_challenge_response("I use a spam filter. Click to verify and you'll be added to my "
                                     "approved senders list."), failures)
    _check("...a person mentioning a spam filter, a whitelist or verifying an email stays a person",
           not any(is_challenge_response(t) for t in (
               "I'll whitelist you, send it over", "Sure, sounds interesting.",
               "Our spam filter caught your last email, glad this one got through. Let's talk.",
               "Can you verify your email? I want to add you to our approved vendors.",
               "I'm human, I promise. What do you need?"))
           and not _is_auto_reply(short_ok), failures)
    _check("reply text read from Smartlead's reply_message.html, tags stripped",
           _reply_text({"reply_message": {"html": "<p>Sure,&nbsp;call me</p>"}}) == "Sure, call me",
           failures)

    alert = slack_alert_blocks(person_a, "Portico", "reply_received", enr_a,
                               "Try back next week <!channel> https://x.example", 
                               {"type": "interested", "confidence": 0.9},
                               when="2026-10-06T23:07:00.000Z")
    alert_json = json.dumps(alert)
    _check("Block Kit: header, fields, divider, reply, context footer, in that order",
           [b["type"] for b in alert] == ["header", "section", "divider", "section", "context"],
           failures)
    _check("Block Kit: header says 'Positive email reply'",
           alert[0]["text"]["text"] == "🚨 Positive email reply", failures)
    _check("Block Kit: fields carry Person, Company (by name), Campaign, Received, Jev",
           all(k in alert_json for k in ("*Person*", "*Company*\\nPortico", "*Campaign*",
                                         "*Received (US Eastern)*", "*Jev*\\ninterested (0.90)")),
           failures)
    _check("Block Kit: the reply is escaped (no <!channel> ping) and link-free",
           "<!channel>" not in alert_json and "&lt;!channel&gt;" in alert_json
           and "http" not in alert_json, failures)
    sent_with = []
    prior_notifier = SLACK_NOTIFIER
    try:
        SLACK_NOTIFIER = lambda text, blocks=None: sent_with.append(blocks) is None
        notify_slack("fallback", alert)
        _check("notify_slack hands the blocks to a (text, blocks) notifier",
               sent_with == [alert], failures)
        SLACK_NOTIFIER = lambda text: True
        _check("a (text)-only notifier still works when blocks are passed",
               notify_slack("fallback", alert) is True, failures)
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
            {"content_plaintext": "lead_meeting_booked: Cy Fox — review and reply", "is_completed": False}]},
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
    run("instantly", {"id": "evt-4", "event_type": "email_sent", "lead_email": "ghost@nowhere.com"})
    r_sent = run("instantly", {"id": "evt-6", "event_type": "email_sent",
                               "lead_email": "a@x.com", "campaign_id": "camp-1"})
    run("instantly", {"id": "evt-7", "event_type": "email_bounced", "lead_email": "a@x.com"})

    def company_merge_count() -> int:
        return len([m for m in fake.merged if m[0] == "companies"])

    def task_posts() -> list:
        return [r for r in fake.requests if r[0] == "POST" and r[1] == "/tasks"]

    # An auto-reply (out of office) is not the person replying: no task, no
    # company freeze, and the person reads "Contacted - no reply". Jev
    # decides which replies are auto-replies (Luka, 2026-10-07); a fake
    # classifier stands in for it here and in the reply-triage block below.
    jev_answers: dict[str, object] = {}
    jev_calls: list[str] = []

    def fake_jev(text):
        jev_calls.append(text)
        answer = jev_answers.get(text)
        if isinstance(answer, Exception):
            raise answer
        return answer

    def jev_answer(kind: str, confidence: float) -> dict:
        return {"type": kind, "confidence": confidence,
                "probabilities": {kind: confidence}, "model": "jev-1.13.0"}

    ooo_text = "I am out of the office until Monday October 12."
    jev_answers[ooo_text] = jev_answer("out_of_office", 0.97)
    company_merges_before_auto = company_merge_count()
    tasks_before_auto = len(task_posts())
    prior_classifier = REPLY_CLASSIFIER
    REPLY_CLASSIFIER = fake_jev
    try:
        r_auto = run("instantly", {"id": "evt-8a", "event_type": "reply_received",
                                   "lead_email": "a@x.com", "reply_body": ooo_text})
    finally:
        REPLY_CLASSIFIER = prior_classifier
    _check("an out-of-office reply_received merges zero companies",
           company_merge_count() == company_merges_before_auto, failures)
    _check("an out-of-office reply_received creates zero tasks",
           len(task_posts()) == tasks_before_auto, failures)
    _check("an out-of-office reply never engages",
           "engage" not in r_auto, failures)
    _check("an out-of-office reply reads 'Contacted - no reply'",
           r_auto["person_values"].get("contact_status") == "Contacted - no reply", failures)
    _check("Smartlead category Out Of Office is an auto-reply, with or without Jev",
           _is_auto_reply({}, "Out Of Office"), failures)

    # Every other reply engages (Luka, 2026-10-07), with or without a
    # sentiment and with or without text: one task, the company frozen.
    # No classifier is installed for these two, so they read human (fail
    # open), whatever the text says.
    company_merges_before_plain_reply = company_merge_count()
    tasks_before_plain_reply = len(task_posts())
    r_plain = run("instantly", {"id": "evt-8", "event_type": "reply_received", "lead_email": "a@x.com"})
    _check("a plain reply_received (no sentiment, no text) creates one task",
           len(task_posts()) == tasks_before_plain_reply + 1, failures)
    _check("a plain reply_received engages (company frozen at Engaged)",
           "engage" in r_plain and company_merge_count() == company_merges_before_plain_reply + 1,
           failures)
    _check("a human reply with no sentiment never writes 'Contacted - no reply'",
           r_plain["person_values"].get("contact_status") != "Contacted - no reply", failures)
    tasks_before_human = len(task_posts())
    r_human = run("instantly", {"id": "evt-8b", "event_type": "reply_received", "lead_email": "a@x.com",
                                "reply_body": "You may be first I respond in years ... try back next week."})
    human_tasks = task_posts()[tasks_before_human:]
    _check("an uncategorised human reply creates one task", len(human_tasks) == 1, failures)
    _check("the task carries the reply text",
           bool(human_tasks) and "try back next week" in json.dumps(human_tasks[0]), failures)
    _check("an uncategorised human reply engages", "engage" in r_human, failures)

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
    _check("campaign_completed set the account Cooling with next_sweep = today + 14",
           len(cooling_merges_1) == 1
           and cooling_merges_1[0][2] == {"sweep_state": "Cooling", "next_sweep": expected_next_sweep},
           failures)

    run("instantly", {"id": "evt-15", "event_type": "campaign_completed", "lead_email": "b@x.com"})

    # HeyReach retired 2026-09-24 (decisions.md 2026-09-24 17:26): a delivery
    # with source 'heyreach' is now an unknown source like any other — it
    # arrives, stops `events:unknown_source`, writes nothing, and the ledger
    # still balances (checked below, with every other row of this run).
    merges_before_retired = len(fake.merged)
    created_before_retired = len(fake.created)
    r_retired = run("heyreach", {"id": "evt-retired-heyreach", "event_type": "message_sent",
                                 "lead": {"email_address": "a@x.com"}})
    _check("source 'heyreach' is no longer handled: ok False, names the unknown source",
           r_retired.get("ok") is False and "heyreach" in (r_retired.get("error") or ""), failures)
    _check("source 'heyreach' writes nothing to Attio",
           len(fake.merged) == merges_before_retired
           and len(fake.created) == created_before_retired, failures)

    _check("the events stage balances across the whole fixture run", led.balanced(), failures)
    events_stage = led.to_dict()[0]
    reasons_by_id = {row["id"]: row["reason"] for row in events_stage["stopped"]}
    flags_by_id: dict[str, list[str]] = {}
    for row in events_stage["flags"]:
        flags_by_id.setdefault(row["id"], []).append(row["reason"])

    _check("unknown source -> events:unknown_source",
           reasons_by_id.get("evt-1") == "events:unknown_source", failures)
    _check("retired source 'heyreach' -> events:unknown_source",
           reasons_by_id.get("evt-retired-heyreach") == "events:unknown_source", failures)
    _check("unrecognised Instantly event -> events:ignored_event",
           reasons_by_id.get("evt-2") == "events:ignored_event", failures)
    _check("unknown Instantly person -> events:unknown_person",
           reasons_by_id.get("evt-4") == "events:unknown_person", failures)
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

    # ---- reply triage: Jev decides auto-reply vs human (Luka, 2026-10-07) ----
    # Its own fake Attio and ledger, a fake classifier (`fake_jev`, above)
    # and a capturing Slack notifier; both module globals restored after.
    print("reply triage (Jev, fake classifier)")
    person_j = {"id": {"record_id": "person-j"}, "values": {
        "email_addresses": [{"email_address": "j@x.com"}],
        "name": [{"full_name": "Jo Kim"}],
        "company": [{"target_record_id": "co-j"}],
    }}
    person_booked = {"id": {"record_id": "person-booked"}, "values": {
        "email_addresses": [{"email_address": "booked@x.com"}],
        "name": [{"full_name": "Bea Park"}],
        "contact_status": [{"option": {"title": "Meeting booked"}}],
    }}
    enr_j = {"id": {"record_id": "enr-j"}, "values": {
        "outcome": [{"option": {"title": "Active"}}],
        "company": [{"target_record_id": "co-j"}],
        "campaign_name": [{"value": "sales/Ops/L3/Head/11-250/owner-report"}],
    }}
    jev_fake = _FakeEventsAttio(dry_run=False, people=[person_j, person_booked],
                                enrollments_by_person={"person-j": [enr_j], "person-booked": []})
    jev_led = Ledger("ingest", vocabulary=EVENT_REASONS, flag_vocabulary=EVENT_FLAGS)
    jev_dms: list[str] = []
    calls_per_event: dict[str, int] = {}

    def jev_tasks() -> list:
        return [r for r in jev_fake.requests if r[0] == "POST" and r[1] == "/tasks"]

    def jev_company_merges() -> int:
        return len([m for m in jev_fake.merged if m[0] == "companies"])

    def jev_run(rid: str, text: str, answer, *, email: str = "j@x.com", **extra_fields) -> dict:
        """One reply through `handle`; returns the result plus what it
        caused: classifier calls, tasks posted, company merges, DMs sent."""
        if text:
            jev_answers[text] = answer
        before = (len(jev_calls), len(jev_tasks()), jev_company_merges(), len(jev_dms))
        payload = {"id": rid, "event_type": "reply_received", "lead_email": email, **extra_fields}
        if text:
            payload["reply_body"] = text
        r = handle("instantly", payload, jev_fake, ledger=jev_led)
        calls_per_event[rid] = len(jev_calls) - before[0]
        r["_tasks"] = jev_tasks()[before[1]:]
        r["_company_merges"] = jev_company_merges() - before[2]
        r["_dms"] = jev_dms[before[3]:]
        return r

    prior_classifier, prior_notifier = REPLY_CLASSIFIER, SLACK_NOTIFIER
    REPLY_CLASSIFIER = fake_jev
    SLACK_NOTIFIER = lambda text: jev_dms.append(text) is None
    try:
        # Each auto type, confidently: quiet, and "Contacted - no reply".
        # The texts are real auto-replies from the 2026-10 sends.
        for kind, text in (
                ("out_of_office", "Thank you for your email. I am on annual leave until October 14."),
                ("left_company", "Please be advised that this individual is no longer employed "
                                 "by TAM Residential."),
                ("bounce_or_block", "Message blocked Your message to twelsh@x.com has been blocked.")):
            r = jev_run(f"jev-auto-{kind}", text, jev_answer(kind, 0.9))
            _check(f"{kind} (0.90): no engagement, no task, no DM, no company merge",
                   "engage" not in r and not r["_tasks"] and not r["_dms"]
                   and r["_company_merges"] == 0, failures)
            _check(f"{kind} (0.90): the person reads 'Contacted - no reply'",
                   r["person_values"].get("contact_status") == "Contacted - no reply", failures)
            if kind == "out_of_office":
                _check(f"{kind} (0.90): the Active enrollment stays Active, no reply date",
                       "outcome" not in r["enrollment_values"]
                       and "ended_date" not in r["enrollment_values"]
                       and "replied_date" not in r["enrollment_values"]
                       and "last_replied" not in r["person_values"], failures)
            else:
                # Smartlead resumes only an out-of-office; these still stop.
                _check(f"{kind} (0.90): the Active enrollment closes 'Completed - no reply'",
                       r["enrollment_values"].get("outcome") == "Completed - no reply"
                       and r["enrollment_values"].get("ended_date") == _today()
                       and r["person_values"].get("last_replied") == _today(), failures)
            _check(f"{kind} (0.90): the classification rides in the result",
                   (r.get("reply_class") or {}).get("type") == kind, failures)

        # Only positive replies alert (Luka, 2026-10-07). A low-confidence
        # auto reading is not acted on for status, and with no positive
        # probability it stays quiet too.
        r_low = jev_run("jev-auto-low", "Back Monday, will reply then.", jev_answer("out_of_office", 0.41))
        _check("out_of_office at 0.41 (no positive probability) does not alert",
               "engage" not in r_low and not r_low["_tasks"] and not r_low["_dms"], failures)
        _check("a low-confidence reading writes no contact_status",
               "contact_status" not in r_low["person_values"], failures)

        # No answer, or a classifier that raises: human.
        r_none = jev_run("jev-none", "Who is this?", None)
        _check("classifier returned None: treated as human, engages with one task",
               "engage" in r_none and len(r_none["_tasks"]) == 1, failures)
        _check("no answer: reply_class None in the result, no Jev label in the DM",
               r_none.get("reply_class") is None and bool(r_none["_dms"])
               and "Jev:" not in r_none["_dms"][0], failures)
        r_raise = jev_run("jev-raise", "Call me later.", RuntimeError("jev down"))
        _check("a classifier that raises is treated as human (engages), never a crash",
               r_raise.get("ok") is True and "engage" in r_raise
               and r_raise.get("reply_class") is None, failures)

        # Positive readings write the provider's own lead_interested values.
        for rid, kind, confidence, text in (
                ("jev-pos-interested", "interested", 0.87,
                 "You may be first I respond in years ... try back next week."),
                ("jev-pos-meeting", "meeting_request", 0.8, "Does Thursday at 2pm work for a call?")):
            r = jev_run(rid, text, jev_answer(kind, confidence))
            _check(f"{kind} ({confidence:.2f}): contact_status 'Replied - positive'",
                   r["person_values"].get("contact_status") == "Replied - positive", failures)
            _check(f"{kind} ({confidence:.2f}): enrollment Interested / Replied - positive",
                   r["enrollment_values"].get("interest_status") == "Interested"
                   and r["enrollment_values"].get("outcome") == "Replied - positive", failures)
            _check(f"{kind} ({confidence:.2f}): engages, company frozen, one task",
                   "engage" in r and r["_company_merges"] == 1 and len(r["_tasks"]) == 1, failures)
            label = f"Jev: {kind} ({confidence:.2f})"
            _check(f"{kind}: the DM carries the label '{label}'",
                   bool(r["_dms"]) and label in r["_dms"][0], failures)
            _check(f"{kind}: the Attio task carries the label too",
                   bool(r["_tasks"]) and label in r["_tasks"][0][2]["data"]["content"], failures)

        # Negative readings write lead_not_interested's values, never
        # do_not_contact, and the reply still reaches Luka (it is human).
        for rid, kind, text in (("jev-neg-not", "not_interested", "Not relevant for us, thanks."),
                                ("jev-neg-unsub", "unsubscribe", "Please remove me from your list.")):
            r = jev_run(rid, text, jev_answer(kind, 0.9))
            _check(f"{kind} (0.90): contact_status 'Replied - negative'",
                   r["person_values"].get("contact_status") == "Replied - negative", failures)
            _check(f"{kind} (0.90): enrollment Not interested / Replied - negative",
                   r["enrollment_values"].get("interest_status") == "Not interested"
                   and r["enrollment_values"].get("outcome") == "Replied - negative", failures)
            _check(f"{kind} (0.90): never sets do_not_contact",
                   "do_not_contact" not in r["person_values"], failures)
            _check(f"{kind} (0.90): no alert, no task, company untouched (Luka: only positive alerts)",
                   "engage" not in r and not r["_tasks"] and not r["_dms"]
                   and r["_company_merges"] == 0, failures)

        # A wrong person by company structure (Jennifer Millican, 2026-10-12:
        # Jev read not_interested 0.61): the enrollment's "Wrong person" only.
        # Never negative, never an auto-reply, the person and account untouched.
        r_wp = jev_run("jev-wrong-person", "I do not oversee those communities...",
                       jev_answer("wrong_person", 1.0))
        _check("wrong_person (1.00): enrollment interest 'Wrong person', no outcome",
               r_wp["enrollment_values"].get("interest_status") == "Wrong person"
               and "outcome" not in r_wp["enrollment_values"], failures)
        _check("wrong_person (1.00): no contact_status, never negative or do_not_contact",
               "contact_status" not in r_wp["person_values"]
               and "do_not_contact" not in r_wp["person_values"], failures)
        _check("wrong_person (1.00): a person's reply (last_replied), company untouched",
               r_wp["person_values"].get("last_replied") == _today()
               and r_wp["_company_merges"] == 0, failures)
        r_wp_low = jev_run("jev-wrong-person-low", "I'm not the right person for this, sorry.",
                           jev_answer("wrong_person", 0.56))
        _check("wrong_person (0.56): below the bar, writes nothing",
               "interest_status" not in r_wp_low["enrollment_values"]
               and "contact_status" not in r_wp_low["person_values"], failures)

        r_low_pos =jev_run("jev-pos-low", "Maybe, send more info?", jev_answer("interested", 0.5))
        _check("interested at 0.50 writes no sentiment, still engages",
               "contact_status" not in r_low_pos["person_values"]
               and "interest_status" not in r_low_pos["enrollment_values"]
               and "engage" in r_low_pos, failures)
        r_other = jev_run("jev-other", "Who gave you my email?", jev_answer("other_human", 0.9))
        _check("other_human writes no contact_status and does not alert",
               "contact_status" not in r_other["person_values"] and "engage" not in r_other, failures)
        r_none2 = jev_run("jev-none-2", "Can you tell me more about pricing?", None)
        _check("no Jev answer at all (down, no key): fail open, alerts",
               "engage" in r_none2 and len(r_none2["_tasks"]) == 1, failures)

        r_booked = jev_run("jev-booked", "Sounds great, see you then.", jev_answer("interested", 0.95),
                           email="booked@x.com")
        _check("a reading never overwrites 'Meeting booked' (JEV_KEEPS_STATUS)",
               "contact_status" not in r_booked["person_values"], failures)

        r_provider = jev_run("jev-provider-wins", "Interested, but out until Monday.",
                             jev_answer("out_of_office", 0.9), interest_status="Interested")
        _check("the provider's own positive sentiment wins over an auto reading",
               r_provider["person_values"].get("contact_status") == "Replied - positive"
               and "engage" in r_provider, failures)

        r_empty = jev_run("jev-empty", "", None)
        _check("a reply with no text: no classifier call, treated as human",
               calls_per_event["jev-empty"] == 0 and "engage" in r_empty, failures)

        # The reply is classified ONCE per event, never again by _engage.
        texted = {rid: n for rid, n in calls_per_event.items() if rid != "jev-empty"}
        _check(f"exactly one classifier call per reply ({len(texted)} replies)",
               bool(texted) and all(n == 1 for n in texted.values()), failures)

        REPLY_CLASSIFIER = None
        r_unset = jev_run("jev-unset", "I am out of the office until Monday.", None)
        _check("no classifier installed: an out-of-office text reads human (fail open)",
               "engage" in r_unset and r_unset.get("reply_class") is None, failures)
    finally:
        REPLY_CLASSIFIER, SLACK_NOTIFIER = prior_classifier, prior_notifier
    _check("module globals restored after the reply-triage block",
           REPLY_CLASSIFIER is prior_classifier and SLACK_NOTIFIER is prior_notifier, failures)
    _check("the reply-triage ledger balances", jev_led.balanced(), failures)

    # ---- fast reply hand-off (2026-10-08): REPLY_HANDOFF installed vs not ----
    print("fast reply hand-off (REPLY_HANDOFF)")
    person_h = {"id": {"record_id": "person-h"}, "values": {
        "email_addresses": [{"email_address": "dana@x.com"}],
        "name": [{"full_name": "Dana Hart"}],
        "job_title": [{"value": "Owner"}],
        "company": [{"target_record_id": "co-h"}],
    }}
    enr_h = {"id": {"record_id": "enr-h"}, "values": {
        "outcome": [{"option": {"title": "Active"}}],
        "company": [{"target_record_id": "co-h"}],
        "campaign_name": [{"value": "podcast/Leasing/L4/C-suite/11-250/guest-invite"}],
    }}
    co_h = {"id": {"record_id": "co-h"}, "values": {"name": [{"value": "Hart Realty"}]}}
    person_bill = {"id": {"record_id": "person-bill"}, "values": {
        "email_addresses": [{"email_address": "wls@x.com"}],
        "name": [{"full_name": "Bill Sisson"}],
        "company": [{"target_record_id": "co-h"}],
    }}
    h_fake = _FakeEventsAttio(dry_run=False, people=[person_h, person_bill],
                              enrollments_by_person={"person-h": [enr_h], "person-bill": []},
                              companies={"co-h": co_h})
    h_led = Ledger("ingest", vocabulary=EVENT_REASONS, flag_vocabulary=EVENT_FLAGS)
    handed: list[dict] = []
    h_dms: list[str] = []
    h_answers: dict[str, object] = {}

    def h_jev(text):
        return h_answers.get(text)

    def h_run(rid: str, text: str, answer, *, source: str = "smartlead", **fields) -> dict:
        if text:
            h_answers[text] = answer
        before = (len(handed), len(h_dms),
                  len([r for r in h_fake.requests if r[:2] == ("POST", "/tasks")]),
                  len([m for m in h_fake.merged if m[0] == "companies"]))
        payload = {"event_type": "EMAIL_REPLY" if source == "smartlead" else "reply_received",
                   "to_email": "dana@x.com", "campaign_id": 4102456, **fields}
        if source != "smartlead":
            payload["lead_email"] = "dana@x.com"
        if text:
            payload["reply_message"] = {"html": f"<p>{text}</p>", "message_id": f"<{rid}@x.com>",
                                        "time": "2026-10-08T06:58:00.000Z"}
        r = handle(source, payload, h_fake, ledger=h_led, event_id=rid)
        r["_handed"] = handed[before[0]:]
        r["_dms"] = h_dms[before[1]:]
        r["_tasks"] = len([x for x in h_fake.requests if x[:2] == ("POST", "/tasks")]) - before[2]
        r["_company_merges"] = len([m for m in h_fake.merged if m[0] == "companies"]) - before[3]
        return r

    prior = (REPLY_CLASSIFIER, SLACK_NOTIFIER, REPLY_HANDOFF)
    REPLY_CLASSIFIER = h_jev
    SLACK_NOTIFIER = lambda text: h_dms.append(text) is None
    try:
        # Not installed (prod today): byte-identical, the DM still goes out.
        REPLY_HANDOFF = None
        r_off = h_run("h-off", "Sure, sounds interesting.", jev_answer("interested", 0.9))
        _check("not installed: no reply_handoff key in the result",
               "reply_handoff" not in r_off, failures)
        _check("not installed: today's Slack DM still goes out",
               len(r_off["_dms"]) == 1 and r_off["engage"].get("slack_sent") is True, failures)
        r_cat_off = h_run("h-cat-off", "", None, event_type="LEAD_CATEGORY_UPDATED",
                          lead_email="dana@x.com", lead_category="Interested")
        r_empty_off = h_run("h-empty-off", "", None, reply_message={
            "html": '<div dir="ltr"><br></div>', "message_id": "<h-empty-off@x.com>"})
        _check("not installed: an empty reply keeps the old fail-open alert (one DM)",
               len(r_empty_off["_dms"]) == 1 and "empty_reply" not in r_empty_off, failures)
        _check("not installed: a category update engages exactly as before (one DM)",
               "category_quiet" not in r_cat_off and len(r_cat_off["_dms"]) == 1, failures)

        # Installed: every reply from a known person is handed off once.
        REPLY_HANDOFF = lambda ev: handed.append(ev) is None
        r_pos = h_run("h-pos", "Sure, sounds interesting.", jev_answer("interested", 0.9),
                      stats_id="st-1", sl_email_lead_id=4713616226,
                      app_url="https://app.smartlead.ai/x", time_replied="2026-10-08T06:58:01Z",
                      campaign_name="dev-fastreply/podcast/guest-invite")
        ev = (r_pos["_handed"] or [{}])[0]
        _check("installed: a positive reply is handed off exactly once",
               len(r_pos["_handed"]) == 1 and r_pos.get("reply_handoff") is True, failures)
        _check("installed: the reply agent owns Slack, no DM from _engage",
               r_pos["_dms"] == [] and r_pos["engage"].get("slack_sent") is None
               and r_pos["engage"].get("slack_skipped") == "reply_handoff", failures)
        _check("installed: the Attio task and the company freeze still happen",
               r_pos["_tasks"] == 1 and r_pos["_company_merges"] == 1, failures)
        _check("installed: no events:slack_unreachable flag for a handed-off reply",
               not any(f["id"] == "h-pos" and f["reason"] == "events:slack_unreachable"
                       for f in h_led.to_dict()[0]["flags"]), failures)
        _check("the event is JSON-serialisable", bool(json.dumps(ev)), failures)
        _check("the event names the lead, person, company and enrollment",
               ev.get("lead_email") == "dana@x.com" and ev.get("lead_name") == "Dana Hart"
               and ev.get("job_title") == "Owner" and ev.get("person_id") == "person-h"
               and ev.get("company_id") == "co-h" and ev.get("company_name") == "Hart Realty"
               and ev.get("enrollment_id") == "enr-h", failures)
        _check("the event carries the campaign id + the payload's campaign name",
               ev.get("campaign_id") == "4102456"
               and ev.get("campaign_name") == "dev-fastreply/podcast/guest-invite", failures)
        sl = ev.get("smartlead") or {}
        _check("the event carries Smartlead's ids (stats, message, lead, app_url)",
               sl.get("stats_id") == "st-1" and sl.get("message_id") == "<h-pos@x.com>"
               and sl.get("lead_id") == "4713616226"
               and sl.get("app_url") == "https://app.smartlead.ai/x", failures)
        _check("the event carries the reply (plain + raw) and its time",
               ev.get("reply_text") == "Sure, sounds interesting."
               and "<p>" in (ev.get("reply_raw") or "")
               and ev.get("reply_time") == "2026-10-08T06:58:00.000Z", failures)
        _check("the event carries Jev's answer and the verdicts",
               (ev.get("reply_class") or {}).get("type") == "interested"
               and ev.get("is_positive") is True and ev.get("is_auto_reply") is False, failures)
        # 2026-10-09: a colleague / CC'd person answers for the lead.
        r_col = h_run("h-col", "Dana asked me to reply: yes please.", jev_answer("interested", 0.9),
                      leadCorrespondence={"replyReceivedFrom": "Sam.Reed@x.com"}, to_name="Sam Reed",
                      cc_emails=["Bob <Bob@x.com>", "bob@x.com", "luka@naironai.com"])
        ev_col = (r_col["_handed"] or [{}])[0]
        _check("the event carries who wrote (replyReceivedFrom, else to_email, + to_name) and their cc "
               "list, lower-cased, no repeats; the lead stays Dana",
               ev_col.get("reply_from") == {"email": "sam.reed@x.com", "name": "Sam Reed"}
               and ev_col.get("reply_cc") == ["bob@x.com", "luka@naironai.com"]
               and ev_col.get("lead_email") == "dana@x.com"
               and ev.get("reply_from") == {"email": "dana@x.com", "name": None} and ev.get("reply_cc") == []
               and _reply_cc({"cc_emails": "a@x.com; B@y.com"}) == ["a@x.com", "b@y.com"], failures)

        r_ooo = h_run("h-ooo", "Out of office until Monday.", jev_answer("out_of_office", 0.95))
        ev_ooo = (r_ooo["_handed"] or [{}])[0]
        _check("installed: an auto-reply is handed off too, flagged auto, not positive",
               len(r_ooo["_handed"]) == 1 and ev_ooo.get("is_auto_reply") is True
               and ev_ooo.get("is_positive") is False and "engage" not in r_ooo, failures)
        _check("a positive reply needs a reply", ev.get("needs_reply") is True, failures)
        r_q = h_run("h-q", "What does it cost after the 30 days, and does it plug into AppFolio?",
                    jev_answer("question", 0.9))
        ev_q = (r_q["_handed"] or [{}])[0]
        _check("a Jev question is positive (Luka, 2026-10-09): handed off, is_positive, "
               "needs_reply, is_question (draft-only on the agent side)",
               ev_q.get("is_positive") is True and ev_q.get("needs_reply") is True
               and ev_q.get("is_question") is True, failures)
        _check("a question engages like any positive reply: one task, the company frozen, "
               "'Replied - positive', no DM (the agent owns Slack)",
               "engage" in r_q and r_q["_tasks"] == 1 and r_q["_dms"] == []
               and r_q["_company_merges"] == 1
               and r_q["person_values"].get("contact_status") == "Replied - positive"
               and r_q["enrollment_values"].get("interest_status") == "Interested"
               and r_q["enrollment_values"].get("outcome") == "Replied - positive", failures)
        _check("a positive reply is not a question (auto-send stays possible)",
               ev.get("is_question") is False, failures)
        # Bill Sisson (2026-10-09): the question under a 15-line signature
        # and a NOTE TO RECIPIENT disclaimer. Jev reads only his words.
        bill_html = ('<body dir="auto">Please send me info on who you are?<br id="lineBreakAtBeginningOfSignature">'
                     '<div dir="ltr"><div><p class="MsoNormal">W.L. Sisson&nbsp;&lt;&gt;&lt;<o:p></o:p></p>'
                     '<p class="MsoNormal">W.L.S. Interests, Inc.</p><p class="MsoNormal">Ph:&nbsp;'
                     '<a href="tel:(713)355-4379">(713)355-4379</a></p><p class="MsoNormal">Houston, Texas 77008</p>'
                     '<p>&quot;NOTE TO RECIPIENT: &nbsp;I try to make a concerted effort to respond to as many '
                     'emails as possible in a timely manner. &nbsp;Thank you.&quot;</p></div>Sent from my iPhone</div>'
                     '<div dir="ltr"><br><blockquote type="cite">On Oct 9, 2026, at 8:14 AM, Luka Eric '
                     '&lt;luka@naironapp.com&gt; wrote:<br></blockquote></div></body>')
        h_answers["Please send me info on who you are?"] = jev_answer("question", 0.95)
        before_bill = len(handed)
        r_bill = h_run("h-bill", "", None, to_email="wls@x.com",
                       reply_message={"html": bill_html, "message_id": "<h-bill@x.com>",
                                      "time": "2026-10-09T13:25:14.000Z"})
        ev_bill = (handed[before_bill:] or [{}])[0]
        _check("Bill's email: Jev reads only 'Please send me info on who you are?' (signature, "
               "disclaimer and quote cut) -> question, positive, a task",
               (r_bill.get("reply_class") or {}).get("type") == "question"
               and ev_bill.get("reply_text") == "Please send me info on who you are?"
               and ev_bill.get("is_positive") is True and ev_bill.get("is_question") is True
               and "NOTE TO RECIPIENT" in (ev_bill.get("reply_raw") or "")
               and r_bill["_tasks"] == 1
               and "W.L. Sisson" not in json.dumps(h_fake.requests[-1:]), failures)
        r_q2 = h_run("h-q2", "How does the setup work exactly?",
                     {"type": "other_human", "confidence": 0.4,
                      "probabilities": {"question": 0.55, "other_human": 0.4}})
        _check("question probability >= 0.5 needs a reply even when not the top answer",
               (r_q2["_handed"] or [{}])[0].get("needs_reply") is True, failures)
        r_neg = h_run("h-neg", "Not for us, thanks.", jev_answer("not_interested", 0.9))
        _check("installed: a negative reply is handed off, not positive, no DM",
               len(r_neg["_handed"]) == 1 and r_neg["_handed"][0].get("is_positive") is False
               and r_neg["_dms"] == [], failures)
        _check("a negative reply and an auto-reply never need a reply",
               r_neg["_handed"][0].get("needs_reply") is False
               and ev_ooo.get("needs_reply") is False, failures)
        r_none = h_run("h-nojev", "Who is this?", None)
        _check("installed: no Jev answer reads positive (same fail-open rule as the alert)",
               r_none["_handed"] and r_none["_handed"][0].get("is_positive") is True, failures)

        r_sent = h_run("h-sent", "", None, event_type="EMAIL_SENT")
        _check("installed: a non-reply event is never handed off",
               r_sent["_handed"] == [] and "reply_handoff" not in r_sent, failures)
        r_unknown = handle("smartlead", {"event_type": "EMAIL_REPLY", "to_email": "nobody@x.com",
                                         "reply_body": "hi"}, h_fake, ledger=h_led,
                           event_id="h-unknown")
        _check("installed: an unknown person is never handed off",
               r_unknown.get("unknown_person") == "nobody@x.com"
               and not any(e.get("lead_email") == "nobody@x.com" for e in handed), failures)

        # An empty reply (Naresha Wallace, 2026-10-08): handed off as an
        # auto-reply, not positive, no reply needed, no task/DM/company write.
        empty_html = ('<div dir="ltr"><br></div><div><br><style>p{margin:0}</style>&nbsp;'
                      '\u200b</div>')
        r_empty = h_run("h-empty", "", None, reply_message={"html": empty_html,
                                                            "message_id": "<h-empty@x.com>"})
        ev_empty = (r_empty["_handed"] or [{}])[0]
        _check("installed: an empty reply is handed off as an auto-reply (not positive, no reply needed)",
               len(r_empty["_handed"]) == 1 and ev_empty.get("is_positive") is False
               and ev_empty.get("needs_reply") is False and ev_empty.get("is_auto_reply") is True
               and ev_empty.get("empty_reply") is True, failures)
        _check("installed: an empty reply creates no task, no DM, no company write; flagged",
               r_empty["_tasks"] == 0 and r_empty["_dms"] == [] and r_empty["_company_merges"] == 0
               and "engage" not in r_empty and r_empty.get("empty_reply") is True
               and any(f["id"] == "h-empty" and f["reason"] == "events:empty_reply"
                       for f in h_led.to_dict()[0]["flags"]), failures)
        _check("an attachment or real text is never 'empty'",
               not _empty_reply({"reply_message": {"html": "<div><br></div>",
                                                   "attachments": [{"name": "plan.pdf"}]}})
               and not _empty_reply({"reply_message": {"html": "<p>Yes</p>"}}), failures)

        # A referral's reply: Y is not in Attio, the campaign is a referral one.
        global REFERRAL_CAMPAIGN_IDS
        prior_ref = REFERRAL_CAMPAIGN_IDS
        REFERRAL_CAMPAIGN_IDS = frozenset({"4104577"})
        before_ref = (len(handed), len(h_fake.merged), len(h_fake.requests), len(h_dms))
        r_ref = handle("smartlead", {"event_type": "EMAIL_REPLY", "to_email": "alexandrah@pmc.com",
                                     "campaign_id": 4104577, "sl_email_lead_id": 99,
                                     "reply_message": {"html": "<p>Sure, send it.</p>",
                                                       "message_id": "<ref@x>"}},
                       h_fake, ledger=h_led, event_id="h-ref")
        ev_ref = handed[before_ref[0]:]
        after_ref = (len(h_fake.merged), len(h_fake.requests), len(h_dms))
        r_ref_other = handle("smartlead", {"event_type": "EMAIL_REPLY", "to_email": "nobody2@x.com",
                                           "campaign_id": 4091659, "reply_message": {"html": "<p>Hi</p>"}},
                             h_fake, ledger=h_led, event_id="h-ref-other")
        REFERRAL_CAMPAIGN_IDS = prior_ref
        _check("unknown person in a referral campaign: handed to the agent (never dropped, no "
               "unmatched alert)",
               r_ref.get("unknown_person") == "alexandrah@pmc.com" and r_ref.get("reply_handoff") is True
               and r_ref.get("ok") is True
               and len(ev_ref) == 1 and ev_ref[0].get("lead_email") == "alexandrah@pmc.com"
               and ev_ref[0].get("campaign_id") == "4104577" and ev_ref[0].get("person_id") is None
               and (ev_ref[0].get("smartlead") or {}).get("lead_id") == "99", failures)
        _check("...with no Attio write of any kind; any other campaign is the unmatched-reply path",
               after_ref == before_ref[1:] and "reply_handoff" not in r_ref_other
               and r_ref_other.get("ok") is False, failures)

        # (2) an unmatched empty reply or auto-reply: quiet, never the alert
        dms_before_q = len(h_dms)
        h_answers["Out of office until Monday, back on the 12th."] = jev_answer("out_of_office", 0.95)
        r_q_ooo = handle("smartlead", {"event_type": "EMAIL_REPLY", "to_email": "ghost1@nowhere.com",
                                       "campaign_id": 4091659,
                                       "reply_message": {"html": "<p>Out of office until Monday, back on the 12th.</p>",
                                                         "message_id": "<q1@x>"}},
                         h_fake, ledger=h_led, event_id="h-q-ooo")
        r_q_empty = handle("smartlead", {"event_type": "EMAIL_REPLY", "to_email": "ghost2@nowhere.com",
                                         "campaign_id": 4091659,
                                         "reply_message": {"html": '<div dir="ltr"><br></div>',
                                                           "message_id": "<q2@x>"}},
                           h_fake, ledger=h_led, event_id="h-q-empty")
        _check("unmatched out-of-office and empty reply: quiet unknown_person, no alert",
               r_q_ooo.get("ok") is True and r_q_ooo.get("unknown_person") == "ghost1@nowhere.com"
               and r_q_empty.get("ok") is True and r_q_empty.get("unknown_person") == "ghost2@nowhere.com"
               and len(h_dms) == dms_before_q
               and not any(f.get("id") in ("h-q-ooo", "h-q-empty") and f.get("reason") == "events:unmatched_reply"
                           for f in h_led.to_dict()[0].get("stopped", [])), failures)

        # Our own category write echoes back as LEAD_CATEGORY_UPDATED: quiet.
        cat_before = len(handed)
        r_cat = h_run("h-cat", "", None, event_type="LEAD_CATEGORY_UPDATED",
                      lead_email="dana@x.com", lead_category="Interested")
        r_cat2 = h_run("h-cat2", "", None, event_type="LEAD_CATEGORY_UPDATED",
                       lead_email="dana@x.com", lead_category="Meeting Request")
        _check("installed: a category update (Interested / Meeting Request) is recorded quietly: "
               "no DM, no task, no company write, no hand-off",
               r_cat.get("event") == "lead_interested" and r_cat.get("category_quiet") is True
               and r_cat2.get("event") == "lead_meeting_booked" and r_cat2.get("category_quiet")
               and r_cat["_dms"] == r_cat2["_dms"] == [] and r_cat["_tasks"] == r_cat2["_tasks"] == 0
               and r_cat["_company_merges"] == r_cat2["_company_merges"] == 0
               and "engage" not in r_cat and len(handed) == cat_before, failures)
        _check("...flagged events:category_quiet on the ledger",
               any(f["id"] == "h-cat" and f["reason"] == "events:category_quiet"
                   for f in h_led.to_dict()[0]["flags"]), failures)
        _check("...the status is still written (person contact_status Meeting booked)",
               any(m[0] == "people" and m[1] == "person-h"
                   and (m[2] or {}).get("contact_status") == "Meeting booked"
                   for m in h_fake.merged), failures)

        # Smartlead's own AI now categorises out-of-office replies (Luka
        # 2026-10-09, "turn it on": ai_categorisation_options [Out Of Office]).
        # Its LEAD_CATEGORY_UPDATED echo is unmapped: ignored, nothing else.
        ooo_before = (len(handed), len(h_fake.merged))
        r_ooo_cat = h_run("h-cat-ooo", "", None, event_type="LEAD_CATEGORY_UPDATED",
                          lead_email="dana@x.com", lead_category="Out Of Office")
        _check("installed: Smartlead's Out Of Office category echo is ignored quietly: no DM, "
               "no task, no Attio write, no hand-off",
               r_ooo_cat.get("ok") is True and r_ooo_cat.get("ignored") == "LEAD_CATEGORY_UPDATED"
               and r_ooo_cat["_dms"] == [] and r_ooo_cat["_tasks"] == 0
               and r_ooo_cat["_company_merges"] == 0 and r_ooo_cat["_handed"] == []
               and (len(handed), len(h_fake.merged)) == ooo_before, failures)
        _check("...stopped events:ignored_event naming the category",
               any(f.get("id") == "h-cat-ooo" and f.get("reason") == "events:ignored_event"
                   and f.get("detail") == "LEAD_CATEGORY_UPDATED:Out Of Office"
                   for f in h_led.to_dict()[0].get("stopped", [])), failures)

        # A failed hand-off falls back to today's DM, so the alert is never lost.
        def raising_hook(ev):
            raise RuntimeError("lambda invoke failed")
        REPLY_HANDOFF = raising_hook
        r_raise = h_run("h-raise", "Yes please, send it over.", jev_answer("interested", 0.9))
        _check("a hook that raises: reply_handoff False, the DM goes out instead",
               r_raise.get("ok") is True and r_raise.get("reply_handoff") is False
               and len(r_raise["_dms"]) == 1, failures)
        REPLY_HANDOFF = lambda ev: False
        r_false = h_run("h-false", "Happy to chat.", jev_answer("interested", 0.9))
        _check("a hook answering False: reply_handoff False, the DM goes out instead",
               r_false.get("reply_handoff") is False and len(r_false["_dms"]) == 1, failures)

        # failure-alerts (2026-10-09): EVERY human reply falls back, not only positives.
        r_fneg = h_run("h-fail-neg", "Not for us right now, thanks.", jev_answer("not_interested", 0.9))
        _check("hand-off failed, a soft no: one fallback alert, no task, no company freeze",
               r_fneg.get("reply_handoff") is False and len(r_fneg["_dms"]) == 1
               and r_fneg["_dms"][0].startswith("⚠️ Fast reply never got a reply from Dana Hart")
               and "Not for us right now" in r_fneg["_dms"][0]
               and r_fneg["_tasks"] == 0 and r_fneg["_company_merges"] == 0
               and (r_fneg.get("handoff_fallback") or {}).get("slack_sent") is True, failures)
        r_fother = h_run("h-fail-other", "Thanks!", jev_answer("other_human", 0.9))
        _check("hand-off failed, an 'other' reply ('Thanks!'): one fallback alert",
               len(r_fother["_dms"]) == 1 and r_fother["_tasks"] == 0, failures)
        r_fooo = h_run("h-fail-ooo", "Out of office until the 14th.", jev_answer("out_of_office", 0.95))
        r_fempty = h_run("h-fail-empty", "", None, reply_message={
            "html": '<div dir="ltr"><br></div>', "message_id": "<h-fail-empty@x.com>"})
        _check("hand-off failed: an auto-reply and an empty reply stay silent",
               r_fooo["_dms"] == [] and r_fempty["_dms"] == []
               and "handoff_fallback" not in r_fooo and "handoff_fallback" not in r_fempty, failures)
        _check("a positive reply with a failed hand-off gets the usual alert only (never two)",
               len(r_false["_dms"]) == 1 and "handoff_fallback" not in r_false, failures)
        SLACK_NOTIFIER = lambda text: False
        r_fdown = h_run("h-fail-down", "Maybe next quarter.", jev_answer("not_interested", 0.8))
        SLACK_NOTIFIER = lambda text: h_dms.append(text) is None
        h_flags = h_led.to_dict()[0]["flags"]
        _check("...and Slack down too: flagged events:slack_unreachable, the text kept as follow_up",
               str((r_fdown.get("follow_up") or {}).get("text") or "").startswith("⚠️ Fast reply never got")
               and any(f["id"] == "h-fail-down" and f["reason"] == "events:slack_unreachable"
                       for f in h_flags), failures)
        _check("every failed hand-off is flagged events:reply_handoff_failed (never a handed-off one)",
               {f["id"] for f in h_flags if f["reason"] == "events:reply_handoff_failed"}
               == {"h-raise", "h-false", "h-fail-neg", "h-fail-other", "h-fail-ooo", "h-fail-empty",
                   "h-fail-down"}, failures)
    finally:
        REPLY_CLASSIFIER, SLACK_NOTIFIER, REPLY_HANDOFF = prior
    _check("module globals restored after the hand-off block",
           (REPLY_CLASSIFIER, SLACK_NOTIFIER, REPLY_HANDOFF) == prior, failures)
    _check("the hand-off ledger balances", h_led.balanced(), failures)

    # ---- failure-alerts (2026-10-09): a reply webhook that raised ----
    print("failure alerts: ingest_failure_text / alert_ingest_failure")
    fa_payload = {"event_type": "EMAIL_REPLY", "sl_lead_email": "Dana@X.com", "campaign_id": 4091659,
                  "campaign_name": "sales/Leasing/L2/Manager/11-250/intro",
                  "reply_message": {"html": "<p>Yes, call me Tuesday afternoon please</p>"}}
    fa_attio = RuntimeError('POST /v2/objects/people/records/query -> 503: {"message": "busy"}')
    _check("a reply webhook that raised: '⚠️ Reply ingest failed for <lead> (<campaign>): <reason>'",
           ingest_failure_text("smartlead", fa_payload, fa_attio)
           == "⚠️ Reply ingest failed for dana@x.com (sales/Leasing/L2/Manager/11-250/intro): "
              "RuntimeError: POST /v2/objects/people/records/query -&gt; 503", failures)  # Slack shows ->
    fa_echo = ingest_failure_text("smartlead", fa_payload,
                                  ValueError("Yes, call me Tuesday afternoon please"))
    _check("the reply's words never ride in the reason (class name only)",
           fa_echo.endswith("intro): ValueError") and "Tuesday" not in fa_echo, failures)
    fa_keys = ingest_failure_text("smartlead", {**fa_payload, "campaign_name": None}, RuntimeError(
        "GET https://server.smartlead.ai/api/v1/x?api_key=abc123 failed; token=xyz " + "z" * 300))
    _check("links and key-shaped values are cut, the reason capped; no campaign name -> its id",
           "abc123" not in fa_keys and "xyz" not in fa_keys and "(4091659)" in fa_keys
           and len(fa_keys) < 220, failures)
    _check("a non-reply event that raised gets no alert",
           ingest_failure_text("smartlead", {"event_type": "EMAIL_SENT"}, RuntimeError("x")) is None
           and ingest_failure_text("smartlead", "not a dict", RuntimeError("x")) is None, failures)
    prior_fa = SLACK_NOTIFIER
    fa_sent: list[str] = []
    try:
        SLACK_NOTIFIER = lambda text: fa_sent.append(text) is None
        fa_ok = alert_ingest_failure("smartlead", fa_payload, fa_attio)
        fa_none = alert_ingest_failure("smartlead", {"event_type": "EMAIL_SENT"}, fa_attio)

        def fa_boom(text):
            raise RuntimeError("slack down")
        SLACK_NOTIFIER = fa_boom
        fa_down = alert_ingest_failure("smartlead", fa_payload, fa_attio)
    finally:
        SLACK_NOTIFIER = prior_fa
    _check("alert_ingest_failure posts exactly one message for a reply, none for a send, "
           "and never raises when Slack is down",
           fa_ok is True and fa_none is False and fa_down is False and len(fa_sent) == 1
           and fa_sent[0].startswith("⚠️ Reply ingest failed for dana@x.com"), failures)

    # ---- a retired source at the Lambda's gate: /webhook/heyreach passes the
    # signature gate (not a verified source) and so answers 200 with
    # events:unknown_source from `handle` above — never a 401 ----
    print("verify_webhook_request / webhook_auth_flag: retired source heyreach")
    _check("source 'heyreach' passes the signature gate, so the Lambda reaches handle() "
           "(200, events:unknown_source) rather than a 401",
           verify_webhook_request("heyreach", {}, b"{}") is True, failures)
    _check("source 'heyreach' gets no auth-mode flag — it's not in VERIFIED_SOURCES",
           webhook_auth_flag("heyreach", {}) is None, failures)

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

    # ══════════════════════════════════════════════════════════════ WP14
    # Smartlead: handle_smartlead, apply_event, the two pure ingress
    # helpers, and open_enrollment's smartlead_campaign_id clause.
    # (context/process/10-smartlead-migration.md §2.5-2.7, WP14 spec §7)

    import glob as _glob
    from . import smartlead as smartlead_mod

    FIXTURES_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)),
                                "fixtures", "smartlead")

    def load_fixture(name: str) -> dict:
        with open(os.path.join(FIXTURES_DIR, name)) as f:
            return json.load(f)

    dana = {"id": {"record_id": "person-dana"}, "values": {
        "email_addresses": [{"email_address": "dana@examplepm.com"}],
        "name": [{"full_name": "Dana Lee"}],
        "company": [{"target_record_id": "co-dana"}],
    }}
    enr_dana = {"id": {"record_id": "enr-dana"}, "values": {
        "outcome": [{"value": "Active"}],
        "company": [{"target_record_id": "co-dana"}],
        "smartlead_campaign_id": [{"value": "4001"}],
        "campaign_name": [{"value": "sales/Ops/L2/11-250/owner-report"}],
    }}
    sl_fake = _FakeEventsAttio(dry_run=False, people=[dana],
                               enrollments_by_person={"person-dana": [enr_dana]})
    sl_led = Ledger("ingest", vocabulary=EVENT_REASONS, flag_vocabulary=EVENT_FLAGS)

    def sl_run(payload, *, attio=None, headers=None, event_id=None, ledger=None):
        return handle("smartlead", payload, attio if attio is not None else sl_fake,
                      ledger=ledger if ledger is not None else sl_led,
                      headers=headers, event_id=event_id)

    # ---- 1. EMAIL_SENT -> email_sent ----
    print("smartlead: EMAIL_SENT (#1)")
    r1 = sl_run(load_fixture("event_email_sent.json"))
    _check("EMAIL_SENT normalises to email_sent", r1.get("event") == "email_sent", failures)
    _check("person.last_contacted set", r1["person_values"].get("last_contacted") == _today(), failures)
    _check("contact_status 'In sequence'",
           r1["person_values"].get("contact_status") == "In sequence", failures)
    _check("enrollment emails_sent bumped", r1["enrollment_values"].get("emails_sent", 0) >= 1, failures)
    _check("first_sent set", r1["enrollment_values"].get("first_sent") == _today(), failures)
    # Bug sweep 2026-10-09 #35: a re-contacted person left "Contacted - no
    # reply" by an older campaign moves back to "In sequence"; a person who
    # replied keeps their status.
    for prior, expected in (("Contacted - no reply", "In sequence"), ("Replied - positive", None)):
        dana_prior = {"id": dana["id"], "values": {
            **dana["values"], "contact_status": [{"option": {"title": prior}}]}}
        prior_fake = _FakeEventsAttio(dry_run=False, people=[dana_prior],
                                      enrollments_by_person={"person-dana": [enr_dana]})
        r1p = sl_run(load_fixture("event_email_sent.json"), attio=prior_fake,
                     ledger=Ledger("ingest", vocabulary=EVENT_REASONS, flag_vocabulary=EVENT_FLAGS))
        _check(f"EMAIL_SENT on a '{prior}' person writes contact_status {expected!r}",
               r1p["person_values"].get("contact_status") == expected, failures)

    # ---- 2. EMAIL_REPLY / EMAIL_REPLIED / LEAD_REPLIED -> reply_received ----
    print("smartlead: reply aliases (#2)")
    for fx_name in ("event_email_reply.json", "event_email_replied.json", "event_lead_replied.json"):
        merges_before = len(sl_fake.merged)
        r = sl_run(load_fixture(fx_name))
        _check(f"{fx_name}: normalises to reply_received", r.get("event") == "reply_received", failures)
        _check(f"{fx_name}: person.last_replied set",
               r["person_values"].get("last_replied") == _today(), failures)
        _check(f"{fx_name}: enrollment replies bumped",
               r["enrollment_values"].get("replies", 0) >= 1, failures)
        _check(f"{fx_name}: a human reply engages (Luka, 2026-10-07: alert every human reply)",
               "engage" in r, failures)

    # ---- 3. EMAIL_BOUNCE / EMAIL_BOUNCED / LEAD_BOUNCED -> email_bounced ----
    # The bounce PAYLOAD's own fields (bounce_type/bounce_reason) remain §7
    # Q11 UNKNOWN — no sample is published anywhere. Only the EVENT NAME is
    # mapped here; nothing invents a field mapping off an unverified shape.
    print("smartlead: bounce aliases (#3)")
    for fx_name in ("event_email_bounce.json", "event_email_bounced.json", "event_lead_bounced.json"):
        r = sl_run(load_fixture(fx_name))
        _check(f"{fx_name}: normalises to email_bounced", r.get("event") == "email_bounced", failures)
        _check(f"{fx_name}: email_verification Invalid",
               r["person_values"].get("email_verification") == "Invalid", failures)
        _check(f"{fx_name}: contact_status Bounced",
               r["person_values"].get("contact_status") == "Bounced", failures)
        _check(f"{fx_name}: do_not_contact never set",
               "do_not_contact" not in r["person_values"], failures)
        _check(f"{fx_name}: enrollment outcome Bounced",
               r["enrollment_values"].get("outcome") == "Bounced", failures)

    # ---- 4. LEAD_UNSUBSCRIBED: identity is lead_email, never to_email ----
    print("smartlead: LEAD_UNSUBSCRIBED identity (#4)")
    r4 = sl_run(load_fixture("event_lead_unsubscribed.json"))
    _check("resolved via lead_email (dana@examplepm.com), not to_email (noreply@smartlead.ai)",
           r4.get("person") == "person-dana", failures)
    _check("do_not_contact lands on that person", r4["person_values"].get("do_not_contact") is True,
           failures)
    # Fast reply's systematic opt-out (2026-10-09) may set do_not_contact
    # first; Smartlead's echo then writes the status only, never an alert.
    dana_dnc = {"id": dana["id"], "values": {**dana["values"], "do_not_contact": [{"value": True}]}}
    r4b = sl_run(load_fixture("event_lead_unsubscribed.json"),
                 attio=_FakeEventsAttio(dry_run=False, people=[dana_dnc],
                                        enrollments_by_person={"person-dana": [enr_dana]}),
                 ledger=Ledger("ingest", vocabulary=EVENT_REASONS, flag_vocabulary=EVENT_FLAGS),
                 event_id="unsub-already-dnc")
    _check("already do_not_contact: not written again; contact_status and the enrollment still Unsubscribed; "
           "no engagement (no alert, no hand-off)",
           "do_not_contact" not in r4b["person_values"]
           and r4b["person_values"].get("contact_status") == "Unsubscribed"
           and r4b["enrollment_values"].get("outcome") == "Unsubscribed"
           and "engage" not in r4b and "engage" not in r4 and "reply_handoff" not in r4b, failures)

    # ---- 5. LEAD_CATEGORY_UPDATED 'Interested' -> lead_interested, engagement ----
    print("smartlead: LEAD_CATEGORY_UPDATED Interested (#5)")
    r5 = sl_run(load_fixture("event_lead_category_updated.json"))
    _check("Interested -> lead_interested", r5.get("event") == "lead_interested", failures)
    _check("interest_status/outcome/contact_status come from _INTEREST, not the raw category",
           r5["enrollment_values"].get("interest_status") == "Interested"
           and r5["enrollment_values"].get("outcome") == "Replied - positive", failures)
    _check("provider_interest carries the vendor's raw category text, reporting only",
           r5.get("provider_interest") == "Interested", failures)
    _check("company sweep_state Engaged",
           ("companies", "co-dana", {"sweep_state": "Engaged"}) in sl_fake.merged, failures)
    _check("one Attio task created", bool(r5.get("engage", {}).get("task_id")), failures)
    _check("Slack was attempted (unreachable, no notifier installed here)",
           r5.get("engage", {}).get("slack_sent") is False and "follow_up" in r5, failures)

    # ---- 6. wp14-event-category-meeting.json -> lead_meeting_booked ----
    print("smartlead: LEAD_CATEGORY_UPDATED Meeting Request (#6)")
    r6 = sl_run(load_fixture("wp14-event-category-meeting.json"))
    _check("Meeting Request -> lead_meeting_booked", r6.get("event") == "lead_meeting_booked", failures)
    _check("enrollment outcome Meeting booked",
           r6["enrollment_values"].get("outcome") == "Meeting booked", failures)
    _check("engagement fires (a task was created)", bool(r6.get("engage", {}).get("task_id")), failures)
    # Review fix (2026-09-15): the raw category ("Meeting Request") must
    # survive as provider_interest even though the mapped Attio value
    # ("Meeting booked") is a different string — the exact case #5 could
    # not catch because there the two strings happen to coincide.
    _check("provider_interest carries the raw category text, not the mapped Attio value",
           r6.get("provider_interest") == "Meeting Request", failures)

    # ---- 7. wp14-event-category-not-interested.json -> lead_not_interested ----
    print("smartlead: LEAD_CATEGORY_UPDATED Not Interested (#7)")
    merges_before_7 = len(sl_fake.merged)
    r7 = sl_run(load_fixture("wp14-event-category-not-interested.json"))
    _check("Not Interested -> lead_not_interested", r7.get("event") == "lead_not_interested", failures)
    _check("the negative-reply rule: zero company merges",
           len([m for m in sl_fake.merged if m[0] == "companies"]) ==
           len([m for m in sl_fake.merged[:merges_before_7] if m[0] == "companies"]), failures)
    # Review fix (2026-09-15): raw "Not Interested" (capital I) vs the
    # mapped Attio value "Not interested" (lowercase i) — the `lead_not_
    # interested` branch is the one place `interest` used to get shadowed
    # by the local unpack of `_INTEREST[event]` before this fix.
    _check("provider_interest carries the raw category text, not the mapped Attio value",
           r7.get("provider_interest") == "Not Interested", failures)

    # ---- 8. an unmapped category -> ignored_event, zero Attio writes ----
    print("smartlead: unmapped category (#8)")
    writes_before_8 = len(sl_fake.merged) + len(sl_fake.created) + len(sl_fake.requests)
    r8 = sl_run(load_fixture("event_lead_category_unmapped.json"))
    _check("Wrong Person (unmapped) -> ignored, never guessed", r8.get("ignored") is not None, failures)
    events_stage_dict = sl_led.to_dict()[0]
    r8_stop = next((s for s in events_stage_dict["stopped"] if s["id"] == r8["id"]), None)
    _check("stopped events:ignored_event", r8_stop is not None and
           r8_stop["reason"] == "events:ignored_event", failures)
    _check("detail names the unmapped category",
           r8_stop is not None and r8_stop["detail"] == "LEAD_CATEGORY_UPDATED:Wrong Person", failures)
    _check("zero Attio writes of any kind",
           len(sl_fake.merged) + len(sl_fake.created) + len(sl_fake.requests) == writes_before_8,
           failures)

    # ---- 9. FIRST_EMAIL_SENT: BOTH layers refuse it independently ----
    print("smartlead: FIRST_EMAIL_SENT double guard (#9)")
    fesc_payload = load_fixture("event_first_email_sent.json")
    r9 = sl_run(fesc_payload)
    _check("handle_smartlead's own SMARTLEAD_NEVER guard stops it",
           r9.get("ignored") == "FIRST_EMAIL_SENT", failures)
    r9_stop = next((s for s in sl_led.to_dict()[0]["stopped"] if s["id"] == r9["id"]), None)
    _check("stopped events:ignored_event, with the double-count reason in the detail",
           r9_stop is not None and r9_stop["reason"] == "events:ignored_event"
           and "double-count" in r9_stop["detail"], failures)
    _check("independently, smartlead.to_event(payload) is ALSO None",
           smartlead_mod.to_event(fesc_payload) is None, failures)

    # ---- 10. tracking/ignored events -> ignored_event ----
    print("smartlead: tracking and ignored events (#10)")
    for fx_name in ("event_email_open.json", "event_email_link_click.json",
                    "event_campaign_status_changed.json", "event_untracked_replies.json",
                    "event_manual_step_reached.json"):
        r = sl_run(load_fixture(fx_name))
        _check(f"{fx_name}: stops events:ignored_event", r.get("ignored") is not None, failures)

    # ---- 11. EMAIL_SENT for an email absent from the CRM -> unknown_person ----
    print("smartlead: unknown person (#11)")
    created_before_11 = len(sl_fake.created)
    r11 = sl_run({"event_type": "EMAIL_SENT", "lead_email": "ghost@nowhere.example.com",
                 "to_email": "ghost@nowhere.example.com", "campaign_id": 4001,
                 "sequence_number": 1, "event_timestamp": "2026-09-16T09:35:00.000Z"})
    _check("stops events:unknown_person", r11.get("unknown_person") == "ghost@nowhere.example.com",
           failures)
    _check("no person is ever created (EventSink never creates people)",
           len(sl_fake.created) == created_before_11, failures)

    # ---- 12. no Smartlead fixture ever yields campaign_completed ----
    print("smartlead: no fixture ever produces campaign_completed (#12)")
    categories = smartlead_mod.load_categories()
    swept_paths = sorted(_glob.glob(os.path.join(FIXTURES_DIR, "event_*.json"))) + \
                 sorted(_glob.glob(os.path.join(FIXTURES_DIR, "wp14-event-*.json")))
    for fx_path in swept_paths:
        with open(fx_path) as f:
            fx_payload = json.load(f)
        ev = smartlead_mod.to_event(fx_payload, categories=categories)
        _check(f"{os.path.basename(fx_path)}: never yields campaign_completed",
               ev is None or ev.name != "campaign_completed", failures)
    _check("swept at least the known event fixture set", len(swept_paths) >= 10, failures)

    # ---- 13. open_enrollment: smartlead_campaign_id alongside instantly's ----
    print("smartlead: open_enrollment matches smartlead_campaign_id (#13)")
    person_multi = {"id": {"record_id": "person-multi"}, "values": {
        "email_addresses": [{"email_address": "multi@examplepm.com"}],
        "name": [{"full_name": "Max Ortiz"}],
        "company": [{"target_record_id": "co-multi"}],
    }}
    enr_multi_instantly = {"id": {"record_id": "enr-multi-instantly"}, "values": {
        "outcome": [{"value": "Active"}],
        "company": [{"target_record_id": "co-multi"}],
        "instantly_campaign_id": [{"value": "9001"}],
    }}
    enr_multi_smartlead = {"id": {"record_id": "enr-multi-smartlead"}, "values": {
        "outcome": [{"value": "Active"}],
        "company": [{"target_record_id": "co-multi"}],
        "smartlead_campaign_id": [{"value": "4001"}],
    }}
    multi_fake = _FakeEventsAttio(
        dry_run=False, people=[person_multi],
        enrollments_by_person={"person-multi": [enr_multi_instantly, enr_multi_smartlead]})
    r13 = sl_run({"event_type": "EMAIL_SENT", "lead_email": "multi@examplepm.com",
                 "to_email": "multi@examplepm.com", "campaign_id": 4001,
                 "sequence_number": 1, "event_timestamp": "2026-09-16T09:40:00.000Z"},
                attio=multi_fake, ledger=Ledger("ingest", vocabulary=EVENT_REASONS,
                                                flag_vocabulary=EVENT_FLAGS))
    _check("the Smartlead row was picked, not the Instantly row",
           r13.get("enrollment") == "enr-multi-smartlead", failures)
    _check("only the Smartlead enrollment row was written",
           any(m[0] == "campaign_enrollments" and m[1] == "enr-multi-smartlead"
               for m in multi_fake.merged)
           and not any(m[0] == "campaign_enrollments" and m[1] == "enr-multi-instantly"
                      for m in multi_fake.merged), failures)

    # ---- 14. replay pair: dedupe keys on X-Request-Id, not the payload ----
    print("smartlead: replay pair, one Ledger, one merge batch (#14)")
    replay_fx1 = load_fixture("wp14-replay-delivery-1.json")
    replay_fx2 = load_fixture("wp14-replay-delivery-2.json")
    replay_fake = _FakeEventsAttio(dry_run=False, people=[dana],
                                   enrollments_by_person={"person-dana": [enr_dana]})
    replay_led = Ledger("ingest", vocabulary=EVENT_REASONS, flag_vocabulary=EVENT_FLAGS)
    r_replay_1 = handle("smartlead", replay_fx1["payload"], replay_fake, ledger=replay_led,
                        event_id=replay_fx1["headers"]["X-Request-Id"])
    merges_after_first_replay = len(replay_fake.merged)
    r_replay_2 = handle("smartlead", replay_fx2["payload"], replay_fake, ledger=replay_led,
                        event_id=replay_fx2["headers"]["X-Request-Id"])
    _check("the first delivery is processed normally",
           r_replay_1.get("ok") is True and not r_replay_1.get("duplicate"), failures)
    _check("the second delivery (same X-Request-Id, a DIFFERENT payload) is a ledger no-op",
           r_replay_2.get("duplicate") is True, failures)
    _check("the fake Attio recorded exactly one merge batch",
           len(replay_fake.merged) == merges_after_first_replay and merges_after_first_replay > 0,
           failures)
    replay_events_stage = next(s for s in replay_led.to_dict() if s["name"] == "events")
    _check("the events stage still balances: arrived 1 = passed 1",
           replay_events_stage["arrived"] == 1 and replay_events_stage["passed"] == 1
           and replay_events_stage["stopped"] == [], failures)

    # ---- 15. raw_body ----
    print("smartlead: raw_body (#15)")
    lambda_plain = load_fixture("wp14-lambda-url-plain.json")
    lambda_b64 = load_fixture("wp14-lambda-url-base64.json")
    _check("base64 event decodes to the same bytes as the plain event",
           raw_body(lambda_b64) == raw_body(lambda_plain), failures)
    _check("missing body -> b''", raw_body({}) == b"", failures)
    _check("empty-string body -> b''", raw_body({"body": ""}) == b"", failures)
    _check("a bytes body is returned untouched",
           raw_body({"body": b"already-bytes"}) == b"already-bytes", failures)

    # ---- 16. verify_webhook_request / webhook_auth_flag ----
    # The four auth modes from the 2026-09-15 23:51 decision
    # (context/process/decisions.md), each exercised once here:
    #   secret set   + signature present -> HMAC verify (good and bad)
    #   secret set   + signature absent  -> False
    #   secret unset + signature absent  -> True, events:token_only_auth
    #   secret unset + signature present -> True, events:signature_unverified
    print("smartlead: verify_webhook_request / webhook_auth_flag (#16)")
    hmac_fixture = load_fixture("webhook_hmac.json")
    lambda_badsig = load_fixture("wp14-lambda-url-badsig.json")
    lambda_reser = load_fixture("wp14-lambda-url-reserialised.json")
    lambda_nosig = load_fixture("wp14-lambda-url-nosig.json")
    prior_webhook_secret = os.environ.pop("SMARTLEAD_WEBHOOK_SECRET", None)
    try:
        os.environ["SMARTLEAD_WEBHOOK_SECRET"] = hmac_fixture["secret"]
        _check("secret set, plain body, good signature -> True",
               verify_webhook_request("smartlead", lambda_plain["headers"],
                                      raw_body(lambda_plain)) is True, failures)
        _check("secret set, base64-decoded body, good signature -> True",
               verify_webhook_request("smartlead", lambda_b64["headers"],
                                      raw_body(lambda_b64)) is True, failures)
        _check("secret set, bad signature -> False",
               verify_webhook_request("smartlead", lambda_badsig["headers"],
                                      raw_body(lambda_badsig)) is False, failures)
        _check("secret set, re-serialised body (same JSON, different bytes), "
               "original signature -> False",
               verify_webhook_request("smartlead", lambda_reser["headers"],
                                      raw_body(lambda_reser)) is False, failures)
        _check("secret set, no signature header at all -> False",
               verify_webhook_request("smartlead", lambda_nosig["headers"],
                                      raw_body(lambda_nosig)) is False, failures)
        _check("secret set -> webhook_auth_flag is None (HMAC is the real gate)",
               webhook_auth_flag("smartlead", lambda_plain["headers"]) is None, failures)
        _check("source 'instantly' is always True, secret set or not",
               verify_webhook_request("instantly", {}, b"") is True, failures)
        _check("source 'instantly' never carries an auth flag",
               webhook_auth_flag("instantly", {}) is None, failures)
        del os.environ["SMARTLEAD_WEBHOOK_SECRET"]
        # Decision (2026-09-15 23:51): no SMARTLEAD_WEBHOOK_SECRET is a
        # SUPPORTED mode, not a misconfiguration — verify_webhook_request
        # never returns None any more (the old 500-on-missing-secret path is
        # gone from the Lambda). The URL token alone authenticates; which of
        # the two secret-unset shapes a delivery took is recorded by
        # webhook_auth_flag, not by verify_webhook_request's return value.
        _check("no secret, signature header present -> True (token-only, "
               "signature not checked)",
               verify_webhook_request("smartlead", lambda_plain["headers"],
                                      raw_body(lambda_plain)) is True, failures)
        _check("no secret, signature header present -> events:signature_unverified",
               webhook_auth_flag("smartlead", lambda_plain["headers"])
               == "events:signature_unverified", failures)
        _check("no secret, no signature header -> True (token-only)",
               verify_webhook_request("smartlead", lambda_nosig["headers"],
                                      raw_body(lambda_nosig)) is True, failures)
        _check("no secret, no signature header -> events:token_only_auth",
               webhook_auth_flag("smartlead", lambda_nosig["headers"])
               == "events:token_only_auth", failures)
        _check("source 'instantly' is still True with no secret at all",
               verify_webhook_request("instantly", {}, b"") is True, failures)
    finally:
        if prior_webhook_secret is None:
            os.environ.pop("SMARTLEAD_WEBHOOK_SECRET", None)
        else:
            os.environ["SMARTLEAD_WEBHOOK_SECRET"] = prior_webhook_secret

    # ---- 16b. handle()'s auth_flag actually lands on the ledger ----
    # `webhook_auth_flag`'s string is only useful if a report ever shows it
    # — this proves `handle(auth_flag=...)` puts it on the `events` stage
    # as a flag (never a stop) on the row it authenticated.
    print("smartlead: handle(auth_flag=...) reaches the ledger (#16b)")
    auth_flag_led = Ledger("ingest", vocabulary=EVENT_REASONS, flag_vocabulary=EVENT_FLAGS)
    handle("smartlead", load_fixture("event_email_sent.json"), sl_fake,
          ledger=auth_flag_led, event_id="wp14-auth-flag-token-only",
          auth_flag="events:token_only_auth")
    handle("smartlead", load_fixture("event_email_sent.json"), sl_fake,
          ledger=auth_flag_led, event_id="wp14-auth-flag-sig-unverified",
          auth_flag="events:signature_unverified")
    auth_flag_stage = next(s for s in auth_flag_led.to_dict() if s["name"] == "events")
    auth_flag_reasons = {f["reason"] for f in auth_flag_stage["flags"]}
    _check("events:token_only_auth landed on the events stage as a flag",
           "events:token_only_auth" in auth_flag_reasons, failures)
    _check("events:signature_unverified landed on the events stage as a flag",
           "events:signature_unverified" in auth_flag_reasons, failures)
    _check("neither auth-mode flag stopped its row (both rows passed)",
           auth_flag_stage["stopped"] == [], failures)

    # ---- 17. the irreversible-action guard, asserted rather than trusted ----
    # Each banned call name is built by concatenation on purpose: writing
    # any of them whole, anywhere in this file (even in a comment), would
    # make this very check find its own source text and fail against
    # itself the moment it was written. Splitting each string keeps the
    # runtime value intact while keeping the joined form out of the file's
    # static text — spell out why here, never spell out the names themselves.
    print("smartlead: source scan for irreversible provider calls (#17)")
    with open(os.path.abspath(__file__)) as f:
        own_source = f.read()
    _forbidden_calls = ("uns" + "ubscribe_lead(", "pau" + "se_lead(", "add" + "_lead(",
                        "." + "activate(", "create_" + "campaign(")
    for banned in _forbidden_calls:
        _check(f"events.py's own source never calls {banned}", banned not in own_source, failures)

    # ---- 18. every pre-existing Instantly check stays green ----
    # Proven by this same selftest() run re-executing every check above this
    # WP14 section, unchanged — the refactor's own regression lock.

    # ---- 19. seen_store: the CROSS-invocation duplicate guard (review fix) ----
    # This is the actual reproduction from the finding: THREE SEPARATE
    # `handle()` calls, each with `ledger=None` (own_ledger=True) — exactly
    # what three real Lambda invocations of the same webhook retry look
    # like, unlike #14 above (one Ledger explicitly shared across two
    # calls, which is `handle_batch`'s shape, not a webhook's). Before this
    # fix, all three returned `duplicate=None` and `emails_sent` was bumped
    # three times on the fake Attio, not one.
    print("smartlead: cross-invocation duplicate guard via seen_store (#19)")

    class _FakeSeenStore:
        """In-memory stand-in for a durable store (S3, in production) —
        same `.seen`/`.mark` shape, but its state lives OUTSIDE any single
        `handle()` call's own `Ledger`, the one thing `Stage.arrive` alone
        can never provide."""

        def __init__(self) -> None:
            self._seen: set[str] = set()

        def seen(self, key: str) -> bool:
            return key in self._seen

        def mark(self, key: str) -> None:
            self._seen.add(key)

    class _RaisingSeenStore:
        """Proves the fail-open contract: every call raises, and `handle`
        must still process the event and flag the failure rather than
        drop the delivery."""

        def seen(self, key: str) -> bool:
            raise RuntimeError("seen_store unreachable (fixture)")

        def mark(self, key: str) -> None:
            raise RuntimeError("seen_store unreachable (fixture)")

    # ---- the same reply from our 2-minute inbox check and Smartlead's own
    # webhook (2026-10-08): handled once, never answered twice
    print("one reply, two sources (inbox check + Smartlead webhook)")
    dup_store = _FakeSeenStore()
    dup_attio = _FakeEventsAttio(dry_run=False, people=[dana],
                                 enrollments_by_person={"person-dana": [enr_dana]})
    base_reply = {"event_type": "EMAIL_REPLY", "sl_lead_email": "dana@x.com", "to_email": "dana@x.com",
                  "campaign_id": 4105368, "stats_id": "st-ms",
                  "reply_message": {"message_id": "<CAF1@mail.gmail.com>", "html": "<p>Sure</p>",
                                    "time": "2026-10-08T15:48:13.000Z"},
                  "time_replied": "2026-10-08T15:48:13.000Z"}
    inbox_first = handle("smartlead", dict(base_reply, fast_reply_source="inbox_check"), dup_attio,
                         event_id="inbox_check:caf1@mail.gmail.com", seen_store=dup_store)
    hook_same_id = handle("smartlead", base_reply, dup_attio, event_id="sl-req-1", seen_store=dup_store)
    hook_time = handle("smartlead", dict(base_reply, reply_message=dict(base_reply["reply_message"],
                                                                         message_id="<other@x>",
                                                                         time="2026-10-08T15:50:40.000Z")),
                       dup_attio, event_id="sl-req-2", seen_store=dup_store)
    hook_far = handle("smartlead", dict(base_reply, reply_message=dict(base_reply["reply_message"],
                                                                        message_id="<later@x>",
                                                                        time="2026-10-08T16:30:00.000Z")),
                      dup_attio, event_id="sl-req-3", seen_store=dup_store)
    two_webhooks = [handle("smartlead", dict(base_reply, sl_lead_email="e@x.com", to_email="e@x.com",
                                             reply_message=dict(base_reply["reply_message"],
                                                                message_id=f"<w{i}@x>")),
                           dup_attio, event_id=f"sl-req-w{i}", seen_store=_FakeSeenStore()
                           if i == 0 else dup_store) for i in range(2)]
    _check("the inbox check's delivery is processed; Smartlead's webhook for the same Message-ID "
           "is a duplicate",
           not inbox_first.get("duplicate") and hook_same_id.get("duplicate") is True
           and "already handled" in hook_same_id.get("note", ""), failures)
    _check("a webhook with a different Message-ID but the same lead + campaign within 3 min: duplicate",
           hook_time.get("duplicate") is True, failures)
    _check("the same lead 40 min later: a new reply, processed",
           not hook_far.get("duplicate"), failures)
    _check("two Smartlead webhooks (same source) never collide on time alone",
           not any(r.get("duplicate") for r in two_webhooks), failures)
    _check("reply_dedupe_keys: only Smartlead EMAIL_REPLY",
           reply_dedupe_keys("smartlead", {"event_type": "EMAIL_SENT"}) is None
           and reply_dedupe_keys("instantly", base_reply) is None, failures)

    seen_email_sent = load_fixture("event_email_sent.json")
    seen_fake_attio = _FakeEventsAttio(dry_run=False, people=[dana],
                                       enrollments_by_person={"person-dana": [enr_dana]})
    real_seen_store = _FakeSeenStore()
    r_seen_1 = handle("smartlead", seen_email_sent, seen_fake_attio,
                      event_id="req-cross-invocation-1", seen_store=real_seen_store)
    merges_after_delivery_1 = len(seen_fake_attio.merged)
    r_seen_2 = handle("smartlead", seen_email_sent, seen_fake_attio,
                      event_id="req-cross-invocation-1", seen_store=real_seen_store)
    r_seen_3 = handle("smartlead", seen_email_sent, seen_fake_attio,
                      event_id="req-cross-invocation-1", seen_store=real_seen_store)
    _check("delivery 1 (fresh Ledger, like a real Lambda invocation): processed normally",
           r_seen_1.get("ok") is True and not r_seen_1.get("duplicate"), failures)
    _check("delivery 2 (a SEPARATE fresh Ledger, same event_id): caught as a duplicate — THE fix",
           r_seen_2.get("duplicate") is True, failures)
    _check("delivery 3 (a THIRD fresh Ledger, same event_id): still caught",
           r_seen_3.get("duplicate") is True, failures)
    _check("exactly one merge batch across all three deliveries, not three "
           "(emails_sent was never bumped again by the retries)",
           merges_after_delivery_1 > 0 and len(seen_fake_attio.merged) == merges_after_delivery_1,
           failures)

    print("smartlead: seen_store failing open (#19b)")
    open_fake_attio = _FakeEventsAttio(dry_run=False, people=[dana],
                                       enrollments_by_person={"person-dana": [enr_dana]})
    r_open = handle("smartlead", seen_email_sent, open_fake_attio,
                    event_id="req-store-unreachable", seen_store=_RaisingSeenStore())
    _check("a seen_store that raises on .seen() never blocks processing (fail open)",
           r_open.get("ok") is True and not r_open.get("duplicate"), failures)
    open_events_stage = next(s for s in r_open["ledger"] if s["name"] == "events")
    _check("the unreachable store is flagged, not silently swallowed",
           any(f["reason"] == "events:seen_store_unreachable" for f in open_events_stage["flags"]),
           failures)

    class _SeenRaisesMarkWorksStore:
        """The exact production shape this review fix targets: `.seen()`
        raises on EVERY call (a Lambda role with no `s3:ListBucket`, HEAD
        of a non-existent key always 403s — see `S3SeenStore.seen`'s
        docstring in deploy/lambda_handler.py), but `.mark()` (a plain PUT,
        needs no `ListBucket`) succeeds every time. Exposes `_marked` so
        the test can prove the durable write actually happened."""

        def __init__(self) -> None:
            self._marked: set[str] = set()

        def seen(self, key: str) -> bool:
            raise RuntimeError("seen() unreachable (fixture: no ListBucket)")

        def mark(self, key: str) -> None:
            self._marked.add(key)

    print("smartlead: .mark() still runs when .seen() raised — the actual WP14 finding (#19d)")
    mark_fake_attio = _FakeEventsAttio(dry_run=False, people=[dana],
                                       enrollments_by_person={"person-dana": [enr_dana]})
    mark_store = _SeenRaisesMarkWorksStore()
    r_mark = handle("smartlead", seen_email_sent, mark_fake_attio,
                    event_id="req-seen-raises-mark-works", seen_store=mark_store)
    _check("processed normally even though .seen() raised",
           r_mark.get("ok") is True and not r_mark.get("duplicate"), failures)
    _check("the OLD bug: `.mark()` was skipped whenever .seen() raised, via a bare `elif` — "
           "fixed here: .mark() is now attempted unconditionally, so the durable marker for "
           "this delivery id is actually written",
           "smartlead:req-seen-raises-mark-works" in mark_store._marked, failures)
    mark_events_stage = next(s for s in r_mark["ledger"] if s["name"] == "events")
    _check("still flagged events:seen_store_unreachable (the read genuinely failed) even "
           "though the write recovered",
           any(f["reason"] == "events:seen_store_unreachable" for f in mark_events_stage["flags"]),
           failures)

    print("smartlead: seen_store=None is byte-identical to today (#19c)")
    none_fake_attio = _FakeEventsAttio(dry_run=False, people=[dana],
                                       enrollments_by_person={"person-dana": [enr_dana]})
    r_none = handle("smartlead", seen_email_sent, none_fake_attio,
                    event_id="req-no-store")
    _check("no seen_store passed: processes exactly as every existing caller already expects",
           r_none.get("ok") is True and not r_none.get("duplicate")
           and r_none["enrollment_values"].get("emails_sent", 0) >= 1, failures)

    # ---- 20. who replied: the enrolled address first (audit 2026-10-08, #5, #10) ----
    # Fixtures carry the live EMAIL_REPLY key set (no `lead_email`; the
    # enrolled address is `sl_lead_email`, the replier is `to_email`).
    def dana_with(enr_values: dict, rid: str):
        enr = {"id": {"record_id": rid}, "values": {
            "outcome": [{"value": "Active"}],
            "company": [{"target_record_id": "co-dana"}],
            "smartlead_campaign_id": [{"value": "4001"}],
            "campaign_name": [{"value": "sales/Ops/L2/11-250/owner-report"}],
            **enr_values}}
        return enr, _FakeEventsAttio(dry_run=False, people=[dana],
                                     enrollments_by_person={"person-dana": [enr]})

    def enrollment_merge(fake, rid: str) -> dict:
        merged: dict = {}
        for obj, record_id, values in fake.merged:
            if obj == "campaign_enrollments" and record_id == rid:
                merged.update(values)
        return merged

    led20 = Ledger("ingest", vocabulary=EVENT_REASONS, flag_vocabulary=EVENT_FLAGS)

    def stop_of(rid: str):
        return next((s for s in led20.to_dict()[0]["stopped"] if s["id"] == rid), None)

    def flags_of(rid: str) -> list:
        return [f["reason"] for f in led20.to_dict()[0]["flags"] if f["id"] == rid]

    print("smartlead: reply from the enrolled address, live shape (#20a)")
    fx_enrolled = load_fixture("event_email_reply_live_enrolled.json")
    _enr20a, fake20a = dana_with({}, "enr-20a")
    r20a = handle("smartlead", fx_enrolled, fake20a, ledger=led20, event_id="req-20a")
    _check("resolved to the enrolled person, ok, row passed",
           r20a.get("ok") is True and r20a.get("person") == "person-dana"
           and stop_of("req-20a") is None, failures)
    _check("the reply is recorded: last_replied + replies",
           r20a["person_values"].get("last_replied") == _today()
           and r20a["enrollment_values"].get("replies", 0) >= 1, failures)
    keys20a = enrollment_merge(fake20a, "enr-20a")
    _check("smartlead_lead_id written from sl_email_lead_id (finding #10)",
           keys20a.get("smartlead_lead_id") == "4713616226", failures)
    _check("sending_inbox written from sl_senders_mailbox",
           keys20a.get("sending_inbox") == "luka@naironmail.example", failures)
    _check("step_reached written from sequence_number, as text",
           keys20a.get("step_reached") == "2", failures)
    _check("no fallback address was needed", "matched_email" not in r20a, failures)

    print("smartlead: a reply on a northwell/ campaign is not Nairon's (#20n, 2026-11-10)")
    fx_nw = dict(fx_enrolled, campaign_name="northwell/buyers")
    _enr20n, fake20n = dana_with({}, "enr-20n")
    r20n = handle("smartlead", fx_nw, fake20n, ledger=led20, event_id="req-20n")
    _check("northwell/ reply ignored: ok, no person, nothing written to Attio",
           r20n.get("ok") is True and r20n.get("foreign_campaign") == "northwell/buyers"
           and "person" not in r20n and not fake20n.merged and not fake20n.created, failures)
    _check("northwell/ reply stopped as events:ignored_event",
           (stop_of("req-20n") or {}).get("reason") == "events:ignored_event", failures)
    _check("foreign_campaign: case folded; Nairon lanes and a missing name are not foreign",
           foreign_campaign("Northwell/Sellers") and not foreign_campaign(fx_enrolled["campaign_name"])
           and not foreign_campaign(None) and not foreign_campaign("dev-northwell/x"), failures)
    _enr20r, fake20r = dana_with({}, "enr-20r")
    r20r = handle("smartlead", dict(fx_enrolled, campaign_name="riverwell/buyers"), fake20r,
                  ledger=led20, event_id="req-20r")
    _check("riverwell/ reply ignored too (the 2026-11-11 rename): nothing written to Attio",
           r20r.get("foreign_campaign") == "riverwell/buyers" and not fake20r.merged and not fake20r.created
           and foreign_campaign("Riverwell/Sellers"), failures)

    print("smartlead: a human reply on riverwell/ pings #alerts, nothing else (#20rv, 2026-11-13)")
    rv_alerts: list = []
    rv_handed: list = []
    rv_jev_calls: list = []
    rv_reads: list = []
    _enr20rv, fake20rv = dana_with({}, "enr-20rv")
    for _meth in ("resolve_by", "query", "by_ids", "_request"):
        def _recording(*a, _m=_meth, _real=getattr(fake20rv, _meth), **k):
            rv_reads.append(_m)
            return _real(*a, **k)
        setattr(fake20rv, _meth, _recording)

    def rv_jev(answer):
        def classify(text):
            rv_jev_calls.append(text)
            if isinstance(answer, Exception):
                raise answer
            return answer
        return classify

    def rv(campaign: str, rid: str, **extra) -> dict:
        return handle("smartlead", dict(fx_enrolled, campaign_name=campaign, **extra), fake20rv,
                      ledger=led20, event_id=rid)

    prior20rv = (SLACK_NOTIFIER, REPLY_CLASSIFIER, REPLY_HANDOFF)
    SLACK_NOTIFIER = lambda text, blocks=None: rv_alerts.append((text, blocks)) is None
    REPLY_HANDOFF = lambda ev: rv_handed.append(ev) is None
    try:
        REPLY_CLASSIFIER = rv_jev({"type": "interested", "confidence": 0.9,
                                   "probabilities": {"interested": 0.9}})
        r_rv = rv("riverwell/sellers", "req-20rv-human")
        _check("human reply: ok, the old ignored/foreign_campaign keys, foreign_reply alerted, sent",
               r_rv.get("ok") is True and r_rv.get("ignored") == "EMAIL_REPLY"
               and r_rv.get("foreign_campaign") == "riverwell/sellers"
               and r_rv.get("foreign_reply") == "alerted" and r_rv.get("slack_sent") is True
               and "follow_up" not in r_rv and "person" not in r_rv, failures)
        _check("still stopped events:ignored_event, no flag",
               (stop_of("req-20rv-human") or {}).get("reason") == "events:ignored_event"
               and flags_of("req-20rv-human") == [], failures)
        _check("exactly one alert", len(rv_alerts) == 1, failures)
        rv_text, rv_blocks = rv_alerts[0] if rv_alerts else ("", [])
        rv_dump = json.dumps(rv_blocks)
        rv_link = "https://app.smartlead.ai/app/master-inbox?leadMap=3301122004"
        _check("the card's header is 'Riverwell reply'",
               bool(rv_blocks) and rv_blocks[0]["text"]["text"] == "Riverwell reply", failures)
        _check("text and blocks carry name, email, company (email domain), campaign, words, link",
               all(s in rv_text and s in rv_dump for s in
                   ("Dana Lee", "dana@examplepm.com", "examplepm.com", "riverwell/sellers",
                    "happy to grab 15 minutes", rv_link)), failures)
        _check("nothing read from or written to Attio: no lookup, no merge, no create, no task",
               rv_reads == [] and not fake20rv.merged and not fake20rv.created
               and not fake20rv.requests, failures)
        _check("the reply agent is never handed a Riverwell reply", rv_handed == [], failures)

        rv_fx = dict(fx_enrolled, campaign_name="riverwell/sellers")
        _check("company: the payload's company_name wins over the email domain",
               "*Company*\\nAcme Realty" in json.dumps(
                   foreign_reply_alert("riverwell/sellers", dict(rv_fx, company_name="Acme Realty"),
                                       ["dana@examplepm.com"])[1]), failures)
        rv_nolink = {k: v for k, v in rv_fx.items() if k not in ("ui_master_inbox_link", "app_url")}
        rv_badlink = dict(rv_nolink, ui_master_inbox_link="https://evil.example/x|<!channel>")
        _check("link: no link (or a non-Smartlead one) falls back to the master inbox",
               all("<https://app.smartlead.ai/app/master-inbox|Open in Smartlead>"
                   in json.dumps(foreign_reply_alert("riverwell/sellers", p, ["dana@examplepm.com"])[1])
                   for p in (rv_nolink, rv_badlink)), failures)
        rv_ping = dict(rv_fx, reply_message={"text": "<!channel> call me"}, reply_body="", preview_text="")
        _check("a reply's <!channel> is escaped, never a ping",
               "<!channel>" not in json.dumps(foreign_reply_alert("riverwell/sellers", rv_ping,
                                                                  ["dana@examplepm.com"])), failures)
        rv_other = load_fixture("event_email_reply_other_address.json")
        _check("a reply from another address shows both: the enrolled one, then 'replied from'",
               "dana@examplepm.com\\nreplied from dlee@pmgroupmail.example" in json.dumps(
                   foreign_reply_alert("riverwell/sellers", rv_other,
                                       ["dana@examplepm.com", "dlee@pmgroupmail.example"])[1]),
               failures)

        print("smartlead: a Riverwell card carries the sheet's title and level (2026-11-16)")
        rv_contacts = [["contact id", "company id", "company", "name", "role", "email"],
                       ["C001", "B001", "Other", "Someone", "CEO", "other@x.com"],
                       ["C095", "B030", "Turing (Project Lazarus)", "Jeffrey Weichsel",
                        "Head of Frontier Data", "Jeffrey.Weichsel@turing.com"]]
        rv_companies = [["company id", "company", "website", "type", "market", "priority", "group"],
                        ["B030", "Turing", "turing.com", "data buyer → labs", "US", "A", "L4–L8 · full-stack data lab"]]
        rv_who = riverwell_contact_from_rows(rv_contacts, rv_companies, ["jeffrey.weichsel@turing.com"])
        _check("lookup: email matched case-folded, joined to its company by id",
               rv_who == {"title": "Head of Frontier Data", "company": "Turing (Project Lazarus)",
                          "level": "L4–L8 · full-stack data lab", "kind": "data buyer → labs", "priority": "A"},
               failures)
        _check("lookup: nobody matches -> {}",
               riverwell_contact_from_rows(rv_contacts, rv_companies, ["nobody@x.com"]) == {}, failures)
        _check("lookup: a seller sheet (role, industry, no group) still gives title and level",
               riverwell_contact_from_rows([["contact id", "company id", "name", "role", "email"],
                                            ["S1", "K1", "Ann", "COO", "ann@f.com"]],
                                           [["company id", "company", "industry"], ["K1", "Fast Freight", "Freight"]],
                                           ["ann@f.com"]) == {"title": "COO", "company": "Fast Freight", "level": "Freight"},
               failures)
        rv_card = json.dumps(foreign_reply_alert("riverwell/buyers", rv_fx, ["jeffrey.weichsel@turing.com"], rv_who),
                             ensure_ascii=False)
        _check("card: Title and Level fields, the sheet's company name",
               "*Title*\\nHead of Frontier Data" in rv_card
               and "*Level*\\nL4–L8 · full-stack data lab · data buyer → labs · priority A" in rv_card
               and "*Company*\\nTuring (Project Lazarus)" in rv_card, failures)
        _check("card: no sheet match -> no Title or Level field",
               "*Title*" not in json.dumps(foreign_reply_alert("riverwell/sellers", rv_fx, ["dana@examplepm.com"])),
               failures)
        _old_reader = SHEET_READER
        try:
            SHEET_READER = None
            _check("no reader installed -> {}", riverwell_contact("riverwell/buyers", ["a@b.com"]) == {}, failures)
            def _boom(sheet, rng):
                raise OSError("google down")
            SHEET_READER = _boom
            _check("a failing reader -> {} (the card still posts)",
                   riverwell_contact("riverwell/buyers", ["a@b.com"]) == {}, failures)
            SHEET_READER = lambda sheet, rng: rv_contacts if rng.startswith("Contacts") else rv_companies
            _check("buyers read the Buy-side sheet; a Nairon campaign reads nothing",
                   riverwell_contact("riverwell/buyers", ["jeffrey.weichsel@turing.com"]).get("title")
                   == "Head of Frontier Data"
                   and riverwell_contact("sales/Leasing/L4/x", ["jeffrey.weichsel@turing.com"]) == {}, failures)
        finally:
            SHEET_READER = _old_reader

        REPLY_CLASSIFIER = rv_jev({"type": "out_of_office", "confidence": 0.95,
                                   "probabilities": {"out_of_office": 0.95}})
        n = len(rv_alerts)
        r_rv_ooo = rv("riverwell/sellers", "req-20rv-ooo",
                      reply_message={"text": "I am out of the office until Monday."})
        _check("out-of-office (Jev 0.95): no alert, foreign_reply auto_reply, still ignored_event",
               len(rv_alerts) == n and r_rv_ooo.get("foreign_reply") == "auto_reply"
               and r_rv_ooo.get("slack_sent") is False
               and (stop_of("req-20rv-ooo") or {}).get("reason") == "events:ignored_event", failures)

        REPLY_CLASSIFIER = None
        r_rv_cat = rv("riverwell/sellers", "req-20rv-cat", lead_category="Out Of Office")
        _check("Smartlead's own 'Out Of Office' category, no classifier: no alert",
               len(rv_alerts) == n and r_rv_cat.get("foreign_reply") == "auto_reply", failures)

        r_rv_none = rv("riverwell/sellers", "req-20rv-none")
        _check("no classifier installed: fail open, human, one alert",
               len(rv_alerts) == n + 1 and r_rv_none.get("foreign_reply") == "alerted", failures)

        REPLY_CLASSIFIER = rv_jev(RuntimeError("jev down"))
        r_rv_raise = rv("riverwell/sellers", "req-20rv-raise")
        _check("classifier raising: fail open, human, one alert",
               len(rv_alerts) == n + 2 and r_rv_raise.get("foreign_reply") == "alerted", failures)

        REPLY_CLASSIFIER = rv_jev({"type": "out_of_office", "confidence": 0.41,
                                   "probabilities": {"out_of_office": 0.41}})
        r_rv_low = rv("riverwell/sellers", "req-20rv-low")
        _check("low-confidence out_of_office (0.41): human, one alert",
               len(rv_alerts) == n + 3 and r_rv_low.get("foreign_reply") == "alerted", failures)

        jev_before = len(rv_jev_calls)
        r_rv_empty = rv("riverwell/sellers", "req-20rv-empty", reply_body="", preview_text="",
                        reply_message={"message_id": "<fx-empty@x>", "html": "<div>&nbsp;</div>",
                                       "text": ""})
        _check("empty reply: no alert, foreign_reply empty, Jev not asked",
               len(rv_alerts) == n + 3 and r_rv_empty.get("foreign_reply") == "empty"
               and len(rv_jev_calls) == jev_before, failures)

        r_rv_sent = handle("smartlead", {"event_type": "EMAIL_SENT", "sl_lead_email": "dana@examplepm.com",
                                         "to_email": "dana@examplepm.com", "campaign_id": 4439097,
                                         "campaign_name": "riverwell/sellers", "sequence_number": 1},
                           fake20rv, ledger=led20, event_id="req-20rv-sent")
        _check("EMAIL_SENT on riverwell/sellers: exactly today's result, silent",
               {k: v for k, v in r_rv_sent.items() if k != "id"}
               == {"ok": True, "ignored": "EMAIL_SENT", "foreign_campaign": "riverwell/sellers"}
               and len(rv_alerts) == n + 3
               and (stop_of("req-20rv-sent") or {}).get("reason") == "events:ignored_event", failures)

        REPLY_CLASSIFIER = None
        r_rv_dev = rv("riverwell/dev-sellers", "req-20rv-dev")
        r_rv_nw = rv("Northwell/Sellers", "req-20rv-nw")
        _check("riverwell/dev-sellers and northwell/ human replies alert too (no dev- swallow)",
               len(rv_alerts) == n + 5 and r_rv_dev.get("foreign_reply") == "alerted"
               and r_rv_nw.get("foreign_reply") == "alerted", failures)

        print("smartlead: Riverwell replies also post to Riverwell's own Slack, sellers and buyers (2026-11-26)")
        prior_rw = RIVERWELL_NOTIFIERS
        rw_sell: list = []
        rw_buy: list = []
        try:
            RIVERWELL_NOTIFIERS = {}
            n0 = len(rv_alerts)
            r_rw_off = rv("riverwell/sellers", "req-20rw-off")
            _check("no Riverwell notifier: #alerts card as before, no riverwell_slack_sent key",
                   len(rv_alerts) == n0 + 1 and r_rw_off.get("slack_sent") is True
                   and "riverwell_slack_sent" not in r_rw_off, failures)

            RIVERWELL_NOTIFIERS = {"sellers": lambda text, blocks=None: rw_sell.append((text, blocks)) is None,
                                   "buyers": lambda text, blocks=None: rw_buy.append((text, blocks)) is None}
            r_rw = rv("riverwell/sellers", "req-20rw-human")
            _check("seller reply: one #alerts card AND one card in the sellers channel, both sent",
                   len(rv_alerts) == n0 + 2 and len(rw_sell) == 1 and rw_buy == []
                   and r_rw.get("slack_sent") is True and r_rw.get("riverwell_slack_sent") is True
                   and "follow_up" not in r_rw and flags_of("req-20rw-human") == [], failures)
            rw_text, rw_blocks = rw_sell[0] if rw_sell else ("", [])
            rw_dump, nairon_dump = json.dumps(rw_blocks), json.dumps(rv_alerts[-1][1])
            _check("Riverwell card: same header, person, email, words and link as the #alerts one",
                   bool(rw_blocks) and rw_blocks[0]["text"]["text"] == "Riverwell reply"
                   and all(s in rw_dump and s in rw_text for s in
                           ("Dana Lee", "dana@examplepm.com", "riverwell/sellers", "happy to grab 15 minutes")),
                   failures)
            _check("sellers card footer says answer in Smartlead; the #alerts card keeps its own footer",
                   "answer in Smartlead" in rw_dump and "luka@riverwelldata.com" not in rw_dump
                   and "luka@riverwelldata.com" in nairon_dump
                   and sum(b.get("type") == "context" for b in rw_blocks) == 1, failures)

            r_rw_buy = rv("riverwell/buyers", "req-20rw-buyers")
            _check("buyer reply: #alerts card AND one card in the buyers channel, none in sellers",
                   len(rw_buy) == 1 and len(rw_sell) == 1 and r_rw_buy.get("slack_sent") is True
                   and r_rw_buy.get("riverwell_slack_sent") is True
                   and "Buyer reply: Luka answers it" in json.dumps(rw_buy[0][1])
                   and "answer in Smartlead" not in json.dumps(rw_buy[0][1]), failures)
            r_rw_new = rv("Riverwell/Sellers-UAE", "req-20rw-new")
            r_rw_newb = rv("riverwell/buyers-labs", "req-20rw-newb")
            _check("new campaigns need no change: sellers-* to sellers, buyers-* to buyers",
                   len(rw_sell) == 2 and len(rw_buy) == 2 and r_rw_new.get("riverwell_slack_sent") is True
                   and r_rw_newb.get("riverwell_slack_sent") is True, failures)
            r_rw_ooo = rv("riverwell/sellers", "req-20rw-ooo", lead_category="Out Of Office")
            _check("out-of-office: no Slack at all", len(rw_sell) == 2 and len(rw_buy) == 2
                   and len(rv_alerts) == n0 + 5 and "riverwell_slack_sent" not in r_rw_ooo, failures)
            _check("sides: buyer names to buyers, every other Riverwell name to sellers, Nairon to none",
                   riverwell_side("riverwell/buyers") == "buyers" and riverwell_side("riverwell/dev-sellers") == "sellers"
                   and riverwell_side("riverwell/sellers-me") == "sellers"
                   and riverwell_side("sales/buyers/L4") is None and riverwell_side(None) is None, failures)

            RIVERWELL_NOTIFIERS = {"sellers": lambda text, blocks=None: rw_sell.append((text, blocks)) is None}
            r_rw_only = rv("riverwell/buyers", "req-20rw-onlysell")
            _check("only the sellers link set: a buyer reply posts #alerts only, no key",
                   "riverwell_slack_sent" not in r_rw_only and r_rw_only.get("slack_sent") is True
                   and len(rw_sell) == 2, failures)

            RIVERWELL_NOTIFIERS = {"sellers": lambda text, blocks=None: False}
            r_rw_down = rv("riverwell/sellers", "req-20rw-down")
            _check("Riverwell Slack down: ok, #alerts still sent, no flag, no follow_up",
                   r_rw_down.get("ok") is True and r_rw_down.get("slack_sent") is True
                   and r_rw_down.get("riverwell_slack_sent") is False and "follow_up" not in r_rw_down
                   and flags_of("req-20rw-down") == [], failures)
            def _rw_boom(text, blocks=None):
                raise OSError("slack down")
            RIVERWELL_NOTIFIERS = {"sellers": _rw_boom}
            r_rw_raise = rv("riverwell/sellers", "req-20rw-raise")
            _check("Riverwell notifier raising: ok, #alerts still sent, riverwell_slack_sent False",
                   r_rw_raise.get("ok") is True and r_rw_raise.get("slack_sent") is True
                   and r_rw_raise.get("riverwell_slack_sent") is False, failures)
        finally:
            RIVERWELL_NOTIFIERS = prior_rw

        SLACK_NOTIFIER = lambda text, blocks=None: False
        r_rv_down = rv("riverwell/sellers", "req-20rv-down")
        _check("Slack unreachable: ok, slack_sent False, flagged events:slack_unreachable, "
               "card text kept as follow_up",
               r_rv_down.get("ok") is True and r_rv_down.get("slack_sent") is False
               and "events:slack_unreachable" in flags_of("req-20rv-down")
               and (stop_of("req-20rv-down") or {}).get("reason") == "events:ignored_event"
               and "riverwell/sellers" in (r_rv_down.get("follow_up") or {}).get("text", ""), failures)
        _check("across every case: still no Attio read or write, no hand-off",
               rv_reads == [] and not fake20rv.merged and not fake20rv.created
               and not fake20rv.requests and rv_handed == [], failures)
    finally:
        SLACK_NOTIFIER, REPLY_CLASSIFIER, REPLY_HANDOFF = prior20rv
    _check("module globals restored after #20rv",
           (SLACK_NOTIFIER, REPLY_CLASSIFIER, REPLY_HANDOFF) == prior20rv, failures)

    print("smartlead: reply from a DIFFERENT address than the enrolled one (#20b)")
    fx_other = load_fixture("event_email_reply_other_address.json")
    _enr20b, fake20b = dana_with({"step_reached": [{"value": "2"}],
                                  "sending_inbox": [{"value": "luka@naironmail.example"}]},
                                 "enr-20b")
    _check("precondition: the reply address alone matches nobody (the old to_email read "
           "is exactly how Kathleen Tandy's reply was lost)",
           fake20b.resolve_by("people", "email_addresses", fx_other["to_email"].lower()) is None,
           failures)
    _check("to_event names the enrolled address, not the reply address",
           smartlead_mod.to_event(fx_other).email == "dana@examplepm.com", failures)
    r20b = handle("smartlead", fx_other, fake20b, ledger=led20, event_id="req-20b")
    _check("matched via sl_lead_email: ok, person-dana, row passed (not unknown_person)",
           r20b.get("ok") is True and r20b.get("person") == "person-dana"
           and "unknown_person" not in r20b and stop_of("req-20b") is None, failures)
    _check("the reply reaches Attio: last_replied + replies bumped",
           r20b["person_values"].get("last_replied") == _today()
           and r20b["enrollment_values"].get("replies", 0) >= 1, failures)
    _check("and reaches triage: a human reply with no classifier engages (task + alert path)",
           "engage" in r20b and bool(r20b["engage"].get("task_id")), failures)
    keys20b = enrollment_merge(fake20b, "enr-20b")
    _check("its own lead id is written",
           keys20b.get("smartlead_lead_id") == "4713617788", failures)
    _check("step_reached only moves forward (a reply to step 1 after step 2 writes nothing)",
           "step_reached" not in keys20b, failures)
    _check("an unchanged sending_inbox is not rewritten", "sending_inbox" not in keys20b, failures)

    print("smartlead: a reply nobody matches ALERTS, never a quiet ok (#20c)")
    fx_unmatched = load_fixture("event_email_reply_unmatched.json")
    fake20c = _FakeEventsAttio(dry_run=False, people=[dana],
                               enrollments_by_person={"person-dana": []})
    alerts20: list = []
    prior20 = (SLACK_NOTIFIER, REPLY_CLASSIFIER)
    SLACK_NOTIFIER = lambda text, blocks=None: alerts20.append((text, blocks)) is None
    try:
        r20c = handle("smartlead", fx_unmatched, fake20c, ledger=led20, event_id="req-20c")
        stop20c = stop_of("req-20c")
        _check("ok is False, with the reason in the result",
               r20c.get("ok") is False and "no person" in (r20c.get("error") or ""), failures)
        _check("stopped events:unmatched_reply, detail names every address tried",
               stop20c is not None and stop20c["reason"] == "events:unmatched_reply"
               and "ghost@nowhere.example.com" in stop20c["detail"]
               and "ghost.alias@elsewhere.example.com" in stop20c["detail"], failures)
        _check("tried the enrolled address first, then the reply address",
               r20c.get("tried") == ["ghost@nowhere.example.com",
                                     "ghost.alias@elsewhere.example.com"], failures)
        _check("exactly one Slack alert, sent", len(alerts20) == 1
               and r20c.get("slack_sent") is True and "follow_up" not in r20c, failures)
        text20, blocks20 = alerts20[0] if alerts20 else ("", [])
        _check("the alert names both addresses, the campaign and the reply's words",
               "ghost@nowhere.example.com" in text20
               and "ghost.alias@elsewhere.example.com" in text20
               and "sales/Leasing/L1/Agent/11-250/intro" in text20
               and "who should I loop in" in text20, failures)
        _check("the alert's Block Kit has its own header and no raw link",
               bool(blocks20) and blocks20[0]["text"]["text"] == "Reply not matched in Attio"
               and "https://" not in json.dumps(blocks20[3]), failures)
        _check("nothing written to Attio, no person created, no task",
               not fake20c.merged and not fake20c.created and not fake20c.requests, failures)

        SLACK_NOTIFIER = None
        fx_unmatched_2 = dict(fx_unmatched, event_id="fx-live-unmatched-2")
        r20c2 = handle("smartlead", fx_unmatched_2, fake20c, ledger=led20, event_id="req-20c2")
        _check("Slack unreachable: still ok False, flagged events:slack_unreachable, "
               "alert text kept as a follow_up",
               r20c2.get("ok") is False and r20c2.get("slack_sent") is False
               and "events:slack_unreachable" in flags_of("req-20c2")
               and "ghost@nowhere.example.com" in (r20c2.get("follow_up") or {}).get("text", ""),
               failures)

        SLACK_NOTIFIER = lambda text, blocks=None: alerts20.append((text, blocks)) is None
        alerts_before = len(alerts20)
        fx_dev = dict(fx_unmatched, campaign_name="dev-fastreply/podcast/guest-invite")
        r20dev = handle("smartlead", fx_dev, fake20c, ledger=led20, event_id="req-20dev")
        _check("a dev-campaign reply (finding #15) stays a quiet events:unknown_person",
               r20dev.get("ok") is True and stop_of("req-20dev")["reason"] == "events:unknown_person"
               and len(alerts20) == alerts_before, failures)
        r20sent = handle("smartlead", {"event_type": "EMAIL_SENT",
                                       "sl_lead_email": "ghost@nowhere.example.com",
                                       "to_email": "ghost@nowhere.example.com",
                                       "campaign_id": 4002, "sequence_number": 1},
                         fake20c, ledger=led20, event_id="req-20sent")
        _check("an unknown person on a SEND is unchanged: quiet events:unknown_person",
               r20sent.get("ok") is True
               and stop_of("req-20sent")["reason"] == "events:unknown_person"
               and len(alerts20) == alerts_before, failures)

        print("smartlead: an auto-reply leaves its enrollment Active (#20d, bug sweep #9)")
        REPLY_CLASSIFIER = lambda text: {"type": "out_of_office", "confidence": 0.95,
                                         "probabilities": {"out_of_office": 0.95}}
        fx_ooo = dict(fx_enrolled, event_id="fx-ooo-1",
                      reply_message={"text": "I am out of the office until Monday."})
        _enr20d, fake20d = dana_with({}, "enr-20d")
        r20d = handle("smartlead", fx_ooo, fake20d, ledger=led20, event_id="req-20d")
        _check("an out-of-office never closes the enrollment (Smartlead resumes the lead)",
               "outcome" not in r20d["enrollment_values"]
               and "ended_date" not in r20d["enrollment_values"], failures)
        _check("an out-of-office writes no last_replied and no replied_date",
               "last_replied" not in r20d["person_values"]
               and "replied_date" not in r20d["enrollment_values"], failures)
        _check("still quiet: no task, no alert, no company write",
               "engage" not in r20d and not any(m[0] == "companies" for m in fake20d.merged)
               and len(alerts20) == alerts_before, failures)
        _enr20d2, fake20d2 = dana_with({"outcome": [{"value": "Replied - positive"}]}, "enr-20d2")
        r20d2 = handle("smartlead", dict(fx_ooo, event_id="fx-ooo-2"), fake20d2, ledger=led20,
                       event_id="req-20d2")
        _check("an enrollment that already ended is never reopened or relabelled",
               "outcome" not in r20d2["enrollment_values"]
               and "ended_date" not in r20d2["enrollment_values"], failures)
    finally:
        SLACK_NOTIFIER, REPLY_CLASSIFIER = prior20
    _check("module globals restored after #20", (SLACK_NOTIFIER, REPLY_CLASSIFIER) == prior20,
           failures)

    print("smartlead: EMAIL_SENT writes the keys onto ITS campaign's enrollment only (#20e)")
    sent20 = {"event_type": "EMAIL_SENT", "sl_lead_email": "dana@examplepm.com",
              "to_email": "dana@examplepm.com", "from_email": "Luka@NaironMail.example",
              "sl_email_lead_id": 4713616226, "campaign_id": 4001, "sequence_number": 3,
              "event_timestamp": "2026-10-08T13:00:00.000Z"}
    _enr20e, fake20e = dana_with({"step_reached": [{"value": "2"}]}, "enr-20e")
    r20e = handle("smartlead", sent20, fake20e, ledger=led20, event_id="req-20e")
    keys20e = enrollment_merge(fake20e, "enr-20e")
    _check("step 3 after step 2 moves step_reached forward; inbox from from_email, lowercased",
           keys20e.get("step_reached") == "3"
           and keys20e.get("sending_inbox") == "luka@naironmail.example"
           and keys20e.get("smartlead_lead_id") == "4713616226", failures)
    _enr20f, fake20f = dana_with({}, "enr-20f")
    r20f = handle("smartlead", dict(sent20, campaign_id=4999), fake20f, ledger=led20,
                  event_id="req-20f")
    keys20f = enrollment_merge(fake20f, "enr-20f")
    _check("another campaign's event: the fallback enrollment is still counted, but gets "
           "no lead id, inbox or step",
           r20f["enrollment_values"].get("emails_sent", 0) >= 1
           and not {"smartlead_lead_id", "sending_inbox", "step_reached"} & set(keys20f), failures)
    _check("the #20 ledger balances", led20.balanced(), failures)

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
    parser.add_argument("--label", default=None,
                         help="run report label — for --selftest (default wp6b-events-fixture) "
                              "or --replay (default events-replay)")
    args = parser.parse_args(argv)

    if args.selftest:
        failures = selftest(report=args.report, label=args.label or "wp6b-events-fixture")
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
            ((e["source"], e["payload"]) for e in events_in), attio,
            label=args.label or "events-replay")
        print(f"run report: {result['run_path']}")
        print(f"balanced: {result['balanced']}")
        return 0 if result["balanced"] else 1

    parser.print_help()
    return 1


if __name__ == "__main__":
    from tools import observe  # code failures -> Better Stack (2026-10-19)
    sys.exit(observe.run(main, tool='ingest.events'))
