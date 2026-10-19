"""
The state-to-IANA timezone lookup for the LinkedIn engine's governor
(`context/process/12-linkedin-engine-prd.md` §2.3, §7.5). This lookup does
not exist anywhere else in the repo (second-pass review G1) — this module
is the source of truth; `tools/linkedin/convex/timezones.ts` is its tested
mirror (`tools/CLAUDE.md`: Python first, TypeScript mirrors).

**Why this exists at all.** Both humans run their seats from Dubai. §2.3's
business-hours gate is three rules, cited here as (a), (b), (c):

  (a) writes happen only inside the intersection of the campaign's own
      recipient-local send window and the seat's sanity range;
  (b) the campaign window defaults to recipient-local 09:00-17:00 Mon-Fri
      when the campaign leaves it blank, and the seat's sanity range is a
      fixed 07:00-23:00 in the seat's own zone (widened 2026-10-19 to
      07:00-02:00 the next morning, one seat day; convex/timezones.ts
      SEAT_SANITY and seatDayKey);
  (c) an empty intersection holds that row with a visible reason and NEVER
      widens either side to manufacture an overlap (F5, decisions.md
      2026-09-17 19:40).

Rule (a) needs the recipient's own IANA zone, which the enrollment order
derives from the account's US state at dispatch time — that derivation is
this module.

**Why America/Los_Angeles is the default.** §7.5's worked feasibility table
(computed for a Dubai seat, seat sanity 07:00-23:00, recipient window
09:00-17:00) shows every continental-US cohort sendable, Pacific narrowest
at 2-3 usable hours. Because Pacific is the cohort with the LATEST local
start, America/Los_Angeles is provably the zone that puts a recipient's own
09:00-17:00 window latest relative to every other continental cohort's —
so treating an unknown-state lead as Pacific is the choice least likely to
send outside that lead's real business hours, whatever their true state
turns out to be. That proof holds only across the continental US, which is
why a non-US or unresolved country is refused rather than defaulted.

**Flagged and counted, never refused.** A missing or unmappable US state
returns the default zone with `source='default'` rather than raising —
refusing would silently drop every lead whose company record has no
enriched location. The caller MUST persist `recipientTzSource` on the
enrollment order so the daily report can count how many recipients per
campaign are running on the default rather than a real state
(§7.5: "we are under-serving the west coast" as a number, not a
suspicion).
"""
from __future__ import annotations

DEFAULT_ZONE = 'America/Los_Angeles'

# Two-letter USPS code -> IANA zone, all 50 states plus DC, one per line so
# `tools/linkedin/test_timezones.py` and its TypeScript mirror can both be
# read as a flat table. Split states (see SPLIT_STATES below) resolve to
# their WESTERNMOST zone: westernmost starts the recipient's window later,
# and the opposite choice can send at 08:00 their time.
STATE_TO_IANA: dict[str, str] = {
    'AL': 'America/Chicago',
    'AK': 'America/Adak',
    'AZ': 'America/Phoenix',
    'AR': 'America/Chicago',
    'CA': 'America/Los_Angeles',
    'CO': 'America/Denver',
    'CT': 'America/New_York',
    'DE': 'America/New_York',
    'DC': 'America/New_York',
    'FL': 'America/Chicago',
    'GA': 'America/New_York',
    'HI': 'Pacific/Honolulu',
    'ID': 'America/Los_Angeles',
    'IL': 'America/Chicago',
    'IN': 'America/Chicago',
    'IA': 'America/Chicago',
    'KS': 'America/Denver',
    'KY': 'America/Chicago',
    'LA': 'America/Chicago',
    'ME': 'America/New_York',
    'MD': 'America/New_York',
    'MA': 'America/New_York',
    'MI': 'America/Chicago',
    'MN': 'America/Chicago',
    'MS': 'America/Chicago',
    'MO': 'America/Chicago',
    'MT': 'America/Denver',
    'NE': 'America/Denver',
    'NV': 'America/Los_Angeles',
    'NH': 'America/New_York',
    'NJ': 'America/New_York',
    'NM': 'America/Denver',
    'NY': 'America/New_York',
    'NC': 'America/New_York',
    'ND': 'America/Denver',
    'OH': 'America/New_York',
    'OK': 'America/Chicago',
    'OR': 'America/Los_Angeles',
    'PA': 'America/New_York',
    'RI': 'America/New_York',
    'SC': 'America/New_York',
    'SD': 'America/Denver',
    'TN': 'America/Chicago',
    'TX': 'America/Denver',
    'UT': 'America/Denver',
    'VT': 'America/New_York',
    'VA': 'America/New_York',
    'WA': 'America/Los_Angeles',
    'WV': 'America/New_York',
    'WI': 'America/Chicago',
    'WY': 'America/Denver',
}

