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

from dataclasses import dataclass, field
from datetime import date, datetime

from tools.ingest.account_state import ACCOUNT_CAP  # noqa: F401  (re-exported for callers)
from tools.ingest import size_rule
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

# Luka, 2026-10-08: "on linkedin i only care about l4 and l3. no l2 or l1".
# A hard guard, whatever a Campaigns-tab row's `target_level` says: an L2/L1
# person never matches a LinkedIn row (`allocate._channel_matches`, stop
# `fill:linkedin_level`) and a LinkedIn pick below L3 never routes
# (`route:linkedin_level`).
LINKEDIN_LEVELS = ('L4', 'L3')

# The strong-presence verdict (Luka, 2026-10-08): still at the account AND
# (500+ connections OR posted/commented in the last 90 days), from one
# Apify profile read per person (`tools/finder/presence.py`). It reaches
# the planner as a person fact (`--facts`, scope person) named
# `linkedin_presence`, valid 30 days. Only `strong` may go to LinkedIn;
# `weak` goes to email; `left` stops `fill:left_company` on both channels.
PRESENCE_FACT = 'linkedin_presence'
PRESENCE_STRONG = 'strong'
PRESENCE_WEAK = 'weak'
PRESENCE_LEFT = 'left'
PRESENCE_VERDICTS = (PRESENCE_STRONG, PRESENCE_WEAK, PRESENCE_LEFT)
# presence-needed is capped at this many times the LinkedIn remaining: a
# buffer for the people who come back weak or left, never the whole bank.
PRESENCE_NEEDED_FACTOR = 3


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
    'Content advice': 'content', 'Content': 'content', 'Partnerships': None,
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
# as label `''` and was covered already. 'Total all Platforms' (the live
# Oct 2026 tab's grand total, row 18) joins them 2026-10-05; before that it
# stopped `demand:unknown_lane` every day.
IGNORED_SHEET_ROWS = ('Total', '', 'LinkedIn', 'LinkedIn total', 'Total all Platforms')

# The month tab's per-channel daily totals (C5, 15-process-upgrade-build.md):
# the allocator trims a batch to the channel's remaining total, not lane P.
DAILY_TOTAL_ROWS = {'Total': 'Email', 'LinkedIn total': 'LinkedIn'}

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

# Levels whose rows never filter on the person's function (Luka,
# 2026-09-30: "C-suite, including COOs" — our data files executives under
# function Ops while the C-suite rows say Department Leasing). On an L4 row
# the Department describes what the campaign is about, not who receives it.
ANY_FUNCTION_LEVELS = ('L4',)

# The five target personas, best level first (15-process-upgrade-build.md, personas table).
PERSONAS = ('C-suite', 'Head of leasing', 'Head of operations', 'Leasing manager', 'Leasing agent')
# Each persona's level (15-process-upgrade-build.md, personas table).
PERSONA_LEVEL = {'C-suite': 'L4', 'Head of leasing': 'L3', 'Head of operations': 'L3',
                 'Leasing manager': 'L2', 'Leasing agent': 'L1'}
RECONTACT_DAYS = 90        # 15-process-upgrade-build.md rules: re-contact only after 90 days with no reply
LOOKUP_RETRY_DAYS = 30     # 15-process-upgrade-build.md C6: a failed lookup inside 30 days is not paid for again
DEFAULT_MAX_PER_LEVEL = 1  # 15-process-upgrade-build.md rules: the Rules tab default
RULE_MAX_PER_LEVEL = 'Max people per level per account'  # 15-process-upgrade-build.md C5: the Rules tab key

# The batch pool's two size bands (`accounts.size_band`, `load_universe`). Luka,
# 2026-10-08: every batch is an equal split, "i cant burn through 51-250 in
# the next few weeks only. need the 11-50 to test copy on". The Rules tab
# key holds the 51-250 percent; 11-50 gets the rest (`accounts.size_targets`).
BAND_51_250 = size_rule.BAND_51_250   # one spelling: tools/ingest/size_rule.py
BAND_11_50 = size_rule.BAND_11_50
DEFAULT_SHARE_51_250 = 50
RULE_SHARE_51_250 = '51-250 share of each batch'

# (level, role_type) -> persona, the fallback when `tools.finder.persona`
# cannot label a title (15-process-upgrade-build.md C6). L4 is any role.
_LEVEL_ROLE_PERSONA = {
    ('L3', 'Leasing'): 'Head of leasing', ('L3', 'Operations'): 'Head of operations',
    ('L2', 'Leasing'): 'Leasing manager', ('L1', 'Leasing'): 'Leasing agent',
}


