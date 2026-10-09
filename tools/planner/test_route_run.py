"""
Tests for U3: `route.py`, `research.py`, `run.py`, `__main__.py`'s CLI wiring.
Stdlib only, no network, no subprocess, never `apply=True`:

    python3 -m tools.planner.test_route_run

Same FAILURES-list style as `tools/ingest/test_ledger.py` and
`tools/planner/test_sheet_writeback.py`.

Three parts: (a) unit tests over `route.py`/`research.py` with hand-built
`CampaignRow`/`PersonPick` objects, plus the real `campaigns_tab.json`
fixture for the routing-table contract test; (b) `run.plan()` over
`fixtures/allocation_oct_2026/` (Share % allocation, one campaign per pick,
contact.json, refill = never searched, `--what-if-live`, the Rules tab and
the daily totals, every case patched in memory); (c) `run.writeback()`
over the plan (b) wrote and an inline dispatch report built from its picks.

`_FixtureAttio.referencing` returns the real flat-list contract
(`accounts.load_universe` groups it itself via `_group_by_company` — fixed
2026-09-15 after this unit hit `AttributeError: 'list' object has no
attribute 'get'` against production Attio while building it; that
grouping bug and its fix belong to `accounts.py`, not this file).
"""
from __future__ import annotations

import json
import os
import sys
import tempfile
from datetime import date

from ..ingest.attio import Attio
from ..ingest.dispatch import normalize_routing, routing_people
from ..ingest.ledger import Ledger
from ..research.intake import parse_source

import importlib

from . import __main__ as cli
from . import models, reasons, research, route, run, sheet
from .fill import tried_use_cases as fill_tried_use_cases

# `from . import writeback` would bind the FUNCTION `tools.planner.writeback`
# (the package's own `__init__.py` re-exports it under that name), not the
# submodule — the same shadowing `run.py`'s own top-of-file docstring
# explains and works around the identical way.
writeback_mod = importlib.import_module('.writeback', __package__)

FAILURES: list[str] = []
_FIXTURES = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'fixtures')
_TODAY = date(2026, 9, 15)


def check(label: str, got, want) -> None:
    if got != want:
        FAILURES.append(f"{label}\n     got  {got!r}\n     want {want!r}")


def check_true(label: str, ok: bool, detail=None) -> None:
    if not ok:
        suffix = f' — {detail!r}' if detail else ''
        FAILURES.append(f"{label}  (false){suffix}")


def check_in(label: str, needle, haystack) -> None:
    if needle not in haystack:
        FAILURES.append(f"{label}\n     {needle!r} not in {haystack!r}")


# ------------------------------------------------------------- Attio fakes

def _entry(**kw) -> dict:
    return kw


def _person(record_id: str, *, name: str = 'Test Person', hook_status: str | None = None,
           title: str | None = None, city: str | None = None, email: str | None = None,
           seniority: str | None = None, role_type: str | None = None,
           outreach_track: str | None = None) -> dict:
    values: dict = {'name': [{'full_name': name}]}
    if hook_status is not None:
        values['hook_status'] = [{'option': {'title': hook_status}}]
    if title is not None:
        values['title'] = [{'value': title}]
    if city is not None:
        values['city'] = [{'value': city}]
    if email is not None:
        values['email_addresses'] = [{'email_address': email}]
    if seniority is not None:
        values['seniority'] = [{'option': {'title': seniority}}]
    if role_type is not None:
        values['role_type'] = [{'option': {'title': role_type}}]
    if outreach_track is not None:
        values['outreach_track'] = [{'option': {'title': outreach_track}}]
    return {'id': {'record_id': record_id}, 'values': values}


def _company(record_id: str, *, name: str = 'Test Co', domain: str | None = None,
            niche: tuple[str, ...] = ('Property Management',),
            sub_niche: tuple[str, ...] = (), employee_range: str | None = '11-250') -> dict:
    values: dict = {'name': [{'value': name}]}
    if domain is not None:
        values['domains'] = [{'domain': domain}]
    if niche:
        values['niche'] = [{'option': {'title': n}} for n in niche]
    if sub_niche:
        values['sub_niche'] = [{'option': {'title': s}} for s in sub_niche]
    if employee_range is not None:
        values['employee_range'] = [{'option': {'title': employee_range}}]
    return {'id': {'record_id': record_id}, 'values': values}


class _FixtureAttio:
    """Network-free Attio stand-in exposing exactly what `accounts.py`,
    `fill.py` and `research.py` call."""

    def __init__(self, companies, people, enrollments, *, dry_run: bool = True) -> None:
        self.dry_run = dry_run
        self.writes = 0
        self.writes_skipped = 0
        self._companies = companies
        self._people = people
        self._enrollments = enrollments

    def _records(self, obj):
        return {'companies': self._companies, 'people': self._people,
               'campaign_enrollments': self._enrollments}.get(obj, [])

    def query(self, obj, filter=None, limit=500):
        return list(self._records(obj))[:limit]

    def by_ids(self, obj, ids):
        wanted = set(ids)
        return {Attio.record_id(r): r for r in self._records(obj) if Attio.record_id(r) in wanted}

    def referencing(self, obj, attribute, ids, target_object='people'):
        """The real flat-list contract: every record of `obj` whose
        `attribute` reference points at one of `ids` — grouping, if the
        caller needs it, is the caller's job (`accounts._group_by_company`)."""
        wanted = set(i for i in ids if i)
        out = []
        for record in self._records(obj):
            for entry in (record.get('values') or {}).get(attribute) or []:
                if entry.get('target_record_id') in wanted:
                    out.append(record)
                    break
        return out

    def resolve_by(self, obj, attribute, value):
        for record in self._records(obj):
            if Attio.value(record, attribute) == value:
                return record
        return None

    def merge(self, obj, record_id, values):
        if self.dry_run:
            self.writes_skipped += 1
            return None
        self.writes += 1
        return None


# ---------------------------------------------------------------- (a) route

def _campaigns_rows() -> list[models.CampaignRow]:
    """The real `campaigns_tab.json` fixture, read through `sheet.py` — the
    same file `test_sheet_writeback.py` uses, so route tests exercise the
    live shape of the tab rather than a hand-invented one."""
    with open(os.path.join(_FIXTURES, 'campaigns_tab.json')) as f:
        ranges = json.load(f)
    fs = sheet.FixtureSheet(ranges)
    # The fixture's ids live in the `Instantly id` column; pin the provider
    # explicitly rather than letting it inherit SENDING_PROVIDER from the
    # shell — the same class of environment leak WP10's ledger records (a
    # test reaching a live vendor because a key was exported).
    return sheet.read_campaigns(fs, provider='instantly')


def _pick(record_id='p1', *, lane='sales', function='Ops', level='L3',
         persona='Department Head', employee_range='11-250',
         sub_niches=('Third-party PM',), tried_use_cases=frozenset(),
         person=None, company=None, account_id='acct-1',
         channel='Email') -> models.PersonPick:
    return models.PersonPick(
        record_id=record_id, account_id=account_id, name='Person ' + record_id,
        email=f'{record_id}@example.com', verification='Verified',
        verified_on=_TODAY, slice=f'{function}/{level}/{lane}', function=function,
        level=level, persona=persona, employee_range=employee_range,
        sub_niches=sub_niches, lane=lane, tried_use_cases=tried_use_cases,
        person=person or _person(record_id), company=company or _company('c-' + record_id),
        channel=channel,
    )


def test_route_l1_content_no_fold() -> None:
    """2026-10-04: the tab has a real L1 content row
    (`content/Leasing/L1/Agent/11-250/leasing-time`), so an L1 content pick
    routes by its own L1 key — the old "L1 content folds to L2" rule is
    gone, and the pick's own persona rides along for reporting only."""
    from .route import slice_key
    ops = slice_key(_pick('p-l1-ops', lane='content', function='Ops', level='L1', persona=None))
    check("L1 content: level stays L1 (no fold)", ops.level, 'L1')
    check("L1 content: persona is the pick's own", ops.persona, None)
    sales = slice_key(_pick('p-l2-sales', lane='sales', function='Ops', level='L2', persona='Manager'))
    check("a non-content pick is untouched", (sales.level, sales.persona), ('L2', 'Manager'))


def test_route_no_live_row() -> None:
    rows = _campaigns_rows()
    # No live row exists for Facilities/L3 at all.
    pick = _pick('r-nolive', lane='sales', function='Facilities', level='L3', persona=None)
    stage = Ledger('planner', reasons.REASONS, reasons.FLAGS).stage('route')
    routed, _table = route.route_picks([pick], rows, stage)
    check('no_live_row: nobody routed', len(routed), 0)
    check('no_live_row: stop reason', stage.to_dict()['stopped'][0]['reason'], 'route:no_live_row')


_STATUS_TAB_HEADER = ['name', 'Status', 'Instantly id', 'niche', 'sub-niche', 'target_level',
                      'persona', 'Employee_range', 'copy-angle', 'required vars', 'Smartlead id',
                      'channel', 'LinkedIn id', 'seat', 'Approach', 'Department']


def _status_tab_rows(statuses: list[str]) -> list[models.CampaignRow]:
    """One Email `sales/Ops/L3` row per Status cell, each with its own
    Smartlead id (`sl-<n>`), read through the real `sheet.read_campaigns`
    in the 2026-09-30 layout — so the test covers the cell-to-routing path
    end to end, not a hand-built `CampaignRow`."""
    rows = [_STATUS_TAB_HEADER]
    for n, status in enumerate(statuses):
        rows.append([f'sales/Ops/L3/Head/11-250/uc-{n}', status, '', 'Property Management',
                     '', 'L3', 'Department Head', '11-250', f'uc-{n}', 'firstName',
                     f'sl-{n}', 'Email'])
    fs = sheet.FixtureSheet({sheet.CAMPAIGNS_RANGE: rows})
    return sheet.read_campaigns(fs, provider='smartlead')


def test_route_only_live_status_routes() -> None:
    """ROUTING (Luka, 2026-09-30): only a Live row routes. Planning,
    Archived, the live tab's own `'Archieved'` typo, a blank Status, and any
    unknown value (including the old `'TRUE'`) never route — alone they stop
    `route:no_live_row` and are not `routable`; mixed in with one Live row,
    only the Live row's campaign id is used."""
    key = route.SliceKey(approach='sales', function='Ops', level='L3',
                         persona='Department Head', size='11-250', channel='Email')

    def route_one(rows):
        stage = Ledger('planner', reasons.REASONS, reasons.FLAGS).stage('route')
        routed, _table = route.route_picks([_pick('r-status', sub_niches=())], rows, stage)
        return routed, stage.to_dict()

    rows = _status_tab_rows(['Live'])
    routed, _ = route_one(rows)
    check("Status 'Live' routes", [r.campaign_ids for r in routed], [('sl-0',)])
    check("Status 'Live' is routable", route.routable(rows, key, ()), True)

    for status in ('Planning', 'Archived', 'Archieved', '', 'TRUE', 'On hold'):
        rows = _status_tab_rows([status])
        routed, stage = route_one(rows)
        check(f"Status {status!r}: nobody routed", len(routed), 0)
        check(f"Status {status!r}: stops route:no_live_row",
              [s['reason'] for s in stage['stopped']], ['route:no_live_row'])
        check(f"Status {status!r}: not routable", route.routable(rows, key, ()), False)

    mixed = _status_tab_rows(['Planning', 'Archieved', 'Live', 'Archived', ''])
    routed, _ = route_one(mixed)
    check("mixed tab: only the Live row's id is routed",
          [r.campaign_ids for r in routed], [('sl-2',)])


_LI_PODCAST_NO_NOTE = models.CampaignRow(
    name='li/podcast/L4/Owner/no-note', campaign_id='li-podcast-no-note',
    niche='Property Management', sub_niches=(), target_level='L4', persona='Owner',
    employee_range='11-250', use_case='podcast', required_vars=(), status='Live',
    approach='podcast', function=None, row=100, channel='LinkedIn', variant='no-note',
    target_levels=('L4',), personas=('Owner',),
)
_LI_PODCAST_NOTE = models.CampaignRow(
    name='li/podcast/L4/Owner/note', campaign_id='li-podcast-note',
    niche='Property Management', sub_niches=(), target_level='L4', persona='Owner',
    employee_range='11-250', use_case='podcast', required_vars=(), status='Live',
    approach='podcast', function=None, row=101, channel='LinkedIn', variant='note',
    target_levels=('L4',), personas=('Owner',),
)


