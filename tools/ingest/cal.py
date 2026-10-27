"""
Luka's Cal.com calendars for fast reply (2026-10-08): the availability block
every call reply ends with, and bookings.

**Per-lane calendars** (`context/reply-agent/assets.json` -> `calendars`):
sales is the team event (teamSlug nairon-ai / nairon-demo-call), podcast,
mentorship and content are Luka's own events (username luka-eric-vuqogn /
podcast-guest-call, mentor-call, content-advice-call). Every one answers the
public slots API without a key.

**The availability block is written by code, never by the model** (Luka:
"line breaks makes it easier to read. also give a range of slots that are
similar to the cal.com availability. and then be more hospitable at the
end"):

    Would any of these times work for you?
    Fri Oct 9, 8:30-10am ET
    Mon Oct 12, 8:30-10am or 11:30am-3pm ET

    If not, grab any time here: <link>

    Or if you'd rather send me your calendar link, I'm happy to book whenever works best for you.

`GET /v2/slots?...&format=range` gives per-day 20- or 30-minute ranges; they
are merged where they touch, nothing earlier than now + 20 h is offered, up
to 3 days, at most 2 merged ranges a day. Shown ranges (`tidy`, 2026-10-09)
start on :00 or :30 and never before 8am in the lead's zone (`lead_zone`,
their CRM state, else ET); the labels stay ET.

**Bookings** (verified live by the orchestrator 2026-10-08): `POST
/v2/bookings`, header `cal-api-version: 2024-08-13`, no auth; success is a
2xx AND `data.status == "accepted"`. Only a 409 or Cal.com's own "already
has booking at this time" reads as "slot taken" (`is_taken`, 2026-10-09);
any other refusal is a draft for Luka.
`POST /v2/bookings/{uid}/cancel` cancels (ops and tests only). /v2/slots can
keep showing a just-booked slot for about a minute, so the POST's own
conflict check is what decides.

**Is a named time free?** (2026-10-09) When it falls inside any open range,
at any minute ("12:15" inside 12:00-12:30 is free; matching slot starts only
read it as taken). **Their bookings** (`Cal.bookings_for`, read-only):
`GET /v2/bookings?attendeeEmail=` with `CAL_API_KEY` (Bearer), the team and
Luka's own events alike (verified live 2026-10-09). The filter is
case-sensitive, so the address is asked as given and lower-cased.

Time zones: zoneinfo when the runtime has tzdata, else the US rule for the
mainland zones (`US_ZONES`); an unknown zone is never guessed.

    python3 -m tools.ingest.cal --selftest
"""
from __future__ import annotations

import argparse
import json
import re
import sys
import urllib.parse
from datetime import date, datetime, time as dtime, timedelta, timezone

CAL_API = "https://api.cal.com/v2"
SLOTS_VERSION = "2024-09-04"
BOOKINGS_VERSION = "2024-08-13"
# Owner bookings outside the open hours (Luka 2026-10-27, Brandy: "Friday
# morning, before 1pm CT" with nothing open in it): `allowConflicts` +
# `allowBookingOutOfBounds` need the owner's key and this API version
# (verified live 2026-10-27, booking oqt1t9rWFt77Z8Xaf7KWj5).
OVERRIDE_VERSION = "2026-02-25"
# A window with no edge named ("Friday morning" names only the end).
WINDOW_DEFAULT = ("08:00", "17:00")
# The time proposed when nothing is open in their window: this long before
# its end, on the hour ("before 1pm" -> 11am, Luka 2026-10-27).
PROPOSE_BEFORE_END = timedelta(hours=2)
DAYS_AHEAD = 10
MIN_LEAD_HOURS = 20
MAX_DAYS = 3
MAX_RANGES_PER_DAY = 2
# Display rules (2026-10-09, Greg in Arizona got "8:40-10am ET" = 5:40am his
# time): a range starts on :00 or :30, never before 8am in the lead's zone.
ROUND_MINUTES = 30
EARLIEST_LOCAL_HOUR = 8
TZ = "America/New_York"
TZ_LABEL = "ET"
ASK_LINE = "Would any of these times work for you?"
HOSPITABLE_LINE = ("Or if you'd rather send me your calendar link, I'm happy to book whenever "
                   "works best for you.")
# Booking statuses that no longer hold a time (GET /v2/bookings).
DEAD_STATUSES = frozenset({"cancelled", "canceled", "rejected"})
# Cal.com's own "that slot is gone" refusal (POST /v2/bookings answers 400:
# "User either already has booking at this time or is not available", or for
# a team event "One of the hosts either already has booking at this time ...").
TAKEN_ERROR = re.compile(r"(?i)already has (a )?booking|already booked")

# Standard offset (hours) and whether the zone keeps US daylight saving.
US_ZONES = {"America/New_York": (-5, True), "America/Detroit": (-5, True),
            "America/Chicago": (-6, True), "America/Denver": (-7, True),
            "America/Phoenix": (-7, False), "America/Los_Angeles": (-8, True),
            "America/Anchorage": (-9, True), "Pacific/Honolulu": (-10, False)}
ZONE_LABELS = {"America/New_York": "ET", "America/Detroit": "ET", "America/Chicago": "CT",
               "America/Denver": "MT", "America/Phoenix": "MT", "America/Los_Angeles": "PT"}


# ──────────────────────────────────────────────────────────────── zones

def _us_dst(moment_utc: datetime) -> bool:
    year = moment_utc.year
    march = datetime(year, 3, 8, 7, tzinfo=timezone.utc)
    november = datetime(year, 11, 1, 6, tzinfo=timezone.utc)
    start = march + timedelta(days=(6 - march.weekday()) % 7)
    end = november + timedelta(days=(6 - november.weekday()) % 7)
    return start <= moment_utc < end


def zone(name: str | None):
    """A tzinfo for an IANA name, or None when it can't be known."""
    name = name or TZ
    try:
        from zoneinfo import ZoneInfo
        return ZoneInfo(name)
    except Exception:
        return name if name in US_ZONES else None


def to_local(moment: datetime, tz: str = TZ) -> datetime:
    z = zone(tz)
    if z is None:
        raise ValueError(f"unknown time zone {tz!r}")
    if isinstance(z, str):
        std, keeps_dst = US_ZONES[z]
        utc = moment.astimezone(timezone.utc)
        hours = std + (1 if keeps_dst and _us_dst(utc) else 0)
        return utc.astimezone(timezone(timedelta(hours=hours)))
    return moment.astimezone(z)


