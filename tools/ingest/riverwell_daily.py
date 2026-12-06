"""Riverwell daily GTM report (Mahan, 2026-12-05).

One Slack checklist per US day in #daily-gtm-report, posted after the seller
sending window closes (08:00 to 18:00 America/Chicago). In prod EventBridge
`gtm-ingest-riverwell-daily` invokes gtm-ingest at 00:30 UTC with
{"kind": "riverwell_daily", "apply": true}: 18:30 Chicago in winter, 19:30 in
summer, 04:30 Dubai.

Sections: SELLERS (riverwell/sellers plus riverwell/sellers-second, the
second contacts; paused leads never count as waiting, and follow-ups parked on
the Microsoft mailboxes are shown apart), BUYERS (riverwell/buyers email, plus
LinkedIn, which is buyers only for now), NEEDS ATTENTION (every 🟡 and 🔴
again, with its owner). Calls, pipeline and the Saturday items belong to the
weekly report, never here.

Read-only everywhere except the one Slack post, and that only with --apply.
Targets, limits and owners come from the "Report settings" tab of the
Riverwell sell-side sheet when it can be read (column A setting, column B
value); anything missing or unreadable falls back to DEFAULTS. So a target
changes in the sheet, without a deploy.

    python3 -m tools.ingest.riverwell_daily                     # print the latest finished US day
    python3 -m tools.ingest.riverwell_daily --date 2026-12-05   # print that US day
    python3 -m tools.ingest.riverwell_daily --apply             # ... and post it to the channel
    python3 -m tools.ingest.riverwell_daily settings-tab [--apply]   # create the settings tab

Env: SMARTLEAD_API_KEY, RIVERWELL_SLACK_BOT_TOKEN, RIVERWELL_SLACK_REPORT_CHANNEL,
ENGINE_URL + ENGINE_FACADE_KEY (LinkedIn), GSHEETS_CLIENT_ID / _SECRET /
_REFRESH_TOKEN (settings tab; locally read from ~/.config like deploy.sh).
Standard library only, so it ships in the gtm-ingest zip as `ingest.riverwell_daily`.
Never prints a key, a token or a Smartlead mailbox object (they carry passwords).
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import time as _time
import urllib.error
import urllib.parse
import urllib.request
from datetime import date, datetime, time, timedelta, timezone
from typing import Callable

SMARTLEAD = "https://server.smartlead.ai/api/v1"
SLACK_POST = "https://slack.com/api/chat.postMessage"
SHEETS_API = "https://sheets.googleapis.com/v4/spreadsheets/"
GOOGLE_TOKEN_URL = "https://oauth2.googleapis.com/token"
SETTINGS_SHEET = "1YV4A6QoPDkMNDP6qeIdMiZg1OFOAi1cMIlIQOn1srg4"   # Riverwell sell-side sheet
SETTINGS_TAB = "Report settings"
POSITIVE = {"Interested", "Meeting Request", "Information Request"}
# Not a person answering (Mahan 2026-12-06: "replies have to be real"): counted
# apart and never in the reply number.
AUTO_REPLY = {"Out Of Office", "Sender Originated Bounce"}

# setting -> (default, what it means). The settings tab is written from this.
DEFAULTS: dict[str, tuple[str, str]] = {
    "seller_campaign_id": ("4439097", "Smartlead riverwell/sellers"),
    "seller_second_campaign_id": ("4771450", "Smartlead riverwell/sellers-second (second contacts), counted "
                                  "with sellers. none = no second campaign"),
    "buyer_campaign_id": ("4439088", "Smartlead riverwell/buyers"),
    "seller_capacity": ("auto", "Sends a day. auto = the daily limits of the campaign's connected mailboxes"),
    "sending_ok_pct": ("98", "Sellers sent at least this % of capacity = 🟢"),
    "sending_warn_pct": ("90", "Below this % = 🔴 (between the two = 🟡)"),
    "seller_first_emails_per_day": ("290", "Average first emails a day, used for days of leads left"),
    "seller_min_days_queued": ("3", "Fewer days of seller leads queued than this = 🟡"),
    "seller_followup_max_day": ("7", "A follow-up still waiting past this day after the first email = 🔴"),
    # Mahan 2026-12-06: the follow-ups whose first email came from the Microsoft
    # mailboxes taken off riverwell/sellers on 25 Nov (18:55 UTC) wait until those
    # mailboxes are back. Every waiting lead first emailed before this time is one.
    "seller_parked_before": ("2026-11-25T19:00:00Z", "Follow-ups whose first email went out before this time "
                             "wait for the Microsoft mailboxes (off since 25 Nov): shown as parked, not 🔴. "
                             "none = off"),
    # The send check (riverwell_send_check.py, Mahan 2026-12-06: 40/40/20).
    "main_share_pct": ("40", "Send check: main contacts' share of capacity, % (follow-ups go first, "
                       "second contacts fill the rest)"),
    "main_share_max_pct": ("50", "Send check: main contacts never above this % of capacity"),
    "second_wait_days": ("4", "Send check: a second contact waits this many days after the main's follow-up"),
    "extra_contact_gap_days": ("7", "Send check: days between two extra contacts at one company"),
    "bounce_limit_pct": ("2", "Bounces above this % of the day's sends = 🟡"),
    "buyer_min_new_per_day": ("15", "New buyers emailed a day, at least"),
    "owner_seller_sending": ("Claude Code", "Owner: seller sending and Smartlead"),
    "owner_seller_leads": ("Claude Code", "Owner: seller lead pulls and loads"),
    "owner_seller_replies": ("Grok Bot", "Owner: seller replies"),
    "owner_buyer_leads": ("Grok Bot", "Owner: buyer lead pulls and loads"),
    "owner_buyer_replies": ("Grok Bot", "Owner: buyer replies"),
    "owner_mailboxes": ("Claude Code", "Owner: mailbox health"),
    "owner_linkedin": ("Claude Code", "Owner: LinkedIn engine"),
}

Getter = Callable[[str, dict], object]   # (url, headers) -> parsed JSON


class SourceError(Exception):
    """A source could not be read. The text never carries a URL or a key."""


def http_get_json(url: str, headers: dict) -> object:
    last = None
    for attempt in range(3):
        try:
            req = urllib.request.Request(url, headers={"accept": "application/json", **headers})
            with urllib.request.urlopen(req, timeout=60) as r:
                return json.loads(r.read() or b"null")
        except urllib.error.HTTPError as e:
            if e.code < 500 and e.code != 429:
                raise SourceError(f"HTTP {e.code}") from None
            last = f"HTTP {e.code}"
        except (urllib.error.URLError, TimeoutError, OSError, ValueError) as e:
            last = type(e).__name__
        _time.sleep(2 * (attempt + 1))
    raise SourceError(f"unreachable ({last})")


# ── the US day ───────────────────────────────────────────────────────────────
def _nth_sunday(year: int, month: int, n: int) -> date:
    d = date(year, month, 1)
    d += timedelta(days=(6 - d.weekday()) % 7)
    return d + timedelta(weeks=n - 1)


def chicago_offset(utc: datetime) -> timedelta:
    """US Central: UTC-5 from the 2nd Sunday of March 02:00 to the 1st Sunday
    of November 02:00 local, UTC-6 otherwise. No tz database needed."""
    y = utc.year
    start = datetime.combine(_nth_sunday(y, 3, 2), time(8), tzinfo=timezone.utc)
    end = datetime.combine(_nth_sunday(y, 11, 1), time(7), tzinfo=timezone.utc)
    return timedelta(hours=-5) if start <= utc < end else timedelta(hours=-6)


def chicago_now(now: datetime) -> datetime:
    return (now + chicago_offset(now)).replace(tzinfo=None)


def default_day(now: datetime) -> date:
    """The latest US day whose sending window (to 18:00 Chicago) has closed."""
    local = chicago_now(now)
    return local.date() if local.hour >= 18 else local.date() - timedelta(days=1)


def day_window(day: date) -> tuple[datetime, datetime]:
    """[00:00, 24:00) Chicago on `day`, in UTC."""
    def at(d: date) -> datetime:
        naive = datetime.combine(d, time(0), tzinfo=timezone.utc)
        return naive - chicago_offset(naive + timedelta(hours=8))
    return at(day), at(day + timedelta(days=1))


def iso(t: datetime) -> str:
    return t.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.000Z")


def parse_ts(s: str | None) -> datetime | None:
    if not s:
        return None
    try:
        return datetime.fromisoformat(str(s).replace("Z", "+00:00"))
    except ValueError:
        return None


# ── sources ──────────────────────────────────────────────────────────────────
class Smartlead:
    def __init__(self, key: str, get: Getter = http_get_json) -> None:
        self.key, self.get = key, get

    def _get(self, path: str, **params) -> object:
        query = urllib.parse.urlencode({**params, "api_key": self.key})
        try:
            return self.get(f"{SMARTLEAD}{path}?{query}", {})
        except SourceError as e:
            raise SourceError(f"Smartlead {path.split('?')[0]}: {e}") from None

    def stats(self, cid: str, **params) -> list[dict]:
        rows, offset = [], 0
        while True:
            d = self._get(f"/campaigns/{cid}/statistics", limit=1000, offset=offset, **params) or {}
            page = d.get("data") or []
            rows += page
            offset += 1000
            if not page or offset >= int(d.get("total_stats") or 0):
                return rows

    def analytics(self, cid: str) -> dict:
        return self._get(f"/campaigns/{cid}/analytics") or {}

    def accounts(self, cid: str) -> list[dict]:
        return self._get(f"/campaigns/{cid}/email-accounts") or []

    def sequences(self, cid: str) -> list[dict]:
        return self._get(f"/campaigns/{cid}/sequences") or []

    def lead_emails(self, cid: str, status: str) -> set[str]:
        """Every lead in the campaign with this status (PAUSED, ...). 100 a page is Smartlead's limit."""
        out, offset = set(), 0
        while True:
            d = self._get(f"/campaigns/{cid}/leads", status=status, limit=100, offset=offset) or {}
            page = d.get("data") or []
            out |= {((r.get("lead") or {}).get("email") or "").lower() for r in page} - {""}
            offset += 100
            if not page or offset >= int(d.get("total_leads") or 0):
                return out

    def leads_created_after(self, cid: str, t: datetime) -> int:
        d = self._get(f"/campaigns/{cid}/leads", limit=1, offset=0, created_at_gt=iso(t)) or {}
        return int(d.get("total_leads") or 0)