def test_route_channel_mismatch_never_no_live_row() -> None:
    """An EMAIL pick against a tab whose only live rows for this exact
    slice are LinkedIn stops `route:channel_mismatch`, never the generic
    `route:no_live_row` — the row DID structurally match (level, persona,
    size, approach, function all line up), it just belongs to the other
    channel (2026-09-16)."""
    rows = [_LI_PODCAST_NO_NOTE, _LI_PODCAST_NOTE]
    pick = _pick('r-mismatch', lane='podcast', function='Ops', level='L4', persona='Owner',
                sub_niches=(), channel='Email')
    stage = Ledger('planner', reasons.REASONS, reasons.FLAGS).stage('route')
    routed, _table = route.route_picks([pick], rows, stage)
    check('channel_mismatch: nobody routed', len(routed), 0)
    stop = stage.to_dict()['stopped'][0]
    check('channel_mismatch: stop reason', stop['reason'], 'route:channel_mismatch')
    check_in('channel_mismatch: detail names the key channel', 'channel=Email', stop['detail'])


def test_route_no_live_row_still_wins_when_nothing_matches_at_all() -> None:
    """A pick whose slice key matches NOTHING (wrong level entirely, not
    just the wrong channel) still stops `route:no_live_row` — the channel
    step only ever fires on rows that already passed the channel-blind
    match, per `matching_rows`'s own precedence."""
    rows = [_LI_PODCAST_NO_NOTE, _LI_PODCAST_NOTE]
    pick = _pick('r-nothing', lane='podcast', function='Ops', level='L3', persona='Owner',
                sub_niches=(), channel='LinkedIn')
    stage = Ledger('planner', reasons.REASONS, reasons.FLAGS).stage('route')
    routed, _table = route.route_picks([pick], rows, stage)
    check('no match at all: nobody routed', len(routed), 0)
    check('no match at all: stop reason is no_live_row, not channel_mismatch',
         stage.to_dict()['stopped'][0]['reason'], 'route:no_live_row')


def test_route_linkedin_pick_routes_both_variant_rows() -> None:
    """A LinkedIn pick routes to BOTH variant rows of its lane (no-note and
    note are the SAME use case, `podcast`) — one use case, two campaign
    ids, no `route:multi_use_case` flag (that flag is for two DIFFERENT
    use cases sharing a slice, not two variants of the same one)."""
    rows = [_LI_PODCAST_NO_NOTE, _LI_PODCAST_NOTE]
    pick = _pick('r-li-variants', lane='podcast', function='Ops', level='L4', persona='Owner',
                sub_niches=(), channel='LinkedIn')
    stage = Ledger('planner', reasons.REASONS, reasons.FLAGS).stage('route')
    routed, _table = route.route_picks([pick], rows, stage)
    check('LinkedIn pick routes', len(routed), 1)
    check('one use case (podcast)', routed[0].use_cases, ('podcast',))
    check('both variant campaign ids', sorted(routed[0].campaign_ids),
         ['li-podcast-no-note', 'li-podcast-note'])
    check('channel carried onto Routed', routed[0].channel, 'LinkedIn')
    flags = [f['reason'] for f in stage.to_dict()['flags']]
    check('no route:multi_use_case flag (one use case, two variants)',
         'route:multi_use_case' in flags, False)


def test_routable_true_for_a_live_row_with_a_blank_campaign_id() -> None:
    """`route.routable()`: a matching, live row whose id cell is still
    blank (a LinkedIn row before its campaign id is written to column M)
    still counts as routable — so fill can go on filling a LinkedIn lane
    today."""
    blank_id_row = dataclasses_replace = __import__('dataclasses').replace(
        _LI_PODCAST_NO_NOTE, campaign_id='')
    key = route.SliceKey(approach='podcast', function='Ops', level='L4', persona='Owner',
                         size='11-250', channel='LinkedIn')
    check('a blank-id live row is still routable', route.routable([blank_id_row], key, ()), True)

    no_match_key = route.SliceKey(approach='podcast', function='Ops', level='L3',
                                  persona='Owner', size='11-250', channel='LinkedIn')
    check('a row that structurally does not match at all is not routable',
         route.routable([blank_id_row], no_match_key, ()), False)


def test_route_sub_niche_excluded() -> None:
    rows = _campaigns_rows()  # rows1/2 (Ops/L3/Head/11-250) carry Third-party PM, Multifamily
    pick = _pick('r-subniche', lane='sales', function='Ops', level='L3',
                persona='Department Head', sub_niches=('Owner-operator',))
    stage = Ledger('planner', reasons.REASONS, reasons.FLAGS).stage('route')
    routed, _table = route.route_picks([pick], rows, stage)
    check('sub_niche_excluded: nobody routed', len(routed), 0)
    stop = stage.to_dict()['stopped'][0]
    check('sub_niche_excluded: stop reason', stop['reason'], 'route:sub_niche_excluded')
    check_in('sub_niche_excluded: detail names the failed operator-model token',
            'Third-party PM', stop['detail'])


def _sub_niche_row(sub_niches: tuple[str, ...]) -> models.CampaignRow:
    """A minimal live row for unit-testing `_sub_niche_applies` directly,
    without going through the sheet fixture."""
    return models.CampaignRow(
        name='sales/Ops/L3/Head/11-250/test', campaign_id='cid-test',
        niche='Property Management', sub_niches=sub_niches, target_level='L3',
        persona='Department Head', employee_range='11-250', use_case='test',
        required_vars=(), status='Live', approach='sales', function='Ops', row=999,
    )


def test_sub_niche_two_taxonomies() -> None:
    """The 2026-09-15 two-taxonomy fix (route.py's module docstring):
    operator-model and asset-class are independent constraints, matched by
    normalised canonical value across spelling variants, and an unknown
    value in either taxonomy (no value at all, or `PM - General`) never
    excludes."""
    full_row = _sub_niche_row(('Third-party PM', 'Owner-operator', 'Multifamily'))
    op_only_row = _sub_niche_row(('Third-party PM', 'Owner-operator'))
    blank_row = _sub_niche_row(())

    # Residential - Multifamily (Attio's spelling) applies to a row written
    # with the tab's shorter 'Multifamily'.
    applies, failed = route._sub_niche_applies(full_row, ('Residential - Multifamily',))
    check_true('Residential - Multifamily applies (asset-class alias)', applies, failed)

    # PM - General is a KNOWN token meaning "no real asset class" -> unknown,
    # never an exclusion.
    applies, failed = route._sub_niche_applies(full_row, ('PM - General',))
    check_true('PM - General (unknown asset class) applies', applies, failed)

    # A real, different asset class is a genuine exclusion.
    applies, failed = route._sub_niche_applies(full_row, ('Commercial / Retail',))
    check_true('Commercial / Retail excluded', not applies)
    check('Commercial / Retail failed tokens (asset class only)', failed, ('Multifamily',))

    # Operator-model matches, but asset class doesn't (Single Family isn't
    # in the row's asset-class set) -> excluded on asset class alone.
    mixed_account = ('Owner-operator', 'Residential - Single Family')
    applies, failed = route._sub_niche_applies(full_row, mixed_account)
    check_true('Owner-operator + Single Family excluded on asset class', not applies)
    check('excluded token is the asset-class one, not the operator-model one',
         failed, ('Multifamily',))

    # The SAME account applies to a row that only constrains operator model
    # (no asset-class token to fail against).
    applies, failed = route._sub_niche_applies(op_only_row, mixed_account)
    check_true('operator-model-only row applies (asset class unconstrained)', applies, failed)

    # A blank row cell applies to everyone, sub-niche mismatch or not.
    applies, failed = route._sub_niche_applies(blank_row, ('Commercial / Retail',))
    check_true('blank row cell applies to everyone', applies, failed)

    # An account with no sub_niches at all has nothing to exclude against.
    applies, failed = route._sub_niche_applies(full_row, ())
    check_true('account with no sub_niches applies', applies, failed)


def test_route_sub_niche_pm_general_applies() -> None:
    """End-to-end version of the live 2026-09-15 finding: an account whose
    only recorded sub_niche is the old classifier's `PM - General`
    catch-all must route through a real live row, not stop on
    `route:sub_niche_excluded` the way exact-token matching used to."""
    rows = _campaigns_rows()
    pick = _pick('r-pmgeneral', lane='sales', function='Ops', level='L3',
                persona='Department Head', sub_niches=('Third-party PM', 'PM - General'))
    stage = Ledger('planner', reasons.REASONS, reasons.FLAGS).stage('route')
    routed, _table = route.route_picks([pick], rows, stage)
    check('PM - General account routes', len(routed), 1)


def test_route_sub_niche_asset_class_alias() -> None:
    """`Residential - Multifamily` (Attio's spelling) must route through a
    row written with the tab's `Multifamily` — the other half of the
    2026-09-15 finding."""
    rows = _campaigns_rows()
    pick = _pick('r-resmf', lane='sales', function='Ops', level='L3',
                persona='Department Head',
                sub_niches=('Third-party PM', 'Residential - Multifamily'))
    stage = Ledger('planner', reasons.REASONS, reasons.FLAGS).stage('route')
    routed, _table = route.route_picks([pick], rows, stage)
    check('Residential - Multifamily alias routes', len(routed), 1)


def test_route_no_campaign_id_and_persona_field() -> None:
    """Row 6 (`sales/Maintenance/L2/Coordinator/11-250/invoice-intake`) has a
    BLANK campaign id, and its NAME says Coordinator while its persona
    COLUMN says Supervisor. A Maintenance/L2 sales pick reaches
    'route:no_campaign_id' — the row matched on Department, level, lane and
    size (persona is description only since 2026-10-04, never compared), so
    the stop is the blank id, never 'route:no_live_row'."""
    rows = _campaigns_rows()
    pick = _pick('r-nocid', lane='sales', function='Maintenance', level='L2',
                persona='Supervisor', sub_niches=('Third-party PM',))
    stage = Ledger('planner', reasons.REASONS, reasons.FLAGS).stage('route')
    routed, _table = route.route_picks([pick], rows, stage)
    check('no_campaign_id: nobody routed', len(routed), 0)
    check('no_campaign_id: stop reason (the row matched; only its id is blank)',
         stage.to_dict()['stopped'][0]['reason'], 'route:no_campaign_id')


def test_route_linkedin_pending_row_locks_no_campaign_id() -> None:
    """`fixtures/campaigns_tab.json` carries a NINTH LinkedIn row
    (`li/podcast/L4/Owner/no-note-pending`) — every field identical to the
    real, id'd `li/podcast/L4/Owner/no-note` row except column M, left
    blank on purpose, simulating a LinkedIn campaign whose id has not been
    written to column M yet. Isolated to JUST that one row (excluding its
    id'd siblings, which would otherwise satisfy `usable` and mask the gap)
    it proves `route:no_campaign_id` fires for a real, live,
    structurally-matching LinkedIn row whose id cell is still empty."""
    rows = _campaigns_rows()
    pending = [r for r in rows if r.name == 'li/podcast/L4/Owner/no-note-pending']
    check('fixture: exactly one pending row', len(pending), 1)
    check('fixture: the pending row really has no campaign_id',
         pending[0].campaign_id if pending else 'missing', '')

    pick = _pick('r-li-pending', lane='podcast', function=None, level='L4',
                persona='Owner', employee_range='11-250', sub_niches=(), channel='LinkedIn')
    stage = Ledger('planner', reasons.REASONS, reasons.FLAGS).stage('route')
    routed, _table = route.route_picks([pick], pending, stage)
    check('pending-only row: nobody routed', len(routed), 0)
    check('pending-only row: stop reason', stage.to_dict()['stopped'][0]['reason'],
         'route:no_campaign_id')

    # `route.routable` (the fill-time helper) must ALSO read this as
    # "still routable" — a live, matching row with a blank id keeps a
    # LinkedIn lane fillable today, exactly as an email row's blank id
    # does (`route.py`'s own docstring).
    key = route.SliceKey(approach='podcast', function=None, level='L4', persona='Owner',
                         size='11-250', channel='LinkedIn')
    check('pending-only row is still `routable` (blank id keeps fill going)',
         route.routable(pending, key, ()), True)


