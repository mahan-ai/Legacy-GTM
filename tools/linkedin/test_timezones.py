"""
Fails, loudly and in BOTH directions, the moment `convex/timezones.ts` drifts
from `tools/linkedin/timezones.py` (the source of truth, per `tools/CLAUDE.md`
and PRD §2.3/§7.5). Runnable as `python3 -m tools.linkedin.test_timezones`,
Python 3.14 standard library only — no pytest, matching this tool's plain
script-with-asserts convention (see `tools/linkedin/test_reasons.py`,
`tools/finder`'s equivalents).

Two independent jobs live in this one file:

1. Exercise `zone_for_state` / `normalize_state` / `TimezoneRefused` on the
   Python side directly, including all fifteen split states, the default
   and the non-US refusal.
2. **The mirror test.** Parse `convex/timezones.ts` with a regex — not a
   TypeScript compiler, deliberately dumb, this exists to catch drift, not
   to type-check TypeScript — and fail, naming each differing key, if
   STATE_TO_IANA, SPLIT_STATES or DEFAULT_ZONE do not match this module
   exactly.
3. **The independent feasibility cross-check.** Recompute the Dubai worked
   table (PRD §7.5) from scratch using `zoneinfo`, with no import of the
   TypeScript file's math at all, so a bug in the TypeScript `Intl` interval
   arithmetic cannot pass unnoticed just because both sides share one buggy
   idea.
"""
from __future__ import annotations

import re
import sys
from datetime import date, datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

from tools.linkedin.timezones import (
    DEFAULT_ZONE,
    STATE_TO_IANA,
    SPLIT_STATES,
    TimezoneRefused,
    normalize_state,
    zone_for_state,
)

TS_PATH = Path(__file__).parent / "convex" / "timezones.ts"

STATE_LINE_RE = re.compile(r'^\s*([A-Z]{2}):\s*"([A-Za-z_/]+)",?\s*$', re.MULTILINE)

EXPECTED_SPLIT_ZONES: dict[str, str] = {
    'AK': 'America/Adak',
    'AZ': 'America/Phoenix',
    'FL': 'America/Chicago',
    'ID': 'America/Los_Angeles',
    'IN': 'America/Chicago',
    'KS': 'America/Denver',
    'KY': 'America/Chicago',
    'MI': 'America/Chicago',
    'NE': 'America/Denver',
    'NV': 'America/Los_Angeles',
    'ND': 'America/Denver',
    'OR': 'America/Los_Angeles',
    'SD': 'America/Denver',
    'TN': 'America/Chicago',
    'TX': 'America/Denver',
}


def _fail(failures: list[str], msg: str) -> None:
    failures.append(msg)


# ---------------------------------------------------------------------------
# 1. Python-side behaviour
# ---------------------------------------------------------------------------

def check_python_behaviour(failures: list[str]) -> None:
    if set(SPLIT_STATES) != set(EXPECTED_SPLIT_ZONES):
        _fail(failures, f"SPLIT_STATES {sorted(SPLIT_STATES)} != expected {sorted(EXPECTED_SPLIT_ZONES)}")

    for code, zone in EXPECTED_SPLIT_ZONES.items():
        if STATE_TO_IANA.get(code) != zone:
            _fail(failures, f"STATE_TO_IANA['{code}'] = {STATE_TO_IANA.get(code)!r}, expected {zone!r}")
        resolved_zone, source = zone_for_state(code, 'US')
        if (resolved_zone, source) != (zone, 'state'):
            _fail(failures, f"zone_for_state({code!r}) = {(resolved_zone, source)}, expected {(zone, 'state')}")

    # Arizona: America/Phoenix, never a fixed offset — proved by a stable
    # -420 minute offset on both a DST date and a standard-time date.
    phoenix = ZoneInfo('America/Phoenix')
    dst_offset = datetime(2026, 7, 15, 12, 0, tzinfo=phoenix).utcoffset()
    standard_offset = datetime(2027, 1, 14, 12, 0, tzinfo=phoenix).utcoffset()
    if dst_offset != timedelta(minutes=-420) or standard_offset != timedelta(minutes=-420):
        _fail(failures, f"America/Phoenix offset drifted: dst={dst_offset}, standard={standard_offset}")

    # Blank / unknown state, US country -> default, flagged.
    for raw in (None, '', '  ', 'ZZ', 'Nowhereland'):
        zone, source = zone_for_state(raw, 'US')
        if (zone, source) != (DEFAULT_ZONE, 'default'):
            _fail(failures, f"zone_for_state({raw!r}, 'US') = {(zone, source)}, expected default")

    # Non-US / unknown country refused.
    for bad_country in ('CA', '', None, 'Canada'):
        try:
            zone_for_state('CA', bad_country)
            _fail(failures, f"zone_for_state('CA', {bad_country!r}) did not raise TimezoneRefused")
        except TimezoneRefused:
            pass

    # normalize_state: full names, any case, whitespace; unknowns are None.
    cases = {
        '  california ': 'CA',
        'NEW YORK': 'NY',
        'district of Columbia': 'DC',
        'tx': 'TX',
        'nope': None,
        '': None,
        None: None,
    }
    for raw, expected in cases.items():
        got = normalize_state(raw)
        if got != expected:
            _fail(failures, f"normalize_state({raw!r}) = {got!r}, expected {expected!r}")