# R3 (16-research-driven-allocation.md, agreed 2026-10-05): the facts
# researched BEFORE allocation. A copy of `tools/research/facts.py`'s tuple,
# never an import: the R1 file shape is the contract. The chain walk checks
# only these plus `l3_first_name`; every other required var (firstName,
# outreach_hook, ...) counts as present and stays guarded by dispatch.
# R5 writes `listing_category` for every account it researched (with_days,
# no_days, none), so an account without one was not researched (or its
# facts expired): unknown, never "no listing".
LISTING_CATEGORY = 'listing_category'
ACCOUNT_FACT_NAMES = (LISTING_CATEGORY, 'listing_name', 'listing_days')
L3_FIRST_NAME = 'l3_first_name'
L3_FALLBACK_NAME = 'whoever runs leasing'   # no banked head of leasing or operations
WALK_FACT_NAMES = ACCOUNT_FACT_NAMES + (L3_FIRST_NAME,)

# Sales hook x magnet (loops/sales-hook-magnet, 2026-10-26, CONTEXT.md §3.1,
# §3.5, §3.6). `MAGNET_USE_CASE` is a copy of `tools.ingest.sales_send.
# MAGNET_TOKEN`, never an import (same pattern as `ACCOUNT_FACT_NAMES`
# above): a Campaigns-tab row whose `copy-angle` is this use case is a
# magnet row, and `pairs.preflight_gaps` / `allocate.walk`'s `magnet_fit`
# check only apply to it. `test_pairs.py` test 10
# (test_magnet_use_case_matches_sales_send_when_merged) pins this equal to
# `pairs.MAGNET_USE_CASE`, and to `sales_send.MAGNET_TOKEN` once that
# module merges (lazy import, skipped until then).
MAGNET_USE_CASE = 'magnet'

# The hiring signal's account facts (R1, `tools/research/hiring.py`,
# §3.5): a parallel family to the listing facts above, one `hiring_category`
# decided by the newest `found_at` and the other names taken only with
# that same `found_at` (`facts.facts_for`). `hiring_category` has no
# source_url of its own (most of all for `none`), so it is a `DERIVED_NAME`
# like `listing_category`.
HIRING_CATEGORY = 'hiring_category'
HIRING_FACT_NAMES = (HIRING_CATEGORY, 'hiring_title', 'hiring_board', 'hiring_city', 'hiring_posted')


@dataclass(frozen=True)
class Fact:
    """One unexpired fact as the chain walk sees it. `expires_at` is the R1
    cell as written (a date or an ISO datetime) and `expires` its parsed
    instant; both blank/None for a computed fact (`l3_first_name`) that
    never expires."""
    value: str
    expires_at: str = ''
    expires: datetime | None = None
    found_at: str = ''