def step_delays(sequences: list[dict]) -> dict[int, int]:
    """seq_number -> days after the previous step."""
    return {int(s.get("seq_number") or 0): int((s.get("seq_delay_details") or {}).get("delay_in_days") or 0)
            for s in sequences}


def followups_waiting(recent: list[dict], stopped: set[str], delays: dict[int, int],
                      day: date) -> list[dict]:
    """Leads whose next step was due on or before `day` but has not gone out.
    `recent`: statistics rows for the last few weeks. `stopped`: leads that
    replied or are paused. A lead that replied, bounced, unsubscribed or is
    paused does not send, so it never waits."""
    by_lead: dict[str, list[dict]] = {}
    for r in recent:
        if r.get("sent_time"):
            by_lead.setdefault((r.get("lead_email") or "").lower(), []).append(r)
    last_step = max(delays) if delays else 1
    waiting = []
    for lead, rows in by_lead.items():
        if not lead or lead in stopped or any(r.get("is_bounced") or r.get("is_unsubscribed") for r in rows):
            continue
        rows.sort(key=lambda r: int(r.get("sequence_number") or 0))
        last = rows[-1]
        n = int(last.get("sequence_number") or 0)
        if n >= last_step or n + 1 not in delays:
            continue
        first = next((r for r in rows if int(r.get("sequence_number") or 0) == 1), None)
        sent = parse_ts(last["sent_time"])
        due = (sent + chicago_offset(sent)).date() + timedelta(days=delays[n + 1])
        if due <= day:
            first_t = parse_ts(first["sent_time"]) if first else None
            first_day = (first_t + chicago_offset(first_t)).date() if first_t else None
            waiting.append({"lead": lead, "next_step": n + 1, "due": due, "first_sent": first_t,
                            "day_since_first": (day - first_day).days if first_day else None})
    return waiting