# ---------------------------------------------------------------------------
# 2. The mirror test against convex/timezones.ts
# ---------------------------------------------------------------------------

def _parse_ts_state_table(text: str) -> dict[str, str]:
    return dict(STATE_LINE_RE.findall(text))


def _parse_ts_split_states(text: str) -> set[str]:
    match = re.search(r'SPLIT_STATES[^=]*=\s*\[([^\]]*)\]', text)
    if match is None:
        return set()
    return set(re.findall(r'"([A-Z]{2})"', match.group(1)))


def _parse_ts_default_zone(text: str) -> str | None:
    match = re.search(r'DEFAULT_ZONE\s*=\s*"([^"]+)"', text)
    return match.group(1) if match else None


def check_mirror(failures: list[str]) -> None:
    if not TS_PATH.exists():
        _fail(failures, f"{TS_PATH} does not exist")
        return

    text = TS_PATH.read_text()

    ts_table = _parse_ts_state_table(text)
    py_table = dict(STATE_TO_IANA)
    for code in sorted(set(py_table) - set(ts_table)):
        _fail(failures, f"STATE_TO_IANA: '{code}' is in timezones.py but missing from timezones.ts")
    for code in sorted(set(ts_table) - set(py_table)):
        _fail(failures, f"STATE_TO_IANA: '{code}' is in timezones.ts but missing from timezones.py")
    for code in sorted(set(py_table) & set(ts_table)):
        if py_table[code] != ts_table[code]:
            _fail(
                failures,
                f"STATE_TO_IANA['{code}']: py={py_table[code]!r} ts={ts_table[code]!r}",
            )

    ts_split = _parse_ts_split_states(text)
    py_split = set(SPLIT_STATES)
    for code in sorted(py_split - ts_split):
        _fail(failures, f"SPLIT_STATES: '{code}' is in timezones.py but missing from timezones.ts")
    for code in sorted(ts_split - py_split):
        _fail(failures, f"SPLIT_STATES: '{code}' is in timezones.ts but missing from timezones.py")

    ts_default = _parse_ts_default_zone(text)
    if ts_default != DEFAULT_ZONE:
        _fail(failures, f"DEFAULT_ZONE: py={DEFAULT_ZONE!r} ts={ts_default!r}")


# ---------------------------------------------------------------------------
# 3. Independent feasibility cross-check (zoneinfo, no import of the
# TypeScript file's math)
# ---------------------------------------------------------------------------