def to_utc(start_local: str | None, tz: str | None) -> datetime | None:
    """'2026-10-12T09:00' in `tz` as an aware UTC datetime; None when it
    can't be read or the zone is unknown."""
    try:
        naive = datetime.fromisoformat(str(start_local).strip())
    except (TypeError, ValueError):
        return None
    if naive.tzinfo is not None:
        return naive.astimezone(timezone.utc)
    z = zone(tz)
    if z is None:
        return None
    if isinstance(z, str):
        std, keeps_dst = US_ZONES[z]
        guess = (naive - timedelta(hours=std)).replace(tzinfo=timezone.utc)
        hours = std + (1 if keeps_dst and _us_dst(guess) else 0)
        return (naive - timedelta(hours=hours)).replace(tzinfo=timezone.utc)
    return naive.replace(tzinfo=z).astimezone(timezone.utc)


def _state_table():
    """`tools/linkedin/timezones.py`, the repo's one state -> IANA zone table
    (split states pinned to their westernmost zone): `tools.linkedin`
    locally, the top-level `linkedin` package the deploy zips ship beside
    `ingest`. None when neither is there (every lead then reads ET)."""
    try:
        from ..linkedin import timezones
    except (ImportError, ValueError):
        try:
            import linkedin.timezones as timezones  # type: ignore[no-redef]
        except ImportError:
            return None
    return timezones


def lead_zone(lead: dict | None) -> str:
    """The lead's IANA zone from their CRM location (2026-10-09): the
    person's `primary_location` first, then the company's (`location` in the
    dev fixtures); the state is read right to left ("Tucson, AZ, US",
    "Columbus, OH", "Arizona, US"). A non-US country, no state or no table:
    ET (`TZ`)."""
    table = _state_table()
    if table is None:
        return TZ
    lead = lead if isinstance(lead, dict) else {}
    for record in (lead.get("person"), lead, lead.get("company")):
        record = record if isinstance(record, dict) else {}
        for key in ("primary_location", "location"):
            values = record.get(key)
            for value in values if isinstance(values, list) else [values]:
                parts = [p.strip() for p in str(value or "").split(",") if p.strip()]
                if len(parts) >= 3:
                    # Attio's own shape: locality, region, country code.
                    if parts[-1].upper() not in ("US", "USA", "UNITED STATES"):
                        return TZ
                    parts = parts[:-1]
                for part in reversed(parts):
                    code = table.normalize_state(part)
                    if code:
                        return table.STATE_TO_IANA[code]
    return TZ


# ──────────────────────────────────────────────────────────────── calendars

def lane_calendar(assets: dict, lane: str | None) -> dict | None:
    cal = ((assets or {}).get("calendars") or {}).get(lane or "")
    return cal if isinstance(cal, dict) and cal.get("event") and (cal.get("user") or cal.get("team")) \
        else None


def lane_link(assets: dict, lane: str | None) -> str:
    """The lane's booking page: its calendar's link, else the old
    `<lane>_booking_link` / `booking_link` keys."""
    cal = ((assets or {}).get("calendars") or {}).get(lane or "") or {}
    for value in (cal.get("link"), (assets or {}).get(f"{lane}_booking_link"),
                  (assets or {}).get("booking_link")):
        if isinstance(value, str) and value.strip():
            return value.strip()
    return ""


def asset_links(assets: dict) -> set[str]:
    """Every link an email may carry: string assets and calendar links."""
    links = {v.strip() for k, v in (assets or {}).items() if isinstance(v, str) and v.startswith("http")}
    for cal in ((assets or {}).get("calendars") or {}).values():
        if isinstance(cal, dict) and str(cal.get("link") or "").startswith("http"):
            links.add(cal["link"].strip())
    return links


def calendar_params(cal: dict) -> dict:
    owner = {"teamSlug": cal["team"]} if cal.get("team") else {"username": cal["user"]}
    return {**owner, "eventTypeSlug": cal["event"]}


# ──────────────────────────────────────────────────────────────── ranges

def parse_ranges(data: dict) -> list[tuple[datetime, datetime]]:
    out = []
    for slots in (data or {}).values():
        for slot in slots or []:
            if not isinstance(slot, dict):
                continue
            try:
                start = datetime.fromisoformat(str(slot["start"]).replace("Z", "+00:00"))
                end = datetime.fromisoformat(str(slot.get("end") or "").replace("Z", "+00:00")) \
                    if slot.get("end") else None
            except (KeyError, ValueError):
                continue
            out.append((start, end))
    return sorted(out, key=lambda r: r[0])


def merge(ranges: list[tuple[datetime, datetime]]) -> list[tuple[datetime, datetime]]:
    """Touching or overlapping ranges become one."""
    merged: list[list[datetime]] = []
    for start, end in sorted(ranges, key=lambda r: r[0]):
        if end is None:
            continue
        if merged and start <= merged[-1][1]:
            merged[-1][1] = max(merged[-1][1], end)
        else:
            merged.append([start, end])
    return [(s, e) for s, e in merged]


def tidy(ranges: list[tuple[datetime, datetime]], *, lead_tz: str = TZ) -> list[tuple[datetime, datetime]]:
    """Ranges as we show them (2026-10-09): a start before 8am in the lead's
    zone moves to 8am theirs, every start is rounded up to :00 or :30
    ("8:40-10am" reads "9-10am"), and a range left empty is dropped. Only
    ever shrinks a range, so every time shown is still open."""
    lead_tz = lead_tz if zone(lead_tz) is not None else TZ
    out = []
    for start, end in ranges or []:
        if end is None:
            continue
        theirs = to_local(start, lead_tz)
        if theirs.hour < EARLIEST_LOCAL_HOUR:
            floor = theirs.replace(hour=EARLIEST_LOCAL_HOUR, minute=0, second=0, microsecond=0)
            start = floor.astimezone(start.tzinfo)
        start = start.replace(second=0, microsecond=0)
        start += timedelta(minutes=(-start.minute) % ROUND_MINUTES)
        if start < end:
            out.append((start, end))
    return out


def without(ranges: list[tuple[datetime, datetime]], moment: datetime) -> list[tuple[datetime, datetime]]:
    """The raw slots minus every one a meeting at `moment` would overlap (its
    length read off the slot it starts in): a time Cal.com just refused is
    never offered again, though /v2/slots may still list it for a minute."""
    hit = next(((s, e) for s, e in ranges or [] if e is not None and s <= moment < e), None)
    if hit is None:
        return list(ranges or [])
    end = moment + (hit[1] - hit[0])
    return [(s, e) for s, e in ranges if e is None or not (s < end and moment < e)]


def _day_floor(day, tz: str) -> datetime | None:
    """Local midnight of `day` (a `date`, or a 'YYYY-MM-DD'-prefixed string)
    in `tz`, as an aware UTC datetime; None when it can't be read."""
    if day is None:
        return None
    value = day.isoformat() if isinstance(day, date) else str(day)[:10]
    return to_utc(f"{value}T00:00:00", tz)