def parse_cutoff(value: str) -> datetime | None:
    """A settings time ("2026-11-25T19:00:00Z"); none, blank or junk = no cutoff."""
    return parse_ts(value) if value and value.strip().lower() not in ("none", "off", "-") else None


def mailbox_stats(accounts: list[dict]) -> dict:
    """Counts only: never keeps a mailbox object (they carry passwords)."""
    connected = [a for a in accounts if a.get("is_smtp_success") and a.get("is_imap_success")]
    return {
        "mailboxes": len(accounts),
        "kinds": dict(sorted(_kinds(accounts).items())),
        "connected": len(connected),
        "down": sorted(a.get("from_email") or "?" for a in accounts if a not in connected),
        "capacity": sum(int(a.get("message_per_day") or 0) for a in connected),
    }


def campaign_day(sl: Smartlead, cid: str, day: date, parked_before: datetime | None = None) -> dict:
    start, end = day_window(day)
    since = start - timedelta(days=21)
    if parked_before and parked_before - timedelta(days=1) < since:
        since = parked_before - timedelta(days=1)    # keep the parked ones in sight
    # Smartlead's sent_time filter is loose at the end (it reaches into the next
    # day), so every row is checked against the exact window here.
    def within(r: dict) -> bool:
        t = parse_ts(r.get("sent_time"))
        return bool(t) and start <= t < end
    today = [r for r in sl.stats(cid, sent_time_start_date=iso(start), sent_time_end_date=iso(end)) if within(r)]
    recent = [r for r in sl.stats(cid, sent_time_start_date=iso(since), sent_time_end_date=iso(end))
              if (parse_ts(r.get("sent_time")) or end) < end]
    replied_rows = sl.stats(cid, email_status="replied")
    replied = {(r.get("lead_email") or "").lower() for r in replied_rows}
    replies_today = []
    for r in replied_rows:
        t = parse_ts(r.get("reply_time"))
        if t and start <= t < end:
            replies_today.append(r.get("lead_category") or "")
    waiting = followups_waiting(recent, replied | sl.lead_emails(cid, "PAUSED"),
                                step_delays(sl.sequences(cid)), day)
    def is_parked(w: dict) -> bool:
        return bool(parked_before and w["first_sent"] and w["first_sent"] < parked_before)
    analytics = sl.analytics(cid)
    loaded = sl.leads_created_after(cid, start) - sl.leads_created_after(cid, end)
    return {
        "sent": len(today),
        "first": sum(1 for r in today if int(r.get("sequence_number") or 0) == 1),
        "followups": sum(1 for r in today if int(r.get("sequence_number") or 0) > 1),
        "bounced": sum(1 for r in today if r.get("is_bounced")),
        "waiting": [w for w in waiting if not is_parked(w)],
        "parked": [w for w in waiting if is_parked(w)],
        "replies": sum(1 for c in replies_today if c not in AUTO_REPLY),
        "positive": sum(1 for c in replies_today if c in POSITIVE),
        "uncategorised": sum(1 for c in replies_today if not c),
        "auto_replies": sum(1 for c in replies_today if c in AUTO_REPLY),
        **mailbox_stats(sl.accounts(cid)),
        "queued": int((analytics.get("campaign_lead_stats") or {}).get("notStarted") or 0),
        "loaded": max(loaded, 0),
    }