# The fifteen states whose real geography spans two zones. Each is pinned
# above to its westernmost zone. Arizona is a real IANA zone with no
# daylight saving (America/Phoenix) — NEVER a fixed UTC offset, because a
# fixed offset silently drifts wrong the moment any neighboring logic
# assumes DST exists.
SPLIT_STATES: frozenset[str] = frozenset({
    'AK', 'AZ', 'FL', 'ID', 'IN', 'KS', 'KY', 'MI', 'NE', 'NV',
    'ND', 'OR', 'SD', 'TN', 'TX',
})

# Full state name (any case) -> two-letter code, for normalize_state.
_NAME_TO_CODE: dict[str, str] = {
    'alabama': 'AL', 'alaska': 'AK', 'arizona': 'AZ', 'arkansas': 'AR',
    'california': 'CA', 'colorado': 'CO', 'connecticut': 'CT',
    'delaware': 'DE', 'district of columbia': 'DC', 'florida': 'FL',
    'georgia': 'GA', 'hawaii': 'HI', 'idaho': 'ID', 'illinois': 'IL',
    'indiana': 'IN', 'iowa': 'IA', 'kansas': 'KS', 'kentucky': 'KY',
    'louisiana': 'LA', 'maine': 'ME', 'maryland': 'MD',
    'massachusetts': 'MA', 'michigan': 'MI', 'minnesota': 'MN',
    'mississippi': 'MS', 'missouri': 'MO', 'montana': 'MT',
    'nebraska': 'NE', 'nevada': 'NV', 'new hampshire': 'NH',
    'new jersey': 'NJ', 'new mexico': 'NM', 'new york': 'NY',
    'north carolina': 'NC', 'north dakota': 'ND', 'ohio': 'OH',
    'oklahoma': 'OK', 'oregon': 'OR', 'pennsylvania': 'PA',
    'rhode island': 'RI', 'south carolina': 'SC', 'south dakota': 'SD',
    'tennessee': 'TN', 'texas': 'TX', 'utah': 'UT', 'vermont': 'VT',
    'virginia': 'VA', 'washington': 'WA', 'west virginia': 'WV',
    'wisconsin': 'WI', 'wyoming': 'WY',
}

_VALID_US_COUNTRIES = frozenset({
    'US', 'USA', 'UNITED STATES', 'UNITED STATES OF AMERICA',
})


class TimezoneRefused(Exception):
    """A recipient the timezone lookup will not resolve: non-US or unknown
    country. The default zone's proof (see module docstring) only holds
    across the continental US, so this is a pre-flight refusal rather than
    a silent default."""


def normalize_state(raw: str | None) -> str | None:
    """Accepts a two-letter USPS code or a full state name, any case, with
    surrounding whitespace. Returns the uppercase code, or None for blank
    or unrecognised input. Never raises."""
    if raw is None:
        return None
    trimmed = raw.strip()
    if not trimmed:
        return None
    upper = trimmed.upper()
    if len(upper) == 2 and upper in STATE_TO_IANA:
        return upper
    return _NAME_TO_CODE.get(trimmed.lower())


def zone_for_state(state: str | None, country: str | None = 'US') -> tuple[str, str]:
    """Returns (iana_zone, source) with source 'state' or 'default'.

    Raises TimezoneRefused for a country that is not US/USA/'United
    States'/'United States of America' (case-insensitive, whitespace
    stripped) or is blank/None — a non-US or unknown-country recipient is a
    pre-flight refusal, because the default's proof only holds across the
    continental US.

    A missing or unmappable state with a US country returns
    (DEFAULT_ZONE, 'default') — flagged and counted by the caller via
    recipientTzSource, never refused: refusing would silently drop every
    lead whose company has no enriched location.
    """
    normalized_country = (country or '').strip().upper()
    if normalized_country not in _VALID_US_COUNTRIES:
        raise TimezoneRefused(
            f'unsupported or missing country: {country!r}'
        )
    code = normalize_state(state)
    if code is None:
        return (DEFAULT_ZONE, 'default')
    return (STATE_TO_IANA[code], 'state')
