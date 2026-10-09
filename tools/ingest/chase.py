"""
The chase (Luka, 2026-10-09): a replied lead who goes quiet gets up to 4
drafted follow-ups. Decision: `context/process/decisions.md` 2026-10-09
"Chase system"; design: `context/flowcharts.html` tab 13.

Code decides WHETHER and WHICH touch; the model only writes the words.

- We answer their reply (fast reply, tab 11), then up to 4 unanswered
  follow-ups, 2 / 5 / 10 / 20 days after OUR LAST email. Each gap counts
  from the latest email we sent (touch 2 waits 5 days after touch 1 went
  out), in US Eastern calendar days.
- Any human reply from them resets the chase to touch 0 (the normal reply
  turn answers it); the cadence restarts once our answer is sent.
- "Contact me later" with a date (the thread's `follow_up`: an auto-sent
  `later`, a sent draft with a follow-up date, or `add-followup`): nothing
  until that date, then touch 1, then the cadence. The old follow-up run IS
  touch 1 now (`Agent.followups` runs the chase).
- Booked on Cal.com (a booking on the thread, or an accepted Cal.com booking
  for their address, upcoming or in the last 30 days): Booked, it stops.
- Soft no / objection: Closed - said no (our one reply already ends
  "Either way, I'll stop emailing."). Hard no, a second no, an opt-out, or
  unsubscribed in Smartlead: Stopped, never chased.
- Touch 4 sent with no reply: Closed - no answer after 4.
- Every touch is a DRAFT for Luka's Send in the lead's existing Slack thread.
  Each touch brings something new: 1 a short bump + the lane's link
  (`demo_url` sales, `podcast_info_url` podcast, `academy_url` content and
  mentorship; the lane's booking page while that is empty), 2 a different
  asset (`tour_video_url` for sales, `faq_url`, `academy_url`, `about_url`:
  the first one set and not used yet), 3 one question, 4 ends exactly
  "Either way, I'll stop emailing." Assets are read with .get; empty ones
  are skipped.

State lives on the S3 thread record (the engine; Attio only mirrors it):
`touch` (touches SENT since their last reply), `chase_status`,
`chase_next_due`, `chase_next_step`, `last_touch_at`, `chase_touches`
[{touch, draft_id, drafted_at, sent_at, asset, asset_key, from_date}].
Sticky statuses (Booked, Closed - said no, Stopped) are only changed by a
new reply; the rest is recomputed from the record every time (`plan`).

This module is pure scheduling + the touch prompt (stdlib only);
`reply_agent.Agent` runs it (`chase`, `_chase_turn`, `_chase_refresh`).

    python3 -m tools.ingest.chase --selftest
"""
from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
import urllib.parse
from datetime import date, datetime, timedelta, timezone

from . import cal as cal_mod

GAPS = (2, 5, 10, 20)            # days after OUR LAST email, touches 1..4
MAX_TOUCHES = len(GAPS)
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
STICKY = frozenset({BOOKED, SAID_NO, STOPPED})
TERMINAL = frozenset({BOOKED, SAID_NO, NO_ANSWER, STOPPED})
# Fields another path may set on a thread when the lead opted out.
OPT_OUT_KEYS = ("unsubscribed", "unsubscribed_at", "opt_out", "opted_out", "do_not_contact")
# Reply results that are not a human reply to reset the chase on.
QUIET_ACTIONS = frozenset({"duplicate", "no_email", "state_unreadable", "empty_reply", "quiet",
                           "posted_auto_reply", "hard_no", "crashed"})
# Only ever used to STOP a chase, never to unsubscribe anyone.
OPT_OUT = re.compile(r"(?i)^\W*stop\W*$|\bunsubscribe\b|\bremove me\b|\btake me off\b"
                     r"|\b(do not|don'?t|never) (email|contact|reach out|message)"
                     r"|\bstop (emailing|contacting|sending|reaching)")

TOUCH_1_ASSET = {"sales": "demo_url", "podcast": "podcast_info_url",
                 "content": "academy_url", "mentorship": "academy_url"}