def linkedin_day(url: str, key: str, day: date, get: Getter = http_get_json) -> dict:
    """The engine's daily roll-up (its day is the UTC date)."""
    try:
        body = get(f"{url.rstrip('/')}/report/daily?date={day.isoformat()}", {"x-engine-key": key}) or {}
    except SourceError as e:
        raise SourceError(f"LinkedIn engine: {e}") from None
    report = body.get("report") if isinstance(body.get("report"), dict) else body
    seats = report.get("seats") or []
    running = [s for s in seats if (s.get("health") or {}).get("unipileStatus") == "running"
               and not (s.get("health") or {}).get("paused")
               and (s.get("health") or {}).get("governState", "active") == "active"]
    return {
        "seats": len(seats),
        "running": len(running),
        "invitations": sum(int(s.get("invitationsSent") or 0) for s in seats),
        "messages": sum(int((s.get("enrollments") or {}).get("sent") or 0) for s in seats),
        "late": sum(int((s.get("enrollments") or {}).get("late") or 0) for s in seats),
        "not_running": sorted(s.get("label") or s.get("seatId") or "?" for s in seats if s not in running),
    }


# ── settings ─────────────────────────────────────────────────────────────────
def google_oauth_from_env() -> tuple[str, str, str]:
    cid, secret, refresh = (os.environ.get("GSHEETS_CLIENT_ID", ""), os.environ.get("GSHEETS_CLIENT_SECRET", ""),
                            os.environ.get("GSHEETS_REFRESH_TOKEN", ""))
    if cid and secret and refresh:
        return cid, secret, refresh
    try:   # local runs: the same two files deploy.sh reads, never printed
        client = json.load(open(os.path.expanduser("~/.config/gsheets-oauth.json")))
        client = client.get("installed") or client.get("web") or {}
        token = json.load(open(os.path.expanduser("~/.config/gcp/crm-bot-token.json")))
        return client.get("client_id", ""), client.get("client_secret", ""), token.get("refresh_token", "")
    except (OSError, ValueError):
        return "", "", ""


def google_token() -> str:
    cid, secret, refresh = google_oauth_from_env()
    if not (cid and secret and refresh):
        raise SourceError("no Google OAuth values")
    form = urllib.parse.urlencode({"grant_type": "refresh_token", "client_id": cid,
                                   "client_secret": secret, "refresh_token": refresh}).encode()
    req = urllib.request.Request(GOOGLE_TOKEN_URL, data=form, method="POST",
                                 headers={"Content-Type": "application/x-www-form-urlencoded"})
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            return json.loads(r.read())["access_token"]
    except Exception as e:
        raise SourceError(f"Google token: {type(e).__name__}") from None


def parse_settings(values: list[list[str]]) -> dict[str, str]:
    out = {k: v for k, (v, _) in DEFAULTS.items()}
    for row in values or []:
        if len(row) >= 2 and str(row[0]).strip() in DEFAULTS and str(row[1]).strip():
            out[str(row[0]).strip()] = str(row[1]).strip()
    return out