def _require_not_before_floor(not_before, tz: str) -> datetime | None:
    """Same floor as `_day_floor`, but loud: `not_before` is a magnet
    thread's `times_from` (§3.14), a hard promise never to offer a time
    before it. `_day_floor`'s silent None on bad input is right for
    `dated_link` (a display nicety that must never crash the caller), but
    here it would let a reply quietly ignore the floor and offer an
    earlier time than promised — pick_days and Cal.days must reject an
    unparseable not_before loudly instead (verifier theme, 2026-10-27)."""
    if not_before is None:
        return None
    floor = _day_floor(not_before, tz)
    if floor is None:
        raise ValueError(f"cal: unparseable not_before {not_before!r}")
    return floor


def pick_days(ranges: list[tuple[datetime, datetime]], now: datetime, *, tz: str = TZ,
              lead_tz: str = TZ, not_before=None) -> list[dict]:
    """Up to `MAX_DAYS` days, each with up to `MAX_RANGES_PER_DAY` merged
    ranges, nothing starting before now + 20 h. `not_before` (a magnet
    thread's `times_from`, a date or 'YYYY-MM-DD'): nothing starting before
    local midnight of that day either, so the later of the two floors wins
    (F16.12: a Reply context's call-timing rule, never a rule in this
    module). Local-date grouping in `tz`; `tidy` for the lead's zone, a day
    it empties is skipped."""
    cutoff = now + timedelta(hours=MIN_LEAD_HOURS)
    floor = _require_not_before_floor(not_before, tz)
    if floor is not None:
        cutoff = max(cutoff, floor)
    by_day: dict[date, list] = {}
    for start, end in ranges:
        if end is None or start < cutoff:
            continue
        local_start, local_end = to_local(start, tz), to_local(end, tz)
        by_day.setdefault(local_start.date(), []).append((local_start, local_end))
    days = []
    for day in sorted(by_day):
        spans = tidy(merge(by_day[day]), lead_tz=lead_tz)[:MAX_RANGES_PER_DAY]
        if spans:
            days.append({"date": day.isoformat(), "ranges": spans})
        if len(days) == MAX_DAYS:
            break
    return days


def _clock(moment: datetime, meridiem: bool) -> str:
    hour12 = moment.hour % 12 or 12
    minutes = f":{moment.minute:02d}" if moment.minute else ""
    return f"{hour12}{minutes}" + (("am" if moment.hour < 12 else "pm") if meridiem else "")


def range_label(start: datetime, end: datetime) -> str:
    """'8:30-10am', '11:30am-3pm', '8:40-10am': am/pm on both ends only
    when they differ, ':00' dropped."""
    if (start.hour < 12) == (end.hour < 12):
        return f"{_clock(start, False)}-{_clock(end, True)}"
    return f"{_clock(start, True)}-{_clock(end, True)}"


def day_label(day: dict, tz_label: str = TZ_LABEL) -> str:
    first = day["ranges"][0][0]
    spans = " or ".join(range_label(s, e) for s, e in day["ranges"])
    return f"{first.strftime('%a %b')} {first.day}, {spans} {tz_label}"


def block(days: list[dict], link: str, tz_label: str = TZ_LABEL, *, hospitable: bool = True) -> str:
    """The availability block, exactly as Luka asked for it. `hospitable`
    defaults True, so every call outside a magnet thread is byte-identical
    to before F16.12; a magnet thread passes `hospitable=False` (no "send me
    your calendar link" line, since the reply agent must never invite a
    time before `times_from`, §3.14)."""
    return block_text([day_label(d, tz_label) for d in days], link, hospitable=hospitable)


def block_text(labels: list[str], link: str, *, hospitable: bool = True) -> str:
    """The block from its day lines: `block`'s one renderer, and how Send
    finds the block a draft carries (`offered` keeps each day's label).
    `hospitable` defaults True (today's text, unchanged); a magnet thread
    with a `times_from` passes `hospitable=False`."""
    if not labels:
        lead = f"Grab any time that works here: {link}" if link else ""
        return "\n\n".join(p for p in (lead, HOSPITABLE_LINE if hospitable else "") if p)
    lines = [ASK_LINE] + list(labels)
    parts = ["\n".join(lines)]
    if link:
        parts.append(f"If not, grab any time here: {link}")
    if hospitable:
        parts.append(HOSPITABLE_LINE)
    return "\n\n".join(parts)


def dated_link(link: str, day) -> str:
    """`link` with Cal.com's date query appended (`?month=YYYY-MM&date=
    YYYY-MM-DD`), so the page opens on that day instead of today (F16.12,
    PROBE-0 line 5: Cal.com honours the query). `day` is a `date` or a
    'YYYY-MM-DD'-prefixed string; an empty, unparseable, or missing `day`
    (same graceful-degradation contract as `_day_floor`/`to_utc`: never
    crash the caller on bad input) returns `link` unchanged."""
    if not link or not day:
        return link
    if isinstance(day, date):
        value = day
    else:
        try:
            value = date.fromisoformat(str(day)[:10])
        except (TypeError, ValueError):
            return link
    return f"{link}?month={value.strftime('%Y-%m')}&date={value.isoformat()}"


def offered_record(days: list[dict], cal: dict | None, link: str, *, lane: str | None,
                   at: datetime, lead_tz: str = TZ) -> dict:
    """What we offered, kept in the thread state for booking; `lead_tz` so
    Send can re-render the same way."""
    return {"lane": lane, "calendar": cal, "link": link, "tz": TZ, "lead_tz": lead_tz,
            "at": at.isoformat(),
            "days": [{"date": d["date"], "label": day_label(d),
                      "ranges": [[s.isoformat(), e.isoformat()] for s, e in d["ranges"]]}
                     for d in days]}


def first_offered_start(offered: dict | None) -> datetime | None:
    """The earliest range start an `offered` record holds, or None."""
    starts = []
    for day in (offered or {}).get("days") or []:
        for pair in day.get("ranges") or []:
            try:
                starts.append(datetime.fromisoformat(str(pair[0])))
            except (ValueError, IndexError, TypeError):
                continue
    return min(starts) if starts else None


def _clock_at(day: date, hhmm: str | None, tz: str, fallback: str) -> datetime | None:
    """`day` at 'HH:MM' local in `tz` as UTC (`fallback` when unreadable)."""
    for value in (hhmm, fallback):
        match = re.fullmatch(r"\s*(\d{1,2}):(\d{2})\s*", str(value or ""))
        if match and int(match.group(1)) < 24 and int(match.group(2)) < 60:
            return to_utc(f"{day.isoformat()}T{int(match.group(1)):02d}:{match.group(2)}", tz)
    return None


def _round_up(moment: datetime) -> datetime:
    moment = moment.replace(second=0, microsecond=0)
    return moment + timedelta(minutes=(-moment.minute) % ROUND_MINUTES)