def test_route_exhausted_use_cases() -> None:
    rows = _campaigns_rows()  # rows1/2: owner-reporting, triage-escalation
    pick = _pick('r-exhausted', lane='sales', function='Ops', level='L3',
                persona='Department Head',
                tried_use_cases=frozenset({'owner-reporting', 'triage-escalation'}))
    stage = Ledger('planner', reasons.REASONS, reasons.FLAGS).stage('route')
    routed, _table = route.route_picks([pick], rows, stage)
    check('exhausted_use_cases: nobody routed', len(routed), 0)
    check('exhausted_use_cases: stop reason',
         stage.to_dict()['stopped'][0]['reason'], 'route:exhausted_use_cases')


def _ns_enrollment(record_id: str, person_id: str, campaign_name: str, *,
                   outcome: str | None = None) -> dict:
    """Same minimal shape as `test_accounts_fill._ns_enrollment` — kept
    local so this file's route-level tests don't reach across suites for a
    helper."""
    values: dict = {
        'person': [{'target_record_id': person_id}],
        'company': [{'target_record_id': 'acct-ns'}],
        'campaign_name': [{'value': campaign_name}],
    }
    if outcome is not None:
        values['outcome'] = [{'value': outcome}]
    return {'id': {'record_id': record_id}, 'values': values}


def test_route_never_sent_only_history_still_routes() -> None:
    """End to end: a person whose only enrollment for owner-reporting is
    `outcome == 'Never sent'` (the 2026-09-15 failed push, `account_state.
    NEVER_SENT_OUTCOME`) reads as having tried nothing, so `route_picks`
    still routes them — owner-reporting is one of the two surviving live
    rows for this slice."""
    rows = _campaigns_rows()  # rows1/2: owner-reporting, triage-escalation
    enrollments = [_ns_enrollment('enr-ns-1', 'r-neversent',
                                  'sales/Ops/L3/Head/11-250/owner-reporting',
                                  outcome='Never sent')]
    tried = fill_tried_use_cases('r-neversent', enrollments)
    check('Never-sent-only: nothing tried', tried, frozenset())

    pick = _pick('r-neversent', lane='sales', function='Ops', level='L3',
                persona='Department Head', tried_use_cases=tried)
    stage = Ledger('planner', reasons.REASONS, reasons.FLAGS).stage('route')
    routed, _table = route.route_picks([pick], rows, stage)
    check('Never-sent-only: person still routes', len(routed), 1)
    check_in('Never-sent-only: owner-reporting campaign is a candidate',
            'cid-ops-owner', routed[0].campaign_ids)


def test_route_completed_enrollment_still_exhausts() -> None:
    """A real, completed send for BOTH of this slice's use cases still
    exhausts them — the fix narrows the exception to `Never sent` only, it
    does not weaken `route:exhausted_use_cases` for any other outcome."""
    rows = _campaigns_rows()  # rows1/2: owner-reporting, triage-escalation
    enrollments = [
        _ns_enrollment('enr-c-1', 'r-completed', 'sales/Ops/L3/Head/11-250/owner-reporting',
                      outcome='Completed'),
        _ns_enrollment('enr-c-2', 'r-completed', 'sales/Ops/L3/Head/11-250/triage-escalation',
                      outcome='Completed'),
    ]
    tried = fill_tried_use_cases('r-completed', enrollments)
    check('Completed history: both use cases tried',
         tried, frozenset({'owner-reporting', 'triage-escalation'}))

    pick = _pick('r-completed', lane='sales', function='Ops', level='L3',
                persona='Department Head', tried_use_cases=tried)
    stage = Ledger('planner', reasons.REASONS, reasons.FLAGS).stage('route')
    routed, _table = route.route_picks([pick], rows, stage)
    check('Completed history: nobody routed', len(routed), 0)
    check('Completed history: stop reason',
         stage.to_dict()['stopped'][0]['reason'], 'route:exhausted_use_cases')


def test_route_mixed_history_keeps_only_the_real_one_tried() -> None:
    """Mixed history: a real Completed send for owner-reporting, plus a
    failed-push Never-sent row for triage-escalation. Only owner-reporting
    should read as tried, leaving triage-escalation as the sole surviving
    candidate."""
    rows = _campaigns_rows()  # rows1/2: owner-reporting, triage-escalation
    enrollments = [
        _ns_enrollment('enr-m-1', 'r-mixed', 'sales/Ops/L3/Head/11-250/owner-reporting',
                      outcome='Completed'),
        _ns_enrollment('enr-m-2', 'r-mixed', 'sales/Ops/L3/Head/11-250/triage-escalation',
                      outcome='Never sent'),
    ]
    tried = fill_tried_use_cases('r-mixed', enrollments)
    check('mixed history: only owner-reporting tried', tried, frozenset({'owner-reporting'}))

    pick = _pick('r-mixed', lane='sales', function='Ops', level='L3',
                persona='Department Head', tried_use_cases=tried)
    stage = Ledger('planner', reasons.REASONS, reasons.FLAGS).stage('route')
    routed, _table = route.route_picks([pick], rows, stage)
    check('mixed history: person routes on the untried use case', len(routed), 1)
    check('mixed history: only triage-escalation survives',
         routed[0].campaign_ids, ('cid-ops-triage',))


def test_route_multi_use_case_flag() -> None:
    rows = _campaigns_rows()  # rows1/2 share the Ops/L3/Head/11-250 slice
    pick = _pick('r-multi', lane='sales', function='Ops', level='L3', persona='Department Head')
    stage = Ledger('planner', reasons.REASONS, reasons.FLAGS).stage('route')
    routed, _table = route.route_picks([pick], rows, stage)
    check('multi_use_case: routed once', len(routed), 1)
    check('multi_use_case: both campaign ids',
         sorted(routed[0].campaign_ids), ['cid-ops-owner', 'cid-ops-triage'])
    flags = [f['reason'] for f in stage.to_dict()['flags']]
    check_in('multi_use_case flag fired', 'route:multi_use_case', flags)


def test_route_five_token_wildcard() -> None:
    """The four-token-plus-name-only 'podcast/L4/Owner/11-250/podcast' row
    carries no function segment (`function is None`); an Ops/L4/podcast pick
    must still match it — the regression test for the highest-value lane."""
    rows = _campaigns_rows()
    podcast_row = next(r for r in rows if r.name == 'podcast/L4/Owner/11-250/podcast')
    check('five-token row has no function', podcast_row.function, None)
    pick = _pick('r-wildcard', lane='podcast', function='Ops', level='L4', persona='Owner',
                sub_niches=('Third-party PM',))
    stage = Ledger('planner', reasons.REASONS, reasons.FLAGS).stage('route')
    routed, _table = route.route_picks([pick], rows, stage)
    check('five-token wildcard: routed', len(routed), 1)
    if routed:
        check('five-token wildcard: campaign id', routed[0].campaign_ids, ('cid-podcast',))


def test_routing_table_segment_merge_and_dispatch_contract() -> None:
    rows = _campaigns_rows()
    company = _company('shared-co', sub_niche=('Third-party PM',))
    person_a = _person('r-seg-a', seniority='Director', role_type='Operations',
                       outreach_track='Direct Sale')
    person_b = _person('r-seg-b', seniority='Director', role_type='Operations',
                       outreach_track='Direct Sale')
    pick_a = _pick('r-seg-a', lane='sales', function='Ops', level='L3',
                  persona='Department Head', tried_use_cases=frozenset({'owner-reporting'}),
                  person=person_a, company=company)
    pick_b = _pick('r-seg-b', lane='sales', function='Ops', level='L3',
                  persona='Department Head', tried_use_cases=frozenset({'triage-escalation'}),
                  person=person_b, company=company)
    stage = Ledger('planner', reasons.REASONS, reasons.FLAGS).stage('route')
    routed, table = route.route_picks([pick_a, pick_b], rows, stage)
    check('segment merge: both routed', len(routed), 2)
    flags = [f['reason'] for f in stage.to_dict()['flags']]
    check_in('segment_merged flag fired', 'route:segment_merged', flags)
    check_true('segment merge: exactly one segment key', len(table) == 1, str(table))
    entry = next(iter(table.values()))
    check('segment merge: campaign ids unioned',
         sorted(entry['campaigns']), ['cid-ops-owner', 'cid-ops-triage'])

    # The contract test: a routing.json value survives dispatch's own
    # normalizer unchanged.
    normalized = normalize_routing(table)
    check_true('normalize_routing(table) == table', normalized == table,
              f'{normalized!r} != {table!r}')

    # …and the same table WITH the batch allowlist attached still normalizes
    # to exactly the segments (the reserved `people` key is not a segment),
    # while `routing_people` reads the allowlist back. This is the whole
    # backward-compatibility contract of the 25-account fix, in two lines.
    with_allow = route.with_people(table, [{'record_id': 'r-seg-b'},
                                           {'record_id': 'r-seg-a'},
                                           {'record_id': None}], routed)
    check('with_people: allowlist is sorted and de-nulled',
          with_allow['people'], ['r-seg-a', 'r-seg-b'])
    check_true('with_people: segments untouched',
              normalize_routing(with_allow) == table,
              f'{normalize_routing(with_allow)!r} != {table!r}')
    check('routing_people reads the allowlist back',
          routing_people(with_allow), {'r-seg-a', 'r-seg-b'})
    check('routing_people on a legacy table is None (unbounded)',
          routing_people(table), None)
    check('routing_people distinguishes an EMPTY allowlist from an absent one',
          routing_people({'people': []}), set())

    # The two new reserved keys (2026-09-16): both picks routed on Email
    # (the default), so `channels`/`person_channel` map every campaign id
    # and person id to 'Email' — and neither key is ever a segment either.
    check('with_people: channels maps every routed campaign id to its channel',
         with_allow[route.CHANNELS_KEY],
         {cid: 'Email' for cid in {c for r in routed for c in r.campaign_ids}})
    check('with_people: person_channel maps both picks to Email',
         with_allow[route.PERSON_CHANNEL_KEY], {'r-seg-a': 'Email', 'r-seg-b': 'Email'})
    check_true('neither reserved key is ever a segment',
              route.CHANNELS_KEY not in normalize_routing(with_allow)
              and route.PERSON_CHANNEL_KEY not in normalize_routing(with_allow))


# ------------------------------------------------------------- (a) research

def _routed(pick: models.PersonPick) -> models.Routed:
    return models.Routed(pick=pick, campaign_ids=(), use_cases=(), required_vars=())


def test_research_list() -> None:
    approved = _pick('res-approved', lane='podcast', person=_person('res-approved', hook_status='approved'))
    rejected = _pick('res-rejected', lane='mentorship', person=_person('res-rejected', hook_status='rejected'))
    blank = _pick('res-blank', lane='podcast', person=_person('res-blank', title='VP Ops', city='Austin',
                                                              email='blank@example.com'))
    draft = _pick('res-draft', lane='mentorship', person=_person('res-draft', hook_status='draft'))
    not_research = _pick('res-sales', lane='sales', person=_person('res-sales'))

    routed = [_routed(p) for p in (approved, rejected, blank, draft, not_research)]
    stage = Ledger('planner', reasons.REASONS, reasons.FLAGS).stage('research')
    person_list, stamps = research.research_list(routed, stage)

    d = stage.to_dict()
    check('research: sales pick never arrives', d['arrived'], 4)
    check('research: one pass (approved)', d['passed'], 1)
    check('research: three stops (count)', len(d['stopped']), 3)

    stop_reasons = {s['reason'] for s in d['stopped']}
    check_in('hook_pending fired', 'research:hook_pending', stop_reasons)
    check_in('hook_rejected fired', 'research:hook_rejected', stop_reasons)
    flags = [f['reason'] for f in d['flags']]
    check_in('already_approved flag fired', 'research:already_approved', flags)

    ids_in_list = {e['record_id'] for e in person_list}
    check_true('rejected hook never in person_list', 'res-rejected' not in ids_in_list)
    check_true('approved hook never in person_list', 'res-approved' not in ids_in_list)
    check('person_list has exactly the two pending people', len(person_list), 2)

    want_keys = set(parse_source([{
        'record_id': 'x', 'name': 'x', 'email': 'x', 'company': 'x', 'domain': 'x',
        'title': 'x', 'city': 'x', 'lane': 'x', 'hook_status': 'x', 'target_level': 'x',
    }])[0].__dict__.keys()) if False else {
        'record_id', 'name', 'email', 'company', 'domain', 'title', 'city',
        'lane', 'hook_status', 'target_level',
        # 2026-10-08: the channel the hook is for (`research.hookable`).
        'channel', 'linkedin',
    }
    for entry in person_list:
        check('person_list entry keys', set(entry.keys()), want_keys)
    # tools.research's reader still takes the entries as they are.
    parsed = parse_source(person_list)
    check('person_list still parses', len(parsed), len(person_list))

    # Only the blank hook_status yields a stamp; 'draft' is already stamped.
    check('stamps: exactly one (blank hook_status)', len(stamps), 1)
    check('stamps: the blank one', stamps[0]['record_id'], 'res-blank')

    # 2026-10-09: a LinkedIn pick's message 1 is its hook in every lane, so a
    # LinkedIn SALES pick is researched; an email sales pick still is not.
    li_sales = _pick('res-li-sales', lane='sales', channel='LinkedIn', person=_person('res-li-sales'))
    stage2 = Ledger('planner', reasons.REASONS, reasons.FLAGS).stage('research')
    pl2, _ = research.research_list([_routed(li_sales), _routed(not_research)], stage2)
    check('research: LinkedIn sales pick arrives, email sales does not', stage2.to_dict()['arrived'], 1)
    check('research: LinkedIn sales pick is in person_list', [e['record_id'] for e in pl2], ['res-li-sales'])

    # Lane is Title Case for intake._ALLOWED_LANES, not the lowercase
    # Campaigns-tab vocabulary PersonPick.lane speaks.
    blank_entry = next(e for e in person_list if e['record_id'] == 'res-blank')
    check('lane is Title Case for tools.research.intake', blank_entry['lane'], 'Podcast')