def load_settings(get: Getter = http_get_json) -> tuple[dict[str, str], str]:
    try:
        rng = urllib.parse.quote(f"'{SETTINGS_TAB}'!A1:B200", safe="")
        body = get(f"{SHEETS_API}{SETTINGS_SHEET}/values/{rng}", {"Authorization": f"Bearer {google_token()}"})
        return parse_settings((body or {}).get("values") or []), "the Report settings tab"
    except SourceError as e:
        return parse_settings([]), f"defaults (settings tab unreadable: {e})"


def num(settings: dict[str, str], key: str) -> float:
    try:
        return float(settings[key])
    except (KeyError, ValueError):
        return float(DEFAULTS[key][0]) if DEFAULTS[key][0] != "auto" else 0.0


# ── the message ──────────────────────────────────────────────────────────────
def pct(a: int, b: int) -> float:
    return 100.0 * a / b if b else 0.0


SUMMED = ("sent", "followups", "bounced", "replies", "positive", "uncategorised", "auto_replies")


def seller_day(sl: Smartlead, settings: dict[str, str], day: date) -> dict:
    """riverwell/sellers plus the second-contacts campaign, as one seller picture.
    Both draw on the same mailboxes, so mailboxes and capacity count each once.
    `first` and `queued` stay the main campaign's (new companies); the second
    campaign's are `second_first`, `second_queued`, `second_loaded`."""
    parked_before = parse_cutoff(settings.get("seller_parked_before", ""))
    main = campaign_day(sl, settings["seller_campaign_id"], day, parked_before)
    second_id = (settings.get("seller_second_campaign_id") or "").strip()
    if not second_id or second_id.lower() in ("none", "off", "-") or second_id == settings["seller_campaign_id"]:
        return main
    sec = campaign_day(sl, second_id, day, parked_before)
    out = {**main, **{k: main[k] + sec[k] for k in SUMMED},
           "waiting": main["waiting"] + sec["waiting"], "parked": main["parked"] + sec["parked"],
           "second_first": sec["first"], "second_queued": sec["queued"], "second_loaded": sec["loaded"]}
    by_id: dict[str, dict] = {}
    for cid in (settings["seller_campaign_id"], second_id):
        for a in sl.accounts(cid):
            by_id.setdefault(str(a.get("id") or a.get("from_email") or len(by_id)), a)
    out.update(mailbox_stats(list(by_id.values())))
    return out