def window_pick(ranges: list[tuple[datetime, datetime]], day: date, *, tz: str,
                start: str | None, end: str | None, now: datetime,
                ) -> tuple[datetime | None, datetime | None]:
    """A day and a window, no exact time (Luka 2026-10-27, Brandy: "Friday
    morning?? I'm central time so anything before 1PM would work"): (the
    first open time in it, the time to propose when none is open). Both on
    :00 or :30, never before 8am in `tz` or within the hour, starting at
    least 30 minutes before the window closes. The proposal is
    `PROPOSE_BEFORE_END` before the end, on the hour (before 1pm -> 11am),
    for Luka to approve outside his open hours; None when the window is
    already gone."""
    lo = _clock_at(day, start, tz, WINDOW_DEFAULT[0])
    hi = _clock_at(day, end, tz, WINDOW_DEFAULT[1])
    floor = _clock_at(day, f"{EARLIEST_LOCAL_HOUR:02d}:00", tz, WINDOW_DEFAULT[0])
    if lo is None or hi is None:
        return None, None
    lo = _round_up(max(lo, floor, now + timedelta(hours=1)))
    last = hi - timedelta(minutes=ROUND_MINUTES)
    found = None
    for s_, e_ in sorted(r for r in ranges or [] if r[1] is not None):
        moment = _round_up(max(s_, lo))
        if moment <= last and inside(ranges, moment):
            found = moment
            break
    local = to_local(hi - PROPOSE_BEFORE_END, tz).replace(minute=0, second=0, microsecond=0)
    proposal = max(local.astimezone(timezone.utc), lo)
    return found, (proposal if proposal <= last else None)


def inside(ranges: list[tuple[datetime, datetime]], moment: datetime) -> bool:
    """True when `moment` falls inside an open range, at any minute
    (2026-10-09). A range with no end matches its exact start only."""
    for start, end in ranges or []:
        if (start <= moment < end) if end else abs((start - moment).total_seconds()) < 1:
            return True
    return False


def day_spans(ranges: list[tuple[datetime, datetime]], day: date, *, after: datetime | None = None,
              tz: str = TZ, lead_tz: str = TZ) -> list[tuple[datetime, datetime]]:
    """The merged open ranges on one local day (in `tz`), each starting
    after `after` when given, `tidy` for the lead's zone."""
    local = [(to_local(s, tz), to_local(e, tz)) for s, e in ranges or [] if e is not None]
    return tidy(merge([(s, e) for s, e in local if s.date() == day and (after is None or s > after)]),
                lead_tz=lead_tz)


def upcoming(bookings: list[dict], now: datetime) -> list[dict]:
    """Their bookings still ahead (end after `now`) and live (not cancelled
    or rejected), soonest first."""
    out = []
    for b in bookings or []:
        if not isinstance(b, dict) or str(b.get("status") or "").lower() in DEAD_STATUSES:
            continue
        try:
            end = datetime.fromisoformat(str(b.get("end") or b.get("start") or "").replace("Z", "+00:00"))
        except ValueError:
            continue
        if end.tzinfo is not None and end > now:
            out.append(b)
    return sorted(out, key=lambda b: str(b.get("start") or ""))


def within_offered(offered: dict | None, start_utc: datetime) -> bool:
    for day in (offered or {}).get("days") or []:
        for s, e in day.get("ranges") or []:
            try:
                if datetime.fromisoformat(s) <= start_utc < datetime.fromisoformat(e):
                    return True
            except ValueError:
                continue
    return False


def when_label(start_utc: datetime, tz: str = TZ) -> str:
    """'Tue Oct 13, 10am ET'."""
    local = to_local(start_utc, tz)
    return f"{local.strftime('%a %b')} {local.day}, {_clock(local, True)} {ZONE_LABELS.get(tz, tz)}"


def booking_body(cal: dict, start_utc: datetime, *, name: str, email: str, tz: str,
                 metadata: dict, guests: list[str] | None = None, override: bool = False) -> dict:
    """POST /v2/bookings: `username` for Luka's own events, `teamSlug` for
    the team event. `guests` (2024-08-13 body, a list of emails): a
    colleague booked as the attendee keeps the lead on the invite."""
    owner = {"teamSlug": cal["team"]} if cal.get("team") else {"username": cal["user"]}
    body = {"start": start_utc.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
            "eventTypeSlug": cal["event"], **owner,
            "attendee": {"name": name or email, "email": email, "timeZone": tz or TZ},
            "metadata": {k: str(v)[:200] for k, v in (metadata or {}).items()}}
    if guests:
        body["guests"] = [g for g in guests if g and g != email]
    if override:
        # Luka approved a time outside his open hours (Book it, 2026-10-27).
        body.update(allowConflicts=True, allowBookingOutOfBounds=True)
    return body


def is_taken(status, payload: dict | None) -> bool:
    """A refusal that means the slot is gone (2026-10-09): a 409, or Cal.com's
    explicit "already has booking at this time". Anything else (out of
    bounds, pending, a bad field) is not "taken"."""
    return status == 409 or bool(TAKEN_ERROR.search(str((payload or {}).get("error") or "")))


# ──────────────────────────────────────────────────────────────── client

class CalError(RuntimeError):
    """Transport failure or an unreadable answer (never a booking refusal)."""


