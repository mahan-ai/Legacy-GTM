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

# Column A labels on the month tab -> lane. `None` means "a real row we
# deliberately drop" (Partnerships, decisions.md 2026-09-14).
SHEET_LANE_ROWS = {
    'Podcast': 'podcast', 'Mentorship': 'mentorship', 'Sales': 'sales',
    'Content advice': 'content', 'Partnerships': None,
}

IGNORED_SHEET_ROWS = ('Total', '')          # never ledger units

SENDABLE_VERIFICATION = ('Verified', 'Catch-all')   # decisions.md: catch-all is sendable
BENCH_MAX_AGE_DAYS = 30                              # decisions.md: re-verify anything older
CATCH_ALL_PER_ACCOUNT = 1                            # decisions.md: one per account per cycle
EXPECTED_EMAILABLE_PER_ACCOUNT = 2.6                 # 04-decision-layer.md node 1, reporting only

LANE_FOR_LEVEL = {
    'L4': ('podcast', 'mentorship'),
    'L3': ('sales', 'podcast', 'mentorship'),
    'L2': ('sales', 'content'),
    'L1': ('content',),
}

PERSONA_FOR_LEVEL = {'L4': 'Owner', 'L3': 'Department Head', 'L2': 'Manager', 'L1': None}
PERSONA_OVERRIDE = {('L2', 'Maintenance'): 'Supervisor'}


def persona_for(level: str | None, function: str | None) -> str | None:
    """`PERSONA_OVERRIDE` first (a specific function at a level beats the
    level's default persona — the Maintenance L2 Supervisor case), then
    `PERSONA_FOR_LEVEL`, else `None`."""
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

    @property
    def ledger_id(self) -> str:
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
    live: bool
    approach: str
    function: str | None
    row: int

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

    @property
    def ledger_id(self) -> str:
        return self.record_id

    def to_dict(self) -> dict:
        """JSON-safe primitives only — never the raw `person`/`company`
        objects, which is what `<date>-plan.json` actually serialises."""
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
            'tried_use_cases': sorted(self.tried_use_cases),
        }


@dataclass(frozen=True)
class Routed:
    pick: PersonPick
    campaign_ids: tuple[str, ...]
    use_cases: tuple[str, ...]
    required_vars: tuple[str, ...]

    @property
    def ledger_id(self) -> str:
        return self.pick.record_id
