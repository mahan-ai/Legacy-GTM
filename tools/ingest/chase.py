"""
The chase (Luka, 2026-10-09): a replied lead who goes quiet gets up to 4
drafted follow-ups. Decision: `context/process/decisions.md` 2026-10-09
"Chase system"; design: `context/flowcharts.html` tab 13.

Code decides WHETHER and WHICH touch; the model only writes the words.

- We answer their reply (fast reply, tab 11), then up to 4 unanswered
  follow-ups (Luka: "2 / 5 / 10 / 20 days, touch 4 lands about 3 weeks
  after our answer"). Touch n is due a FIXED offset `OFFSETS[n-1]` days
  after OUR ANSWER to their latest reply (days 2, 5, 10 and 20 after it),
  not a gap after the previous touch. US Eastern calendar days.
- A due date on a Saturday, a Sunday or a US holiday (`US_HOLIDAYS`) moves
  FORWARD to the next workday (`next_workday`), never back: a touch never
  comes before its offset (audit 2026-10-09: a Thursday answer got touch 1
  the next day, Friday; now it gets it on Monday). Never on the day of our
  previous email either: a touch is due the next workday after it at the
  earliest (a touch sent late would get the next one the same day).
- Any human reply from them resets the chase to touch 0 (the normal reply
  turn answers it); the offsets count again from our answer to it
  (`answer_at`, kept on the record as `chase_answer_at`).
- "Contact me later" with a date (the thread's `follow_up`: an auto-sent
  `later`, a sent draft with a follow-up date, or `add-followup`): nothing
  until that date, then touch 1 ON their date, touches 2-4 5 / 10 / 20 days
  after that date. The old follow-up run IS touch 1 now (`Agent.followups`
  runs the chase).
- Booked on Cal.com (a booking on the thread, or an accepted Cal.com booking
  for their address, upcoming or in the last 30 days): Booked, it stops.
- Soft no / objection: Closed - said no (our one reply already ends
  "Either way, I'll stop emailing."). A second no, opted out
  (`reply_agent.is_opted_out`, the unsubscribe package: the one place that
  reads stop words), or unsubscribed in Smartlead: Stopped, never chased.
  An "Unsubscribe?" card still waiting on Luka: nothing is drafted.
- Touch 4 sent with no reply: Closed - no answer after 4.
- Every touch is a DRAFT for Luka's Send in the lead's existing Slack thread.
  Each touch brings something new: 1 a short bump + the lane's link
  (`demo_url` sales, `podcast_info_url` podcast, `academy_url` content and
  mentorship; never a booking page, no link while that is empty; when an
  email of ours already carried it, the next unused asset of touch 2's list,
  else no link), 2 a
  different asset the lane may link (`reply_agent.LANE_LINKS`; sales:
  `tour_video_url`, `faq_url`, `about_url`; the others `academy_url`: the
  first one set and not used yet), 3 one question, 4 ends exactly
  "Either way, I'll stop emailing." Assets are read with .get; empty ones
  are skipped. "Used" = this chase's touch assets plus every link in OUR
  SENT bodies in Smartlead's thread (`sent_urls`; audit 2026-10-09: Bill
  Sisson got the podcast guest page in our answer, and touch 1 would have
  sent it again).

State lives on the S3 thread record (the engine; Attio only mirrors it):
`touch` (touches SENT since their last reply), `chase_status`,
`chase_next_due`, `chase_next_step`, `last_touch_at`, `chase_answer_at`
(our answer the offsets count from), `chase_touches`
[{touch, draft_id, drafted_at, sent_at, asset, asset_key, from_date, answer_at}].
Sticky statuses (Booked, Closed - said no, Stopped) are only changed by a
new reply; the rest is recomputed from the record every time (`plan`).

This module is pure scheduling + the touch prompt (stdlib only);
`reply_agent.Agent` runs it (`chase`, `_chase_turn`, `_chase_refresh`).

    python3 -m tools.ingest.chase --selftest
"""
from __future__ import annotations

import argparse
import html as html_mod
import json
import re
import subprocess
import sys
import urllib.parse
from datetime import date, datetime, timedelta, timezone

from . import cal as cal_mod

# Luka 2026-10-09: "2 / 5 / 10 / 20 days, touch 4 lands about 3 weeks after
# our answer". Touch n is due OFFSETS[n-1] days after OUR ANSWER to their
# latest reply: fixed offsets, NOT gaps between touches. The one definition:
# lead_lists (the Attio mirror) reads the chase through `plan`.
OFFSETS = (2, 5, 10, 20)
MAX_TOUCHES = len(OFFSETS)
CAL_LOOKBACK_DAYS = 30
STOP_LINE = "Either way, I'll stop emailing."
CAL_BOOKINGS_URL = cal_mod.CAL_API + "/bookings"
DEFAULT_BUCKET = "gtm-hub-ingest-751127636682"
# A weekday run drafts touches until this many seconds have passed (the
# agent Lambda's timeout is 300 s; a touch is one model call, ~30-60 s).
RUN_BUDGET_S = 200

# Statuses: the exact words Attio mirrors.
CHASING = "Chasing"
WAITING_DATE = "Waiting for their date"
WAITING_ANSWER = "Waiting on our answer"
BOOKED = "Booked"
SAID_NO = "Closed - said no"
NO_ANSWER = "Closed - no answer after 4"
STOPPED = "Stopped"
# A lead magnet is owed (Luka, 2026-10-25): no nudges while it is open.
# `plan()` returns this after WAITING_ANSWER and before NO_ANSWER (Stopped,
# Booked and Closed keep precedence; a booking does not cancel the magnet).
MAGNET = "Waiting on the magnet"
# The day-3 delivery draft's placeholder (Luka, 2026-10-25: a magnet is a
# link, never an attachment). Send is refused while it is left in
# (`delivery_refusal`, the reply agent's, outside `send_refusal`).
MAGNET_SLOT = "[MAGNET LINK]"
STICKY = frozenset({BOOKED, SAID_NO, STOPPED})
TERMINAL = frozenset({BOOKED, SAID_NO, NO_ANSWER, STOPPED})
# Fields another path may set on a thread when the lead opted out
# (`opted_out` is the unsubscribe package's, `reply_agent.is_opted_out`).
OPT_OUT_KEYS = ("unsubscribed", "unsubscribed_at", "opt_out", "opted_out", "do_not_contact")
# Reply results that are not a human reply to reset the chase on, and turns
# that failed (review 2026-10-09: a failed turn never moves the status; the
# agent also skips any `ok: False` result).
QUIET_ACTIONS = frozenset({"duplicate", "no_email", "state_unreadable", "empty_reply", "quiet",
                           "posted_auto_reply", "hard_no", "crashed", "slack_failed", "state_conflict",
                           "objection_failed"})
# Reply results of the unsubscribe package that mean they opted out.
OPTED_OUT_ACTIONS = frozenset({"unsubscribed", "after_opt_out"})

TOUCH_1_ASSET = {"sales": "demo_url", "podcast": "podcast_info_url",
                 "content": "academy_url", "mentorship": "academy_url"}
# Touch 2: the first of these the lane may link (`reply_agent.LANE_LINKS`;
# the tour video is sales-only) that is set and not used yet.
TOUCH_2_ASSETS = ("tour_video_url", "faq_url", "academy_url", "about_url")
ASSET_LABELS = {"demo_url": "the demo", "podcast_info_url": "the podcast guest page",
                "academy_url": "the academy", "faq_url": "the FAQ", "tour_video_url": "the tour video",
                "about_url": "the about page", "voice_agent_url": "the voice agent page",
                "security_url": "the security page", "calendar": "the booking page"}

# Luka, 2026-10-13 (Clint's touch 1, Greg's touch 2): the academy goes in his
# own words, written by code right after the model's lines, its link below.
ACADEMY_LINE = ("In the meantime, just wanted to add that I make free AI content for property managers. "
                "If you find it useful, do let me know.")

TOUCH_SCHEMA = {
    "type": "object", "additionalProperties": False,
    "properties": {"reply_text": {"type": "string"}, "why": {"type": "string"}},
    "required": ["reply_text", "why"],
}
TOUCH_INSTRUCTIONS = """You write one follow-up email as Luka, in an email thread where the lead has gone quiet after our last email. It is a draft: Luka reads it and sends it himself.

Rules
- 1 to 3 short lines in Luka's voice (voice.md). Never an em dash. No sign-off: code adds "Best,\\nLuka".
- Read the whole thread and pick up where it stopped, in their own terms: lean on what was said earlier (what our first email said about them, their own words). Never repeat an earlier email of ours word for word, never re-pitch, never guilt them for not answering.
- Every touch before the last drives to a booked conversation (Luka, 2026-10-13): your lines end on the ask for a call, this lane's ask (the playbook's "Follow-ups" section, else its next step). Code adds Luka's open times, his booking link and an offer to use their calendar link right after your lines, so never write a day, a time or a calendar link yourself.
- Do what the CHASE TOUCH section of the user message says this touch brings, exactly; code chose it.
- The only link you may write is the one the CHASE TOUCH section gives, exactly as given. No link when it gives none.
- Only promise what this context pack says. Never invent a time, date, price, number, integration, feature, result, person or link.
- Never open with a made-up question about their job or a hypothetical to "engage" them ("when you get sent in to fix a struggling property, what's the first thing you look at?"). Say plainly, in Luka's own words, why you're writing again (Luka, 2026-10-27: "i hate the fake question in the beginning. need to be more authentic"). The only question is the ask.
- Never mention AI drafting or that you are an assistant.

reply_text: your lines only, plain text, line breaks as newlines.
why: one short line on what this touch brings.

Return only the JSON object."""


# ──────────────────────────────────────────────────────────────── time

def _t(value) -> datetime | None:
    if not value:
        return None
    if isinstance(value, datetime):
        return value if value.tzinfo else value.replace(tzinfo=timezone.utc)
    try:
        moment = datetime.fromisoformat(str(value).strip().replace("Z", "+00:00"))
    except ValueError:
        return None
    return moment if moment.tzinfo else moment.replace(tzinfo=timezone.utc)