class Cal:
    """The calls, on the reply agent's Http seam. Slots, booking and cancel
    need no key; `bookings_for` needs `key` (CAL_API_KEY)."""

    def __init__(self, http, key: str = "") -> None:
        self.http = http
        self.key = key or ""

    def ranges(self, cal: dict, start: date, end: date, tz: str = TZ) -> list[tuple[datetime, datetime]]:
        query = urllib.parse.urlencode({**calendar_params(cal), "start": start.isoformat(),
                                        "end": end.isoformat(), "timeZone": tz, "format": "range"})
        try:
            status, data = self.http.call("GET", f"{CAL_API}/slots?{query}", timeout=15,
                                          headers={"cal-api-version": SLOTS_VERSION})
        except Exception as e:
            raise CalError(f"slots unreachable ({type(e).__name__})") from None
        if not 200 <= status < 300 or not isinstance(data, dict):
            raise CalError(f"slots http {status}")
        return parse_ranges(data.get("data") or {})

    def days(self, cal: dict, now: datetime, tz: str = TZ, *, lead_tz: str = TZ,
             exclude: datetime | None = None, not_before=None) -> list[dict]:
        """`exclude`: a time Cal.com just refused, cut out (`without`).
        `not_before` (F16.12): fetches from the later of today and that
        date, and `pick_days` floors again from there (belt and suspenders:
        a slots call spanning fewer days is also a smaller read)."""
        today = to_local(now, tz).date()
        start_day = today
        floor_day = _require_not_before_floor(not_before, tz)
        if floor_day is not None:
            start_day = max(today, to_local(floor_day, tz).date())
        raw = self.ranges(cal, start_day, start_day + timedelta(days=DAYS_AHEAD), tz)
        if exclude is not None:
            raw = without(raw, exclude)
        return pick_days(raw, now, tz=tz, lead_tz=lead_tz, not_before=not_before)

    def day_ranges(self, cal: dict, start_utc: datetime, tz: str = TZ) -> list[tuple[datetime, datetime]]:
        """The open ranges of the local day `start_utc` falls on (and the next)."""
        day = to_local(start_utc, tz).date()
        return self.ranges(cal, day, day + timedelta(days=1), tz)

    def is_free(self, cal: dict, start_utc: datetime, tz: str = TZ) -> bool:
        """Inside an open range, at any minute (2026-10-09)."""
        return inside(self.day_ranges(cal, start_utc, tz), start_utc)

    def bookings_for(self, email: str) -> list[dict]:
        """Every Cal.com booking with this attendee, any status, past ones
        included (filter with `upcoming`). Read-only. Raises CalError with no
        key or on a transport/HTTP failure: "couldn't check" is never "none".
        Up to 100 per address (no paging)."""
        if not self.key:
            raise CalError("no CAL_API_KEY")
        email = str(email or "").strip()
        seen: set = set()
        out: list[dict] = []
        for variant in dict.fromkeys(v for v in (email, email.lower()) if v):
            query = urllib.parse.urlencode({"attendeeEmail": variant, "take": 100})
            try:
                status, data = self.http.call(
                    "GET", f"{CAL_API}/bookings?{query}", timeout=15,
                    headers={"Authorization": f"Bearer {self.key}", "cal-api-version": BOOKINGS_VERSION})
            except Exception as e:
                raise CalError(f"bookings list unreachable ({type(e).__name__})") from None
            rows = data.get("data") if isinstance(data, dict) else None
            if not 200 <= status < 300 or not isinstance(rows, list):
                raise CalError(f"bookings list http {status}")
            for b in rows:
                uid = (b.get("uid") or b.get("id")) if isinstance(b, dict) else None
                if uid is not None and uid not in seen:
                    seen.add(uid)
                    out.append(b)
        return out

    def bookings_by_name(self, name: str) -> list[dict]:
        """Bookings whose attendee has this name (Cal.com's attendeeName
        filter): a lead who booked under another address (Joel Worcester,
        2026-10-19). Read-only; raises CalError like `bookings_for`."""
        if not self.key:
            raise CalError("no CAL_API_KEY")
        query = urllib.parse.urlencode({"attendeeName": str(name or "").strip(), "take": 100})
        try:
            status, data = self.http.call(
                "GET", f"{CAL_API}/bookings?{query}", timeout=15,
                headers={"Authorization": f"Bearer {self.key}", "cal-api-version": BOOKINGS_VERSION})
        except Exception as e:
            raise CalError(f"bookings list unreachable ({type(e).__name__})") from None
        rows = data.get("data") if isinstance(data, dict) else None
        if not 200 <= status < 300 or not isinstance(rows, list):
            raise CalError(f"bookings list http {status}")
        return [b for b in rows if isinstance(b, dict)]

    def book(self, body: dict) -> tuple[bool, dict, int]:
        """(accepted, data, http status). Accepted = 2xx and status
        'accepted'; any other answer is a refusal, not an error. A non-2xx
        carries Cal.com's own message as `data["error"]` (`is_taken`). An
        override body (`allowConflicts`) goes as the owner (`key`), the only
        way Cal.com honours it; with no key it is refused here."""
        headers = {"cal-api-version": BOOKINGS_VERSION}
        if body.get("allowConflicts"):
            if not self.key:
                return False, {"error": "no CAL_API_KEY to book outside the open hours"}, 0
            headers = {"cal-api-version": OVERRIDE_VERSION, "Authorization": f"Bearer {self.key}"}
        try:
            status, data = self.http.call("POST", f"{CAL_API}/bookings", body=body, timeout=30,
                                          headers=headers)
        except Exception as e:
            raise CalError(f"bookings unreachable ({type(e).__name__})") from None
        payload = (data or {}).get("data") if isinstance(data, dict) else None
        payload = payload if isinstance(payload, dict) else {}
        if not 200 <= status < 300 and isinstance(data, dict):
            error = data.get("error")
            message = error.get("message") if isinstance(error, dict) else (error or data.get("message"))
            if message:
                payload = {**payload, "error": str(message)[:300]}
        return 200 <= status < 300 and payload.get("status") == "accepted", payload, status

    def cancel(self, uid: str, reason: str) -> bool:
        status, data = self.http.call("POST", f"{CAL_API}/bookings/{uid}/cancel",
                                      body={"cancellationReason": reason}, timeout=30,
                                      headers={"cal-api-version": BOOKINGS_VERSION})
        payload = (data or {}).get("data") if isinstance(data, dict) else {}
        return 200 <= status < 300 and (payload or {}).get("status") == "cancelled"


# ──────────────────────────────────────────────────────────────── selftest