def test_stamp_hook_status_dry_run() -> None:
    dry = _FixtureAttio([], [], [], dry_run=True)
    results = research.stamp_hook_status(dry, [{'record_id': 'p1'}], apply=False)
    check('dry run: nothing written', results[0]['written'], False)
    check('dry run: attio untouched', dry.writes, 0)

    live = _FixtureAttio([], [], [], dry_run=False)
    results2 = research.stamp_hook_status(live, [{'record_id': 'p1'}], apply=True)
    check('apply=True: written', results2[0]['written'], True)
    check('apply=True: attio wrote once', live.writes, 1)


# --------------------------------------------------------------- (b) plan()
#
# `fixtures/allocation_oct_2026/` (2026-10-05): the live Oct 2026 month tab
# (Total P 440, LinkedIn total P 30), the live Campaigns header with
# `Share %` at column D and eleven rows plus one name-mismatched row, the
# Rules tab, and four accounts: acct-a1 (searched, bank-rich), acct-a2
# (never searched, old bank), acct-a4 (never searched, empty) and acct-a5
# (In sequence). Each test copies the ranges and patches them IN MEMORY;
# the files are never written.

_ALLOC = os.path.join(_FIXTURES, 'allocation_oct_2026')
_OCT5 = date(2026, 10, 5)
_OCT_MONTH = "'Oct 2026'!A1:BM20"

# The persona labels `tools.finder.persona.persona_for_title` would give,
# fixed here so the tests never depend on whether WP-A's module exists.
_TITLE_PERSONA = {
    'Founder': ('C-suite', 'title:founder'),
    'COO': ('C-suite', 'title:coo'),
    'Head of Property Management': (None, 'not_target'),
    'Maintenance Supervisor': (None, 'not_target'),
}


def _fake_persona_fn(title: str):
    return _TITLE_PERSONA.get(title, (None, 'unknown_title'))


# Every person in the fixture and the one bucket each must land in (fill
# stage), read off the fixture rows: `None` = passed fill (a pick).
_FILL_BUCKETS = {
    'p-ceo': None,                              # L4 pick, row 2 by quota, email on file
    'p-founder': 'fill:level_taken',            # L4 slot already taken by p-ceo (email on file ranks first)
    'p-dnc': 'fill:person_suppressed',
    'p-hol': None,                              # L3 Head of leasing, row 3 (share 90 of 90+10)
    'p-lm-recent': 'fill:contacted_recently',   # 2026-09-05, inside 90 days
    'p-lm-failed': 'fill:lookup_failed',        # contact_checked_at 2026-09-28, no email
    'p-lm3': 'fill:held_planning',              # tried slow-listing; only row 10 (Planning) left
    'p-agent-replied': 'fill:replied',
    'p-hpm': 'fill:no_persona',                 # title not a target persona
    'p2-coo': 'fill:held_planning',             # C-suite group of 2: quota row 2 = 1, row 6 = 1 (Planning)
    'p2-hops': None,                            # Head of operations, row 3 ('Leasing, Operations')
    'p2-maint': 'fill:no_persona',              # title not a target persona
    'p2-hol-pm': 'fill:no_row',                 # role_type Property Management: no L3 row lists it
    'p2-agent': None,                           # L1 pick, row 5 (share 70 of 70+30)
}


def _alloc_ranges() -> dict:
    import copy
    return copy.deepcopy(sheet.FixtureSheet.from_dir(_ALLOC).ranges)


def _set_p(ranges: dict, label: str, value: str) -> None:
    """Set the Oct 5 P cell (column J, index 9) of the month-tab row whose
    column A is `label`, in memory."""
    for row in ranges[_OCT_MONTH]:
        if row and row[0] == label:
            row[9] = value
            return
    raise AssertionError(f'no month-tab row {label!r}')


def _run_alloc(*, ranges: dict | None = None, persona_fn=_fake_persona_fn, **kw) -> tuple:
    """`run.plan` over the allocation fixture with the persona module and the
    priority file stubbed (deterministic, no dependency on WP-A's files) and
    SENDING_PROVIDER pinned. Returns `(report, plan_doc, contact, refill)`."""
    import contextlib

    fs = sheet.FixtureSheet(ranges if ranges is not None else _alloc_ranges())
    attio = cli._FixtureAttio(_ALLOC)
    saved = (run.fill.load_persona_fn, run.fill.load_rank_fn, os.environ.get('SENDING_PROVIDER'))
    run.fill.load_persona_fn = lambda: (persona_fn, 'test-stub' if persona_fn else 'missing: test')
    run.fill.load_rank_fn = lambda: (None, 'test stub')
    os.environ['SENDING_PROVIDER'] = 'smartlead'
    try:
        with tempfile.TemporaryDirectory() as tmp, contextlib.ExitStack():
            report = run.plan(attio=attio, sheet=fs, today=_OCT5, accounts=25, apply=False,
                              out_dir=tmp, report_dir=tmp, label='alloc', **kw)
            arts = report['artifacts']
            docs = []
            for key in ('plan', 'contact', 'refill'):
                with open(arts[key]) as f:
                    docs.append(json.load(f))
            for key in ('routing', 'research', 'run_report'):
                check_true(f'artifact {key} written', bool(arts.get(key))
                           and os.path.exists(arts[key]), arts.get(key))
            with open(arts['routing']) as f:
                report['_routing'] = json.load(f)
    finally:
        run.fill.load_persona_fn, run.fill.load_rank_fn = saved[0], saved[1]
        if saved[2] is None:
            os.environ.pop('SENDING_PROVIDER', None)
        else:
            os.environ['SENDING_PROVIDER'] = saved[2]
    check('attio recorded zero writes', attio.writes, 0)
    check('the sheet recorded zero writes', fs.writes, [])
    return (report, *docs)


def _stage(report: dict, name: str) -> dict:
    return next(s for s in report['stages'] if s['name'] == name)


def _check_ledger_law(report: dict, label: str) -> None:
    check_true(f'{label}: balanced', report.get('balanced', False), report.get('unbalanced'))
    seen: set[str] = set()
    for stage in report['stages']:
        check(f'{label}: {stage["name"]} arrived == passed + stopped', stage['arrived'],
              stage['passed'] + len(stage['stopped']))
        for st in stage['stopped']:
            check_in(f'{label}: {stage["name"]} stop reason is declared', st['reason'],
                     reasons.REASONS[stage['name']])
            check_true(f'{label}: {st["id"]} stopped only once across stages', st['id'] not in seen)
            seen.add(st['id'])


def test_plan_full_fixture_dry_batch():
    """(a) The whole plan over the allocation fixture: balanced, every person
    in exactly one fill bucket, one campaign id per routed pick, contact.json
    = the routed picks still needing an email, refill = the picked accounts
    never searched, and the plan doc carries the daily totals and the Rules
    value."""
    report, plan_doc, contact, refill = _run_alloc()
    _check_ledger_law(report, 'alloc')
    check('plan(): not applied', report.get('applied'), False)
    extra = report['report']

    accounts_stage = _stage(report, 'accounts')
    check('accounts: acct-a5 (In sequence) is the only stop',
          [(s['id'], s['reason']) for s in accounts_stage['stopped']],
          [('acct-a5', 'accounts:not_available')])
    refill_flags = sorted(f['id'] for f in accounts_stage['flags']
                          if f['reason'] == 'accounts:refill_needed')
    check('accounts:refill_needed on exactly the never-searched picks', refill_flags,
          ['acct-a2', 'acct-a4'])
    check('refill_accounts lists exactly the never-searched picked accounts',
          sorted(e['record_id'] for e in refill['refill_accounts']), ['acct-a2', 'acct-a4'])
    check('refill entries say never searched', {e['people_found_at'] for e in refill['refill_accounts']},
          {None})
    check('find_accounts in the report', extra.get('find_accounts'), 2)

    fill_stage = _stage(report, 'fill')
    check('fill: every fixture person arrives once', fill_stage['arrived'], len(_FILL_BUCKETS))
    got = {s['id']: s['reason'] for s in fill_stage['stopped']}
    picked_ids = {p['record_id'] for p in plan_doc['picks']}
    for rid, want in _FILL_BUCKETS.items():
        check(f'{rid} lands in its one bucket', got.get(rid) if rid not in picked_ids else None, want)
        check_true(f'{rid} is never both a pick and a stop', not (rid in picked_ids and rid in got))
    flags = {(f['id'], f['reason']) for f in fill_stage['flags']}
    check_in('p-founder carries fill:persona_from_title', ('p-founder', 'fill:persona_from_title'), flags)
    check_in('p2-coo carries fill:persona_from_title', ('p2-coo', 'fill:persona_from_title'), flags)
    check('persona_derivation counts every arrived person', extra.get('persona_derivation'),
          {'record': 10, 'title': 2, 'level_role': 0, 'none': 2})
    check('persona_module named', extra.get('persona_module'), 'test-stub')

    by_id = {p['record_id']: p for p in plan_doc['picks']}
    # p2-agent (L1 sales) shares p2-hops's dispatch segment (same account
    # size, role Leasing, no seniority on banked people) but not its row:
    # it routes anyway, and routing.json's `person_campaign` keeps each on
    # its own campaign at dispatch (I2, 2026-10-05 integration pass).
    check('each pick has exactly its one row id',
          {rid: (p['campaign_row'], p['campaign_ids']) for rid, p in by_id.items()},
          {'p-ceo': (2, ['cid-l4-sales']), 'p-hol': (3, ['cid-l3-sales']),
           'p2-hops': (3, ['cid-l3-sales']), 'p2-agent': (5, ['cid-l1-sales'])})
    check('C3 pick keys present', all({'record_id', 'account_id', 'level', 'persona', 'campaign_ids',
                                       'use_cases', 'needs_contact'} <= set(p) for p in by_id.values()),
          True)
    check('needs_contact per pick', {rid: p['needs_contact'] for rid, p in by_id.items()},
          {'p-ceo': False, 'p-hol': True, 'p2-hops': True, 'p2-agent': True})

    check_true('contact.json is a JSON array', isinstance(contact, list), type(contact))
    check('contact.json = the routed needs_contact picks', sorted(c['record_id'] for c in contact),
          ['p-hol', 'p2-agent', 'p2-hops'])
    check_true('every contact pick needs contact and has exactly one campaign id',
               all(c['needs_contact'] and len(c['campaign_ids']) == 1 for c in contact), contact)
    check('contact_picks in the report', extra.get('contact_picks'), 3)

    check('plan doc: daily_totals Email remaining 440',
          plan_doc['daily_totals']['Email']['remaining'], 440)
    check('plan doc: max_per_level 1 from the Rules tab',
          (plan_doc['max_per_level'], plan_doc['max_per_level_source']), (1, 'rules_tab'))
    check('plan doc: what_if_live off', (plan_doc['what_if_live'], plan_doc['what_if_rows']), (False, []))
    check_true('plan doc: allocation groups recorded', bool(plan_doc['allocation'].get('groups')))
    check('report: daily_totals', extra['daily_totals']['LinkedIn']['remaining'], 30)
    check('report: name-mismatched row 13 listed',
          [(m['row'], m['reason']) for m in extra['campaign_rows_name_mismatch']],
          [(13, 'route:row_name_mismatch')])
    check('report artifacts include contact', 'contact' in report['artifacts'], True)

    capped = {f['id'] for f in _stage(report, 'demand')['flags']
              if f['reason'] == 'demand:capped_by_supply'}
    check('every lane with P above its picks is capped_by_supply', capped,
          {'lane:Podcast', 'lane:Sales', 'lane:Podcast LinkedIn', 'lane:Sales LinkedIn'})

    route_stage = _stage(report, 'route')
    check('route: every pick routes (a shared segment no longer stops anyone)',
          (route_stage['arrived'], route_stage['passed'], route_stage['stopped']), (4, 4, []))
    check('report: e_lanes are the lane rows on the tab, P or not', extra.get('e_lanes'),
          ['Email:mentorship', 'Email:podcast', 'Email:sales', 'LinkedIn:content',
           'LinkedIn:mentorship', 'LinkedIn:podcast', 'LinkedIn:sales'])

    table = report['_routing']
    check("routing.json `people` == the plan's ROUTED picks", table.get('people'),
          sorted(rid for rid, p in by_id.items() if p['campaign_ids']))
    check("routing.json `person_campaign` == each routed pick's one campaign",
          table.get('person_campaign'),
          {rid: p['campaign_ids'][0] for rid, p in by_id.items() if p['campaign_ids']})
    reserved = {'people', 'channels', 'person_channel', 'person_campaign', 'person_vars',
                'person_vars_expire'}
    check_true('every reserved key is written', reserved <= set(table), sorted(table))
    check_true('reserved keys are never segment keys', not (reserved & set(normalize_routing(table))))

    # demand:no_day_column, reached the way the `--fixtures DIR` CLI reaches
    # it (`fixtures/no_day/`, its own directory, never next to another tab).
    no_day_sheet = sheet.FixtureSheet.from_dir(os.path.join(_FIXTURES, 'no_day'))
    _demands, stops = sheet.read_demand(no_day_sheet, _TODAY)
    check_true('demand:no_day_column reachable via FixtureSheet.from_dir',
               any(r == 'demand:no_day_column' for _l, r in stops), stops)
    return plan_doc


