"""
Every shared dataclass and lookup table for tools/planner lives here, and
nothing else does — U2 (accounts/fill) and U3 (route/research/CLI) import
from this module rather than defining their own shapes, the same contract
`tools/finder/models.py` sets for its own package (see that module's
docstring for why: one `PersonPick` built by the fill node must be the exact
object the route node reads).

Do NOT define an account cap here: `ACCOUNT_CAP` already lives in
`tools.ingest.account_state` (imported by `screen.py` too), and a second
constant would drift the moment one of the two was edited without the other.

Every dataclass that becomes a ledger row exposes a `ledger_id` property,
because `tools.ingest.ledger.row_id` looks for that attribute before it will
track a row at all — an object with no `ledger_id` is unidentifiable to the
ledger and raises `LedgerError`.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime

from tools.ingest.account_state import ACCOUNT_CAP  # noqa: F401  (re-exported for callers)
from tools.ingest.attio import Attio

LANES = ('podcast', 'mentorship', 'sales', 'content')

# The two channels a lane can send through (11-linkedin-heyreach.md,
# decisions.md 2026-09-16 18:16). `Email` stays the default everywhere a
# channel isn't recorded yet (an old plan doc, a fixture predating this
# package) — never guessed as `LinkedIn`.
CHANNELS = ('Email', 'LinkedIn')
LINKEDIN = 'LinkedIn'
LINKEDIN_ACCOUNT_CAP = 2      # decisions.md: 2 people per account per 14 days on LinkedIn
CHANNEL_WINDOW_DAYS = 14      # decisions.md: one channel per person per 14 days

# Sentinel `channel` value `fill.choose_slice` returns when NO (lane,
# channel) pair for a candidate is both budgeted AND routable, but at
# least one pair still has budget left — never a real channel, never a
# dict key, never written to a person or a plan doc. It exists so
# `fill.fill_account` can tell "nothing to spend on, spend nothing"
# apart from the honest "budget is simply exhausted" case (which still
# falls through to `LaneBudget.take` and stops `fill:no_lane_demand`,
# unchanged): a candidate that reaches `fill_account` with this channel
# is stopped immediately as `fill:no_route`, before it can take budget or
# an account-cap slot for a pick nothing can ever route (2026-09-17 fix —
# the fallback used to silently default to `('<lane>', 'Email')`, which
# `budget.take` would then happily succeed on whenever Email still had
# demand, even though no Email row was actually live).
NO_ROUTE = '__no_route__'


def lane_key(channel: str, lane: str) -> str:
    """THE key for lane demand, budgets, executed counts and KPI state from
    now on — a bare lane string must never be used as one of those dict
    keys again. Email 'podcast' and LinkedIn 'podcast' are two different
    lanes with two different P/E cells on the sheet and two different
    budgets; folding them onto one key would let one channel silently
    spend the other's demand."""
    return f'{channel}:{lane}'


# Column A labels on the month tab -> lane. `None` means "a real row we
# deliberately drop" (Partnerships, decisions.md 2026-09-14). Extended
# additively (2026-09-16) with the LinkedIn block's four rows — same lane
# names, a different channel (`SHEET_CHANNEL_ROWS`, below) and a different
# P/E cell on the sheet.
SHEET_LANE_ROWS = {
    'Podcast': 'podcast', 'Mentorship': 'mentorship', 'Sales': 'sales',
    'Content advice': 'content', 'Partnerships': None,
    'Podcast LinkedIn': 'podcast', 'Mentorship LinkedIn': 'mentorship',
    'Sales LinkedIn': 'sales', 'Content LinkedIn': 'content',
}

# Column A labels on the month tab -> channel. Only the four LinkedIn block
# rows are LinkedIn; every other label (including one this map has never
# heard of) defaults to Email — a NEW map, kept separate from
# `SHEET_LANE_ROWS`, so that map's value stays a plain lane string rather
# than becoming a `(lane, channel)` tuple everywhere it's already read.
SHEET_CHANNEL_ROWS = {
    'Podcast LinkedIn': 'LinkedIn', 'Mentorship LinkedIn': 'LinkedIn',
    'Sales LinkedIn': 'LinkedIn', 'Content LinkedIn': 'LinkedIn',
}

# 'Total'/'' were already never ledger units; 'LinkedIn' (the section label,
# column A only) and 'LinkedIn total' join them (2026-09-16) — the blank
# row between the email block and the LinkedIn section label already reads
# as label `''` and was covered already.
IGNORED_SHEET_ROWS = ('Total', '', 'LinkedIn', 'LinkedIn total')

# The Campaigns tab's `Status` column (Luka, 2026-09-30) — it replaced the
# old TRUE/FALSE `live` column. Only a Live row ever routes; Planning and
# Archived never do.
STATUS_LIVE = 'Live'
STATUS_PLANNING = 'Planning'
STATUS_ARCHIVED = 'Archived'