def iso(moment: datetime) -> str:
    return moment.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.") + \
        f"{moment.microsecond // 1000:03d}Z"


def et_date(moment: datetime) -> date:
    """The US Eastern calendar day of a moment (the chase counts days there)."""
    return cal_mod.to_local(moment, cal_mod.TZ).date()


def _latest(*moments) -> datetime | None:
    found = [m for m in (_t(x) for x in moments) if m]
    return max(found) if found else None


# ──────────────────────────────────────────────────────────────── plan

def is_opted_out(state: dict | None) -> bool:
    """`reply_agent.is_opted_out` (the unsubscribe package's one test), or
    any other opt-out field on the record. Imported at call time: reply_agent
    imports this module."""
    from .reply_agent import is_opted_out as opted_out
    state = state or {}
    return opted_out(state) or any(state.get(key) for key in OPT_OUT_KEYS)


def is_ignored(state: dict | None) -> bool:
    """A thread closed as `ignored` (a generic-inbox referral: "contact
    info@... or call ...", Luka 2026-10-09) and not written to since: no
    chase, no lead-list entry. The same test `reply_agent.status_reaction`
    archives on (Daisey Alvarez, 2026-10-12)."""
    state = state or {}
    at = str((state.get("ignored") or {}).get("at") or "")
    return bool(at) and at >= str(state.get("last_reply_at") or "") and not state.get("open_drafts")


def stop_reason(state: dict) -> str:
    """Why this thread is never chased, or "" (opt-out, an ignored
    generic-inbox referral, a second no, a stored Stopped)."""
    if is_opted_out(state):
        return "opted out"
    if is_ignored(state):
        return "ignored (generic inbox referral)"
    if state.get("chase_status") == STOPPED:
        return state.get("chase_reason") or "stopped"
    if (state.get("objection") or {}).get("closed_at"):
        return "they said no twice"
    return ""


def stop_kind(state: dict | None) -> str:
    """Why a Stopped thread stopped, for the Attio mirror: "unsubscribed"
    (opted out, or unsubscribed in Smartlead) or "said no" (a second no)."""
    state = state or {}
    if is_opted_out(state) or "unsubscribed" in str(state.get("chase_reason") or "").lower():
        return "unsubscribed"
    return "said no"


def unsub_pending(state: dict | None) -> bool:
    """An "Unsubscribe?" card (the unsubscribe package's `unsub_confirm`)
    still waiting on Luka's click: nothing is drafted until he decides."""
    return str(((state or {}).get("unsub_confirm") or {}).get("status") or "") in ("pending", "working")


# US federal holidays, observed dates (a Saturday one is observed the Friday
# before, a Sunday one the Monday after), 2026-2027: New Year's Day, MLK
# Day, Presidents' Day, Memorial Day, Juneteenth, Independence Day, Labor
# Day, Thanksgiving, Christmas. Columbus Day and Veterans Day are left out:
# property management offices stay open (audit 2026-10-09). Extend before 2028.
US_HOLIDAYS = frozenset(date.fromisoformat(d) for d in (
    "2026-01-01", "2026-01-19", "2026-02-16", "2026-05-25", "2026-06-19", "2026-07-03", "2026-09-07",
    "2026-11-26", "2026-12-25",
    "2027-01-01", "2027-01-18", "2027-02-15", "2027-05-31", "2027-06-18", "2027-07-05", "2027-09-06",
    "2027-11-25", "2027-12-24", "2027-12-31"))


def next_workday(day: date) -> date:
    """`day`, or the first day after it that is not a Saturday, a Sunday or
    a US holiday (`US_HOLIDAYS`)."""
    while day.weekday() >= 5 or day in US_HOLIDAYS:
        day += timedelta(days=1)
    return day


def prev_workday(day: date) -> date:
    """`day`, or the first day before it that is not a Saturday, a Sunday or
    a US holiday: the magnet delivery draft's `draft_due` is the last
    workday ON OR BEFORE yes + 3 days (never a day the chase hasn't reached
    yet, the way `next_workday` reaches forward for a touch)."""
    while day.weekday() >= 5 or day in US_HOLIDAYS:
        day -= timedelta(days=1)
    return day


def _due(base: date, days: int, after: datetime | None = None) -> str:
    """`base` + `days` as YYYY-MM-DD, a weekend or a US holiday moved FORWARD
    to the next workday (never earlier than the offset); never on or before
    the day of our previous email (`after`): the next workday after it at
    the earliest."""
    due = next_workday(base + timedelta(days=days))
    if after is not None:
        due = max(due, next_workday(et_date(after) + timedelta(days=1)))
    return due.isoformat()


def their_last_reply(state: dict) -> datetime | None:
    """Their last human reply we handled: `last_reply_at`, else the moment a
    reply opened the thread (a hand-made follow-up thread opened on no reply)."""
    moment = _t(state.get("last_reply_at"))
    if moment:
        return moment
    return _t(state.get("opened_at")) if state.get("kind") != "followup" else None


def our_last_email(state: dict) -> datetime | None:
    """Our last email: the agent's last send, or a later SENT Smartlead
    showed the run (`smartlead_last_sent_at`)."""
    return _latest(state.get("last_sent_at"), state.get("smartlead_last_sent_at"))


def follow_live(state: dict) -> bool:
    """A promised date that still stands: no reply from them since the promise."""
    follow = state.get("follow_up") or {}
    if not follow.get("date"):
        return False
    last_reply, promised = their_last_reply(state), _t(follow.get("promised_at"))
    return not (last_reply and promised and last_reply > promised)


def touches(state: dict) -> list[dict]:
    """This chase's touches (drafted after their last reply), oldest first;
    a follow-up draft on their date counts as touch 1."""
    last_reply = their_last_reply(state)
    out = [dict(t) for t in state.get("chase_touches") or []
           if isinstance(t, dict) and (not last_reply or (_t(t.get("drafted_at")) or last_reply) > last_reply)]
    follow = state.get("follow_up") or {}
    if follow.get("draft_id") and follow_live(state) \
            and not any(t.get("draft_id") == follow["draft_id"] for t in out):
        out.append({"touch": 1, "draft_id": follow["draft_id"], "drafted_at": follow.get("drafted_at"),
                    "sent_at": follow.get("sent_at"), "from_date": follow.get("date")})
    return sorted(out, key=lambda t: str(t.get("drafted_at") or ""))


def is_sent(touch: dict, state: dict) -> bool:
    """Sent by Send (`sent_at`), or gone from the open drafts with a send of
    ours after it was drafted."""
    if touch.get("sent_at"):
        return True
    drafted, last_sent = _t(touch.get("drafted_at")), _t(state.get("last_sent_at"))
    return bool(drafted and last_sent and last_sent >= drafted
                and touch.get("draft_id") not in (state.get("open_drafts") or []))


def answer_at(state: dict) -> datetime | None:
    """OUR ANSWER to their latest reply, the moment the offsets count from.
    Kept on the record as `chase_answer_at` (and on each touch) once seen,
    because a sent touch moves `last_sent_at` on; until then our last email,
    when it came after their reply and no touch of this chase went out.
    None while their reply is unanswered."""
    last_reply = their_last_reply(state)

    def after_reply(moment):
        return moment if moment and (not last_reply or moment > last_reply) else None

    stored = after_reply(_t(state.get("chase_answer_at")))
    if stored:
        return stored
    chased = touches(state)
    for t in chased:
        moment = after_reply(_t(t.get("answer_at")))
        if moment:
            return moment
    if any(is_sent(t, state) for t in chased):
        return None
    return after_reply(our_last_email(state))


def plan(state: dict, now: datetime) -> dict:
    """The chase for one thread record: `status`, `sent` (touches sent since
    their last reply), the next `touch` and its `due` date (YYYY-MM-DD, ET),
    the `pending` touch draft, `from_date` when touch 1 waits for their date,
    and `why`. Pure: reads the record only."""
    state = state or {}
    out = {"status": CHASING, "sent": 0, "touch": None, "due": None, "pending": None,
           "from_date": None, "why": "", "last_touch_at": state.get("last_touch_at"), "answer_at": None}
    reason = stop_reason(state)
    if reason:
        return {**out, "status": STOPPED, "why": reason}
    stored = state.get("chase_status")
    if stored == BOOKED or state.get("bookings"):
        return {**out, "status": BOOKED, "why": "booked on Cal.com"}
    if stored == SAID_NO or (stored is None and state.get("kind") == "objection"
                             and not (state.get("objection") or {}).get("re_engaged_at")):
        return {**out, "status": SAID_NO, "why": "a soft no or an objection: our one reply was the last email"}
    if unsub_pending(state):
        return {**out, "status": WAITING_ANSWER, "why": "an Unsubscribe? card is waiting on Luka"}
    anchor = answer_at(state)
    if anchor:
        out["answer_at"] = iso(anchor)
    chased = touches(state)
    sent = [t for t in chased if is_sent(t, state)]
    open_drafts = state.get("open_drafts") or []
    pending = next((t for t in chased if not is_sent(t, state) and t.get("draft_id") in open_drafts), None)
    n = len(sent)
    out["sent"] = n
    if sent:
        out["last_touch_at"] = max((str(t.get("sent_at") or "") for t in sent), default="") \
            or state.get("last_touch_at")
    if pending:
        drafted = _t(pending.get("drafted_at"))
        return {**out, "touch": int(pending.get("touch") or n + 1), "pending": pending,
                "due": et_date(drafted).isoformat() if drafted else None,
                "from_date": pending.get("from_date"),
                "why": f"touch {pending.get('touch')} drafted, waiting for Send"}
    follow = state.get("follow_up") or {}
    if n == 0 and follow_live(state) and not follow.get("drafted_at"):
        their = str(follow["date"])
        due = _due(date.fromisoformat(their[:10]), 0, our_last_email(state))
        return {**out, "status": WAITING_DATE if due > et_date(now).isoformat() else CHASING,
                "touch": 1, "due": due, "from_date": their,
                "why": f"they asked us to come back on {their}" + (f" (drafted {due}, the next workday)"
                                                                     if due != their else "")}
    last_reply, last_sent = their_last_reply(state), our_last_email(state)
    if not last_sent or (last_reply and last_reply > last_sent):
        return {**out, "status": WAITING_ANSWER, "why": "their reply is not answered yet (the reply turn owns it)"}
    if magnet_open(state):
        # A lead magnet is owed: no nudges while it is open (Luka, 2026-10-25).
        # Booked/Said no/Stopped already returned above; a booking does not
        # cancel the magnet (it is noted inside the booking card instead).
        return {**out, "status": MAGNET, "why": f"a magnet is owed ({magnet_stage(state)})"}
    if n >= MAX_TOUCHES:
        return {**out, "status": NO_ANSWER, "why": f"{MAX_TOUCHES} touches sent, no reply"}
    their_date = next((str(t["from_date"]) for t in chased if t.get("from_date")), None) if n else None
    if their_date:
        # Touch 1 went out on their date: touches 2-4 are 5 / 10 / 20 days after that date.
        base, since = date.fromisoformat(their_date[:10]), f"their date ({their_date[:10]})"
    else:
        # Fixed offsets from our answer (a legacy record with no answer kept: our last email).
        moment = anchor or last_sent
        base, since = et_date(moment), f"our answer ({et_date(moment).isoformat()})"
    due = _due(base, OFFSETS[n], last_sent)
    target = base + timedelta(days=OFFSETS[n])
    return {**out, "touch": n + 1, "due": due,
            "why": f"{OFFSETS[n]} days after {since}" + (
                "" if due == target.isoformat()
                else " (a weekend or US holiday: the next workday)" if due == next_workday(target).isoformat()
                else " (not on the day of our last email: the next workday)")}


def due_touch(state: dict, now: datetime) -> dict | None:
    """`{touch, due}` when a touch should be drafted today (ET), else None
    (not due yet, a draft already waiting, or no chase)."""
    p = plan(state, now)
    if p["touch"] and not p["pending"] and p["due"] and p["due"] <= et_date(now).isoformat():
        return {"touch": p["touch"], "due": p["due"]}
    return None


# ──────────────────────────────────────────────────────────────── replies

def status_after_reply(result: dict, ev: dict, state: dict) -> str:
    """A human reply resets the chase to touch 0; its reading picks the
    branch (Luka, 2026-10-09). Booked and Stopped stay put. The chase reads
    no stop words of its own: the unsubscribe package does (opted out ->
    Stopped; an "Unsubscribe?" card waits on Luka in `plan`; "Not an
    opt-out" chases again)."""
    action = str(result.get("action") or "")
    prior = state.get("chase_status")
    jev = ev.get("reply_class") or {}
    try:
        sure = float(jev.get("confidence") or 0) >= 0.6
    except (TypeError, ValueError):
        sure = False
    if is_opted_out(state) or action in OPTED_OUT_ACTIONS:
        return STOPPED
    if action == "objection_closed":
        return STOPPED
    if prior == STOPPED:
        return STOPPED
    if action == "unsub_card":
        # Waiting on Luka's click (`plan`: Waiting on our answer); his click decides.
        return prior if prior == BOOKED else CHASING
    if result.get("booked") or state.get("bookings") or prior == BOOKED:
        return BOOKED
    if result.get("wrong_person"):
        # The reply turn routed it as the wrong person and drafted "who handles
        # leasing?": that ask is chased, never a no, whatever Jev read
        # (Jennifer Millican, 2026-10-12: "I do not oversee those communities...",
        # Jev not_interested, closed as said no and her ask never chased).
        return CHASING
    if action == "objection_opened" or result.get("objection") in ("soft_no", "objection"):
        return SAID_NO
    intent = result.get("intent")
    if intent == "objection":
        return SAID_NO
    # Jev's "unsubscribe" alone is a no, never an opt-out (only the unsubscribe
    # package unsubscribes); once Luka said "Not an opt-out" it is not even that.
    no_types = ("not_interested",) + (() if ev.get("opt_out_cleared") else ("unsubscribe",))
    if sure and jev.get("type") in no_types and intent not in ("yes", "later", "question"):
        return SAID_NO
    return CHASING


def mark_sent(state: dict, draft_id: str | None, at: str) -> bool:
    """A touch draft went out (Send): its `sent_at`, the thread's
    `last_touch_at`. True when `draft_id` was a touch of this chase."""
    if not draft_id:
        return False
    hit = False
    for t in state.get("chase_touches") or []:
        if isinstance(t, dict) and t.get("draft_id") == draft_id and not t.get("sent_at"):
            t["sent_at"] = at
            hit = True
    if (state.get("follow_up") or {}).get("draft_id") == draft_id:
        state["follow_up"].setdefault("sent_at", at)
        hit = True
    if hit:
        state["last_touch_at"] = at
    return hit


# ──────────────────────────────────────────────────────────────── magnet
#
# The lead magnet track (Luka, 2026-10-25): a magnet yes pauses the normal
# touches; on day 3 the chase drafts the delivery email with `MAGNET_SLOT`;
# Luka pastes in the link and Sends; the 2/5/10/20-day nudges then count
# from delivery. State lives on the thread record as `magnet` (set by the
# reply agent, RA-2/RA-4b): {id, name, hook_id, hook_name, config_version,
# status: needed|drafted|delivered|cancelled, draft_due, deliver_by,
# delivered_at, delivered_via, delivered_by, cancelled_at, cancel_reason}.

def magnet_record(state: dict | None) -> dict | None:
    m = (state or {}).get("magnet")
    return m if isinstance(m, dict) else None


def magnet_open(state: dict | None) -> bool:
    """True while a magnet is owed (needed, or its delivery draft is out but
    not yet sent): the chase pauses while this is true."""
    m = magnet_record(state)
    return bool(m) and m.get("status") in ("needed", "drafted")


def magnet_stage(state: dict | None) -> str | None:
    """The magnet's status, or None when there is no magnet on this
    thread."""
    m = magnet_record(state)
    return m.get("status") if m else None


def magnet_due(state: dict | None) -> str | None:
    """`draft_due` while the magnet is still `needed` (the day the chase
    drafts the delivery email); None once it is drafted, delivered,
    cancelled, or there is no magnet."""
    m = magnet_record(state)
    return m.get("draft_due") if m and m.get("status") == "needed" else None


def magnet_cancel_reason(state: dict | None) -> str | None:
    """Why an open magnet should be cancelled now (an opt-out or a second
    no: the same reasons that end the chase, `stop_reason`), or None while
    it should stay open."""
    if not magnet_open(state):
        return None
    return stop_reason(state or {}) or None


def magnet_dates(yes_day: date) -> dict:
    """`draft_due` = the last workday on or before `yes_day` + 3 days, never
    earlier than the next workday after `yes_day` (so a Friday yes still
    gets at least one full business day before the draft); `deliver_by` =
    `yes_day` + 5 calendar days (Luka's 5-day promise, not workday-shifted:
    the deadline is a deadline, the draft date is what moves)."""
    draft_due = max(prev_workday(yes_day + timedelta(days=3)), next_workday(yes_day))
    return {"draft_due": draft_due.isoformat(), "deliver_by": (yes_day + timedelta(days=5)).isoformat()}


def mark_magnet_delivered(state: dict, at: str, *, via: str, by: str | None = None) -> bool:
    """The magnet delivered (Send on the delivery draft, or a manual mark):
    status -> delivered, `delivered_at`/`delivered_via`/`delivered_by` set,
    and `chase_answer_at` reset to `at` so the 2/5/10/20-day nudges count
    from delivery, not from the original yes. True when there was an open
    magnet to deliver."""
    m = magnet_record(state)
    if not m or m.get("status") not in ("needed", "drafted"):
        return False
    m["status"], m["delivered_at"], m["delivered_via"], m["delivered_by"] = "delivered", at, via, by
    state["magnet"] = m
    state["chase_answer_at"] = at
    return True


MAGNET_DELIVERY_SCHEMA = {
    "type": "object", "additionalProperties": False,
    "properties": {"reply_text": {"type": "string"}, "offer_times": {"type": "boolean"},
                  "why": {"type": "string"}},
    "required": ["reply_text", "offer_times", "why"],
}

MAGNET_DELIVERY_INSTRUCTIONS = """You write the delivery email for a lead magnet Luka promised this lead, in their existing Slack thread. It is a draft: Luka reads it, pastes the real link in where the placeholder is, and sends it himself.

Rules
- 1 to 3 short lines in Luka's voice (voice.md). Never an em dash. No sign-off: code adds "Best,\\nLuka".
- Say it is ready, in their own terms: what they said yes to, what our first email offered. Never repeat the magnet line word for word, never re-pitch.
- Code adds the link placeholder as its own line, directly after the line that says what it is: never write a link, a URL or the word "attached" yourself (a magnet is a link, never a file), and never put anything before that line but the one that says what it is.
- Answer any open question from their last reply if the brief carries one.
- offer_times: true only when the Reply context says to offer call times now; then end on exactly one short sentence offering a call, nothing else: never ask what times work or list times yourself (code adds that question and the times). Otherwise end warmly, with no ask and no mention of times.
- Only promise what this context pack says. Never invent a time, date, price, number, integration, feature, result, person or link.
- Never mention AI drafting or that you are an assistant.

reply_text: your lines only, plain text, line breaks as newlines (code adds the link placeholder and, if offer_times, the times block).
offer_times: true or false, per the rule above.
why: one short line on what this draft delivers.

Return only the JSON object."""


# A times question in the model's own lines (e.g. "Which of these times
# works best for you?", "Here are a few times that work:"): the appended
# ASK_LINE block (cal.ASK_LINE) already asks this and lists the times, so a
# second one in the opening reads as two questions (DS6, 2026-10-28).
# Matched per sentence, never per line, since the model sometimes tacks the
# question onto the call-ask sentence rather than giving it its own line.
#
# Narrow on purpose: only the two shapes that duplicate the times block are
# stripped, never "any sentence with 'time' and a '?'". The call-offer
# sentence the instructions ask for ("Do you have time for a quick call to
# go through it together?", "Want to find a time to walk through it
# together?") mentions time too, and is the one ask the draft must keep.
#
# 1. A times lead-in: "Here are / Here is / Here's (straight or curly
#    apostrophe) [a few / some / my ...] times" followed by a scheduling
#    tail ("that work", "I'm free", "this week", ":" or the end), so a
#    frequency statement ("Here are a few times renters reached voicemail")
#    is kept.
# 2. A times-choice question, ending in "?": "Which (of these) time(s)...",
#    "What time(s) works...", "Would/Do any of these times...", "When is a
#    good time...".
# 3. A pick from listed times, anywhere in the sentence, "?" or not: "any /
#    which / whichever / one / either of these (or those) times" ("Let me
#    know which of these times works.", "Pick whichever of these times
#    suits you."). Only the appended block lists times, so "these times"
#    always points at it.
#
# No exemption for a sentence that names the call: "Would any of these
# times work for a quick call to go through it?" is the same second
# question DS6 fixed, one word different, so it is stripped too (W7i
# verifier, 2026-10-28). Tradeoff, decided: when that sentence was the
# draft's only call mention, the draft goes out with the times block right
# after the slot and no call sentence of its own; the block still asks for
# a time, the instructions tell the model to write the call offer as its
# own sentence, and Luka reads every draft before Send. Code never writes
# a replacement call sentence (copy is the model's and Luka's).
_TIMES_FILLER = r"^\s*(?:(?:so|and|also|then|just|great|perfect|ok(?:ay)?)[,!]?\s+)?"
_TIMES_LEADIN = re.compile(
    _TIMES_FILLER
    + r"here(?:\s+are|\s+is|['\u2019]s)\s+"
    r"(?:(?:a|the|few|couple|of|some|several|my|our|two|three|four|open|free|available|possible|good)\s+){0,4}"
    r"times\b"
    r"(?:\s*[:.!]?\s*$|\s*:|\s+(?:that|which)\s+(?:work|works|suit|suits|fit|fits|might|could|would|should)\b"
    r"|\s+(?:i|i['\u2019]m|we|luka)\b|\s+(?:this|next|on|to|for)\b)",
    re.I)
_TIMES_CHOICE = re.compile(
    _TIMES_FILLER
    + r"(?:which\s+(?:(?:one\s+)?of\s+(?:these|those|the)\s+)?(?:days?\s+(?:and|or|&)\s+)?times?\b"
    r"|what\s+(?:days?\s+(?:and|or|&)\s+)?times?\s+(?:works?|would|suits?|fits?|is|are|do|does|could|should)\b"
    r"|(?:would|will|do|does|can|could)\s+(?:any|one|either)\s+of\s+(?:these|those|the)\s+times?\b"
    r"|when\s+(?:is|would\s+be|works?\s+as)\s+(?:a\s+)?(?:good|best|convenient)\s+time\b)",
    re.I)
_TIMES_PICK = re.compile(r"\b(?:any|which|whichever|one|either)\s+of\s+(?:these|those)\s+times?\b", re.I)


def _is_times_ask(sentence: str) -> bool:
    """True when `sentence` is a times lead-in, a times-choice question or a
    pick from the listed times (see above), whether or not it names the
    call."""
    s = sentence.strip()
    if not s:
        return False
    return bool(_TIMES_LEADIN.match(s) or _TIMES_PICK.search(s)
                or (s.endswith("?") and _TIMES_CHOICE.match(s)))


def _drop_times_question(line: str) -> str:
    """`line` with any sentence that asks or offers times removed (a times
    lead-in, a times-choice question or a pick from the listed times), the
    rest kept as-is."""
    sentences = re.split(r"(?<=[.!?])\s+", line.strip())
    return " ".join(s for s in sentences if s and not _is_times_ask(s)).strip()


# voice.md rule 3 allows opening on just the lead's first name ("Riley,")
# with nothing else on the line. That line never says what the magnet is,
# so the slot has to skip past it rather than landing right after it.
# Narrow on purpose: one bare word plus a comma, nothing else on the line.
# The word starts with any letter, accented included ("Élodie,"), and may
# carry a straight or curly apostrophe or a hyphen ("O’Brien,", "Mary-Jo,").
_GREETING_ONLY = re.compile(r"^[^\W\d_][\w'’-]*,\s*$")


def finish_delivery(text: str) -> str:
    """The model's delivery lines, made to carry exactly one line holding
    `MAGNET_SLOT`, placed right after the line that says what it is (never
    pushed to the end by a later call ask): any slot the model wrote itself
    is dropped (it is told never to write a link, but a draft is still read
    before Send) and the canonical line is inserted in that one spot. A
    times question the model wrote (DS6, 2026-10-28: duplicates the
    appended ASK_LINE block) is stripped from every line, and any line that
    strip empties is dropped. No sign-off (`compose` adds it)."""
    text = _strip_signoff(text)
    if not text:
        return ""
    lines = [_drop_times_question(ln) for ln in text.splitlines() if MAGNET_SLOT not in ln]
    lines = [ln for ln in lines if ln]
    if not lines:
        return ""
    insert_at = 2 if len(lines) > 1 and _GREETING_ONLY.match(lines[0]) else 1
    lines.insert(min(insert_at, len(lines)), MAGNET_SLOT)
    return "\n".join(lines).strip()


# ──────────────────────────────────────────────────────────────── assets

def _asset_url(key: str, lane: str | None, assets: dict) -> str:
    if key == "calendar":
        return cal_mod.lane_link(assets, lane) if lane else ""
    value = (assets or {}).get(key)
    return value.strip() if isinstance(value, str) and value.strip().startswith("http") else ""


_URL_IN_BODY = re.compile(r"https?://[^\s\"'<>]+")


def _norm_url(url) -> str:
    """A link as compared for "already sent": no ?query, no trailing
    punctuation or slash, lower case (the #fragment is kept: the tour video
    and the FAQ are two anchors of one page)."""
    base, _, fragment = str(url or "").strip().rstrip(".,;:!?)]}").partition("#")
    return (base.split("?")[0].rstrip("/") + (f"#{fragment}" if fragment else "")).lower()


def sent_urls(history) -> list[str]:
    """Every link in OUR SENT bodies of Smartlead's message history (an href
    or plain text, html entities read), in order, no repeats (audit
    2026-10-09: Bill Sisson's answer carried the podcast guest page)."""
    out: list[str] = []
    for item in history or []:
        if not isinstance(item, dict) or str(item.get("type") or "").upper() != "SENT":
            continue
        for url in _URL_IN_BODY.findall(html_mod.unescape(str(item.get("email_body") or ""))):
            url = url.rstrip(".,;:!?)]}")
            if url not in out:
                out.append(url)
    return out


def used_links(state: dict, sent=None) -> list[str]:
    """The links this lead already got from us: this chase's touch assets
    plus every link in our SENT bodies (`sent`, read from Smartlead now;
    else the record's `sent_urls` from the last run)."""
    return [t.get("asset") for t in touches(state)] + list(
        (state.get("sent_urls") if sent is None else sent) or [])


def touch_asset(touch: int, lane: str | None, assets: dict, used=()) -> tuple[str | None, str]:
    """`(key, url)` this touch links to, or `(None, "")`: touch 1 the lane's
    link (`TOUCH_1_ASSET`; never a booking page: no link while it is empty;
    already sent (`used`, e.g. in our answer): the next unused asset of
    touch 2's list, else none), touch 2 the first asset this lane may link
    (`reply_agent.LANE_LINKS`, the tour video for sales) that is set and not
    used yet, touches 3 and 4 none."""
    from .reply_agent import LANE_LINKS
    used = {_norm_url(u) for u in used if u}
    allowed = set(LANE_LINKS.get(lane or "", ())) | ({"tour_video_url"} if lane == "sales" else set())
    lane_assets = [k for k in TOUCH_2_ASSETS if k in allowed]
    if touch == 1:
        first = TOUCH_1_ASSET.get(lane or "")
        if not (first and _asset_url(first, lane, assets)):
            return None, ""
        keys = [first] + [k for k in lane_assets if k != first]
    elif touch == 2:
        keys = lane_assets
    else:
        keys = []
    for key in keys:
        url = _asset_url(key, lane, assets)
        if url and _norm_url(url) not in used:
            return key, url
    return None, ""


def touch_brief(touch: int | None, key: str | None, url: str, *, with_url: bool = True) -> str:
    """What the touch brings, for the listing (with the link) and Attio's
    next step (without)."""
    if not touch:
        return ""
    label = ASSET_LABELS.get(key or "", key or "")
    link = f" ({url})" if url and with_url else ""
    times = " + times to book"
    if touch == 1:
        return (f"touch 1: a short bump + {label}{link}" if url else "touch 1: a short bump (no link set)") + times
    if touch == 2:
        return (f"touch 2: something new, {label}{link}" if url
                else "touch 2: something new (no unused asset set: one new fact from the pack)") + times
    if touch == 3:
        # Luka 2026-10-27 (Clint's touch 3 opened "when you get sent in to fix a
        # property that's struggling, what's the first thing you look at?"): "i
        # hate the fake question in the beginning. need to be more authentic".
        return "touch 3: one honest line on why you're writing again, no quiz question" + times
    return f"touch 4: the last email, ends \"{STOP_LINE}\""


def next_step(p: dict, brief: str = "") -> str:
    """Attio's next step for a plan."""
    if p["status"] in TERMINAL:
        return "none"
    if p["status"] == WAITING_ANSWER:
        return "Luka: answer their reply"
    if p.get("pending"):
        return f"Luka: Send touch {p['touch']} (draft in Slack)"
    return brief or (f"touch {p['touch']}" if p.get("touch") else "none")


def apply_plan(state: dict, p: dict, brief: str = "") -> bool:
    """The plan onto the record (`touch`, `chase_status`, `chase_next_due`,
    `chase_next_step`, `last_touch_at`); True when anything changed."""
    new = {"touch": p["sent"], "chase_status": p["status"],
           "chase_next_due": None if p["status"] in TERMINAL or p["status"] == WAITING_ANSWER else p["due"],
           "chase_next_step": next_step(p, brief)}
    if p.get("last_touch_at"):
        new["last_touch_at"] = p["last_touch_at"]
    if p.get("answer_at"):
        new["chase_answer_at"] = p["answer_at"]
    changed = any(state.get(k) != v for k, v in new.items())
    state.update(new)
    return changed


def sync_extra(state: dict) -> dict:
    """The fields the Attio mirror (`lead_lists.sync_lead`) gets: the touch,
    the chase status in the chase's words (mapped to the list's options at
    the sync boundary, `lead_lists.attio_status`) and the last touch. The
    next step and its due date come from the same `plan` there."""
    return {"touch": int(state.get("touch") or 0), "chase_status": state.get("chase_status"),
            "last_touch_at": state.get("last_touch_at")}


# ──────────────────────────────────────────────────────────────── the touch

def code_line(key: str | None, url: str) -> str:
    """The asset line code writes, its link as the next paragraph, or ""
    (the model writes its own link line). The academy only: Luka's words
    (`ACADEMY_LINE`, 2026-10-13). It goes AFTER the times block, right
    before the sign-off (Luka: "the focus ... should be the calendar
    pieces")."""
    return f"{ACADEMY_LINE}\n\n{url}" if key == "academy_url" and url else ""


def touch_prompt(touch: int, key: str | None, url: str, *, last_email: str | None = None,
                 from_date: str | None = None) -> str:
    """The CHASE TOUCH section of the user message."""
    lines = [f"CHASE TOUCH {touch} OF {MAX_TOUCHES}. This is not an answer to a new reply: their last "
             "reply (shown above as \"The reply to answer now\") was already answered, and they have "
             "not written since our last email" + (f" ({last_email})." if last_email else ".")]
    if from_date:
        lines.append(f"They asked us to come back around {from_date}, and that day has come. Pick up "
                     "their own words, Luka's line (2026-10-13): \"<first name>, you said to try back this "
                     "week, so here I am.\"")
    label = ASSET_LABELS.get(key or "", key or "")
    lines.append("What this touch brings (code chose it; follow it exactly):")
    by_code = bool(code_line(key, url))
    if by_code:
        link_rule = (f"Code adds one line about {label} and its link at the end, after the times: never "
                     "mention it, never write a link.")
    if touch == 1:
        lines.append("- A short bump that picks up the thread, then the ask for the call. "
                     + (link_rule if by_code else f"Write this link exactly once: {url} ({label})." if url
                        else "No link."))
    elif touch == 2:
        lines.append(("- Something new: one line on what they get from it, then the ask for the call. "
                      + link_rule) if by_code else
                     f"- Something new they have not seen: {label}, this link written exactly once: {url}, "
                     "with one line on why it is worth a look, then the ask for the call. Never repeat an "
                     "earlier link." if url else
                     "- Something new they have not seen: one useful fact from the pack (nairon.md or the "
                     "lane playbook) our earlier emails did not use, then the ask for the call. No link.")
    elif touch == 3:
        lines.append("- One easy question that leads to the call (about their situation or this lane's ask) "
                     "and nothing else. No link, no pitch.")
    else:
        lines.append(f"- The last email: one or two short, warm lines, no link, no new ask. The last line "
                     f"must be exactly: {STOP_LINE}")
    return "\n".join(lines)


def _strip_signoff(text: str) -> str:
    """The reply agent's one rule (any closing + "Luka" / "Luka Eric",
    review 2026-10-09), so a touch never carries two sign-offs."""
    from .reply_agent import strip_signoff
    return strip_signoff(text)


def finish_text(text: str, touch: int, url: str, key: str | None = None) -> str:
    """The model's lines, made to carry what the touch must: touch 1/2 its
    link (not the academy: `code_line` goes after the times block), touch 4
    the stop line as its last line (added by code when the model left it
    out). No sign-off (`compose` adds it)."""
    text = _strip_signoff(text)
    if not text:
        return ""
    if touch in (1, 2) and url and not code_line(key, url) and url not in text:
        text += "\n" + url
    if touch == MAX_TOUCHES:
        last = text.rstrip().splitlines()[-1].strip().rstrip(".!").lower()
        if last != STOP_LINE.rstrip(".").lower():
            text = text.rstrip() + "\n" + STOP_LINE
    return text


_LINK = re.compile(r"https?://\S+")


def touch_problems(text: str, touch: int) -> list[str]:
    """What a reader should look at before Send (it is a draft anyway)."""
    problems = []
    # `text`: the touch's own lines, before code adds the times block (its
    # booking link and "Would any of these times work" are not the touch's).
    if touch >= 3 and _LINK.search(text or ""):
        problems.append(f"touch {touch} carries a link")
    if touch == 3 and (text or "").count("?") > 1:
        problems.append("touch 3 asks more than one question")
    return problems


# ──────────────────────────────────────────────────────────── live checks

def _norm_id(value) -> str:
    return str(value or "").strip().strip("<>").strip().lower()


def history_facts(history: list[dict], processed=(), *, known_sent=None, promised=None) -> dict:
    """From Smartlead's message history: our latest SENT (`last_sent`), a
    queued SENT of ours (`queued`), and a REPLY from them newer than our last
    email / the promise that the agent never handled (`new_reply`)."""
    last_sent, queued = None, False
    for item in history or []:
        if str(item.get("type") or "").upper() == "SENT":
            moment = _t(item.get("time"))
            if moment is None:
                queued = True
            elif last_sent is None or moment > last_sent:
                last_sent = moment
    anchor = _latest(last_sent, known_sent, promised)
    seen = set(processed or ())
    new_reply = None
    for item in history or []:
        if str(item.get("type") or "").upper() != "REPLY":
            continue
        moment = _t(item.get("time"))
        mid = _norm_id(item.get("message_id"))
        if not moment or (anchor and moment <= anchor) or (mid and {f"mid:{mid}", f"replay:{mid}"} & seen):
            continue
        if new_reply is None or moment > _t(new_reply.get("time")):
            new_reply = item
    return {"last_sent": last_sent, "queued": queued,
            "new_reply": {"time": new_reply.get("time"), "message_id": new_reply.get("message_id")}
            if new_reply else None}


def cal_bookings(http, key: str, email: str) -> list[dict]:
    """Cal.com bookings with this attendee (GET /v2/bookings, Bearer key,
    cal-api-version 2024-08-13; sees the team and the personal calendars).
    Raises `cal.CalError` on a transport error or a non-2xx."""
    query = urllib.parse.urlencode({"attendeeEmail": str(email).strip().lower(), "take": 100})
    try:
        status, data = http.call("GET", f"{CAL_BOOKINGS_URL}?{query}", timeout=20,
                                 headers={"Authorization": f"Bearer {key}",
                                          "cal-api-version": cal_mod.BOOKINGS_VERSION})
    except Exception as e:
        raise cal_mod.CalError(f"bookings unreachable ({type(e).__name__})") from None
    if not 200 <= status < 300 or not isinstance(data, dict):
        raise cal_mod.CalError(f"bookings http {status}")
    rows = data.get("data")
    if isinstance(rows, dict):
        rows = rows.get("bookings") or rows.get("data") or []
    return [r for r in rows or [] if isinstance(r, dict)]


def booked(bookings: list[dict], email: str, now: datetime, *, match_attendee: bool = True) -> dict | None:
    """The accepted booking that stops the chase: their address among the
    attendees, starting in the future or in the last 30 days."""
    email = str(email or "").strip().lower()
    floor = now - timedelta(days=CAL_LOOKBACK_DAYS)
    for b in bookings or []:
        if not isinstance(b, dict) or str(b.get("status") or "accepted").lower() != "accepted":
            continue
        attendees = {str(a.get("email") or "").strip().lower() for a in b.get("attendees") or []
                     if isinstance(a, dict)}
        attendees.add(str((b.get("bookingFieldsResponses") or {}).get("email") or "").strip().lower())
        if match_attendee and (b.get("attendees") or b.get("bookingFieldsResponses")) and email not in attendees:
            continue
        start = _t(b.get("start") or b.get("startTime"))
        if start and start >= floor:
            return {"uid": b.get("uid"), "start": iso(start),
                    "event": (b.get("eventType") or {}).get("slug") if isinstance(b.get("eventType"), dict) else None}
    return None


class AwsCliStore:
    """READ-ONLY S3 through the aws CLI, for the local dry run (boto3 lives
    only in the Lambda). `put` refuses: a dry run never writes."""

    def __init__(self, bucket: str, run=None) -> None:
        self.bucket = bucket
        self.run = run or (lambda args: subprocess.run(args, capture_output=True, text=True))

    def get(self, key: str) -> dict | None:
        r = self.run(["aws", "s3", "cp", f"s3://{self.bucket}/{key}", "-"])
        if r.returncode != 0:
            err = str(r.stderr or "")
            if any(s in err for s in ("404", "NoSuchKey", "Not Found", "does not exist")):
                return None
            raise RuntimeError(f"s3 read failed for {key}")
        return json.loads(r.stdout or "null")

    def get_text(self, key: str) -> str | None:
        """The raw body as text (never `json.loads`-ed): the Outreach Copy
        YAML, and anything else that isn't JSON. None for a missing key;
        any other failure raises (RA-1, F16.17: every reply-agent store
        reads text the same way)."""
        r = self.run(["aws", "s3", "cp", f"s3://{self.bucket}/{key}", "-"])
        if r.returncode != 0:
            err = str(r.stderr or "")
            if any(s in err for s in ("404", "NoSuchKey", "Not Found", "does not exist")):
                return None
            raise RuntimeError(f"s3 read failed for {key}")
        return r.stdout or ""

    def list(self, prefix: str) -> list[str]:
        r = self.run(["aws", "s3api", "list-objects-v2", "--bucket", self.bucket, "--prefix", prefix,
                      "--query", "Contents[].Key", "--output", "json"])
        if r.returncode != 0:
            raise RuntimeError(f"s3 list failed for {prefix}")
        return sorted(json.loads(r.stdout or "null") or [])

    def put(self, key: str, value: dict) -> None:
        raise RuntimeError("read-only store: a dry run never writes")


# ──────────────────────────────────────────────────────────────── selftest

def _check(label: str, cond: bool, failures: list[str]) -> None:
    print(f"  {'PASS' if cond else 'FAIL'}  {label}")
    if not cond:
        failures.append(label)


def _pure_selftest(failures: list[str]) -> None:
    at = lambda s: datetime.fromisoformat(s.replace("Z", "+00:00"))  # noqa: E731
    greg = {"lead_email": "g@x.com", "opened_at": "2026-10-08T14:03:16.525Z",
            "last_sent_at": "2026-10-08T15:02:59.935Z", "open_drafts": [], "campaign_name": "podcast/x"}
    print("chase: the cadence math (fixed offsets from OUR ANSWER, Luka 2026-10-09)")
    answer = "2026-10-08T15:02:59.935Z"
    p = plan(greg, at("2026-10-08T16:00:00Z"))
    _check("answered Thu Oct 8: touch 1 is 2 days after our answer (Sat Oct 10), moved FORWARD to Mon Oct 12 "
           "(audit 2026-10-09: never the Friday before, Greg got it the next day); our answer kept as the anchor",
           p["status"] == CHASING and p["touch"] == 1 and p["due"] == "2026-10-12" and p["answer_at"] == answer
           and "(a weekend or US holiday: the next workday)" in p["why"]
           and due_touch(greg, at("2026-10-08T16:00:00Z")) is None
           and due_touch(greg, at("2026-10-09T13:00:00Z")) is None
           and due_touch(greg, at("2026-10-12T13:00:00Z")) == {"touch": 1, "due": "2026-10-12"}, failures)
    _check("next_workday: Sat and Sun move to the Monday after, weekdays stay; US holidays skip forward "
           "(Thanksgiving Thu Nov 26 -> Fri Nov 27, Christmas Fri Dec 25 -> Mon Dec 28, New Year Fri Jan 1 "
           "-> Mon Jan 4); Columbus Day stays a workday",
           next_workday(date(2026, 10, 10)) == date(2026, 10, 12) and next_workday(date(2026, 10, 11)) == date(2026, 10, 12)
           and next_workday(date(2026, 10, 12)) == date(2026, 10, 12)
           and next_workday(date(2026, 10, 16)) == date(2026, 10, 16)
           and next_workday(date(2026, 11, 26)) == date(2026, 11, 27)
           and next_workday(date(2026, 12, 25)) == date(2026, 12, 28)
           and next_workday(date(2027, 1, 1)) == date(2027, 1, 4)
           and next_workday(date(2027, 12, 24)) == date(2027, 12, 27), failures)
    _check("US_HOLIDAYS: 19 observed dates for 2026-2027, every one a weekday (a Saturday holiday is the Friday "
           "before, a Sunday one the Monday after)",
           len(US_HOLIDAYS) == 19 and all(d.weekday() < 5 for d in US_HOLIDAYS)
           and {d.year for d in US_HOLIDAYS} == {2026, 2027}
           and {date(2026, 7, 3), date(2027, 6, 18), date(2027, 7, 5), date(2027, 12, 31)} <= US_HOLIDAYS, failures)
    tues = {**greg, "opened_at": "2026-11-24T14:00:00Z", "last_sent_at": "2026-11-24T15:00:00Z"}
    xmas = {**greg, "opened_at": "2026-12-23T14:00:00Z", "last_sent_at": "2026-12-23T15:00:00Z"}
    _check("answered Tue Nov 24: touch 1 (Thanksgiving Thu Nov 26) is drafted Fri Nov 27; answered Wed Dec 23: "
           "touch 1 (Christmas Fri Dec 25) on Mon Dec 28",
           plan(tues, at("2026-11-24T16:00:00Z"))["due"] == "2026-11-27"
           and due_touch(tues, at("2026-11-26T13:00:00Z")) is None
           and plan(xmas, at("2026-12-23T16:00:00Z"))["due"] == "2026-12-28", failures)
    fri = {**greg, "opened_at": "2026-10-09T08:00:00Z", "last_sent_at": "2026-10-09T08:30:00Z"}
    _check("answered at 4:30am ET on a Friday: touch 1 (Sun) is never the same Friday; the Monday run drafts it",
           plan(fri, at("2026-10-09T13:00:00Z"))["due"] == "2026-10-12"
           and due_touch(fri, at("2026-10-09T13:00:00Z")) is None
           and due_touch(fri, at("2026-10-12T13:00:00Z")) == {"touch": 1, "due": "2026-10-12"}, failures)
    t1 = {**greg, "chase_touches": [{"touch": 1, "draft_id": "d1", "drafted_at": "2026-10-09T13:01:00Z",
                                     "answer_at": answer}], "open_drafts": ["d1"]}
    _check("touch 1 drafted: pending, not due again (no second draft)",
           plan(t1, at("2026-10-09T14:00:00Z"))["pending"] and due_touch(t1, at("2026-10-12T13:00:00Z")) is None,
           failures)
    t1s = {**t1, "open_drafts": [], "last_sent_at": "2026-10-09T15:00:00Z",
           "chase_touches": [{**t1["chase_touches"][0], "sent_at": "2026-10-09T15:00:00Z"}]}
    p1 = plan(t1s, at("2026-10-09T16:00:00Z"))
    _check("touch 1 sent Oct 9: touch 2 due Tue Oct 13, 5 days after OUR ANSWER (not 5 after touch 1)",
           p1["sent"] == 1 and p1["touch"] == 2 and p1["due"] == "2026-10-13" and p1["answer_at"] == answer,
           failures)
    _check("...the anchor survives without the touch record too (`chase_answer_at` on the thread)",
           plan({**t1s, "chase_touches": [{k: v for k, v in t1s["chase_touches"][0].items() if k != "answer_at"}],
                 "chase_answer_at": answer}, at("2026-10-09T16:00:00Z"))["due"] == "2026-10-13", failures)
    t3 = {**t1s, "last_sent_at": "2026-10-13T15:00:00Z",
          "chase_touches": t1s["chase_touches"] + [{"touch": 2, "draft_id": "d2", "drafted_at": "2026-10-13T13:00:00Z",
                                                     "sent_at": "2026-10-13T15:00:00Z", "answer_at": answer}]}
    t4 = {**t3, "last_sent_at": "2026-10-19T15:00:00Z",
          "chase_touches": t3["chase_touches"] + [{"touch": 3, "draft_id": "d3", "drafted_at": "2026-10-19T13:00:00Z",
                                                    "sent_at": "2026-10-19T15:00:00Z", "answer_at": answer}]}
    _check("touch 3 due 10 days after our answer (Sun Oct 18 -> Mon Oct 19); touch 4 20 days after it "
           "(Wed Oct 28): about 3 weeks after our answer",
           plan(t3, at("2026-10-14T00:00:00Z"))["due"] == "2026-10-19"
           and plan(t4, at("2026-10-20T00:00:00Z"))["due"] == "2026-10-28"
           and plan(t4, at("2026-10-20T00:00:00Z"))["touch"] == 4, failures)
    t4s = {**t4, "last_sent_at": "2026-10-28T15:00:00Z",
           "chase_touches": t4["chase_touches"] + [{"touch": 4, "draft_id": "d4", "drafted_at": "2026-10-28T13:00:00Z",
                                                     "sent_at": "2026-10-28T15:00:00Z", "answer_at": answer}]}
    p4 = plan(t4s, at("2026-12-30T00:00:00Z"))
    _check("touch 4 sent, no reply: Closed - no answer after 4, nothing more is due",
           p4["status"] == NO_ANSWER and p4["touch"] is None and due_touch(t4s, at("2026-12-30T00:00:00Z")) is None,
           failures)
    _check("a touch sent without a Send record (gone from the open drafts, a send after it) still counts",
           plan({**t1, "open_drafts": [], "last_sent_at": "2026-10-09T15:00:00Z"},
                at("2026-10-09T16:00:00Z"))["sent"] == 1, failures)

    print("chase: a reply resets it")
    reset = {**t3, "last_reply_at": "2026-10-20T10:00:00Z", "chase_answer_at": answer}
    pr = plan(reset, at("2026-10-20T11:00:00Z"))
    _check("their reply after touch 2: touch 0, nothing due until our answer goes out",
           pr["sent"] == 0 and pr["status"] == WAITING_ANSWER and pr["touch"] is None, failures)
    answered = {**reset, "last_sent_at": "2026-10-20T12:00:00Z"}
    pa = plan(answered, at("2026-10-20T13:00:00Z"))
    _check("...our answer sent Oct 20: touch 1 again, due Oct 22, counted from THIS answer (the old anchor is void)",
           pa["sent"] == 0 and pa["touch"] == 1 and pa["due"] == "2026-10-22"
           and pa["answer_at"] == "2026-10-20T12:00:00.000Z", failures)
    _check("status_after_reply: a yes / question / other resets to Chasing; objection -> said no",
           status_after_reply({"action": "posted_in_thread", "intent": "yes"}, {}, {"chase_status": NO_ANSWER}) == CHASING
           and status_after_reply({"action": "thread_opened", "intent": "question"}, {}, {}) == CHASING
           and status_after_reply({"action": "posted_in_thread", "intent": "objection"}, {}, {}) == SAID_NO,
           failures)

    print("chase: booked stops it")
    _check("a booking on the thread (the agent booked it): Booked, never due",
           plan({**greg, "bookings": [{"uid": "u"}]}, at("2026-10-12T13:00:00Z"))["status"] == BOOKED
           and due_touch({**greg, "bookings": [{"uid": "u"}]}, at("2026-10-12T13:00:00Z")) is None, failures)
    now = at("2026-10-12T13:00:00Z")
    rows = [{"status": "cancelled", "start": "2026-10-14T13:00:00Z", "attendees": [{"email": "g@x.com"}]},
            {"status": "accepted", "start": "2026-08-01T13:00:00Z", "attendees": [{"email": "g@x.com"}]},
            {"status": "accepted", "start": "2026-10-14T13:00:00Z", "attendees": [{"email": "other@x.com"}]}]
    _check("Cal.com: cancelled, older than 30 days, someone else's: not booked",
           booked(rows, "g@x.com", now) is None, failures)
    _check("Cal.com: an accepted booking with their address (upcoming, or within 30 days): booked",
           booked(rows + [{"status": "accepted", "uid": "u1", "start": "2026-10-02T13:00:00Z",
                           "attendees": [{"email": "G@X.com"}]}], "g@x.com", now)["uid"] == "u1", failures)
    _check("a stored Booked stays through a later reply",
           status_after_reply({"action": "posted_in_thread", "intent": "yes"}, {}, {"chase_status": BOOKED}) == BOOKED,
           failures)

    print("chase: a later date")
    clint = {"lead_email": "c@x.com", "kind": "followup", "thread_ts": None, "opened_at": "2026-10-08T15:47:16.955Z",
             "follow_up": {"date": "2026-10-13", "promised_at": "2026-10-08T15:47:16.955Z"}}
    pc = plan(clint, at("2026-10-09T13:00:00Z"))
    _check("contact me later (Oct 13): Waiting for their date, touch 1 due on it, not before",
           pc["status"] == WAITING_DATE and pc["touch"] == 1 and pc["due"] == "2026-10-13"
           and due_touch(clint, at("2026-10-12T13:00:00Z")) is None
           and due_touch(clint, at("2026-10-13T13:00:00Z")) == {"touch": 1, "due": "2026-10-13"}, failures)
    bill = {"lead_email": "b@x.com", "opened_at": "2026-10-09T13:52:01Z", "last_reply_at": "2026-10-09T13:52:01Z",
            "last_sent_at": "2026-10-09T14:29:42Z",
            "follow_up": {"date": "2026-11-02", "promised_at": "2026-10-09T14:29:42Z"}}
    _check("a date in the answer we sent: touch 1 on that date (not 2 days after our answer)",
           plan(bill, at("2026-10-09T15:00:00Z"))["due"] == "2026-11-02", failures)
    follow_sent = {**bill, "last_sent_at": "2026-11-02T15:00:00Z", "open_drafts": [],
                   "follow_up": {**bill["follow_up"], "drafted_at": "2026-11-02T13:00:00Z", "draft_id": "f1",
                                 "sent_at": "2026-11-02T15:00:00Z"}}
    pf = plan(follow_sent, at("2026-11-02T16:00:00Z"))
    _check("the follow-up draft IS touch 1: once sent, touch 2 is due 5 days after THEIR DATE (Sat Nov 7 -> "
           "Mon Nov 9), touch 3 10 days after it",
           pf["sent"] == 1 and pf["touch"] == 2 and pf["due"] == "2026-11-09"
           and plan({**follow_sent, "last_sent_at": "2026-11-09T15:00:00Z",
                     "chase_touches": [{"touch": 2, "draft_id": "f2", "drafted_at": "2026-11-09T13:00:00Z",
                                        "sent_at": "2026-11-09T15:00:00Z"}]},
                    at("2026-11-09T16:00:00Z"))["due"] == "2026-11-12", failures)
    sat = {**clint, "follow_up": {"date": "2026-10-17", "promised_at": "2026-10-08T15:47:16.955Z"}}
    thanks = {**clint, "follow_up": {"date": "2026-11-26", "promised_at": "2026-10-08T15:47:16.955Z"}}
    _check("their date on a Saturday (Oct 17): touch 1 drafted Monday Oct 19, not before; on Thanksgiving: "
           "Fri Nov 27",
           plan(sat, at("2026-10-09T13:00:00Z"))["due"] == "2026-10-19"
           and "(drafted 2026-10-19, the next workday)" in plan(sat, at("2026-10-09T13:00:00Z"))["why"]
           and due_touch(sat, at("2026-10-16T13:00:00Z")) is None
           and due_touch(sat, at("2026-10-19T13:00:00Z")) == {"touch": 1, "due": "2026-10-19"}
           and plan(thanks, at("2026-10-09T13:00:00Z"))["due"] == "2026-11-27", failures)
    _check("they wrote after the promise: the date is void, the reply turn owns it",
           plan({**clint, "last_reply_at": "2026-10-10T10:00:00Z"}, at("2026-10-13T13:00:00Z"))["status"]
           == WAITING_ANSWER, failures)

    print("chase: soft and hard no are never chased")
    john = {"lead_email": "j@x.com", "kind": "objection", "last_sent_at": "2026-10-09T09:52:43Z",
            "objection": {"type": "soft_no", "sent_at": "2026-10-09T09:52:43Z"}}
    _check("a soft no thread: Closed - said no, never due",
           plan(john, at("2026-10-20T13:00:00Z"))["status"] == SAID_NO
           and due_touch(john, at("2026-10-20T13:00:00Z")) is None, failures)
    _check("...re-engaged with a positive reply: chased again",
           status_after_reply({"action": "posted_in_thread", "intent": "yes"}, {}, john) == CHASING, failures)
    _check("a second no, an opt-out field, a stored Stopped: Stopped",
           plan({**john, "objection": {"closed_at": "x"}}, at("2026-10-20T13:00:00Z"))["status"] == STOPPED
           and plan({**greg, "unsubscribed": True}, at("2026-10-20T13:00:00Z"))["status"] == STOPPED
           and plan({**greg, "chase_status": STOPPED}, at("2026-10-20T13:00:00Z"))["status"] == STOPPED, failures)
    _check("opted out (the unsubscribe package), its reply actions, a second no: Stopped; it never comes back "
           "on a later yes",
           status_after_reply({"action": "unsubscribed"}, {}, {}) == STOPPED
           and status_after_reply({"action": "posted_in_thread", "intent": "yes"}, {},
                                  {"opted_out": {"at": "x"}}) == STOPPED
           and status_after_reply({"action": "after_opt_out"}, {}, {}) == STOPPED
           and status_after_reply({"action": "objection_closed"}, {}, {}) == STOPPED
           and status_after_reply({"action": "posted_in_thread", "intent": "yes"}, {},
                                  {"chase_status": STOPPED}) == STOPPED
           and plan({**greg, "opted_out": {"at": "x"}}, at("2026-10-20T13:00:00Z"))["status"] == STOPPED, failures)
    _check("no stop words of its own: 'Stop' that Luka marked Not an opt-out chases again; Jev's 'unsubscribe' "
           "alone is a no (Closed - said no), never Stopped",
           status_after_reply({"action": "posted_in_thread", "intent": "other"}, {"opt_out_cleared": True},
                              {"chase_status": CHASING}) == CHASING
           and status_after_reply({"action": "posted_in_thread", "intent": "other"},
                                  {"reply_class": {"type": "unsubscribe", "confidence": 0.9}}, {}) == SAID_NO,
           failures)
    jen_ev = {"reply_text": "I do not oversee those communities...",
              "reply_class": {"type": "not_interested", "confidence": 0.9}}
    _check("a wrong-person reply the turn routed as one (Jennifer Millican, 2026-10-12: 'I do not oversee those "
           "communities...', Jev not_interested, intent other, a 'who handles leasing?' draft): Chasing, never "
           "Closed - said no; the same Jev reading without the wrong-person route is still a no",
           status_after_reply({"action": "thread_opened", "intent": "other", "wrong_person": True}, jen_ev,
                              {}) == CHASING
           and status_after_reply({"action": "thread_opened", "intent": "other"}, jen_ev, {}) == SAID_NO
           and status_after_reply({"action": "thread_opened", "intent": "other", "wrong_person": True}, jen_ev,
                                  {"chase_status": STOPPED}) == STOPPED, failures)
    pending_card = {**greg, "unsub_confirm": {"kind": "unsub_confirm", "status": "pending"}}
    _check("an Unsubscribe? card waiting on Luka: Waiting on our answer, nothing due",
           plan(pending_card, at("2026-10-12T13:00:00Z"))["status"] == WAITING_ANSWER
           and due_touch(pending_card, at("2026-10-12T13:00:00Z")) is None
           and plan({**greg, "unsub_confirm": {"status": "not_opt_out"}}, at("2026-10-12T13:00:00Z"))["status"]
           == CHASING, failures)
    _check("stop_kind: opted out / unsubscribed in Smartlead -> unsubscribed; a second no -> said no",
           stop_kind({"opted_out": {"at": "x"}}) == "unsubscribed"
           and stop_kind({"chase_status": STOPPED, "chase_reason": "unsubscribed in Smartlead"}) == "unsubscribed"
           and stop_kind({"chase_status": STOPPED, "objection": {"closed_at": "x"}}) == "said no", failures)

    print("chase: what each touch brings")
    assets = {"podcast_info_url": "https://naironai.com/podcast/guest", "faq_url": "https://naironai.com/faq",
              "tour_video_url": "https://naironai.com/tour", "academy_url": "",
              "calendars": {"mentorship": {"user": "u", "event": "e", "link": "https://cal.com/u/mentor-call"}}}
    _check("touch 1: podcast guest page; mentorship with no academy_url: no link (never its booking page); "
           "touch 2 only what the lane may link, skipping what was used and empty assets; tour video only for "
           "sales; touches 3-4 no link",
           touch_asset(1, "podcast", assets) == ("podcast_info_url", "https://naironai.com/podcast/guest")
           and touch_asset(1, "mentorship", assets) == (None, "")
           and touch_asset(2, "sales", assets) == ("tour_video_url", "https://naironai.com/tour")
           and touch_asset(2, "sales", assets, used=["https://naironai.com/tour"]) == ("faq_url", "https://naironai.com/faq")
           and touch_asset(2, "podcast", assets) == (None, "")
           and touch_asset(3, "sales", assets) == (None, "") and touch_asset(4, "sales", assets) == (None, ""),
           failures)
    from .reply_agent import context_dir, load_assets
    repo = load_assets(context_dir())
    want = {"sales": ("demo_url", "https://naironai.com/demo"),
            "podcast": ("podcast_info_url", "https://naironai.com/podcast/guest"),
            "content": ("academy_url", "https://naironai.com/academy"),
            "mentorship": ("academy_url", "https://naironai.com/academy")}
    every = [touch_asset(t, lane, repo, used) for lane in want for t in (1, 2, 3, 4)
             for used in ((), [want[lane][1]])]
    video = "https://naironai.com/voice-agent#video"
    _check("the repo assets.json (assets package): touch 1 = demo (sales), podcast guest page, academy (content, "
           "mentorship); touch 2 sales = the tour video (set 2026-10-09), the FAQ once the video was used; "
           "podcast = the academy; no touch ever links a booking page",
           all(touch_asset(1, lane, repo) == want[lane] for lane in want)
           and touch_asset(2, "sales", repo, [want["sales"][1]]) == ("tour_video_url", video)
           and touch_asset(2, "sales", repo, [want["sales"][1], video]) == ("faq_url", "https://naironai.com/voice-agent#faq")
           and touch_asset(2, "podcast", repo, [want["podcast"][1]]) == ("academy_url", "https://naironai.com/academy")
           and touch_asset(2, "mentorship", repo, [want["mentorship"][1]]) == (None, "")
           and not any("cal.com" in url for _, url in every), failures)
    guest = want["podcast"][1]
    _check("touch 1 when an email of ours already carried the lane's link (Bill Sisson, 2026-10-09): the next "
           "unused lane asset (podcast -> the academy, sales -> the tour video), else no link (mentorship); "
           "a trailing slash, a ?query or other case still counts as sent",
           touch_asset(1, "podcast", repo, [guest]) == ("academy_url", "https://naironai.com/academy")
           and touch_asset(1, "podcast", repo, ["HTTPS://naironai.com/podcast/guest/"])[0] == "academy_url"
           and touch_asset(1, "podcast", repo, [f"{guest}?utm_source=x"])[0] == "academy_url"
           and touch_asset(2, "sales", repo, [want["sales"][1], "https://naironai.com/voice-agent#faq"]) \
           == ("tour_video_url", video)
           and touch_asset(1, "podcast", repo, [guest, "https://naironai.com/academy"]) == (None, "")
           and touch_asset(1, "podcast", assets, [guest]) == (None, "")
           and touch_asset(1, "sales", repo, [want["sales"][1]]) == ("tour_video_url", video)
           and touch_asset(1, "mentorship", repo, ["https://naironai.com/academy"]) == (None, "")
           and touch_asset(1, "podcast", repo, ["https://naironai.com/podcast"]) == ("podcast_info_url", guest),
           failures)
    bill_hist = [{"type": "SENT", "email_body": "<p>Hi Bill, it's a new show</p>"},
                 {"type": "REPLY", "email_body": "<p>See https://wls-inc.com/about</p>"},
                 {"type": "SENT", "email_body": f'<p>Here is the page: <a href="{guest}?a=1&amp;b=2">{guest}</a>. '
                                                f'And {guest}.</p>'},
                 {"type": "SENT", "time": None, "email_body": "<p>Tour: https://naironai.com/voice-agent#video)</p>"}]
    _check("sent_urls: every link in OUR SENT bodies (href and text, entities read, trailing punctuation cut, no "
           "repeats), never one from their REPLY; used_links = this chase's touch assets + those",
           sent_urls(bill_hist) == [f"{guest}?a=1&b=2", guest, video]
           and used_links({"chase_touches": [{"touch": 1, "drafted_at": "2026-10-09T13:00:00Z",
                                              "asset": "https://x.com/a"}]}, sent_urls(bill_hist))
           == ["https://x.com/a", f"{guest}?a=1&b=2", guest, video]
           and used_links({"sent_urls": [guest]}) == [guest] and used_links({"sent_urls": [guest]}, []) == [],
           failures)
    _check("touch 4 always ends with the stop line (added when the model left it out); touch 1 carries its link",
           finish_text("Hi Greg, last note from me.\n\nBest,\nLuka", 4, "").endswith("\n" + STOP_LINE)
           and finish_text("Last note.\nEither way, I'll stop emailing", 4, "").count("stop emailing") == 1
           and finish_text("Quick bump.", 1, "https://naironai.com/podcast/guest").endswith(
               "\nhttps://naironai.com/podcast/guest"), failures)
    _check("touch problems: a link in touch 3/4, two questions in touch 3",
           touch_problems("What do you think? And when? https://x.com", 3)
           == ["touch 3 carries a link", "touch 3 asks more than one question"], failures)

    print("chase: Smartlead history before a draft")
    hist = [{"type": "SENT", "time": "2026-10-08T15:18:51.497+00:00"},
            {"type": "REPLY", "time": "2026-10-07T21:58:34.000Z", "message_id": "<a@x>"}]
    f = history_facts(hist, ["mid:a@x"], known_sent=_t("2026-10-08T15:02:59Z"))
    _check("our last SENT read from Smartlead; an older reply is not new",
           f["last_sent"] == _t("2026-10-08T15:18:51.497+00:00") and f["new_reply"] is None and not f["queued"],
           failures)
    f2 = history_facts(hist + [{"type": "REPLY", "time": "2026-10-10T09:00:00Z", "message_id": "<b@x>"},
                               {"type": "SENT", "time": None}], ["mid:a@x"])
    _check("a newer REPLY the agent never handled is caught; a queued SENT is seen",
           f2["new_reply"] and f2["new_reply"]["message_id"] == "<b@x>" and f2["queued"], failures)
    _check("a newer REPLY the agent already handled (an out-of-office) is not 'new'",
           history_facts(hist + [{"type": "REPLY", "time": "2026-10-10T09:00:00Z", "message_id": "<b@x>"}],
                         ["mid:a@x", "mid:b@x"])["new_reply"] is None, failures)

    ign = {"lead_email": "d@x.com", "last_reply_at": "2026-10-09T19:12:29Z", "open_drafts": [],
           "ignored": {"at": "2026-10-09T19:12:29Z", "reason": "generic inbox referral"},
           "chase_status": WAITING_ANSWER}
    _check("an ignored generic-inbox referral is Stopped, not 'Luka: answer their reply' (Daisey 2026-10-12)",
           plan(ign, _t("2026-10-12T13:00:00Z"))["status"] == STOPPED and is_ignored(ign), failures)
    _check("they write again after the ignore: the thread is live again",
           not is_ignored({**ign, "last_reply_at": "2026-10-13T09:00:00Z"}), failures)

    print("chase: a lead magnet pauses nudges (Luka, 2026-10-25)")
    _check("prev_workday: Sat/Sun move BACK to the Friday before; Thanksgiving (Thu Nov 26) moves back to Wed "
           "Nov 25; a weekday stays",
           prev_workday(date(2026, 10, 10)) == date(2026, 10, 9) and prev_workday(date(2026, 10, 11)) == date(2026, 10, 9)
           and prev_workday(date(2026, 11, 26)) == date(2026, 11, 25)
           and prev_workday(date(2026, 10, 14)) == date(2026, 10, 14), failures)
    _check("magnet_dates: draft_due is the last workday on or before yes+3, never before next_workday(yes); "
           "deliver_by is yes+5 calendar days, not workday-shifted. The full Mon-Fri-plus-Thanksgiving table "
           "(RA-4a): Tue/Wed/Thu were hand-checked 2026-10-27, now pinned here",
           magnet_dates(date(2026, 10, 26)) == {"draft_due": "2026-10-29", "deliver_by": "2026-10-31"}  # Mon
           # Tue: yes+3 is Fri (already a workday)
           and magnet_dates(date(2026, 10, 27)) == {"draft_due": "2026-10-30", "deliver_by": "2026-11-01"}
           # Wed: yes+3 is Sat -> back to Fri
           and magnet_dates(date(2026, 10, 28)) == {"draft_due": "2026-10-30", "deliver_by": "2026-11-02"}
           # Thu: yes+3 is Sun -> back to Fri
           and magnet_dates(date(2026, 10, 29)) == {"draft_due": "2026-10-30", "deliver_by": "2026-11-03"}
           # a Friday yes: yes+3 is Monday (already a workday), still never before next_workday(Fri)=Mon
           and magnet_dates(date(2026, 10, 30)) == {"draft_due": "2026-11-02", "deliver_by": "2026-11-04"}
           # yes on Thanksgiving Thursday: yes+3 is Sunday -> back to Friday Nov 27, still after next_workday(Thu)=Fri
           and magnet_dates(date(2026, 11, 26)) == {"draft_due": "2026-11-27", "deliver_by": "2026-12-01"},
           failures)
    needed = {"lead_email": "m@x.com", "last_reply_at": "2026-10-26T15:00:00Z",
              "last_sent_at": "2026-10-26T15:03:00Z", "open_drafts": [],
              "magnet": {"id": "91", "status": "needed", "draft_due": "2026-10-29", "deliver_by": "2026-10-31"}}
    p = plan(needed, at("2026-10-26T16:00:00Z"))
    _check("an open magnet (needed): status 'Waiting on the magnet', no touch due, even past NO_ANSWER's own "
           "touch count",
           p["status"] == MAGNET and p["touch"] is None and due_touch(needed, at("2026-11-20T00:00:00Z")) is None
           and magnet_open(needed) and magnet_stage(needed) == "needed" and magnet_due(needed) == "2026-10-29",
           failures)
    drafted = {**needed, "magnet": {**needed["magnet"], "status": "drafted"}}
    _check("drafted (the delivery draft is out, not yet sent): still open, still paused; magnet_due is None "
           "once it's past 'needed'",
           plan(drafted, at("2026-10-29T16:00:00Z"))["status"] == MAGNET and magnet_open(drafted)
           and magnet_due(drafted) is None, failures)
    delivered = {**needed, "magnet": {**needed["magnet"], "status": "delivered", "delivered_at":
                "2026-10-28T12:00:00Z"}}
    pd = plan(delivered, at("2026-10-28T13:00:00Z"))
    _check("delivered: the magnet no longer pauses the chase; normal touches resume",
           pd["status"] != MAGNET and not magnet_open(delivered), failures)
    _check("a stored Booked or Closed keeps precedence over an open magnet",
           plan({**needed, "chase_status": BOOKED, "bookings": [{"uid": "u"}]},
               at("2026-10-26T16:00:00Z"))["status"] == BOOKED
           and plan({**needed, "chase_status": SAID_NO}, at("2026-10-26T16:00:00Z"))["status"] == SAID_NO, failures)
    _check("a booking does NOT cancel an open magnet: magnet_cancel_reason stays None",
           magnet_cancel_reason({**needed, "bookings": [{"uid": "u"}]}) is None, failures)
    opted = {**needed, "unsubscribed": True}
    _check("an opt-out cancels the magnet: magnet_cancel_reason fires, and plan() itself reads Stopped",
           magnet_cancel_reason(opted) == "opted out" and plan(opted, at("2026-10-26T16:00:00Z"))["status"] == STOPPED,
           failures)
    _check("no magnet at all, or already cancelled: magnet_open is False, magnet_cancel_reason is None",
           not magnet_open({}) and not magnet_open({"magnet": {"status": "cancelled"}})
           and magnet_cancel_reason({}) is None, failures)
    delivered_state = dict(needed)
    hit = mark_magnet_delivered(delivered_state, "2026-10-28T12:00:00.000Z", via="send", by="luka")
    _check("mark_magnet_delivered: status -> delivered, delivered_via/by set, chase_answer_at re-anchored so "
           "nudges count from delivery (touch 1 due 2 days after 2026-10-28, not the Oct 26 yes)",
           hit and delivered_state["magnet"]["status"] == "delivered"
           and delivered_state["magnet"]["delivered_via"] == "send"
           and delivered_state["magnet"]["delivered_by"] == "luka"
           and delivered_state["chase_answer_at"] == "2026-10-28T12:00:00.000Z"
           and plan(delivered_state, at("2026-10-30T13:00:00Z"))["due"] == "2026-10-30", failures)
    _check("delivering an already-delivered or cancelled magnet is a no-op (False)",
           not mark_magnet_delivered(dict(delivered), "2026-11-01T00:00:00Z", via="manual")
           and not mark_magnet_delivered({}, "2026-11-01T00:00:00Z", via="manual"), failures)
    _check("finish_delivery: exactly one MAGNET_SLOT line, even when the model wrote its own, or none at all",
           finish_delivery("Here you go,\n" + MAGNET_SLOT + "\nLet me know!").count(MAGNET_SLOT) == 1
           and finish_delivery("It's ready for you.").count(MAGNET_SLOT) == 1
           and finish_delivery("") == "", failures)
    ds6 = ("Riley, your after-hours check is ready. Here's what a renter hears when they call "
           "your leasing line in the evening.\nGlad you're up for a short call to go through it "
           "together. Which of these times works best for you?")
    ds6_fixed = finish_delivery(ds6)
    _check("finish_delivery (DS6, 2026-10-28: the slot landed after the call ask, and a second "
           "times question preceded the appended ASK_LINE block): the slot now lands right after "
           "the line that says what it is, and the model's own times question is stripped",
           ds6_fixed.splitlines() == [
               "Riley, your after-hours check is ready. Here's what a renter hears when they call "
               "your leasing line in the evening.",
               MAGNET_SLOT,
               "Glad you're up for a short call to go through it together.",
           ]
           and ds6_fixed.count(MAGNET_SLOT) == 1 and "?" not in ds6_fixed, failures)
    clean = "Here's what a renter hears after hours.\nGlad to walk through it on a quick call."
    _check("finish_delivery: a well-formed draft (no times question, no self-written slot) keeps "
           "its lines, with only the slot inserted after the first",
           finish_delivery(clean).splitlines() == [
               "Here's what a renter hears after hours.", MAGNET_SLOT,
               "Glad to walk through it on a quick call.",
           ], failures)
    _check("finish_delivery: a 'here are a few times' lead-in (no '?') is also stripped, even when "
           "it is the whole line",
           finish_delivery("It's ready.\nHere are a few times that work:\nTalk soon!").splitlines()
           == ["It's ready.", MAGNET_SLOT, "Talk soon!"], failures)
    freq = finish_delivery("Here's what a renter hears every time they call after 6pm.\n"
                            "Glad to walk through it on a quick call.")
    _check("finish_delivery: a lead-in word on an ordinary statement that only mentions time "
           "frequency, with no '?' or ':', is kept whole, not mistaken for a times question",
           freq.splitlines() == [
               "Here's what a renter hears every time they call after 6pm.", MAGNET_SLOT,
               "Glad to walk through it on a quick call.",
           ], failures)
    hour = finish_delivery("It's ready for you.\nWhat it takes from you is about an hour of your "
                            "time, if you want to see it live.\nGlad to walk through it.")
    _check("finish_delivery: a lead-in word on an open-question answer ('an hour of your time'), "
           "with no '?' or ':', is kept whole",
           "What it takes from you is about an hour of your time, if you want to see it live."
           in hour.splitlines(), failures)
    greet = finish_delivery("Riley,\nYour after-hours check is ready. Here's what a renter hears "
                             "when they call your leasing line in the evening.\nGlad to hop on a "
                             "call to go through it.")
    _check("finish_delivery: a name-only greeting line ('Riley,') is skipped, so the slot still "
           "lands after the line that says what it is, not right after the name",
           greet.splitlines() == [
               "Riley,",
               "Your after-hours check is ready. Here's what a renter hears when they call your "
               "leasing line in the evening.",
               MAGNET_SLOT,
               "Glad to hop on a call to go through it.",
           ], failures)
    intro = ("Riley, your after-hours check is ready. Here's what a renter hears when they call "
             "your leasing line in the evening.")
    offers = ("Do you have time for a quick call to go through it together?",
              "Want to find a time to walk through it together?")
    _check("finish_delivery (W7h verifier, 2026-10-28): the call-offer sentence the delivery "
           "instructions ask for survives, even though it mentions 'time' and ends in '?'",
           all(finish_delivery(intro + "\n" + o).splitlines() == [intro, MAGNET_SLOT, o]
               for o in offers), failures)
    _check("finish_delivery: a times lead-in with a curly apostrophe ('Here’s a few times "
           "that work:') is stripped, on its own line or after a sentence on the same line",
           finish_delivery("It's ready.\nHere’s a few times that work:\nTalk soon!").splitlines()
           == ["It's ready.", MAGNET_SLOT, "Talk soon!"]
           and finish_delivery("It's ready. Here’s a few times that work:") ==
           "It's ready.\n" + MAGNET_SLOT, failures)
    _check("finish_delivery: every times-choice question shape is stripped (incl. cal.ASK_LINE "
           "itself), and a frequency statement opening 'Here are a few times' is kept",
           all(finish_delivery("It's ready.\nTalk soon. " + q).splitlines()
               == ["It's ready.", MAGNET_SLOT, "Talk soon."]
               for q in ("Which of these times works best for you?", "Which time works for you?",
                         "What time works for you?", cal_mod.ASK_LINE,
                         "When is a good time for you?"))
           and "Here are a few times renters reached voicemail." in finish_delivery(
               "It's ready.\nHere are a few times renters reached voicemail.").splitlines(),
           failures)
    call_asks = ("Would any of these times work for a quick call to go through it?",
                 "Which of these times works for a quick chat?",
                 "What time works for a call to walk through it together?",
                 "Here are a few times for a call this week:")
    _check("finish_delivery (W7i verifier, 2026-10-28): a times question that also names the call "
           "is still a second times question above the appended ASK_LINE (DS6 again), so it is "
           "stripped, on its own line or after the call sentence; when it was the only call "
           "mention, code writes no replacement call sentence",
           all(finish_delivery(intro + "\n" + q).splitlines() == [intro, MAGNET_SLOT]
               and finish_delivery(intro + "\nGlad to walk through it on a quick call. " + q
                                   ).splitlines()
               == [intro, MAGNET_SLOT, "Glad to walk through it on a quick call."]
               for q in call_asks), failures)
    _check("finish_delivery: a pick from the listed times, '?' or not, is stripped ('Any of these "
           "times work for you?', 'Let me know which of these times works.', 'Pick whichever of "
           "these times suits you.')",
           all(finish_delivery("It's ready.\nTalk soon. " + q).splitlines()
               == ["It's ready.", MAGNET_SLOT, "Talk soon."]
               for q in ("Any of these times work for you?",
                         "Let me know which of these times works.",
                         "Pick whichever of these times suits you.")), failures)
    _check("finish_delivery: a name-only greeting with a curly apostrophe or an accented first "
           "letter ('O’Brien,', 'Élodie,') is skipped too",
           all(finish_delivery(g + "\n" + intro + "\nGlad to hop on a call to go through it."
                               ).splitlines()
               == [g, intro, MAGNET_SLOT, "Glad to hop on a call to go through it."]
               for g in ("O’Brien,", "Élodie,", "Mary-Jo,")), failures)
    import random
    rng = random.Random(20261028)
    pool = ["Riley,", intro, offers[0], offers[1], "Here’s a few times that work:",
            "Which of these times works best for you?", cal_mod.ASK_LINE, MAGNET_SLOT,
            "Glad you're up for a short call to go through it together.", "", "  ",
            "Best,\nLuka", "Talk soon!", "x " + MAGNET_SLOT + " y", "What time works?",
            call_asks[0], "O’Brien,"]
    fuzz_bad = 0
    for _ in range(20000):
        sep = rng.choice(("\n", " ", "\n\n"))
        out = finish_delivery(sep.join(rng.choice(pool) for _ in range(rng.randint(0, 6))))
        if out and out.splitlines().count(MAGNET_SLOT) != 1 or out.count(MAGNET_SLOT) > 1:
            fuzz_bad += 1
    _check("finish_delivery: 20k seeded fuzz drafts each come back empty or with exactly one "
           "slot line (never zero, never two)", fuzz_bad == 0, failures)
    _check("MAGNET_DELIVERY_SCHEMA names exactly reply_text, offer_times, why",
           set(MAGNET_DELIVERY_SCHEMA["required"]) == {"reply_text", "offer_times", "why"}, failures)

    print("chase: AwsCliStore.get_text (RA-1: every reply-agent store reads text the same way)")

    class _FakeProc:
        def __init__(self, returncode: int, stdout: str = "", stderr: str = "") -> None:
            self.returncode, self.stdout, self.stderr = returncode, stdout, stderr

    missing = AwsCliStore("b", run=lambda args: _FakeProc(
        1, stderr="An error occurred (404) when calling the GetObject operation: Not Found"))
    denied = AwsCliStore("b", run=lambda args: _FakeProc(
        1, stderr="An error occurred (AccessDenied) when calling the GetObject operation: Access Denied"))
    ok = AwsCliStore("b", run=lambda args: _FakeProc(0, stdout="outreach-copy: yaml body"))
    denied_raised = False
    try:
        denied.get_text("k")
    except RuntimeError:
        denied_raised = True
    _check("a missing key (404) returns None; AccessDenied raises (never confused with 'missing'); "
           "a real body comes back as-is, never json.loads-ed",
           missing.get_text("k") is None and denied_raised and ok.get_text("k") == "outreach-copy: yaml body",
           failures)


def selftest() -> list[str]:
    failures: list[str] = []
    _pure_selftest(failures)
    # The Agent side (drafts only, the checks before a draft, the hooks)
    # lives with the agent's fakes.
    from . import reply_agent
    failures += reply_agent.chase_selftest()
    print(f"\n{len(failures)} failing check(s)" if failures else "\nall chase checks passed")
    return failures


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--selftest", action="store_true", help="fakes only, no network")
    args = parser.parse_args(argv)
    if args.selftest:
        return 0 if not selftest() else 1
    parser.print_help()
    print("\nRun the chase with: python3 -m tools.ingest.reply_agent chase --env prod|dev [--apply]")
    return 1


if __name__ == "__main__":
    from tools import observe  # code failures -> Better Stack (2026-10-19)
    sys.exit(observe.run(main, tool='ingest.chase'))