def test_plan_what_if_live_flips_planning_rows():
    """(b) `what_if_live=True`: the Planning rows (6, 10) read as Live with
    placeholder ids, so nobody is held, p2-coo routes to `whatif-row-6` and
    p-lm3 to `whatif-row-10`; the plan lists the flipped rows."""
    report, plan_doc, contact, _refill = _run_alloc(what_if_live=True)
    _check_ledger_law(report, 'what-if')
    held = [s for s in _stage(report, 'fill')['stopped'] if s['reason'] == 'fill:held_planning']
    check('what-if: zero fill:held_planning', held, [])
    rows_by_id = {p['record_id']: p['campaign_row'] for p in plan_doc['picks']}
    check('what-if: p2-coo is allotted the row-6 (podcast) placeholder', rows_by_id.get('p2-coo'), 6)
    check('what-if: p-lm3 is allotted the row-10 (content) placeholder', rows_by_id.get('p-lm3'), 10)
    # Both route now (I2/I3, 2026-10-05 integration pass): p2-coo shares
    # p-ceo's dispatch segment with a different row (person_campaign keeps
    # them apart at dispatch), and p-lm3's lane has no 'Content advice' row
    # on the fixture tab (like the live Oct tab), which is a flag.
    route_d = _stage(report, 'route')
    stops = {s['id']: s['reason'] for s in route_d['stopped']}
    check('what-if: p2-coo routes', stops.get('p2-coo'), None)
    check('what-if: p-lm3 routes', stops.get('p-lm3'), None)
    check_in('what-if: p-lm3 flagged route:no_e_row', ('p-lm3', 'route:no_e_row'),
             {(f['id'], f['reason']) for f in route_d['flags']})
    picks_by_id = {p['record_id']: p for p in plan_doc['picks']}
    check('what-if: person_campaign pins p2-coo and p-lm3 to their placeholder rows',
          {rid: report['_routing']['person_campaign'].get(rid) for rid in ('p2-coo', 'p-lm3')},
          {rid: picks_by_id[rid]['campaign_ids'][0] for rid in ('p2-coo', 'p-lm3')})
    check('what-if: artifacts never take the day\'s real names',
          os.path.basename(report['artifacts']['plan']), '2026-10-05-whatif-alloc-plan.json')
    want_rows = [{'row': 6, 'name': 'podcast/Leasing/L4/C-suite/11-250/guest-invite',
                  'placeholder_id': True},
                 {'row': 10, 'name': 'content/Leasing/L2/Manager/11-250/leasing-time',
                  'placeholder_id': True}]
    check('what-if: plan doc lists the flipped rows', plan_doc['what_if_rows'], want_rows)
    check('what-if: report says so', (report['report']['what_if_live'],
                                      report['report']['what_if_rows']), (True, want_rows))
    # p2-coo used to stop route:segment_conflict and stay out of contact.json;
    # it routes now, so it is there exactly when it has no sendable email.
    check('what-if: contact.json = the routed needs_contact picks',
          sorted(c['record_id'] for c in contact),
          sorted(p['record_id'] for p in plan_doc['picks']
                 if p['needs_contact'] and p['campaign_ids']))
    check_in('what-if: p2-coo (routed, no email) is in contact.json', 'p2-coo',
             {c['record_id'] for c in contact})


class _NoReadSheet:
    def get(self, a1):
        raise AssertionError(f'read {a1} before refusing --what-if-live --apply')

    def update(self, a1, values):
        raise AssertionError('write')


def test_plan_what_if_live_refuses_apply():
    """(c) `--what-if-live` never runs with `--apply`: `run.plan` raises
    before any read, and the CLI exits 2 before `run.plan` is reached."""
    raised = None
    try:
        run.plan(attio=None, sheet=_NoReadSheet(), today=_OCT5, apply=True, what_if_live=True)
    except ValueError as e:
        raised = e
    check('run.plan(what_if_live, apply) raises ValueError', str(raised),
          '--what-if-live is dry-run only')

    calls = []
    saved = run.plan
    run.plan = lambda **kw: calls.append(kw) or {}
    try:
        code = None
        try:
            cli.main(['plan', '--what-if-live', '--apply', '--fixtures', _ALLOC, '--no-report',
                      '--date', '2026-10-05'])
        except SystemExit as e:
            code = e.code
    finally:
        run.plan = saved
    check('CLI --what-if-live --apply exits 2', code, 2)
    check('... and never reaches run.plan (no reads, no writes)', calls, [])
    args = cli.build_parser().parse_args(['plan', '--what-if-live'])
    check('--what-if-live parses on plan', args.what_if_live, True)


def test_plan_today_separate_from_file_date():
    """Bug 32 (2026-10-09): a batch keeps one plan date for its file names
    (`--date`, `file_date`) while the planner reads the real day (`--today`,
    `today`): the rules, the daily totals and the sheet's day column. The
    fixture tab has a day column for 10-05 only, so files named 10-06 with
    the 10-05 totals prove which date drove what."""
    report, plan_doc, contact, _refill = _run_alloc(file_date=date(2026, 10, 6))
    check('balanced', report.get('balanced'), True)
    check('artifacts are named by file_date',
          sorted(os.path.basename(report['artifacts'][k]) for k in ('plan', 'routing', 'contact')),
          ['2026-10-06-alloc-contact.json', '2026-10-06-plan.json', '2026-10-06-routing.json'])
    check('the plan doc date is the file date', plan_doc['date'], '2026-10-06')
    check('daily totals come from today\'s (10-05) column',
          plan_doc['daily_totals']['Email']['remaining'], 440)
    check_true('picks were made off today\'s totals', len(plan_doc['picks']) > 0, plan_doc['picks'])

    calls = []
    saved = run.plan
    run.plan = lambda **kw: calls.append(kw) or {}
    try:
        for argv in (['--date', '2026-10-06', '--today', '2026-10-09'], ['--date', '2026-10-06']):
            try:
                cli.main(['plan', '--fixtures', _ALLOC, '--no-report'] + argv)
            except SystemExit:
                pass
    finally:
        run.plan = saved
    check('CLI --today is the planner\'s today, --date names the files',
          [(c['today'], c['file_date']) for c in calls],
          [(date(2026, 10, 9), date(2026, 10, 6)), (date(2026, 10, 6), date(2026, 10, 6))])


def _alloc_rows() -> list[models.CampaignRow]:
    return sheet.read_campaigns(sheet.FixtureSheet(_alloc_ranges()), provider='smartlead')


def test_alloc_fixture_rows_parse():
    """The U4 Campaigns tab (header in live order, `Share %` at column D,
    `Fallback` last) reads as the shared rows R2-R12, the name-mismatched
    R13 and R14, the fallback-only middle of R2's chain (Share blank):
    status, share, id and departments per row. R12 is the live tab's 'Archieved'
    typo with '50' typed in: share None, never eligible for anyone."""
    from .allocate import Candidate, row_matches
    header = _alloc_ranges()[sheet.CAMPAIGNS_RANGE][0]
    check('U4 header: Share % at column D', header.index('Share %'), 3)
    rows = _alloc_rows()
    got = {r.row: (r.status, r.share, r.campaign_id, r.departments, r.use_case) for r in rows}
    check('U4 rows parse', got, {
        2: ('Live', 50.0, 'cid-l4-sales', ('Leasing',), 'leasing-service'),
        3: ('Live', 90.0, 'cid-l3-sales', ('Leasing', 'Operations'), 'slow-listing'),
        4: ('Live', 70.0, 'cid-l2-sales', ('Leasing',), 'slow-listing'),
        5: ('Live', 70.0, 'cid-l1-sales', ('Leasing',), 'follow-up-intro'),
        6: ('Planning', 20.0, '', ('Leasing',), 'guest-invite'),
        7: ('Live', 10.0, 'cid-l3-podcast', ('Leasing',), 'guest-invite'),
        8: ('Live', 20.0, 'cid-l4-mentor', ('Leasing',), 'advice'),
        9: ('Live', 10.0, 'cid-l4-content', ('Leasing',), 'leasing-time'),
        10: ('Planning', 30.0, '', ('Leasing',), 'leasing-time'),
        11: ('Live', 30.0, 'cid-l1-content', ('Leasing',), 'leasing-time'),
        12: ('Archived', None, '3964369', ('Leasing',), 'owner-report'),
        13: ('Live', 0.0, 'cid-l1-mismatch', ('Leasing',), 'speed-to-lead'),
        14: ('Live', None, 'cid-l4-named', ('Leasing',), 'listing-named'),
    })
    check('R2 chain: row 2 -> row 14 -> row 9 (Fallback, R2)',
          {r.row: r.fallback for r in rows if r.fallback},
          {2: 'sales/Leasing/L4/C-suite/11-250/listing-named',
           14: 'content/Leasing/L4/C-suite/11-250/leasing-time'})
    r12 = next(r for r in rows if r.row == 12)
    check('R12 keeps its typo and raw share', (r12.status_raw, r12.share_raw), ('Archieved', '50'))
    ceo = Candidate(record_id='x', account_id='a', persona='C-suite', level='L4',
                    role_type='Executive / Owner', rank_key=(0,), employee_range='11-50',
                    sub_niches=('Third-party PM',))
    check('R12 never eligible', row_matches(ceo, r12), False)
    check('R2 eligible for the same C-suite', row_matches(ceo, next(r for r in rows if r.row == 2)),
          True)
    check_true('R13 carries a name mismatch', bool(next(r for r in rows if r.row == 13).name_mismatch))