def build_message(day: date, sellers: dict | Exception, buyers: dict | Exception,
                  linkedin: dict | Exception | None, settings: dict[str, str], settings_source: str) -> str:
    s = settings
    todo: list[str] = []
    out = [f"*Riverwell GTM daily: {day.strftime('%a')} {day.day} {day.strftime('%b')} (US day)*", "", "*SELLERS*", ""]

    if isinstance(sellers, Exception):
        out.append(f"🔴 Smartlead could not be read: {sellers}")
        todo.append(f"Seller numbers missing: Smartlead could not be read ({s['owner_seller_sending']})")
    else:
        c = sellers
        cap = int(s["seller_capacity"]) if s["seller_capacity"].isdigit() else c["capacity"]
        p = pct(c["sent"], cap)
        icon = "🟢" if p >= num(s, "sending_ok_pct") else ("🟡" if p >= num(s, "sending_warn_pct") else "🔴")
        second = f", {c['second_first']} second contacts" if "second_first" in c else ""
        out.append(f"{icon} Sending: {c['sent']} of {cap} ({p:.0f}%), {c['first']} first emails, "
                   f"{c['followups']} follow-ups{second}")
        if icon != "🟢":
            todo.append(f"Sellers sent {c['sent']} of {cap}: find out why ({s['owner_seller_sending']})")

        w = c["waiting"]
        limit = int(num(s, "seller_followup_max_day"))
        if not w:
            out.append("🟢 Follow-ups: every due one sent")
        else:
            late = [x for x in w if (x["day_since_first"] or 0) > limit]
            oldest = max((x["day_since_first"] or 0) for x in w)
            if late:
                out.append(f"🔴 Follow-ups: {len(w)} due but not sent: {len(w) - len(late)} within day {limit}, "
                           f"{len(late)} past it (oldest day {oldest})")
                todo.append(f"{len(late)} seller follow-ups past day {limit} (oldest day {oldest}): "
                            f"their first email's mailbox may be off the campaign ({s['owner_seller_sending']})")
            else:
                out.append(f"🟡 Follow-ups: {plural(len(w), 'follow-up')} rolled to tomorrow, "
                           f"oldest day {oldest} (limit day {limit})")

        if c.get("parked"):
            since = parse_cutoff(s.get("seller_parked_before", ""))
            when = f" (off since {since.day} {since.strftime('%b')})" if since else ""
            out.append(f"🟡 Parked: {plural(len(c['parked']), 'follow-up')} wait for the Microsoft mailboxes"
                       f"{when}, and go out when those are back on")

        out.append(mailbox_line(c, "Seller", s, todo))

        days = c["queued"] / max(num(s, "seller_first_emails_per_day"), 1)
        need = num(s, "seller_min_days_queued")
        icon = "🟢" if days >= need else ("🟡" if days >= 1 else "🔴")
        second = (f"; second contacts: {c['second_queued']:,} queued, {c['second_loaded']:,} loaded today"
                  if "second_queued" in c else "")
        out.append(f"{icon} Leads: {c['queued']:,} queued = {days:.1f} days at "
                   f"~{num(s, 'seller_first_emails_per_day'):.0f} a day, {c['loaded']:,} loaded today{second}")
        if icon != "🟢":
            todo.append(f"Load seller leads before 18:00 Dubai: {days:.1f} days left ({s['owner_seller_leads']})")

        out.append(replies_line(c))

    out += ["", "*BUYERS*", ""]
    if isinstance(buyers, Exception):
        out.append(f"🔴 Smartlead could not be read: {buyers}")
        todo.append(f"Buyer numbers missing: Smartlead could not be read ({s['owner_buyer_leads']})")
    else:
        b = buyers
        target = int(num(s, "buyer_min_new_per_day"))
        icon = "🟢" if b["first"] >= target else ("🟡" if b["queued"] else "🔴")
        out.append(f"{icon} New buyers: {b['first']} of {target} emailed, {b['queued']:,} queued, "
                   f"{b['loaded']:,} loaded today")
        if icon != "🟢":
            todo.append(f"Load buyers: {b['first']} of {target} emailed, {b['queued']} queued "
                        f"({s['owner_buyer_leads']})")
        icon = "🟡" if b["waiting"] else "🟢"
        extra = f", {plural(len(b['waiting']), 'follow-up')} due but not sent yet" if b["waiting"] else ""
        out.append(f"{icon} Email: {b['sent']} sent ({b['first']} first, {b['followups']} follow-ups){extra}")
    out.append(linkedin_line(linkedin, s, todo))
    if not isinstance(buyers, Exception):
        out.append(replies_line(buyers))
        out.append(mailbox_line(buyers, "Buyer", s, todo))

    out += ["", "*NEEDS ATTENTION*", ""]   # a blank line under each heading (Mahan)
    out += [f"- {t}" for t in todo] or ["🟢 Nothing."]
    out += ["", f"_Targets and owners from {settings_source}. Replies are shown for information until "
                f"we know whether Grok Bot sets the category in Smartlead._"]
    return "\n".join(tidy(line) for line in out)


CIRCLES = ("🟢", "🟡", "🔴")


def tidy(line: str) -> str:
    """Lines are built as '🟢 Label: text'. Mahan (2026-12-05): a dash list,
    the label in bold, the circle at the end: '- *Label:* text 🟢'."""
    if line[:1] not in CIRCLES or line[1:2] != " ":
        return line
    circle, text = line[0], line[2:]
    label, sep, rest = text.partition(": ")
    body = f"*{label}:* {rest}" if sep else text
    return f"- {body} {circle}"


def plural(n: int, word: str) -> str:
    return f"{n:,} {word}" + ("" if n == 1 else "s")


KIND_NAMES = {"SMTP": "Google", "GMAIL": "Google", "OUTLOOK": "Microsoft"}


def _kinds(accounts: list[dict]) -> dict[str, int]:
    out: dict[str, int] = {}
    for a in accounts:
        name = KIND_NAMES.get(str(a.get("type") or "").upper(), str(a.get("type") or "other").title())
        out[name] = out.get(name, 0) + 1
    return out


def mailbox_line(c: dict, side: str, s: dict[str, str], todo: list[str]) -> str:
    bounce = pct(c["bounced"], c["sent"])
    limit = num(s, "bounce_limit_pct")
    over = bounce > limit and c["bounced"] >= 2      # one bounce on a tiny day is not a trend
    icon = "🔴" if c["down"] else ("🟡" if over else "🟢")
    kinds = ", ".join(f"{n} {k}" for k, n in (c.get("kinds") or {}).items())
    line = (f"{icon} Mailboxes: {c['connected']} of {c['mailboxes']} connected"
            + (f" ({kinds})" if kinds else "") + f", bounces {bounce:.1f}%")
    if c["down"]:
        line += f" (down: {', '.join(c['down'][:5])}{' …' if len(c['down']) > 5 else ''})"
        todo.append(f"Reconnect {plural(len(c['down']), side.lower() + ' mailbox')} ({s['owner_mailboxes']})")
    elif over:
        todo.append(f"{side} bounces at {bounce:.1f}%, over {limit:.0f}% ({s['owner_mailboxes']})")
    return line


