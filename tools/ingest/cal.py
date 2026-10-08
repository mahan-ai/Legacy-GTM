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
to 3 days, at most 2 merged ranges a day.

**Bookings** (verified live by the orchestrator 2026-10-08): `POST
/v2/bookings`, header `cal-api-version: 2024-08-13`, no auth; success is a
2xx AND `data.status == "accepted"`, anything else reads as "slot taken".
`POST /v2/bookings/{uid}/cancel` cancels (ops and tests only). /v2/slots can
keep showing a just-booked slot for about a minute, so the POST's own
conflict check is what decides.

Time zones: zoneinfo when the runtime has tzdata, else the US rule for the
mainland zones (`US_ZONES`); an unknown zone is never guessed.

    python3 -m tools.ingest.cal --selftest
"""
from __future__ import annotations

import argparse
import json
import sys
import urllib.parse
from datetime import date, datetime, time as dtime, timedelta, timezone

CAL_API = "https://api.cal.com/v2"
SLOTS_VERSION = "2024-09-04"
BOOKINGS_VERSION = "2024-08-13"
DAYS_AHEAD = 10
MIN_LEAD_HOURS = 20
MAX_DAYS = 3
MAX_RANGES_PER_DAY = 2
TZ = "America/New_York"
TZ_LABEL = "ET"
ASK_LINE = "Would any of these times work for you?"
HOSPITABLE_LINE = ("Or if you'd rather send me your calendar link, I'm happy to book whenever "
                   "works best for you.")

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


def pick_days(ranges: list[tuple[datetime, datetime]], now: datetime, *, tz: str = TZ) -> list[dict]:
    """Up to `MAX_DAYS` days, each with up to `MAX_RANGES_PER_DAY` merged
    ranges, nothing starting before now + 20 h. Local-date grouping in `tz`."""
    cutoff = now + timedelta(hours=MIN_LEAD_HOURS)
    by_day: dict[date, list] = {}
    for start, end in ranges:
        if end is None or start < cutoff:
            continue
        local_start, local_end = to_local(start, tz), to_local(end, tz)
        by_day.setdefault(local_start.date(), []).append((local_start, local_end))
    days = []
    for day in sorted(by_day)[:MAX_DAYS]:
        days.append({"date": day.isoformat(), "ranges": merge(by_day[day])[:MAX_RANGES_PER_DAY]})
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


def block(days: list[dict], link: str, tz_label: str = TZ_LABEL) -> str:
    """The availability block, exactly as Luka asked for it."""
    if not days:
        lead = f"Grab any time that works here: {link}" if link else ""
        return "\n\n".join(p for p in (lead, HOSPITABLE_LINE) if p)
    lines = [ASK_LINE] + [day_label(d, tz_label) for d in days]
    parts = ["\n".join(lines)]
    if link:
        parts.append(f"If not, grab any time here: {link}")
    parts.append(HOSPITABLE_LINE)
    return "\n\n".join(parts)


def offered_record(days: list[dict], cal: dict | None, link: str, *, lane: str | None,
                   at: datetime) -> dict:
    """What we offered, kept in the thread state for booking."""
    return {"lane": lane, "calendar": cal, "link": link, "tz": TZ, "at": at.isoformat(),
            "days": [{"date": d["date"], "label": day_label(d),
                      "ranges": [[s.isoformat(), e.isoformat()] for s, e in d["ranges"]]}
                     for d in days]}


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
                 metadata: dict) -> dict:
    """POST /v2/bookings: `username` for Luka's own events, `teamSlug` for
    the team event."""
    owner = {"teamSlug": cal["team"]} if cal.get("team") else {"username": cal["user"]}
    return {"start": start_utc.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
            "eventTypeSlug": cal["event"], **owner,
            "attendee": {"name": name or email, "email": email, "timeZone": tz or TZ},
            "metadata": {k: str(v)[:200] for k, v in (metadata or {}).items()}}


# ──────────────────────────────────────────────────────────────── client

class CalError(RuntimeError):
    """Transport failure or an unreadable answer (never a booking refusal)."""


class Cal:
    """The three calls, on the reply agent's Http seam."""

    def __init__(self, http) -> None:
        self.http = http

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

    def days(self, cal: dict, now: datetime, tz: str = TZ) -> list[dict]:
        today = to_local(now, tz).date()
        return pick_days(self.ranges(cal, today, today + timedelta(days=DAYS_AHEAD), tz), now, tz=tz)

    def is_free(self, cal: dict, start_utc: datetime, tz: str = TZ) -> bool:
        day = to_local(start_utc, tz).date()
        return any(abs((s - start_utc).total_seconds()) < 1
                   for s, _ in self.ranges(cal, day, day + timedelta(days=1), tz))

    def book(self, body: dict) -> tuple[bool, dict, int]:
        """(accepted, data, http status). Accepted = 2xx and status
        'accepted'; any other answer is a refusal, not an error."""
        try:
            status, data = self.http.call("POST", f"{CAL_API}/bookings", body=body, timeout=30,
                                          headers={"cal-api-version": BOOKINGS_VERSION})
        except Exception as e:
            raise CalError(f"bookings unreachable ({type(e).__name__})") from None
        payload = (data or {}).get("data") if isinstance(data, dict) else None
        payload = payload if isinstance(payload, dict) else {}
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
    check("20-min ranges merge too: 08:40-10:00 -> '8:40-10am'",
          [day_label(d) for d in pick_days(parse_ranges(podcast), now)] == ["Fri Oct 9, 8:40-10am ET"])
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
    print(f"\n{len(failures)} failing check(s)" if failures else "\nall cal checks passed")
    return failures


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
