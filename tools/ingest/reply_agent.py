"""
Fast reply (Luka, 2026-10-08): one Slack thread per lead, an answer within
5 minutes. Design: `context/flowcharts.html` tab 11; decision log:
`context/process/decisions.md` 2026-10-08.

The ingest Lambda hands every reply from a known person to this module
(`events.REPLY_HANDOFF` -> async invoke of the reply-agent Lambda,
`deploy/reply_handler.py`). This module then owns Slack for that lead:

1. **No thread yet.** A reply that `needs_reply` opens the thread: a
   positive one (the same rule as today's alert) or a Jev `question` (Luka,
   2026-10-08: "What does it cost after the 30 days?" is a buying question).
   The parent message is the alert ("Positive email reply" or "Question
   from a lead"). Anything else stays quiet, exactly as before.
2. **Thread exists.** Every later reply, any class, is posted under the
   parent. Auto-replies (out of office, left company, bounce) stop there and
   are never answered.
3. **The agent.** One OpenRouter call (`REPLY_AGENT_MODEL`, default
   `anthropic/claude-opus-5.5`) with the context pack (`context/reply-agent/`)
   plus live data (the CRM record and every email in the Smartlead thread).
   It returns ONE JSON object through structured output: intent, whether it
   is safe to auto-send, why, the reply text, a follow-up date. Nothing
   free-form reaches Smartlead.
4. **Hybrid sending.** A clear yes (the reply that triggered this turn is
   positive, intent `yes`/`later`, the model says auto_send_ok, the lane's
   fixed asset is configured, fewer than
   `REPLY_MAX_AUTO_SENDS` auto-sends in the thread, `REPLY_AUTOSEND=on`, and
   the text passes the guards in `text_guards`) is sent through Smartlead's
   `reply-email-thread`, scheduled `REPLY_SEND_DELAY_SECONDS` (default 180;
   Luka 2026-10-08: "we need to wait minimum 3 mins") after THEIR reply,
   never sooner than 30 s from now, and posted as "Scheduled". Smartlead's
   queue adds ~0-90 s, so it lands 3-4.5 min after their reply. At 0 there
   is no `scheduled_time` and Smartlead sends on its next queue cycle. Everything else is posted as a draft with a
   Send button; tapping it comes back as `handle_action`.

**Calendar, booking, categories, referrals** (2026-10-08): the model writes
only the opening lines; code appends the lane's availability block
(`cal.py`) and the sign-off. With `REPLY_AUTOBOOK=on` a time the lead picks
is booked on Luka's Cal.com. With `SMARTLEAD_CATEGORY_WRITES=on` every
reply's Smartlead lead category is set (never Do Not Contact, never over a
human's). A referral is followed up only for `REFERRAL_LANES` (sales).

**State is S3 only**, under `REPLY_STATE_PREFIX`: `reply-threads/<email>.json`
(channel, parent ts, auto-send count, processed message ids) and
`reply-drafts/<id>.json`. The store is a seam (`get`/`put`); the S3 one
lives in `deploy/reply_handler.py`, so this module stays stdlib-only.

**The reply sheet** (Luka, 2026-10-08): one row per reply received, quiet
and auto-replies included, appended to `REPLY_SHEET_ID` / `REPLY_SHEET_TAB`
as crm@naironai.com (stdlib OAuth refresh); the Send button later fills only
columns I-L of that row. Column N (Status) is Luka's and is never written.
A sheet failure is logged (`sheet_failed`) and never blocks a reply.

**One open draft per thread.** A new draft, an auto-send or a Send-button
send supersedes every older open draft in the thread: its Slack message is
deleted (Luka: "delete your draft above"; greyed out with no buttons if the
delete fails), its record kept as `superseded`, its sheet row's column J
updated. A click on a superseded draft, or on one older than the thread's
last send, sends nothing.

**At most once.** A reply's message id is claimed in the thread state
before any work, so a duplicate delivery is a no-op; a draft is marked
`sending` before the Smartlead call, so a double tap is a no-op too.

**Nothing private in logs.** One JSON line per call with ids, intent,
decision, tokens and cost. Never a key, never reply or email text.
`opener(request, timeout) -> (status, body)` is the one network seam (Slack,
Smartlead, OpenRouter), the same one `jev.py` uses.

    python3 -m tools.ingest.reply_agent --selftest     # fakes only, no network
"""
from __future__ import annotations

import argparse
import hashlib
import html as html_mod
import json
import os
import re
import sys
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid
import dataclasses
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta, timezone

from . import dev_fixtures
from . import events as events_mod
from . import cal as cal_mod
from . import referrals as referrals_mod
from . import chase as chase_mod
from . import pointer as pointer_mod
from .reply_text import (fix_company_names, has_full_company_name, html_to_text, reply_body,
                         short_company_name, split_name)

OPENROUTER_URL = "https://openrouter.ai/api/v1/chat/completions"
DEFAULT_MODEL = "anthropic/claude-opus-5.5"
# OpenRouter list price for the default model, $ per million tokens
# (2026-10-08). Used only when the response carries no `usage.cost`.
PRICE_IN_PER_MTOK = 4.0
PRICE_OUT_PER_MTOK = 20.0
MODEL_TIMEOUT_S = 150
MODEL_MAX_TOKENS = 16000
SMARTLEAD_BASE = "https://server.smartlead.ai/api/v1"
SLACK_API = "https://slack.com/api/"
# The reply sheet (A-O). Column N, Status, belongs to Luka: never written.
SHEETS_API = "https://sheets.googleapis.com/v4/spreadsheets/"
GOOGLE_TOKEN_URL = "https://oauth2.googleapis.com/token"
SHEET_COLUMNS = ("Date (ET)", "Lead", "Company", "Email", "Campaign", "Lane", "Their reply",
                 "Type", "Our response", "How", "Sent at (ET)", "Minutes to reply",
                 "Slack thread", "Status", "Notes")
STATUS_COLUMN = SHEET_COLUMNS.index("Status")
SHEET_REPLY_CHARS = 600
SLACK_WORKSPACE = "https://naironai.slack.com"
JEV_TYPE_LABELS = {"out_of_office": "out of office", "left_company": "left company",
                   "bounce_or_block": "bounce", "not_interested": "not interested",
                   "unsubscribe": "not interested", "referral": "referral",
                   "interested": "yes", "meeting_request": "yes", "question": "question",
                   "wrong_person": "wrong person", "other_human": "other"}
EXA_URL = "https://api.exa.ai/search"
REF_APPROVE_ACTION_ID = "fastreply_ref_approve"
REF_SKIP_ACTION_ID = "fastreply_ref_skip"
REF_LEVEL_ACTION_ID = "fastreply_ref_level"
BOOK_ACTION_ID = "fastreply_book"
# Booking kinds the model reads off their reply (REPLY_AUTOBOOK decides what
# code does with them; off, any named time is a draft for Luka).
BOOKING_KINDS = ("none", "offered_range_time", "offered_day_no_time", "new_time_with_tz",
                 "new_time_no_tz", "their_calendar_link", "cancel_or_reschedule")
SIGN_OFF = "Best,\nLuka"
AUTOBOOK_KINDS = frozenset({"offered_range_time", "offered_day_no_time", "new_time_with_tz",
                            "new_time_no_tz"})
# The kinds that name a specific time (a Book it draft can book them).
TIMED_BOOKING_KINDS = frozenset({"offered_range_time", "new_time_with_tz", "new_time_no_tz"})
USER_AGENT = "gtm-hub-reply-agent/1.0"
# `reply_agent replay --draft-only`: a past reply answered as a draft only.
REPLAY_DRAFT_REASON = "replay: draft only"

# Smartlead lead categories (Luka, 2026-10-08: unique POSITIVE replies, an
# out-of-office is not a reply). Global ids, verified live with
# GET /leads/fetch-categories. 4 (Do Not Contact) is never written by code.
SMARTLEAD_CATEGORIES = {1: "Interested", 2: "Meeting Request", 3: "Not Interested",
                        5: "Information Request", 6: "Out Of Office", 7: "Wrong Person",
                        9: "Sender Originated Bounce"}
INTENT_CATEGORY = {"yes": 1, "later": 1, "question": 5, "objection": 5}
# A later auto-reply never downgrades what a person said, and a plain yes
# never downgrades a meeting.
AUTO_CATEGORIES = frozenset({6, 7, 9})
HUMAN_CATEGORIES = frozenset({1, 2, 3, 5})
# No 6 (Out Of Office): Smartlead's autoReactivateOOO restarts those leads
# itself (commit 60d6cf9); a category of ours would only get in its way.
JEV_CATEGORY = {"interested": 1, "meeting_request": 2, "question": 5,
                "left_company": 7, "referral": 7, "wrong_person": 7, "bounce_or_block": 9,
                "not_interested": 3, "unsubscribe": 3}

LANES = ("sales", "podcast", "mentorship", "content")
INTENTS = ("yes", "later", "question", "objection", "other")
AUTO_INTENTS = frozenset({"yes", "later"})

# Call-prep's phone-find kick-off (Luka, 2026-10-24): a callable
# `(record_id, email, linkedin_url, full_name) -> None` the Lambda installs
# at import time (reply_handler.py — same pattern as events.SLACK_NOTIFIER),
# one async cross-Lambda invoke of gtm-ingest's existing phone-find job
# (lambda_handler.run_phone_find_job) rather than a second copy of
# phone_find.py's Apify/treg/Exa clients in this Lambda. None here (CLI,
# tests, dev) means "no trigger installed": the call-prep block just says
# the number is being looked up, nothing fires.
PHONE_FIND_TRIGGER = None


def trigger_phone_find(record_id: str, email: str | None, linkedin_url: str | None,
                       full_name: str | None) -> bool:
    if PHONE_FIND_TRIGGER is None:
        return False
    try:
        PHONE_FIND_TRIGGER(record_id, email, linkedin_url, full_name)
        return True
    except Exception:
        return False
# Each lane's fixed next step: a call on its own Cal.com calendar
# (`assets.json` -> `calendars`), and for sales also the tour video.
SEND_ACTION_ID = "fastreply_send"
OPEN_ACTION_ID = "fastreply_open"
# Edit (Luka, 2026-10-13: "is there a way that i can edit in there?"): the
# button opens a modal (Vercel opens it at once, the agent fills the text);
# its Save comes back as a view_submission. Every edit is kept under
# `reply-edits/` so Luka's changes can be read in bulk ("so we can get a
# feel for how i like to change content").
EDIT_ACTION_ID = "fastreply_edit"
EDIT_CALLBACK_ID = "fastreply_edit"
EDIT_BLOCK_ID, EDIT_INPUT_ID = "draft_text", "text"
EDIT_MAX_CHARS = 3000
MAX_REPLY_CHARS = 1600   # the opening + the availability block + sign-off
MAX_MESSAGE_CHARS = 4000
MAX_THREAD_MESSAGES = 30
PROCESSED_IDS_KEPT = 200
# A scheduled send is never sooner than this from now (its moment may have
# passed while the reply was detected and drafted).
SCHEDULE_FLOOR_S = 30
PACK_FILES = ("nairon.md", "luka.md", "strategy.md", "voice.md")

OUTPUT_SCHEMA = {
    "type": "object",
    "additionalProperties": False,
    "properties": {
        "intent": {"type": "string", "enum": list(INTENTS)},
        "auto_send_ok": {"type": "boolean"},
        "reason": {"type": "string"},
        "reply_text": {"type": "string"},
        "follow_up_date": {"anyOf": [{"type": "string"}, {"type": "null"}]},
        "offer_times": {"type": "boolean"},
        "booking": {
            "type": "object", "additionalProperties": False,
            "properties": {
                "kind": {"type": "string", "enum": list(BOOKING_KINDS)},
                "start_local": {"anyOf": [{"type": "string"}, {"type": "null"}]},
                "tz": {"anyOf": [{"type": "string"}, {"type": "null"}]},
                "day": {"anyOf": [{"type": "string"}, {"type": "null"}]},
            },
            "required": ["kind", "start_local", "tz", "day"]},
    },
    "required": ["intent", "auto_send_ok", "reason", "reply_text", "follow_up_date",
                 "offer_times", "booking"],
}

INSTRUCTIONS = """You answer replies to Luka's cold emails, as Luka. A lead replied in an email thread. You classify their reply and write the opening of the next email in that same thread.

Rules
- Write ONLY the opening: 1 to 3 short lines in Luka's voice (voice.md). Never an em dash. No sign-off: code adds "Best,\\nLuka".
- Never write a clock time, a date range or a calendar link. When offer_times is true, code appends Luka's availability block right after your lines: the open times, the booking link and an offer to use their calendar link. It is shown in the user message as AVAILABILITY_BLOCK. Lead into it naturally and never repeat or summarize it.
- The only links you may write: the sales tour video, only when a sales lead asked for it; this lane's info page, only when they ask who Luka is, what this is, or for more info; and the named links, each only for the question this lane's playbook pairs it with. All are given in the user message; copy them exactly and never write any other link (never the homepage). A linked page may say more than this pack confirms: link it, never restate it.
- Only promise what this context pack says. Never invent a time, date, price, number, integration, feature, result, person or link. If they ask for something the pack does not answer, say Luka will check and come back (or ask one short question), and set auto_send_ok to false.
- Follow this lane's playbook. Read the whole thread. Answer what they actually wrote. Never repeat our earlier emails and never re-pitch.
- Never mention AI drafting or that you are an assistant.

intent, pick exactly one:
- yes: they accept the lane's next step (the call, the recording, the video, the trial) with no open question.
- later: positive, but not now ("try back next week", "after the holidays").
- question: they ask something before deciding.
- objection: they push back, decline, or raise a concern.
- other: anything else (a referral, a removal request, unclear, off topic).

auto_send_ok: true only when intent is yes or later, the playbook's fixed next step covers the reply completely, nothing in it is guessed, and Luka would send it without reading it. Otherwise false.
reason: one short line on why this intent and this auto_send_ok.
reply_text: your opening lines only, plain text, line breaks as newlines. No sign-off, no times, no placeholders.
follow_up_date: for intent later, the date they named or implied as YYYY-MM-DD (resolve relative dates from today's date in the user message); otherwise null.
offer_times: true when the next step is a call and the availability block should follow (a podcast, mentorship or content yes, a sales lead who wants to talk, or anyone who asks to find a time). False otherwise (a later, a question you are answering, a sales lead asking for the video).
booking: what their latest reply says about a call time.
- kind "offered_range_time": they pick a specific time inside one of the ranges we offered earlier in the thread.
- "offered_day_no_time": they pick one of our offered days without a time.
- "new_time_with_tz": they propose their own specific time and say (or clearly imply) the timezone.
- "new_time_no_tz": they propose a specific time with no timezone.
- "their_calendar_link": they send their own scheduling link.
- "cancel_or_reschedule": they want to cancel or move a call already booked.
- "none": no specific time (a vague "next week" is none).
start_local: the time as YYYY-MM-DDTHH:MM in tz (resolve weekdays from today's date and the thread), else null. tz: an IANA zone (our offers are America/New_York; "Central" is America/Chicago), else null. day: YYYY-MM-DD for offered_day_no_time, else null.

Return only the JSON object."""


# Objections (Luka, 2026-10-08: "turn neutral/light objections/not
# interested into conversations, at least 25% of the time").
OBJECTION_KINDS = ("hard_no", "soft_no", "objection", "question", "other")
OBJECTION_DRAFT_REASON = "objection: draft only"
# "other" (not a no, not a question: "Thanks!", "ok"), Luka 2026-10-09: "even
# if it was a soft-no check, it should have been responded to".
OTHER_DRAFT_REASON = "reply: draft only"
OBJECTION_HINT = "Draft in thread \u2193"
FOLLOWUP_DRAFT_REASON = "follow-up: draft only"
OBJECTION_SCHEMA = {
    "type": "object", "additionalProperties": False,
    "properties": {"kind": {"type": "string", "enum": list(OBJECTION_KINDS)},
                   "reason": {"type": "string"}, "timing": {"type": "boolean"},
                   "reply_text": {"type": "string"}, "why": {"type": "string"},
                   "opt_out": {"type": "boolean"}},
    "required": ["kind", "reason", "timing", "reply_text", "why", "opt_out"],
}
OBJECTION_INSTRUCTIONS = """A lead answered Luka's cold email with something that is not a clear yes. Classify their reply and, unless it is a hard no or a question, write a short reply as Luka.

kind:
- hard_no: remove me, stop, unsubscribe, never contact me, hostile or rude. Never answered.
- soft_no: not interested, not right now, we're good, with no reason given.
- objection: they give a reason (already have an answering service or a call center, too small, timing, budget, we don't miss calls, ...).
- question: they ask us something ("who are you?", "send me info", "what is this?", "what's the format?", "how much is it?"). Code answers it in the normal reply flow: reply_text "".
- other: not a no and not a question (a thank-you, "ok", "got it", anything else).
reason: for an objection, the reason in 2 to 6 plain words ("already have an answering service"); "" otherwise.
timing: true when the no is about timing ("not right now", "busy season", "maybe next quarter").
reply_text: for soft_no, objection and other ("" for hard_no and question). 2 to 4 short lines in Luka's voice (voice.md). No sign-off: code adds "Best,\nLuka".
- soft_no and objection: follow the lane playbook's Objections section exactly: line one accepts the no with thanks, then the ask its list gives for their kind of no (one small ask; a timing no gets its own questions), then an easy out. At most 60 words. Never argue.
- soft_no and objection: never a meeting ask, a calendar link or a time. Never repeat our first email's hook (their listing) or proof. No link; offering to send the video is an ask, not a link.
- soft_no and objection, other lanes: no ask beyond one curious question.
- soft_no and objection: always end with an easy out, "Either way, I'll stop emailing." (it must read as our last email)
- other: 1 to 3 short, warm lines that answer what they actually wrote and keep the door open with one easy question about the lane's next step from the playbook. No link, no time, no pitch, no off-ramp needed. At most 50 words.
- Never an em dash, never a clock time, never a number or fact the pack does not give.
why: one short line on the kind you picked.
opt_out: true only when they ask us to stop contacting them (stop, unsubscribe, remove me, take me off your list, don't email or contact me, no more emails, opt out). A plain "not interested" or "no thanks" is false; "please stop by our office" is false. Our own emails end "Not a fit? Just reply stop and I won't email again."; that line, quoted under their reply or in the thread, is ours and is never their request.

Return only the JSON object."""
FOLLOWUP_INSTRUCTIONS_EXTRA = (
    "FOLLOW-UP TURN: in this thread we promised to reach back out around {date}. That day has come "
    "and they have not written since. Write the follow-up now, picking up their own words "
    "(\"you said to try back this week\"), short and warm, intent later or yes, follow_up_date null. "
    "Set offer_times true when the next step is a call.")
_OFF_RAMP = re.compile(r"(?i)won.?t (keep )?(email|bother|follow|reach)|no more emails|last (email|note)"
                       r"|leave (you|it) (be|there|here|alone)|no worries (if not|either way)|not (going to|gonna) keep"
                       r"|stop (emailing|reaching out|writing)"
                       r"|close (this|it) out")


class ReplyAgentError(RuntimeError):
    """A failure with a short, safe, human reason (no key, no reply text)."""


def _default_opener(request: urllib.request.Request, timeout: float) -> tuple[int, bytes]:
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            return response.getcode(), response.read()
    except urllib.error.HTTPError as exc:
        return exc.code, exc.read()


def _now() -> datetime:
    return datetime.now(timezone.utc)


# ───────────────────────────────────────────────────────────────── config

@dataclass
class Config:
    bucket: str = ""
    prefix: str = ""
    channel: str = ""
    slack_token: str = ""
    smartlead_key: str = ""
    openrouter_key: str = ""
    model: str = DEFAULT_MODEL
    autosend: bool = False
    send_delay_seconds: int = 180
    max_auto_sends: int = 2
    assets: dict = field(default_factory=dict)
    dev_fixtures: bool = False
    # Attio replied/interested lists (lead_lists.py, 2026-10-09). from_env:
    # on with ATTIO_API_KEY and no DEV_FIXTURES, unless LEAD_LISTS=off.
    lead_lists: bool = False
    context_dir: str = ""
    sheet_id: str = ""
    sheet_tab: str = ""
    gsheets_client_id: str = ""
    gsheets_client_secret: str = ""
    gsheets_refresh_token: str = ""
    referral_campaigns: dict = field(default_factory=dict)
    referral_env: str = "prod"
    # The 2026-10-08 render test: both formats read right in Gmail; "html"
    # (<p>/<br>, escaped) keeps the HTML part well-formed, raw text does not.
    referral_field_format: str = "html"
    referral_attio_writes: bool = False
    exa_key: str = ""
    apify_token: str = ""
    # Luka, 2026-10-08: "be sure that EACH reply CCs my main email ... ALL
    # replies!" Every reply-email-thread call carries it (comma-separated).
    reply_cc: str = ""
    autobook: bool = False
    # CAL_API_KEY: read-only GET /v2/bookings before any auto-booking
    # (2026-10-09). Without it every booking turn is a draft.
    cal_key: str = ""
    # Luka, 2026-10-08: podcast, mentorship and content are personal asks;
    # a referral there is noted on the sheet, never followed up.
    referral_lanes: tuple = ("sales",)
    # Write Smartlead's lead category after each reply (SMARTLEAD_CATEGORY_WRITES).
    category_writes: bool = False
    # The chase checks Cal.com for a booking before any touch (CAL_API_KEY).
    cal_api_key: str = ""
    # The named pointer ask (Luka, 2026-10-12, pointer.py): REPLY_POINTER=off disables.
    pointer: bool = True
    # The call-prep block (Luka, 2026-10-24, call_prep.py). Same gate as
    # lead_lists: needs a live Attio, never on with DEV_FIXTURES.
    call_prep: bool = False
    # Lead magnets (Luka, 2026-10-25; section "lead magnets" below).
    # MAGNET_REPLY=off: no magnet content, no auto "on it", no card sections;
    # a magnet campaign is then draft only.
    magnet_reply: bool = True
    # The exported Outreach Copy YAML, under `prefix` (written by
    # `outreach_copy export --apply`).
    outreach_copy_key: str = "outreach-copy/latest.yaml"

    @classmethod
    def from_env(cls, env: dict | None = None) -> "Config":
        env = os.environ if env is None else env

        def as_int(name: str, default: int) -> int:
            try:
                return int(str(env.get(name, "")).strip() or default)
            except ValueError:
                return default

        directory = context_dir(env.get("REPLY_CONTEXT_DIR") or None)
        return cls(
            bucket=env.get("INGEST_BUCKET", ""),
            prefix=env.get("REPLY_STATE_PREFIX", ""),
            channel=env.get("SLACK_ALERTS_CHANNEL", ""),
            slack_token=env.get("SLACK_BOT_TOKEN", ""),
            smartlead_key=env.get("SMARTLEAD_API_KEY", ""),
            openrouter_key=env.get("OPENROUTER_API_KEY", ""),
            model=env.get("REPLY_AGENT_MODEL") or DEFAULT_MODEL,
            autosend=str(env.get("REPLY_AUTOSEND", "off")).strip().lower() == "on",
            send_delay_seconds=as_int("REPLY_SEND_DELAY_SECONDS", 180),
            max_auto_sends=as_int("REPLY_MAX_AUTO_SENDS", 2),
            assets=load_assets(directory, env.get("REPLY_ASSETS_JSON", "")),
            dev_fixtures=str(env.get("DEV_FIXTURES", "")).strip() == "1",
            lead_lists=(str(env.get("LEAD_LISTS", "on")).strip().lower() != "off"
                        and bool(env.get("ATTIO_API_KEY"))
                        and str(env.get("DEV_FIXTURES", "")).strip() != "1"),
            context_dir=directory,
            sheet_id=env.get("REPLY_SHEET_ID", ""),
            sheet_tab=env.get("REPLY_SHEET_TAB", ""),
            gsheets_client_id=env.get("GSHEETS_CLIENT_ID", ""),
            gsheets_client_secret=env.get("GSHEETS_CLIENT_SECRET", ""),
            gsheets_refresh_token=env.get("GSHEETS_REFRESH_TOKEN", ""),
            referral_campaigns=_json_dict(env.get("REFERRAL_CAMPAIGNS_JSON", "")),
            referral_env="dev" if str(env.get("DEV_FIXTURES", "")).strip() == "1" else "prod",
            referral_field_format=(env.get("REFERRAL_FIELD_FORMAT") or "html").strip().lower(),
            referral_attio_writes=str(env.get("REFERRAL_ATTIO_WRITES", "off")).strip().lower() == "on",
            exa_key=env.get("EXA_API_KEY", ""),
            apify_token=env.get("APIFY_TOKEN", ""),
            reply_cc=",".join(a.strip() for a in str(env.get("REPLY_CC", "")).split(",") if a.strip()),
            autobook=str(env.get("REPLY_AUTOBOOK", "off")).strip().lower() == "on",
            cal_key=env.get("CAL_API_KEY", ""),
            referral_lanes=_lanes(env.get("REFERRAL_LANES", "sales")),
            category_writes=str(env.get("SMARTLEAD_CATEGORY_WRITES", "off")).strip().lower() == "on",
            cal_api_key=env.get("CAL_API_KEY", ""),
            pointer=str(env.get("REPLY_POINTER", "on")).strip().lower() != "off",
            call_prep=(str(env.get("CALL_PREP", "on")).strip().lower() != "off"
                      and bool(env.get("ATTIO_API_KEY"))
                      and str(env.get("DEV_FIXTURES", "")).strip() != "1"),
            magnet_reply=str(env.get("MAGNET_REPLY", "on")).strip().lower() != "off",
        )


def _lanes(value: str | None) -> tuple:
    """'sales, podcast' -> ('sales', 'podcast'); unknown names dropped."""
    return tuple(t for t in (p.strip().lower() for p in str(value or "").split(",")) if t in LANES)


def _json_dict(value: str) -> dict:
    try:
        parsed = json.loads(value) if value and value.strip() else {}
    except ValueError:
        return {}
    return {str(k): str(v) for k, v in parsed.items()} if isinstance(parsed, dict) else {}


# ──────────────────────────────────────────────────────────── context pack

def context_dir(explicit: str | None = None) -> str:
    """`REPLY_CONTEXT_DIR`, else `reply_context/` beside the `ingest`
    package (the Lambda zip layout), else the repo's `context/reply-agent`."""
    here = os.path.dirname(os.path.abspath(__file__))
    candidates = [explicit] if explicit else []
    candidates += [os.path.join(os.path.dirname(here), "reply_context"),
                   os.path.join(here, "..", "..", "context", "reply-agent")]
    for path in candidates:
        if path and os.path.isfile(os.path.join(path, "nairon.md")):
            return os.path.normpath(path)
    return os.path.normpath(candidates[-1])


def load_assets(directory: str, override_json: str = "") -> dict:
    """`assets.json`, then the `REPLY_ASSETS_JSON` override on top. Keys
    starting with `_` are notes, never assets."""
    assets: dict = {}
    try:
        with open(os.path.join(directory, "assets.json")) as f:
            assets.update(json.load(f))
    except (OSError, ValueError):
        pass
    if override_json and override_json.strip():
        try:
            override = json.loads(override_json)
            if isinstance(override, dict):
                assets.update(override)
        except ValueError:
            pass
    return {k: v for k, v in assets.items() if not str(k).startswith("_")}


def lane_asset(lane: str | None, assets: dict, *, offer_times: bool = True
               ) -> tuple[str | None, str]:
    """`(key, value)` of the lane's fixed next step: its call (the lane's
    calendar link), or for a sales lead who wants the video, the tour video.
    Value '' when not configured (that lane then never auto-sends)."""
    if lane not in LANES:
        return None, ""
    if lane == "sales" and not offer_times:
        return "tour_video_url", str(assets.get("tour_video_url") or "").strip()
    return "calendar", cal_mod.lane_link(assets, lane)


def lane_info_link(lane: str | None, assets: dict) -> str:
    """The lane's info page (`<lane>_info_url` in assets.json; podcast:
    naironai.com/podcast/guest, Luka 2026-10-09). A top-level link, so
    `cal.asset_links` (the guards' allow-list) already allows it."""
    value = (assets or {}).get(f"{lane}_info_url") if lane else None
    return value.strip() if isinstance(value, str) and value.strip().startswith("http") else ""


# Named page links (Luka, 2026-10-09): top-level keys in assets.json, so
# `cal.asset_links` (the guards' allow-list) already allows every one. Each
# lane is shown only its own in the user message; its playbook says which
# lead question gets which link. about_url is sales only.
LANE_LINKS = {
    "sales": ("demo_url", "faq_url", "security_url", "trust_center_url", "about_url",
              "voice_agent_url"),
    "podcast": ("academy_url",),
    "mentorship": ("academy_url",),
    "content": ("academy_url",),
}


def lane_links(lane: str | None, assets: dict) -> list[tuple[str, str]]:
    """`[(key, url)]` of the named page links this lane may write, in
    `LANE_LINKS` order; a key that is missing or not a link is left out."""
    out = []
    for key in LANE_LINKS.get(lane or "", ()):
        value = (assets or {}).get(key)
        if isinstance(value, str) and value.strip().startswith("http"):
            out.append((key, value.strip()))
    return out


def lane_allowed_links(lane: str | None, assets: dict) -> set[str]:
    """Every link an email in this lane may carry (review 2026-10-09: the
    guards used to allow every lane's links): the lane's calendar link, its
    info page, its named page links, and the tour video for sales. No lane:
    none."""
    if lane not in LANES:
        return set()
    links = {cal_mod.lane_link(assets, lane), lane_info_link(lane, assets)}
    links.update(url for _, url in lane_links(lane, assets))
    if lane == "sales":
        links.add(str((assets or {}).get("tour_video_url") or "").strip())
    return {link for link in links if link.startswith("http")}


# A sign-off the model wrote anyway (doubled sign-off, review 2026-10-09:
# "Talk soon,\nLuka" came out as "...Talk soon,\n\nLuka\n\nBest,\nLuka").
# A closing: a known closing phrase, or any line of up to 4 words ending in a
# comma ("Talk to you soon,"). Never a question or a longer sentence.
_CLOSING_WORDS = (r"(?:all the |very )?best(?: regards| wishes)?|(?:kind|warm|warmest|best) regards"
                  r"|regards|many thanks|thanks(?: again| so much)?|thank you(?: again| so much)?"
                  r"|cheers|talk soon|speak soon|warmly|sincerely|take care")
_CLOSING_LINE = re.compile(rf"(?i)^\s*(?:(?:{_CLOSING_WORDS})\s*[,.!]?|(?:[\w'’]+\s+){{0,3}}[\w'’]+\s*,)\s*$")
# Luka's name as the last line: "Luka", "Luka Eric", "-Luka", "– Luka".
_NAME_LINE = re.compile(r"(?i)^\s*[-–—~]*\s*luka(?:\s+eric)?\s*[.!]?\s*$")
# A closing and the name on one line: "Best, Luka", "Talk soon - Luka".
_CLOSING_NAME_LINE = re.compile(
    rf"(?i)^\s*(?:{_CLOSING_WORDS}|(?:[\w'’]+\s+){{0,3}}[\w'’]+(?=\s*,))"
    r"\s*[,.!]?\s*[-–—]?\s*luka(?:\s+eric)?\s*[.!]?\s*$")


def strip_signoff(text: str) -> str:
    """The model's lines without any sign-off it added anyway: a last line
    that is Luka's name (and the short closing line just above it), a
    closing and the name on one line, or a known closing left last with its
    comma ("Best regards,"). Code adds the one sign-off (`compose`)."""
    lines = str(text or "").strip().splitlines()

    def last() -> str:
        while lines and not lines[-1].strip():
            lines.pop()
        return lines[-1] if lines else ""

    if _NAME_LINE.match(last()):
        lines.pop()
        if _CLOSING_LINE.match(last()):
            lines.pop()
    elif _CLOSING_NAME_LINE.match(last()):
        lines.pop()
    elif re.match(rf"(?i)^\s*(?:{_CLOSING_WORDS})\s*,\s*$", last()):
        lines.pop()
    return "\n".join(lines).strip()


def wrote_signoff(text: str) -> bool:
    """The model signed off itself (`strip_signoff` had something to cut)."""
    return strip_signoff(text) != str(text or "").strip()


# Luka, 2026-10-12, on "Would Adam Wonus be the one who runs leasing at Atrium
# Management Company?": "PLEASE NEVER USE THE ENTIRE COMPANIES NAME!!! THIS SHOULD
# BE just 'leasing at Atrium'". Every model-written email is fixed right where
# the model's answer comes back (the reply, the objection, the chase touch,
# the referral rewrite), so every `compose` after it carries the short name;
# the prompt says it too and `text_guards` flags a full name that got past.
def turn_companies(ev: dict | None = None, state: dict | None = None,
                   lead: dict | None = None) -> list[str]:
    """Every company name this turn knows: the event's, the thread's, the
    CRM lead's (Attio flattened or the dev fixture)."""
    company = (lead or {}).get("company")
    names = [(ev or {}).get("company_name"), (state or {}).get("company_name"),
             company.get("name") if isinstance(company, dict) else None]
    return list(dict.fromkeys(str(n).strip() for n in names if n and str(n).strip()))


def short_names(out: dict, names, keys=("reply_text",)) -> dict:
    """`out`'s text fields with every full company name made short, in place."""
    for key in keys:
        if isinstance(out.get(key), str):
            out[key] = fix_company_names(out[key], names)
    return out


def company_line(names) -> str:
    """The prompt line naming the company the way people say it, or ""."""
    full = next((n for n in names or [] if n), "")
    short = short_company_name(full)
    if not short:
        return ""
    never = f', never its full name "{full}"' if full.lower() != short.lower() else ""
    return (f'Their company: call it "{short}", the name people say{never} (Luka: "leasing at '
            f'Atrium", never "leasing at Atrium Management Company").')


_BULLET = re.compile(r"^[-\u2022*]\s+\S")


def compose(opening: str, block: str = "") -> str:
    """The email: the model's opening, the code-rendered block, the sign-off.
    Every line of the opening is its own paragraph (Luka, 2026-10-09: "add
    line breaks")."""
    paragraphs: list[str] = []
    for line in (line.strip() for line in strip_signoff(opening).splitlines()):
        if not line:
            continue
        if _BULLET.match(line) and paragraphs and (_BULLET.match(paragraphs[-1].splitlines()[-1])
                                                    or paragraphs[-1].endswith(":")):
            # A list stays one paragraph with the line it finishes ("At Nairon we
            # typically help leasing teams by:"): Luka's 5-part hamburger, 2026-10-12.
            paragraphs[-1] += "\n" + line
        else:
            paragraphs.append(line)
    opening = "\n\n".join(paragraphs)
    parts = [p for p in (opening, str(block or "").strip()) if p]
    return "\n\n".join(parts + [SIGN_OFF])


def load_pack(directory: str, lane: str | None) -> list[tuple[str, str]]:
    """The static pack, in prompt order. A missing file is an error: the
    agent never answers without its context."""
    names = list(PACK_FILES) + ([f"playbooks/{lane}.md"] if lane else [])
    pack = []
    for name in names:
        try:
            with open(os.path.join(directory, name)) as f:
                pack.append((name, f.read().strip()))
        except OSError:
            raise ReplyAgentError(f"context pack file missing: {name}") from None
    return pack


def lane_of(campaign_name: str | None) -> str | None:
    """The first `/` segment of the campaign name that is a lane:
    `podcast/Leasing/L4/...` and `dev-fastreply/podcast/guest-invite` are
    both podcast. The referral campaigns (`referral/Leasing/L2`, dev
    `dev-referral/L2`) are sales: only sales referrals are pursued."""
    for part in str(campaign_name or "").split("/"):
        token = part.strip().lower()
        if token in LANES:
            return token
        if token in LANE_ALIASES:
            return LANE_ALIASES[token]
    return None


LANE_ALIASES = {"referral": "sales", "dev-referral": "sales"}


# ───────────────────────────────────────────────────────────── text helpers

_URL = re.compile(r"https?://[^\s<>\"')\]]+")
_PLACEHOLDER = re.compile(r"\{\{|\}\}|\[[A-Za-z _/-]{2,40}\]|<[a-z_ ]{2,30}>|\{[A-Za-z_ ]{2,30}\}")
# A hyphen used as a dash ("Great - here are a few times"), review
# 2026-10-09. The availability block's ranges ("9-10am") and a bullet at the
# start of a line never match.
_SPACED_HYPHEN = re.compile(r"(?<=\S)[ \t]+-[ \t]+(?=\S)")
# "you bring nothing", "bring nothing at all", "nothing to bring" (Luka, 2026-10-15).
_BRING_NOTHING = re.compile(r"\bbring[\s-]+nothing\b|\bnothing[\s-]+to[\s-]+bring\b", re.IGNORECASE)


def their_words(ev: dict, text: str | None) -> str:
    """What they wrote, without signature, disclaimer or quoted history
    (`reply_text.reply_body`, Luka 2026-10-09): every Slack quote of their
    reply and the sheet's "Their reply". The model still reads it all."""
    first, last = split_name(ev.get("lead_name"))
    return reply_body(text, first, last)


def text_to_html(text: str) -> str:
    """Plain text to plain-looking HTML: one `<p>` per paragraph, `<br>` for
    a single line break. Escaped; no styling, no tracking."""
    paragraphs = re.split(r"\n\s*\n", str(text or "").strip())
    return "".join("<p>" + "<br>".join(html_mod.escape(line) for line in p.split("\n")) + "</p>"
                   for p in paragraphs if p.strip())


def _quote(text: str) -> str:
    """Slack mrkdwn block quote, escaped (a reply can't ping @channel)."""
    lines = events_mod._mrkdwn(str(text or "")).split("\n") or [""]
    return "\n".join(">" + line if line.strip() else ">" for line in lines)[:2900]


def _first_name(name: str | None) -> str:
    return (str(name or "").strip().split() or ["them"])[0]


_TITLES = {"dr", "mr", "mrs", "ms", "miss", "mx", "prof", "sir", "rev"}


def greeting_name(name: str | None) -> str:
    """The first name an email of OURS may greet, or "" (review 2026-10-09):
    never an address (no name known) or a bare title ("Dr.")."""
    first = _first_name(name)
    if not str(name or "").strip() or "@" in first or first.rstrip(".").lower() in _TITLES:
        return ""
    return first


def thanks_line(name: str | None) -> str:
    """'Thanks Jane' or 'Thanks' (no usable first name)."""
    first = greeting_name(name)
    return f"Thanks {first}" if first else "Thanks"


def _parse_time(value) -> datetime | None:
    if not value:
        return None
    try:
        moment = datetime.fromisoformat(str(value).strip().replace("Z", "+00:00"))
    except ValueError:
        return None
    return moment if moment.tzinfo else moment.replace(tzinfo=timezone.utc)


def _iso(moment: datetime) -> str:
    return moment.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.") + \
        f"{moment.microsecond // 1000:03d}Z"


def _et(moment: datetime) -> datetime:
    """US Eastern. zoneinfo when the runtime has tzdata, else the US rule
    (EDT from the second Sunday of March 07:00 UTC to the first Sunday of
    November 06:00 UTC)."""
    try:
        from zoneinfo import ZoneInfo
        return moment.astimezone(ZoneInfo("America/New_York"))
    except Exception:
        return _et_rule(moment)


def _et_rule(moment: datetime) -> datetime:
    year = moment.year
    march = datetime(year, 3, 8, 7, tzinfo=timezone.utc)
    november = datetime(year, 11, 1, 6, tzinfo=timezone.utc)
    start = march + timedelta(days=(6 - march.weekday()) % 7)
    end = november + timedelta(days=(6 - november.weekday()) % 7)
    dst = start <= moment.astimezone(timezone.utc) < end
    zone = timezone(timedelta(hours=-4 if dst else -5), "EDT" if dst else "EST")
    return moment.astimezone(zone)


def _display_time(moment: datetime) -> str:
    """'3:43 AM EDT', the zone today's alerts already use."""
    return _et(moment).strftime("%-I:%M %p %Z")


def _sheet_time(moment: datetime | None) -> str:
    """'2026-10-08 03:39' in US Eastern, the sheet's Date / Sent at format."""
    return _et(moment).strftime("%Y-%m-%d %H:%M") if moment else ""


# Speed to lead (Luka 2026-10-09: "i want to know how fast we responded each
# time, either human or automatic reply agent").
SPEED_AUTO = "auto-reply"


def speed_seconds(reply_at: datetime | None, sent_at: datetime | None) -> int | None:
    """Seconds from the lead's reply we answer to our send; None when there
    is no reply being answered. The sheet's Minutes to reply (L) is this
    number / 60, so the line and the sheet always agree."""
    if not (reply_at and sent_at):
        return None
    return max(0, round((sent_at - reply_at).total_seconds()))


def minutes_to_reply(reply_at: datetime | None, sent_at: datetime | None):
    """The sheet's column L: whole minutes, "" when unknown."""
    seconds = speed_seconds(reply_at, sent_at)
    return "" if seconds is None else round(seconds / 60)


def format_speed(seconds: int) -> str:
    """'3m 05s' under an hour, '19h 20m' under 48 h, '3d 4h' above."""
    s = max(0, int(seconds))
    if s < 3600:
        return f"{s // 60}m {s % 60:02d}s"
    if s < 48 * 3600:
        return f"{s // 3600}h {s % 3600 // 60:02d}m"
    return f"{s // 86400}d {s % 86400 // 3600}h"


def speed_line(seconds: int, by: str, *, approx: bool = False) -> str:
    """'⏱ Speed to lead: ~3m 05s · auto-reply' (auto-send: the scheduled
    time, Smartlead's queue adds 0-90 s) or '⏱ Speed to lead: 19h 20m ·
    sent by luka' (a human tapped Send)."""
    who = SPEED_AUTO if by == SPEED_AUTO else f"sent by {by}"
    return f"⏱ Speed to lead: {'~' if approx else ''}{format_speed(seconds)} · {who}"


def slack_thread_link(channel: str | None, ts: str | None) -> str:
    return f"{SLACK_WORKSPACE}/archives/{channel}/p{str(ts).replace('.', '')}" \
        if channel and ts else ""


def _norm_id(value) -> str:
    return str(value or "").strip().strip("<>").strip().lower()


def message_key(ev: dict) -> str:
    """The reply's identity for de-duplication: Smartlead's message id, else
    a hash of the address, the reply time and the text."""
    mid = _norm_id((ev.get("smartlead") or {}).get("message_id"))
    if mid:
        # A replay has its own key: the live reply may already be processed
        # (or never was); a second replay of the same message is a duplicate.
        return f"replay:{mid}" if ev.get("replay") else f"mid:{mid}"
    basis = "|".join(str(ev.get(k) or "") for k in ("lead_email", "reply_time", "reply_raw"))
    return "h:" + hashlib.sha256(basis.encode()).hexdigest()[:24]


def text_guards(reply_text: str, *, intent: str, asset_value: str,
                allowed_links: set[str], model_text: str | None = None,
                company_names=None) -> list[str]:
    """Deterministic checks on the model's text before anything auto-sends.
    Any hit turns an auto-send into a draft; none ever edits the text.
    `model_text`: the model's own lines before `compose`, which cuts a
    sign-off it wrote anyway; Luka reads those before Send (2026-10-09)."""
    problems = []
    if model_text is not None and wrote_signoff(model_text):
        problems.append("model wrote a sign-off")
    if not reply_text.strip():
        problems.append("empty reply text")
    if len(reply_text) > MAX_REPLY_CHARS:
        problems.append(f"reply longer than {MAX_REPLY_CHARS} characters")
    if "—" in reply_text or "–" in reply_text or _SPACED_HYPHEN.search(reply_text):
        problems.append("contains a dash Luka never uses")
    # Luka, 2026-10-08: podcast guests get a get-to-know-each-other call
    # first and we DO prep, so "no prep" must never go out on its own.
    if re.search(r"\bno[\s-]+prep", reply_text, re.IGNORECASE):
        problems.append('says "no prep"')
    # Same rule, other words: Luka cut "You bring nothing" from Anne's draft
    # (2026-10-15) after it went to Greg Paielli in touch 2 (2026-10-13).
    if _BRING_NOTHING.search(reply_text):
        problems.append('says "bring nothing"')
    if _PLACEHOLDER.search(reply_text):
        problems.append("contains a placeholder")
    if _ASSET_TOKEN.search(reply_text):
        # Lead magnets (2026-10-26): a Reply context's `[asset 12]` that got
        # through; `_PLACEHOLDER` allows no digits inside brackets.
        problems.append("contains an asset token")
    if company_names and has_full_company_name(reply_text, company_names):
        problems.append("uses the company's full name")
    links = {m.group(0).rstrip(".,;:!?") for m in _URL.finditer(reply_text)}
    unknown = [link for link in links if link not in allowed_links]
    if unknown:
        problems.append("contains a link that is not a configured asset")
    if intent == "yes" and asset_value and asset_value not in reply_text:
        problems.append("the lane's next-step link is missing")
    return problems


# ───────────────────────────────────────────────────────────────── slack UI

def _section(text: str) -> dict:
    return {"type": "section", "text": {"type": "mrkdwn", "text": text[:2900] or " "}}


def _context(text: str) -> dict:
    return {"type": "context", "elements": [{"type": "mrkdwn", "text": text[:2900] or " "}]}


def _attio_shaped(ev: dict, lead: dict | None) -> tuple[dict, dict]:
    """Minimal Attio-shaped person + enrollment so `events.slack_alert_blocks`
    renders the parent exactly like today's alert."""
    name = ev.get("lead_name") or (lead or {}).get("name") or ev.get("lead_email")
    title = ev.get("job_title") or (lead or {}).get("job_title")
    person = {"values": {"name": [{"full_name": name}] if name else [],
                         "job_title": [{"value": title}] if title else []}}
    enrollment = {"values": {"campaign_name": [{"value": ev.get("campaign_name")}]
                             if ev.get("campaign_name") else []}}
    return person, enrollment


POSITIVE_TITLE = "🚨 Positive email reply"  # siren: Luka 2026-10-08


_INVISIBLE = re.compile(r"[\s\u200b\u200c\u200d\u2060\ufeff]+")


def is_empty_reply(ev: dict) -> bool:
    """No visible text and no attachment (ingest's `empty_reply`, or the
    text itself)."""
    if ev.get("attachments"):
        return False
    if ev.get("empty_reply"):
        return True
    return not _INVISIBLE.sub("", html_to_text(ev.get("reply_raw") or ev.get("reply_text")))


def human_no_thread(ev: dict) -> bool:
    """A human non-positive reply that must not end silent (2026-10-09):
    not positive, not an auto-reply, not empty, not an out-of-office or a
    bounce. A referral or left-company reply a person wrote is one: the
    referral path goes first, and without a card the objection path."""
    if ev.get("is_positive") or ev.get("is_auto_reply") or is_empty_reply(ev):
        return False
    return not is_machine_reply(ev)


MACHINE_TYPES = frozenset({"out_of_office", "bounce_or_block"})


def is_machine_reply(ev: dict) -> bool:
    """Jev reads an out-of-office or a bounce, CONFIDENTLY: the same rule
    events uses to mark a reply auto (`events._jev_says`, confidence >=
    JEV_MIN_CONFIDENCE). A low-confidence "out of office" is a person and is
    never left silent (review 2026-10-09)."""
    return bool(ev.get("is_auto_reply")) or events_mod._jev_says(ev.get("reply_class"), MACHINE_TYPES)


def needs_reply(ev: dict) -> bool:
    """Opens a thread: `needs_reply` from the hand-off (positive, or a Jev
    question), falling back to `is_positive` for an older hand-off."""
    return bool(ev.get("needs_reply", ev.get("is_positive")))


def is_question_only(ev: dict) -> bool:
    """Positive only because it is a question: answered, but as a draft
    until retraining (Luka, 2026-10-08). `is_question` from the hand-off;
    an older hand-off: needs a reply without being positive."""
    if "is_question" in ev:
        return bool(ev.get("is_question"))
    return bool(needs_reply(ev) and not ev.get("is_positive"))


def draft_only_reason(ev: dict) -> str | None:
    """Why this turn may not auto-send (or auto-book), else None: a
    question, or any reply that is not positive. The same gate reasons the
    normal turn uses (2026-10-09: booking used to run before this rule)."""
    if is_question_only(ev):
        return "question: needs your call"
    if not ev.get("is_positive"):
        return "not a positive reply: needs your call"
    return None


def parent_title(ev: dict) -> str:
    """Every thread a reply opens is headed like a positive reply: a
    question is positive (Luka, 2026-10-09: "all these questions are all
    positive!"), never "Question from a lead"."""
    return POSITIVE_TITLE


def parent_blocks(ev: dict, lead: dict | None, reply_text: str, magnet_pair: dict | None = None) -> list:
    """Today's alert (`events.slack_alert_blocks`) minus its footer; the
    fast-reply status footer is appended by `_with_status`. `reply_text` is
    their words only (`their_words`).

    `magnet_pair` (Luka, 2026-10-26: "visible at a glance what is working"):
    the hook and magnet the lead got, `{hook_id, hook_name, magnet_id,
    magnet_name}` from the thread's `magnet_ref` and the exported config.
    Two sections right under the fields grid: `Hook: <id> · <name>` and
    `Magnet: <id> · <name>` (a name the config can't give: the id alone).
    None (no ids, MAGNET_REPLY=off): the card exactly as before."""
    person, enrollment = _attio_shaped(ev, lead)
    company = ev.get("company_name") or ((lead or {}).get("company") or {}).get("name")
    blocks = events_mod.slack_alert_blocks(person, company, "reply_received", enrollment,
                                           reply_text, ev.get("reply_class"),
                                           when=ev.get("reply_time"))
    if blocks and blocks[-1].get("type") == "context":
        blocks = blocks[:-1]
    if blocks and blocks[0].get("type") == "header":
        blocks[0] = {**blocks[0], "text": {**blocks[0]["text"], "text": parent_title(ev)}}
    pair = magnet_pair or {}
    if pair.get("hook_id") and pair.get("magnet_id"):
        lines = []
        for label, key in (("Hook", "hook"), ("Magnet", "magnet")):
            ident, shown = str(pair[f"{key}_id"]), str(pair.get(f"{key}_name") or "").strip()
            lines.append(_section(events_mod._mrkdwn(f"{label}: {ident}" + (f" · {shown}" if shown else ""))))
        at = next((i + 1 for i, b in enumerate(blocks) if b.get("type") == "section" and b.get("fields")),
                  min(1, len(blocks)))
        blocks = blocks[:at] + lines + blocks[at:]
    return blocks


def _with_status(blocks: list, status: str, campaign: str | None) -> list:
    footer = f"Fast reply: {status}" + (f" · {events_mod._mrkdwn(campaign)}" if campaign else "")
    return list(blocks) + [_context(footer)]


# One status reaction on every parent in #alerts (Luka, 2026-10-09: "a
# reaction of green checkmark on the original image when its cleared. if
# still pending then orange circle. if archieved skipped or something gray
# circle."). Slack has no grey circle; white_circle renders light grey.
REACTION_CLEARED = "white_check_mark"
REACTION_PENDING = "large_orange_circle"
REACTION_ARCHIVED = "white_circle"
STATUS_REACTIONS = (REACTION_CLEARED, REACTION_PENDING, REACTION_ARCHIVED)
REACTION_EMOJI = {REACTION_CLEARED: "✅", REACTION_PENDING: "\U0001F7E0", REACTION_ARCHIVED: "⚪"}


def status_reaction(state: dict) -> str:
    """The reaction a thread's parent carries, from its state alone:
    - closed after a second no: archived;
    - an open draft newer than our last send (a follow-up draft and a
      pending Book it included), or a reply of theirs we have not answered
      (a failed draft, no Smartlead ids): pending;
    - answered (a send, a scheduled auto-send, a confirmed booking): cleared;
    - nothing pending and nothing sent: archived.
    An unsubscribed lead is archived; a pending "Unsubscribe?" card is
    pending, a decided one with no conversation archived (2026-10-09). A
    thread a possible opt-out closed as a hard no, one marked `ignored`
    (a generic-inbox referral), or one Luka `killed` ("kill jaazy",
    2026-10-12), is archived until they write again. A chase closed after
    touch 4 with no answer is archived (tab 13)."""
    if state.get("opted_out"):
        return REACTION_ARCHIVED
    for closing in ("possible_opt_out", "ignored", "killed"):
        # `ignored`: a generic-inbox referral, cleaned up (2026-10-09).
        closed = str((state.get(closing) or {}).get("at") or "")
        if closed and closed >= str(state.get("last_reply_at") or "") and not state.get("open_drafts"):
            return REACTION_ARCHIVED
    if (state.get(UNSUB_CONFIRM) or {}).get("status") == "pending":
        return REACTION_PENDING
    if state.get("kind") == UNSUB_KIND and not state.get("open_drafts"):
        return REACTION_ARCHIVED
    if (state.get("objection") or {}).get("closed_at"):
        return REACTION_ARCHIVED
    last_sent = str(state.get("last_sent_at") or "")
    booked = max((str(b.get("at") or "") for b in state.get("bookings") or [] if isinstance(b, dict)),
                 default="")
    answered = max(last_sent, booked)
    if state.get("open_drafts") and str(state.get("last_draft_at") or "") >= last_sent:
        return REACTION_PENDING
    if str(state.get("last_reply_at") or "") > answered:
        # Before the touch-4 rule (review 2026-10-09): a reply after a closed
        # chase is pending even while the chase still reads "no answer".
        return REACTION_PENDING
    if state.get("chase_status") == chase_mod.NO_ANSWER and not state.get("open_drafts"):
        return REACTION_ARCHIVED
    return REACTION_CLEARED if answered else REACTION_ARCHIVED


def referral_reaction(rec: dict) -> str:
    """A referral card's parent: approved and queued = cleared; waiting on a
    click (or a queue in flight) = pending; skipped, stale, anything else =
    archived."""
    status = rec.get("status")
    if status == "queued":
        return REACTION_CLEARED
    if status in ("pending", "queuing"):
        return REACTION_PENDING
    return REACTION_ARCHIVED


# Systematic unsubscribe (Luka, 2026-10-09: "the stop/unsubscribe to be
# systematic"; decisions.md 2026-10-09). A reply that asks us to stop is
# read twice: a keyword check over their words and the objection model's
# `opt_out`. Both agree: Smartlead global unsubscribe, Attio do_not_contact,
# off the Campaign queue, the thread stopped. Only one: a hard no (quiet,
# never answered or chased, NOT unsubscribed). Nothing about either in
# Slack (Luka, 2026-10-09: "i dont want unsubscribe alerts in slack"): the
# "Unsubscribe?" card is no longer posted; its two buttons still work on an
# old one. A plain "not interested" is not an opt-out (a hard no, closed,
# never chased).
UNSUB_ACTION_ID = "fastreply_unsub"
UNSUB_NO_ACTION_ID = "fastreply_unsub_no"
UNSUB_CONFIRM = "unsub_confirm"   # an old card's pending record, kept on the thread state
UNSUB_KIND = "unsubscribe"        # a thread state with no conversation (an opt-out with no thread)
UNSUBSCRIBED_HEADER = "⛔ Unsubscribed: not sent"
POSSIBLE_OPT_OUT_HEADER = "⛔ Possible opt-out: not sent"
CAMPAIGN_QUEUE_SLUG = "campaign_queue"
CAMPAIGN_QUEUE_LIST_ID = "76e09719-ced8-42cb-9b04-9466c1f1093e"
SAID_CHARS = 200
_OPT_OUT_PHRASE = re.compile(
    r"\bunsubscrib\w*"
    r"|\bremove\s+(?:me|us|my\s+(?:e-?mail|address|name))\b"
    r"|\btake\s+(?:me|us)\s+off\b"
    r"|\b(?:do\s+not|don'?t|dont)\s+(?:contact|e-?mail)\b"
    r"|\bno\s+more\s+e-?mails?\b"
    r"|\bopt(?:[\s-]*me)?[\s-]*out\b"
    r"|\bstop\s+(?:e-?mailing|contacting|messaging|sending|writing|reaching\s+out|spamming|e-?mails?)\b",
    re.IGNORECASE)
# "Stop" on a line of its own ("STOP", "Stop.", "Please stop"); never
# "please stop by our office Tuesday".
_STOP_ONLY = re.compile(r"^\W*(?:please\s+)?stop(?:\s+please)?\W*$", re.IGNORECASE)


def opt_out_words(text: str | None) -> str:
    """The deterministic half of the opt-out check: the phrase in their
    words (`their_words`, never our quoted email) that asks us to stop, or
    "". Stop, unsubscribe, remove me, take me off, do not / don't contact,
    don't / do not email, no more emails, opt out."""
    words = str(text or "").replace("’", "'")
    found = _OPT_OUT_PHRASE.search(words)
    if found:
        return found.group(0)
    return next((line.strip() for line in words.splitlines() if _STOP_ONLY.match(line)), "")


_OUR_STOP_LINE = re.compile(r"either\s+way,?\s+i\s*['’]?\s*ll\s+stop\s+e-?mailing\.?", re.IGNORECASE)


def without_our_stop_line(text: str | None) -> str:
    """Their words minus OUR off-ramp ("Either way, I'll stop emailing.",
    `chase.STOP_LINE`, the soft-no reply's last line) and minus our cold
    emails' opt-out line ("Not a fit? Just reply stop and I won't email
    again.", `referrals.OPT_OUT_LINE`, Luka 2026-10-09; any case, curly
    apostrophe, missing period, "> " markers or a line break between its
    words): when a client's quote header is not recognised, our quoted line
    must not count as their stop request (review 2026-10-09). Their own
    "stop" beside it still counts."""
    return referrals_mod.OPT_OUT_LINE_RE.sub("", _OUR_STOP_LINE.sub("", str(text or "")))


def is_opted_out(state: dict | None) -> bool:
    """The lead asked us to stop and was unsubscribed: nothing is ever sent,
    drafted or chased for them again."""
    return bool((state or {}).get("opted_out"))


def said_line(text: str | None) -> str:
    """Their words on one line, at most SAID_CHARS, for a compact Slack line."""
    flat = " ".join(str(text or "").split())
    return flat if len(flat) <= SAID_CHARS else flat[:SAID_CHARS - 1].rstrip() + "…"


def _who(name: str, company: str | None) -> str:
    m = events_mod._mrkdwn
    return m(name) + (f" ({m(company)})" if company else "")


def unsubscribed_blocks(name: str, company: str | None, said: str, problems: list[str],
                        by: str | None = None) -> tuple[str, list]:
    """The one compact ⚪ line: "⛔ Unsubscribed · Name (Company) · said: …",
    plus a warning line only when a step failed (do that step by hand)."""
    head = (f"⛔ *Unsubscribed* · {_who(name, company)} · said: "
            f"“{events_mod._mrkdwn(said)}”" + (f" · by {events_mod._mrkdwn(by)}" if by else ""))
    blocks = [_section(head)]
    if problems:
        blocks.append(_context("⚠️ " + events_mod._mrkdwn("; ".join(problems))))
    return f"⛔ Unsubscribed · {name}" + (f" ({company})" if company else "") + f" · said: {said}", blocks


def unsub_card_blocks(name: str, company: str | None, said: str, email: str, why: str,
                      with_actions: bool = True, status_line: str = "") -> tuple[str, list]:
    """The compact "Unsubscribe?" card: one line, why it asks, two buttons.
    Each button's value is the lead's address (the thread state's key)."""
    head = f"*Unsubscribe?* · {_who(name, company)} · “{events_mod._mrkdwn(said)}”"
    blocks = [_section(head), _context(events_mod._mrkdwn(status_line or why))]
    if with_actions:
        blocks.append({"type": "actions", "elements": [
            {"type": "button", "action_id": UNSUB_ACTION_ID, "value": email, "style": "danger",
             "text": {"type": "plain_text", "text": "Unsubscribe"},
             "confirm": {"title": {"type": "plain_text", "text": "Unsubscribe them?"},
                         "text": {"type": "mrkdwn",
                                  "text": f"{events_mod._mrkdwn(name)} is unsubscribed from every Smartlead "
                                          "campaign (cannot be undone), marked do-not-contact in Attio and "
                                          "taken off the Campaign queue. Nothing is sent to them."},
                         "confirm": {"type": "plain_text", "text": "Unsubscribe"},
                         "deny": {"type": "plain_text", "text": "Cancel"}}},
            {"type": "button", "action_id": UNSUB_NO_ACTION_ID, "value": email,
             "text": {"type": "plain_text", "text": "Not an opt-out"}}]})
    return f"Unsubscribe? · {name}" + (f" ({company})" if company else "") + f" · {said}", blocks


def unsub_problems(results: dict) -> list[str]:
    """Each unsubscribe step that did not land, worded for Luka to finish by
    hand (shown under the ⚪ line and in the sheet's Notes)."""
    problems = []
    if results.get("smartlead") != "unsubscribed":
        problems.append(f"Smartlead: {results.get('smartlead')}; unsubscribe them by hand")
    if results.get("attio") not in ("do_not_contact set", "do_not_contact already set", "skipped (dev)"):
        problems.append(f"Attio: {results.get('attio')}")
    if str(results.get("queue") or "").startswith("failed"):
        problems.append(f"Campaign queue: {results.get('queue')}")
    return problems


def their_reply_blocks(name: str, text: str, reply_class: dict | None,
                       auto: bool) -> tuple[str, list]:
    head = f"*{events_mod._mrkdwn(name)} replied:*"
    blocks = [_section(head + "\n" + _quote(text or "(no text)"))]
    notes = [events_mod._reply_label(reply_class)] if reply_class else []
    if auto:
        notes.append("auto-reply, not answered")
    if notes:
        blocks.append(_context(" · ".join(n for n in notes if n)))
    return f"{name} replied", blocks


def sent_blocks(first: str, when: str, how: str, intent: str, text: str,
                note: str = "") -> tuple[str, list]:
    head = f"✅ Sent to {events_mod._mrkdwn(first)} at {when} — {how} · intent {intent}"
    blocks = [_section(head), _section(_quote(text))]
    if note:
        blocks.append(_context(events_mod._mrkdwn(note)))
    return f"Sent to {first} at {when}", blocks


def scheduled_blocks(first: str, when: str, minutes_after: int | None, intent: str,
                     text: str, note: str = "") -> tuple[str, list]:
    after = f" ({minutes_after} min after their reply)" if minutes_after is not None else ""
    head = (f"\u2705 Scheduled to {events_mod._mrkdwn(first)} · goes out ~{when}{after}"
            f" \u2014 auto · intent {intent}")
    blocks = [_section(head), _section(_quote(text))]
    if note:
        blocks.append(_context(events_mod._mrkdwn(note)))
    return f"Scheduled to {first}, goes out ~{when}", blocks


def with_speed(blocks: list, seconds: int | None, by: str, *, approx: bool = False) -> list:
    """The message showing our sent reply, plus one context line with the
    speed to lead. Unchanged when no lead reply is being answered (a
    follow-up on a promised date)."""
    if seconds is None:
        return list(blocks)
    return list(blocks) + [_context(events_mod._mrkdwn(speed_line(seconds, by, approx=approx)))]


def draft_blocks(intent: str, reason: str, text: str, draft_id: str | None,
                 app_url: str | None, first: str, book_label: str | None = None) -> tuple[str, list]:
    """Header: intent + one short reason (the model's). The gate list goes
    to the sheet's Notes, not here."""
    short = reason if len(reason) <= 160 else reason[:157].rstrip() + "..."
    head = (f"\U0001F4DD Draft, needs your OK · {intent}"
            + (f" · {events_mod._mrkdwn(short)}" if short else ""))
    blocks: list = [_section(head), _section(_quote(text))]
    elements: list = []
    if draft_id and book_label:
        elements.append({
            "type": "button", "action_id": BOOK_ACTION_ID, "value": draft_id, "style": "primary",
            "text": {"type": "plain_text", "text": "Book it"},
            "confirm": {"title": {"type": "plain_text", "text": "Book this time?"},
                        "text": {"type": "mrkdwn",
                                 "text": f"Books {events_mod._mrkdwn(book_label)} on Luka's calendar, "
                                         f"then sends {events_mod._mrkdwn(first)} the confirmation."},
                        "confirm": {"type": "plain_text", "text": "Book"},
                        "deny": {"type": "plain_text", "text": "Cancel"}},
        })
    elif draft_id:
        elements.append({
            "type": "button", "action_id": SEND_ACTION_ID, "value": draft_id, "style": "primary",
            "text": {"type": "plain_text", "text": "Send"},
            "confirm": {"title": {"type": "plain_text", "text": "Send this reply?"},
                        "text": {"type": "mrkdwn",
                                 "text": f"It goes to {events_mod._mrkdwn(first)} from Smartlead, "
                                         "in the same email thread."},
                        "confirm": {"type": "plain_text", "text": "Send"},
                        "deny": {"type": "plain_text", "text": "Cancel"}},
        })
    if draft_id:
        elements.append({"type": "button", "action_id": EDIT_ACTION_ID, "value": draft_id,
                         "text": {"type": "plain_text", "text": "Edit"}})
    if app_url:
        elements.append({"type": "button", "action_id": OPEN_ACTION_ID, "url": app_url,
                         "text": {"type": "plain_text", "text": "Open in Smartlead"}})
    if elements:
        blocks.append({"type": "actions", "elements": elements})
    return "Draft reply needs your OK", blocks


def edit_body(reply_text: str) -> str:
    """What the Edit box shows: the draft without its "Best,\nLuka" (Save
    puts it back)."""
    text = str(reply_text or "").rstrip()
    return text[: -len(SIGN_OFF)].rstrip() if text.endswith(SIGN_OFF) else text


def edited_text(body: str) -> str:
    """The draft after Save: Slack's text, line endings normalised, the
    sign-off added back unless Luka wrote his own."""
    text = "\n".join(line.rstrip() for line in str(body or "").replace("\r\n", "\n").split("\n")).strip()
    if not text:
        return ""
    return text if wrote_signoff(text) else f"{text}\n\n{SIGN_OFF}"


def edit_diff(before: str, after: str) -> tuple[list[str], list[str]]:
    """(removed lines, added lines), blank lines ignored: the readable part
    of an edit record."""
    import difflib
    a = [line for line in str(before or "").splitlines() if line.strip()]
    b = [line for line in str(after or "").splitlines() if line.strip()]
    removed, added = [], []
    for op in difflib.ndiff(a, b):
        if op.startswith("- "):
            removed.append(op[2:])
        elif op.startswith("+ "):
            added.append(op[2:])
    return removed, added


def edit_view(draft_id: str, body: str, *, first: str, intent: str) -> dict:
    """The filled Edit modal (the agent's views.update over Vercel's
    loading view)."""
    return {"type": "modal", "callback_id": EDIT_CALLBACK_ID, "private_metadata": draft_id,
            "title": {"type": "plain_text", "text": "Edit draft"},
            "submit": {"type": "plain_text", "text": "Save"},
            "close": {"type": "plain_text", "text": "Cancel"},
            "blocks": [
                _context(events_mod._mrkdwn(f"To {first} · {intent} · \"Best, Luka\" is added back on Save")),
                {"type": "input", "block_id": EDIT_BLOCK_ID,
                 "label": {"type": "plain_text", "text": "Email"},
                 "element": {"type": "plain_text_input", "action_id": EDIT_INPUT_ID, "multiline": True,
                             "max_length": EDIT_MAX_CHARS, "initial_value": body[:EDIT_MAX_CHARS]}}]}


def edit_closed_view(why: str) -> dict:
    """The modal when the draft can no longer be edited."""
    return {"type": "modal", "callback_id": EDIT_CALLBACK_ID,
            "title": {"type": "plain_text", "text": "Edit draft"},
            "close": {"type": "plain_text", "text": "Close"},
            "blocks": [_section(events_mod._mrkdwn(why))]}


# Threads whose parent is the compact 2-line one (no alert, no reply text).
COMPACT_KINDS = ("objection", "followup", "reply")
REPLACED_BY_DRAFT = "\u2193 Replaced by a newer draft"
REPLACED_BY_SEND = "\u2193 Replaced: a newer reply was sent"
ALREADY_REPLACED = "Already replaced \u2014 use the newest draft"
# Review 2026-10-09: they wrote again after this draft (a stop request, a
# second no, a reply whose turn failed): it is never sent.
REPLACED_BY_REPLY = "\u2193 Replaced: they wrote again"
ANSWERED_IN_SMARTLEAD = "Not sent: Smartlead already has a reply of ours after this draft"
QUEUED_NOTE = "a reply of ours is still queued in Smartlead"


def send_refusal(draft: dict, draft_id: str, thread: dict) -> str:
    """Why Send must not send this draft now ('' = go). The one rule Send
    and the morning digest share (review 2026-10-09):
    - `unsubscribed`: the lead opted out;
    - `superseded`: replaced, not the thread's open draft, or older than a
      send or a newer draft of ours;
    - `they_wrote_again`: an "Unsubscribe?" card waits, the objection thread
      closed on a second no, or a reply of theirs came after this draft."""
    if is_opted_out(thread):
        return "unsubscribed"
    created = str(draft.get("created_at") or "")
    if (draft.get("status") == "superseded"
            or ("open_drafts" in thread and draft_id not in (thread.get("open_drafts") or []))
            or bool(thread.get("last_sent_at") and str(thread["last_sent_at"]) > created)
            or bool(thread.get("last_draft_at") and str(thread["last_draft_at"]) > created)):
        return "superseded"
    if chase_mod.unsub_pending(thread):
        return "they_wrote_again"
    if thread.get("kind") == "objection" and (thread.get("objection") or {}).get("closed_at"):
        return "they_wrote_again"
    if thread.get("last_reply_at") and str(thread["last_reply_at"]) > created:
        return "they_wrote_again"
    return ""


# A draft's times are frozen when it is written and Send stays instant (Luka,
# 2026-10-09): at Send, times starting sooner than this are re-fetched.
STALE_TIMES_HOURS = 2
TIMES_STALE = "Times went stale, redraft"


def stale_times(draft: dict, now: datetime) -> str:
    """Why the times a draft puts in front of them have gone stale ('' =
    fresh): the first range it offers starting before now +
    `STALE_TIMES_HOURS`, or a Book it time already past. Send re-renders the
    code-built block (`Agent._fresh_times`) or refuses; the morning digest
    flags it."""
    cutoff = now + timedelta(hours=STALE_TIMES_HOURS)
    book = draft.get("book") or {}
    if book:
        # Book it (review 2026-10-09, "when i send send, it sends instantly"):
        # "can we do 11 today?" at 8:30 must book. Only a time already past is
        # refused; Cal.com's own minimum notice decides anything sooner, and
        # its refusal is a warning in the thread with nothing sent.
        start = _parse_time(book.get("start"))
        return (f"{book.get('label') or 'the booked time'} has already passed"
                if start and start <= now else "")
    first = cal_mod.first_offered_start(draft.get("offered"))
    if first and first < cutoff:
        return f"the first time offered, {cal_mod.when_label(first)}, is under {STALE_TIMES_HOURS} h away or past"
    return ""


def send_uncertain(error: Exception | str) -> bool:
    """A failed reply-email-thread call that may still have landed: no
    answer (timeout, connection reset) or a 5xx. A 4xx or a 429 did not."""
    text = str(error)
    return "unreachable" in text or bool(re.search(r"-> 5\d\d\b", text))


def touch_target(history: list[dict]) -> tuple[dict | None, str]:
    """(the reply-email-thread target for a chase touch or a date-based
    follow-up, why there is none). A bump sits on top of OUR latest SENT, so
    the quote under it is what we sent last (2026-10-09, Greg Paielli: touch
    1 answered his "Sure, sounds interesting." and quoted the cold email, not
    our answer with the times). Its message id, time, body and stats id, the
    same shape `_gather` builds for their REPLY. None when our latest SENT is
    still queued (`time: null`) or has no message id: the caller falls back
    to their REPLY. Verified live on dev 2026-10-09: Smartlead takes our own
    SENT as the target (200), same Gmail thread, our email quoted."""
    sent = [h for h in history or [] if str(h.get("type") or "").upper() == "SENT"]
    if not sent:
        return None, "no SENT of ours in Smartlead's history"
    # Queued (no time) is the newest: it sorts last, like `_gather`'s order.
    latest = max(sent, key=lambda h: (_parse_time(h.get("time")) is None,
                                      _parse_time(h.get("time")) or datetime.min.replace(tzinfo=timezone.utc)))
    if not latest.get("time"):
        return None, "our latest SENT is still queued (time null)"
    if not (latest.get("message_id") and latest.get("stats_id")):
        return None, "our latest SENT has no message id"
    # `ours`: `_send` quotes it itself (`our_quote`), never through
    # Smartlead's reply_email_body (that header names the LEAD).
    return ({"stats_id": latest["stats_id"], "message_id": latest["message_id"],
             "time": latest["time"], "email_body": latest.get("email_body") or "", "ours": True,
             "from": str(latest.get("from") or "").strip(),
             "from_name": str(latest.get("from_name") or "").strip()}, "")


# Every Smartlead mailbox's from_name (143 of 143, checked 2026-10-09); the
# SENT history item carries no from_name of its own.
SENDER_NAME = "Luka Eric"
GMAIL_QUOTE_STYLE = "margin:0 0 0 .8ex;border-left:1px #ccc solid;padding-left:1ex"


def our_quote(target: dict, *, default_name: str = SENDER_NAME) -> str:
    """Our previous email, quoted the way Gmail quotes it, for the end of a
    chase touch / follow-up body (2026-10-09). Smartlead heads its own quote
    with the LEAD ("On <time> Greg Paielli <greg@...> wrote:") even when the
    quoted text is ours, so a bump on our SENT carries no reply_email_body
    and this instead: "On Thu, Oct 8, 2026 at 11:18 AM EDT Luka Eric
    <l.eric@...> wrote:" (US Eastern, labelled), then our stored email_body
    in a gmail_quote blockquote, any quote nested inside it kept as is.
    Also THEIR message under an inbox-check answer (`their_quote_source`,
    `default_name=""`: no name known -> "On <time> <address> wrote:")."""
    moment = _parse_time(target.get("time"))
    when = f"On {_et(moment).strftime('%a, %b %-d, %Y at %-I:%M %p %Z')} " if moment else "On "
    name = html_mod.escape(target.get("from_name") or default_name)
    address = html_mod.escape(target.get("from") or "")
    link = f'&lt;<a href="mailto:{address}">{address}</a>&gt;'
    who = (f"{name} {link}" if name else link) if address else name
    return ('<br><div class="gmail_quote"><div dir="ltr" class="gmail_attr">'
            f'{when}{who} wrote:<br></div>'
            f'<blockquote class="gmail_quote" style="{GMAIL_QUOTE_STYLE}">'
            f'{target.get("email_body") or ""}</blockquote></div>')


def their_quote_source(ev: dict, state: dict) -> dict:
    """What `our_quote` quotes under an inbox-check answer (audit
    2026-10-09: those went out with no quote at all): their message's time,
    their name and address (the hand-off's `reply_from`, else the lead) and
    the body InboxKit gave (`reply_raw`; plain text made HTML)."""
    given = ev.get("reply_from") or {}
    address = str(given.get("email") or ev.get("lead_email") or state.get("lead_email") or "").strip()
    name = str(given.get("name") or ev.get("lead_name") or state.get("lead_name") or "").strip()
    raw = str(ev.get("reply_raw") or ev.get("reply_text") or "")
    if re.search(r"<(p|div|br|span|table|html|body)\b", raw, re.I):
        body = raw   # HTML keeps its own nested quote markup
    else:
        # Plain text is the WHOLE message, our earlier email included (review
        # 2026-10-09): only their message is quoted, its own quoted history
        # cut, so our email never sits flattened at the level of their words.
        body = text_to_html(html_to_text(raw))
    return {"time": ev.get("reply_time"), "email_body": body, "from": address,
            "from_name": "" if "@" in name else name}


def replaced_blocks(header: str, text: str) -> tuple[str, list]:
    """A superseded draft: no buttons, the header says so, the text stays
    visible in grey."""
    return header, [_section(f"*{header}*"), _context(_quote(text))]


def failure_blocks(reason: str) -> tuple[str, list]:
    text = f"⚠️ Couldn't draft: {events_mod._mrkdwn(reason)}. Reply in Smartlead."
    return text, [_section(text)]


def referral_head(rec: dict) -> str:
    """One line: who left, who now, title, level -> campaign."""
    m = events_mod._mrkdwn
    x, y = rec.get("x_name") or rec.get("x_email"), rec.get("y_name") or rec.get("y_email")
    who = f"{m(x)} left {m(rec.get('company') or 'the company')}" if rec.get("original_left") \
        else f"{m(x)} at {m(rec.get('company') or 'the company')} pointed to"
    scope = f" ({m(rec['scope'])})" if rec.get("scope") else ""
    level = rec.get("level")
    route = f"{level} \u2192 {m(rec.get('campaign_name') or '')}" if level else "level unknown, pick one"
    return (f"\U0001F501 *Referral* · {who} \u2192 *{m(y)}*{scope} · "
            f"{m(rec.get('title') or 'title unknown')} · {route}")


REFERRAL_THREAD_HINT = "Email + approve in thread \u2193"


def referral_parent_blocks(rec: dict, *, status_line: str = "") -> tuple[str, list]:
    """The small top-level message (Luka, 2026-10-08: "just a few lines,
    then a replied-to thread with the email and bump with actions")."""
    x, y = rec.get("x_name") or rec.get("x_email"), rec.get("y_name") or rec.get("y_email")
    return (f"Referral: {x} \u2192 {y}",
            [_section(referral_head(rec)), _context(status_line or REFERRAL_THREAD_HINT)])


def referral_card_blocks(rec: dict, *, status_line: str = "", with_actions: bool = True,
                         head: bool = True) -> tuple[str, list]:
    """The referral email card: the rewritten email and bump, X's reply,
    and the buttons. `head=False` is the thread reply under
    `referral_parent_blocks`; `head=True` is the old single-message card
    (records from before 2026-10-08 14:30 have no `parent_ts`)."""
    m = events_mod._mrkdwn
    x, y = rec.get("x_name") or rec.get("x_email"), rec.get("y_name") or rec.get("y_email")
    level = rec.get("level")
    blocks: list = ([_section(referral_head(rec))] if head else []) + [
        _section(f"*Subject:* {m(rec.get('subject') or '')}\n" + _quote(rec.get("body") or "")),
        _section("*Bump, 4 days later if no reply:*\n" + _quote(rec.get("bump") or ""))]
    if rec.get("reply_snippet"):
        blocks.append(_context(f"{m(_first_name(x))}'s reply: \u201c{m(rec['reply_snippet'])}\u201d"))
    if rec.get("problems"):
        blocks.append(_context("\u26A0\uFE0F Not sendable as written: " + m("; ".join(rec["problems"]))))
    if status_line:
        blocks.append(_section(status_line))
    elif with_actions:
        y_email = rec.get("y_email")
        skip = {"type": "button", "action_id": REF_SKIP_ACTION_ID, "value": y_email,
                "text": {"type": "plain_text", "text": "Skip"}}
        if rec.get("problems"):
            elements = [skip]
        elif level:
            elements = [{"type": "button", "action_id": REF_APPROVE_ACTION_ID, "value": y_email,
                         "style": "primary", "text": {"type": "plain_text", "text": "Approve & queue"},
                         "confirm": {"title": {"type": "plain_text", "text": "Queue this referral?"},
                                     "text": {"type": "mrkdwn", "text": f"{m(y)} gets this email from "
                                              f"{m(rec.get('campaign_name') or '')}, then the bump."},
                                     "confirm": {"type": "plain_text", "text": "Queue"},
                                     "deny": {"type": "plain_text", "text": "Cancel"}}}, skip]
        else:
            # One action_id per button: Slack refuses duplicates in a message
            # with invalid_blocks (the prod PMC card, 2026-10-08).
            elements = [{"type": "button", "action_id": f"{REF_LEVEL_ACTION_ID}_{lvl}",
                         "value": f"{y_email}|{lvl}", "text": {"type": "plain_text",
                                                               "text": f"Queue as {lvl}"}}
                        for lvl in referrals_mod.LEVELS] + [skip]
        blocks.append({"type": "actions", "elements": elements})
    return (f"Referral: {x} \u2192 {y}" if head else f"Referral email for {y}: {rec.get('subject') or ''}",
            blocks)


def referral_candidate(ev: dict, email: str) -> bool:
    """Worth an extraction call: Jev read it as left company / out of
    office / referral, or THEIR OWN WORDS (`their_words`: no signature, no
    quoted history) name another address at the lead's company, a shared
    or role mailbox at any domain, or say we have the wrong person
    (2026-10-09). A "Leasing inquiries: leasing@acme.com" signature line is
    not a referral (2026-10-09: that reply ended with no Slack post)."""
    if str((ev.get("reply_class") or {}).get("type")) in referrals_mod.REFERRAL_JEV_TYPES:
        return True
    text = their_words(ev, html_to_text(ev.get("reply_raw") or ev.get("reply_text")))
    return wrong_person_words(text) or any(
        (referrals_mod.same_company(found, email) or referrals_mod.is_role_mailbox(found))
        and found.lower() != email.lower()
        for found in re.findall(r"[\w.+'-]+@[\w-]+(?:\.[\w-]+)+", text))


# Human or machine (Luka, 2026-10-09, Jaazyel Benzant: "Good afternoon Luke I
# do not work at that property I think you have me confused" went quiet as an
# auto-reply because Jev read it left_company): the reply's own signals. These
# are the guard; the extraction model's `automated` decides.
_WRONG_PERSON = re.compile(
    r"(?i)\bwrong (person|contact|guy|gal|email|e-mail|address|property|company)\b"
    r"|\bnot the (right|correct|best|appropriate) (person|contact|one)\b"
    r"|\b(have|got|must have|has) me (confused|mixed up|mistaken)\b|\b(confused|mistaken) me (with|for)\b"
    r"|\bi (do not|don'?t|dont|never) (work|worked|handle|manage|deal with|oversee) (at|for|with|that|this|those|there|leasing|any)\b"
    r"|\bnot my (property|department|area|role|building|company)\b"
    r"|\bi'?m not (the right|the correct|the person|with (that|this|the) (company|property|firm))\b")
_AUTOMATED = re.compile(
    r"(?i)\bauto(matic|mated)?[- ]?(reply|response|message|generated)\b|\bout of (the )?office\b"
    r"|\bmailbox (is )?(not|no longer) (being )?monitored\b|\bno longer monitored\b"
    r"|\bdo not reply to this\b|\bthis is an? automat|\bas of\b[^.\n]{0,60}\bno longer\b"
    r"|\bno longer\b[^.\n]{0,80}\bas of\b|\bplease be advised\b|\bthis individual\b")
_HUMAN = re.compile(r"(?i)^\s*(hi|hello|hey|good (morning|afternoon|evening|day)|dear|morning|afternoon)\b"
                    r"|\b(i|i'm|im|i've|i'd|i'll|me|my)\b")


def wrong_person_words(text: str | None) -> bool:
    """A person telling us we have the wrong person ("you have me
    confused", "I do not work at that property", "not the right person")."""
    return bool(_WRONG_PERSON.search(str(text or "")))


def jev_wrong_person(ev: dict | None) -> bool:
    """Jev read a wrong person by company structure, confidently (Luka,
    2026-10-12: "I do not oversee those communities" is a wrong person, never
    a no). Catches the phrasings `wrong_person_words` has no pattern for
    ("I don't handle the Ohio properties")."""
    return events_mod._jev_says((ev or {}).get("reply_class"), events_mod.WRONG_PERSON_REPLY_TYPES)


def looks_automated(text: str | None) -> bool:
    """A machine's words: "automatic reply", "out of office", "no longer with
    ... as of <date>", "this mailbox is not monitored", or an all-caps notice
    (the part before any confidentiality boilerplate)."""
    text = str(text or "")
    if _AUTOMATED.search(text) or events_mod.is_challenge_response(text):
        return True
    head = re.split(r"(?i)confidential", text, maxsplit=1)[0]
    letters = [c for c in head if c.isalpha()]
    return len(letters) >= 20 and sum(c.isupper() for c in letters) >= 0.8 * len(letters)


def looks_human(text: str | None) -> bool:
    """A person's words: a greeting, a first-person sentence, or a wrong-person
    line, with nothing a machine says."""
    text = str(text or "")
    return not looks_automated(text) and bool(_HUMAN.search(text) or wrong_person_words(text))


# ─────────────────────────────── silent paths (2026-10-09: never silent, never misread)

# A human reply that points to someone else but got no referral card
# (no usable address, another domain, a shared mailbox, a personal lane,
# referrals off): it still gets a thread and a draft, from the lane
# playbook's referral line.
REFERRAL_FALLBACK_EXTRA = (
    "POINTED ELSEWHERE, NO REFERRAL EMAIL: this reply may point us to someone else (a colleague, "
    "a replacement, a shared inbox). Nothing goes to that person from here ({why}). If it does "
    "point to someone: kind other; reply_text thanks them in one line and asks, as the lane "
    "playbook's referral line says, for a quick intro to that person or their direct email. One "
    "ask, no pitch, no link. If it points to no one, classify it as usual.")
# Luka, 2026-10-09 (Daisey Alvarez): a referral that points only to a shared
# or role mailbox, or a phone number, naming no person, is ignored: no Slack,
# no draft, no reaction; one sheet row; category 7 like a referral.
GENERIC_REFERRAL_TYPE = "referral (generic inbox)"
GENERIC_REFERRAL_STATUS = "Fast reply: ignored (generic inbox referral)"
# Luka, 2026-10-09 (Jaazyel Benzant: "I do not work at that property I think
# you have me confused"): "we need to take advantage of these!" A person who
# says we have the wrong person gets the normal thread and a DRAFT asking who
# handles it. Category stays 7.
WRONG_PERSON_TYPE = "wrong person"
# Luka, 2026-10-12: "we dont want to send videos to agents ... we want to ask for intros to
# their managers etc." An L1/L2 (or a wrong person) in sales never sees the tour video.
INTRO_ASK_NOTE = "intro ask: no head of leasing or operations found, asks who runs leasing"


def without_video(assets: dict) -> dict:
    """assets.json minus the tour video, for a turn that must never offer it."""
    return {k: v for k, v in (assets or {}).items() if k != "tour_video_url"}
WRONG_PERSON_EXTRA = (
    "WRONG PERSON, A PERSON WROTE THIS: they tell us we have the wrong person (they don't work at "
    "that property or company, don't handle this, or we have them confused). It is a chance to find "
    "the right person, never a no. intent other; auto_send_ok false; offer_times false; booking kind "
    "none; follow_up_date null. reply_text, short: thank them, one line saying sorry for the mix-up, "
    "then {ask} If they name the right person, ask for a quick intro or that person's email instead. "
    "One ask, no pitch, no link.")
WRONG_PERSON_ASK = {
    # Luka, 2026-10-12: "the copy should be ... 'who runs leasing at Atrium'", the short name.
    "sales": "ask who runs leasing there, naming the company by its short name (\"who runs leasing "
             "at Atrium?\", never its full name), for that property if the reply names one, and for "
             "that person's name or email.",
    None: "ask whether someone at the company would be a better fit, only if that reads naturally; "
          "otherwise end on a short, gracious note.",
}


def wrong_person_extra(lane: str | None) -> str:
    return WRONG_PERSON_EXTRA.format(ask=WRONG_PERSON_ASK.get(lane) or WRONG_PERSON_ASK[None])
# In an objection thread a reply that answers our own question ("Q1",
# "January", "try me in the spring", "next year") is a LATER, not a second no.
TIMING_ANSWER_EXTRA = (
    "THEY ARE ANSWERING OUR QUESTION, NOT SAYING NO AGAIN: earlier in this thread they said no "
    "and we asked when would be a better time. This reply names a time (\"{phrase}\"). intent "
    "later; follow_up_date = the first weekday of the time they named, resolved from today's "
    "date and never in the past (Q1 = early January, a month = its first weekday, spring/summer/"
    "fall/winter = March/June/September/December, next year = early January of next year); "
    "reply_text: thank them and say Luka will reach back out then. No pitch, no link, "
    "offer_times false, auto_send_ok false.")
# A colleague or a CC'd person answered instead of the lead.
WRITER_EXTRA = (
    "WHO WROTE THIS REPLY: {who}<{email}>, not {lead_first} (the lead, {lead_email}). It may be a "
    "colleague, an assistant or {lead_first} writing from another address: greet the person who "
    "actually wrote it by THEIR first name (from their sign-off or signature{hint}), never as "
    "{lead_first} unless they signed as {lead_first}. Our reply goes to {lead_email} with {email} "
    "in cc.")
CC_EXTRA = "ALSO ON THIS EMAIL: they cc'd {cc}; our reply keeps them in cc."
MAX_EXTRA_CC = 5
_ADDRESS = re.compile(r"[\w.+'-]+@[\w-]+(?:\.[\w-]+)+")
_MONTHS = "january|february|march|april|june|july|august|september|sept|october|november|december"
_SEASONS = "spring|summer|fall|autumn|winter"
_TIMING_STRONG = re.compile(
    r"(?i)\b(?:q[1-4]"
    r"|(?:first|second|third|fourth|1st|2nd|3rd|4th|next|this|end\s+of(?:\s+the)?)\s+quarter"
    rf"|next\s+(?:year|month|week|{_SEASONS}|season)"
    r"|new\s+year|after\s+the\s+(?:holidays|new\s+year)"
    r"|(?:end|beginning|start|middle)\s+of\s+(?:the\s+|this\s+|next\s+)?(?:year|month)"
    r"|in\s+(?:a\s+(?:few|couple)(?:\s+of)?|\d+|two|three|four|five|six|several)\s+(?:weeks|months)"
    r"|(?:in|by|until|after|early|late|mid)[\s-]+(20[2-9]\d))\b")
_TIMING_QUALIFIED = re.compile(
    r"(?i:\b(?:in|by|until|till|til|after|around|before|early|mid|late|this|next|come|starting|from"
    r"|maybe|perhaps|probably|try\s+(?:me|us|again|back))\s+(?:in\s+)?(?:the\s+)?(?:"
    rf"{_MONTHS}|{_SEASONS})\b"
    rf"|\b(?:{_MONTHS}|{_SEASONS})\s+(?:works?|would|could|might|is|sounds|should)\b)"
    r"|\b(?i:in|by|until|after|early|late|mid|maybe|next)\s+May\b")   # "May", never "may"
_TIMING_BARE = re.compile(
    rf"(?i)^\W*(?:(?:maybe|perhaps|probably|try|how\s+about)\s+)?(?:(?:early|late|mid)[\s-]+)?"
    rf"(?:{_MONTHS}|may|{_SEASONS})\W*$")
_SECOND_NO = re.compile(
    r"(?i)\b(?:unsubscribe|remove\s+(?:me|us)|stop\s+(?:emailing|contacting|messaging|reaching|sending|writing)"
    r"|do\s+not\s+(?:contact|email)|don'?t\s+(?:contact|email|reach)|take\s+(?:me|us)\s+off"
    r"|leave\s+(?:me|us)\s+alone|never(?!\s+mind)|no\s+longer\s+interested)\b")


def timing_answer(text: str | None, today: date | None = None) -> str:
    """The time they named ("Q1", "January", "try me in the spring", "next
    year"), '' when none, or when the reply also says stop / never (a
    genuine second no). A year earlier than `today`'s is no answer."""
    words = " ".join(str(text or "").split())
    if not words or _SECOND_NO.search(words):
        return ""
    found = _TIMING_STRONG.search(words)
    if found and found.group(1) and today and int(found.group(1)) < today.year:
        found = None
    found = found or _TIMING_QUALIFIED.search(words) or _TIMING_BARE.search(words)
    return found.group(0).strip(" .,!?") if found else ""


def _addresses(value) -> list[str]:
    """Lower-cased addresses from a list, a dict ({address|email}), or a
    comma/semicolon string, in order, no repeats."""
    items = value if isinstance(value, (list, tuple)) else [value]
    out: list[str] = []
    for item in items:
        if isinstance(item, dict):
            item = item.get("address") or item.get("email") or (item.get("emailAddress") or {}).get("address")
        for found in _ADDRESS.findall(str(item or "")):
            found = found.strip(".'").lower()
            if found not in out:
                out.append(found)
    return out


def _base_address(email: str | None) -> str:
    """'dana+t6@x.com' -> 'dana@x.com' (Smartlead's REPLY `from` is the
    base address of a +tag lead: the same person)."""
    local, _, domain = str(email or "").strip().lower().partition("@")
    return f"{local.split('+', 1)[0]}@{domain}" if domain else local


def writer_is_the_lead(writer: str | None, lead: str | None, lead_name: str | None, text: str | None) -> bool:
    """The lead writing from their second address (Kelsey Richtmyer,
    2026-10-12: "Unsubscribe" from kreed@travishyde.com, signed "Kelsey
    Richtmyer"; the lead is krichtmyer@travishyde.com). True only when the
    writer is at the lead's own company domain (never a free-mail domain)
    and their signature carries the lead's first AND last name on a short
    name line. A colleague at the same company ("Bob Keener") stays someone
    else (Luka, 2026-10-09). `text`: their reply, quoted history already cut."""
    from .normalize import FREE_EMAIL_DOMAINS
    domain = _base_address(writer).rpartition("@")[2]
    if not domain or domain != _base_address(lead).rpartition("@")[2] or domain in FREE_EMAIL_DOMAINS:
        return False
    first, last = split_name(lead_name)
    if not (first and last):
        return False
    for line in str(text or "").splitlines():
        line = line.strip()
        if not line or ":" in line or "@" in line or len(line.split()) > 5:
            continue
        words = {w.lower() for w in re.findall(r"[A-Za-z][A-Za-z'\-]+", line)}
        if first.lower() in words and last.lower() in words:
            return True
    return False


def cc_join(reply_cc: str, extra) -> str:
    """REPLY_CC first, always (Luka is on every reply), then the extra
    addresses; comma-separated, no repeats (case-insensitive)."""
    out: list[str] = []
    for address in [a.strip() for a in str(reply_cc or "").split(",")] + list(extra or []):
        if address and address.lower() not in (o.lower() for o in out):
            out.append(address)
    return ",".join(out)


# ─────────────────────────────────────────────────────────────── clients

# ──────────────────────────────────────────────────────────── Block Kit limits

def _bk_text(obj, limit: int, *, plain: bool = False) -> dict:
    o = dict(obj) if isinstance(obj, dict) else {"type": "mrkdwn", "text": str(obj or "")}
    text = str(o.get("text") or "")
    o["text"] = (text if text.strip() else "-")[:limit]
    if plain or o.get("type") not in ("mrkdwn", "plain_text"):
        o["type"] = "plain_text" if plain or o.get("type") != "mrkdwn" else "mrkdwn"
    return o


def validate_blocks(blocks: list) -> list:
    """Every message's blocks inside Slack's Block Kit limits (50 blocks;
    section 3000, field 2000, header 150, context 10 elements; actions 25
    elements, button text 75, value 2000, url 3000, unique action_id;
    confirm title 100, text 300, buttons 30; no empty text). Truncates and
    dedupes; never raises."""
    out, seen = [], set()
    for block in (blocks or [])[:50]:
        if not isinstance(block, dict):
            continue
        b, kind = dict(block), block.get("type")
        if kind == "section":
            if "text" in b:
                b["text"] = _bk_text(b["text"], 3000)
            if b.get("fields"):
                b["fields"] = [_bk_text(f, 2000) for f in b["fields"][:10]]
            if "text" not in b and not b.get("fields"):
                continue
        elif kind == "header":
            b["text"] = _bk_text(b.get("text"), 150, plain=True)
        elif kind == "context":
            elements = [(_bk_text(e, 3000) if e.get("type") in ("mrkdwn", "plain_text") else e)
                        for e in (b.get("elements") or [])[:10] if isinstance(e, dict)]
            if not elements:
                continue
            b["elements"] = elements
        elif kind == "actions":
            elements = []
            for element in (b.get("elements") or [])[:25]:
                if not isinstance(element, dict):
                    continue
                e = dict(element)
                if "text" in e:
                    e["text"] = _bk_text(e["text"], 75, plain=True)
                if "value" in e:
                    e["value"] = str(e["value"])[:2000]
                if "url" in e:
                    e["url"] = str(e["url"])[:3000]
                if e.get("action_id"):
                    base = str(e["action_id"])[:240]
                    action_id, n = base, 2
                    while action_id in seen:
                        action_id, n = f"{base}__{n}", n + 1
                    seen.add(action_id)
                    e["action_id"] = action_id
                if isinstance(e.get("confirm"), dict):
                    c = dict(e["confirm"])
                    c["title"] = _bk_text(c.get("title"), 100, plain=True)
                    c["text"] = _bk_text(c.get("text"), 300)
                    c["confirm"] = _bk_text(c.get("confirm") or "OK", 30, plain=True)
                    c["deny"] = _bk_text(c.get("deny") or "Cancel", 30, plain=True)
                    e["confirm"] = c
                elements.append(e)
            if not elements:
                continue
            b["elements"] = elements
        out.append(b)
    return out


def minimal_blocks(text: str, blocks: list) -> list:
    """The fallback card when Slack still says invalid_blocks: every
    visible text in one section, then the same buttons (no confirm)."""
    parts = []
    for b in blocks or []:
        if b.get("type") in ("section", "header"):
            parts.append(str((b.get("text") or {}).get("text") or ""))
        elif b.get("type") == "context":
            parts += [str(e.get("text") or "") for e in b.get("elements") or [] if isinstance(e, dict)]
    body = "\n".join(p for p in parts if p.strip()) or text
    out = [{"type": "section", "text": {"type": "mrkdwn", "text": body[:2900] or "-"}}]
    for b in blocks or []:
        if b.get("type") == "actions":
            buttons = [{k: v for k, v in e.items() if k in ("type", "action_id", "value", "text", "url")}
                       for e in b.get("elements") or [] if isinstance(e, dict)]
            if buttons:
                out.append({"type": "actions", "elements": buttons})
    return validate_blocks(out)


class Http:
    """JSON over the one opener seam."""

    def __init__(self, opener, sleep=time.sleep) -> None:
        self.opener = opener
        self.sleep = sleep

    def call(self, method: str, url: str, *, body: dict | None = None,
             headers: dict | None = None, timeout: float = 30) -> tuple[int, object]:
        data = json.dumps(body).encode() if body is not None else None
        hdrs = {"User-Agent": USER_AGENT, **(headers or {})}
        if data is not None:
            hdrs.setdefault("Content-Type", "application/json")
        request = urllib.request.Request(url, data=data, headers=hdrs, method=method)
        status, raw = self.opener(request, timeout)
        try:
            parsed = json.loads(raw) if raw else {}
        except (TypeError, ValueError):
            parsed = {"_unparsed": (raw or b"")[:300].decode("utf-8", "replace")
                      if isinstance(raw, bytes) else str(raw)[:300]}
        return status, parsed


class Slack:
    def __init__(self, http: Http, token: str, log=None) -> None:
        self.http, self.token = http, token
        self.log = log or (lambda **fields: None)

    def _api(self, method: str, body: dict) -> dict:
        try:
            status, data = self.http.call(
                "POST", SLACK_API + method, body=body, timeout=10,
                headers={"Authorization": f"Bearer {self.token}",
                         "Content-Type": "application/json; charset=utf-8"})
        except Exception as e:
            raise ReplyAgentError(f"Slack {method} unreachable ({type(e).__name__})") from None
        if not isinstance(data, dict) or data.get("ok") is not True:
            error = data.get("error") if isinstance(data, dict) else None
            raise ReplyAgentError(f"Slack {method} failed ({error or f'http {status}'})")
        return data

    def post(self, channel: str, text: str, blocks: list, thread_ts: str | None = None) -> str:
        """Blocks validated first; if Slack still says invalid_blocks, a
        minimal card with the same buttons, then text only, so a message
        (a referral card, a draft) is never lost to its formatting."""
        blocks = validate_blocks(blocks)
        body = {"channel": channel, "text": str(text or "-")[:3000],
                "unfurl_links": False, "unfurl_media": False}
        if thread_ts:
            body["thread_ts"] = thread_ts
        try:
            return str(self._api("chat.postMessage", {**body, "blocks": blocks}).get("ts"))
        except ReplyAgentError as e:
            if "invalid_blocks" not in str(e):
                raise
        self.log(kind="slack_fallback", step="minimal_blocks")
        minimal = minimal_blocks(text, blocks)
        try:
            return str(self._api("chat.postMessage", {**body, "blocks": minimal}).get("ts"))
        except ReplyAgentError as e:
            if "invalid_blocks" not in str(e):
                raise
        self.log(kind="slack_fallback", step="text_only")
        summary = str(((minimal[0].get("text") or {}).get("text")) if minimal else text)
        return str(self._api("chat.postMessage", {**body, "text": summary[:3000]}).get("ts"))

    def update(self, channel: str, ts: str, text: str, blocks: list) -> None:
        self._api("chat.update", {"channel": channel, "ts": ts, "text": str(text or "-")[:3000],
                                  "blocks": validate_blocks(blocks)})

    def views_update(self, view_id: str, view: dict) -> None:
        self._api("views.update", {"view_id": view_id, "view": view})

    def delete(self, channel: str, ts: str) -> None:
        """The bot's own message (chat:write covers it)."""
        self._api("chat.delete", {"channel": channel, "ts": ts})

    def react(self, channel: str, ts: str, name: str) -> None:
        """reactions.add (needs reactions:write); already there is done."""
        try:
            self._api("reactions.add", {"channel": channel, "timestamp": ts, "name": name})
        except ReplyAgentError as e:
            if "(already_reacted)" not in str(e):
                raise

    def unreact(self, channel: str, ts: str, name: str) -> None:
        """reactions.remove of the bot's own reaction; already gone is done."""
        try:
            self._api("reactions.remove", {"channel": channel, "timestamp": ts, "name": name})
        except ReplyAgentError as e:
            if "(no_reaction)" not in str(e):
                raise

    # read-only (the `thread` CLI, 2026-10-26) -------------------------------

    def _read(self, method: str, query: dict) -> dict:
        try:
            status, data = self.http.call("GET", f"{SLACK_API}{method}?{urllib.parse.urlencode(query)}",
                                          timeout=15, headers={"Authorization": f"Bearer {self.token}"})
        except Exception as e:
            raise ReplyAgentError(f"Slack {method} unreachable ({type(e).__name__})") from None
        if not isinstance(data, dict) or data.get("ok") is not True:
            error = data.get("error") if isinstance(data, dict) else None
            raise ReplyAgentError(f"Slack {method} failed ({error or f'http {status}'})")
        return data

    def _pages(self, method: str, query: dict) -> list[dict]:
        out, cursor = [], ""
        for _ in range(50):
            data = self._read(method, {**query, "limit": 200, **({"cursor": cursor} if cursor else {})})
            out += [m for m in data.get("messages") or [] if isinstance(m, dict)]
            cursor = str((data.get("response_metadata") or {}).get("next_cursor") or "")
            if not cursor:
                break
        return out

    def replies(self, channel: str, ts: str) -> list[dict]:
        """conversations.replies: the parent and every message in its thread."""
        return self._pages("conversations.replies", {"channel": channel, "ts": ts})

    def history(self, channel: str, oldest: float) -> list[dict]:
        """conversations.history: the channel's top-level messages since `oldest`."""
        return self._pages("conversations.history", {"channel": channel, "oldest": f"{oldest:.6f}"})


class Smartlead:
    """The four calls fast reply needs. The key rides in the query string
    (Smartlead's only auth) and never appears in an error."""

    def __init__(self, http: Http, api_key: str) -> None:
        self.http, self.api_key = http, api_key

    def _call(self, method: str, path: str, body: dict | None = None,
              params: dict | None = None):
        if not self.api_key:
            raise ReplyAgentError("SMARTLEAD_API_KEY is not set")
        query = urllib.parse.urlencode({**(params or {}), "api_key": self.api_key})
        for attempt in range(3):
            try:
                status, data = self.http.call(method, f"{SMARTLEAD_BASE}{path}?{query}",
                                              body=body, timeout=30)
            except Exception as e:
                raise ReplyAgentError(f"Smartlead {method} {path} unreachable "
                                      f"({type(e).__name__})") from None
            if status == 429 and attempt < 2:
                self.http.sleep(2 * (attempt + 1))
                continue
            if not 200 <= status < 300:
                detail = ""
                if isinstance(data, dict):
                    detail = str(data.get("message") or data.get("error")
                                 or data.get("_unparsed") or "")[:160]
                raise ReplyAgentError(f"Smartlead {method} {path} -> {status}"
                                      + (f": {detail}" if detail else ""))
            return data
        raise ReplyAgentError(f"Smartlead {method} {path} -> 429")

    def lead_id(self, email: str) -> str | None:
        from .smartlead import _lead_id_from_response
        return _lead_id_from_response(self._call("GET", "/leads/", params={"email": email}))

    def lead_categories(self, email: str) -> tuple[str | None, dict[str, int | None]]:
        """(lead id, {campaign id: lead_category_id}) from GET /leads/?email=
        (`lead_campaign_data[].lead_category_id`, verified live 2026-10-08)."""
        data = self._call("GET", "/leads/", params={"email": email})
        if not isinstance(data, dict) or not data.get("id"):
            return None, {}
        current = {}
        for row in data.get("lead_campaign_data") or []:
            if isinstance(row, dict) and row.get("campaign_id") is not None:
                value = row.get("lead_category_id")
                current[str(row["campaign_id"])] = int(value) if value not in (None, "") else None
        return str(data["id"]), current

    def set_category(self, campaign_id: str, lead_id: str, category_id: int) -> bool:
        """POST /campaigns/{cid}/leads/{lead_id}/category, never pausing the
        lead; 200 {"ok": true} (verified live 2026-10-08)."""
        if int(category_id) == 4:
            raise ReplyAgentError("category 4 (Do Not Contact) is never written by code")
        data = self._call("POST", f"/campaigns/{campaign_id}/leads/{lead_id}/category",
                          body={"category_id": int(category_id), "pause_lead": False})
        return bool(isinstance(data, dict) and data.get("ok"))

    def history(self, campaign_id: str, lead_id: str) -> list[dict]:
        data = self._call("GET", f"/campaigns/{campaign_id}/leads/{lead_id}/message-history")
        rows = data.get("history") if isinstance(data, dict) else data
        if isinstance(rows, dict):
            rows = rows.get("history") or rows.get("data")
        return [r for r in rows or [] if isinstance(r, dict)]

    def campaign_name(self, campaign_id: str) -> str | None:
        data = self._call("GET", f"/campaigns/{campaign_id}")
        return data.get("name") if isinstance(data, dict) else None

    def reply(self, campaign_id: str, body: dict):
        return self._call("POST", f"/campaigns/{campaign_id}/reply-email-thread", body=body)

    def add_lead(self, campaign_id: str, lead: dict) -> bool:
        """One lead, the body `smartlead.lead_body` builds (custom fields,
        duplicate refusal armed). True only when Smartlead says it landed."""
        from .smartlead import _add_lead_ok, lead_body
        return _add_lead_ok(self._call("POST", f"/campaigns/{campaign_id}/leads",
                                       body=lead_body(lead)))

    def ensure_active(self, campaign_id: str) -> str:
        """START the campaign unless it is already ACTIVE; returns the
        status seen first. (A referral campaign that ran out of leads
        reads COMPLETED and would hold a new lead.)"""
        data = self._call("GET", f"/campaigns/{campaign_id}")
        status = str((data or {}).get("status") or "").upper() if isinstance(data, dict) else ""
        if status != "ACTIVE":
            self._call("POST", f"/campaigns/{campaign_id}/status", body={"status": "START"})
        return status


class OpenRouter:
    def __init__(self, http: Http, api_key: str, model: str) -> None:
        self.http, self.api_key, self.model = http, api_key, model

    def request_body(self, messages: list[dict], schema: dict | None = None,
                     name: str = "reply_decision") -> dict:
        return {
            "model": self.model,
            "messages": messages,
            "response_format": {"type": "json_schema", "json_schema": {
                "name": name, "strict": True, "schema": schema or OUTPUT_SCHEMA}},
            "reasoning": {"effort": "high"},
            "max_tokens": MODEL_MAX_TOKENS,
            "usage": {"include": True},
        }

    def complete(self, messages: list[dict], schema: dict | None = None) -> tuple[dict, dict]:
        """The reply decision. `schema`: `MAGNET_OUTPUT_SCHEMA` in a lead
        magnet thread (its three extra fields parsed too); else today's."""
        content, usage = self._content(messages, schema or OUTPUT_SCHEMA, "reply_decision")
        return parse_output(content, magnet=schema is not None), usage

    def complete_json(self, messages: list[dict], schema: dict, name: str) -> tuple[dict, dict]:
        """Any structured-output call: the one JSON object, or an error."""
        content, usage = self._content(messages, schema, name)
        text = str(content).strip()
        start, end = text.find("{"), text.rfind("}")
        try:
            obj = json.loads(text[start:end + 1]) if start >= 0 and end > start else None
        except ValueError:
            obj = None
        if not isinstance(obj, dict):
            raise ReplyAgentError(f"model output for {name} was not one JSON object")
        return obj, usage

    def _content(self, messages: list[dict], schema: dict, name: str) -> tuple[str, dict]:
        if not self.api_key:
            raise ReplyAgentError("OPENROUTER_API_KEY is not set")
        try:
            status, data = self.http.call(
                "POST", OPENROUTER_URL, body=self.request_body(messages, schema, name),
                timeout=MODEL_TIMEOUT_S,
                headers={"Authorization": f"Bearer {self.api_key}", "X-Title": "gtm-hub fast reply"})
        except Exception as e:
            raise ReplyAgentError(f"model call failed ({type(e).__name__})") from None
        if not 200 <= status < 300 or not isinstance(data, dict) or data.get("error"):
            error = data.get("error") if isinstance(data, dict) else None
            message = (error.get("message") if isinstance(error, dict) else error) or ""
            raise ReplyAgentError(f"model call failed (http {status}"
                                  + (f": {str(message)[:120]}" if message else "") + ")")
        usage = usage_summary(data.get("usage") or {}, data.get("model") or self.model)
        choice = (data.get("choices") or [{}])[0] or {}
        content = (choice.get("message") or {}).get("content")
        if isinstance(content, list):
            content = "".join(p.get("text", "") for p in content if isinstance(p, dict))
        if not content:
            raise ReplyAgentError(f"model returned no answer "
                                  f"(finish_reason {choice.get('finish_reason')})")
        return content, usage


_TOKEN_CACHE: dict[str, dict] = {}


class SheetError(RuntimeError):
    """A short, safe reason (`invalid_grant`, `http 403`): never a token."""


class ReplySheet:
    """The reply log: values.append one row per reply, values.update I-L
    after a Send-button send. Off unless the sheet id, tab and all three
    OAuth values are set. The access token is cached per client id until a
    minute before it expires (a warm Lambda reuses it)."""

    def __init__(self, http: Http, config: Config) -> None:
        self.http, self.config = http, config

    @property
    def enabled(self) -> bool:
        c = self.config
        return bool(c.sheet_id and c.sheet_tab and c.gsheets_client_id
                    and c.gsheets_client_secret and c.gsheets_refresh_token)

    def _token(self) -> str:
        c = self.config
        cached = _TOKEN_CACHE.get(c.gsheets_client_id)
        if cached and cached["expires"] > time.time() + 60:
            return cached["token"]
        form = urllib.parse.urlencode({
            "grant_type": "refresh_token", "client_id": c.gsheets_client_id,
            "client_secret": c.gsheets_client_secret,
            "refresh_token": c.gsheets_refresh_token}).encode()
        request = urllib.request.Request(
            GOOGLE_TOKEN_URL, data=form, method="POST",
            headers={"Content-Type": "application/x-www-form-urlencoded", "User-Agent": USER_AGENT})
        try:
            status, raw = self.http.opener(request, 20)
            data = json.loads(raw or b"{}")
        except Exception as e:
            raise SheetError(f"token refresh unreachable ({type(e).__name__})") from None
        if not 200 <= status < 300 or not data.get("access_token"):
            raise SheetError(str(data.get("error") or f"token http {status}"))
        _TOKEN_CACHE[c.gsheets_client_id] = {
            "token": data["access_token"],
            "expires": time.time() + float(data.get("expires_in") or 3000)}
        return data["access_token"]

    def _range(self, cells: str, tab: str | None = None) -> str:
        tab = (tab or self.config.sheet_tab).replace("'", "''")
        return urllib.parse.quote(f"'{tab}'!{cells}", safe="")

    def _call(self, method: str, url: str, body: dict) -> dict:
        status, data = self.http.call(method, url, body=body, timeout=20,
                                      headers={"Authorization": f"Bearer {self._token()}"})
        if not 200 <= status < 300 or not isinstance(data, dict):
            error = (data.get("error") or {}) if isinstance(data, dict) else {}
            raise SheetError(f"sheets http {status}"
                             + (f" {error.get('status')}" if isinstance(error, dict)
                                and error.get("status") else ""))
        return data

    def append(self, row: list, tab: str | None = None) -> int | None:
        """Appends one A-O row (Status sent as null, which Sheets skips) and
        returns its row number from `updates.updatedRange`. `tab`: another
        tab of the same sheet (an e2e canary's row goes to `Dev tests`)."""
        values = list(row)
        values[STATUS_COLUMN] = None
        url = (f"{SHEETS_API}{self.config.sheet_id}/values/{self._range('A:O', tab)}:append"
               "?valueInputOption=RAW&insertDataOption=INSERT_ROWS")
        data = self._call("POST", url, {"values": [values]})
        found = re.search(r"![A-Z]+(\d+)", str((data.get("updates") or {}).get("updatedRange") or ""))
        return int(found.group(1)) if found else None

    def find_row(self, email: str, campaign: str) -> tuple[int, list] | None:
        """The lead's LAST row for this campaign (D = the email, any case;
        E = the campaign name when given): `(row number, its 15 cells as
        text)`, or None. One read of A:O (2026-10-09)."""
        url = f"{SHEETS_API}{self.config.sheet_id}/values/{self._range('A:O')}"
        data = self._call("GET", url, None)
        want, found = str(email or "").strip().lower(), None
        for n, row in enumerate(data.get("values") or [], start=1):
            cells = [str(c if c is not None else "") for c in row][:15]
            cells += [""] * (15 - len(cells))
            if n > 1 and cells[3].strip().lower() == want \
                    and (not campaign or cells[4].strip() == str(campaign).strip()):
                found = (n, cells)
        return found

    def update_how(self, row_number: int, how: str) -> None:
        """Column J (How) of one row only."""
        cells = f"J{int(row_number)}:J{int(row_number)}"
        url = f"{SHEETS_API}{self.config.sheet_id}/values/{self._range(cells)}?valueInputOption=RAW"
        self._call("PUT", url, {"range": f"'{self.config.sheet_tab}'!{cells}",
                                "majorDimension": "ROWS", "values": [[how]]})

    def update_cells(self, row_number: int, first: str, last: str, values: list) -> None:
        """Columns `first`..`last` of one row only (never N, Status)."""
        if first <= "N" <= last:
            raise SheetError("column N (Status) is Luka's")
        cells = f"{first}{int(row_number)}:{last}{int(row_number)}"
        url = f"{SHEETS_API}{self.config.sheet_id}/values/{self._range(cells)}?valueInputOption=RAW"
        self._call("PUT", url, {"range": f"'{self.config.sheet_tab}'!{cells}",
                                "majorDimension": "ROWS", "values": [list(values)]})

    def update_notes(self, row_number: int, notes: str) -> None:
        """Column O (Notes) of one row only."""
        cells = f"O{int(row_number)}:O{int(row_number)}"
        url = f"{SHEETS_API}{self.config.sheet_id}/values/{self._range(cells)}?valueInputOption=RAW"
        self._call("PUT", url, {"range": f"'{self.config.sheet_tab}'!{cells}",
                                "majorDimension": "ROWS", "values": [[notes]]})

    def update_sent(self, row_number: int, values: list) -> None:
        """Columns I-L of one row only: sent text, how, sent at, minutes."""
        cells = f"I{int(row_number)}:L{int(row_number)}"
        url = f"{SHEETS_API}{self.config.sheet_id}/values/{self._range(cells)}?valueInputOption=RAW"
        self._call("PUT", url, {"range": f"'{self.config.sheet_tab}'!{cells}",
                                "majorDimension": "ROWS", "values": [list(values)]})


def usage_summary(usage: dict, model: str) -> dict:
    prompt = int(usage.get("prompt_tokens") or 0)
    completion = int(usage.get("completion_tokens") or 0)
    details = usage.get("completion_tokens_details") or {}
    cost = usage.get("cost")
    if not isinstance(cost, (int, float)):
        cost = (prompt * PRICE_IN_PER_MTOK + completion * PRICE_OUT_PER_MTOK) / 1_000_000
    return {"model": model, "prompt_tokens": prompt, "completion_tokens": completion,
            "reasoning_tokens": int(details.get("reasoning_tokens") or 0),
            "cost_usd": round(float(cost), 5)}


def parse_output(content: str, *, magnet: bool = False) -> dict:
    """The one JSON object, validated; anything else is a ReplyAgentError.
    `magnet`: also `magnet_yes` (False unless exactly true),
    `magnet_promised_by` and `times_from` (a real YYYY-MM-DD, else None)."""
    text = str(content).strip()
    if text.startswith("```"):
        text = re.sub(r"^```[a-zA-Z]*\s*|\s*```$", "", text)
    start, end = text.find("{"), text.rfind("}")
    try:
        obj = json.loads(text[start:end + 1]) if start >= 0 and end > start else None
    except ValueError:
        obj = None
    if not isinstance(obj, dict):
        raise ReplyAgentError("model output was not one JSON object")
    intent = obj.get("intent")
    reply_text = obj.get("reply_text")
    if intent not in INTENTS or not isinstance(obj.get("auto_send_ok"), bool) \
            or not isinstance(reply_text, str) or not reply_text.strip():
        raise ReplyAgentError("model output failed the contract")
    follow = obj.get("follow_up_date")
    follow = follow if isinstance(follow, str) and re.fullmatch(r"\d{4}-\d{2}-\d{2}", follow) \
        else None
    out = {"intent": intent, "auto_send_ok": obj["auto_send_ok"],
           "reason": str(obj.get("reason") or "").strip()[:300],
           "reply_text": reply_text.strip(), "follow_up_date": follow,
           "offer_times": obj.get("offer_times") is True, "booking": _booking(obj.get("booking"))}
    if magnet:
        out.update(magnet_yes=obj.get("magnet_yes") is True,
                   magnet_promised_by=_iso_day(obj.get("magnet_promised_by")),
                   times_from=_iso_day(obj.get("times_from")))
    return out


def _booking(raw) -> dict:
    raw = raw if isinstance(raw, dict) else {}
    kind = raw.get("kind") if raw.get("kind") in BOOKING_KINDS else "none"
    return {"kind": kind, **{k: (str(raw[k]).strip() if isinstance(raw.get(k), str) and raw[k].strip()
                                 else None) for k in ("start_local", "tz", "day")}}


# ─────────────────────────────────────────────────────────────── calendar

_CLOCK = re.compile(r"(?i)\b(\d{1,2})(?::(\d{2}))?\s?(am|pm|a\.m\.|p\.m\.)(?![a-z])"
                    r"|\b(\d{1,2}):(\d{2})\b|\b(noon)\b")
_WEEKDAY_NUMBER = re.compile(
    r"(?i)\b(mon|tue|tues|wed|thu|thur|thurs|fri|sat|sun)(day|sday|nesday|rsday|urday)?\b"
    r"[^.\n?!]{0,20}?\b\d{1,2}\b|\b(tomorrow|today|tonight)\b[^.\n?!]{0,20}?\b\d{1,2}\b")


def names_a_time(text: str) -> bool:
    """Deterministic backstop for 'they proposed or accepted a time'."""
    return bool(_CLOCK.search(text or "") or _WEEKDAY_NUMBER.search(text or ""))


def booking_label(start: datetime, tz: str) -> str:
    """'Mon Oct 12, 9:30am ET', plus their own zone when they named one:
    'Mon Oct 12, 9:30am ET (8:30am CT)'."""
    label = cal_mod.when_label(start)
    if tz != cal_mod.TZ and tz in cal_mod.ZONE_LABELS:
        label += f" ({cal_mod.when_label(start, tz).split(', ', 1)[1]})"
    return label


def category_for(intent: str | None, booking_kind: str | None, booked: bool,
                 reply_class: dict | None) -> int | None:
    """The Smartlead category for one reply (Luka, 2026-10-08): the model's
    reading when it ran, else Jev's. Meeting Request only when Cal.com
    accepted a booking (that is when Attio says "Meeting booked"); a time
    they named that we did not book is Interested. An objection Jev reads
    as not interested is Not Interested; never Do Not Contact."""
    jev = reply_class or {}
    jev_type = str(jev.get("type") or "")
    try:
        sure = float(jev.get("confidence") or 0) >= events_mod.JEV_MIN_CONFIDENCE
    except (TypeError, ValueError):
        sure = False
    if booked:
        return 2
    if booking_kind and booking_kind != "none":
        return 1
    if intent == "objection" and jev_type in ("not_interested", "unsubscribe") and sure:
        return 3
    if intent in INTENT_CATEGORY:
        return INTENT_CATEGORY[intent]
    return JEV_CATEGORY.get(jev_type) if sure else None


# ─────────────────────────────────────────────────────────────── prompt

def build_messages(*, pack: list[tuple[str, str]], assets: dict, lane: str | None,
                   asset: tuple[str | None, str], campaign_name: str | None, lead: dict,
                   thread: list[dict], reply_text: str, reply_class: dict | None,
                   now: datetime, availability: str = "", tour_video: str = "",
                   instructions: str = "", extra: str = "", companies=None) -> list[dict]:
    system = ["# Context pack"]
    for name, text in pack:
        system.append(f"## {name}\n\n{text}")
    if not lane:
        system.append("## playbook\n\nNo lane could be read from the campaign name. "
                      "Every reply is a draft: set auto_send_ok false.")
    system.append("## assets.json\n\n" + json.dumps(assets, indent=2, sort_keys=True))
    system.append("# Instructions\n\n" + (instructions or INSTRUCTIONS))

    key, value = asset
    lines = [
        f"Today: {now.strftime('%A %Y-%m-%d %H:%M')} UTC ({_display_time(now)} US Eastern)",
        f"Lane: {lane or 'unknown'}",
        f"Campaign: {campaign_name or 'unknown'}",
        *([company_line(companies)] if company_line(companies) else []),
        f"Next-step asset: {key or 'none'} = {value or '(empty: write no link, auto_send_ok false)'}",
        "AVAILABILITY_BLOCK (code appends this after your lines when offer_times is true; "
        "never repeat it, never write times or the link yourself):",
        availability or "(none: this lane has no calendar)",
        f"Tour video (sales only, only when they asked for it): {tour_video or 'none'}",
        f"Info page (only when they ask who Luka is, what this is, or for more info): "
        f"{lane_info_link(lane, assets) or 'none'}",
        "Named links (each only for the lead question this lane's playbook pairs it with, "
        "copied exactly):",
        *([f"- {k}: {v}" for k, v in lane_links(lane, assets)] or ["(none)"]),
        "",
        "## The lead (CRM record)",
        # `magnet_ref` is the agent's own lookup, never CRM data for the model.
        "```json", json.dumps({k: v for k, v in (lead or {}).items() if k != "magnet_ref"},
                              indent=2, default=str)[:12000], "```",
        "",
        "## The email thread so far, oldest first",
    ]
    if not thread:
        lines.append("(no earlier emails could be read)")
    for i, msg in enumerate(thread, 1):
        who = "Luka -> them" if msg["who"] == "us" else "them -> Luka"
        subject = f' · subject "{msg["subject"]}"' if msg.get("subject") else ""
        lines += [f"### {i} · {who} · {msg.get('time') or 'unknown time'}{subject}",
                  msg.get("text") or "(empty)", ""]
    lines += ["## The reply to answer now", reply_text or "(no text)"]
    label = events_mod._reply_label(reply_class)
    if label:
        lines.append(f"(reply classifier {label})")
    if extra:
        lines += ["", extra]
    lines += ["", "Return the JSON object."]
    return [{"role": "system", "content": "\n\n".join(system)},
            {"role": "user", "content": "\n".join(lines)}]


# ──────────────────────────────────────────────────────────────── CRM

def _entry_value(entry: dict):
    for key in ("value", "full_name", "domain", "email_address", "original_phone_number",
                "target_record_id"):
        if entry.get(key) not in (None, ""):
            return entry[key]
    option = entry.get("option") or entry.get("status") or {}
    if isinstance(option, dict) and option.get("title"):
        return option["title"]
    location = [entry.get(k) for k in ("locality", "region", "country_code") if entry.get(k)]
    return ", ".join(location) if location else None


_CRM_SKIP = frozenset({"created_at", "created_by", "record_id", "strongest_connection_user",
                       "strongest_connection_strength", "team", "logo_url", "avatar_url"})


def flatten_record(record: dict | None) -> dict:
    """Every attribute with a value, as `{slug: value}` (lists for multi
    values), long strings capped. The model gets everything, research notes
    included, without this module naming fields."""
    out: dict = {}
    for slug, entries in ((record or {}).get("values") or {}).items():
        if slug in _CRM_SKIP or not entries:
            continue
        values = [v for v in (_entry_value(e) for e in entries if isinstance(e, dict))
                  if v not in (None, "")]
        values = [v[:1500] if isinstance(v, str) else v for v in values]
        if values:
            out[slug] = values[0] if len(values) == 1 else values
    return out


def attio_crm(ev: dict, attio=None) -> dict:
    """Prod: read-only Attio reads by the ids the hand-off carries.
    `Attio(dry_run=True)`, so even a mistake here cannot write. `attio` is
    the test seam."""
    if attio is None:
        from .attio import Attio
        attio = Attio(dry_run=True)
    out: dict = {"source": "attio"}
    raw: dict = {}
    for label, obj, rid in (("person", "people", ev.get("person_id")),
                            ("company", "companies", ev.get("company_id")),
                            ("enrollment", "campaign_enrollments", ev.get("enrollment_id"))):
        if rid:
            record = attio.by_ids(obj, [rid]).get(rid)
            if record:
                out[label] = flatten_record(record)
                raw[label] = record
    ref = crm_magnet_ref(ev, raw, attio)
    if ref:
        out["magnet_ref"] = ref
    return out


def fixture_crm(ev: dict) -> dict:
    lead = dev_fixtures.lookup(ev.get("lead_email"))
    if not lead:
        return {"source": "dev_fixture", "missing": True}
    ref = fixture_magnet_ref(ev, lead)
    return {"source": "dev_fixture", **lead, **({"magnet_ref": ref} if ref else {})}


# ──────────────────────────────────────────────────────────────── stores
#
# Concurrency (2026-10-09). Two replies a minute apart run as two Lambda
# invocations on the same thread state. Every write is conditional: a key
# this store read as missing is created only if still missing (S3
# IfNoneMatch='*'), a key it read is replaced only if unchanged since
# (IfMatch=<etag>). A lost write re-reads, re-applies our change
# (`merge_state`) and tries again (`put_state`, the one write path).

STATE_RETRIES = 3          # re-read + re-apply after a lost conditional write
SEND_CLAIM_TTL_S = 600     # a `sending` claim older than this is a crashed turn's
CLAIM_LISTS = ("processed_message_ids",)   # an id we add that is already there = a duplicate


class StateConflict(RuntimeError):
    """A conditional write lost to another invocation and was not re-applied:
    `STATE_RETRIES` re-tries all lost, or a create whose key another
    invocation created first (the caller joins theirs)."""

    def __init__(self, key: str, value=None, reason: str = "") -> None:
        super().__init__(f"{reason or 'conflict'} ({key})")
        self.key, self.value, self.reason = key, value, reason


class ClaimTaken(StateConflict):
    """Another invocation claimed it first: the same message id, a draft's
    Send, or the thread's next auto-send."""


def _json_copy(value):
    return json.loads(json.dumps(value, default=str))


def _etag(value) -> str:
    return '"' + hashlib.md5(json.dumps(value, sort_keys=True, default=str).encode()).hexdigest() + '"'


def merge_state(base, ours, theirs):
    """Our change (`base` -> `ours`) re-applied on top of `theirs`, what
    another invocation wrote meanwhile. Dicts merge per key (one we did not
    touch keeps theirs, one we deleted goes); lists keep theirs plus what
    we added, minus what we removed; integers add our delta (two sends are
    two sends); any other value we changed is ours. An id we add to a
    `CLAIM_LISTS` list that theirs already has raises `ClaimTaken`."""
    if ours == base:
        return theirs
    if isinstance(ours, dict) and isinstance(theirs, dict):
        base = base if isinstance(base, dict) else {}
        out = {k: v for k, v in theirs.items() if not (k in base and k not in ours)}
        for k, v in ours.items():
            if k in base and base[k] == v:
                continue
            if k in CLAIM_LISTS and isinstance(v, list) and isinstance(theirs.get(k), list):
                old = base.get(k) if isinstance(base.get(k), list) else []
                taken = [x for x in v if x not in old and x in theirs[k]]
                if taken:
                    raise ClaimTaken(k, None, f"{taken[0]} already claimed")
            out[k] = merge_state(base.get(k), v, theirs[k]) if k in theirs else v
        return out
    if isinstance(ours, list) and isinstance(theirs, list):
        old = base if isinstance(base, list) else []
        removed = [x for x in old if x not in ours]
        return [x for x in theirs if x not in removed] + \
            [x for x in ours if x not in old and x not in theirs]
    if all(isinstance(x, int) and not isinstance(x, bool) for x in (base, ours, theirs)):
        return theirs + (ours - base)
    return ours


def _assign_in_place(target: dict, source: dict) -> None:
    """`target` becomes `source`, keeping its nested dicts and lists (the
    caller may hold one, e.g. `objection = state["objection"]`)."""
    for k in [k for k in target if k not in source]:
        del target[k]
    for k, v in source.items():
        cur = target.get(k)
        if isinstance(cur, dict) and isinstance(v, dict):
            _assign_in_place(cur, v)
        elif isinstance(cur, list) and isinstance(v, list):
            cur[:] = v
        else:
            target[k] = v


def put_state(store, key: str, value: dict, check=None) -> None:
    """The one write path (every `store.put` comes here). A key the store
    never read (a new draft id) is written plainly. Otherwise the write is
    conditional; when it loses: a create raises `StateConflict` at once
    (their document is not ours to merge into); an update re-reads, asks
    `check(base, theirs)` (claims: a reason refuses with `ClaimTaken`),
    re-applies our change with `merge_state` and tries again, at most
    `STATE_RETRIES` times, then raises `StateConflict`. On success `value`
    is updated in place to what was written. A store without `_write` (a
    plain fake) or with conditional writes off just writes."""
    if not hasattr(store, "_write"):
        store.put(key, value)
        return
    seen = store._seen.get(key)
    if seen is None or not store.conditional:
        etag = store._write(key, value)
        store._seen[key] = (_json_copy(value), etag)
        return
    base, etag = seen
    ours = _json_copy(value)
    attempt = ours
    for tries in range(STATE_RETRIES + 1):
        try:
            new_etag = store._write(key, attempt, if_match=etag, if_none_match=etag is None)
        except StateConflict:
            if tries == STATE_RETRIES:
                raise StateConflict(key, value, f"lost {STATE_RETRIES + 1} writes in a row") from None
            theirs, etag = store._read(key)
            if theirs is not None and base is None:
                raise StateConflict(key, value, "created by another invocation") from None
            reason = check(base, theirs or {}) if check else None
            if reason:
                raise ClaimTaken(key, value, reason) from None
            try:
                attempt = ours if theirs is None else merge_state(base, ours, theirs)
            except ClaimTaken as e:
                raise ClaimTaken(key, value, e.reason) from None
            if attempt == theirs:
                # Our change is already there (or there was none): nothing to write.
                store._seen[key] = (_json_copy(theirs), etag)
                _assign_in_place(value, _json_copy(theirs))
                return
            continue
        store._seen[key] = (_json_copy(attempt), new_etag)
        if attempt is not ours:
            _assign_in_place(value, _json_copy(attempt))
        return


class ConditionalStore:
    """`get`/`put`/`list` of small JSON documents with conditional writes.
    A subclass gives `_read(key) -> (value, etag)` ((None, None) when
    missing), `_write(key, value, if_match=, if_none_match=) -> etag`
    (raises `StateConflict` when the condition fails) and `list(prefix)`.
    `_seen` is what this store last read or wrote per key: one store per
    invocation (`reply_handler` builds one per call)."""

    conditional = True

    def __init__(self) -> None:
        self._seen: dict[str, tuple] = {}

    def get(self, key: str) -> dict | None:
        value, etag = self._read(key)
        self._seen[key] = (_json_copy(value), etag) if value is not None else (None, None)
        return value

    def put(self, key: str, value: dict) -> None:
        put_state(self, key, value)


class MemoryStore(ConditionalStore):
    """In-memory store with S3's conditional-write rules (an ETag per
    version), for the selftest and local runs. `races[key]` lists writes
    "another invocation" lands just before one of ours to that key: the
    first `fn(data, ours)` edits `data` directly and is used up, unless it
    returns False (not this write, wait for a later one)."""

    def __init__(self) -> None:
        super().__init__()
        self.data: dict[str, dict] = {}
        self.texts: dict[str, str] = {}   # raw text bodies (`get_text`: the outreach copy YAML)
        self.fail_reads = False
        self.races: dict[str, list] = {}

    def get_text(self, key: str) -> str | None:
        """The raw text body, None for a missing key (S3Store's contract)."""
        if self.fail_reads:
            raise RuntimeError("store unreachable")
        return self.texts.get(key)

    def _read(self, key: str) -> tuple:
        if self.fail_reads:
            raise RuntimeError("store unreachable")
        value = self.data.get(key)
        return (_json_copy(value), _etag(value)) if value is not None else (None, None)

    def _write(self, key: str, value: dict, *, if_match: str | None = None,
               if_none_match: bool = False) -> str:
        hooks = self.races.get(key)
        if hooks and hooks[0](self.data, value) is not False:
            hooks.pop(0)
        current = self.data.get(key)
        if (if_none_match and current is not None) or (
                if_match and (current is None or _etag(current) != if_match)):
            raise StateConflict(key, value, "precondition failed")
        self.data[key] = _json_copy(value)
        return _etag(self.data[key])

    def list(self, prefix: str) -> list[str]:
        return sorted(k for k in self.data if k.startswith(prefix))


# ───────────────────────────────────────── lead magnets (Luka, 2026-10-25)
#
# A sales lead in a hook x magnet campaign (`sales/Leasing/L4/.../magnet`,
# or a referral made from such a thread) got email 1 with one hook line and
# one lead magnet line from the Outreach Copy sheet. Their reply is answered
# from that magnet's Reply context and the hook's Reply notes (the exported
# YAML in S3, read fresh every 5 minutes, `magnet_context.load`):
#
# - the pair: the enrollment's hook_id / magnet_id / config_version, else the
#   person's send_vars when `_campaign` is this campaign (the RAW Attio
#   records: `flatten_record` caps values at 1500 chars), cached on the thread
#   as `magnet_ref`;
# - a clean magnet yes (intent yes, magnet_yes, registered THIS turn) auto-sends
#   "on it" plus call times from `times_from` (the Reply context's rule, read
#   by the model; no timing rule lives in code) 3 minutes after their reply,
#   inside the existing scheduled-send notice; the thread `magnet` record and
#   the Attio "Magnet needed" entry are made first;
# - everything else (a question, a yes plus a question, a hook reaction, any
#   doubt, a repeat yes) is a draft for Luka (Send, Edit);
# - the parent card names the pair (Hook and Magnet sections, `parent_blocks`).
#
# No new Slack message of any kind (Luka, 2026-10-26). MAGNET_REPLY=off turns
# all of this off; a magnet campaign is then draft only. The new modules
# (magnet_context, magnet_list, sales_send) are imported lazily here, and any
# failure gives a draft-only turn (`magnet_config_failed`).

MAGNET_TOKEN = "magnet"
DEV_TESTS_TAB = "Dev tests"
MAGNET_NO_REF_NOTE = "magnet campaign: no hook/magnet id found"
MAGNET_OFF_NOTE = "magnet replies are off (MAGNET_REPLY=off): draft only"
MAGNET_CONFIG_NOTE = "magnet copy unreadable (magnet_config_failed): draft only"
MAGNET_NOT_YES_NOTE = "yes without magnet_yes: check what they said yes to"
MAGNET_ONLY_YES_NOTE = "magnet thread: only a clean magnet yes auto-sends"
_ASSET_TOKEN = re.compile(r"(?i)\[asset\s*\d+\]")
_ON_IT = re.compile(r"(?i)\bon it\b")
_ATTACHED = re.compile(r"(?i)\battach(?:ed|ment|ing)?\b")
_ISO_DAY = re.compile(r"\d{4}-\d{2}-\d{2}")
# sales_send.E2E_ADDRESS_RE (CONTEXT §3.1), used only when sales_send can't be imported.
_E2E_ADDRESS = re.compile(r"^[a-z.]+\+e2e-[a-z0-9-]{1,48}@(naironapp|naironteam|naironworks|getnairon)\.com$")

MAGNET_OUTPUT_SCHEMA = {
    **OUTPUT_SCHEMA,
    "properties": {
        **OUTPUT_SCHEMA["properties"],
        "magnet_yes": {"type": "boolean"},
        "magnet_promised_by": {"anyOf": [{"type": "string"}, {"type": "null"}]},
        "times_from": {"anyOf": [{"type": "string"}, {"type": "null"}]},
    },
    "required": list(OUTPUT_SCHEMA["required"]) + ["magnet_yes", "magnet_promised_by", "times_from"],
}
# The three extra fields, described where the schema lives. What a yes means,
# what to promise and when calls may start all come from the Reply context.
MAGNET_FIELDS = (
    "LEAD MAGNET FIELDS (this thread only):\n"
    "- magnet_yes: true when they accept the lead magnet email 1 offered, even with a question; "
    "else false.\n"
    "- magnet_promised_by: the date your lines promise the magnet by (YYYY-MM-DD), else null. "
    "Never after the Deliver by date.\n"
    "- times_from: the earliest day call times may start (YYYY-MM-DD), read from the Reply context; "
    "when it names no rule, today's date. Code builds the times from it and appends them after "
    "your lines.")
MAGNET_AVAILABILITY = ("(lead magnet thread: code builds the times from your times_from and appends "
                       "them after your lines; never write times or the link)")

# Test seam: {"magnet_context": module, "magnet_list": ..., "chase": ..., "sales_send": ...}.
MAGNET_MODULES: dict = {}


def _magnet_mod(name: str):
    """A lead-magnet module, imported only when a magnet turn needs it."""
    if name in MAGNET_MODULES:
        return MAGNET_MODULES[name]
    if name == "chase":
        return chase_mod
    import importlib
    return importlib.import_module(f".{name}", __package__)


def _iso_day(value) -> str | None:
    """'YYYY-MM-DD' when `value` is a real date written that way, else None."""
    text = str(value or "").strip()
    if not _ISO_DAY.fullmatch(text):
        return None
    try:
        date.fromisoformat(text)
    except ValueError:
        return None
    return text


def _day_str(value) -> str | None:
    """A date, a datetime or a 'YYYY-MM-DD...' string as 'YYYY-MM-DD'."""
    if isinstance(value, datetime):
        return value.date().isoformat()
    if isinstance(value, date):
        return value.isoformat()
    return _iso_day(str(value or "")[:10])


def is_magnet_campaign(name: str | None) -> bool:
    """`sales_send.is_magnet_campaign`: the raw last `/` token is "magnet"."""
    try:
        return bool(_magnet_mod("sales_send").is_magnet_campaign(name))
    except Exception:
        return str(name or "").rsplit("/", 1)[-1].lower() == MAGNET_TOKEN


def is_e2e(email: str | None) -> bool:
    """`sales_send.is_e2e`: one of our own `+e2e-` test addresses."""
    try:
        return bool(_magnet_mod("sales_send").is_e2e(email))
    except Exception:
        return bool(_E2E_ADDRESS.match(str(email or "").strip().lower()))


def _clean_ref(ref) -> dict | None:
    """`{hook_id, magnet_id, config_version, source}`, or None without both ids."""
    if not isinstance(ref, dict):
        return None
    hook, magnet = str(ref.get("hook_id") or "").strip(), str(ref.get("magnet_id") or "").strip()
    if not (hook and magnet):
        return None
    return {"hook_id": hook, "magnet_id": magnet,
            "config_version": str(ref.get("config_version") or "").strip() or None,
            "source": str(ref.get("source") or "").strip() or None}


def crm_magnet_ref(ev: dict, raw: dict, attio) -> dict | None:
    """The lead's hook and magnet from the RAW Attio records
    (`magnet_context.ref_from_records`): the enrollment first, else the
    person's send_vars for this campaign. A sales lane only. A replay has no
    enrollment id: the person's enrollment in this campaign is looked up.
    Never raises."""
    campaign = ev.get("campaign_name")
    if lane_of(campaign) != "sales":
        return None
    try:
        enrollment = raw.get("enrollment")
        if enrollment is None and ev.get("person_id") and ev.get("campaign_id"):
            from .attio import Attio
            for row in attio.referencing("campaign_enrollments", "person", [ev["person_id"]]):
                if str(Attio.value(row, "smartlead_campaign_id") or "") == str(ev["campaign_id"]):
                    enrollment = row
                    break
        return _clean_ref(_magnet_mod("magnet_context").ref_from_records(
            raw.get("person"), enrollment, campaign))
    except Exception:
        return None


def fixture_magnet_ref(ev: dict, lead: dict) -> dict | None:
    """Dev: the same from the fixture lead (`magnet_context.ref_from_fixture`)."""
    if lane_of(ev.get("campaign_name")) != "sales":
        return None
    try:
        return _clean_ref(_magnet_mod("magnet_context").ref_from_fixture(lead, ev.get("campaign_name")))
    except Exception:
        return None


def magnet_link(link: str, day: str) -> str:
    """The sales calendar opened on `day` (Cal.com's own date query)."""
    return f"{link}{'&' if '?' in link else '?'}month={day[:7]}&date={day}"


def _without_hospitable(block_text: str) -> str:
    return "\n\n".join(p for p in str(block_text or "").split("\n\n")
                       if p.strip() != cal_mod.HOSPITABLE_LINE)


def magnet_block(days: list[dict], link: str) -> str:
    """The availability block of a magnet thread: today's renderer, with the
    date-floored link and without the "whenever works best" line."""
    return _without_hospitable(cal_mod.block(days, link))


def offered_block(offered: dict) -> str:
    """The block an `offered` record put in front of them (Send and Edit
    look for it): a magnet thread's carries `times_from`."""
    text = cal_mod.block_text([str(d.get("label") or "") for d in offered.get("days") or []],
                              str(offered.get("link") or ""))
    return _without_hospitable(text) if offered.get("times_from") else text


def magnet_status_line(rec: dict | None) -> str:
    """The block's "Magnet status" for the model."""
    if not rec:
        return "no yes yet"
    status = str(rec.get("status") or "needed")
    if status == "delivered":
        return f"already delivered on {str(rec.get('delivered_at') or '')[:10]}: never promise it again"
    if status == "cancelled":
        return f"cancelled ({rec.get('cancel_reason') or 'no reason'})"
    return (f"already {status}: they said yes on {str(rec.get('yes_at') or '')[:10]}, "
            f"deliver by {rec.get('deliver_by')}")


def magnet_repeat_note(rec: dict) -> str:
    """The draft note for a yes when the magnet is already registered."""
    note = f"magnet already {rec.get('status') or 'needed'} (deliver by {rec.get('deliver_by')})"
    if rec.get("status") == "delivered" and rec.get("delivered_at"):
        note += f" · delivered {str(rec['delivered_at'])[:10]}"
    return note


def _magnet_record(state: dict | None) -> dict | None:
    rec = (state or {}).get("magnet")
    return rec if isinstance(rec, dict) and rec.get("id") else None


class LeadMagnets:
    """The magnet half of `Agent` (its own section so it stays readable)."""

    def _magnet_turn(self) -> dict:
        """This turn's lookups (`_row` is reset at the start of every turn)."""
        return self._row.setdefault("_magnet", {})

    def _magnet_cfg(self) -> tuple:
        """(OutreachCopy | None, error) for this turn, through
        `magnet_context.load` (its own 5-minute cache, a stale copy on a
        failed refresh)."""
        cache = self._magnet_turn()
        if "cfg" not in cache:
            key = f"{self.config.prefix}{self.config.outreach_copy_key}"
            try:
                cfg, error = _magnet_mod("magnet_context").load(self.store, key)
            except Exception as e:
                cfg, error = None, f"load {type(e).__name__}"
            if cfg is not None and error:
                self.log(kind="magnet_config", key=key, warning=str(error)[:120])
            cache["cfg"] = (cfg, error)
        return cache["cfg"]

    def _magnet_ref(self, ev: dict, state: dict | None, lead: dict | None, campaign: str | None,
                    campaign_id=None) -> dict | None:
        """The lead's hook and magnet: this turn's CRM read (the enrollment
        ids, else send_vars), else the thread's cached `magnet_ref` for the
        same campaign (source "thread"). Logged once per turn."""
        email = str(ev.get("lead_email") or (state or {}).get("lead_email") or "").strip().lower()
        key = ("ref", email, campaign or "")
        cache = self._magnet_turn()
        if key in cache:
            return cache[key]
        cid = str(campaign_id or ev.get("campaign_id") or (state or {}).get("campaign_id") or "")
        ref = _clean_ref((lead or {}).get("magnet_ref") if isinstance(lead, dict) else None)
        if ref is None:
            cached = _clean_ref((state or {}).get("magnet_ref"))
            if cached and (not cid or str(((state or {}).get("magnet_ref") or {}).get("campaign_id") or "") == cid):
                ref = {**cached, "source": "thread"}
        if ref:
            self.log(kind="magnet_ref", lead=email, campaign=cid or None, source=ref.get("source"),
                     hook=ref["hook_id"], magnet=ref["magnet_id"], config=ref.get("config_version"))
        cache[key] = ref
        return ref

    def _remember_magnet_ref(self, state: dict | None, ref: dict | None, campaign_id) -> None:
        """The CRM's answer cached on the thread state (saved with its next
        write); a cache hit is never written back."""
        if not (ref and state is not None and state.get("lead_email")) or ref.get("source") == "thread":
            return
        keep = {k: ref.get(k) for k in ("hook_id", "magnet_id", "config_version", "source")}
        old = state.get("magnet_ref") or {}
        cid = str(campaign_id or state.get("campaign_id") or "")
        if {k: old.get(k) for k in keep} != keep or str(old.get("campaign_id") or "") != cid:
            state["magnet_ref"] = {**keep, "campaign_id": cid, "at": _iso(self.now())}

    def _magnet_lead(self, ev: dict, state: dict, lead: dict | None) -> bool:
        """A magnet thread (a ref, or a magnet campaign): no pointer ask."""
        if not self.config.magnet_reply:
            return False
        campaign = ev.get("campaign_name") or (state or {}).get("campaign_name")
        if lane_of(campaign) != "sales":
            return False
        if is_magnet_campaign(campaign):
            return True
        try:
            return bool(self._magnet_ref(ev, state, lead, campaign,
                                         ev.get("campaign_id") or (state or {}).get("campaign_id")))
        except Exception:
            return False

    def _magnet_card_pair(self, ev: dict, lead: dict | None) -> dict | None:
        """The parent card's Hook and Magnet (`parent_blocks`): ids from the
        ref, names from the config; an unreadable config gives the ids alone.
        Never raises."""
        campaign = ev.get("campaign_name")
        if not self.config.magnet_reply or lane_of(campaign) != "sales":
            return None
        try:
            ref = self._magnet_ref(ev, None, lead, campaign, ev.get("campaign_id"))
        except Exception:
            return None
        if not ref:
            return None
        pair = {"hook_id": ref["hook_id"], "magnet_id": ref["magnet_id"], "ref": ref}
        try:
            cfg, _ = self._magnet_cfg()
            hook = cfg.hook(ref["hook_id"]) if cfg is not None else None
            magnet = cfg.magnet(ref["magnet_id"]) if cfg is not None else None
            pair.update(hook_name=getattr(hook, "name", None), magnet_name=getattr(magnet, "name", None))
        except Exception:
            pass
        return pair

    def _magnet_dates_for(self, moment: datetime) -> tuple[str, str]:
        """(draft_due, deliver_by) for a yes at `moment` (`chase.magnet_dates`
        of its US Eastern day). Raises when there are none."""
        got = _magnet_mod("chase").magnet_dates(_et(moment).date())
        due, by = (got.get("draft_due"), got.get("deliver_by")) if isinstance(got, dict) else got
        due, by = _day_str(due), _day_str(by)
        if not (due and by):
            raise ReplyAgentError("no magnet dates")
        return due, by

    def _magnet_context(self, ev: dict, state: dict, lead: dict | None, ctx: dict) -> dict | None:
        """This turn's magnet context, or None for any turn that is not a
        magnet thread. `active`: the magnet reply (block, schema, links);
        inactive: a draft-only turn with its `notes`. Never raises."""
        if ctx.get("lane") != "sales":
            return None
        campaign = ctx.get("campaign_name")
        email = str(ev.get("lead_email") or (state or {}).get("lead_email") or "").strip().lower()
        key = ("ctx", email, campaign or "")
        cache = self._magnet_turn()
        if key not in cache:
            try:
                cache[key] = self._build_magnet_context(ev, state, lead, ctx, email)
            except Exception as e:
                self.log(kind="magnet_config_failed", lead=email, error=f"unexpected {type(e).__name__}")
                cache[key] = {"active": False, "notes": [MAGNET_CONFIG_NOTE]}
        return cache[key]

    def _build_magnet_context(self, ev: dict, state: dict, lead: dict | None, ctx: dict,
                              email: str) -> dict | None:
        campaign, cid = ctx.get("campaign_name"), ctx.get("campaign_id")
        magnet_campaign = is_magnet_campaign(campaign)
        if not self.config.magnet_reply and not magnet_campaign:
            return None
        ref = self._magnet_ref(ev, state, lead, campaign, cid)
        if not ref:
            if not magnet_campaign:
                return None
            # Always on, whatever the switch says (F16.7).
            self.log(kind="magnet_ref_failed", lead=email, campaign=cid)
            return {"active": False, "notes": [MAGNET_NO_REF_NOTE]}
        if not self.config.magnet_reply:
            self.log(kind="magnet_off", lead=email, campaign=cid)
            return {"active": False, "notes": [MAGNET_OFF_NOTE]}
        self._remember_magnet_ref(state, ref, cid)
        cfg, error = self._magnet_cfg()
        if cfg is None:
            self.log(kind="magnet_config_failed", lead=email, error=str(error)[:120])
            return {"active": False, "ref": ref, "notes": [MAGNET_CONFIG_NOTE]}
        magnet, hook = cfg.magnet(ref["magnet_id"]), cfg.hook(ref["hook_id"])
        if magnet is None or hook is None:
            self.log(kind="magnet_config_failed", lead=email, error="unknown id",
                     hook=ref["hook_id"], magnet=ref["magnet_id"], config=getattr(cfg, "version", None))
            return {"active": False, "ref": ref, "notes": [
                f"hook {ref['hook_id']} or magnet {ref['magnet_id']} is not in outreach copy "
                f"{getattr(cfg, 'version', '?')}: draft only"]}
        rec = _magnet_record(state)
        moment = ctx.get("reply_moment") or _parse_time(ev.get("reply_time")) or self.now()
        if rec:
            due = rec.get("draft_due")
            shown = (str(rec.get("delivered_at") or "")[:10] if rec.get("status") == "delivered"
                     else rec.get("deliver_by"))
        else:
            try:
                due, shown = self._magnet_dates_for(moment)
            except Exception as e:
                self.log(kind="magnet_config_failed", lead=email, error=f"dates {type(e).__name__}")
                return {"active": False, "ref": ref, "notes": [MAGNET_CONFIG_NOTE]}
        assets = getattr(cfg, "assets", None) or {}
        named = [assets[a] for a in (getattr(magnet, "assets", None) or ()) if a in assets]
        mc = _magnet_mod("magnet_context")
        # `assets`: the copy's whole asset map (id -> Asset); the block names
        # the ones the Reply context does, each `[asset N]` filled in.
        block = mc.block(ref, magnet, hook, level=pointer_mod.replier_level(lead, ev) or "unknown",
                         deliver_by=shown, status_line=magnet_status_line(rec), assets=assets)
        notes = []
        if not str(getattr(magnet, "reply_context", "") or "").strip():
            notes.append(f"magnet {magnet.id} has no Reply context: draft only")
        if _ASSET_TOKEN.search(str(block)):
            notes.append("an [asset N] token is left in the magnet block: draft only")
        sales = cal_mod.lane_link(self.config.assets, "sales")
        links = {sales} | {str(getattr(a, "link", "") or "").strip() for a in named}
        return {"active": True, "ref": ref, "cfg": cfg, "magnet": magnet, "hook": hook, "record": rec,
                "draft_due": due, "deliver_by": shown, "moment": moment, "block": str(block),
                "extra": str(getattr(mc, "MAGNET_EXTRA", "") or ""), "notes": notes,
                "links": {link for link in links if link.startswith("http")}}

    def _magnet_draft_notes(self, ev: dict, state: dict, ctx: dict | None) -> list[str]:
        """The notes that keep a turn outside the magnet reply a draft: a
        magnet campaign with no ids, an unreadable copy, the switch off, and a
        magnet thread answered the old way (a wrong person)."""
        if not ctx:
            return []
        email = str(ev.get("lead_email") or (state or {}).get("lead_email") or "").strip().lower()
        mag = self._magnet_turn().get(("ctx", email, ctx.get("campaign_name") or ""))
        if not mag:
            return []
        return list(mag.get("notes") or []) + ([MAGNET_ONLY_YES_NOTE] if mag.get("active") else [])

    def _magnet_assets(self) -> dict:
        """What the model sees of assets.json in a magnet thread: the sales
        calendar only (no tour video, no info page, no named page links). Its
        other links are the assets the Reply context names, in the block."""
        sales = ((self.config.assets or {}).get("calendars") or {}).get("sales")
        assets: dict = {"calendars": {"sales": sales}} if isinstance(sales, dict) else {}
        link = cal_mod.lane_link(self.config.assets, "sales")
        if link and not (isinstance(sales, dict) and sales.get("link")):
            assets["sales_booking_link"] = link
        return assets

    def _floored_days(self, cal: dict, now: datetime, lead_tz: str, floor: date) -> list[dict]:
        """`Cal.days(..., not_before=)`: nothing before `floor` (nor before
        now + 20 h); a day before it never shows, whatever the calendar says."""
        client = cal_mod.Cal(self.http)
        try:
            days = client.days(cal, now, lead_tz=lead_tz, not_before=floor)
        except TypeError:
            # A cal.py without `not_before` (before RA-4a merges): today's
            # window, cut at the floor below.
            days = client.days(cal, now, lead_tz=lead_tz)
        return [d for d in days if str(d.get("date") or "") >= floor.isoformat()]

    def _magnet_availability(self, email: str, lead_tz: str, floor: date | None) -> dict:
        """The sales calendar's block for a magnet thread: from `floor` on,
        the link dated to it, no "whenever works best" line. No floor: today's
        block (the turn is a draft then)."""
        if floor is None:
            return self.availability("sales", email, lead_tz=lead_tz)
        cal = cal_mod.lane_calendar(self.config.assets, "sales")
        base = cal_mod.lane_link(self.config.assets, "sales")
        link = magnet_link(base, floor.isoformat()) if base else ""
        days: list[dict] = []
        if cal:
            try:
                days = self._floored_days(cal, self.now(), lead_tz, floor)
            except Exception as e:
                self.log(kind="calendar", lead=email, ok=False,
                         error=str(e)[:120] if isinstance(e, cal_mod.CalError) else type(e).__name__)
        block = magnet_block(days, link) if link else ""
        offered = cal_mod.offered_record(days, cal, link, lane="sales", at=self.now(),
                                         lead_tz=lead_tz) if link else None
        if offered is not None:
            offered["times_from"] = floor.isoformat()
        return {"cal": cal, "link": link, "days": days, "block": block, "offered": offered}

    @staticmethod
    def _named_day(booking: dict) -> date | None:
        """The US Eastern day of the time (or day) they named."""
        if booking.get("kind") == "offered_day_no_time":
            return date.fromisoformat(booking["day"]) if _iso_day(booking.get("day")) else None
        start = cal_mod.to_utc(booking.get("start_local"), booking.get("tz") or cal_mod.TZ)
        return cal_mod.to_local(start).date() if start else None

    def _magnet_answer(self, ev: dict, state: dict, lead: dict | None, name: str, *, extra: str,
                       ctx: dict | None, pointer_ask: str) -> tuple[dict | None, dict | None]:
        """(turn, ctx). The magnet reply for an active magnet thread, else
        (None, ctx): `_answer` goes on as before with the thread read here
        (the same read, in the same place). A wrong person keeps today's
        pointer path, as a draft."""
        try:
            ctx = ctx or self._gather(ev, state)
        except ReplyAgentError as e:
            return self._fail(state, str(e)), None
        except Exception as e:
            return self._fail(state, f"unexpected {type(e).__name__}"), None
        mag = self._magnet_context(ev, state, lead, ctx)
        if not mag or not mag.get("active") or pointer_ask == "wrong_person":
            return None, ctx
        return self._magnet_reply(ev, state, lead, name, ctx, mag, extra), ctx

    def _magnet_reply(self, ev: dict, state: dict, lead: dict | None, name: str, ctx: dict,
                      mag: dict, extra: str) -> dict:
        first = _first_name(name)
        email = state["lead_email"]
        magnet, hook = mag["magnet"], mag["hook"]
        ctx["lead_tz"] = cal_mod.lead_zone(lead)
        assets = self._magnet_assets()
        try:
            messages = build_messages(
                pack=load_pack(self.config.context_dir, "sales"), assets=assets, lane="sales",
                asset=lane_asset("sales", assets), campaign_name=ctx["campaign_name"], lead=lead or {},
                thread=ctx["thread"], reply_text=ctx["reply_text"], reply_class=ev.get("reply_class"),
                now=self.now(), availability=MAGNET_AVAILABILITY, tour_video="",
                extra="\n\n".join(p for p in (extra, mag["block"], mag["extra"] or MAGNET_FIELDS,
                                              ctx.get("writer_note")) if p),
                companies=turn_companies(ev, state, lead))
            out, usage = self.model.complete(messages, schema=MAGNET_OUTPUT_SCHEMA)
            self._row["company_names"] = turn_companies(ev, state, lead)
            short_names(out, self._row["company_names"])
        except ReplyAgentError as e:
            return self._fail(state, str(e))
        except Exception as e:
            return self._fail(state, f"unexpected {type(e).__name__}")

        if ctx.get("lead_id") and not state.get("lead_id"):
            state["lead_id"] = str(ctx["lead_id"])
        self._row.update(campaign=ctx["campaign_name"], lane="sales", intent=out["intent"],
                         reply_text=ctx["reply_text"], reply_moment=ctx.get("reply_moment"),
                         follow_up=out["follow_up_date"])
        kind = out["booking"]["kind"]
        floor_text = out.get("times_from")
        floor = date.fromisoformat(floor_text) if floor_text else None
        if floor is not None and floor < _et(self.now()).date():
            floor = None
        mnotes = list(mag["notes"])
        rec, registered = mag.get("record"), False
        if rec and (out["intent"] == "yes" or out["magnet_yes"]):
            # A repeat yes never gets a second "on it"; its dates never move (F16.18).
            mnotes.append(magnet_repeat_note(rec))
            if rec.get("status") == "delivered" and _ON_IT.search(out["reply_text"]):
                mnotes.append('says "on it" after the magnet was delivered')
        elif out["magnet_yes"]:
            registered, why = self._register_magnet(ev, state, ctx, mag, floor)
            if registered:
                rec = state["magnet"]
            else:
                mnotes.append(f"magnet not registered ({why}): draft only")
        elif out["intent"] == "yes":
            mnotes.append(MAGNET_NOT_YES_NOTE)
        if out["intent"] in AUTO_INTENTS and not mnotes and (not registered or out["intent"] != "yes"):
            # A clean magnet yes is intent yes; a magnet yes with intent
            # "later" still registers, as a draft.
            mnotes.append(MAGNET_ONLY_YES_NOTE)
        deadline = (rec or {}).get("deliver_by") or mag.get("deliver_by")
        promised = out.get("magnet_promised_by")
        if promised and deadline and promised > deadline:
            mnotes.append(f"promises the magnet by {promised}, after the deliver-by date {deadline}: draft only")
        mine = strip_signoff(out["reply_text"])
        if _ATTACHED.search(mine):
            mnotes.append('says "attached": a magnet is a link, never an attachment')
        if registered and _URL.search(mine):
            mnotes.append("a link in the model's own lines on a magnet yes")
        offer = out["offer_times"]
        avail = self._magnet_availability(email, ctx["lead_tz"], floor)
        if offer and floor is None:
            mnotes.append("times_from missing, unparseable or past: the times are not floored, check them")
        elif offer and not avail["days"]:
            mnotes.append(f"no open call times on or after {floor_text}")
        base = {"intent": out["intent"], "model_auto_send_ok": out["auto_send_ok"], "lane": "sales",
                "usage": usage, "follow_up_date": out["follow_up_date"], "offer_times": offer,
                "days_offered": len(avail["days"]), "booking_kind": kind, "lead_tz": ctx["lead_tz"],
                "magnet_id": str(magnet.id), "hook_id": str(hook.id), "magnet_yes": out["magnet_yes"],
                "magnet_registered": registered, "magnet_floor": floor.isoformat() if floor else None}
        if (self.config.autobook and avail["cal"] and kind in AUTOBOOK_KINDS and not ev.get("force_draft")
                and not ctx.get("pointer") and registered and not mnotes and floor is not None):
            named = self._named_day(out["booking"])
            if named is not None and named >= floor:
                # A time on or after times_from may book as today (F16.13).
                turn = self._autobook_route(ev, state, ctx, out, avail, base, first, name)
                if turn is not None:
                    self._log_magnet_yes(email, out, magnet, hook, registered, turn, floor)
                    return turn
            else:
                mnotes.append(f"they named a time before the magnet's call date {floor_text}: needs Luka")

        text = compose(out["reply_text"], avail["block"] if offer and avail["link"] else "")
        notes = list(ctx["guard_notes"])
        if _CLOCK.search(mine):
            notes.append("a time in the model's own lines")
        if kind == "their_calendar_link":
            notes.append("they sent their calendar link: needs Luka")
        elif kind == "cancel_or_reschedule":
            notes.append("cancel or reschedule: needs Luka")
        elif kind != "none" or names_a_time(ctx["reply_text"]):
            notes.append("booking a time needs Luka")
        if is_question_only(ev):
            notes.insert(0, "question: needs your call")
        elif not ev.get("is_positive"):
            notes.insert(0, "not a positive reply: needs your call")
        notes += mnotes
        links = set(mag["links"]) | ({avail["link"]} if avail["link"] else set())
        reasons = self.gate(out, lane="sales", asset_value=cal_mod.lane_link(self.config.assets, "sales"),
                            state=state, allowed_links=links, notes=notes, text=text)
        dates = (f"magnet {magnet.id} · draft due {rec.get('draft_due')} · deliver by {rec.get('deliver_by')}"
                 if registered else "")
        turn = self._deliver(ev, state, ctx, text=text, intent=out["intent"], reason=out["reason"],
                             reasons=reasons, base=base, first=first, name=name,
                             follow_up=out["follow_up_date"],
                             offered=avail["offered"] if offer and avail["link"] else None,
                             row_notes=(f"magnet {magnet.id} yes · {dates.split(' · ', 1)[1]}"
                                        if registered else ""),
                             send_note=dates)
        self._log_magnet_yes(email, out, magnet, hook, registered, turn, floor)
        return turn

    def _log_magnet_yes(self, email: str, out: dict, magnet, hook, registered: bool, turn: dict,
                        floor: date | None) -> None:
        if out.get("magnet_yes"):
            self.log(kind="magnet_yes", lead=email, magnet=str(magnet.id), hook=str(hook.id),
                     registered=registered, decision=turn.get("decision"),
                     floor=floor.isoformat() if floor else None)

    def _register_magnet(self, ev: dict, state: dict, ctx: dict, mag: dict,
                         floor: date | None) -> tuple[bool, str]:
        """A magnet yes, registered THIS turn: the thread's `magnet` record
        (dates from the reply's own time, so a replay keeps the 5-day clock)
        and the Attio Magnet needed entry. (ok, why not)."""
        email = state["lead_email"]
        magnet, hook, ref, cfg = mag["magnet"], mag["hook"], mag["ref"], mag["cfg"]
        moment = mag["moment"]
        try:
            due, by = self._magnet_dates_for(moment)
        except Exception as e:
            self.log(kind="magnet_register_failed", lead=email, magnet=str(magnet.id),
                     error=f"dates {type(e).__name__}")
            return False, "no magnet dates"
        rec = {"id": str(magnet.id), "name": magnet.name, "hook_id": str(hook.id), "hook_name": hook.name,
               "config_version": getattr(cfg, "version", None) or ref.get("config_version"),
               "source": ref.get("source"), "yes_at": _iso(moment),
               "yes_message_id": (ev.get("smartlead") or {}).get("message_id"),
               "draft_due": due, "deliver_by": by, "times_from": floor.isoformat() if floor else None,
               "status": "needed", "draft_id": None, "drafted_at": None, "delivered_at": None,
               "delivered_via": None, "delivered_by": None, "cancelled_at": None, "cancel_reason": None}
        state["magnet"] = rec
        state.setdefault("magnets_done", [])
        self.store.put(self.thread_key(email), state)
        ok, why = self._magnet_list_sync(ev, state, rec, ctx, ref=ref, magnet=magnet, hook=hook)
        if not ok:
            self.log(kind="magnet_register_failed", lead=email, magnet=rec["id"], error=why)
            return False, why
        return True, ""

    def _magnet_list_sync(self, ev: dict, state: dict, rec: dict, ctx: dict, *, ref: dict,
                          magnet, hook) -> tuple[bool, str]:
        """The person on Attio's Magnet needed list (`magnet_list.sync`).
        Dev has no Attio: skipped. Never raises."""
        email = state["lead_email"]
        if self.config.dev_fixtures:
            self.log(kind="magnet_list", lead=email, magnet=rec["id"], result="skipped: no Attio")
            return True, ""
        person = ev.get("person_id")
        if not person:
            self.log(kind="magnet_list_failed", lead=email, magnet=rec["id"], error="no Attio person id")
            return False, "no Attio person id"
        try:
            ml = _magnet_mod("magnet_list")
            values = ml.entry_values(
                ref, magnet, hook,
                said_yes_at=rec["yes_at"], draft_due=rec["draft_due"], deliver_by=rec["deliver_by"],
                campaign=state.get("campaign_name") or ctx.get("campaign_name"),
                slack_thread=slack_thread_link(state.get("channel"), state.get("thread_ts")))
            attio = self._attio_factory() if self._attio_factory else None
            if attio is None:
                from .attio import Attio
                attio = Attio(dry_run=False)
            result = ml.sync(attio, person_id=person, values=values)
        except Exception as e:
            why = str(e)[:120] if isinstance(e, (ReplyAgentError, RuntimeError)) else type(e).__name__
            self.log(kind="magnet_list_failed", lead=email, magnet=rec["id"], error=why)
            return False, f"Magnet needed list: {why}"
        self.log(kind="magnet_list", lead=email, magnet=rec["id"], result=str(result))
        return True, ""

    def _magnet_objection_extra(self, ev: dict, state: dict, ctx: dict, extra: str) -> str:
        """The objection call's extra in a magnet thread: plus the block (the
        hook's Reply notes answer "who are you?", "not our listing")."""
        if ctx.get("lane") != "sales" or not self.config.magnet_reply:
            return extra
        try:
            mag = self._magnet_context(ev, state, self._safe_crm(ev), ctx)
        except Exception:
            return extra
        if mag and mag.get("active"):
            return "\n\n".join(p for p in (extra, mag["block"]) if p)
        return extra

    def _magnet_booking_note(self, state: dict, booking: dict) -> str:
        """Inside the existing booking card: a call booked before the
        magnet's call date."""
        rec = _magnet_record(state)
        floor = _iso_day((rec or {}).get("times_from"))
        start = _parse_time(booking.get("start"))
        if not (self.config.magnet_reply and floor and start) or booking.get("status") == "Cancelled":
            return ""
        day = cal_mod.to_local(start).date().isoformat()
        return f" · booked before the magnet's call date {floor}" if day < floor else ""

    def _referral_magnet_ref(self, rec: dict) -> dict | None:
        """X's hook and magnet for Y's referral enrollment (F16.10): the
        referral record's own, else X's thread cache. Never raises."""
        ref = _clean_ref(rec.get("magnet_ref"))
        if ref is None and rec.get("x_email"):
            try:
                ref = _clean_ref((self.store.get(self.thread_key(str(rec["x_email"]))) or {}).get("magnet_ref"))
            except Exception:
                ref = None
        return {k: ref[k] for k in ("hook_id", "magnet_id", "config_version")} if ref else None

    def outreach_copy_probe(self) -> dict:
        """The reply Lambda's own read of the exported copy (read-only, kind
        `outreach_copy`): ok, the key, the version it loaded."""
        key = f"{self.config.prefix}{self.config.outreach_copy_key}"
        try:
            cfg, error = _magnet_mod("magnet_context").load(self.store, key)
        except Exception as e:
            return {"ok": False, "key": key, "error": type(e).__name__}
        if cfg is None:
            return {"ok": False, "key": key, "error": str(error or "no copy")}
        try:
            pairs = [p.key for p in cfg.live_pairs()]
            missing = sorted(str(m.id) for m in (getattr(cfg, "magnets", None) or {}).values()
                             if str(getattr(m, "status", "")).lower() == "live"
                             and str(getattr(m, "approach", "sales")).lower() == "sales"
                             and not str(getattr(m, "reply_context", "") or "").strip())
        except Exception as e:
            return {"ok": False, "key": key, "version": getattr(cfg, "version", None),
                    "error": type(e).__name__}
        out = {"ok": True, "key": key, "version": cfg.version, "live_pairs": pairs,
               "live_magnets_missing_reply_context": missing}
        if error:
            out["warning"] = str(error)
        return out


# ──────────────────────────────────────────────────────────────── agent

class Agent(LeadMagnets):
    def __init__(self, config: Config, store, *, opener=None, crm=None, now=None,
                 sleep=time.sleep, log=None) -> None:
        self.config = config
        self.store = store
        http = Http(opener or _default_opener, sleep=sleep)
        self.http = http
        self.slack = Slack(http, config.slack_token, log=lambda **f: self.log(**f))
        self.smartlead = Smartlead(http, config.smartlead_key)
        self.model = OpenRouter(http, config.openrouter_key, config.model)
        self.sheet = ReplySheet(http, config)
        self._row: dict = {}
        self.crm = crm or (fixture_crm if config.dev_fixtures else attio_crm)
        self.now = now or _now
        self._log = log or (lambda line: print(line, flush=True))
        self._apify = None          # tools/finder's ApifyClient, built on first use
        self._attio_factory = None  # test seam: the Attio writer for banking
        self._attio_read_factory = None  # test seam: read-only Attio for X's company

    @classmethod
    def from_env(cls, store, **kwargs) -> "Agent":
        return cls(Config.from_env(), store, **kwargs)

    # keys ---------------------------------------------------------------

    def thread_key(self, email: str) -> str:
        return f"{self.config.prefix}reply-threads/{urllib.parse.quote(email.lower(), safe='')}.json"

    def draft_key(self, draft_id: str) -> str:
        return f"{self.config.prefix}reply-drafts/{draft_id}.json"

    def log(self, **fields) -> None:
        self._log("fastreply " + json.dumps(fields, default=str, sort_keys=True))

    # replies --------------------------------------------------------------

    def handle_reply(self, ev: dict) -> dict:
        if ev.get("redraft"):
            # `replay --objection --redraft`: its own path (no row, no category).
            return self.handle_redraft(ev)
        started = time.monotonic()
        email = str(ev.get("lead_email") or "").strip().lower()
        self._row = {}
        try:
            result = self._handle_reply(ev, email)
        except ClaimTaken:
            # Another invocation claimed this message id first (2026-10-09).
            result = {"ok": True, "action": "duplicate"}
        except StateConflict as e:
            result = {"ok": False, "action": "state_conflict", "error": e.reason}
            self._conflict_warning(e, ev)
        except Exception as e:
            result = {"ok": False, "action": "crashed", "error": type(e).__name__}
            # In the lead's thread when there is one (failure-alerts, 2026-10-09).
            self.crash_alert(email, self.crash_reason(e, {"kind": "reply", "event": ev}),
                             lead_name=ev.get("lead_name"))
        if self._row.get("human_reread"):
            # A person, not a machine (`_human_reread`): every hook below reads it so.
            ev = {**ev, "is_auto_reply": False}
        if result.get("action") not in ("duplicate", "no_email", "state_unreadable", "empty_reply") \
                and not self._row.get("referral_checked"):
            notes = self._maybe_referral(ev, email)
            if notes:
                self._row["referral_notes"] = notes
                result["referrals"] = list(self._row.get("referrals") or [])
            if result.get("action") == "quiet" and not self._row.get("referrals"):
                # An automated notice pointing only to a shared mailbox or a
                # phone (Luka, 2026-10-09): already quiet; its row says so.
                found = self._generic_referral(ev, email)
                if found:
                    self._ignore_generic(ev, email, found)
                    result["referral_ignored"] = found
        if result.get("action") not in ("duplicate", "no_email", "state_unreadable", "empty_reply"):
            category = self._maybe_category(ev, email, result)
            if category:
                result["category"] = category
        if result.get("action") not in ("duplicate", "no_email") and not ev.get("replay"):
            # A replay's reply already has its row (Luka filled Oct 6-7 by hand).
            result["sheet_row"] = self._log_row(ev, email, result)
            self._remember_row(email, result)
            self._link_referral_rows(result.get("sheet_row"))
        elif ev.get("replay") and result.get("draft_id") and not ev.get("opt_out_cleared"):
            # No row of its own: the draft points at the lead's existing row,
            # so Send fills I-L there (Greg's and John's rows, 2026-10-09).
            result["sheet_row"] = self._link_replay_row(ev, email, result)
        # The chase (2026-10-09): any human reply resets it to touch 0.
        self._chase_on_reply(ev, email, result)
        self._lead_lists_reply(ev, email, result)
        self._call_prep(ev, email, result)
        self.log(kind="reply", lead=email, person=ev.get("person_id"),
                 campaign=ev.get("campaign_id"), positive=ev.get("is_positive"),
                 auto_reply=ev.get("is_auto_reply"),
                 seconds=round(time.monotonic() - started, 2), **result)
        return result

    def _handle_reply(self, ev: dict, email: str) -> dict:
        if not email:
            return {"ok": False, "action": "no_email"}
        key = message_key(ev)
        try:
            state = self.store.get(self.thread_key(email))
        except Exception as e:
            reason = f"couldn't read the thread state ({type(e).__name__})"
            self._orphan_failure(ev, reason)
            return {"ok": False, "action": "state_unreadable"}
        if state and key in (state.get("processed_message_ids") or []):
            return {"ok": True, "action": "duplicate"}
        if state and ev.get("opt_out_cleared") and state.get("kind") == UNSUB_KIND:
            state = None  # "Not an opt-out" on a card with no thread: answered from scratch
        if state:
            self._row["thread"] = slack_thread_link(state.get("channel"), state.get("thread_ts"))

        if is_empty_reply(ev):
            # Nothing to read (Naresha Wallace, 2026-10-08): an auto-reply.
            # No thread, no Slack, no model, no category; the sheet row only.
            self._row.update(type="empty reply", how="no reply needed",
                             name=ev.get("lead_name") or email, company=ev.get("company_name"))
            if state:
                state["processed_message_ids"] = ((state.get("processed_message_ids") or [])
                                                  + [key])[-PROCESSED_IDS_KEPT:]
                self.store.put(self.thread_key(email), state)
            return {"ok": True, "action": "empty_reply"}
        ev = self._human_reread(ev, email)
        if not ev.get("is_auto_reply") and events_mod.is_challenge_response(ev.get("reply_raw")
                                                                            or ev.get("reply_text")):
            # A spam filter's "verify you are human" the hand-off read as a person
            # (J Ryan Harvey, 2026-10-15: a Sendio notice drafted and left pending
            # 4 days): a machine, quiet, never answered.
            ev = {**ev, "is_auto_reply": True, "is_positive": False, "needs_reply": False, "is_question": False}
        stop = self._opt_out_check(ev, email, key, state)
        if stop is not None:
            return stop
        routed: dict = {}
        extra = ""
        if state is None and not needs_reply(ev):
            if not human_no_thread(ev):
                return {"ok": True, "action": "quiet"}
            hint = ""
            if referral_candidate(ev, email):
                # A "talk to my colleague <address>" is the referral path's
                # first; no card (no usable address, another domain, a
                # personal lane, referrals off) falls back to the normal
                # flow, never silent (2026-10-09). A shared mailbox or a
                # phone only, naming no one, is ignored (Luka, 2026-10-09).
                outcome, hint = self._referral_first(ev, email)
                if outcome == "card":
                    return {"ok": True, "action": "quiet",
                            "referrals": list(self._row.get("referrals") or [])}
                if outcome == "ignored":
                    return {"ok": True, "action": "referral_ignored",
                            "referral_ignored": list(self._row.get("referral_ignored") or [])}
            if self._row.get("wrong_person"):
                # "You have me confused" (Jaazyel Benzant, 2026-10-09): the
                # normal thread, a DRAFT asking who handles it.
                ev = {**ev, "needs_reply": True, "is_question": False}
                extra = wrong_person_extra(self._original_lane(ev))
                routed = {"wrong_person": True}
            else:
                turn = self._objection_turn(ev, email, key, extra=hint)
                if turn.get("action") != "question":
                    return turn
                # A question ("who are you?", Bill Sisson 2026-10-09) is positive:
                # the normal reply flow, the 🚨 header, a draft only.
                ev = {**ev, "is_positive": True, "is_question": True, "needs_reply": True}
                routed = {"objection_read": "question", "objection_usage": turn.get("usage")}
        if ev.get("replay"):
            # A replay carries no Attio ids: found by email, so its times are in
            # the lead's zone (Tonya Tiedemann, 2026-10-15: LA live, NY on the replay).
            ev = self._with_crm_ids(ev)
        lead = self._safe_crm(ev)
        name = ev.get("lead_name") or (lead or {}).get("name") or email
        their_text = their_words(ev, html_to_text(ev.get("reply_raw") or ev.get("reply_text")))
        self._row.update(name=name, company=ev.get("company_name")
                         or ((lead or {}).get("company") or {}).get("name"))
        if state is None:
            pair = self._magnet_card_pair(ev, lead)
            blocks = parent_blocks(ev, lead, their_text, magnet_pair=pair)
            title = f"{parent_title(ev)} from {name}"
            try:
                ts = self.slack.post(self.config.channel, title,
                                     _with_status(blocks, "drafting…", ev.get("campaign_name")))
            except ReplyAgentError as e:
                # Never silent (review 2026-10-09): one more try, top-level.
                self._orphan_failure(ev, f"couldn't open its Slack thread ({str(e)[:80]})")
                return {"ok": False, "action": "slack_failed", "error": str(e)}
            state = {"channel": self.config.channel, "thread_ts": ts,
                     "campaign_id": ev.get("campaign_id"), "campaign_name": ev.get("campaign_name"),
                     "lead_email": email, "lead_name": name, "title": title,
                     "company_name": ev.get("company_name"),
                     "auto_sends": 0, "manual_sends": 0,
                     "processed_message_ids": [key], "parent_blocks": blocks,
                     "opened_at": _iso(self.now()), "last_reply_at": _iso(self.now())}
            self._remember_magnet_ref(state, (pair or {}).get("ref"), ev.get("campaign_id"))
            try:
                self.store.put(self.thread_key(email), state)
            except StateConflict:
                return self._join_thread(ev, email, state)
            self._row["thread"] = slack_thread_link(state["channel"], ts)
            action = "thread_opened"
        else:
            state["processed_message_ids"] = ((state.get("processed_message_ids") or [])
                                              + [key])[-PROCESSED_IDS_KEPT:]
            if not ev.get("is_auto_reply"):
                # With the claim (review 2026-10-09): a failed post below
                # still holds the chase and refuses Send on older drafts.
                state["last_reply_at"] = _iso(self.now())
            self.store.put(self.thread_key(email), state)
            fallback, blocks = their_reply_blocks(name, their_text, ev.get("reply_class"),
                                                  bool(ev.get("is_auto_reply")))
            try:
                self.slack.post(state["channel"], fallback, blocks, thread_ts=state["thread_ts"])
            except ReplyAgentError as e:
                if not ev.get("is_auto_reply"):
                    self._orphan_failure(ev, f"couldn't post their reply in its thread ({str(e)[:80]})")
                return {"ok": False, "action": "slack_failed", "error": str(e)}
            if ev.get("is_auto_reply"):
                return {"ok": True, "action": "posted_auto_reply"}
            objection = state.get("objection") if state.get("kind") == "objection" else None
            if objection is not None:
                phrase = "" if ev.get("is_positive") or needs_reply(ev) else \
                    timing_answer(their_text, _et(self.now()).date())
                if phrase:
                    # "Q1", "try me in the spring": they answered our question,
                    # a LATER (2026-10-09), never the second-no stop.
                    objection["timing_answer_at"] = _iso(self.now())
                    self.store.put(self.thread_key(email), state)
                    extra = TIMING_ANSWER_EXTRA.format(phrase=phrase)
                    routed["timing_answer"] = phrase
                elif not ev.get("is_positive") and not needs_reply(ev):
                    # One objection reply per thread, ever: a second no is a stop.
                    objection.update(closed_at=_iso(self.now()), closed_reason="no again")
                    # An unsent soft-no draft can never go out now (review 2026-10-09).
                    self._supersede_open(state, keep=None, header=REPLACED_BY_REPLY)
                    self.store.put(self.thread_key(email), state)
                    self._set_status(state, "they said no again: hard stop")
                    self._row.update(type="hard no (second no)", how="no reply needed",
                                     notes="consider DNC", category_override=3)
                    return {"ok": True, "action": "objection_closed"}
                if objection.get("sent_at") and not objection.get("re_engaged_at"):
                    objection["re_engaged_at"] = _iso(self.now())
                    self.store.put(self.thread_key(email), state)
                    self._row["notes_extra"] = "re-engaged after objection reply"
                    self._note_row(objection.get("sheet_row"), objection.get("sheet_notes"),
                                   "re-engaged")
            action = "posted_in_thread"
            self._set_status(state, "drafting…")
        if not extra and (wrong_person_words(their_text) or jev_wrong_person(ev)) and str(
                (ev.get("reply_class") or {}).get("type")) not in ("interested", "meeting_request"):
            # In a thread, or a replay: the same wrong-person draft (2026-10-09).
            extra = wrong_person_extra(lane_of(state.get("campaign_name")) or self._original_lane(ev))
            routed["wrong_person"] = True
        if routed.get("wrong_person"):
            self._row.update(type=WRONG_PERSON_TYPE, category_override=7)
        answer = self._answer(ev, state, lead, name, extra=extra,
                              pointer_ask=self._pointer_ask(ev, state, lead, routed))
        if answer.get("decision") == "failed" and state.get("open_drafts"):
            # Their reply is unanswered ("couldn't draft"): an older draft
            # (a chase touch, an earlier answer) ignores it, so it goes
            # (review 2026-10-09).
            self._supersede_open(state, keep=None, header=REPLACED_BY_REPLY)
            self.store.put(self.thread_key(email), state)
        return {"ok": True, "action": action, **routed, **answer}

    def _log_row(self, ev: dict, email: str, result: dict) -> int | None:
        """Append this reply's row; store the row number on its draft. Never
        raises and never blocks the reply."""
        if not self.sheet.enabled:
            return None
        try:
            row = self.sheet_row(ev, email, result)
            if is_e2e(email):
                # An e2e canary (2026-10-26): its own tab, and never linked
                # to a draft, so no later write can land on the main tab.
                self.sheet.append(row, tab=DEV_TESTS_TAB)
                return None
            row_number = self.sheet.append(row)
        except Exception as e:
            self.log(kind="sheet_failed", lead=email,
                     error=str(e) if isinstance(e, SheetError) else type(e).__name__)
            return None
        if row_number and result.get("draft_id"):
            try:
                draft = self.store.get(self.draft_key(result["draft_id"]))
                if draft:
                    # Notes too: a redraft appends to them (`_redraft_thread_row`).
                    draft.update(sheet_row=row_number, sheet_notes=row[-1] or "")
                    self.store.put(self.draft_key(result["draft_id"]), draft)
            except Exception as e:
                self.log(kind="sheet_failed", lead=email, error=f"draft row link {type(e).__name__}")
        return row_number

    def sheet_row(self, ev: dict, email: str, result: dict) -> list:
        """The A-O row for one reply (Status, N, is left to Luka)."""
        r = self._row
        moment = r.get("reply_moment") or _parse_time(ev.get("reply_time"))
        their = their_words(ev, r.get("reply_text")
                            or html_to_text(ev.get("reply_raw") or ev.get("reply_text")))
        campaign = r.get("campaign") or ev.get("campaign_name") or ""
        decision, action = result.get("decision"), result.get("action")
        if decision == "failed" or not result.get("ok", True):
            how = "failed: " + str(result.get("error") or action or "unknown")[:80]
        elif r.get("how"):
            how = r["how"]
        else:
            how = "no reply needed"
        kind = r.get("type") or r.get("intent") or JEV_TYPE_LABELS.get(
            str((ev.get("reply_class") or {}).get("type")), "other")
        sent_at = r.get("sent_at")
        minutes = minutes_to_reply(moment, sent_at)
        notes = [n for n in (r.get("notes"), f"follow up {r['follow_up']}"
                             if r.get("follow_up") else "", r.get("notes_extra")) if n] \
            + list(r.get("referral_notes") or [])
        row = [_sheet_time(moment), r.get("name") or ev.get("lead_name") or "",
               r.get("company") or ev.get("company_name") or "", email, campaign,
               r.get("lane") or lane_of(campaign) or "", their[:SHEET_REPLY_CHARS], kind,
               r.get("ours") or "", how, _sheet_time(sent_at), minutes, r.get("thread") or "",
               None, " · ".join(notes)]
        return row

    def _remember_row(self, email: str, result: dict) -> None:
        """The sheet row of a reply that promised a follow-up, or of an
        objection, onto the thread state (its Notes are updated later)."""
        row = result.get("sheet_row")
        if not row:
            return
        try:
            state = self.store.get(self.thread_key(email))
        except Exception:
            return
        if not state:
            return
        changed = False
        follow = state.get("follow_up") or {}
        if follow and not follow.get("sheet_row") and result.get("follow_up_date") == follow.get("date"):
            follow.update(sheet_row=row, sheet_notes=self.sheet_notes_text())
            changed = True
        objection = state.get("objection") or {}
        if result.get("action") == "objection_opened" and objection and not objection.get("sheet_row"):
            objection.update(sheet_row=row, sheet_notes=self.sheet_notes_text())
            changed = True
        if changed:
            self.store.put(self.thread_key(email), state)

    def _existing_row(self, email: str, campaign: str | None) -> tuple[int | None, str]:
        """The lead's existing sheet row for a replay or a redraft (neither
        adds one), by email and campaign: `(row number, its Notes)`. Only a
        row not yet answered (Our response empty or a "DRAFT: "), so a Send
        never writes over an answer already logged. Never raises."""
        if not (self.sheet.enabled and email):
            return None, ""
        try:
            found = self.sheet.find_row(email, campaign or "")
        except Exception as e:
            self.log(kind="sheet_failed", lead=email,
                     error=f"row lookup {str(e) if isinstance(e, SheetError) else type(e).__name__}")
            return None, ""
        if not found or (found[1][8].strip() and not found[1][8].startswith("DRAFT: ")):
            return None, ""
        return found[0], found[1][14]

    def _link_replay_row(self, ev: dict, email: str, result: dict) -> int | None:
        """A replay's draft (and its objection, for the re-engaged note)
        gets the lead's existing row. Never raises."""
        try:
            state = self.store.get(self.thread_key(email)) or {}
        except Exception:
            state = {}
        row, notes = self._existing_row(email, ev.get("campaign_name") or state.get("campaign_name"))
        if not row:
            return None
        try:
            draft = self.store.get(self.draft_key(result["draft_id"]))
            if draft and not draft.get("sheet_row"):
                draft.update(sheet_row=row, sheet_notes=notes)
                self.store.put(self.draft_key(result["draft_id"]), draft)
            objection = state.get("objection") or {}
            if objection.get("draft_id") == result["draft_id"] and not objection.get("sheet_row"):
                objection.update(sheet_row=row, sheet_notes=notes)
                self.store.put(self.thread_key(email), state)
        except Exception as e:
            self.log(kind="sheet_failed", lead=email, error=f"draft row link {type(e).__name__}")
        return row

    # Attio lead lists (lead_lists.py, Luka 2026-10-09) ---------------------

    def _lead_lists(self, state: dict | None, email: str, **extra) -> dict | None:
        """`lead_lists.sync_lead` for this lead when `config.lead_lists` is
        on. Never raises, never blocks a reply or a send."""
        if not (self.config.lead_lists and email and state):
            return None
        from . import lead_lists
        return lead_lists.sync_lead(state, email=email, attio=getattr(self, "lead_lists_attio", None),
                                    now=self.now(), extra=extra, log=self.log)

    def _lead_lists_reply(self, ev: dict, email: str, result: dict) -> None:
        """A human reply's turn has decided (intent, draft or auto-send, a
        booking): replied_leads, and interested_leads for yes / later /
        question; their words and time; touch back to 0."""
        if (not self.config.lead_lists or ev.get("is_auto_reply") or is_empty_reply(ev)
                or result.get("action") in ("duplicate", "no_email", "state_unreadable", "empty_reply",
                                            "referral_ignored")):
            # A generic-inbox referral writes nothing to Attio (Luka, 2026-10-09).
            return
        from . import lead_lists
        try:
            state = self.store.get(self.thread_key(email))
        except Exception:
            state = None
        state = state or {"lead_email": email, "lead_name": ev.get("lead_name"),
                          "campaign_id": ev.get("campaign_id")}
        if not state.get("campaign_name"):
            # The hand-off may lack it; the turn read it from Smartlead.
            state = {**state, "campaign_name": self._row.get("campaign") or ev.get("campaign_name")}
        moment = self._row.get("reply_moment") or _parse_time(ev.get("reply_time")) or self.now()
        their = their_words(ev, self._row.get("reply_text")
                            or html_to_text(ev.get("reply_raw") or ev.get("reply_text")))
        extra = {"last_message_at": _iso(moment), "last_message_preview": their, "touch": 0}
        intent = lead_lists.intent_for(result, ev)
        if intent:
            extra["intent"] = intent
        self._lead_lists(state, email, **extra)

    # call-prep (Luka, 2026-10-24) -------------------------------------------

    def _call_prep(self, ev: dict, email: str, result: dict) -> None:
        """A sales-lane reply whose final intent is yes / later / question
        (`lead_lists.intent_for`, the same read `interested_leads` uses)
        gets a call-prep block appended to the Attio task `_engage` already
        made at webhook time (events.py) — never a second task (call_prep.py
        finds and replaces it; Attio's task API has no content-update route).
        Never raises, never blocks a reply or a Send."""
        if not self.config.call_prep or not email or ev.get("is_auto_reply") or is_empty_reply(ev):
            return
        if is_e2e(email):
            # An e2e canary (2026-10-26): no Attio task work, no phone find.
            self.log(kind="call_prep", lead=email, applied=False, reason="call_prep skipped:e2e")
            return
        person_id = ev.get("person_id")
        if not person_id:
            return
        from . import lead_lists
        intent = lead_lists.intent_for(result, ev)
        if intent not in ("yes", "later", "question"):
            return
        try:
            state = self.store.get(self.thread_key(email))
        except Exception:
            state = None
        lane = self._row.get("lane") or lane_of((state or {}).get("campaign_name")) \
            or lane_of(ev.get("campaign_name"))
        if lane != "sales":
            return
        from . import call_prep as call_prep_mod
        from .attio import Attio
        attio = getattr(self, "call_prep_attio", None) or Attio(dry_run=False)
        try:
            person = attio.by_ids("people", [person_id]).get(person_id)
        except Exception:
            person = None
        linkedin_url = Attio.value(person, "linkedin") if person else None
        name = ev.get("lead_name")
        kick = lambda: trigger_phone_find(person_id, email, linkedin_url, name)  # noqa: E731
        try:
            out = call_prep_mod.append_call_prep(
                attio=attio, person_id=person_id, person=person, intent=intent,
                lane=lane, name=name, kick_off_phone_find=kick)
        except Exception as e:
            out = {"applied": False, "reason": f"unexpected {type(e).__name__}"}
        self.log(kind="call_prep", lead=email, person=person_id, intent=intent, **out)

    # objections (Luka, 2026-10-08) ----------------------------------------

    def _referral_first(self, ev: dict, email: str) -> tuple[str, str]:
        """The referral path for a human reply with no thread, before the
        objection path: `(outcome, hint)`. "card": a card was posted.
        "ignored": it points only to a shared or role mailbox or a phone
        number and names no one (Luka, 2026-10-09, `_ignore_generic`). Else
        "" and the hint for the fallback turn; `_row["wrong_person"]` when a
        person says we have the wrong person and names no one (2026-10-09).
        Its sheet notes ("Referral not pursued (personal lane): ...") are
        kept either way."""
        notes = self._maybe_referral(ev, email)
        self._row["referral_checked"] = True
        if notes:
            self._row["referral_notes"] = notes
        if self._row.get("referrals"):
            return "card", ""
        said = their_words(ev, html_to_text(ev.get("reply_raw") or ev.get("reply_text")))
        if "extract" not in self._row and (_ADDRESS.search(said) or referrals_mod.PHONE.search(said)
                                           or wrong_person_words(said) or jev_wrong_person(ev)):
            # Referrals off: the extraction alone, only when their words could
            # point to a mailbox or a phone, or say we have the wrong person.
            self._extract(ev, email)
        found = self._generic_referral(ev, email)
        if found:
            self._ignore_generic(ev, email, found)
            return "ignored", ""
        out = (self._row.get("extract") or {}).get("out") or {}
        refs = [r for r in out.get("referrals") or [] if isinstance(r, dict)]
        wrong = (out["wrong_person_human"] if isinstance(out.get("wrong_person_human"), bool)
                 else wrong_person_words(said)) or jev_wrong_person(ev)
        if wrong and not any(referrals_mod.points_to_person(r) for r in refs):
            self._row["wrong_person"] = True
            return "", ""
        why = "; ".join(dict.fromkeys(str(s.get("why")) for s in self._row.get("referral_skipped") or []
                                      if s.get("why"))) or (
            "referrals are off" if not self.config.referral_campaigns else "no usable address in their reply")
        return "", REFERRAL_FALLBACK_EXTRA.format(why=why[:200])

    def _human_reread(self, ev: dict, email: str) -> dict:
        """Ingest marks a reply automatic when Jev reads left_company
        confidently; "Good afternoon Luke I do not work at that property I
        think you have me confused" is a person (Jaazyel Benzant,
        2026-10-09). Only that reading is re-checked: their words look like a
        person's (`looks_human`, the guard) AND the referral extraction says
        `automated: false`. Then the reply is a person's for the whole turn
        (`_row["human_reread"]`). Out-of-office, bounce and Smartlead's own
        auto categories stay as they are."""
        if not ev.get("is_auto_reply") or str((ev.get("reply_class") or {}).get("type")) != "left_company":
            return ev
        if not looks_human(their_words(ev, html_to_text(ev.get("reply_raw") or ev.get("reply_text")))):
            return ev
        out = (self._extract(ev, email) or {}).get("out") or {}
        if out.get("automated") is not False:
            return ev
        self._row["human_reread"] = True
        self.log(kind="human_reread", lead=email, wrong_person=out.get("wrong_person_human"))
        return {**ev, "is_auto_reply": False}

    def _extract(self, ev: dict, email: str) -> dict | None:
        """The one referral extraction for this reply, cached on the turn:
        `{"out", "usage", "text"}`, or None when the call failed (logged
        `referral_failed`, never raised)."""
        if "extract" in self._row:
            return self._row["extract"]
        self._row["extract"] = None
        text = html_to_text(ev.get("reply_raw") or ev.get("reply_text"))
        messages = [{"role": "system", "content": referrals_mod.EXTRACT_INSTRUCTIONS},
                    {"role": "user", "content": f"Sender: {ev.get('lead_name') or email} <{email}> at "
                                                f"{ev.get('company_name') or 'unknown'}\n\nTheir reply:\n{text}"}]
        try:
            out, usage = self.model.complete_json(messages, referrals_mod.EXTRACT_SCHEMA, "referral_extract")
        except Exception as e:
            self.log(kind="referral_failed", lead=email,
                     error=str(e) if isinstance(e, ReplyAgentError) else type(e).__name__)
            return None
        self._row["extract"] = {"out": out if isinstance(out, dict) else {}, "usage": usage, "text": text}
        return self._row["extract"]

    def _generic_referral(self, ev: dict, email: str) -> list[str]:
        """`referrals.generic_only` over this turn's extraction (never a new
        call): the shared mailboxes and phone numbers it points to when it
        points only there. [] without an extraction, and for an
        out-of-office (a return date, a stand-in, Jev's out_of_office)."""
        extract = self._row.get("extract")
        if not extract:
            return []
        out = extract.get("out") or {}
        refs = [r for r in out.get("referrals") or [] if isinstance(r, dict)]
        if out.get("return_date") or any(r.get("kind") == "delegate" for r in refs) \
                or str((ev.get("reply_class") or {}).get("type")) == "out_of_office":
            return []
        return referrals_mod.generic_only(refs, their_words(ev, extract.get("text") or ""),
                                          original_email=email)

    def _ignore_generic(self, ev: dict, email: str, found: list[str]) -> None:
        """Luka, 2026-10-09 (Daisey Alvarez: "CALL 214.265.7227 OR
        INFO@MAYFAIRMGT.COM"): a referral to a shared mailbox or a phone only
        is ignored. The sheet row (Type "referral (generic inbox)", How
        "ignored", Notes the address) and category 7 like any referral;
        nothing in Slack, no draft, no reaction, no Attio write of ours."""
        self._row.update(name=self._row.get("name") or ev.get("lead_name") or email,
                         company=self._row.get("company") or ev.get("company_name"),
                         type=GENERIC_REFERRAL_TYPE, how="ignored", notes=", ".join(found),
                         category_override=7, referral_ignored=list(found))
        self.log(kind="referral_ignored", lead=email, pointed_to=found)

    def _objection_turn(self, ev: dict, email: str, key: str, extra: str = "") -> dict:
        """A human non-positive reply with no thread: classify (hard no /
        soft no / objection / question / other). A hard no stays quiet; a
        question comes back as action "question" for the normal reply flow
        (Luka, 2026-10-09); a soft no, an objection or an "other" opens a
        compact thread (2-line parent, their reply and a DRAFT ONLY with
        Send in its thread). A model failure posts "couldn't draft" in
        Slack: never silent (2026-10-09)."""
        name = ev.get("lead_name") or email
        company = ev.get("company_name") or ""
        self._row.update(name=name, company=company)
        stub = {"lead_email": email, "campaign_id": ev.get("campaign_id"),
                "campaign_name": ev.get("campaign_name")}
        try:
            ctx, out, usage = self._objection_model(ev, stub, extra=extra)
        except Exception as e:
            reason = str(e)[:120] if isinstance(e, ReplyAgentError) else type(e).__name__
            self.log(kind="objection_failed", lead=email, error=reason)
            self._orphan_failure(ev, f"couldn't draft ({reason})")
            return {"ok": False, "action": "objection_failed", "error": reason,
                    "objection_error": reason}
        lane = ctx["lane"]
        kind = out.get("kind") if out.get("kind") in OBJECTION_KINDS else "other"
        reason_text = " ".join(str(out.get("reason") or "").split())[:80]
        self._row.update(campaign=ctx["campaign_name"], lane=lane, reply_text=ctx["reply_text"],
                         reply_moment=ctx.get("reply_moment"))
        if out.get("opt_out") is True and not ev.get("opt_out_cleared"):
            # Only the model reads a stop request (no keyword, else
            # `_opt_out_check` had it): a hard no, never unsubscribed.
            writer = ctx.get("writer") or {}
            fired = f"written by {writer.get('email') or 'someone else'}, not the lead" if writer.get("other") else ""
            return self._possible_opt_out(ev, email, key, None, ctx=ctx, keyword="", model=True, usage=usage,
                                          fired=fired)
        base = {"objection": kind, "objection_reason": reason_text, "lane": lane, "usage": usage}
        if kind == "question":
            return {"ok": True, "action": "question", **base}
        if kind == "hard_no":
            self._row["category_override"] = 3
            self._row.update(type="hard no", how="no reply needed", notes="consider DNC")
            return {"ok": True, "action": "hard_no", **base}
        no = kind in ("soft_no", "objection")
        if no:
            self._row["category_override"] = 3
            self._row["type"] = "soft no" if kind == "soft_no" else f"objection: {reason_text}"
        else:
            self._row["type"] = "other"
        campaign = ctx["campaign_name"] or ev.get("campaign_name") or ""
        title, pblocks = self._objection_parent(kind, reason_text, name, company, campaign)
        try:
            ts = self.slack.post(self.config.channel, title, pblocks + [_context(OBJECTION_HINT)])
        except ReplyAgentError as e:
            self._orphan_failure(ev, f"couldn't open its Slack thread ({str(e)[:80]})")
            return {"ok": False, "action": "slack_failed", "error": str(e), **base}
        now = _iso(self.now())
        # An "other" thread is a plain compact thread (kind "reply"): no
        # one-no-per-thread rule, a later no there is answered as usual.
        state = {"channel": self.config.channel, "thread_ts": ts, "kind": "objection" if no else "reply",
                 "campaign_id": ev.get("campaign_id"), "campaign_name": campaign,
                 "lead_email": email, "lead_name": name, "title": title,
                 "company_name": ev.get("company_name"),
                 "auto_sends": 0, "manual_sends": 0, "processed_message_ids": [key],
                 "parent_blocks": pblocks, "opened_at": now, "last_reply_at": now}
        if no:
            state["objection"] = {"type": kind, "reason": reason_text, "timing": bool(out.get("timing")),
                                  "opened_at": now}
        try:
            self.store.put(self.thread_key(email), state)
        except StateConflict:
            return self._join_thread(ev, email, state)
        self._row["thread"] = slack_thread_link(state["channel"], ts)
        their = their_words(ev, html_to_text(ev.get("reply_raw") or ev.get("reply_text")))
        fallback, blocks = their_reply_blocks(name, their, ev.get("reply_class"), False)
        self._post_in_thread(state, fallback, blocks)
        text = compose(out.get("reply_text") or "")
        mine = str(out.get("reply_text") or "")
        gate = self._objection_gate(text, lane, mine) if no else self._other_gate(text, lane, mine)
        result = self._deliver(ev, state, ctx, text=text, intent=kind, reason=str(out.get("why") or "")[:200],
                               reasons=gate, base=base, first=_first_name(name), name=name)
        if no:
            state["objection"]["draft_id"] = result.get("draft_id")
            self.store.put(self.thread_key(email), state)
        return {"ok": True, "action": "objection_opened" if no else "reply_opened", **result}

    def _objection_model(self, ev: dict, state: dict, extra: str = "") -> tuple[dict, dict, dict]:
        """The one objection call (`OBJECTION_INSTRUCTIONS`) with the current
        pack and the whole Smartlead thread: `(ctx, out, usage)`. Raises."""
        ctx = self._gather(ev, state)
        lane = ctx["lane"]
        extra = self._magnet_objection_extra(ev, state, ctx, extra)
        assets = without_video(self.config.assets) if lane == "sales" and self._leasing_staff(ev, state) \
            else self.config.assets
        video = str(assets.get("tour_video_url") or "") if lane == "sales" else ""
        messages = build_messages(
            pack=load_pack(self.config.context_dir, lane), assets=assets, lane=lane,
            asset=lane_asset(lane, assets, offer_times=False),
            campaign_name=ctx["campaign_name"], lead={}, thread=ctx["thread"],
            reply_text=ctx["reply_text"], reply_class=ev.get("reply_class"), now=self.now(),
            tour_video=video, instructions=OBJECTION_INSTRUCTIONS,
            extra="\n\n".join(p for p in (extra, ctx.get("writer_note")) if p),
            companies=turn_companies(ev, state))
        out, usage = self.model.complete_json(messages, OBJECTION_SCHEMA, "objection")
        self._row["company_names"] = turn_companies(ev, state)
        return ctx, short_names(out, self._row["company_names"]), usage

    @staticmethod
    def _objection_parent(kind: str, reason_text: str, name: str, company: str,
                          campaign: str) -> tuple[str, list]:
        """The compact parent's title and first line ("🟡 Soft no · …", or
        "🟢 Reply · …" for a reply that is not a no)."""
        label = ("Soft no" if kind == "soft_no" else "Reply" if kind == "other"
                 else f"Objection: {reason_text or 'a reason'}")
        dot = "\U0001F7E2" if kind == "other" else "\U0001F7E1"
        m = events_mod._mrkdwn
        head = (f"{dot} *{m(label)}* · {m(name)}" + (f" ({m(company)})" if company else "")
                + (f" · {m(campaign)}" if campaign else ""))
        return f"{label} from {name}", [_section(head)]

    def _other_gate(self, text: str, lane: str | None, model_text: str | None = None) -> list[str]:
        """A reply to an "other" (a thank-you, an ok) is always a draft."""
        return [OTHER_DRAFT_REASON] + text_guards(
            text, intent="other", asset_value="",
            allowed_links=lane_allowed_links(lane, self.config.assets), model_text=model_text,
            company_names=self._row.get("company_names"))

    def _objection_gate(self, text: str, lane: str | None, model_text: str | None = None) -> list[str]:
        """An objection reply is always a draft; the guards ride along."""
        reasons = [OBJECTION_DRAFT_REASON] + text_guards(
            text, intent="objection", asset_value="",
            allowed_links=lane_allowed_links(lane, self.config.assets), model_text=model_text,
            company_names=self._row.get("company_names"))
        if not _OFF_RAMP.search(text):
            reasons.append("no off-ramp line")
        return reasons

    # redraft an unsent objection draft (2026-10-08: the soft-no rules changed)

    def handle_redraft(self, ev: dict) -> dict:
        """`replay --redraft [--objection]`: the event carries `redraft` (and
        `redraft_apply` for a real run). Never sends; no sheet row, no
        category, no referral. An objection thread (or `--objection`) gets
        the objection redraft; any other thread the normal reply turn again
        (Luka, 2026-10-09: redraft any unsent thread draft)."""
        started = time.monotonic()
        email = str(ev.get("lead_email") or "").strip().lower()
        self._row = {}
        try:
            result = self.redraft(ev, apply=bool(ev.get("redraft_apply")))
        except Exception as e:
            result = {"ok": False, "action": "crashed", "error": type(e).__name__}
        self.log(**{"kind": "redraft", "lead": email, "campaign": ev.get("campaign_id"),
                    "seconds": round(time.monotonic() - started, 2),
                    **{k: v for k, v in result.items() if k != "text"}})
        return result

    def redraft(self, ev: dict, apply: bool = False) -> dict:
        """The objection redraft for an objection thread or when the CLI said
        `--objection`; otherwise the normal-thread redraft."""
        if ev.get("redraft_objection"):
            return self.redraft_objection(ev, apply=apply)
        email = str(ev.get("lead_email") or "").strip().lower()
        try:
            state = self.store.get(self.thread_key(email)) if email else None
        except Exception as e:
            return {"ok": False, "action": "state_unreadable", "lead": email,
                    "error": f"couldn't read the thread state ({type(e).__name__})"}
        if is_opted_out(state):
            return {"ok": False, "action": "refused", "lead": email,
                    "error": "unsubscribed: nothing is drafted or sent to them again"}
        if state and state.get("kind") == "objection":
            return self.redraft_objection(ev, apply=apply)
        return self.redraft_thread(ev, state, apply=apply)

    def _thread_redraft_refusal(self, state: dict | None) -> tuple[str, dict]:
        """Why this thread's open draft must not be redrafted ("" = go), and
        the open draft's record."""
        if not state:
            return "no thread for this lead yet: use plain replay (without --redraft)", {}
        if state.get("kind") == "followup":
            return "a follow-up thread: its draft belongs to the follow-up run", {}
        open_drafts = state.get("open_drafts") or []
        if not open_drafts:
            return "no unsent draft in this thread: a sent reply is never redrafted", {}
        try:
            draft = self.store.get(self.draft_key(open_drafts[-1])) or {}
        except Exception as e:
            return f"couldn't read the open draft ({type(e).__name__})", {}
        if draft.get("status") in ("sent", "sending"):
            return f"the open draft is {draft['status']}: a sent reply is never redrafted", draft
        if draft.get("status") not in (None, "pending"):
            return f"the open draft is {draft.get('status')}: nothing to redraft", draft
        last_sent, last_reply = str(state.get("last_sent_at") or ""), str(state.get("last_reply_at") or "")
        if last_sent and last_sent > last_reply:
            return "a reply of ours went out after their latest reply: nothing to redraft", draft
        return "", draft

    def redraft_thread(self, ev: dict, state: dict | None, apply: bool = False) -> dict:
        """A NEW draft for a thread whose open draft was never sent: the
        normal reply turn again, for their LATEST reply (the replay event's
        message), under the current pack. Posted in the same Slack thread
        through `_deliver`, so the one-open-draft rule deletes the old one.
        No "Name replied" post, no new sheet row: the old draft's row shows
        the new draft (I-L) and "redrafted <date>" in Notes. Dry unless
        `apply` (no model call, no Smartlead call). Deduped per minute."""
        email = str(ev.get("lead_email") or "").strip().lower()
        refused, old = self._thread_redraft_refusal(state)
        if refused:
            return {"ok": False, "action": "redraft_refused", "lead": email, "error": refused}
        plan = {"lead": email, "thread": slack_thread_link(state.get("channel"), state.get("thread_ts")),
                "old_draft": old.get("id"), "old_type": old.get("intent"), "old_reason": old.get("reason")}
        if not apply:
            return {"ok": True, "action": "redraft_dry", **plan}
        mid = _norm_id((ev.get("smartlead") or {}).get("message_id")) or message_key(ev)
        key = f"redraft:{mid}:{self.now().strftime('%Y-%m-%dT%H:%M')}"
        if key in (state.get("processed_message_ids") or []):
            return {"ok": True, "action": "duplicate", **plan}
        try:
            ctx = self._gather(ev, state)
        except Exception as e:
            reason = str(e)[:120] if isinstance(e, ReplyAgentError) else type(e).__name__
            return {"ok": False, "action": "redraft_failed", "error": reason, **plan}
        if "already answered in Smartlead after this reply" in ctx["guard_notes"]:
            return {"ok": False, "action": "redraft_refused", "lead": email, **plan,
                    "error": "Smartlead shows a reply of ours after their latest reply: nothing to redraft"}
        state["processed_message_ids"] = ((state.get("processed_message_ids") or [])
                                          + [key])[-PROCESSED_IDS_KEPT:]
        self.store.put(self.thread_key(email), state)
        name = state.get("lead_name") or ev.get("lead_name") or email
        # A replay event carries no Attio ids: found by email, so the redraft knows
        # their level and company and gets the intro ask like a live reply (2026-10-12).
        ev = self._with_crm_ids(ev)
        lead = self._safe_crm(ev)
        routed = {"wrong_person": True} if (wrong_person_words(ctx.get("reply_text")) or jev_wrong_person(ev)) \
            else {}
        result = self._answer({**ev, "force_draft": True}, state, lead, name, ctx=ctx,
                              pointer_ask=self._pointer_ask(ev, state, lead, routed))
        new_id = result.get("draft_id")
        if result.get("decision") != "draft" or not new_id:
            return {"ok": False, "action": "redraft_failed", **plan, **result,
                    "error": result.get("error") or "no draft was posted"}
        new = self.store.get(self.draft_key(new_id)) or {}
        self._redraft_thread_row(email, old, new_id, new, campaign=state.get("campaign_name") or "")
        return {"ok": True, "action": "redrafted", **plan, **result, "text": new.get("reply_text")}

    def _redraft_thread_row(self, email: str, old: dict, new_id: str, new: dict,
                            campaign: str = "") -> None:
        """The old draft's sheet row now stands for the new draft: I-L show
        it and Notes get "redrafted <date>". An old draft with no row (a
        replay's) uses the lead's existing row. Never raises."""
        row, base = old.get("sheet_row"), old.get("sheet_notes")
        if self.sheet.enabled and not row:
            row, base = self._existing_row(email, campaign)
        if not (self.sheet.enabled and row):
            return
        if base is None:
            # A draft from before sheet_notes was kept: its notes, rebuilt.
            parts = ["; ".join(old.get("gate") or [])[:300],
                     f"follow up {old['follow_up_date']}" if old.get("follow_up_date") else ""]
            base = " · ".join(p for p in parts if p)
        note = f"redrafted {_et(self.now()).date().isoformat()}"
        try:
            self.sheet.update_sent(row, [f"DRAFT: {new.get('reply_text') or ''}", "draft waiting", "", ""])
        except Exception as e:
            self.log(kind="sheet_failed", lead=email,
                     error=str(e) if isinstance(e, SheetError) else type(e).__name__)
        self._note_row(row, base, note)
        try:
            new.update(sheet_row=row, sheet_notes=" · ".join(p for p in (base, note) if p))
            self.store.put(self.draft_key(new_id), new)
        except Exception as e:
            self.log(kind="sheet_failed", lead=email, error=f"draft row link {type(e).__name__}")

    def _redraft_refusal(self, state: dict | None) -> str:
        """Why this thread's objection draft must not be redrafted ("" = go)."""
        if not state:
            return "no thread for this lead yet: use plain replay --objection (without --redraft)"
        obj = state.get("objection")
        if state.get("kind") != "objection" or not isinstance(obj, dict):
            return "not an objection thread: --redraft --objection only replaces an objection draft"
        if obj.get("sent_at") or int(state.get("manual_sends") or 0) or int(state.get("auto_sends") or 0):
            return "the objection reply was already sent: a sent reply is never redrafted"
        if obj.get("closed_at"):
            return "they said no again and the thread is closed: nothing to redraft"
        open_drafts = state.get("open_drafts")
        if open_drafts and obj.get("draft_id") not in open_drafts:
            return "a newer draft (not the objection draft) is open in this thread"
        if obj.get("draft_id"):
            try:
                draft = self.store.get(self.draft_key(obj["draft_id"])) or {}
            except Exception as e:
                return f"couldn't read the objection draft ({type(e).__name__})"
            if draft.get("status") in ("sent", "sending"):
                return f"the objection draft is {draft['status']}: a sent reply is never redrafted"
        return ""

    def redraft_objection(self, ev: dict, apply: bool = False) -> dict:
        """A NEW objection draft for a thread whose objection reply was never
        sent, from the current pack and rules. Posted in the same Slack
        thread through `_deliver`, so the one-open-draft rule deletes the old
        draft (its record kept, superseded). No new sheet row: the
        objection's row shows the new draft and "redrafted <date>" in Notes.
        Dry unless `apply` (no model call). A hard_no / other from the model
        posts nothing and changes nothing. Deduped per minute only: a redraft
        is a deliberate operator action."""
        email = str(ev.get("lead_email") or "").strip().lower()
        try:
            state = self.store.get(self.thread_key(email)) if email else None
        except Exception as e:
            return {"ok": False, "action": "state_unreadable", "lead": email,
                    "error": f"couldn't read the thread state ({type(e).__name__})"}
        refused = self._redraft_refusal(state)
        if refused:
            return {"ok": False, "action": "redraft_refused", "lead": email, "error": refused}
        obj = state["objection"]
        old_id = obj.get("draft_id")
        plan = {"lead": email, "thread": slack_thread_link(state.get("channel"), state.get("thread_ts")),
                "old_draft": old_id, "old_type": obj.get("type"), "old_reason": obj.get("reason")}
        if not apply:
            return {"ok": True, "action": "redraft_dry", **plan}
        mid = _norm_id((ev.get("smartlead") or {}).get("message_id")) or message_key(ev)
        key = f"redraft:{mid}:{self.now().strftime('%Y-%m-%dT%H:%M')}"
        if key in (state.get("processed_message_ids") or []):
            return {"ok": True, "action": "duplicate", **plan}
        try:
            ctx, out, usage = self._objection_model(ev, state)
        except Exception as e:
            reason = str(e)[:120] if isinstance(e, ReplyAgentError) else type(e).__name__
            self.log(kind="objection_failed", lead=email, error=reason)
            return {"ok": False, "action": "redraft_failed", "error": reason, **plan}
        kind = out.get("kind") if out.get("kind") in OBJECTION_KINDS else "other"
        reason_text = " ".join(str(out.get("reason") or "").split())[:80]
        base = {"objection": kind, "objection_reason": reason_text, "lane": ctx["lane"], "usage": usage}
        if kind not in ("soft_no", "objection"):
            # The model now reads it as a hard no or not a no: leave it all be.
            return {"ok": True, "action": "redraft_skipped", **plan, **base}
        name = state.get("lead_name") or ev.get("lead_name") or email
        if (kind, reason_text) != (obj.get("type"), obj.get("reason")) or not state.get("parent_blocks"):
            # A new reading ("Soft no" -> "Objection: timing"): _deliver's status update redraws it.
            title, pblocks = self._objection_parent(
                kind, reason_text, name, ev.get("company_name") or "",
                state.get("campaign_name") or ctx["campaign_name"] or "")
            state.update(title=title, parent_blocks=pblocks)
        if old_id and not state.get("open_drafts"):
            # A thread from before open_drafts: the old draft is still the open one.
            state["open_drafts"] = [old_id]
        state["processed_message_ids"] = ((state.get("processed_message_ids") or [])
                                          + [key])[-PROCESSED_IDS_KEPT:]
        self.store.put(self.thread_key(email), state)
        text = compose(out.get("reply_text") or "")
        result = self._deliver(ev, state, ctx, text=text, intent=kind, reason=str(out.get("why") or "")[:200],
                               reasons=self._objection_gate(text, ctx["lane"], str(out.get("reply_text") or "")),
                               base=base,
                               first=_first_name(name),
                               name=name)
        new_id = result.get("draft_id")
        if new_id:
            obj.update(type=kind, reason=reason_text, timing=bool(out.get("timing")), draft_id=new_id,
                       redrafted_at=_iso(self.now()))
            self.store.put(self.thread_key(email), state)
            self._redraft_row(email, obj, new_id, text, campaign=state.get("campaign_name") or "")
            self.store.put(self.thread_key(email), state)
        return {"ok": True, "action": "redrafted", **plan, **result, "text": text}

    def _redraft_row(self, email: str, obj: dict, new_id: str, text: str, campaign: str = "") -> None:
        """The objection's sheet row (when it has one, else the lead's
        existing row) now stands for the new draft: I-L show it (a Send
        updates them again) and Notes get "redrafted <date>". Never raises."""
        row = obj.get("sheet_row")
        if self.sheet.enabled and not row:
            row, notes = self._existing_row(email, campaign)
            if row:
                obj.update(sheet_row=row, sheet_notes=notes)
        if not (self.sheet.enabled and row):
            return
        try:
            draft = self.store.get(self.draft_key(new_id))
            if draft:
                draft["sheet_row"] = row
                self.store.put(self.draft_key(new_id), draft)
            self.sheet.update_sent(row, [f"DRAFT: {text}", "draft waiting", "", ""])
        except Exception as e:
            self.log(kind="sheet_failed", lead=email,
                     error=str(e) if isinstance(e, SheetError) else type(e).__name__)
        note = f"redrafted {_et(self.now()).date().isoformat()}"
        self._note_row(row, obj.get("sheet_notes"), note)
        obj["sheet_notes"] = " · ".join(p for p in (obj.get("sheet_notes"), note) if p)

    # redraw parents with trimmed reply text (Luka, 2026-10-09) ------------

    _REPLY_SECTION = re.compile(r"^(\*[^*\n]{1,80}:\* )(.*)$", re.S)

    def _trimmed_parent(self, state: dict) -> list | None:
        """The parent's blocks with their reply section cut to their words
        (`reply_body`), or None when there is nothing to cut."""
        blocks = list(state.get("parent_blocks") or [])
        at = next((i + 1 for i, b in enumerate(blocks) if b.get("type") == "divider"), None)
        if at is None or at >= len(blocks) or blocks[at].get("type") != "section":
            return None
        text = str(((blocks[at].get("text") or {}).get("text")) or "")
        match = self._REPLY_SECTION.match(text)
        if not match:
            return None
        shown = match.group(2)
        words = shown.replace("&lt;", "<").replace("&gt;", ">").replace("&amp;", "&")
        first, last = split_name(state.get("lead_name"))
        trimmed = reply_body(words, first, last)
        if trimmed == words.strip():
            return None
        blocks[at] = {**blocks[at], "text": {**blocks[at]["text"],
                                             "text": (match.group(1) + events_mod._mrkdwn(trimmed))[:2900]}}
        return blocks

    @staticmethod
    def _footer_status(state: dict) -> str:
        """The parent's current footer: kept on the state since 2026-10-09
        (`_set_status`); for an older thread, rebuilt from its sends/drafts."""
        if state.get("status"):
            return str(state["status"])
        open_drafts = state.get("open_drafts") or []
        last_sent, last_draft = str(state.get("last_sent_at") or ""), str(state.get("last_draft_at") or "")
        if open_drafts and last_draft >= last_sent:
            return "draft waiting for Send"
        if last_sent:
            entry = (state.get("speed_to_lead") or [{}])[-1]
            shown = _display_time(_parse_time(entry.get("at") or last_sent) or _parse_time(last_sent))
            by = entry.get("by")
            if by == SPEED_AUTO:
                return f"auto-reply scheduled ~{shown}"
            return f"sent by {by} {shown}" if by else f"sent {shown}"
        return "draft waiting for Send" if open_drafts else "no reply sent"

    def rebuild_parents(self, apply: bool = False, days: int = 7) -> dict:
        """`reply_agent rebuild-parents`: every alert-style parent of a
        thread active in the last `days` days whose quoted reply still
        carries a signature / disclaimer gets it cut (`reply_body`) and is
        redrawn with `chat.update`, footer status kept. Compact parents
        (objection, reply, follow-up) carry no reply text and are skipped.
        Dry unless `apply`; idempotent (a trimmed parent is unchanged)."""
        cutoff = self.now() - timedelta(days=max(0, int(days)))
        items, changed = [], 0
        for key in self.store.list(f"{self.config.prefix}reply-threads/"):
            try:
                state = self.store.get(key) or {}
            except Exception as e:
                items.append({"key": key, "action": f"skip: unreadable ({type(e).__name__})"})
                continue
            item = {"lead": state.get("lead_email") or key}
            moments = [_parse_time(state.get(k)) for k in ("opened_at", "last_reply_at", "last_sent_at",
                                                           "last_draft_at")]
            recent = max((m for m in moments if m), default=None)
            blocks = None
            if state.get("kind") in COMPACT_KINDS:
                item["action"] = "skip: compact parent (no reply text)"
            elif not (state.get("parent_blocks") and state.get("thread_ts") and state.get("channel")):
                item["action"] = "skip: no parent message"
            elif not recent or recent < cutoff:
                item["action"] = f"skip: older than {days} days"
            else:
                blocks = self._trimmed_parent(state)
                item["action"] = "unchanged" if blocks is None else ("would update" if not apply else "")
            if blocks is not None and apply:
                status = self._footer_status(state)
                try:
                    self.slack.update(state["channel"], state["thread_ts"],
                                      state.get("title") or f"{POSITIVE_TITLE} from {state.get('lead_name')}",
                                      _with_status(blocks, status, state.get("campaign_name")))
                except ReplyAgentError as e:
                    item["action"] = f"failed: {str(e)[:80]}"
                else:
                    state["parent_blocks"] = blocks
                    self.store.put(key, state)
                    item.update(action="updated", footer=status)
                    changed += 1
            items.append(item)
        result = {"ok": True, "action": "rebuild_parents", "apply": apply, "days": days,
                  "threads": items, "changed": changed,
                  "would_change": sum(1 for i in items if i["action"] == "would update")}
        self.log(kind="rebuild_parents", apply=apply, days=days, scanned=len(items), changed=changed,
                 would_change=result["would_change"])
        return result

    def objection_stats(self) -> dict:
        """Objection threads: drafted, sent, re-engaged, closed, the rate."""
        drafted = sent = re_engaged = closed = 0
        for key in self.store.list(f"{self.config.prefix}reply-threads/"):
            state = self.store.get(key) or {}
            obj = state.get("objection") if state.get("kind") == "objection" else None
            if not obj:
                continue
            drafted += bool(obj.get("draft_id"))
            sent += bool(obj.get("sent_at"))
            re_engaged += bool(obj.get("re_engaged_at"))
            closed += bool(obj.get("closed_at"))
        rate = round(re_engaged / sent, 3) if sent else None
        result = {"ok": True, "action": "objection_stats", "drafted": drafted, "sent": sent,
                  "re_engaged": re_engaged, "closed": closed, "rate": rate, "goal": 0.25}
        self.log(kind="objection_stats", **{k: v for k, v in result.items() if k != "ok"})
        return result

    # morning digest (Luka, 2026-10-09) --------------------------------------

    def digest_items(self) -> list[dict]:
        """Everything waiting on Luka, oldest first: each thread's open draft
        (status `pending` and not older than the thread's last send or newest
        draft: the rule Send applies), every pending referral card, and every
        pending "Unsubscribe?" card (`is_pending_unsub`: on the thread state,
        a dict on it, its open draft, or a referrals/ record)."""
        now, items, seen = self.now(), [], set()

        def add(kind: str, name, company, since, link: str, lead, ref: str, stale: str = "") -> None:
            if ref in seen:
                return
            seen.add(ref)
            moment = _parse_time(since)
            items.append({"type": kind, "name": str(name or "someone"), "company": str(company or ""),
                          "since": _iso(moment) if moment else None,
                          "waiting": waiting_text((now - moment).total_seconds() if moment else None),
                          "link": link, "lead": lead or "", "ref": ref,
                          **({"stale_times": stale} if stale else {})})

        for key in self.store.list(f"{self.config.prefix}reply-threads/"):
            try:
                state = self.store.get(key) or {}
            except Exception as e:
                self.log(kind="digest_skip", key=key, error=type(e).__name__)
                continue
            lead = state.get("lead_email") or ""
            name, company = state.get("lead_name") or lead, digest_company(state)
            channel, thread_ts = state.get("channel"), state.get("thread_ts")
            for draft_id in state.get("open_drafts") or []:
                try:
                    draft = self.store.get(self.draft_key(draft_id)) or {}
                except Exception as e:
                    self.log(kind="digest_skip", draft=draft_id, error=type(e).__name__)
                    continue
                created = str(draft.get("created_at") or "")
                if draft.get("status") != "pending" or send_refusal(draft, draft_id, state):
                    # Exactly the drafts Send would send (review 2026-10-09).
                    continue
                add(digest_type(draft, state, draft_id), draft.get("lead_name") or name, company,
                    created, record_link(draft, channel, thread_ts), lead, f"draft:{draft_id}",
                    stale=stale_times(draft, now))
            for field_name, rec in [("", state)] + [(k, v) for k, v in state.items() if isinstance(v, dict)]:
                if is_pending_unsub(rec):
                    since = next((rec.get(k) for k in ("created_at", "asked_at", "at") if rec.get(k)),
                                 state.get("last_reply_at") or state.get("opened_at"))
                    add("unsubscribe?", name, company, since, record_link(rec, channel, thread_ts), lead,
                        f"unsub:{key}:{field_name}")
        for key in self.store.list(f"{self.config.prefix}referrals/"):
            try:
                rec = self.store.get(key) or {}
            except Exception as e:
                self.log(kind="digest_skip", key=key, error=type(e).__name__)
                continue
            if rec.get("status") != "pending":
                continue
            unsub = str(rec.get("kind") or "").startswith("unsub")
            add("unsubscribe?" if unsub else "referral",
                rec.get("y_name") or rec.get("lead_name") or rec.get("y_email") or rec.get("lead_email"),
                rec.get("company") or rec.get("company_name"), rec.get("created_at"),
                record_link(rec, self.config.channel), rec.get("y_email") or rec.get("lead_email"),
                f"referral:{key}")
        items.sort(key=lambda i: (i["since"] is None, i["since"] or ""))
        return items

    # booked conversations (Cal.com webhook, Luka 2026-10-19) ---------------

    def _booking_attio(self):
        if not self.config.lead_lists:
            return None
        attio = getattr(self, "lead_lists_attio", None)
        if attio is None:
            from .attio import Attio
            attio = Attio(dry_run=False)
        return attio

    def _booking_to_attio(self, state: dict, booking: dict) -> dict:
        """Attio for one booking: the address they booked with onto their
        record, their row on Booked conversations, the calendar meeting
        linked to them and their company. Never raises."""
        from . import bookings as bookings_mod
        out: dict = {}
        attio = self._booking_attio()
        if attio is None:
            return {"skipped": "no Attio"}
        try:
            emails = [a["email"] for a in booking.get("attendees") or [] if a.get("email")]
            pid, cid = bookings_mod.find_person(attio, [state.get("lead_email")] + emails)
            if not pid:
                return {"skipped": "person not in Attio"}
            out["emails_added"] = bookings_mod.add_emails(attio, pid, emails)
            values = bookings_mod.entry_values(
                booking, state, lane=lane_of(state.get("campaign_name")),
                slack_thread=slack_thread_link(state.get("channel"), state.get("thread_ts")))
            out["list"] = bookings_mod.sync_booking(attio, person_id=pid, values=values)
            if booking.get("status") != "Cancelled":
                out["meeting"] = bookings_mod.link_meeting(attio, booking, pid, cid) or "not synced yet"
        except Exception as e:
            out["error"] = str(e)[:160]
            self.log(kind="booking_attio_failed", lead=state.get("lead_email"), error=out["error"])
        return out

    def _all_threads(self) -> dict[str, dict]:
        out = {}
        for key in self.store.list(f"{self.config.prefix}reply-threads/"):
            try:
                st = self.store.get(key) or {}
            except Exception:
                continue
            if st.get("lead_email"):
                out[str(st["lead_email"]).lower()] = st
        return out

    def handle_booking(self, body: dict) -> dict:
        """A Cal.com booking, reschedule or cancellation (webhook): the lead's
        thread records it (the chase stops while a call is booked, Luka
        2026-10-19: "very dangerous to send follow ups when meetings are
        booked"), a line in their Slack thread, their Attio lists, the Booked
        conversations list and the calendar meeting linked to them. Matched
        by address, the link's `lead`, else a full name only one thread has.
        No match: one line in #alerts, never silent."""
        from . import bookings as bookings_mod
        b = bookings_mod.parse_webhook(body)
        if not b:
            return {"ok": True, "action": "ignored"}
        start = _parse_time(b.get("start"))
        when = cal_mod.when_label(start) if start else "?"
        who = ", ".join(f"{a.get('name') or ''} <{a.get('email')}>".strip() for a in b.get("attendees") or [])
        lead, how = bookings_mod.match_lead(b, self._all_threads())
        if not lead:
            first = (b.get("attendees") or [{}])[0]
            note, blocks = booking_blocks(
                b["status"], name=first.get("name") or first.get("email") or "someone", company="",
                event=b.get("event") or b.get("title") or "", when=when,
                booked_with=", ".join(a["email"] for a in b.get("attendees") or [] if a.get("email")),
                note=f"\u26A0\uFE0F No lead thread matched ({how})")
            try:
                self.slack.post(self.config.channel, note, blocks)
            except ReplyAgentError as e:
                self.log(kind="slack_error", error=str(e))
            self.log(kind="booking_unmatched", status=b["status"], why=how)
            return {"ok": True, "action": "unmatched", "why": how}
        key = self.thread_key(lead)
        state = self.store.get(key) or {}
        kept = [x for x in state.get("bookings") or []
                if isinstance(x, dict) and x.get("uid") not in (b["uid"], b.get("rescheduled_from"))]
        record = {"uid": b["uid"], "start": b.get("start"), "label": when, "event": b.get("event"),
                  "meeting_url": b.get("meeting_url"), "at": b.get("booked_at") or _iso(self.now()),
                  "by": "Cal.com", "emails": [a.get("email") for a in b.get("attendees") or []], "matched": how}
        if b["status"] == "Cancelled":
            state.setdefault("bookings_cancelled", []).append({**record, "cancelled_at": _iso(self.now())})
            state["bookings"] = kept
            if not kept and state.get("chase_status") == chase_mod.BOOKED:
                state.update(chase_status=chase_mod.CHASING, chase_reason="booking cancelled")
            line = f"\u274C Call cancelled: {when}. The chase picks up again."
        else:
            state["bookings"] = kept + [record]
            state.update(chase_status=chase_mod.BOOKED, chase_reason=f"booked on Cal.com ({b.get('start')})")
            verb = "moved the call to" if b["status"] == "Rescheduled" else "booked"
            other = [e for e in record["emails"] if e and e != lead]
            line = (f"\U0001F4C5 {events_mod._mrkdwn(state.get('lead_name') or lead)} {verb} "
                    f"{events_mod._mrkdwn(b.get('event') or 'a call')}: {when}"
                    + (f" (booked as {events_mod._mrkdwn(', '.join(other))})" if other else "")
                    + ". No follow-ups while it's booked.")
        self.store.put(key, state)
        if state.get("thread_ts"):
            self._post_in_thread(state, line, [_section(line)])
        card, card_blocks = booking_blocks(
            b["status"], name=state.get("lead_name") or lead, company=digest_company(state),
            event=b.get("event") or b.get("title") or "", when=when,
            booked_with=", ".join(e for e in record["emails"] if e),
            lane=lane_of(state.get("campaign_name")) or "",
            link=slack_thread_link(state.get("channel"), state.get("thread_ts")),
            note=("No follow-ups while it's booked" if b["status"] != "Cancelled" else "The chase picks up again")
            + self._magnet_booking_note(state, b))
        try:
            self.slack.post(self.config.channel, card, card_blocks)
        except ReplyAgentError as e:
            self.log(kind="slack_error", lead=lead, error=str(e))
        self._chase_refresh(state, force=True)
        self._sync_thread_reaction(state)
        attio = self._booking_to_attio(state, b)
        self.log(kind="booking", lead=lead, status=b["status"], matched=how, start=b.get("start"), attio=attio)
        return {"ok": True, "action": b["status"].lower(), "lead": lead, "matched": how, "attio": attio}

    def link_booked_meetings(self) -> dict:
        """Daily: link any booked call whose calendar meeting reached Attio
        after the webhook (the calendar sync can lag). Never raises."""
        from . import bookings as bookings_mod
        done = 0
        attio = self._booking_attio()
        if attio is None:
            return {"ok": True, "linked": 0}
        for lead, st in self._all_threads().items():
            for bk in st.get("bookings") or []:
                if not isinstance(bk, dict) or bk.get("attio_meeting_id"):
                    continue
                try:
                    pid, cid = bookings_mod.find_person(attio, [lead] + list(bk.get("emails") or []))
                    mid = pid and bookings_mod.link_meeting(
                        attio, {"start": bk.get("start"), "attendees": [{"email": e} for e in bk.get("emails") or []]},
                        pid, cid)
                except Exception as e:
                    self.log(kind="booking_link_failed", lead=lead, error=str(e)[:120])
                    continue
                if mid:
                    bk["attio_meeting_id"] = mid
                    self.store.put(self.thread_key(lead), st)
                    done += 1
        return {"ok": True, "linked": done}

    def digest_key(self) -> str:
        return f"{self.config.prefix}reply-digest/latest.json"

    def _item_outcome(self, item: dict) -> str:
        """'' while the item still waits on Luka, else what happened to it
        (sent / replaced / closed / approved / skipped / decided)."""
        ref = str(item.get("ref") or "")
        kind, _, rest = ref.partition(":")
        if kind == "draft":
            draft = self.store.get(self.draft_key(rest)) or {}
            status = draft.get("status")
            if status == "sent":
                return "sent"
            if status == "superseded":
                return "replaced"
            if status in ("pending", "sending"):
                thread = self.store.get(self.thread_key(draft.get("lead_email") or item.get("lead") or "")) or {}
                return "" if status == "sending" or not send_refusal(draft, rest, thread) else "closed"
            return "closed" if draft else "closed"
        if kind == "referral":
            rec = self.store.get(rest) or {}
            status = rec.get("status")
            return "" if status in ("pending", "working", None) and rec else (
                "approved" if status == "queued" else str(status or "closed"))
        if kind == "unsub":
            state = self.store.get(rest.rsplit(":", 1)[0]) or {}
            field_name = rest.rsplit(":", 1)[-1]
            rec = state.get(field_name) if field_name else state
            return "" if is_pending_unsub(rec) else "decided"
        return ""

    def refresh_digest(self) -> dict:
        """Strike off what is resolved in today's digest message (`digest`
        saved it): each item re-checked (`_item_outcome`), the header counts
        down, the message updated only when its text changed. Only a digest
        under 24 h old. Never raises."""
        try:
            rec = self.store.get(self.digest_key())
            if not rec or not rec.get("ts"):
                return {"ok": True, "action": "no_digest"}
            posted = _parse_time(rec.get("posted_at"))
            if posted is None or (self.now() - posted).total_seconds() > 24 * 3600:
                return {"ok": True, "action": "digest_too_old"}
            outcomes = {}
            for item in rec.get("items") or []:
                try:
                    outcomes[item.get("ref")] = self._item_outcome(item)
                except Exception as e:
                    self.log(kind="digest_refresh_skip", ref=item.get("ref"), error=type(e).__name__)
                    outcomes[item.get("ref")] = ""
            text, blocks = digest_message(rec.get("items") or [], outcomes=outcomes, now=self.now())
            if text == rec.get("rendered") and outcomes == (rec.get("outcomes") or {}):
                return {"ok": True, "action": "unchanged"}
            self.slack.update(rec["channel"], rec["ts"], text, blocks)
            rec.update(rendered=text, outcomes=outcomes, refreshed_at=_iso(self.now()))
            self.store.put(self.digest_key(), rec)
            self.log(kind="digest_refreshed", done=sum(1 for v in outcomes.values() if v),
                     waiting=sum(1 for v in outcomes.values() if not v))
            return {"ok": True, "action": "refreshed", "outcomes": outcomes}
        except Exception as e:
            self.log(kind="digest_refresh_failed", error=str(e)[:120] if isinstance(e, ReplyAgentError)
                     else type(e).__name__)
            return {"ok": False, "action": "refresh_failed"}

    def digest(self, apply: bool = False) -> dict:
        """`reply_agent digest` / EventBridge 07:00 UTC daily: ONE top-level
        message in #alerts, "☀️ Morning: N drafts waiting", one line per
        item (`digest_items`) linking to its thread; nothing at all when
        nothing waits. Dry unless `apply`. The drafts stay in their threads."""
        if apply:
            self.link_booked_meetings()
        items = self.digest_items()
        text, blocks = digest_message(items)
        result = {"ok": True, "action": "digest", "apply": apply, "count": len(items),
                  "header": text if items else "", "items": items, "posted": False}
        if items and apply:
            try:
                ts = self.slack.post(self.config.channel, text, blocks)
            except ReplyAgentError as e:
                result.update(ok=False, error=str(e))
            else:
                result.update(posted=True, link=slack_thread_link(self.config.channel, ts))
                # Kept so the message can strike items off as they resolve
                # (Luka, 2026-10-15: "these drafts waiting need to get updated
                # when they are resolved").
                try:
                    self.store.put(self.digest_key(), {"channel": self.config.channel, "ts": ts,
                                                       "posted_at": _iso(self.now()), "items": items,
                                                       "rendered": text})
                except Exception as e:
                    self.log(kind="digest_save_failed", error=type(e).__name__)
        by_type: dict[str, int] = {}
        for item in items:
            by_type[item["type"]] = by_type.get(item["type"], 0) + 1
        self.log(kind="digest", apply=apply, count=len(items), posted=result["posted"], by_type=by_type,
                 **({"error": result["error"]} if result.get("error") else {}))
        return result

    # follow-up dates (2026-10-08) -----------------------------------------

    def followups(self, apply: bool = False) -> dict:
        """The weekday 13:00 UTC run (EventBridge kind "followups"). Since
        2026-10-09 it is the chase (`chase`): a promised follow-up date is
        touch 1 of the chase (a DRAFT in the lead's thread, the original
        row's Notes "follow-up drafted", `follow_up.drafted_at`), then the
        cadence. Dry unless `apply`; idempotent."""
        return self.chase(apply=apply)

    def add_followup(self, lead: str, campaign_id: str, date_text: str, apply: bool = False) -> dict:
        """Register a follow-up promise made outside the agent (Luka: "I'll
        circle back next week" to Clint, 2026-10-07). An existing thread
        gets `follow_up`; else a minimal state (alerts channel, no Slack
        message until it is due: the daily run opens a compact parent then).
        Dry unless `apply`."""
        email = str(lead or "").strip().lower()
        try:
            due = date.fromisoformat(str(date_text)).isoformat()
        except ValueError:
            return {"ok": False, "action": "add_followup", "error": f"bad date {date_text!r}"}
        if not (email and campaign_id):
            return {"ok": False, "action": "add_followup", "error": "lead and campaign required"}
        state = self.store.get(self.thread_key(email))
        if is_opted_out(state):
            return {"ok": False, "action": "add_followup", "error": f"{email} unsubscribed: never followed up"}
        created = state is None
        if created:
            data = self.smartlead._call("GET", "/leads/", params={"email": email})
            if not isinstance(data, dict) or not data.get("id"):
                return {"ok": False, "action": "add_followup", "error": f"{email} is not a Smartlead lead"}
            name = " ".join(str(data.get(k) or "").strip() for k in ("first_name", "last_name")).strip()
            state = {"channel": self.config.channel, "thread_ts": None, "kind": "followup",
                     "campaign_id": str(campaign_id), "campaign_name": self.smartlead.campaign_name(campaign_id),
                     "lead_email": email, "lead_name": name or email, "lead_id": str(data["id"]),
                     "company_name": data.get("company_name"), "auto_sends": 0, "manual_sends": 0,
                     "processed_message_ids": [], "opened_at": _iso(self.now())}
        follow = {"date": due, "promised_at": _iso(self.now()), "source": "manual"}
        result = {"ok": True, "action": "add_followup", "apply": apply, "lead": email, "date": due,
                  "thread": "new (opened when due)" if created or not state.get("thread_ts")
                  else "existing", "campaign_name": state.get("campaign_name"),
                  "replaces": (state.get("follow_up") or {}).get("date")}
        if apply:
            state["follow_up"] = follow
            self.store.put(self.thread_key(email), state)
        self.log(kind="add_followup", lead=email, date=due, apply=apply, created=created)
        return result

    def _open_followup_parent(self, state: dict) -> None:
        """A thread-less follow-up (added by hand): the compact parent first."""
        m = events_mod._mrkdwn
        name, company = state.get("lead_name") or state["lead_email"], state.get("company_name")
        lane = lane_of(state.get("campaign_name")) or state.get("campaign_name") or ""
        head = (f"\U0001F5D3 *Follow-up due* · {m(name)}" + (f" ({m(company)})" if company else "")
                + (f" · {m(lane)}" if lane else ""))
        blocks = [_section(head)]
        title = f"Follow-up due: {name}"
        ts = self.slack.post(state.get("channel") or self.config.channel, title,
                             blocks + [_context(OBJECTION_HINT)])
        state.update(channel=state.get("channel") or self.config.channel, thread_ts=ts,
                     parent_blocks=blocks, title=title, kind=state.get("kind") or "followup")
        self.store.put(self.thread_key(state["lead_email"]), state)

    def _followup_turn(self, state: dict) -> dict:
        """A promised date's follow-up: touch 1 of the chase (2026-10-09)."""
        follow = state.get("follow_up") or {}
        return self._chase_turn(state, {"touch": 1, "from_date": follow.get("date")})

    # the chase (Luka, 2026-10-09; chase.py) ---------------------------------

    def chase(self, apply: bool = False, include_no_thread: bool | None = None) -> dict:
        """Every thread's chase planned (`chase.plan`). A touch due today is
        checked live first (`_chase_checks`: unsubscribed, a newer reply of
        theirs, a reply of ours still queued, our last SENT, a Cal.com
        booking) and then drafted for Luka's Send in the lead's thread
        (`_chase_turn`); never sent. Dry unless `apply` (dry = reads only: no
        model call, no Slack, no write). Each thread's chase fields and the
        Attio mirror are kept current under `apply`. `no_thread` (dry by
        default): leads with a Not Interested category and no thread."""
        started = time.monotonic()
        today = _et(self.now()).date().isoformat()
        items, emails = [], set()
        for key in self.store.list(f"{self.config.prefix}reply-threads/"):
            try:
                state = self.store.get(key) or {}
            except Exception as e:
                items.append({"lead": key, "action": f"skip: unreadable ({type(e).__name__})"})
                continue
            emails.add(str(state.get("lead_email") or "").lower())
            items.append(self._chase_thread(state, apply=apply, budget_left=time.monotonic() - started
                                            < chase_mod.RUN_BUDGET_S))
        no_thread = self._chase_no_thread(emails) if (not apply if include_no_thread is None
                                                      else include_no_thread) else []
        unchecked = [i for i in items if str(i.get("action")).startswith("skip: couldn't check")]
        unhandled = [i for i in items if i.get("new_reply_at")]
        alert = self._chase_check_alert(unchecked) if apply and unchecked else None
        self.log(kind="chase", apply=apply, threads=len(items),
                 due=sum(1 for i in items if i.get("action") in ("would draft", "drafted")),
                 drafted=sum(1 for i in items if i.get("action") == "drafted"),
                 failed=sum(1 for i in items if str(i.get("action")).startswith("failed")),
                 unchecked=len(unchecked), unhandled=len(unhandled),
                 **({"check_alert": alert} if alert is not None else {}))
        return {"ok": True, "action": "chase", "apply": apply, "today": today, "threads": items,
                "no_thread": no_thread}

    def _chase_unhandled_alert(self, state: dict, reply: dict) -> bool:
        """One ⚠️ in the lead's thread (top-level without one) for a REPLY
        Smartlead has and fast reply never handled; once per message id
        (`unhandled_alerted`). True when posted now. Never raises."""
        mid = _norm_id(reply.get("message_id")) or str(reply.get("time") or "")
        if not mid or mid in (state.get("unhandled_alerted") or []):
            return False
        email = state.get("lead_email") or ""
        when = _parse_time(reply.get("time"))
        who = events_mod._mrkdwn(state.get("lead_name") or email or "a lead")
        text = (f"⚠️ Smartlead shows a reply from {who}"
                + (f" at {events_mod._mrkdwn(_display_time(when))}" if when else "")
                + " that fast reply never got: reply in Smartlead. The chase waits.")
        try:
            self.slack.post(state.get("channel") or self.config.channel, text, [_section(text)],
                            thread_ts=state.get("thread_ts"))
        except ReplyAgentError as e:
            self.log(kind="slack_error", lead=email, error=str(e))
            return False
        state["unhandled_alerted"] = ((state.get("unhandled_alerted") or []) + [mid])[-PROCESSED_IDS_KEPT:]
        try:
            self.store.put(self.thread_key(email), state)
        except Exception as e:
            self.log(kind="chase_failed", lead=email, error=f"alert record {type(e).__name__}")
        self.log(kind="chase_unhandled_reply", lead=email)
        return True

    def _chase_check_alert(self, unchecked: list[dict]) -> bool:
        """One top-level #alerts line when the run could not check leads
        before drafting (a dead Cal.com key, Smartlead down): their touches
        wait, and it is visible (review 2026-10-09). True when posted."""
        reasons = sorted({str(i.get("action"))[len("skip: couldn't check "):] for i in unchecked})
        names = ", ".join(str(i.get("name") or i.get("lead")) for i in unchecked[:5]) + \
            (f" and {len(unchecked) - 5} more" if len(unchecked) > 5 else "")
        text = (f"⚠️ Chase: couldn't check {len(unchecked)} lead(s) before drafting their touch "
                f"({events_mod._mrkdwn('; '.join(reasons)[:300])}): {events_mod._mrkdwn(names)}. "
                "Nothing drafted for them; the next weekday run tries again.")
        try:
            self.slack.post(self.config.channel, text, [_section(text)])
            return True
        except ReplyAgentError as e:
            self.log(kind="slack_error", error=str(e))
            return False

    @staticmethod
    def _chase_label(p: dict) -> str:
        if p["status"] in chase_mod.TERMINAL:
            return f"no chase: {p['status']}"
        if p.get("pending"):
            return "skip: already drafted"
        if p["status"] == chase_mod.WAITING_ANSWER:
            return "skip: they wrote since"
        return "skip: not due"

    def _chase_thread(self, state: dict, *, apply: bool, budget_left: bool = True) -> dict:
        """One thread of the weekday run; the listing item."""
        now = self.now()
        email = str(state.get("lead_email") or "").lower()
        lane = lane_of(state.get("campaign_name"))
        item = {"lead": email, "name": state.get("lead_name"), "lane": lane}

        def done(p: dict, action: str, **extra) -> dict:
            used = chase_mod.used_links(state)
            key, url = chase_mod.touch_asset(p["touch"], lane, self.config.assets, used) \
                if p["touch"] and not p.get("pending") else (None, "")
            item.update(status=p["status"], touches_sent=p["sent"], touch=p["touch"], due=p["due"],
                        date=p["due"], why=p["why"], action=action,
                        would=chase_mod.touch_brief(p["touch"], key, url) if p["touch"] and not p.get("pending")
                        else "", **extra)
            return item

        p = chase_mod.plan(state, now)
        if is_opted_out(state):
            # Opted out (the unsubscribe package): never chased, never checked.
            if apply and email:
                p = self._chase_refresh(state, plan=p) or p
            return done(p, "no chase: opted out")
        if email and p["status"] == chase_mod.WAITING_ANSWER and state.get("campaign_id"):
            # Answered straight from Smartlead (not via Send)? Its SENT starts the cadence.
            sent = self._chase_smartlead_sent(state)
            if sent and sent > (chase_mod.our_last_email(state) or sent - timedelta(seconds=1)):
                state["smartlead_last_sent_at"] = _iso(sent)
                p = chase_mod.plan(state, now)
        if email and p["touch"] in (1, 2) and not p.get("pending") and state.get("campaign_id"):
            # The links our emails already carried (Bill Sisson, 2026-10-09: the
            # guest page was in our answer): the listing and Attio's next step
            # never name one again; `_chase_turn` reads them fresh too.
            urls = self._chase_sent_urls(state)
            if urls is not None:
                state["sent_urls"] = urls
        if not email or chase_mod.due_touch(state, now) is None:
            if apply and email:
                p = self._chase_refresh(state, plan=p) or p
            return done(p, self._chase_label(p))
        if not budget_left:
            return done(p, "skip: run time budget used (next run)")
        checks = self._chase_checks(state)
        if checks["error"]:
            return done(p, f"skip: couldn't check {checks['error']}")
        if checks["unsubscribed"] or checks["booked"]:
            status = chase_mod.STOPPED if checks["unsubscribed"] else chase_mod.BOOKED
            why = ("unsubscribed in Smartlead" if checks["unsubscribed"]
                   else f"booked on Cal.com ({checks['booked'].get('start')})")
            if apply:
                state.update(chase_status=status, chase_reason=why)
                self._chase_refresh(state, force=True)
            return done({**p, "status": status, "touch": None, "due": None, "why": why}, f"no chase: {why}")
        if checks["new_reply"]:
            # Nothing else sees it (review 2026-10-09): Smartlead has a reply
            # fast reply never got. One ⚠️ per message, under apply.
            alerted = self._chase_unhandled_alert(state, checks["new_reply"]) if apply else False
            return done(p, "skip: they replied since (fast reply never got it: reply in Smartlead)",
                        new_reply_at=checks["new_reply"].get("time"), alerted=alerted)
        if checks["queued"]:
            return done(p, "skip: a reply of ours is still queued in Smartlead")
        if checks["last_sent"]:
            state["smartlead_last_sent_at"] = _iso(checks["last_sent"])
            p = chase_mod.plan(state, now)
            if chase_mod.due_touch(state, now) is None:
                if apply:
                    p = self._chase_refresh(state, plan=p) or p
                return done(p, self._chase_label(p))
        if not apply:
            return done(p, "would draft", cal=checks["cal"])
        result = self._chase_turn(state, p, cal_note=checks["cal"])
        return done(p, result.get("action") or "failed", cal=checks["cal"],
                    **{k: result[k] for k in ("draft_id", "error") if result.get(k)})

    def _chase_checks(self, state: dict) -> dict:
        """Before ANY touch is drafted (Luka, 2026-10-09): Smartlead
        (unsubscribed; a REPLY newer than our last email the agent never
        handled; a reply of ours still queued; our last SENT) and Cal.com (a
        booking by their address). `error` names what could not be read:
        nothing is drafted blind."""
        email = str(state.get("lead_email") or "").lower()
        out = {"unsubscribed": False, "booked": None, "new_reply": None, "queued": False,
               "last_sent": None, "cal": "", "error": ""}
        try:
            data = self.smartlead._call("GET", "/leads/", params={"email": email})
        except ReplyAgentError as e:
            out["error"] = f"Smartlead ({str(e)[:100]})"
            return out
        data = data if isinstance(data, dict) else {}
        if data.get("is_unsubscribed"):
            out["unsubscribed"] = True
            return out
        lead_id, cid = state.get("lead_id") or data.get("id"), state.get("campaign_id")
        if not (lead_id and cid):
            out["error"] = "Smartlead (no lead or campaign id)"
            return out
        try:
            history = self.smartlead.history(str(cid), str(lead_id))
        except ReplyAgentError as e:
            out["error"] = f"Smartlead history ({str(e)[:100]})"
            return out
        out.update(chase_mod.history_facts(
            history, state.get("processed_message_ids") or [], known_sent=chase_mod.our_last_email(state),
            promised=_parse_time((state.get("follow_up") or {}).get("promised_at"))))
        try:
            spelled = str(data.get("email") or "").strip()
            out["booked"], out["cal"] = self._chase_booked(
                email, spelled if spelled.lower() == email else None)
            if not out["booked"]:
                # Booked under another address (Joel Worcester, 2026-10-19): their full name.
                out["booked"] = self._chase_booked_by_name(state)
        except Exception as e:
            out["error"] = "Cal.com (" + (str(e)[:100] if isinstance(e, cal_mod.CalError)
                                          else type(e).__name__) + ")"
        return out

    def _chase_smartlead_sent(self, state: dict) -> datetime | None:
        """Our latest SENT in Smartlead's history for this thread, or None
        (unreadable counts as none: the thread just keeps waiting)."""
        try:
            lead_id = state.get("lead_id") or self.smartlead.lead_id(state["lead_email"])
            if not lead_id:
                return None
            history = self.smartlead.history(str(state["campaign_id"]), str(lead_id))
        except Exception as e:
            self.log(kind="chase_history", lead=state.get("lead_email"), error=type(e).__name__)
            return None
        return chase_mod.history_facts(history)["last_sent"]

    def _chase_sent_urls(self, state: dict) -> list[str] | None:
        """Every link in our SENT bodies in Smartlead's history for this
        thread (`chase.sent_urls`), or None when it can't be read (the
        record's last `sent_urls` stand)."""
        try:
            lead_id = state.get("lead_id") or self.smartlead.lead_id(state["lead_email"])
            if not lead_id:
                return None
            history = self.smartlead.history(str(state["campaign_id"]), str(lead_id))
        except Exception as e:
            self.log(kind="chase_history", lead=state.get("lead_email"), error=type(e).__name__)
            return None
        return chase_mod.sent_urls(history)

    def _chase_booked(self, email: str, as_given: str | None = None) -> tuple[dict | None, str]:
        """(the booking that stops the chase or None, "checked" / "not
        checked (...)"). `cal.Cal.bookings_for` with CAL_API_KEY (it asks
        for the address as given and lower-cased: `as_given` is Smartlead's
        own spelling, review 2026-10-09), else GET /v2/bookings here
        (`chase.cal_bookings`)."""
        now = self.now()
        finder = getattr(cal_mod.Cal, "bookings_for", None)
        key = self.config.cal_key or self.config.cal_api_key
        if finder is not None and key:
            try:
                rows = cal_mod.Cal(self.http, key=key).bookings_for(as_given or email)
                return chase_mod.booked(rows, email, now), "checked"
            except Exception as e:
                self.log(kind="chase_cal", lead=email, via="bookings_for", error=type(e).__name__)
        if not self.config.cal_api_key:
            return None, "not checked (no CAL_API_KEY)"
        rows = chase_mod.cal_bookings(self.http, self.config.cal_api_key, email)
        return chase_mod.booked(rows, email, now), "checked"

    def _chase_booked_by_name(self, state: dict) -> dict | None:
        """An upcoming accepted Cal.com booking whose attendee has this
        lead's full name (two words at least), or None."""
        from . import bookings as bookings_mod
        name = bookings_mod.norm_name(state.get("lead_name"))
        key = self.config.cal_key or self.config.cal_api_key
        if len(name.split()) < 2 or not key:
            return None
        now = self.now()
        for b in cal_mod.Cal(self.http, key=key).bookings_by_name(state.get("lead_name")):
            start = _parse_time(b.get("start") or b.get("startTime"))
            names = [bookings_mod.norm_name(a.get("name")) for a in b.get("attendees") or [] if isinstance(a, dict)]
            if str(b.get("status") or "").lower() in ("accepted", "upcoming") and start and start > now \
                    and name in names:
                return b
        return None

    def _chase_turn(self, state: dict, p: dict, *, cal_note: str = "") -> dict:
        """One touch, a DRAFT with Send in the lead's thread (a compact
        "Follow-up due" parent first when the thread has none); never sent.
        The model writes the words (`chase.TOUCH_INSTRUCTIONS` + the touch's
        own section); code makes the text carry what the touch must."""
        email = state["lead_email"]
        touch = int(p["touch"])
        self._row = {}
        if is_opted_out(state) or chase_mod.unsub_pending(state):
            # Never a touch for a lead who opted out, or while Luka decides (2026-10-09).
            return {"action": "skip: opted out" if is_opted_out(state) else "skip: Unsubscribe? card pending"}
        if not state.get("thread_ts"):
            try:
                self._open_followup_parent(state)
            except ReplyAgentError as e:
                return {"action": "failed", "error": str(e)}
        name = state.get("lead_name") or email
        ev = {"lead_email": email, "lead_name": state.get("lead_name"),
              "campaign_id": state.get("campaign_id"), "campaign_name": state.get("campaign_name"),
              "smartlead": {"lead_id": state.get("lead_id")}, "is_positive": True,
              "force_draft": True, "followup": True, "chase_touch": touch}
        try:
            ctx = self._gather(ev, state)
            lane = ctx["lane"]
            # Never a link an email of ours already carried (Bill Sisson,
            # 2026-10-09): this chase's touches + every link in our SENT bodies.
            assets = without_video(self.config.assets) \
                if lane == "sales" and self.config.pointer \
                and state.get("replier_level") in pointer_mod.REPLIER_LEVELS else self.config.assets
            key, url = chase_mod.touch_asset(touch, lane, assets,
                                             chase_mod.used_links(state, ctx.get("sent_urls")))
            last = chase_mod.our_last_email(state)
            messages = build_messages(
                pack=load_pack(self.config.context_dir, lane), assets=assets, lane=lane,
                asset=(key, url), campaign_name=ctx["campaign_name"], lead={}, thread=ctx["thread"],
                reply_text=ctx["reply_text"], reply_class=None, now=self.now(),
                instructions=chase_mod.TOUCH_INSTRUCTIONS,
                extra=chase_mod.touch_prompt(touch, key, url, from_date=p.get("from_date"),
                                             last_email=_sheet_time(last)[:10] if last else None),
                companies=turn_companies(state=state))
            out, usage = self.model.complete_json(messages, chase_mod.TOUCH_SCHEMA, "chase_touch")
            self._row["company_names"] = turn_companies(state=state)
            short_names(out, self._row["company_names"])
            opening = chase_mod.finish_text(str(out.get("reply_text") or ""), touch, url, key)
            if not opening:
                raise ReplyAgentError("the model wrote no touch")
            # Every touch but the last drives to a booked call (Luka, 2026-10-13):
            # his open times, the booking link, "or send me your calendar link",
            # exactly as a reply offers them; Send refreshes stale times.
            # A touch carries no Attio ids: the lead is found by email (read-only),
            # so the times are in their zone, not always ET (Brittany, MI, offered
            # 8:30am ET, 2026-10-19). The zone rides on `offered`, so Send's refresh
            # of stale times uses it too.
            avail = self.availability(lane, email, lead_tz=cal_mod.lead_zone(
                self._safe_crm(self._with_crm_ids(ev)))) \
                if touch < chase_mod.MAX_TOUCHES else {"block": "", "offered": None, "link": ""}
        except ReplyAgentError as e:
            return {"action": "failed", "error": self._fail(state, str(e))["error"]}
        except Exception as e:
            return {"action": "failed", "error": self._fail(state, f"unexpected {type(e).__name__}")["error"]}
        # The times first, then the academy line (Luka, 2026-10-13: "put the in
        # the mean time AFTER the calendar pieces").
        text = compose(opening, "\n\n".join(p for p in (avail["block"] if avail["link"] else "",
                                                       chase_mod.code_line(key, url)) if p))
        unchecked = bool(cal_note) and cal_note != "checked"
        reasons = ([f"chase touch {touch}: draft only"]
                   + text_guards(text, intent="later", asset_value="",
                                 allowed_links=lane_allowed_links(lane, self.config.assets),
                                 model_text=str(out.get("reply_text") or ""),
                                 company_names=self._row.get("company_names"))
                   + chase_mod.touch_problems(opening, touch) + ([f"Cal.com {cal_note}"] if unchecked else [])
                   + (["the model wrote the academy link itself"] if chase_mod.code_line(key, url)
                      and url in str(out.get("reply_text") or "") else [])
                   + (["no times offered (no booking link for this lane)"]
                      if touch < chase_mod.MAX_TOUCHES and not avail["link"] else []))
        why = " ".join(str(out.get("why") or "").split())[:160]
        result = self._deliver(ev, state, ctx, text=text, intent=f"chase touch {touch}",
                               reason=why + (" · Cal.com not checked" if unchecked else ""), reasons=reasons,
                               base={"touch": touch, "lane": lane, "usage": usage, "asset": key},
                               first=_first_name(name), name=name,
                               offered=avail["offered"] if avail["link"] else None)
        if not result.get("draft_id"):
            return {"action": "failed", "error": "no Smartlead ids to answer with (posted without Send)"}
        at = _iso(self.now())
        try:
            fresh = self.store.get(self.thread_key(email)) or state
        except Exception:
            fresh = state
        fresh.setdefault("chase_touches", []).append(
            {"touch": touch, "draft_id": result["draft_id"], "drafted_at": at, "asset": url or None,
             "asset_key": key, "from_date": p.get("from_date"),
             "answer_at": p.get("answer_at") or fresh.get("chase_answer_at")})
        if ctx.get("sent_urls") is not None:
            fresh["sent_urls"] = ctx["sent_urls"]
        follow = fresh.get("follow_up") or {}
        if p.get("from_date") and follow.get("date"):
            follow.update(drafted_at=at, draft_id=result["draft_id"])
        try:
            draft = self.store.get(self.draft_key(result["draft_id"])) or {}
            if draft:
                draft["chase_touch"] = touch
                self.store.put(self.draft_key(result["draft_id"]), draft)
        except Exception as e:
            self.log(kind="chase_failed", lead=email, error=f"draft record {type(e).__name__}")
        self._chase_refresh(fresh, force=True)
        if p.get("from_date"):
            self._note_row(follow.get("sheet_row"), follow.get("sheet_notes"), "follow-up drafted")
        self.log(kind="chase_touch", lead=email, touch=touch, draft=result["draft_id"], asset=key,
                 usage=usage)
        return {"action": "drafted", "draft_id": result["draft_id"], "touch": touch}

    def _chase_refresh(self, state: dict, *, plan: dict | None = None, sent_draft: str | None = None,
                       sent_at: str | None = None, force: bool = False, sync: bool = True) -> dict | None:
        """Recompute one thread's chase and keep it on the record (`touch`,
        `chase_status`, `chase_next_due`, `chase_next_step`, `last_touch_at`)
        and in the Attio mirror when anything changed. After a reply, a
        send (`sent_draft`: a touch went out), a draft, a run. Never raises."""
        email = state.get("lead_email")
        if not email:
            return None
        try:
            before = state.get("chase_status")
            marked = chase_mod.mark_sent(state, sent_draft, sent_at or _iso(self.now())) if sent_draft else False
            p = plan if plan is not None and not marked else chase_mod.plan(state, self.now())
            brief = ""
            if p["touch"] and not p.get("pending"):
                used = chase_mod.used_links(state)
                key, url = chase_mod.touch_asset(p["touch"], lane_of(state.get("campaign_name")),
                                                 self.config.assets, used)
                brief = chase_mod.touch_brief(p["touch"], key, url, with_url=False)
            if chase_mod.apply_plan(state, p, brief) or marked or force:
                self.store.put(self.thread_key(email), state)
                if chase_mod.NO_ANSWER in (p["status"], before) and state.get("thread_ts"):
                    # touch 4 unanswered: ⚪ (tab 13); and back out of it
                    # (review 2026-10-09: the reaction is the only thing that
                    # reads the chase status). A no-op when it already matches.
                    self._sync_thread_reaction(state)
                if sync:
                    self._chase_sync(state)
            return p
        except Exception as e:
            self.log(kind="chase_failed", lead=email, error=type(e).__name__)
            return None

    def _chase_on_reply(self, ev: dict, email: str, result: dict) -> None:
        """Any human reply resets the chase to touch 0 (Luka, 2026-10-09);
        its reading picks the branch (`chase.status_after_reply`).
        Duplicates, auto-replies, empty and quiet replies leave it alone.
        Never raises."""
        if not email or ev.get("is_auto_reply") or ev.get("redraft") \
                or result.get("action") in chase_mod.QUIET_ACTIONS or result.get("ok") is False:
            # A failed turn (review 2026-10-09) changes no status: its reply
            # is on the record (`last_reply_at`), so the plan waits on our
            # answer, and a sticky "Closed - said no" is kept.
            return
        try:
            state = self.store.get(self.thread_key(email))
        except Exception:
            return
        if not state:
            return
        try:
            status = chase_mod.status_after_reply(result, ev, state)
        except Exception as e:
            self.log(kind="chase_failed", lead=email, error=type(e).__name__)
            return
        prior = state.get("chase_status")
        state.update(chase_status=status, chase_reset_at=_iso(self.now()))
        if status == chase_mod.STOPPED:
            opted = chase_mod.is_opted_out(state) or result.get("action") in chase_mod.OPTED_OUT_ACTIONS
            state.setdefault("chase_reason", "unsubscribed (opted out)" if opted else "they said no again")
        # The Attio mirror is written once, by the reply turn's own hook
        # (`_lead_lists_reply`, right after this), from the same plan.
        self._chase_refresh(state, force=True, sync=False)
        if prior == chase_mod.NO_ANSWER and state.get("thread_ts"):
            # A reply after touch 4 re-colours the parent (review 2026-10-09:
            # it stayed ⚪); a no-op when it already matches.
            self._sync_thread_reaction(state)

    def _chase_sync(self, state: dict) -> None:
        """The Attio mirror (`lead_lists.sync_lead`, another package): touch,
        next step, its due date, chase status, last touch. Skipped on dev
        fixtures (dev has no Attio) and when the module is not there. Never
        raises."""
        sync = getattr(self, "chase_lead_sync", None)   # test seam
        try:
            if sync is not None:
                sync(state, email=state.get("lead_email"), extra=chase_mod.sync_extra(state))
            else:
                # The same switch as every other list write (`config.lead_lists`:
                # an Attio key, no DEV_FIXTURES, LEAD_LISTS not off).
                self._lead_lists(state, str(state.get("lead_email") or ""), **chase_mod.sync_extra(state))
        except Exception as e:
            self.log(kind="chase_sync_failed", lead=state.get("lead_email"), error=type(e).__name__)

    def _chase_no_thread(self, thread_emails: set) -> list[dict]:
        """Leads whose reply was read Not Interested but who have no thread
        (a hard no stays quiet): Stopped, never chased. Auto-replies are not
        listed."""
        out = []
        try:
            keys = self.store.list(f"{self.config.prefix}reply-categories/")
        except Exception as e:
            return [{"lead": "reply-categories/", "action": f"skip: unreadable ({type(e).__name__})"}]
        for key in keys:
            email = urllib.parse.unquote(key.rsplit("/", 1)[-1]).removesuffix(".json").lower()
            if email in thread_emails:
                continue
            try:
                record = self.store.get(key) or {}
            except Exception:
                continue
            if any(isinstance(v, dict) and str(v.get("id")) == "3" for v in record.values()):
                out.append({"lead": email, "status": chase_mod.STOPPED,
                            "action": "no chase: said no, no thread (never chased)"})
        return out

    # Smartlead categories (Luka, 2026-10-08) --------------------------------

    def category_key(self, email: str) -> str:
        return (f"{self.config.prefix}reply-categories/"
                f"{urllib.parse.quote(str(email).strip().lower(), safe='')}.json")

    def _maybe_category(self, ev: dict, email: str, result: dict) -> dict | None:
        """Set the lead's Smartlead category from this turn's reading. Only
        an empty category or one we wrote is changed (a human's choice
        stands). Off unless SMARTLEAD_CATEGORY_WRITES=on; never raises."""
        if not self.config.category_writes:
            return None
        wanted = self._row.get("category_override") or category_for(
            self._row.get("intent"), result.get("booking_kind"), bool(result.get("booked")),
            ev.get("reply_class"))
        cid = str(ev.get("campaign_id") or "").strip()
        if not wanted or not cid:
            return None
        return self.apply_category(email, cid, wanted)

    def apply_category(self, email: str, cid: str, wanted: int) -> dict:
        """Set `wanted` on the lead in campaign `cid` unless the category
        there was set by someone else (empty or ours only); remember ours."""
        out = {"id": wanted, "name": SMARTLEAD_CATEGORIES.get(wanted), "written": False}
        try:
            lead_id, current = self.smartlead.lead_categories(email)
            if not lead_id or cid not in current:
                out["why"] = "not a lead of this campaign"
                return out
            ours = self.store.get(self.category_key(email)) or {}
            mine = (ours.get(cid) or {}).get("id")
            now_set = current.get(cid)
            if now_set == wanted:
                out["why"] = "already set"
            elif now_set is not None and now_set != mine:
                out.update(why="kept: set by someone else", current=now_set)
            elif wanted in AUTO_CATEGORIES and now_set in HUMAN_CATEGORIES:
                out.update(why="kept: a person's reply outranks an auto-reply", current=now_set)
            elif wanted == 1 and now_set == 2:
                out.update(why="kept: Meeting Request", current=now_set)
            else:
                out["written"] = self.smartlead.set_category(cid, lead_id, wanted)
                if out["written"]:
                    ours[cid] = {"id": wanted, "at": _iso(self.now())}
                    self.store.put(self.category_key(email), ours)
        except Exception as e:
            out["why"] = "failed: " + (str(e)[:120] if isinstance(e, ReplyAgentError)
                                       else type(e).__name__)
            self.log(kind="category_failed", lead=email, error=out["why"])
        return out

    def handle_category(self, ev: dict) -> dict:
        """The backfill entry point (`backfill-categories --apply`): one
        lead, one campaign, one category, the same empty-or-ours rule."""
        email = str(ev.get("lead_email") or "").strip().lower()
        cid = str(ev.get("campaign_id") or "").strip()
        try:
            wanted = int(ev.get("category_id"))
        except (TypeError, ValueError):
            wanted = 0
        if not (email and cid and wanted in SMARTLEAD_CATEGORIES):
            result = {"ok": False, "action": "bad_category_event"}
        elif not self.config.category_writes:
            result = {"ok": False, "action": "category_writes_off"}
        else:
            result = {"ok": True, "action": "category_backfill",
                      "category": self.apply_category(email, cid, wanted)}
        self.log(kind="category_backfill", lead=email, campaign=cid, **result)
        return result

    # referrals (Luka, 2026-10-08) -------------------------------------------

    def referral_key(self, email: str) -> str:
        return (f"{self.config.prefix}referrals/"
                f"{urllib.parse.quote(str(email).strip().lower(), safe='')}.json")

    def _maybe_referral(self, ev: dict, email: str) -> list[str]:
        """Sheet notes for the referral cards this reply produced. Off until
        referral campaigns are configured; never raises, never blocks."""
        if not self.config.referral_campaigns or not referral_candidate(ev, email):
            return []
        try:
            return self._referrals(ev, email)
        except Exception as e:
            reason = str(e) if isinstance(e, ReplyAgentError) else type(e).__name__
            self.log(kind="referral_failed", lead=email, error=reason)
            return []

    def handle_referral(self, ev: dict) -> dict:
        """The backfill entry point: the referral flow alone for one past
        reply (no thread, no sheet row)."""
        email = str(ev.get("lead_email") or "").strip().lower()
        self._row = {}
        notes = self._maybe_referral(ev, email) if email else []
        result = {"ok": True, "action": "referral_backfill", "notes": notes,
                  "referrals": list(self._row.get("referrals") or [])}
        self.log(kind="referral_backfill", lead=email, posted=len(result["referrals"]))
        return result

    def _full_name(self, ev: dict, email: str) -> str:
        """X's first + last name (Luka: "Dana Podcast suggested..."): the CRM
        name unless it is one word or ends in an initial, then Smartlead's
        first_name + last_name."""
        name = str(ev.get("lead_name") or "").strip()
        parts = name.split()
        if len(parts) >= 2 and len(parts[-1].rstrip(".")) > 1:
            return name
        try:
            data = self.smartlead._call("GET", "/leads/", params={"email": email})
        except ReplyAgentError:
            data = None
        if isinstance(data, dict):
            full = " ".join(str(data.get(k) or "").strip() for k in ("first_name", "last_name")).strip()
            if len(full.split()) >= 2:
                return full
        return name or email

    def _referrals(self, ev: dict, email: str) -> list[str]:
        extract = self._extract(ev, email)   # cached: one call per reply
        if extract is None:
            return []
        out, usage, text = extract["out"], extract["usage"], extract["text"]
        x_name = ev.get("lead_name") or email
        company = ev.get("company_name") or ""
        refs = [r for r in (out.get("referrals") or []) if isinstance(r, dict)][:3]
        notes, posted, skipped = [], [], []
        lane = self._original_lane(ev)
        left_date = out.get("left_date")
        stale = referrals_mod.stale_left(left_date, _parse_time(ev.get("reply_time")) or self.now())
        for ref in refs:
            why = referrals_mod.qualify(ref, original_email=email)
            y_email = str(ref.get("email") or "").strip()
            if not why and stale:
                # Luka, 2026-10-09: X left over 90 days ago (a years-old
                # auto-reply): no lookup, no rewrite, no card. A `stale` record
                # keeps a second auto-reply from X from posting one.
                note = (f"Referral not pursued: {x_name} left {left_date}, "
                        f"over {referrals_mod.STALE_LEFT_DAYS} days ago")
                if note not in notes:
                    notes.append(note)
                skipped.append({"email": y_email, "kind": ref.get("kind"), "why": f"left {left_date}"})
                self.log(kind="referral_stale", lead=email, y=y_email, left_date=left_date)
                try:
                    if not self.store.get(self.referral_key(y_email)):
                        self.store.put(self.referral_key(y_email), {
                            "y_email": y_email, "y_name": str(ref.get("name") or "").strip(),
                            "x_email": email, "x_name": x_name, "company": company, "kind": ref.get("kind"),
                            "status": "stale", "left_date": left_date, "created_at": _iso(self.now())})
                except Exception as e:
                    self.log(kind="referral_failed", lead=email, error=f"stale record {type(e).__name__}")
                continue
            if not why and lane not in self.config.referral_lanes:
                # Personal lane (Luka, 2026-10-08): noted, never pursued. No
                # Exa, no rewrite, no card.
                y_name = str(ref.get("name") or "").strip()
                who = f"{y_name} <{y_email}>" if y_name else y_email
                notes.append(f"Referral not pursued ({'personal lane' if lane else 'no lane'}): {who}")
                skipped.append({"email": y_email or None, "kind": ref.get("kind"),
                                "why": f"lane {lane or 'unknown'} not in REFERRAL_LANES"})
                continue
            if not why and self.store.get(self.referral_key(y_email)):
                why = "card already posted"
            if not why and self._smartlead_has(y_email):
                why = "already a Smartlead lead"
            if why:
                skipped.append({"email": y_email or None, "kind": ref.get("kind"), "why": why})
                continue
            rec = self._referral_card(ev, email, self._full_name(ev, email), company, out, ref, text)
            notes.append(f"Referral \u2192 {rec['y_name'] or y_email} card posted")
            posted.append(rec["y_email"])
        self._row["referrals"] = posted
        self._row["referral_skipped"] = skipped
        self.log(kind="referral", lead=email, found=len(refs), posted=len(posted),
                 skipped=skipped, usage=usage)
        return notes

    def _original_lane(self, ev: dict) -> str | None:
        """The lane of the campaign X was emailed from: this turn's lane when
        the reply was answered, else the event's campaign name, else one
        Smartlead read."""
        lane = self._row.get("lane") or lane_of(ev.get("campaign_name"))
        if lane:
            return lane
        cid = str(ev.get("campaign_id") or "").strip()
        if not cid:
            return None
        try:
            return lane_of(self.smartlead.campaign_name(cid))
        except ReplyAgentError:
            return None

    def _smartlead_has(self, email: str) -> bool:
        try:
            return bool(self.smartlead.lead_id(email))
        except ReplyAgentError as e:
            if "-> 404" in str(e):
                return False
            raise

    def _apify_client(self):
        if self._apify is None and self.config.apify_token:
            apify_mod = referrals_mod.finder_modules()[0]
            self._apify = apify_mod.ApifyClient(self.config.apify_token, poll_s=3)
        return self._apify

    def _with_crm_ids(self, ev: dict) -> dict:
        """The event with `person_id` / `company_id` from Attio by the lead's
        email when it has none (a replay rebuilt from Smartlead). Read-only;
        unchanged in dev, on a miss or on any failure."""
        email = str(ev.get("lead_email") or "").strip().lower()
        if ev.get("person_id") or not email:
            return ev
        try:
            attio = self._attio_reader()
            person = attio.resolve_by("people", "email_addresses", email) if attio is not None else None
        except Exception as e:
            self.log(kind="crm_ids", lead=email, error=type(e).__name__)
            return ev
        if not person:
            return ev
        company = ((person.get("values") or {}).get("company") or [{}])[0].get("target_record_id")
        return {**ev, "person_id": person["id"]["record_id"], **({"company_id": company} if company else {})}

    def _attio_reader(self):
        """Read-only Attio (never writes); None in dev (no Attio there)."""
        if self._attio_read_factory:
            return self._attio_read_factory()
        if self.config.dev_fixtures:
            return None
        from .attio import Attio
        return Attio(dry_run=True)

    def _x_company(self, company_id: str | None, x_email: str | None,
                   y_email: str | None = None) -> tuple[str | None, str | None]:
        """(company record id, its LinkedIn page) for X's company. The event's
        company id when it has one; else X's Attio person by X's email ->
        their company; else the company whose domain is X's (then Y's)
        email domain. (None, None) when nothing matches or in dev. Read-only
        (backfilled referrals carry no Attio ids, 2026-10-08)."""
        try:
            attio = self._attio_reader()
            if attio is None:
                return company_id, None
            from .attio import Attio
            cid = company_id
            if not cid and x_email:
                person = attio.resolve_by("people", "email_addresses", str(x_email).strip().lower())
                refs = ((person or {}).get("values") or {}).get("company") or []
                cid = (refs[0] or {}).get("target_record_id") if refs else None
            record = attio.by_ids("companies", [cid]).get(cid) if cid else None
            if record is None:
                for address in (x_email, y_email):
                    domain = str(address or "").strip().lower().rpartition("@")[2]
                    if domain:
                        record = attio.resolve_by("companies", "domains", domain)
                        if record:
                            break
            if record is None:
                return company_id, None
            return Attio.record_id(record), Attio.value(record, "linkedin")
        except Exception as e:
            self.log(kind="title_lookup", step="company", error=type(e).__name__)
            return company_id, None

    def _attio_person(self, email: str, name: str, company_id: str | None) -> dict | None:
        """Y already in Attio (read-only): by Y's email, else the single
        same-name person at X's company (the pipeline's name + company rule,
        the one banking uses; the finder saves people without emails)."""
        attio = self._attio_reader()
        if attio is None:
            return None
        person = attio.resolve_by("people", "email_addresses", str(email or "").strip().lower())
        if person is None and name and company_id:
            from .resolve import Resolver
            company = attio.by_ids("companies", [company_id]).get(company_id)
            domain = str(email or "").strip().lower().rpartition("@")[2]
            if company and domain:
                resolver = Resolver(attio)
                resolver.remember_company(domain, company)
                found = resolver.person(name=name, company_domain=domain, name_match=True)
                if found.matched_by == "name_company" and not found.needs_review:
                    person = found.record
        return person

    def _title_for(self, name: str, company: str, email: str,
                   company_linkedin: str | None = None, company_id: str | None = None
                   ) -> tuple[str, str, str | None]:
        """(title, source, level from Attio). Dev: the fixture's job title
        for a test inbox. Then Attio (free: Y by email, else the one
        same-name person at X's company), then the people finder's LinkedIn
        source (one named person at X's company page), then one Exa search;
        '' when nothing names them."""
        if self.config.dev_fixtures:
            lead = dev_fixtures.lookup(email)
            if lead and lead.get("job_title"):
                return str(lead["job_title"]), "dev_fixture", None
        try:
            person = self._attio_person(email, name, company_id)
        except Exception as e:
            person = None
            self.log(kind="title_lookup", source="attio", error=type(e).__name__)
        if person is not None:
            from .attio import Attio
            title = str(Attio.value(person, "job_title") or "").strip()
            level = Attio.value(person, "target_level")
            self.log(kind="title_lookup", source="attio", found=bool(title or level), usd=0)
            if title or level in referrals_mod.LEVELS:
                return title, "attio", level if level in referrals_mod.LEVELS else None
        if name and (self.config.apify_token or self._apify is not None):
            found = referrals_mod.linkedin_title(
                self._apify_client(), name=name, company_name=company,
                company_linkedin=company_linkedin)
            self.log(kind="title_lookup", source="linkedin", status=found["status"],
                     usd=found["usd"], items=found["items"], found=bool(found["title"]),
                     rejected=found.get("rejected") or [])
            if found["title"]:
                return found["title"], "linkedin", None
        if not (self.config.exa_key and name):
            return "", "none", None
        try:
            status, data = self.http.call(
                "POST", EXA_URL, timeout=20, headers={"x-api-key": self.config.exa_key},
                body={"query": f"{name} {company}".strip(), "numResults": 5,
                      "contents": {"text": {"maxCharacters": 300}}})
        except Exception as e:
            self.log(kind="exa_failed", error=type(e).__name__)
            return "", "exa_error", None
        if not 200 <= status < 300 or not isinstance(data, dict):
            self.log(kind="exa_failed", error=f"http {status}")
            return "", "exa_error", None
        title = referrals_mod.title_from_results(data.get("results") or [], name, company)
        return title, ("exa" if title else "exa_none"), None

    def _originals(self, ev: dict, email: str) -> tuple[list[dict], str, list[str]]:
        """The email(s) X received in this campaign, oldest first, the
        campaign name, and every link they carried."""
        cid = str(ev.get("campaign_id") or "")
        sl = ev.get("smartlead") or {}
        lead_id = sl.get("lead_id") or (self.smartlead.lead_id(email) if cid else None)
        name = ev.get("campaign_name") or (self.smartlead.campaign_name(cid) if cid else "")
        if not (cid and lead_id):
            return [], name or "", []
        history = self.smartlead.history(cid, str(lead_id))
        sent = sorted((h for h in history if str(h.get("type") or "").upper() == "SENT"
                       and h.get("time")), key=lambda h: str(h.get("time")))
        originals = [{"subject": h.get("subject") or "", "time": h.get("time"),
                      "text": html_to_text(h.get("email_body"))[:MAX_MESSAGE_CHARS]} for h in sent]
        links = sorted({m.group(0).rstrip(".,;:!?") for o in originals
                        for m in _URL.finditer(o["text"])})
        return originals, name or "", links

    def _rewrite(self, rec: dict, originals: list[dict], links: list[str], reply_text: str
                 ) -> tuple[dict, list[str], dict]:
        lane = rec.get("lane")
        pack = load_pack(self.config.context_dir, lane if lane in LANES else None)
        system = "\n\n".join(["# Context pack"] + [f"## {n}\n\n{t}" for n, t in pack]
                               + ["# Instructions\n\n" + referrals_mod.REWRITE_INSTRUCTIONS])
        opening = referrals_mod.opening_for(rec["y_name"], rec["x_name"])
        lines = [f"Today: {self.now().strftime('%A %Y-%m-%d')}",
                 f"X (the original lead): {rec['x_name']} <{rec['x_email']}> at "
                 f"{short_company_name(rec['company']) or rec['company']}",
                 *([company_line([rec["company"]])] if company_line([rec.get("company")]) else []),
                 f"X left the company: {'yes' if rec['original_left'] else 'no'}"
                 f" · referral kind: {rec['kind']} (context only: never mention it)",
                 f'Open the body with exactly: "{opening}"',
                 f"X's reply, verbatim:\n{reply_text[:2000]}", "",
                 f"Y (the new person): {rec['y_name'] or 'name unknown'} <{rec['y_email']}>"
                 f" · title: {rec['title'] or 'unknown'} · level: {rec['level'] or 'unknown'}"
                 f" · handles: {rec['scope'] or 'not stated'}",
                 f"Original campaign: {rec['original_campaign'] or 'unknown'} (lane {lane or 'unknown'})",
                 "Links you may use: " + (", ".join(links) if links else "none"), "",
                 "## The email(s) X received, oldest first"]
        if not originals:
            lines.append("(the original email could not be read)")
        for i, o in enumerate(originals, 1):
            lines += [f"### {i} · subject \"{o['subject']}\"", o["text"], ""]
        lines.append("Return the JSON object.")
        messages = [{"role": "system", "content": system},
                    {"role": "user", "content": "\n".join(lines)}]
        allowed = set(links) | cal_mod.asset_links(self.config.assets)
        usage: dict = {}
        out: dict = {}
        problems: list[str] = []
        for attempt in range(2):
            out, usage = self.model.complete_json(messages, referrals_mod.REWRITE_SCHEMA,
                                                  "referral_rewrite")
            short_names(out, [rec.get("company")], keys=("subject", "body", "bump"))
            problems = self._rewrite_problems(out, allowed, originals, opening=opening,
                                              company_names=[rec.get("company")])
            if not problems:
                break
            messages = messages + [{"role": "assistant", "content": json.dumps(out)},
                                   {"role": "user", "content": "That failed these checks: "
                                    + "; ".join(problems) + ". Fix them and return the JSON object."}]
        return out, problems, usage

    @staticmethod
    def _rewrite_problems(out: dict, allowed: set, originals: list[dict], *, opening: str = "",
                          company_names=None) -> list[str]:
        problems = []
        subject, body, bump = (str(out.get(k) or "").strip() for k in ("subject", "body", "bump"))
        problems += referrals_mod.rewrite_text_problems(body, bump, opening=opening)
        if not originals:
            problems.append("the original email could not be read")
        if not subject or len(subject) > 120 or subject.lower().startswith("re:"):
            problems.append("subject missing, too long or starts with Re:")
        for label, text in (("email", body), ("bump", bump)):
            for p in text_guards(text, intent="other", asset_value="", allowed_links=allowed,
                                 company_names=[n for n in company_names or [] if n]):
                problems.append(f"{label}: {p}")
            if _CLOCK.search(text):
                problems.append(f"{label}: names a time (it would be stale when it sends)")
        return problems

    def _referral_card(self, ev: dict, email: str, x_name: str, company: str, out: dict,
                       ref: dict, reply_text: str) -> dict:
        y_email = str(ref.get("email")).strip()
        y_name = str(ref.get("name") or "").strip() or referrals_mod.name_from_address(y_email)
        parts = y_name.split()
        company_id, company_page = self._x_company(ev.get("company_id"), email, y_email)
        title, title_source, attio_level = self._title_for(y_name, company, y_email, company_page,
                                                           company_id)
        level = referrals_mod.level_for(title) or attio_level
        originals, original_campaign, links = self._originals(ev, email)
        names = referrals_mod.campaign_names(self.config.referral_env)
        rec = {"y_email": y_email, "y_name": y_name, "first_name": parts[0] if parts else "",
               "last_name": " ".join(parts[1:]), "title": title, "title_source": title_source,
               "level": level, "campaign_name": names.get(level or "", ""),
               "scope": ref.get("scope"), "kind": ref.get("kind"),
               "original_left": bool(out.get("original_left")), "return_date": out.get("return_date"),
               "x_email": email, "x_name": x_name, "company": company,
               "company_id": company_id, "company_linkedin": company_page,
               "person_id": ev.get("person_id"),
               "original_campaign": original_campaign, "original_campaign_id": ev.get("campaign_id"),
               "lane": lane_of(original_campaign), "reply_snippet": " ".join(their_words(ev, reply_text).split())[:240],
               "status": "pending", "created_at": _iso(self.now())}
        rewrite, problems, usage = self._rewrite(rec, originals, links, reply_text)
        # No opt-out line on any email (Luka 2026-10-21): any copy the model
        # wrote is stripped, so the card shows exactly what is sent.
        rec.update(subject=str(rewrite.get("subject") or "").strip(),
                   body=referrals_mod.without_opt_out(str(rewrite.get("body") or "").strip()),
                   bump=referrals_mod.without_opt_out(str(rewrite.get("bump") or "").strip()),
                   rewrite_reason=str(rewrite.get("reason") or "")[:300], problems=problems,
                   rewrite_usage=usage)
        channel = self.config.channel
        ptext, pblocks = referral_parent_blocks(rec)
        parent_ts = self.slack.post(channel, ptext, pblocks)
        fallback, blocks = referral_card_blocks(rec, head=False)
        try:
            ts = self.slack.post(channel, fallback, blocks, thread_ts=parent_ts)
        except Exception:
            # No card without its buttons: take the parent back, save nothing.
            try:
                self.slack.delete(channel, parent_ts)
            except ReplyAgentError:
                pass
            raise
        rec["card"] = {"channel": channel, "ts": ts, "parent_ts": parent_ts}
        self.store.put(self.referral_key(y_email), rec)
        self._sync_referral_reaction(rec)
        return rec

    def _link_referral_rows(self, row_number: int | None) -> None:
        """X's sheet row number and notes onto each referral it produced, so
        Approve/Skip can update that row's Notes (column O) later."""
        if not row_number:
            return
        notes = self.sheet_notes_text()
        for y_email in self._row.get("referrals") or []:
            try:
                rec = self.store.get(self.referral_key(y_email))
                if rec:
                    rec.update(sheet_row=row_number, sheet_notes=notes)
                    self.store.put(self.referral_key(y_email), rec)
            except Exception as e:
                self.log(kind="sheet_failed", lead=y_email, error=f"referral row link {type(e).__name__}")

    def sheet_notes_text(self) -> str:
        r = self._row
        notes = [n for n in (r.get("notes"), f"follow up {r['follow_up']}"
                             if r.get("follow_up") else "", r.get("notes_extra")) if n] \
            + list(r.get("referral_notes") or [])
        return " · ".join(notes)

    def _note_row(self, row_number, base: str | None, extra: str) -> None:
        """Append `extra` to a sheet row's Notes (column O). Never raises."""
        if not (self.sheet.enabled and row_number):
            return
        try:
            self.sheet.update_notes(row_number, " · ".join(p for p in (base or "", extra) if p))
        except Exception as e:
            self.log(kind="sheet_failed", error=str(e) if isinstance(e, SheetError) else type(e).__name__)

    def _handle_referral_action(self, kind: str, value: str, user: str) -> dict:
        y_email, _, picked_level = str(value or "").partition("|")
        key = self.referral_key(y_email)
        try:
            rec = self.store.get(key)
        except Exception as e:
            return {"ok": False, "action": "state_unreadable", "error": type(e).__name__}
        if not rec:
            return {"ok": False, "action": "unknown_referral"}
        if rec.get("status") in ("queued", "skipped", "queuing"):
            return {"ok": True, "action": "noop", "status": rec.get("status")}
        shown = _display_time(self.now())
        if kind == "ref_skip":
            rec.update(status="skipped", skipped_by=user, skipped_at=_iso(self.now()))
            self.store.put(key, rec)
            self._update_card(rec, f"Skipped by {events_mod._mrkdwn(user)} at {shown}")
            self._sync_referral_reaction(rec)
            self._referral_sheet_note(rec, f"skipped by {user}")
            return {"ok": True, "action": "skipped"}
        level = picked_level or rec.get("level")
        names = referrals_mod.campaign_names(self.config.referral_env)
        cid = self.config.referral_campaigns.get(level or "")
        if not level or not cid:
            return {"ok": False, "action": "no_campaign", "level": level}
        if rec.get("problems"):
            return {"ok": False, "action": "not_sendable"}
        rec.update(status="queuing", level=level, campaign_name=names.get(level, ""))
        self.store.put(key, rec)
        fmt = self.config.referral_field_format
        lead = {"email": rec["y_email"], "first_name": rec.get("first_name") or "",
                "last_name": rec.get("last_name") or "", "company_name": rec.get("company") or "",
                "custom_variables": {"ref_subject": rec.get("subject") or "",
                                     # No opt-out line (Luka 2026-10-21): a card made
                                     # before then has it stripped here.
                                     "ref_body": referrals_mod.to_field(
                                         referrals_mod.without_opt_out(rec.get("body") or ""), fmt),
                                     "ref_bump": referrals_mod.to_field(
                                         referrals_mod.without_opt_out(rec.get("bump") or ""), fmt)}}
        try:
            landed = self.smartlead.add_lead(cid, lead)
        except ReplyAgentError as e:
            landed, why = False, str(e)
        else:
            why = "Smartlead refused the lead (already in a campaign, or invalid)"
        if not landed:
            rec["status"] = "pending"
            self.store.put(key, rec)
            self._update_card(rec, f"\u26A0\uFE0F Couldn't queue: {events_mod._mrkdwn(why)}",
                              keep_actions=True)
            return {"ok": False, "action": "queue_failed", "error": why}
        notes = []
        try:
            was = self.smartlead.ensure_active(cid)
            if was != "ACTIVE":
                notes.append(f"campaign was {was or 'unknown'}, started")
        except ReplyAgentError as e:
            notes.append(f"campaign not started: {e}")
        if self.config.referral_attio_writes and not self.config.dev_fixtures:
            try:
                from .attio import Attio
                try:
                    sl_lead = self.smartlead.lead_id(rec["y_email"])
                except ReplyAgentError:
                    sl_lead = None
                writer = self._attio_factory() if self._attio_factory else Attio(dry_run=False)
                # Lead magnets (F16.10): X's hook and magnet go to `bank_referral`
                # as its `magnet_ref` keyword (copied onto Y's referral
                # enrollment) and ride on the record. A lead without them gets
                # today's call, unchanged.
                x_ref = self._referral_magnet_ref(rec)
                extra_kw = {}
                if x_ref:
                    rec["magnet_ref"] = x_ref
                    extra_kw["magnet_ref"] = x_ref
                rec["attio"] = referrals_mod.bank_referral(
                    writer, rec, campaign_id=cid,
                    campaign_name=names.get(level, ""), smartlead_lead_id=sl_lead,
                    today=self.now().date().isoformat(), previous=rec.get("attio"), **extra_kw)
                if rec["attio"].get("error"):
                    notes.append(f"Attio: {rec['attio']['error'][:80]}")
                if rec["attio"].get("review"):
                    notes.append("Attio: a same-name person exists, needs review (not merged)")
            except Exception as e:
                notes.append(f"Attio not updated ({type(e).__name__})")
        rec.update(status="queued", queued_by=user, queued_at=_iso(self.now()), campaign_id=cid,
                   queue_notes=notes)
        self.store.put(key, rec)
        line = (f"\u2705 Queued by {events_mod._mrkdwn(user)} · {events_mod._mrkdwn(rec['campaign_name'])}"
                + (f" · {events_mod._mrkdwn('; '.join(notes))}" if notes else ""))
        self._update_card(rec, line)
        self._sync_referral_reaction(rec)
        self._referral_sheet_note(rec, f"queued by {user} ({level})")
        return {"ok": True, "action": "queued", "campaign_id": cid, "level": level}

    def rebuild_cards(self, apply: bool = False) -> dict:
        """Old single-message PENDING referral cards -> the compact layout,
        in place (Luka, 2026-10-08: "so big and numbing our alerts
        channel"): the email card is posted as a reply in the old message's
        thread (its ts kept as `detail_ts`), then the old message is
        updated to the 2-line parent (its buttons gone). Same record, same
        ids. Idempotent: a step already done is never repeated. Dry unless
        `apply`."""
        cards = []
        for key in self.store.list(f"{self.config.prefix}referrals/"):
            rec = self.store.get(key) or {}
            card = rec.get("card") or {}
            item = {"y_email": rec.get("y_email"), "status": rec.get("status"), "ts": card.get("ts")}
            if rec.get("status") != "pending":
                item["action"] = "skip: not pending"
            elif not (card.get("channel") and card.get("ts")):
                item["action"] = "skip: no card"
            elif card.get("parent_ts") and rec.get("parent_compact", True):
                item["action"] = "skip: already compact"
            elif not apply:
                item["action"] = "would rebuild"
            else:
                if not rec.get("detail_ts"):
                    old_ts = card["ts"]
                    text, blocks = referral_card_blocks(rec, head=False)
                    detail = self.slack.post(card["channel"], text, blocks, thread_ts=old_ts)
                    rec.update(detail_ts=detail, parent_compact=False,
                               card={"channel": card["channel"], "ts": detail, "parent_ts": old_ts})
                    self.store.put(key, rec)
                ptext, pblocks = referral_parent_blocks(rec)
                self.slack.update(rec["card"]["channel"], rec["card"]["parent_ts"], ptext, pblocks)
                rec.update(parent_compact=True, rebuilt_at=_iso(self.now()))
                self.store.put(key, rec)
                item.update(action="rebuilt", detail_ts=rec["detail_ts"], parent_ts=rec["card"]["parent_ts"])
            cards.append(item)
        result = {"ok": True, "action": "rebuild_cards", "apply": apply, "cards": cards}
        self.log(kind="rebuild_cards", apply=apply,
                 rebuilt=sum(1 for c in cards if c.get("action") == "rebuilt"),
                 pending=sum(1 for c in cards if c.get("action") in ("would rebuild", "rebuilt")))
        return result

    def rewrite_card(self, y_email: str, apply: bool = False, title: str | None = None) -> dict:
        """A PENDING referral card's email written again under today's rules
        (Luka, 2026-10-12: problem first, persona-specific), the card updated
        in place; Approve then queues the new text. `title`: a corrected
        title for Y (the lookup can match a namesake), the level read from
        it. Dry: the new text only (one model call), nothing stored or posted."""
        key = self.referral_key(y_email)
        rec = dict(self.store.get(key) or {})
        card = rec.get("card") or {}
        if rec.get("status") != "pending" or not card.get("ts"):
            return {"ok": False, "action": "refused", "y_email": y_email,
                    "error": "no pending referral card for this address"}
        if title:
            level = referrals_mod.level_for(title) or rec.get("level")
            names = referrals_mod.campaign_names(self.config.referral_env)
            rec.update(title=title, title_source="manual", level=level,
                       campaign_name=names.get(level or "", "") or rec.get("campaign_name", ""))
        ev = {"lead_email": rec.get("x_email"), "campaign_id": rec.get("original_campaign_id"),
              "campaign_name": rec.get("original_campaign")}
        originals, _, links = self._originals(ev, str(rec.get("x_email") or ""))
        rewrite, problems, usage = self._rewrite(rec, originals, links, rec.get("reply_snippet") or "")
        new = {"subject": str(rewrite.get("subject") or "").strip(),
               "body": referrals_mod.without_opt_out(str(rewrite.get("body") or "").strip()),
               "bump": referrals_mod.without_opt_out(str(rewrite.get("bump") or "").strip()),
               "rewrite_reason": str(rewrite.get("reason") or "")[:300], "problems": problems}
        out = {"y_email": y_email, "title": rec.get("title"), "level": rec.get("level"),
               "campaign_name": rec.get("campaign_name"), **new}
        if not apply:
            return {"ok": True, "action": "rewrite_dry", **out}
        rec.update(new, rewrite_usage=usage, rewritten_at=_iso(self.now()))
        self.store.put(key, rec)
        parent = card.get("parent_ts")
        text, blocks = referral_card_blocks(rec, head=not parent)
        self.slack.update(card["channel"], card["ts"], text, blocks)
        if parent:
            ptext, pblocks = referral_parent_blocks(rec)
            self.slack.update(card["channel"], parent, ptext, pblocks)
        self.log(kind="rewrite_card", lead=y_email, problems=len(problems))
        return {"ok": True, "action": "rewritten", **out}

    def refresh_cards(self, apply: bool = False) -> dict:
        """PENDING referral cards whose title was not found: the lookup again
        (LinkedIn, then Exa). A title that maps to a level updates the record
        and both card messages in place (Approve & queue instead of the level
        buttons). Dry unless `apply` (a dry run still pays the lookups);
        idempotent (a card with a level is skipped)."""
        names = referrals_mod.campaign_names(self.config.referral_env)
        cards = []
        for key in self.store.list(f"{self.config.prefix}referrals/"):
            rec = self.store.get(key) or {}
            card = rec.get("card") or {}
            item = {"y_email": rec.get("y_email"), "status": rec.get("status")}
            if rec.get("status") != "pending":
                item["action"] = "skip: not pending"
            elif rec.get("level"):
                item["action"] = "skip: level known"
            elif not card.get("ts"):
                item["action"] = "skip: no card"
            else:
                company_id, page = rec.get("company_id"), rec.get("company_linkedin")
                if not page:
                    company_id, page = self._x_company(rec.get("company_id"), rec.get("x_email"),
                                                       rec.get("y_email"))
                title, source, attio_level = self._title_for(
                    rec.get("y_name") or "", rec.get("company") or "", rec.get("y_email") or "",
                    page, company_id)
                level = referrals_mod.level_for(title) or attio_level
                item.update(title=title, source=source, level=level, company_id=company_id,
                            company_linkedin=page)
                if apply and (company_id, page) != (rec.get("company_id"), rec.get("company_linkedin")):
                    # Kept even with no title: Approve banks Y into this company.
                    rec.update(company_id=company_id, company_linkedin=page)
                    self.store.put(key, rec)
                if not level:
                    item["action"] = "no title found"
                elif not apply:
                    item["action"] = "would update"
                else:
                    rec.update(title=title, title_source=source, level=level,
                               campaign_name=names.get(level, ""), refreshed_at=_iso(self.now()))
                    self.store.put(key, rec)
                    parent = card.get("parent_ts")
                    text, blocks = referral_card_blocks(rec, head=not parent)
                    self.slack.update(card["channel"], card["ts"], text, blocks)
                    if parent:
                        ptext, pblocks = referral_parent_blocks(rec)
                        self.slack.update(card["channel"], parent, ptext, pblocks)
                    item["action"] = "updated"
            cards.append(item)
        self.log(kind="refresh_cards", apply=apply,
                 updated=sum(1 for c in cards if c.get("action") == "updated"),
                 looked_up=sum(1 for c in cards if "title" in c))
        return {"ok": True, "action": "refresh_cards", "apply": apply, "cards": cards}

    def _update_card(self, rec: dict, line: str, keep_actions: bool = False) -> None:
        """The card's thread message (buttons gone, the outcome line) and,
        for a two-message card, the parent's status line. An old
        single-message card (no `parent_ts`) keeps its head."""
        card = rec.get("card") or {}
        if not card.get("ts"):
            return
        parent = card.get("parent_ts")
        if keep_actions:
            text, blocks = referral_card_blocks(rec, head=not parent)
            blocks.insert(-1, _context(line))
        else:
            text, blocks = referral_card_blocks(rec, status_line=line, head=not parent)
        try:
            self.slack.update(card["channel"], card["ts"], text, blocks)
        except ReplyAgentError as e:
            self.log(kind="slack_error", lead=rec.get("y_email"), error=str(e))
        if parent and not keep_actions:
            ptext, pblocks = referral_parent_blocks(rec, status_line=line)
            try:
                self.slack.update(card["channel"], parent, ptext, pblocks)
            except ReplyAgentError as e:
                self.log(kind="slack_error", lead=rec.get("y_email"), error=str(e))

    def _referral_sheet_note(self, rec: dict, outcome: str) -> None:
        if not (self.sheet.enabled and rec.get("sheet_row")):
            return
        y = rec.get("y_name") or rec.get("y_email")
        base = str(rec.get("sheet_notes") or "")
        marker = f"Referral \u2192 {y} card posted"
        notes = base.replace(marker, f"Referral \u2192 {y} {outcome}") if marker in base \
            else " · ".join(p for p in (base, f"Referral \u2192 {y} {outcome}") if p)
        try:
            self.sheet.update_notes(rec["sheet_row"], notes)
        except Exception as e:
            self.log(kind="sheet_failed", lead=rec.get("y_email"),
                     error=str(e) if isinstance(e, SheetError) else type(e).__name__)

    def _safe_crm(self, ev: dict) -> dict | None:
        try:
            return self.crm(ev)
        except Exception as e:
            return {"source": "error", "error": type(e).__name__}

    # the named pointer ask (Luka, 2026-10-12, pointer.py) ------------------

    def _pointer_ask(self, ev: dict, state: dict, lead: dict | None, routed: dict) -> str:
        """Who gets the named pointer ask: "wrong_person", "level" (an L1/L2
        sender) or "" (nobody). The sales lane is checked in `_answer` once
        the lane is read. Never on an objection thread, a timing answer, an
        opted-out thread or a follow-up."""
        if not self.config.pointer or state.get("kind") == "objection" or is_opted_out(state) \
                or routed.get("timing_answer") or ev.get("followup"):
            return ""
        if routed.get("wrong_person"):
            return "wrong_person"
        if pointer_mod.replier_level(lead, ev) not in pointer_mod.REPLIER_LEVELS:
            return ""
        # Lead magnets (2026-10-26): every level gets the magnet's own reply,
        # no pointer research and no intro ask; a hand-off comes only from
        # the magnet's Reply context.
        return "" if self._magnet_lead(ev, state, lead) else "level"

    def _leasing_staff(self, ev: dict, state: dict) -> bool:
        """An L1/L2 sender (the thread's remembered level, else their CRM
        record): never offered the tour video (Luka, 2026-10-12)."""
        if not self.config.pointer:
            return False
        level = state.get("replier_level") or pointer_mod.replier_level(self._safe_crm(ev), ev)
        return level in pointer_mod.REPLIER_LEVELS

    def _pointer(self, ev: dict, state: dict, lead: dict | None, ctx: dict, name: str) -> dict | None:
        """The L3/L4 to ask about: the thread's earlier answer, else research
        (`_pointer_research`). None on no fit or any failure: the turn goes
        on exactly as before, never blocked. Logged without names or text."""
        known = state.get("pointer")
        if isinstance(known, dict):
            return known if known.get("name") else None
        try:
            found, info = self._pointer_research(ev, lead, ctx, name)
        except Exception as e:
            self.log(kind="pointer", lead=state.get("lead_email"), found=False,
                     error=str(e)[:120] if isinstance(e, ReplyAgentError) else type(e).__name__)
            return None
        self.log(kind="pointer", lead=state.get("lead_email"), found=bool(found),
                 source=(found or {}).get("source"), **info)
        # Remembered on the thread (saved with the draft): one research per thread.
        state["pointer"] = found or {"name": None, "at": _iso(self.now())}
        return found

    def _pointer_research(self, ev: dict, lead: dict | None, ctx: dict, name: str
                          ) -> tuple[dict | None, dict]:
        """Attio first (dev: the fixture's colleagues), the model picks one
        L3/L4 or none (`pointer_pick`); none -> one Exa search the model
        reads (`pointer_web`), guarded in code. `(pointer, log fields)`."""
        email = str(ev.get("lead_email") or "").lower()
        attio = self._attio_reader()
        if attio is None:
            raw = pointer_mod.candidates_from_fixture(lead, exclude_name=name)
        elif ev.get("company_id"):
            records = attio.referencing("people", "company", [ev["company_id"]],
                                        target_object="companies")
            raw = pointer_mod.candidates_from_attio(records, exclude_id=ev.get("person_id"),
                                                    exclude_email=email, exclude_name=name)
        else:
            raw = []
        candidates = pointer_mod.targets(raw)
        info: dict = {"candidates": len(candidates)}
        if not candidates and not self.config.exa_key:
            return None, info
        person = (lead or {}).get("person") if isinstance((lead or {}).get("person"), dict) else (lead or {})
        sender = {"name": name, "title": pointer_mod._first(person.get("job_title")) or ev.get("job_title"),
                  "level": pointer_mod.replier_level(lead, ev)}
        company = pointer_mod.company_facts(lead, ev)
        ours = next((m.get("text") or "" for m in ctx.get("thread") or [] if m.get("who") == "us"), "")
        out, _ = self.model.complete_json(
            pointer_mod.pick_messages(company, sender, ctx.get("reply_text") or "", ours, candidates),
            pointer_mod.PICK_SCHEMA, "pointer_pick")
        picked = pointer_mod.resolve_pick(out, candidates)
        query = pointer_mod.search_query(out)
        if picked or not (query and self.config.exa_key):
            return picked, info
        status, data = self.http.call(
            "POST", EXA_URL, timeout=20, headers={"x-api-key": self.config.exa_key},
            body={"query": query, "numResults": 5,
                  "contents": {"text": {"maxCharacters": pointer_mod.MAX_RESULT_CHARS}}})
        if not 200 <= status < 300 or not isinstance(data, dict):
            raise ReplyAgentError(f"exa http {status}")
        results = [r for r in data.get("results") or [] if isinstance(r, dict)]
        info.update(searched=True, results=len(results))
        if not results:
            return None, info
        out, _ = self.model.complete_json(
            pointer_mod.web_messages(company, sender, ctx.get("reply_text") or "", query, results),
            pointer_mod.WEB_SCHEMA, "pointer_web")
        found, refused = pointer_mod.resolve_web(out, results, sender_name=name)
        if refused:
            info["refused"] = refused
        return found, info

    def _answer(self, ev: dict, state: dict, lead: dict | None, name: str, extra: str = "",
                ctx: dict | None = None, pointer_ask: str = "") -> dict:
        # Lead magnets (2026-10-25): a magnet thread's own reply; every other
        # turn goes on below with the thread it read.
        turn, ctx = self._magnet_answer(ev, state, lead, name, extra=extra, ctx=ctx, pointer_ask=pointer_ask)
        if turn is not None:
            return turn
        first = _first_name(name)
        try:
            ctx = ctx or self._gather(ev, state)
            lane = ctx["lane"]
            if pointer_ask and lane == "sales":
                pointer = self._pointer(ev, state, lead, ctx, name)
                # Every intro ask is Luka's 5-part hamburger, its bullets aimed at the
                # sender's role and level (2026-10-12).
                who = {"level": pointer_mod.replier_level(lead, ev),
                       "title": pointer_mod.sender_title(lead, ev),
                       "seed": str(ev.get("lead_email") or state.get("lead_email") or "")}
                company = pointer_mod.company_facts(lead, ev).get("name")
                if pointer:
                    # Named pointer ask (Luka, 2026-10-12): the hint names them;
                    # a wrong person's "who handles leasing?" becomes the named ask.
                    hint = pointer_mod.pointer_extra(
                        pointer, company, wrong_person=pointer_ask == "wrong_person", **who)
                    extra = hint if pointer_ask == "wrong_person" else \
                        "\n\n".join(p for p in (extra, hint) if p)
                    ctx["pointer"] = pointer
                    if pointer_ask != "wrong_person":
                        self._row["type"] = pointer_mod.POINTER_TYPE
                elif pointer_ask == "level":
                    # Nobody to name: an L1/L2 still gets the intro ask, never the
                    # video (Luka, 2026-10-12: "we dont want to send videos to agents").
                    extra = "\n\n".join(p for p in (extra, pointer_mod.intro_extra(company, **who)) if p)
                    ctx["intro_ask"] = True
                    self._row["type"] = pointer_mod.POINTER_TYPE
                else:
                    # A wrong person, nobody to name: "who runs leasing at Atrium?", same shape.
                    extra = pointer_mod.wrong_person_sales_extra(company, **who)
                if pointer_ask == "level":
                    # Remembered for the chase and objection turns: no video for L1/L2.
                    state["replier_level"] = pointer_mod.replier_level(lead, ev)
            # Never a time before 8am theirs (2026-10-09): their CRM state, else ET.
            ctx["lead_tz"] = cal_mod.lead_zone(lead)
            avail = self.availability(lane, state.get("lead_email"), lead_tz=ctx["lead_tz"])
            intro = lane == "sales" and bool(pointer_ask) and self.config.pointer
            assets = without_video(self.config.assets) if intro else self.config.assets
            messages = build_messages(
                pack=load_pack(self.config.context_dir, lane), assets=assets,
                lane=lane, asset=lane_asset(lane, assets),
                campaign_name=ctx["campaign_name"], lead=lead or {}, thread=ctx["thread"],
                reply_text=ctx["reply_text"], reply_class=ev.get("reply_class"), now=self.now(),
                availability=avail["block"],
                # No video for a wrong person or an L1/L2: the ask is an intro (2026-10-12).
                tour_video=str(assets.get("tour_video_url") or "") if lane == "sales" else "",
                extra="\n\n".join(p for p in (extra, ctx.get("writer_note")) if p),
                companies=turn_companies(ev, state, lead))
            out, usage = self.model.complete(messages)
            self._row["company_names"] = turn_companies(ev, state, lead)
            short_names(out, self._row["company_names"])
        except ReplyAgentError as e:
            return self._fail(state, str(e))
        except Exception as e:
            return self._fail(state, f"unexpected {type(e).__name__}")

        if ctx.get("lead_id") and not state.get("lead_id"):
            state["lead_id"] = str(ctx["lead_id"])
        self._row.update(campaign=ctx["campaign_name"], lane=lane, intent=out["intent"],
                         reply_text=ctx["reply_text"], reply_moment=ctx.get("reply_moment"),
                         follow_up=out["follow_up_date"])
        kind = out["booking"]["kind"]
        base = {"intent": out["intent"], "model_auto_send_ok": out["auto_send_ok"],
                "lane": lane, "usage": usage, "follow_up_date": out["follow_up_date"],
                "offer_times": out["offer_times"], "days_offered": len(avail["days"]),
                "booking_kind": kind, "lead_tz": ctx["lead_tz"]}
        magnet_notes = self._magnet_draft_notes(ev, state, ctx)
        if (self.config.autobook and avail["cal"] and kind in AUTOBOOK_KINDS
                and not ev.get("force_draft") and not ctx.get("pointer") and not ctx.get("intro_ask")
                and not magnet_notes):
            turn = self._autobook_route(ev, state, ctx, out, avail, base, first, name)
            if turn is not None:
                return turn

        offer = out["offer_times"] and bool(avail["link"])
        text = compose(out["reply_text"], avail["block"] if offer else "")
        asset = lane_asset(lane, self.config.assets, offer_times=offer)
        notes = list(ctx["guard_notes"]) + magnet_notes
        if _CLOCK.search(strip_signoff(out["reply_text"])):
            notes.append("a time in the model's own lines")
        if kind == "their_calendar_link":
            notes.append("they sent their calendar link: needs Luka")
        elif kind == "cancel_or_reschedule":
            notes.append("cancel or reschedule: needs Luka")
        elif kind != "none" or names_a_time(ctx["reply_text"]):
            notes.append("booking a time needs Luka")
        if ctx.get("pointer"):
            # A named pointer ask is always Luka's call (2026-10-12).
            notes.insert(0, "pointer: " + pointer_mod.label(ctx["pointer"]))
        elif ctx.get("intro_ask"):
            notes.insert(0, INTRO_ASK_NOTE)
        if is_question_only(ev):
            # Luka, 2026-10-08: a question is answered, but only after his
            # tap (positive since 2026-10-09, still draft-only).
            notes.insert(0, "question: needs your call")
        elif not ev.get("is_positive"):
            # Any turn not triggered by a positive reply is draft-only.
            notes.insert(0, "not a positive reply: needs your call")
        reasons = self.gate(out, lane=lane, asset_value=asset[1], state=state,
                            allowed_links=lane_allowed_links(lane, self.config.assets), notes=notes,
                            text=text)
        return self._deliver(ev, state, ctx, text=text, intent=out["intent"], reason=out["reason"],
                             reasons=reasons, base=base, first=first, name=name,
                             follow_up=out["follow_up_date"],
                             offered=avail["offered"] if offer else None)

    # booking (REPLY_AUTOBOOK, 2026-10-08) ---------------------------------

    def _booking_gate(self, state: dict, text: str, ctx: dict) -> list[str]:
        """A booking turn's own gate: the kill switch, the cap, the thread
        guards (a reply of ours still queued, already answered in Smartlead:
        review 2026-10-09) and the text checks with this lane's links (no
        intent/model gate: the lead picked a time)."""
        reasons = []
        if not self.config.autosend:
            reasons.append("auto-send is off")
        if int(state.get("auto_sends") or 0) >= self.config.max_auto_sends:
            reasons.append(f"auto-send cap ({self.config.max_auto_sends}) reached")
        reasons += list(ctx.get("guard_notes") or [])
        return reasons + text_guards(text, intent="later", asset_value="",
                                     allowed_links=lane_allowed_links(ctx.get("lane"), self.config.assets),
                                     company_names=self._row.get("company_names"))

    def _autobook_route(self, ev: dict, state: dict, ctx: dict, out: dict, avail: dict, base: dict,
                        first: str, name: str) -> dict | None:
        """Who may book on their own (2026-10-09). A question or a
        non-positive reply never auto-books or auto-sends: a named time
        becomes a Book it draft (None = the normal draft, for a day with no
        time). A positive one first asks Cal.com whether they already booked
        through the link: found, a draft and nothing booked; the check
        failing holds it exactly like a question."""
        hold = draft_only_reason(ev)
        if not hold and (out["intent"] != "yes" or not out["auto_send_ok"]):
            # The model's own read (2026-10-09): "Monday 9am works. Does it
            # work with Yardi?" read as a meeting request by Jev, but the
            # model said question / not auto-sendable. Never booked on its
            # own: a Book it draft with its answer.
            hold = (f"intent {out['intent']}" if out["intent"] != "yes"
                    else "agent asked for review") + ": needs your call"
        if not hold and _CLOCK.search(strip_signoff(out["reply_text"])):
            # Its lines go out with the confirmation: a time there drafts,
            # like the normal turn's guard.
            hold = "a time in the model's own lines: needs your call"
        writer = ctx.get("writer") or {}
        if not hold and writer.get("other"):
            # A colleague named the time (review 2026-10-09): Cal.com would
            # book the lead; Luka decides whom to book.
            hold = f"written by {writer.get('email') or 'someone else'}, not the lead: needs your call"
        if not hold and ctx.get("guard_notes"):
            # A reply of ours still queued, or already answered in Smartlead
            # (review 2026-10-09): never a booking or an auto-sent email.
            hold = f"{'; '.join(ctx['guard_notes'])}: needs your call"
        if not hold:
            found, error = self._existing_bookings(state["lead_email"])
            if found:
                return self._already_booked_turn(ev, state, ctx, out, base, first, name, found[0])
            if error:
                hold = f"couldn't check their Cal.com bookings ({error})"
        if not hold:
            return self._booking_turn(ev, state, ctx, out, avail, base, first, name)
        if out["booking"]["kind"] in TIMED_BOOKING_KINDS:
            return self._book_it_draft(ev, state, ctx, out, avail, base, first, name, hold)
        return None

    def _existing_bookings(self, email: str) -> tuple[list[dict], str]:
        """(their upcoming live Cal.com bookings, error). Read-only, needs
        CAL_API_KEY; a failed check is an error, never "none found"."""
        try:
            rows = cal_mod.Cal(self.http, key=self.config.cal_key).bookings_for(email)
        except Exception as e:
            error = str(e)[:120] if isinstance(e, cal_mod.CalError) else type(e).__name__
            self.log(kind="calendar", lead=email, ok=False, check="bookings", error=error)
            return [], error
        return cal_mod.upcoming(rows, self.now()), ""

    def _already_booked_turn(self, ev, state, ctx, out, base, first, name, booking: dict) -> dict:
        """They already booked through the link: nothing booked, a draft
        (asking to move it when they named another time)."""
        start = _parse_time(booking.get("start"))
        label = cal_mod.when_label(start) if start else "a call"
        why = f"already booked {label} through Cal.com"
        b = out["booking"]
        named = cal_mod.to_utc(b.get("start_local"), b.get("tz") or cal_mod.TZ)
        if named and start and abs((named - start).total_seconds()) >= 60:
            text = compose(f"{thanks_line(name)}, I see you're already booked in for {label}.\n"
                           f"Would you like me to move it to {booking_label(named, b.get('tz') or cal_mod.TZ)}?")
        else:
            text = compose(f"{thanks_line(name)}, I see you already booked {label} on my calendar, "
                           "so we're all set.")
        return self._deliver(ev, state, ctx, text=text, intent=out["intent"], reason=why,
                             reasons=[f"{why}: nothing booked, needs Luka"],
                             base={**base, "already_booked": label, "existing_uid": booking.get("uid")},
                             first=first, name=name, row_notes=why)

    def _book_it_draft(self, ev, state, ctx, out, avail, base, first, name, hold: str) -> dict | None:
        """A named time on a turn that may not book on its own: a draft with
        Book it (books first, then sends their answer + the confirmation).
        None when the time can't be read (the normal draft)."""
        b = out["booking"]
        tz = b.get("tz") or cal_mod.TZ
        start = cal_mod.to_utc(b.get("start_local"), tz)
        if start is None:
            return None
        label = booking_label(start, tz)
        zone_note = ", no time zone given, read as ET" if b["kind"] == "new_time_no_tz" else ""
        # The model's lines answer a yes or a question (the Yardi answer).
        # Any other read wrote for a reply that books nothing ("I'll reach
        # back out on the 19th."), which would sit above "Booked…" (review
        # 2026-10-09): Luka can only tap Book it, so those get "Thanks Dana."
        lines = strip_signoff(out["reply_text"]) if out["intent"] in ("yes", "question") else ""
        text = compose(f"{lines or thanks_line(name) + '.'}\n"
                       f"Booked, the invite is on its way for {label}.")
        book = {"start": _iso(start), "tz": tz, "label": label, "cal": avail["cal"]}
        reasons = [hold, f"they named {label}: tap Book it"]
        writer = ctx.get("writer") or {}
        if writer.get("other") and writer.get("email"):
            # A colleague named the time (2026-10-09): they get the invite as
            # the attendee, the lead stays on it as a guest.
            book.update(attendee={"name": writer.get("name") or writer["email"], "email": writer["email"]},
                        guests=[state["lead_email"]])
            reasons.append(f"Book it books {writer['email']}, {state['lead_email']} as a guest")
        return self._deliver(ev, state, ctx, text=text, intent=out["intent"],
                             reason=f"{hold.split(':')[0]}, with a time: book {label}?{zone_note}",
                             reasons=reasons,
                             base={**base, "held": hold}, first=first, name=name, book=book)

    def _other_times_draft(self, ev, state, ctx, out, avail, base, first, name, *, day: date,
                           ranges: list, why: str, opening: str = "",
                           exclude: datetime | None = None) -> dict:
        """A time or day we can't match (2026-10-09): never an auto-sent
        "That time just got taken". A DRAFT for Luka with that day's open
        ranges, or the next days' block when the day has none. `exclude`: a
        time Cal.com refused, left out of the fallback block too."""
        lead_tz = ctx.get("lead_tz") or cal_mod.TZ
        spans = cal_mod.day_spans(ranges, day, after=self.now() + timedelta(hours=1), lead_tz=lead_tz)
        spans = spans[:cal_mod.MAX_RANGES_PER_DAY]
        link = avail["link"]
        if spans:
            free = " or ".join(cal_mod.range_label(s_, e_) for s_, e_ in spans)
            text = compose(f"{opening}\nI'm free {free} {cal_mod.TZ_LABEL} that day, would any of those "
                           "work?", f"If it's easier, grab a time here: {link}" if link else "")
            offered = cal_mod.offered_record([{"date": day.isoformat(), "ranges": spans}], avail["cal"],
                                             link, lane=ctx["lane"], at=self.now(), lead_tz=lead_tz)
        else:
            if exclude is not None:
                # The block was read before Cal.com refused: read it again without that time.
                avail = self.availability(ctx["lane"], state.get("lead_email"), lead_tz=lead_tz, exclude=exclude)
            text = compose(f"Sorry, I'm not free on {day.strftime('%a %b')} {day.day}.", avail["block"])
            offered = avail["offered"]
        return self._deliver(ev, state, ctx, text=text, intent=out["intent"],
                             reason=f"{why}: other times for you to check",
                             reasons=[f"{why}: needs Luka"], base={**base, "not_open": why},
                             first=first, name=name, offered=offered, row_notes=why)

    def _booking_turn(self, ev: dict, state: dict, ctx: dict, out: dict, avail: dict, base: dict,
                      first: str, name: str) -> dict:
        b = out["booking"]
        if b["kind"] == "offered_day_no_time":
            return self._ask_time_turn(ev, state, ctx, out, avail, base, first, name)
        tz = b.get("tz") or cal_mod.TZ
        start = cal_mod.to_utc(b.get("start_local"), tz)
        if start is None:
            text = compose(out["reply_text"], avail["block"])
            return self._deliver(ev, state, ctx, text=text, intent=out["intent"], reason=out["reason"],
                                 reasons=["couldn't read the time they named: needs Luka"], base=base,
                                 first=first, name=name, offered=avail["offered"])
        label = booking_label(start, tz)
        # The model's lines, then the booked line, as a Book it draft builds
        # it (2026-10-09: the confirmation used to drop its answer). No lines:
        # "Thanks Dana." (never "Thanks jane.doe@acme.com.", review 2026-10-09).
        opening = strip_signoff(out["reply_text"]) or f"{thanks_line(name)}."
        confirmation = compose(f"{opening}\nBooked, the invite is on its way for {label}.")
        if b["kind"] == "new_time_no_tz":
            book = {"start": _iso(start), "tz": cal_mod.TZ, "label": label, "cal": avail["cal"]}
            return self._deliver(ev, state, ctx, text=confirmation, intent=out["intent"],
                                 reason=f"book {label}? no time zone given, read as ET",
                                 reasons=[f"they named {label} without a time zone: tap Book it"],
                                 base=base, first=first, name=name, book=book)
        client = cal_mod.Cal(self.http)
        try:
            ranges = client.day_ranges(avail["cal"], start)
        except Exception as e:
            return self._booking_problem(ev, state, ctx, out, avail, base, first, name,
                                         f"couldn't check the calendar for {label} ({e})")
        if not cal_mod.inside(ranges, start):
            # 2026-10-09: free = inside an open range at any minute. A time
            # outside every range (a weekend, 4pm after a 3pm close) is never
            # an auto-sent "That time just got taken": a draft for Luka.
            return self._other_times_draft(ev, state, ctx, out, avail, base, first, name,
                                           day=cal_mod.to_local(start).date(), ranges=ranges,
                                           why=f"{label} is not in the open times",
                                           opening=f"Sorry, {label} doesn't work for me.")
        body = cal_mod.booking_body(avail["cal"], start, name=name, email=state["lead_email"], tz=tz,
                                    metadata={"source": "fast-reply", "lead": state["lead_email"],
                                              "campaign": ctx.get("campaign_name") or ""})
        try:
            accepted, data, status = client.book(body)
        except Exception as e:
            return self._booking_problem(ev, state, ctx, out, avail, base, first, name,
                                         f"couldn't book {label} ({e})")
        if not accepted and not cal_mod.is_taken(status, data):
            # 2026-10-09: only a 409 or Cal.com's "already has booking" is
            # "taken"; any other refusal (out of bounds, pending, a bad field)
            # is a draft and a warning, never an auto-sent "just got taken".
            # Review 2026-10-09: never the model's "Monday works great" over
            # a block that offers the refused time again: "Sorry, <time>
            # doesn't work for me." + that day's other times, refused slot cut.
            why = (f"Cal.com didn't accept {label} (http {status}, "
                   f"{data.get('error') or data.get('status') or 'no status'})")
            note = f"⚠️ {events_mod._mrkdwn(why)}. Nothing booked."
            self._post_in_thread(state, note, [_section(note)])
            return self._other_times_draft(ev, state, ctx, out, avail, base, first, name,
                                           day=cal_mod.to_local(start).date(),
                                           ranges=cal_mod.without(ranges, start), why=why,
                                           opening=f"Sorry, {label} doesn't work for me.", exclude=start)
        if not accepted:
            note = (f"\u26A0\uFE0F Cal.com didn't accept {label} (http {status}, "
                    f"{data.get('error') or data.get('status') or 'no status'}): offering fresh times")
            self._post_in_thread(state, note, [_section(note)])
            return self._taken_turn(ev, state, ctx, out, base, first, name, f"{label} not accepted",
                                    refused=start)
        record = {"uid": data.get("uid"), "meeting_url": data.get("meetingUrl"), "start": _iso(start),
                  "label": label, "at": _iso(self.now())}
        state.setdefault("bookings", []).append(record)
        self.store.put(self.thread_key(state["lead_email"]), state)
        line = (f"\U0001F4C5 Booked {events_mod._mrkdwn(label)} · Cal.com invite sent to "
                f"{events_mod._mrkdwn(state['lead_email'])}"
                + (f" · {record['meeting_url']}" if record.get("meeting_url") else ""))
        self._post_in_thread(state, line, [_section(line)])
        return self._deliver(ev, state, ctx, text=confirmation, intent="yes",
                             reason="booked on Luka's calendar",
                             reasons=self._booking_gate(state, confirmation, ctx),
                             base={**base, "booked": label, "booking_uid": record["uid"]},
                             first=first, name=name, row_notes=f"Booked {label}")

    def _booking_problem(self, ev, state, ctx, out, avail, base, first, name, why: str) -> dict:
        """A transport failure: never a confirmation, a draft and a warning."""
        note = f"\u26A0\uFE0F {events_mod._mrkdwn(why)}. Nothing booked."
        self._post_in_thread(state, note, [_section(note)])
        text = compose(out["reply_text"], avail["block"])
        return self._deliver(ev, state, ctx, text=text, intent=out["intent"], reason=out["reason"],
                             reasons=[why], base=base, first=first, name=name,
                             offered=avail["offered"])

    def _taken_turn(self, ev, state, ctx, out, base, first, name, why: str,
                    refused: datetime | None = None) -> dict:
        """The time is gone: fresh availability without it (/v2/slots can
        still list it for a minute), auto-sent like a yes."""
        fresh = self.availability(ctx["lane"], state.get("lead_email"), lead_tz=ctx.get("lead_tz"),
                                  exclude=refused)
        text = compose("That time just got taken, sorry about that.", fresh["block"])
        return self._deliver(ev, state, ctx, text=text, intent=out["intent"],
                             reason="that time was taken: fresh times",
                             reasons=self._booking_gate(state, text, ctx), base={**base, "taken": why},
                             first=first, name=name, offered=fresh["offered"], row_notes=why)

    def _ask_time_turn(self, ev, state, ctx, out, avail, base, first, name) -> dict:
        """They picked one of our days without a time: ask which time, with
        that day's open ranges."""
        try:
            day = date.fromisoformat(str(out["booking"].get("day") or ""))
            local = [(cal_mod.to_local(s_), cal_mod.to_local(e_)) for s_, e_ in
                     cal_mod.Cal(self.http).ranges(avail["cal"], day, day + timedelta(days=1))]
            spans = cal_mod.tidy(cal_mod.merge([(s_, e_) for s_, e_ in local
                                                if s_.date() == day and s_ > self.now() + timedelta(hours=1)]),
                                 lead_tz=ctx.get("lead_tz") or cal_mod.TZ)
        except Exception as e:
            return self._booking_problem(ev, state, ctx, out, avail, base, first, name,
                                         f"couldn't read that day's times ({e})")
        if not spans:
            # 2026-10-09: a day with no times left (a Saturday) drafts the
            # next days for Luka; it never auto-sends "just got taken".
            return self._other_times_draft(ev, state, ctx, out, avail, base, first, name, day=day,
                                           ranges=[],
                                           why=f"no open times on {day.strftime('%a %b')} {day.day}")
        spans = spans[:cal_mod.MAX_RANGES_PER_DAY]
        free = " or ".join(cal_mod.range_label(s_, e_) for s_, e_ in spans)
        day_label = f"{spans[0][0].strftime('%a %b')} {spans[0][0].day}"
        link = avail["link"]
        text = compose(f"{day_label} works well. What time suits you? I'm free {free} "
                       f"{cal_mod.TZ_LABEL} that day.",
                       f"If it's easier, grab a time here: {link}" if link else "")
        offered = cal_mod.offered_record([{"date": day.isoformat(), "ranges": spans}], avail["cal"], link,
                                         lane=ctx["lane"], at=self.now(),
                                         lead_tz=ctx.get("lead_tz") or cal_mod.TZ)
        return self._deliver(ev, state, ctx, text=text, intent=out["intent"],
                             reason=f"asked which time on {day_label}",
                             reasons=self._booking_gate(state, text, ctx), base=base, first=first,
                             name=name, offered=offered)

    def _deliver(self, ev: dict, state: dict, ctx: dict, *, text: str, intent: str, reason: str,
                 reasons: list[str], base: dict, first: str, name: str,
                 follow_up: str | None = None, offered: dict | None = None,
                 book: dict | None = None, row_notes: str = "", send_note: str = "") -> dict:
        """Auto-send `text` when `reasons` is empty (scheduled, posted as
        "Scheduled"), else post it as a draft (Send, or Book it when `book`
        is set). `offered` (the availability we put in front of them) goes
        to the thread state once sent, for booking later. A replay with
        `force_draft` is always a draft. `send_note`: one more part of the
        Scheduled/Sent message's note line (a magnet's dates, 2026-10-26)."""
        if ev.get("force_draft"):
            forced = FOLLOWUP_DRAFT_REASON if ev.get("followup") else REPLAY_DRAFT_REASON
            if forced not in reasons:
                reasons = list(reasons) + [forced]
        if not reasons:
            reasons = self._claim_send(state, ev)
        uncertain_at = None
        if not reasons:
            attempt_at = _iso(self.now())
            try:
                when, scheduled = self._send(ctx, text, schedule=True)
            except ReplyAgentError as e:
                reasons = [f"auto-send failed: {e}"]
                if send_uncertain(e):
                    # It may have landed (review 2026-10-09): Send reads
                    # Smartlead's thread first and never sends it twice.
                    uncertain_at = attempt_at
                    reasons.append("it may have gone out: Send checks Smartlead first")
                state.pop("sending", None)
            else:
                state.pop("sending", None)
                state["auto_sends"] = int(state.get("auto_sends") or 0) + 1
                state["last_sent_at"] = _iso(self.now())
                if follow_up:
                    # Promised "I'll reach back out around X": tracked for the
                    # daily follow-up run (2026-10-08).
                    state["follow_up"] = {"date": follow_up, "promised_at": _iso(self.now())}
                if offered and offered.get("days"):
                    state["offered"] = offered
                # Speed to lead (2026-10-09): their reply -> the time we gave
                # Smartlead (its queue adds 0-90 s, hence "~"). The same
                # moment the sheet's Minutes to reply uses. A follow-up on a
                # promised date answers no reply: no line.
                speed = None if ev.get("followup") else speed_seconds(
                    ctx.get("reply_moment") or _parse_time(ev.get("reply_time")), when)
                self._record_speed(state, when, speed, SPEED_AUTO)
                self._supersede_open(state, keep=None, header=REPLACED_BY_SEND)
                self.store.put(self.thread_key(state["lead_email"]), state)
                note = " · ".join(p for p in (f"follow up {follow_up}" if follow_up else "",
                                              self._cc_line(ctx), send_note) if p)
                shown = _display_time(when)
                if scheduled:
                    moment = ctx.get("reply_moment")
                    after = round((when - moment).total_seconds() / 60) if moment else None
                    fallback, blocks = scheduled_blocks(first, shown, after, intent, text, note)
                    self._set_status(state, f"auto-reply scheduled ~{shown}")
                else:
                    fallback, blocks = sent_blocks(first, shown, "auto", intent, text, note)
                    self._set_status(state, f"auto-sent {shown}")
                self._post_in_thread(state, fallback, with_speed(blocks, speed, SPEED_AUTO, approx=True))
                self._row.update(ours=text, sent_at=when,
                                 how="auto (scheduled)" if scheduled else "auto (sent)")
                if row_notes:
                    self._row["notes"] = row_notes
                return {**base, "decision": "auto_sent", "send_at": _iso(when), "scheduled": scheduled,
                        "speed_to_lead_s": speed}

        draft_id = uuid.uuid4().hex[:16] if ctx["target"] else None
        shown_reason = reason if ctx["target"] else \
            "no Smartlead ids to answer with, use Open in Smartlead"
        fallback, blocks = draft_blocks(intent, shown_reason, text, draft_id, ctx["app_url"], first,
                                        book_label=(book or {}).get("label"))
        if follow_up:
            blocks.insert(2, _context(f"follow up {follow_up}"))
        if ctx.get("pointer"):
            p = ctx["pointer"]
            blocks.insert(2, _context(events_mod._mrkdwn(
                f"\U0001F50E Asking about {pointer_mod.label(p)}" + (f" · {p['why']}" if p.get("why") else ""))))
        elif ctx.get("intro_ask"):
            blocks.insert(2, _context("\U0001F50E No head of leasing or operations found: asking who runs leasing"))
        if self._cc_line(ctx):
            blocks.insert(2, _context(events_mod._mrkdwn(self._cc_line(ctx))))
        draft: dict = {}
        if draft_id:
            moment = ctx.get("reply_moment")
            draft = {"id": draft_id, "status": "pending", "lead_email": state["lead_email"],
                     # The context lines under the text (follow-up date, pointer,
                     # CC), so an Edit re-renders the message whole (2026-10-13).
                     "context_blocks": [b for b in blocks[2:] if b.get("type") == "context"],
                     "first": first, "book_label": (book or {}).get("label"),
                     "reply_time": _iso(moment) if moment else None,
                     "lead_name": name, "campaign_id": ctx["campaign_id"],
                     "channel": state["channel"], "thread_ts": state["thread_ts"],
                     "reply_text": text, "intent": intent, "reason": shown_reason,
                     "gate": reasons, "target": ctx["target"], "app_url": ctx["app_url"],
                     "follow_up_date": follow_up, "offered": offered, "book": book,
                     # A follow-up on a promised date answers no reply of
                     # theirs: its send carries no speed-to-lead line.
                     "followup": bool(ev.get("followup")),
                     # The colleague who wrote + whoever they cc'd (Send keeps them).
                     "cc_extra": list(ctx.get("cc_extra") or []),
                     # Send's Smartlead check (review 2026-10-09): a reply of
                     # ours already queued when this was drafted, and an
                     # auto-send attempt that may have landed.
                     "queued_when_drafted": QUEUED_NOTE in (ctx.get("guard_notes") or []),
                     "send_uncertain_at": uncertain_at,
                     "created_at": _iso(self.now())}
            self.store.put(self.draft_key(draft_id), draft)
        ts = self._post_in_thread(state, fallback, blocks)
        if draft_id and ts:
            draft["message_ts"] = ts
            self.store.put(self.draft_key(draft_id), draft)
            # At most one open draft per thread: the newest one.
            self._supersede_open(state, keep=draft_id, header=REPLACED_BY_DRAFT)
            state["open_drafts"] = [draft_id]
            state["last_draft_at"] = draft["created_at"]
            self.store.put(self.thread_key(state["lead_email"]), state)
        self._set_status(state, "draft waiting for Send")
        self._row.update(ours=f"DRAFT: {text}", how="draft waiting",
                         notes="; ".join(p for p in (row_notes, "; ".join(reasons)) if p)[:300])
        return {**base, "decision": "draft", "draft_id": draft_id, "gate": reasons}

    def gate(self, out: dict, *, lane: str | None, asset_value: str, state: dict,
             allowed_links: set[str], notes: list[str], text: str | None = None) -> list[str]:
        """Every reason this answer must not auto-send. Empty = send."""
        reasons = []
        if not self.config.autosend:
            reasons.append("auto-send is off")
        if out["intent"] not in AUTO_INTENTS:
            reasons.append(f"intent {out['intent']}")
        if not out["auto_send_ok"]:
            reasons.append("agent asked for review")
        if not lane:
            reasons.append("no lane in the campaign name")
        elif not asset_value:
            reasons.append(f"no fixed next step configured for {lane}")
        if int(state.get("auto_sends") or 0) >= self.config.max_auto_sends:
            reasons.append(f"auto-send cap ({self.config.max_auto_sends}) reached")
        reasons += text_guards(out["reply_text"] if text is None else text, intent=out["intent"],
                               asset_value=asset_value, allowed_links=allowed_links,
                               model_text=out["reply_text"],
                               company_names=self._row.get("company_names"))
        reasons += notes
        return reasons

    def availability(self, lane: str | None, lead: str | None, *, lead_tz: str | None = None,
                     exclude: datetime | None = None) -> dict:
        """The lane's calendar, booking link, open days and the rendered
        availability block (Luka, 2026-10-08). A failed or empty fetch keeps
        the link-only block; it never fails the reply. `lead_tz`: nothing
        before 8am theirs; `exclude`: a time Cal.com just refused."""
        lead_tz = lead_tz or cal_mod.TZ
        cal = cal_mod.lane_calendar(self.config.assets, lane)
        link = cal_mod.lane_link(self.config.assets, lane) if lane in LANES else ""
        days: list[dict] = []
        if cal:
            try:
                days = cal_mod.Cal(self.http).days(cal, self.now(), lead_tz=lead_tz, exclude=exclude)
            except Exception as e:
                self.log(kind="calendar", lead=lead, ok=False, error=str(e)[:120])
            else:
                if not days:
                    self.log(kind="calendar", lead=lead, ok=True, days=0)
        block = cal_mod.block(days, link) if link else ""
        offered = cal_mod.offered_record(days, cal, link, lane=lane, at=self.now(),
                                         lead_tz=lead_tz) if link else None
        return {"cal": cal, "link": link, "days": days, "block": block, "offered": offered}

    def _gather(self, ev: dict, state: dict) -> dict:
        """Campaign, lane, the whole Smartlead thread, the reply to answer
        and the ids to answer it with. Reading the thread must succeed: the
        agent never drafts blind."""
        sl = ev.get("smartlead") or {}
        campaign_id = str(ev.get("campaign_id") or state.get("campaign_id") or "").strip()
        if not campaign_id:
            raise ReplyAgentError("the reply came with no campaign id")
        campaign_name = ev.get("campaign_name") or state.get("campaign_name") \
            or self.smartlead.campaign_name(campaign_id)
        lead_id = sl.get("lead_id") or self.smartlead.lead_id(state["lead_email"])
        if not lead_id:
            raise ReplyAgentError("Smartlead has no lead for this address")
        history = self.smartlead.history(campaign_id, str(lead_id))

        # Smartlead's history is NOT chronological, and a reply we queued
        # (scheduled, not yet sent) is a SENT item with `time: null` (both
        # verified live 2026-10-08): sort by parsed time, queued last.
        def order(item: dict):
            moment = _parse_time(item.get("time"))
            return (moment is None, moment or datetime.min.replace(tzinfo=timezone.utc))

        thread = []
        queued = False
        for item in sorted(history, key=order):
            kind = str(item.get("type") or "").upper()
            pending = kind == "SENT" and not item.get("time")
            queued = queued or pending
            thread.append({"who": "us" if kind == "SENT" else "them",
                           "time": "queued, not sent yet" if pending else item.get("time"),
                           "subject": item.get("subject"),
                           "text": html_to_text(item.get("email_body"))[:MAX_MESSAGE_CHARS],
                           "_raw": item})
        thread = thread[-MAX_THREAD_MESSAGES:]
        replies = [m for m in thread if m["who"] == "them"]
        wanted = _norm_id(sl.get("message_id"))
        match = next((m for m in reversed(replies)
                      if wanted and _norm_id(m["_raw"].get("message_id")) == wanted), None)
        # An inbox-check reply is not in Smartlead yet: never fall back to an
        # OLDER reply of theirs (2026-10-09: a second reply from a Microsoft
        # sender's lead was answered as their first one, quote and all).
        match = match or (replies[-1] if replies and ev.get("reply_source") != "inbox_check" else None)

        notes: list[str] = []
        if queued:
            notes.append(QUEUED_NOTE)
        if match:
            raw = match["_raw"]
            target = {"stats_id": raw.get("stats_id"), "message_id": raw.get("message_id"),
                      "time": raw.get("time"), "email_body": raw.get("email_body") or ""}
            reply_text = match["text"]
            reply_moment = _parse_time(raw.get("time"))
        elif ev.get("reply_source") == "inbox_check":
            # Found by our 2-minute check before Smartlead saw it: answer on
            # our SENT's stats_id alone (verified live 2026-10-08: same
            # thread, no reply_message_id needed).
            target = {"stats_id": sl.get("stats_id"), "message_id": None, "time": None,
                      "email_body": "", "quote": their_quote_source(ev, state)}
            reply_text = html_to_text(ev.get("reply_raw") or ev.get("reply_text"))
            reply_moment = _parse_time(ev.get("reply_time"))
            thread.append({"who": "them", "time": ev.get("reply_time"), "subject": None,
                           "text": reply_text[:MAX_MESSAGE_CHARS], "_raw": {}})
        else:
            target = {"stats_id": sl.get("stats_id"), "message_id": sl.get("message_id"),
                      "time": ev.get("reply_time"), "email_body": ev.get("reply_raw") or ""}
            reply_text = html_to_text(ev.get("reply_raw") or ev.get("reply_text"))
            reply_moment = _parse_time(ev.get("reply_time"))
            notes.append("their reply is not in Smartlead's history yet")
        if not (target["stats_id"] and (target["message_id"] or ev.get("reply_source") == "inbox_check")):
            target = None
        if reply_moment and any(m["who"] == "us" and (_parse_time(m["_raw"].get("time"))
                                                      or reply_moment) > reply_moment
                                for m in thread):
            notes.append("already answered in Smartlead after this reply")
        who = self._correspondents(ev, state, match["_raw"] if match else None)
        for m in thread:
            m.pop("_raw", None)
        return {"campaign_id": campaign_id, "campaign_name": campaign_name, "lead_id": lead_id,
                "lane": lane_of(campaign_name), "thread": thread, "reply_text": reply_text,
                "reply_moment": reply_moment, "target": target, "guard_notes": notes,
                "app_url": sl.get("app_url") or sl.get("inbox_link"),
                "sent_urls": chase_mod.sent_urls(history), **who}

    def _correspondents(self, ev: dict, state: dict, raw: dict | None) -> dict:
        """Who wrote this reply and who else is on it (2026-10-09: a colleague
        or a CC'd person may answer for the lead). Smartlead's REPLY item
        (`from`, `cc`, verified live 2026-10-09) first, then the hand-off's
        `reply_from` / `reply_cc`. `cc_extra`: the writer when not the lead
        (a +tag lead's base address is the lead) and everyone they cc'd,
        never the lead, our own mailbox or its domain; REPLY_CC is added on
        top by `_send`. `writer_note` tells the model whom to greet."""
        raw, given = raw or {}, ev.get("reply_from") or {}
        lead = str(state.get("lead_email") or ev.get("lead_email") or "").strip().lower()
        writer = (_addresses(raw.get("from")) or _addresses(given.get("email")) or [""])[0]
        ours = _addresses([raw.get("to"), (ev.get("smartlead") or {}).get("sender_mailbox")])
        our_domains = {a.rpartition("@")[2] for a in ours}
        always = _addresses(self.config.reply_cc)       # REPLY_CC: `_send` puts it first anyway
        other = bool(writer) and _base_address(writer) != _base_address(lead)
        cc_extra: list[str] = []
        for address in ([writer] if other else []) + _addresses(raw.get("cc")) + _addresses(ev.get("reply_cc")):
            if (_base_address(address) != _base_address(lead) and address not in cc_extra
                    and address not in always and address.rpartition("@")[2] not in our_domains):
                cc_extra.append(address)
        cc_extra = cc_extra[:MAX_EXTRA_CC]
        notes = []
        lead_name = str(state.get("lead_name") or ev.get("lead_name") or "").strip()
        lead_first = _first_name(lead_name) if lead_name and "@" not in lead_name else "the lead"
        name = ""
        if other:
            name = str(given.get("name") or "").strip() if _addresses(given.get("email")) in ([], [writer]) else ""
            name = name if name and name.lower() != lead_name.lower() and "@" not in name \
                else referrals_mod.name_from_address(writer)
            notes.append(WRITER_EXTRA.format(
                who=f"{name} " if name else "", email=writer, lead_first=lead_first, lead_email=lead,
                hint=f"; their address suggests {name.split()[0]}" if name else ""))
        others = [a for a in cc_extra if a != writer]
        if others:
            notes.append(CC_EXTRA.format(cc=", ".join(others)))
        # The writer's name: Book it books a colleague as the attendee (2026-10-09).
        return {"writer": {"email": writer, "other": other, "name": name}, "cc_extra": cc_extra,
                "writer_note": "\n".join(notes)}

    @staticmethod
    def _cc_line(ctx: dict) -> str:
        """'Written by sam@acme.com, not the lead · also cc: sam@acme.com,
        bob@acme.com' for the draft / sent message; '' when nobody extra."""
        extra, writer = ctx.get("cc_extra") or [], ctx.get("writer") or {}
        if not extra:
            return ""
        head = f"Written by {writer['email']}, not the lead · " if writer.get("other") else ""
        return f"{head}also cc: {', '.join(extra)}"

    def _send(self, ctx: dict, reply_text: str, *, schedule: bool) -> tuple[datetime, bool]:
        """POST reply-email-thread. Returns `(when, scheduled)`. Scheduled
        (auto-send with a delay > 0): `scheduled_time = max(their reply +
        delay, now + 30 s)`. Otherwise (the Send button, or delay 0): no
        `scheduled_time`, Smartlead's next queue cycle."""
        target = ctx["target"]
        if not target:
            raise ReplyAgentError("no Smartlead ids to answer with")
        now = self.now()
        send_at = now
        body = {"email_stats_id": target["stats_id"], "email_body": text_to_html(reply_text),
                "add_signature": False}
        if target.get("message_id"):
            body.update(reply_message_id=target["message_id"], reply_email_time=target["time"])
            if target.get("ours"):
                # A bump on OUR SENT (`touch_target`): no reply_email_body,
                # so Smartlead appends no quote headed with the lead's name;
                # we quote our own email, attributed to us (2026-10-09).
                body["email_body"] += our_quote(target)
            else:
                body["reply_email_body"] = target["email_body"]
        elif target.get("quote"):
            # An inbox-check answer (a Microsoft sender's reply found before
            # Smartlead saw it): no message id, so Smartlead quotes nothing;
            # we quote THEIR message ourselves, Gmail's format (audit 2026-10-09).
            body["email_body"] += our_quote(target["quote"], default_name="")
        cc = cc_join(self.config.reply_cc, ctx.get("cc_extra"))
        if cc:
            # The one place a reply is sent: every path (auto, Send, Book it,
            # objection, follow-up, replay) carries the cc: REPLY_CC first,
            # then a colleague who wrote and anyone they cc'd (2026-10-09).
            body["cc"] = cc
        scheduled = schedule and self.config.send_delay_seconds > 0
        if scheduled:
            base = ctx.get("reply_moment") or now
            send_at = max(base + timedelta(seconds=self.config.send_delay_seconds),
                          now + timedelta(seconds=SCHEDULE_FLOOR_S))
            body["scheduled_time"] = _iso(send_at)
        self.smartlead.reply(ctx["campaign_id"], body)
        if not scheduled:
            # Sent now: the moment the call succeeded (speed to lead, sheet L).
            send_at = self.now()
        return send_at, scheduled

    # slack helpers --------------------------------------------------------

    def _supersede_open(self, state: dict, *, keep: str | None, header: str) -> None:
        """Every open draft in the thread except `keep` is superseded; the
        caller saves `state` afterwards."""
        for draft_id in list(state.get("open_drafts") or []):
            if draft_id != keep:
                self._mark_superseded(draft_id, header)
        state["open_drafts"] = [d for d in (state.get("open_drafts") or []) if d == keep]

    def _mark_superseded(self, draft_id: str, header: str, draft: dict | None = None, *,
                         delete: bool | None = None) -> None:
        """Buttons off, header replaced, text kept (grey); status
        `superseded`; the sheet row's J (How) only. The Slack message is
        deleted unless `delete` is False (default: every header but
        ALREADY_REPLACED). Never raises."""
        try:
            draft = draft or self.store.get(self.draft_key(draft_id))
        except Exception as e:
            self.log(kind="supersede_failed", draft=draft_id, error=type(e).__name__)
            return
        if not draft or draft.get("status") not in ("pending", "superseded"):
            return
        first_time = draft.get("status") == "pending"
        draft.update(status="superseded", superseded_at=draft.get("superseded_at") or _iso(self.now()))
        if self._claim(self.draft_key(draft_id), draft, "status") is not None:
            return  # a Send click got it first: it is being sent, not replaced
        if draft.get("message_ts") and not draft.get("deleted"):
            deleted = False
            if (header != ALREADY_REPLACED) if delete is None else delete:
                # Luka, 2026-10-08: "if there are two emails from the lead
                # (rare) then delete your draft above".
                try:
                    self.slack.delete(draft["channel"], draft["message_ts"])
                    deleted = True
                except ReplyAgentError as e:
                    self.log(kind="slack_error", lead=draft.get("lead_email"), error=str(e))
            if deleted:
                draft["deleted"] = True
                self.store.put(self.draft_key(draft_id), draft)
            else:
                text, blocks = replaced_blocks(header, draft.get("reply_text") or "")
                try:
                    self.slack.update(draft["channel"], draft["message_ts"], text, blocks)
                except ReplyAgentError as e:
                    self.log(kind="slack_error", lead=draft.get("lead_email"), error=str(e))
        if first_time:
            self.refresh_digest()
        if first_time and self.sheet.enabled and draft.get("sheet_row"):
            how = "replaced by newer draft" if header == REPLACED_BY_DRAFT else "replaced by newer reply"
            try:
                self.sheet.update_how(draft["sheet_row"], how)
            except Exception as e:
                self.log(kind="sheet_failed", lead=draft.get("lead_email"),
                         error=str(e) if isinstance(e, SheetError) else type(e).__name__)

    @staticmethod
    def _record_speed(state: dict, sent_at: datetime, seconds: int | None, by: str) -> None:
        """`speed_to_lead` on the thread state, one `{at, seconds, by}` per
        send that answered a reply (for averages later); the caller saves."""
        if seconds is not None:
            state.setdefault("speed_to_lead", []).append(
                {"at": _iso(sent_at), "seconds": seconds, "by": by})

    def _post_in_thread(self, state: dict, text: str, blocks: list) -> str | None:
        try:
            return self.slack.post(state["channel"], text, blocks, thread_ts=state["thread_ts"])
        except ReplyAgentError as e:
            self.log(kind="slack_error", lead=state.get("lead_email"), error=str(e))
            return None

    def _set_status(self, state: dict, status: str) -> None:
        # Kept on the state (saved by the caller's next put) so the parent
        # can be redrawn later with its footer (`rebuild_parents`).
        state["status"] = status
        if state.get("parent_blocks"):
            if state.get("kind") in COMPACT_KINDS:
                # The compact parent: its second line is the status.
                line = OBJECTION_HINT if status.startswith("draft waiting") else status
                blocks = list(state["parent_blocks"]) + [_context(line)]
            else:
                blocks = _with_status(state["parent_blocks"], status, state.get("campaign_name"))
            try:
                self.slack.update(state["channel"], state["thread_ts"],
                                  state.get("title")
                                  or f"{POSITIVE_TITLE} from {state.get('lead_name')}", blocks)
            except ReplyAgentError as e:
                self.log(kind="slack_error", lead=state.get("lead_email"), error=str(e))
        if not status.startswith("drafting"):
            # The parent's status reaction follows every settled state; never
            # mid-turn, so an auto-sent yes goes straight to ✅ (2026-10-09).
            self._sync_thread_reaction(state)

    # status reactions on the parents (Luka, 2026-10-09) --------------------

    def _apply_reaction(self, channel: str | None, ts: str | None, want: str, have: str | None,
                        *, clean: bool = False, lead: str | None = None) -> str:
        """Add `want` to one parent, then take off the one the bot added before
        (`have`; with `clean`, every other status reaction). "" when `want` is
        on, else the error. Never raises and never blocks a reply: a refusal
        (`missing_scope` while the bot lacks reactions:write) is one
        `reaction_failed` log line."""
        if not (channel and ts):
            return "no parent message"
        try:
            self.slack.react(channel, ts, want)
        except Exception as e:
            error = str(e)[:160] if isinstance(e, ReplyAgentError) else type(e).__name__
            self.log(kind="reaction_failed", lead=lead, ts=ts, reaction=want, error=error)
            return error
        for old in (STATUS_REACTIONS if clean else (have,)):
            if old and old != want:
                try:
                    self.slack.unreact(channel, ts, old)
                except Exception as e:
                    self.log(kind="reaction_failed", lead=lead, ts=ts, reaction=old, step="remove",
                             error=str(e)[:160] if isinstance(e, ReplyAgentError) else type(e).__name__)
        return ""

    def _sync_thread_reaction(self, state: dict, *, clean: bool = False, reread: bool = False) -> str:
        """The thread parent's reaction in line with `state` (`status_reaction`);
        the name is kept on the state, so the same reaction twice is a no-op,
        and a change is saved with the state. `reread` (the backfill) saves
        the reaction onto a fresh read of the state. "" when the parent
        carries it, else the error."""
        want = status_reaction(state)
        if state.get("reaction") == want and not clean:
            return ""
        error = self._apply_reaction(state.get("channel"), state.get("thread_ts"), want,
                                     state.get("reaction"), clean=clean, lead=state.get("lead_email"))
        if error or not state.get("lead_email"):
            return error
        state["reaction"] = want
        key = self.thread_key(state["lead_email"])
        try:
            target = (self.store.get(key) or state) if reread else state
            target["reaction"] = want
            self.store.put(key, target)
        except Exception as e:
            self.log(kind="reaction_failed", lead=state.get("lead_email"),
                     error=f"state save {type(e).__name__}")
        return ""

    def _sync_referral_reaction(self, rec: dict, *, clean: bool = False, reread: bool = False) -> str:
        """The referral card parent's reaction (`referral_reaction`): the
        2-line parent (`card.parent_ts`) or an old single-message card
        (`card.ts`). Same rules as `_sync_thread_reaction`."""
        card = rec.get("card") or {}
        want = referral_reaction(rec)
        if rec.get("reaction") == want and not clean:
            return ""
        error = self._apply_reaction(card.get("channel"), card.get("parent_ts") or card.get("ts"), want,
                                     rec.get("reaction"), clean=clean, lead=rec.get("y_email"))
        if error or not rec.get("y_email"):
            return error
        rec["reaction"] = want
        key = self.referral_key(rec["y_email"])
        try:
            target = (self.store.get(key) or rec) if reread else rec
            target["reaction"] = want
            self.store.put(key, target)
        except Exception as e:
            self.log(kind="reaction_failed", lead=rec.get("y_email"), error=f"state save {type(e).__name__}")
        return ""

    def backfill_reactions(self, apply: bool = False) -> dict:
        """`reply_agent reactions`: the right status reaction on every existing
        thread parent (`reply-threads/`) and referral card parent
        (`referrals/`). Dry unless `apply`; idempotent (a parent whose stored
        reaction already matches is left alone). An apply also takes off the
        other two status reactions, so each parent ends with exactly one."""
        targets = []
        for key in self.store.list(f"{self.config.prefix}reply-threads/"):
            try:
                state = self.store.get(key) or {}
            except Exception as e:
                targets.append({"kind": "thread", "lead": key, "action": f"skip: unreadable ({type(e).__name__})"})
                continue
            item = {"kind": "thread", "lead": state.get("lead_email") or key,
                    "thread_kind": state.get("kind") or "alert", "channel": state.get("channel"),
                    "ts": state.get("thread_ts"), "reaction": status_reaction(state),
                    "had": state.get("reaction")}
            if not (state.get("channel") and state.get("thread_ts")):
                item.update(action="skip: no parent message", reaction=None)
            elif state.get("reaction") == item["reaction"]:
                item["action"] = "unchanged"
            elif not apply:
                item["action"] = "would set"
            else:
                error = self._sync_thread_reaction(state, clean=True, reread=True)
                item["action"] = f"failed: {error}" if error else "set"
            targets.append(item)
        for key in self.store.list(f"{self.config.prefix}referrals/"):
            try:
                rec = self.store.get(key) or {}
            except Exception as e:
                targets.append({"kind": "referral", "lead": key, "action": f"skip: unreadable ({type(e).__name__})"})
                continue
            card = rec.get("card") or {}
            item = {"kind": "referral", "lead": rec.get("y_email") or key, "status": rec.get("status"),
                    "channel": card.get("channel"), "ts": card.get("parent_ts") or card.get("ts"),
                    "reaction": referral_reaction(rec), "had": rec.get("reaction")}
            if not (item["channel"] and item["ts"]):
                item.update(action="skip: no card", reaction=None)
            elif rec.get("reaction") == item["reaction"]:
                item["action"] = "unchanged"
            elif not apply:
                item["action"] = "would set"
            else:
                error = self._sync_referral_reaction(rec, clean=True, reread=True)
                item["action"] = f"failed: {error}" if error else "set"
            targets.append(item)
        result = {"ok": True, "action": "reactions", "apply": apply, "targets": targets,
                  "set": sum(1 for t in targets if t["action"] == "set"),
                  "would_set": sum(1 for t in targets if t["action"] == "would set"),
                  "failed": sum(1 for t in targets if t["action"].startswith("failed"))}
        self.log(kind="reactions", apply=apply, scanned=len(targets), set=result["set"],
                 would_set=result["would_set"], failed=result["failed"])
        return result

    # systematic unsubscribe (Luka, 2026-10-09) -----------------------------

    def _opt_out_check(self, ev: dict, email: str, key: str, state: dict | None) -> dict | None:
        """Runs before every other path. A lead already unsubscribed is never
        answered. A reply whose words ask us to stop (`opt_out_words`) is
        read by the objection model too (`opt_out`): both agree, the lead is
        unsubscribed now; only the keyword (the model says no, or failed),
        a hard no (`_possible_opt_out`). None: not an opt-out, carry on.
        Auto-replies and the re-run after an old card's "Not an opt-out" are
        never checked; a reply only the model reads as an opt-out is caught
        in `_objection_turn`."""
        if is_machine_reply(ev) or ev.get("opt_out_cleared"):
            return None
        said = their_words(ev, html_to_text(ev.get("reply_raw") or ev.get("reply_text")))
        if is_opted_out(state):
            return self._after_opt_out(ev, email, key, state, said)
        # Our own "Either way, I'll stop emailing." quoted under a header
        # reply_body missed is never their words (review 2026-10-09).
        keyword = opt_out_words(without_our_stop_line(said))
        if not keyword:
            return None
        stub = {"lead_email": email, "campaign_id": ev.get("campaign_id") or (state or {}).get("campaign_id"),
                "campaign_name": ev.get("campaign_name") or (state or {}).get("campaign_name")}
        ctx, model, usage = None, None, None
        try:
            ctx, out, usage = self._objection_model(ev, stub)
            model = out.get("opt_out") is True
        except Exception as e:
            self.log(kind="opt_out_model_failed", lead=email,
                     error=str(e)[:120] if isinstance(e, ReplyAgentError) else type(e).__name__)
        writer = (ctx or {}).get("writer") or {}
        if (writer.get("other") and model
                and writer_is_the_lead(writer.get("email"), email,
                                       ev.get("lead_name") or (state or {}).get("lead_name"),
                                       html_to_text(ev.get("reply_raw") or ev.get("reply_text")))):
            # Both reads agree and the lead signed it from their own second
            # address at their company (Kelsey Richtmyer, 2026-10-12): the
            # lead's opt-out, unsubscribed like any other.
            self.log(kind="opt_out_second_address", lead=email, writer=writer.get("email"))
            return self._opt_out(ev, email, key, state, said, ctx=ctx, usage=usage)
        if writer.get("other"):
            # A colleague or a cc'd person asked (review 2026-10-09): the LEAD
            # is never unsubscribed on someone else's words. Under Luka's "no
            # unsubscribe alerts in slack" (2026-10-09) that is a quiet hard
            # no, not a card.
            return self._possible_opt_out(ev, email, key, state, ctx=ctx, keyword=keyword, model=model,
                                          usage=usage,
                                          fired=f"written by {writer.get('email') or 'someone else'}, not the lead")
        if model:
            return self._opt_out(ev, email, key, state, said, ctx=ctx, usage=usage)
        return self._possible_opt_out(ev, email, key, state, ctx=ctx, keyword=keyword, model=model, usage=usage)

    @staticmethod
    def _lead_names(ev: dict, state: dict | None, email: str) -> tuple[str, str]:
        state = state or {}
        return (ev.get("lead_name") or state.get("lead_name") or email,
                ev.get("company_name") or state.get("company_name") or "")

    def _stop_state(self, state: dict | None, ev: dict, email: str, key: str, ts: str | None,
                    name: str, company: str, ctx: dict | None = None) -> dict:
        """The thread state this reply lands on: the lead's own thread (this
        reply marked processed), or with no thread a state with no
        conversation (kind `unsubscribe`) whose parent is `ts` (None: no
        Slack message since 2026-10-09). The caller saves it."""
        now = _iso(self.now())
        if state is None:
            return {"channel": self.config.channel, "thread_ts": ts, "kind": UNSUB_KIND,
                    "campaign_id": ev.get("campaign_id"),
                    "campaign_name": ev.get("campaign_name") or (ctx or {}).get("campaign_name"),
                    "lead_email": email, "lead_name": name, "company_name": company,
                    "auto_sends": 0, "manual_sends": 0, "processed_message_ids": [key],
                    "opened_at": now, "last_reply_at": now}
        state["processed_message_ids"] = ((state.get("processed_message_ids") or [])
                                          + [key])[-PROCESSED_IDS_KEPT:]
        state["last_reply_at"] = now
        return state

    def _row_from_ctx(self, ctx: dict | None) -> None:
        if ctx:
            self._row.update(campaign=ctx["campaign_name"], lane=ctx["lane"], reply_text=ctx["reply_text"],
                             reply_moment=ctx.get("reply_moment"))

    def _opt_out(self, ev: dict, email: str, key: str, state: dict | None, said: str, *,
                 ctx: dict | None = None, usage: dict | None = None) -> dict:
        """Both reads agree: unsubscribed now, by "auto". Nothing in Slack
        (Luka, 2026-10-09: "i dont want unsubscribe alerts in slack"): no
        line, no reaction, their reply not posted. Their own thread, when
        they have one, is stopped (`_mark_opted_out`: open drafts deleted,
        the parent reads "⛔ unsubscribed"). A step that failed is in the
        sheet's Notes and the `opt_out` log line. Never an email. Intent
        "unsubscribed" for the lists (Stopped - unsubscribed)."""
        name, company = self._lead_names(ev, state, email)
        results = self._block_lead(email, ev.get("person_id"))
        problems = unsub_problems(results)
        short = said_line(said)
        state = self._stop_state(state, ev, email, key, None, name, company, ctx)
        self._mark_opted_out(state, short, by="auto", results=results, line_ts=None)
        self._row_from_ctx(ctx)
        self._row.update(name=name, company=company, type="unsubscribed", how="no reply (opt-out)",
                         notes="; ".join(problems), category_override=3)
        return {"ok": True, "action": "unsubscribed", "by": "auto", "intent": "unsubscribed", **results,
                **({"usage": usage} if usage else {})}

    def _possible_opt_out(self, ev: dict, email: str, key: str, state: dict | None, *, ctx: dict | None,
                          keyword: str, model: bool | None, usage: dict | None = None,
                          fired: str = "") -> dict:
        """Only one read says opt-out, or someone other than the lead wrote
        it (Luka, 2026-10-09): a hard no, nothing in Slack. Quiet, never
        answered, never chased, category 3, NOT unsubscribed. No thread:
        nothing kept (as any hard no). Their own thread: the reply marked
        processed, open drafts deleted, the chase Stopped, `possible_opt_out`
        on the state, the parent ⚪. The sheet row says which check fired
        (`fired`: "written by <address>, not the lead" for a colleague); the
        lists read Closed - said no."""
        name, company = self._lead_names(ev, state, email)
        fired = fired or ("model" if not keyword else "keyword" if model is False else "keyword, model failed")
        if state is not None:
            state = self._stop_state(state, ev, email, key, None, name, company, ctx)
            state["possible_opt_out"] = {"at": state["last_reply_at"], "keyword": bool(keyword), "model": model,
                                         "fired": fired}
            # Never "unsubscribed" in the reason: the lists read that as Stopped - unsubscribed.
            state.update(chase_status=chase_mod.STOPPED, chase_reason="a hard no (possible opt-out)")
            self._supersede_open(state, keep=None, header=POSSIBLE_OPT_OUT_HEADER)
            self.store.put(self.thread_key(email), state)
            self._set_status(state, "possible opt-out: a hard no, not answered")
            self.store.put(self.thread_key(email), state)
        self._row_from_ctx(ctx)
        self._row.update(name=name, company=company, type="hard no", how="no reply needed",
                         notes=f"possible opt-out ({fired}), not unsubscribed", category_override=3)
        self.log(kind="possible_opt_out", lead=email, keyword=bool(keyword), model=model)
        return {"ok": True, "action": "hard_no", "objection": "hard_no", "possible_opt_out": fired,
                "opt_out_keyword": bool(keyword), "opt_out_model": model,
                **({"usage": usage} if usage else {})}

    def _after_opt_out(self, ev: dict, email: str, key: str, state: dict, said: str) -> dict:
        """They wrote again after unsubscribing: posted in their thread, never
        answered (no model call, nothing sent)."""
        name, company = self._lead_names(ev, state, email)
        state = self._stop_state(state, ev, email, key, None, name, company)
        self.store.put(self.thread_key(email), state)
        when = str((state.get("opted_out") or {}).get("at") or "")[:10]
        fallback, blocks = their_reply_blocks(name, said, ev.get("reply_class"), False)
        blocks.append(_context(f"⛔ Unsubscribed {when}: not answered, nothing is sent."))
        if state.get("thread_ts"):
            self._post_in_thread(state, fallback, blocks)
        self._row.update(name=name, company=company, how="no reply (unsubscribed)",
                         notes=f"unsubscribed {when}")
        return {"ok": True, "action": "after_opt_out"}

    def _block_lead(self, email: str, person_id: str | None) -> dict:
        """The writes of an opt-out, each on its own (one failing never skips
        the next): Smartlead global unsubscribe (irreversible), Attio
        do_not_contact, every Campaign queue entry removed."""
        results = {"smartlead": self._smartlead_unsubscribe(email)}
        results.update(self._attio_block(email, person_id))
        self.log(kind="opt_out", lead=email, **results)
        return results

    def _smartlead_unsubscribe(self, email: str) -> str:
        """`SmartleadProvider.unsubscribe_lead` (global, IRREVERSIBLE; this is
        its sanctioned caller) over this agent's transport, so the key never
        reaches an error and the selftest's fakes answer it."""
        if not self.config.smartlead_key:
            return "failed: SMARTLEAD_API_KEY is not set"  # the provider would no-op and say True
        from .smartlead import SmartleadProvider
        provider = SmartleadProvider(api_key=self.config.smartlead_key, dry_run=False, logger=lambda m: None)
        provider._request = lambda method, path, body=None, params=None: self.smartlead._call(
            method, path, body=body, params=params)
        try:
            done = provider.unsubscribe_lead(email)
        except Exception as e:
            return "failed: " + (str(e)[:120] if isinstance(e, ReplyAgentError) else type(e).__name__)
        return "unsubscribed" if done else "no lead for this address"

    def _attio_block(self, email: str, person_id: str | None) -> dict:
        """Attio: the person found by email (else the hand-off's record id),
        do_not_contact = true merged by record id (left alone when already
        set), then every entry they have on the Campaign queue deleted. Dev
        (`DEV_FIXTURES`, no Attio key) skips it."""
        if self.config.dev_fixtures:
            return {"attio": "skipped (dev)", "queue": "skipped (dev)", "queue_removed": 0}

        def short(e: Exception) -> str:
            return str(e)[:120] if isinstance(e, (ReplyAgentError, RuntimeError)) else type(e).__name__

        from .attio import Attio
        try:
            writer = self._attio_factory() if self._attio_factory else Attio(dry_run=False)
            person = writer.resolve_by("people", "email_addresses", email)
            rid = Attio.record_id(person) if person else str(person_id or "")
            if not rid:
                return {"attio": "no person with this address", "queue": "skipped", "queue_removed": 0}
            already = bool(person) and Attio.value(person, "do_not_contact") is True
            if not already:
                writer.merge("people", rid, {"do_not_contact": True})
        except Exception as e:
            return {"attio": f"failed: {short(e)}", "queue": "skipped", "queue_removed": 0}
        out = {"attio": "do_not_contact already set" if already else "do_not_contact set",
               "attio_person": rid, "queue": "not queued", "queue_removed": 0}
        try:
            entries = (writer._request("GET", f"/objects/people/records/{rid}/entries") or {}).get("data") or []
            for entry in entries:
                if entry.get("list_api_slug") == CAMPAIGN_QUEUE_SLUG or entry.get("list_id") == CAMPAIGN_QUEUE_LIST_ID:
                    writer._request("DELETE", f"/lists/{entry['list_id']}/entries/{entry['entry_id']}")
                    out.update(queue="removed", queue_removed=out["queue_removed"] + 1)
        except Exception as e:
            out["queue"] = f"failed: {short(e)}"
        return out

    def _mark_opted_out(self, state: dict, said: str, *, by: str, results: dict,
                        line_ts: str | None) -> None:
        """The thread stops for good: `opted_out` on the state (when, by whom,
        their words, each write's result), a promised follow-up dropped (kept
        inside the record), an objection closed, every open draft superseded
        (its Slack message deleted, so it can never be sent), a pending card
        resolved, the parent's status "⛔ unsubscribed" (⚪). Saved."""
        now = _iso(self.now())
        record = {"at": now, "by": by, "said": said, "line_ts": line_ts, **results}
        if state.get("follow_up"):
            record["follow_up"] = state.pop("follow_up")
        objection = state.get("objection") if state.get("kind") == "objection" else None
        if objection and not objection.get("closed_at"):
            objection.update(closed_at=now, closed_reason="unsubscribed")
        pending = state.get(UNSUB_CONFIRM) or {}
        if pending.get("status") in ("pending", "working"):
            pending.update(status="unsubscribed", resolved_by=pending.get("resolved_by") or by,
                           resolved_at=pending.get("resolved_at") or now)
        state["opted_out"] = record
        self._supersede_open(state, keep=None, header=UNSUBSCRIBED_HEADER)
        self.store.put(self.thread_key(state["lead_email"]), state)
        self._set_status(state, "⛔ unsubscribed")
        self.store.put(self.thread_key(state["lead_email"]), state)

    def _unsub_row(self, pending: dict, values: list, note: str) -> None:
        """The card's sheet row after a click: H-J (Type, Our response, How)
        and a note. Never raises."""
        row = pending.get("sheet_row")
        if not (self.sheet.enabled and row):
            return
        try:
            self.sheet.update_cells(row, "H", "J", values)
        except Exception as e:
            self.log(kind="sheet_failed", error=str(e) if isinstance(e, SheetError) else type(e).__name__)
        self._note_row(row, pending.get("sheet_notes"), note)

    def _update_message(self, channel: str | None, ts: str | None, text: str, blocks: list,
                        lead: str) -> None:
        if channel and ts:
            try:
                self.slack.update(channel, ts, text, blocks)
            except ReplyAgentError as e:
                self.log(kind="slack_error", lead=lead, error=str(e))

    def _handle_unsub_action(self, kind: str, value: str | None, user: str) -> dict:
        """An old card's buttons (none are posted since 2026-10-09; value =
        the lead's address). Unsubscribe: the opt-out by `user`, the card
        becomes the ⚪ line. Not an opt-out: the
        reply goes through the normal flow (the objection path, a question,
        or their own thread) as a draft, on its original sheet row, and the
        card says what happened. A second click is a no-op."""
        email = str(value or "").strip().lower()
        key = self.thread_key(email)
        try:
            state = self.store.get(key) if email else None
        except Exception as e:
            return {"ok": False, "action": "state_unreadable", "error": type(e).__name__}
        pending = (state or {}).get(UNSUB_CONFIRM)
        if not pending:
            return {"ok": False, "action": "unknown_unsub"}
        if pending.get("status") != "pending":
            return {"ok": True, "action": "noop", "status": pending.get("status")}
        pending.update(status="working", resolved_by=user, resolved_at=_iso(self.now()))
        self.store.put(key, state)
        ev = dict(pending.get("ev") or {})
        name, company = pending.get("lead_name") or email, pending.get("company_name") or ""
        said, channel, ts = pending.get("said") or "", pending.get("channel"), pending.get("ts")
        own_thread = state.get("kind") != UNSUB_KIND
        if kind == "unsub":
            results = self._block_lead(email, ev.get("person_id"))
            problems = unsub_problems(results)
            text, blocks = unsubscribed_blocks(name, company, said, problems, by=user)
            self._update_message(channel, ts, text, blocks, email)
            if own_thread:
                words = their_words(ev, html_to_text(ev.get("reply_raw") or ev.get("reply_text")))
                fallback, reply_blocks = their_reply_blocks(name, words, ev.get("reply_class"), False)
                if state.get("thread_ts"):
                    self._post_in_thread(state, fallback, reply_blocks)
                self._apply_reaction(channel, ts, REACTION_ARCHIVED, REACTION_PENDING, lead=email)
            self._mark_opted_out(state, said, by=user, results=results, line_ts=ts)
            # The chase stops (Stopped) and Luka's Attio lists say so (one write).
            state.update(chase_status=chase_mod.STOPPED, chase_reason=f"unsubscribed (opted out by {user})")
            self._chase_refresh(state, force=True, sync=False)
            self._lead_lists(state, email, intent="unsubscribed")
            self._unsub_row(pending, ["unsubscribed", "", "no reply (opt-out)"],
                            "; ".join([f"unsubscribed by {user}"] + problems))
            category = None
            if self.config.category_writes and ev.get("campaign_id"):
                category = self.apply_category(email, str(ev["campaign_id"]), 3)
            return {"ok": True, "action": "unsubscribed", "by": user, **results,
                    **({"category": category} if category else {})}
        # Not an opt-out: answered exactly as it would have been, as a draft.
        pending["status"] = "not_opt_out"
        self.store.put(key, state)
        if own_thread:
            self._apply_reaction(channel, ts, REACTION_ARCHIVED, REACTION_PENDING, lead=email)
        else:
            self._sync_thread_reaction(state)  # the card is this state's parent: ⚪
        replay ={**ev, "replay": True, "force_draft": True, "opt_out_cleared": True}
        result = self.handle_reply(replay)
        try:
            fresh = self.store.get(key) or {}
        except Exception:
            fresh = {}
        if fresh and fresh.get(UNSUB_CONFIRM, {}).get("ts") != ts:
            fresh[UNSUB_CONFIRM] = pending  # a stub was replaced by their new thread
            self.store.put(key, fresh)
        action = result.get("action")
        outcome = ("a draft is waiting in its thread" if result.get("decision") == "draft"
                   else "a hard no: closed, not answered" if action in ("hard_no", "objection_closed")
                   else "nothing to answer" if action in ("quiet", "posted_auto_reply", "empty_reply")
                   else f"couldn't answer: {result.get('error') or action}")
        line = f"↩️ Not an opt-out (by {user}): {outcome}"
        text, blocks = unsub_card_blocks(name, company, said, email, "", with_actions=False, status_line=line)
        self._update_message(channel, ts, text, blocks, email)
        row = pending.get("sheet_row")
        if row and self.sheet.enabled:
            self._unsub_row(pending, self.sheet_row(replay, email, result)[7:10], f"not an opt-out ({user})")
            if result.get("draft_id"):
                try:
                    draft = self.store.get(self.draft_key(result["draft_id"]))
                    if draft:
                        draft.update(sheet_row=row, sheet_notes=pending.get("sheet_notes") or "")
                        self.store.put(self.draft_key(result["draft_id"]), draft)
                except Exception as e:
                    self.log(kind="sheet_failed", lead=email, error=f"draft row link {type(e).__name__}")
            self._remember_row(email, {**result, "sheet_row": row})
        return {"ok": True, "action": "not_opt_out", "by": user, "reply_action": result.get("action"),
                "decision": result.get("decision"), "draft_id": result.get("draft_id")}

    def _fail(self, state: dict, reason: str) -> dict:
        fallback, blocks = failure_blocks(reason)
        self._post_in_thread(state, fallback, blocks)
        self._set_status(state, "couldn't draft, reply in Smartlead")
        return {"decision": "failed", "error": reason}

    def _orphan_failure(self, ev: dict, reason: str) -> None:
        """No thread to post into: one top-level message so the reply is
        never silent."""
        who = ev.get("lead_name") or ev.get("lead_email") or "a lead"
        text = (f"⚠️ Fast reply couldn't handle a reply from {events_mod._mrkdwn(who)}: "
                f"{events_mod._mrkdwn(reason)}. Reply in Smartlead.")
        try:
            self.slack.post(self.config.channel, text, [_section(text)])
        except ReplyAgentError as e:
            self.log(kind="slack_error", lead=ev.get("lead_email"), error=str(e))

    # failure alerts and health (2026-10-09) --------------------------------

    def crash_target(self, event: dict | None) -> tuple[str | None, str | None]:
        """`(lead email, label)` a crash alert names, from the Lambda event:
        the lead of a reply-shaped event, the draft's lead for a Send click,
        else the run ("the followups run"). Never raises."""
        event = event if isinstance(event, dict) else {}
        kind = event.get("kind")
        ev = event.get("event") if isinstance(event.get("event"), dict) else {}
        if ev.get("lead_email"):
            return str(ev["lead_email"]).strip().lower(), ev.get("lead_name")
        if event.get("lead"):
            return str(event["lead"]).strip().lower(), None
        if kind == "slack_action":
            try:
                action, value, _ = parse_action(event.get("payload") or {})
                draft = self.store.get(self.draft_key(value)) if action == "send" and value else None
            except Exception:
                draft = None
            if draft and draft.get("lead_email"):
                return str(draft["lead_email"]).strip().lower(), draft.get("lead_name")
            return None, "a Slack button click"
        return None, f"the {kind or 'unknown'} run"

    def crash_reason(self, error: BaseException, event: dict | None) -> str:
        """`events.short_reason` with the lead's words and our draft's text
        kept out (a Send click's draft is read for that)."""
        event = event if isinstance(event, dict) else {}
        ev = event.get("event") if isinstance(event.get("event"), dict) else {}
        avoid = [ev.get("reply_text"), ev.get("text")]
        if event.get("kind") == "slack_action":
            try:
                _, value, _ = parse_action(event.get("payload") or {})
                avoid.append((self.store.get(self.draft_key(value)) or {}).get("reply_text") if value else None)
            except Exception:
                pass
        return events_mod.short_reason(error, avoid=tuple(a for a in avoid if a))

    def crash_alert(self, lead_email: str | None, reason: str, *, lead_name: str | None = None) -> bool:
        """'⚠️ Fast reply crashed for <lead>: <reason>' in #alerts, in the
        lead's thread when its state has one, else top-level (no failure is
        silent, 2026-10-09). True when Slack took it. Never raises; logs
        `kind=crash`. `reason` is already short and carries no reply text."""
        email = str(lead_email or "").strip().lower()
        who = str(lead_name or email or "a lead")
        text = f"⚠️ Fast reply crashed for {events_mod._mrkdwn(who)}: {events_mod._mrkdwn(reason)}"
        thread_ts = None
        channel = self.config.channel
        if email:
            try:
                state = self.store.get(self.thread_key(email)) or {}
            except Exception:
                state = {}
            if state.get("channel") and state.get("thread_ts"):
                channel, thread_ts = state["channel"], state["thread_ts"]
        posted = False
        for where, ts in ((channel, thread_ts), (self.config.channel, None)):
            try:
                self.slack.post(where, text, [_section(text)], thread_ts=ts)
                posted = True
                break
            except Exception as e:
                self.log(kind="slack_error", lead=email or who, error=str(e))
                if ts is None:
                    break
        self.log(kind="crash", lead=email or who, reason=reason, posted=posted,
                 in_thread=bool(posted and thread_ts))
        return posted

    def health(self, read_logs=None, *, hours: int = 24) -> dict:
        """Read-only: when the agent last logged a `fastreply` line, how many
        drafts wait for Send, and its errors in the last `hours`.
        `read_logs(since_ms) -> [(timestamp_ms, message)]` reads this Lambda's
        own log group (`deploy/reply_handler.py`); without it, or when it
        fails, `logs` says why and the draft count still comes back."""
        now = self.now()
        drafts = threads = 0
        oldest = None
        for key in self.store.list(f"{self.config.prefix}reply-threads/"):
            state = self.store.get(key) or {}
            if state.get("open_drafts"):
                drafts += len(state["open_drafts"])
                threads += 1
                at = str(state.get("last_draft_at") or "")
                if at and (oldest is None or at < oldest):
                    oldest = at
        result = {"ok": True, "action": "health", "hours": hours, "open_drafts": drafts,
                  "threads_with_open_drafts": threads, "oldest_open_draft_at": oldest,
                  "last_log_at": None, "last_log_kind": None, "last_reply_at": None,
                  "errors": None, "errors_by_kind": {}, "recent_errors": [], "logs": "ok"}
        lines = None
        if read_logs is None:
            result["logs"] = "no log reader"
        else:
            try:
                lines = read_logs(int((now - timedelta(days=HEALTH_LOOKBACK_DAYS)).timestamp() * 1000))
            except Exception as e:
                code = ((getattr(e, "response", None) or {}).get("Error") or {}).get("Code")
                result["logs"] = f"unreadable ({code or type(e).__name__})"
        if lines is not None:
            cutoff = (now - timedelta(hours=hours)).timestamp() * 1000
            errors = []
            for ts, message in sorted(lines, key=lambda line: line[0]):
                fields = parse_log_line(message)
                if fields is None or fields.get("kind") == "health":
                    continue
                at = _iso(datetime.fromtimestamp(ts / 1000, timezone.utc))
                result.update(last_log_at=at, last_log_kind=fields.get("kind"))
                if fields.get("kind") == "reply":
                    result["last_reply_at"] = at
                if ts >= cutoff and is_error_line(fields):
                    errors.append({"at": at, "kind": error_label(fields), "lead": fields.get("lead"),
                                   "error": str(fields.get("error") or fields.get("reason") or "")[:160]})
            result["errors"] = len(errors)
            for e in errors:
                result["errors_by_kind"][e["kind"]] = result["errors_by_kind"].get(e["kind"], 0) + 1
            result["errors_by_kind"] = dict(sorted(result["errors_by_kind"].items()))
            result["recent_errors"] = errors[-HEALTH_RECENT_ERRORS:][::-1]
        self.log(kind="health", open_drafts=drafts, errors=result["errors"], logs=result["logs"],
                 last_log_at=result["last_log_at"])
        return result

    # concurrency (2026-10-09) -----------------------------------------------

    def _join_thread(self, ev: dict, email: str, ours: dict) -> dict:
        """Another invocation opened this lead's thread while we posted ours
        (two replies at once): delete our parent, then handle the reply
        again against their thread, where a duplicate message id stops."""
        try:
            self.slack.delete(ours["channel"], ours["thread_ts"])
        except ReplyAgentError as e:
            self.log(kind="slack_error", lead=email, error=str(e))
        self.log(kind="thread_race", lead=email, dropped_ts=ours.get("thread_ts"))
        if ev.get("joined_thread"):
            raise StateConflict(self.thread_key(email), ours, "thread opened twice at once")
        self._row = {}
        return self._handle_reply({**ev, "joined_thread": True}, email)

    def _claim(self, key: str, value: dict, field: str, check=None,
               taken: str = "another invocation got there first") -> str | None:
        """Save `value`, whose `field` we just moved (a draft's status, the
        thread's `sending`), unless another invocation moved it since we read
        it (`taken`) or `check(base, theirs)` gives a reason. None = ours;
        else the reason, and `value[field]` is put back."""
        def refuse(base, theirs):
            base = base or {}
            if theirs.get(field) != base.get(field):
                return taken
            return check(base, theirs) if check else None
        try:
            put_state(self.store, key, value, check=refuse)
            return None
        except ClaimTaken as e:
            base = (getattr(self.store, "_seen", {}).get(key) or (None, None))[0] or {}
            if field in base:
                value[field] = base[field]
            else:
                value.pop(field, None)
            self.log(kind="claim_taken", key=key.rsplit("/", 1)[-1], field=field, reason=e.reason)
            return e.reason or taken

    def _claim_send(self, state: dict, ev: dict) -> list[str]:
        """Before an auto-send, mark the thread `sending` (conditional
        write). Another turn sending now, a send of ours since we read the
        thread, or a newer reply from them turns this into a draft: two
        replies a minute apart never get two answers. [] = send."""
        me = message_key(ev)
        other = state.get("sending") or {}
        at = _parse_time(other.get("at"))
        if other.get("by") not in (None, me) and at and \
                (self.now() - at).total_seconds() < SEND_CLAIM_TTL_S:
            return ["another answer is going out in this thread right now: needs your call"]

        def raced(base: dict, theirs: dict) -> str | None:
            if any(int(theirs.get(f) or 0) > int(base.get(f) or 0) for f in ("auto_sends", "manual_sends")) \
                    or theirs.get("last_sent_at") != base.get("last_sent_at"):
                return "an answer of ours just went out in this thread"
            if set(theirs.get("processed_message_ids") or []) - set(base.get("processed_message_ids") or []):
                return "they replied again while this was drafted"
            return None

        state["sending"] = {"by": me, "at": _iso(self.now())}
        why = self._claim(self.thread_key(state["lead_email"]), state, "sending", check=raced,
                          taken="another answer is going out in this thread right now")
        return [] if why is None else [f"{why}: needs your call"]

    def _conflict_warning(self, e: StateConflict, ev: dict) -> None:
        """Retries exhausted: a short ⚠️ in the lead's thread (top level when
        there is none). Nothing is retried after it."""
        self.log(kind="state_conflict", key=e.key.rsplit("/", 1)[-1], error=e.reason)
        where = e.value if isinstance(e.value, dict) else {}
        if "/reply-threads/" in e.key:
            try:
                where = self.store.get(e.key) or where
            except Exception:
                pass
        text = ("⚠️ Two updates hit this thread at the same moment and one couldn't be saved. "
                "Check the thread before sending anything.")
        if where.get("channel") and where.get("thread_ts"):
            self._post_in_thread(where, text, [_section(text)])
        else:
            self._orphan_failure(ev, "two updates at the same moment, one couldn't be saved")

    # the Send button -------------------------------------------------------

    def handle_action(self, payload: dict) -> dict:
        started = time.monotonic()
        kind, value, user = parse_action(payload)
        if (payload or {}).get("type") == "view_submission":
            kind, value = "edit_save", str(payload.get("draft_id") or "") or None
            user = str(((payload.get("user") or {}).get("name")) or "someone")
        try:
            if kind == "send":
                result = self._handle_action(value, user)
            elif kind == "edit_open":
                result = self._handle_edit_open(value, str(payload.get("view_id") or ""), user)
            elif kind == "edit_save":
                result = self._handle_edit_save(value, str(payload.get("text") or ""), user)
            elif kind in ("ref_approve", "ref_skip", "ref_level"):
                result = self._handle_referral_action(kind, value, user)
            elif kind in ("unsub", "unsub_no"):
                result = self._handle_unsub_action(kind, value, user)
            else:
                result = {"ok": True, "action": "ignored"}
        except StateConflict as e:
            result = {"ok": False, "action": "state_conflict", "error": e.reason}
            self._conflict_warning(e, {})
        except Exception as e:
            result = {"ok": False, "action": "crashed", "error": type(e).__name__}
            # A Send click that crashed is never silent (failure-alerts, 2026-10-09).
            crash_event = {"kind": "slack_action", "payload": payload}
            lead, label = self.crash_target(crash_event)
            self.crash_alert(lead, self.crash_reason(e, crash_event), lead_name=label)
        if kind in ("send", "ref_approve", "ref_skip", "ref_level", "unsub", "unsub_no"):
            self.refresh_digest()
        self.log(kind="action", action_kind=kind, target=value, user=user,
                 seconds=round(time.monotonic() - started, 2), **result)
        return result

    def _book_from_draft(self, draft: dict, user: str) -> dict | None:
        """Book the draft's time; the booking record, or None (a warning is
        posted in the thread and nothing is sent)."""
        book = draft["book"]
        state = {"channel": draft["channel"], "thread_ts": draft["thread_ts"]}
        # A colleague who named the time is the attendee, the lead a guest
        # (2026-10-09); otherwise the lead.
        attendee = book.get("attendee") or {"name": draft.get("lead_name") or "", "email": draft["lead_email"]}
        # Never double-book (2026-10-09): a booking they already made through
        # the link stops the click. A failed check does not: Luka tapped.
        found, who = [], draft["lead_email"]
        for who in dict.fromkeys([draft["lead_email"], attendee["email"]]):
            found, _ = self._existing_bookings(who)
            if found:
                break
        if found:
            when = _parse_time(found[0].get("start"))
            booker = draft.get("lead_name") or who if who == draft["lead_email"] else who
            note = (f"⚠️ {events_mod._mrkdwn(booker)} "
                    f"already booked {events_mod._mrkdwn(cal_mod.when_label(when) if when else 'a call')} "
                    "through Cal.com. Nothing booked, nothing sent; reply in Smartlead.")
            self._post_in_thread(state, note, [_section(note)])
            return None
        try:
            start = datetime.fromisoformat(str(book["start"]).replace("Z", "+00:00"))
            body = cal_mod.booking_body(book["cal"], start, name=attendee.get("name") or "",
                                        email=attendee["email"], tz=book.get("tz") or cal_mod.TZ,
                                        metadata={"source": "fast-reply", "lead": draft["lead_email"],
                                                  "booked_by": user},
                                        guests=book.get("guests"))
            accepted, data, status = cal_mod.Cal(self.http).book(body)
        except Exception as e:
            accepted, data, status = False, {}, f"error {type(e).__name__}"
        if not accepted:
            note = (f"\u26A0\uFE0F Couldn't book {events_mod._mrkdwn(book.get('label') or '')} "
                    f"(Cal.com: {status}, {(data or {}).get('status') or 'no status'}). Nothing sent; "
                    "reply in Smartlead.")
            self._post_in_thread(state, note, [_section(note)])
            return None
        record = {"uid": data.get("uid"), "meeting_url": data.get("meetingUrl"), "start": book["start"],
                  "label": book.get("label"), "at": _iso(self.now()), "by": user}
        guests = body.get("guests") or []
        line = (f"\U0001F4C5 Booked {events_mod._mrkdwn(book.get('label') or '')} by "
                f"{events_mod._mrkdwn(user)} · Cal.com invite sent"
                + (f" to {events_mod._mrkdwn(attendee['email'])}, {events_mod._mrkdwn(', '.join(guests))} "
                   "as a guest" if guests else "")
                + (f" · {record['meeting_url']}" if record.get("meeting_url") else ""))
        self._post_in_thread(state, line, [_section(line)])
        return record

    def _answered_in_smartlead(self, draft: dict, thread: dict) -> tuple[bool, str]:
        """(a reply of ours is in Smartlead after this draft, why the check
        failed or ""). After an auto-send or a Send that may have landed
        (`send_uncertain_at`): any SENT from that moment on, or one still
        queued; a failed read refuses the click. Any other draft: a SENT
        newer than the draft, or one queued now (Luka answered by hand); a
        failed read is logged and does not block, and a draft written while
        one of ours was already queued is not checked (that queued one would
        read as an answer)."""
        uncertain = draft.get("send_uncertain_at")
        if draft.get("queued_when_drafted") and not uncertain:
            return False, ""
        since = _parse_time(uncertain or draft.get("created_at"))
        if since is None or not draft.get("campaign_id"):
            return False, ""
        try:
            lead_id = thread.get("lead_id") or self.smartlead.lead_id(draft["lead_email"])
            if not lead_id:
                raise ReplyAgentError("Smartlead has no lead for this address")
            history = self.smartlead.history(str(draft["campaign_id"]), str(lead_id))
        except Exception as e:
            error = str(e)[:120] if isinstance(e, ReplyAgentError) else type(e).__name__
            self.log(kind="send_check_failed", lead=draft.get("lead_email"), error=error,
                     uncertain=bool(uncertain))
            return False, error if uncertain else ""
        for item in history:
            if str(item.get("type") or "").upper() != "SENT":
                continue
            moment = _parse_time(item.get("time"))
            if moment is None or (moment >= since if uncertain else moment > since):
                return True, ""
        return False, ""

    def _touch_send_target(self, draft: dict, thread: dict) -> dict | None:
        """Where a chase touch / follow-up goes, read fresh from Smartlead
        at send time (a draft can be sent hours later): OUR latest SENT
        (`touch_target`). A queued SENT with no message id, or an unreadable
        history, falls back to the draft's own target (their REPLY, the
        behaviour before 2026-10-09) and logs `kind=touch_target_fallback`.
        Never raises."""
        reason = ""
        try:
            lead_id = thread.get("lead_id") or self.smartlead.lead_id(draft["lead_email"])
            if not lead_id:
                raise ReplyAgentError("Smartlead has no lead for this address")
            history = self.smartlead.history(str(draft["campaign_id"]), str(lead_id))
        except Exception as e:
            reason = "history unreadable: " + (str(e)[:120] if isinstance(e, ReplyAgentError)
                                               else type(e).__name__)
        else:
            found, reason = touch_target(history)
            if found:
                return found
        self.log(kind="touch_target_fallback", lead=draft.get("lead_email"), draft=draft.get("id"),
                 touch=draft.get("chase_touch"), reason=reason)
        return draft.get("target")

    def _fresh_times(self, draft: dict) -> tuple[dict, str]:
        """(changes for the draft, why it can't go). Fresh times: ({}, "").
        Stale (`stale_times`) in the code-built availability block: the block
        alone re-rendered from a new /v2/slots read, the model's lines never
        touched. A Book it time, times written into a sentence, a failed or
        empty read: ({}, why), and Send refuses (`TIMES_STALE`)."""
        now = self.now()
        why = stale_times(draft, now)
        if not why or draft.get("book"):
            return {}, why
        offered = draft.get("offered") or {}
        link = str(offered.get("link") or "")
        old = offered_block(offered)
        text = str(draft.get("reply_text") or "")
        if text.count(old) != 1:
            return {}, f"{why}; they are not in the availability block"
        cal, lead_tz = offered.get("calendar"), offered.get("lead_tz") or cal_mod.TZ
        # A magnet thread's times never start before its times_from (2026-10-26).
        floor = date.fromisoformat(offered["times_from"]) if _iso_day(offered.get("times_from")) else None
        try:
            days = (self._floored_days(cal, now, lead_tz, floor) if floor else
                    cal_mod.Cal(self.http).days(cal, now, lead_tz=lead_tz)) if cal else []
        except Exception as e:
            return {}, f"{why}; Cal.com: {str(e)[:80] if isinstance(e, cal_mod.CalError) else type(e).__name__}"
        if not days:
            return {}, f"{why}; Cal.com has no open times to offer"
        self.log(kind="times_refreshed", lead=draft.get("lead_email"), draft=draft.get("id"), stale=why)
        fresh = cal_mod.offered_record(days, cal, link, lane=offered.get("lane"), at=now, lead_tz=lead_tz)
        if floor:
            fresh["times_from"] = floor.isoformat()
        return {"reply_text": text.replace(old, magnet_block(days, link) if floor else cal_mod.block(days, link)),
                "offered": fresh,
                "times_refreshed_at": _iso(now)}, ""

    def edits_key(self, draft_id: str, at: str, n: int) -> str:
        return f"{self.config.prefix}reply-edits/{at[:10]}/{draft_id}-{n}.json"

    def _handle_edit_open(self, draft_id: str | None, view_id: str, user: str) -> dict:
        """Fill the Edit modal Vercel just opened (view `view_id`) with the
        draft's text, or say why it can't be edited."""
        if not draft_id or not view_id:
            return {"ok": False, "action": "edit_open_bad_payload"}
        try:
            draft = self.store.get(self.draft_key(draft_id))
        except Exception as e:
            return {"ok": False, "action": "state_unreadable", "error": type(e).__name__}
        if not draft:
            view = edit_closed_view("This draft is gone (an old or a dev draft). Nothing to edit.")
        elif draft.get("status") != "pending":
            view = edit_closed_view(f"This draft is {draft.get('status')}: it can't be edited any more. "
                                    "Use the newest draft in the thread.")
        else:
            view = edit_view(draft_id, edit_body(draft.get("reply_text") or ""),
                             first=str(draft.get("first") or _first_name(draft.get("lead_name") or "")
                                       or draft.get("lead_email") or ""),
                             intent=str(draft.get("intent") or "reply"))
        try:
            self.slack.views_update(view_id, view)
        except ReplyAgentError as e:
            self.log(kind="slack_error", lead=(draft or {}).get("lead_email"), error=str(e))
            return {"ok": False, "action": "edit_open_failed", "error": str(e)[:120]}
        return {"ok": True, "action": "edit_opened" if draft and draft.get("status") == "pending"
                else "edit_closed", "draft_id": draft_id}

    def _handle_edit_save(self, draft_id: str | None, body: str, user: str) -> dict:
        """Save the modal's text onto the pending draft (what Send sends),
        re-render the draft message with an "Edited by" line, and keep the
        edit (before, after, the changed lines) under `reply-edits/`. A
        draft being sent, sent or replaced is never changed."""
        if not draft_id:
            return {"ok": False, "action": "edit_save_bad_payload"}
        try:
            draft = self.store.get(self.draft_key(draft_id))
        except Exception as e:
            return {"ok": False, "action": "state_unreadable", "error": type(e).__name__}
        if not draft:
            return {"ok": True, "action": "noop", "status": "unknown_draft"}
        where = {"channel": draft.get("channel"), "thread_ts": draft.get("thread_ts")}
        if draft.get("status") != "pending":
            note = (f"\u270F\uFE0F Edit not saved: this draft is {draft.get('status')}. "
                    "Use the newest draft in the thread.")
            self._post_in_thread(where, note, [_context(note)])
            return {"ok": True, "action": "noop", "status": draft.get("status")}
        before, after = str(draft.get("reply_text") or ""), edited_text(body)
        if not after:
            return {"ok": True, "action": "noop", "status": "empty"}
        if after == before:
            return {"ok": True, "action": "noop", "status": "unchanged"}
        at = _iso(self.now())
        try:
            thread = self.store.get(self.thread_key(draft["lead_email"])) or {}
        except Exception:
            thread = {}
        lane = lane_of(thread.get("campaign_name"))
        problems = text_guards(after, intent="edited", asset_value="",
                               allowed_links=lane_allowed_links(lane, self.config.assets) | {
                                   str((draft.get("offered") or {}).get("link") or "")},
                               company_names=turn_companies(state=thread))
        removed, added = edit_diff(before, after)
        record = {"draft_id": draft_id, "at": at, "by": user, "lead_email": draft.get("lead_email"),
                  "lead_name": draft.get("lead_name"), "campaign_name": thread.get("campaign_name"),
                  "lane": lane, "intent": draft.get("intent"), "chase_touch": draft.get("chase_touch"),
                  "before": before, "after": after, "removed": removed, "added": added,
                  "problems": problems}
        draft["reply_text"] = after
        draft.setdefault("edits", []).append({"at": at, "by": user, "removed": removed, "added": added})
        offered = draft.get("offered") or {}
        if offered and offered_block(offered) not in after:
            # The edit took the availability block out or rewrote it (Martin
            # Ensbury, 2026-10-14: no call ask): Send no longer tracks those
            # times, so it never refuses the draft over a block that is gone.
            draft["offered"] = None
            record["times_removed"] = True

        def not_pending(base: dict, theirs: dict) -> str | None:
            return None if theirs.get("status") == "pending" else f"the draft is {theirs.get('status')}"
        why = self._claim(self.draft_key(draft_id), draft, "reply_text", check=not_pending,
                          taken="another edit landed first")
        if why is not None:
            note = f"\u270F\uFE0F Edit not saved: {why}. Open Edit again on the newest text."
            self._post_in_thread(where, note, [_context(events_mod._mrkdwn(note))])
            return {"ok": True, "action": "noop", "status": why}
        try:
            self.store.put(self.edits_key(draft_id, at, len(draft["edits"])), record)
        except Exception as e:
            self.log(kind="edit_record_failed", draft=draft_id, error=type(e).__name__)
        first = str(draft.get("first") or _first_name(draft.get("lead_name") or "") or "them")
        fallback, blocks = draft_blocks(str(draft.get("intent") or "reply"), str(draft.get("reason") or ""),
                                        after, draft_id, draft.get("app_url"), first,
                                        book_label=draft.get("book_label") or (draft.get("book") or {}).get("label"))
        for block in reversed(draft.get("context_blocks") or []):
            blocks.insert(2, block)
        line = f"\u270F\uFE0F Edited by {user} · {_display_time(self.now())}" + (
            f" · check: {'; '.join(problems)}" if problems else "")
        blocks.insert(2, _context(events_mod._mrkdwn(line)))
        if draft.get("message_ts"):
            try:
                self.slack.update(draft["channel"], draft["message_ts"], fallback, blocks)
            except ReplyAgentError as e:
                self.log(kind="slack_error", lead=draft.get("lead_email"), error=str(e))
        self.log(kind="draft_edited", lead=draft.get("lead_email"), draft=draft_id, by=user,
                 removed=len(removed), added=len(added), problems=problems)
        return {"ok": True, "action": "edited", "draft_id": draft_id, "problems": problems}

    def list_edits(self, days: int = 30) -> list[dict]:
        """Every saved edit of the last `days` days, oldest first (the
        `edits` command: Luka's changes, read in bulk)."""
        since = (self.now() - timedelta(days=days)).date().isoformat()
        out = []
        for key in self.store.list(f"{self.config.prefix}reply-edits/"):
            day = key.rsplit("/", 2)[-2] if key.count("/") >= 2 else ""
            if day >= since:
                rec = self.store.get(key)
                if rec:
                    out.append(rec)
        return sorted(out, key=lambda r: str(r.get("at") or ""))

    def _handle_action(self, draft_id: str, user: str) -> dict:
        try:
            draft = self.store.get(self.draft_key(draft_id))
        except Exception as e:
            return {"ok": False, "action": "state_unreadable", "error": type(e).__name__}
        if not draft:
            return {"ok": False, "action": "unknown_draft"}
        if draft.get("status") in ("sent", "sending"):
            return {"ok": True, "action": "noop", "status": draft.get("status")}
        where = {"channel": draft.get("channel"), "thread_ts": draft.get("thread_ts"),
                 "lead_email": draft.get("lead_email")}
        try:
            thread = self.store.get(self.thread_key(draft["lead_email"])) or {}
        except Exception as e:
            # Fail closed (review 2026-10-09): every guard below reads the
            # thread. The draft stays pending for the next click.
            note = (f"⚠️ Couldn't check the thread before sending ({type(e).__name__}): nothing sent. "
                    "Try again in a minute or reply in Smartlead.")
            self._post_in_thread(where, note, [_section(note)])
            return {"ok": False, "action": "state_unreadable", "error": type(e).__name__}
        # `send_refusal`, the rule the digest shares: unsubscribed, stale
        # (superseded, not the open draft, older than a send or a newer
        # draft), or they wrote again after it (an Unsubscribe? card, a
        # second no, any newer reply). Nothing is sent.
        refusal = send_refusal(draft, draft_id, thread)
        if refusal == "unsubscribed":
            # They unsubscribed (2026-10-09): nothing is ever sent to them.
            self._mark_superseded(draft_id, UNSUBSCRIBED_HEADER, draft=draft)
            return {"ok": True, "action": "noop", "status": "unsubscribed"}
        if refusal == "superseded":
            self._mark_superseded(draft_id, ALREADY_REPLACED, draft=draft)
            return {"ok": True, "action": "noop", "status": "superseded"}
        if refusal:
            self._mark_superseded(draft_id, REPLACED_BY_REPLY, draft=draft, delete=False)
            return {"ok": True, "action": "noop", "status": refusal}
        # Smartlead's own thread (review 2026-10-09): a reply of ours sent or
        # queued after this draft (Luka answered by hand, or an auto-send
        # that "failed" but landed) means this one is never sent twice.
        answered, check_error = self._answered_in_smartlead(draft, thread)
        if answered:
            self._mark_superseded(draft_id, ANSWERED_IN_SMARTLEAD, draft=draft, delete=False)
            return {"ok": True, "action": "noop", "status": "answered_in_smartlead"}
        if check_error:
            note = (f"⚠️ Couldn't check Smartlead for the earlier attempt ({events_mod._mrkdwn(check_error)}): "
                    "nothing sent. Try again in a minute or reply in Smartlead.")
            self._post_in_thread(where, note, [_section(note)])
            return {"ok": False, "action": "check_failed", "error": check_error}
        # A follow-up on a promised date answers no reply: no speed line.
        followup = bool(draft.get("followup")
                        or (thread.get("follow_up") or {}).get("draft_id") == draft_id)
        draft["status"] = "sending"
        if self._claim(self.draft_key(draft_id), draft, "status") is not None:
            # Two clicks at once (2026-10-09): the other one is sending it.
            return {"ok": True, "action": "noop", "status": "claimed"}
        state = {"channel": draft["channel"], "thread_ts": draft["thread_ts"],
                 "lead_email": draft["lead_email"]}
        # Send stays instant (Luka, 2026-10-09), so the times the draft froze
        # are checked now: re-rendered when they went stale, else refused.
        fresh, stale = self._fresh_times(draft)
        if stale:
            draft["status"] = "pending"
            self.store.put(self.draft_key(draft_id), draft)
            note = f"⚠️ {TIMES_STALE}: {events_mod._mrkdwn(stale)}. Nothing booked or sent."
            self._post_in_thread(state, note, [_section(note)])
            return {"ok": False, "action": "stale_times", "error": stale}
        draft.update(fresh)
        booked = None
        if draft.get("book"):
            # The Book it button: book first; no confirmation without "accepted".
            booked = self._book_from_draft(draft, user)
            if booked is None:
                draft["status"] = "pending"
                self.store.put(self.draft_key(draft_id), draft)
                return {"ok": False, "action": "book_failed"}
        # A chase touch or a date-based follow-up is a bump on OUR last email,
        # never an answer to their reply (Greg Paielli, 2026-10-09): its target
        # is read fresh now. Every other draft answers their message.
        target = self._touch_send_target(draft, thread) if (followup or draft.get("chase_touch")) \
            else draft.get("target")
        attempt_at = _iso(self.now())
        try:
            when, _ = self._send({"target": target,
                                  "campaign_id": draft["campaign_id"],
                                  "cc_extra": draft.get("cc_extra")},
                                 draft["reply_text"], schedule=False)
        except ReplyAgentError as e:
            draft["status"] = "pending"
            if send_uncertain(e):
                # It may have landed: the next click checks Smartlead first.
                draft["send_uncertain_at"] = draft.get("send_uncertain_at") or attempt_at
            self.store.put(self.draft_key(draft_id), draft)
            text = f"⚠️ Send failed: {events_mod._mrkdwn(str(e))}. Try again or reply in Smartlead."
            self._post_in_thread(state, text, [_section(text)])
            return {"ok": False, "action": "send_failed", "error": str(e)}

        shown = _display_time(when)
        draft.update(status="sent", sent_by=user, sent_at=_iso(when))
        self.store.put(self.draft_key(draft_id), draft)
        if draft.get("message_ts"):
            line = (f"\U0001F4C5 Booked and sent by {events_mod._mrkdwn(user)} at {shown}" if booked else
                    f"✅ Sent by {events_mod._mrkdwn(user)} at {shown} · intent {draft.get('intent')}")
            try:
                self.slack.update(draft["channel"], draft["message_ts"], line, [_section(line)])
            except ReplyAgentError as e:
                self.log(kind="slack_error", lead=draft.get("lead_email"), error=str(e))
        # Speed to lead (2026-10-09): their reply -> the moment Send succeeded.
        speed = None if followup else speed_seconds(_parse_time(draft.get("reply_time")), when)
        fallback, blocks = sent_blocks(_first_name(draft.get("lead_name")), shown,
                                       f"by {events_mod._mrkdwn(user)}",
                                       str(draft.get("intent")), draft["reply_text"],
                                       "🔄 The drafted times had gone stale: fresh times at Send, shown above"
                                       if fresh else "")
        sent_ts = self._post_in_thread(state, fallback, with_speed(blocks, speed, user))
        if sent_ts:
            draft["sent_message_ts"] = sent_ts
            self.store.put(self.draft_key(draft_id), draft)
        try:
            thread = self.store.get(self.thread_key(draft["lead_email"])) or {}
        except Exception:
            thread = {}
        if thread:
            self._record_speed(thread, when, speed, user)
            thread["manual_sends"] = int(thread.get("manual_sends") or 0) + 1
            thread["last_sent_at"] = _iso(self.now())
            if (draft.get("offered") or {}).get("days"):
                thread["offered"] = draft["offered"]
            if booked:
                thread.setdefault("bookings", []).append(booked)
            if draft.get("follow_up_date"):
                thread["follow_up"] = {"date": draft["follow_up_date"], "promised_at": _iso(self.now()),
                                       "sheet_row": draft.get("sheet_row")}
            objection = thread.get("objection") if thread.get("kind") == "objection" else None
            if objection and objection.get("draft_id") == draft_id and not objection.get("sent_at"):
                objection.update(sent_at=_iso(self.now()), sent_by=user)
            follow = thread.get("follow_up") or {}
            if follow.get("draft_id") == draft_id and not follow.get("sent_at"):
                follow["sent_at"] = _iso(self.now())
            self._supersede_open(thread, keep=None, header=REPLACED_BY_SEND)
            self.store.put(self.thread_key(draft["lead_email"]), thread)
            self._set_status(thread, f"sent by {user} {shown}")
            # The chase (2026-10-09): a touch went out, or our answer did (the
            # offsets count from it). Attio is written once, just below.
            self._chase_refresh(thread, sent_draft=draft_id, sent_at=_iso(when), force=True, sync=False)
        category = None
        if booked and self.config.category_writes:
            # Book it booked it: the lead is now a Meeting Request.
            category = self.apply_category(draft["lead_email"], str(draft["campaign_id"]), 2)
        sheet_updated = None
        if self.sheet.enabled and draft.get("sheet_row"):
            minutes = minutes_to_reply(_parse_time(draft.get("reply_time")), when)
            try:
                self.sheet.update_sent(draft["sheet_row"], [
                    draft["reply_text"], f"sent by {user} via Slack", _sheet_time(when), minutes])
                sheet_updated = True
            except Exception as e:
                sheet_updated = False
                self.log(kind="sheet_failed", lead=draft.get("lead_email"),
                         error=str(e) if isinstance(e, SheetError) else type(e).__name__)
        # Send / Book it: last email, chase, Booked (the touch count from the
        # chase's plan: a promised-date follow-up is touch 1).
        self._lead_lists(thread, draft["lead_email"])
        result = {"ok": True, "action": "sent", "sheet_updated": sheet_updated, "speed_to_lead_s": speed}
        if category:
            result["category"] = category
        return result


ACTION_KINDS = {SEND_ACTION_ID: "send", BOOK_ACTION_ID: "send", EDIT_ACTION_ID: "edit_open",
                REF_APPROVE_ACTION_ID: "ref_approve",
                REF_SKIP_ACTION_ID: "ref_skip", REF_LEVEL_ACTION_ID: "ref_level"}
# The "Unsubscribe?" card (2026-10-09): Unsubscribe / Not an opt-out. No new
# card is posted (Luka, 2026-10-09); an old one's buttons still work.
ACTION_KINDS.update({UNSUB_ACTION_ID: "unsub", UNSUB_NO_ACTION_ID: "unsub_no"})


def action_kind(action_id) -> str | None:
    """Our kind for a button's action_id: exact, or with validate_blocks'
    `__n` dedupe suffix, or a per-level `fastreply_ref_level_L3`."""
    aid = re.sub(r"__\d+$", "", str(action_id or ""))
    if aid in ACTION_KINDS:
        return ACTION_KINDS[aid]
    if re.fullmatch(re.escape(REF_LEVEL_ACTION_ID) + r"_L[1-4]", aid):
        return "ref_level"
    return None


def parse_action(payload: dict) -> tuple[str | None, str | None, str]:
    """`(kind, value, user)` from a Slack `block_actions` payload (signature
    already checked by Vercel) or a minimal `{action: "send", draft_id}` /
    `{action: "ref_approve"|"ref_skip"|"ref_level", referral, level?}` with
    `user_name`. kind None for anything else, e.g. the Open link."""
    payload = payload or {}
    user_name = str(payload.get("user_name") or "someone")
    if payload.get("action") == "send":
        return "send", str(payload.get("draft_id") or "") or None, user_name
    if payload.get("action") in ("ref_approve", "ref_skip", "ref_level"):
        value = str(payload.get("referral") or "")
        if payload.get("level"):
            value = f"{value}|{payload['level']}"
        return payload["action"], value or None, user_name
    if payload.get("type") != "block_actions":
        return None, None, ""
    user = payload.get("user") or {}
    name = str(user.get("name") or user.get("username") or user.get("id") or "someone")
    for action in payload.get("actions") or []:
        kind = action_kind(action.get("action_id"))
        if kind and action.get("value"):
            return kind, str(action["value"]), name
    return None, None, name


def handle_reply(ev: dict, agent: Agent) -> dict:
    return agent.handle_reply(ev)


def handle_action(payload: dict, agent: Agent) -> dict:
    return agent.handle_action(payload)


# ──────────────────────────────────────── failure alerts and health (2026-10-09)

CRASH_MARGIN_S = 20          # the near-timeout alert goes out this long before the limit
HEALTH_LOOKBACK_DAYS = 7     # how far back `health` looks for the last fastreply line
HEALTH_RECENT_ERRORS = 5


class CrashGuard:
    """No crash of the reply-agent Lambda is silent. `deploy/reply_handler.py`
    wraps every invocation in one: an exception that escapes the handler
    (`crashed`), or the invocation still running `margin_s` before the
    Lambda's limit (a timer from the context's remaining time: a timeout
    kills the process with nothing left to catch), posts ONE "⚠️ Fast reply
    crashed for <lead>: <reason>" through `Agent.crash_alert`. The handler
    calls `cancel()` when it returns."""

    def __init__(self, agent: Agent, event: dict | None, *, remaining_ms: int | None = None,
                 margin_s: float = CRASH_MARGIN_S, timer=threading.Timer) -> None:
        self.agent, self.event, self.margin_s = agent, event if isinstance(event, dict) else {}, margin_s
        self.posted = False
        self._lock = threading.Lock()
        self._timer = None
        if remaining_ms is not None:
            self._timer = timer(max(0.0, remaining_ms / 1000 - margin_s), self.near_timeout)
            self._timer.daemon = True
            self._timer.start()

    def near_timeout(self) -> bool:
        return self.alert(f"still running {int(self.margin_s)} s before the Lambda's time limit, "
                          "about to be cut off. Check the thread; reply in Smartlead if nothing follows")

    def crashed(self, error: BaseException) -> bool:
        try:
            reason = self.agent.crash_reason(error, self.event)
        except Exception:
            reason = type(error).__name__
        return self.alert(reason)

    def alert(self, reason: str) -> bool:
        with self._lock:
            if self.posted:
                return False
            self.posted = True
        try:
            lead, label = self.agent.crash_target(self.event)
            return self.agent.crash_alert(lead, reason, lead_name=label)
        except Exception:
            return False

    def cancel(self) -> None:
        if self._timer is not None:
            self._timer.cancel()


def parse_log_line(message: str) -> dict | None:
    """The fields of one `fastreply {...}` log line (`Agent.log`), else None."""
    text = str(message or "")
    start = text.find("fastreply {")
    if start < 0:
        return None
    try:
        fields = json.loads(text[start + len("fastreply "):].strip())
    except ValueError:
        return None
    return fields if isinstance(fields, dict) else None


def is_error_line(fields: dict) -> bool:
    """A failure the agent logged: `ok: false`, a failed draft, a crash, a
    Slack error, or any `*_failed` kind (sheet, category, referral, ...)."""
    kind = str(fields.get("kind") or "")
    return (fields.get("ok") is False or fields.get("decision") == "failed"
            or kind in ("crash", "slack_error") or kind.endswith("_failed"))


def error_label(fields: dict) -> str:
    kind = str(fields.get("kind") or "unknown")
    if fields.get("ok") is False and fields.get("action"):
        return f"{kind}:{fields['action']}"
    if fields.get("decision") == "failed":
        return f"{kind}:draft_failed"
    return kind


def format_health(r: dict, now: datetime | None = None) -> str:
    """The `health` CLI's lines, from the Lambda's `health` result."""
    now = now or _now()

    def when(value) -> str:
        moment = _parse_time(value)
        if moment is None:
            return "none"
        minutes = max(0, int((now - moment).total_seconds() // 60))
        ago = (f"{minutes} min ago" if minutes < 120 else f"{minutes // 60} h ago" if minutes < 2880
               else f"{minutes // 1440} d ago")
        return f"{_et(moment).strftime('%a %b %-d, %-I:%M %p %Z')} ({ago})"

    lines = []
    if r.get("logs") == "ok":
        last = when(r.get("last_log_at"))
        lines.append(f"- last fastreply log: {last if r.get('last_log_at') else f'none in {HEALTH_LOOKBACK_DAYS} days'}"
                     + (f" · {r['last_log_kind']}" if r.get("last_log_kind") else ""))
        lines.append(f"- last reply handled: {when(r.get('last_reply_at'))}")
    else:
        lines.append(f"- logs: {r.get('logs') or r.get('error') or 'no answer'}")
    lines.append(f"- open drafts waiting for Send: {r.get('open_drafts')} in "
                 f"{r.get('threads_with_open_drafts')} thread(s)"
                 + (f", oldest {when(r['oldest_open_draft_at'])}" if r.get("oldest_open_draft_at") else ""))
    if r.get("errors") is not None:
        kinds = ", ".join(f"{k} {v}" for k, v in (r.get("errors_by_kind") or {}).items())
        lines.append(f"- errors, last {r.get('hours', 24)} h: {r['errors']}" + (f" ({kinds})" if kinds else ""))
        for e in r.get("recent_errors") or []:
            lines.append(f"  - {when(e.get('at'))} · {e.get('kind')} · {e.get('lead') or '-'}"
                         + (f" · {e['error']}" if e.get("error") else ""))
    return "\n".join(lines)


# ──────────────────────────────────────────────────────────────── selftest

def _check(label: str, condition: bool, failures: list[str]) -> None:
    print(f"  {'PASS' if condition else 'FAIL'}  {label}")
    if not condition:
        failures.append(label)


class _Fakes:
    """One opener that answers Slack, Smartlead and OpenRouter from canned
    state, and records every call."""

    all_reply_sends: list = []   # every reply-email-thread body, every fake

    def __init__(self) -> None:
        self.calls: list[dict] = []
        self.ts = 0
        self.model_outputs: list[object] = []
        self.history: list[dict] = []
        self.history_status = 200
        self.reply_status = 200
        self.campaigns = {"4102456": "dev-fastreply/podcast/guest-invite",
                          "4102459": "dev-fastreply/sales/slow-listing",
                          "4102460": "dev-fastreply/mentorship/advice",
                          "4102461": "dev-fastreply/content/advice"}
        self.cal_status = 200
        # now = 2026-10-08 07:40Z, so the 20 h cutoff is Oct 8 23:40 ET.
        def rng(day, pairs):
            return [{"start": f"{day}T{a}:00.000-04:00", "end": f"{day}T{b}:00.000-04:00"}
                    for a, b in pairs]
        self.cal_ranges = {
            "2026-10-08": rng("2026-10-08", [("11:30", "12:00")]),                     # inside 20 h
            "2026-10-09": rng("2026-10-09", [("08:30", "09:00"), ("09:00", "09:30"), ("09:30", "10:00")]),
            "2026-10-12": rng("2026-10-12", [("08:30", "09:00"), ("09:00", "09:30"), ("09:30", "10:00"),
                                             ("11:30", "12:00"), ("12:00", "12:30"), ("12:30", "13:00"),
                                             ("13:00", "13:30"), ("13:30", "14:00"), ("14:00", "14:30"),
                                             ("14:30", "15:00")]),
            "2026-10-13": rng("2026-10-13", [("10:00", "10:30")]),
        }
        self.cal_queries: list[dict] = []
        self.bookings: list[dict] = []
        self.cancels: list[str] = []
        # GET /v2/bookings?attendeeEmail= (2026-10-09): bookings they made
        # themselves, matched case-sensitively like Cal.com; every lookup.
        self.cal_existing: list[dict] = []
        self.booking_lookups: list[dict] = []
        self.book_response: object = (201, {"status": "success", "data": {
            "id": 26590713, "uid": "uid-1", "status": "accepted",
            "meetingUrl": "https://app.cal.com/video/uid-1"}})
        self.token_error: str | None = None
        self.slack_invalid = 0          # next N chat.postMessage with blocks -> invalid_blocks
        self.slack_fail_hard = False    # ...text-only posts too
        self.slack_invalid_thread = False  # ...thread replies only
        self.delete_fails = False
        self.reaction_error: str | None = None   # every reactions.* call -> this error
        self.reactions: dict[str, list] = {}     # message ts -> the bot's reactions on it
        self.not_leads: set[str] = set()      # addresses Smartlead has no lead for
        self.exa_results: dict[str, list] = {}
        self.exa_queries: list[str] = []
        self.lead_pushes: list[dict] = []
        self.status_posts: list[str] = []
        self.push_ok = True
        # Smartlead lead categories per campaign (GET /leads/?email=) and
        # every category POST.
        self.lead_cats: dict[str, int | None] = {"4102456": None, "4102459": None,
                                                 "4102460": None, "4102461": None}
        self.category_posts: list[dict] = []
        self.category_status = 200
        self.lead_names: dict[str, tuple[str, str]] = {}   # email -> (first, last)
        self.lead_companies: dict[str, str] = {}
        self.sheet_status = 200
        self.sheet_rows = 1  # row 1 is the header
        self.sheet_values: list | None = None   # GET A:O answers these rows (find_row)

    def opener(self, request: urllib.request.Request, timeout: float) -> tuple[int, bytes]:
        url = request.full_url
        try:
            body = json.loads(request.data) if request.data else None
        except ValueError:
            body = {"_form": dict(urllib.parse.parse_qsl(request.data.decode()))}
        parsed = urllib.parse.urlparse(url)
        self.calls.append({"url": url, "path": parsed.path, "body": body,
                           "headers": dict(request.header_items()), "timeout": timeout})
        if url.startswith(SLACK_API):
            if url.endswith("chat.postMessage") and self.slack_invalid and body and (
                    body.get("blocks") is not None or self.slack_fail_hard) and (
                    not self.slack_invalid_thread or body.get("thread_ts")):
                self.slack_invalid -= 1
                return 200, b'{"ok": false, "error": "invalid_blocks"}'
            if url.endswith("chat.postMessage"):
                self.ts += 1
                return 200, json.dumps({"ok": True, "ts": f"1760000000.{self.ts:06d}"}).encode()
            if url.endswith("chat.delete") and self.delete_fails:
                return 200, b'{"ok": false, "error": "cant_delete_message"}'
            if url.endswith(("reactions.add", "reactions.remove")):
                if self.reaction_error:
                    return 200, json.dumps({"ok": False, "error": self.reaction_error}).encode()
                on = self.reactions.setdefault(str((body or {}).get("timestamp")), [])
                name = (body or {}).get("name")
                if url.endswith("reactions.add"):
                    if name in on:
                        return 200, b'{"ok": false, "error": "already_reacted"}'
                    on.append(name)
                elif name not in on:
                    return 200, b'{"ok": false, "error": "no_reaction"}'
                else:
                    on.remove(name)
            return 200, b'{"ok": true}'
        if url.startswith(GOOGLE_TOKEN_URL):
            if self.token_error:
                return 400, json.dumps({"error": self.token_error}).encode()
            return 200, b'{"access_token": "ya29.selftest-ACCESS", "expires_in": 3599}'
        if url.startswith(SHEETS_API):
            if self.sheet_status != 200:
                return self.sheet_status, b'{"error": {"status": "INTERNAL"}}'
            if request.get_method() == "GET" and self.sheet_values is not None:
                return 200, json.dumps({"range": "'Dev tests'!A1:O99", "values": self.sheet_values}).encode()
            if ":append" in url:
                self.sheet_rows += 1
                n = self.sheet_rows
                return 200, json.dumps({"updates": {
                    "updatedRange": f"'Dev tests'!A{n}:O{n}", "updatedRows": 1}}).encode()
            return 200, b'{"updatedRange": "x", "updatedCells": 4}'
        if url.startswith(EXA_URL):
            self.exa_queries.append((body or {}).get("query"))
            return 200, json.dumps({"results": self.exa_results.get((body or {}).get("query"), [])}
                                   ).encode()
        if url.startswith(cal_mod.CAL_API + "/slots"):
            self.cal_queries.append({**dict(urllib.parse.parse_qsl(parsed.query)),
                                     "_version": dict(request.header_items()).get("Cal-api-version")})
            if self.cal_status != 200:
                return self.cal_status, b'{"status": "error"}'
            return 200, json.dumps({"status": "success", "data": self.cal_ranges}).encode()
        if url.startswith(cal_mod.CAL_API + "/bookings?") and request.get_method() == "GET":
            asked = dict(urllib.parse.parse_qsl(parsed.query)).get("attendeeEmail", "")
            headers = dict(request.header_items())
            self.booking_lookups.append({"email": asked, "auth": headers.get("Authorization"),
                                         "_version": headers.get("Cal-api-version")})
            rows = [b for b in self.cal_existing
                    if any(a.get("email") == asked for a in b.get("attendees") or [])]
            return 200, json.dumps({"status": "success", "data": rows}).encode()
        if url.startswith(cal_mod.CAL_API + "/bookings"):
            if url.endswith("/cancel"):
                self.cancels.append(parsed.path.split("/")[-2])
                return 200, b'{"status": "success", "data": {"status": "cancelled"}}'
            self.bookings.append({**(body or {}),
                                  "_version": dict(request.header_items()).get("Cal-api-version")})
            if isinstance(self.book_response, Exception):
                raise self.book_response
            status, payload = self.book_response
            return status, json.dumps(payload).encode()
        if url.startswith(OPENROUTER_URL):
            out = self.model_outputs.pop(0) if self.model_outputs else {"status": 500}
            if isinstance(out, dict) and "status" in out:
                return out["status"], json.dumps({"error": {"message": "upstream"}}).encode()
            content = out if isinstance(out, str) else json.dumps(out)
            return 200, json.dumps({"model": DEFAULT_MODEL, "choices": [
                {"message": {"content": content}, "finish_reason": "stop"}],
                "usage": {"prompt_tokens": 9000, "completion_tokens": 800,
                          "cost": 0.052}}).encode()
        path = parsed.path.replace("/api/v1", "")
        method = request.get_method()
        if path == "/leads/":
            asked = dict(urllib.parse.parse_qsl(parsed.query)).get("email", "").lower()
            if asked in self.not_leads:
                return 200, b"{}"
            first, last = self.lead_names.get(asked, ("", ""))
            return 200, json.dumps({"id": 4713616226, "email": "x", "first_name": first,
                                    "last_name": last,
                                    "company_name": self.lead_companies.get(asked),
                                    "lead_campaign_data": [
                {"campaign_id": int(c), "lead_category_id": v} for c, v in self.lead_cats.items()]}
            ).encode()
        if path.endswith("/leads") and method == "POST":
            self.lead_pushes.append({"campaign": path.split("/")[2], **(body or {})})
            return 200, json.dumps({"upload_count": 1 if self.push_ok else 0,
                                    "already_added_to_campaign": 0 if self.push_ok else 1}).encode()
        if path.endswith("/category") and method == "POST":
            self.category_posts.append({"campaign": path.split("/")[2], "lead": path.split("/")[4],
                                        **(body or {})})
            if self.category_status != 200:
                return self.category_status, b'{"message": "boom"}'
            self.lead_cats[path.split("/")[2]] = (body or {}).get("category_id")
            return 200, b'{"ok": true}'
        if path.endswith("/status") and method == "POST":
            self.status_posts.append(path.split("/")[2])
            return 200, b'{"ok": true}'
        if path.endswith("/message-history"):
            return self.history_status, json.dumps({"history": self.history}).encode()
        if path.endswith("/reply-email-thread"):
            _Fakes.all_reply_sends.append(dict(body or {}))
            # Smartlead's real 200 body is a bare string, not JSON (verified
            # live 2026-10-08): "Email added to the queue, will be sent at ...".
            if self.reply_status != 200:
                return self.reply_status, b'{"message": "bad request"}'
            when = (body or {}).get("scheduled_time") or "now"
            return 200, f"Email added to the queue, will be sent at {when}".encode()
        if path.startswith("/campaigns/"):
            cid = path.split("/")[2]
            return 200, json.dumps({"id": cid, "name": self.campaigns.get(cid),
                                    "status": "DRAFTED"}).encode()
        return 404, b"{}"

    def slack(self, method: str) -> list[dict]:
        return [c for c in self.calls if c["url"] == SLACK_API + method]

    def sends(self) -> list[dict]:
        return [c for c in self.calls if c["path"].endswith("/reply-email-thread")]

    def model_calls(self) -> list[dict]:
        return [c for c in self.calls if c["url"].startswith(OPENROUTER_URL)]

    def sheet_calls(self, kind: str = "") -> list[dict]:
        return [c for c in self.calls if c["url"].startswith(SHEETS_API) and kind in c["url"]]

    def token_calls(self) -> list[dict]:
        return [c for c in self.calls if c["url"].startswith(GOOGLE_TOKEN_URL)]


def _selftest_named_links(pack_dir: str, failures: list[str]) -> None:
    """Named page links (Luka, 2026-10-09): the repo assets.json carries
    them, each lane's prompt names its own, the guards allow every one, and
    a link that is not an asset is still blocked."""
    print("named page links (2026-10-09)")
    want = {"demo_url": "https://naironai.com/demo", "about_url": "https://naironai.com/about",
            "faq_url": "https://naironai.com/voice-agent#faq",
            "security_url": "https://naironai.com/security",
            "trust_center_url": "https://naironai.com/trust-center",
            "academy_url": "https://naironai.com/academy",
            "voice_agent_url": "https://naironai.com/voice-agent"}
    guest = "https://naironai.com/podcast/guest"
    assets = load_assets(pack_dir)
    _check("repo assets.json: every named link, podcast_info_url kept, the tour video set (Luka, 2026-10-09: "
           "naironai.com/voice-agent#video), note dropped",
           all(assets.get(k) == v for k, v in want.items()) and assets.get("podcast_info_url") == guest
           and assets.get("tour_video_url") == "https://naironai.com/voice-agent#video"
           and "_links_doc" not in assets, failures)
    _check("the guards allow the tour video for sales only",
           "https://naironai.com/voice-agent#video" in lane_allowed_links("sales", assets)
           and not any("#video" in link for lane in LANES if lane != "sales"
                       for link in lane_allowed_links(lane, assets))
           and not text_guards("Here it is: https://naironai.com/voice-agent#video.", intent="yes",
                               asset_value="https://naironai.com/voice-agent#video",
                               allowed_links=lane_allowed_links("sales", assets))
           and text_guards("Here it is: https://naironai.com/voice-agent#video", intent="yes",
                           asset_value=lane_info_link("podcast", assets),
                           allowed_links=lane_allowed_links("podcast", assets)), failures)
    when = datetime(2026, 10, 9, 14, 0, tzinfo=timezone.utc)

    def prompt(lane):
        msgs = build_messages(pack=load_pack(pack_dir, lane) if lane else [], assets=assets, lane=lane,
                              asset=lane_asset(lane, assets), campaign_name=f"{lane}/Leasing/L4/x",
                              lead={}, thread=[], reply_text="Who are you?", reply_class=None, now=when)
        return msgs[0]["content"], msgs[1]["content"]

    system_s, user_s = prompt("sales")
    _check("sales prompt names demo, faq, security, trust center, about and voice-agent links; no academy; "
           "the instructions allow named links and never the homepage",
           all(f"- {k}: {want[k]}" in user_s for k in LANE_LINKS["sales"]) and "academy_url" not in user_s
           and "the named links" in system_s and "never the homepage" in system_s
           and "this lane's info page" in system_s, failures)
    others = {lane: prompt(lane)[1] for lane in ("podcast", "mentorship", "content")}
    _check("podcast, mentorship, content prompts name academy_url only (about_url is sales only); "
           "podcast keeps the guest page as its Info page",
           all(f"- academy_url: {want['academy_url']}" in u and "about_url" not in u and "demo_url" not in u
               for u in others.values())
           and f"for more info): {guest}" in others["podcast"], failures)
    _check("no lane: 'Named links' reads (none); a missing or non-link value is left out",
           "copied exactly):\n(none)" in prompt(None)[1]
           and lane_links("sales", {"demo_url": "", "faq_url": "naironai.com/x",
                                    "about_url": want["about_url"]}) == [("about_url", want["about_url"])],
           failures)
    playbooks = {lane: dict(load_pack(pack_dir, lane))[f"playbooks/{lane}.md"] for lane in LANE_LINKS}
    nairon = dict(load_pack(pack_dir, None))["nairon.md"]
    _check("every lane's playbook names each of its links; nairon.md: link, never restate the site's claims",
           all(k in playbooks[lane] for lane, keys in LANE_LINKS.items() for k in keys)
           and "podcast_info_url" in playbooks["podcast"]
           and "12 follow-ups" in nairon and "never the homepage" in nairon and "Hyro" in nairon, failures)
    allowed = cal_mod.asset_links(assets)
    _check("text_guards allow each named link and the guest page (end of sentence or mid-line)",
           all(text_guards(f"Here's the page: {url}. And {url} again", intent="question", asset_value="",
                           allowed_links=allowed) == []
               for url in [*want.values(), guest]), failures)
    blocked = ("https://naironai.com", "https://naironai.com/", "https://naironai.com/demo/x",
               "https://naironai.com/case-studies/carroll", "https://www.hyro.ai/case-studies/carroll")
    _check("an unknown link is still blocked (homepage, a deeper path, the Carroll / Hyro case study)",
           all(text_guards(f"See {url}", intent="question", asset_value="", allowed_links=allowed)
               == ["contains a link that is not a configured asset"] for url in blocked), failures)


def _silent_paths_selftest(h: dict, failures: list[str]) -> None:
    """2026-10-09, no human reply ends silent or misread: a signature
    address, a referral with no card, a model failure (in `selftest`), the
    referral lane, a timing answer in an objection thread, a colleague or a
    CC'd person writing. `h` holds `selftest`'s helpers."""
    make, event, history, obj_event = h["make"], h["event"], h["history"], h["obj_event"]
    ref_cfg, sheet_cfg = h["ref_cfg"], h["sheet_cfg"]

    def names(fakes) -> list:
        return [((c.get("body") or {}).get("response_format") or {}).get("json_schema", {}).get("name")
                for c in fakes.model_calls()]

    def prompt(fakes, i=-1) -> str:
        calls = fakes.model_calls()
        return calls[i]["body"]["messages"][1]["content"] if calls else ""

    def row(fakes) -> list:
        return (fakes.sheet_calls(":append") or [{"body": {"values": [[None] * 15]}}])[-1]["body"]["values"][0]

    other_ask = {"kind": "other", "reason": "", "timing": False, "why": "points to a colleague",
                 "reply_text": "Thanks Pat, appreciate it. Would you mind introducing me to Sarah, "
                               "or sharing her email?"}
    print("silent paths (2026-10-09: no human reply ends silent or misread)")
    # 1a · an address only in their signature is no referral: one objection call
    sig_raw = ("<p>Not for us, thanks.</p><p>John Hifi<br>Regional Manager<br>"
               "Leasing inquiries: leasing@hifipm.com</p>")
    sig_ev = obj_event("Not for us, thanks.", "<sig1@x>", reply_raw=sig_raw)
    a1, f1, _ = make(**ref_cfg)
    f1.history = history(mid="<sig1@x>", text="Not for us, thanks.")
    f1.model_outputs = [dict(h["soft_out"])]
    r1 = a1.handle_reply(sig_ev)
    _check("a role address only in their signature is no referral: no extraction call, the "
           "objection thread + draft as usual",
           not referral_candidate(sig_ev, "john@hifipm.com")
           and referral_candidate(dict(sig_ev, reply_raw="<p>Write to sam.reed@hifipm.com instead.</p>"),
                                  "john@hifipm.com")
           and names(f1) == ["objection"] and r1.get("action") == "objection_opened"
           and r1.get("decision") == "draft", failures)
    # 1b + 2 · a referral with no card falls back to a 🟢 thread + a draft asking for the intro
    # (a shared mailbox only is ignored since 2026-10-09: `_generic_and_wrong_person_selftest`)
    cases = {
        "no address": ("Talk to Sarah, she handles leasing.", "referral", "4102459",
                       {"name": "Sarah", "email": None, "scope": "leasing", "kind": "human_referral"}),
        "other domain": ("Talk to Sarah at sarah@othermgmt.com.", "referral", "4102459",
                         {"name": "Sarah Lee", "email": "sarah@othermgmt.com", "scope": None,
                          "kind": "human_referral"}),
        "personal lane": ("Not me, talk to Jordan Reyes at jordan@devco.com.", "referral", "4102456",
                          {"name": "Jordan Reyes", "email": "jordan@devco.com", "scope": None,
                           "kind": "human_referral"}),
    }
    for label, (text, jev, cid, ref) in cases.items():
        a_, f_, s_ = make(**ref_cfg, **sheet_cfg)
        f_.not_leads = {"jordan@devco.com"}
        f_.history = history(mid=f"<{cid}{jev}@x>", text=text)
        f_.model_outputs = [{"referrals": [ref], "original_left": False, "return_date": None},
                            dict(other_ask)]
        r_ = a_.handle_reply(event(email="pat@devco.com", text=text, mid=f"<{cid}{jev}@x>", cid=cid,
                                   positive=False, needs=False, reply_class={"type": jev, "confidence": 0.9},
                                   lead_name="Pat Devco", company_name="DevCo"))
        posts_ = f_.slack("chat.postMessage")
        parent_ = posts_[0]["body"] if posts_ else {"blocks": [], "text": ""}
        _check(f"referral, {label}: extraction, no card, then the objection call with the fallback "
               f"hint -> a '🟢 Reply' thread, their words, a DRAFT asking for the intro, nothing sent",
               names(f_) == ["referral_extract", "objection"] and "POINTED ELSEWHERE" in prompt(f_)
               and r_.get("action") == "reply_opened" and r_.get("decision") == "draft"
               and len(posts_) == 3 and "thread_ts" not in parent_
               and "\U0001F7E2 *Reply*" in json.dumps(parent_["blocks"], ensure_ascii=False)
               and not any("Referral" in p["body"]["text"] for p in posts_) and f_.sends() == []
               and (s_.data.get(a_.thread_key("pat@devco.com")) or {}).get("kind") == "reply", failures)
        if label == "personal lane":
            _check("...a non-sales lane still notes 'Referral not pursued (personal lane)' on the row",
                   "Referral not pursued (personal lane): Jordan Reyes <jordan@devco.com>" in str(row(f_)[14])
                   and row(f_)[7] == "other", failures)
    a2, f2, _ = make()   # referrals off: no extraction, the thread all the same
    f2.history = history(mid="<off@x>", text="Talk to Sarah, she handles leasing.")
    f2.model_outputs = [dict(other_ask)]
    r2 = a2.handle_reply(obj_event("Talk to Sarah, she handles leasing.", "<off@x>", email="pat@devco.com",
                                   jev="referral"))
    _check("referrals off, 'talk to Sarah': no extraction call, the objection call says 'referrals are "
           "off', a thread + draft",
           names(f2) == ["objection"] and "referrals are off" in prompt(f2)
           and r2.get("action") == "reply_opened" and r2.get("decision") == "draft", failures)
    # 4 · referral campaigns are the sales lane
    _check("lane_of: referral/Leasing/L2 and dev-referral/L3 are sales",
           lane_of("referral/Leasing/L2") == "sales" and lane_of("dev-referral/L3") == "sales"
           and lane_of("podcast/Leasing/L4/x") == "podcast" and lane_of("referrals-old/x") is None, failures)
    # 5 · in an objection thread, "Q1" answers our question: a LATER, never the second-no stop
    today = date(2026, 10, 9)
    answers = {t: timing_answer(t, today) for t in (
        "Q1", "January", "try me in the spring", "next year", "Maybe March?", "January works",
        "Check back in a few months", "Really, not interested.", "No thanks", "Not now",
        "Stop emailing me, maybe next year", "We signed a deal last January", "In 2025 we signed",
        "This may work", "Never.")}
    _check("timing_answer: Q1 / January / spring / next year / 'in a few months' read; a no, a stop, "
           "a past date, 'this may work' do not",
           all(answers[t] for t in ("Q1", "January", "try me in the spring", "next year", "Maybe March?",
                                    "January works", "Check back in a few months"))
           and not any(answers[t] for t in ("Really, not interested.", "No thanks", "Not now",
                                            "Stop emailing me, maybe next year",
                                            "We signed a deal last January", "In 2025 we signed",
                                            "This may work", "Never.")), failures)
    a5, f5, s5 = make(**sheet_cfg)
    john_text = "No thanks, not interested right now."
    f5.history = history(mid="<tq1@x>", text=john_text)
    f5.model_outputs = [dict(h["soft_out"])]
    r5 = a5.handle_reply(obj_event(john_text, "<tq1@x>"))
    a5.handle_action({"action": "send", "draft_id": r5.get("draft_id"), "user_name": "luka"})
    f5.history = history(mid="<tq2@x>", text="Q1")
    f5.model_outputs = [{"intent": "later", "auto_send_ok": False, "reason": "answered our timing question",
                         "reply_text": "Thanks John, I'll reach back out in early January.",
                         "follow_up_date": "2027-01-04", "offer_times": False, "booking": {"kind": "none"}}]
    r5b = a5.handle_reply(obj_event("Q1", "<tq2@x>"))
    st5 = s5.data.get(a5.thread_key("john@hifipm.com")) or {}
    _check("objection thread, they answer 'Q1': the normal reply turn (reply_decision, the timing hint), "
           "intent later, follow-up 2027-01-04, a DRAFT; the thread is not closed, re-engaged",
           r5b.get("action") == "posted_in_thread" and r5b.get("timing_answer") == "Q1"
           and names(f5)[-1] == "reply_decision" and "THEY ARE ANSWERING OUR QUESTION" in prompt(f5)
           and r5b.get("intent") == "later" and r5b.get("follow_up_date") == "2027-01-04"
           and r5b.get("decision") == "draft"
           and not (st5.get("objection") or {}).get("closed_at")
           and (st5.get("objection") or {}).get("timing_answer_at")
           and (st5.get("objection") or {}).get("re_engaged_at") and row(f5)[7] == "later", failures)
    a5.handle_action({"action": "send", "draft_id": r5b.get("draft_id"), "user_name": "luka"})
    st5b = s5.data.get(a5.thread_key("john@hifipm.com")) or {}
    _check("...its Send registers the follow-up date", (st5b.get("follow_up") or {}).get("date") == "2027-01-04",
           failures)
    # 6 · a colleague answers for the lead and cc's someone: greet the writer, keep them all in cc
    col_text = "Dana asked me to answer: yes, she'd love to do it."
    a6, f6, s6 = make()
    rows6 = history(mid="<col1@x>", text=col_text)
    rows6[1].update({"from": "Sam.Reed@devco.com", "to": "luka@naironscale.com",
                     "cc": ["bob@devco.com", "luka@naironscale.com"]})
    f6.history = rows6
    f6.model_outputs = [h["yes_out"]]
    col_ev = event(mid="<col1@x>", text=col_text, reply_from={"email": "sam.reed@devco.com", "name": "Sam Reed"},
                   reply_cc=["bob@devco.com", "luka-cc@naironai.com", "carol@devco.com"])
    r6 = a6.handle_reply(col_ev)
    send6 = ((f6.sends() or [{}])[0].get("body") or {})
    _check("a colleague wrote: the model is told who (Sam Reed <sam.reed@devco.com>) and to greet them, "
           "the auto-send cc is REPLY_CC first, then Sam and whoever they cc'd (never our own mailbox)",
           r6.get("decision") == "auto_sent"
           and "WHO WROTE THIS REPLY: Sam Reed <sam.reed@devco.com>, not Dana" in prompt(f6)
           and "they cc'd bob@devco.com, carol@devco.com" in prompt(f6)
           and send6.get("cc") == "luka-cc@naironai.com,sam.reed@devco.com,bob@devco.com,carol@devco.com",
           failures)
    a7, f7, s7 = make()
    rows7 = history(mid="<col2@x>", text="What does the podcast cover? (answering for Dana)")
    rows7[1].update({"from": "sam.reed@devco.com", "cc": []})
    f7.history = rows7
    f7.model_outputs = [h["question_out"]]
    r7 = a7.handle_reply(event(mid="<col2@x>", text="What does the podcast cover?", positive=False, needs=True,
                               reply_class={"type": "question", "confidence": 0.9}, is_question=True))
    draft7 = s7.data.get(a7.draft_key(r7.get("draft_id") or "x")) or {}
    shown7 = json.dumps([p["body"].get("blocks") for p in f7.slack("chat.postMessage")])
    a7.handle_action({"action": "send", "draft_id": r7.get("draft_id"), "user_name": "luka"})
    send7 = ((f7.sends() or [{}])[-1].get("body") or {})
    _check("...a draft keeps the writer's cc (no hand-off fields: Smartlead's REPLY `from` alone), shows "
           "'Written by sam.reed@devco.com, not the lead' and Send carries the cc",
           r7.get("decision") == "draft" and draft7.get("cc_extra") == ["sam.reed@devco.com"]
           and "Written by sam.reed@devco.com, not the lead" in shown7
           and send7.get("cc") == "luka-cc@naironai.com,sam.reed@devco.com", failures)
    a8, _, _ = make()
    tag = a8._correspondents({"reply_from": {"email": "lukaeric@naironapp.com", "name": "Dana Podcast"}},
                             {"lead_email": "lukaeric+t6@naironapp.com", "lead_name": "Dana Podcast"},
                             {"from": "lukaeric@naironapp.com", "cc": []})
    alias = a8._correspondents({"reply_from": {"email": "ktandy@tamcmail.com", "name": "Kathleen Tandy"}},
                               {"lead_email": "kathleentandy@associated-management.com",
                                "lead_name": "Kathleen Tandy"}, None)
    _check("a +tag lead answering from its base address is the lead (no cc, no note); a different "
           "address is cc'd and the model reads the signature (Smartlead's name = the lead's is not trusted)",
           tag["cc_extra"] == [] and tag["writer_note"] == "" and not tag["writer"]["other"]
           and alias["cc_extra"] == ["ktandy@tamcmail.com"]
           and "WHO WROTE THIS REPLY: <ktandy@tamcmail.com>, not Kathleen" in alias["writer_note"], failures)


def _generic_and_wrong_person_selftest(h: dict, failures: list[str]) -> None:
    """Luka, 2026-10-09. Daisey Alvarez (Mayfair): a referral to a shared
    mailbox or a phone only, naming no person, is ignored (no Slack, no
    draft, no reaction; one sheet row; category 7). Jaazyel Benzant (Dwell):
    a person saying we have the wrong person is no auto-reply: the normal
    thread and a DRAFT asking who handles leasing."""
    make, event, history = h["make"], h["event"], h["history"]
    ref_cfg, sheet_cfg = h["ref_cfg"], h["sheet_cfg"]

    def names(fakes) -> list:
        return [((c.get("body") or {}).get("response_format") or {}).get("json_schema", {}).get("name")
                for c in fakes.model_calls()]

    def prompt(fakes, i=-1) -> str:
        calls = fakes.model_calls()
        return calls[i]["body"]["messages"][1]["content"] if calls else ""

    def row(fakes) -> list:
        return (fakes.sheet_calls(":append") or [{"body": {"values": [[None] * 15]}}])[-1]["body"]["values"][0]

    def slack_calls(fakes) -> list:
        return [c for c in fakes.calls if c["url"].startswith(SLACK_API)]

    def extract(refs, automated=False, wrong=False, **extra) -> dict:
        return {"referrals": refs, "original_left": False, "return_date": None, "left_date": None,
                "automated": automated, "wrong_person_human": wrong, **extra}

    print("generic-inbox referrals are ignored; wrong-person replies get a draft (2026-10-09)")
    _check("looks_automated / looks_human: Daisey's all-caps notice and 'no longer with ... as of' are "
           "machines; Jaazy's 'Good afternoon Luke ... you have me confused' is a person",
           looks_automated("KINDLY CONTACT THE NEW POINT OF CONTACT WITH ANY QUESTIONS OR FEEDBACK, CALL "
                           "214.265.7227.\n\nTHANK YOU. Confidentiality Notice: The information contained")
           and looks_automated("As of September 21, 2020, I am no longer with Mayfair.")
           and looks_automated("Automatic reply: I am out of the office")
           and not looks_automated("Good afternoon Luke I do not work at that property I think you have "
                                   "me confused")
           and looks_human("Good afternoon Luke I do not work at that property I think you have me confused")
           and not looks_human("Please contact leasing@acme.com.")
           and wrong_person_words("I think you have me confused") and wrong_person_words("Wrong person.")
           and wrong_person_words("I'm not the right person for this")
           and not wrong_person_words("Not interested, thanks."), failures)
    _check("status_reaction: an `ignored` thread is ⚪ until they write again or a draft opens",
           status_reaction({"ignored": {"at": "2026-10-09T19:12:29Z"}, "last_reply_at": "2026-10-09T19:12:29Z",
                            "open_drafts": []}) == REACTION_ARCHIVED
           and status_reaction({"ignored": {"at": "2026-10-09T19:12:29Z"},
                                "last_reply_at": "2026-10-10T08:00:00Z"}) == REACTION_PENDING, failures)
    _check("status_reaction: a thread Luka `killed` is ⚪ even with their reply unanswered (Jaazy 2026-10-12)",
           status_reaction({"killed": {"at": "2026-10-12T18:30:00Z"}, "last_reply_at": "2026-10-09T21:57:20Z",
                            "last_sent_at": "2026-10-09T20:20:15Z", "open_drafts": []}) == REACTION_ARCHIVED,
           failures)

    # 1 · Daisey's exact notice (Jev: referral 0.96, a person per ingest): ignored
    daisey = "daisey.alvarez@mayfairmgt.com"
    daisey_raw = ("<html><body>\nKINDLY CONTACT THE NEW POINT OF CONTACT WITH ANY QUESTIONS OR FEEDBACK, CALL "
                  "214.265.7227 OR INFO@MAYFAIRMGT.COM.<br>\n<br>\nTHANK YOU. Confidentiality Notice: The "
                  "information contained in and transmitted with this communication is strictly confidential, "
                  "is intended only for the use of the intended recipient, and is the property of Mayfair "
                  "Management Group.\n</body></html>")
    daisey_text = html_to_text(daisey_raw)
    info = {"name": None, "email": "INFO@MAYFAIRMGT.COM", "scope": "questions or feedback",
            "kind": "generic_inbox"}

    def daisey_ev(mid, **kw):
        base = dict(email=daisey, text=daisey_text, mid=mid, cid="4102459", positive=False, needs=False,
                    reply_class={"type": "referral", "confidence": 0.96}, lead_name="Daisey Alvarez",
                    company_name="Mayfair Management Group", reply_raw=daisey_raw)
        base.update(kw)
        return event(**base)

    runs = {}
    for label, cfg, out in (
            ("referrals on", dict(**ref_cfg), extract([info], automated=True)),
            ("the model calls it a replacement named 'new point of contact'", dict(**ref_cfg),
             extract([dict(info, name="new point of contact", kind="replacement")])),
            ("referrals off", {}, extract([info], automated=True))):
        a_, f_, s_ = make(category_writes=True, **cfg, **sheet_cfg)
        f_.history = history(mid=f"<d-{len(runs)}@x>", text=daisey_text)
        f_.model_outputs = [out]
        r_ = a_.handle_reply(daisey_ev(f"<d-{len(runs)}@x>"))
        runs[label] = r_
        _check(f"Daisey ({label}): one extraction call, then ignored: zero Slack calls, no thread, no "
               "draft, nothing sent; the row says 'referral (generic inbox)' / 'ignored' / the address "
               "and phone; category 7",
               names(f_) == ["referral_extract"] and r_.get("action") == "referral_ignored"
               and r_.get("referral_ignored") == ["info@mayfairmgt.com", "214.265.7227"]
               and slack_calls(f_) == [] and f_.sends() == [] and s_.data.get(a_.thread_key(daisey)) is None
               and not any(k.startswith("dev/reply-drafts/") for k in s_.data)
               and row(f_)[7] == GENERIC_REFERRAL_TYPE and row(f_)[9] == "ignored"
               and row(f_)[14] == "info@mayfairmgt.com, 214.265.7227" and row(f_)[8] == ""
               and row(f_)[12] == "" and row(f_)[13] is None
               and [p["category_id"] for p in f_.category_posts] == [7], failures)
    # ...the same notice read as an AUTO-reply (Jev left_company 0.97), even with a model that
    # wrongly says a person wrote it: the all-caps guard keeps it a machine, quiet, the row ignored
    a2, f2, s2 = make(category_writes=True, **ref_cfg, **sheet_cfg)
    f2.model_outputs = [extract([info], automated=False)]
    r2 = a2.handle_reply(daisey_ev("<d-auto@x>", auto=True, reply_class={"type": "left_company",
                                                                          "confidence": 0.97}))
    _check("Daisey as an auto-reply (and a model that says 'a person'): the guard keeps it a machine; "
           "quiet, zero Slack calls, the row 'referral (generic inbox)' / 'ignored', category 7",
           r2.get("action") == "quiet" and r2.get("referral_ignored") == ["info@mayfairmgt.com", "214.265.7227"]
           and names(f2) == ["referral_extract"] and slack_calls(f2) == [] and f2.sends() == []
           and row(f2)[7] == GENERIC_REFERRAL_TYPE and row(f2)[9] == "ignored"
           and [p["category_id"] for p in f2.category_posts] == [7], failures)
    other_domain = daisey_ev("<d-od@x>", email="daisey@mayfair-holdings.net",
                             reply_class={"type": "other_human", "confidence": 0.8})
    _check("a role mailbox at another domain is worth the referral check whatever Jev read; a personal "
           "address at another domain still is not",
           referral_candidate(other_domain, "daisey@mayfair-holdings.net")
           and not referral_candidate(dict(other_domain, reply_raw="<p>Try sam@othermgmt.com</p>"),
                                      "daisey@mayfair-holdings.net"), failures)
    # 2 · "our leasing team at leasing@acme.com": ignored
    a3, f3, s3 = make(**ref_cfg, **sheet_cfg)
    team = "Please reach out to our leasing team at leasing@acme.com"
    f3.history = history(mid="<team@x>", text=team)
    f3.model_outputs = [extract([{"name": None, "email": "leasing@acme.com", "scope": "leasing",
                                  "kind": "generic_inbox"}])]
    r3 = a3.handle_reply(event(email="pat@acme.com", text=team, mid="<team@x>", cid="4102459", positive=False,
                               needs=False, reply_class={"type": "referral", "confidence": 0.9},
                               lead_name="Pat Acme", company_name="Acme"))
    _check("'Please reach out to our leasing team at leasing@acme.com': ignored, no Slack, Notes the address",
           r3.get("action") == "referral_ignored" and slack_calls(f3) == []
           and row(f3)[9] == "ignored" and row(f3)[14] == "leasing@acme.com", failures)
    # 3 · a NAMED person without an address: the 🟢 thread + a draft asking for the intro or the email
    a4, f4, s4 = make(**ref_cfg, **sheet_cfg)
    sarah = "Talk to Sarah Lee, she handles leasing"
    f4.history = history(mid="<sarah@x>", text=sarah)
    f4.model_outputs = [extract([{"name": "Sarah Lee", "email": None, "scope": "leasing",
                                  "kind": "human_referral"}]),
                        {"kind": "other", "reason": "", "timing": False, "why": "names a colleague",
                         "reply_text": "Thanks Pat, appreciate it. Would you mind introducing me to Sarah, "
                                       "or sharing her email?"}]
    r4 = a4.handle_reply(event(email="pat@acme.com", text=sarah, mid="<sarah@x>", cid="4102459", positive=False,
                               needs=False, reply_class={"type": "referral", "confidence": 0.9},
                               lead_name="Pat Acme", company_name="Acme"))
    posts4 = f4.slack("chat.postMessage")
    _check("'Talk to Sarah Lee, she handles leasing' (no address): the 🟢 Reply thread and a DRAFT asking "
           "for the intro or her email (the fallback hint), nothing sent",
           names(f4) == ["referral_extract", "objection"] and "POINTED ELSEWHERE" in prompt(f4)
           and r4.get("action") == "reply_opened" and r4.get("decision") == "draft" and f4.sends() == []
           and "\U0001F7E2 *Reply*" in json.dumps(posts4[0]["body"]["blocks"] if posts4 else [],
                                                  ensure_ascii=False)
           and "introducing me to Sarah" in json.dumps([p["body"] for p in posts4]), failures)
    # 4 · a personal address: the referral path as today (a card)
    a5, f5, s5 = make(**ref_cfg)
    contact = "Contact sarah.lee@acme.com"
    f5.not_leads = {"sarah.lee@acme.com"}
    f5.history = h["original_sent"]
    f5.model_outputs = [extract([{"name": None, "email": "sarah.lee@acme.com", "scope": None,
                                  "kind": "human_referral"}]),
                        h["rewrite_for"]("Sarah", "Pat Acme")]
    r5 = a5.handle_reply(event(email="pat@acme.com", text=contact, mid="<contact@x>", cid="4102459",
                               positive=False, needs=False, reply_class={"type": "referral", "confidence": 0.9},
                               lead_name="Pat Acme", company_name="Acme"))
    _check("'Contact sarah.lee@acme.com': the referral card as today (extraction, rewrite, a card for "
           "Sarah Lee), no 🟢 thread, nothing sent",
           r5.get("action") == "quiet" and r5.get("referrals") == ["sarah.lee@acme.com"]
           and names(f5) == ["referral_extract", "referral_rewrite"] and f5.sends() == []
           and any("Referral" in c["body"]["text"] and c["body"].get("thread_ts")
                   for c in f5.slack("chat.postMessage"))
           and (s5.data.get(a5.referral_key("sarah.lee@acme.com")) or {}).get("status") == "pending", failures)
    # 4b · Luka, 2026-10-12 (Angela Johnson's card was solution-first): `referrals rewrite-card` writes a
    # pending card's email again under today's rules (problem first, persona-specific), with a corrected
    # title, and updates the card in place; a dry run stores and posts nothing
    rewritten = {"subject": "the 1-bed at ashley oaks",
                 "body": "Sarah, Pat Acme suggested I reach out to you.\n\nWhen you're out on a showing, "
                         "who picks up the next call?\n\nWe set up a number that answers those calls and "
                         "books the tour on your calendar.\n\nWho runs leasing at Acme?\n\nBest,\nLuka",
                 "bump": "Sarah, who would be the right person for this at Acme?\n\nBest,\nLuka",
                 "reason": "problem first for a leasing consultant"}
    updates_before = len(f5.slack("chat.update"))
    f5.model_outputs = [dict(rewritten)]
    dry = a5.rewrite_card("sarah.lee@acme.com", apply=False, title="Leasing Consultant")
    f5.model_outputs = [dict(rewritten)]
    done = a5.rewrite_card("sarah.lee@acme.com", apply=True, title="Leasing Consultant")
    rec5 = s5.data.get(a5.referral_key("sarah.lee@acme.com")) or {}
    rewrite_prompt = json.dumps(f5.model_calls()[-1]["body"]["messages"])
    _check("rewrite-card: dry shows the new problem-first text and stores nothing; --apply stores it with the "
           "corrected title (Leasing Consultant -> L1, referral/Leasing/L1) and updates the card in place; the "
           "rewrite prompt carries the problem-first rule and the persona map",
           dry.get("action") == "rewrite_dry" and "who picks up the next call" in dry.get("body", "")
           and done.get("action") == "rewritten" and rec5.get("title") == "Leasing Consultant"
           and rec5.get("level") == "L1" and rec5.get("title_source") == "manual"
           and "who picks up the next call" in rec5.get("body", "") and rec5.get("status") == "pending"
           and len(f5.slack("chat.update")) > updates_before
           and "write it problem first" in rewrite_prompt and "Problem first, by persona" in rewrite_prompt
           and a5.rewrite_card("nobody@acme.com").get("action") == "refused", failures)

    # 5 · Jaazy's exact words, marked auto by ingest (Jev left_company): a person -> thread + DRAFT
    jaazy, jaazy_text = "jaazy@dwellcommunities.com", ("Good afternoon Luke I do not work at that property "
                                                        "I think you have me confused")
    wrong_out = {"intent": "other", "auto_send_ok": False, "reason": "wrong person: ask who handles leasing",
                 "reply_text": "Thanks for letting me know, Jaazyel, and sorry for the mix-up.\n\nWho handles "
                               "leasing at Dwell Communities? Their name or email would be a big help.",
                 "follow_up_date": None, "offer_times": False, "booking": {"kind": "none"}}
    # pointer off: today's wrong-person draft (the named ask: `_pointer_selftest`)
    a6, f6, s6 = make(category_writes=True, pointer=False, **ref_cfg, **sheet_cfg)
    f6.history = history(mid="<jz@x>", text=jaazy_text)
    f6.model_outputs = [extract([], automated=False, wrong=True), dict(wrong_out)]
    r6 = a6.handle_reply(event(email=jaazy, text=jaazy_text, mid="<jz@x>", cid="4102459", positive=False,
                               needs=False, auto=True, reply_class={"type": "left_company", "confidence": 0.9},
                               lead_name="Jaazyel Benzant", company_name="Dwell Communities"))
    posts6 = f6.slack("chat.postMessage")
    parent6 = posts6[0]["body"] if posts6 else {}
    st6 = s6.data.get(a6.thread_key(jaazy)) or {}
    _check("Jaazy ('I do not work at that property ... you have me confused', ingest said auto): one "
           "extraction (automated false), then the normal thread with a DRAFT; the prompt says WRONG "
           "PERSON and asks who handles leasing; nothing sent; the parent 🟠; row 'wrong person'; category 7",
           names(f6) == ["referral_extract", "reply_decision"]
           and "WRONG PERSON" in prompt(f6) and "who runs leasing there" in prompt(f6)
           and "who runs leasing at Atrium?" in prompt(f6)
           and r6.get("action") == "thread_opened" and r6.get("decision") == "draft"
           and r6.get("wrong_person") is True and f6.sends() == [] and "thread_ts" not in parent6
           and f6.reactions.get(str(st6.get("thread_ts"))) == [REACTION_PENDING]
           and row(f6)[7] == WRONG_PERSON_TYPE and row(f6)[9] == "draft waiting"
           and "Who handles leasing at Dwell" in str(row(f6)[8])
           and [p["category_id"] for p in f6.category_posts] == [7], failures)
    # ...a podcast lane: no leasing question, a better fit only if natural
    a6b, f6b, _ = make(**ref_cfg)
    f6b.history = history(mid="<jzp@x>", text=jaazy_text)
    f6b.model_outputs = [extract([], automated=False, wrong=True), dict(wrong_out)]
    a6b.handle_reply(event(email=jaazy, text=jaazy_text, mid="<jzp@x>", cid="4102456", positive=False,
                           needs=False, auto=True, reply_class={"type": "left_company", "confidence": 0.9},
                           lead_name="Jaazyel Benzant", company_name="Dwell Communities"))
    _check("...in the podcast lane the hint asks for a better fit only if natural, never 'leasing'",
           "better fit" in prompt(f6b) and "who runs leasing" not in prompt(f6b), failures)
    # ...the model says a machine wrote it: it stays quiet (the model decides, the words only guard)
    a6c, f6c, _ = make(**ref_cfg)
    f6c.model_outputs = [extract([], automated=True, wrong=False)]
    r6c = a6c.handle_reply(event(email=jaazy, text=jaazy_text, mid="<jzm@x>", cid="4102459", positive=False,
                                 needs=False, auto=True, reply_class={"type": "left_company", "confidence": 0.9},
                                 lead_name="Jaazyel Benzant", company_name="Dwell Communities"))
    _check("...and when the model reads it as automated, it stays a quiet auto-reply (one call, no Slack)",
           r6c.get("action") == "quiet" and names(f6c) == ["referral_extract"] and slack_calls(f6c) == [],
           failures)
    # ...replayed as a draft (`replay --draft-only`: positive, no Jev answer): the same wrong-person hint
    a6d, f6d, _ = make()
    f6d.history = history(mid="<jzr@x>", text=jaazy_text)
    f6d.model_outputs = [dict(wrong_out)]
    r6d = a6d.handle_reply(event(email=jaazy, text=jaazy_text, mid="<jzr@x>", cid="4102459", positive=True,
                                 needs=True, reply_class=None, replay=True, force_draft=True,
                                 lead_name="Jaazyel Benzant", company_name="Dwell Communities"))
    _check("...replayed as a draft: the normal turn with the WRONG PERSON hint, a DRAFT, nothing sent",
           names(f6d) == ["reply_decision"] and "WRONG PERSON" in prompt(f6d)
           and r6d.get("decision") == "draft" and r6d.get("wrong_person") is True and f6d.sends() == [],
           failures)
    # 5e · Luka, 2026-10-12 (Jennifer Millican, "I do not oversee those communities", Jev read it
    # not_interested): Jev now reads wrong_person. Words no pattern knows, a model that misses it:
    # Jev's confident reading alone opens the wrong-person thread with a DRAFT.
    ohio = "I don't handle the Ohio properties, that would be our Midwest team."
    a6e, f6e, s6e = make(category_writes=True, pointer=False, **ref_cfg, **sheet_cfg)
    f6e.history = history(mid="<oh@x>", text=ohio)
    f6e.model_outputs = [extract([], automated=False, wrong=False), dict(wrong_out)]
    r6e = a6e.handle_reply(event(email="jen@burtoncarol.com", text=ohio, mid="<oh@x>", cid="4102459",
                                 positive=False, needs=False,
                                 reply_class={"type": "wrong_person", "confidence": 0.93},
                                 lead_name="Jennifer Millican", company_name="Burton Carol Management"))
    _check("Jev wrong_person 0.93 on words no pattern knows ('I don't handle the Ohio properties'), a model "
           "that misses it: the extraction runs, then the wrong-person thread with a DRAFT; row 'wrong "
           "person'; category 7; nothing sent",
           not wrong_person_words(ohio) and names(f6e) == ["referral_extract", "reply_decision"]
           and "WRONG PERSON" in prompt(f6e) and r6e.get("decision") == "draft"
           and r6e.get("wrong_person") is True and f6e.sends() == []
           and row(f6e)[7] == WRONG_PERSON_TYPE
           and [p["category_id"] for p in f6e.category_posts] == [7], failures)
    _check("Jev's wrong_person: Slack label 'wrong person', Smartlead category 7 when sure, none below 0.6",
           JEV_TYPE_LABELS.get("wrong_person") == "wrong person"
           and category_for(None, None, False, {"type": "wrong_person", "confidence": 0.9}) == 7
           and category_for(None, None, False, {"type": "wrong_person", "confidence": 0.5}) is None
           and jev_wrong_person({"reply_class": {"type": "wrong_person", "confidence": 0.6}})
           and not jev_wrong_person({"reply_class": {"type": "wrong_person", "confidence": 0.59}}), failures)
    # 6 · an automated "no longer with the company as of 2020, contact X": the auto-reply path as before
    old = ("Thank you for your email. As of September 21, 2020, I am no longer with Mayfair Management "
           "Group. Please contact Debbie Reed at debbie.reed@mayfairmgt.com.")
    a7, f7, s7 = make(**ref_cfg, **sheet_cfg)
    f7.model_outputs = [extract([{"name": "Debbie Reed", "email": "debbie.reed@mayfairmgt.com", "scope": None,
                                  "kind": "replacement"}], automated=True, left_date="2020-09-21",
                                original_left=True)]
    r7 = a7.handle_reply(event(email=daisey, text=old, mid="<old@x>", cid="4102459", positive=False,
                               needs=False, auto=True, reply_class={"type": "left_company", "confidence": 0.97},
                               lead_name="Daisey Alvarez", company_name="Mayfair Management Group"))
    _check("an automated 'no longer with ... as of 2020, contact Debbie Reed': still a quiet auto-reply "
           "(no re-read), the referral path notes it stale, zero Slack calls",
           r7.get("action") == "quiet" and names(f7) == ["referral_extract"] and slack_calls(f7) == []
           and "Referral not pursued: Daisey Alvarez left 2020-09-21" in str(row(f7)[14])
           and row(f7)[7] != GENERIC_REFERRAL_TYPE, failures)


def _short_company_selftest(h: dict, failures: list[str]) -> None:
    """Luka, 2026-10-12: "PLEASE NEVER USE THE ENTIRE COMPANIES NAME!!! THIS
    SHOULD BE just 'leasing at Atrium'". The helper, the replacer, the guard,
    and every model-written email path: the pointer ask, a normal answer, a
    follow-up touch, the referral rewrite."""
    make, event, history = h["make"], h["event"], h["history"]
    ref_cfg, sheet_cfg = h["ref_cfg"], h["sheet_cfg"]
    print("short company names in every email (Luka, 2026-10-12)")
    pairs = {"Atrium Management Company": "Atrium", "Pure Real Estate Management": "Pure",
             "Burton Carol Management (formerly Consolidated Mgmt)": "Burton Carol",
             "Mayfair Management Group": "Mayfair", "PMC Property Group Apartments": "PMC",
             "TAM Residential": "TAM", "Dwell Communities": "Dwell", "Stellar Management": "Stellar",
             "Living Well Homes": "Living Well",
             "3L Living": "3L Living", "Real Estate Equities": "Real Estate Equities",
             "Property Management Inc": "Property Management Inc", "Stellar Management, Inc.": "Stellar",
             "The Bozzuto Group": "Bozzuto", "ABC Holdings LLC dba Sunny Apartments": "ABC",
             "atrium management company": "atrium", "": ""}
    bad = {k: short_company_name(k) for k, v in pairs.items() if short_company_name(k) != v}
    _check("short_company_name: the name people say ('Atrium Management Company' -> 'Atrium', "
           "'(formerly ...)' dropped, generic-only names kept)" + (f" -- got {bad}" if bad else ""),
           not bad, failures)
    atrium = ["Atrium Management Company"]
    _check("fix_company_names: every full form becomes the short one, case-insensitive, possessive kept, "
           "the sentence's period kept; URLs and addresses untouched; the short name left alone",
           fix_company_names("Would Adam Wonus be the one who runs leasing at Atrium Management Company?",
                             atrium) == "Would Adam Wonus be the one who runs leasing at Atrium?"
           and fix_company_names("ATRIUM MANAGEMENT COMPANY's team and Atrium Management at Atrium.",
                                 atrium) == "Atrium's team and Atrium at Atrium."
           and fix_company_names("Thanks, Stellar Management, Inc. We'd love to help.",
                                 ["Stellar Management, Inc."]) == "Thanks, Stellar. We'd love to help."
           and fix_company_names("Burton Carol Management (formerly Consolidated Mgmt) and Burton Carol "
                                 "Management", ["Burton Carol Management (formerly Consolidated Mgmt)"])
           == "Burton Carol and Burton Carol"
           and fix_company_names("Mail adam@atriummanagementcompany.com or https://atrium.example/"
                                 "Atrium-Management-Company", atrium)
           == "Mail adam@atriummanagementcompany.com or https://atrium.example/Atrium-Management-Company"
           and fix_company_names("Atrium Managementcompany stays", atrium) == "Atrium Managementcompany stays"
           and fix_company_names("nothing to do", []) == "nothing to do", failures)
    _check("text_guards: a full company name still there is a problem (turns an auto-send into a draft); "
           "the short one is not",
           "uses the company's full name" in text_guards(
               "Is Adam the one at Atrium Management Company?", intent="other", asset_value="",
               allowed_links=set(), company_names=atrium)
           and not text_guards("Is Adam the one at Atrium?", intent="other", asset_value="",
                               allowed_links=set(), company_names=atrium), failures)
    _check("company_line: tells the model the short name and never the full one",
           company_line(atrium).startswith('Their company: call it "Atrium", the name people say, never its '
                                           'full name "Atrium Management Company"')
           and company_line(["TAM"]).startswith('Their company: call it "TAM", the name people say (')
           and company_line([]) == "", failures)

    def row(fakes) -> list:
        return (fakes.sheet_calls(":append") or [{"body": {"values": [[None] * 15]}}])[-1]["body"]["values"][0]

    def prompt(fakes, name) -> str:
        calls = [c for c in fakes.model_calls()
                 if ((c.get("body") or {}).get("response_format") or {}).get("json_schema", {}).get("name") == name]
        return calls[-1]["body"]["messages"][1]["content"] if calls else ""

    def draft_out(text, intent="other") -> dict:
        return {"intent": intent, "auto_send_ok": False, "reason": "short names", "reply_text": text,
                "follow_up_date": None, "offer_times": False, "booking": {"kind": "none"}}

    lead = {"source": "dev_fixture", "name": "Alex Testcase", "target_level": "L1",
            "job_title": "Leasing Coordinator",
            "company": {"name": "Atrium Management Company", "colleagues": [
                {"name": "Kim Day", "title": "Director of Leasing", "target_level": "L3",
                 "persona": "Head of leasing"}]}}
    text = "Thanks for reaching out. I just coordinate leasing at one building."
    # 1 · the pointer ask (the draft that started it)
    a1, f1, _ = make(category_writes=True, **ref_cfg, **sheet_cfg)
    a1.crm = lambda ev: dict(lead)
    f1.history = history(mid="<sc1@x>", text=text)
    f1.model_outputs = [{"pick": "c1", "why": "head of leasing", "search_query": None},
                        draft_out("Thanks Alex, I appreciate you telling me.\nWould Kim Day be the one who "
                                  "runs leasing at Atrium Management Company? If so, would you mind "
                                  "introducing us, or pointing me to Kim?")]
    r1 = a1.handle_reply(event(email="luka.eric+t1@naironapp.com", text=text, mid="<sc1@x>", cid="4102459",
                               positive=True, needs=True, reply_class={"type": "interested", "confidence": 0.77},
                               lead_name="Alex Testcase", company_name="Atrium Management Company",
                               job_title="Leasing Coordinator"))
    _check("pointer ask: the model's 'runs leasing at Atrium Management Company?' goes out as 'runs leasing "
           "at Atrium?'; both prompts say 'Atrium'; still a draft",
           "runs leasing at Atrium?" in str(row(f1)[8]) and "Atrium Management Company" not in str(row(f1)[8])
           and 'Their company: call it "Atrium"' in prompt(f1, "reply_decision")
           and "runs leasing at Atrium." in prompt(f1, "reply_decision")
           and r1.get("decision") == "draft" and f1.sends() == [], failures)
    # 2 · a normal answer (an L3, no pointer research)
    a2, f2, _ = make(**sheet_cfg)
    a2.crm = lambda ev: dict(lead, target_level="L3", job_title="VP Operations")
    f2.history = history(mid="<sc2@x>", text="Sounds interesting, tell me more.")
    f2.model_outputs = [draft_out("Thanks Jo, happy to show the Atrium Management Company team how it works.",
                                  intent="question")]
    a2.handle_reply(event(email="jo@atrium.example", text="Sounds interesting, tell me more.", mid="<sc2@x>",
                          cid="4102459", lead_name="Jo Ops", company_name="Atrium Management Company"))
    _check("a normal answer: 'the Atrium Management Company team' becomes 'the Atrium team'",
           "the Atrium team" in str(row(f2)[8]) and "Management Company" not in str(row(f2)[8]), failures)
    # 3 · a follow-up touch (the thread remembers the company; a touch has no event)
    later = {"intent": "later", "auto_send_ok": True, "reason": "try back next week",
             "reply_text": "Totally get it, I'll reach back out the week of the 12th.",
             "follow_up_date": "2026-10-12", "offer_times": False, "booking": {"kind": "none"}}
    a3, f3, s3 = make(**sheet_cfg)
    f3.history = history(text="Busy this week, try me next week.")
    f3.model_outputs = [later]
    a3.handle_reply(event(text="Busy this week, try me next week.", company_name="Atrium Management Company"))
    st3 = s3.data.get(a3.thread_key("lukaeric@naironapp.com")) or {}
    a3.now = lambda: datetime(2026, 10, 12, 13, 0, tzinfo=timezone.utc)
    f3.history = history(text="Busy this week, try me next week.") + [
        {"type": "SENT", "time": "2026-10-08T07:43:40.000Z", "stats_id": "st-1",
         "message_id": "<s3@naironscale.com>", "email_body": "<p>I'll reach back out the week of the 12th.</p>"}]
    f3.model_outputs = [{"reply_text": "Hi Dana, you said to try back this week. Still up for it at Atrium "
                                       "Management Company?", "why": "the promised date"}]
    before = len(f3.slack("chat.postMessage"))
    a3.followups(apply=True)
    touch = json.dumps([c["body"] for c in f3.slack("chat.postMessage")[before:]], ensure_ascii=False)
    _check("a follow-up touch: the thread keeps company_name, the touch prompt names 'Atrium', the draft "
           "says 'at Atrium?'",
           st3.get("company_name") == "Atrium Management Company" and "at Atrium?" in touch
           and "Management Company" not in touch
           and 'Their company: call it "Atrium"' in prompt(f3, "chase_touch"), failures)
    # 4 · the referral rewrite (subject, body and bump are custom fields)
    a4, f4, _ = make(**ref_cfg)
    full = {"subject": "leasing at Atrium Management Company",
            "body": "Adam, Alex Testcase suggested I reach out to you.\n\nThe Atrium Management Company team "
                    "misses calls at night. Want me to send a short video of it booking a tour?\n\nBest,\nLuka",
            "bump": "Adam, worth a look for Atrium Management Company?\n\nBest,\nLuka", "reason": "rewrite"}
    f4.model_outputs = [dict(full), dict(full)]
    rec = {"lane": "sales", "y_name": "Adam Wonus", "x_name": "Alex Testcase", "x_email": "alex@atrium.example",
           "company": "Atrium Management Company", "original_left": False, "kind": "human_referral",
           "y_email": "adam@atrium.example", "title": "Partner", "level": "L4", "scope": None,
           "original_campaign": "sales/Leasing/L1/Agent/11-250/intro"}
    out4, problems4, _ = a4._rewrite(rec, [{"subject": "quick one", "text": "Hi Alex, ..."}], [], "Talk to Adam.")
    _check("the referral rewrite: subject, body and bump say 'Atrium'; the prompt names X 'at Atrium'",
           out4.get("subject") == "leasing at Atrium" and "The Atrium team" in out4.get("body", "")
           and "for Atrium?" in out4.get("bump", "")
           and not any("Management Company" in str(out4.get(k)) for k in ("subject", "body", "bump"))
           and "<alex@atrium.example> at Atrium\n" in prompt(f4, "referral_rewrite")
           and not any("full name" in p for p in problems4), failures)


def _pointer_selftest(h: dict, failures: list[str]) -> None:
    """Luka, 2026-10-12: "Hey does John run leasing? intro?" for sales replies
    from the wrong person or from an L1/L2. Attio first (dev: the fixture's
    colleagues), the model picks an L3/L4; no fit -> one Exa search the
    model reads, guarded in code; always a draft; any failure -> today's turn."""
    make, event, history = h["make"], h["event"], h["history"]
    ref_cfg, sheet_cfg = h["ref_cfg"], h["sheet_cfg"]

    def names(fakes) -> list:
        return [((c.get("body") or {}).get("response_format") or {}).get("json_schema", {}).get("name")
                for c in fakes.model_calls()]

    def prompt(fakes, name) -> str:
        calls = [c for c in fakes.model_calls()
                 if ((c.get("body") or {}).get("response_format") or {}).get("json_schema", {}).get("name") == name]
        return calls[-1]["body"]["messages"][1]["content"] if calls else ""

    def row(fakes) -> list:
        return (fakes.sheet_calls(":append") or [{"body": {"values": [[None] * 15]}}])[-1]["body"]["values"][0]

    def posted(fakes) -> str:
        return json.dumps([c["body"] for c in fakes.slack("chat.postMessage")], ensure_ascii=False)

    def extract(wrong=False) -> dict:
        return {"referrals": [], "original_left": False, "return_date": None, "left_date": None,
                "automated": False, "wrong_person_human": wrong}

    def draft_out(text, intent="other", auto=False) -> dict:
        return {"intent": intent, "auto_send_ok": auto, "reason": "named pointer ask",
                "reply_text": text, "follow_up_date": None, "offer_times": False, "booking": {"kind": "none"}}

    burton = {"source": "dev_fixture", "name": "Jennifer Testcase", "target_level": "L3",
              "job_title": "Vice President, Director of Property Operations, Florida",
              "company": {"name": "Burton Carol Management (formerly Consolidated Mgmt)",
                          "domain": "burtoncarol.example", "colleagues": [
                  {"name": "Joseph Kincaid", "title": "Vice President, Director of Property Operations, Michigan",
                   "target_level": "L3", "persona": "Head of operations"},
                  {"name": "Marcia Hayward", "title": "Director of Operations", "target_level": "L3",
                   "persona": "Head of operations"},
                  {"name": "Carey Ferreri", "title": "Regional Property Manager", "target_level": "L2"},
                  {"name": "Rob Risman", "title": "President and CEO", "target_level": "L4",
                   "persona": "C-suite"},
                  {"name": "Joy Anzalone", "title": "Executive Vice President and COO", "target_level": "L4",
                   "persona": "C-suite"}]}}
    burton["company"]["colleagues"][0]["contact_status"] = "Contacted - no reply"
    pure = {"source": "dev_fixture", "name": "Brittany Testcase", "target_level": "L1",
            "job_title": "Leasing Specialist",
            "company": {"name": "Pure Real Estate Management", "colleagues": [
                {"name": "Anne Ficeli", "title": "President", "target_level": "L4", "persona": "C-suite",
                 "contact_status": "In sequence"},
                {"name": "Kim Day", "title": "Director of Leasing", "target_level": "L3",
                 "persona": "Head of leasing"},
                {"name": "Gail Lopez", "title": "Property Manager", "target_level": "L1"}]}}
    # Pure as Attio really holds it (2026-10-12): the President and two Principal Partners only.
    pure_real = dict(pure, company={"name": "Pure Real Estate Management", "colleagues": [
        {"name": "Anne Ficeli", "title": "President", "target_level": "L4", "persona": "C-suite"},
        {"name": "Ryan Wheeler", "title": "Principal Partner", "target_level": "L4", "persona": "C-suite"},
        {"name": "Gail Lopez", "title": "Property Manager", "target_level": "L1"}]})
    atrium = {"source": "dev_fixture", "name": "Alex Testcase", "target_level": "L1",
              "job_title": "Leasing Coordinator",
              "company": {"name": "Atrium Management Company", "colleagues": [
                  {"name": "Madison Tilton", "title": "Leasing Manager", "target_level": "L2"}]}}
    ohio = "Hi Luka, I do not oversee our Ohio communities, I only cover Florida."
    misread = ("Hi Luka! Sorry for the delayed response! We do have a couple of options available at "
               "Village East of Ada. We don't have any units to tour at the moment.")
    pay = "Thanks for reaching out. I just coordinate leasing at one building, this is above my pay grade."

    def run(lead, text, mid, *, cid="4102459", outputs=(), jev=None, positive=True, needs=None, cfg=None,
            email="luka.eric+t1@naironapp.com", exa=None, attio=None):
        a_, f_, s_ = make(category_writes=True, **(cfg if cfg is not None else ref_cfg), **sheet_cfg)
        a_.crm = lambda ev: dict(lead)
        if attio is not None:
            a_._attio_read_factory = lambda: attio
        f_.history = history(mid=mid, text=text)
        f_.model_outputs = list(outputs)
        f_.exa_results = dict(exa or {})
        r_ = a_.handle_reply(event(email=email, text=text, mid=mid, cid=cid, positive=positive,
                                   needs=positive if needs is None else needs,
                                   reply_class=jev or {"type": "interested", "confidence": 0.77},
                                   lead_name=lead["name"], company_name=lead["company"]["name"],
                                   job_title=lead.get("job_title")))
        return a_, f_, s_, r_

    print("named pointer ask: wrong person or an L1/L2 -> 'does <name> run leasing? intro?' (2026-10-12)")
    # 1 · a wrong person (Jennifer): Attio-first candidates, the model picks Marcia, a named DRAFT
    named_wp = draft_out("Thanks for letting me know, and sorry for the mix-up.\n\nIs Marcia Hayward the "
                         "right person for leasing at our Ohio communities? If so, would you mind "
                         "introducing us?")
    a1, f1, s1, r1 = run(burton, ohio, "<p1@x>", positive=False, needs=False,
                         jev={"type": "wrong_person", "confidence": 0.97},
                         outputs=[extract(wrong=True),
                                  {"pick": "c2", "why": "runs operations company-wide", "search_query": None},
                                  named_wp])
    pick1, reply1 = prompt(f1, "pointer_pick"), prompt(f1, "reply_decision")
    st1 = s1.data.get(a1.thread_key("luka.eric+t1@naironapp.com")) or {}
    _check("wrong person (Jennifer): extraction, pointer_pick, then the reply; the pick sees only the "
           "heads of operations with refs, never the CEO, the COO (Luka 2026-10-12: 'i wouldn't go soo "
           "high to csuite') or the Regional Property Manager",
           names(f1) == ["referral_extract", "pointer_pick", "reply_decision"]
           and "c1 · Joseph Kincaid" in pick1 and "c2 · Marcia Hayward" in pick1
           and "Rob Risman" not in pick1 and "Joy Anzalone" not in pick1 and "c3 ·" not in pick1
           and "Contacted - no reply" in pick1
           and "Carey Ferreri" not in pick1 and "Ohio communities" in pick1, failures)
    _check("...the reply prompt carries the POINTER ASK naming Marcia at 'Burton Carol' (the short name, "
           "Luka 2026-10-12), with the company line, not the generic 'who runs leasing at <company>?' ask",
           "POINTER ASK" in reply1 and "Marcia Hayward (Director of Operations)" in reply1
           and "runs leasing at Burton Carol." in reply1 and "(formerly" not in reply1.split("POINTER ASK")[1]
           and 'Their company: call it "Burton Carol"' in reply1
           and "naming the company by its short name" not in reply1 and "sorry for the mix-up" in reply1, failures)
    _check("...a DRAFT, nothing sent; Slack shows '🔎 Asking about Marcia Hayward, Director of Operations "
           "(Attio)'; row 'wrong person', Notes 'pointer: ...'; category 7; the thread remembers her",
           r1.get("decision") == "draft" and f1.sends() == []
           and "\U0001F50E Asking about Marcia Hayward, Director of Operations (Attio)" in posted(f1)
           and row(f1)[7] == WRONG_PERSON_TYPE and "pointer: Marcia Hayward" in str(row(f1)[14])
           and [p["category_id"] for p in f1.category_posts] == [7]
           and (st1.get("pointer") or {}).get("name") == "Marcia Hayward", failures)

    # 2 · an L1 who misread us (Brittany, Jev interested): Kim (head of leasing), never the President;
    # always a draft even when the model says send
    named_l1 = draft_out("Thanks Brittany, that's kind of you. I'm not looking to rent, I help leasing teams "
                         "answer the calls they miss.\n\nDoes Kim Day run leasing at Pure? If so, "
                         "would you mind introducing us?", intent="yes", auto=True)
    a2, f2, s2, r2 = run(pure, misread, "<p2@x>",
                         outputs=[{"pick": "c1", "why": "head of leasing", "search_query": None},
                                  named_l1])
    reply2 = prompt(f2, "reply_decision")
    _check("an L1 misread (Brittany): pointer_pick then the reply; the President and the property manager "
           "never offered; the hint names Kim Day, the misread line, never he/she",
           names(f2) == ["pointer_pick", "reply_decision"] and "Gail Lopez" not in prompt(f2, "pointer_pick")
           and "Anne Ficeli" not in prompt(f2, "pointer_pick")
           and "c1 · Kim Day · Director of Leasing" in prompt(f2, "pointer_pick")
           and "POINTER ASK" in reply2 and "Kim Day (Director of Leasing)" in reply2
           and "renter question" in reply2 and "Never he, she" in reply2, failures)
    _check("...a DRAFT even though the model said yes + auto-send (the pointer note gates it); row "
           "'pointer ask'; Slack shows who we ask about",
           r2.get("decision") == "draft" and f2.sends() == [] and row(f2)[7] == pointer_mod.POINTER_TYPE
           and "pointer: Kim Day, Director of Leasing (Attio)" in (r2.get("gate") or [])
           and "Asking about Kim Day, Director of Leasing (Attio)" in posted(f2), failures)
    # ...her next reply in the same thread: the thread's pointer, no new research
    f2.history = history(mid="<p2b@x>", text="Oh sorry! Yes, Kim runs leasing here.")
    f2.model_outputs = [draft_out("Thanks Brittany, that helps a lot.")]
    calls_before = len(f2.model_calls())
    a2.handle_reply(event(email="luka.eric+t1@naironapp.com", text="Oh sorry! Yes, Kim runs leasing here.",
                          mid="<p2b@x>", cid="4102459", positive=True,
                          reply_class={"type": "interested", "confidence": 0.8},
                          lead_name="Brittany Testcase", company_name="Pure Real Estate Management"))
    _check("...her next reply in the thread reuses the pointer: one model call (the reply), no pointer_pick",
           names(f2)[calls_before:] == ["reply_decision"] and "Kim Day" in prompt(f2, "reply_decision"),
           failures)
    # 2c · Pure as it really is (President + Principal Partner): nobody on file qualifies, one web search,
    # the web answer names the Partner -> refused; no pointer, the L1 reply as before
    pq = "Pure Real Estate Management director of leasing"
    pure_web = {pq: [{"title": "About | Pure", "url": "https://pure.example/about",
                      "text": "Ryan Wheeler, Principal Partner, founded Pure in 2009."}]}
    a2c, f2c, s2c, r2c = run(pure_real, misread, "<p2c@x>", exa=pure_web, outputs=[
        {"pick": None, "why": "only executives on file", "search_query": pq},
        {"name": "Ryan Wheeler", "title": "Principal Partner", "source_url": "https://pure.example/about",
         "why": "about page"},
        draft_out("Thanks Brittany, who runs leasing at Pure?")])
    st2c = s2c.data.get(a2c.thread_key("luka.eric+t1@naironapp.com")) or {}
    _check("Pure with only a President and Principal Partners on file: '(none on file)', one web search, the "
           "Partner the web names is refused in code; no POINTER ASK, no 🔎 line, the thread notes 'none'",
           names(f2c) == ["pointer_pick", "pointer_web", "reply_decision"] and f2c.exa_queries == [pq]
           and "(none on file)" in prompt(f2c, "pointer_pick") and "Anne Ficeli" not in prompt(f2c, "pointer_pick")
           and "POINTER ASK" not in prompt(f2c, "reply_decision") and "Asking about" not in posted(f2c)
           and (st2c.get("pointer") or {}).get("name", "x") is None
           and any('"kind": "pointer"' in line and "not a head of leasing or operations (Principal Partner)"
                   in line for line in h["logs"]), failures)

    # 2d · Luka, 2026-10-12 (the dev Brittany draft, no head found, pitched the tour video): "we dont
    # want to send videos to agents ... we want to ask for intros to their managers etc."
    def everything(fakes, name) -> str:
        calls = [c for c in fakes.model_calls()
                 if ((c.get("body") or {}).get("response_format") or {}).get("json_schema", {}).get("name") == name]
        return json.dumps(calls[-1]["body"]["messages"]) if calls else ""

    video = str(a2c.config.assets.get("tour_video_url") or "")
    reply2c = prompt(f2c, "reply_decision")
    _check("an L1 with nobody to name: the INTRO ASK ('who runs leasing at Pure', the short name), the "
           "video nowhere in the prompt (not even assets.json); a DRAFT gated 'intro ask', row 'pointer "
           "ask', Slack says no head was found; the thread remembers the level",
           bool(video) and "INTRO ASK" in reply2c and "who runs leasing at Pure" in reply2c
           and "Never offer the video" in reply2c and video not in everything(f2c, "reply_decision")
           and r2c.get("decision") == "draft" and f2c.sends() == []
           and INTRO_ASK_NOTE in (r2c.get("gate") or []) and row(f2c)[7] == pointer_mod.POINTER_TYPE
           and "No head of leasing or operations found" in posted(f2c)
           and st2c.get("replier_level") == "L1", failures)
    # ...an L1's soft no: the objection call never sees the video either
    a2e, f2e, _, _ = run(pure, "Not interested, thanks.", "<p2e@x>", positive=False, needs=False,
                         jev={"type": "not_interested", "confidence": 0.9},
                         outputs=[{"kind": "soft_no", "reason": "", "timing": False, "opt_out": False,
                                   "why": "a soft no", "reply_text": "Fair enough, Brittany. Who runs leasing at Pure?"}])
    _check("an L1's soft no: the objection call runs without the tour video anywhere in its prompt",
           "objection" in names(f2e) and video not in everything(f2e, "objection"), failures)
    # ...the chase's touch 2 for that L1 thread: never the video
    f2c.model_outputs = [{"reply_text": "Hi Brittany, floating this back up.", "why": "a bump"}]
    a2c._chase_turn(dict(st2c), {"touch": 2})
    _check("the chase's touch 2 on an L1 thread: the video is not the touch's link and not in its prompt",
           "chase_touch" in names(f2c) and video not in everything(f2c, "chase_touch"), failures)

    # 3 · nobody on file fits (Atrium: a Leasing Manager only) -> one Exa search, the model reads it
    query = "Atrium Management Company vice president operations leasing"
    web = {query: [{"title": "Leadership | Atrium Management Company", "url": "https://atrium.example/team",
                    "text": "Jane Roe, Vice President of Operations, leads leasing and operations."},
                   {"title": "Atrium", "url": "https://x.example/a", "text": "Sam Poe, Property Manager."}]}
    a3, f3, s3, r3 = run(atrium, pay, "<p3@x>", exa=web, outputs=[
        {"pick": None, "why": "only a leasing manager on file", "search_query": query},
        {"name": "Jane Roe", "title": "Vice President of Operations", "source_url": "https://atrium.example/team",
         "why": "team page"},
        draft_out("Thanks Alex, appreciate it. Does Jane Roe run leasing at Atrium? If so, would you mind "
                  "introducing us?")])
    _check("no fit on file (an L2 only): pointer_pick (no candidates) -> one Exa search -> pointer_web -> "
           "a DRAFT naming Jane Roe from the web, Slack shows the source url",
           names(f3) == ["pointer_pick", "pointer_web", "reply_decision"] and f3.exa_queries == [query]
           and "(none on file)" in prompt(f3, "pointer_pick") and "Jane Roe" in prompt(f3, "pointer_web")
           and "Jane Roe (Vice President of Operations)" in prompt(f3, "reply_decision")
           and r3.get("decision") == "draft" and f3.sends() == []
           and "Asking about Jane Roe, Vice President of Operations (web: https://atrium.example/team)"
           in posted(f3), failures)
    # 4 · the web answer names someone the results never mention -> refused, today's reply
    a4, f4, s4, r4 = run(atrium, pay, "<p4@x>", exa=web, outputs=[
        {"pick": None, "why": "none", "search_query": query},
        {"name": "John Doe", "title": "President", "source_url": "https://atrium.example/team", "why": "?"},
        draft_out("Thanks Alex, who runs leasing there?")])
    st4 = s4.data.get(a4.thread_key("luka.eric+t1@naironapp.com")) or {}
    _check("a web name not in its cited result is refused: no POINTER ASK, no 🔎 line, the thread notes "
           "'none' so it never researches again",
           names(f4) == ["pointer_pick", "pointer_web", "reply_decision"]
           and "POINTER ASK" not in prompt(f4, "reply_decision") and "Asking about" not in posted(f4)
           and (st4.get("pointer") or {}).get("name", "x") is None
           and any('"kind": "pointer"' in line and '"refused": "name not in the cited result"' in line
                   for line in h["logs"]), failures)
    # 4b · the dev e2e's Atrium answer (2026-10-12): the team page's Partner is refused in code
    team = {query: [{"title": "Meet Our Team | Atrium", "url": "https://atrium.example/our-team",
                     "text": "Adam Wonus is a Partner at Atrium Management Company."}]}
    a4b, f4b, s4b, r4b = run(atrium, pay, "<p4b@x>", exa=team, jev={"type": "wrong_person", "confidence": 0.96},
                             positive=False, needs=False, outputs=[
        extract(wrong=True),
        {"pick": None, "why": "none", "search_query": query},
        {"name": "Adam Wonus", "title": "Partner", "source_url": "https://atrium.example/our-team", "why": "team"},
        draft_out("Thanks Alex, sorry for the mix-up. Who runs leasing at Atrium Management Company?")])
    st4b = s4b.data.get(a4b.thread_key("luka.eric+t1@naironapp.com")) or {}
    _check("Atrium's Partner (Adam Wonus, the dev e2e pick) is no longer allowed: refused in code; the "
           "generic wrong-person ask, 'who runs leasing at Atrium?' with the short name; a draft",
           names(f4b) == ["referral_extract", "pointer_pick", "pointer_web", "reply_decision"]
           and "POINTER ASK" not in prompt(f4b, "reply_decision") and "Adam Wonus" not in posted(f4b)
           and (st4b.get("pointer") or {}).get("name", "x") is None
           and "who runs leasing at Atrium?" in prompt(f4b, "reply_decision")
           and 'Their company: call it "Atrium"' in prompt(f4b, "reply_decision")
           and "Who runs leasing at Atrium?" in str(row(f4b)[8])
           and "Management Company" not in str(row(f4b)[8])
           and r4b.get("decision") == "draft" and f4b.sends() == [], failures)
    _check("the 5-part hamburger reaches every intro prompt, aimed at the sender's level: Jennifer (L3) "
           "'running the operation', Brittany (L1) 'their day on the leasing desk', Alex's wrong person "
           "(L1, nobody named) the same shape with 'who runs leasing at Atrium?'",
           "5-part hamburger" in reply1 and "running the operation" in reply1
           and "5-part hamburger" in reply2 and "their day on the leasing desk" in reply2
           and "5-part hamburger" in prompt(f4b, "reply_decision")
           and "Leasing Coordinator (L1)" in prompt(f4b, "reply_decision"), failures)
    _check("compose keeps the three bullets one block between the intro line and the ask",
           compose("Thanks Brittany.\n- Answers the calls\n- Books tours\n- Hands it back\nWho runs leasing at "
                   "Pure?") == "Thanks Brittany.\n\n- Answers the calls\n- Books tours\n- Hands it back\n\n"
                               "Who runs leasing at Pure?\n\n" + SIGN_OFF, failures)
    _check("Luka 2026-10-12 ('you need to lead up to it'): every intro prompt asks for a 2-3 line lead-up "
           "(why we emailed, so I thought ...) and a colon lead-in the bullets finish; compose keeps the "
           "lead-in and its bullets one block",
           all("lead up to the list" in t and "never a template" in t
               for t in (reply1, reply2, prompt(f4b, "reply_decision")))
           and compose("Thanks Alex.\nI reached out because we help leasing teams, so I figured you'd know.\n"
                       "At Nairon we typically help leasing teams by:\n- answering calls\n- booking tours\n"
                       "- handing it back\nWho runs leasing at Atrium?")
           == ("Thanks Alex.\n\nI reached out because we help leasing teams, so I figured you'd know.\n\n"
               "At Nairon we typically help leasing teams by:\n- answering calls\n- booking tours\n"
               "- handing it back\n\nWho runs leasing at Atrium?\n\n" + SIGN_OFF), failures)
    # 4c · Luka, 2026-10-12 ("make sure brittany gets a new message"): a thread drafted before the
    # intro ask existed, redrafted (`replay --redraft`): the redraft runs the intro ask too
    a10, f10, s10, _ = run(pure_real, misread, "<p10@x>", cfg=dict(ref_cfg, pointer=False),
                           outputs=[draft_out("Thanks Brittany! Want me to send the video?")])
    a10.config = dataclasses.replace(a10.config, pointer=True)
    f10.model_outputs = [{"pick": None, "why": "only executives on file", "search_query": None},
                         draft_out("Thanks Brittany. Who runs leasing at Pure?")]
    rd10 = a10.redraft(event(email="luka.eric+t1@naironapp.com", text=misread, mid="<p10@x>",
                             cid="4102459", positive=True, needs=True, reply_class=None, replay=True,
                             force_draft=True, lead_name="Brittany Testcase",
                             company_name="Pure Real Estate Management"), apply=True)
    _check("a redraft of an L1 thread from before the intro ask: research runs (pointer_pick), the new "
           "draft is the INTRO ASK hamburger with no video anywhere in its prompt",
           rd10.get("action") == "redrafted" and names(f10)[-2:] == ["pointer_pick", "reply_decision"]
           and "INTRO ASK" in prompt(f10, "reply_decision") and "5-part hamburger" in prompt(f10, "reply_decision")
           and video not in everything(f10, "reply_decision"), failures)
    # 5 · the pick call fails -> today's turn, nothing remembered (the next reply may try again)
    a5, f5, s5, r5 = run(pure, misread, "<p5@x>", outputs=[{"status": 500}, draft_out("Thanks Brittany!")])
    st5 = s5.data.get(a5.thread_key("luka.eric+t1@naironapp.com")) or {}
    _check("the pointer model call failing: the reply goes on as today (no POINTER ASK), the thread "
           "remembers nothing",
           names(f5) == ["pointer_pick", "reply_decision"] and "POINTER ASK" not in prompt(f5, "reply_decision")
           and r5.get("decision") in ("draft", "auto_sent") and "pointer" not in st5, failures)
    # 6 · who never gets research: an L3 who says yes; another lane; the switch off; no key and no one on file
    l3 = dict(burton, name="Sam Head", target_level="L3")
    _, f6, _, _ = run(l3, "Sure, sounds interesting.", "<p6@x>", outputs=[draft_out("Great", intent="yes")])
    _, f7, _, _ = run(pure, misread, "<p7@x>", cid="4102456", outputs=[draft_out("Thanks!")])
    _, f8, _, _ = run(pure, misread, "<p8@x>", cfg=dict(ref_cfg, pointer=False), outputs=[draft_out("Thanks!")])
    _, f9, _, _ = run(atrium, pay, "<p9@x>", cfg={}, outputs=[draft_out("Thanks!")])
    _check("no research for an L3 who says yes, in the podcast lane, with REPLY_POINTER off, or with nobody "
           "on file and no Exa key: one model call each (the reply)",
           names(f6) == ["reply_decision"] and names(f7) == ["reply_decision"]
           and names(f8) == ["reply_decision"] and names(f9) == ["reply_decision"], failures)
    # ...REPLY_POINTER=off restores the old turn: the L1 sees the video, no intro ask
    _check("REPLY_POINTER=off: the L1 turn as before 2026-10-12 (video offered to the model, no INTRO ASK)",
           video in everything(f8, "reply_decision") and "INTRO ASK" not in prompt(f8, "reply_decision"),
           failures)
    _check("REPLY_POINTER: on by default, 'off' disables",
           Config.from_env({}).pointer is True and Config.from_env({"REPLY_POINTER": "off"}).pointer is False,
           failures)

    # 7 · prod shape: Attio's people at the company (read-only), the sender and a do-not-contact left out
    class _PeopleAttio:
        def __init__(self, records):
            self.records, self.asked = records, []

        def referencing(self, obj, attribute, ids, target_object="people"):
            self.asked.append((obj, attribute, list(ids), target_object))
            return list(self.records)

    def rec(rid, name, title, level, persona=None, dnc=None, email=None):
        values = {"name": [{"full_name": name}], "job_title": [{"value": title}],
                  "target_level": [{"option": {"title": level}}],
                  "email_addresses": [{"email_address": email}] if email else []}
        if persona:
            values["persona"] = [{"option": {"title": persona}}]
        if dnc is not None:
            values["do_not_contact"] = [{"value": dnc}]
        return {"id": {"record_id": rid}, "values": values}

    people = _PeopleAttio([rec("dev-person-0", "Brittany Testcase", "Leasing Specialist", "L1",
                               email="luka.eric+t1@naironapp.com"),
                           rec("p-anne", "Anne Ficeli", "President", "L4", "C-suite"),
                           rec("p-kim", "Kim Day", "Director of Leasing", "L3", "Head of leasing"),
                           rec("p-ryan", "Ryan Wheeler", "Principal Partner", "L4", "C-suite", dnc=True),
                           rec("p-gail", "Gail Lopez", "Property Manager", "L1")])
    prod_lead = {"source": "attio", "person": {"target_level": "L1", "job_title": "Leasing Specialist"},
                 "company": {"name": "Pure Real Estate Management", "employee_range": "11-50"},
                 "name": "Brittany Testcase"}
    a10, f10, _, r10 = run(dict(prod_lead, company=dict(prod_lead["company"], colleagues=[])), misread,
                           "<p10@x>", attio=people,
                           outputs=[{"pick": "c1", "why": "head of leasing", "search_query": None},
                                    draft_out("Does Kim Day run leasing at Pure?")])
    pick10 = prompt(f10, "pointer_pick")
    _check("prod: Attio people at the company by reference (companies), read-only; the sender and a "
           "do-not-contact and the President left out; only Kim (head of leasing) offered; the size goes to "
           "the model",
           people.asked == [("people", "company", ["dev-company-0"], "companies")]
           and "c1 · Kim Day · Director of Leasing · level L3" in pick10 and "Anne Ficeli" not in pick10
           and "Ryan Wheeler" not in pick10
           and "Gail Lopez" not in pick10 and "Brittany Testcase ·" not in pick10.split("Candidates")[1]
           and "size: 11-50" in pick10 and r10.get("decision") == "draft", failures)


def _selftest_concurrency(failures: list[str], make, event, history, yes_out: dict,
                          question_out: dict, now: datetime, out) -> None:
    """Two invocations on one thread (2026-10-09): conditional writes, the
    re-apply, the message-id claim, the send claim, the Send-button claim."""
    import contextlib

    email = "lukaeric@naironapp.com"

    # merge_state: our change re-applied on top of theirs.
    base = {"auto_sends": 1, "status": "a", "open_drafts": ["d1"], "processed_message_ids": ["m1"],
            "gone": 1, "nested": {"x": 1}}
    ours = {k: v for k, v in base.items() if k != "gone"}
    ours.update(status="b", open_drafts=["d2"], processed_message_ids=["m1", "m2"], auto_sends=2,
                nested={"x": 1, "y": 2})
    theirs = dict(base, auto_sends=2, last_sent_at="t1", processed_message_ids=["m1", "m3"],
                  nested={"x": 5})
    merged = merge_state(base, ours, theirs)
    try:
        merge_state(base, dict(ours, processed_message_ids=["m1", "m3"]), theirs)
        dup_raised = False
    except ClaimTaken:
        dup_raised = True

    # put_state on MemoryStore: a write lands between our read and ours.
    s = MemoryStore()
    s.put("k", {"n": 0, "a": 1, "kept": {"z": 1}})
    v = s.get("k")
    held = v["kept"]
    s.races["k"] = [lambda d, o: d["k"].update(n=1, b=2)]
    v["a"], v["n"] = 9, v["n"] + 1
    held["z"] = 3
    s.put("k", v)
    reapplied = _json_copy(s.data["k"])
    s.races["k"] = [lambda d, o: d["k"].update(n=d["k"]["n"] + 1)] * 3
    v2 = s.get("k")
    v2["c"] = 1
    s.put("k", v2)
    three_ok = s.data["k"].get("c") == 1 and s.data["k"]["n"] == 5
    s.races["k"] = [lambda d, o: d["k"].update(n=d["k"]["n"] + 1)] * 4
    v3 = s.get("k")
    v3["c"] = 2
    try:
        s.put("k", v3)
        exhausted = False
    except StateConflict as e:
        exhausted = "lost 4 writes" in e.reason and s.data["k"].get("c") == 1
    s_create = MemoryStore()
    s_create.get("new")
    s_create.races["new"] = [lambda d, o: d.__setitem__("new", {"theirs": 1})]
    try:
        s_create.put("new", {"ours": 1})
        create_raised = False
    except StateConflict as e:
        create_raised = not isinstance(e, ClaimTaken) and s_create.data["new"] == {"theirs": 1}
    s_off = MemoryStore()
    s_off.conditional = False
    s_off.put("k", {"a": 1})
    w = s_off.get("k")
    s_off.races["k"] = [lambda d, o: d["k"].update(b=2)]
    w["a"] = 2
    s_off.put("k", w)

    def their_thread(processed: list, **extra) -> dict:
        return {"channel": "C-TEST", "thread_ts": "1759999999.000001", "lead_email": email,
                "lead_name": "Dana Podcast", "campaign_id": "4102456", "auto_sends": 0,
                "manual_sends": 0, "processed_message_ids": processed, "title": "theirs", **extra}

    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(out):
        # c1 · no thread yet, another reply opened it while we posted ours
        a1, f1, s1 = make()
        key = a1.thread_key(email)
        f1.history = history(mid="<c1@mail.com>")
        f1.model_outputs = [yes_out]
        s1.races[key] = [lambda d, o: d.__setitem__(key, their_thread(["mid:other@mail.com"]))]
        r1 = a1.handle_reply(event(mid="<c1@mail.com>"))
        st1 = s1.data.get(key) or {}
        ours_ts = [c["body"]["ts"] for c in f1.slack("chat.delete")]
        parents1 = [c for c in f1.slack("chat.postMessage") if not c["body"].get("thread_ts")]
        in_theirs1 = [c for c in f1.slack("chat.postMessage")
                      if c["body"].get("thread_ts") == "1759999999.000001"]
        # c2 · the SAME message twice at once, no thread yet: the second is a duplicate
        a2, f2, s2 = make()
        f2.history = history(mid="<c2@mail.com>")
        f2.model_outputs = [yes_out]
        s2.races[key] = [lambda d, o: d.__setitem__(key, their_thread(["mid:c2@mail.com"]))]
        r2 = a2.handle_reply(event(mid="<c2@mail.com>"))
        # c3 · the SAME message twice at once, thread exists: claimed first by the other one
        a3, f3, s3 = make()
        s3.put(key, their_thread(["mid:r1@mail.com"]))
        f3.history = history(mid="<c3@mail.com>")
        f3.model_outputs = [yes_out]
        s3.races[key] = [lambda d, o: d[key]["processed_message_ids"].append("mid:c3@mail.com")]
        r3 = a3.handle_reply(event(mid="<c3@mail.com>"))
        # c4 · two replies a minute apart: the other turn sent while we drafted
        a4, f4, s4 = make()
        s4.put(key, their_thread(["mid:r1@mail.com"]))
        f4.history = history(mid="<c4@mail.com>")
        f4.model_outputs = [yes_out]
        s4.races[key] = [lambda d, o: False if "sending" not in o else d[key].update(
            auto_sends=1, last_sent_at=_iso(now))]
        r4 = a4.handle_reply(event(mid="<c4@mail.com>"))
        st4 = s4.data.get(key) or {}
        # c5 · ...or a newer reply of theirs was claimed while we drafted
        a5, f5, s5 = make()
        s5.put(key, their_thread(["mid:r1@mail.com"]))
        f5.history = history(mid="<c5@mail.com>")
        f5.model_outputs = [yes_out]
        s5.races[key] = [lambda d, o: False if "sending" not in o else d[key][
            "processed_message_ids"].append("mid:c5b@mail.com")]
        r5 = a5.handle_reply(event(mid="<c5@mail.com>"))
        # c6 · another turn holds a fresh `sending` claim; an old one is ignored
        a6, f6, s6 = make()
        s6.put(key, their_thread(["mid:r1@mail.com"], sending={
            "by": "mid:other@mail.com", "at": _iso(now - timedelta(seconds=60))}))
        f6.history = history(mid="<c6@mail.com>")
        f6.model_outputs = [yes_out]
        r6 = a6.handle_reply(event(mid="<c6@mail.com>"))
        a6b, f6b, s6b = make()
        s6b.put(key, their_thread(["mid:r1@mail.com"], sending={
            "by": "mid:other@mail.com", "at": _iso(now - timedelta(minutes=11))}))
        f6b.history = history(mid="<c6b@mail.com>")
        f6b.model_outputs = [yes_out]
        r6b = a6b.handle_reply(event(mid="<c6b@mail.com>"))
        st6b = s6b.data.get(key) or {}
        # c7 · retries exhausted on the claim: a ⚠️ in the thread, no model call
        a7, f7, s7 = make()
        s7.put(key, their_thread(["mid:r1@mail.com"]))
        f7.history = history(mid="<c7@mail.com>")
        f7.model_outputs = [yes_out]
        s7.races[key] = [lambda d, o: d[key].update(n=d[key].get("n", 0) + 1)] * 4
        r7 = a7.handle_reply(event(mid="<c7@mail.com>"))
        warn7 = [c for c in f7.slack("chat.postMessage")
                 if c["body"].get("thread_ts") == "1759999999.000001"
                 and "Two updates hit this thread" in json.dumps(c["body"])]
        # c8 · two Send clicks at once: the second is a no-op
        a8, f8, s8 = make()
        f8.history = history(mid="<c8@mail.com>")
        f8.model_outputs = [question_out]
        r8 = a8.handle_reply(event(mid="<c8@mail.com>"))
        dk = a8.draft_key(r8.get("draft_id") or "x")
        s8.races[dk] = [lambda d, o: False if o.get("status") != "sending"
                        else d[dk].update(status="sending")]
        sends8 = len(f8.sends())
        r8b = a8.handle_action({"action": "send", "draft_id": r8.get("draft_id"), "user_name": "luka"})
        sends8b = len(f8.sends()) - sends8
        # c9 · a newer draft supersedes one a Send click just claimed: left alone
        a9, f9, s9 = make()
        f9.history = history(mid="<c9@mail.com>")
        f9.model_outputs = [question_out]
        r9 = a9.handle_reply(event(mid="<c9@mail.com>"))
        dk9 = a9.draft_key(r9.get("draft_id") or "x")
        s9.races[dk9] = [lambda d, o: d[dk9].update(status="sending")]
        deletes9 = len(f9.slack("chat.delete"))
        a9._mark_superseded(r9.get("draft_id"), REPLACED_BY_DRAFT)
        deletes9b = len(f9.slack("chat.delete")) - deletes9

    print("concurrency: conditional writes (2026-10-09)")
    _check("merge_state: counters add, lists keep both sides, untouched keys keep theirs, "
           "deleted keys go, nested dicts merge",
           merged == {"auto_sends": 3, "status": "b", "open_drafts": ["d2"],
                      "processed_message_ids": ["m1", "m3", "m2"], "last_sent_at": "t1",
                      "nested": {"x": 5, "y": 2}}, failures)
    _check("merge_state: a message id the other side already claimed raises ClaimTaken", dup_raised,
           failures)
    _check("put_state: a lost write re-reads, re-applies ours and keeps theirs; the caller's dict "
           "(and a nested dict it holds) is updated in place",
           reapplied == {"n": 2, "a": 9, "b": 2, "kept": {"z": 3}} and v == reapplied
           and held is v["kept"], failures)
    _check("put_state: 3 lost writes are retried; a 4th raises StateConflict, theirs kept", three_ok
           and exhausted, failures)
    _check("put_state: a create that loses (IfNoneMatch) raises at once, theirs untouched",
           create_raised, failures)
    _check("conditional writes off (fallback): last writer wins, as before",
           s_off.data["k"] == {"a": 2}, failures)
    _check("thread opened by another reply meanwhile: our parent deleted, the reply joins their "
           "thread and is answered once",
           r1.get("action") == "posted_in_thread" and r1.get("decision") == "auto_sent"
           and len(parents1) == 1 and ours_ts == ["1760000000.000001"]
           and st1.get("thread_ts") == "1759999999.000001"
           and st1.get("processed_message_ids") == ["mid:other@mail.com", "mid:c1@mail.com"]
           and len(in_theirs1) >= 2 and len(f1.sends()) == 1 and "sending" not in st1
           and st1.get("auto_sends") == 1, failures)
    _check("same message twice at once, no thread: the loser is a duplicate (parent deleted, no "
           "model call, no send)",
           r2.get("action") == "duplicate" and len(f2.slack("chat.delete")) == 1
           and not f2.model_calls() and not f2.sends(), failures)
    _check("same message twice at once, thread exists: the message-id claim dedupes (nothing "
           "posted, no model call)",
           r3.get("action") == "duplicate" and not f3.slack("chat.postMessage")
           and not f3.model_calls() and not f3.sends(), failures)
    _check("two replies a minute apart: the other turn sent while we drafted -> a draft, never a "
           "second send; their count kept",
           r4.get("decision") == "draft" and not f4.sends()
           and any("just went out" in g for g in r4.get("gate") or [])
           and st4.get("auto_sends") == 1 and "sending" not in st4
           and st4.get("open_drafts") == [r4.get("draft_id")], failures)
    _check("a newer reply claimed while we drafted -> a draft (\"they replied again\")",
           r5.get("decision") == "draft" and not f5.sends()
           and any("replied again" in g for g in r5.get("gate") or []), failures)
    _check("another turn's fresh `sending` claim -> a draft; one older than 10 min is ignored",
           r6.get("decision") == "draft" and not f6.sends()
           and any("going out in this thread right now" in g for g in r6.get("gate") or [])
           and r6b.get("decision") == "auto_sent" and len(f6b.sends()) == 1
           and "sending" not in st6b, failures)
    _check("retries exhausted: state_conflict, a short ⚠️ in the lead's thread, no model call",
           r7.get("action") == "state_conflict" and len(warn7) == 1 and not f7.model_calls(),
           failures)
    _check("two Send clicks at once: the second is a no-op (claimed), nothing sent",
           r8.get("decision") == "draft" and r8b.get("action") == "noop"
           and r8b.get("status") == "claimed" and sends8b == 0, failures)
    _check("superseding a draft a Send click just claimed leaves it alone (not deleted)",
           (s9.data.get(dk9) or {}).get("status") == "sending" and deletes9b == 0, failures)


def _selftest_send_hygiene(failures: list[str], make, event, history, yes_out: dict, sheet_cfg: dict,
                           out) -> None:
    """Send hygiene (2026-10-09): one sign-off whatever the model wrote, and
    replays / redrafts fill the lead's existing sheet row (Greg, John)."""
    import contextlib
    print("send hygiene (2026-10-09): one sign-off; replays and redrafts fill the lead's row")
    opening = "Amazing, thanks Dana."
    variants = ["Talk soon,\nLuka", "Best regards,\nLuka", "Thank you,\nLuka", "Luka", "-Luka",
                "Best,\nLuka Eric", "Best, Luka", "Cheers - Luka", "\u2014 Luka Eric", "Best regards,",
                "Talk to you soon,\nLuka", "Best,\nLuka", "Thanks,\n\nLuka.\n"]
    plain = [opening, "Thanks Dana, happy to help.", "Either way, I'll stop emailing.",
             "If not, no worries at all,\nand thanks again.", "Thanks Dana.\nThanks!"]
    _check("every sign-off the model writes is cut: compose leaves ONE 'Best,\\nLuka'",
           all(compose(f"{opening}\n\n{v}") == f"{opening}\n\n{SIGN_OFF}" for v in variants), failures)
    _check("...each counts as the model signing off; plain lines never do and are kept whole",
           all(wrote_signoff(f"{opening}\n{v}") for v in variants)
           and not any(wrote_signoff(t) for t in plain)
           and all(strip_signoff(t) == t.strip() for t in plain), failures)
    guards = lambda t, m: text_guards(t, intent="yes", asset_value="", allowed_links=set(),  # noqa: E731
                                      model_text=m)
    _check("text_guards: 'model wrote a sign-off' from the model's own lines (compose already cut it)",
           "model wrote a sign-off" in guards(compose(f"{opening}\nTalk soon,\nLuka"),
                                              f"{opening}\nTalk soon,\nLuka")
           and "model wrote a sign-off" not in guards(compose(opening), opening)
           and "model wrote a sign-off" not in guards(f"{opening}\n\n{SIGN_OFF}", None), failures)
    _check("a chase touch cuts it the same way: touch 4 ends on the stop line, no 'Luka'",
           chase_mod.finish_text("Last note from me.\n\nTalk soon,\nLuka", 4, "")
           == f"Last note from me.\n{chase_mod.STOP_LINE}", failures)

    def draft_of(agent, store, result) -> dict:
        return store.data.get(agent.draft_key(result.get("draft_id") or "x")) or {}

    camp, sales = "dev-fastreply/podcast/guest-invite", "dev-fastreply/sales/slow-listing"
    header = ["Date (ET)", "Lead", "Company", "Email", "Campaign", "Lane", "Their reply", "Type",
              "Our response", "How", "Sent at (ET)", "Minutes to reply", "Slack thread", "Status", "Notes"]

    def row(email: str, campaign: str, ours: str = "", notes: str = "") -> list:
        return ["2026-10-07 17:58", "Dana Podcast", "Dev Test Realty", email, campaign, "podcast",
                "Sure, sounds interesting.", "yes", ours, "not answered yet", "", "", "", "Open", notes]

    no_text = "No thanks, not interested right now."
    soft = {"kind": "soft_no", "reason": "", "timing": True, "why": "no reason given",
            "reply_text": "Totally fair, John. When would be a better time to check back?\n\n"
                          "Either way, I won't keep emailing.\n\nBest regards,\nLuka"}
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(out):
        # a clear yes whose model signed off itself: a draft, one sign-off, then Send
        a1, f1, s1 = make()
        f1.history = history()
        f1.model_outputs = [dict(yes_out, reply_text=yes_out["reply_text"] + "\n\nTalk soon,\nLuka Eric")]
        r1 = a1.handle_reply(event())
        d1 = draft_of(a1, s1, r1)
        sends1 = len(f1.sends())
        a1.handle_action({"action": "send", "draft_id": r1.get("draft_id"), "user_name": "luka"})
        body1 = html_to_text(((f1.sends() or [{}])[-1].get("body") or {}).get("email_body", ""),
                             cut_quotes=False)
        # an objection draft the model signed: the reason rides along, one sign-off
        a2, f2, s2 = make()
        f2.history = history(mid="<john1@x>", text=no_text)
        f2.model_outputs = [soft]
        r2 = a2.handle_reply(event(email="john@hifipm.com", text=no_text, mid="<john1@x>", cid="4102459",
                                   positive=False, needs=False, lead_name="John Hifi",
                                   reply_class={"type": "not_interested", "confidence": 0.9}))
        d2 = draft_of(a2, s2, r2)
        # a replay links the lead's existing, unanswered row (email any case + campaign)
        f_r = _Fakes()
        f_r.history = history()
        rev = replay_event(Smartlead(Http(f_r.opener), "k"), "lukaeric@naironapp.com", "4102456")
        a3, f3, s3 = make(**sheet_cfg)
        f3.history = history()
        f3.model_outputs = [yes_out]
        f3.sheet_values = [header, row("someone@else.com", camp),
                           row("LukaEric@naironapp.com", camp, notes="Podcast yes, needs the booking reply"),
                           row("lukaeric@naironapp.com", sales)]
        r3 = a3.handle_reply(rev)
        d3 = draft_of(a3, s3, r3)
        sent3 = a3.handle_action({"action": "send", "draft_id": r3.get("draft_id"), "user_name": "luka"})
        puts3 = [c for c in f3.sheet_calls() if ":append" not in c["url"] and c["body"]]
        # an answered row is never written over
        a4, f4, s4 = make(**sheet_cfg)
        f4.history = history()
        f4.model_outputs = [yes_out]
        f4.sheet_values = [header, row("lukaeric@naironapp.com", camp, ours="Amazing, thanks Dana.")]
        r4 = a4.handle_reply(rev)
        sent4 = a4.handle_action({"action": "send", "draft_id": r4.get("draft_id"), "user_name": "luka"})
        puts4 = [c for c in f4.sheet_calls() if ":append" not in c["url"] and c["body"]]
        # an objection replay (John): its row on the draft AND the objection
        f_o = _Fakes()
        f_o.history = history(text=no_text)
        rev_no = replay_event(Smartlead(Http(f_o.opener), "k"), "lukaeric@naironapp.com", "4102459",
                              objection=True)
        a5, f5, s5 = make(**sheet_cfg)
        f5.history = history(text=no_text)
        f5.model_outputs = [dict(soft, reply_text="Totally fair. When should I check back?\n\n"
                                                  "Either way, I won't keep emailing.")]
        f5.sheet_values = [header, row("lukaeric@naironapp.com", sales, notes="")]
        r5 = a5.handle_reply(rev_no)
        st5 = s5.data.get(a5.thread_key("lukaeric@naironapp.com")) or {}
        # a redraft of a replay's draft (no row then): the lead's row now
        a6, f6, s6 = make(**sheet_cfg)
        f6.history = history()
        f6.model_outputs = [yes_out, yes_out]
        r6a = a6.handle_reply(rev)
        f6.sheet_values = [header, row("lukaeric@naironapp.com", camp, notes="hand note")]
        r6 = a6.handle_reply({**rev, "redraft": True, "redraft_apply": True})
        d6 = draft_of(a6, s6, r6)
        puts6 = [c for c in f6.sheet_calls() if ":append" not in c["url"] and c["body"]]
        # the lookup failing never blocks the replay
        a7, f7, s7 = make(**sheet_cfg)
        f7.history = history()
        f7.model_outputs = [yes_out]
        f7.sheet_status = 500
        r7 = a7.handle_reply(rev)
    _check("a clear yes the model signed itself: a DRAFT, the only gate reason 'model wrote a sign-off'",
           r1.get("decision") == "draft" and r1.get("gate") == ["model wrote a sign-off"]
           and sends1 == 0, failures)
    _check("...its text has ONE sign-off ('Best,\\nLuka', no 'Talk soon', no 'Luka Eric')",
           d1.get("reply_text", "").endswith(f"Grab any time here: https://cal.com/nairon-dev-test/25min\n\n"
                                             f"{SIGN_OFF}")
           and "Talk soon" not in d1.get("reply_text", "") and "Luka Eric" not in d1.get("reply_text", ""),
           failures)
    _check("...and Send mails exactly that: one 'Best,' and one 'Luka' line in the email body",
           body1.count("Best,") == 1 and [ln.strip() for ln in body1.splitlines()].count("Luka") == 1
           and "Talk soon" not in body1, failures)
    _check("an objection draft the model signed: 'model wrote a sign-off' in the gate, one sign-off",
           r2.get("decision") == "draft" and "model wrote a sign-off" in r2.get("gate", [])
           and d2.get("reply_text", "").endswith("Either way, I won't keep emailing.\n\nBest,\nLuka")
           and "Best regards" not in d2.get("reply_text", ""), failures)
    _check("a replay adds no row but links the lead's existing one (email any case, same campaign): "
           "row 3, its Notes kept",
           r3.get("decision") == "draft" and f3.sheet_calls(":append") == [] and r3.get("sheet_row") == 3
           and d3.get("sheet_row") == 3 and d3.get("sheet_notes") == "Podcast yes, needs the booking reply",
           failures)
    _check("...Send fills I3:L3 only: sent text / 'sent by luka via Slack' / ET time / minutes",
           sent3.get("sheet_updated") is True and len(puts3) == 1
           and "%27Dev%20tests%27%21I3%3AL3" in puts3[0]["url"]
           and puts3[0]["body"]["values"][0][:2] == [d3.get("reply_text"), "sent by luka via Slack"]
           and len(puts3[0]["body"]["values"][0]) == 4, failures)
    _check("an answered row (Our response filled) is never linked or written over",
           r4.get("decision") == "draft" and not draft_of(a4, s4, r4).get("sheet_row")
           and sent4.get("action") == "sent" and sent4.get("sheet_updated") is None and puts4 == [], failures)
    _check("an objection replay (John): the row on the draft and on the objection (re-engaged note)",
           r5.get("action") == "objection_opened" and draft_of(a5, s5, r5).get("sheet_row") == 2
           and (st5.get("objection") or {}).get("sheet_row") == 2 and f5.sheet_calls(":append") == [],
           failures)
    _check("a redraft of a replay's draft (no row then): the lead's row shows the new DRAFT, "
           "'redrafted' added to its Notes",
           r6a.get("decision") == "draft" and r6.get("action") == "redrafted" and d6.get("sheet_row") == 2
           and any("%21I2%3AL2" in c["url"] and str(c["body"]["values"][0][0]).startswith("DRAFT: ")
                   for c in puts6)
           and any("%21O2%3AO2" in c["url"] and c["body"]["values"][0][0] == "hand note \u00b7 redrafted 2026-10-08"
                   for c in puts6), failures)
    _check("the sheet down (500): the replay still drafts, no row linked",
           r7.get("decision") == "draft" and not draft_of(a7, s7, r7).get("sheet_row"), failures)
    _check("column N (Status) is never written by any of these",
           not any("%21N" in c["url"] for f in (f3, f4, f5, f6) for c in f.sheet_calls()
                   if c["body"] and ":append" not in c["url"]), failures)


def selftest() -> list[str]:
    import contextlib
    import io
    import tempfile

    failures: list[str] = []
    key_slack, key_sl, key_or = "xoxb-selftest-SECRET", "sl-selftest-SECRET", "or-selftest-SECRET"
    reply_words = "Sure, sounds interesting. Happy to do it."
    now = datetime(2026, 10, 8, 7, 40, 0, tzinfo=timezone.utc)
    reply_at = now - timedelta(seconds=40)
    booking = "https://cal.com/nairon-dev-test/25min"
    video = "https://nairon.ai/dev-test-video"

    pack_dir = context_dir()
    logs: list[str] = []

    def make(**overrides) -> tuple[Agent, _Fakes, MemoryStore]:
        cfg = Config(bucket="b", prefix="dev/", channel="C-TEST", slack_token=key_slack,
                     smartlead_key=key_sl, openrouter_key=key_or, autosend=True,
                     send_delay_seconds=180, max_auto_sends=2,
                     assets={"tour_video_url": video, "calendars": {
                         "sales": {"team": "nairon-ai", "event": "nairon-demo-call",
                                   "link": "https://cal.com/team/nairon-ai/nairon-demo-call"},
                         "podcast": {"user": "luka-eric-vuqogn", "event": "podcast-guest-call",
                                     "link": booking},
                         "mentorship": {"user": "luka-eric-vuqogn", "event": "mentor-call",
                                        "link": "https://cal.com/luka-eric-vuqogn/mentor-call"},
                         "content": {"user": "luka-eric-vuqogn", "event": "content-advice-call",
                                     "link": "https://cal.com/luka-eric-vuqogn/content-advice-call"}}},
                     dev_fixtures=True, context_dir=pack_dir, reply_cc="luka-cc@naironai.com")
        cfg.cal_key = "cal-selftest-SECRET"   # the bookings check before any auto-booking
        for k, v in overrides.items():
            setattr(cfg, k, v)
        fakes, store = _Fakes(), MemoryStore()
        agent = Agent(cfg, store, opener=fakes.opener, now=lambda: now, sleep=lambda s: None,
                      log=logs.append)
        return agent, fakes, store

    def event(email="lukaeric@naironapp.com", mid="<r1@mail.com>", text=reply_words,
              positive=True, auto=False, cid="4102456", needs=None, **extra) -> dict:
        return {"lead_email": email, "lead_name": "Dana Podcast", "job_title": "Owner",
                "person_id": "dev-person-0", "company_id": "dev-company-0",
                "company_name": "Dev Test Realty", "enrollment_id": "dev-enrollment-0",
                "campaign_id": cid, "campaign_name": extra.pop("campaign_name", None),
                "reply_text": text, "reply_raw": f"<p>{text}</p>", "reply_time": _iso(reply_at),
                "smartlead": {"stats_id": "st-1", "message_id": mid, "lead_id": "4713616226",
                              "app_url": "https://app.smartlead.ai/app/master-inbox?x=1"},
                "reply_class": {"type": "interested", "confidence": 0.9,
                                "probabilities": {"interested": 0.9}},
                "is_positive": positive, "is_auto_reply": auto,
                "needs_reply": positive if needs is None else needs, **extra}

    def history(mid="<r1@mail.com>", text=reply_words, extra_sent_after=False) -> list[dict]:
        rows = [{"type": "SENT", "time": "2026-10-08T07:33:36.027Z", "stats_id": "st-1",
                 "message_id": "<s1@naironscale.com>", "subject": "guest on my podcast?",
                 "email_body": "<p>Hi Dana, it's a new show...</p><p>Best,<br>Luka</p>"},
                {"type": "REPLY", "time": _iso(reply_at), "stats_id": "st-1",
                 "message_id": mid, "subject": "Re: guest on my podcast?",
                 "email_body": f"<div>{text}</div><div class=\"gmail_quote\">On Wed Luka wrote:"
                               "<blockquote>Hi Dana, it's a new show</blockquote></div>"}]
        if extra_sent_after:
            rows.append({"type": "SENT", "time": _iso(now - timedelta(seconds=5)),
                         "stats_id": "st-1", "message_id": "<s2@naironscale.com>",
                         "email_body": "<p>Thanks!</p>"})
        return rows

    # The model writes no sign-off (its contract); one it writes anyway makes
    # a draft ("model wrote a sign-off", 2026-10-09; `_selftest_signoff`).
    yes_out = {"intent": "yes", "auto_send_ok": True, "reason": "clear yes to the recording",
               "reply_text": f"Amazing, thanks Dana.\n\nGrab any time here: {booking}",
               "follow_up_date": None, "offer_times": False, "booking": {"kind": "none"}}
    question_out = {"intent": "question", "auto_send_ok": False, "reason": "asks about format",
                    "reply_text": "Good question, Luka will come back on that.",
                    "follow_up_date": None, "offer_times": False, "booking": {"kind": "none"}}

    out = io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(out):
        # 1 · first positive reply: thread opened + auto-send
        a1, f1, s1 = make()
        f1.history = history()
        f1.model_outputs = [yes_out]
        r1 = a1.handle_reply(event())
        st1 = s1.data.get("dev/reply-threads/lukaeric%40naironapp.com.json") or {}
        posts1 = f1.slack("chat.postMessage")
        send1 = (f1.sends() or [{}])[0].get("body") or {}
        # 2 · question -> draft with a Send button
        a2, f2, s2 = make()
        f2.history = history()
        f2.model_outputs = [question_out]
        r2 = a2.handle_reply(event())
        sends_after_r2 = len(f2.sends())
        draft_posts = [p for p in f2.slack("chat.postMessage")
                       if any(b.get("type") == "actions" for b in p["body"]["blocks"])]
        drafts2 = {k: v for k, v in s2.data.items() if "/reply-drafts/" in k}
        # 3 · follow-up reply, any class, in the existing thread
        f1.history = history() + [{"type": "REPLY", "time": _iso(now), "stats_id": "st-1",
                                   "message_id": "<r2@mail.com>",
                                   "email_body": "<p>Actually what is the format?</p>"}]
        f1.model_outputs = [question_out]
        calls_before = len(f1.calls)
        r3 = a1.handle_reply(event(mid="<r2@mail.com>", text="Actually what is the format?",
                                   positive=False))
        posts3 = [c for c in f1.calls[calls_before:] if c["url"].endswith("chat.postMessage")]
        # 4 · auto-reply in the thread: posted, never answered
        model_before = len(f1.model_calls())
        calls_before = len(f1.calls)
        r4 = a1.handle_reply(event(mid="<r3@mail.com>", text="I am out of office until Monday.",
                                   positive=False, auto=True))
        posts4 = [c for c in f1.calls[calls_before:] if c["url"].endswith("chat.postMessage")]
        model_after4 = len(f1.model_calls())
        # 5 · non-positive with no thread: nothing at all
        a5, f5, s5 = make()
        r5 = a5.handle_reply(event(email="luka.eric@naironapp.com", positive=False,
                                   reply_class={"type": "bounce_or_block", "confidence": 0.9}))
        # 6 · duplicate delivery: no-op
        calls_before = len(f1.calls)
        r6 = a1.handle_reply(event())
        calls6 = len(f1.calls) - calls_before
        # 7 · auto-send cap reached -> draft
        a7, f7, s7 = make()
        s7.put(a7.thread_key("lukaeric@naironapp.com"),
               {"channel": "C-TEST", "thread_ts": "1.1", "lead_email": "lukaeric@naironapp.com",
                "auto_sends": 2, "processed_message_ids": []})
        f7.history = history(mid="<r9@mail.com>")
        f7.model_outputs = [yes_out]
        r7 = a7.handle_reply(event(mid="<r9@mail.com>"))
        # 8 · kill switch off -> draft
        a8, f8, _ = make(autosend=False)
        f8.history = history()
        f8.model_outputs = [yes_out]
        r8 = a8.handle_reply(event())
        # 9 · missing asset -> draft (sales lane, no video configured)
        a9, f9, _ = make(assets={"booking_link": booking})
        f9.history = history()
        f9.model_outputs = [dict(yes_out, reply_text="Thanks Sam, here it is.\n\nBest,\nLuka")]
        r9 = a9.handle_reply(event(email="luka.eric@naironapp.com", cid="4102459"))
        # 10 · model failure -> failure message in the thread
        a10, f10, _ = make()
        f10.history = history()
        f10.model_outputs = [{"status": 500}]
        r10 = a10.handle_reply(event())
        a10b, f10b, _ = make()
        f10b.history = history()
        f10b.model_outputs = ["this is not json"]
        r10b = a10b.handle_reply(event())
        # 10c · Smartlead thread unreadable -> failure message, model never called
        a10c, f10c, _ = make()
        f10c.history_status = 404
        r10c = a10c.handle_reply(event())
        # 11 · Send action -> sent + update
        draft_id = r2.get("draft_id")
        sends_before = len(f2.sends())
        r11 = a2.handle_action({"type": "block_actions", "user": {"id": "U1", "name": "luka"},
                                "actions": [{"action_id": SEND_ACTION_ID, "value": draft_id}]})
        send11 = f2.sends()[sends_before:]
        updates11 = f2.slack("chat.update")
        draft_after = s2.data.get(a2.draft_key(draft_id or "x")) or {}
        # 12 · Send twice -> second is a no-op
        sends_before = len(f2.sends())
        r12 = a2.handle_action({"action": "send", "draft_id": draft_id, "user_name": "luka"})
        sends12 = len(f2.sends()) - sends_before
        # guards: already answered, em dash, unknown link, old reply sends now
        a13, f13, _ = make()
        f13.history = history(extra_sent_after=True)
        f13.model_outputs = [yes_out]
        r13 = a13.handle_reply(event())
        a14, f14, _ = make()
        f14.history = history()
        f14.model_outputs = [dict(yes_out, reply_text=f"Amazing — here: {booking}\n\nBest,\nLuka")]
        r14 = a14.handle_reply(event())
        a15, f15, _ = make()
        f15.history = history()
        f15.model_outputs = [dict(yes_out, reply_text=f"Here: {booking} and https://evil.example/x"
                                                      "\n\nBest,\nLuka")]
        r15 = a15.handle_reply(event())
        a16, f16, _ = make()
        old = now - timedelta(minutes=30)
        f16.history = [dict(h, time=_iso(old if h["type"] == "REPLY" else old - timedelta(hours=1)))
                       for h in history()]
        f16.model_outputs = [yes_out]
        r16 = a16.handle_reply(event(reply_time=_iso(old)))
        send16 = (f16.sends() or [{}])[0].get("body") or {}
        # history out of order with one of our replies still queued (time null)
        a20, f20, _ = make()
        f20.history = [{"type": "SENT", "time": None, "stats_id": "st-1",
                        "message_id": "<st-1-slt@getnairon.com>", "email_body": "<p>Queued</p>"}] \
            + list(reversed(history()))
        f20.model_outputs = [yes_out]
        r20 = a20.handle_reply(event())
        user20 = ((f20.model_calls() or [{}])[0].get("body") or {}).get("messages", [{}, {}])[1] \
            .get("content", "")
        # delay 0 (the default): no scheduled_time at all
        a21, f21, _ = make(send_delay_seconds=0)
        f21.history = history()
        f21.model_outputs = [yes_out]
        r21 = a21.handle_reply(event())
        send21 = (f21.sends() or [{}])[0].get("body") or {}
        # a question with no thread: opens one, drafts, never auto-sends,
        # even when the model calls it a clear yes (Luka, 2026-10-08)
        sam_q = "What does it cost after the 30 days, and does it plug into AppFolio?"
        a22, f22, s22 = make()
        f22.history = history(text=sam_q)
        f22.model_outputs = [dict(yes_out, reply_text=f"Thanks Sam, video: {video}\n\nBest,\nLuka")]
        r22 = a22.handle_reply(event(email="luka.eric@naironapp.com", cid="4102459", text=sam_q,
                                     positive=False, needs=True,
                                     reply_class={"type": "question", "confidence": 0.9,
                                                  "probabilities": {"question": 0.9}}))
        posts22 = f22.slack("chat.postMessage")
        # a question inside an existing thread: posted + drafted
        f1.history = history() + [{"type": "REPLY", "time": _iso(now), "stats_id": "st-1",
                                   "message_id": "<r5@mail.com>", "email_body": f"<p>{sam_q}</p>"}]
        f1.model_outputs = [dict(yes_out)]
        sends_before23 = len(f1.sends())
        calls_before = len(f1.calls)
        r23 = a1.handle_reply(event(mid="<r5@mail.com>", text=sam_q, positive=False, needs=True))
        posts23 = [c for c in f1.calls[calls_before:] if c["url"].endswith("chat.postMessage")]
        # a second positive reply inside the 3-minute window: our first
        # answer is still queued (SENT, time null), so this one drafts
        a24, f24, _ = make()
        f24.history = history()
        f24.model_outputs = [yes_out, yes_out]
        r24a = a24.handle_reply(event())
        f24.history = history() + [
            {"type": "SENT", "time": None, "stats_id": "st-1",
             "message_id": "<st-1-slt@getnairon.com>", "email_body": "<p>Amazing</p>"},
            {"type": "REPLY", "time": _iso(now), "stats_id": "st-1",
             "message_id": "<r7@mail.com>", "email_body": "<p>Also happy to bring my COO.</p>"}]
        r24b = a24.handle_reply(event(mid="<r7@mail.com>", text="Also happy to bring my COO."))
        # ---- the availability block (code-rendered) and per-lane calendars
        def yes(text, **extra):
            return dict(yes_out, reply_text=text, **extra)

        a25, f25, s25 = make()
        f25.history = history()
        f25.model_outputs = [yes("Amazing, thanks Dana. Would love to have you on.", offer_times=True)]
        r25 = a25.handle_reply(event())
        send25 = (f25.sends() or [{}])[0].get("body") or {}
        user25 = ((f25.model_calls() or [{}])[0].get("body") or {}).get("messages", [{}, {}])[1] \
            .get("content", "")
        state25 = s25.data.get(a25.thread_key("lukaeric@naironapp.com")) or {}
        a26, f26, _ = make()
        f26.cal_status = 500
        f26.history = history()
        f26.model_outputs = [yes("Amazing, thanks Dana.", offer_times=True)]
        r26 = a26.handle_reply(event())
        send26 = (f26.sends() or [{}])[0].get("body") or {}
        a27, f27, _ = make()
        f27.history = history()
        f27.model_outputs = [yes("Great. How about Wed at 4pm?", offer_times=True)]
        r27 = a27.handle_reply(event())
        a28, f28, _ = make()
        f28.history = history(text="Tuesday 9 works for me.")
        f28.model_outputs = [yes_out]
        r28 = a28.handle_reply(event(text="Tuesday 9 works for me."))
        a29, f29, _ = make()
        f29.history = history(text="Sure, how about the afternoon of the 14th?")
        f29.model_outputs = [dict(yes_out, booking={"kind": "new_time_no_tz", "start_local": None,
                                                    "tz": None, "day": None})]
        r29 = a29.handle_reply(event(text="Sure, how about the afternoon of the 14th?"))
        lane_runs = {}
        for lane, cid, mail in (("sales", "4102459", "luka.eric@naironapp.com"),
                                ("mentorship", "4102460", "lukaeric@naironteam.com"),
                                ("content", "4102461", "lukaeric+c@naironapp.com")):
            a_, f_, _s = make()
            f_.history = history()
            f_.model_outputs = [yes("Thanks, happy to.", offer_times=True)]
            r_ = a_.handle_reply(event(email=mail, cid=cid))
            lane_runs[lane] = (r_, f_.cal_queries[:1], (f_.sends() or [{}])[0].get("body") or {})
        a30v, f30v, _ = make()
        f30v.history = history()
        f30v.model_outputs = [yes(f"Here's the short video of it booking a tour: {video}")]
        r30v = a30v.handle_reply(event(email="luka.eric@naironapp.com", cid="4102459"))
        # ...the same with the REPO assets.json (the live video, Luka 2026-10-09): configured, so it auto-sends
        repo_video = str(load_assets(pack_dir).get("tour_video_url") or "")
        a30r, f30r, _ = make(assets=load_assets(pack_dir))
        f30r.history = history()
        f30r.model_outputs = [yes(f"Here's the short video of it booking a tour: {repo_video}")]
        r30r = a30r.handle_reply(event(email="luka.eric@naironapp.com", cid="4102459"))

        # ---- booking (REPLY_AUTOBOOK on; fakes only, the live contract is the orchestrator's)
        def booking_out(kind, start=None, tz=None, day=None):
            return dict(yes_out, reply_text="Perfect.", booking={"kind": kind, "start_local": start,
                                                                  "tz": tz, "day": day})

        def book_run(out, *, mail="lukaeric@naironapp.com", cid="4102456", response=None,
                     text="Monday 9am works for me."):
            a_, f_, s_ = make(autobook=True)
            if response is not None:
                f_.book_response = response
            f_.history = history(text=text)
            f_.model_outputs = [out]
            r_ = a_.handle_reply(event(email=mail, cid=cid, text=text))
            return a_, f_, s_, r_

        aB1, fB1, sB1, rB1 = book_run(booking_out("offered_range_time", "2026-10-12T09:00",
                                                  "America/New_York"))
        bodyB1 = (fB1.bookings or [{}])[0]
        sendB1 = (fB1.sends() or [{}])[0].get("body") or {}
        stateB1 = sB1.data.get(aB1.thread_key("lukaeric@naironapp.com")) or {}
        # genuinely inside an open range (12:15, off the slot grid) but Cal.com refuses: "taken"
        aB2, fB2, _, rB2 = book_run(booking_out("offered_range_time", "2026-10-12T12:15",
                                                "America/New_York"),
                                    response=(409, {"status": "error", "error": {"message": "taken"}}))
        sendB2 = (fB2.sends() or [{}])[0].get("body") or {}
        aB3, fB3, _, rB3 = book_run(booking_out("offered_range_time", "2026-10-12T09:00",
                                                "America/New_York"),
                                    response=(409, {"status": "error", "error": {"message": "taken"}}))
        aB4, fB4, _, rB4 = book_run(booking_out("offered_range_time", "2026-10-12T09:00",
                                                "America/New_York"),
                                    response=(201, {"status": "success", "data": {"status": "pending"}}))
        aB5, fB5, _, rB5 = book_run(booking_out("offered_range_time", "2026-10-12T09:00",
                                                "America/New_York"), response=TimeoutError("slow"))
        aB6, fB6, _, rB6 = book_run(booking_out("offered_day_no_time", day="2026-10-12"),
                                    text="Monday works.")
        sendB6 = (fB6.sends() or [{}])[0].get("body") or {}
        aB7, fB7, _, rB7 = book_run(booking_out("new_time_with_tz", "2026-10-12T08:30", "America/Chicago"),
                                    text="Monday 8:30am Central works.")
        aB8, fB8, sB8, rB8 = book_run(booking_out("new_time_no_tz", "2026-10-12T09:30"),
                                      text="Monday 9:30 works.")
        draftB8 = dict(sB8.data.get(aB8.draft_key(rB8.get("draft_id") or "x")) or {})
        booked_before_B8 = len(fB8.bookings)
        postB8 = next((p_ for p_ in fB8.slack("chat.postMessage")
                       if any(b.get("type") == "actions" for b in p_["body"]["blocks"])), {"body": {"blocks": []}})
        buttonsB8 = [e.get("action_id") for b in postB8["body"]["blocks"] if b.get("type") == "actions"
                     for e in b["elements"]]
        clickB8 = aB8.handle_action({"type": "block_actions", "user": {"name": "luka"},
                                     "actions": [{"action_id": BOOK_ACTION_ID, "value": rB8.get("draft_id")}]})
        sendB8 = (fB8.sends() or [{}])[0].get("body") or {}
        aB9, fB9, sB9, rB9 = book_run(booking_out("new_time_no_tz", "2026-10-12T09:30"),
                                      text="Monday 9:30 works.")
        fB9.book_response = (409, {"status": "error"})
        clickB9 = aB9.handle_action({"action": "send", "draft_id": rB9.get("draft_id"), "user_name": "luka"})
        draftB9 = sB9.data.get(aB9.draft_key(rB9.get("draft_id") or "x")) or {}
        aB10, fB10, _, rB10 = book_run(booking_out("their_calendar_link"),
                                       text="Grab a time on mine: https://calendly.com/x")
        aB11, fB11, _, rB11 = book_run(booking_out("cancel_or_reschedule"), text="Can we move Monday?")
        aB12, fB12, _, rB12 = book_run(booking_out("offered_range_time", "2026-10-12T09:00",
                                                   "America/New_York"),
                                       mail="luka.eric@naironapp.com", cid="4102459")
        fB13 = _Fakes()
        cancelled = cal_mod.Cal(Http(fB13.opener)).cancel("uid-1", "selftest")

        # ---- booking fixes (2026-10-09)
        def fix_run(out, text, *, cfg=None, existing=None, **extra):
            a_, f_, s_ = make(autobook=True, **(cfg or {}))
            f_.cal_existing = list(existing or [])
            f_.history = history(text=text)
            f_.model_outputs = [out]
            r_ = a_.handle_reply(event(text=text, **extra))
            return a_, f_, s_, r_

        def draft_of(store, agent, result) -> dict:
            return store.data.get(agent.draft_key(result.get("draft_id") or "x")) or {}

        def buttons(fakes) -> list:
            return [e.get("action_id") for p_ in fakes.slack("chat.postMessage")
                    for b in p_["body"].get("blocks") or [] if b.get("type") == "actions"
                    for e in b["elements"]]

        def theirs(start, status="accepted", email="lukaeric@naironapp.com", uid="link-1"):
            end = (_parse_time(start) + timedelta(minutes=20)).strftime("%Y-%m-%dT%H:%M:%S.000Z")
            return {"uid": uid, "status": status, "start": start, "end": end,
                    "attendees": [{"name": "Dana", "email": email}]}

        # 1 · a question with a time never books or sends: a Book it draft
        question_time = dict(booking_out("new_time_with_tz", "2026-10-13T14:00", "America/New_York"),
                             intent="question", auto_send_ok=False,
                             reply_text="I'm Luka, I run Nairon. We answer every rental lead in seconds.")
        aF1, fF1, sF1, rF1 = fix_run(question_time, "Who are you? Tue 2pm ET works", is_question=True)
        draftF1 = draft_of(sF1, aF1, rF1)
        booked_before_F1, sends_before_F1 = len(fF1.bookings), len(fF1.sends())
        lookups_before_F1 = len(fF1.booking_lookups)
        clickF1 = aF1.handle_action({"type": "block_actions", "user": {"name": "luka"},
                                     "actions": [{"action_id": BOOK_ACTION_ID, "value": rF1.get("draft_id")}]})
        sendF1 = (fF1.sends() or [{}])[0].get("body") or {}
        # 2 · a non-positive reply in a thread names a time: a Book it draft too
        aF2, fF2, sF2 = make(autobook=True)
        fF2.history = history()
        fF2.model_outputs = [yes_out]
        aF2.handle_reply(event())                                          # thread + auto-send
        fF2.history = history(mid="<rf2@mail.com>", text="Not sure yet. Maybe Mon 9am ET?")
        fF2.model_outputs = [booking_out("offered_range_time", "2026-10-12T09:00", "America/New_York")]
        rF2 = aF2.handle_reply(event(mid="<rf2@mail.com>", text="Not sure yet. Maybe Mon 9am ET?",
                                     positive=False, needs=False,
                                     reply_class={"type": "other_human", "confidence": 0.7}))
        # 3 · 12:15 inside 12:00-12:30 is free: booked at 12:15 (was a false "taken")
        aF3, fF3, sF3, rF3 = fix_run(booking_out("offered_range_time", "2026-10-12T12:15",
                                                 "America/New_York"), "Monday 12:15 works.")
        # 4 · 4pm, after Monday's 3pm close: a draft with that day's ranges, never "taken"
        aF4, fF4, sF4, rF4 = fix_run(booking_out("offered_range_time", "2026-10-12T16:00",
                                                 "America/New_York"), "Monday 4pm works.")
        # 5 · a Saturday time (no slots that day): a draft with the next days
        aF5, fF5, sF5, rF5 = fix_run(booking_out("new_time_with_tz", "2026-10-10T10:00",
                                                 "America/New_York"), "Saturday 10am ET?")
        # 6 · "Saturday works" (a day, no time, no slots): a draft, not "taken"
        aF6, fF6, sF6, rF6 = fix_run(booking_out("offered_day_no_time", day="2026-10-10"),
                                     "Saturday works.")
        # 7 · they already booked through the link: nothing booked, a draft
        aF7, fF7, sF7, rF7 = fix_run(
            booking_out("offered_range_time", "2026-10-12T09:00", "America/New_York"),
            "Monday 9am works.", existing=[theirs("2026-10-05T14:00:00.000Z", uid="p"),    # past
                                           theirs("2026-10-12T15:00:00.000Z", "cancelled", uid="c"),
                                           theirs("2026-10-13T14:00:00.000Z", uid="link-1")])
        # 8 · no CAL_API_KEY: the check can't run, so nothing auto-books (Book it draft)
        aF8, fF8, sF8, rF8 = fix_run(booking_out("offered_range_time", "2026-10-12T09:00",
                                                 "America/New_York"), "Monday 9am works.",
                                     cfg={"cal_key": ""})
        # 9 · Book it after they booked through the link: refused, nothing sent
        aF9, fF9, sF9, rF9 = fix_run(booking_out("new_time_no_tz", "2026-10-12T09:30"),
                                     "Monday 9:30 works.")
        fF9.cal_existing = [theirs("2026-10-12T13:30:00.000Z")]
        clickF9 = aF9.handle_action({"action": "send", "draft_id": rF9.get("draft_id"), "user_name": "luka"})
        draftF9 = draft_of(sF9, aF9, rF9)
        # 10 · they booked the same time they name: "all set", still nothing booked
        aF10, fF10, sF10, rF10 = fix_run(
            booking_out("offered_range_time", "2026-10-12T09:00", "America/New_York"),
            "Booked Monday 9am!", existing=[theirs("2026-10-12T13:00:00.000Z")])
        # the reply sheet: one row per reply, Status never written, Send fills I-L
        sheet_cfg = dict(sheet_id="SHEET-1", sheet_tab="Dev tests", gsheets_client_id="cid-1",
                         gsheets_client_secret="gs-SECRET-xyz", gsheets_refresh_token="rt-SECRET-abc")
        _TOKEN_CACHE.clear()
        a30, f30, s30 = make(**sheet_cfg)
        f30.history = history()
        f30.model_outputs = [yes_out]
        r30 = a30.handle_reply(event())                                   # auto (scheduled)
        q30 = a30.handle_reply(event(email="luka.eric@naironapp.com", positive=False,
                                     reply_class={"type": "bounce_or_block", "confidence": 0.9}))
        f30.history = history() + [{"type": "REPLY", "time": _iso(now), "stats_id": "st-1",
                                    "message_id": "<r8@mail.com>", "email_body": "<p>OOO</p>"}]
        o30 = a30.handle_reply(event(mid="<r8@mail.com>", text="Out of office until Monday.",
                                     positive=False, auto=True,
                                     reply_class={"type": "out_of_office", "confidence": 0.95}))
        f30.history = history() + [{"type": "REPLY", "time": _iso(now), "stats_id": "st-1",
                                    "message_id": "<r9q@mail.com>",
                                    "email_body": "<p>What's the format?</p>"}]
        f30.model_outputs = [question_out]
        d30 = a30.handle_reply(event(mid="<r9q@mail.com>", text="What's the format?",
                                     positive=False, needs=True))
        dup30 = a30.handle_reply(event(mid="<r9q@mail.com>", text="What's the format?",
                                       positive=False, needs=True))
        appends30 = f30.sheet_calls(":append")
        rows30 = [c["body"]["values"][0] for c in appends30]
        draft30 = s30.data.get(a30.draft_key(d30.get("draft_id") or "x")) or {}
        sent30 = a30.handle_action({"action": "send", "draft_id": d30.get("draft_id"),
                                    "user_name": "luka"})
        updates30 = [c for c in f30.sheet_calls() if ":append" not in c["url"]]
        # a broken token (invalid_grant) or a sheet outage never blocks a reply
        _TOKEN_CACHE.clear()
        a31, f31, _ = make(**sheet_cfg)
        f31.token_error = "invalid_grant"
        f31.history = history()
        f31.model_outputs = [yes_out]
        r31 = a31.handle_reply(event())
        a32, f32, _ = make(**sheet_cfg)
        f32.sheet_status = 500
        f32.history = history()
        f32.model_outputs = [yes_out]
        r32 = a32.handle_reply(event())
        a33, f33, _ = make()                                              # sheet not configured
        f33.history = history()
        f33.model_outputs = [yes_out]
        r33 = a33.handle_reply(event())
        # prod CRM path (no DEV_FIXTURES): Attio, read-only, for a known person
        class _ReadOnlyAttio:
            dry_run = True

            def __init__(self):
                self.reads, self.writes = [], []
                self.records = {
                    ("people", "p-1"): {"values": {
                        "name": [{"full_name": "Pat Prod"}], "job_title": [{"value": "Owner"}],
                        "email_addresses": [{"email_address": "pat@prodpm.com"}],
                        "persona": [{"option": {"title": "C-suite"}}],
                        "created_at": [{"value": "2026-01-01"}],
                        "send_vars": [{"value": '{"listing_name": "Elm St 2BR"}'}]}},
                    ("companies", "c-1"): {"values": {
                        "name": [{"value": "Prod PM Co"}], "domains": [{"domain": "prodpm.com"}],
                        "niche": [{"option": {"title": "Property Management"}},
                                  {"option": {"title": "Real Estate Brokerage"}}]}},
                    ("campaign_enrollments", "e-1"): {"values": {
                        "campaign_name": [{"value": "podcast/Leasing/L4/C-suite/11-250/guest-invite"}],
                        "outcome": [{"option": {"title": "Active"}}]}}}

            def by_ids(self, obj, ids):
                self.reads.append((obj, list(ids)))
                return {i: self.records[(obj, i)] for i in ids if (obj, i) in self.records}

            def merge(self, *a, **k):
                self.writes.append(("merge", a))

            def create(self, *a, **k):
                self.writes.append(("create", a))

            def append_multiselect(self, *a, **k):
                self.writes.append(("append", a))

            def _request(self, method, *a, **k):
                self.writes.append((method, a))

        ro = _ReadOnlyAttio()
        prod_ev = event(email="pat@prodpm.com", person_id="p-1", company_id="c-1",
                        enrollment_id="e-1", lead_name="Pat Prod", company_name="Prod PM Co",
                        campaign_name="podcast/Leasing/L4/C-suite/11-250/guest-invite")
        crm_out = attio_crm(prod_ev, attio=ro)
        a34, f34, _ = make(dev_fixtures=False)
        default_crm_is_attio = a34.crm is attio_crm
        a34.crm = lambda ev: attio_crm(ev, attio=ro)
        f34.history = history()
        f34.model_outputs = [yes_out]
        r34 = a34.handle_reply(prod_ev)
        user34 = ((f34.model_calls() or [{}])[0].get("body") or {}).get("messages", [{}, {}])[1] \
            .get("content", "")
        # one open draft per thread (Luka, 2026-10-08: Sam's thread had two
        # live drafts; clicking the old one would have sent a stale reply)
        a35, f35, s35 = make(**sheet_cfg)
        f35.history = history(text="How does the setup work?")
        f35.model_outputs = [question_out, dict(question_out, reason="wants the video")]
        rA = a35.handle_reply(event(mid="<qa@mail.com>", text="How does the setup work?",
                                    positive=False, needs=True))
        d1 = rA.get("draft_id")
        d1_ts = (s35.data.get(a35.draft_key(d1 or "x")) or {}).get("message_ts")
        draft_header = next((p["body"]["blocks"][0]["text"]["text"] for p in f35.slack("chat.postMessage")
                             if any(b.get("type") == "actions" for b in p["body"]["blocks"])), "")
        f35.history = history(text="How does the setup work?") + [
            {"type": "REPLY", "time": _iso(now), "stats_id": "st-1", "message_id": "<qb@mail.com>",
             "email_body": "<p>Also, send me the video?</p>"}]
        calls_b = len(f35.calls)
        rB = a35.handle_reply(event(mid="<qb@mail.com>", text="Also, send me the video?",
                                    positive=False, needs=True))
        d2 = rB.get("draft_id")
        upd_b = [c for c in f35.calls[calls_b:] if c["url"].endswith("chat.update")
                 and c["body"].get("ts") == d1_ts]
        del_b = [c for c in f35.calls[calls_b:] if c["url"].endswith("chat.delete")
                 and c["body"].get("ts") == d1_ts]
        j_b = [c for c in f35.calls[calls_b:] if c["url"].startswith(SHEETS_API)
               and ":append" not in c["url"]]
        thread35 = s35.data.get(a35.thread_key("lukaeric@naironapp.com")) or {}
        sends_b = len(f35.sends())
        rS = a35.handle_action({"action": "send", "draft_id": d2, "user_name": "luka"})
        thread35b = s35.data.get(a35.thread_key("lukaeric@naironapp.com")) or {}
        sends_s = len(f35.sends())
        calls_c = len(f35.calls)
        rC = a35.handle_action({"type": "block_actions", "user": {"name": "luka"},
                                "actions": [{"action_id": SEND_ACTION_ID, "value": d1}]})
        click_calls = f35.calls[calls_c:]
        # Edit (Luka, 2026-10-13): the modal fills with the draft (no sign-off),
        # Save changes what Send sends, re-renders with an "Edited by" line, and
        # keeps the edit under reply-edits/ for review in bulk.
        aE, fE, sE = make()
        fE.history = history(text="How does the setup work?")
        fE.model_outputs = [question_out]
        rE = aE.handle_reply(event(mid="<ed1@mail.com>", text="How does the setup work?",
                                   positive=False, needs=True))
        dE = rE.get("draft_id") or "x"
        draftE = dict(sE.data.get(aE.draft_key(dE)) or {})
        postE = next((p_ for p_ in fE.slack("chat.postMessage")
                      if any(b.get("type") == "actions" for b in p_["body"]["blocks"])), {"body": {"blocks": []}})
        edit_buttons = [e.get("action_id") for b in postE["body"]["blocks"] if b.get("type") == "actions"
                        for e in b.get("elements", [])]
        rOpen = aE.handle_action({"type": "block_actions", "user": {"name": "luka"}, "view_id": "V1",
                                  "actions": [{"action_id": EDIT_ACTION_ID, "value": dE}]})
        opened = ((fE.slack("views.update") or [{}])[-1].get("body") or {})
        initial = ((((opened.get("view") or {}).get("blocks") or [{}, {}])[1].get("element")) or {}) \
            .get("initial_value", "")
        paras = edit_body(draftE.get("reply_text") or "").split("\n\n")
        new_body = "\n\n".join(paras[1:]) if len(paras) > 1 else "Edited."
        calls_e = len(fE.calls)
        rSave = aE.handle_action({"type": "view_submission", "user": {"name": "luka"}, "draft_id": dE,
                                  "text": new_body.replace("\n", "\r\n")})
        draftE2 = dict(sE.data.get(aE.draft_key(dE)) or {})
        updE = [c for c in fE.calls[calls_e:] if c["url"].endswith("chat.update")]
        updE_text = json.dumps((updE or [{}])[-1].get("body") or {})
        listedE = aE.list_edits()
        rSendE = aE.handle_action({"action": "send", "draft_id": dE, "user_name": "luka"})
        sentE = str((((fE.sends() or [{}])[-1]).get("body") or {}).get("email_body") or "")
        rLate = aE.handle_action({"type": "view_submission", "user": {"name": "luka"}, "draft_id": dE,
                                  "text": "Too late."})
        _check("Edit: every draft carries Send, then Edit; the button opens the modal filled with the draft "
               "without 'Best, Luka'",
               edit_buttons[:2] == [SEND_ACTION_ID, EDIT_ACTION_ID] and rOpen.get("action") == "edit_opened"
               and opened.get("view_id") == "V1" and initial == edit_body(draftE.get("reply_text") or "")
               and not initial.endswith("Luka") and (opened.get("view") or {}).get("private_metadata") == dE,
               failures)
        _check("Edit Save: the draft (what Send sends) becomes Luka's text + 'Best, Luka', the message is "
               "re-rendered with 'Edited by luka' and keeps Send + Edit; the edit is kept with its removed line",
               rSave.get("action") == "edited" and draftE2.get("reply_text") == edited_text(new_body)
               and draftE2["reply_text"].endswith("\n\n" + SIGN_OFF) and "\r" not in draftE2["reply_text"]
               and "Edited by luka" in updE_text and EDIT_ACTION_ID in updE_text and SEND_ACTION_ID in updE_text
               and len(listedE) == 1 and listedE[0].get("removed") == [paras[0]]
               and listedE[0].get("before") == draftE.get("reply_text")
               and listedE[0].get("after") == draftE2.get("reply_text") and listedE[0].get("by") == "luka",
               failures)
        _check("Edit then Send: Smartlead gets the edited text; an edit after the send is refused, nothing changed",
               rSendE.get("action") == "sent" and text_to_html(draftE2.get("reply_text") or "") in sentE
               and text_to_html(paras[0]) not in sentE and rLate.get("action") == "noop"
               and (sE.data.get(aE.draft_key(dE)) or {}).get("reply_text") == draftE2.get("reply_text"),
               failures)
        aT, fT, sT = make()
        fT.history = history()
        fT.model_outputs = [dict(yes_out, auto_send_ok=False), dict(yes_out, auto_send_ok=False)]
        labelsT, linkT = ["Thu Oct 15, 1-3pm ET", "Mon Oct 19, 1-3pm ET"], "https://cal.com/x/y"
        blockT = cal_mod.block_text(labelsT, linkT)
        offeredT = {"days": [{"label": x, "ranges": [["2026-10-15T17:00:00Z", "2026-10-15T19:00:00Z"]]}
                             for x in labelsT], "link": linkT, "calendar": None}

        def with_times(mid: str) -> str:
            r_ = aT.handle_reply(event(mid=mid))
            d_ = r_.get("draft_id") or "x"
            rec_ = dict(sT.data.get(aT.draft_key(d_)) or {})
            rec_.update(reply_text=f"Thanks Dana.\n\n{blockT}\n\n{SIGN_OFF}", offered=offeredT)
            sT.data[aT.draft_key(d_)] = rec_
            return d_
        dT = with_times("<edt1@mail.com>")
        rTs = aT.handle_action({"type": "view_submission", "user": {"name": "luka"}, "draft_id": dT,
                                "text": "Thanks Dana. What does your week look like?"})
        draftT2 = dict(sT.data.get(aT.draft_key(dT)) or {})
        dK = with_times("<edt2@mail.com>")
        rKs = aT.handle_action({"type": "view_submission", "user": {"name": "luka"}, "draft_id": dK,
                                "text": f"Thanks so much Dana.\n\n{blockT}"})
        draftK2 = dict(sT.data.get(aT.draft_key(dK)) or {})
        _check("Edit that takes the times block out (Martin, 2026-10-14): the draft stops tracking those times, so "
               "Send never refuses it over stale times; an edit that keeps the block keeps them",
               rTs.get("action") == "edited" and draftT2.get("offered") is None
               and stale_times(draftT2, now + timedelta(days=30)) == ""
               and rKs.get("action") == "edited" and (draftK2.get("offered") or {}).get("link") == linkT
               and blockT in draftK2.get("reply_text", ""), failures)
        _check("edit_body / edited_text / edit_diff: the sign-off round-trips; Luka's own sign-off is kept",
               edited_text(edit_body("Hi\n\nBest,\nLuka")) == "Hi\n\nBest,\nLuka"
               and edited_text("Hi\n\nThanks,\nLuka") == "Hi\n\nThanks,\nLuka" and edited_text("  ") == ""
               and edit_diff("a\n\nb\n\nc", "a\n\nc\n\nd") == (["b"], ["d"]), failures)
        # an auto-send supersedes an open draft too
        a36, f36, s36 = make(**sheet_cfg)
        f36.history = history(text="How does the setup work?")
        f36.model_outputs = [question_out, yes_out]
        rQ = a36.handle_reply(event(mid="<q1@mail.com>", text="How does the setup work?",
                                    positive=False, needs=True))
        f36.history = history(text="How does the setup work?") + [
            {"type": "REPLY", "time": _iso(now), "stats_id": "st-1", "message_id": "<y1@mail.com>",
             "email_body": "<p>Sounds good, let's do it.</p>"}]
        rY = a36.handle_reply(event(mid="<y1@mail.com>", text="Sounds good, let's do it."))
        dq = s36.data.get(a36.draft_key(rQ.get("draft_id") or "x")) or {}
        j36 = [c["body"]["values"] for c in f36.sheet_calls() if ":append" not in c["url"]]
        # chat.delete refused: the old draft is greyed out instead
        a38, f38, s38 = make()
        f38.delete_fails = True
        f38.history = history(text="How does the setup work?")
        f38.model_outputs = [question_out, question_out]
        r38a = a38.handle_reply(event(mid="<d1@mail.com>", text="How does the setup work?",
                                      positive=False, needs=True))
        f38.history = history(text="How does the setup work?") + [
            {"type": "REPLY", "time": _iso(now), "stats_id": "st-1", "message_id": "<d2@mail.com>",
             "email_body": "<p>And the price?</p>"}]
        r38b = a38.handle_reply(event(mid="<d2@mail.com>", text="And the price?",
                                      positive=False, needs=True))
        # a draft from before open_drafts existed, older than the last send
        a37, f37, s37 = make()
        s37.put(a37.thread_key("luka.eric@naironapp.com"),
                {"channel": "C-TEST", "thread_ts": "1.1", "lead_email": "luka.eric@naironapp.com",
                 "last_sent_at": _iso(now)})
        s37.put(a37.draft_key("legacy1"),
                {"id": "legacy1", "status": "pending", "lead_email": "luka.eric@naironapp.com",
                 "channel": "C-TEST", "thread_ts": "1.1", "message_ts": "1.5", "campaign_id": "4102459",
                 "reply_text": "stale answer", "intent": "question",
                 "created_at": _iso(now - timedelta(minutes=50)),
                 "target": {"stats_id": "st-1", "message_id": "<x>", "time": _iso(now), "email_body": ""}})
        rL = a37.handle_action({"action": "send", "draft_id": "legacy1", "user_name": "luka"})
        # ---- referrals (Luka, 2026-10-08): the real PMC / TAM / Burkely / Bay replies
        def is_card(c):      # the thread reply with the email and the buttons
            return "Referral" in c["body"]["text"] and bool(c["body"].get("thread_ts"))

        def is_parent(c):    # the small top-level message
            return "Referral" in c["body"]["text"] and not c["body"].get("thread_ts")

        ref_cfg = dict(referral_campaigns={"L1": "9001", "L2": "9002", "L3": "9003", "L4": "9004"},
                       referral_env="dev", exa_key="exa-SECRET-key")
        pmc_reply = ("Thank you for your message. As of August 12th 2026, I am no longer with PMC "
                     "Property Group.\nFor assistance regarding leasing items, please contact "
                     "Alexandra Haughey at AlexandraH@PMCPropertyGroup.com\nFor all other matters, "
                     "please contact processing@PMCPropertyGroup.com")
        original_sent = [{"type": "SENT", "time": "2026-10-06T21:30:00.000Z", "stats_id": "st-p",
                          "message_id": "<p1@x>", "subject": "Elm St 2BR",
                          "email_body": "<p>Hi Sharee,</p><p>Carroll, the Atlanta apartment operator, "
                                        "booked 40% of its tours with an ai assistant.</p><p>Want me to "
                                        "send a short video of it booking a tour?</p><p>Best,<br>Luka</p>"}]

        def ref_event(email, text, mid, jev_type="left_company", **extra):
            return event(email=email, text=text, positive=False, auto=True, needs=False, mid=mid,
                         reply_class={"type": jev_type, "confidence": 0.97}, **extra)

        pmc_ev = ref_event("shareec@pmcpropertygroup.com", pmc_reply, "<pmc@x>",
                           lead_name="Sharee Covington", company_name="PMC Property Group",
                           campaign_name="sales/Leasing/L1/Agent/11-250/intro")
        pmc_extract = {"referrals": [
            {"name": "Alexandra Haughey", "email": "AlexandraH@PMCPropertyGroup.com",
             "scope": "leasing items", "kind": "replacement"},
            {"name": None, "email": "processing@PMCPropertyGroup.com", "scope": "all other matters",
             "kind": "generic_inbox"}], "original_left": True, "return_date": None}
        def rewrite_for(y_first, x_full, about=""):
            return {"subject": "your listings at pmc",
                    "body": f"{y_first}, {x_full} suggested I reach out to you{about}.\n\nCarroll books "
                            "40% of its tours with an ai assistant. Want me to send a short video of it "
                            "booking a tour?\n\nBest,\nLuka",
                    "bump": f"{y_first}, worth a look?\n\nBest,\nLuka",
                    "reason": "same offer and ask, for the leasing lead"}

        rewrite_ok = rewrite_for("Alexandra", "Sharee Covington", " about leasing at PMC")
        a40, f40, s40 = make(**sheet_cfg, **ref_cfg)
        f40.not_leads = {"alexandrah@pmcpropertygroup.com"}
        f40.exa_results = {"Alexandra Haughey PMC Property Group": [
            {"title": "Alexandra Haughey - Leasing Manager - PMC Property Group | LinkedIn"}]}
        f40.history = original_sent
        f40.model_outputs = [pmc_extract, rewrite_ok]
        r40 = a40.handle_reply(pmc_ev)
        card40 = next((c for c in f40.slack("chat.postMessage")
                       if is_card(c)), {"body": {"blocks": [], "text": ""}})
        parent40 = next((c for c in f40.slack("chat.postMessage")
                         if is_parent(c)), {"body": {"blocks": [], "text": "", "ts": None}})
        parent40_ts = (s40.data.get(a40.referral_key("alexandrah@pmcpropertygroup.com")) or {}) \
            .get("card", {}).get("parent_ts")
        rec40 = s40.data.get(a40.referral_key("alexandrah@pmcpropertygroup.com")) or {}
        row40 = (f40.sheet_calls(":append") or [{"body": {"values": [[None] * 15]}}])[-1]["body"]["values"][0]
        model40 = f40.model_calls()
        rewrite_user = ((model40[1]["body"] or {}).get("messages") or [{}, {}])[1].get("content", "") \
            if len(model40) > 1 else ""
        # Approve -> queued into dev-referral/L2 with the custom fields
        r41 = a40.handle_action({"type": "block_actions", "user": {"id": "U1", "name": "luka"},
                                 "actions": [{"action_id": REF_APPROVE_ACTION_ID,
                                              "value": "AlexandraH@PMCPropertyGroup.com"}]})
        push41 = (f40.lead_pushes or [{}])[0]
        lead41 = ((push41.get("lead_list") or [{}])[0])
        notes41 = [c for c in f40.sheet_calls() if "%21O" in c["url"]]
        rec41 = s40.data.get(a40.referral_key("alexandrah@pmcpropertygroup.com")) or {}
        r41b = a40.handle_action({"action": "ref_approve", "referral": "AlexandraH@PMCPropertyGroup.com",
                                  "user_name": "luka"})
        # the same referral named again later: one card per referred email
        f40.model_outputs = [pmc_extract]
        cards_before = len([c for c in f40.slack("chat.postMessage") if is_card(c)])
        r40b = a40.handle_reply(dict(pmc_ev, smartlead=dict(pmc_ev["smartlead"], message_id="<pmc2@x>")))
        cards_after = len([c for c in f40.slack("chat.postMessage") if is_card(c)])
        # TAM: name from the address, Exa finds no title -> level buttons
        a42, f42, s42 = make(**ref_cfg)
        f42.not_leads = {"dara.vaziri@tamresidential.com"}
        f42.lead_names = {"jonathan.denton@tamresidential.com": ("Jonathan", "Denton")}
        f42.history = original_sent
        f42.model_outputs = [{"referrals": [{"name": None, "email": "dara.vaziri@tamresidential.com",
                                             "scope": None, "kind": "replacement"}],
                              "original_left": True, "return_date": None},
                             dict(rewrite_ok, body="Dara, Jonathan Denton suggested I reach out to you."
                                                   "\n\nBest,\nLuka")]
        r42 = a42.handle_reply(ref_event("jonathan.denton@tamresidential.com",
                                         "Please be advised that this individual is no longer employed "
                                         "by TAM Residential. For assistance, kindly direct all future "
                                         "inquiries to dara.vaziri@tamresidential.com.", "<tam@x>",
                                         lead_name="Jonathan D", company_name="TAM Residential",
                                         cid="4102459"))
        card42 = next((c for c in f42.slack("chat.postMessage") if is_card(c)),
                      {"body": {"blocks": []}})
        actions42 = [e.get("value") for b in card42["body"]["blocks"] if b.get("type") == "actions"
                     for e in b["elements"]]
        r43 = a42.handle_action({"type": "block_actions", "user": {"name": "luka"},
                                 "actions": [{"action_id": REF_LEVEL_ACTION_ID,
                                              "value": "dara.vaziri@tamresidential.com|L3"}]})
        # Burkely (out-of-office stand-in) and Bay (role mailbox): no cards, no rewrite call
        a44, f44, _ = make(**ref_cfg)
        f44.model_outputs = [{"referrals": [
            {"name": "Tim Litchfield", "email": "tim@burkelycommunities.com", "scope": "urgent matters",
             "kind": "delegate"},
            {"name": None, "email": "processing@burkelycommunities.com", "scope": None,
             "kind": "replacement"}], "original_left": False, "return_date": "2026-10-12"}]
        r44 = a44.handle_reply(ref_event("jlongwill@burkelycommunities.com",
                                         "I will be on vacation until Monday October 12. If urgent, "
                                         "contact Tim Litchfield at tim@burkelycommunities.com",
                                         "<bk@x>", jev_type="out_of_office"))
        # already a Smartlead lead -> no card
        a45, f45, _ = make(**ref_cfg)
        f45.model_outputs = [pmc_extract]
        r45 = a45.handle_reply(pmc_ev)
        # the rewrite keeps failing the guards -> card with Skip only, the checks fed back once
        a46, f46, s46 = make(**ref_cfg)
        f46.not_leads = {"alexandrah@pmcpropertygroup.com"}
        f46.history = original_sent
        bad = dict(rewrite_ok, body="Hi Alexandra \u2014 quick one.\n\nBest,\nLuka")
        f46.model_outputs = [pmc_extract, bad, bad]
        r46 = a46.handle_reply(pmc_ev)
        card46 = next((c for c in f46.slack("chat.postMessage") if is_card(c)),
                      {"body": {"blocks": []}})
        buttons46 = [e.get("action_id") for b in card46["body"]["blocks"] if b.get("type") == "actions"
                     for e in b["elements"]]
        retry46 = (f46.model_calls()[-1]["body"]["messages"][-1]["content"]
                   if len(f46.model_calls()) == 3 else "")
        # referrals off (no campaigns) and a plain yes: no extraction call
        a47, f47, _ = make()
        r47 = a47.handle_reply(pmc_ev)
        a48, f48, _ = make(**ref_cfg)
        f48.history = history()
        f48.model_outputs = [yes_out]
        r48 = a48.handle_reply(event())
        # a human "talk to my colleague": found by the address, kind human_referral
        a49, f49, s49 = make(**ref_cfg)
        f49.not_leads = {"sam.reed@devco.com"}
        f49.history = original_sent
        f49.model_outputs = [{"referrals": [{"name": "Sam Reed", "email": "sam.reed@devco.com",
                                             "scope": "leasing", "kind": "human_referral"}],
                              "original_left": False, "return_date": None},
                             rewrite_for("Sam", "Dana Podcast", " about leasing")]
        r49 = a49.handle_reply(event(email="pat@devco.com", positive=False, needs=False, mid="<h@x>",
                                     cid="4102459",
                                     text="Not my area, talk to my colleague Sam Reed at "
                                          "sam.reed@devco.com, she runs leasing.",
                                     reply_class={"type": "other_human", "confidence": 0.6}))
        card49 = next((c for c in f49.slack("chat.postMessage") if is_card(c)),
                      {"body": {"blocks": [{"text": {"text": ""}}]}})
        # dev: a referred test inbox takes its title from the fixture, no Exa call
        a50, f50, s50 = make(**ref_cfg)
        f50.not_leads = {"lukaeric+ref9@naironapp.com"}
        f50.history = original_sent
        f50.model_outputs = [{"referrals": [{"name": "Dana Podcast", "email": "lukaeric+ref9@naironapp.com",
                                             "scope": "leasing", "kind": "replacement"}],
                              "original_left": True, "return_date": None},
                             rewrite_for("Dana", "Dana Podcast")]
        r50 = a50.handle_reply(ref_event("lukaeric+t9@naironapp.com",
                                         "I've left. Contact Dana Podcast at lukaeric+ref9@naironapp.com",
                                         "<d9@x>", cid="4102459"))
        rec50 = s50.data.get(a50.referral_key("lukaeric+ref9@naironapp.com")) or {}
        r51 = a50.handle_action({"action": "ref_skip", "referral": "lukaeric+ref9@naironapp.com",
                                 "user_name": "luka"})
        rec51 = s50.data.get(a50.referral_key("lukaeric+ref9@naironapp.com")) or {}
        # personal lanes (Luka, 2026-10-08): extract, note, nothing else
        lane_ref = {"referrals": [{"name": "Jordan Reyes", "email": "jordan@devco.com",
                                   "scope": "leasing", "kind": "replacement"}],
                    "original_left": True, "return_date": None}
        personal = {}
        for lane, cid in (("podcast", "4102456"), ("mentorship", "4102460"), ("content", "4102461")):
            a_, f_, s_ = make(**sheet_cfg, **ref_cfg)
            f_.not_leads = {"jordan@devco.com"}
            f_.history = original_sent
            f_.model_outputs = [lane_ref, rewrite_for("Jordan", "Dana Podcast")]
            r_ = a_.handle_reply(ref_event("pat@devco.com", "I've left. Contact Jordan Reyes at "
                                           "jordan@devco.com", f"<pl-{lane}@x>", cid=cid))
            row_ = (f_.sheet_calls(":append") or [{"body": {"values": [[None] * 15]}}])[-1]["body"]["values"][0]
            personal[lane] = (r_, len(f_.model_calls()), list(f_.exa_queries),
                              [c for c in f_.slack("chat.postMessage") if is_card(c)],
                              row_[14], s_.data.get(a_.referral_key("jordan@devco.com")))
        a_cfg = Config.from_env({"REFERRAL_LANES": "sales, Podcast, bogus"})
        lanes_env = (Config.from_env({}).referral_lanes, a_cfg.referral_lanes)
        # widened by env: podcast pursued when REFERRAL_LANES lists it
        a52, f52, s52 = make(**ref_cfg, referral_lanes=("sales", "podcast"))
        f52.not_leads = {"jordan@devco.com"}
        f52.history = original_sent
        f52.model_outputs = [lane_ref, rewrite_for("Jordan", "Dana Podcast")]
        a52.handle_reply(ref_event("pat@devco.com", "Contact Jordan Reyes at jordan@devco.com",
                                   "<pl-w@x>", cid="4102456"))
        rec52 = s52.data.get(a52.referral_key("jordan@devco.com")) or {}
        logs_before52 = len(logs)
        r52 = a52.handle_action({"action": "ref_level", "referral": "jordan@devco.com",
                                 "level": "L3", "user_name": "luka"})
        queued_lines52 = [line for line in logs[logs_before52:] if '"queued"' in line]
        # invalid_blocks fallback on the referral card (prod PMC, 2026-10-08)
        a70, f70, s70 = make(**ref_cfg)
        f70.slack_invalid = 1
        f70.slack_invalid_thread = True     # the email card (thread reply) fails once
        f70.not_leads = {"alexandrah@pmcpropertygroup.com"}
        f70.history = original_sent
        f70.model_outputs = [pmc_extract, rewrite_ok]
        a70.handle_reply(pmc_ev)
        fb_posts = [(c["body"].get("text"), c["body"].get("blocks"), c["body"].get("text", ""))
                    for c in f70.slack("chat.postMessage")]
        fb_ts = len(fb_posts) == 3 and fb_posts[0][2].startswith("Referral:")
        fb_posts = fb_posts[1:]          # [the refused card, its minimal fallback]
        a73, f73, _ = make()
        f73.slack_invalid = 2
        a73.slack.post("C-TEST", "Referral: Sharee -> Alexandra",
                       [{"type": "section", "text": {"type": "mrkdwn", "text": "Alexandra card"}},
                        {"type": "actions", "elements": [{"type": "button", "action_id": "fastreply_ref_skip",
                                                          "value": "a", "text": {"type": "plain_text",
                                                                                 "text": "Skip"}}]}])
        txt_posts = [(c["body"].get("text"), c["body"].get("blocks"), c["body"].get("text", ""))
                     for c in f73.slack("chat.postMessage")]
        a71, f71, s71 = make(**ref_cfg)
        f71.slack_invalid = 99
        f71.slack_fail_hard = True
        f71.not_leads = {"alexandrah@pmcpropertygroup.com"}
        f71.history = original_sent
        f71.model_outputs = [pmc_extract, rewrite_ok]
        a71.handle_reply(pmc_ev)
        # an old single-message card (no parent_ts) still works when clicked
        a75, f75, s75 = make(**ref_cfg)
        old_rec = {"y_email": "kim@oldco.com", "y_name": "Kim Old", "first_name": "Kim", "last_name": "Old",
                   "title": "Leasing Manager", "level": "L2", "campaign_name": "dev-referral/L2",
                   "x_email": "x@oldco.com", "x_name": "Xavier Old", "company": "Old Co",
                   "original_left": True, "subject": "s", "body": "b", "bump": "u", "problems": [],
                   "status": "pending", "card": {"channel": "C-TEST", "ts": "1700000000.000001"}}
        s75.put(a75.referral_key("kim@oldco.com"), old_rec)
        r75 = a75.handle_action({"type": "block_actions", "user": {"name": "luka"},
                                 "actions": [{"action_id": REF_APPROVE_ACTION_ID, "value": "kim@oldco.com"}]})
        # rebuild-cards: an old pending card (level unknown) -> compact, in place
        a76, f76, s76 = make(**ref_cfg)
        old_pending = {"y_email": "AlexandraH@PMCPropertyGroup.com", "y_name": "Alexandra Haughey",
                       "first_name": "Alexandra", "last_name": "Haughey", "title": "", "level": None,
                       "campaign_name": "", "x_email": "shareec@pmcpropertygroup.com",
                       "x_name": "Sharee Covington", "company": "PMC Property Group Apartments",
                       "original_left": True, "scope": "leasing items", "subject": "the 1-bed",
                       "body": "Alexandra, Sharee Covington suggested I reach out to you.\n\nBest,\nLuka",
                       "bump": "Alexandra, worth a look?\n\nBest,\nLuka", "problems": [],
                       "status": "pending", "card": {"channel": "C-TEST", "ts": "1700000000.000009"}}
        s76.put(a76.referral_key("AlexandraH@PMCPropertyGroup.com"), old_pending)
        s76.put(a76.referral_key("kim@oldco.com"), dict(old_rec, status="queued"))
        dry76 = a76.rebuild_cards(apply=False)
        calls_after_dry76 = len(f76.calls)
        app76 = a76.rebuild_cards(apply=True)
        rec76 = s76.data.get(a76.referral_key("AlexandraH@PMCPropertyGroup.com")) or {}
        posts76 = f76.slack("chat.postMessage")
        upds76 = f76.slack("chat.update")
        again76 = a76.rebuild_cards(apply=True)
        posts76b, upds76b = len(f76.slack("chat.postMessage")), len(f76.slack("chat.update"))
        click76 = a76.handle_action({"type": "block_actions", "user": {"name": "luka"}, "actions": [
            {"action_id": f"{REF_LEVEL_ACTION_ID}_L2", "value": "AlexandraH@PMCPropertyGroup.com|L2"}]})
        upd76_click = {c["body"]["ts"] for c in f76.slack("chat.update")[upds76b:]}
        # a half-done rebuild (thread posted, parent not yet compact): only the update runs
        a77, f77, s77 = make(**ref_cfg)
        s77.put(a77.referral_key("AlexandraH@PMCPropertyGroup.com"),
                dict(old_pending, detail_ts="1700000000.000010", parent_compact=False,
                     card={"channel": "C-TEST", "ts": "1700000000.000010",
                           "parent_ts": "1700000000.000009"}))
        app77 = a77.rebuild_cards(apply=True)
        # the LinkedIn lookup (people finder's source) and refresh-cards
        class FakeApify:
            def __init__(self, items, status="SUCCEEDED"):
                self.items, self.status, self.calls = items, status, []

            def run_actor(self, actor, payload, timeout_s=None):
                self.calls.append((actor, payload))
                return referrals_mod.finder_modules()[2].ApifyRun(
                    actor=actor, status=self.status, items=self.items, usd=0.0)

        pmc_li = "https://www.linkedin.com/company/pmc-property-group-inc"
        alexandra_item = {"firstName": "Alexandra", "lastName": "Haughey",
                          "currentPositions": [{"title": "Leasing Agent",
                                                "companyName": "PMC Property Group, Inc",
                                                "companyLinkedinUrl": pmc_li}]}
        a78, f78, s78 = make(**ref_cfg, dev_fixtures=False)
        a78._apify = FakeApify([alexandra_item, dict(alexandra_item, firstName="Alex")])
        class ReadAttio:
            """Read-only Attio for X's company: people by email, companies by id/domain."""

            def __init__(self, people=None, domains=None, by_name=None):
                self.people, self.domains, self.calls = people or {}, domains or {}, []
                self.by_name = by_name or []
                self.companies = {"co-pmc": {"id": {"record_id": "co-pmc"},
                                             "values": {"linkedin": [{"value": pmc_li}]}}}

            def resolve_by(self, obj, attribute, value):
                self.calls.append((obj, attribute, value))
                if obj == "people":
                    return self.people.get(value)
                return self.companies.get(self.domains.get(value, ""))

            def by_ids(self, obj, ids):
                return {i: self.companies[i] for i in ids if i in self.companies}

            def query(self, obj, filter=None, limit=500):
                self.calls.append((obj, "query", json.dumps(filter, sort_keys=True)))
                return list(self.by_name) if obj == "people" else []

        sharee = {"id": {"record_id": "p-sharee"}, "values": {"company": [
            {"target_object": "companies", "target_record_id": "co-pmc"}]}}
        read78 = ReadAttio(people={"shareec@pmcpropertygroup.com": sharee})
        a78._attio_read_factory = lambda: read78
        s78.put(a78.referral_key("AlexandraH@PMCPropertyGroup.com"),
                dict(old_pending, card={"channel": "C-TEST", "ts": "1700000000.000020",
                                        "parent_ts": "1700000000.000019"}))
        s78.put(a78.referral_key("kim@oldco.com"), dict(old_rec, status="queued"))
        dry78 = a78.refresh_cards(apply=False)
        upd_after_dry78 = len(f78.slack("chat.update"))
        app78 = a78.refresh_cards(apply=True)
        rec78 = s78.data.get(a78.referral_key("AlexandraH@PMCPropertyGroup.com")) or {}
        upds78 = {c["body"]["ts"]: c["body"] for c in f78.slack("chat.update")}
        again78 = a78.refresh_cards(apply=True)
        lookup_logs78 = [line for line in logs if '"title_lookup"' in line]
        # Approve with REFERRAL_ATTIO_WRITES=on banks Y (bank_referral recorded)
        banked = []
        real_bank = referrals_mod.bank_referral
        referrals_mod.bank_referral = lambda attio, rec, **kw: banked.append((rec["y_email"], kw)) or {
            "y_person": "y-1", "notes": ["y-1"]}
        try:
            a80, f80, s80 = make(**ref_cfg, dev_fixtures=False, referral_attio_writes=True)
            a80._attio_factory = lambda: object()
            s80.put(a80.referral_key("AlexandraH@PMCPropertyGroup.com"), dict(rec78, status="pending"))
            r80 = a80.handle_action({"action": "ref_approve", "referral": "AlexandraH@PMCPropertyGroup.com",
                                     "user_name": "luka"})
            rec80 = s80.data.get(a80.referral_key("AlexandraH@PMCPropertyGroup.com")) or {}
            r80b = a80.handle_action({"action": "ref_approve", "referral": "AlexandraH@PMCPropertyGroup.com",
                                      "user_name": "luka"})
        finally:
            referrals_mod.bank_referral = real_bank
        # LinkedIn finds nobody -> Exa -> nothing: level buttons stay
        a79, f79, s79 = make(**ref_cfg, dev_fixtures=False)
        a79._apify = FakeApify([])
        read79 = ReadAttio()                    # no person, no domain match
        a79._attio_read_factory = lambda: read79
        s79.put(a79.referral_key("shareved@pmcpropertygroup.com"),
                dict(old_pending, y_email="ShareveD@PMCPropertyGroup.com", y_name="Shareve Davis",
                     card={"channel": "C-TEST", "ts": "1700000000.000030",
                           "parent_ts": "1700000000.000029"}))
        app79 = a79.refresh_cards(apply=True)
        # X's company by the email domain when X is not in Attio by email
        a81, f81, s81 = make(**ref_cfg, dev_fixtures=False)
        read81 = ReadAttio(domains={"pmcpropertygroup.com": "co-pmc"})
        a81._attio_read_factory = lambda: read81
        x81 = a81._x_company(None, "shareec@pmcpropertygroup.com", "alexandrah@pmcpropertygroup.com")
        # Attio first: Y by email; else the one same-name person at X's company
        alexandra_attio = {"id": {"record_id": "y-banked"}, "values": {
            "name": [{"full_name": "Alexandra Haughey"}], "job_title": [{"value": "Leasing Agent"}],
            "target_level": [{"option": {"title": "L1"}}],
            "company": [{"target_object": "companies", "target_record_id": "co-pmc"}]}}
        a82, f82, s82 = make(**ref_cfg, dev_fixtures=False)
        a82._apify = FakeApify([alexandra_item])
        read82 = ReadAttio(people={"shareec@pmcpropertygroup.com": sharee,
                                   "alexandrah@pmcpropertygroup.com": alexandra_attio})
        a82._attio_read_factory = lambda: read82
        t82 = a82._title_for("Alexandra Haughey", "PMC Property Group Apartments",
                             "AlexandraH@PMCPropertyGroup.com", pmc_li, "co-pmc")
        a83, f83, s83 = make(**ref_cfg, dev_fixtures=False)
        a83._apify = FakeApify([alexandra_item])
        read83 = ReadAttio(people={"shareec@pmcpropertygroup.com": sharee}, by_name=[alexandra_attio])
        a83._attio_read_factory = lambda: read83
        t83 = a83._title_for("Alexandra Haughey", "PMC Property Group Apartments",
                             "AlexandraH@PMCPropertyGroup.com", pmc_li, "co-pmc")
        # LinkedIn: the prod case (position name only, no page URL)
        prod_item = {"firstName": "Alexandra", "lastName": "Haughey",
                     "currentPositions": [{"title": "Leasing Agent", "companyName": "PMC Property Group, Inc",
                                           "companyLinkedinUrl": None}]}
        li_prod = referrals_mod.linkedin_title(FakeApify([prod_item]), name="Alexandra Haughey",
                                               company_name="PMC Property Group Apartments",
                                               company_linkedin=pmc_li)
        li_reject = referrals_mod.linkedin_title(
            FakeApify([dict(prod_item, firstName="Alex"),
                       dict(prod_item, currentPositions=[{"title": "Agent", "companyName": "Other Realty"}])]),
            name="Alexandra Haughey", company_name="PMC Property Group Apartments", company_linkedin=pmc_li)
        # the parent posts, the thread card cannot: the parent is taken back
        a74, f74, s74 = make(**ref_cfg)
        f74.slack_invalid, f74.slack_fail_hard, f74.slack_invalid_thread = 99, True, True
        f74.not_leads = {"alexandrah@pmcpropertygroup.com"}
        f74.history = original_sent
        f74.model_outputs = [pmc_extract, rewrite_ok]
        a74.handle_reply(pmc_ev)
        # replay --draft-only: rebuild the event from Smartlead, the agent drafts
        f_r = _Fakes()
        f_r.history = history()
        rev = replay_event(Smartlead(Http(f_r.opener), "k"), "lukaeric@naironapp.com", "4102456")
        a72, f72, s72 = make(**sheet_cfg)
        f72.history = history()
        f72.model_outputs = [yes_out]
        r72 = a72.handle_reply(rev)
        # an empty reply (Naresha Wallace, 2026-10-08): no thread, no Slack, no model
        a68, f68, s68 = make(category_writes=True, **sheet_cfg)
        r68 = a68.handle_reply(event(mid="<empty@x>", text="", reply_raw='<div dir="ltr"><br></div>'
                                     '<div><br></div>', positive=True, needs=True))
        row68 = (f68.sheet_calls(":append") or [{"body": {"values": [[None] * 15]}}])[-1]["body"]["values"][0]
        a69, f69, s69 = make(**sheet_cfg)
        f69.history = history()
        f69.model_outputs = [yes_out]
        a69.handle_reply(event())
        posts69 = len(f69.slack("chat.postMessage"))
        r69 = a69.handle_reply(event(mid="<empty2@x>", text="", reply_raw="<p>&nbsp;</p>"))
        # ---- objections (Luka, 2026-10-08): soft no / objection / hard no / other
        john_text = "No thanks, not interested right now."

        def obj_event(text, mid, email="john@hifipm.com", cid="4102459", jev="not_interested",
                      needs=False, **extra):
            return event(email=email, text=text, mid=mid, cid=cid, positive=False, needs=needs,
                         reply_class={"type": jev, "confidence": 0.9}, lead_name="John Hifi",
                         company_name="HiFi PM", **extra)

        soft_out = {"kind": "soft_no", "reason": "", "timing": True,
                    "reply_text": "Totally fair, John. When would be a better time to check back?\n\n"
                                  "Either way, I won't keep emailing.", "why": "no reason given"}
        a90, f90, s90 = make(category_writes=True, **sheet_cfg)
        f90.history = history(mid="<john1@x>", text=john_text)
        f90.model_outputs = [soft_out]
        r90 = a90.handle_reply(obj_event(john_text, "<john1@x>"))
        posts90 = f90.slack("chat.postMessage")
        state90 = s90.data.get(a90.thread_key("john@hifipm.com")) or {}
        row90 = (f90.sheet_calls(":append") or [{"body": {"values": [[None] * 15]}}])[-1]["body"]["values"][0]
        call90 = ((f90.model_calls() or [{}])[0].get("body") or {})
        # Send it, then a second "no": a hard stop, no model call, no second draft
        s90_send = a90.handle_action({"action": "send", "draft_id": r90.get("draft_id"), "user_name": "luka"})
        state90b = s90.data.get(a90.thread_key("john@hifipm.com")) or {}
        f90.history = history(mid="<john2@x>", text="Really, not interested.")
        model_before90 = len(f90.model_calls())
        r90b = a90.handle_reply(obj_event("Really, not interested.", "<john2@x>"))
        state90c = s90.data.get(a90.thread_key("john@hifipm.com")) or {}
        row90b = (f90.sheet_calls(":append") or [{"body": {"values": [[None] * 15]}}])[-1]["body"]["values"][0]
        # an objection with a reason, sent, then a question: re-engaged
        obj_out = {"kind": "objection", "reason": "already have an answering service", "timing": False,
                   "reply_text": f"Makes sense, Pat. It only covers the calls your service misses. "
                                 f"Here's the short video: {video}\n\nEither way, I won't keep emailing.",
                   "why": "answering service"}
        a91, f91, s91 = make(category_writes=True, **sheet_cfg)
        f91.history = history(mid="<pat1@x>", text="We already have an answering service.")
        f91.model_outputs = [obj_out]
        r91 = a91.handle_reply(obj_event("We already have an answering service.", "<pat1@x>",
                                         email="pat@pmco.com"))
        parent91 = next((c for c in f91.slack("chat.postMessage") if not c["body"].get("thread_ts")),
                        {"body": {"blocks": []}})
        a91.handle_action({"action": "send", "draft_id": r91.get("draft_id"), "user_name": "luka"})
        f91.history = history(mid="<pat2@x>", text="How does it know which calls we missed?")
        f91.model_outputs = [question_out]
        notes_before91 = len([c for c in f91.sheet_calls() if "%21O" in c["url"]])
        r91b = a91.handle_reply(obj_event("How does it know which calls we missed?", "<pat2@x>",
                                          email="pat@pmco.com", needs=True, jev="question"))
        state91 = s91.data.get(a91.thread_key("pat@pmco.com")) or {}
        notes91 = [c for c in f91.sheet_calls() if "%21O" in c["url"]][notes_before91:]
        row91b = (f91.sheet_calls(":append") or [{"body": {"values": [[None] * 15]}}])[-1]["body"]["values"][0]
        stats91 = a91.objection_stats()
        # a hard no and a thank-you: quiet; a draft with no off-ramp is flagged
        a92, f92, s92 = make(category_writes=True, **sheet_cfg)
        # (a hostile no that asks nothing: a "remove me" is an opt-out since 2026-10-09)
        f92.history = history(mid="<h1@x>", text="Not interested. This is spam.")
        f92.model_outputs = [{"kind": "hard_no", "reason": "", "timing": False, "reply_text": "",
                              "why": "hostile", "opt_out": False}]
        r92 = a92.handle_reply(obj_event("Not interested. This is spam.", "<h1@x>", email="h@x.com",
                                         jev="not_interested"))
        row92 = (f92.sheet_calls(":append") or [{"body": {"values": [[None] * 15]}}])[-1]["body"]["values"][0]
        a93, f93, s93 = make(category_writes=True, **sheet_cfg)
        f93.history = history(mid="<t1@x>", text="Thanks!")
        f93.model_outputs = [{"kind": "other", "reason": "", "timing": False,
                              "reply_text": "Glad it landed. Want to grab a quick call to see if it fits?",
                              "why": "a thank-you"}]
        r93 = a93.handle_reply(obj_event("Thanks!\n\nJohn Hifi\nCell: 555 222 1111", "<t1@x>", email="t@x.com",
                                         jev="other_human"))
        posts93 = f93.slack("chat.postMessage")
        state93 = s93.data.get(a93.thread_key("t@x.com")) or {}
        row93 = (f93.sheet_calls(":append") or [{"body": {"values": [[None] * 15]}}])[-1]["body"]["values"][0]
        a94, f94, s94 = make()
        f94.history = history(mid="<o1@x>", text="We're good.")
        f94.model_outputs = [dict(soft_out, reply_text="No worries, John.")]
        r94 = a94.handle_reply(obj_event("We're good.", "<o1@x>", email="o@x.com"))
        a95, f95, s95 = make()
        f95.history = history(mid="<m1@x>", text="Not interested.")
        f95.model_outputs = [{"status": 500}]
        r95 = a95.handle_reply(obj_event("Not interested.", "<m1@x>", email="m@x.com"))

        # ---- follow-up dates: an auto "later" promise, drafted when the day comes
        later_out = {"intent": "later", "auto_send_ok": True, "reason": "try back next week",
                     "reply_text": "Totally get it, I'll reach back out the week of the 12th.",
                     "follow_up_date": "2026-10-12", "offer_times": False, "booking": {"kind": "none"}}
        a96, f96, s96 = make(**sheet_cfg)
        f96.history = history(text="Busy this week, try me next week.")
        f96.model_outputs = [later_out]
        r96 = a96.handle_reply(event(text="Busy this week, try me next week."))
        state96 = s96.data.get(a96.thread_key("lukaeric@naironapp.com")) or {}
        fu_early = a96.followups(apply=True)
        a96.now = lambda: datetime(2026, 10, 12, 13, 0, tzinfo=timezone.utc)
        fu_dry = a96.followups(apply=False)
        f96.history = history(text="Busy this week, try me next week.") + [
            {"type": "SENT", "time": "2026-10-08T07:43:40.000Z", "stats_id": "st-1",
             "message_id": "<s3@naironscale.com>", "email_body": "<p>I'll reach back out the week of the 12th.</p>"}]
        f96.model_outputs = [dict(yes_out, reply_text="Hi Dana, you said to try back this week. "
                                  "Still up for the podcast?", offer_times=True)]
        posts96_before = len(f96.slack("chat.postMessage"))
        sends96_before = len(f96.sends())
        fu_apply = a96.followups(apply=True)
        posts96 = f96.slack("chat.postMessage")[posts96_before:]
        state96b = s96.data.get(a96.thread_key("lukaeric@naironapp.com")) or {}
        notes96 = [c for c in f96.sheet_calls() if "%21O" in c["url"]]
        fu_again = a96.followups(apply=True)
        # they wrote after the promise: skipped
        a97, f97, s97 = make()
        s97.put(a97.thread_key("x@y.com"), {"lead_email": "x@y.com", "channel": "C-TEST", "thread_ts": "1.1",
                                            "follow_up": {"date": "2026-10-01", "promised_at": "2026-09-30T10:00:00Z"},
                                            "last_reply_at": "2026-10-02T10:00:00Z"})
        fu97 = a97.followups(apply=True)

        # replay --objection (John): the objection path, its own dedupe key
        f_r2 = _Fakes()
        f_r2.history = history(text=john_text)
        rev_no = replay_event(Smartlead(Http(f_r2.opener), "k"), "lukaeric@naironapp.com", "4102459",
                              objection=True)
        a98, f98, s98 = make(**sheet_cfg)
        f98.history = history(text=john_text)
        f98.model_outputs = [soft_out]
        r98 = a98.handle_reply(rev_no)
        r98b = a98.handle_reply(rev_no)
        a98h, f98h, _ = make()
        f98h.history = history(text="Remove me.")
        f98h.model_outputs = [{"kind": "hard_no", "reason": "", "timing": False, "reply_text": "", "why": "x"}]
        r98h = a98h.handle_reply(dict(rev_no))
        # a live reply already processed does not block its replay
        a98p, f98p, s98p = make()
        s98p.put(a98p.thread_key("lukaeric@naironapp.com"), {
            "channel": "C-TEST", "thread_ts": "1700000000.000050", "lead_email": "lukaeric@naironapp.com",
            "campaign_id": "4102456", "processed_message_ids": ["mid:r1@mail.com"], "auto_sends": 0})
        f98p.history = history()
        f98p.model_outputs = [yes_out]
        r98p = a98p.handle_reply(rev)
        # replay --objection --redraft (John, 2026-10-08: the soft-no rules changed)
        new_rules_out = {"kind": "objection", "reason": "timing", "timing": True,
                         "reply_text": "Thanks for letting me know, John. Mind if I ask how you handle "
                                       "after-hours calls today?\n\nNo worries if not.", "why": "timing"}
        a88, f88, s88 = make(**sheet_cfg)
        f88.history = history(mid="<john1@x>", text=john_text)
        f88.model_outputs = [soft_out, new_rules_out, new_rules_out]
        r88_open = a88.handle_reply(obj_event(john_text, "<john1@x>"))
        state88_0 = json.loads(json.dumps(s88.data.get(a88.thread_key("john@hifipm.com")) or {}))
        old88 = s88.data.get(a88.draft_key(r88_open.get("draft_id") or "")) or {}
        old88_ts = old88.get("message_ts")
        rev88 = replay_event(Smartlead(Http(f88.opener), "k"), "john@hifipm.com", "4102459", objection=True)
        calls88 = len(f88.calls)
        r88_dry = a88.handle_reply({**rev88, "redraft": True})
        dry88_calls = f88.calls[calls88:]
        state88_dry = s88.data.get(a88.thread_key("john@hifipm.com")) or {}
        appends88, posts88 = len(f88.sheet_calls(":append")), len(f88.slack("chat.postMessage"))
        r88 = a88.handle_reply({**rev88, "redraft": True, "redraft_apply": True})
        posts88_new = f88.slack("chat.postMessage")[posts88:]
        state88 = s88.data.get(a88.thread_key("john@hifipm.com")) or {}
        old88_after = s88.data.get(a88.draft_key(r88_open.get("draft_id") or "")) or {}
        new88 = s88.data.get(a88.draft_key(r88.get("draft_id") or "")) or {}
        notes88 = [c for c in f88.sheet_calls() if "%21O" in c["url"]]
        sent88 = [c for c in f88.sheet_calls() if "%21I" in c["url"]]
        parent88 = [c for c in f88.slack("chat.update") if c["body"].get("ts") == state88.get("thread_ts")]
        r88_again = a88.handle_reply({**rev88, "redraft": True, "redraft_apply": True})
        # ...refused on a sent objection, with no thread, on a plain reply thread
        a87, f87, s87 = make()
        f87.history = history(mid="<john1@x>", text=john_text)
        f87.model_outputs = [soft_out, new_rules_out]
        r87_open = a87.handle_reply(obj_event(john_text, "<john1@x>"))
        a87.handle_action({"action": "send", "draft_id": r87_open.get("draft_id"), "user_name": "luka"})
        rev87 = replay_event(Smartlead(Http(f87.opener), "k"), "john@hifipm.com", "4102459", objection=True)
        model87, posts87 = len(f87.model_calls()), len(f87.slack("chat.postMessage"))
        r87 = a87.handle_reply({**rev87, "redraft": True, "redraft_apply": True})
        a86, f86, s86 = make()
        f86.history = history(mid="<john1@x>", text=john_text)
        f86.model_outputs = [new_rules_out]
        rev86 = replay_event(Smartlead(Http(f86.opener), "k"), "john@hifipm.com", "4102459", objection=True)
        r86 = a86.handle_reply({**rev86, "redraft": True, "redraft_apply": True, "redraft_objection": True})
        a85, f85, s85 = make()
        s85.put(a85.thread_key("lukaeric@naironapp.com"), {
            "channel": "C-TEST", "thread_ts": "1700000000.000050", "lead_email": "lukaeric@naironapp.com",
            "campaign_id": "4102456", "processed_message_ids": [], "auto_sends": 0})
        f85.history = history()
        r85 = a85.handle_reply({**rev, "redraft": True, "redraft_apply": True, "redraft_objection": True})
        # ...the model now reads it as a hard no: nothing posted, nothing changed
        a84, f84, s84 = make()
        f84.history = history(mid="<john1@x>", text=john_text)
        f84.model_outputs = [soft_out, {"kind": "hard_no", "reason": "", "timing": False,
                                        "reply_text": "", "why": "x"}]
        r84_open = a84.handle_reply(obj_event(john_text, "<john1@x>"))
        state84_0 = json.dumps(s84.data.get(a84.thread_key("john@hifipm.com")), sort_keys=True)
        rev84 = replay_event(Smartlead(Http(f84.opener), "k"), "john@hifipm.com", "4102459", objection=True)
        posts84 = len(f84.slack("chat.postMessage"))
        r84 = a84.handle_reply({**rev84, "redraft": True, "redraft_apply": True})
        # ---- 2026-10-09 (Bill Sisson): questions are positive, their words only,
        # no silent human reply, the podcast guest page, redraft any thread draft
        with open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "fixtures",
                               "reply_bill_sisson_2026-10-09.html")) as f_bill:
            bill_html = f_bill.read()
        guest_page = "https://naironai.com/podcast/guest"
        trims = {
            "bill": reply_body(html_to_text(bill_html), "Bill", "Sisson"),
            "thanks_john": reply_body("Sounds good, send it over.\n\nThanks,\nJohn\nAcme PM\n555-123-4567",
                                      "John", "Doe"),
            "iphone": reply_body("Sure, what's the format?\n\nSent from my iPhone"),
            "outlook": reply_body("Yes please, send it.\n\nFrom: Luka Eric <luka@naironapp.com>\n"
                                  "Sent: Thursday, October 8, 2026 3:33 AM\nTo: John Doe\nSubject: guest?\n\n"
                                  "Hi John, ...", "John", "Doe"),
            "sentence": reply_body("Hi Luka,\n\nYes, Bill would love to.\n\nBill Sisson\nCEO", "Bill", "Sisson"),
            "greeting": reply_body("Thanks Luka,\n\nWhat's this about?\n\nJohn", "John", "Doe"),
            "only_name": reply_body("Bill", "Bill", "Sisson"),
            "disclaimer": reply_body("Not now.\n\nCONFIDENTIALITY NOTICE: This email may contain ..."),
        }
        bill_hist = [history()[0], {"type": "REPLY", "time": _iso(reply_at), "stats_id": "st-1",
                                    "message_id": "<bill1@x>", "subject": "Re: guest on my podcast?",
                                    "email_body": bill_html}]
        info_out = {"intent": "question", "auto_send_ok": False, "reason": "asks who Luka is",
                    "reply_text": "Thanks Bill. I'm Luka, I host a new show where operators talk about what "
                                  f"they keep human. Here's a short intro on who I am and what the podcast is: "
                                  f"{guest_page}",
                    "follow_up_date": None, "offer_times": False, "booking": {"kind": "none"}}
        bill_q = {"type": "question", "confidence": 0.95, "probabilities": {"question": 0.95}}

        def bill_event(mid="<bill1@x>", text="Please send me info on who you are?", **extra):
            return event(email="wls@x.com", mid=mid, text=text, **{
                "reply_raw": bill_html, "lead_name": "Bill Sisson", "company_name": "W.L.S. Interests", **extra})

        # a Jev question from the new hand-off: positive + is_question
        ab1, fb1, sb1 = make(**sheet_cfg)
        ab1.config.assets = {**ab1.config.assets, "podcast_info_url": guest_page}
        fb1.history = list(bill_hist)
        fb1.model_outputs = [info_out]
        rb1 = ab1.handle_reply(bill_event(is_question=True, reply_class=bill_q))
        postsb1 = fb1.slack("chat.postMessage")
        rowb1 = (fb1.sheet_calls(":append") or [{"body": {"values": [[None] * 15]}}])[-1]["body"]["values"][0]
        userb1 = ((fb1.model_calls() or [{}])[0].get("body") or {}).get("messages", [{}, {}])[1].get("content", "")
        systemb1 = ((fb1.model_calls() or [{}])[0].get("body") or {}).get("messages", [{}])[0].get("content", "")
        # a later reply in that thread: "*Bill Sisson replied:*" shows his words only
        fb1.history = bill_hist + [{"type": "REPLY", "time": _iso(now), "stats_id": "st-1", "message_id": "<bill2@x>",
                                     "email_body": "<div>Got it, thanks.</div><div>W.L. Sisson &lt;&gt;&lt;</div>"
                                                   "<div>Ph: (713)355-4379</div>"}]
        fb1.model_outputs = [dict(info_out, reply_text="Anytime, Bill.")]
        callsb1 = len(fb1.calls)
        ab1.handle_reply(bill_event(mid="<bill2@x>", text="Got it, thanks.", positive=False,
                                     reply_raw="<div>Got it, thanks.</div><div>W.L. Sisson &lt;&gt;&lt;</div>"
                                               "<div>Ph: (713)355-4379</div>"))
        repliedb1 = [c for c in fb1.calls[callsb1:] if c["url"].endswith("chat.postMessage")][:1]
        # the same email from an older Jev reading (other_human 0.53): the objection
        # path reads it as a question and hands it to the normal reply flow
        a101, f101, s101 = make(**sheet_cfg)
        f101.history = list(bill_hist)
        f101.model_outputs = [{"kind": "question", "reason": "", "timing": False, "reply_text": "",
                               "why": "asks who we are"}, info_out]
        r101 = a101.handle_reply(bill_event(positive=False, needs=False, reply_class={
            "type": "other_human", "confidence": 0.53, "probabilities": {"other_human": 0.53, "question": 0.42}}))
        posts101 = f101.slack("chat.postMessage")
        names101 = [((c.get("body") or {}).get("response_format") or {}).get("json_schema", {}).get("name")
                    for c in f101.model_calls()]
        row101 = (f101.sheet_calls(":append") or [{"body": {"values": [[None] * 15]}}])[-1]["body"]["values"][0]
        # replay --redraft on a normal thread (Bill: the open draft was never sent)
        bill_later_out = {"intent": "later", "auto_send_ok": False, "reason": "info, then next month",
                     "reply_text": "Thanks Bill. I'm Luka, I host a new show for operators. Here's a short intro on "
                                   f"who I am and what the podcast is: {guest_page}\nI'll reach back out in early "
                                   "November.",
                     "follow_up_date": "2026-11-02", "offer_times": False, "booking": {"kind": "none"}}
        a102, f102, s102 = make(**sheet_cfg)
        f102.history = list(bill_hist)
        f102.lead_names = {"wls@x.com": ("Bill", "Sisson")}
        f102.model_outputs = [info_out, bill_later_out, bill_later_out]
        r102_open = a102.handle_reply(bill_event(is_question=True, reply_class=bill_q))
        old102 = json.loads(json.dumps(s102.data.get(a102.draft_key(r102_open.get("draft_id") or "")) or {}))
        state102_0 = json.loads(json.dumps(s102.data.get(a102.thread_key("wls@x.com")) or {}))
        f102.history = bill_hist + [{"type": "REPLY", "time": _iso(now - timedelta(seconds=10)), "stats_id": "st-1",
                                     "message_id": "<bill2@x>", "email_body": "<div>I'll think about it .reach out "
                                                                              "next month.</div>"}]
        rev102 = replay_event(Smartlead(Http(f102.opener), "k"), "wls@x.com", "4102456")
        calls102 = len(f102.calls)
        r102_dry = a102.handle_reply({**rev102, "redraft": True})
        dry102 = f102.calls[calls102:]
        appends102, posts102 = len(f102.sheet_calls(":append")), len(f102.slack("chat.postMessage"))
        r102 = a102.handle_reply({**rev102, "redraft": True, "redraft_apply": True})
        posts102_new = f102.slack("chat.postMessage")[posts102:]
        state102 = s102.data.get(a102.thread_key("wls@x.com")) or {}
        old102_after = s102.data.get(a102.draft_key(r102_open.get("draft_id") or "")) or {}
        new102 = s102.data.get(a102.draft_key(r102.get("draft_id") or "")) or {}
        sent102 = [c for c in f102.sheet_calls() if "%21I" in c["url"]]
        notes102 = [c for c in f102.sheet_calls() if "%21O" in c["url"]]
        user102 = ((f102.model_calls() or [{}, {}])[-1].get("body") or {}).get("messages", [{}, {}])[1].get("content", "")
        r102_again = a102.handle_reply({**rev102, "redraft": True, "redraft_apply": True})
        # ...refused: no thread; the draft was sent; a reply of ours after theirs (state, Smartlead)
        a103, f103, s103 = make()
        f103.history = list(bill_hist)
        r103_none = a103.handle_reply({**rev102, "redraft": True, "redraft_apply": True})
        a102.handle_action({"action": "send", "draft_id": r102.get("draft_id"), "user_name": "luka"})
        model102 = len(f102.model_calls())
        r102_sent = a102.handle_reply({**rev102, "redraft": True, "redraft_apply": True})
        s103.put(a103.draft_key("d-old"), {"id": "d-old", "status": "pending", "lead_email": "wls@x.com"})
        s103.put(a103.thread_key("wls@x.com"), {
            "channel": "C-TEST", "thread_ts": "1.1", "lead_email": "wls@x.com", "campaign_id": "4102456",
            "open_drafts": ["d-old"], "last_reply_at": "2026-10-08T07:30:00.000Z",
            "last_sent_at": "2026-10-08T07:35:00.000Z", "processed_message_ids": []})
        r103_ours = a103.handle_reply({**rev102, "redraft": True, "redraft_apply": True})
        s103.put(a103.thread_key("wls@x.com"), {
            "channel": "C-TEST", "thread_ts": "1.1", "lead_email": "wls@x.com", "campaign_id": "4102456",
            "open_drafts": ["d-old"], "last_reply_at": "2026-10-08T07:30:00.000Z", "processed_message_ids": []})
        f103.history = bill_hist + [{"type": "SENT", "time": _iso(now - timedelta(seconds=5)), "stats_id": "st-1",
                                     "message_id": "<s9@x>", "email_body": "<p>Answered by hand</p>"}]
        r103_sl = a103.handle_reply({**rev102, "redraft": True, "redraft_apply": True})
        model103 = len(f103.model_calls())
        # rebuild-parents: a recent alert parent still quoting a signature is cut;
        # compact parents and old threads are left alone; idempotent
        a104, f104, s104 = make()
        untrimmed = html_to_text(bill_html)
        pb104 = parent_blocks(bill_event(), None, untrimmed)
        s104.put(a104.thread_key("wls@x.com"), {
            "channel": "C-TEST", "thread_ts": "1.5", "lead_email": "wls@x.com", "lead_name": "Bill Sisson",
            "campaign_name": "podcast/Leasing/L4/C-suite/11-250/guest-invite", "title": f"{POSITIVE_TITLE} from Bill",
            "parent_blocks": pb104, "opened_at": _iso(now - timedelta(hours=3)), "open_drafts": ["d-1"],
            "last_draft_at": _iso(now - timedelta(hours=3))})
        s104.put(a104.thread_key("old@x.com"), {
            "channel": "C-TEST", "thread_ts": "1.6", "lead_email": "old@x.com", "lead_name": "Bill Sisson",
            "parent_blocks": pb104, "opened_at": _iso(now - timedelta(days=30))})
        s104.put(a104.thread_key("john@x.com"), {
            "channel": "C-TEST", "thread_ts": "1.7", "lead_email": "john@x.com", "kind": "objection",
            "parent_blocks": [_section("\U0001F7E1 *Soft no* · John")], "opened_at": _iso(now)})
        rb_dry = a104.rebuild_parents(apply=False, days=7)
        updates104_dry = len(f104.slack("chat.update"))
        rb_apply = a104.rebuild_parents(apply=True, days=7)
        updates104 = f104.slack("chat.update")
        state104 = s104.data.get(a104.thread_key("wls@x.com")) or {}
        rb_again = a104.rebuild_parents(apply=True, days=7)
        # referrals: X left over 90 days ago (Shinel Fairchild, 2020) -> no card
        stale_ev = ref_event("shareec@pmcpropertygroup.com", "As of Monday, September 21, 2020, I am no "
                             "longer with PMC. Please contact Alexandra Haughey AlexandraH@PMCPropertyGroup.com",
                             "<stale1@x>", lead_name="Sharee Covington", company_name="PMC Property Group",
                             campaign_name="sales/Leasing/L1/Agent/11-250/intro")
        a105, f105, s105 = make(**sheet_cfg, **ref_cfg)
        f105.not_leads = {"alexandrah@pmcpropertygroup.com"}
        f105.history = original_sent
        f105.model_outputs = [dict(pmc_extract, left_date="2020-09-21"), dict(pmc_extract, left_date=None)]
        logs_before105 = len(logs)
        r105 = a105.handle_reply(stale_ev)
        row105 = (f105.sheet_calls(":append") or [{"body": {"values": [[None] * 15]}}])[-1]["body"]["values"][0]
        rec105 = s105.data.get(a105.referral_key("alexandrah@pmcpropertygroup.com")) or {}
        r105b = a105.handle_reply(dict(stale_ev, smartlead={**stale_ev["smartlead"], "message_id": "<stale2@x>"}))
        logs105 = logs[logs_before105:]
        # ...a left date 30 days ago: the card as today
        a106, f106, s106 = make(**sheet_cfg, **ref_cfg)
        f106.not_leads = {"alexandrah@pmcpropertygroup.com"}
        f106.exa_results = f40.exa_results
        f106.history = original_sent
        f106.model_outputs = [dict(pmc_extract, left_date="2026-09-08"), rewrite_ok]
        a106.handle_reply(pmc_ev)
        rec106 = s106.data.get(a106.referral_key("alexandrah@pmcpropertygroup.com")) or {}
        # add-followup (Clint): a minimal state, a compact parent when it is due
        a99, f99, s99 = make(**sheet_cfg)
        f99.lead_names = {"cthomas@porticopm.com": ("Clint", "Thomas")}
        f99.lead_companies = {"cthomas@porticopm.com": "Portico"}
        add_dry = a99.add_followup("cthomas@porticopm.com", "4102460", "2026-10-13", apply=False)
        stored_after_dry = s99.data.get(a99.thread_key("cthomas@porticopm.com"))
        add_bad = a99.add_followup("cthomas@porticopm.com", "4102460", "13/10/2026", apply=True)
        add_apply = a99.add_followup("cthomas@porticopm.com", "4102460", "2026-10-13", apply=True)
        state99 = s99.data.get(a99.thread_key("cthomas@porticopm.com")) or {}
        slack_before99 = len(f99.slack("chat.postMessage"))
        a99.now = lambda: datetime(2026, 10, 13, 13, 0, tzinfo=timezone.utc)
        f99.history = history(text="You may be first I respond in years... try back next week.")
        f99.model_outputs = [dict(yes_out, reply_text="Hi Clint, circling back like I said. "
                                  "Still open to 20 minutes on where AI should never touch renters?",
                                  offer_times=True)]
        fu99 = a99.followups(apply=True)
        posts99 = f99.slack("chat.postMessage")
        state99b = s99.data.get(a99.thread_key("cthomas@porticopm.com")) or {}

        # a reply our 2-minute inbox check found before Smartlead did
        a100, f100, s100 = make()
        f100.history = [history()[0]]            # Smartlead: only our SENT so far
        f100.model_outputs = [yes_out]
        r100 = a100.handle_reply(event(mid="<CAF1@mail.gmail.com>", reply_source="inbox_check"))
        send100 = (f100.sends() or [{}])[0].get("body") or {}
        user100 = ((f100.model_calls() or [{}])[0].get("body") or {}).get("messages", [{}, {}])[1] \
            .get("content", "")
        # ...their SECOND reply, found by the inbox check: Smartlead has only their first
        a_ic2, f_ic2, _ = make()
        f_ic2.history = history()                 # our SENT + their FIRST reply (r1)
        f_ic2.model_outputs = [question_out]
        second_ic2 = "Quick question first: how long does setup take?"
        r_ic2 = a_ic2.handle_reply(event(mid="<CAF2@mail.gmail.com>", text=second_ic2, reply_source="inbox_check"))
        draft_ic2 = a_ic2.store.get(a_ic2.draft_key(r_ic2.get("draft_id") or "x")) or {}
        user_ic2 = ((f_ic2.model_calls() or [{}])[0].get("body") or {}).get("messages", [{}, {}])[1] \
            .get("content", "")

        # Smartlead categories (Luka, 2026-10-08)
        a60, f60, s60 = make(category_writes=True)
        f60.history = history()
        f60.model_outputs = [yes_out]
        r60 = a60.handle_reply(event())
        ours60 = s60.data.get(a60.category_key("lukaeric@naironapp.com")) or {}
        a61, f61, _ = make(category_writes=True)
        r61 = a61.handle_reply(event(mid="<ooo@x>", text="Out of office until Monday.", positive=False,
                                     auto=True, needs=False,
                                     reply_class={"type": "out_of_office", "confidence": 0.95}))
        a62, f62, _ = make(category_writes=True)
        f62.lead_cats["4102456"] = 3          # Luka set Not Interested by hand
        f62.history = history()
        f62.model_outputs = [yes_out]
        r62 = a62.handle_reply(event())
        # Smartlead's AI set Out Of Office (6) itself (ai_categorisation_options,
        # Luka 2026-10-09 "turn it on"): ours never overwrites it, a reply turn
        # or a direct write (the opt-out path's 3, an auto-reply's 7) alike.
        a62o, f62o, _ = make(category_writes=True)
        f62o.lead_cats["4102456"] = 6
        f62o.history = history()
        f62o.model_outputs = [yes_out]
        r62o = a62o.handle_reply(event())
        direct62o = [a62o.apply_category("lukaeric@naironapp.com", "4102456", w) for w in (1, 3, 7)]
        a63, f63, s63 = make(category_writes=True, autobook=True)
        f63.history = history()
        f63.model_outputs = [yes_out]
        r63a = a63.handle_reply(event())       # ours: Interested
        f63.history = history(mid="<r2b@mail.com>", text="Monday 9am works for me.")
        f63.model_outputs = [dict(yes_out, reply_text="Perfect.", booking={
            "kind": "offered_range_time", "start_local": "2026-10-12T09:00", "tz": "America/New_York",
            "day": None})]
        r63b = a63.handle_reply(event(mid="<r2b@mail.com>", text="Monday 9am works for me."))
        f63.history = history(mid="<r2c@mail.com>", text="Out of office until Monday.")
        r63c = a63.handle_reply(event(mid="<r2c@mail.com>", text="Out of office until Monday.",
                                      positive=False, auto=True, needs=False,
                                      reply_class={"type": "out_of_office", "confidence": 0.95}))
        f63.history = history(mid="<r2d@mail.com>", text="Great, thanks!")
        f63.model_outputs = [yes_out]
        r63d = a63.handle_reply(event(mid="<r2d@mail.com>", text="Great, thanks!"))
        # a named time we did not book stays Interested; Book it upgrades it
        a66, f66, s66 = make(category_writes=True, autobook=True)
        f66.history = history(text="Monday 9:30 works.")
        f66.model_outputs = [dict(yes_out, reply_text="Perfect.", booking={
            "kind": "new_time_no_tz", "start_local": "2026-10-12T09:30", "tz": None, "day": None})]
        r66 = a66.handle_reply(event(text="Monday 9:30 works."))
        cats66_before = [p_["category_id"] for p_ in f66.category_posts]
        click66 = a66.handle_action({"action": "send", "draft_id": r66.get("draft_id"), "user_name": "luka"})
        a67, f67, _ = make(category_writes=True, autobook=True)
        f67.book_response = (409, {"status": "error"})     # free on /slots, refused by the POST
        f67.history = history(text="Monday 9am works.")
        f67.model_outputs = [dict(yes_out, reply_text="Perfect.", booking={
            "kind": "offered_range_time", "start_local": "2026-10-12T09:00", "tz": "America/New_York",
            "day": None})]
        r67 = a67.handle_reply(event(text="Monday 9am works."))
        a64, f64, _ = make(category_writes=True)
        f64.category_status = 500
        f64.history = history()
        f64.model_outputs = [yes_out]
        r64 = a64.handle_reply(event())
        # store unreadable -> one top-level failure message
        a17, f17, s17 = make()
        s17.fail_reads = True
        r17 = a17.handle_reply(event())
        # the Open link alone is ignored
        r18 = a2.handle_action({"type": "block_actions", "user": {"name": "luka"},
                                "actions": [{"action_id": OPEN_ACTION_ID}]})
        # send failure keeps the draft retryable
        a19, f19, s19 = make()
        f19.history = history()
        f19.model_outputs = [question_out]
        r19 = a19.handle_reply(event())
        f19.reply_status = 400
        r19b = a19.handle_action({"action": "send", "draft_id": r19.get("draft_id"),
                                  "user_name": "luka"})
        draft19 = s19.data.get(a19.draft_key(r19.get("draft_id") or "x")) or {}

        # speed to lead (Luka, 2026-10-09): a follow-up on a promised date
        # answers no reply, so its Send carries no line
        a_sp, f_sp, s_sp = make()
        f_sp.history = history(text="Busy this week, try me next week.")
        f_sp.model_outputs = [later_out]
        r_sp = a_sp.handle_reply(event(text="Busy this week, try me next week."))
        a_sp.now = lambda: datetime(2026, 10, 12, 13, 0, tzinfo=timezone.utc)
        f_sp.history = history(text="Busy this week, try me next week.") + [
            {"type": "SENT", "time": "2026-10-08T07:43:40.000Z", "stats_id": "st-1",
             "message_id": "<s3@naironscale.com>", "email_body": "<p>I'll reach back out.</p>"}]
        f_sp.model_outputs = [dict(yes_out, reply_text="Hi Dana, you said to try back this week. "
                                   "Still up for the podcast?", offer_times=True)]
        a_sp.followups(apply=True)
        sp_key = a_sp.thread_key("lukaeric@naironapp.com")
        sp_draft = ((s_sp.data.get(sp_key) or {}).get("follow_up") or {}).get("draft_id")
        sp_posts_before = len(f_sp.slack("chat.postMessage"))
        r_sp_send = a_sp.handle_action({"action": "send", "draft_id": sp_draft, "user_name": "luka"})
        sp_posts = f_sp.slack("chat.postMessage")[sp_posts_before:]
        state_sp = s_sp.data.get(sp_key) or {}

    print("first positive reply: thread opened + auto-send")
    _check("thread opened (top-level parent, no thread_ts)",
           r1.get("action") == "thread_opened" and posts1
           and "thread_ts" not in posts1[0]["body"], failures)
    _check("parent is today's alert with a fast-reply footer",
           posts1 and posts1[0]["body"]["blocks"][0].get("type") == "header"
           and "Fast reply: drafting" in json.dumps(posts1[0]["body"]["blocks"][-1]), failures)
    _check("auto-sent via reply-email-thread", r1.get("decision") == "auto_sent"
           and len(f1.sends()) >= 1, failures)
    _check("send body: stats id, reply message id, reply time + body, no signature",
           send1.get("email_stats_id") == "st-1" and send1.get("reply_message_id") == "<r1@mail.com>"
           and send1.get("reply_email_time") == _iso(reply_at)
           and "gmail_quote" in send1.get("reply_email_body", "")
           and send1.get("add_signature") is False, failures)
    _check("scheduled 180 s after their reply",
           send1.get("scheduled_time") == _iso(reply_at + timedelta(seconds=180)), failures)
    _check("email body is plain-looking HTML with the booking link",
           send1.get("email_body", "").startswith("<p>Amazing, thanks Dana.</p>")
           and booking in send1.get("email_body", ""), failures)
    _check("'Scheduled · goes out ~time (3 min after their reply)' + the full text in the thread",
           len(posts1) == 2 and posts1[1]["body"].get("thread_ts") == st1.get("thread_ts")
           and "Scheduled to Dana" in posts1[1]["body"]["text"]
           and "(3 min after their reply)" in json.dumps(posts1[1]["body"]["blocks"])
           and booking in json.dumps(posts1[1]["body"]["blocks"]), failures)
    _check("thread state saved: channel, ts, auto_sends 1, message id claimed",
           st1.get("channel") == "C-TEST" and st1.get("auto_sends") == 1
           and "mid:r1@mail.com" in st1.get("processed_message_ids", []), failures)
    _check("parent footer updated to 'auto-reply scheduled'",
           any("auto-reply scheduled" in json.dumps(u["body"]) for u in f1.slack("chat.update")),
           failures)

    print("question -> draft")
    _check("decision draft, stored, button carries only the draft id",
           r2.get("decision") == "draft" and len(drafts2) == 1 and draft_posts
           and draft_posts[0]["body"]["blocks"][-1]["elements"][0]["value"] == r2.get("draft_id"),
           failures)
    _check("buttons: Send (fastreply_send) + Edit (fastreply_edit, 2026-10-13) + Open in Smartlead (url)",
           draft_posts and [e.get("action_id") for e in draft_posts[0]["body"]["blocks"][-1]["elements"]]
           == [SEND_ACTION_ID, EDIT_ACTION_ID, OPEN_ACTION_ID]
           and draft_posts[0]["body"]["blocks"][-1]["elements"][2].get("url"), failures)
    _check("nothing sent to Smartlead for a question", sends_after_r2 == 0, failures)

    print("follow-up reply in an existing thread")
    _check("posted in the thread as 'Dana Podcast replied', then answered",
           r3.get("action") == "posted_in_thread" and posts3
           and posts3[0]["body"].get("thread_ts") == st1.get("thread_ts")
           and "replied" in posts3[0]["body"]["text"] and r3.get("decision") == "draft", failures)
    print("auto-reply in the thread")
    _check("posted, not answered (no model call)",
           r4.get("action") == "posted_auto_reply" and len(posts4) == 1
           and model_after4 == model_before
           and "auto-reply, not answered" in json.dumps(posts4[0]["body"]["blocks"]), failures)
    print("non-positive with no thread")
    _check("quiet: no Slack, no model, no state",
           r5.get("action") == "quiet" and f5.calls == [] and s5.data == {}, failures)
    print("duplicate delivery")
    _check("no-op: zero calls", r6.get("action") == "duplicate" and calls6 == 0, failures)
    print("guards")
    _check("auto-send cap reached -> draft",
           r7.get("decision") == "draft" and any("cap" in g for g in r7.get("gate", []))
           and f7.sends() == [], failures)
    _check("kill switch off -> draft",
           r8.get("decision") == "draft" and "auto-send is off" in r8.get("gate", [])
           and f8.sends() == [], failures)
    _check("missing asset (sales, no video) -> draft",
           r9.get("decision") == "draft" and r9.get("lane") == "sales"
           and any("no fixed next step" in g for g in r9.get("gate", [])), failures)
    _check("already answered in Smartlead -> draft",
           r13.get("decision") == "draft"
           and any("already answered" in g for g in r13.get("gate", [])), failures)
    _check("an em dash -> draft", r14.get("decision") == "draft", failures)
    _check("a link that is not an asset -> draft",
           r15.get("decision") == "draft"
           and any("not a configured asset" in g for g in r15.get("gate", [])), failures)
    _check("history out of order: sorted by time, our queued reply last",
           user20.find("Hi Dana, it's a new show") < user20.find(reply_words.split(".")[0])
           < user20.find("queued, not sent yet"), failures)
    _check("one of our replies still queued -> draft, never a stacked auto-send",
           r20.get("decision") == "draft"
           and any("still queued" in g for g in r20.get("gate", [])) and f20.sends() == [], failures)
    _check("delay 0 -> auto-sent with no scheduled_time (Smartlead's next queue cycle)",
           r21.get("decision") == "auto_sent" and send21 and "scheduled_time" not in send21,
           failures)
    _check("reply older than the delay -> scheduled now + 30 s (the floor), never in the past",
           r16.get("decision") == "auto_sent"
           and send16.get("scheduled_time") == _iso(now + timedelta(seconds=30)), failures)
    print("questions (Luka, 2026-10-08)")
    _check("a question with no thread (an older hand-off: needs_reply, not positive) opens one headed "
           "like a positive reply (Luka, 2026-10-09: questions are positive)",
           r22.get("action") == "thread_opened" and posts22
           and posts22[0]["body"]["blocks"][0]["text"]["text"] == POSITIVE_TITLE
           and posts22[0]["body"]["text"].startswith(POSITIVE_TITLE), failures)
    _check("...and gets a draft with a Send button, never an auto-send (model said yes)",
           r22.get("decision") == "draft" and "question: needs your call" in r22.get("gate", [])
           and f22.sends() == [] and any(b.get("type") == "actions"
                                         for p in posts22 for b in p["body"]["blocks"]), failures)
    _check("a question in an existing thread: posted, then drafted, never sent",
           r23.get("action") == "posted_in_thread" and r23.get("decision") == "draft"
           and "question: needs your call" in r23.get("gate", [])
           and len(f1.sends()) == sends_before23 and len(posts23) == 2
           and "replied" in posts23[0]["body"]["text"], failures)
    _check("a second reply inside the 3-min window (ours still queued) drafts, never a 2nd send",
           r24a.get("decision") == "auto_sent" and r24b.get("decision") == "draft"
           and any("still queued" in g for g in r24b.get("gate", [])) and len(f24.sends()) == 1,
           failures)
    _check("a positive reply still auto-sends (the first case above)",
           r1.get("decision") == "auto_sent" and "gate" not in r1, failures)
    print("the availability block (Luka, 2026-10-08): code writes it, per-lane calendars")
    block_lines = ("Would any of these times work for you?\nFri Oct 9, 8:30-10am ET\n"
                   "Mon Oct 12, 8:30-10am or 11:30am-3pm ET\nTue Oct 13, 10-10:30am ET")
    text25 = html_to_text(send25.get("email_body", ""), cut_quotes=False)
    _check("offer_times: the block follows the model's lines, then the link, the hospitable line, "
           "the sign-off", r25.get("decision") == "auto_sent"
           and text25.startswith("Amazing, thanks Dana. Would love to have you on.")
           and block_lines in text25 and f"If not, grab any time here: {booking}" in text25
           and cal_mod.HOSPITABLE_LINE in text25 and text25.rstrip().endswith("Best,\nLuka"),
           failures)
    _check("the block is in the prompt (AVAILABILITY_BLOCK), the model never writes times",
           "AVAILABILITY_BLOCK" in user25 and "Fri Oct 9, 8:30-10am ET" in user25, failures)
    _check("what we offered is kept on the thread for booking",
           [d["label"] for d in (state25.get("offered") or {}).get("days", [])]
           == ["Fri Oct 9, 8:30-10am ET", "Mon Oct 12, 8:30-10am or 11:30am-3pm ET",
               "Tue Oct 13, 10-10:30am ET"], failures)
    podcast_q = (f25.cal_queries or [{}])[0]
    _check("podcast reads Luka's own event: username + podcast-guest-call, format=range, 10 days, ET",
           podcast_q.get("username") == "luka-eric-vuqogn"
           and podcast_q.get("eventTypeSlug") == "podcast-guest-call"
           and podcast_q.get("format") == "range" and podcast_q.get("start") == "2026-10-08"
           and podcast_q.get("end") == "2026-10-18" and podcast_q.get("timeZone") == "America/New_York"
           and podcast_q.get("_version") == cal_mod.SLOTS_VERSION, failures)
    sales_q = (lane_runs["sales"][1] or [{}])[0]
    mentor_q = (lane_runs["mentorship"][1] or [{}])[0]
    content_q = (lane_runs["content"][1] or [{}])[0]
    _check("sales reads the team event (teamSlug nairon-ai / nairon-demo-call)",
           sales_q.get("teamSlug") == "nairon-ai" and sales_q.get("eventTypeSlug") == "nairon-demo-call"
           and "username" not in sales_q, failures)
    _check("mentorship and content read their own events",
           mentor_q.get("eventTypeSlug") == "mentor-call" and mentor_q.get("username") == "luka-eric-vuqogn"
           and content_q.get("eventTypeSlug") == "content-advice-call", failures)
    _check("every lane auto-sends a clear yes with its own link (content has a call now)",
           all(run[0].get("decision") == "auto_sent" for run in lane_runs.values())
           and "https://cal.com/luka-eric-vuqogn/content-advice-call"
           in lane_runs["content"][2].get("email_body", "")
           and "https://cal.com/team/nairon-ai/nairon-demo-call"
           in lane_runs["sales"][2].get("email_body", ""), failures)
    _check("calendar down: link + hospitable line only, the reply still goes out",
           r26.get("decision") == "auto_sent" and r26.get("days_offered") == 0
           and f"Grab any time that works here: {booking}" in send26.get("email_body", "")
           and "Would any of these times" not in send26.get("email_body", ""), failures)
    _check("a clock time in the model's own lines drafts",
           r27.get("decision") == "draft" and "a time in the model's own lines" in r27.get("gate", []),
           failures)
    _check("a sales lead who wants the video: the video link, no block, auto-sent",
           r30v.get("decision") == "auto_sent" and r30v.get("days_offered", 0) >= 0
           and video in ((f30v.sends() or [{}])[0].get("body") or {}).get("email_body", "")
           and "Would any of these" not in ((f30v.sends() or [{}])[0].get("body") or {})
           .get("email_body", ""), failures)
    _check("the repo assets.json: a sales lead who wants the video gets naironai.com/voice-agent#video, "
           "auto-sent (the asset is configured, the guards allow it)",
           repo_video == "https://naironai.com/voice-agent#video" and r30r.get("lane") == "sales"
           and r30r.get("decision") == "auto_sent" and not r30r.get("gate")
           and repo_video in ((f30r.sends() or [{}])[0].get("body") or {}).get("email_body", ""), failures)
    _check("lane_asset: the lane's calendar link; sales without a call is the video; none for no lane",
           lane_asset("podcast", a25.config.assets) == ("calendar", booking)
           and lane_asset("sales", a25.config.assets, offer_times=False) == ("tour_video_url", video)
           and lane_asset(None, a25.config.assets) == (None, ""), failures)
    print("booking (REPLY_AUTOBOOK off: Luka books)")
    _check("they accept a time ('Tuesday 9 works') -> draft 'booking a time needs Luka'",
           r28.get("decision") == "draft" and "booking a time needs Luka" in r28.get("gate", []),
           failures)
    _check("the model reads a booking (no digits to catch) -> draft too",
           r29.get("decision") == "draft" and "booking a time needs Luka" in r29.get("gate", []),
           failures)
    print("booking (REPLY_AUTOBOOK on, fakes)")
    _check("offered time: checked free, booked (2024-08-13, username, UTC start, attendee)",
           rB1.get("decision") == "auto_sent" and rB1.get("booked") == "Mon Oct 12, 9am ET"
           and bodyB1.get("start") == "2026-10-12T13:00:00Z"
           and bodyB1.get("username") == "luka-eric-vuqogn"
           and bodyB1.get("eventTypeSlug") == "podcast-guest-call"
           and (bodyB1.get("attendee") or {}).get("email") == "lukaeric@naironapp.com"
           and bodyB1.get("_version") == cal_mod.BOOKINGS_VERSION, failures)
    _check("...the confirmation auto-sends, the booking is kept and posted",
           "Booked, the invite is on its way for Mon Oct 12, 9am ET." in sendB1.get("email_body", "")
           and [b.get("uid") for b in stateB1.get("bookings", [])] == ["uid-1"]
           and any("Booked Mon Oct 12, 9am ET" in c["body"]["text"] for c in fB1.slack("chat.postMessage")),
           failures)
    _check("inside an open range (12:15) but Cal.com refuses: 'just got taken', fresh times auto-sent",
           rB2.get("decision") == "auto_sent" and len(fB2.bookings) == 1 and "taken" in rB2
           and "booked" not in rB2
           and "That time just got taken" in sendB2.get("email_body", "")
           and "Fri Oct 9, 8:30-10am ET" in sendB2.get("email_body", ""), failures)
    _check("Cal.com answers 409: a warning in the thread, fresh times, never a confirmation",
           len(fB3.bookings) == 1 and "taken" in rB3 and "booked" not in rB3
           and any("didn't accept" in c["body"]["text"] for c in fB3.slack("chat.postMessage"))
           and "Booked" not in ((fB3.sends() or [{}])[0].get("body") or {}).get("email_body", ""),
           failures)
    _check("201 but status 'pending' is not 'taken' (2026-10-09): a draft and a warning, nothing sent",
           rB4.get("decision") == "draft" and "taken" not in rB4 and "booked" not in rB4 and fB4.sends() == []
           and any("didn't accept" in c["body"]["text"] and "pending" in c["body"]["text"]
                   for c in fB4.slack("chat.postMessage")), failures)
    _check("transport error: a draft and a warning, nothing booked or sent",
           rB5.get("decision") == "draft" and fB5.sends() == []
           and any("couldn't book" in g for g in rB5.get("gate", []))
           and any("Nothing booked" in c["body"]["text"] for c in fB5.slack("chat.postMessage")),
           failures)
    _check("one of our days, no time: ask which time with that day's ranges",
           rB6.get("decision") == "auto_sent" and fB6.bookings == []
           and "Mon Oct 12 works well. What time suits you? I'm free 8:30-10am or 11:30am-3pm ET "
               "that day." in html_to_text(sendB6.get("email_body", ""), cut_quotes=False), failures)
    _check("a new time with a zone (8:30am CT): booked in their zone, label shows both",
           rB7.get("booked") == "Mon Oct 12, 9:30am ET (8:30am CT)"
           and (fB7.bookings or [{}])[0].get("start") == "2026-10-12T13:30:00Z"
           and ((fB7.bookings or [{}])[0].get("attendee") or {}).get("timeZone") == "America/Chicago",
           failures)
    _check("a new time, no zone: a draft with Book it (read as ET), nothing booked yet",
           rB8.get("decision") == "draft" and booked_before_B8 == 0 and BOOK_ACTION_ID in buttonsB8
           and (draftB8.get("book") or {}).get("start") == "2026-10-12T13:30:00.000Z", failures)
    _check("Book it: booked, then the confirmation sent",
           clickB8.get("action") == "sent" and len(fB8.bookings) == 1
           and "Booked, the invite is on its way" in sendB8.get("email_body", ""), failures)
    _check("Book it refused by Cal.com: nothing sent, the draft stays pending",
           clickB9.get("action") == "book_failed" and fB9.sends() == []
           and draftB9.get("status") == "pending", failures)
    _check("their calendar link: a draft for Luka, nothing booked",
           rB10.get("decision") == "draft" and fB10.bookings == []
           and "they sent their calendar link: needs Luka" in rB10.get("gate", []), failures)
    _check("cancel or reschedule: a draft for Luka",
           rB11.get("decision") == "draft" and "cancel or reschedule: needs Luka" in rB11.get("gate", []),
           failures)
    _check("sales books the team event (teamSlug)",
           (fB12.bookings or [{}])[0].get("teamSlug") == "nairon-ai"
           and "username" not in (fB12.bookings or [{}])[0]
           and (fB12.bookings or [{}])[0].get("eventTypeSlug") == "nairon-demo-call", failures)
    _check("cancel helper: POST /bookings/{uid}/cancel", cancelled and fB13.cancels == ["uid-1"],
           failures)
    print("booking fixes (2026-10-09)")
    _check("a question with a time ('Who are you? Tue 2pm ET works'): nothing booked or sent, "
           "a Book it draft (their answer + the confirmation), gate 'question: needs your call'",
           rF1.get("decision") == "draft" and booked_before_F1 == 0 and sends_before_F1 == 0
           and BOOK_ACTION_ID in buttons(fF1) and SEND_ACTION_ID not in buttons(fF1)
           and "question: needs your call" in rF1.get("gate", [])
           and (draftF1.get("book") or {}).get("start") == "2026-10-13T18:00:00.000Z"
           and "I'm Luka, I run Nairon." in draftF1.get("reply_text", "")
           and "Booked, the invite is on its way for Tue Oct 13, 2pm ET." in draftF1.get("reply_text", "")
           and lookups_before_F1 == 0, failures)
    _check("...Book it then books (checking their bookings first) and sends that text",
           clickF1.get("action") == "sent" and len(fF1.bookings) == 1 and len(fF1.booking_lookups) == 1
           and "I run Nairon." in sendF1.get("email_body", "")
           and "Booked, the invite is on its way" in sendF1.get("email_body", ""), failures)
    _check("a non-positive reply naming a time: a Book it draft, nothing booked, no second send",
           rF2.get("decision") == "draft" and fF2.bookings == [] and len(fF2.sends()) == 1
           and "not a positive reply: needs your call" in rF2.get("gate", [])
           and BOOK_ACTION_ID in buttons(fF2), failures)
    _check("12:15, inside 12:00-12:30 (off the slot grid): free, booked at 12:15, auto-sent",
           rF3.get("decision") == "auto_sent" and rF3.get("booked") == "Mon Oct 12, 12:15pm ET"
           and (fF3.bookings or [{}])[0].get("start") == "2026-10-12T16:15:00Z" and "taken" not in rF3,
           failures)
    _check("...after one read-only bookings check (attendeeEmail, Bearer CAL_API_KEY, 2024-08-13)",
           fF3.booking_lookups == [{"email": "lukaeric@naironapp.com", "auth": "Bearer cal-selftest-SECRET",
                                    "_version": cal_mod.BOOKINGS_VERSION}], failures)
    textF4 = draft_of(sF4, aF4, rF4).get("reply_text", "")
    _check("4pm after a 3pm close: no POST, no 'taken', a draft with that day's ranges",
           rF4.get("decision") == "draft" and fF4.bookings == [] and fF4.sends() == []
           and "taken" not in rF4 and "That time just got taken" not in textF4
           and "Sorry, Mon Oct 12, 4pm ET doesn't work for me." in textF4
           and "I'm free 8:30-10am or 11:30am-3pm ET that day" in textF4
           and any("not in the open times: needs Luka" in g for g in rF4.get("gate", [])), failures)
    textF5 = draft_of(sF5, aF5, rF5).get("reply_text", "")
    _check("a Saturday time with no slots: a draft with the next days, never 'taken'",
           rF5.get("decision") == "draft" and fF5.bookings == [] and fF5.sends() == []
           and "taken" not in rF5 and "Sorry, I'm not free on Sat Oct 10." in textF5
           and "Fri Oct 9, 8:30-10am ET" in textF5, failures)
    textF6 = draft_of(sF6, aF6, rF6).get("reply_text", "")
    _check("'Saturday works' (a day, no time, no slots): a draft with the next days, never 'taken'",
           rF6.get("decision") == "draft" and fF6.sends() == [] and "taken" not in rF6
           and "That time just got taken" not in textF6 and "Fri Oct 9, 8:30-10am ET" in textF6,
           failures)
    _check("they already booked through the link (past and cancelled ignored): no POST, a draft",
           rF7.get("decision") == "draft" and fF7.bookings == [] and fF7.sends() == []
           and rF7.get("already_booked") == "Tue Oct 13, 10am ET"
           and "already booked Tue Oct 13, 10am ET through Cal.com: nothing booked, needs Luka"
           in rF7.get("gate", [])
           and "Would you like me to move it to Mon Oct 12, 9am ET?"
           in draft_of(sF7, aF7, rF7).get("reply_text", ""), failures)
    _check("...the same time they named: 'so we're all set', nothing booked or sent",
           rF10.get("decision") == "draft" and fF10.bookings == [] and fF10.sends() == []
           and "I see you already booked Mon Oct 12, 9am ET on my calendar, so we're all set."
           in draft_of(sF10, aF10, rF10).get("reply_text", ""), failures)
    _check("no CAL_API_KEY: the check can't run, nothing auto-books, a Book it draft",
           rF8.get("decision") == "draft" and fF8.bookings == [] and fF8.sends() == []
           and any("couldn't check their Cal.com bookings (no CAL_API_KEY)" in g
                   for g in rF8.get("gate", []))
           and BOOK_ACTION_ID in buttons(fF8), failures)
    _check("Book it after they booked through the link: nothing booked or sent, a warning",
           clickF9.get("action") == "book_failed" and fF9.bookings == [] and fF9.sends() == []
           and draftF9.get("status") == "pending"
           and any("already booked" in p_["body"]["text"] for p_ in fF9.slack("chat.postMessage")),
           failures)
    _check("CAL_API_KEY: read from the env, never in a log line",
           Config.from_env({"CAL_API_KEY": "k-1"}).cal_key == "k-1"
           and "cal-selftest-SECRET" not in out.getvalue() + "\n".join(logs), failures)
    print("the reply sheet (Luka, 2026-10-08)")
    first = rows30[0] if rows30 else [None] * 15
    _check("one row per reply (auto, quiet, auto-reply, draft), none for a duplicate",
           len(rows30) == 4 and dup30.get("action") == "duplicate", failures)
    _check("append: 'Dev tests'!A:O, valueInputOption RAW, insertDataOption INSERT_ROWS, Bearer",
           appends30 and "%27Dev%20tests%27%21A%3AO:append" in appends30[0]["url"]
           and "valueInputOption=RAW" in appends30[0]["url"]
           and "insertDataOption=INSERT_ROWS" in appends30[0]["url"]
           and appends30[0]["headers"].get("Authorization") == "Bearer ya29.selftest-ACCESS",
           failures)
    _check("every row is 15 columns and Status (N) is null, never written",
           all(len(r) == 15 and r[STATUS_COLUMN] is None for r in rows30), failures)
    _check("auto row: ET date, lead, company, email, campaign, lane, reply, intent",
           first[:8] == ["2026-10-08 03:39", "Dana Podcast", "Dev Test Realty",
                         "lukaeric@naironapp.com", "dev-fastreply/podcast/guest-invite", "podcast",
                         reply_words, "yes"], failures)
    _check("auto row: our text, 'auto (scheduled)', sent at ET, 3 minutes, Slack thread link",
           first[8] == compose(yes_out["reply_text"]) and first[9] == "auto (scheduled)"
           and first[10] == "2026-10-08 03:42" and first[11] == 3
           and first[12] == "https://naironai.slack.com/archives/C-TEST/p1760000000000001", failures)
    _check("quiet reply: 'no reply needed', type from Jev, no response, no thread",
           len(rows30) > 1 and rows30[1][7] == "bounce" and rows30[1][9] == "no reply needed"
           and rows30[1][8] == "" and rows30[1][12] == "" and q30.get("action") == "quiet", failures)
    _check("auto-reply in the thread: 'no reply needed', type 'out of office', thread linked",
           len(rows30) > 2 and rows30[2][7] == "out of office" and rows30[2][9] == "no reply needed"
           and rows30[2][12].startswith("https://naironai.slack.com/archives/C-TEST/p"), failures)
    _check("draft row: 'DRAFT: ' text, 'draft waiting', gate reasons in Notes, row on the draft",
           len(rows30) > 3 and rows30[3][8].startswith("DRAFT: Good question")
           and rows30[3][9] == "draft waiting" and "question: needs your call" in rows30[3][14]
           and draft30.get("sheet_row") == 5 and d30.get("sheet_row") == 5, failures)
    _check("Send button: one update of I5:L5 only, text / sent by luka via Slack / ET / minutes",
           sent30.get("action") == "sent" and sent30.get("sheet_updated") is True
           and len(updates30) == 1 and "%27Dev%20tests%27%21I5%3AL5" in updates30[0]["url"]
           and updates30[0]["body"]["values"][0][:2]
           == [compose(question_out["reply_text"]), "sent by luka via Slack"]
           and len(updates30[0]["body"]["values"][0]) == 4, failures)
    _check("one token refresh for the whole run (cached)", len(f30.token_calls()) == 1
           and f30.token_calls()[0]["body"]["_form"].get("grant_type") == "refresh_token", failures)
    _check("invalid_grant: logged sheet_failed, the reply still auto-sent",
           r31.get("decision") == "auto_sent" and r31.get("sheet_row") is None
           and any('"kind": "sheet_failed"' in l and "invalid_grant" in l for l in logs), failures)
    _check("sheet outage (500): the reply still auto-sent", r32.get("decision") == "auto_sent"
           and r32.get("sheet_row") is None, failures)
    _check("sheet not configured: no Google call at all",
           r33.get("decision") == "auto_sent" and f33.token_calls() == [] and f33.sheet_calls() == [],
           failures)
    from zoneinfo import ZoneInfo
    probes = [datetime(2026, m, d, h, tzinfo=timezone.utc)
              for m, d, h in ((1, 15, 12), (3, 8, 6), (3, 8, 7), (7, 4, 3), (10, 8, 7),
                              (11, 1, 5), (11, 1, 6), (12, 31, 23))]
    _check("ET fallback rule (no tzdata) matches zoneinfo, DST edges included",
           all(_et_rule(p).strftime("%Y-%m-%d %H:%M %Z")
               == p.astimezone(ZoneInfo("America/New_York")).strftime("%Y-%m-%d %H:%M %Z")
               for p in probes), failures)
    print("prod CRM path (Attio, no DEV_FIXTURES)")
    _check("without DEV_FIXTURES the agent's CRM is attio_crm, never the fixture",
           default_crm_is_attio, failures)
    _check("reads person, company and enrollment by the hand-off's ids, never writes",
           ("people", ["p-1"]) in ro.reads and ("companies", ["c-1"]) in ro.reads
           and ("campaign_enrollments", ["e-1"]) in ro.reads and ro.writes == [], failures)
    _check("flattened record: values, multi-select lists, research (send_vars), no system fields",
           crm_out.get("source") == "attio" and crm_out["person"].get("name") == "Pat Prod"
           and crm_out["person"].get("persona") == "C-suite"
           and "listing_name" in crm_out["person"].get("send_vars", "")
           and "created_at" not in crm_out["person"]
           and crm_out["company"].get("niche") == ["Property Management", "Real Estate Brokerage"]
           and crm_out["enrollment"].get("outcome") == "Active", failures)
    _check("the prod CRM record reaches the prompt and the reply goes out",
           r34.get("decision") == "auto_sent" and "Prod PM Co" in user34 and "Elm St 2BR" in user34
           and "dev_fixture" not in user34, failures)
    print("one open draft per thread (2026-10-08)")
    _check("draft header: '📝 Draft, needs your OK · <intent> · <model reason>', no gate list",
           draft_header == "\U0001F4DD Draft, needs your OK · question · asks about format", failures)
    _check("a second draft deletes the first draft's Slack message (Luka: 'delete your draft above')",
           rB.get("decision") == "draft" and d2 and d1 != d2 and len(del_b) == 1
           and del_b[0]["body"].get("channel") == "C-TEST" and upd_b == [], failures)
    _check("...draft 1's record kept (superseded, deleted), thread holds only draft 2 open",
           (s35.data.get(a35.draft_key(d1)) or {}).get("status") == "superseded"
           and (s35.data.get(a35.draft_key(d1)) or {}).get("deleted") is True
           and thread35.get("open_drafts") == [d2], failures)
    _check("...its sheet row gets J only: 'replaced by newer draft'",
           len(j_b) == 1 and "%27Dev%20tests%27%21J2%3AJ2" in j_b[0]["url"]
           and j_b[0]["body"]["values"] == [["replaced by newer draft"]], failures)
    _check("sending the newest draft: one send, no open drafts left, draft 1 still superseded",
           rS.get("action") == "sent" and sends_s == sends_b + 1
           and thread35b.get("open_drafts") == []
           and (s35.data.get(a35.draft_key(d1)) or {}).get("status") == "superseded", failures)
    _check("a click on a superseded draft (guard kept): nothing sent, nothing posted or updated",
           rC.get("action") == "noop" and rC.get("status") == "superseded"
           and len(f35.sends()) == sends_s
           and not any(c["url"].startswith(SLACK_API) for c in click_calls), failures)
    _check("an auto-send deletes the open draft's message, J 'replaced by newer reply'",
           rY.get("decision") == "auto_sent" and dq.get("status") == "superseded"
           and dq.get("deleted") is True and len(f36.slack("chat.delete")) == 1
           and [["replaced by newer reply"]] in j36, failures)
    _check("chat.delete fails: falls back to grey-out, no buttons, 'Replaced by a newer draft'",
           r38b.get("decision") == "draft" and len(f38.slack("chat.delete")) == 1
           and any(REPLACED_BY_DRAFT in c["body"]["text"]
                   and not any(b.get("type") == "actions" for b in c["body"]["blocks"])
                   for c in f38.slack("chat.update"))
           and (s38.data.get(a38.draft_key(r38a.get("draft_id") or "x")) or {}).get("deleted")
           is None, failures)
    _check("a pre-fix draft older than the thread's last send: click sends nothing",
           rL.get("action") == "noop" and f37.sends() == []
           and (s37.data.get(a37.draft_key("legacy1")) or {}).get("status") == "superseded",
           failures)
    print("referral follow-up (2026-10-08)")
    _check("PMC: one extraction call, then one rewrite call, both structured output",
           len(model40) == 2
           and model40[0]["body"]["response_format"]["json_schema"]["name"] == "referral_extract"
           and model40[1]["body"]["response_format"]["json_schema"]["name"] == "referral_rewrite",
           failures)
    _check("PMC: Alexandra acted on, processing@ (role mailbox) skipped, one card",
           r40.get("referrals") == ["AlexandraH@PMCPropertyGroup.com"]
           and len([c for c in f40.slack("chat.postMessage") if is_card(c)]) == 1
           and len([c for c in f40.slack("chat.postMessage") if is_parent(c)]) == 1,
           failures)
    _check("PMC: Exa '<name> <company>' -> Leasing Manager -> L2 (enrich.target_level)",
           f40.exa_queries == ["Alexandra Haughey PMC Property Group"]
           and rec40.get("title") == "Leasing Manager" and rec40.get("level") == "L2", failures)
    head40 = json.dumps(parent40["body"]["blocks"])
    email40 = json.dumps(card40["body"]["blocks"])
    _check("parent (top-level, 2 short lines): 'Sharee left PMC -> Alexandra (leasing items) · "
           "Leasing Manager · L2 -> dev-referral/L2' + 'Email + approve in thread', no email text",
           "Sharee Covington left PMC Property Group" in head40 and "Alexandra Haughey" in head40
           and "(leasing items)" in head40 and "Leasing Manager" in head40
           and "L2 \\u2192 dev-referral/L2" in head40 and "Email + approve in thread" in head40
           and "your listings at pmc" not in head40 and len(parent40["body"]["blocks"]) == 2
           and not any(b.get("type") == "actions" for b in parent40["body"]["blocks"]), failures)
    _check("thread reply under the parent: Subject, the email, the labelled bump, the buttons",
           card40["body"].get("thread_ts") == parent40_ts and parent40_ts
           and "*Subject:* your listings at pmc" in email40 and "Bump, 4 days later" in email40
           and "Sharee Covington left" not in email40, failures)
    _check("card buttons: Approve & queue + Skip, value = the referred email",
           [(e.get("action_id"), e.get("value")) for b in card40["body"]["blocks"]
            if b.get("type") == "actions" for e in b["elements"]]
           == [(REF_APPROVE_ACTION_ID, "AlexandraH@PMCPropertyGroup.com"),
               (REF_SKIP_ACTION_ID, "AlexandraH@PMCPropertyGroup.com")], failures)
    _check("rewrite input: X's original email, X's reply, Y's name/title/level/scope",
           "Carroll, the Atlanta apartment operator" in rewrite_user and "AlexandraH@PMC" in rewrite_user
           and "title: Leasing Manager" in rewrite_user and "handles: leasing items" in rewrite_user
           and "no longer with PMC" in rewrite_user, failures)
    _check("the reply's sheet row (quiet, no thread) notes 'Referral -> Alexandra Haughey card posted'",
           r40.get("action") == "quiet" and "Referral \u2192 Alexandra Haughey card posted" in (row40[14] or "")
           and rec40.get("sheet_row") == 2, failures)
    _check("Approve: lead pushed to dev-referral/L2 (9002) with ref_subject/ref_body/ref_bump",
           r41.get("action") == "queued" and push41.get("campaign") == "9002"
           and lead41.get("email") == "AlexandraH@PMCPropertyGroup.com"
           and lead41.get("first_name") == "Alexandra" and lead41.get("company_name") == "PMC Property Group"
           and lead41.get("custom_fields", {}).get("ref_subject") == "your listings at pmc"
           and lead41.get("custom_fields", {}).get("ref_body", "").startswith(
               "<p>Alexandra, Sharee Covington suggested I reach out to you about leasing at PMC.</p>")
           and lead41.get("custom_fields", {}).get("ref_bump", "").startswith("<p>Alexandra, worth"),
           failures)
    _check("Approve: neither the first email nor the bump has the opt-out line (Luka, 2026-10-21: "
           "'lets remove the if its not a fit line in our emails')",
           "Not a fit" not in lead41.get("custom_fields", {}).get("ref_body", "")
           and "Not a fit" not in lead41.get("custom_fields", {}).get("ref_bump", "")
           and "Not a fit" not in str((s40.data.get(a40.referral_key("alexandrah@pmcpropertygroup.com"))
                                       or {}).get("bump")), failures)
    _check("Approve: a DRAFTED campaign is started; the card says 'Queued by luka · dev-referral/L2'",
           f40.status_posts == ["9002"]
           and any("Queued by luka" in json.dumps(c["body"]) and "dev-referral/L2" in json.dumps(c["body"])
                   and not any(b.get("type") == "actions" for b in c["body"]["blocks"])
                   for c in f40.slack("chat.update")), failures)
    _check("Approve: the reply's sheet row gets Notes (O) only: '... queued by luka (L2)'",
           len(notes41) == 1 and "%27Dev%20tests%27%21O2%3AO2" in notes41[0]["url"]
           and "Referral \u2192 Alexandra Haughey queued by luka (L2)" in notes41[0]["body"]["values"][0][0],
           failures)
    _check("Approve twice -> no-op, one push", rec41.get("status") == "queued"
           and r41b.get("action") == "noop" and len(f40.lead_pushes) == 1, failures)
    _check("the same person named again later: no second card", cards_after == cards_before == 1,
           failures)
    _check("TAM: name from the address, no title found -> buttons Queue as L1..L4 + Skip",
           r42.get("referrals") == ["dara.vaziri@tamresidential.com"]
           and f42.exa_queries == ["Dara Vaziri TAM Residential"]
           and actions42 == [f"dara.vaziri@tamresidential.com|L{i}" for i in range(1, 5)]
           + ["dara.vaziri@tamresidential.com"]
           and "level unknown" in json.dumps([c["body"]["blocks"] for c in f42.slack("chat.postMessage")
                                              if is_parent(c)]), failures)
    _check("TAM: the L3 button queues into dev-referral/L3 (9003)",
           r43.get("action") == "queued" and r43.get("level") == "L3"
           and (f42.lead_pushes or [{}])[0].get("campaign") == "9003", failures)
    _check("Burkely stand-in (delegate) and a role mailbox: no card, no rewrite call",
           r44.get("referrals") is None and len(f44.model_calls()) == 1
           and not any("Referral" in c["body"]["text"] for c in f44.slack("chat.postMessage")), failures)
    _check("already a Smartlead lead: no card", not any("Referral" in c["body"]["text"]
                                                        for c in f45.slack("chat.postMessage")), failures)
    _check("rewrite failing the guards twice: card with Skip only, checks fed back once",
           buttons46 == [REF_SKIP_ACTION_ID] and "failed these checks" in retry46
           and "Not sendable as written" in json.dumps(card46["body"]["blocks"])
           and (s46.data.get(a46.referral_key("alexandrah@pmcpropertygroup.com")) or {}).get("problems"),
           failures)
    _check("referrals off (no campaigns configured): no extraction call", f47.model_calls() == [],
           failures)
    _check("a plain yes (no referral sign): no extraction call",
           len(f48.model_calls()) == 1 and r48.get("decision") == "auto_sent", failures)
    _check("a human 'talk to my colleague <address>': card 'pointed to Sam Reed'",
           r49.get("referrals") == ["sam.reed@devco.com"]
           and "pointed to" in json.dumps([c["body"]["blocks"] for c in f49.slack("chat.postMessage")
                                           if is_parent(c)]), failures)
    _check("dev: a referred test inbox takes the fixture's title (Owner -> L4), no Exa call",
           rec50.get("title") == "Owner" and rec50.get("level") == "L4"
           and rec50.get("title_source") == "dev_fixture" and f50.exa_queries == [], failures)
    _check("Skip: 'Skipped by luka', status skipped, nothing pushed",
           r51.get("action") == "skipped" and rec51.get("status") == "skipped" and f50.lead_pushes == []
           and any("Skipped by luka" in json.dumps(c["body"]) for c in f50.slack("chat.update")), failures)
    print("referral card: a small parent + the email in its thread (Luka, 2026-10-08)")
    card40_ts = (rec41.get("card") or {}).get("ts")
    upd41 = {c["body"]["ts"]: c["body"] for c in f40.slack("chat.update")
             if "Queued by luka" in json.dumps(c["body"])}
    _check("Approve updates the thread card (buttons gone) AND the parent's status line",
           set(upd41) == {card40_ts, parent40_ts}
           and not any(b.get("type") == "actions" for u in upd41.values() for b in u["blocks"])
           and "dev-referral/L2" in json.dumps(upd41.get(parent40_ts, {}))
           and len(upd41.get(parent40_ts, {}).get("blocks", [])) == 2, failures)
    card50 = rec51.get("card") or {}
    upd51 = {c["body"]["ts"] for c in f50.slack("chat.update") if "Skipped by luka" in json.dumps(c["body"])}
    _check("Skip updates both messages: 'Skipped by luka'",
           upd51 == {card50.get("ts"), card50.get("parent_ts")} and card50.get("parent_ts"), failures)
    upd75 = f75.slack("chat.update")
    _check("an old single-message card (no parent_ts) still queues and is updated in place, head kept",
           r75.get("action") == "queued" and len(upd75) == 1
           and upd75[0]["body"]["ts"] == "1700000000.000001"
           and "Xavier Old left Old Co" in json.dumps(upd75[0]["body"]["blocks"])
           and "Queued by luka" in json.dumps(upd75[0]["body"]["blocks"]), failures)

    print("rebuild-cards: old pending cards -> compact, in place")
    _check("dry: lists the pending old card, skips a queued one, touches nothing",
           [c["action"] for c in dry76["cards"]] == ["would rebuild", "skip: not pending"]
           and calls_after_dry76 == 0, failures)
    _check("apply: the email card is posted IN the old message's thread with the level buttons",
           len(posts76) == 1 and posts76[0]["body"].get("thread_ts") == "1700000000.000009"
           and [e.get("action_id") for b in posts76[0]["body"]["blocks"] if b.get("type") == "actions"
                for e in b["elements"]][-1] == REF_SKIP_ACTION_ID
           and f"{REF_LEVEL_ACTION_ID}_L1" in json.dumps(posts76[0]["body"]["blocks"]), failures)
    _check("apply: the old message is updated in place to the 2-line parent (no buttons, not deleted)",
           len(upds76) == 1 and upds76[0]["body"]["ts"] == "1700000000.000009"
           and len(upds76[0]["body"]["blocks"]) == 2 and f76.slack("chat.delete") == []
           and "Email + approve in thread" in json.dumps(upds76[0]["body"]["blocks"])
           and not any(b.get("type") == "actions" for b in upds76[0]["body"]["blocks"]), failures)
    _check("the record keeps its ids: card.ts = the new thread card, parent_ts = the old ts, detail_ts",
           rec76.get("card") == {"channel": "C-TEST", "ts": rec76.get("detail_ts"),
                                 "parent_ts": "1700000000.000009"}
           and rec76.get("detail_ts") and rec76.get("parent_compact") is True, failures)
    _check("idempotent: a second run posts and updates nothing",
           [c["action"] for c in again76["cards"]][0] == "skip: already compact"
           and posts76b == 1 and upds76b == 1, failures)
    _check("a click on the new thread buttons works and updates both messages",
           click76.get("action") == "queued"
           and upd76_click == {rec76.get("detail_ts"), "1700000000.000009"}, failures)
    _check("a half-done rebuild finishes with the update only (no second thread reply)",
           f77.slack("chat.postMessage") == [] and len(f77.slack("chat.update")) == 1
           and [c["action"] for c in app77["cards"]] == ["rebuilt"], failures)

    print("title lookup: the people finder's LinkedIn source, then Exa, then level buttons")
    actor78, payload78 = (a78._apify.calls or [(None, {})])[0]
    _check("LinkedIn lookup: the finder's actor, X's company page + the name, Short, at most 5",
           actor78 == "harvestapi~linkedin-company-employees" and payload78.get("companies") == [pmc_li]
           and payload78.get("searchQuery") == "Alexandra Haughey" and payload78.get("maxItems") == 5,
           failures)
    _check("refresh dry: finds 'Leasing Agent' -> L1, updates nothing; queued cards skipped",
           [c.get("action") for c in dry78["cards"]] == ["would update", "skip: not pending"]
           and dry78["cards"][0].get("title") == "Leasing Agent" and dry78["cards"][0].get("level") == "L1"
           and dry78["cards"][0].get("source") == "linkedin" and upd_after_dry78 == 0, failures)
    _check("refresh apply: record gets title/level/campaign; both messages updated, Approve replaces "
           "the level buttons",
           rec78.get("title") == "Leasing Agent" and rec78.get("level") == "L1"
           and rec78.get("campaign_name") == "dev-referral/L1"
           and set(upds78) == {"1700000000.000020", "1700000000.000019"}
           and REF_APPROVE_ACTION_ID in json.dumps(upds78["1700000000.000020"]["blocks"])
           and f"{REF_LEVEL_ACTION_ID}_L1" not in json.dumps(upds78["1700000000.000020"]["blocks"])
           and "Leasing Agent" in json.dumps(upds78["1700000000.000019"]["blocks"]), failures)
    _check("refresh is idempotent (a card with a level is skipped); cost logged per lookup",
           [c.get("action") for c in again78["cards"]][0] == "skip: level known"
           and any('"usd"' in line and '"linkedin"' in line for line in lookup_logs78), failures)
    _check("no Attio ids on the record: X's person by email -> PMC's company -> its page; "
           "the company id and page are stored for banking",
           ("people", "email_addresses", "shareec@pmcpropertygroup.com") in read78.calls
           and rec78.get("company_id") == "co-pmc" and rec78.get("company_linkedin") == pmc_li,
           failures)
    shareve_miss = referrals_mod.linkedin_title(FakeApify([]), name="Shareve Davis",
                                                company_name="PMC Property Group", company_linkedin=pmc_li)
    _check("LinkedIn returns nobody: 'no match', no title (then Exa)",
           shareve_miss["status"] == "no match" and shareve_miss["title"] == "", failures)
    _check("Attio first, by Y's email: 'Leasing Agent' / L1, source attio, no LinkedIn call",
           t82 == ("Leasing Agent", "attio", "L1") and a82._apify.calls == [], failures)
    _check("Attio first, the one same-name person at X's company (the finder's record): attio",
           t83 == ("Leasing Agent", "attio", "L1") and a83._apify.calls == []
           and any(c[1] == "query" for c in read83.calls), failures)
    _check("LinkedIn, the prod case: 'PMC Property Group, Inc' (no page URL) matches "
           "'PMC Property Group Apartments'",
           li_prod["title"] == "Leasing Agent" and li_prod["status"] == "found"
           and referrals_mod.company_matches("PMC Property Group, Inc", "PMC Property Group Apartments")
           and not referrals_mod.company_matches("PMC Realty", "PMC Property Group Apartments"), failures)
    _check("a miss says why per candidate (name, title, company strings; never a profile URL)",
           li_reject["status"] == "no match"
           and [r["why"] for r in li_reject["rejected"]] == ["name differs", "position not at this company"]
           and li_reject["rejected"][1]["company"] == "Other Realty"
           and "linkedin" not in json.dumps(li_reject["rejected"]).lower(), failures)
    _check("X not in Attio by email: the company by X's email domain",
           x81 == ("co-pmc", pmc_li)
           and ("companies", "domains", "pmcpropertygroup.com") in read81.calls, failures)
    _check("no person, no domain match: no page, the lookup says so and falls to Exa",
           any(c.get("company_linkedin") is None for c in app79["cards"]) and a79._apify.calls == []
           and len(f79.exa_queries) == 1, failures)
    _check("LinkedIn finds nobody, Exa neither: 'no title found', the card is left alone",
           [c.get("action") for c in app79["cards"]] == ["no title found"]
           and f79.slack("chat.update") == [] and len(f79.exa_queries) == 1, failures)

    _check("Approve (writes on): Y banked once with the campaign, its name and the Smartlead lead id",
           r80.get("action") == "queued" and len(banked) == 1
           and banked[0][1].get("campaign_id") == "9001"
           and banked[0][1].get("campaign_name") == "dev-referral/L1"
           and banked[0][1].get("smartlead_lead_id") == "4713616226"
           and rec80.get("attio", {}).get("y_person") == "y-1"
           and r80b.get("action") == "noop", failures)

    print("referral copy (Luka, 2026-10-08): '<Y>, <X full name> suggested I reach out to you'")
    _check("the rewrite prompt asks for the exact opening and forbids the auto-reply",
           'Open the body with exactly: "Alexandra, Sharee Covington suggested I reach out to you"'
           in rewrite_user and "never mention it" in rewrite_user
           and "Never mention an auto-reply" in referrals_mod.REWRITE_INSTRUCTIONS, failures)
    _check("X's full name comes from Smartlead when the CRM has only an initial ('Jonathan D')",
           (s42.data.get(a42.referral_key("dara.vaziri@tamresidential.com")) or {}).get("x_name")
           == "Jonathan Denton", failures)
    guard_ = Agent._rewrite_problems
    ok_out = rewrite_for("Alexandra", "Sharee Covington", " about leasing at PMC")
    _check("guards: the right opening passes; an auto-reply / 'no longer with' / wrong opening fails",
           guard_(ok_out, set(), [{"text": "x"}],
                  opening="Alexandra, Sharee Covington suggested I reach out to you") == []
           and any("mentions the auto-reply" in p_ for p_ in guard_(
               dict(ok_out, body="Alexandra, Sharee Covington suggested I reach out to you. Her "
                                 "auto-reply named you.\n\nBest,\nLuka"), set(), [{"text": "x"}],
               opening="Alexandra, Sharee Covington suggested I reach out to you"))
           and any("mentions the auto-reply" in p_ for p_ in guard_(
               dict(ok_out, bump="Sharee is no longer with PMC, so worth a look?\n\nBest,\nLuka"),
               set(), [{"text": "x"}], opening="Alexandra, Sharee Covington suggested I reach out to you"))
           and any("must open with" in p_ for p_ in guard_(
               dict(ok_out, body="Hi Alexandra,\n\nquick one.\n\nBest,\nLuka"), set(), [{"text": "x"}],
               opening="Alexandra, Sharee Covington suggested I reach out to you")), failures)

    print("referrals only for REFERRAL_LANES (Luka, 2026-10-08: personal lanes excluded)")
    _check("REFERRAL_LANES defaults to sales; the env list is read, unknown names dropped",
           lanes_env == (("sales",), ("sales", "podcast")), failures)
    for lane, (r_, model_n, exa_q, cards_, notes_, rec_) in personal.items():
        _check(f"{lane}: extraction only (1 model call), no Exa, no rewrite, no card, nothing stored",
               model_n == 1 and exa_q == [] and cards_ == [] and rec_ is None, failures)
        _check(f"{lane}: the sheet row says 'Referral not pursued (personal lane): Jordan Reyes "
               "<jordan@devco.com>'",
               "Referral not pursued (personal lane): Jordan Reyes <jordan@devco.com>" in str(notes_),
               failures)
    _check("REFERRAL_LANES=sales,podcast: a podcast referral gets its card",
           rec52.get("y_email") == "jordan@devco.com" and rec52.get("status") == "pending", failures)
    _check("Approve logs exactly one 'queued' line (one Smartlead add)",
           r52.get("action") == "queued" and len(queued_lines52) == 1
           and len(f52.lead_pushes) == 1, failures)

    print("empty replies (Naresha Wallace, 2026-10-08)")
    _check("an empty reply: no thread, no Slack, no model call, no category, no referral",
           r68.get("action") == "empty_reply" and f68.slack("chat.postMessage") == []
           and f68.model_calls() == [] and f68.category_posts == [] and s68.data == {}, failures)
    _check("...one sheet row: Type 'empty reply', How 'no reply needed'",
           len(f68.sheet_calls(":append")) == 1 and row68[7] == "empty reply"
           and row68[9] == "no reply needed", failures)
    _check("an empty reply in an existing thread posts nothing and is claimed",
           r69.get("action") == "empty_reply" and len(f69.slack("chat.postMessage")) == posts69
           and "mid:empty2@x" in (s69.data.get(a69.thread_key("lukaeric@naironapp.com")) or {})
           .get("processed_message_ids", []), failures)
    _check("is_empty_reply: ingest's flag, invisible characters; an attachment is not empty",
           is_empty_reply({"empty_reply": True, "reply_text": "x"})
           and is_empty_reply({"reply_raw": "<div>\u200b&nbsp;</div>"})
           and not is_empty_reply({"reply_raw": "<div></div>", "attachments": [{"name": "a.pdf"}]})
           and not is_empty_reply({"reply_text": "Yes"}), failures)

    print("Block Kit limits + invalid_blocks fallback (prod PMC card, 2026-10-08)")
    pmc_rec = {"x_name": "Sharee Covington", "company": "PMC Property Group Apartments",
               "original_left": True, "y_name": "Alexandra Haughey",
               "y_email": "AlexandraH@PMCPropertyGroup.com", "scope": "leasing items", "title": "",
               "level": None, "campaign_name": "", "subject": "the 1-bed at 1420 Chestnut",
               "body": "x" * 5000, "bump": "y", "reply_snippet": "z" * 400}
    _, lvl_blocks = referral_card_blocks(pmc_rec)
    lvl_ids = [e["action_id"] for b in validate_blocks(lvl_blocks) if b["type"] == "actions"
               for e in b["elements"]]
    _check("level buttons (no title found): one action_id per button (the prod invalid_blocks)",
           lvl_ids == [f"{REF_LEVEL_ACTION_ID}_{lvl}" for lvl in referrals_mod.LEVELS]
           + [REF_SKIP_ACTION_ID], failures)
    _, known_blocks = referral_card_blocks(dict(pmc_rec, level="L2", title="Leasing Manager",
                                                campaign_name="referral/Leasing/L2"))
    known = validate_blocks(known_blocks)
    _check("title known: Approve & queue + Skip, confirm dialog inside its limits",
           [e["action_id"] for b in known if b["type"] == "actions" for e in b["elements"]]
           == [REF_APPROVE_ACTION_ID, REF_SKIP_ACTION_ID]
           and all(len(json.dumps(b)) < 4000 for b in known), failures)
    long_ = validate_blocks([
        {"type": "header", "text": {"type": "plain_text", "text": "h" * 300}},
        {"type": "section", "text": {"type": "mrkdwn", "text": ""}},
        {"type": "context", "elements": [{"type": "mrkdwn", "text": "c" * 4000}] * 12},
        {"type": "actions", "elements": [{"type": "button", "action_id": "a", "value": "v" * 3000,
                                          "text": {"type": "plain_text", "text": "t" * 100},
                                          "confirm": {"title": {"type": "plain_text", "text": "q" * 200},
                                                      "text": {"type": "mrkdwn", "text": "w" * 500},
                                                      "confirm": {"type": "plain_text", "text": "c" * 50},
                                                      "deny": {"type": "plain_text", "text": "d" * 50}}}] * 30}])
    acts = long_[3]["elements"]
    _check("validate_blocks: header 150, empty text filled, context 10 x 3000, 25 buttons, "
           "text 75, value 2000, confirm 100/300/30, duplicate action_ids deduped",
           len(long_[0]["text"]["text"]) == 150 and long_[1]["text"]["text"] == "-"
           and len(long_[2]["elements"]) == 10 and len(long_[2]["elements"][0]["text"]) == 3000
           and len(acts) == 25 and len(acts[0]["text"]["text"]) == 75 and len(acts[0]["value"]) == 2000
           and len(acts[0]["confirm"]["title"]["text"]) == 100
           and len(acts[0]["confirm"]["text"]["text"]) == 300
           and len(acts[0]["confirm"]["confirm"]["text"]) == 30
           and len({e["action_id"] for e in acts}) == 25 and acts[1]["action_id"] == "a__2", failures)
    _check("parse_action reads per-level and deduped action_ids",
           parse_action({"type": "block_actions", "user": {"name": "luka"}, "actions": [
               {"action_id": f"{REF_LEVEL_ACTION_ID}_L3", "value": "y@x.com|L3"}]})
           == ("ref_level", "y@x.com|L3", "luka")
           and action_kind(f"{SEND_ACTION_ID}__2") == "send" and action_kind("other") is None,
           failures)
    _check("invalid_blocks -> a minimal card with the same buttons; again -> text only; "
           "the referral is saved either way",
           fb_ts and fb_posts[0][1] is not None and fb_posts[1][1] is not None
           and [e.get("action_id") for b in fb_posts[1][1] if b.get("type") == "actions"
                for e in b["elements"]][-1] == REF_SKIP_ACTION_ID
           and txt_posts and txt_posts[-1][1] is None and "Alexandra" in txt_posts[-1][2]
           and (s70.data.get(a70.referral_key("alexandrah@pmcpropertygroup.com")) or {}).get("card"),
           failures)
    _check("a card that cannot be posted at all saves nothing (the referral is not done)",
           s71.data.get(a71.referral_key("alexandrah@pmcpropertygroup.com")) is None, failures)
    _check("parent posted but the thread card can't be: the parent is deleted, nothing saved",
           s74.data.get(a74.referral_key("alexandrah@pmcpropertygroup.com")) is None
           and len(f74.slack("chat.delete")) == 1, failures)
    print("replay --draft-only (Greg Paielli, 2026-10-08)")
    _check("replay event: the latest REPLY, Smartlead ids, positive, force_draft + replay",
           rev.get("smartlead", {}).get("message_id") == "<r1@mail.com>" and rev.get("force_draft")
           and rev.get("replay") and rev.get("is_positive") and rev.get("needs_reply")
           and rev.get("campaign_name") == "dev-fastreply/podcast/guest-invite", failures)
    _check("replayed clear yes: a draft with 'replay: draft only', never sent, no sheet row",
           r72.get("decision") == "draft" and REPLAY_DRAFT_REASON in r72.get("gate", [])
           and f72.sends() == [] and f72.sheet_calls(":append") == [], failures)
    _check("replay CLI refuses without --draft-only", main(["replay", "--lead", "x@y.com",
                                                           "--campaign", "1"]) == 2, failures)

    print("objections (Luka, 2026-10-08: turn a light no into a conversation)")
    p90 = posts90[0]["body"] if posts90 else {"blocks": [], "text": ""}
    _check("soft no (John): one model call with the objection schema, a compact 2-line parent, no siren",
           r90.get("action") == "objection_opened" and r90.get("objection") == "soft_no"
           and (call90.get("response_format") or {}).get("json_schema", {}).get("name") == "objection"
           and "thread_ts" not in p90 and len(p90["blocks"]) == 2
           and "Soft no" in json.dumps(p90["blocks"]) and "John Hifi" in json.dumps(p90["blocks"])
           and "Draft in thread" in json.dumps(p90["blocks"]) and "\U0001F6A8" not in p90["text"], failures)
    _check("...their reply, then a DRAFT with Send in the thread, never sent (objection: draft only)",
           len(posts90) == 3 and all(c["body"].get("thread_ts") == state90.get("thread_ts") for c in posts90[1:])
           and OBJECTION_DRAFT_REASON in r90.get("gate", []) and r90.get("decision") == "draft"
           and "Either way, I won't keep emailing" in json.dumps(posts90[2]["body"]), failures)
    _check("...sheet: Type 'soft no', How 'draft waiting'; category 3 (Not Interested)",
           row90[7] == "soft no" and row90[9] == "draft waiting"
           and [p_["category_id"] for p_ in f90.category_posts] == [3], failures)
    _check("a second no in the thread: a quiet hard stop, no model call, no second draft",
           s90_send.get("action") == "sent" and (state90b.get("objection") or {}).get("sent_at")
           and r90b.get("action") == "objection_closed" and len(f90.model_calls()) == model_before90
           and (state90c.get("objection") or {}).get("closed_at")
           and row90b[7] == "hard no (second no)" and "consider DNC" in (row90b[14] or ""), failures)
    _check("objection with a reason: 'Objection: already have an answering service', the video allowed",
           r91.get("action") == "objection_opened" and r91.get("decision") == "draft"
           and "Objection: already have an answering service" in json.dumps(parent91["body"]["blocks"])
           and not any("not a configured asset" in g for g in r91.get("gate", [])), failures)
    _check("re-engaged: they reply again after our sent objection reply -> answered as usual, "
           "new row 're-engaged after objection reply', the original row 're-engaged'",
           r91b.get("action") == "posted_in_thread" and r91b.get("decision") == "draft"
           and (state91.get("objection") or {}).get("re_engaged_at")
           and "re-engaged after objection reply" in (row91b[14] or "")
           and any("re-engaged" in json.dumps(c["body"]) for c in notes91), failures)
    _check("objection-stats: drafted 1, sent 1, re-engaged 1, rate 1.0",
           (stats91.get("drafted"), stats91.get("sent"), stats91.get("re_engaged"), stats91.get("rate"))
           == (1, 1, 1, 1.0), failures)
    _check("hard no: quiet (no Slack, no send), sheet 'hard no' + 'consider DNC', category 3, no DNC",
           r92.get("action") == "hard_no" and f92.slack("chat.postMessage") == [] and f92.sends() == []
           and row92[7] == "hard no" and "consider DNC" in (row92[14] or "")
           and [p_["category_id"] for p_ in f92.category_posts] == [3]
           and not any(p_["category_id"] == 4 for p_ in f92.category_posts), failures)
    p93 = posts93[0]["body"] if posts93 else {"blocks": [], "text": ""}
    _check("not a no at all ('Thanks!', Luka 2026-10-09: never silent): a compact '🟢 Reply · John Hifi "
           "(HiFi PM) · campaign' thread, their words only, then a DRAFT (reply: draft only), never sent",
           r93.get("action") == "reply_opened" and r93.get("decision") == "draft"
           and "thread_ts" not in p93 and "\U0001F7E2 *Reply* · John Hifi (HiFi PM)" in json.dumps(p93["blocks"],
                                                                                         ensure_ascii=False)
           and "Draft in thread" in json.dumps(p93["blocks"]) and "\U0001F6A8" not in p93["text"]
           and len(posts93) == 3 and "Thanks!" in json.dumps(posts93[1]["body"])
           and "555 222" not in json.dumps(posts93[1]["body"])
           and OTHER_DRAFT_REASON in r93.get("gate", []) and "no off-ramp line" not in r93.get("gate", [])
           and f93.sends() == [], failures)
    _check("...a plain compact thread (kind reply, no objection rule), sheet Type 'other' with their words, "
           "no Not Interested category",
           state93.get("kind") == "reply" and "objection" not in state93
           and row93[7] == "other" and row93[6] == "Thanks!" and row93[9] == "draft waiting"
           and not any(p_["category_id"] == 3 for p_ in f93.category_posts), failures)
    _check("a draft with no off-ramp line is flagged", "no off-ramp line" in r94.get("gate", []), failures)
    _check("the model fails (2026-10-09: never silent): one top-level \"couldn't draft\" post, "
           "action objection_failed, nothing sent",
           r95.get("action") == "objection_failed" and r95.get("objection_error")
           and len(f95.slack("chat.postMessage")) == 1 and f95.sends() == []
           and "couldn't draft" in f95.slack("chat.postMessage")[0]["body"]["text"]
           and "thread_ts" not in f95.slack("chat.postMessage")[0]["body"], failures)
    _silent_paths_selftest({"make": make, "event": event, "history": history, "obj_event": obj_event,
                            "soft_out": soft_out, "yes_out": yes_out, "question_out": question_out,
                            "ref_cfg": ref_cfg, "sheet_cfg": sheet_cfg}, failures)
    _generic_and_wrong_person_selftest({"make": make, "event": event, "history": history,
                                        "ref_cfg": ref_cfg, "sheet_cfg": sheet_cfg,
                                        "original_sent": original_sent, "rewrite_for": rewrite_for},
                                       failures)
    _pointer_selftest({"make": make, "event": event, "history": history, "ref_cfg": ref_cfg,
                       "sheet_cfg": sheet_cfg, "logs": logs}, failures)
    _short_company_selftest({"make": make, "event": event, "history": history, "ref_cfg": ref_cfg,
                             "sheet_cfg": sheet_cfg}, failures)

    print("replay --objection and add-followup (2026-10-08)")
    _check("replay --objection (John): soft no -> compact thread + draft (replay + objection reasons), "
           "no sheet row, no send",
           rev_no.get("is_positive") is False and rev_no.get("needs_reply") is False
           and r98.get("action") == "objection_opened" and r98.get("decision") == "draft"
           and OBJECTION_DRAFT_REASON in r98.get("gate", []) and REPLAY_DRAFT_REASON in r98.get("gate", [])
           and f98.sends() == [] and f98.sheet_calls(":append") == [], failures)
    _check("replaying it twice: the second is a duplicate (its own replay key)",
           r98b.get("action") == "duplicate", failures)
    _check("replay --objection of a hard no: nothing posted", r98h.get("action") == "hard_no"
           and f98h.slack("chat.postMessage") == [], failures)
    _check("a live reply already processed does not block its replay (replay key)",
           r98p.get("action") == "posted_in_thread" and r98p.get("decision") == "draft"
           and REPLAY_DRAFT_REASON in r98p.get("gate", []), failures)
    print("replay --objection --redraft (John, 2026-10-08: new soft-no rules)")
    _check("redraft dry: what it would do, no model call, nothing posted or saved",
           r88_open.get("action") == "objection_opened" and r88_dry.get("action") == "redraft_dry"
           and r88_dry.get("old_draft") == r88_open.get("draft_id")
           and not any(c["url"].startswith(OPENROUTER_URL) or c["url"].startswith(SLACK_API)
                       for c in dry88_calls)
           and state88_dry == state88_0, failures)
    _check("redraft: a new draft in the SAME thread, the old one deleted (record kept, superseded)",
           r88.get("action") == "redrafted" and r88.get("decision") == "draft"
           and r88.get("draft_id") and r88.get("draft_id") != r88_open.get("draft_id")
           and len(posts88_new) == 1 and posts88_new[0]["body"].get("thread_ts") == state88_0.get("thread_ts")
           and "after-hours calls" in json.dumps(posts88_new[0]["body"])
           and any(c["body"].get("ts") == old88_ts for c in f88.slack("chat.delete"))
           and old88_after.get("status") == "superseded" and old88_after.get("deleted")
           and state88.get("open_drafts") == [r88.get("draft_id")], failures)
    _check("...objection draft_id/type/reason updated, parent redrawn 'Objection: timing', never sent",
           (state88.get("objection") or {}).get("draft_id") == r88.get("draft_id")
           and (state88.get("objection") or {}).get("type") == "objection"
           and (state88.get("objection") or {}).get("reason") == "timing"
           and any("Objection: timing" in json.dumps(c["body"]) for c in parent88)
           and OBJECTION_DRAFT_REASON in r88.get("gate", []) and REPLAY_DRAFT_REASON in r88.get("gate", [])
           and f88.sends() == [], failures)
    _check("...no new sheet row; the objection row shows the new draft, Notes 'redrafted 2026-10-08'",
           len(f88.sheet_calls(":append")) == appends88 and new88.get("sheet_row") == old88.get("sheet_row")
           and any("DRAFT: Thanks for letting me know" in json.dumps(c["body"]) for c in sent88)
           and any("redrafted 2026-10-08" in json.dumps(c["body"]) for c in notes88), failures)
    _check("...a second redraft in the same minute is a duplicate (key redraft:<mid>:<minute>)",
           r88_again.get("action") == "duplicate"
           and f"redraft:john1@x:{now.strftime('%Y-%m-%dT%H:%M')}" in state88.get("processed_message_ids", []),
           failures)
    _check("redraft refused on a sent objection: no model call, nothing posted",
           r87.get("ok") is False and r87.get("action") == "redraft_refused"
           and "already sent" in str(r87.get("error"))
           and len(f87.model_calls()) == model87 and len(f87.slack("chat.postMessage")) == posts87, failures)
    _check("redraft refused with no thread (use plain --objection), and on a plain reply thread",
           r86.get("action") == "redraft_refused" and "plain replay --objection" in str(r86.get("error"))
           and f86.model_calls() == [] and f86.slack("chat.postMessage") == []
           and s86.data.get(a86.thread_key("john@hifipm.com")) is None
           and r85.get("action") == "redraft_refused" and "not an objection thread" in str(r85.get("error"))
           and f85.model_calls() == [], failures)
    _check("redraft: the model now reads a hard no -> nothing posted, nothing changed",
           r84_open.get("action") == "objection_opened" and r84.get("action") == "redraft_skipped"
           and r84.get("objection") == "hard_no" and len(f84.slack("chat.postMessage")) == posts84
           and f84.slack("chat.delete") == []
           and json.dumps(s84.data.get(a84.thread_key("john@hifipm.com")), sort_keys=True) == state84_0,
           failures)
    _check("replay CLI still refuses --redraft without --draft-only",
           main(["replay", "--lead", "x@y.com", "--campaign", "1", "--redraft"]) == 2, failures)

    print("2026-10-09 (Bill Sisson): questions positive, their words only, no silent reply, redraft")
    _check("reply_body: Bill's exact email -> 'Please send me info on who you are?'",
           trims["bill"] == "Please send me info on who you are?", failures)
    _check("reply_body: 'Thanks,' kept and the name after it cut; 'Sent from my iPhone' cut; "
           "an Outlook From: block cut; a disclaimer cut",
           trims["thanks_john"] == "Sounds good, send it over.\n\nThanks,"
           and trims["iphone"] == "Sure, what's the format?" and trims["outlook"] == "Yes please, send it."
           and trims["disclaimer"] == "Not now.", failures)
    _check("reply_body: a sentence with their name stays, a greeting-led question stays, never empty",
           trims["sentence"] == "Hi Luka,\n\nYes, Bill would love to."
           and trims["greeting"] == "Thanks Luka,\n\nWhat's this about?"
           and trims["only_name"] == "Bill", failures)
    pb1 = postsb1[0]["body"] if postsb1 else {"blocks": [], "text": ""}
    _check("a question (is_question): the 🚨 positive header, his words only in the parent, a DRAFT "
           "('question: needs your call'), never sent",
           rb1.get("action") == "thread_opened" and rb1.get("decision") == "draft"
           and pb1["blocks"][0]["text"]["text"] == POSITIVE_TITLE
           and "*Bill:* Please send me info on who you are?" in json.dumps(pb1["blocks"])
           and "Sisson &lt;" not in json.dumps(pb1["blocks"]) and "NOTE TO RECIPIENT" not in json.dumps(pb1)
           and "question: needs your call" in rb1.get("gate", []) and fb1.sends() == [], failures)
    _check("...the guest page is an allowed asset link (no guard), shown to the model as the Info page; "
           "the model still reads the whole email (signature included)",
           not any("not a configured asset" in g for g in rb1.get("gate", []))
           and f"Info page (only when they ask who Luka is, what this is, or for more info): {guest_page}" in userb1
           and "this lane's info page" in systemb1 and "W.L.S. Interests" in userb1, failures)
    _check("...sheet 'Their reply' is his words only",
           rowb1[6] == "Please send me info on who you are?" and rowb1[7] == "question", failures)
    _check("'*Name replied:*' in the thread quotes their words only (no signature, no phone)",
           bool(repliedb1) and "Got it, thanks." in json.dumps(repliedb1[0]["body"])
           and "W.L." not in json.dumps(repliedb1[0]["body"]) and "(713)" not in json.dumps(repliedb1[0]["body"]),
           failures)
    p101 = posts101[0]["body"] if posts101 else {"blocks": [], "text": ""}
    _check("objection path, kind 'question' (Bill's real Jev reading): the normal reply flow, the 🚨 header, "
           "a draft from the playbook, draft-only",
           r101.get("action") == "thread_opened" and r101.get("objection_read") == "question"
           and names101 == ["objection", "reply_decision"] and p101["blocks"][0]["text"]["text"] == POSITIVE_TITLE
           and r101.get("decision") == "draft" and "question: needs your call" in r101.get("gate", [])
           and row101[7] == "question" and f101.sends() == [], failures)
    _check("redraft (normal thread) dry: what it would do, no model call, nothing posted",
           r102_open.get("decision") == "draft" and r102_dry.get("action") == "redraft_dry"
           and r102_dry.get("old_draft") == r102_open.get("draft_id")
           and not any(c["url"].startswith(OPENROUTER_URL) or c["url"].startswith(SLACK_API)
                       or "/message-history" in c["url"] for c in dry102), failures)
    _check("redraft: the normal turn for their LATEST reply, a new draft in the SAME thread, the old one "
           "deleted, no 'replied' post, never sent",
           r102.get("action") == "redrafted" and r102.get("decision") == "draft"
           and r102.get("draft_id") not in (None, r102_open.get("draft_id"))
           and len(posts102_new) == 1 and posts102_new[0]["body"].get("thread_ts") == state102_0.get("thread_ts")
           and "early November" in json.dumps(posts102_new[0]["body"])
           and "reach out next month" in user102.split("## The reply to answer now")[-1]
           and any(c["body"].get("ts") == old102.get("message_ts") for c in f102.slack("chat.delete"))
           and old102_after.get("status") == "superseded" and state102.get("open_drafts") == [r102.get("draft_id")]
           and REPLAY_DRAFT_REASON in r102.get("gate", []) and r102.get("follow_up_date") == "2026-11-02"
           and new102.get("follow_up_date") == "2026-11-02", failures)
    _check("...no new sheet row: the old row shows the new draft (I-L), Notes 'redrafted 2026-10-08'",
           len(f102.sheet_calls(":append")) == appends102 and new102.get("sheet_row") == old102.get("sheet_row")
           and any("DRAFT: Thanks Bill" in json.dumps(c["body"]) for c in sent102)
           and any("redrafted 2026-10-08" in json.dumps(c["body"]) for c in notes102), failures)
    _check("...a second redraft in the same minute is a duplicate",
           r102_again.get("action") == "duplicate", failures)
    _check("redraft refused: no thread; once sent; a reply of ours after theirs (state or Smartlead); "
           "no model call",
           r103_none.get("action") == "redraft_refused" and "no thread" in str(r103_none.get("error"))
           and r102_sent.get("action") == "redraft_refused" and "never redrafted" in str(r102_sent.get("error"))
           and len(f102.model_calls()) == model102
           and r103_ours.get("action") == "redraft_refused" and "after their latest reply" in str(r103_ours.get("error"))
           and r103_sl.get("action") == "redraft_refused" and "Smartlead shows" in str(r103_sl.get("error"))
           and model103 == 0, failures)
    up104 = updates104[0]["body"] if updates104 else {"blocks": []}
    _check("rebuild-parents: dry changes nothing; apply redraws the one recent alert parent with his words "
           "and keeps the footer; compact and old parents skipped; a second run changes nothing",
           rb_dry.get("would_change") == 1 and updates104_dry == 0
           and rb_apply.get("changed") == 1 and len(updates104) == 1
           and "*Bill:* Please send me info on who you are?" in json.dumps(up104["blocks"])
           and "Sisson &lt;" not in json.dumps(up104["blocks"])
           and "Fast reply: draft waiting for Send" in json.dumps(up104["blocks"])
           and "Sisson &lt;" not in json.dumps(state104.get("parent_blocks"))
           and rb_again.get("changed") == 0 and rb_again.get("would_change") == 0
           and {t["lead"]: t["action"] for t in rb_apply["threads"]}.get("john@x.com", "").startswith("skip: compact")
           and {t["lead"]: t["action"] for t in rb_apply["threads"]}.get("old@x.com", "").startswith("skip: older"),
           failures)
    _check("referral, X left 2020-09-21 (over 90 days): no lookup, no rewrite, no card; Notes say why; "
           "record 'stale'; logged referral_stale; a second auto-reply with no date posts no card either",
           f105.exa_queries == [] and len(f105.model_calls()) == 2
           and not any("Referral" in c["body"]["text"] for c in f105.slack("chat.postMessage"))
           and "Referral not pursued: Sharee Covington left 2020-09-21, over 90 days ago" in (row105[14] or "")
           and rec105.get("status") == "stale" and any('"referral_stale"' in line for line in logs105)
           and referrals_mod.STALE_LEFT_DAYS == 90, failures)
    _check("referral, a left date 30 days ago: the card as today (no date: the PMC case above)",
           rec106.get("status") == "pending" and (rec106.get("card") or {}).get("ts"), failures)
    _check("add-followup dry: a new thread planned, nothing saved; a bad date is refused",
           add_dry.get("thread") == "new (opened when due)" and stored_after_dry is None
           and add_bad.get("ok") is False, failures)
    _check("add-followup apply: a minimal state (alerts channel, no Slack yet) with the promise",
           add_apply.get("ok") and state99.get("follow_up", {}).get("date") == "2026-10-13"
           and state99.get("thread_ts") is None and state99.get("channel") == "C-TEST"
           and state99.get("lead_name") == "Clint Thomas" and slack_before99 == 0, failures)
    p99 = posts99[0]["body"] if posts99 else {"blocks": [], "text": ""}
    _check("due: a compact parent '🗓 Follow-up due · Clint Thomas (Portico) · mentorship', then the "
           "draft in its thread",
           [t["action"] for t in fu99["threads"]] == ["drafted"]
           and "thread_ts" not in p99 and len(p99["blocks"]) == 2
           and "Follow-up due" in json.dumps(p99["blocks"])
           and "Clint Thomas (Portico) \u00b7 mentorship" in p99["blocks"][0]["text"]["text"]
           and p99["blocks"][0]["text"]["text"].startswith("\U0001F5D3")
           and all(c["body"].get("thread_ts") == state99b.get("thread_ts") for c in posts99[1:])
           and len(posts99) >= 2 and f99.sends() == []
           and (state99b.get("follow_up") or {}).get("drafted_at"), failures)

    print("follow-up dates (2026-10-08)")
    _check("an auto 'later' records the promise (date, promised_at) and its sheet row",
           r96.get("decision") == "auto_sent"
           and (state96.get("follow_up") or {}).get("date") == "2026-10-12"
           and (state96.get("follow_up") or {}).get("sheet_row"), failures)
    _check("before the date: not due; on the date (dry): would draft",
           [t["action"] for t in fu_early["threads"]] == ["skip: not due"]
           and [t["action"] for t in fu_dry["threads"]] == ["would draft"], failures)
    _check("on the date: a DRAFT in the lead's existing thread (follow-up: draft only), never sent",
           [t["action"] for t in fu_apply["threads"]] == ["drafted"]
           and len(f96.sends()) == sends96_before == 1, failures)
    _check("...posted under the existing thread, sheet Notes 'follow-up drafted', marked drafted",
           posts96 and all(c["body"].get("thread_ts") == state96.get("thread_ts") for c in posts96)
           and any(FOLLOWUP_DRAFT_REASON in json.dumps(s96.data.get(a96.draft_key(
               (state96b.get("follow_up") or {}).get("draft_id") or "x")) or {}) for _ in [0])
           and (state96b.get("follow_up") or {}).get("drafted_at")
           and any("follow-up drafted" in json.dumps(c["body"]) for c in notes96), failures)
    _check("idempotent: a second run skips it", [t["action"] for t in fu_again["threads"]]
           == ["skip: already drafted"], failures)
    _check("they wrote after the promise: skipped", [t["action"] for t in fu97["threads"]]
           == ["skip: they wrote since"], failures)

    print("a reply found by the 2-minute inbox check (Microsoft senders, 2026-10-08)")
    _check("auto-sent on our SENT's stats_id alone: no reply_message_id / time / body, cc kept",
           r100.get("decision") == "auto_sent" and send100.get("email_stats_id") == "st-1"
           and "reply_message_id" not in send100 and "reply_email_time" not in send100
           and send100.get("cc") == "luka-cc@naironai.com"
           and not any("not in Smartlead" in g for g in r100.get("gate", [])), failures)
    _check("...and the model still sees their reply in the thread", reply_words in user100, failures)
    html100 = str(send100.get("email_body") or "")
    head100, _, quoted100 = html100.partition('<br><div class="gmail_quote">')
    _check("...our answer ends with OUR quote of THEIR message (audit 2026-10-09: it went out with none), Gmail's "
           "format: 'On Thu, Oct 8, 2026 at 3:39 AM EDT Dana Podcast <lukaeric@naironapp.com> wrote:' over "
           "their body; no reply_email_body, exactly one quote",
           "reply_email_body" not in send100 and head100 and reply_words not in head100
           and 'On Thu, Oct 8, 2026 at 3:39 AM EDT Dana Podcast &lt;<a href="mailto:lukaeric@naironapp.com">'
               'lukaeric@naironapp.com</a>&gt; wrote:' in quoted100
           and f"<p>{reply_words}</p></blockquote></div>" in quoted100
           and html100.count(" wrote:") == 1 and "Luka Eric" not in quoted100, failures)
    target_ic2 = draft_ic2.get("target") or {}
    _check("their SECOND reply found by the inbox check (Smartlead has only the first): answered as itself, "
           "never as the older reply; the target is our SENT's stats_id with OUR quote of the new message",
           r_ic2.get("decision") == "draft" and second_ic2 in user_ic2.split("## The reply to answer now")[-1]
           and target_ic2.get("message_id") is None and target_ic2.get("stats_id") == "st-1"
           and (target_ic2.get("quote") or {}).get("email_body") == f"<p>{second_ic2}</p>"
           and reply_words not in str((target_ic2.get("quote") or {}).get("email_body")), failures)
    plain = their_quote_source({"reply_raw": "Yes please.\nThu works\n\nSam", "reply_time": "2026-10-08T15:00:00Z",
                                "reply_from": {"email": "sam@x.com", "name": None}}, {"lead_name": "sam@x.com"})
    _check("their_quote_source: InboxKit's plain text becomes HTML (escaped, line breaks kept); no name known -> "
           "'On ... <sam@x.com> wrote:', never 'Luka Eric'",
           plain == {"time": "2026-10-08T15:00:00Z", "email_body": "<p>Yes please.<br>Thu works</p><p>Sam</p>",
                     "from": "sam@x.com", "from_name": ""}
           and 'EDT &lt;<a href="mailto:sam@x.com">sam@x.com</a>&gt; wrote:' in our_quote(plain, default_name="")
           and "Luka Eric" not in our_quote(plain, default_name=""), failures)
    # Review 2026-10-09: InboxKit's plain text is the WHOLE Gmail-style message, our earlier email under
    # their signature; quoted as is, it sat flat under a second "On ... Luka Eric ... wrote:".
    whole = ("Yes, Thursday works.\n\nSam Lee\nLeasing Director\n\n"
             "On Wed, Oct 7, 2026 at 10:02 AM Luka Eric <l.eric@naironscale.com> wrote:\n\n"
             "> Sam, would a short call work?\n>\n> Best,\n> Luka\n")
    gq = their_quote_source({"reply_raw": whole, "reply_time": "2026-10-08T15:00:00Z",
                             "reply_from": {"email": "sam@x.com", "name": "Sam Lee"}}, {})
    _check("their_quote_source on a whole Gmail-style plain-text reply: their words and signature only, our "
           "earlier email and its 'On ... Luka Eric ... wrote:' line cut",
           gq["email_body"] == "<p>Yes, Thursday works.</p><p>Sam Lee<br>Leasing Director</p>"
           and our_quote(gq, default_name="").count(" wrote:") == 1
           and "Luka" not in our_quote(gq, default_name="") and "short call" not in gq["email_body"], failures)

    print("Smartlead categories (Luka, 2026-10-08)")
    jev_ = lambda t, c=0.9: {"type": t, "confidence": c}
    _check("mapping: yes/later 1, a time we did not book 1, an accepted booking 2, question/objection 5, "
           "objection Jev "
           "not-interested 3; Jev only: OOO none (Smartlead restarts those), left/referral 7, bounce 9, "
           "unsubscribe 3",
           [category_for("yes", "none", False, None), category_for("later", "none", False, None),
            category_for("yes", "new_time_no_tz", False, None), category_for("yes", "none", True, None),
            category_for("question", "none", False, None), category_for("objection", "none", False, None),
            category_for("objection", "none", False, jev_("not_interested")),
            category_for(None, None, False, jev_("out_of_office")),
            category_for(None, None, False, jev_("left_company")),
            category_for("other", "none", False, jev_("referral")),
            category_for(None, None, False, jev_("bounce_or_block")),
            category_for(None, None, False, jev_("unsubscribe"))]
           == [1, 1, 1, 2, 5, 5, 3, None, 7, 7, 9, 3], failures)
    _check("no category for an unsure or 'other' Jev reading; never 4 (code refuses it)",
           category_for(None, None, False, jev_("out_of_office", 0.4)) is None
           and category_for(None, None, False, jev_("other_human")) is None
           and 4 not in INTENT_CATEGORY.values() and 4 not in JEV_CATEGORY.values(), failures)
    try:
        Smartlead(Http(_Fakes().opener), "k").set_category("1", "2", 4)
        refused4 = False
    except ReplyAgentError:
        refused4 = True
    _check("set_category(…, 4) raises before any call", refused4, failures)
    _check("off by default: no category read or write",
           f1.category_posts == [] and "category" not in r1, failures)
    _check("a clear yes: POST /campaigns/4102456/leads/4713616226/category {1, pause_lead false}",
           f60.category_posts == [{"campaign": "4102456", "lead": "4713616226", "category_id": 1,
                                   "pause_lead": False}]
           and (r60.get("category") or {}).get("written") is True
           and (ours60.get("4102456") or {}).get("id") == 1, failures)
    _check("a quiet out-of-office (no thread): no category at all (Smartlead's autoReactivateOOO)",
           r61.get("action") == "quiet" and f61.category_posts == [] and "category" not in r61,
           failures)
    _check("a category someone else set stands: no POST, 'kept'",
           f62.category_posts == [] and (r62.get("category") or {}).get("why")
           == "kept: set by someone else", failures)
    _check("Smartlead's own Out Of Office (6) stands: a yes turn and direct writes of 1, 3 and 7 "
           "make no POST, each 'kept: set by someone else'",
           f62o.category_posts == [] and (r62o.get("category") or {}).get("why")
           == "kept: set by someone else"
           and [d.get("why") for d in direct62o] == ["kept: set by someone else"] * 3
           and all(d.get("current") == 6 and d.get("written") is False for d in direct62o), failures)
    _check("ours can move on: Interested, then a booking -> Meeting Request",
           [p_["category_id"] for p_ in f63.category_posts] == [1, 2]
           and r63b.get("booked") and (r63b.get("category") or {}).get("written") is True, failures)
    _check("a time named but not booked (Book it pending) is Interested (1); Book it upgrades to 2",
           cats66_before == [1] and click66.get("action") == "sent"
           and [p_["category_id"] for p_ in f66.category_posts] == [1, 2]
           and (click66.get("category") or {}).get("id") == 2, failures)
    _check("the slot was taken (nothing booked): Interested (1), never Meeting Request",
           "taken" in r67 and [p_["category_id"] for p_ in f67.category_posts] == [1], failures)
    _check("a later out-of-office writes nothing; a yes never downgrades Meeting Request",
           [p_["category_id"] for p_ in f63.category_posts] == [1, 2] and "category" not in r63c
           and (r63d.get("category") or {}).get("why") == "kept: Meeting Request", failures)
    _check("a Smartlead failure never blocks the reply",
           r64.get("decision") == "auto_sent" and (r64.get("category") or {}).get("written") is False
           and "failed" in (r64.get("category") or {}).get("why", ""), failures)

    a65, f65, s65 = make(category_writes=True)
    r65 = a65.handle_category({"lead_email": "LukaEric@naironapp.com", "campaign_id": "4102456",
                               "category_id": 6})
    r65b = a65.handle_category({"lead_email": "lukaeric@naironapp.com", "campaign_id": "4102456",
                                "category_id": 4})
    r65c = make()[0].handle_category({"lead_email": "x@y.com", "campaign_id": "1", "category_id": 1})
    _check("backfill entry: writes the given category with the same rule; 4 and writes-off refused",
           (r65.get("category") or {}).get("written") is True
           and [p_["category_id"] for p_ in f65.category_posts] == [6]
           and r65b.get("action") == "bad_category_event"
           and r65c.get("action") == "category_writes_off", failures)
    _check("backfill rows: the 8 Oct 6-7 replies, never category 4",
           len(CATEGORY_BACKFILL) == 8 and all(c in (1, 6, 7) for _, _, c in CATEGORY_BACKFILL),
           failures)

    print("failures are never silent")
    fail_posts = [p for p in f10.slack("chat.postMessage") if "Couldn't draft" in p["body"]["text"]]
    _check("model HTTP 500 -> 'Couldn't draft' in the thread",
           r10.get("decision") == "failed" and len(fail_posts) == 1
           and fail_posts[0]["body"].get("thread_ts"), failures)
    _check("model output not JSON -> failure message",
           r10b.get("decision") == "failed" and "JSON" in r10b.get("error", ""), failures)
    _check("Smartlead thread unreadable -> failure message, model never called",
           r10c.get("decision") == "failed" and f10c.model_calls() == []
           and any("Couldn't draft" in p["body"]["text"] for p in f10c.slack("chat.postMessage")),
           failures)
    _check("state store unreadable -> one top-level failure message",
           r17.get("action") == "state_unreadable"
           and len(f17.slack("chat.postMessage")) == 1
           and "thread_ts" not in f17.slack("chat.postMessage")[0]["body"], failures)

    print("the Send button")
    _check("Send -> sent now (no scheduled_time) with the draft's text",
           r11.get("action") == "sent" and len(send11) == 1
           and "scheduled_time" not in send11[0]["body"]
           and "Luka will come back" in send11[0]["body"]["email_body"], failures)
    _check("draft message updated to 'Sent by luka'",
           any("Sent by luka" in u["body"]["text"] for u in updates11), failures)
    _check("draft stored as sent by luka", draft_after.get("status") == "sent"
           and draft_after.get("sent_by") == "luka", failures)
    _check("Send twice -> second is a no-op",
           r12.get("action") == "noop" and sends12 == 0, failures)
    _check("the Open in Smartlead link is ignored", r18.get("action") == "ignored", failures)
    _check("a failed send leaves the draft pending (retryable) and says so",
           r19b.get("action") == "send_failed" and draft19.get("status") == "pending"
           and any("Send failed" in p["body"]["text"] for p in f19.slack("chat.postMessage")),
           failures)

    print("speed to lead (Luka, 2026-10-09)")

    def speed_lines(posts: list) -> list[str]:
        return [e.get("text", "") for p_ in posts for b in p_["body"].get("blocks") or []
                if b.get("type") == "context" for e in b.get("elements") or []
                if "Speed to lead" in e.get("text", "")]

    def sent_posts(fakes) -> list:
        return [p_ for p_ in fakes.slack("chat.postMessage")
                if p_["body"].get("text", "").startswith(("Sent to", "Scheduled to"))]

    auto_last = (posts1[1]["body"]["blocks"][-1] if len(posts1) > 1 else {})
    _check("auto-send: '~3m 00s · auto-reply' as the last context line of the scheduled message",
           auto_last.get("type") == "context"
           and auto_last["elements"][0]["text"] == "⏱ Speed to lead: ~3m 00s · auto-reply"
           and r1.get("speed_to_lead_s") == 180, failures)
    _check("auto-send: thread state speed_to_lead = [{at: scheduled time, seconds 180, by auto-reply}]",
           st1.get("speed_to_lead") == [{"at": _iso(reply_at + timedelta(seconds=180)),
                                         "seconds": 180, "by": SPEED_AUTO}], failures)
    _check("booking confirmation and 'That time just got taken' auto-sends carry '~… · auto-reply'",
           rB1.get("decision") == "auto_sent" and rB2.get("decision") == "auto_sent"
           and [l.endswith("· auto-reply") and "~" in l for l in speed_lines(sent_posts(fB1))] == [True]
           and [l.endswith("· auto-reply") and "~" in l for l in speed_lines(sent_posts(fB2))] == [True],
           failures)
    sent2 = sent_posts(f2)
    state2 = s2.data.get(a2.thread_key("lukaeric@naironapp.com")) or {}
    _check("Send: '0m 40s · sent by luka' on the message showing the sent text (no '~')",
           len(sent2) == 1 and speed_lines(sent2) == ["⏱ Speed to lead: 0m 40s · sent by luka"]
           and sent2[0]["body"]["blocks"][-1]["type"] == "context"
           and r11.get("speed_to_lead_s") == 40, failures)
    _check("Send: thread state gets {at: now, seconds 40, by luka}; the message ts kept on the draft",
           (state2.get("speed_to_lead") or [None])[-1] == {"at": _iso(now), "seconds": 40, "by": "luka"}
           and draft_after.get("sent_message_ts"), failures)
    _check("an objection draft sent by Send gets the line (it answers their no)",
           any(l.endswith("· sent by luka") for l in speed_lines(sent_posts(f87))), failures)
    _check("a follow-up on a promised date, sent by Send: sent, but no line and no record",
           r_sp.get("decision") == "auto_sent" and r_sp_send.get("action") == "sent"
           and any(p_["body"]["text"].startswith("Sent to") for p_ in sp_posts)
           and speed_lines(sp_posts) == [] and r_sp_send.get("speed_to_lead_s") is None
           and [e.get("by") for e in state_sp.get("speed_to_lead") or []] == [SPEED_AUTO], failures)
    _check("the sheet's Minutes to reply (L) is the same number: round(seconds / 60)",
           rows30 and r30.get("speed_to_lead_s") is not None
           and rows30[0][11] == round(r30["speed_to_lead_s"] / 60) == 3, failures)
    _check("format: 3m 05s, 59m 59s | 1h 00m at 1 h, 47h 59m | 2d 0h at 48 h, 3d 4h",
           [format_speed(s_) for s_ in (185, 3599, 3600, 48 * 3600 - 1, 48 * 3600, 3 * 86400 + 4 * 3600 + 59)]
           == ["3m 05s", "59m 59s", "1h 00m", "47h 59m", "2d 0h", "3d 4h"], failures)
    john_s = speed_seconds(_parse_time("2026-10-08T14:32:15Z"), _parse_time("2026-10-09T09:52:43Z"))
    _check("John (2026-10-08 14:32:15Z -> 10-09 09:52:43Z): '19h 20m · sent by luka', sheet 1160 min",
           speed_line(john_s, "luka") == "⏱ Speed to lead: 19h 20m · sent by luka"
           and minutes_to_reply(_parse_time("2026-10-08T14:32:15Z"), _parse_time("2026-10-09T09:52:43Z"))
           == 1160 and speed_seconds(None, _parse_time("2026-10-09T09:52:43Z")) is None
           and with_speed([{"type": "section"}], None, "luka") == [{"type": "section"}], failures)

    print("the model call")
    req = f1.model_calls()[0] if f1.model_calls() else {"body": {}, "headers": {}}
    body = req["body"] or {}
    _check("POST to OpenRouter, Bearer key, default model",
           req.get("url") == OPENROUTER_URL and body.get("model") == DEFAULT_MODEL
           and req["headers"].get("Authorization") == f"Bearer {key_or}", failures)
    _check("strict json_schema + reasoning effort high + 150 s timeout",
           body.get("response_format", {}).get("json_schema", {}).get("strict") is True
           and body.get("reasoning") == {"effort": "high"} and req.get("timeout") == MODEL_TIMEOUT_S,
           failures)
    system = (body.get("messages") or [{}])[0].get("content", "")
    user = (body.get("messages") or [{}, {}])[1].get("content", "")
    _check("system = every pack file + this lane's playbook only + assets + instructions",
           all(f"## {n}" in system for n in PACK_FILES) and "## playbooks/podcast.md" in system
           and "playbooks/sales.md" not in system and booking in system
           and "# Instructions" in system, failures)
    _check("user = date, lane, asset, CRM record, whole thread (quotes cut), the new reply",
           "Lane: podcast" in user and f"calendar = {booking}" in user
           and "Dev Test Realty" in user and "Luka -> them" in user and "them -> Luka" in user
           and "On Wed Luka wrote" not in user and reply_words in user, failures)

    _digest_selftest(make, now, failures)
    _booking_selftest(make, now, failures)

    print("helpers")
    _check("lane_of reads prod and dev campaign names",
           lane_of("podcast/Leasing/L4/C-suite/11-250/guest-invite") == "podcast"
           and lane_of("dev-fastreply/mentorship/advice") == "mentorship"
           and lane_of("foo/bar") is None and lane_of(None) is None, failures)
    _check("plus-addressed test lead resolves to the base persona",
           (dev_fixtures.lookup("LukaEric+t2@NaironApp.com") or {}).get("name") == "Dana Podcast"
           and dev_fixtures.lookup("stranger@naironapp.com") is None, failures)
    wp1 = dev_fixtures.lookup("Luka.Eric+WP1@naironapp.com") or {}
    rec_wp1 = dev_fixtures.DevFixtureAttio().resolve_by("people", "email_addresses",
                                                        "luka.eric+l1a@naironapp.com") or {}
    _check("an exact fixture address wins over its base persona (2026-10-12): +wp1 is Jennifer with her "
           "colleagues, +l1a resolves to Brittany (L1) on the ingest side, +t3 is still Sam",
           wp1.get("name") == "Jennifer Testcase" and wp1.get("target_level") == "L3"
           and any(c.get("name") == "Marcia Hayward" for c in (wp1.get("company") or {}).get("colleagues") or [])
           and (rec_wp1.get("values") or {}).get("name") == [{"full_name": "Brittany Testcase"}]
           and (rec_wp1.get("values") or {}).get("target_level") == [{"option": {"title": "L1"}}]
           and (dev_fixtures.lookup("luka.eric+t3@naironapp.com") or {}).get("name") == "Sam Sales",
           failures)
    _check("thread keys stay per exact address",
           a1.thread_key("lukaeric+t2@naironapp.com") != a1.thread_key("lukaeric@naironapp.com"),
           failures)
    _check("html_to_text keeps lines, cuts Outlook/Gmail history",
           html_to_text("<p>Yes please<br>Thursday works</p><div id=\"divRplyFwdMsg\">From: x</div>")
           == "Yes please\nThursday works"
           and html_to_text("Sure.\n\nOn Wed, Oct 8, 2026 at 3:33 AM Luka <l@x.com> wrote:\n> hi")
           == "Sure.", failures)
    _check("text_to_html escapes and paragraphs",
           text_to_html("a < b\nc\n\nBest,\nLuka") == "<p>a &lt; b<br>c</p><p>Best,<br>Luka</p>",
           failures)
    with tempfile.TemporaryDirectory() as tmp:
        with open(os.path.join(tmp, "assets.json"), "w") as f:
            json.dump({"_doc": "x", "booking_link": "", "tour_video_url": ""}, f)
        merged = load_assets(tmp, json.dumps({"booking_link": booking}))
    _check("assets.json + REPLY_ASSETS_JSON override, notes dropped",
           merged == {"booking_link": booking, "tour_video_url": ""}, failures)
    repo_assets = load_assets(pack_dir)
    repo_cals = repo_assets.get("calendars") or {}
    _check("repo assets.json: one Cal.com event per lane (team for sales), the tour video set",
           set(repo_cals) == set(LANES)
           and repo_cals["sales"].get("team") == "nairon-ai"
           and repo_cals["sales"].get("link") == "https://cal.com/team/nairon-ai/nairon-demo-call"
           and repo_cals["podcast"].get("event") == "podcast-guest-call"
           and repo_cals["mentorship"].get("event") == "mentor-call"
           and repo_cals["content"].get("event") == "content-advice-call"
           and all(c.get("user") == "luka-eric-vuqogn" for k, c in repo_cals.items() if k != "sales")
           and repo_assets.get("tour_video_url") == "https://naironai.com/voice-agent#video", failures)
    _check("lane assets: the old booking_link keys still work as a fallback",
           lane_asset("podcast", {"booking_link": booking}) == ("calendar", booking)
           and lane_asset("content", {}) == ("calendar", "")
           and lane_asset("x", {"booking_link": booking}) == (None, ""), failures)
    _selftest_named_links(pack_dir, failures)
    _check("Config.from_env: kill switch defaults off, delay 180, cap 2",
           (lambda c: (c.autosend, c.send_delay_seconds, c.max_auto_sends, c.model))(
               Config.from_env({})) == (False, 180, 2, DEFAULT_MODEL), failures)
    _selftest_concurrency(failures, make, event, history, yes_out, question_out, now, out)
    _selftest_send_hygiene(failures, make, event, history, yes_out, sheet_cfg, out)

    print("every reply CCs Luka (2026-10-08: \"ALL replies!\")")
    _check("every reply-email-thread call in this run (auto, Send, Book it, booking confirmations, "
           "objection, follow-up, replay) carries cc = REPLY_CC",
           len(_Fakes.all_reply_sends) >= 20
           and all(str(b.get("cc")).split(",")[0] == "luka-cc@naironai.com" for b in _Fakes.all_reply_sends),
           failures)
    f_cc = _Fakes()
    a_cc = Agent(Config(slack_token="x", smartlead_key="k", openrouter_key="o", channel="C",
                        reply_cc=""), MemoryStore(), opener=f_cc.opener, now=lambda: now, log=lambda l: None)
    a_cc._send({"target": {"stats_id": "st", "message_id": "<m>", "time": _iso(now), "email_body": ""},
                "campaign_id": "1"}, "Hi", schedule=False)
    _check("REPLY_CC empty: no cc key; REPLY_CC 'a@x.com, b@x.com' is read comma-separated",
           "cc" not in ((f_cc.sends() or [{}])[0].get("body") or {})
           and Config.from_env({"REPLY_CC": " a@x.com, b@x.com ,"}).reply_cc == "a@x.com,b@x.com", failures)
    _check("referral campaign pushes carry no cc (campaign emails, not replies)",
           not any("cc" in json.dumps(push) for push in f40.lead_pushes), failures)

    print("status reactions on the parents (Luka, 2026-10-09: ✅ cleared / 🟠 pending / ⚪ archived)")
    C_, P_, A_ = REACTION_CLEARED, REACTION_PENDING, REACTION_ARCHIVED

    def at(minutes):
        return _iso(now + timedelta(minutes=minutes))

    thread_cases = [
        ("nothing pending, nothing sent", {}, A_),
        ("an open draft", {"last_reply_at": at(0), "open_drafts": ["d1"], "last_draft_at": at(1)}, P_),
        ("a pending Book it (an open draft)", {"last_reply_at": at(0), "open_drafts": ["b1"],
                                              "last_draft_at": at(1), "bookings": []}, P_),
        ("their reply unanswered (a failed draft, no Smartlead ids)", {"last_reply_at": at(0)}, P_),
        ("sent or auto-sent (scheduled counts)", {"last_reply_at": at(0), "last_sent_at": at(1),
                                                  "open_drafts": []}, C_),
        ("a confirmed booking", {"last_reply_at": at(0), "bookings": [{"at": at(1)}]}, C_),
        ("a follow-up draft on its date after a send", {"last_reply_at": at(0), "last_sent_at": at(1),
                                                        "open_drafts": ["fu"], "last_draft_at": at(600)}, P_),
        ("a new reply in a cleared thread", {"last_reply_at": at(5), "last_sent_at": at(1)}, P_),
        ("closed after a second no", {"kind": "objection", "last_reply_at": at(5), "last_sent_at": at(1),
                                      "objection": {"closed_at": at(5), "sent_at": at(1)}}, A_),
        ("an older thread with no last_reply_at, sent (Greg, prod)", {"last_sent_at": at(1),
                                                                     "open_drafts": []}, C_),
    ]
    bad = [label for label, st, want in thread_cases if status_reaction(st) != want]
    _check("status_reaction: " + "; ".join(f"{label} -> {REACTION_EMOJI[w]}" for label, _, w in thread_cases)
           + (f" [wrong: {bad}]" if bad else ""), not bad, failures)
    _check("referral_reaction: pending/queuing 🟠, queued ✅, skipped/stale/unknown ⚪",
           [referral_reaction({"status": s_}) for s_ in ("pending", "queuing", "queued", "skipped", "stale", None)]
           == [P_, P_, C_, A_, A_, A_], failures)

    def rx_calls(fakes, ts=None):
        return [(c["url"].rsplit(".", 1)[-1], c["body"]["name"]) for c in fakes.calls
                if c["url"] in (SLACK_API + "reactions.add", SLACK_API + "reactions.remove")
                and (ts is None or c["body"].get("timestamp") == ts)]

    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(out):
        # draft -> Send -> a new reply -> draft, on a clock that moves
        aR, fR, sR = make()
        clock = [now]
        aR.now = lambda: clock[0]
        fR.history = history()
        fR.model_outputs = [question_out]
        rR1 = aR.handle_reply(event())
        keyR = aR.thread_key("lukaeric@naironapp.com")
        tsR = (sR.data.get(keyR) or {}).get("thread_ts")
        onR1, stR1 = list(fR.reactions.get(tsR) or []), dict(sR.data.get(keyR) or {})
        clock[0] = now + timedelta(minutes=1)
        rR2 = aR.handle_action({"action": "send", "draft_id": rR1.get("draft_id"), "user_name": "luka"})
        onR2, stR2 = list(fR.reactions.get(tsR) or []), dict(sR.data.get(keyR) or {})
        clock[0] = now + timedelta(minutes=5)
        fR.history = history() + [{"type": "REPLY", "time": _iso(clock[0]), "stats_id": "st-1",
                                   "message_id": "<r2@mail.com>", "email_body": "<p>One more thing?</p>"}]
        fR.model_outputs = [question_out]
        rR3 = aR.handle_reply(event(mid="<r2@mail.com>", text="One more thing?"))
        onR3, stR3 = list(fR.reactions.get(tsR) or []), dict(sR.data.get(keyR) or {})
        callsR = rx_calls(fR, tsR)
        before_again = len(rx_calls(fR))
        aR._sync_thread_reaction(sR.get(keyR))
        aR._set_status(sR.get(keyR), "draft waiting for Send")
        again_calls = len(rx_calls(fR)) - before_again
        # a clear yes auto-sends: straight to ✅, never 🟠 first
        aY, fY, sY = make()
        fY.history = history()
        fY.model_outputs = [yes_out]
        rY = aY.handle_reply(event())
        tsY = (sY.data.get(aY.thread_key("lukaeric@naironapp.com")) or {}).get("thread_ts")
        # an objection thread closed by a second no -> ⚪
        aZ, fZ, sZ = make()
        sZ.put(aZ.thread_key("lukaeric@naironapp.com"),
               {"channel": "C-TEST", "thread_ts": "7.7", "kind": "objection", "lead_email": "lukaeric@naironapp.com",
                "lead_name": "Dana Podcast", "auto_sends": 0, "manual_sends": 1, "processed_message_ids": [],
                "parent_blocks": [_section("x")], "last_reply_at": at(-60), "last_sent_at": at(-30),
                "objection": {"type": "soft_no", "sent_at": at(-30)}, "reaction": C_})
        fZ.reactions["7.7"] = [C_]
        rZ = aZ.handle_reply(event(positive=False, needs=False, mid="<no2@x>", text="No thanks.",
                                   reply_class={"type": "not_interested", "confidence": 0.9}))
        # missing_scope (the bot before reactions:write): logged, never blocks
        aM, fM, sM = make()
        fM.reaction_error = "missing_scope"
        fM.history = history()
        fM.model_outputs = [yes_out]
        logs_m = len(logs)
        rM = aM.handle_reply(event())
        failed_m = [l for l in logs[logs_m:] if '"kind": "reaction_failed"' in l]
        stM = sM.data.get(aM.thread_key("lukaeric@naironapp.com")) or {}
        aM2, fM2, _ = make()
        fM2.reaction_error = "missing_scope"
        fM2.history = history()
        fM2.model_outputs = [question_out]
        rM2a = aM2.handle_reply(event())
        rM2b = aM2.handle_action({"action": "send", "draft_id": rM2a.get("draft_id"), "user_name": "luka"})
        # the backfill: every thread and referral parent, dry first
        aB, fB, sB = make()
        th = lambda e: aB.thread_key(e)
        sB.put(th("sent@x.com"), {"channel": "C-TEST", "thread_ts": "1.1", "lead_email": "sent@x.com",
                                  "last_reply_at": at(0), "last_sent_at": at(1), "open_drafts": []})
        sB.put(th("draft@x.com"), {"channel": "C-TEST", "thread_ts": "1.2", "lead_email": "draft@x.com",
                                   "kind": "objection", "objection": {"draft_id": "d"}, "last_reply_at": at(0),
                                   "open_drafts": ["d"], "last_draft_at": at(1)})
        sB.put(th("closed@x.com"), {"channel": "C-TEST", "thread_ts": "1.3", "lead_email": "closed@x.com",
                                    "kind": "objection", "objection": {"closed_at": at(2)},
                                    "last_reply_at": at(2), "last_sent_at": at(1)})
        sB.put(th("stub@x.com"), {"channel": "C-TEST", "thread_ts": None, "lead_email": "stub@x.com",
                                  "kind": "followup", "follow_up": {"date": "2026-10-13"}})
        sB.put(aB.referral_key("q@x.com"), {"y_email": "q@x.com", "status": "queued",
                                            "card": {"channel": "C-TEST", "ts": "2.2", "parent_ts": "2.1"}})
        sB.put(aB.referral_key("old@x.com"), {"y_email": "old@x.com", "status": "skipped",
                                              "card": {"channel": "C-TEST", "ts": "3.1"}})
        sB.put(aB.referral_key("stale@x.com"), {"y_email": "stale@x.com", "status": "stale"})
        fB.reactions["1.1"] = [P_]          # a reaction the bot added before its state was saved
        fB.reactions["1.2"] = [P_]          # already right on Slack: already_reacted is not an error
        snapshot = json.dumps(sB.data, sort_keys=True)
        logs_b = len(logs)
        dryB = aB.backfill_reactions(apply=False)
        dry_calls, dry_same = len(rx_calls(fB)), json.dumps(sB.data, sort_keys=True) == snapshot
        appB = aB.backfill_reactions(apply=True)
        failed_b = [l for l in logs[logs_b:] if '"kind": "reaction_failed"' in l]
        calls_b = len(rx_calls(fB))
        app2 = aB.backfill_reactions(apply=True)
        calls_b2 = len(rx_calls(fB)) - calls_b

    _check("draft posted -> 🟠 on the parent, kept on the thread state",
           rR1.get("decision") == "draft" and onR1 == [P_] and stR1.get("reaction") == P_, failures)
    _check("Send -> ✅, the 🟠 removed (exactly one reaction)",
           rR2.get("action") == "sent" and onR2 == [C_] and stR2.get("reaction") == C_, failures)
    _check("a new reply in the cleared thread gets a draft -> 🟠 again, ✅ removed",
           rR3.get("decision") == "draft" and onR3 == [P_] and stR3.get("reaction") == P_, failures)
    _check("the calls: add 🟠 | add ✅, remove 🟠 | add 🟠, remove ✅ (add first, then remove)",
           callsR == [("add", P_), ("add", C_), ("remove", P_), ("add", P_), ("remove", C_)], failures)
    _check("idempotent: the same reaction again (sync, or a second draft status) makes no Slack call",
           again_calls == 0, failures)
    _check("a clear yes auto-sends (scheduled) -> ✅ straight away, never 🟠 first",
           rY.get("decision") == "auto_sent" and rx_calls(fY, tsY) == [("add", C_)], failures)
    _check("a second no closes the objection thread -> ⚪, ✅ removed",
           rZ.get("action") == "objection_closed" and fZ.reactions.get("7.7") == [A_]
           and (sZ.data.get(aZ.thread_key("lukaeric@naironapp.com")) or {}).get("reaction") == A_, failures)
    parent40_on = f40.reactions.get(str(parent40_ts)) or []
    _check("referral card posted -> 🟠, Approve & queue -> ✅ (on the 2-line parent, not the card)",
           rx_calls(f40, str(parent40_ts)) == [("add", P_), ("add", C_), ("remove", P_)]
           and parent40_on == [C_] and rx_calls(f40, str((rec40.get("card") or {}).get("ts"))) == []
           and (s40.data.get(a40.referral_key("alexandrah@pmcpropertygroup.com")) or {}).get("reaction") == C_,
           failures)
    p50 = str((rec51.get("card") or {}).get("parent_ts"))
    _check("referral Skip -> ⚪, 🟠 removed",
           r51.get("action") == "skipped" and f50.reactions.get(p50) == [A_]
           and rx_calls(f50, p50) == [("add", P_), ("add", A_), ("remove", P_)] and rec51.get("reaction") == A_,
           failures)
    _check("missing_scope never blocks: the auto-send went out, one reaction_failed line with the error, "
           "no reaction stored (a later backfill retries)",
           rM.get("decision") == "auto_sent" and len(fM.sends()) == 1 and len(failed_m) == 1
           and "missing_scope" in failed_m[0] and "reaction" not in stM, failures)
    _check("missing_scope never blocks the Send button either",
           rM2a.get("decision") == "draft" and rM2b.get("action") == "sent" and len(fM2.sends()) == 1, failures)
    by_lead = {t["lead"]: t for t in appB.get("targets") or []}
    dry_by = {t["lead"]: t for t in dryB.get("targets") or []}
    _check("backfill dry: each target and its reaction printed, no Slack call, nothing saved",
           dry_calls == 0 and dry_same
           and {k: (t["reaction"], t["action"]) for k, t in dry_by.items()} == {
               "sent@x.com": (C_, "would set"), "draft@x.com": (P_, "would set"),
               "closed@x.com": (A_, "would set"), "stub@x.com": (None, "skip: no parent message"),
               "q@x.com": (C_, "would set"), "old@x.com": (A_, "would set"),
               "stale@x.com": (None, "skip: no card")}, failures)
    _check("backfill apply: one reaction per parent (old card on card.ts, 2-line card on parent_ts), "
           "stale 🟠 taken off, already_reacted is no error",
           appB.get("set") == 5 and appB.get("failed") == 0 and not failed_b
           and fB.reactions.get("1.1") == [C_] and fB.reactions.get("1.2") == [P_]
           and fB.reactions.get("1.3") == [A_] and fB.reactions.get("2.1") == [C_]
           and fB.reactions.get("3.1") == [A_] and "2.2" not in fB.reactions
           and by_lead["sent@x.com"]["action"] == "set"
           and (sB.data.get(th("draft@x.com")) or {}).get("reaction") == P_
           and (sB.data.get(aB.referral_key("old@x.com")) or {}).get("reaction") == A_, failures)
    _check("backfill again: idempotent, every target unchanged or skipped, no Slack call",
           calls_b2 == 0 and app2.get("set") == 0
           and all(t["action"] in ("unchanged", "skip: no parent message", "skip: no card")
                   for t in app2.get("targets") or []), failures)

    print("failure alerts and health (2026-10-09)")
    fa, ffa, sfa = make()
    sfa.put(fa.thread_key("dana@x.com"), {"channel": "C-THREADS", "thread_ts": "1760000000.000777",
                                          "lead_email": "dana@x.com", "open_drafts": ["d-open"],
                                          "last_draft_at": "2026-10-08T05:00:00.000Z"})
    sfa.put(fa.thread_key("sam@x.com"), {"channel": "C-THREADS", "thread_ts": "1760000000.000888",
                                         "lead_email": "sam@x.com", "open_drafts": []})
    ok_in = fa.crash_alert("Dana@X.com", "KeyError: 'thread_ts'", lead_name="Dana Hart")
    ok_top = fa.crash_alert("nobody@x.com", "RuntimeError: boom")
    fa_posts = [c["body"] for c in ffa.slack("chat.postMessage")]
    _check("crash alert: '⚠️ Fast reply crashed for <lead>: <reason>' in the lead's thread",
           ok_in is True and fa_posts[0]["text"] == "⚠️ Fast reply crashed for Dana Hart: KeyError: 'thread_ts'"
           and fa_posts[0]["channel"] == "C-THREADS" and fa_posts[0]["thread_ts"] == "1760000000.000777",
           failures)
    _check("crash alert: no thread state -> top-level in #alerts",
           ok_top is True and fa_posts[1]["channel"] == "C-TEST" and "thread_ts" not in fa_posts[1]
           and fa_posts[1]["text"] == "⚠️ Fast reply crashed for nobody@x.com: RuntimeError: boom", failures)

    def fa_boom(*args, **kwargs):
        raise ValueError(reply_words)
    fa._handle_reply = fa_boom
    before_fa = len(ffa.slack("chat.postMessage"))
    r_fa = fa.handle_reply(event(email="dana@x.com", mid="<crash@x>"))
    crash_post = (ffa.slack("chat.postMessage")[before_fa:] or [{}])[0].get("body") or {}
    _check("a reply turn that raises: 'crashed', alert in the lead's thread, the reply's words never in it",
           r_fa.get("action") == "crashed" and crash_post.get("thread_ts") == "1760000000.000777"
           and crash_post.get("text") == "⚠️ Fast reply crashed for Dana Podcast: ValueError", failures)
    sfa.put(fa.draft_key("d-open"), {"id": "d-open", "status": "pending", "lead_email": "dana@x.com",
                                     "lead_name": "Dana Hart", "reply_text": reply_words})
    fa._handle_action = fa_boom
    before_fa = len(ffa.slack("chat.postMessage"))
    r_fa_send = fa.handle_action({"action": "send", "draft_id": "d-open", "user_name": "luka"})
    send_post = (ffa.slack("chat.postMessage")[before_fa:] or [{}])[0].get("body") or {}
    _check("a Send click that raises: 'crashed', alert names the draft's lead, in its thread, "
           "never the draft's text",
           r_fa_send.get("action") == "crashed" and send_post.get("thread_ts") == "1760000000.000777"
           and send_post.get("text") == "⚠️ Fast reply crashed for Dana Hart: ValueError", failures)

    class _FakeTimer:
        made: list = []

        def __init__(self, delay, fn):
            self.delay, self.fn, self.cancelled, self.daemon = delay, fn, False, False
            _FakeTimer.made.append(self)

        def start(self):
            pass

        def cancel(self):
            self.cancelled = True

    ga, fga, _ = make()
    guard = CrashGuard(ga, {"kind": "followups", "apply": True}, remaining_ms=299_500, timer=_FakeTimer)
    timer = _FakeTimer.made[-1]
    first = timer.fn()
    second = guard.crashed(RuntimeError("late"))
    guard.cancel()
    g_posts = [c["body"]["text"] for c in fga.slack("chat.postMessage")]
    _check("CrashGuard: the timer is set 20 s before the Lambda's limit and posts ONE near-timeout alert",
           abs(timer.delay - 279.5) < 0.01 and first is True and second is False and timer.cancelled
           and g_posts == ["⚠️ Fast reply crashed for the followups run: still running 20 s before the "
                           "Lambda's time limit, about to be cut off. Check the thread; reply in "
                           "Smartlead if nothing follows"], failures)
    ga2, fga2, _ = make()
    CrashGuard(ga2, {"kind": "reply", "event": {"lead_email": "kim@x.com", "lead_name": "Kim",
                                                "reply_text": reply_words}}).crashed(
        RuntimeError(f"model said: {reply_words}"))
    ga3, fga3, sga3 = make()
    sga3.put(ga3.draft_key("d-9"), {"id": "d-9", "lead_email": "lee@x.com", "lead_name": "Lee"})
    CrashGuard(ga3, {"kind": "slack_action", "payload": {"action": "send", "draft_id": "d-9"}}).crashed(
        KeyError("x"))
    ga4, fga4, _ = make()
    real = CrashGuard(ga4, {"kind": "reply", "event": {"lead_email": "pat@x.com"}},
                      remaining_ms=20_050)
    for _ in range(100):
        if real.posted:
            break
        time.sleep(0.02)
    real.cancel()
    _check("CrashGuard: an escaped exception names the lead with the class only (never the reply), a "
           "Send click names the draft's lead, and a real timer fires before the limit",
           [c["body"]["text"] for c in fga2.slack("chat.postMessage")]
           == ["⚠️ Fast reply crashed for Kim: RuntimeError"]
           and [c["body"]["text"] for c in fga3.slack("chat.postMessage")]
           == ["⚠️ Fast reply crashed for Lee: KeyError: 'x'"]
           and real.posted and len(fga4.slack("chat.postMessage")) == 1, failures)

    def ms(delta: timedelta) -> int:
        return int((now - delta).timestamp() * 1000)
    fa_lines = [
        (ms(timedelta(days=3)), 'fastreply {"kind": "reply", "ok": true, "lead": "a@x.com"}'),
        (ms(timedelta(hours=26)), 'fastreply {"kind": "slack_error", "lead": "old@x.com", "error": "x"}'),
        (ms(timedelta(hours=2)), 'fastreply {"kind": "sheet_failed", "lead": "a@x.com", "error": "invalid_grant"}'),
        (ms(timedelta(hours=1)), 'fastreply {"action": "crashed", "error": "KeyError", "kind": "reply", '
                                 '"lead": "b@x.com", "ok": false}'),
        (ms(timedelta(minutes=30)), 'fastreply {"decision": "failed", "error": "model timeout", '
                                    '"kind": "reply", "lead": "c@x.com", "ok": true}'),
        (ms(timedelta(minutes=10)), 'fastreply {"kind": "health", "open_drafts": 1}'),
        (ms(timedelta(minutes=9)), "START RequestId: 1234 Version: $LATEST"),
        (ms(timedelta(minutes=8)), "fastreply {not json"),
    ]
    data_before = json.dumps(sfa.data, sort_keys=True)
    calls_before = len(ffa.calls)
    h_ok = fa.health(read_logs=lambda since: [line for line in fa_lines if line[0] >= since])
    _check("health: open drafts from the thread states, errors in the last 24 h by kind, newest first",
           h_ok.get("ok") is True and h_ok["open_drafts"] == 1 and h_ok["threads_with_open_drafts"] == 1
           and h_ok["oldest_open_draft_at"] == "2026-10-08T05:00:00.000Z" and h_ok["errors"] == 3
           and h_ok["errors_by_kind"] == {"reply:crashed": 1, "reply:draft_failed": 1, "sheet_failed": 1}
           and [e["lead"] for e in h_ok["recent_errors"]] == ["c@x.com", "b@x.com", "a@x.com"], failures)
    _check("health: the last fastreply line (its own health lines and non-fastreply lines skipped)",
           h_ok["last_log_at"] == _iso(now - timedelta(minutes=30)) and h_ok["last_log_kind"] == "reply"
           and h_ok["last_reply_at"] == h_ok["last_log_at"] and h_ok["logs"] == "ok", failures)
    _check("health is read-only: no store write, no Slack or vendor call",
           json.dumps(sfa.data, sort_keys=True) == data_before and len(ffa.calls) == calls_before, failures)

    class _Denied(Exception):
        response = {"Error": {"Code": "AccessDeniedException"}}

    def fa_denied(since):
        raise _Denied("no")
    h_denied = fa.health(read_logs=fa_denied)
    h_none = fa.health()
    _check("health: unreadable logs say why; the draft count still comes back",
           h_denied["logs"] == "unreadable (AccessDeniedException)" and h_denied["errors"] is None
           and h_denied["open_drafts"] == 1 and h_none["logs"] == "no log reader", failures)
    shown = format_health(h_ok, now=now)
    _check("health CLI lines: last log, open drafts, errors by kind, the newest error first",
           "- last fastreply log: Thu Oct 8, 3:10 AM EDT (30 min ago) · reply" in shown
           and "- open drafts waiting for Send: 1 in 1 thread(s), oldest Thu Oct 8, 1:00 AM EDT (2 h ago)"
           in shown
           and "- errors, last 24 h: 3 (reply:crashed 1, reply:draft_failed 1, sheet_failed 1)" in shown
           and shown.index("c@x.com") < shown.index("b@x.com")
           and "- logs: unreadable (AccessDeniedException)" in format_health(h_denied, now=now), failures)

    _unsubscribe_selftest(make, event, history, failures, out, logs)
    _review_selftest(make, event, history, yes_out, question_out, now, failures, out, logs)
    _booking_sends_selftest(make, event, history, yes_out, question_out, now, failures, out)

    print("nothing private in logs or output")
    printed = out.getvalue() + "\n".join(logs)
    _check("no key in any log line (Slack, Smartlead, OpenRouter, Google, Exa)",
           not any(k in printed for k in (key_slack, key_sl, key_or, "gs-SECRET-xyz",
                                         "rt-SECRET-abc", "ya29.selftest-ACCESS", "exa-SECRET-key")),
           failures)
    _check("no reply text in any log line",
           reply_words not in printed and "Luka will come back" not in printed, failures)
    _check("one JSON log line per call", all(line.startswith("fastreply {") for line in logs),
           failures)

    # The chase (2026-10-09): chase.py's own checks + `chase_selftest` below.
    failures += chase_mod.selftest()

    print(f"\n{len(failures)} failing check(s)" if failures else "\nall reply_agent checks passed")
    return failures


# ─────────────────────────────────────────────────────────── morning digest
# Luka, 2026-10-09: "morning digest of all drafts. and they can be in the
# threads". `Agent.digest` posts ONE top-level #alerts message listing every
# item waiting on him, oldest first, each line linking to its thread.

DIGEST_TYPES = ("reply draft", "follow-up", "objection", "referral", "unsubscribe?")


EVENT_LABELS = {"podcast-guest-call": "Podcast intro call", "nairon-demo-call": "Demo call",
                "mentor-call": "Mentorship call", "content-advice-call": "Content call"}


def booking_blocks(status: str, *, name: str, company: str, event: str, when: str, booked_with: str,
                   lane: str = "", link: str = "", note: str = "") -> tuple[str, list]:
    """The #alerts card for a Cal.com booking (Luka, 2026-10-19: "bookings are
    something we want to celebrate so they need to be slightly bigger"): a
    header, then who / company / which call / when / booked with, then a
    context line. A cancellation is one quiet line."""
    m = events_mod._mrkdwn
    call = EVENT_LABELS.get(event, event or "a call")
    who = name + (f" ({company})" if company else "")
    if status == "Cancelled":
        text = f"\u274C Call cancelled · {who} · {call} · {when}"
        return text, [_context(m(text) + (f" · <{link}|open thread>" if link else ""))]
    head = "\U0001F389 Call booked!" if status == "Booked" else "\U0001F4C5 Call moved"
    fields = [("Person", name), ("Company", company or "-"), ("Call", call), ("When", when),
              ("Booked with", booked_with or "-"), ("Lane", lane or "-")]
    blocks: list = [{"type": "header", "text": {"type": "plain_text", "text": head, "emoji": True}},
                    {"type": "section", "fields": [{"type": "mrkdwn", "text": f"*{k}*\n{m(v)}"} for k, v in fields]}]
    tail = " · ".join(x for x in (note, f"<{link}|open thread>" if link else "") if x)
    if tail:
        blocks.append(_context(tail))
    return f"{head} {who} · {call} · {when}", blocks


def digest_header(count: int, done: int = 0) -> str:
    if done and done >= count + done:
        return f"✅ Morning: all {done} draft{'' if done == 1 else 's'} done"
    head = f"☀️ Morning: {count} draft{'' if count == 1 else 's'} waiting"
    return head + (f" · {done} done" if done else "")


def is_pending_unsub(record) -> bool:
    """An "Unsubscribe?" card still waiting on Luka: any record whose `kind`
    starts with "unsub" (e.g. `unsub_confirm`) and whose `status` is
    "pending"."""
    return (isinstance(record, dict) and str(record.get("kind") or "").startswith("unsub")
            and record.get("status") == "pending")


def digest_type(draft: dict, state: dict, draft_id: str) -> str:
    """reply draft / follow-up / objection / unsubscribe? for an open draft."""
    gate = draft.get("gate") or []
    if str(draft.get("kind") or "").startswith("unsub"):
        return "unsubscribe?"
    if draft.get("followup") or FOLLOWUP_DRAFT_REASON in gate \
            or (state.get("follow_up") or {}).get("draft_id") == draft_id:
        return "follow-up"
    if OBJECTION_DRAFT_REASON in gate or (state.get("objection") or {}).get("draft_id") == draft_id:
        return "objection"
    return "reply draft"


def waiting_text(seconds) -> str:
    """'40m' under an hour, '14h' under 48 h, '3d 4h' above, '?' unknown."""
    if seconds is None:
        return "?"
    s = max(0, int(seconds))
    if s < 3600:
        return f"{s // 60}m"
    if s < 48 * 3600:
        return f"{s // 3600}h"
    return f"{s // 86400}d {s % 86400 // 3600}h"


def _unmrkdwn(text: str) -> str:
    return text.replace("&lt;", "<").replace("&gt;", ">").replace("&amp;", "&")


def digest_company(state: dict) -> str:
    """The lead's company: the state's own field (follow-up states carry
    it), else the alert parent's Company field, else the compact parent's
    "Name (Company)"."""
    if state.get("company_name"):
        return str(state["company_name"])
    name = events_mod._mrkdwn(str(state.get("lead_name") or ""))
    for block in state.get("parent_blocks") or []:
        for f in block.get("fields") or []:
            text = str((f or {}).get("text") or "")
            if text.startswith("*Company*\n"):
                value = _unmrkdwn(text.split("\n", 1)[1]).strip()
                return "" if value == "not on file" else value
        text = str(((block.get("text") or {}).get("text")) or "")
        found = re.search(re.escape(name) + r" \((.+?)\)(?: · |$)", text) if name else None
        if found:
            return _unmrkdwn(found.group(1))
    return ""


def record_link(record: dict, channel: str | None = None, thread_ts: str | None = None) -> str:
    """The thread a draft or card lives in (`slack_thread_link`): a card's
    parent, else the record's thread, else the given thread."""
    card = record.get("card") if isinstance(record.get("card"), dict) else {}
    ts = (card.get("parent_ts") or card.get("ts") or record.get("thread_ts") or record.get("parent_ts")
          or thread_ts or record.get("ts"))
    return slack_thread_link(card.get("channel") or record.get("channel") or channel, ts)


def digest_line(item: dict, outcome: str = "") -> str:
    """'• Name (Company) · reply draft · waiting 14h · <link|open thread>';
    resolved: '• ~Name (Company) · reply draft~ · ✅ sent · <link|open thread>'."""
    m = events_mod._mrkdwn
    who = m(item.get("name") or "someone") + (f" ({m(item['company'])})" if item.get("company") else "")
    link = f" · <{item['link']}|open thread>" if item.get("link") else ""
    if outcome:
        return f"• ~{who} · {item.get('type')}~ · ✅ {outcome}{link}"
    # Its offered times went stale (2026-10-09): Send refreshes the block or refuses.
    stale = " · ⚠️ times went stale" if item.get("stale_times") else ""
    return f"• {who} · {item.get('type')} · waiting {item.get('waiting')}{stale}{link}"


def digest_message(items: list[dict], outcomes: dict | None = None,
                   now: datetime | None = None) -> tuple[str, list]:
    """The header + the lines, packed into sections under Slack's limits.
    `outcomes` (ref -> what happened, '' = still waiting): the refresh's
    struck-off lines and count-down header; `now` re-ages the waiting ones."""
    outcomes = outcomes or {}
    done = sum(1 for i in items if outcomes.get(i.get("ref")))
    header = digest_header(len(items) - done, done)
    blocks: list = [{"type": "header", "text": {"type": "plain_text", "text": header, "emoji": True}}]
    chunk = ""

    def aged(item: dict) -> dict:
        since = _parse_time(item.get("since")) if now else None
        return {**item, "waiting": waiting_text((now - since).total_seconds())} if since else item
    for line in (digest_line(aged(i), outcomes.get(i.get("ref")) or "") for i in items):
        if chunk and len(chunk) + 1 + len(line) > 2900:
            blocks.append(_section(chunk))
            chunk = ""
        chunk = f"{chunk}\n{line}" if chunk else line
    if chunk:
        blocks.append(_section(chunk))
    if len(blocks) > 50:
        blocks = blocks[:49] + [_context("…and more, oldest shown first")]
    return header, blocks


def _booking_selftest(make, now: datetime, failures: list[str]) -> None:
    """Cal.com webhook (Luka, 2026-10-19: Joel Worcester booked as another
    address and his chase kept going)."""
    print("booked conversations (Cal.com webhook, 2026-10-19)")
    a, f, s = make()
    start = _iso(now + timedelta(days=1))
    s.data[a.thread_key("joel@wc-kc.com")] = {"channel": "C-TEST", "thread_ts": "1760000000.000100",
                                              "lead_email": "joel@wc-kc.com", "lead_name": "Joel Worcester",
                                              "campaign_name": "podcast/Leasing/L4/C-suite/11-250/guest-invite",
                                              "chase_status": chase_mod.CHASING, "last_sent_at": _iso(now)}
    hook = {"triggerEvent": "BOOKING_CREATED", "createdAt": _iso(now), "payload": {
        "uid": "bk1", "type": "podcast-guest-call", "startTime": start,
        "attendees": [{"name": "Joel Worcester", "email": "joel@worcester-investments.com"}]}}
    r = a.handle_booking(hook)
    st = s.data.get(a.thread_key("joel@wc-kc.com")) or {}
    notes = [c["body"].get("text", "") for c in f.slack("chat.postMessage") if c["body"].get("thread_ts")]
    _check("a booking under another address finds the lead by name: thread Booked, the chase stops, a 📅 line "
           "in his thread names the other address",
           r.get("action") == "booked" and r.get("matched") == "name"
           and [b.get("uid") for b in st.get("bookings") or []] == ["bk1"]
           and chase_mod.plan(st, now)["status"] == chase_mod.BOOKED
           and any("booked" in n and "joel@worcester-investments.com" in n for n in notes), failures)
    cards = [c["body"] for c in f.slack("chat.postMessage") if not c["body"].get("thread_ts")]
    head = ((cards or [{}])[-1].get("blocks") or [{}])[0]
    _check("a booking is celebrated in #alerts: header '🎉 Call booked!', fields Person / Company / Call / When / "
           "Booked with / Lane, a link to the thread",
           head.get("type") == "header" and "Call booked" in head["text"]["text"]
           and "Podcast intro call" in json.dumps(cards[-1]) and "open thread" in json.dumps(cards[-1]), failures)
    r2 = a.handle_booking({**hook, "triggerEvent": "BOOKING_CANCELLED"})
    st2 = s.data.get(a.thread_key("joel@wc-kc.com")) or {}
    _check("a cancellation removes it and the chase picks up again",
           r2.get("action") == "cancelled" and not st2.get("bookings") and st2.get("bookings_cancelled")
           and chase_mod.plan(st2, now)["status"] != chase_mod.BOOKED, failures)
    top_before = len([c for c in f.slack("chat.postMessage") if not c["body"].get("thread_ts")])
    r3 = a.handle_booking({**hook, "payload": {**hook["payload"], "uid": "bk2",
                                               "attendees": [{"name": "Stranger Danger", "email": "s@x.com"}]}})
    top_after = len([c for c in f.slack("chat.postMessage") if not c["body"].get("thread_ts")])
    _check("no matching lead: one line in #alerts, never silent",
           r3.get("action") == "unmatched" and top_after == top_before + 1, failures)
    _check("a ping or a trigger we don't log is ignored",
           a.handle_booking({"triggerEvent": "PING", "payload": {}}).get("action") == "ignored", failures)


def _digest_selftest(make, now: datetime, failures: list[str]) -> None:
    print("morning digest (Luka, 2026-10-09)")
    a0, f0, _ = make()
    r0 = a0.digest(apply=True)
    _check("nothing waiting: no post, no header, count 0",
           r0.get("ok") and r0.get("count") == 0 and not r0.get("posted") and r0.get("header") == ""
           and not f0.slack("chat.postMessage"), failures)

    a, f, s = make()
    p = a.config.prefix

    def ago(hours: float) -> str:
        return _iso(now - timedelta(hours=hours))

    def thread(email: str, ts: str, **extra) -> None:
        s.data[a.thread_key(email)] = {"channel": "C-TEST", "thread_ts": ts, "lead_email": email, **extra}

    def draft(draft_id: str, email: str, ts: str, hours: float, status="pending", **extra) -> None:
        s.data[a.draft_key(draft_id)] = {"id": draft_id, "status": status, "lead_email": email,
                                        "channel": "C-TEST", "thread_ts": ts, "created_at": ago(hours),
                                        **extra}

    alert_parent = [{"type": "header", "text": {"type": "plain_text", "text": POSITIVE_TITLE}},
                    {"type": "section", "fields": [{"type": "mrkdwn", "text": "*Person*\nDana Podcast"},
                                                   {"type": "mrkdwn", "text": "*Company*\nDev &amp; Test Realty"}]}]
    thread("dana@x.com", "1760000000.000100", lead_name="Dana Podcast", parent_blocks=alert_parent,
           open_drafts=["d-reply"], last_draft_at=ago(3))
    draft("d-reply", "dana@x.com", "1760000000.000100", 3, lead_name="Dana Podcast", gate=["question: needs your call"])
    thread("john@x.com", "1760000000.000200", kind="objection", lead_name="John Mcgeown",
           parent_blocks=[_section("\U0001F7E1 *Soft no* · John Mcgeown (High Fidelity Realty) · sales/x")],
           objection={"type": "soft_no", "draft_id": "d-obj"}, open_drafts=["d-obj"], last_draft_at=ago(20))
    draft("d-obj", "john@x.com", "1760000000.000200", 20, lead_name="John Mcgeown",
          gate=[OBJECTION_DRAFT_REASON])
    thread("clint@x.com", "1760000000.000300", kind="followup", lead_name="Clint Thomas", company_name="Portico",
           follow_up={"date": "2026-10-08", "draft_id": "d-fu"}, open_drafts=["d-fu"], last_draft_at=ago(1))
    draft("d-fu", "clint@x.com", "1760000000.000300", 1, lead_name="Clint Thomas", followup=True,
          gate=[FOLLOWUP_DRAFT_REASON])
    # Not waiting: a sent draft, a superseded one not open, a draft older than the thread's last send.
    thread("greg@x.com", "1760000000.000400", lead_name="Greg", open_drafts=["d-sent"], last_sent_at=ago(2))
    draft("d-sent", "greg@x.com", "1760000000.000400", 5, status="sent")
    draft("d-old", "greg@x.com", "1760000000.000400", 6, status="superseded")
    thread("bill@x.com", "1760000000.000500", lead_name="Bill", open_drafts=["d-stale"], last_sent_at=ago(1))
    draft("d-stale", "bill@x.com", "1760000000.000500", 4)
    # Unsubscribe? cards: one nested on a thread, one as the thread's open draft; a done one is skipped.
    thread("alison@x.com", "1760000000.000600", lead_name="Alison Sowers", company_name="Keener Management",
           unsub={"kind": "unsub_confirm", "status": "pending", "created_at": ago(30)})
    thread("pat@x.com", "1760000000.000700", lead_name="Pat", open_drafts=["d-unsub"], last_draft_at=ago(8))
    draft("d-unsub", "pat@x.com", "1760000000.000700", 8, kind="unsub_confirm", lead_name="Pat")
    thread("old@x.com", "1760000000.000800", lead_name="Old", unsub={"kind": "unsub_confirm", "status": "done"})
    s.data[f"{p}referrals/alex%40x.com.json"] = {
        "status": "pending", "kind": "replacement", "y_name": "Alexandra Haughey", "y_email": "alex@x.com",
        "company": "PMC Property Group", "created_at": ago(50),
        "card": {"channel": "C-TEST", "ts": "1760000000.000910", "parent_ts": "1760000000.000900"}}
    for status in ("queued", "skipped", "stale"):
        s.data[f"{p}referrals/{status}%40x.com.json"] = {"status": status, "y_name": status,
                                                          "created_at": ago(60), "card": {}}
    dry = a.digest(apply=False)
    _check("dry run: lists, posts nothing",
           dry.get("count") == 6 and not dry.get("posted") and not f.slack("chat.postMessage"), failures)
    r = a.digest(apply=True)
    got = [(i["name"], i["company"], i["type"], i["waiting"]) for i in r.get("items") or []]
    _check("mixed: oldest first; types reply draft / follow-up / objection / referral / unsubscribe?",
           got == [("Alexandra Haughey", "PMC Property Group", "referral", "2d 2h"),
                   ("Alison Sowers", "Keener Management", "unsubscribe?", "30h"),
                   ("John Mcgeown", "High Fidelity Realty", "objection", "20h"),
                   ("Pat", "", "unsubscribe?", "8h"),
                   ("Dana Podcast", "Dev & Test Realty", "reply draft", "3h"),
                   ("Clint Thomas", "Portico", "follow-up", "1h")], failures)
    _check("skipped: sent, superseded, older than the last send, done unsub, queued/skipped/stale referrals",
           not any(i["ref"] in ("draft:d-sent", "draft:d-old", "draft:d-stale") or i["name"] in
                   ("Old", "queued", "skipped", "stale") for i in r.get("items") or []), failures)
    links = {i["name"]: i["link"] for i in r.get("items") or []}
    _check("links: slack_thread_link of the lead's thread; a referral links to its card's parent",
           links.get("Dana Podcast") == slack_thread_link("C-TEST", "1760000000.000100")
           == "https://naironai.slack.com/archives/C-TEST/p1760000000000100"
           and links.get("Alexandra Haughey") == "https://naironai.slack.com/archives/C-TEST/p1760000000000900"
           and links.get("Alison Sowers") == "https://naironai.slack.com/archives/C-TEST/p1760000000000600"
           and links.get("Pat") == "https://naironai.slack.com/archives/C-TEST/p1760000000000700", failures)
    posts = f.slack("chat.postMessage")
    body = posts[0]["body"] if posts else {}
    shown = "\n".join(str((b.get("text") or {}).get("text") or "") for b in body.get("blocks") or [])
    _check("ONE top-level post in #alerts headed '☀️ Morning: 6 drafts waiting'",
           len(posts) == 1 and body.get("channel") == "C-TEST" and "thread_ts" not in body
           and body.get("text") == "☀️ Morning: 6 drafts waiting"
           and (body.get("blocks") or [{}])[0].get("type") == "header"
           and r.get("posted") and r.get("link", "").startswith(f"{SLACK_WORKSPACE}/archives/C-TEST/p"),
           failures)
    _check("each line: name (company) · type · waiting Xh · <thread link|open thread>, in order",
           "• Dana Podcast (Dev &amp; Test Realty) · reply draft · waiting 3h · "
           "<https://naironai.slack.com/archives/C-TEST/p1760000000000100|open thread>" in shown
           and shown.index("Alexandra Haughey") < shown.index("Alison Sowers") < shown.index("John Mcgeown")
           < shown.index("Dana Podcast") < shown.index("Clint Thomas"), failures)
    _check("helpers: 1 draft (singular), waiting 59m / 47h / 2d 0h / ?, unsub kinds",
           digest_header(1) == "☀️ Morning: 1 draft waiting"
           and [waiting_text(x) for x in (3599, 48 * 3600 - 1, 48 * 3600, None)] == ["59m", "47h", "2d 0h", "?"]
           and is_pending_unsub({"kind": "unsubscribe", "status": "pending"})
           and not is_pending_unsub({"kind": "unsub_confirm", "status": "unsubscribed"})
           and not is_pending_unsub({"kind": "reply", "status": "pending"}), failures)
    many = [{"name": f"Lead {n}", "type": "reply draft", "waiting": "1h",
             "link": slack_thread_link("C", f"1.{n}")} for n in range(400)]
    _, many_blocks = digest_message(many)
    _check("400 items: under Slack's limits (≤ 50 blocks, sections ≤ 3000 chars)",
           len(many_blocks) <= 50 and all(len(str((b.get("text") or {}).get("text") or "")) <= 3000
                                          for b in many_blocks), failures)
    f.slack_fail_hard, f.slack_invalid = True, 5
    failed = a.digest(apply=True)
    _check("a Slack failure is reported (ok false), never raised",
           failed.get("ok") is False and failed.get("error") and not failed.get("posted"), failures)
    # Live digest (Luka, 2026-10-15: "these drafts waiting need to get updated when they are resolved"):
    # Dana's draft sent, then the rest resolved; the message strikes them off and counts down.
    f.slack_fail_hard, f.slack_invalid = False, 0
    s.data[a.draft_key("d-reply")]["status"] = "sent"
    rr1 = a.refresh_digest()
    upd = [c for c in f.slack("chat.update") if (c.get("body") or {}).get("channel") == "C-TEST"]
    upd_text = json.dumps((upd or [{}])[-1].get("body") or {}, ensure_ascii=False)
    rr_same = a.refresh_digest()
    s.data[a.draft_key("d-obj")]["status"] = "superseded"
    s.data[a.draft_key("d-fu")]["status"] = "sent"
    s.data[a.draft_key("d-unsub")]["status"] = "sent"
    s.data[a.thread_key("alison@x.com")]["unsub"]["status"] = "unsubscribed"
    s.data[f"{p}referrals/alex%40x.com.json"]["status"] = "queued"
    rr_all = a.refresh_digest()
    last = json.dumps((f.slack("chat.update") or [{}])[-1].get("body") or {}, ensure_ascii=False)
    _check("live digest: a sent draft is struck off ('~Dana Podcast ... reply draft~ · ✅ sent'), the header "
           "counts down to '5 drafts waiting · 1 done', the same message is updated, a refresh with nothing "
           "new changes nothing in Slack",
           rr1.get("action") == "refreshed" and (rr1.get("outcomes") or {}).get("draft:d-reply") == "sent"
           and "☀️ Morning: 5 drafts waiting · 1 done" in upd_text
           and "~Dana Podcast (Dev &amp; Test Realty) · reply draft~ · ✅ sent" in upd_text
           and "waiting 3h" not in upd_text.split("Dana Podcast")[1].split("\\n")[0]
           and rr_same.get("action") == "unchanged", failures)
    _check("live digest: everything resolved -> '✅ Morning: all 6 drafts done' (replaced / sent / decided / "
           "approved)",
           rr_all.get("action") == "refreshed" and "✅ Morning: all 6 drafts done" in last
           and set((rr_all.get("outcomes") or {}).values()) == {"sent", "replaced", "decided", "approved"},
           failures)
    a_none, _, _ = make()
    _check("live digest: no digest posted yet -> nothing to refresh", a_none.refresh_digest().get("action")
           == "no_digest", failures)


def _unsubscribe_selftest(make, event, history, failures: list, out, logs: list) -> None:
    """Systematic unsubscribe (Luka, 2026-10-09), fakes only: Smartlead's
    unsubscribe answered by a wrapped opener, Attio by a fake writer, the
    lead lists by `lead_lists._FakeAttio`. No real lead is ever
    unsubscribed. Nothing about an opt-out reaches Slack (Luka, 2026-10-09:
    "i dont want unsubscribe alerts in slack"); an old card's buttons still
    work."""
    import contextlib

    from . import lead_lists

    sheet_cfg = dict(sheet_id="SHEET-1", sheet_tab="Dev tests", gsheets_client_id="cid-1",
                     gsheets_client_secret="gs-SECRET-xyz", gsheets_refresh_token="rt-SECRET-abc")

    class FakeAttio:
        def __init__(self, people: dict, entries: dict) -> None:
            self.people, self.entries = people, entries
            self.merges: list = []
            self.requests: list = []
            self.dry_run = False

        def resolve_by(self, obj, attribute, value):
            return self.people.get(value)

        def merge(self, obj, record_id, values):
            self.merges.append((obj, record_id, values))
            return {}

        def _request(self, method, path, body=None):
            self.requests.append((method, path))
            if method == "GET":
                return {"data": self.entries.get(path.split("/")[4], [])}
            return {}

    def person(rid: str, dnc: bool = False) -> dict:
        return {"id": {"record_id": rid}, "values": {"do_not_contact": [{"value": dnc}]}}

    def queue_entry(eid: str) -> dict:
        return {"list_id": CAMPAIGN_QUEUE_LIST_ID, "list_api_slug": CAMPAIGN_QUEUE_SLUG, "entry_id": eid}

    def setup(email: str, **cfg):
        agent, fakes, store = make(dev_fixtures=False, category_writes=True, lead_lists=True, **sheet_cfg, **cfg)
        agent.crm = lambda ev: {"source": "selftest"}
        attio = FakeAttio({email: person("p-" + email.split("@")[0])},
                          {"p-" + email.split("@")[0]: [queue_entry("e-1"), {
                              "list_id": "other-list", "list_api_slug": "replied_leads", "entry_id": "e-2"}]})
        agent._attio_factory = lambda: attio
        lists = lead_lists._FakeAttio({email: "p-" + email.split("@")[0]})
        lead_lists.ensure_schema(lists, apply=True)
        agent.lead_lists_attio = lists
        agent.chase_lead_sync = lambda state, email=None, extra=None: None   # never a real Attio call
        unsubs: list = []
        base = fakes.opener

        def opener(request, timeout):
            path = urllib.parse.urlparse(request.full_url).path.replace("/api/v1", "")
            if request.get_method() == "POST" and re.fullmatch(r"/leads/[^/]+/unsubscribe", path):
                unsubs.append(path)
                return 200, b'{"ok": true}'
            return base(request, timeout)

        agent.http.opener = opener
        return agent, fakes, store, attio, unsubs

    def uev(text: str, mid: str, email: str, jev: str = "unsubscribe", positive: bool = False) -> dict:
        return event(email=email, text=text, mid=mid, cid="4102459", positive=positive, needs=positive,
                     reply_class={"type": jev, "confidence": 0.9}, lead_name="Alison Sowers",
                     company_name="Keener Management")

    def model(kind: str, opt_out: bool, reply_text: str = "") -> dict:
        return {"kind": kind, "reason": "", "timing": False, "reply_text": reply_text, "why": "x",
                "opt_out": opt_out}

    def slack_calls(fakes) -> list:
        return [c for c in fakes.calls if c["url"].startswith(SLACK_API)]

    def action_ids(body: dict) -> list:
        return [e.get("action_id") for b in body.get("blocks") or [] if b.get("type") == "actions"
                for e in b.get("elements") or []]

    def appended(fakes) -> list:
        return [c["body"]["values"][0] for c in fakes.sheet_calls(":append")]

    def hj_updates(fakes) -> list:
        return [c["body"]["values"][0] for c in fakes.sheet_calls() if "%21H" in c["url"]]

    def listed(agent, email: str) -> dict:
        return agent.lead_lists_attio.entry(lead_lists.REPLIED_LIST, "p-" + email.split("@")[0]) or {}

    def click(agent, action_id: str, email: str, user: str = "luka") -> dict:
        return agent.handle_action({"type": "block_actions", "user": {"name": user},
                                    "actions": [{"action_id": action_id, "value": email}]})

    def old_card(agent, fakes, store, email: str, text: str, mid: str) -> str:
        """A pending "Unsubscribe?" card as the old code left it (none in
        prod, none posted since 2026-10-09): a stub state whose parent is
        the card, 🟠 on it, its sheet row 7."""
        ts = "1759999999.000100"
        ev = uev(text, mid, email)
        fakes.reactions[ts] = [REACTION_PENDING]
        store.put(agent.thread_key(email), {
            "channel": "C-TEST", "thread_ts": ts, "kind": UNSUB_KIND, "lead_email": email,
            "lead_name": "Alison Sowers", "company_name": "Keener Management", "campaign_id": "4102459",
            "auto_sends": 0, "manual_sends": 0, "processed_message_ids": [message_key(ev)],
            "reaction": REACTION_PENDING, "status": "unsubscribe? waiting on Luka",
            UNSUB_CONFIRM: {"kind": UNSUB_CONFIRM, "status": "pending", "channel": "C-TEST", "ts": ts,
                            "card": {"channel": "C-TEST", "ts": ts}, "said": text,
                            "lead_name": "Alison Sowers", "company_name": "Keener Management",
                            "sheet_row": 7, "sheet_notes": "", "ev": ev}})
        return ts

    soft = model("soft_no", False, "Totally fair, Alison. Is Q1 better?\n\nEither way, I'll stop emailing.")
    # Our step-1 email as a lead's client quotes it back (the opt-out line, Luka 2026-10-09).
    step1 = ("Hi Alison,\n\nCarroll, the Atlanta apartment operator, booked 40% of its tours with an ai "
             "assistant that answered every call.\n\nWant me to send a short video of it booking a tour?"
             "\n\nBest,\nLuka\n\n" + referrals_mod.OPT_OUT_LINE)
    header = "On Thu, Oct 9, 2026 at 10:00 AM Luka <luka@getnairon.com> wrote:"
    marked = "\n".join("> " + line if line else ">" for line in step1.split("\n"))
    optout_quoted = ["Sounds interesting\n\n" + header + "\n" + marked,
                      "Sounds interesting\n\n" + header + "\n" + step1,
                      "Sounds interesting\n\n" + header + "\n" + step1.replace("won't", "won’t")]
    stop_quoted = "Stop\n\n" + header + "\n" + marked
    # The same line wrapped by a narrow client so "stop" lands on a line of its own, with
    # no quote header to cut at: the raw keyword check alone would read it as a stop.
    wrapped = ("Sounds interesting\n\n> Best,\n> Luka\n>\n> Not a fit? Just reply\n> stop\n"
               "> and I won't email again")
    q_out = {"intent": "question", "auto_send_ok": False, "reason": "asks the price",
             "reply_text": "Good question, I'll check and come back.", "follow_up_date": None,
             "offer_times": False, "booking": {"kind": "none"}}
    _TOKEN_CACHE.clear()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(out):
        # U1 "Stop": the keyword and the model agree -> unsubscribed now, nothing in Slack
        a1, f1, s1, at1, un1 = setup("stop@keener.com")
        f1.history = history(mid="<u1@x>", text="Stop")
        f1.model_outputs = [model("hard_no", True)]
        r1 = a1.handle_reply(uev("Stop", "<u1@x>", "stop@keener.com"))
        st1 = s1.data.get(a1.thread_key("stop@keener.com")) or {}
        rows1, list1 = appended(f1), listed(a1, "stop@keener.com")
        # U2 "please stop by our office Tuesday": no keyword -> never automatic
        a2, f2, s2, at2, un2 = setup("visit@keener.com")
        f2.history = history(mid="<u2@x>", text="please stop by our office Tuesday")
        f2.model_outputs = [model("other", False, "Thanks Alison, happy to. What time works?")]
        r2 = a2.handle_reply(uev("please stop by our office Tuesday", "<u2@x>", "visit@keener.com",
                                 jev="other_human"))
        a2b, f2b, s2b, at2b, un2b = setup("visit@keener.com")
        f2b.history = history(mid="<u2@x>", text="please stop by our office Tuesday")
        f2b.model_outputs = [model("other", True, "Thanks Alison.")]   # the model misreads it
        r2b = a2b.handle_reply(uev("please stop by our office Tuesday", "<u2@x>", "visit@keener.com",
                                   jev="other_human"))
        rows2b, list2b = appended(f2b), listed(a2b, "visit@keener.com")
        # U3 "unsubscribe" + the model says no -> a hard no, never unsubscribed, nothing in Slack
        a3, f3, s3, at3, un3 = setup("kw@keener.com")
        f3.history = history(mid="<u3@x>", text="unsubscribe")
        f3.model_outputs = [model("hard_no", False)]
        r3 = a3.handle_reply(uev("unsubscribe", "<u3@x>", "kw@keener.com"))
        rows3, list3 = appended(f3), listed(a3, "kw@keener.com")
        # U4 an OLD card (none in prod): Unsubscribe on it (twice) still works
        a4, f4, s4, at4, un4 = setup("card@keener.com")
        card4_ts = old_card(a4, f4, s4, "card@keener.com", "unsubscribe", "<u4@x>")
        dig4_before = a4.digest_items()   # the digest still lists an old pending card...
        r4 = click(a4, UNSUB_ACTION_ID, "card@keener.com")
        r4b = click(a4, UNSUB_ACTION_ID + "__2", "card@keener.com")
        dig4 = a4.digest_items()          # ...and drops it once decided
        st4 = s4.data.get(a4.thread_key("card@keener.com")) or {}
        upd4 = [c["body"] for c in f4.slack("chat.update") if c["body"].get("ts") == card4_ts]
        # U5 an OLD card -> Not an opt-out: the normal objection flow, a draft
        a5, f5, s5, at5, un5 = setup("notout@keener.com")
        card5_ts = old_card(a5, f5, s5, "notout@keener.com", "unsubscribe", "<u5@x>")
        f5.history = history(mid="<u5@x>", text="unsubscribe")
        f5.model_outputs = [soft]
        r5 = click(a5, UNSUB_NO_ACTION_ID, "notout@keener.com")
        r5b = click(a5, UNSUB_NO_ACTION_ID, "notout@keener.com")
        st5 = s5.data.get(a5.thread_key("notout@keener.com")) or {}
        draft5 = s5.data.get(a5.draft_key(r5.get("draft_id") or "")) or {}
        upd5 = [c["body"] for c in f5.slack("chat.update") if c["body"].get("ts") == card5_ts]
        # U6 their own thread (an open draft, a promised follow-up), then "Please take me off your list."
        a6, f6, s6, at6, un6 = setup("thread@keener.com")
        f6.history = history(mid="<u6a@x>", text="What does it cost?")
        f6.model_outputs = [q_out]
        r6a = a6.handle_reply(uev("What does it cost?", "<u6a@x>", "thread@keener.com", jev="question",
                                  positive=True))
        key6 = a6.thread_key("thread@keener.com")
        seeded = s6.data.get(key6) or {}
        seeded["follow_up"] = {"date": "2026-10-12", "promised_at": "2026-10-08T07:00:00.000Z"}
        s6.put(key6, seeded)
        parent6 = seeded.get("thread_ts")
        posts6 = len(f6.slack("chat.postMessage"))
        f6.history = history(mid="<u6b@x>", text="Please take me off your list.")
        f6.model_outputs = [model("hard_no", True)]
        r6 = a6.handle_reply(uev("Please take me off your list.", "<u6b@x>", "thread@keener.com"))
        st6 = s6.data.get(key6) or {}
        draft6 = s6.data.get(a6.draft_key(r6a.get("draft_id") or "")) or {}
        new_posts6 = f6.slack("chat.postMessage")[posts6:]
        list6 = listed(a6, "thread@keener.com")
        fu6 = a6.followups(apply=False)
        send6 = a6.handle_action({"action": "send", "draft_id": r6a.get("draft_id"), "user_name": "luka"})
        # U7 they write again after unsubscribing: posted, never answered
        models6 = len(f6.model_calls())
        f6.history = history(mid="<u6c@x>", text="Ok, sorry about that.")
        r7 = a6.handle_reply(uev("Ok, sorry about that.", "<u6c@x>", "thread@keener.com", jev="other_human"))
        in_thread7 = [c["body"] for c in f6.slack("chat.postMessage") if c["body"].get("thread_ts") == parent6]
        # U8 the keyword, the model call fails -> a hard no, never unsubscribed
        a8, f8, s8, at8, un8 = setup("down@keener.com")
        f8.history = history(mid="<u8@x>", text="Please remove me from your list.")
        f8.model_outputs = [{"status": 500}]
        r8 = a8.handle_reply(uev("Please remove me from your list.", "<u8@x>", "down@keener.com"))
        rows8 = appended(f8)
        # U9 dev (DEV_FIXTURES): Attio skipped; already do-not-contact: not merged again
        a9, _f9, _s9 = make()
        dev9 = a9._attio_block("x@y.com", None)
        a9b, _f9b, _s9b, at9b, _un9b = setup("dnc@keener.com")
        at9b.people["dnc@keener.com"] = person("p-dnc", dnc=True)
        dnc9 = a9b._attio_block("dnc@keener.com", None)
        # U10 no Smartlead key: never reported as unsubscribed
        a10, _f10, _s10 = make(smartlead_key="")
        nokey10 = a10._smartlead_unsubscribe("x@y.com")
        # U11 an out-of-office whose footer says "unsubscribe": a machine, never checked
        a11, f11, s11, at11, un11 = setup("ooo@keener.com")
        f11.history = history(mid="<u11@x>", text="I'm out of the office. To unsubscribe from our newsletter, reply.")
        r11 = a11.handle_reply(uev("I'm out of the office. To unsubscribe from our newsletter, reply.", "<u11@x>",
                                   "ooo@keener.com", jev="out_of_office"))
        # U12 their own thread (an open draft), then "unsubscribe" + model no -> a hard no, the thread closed
        a12, f12, s12, at12, un12 = setup("own@keener.com")
        f12.history = history(mid="<u12a@x>", text="What does it cost?")
        f12.model_outputs = [q_out]
        r12a = a12.handle_reply(uev("What does it cost?", "<u12a@x>", "own@keener.com", jev="question",
                                    positive=True))
        key12 = a12.thread_key("own@keener.com")
        parent12 = (s12.data.get(key12) or {}).get("thread_ts")
        posts12 = len(f12.slack("chat.postMessage"))
        f12.history = history(mid="<u12b@x>", text="unsubscribe")
        f12.model_outputs = [model("hard_no", False)]
        r12 = a12.handle_reply(uev("unsubscribe", "<u12b@x>", "own@keener.com"))
        st12 = s12.data.get(key12) or {}
        draft12 = s12.data.get(a12.draft_key(r12a.get("draft_id") or "")) or {}
        rows12, list12 = appended(f12), listed(a12, "own@keener.com")
        send12 = a12.handle_action({"action": "send", "draft_id": r12a.get("draft_id"), "user_name": "luka"})
        # U13 a colleague writes "Please remove me from your list." (keyword + model agree): a quiet hard no
        a13, f13, s13, at13, un13 = setup("lead13@keener.com")
        f13.history = history(mid="<u13@x>", text="Please remove me from your list.")
        f13.model_outputs = [model("hard_no", True)]
        r13 = a13.handle_reply(dict(uev("Please remove me from your list.", "<u13@x>", "lead13@keener.com"),
                                    reply_from={"email": "bob@keener.com", "name": "Bob Keener"}))
        rows13, list13 = appended(f13), listed(a13, "lead13@keener.com")
        # U13b the lead herself from her second address (Kelsey Richtmyer, 2026-10-12): "Unsubscribe"
        # from another mailbox at her company, signed with her full name; keyword + model agree
        kr_words = "Unsubscribe\n\nBest,\n\nAS\n\nAlison Sowers\n\nVice President of Operations"
        kr_raw = "<div>Unsubscribe</div><div>Best,</div><div>AS<br><br></div><div>Alison Sowers</div>" \
                 "<div>Vice President of Operations</div>"
        a13b, f13b, s13b, at13b, un13b = setup("asowers@keener.com")
        f13b.history = history(mid="<u13b@x>", text=kr_raw)
        f13b.model_outputs = [model("hard_no", True)]
        r13b = a13b.handle_reply(dict(uev(kr_words, "<u13b@x>", "asowers@keener.com"), reply_raw=kr_raw,
                                      reply_from={"email": "areed@keener.com", "name": ""}))
        # ...the same words and signature from another company's domain: someone else, a quiet hard no
        a13c, f13c, s13c, at13c, un13c = setup("asowers@keener.com")
        f13c.history = history(mid="<u13c@x>", text=kr_raw)
        f13c.model_outputs = [model("hard_no", True)]
        r13c = a13c.handle_reply(dict(uev(kr_words, "<u13c@x>", "asowers@keener.com"), reply_raw=kr_raw,
                                      reply_from={"email": "areed@otherco.com", "name": ""}))
        # U14 "Sounds interesting" above our step-1 email, which ends with our own opt-out
        # line (Luka 2026-10-09, "add opt out line"): never an opt-out, no model call, nothing
        # unsubscribed. Quoted with "> ", raw under a header, with a curly apostrophe.
        a14, f14, s14, at14, un14 = setup("lead14@keener.com")
        r14 = [a14._opt_out_check(uev(t, f"<u14{i}@x>", "lead14@keener.com", jev="interested"),
                                  "lead14@keener.com", f"k14-{i}", None)
               for i, t in enumerate(optout_quoted)]
        # U15 "Stop" above the same quoted email: still the lead's own stop request
        a15, f15, s15, at15, un15 = setup("lead15@keener.com")
        f15.history = history(mid="<u15@x>", text=stop_quoted)
        f15.model_outputs = [model("hard_no", True)]
        r15 = a15.handle_reply(uev(stop_quoted, "<u15@x>", "lead15@keener.com"))

    print("systematic unsubscribe (Luka, 2026-10-09: \"the stop/unsubscribe to be systematic\"; "
          "no unsubscribe alerts in Slack)")
    yes = ["Stop", "STOP", "Stop.", "Please stop", "unsubscribe", "Unsubscribe me please",
           "Please remove me from your list", "take me off your list", "Do not contact me again",
           "don't contact us", "Don’t email me again", "do not email", "No more emails please",
           "opt out", "Opt-out", "please opt me out", "stop emailing me", "Thanks,\nSTOP\nAlison"]
    no = ["please stop by our office Tuesday", "Not interested", "No thanks", "We're all set, thanks",
          "I'll stop by next week", "we can't stop the phones ringing", "Who is this?", "Remove the listing?"]
    _check("keyword check: every stop phrase reads yes", all(opt_out_words(t) for t in yes), failures)
    _check("keyword check: 'stop by', a plain no, a question read no", not any(opt_out_words(t) for t in no),
           failures)
    quoted = their_words({"lead_name": "Alison Sowers"}, html_to_text(
        "<div>Ok, thanks.</div><div class=\"gmail_quote\">On Wed, Oct 8, 2026 Luka wrote:<blockquote>"
        "Either way, I'll stop emailing.</blockquote></div>"))
    _check("keyword check reads their words only: our quoted 'I'll stop emailing' never counts",
           quoted == "Ok, thanks." and not opt_out_words(quoted), failures)
    lead = {"lead_name": "Alison Sowers"}
    _check("our opt-out line quoted under 'Sounds interesting' (\"> \" markers, raw under a header, "
           "curly apostrophe) is not an opt-out: their words read no stop",
           all(not opt_out_words(without_our_stop_line(their_words(lead, t)))
               and not opt_out_words(without_our_stop_line(t)) for t in optout_quoted), failures)
    _check("our opt-out line wrapped so 'stop' sits on its own quoted line: the raw text alone would "
           "read as a stop, without our line it does not",
           bool(opt_out_words(wrapped)) and not opt_out_words(without_our_stop_line(wrapped))
           and without_our_stop_line(referrals_mod.OPT_OUT_LINE.upper().rstrip(".")).strip() == "",
           failures)
    _check("'stop' alone is still an opt-out, and 'Stop' above our quoted email (their line kept)",
           opt_out_words(without_our_stop_line("stop")) == "stop"
           and opt_out_words(without_our_stop_line(their_words(lead, stop_quoted))) == "Stop"
           and opt_out_words(without_our_stop_line(stop_quoted)) == "Stop", failures)
    _check("end to end: 'Sounds interesting' over our quoted email never reaches the opt-out path "
           "(no model call, no unsubscribe, no Attio write)",
           r14 == [None, None, None] and f14.model_calls() == [] and un14 == [] and at14.merges == [],
           failures)
    _check("end to end: 'Stop' over our quoted email is still unsubscribed (keyword + model agree)",
           r15.get("action") == "unsubscribed" and len(un15) == 1
           and at15.merges == [("people", "p-lead15", {"do_not_contact": True})], failures)
    _check("the objection model is told our own opt-out line is never their request",
           "Not a fit? Just reply stop and I won't email again.\"; that line, quoted under their reply"
           in OBJECTION_INSTRUCTIONS, failures)
    _check("the model is asked: opt_out in the objection schema (required) and the prompt",
           OBJECTION_SCHEMA["properties"].get("opt_out") == {"type": "boolean"}
           and "opt_out" in OBJECTION_SCHEMA["required"] and "opt_out: true only when" in OBJECTION_INSTRUCTIONS,
           failures)
    _check("'Stop' + model opt_out: Smartlead global unsubscribe once, Attio do_not_contact by record id, "
           "the Campaign queue entry removed (not the other list's), never an email",
           r1.get("action") == "unsubscribed" and r1.get("by") == "auto" and un1 == ["/leads/4713616226/unsubscribe"]
           and r1.get("smartlead") == "unsubscribed" and at1.merges == [("people", "p-stop", {"do_not_contact": True})]
           and ("DELETE", f"/lists/{CAMPAIGN_QUEUE_LIST_ID}/entries/e-1") in at1.requests
           and not any("e-2" in p for _, p in at1.requests) and r1.get("queue_removed") == 1
           and f1.sends() == [] and len(f1.model_calls()) == 1, failures)
    _check("'Stop': nothing in Slack at all (no line, no card, no reaction, no update); the lead's state "
           "stopped (opted_out by auto, no Slack parent)",
           slack_calls(f1) == [] and is_opted_out(st1) and st1.get("kind") == UNSUB_KIND
           and (st1.get("opted_out") or {}).get("by") == "auto" and not st1.get("thread_ts")
           and st1.get("status") == "⛔ unsubscribed", failures)
    _check("'Stop': the sheet row Type 'unsubscribed', How 'no reply (opt-out)', Smartlead category 3",
           len(rows1) == 1 and rows1[0][7] == "unsubscribed" and rows1[0][9] == "no reply (opt-out)"
           and [p["category_id"] for p in f1.category_posts] == [3], failures)
    _check("'Stop': the lists say intent unsubscribed, Stopped - unsubscribed, no next step",
           r1.get("intent") == "unsubscribed" and list1.get("intent") == "unsubscribed"
           and list1.get("chase_status") == lead_lists.STOPPED and not list1.get("next_step"), failures)
    _check("'please stop by our office Tuesday' (model no): no keyword, the normal flow (a draft), "
           "nothing unsubscribed",
           r2.get("action") == "reply_opened" and r2.get("decision") == "draft" and un2 == []
           and at2.merges == [] and f2.sends() == [], failures)
    _check("...and when only the model reads it as an opt-out: a hard no (model), nothing in Slack, never "
           "unsubscribed, never answered, no thread kept",
           r2b.get("action") == "hard_no" and r2b.get("possible_opt_out") == "model"
           and r2b.get("opt_out_keyword") is False and r2b.get("opt_out_model") is True
           and slack_calls(f2b) == [] and un2b == [] and at2b.merges == [] and f2b.sends() == []
           and a2b.thread_key("visit@keener.com") not in s2b.data, failures)
    _check("model only: sheet Type 'hard no', Notes 'possible opt-out (model), not unsubscribed', category 3; "
           "the lists say hard no, Closed - said no",
           len(rows2b) == 1 and rows2b[0][7] == "hard no" and rows2b[0][9] == "no reply needed"
           and rows2b[0][14] == "possible opt-out (model), not unsubscribed"
           and [p["category_id"] for p in f2b.category_posts] == [3]
           and list2b.get("intent") == "hard no" and list2b.get("chase_status") == lead_lists.CLOSED_NO, failures)
    _check("'unsubscribe' + model no: a hard no (keyword), nothing in Slack, nothing unsubscribed (no Smartlead, "
           "no Attio, no queue write), never answered, no thread kept",
           r3.get("action") == "hard_no" and r3.get("possible_opt_out") == "keyword"
           and r3.get("opt_out_keyword") is True and r3.get("opt_out_model") is False
           and slack_calls(f3) == [] and un3 == [] and at3.merges == [] and at3.requests == []
           and f3.sends() == [] and a3.thread_key("kw@keener.com") not in s3.data, failures)
    _check("keyword only: sheet Type 'hard no', How 'no reply needed', Notes 'possible opt-out (keyword), not "
           "unsubscribed', category 3; the lists say hard no, Closed - said no",
           len(rows3) == 1 and rows3[0][7] == "hard no" and rows3[0][9] == "no reply needed"
           and rows3[0][14] == "possible opt-out (keyword), not unsubscribed"
           and [p["category_id"] for p in f3.category_posts] == [3]
           and list3.get("intent") == "hard no" and list3.get("chase_status") == lead_lists.CLOSED_NO, failures)
    _check("an old card's Unsubscribe click still works: the opt-out by luka (Smartlead once, Attio, queue), the "
           "card becomes the ⛔ line without buttons, ⚪ replaces 🟠, the row H-J 'unsubscribed'/''/'no reply "
           "(opt-out)'",
           r4.get("action") == "unsubscribed" and r4.get("by") == "luka" and len(un4) == 1
           and at4.merges == [("people", "p-card", {"do_not_contact": True})]
           and upd4 and upd4[-1]["text"].startswith("⛔ Unsubscribed · Alison Sowers") and not action_ids(upd4[-1])
           and "by luka" in json.dumps(upd4[-1]["blocks"])
           and f4.reactions.get(str(card4_ts)) == [REACTION_ARCHIVED]
           and (st4.get("opted_out") or {}).get("by") == "luka"
           and (st4.get(UNSUB_CONFIRM) or {}).get("status") == "unsubscribed"
           and ["unsubscribed", "", "no reply (opt-out)"] in hj_updates(f4)
           and [p["category_id"] for p in f4.category_posts][-1:] == [3] and f4.sends() == [], failures)
    _check("a second Unsubscribe click is a no-op (nothing called twice)",
           r4b.get("action") == "noop" and len(un4) == 1 and len(at4.merges) == 1, failures)
    upd5_last = upd5[-1] if upd5 else {"blocks": [], "text": ""}
    _check("an old card's Not an opt-out: the normal objection flow (a soft-no DRAFT in its own compact thread), "
           "nothing unsubscribed, the card says so without buttons and goes ⚪",
           r5.get("action") == "not_opt_out" and r5.get("reply_action") == "objection_opened"
           and r5.get("decision") == "draft" and un5 == [] and at5.merges == [] and f5.sends() == []
           and len(f5.model_calls()) == 1
           and "Not an opt-out (by luka): a draft is waiting" in json.dumps(upd5_last["blocks"])
           and not action_ids(upd5_last) and f5.reactions.get(str(card5_ts)) == [REACTION_ARCHIVED]
           and st5.get("kind") == "objection" and (st5.get(UNSUB_CONFIRM) or {}).get("status") == "not_opt_out",
           failures)
    _check("Not an opt-out: no new sheet row; the card's row 7 now reads 'soft no' / the draft / "
           "'draft waiting' and the new draft is linked to it (Send fills I-L there); a second click is a no-op",
           appended(f5) == [] and any(v[0] == "soft no" and str(v[1]).startswith("DRAFT: ")
                                      and v[2] == "draft waiting" for v in hj_updates(f5))
           and draft5.get("sheet_row") == 7 and (st5.get("objection") or {}).get("sheet_row") == 7
           and r5b.get("action") == "noop", failures)
    _check("their own thread: 'Please take me off your list.' + model -> unsubscribed with nothing posted "
           "(no line, their reply not posted); the parent reads '⛔ unsubscribed' ⚪, the open draft deleted, "
           "the promised follow-up dropped",
           r6a.get("decision") == "draft" and r6.get("action") == "unsubscribed" and len(un6) == 1
           and new_posts6 == [] and f6.reactions.get(str(parent6)) == [REACTION_ARCHIVED]
           and draft6.get("status") == "superseded" and draft6.get("deleted")
           and "follow_up" not in st6 and ((st6.get("opted_out") or {}).get("follow_up") or {}).get("date") == "2026-10-12"
           and not any(t.get("lead") == "thread@keener.com" and t.get("action") in ("would draft", "drafted")
                       for t in fu6.get("threads") or [])
           and st6.get("status") == "⛔ unsubscribed"
           and list6.get("intent") == "unsubscribed" and list6.get("chase_status") == lead_lists.STOPPED, failures)
    _check("Send on a draft from before the opt-out sends nothing",
           send6.get("action") == "noop" and f6.sends() == [], failures)
    _check("they write again after unsubscribing: posted in their thread, never answered, no model call",
           r7.get("action") == "after_opt_out" and len(f6.model_calls()) == models6 and f6.sends() == []
           and "not answered" in json.dumps(in_thread7[-1] if in_thread7 else {}), failures)
    _check("keyword + the model call failing: a hard no ('keyword, model failed'), nothing in Slack, never "
           "unsubscribed",
           r8.get("action") == "hard_no" and r8.get("opt_out_model") is None
           and r8.get("possible_opt_out") == "keyword, model failed" and slack_calls(f8) == []
           and un8 == [] and at8.merges == [] and len(rows8) == 1 and rows8[0][7] == "hard no"
           and rows8[0][14] == "possible opt-out (keyword, model failed), not unsubscribed", failures)
    _check("dev (DEV_FIXTURES): Attio skipped; a person already do-not-contact is not merged again but "
           "still taken off the queue",
           dev9.get("attio") == "skipped (dev)" and dnc9.get("attio") == "do_not_contact already set"
           and at9b.merges == [] and dnc9.get("queue_removed") == 1, failures)
    _check("no Smartlead key: reported as failed, never as unsubscribed",
           nokey10.startswith("failed") and unsub_problems({"smartlead": nokey10, "attio": "do_not_contact set"}),
           failures)
    _check("an out-of-office mentioning 'unsubscribe' is never checked: quiet, no model call, nothing in Slack",
           r11.get("action") == "quiet" and f11.model_calls() == [] and slack_calls(f11) == [] and un11 == [],
           failures)
    _check("their own thread: 'unsubscribe' + model no -> a hard no, nothing posted, never unsubscribed; the "
           "open draft deleted, the chase Stopped (not as unsubscribed), the parent ⚪, the lists Closed - said no",
           r12a.get("decision") == "draft" and r12.get("action") == "hard_no"
           and r12.get("possible_opt_out") == "keyword" and len(f12.slack("chat.postMessage")) == posts12
           and un12 == [] and at12.merges == [] and not is_opted_out(st12)
           and st12.get("chase_status") == chase_mod.STOPPED
           and "unsubscribed" not in str(st12.get("chase_reason") or "")
           and (st12.get("possible_opt_out") or {}).get("keyword") is True
           and draft12.get("status") == "superseded" and draft12.get("deleted") and st12.get("open_drafts") == []
           and status_reaction(st12) == REACTION_ARCHIVED and f12.reactions.get(str(parent12)) == [REACTION_ARCHIVED]
           and rows12 and rows12[-1][7] == "hard no"
           and rows12[-1][14] == "possible opt-out (keyword), not unsubscribed"
           and list12.get("intent") == "hard no" and list12.get("chase_status") == lead_lists.CLOSED_NO, failures)
    _check("...and Send on the draft from before it sends nothing",
           send12.get("action") == "noop" and f12.sends() == [], failures)
    _check("a later reply re-opens the parent's reaction rules (the hard no closed only what came before)",
           status_reaction({**st12, "last_reply_at": "2999-01-01T00:00:00.000Z"}) == REACTION_PENDING, failures)
    _check("a colleague's 'Please remove me from your list.' (keyword + model agree): a quiet hard no, nothing "
           "in Slack, the LEAD never unsubscribed (no Smartlead, no Attio do_not_contact, no queue write), "
           "never answered",
           r13.get("action") == "hard_no" and r13.get("possible_opt_out") == "written by bob@keener.com, not the lead"
           and slack_calls(f13) == [] and un13 == [] and at13.merges == [] and at13.requests == []
           and f13.sends() == [], failures)
    _check("the lead's 'Unsubscribe' from her second address at her own company, signed with her full name "
           "(keyword + model agree): the lead unsubscribed like any opt-out (Kelsey Richtmyer, 2026-10-12)",
           r13b.get("action") == "unsubscribed" and r13b.get("by") == "auto"
           and un13b == ["/leads/4713616226/unsubscribe"]
           and at13b.merges == [("people", "p-asowers", {"do_not_contact": True})]
           and slack_calls(f13b) == [] and f13b.sends() == [], failures)
    _check("...the same reply from another company's domain stays a quiet hard no, never unsubscribed",
           r13c.get("action") == "hard_no" and r13c.get("possible_opt_out") == "written by areed@otherco.com, "
           "not the lead" and un13c == [] and at13c.merges == [], failures)
    _check("writer_is_the_lead: same domain + the lead's full name on a signature line only; a colleague, "
           "a free-mail domain, a quoted 'To:' line or a first name alone never count",
           writer_is_the_lead("kreed@travishyde.com", "krichtmyer@travishyde.com", "Kelsey Richtmyer",
                              "Unsubscribe\n\nBest,\n\nKR\n\nKelsey Richtmyer\n\nVice President of Operations")
           and not writer_is_the_lead("bob@keener.com", "lead13@keener.com", "Alison Sowers",
                                      "Please remove me from your list.\n\nBob Keener")
           and not writer_is_the_lead("a.s@gmail.com", "alison@gmail.com", "Alison Sowers", "Stop\n\nAlison Sowers")
           and not writer_is_the_lead("bob@keener.com", "a@keener.com", "Alison Sowers", "Stop\nTo: Alison Sowers")
           and not writer_is_the_lead("bob@keener.com", "a@keener.com", "Alison Sowers", "Stop\n\nAlison"),
           failures)
    _check("...sheet Notes 'possible opt-out (written by bob@keener.com, not the lead), not unsubscribed', Type "
           "'hard no', category 3; the lists say hard no, Closed - said no",
           len(rows13) == 1 and rows13[0][7] == "hard no"
           and rows13[0][14] == "possible opt-out (written by bob@keener.com, not the lead), not unsubscribed"
           and [p["category_id"] for p in f13.category_posts] == [3]
           and list13.get("intent") == "hard no" and list13.get("chase_status") == lead_lists.CLOSED_NO, failures)
    _check("the morning digest still lists an old pending card once (as 'unsubscribe?') and drops it once decided",
           [(i["type"], i["name"]) for i in dig4_before] == [("unsubscribe?", "Alison Sowers")] and dig4 == [],
           failures)
    _check("the Slack route's ids parse: fastreply_unsub / fastreply_unsub_no (and a __2 suffix)",
           parse_action({"type": "block_actions", "user": {"name": "luka"},
                         "actions": [{"action_id": "fastreply_unsub__2", "value": "a@b.c"}]}) == ("unsub", "a@b.c", "luka")
           and action_kind(UNSUB_NO_ACTION_ID) == "unsub_no", failures)
    _check("never their words in a log line",
           not any(p in line for line in logs for p in ("Please take me off", "stop by our office",
                                                         "Ok, sorry about that", "remove me from")), failures)


def _booking_sends_selftest(make, event, history, yes_out: dict, question_out: dict, now: datetime,
                            failures: list, out) -> None:
    """2026-10-09 booking-sends, fakes only: the model's read and lines on a
    booking, a colleague booked with the lead as a guest, what reads as
    "taken", stale times at Send, the digest flag, the lead's 8am."""
    import contextlib

    lead = "lukaeric@naironapp.com"
    taken_msg = "User either already has booking at this time or is not available"

    def book(kind: str, start: str | None, tz: str | None = "America/New_York", **extra) -> dict:
        return dict(yes_out, reply_text=extra.pop("text", "Perfect."),
                    booking={"kind": kind, "start_local": start, "tz": tz, "day": None}, **extra)

    def run(out_, text, *, response=None, **extra):
        a_, f_, s_ = make(autobook=True)
        if response is not None:
            f_.book_response = response
        f_.history = history(text=text)
        f_.model_outputs = [out_]
        return a_, f_, s_, a_.handle_reply(event(text=text, **extra))

    def draft_of(s_, a_, r_) -> dict:
        return s_.data.get(a_.draft_key(r_.get("draft_id") or "x")) or {}

    def buttons(f_) -> list:
        return [e.get("action_id") for p_ in f_.slack("chat.postMessage") for b in p_["body"].get("blocks") or []
                if b.get("type") == "actions" for e in b["elements"]]

    def sent_text(f_, i=-1) -> str:
        sends = f_.sends()
        return html_to_text(((sends[i] if sends else {}).get("body") or {}).get("email_body"), cut_quotes=False)

    def click(a_, r_) -> dict:
        return a_.handle_action({"action": "send", "draft_id": r_.get("draft_id"), "user_name": "luka"})

    def thread_texts(f_) -> list:
        return [json.dumps(c["body"]) for c in f_.slack("chat.postMessage") if c["body"].get("thread_ts")]

    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(out):
        # (a) Jev read a meeting request, the model a question it can't answer: a Book it draft
        q_text = "Monday 9am works. Before then, does it work with Yardi?"
        aA1, fA1, sA1, rA1 = run(book("offered_range_time", "2026-10-12T09:00", intent="question",
                                      auto_send_ok=False, text="Good question on Yardi, I'll check and come "
                                                               "back to you before Monday."), q_text,
                                 reply_class={"type": "meeting_request", "confidence": 0.8})
        aA2, fA2, sA2, rA2 = run(book("offered_range_time", "2026-10-12T09:00", auto_send_ok=False),
                                 "Monday 9am works.")
        aA3, fA3, sA3, rA3 = run(book("offered_range_time", "2026-10-12T09:00",
                                      text="Great, talk Monday.\nI'll bring a couple of examples."),
                                 "Monday 9am works.")
        aA4, fA4, sA4, rA4 = run(book("offered_range_time", "2026-10-12T09:00", text="Great, 9am it is."),
                                 "Monday 9am works.")
        # (a) review 2026-10-09: a "later" read naming a time: the Book it draft never carries its
        # "I'll reach back out on the 19th." above "Booked..."
        aA5, fA5, sA5, rA5 = run(book("new_time_with_tz", "2026-10-19T10:00", intent="later", auto_send_ok=False,
                                      text="Totally get it, thanks Dana.\nI'll reach back out on the 19th."),
                                 "Swamped this week. Try me Monday the 19th at 10am?")
        draftA5 = draft_of(sA5, aA5, rA5)
        # (b) a colleague names the time: Book it books them, the lead a guest
        aB, fB, sB, rB = run(book("new_time_with_tz", "2026-10-12T09:00"),
                             "I run leasing here, Monday 9am ET works for me.",
                             reply_from={"email": "bob@devtestrealty.com", "name": "Bob Smith"})
        draftB = draft_of(sB, aB, rB)
        clickB = click(aB, rB)
        bodyB = (fB.bookings or [{}])[0]
        # (c) Cal.com's own "already has booking": taken, the refused 9:00 cut out
        aC1, fC1, sC1, rC1 = run(book("offered_range_time", "2026-10-12T09:00"), "Monday 9am works.",
                                 response=(400, {"status": "error", "error": {"code": "BadRequestException",
                                                                            "message": taken_msg}}))
        # (c) any other refusal (out of bounds): a draft and a warning, never "taken"
        aC2, fC2, sC2, rC2 = run(book("offered_range_time", "2026-10-12T09:00"), "Monday 9am works.",
                                 response=(400, {"status": "error", "error": {
                                     "message": "The event type can't be booked at the \"start\" time provided."}}))
        # (d) a question draft with times, sent a day later: the block re-rendered at Send
        aD, fD, sD = make()
        fD.history = history()
        fD.model_outputs = [dict(question_out, offer_times=True,
                                 reply_text="Good question, it's a short call to get to know each other.")]
        rD = aD.handle_reply(event())
        draftD_before = dict(draft_of(sD, aD, rD))
        aD.now = lambda: datetime(2026, 10, 9, 11, 0, tzinfo=timezone.utc)   # Fri 7am ET: 8:30 is 1.5 h away
        digestD = aD.digest_items()
        sendD = click(aD, rD)
        draftD = draft_of(sD, aD, rD)
        textD = sent_text(fD)
        threadD = sD.data.get(aD.thread_key(lead)) or {}
        # (d) stale and Cal.com down: refused, nothing sent, still pending, flagged in the digest
        aE, fE, sE = make()
        fE.history = history()
        fE.model_outputs = [dict(question_out, offer_times=True)]
        rE = aE.handle_reply(event())
        aE.now = lambda: datetime(2026, 10, 9, 13, 0, tzinfo=timezone.utc)   # after Fri 8:30 ET
        fE.cal_status = 500
        digestE = aE.digest_items()
        sendE = click(aE, rE)
        draftE = draft_of(sE, aE, rE)
        # (d) review 2026-10-09 ("when i send send, it sends instantly"): a Book it time 1.5 h away books
        # and sends at once; Cal.com's own minimum notice decides, not ours
        aF, fF, sF, rF = run(book("new_time_no_tz", "2026-10-12T09:30", tz=None), "Monday 9:30 works.")
        aF.now = lambda: datetime(2026, 10, 12, 12, 0, tzinfo=timezone.utc)   # Mon 8am ET
        sendF = click(aF, rF)
        # (d) ...a Book it time already past: refused, nothing booked or sent
        aF2, fF2, sF2, rF2 = run(book("new_time_no_tz", "2026-10-12T09:30", tz=None), "Monday 9:30 works.")
        aF2.now = lambda: datetime(2026, 10, 12, 13, 45, tzinfo=timezone.utc)   # Mon 9:45am ET
        sendF2 = click(aF2, rF2)
        # (d) that day's ranges in a sentence (4pm after a 3pm close), stale: refused, not rewritten
        aG, fG, sG, rG = run(book("offered_range_time", "2026-10-12T16:00"), "Monday 4pm works.")
        aG.now = lambda: datetime(2026, 10, 12, 12, 0, tzinfo=timezone.utc)
        sendG = click(aG, rG)
        # (d) fresh times: sent exactly as drafted, no note
        aH, fH, sH = make()
        fH.history = history()
        fH.model_outputs = [dict(question_out, offer_times=True)]
        rH = aH.handle_reply(event())
        draftH = dict(draft_of(sH, aH, rH))
        sendH = click(aH, rH)
        # (e) Morgan (Phoenix, AZ in the CRM): nothing before 8am theirs
        aM, fM, sM = make()
        fM.history = history()
        fM.model_outputs = [dict(yes_out, reply_text="Thanks Morgan, happy to.", offer_times=True)]
        rM = aM.handle_reply(event(email="lukaeric@naironteam.com", cid="4102460"))
        textM = sent_text(fM)
        # (e2) a replay carries no Attio ids (Tonya Tiedemann, 2026-10-15: LA live, NY on the
        # replay): the lead is found by email, read-only, and the times are in their zone
        chi_person = {"id": {"record_id": "p-chi"}, "values": {
            "company": [{"target_object": "companies", "target_record_id": "c-chi"}],
            "primary_location": [{"locality": "Chicago", "region": "IL", "country_code": "US"}]}}

        class ChiAttio:
            def __init__(self):
                self.lookups: list = []

            def resolve_by(self, obj, attribute, value):
                self.lookups.append((obj, attribute, value))
                return chi_person if (obj, value) == ("people", "chi@windypm.com") else None

            def by_ids(self, obj, ids):
                return {i: chi_person for i in ids if i == "p-chi"}

        chiR = ChiAttio()
        aCR, fCR, _ = make()
        aCR._attio_read_factory = lambda: chiR
        aCR.crm = lambda ev: attio_crm(ev, attio=chiR)
        fCR.history = history(mid="<chr@x>")
        fCR.model_outputs = [dict(question_out, offer_times=True)]
        rCR = aCR.handle_reply(event(email="chi@windypm.com", mid="<chr@x>", person_id=None, company_id=None,
                                     replay=True, force_draft=True))

    print("booking-sends (2026-10-09): the model's answer, colleagues, 'taken', stale times, the lead's 8am")
    draftA1 = draft_of(sA1, aA1, rA1)
    _check("(a) a meeting request the model reads as a question: nothing booked or sent, a Book it draft with its "
           "answer + the booked line",
           rA1.get("decision") == "draft" and fA1.bookings == [] and fA1.sends() == []
           and BOOK_ACTION_ID in buttons(fA1) and "intent question: needs your call" in rA1.get("gate", [])
           and "I'll check and come back to you before Monday." in draftA1.get("reply_text", "")
           and "Booked, the invite is on its way for Mon Oct 12, 9am ET." in draftA1.get("reply_text", "")
           and fA1.booking_lookups == [], failures)
    _check("(a) intent yes but auto_send_ok false: a Book it draft too",
           rA2.get("decision") == "draft" and fA2.bookings == [] and fA2.sends() == []
           and "agent asked for review: needs your call" in rA2.get("gate", []), failures)
    _check("(a) auto-booked: the confirmation is the model's lines, then the booked line, then the sign-off",
           rA3.get("decision") == "auto_sent" and len(fA3.bookings) == 1
           and sent_text(fA3).startswith("Great, talk Monday.\n\nI'll bring a couple of examples.\n\n"
                                         "Booked, the invite is on its way for Mon Oct 12, 9am ET.")
           and sent_text(fA3).rstrip().endswith("Best,\nLuka"), failures)
    _check("(a) a clock time in the model's lines: a Book it draft, nothing booked",
           rA4.get("decision") == "draft" and fA4.bookings == [] and fA4.sends() == []
           and "a time in the model's own lines: needs your call" in rA4.get("gate", []), failures)
    _check("(b) a colleague names the time: the Book it draft says who gets booked",
           (draftB.get("book") or {}).get("attendee", {}).get("email") == "bob@devtestrealty.com"
           and (draftB.get("book") or {}).get("guests") == [lead]
           and f"Book it books bob@devtestrealty.com, {lead} as a guest" in draftB.get("gate", []), failures)
    _check("(b) Book it books the colleague as the attendee, the lead in guests; both checked for a booking first; "
           "the thread says so",
           clickB.get("action") == "sent" and (bodyB.get("attendee") or {}).get("email") == "bob@devtestrealty.com"
           and (bodyB.get("attendee") or {}).get("name") == "Bob Smith" and bodyB.get("guests") == [lead]
           and [x["email"] for x in fB.booking_lookups] == [lead, "bob@devtestrealty.com"]
           and any("as a guest" in t for t in thread_texts(fB)), failures)
    _check("(c) Cal.com's 'already has booking' (400) is taken: fresh times auto-sent, the refused 9:00 cut out",
           rC1.get("decision") == "auto_sent" and "taken" in rC1 and "That time just got taken" in sent_text(fC1)
           and "Mon Oct 12, 8:30-9am or 9:30-10am ET" in sent_text(fC1)
           and any(taken_msg in t for t in thread_texts(fC1)), failures)
    _check("(c) any other refusal: a draft and a warning naming Cal.com's reason, never 'taken', nothing sent",
           rC2.get("decision") == "draft" and "taken" not in rC2 and fC2.sends() == []
           and "That time just got taken" not in draft_of(sC2, aC2, rC2).get("reply_text", "")
           and any("can't be booked" in g for g in rC2.get("gate", []))
           and any("Nothing booked" in t for t in thread_texts(fC2)), failures)
    textC2 = draft_of(sC2, aC2, rC2).get("reply_text", "")
    _check("(c) ...the draft never says the refused time works nor offers it again (review 2026-10-09): "
           "'Sorry, <time> doesn't work for me.' + that day's other times, 9:00 cut",
           textC2.startswith("Sorry, Mon Oct 12, 9am ET doesn't work for me.")
           and "8:30-9am or 9:30-10am ET" in textC2 and "8:30-10am" not in textC2
           and "Perfect." not in textC2, failures)
    _check("(a) a 'later' read naming a time: the Book it draft opens 'Thanks Dana.', never the model's "
           "'I'll reach back out' above 'Booked...'",
           rA5.get("decision") == "draft" and fA5.bookings == [] and fA5.sends() == []
           and BOOK_ACTION_ID in buttons(fA5)
           and draftA5.get("reply_text", "").startswith("Thanks Dana.\n\nBooked, the invite is on its way for "
                                                        "Mon Oct 19, 10am ET.")
           and "reach back out" not in draftA5.get("reply_text", ""), failures)
    old_block_D = cal_mod.block_text([d["label"] for d in draftD_before["offered"]["days"]],
                                     draftD_before["offered"]["link"])
    _check("(d) Send a day later: the block re-rendered from fresh slots (Fri gone), the model's lines untouched",
           sendD.get("action") == "sent" and "Fri Oct 9" in draftD_before.get("reply_text", "")
           and old_block_D in draftD_before.get("reply_text", "")
           and textD.startswith("Good question, it's a short call to get to know each other.")
           and "Fri Oct 9" not in textD and "Mon Oct 12, 8:30-10am or 11:30am-3pm ET" in textD
           and "Tue Oct 13, 10-10:30am ET" in textD, failures)
    _check("(d) ...the Slack 'Sent' message shows that exact text and says the times were refreshed; draft and "
           "thread keep the new offer",
           any("Sent to" in t and "Mon Oct 12, 8:30-10am or 11:30am-3pm ET" in t and "fresh times at Send" in t
               and "Fri Oct 9" not in t for t in thread_texts(fD))
           and draftD.get("times_refreshed_at") and draftD.get("reply_text", "").startswith("Good question")
           and "Fri Oct 9" not in draftD.get("reply_text", "")
           and [d["label"] for d in (threadD.get("offered") or {}).get("days", [])][:1]
           == ["Mon Oct 12, 8:30-10am or 11:30am-3pm ET"], failures)
    _check("(d) stale and Cal.com down: refused ('Times went stale, redraft'), nothing sent, still pending",
           sendE.get("action") == "stale_times" and fE.sends() == [] and draftE.get("status") == "pending"
           and any(TIMES_STALE in t for t in thread_texts(fE)), failures)
    _check("(d) a Book it time 1.5 h away: booked and sent now, never refused as stale",
           sendF.get("action") == "sent" and len(fF.bookings) == 1 and len(fF.sends()) == 1
           and draft_of(sF, aF, rF).get("status") == "sent"
           and not any(TIMES_STALE in t for t in thread_texts(fF)), failures)
    _check("(d) a Book it time already past: refused, nothing booked or sent, still pending",
           sendF2.get("action") == "stale_times" and "has already passed" in sendF2.get("error", "")
           and fF2.bookings == [] and fF2.sends() == []
           and draft_of(sF2, aF2, rF2).get("status") == "pending", failures)
    _check("(d) that day's ranges written into a sentence, stale: refused, never rewritten",
           sendG.get("action") == "stale_times" and fG.sends() == []
           and "not in the availability block" in sendG.get("error", ""), failures)
    _check("(d) fresh times: sent word for word, no refresh note",
           sendH.get("action") == "sent" and sent_text(fH).startswith("Good question")
           and "Fri Oct 9, 8:30-10am ET" in sent_text(fH)
           and draft_of(sH, aH, rH).get("reply_text") == draftH.get("reply_text")
           and not any("fresh times at Send" in t for t in thread_texts(fH)), failures)
    _check("(d) the morning digest flags a draft whose times went stale, not a fresh one",
           [i.get("stale_times", "")[:28] for i in digestE] == ["the first time offered, Fri "]
           and "⚠️ times went stale" in digest_line(digestE[0]) if digestE else False, failures)
    _check("(d) ...a fresh draft reads no flag",
           all("stale_times" not in i for i in aH.digest_items() + [{}])
           and "times went stale" not in digest_line({"name": "x", "type": "reply draft", "waiting": "1h"}),
           failures)
    _check("(d) the digest before a stale Send lists it as stale", bool(digestD and digestD[0].get("stale_times")),
           failures)
    _check("(e2) a replay with no Attio ids (Tonya Tiedemann, 2026-10-15): the lead found by email in Attio "
           "(read-only), the times in their zone (Chicago), never the ET fallback",
           rCR.get("lead_tz") == "America/Chicago"
           and chiR.lookups == [("people", "email_addresses", "chi@windypm.com")], failures)
    _check("(e) Morgan in Phoenix (AZ, ET-3): Fri 8:30-10am ET and Tue 10-10:30am ET (before 8am theirs) never "
           "offered; Mon 11:30am-3pm ET is",
           rM.get("decision") == "auto_sent" and rM.get("lead_tz") == "America/Phoenix"
           and "Mon Oct 12, 11:30am-3pm ET" in textM and "8:30" not in textM and "Tue Oct 13" not in textM
           and "Fri Oct 9" not in textM, failures)


def _review_selftest(make, event, history, yes_out: dict, question_out: dict, now: datetime,
                     failures: list, out, logs: list) -> None:
    """The 2026-10-09 review's fixes (sends and safety, silence and state),
    fakes only: nothing is sent, booked or unsubscribed for real."""
    import contextlib

    lead = "lukaeric@naironapp.com"
    later = now + timedelta(minutes=10)

    def reply_item(mid: str, text: str, at: datetime) -> dict:
        return {"type": "REPLY", "time": _iso(at), "stats_id": "st-1", "message_id": mid,
                "email_body": f"<p>{text}</p>"}

    def send(agent, draft_id) -> dict:
        return agent.handle_action({"action": "send", "draft_id": draft_id, "user_name": "luka"})

    def objection(kind: str, opt_out: bool = False, text: str = "") -> dict:
        return {"kind": kind, "reason": "", "timing": False, "reply_text": text, "why": "x", "opt_out": opt_out}

    def booking(kind: str, start: str, tz: str) -> dict:
        return dict(yes_out, reply_text="Perfect.", booking={"kind": kind, "start_local": start, "tz": tz,
                                                              "day": None})

    def top_posts(fakes) -> list:
        return [c["body"] for c in fakes.slack("chat.postMessage") if not c["body"].get("thread_ts")]

    def thread_posts(fakes) -> list:
        return [c["body"] for c in fakes.slack("chat.postMessage") if c["body"].get("thread_ts")]

    soft = objection("soft_no", text="Totally fair, Dana. Is it timing?\n\nEither way, I'll stop emailing.")
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(out):
        # V1 a possible opt-out in their own thread (a quiet hard no since 2026-10-09): the open draft can
        # never go out
        a1, f1, s1 = make()
        f1.history = history()
        f1.model_outputs = [question_out]
        d1 = a1.handle_reply(event()).get("draft_id")
        a1.now = lambda: later
        f1.history = history() + [reply_item("<v1@x>", "please don't email me until Q1", later)]
        f1.model_outputs = [objection("soft_no", opt_out=False)]
        posts1_before = len(f1.slack("chat.postMessage"))
        r1 = a1.handle_reply(event(mid="<v1@x>", text="please don't email me until Q1", positive=False,
                                   needs=False, reply_class={"type": "not_interested", "confidence": 0.9}))
        posts1 = len(f1.slack("chat.postMessage"))
        st1 = s1.data.get(a1.thread_key(lead)) or {}
        dr1 = s1.data.get(a1.draft_key(d1 or "x")) or {}
        dig1 = a1.digest_items()
        send1 = send(a1, d1)
        # V2 an objection thread, its soft-no draft unsent, then "No." again
        a2, f2, s2 = make()
        f2.history = history(text="Not interested.")
        f2.model_outputs = [soft]
        r2a = a2.handle_reply(event(text="Not interested.", positive=False, needs=False,
                                    reply_class={"type": "not_interested", "confidence": 0.9}))
        a2.now = lambda: later
        f2.history = history(text="Not interested.") + [reply_item("<v2@x>", "No.", later)]
        r2 = a2.handle_reply(event(mid="<v2@x>", text="No.", positive=False, needs=False,
                                   reply_class={"type": "not_interested", "confidence": 0.9}))
        dr2 = s2.data.get(a2.draft_key(r2a.get("draft_id") or "x")) or {}
        send2 = send(a2, r2a.get("draft_id"))
        # V3 their next reply's model call fails: the older draft goes too
        a3, f3, s3 = make()
        f3.history = history()
        f3.model_outputs = [question_out]
        d3 = a3.handle_reply(event()).get("draft_id")
        a3.now = lambda: later
        f3.history = history() + [reply_item("<v3@x>", "Also, how long is it?", later)]
        f3.model_outputs = [{"status": 500}, {"status": 500}, {"status": 500}]
        r3 = a3.handle_reply(event(mid="<v3@x>", text="Also, how long is it?"))
        dr3 = s3.data.get(a3.draft_key(d3 or "x")) or {}
        dig3 = a3.digest_items()
        send3 = send(a3, d3)
        # V4 Send refuses when they wrote after the draft (a reply turn still running), by state alone
        a4, f4, s4 = make()
        f4.history = history()
        f4.model_outputs = [question_out]
        d4 = a4.handle_reply(event()).get("draft_id")
        key4 = a4.thread_key(lead)
        st4 = s4.data[key4]
        st4["last_reply_at"] = _iso(later)
        s4.put(key4, st4)
        dig4 = a4.digest_items()
        send4 = send(a4, d4)
        upd4 = [c["body"] for c in f4.slack("chat.update") if REPLACED_BY_REPLY in c["body"].get("text", "")]
        # V5 the thread state can't be read at Send: nothing sent, the draft stays pending
        a5, f5, s5 = make()
        f5.history = history()
        f5.model_outputs = [question_out]
        d5 = a5.handle_reply(event()).get("draft_id")
        real_get = s5.get

        def broken_get(k):
            if "/reply-threads/" in k:
                raise RuntimeError("s3 throttled")
            return real_get(k)

        s5.get = broken_get
        send5 = send(a5, d5)
        s5.get = real_get
        dr5 = s5.data.get(a5.draft_key(d5 or "x")) or {}
        # V6 auto-book with a reply of ours still queued: a Book it draft, nothing booked or sent
        a6, f6, s6 = make(autobook=True)
        f6.history = history(text="Monday 9am works for me.") + [
            {"type": "SENT", "time": None, "stats_id": "st-1", "message_id": None,
             "email_body": "<p>Would any of these times work?</p>"}]
        f6.model_outputs = [booking("offered_range_time", "2026-10-12T09:00", "America/New_York")]
        r6 = a6.handle_reply(event(text="Monday 9am works for me."))
        dr6 = s6.data.get(a6.draft_key(r6.get("draft_id") or "x")) or {}
        gate6 = a6._booking_gate({"auto_sends": 0}, "Thanks.\n\nBest,\nLuka",
                                 {"guard_notes": ["already answered in Smartlead after this reply"],
                                  "lane": "podcast"})
        # V7 a colleague names the time: a Book it draft for Luka, never booked for the lead
        a7, f7, s7 = make(autobook=True)
        f7.history = history(text="I run leasing here, Monday 9am ET works for me.")
        f7.model_outputs = [booking("new_time_with_tz", "2026-10-12T09:00", "America/New_York")]
        r7 = a7.handle_reply(event(text="I run leasing here, Monday 9am ET works for me.",
                                   reply_from={"email": "bob@devtestrealty.com", "name": "Bob Smith"}))
        dr7 = s7.data.get(a7.draft_key(r7.get("draft_id") or "x")) or {}
        # V8 a colleague's "remove me": a quiet hard no, never the lead's automatic opt-out
        a8, f8, s8 = make()
        f8.history = history(text="Please remove me from your list")
        f8.model_outputs = [objection("hard_no", opt_out=True)]
        r8 = a8.handle_reply(event(text="Please remove me from your list", positive=False, needs=False,
                                   reply_class={"type": "unsubscribe", "confidence": 0.9},
                                   reply_from={"email": "bob@devtestrealty.com", "name": "Bob Smith"}))
        slack8 = [c for c in f8.calls if c["url"].startswith(SLACK_API)]
        # V9 a person Jev reads as out-of-office at 0.45: never silent
        a9, f9, s9 = make()
        f9.history = history(text="Traveling this week, interested though, ping me Monday")
        f9.model_outputs = [objection("other", text="Safe travels, Dana. Monday it is.")]
        r9 = a9.handle_reply(event(text="Traveling this week, interested though, ping me Monday", positive=False,
                                   needs=False, reply_class={"type": "out_of_office", "confidence": 0.45}))
        # V9b a spam filter's challenge the hand-off read as a person (J Ryan Harvey, 2026-10-15,
        # scrubbed): quiet, no model call, no Slack, no thread
        sav_html = ("<p>______________________</p><p>Message from \"Ryan Harvey\"</p><p>______________________</p>"
                    "<p>In an effort to Minimize Spam E-Mail, Example Co has implemented Sender Address "
                    "Verification (SAV) as a spam filter.</p><p>By pressing REPLY and SEND to this message your "
                    "original message will be delivered to the top of my inbox.</p>"
                    "<p>100% Spam Free E-Mail provided by Sendio</p>")
        a9b, f9b, s9b = make()
        f9b.history = history(text=sav_html)
        r9b = a9b.handle_reply(dict(event(text="Message from Ryan Harvey", positive=False, needs=False,
                                          reply_class={"type": "other", "confidence": 0.5}), reply_raw=sav_html))
        # V10 a podcast yes carrying the sales demo link (and the sales calendar): a draft
        a10, f10, _s10 = make()
        a10.config.assets = {**a10.config.assets, "demo_url": "https://naironai.com/demo",
                             "podcast_info_url": "https://naironai.com/podcast/guest"}
        booking_link = a10.config.assets["calendars"]["podcast"]["link"]
        f10.history = history()
        f10.model_outputs = [dict(yes_out, reply_text=f"Amazing, thanks Dana. Here: {booking_link}\n"
                                                      "Hear Sam first: https://naironai.com/demo")]
        r10 = a10.handle_reply(event())
        # V11 the auto-send times out after Smartlead may have queued it
        a11, f11, s11 = make()
        f11.history = history()
        f11.model_outputs = [yes_out]
        f11.reply_status = 503
        r11 = a11.handle_reply(event())
        d11 = r11.get("draft_id")
        dr11 = dict(s11.data.get(a11.draft_key(d11 or "x")) or {})
        f11.reply_status = 200
        f11.history = history() + [{"type": "SENT", "time": None, "stats_id": "st-1", "message_id": None,
                                    "email_body": "<p>Amazing, thanks Dana.</p>"}]
        sends11 = len(f11.sends())
        send11 = send(a11, d11)
        sends11_after = len(f11.sends())
        # ...the same, Smartlead's thread unreadable at Send: refused; readable and clean: sent
        a12, f12, s12 = make()
        f12.history = history()
        f12.model_outputs = [yes_out]
        f12.reply_status = 503
        d12 = a12.handle_reply(event()).get("draft_id")
        f12.reply_status, f12.history_status = 200, 500
        send12a = send(a12, d12)
        dr12 = dict(s12.data.get(a12.draft_key(d12 or "x")) or {})
        f12.history_status = 200
        send12b = send(a12, d12)
        # ...Luka answered by hand in Smartlead after a plain draft: Send refuses
        a13, f13, s13 = make()
        f13.history = history()
        f13.model_outputs = [question_out]
        d13 = a13.handle_reply(event()).get("draft_id")
        a13.now = lambda: later
        f13.history = history() + [{"type": "SENT", "time": _iso(now + timedelta(minutes=5)), "stats_id": "st-1",
                                    "message_id": "<hand@x>", "email_body": "<p>By hand</p>"}]
        send13 = send(a13, d13)
        # ...a Send that times out: the next click checks Smartlead first, then sends
        a14, f14, s14 = make()
        f14.history = history()
        f14.model_outputs = [question_out]
        d14 = a14.handle_reply(event()).get("draft_id")
        f14.reply_status = 502
        send14a = send(a14, d14)
        dr14 = dict(s14.data.get(a14.draft_key(d14 or "x")) or {})
        f14.reply_status = 200
        send14b = send(a14, d14)
        # V15 their next reply can't be posted in the thread (Slack down): claimed, on the record, alerted
        a15, f15, s15 = make()
        f15.history = history()
        f15.model_outputs = [question_out]
        d15 = a15.handle_reply(event()).get("draft_id")
        a15.now = lambda: later
        f15.slack_invalid, f15.slack_fail_hard, f15.slack_invalid_thread = 3, True, True
        r15 = a15.handle_reply(event(mid="<v15@x>", text="Can we do Thursday?"))
        f15.slack_invalid, f15.slack_fail_hard, f15.slack_invalid_thread = 0, False, False
        st15 = s15.data.get(a15.thread_key(lead)) or {}
        send15 = send(a15, d15)
        # V16 a failed turn never moves the chase (a sticky "Closed - said no" stays)
        a16, _f16, s16 = make()
        s16.put(a16.thread_key(lead), {"channel": "C-TEST", "thread_ts": "1.1", "lead_email": lead,
                                       "kind": "objection", "chase_status": chase_mod.SAID_NO,
                                       "objection": {"type": "soft_no", "sent_at": _iso(now)}})
        for failed in ("slack_failed", "state_conflict", "objection_failed"):
            a16._chase_on_reply(event(positive=False, reply_class={"type": "not_interested", "confidence": 0.4}),
                                lead, {"ok": False, "action": failed})
        st16 = s16.data.get(a16.thread_key(lead)) or {}
        # V17 the Cal.com check: the key is passed, Smartlead's spelling asked as given + lower-cased
        a17, f17, _s17 = make()
        f17.cal_existing = [{"status": "accepted", "uid": "bk-17", "start": "2026-10-12T13:00:00.000Z",
                             "attendees": [{"email": "John.Smith@Acme.com"}]}]
        logs17 = len(logs)
        found17, note17 = a17._chase_booked("john.smith@acme.com", "John.Smith@Acme.com")
        cal_logs17 = [line for line in logs[logs17:] if '"kind": "chase_cal"' in line]
        # V18 the booking confirmation never greets an address (the code's own greeting: since
        # 2026-10-09 it opens with the model's lines, so this model wrote only a sign-off)
        a18, f18, _s18 = make(autobook=True)
        f18.history = history(text="Monday 9am works for me.")
        f18.model_outputs = [dict(booking("offered_range_time", "2026-10-12T09:00", "America/New_York"),
                                  reply_text="Best,\nLuka")]
        r18 = a18.handle_reply(event(text="Monday 9am works for me.", lead_name="jane.doe@acme.com"))
        sent18 = html_to_text(((f18.sends() or [{}])[0].get("body") or {}).get("email_body"))

    print("review 2026-10-09: sends and safety, silence and state")
    _check("a possible opt-out in their own thread (keyword only): a quiet hard no, the open draft superseded, "
           "nothing new posted, the digest empty, and Send on the old draft sends nothing",
           r1.get("action") == "hard_no" and r1.get("possible_opt_out") == "keyword"
           and dr1.get("status") == "superseded" and st1.get("open_drafts") == [] and posts1 == posts1_before
           and dig1 == [] and send1.get("action") == "noop" and f1.sends() == [], failures)
    _check("a second no in an objection thread: closed, its unsent soft-no draft superseded, Send sends nothing",
           r2a.get("action") == "objection_opened" and r2.get("action") == "objection_closed"
           and dr2.get("status") == "superseded" and send2.get("action") == "noop" and f2.sends() == [], failures)
    _check("their next reply's model call fails: 'couldn't draft', the older draft superseded, not in the digest, "
           "Send sends nothing",
           r3.get("decision") == "failed" and dr3.get("status") == "superseded" and dig3 == []
           and send3.get("action") == "noop" and f3.sends() == [], failures)
    _check("a reply after the draft (by state alone): not in the digest; Send sends nothing, greys it out "
           "'Replaced: they wrote again' (kept, not deleted)",
           dig4 == [] and send4.get("action") == "noop" and send4.get("status") == "they_wrote_again"
           and f4.sends() == [] and upd4 and f4.slack("chat.delete") == [], failures)
    _check("send_refusal: an Unsubscribe? card waiting, a closed objection and a newer reply refuse; a clean "
           "thread does not",
           send_refusal({"created_at": "2026-10-08T10:00:00.000Z"}, "d", {"open_drafts": ["d"],
                         UNSUB_CONFIRM: {"status": "pending"}}) == "they_wrote_again"
           and send_refusal({"created_at": "2026-10-08T10:00:00.000Z"}, "d", {
               "open_drafts": ["d"], "kind": "objection", "objection": {"closed_at": "x"}}) == "they_wrote_again"
           and send_refusal({"created_at": "2026-10-08T10:00:00.000Z"}, "d", {
               "open_drafts": ["d"], "last_reply_at": "2026-10-08T10:00:00.000Z"}) == "", failures)
    _check("the thread state unreadable at Send: refused (fail closed), a ⚠️ in the thread, the draft still "
           "pending, nothing sent",
           send5.get("action") == "state_unreadable" and f5.sends() == [] and dr5.get("status") == "pending"
           and any("Couldn't check the thread" in p.get("text", "") for p in thread_posts(f5)), failures)
    _check("auto-book with a reply of ours still queued in Smartlead: a Book it draft, nothing booked, nothing "
           "sent",
           r6.get("decision") == "draft" and f6.bookings == [] and f6.sends() == [] and dr6.get("book")
           and any(QUEUED_NOTE in g for g in dr6.get("gate") or []), failures)
    _check("the booking gate carries the thread's guard notes",
           "already answered in Smartlead after this reply" in gate6, failures)
    _check("a colleague names the time: a Book it draft naming who wrote, nothing booked for the lead",
           r7.get("decision") == "draft" and f7.bookings == [] and f7.sends() == [] and dr7.get("book")
           and any("written by bob@devtestrealty.com" in g for g in dr7.get("gate") or []), failures)
    _check("a colleague's 'remove me' (keyword + model agree): a quiet hard no naming who wrote, nothing in "
           "Slack, never the lead's automatic opt-out",
           r8.get("action") == "hard_no" and r8.get("opt_out_model") is True
           and r8.get("possible_opt_out") == "written by bob@devtestrealty.com, not the lead" and slack8 == []
           and not any(c["path"].endswith("/unsubscribe") for c in f8.calls), failures)
    _check("a spam filter's challenge the hand-off read as a person (Sendio, J Ryan Harvey 2026-10-15): quiet, "
           "no model call, nothing in Slack, no thread; looks_automated agrees",
           r9b.get("action") == "quiet" and f9b.model_calls() == [] and f9b.slack("chat.postMessage") == []
           and s9b.data.get(a9b.thread_key("lukaeric@naironapp.com")) is None and looks_automated(sav_html)
           and not looks_human(sav_html), failures)
    _check("a person Jev reads as out-of-office at 0.45: answered (a draft in a compact thread), never quiet; "
           "at 0.9 it stays a machine",
           r9.get("action") == "reply_opened" and r9.get("decision") == "draft"
           and human_no_thread({"reply_class": {"type": "out_of_office", "confidence": 0.45}, "reply_text": "x"})
           and not human_no_thread({"reply_class": {"type": "out_of_office", "confidence": 0.9}, "reply_text": "x"})
           and is_machine_reply({"is_auto_reply": True}), failures)
    allowed_pod = lane_allowed_links("podcast", a10.config.assets)
    _check("links are per lane: a podcast yes carrying the sales demo link is a draft; podcast allows its "
           "calendar and its info page, never the demo or the sales calendar",
           r10.get("decision") == "draft" and f10.sends() == []
           and any("not a configured asset" in g for g in r10.get("gate") or [])
           and booking_link in allowed_pod and "https://naironai.com/podcast/guest" in allowed_pod
           and "https://naironai.com/demo" not in allowed_pod
           and "https://cal.com/team/nairon-ai/nairon-demo-call" not in allowed_pod
           and "https://cal.com/team/nairon-ai/nairon-demo-call" in lane_allowed_links("sales", a10.config.assets)
           and lane_allowed_links(None, a10.config.assets) == set(), failures)
    guards = lambda t: text_guards(t, intent="question", asset_value="", allowed_links=set())  # noqa: E731
    _check("guards: a spaced hyphen and a {first_name} placeholder are caught; '9-10am' ranges and line-start "
           "bullets are not",
           "contains a dash Luka never uses" in guards("Great - here are a few times")
           and "contains a placeholder" in guards("Hi {first_name},")
           and guards("Would any of these times work for you?\nMon Oct 12, 9-10am or 1:30-3pm ET\n- a bullet") == [],
           failures)
    _check("guards: 'You bring nothing' / 'nothing to bring' are caught like 'no prep' (Greg Paielli touch 2, "
           "2026-10-13; Luka cut it from Anne's draft, 2026-10-15); 'bring' in a plain sentence is not",
           'says "bring nothing"' in guards("25 minutes on Zoom. You bring nothing, I do the research.")
           and 'says "bring nothing"' in guards("There's nothing to bring, just your stories.")
           and 'says "no prep"' in guards("25 minutes on Zoom, no prep.")
           and guards("Feel free to bring a colleague. Nothing else needed from you yet?") == [],
           failures)
    _check("an auto-send that may have landed (503): a draft flagged uncertain; Send finds the queued reply in "
           "Smartlead and sends nothing",
           r11.get("decision") == "draft" and dr11.get("send_uncertain_at")
           and any("may have gone out" in g for g in dr11.get("gate") or [])
           and send11.get("status") == "answered_in_smartlead" and sends11_after == sends11, failures)
    _check("...Smartlead's thread unreadable at that Send: refused, still pending; readable and clean: sent once",
           send12a.get("action") == "check_failed" and dr12.get("status") == "pending"
           and send12b.get("action") == "sent", failures)
    _check("Luka answered by hand in Smartlead after a plain draft: Send sends nothing",
           send13.get("action") == "noop" and send13.get("status") == "answered_in_smartlead"
           and f13.sends() == [], failures)
    _check("a Send that fails with a 502: the draft flagged uncertain; the next click checks Smartlead, then sends",
           send14a.get("action") == "send_failed" and dr14.get("send_uncertain_at") and dr14.get("status") == "pending"
           and send14b.get("action") == "sent", failures)
    _check("their reply can't be posted in its thread: claimed, last_reply_at on the record, a top-level ⚠️, and "
           "Send on the older draft refused",
           r15.get("action") == "slack_failed" and "mid:v15@x" in (st15.get("processed_message_ids") or [])
           and st15.get("last_reply_at") == _iso(later)
           and any("couldn't post their reply" in p.get("text", "") for p in top_posts(f15))
           and send15.get("action") == "noop" and f15.sends() == [], failures)
    _check("a failed turn (slack_failed, state_conflict, objection_failed) never moves the chase: 'Closed - said "
           "no' stays",
           st16.get("chase_status") == chase_mod.SAID_NO and not st16.get("chase_reset_at")
           and {"slack_failed", "state_conflict", "objection_failed"} <= chase_mod.QUIET_ACTIONS, failures)
    _check("the chase's Cal.com check passes CAL_API_KEY (no chase_cal fallback line) and asks Smartlead's "
           "spelling as given and lower-cased",
           (found17 or {}).get("uid") == "bk-17" and note17 == "checked" and cal_logs17 == []
           and [x["email"] for x in f17.booking_lookups] == ["John.Smith@Acme.com", "john.smith@acme.com"]
           and all(str(x.get("auth") or "").startswith("Bearer ") for x in f17.booking_lookups), failures)
    _check("the booking confirmation never greets an address or a title: 'Thanks.'",
           r18.get("decision") == "auto_sent" and sent18.startswith("Thanks.")
           and thanks_line("Dr. Jane Smith") == "Thanks" and thanks_line("Jane Doe") == "Thanks Jane", failures)
    quoted_en = "Ok thanks\n\nLuka Eric wrote on 10/8/2026:\nEither way, I'll stop emailing."
    quoted_fr = "Merci\n\nLuka Eric a écrit :\nEither way, I’ll stop emailing."
    _check("our own 'Either way, I'll stop emailing.' never counts as their stop words; theirs still does",
           opt_out_words(quoted_en) and not opt_out_words(without_our_stop_line(quoted_en))
           and not opt_out_words(without_our_stop_line(quoted_fr))
           and opt_out_words(without_our_stop_line("please stop emailing me")) == "stop emailing", failures)
    sa = lambda **kw: status_reaction({"last_sent_at": "2026-10-20T00:00:00Z", "open_drafts": [],  # noqa: E731
                                       "chase_status": chase_mod.NO_ANSWER, **kw})
    _check("touch 4 sent with no answer: ⚪; a reply after it: 🟠 even while the chase still reads 'no answer'",
           sa(last_reply_at="2026-10-08T00:00:00Z") == REACTION_ARCHIVED
           and sa(last_reply_at="2026-10-25T00:00:00Z") == REACTION_PENDING, failures)


def _lead_lists_selftest() -> list[str]:
    """The Attio lead-list hooks (lead_lists.py, 2026-10-09), fakes only:
    a reply turn and a Send each sync the lead's list entries."""
    import contextlib
    import io

    from . import lead_lists

    failures: list[str] = []
    now = datetime(2026, 10, 8, 7, 40, 0, tzinfo=timezone.utc)
    reply_at = now - timedelta(seconds=40)
    booking = "https://cal.com/nairon-dev-test/25min"
    logs: list[str] = []
    words = "Sure, sounds interesting."

    def make(lists: bool = True) -> tuple:
        cfg = Config(bucket="b", prefix="dev/", channel="C-TEST", slack_token="xoxb-ll", smartlead_key="sl-ll",
                     openrouter_key="or-ll", autosend=True, send_delay_seconds=180, max_auto_sends=2,
                     assets={"calendars": {"podcast": {"user": "luka-eric-vuqogn", "event": "podcast-guest-call",
                                                       "link": booking}}},
                     dev_fixtures=True, context_dir=context_dir(), reply_cc="luka-cc@naironai.com",
                     lead_lists=lists)
        fakes, store = _Fakes(), MemoryStore()
        agent = Agent(cfg, store, opener=fakes.opener, now=lambda: now, sleep=lambda s: None, log=logs.append)
        attio = lead_lists._FakeAttio({"dana@x.com": "p-dana", "h@x.com": "p-h"})
        lead_lists.ensure_schema(attio, apply=True)
        attio.calls.clear()
        agent.lead_lists_attio = attio
        return agent, fakes, store, attio

    def event(email: str, mid: str, text: str = words, positive: bool = True, jev: str = "interested",
              auto: bool = False) -> dict:
        return {"lead_email": email, "lead_name": "Dana Podcast", "campaign_id": "4102456",
                "company_name": "Dev Test Realty", "reply_text": text, "reply_raw": f"<p>{text}</p>",
                "reply_time": _iso(reply_at), "reply_class": {"type": jev, "confidence": 0.9},
                "smartlead": {"stats_id": "st-1", "message_id": mid, "lead_id": "4713616226",
                              "app_url": "https://app.smartlead.ai/app/master-inbox?x=1"},
                "is_positive": positive, "is_auto_reply": auto, "needs_reply": positive}

    def history(mid: str, text: str = words) -> list[dict]:
        return [{"type": "SENT", "time": "2026-10-08T07:33:36.027Z", "stats_id": "st-1",
                 "message_id": "<s1@naironscale.com>", "subject": "guest on my podcast?",
                 "email_body": "<p>Hi Dana, it's a new show...</p>"},
                {"type": "REPLY", "time": _iso(reply_at), "stats_id": "st-1", "message_id": mid,
                 "subject": "Re: guest on my podcast?", "email_body": f"<div>{text}</div>"}]

    yes_out = {"intent": "yes", "auto_send_ok": True, "reason": "clear yes",
               "reply_text": f"Amazing, thanks Dana.\n\nGrab any time here: {booking}", "follow_up_date": None,
               "offer_times": False, "booking": {"kind": "none"}}
    question_out = {**yes_out, "intent": "question", "auto_send_ok": False, "reason": "asks about format",
                    "reply_text": "Good question, Luka will come back on that."}

    out = io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(out):
        a1, f1, s1, at1 = make()
        f1.history = history("<ll1@x>")
        f1.model_outputs = [yes_out]
        r1 = a1.handle_reply(event("dana@x.com", "<ll1@x>"))
        rep1 = at1.entry(lead_lists.REPLIED_LIST, "p-dana") or {}
        int1 = at1.entry(lead_lists.INTERESTED_LIST, "p-dana") or {}
        # a question drafts, then Send
        a2, f2, s2, at2 = make()
        f2.history = history("<ll2@x>", "What is the format?")
        f2.model_outputs = [question_out]
        r2 = a2.handle_reply(event("dana@x.com", "<ll2@x>", "What is the format?"))
        rep2 = dict(at2.entry(lead_lists.REPLIED_LIST, "p-dana") or {})
        sent2 = a2.handle_action({"action": "send", "draft_id": r2.get("draft_id"), "user_name": "luka"})
        rep2b = at2.entry(lead_lists.REPLIED_LIST, "p-dana") or {}
        # a hard no: no thread, replied_leads only
        a3, f3, s3, at3 = make()
        # (a hostile no, not "remove me": that is an opt-out since the unsubscribe package)
        f3.history = history("<ll3@x>", "Not interested. This is spam.")
        f3.model_outputs = [{"kind": "hard_no", "reason": "", "timing": False, "reply_text": "",
                             "why": "asked to be removed"}]
        r3 = a3.handle_reply(event("h@x.com", "<ll3@x>", "Not interested. This is spam.", positive=False,
                                   jev="not_interested"))
        rep3 = at3.entry(lead_lists.REPLIED_LIST, "p-h") or {}
        # an auto-reply, and the switch off: no Attio call at all
        a4, f4, s4, at4 = make()
        a4.handle_reply(event("dana@x.com", "<ll4@x>", "I am out of the office until Monday.", positive=False,
                              jev="out_of_office", auto=True))
        a5, f5, s5, at5 = make(lists=False)
        f5.history = history("<ll5@x>")
        f5.model_outputs = [yes_out]
        r5 = a5.handle_reply(event("dana@x.com", "<ll5@x>"))
        # Attio down: the reply still goes out
        a6, f6, s6, at6 = make()
        at6.fail = "down"
        f6.history = history("<ll6@x>")
        f6.model_outputs = [yes_out]
        logs_before6 = len(logs)
        r6 = a6.handle_reply(event("dana@x.com", "<ll6@x>"))
        logs6 = logs[logs_before6:]
        # a promised-date follow-up sent with Send: touch 1, follow-up 2 five days on
        a7, f7, s7, at7 = make()
        s7.put(a7.thread_key("dana@x.com"), {
            "channel": "C-TEST", "thread_ts": "1.5", "lead_email": "dana@x.com",
            "campaign_name": "dev-fastreply/podcast/guest-invite", "last_reply_at": "2026-10-01T10:00:00.000Z",
            "follow_up": {"date": "2026-10-08", "promised_at": "2026-10-01T11:00:00.000Z", "draft_id": "fu1"},
            "open_drafts": ["fu1"], "last_draft_at": "2026-10-08T07:00:00.000Z"})
        s7.put(a7.draft_key("fu1"), {
            "id": "fu1", "status": "pending", "lead_email": "dana@x.com", "lead_name": "Dana Podcast",
            "campaign_id": "4102456", "channel": "C-TEST", "thread_ts": "1.5", "intent": "later",
            "reply_text": "Dana, you said to try back this week.", "followup": True,
            "target": {"stats_id": "st-1", "message_id": "<r@x>", "time": "2026-10-01T10:00:00.000Z",
                       "email_body": ""}, "created_at": "2026-10-08T07:00:00.000Z"})
        sent7 = a7.handle_action({"action": "send", "draft_id": "fu1", "user_name": "luka"})
        rep7 = at7.entry(lead_lists.REPLIED_LIST, "p-dana") or {}
        # the unsubscribe package x the lists (integration, 2026-10-09)
        def opt_model(opt_out: bool) -> dict:
            return {"kind": "hard_no", "reason": "", "timing": False, "reply_text": "", "why": "stop",
                    "opt_out": opt_out}
        a8, f8, s8, at8 = make()
        f8.history = history("<ll8@x>", "Stop")
        f8.model_outputs = [opt_model(True)]
        r8 = a8.handle_reply(event("h@x.com", "<ll8@x>", "Stop", positive=False, jev="unsubscribe"))
        rep8 = at8.entry(lead_lists.REPLIED_LIST, "p-h") or {}
        a9, f9, s9, at9 = make()
        f9.history = history("<ll9@x>", "Please remove me.")
        f9.model_outputs = [opt_model(False)]
        r9 = a9.handle_reply(event("h@x.com", "<ll9@x>", "Please remove me.", positive=False, jev="unsubscribe"))
        rep9 = at9.entry(lead_lists.REPLIED_LIST, "p-h") or {}
        slack9 = [c for c in f9.calls if c["url"].startswith(SLACK_API)]

    print("Attio lead lists (lead_lists.py, 2026-10-09)")
    _check("a yes auto-sent: replied + interested entries, intent yes, touch 0, their words, Slack link",
           r1.get("decision") == "auto_sent" and rep1 and rep1 == int1 and rep1.get("intent") == "yes"
           and rep1.get("touch") == 0 and rep1.get("last_message_preview") == words
           and rep1.get("last_message_at") == _iso(reply_at)
           and str(rep1.get("slack_thread", "")).startswith(f"{SLACK_WORKSPACE}/archives/C-TEST/p")
           and rep1.get("lane") == "podcast", failures)
    _check("...chase Scheduled: follow-up 1 two days after our auto-send (Thu Oct 8 -> Sat Oct 10 -> drafted "
           "Mon Oct 12, never the Friday before), last email from us set",
           rep1.get("chase_status") == lead_lists.SCHEDULED and rep1.get("next_step") == "Follow-up 1 if no reply"
           and rep1.get("next_step_due") == "2026-10-12" and rep1.get("last_touch_at"), failures)
    _check("a question drafted: interested (question), Waiting on Luka, send the draft",
           r2.get("decision") == "draft" and rep2.get("intent") == "question"
           and rep2.get("chase_status") == lead_lists.WAITING and rep2.get("next_step") == "Send the draft in Slack"
           and at2.entry(lead_lists.INTERESTED_LIST, "p-dana"), failures)
    _check("Send: the same entries updated (last email from us, Scheduled), intent kept",
           sent2.get("action") == "sent" and rep2b.get("chase_status") == lead_lists.SCHEDULED
           and rep2b.get("last_touch_at") and rep2b.get("intent") == "question"
           and at2.count(lead_lists.REPLIED_LIST, "p-dana") == 1
           and any(c[0] == "PATCH" for c in at2.calls), failures)
    _check("a hard no (no thread): replied_leads only, intent hard no, Closed - said no",
           r3.get("action") == "hard_no" and rep3.get("intent") == "hard no"
           and rep3.get("chase_status") == lead_lists.CLOSED_NO
           and at3.entry(lead_lists.INTERESTED_LIST, "p-h") is None, failures)
    _check("a promised-date follow-up sent: touch 1, Scheduled, follow-up 2 five days after it",
           sent7.get("action") == "sent" and rep7.get("touch") == 1
           and rep7.get("chase_status") == lead_lists.SCHEDULED
           and rep7.get("next_step") == "Follow-up 2 if no reply" and rep7.get("next_step_due") == "2026-10-13",
           failures)
    _check("an auto-reply never reaches the lists; LEAD_LISTS off: no Attio call at all",
           not at4.calls and not at5.calls and r5.get("decision") == "auto_sent", failures)
    _check("Attio down: the reply still auto-sends, one lead_lists_failed log line, no reply text logged",
           r6.get("decision") == "auto_sent" and any('"lead_lists_failed"' in line for line in logs6)
           and not any(words in line for line in logs), failures)
    _check("Config.from_env: lists on only with ATTIO_API_KEY, no DEV_FIXTURES, LEAD_LISTS not off",
           Config.from_env({"ATTIO_API_KEY": "k"}).lead_lists is True
           and Config.from_env({}).lead_lists is False
           and Config.from_env({"ATTIO_API_KEY": "k", "DEV_FIXTURES": "1"}).lead_lists is False
           and Config.from_env({"ATTIO_API_KEY": "k", "LEAD_LISTS": "off"}).lead_lists is False
           and Config().lead_lists is False, failures)
    _check("an auto opt-out ('Stop' + the model agrees): replied_leads says intent unsubscribed, "
           "Stopped - unsubscribed, no next step",
           r8.get("action") == "unsubscribed" and rep8.get("intent") == "unsubscribed"
           and rep8.get("chase_status") == lead_lists.STOPPED and not rep8.get("next_step")
           and at8.entry(lead_lists.INTERESTED_LIST, "p-h") is None, failures)
    _check("'Please remove me.' with the model saying no (Luka, 2026-10-09: no unsubscribe alerts in Slack): "
           "a hard no, nothing in Slack; replied_leads says intent hard no, Closed - said no",
           r9.get("action") == "hard_no" and r9.get("possible_opt_out") == "keyword" and slack9 == []
           and rep9.get("intent") == "hard no" and rep9.get("chase_status") == lead_lists.CLOSED_NO, failures)
    _check("every lead-lists log line is one fastreply JSON line",
           all(line.startswith("fastreply {") for line in logs), failures)
    return failures


def _call_prep_selftest() -> list[str]:
    """The call-prep block (call_prep.py, 2026-10-24): a sales-lane yes /
    later / question reply appends to the task `_engage` already made,
    never a second task; every other lane or intent is a no-op."""
    import contextlib
    import io

    from . import call_prep

    failures: list[str] = []
    now = datetime(2026, 10, 8, 7, 40, 0, tzinfo=timezone.utc)
    reply_at = now - timedelta(seconds=40)
    words = "Yes, I'm interested, let's talk."
    logs: list[str] = []

    class _FakeCallPrepAttio:
        def __init__(self, people: dict | None = None, tasks: dict | None = None) -> None:
            self.people = people or {}
            self.tasks = tasks or {}
            self.dry_run = False
            self.created: list[dict] = []
            self.deleted: list[str] = []
            self._next = 1

        def by_ids(self, obj, ids):
            return {i: self.people[i] for i in ids if i in self.people}

        def tasks_for(self, obj, record_id):
            return list(self.tasks.get(record_id, []))

        def create_task(self, content, *, linked_object, linked_record_id,
                        deadline_at=None, is_completed=False, assignees=None):
            tid = f"task-{self._next}"
            self._next += 1
            self.created.append({"content": content, "linked_record_id": linked_record_id})
            self.tasks.setdefault(linked_record_id, []).append(
                {"id": {"task_id": tid}, "content": content, "is_completed": is_completed})
            return tid

        def delete_task(self, task_id):
            self.deleted.append(task_id)
            return True

    def make(**cfg) -> tuple:
        cfg_obj = Config(bucket="b", prefix="dev/", channel="C-TEST", slack_token="xoxb-cp",
                         smartlead_key="sl-cp", openrouter_key="or-cp", autosend=True,
                         send_delay_seconds=180, max_auto_sends=2, assets={}, dev_fixtures=True,
                         context_dir=context_dir(), reply_cc="luka-cc@naironai.com", call_prep=True, **cfg)
        fakes, store = _Fakes(), MemoryStore()
        agent = Agent(cfg_obj, store, opener=fakes.opener, now=lambda: now, sleep=lambda s: None,
                      log=logs.append)
        attio = _FakeCallPrepAttio(people={"p-1": {"id": {"record_id": "p-1"}, "values": {
            "phone_numbers": [{"normalized_phone_number": "+15551234567"}]}}})
        agent.call_prep_attio = attio
        return agent, fakes, store, attio

    def event(mid: str, text: str = words, campaign_id: str = "4102459", person_id: str = "p-1") -> dict:
        return {"lead_email": "pat@slowlisting.com", "lead_name": "Pat Testcase", "person_id": person_id,
                "campaign_id": campaign_id, "company_name": "Slow Listing LLC", "reply_text": text,
                "reply_raw": f"<p>{text}</p>", "reply_time": _iso(reply_at),
                "reply_class": {"type": "interested", "confidence": 0.9},
                "smartlead": {"stats_id": "st-1", "message_id": mid, "lead_id": "4713616230",
                              "app_url": "https://app.smartlead.ai/app/master-inbox?x=1"},
                "is_positive": True, "is_auto_reply": False, "needs_reply": True}

    def history(mid: str, text: str = words) -> list[dict]:
        return [{"type": "SENT", "time": "2026-10-08T07:33:36.027Z", "stats_id": "st-1",
                 "message_id": "<s1@naironscale.com>", "subject": "quick one about the listing",
                 "email_body": "<p>Hi Pat...</p>"},
                {"type": "REPLY", "time": _iso(reply_at), "stats_id": "st-1", "message_id": mid,
                 "subject": "Re: quick one about the listing", "email_body": f"<div>{text}</div>"}]

    yes_out = {"intent": "yes", "auto_send_ok": True, "reason": "clear yes",
              "reply_text": "Great, let's set it up.", "follow_up_date": None,
              "offer_times": False, "booking": {"kind": "none"}}
    question_out = {**yes_out, "intent": "question", "auto_send_ok": False,
                    "reason": "asks about pricing", "reply_text": "Good question, let me check."}
    other_out = {**yes_out, "intent": "other", "auto_send_ok": False,
                "reason": "just acknowledging", "reply_text": "Sounds good."}

    global PHONE_FIND_TRIGGER
    prior_trigger = PHONE_FIND_TRIGGER
    kicked: list = []
    out = io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(out):
        a1, f1, s1, at1 = make()
        f1.history = history("<cp1@x>")
        f1.model_outputs = [yes_out]
        a1.handle_reply(event("<cp1@x>"))

        # podcast lane: gated off, never a task write
        a2, f2, s2, at2 = make()
        f2.history = history("<cp2@x>")
        f2.model_outputs = [{**yes_out, "intent": "later"}]
        a2.handle_reply(event("<cp2@x>", campaign_id="4102456"))

        # intent "other" on a sales lane: not gated-in, no write
        a3, f3, s3, at3 = make()
        f3.history = history("<cp3@x>", "ok thanks")
        f3.model_outputs = [other_out]
        a3.handle_reply(event("<cp3@x>", text="ok thanks"))

        # a pre-existing _engage task: appended (one new combined task,
        # the old one deleted), never a second live task
        a4, f4, s4, at4 = make()
        at4.tasks["p-1"] = [{"id": {"task_id": "task-engage-1"},
                            "content": "reply_received: Pat Testcase — review and reply",
                            "is_completed": False, "deadline_at": "2026-10-09T00:00:00Z"}]
        f4.history = history("<cp4@x>")
        f4.model_outputs = [question_out]
        a4.handle_reply(event("<cp4@x>"))

        # no phone on file: the block says so, and the trigger fires once
        a5, f5, s5, at5 = make()
        a5.call_prep_attio.people["p-1"] = {"id": {"record_id": "p-1"}, "values": {}}
        PHONE_FIND_TRIGGER = lambda rid, email, li, name: kicked.append((rid, email, li, name))  # noqa: E731
        f5.history = history("<cp5@x>")
        f5.model_outputs = [yes_out]
        a5.handle_reply(event("<cp5@x>"))
    PHONE_FIND_TRIGGER = prior_trigger

    print("call-prep block (call_prep.py, 2026-10-24)")
    _check("a sales yes, no prior task: one combined task created, nothing to delete, phone on file used",
           len(at1.created) == 1 and not at1.deleted
           and call_prep.MARKER in at1.created[0]["content"]
           and "+15551234567" in at1.created[0]["content"], failures)
    _check("podcast lane: gated off, no task write at all", at2.created == [] and at2.deleted == [],
           failures)
    _check("intent 'other': gated off (not yes/later/question)", at3.created == [] and at3.deleted == [],
           failures)
    _check("an existing _engage task: one combined task created AND the old one deleted, never two live",
           len(at4.created) == 1 and at4.deleted == ["task-engage-1"]
           and at4.created[0]["content"].startswith("reply_received: Pat Testcase"), failures)
    _check("no phone on file: the block says so, and the phone-find trigger fired once",
           at5.created and "check back shortly" in at5.created[0]["content"]
           and kicked == [("p-1", "pat@slowlisting.com", None, "Pat Testcase")], failures)
    _check("every call-prep log line is one fastreply JSON line",
           all(not line.startswith("fastreply call_prep") or line.startswith("fastreply {")
               for line in logs), failures)
    return failures


def chase_selftest() -> list[str]:
    """The chase on the agent (chase.py holds the pure checks): drafts only,
    the live checks before a draft, the reply and Send hooks, the dry run."""
    import contextlib
    import io

    failures: list[str] = []
    email = "lukaeric@naironapp.com"
    guest = "https://naironai.com/podcast/guest"
    faq = "https://naironai.com/faq"
    academy = "https://naironai.com/academy"
    logs: list[str] = []
    synced: list[dict] = []
    t0 = datetime(2026, 10, 9, 13, 0, tzinfo=timezone.utc)

    def make(*, bookings=None, unsubscribed=False, cal_key="cal-SECRET-key", store=None):
        cfg = Config(bucket="b", prefix="dev/", channel="C-TEST", slack_token="xoxb-chase-SECRET",
                     smartlead_key="sl-chase-SECRET", openrouter_key="or-chase-SECRET", autosend=True,
                     assets={"podcast_info_url": guest, "faq_url": faq, "academy_url": academy, "calendars": {
                         "podcast": {"user": "luka-eric-vuqogn", "event": "podcast-guest-call",
                                     "link": "https://cal.com/luka-eric-vuqogn/podcast-guest-call"}}},
                     dev_fixtures=True, context_dir=context_dir(), cal_api_key=cal_key)
        fakes, store = _Fakes(), store or MemoryStore()
        cal_gets: list[dict] = []

        def opener(request, timeout):
            url = request.full_url
            if url.startswith(chase_mod.CAL_BOOKINGS_URL) and request.get_method() == "GET":
                cal_gets.append({"url": url, "headers": {k.lower(): v for k, v in request.header_items()}})
                return 200, json.dumps({"status": "success", "data": bookings or []}).encode()
            if unsubscribed and urllib.parse.urlparse(url).path.endswith("/leads/"):
                return 200, json.dumps({"id": 4713616226, "is_unsubscribed": True}).encode()
            return fakes.opener(request, timeout)

        agent = Agent(cfg, store, opener=opener, now=lambda: t0, sleep=lambda s: None, log=logs.append)
        agent.chase_lead_sync = lambda state, email=None, extra=None: synced.append({"email": email, **extra})
        return agent, fakes, store, cal_gets

    def greg() -> dict:   # Greg Paielli's prod record, 2026-10-09 (answered Oct 8 by Send)
        return {"channel": "C-TEST", "thread_ts": "1700000000.000100", "campaign_id": "4102456",
                "campaign_name": "dev-fastreply/podcast/guest-invite", "lead_email": email,
                "lead_name": "Dana Podcast", "lead_id": "4713616226", "auto_sends": 0, "manual_sends": 1,
                "processed_message_ids": ["mid:r1@mail.com"], "opened_at": "2026-10-08T14:03:16.525Z",
                "open_drafts": [], "last_draft_at": "2026-10-08T14:55:34.925Z",
                "last_sent_at": "2026-10-08T15:02:59.935Z"}

    hist = [{"type": "SENT", "time": "2026-10-07T21:47:29.033Z", "stats_id": "st-1", "message_id": "<s1@x>",
             "subject": "guest on my podcast?", "email_body": "<p>Hi Dana, it's a new show...</p>"},
            {"type": "REPLY", "time": "2026-10-07T21:58:34.000Z", "stats_id": "st-1",
             "message_id": "<r1@mail.com>", "email_body": "<p>Sure, sounds interesting.</p>"},
            {"type": "SENT", "time": "2026-10-08T15:18:51.497+00:00", "stats_id": "st-1",
             "message_id": "<s2@x>", "email_body": "<p>Amazing, any of these times?</p>",
             "from": "l.eric@naironsystems.com", "to": email}]
    bump = {"reply_text": "Hi Dana, floating this back up in case it got buried.", "why": "a bump + guest page"}
    key = f"dev/reply-threads/{urllib.parse.quote(email, safe='')}.json"
    out = io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(out):
        # answered Thu Oct 8: not due that day nor Fri Oct 9; touch 1 (Sat Oct 10) is drafted Mon Oct 12
        a, f, s, cal_gets = make()
        f.history = list(hist)
        s.put(key, greg())
        a.now = lambda: datetime(2026, 10, 8, 16, 0, tzinfo=timezone.utc)
        r_early = a.chase(apply=True)
        a.now = lambda: t0
        r_fri = a.chase(apply=True)
        a.now = lambda: datetime(2026, 10, 12, 13, 0, tzinfo=timezone.utc)
        f.model_outputs = [bump]
        r_due = a.chase(apply=True)
        st_due = s.get(key) or {}
        posts_due = f.slack("chat.postMessage")
        models_due, sends_due = len(f.model_calls()), len(f.sends())
        draft_id = (r_due["threads"][0] if r_due["threads"] else {}).get("draft_id")
        draft = s.get(a.draft_key(draft_id or "x")) or {}
        body_due = (f.model_calls() or [{}])[0].get("body") or {}
        synced_due = list(synced)
        r_again = a.chase(apply=True)
        models_after_again = len(f.model_calls())
        # Luka taps Send on Mon Oct 12: touch 1 counted, touch 2 due 5 days after OUR ANSWER (Oct 13)
        click = a.handle_action({"action": "send", "draft_id": draft_id, "user_name": "luka"})
        touch_send = (f.sends() or [{}])[-1].get("body") or {}
        st_sent = s.get(key) or {}
        # dry, Oct 13: touch 2 would bring the academy (podcast may link it); nothing written, no model call
        a.now = lambda: datetime(2026, 10, 13, 13, 0, tzinfo=timezone.utc)
        before = json.dumps(s.data, sort_keys=True)
        r_dry2 = a.chase(apply=False)
        dry_untouched = before == json.dumps(s.data, sort_keys=True)
        models_after_dry = len(f.model_calls())
        # a reply resets it to touch 0 (the reply turn answers, a draft here)
        a.now = lambda: datetime(2026, 10, 14, 13, 0, tzinfo=timezone.utc)
        f.history = list(hist) + [{"type": "SENT", "time": "2026-10-12T13:00:00Z", "stats_id": "st-1",
                                   "message_id": "<s3@x>", "email_body": "<p>floating this back up</p>"},
                                  {"type": "REPLY", "time": "2026-10-14T12:59:00Z", "stats_id": "st-1",
                                   "message_id": "<r9@mail.com>", "email_body": "<p>What's the format?</p>"}]
        f.model_outputs = [{"intent": "question", "auto_send_ok": False, "reason": "asks the format",
                            "reply_text": "Good question, it's a 25 minute chat.", "follow_up_date": None,
                            "offer_times": False, "booking": {"kind": "none"}}]
        r_reply = a.handle_reply({
            "lead_email": email, "lead_name": "Dana Podcast", "campaign_id": "4102456",
            "campaign_name": "dev-fastreply/podcast/guest-invite", "reply_text": "What's the format?",
            "reply_raw": "<p>What's the format?</p>", "reply_time": "2026-10-14T12:59:00Z",
            "smartlead": {"stats_id": "st-1", "message_id": "<r9@mail.com>", "lead_id": "4713616226"},
            "reply_class": {"type": "question", "confidence": 0.9}, "is_positive": True, "is_question": True,
            "needs_reply": True, "is_auto_reply": False})
        st_reply = s.get(key) or {}
        # Luka sends that answer: it answers THEIR reply (r9), not our latest SENT (s3)
        sends_before_answer = len(f.sends())
        click_answer = a.handle_action({"action": "send", "draft_id": r_reply.get("draft_id"),
                                        "user_name": "luka"})
        answer_send = (f.sends()[sends_before_answer:] or [{}])[-1].get("body") or {}
        # Touch target fallback (2026-10-09): our latest SENT unusable or the
        # history unreadable at send time -> the draft's own target (their
        # REPLY), logged `touch_target_fallback`. REPLY_CC still first.
        fallback_cases = {}
        for case, history_rows, status in (
                ("no message id", list(hist[:2]) + [{**hist[2], "message_id": None}], 200),
                ("unreadable", list(hist), 500)):
            c, fc, sc, _ = make()
            c.config.reply_cc = "luka-cc@naironai.com"
            fc.history, fc.history_status = history_rows, status
            created = "2026-10-09T13:00:00Z"
            sc.put(key, {**greg(), "open_drafts": ["d-fb"], "last_draft_at": created})
            sc.put(c.draft_key("d-fb"), {
                "id": "d-fb", "status": "pending", "lead_email": email, "lead_name": "Dana Podcast",
                "campaign_id": "4102456", "channel": "C-TEST", "thread_ts": greg()["thread_ts"],
                "reply_text": "Hi Dana, floating this back up.", "intent": "chase touch 1",
                "target": {"stats_id": "st-1", "message_id": "<r1@mail.com>",
                           "time": "2026-10-07T21:58:34.000Z", "email_body": "<p>Sure, sounds interesting.</p>"},
                "cc_extra": ["bob@devco.com"], "followup": True, "chase_touch": 1, "created_at": created})
            c.now = lambda: datetime(2026, 10, 9, 15, 0, tzinfo=timezone.utc)
            logs_before = len(logs)
            res = c.handle_action({"action": "send", "draft_id": "d-fb", "user_name": "luka"})
            fallback_cases[case] = (res, (fc.sends() or [{}])[-1].get("body") or {},
                                    [l for l in logs[logs_before:] if '"touch_target_fallback"' in l])
        queued_target = touch_target(list(hist) + [{"type": "SENT", "time": None, "stats_id": "st-1",
                                                     "message_id": None, "email_body": "<p>queued</p>"}])
        # Bill Sisson (audit 2026-10-09): our ANSWER (not a chase touch) already
        # carried the podcast guest page; touch 1 on his date never sends it again
        bl, fbl, sbl, _ = make()
        fbl.history = list(hist[:2]) + [{**hist[2], "email_body":
                                         f'<p>Here it is: <a href="{guest}">{guest}</a></p>'}]
        sbl.put(key, {**greg(), "follow_up": {"date": "2026-11-02", "promised_at": "2026-10-08T15:02:59.935Z"}})
        bl.now = lambda: t0
        r_bill_dry = bl.chase(apply=False)
        r_bill_wait = bl.chase(apply=True)
        st_bill_wait = sbl.get(key) or {}
        bl.now = lambda: datetime(2026, 11, 2, 14, 0, tzinfo=timezone.utc)
        fbl.model_outputs = [{"reply_text": "Hi Dana, you said to try back this week, so here I am.",
                              "why": "their date"}]
        r_bill = bl.chase(apply=True)
        bill_draft = sbl.get(bl.draft_key((r_bill["threads"] or [{}])[0].get("draft_id") or "x")) or {}
        bill_user = (((fbl.model_calls() or [{}])[0].get("body") or {}).get("messages") or [{}, {}])[1] \
            .get("content", "")
        st_bill = sbl.get(key) or {}
        # Booked on Cal.com: no draft, Booked
        b, fb, sb, _ = make(bookings=[{"status": "accepted", "uid": "bk1", "start": "2026-10-14T13:00:00.000Z",
                                       "attendees": [{"email": email}]}])
        fb.history = list(hist)
        sb.put(key, greg())
        b.now = lambda: datetime(2026, 10, 12, 13, 0, tzinfo=timezone.utc)
        r_booked = b.chase(apply=True)
        # unsubscribed in Smartlead: Stopped
        u, fu, su, _ = make(unsubscribed=True)
        fu.history = list(hist)
        su.put(key, greg())
        u.now = lambda: datetime(2026, 10, 12, 13, 0, tzinfo=timezone.utc)
        r_unsub = u.chase(apply=True)
        # a newer reply the agent never handled: skipped, nothing drafted
        n, fn, sn, _ = make()
        fn.history = list(hist) + [{"type": "REPLY", "time": "2026-10-11T10:00:00Z", "stats_id": "st-1",
                                    "message_id": "<r8@mail.com>", "email_body": "<p>Sorry, busy</p>"}]
        sn.put(key, greg())
        n.now = lambda: datetime(2026, 10, 12, 13, 0, tzinfo=timezone.utc)
        r_new = n.chase(apply=True)
        new_alerts = [c["body"] for c in fn.slack("chat.postMessage") if "never got" in c["body"].get("text", "")]
        r_new_again = n.chase(apply=True)
        new_alerts_again = [c["body"] for c in fn.slack("chat.postMessage")
                            if "never got" in c["body"].get("text", "")]
        n_dry, fn_dry, sn_dry, _ = make()
        fn_dry.history = list(fn.history)
        sn_dry.put(key, greg())
        n_dry.now = n.now
        n_dry.chase(apply=False)
        # A touch carries no Attio ids (2026-10-19: all 4 prod touches offered ET; Brittany in MI got
        # 8:30am ET): the lead is found by email, read-only, and the times are in their zone (Chicago)
        chi_person = {"id": {"record_id": "p-chi"}, "values": {
            "company": [{"target_object": "companies", "target_record_id": "c-chi"}],
            "primary_location": [{"locality": "Chicago", "region": "IL", "country_code": "US"}]}}

        class ChiAttio:
            def __init__(self):
                self.lookups: list = []

            def resolve_by(self, obj, attribute, value):
                self.lookups.append((obj, attribute, value))
                return chi_person if (obj, value) == ("people", email) else None

            def by_ids(self, obj, ids):
                return {i: chi_person for i in ids if i == "p-chi"}

        chi_attio = ChiAttio()
        c, fc, sc, _ = make()
        c._attio_read_factory = lambda: chi_attio
        c.crm = lambda ev: attio_crm(ev, attio=chi_attio)
        fc.history = list(hist)
        sc.put(key, greg())
        c.now = lambda: datetime(2026, 10, 12, 13, 0, tzinfo=timezone.utc)
        fc.model_outputs = [dict(bump)]
        r_chi = c.chase(apply=True)
        chi_id = (r_chi["threads"][0] if r_chi["threads"] else {}).get("draft_id")
        chi_draft = sc.get(c.draft_key(chi_id or "x")) or {}
        # Cal.com refusing every check (a revoked key): skipped AND one top-level alert
        e, fe, se, _ = make()
        fe.history = list(hist)
        se.put(key, greg())
        e.now = lambda: datetime(2026, 10, 12, 13, 0, tzinfo=timezone.utc)
        e_base = e.http.opener

        def cal_down(request, timeout):
            if request.full_url.startswith(chase_mod.CAL_BOOKINGS_URL):
                return 401, b'{"status": "error"}'
            return e_base(request, timeout)

        e.http.opener = cal_down
        r_err = e.chase(apply=True)
        err_alerts = [c["body"] for c in fe.slack("chat.postMessage")
                      if c["body"].get("text", "").startswith("⚠️ Chase: couldn't check")]
        # touch 4: the stop line is added by code; once sent, Closed - no answer after 4
        q, fq, sq, _ = make(cal_key="")
        fq.history = list(hist)
        sent3 = [{"touch": i, "draft_id": f"d{i}", "drafted_at": d, "sent_at": d, "asset": None}
                 for i, d in ((1, "2026-10-10T14:00:00Z"), (2, "2026-10-15T14:00:00Z"), (3, "2026-10-20T14:00:00Z"))]
        sq.put(key, {**greg(), "chase_touches": sent3, "last_sent_at": "2026-10-20T14:00:00Z"})
        q.now = lambda: datetime(2026, 11, 9, 14, 0, tzinfo=timezone.utc)
        fq.model_outputs = [{"reply_text": "Hi Dana, I'll leave this here, all the best with the season.",
                             "why": "the last note"}]
        r_t4 = q.chase(apply=True)
        d4_id = (r_t4["threads"][0] if r_t4["threads"] else {}).get("draft_id")
        d4 = sq.get(q.draft_key(d4_id or "x")) or {}
        q.handle_action({"action": "send", "draft_id": d4_id, "user_name": "luka"})
        st_t4 = sq.get(key) or {}
        # their reply answered straight from Smartlead (not via Send): its SENT starts the cadence
        w, fw, sw, _ = make()
        fw.history = list(hist) + [{"type": "REPLY", "time": "2026-10-13T12:00:00Z", "stats_id": "st-1",
                                    "message_id": "<r7@mail.com>", "email_body": "<p>Which day?</p>"}]
        sw.put(key, {**greg(), "last_reply_at": "2026-10-13T12:00:05Z",
                     "processed_message_ids": ["mid:r1@mail.com", "mid:r7@mail.com"]})
        w.now = lambda: datetime(2026, 10, 13, 13, 0, tzinfo=timezone.utc)
        r_wait = w.chase(apply=False)
        fw.history.append({"type": "SENT", "time": "2026-10-14T15:00:00Z", "stats_id": "st-1",
                           "message_id": "<s7@x>", "email_body": "<p>Tuesday works</p>"})
        w.now = lambda: datetime(2026, 10, 16, 13, 0, tzinfo=timezone.utc)
        r_smartlead_answer = w.chase(apply=False)
        # the reply hook: an opt-out (the unsubscribe package's action), a "Stop"
        # Luka marked Not an opt-out, a pending card, a soft no and an auto-reply
        h, fh, sh, _ = make()
        sh.put(key, {**greg(), "chase_status": chase_mod.CHASING})
        h._chase_on_reply({"reply_text": "Stop"}, email, {"action": "unsubscribed"})
        st_stop = sh.get(key) or {}
        sh.put(key, {**greg(), "chase_status": chase_mod.CHASING})
        h._chase_on_reply({"reply_text": "Stop", "opt_out_cleared": True}, email,
                          {"action": "posted_in_thread", "intent": "other"})
        st_cleared = sh.get(key) or {}
        sh.put(key, {**greg(), "last_reply_at": "2026-10-09T12:00:00Z",
                     "unsub_confirm": {"kind": "unsub_confirm", "status": "pending"}})
        h._chase_on_reply({"reply_text": "remove me"}, email, {"action": "unsub_card"})
        st_card = sh.get(key) or {}
        sh.put(key, {**greg(), "opted_out": {"at": "2026-10-09T12:00:00Z"}})
        h.now = lambda: datetime(2026, 10, 12, 13, 0, tzinfo=timezone.utc)
        r_opted = h.chase(apply=True)
        add_opted = h.add_followup(email, "4102456", "2026-10-20", apply=True)
        turn_opted = h._chase_turn(sh.get(key) or {}, {"touch": 1})
        sh.put(key, greg())
        h._chase_on_reply({"reply_text": "Not now."}, email, {"action": "objection_opened"})
        st_soft = sh.get(key) or {}
        sh.put(key, greg())
        h._chase_on_reply({"reply_text": "x", "is_auto_reply": True}, email, {"action": "posted_auto_reply"})
        st_auto = sh.get(key) or {}
        # the dry CLI's read-only store (aws CLI): reads, and refuses any write
        class R:
            def __init__(self, rc, out="", err=""):
                self.returncode, self.stdout, self.stderr = rc, out, err

        def run(args):
            if args[1] == "s3api":
                return R(0, json.dumps([key] if "reply-threads" in args[args.index("--prefix") + 1] else []))
            if args[3] == f"s3://b/{key}":
                return R(0, json.dumps(greg()))
            return R(1, "", "An error occurred (404) when calling the HeadObject operation: Not Found")
        ro = chase_mod.AwsCliStore("b", run=run)
        d, fd, _, _ = make(store=ro)
        fd.history = list(hist)
        d.now = lambda: datetime(2026, 10, 12, 13, 0, tzinfo=timezone.utc)
        r_ro = d.chase(apply=False)
        try:
            ro.put(key, {})
            ro_put_refused = False
        except RuntimeError:
            ro_put_refused = True
        alias = a.followups(apply=False)

    print("chase on the agent (2026-10-09)")
    item_early = (r_early["threads"] or [{}])[0]
    _check("Greg on Oct 8 (answered that day): touch 1 due Sat Oct 10, so Mon Oct 12 (never the Friday before, "
           "audit 2026-10-09); not drafted on Oct 8 nor on Fri Oct 9",
           item_early.get("action") == "skip: not due" and item_early.get("due") == "2026-10-12"
           and item_early.get("touch") == 1 and "podcast guest page" in item_early.get("would", "")
           and (r_fri["threads"] or [{}])[0].get("action") == "skip: not due", failures)
    item_due = (r_due["threads"] or [{}])[0]
    _check("Mon Oct 12 (the workday after the Saturday due date): touch 1 drafted in the lead's thread, one "
           "model call, nothing sent",
           item_due.get("action") == "drafted" and models_due == 1 and sends_due == 0
           and len(posts_due) == 1 and posts_due[0]["body"].get("thread_ts") == "1700000000.000100",
           failures)
    _check("...a DRAFT with Send: gate 'chase touch 1: draft only' + follow-up draft only; header names the touch",
           draft.get("status") == "pending" and "chase touch 1: draft only" in draft.get("gate", [])
           and FOLLOWUP_DRAFT_REASON in draft.get("gate", []) and draft.get("chase_touch") == 1
           and "chase touch 1" in json.dumps(posts_due[0]["body"]["blocks"]), failures)
    _check("...touch 1 carries the podcast guest page (added by code when the model left it out), signed Luka",
           guest in draft.get("reply_text", "") and draft.get("reply_text", "").endswith("Best,\nLuka"),
           failures)
    sys_msg = ((body_due.get("messages") or [{}])[0].get("content") or "")
    user_msg = ((body_due.get("messages") or [{}, {}])[1].get("content") or "")
    _check("...the touch prompt: the chase instructions, the pack, 'CHASE TOUCH 1 OF 4', the thread",
           "lead has gone quiet" in sys_msg and "playbooks/podcast.md" in sys_msg
           and "CHASE TOUCH 1 OF 4" in user_msg and guest in user_msg and "Sure, sounds interesting" in user_msg
           and (body_due.get("response_format") or {}).get("json_schema", {}).get("name") == "chase_touch",
           failures)
    _check("...Cal.com checked first: GET /v2/bookings?attendeeEmail=<them>, Bearer key, version 2024-08-13",
           cal_gets and "attendeeEmail=lukaeric%40naironapp.com" in cal_gets[0]["url"]
           and cal_gets[0]["headers"].get("authorization") == "Bearer cal-SECRET-key"
           and cal_gets[0]["headers"].get("cal-api-version") == "2024-08-13", failures)
    _check("...the record: touch 0 sent, Chasing, next step 'Luka: Send touch 1', the touch kept with our "
           "answer; Attio synced (touch, chase status, last touch)",
           st_due.get("touch") == 0 and st_due.get("chase_status") == chase_mod.CHASING
           and st_due.get("chase_next_step") == "Luka: Send touch 1 (draft in Slack)"
           and st_due.get("chase_answer_at") == "2026-10-08T15:02:59.935Z"
           and [(t.get("touch"), t.get("answer_at")) for t in st_due.get("chase_touches") or []]
           == [(1, "2026-10-08T15:02:59.935Z")]
           and synced_due and synced_due[-1].get("email") == email
           and set(synced_due[-1]) == {"email", "touch", "chase_status", "last_touch_at"}, failures)
    _check("a second run the same day: 'skip: already drafted', no second draft",
           (r_again["threads"] or [{}])[0].get("action") == "skip: already drafted" and models_after_again == 1,
           failures)
    _check("Send on Mon Oct 12: touch 1 counted (touch 1, last_touch_at), touch 2 due Tue Oct 13 (5 days after "
           "OUR ANSWER, not after touch 1)",
           click.get("action") == "sent" and st_sent.get("touch") == 1 and st_sent.get("last_touch_at")
           and st_sent.get("chase_next_due") == "2026-10-13", failures)
    _check("...touch 1 goes on top of OUR latest SENT (Greg, 2026-10-09), read fresh at Send: its message id, "
           "time and stats id, not their REPLY the draft stored",
           touch_send.get("email_stats_id") == "st-1" and touch_send.get("reply_message_id") == "<s2@x>"
           and touch_send.get("reply_email_time") == "2026-10-08T15:18:51.497+00:00"
           and (draft.get("target") or {}).get("message_id") == "<r1@mail.com>", failures)
    touch_html = str(touch_send.get("email_body") or "")
    _check("...no reply_email_body (Smartlead would head its quote with the LEAD's name above our words); "
           "the body is the touch, then OUR quote: 'On Thu, Oct 8, 2026 at 11:18 AM EDT Luka Eric "
           "<l.eric@...> wrote:' over our previous email, exactly one quote, no lead header",
           "reply_email_body" not in touch_send
           and touch_html == text_to_html(draft.get("reply_text") or "") + (
               '<br><div class="gmail_quote"><div dir="ltr" class="gmail_attr">On Thu, Oct 8, 2026 at 11:18 AM '
               'EDT Luka Eric &lt;<a href="mailto:l.eric@naironsystems.com">l.eric@naironsystems.com</a>&gt; '
               f'wrote:<br></div><blockquote class="gmail_quote" style="{GMAIL_QUOTE_STYLE}">'
               '<p>Amazing, any of these times?</p></blockquote></div>')
           and touch_html.count('class="gmail_quote"><div') == 1 and touch_html.count(" wrote:") == 1
           and "Dana" not in touch_html.split("<blockquote")[0].split("<br><div")[-1], failures)
    _check("an answer to their reply still targets THEIR REPLY (r9), not our latest SENT (s3); Smartlead quotes "
           "it (reply_email_body), our body carries no quote of its own",
           click_answer.get("action") == "sent" and answer_send.get("reply_message_id") == "<r9@mail.com>"
           and answer_send.get("reply_email_time") == "2026-10-14T12:59:00Z"
           and answer_send.get("reply_email_body") == "<p>What's the format?</p>"
           and "gmail_quote" not in str(answer_send.get("email_body")), failures)
    for case, (res, body, fallback_logs) in fallback_cases.items():
        _check(f"touch target fallback ({case}): sent on the draft's own target (their REPLY, quoted by "
               "Smartlead as before), kind=touch_target_fallback logged, REPLY_CC first then the colleague",
               res.get("action") == "sent" and body.get("reply_message_id") == "<r1@mail.com>"
               and body.get("reply_email_time") == "2026-10-07T21:58:34.000Z"
               and body.get("reply_email_body") == "<p>Sure, sounds interesting.</p>"
               and "gmail_quote" not in str(body.get("email_body"))
               and body.get("email_stats_id") == "st-1"
               and body.get("cc") == "luka-cc@naironai.com,bob@devco.com" and len(fallback_logs) == 1,
               failures)
    item_bill = (r_bill_dry["threads"] or [{}])[0]
    _check("Bill (our answer already carried the podcast guest page): the dry listing on Oct 9 plans touch 1 on "
           "Nov 2 with the academy, never the guest page; the run keeps the links on the record and Attio's next "
           "step names the academy",
           item_bill.get("due") == "2026-11-02" and academy in item_bill.get("would", "")
           and guest not in item_bill.get("would", "")
           and (r_bill_wait["threads"] or [{}])[0].get("action") == "skip: not due"
           and st_bill_wait.get("sent_urls") == [guest]
           and st_bill_wait.get("chase_next_step") == "touch 1: a short bump + the academy + times to book", failures)
    _check("...Nov 2: touch 1 drafted with the academy (code adds it, the CHASE TOUCH section gives only it); the "
           "guest page is nowhere in the draft or the touch's record",
           (r_bill["threads"] or [{}])[0].get("action") == "drafted"
           and academy in bill_draft.get("reply_text", "") and guest not in bill_draft.get("reply_text", "")
           and "Code adds one line about the academy" in bill_user and academy not in bill_user.split("CHASE TOUCH")[-1]
           and [(t.get("touch"), t.get("asset_key"), t.get("asset")) for t in st_bill.get("chase_touches") or []]
           == [(1, "academy_url", academy)] and st_bill.get("sent_urls") == [guest], failures)
    bill_text = str(bill_draft.get("reply_text") or "")
    bill_tail = bill_text.split(chase_mod.ACADEMY_LINE, 1)[-1]
    bill_head = bill_text.split(chase_mod.ACADEMY_LINE, 1)[0]
    _check("Luka 2026-10-13 (Clint, Greg): touch 1 = the model's lines, then the times block (his booking link + "
           "'send me your calendar link'), then the academy in his words with the link below, then Best, Luka",
           chase_mod.ACADEMY_LINE in bill_text and cal_mod.HOSPITABLE_LINE in bill_head
           and "cal.com/" in bill_head and academy not in bill_head
           and bill_tail.strip() == f"{academy}\n\nBest,\nLuka"
           and "here are the free lessons" not in bill_text, failures)
    _check("a touch for a Chicago lead (no Attio ids on the touch): found by email in Attio, read-only; the "
           "times offered in their zone (America/Chicago, never the ET fallback), kept on the draft so Send's "
           "refresh uses the same zone",
           bool(chi_id) and (chi_draft.get("offered") or {}).get("lead_tz") == "America/Chicago"
           and bool((chi_draft.get("offered") or {}).get("days"))
           and chi_attio.lookups == [("people", "email_addresses", email)], failures)
    _check("touch_target: our latest SENT queued (time null) -> no target, the reason says queued",
           queued_target[0] is None and "queued" in queued_target[1]
           and touch_target([])[0] is None and touch_target(hist)[0] == {
               "stats_id": "st-1", "message_id": "<s2@x>", "time": "2026-10-08T15:18:51.497+00:00",
               "email_body": "<p>Amazing, any of these times?</p>", "ours": True,
               "from": "l.eric@naironsystems.com", "from_name": ""}, failures)
    nested = ('<p>Bumping this.</p><br><div class="gmail_quote"><div dir="ltr" class="gmail_attr">On Thu, Oct 8, '
              '2026 at 11:18 AM EDT Luka Eric wrote:<br></div><blockquote class="gmail_quote">'
              '<p>Amazing</p></blockquote></div>')
    winter = our_quote({"time": "2026-12-01T19:05:00Z", "email_body": nested, "from": "a@x.com",
                        "from_name": "Luka E"})
    _check("our_quote: a quote nested in our previous email is kept as is (touch 2 over touch 1); the SENT's "
           "from_name wins over 'Luka Eric'; EST in winter; no address -> 'Luka Eric wrote:'",
           winter.endswith(f'style="{GMAIL_QUOTE_STYLE}">{nested}</blockquote></div>')
           and "On Tue, Dec 1, 2026 at 2:05 PM EST Luka E &lt;" in winter
           and 'Luka Eric wrote:<br></div><blockquote class="gmail_quote" style'
           in our_quote({"time": "2026-10-08T15:18:51Z", "email_body": "<p>x</p>"}), failures)
    item_dry2 = (r_dry2["threads"] or [{}])[0]
    _check("dry run on Oct 13: 'would draft' touch 2 with the academy (podcast's own link, never the sales FAQ); "
           "no model call, nothing written",
           item_dry2.get("action") == "would draft" and item_dry2.get("touch") == 2
           and academy in item_dry2.get("would", "") and faq not in item_dry2.get("would", "")
           and dry_untouched and models_after_dry == models_after_again, failures)
    _check("a reply resets it: touch 0, Waiting on our answer (the reply turn drafted the answer)",
           r_reply.get("decision") == "draft" and st_reply.get("touch") == 0
           and st_reply.get("chase_status") == chase_mod.WAITING_ANSWER, failures)
    _check("booked on Cal.com: no draft, no model call, Booked kept on the record",
           (r_booked["threads"] or [{}])[0].get("action", "").startswith("no chase: booked on Cal.com")
           and fb.model_calls() == [] and (sb.get(key) or {}).get("chase_status") == chase_mod.BOOKED, failures)
    _check("unsubscribed in Smartlead: Stopped, nothing drafted",
           (r_unsub["threads"] or [{}])[0].get("action") == "no chase: unsubscribed in Smartlead"
           and fu.model_calls() == [] and (su.get(key) or {}).get("chase_status") == chase_mod.STOPPED, failures)
    _check("a newer REPLY the agent never handled: skipped, nothing drafted",
           (r_new["threads"] or [{}])[0].get("action", "").startswith("skip: they replied since")
           and fn.model_calls() == [], failures)
    _check("...and surfaced (review 2026-10-09): ONE ⚠️ in the lead's thread 'Smartlead shows a reply from Dana "
           "Podcast ... that fast reply never got', not again on the next run; a dry run posts nothing",
           len(new_alerts) == 1 and new_alerts[0].get("thread_ts") == greg()["thread_ts"]
           and "Dana Podcast" in new_alerts[0]["text"] and len(new_alerts_again) == 1
           and (r_new["threads"] or [{}])[0].get("alerted") is True
           and (r_new_again["threads"] or [{}])[0].get("alerted") is False
           and fn_dry.slack("chat.postMessage") == [], failures)
    _check("a Cal.com check that fails (401): the touch is skipped and ONE top-level '⚠️ Chase: couldn't check' "
           "line names the lead",
           (r_err["threads"] or [{}])[0].get("action", "").startswith("skip: couldn't check Cal.com")
           and len(err_alerts) == 1 and not err_alerts[0].get("thread_ts")
           and "Dana Podcast" in err_alerts[0]["text"] and fe.model_calls() == [], failures)
    _check("touch 4 ends 'Either way, I'll stop emailing.' (added by code), no link; no Cal key -> noted",
           d4.get("reply_text", "").endswith(chase_mod.STOP_LINE + "\n\nBest,\nLuka")
           and "http" not in d4.get("reply_text", "")
           and "Cal.com not checked (no CAL_API_KEY)" in d4.get("gate", []), failures)
    _check("touch 4 sent, no reply: Closed - no answer after 4, nothing more due, the parent ⚪ (tab 13)",
           st_t4.get("chase_status") == chase_mod.NO_ANSWER and st_t4.get("touch") == 4
           and st_t4.get("chase_next_due") is None and status_reaction(st_t4) == REACTION_ARCHIVED
           and st_t4.get("reaction") == REACTION_ARCHIVED, failures)
    _check("their reply unanswered: Waiting on our answer; answered from Smartlead on Oct 14: touch 1 due Oct 16",
           (r_wait["threads"] or [{}])[0].get("status") == chase_mod.WAITING_ANSWER
           and (r_wait["threads"] or [{}])[0].get("action") == "skip: they wrote since"
           and (r_smartlead_answer["threads"] or [{}])[0].get("action") == "would draft"
           and (r_smartlead_answer["threads"] or [{}])[0].get("due") == "2026-10-16", failures)
    _check("the reply hook: opted out -> Stopped (why: unsubscribed); a soft no -> Closed - said no; an "
           "auto-reply changes nothing",
           st_stop.get("chase_status") == chase_mod.STOPPED and "unsubscribed" in st_stop.get("chase_reason", "")
           and st_soft.get("chase_status") == chase_mod.SAID_NO and "chase_status" not in st_auto, failures)
    _check("...'Stop' that Luka marked Not an opt-out chases again; a pending Unsubscribe? card: Waiting on "
           "our answer, nothing due",
           st_cleared.get("chase_status") == chase_mod.CHASING
           and st_card.get("chase_status") == chase_mod.WAITING_ANSWER and not st_card.get("chase_next_due"),
           failures)
    _check("opted out (reply_agent.is_opted_out): the run never checks or drafts, add-followup refuses, a "
           "direct touch refuses",
           (r_opted["threads"] or [{}])[0].get("action") == "no chase: opted out" and fh.model_calls() == []
           and add_opted.get("ok") is False and turn_opted.get("action") == "skip: opted out", failures)
    ro_item = (r_ro["threads"] or [{}])[0]
    _check("the dry CLI store (aws CLI): reads threads, 'would draft', refuses any write",
           ro_item.get("action") == "would draft" and ro_put_refused and ro.get("dev/missing.json") is None,
           failures)
    _check("followups (the EventBridge kind) is the chase", alias.get("action") == "chase", failures)
    printed = out.getvalue() + "\n".join(logs)
    _check("no key in any log line (Cal.com, Slack, Smartlead, OpenRouter)",
           not any(k in printed for k in ("cal-SECRET-key", "xoxb-chase-SECRET", "sl-chase-SECRET",
                                         "or-chase-SECRET")), failures)
    return failures


# The first 8 prod replies (the "Replies" tab, Oct 6-7) and the category
# Luka gave each (2026-10-08): (email, the campaign on the tab, category id).
CATEGORY_BACKFILL = (
    ("gpaielli@paiellirealty.com", "podcast/Leasing/L4/C-suite/11-250/guest-invite", 1),
    ("cthomas@porticopm.com", "mentorship/Leasing/L4/C-suite/11-250/advice", 1),
    ("shareec@pmcpropertygroup.com", "sales/Leasing/L1/Agent/11-250/intro", 7),
    ("jonathan.denton@tamresidential.com", "podcast/Leasing/L4/C-suite/11-250/guest-invite", 7),
    ("awilson@stellarmanagement.com", "content/Leasing/L2/Manager/11-250/advice", 7),
    ("adicamillo@baymgmtgroup.com", "sales/Leasing/L2/Manager/11-250/slow-listing", 7),
    ("jlongwill@burkelycommunities.com", "sales/Leasing/L3/Head/11-250/slow-listing", 6),
    ("kathleentandy@associated-management.com", "content/Leasing/L4/C-suite/11-250/advice", 6),
)


def cmd_backfill_categories(args) -> int:
    """Prepared, NOT run (Luka's final push). Dry: one GET per lead, prints
    the campaign, the category there now and what would happen. --apply:
    one async invoke of the reply-agent Lambda per lead (kind "category"),
    so the write and the "ours" record live with the agent's own state."""
    import subprocess
    import tempfile
    sl = Smartlead(Http(_default_opener), os.environ.get("SMARTLEAD_API_KEY", ""))
    events = []
    for email, campaign, wanted in CATEGORY_BACKFILL:
        data = sl._call("GET", "/leads/", params={"email": email})
        rows = [r for r in (data.get("lead_campaign_data") or [] if isinstance(data, dict) else [])
                if isinstance(r, dict)]
        row = next((r for r in rows if str(r.get("campaign_name") or "").strip() == campaign), None)
        if not row:
            print(f"{email}: not in {campaign}, skipped")
            continue
        now_set = row.get("lead_category_id")
        plan = ("already set" if now_set == wanted else "write" if now_set is None
                else f"kept ({SMARTLEAD_CATEGORIES.get(now_set, now_set)} set by someone else)")
        print(f"{email}: campaign {row['campaign_id']} · now {SMARTLEAD_CATEGORIES.get(now_set, now_set)}"
              f" -> {SMARTLEAD_CATEGORIES[wanted]} · {plan}")
        if plan == "write":
            events.append({"lead_email": email, "campaign_id": str(row["campaign_id"]),
                           "category_id": wanted})
    print(f"{len(events)} to write" + ("" if args.apply else " (dry run: nothing invoked)"))
    if not args.apply:
        return 0
    for ev in events:
        with tempfile.NamedTemporaryFile("w", suffix=".json", delete=False) as f:
            json.dump({"kind": "category", "event": ev}, f)
        subprocess.run(["aws", "lambda", "invoke", "--function-name", args.function,
                        "--invocation-type", "Event", "--cli-binary-format", "raw-in-base64-out",
                        "--payload", f"file://{f.name}", os.devnull], check=True)
        os.unlink(f.name)
    return 0


def replay_event(sl: "Smartlead", lead: str, campaign_id: str, *, objection: bool = False) -> dict:
    """The hand-off event for a lead's latest REPLY in a campaign, rebuilt
    from Smartlead (the shape `events.reply_handoff_event` sends), marked
    `replay` + `force_draft`: the agent drafts it, never sends it."""
    data = sl._call("GET", "/leads/", params={"email": lead})
    if not isinstance(data, dict) or not data.get("id"):
        raise ReplyAgentError(f"{lead} is not a Smartlead lead")
    lead_id = str(data["id"])
    history = sl.history(campaign_id, lead_id)
    replies = [h for h in history if str(h.get("type") or "").upper() == "REPLY"]
    if not replies:
        raise ReplyAgentError(f"no REPLY from {lead} in campaign {campaign_id}")
    reply = max(replies, key=lambda h: str(h.get("time") or ""))
    name = " ".join(str(data.get(k) or "").strip() for k in ("first_name", "last_name")).strip()
    raw = str(reply.get("email_body") or "")
    return {"lead_email": lead.strip().lower(), "lead_name": name or lead,
            "company_name": data.get("company_name"), "campaign_id": str(campaign_id),
            "campaign_name": sl.campaign_name(campaign_id), "reply_raw": raw[:20000],
            "reply_text": html_to_text(raw), "reply_time": reply.get("time"),
            "smartlead": {"lead_id": lead_id, "message_id": reply.get("message_id"),
                          "stats_id": reply.get("stats_id")},
            "reply_class": None, "is_positive": not objection, "is_auto_reply": False,
            "needs_reply": not objection, "replay": True, "force_draft": True}


def cmd_replay(args) -> int:
    """Dry: prints what the agent would get (ids, campaign, reply time).
    --apply: one async invoke of the agent Lambda (kind "reply"). Always a
    draft (`force_draft`). No `--campaign`: the campaign of their newest
    REPLY. A lead magnet yes the agent missed is registered from the
    original reply time (F16.19), its reply still a draft."""
    import subprocess
    import tempfile
    if not args.draft_only:
        print("refused: replay is draft-only, pass --draft-only")
        return 2
    sl = Smartlead(Http(_default_opener), os.environ.get("SMARTLEAD_API_KEY", ""))
    campaign = args.campaign or latest_reply_campaign(sl, args.lead)
    ev = replay_event(sl, args.lead, campaign, objection=args.objection)
    if args.redraft:
        return _cmd_redraft(args, ev)
    print(f"{ev['lead_email']}: campaign {ev['campaign_id']} ({ev['campaign_name']}), reply "
          f"{ev['reply_time']}, message {ev['smartlead']['message_id']}"
          + (" [objection path]" if args.objection else "")
          + (" [lead magnet: a yes registers from the reply time]" if is_magnet_campaign(ev["campaign_name"])
             else "") + " -> "
          + (f"invoke {args.function} (draft only)" if args.apply else
             f"would invoke {args.function} (draft only; dry run)"))
    if not args.apply:
        return 0
    with tempfile.NamedTemporaryFile("w", suffix=".json", delete=False) as f:
        json.dump({"kind": "reply", "event": ev}, f)
    subprocess.run(["aws", "lambda", "invoke", "--function-name", args.function,
                    "--invocation-type", "Event", "--cli-binary-format", "raw-in-base64-out",
                    "--payload", f"file://{f.name}", os.devnull], check=True)
    os.unlink(f.name)
    return 0


def _cmd_redraft(args, ev: dict) -> int:
    """`replay --redraft [--objection]`: one synchronous invoke of the agent
    Lambda (kind "redraft", the event flagged `redraft`). Dry: the agent reads
    the thread and says what it would do, no model call. --apply: the model
    call again (an objection thread: the objection call; any other thread:
    the normal reply turn for their latest reply) and a new DRAFT in the same
    thread (the old one is deleted by the one-open-draft rule). Never sends."""
    mode = "objection redraft" if args.objection else "redraft"
    print(f"{ev['lead_email']}: campaign {ev['campaign_id']} ({ev['campaign_name']}), reply "
          f"{ev['reply_time']}, message {ev['smartlead']['message_id']} [{mode}] -> "
          + (f"invoke {args.function}" if args.apply else f"invoke {args.function} read-only (dry run)"))
    # The model call takes up to 150 s; one attempt only (no CLI retry = no second redraft).
    # Kind "redraft", not "reply": a Lambda without this code answers "unknown
    # kind" instead of reading the event as a second no (which closes the thread).
    r = _invoke(args.function, {"kind": "redraft", "event": {**ev, "redraft": True,
                                                            "redraft_objection": bool(args.objection),
                                                            "redraft_apply": bool(args.apply)}},
                read_timeout=330)
    action = r.get("action")
    if not r.get("ok"):
        print(f"refused: {r.get('error') or action or r}")
        return 1
    old = f"old draft {r.get('old_draft')} ({r.get('old_type')}" + (
        f": {r['old_reason']})" if r.get("old_reason") else ")")
    if action == "redraft_dry":
        print(f"would redraft: {old} in {r.get('thread')} -> one model call, a new DRAFT in "
              "the same thread, the old draft deleted; no sheet row (Notes: redrafted). Dry run: "
              "nothing changed")
    elif action == "redrafted":
        print(f"redrafted: new draft {r.get('draft_id')} ({r.get('objection') or r.get('intent')}"
              + (f": {r['objection_reason']}" if r.get("objection_reason") else "")
              + (f", follow up {r['follow_up_date']}" if r.get("follow_up_date") else "")
              + f") in {r.get('thread')}, {old} superseded\ngate: {'; '.join(r.get('gate') or [])}\n"
              f"---\n{r.get('text')}\n---")
    elif action == "redraft_skipped":
        print(f"the model now reads it as {r.get('objection')}: nothing posted, nothing changed ({old} kept)")
    elif action == "duplicate":
        print("already redrafted this minute: nothing done")
    else:
        print(f"{action}: {r}")
    return 0


def _invoke(function: str, payload: dict, read_timeout: int | None = None) -> dict:
    """One synchronous invoke of the agent Lambda (ops CLIs only).
    `read_timeout`: for a call that waits on the model (one attempt, no retry)."""
    import subprocess
    import tempfile
    extra, env = [], None
    if read_timeout:
        extra = ["--cli-read-timeout", str(read_timeout)]
        env = {**os.environ, "AWS_MAX_ATTEMPTS": "1", "AWS_RETRY_MODE": "standard"}
    with tempfile.TemporaryDirectory() as tmp:
        src, out = os.path.join(tmp, "in.json"), os.path.join(tmp, "out.json")
        with open(src, "w") as f:
            json.dump(payload, f)
        subprocess.run(["aws", "lambda", "invoke", "--function-name", function,
                        "--cli-binary-format", "raw-in-base64-out", "--payload", f"file://{src}", out]
                       + extra, check=True, stdout=subprocess.DEVNULL, env=env)
        with open(out) as f:
            return json.load(f)


def _agent_function(env: str) -> str:
    return "gtm-reply-agent" if env == "prod" else "gtm-reply-agent-dev"


def cmd_rebuild_parents(args) -> int:
    """Redraw recent alert parents with their reply cut to their words."""
    r = _invoke(_agent_function(args.env), {"kind": "rebuild_parents", "apply": bool(args.apply),
                                            "days": int(args.days)})
    for t in r.get("threads") or []:
        print(f"{t.get('lead')}: {t.get('action')}" + (f" (footer: {t['footer']})" if t.get("footer") else ""))
    print(f"{_agent_function(args.env)}: last {r.get('days')} days, "
          + (f"{r.get('changed')} parent(s) updated" if args.apply
             else f"{r.get('would_change')} would change (dry run, nothing updated)"))
    return 0 if r.get("ok") else 1


def cmd_reactions(args) -> int:
    """The status reaction on every thread and referral parent (backfill)."""
    r = _invoke(_agent_function(args.env), {"kind": "reactions", "apply": bool(args.apply)})
    for t in r.get("targets") or []:
        shown = REACTION_EMOJI.get(t.get("reaction"), "-")
        print(f"{t.get('kind')} {t.get('lead')}: {shown} {t.get('reaction') or ''} -> {t.get('action')}"
              + (f" (ts {t['ts']})" if t.get("ts") else ""))
    print(f"{_agent_function(args.env)}: "
          + (f"{r.get('set')} set, {r.get('failed')} failed" if args.apply
             else f"{r.get('would_set')} would be set (dry run, nothing changed)"))
    return 0 if r.get("ok") and not r.get("failed") else 1


def format_edits(edits: list[dict]) -> str:
    """One block per edit: who, when, which draft, the lines removed (-)
    and added (+)."""
    out = []
    for e in edits:
        head = (f"{str(e.get('at') or '')[:16]} · {e.get('by')} · {e.get('lead_name') or e.get('lead_email')} · "
                f"{e.get('lane') or '-'} · {e.get('intent') or ''}")
        lines = [head] + [f"  - {x}" for x in e.get("removed") or []] + [f"  + {x}" for x in e.get("added") or []]
        if e.get("problems"):
            lines.append(f"  ! {'; '.join(e['problems'])}")
        out.append("\n".join(lines))
    return "\n\n".join(out) if out else "no edits saved yet"


def cmd_edits(args) -> int:
    """Luka's saved Slack draft edits (Edit button, 2026-10-13), read in bulk."""
    r = _invoke(_agent_function(args.env), {"kind": "edits", "days": args.days})
    if not r.get("ok"):
        print(f"failed: {r.get('error') or r}")
        return 1
    print(json.dumps(r["edits"], indent=2) if args.json else format_edits(r["edits"]))
    return 0


def cmd_objection_stats(args) -> int:
    r = _invoke(_agent_function(args.env), {"kind": "objection_stats"})
    rate = r.get("rate")
    print(f"objections: drafted {r.get('drafted')}, sent {r.get('sent')}, re-engaged "
          f"{r.get('re_engaged')}, closed after a second no {r.get('closed')}; re-engagement rate "
          + (f"{rate:.0%}" if isinstance(rate, (int, float)) else "n/a (none sent yet)") + " (goal 25%)")
    return 0 if r.get("ok") else 1


def cmd_health(args) -> int:
    """Read-only: the last fastreply log, open drafts, errors in the last 24 h."""
    r = _invoke(_agent_function(args.env), {"kind": "health"})
    print(f"{_agent_function(args.env)} health\n{format_health(r)}")
    return 0 if r.get("ok") else 1


def cmd_add_followup(args) -> int:
    r = _invoke(args.function, {"kind": "add_followup", "lead": args.lead, "campaign_id": str(args.campaign),
                                "date": args.date, "apply": bool(args.apply)})
    if not r.get("ok"):
        print(f"refused: {r.get('error') or r}")
        return 1
    print(f"{r.get('lead')}: follow-up {r.get('date')} on the {r.get('thread')} thread "
          f"({r.get('campaign_name')})" + (f", replaces {r['replaces']}" if r.get("replaces") else "")
          + (" -> saved" if args.apply else " -> dry run, nothing saved"))
    return 0


def cmd_followups(args) -> int:
    r = _invoke(_agent_function(args.env), {"kind": "followups", "apply": bool(args.apply)})
    for t in r.get("threads") or []:
        print(f"{t.get('lead')}: follow up {t.get('date')} -> {t.get('action')}")
    print(f"{_agent_function(args.env)} (today {r.get('today')}): "
          + ("applied" if args.apply else "dry run, nothing drafted"))
    return 0 if r.get("ok") else 1


def cmd_digest(args) -> int:
    """The morning digest now (EventBridge runs it daily 07:00 UTC)."""
    r = _invoke(_agent_function(args.env), {"kind": "digest", "apply": bool(args.apply)})
    for i in r.get("items") or []:
        print(f"{i.get('name')}" + (f" ({i['company']})" if i.get("company") else "")
              + f" · {i.get('type')} · waiting {i.get('waiting')}" + (f" · {i['link']}" if i.get("link") else ""))
    if not r.get("ok"):
        print(f"failed: {r.get('error') or r}")
        return 1
    print(f"{_agent_function(args.env)}: " + (
        "nothing waiting, nothing posted" if not r.get("count")
        else f"posted '{r.get('header')}' {r.get('link') or ''}" if r.get("posted")
        else f"'{r.get('header')}' (dry run, nothing posted)"))
    return 0


def print_chase(r: dict, env: str) -> None:
    """The chase listing: every thread, its touch, its next due date, what it
    would draft (or did), then the no-thread leads that are never chased."""
    print(f"chase · {env} · today {r.get('today')} (ET) · "
          + ("applied" if r.get("apply") else "dry run: nothing drafted, nothing written"))
    for t in r.get("threads") or []:
        nxt = (f"touch {t['touch']} due {t['due']}" if t.get("touch") else "no touch")
        print(f"- {t.get('name') or t.get('lead')} <{t.get('lead')}> · {t.get('lane') or '?'} · "
              f"{t.get('status')} · touches sent {t.get('touches_sent', 0)} · next: {nxt}\n"
              f"    {t.get('action')}" + (f" · {t['why']}" if t.get("why") else ""))
        if t.get("would"):
            print(f"    {'drafted' if t.get('action') == 'drafted' else 'would draft'}: {t['would']}"
                  + (f" · Cal.com {t['cal']}" if t.get("cal") else ""))
        if t.get("error"):
            print(f"    error: {t['error']}")
    for t in r.get("no_thread") or []:
        print(f"- {t.get('lead')} · {t.get('status', '')} · {t.get('action')}")


def cmd_chase(args) -> int:
    """Dry (default) runs HERE, read-only: the thread records through the aws
    CLI, Smartlead and Cal.com GETs for a touch that is due; no model call,
    no Slack, no write (the store refuses writes). `--as-of YYYY-MM-DD`
    plans as of that day, 13:00 UTC (dry only). `--apply`: one sync invoke
    of the agent Lambda (kind "chase"), which drafts the due touches."""
    if args.apply:
        if args.as_of:
            print("refused: --as-of is for dry runs only")
            return 2
        r = _invoke(_agent_function(args.env), {"kind": "chase", "apply": True}, read_timeout=330)
    else:
        cfg = Config.from_env()
        cfg.prefix = "prod/" if args.env == "prod" else "dev/"
        cfg.bucket = os.environ.get("INGEST_BUCKET") or chase_mod.DEFAULT_BUCKET
        agent = Agent(cfg, chase_mod.AwsCliStore(cfg.bucket), log=lambda line: None)
        if args.as_of:
            moment = datetime.fromisoformat(args.as_of).replace(hour=13, tzinfo=timezone.utc)
            agent.now = lambda: moment
        r = agent.chase(apply=False, include_no_thread=True)
    print_chase(r, args.env)
    return 0 if r.get("ok") else 1


def _block_texts(message: dict) -> list[str]:
    """A Slack message's visible text, block by block: headers, sections and
    context lines (never a fields grid); the fallback text when it has none."""
    out = []
    for b in message.get("blocks") or []:
        if not isinstance(b, dict):
            continue
        if b.get("type") in ("header", "section") and isinstance(b.get("text"), dict):
            out.append(str(b["text"].get("text") or ""))
        elif b.get("type") == "context":
            out += [str(e.get("text") or "") for e in b.get("elements") or [] if isinstance(e, dict)]
    return [t for t in out if t.strip()] or [str(message.get("text") or "")]


def slack_buttons(message: dict) -> list[str]:
    return [str(((e.get("text") or {}).get("text")) or e.get("action_id") or "button")
            for b in message.get("blocks") or [] if isinstance(b, dict) and b.get("type") == "actions"
            for e in b.get("elements") or [] if isinstance(e, dict)]


def slack_kind(message: dict) -> str:
    """What a message in a lead's thread is: the parent card, a draft card
    (Send / Book it), the scheduled or sent notice, their reply, a warning,
    a replaced draft, or other."""
    ts, parent = str(message.get("ts") or ""), str(message.get("thread_ts") or "")
    if not parent or parent == ts:
        return "parent"
    ids = {e.get("action_id") for b in message.get("blocks") or [] if isinstance(b, dict)
           for e in b.get("elements") or [] if isinstance(e, dict)}
    text = " ".join(_block_texts(message))
    if ids & {SEND_ACTION_ID, BOOK_ACTION_ID}:
        return "draft"
    if text.startswith("✅ Scheduled"):
        return "scheduled"
    if text.startswith("✅ Sent"):
        return "sent"
    if " replied:*" in text.split("\n", 1)[0]:
        return "their_reply"
    if "Replaced" in text or "Already replaced" in text or "Not sent:" in text:
        return "replaced"
    if text.startswith(("⚠", "❌")):
        return "warning"
    return "other"


def thread_line(message: dict) -> str:
    """`ts · thread_ts · kind · first 120 chars · buttons` (F19.4)."""
    text = re.sub(r"\s+", " ", " ".join(_block_texts(message))).strip()[:120]
    return (f"{message.get('ts')} · {message.get('thread_ts') or '-'} · {slack_kind(message)} · {text} · "
            f"{'/'.join(slack_buttons(message)) or '-'}")


def cmd_thread(args) -> int:
    """Read-only (F19): a lead's Slack thread, one line per message, the
    parent card first (its ts from the S3 thread state, then
    conversations.replies with the bot token). `--top-level-since <ms>`: the
    bot's top-level posts in the alerts channel since then, `ts · kind ·
    lead` (a parent card is matched to its thread state)."""
    cfg = Config.from_env()
    cfg.prefix = "prod/" if args.env == "prod" else "dev/"
    cfg.bucket = os.environ.get("INGEST_BUCKET") or chase_mod.DEFAULT_BUCKET
    if not cfg.slack_token:
        print("refused: SLACK_BOT_TOKEN is not set (set -a && . ./.env && set +a)")
        return 2
    if not (args.lead or args.top_level_since):
        print("refused: pass --lead E and/or --top-level-since <ms>")
        return 2
    agent = Agent(cfg, chase_mod.AwsCliStore(cfg.bucket), log=lambda line: None)
    if args.lead:
        lines = thread_lines(agent, args.lead)
        if lines is None:
            print(f"{args.lead.strip().lower()}: no Slack thread in {cfg.prefix}reply-threads/")
            return 1
        print("\n".join(lines))
    if args.top_level_since:
        print("\n".join(top_level_lines(agent, int(args.top_level_since))))
    return 0


def thread_lines(agent: "Agent", lead: str) -> list[str] | None:
    """`thread_line` for every message in the lead's thread, oldest (the
    parent card) first; None when the lead has no thread."""
    state = agent.store.get(agent.thread_key(str(lead).strip().lower())) or {}
    if not (state.get("channel") and state.get("thread_ts")):
        return None
    messages = sorted(agent.slack.replies(state["channel"], state["thread_ts"]),
                      key=lambda m: float(m.get("ts") or 0))
    return [thread_line(m) for m in messages]


def top_level_lines(agent: "Agent", since_ms: int) -> list[str]:
    """The bot's top-level posts in the alerts channel since `since_ms`:
    `ts · kind · lead`, a parent card matched to its thread state."""
    top = [m for m in agent.slack.history(agent.config.channel, since_ms / 1000)
           if not m.get("thread_ts") or m.get("thread_ts") == m.get("ts")]
    by_ts = {str(st.get("thread_ts")): email for email, st in agent._all_threads().items()} if top else {}
    lines = [f"top-level posts since {since_ms}: {len(top)}"]
    for m in sorted(top, key=lambda m: float(m.get("ts") or 0)):
        lead = by_ts.get(str(m.get("ts")))
        kind = "parent" if lead else (re.sub(r"\s+", " ", _block_texts(m)[0]).strip()[:40] or "other")
        lines.append(f"{m.get('ts')} · {kind} · {lead or '-'}")
    return lines


def latest_reply_campaign(sl: "Smartlead", lead: str) -> str:
    """The campaign holding the lead's newest REPLY (a replay names none)."""
    data = sl._call("GET", "/leads/", params={"email": lead})
    if not isinstance(data, dict) or not data.get("id"):
        raise ReplyAgentError(f"{lead} is not a Smartlead lead")
    best, when = "", ""
    for row in data.get("lead_campaign_data") or []:
        cid = str((row or {}).get("campaign_id") or "")
        if not cid:
            continue
        times = [str(h.get("time") or "") for h in sl.history(cid, str(data["id"]))
                 if str(h.get("type") or "").upper() == "REPLY"]
        if times and max(times) > when:
            best, when = cid, max(times)
    if not best:
        raise ReplyAgentError(f"no REPLY from {lead} in any of its campaigns")
    return best


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--selftest", action="store_true", help="fakes only, no network")
    sub = parser.add_subparsers(dest="cmd")
    b = sub.add_parser("backfill-categories",
                       help="the 8 Oct 6-7 prod replies' Smartlead categories (dry unless --apply)")
    b.add_argument("--function", default="gtm-reply-agent")
    b.add_argument("--apply", action="store_true")
    r = sub.add_parser("replay", help="answer a past reply as a DRAFT in Slack (dry unless --apply)")
    r.add_argument("--lead", required=True)
    r.add_argument("--campaign", help="default: the campaign of their newest REPLY")
    r.add_argument("--draft-only", action="store_true", help="required: a replay is always a draft")
    r.add_argument("--objection", action="store_true",
                   help="a no: route it through the objection path (soft no / objection -> "
                        "compact thread + draft; hard no -> nothing)")
    r.add_argument("--redraft", action="store_true",
                   help="a NEW draft for a thread whose open draft was never sent, under the current "
                        "rules, for their latest reply (same Slack thread, old draft deleted); with "
                        "--objection, an objection thread's draft")
    r.add_argument("--function", default="gtm-reply-agent")
    r.add_argument("--apply", action="store_true")
    rp = sub.add_parser("rebuild-parents", help="cut signatures from recent alert parents (dry unless --apply)")
    rp.add_argument("--env", choices=("dev", "prod"), required=True)
    rp.add_argument("--days", type=int, default=7)
    rp.add_argument("--apply", action="store_true")
    rx = sub.add_parser("reactions", help="status reactions on every parent: done / pending / archived "
                                          "(dry unless --apply)")
    rx.add_argument("--env", choices=("dev", "prod"), required=True)
    rx.add_argument("--apply", action="store_true")
    ed = sub.add_parser("edits", help="Luka's saved Slack draft edits: what he removed and added (read-only)")
    ed.add_argument("--env", choices=("dev", "prod"), required=True)
    ed.add_argument("--days", type=int, default=30)
    ed.add_argument("--json", action="store_true", help="the full records (before / after)")
    o = sub.add_parser("objection-stats", help="objection replies: drafted / sent / re-engaged / rate")
    o.add_argument("--env", choices=("dev", "prod"), required=True)
    hl = sub.add_parser("health", help="last fastreply log, open drafts, errors in 24 h (read-only)")
    hl.add_argument("--env", choices=("dev", "prod"), required=True)
    af = sub.add_parser("add-followup", help="register a follow-up promise (dry unless --apply)")
    af.add_argument("--lead", required=True)
    af.add_argument("--campaign", required=True)
    af.add_argument("--date", required=True, help="YYYY-MM-DD, the day the draft should appear")
    af.add_argument("--function", default="gtm-reply-agent")
    af.add_argument("--apply", action="store_true")
    fu = sub.add_parser("followups", help="draft due follow-ups now (dry unless --apply)")
    fu.add_argument("--env", choices=("dev", "prod"), required=True)
    fu.add_argument("--apply", action="store_true")
    dg = sub.add_parser("digest", help="the morning digest of drafts waiting on Luka (dry unless --apply)")
    dg.add_argument("--env", choices=("dev", "prod"), required=True)
    dg.add_argument("--apply", action="store_true")
    ch = sub.add_parser("chase", help="every thread's chase: touch, next due date, what it would draft "
                                      "(dry and local unless --apply)")
    ch.add_argument("--env", choices=("dev", "prod"), required=True)
    ch.add_argument("--apply", action="store_true", help="invoke the agent Lambda: draft the due touches")
    ch.add_argument("--as-of", help="YYYY-MM-DD: plan as of that day (dry only)")
    th = sub.add_parser("thread", help="a lead's Slack thread, one line per message (read-only)")
    th.add_argument("--env", choices=("dev", "prod"), required=True)
    th.add_argument("--lead", help="the lead's email")
    th.add_argument("--top-level-since", help="epoch ms: the bot's top-level posts in #alerts since then")
    args = parser.parse_args(argv)
    if args.selftest:
        return 0 if not (selftest() + _lead_lists_selftest() + _call_prep_selftest()) else 1
    if args.cmd == "chase":
        return cmd_chase(args)
    if args.cmd == "thread":
        return cmd_thread(args)
    if args.cmd == "objection-stats":
        return cmd_objection_stats(args)
    if args.cmd == "edits":
        return cmd_edits(args)
    if args.cmd == "health":
        return cmd_health(args)
    if args.cmd == "rebuild-parents":
        return cmd_rebuild_parents(args)
    if args.cmd == "reactions":
        return cmd_reactions(args)
    if args.cmd == "followups":
        return cmd_followups(args)
    if args.cmd == "digest":
        return cmd_digest(args)
    if args.cmd == "add-followup":
        return cmd_add_followup(args)
    if args.cmd == "backfill-categories":
        return cmd_backfill_categories(args)
    if args.cmd == "replay":
        return cmd_replay(args)
    parser.print_help()
    return 1


if __name__ == "__main__":
    sys.exit(main())