def selftest() -> list[str]:
    failures: list[str] = []

    def check(label: str, cond: bool) -> None:
        print(f"  {'PASS' if cond else 'FAIL'}  {label}")
        if not cond:
            failures.append(label)

    def r(day: str, start: str, end: str, off: str = "-04:00") -> dict:
        return {"start": f"{day}T{start}:00.000{off}", "end": f"{day}T{end}:00.000{off}"}

    now = datetime(2026, 10, 8, 12, 0, tzinfo=timezone.utc)   # Thu 8:00 ET; cutoff Fri 4:00 ET
    team = {"2026-10-08": [r("2026-10-08", "11:30", "12:00")],
            "2026-10-09": [r("2026-10-09", s, e) for s, e in (("08:30", "09:00"), ("09:00", "09:30"),
                                                               ("09:30", "10:00"))],
            "2026-10-12": [r("2026-10-12", s, e) for s, e in (
                ("08:30", "09:00"), ("09:00", "09:30"), ("09:30", "10:00"), ("11:30", "12:00"),
                ("12:00", "12:30"), ("12:30", "13:00"), ("13:00", "13:30"), ("13:30", "14:00"),
                ("14:00", "14:30"), ("14:30", "15:00"), ("16:00", "16:30"))],
            "2026-10-13": [r("2026-10-13", "10:00", "10:30")],
            "2026-10-14": [r("2026-10-14", "10:00", "10:30")]}
    days = pick_days(parse_ranges(team), now)
    labels = [day_label(d) for d in days]
    check("30-min ranges merged per day, 3 days, max 2 ranges a day, nothing inside 20 h",
          labels == ["Fri Oct 9, 8:30-10am ET", "Mon Oct 12, 8:30-10am or 11:30am-3pm ET",
                     "Tue Oct 13, 10-10:30am ET"])
    podcast = {"2026-10-09": [r("2026-10-09", s, e) for s, e in (("08:40", "09:00"), ("09:00", "09:20"),
                                                                  ("09:20", "09:40"), ("09:40", "10:00"))]}
    check("20-min ranges merge too, the start rounded up to :00/:30: 08:40-10:00 -> '9-10am'",
          [day_label(d) for d in pick_days(parse_ranges(podcast), now)] == ["Fri Oct 9, 9-10am ET"])
    check("labels: noon and pm-only spans",
          range_label(datetime(2026, 1, 1, 11, 30), datetime(2026, 1, 1, 12, 30)) == "11:30am-12:30pm"
          and range_label(datetime(2026, 1, 1, 13), datetime(2026, 1, 1, 15)) == "1-3pm"
          and range_label(datetime(2026, 1, 1, 12), datetime(2026, 1, 1, 13)) == "12-1pm")
    link = "https://cal.com/team/nairon-ai/nairon-demo-call"
    check("the block, exactly", block(days[:2], link) ==
          "Would any of these times work for you?\nFri Oct 9, 8:30-10am ET\n"
          "Mon Oct 12, 8:30-10am or 11:30am-3pm ET\n\nIf not, grab any time here: " + link +
          "\n\nOr if you'd rather send me your calendar link, I'm happy to book whenever works "
          "best for you.")
    check("no days (calendar down): link + the hospitable line only",
          block([], link) == f"Grab any time that works here: {link}\n\n{HOSPITABLE_LINE}")
    check("team calendar -> teamSlug; user calendar -> username",
          calendar_params({"team": "nairon-ai", "event": "nairon-demo-call"})
          == {"teamSlug": "nairon-ai", "eventTypeSlug": "nairon-demo-call"}
          and calendar_params({"user": "luka-eric-vuqogn", "event": "mentor-call"})
          == {"username": "luka-eric-vuqogn", "eventTypeSlug": "mentor-call"})
    start = to_utc("2026-10-12T09:00", "America/New_York")
    check("to_utc: 9:00 ET in October is 13:00Z; 9:00 CT is 14:00Z; an unknown zone is None",
          start == datetime(2026, 10, 12, 13, 0, tzinfo=timezone.utc)
          and to_utc("2026-10-12T09:00", "America/Chicago")
          == datetime(2026, 10, 12, 14, 0, tzinfo=timezone.utc)
          and to_utc("2026-10-12T09:00", "Mars/Olympus") is None)
    check("to_utc in winter (EST) is 14:00Z", to_utc("2026-12-01T09:00", "America/New_York")
          == datetime(2026, 12, 1, 14, 0, tzinfo=timezone.utc))
    offered = offered_record(days, {"team": "nairon-ai", "event": "nairon-demo-call"}, link,
                             lane="sales", at=now)
    check("offered ranges stored as ISO; a time inside one is recognised",
          offered["days"][1]["ranges"][1] == ["2026-10-12T11:30:00-04:00", "2026-10-12T15:00:00-04:00"]
          and within_offered(offered, start)
          and not within_offered(offered, to_utc("2026-10-12T16:00", "America/New_York")))
    check("when_label: 'Mon Oct 12, 9am ET'", when_label(start) == "Mon Oct 12, 9am ET")
    body = booking_body({"user": "luka-eric-vuqogn", "event": "podcast-guest-call"}, start,
                        name="Dana Podcast", email="lukaeric+t9@naironapp.com", tz="America/New_York",
                        metadata={"source": "fast-reply", "lead": "x", "campaign": "4102456"})
    check("booking body: UTC start, eventTypeSlug, username, attendee with tz, metadata",
          body == {"start": "2026-10-12T13:00:00Z", "eventTypeSlug": "podcast-guest-call",
                   "username": "luka-eric-vuqogn",
                   "attendee": {"name": "Dana Podcast", "email": "lukaeric+t9@naironapp.com",
                                "timeZone": "America/New_York"},
                   "metadata": {"source": "fast-reply", "lead": "x", "campaign": "4102456"}})
    check("team booking body uses teamSlug",
          booking_body({"team": "nairon-ai", "event": "nairon-demo-call"}, start, name="a",
                       email="a@b.c", tz=TZ, metadata={}).get("teamSlug") == "nairon-ai")

    # 2026-10-09 booking fixes: free at any minute inside a range; their bookings.
    class FakeHttp:
        def __init__(self, answers):
            self.answers, self.calls = list(answers), []

        def call(self, method, url, *, body=None, headers=None, timeout=30):
            self.calls.append({"method": method, "url": url, "headers": headers or {}})
            answer = self.answers.pop(0)
            if isinstance(answer, Exception):
                raise answer
            return answer

    monday = parse_ranges({"2026-10-12": team["2026-10-12"]})
    check("inside: 12:15 ET inside 12:00-12:30 is free; 15:30 and the 15:00 end are not",
          inside(monday, to_utc("2026-10-12T12:15", TZ)) and inside(monday, to_utc("2026-10-12T09:45", TZ))
          and not inside(monday, to_utc("2026-10-12T15:00", TZ))
          and not inside(monday, to_utc("2026-10-12T15:30", TZ))
          and inside([(start, None)], start) and not inside([(start, None)], start + timedelta(minutes=5)))
    slots_http = FakeHttp([(200, {"status": "success", "data": {"2026-10-12": team["2026-10-12"]}})] * 2)
    check("Cal.is_free at an off-grid minute (12:15) is True, 3:30pm is False",
          Cal(slots_http).is_free({"team": "nairon-ai", "event": "nairon-demo-call"},
                                  to_utc("2026-10-12T12:15", TZ))
          and not Cal(slots_http).is_free({"team": "nairon-ai", "event": "nairon-demo-call"},
                                          to_utc("2026-10-12T15:30", TZ)))
    spans = day_spans(monday, date(2026, 10, 12), after=to_local(to_utc("2026-10-12T10:00", TZ)))
    check("day_spans: that local day's merged ranges after a moment",
          [range_label(s, e) for s, e in spans] == ["11:30am-3pm", "4-4:30pm"]
          and day_spans(monday, date(2026, 10, 10)) == [])
    rows = [{"uid": "past", "status": "accepted", "start": "2026-10-01T13:00:00.000Z",
             "end": "2026-10-01T13:30:00.000Z"},
            {"uid": "gone", "status": "cancelled", "start": "2026-10-13T13:00:00.000Z",
             "end": "2026-10-13T13:30:00.000Z"},
            {"uid": "later", "status": "accepted", "start": "2026-10-14T14:00:00.000Z",
             "end": "2026-10-14T14:30:00.000Z"},
            {"uid": "soon", "status": "accepted", "start": "2026-10-12T13:00:00.000Z",
             "end": "2026-10-12T13:30:00.000Z"}]
    check("upcoming: past and cancelled dropped, soonest first",
          [b["uid"] for b in upcoming(rows, now)] == ["soon", "later"])
    try:
        Cal(FakeHttp([])).bookings_for("a@b.c")
        no_key = False
    except CalError as e:
        no_key = "CAL_API_KEY" in str(e)
    check("bookings_for without CAL_API_KEY raises (never reads as 'no bookings')", no_key)
    book_http = FakeHttp([(200, {"status": "success", "data": rows[2:]}),
                          (200, {"status": "success", "data": rows[1:3]})])
    found = Cal(book_http, key="cal-SECRET").bookings_for("Dana.P@Example.com")
    asked = [urllib.parse.parse_qs(urllib.parse.urlparse(c["url"]).query) for c in book_http.calls]
    check("bookings_for: GET /v2/bookings?attendeeEmail= as given + lower-cased (the filter is "
          "case-sensitive), Bearer key, 2024-08-13, deduped by uid",
          [c["method"] for c in book_http.calls] == ["GET", "GET"]
          and [a.get("attendeeEmail") for a in asked] == [["Dana.P@Example.com"], ["dana.p@example.com"]]
          and all(c["headers"].get("Authorization") == "Bearer cal-SECRET"
                  and c["headers"].get("cal-api-version") == BOOKINGS_VERSION for c in book_http.calls)
          and [b["uid"] for b in found] == ["later", "soon", "gone"])
    one_http = FakeHttp([(200, {"status": "success", "data": []})])
    check("a lower-case address is asked once",
          Cal(one_http, key="k").bookings_for("dana@example.com") == [] and len(one_http.calls) == 1)
    for answer, label in (((401, {"status": "error"}), "http 401"), (TimeoutError("slow"), "unreachable")):
        try:
            Cal(FakeHttp([answer]), key="cal-SECRET-xyz").bookings_for("dana@example.com")
            raised = ""
        except CalError as e:
            raised = str(e)
        check(f"bookings_for: {label} raises CalError (no key in the message)",
              label in raised and "SECRET" not in raised)
    _booking_sends_checks(check, r, team, now)
    _magnet_times_checks(check, r, team, now)
    print(f"\n{len(failures)} failing check(s)" if failures else "\nall cal checks passed")
    return failures


