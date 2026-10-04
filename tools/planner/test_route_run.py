"""
Tests for U3: `route.py`, `research.py`, `run.py`, `__main__.py`'s CLI wiring.
Stdlib only, no network, no subprocess, never `apply=True`:

    python3 -m tools.planner.test_route_run

Same FAILURES-list style as `tools/ingest/test_ledger.py` and
`tools/planner/test_sheet_writeback.py`.

Two halves: (a) unit tests over `route.py`/`research.py` with hand-built
`CampaignRow`/`PersonPick` objects, plus the real `campaigns_tab.json`
fixture for the routing-table contract test; (b) one full fixture dry batch
through `run.plan()`; (c) `run.writeback()` over the existing
`fixtures/dispatch_report.json` plus the plan file (b) just wrote.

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
    persona = models.persona_for('L2', 'Maintenance')
    check('persona_for L2 Maintenance override', persona, 'Supervisor')
    pick = _pick('r-nocid', lane='sales', function='Maintenance', level='L2',
                persona=persona, sub_niches=('Third-party PM',))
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
    }
    for entry in person_list:
        check('person_list entry keys', set(entry.keys()), want_keys)

    # Only the blank hook_status yields a stamp; 'draft' is already stamped.
    check('stamps: exactly one (blank hook_status)', len(stamps), 1)
    check('stamps: the blank one', stamps[0]['record_id'], 'res-blank')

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

def _demand_tab_rows() -> list[list]:
    # `day_columns` matches the header cell at 0-based index i and reads P
    # from that SAME index, E from i+1 — the merged day header sits directly
    # over the P column, never one cell to its right.
    header = ['', 'Sep 15'] + [''] * 60
    p_row = ['', 'P', 'E'] + [''] * 58
    return [
        header, p_row,
        ['Podcast', '4', '0'] + [''] * 58,
        ['Mentorship', '4', '0'] + [''] * 58,
        ['Sales', '6', '3'] + [''] * 58,   # preset E (3) disagrees with the honest computed
                                            # E (2, test_writeback's own inline dispatch
                                            # report crediting a1-p08/a1-p09): exercises
                                            # writeback:already_written
        ['Content advice', '', ''] + [''] * 58,      # demand:no_demand
        ['Partnerships', '5', '0'] + [''] * 58,      # demand:lane_dropped
        ['Referrals', '3', '0'] + [''] * 58,         # demand:unknown_lane
        ['Total', '', ''] + [''] * 58,
        ['', '', ''] + [''] * 58,                    # row 10, blank separator
        ['LinkedIn', '', ''] + [''] * 58,            # row 11, section label
        ['Podcast LinkedIn', '', ''] + [''] * 58,    # row 12, blank -> no_demand
        ['Mentorship LinkedIn', '', ''] + [''] * 58,  # row 13, blank -> no_demand
        ['Sales LinkedIn', '', ''] + [''] * 58,      # row 14, blank -> no_demand
        # LinkedIn content is the ONLY LinkedIn lane with real demand in
        # this fixture — Email content is blank (no_demand, above) too, so
        # a content-lane candidate at company-a1 has exactly one survivor:
        # (content, LinkedIn). That's what makes fill:no_linkedin_url and
        # fill:channel_busy reachable through the real pipeline.
        ['Content LinkedIn', '5', '0'] + [''] * 58,  # row 15
        ['LinkedIn total', '', ''] + [''] * 58,      # row 16
    ]


def _campaigns_range_with_linkedin_content_row() -> list[list]:
    """`campaigns_tab.json`'s range plus TWO appended rows — never a change
    to the shared 8-row fixture file itself:

    - the LinkedIn content/L2 row, matching `_build_fixture_universe`'s
      a1-p12.
    - a live Email `sales/Ops/L2` row (2026-09-17, the `fill:no_route` fix):
      the shared fixture's only live Email `sales` rows are `Ops/L3` (used
      by `a1-p08`) and `Maintenance/L2` with a blank id (used by `a1-p10`)
      — `a1-p09` needs its OWN genuinely live, budgeted, non-colliding
      `sales` slot to stay a real pick without reusing either of theirs
      (reusing `a1-p08`'s exact slice would collide, `fill:slice_taken`,
      now that `choose_slice`'s fallback no longer papers over an
      unroutable one).

    Plus one deliberately BROKEN Live row (2026-10-04): an Email
    `podcast/Ops/L3` row whose `copy-angle` (`podcast-invite`) disagrees
    with its name's last token (`guest-invite`) — `a3-p02` fits it, fill
    assigns them (a name mismatch is a fixable tab defect, `route.routable`
    reads it as routable), and route stops them `route:row_name_mismatch`.
    """
    import copy
    rows = copy.deepcopy(json.load(open(os.path.join(_FIXTURES, 'campaigns_tab.json')))
                         [sheet.CAMPAIGNS_RANGE])
    rows.append([
        'li/content/L2/Manager/no-note', 'Live', '', 'Property Management', ' Third-party PM',
        'L2', 'Manager', '11-250', 'content', 'first_name, outreach_hook',
        '', 'LinkedIn', 'li-content-l2',
    ])
    rows.append([
        'sales/Ops/L2/Manager/11-250/portfolio-review', 'Live', 'cid-ops-l2',
        'Property Management', ' Third-party PM, Multifamily', 'L2', 'Manager', '11-250',
        'portfolio-review', 'firstName, location',
    ])
    rows.append([
        'podcast/Ops/L3/Head/11-250/guest-invite', 'Live', 'cid-mismatch',
        'Property Management', ' Third-party PM, Owner-operator', 'L3', 'Department Head',
        '11-250', 'podcast-invite', 'firstName, outreach_hook', '', 'Email', '', '',
        'podcast', 'Ops',
    ])
    return rows


def _build_fixture_universe():
    """Seven companies, engineered against the REAL `account_state.py` /
    `accounts.py` / `fill.py` / `route.py` logic (all read in full while
    building this unit) to hit every accounts:* and fill:* reason at least
    once inside ONE `plan()` call."""
    companies = [
        _company('company-a1', name='Acme A1', domain='a1.example.com',
                 sub_niche=('Third-party PM',)),
        _company('company-a2', name='Acme A2', domain='a2.example.com',
                 sub_niche=('Third-party PM',)),
        _company('company-a3', name='Acme A3', domain='a3.example.com',
                 sub_niche=('Owner-operator',)),
        _company('company-a4', name='Acme A4', domain='a4.example.com'),   # over_batch
        _company('company-a5', name='Acme A5', domain='a5.example.com'),   # blocked
        _company('company-a6', name='Acme A6', domain=None),               # no_domain
        # Every live row in `fixtures/campaigns_tab.json` either requires
        # asset class Multifamily or constrains operator model to
        # Third-party PM alone (the content row) — an account whose only
        # known values are Owner-operator + Commercial / Retail fails every
        # one of them (`route._sub_niche_applies`), so node 2 must refuse
        # it before it can occupy a batch slot -> accounts:no_routable_row.
        _company('company-a7', name='Acme A7', domain='a7.example.com',
                 sub_niche=('Owner-operator', 'Commercial / Retail')),
    ]
    companies[4]['values']['sweep_state'] = [{'option': {'title': 'Blocked'}}]

    def sendable_person(record_id, *, company_id, level, slice_value, verification='Verified',
                        active_from='2026-09-10', do_not_contact=False,
                        contact_status=None, has_email=True):
        p = _person(record_id, name=record_id)
        p['values']['company'] = [{'target_record_id': company_id}]
        if has_email:
            p['values']['email_addresses'] = [{'email_address': f'{record_id}@x.com'}]
        p['values']['target_level'] = [{'value': level}]
        if slice_value is not None:
            p['values']['slice'] = [{'value': slice_value}]
        if verification is not None:
            p['values']['email_verification'] = [
                {'option': {'title': verification}, 'active_from': active_from}]
        p['values']['do_not_contact'] = [{'value': do_not_contact}]
        if contact_status is not None:
            p['values']['contact_status'] = [{'option': {'title': contact_status}}]
        return p

    # A4: one Available, valid-domain, emailable account that never gets
    # picked at all (batch size 3) -> accounts:over_batch.
    a4_person = sendable_person('a4-p1', company_id='company-a4', level='L3',
                                slice_value='Ops/L3/sales')

    # A1: exercises person_suppressed, no_email, not_verified, no_slice,
    # lane_mismatch, slice_taken, account_cap, plus 4 real picks.
    a1_people = [
        sendable_person('a1-p01', company_id='company-a1', level='L2', slice_value='Ops/L2/sales',
                        do_not_contact=True),                                    # suppressed
        sendable_person('a1-p02', company_id='company-a1', level='L2', slice_value='Ops/L2/sales',
                        has_email=False),                                        # no_email
        sendable_person('a1-p03', company_id='company-a1', level='L2', slice_value='Ops/L2/sales',
                        verification='Unverified'),                              # not_verified
        sendable_person('a1-p04', company_id='company-a1', level='L2', slice_value=None),  # no_slice
        sendable_person('a1-p05', company_id='company-a1', level='L3',
                        slice_value='Ops/L3/mentorship'),                        # lane_mismatch
        sendable_person('a1-p06', company_id='company-a1', level='L4',
                        slice_value='Ops/L4/podcast'),                           # PASS -> podcast
        sendable_person('a1-p07', company_id='company-a1', level='L4',
                        slice_value='Ops/L4/podcast'),                           # slice_taken
        sendable_person('a1-p08', company_id='company-a1', level='L3',
                        slice_value='Ops/L3/sales'),                             # PASS -> exhausted_use_cases
        # a1-p09 used to carry `Leasing/L2/sales` and PASS fill only to
        # die at `route:no_live_row` (the Leasing row is Planning, not Live) —
        # `test_writeback` below needs it to keep existing as a genuine
        # `sales`-lane PICK at company-a1 (it references this id directly,
        # crediting `Email:sales`), but that unroutable combination is now
        # exactly what `fill:no_route` catches BEFORE a pick is ever made
        # (2026-09-17). Re-slotted onto the new `Ops/L2/sales` row
        # (`cid-ops-l2`, `_campaigns_range_with_linkedin_content_row`) —
        # live, budgeted, and a different slice from `a1-p08`'s `Ops/L3/
        # sales` (reusing that exact slice would collide,
        # `fill:slice_taken`). `a1-p13`, below, now carries the old
        # `Leasing/L2/sales` role and proves `fill:no_route` instead.
        sendable_person('a1-p09', company_id='company-a1', level='L2',
                        slice_value='Ops/L2/sales'),                             # PASS -> routes
        sendable_person('a1-p10', company_id='company-a1', level='L2',
                        slice_value='Maintenance/L2/sales'),                     # PASS -> no_campaign_id
        sendable_person('a1-p11', company_id='company-a1', level='L1',
                        slice_value='Ops/L1/content'),                           # account_cap
        # a1-p12: LinkedIn content is the account's only survivor lane
        # (Email content has no demand at all, and no live Email `sales`
        # row matches Ops/L2 either) — see `_demand_tab_rows`'s comment.
        # A baked, already-valid slice (never worked, approach fits the
        # level) so `fill` only has to pick a CHANNEL for it, not derive
        # the lane too. Carries no LinkedIn URL at all -> fill:no_
        # linkedin_url. Adds NO enrollment of its own (unlike a
        # channel-busy scenario would need to), so it doesn't touch
        # `account_state`'s recency-based ranking that decides which 3 of
        # company-a1/a2/a3/a4 get picked.
        sendable_person('a1-p12', company_id='company-a1', level='L2',
                        slice_value='Ops/L2/content'),
        # a1-p13 (2026-09-17, replacing a1-p09's old role): `Leasing/L2/
        # sales` has no live row on EITHER channel for this fixture's real
        # Campaigns tab, while the Email `sales` lane still carries real
        # budget (`_demand_tab_rows`'s Sales row, P=6) — exactly the
        # incident `fill:no_route` exists to catch: `choose_slice` would
        # otherwise default this candidate onto Email and let
        # `budget.take` actually spend that demand (plus an account-cap
        # slot) on a pick nothing could ever route. Never worked, no
        # enrollment, so nothing else about it is special.
        sendable_person('a1-p13', company_id='company-a1', level='L2',
                        slice_value='Leasing/L2/sales'),                         # fill:no_route
    ]
    a1_enrollments = [
        {'id': {'record_id': 'enr-a1-1'},
         'values': {'person': [{'target_record_id': 'a1-p08'}],
                   'company': [{'target_record_id': 'company-a1'}],
                   'campaign_name': [{'value': 'sales/Ops/L3/Head/11-250/owner-reporting'}]}},
        {'id': {'record_id': 'enr-a1-2'},
         'values': {'person': [{'target_record_id': 'a1-p08'}],
                   'company': [{'target_record_id': 'company-a1'}],
                   'campaign_name': [{'value': 'sales/Ops/L3/Head/11-250/triage-escalation'}]}},
        # a1-p05's Ops/L3/mentorship slice is invalid for L3 since
        # 2026-10-04 (mentorship is an L4-only lane now; until then this row
        # was Ops/L4/sales, which became valid) — fill:lane_mismatch is the
        # point of this row. But fill only honours a
        # stored, invalid approach for someone already WORKED; a never-
        # worked person with an invalid approach gets re-laned instead
        # (`fill.fill_account`'s re-lane block). One prior enrollment
        # makes a1-p05 worked, same trick as `p-wrong-lane` in
        # `test_accounts_fill`'s canonical fixtures.
        {'id': {'record_id': 'enr-a1-3'},
         'values': {'person': [{'target_record_id': 'a1-p05'}],
                   'company': [{'target_record_id': 'company-a1'}],
                   'campaign_name': [{'value': 'sales/Ops/L4/Owner/11-250/owner-reporting'}]}},
    ]

    # A2: catch_all_cap, bench_stale, no_lane_demand, plus 1 real pick. That
    # pick's id ('person-p4') deliberately matches one of the ids
    # `fixtures/dispatch_report.json` stops at `push` — `writeback`'s own
    # tests reuse the exact plan this dry batch writes, so the mentorship
    # lane and company-a2's account both come up empty-handed in `went`,
    # exercising 'writeback:nothing_executed' and 'sweep:not_dispatched'.
    a2_people = [
        sendable_person('person-p4', company_id='company-a2', level='L4',
                        slice_value='Ops/L4/mentorship', verification='Catch-all'),  # PASS -> mentorship
        sendable_person('a2-p02', company_id='company-a2', level='L3',
                        slice_value='Ops/L3/sales', verification='Catch-all'),   # catch_all_cap
        # a2-p03 moved to `Ops/L3/sales` 2026-09-17, same reason as a1-p02/
        # a1-p03 above: `Leasing/L2/sales` has no live row at all, so it
        # would now stop `fill:no_route` before the bench-staleness check
        # this row exists to prove ever ran.
        sendable_person('a2-p03', company_id='company-a2', level='L3',
                        slice_value='Ops/L3/sales', active_from='2026-01-01'),  # bench_stale
        sendable_person('a2-p04', company_id='company-a2', level='L1',
                        slice_value='Ops/L1/content'),                           # no_lane_demand
    ]

    # A3: used to prove `route:sub_niche_excluded` — `Ops/L3/sales`
    # (`Third-party PM` only) against an Owner-operator-only account,
    # fill passing cleanly and route catching the mismatch. 2026-09-17:
    # `fill`'s own routability pre-check now catches that exact
    # combination FIRST (`fill:no_route`, same fix that closed
    # `route:no_live_row`'s hole above) since it's genuinely unroutable on
    # every channel while Email `sales` demand remains — so `route:sub_
    # niche_excluded` moves to the dedicated `test_route_sub_niche_
    # excluded` unit test (calls `route.matching_rows`/`route_picks`
    # directly, the same footing `route:channel_mismatch` was already on).
    # `a3-p01` is re-slotted onto `Ops/L4/podcast`: `cid-podcast`'s own
    # sub-niches list includes `Owner-operator`, so this account's real
    # PM-owner person now survives fill genuinely (not via the fallback)
    # and still exists as a real pick for `test_writeback` below, which
    # references this id directly.
    # `a3-p02` (2026-10-04): an L3 podcast person whose only matching Live
    # row is the deliberately name-mismatched `podcast/Ops/L3/.../guest-
    # invite` row (`_campaigns_range_with_linkedin_content_row`) ->
    # `route:row_name_mismatch`, through the real pipeline.
    a3_people = [sendable_person('a3-p01', company_id='company-a3', level='L4',
                                 slice_value='Ops/L4/podcast'),
                 sendable_person('a3-p02', company_id='company-a3', level='L3',
                                 slice_value='Ops/L3/podcast')]

    # A6: needs one emailable person just so account_state reads it
    # Available (not Exhausted) BEFORE the domain check ever runs — the
    # state check (precedence 1) always comes before accounts:no_domain
    # (precedence 2), so a domain-less, people-less company would stop
    # 'accounts:not_available' first and never demonstrate no_domain at all.
    a6_people = [sendable_person('a6-p01', company_id='company-a6', level='L2',
                                 slice_value='Ops/L2/sales')]

    # A7: same reason — needs one emailable person to read Available before
    # the sub-niche routability check (precedence 3) ever runs.
    a7_people = [sendable_person('a7-p01', company_id='company-a7', level='L2',
                                 slice_value='Ops/L2/sales')]

    people = [a4_person] + a1_people + a2_people + a3_people + a6_people + a7_people
    enrollments = a1_enrollments

    universe = (companies, people, enrollments)
    return universe


def test_plan_full_fixture_dry_batch():
    companies, people, enrollments = _build_fixture_universe()
    attio = _FixtureAttio(companies, people, enrollments)
    fs = sheet.FixtureSheet({
        "'Sep 2026'!A1:BM20": _demand_tab_rows(),
        sheet.CAMPAIGNS_RANGE: _campaigns_range_with_linkedin_content_row(),
    })

    with tempfile.TemporaryDirectory() as tmp:
        # `run.plan()` reaches `route.py`, which reads the Campaigns tab
        # through `sheet.read_campaigns()` with no explicit provider —
        # this fixture's ids live in the `Instantly id` column only, so the
        # provider is pinned for the duration rather than inherited from
        # the shell. Same class of environment leak WP10's ledger records
        # (a test reaching a live vendor because a key was exported).
        _had_provider = 'SENDING_PROVIDER' in os.environ
        _saved_provider = os.environ.get('SENDING_PROVIDER')
        os.environ['SENDING_PROVIDER'] = 'instantly'
        try:
            report = run.plan(attio=attio, sheet=fs, today=_TODAY, accounts=3, apply=False,
                              out_dir=tmp, report_dir=tmp)
        finally:
            if _had_provider:
                os.environ['SENDING_PROVIDER'] = _saved_provider
            else:
                os.environ.pop('SENDING_PROVIDER', None)

        check_true('plan(): balanced', report.get('balanced', False),
                  report.get('unbalanced'))
        check('plan(): not applied', report.get('applied'), False)
        check_true('attio recorded zero writes', attio.writes == 0)

        stages = {s['name']: s for s in report['stages']}
        for name, stage in stages.items():
            check(f'{name}: arrived == passed + stopped', stage['arrived'],
                 stage['passed'] + len(stage['stopped']))
            for stopped in stage['stopped']:
                check_in(f'{name}: stop reason in closed vocabulary',
                        stopped['reason'], reasons.REASONS[name])

        want_demand = {'demand:no_demand', 'demand:lane_dropped', 'demand:unknown_lane'}
        got_demand = {s['reason'] for s in stages['demand']['stopped']}
        check_true('all 3 reachable demand reasons fired', want_demand <= got_demand,
                  got_demand)

        # `accounts:cohort_unavailable` is reachable only through
        # `pick_cohort` (`test_accounts_fill.py`'s own cohort tests), never
        # through `pick_accounts` (this fixture's own path) — so it is
        # deliberately excluded from the reachable set here, not a gap in
        # `reasons.REASONS['accounts']` itself.
        #
        # `accounts:no_routable_row` joined the exclusion 2026-09-17, once
        # `fixtures/campaigns_tab.json` grew the real 9-row LinkedIn block
        # (`04-decision-layer.md`/`11-linkedin-heyreach.md`'s actual live
        # sheet, read verbatim into the fixture): the podcast and
        # mentorship LinkedIn rows carry a BLANK sub-niche cell (column D
        # is `''` on the real tab, unlike every email row), so
        # `route._sub_niche_applies` treats them as applying to every
        # account regardless of sub-niche — `accounts._has_routable_row`
        # (channel-blind by design) now finds at least one live, unconstrained
        # row for ANY sub-niche combination, so no company can ever fail
        # every live row on sub-niche grounds any more (company-a7, engineered
        # for exactly that, now survives to `accounts:over_batch` instead —
        # see its own comment above). This is the real system's actual
        # behaviour today, not a fixture bug: `test_accounts_fill.py`'s
        # dedicated `test_pick_accounts_no_routable_row` (a hand-built,
        # single-row tab with no LinkedIn block) still proves the reason
        # itself works.
        want_accounts = reasons.REASONS['accounts'] - {
            'accounts:cohort_unavailable', 'accounts:no_routable_row'}
        got_accounts = {s['reason'] for s in stages['accounts']['stopped']}
        check_true('all 2 pick_accounts reasons fired (of 4; see the two exclusions above)',
                  want_accounts <= got_accounts, got_accounts)

        # `fill:channel_busy` is deliberately excluded from the reachable
        # set here: proving it needs an enrollment carrying a real
        # `enrolled_date`, and `account_state`'s own account-ranking
        # (`pick_accounts`'s fillable/recency sort) reads that SAME field
        # off EVERY enrollment to decide which of company-a1/a2/a3/a4 are
        # among the batch's 3 picks — giving any of them a dated
        # enrollment drops it below the other, undated ones and silently
        # swaps who gets picked, breaking this fixture's carefully tuned
        # account order. `test_accounts_fill.py`'s dedicated
        # `test_fill_channel_busy_*` tests exercise it directly instead,
        # against an isolated account with no such ranking to disturb.
        #
        # `fill:no_lane_demand` and `fill:account_cap` joined the exclusion
        # 2026-09-17 for the SAME reason `accounts:no_routable_row` did:
        # the real tab's `li/content` rows span `L1,L2` (not L2-only, the
        # synthetic row this fixture used to append on its own), so a1-p11
        # and a2-p04 (both engineered to fall through to Email content with
        # zero demand and hit `account_cap`/`no_lane_demand` there) now find
        # a routable, budgeted LinkedIn content lane instead and stop
        # `fill:no_linkedin_url` (neither carries a `linkedin` value) —
        # honest given today's real tab, and still exercised directly by
        # `test_accounts_fill.py`'s `test_fill_no_lane_demand_isolated`,
        # `test_fill_catch_all_cap_isolated` and
        # `test_fill_linkedin_account_cap_email_unaffected`.
        #
        # `fill:no_route` (2026-09-17, new): `a1-p13` proves it directly
        # (`Leasing/L2/sales`, no live row on either channel, Email `sales`
        # still has budget) — see `models.NO_ROUTE`'s docstring for the
        # incident this closes.
        want_fill = reasons.REASONS['fill'] - {
            'fill:channel_busy', 'fill:no_lane_demand', 'fill:account_cap'}
        got_fill = {s['reason'] for s in stages['fill']['stopped']}
        check_true('all 10 non-excluded fill reasons fired (of 13; see the exclusions above)',
                  want_fill <= got_fill, got_fill)

        # `route:channel_mismatch`, `route:no_live_row` and `route:sub_
        # niche_excluded` are ALL deliberately excluded from the reachable
        # set here, on the same footing as `accounts:cohort_unavailable`
        # above: each needs a PersonPick whose channel/slice is one
        # `fill.choose_slice` would NOT have found routable, and `fill`'s
        # own routability pre-check (the same `route.routable` /
        # `route.matching_rows` call `route_picks` uses) makes that
        # structurally impossible to construct through the real pipeline
        # as of 2026-09-17 (`fill:no_route`, above) — a pick would have to
        # survive `budget.take()` on a (lane, channel) combo that was
        # never a "survivor" precisely because it wasn't routable, and
        # that combo now stops at `fill` instead. `a1-p09` and `a3-p01`
        # used to demonstrate `route:no_live_row` and `route:sub_niche_
        # excluded` this way; both are re-slotted onto genuinely live rows
        # above so they still exist as real picks for `test_writeback`
        # below, which references their ids directly. The dedicated unit
        # tests in this file's section (a) (`test_route_no_live_row`,
        # `test_route_channel_mismatch_*`, `test_route_sub_niche_
        # excluded`) exercise `route.matching_rows`/`route_picks` directly
        # instead, which is the actual contract this code needs proven,
        # not a contrived fixture shape here.
        want_route = reasons.REASONS['route'] - {
            'route:channel_mismatch', 'route:no_live_row', 'route:sub_niche_excluded'}
        got_route = {s['reason'] for s in stages['route']['stopped']}
        check_true('all 3 non-excluded route reasons fired (of 6; see the exclusions above)',
                  want_route <= got_route, got_route)
        mismatch_stop = next((st for st in stages['route']['stopped']
                              if st['id'] == 'a3-p02'), None)
        check('a3-p02 (fits only the name-mismatched row) stops route:row_name_mismatch',
              (mismatch_stop or {}).get('reason'), 'route:row_name_mismatch')
        check_in('... and the stop detail names the row',
                 'podcast/Ops/L3/Head/11-250/guest-invite', (mismatch_stop or {}).get('detail', ''))
        check('the run report lists the mismatched row by name, with the declared reason',
              [(m['name'], m['reason']) for m in
               report['report'].get('campaign_rows_name_mismatch', [])],
              [('podcast/Ops/L3/Head/11-250/guest-invite', 'route:row_name_mismatch')])

        no_person_twice = set()
        collision = False
        for stage in report['stages']:
            for s in stage['stopped']:
                if s['id'] in no_person_twice:
                    collision = True
                no_person_twice.add(s['id'])
        check_true('no id stopped twice across stages', not collision)

        artifacts = report['artifacts']
        for key in ('plan', 'routing', 'research', 'refill', 'run_report'):
            path = artifacts.get(key)
            check_true(f'artifact {key} path present', bool(path))
            check_true(f'artifact {key} exists', path and os.path.exists(path))
            with open(path) as f:
                json.load(f)   # parses

        with open(artifacts['routing']) as f:
            table = json.load(f)
        check_true('routing table is non-empty', len(table) > 0)

        with open(artifacts['plan']) as f:
            plan_doc = json.load(f)

        # The 25-account rule's planner half (decisions.md 2026-09-15): the
        # routing.json a plan writes carries the batch allowlist, and it is
        # EXACTLY this plan's picks — same list, one source, so dispatch can
        # never route a person the plan didn't pick.
        check_in("routing.json carries the reserved `people` key", 'people', table)
        check('routing.json `people` == the plan\'s picks',
              table.get('people'),
              sorted({p['record_id'] for p in plan_doc['picks'] if p.get('record_id')}))
        check_true('`people` is never a segment key',
                   'people' not in normalize_routing(table),
                   sorted(normalize_routing(table)))
        check_in("routing.json also carries the 2026-09-16 `channels` reserved key",
                'channels', table)
        check_in("...and `person_channel`", 'person_channel', table)
        reserved = {'people', 'channels', 'person_channel'}
        check_true('every other routing key is still a real segment key',
                   all(' / ' in k for k in table if k not in reserved),
                   sorted(table))
        check_true('none of the three reserved keys is ever a segment key',
                   not (reserved & set(normalize_routing(table))),
                   sorted(normalize_routing(table)))

    # separately: demand:no_day_column, reached the SAME way the documented
    # `--fixtures DIR` CLI dry batch reaches it — `sheet.FixtureSheet.
    # from_dir`, not a hand-opened file. `sheet_no_day.json` lives in its
    # own `fixtures/no_day/` subdirectory, never alongside `sheet_sep_2026.
    # json` in the main `fixtures/` dir: `from_dir` merges every `*.json` it
    # finds into one range table, so the two files sharing the same A1 key
    # ('Sep 2026'!A1:BM12) would let whichever sorts last silently clobber
    # the other — `sheet_sep_2026.json` always would, making this case
    # unreachable through `--fixtures tools/planner/fixtures` no matter what
    # the CLI's own docstring promises.
    no_day_sheet = sheet.FixtureSheet.from_dir(os.path.join(_FIXTURES, 'no_day'))
    _demands, stops = sheet.read_demand(no_day_sheet, _TODAY)
    check_true('demand:no_day_column reachable via FixtureSheet.from_dir',
              any(r == 'demand:no_day_column' for _l, r in stops), stops)

    return plan_doc


# ----------------------------------------------------------- (c) writeback

def test_writeback():
    """`fixtures/dispatch_report.json` is shared with `test_sheet_writeback.py`
    (its own `person-p1..p5` fixture ids), so it is never edited here —
    this test instead builds its OWN dispatch report, inline, referencing
    this SAME plan doc's real picks (`a1-p08`/`a1-p09`/`a1-p10`, all lane
    `sales` on `company-a1`, plus `a3-p01` on `company-a3`). The old
    version of this test fed the shared fixture's disjoint `person-p1..p5`
    ids against this plan doc, which share no ids with it at all
    (`tools/planner/CLAUDE.md`'s "known, pre-existing fallout" gotcha).
    This dispatch report stops `a3-p01` at `route` and `a1-p10` at `push`,
    so the corrected `went_ids` (capped at dispatch's own `pushed: 2`,
    never a bare subtraction) has exactly one honest answer: `a1-p08` and
    `a1-p09` went, both `sales`, both on `company-a1`."""
    plan_doc = test_plan_full_fixture_dry_batch()

    dispatch_report = {
        'tool': 'ingest', 'run_id': '2026-09-15-dispatch', 'label': 'dispatch',
        'started': '2026-09-15T12:00:00Z', 'ended': '2026-09-15T12:02:00Z',
        'applied': False,
        'stages': [
            {'name': 'dispatch', 'arrived': 4, 'passed': 4, 'stopped': [], 'flags': [],
             'seconds': 0.01},
            {'name': 'route', 'arrived': 4, 'passed': 3, 'flags': [], 'seconds': 0.01,
             'stopped': [
                 {'id': 'a3-p01', 'reason': 'route:campaign_failed_preflight',
                  'detail': 'cid-leasing'},
             ]},
            {'name': 'preflight', 'arrived': 3, 'passed': 3, 'stopped': [], 'flags': [],
             'seconds': 0.01},
            {'name': 'push', 'arrived': 3, 'passed': 2, 'flags': [], 'seconds': 0.01,
             'stopped': [
                 {'id': 'a1-p10', 'reason': 'push:exhausted_use_cases', 'detail': ''},
             ]},
        ],
        'cost': {'instantly_pushes': 2},
        'timings': {'total_seconds': 0.03,
                    'by_stage': {'dispatch': 0.01, 'route': 0.01, 'preflight': 0.01,
                                 'push': 0.01}},
        'balanced': True, 'unbalanced': [],
        'report': {
            'routed': 3, 'pushed': 2, 'exhausted_use_cases': 1, 'already_enrolled': 0,
            'unrouted_people': 0,
            'by_campaign': {
                'cid-ops-owner': {'name': 'sales/Ops/L3/Head/11-250/owner-reporting',
                                  'routed': 2},
                'cid-ops-triage': {'name': 'sales/Ops/L3/Head/11-250/triage-escalation',
                                   'routed': 1},
            },
            'unrouted_segments': [], 'held_missing_variables': 0, 'held_preflight': 0,
            'already_in_instantly': 0,
        },
    }

    # Pin down went_ids()'s own answer before running it through the full
    # writeback pipeline below — this is the "honest" assertion the old
    # fixture never let anyone make: exactly 2 people, exactly these ids.
    went, went_notes = writeback_mod.went_ids(dispatch_report, plan_doc)
    check('went_ids(): exactly the 2 pushed picks', went, {'a1-p08', 'a1-p09'})
    check_true('went_ids(): no "forced empty" / mismatch notes',
              not any('forced empty' in n for n in went_notes), went_notes)

    executed = writeback_mod.executed_by_lane(plan_doc, went)
    check('executed_by_lane(): E per lane comes from the 2 went picks\' own lane '
         '(both Email — the fixture universe predates the LinkedIn channel)',
         executed, {models.lane_key('Email', 'sales'): 2})

    sweep = writeback_mod.sweep_updates(plan_doc, went)
    by_account = {u['record_id']: u for u in sweep}
    check("sweep: company-a1 (both went picks) flips, no stop",
         (by_account['company-a1']['went'], by_account['company-a1']['stop']), (2, None))
    check("sweep: company-a2 (its only pick was on hold) does not flip",
         by_account['company-a2']['stop'], 'sweep:not_dispatched')
    check("sweep: company-a3 (its pick stopped at route) does not flip",
         by_account['company-a3']['stop'], 'sweep:not_dispatched')

    companies, people, enrollments = _build_fixture_universe()
    attio = _FixtureAttio(companies, people, enrollments)
    fs = sheet.FixtureSheet({
        "'Sep 2026'!A1:BM20": _demand_tab_rows(),
        sheet.CAMPAIGNS_RANGE: _campaigns_range_with_linkedin_content_row(),
    })

    with tempfile.TemporaryDirectory() as tmp:
        report = run.writeback(attio=attio, sheet=fs, dispatch_report=dispatch_report,
                               plan_doc=plan_doc, today=_TODAY, apply=False, force=False,
                               report_dir=tmp)

    check_true('writeback(): balanced', report.get('balanced', False), report.get('unbalanced'))
    check_true('FixtureSheet.writes stayed empty', fs.writes == [])

    check('writeback(): report["report"]["went"] matches went_ids()',
         report['report']['went'], sorted(went))
    check('writeback(): report["report"]["executed_by_lane"] matches',
         report['report']['executed_by_lane'], executed)

    stages = {s['name']: s for s in report['stages']}
    for name in ('writeback', 'sweep'):
        stage = stages[name]
        check(f'{name}: arrived == passed + stopped', stage['arrived'],
             stage['passed'] + len(stage['stopped']))

    got_writeback = {s['reason'] for s in stages['writeback']['stopped']}
    check_in('writeback:nothing_executed fired (podcast/mentorship/content: E=0)',
            'writeback:nothing_executed', got_writeback)
    # The Sales row's preset E (3, `_demand_tab_rows`) genuinely disagrees
    # with the honest computed E (2, from the 2 real went picks) — this is
    # what should still make already_written fire, not an artifact of
    # crediting every plan pick.
    check_in('writeback:already_written fired (preset E=3 genuinely disagrees with computed E=2)',
            'writeback:already_written', got_writeback)

    got_sweep = {s['reason'] for s in stages['sweep']['stopped']}
    check_in('sweep:not_dispatched fired', 'sweep:not_dispatched', got_sweep)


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
    `routable` is False, so fill stops them `fill:no_route` before they
    can spend demand)."""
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
    `route:row_name_mismatch`, with the row in the detail. Fill still
    counts it routable (a fixable tab defect, like a blank id), so the stop
    is loud at route, never a silent `fill:no_route`. Archived rows are
    exempt."""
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


def run_all() -> int:
    tests = [v for k, v in sorted(globals().items())
            if k.startswith('test_') and callable(v)]
    for t in tests:
        t()
    if FAILURES:
        print(f'{len(FAILURES)} FAILURES:')
        for f in FAILURES:
            print('-', f)
        return 1
    print(f'{len(tests)} test functions OK, {len(FAILURES)} failures')
    return 0


if __name__ == '__main__':
    sys.exit(run_all())