def test_route_assigned_row_only():
    """(d) A pick fill assigned to one row routes only to that row: a Live
    row with a blank id stops `route:no_campaign_id`, a name-mismatched row
    `route:row_name_mismatch`, a Planning row `route:no_live_row`, the other
    channel `route:channel_mismatch`, an angle already received
    `route:exhausted_use_cases`; otherwise exactly that row's one id."""
    import dataclasses
    rows = _alloc_rows()
    r2 = next(r for r in rows if r.row == 2)
    rows.append(dataclasses.replace(r2, row=50, name=r2.name, campaign_id=''))
    rows.append(dataclasses.replace(r2, row=51, channel='LinkedIn'))

    def assigned(rid, row, **kw):
        base = _pick(rid, lane='sales', function='Ops', level='L4', persona='C-suite',
                     employee_range='11-50', sub_niches=('Third-party PM',), **kw)
        return dataclasses.replace(base, campaign_row=row)

    picks = [assigned('d-ok', 2), assigned('d-blank', 50), assigned('d-mismatch', 13),
             assigned('d-planning', 6), assigned('d-li', 51), assigned('d-missing', 99),
             assigned('d-tried', 2, tried_use_cases=frozenset({'leasing-service'})),
             assigned('d-subniche', 2)]
    picks[-1] = dataclasses.replace(picks[-1], sub_niches=('Commercial / Retail',))
    stage = Ledger('planner', reasons.REASONS, reasons.FLAGS).stage('route')
    routed, table = route.route_picks(picks, rows, stage)
    stage.balance()
    stops = {s['id']: (s['reason'], s['detail']) for s in stage.to_dict()['stopped']}
    check('assigned: d-ok routes to exactly its row id',
          [(r.pick.record_id, r.campaign_ids, r.use_cases) for r in routed],
          [('d-ok', ('cid-l4-sales',), ('leasing-service',))])
    check('assigned: required vars are the row\'s own', routed[0].required_vars if routed else None,
          ('firstName', 'l3_first_name', 'listing_days', 'listing_name'))
    check('assigned: stop reasons', {k: v[0] for k, v in stops.items()}, {
        'd-blank': 'route:no_campaign_id', 'd-mismatch': 'route:row_name_mismatch',
        'd-planning': 'route:no_live_row', 'd-li': 'route:channel_mismatch',
        'd-missing': 'route:no_live_row', 'd-tried': 'route:exhausted_use_cases',
        'd-subniche': 'route:sub_niche_excluded'})
    check_in('name-mismatch detail names the row', 'sales/Leasing/L1/Agent/11-250/speed-intro',
             stops['d-mismatch'][1])
    check_in('... and the mismatch', "copy-angle 'speed-to-lead'", stops['d-mismatch'][1])
    check('routing table carries the one id', [v['campaigns'] for v in table.values()],
          [['cid-l4-sales']])

    # Another row fits d-ok's slice too (row 8, mentorship is another lane;
    # here a second L4 sales row): the assigned pick still gets ONE id.
    rows.append(dataclasses.replace(r2, row=52, campaign_id='cid-other', use_case='other',
                                    name='sales/Leasing/L4/C-suite/11-250/other'))
    stage = Ledger('planner', reasons.REASONS, reasons.FLAGS).stage('route')
    routed, _ = route.route_picks([assigned('d-one', 2)], rows, stage)
    check('assigned: a second fitting row is never added', [r.campaign_ids for r in routed],
          [('cid-l4-sales',)])
    unassigned = _pick('d-free', lane='sales', function='Ops', level='L4', persona='C-suite',
                       employee_range='11-50', sub_niches=('Third-party PM',))
    stage = Ledger('planner', reasons.REASONS, reasons.FLAGS).stage('route')
    routed, _ = route.route_picks([unassigned], rows, stage)
    # Row 14 (listing-named, the chain's middle row) is a Live L4 sales row
    # too, so the field-matching path lists it.
    check('unassigned pick keeps the matching-rows union',
          [sorted(r.campaign_ids) for r in routed], [['cid-l4-named', 'cid-l4-sales', 'cid-other']])


def test_row_applies_department_membership():
    """(e) Department is a comma list: ('Leasing', 'Operations') admits an
    L3 Operations person and an L3 Leasing person, not Maintenance; a legacy
    row with only `function` behaves as before; L4 ignores it."""
    import dataclasses
    r3 = next(r for r in _alloc_rows() if r.row == 3)
    check('fixture row 3 lists two departments', r3.departments, ('Leasing', 'Operations'))

    def key(function, level='L3'):
        return route.SliceKey(approach='sales', function=function, level=level,
                              persona=None, size='11-50')
    check('L3 Operations admitted', route._row_applies(r3, key('Operations')), True)
    check('L3 operations (case) admitted', route._row_applies(r3, key('operations')), True)
    check('L3 Leasing admitted', route._row_applies(r3, key('Leasing')), True)
    check('L3 Maintenance refused', route._row_applies(r3, key('Maintenance')), False)

    legacy = dataclasses.replace(r3, departments=(), function='Ops')
    check('legacy function-only row: Ops admitted', route._row_applies(legacy, key('Ops')), True)
    check('legacy function-only row: Leasing refused', route._row_applies(legacy, key('Leasing')),
          False)
    wildcard = dataclasses.replace(r3, departments=(), function=None)
    check('no Department at all is a wildcard', route._row_applies(wildcard, key('Facilities')), True)
    l4 = dataclasses.replace(r3, target_level='L4', target_levels=('L4',))
    check('L4 is never filtered on department', route._row_applies(l4, key('Maintenance', 'L4')),
          True)


def test_plan_rules_tab_missing_defaults():
    """(f) No Rules tab: max_per_level 1, source 'default: row missing', and
    the unreadable-tab note in the report; the plan still balances."""
    ranges = _alloc_ranges()
    ranges.pop(sheet.RULES_RANGE)
    report, plan_doc, _contact, _refill = _run_alloc(ranges=ranges)
    _check_ledger_law(report, 'no-rules')
    check('no Rules tab: report max_per_level',
          (report['report']['max_per_level'], report['report']['max_per_level_source']),
          (1, 'default: row missing'))
    check_true('no Rules tab: the note says why',
               report['report']['rules_note'].startswith('Rules tab unreadable'),
               report['report']['rules_note'])
    check('no Rules tab: plan doc agrees', plan_doc['max_per_level_source'], 'default: row missing')


def test_plan_size_split_in_report():
    """Luka, 2026-10-08: the plan doc and the run report carry `size_split`
    (picked per size, each band's target, the short bands). The fixture's
    three pickable accounts are all 11-50, so both bands are short; the
    Rules tab's `51-250 share of each batch` moves the targets; a cohort run
    has no targets and is never short."""
    report, plan_doc, _contact, _refill = _run_alloc()
    want = {'targets': {'51-250': 12, '11-50': 13}, 'picked': {'11-50': 3},
            'short': ['51-250', '11-50'], 'share_51_250': 50,
            'share_source': 'default: row missing'}
    check('size_split: plan doc, default 50%', plan_doc['size_split'], want)
    check('size_split: run report agrees', report['report']['size_split'], want)

    ranges = _alloc_ranges()
    ranges[sheet.RULES_RANGE].append(['51-250 share of each batch', '0%'])
    report, plan_doc, _contact, _refill = _run_alloc(ranges=ranges)
    _check_ledger_law(report, 'share-0')
    check('size_split: Rules tab 0% -> all 11-50',
          {k: plan_doc['size_split'][k] for k in ('targets', 'short', 'share_source')},
          {'targets': {'51-250': 0, '11-50': 25}, 'short': ['11-50'], 'share_source': 'rules_tab'})

    with tempfile.TemporaryDirectory() as tmp:
        path = os.path.join(tmp, 'cohort.txt')
        with open(path, 'w') as f:
            f.write('acct-a1\ta1.example.com\tA1\nacct-a2\ta2.example.com\tA2\n')
        report, plan_doc, _contact, _refill = _run_alloc(cohort_path=path)
    _check_ledger_law(report, 'cohort-size')
    check('size_split: a cohort keeps its list, no targets',
          plan_doc['size_split'], {'targets': None, 'picked': {'11-50': 2}, 'short': []})


def test_plan_total_row_blank_uses_lane_sum():
    """(g) The Total row's P blank: the Email total falls back to the lane
    rows (60 + 380), source 'lane_sum', named in the report."""
    ranges = _alloc_ranges()
    _set_p(ranges, 'Total', '')
    report, plan_doc, _contact, _refill = _run_alloc(ranges=ranges)
    _check_ledger_law(report, 'lane-sum')
    email = report['report']['daily_totals']['Email']
    check('blank Total P: lane_sum 440', (email['source'], email['planned'], email['row']),
          ('lane_sum', 440, None))
    check('blank Total P: same picks as with the row', len(plan_doc['picks']), 4)


def test_plan_no_daily_total_short_circuits():
    """Both totals 0: nothing to send, so nothing downstream is read; the run
    balances, says why, and still writes every artifact (contact.json `[]`)."""
    ranges = _alloc_ranges()
    _set_p(ranges, 'Total', '0')
    _set_p(ranges, 'LinkedIn total', '0')
    report, plan_doc, contact, refill = _run_alloc(ranges=ranges)
    _check_ledger_law(report, 'no-total')
    check('no total: note', report['report'].get('note'),
          'no daily total: every channel total is 0 or missing')
    check('no total: nothing picked', (plan_doc['picks'], plan_doc['accounts'], contact),
          ([], [], []))
    check('no total: refill empty', refill, {'refill_accounts': [], 'reverify_people': []})
    check('no total: accounts never arrived', _stage(report, 'accounts')['arrived'], 0)


def test_plan_canonical_persona_fallback():
    """`persona_fn=None` (WP-A's module missing): a blank persona derives from
    target_level + role_type only. p-founder and p2-coo are L4 -> C-suite
    (`fill:persona_from_level`); p-hpm (L3, Property Management) and
    p2-maint (L2, Maintenance / Facilities) have no fallback persona."""
    report, _plan_doc, _contact, _refill = _run_alloc(persona_fn=None)
    _check_ledger_law(report, 'fallback')
    check('fallback: persona_derivation', report['report']['persona_derivation'],
          {'record': 10, 'title': 0, 'level_role': 2, 'none': 2})
    flags = {(f['id'], f['reason']) for f in _stage(report, 'fill')['flags']}
    check_in('fallback: p2-coo flagged persona_from_level', ('p2-coo', 'fill:persona_from_level'),
             flags)
    stops = {s['id']: s['reason'] for s in _stage(report, 'fill')['stopped']}
    check('fallback: p-hpm / p2-maint stop no_persona',
          (stops.get('p-hpm'), stops.get('p2-maint')), ('fill:no_persona', 'fill:no_persona'))


# ----------------------------------------------------------- (c) writeback

def test_writeback():
    """`run.writeback` over the plan `test_plan_full_fixture_dry_batch` just
    wrote, with an inline dispatch report built from that plan's real
    picks: p-ceo and p-hol went (both sales, acct-a1), p2-agent stopped at
    push, p2-hops stopped at route. The Sales row's E is preset to 3 in
    memory, so the honest computed 2 disagrees: `writeback:already_written`."""
    plan_doc = test_plan_full_fixture_dry_batch()

    dispatch_report = {
        'tool': 'ingest', 'run_id': '2026-10-05-dispatch', 'label': 'dispatch',
        'started': '2026-10-05T12:00:00Z', 'ended': '2026-10-05T12:02:00Z',
        'applied': False,
        'stages': [
            {'name': 'dispatch', 'arrived': 4, 'passed': 4, 'stopped': [], 'flags': [],
             'seconds': 0.01},
            {'name': 'route', 'arrived': 4, 'passed': 3, 'flags': [], 'seconds': 0.01,
             'stopped': [{'id': 'p2-hops', 'reason': 'route:campaign_failed_preflight',
                          'detail': 'cid-l3-sales'}]},
            {'name': 'preflight', 'arrived': 3, 'passed': 3, 'stopped': [], 'flags': [],
             'seconds': 0.01},
            {'name': 'push', 'arrived': 3, 'passed': 2, 'flags': [], 'seconds': 0.01,
             'stopped': [{'id': 'p2-agent', 'reason': 'push:exhausted_use_cases', 'detail': ''}]},
        ],
        'cost': {}, 'balanced': True, 'unbalanced': [],
        'report': {'routed': 3, 'pushed': 2, 'by_campaign': {
            'cid-l4-sales': {'name': 'sales/Leasing/L4/C-suite/11-250/leasing-service', 'routed': 1},
            'cid-l3-sales': {'name': 'sales/Leasing/L3/Head/11-250/slow-listing', 'routed': 1}}},
    }

    went, went_notes = writeback_mod.went_ids(dispatch_report, plan_doc)
    check('went_ids(): exactly the 2 pushed picks', went, {'p-ceo', 'p-hol'})
    check_true('went_ids(): no "forced empty" notes',
               not any('forced empty' in n for n in went_notes), went_notes)
    executed = writeback_mod.executed_by_lane(plan_doc, went)
    check('executed_by_lane(): both went picks are Email sales', executed,
          {models.lane_key('Email', 'sales'): 2})
    by_account = {u['record_id']: u for u in writeback_mod.sweep_updates(plan_doc, went)}
    check('sweep: acct-a1 flips (2 went)',
          (by_account['acct-a1']['went'], by_account['acct-a1']['stop']), (2, None))
    check('sweep: acct-a2 (no pick went) does not flip', by_account['acct-a2']['stop'],
          'sweep:not_dispatched')

    ranges = _alloc_ranges()
    for row in ranges[_OCT_MONTH]:
        if row and row[0] == 'Sales':
            row[10] = '3'
    fs = sheet.FixtureSheet(ranges)
    attio = cli._FixtureAttio(_ALLOC)
    saved = os.environ.get('SENDING_PROVIDER')
    os.environ['SENDING_PROVIDER'] = 'smartlead'
    try:
        with tempfile.TemporaryDirectory() as tmp:
            report = run.writeback(attio=attio, sheet=fs, dispatch_report=dispatch_report,
                                   plan_doc=plan_doc, today=_OCT5, apply=False, force=False,
                                   report_dir=tmp)
    finally:
        if saved is None:
            os.environ.pop('SENDING_PROVIDER', None)
        else:
            os.environ['SENDING_PROVIDER'] = saved

    check_true('writeback(): balanced', report.get('balanced', False), report.get('unbalanced'))
    check('writeback(): no sheet writes (dry)', fs.writes, [])
    check('writeback(): went', report['report']['went'], sorted(went))
    got_wb = {s['reason'] for s in _stage(report, 'writeback')['stopped']}
    check_in('writeback:nothing_executed fired (podcast lanes: E=0)', 'writeback:nothing_executed',
             got_wb)
    check_in('writeback:already_written fired (preset E=3 vs computed 2)',
             'writeback:already_written', got_wb)
    check_in('sweep:not_dispatched fired', 'sweep:not_dispatched',
             {s['reason'] for s in _stage(report, 'sweep')['stopped']})