TOUCH_2_ASSETS = ("tour_video_url", "faq_url", "academy_url", "about_url")
ASSET_LABELS = {"demo_url": "the demo", "podcast_info_url": "the podcast guest page",
                "academy_url": "the academy", "faq_url": "the FAQ", "tour_video_url": "the tour video",
                "about_url": "the about page", "voice_agent_url": "the voice agent page",
                "security_url": "the security page", "calendar": "the booking page"}

TOUCH_SCHEMA = {
    "type": "object", "additionalProperties": False,
    "properties": {"reply_text": {"type": "string"}, "why": {"type": "string"}},
    "required": ["reply_text", "why"],
}
TOUCH_INSTRUCTIONS = """You write one follow-up email as Luka, in an email thread where the lead has gone quiet after our last email. It is a draft: Luka reads it and sends it himself.

Rules
- 1 to 3 short lines in Luka's voice (voice.md). Never an em dash. No sign-off: code adds "Best,\\nLuka".
- Read the whole thread and pick up where it stopped, in their own terms. Never repeat an earlier email of ours, never re-pitch, never guilt them for not answering.
- Do what the CHASE TOUCH section of the user message says this touch brings, exactly; code chose it.
- The only link you may write is the one the CHASE TOUCH section gives, exactly as given. No link when it gives none. Never a clock time, a date range or a calendar link of your own.
- Only promise what this context pack says. Never invent a time, date, price, number, integration, feature, result, person or link.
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

def stop_reason(state: dict) -> str:
    """Why this thread is never chased, or "" (opt-out, a second no, a
    stored Stopped)."""
    for key in OPT_OUT_KEYS:
        if state.get(key):
            return "opted out"
    if state.get("chase_status") == STOPPED:
        return state.get("chase_reason") or "stopped"
    if (state.get("objection") or {}).get("closed_at"):
        return "they said no twice"
    return ""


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


def plan(state: dict, now: datetime) -> dict:
    """The chase for one thread record: `status`, `sent` (touches sent since
    their last reply), the next `touch` and its `due` date (YYYY-MM-DD, ET),
    the `pending` touch draft, `from_date` when touch 1 waits for their date,
    and `why`. Pure: reads the record only."""
    state = state or {}
    out = {"status": CHASING, "sent": 0, "touch": None, "due": None, "pending": None,
           "from_date": None, "why": "", "last_touch_at": state.get("last_touch_at")}
    reason = stop_reason(state)
    if reason:
        return {**out, "status": STOPPED, "why": reason}
    stored = state.get("chase_status")
    if stored == BOOKED or state.get("bookings"):
        return {**out, "status": BOOKED, "why": "booked on Cal.com"}
    if stored == SAID_NO or (stored is None and state.get("kind") == "objection"
                             and not (state.get("objection") or {}).get("re_engaged_at")):
        return {**out, "status": SAID_NO, "why": "a soft no or an objection: our one reply was the last email"}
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
        due = str(follow["date"])
        return {**out, "status": WAITING_DATE if due > et_date(now).isoformat() else CHASING,
                "touch": 1, "due": due, "from_date": due, "why": f"they asked us to come back on {due}"}
    last_reply, last_sent = their_last_reply(state), our_last_email(state)
    if not last_sent or (last_reply and last_reply > last_sent):
        return {**out, "status": WAITING_ANSWER, "why": "their reply is not answered yet (the reply turn owns it)"}
    if n >= MAX_TOUCHES:
        return {**out, "status": NO_ANSWER, "why": f"{MAX_TOUCHES} touches sent, no reply"}
    due = et_date(last_sent) + timedelta(days=GAPS[n])
    return {**out, "touch": n + 1, "due": due.isoformat(),
            "why": f"{GAPS[n]} days after our last email ({et_date(last_sent).isoformat()})"}


def due_touch(state: dict, now: datetime) -> dict | None:
    """`{touch, due}` when a touch should be drafted today (ET), else None
    (not due yet, a draft already waiting, or no chase)."""
    p = plan(state, now)
    if p["touch"] and not p["pending"] and p["due"] and p["due"] <= et_date(now).isoformat():
        return {"touch": p["touch"], "due": p["due"]}
    return None


# ──────────────────────────────────────────────────────────────── replies

def status_after_reply(result: dict, ev: dict, state: dict, their_text: str = "") -> str:
    """A human reply resets the chase to touch 0; its reading picks the
    branch (Luka, 2026-10-09). Booked and Stopped stay put."""
    action = str(result.get("action") or "")
    prior = state.get("chase_status")
    jev = ev.get("reply_class") or {}
    try:
        sure = float(jev.get("confidence") or 0) >= 0.6
    except (TypeError, ValueError):
        sure = False
    if action == "objection_closed":
        return STOPPED
    if OPT_OUT.search(their_text or "") or (sure and jev.get("type") == "unsubscribe"):
        return STOPPED
    if prior == STOPPED:
        return STOPPED
    if result.get("booked") or state.get("bookings") or prior == BOOKED:
        return BOOKED
    if action == "objection_opened" or result.get("objection") in ("soft_no", "objection"):
        return SAID_NO
    intent = result.get("intent")
    if intent == "objection":
        return SAID_NO
    if sure and jev.get("type") == "not_interested" and intent not in ("yes", "later", "question"):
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


# ──────────────────────────────────────────────────────────────── assets

def _asset_url(key: str, lane: str | None, assets: dict) -> str:
    if key == "calendar":
        return cal_mod.lane_link(assets, lane) if lane else ""
    value = (assets or {}).get(key)
    return value.strip() if isinstance(value, str) and value.strip().startswith("http") else ""


def touch_asset(touch: int, lane: str | None, assets: dict, used=()) -> tuple[str | None, str]:
    """`(key, url)` this touch links to, or `(None, "")`: touch 1 the lane's
    link (its booking page while that is empty), touch 2 the first asset
    set and not used earlier in this chase, touches 3 and 4 none."""
    used = {u for u in used if u}
    if touch == 1:
        keys = [k for k in (TOUCH_1_ASSET.get(lane or ""), "calendar") if k]
    elif touch == 2:
        keys = [k for k in TOUCH_2_ASSETS if k != "tour_video_url" or lane == "sales"]
    else:
        keys = []
    for key in keys:
        url = _asset_url(key, lane, assets)
        if url and url not in used:
            return key, url
    return None, ""


def touch_brief(touch: int | None, key: str | None, url: str, *, with_url: bool = True) -> str:
    """What the touch brings, for the listing (with the link) and Attio's
    next step (without)."""
    if not touch:
        return ""
    label = ASSET_LABELS.get(key or "", key or "")
    link = f" ({url})" if url and with_url else ""
    if touch == 1:
        return f"touch 1: a short bump + {label}{link}" if url else "touch 1: a short bump (no link set)"
    if touch == 2:
        return (f"touch 2: something new, {label}{link}" if url
                else "touch 2: something new (no unused asset set: one new fact from the pack)")
    if touch == 3:
        return "touch 3: one question"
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
    changed = any(state.get(k) != v for k, v in new.items())
    state.update(new)
    return changed


def sync_extra(state: dict) -> dict:
    """The fields the Attio mirror (`lead_lists.sync_lead`) gets."""
    return {"touch": int(state.get("touch") or 0), "next_step": state.get("chase_next_step"),
            "next_step_due": state.get("chase_next_due"), "chase_status": state.get("chase_status"),
            "last_touch_at": state.get("last_touch_at")}


# ──────────────────────────────────────────────────────────────── the touch

def touch_prompt(touch: int, key: str | None, url: str, *, last_email: str | None = None,
                 from_date: str | None = None) -> str:
    """The CHASE TOUCH section of the user message."""
    lines = [f"CHASE TOUCH {touch} OF {MAX_TOUCHES}. This is not an answer to a new reply: their last "
             "reply (shown above as \"The reply to answer now\") was already answered, and they have "
             "not written since our last email" + (f" ({last_email})." if last_email else ".")]
    if from_date:
        lines.append(f"They asked us to come back around {from_date}, and that day has come. Pick up "
                     "their own words (\"you said to try back this week\").")
    label = ASSET_LABELS.get(key or "", key or "")
    lines.append("What this touch brings (code chose it; follow it exactly):")
    if touch == 1:
        lines.append(f"- A short bump, one or two lines, and this link written exactly once: {url} ({label})."
                     if url else "- A short bump, one or two lines. No link.")
    elif touch == 2:
        lines.append(f"- Something new they have not seen: {label}, this link written exactly once: {url}, "
                     "with one line on why it is worth a look. Never repeat an earlier link." if url else
                     "- Something new they have not seen: one useful fact from the pack (nairon.md or the "
                     "lane playbook) our earlier emails did not use. No link.")
    elif touch == 3:
        lines.append("- One question and nothing else: a single easy question about their situation or the "
                     "next step in this lane's playbook. No link, no pitch.")
    else:
        lines.append(f"- The last email: one or two short, warm lines, no link, no new ask. The last line "
                     f"must be exactly: {STOP_LINE}")
    return "\n".join(lines)


def _strip_signoff(text: str) -> str:
    return re.sub(r"(?is)\s*(best|thanks|cheers),?\s*\n*\s*luka\.?\s*$", "", str(text or "")).strip()


def finish_text(text: str, touch: int, url: str) -> str:
    """The model's lines, made to carry what the touch must: touch 1/2 its
    link, touch 4 the stop line as its last line (added by code when the
    model left it out). No sign-off (`compose` adds it)."""
    text = _strip_signoff(text)
    if not text:
        return ""
    if touch in (1, 2) and url and url not in text:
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
    print("chase: the cadence math")
    p = plan(greg, at("2026-10-09T13:00:00Z"))
    _check("answered on Oct 8, no touch yet: touch 1 due Oct 10 (2 days after our last email); not due Oct 9",
           p["status"] == CHASING and p["touch"] == 1 and p["due"] == "2026-10-10"
           and due_touch(greg, at("2026-10-09T13:00:00Z")) is None, failures)
    _check("due on the Monday run after a Saturday due date",
           due_touch(greg, at("2026-10-12T13:00:00Z")) == {"touch": 1, "due": "2026-10-10"}, failures)
    t1 = {**greg, "chase_touches": [{"touch": 1, "draft_id": "d1", "drafted_at": "2026-10-12T13:01:00Z"}],
          "open_drafts": ["d1"]}
    _check("touch 1 drafted: pending, not due again (no second draft)",
           plan(t1, at("2026-10-12T14:00:00Z"))["pending"] and due_touch(t1, at("2026-10-13T13:00:00Z")) is None,
           failures)
    t1s = {**t1, "open_drafts": [], "last_sent_at": "2026-10-12T15:00:00Z",
           "chase_touches": [{**t1["chase_touches"][0], "sent_at": "2026-10-12T15:00:00Z"}]}
    p1 = plan(t1s, at("2026-10-12T16:00:00Z"))
    _check("touch 1 sent Oct 12: touch 2 due Oct 17 (5 days after THAT email)",
           p1["sent"] == 1 and p1["touch"] == 2 and p1["due"] == "2026-10-17", failures)
    t3 = {**t1s, "last_sent_at": "2026-10-17T15:00:00Z",
          "chase_touches": t1s["chase_touches"] + [{"touch": 2, "draft_id": "d2", "drafted_at": "2026-10-17T13:00:00Z",
                                                     "sent_at": "2026-10-17T15:00:00Z"}]}
    t4 = {**t3, "last_sent_at": "2026-10-27T15:00:00Z",
          "chase_touches": t3["chase_touches"] + [{"touch": 3, "draft_id": "d3", "drafted_at": "2026-10-27T13:00:00Z",
                                                    "sent_at": "2026-10-27T15:00:00Z"}]}
    _check("touch 3 due 10 days after touch 2; touch 4 due 20 days after touch 3",
           plan(t3, at("2026-10-18T00:00:00Z"))["due"] == "2026-10-27"
           and plan(t4, at("2026-10-28T00:00:00Z"))["due"] == "2026-11-16"
           and plan(t4, at("2026-10-28T00:00:00Z"))["touch"] == 4, failures)
    t4s = {**t4, "last_sent_at": "2026-11-16T15:00:00Z",
           "chase_touches": t4["chase_touches"] + [{"touch": 4, "draft_id": "d4", "drafted_at": "2026-11-16T13:00:00Z",
                                                     "sent_at": "2026-11-16T15:00:00Z"}]}
    p4 = plan(t4s, at("2026-12-30T00:00:00Z"))
    _check("touch 4 sent, no reply: Closed - no answer after 4, nothing more is due",
           p4["status"] == NO_ANSWER and p4["touch"] is None and due_touch(t4s, at("2026-12-30T00:00:00Z")) is None,
           failures)
    _check("a touch sent without a Send record (gone from the open drafts, a send after it) still counts",
           plan({**t1, "open_drafts": [], "last_sent_at": "2026-10-12T15:00:00Z"},
                at("2026-10-12T16:00:00Z"))["sent"] == 1, failures)

    print("chase: a reply resets it")
    reset = {**t3, "last_reply_at": "2026-10-20T10:00:00Z"}
    pr = plan(reset, at("2026-10-20T11:00:00Z"))
    _check("their reply after touch 2: touch 0, nothing due until our answer goes out",
           pr["sent"] == 0 and pr["status"] == WAITING_ANSWER and pr["touch"] is None, failures)
    answered = {**reset, "last_sent_at": "2026-10-20T12:00:00Z"}
    pa = plan(answered, at("2026-10-20T13:00:00Z"))
    _check("...our answer sent Oct 20: touch 1 again, due Oct 22",
           pa["sent"] == 0 and pa["touch"] == 1 and pa["due"] == "2026-10-22", failures)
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
    _check("the follow-up draft IS touch 1: once sent, touch 2 is due 5 days later",
           pf["sent"] == 1 and pf["touch"] == 2 and pf["due"] == "2026-11-07", failures)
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
    _check("a reply asking to stop, Jev unsubscribe, a second no: Stopped; it never comes back on a later yes",
           status_after_reply({"action": "posted_in_thread", "intent": "other"}, {}, {}, "Stop") == STOPPED
           and status_after_reply({"action": "posted_in_thread", "intent": "other"}, {}, {},
                                  "please remove me from your list") == STOPPED
           and status_after_reply({"action": "posted_in_thread", "intent": "other"},
                                  {"reply_class": {"type": "unsubscribe", "confidence": 0.9}}, {}) == STOPPED
           and status_after_reply({"action": "objection_closed"}, {}, {}) == STOPPED
           and status_after_reply({"action": "posted_in_thread", "intent": "yes"}, {},
                                  {"chase_status": STOPPED}) == STOPPED, failures)
    _check("'stop by our office' is not an opt-out", not OPT_OUT.search("Feel free to stop by our office"),
           failures)

    print("chase: what each touch brings")
    assets = {"podcast_info_url": "https://naironai.com/podcast/guest", "faq_url": "https://naironai.com/faq",
              "tour_video_url": "https://naironai.com/tour", "academy_url": "",
              "calendars": {"mentorship": {"user": "u", "event": "e", "link": "https://cal.com/u/mentor-call"}}}
    _check("touch 1: podcast guest page; mentorship with no academy_url: its booking page; touch 2 skips "
           "what was used and empty assets; tour video only for sales; touches 3-4 no link",
           touch_asset(1, "podcast", assets) == ("podcast_info_url", "https://naironai.com/podcast/guest")
           and touch_asset(1, "mentorship", assets) == ("calendar", "https://cal.com/u/mentor-call")
           and touch_asset(2, "sales", assets) == ("tour_video_url", "https://naironai.com/tour")
           and touch_asset(2, "sales", assets, used=["https://naironai.com/tour"]) == ("faq_url", "https://naironai.com/faq")
           and touch_asset(2, "podcast", assets) == ("faq_url", "https://naironai.com/faq")
           and touch_asset(3, "sales", assets) == (None, "") and touch_asset(4, "sales", assets) == (None, ""),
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
    sys.exit(main())