def persona_from_level_role(level: str | None, role_type: str | None) -> str | None:
    """A persona from the person's `target_level` + `role_type` alone, for a
    banked person whose persona is blank and whose title the finder's rules
    cannot read (or whose module is missing). Exact match after strip — a
    guess here would put someone in the wrong campaign, so anything else is
    `None` and the person stops `fill:no_persona`."""
    level = (level or '').strip()
    if level == 'L4':
        return 'C-suite'
    return _LEVEL_ROLE_PERSONA.get((level, (role_type or '').strip()))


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
    # C5 (2026-10-05): the `Share %` cell parsed (None when blank, '-',
    # unparseable, negative, or the row is Archived) and as typed; the
    # allocator splits each persona's people over Live + Planning rows by it.
    share: float | None = None
    share_raw: str = ''
    # The Department cell comma-split (`'Leasing, Operations'`); `()` is a
    # wildcard. `function` keeps the raw text for reports and old callers.
    departments: tuple[str, ...] = ()
    # R2 (2026-10-05): the `Fallback` cell, the full name of the next row
    # in this row's chain ('' at the end of a chain, or on a tab without
    # the column). Resolved by `allocate.resolve_chain`.
    fallback: str = ''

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
class DailyTotal:
    """One channel's daily total off the month tab (C5): P from the `Total` /
    `LinkedIn total` row, or the sum of that channel's lane rows when the
    total row is gone or its P is blank. The allocator trims a batch to
    `remaining`; E is still written to the lane rows, never here."""
    channel: str      # 'Email' | 'LinkedIn'
    label: str        # 'Total' | 'LinkedIn total'
    planned: int
    executed: int
    row: int | None   # None when source == 'lane_sum'
    source: str       # 'total_row' | 'lane_sum'

    @property
    def remaining(self) -> int:
        return max(0, self.planned - self.executed)

    @property
    def ledger_id(self) -> str:
        return f'total:{self.label}'

    def to_dict(self) -> dict:
        return {'channel': self.channel, 'label': self.label, 'planned': self.planned,
                'executed': self.executed, 'remaining': self.remaining, 'row': self.row,
                'source': self.source}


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
    # How many target levels this account can fill from the people bank
    # this cycle: `len(levels_with_candidates)` (2026-10-05, C6 — one person
    # per level per account, so a level is the unit, not a verified email).
    # Defaults to 0 so hand-built test picks need not pass it;
    # `pick_accounts` and `pick_cohort` always set the real value.
    fillable: int = 0
    # Banked, persona-labelled, not-yet-contacted target people here (C3).
    bank_candidates: int = 0
    levels_with_candidates: tuple[str, ...] = ()
    # `companies.people_found_at` as read (C2); empty = never searched,
    # flagged `accounts:refill_needed` and listed in the refill output.
    people_found_at: str | None = None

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
            'bank_candidates': self.bank_candidates,
            'levels_with_candidates': list(self.levels_with_candidates),
            'people_found_at': self.people_found_at,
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
    persona: str | None          # one of PERSONAS (2026-10-05)
    employee_range: str | None
    sub_niches: tuple[str, ...]
    lane: str
    tried_use_cases: frozenset[str]
    person: dict
    company: dict
    slice_derived: bool = False  # slice computed at fill time, not read off the record
    channel: str = 'Email'       # 'Email' or 'LinkedIn' — this pick's chosen provider
    linkedin: str | None = None  # the person's LinkedIn URL, as read (LinkedIn picks only)
    # C3/C6 (2026-10-05): the allocator assigns exactly one campaign row.
    campaign_row: int | None = None
    campaign_id: str = ''
    use_case: str | None = None
    needs_contact: bool = False      # no Verified/Catch-all email on file: the contact step finds one
    persona_source: str = 'record'   # 'record' | 'title' | 'level_role'
    company_domain: str | None = None
    job_title: str | None = None
    # R3 (2026-10-05): the chain head Share % allotted (`campaign_row` is
    # the row the walk landed on), the walk facts that row needs
    # ({name: value}, `l3_first_name` included) and the earliest R1
    # `expires_at` among them (None when no R1 fact is used).
    head_row: int | None = None
    vars: dict = field(default_factory=dict)
    vars_expire: str | None = None
    # A LinkedIn pick's presence verdict (`PRESENCE_FACT`, always `strong`)
    # and when it expires; None on an Email pick.
    presence: str | None = None
    presence_expires: str | None = None
    # Sales hook x magnet (2026-10-26): every magnet id this person has
    # already been sent (their own enrollments' `magnet_id`, `fill.
    # tried_magnets`), so `pairs.fit` never offers the same magnet twice.
    # Trailing default so every pre-existing `PersonPick(...)` call (every
    # fixture, every other lane) still builds unchanged.
    tried_magnets: frozenset[str] = frozenset()

    @property
    def ledger_id(self) -> str:
        return self.record_id

    def to_dict(self) -> dict:
        """JSON-safe primitives only — never the raw `person`/`company`
        objects, which is what `<date>-plan.json` actually serialises.
        `channel` is read by dispatch out of the plan doc via routing.json;
        `linkedin` lets a downstream reader see the URL a LinkedIn lead
        needs without re-fetching the person record."""
        out = {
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
            'campaign_row': self.campaign_row,
            # C3: `campaign_ids`, a one-item list ([] when no row id). Readers
            # stay tolerant of the old single `campaign_id` key in older plans.
            'campaign_ids': [self.campaign_id] if self.campaign_id else [],
            'use_case': self.use_case,
            'needs_contact': self.needs_contact,
            'persona_source': self.persona_source,
            'company_domain': self.company_domain,
            'job_title': self.job_title,
            'head_row': self.head_row,
            'vars': dict(self.vars),
        }
        if self.vars_expire:   # absent when no R1 fact is used
            out['vars_expire'] = self.vars_expire
        if self.presence:      # LinkedIn picks only (2026-10-08)
            out[PRESENCE_FACT] = self.presence
            out['linkedin_presence_expires'] = self.presence_expires
        if self.tried_magnets:  # absent when empty, so other picks serialise byte for byte as today
            out['tried_magnets'] = sorted(self.tried_magnets)
        return out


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