def test_cli_refuses_a_cohort_over_batch_cap() -> None:
    """`--cohort PATH` is refused at the CLI exactly like `--accounts > 25`
    (Luka, 2026-09-15 evening) — a 26-line cohort file never reaches
    `run.plan` at all; `parser.error` exits 2 before any Attio read."""
    with tempfile.TemporaryDirectory() as tmp:
        path = os.path.join(tmp, 'big-cohort.txt')
        with open(path, 'w') as f:
            for i in range(26):
                f.write(f'acct-{i}\tacct-{i}.example.com\tAcct {i}\n')

        raised = None
        try:
            cli.main(['plan', '--cohort', path, '--no-report'])
        except SystemExit as e:
            raised = e
        check_true('a 26-account cohort raises SystemExit', raised is not None)
        check('...with the CLI usage-error exit code', getattr(raised, 'code', None), 2)

        # 25 exactly is NOT over the cap — build_parser must accept it
        # (the actual accounts stage is exercised separately in
        # test_accounts_fill.py; this only proves the CLI gate's boundary).
        ok_path = os.path.join(tmp, 'ok-cohort.txt')
        with open(ok_path, 'w') as f:
            for i in range(25):
                f.write(f'acct-{i}\tacct-{i}.example.com\tAcct {i}\n')
        parser = cli.build_parser()
        args = parser.parse_args(['plan', '--cohort', ok_path])
        check('a 25-account cohort parses with no error', args.cohort, ok_path)



# ------------------------------------------- (e) the 2026-10-04 Campaigns tab

_OCT_TAB = os.path.join(_FIXTURES, 'campaigns_oct_2026', 'campaigns_tab.json')


def _oct_grid(*, flip_planning_live: bool = True) -> list[list]:
    """The live Campaigns tab exactly as read (read-only) on 2026-10-04 —
    Luka's redesign: `Approach`, `copy-angle` (was `use-case`), `Offer`,
    `Department`; 10 Planning rows, 35 archived email rows, 8 archived
    LinkedIn rows. `flip_planning_live` turns the 10 Planning rows Live and
    gives each a placeholder Smartlead id IN THE GRID (so the cell-to-route
    path is exercised end to end); the file on disk is never changed."""
    import copy
    with open(_OCT_TAB) as f:
        grid = copy.deepcopy(json.load(f)[sheet.CAMPAIGNS_RANGE])
    header = grid[0]
    status_i, id_i = header.index('Status'), header.index('Smartlead id')
    if flip_planning_live:
        for n, row in enumerate(grid[1:], start=2):
            if len(row) > status_i and row[status_i] == 'Planning':
                while len(row) <= id_i:
                    row.append('')
                row[status_i] = 'Live'
                row[id_i] = f'sl-row-{n}'
    return grid


def _oct_rows(grid: list[list] | None = None) -> list[models.CampaignRow]:
    grid = grid if grid is not None else _oct_grid()
    return sheet.read_campaigns(sheet.FixtureSheet({sheet.CAMPAIGNS_RANGE: grid}),
                                provider='smartlead')


def _oct_route(pick) -> tuple[list, dict]:
    stage = Ledger('planner', reasons.REASONS, reasons.FLAGS).stage('route')
    routed, _table = route.route_picks([pick], _oct_rows(), stage)
    return routed, stage.to_dict()


def _oct_id(name: str) -> str:
    return next(r.campaign_id for r in _oct_rows() if r.name == name)


def test_oct_tab_parses_ten_rows_from_the_new_columns() -> None:
    """The live 2026-10-04 header parses (the old reader raised SheetError
    on the missing `use-case` header); the 10 go-live rows take approach,
    function and use case from Approach / Department / copy-angle; every
    archived row (old `11-250/...` and `-` copy-angles, LinkedIn rows whose
    Approach cell says `li`) still parses; `Offer` and `seat` are ignored."""
    rows = _oct_rows(_oct_grid(flip_planning_live=False))
    by_status: dict[tuple[str, str], int] = {}
    for r in rows:
        by_status[(r.channel, r.status)] = by_status.get((r.channel, r.status), 0) + 1
    check('counts by (channel, status)', by_status,
          {('Email', 'Planning'): 10, ('Email', 'Archived'): 35, ('LinkedIn', 'Archived'): 8})

    planning = [r for r in rows if r.status == 'Planning']
    got = [(r.approach, r.function, r.target_levels, r.use_case, r.required_vars)
           for r in planning]
    want = [
        ('sales', 'Leasing', ('L4',), 'leasing-service', ('firstName', 'outreach_hook')),
        ('podcast', 'Leasing', ('L4',), 'guest-invite', ('firstName', 'outreach_hook')),
        ('mentorship', 'Leasing', ('L4',), 'advice', ('firstName', 'outreach_hook')),
        ('content', 'Leasing', ('L4',), 'leasing-time', ('firstName',)),
        ('sales', 'Leasing', ('L3',), 'slow-listing', ('firstName', 'listing_name')),
        ('podcast', 'Leasing', ('L3',), 'guest-invite', ('firstName', 'outreach_hook')),
        ('sales', 'Leasing', ('L2',), 'slow-listing', ('firstName', 'listing_name')),
        ('content', 'Leasing', ('L2',), 'leasing-time', ('firstName',)),
        ('sales', 'Leasing', ('L1',), 'follow-up-intro', ('firstName',)),
        ('content', 'Leasing', ('L1',), 'leasing-time', ('firstName',)),
    ]
    check('the 10 Planning rows read from the new columns', got, want)
    check('every Planning row agrees with its name (no name_mismatch)',
          [r.name for r in planning if r.name_mismatch], [])
    check('use_case equals the name last token (dispatch.use_case_token) on every Planning row',
          all(r.use_case == r.name.rsplit('/', 1)[-1] for r in planning), True)
    check('archived rows are exempt from the name check',
          [r.name for r in rows if r.status == 'Archived' and r.name_mismatch], [])
    li = next(r for r in rows if r.name == 'li/podcast/L4/Owner/no-note')
    check("LinkedIn row whose Approach cell says 'li' keeps the name's lane",
          (li.approach, li.use_case, li.campaign_id),
          ('podcast', 'podcast', 'li-podcast-l4-owner-no-note'))


def test_oct_tab_reordered_columns_still_parse() -> None:
    """Columns are found by header: the live layout with its columns
    reversed and its headers re-spelled reads to the same rows."""
    grid = _oct_grid()
    width = max(len(r) for r in grid)
    padded = [r + [''] * (width - len(r)) for r in grid]
    order = list(reversed(range(width)))
    reordered = [[row[i] for i in order] for row in padded]
    respell = {'copy-angle': 'Copy Angle', 'Approach': 'APPROACH', 'Department': ' department ',
               'Smartlead id': 'smartlead_id', 'Employee_range': 'employee range'}
    reordered[0] = [respell.get(h, h) for h in reordered[0]]
    check_true('the reorder moved name off column A', reordered[0][0] != 'name')
    check('reordered live layout reads the same rows', _oct_rows(reordered), _oct_rows(padded))


def test_oct_tab_ops_l4_routes_to_every_l4_row() -> None:
    """C-suite rows say Department Leasing, but all 38 L4 people in the test
    accounts are filed under function Ops: an L4 row never filters on the
    person's function (`models.ANY_FUNCTION_LEVELS`), so an Ops/L4 pick —
    or any other department's L4 — routes to each of the four L4 rows."""
    names = {'sales': 'sales/Leasing/L4/C-suite/11-250/leasing-service',
             'podcast': 'podcast/Leasing/L4/C-suite/11-250/guest-invite',
             'mentorship': 'mentorship/Leasing/L4/C-suite/11-250/advice',
             'content': 'content/Leasing/L4/C-suite/11-250/leasing-time'}
    for function in ('Ops', 'Maintenance'):
        for lane, name in names.items():
            pick = _pick(f'p-{function}-l4-{lane}', lane=lane, function=function, level='L4',
                         persona='Owner', employee_range='11-50',
                         sub_niches=('Third-party PM', 'Residential - Multifamily'))
            routed, _stage = _oct_route(pick)
            check(f'{function}/L4 {lane} routes to {name}',
                  [r.campaign_ids for r in routed], [(_oct_id(name),)])
    routed, _ = _oct_route(_pick('p-l4-sales-req', lane='sales', function='Ops', level='L4',
                                 persona='Owner', employee_range='51-250', sub_niches=()))
    check('the C-suite sales route requires outreach_hook (the existing hook gate holds it)',
          routed[0].required_vars if routed else None, ('firstName', 'outreach_hook'))


def test_oct_tab_persona_text_never_filters() -> None:
    """The L2 rows' persona cell reads 'Leasing Manager'; the system's L2
    persona token is 'Manager'. Persona is description only, so a
    Leasing/L2 'Manager' pick routes to both L2 rows."""
    for lane, name in (('sales', 'sales/Leasing/L2/Manager/11-250/slow-listing'),
                       ('content', 'content/Leasing/L2/Manager/11-250/leasing-time')):
        pick = _pick(f'p-l2-{lane}', lane=lane, function='Leasing', level='L2',
                     persona='Manager', employee_range='11-50', sub_niches=('Third-party PM',))
        routed, _ = _oct_route(pick)
        check(f"Leasing/L2 'Manager' routes to {name} (persona cell 'Leasing Manager')",
              [r.campaign_ids for r in routed], [(_oct_id(name),)])


def test_oct_tab_l1_content_routes_to_the_l1_row() -> None:
    """No more L1-content-folds-to-L2: an L1 content pick routes to the
    real L1 content row, and an L1 sales pick to the L1 sales row."""
    for lane, name in (('content', 'content/Leasing/L1/Agent/11-250/leasing-time'),
                       ('sales', 'sales/Leasing/L1/Agent/11-250/follow-up-intro')):
        pick = _pick(f'p-l1-{lane}', lane=lane, function='Leasing', level='L1', persona=None,
                     employee_range='11-50', sub_niches=('Third-party PM',))
        routed, _ = _oct_route(pick)
        check(f'Leasing/L1 {lane} routes to {name}',
              [r.campaign_ids for r in routed], [(_oct_id(name),)])