def _magnet_times_checks(check, r, team: dict, now: datetime) -> None:
    """F16.12: a magnet thread's `times_from` floors the offered days, the
    link carries a date query, and the hospitable line drops; none of it
    changes a call that doesn't pass `not_before`/`hospitable=False`."""
    monday_only = parse_ranges({"2026-10-12": team["2026-10-12"]})
    check("pick_days with no not_before: unchanged (the Oct 9/12/13 window from the main selftest)",
          pick_days(parse_ranges(team), now) == pick_days(parse_ranges(team), now, not_before=None))
    check("not_before after the 20h cutoff (deliver_by Oct 13): Oct 9 and Oct 12 are dropped",
          [d["date"] for d in pick_days(parse_ranges(team), now, not_before=date(2026, 10, 13))]
          == ["2026-10-13", "2026-10-14"])
    check("not_before earlier than now+20h changes nothing: still never before the 20h cutoff",
          pick_days(monday_only, now, not_before=date(2026, 10, 1))
          == pick_days(monday_only, now, not_before=None))
    check("not_before as a 'YYYY-MM-DD' string works the same as a date",
          pick_days(parse_ranges(team), now, not_before="2026-10-13")
          == pick_days(parse_ranges(team), now, not_before=date(2026, 10, 13)))

    class FakeHttp:
        def __init__(self, answers):
            self.answers, self.calls = list(answers), []

        def call(self, method, url, *, body=None, headers=None, timeout=30):
            self.calls.append(url)
            return self.answers.pop(0)

    http = FakeHttp([(200, {"status": "success", "data": team})])
    floored = Cal(http).days({"team": "nairon-ai", "event": "nairon-demo-call"}, now, not_before=date(2026, 10, 13))
    check("Cal.days(not_before=...): fetches from the later day (Oct 13, not today Oct 8), and the result "
          "still floors to it",
          "start=2026-10-13" in http.calls[0] and [d["date"] for d in floored] == ["2026-10-13", "2026-10-14"])

    link = "https://cal.com/team/nairon-ai/nairon-demo-call"
    check("dated_link: the exact query PROBE-0 line 5 checked by hand",
          dated_link(link, date(2026, 10, 30)) == link + "?month=2026-10&date=2026-10-30"
          and dated_link(link, "2026-10-30T00:00:00Z") == link + "?month=2026-10&date=2026-10-30"
          and dated_link(link, None) == link and dated_link("", date(2026, 10, 30)) == "")
    check("dated_link degrades gracefully on an unparseable day (a display nicety: never crash the caller)",
          dated_link(link, "garbage") == link)
    try:
        pick_days(parse_ranges(team), now, not_before="garbage")
        pick_days_raised = ""
    except ValueError as e:
        pick_days_raised = str(e)
    check("pick_days rejects an unparseable not_before LOUDLY instead of silently treating it as None "
          "(a magnet thread's times_from is a hard promise, §3.14; a swallowed bad value could offer an "
          "earlier time than promised)",
          "garbage" in pick_days_raised)
    http2 = FakeHttp([(200, {"status": "success", "data": team})])
    try:
        Cal(http2).days({"team": "nairon-ai", "event": "nairon-demo-call"}, now, not_before="garbage")
        cal_days_raised = ""
    except ValueError as e:
        cal_days_raised = str(e)
    check("Cal.days rejects an unparseable not_before LOUDLY too, before it ever calls /v2/slots "
          "(no wasted read, no silent fallback)",
          "garbage" in cal_days_raised and http2.calls == [])

    days = pick_days(parse_ranges(team), now)
    check("block/block_text default hospitable=True: byte-identical to the plain call (outside a magnet thread)",
          block(days, link) == block(days, link, hospitable=True)
          and block_text([day_label(d) for d in days], link) == block_text([day_label(d) for d in days], link,
                                                                           hospitable=True))
    check("hospitable=False drops the 'send me your calendar link' line only, keeping the rest",
          HOSPITABLE_LINE not in block(days, link, hospitable=False)
          and block(days, link, hospitable=False).startswith(ASK_LINE)
          and block(days, link, hospitable=False) + "\n\n" + HOSPITABLE_LINE == block(days, link))
    check("hospitable=False with no days at all: just the link, no hospitable line",
          block([], link, hospitable=False) == f"Grab any time that works here: {link}")
    check("first_offered_start is unchanged by any of this: it just reads the offered record",
          first_offered_start(offered_record(days, {"team": "nairon-ai", "event": "nairon-demo-call"}, link,
                                             lane="sales", at=now)) == datetime(2026, 10, 9, 12, 30,
                                                                                tzinfo=timezone.utc))