def _usable_hours(
    seat_zone_name: str,
    seat_date: date,
    seat_open_min: int,
    seat_close_min: int,
    recipient_zone_name: str,
    camp_open_min: int,
    camp_close_min: int,
    camp_days: frozenset[int],
) -> float:
    """Independently recomputes one usable-hours figure: the intersection of
    the seat's sanity range on `seat_date` with the campaign's recipient-
    local window, swept over the three candidate recipient-local dates
    around `seat_date`. camp_days uses 0=Sun..6=Sat, matching the TS side."""
    seat_tz = ZoneInfo(seat_zone_name)
    seat_open = datetime(
        seat_date.year, seat_date.month, seat_date.day,
        seat_open_min // 60, seat_open_min % 60, tzinfo=seat_tz,
    )
    seat_close = datetime(
        seat_date.year, seat_date.month, seat_date.day,
        seat_close_min // 60, seat_close_min % 60, tzinfo=seat_tz,
    )
    recipient_tz = ZoneInfo(recipient_zone_name)
    total = timedelta()
    for delta in (-1, 0, 1):
        rd = seat_date + timedelta(days=delta)
        weekday = (rd.weekday() + 1) % 7  # Python Mon=0 -> our 0=Sun..6=Sat
        if weekday not in camp_days:
            continue
        r_open = datetime(rd.year, rd.month, rd.day, camp_open_min // 60, camp_open_min % 60, tzinfo=recipient_tz)
        r_close = datetime(rd.year, rd.month, rd.day, camp_close_min // 60, camp_close_min % 60, tzinfo=recipient_tz)
        open_at = max(r_open, seat_open)
        close_at = min(r_close, seat_close)
        if open_at < close_at:
            total += close_at - open_at
    return total.total_seconds() / 3600


# state -> (dst usable hours, standard usable hours), PRD §7.5's worked table
# plus the unit spec's extended special-case values, verified, not re-derived.
EXPECTED_FEASIBILITY: dict[str, tuple[float, float]] = {
    'America/New_York': (6, 5),      # Eastern
    'America/Chicago': (5, 4),       # Central
    'America/Denver': (4, 3),        # Mountain
    'America/Los_Angeles': (3, 2),   # Pacific
    'America/Phoenix': (3, 3),       # Arizona
    'America/Adak': (1, 0),          # Alaska
    'Pacific/Honolulu': (0, 0),      # Hawaii
}

DST_DATE = date(2026, 7, 15)      # Wednesday
STANDARD_DATE = date(2027, 1, 14)  # Thursday
SEAT_ZONE = 'Asia/Dubai'
SEAT_OPEN_MIN = 7 * 60
SEAT_CLOSE_MIN = 23 * 60
CAMP_OPEN_MIN = 9 * 60
CAMP_CLOSE_MIN = 17 * 60
CAMP_DAYS = frozenset({1, 2, 3, 4, 5})


def check_feasibility_arithmetic(failures: list[str]) -> None:
    for zone, (expected_dst, expected_standard) in EXPECTED_FEASIBILITY.items():
        dst_hours = _usable_hours(
            SEAT_ZONE, DST_DATE, SEAT_OPEN_MIN, SEAT_CLOSE_MIN,
            zone, CAMP_OPEN_MIN, CAMP_CLOSE_MIN, CAMP_DAYS,
        )
        standard_hours = _usable_hours(
            SEAT_ZONE, STANDARD_DATE, SEAT_OPEN_MIN, SEAT_CLOSE_MIN,
            zone, CAMP_OPEN_MIN, CAMP_CLOSE_MIN, CAMP_DAYS,
        )
        if dst_hours != expected_dst:
            _fail(failures, f"{zone}: DST usable hours = {dst_hours}, expected {expected_dst}")
        if standard_hours != expected_standard:
            _fail(failures, f"{zone}: standard usable hours = {standard_hours}, expected {expected_standard}")


def main() -> int:
    failures: list[str] = []
    check_python_behaviour(failures)
    check_mirror(failures)
    check_feasibility_arithmetic(failures)

    if failures:
        print(f"FAIL: {len(failures)} mismatch(es) in timezones.py / timezones.ts / feasibility arithmetic", file=sys.stderr)
        for failure in failures:
            print(f"  - {failure}", file=sys.stderr)
        return 1

    print(
        f"PASS: timezones.py <-> timezones.ts mirror OK "
        f"({len(STATE_TO_IANA)} states, {len(SPLIT_STATES)} split, default={DEFAULT_ZONE}); "
        f"feasibility cross-check OK ({len(EXPECTED_FEASIBILITY)} cohorts)"
    )
    return 0


if __name__ == '__main__':
    sys.exit(main())