def test_oct_tab_other_departments_below_l4_never_route() -> None:
    """Below L4 the Department column filters: Ops/L3 and Maintenance/L2
    people never reach the Leasing rows (`route:no_live_row`, and
    `routable` is False). Fill's allocator applies the same Department rule
    and stops them `fill:no_row` before they are picked."""
    rows = _oct_rows()
    for function, level, lane in (('Ops', 'L3', 'sales'), ('Ops', 'L3', 'podcast'),
                                  ('Maintenance', 'L2', 'sales'),
                                  ('Maintenance', 'L2', 'content'), ('Ops', 'L1', 'content')):
        pick = _pick(f'p-{function}-{level}-{lane}', lane=lane, function=function, level=level,
                     persona=None, employee_range='11-50', sub_niches=('Third-party PM',))
        routed, stage = _oct_route(pick)
        check(f'{function}/{level} {lane}: not routed', len(routed), 0)
        check(f'{function}/{level} {lane}: route:no_live_row',
              [st['reason'] for st in stage['stopped']], ['route:no_live_row'])
        key = route.slice_key(pick)
        check(f'{function}/{level} {lane}: not routable at fill time',
              route.routable(rows, key, pick.sub_niches), False)


def test_oct_tab_name_mismatch_never_routes() -> None:
    """A Live row whose copy-angle disagrees with its name's last token (or
    whose Approach disagrees with its first) carries `name_mismatch` and
    routes nobody: a pick that fits it stops the declared
    `route:row_name_mismatch`, with the row in the detail. `routable`
    still counts it (a fixable tab defect, like a blank id), so the stop
    is loud at route. Archived rows are exempt."""
    grid = _oct_grid()
    header = grid[0]
    ca_i, ap_i, st_i = header.index('copy-angle'), header.index('Approach'), header.index('Status')
    by_name = {row[0]: row for row in grid[1:] if row}
    by_name['content/Leasing/L2/Manager/11-250/leasing-time'][ca_i] = 'leasing-tips'
    by_name['sales/Leasing/L1/Agent/11-250/follow-up-intro'][ap_i] = 'content'
    by_name['sales/Leasing/L4/Owner/11-250/owner-report'][ap_i] = 'podcast'   # archived
    rows = _oct_rows(grid)
    named = {r.name: r for r in rows}

    l2 = named['content/Leasing/L2/Manager/11-250/leasing-time']
    check_in('copy-angle mismatch is recorded on the row', "copy-angle 'leasing-tips'",
             l2.name_mismatch)
    check_in('Approach mismatch is recorded on the row', "Approach 'content'",
             named['sales/Leasing/L1/Agent/11-250/follow-up-intro'].name_mismatch)
    check('archived row with a mismatch is exempt',
          named['sales/Leasing/L4/Owner/11-250/owner-report'].name_mismatch, '')
    check('the Status cell is untouched by the check (still Live)',
          by_name['content/Leasing/L2/Manager/11-250/leasing-time'][st_i], 'Live')

    pick = _pick('p-l2-content-mm', lane='content', function='Leasing', level='L2',
                 persona='Manager', employee_range='11-50', sub_niches=('Third-party PM',))
    stage = Ledger('planner', reasons.REASONS, reasons.FLAGS).stage('route')
    routed, _ = route.route_picks([pick], rows, stage)
    stops = stage.to_dict()['stopped']
    check('mismatched row: nobody routed', len(routed), 0)
    check('mismatched row: declared reason', [st['reason'] for st in stops],
          ['route:row_name_mismatch'])
    check_in('... the detail names the row', 'content/Leasing/L2/Manager/11-250/leasing-time',
             stops[0]['detail'] if stops else '')
    check_true('route:row_name_mismatch is in the closed vocabulary and ROUTE_PRECEDENCE',
               'route:row_name_mismatch' in reasons.REASONS['route']
               and 'route:row_name_mismatch' in reasons.ROUTE_PRECEDENCE)
    check('fill still reads it routable (so the stop is loud at route)',
          route.routable(rows, route.slice_key(pick), pick.sub_niches), True)

    sales_pick = _pick('p-l2-sales-ok', lane='sales', function='Leasing', level='L2',
                       persona='Manager', employee_range='11-50', sub_niches=('Third-party PM',))
    stage = Ledger('planner', reasons.REASONS, reasons.FLAGS).stage('route')
    routed, _ = route.route_picks([sales_pick], rows, stage)
    check('a consistent sibling row still routes',
          [r.use_cases for r in routed], [('slow-listing',)])


def test_route_shared_segment_keeps_each_picks_campaign():
    """I2 (2026-10-05 integration pass). Two assigned picks in one dispatch
    segment with different rows BOTH route (no more
    `route:segment_conflict`); routing.json carries `person_campaign`
    (each pick's one campaign) and `require_by_campaign` (each campaign's
    own vars), so dispatch sends each person to the allocator's row."""
    import dataclasses
    rows = _alloc_rows()
    company = _company('c-shared', sub_niche=('Third-party PM',))

    def assigned(rid, row, lane):
        base = _pick(rid, lane=lane, function='Ops', level='L4', persona='C-suite',
                     employee_range='11-50', sub_niches=('Third-party PM',),
                     person=_person(rid), company=company)
        return dataclasses.replace(base, campaign_row=row)

    picks = [assigned('s-sales', 2, 'sales'), assigned('s-mentor', 8, 'mentorship'),
             assigned('s-sales-2', 2, 'sales')]
    stage = Ledger('planner', reasons.REASONS, reasons.FLAGS).stage('route')
    routed, table = route.route_picks(picks, rows, stage)
    stage.balance()
    d = stage.to_dict()
    check('shared segment: nobody stops', d['stopped'], [])
    check('shared segment: all three route', [r.pick.record_id for r in routed],
          ['s-sales', 's-mentor', 's-sales-2'])
    check('later picks in the segment are flagged merged',
          [f['id'] for f in d['flags'] if f['reason'] == 'route:segment_merged'],
          ['s-mentor', 's-sales-2'])
    (entry,) = table.values()
    mentor_cid = next(r.campaign_ids[0] for r in routed if r.pick.record_id == 's-mentor')
    check('the segment lists both campaigns', entry['campaigns'], sorted(['cid-l4-sales', mentor_cid]))
    check('each campaign keeps its own vars', entry['require_by_campaign']['cid-l4-sales'],
          ['firstName', 'l3_first_name', 'listing_days', 'listing_name'])
    pick_dicts = [{'record_id': p.record_id, 'channel': 'Email'} for p in picks]
    allow = route.with_people(table, pick_dicts, routed)
    check('allowlist = routed picks', allow['people'], ['s-mentor', 's-sales', 's-sales-2'])
    check('person_campaign pins each pick to its own row',
          allow[route.PERSON_CAMPAIGN_KEY],
          {'s-sales': 'cid-l4-sales', 's-mentor': mentor_cid, 's-sales-2': 'cid-l4-sales'})
    check('normalize_routing still reads exactly the segments (reserved keys skipped)',
          list(normalize_routing(allow)), list(table))


def test_route_no_e_row():
    """I3 (2026-10-05 integration pass): a pick whose lane has no row on the
    month tab still ROUTES by its campaign (demand is the channel's daily
    total); it is flagged `route:no_e_row` and write-back stops
    `writeback:no_lane_row` for that lane's E."""
    import dataclasses
    rows = _alloc_rows()

    def assigned(rid, row, lane):
        base = _pick(rid, lane=lane, function='Ops', level='L4', persona='C-suite',
                     employee_range='11-50', sub_niches=('Third-party PM',),
                     company=_company('c-' + rid, sub_niche=('Third-party PM',)))
        return dataclasses.replace(base, campaign_row=row)

    picks = [assigned('e-sales', 2, 'sales'), assigned('e-content', 9, 'content')]
    stage = Ledger('planner', reasons.REASONS, reasons.FLAGS).stage('route')
    routed, _ = route.route_picks(picks, rows, stage, {'Email:sales', 'Email:mentorship'})
    stage.balance()
    check('no_e_row: both route', [r.pick.record_id for r in routed], ['e-sales', 'e-content'])
    d = stage.to_dict()
    check('no_e_row: nothing stops', d['stopped'], [])
    flags = [f for f in d['flags'] if f['reason'] == 'route:no_e_row']
    check('no_e_row: content is flagged', [f['id'] for f in flags], ['e-content'])
    check_in('no_e_row detail names the lane', 'Email:content', flags[0]['detail'])
    check_true('route:no_e_row is a flag, not a stop',
               'route:no_e_row' in reasons.FLAGS['route']
               and 'route:no_e_row' not in reasons.REASONS['route'])
    stage = Ledger('planner', reasons.REASONS, reasons.FLAGS).stage('route')
    route.route_picks(picks, rows, stage)
    check('no e_lanes given: no flag',
          [f['reason'] for f in stage.to_dict()['flags'] if f['reason'] == 'route:no_e_row'], [])


def test_e_lanes_count_rows_with_blank_p():
    """The live Oct tab has a Mentorship row with blank P and no Content
    advice row: Mentorship is a home for E, Content is not."""
    fs = sheet.FixtureSheet(_alloc_ranges())
    demands, stops = sheet.read_demand(fs, _OCT5)
    lanes = sheet.e_lanes(demands, stops)
    check_in('Mentorship (blank P) has an E home', 'Email:mentorship', lanes)
    check_true('Content advice (no row) has none', 'Email:content' not in lanes, lanes)
    planned, _ = sheet.read_demand(fs, _OCT5, include_unplanned=True)
    check('include_unplanned: Mentorship reads planned 0',
          [(d.label, d.planned) for d in planned if d.label == 'Mentorship'], [('Mentorship', 0)])
    check('default read still stops Mentorship demand:no_demand',
          ('Mentorship', 'demand:no_demand') in stops, True)


def test_writeback_writes_e_on_every_lane_row():
    """Sends on a lane with no P still land in that lane's E (the Total
    row's E sums the lane rows); sends on a lane with no row stop
    `writeback:no_lane_row`; a pick stopped at route never counts as went."""
    plan_doc = {'date': '2026-10-05', 'accounts': [], 'picks': [
        {'record_id': 'w-mentor', 'lane': 'mentorship', 'channel': 'Email',
         'campaign_ids': ['cid-l4-mentor']},
        {'record_id': 'w-content', 'lane': 'content', 'channel': 'Email',
         'campaign_ids': ['cid-l4-content']},
        {'record_id': 'w-stopped', 'lane': 'sales', 'channel': 'Email', 'campaign_ids': []},
    ]}
    dispatch_report = {'pushed': 2}
    went, _notes = writeback_mod.went_ids(dispatch_report, plan_doc)
    check('went: the route-stopped pick never went', went, {'w-mentor', 'w-content'})
    fs = sheet.FixtureSheet(_alloc_ranges())
    saved = os.environ.get('SENDING_PROVIDER')
    os.environ['SENDING_PROVIDER'] = 'smartlead'
    try:
        with tempfile.TemporaryDirectory() as tmp:
            report = run.writeback(attio=cli._FixtureAttio(_ALLOC, dry_run=False), sheet=fs,
                                   dispatch_report=dispatch_report, plan_doc=plan_doc,
                                   today=_OCT5, apply=True, force=False, report_dir=tmp)
    finally:
        if saved is None:
            os.environ.pop('SENDING_PROVIDER', None)
        else:
            os.environ['SENDING_PROVIDER'] = saved
    check_true('writeback: balanced', report.get('balanced', False), report.get('unbalanced'))
    check('writeback: E written on the Mentorship row (blank P)', fs.writes,
          [("'Oct 2026'!K4", [[1]])])
    stops = {s['id']: s['reason'] for s in _stage(report, 'writeback')['stopped']}
    check('writeback: content has no row', stops.get('lane:Email:content'), 'writeback:no_lane_row')


def test_loop_cli_refuses_until_ported():
    """`loop` still drives the pre-persona chain, so the CLI refuses it."""
    import contextlib
    import io
    err = io.StringIO()
    with contextlib.redirect_stderr(err):
        code = cli.main(['loop'])
    check('loop refuses with exit 2', code, 2)
    check_in('and says why', 'not ported', err.getvalue())


def run_all() -> int:
    tests = [v for k, v in sorted(globals().items())
            if k.startswith('test_') and callable(v)]
    for t in tests:
        try:
            t()
        except Exception as e:  # one broken test never hides the rest
            FAILURES.append(f'{t.__name__} raised {type(e).__name__}: {e}')
    if FAILURES:
        print(f'{len(FAILURES)} FAILURES:')
        for f in FAILURES:
            print('-', f)
        return 1
    print(f'{len(tests)} test functions OK, {len(FAILURES)} failures')
    return 0


if __name__ == '__main__':
    sys.exit(run_all())