def replies_line(c: dict) -> str:
    """Real replies only; out-of-office and other auto-replies are named apart."""
    parts = ([f"{c['positive']} interested"] if c["positive"] else []) + \
            ([f"{c['uncategorised']} not categorised yet"] if c["uncategorised"] else [])
    detail = f" ({', '.join(parts)})" if parts else ""
    auto = c.get("auto_replies") or 0
    away = f"; {auto} out-of-office auto-repl{'y' if auto == 1 else 'ies'} not counted" if auto else ""
    return f"🟢 Replies: {c['replies']} real{detail}{away}"


def linkedin_line(li: dict | Exception | None, s: dict[str, str], todo: list[str]) -> str:
    if li is None:
        return "🟡 LinkedIn: not connected to this report yet"
    if isinstance(li, Exception):
        todo.append(f"LinkedIn numbers missing: {li} ({s['owner_linkedin']})")
        return f"🔴 LinkedIn: could not be read ({li})"
    line = (f"LinkedIn: {li['invitations']} connection requests, {li['messages']} messages sent, "
            f"{li['running']} of {li['seats']} seats running")
    problems = []
    if li["not_running"]:
        problems.append(f"not running: {', '.join(li['not_running'])}")
    if li["late"]:
        problems.append(f"{li['late']} steps late")
    if not li["invitations"] and not li["messages"]:
        problems.append("nothing sent")
    if problems:
        todo.append(f"LinkedIn: {'; '.join(problems)} ({s['owner_linkedin']})")
        return f"🟡 {line} ({'; '.join(problems)})"
    return f"🟢 {line}"


# ── run ──────────────────────────────────────────────────────────────────────
def collect(day: date, settings: dict[str, str], env: dict, get: Getter = http_get_json) -> tuple:
    sl = Smartlead(env.get("SMARTLEAD_API_KEY", ""), get)
    out = []
    for read in (lambda: seller_day(sl, settings, day), lambda: campaign_day(sl, settings["buyer_campaign_id"], day)):
        try:
            out.append(read())
        except SourceError as e:
            out.append(e)
    li = None
    if env.get("ENGINE_URL") and env.get("ENGINE_FACADE_KEY"):
        try:
            li = linkedin_day(env["ENGINE_URL"], env["ENGINE_FACADE_KEY"], day, get)
        except SourceError as e:
            li = e
    return out[0], out[1], li


def post_to_slack(text: str, token: str, channel: str) -> dict:
    body = json.dumps({"channel": channel, "text": text, "unfurl_links": False, "unfurl_media": False}).encode()
    req = urllib.request.Request(SLACK_POST, data=body, method="POST",
                                 headers={"Content-Type": "application/json; charset=utf-8",
                                          "Authorization": f"Bearer {token}"})
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            data = json.loads(r.read())
    except Exception as e:
        return {"ok": False, "error": type(e).__name__}
    return {"ok": bool(data.get("ok")), "error": data.get("error"), "ts": data.get("ts")}


def summary(sellers, buyers, li) -> dict:
    """The numbers behind a message, counts only: no lead or mailbox address."""
    def part(x):
        if x is None or isinstance(x, Exception):
            return {"error": str(x)} if x is not None else None
        out = {k: v for k, v in x.items() if k not in ("waiting", "parked", "down", "not_running")}
        if "waiting" in x:
            out["followups_waiting"] = len(x["waiting"])
            out["oldest_waiting_day"] = max((w["day_since_first"] or 0) for w in x["waiting"]) if x["waiting"] else 0
        if "parked" in x:
            out["followups_parked"] = len(x["parked"])
        if "down" in x:
            out["down"] = len(x["down"])
        if "not_running" in x:
            out["not_running"] = len(x["not_running"])
        return out
    return {"sellers": part(sellers), "buyers": part(buyers), "linkedin": part(li)}


def write_run(result: dict) -> str:
    """tools/ingest/runs/<day>-riverwell-daily.json (the tools law: printing is not persisting).
    One file per US day, overwritten on a re-run. Counts only, safe to keep."""
    runs = os.path.join(os.path.dirname(os.path.abspath(__file__)), "runs")
    os.makedirs(runs, exist_ok=True)
    path = os.path.join(runs, f"{result['day']}-riverwell-daily.json")
    with open(path, "w") as f:
        json.dump({k: v for k, v in result.items() if k != "slack"} | {"posted": result.get("posted")},
                  f, indent=1, default=str)
    return path