def parse_status(raw) -> str:
    """Normalise one `Status` cell: trimmed, case-insensitive. `'live'` ->
    Live; anything starting `archiv` or `archiev` -> Archived (the live tab
    literally says `'Archieved'`); `'planning'`, blank, or anything else ->
    Planning, so an unrecognised value can never route. The raw cell text
    is kept on the row (`CampaignRow.status_raw`) so a report can show it."""
    text = str(raw or '').strip().lower()
    if text == 'live':
        return STATUS_LIVE
    if text.startswith(('archiv', 'archiev')):
        return STATUS_ARCHIVED
    return STATUS_PLANNING


SENDABLE_VERIFICATION = ('Verified', 'Catch-all')   # decisions.md: catch-all is sendable
BENCH_MAX_AGE_DAYS = 30                              # decisions.md: re-verify anything older
CATCH_ALL_PER_ACCOUNT = 1                            # decisions.md: one per account per cycle
EXPECTED_EMAILABLE_PER_ACCOUNT = 2.6                 # 04-decision-layer.md node 1, reporting only

# The lanes each level can be filled into, in fill-preference order
# (`fill.choose_slice` takes the first one with demand, a routable row and
# no slice collision at the account). Luka's 2026-09-30 plan: C-suite gets
# all four lanes, the leasing head sales + podcast, managers and agents
# sales + content. Per-level percentages are NOT modelled here: the
# planner sheet's per-lane P numbers decide volume.
LANE_FOR_LEVEL = {
    'L4': ('sales', 'podcast', 'mentorship', 'content'),
    'L3': ('sales', 'podcast'),
    'L2': ('sales', 'content'),
    'L1': ('sales', 'content'),
}

# Levels whose rows never filter on the person's function (Luka,
# 2026-09-30: "C-suite, including COOs" — our data files executives under
# function Ops while the C-suite rows say Department Leasing). On an L4 row
# the Department describes what the campaign is about, not who receives it.
ANY_FUNCTION_LEVELS = ('L4',)

# Persona is REPORTING ONLY since 2026-10-04: the Campaigns tab's persona
# column is a description and never filters routing (`route._row_applies`).
PERSONA_FOR_LEVEL = {'L4': 'Owner', 'L3': 'Department Head', 'L2': 'Manager', 'L1': None}
PERSONA_OVERRIDE = {('L2', 'Maintenance'): 'Supervisor'}


def persona_for(level: str | None, function: str | None) -> str | None:
    """`PERSONA_OVERRIDE` first (a specific function at a level beats the
    level's default persona — the Maintenance L2 Supervisor case), then
    `PERSONA_FOR_LEVEL`, else `None`. Carried on a pick for reports only;
    routing never compares it."""
    if level is None:
        return None
    override = PERSONA_OVERRIDE.get((level, function))
    if override is not None:
        return override
    return PERSONA_FOR_LEVEL.get(level)


def parse_slice(value: str | None) -> tuple[str | None, str | None, str | None]:
    """`'Ops/L3/sales'` -> `('Ops', 'L3', 'sales')`. Fewer than 3 tokens ->
    `None` for the missing tail. This is the exact shape `enrich.slice_for_row`
    / `schema.slice_for` write (`f'{function}/{level}/{approach}'`), so a
    slice read back off a person record parses cleanly here."""
    if not value:
        return (None, None, None)
    tokens = value.split('/')[:3]
    while len(tokens) < 3:
        tokens.append(None)
    return tuple(tokens)  # type: ignore[return-value]


def active_from(record: dict, slug: str) -> date | None:
    """The `active_from` timestamp of the FIRST value entry of
    `record['values'][slug]`, parsed as a date from its first 10 characters;
    `None` when absent or unparseable.

    This is the ONLY source of "when was this email verified" — there is no
    verification-date attribute in Attio, and every value entry carries
    `active_from` (verified live 2026-09-15 on a real people record). The
    30-day bench-age rule reads `active_from(person, 'email_verification')`.
    """
    entries = (record.get('values') or {}).get(slug) or []
    if not entries:
        return None
    raw = entries[0].get('active_from')
    if not raw:
        return None
    text = str(raw)[:10]
    try:
        return datetime.strptime(text, '%Y-%m-%d').date()
    except ValueError:
        return None


@dataclass(frozen=True)
class Demand:
    lane: str
    label: str
    planned: int
    executed: int
    row: int            # 1-based sheet row
    p_col: str           # 'AD'
    e_col: str           # 'AE'
    channel: str = 'Email'   # 'Email' or 'LinkedIn' (SHEET_CHANNEL_ROWS)

    @property
    def ledger_id(self) -> str:
        # Labels are already unique across the whole tab ('Podcast' vs
        # 'Podcast LinkedIn' are two distinct column-A strings), so the
        # label alone is still a safe ledger id — no channel prefix needed.
        return f'lane:{self.label}'