def _booking_sends_checks(check, r, team: dict, now: datetime) -> None:
    """2026-10-09 booking-sends: rounded starts, nothing before 8am in the
    lead's zone, the lead's zone from the CRM, a refused slot cut out, what
    reads as "taken", guests, the block from its labels."""
    def labels(ranges, lead_tz=TZ):
        return [day_label(d) for d in pick_days(parse_ranges(ranges), now, lead_tz=lead_tz)]

    podcast = {"2026-10-12": [r("2026-10-12", s, e) for s, e in (
        ("08:40", "09:00"), ("09:00", "09:20"), ("11:40", "12:00"), ("12:00", "12:20"),
        ("12:20", "12:40"), ("12:40", "13:00"))]}
    check("rounding: 8:40 -> 9, 11:40am -> 12pm (20-min slots), labels on :00/:30 only",
          labels(podcast) == ["Mon Oct 12, 9-9:20am or 12-1pm ET"])
    team_az = {**team, "2026-10-15": [r("2026-10-15", "13:00", "13:30")]}
    check("an Arizona lead (UTC-7, ET-3 in October): Fri 8:30-10am ET (5:30-7am theirs), Tue and Wed "
          "10-10:30am ET dropped, Mon loses 8:30-10am only; a later day fills in for the emptied ones",
          labels(team_az, "America/Phoenix") == ["Mon Oct 12, 11:30am-3pm or 4-4:30pm ET",
                                                 "Thu Oct 15, 1-1:30pm ET"])
    wide = {"2026-10-12": [r("2026-10-12", "08:30", "15:00")]}
    check("a window that starts before 8am theirs starts at 8am theirs: 8:30am-3pm ET -> 11am-3pm ET (AZ "
          "and PT: 8am theirs is 11am ET), 9am-3pm ET (CT), unchanged for ET",
          labels(wide, "America/Phoenix") == ["Mon Oct 12, 11am-3pm ET"]
          and labels(wide, "America/Los_Angeles") == ["Mon Oct 12, 11am-3pm ET"]
          and labels(wide) == ["Mon Oct 12, 8:30am-3pm ET"]
          and labels(wide, "America/Chicago") == ["Mon Oct 12, 9am-3pm ET"])
    check("an unknown zone never drops anything (read as ET)", labels(wide, "Mars/Olympus") == labels(wide))
    check("lead_zone: the dev fixture's company location, Attio's person-first shape, full state names, "
          "a non-US country and nothing at all read ET",
          lead_zone({"company": {"location": "Phoenix, AZ"}}) == "America/Phoenix"
          and lead_zone({"person": {"primary_location": "Tucson, Arizona, US"},
                         "company": {"primary_location": "Columbus, OH, US"}}) == "America/Phoenix"
          and lead_zone({"company": {"primary_location": "Austin, TX, US"}}) == "America/Denver"
          and lead_zone({"company": {"primary_location": "Atlanta, GA, US"}}) == "America/New_York"
          and lead_zone({"company": {"primary_location": "Toronto, ON, CA"}}) == TZ
          and lead_zone({"company": {"location": "Washington, DC"}}) == "America/New_York"
          and lead_zone({}) == TZ and lead_zone(None) == TZ)
    monday = parse_ranges({"2026-10-12": team["2026-10-12"]})
    refused = to_utc("2026-10-12T09:00", TZ)
    check("a refused 9:00 (30-min slots) is cut out of the fresh ranges: 8:30-9am or 9:30-10am",
          [range_label(s, e) for s, e in day_spans(without(monday, refused), date(2026, 10, 12))][:2]
          == ["8:30-9am", "9:30-10am"])
    off_grid = to_utc("2026-10-12T12:15", TZ)
    check("a refused 12:15 drops both slots it would overlap (12:00-12:30 and 12:30-1pm)",
          [range_label(s, e) for s, e in day_spans(without(monday, off_grid), date(2026, 10, 12))]
          == ["8:30-10am", "11:30am-12pm", "1-3pm", "4-4:30pm"]
          and without(monday, to_utc("2026-10-12T15:30", TZ)) == monday)
    check("taken = a 409, or Cal.com's 'already has booking' (user or team); out of bounds, pending, "
          "a bad field are not",
          is_taken(409, {}) and is_taken(400, {"error": "User either already has booking at this time or "
                                                         "is not available"})
          and is_taken(400, {"error": "One of the hosts either already has booking at this time or is not "
                                      "available"})
          and not is_taken(400, {"error": "The event type can't be booked at the \"start\" time provided."})
          and not is_taken(201, {"status": "pending"}) and not is_taken(400, {}))

    class OneAnswer:
        def __init__(self, answer):
            self.answer = answer

        def call(self, method, url, *, body=None, headers=None, timeout=30):
            return self.answer

    refusal = Cal(OneAnswer((400, {"status": "error", "error": {
        "code": "BadRequestException",
        "message": "User either already has booking at this time or is not available"}}))).book({})
    check("Cal.book carries Cal.com's error message on a refusal",
          refusal[0] is False and refusal[2] == 400 and is_taken(refusal[2], refusal[1]))
    body = booking_body({"user": "luka-eric-vuqogn", "event": "podcast-guest-call"}, refused,
                        name="Bob Smith", email="bob@acme.com", tz=TZ, metadata={},
                        guests=["dana@acme.com", "bob@acme.com"])
    check("booking body: a colleague is the attendee, the lead a guest (never the attendee twice)",
          body["attendee"]["email"] == "bob@acme.com" and body["guests"] == ["dana@acme.com"]
          and "guests" not in booking_body({"user": "x", "event": "y"}, refused, name="a", email="a@b.c",
                                           tz=TZ, metadata={}))
    days = pick_days(parse_ranges(team), now)
    link = "https://cal.com/x"
    offered = offered_record(days, {"user": "x", "event": "y"}, link, lane="podcast", at=now,
                             lead_tz="America/Phoenix")
    check("block_text from the stored labels is the block exactly; offered keeps lead_tz; first start",
          block_text([d["label"] for d in offered["days"]], link) == block(days, link)
          and offered["lead_tz"] == "America/Phoenix"
          and first_offered_start(offered) == to_utc("2026-10-09T08:30", TZ)
          and first_offered_start({}) is None)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--selftest", action="store_true")
    args = parser.parse_args(argv)
    if args.selftest:
        return 0 if not selftest() else 1
    parser.print_help()
    return 1


if __name__ == "__main__":
    sys.exit(main())