def run(day: date | None = None, apply: bool = False, env: dict | None = None,
        now: datetime | None = None, note: str | None = None) -> dict:
    env = dict(os.environ) if env is None else env
    day = day or default_day(now or datetime.now(timezone.utc))
    settings, source = load_settings()
    sellers, buyers, li = collect(day, settings, env)
    text = build_message(day, sellers, buyers, li, settings, source)
    if note:
        text = f"_{note}_\n{text}"
    result = {"ok": True, "day": day.isoformat(), "posted": False, "text": text,
              "numbers": summary(sellers, buyers, li), "settings_source": source}
    if apply:
        token, channel = env.get("RIVERWELL_SLACK_BOT_TOKEN", ""), env.get("RIVERWELL_SLACK_REPORT_CHANNEL", "")
        if not (token and channel):
            return {**result, "ok": False, "error": "RIVERWELL_SLACK_BOT_TOKEN or _REPORT_CHANNEL not set"}
        posted = post_to_slack(text, token, channel)
        result.update(ok=posted["ok"], posted=posted["ok"], slack=posted)
    return result


def run_from_env(apply: bool = False, day: str | None = None) -> dict:
    """The Lambda entry: {"kind": "riverwell_daily", "apply": bool, "date"?: "YYYY-MM-DD"}."""
    result = run(date.fromisoformat(day) if day else None, apply=apply)
    print("riverwell_daily " + json.dumps({k: v for k, v in result.items() if k != "text"}, default=str), flush=True)
    return result


def write_settings_tab(apply: bool) -> str:
    rows = [["setting", "value", "what it means"]] + [[k, v, note] for k, (v, note) in DEFAULTS.items()]
    if not apply:
        return "DRY RUN: would create the tab with:\n" + "\n".join(f"  {r[0]} = {r[1]}" for r in rows[1:])
    token = google_token()
    headers = {"Authorization": f"Bearer {token}", "Content-Type": "application/json"}

    def call(method: str, url: str, body: dict) -> dict:
        req = urllib.request.Request(url, data=json.dumps(body).encode(), method=method, headers=headers)
        try:
            with urllib.request.urlopen(req, timeout=30) as r:
                return json.loads(r.read() or b"{}")
        except urllib.error.HTTPError as e:
            raise SourceError(f"Sheets HTTP {e.code}") from None

    meta = http_get_json(f"{SHEETS_API}{SETTINGS_SHEET}?fields=sheets.properties.title",
                         {"Authorization": f"Bearer {token}"})
    titles = [sh["properties"]["title"] for sh in (meta or {}).get("sheets", [])]
    if SETTINGS_TAB in titles:
        return f"the '{SETTINGS_TAB}' tab already exists: left as it is"
    call("POST", f"{SHEETS_API}{SETTINGS_SHEET}:batchUpdate",
         {"requests": [{"addSheet": {"properties": {"title": SETTINGS_TAB}}}]})
    rng = urllib.parse.quote(f"'{SETTINGS_TAB}'!A1", safe="")
    call("PUT", f"{SHEETS_API}{SETTINGS_SHEET}/values/{rng}?valueInputOption=RAW", {"values": rows})
    return f"APPLIED: created the '{SETTINGS_TAB}' tab with {len(rows) - 1} settings"


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="python3 -m tools.ingest.riverwell_daily")
    ap.add_argument("command", nargs="?", default="report", choices=["report", "settings-tab"])
    ap.add_argument("--date", help="US day YYYY-MM-DD (default: the latest finished one)")
    ap.add_argument("--apply", action="store_true", help="post to Slack / write the tab")
    ap.add_argument("--test", action="store_true", help="mark the post as a test")
    a = ap.parse_args(argv)
    if a.command == "settings-tab":
        print(write_settings_tab(a.apply))
        return 0
    result = run(date.fromisoformat(a.date) if a.date else None, apply=a.apply,
                 note="Test post: real numbers, not scheduled yet" if a.test else None)
    print(result["text"])
    print()
    print(f"report: {write_run(result)}")
    if a.apply:
        print("POSTED" if result.get("posted") else f"NOT POSTED: {result.get('error') or result.get('slack')}")
    else:
        print("DRY RUN: nothing posted. Re-run with --apply to post to the channel.")
    return 0 if result.get("ok") else 1


if __name__ == "__main__":
    from tools import observe  # code failures -> Better Stack (2026-10-19)
    sys.exit(observe.run(main, tool="ingest.riverwell_daily"))