@dataclass(frozen=True)
class CampaignRow:
    name: str
    campaign_id: str
    niche: str
    sub_niches: tuple[str, ...]
    target_level: str
    persona: str
    employee_range: str
    use_case: str
    required_vars: tuple[str, ...]
    status: str                                   # 'Live' / 'Planning' / 'Archived' (parse_status)
    approach: str
    function: str | None
    row: int
    channel: str = 'Email'                       # `channel` column, verbatim
    variant: str | None = None                    # 'note' / 'no-note', LinkedIn rows only
    target_levels: tuple[str, ...] = ()           # `target_level` column, comma-split
    personas: tuple[str, ...] = ()                # `persona` column, comma-split (description only)
    status_raw: str = ''                          # the `Status` cell as typed, for reports
    # Why this row's NAME disagrees with its `Approach` / `copy-angle`
    # columns ('' when they agree). Set by `sheet.read_campaigns` on Live
    # and Planning email rows only. A row with a mismatch never routes
    # (`route:row_name_mismatch`): dispatch's re-touch memory and the copy
    # doc both key on the name, so a name that says one thing while the
    # columns say another would route people under the wrong use case.
    name_mismatch: str = ''

    @property
    def live(self) -> bool:
        """Status is Live. Derived from `status`, never stored — Planning and
        Archived never route. A Live row with a `name_mismatch` is still
        `live` (the tab says so) but routes nobody."""
        return self.status == STATUS_LIVE

    @property
    def ledger_id(self) -> str:
        return f'campaign-row:{self.row}'


@dataclass(frozen=True)
class AccountPick:
    record_id: str
    name: str
    domain: str | None
    employee_range: str | None
    sub_niches: tuple[str, ...]
    view: object                 # tools.ingest.account_state.AccountView
    last_touch: date | None
    benched_emailable: int
    distinct_slices: int
    company: dict
    people: tuple[dict, ...]
    enrollments: tuple[dict, ...]
    # The account's FILLABLE bench, capped at ACCOUNT_CAP (4): min(4, Verified
    # count) + a 1-slot catch-all bonus only when the company itself is a
    # known catch-all domain (`accounts._fillable_bench`, 2026-09-15, cohort
    # dry 3). Defaults to 0 so the many hand-built `AccountPick`s in
    # `test_accounts_fill.py` (which never rank accounts) don't need to pass
    # it; `pick_accounts` and `pick_cohort` always set the real value.
    fillable: int = 0

    @property
    def ledger_id(self) -> str:
        return self.record_id

    def to_dict(self) -> dict:
        """JSON-safe primitives only — never the raw `company`/`people`/
        `enrollments`/`view` objects, which is what `<date>-plan.json`
        actually serialises."""
        return {
            'record_id': self.record_id,
            'name': self.name,
            'domain': self.domain,
            'employee_range': self.employee_range,
            'sub_niches': list(self.sub_niches),
            'state': getattr(self.view, 'state', None),
            # The account's CURRENT sweep_state, straight off Attio — kept in
            # the plan snapshot so `writeback.apply_sweep_state` can tell
            # "already In sequence" from "needs the write" without a second
            # Attio read (see writeback.py's module docstring).
            'sweep_state': Attio.value(self.company, 'sweep_state') if self.company else None,
            'last_touch': self.last_touch.isoformat() if self.last_touch else None,
            'benched_emailable': self.benched_emailable,
            'distinct_slices': self.distinct_slices,
            'fillable': self.fillable,
        }


@dataclass(frozen=True)
class PersonPick:
    record_id: str
    account_id: str
    name: str
    email: str
    verification: str
    verified_on: date | None
    slice: str
    function: str
    level: str
    persona: str | None
    employee_range: str | None
    sub_niches: tuple[str, ...]
    lane: str
    tried_use_cases: frozenset[str]
    person: dict
    company: dict
    slice_derived: bool = False  # slice computed at fill time, not read off the record
    channel: str = 'Email'       # 'Email' or 'LinkedIn' — this pick's chosen provider
    linkedin: str | None = None  # the person's LinkedIn URL, as read (LinkedIn picks only)

    @property
    def ledger_id(self) -> str:
        return self.record_id

    def to_dict(self) -> dict:
        """JSON-safe primitives only — never the raw `person`/`company`
        objects, which is what `<date>-plan.json` actually serialises.
        `channel` is read by dispatch out of the plan doc via routing.json;
        `linkedin` lets a downstream reader see the URL a LinkedIn lead
        needs without re-fetching the person record."""
        return {
            'slice_derived': self.slice_derived,
            'record_id': self.record_id,
            'account_id': self.account_id,
            'name': self.name,
            'email': self.email,
            'verification': self.verification,
            'verified_on': self.verified_on.isoformat() if self.verified_on else None,
            'slice': self.slice,
            'function': self.function,
            'level': self.level,
            'persona': self.persona,
            'employee_range': self.employee_range,
            'sub_niches': list(self.sub_niches),
            'lane': self.lane,
            'channel': self.channel,
            'linkedin': self.linkedin,
            'tried_use_cases': sorted(self.tried_use_cases),
        }


@dataclass(frozen=True)
class Routed:
    pick: PersonPick
    campaign_ids: tuple[str, ...]
    use_cases: tuple[str, ...]
    required_vars: tuple[str, ...]
    channel: str = 'Email'

    @property
    def ledger_id(self) -> str:
        return self.pick.record_id
