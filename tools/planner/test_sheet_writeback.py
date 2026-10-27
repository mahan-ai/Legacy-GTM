"""
Tests for the spine (unit U1): `models.py`'s small pure helpers, `reasons.py`'s
closed vocabulary, `sheet.py`'s readers/writer/helpers, and `writeback.py`.
Stdlib only, no network, no subprocess:

    python3 -m tools.planner.test_sheet_writeback

Same FAILURES-list style as `tools/finder/test_finder.py` and
`tools/ingest/test_ledger.py`.
"""
from __future__ import annotations

import copy
import dataclasses
import importlib
import json
import os
import sys
import tempfile
from datetime import date

from .models import (
    AccountPick, DailyTotal, Demand, PERSONA_LEVEL, PERSONAS, PersonPick, SHEET_CHANNEL_ROWS,
    SHEET_LANE_ROWS, active_from, lane_key, parse_slice, parse_status, persona_from_level_role,
)
from .reasons import FILL_PRECEDENCE, FLAGS, PLANNER_STAGES, REASONS, ROUTE_PRECEDENCE
from .sheet import (
    CAMPAIGNS_RANGE, DEMAND_RANGE_FMT, RULES_RANGE, GsheetsCLI, FixtureSheet, SheetError,
    _parse_share, col_letter, day_columns, max_per_level, month_tab, read_campaigns,
    read_daily_totals, read_demand, read_rules, share_51_250, write_executed,
)
from .writeback import apply_sweep_state, executed_by_lane, sweep_updates, went_ids

FAILURES: list[str] = []
_FIXTURES = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'fixtures')
_DAY = date(2026, 9, 15)


def check(label: str, got, want) -> None:
    if got != want:
        FAILURES.append(f"{label}\n     got  {got!r}\n     want {want!r}")


def check_true(label: str, ok: bool, detail=None) -> None:
    if not ok:
        suffix = f' — {detail!r}' if detail else ''
        FAILURES.append(f"{label}  (false){suffix}")


def _load(name: str) -> dict:
    with open(os.path.join(_FIXTURES, name)) as f:
        return json.load(f)


# --------------------------------------------------------------- models.py


def _run_mod():
    """`run` imported lazily: it pulls in fill/route/accounts, which other
    units rewrite in parallel, so a sibling mid-edit fails only the tests
    that go through `run`, by name, not this whole spine suite at import."""
    from . import run
    return run


def test_persona_from_level_role() -> None:
    """The fallback when `tools.finder.persona` cannot label a title (C6):
    exact level + role_type only, never a guess."""
    check("L4 is C-suite whatever the role", persona_from_level_role('L4', 'Operations'), 'C-suite')
    check("L4 with no role is still C-suite", persona_from_level_role('L4', None), 'C-suite')
    check("L3 Leasing", persona_from_level_role('L3', 'Leasing'), 'Head of leasing')
    check("L3 Operations", persona_from_level_role('L3', 'Operations'), 'Head of operations')
    check("L2 Leasing", persona_from_level_role('L2', 'Leasing'), 'Leasing manager')
    check("L1 Leasing", persona_from_level_role('L1', ' Leasing '), 'Leasing agent')
    check("L3 Property Management -> None", persona_from_level_role('L3', 'Property Management'),
          None)
    check("no level -> None", persona_from_level_role(None, 'Leasing'), None)
    check("L2 Operations -> None (no such persona)", persona_from_level_role('L2', 'Operations'),
          None)
    check("every derived persona is a declared one with the right level",
          all(PERSONA_LEVEL[persona_from_level_role(lv, rt)] == lv
              for lv, rt in (('L4', ''), ('L3', 'Leasing'), ('L3', 'Operations'),
                             ('L2', 'Leasing'), ('L1', 'Leasing'))), True)
    check("PERSONA_LEVEL covers exactly PERSONAS", set(PERSONA_LEVEL), set(PERSONAS))


def test_parse_slice() -> None:
    check("three tokens", parse_slice('Ops/L3/sales'), ('Ops', 'L3', 'sales'))
    check("two tokens -> trailing None", parse_slice('Ops/L4'), ('Ops', 'L4', None))
    check("one token -> two trailing Nones", parse_slice('Ops'), ('Ops', None, None))
    check("blank -> all None", parse_slice(''), (None, None, None))
    check("None -> all None", parse_slice(None), (None, None, None))


def test_active_from() -> None:
    record = {'values': {'email_verification': [
        {'active_from': '2026-08-20T00:00:00.000000000Z', 'option': {'title': 'Verified'}},
    ]}}
    check("parses the first 10 chars of active_from", active_from(record, 'email_verification'),
          date(2026, 8, 20))
    check("missing slug -> None", active_from({'values': {}}, 'email_verification'), None)
    check("no values at all -> None", active_from({}, 'email_verification'), None)
    bad = {'values': {'email_verification': [{'active_from': 'not-a-date'}]}}
    check("unparseable -> None", active_from(bad, 'email_verification'), None)


def test_person_pick_to_dict_is_json_safe() -> None:
    pick = PersonPick(
        record_id='person-1', account_id='acct-1', name='Jamie Doe', email='jamie@acme.com',
        verification='Verified', verified_on=date(2026, 9, 1), slice='Ops/L3/sales',
        function='Ops', level='L3', persona='Head of leasing', employee_range='11-250',
        sub_niches=('Third-party PM',), lane='sales', tried_use_cases=frozenset({'owner-reporting'}),
        person={'id': {'record_id': 'person-1'}}, company={'id': {'record_id': 'acct-1'}},
    )
    as_dict = pick.to_dict()
    check("no raw person object leaks", 'person' in as_dict, False)
    check("no raw company object leaks", 'company' in as_dict, False)
    check("verified_on serialises as ISO text", as_dict['verified_on'], '2026-09-01')
    check("tried_use_cases serialises as a sorted list", as_dict['tried_use_cases'],
          ['owner-reporting'])
    json.dumps(as_dict)  # raises if anything non-primitive slipped through
    check("C3 keys present with their defaults",
          {k: as_dict[k] for k in ('campaign_row', 'campaign_ids', 'use_case', 'needs_contact',
                                   'persona_source', 'company_domain', 'job_title')},
          {'campaign_row': None, 'campaign_ids': [], 'use_case': None, 'needs_contact': False,
           'persona_source': 'record', 'company_domain': None, 'job_title': None})
    # PLN-2 (sales hook x magnet, CONTEXT.md §3.7): `tried_magnets` defaults
    # to an empty frozenset, and to_dict must leave the key OUT entirely
    # then, byte for byte, same as every pick before this feature existed —
    # never present-but-empty.
    check("non-magnet pick's to_dict has no tried_magnets key at all", 'tried_magnets' in as_dict, False)
    plain_dict = dataclasses.replace(pick, tried_magnets=frozenset()).to_dict()
    check("byte for byte identical whether tried_magnets is explicit-empty or left at its default",
          plain_dict, as_dict)

    with_magnets = dataclasses.replace(pick, tried_magnets=frozenset({'91', '90'})).to_dict()
    check("a magnet pick's to_dict DOES carry tried_magnets, sorted",
          with_magnets.get('tried_magnets'), ['90', '91'])
    check("every other key is unchanged by adding tried_magnets",
          {k: v for k, v in with_magnets.items() if k != 'tried_magnets'}, as_dict)
    json.dumps(with_magnets)

    allocated = dataclasses.replace(
        pick, campaign_row=7, campaign_id='cid-1', use_case='owner-reporting',
        needs_contact=True, persona_source='title', company_domain='acme.com',
        job_title='VP of Leasing')
    as_dict = allocated.to_dict()
    check("C3 keys carry the allocator's values",
          {k: as_dict[k] for k in ('campaign_row', 'campaign_ids', 'use_case', 'needs_contact',
                                   'persona_source', 'company_domain', 'job_title')},
          {'campaign_row': 7, 'campaign_ids': ['cid-1'], 'use_case': 'owner-reporting',
           'needs_contact': True, 'persona_source': 'title', 'company_domain': 'acme.com',
           'job_title': 'VP of Leasing'})
    check("every pre-2026-10-05 key is still there",
          {'record_id', 'account_id', 'lane', 'slice', 'persona', 'channel'} <= set(as_dict), True)
    check("C3: the single `campaign_id` key is gone (campaign_ids only)",
          'campaign_id' in as_dict, False)
    json.dumps(as_dict)


def test_account_pick_to_dict_new_keys() -> None:
    pick = AccountPick(
        record_id='acct-1', name='Acme', domain='acme.com', employee_range='11-250',
        sub_niches=('Third-party PM',), view=None, last_touch=None, benched_emailable=0,
        distinct_slices=0, company={}, people=(), enrollments=(),
        fillable=2, bank_candidates=3, levels_with_candidates=('L4', 'L3'),
        people_found_at='2026-10-05')
    as_dict = pick.to_dict()
    check("bank_candidates", as_dict['bank_candidates'], 3)
    check("levels_with_candidates as a list", as_dict['levels_with_candidates'], ['L4', 'L3'])
    check("people_found_at", as_dict['people_found_at'], '2026-10-05')
    json.dumps(as_dict)
    bare = AccountPick(
        record_id='acct-2', name='Beta', domain=None, employee_range=None, sub_niches=(),
        view=None, last_touch=None, benched_emailable=0, distinct_slices=0, company={},
        people=(), enrollments=()).to_dict()
    check("defaults: 0, [], None",
          (bare['bank_candidates'], bare['levels_with_candidates'], bare['people_found_at']),
          (0, [], None))


# --------------------------------------------------------------- reasons.py


def test_vocabulary_shape() -> None:
    check("REASONS/FLAGS/PLANNER_STAGES name the same stages",
          set(REASONS) == set(FLAGS) == set(PLANNER_STAGES), True)
    check("FILL_PRECEDENCE is exactly REASONS['fill']",
          set(FILL_PRECEDENCE) == REASONS['fill'] and len(FILL_PRECEDENCE) == len(REASONS['fill']),
          True)
    check("ROUTE_PRECEDENCE is exactly REASONS['route']",
          set(ROUTE_PRECEDENCE) == REASONS['route'] and len(ROUTE_PRECEDENCE) == len(REASONS['route']),
          True)


# ----------------------------------------------------------------- sheet.py


def test_col_letter() -> None:
    check("1 -> A", col_letter(1), 'A')
    check("26 -> Z", col_letter(26), 'Z')
    check("27 -> AA", col_letter(27), 'AA')
    check("30 -> AD", col_letter(30), 'AD')
    check("31 -> AE", col_letter(31), 'AE')


def test_month_tab() -> None:
    check("Sep 2026", month_tab(date(2026, 9, 15)), 'Sep 2026')
    check("Jan 2027, no padding tricks", month_tab(date(2027, 1, 3)), 'Jan 2027')


def test_day_columns_hit() -> None:
    header = _load('sheet_sep_2026.json')["'Sep 2026'!A1:BM20"][0]
    check("Sep 15 -> P=AD, E=AE", day_columns(header, _DAY), ('AD', 'AE'))


def test_day_columns_miss() -> None:
    header = _load('no_day/sheet_no_day.json')["'Sep 2026'!A1:BM20"][0]
    check("no Sep 15 cell -> None", day_columns(header, _DAY), None)


def test_day_columns_zero_padded_header() -> None:
    header = ['Approach', 'Sep 01', '', 'Sep 02', '', 'Sep 03', '', 'Sep 04', '', 'Sep 05', '']
    check("zero-padded 'Sep 05' still matches day 5", day_columns(header, date(2026, 9, 5)),
          ('J', 'K'))


def test_read_demand_stops() -> None:
    ranges = _load('sheet_sep_2026.json')
    client = FixtureSheet(ranges)
    demands, stops = read_demand(client, _DAY)

    by_lane = {d.lane: d for d in demands}
    check("podcast planned 4", by_lane['podcast'].planned, 4)
    check("mentorship planned 4", by_lane['mentorship'].planned, 4)
    check("sales planned 10", by_lane['sales'].planned, 10)
    check("no content demand made it through", 'content' in by_lane, False)
    check("three real demands, day 15 (the LinkedIn block is blank on Sep 15 — "
         "it only started 2026-09-16)", len(demands), 3)
    check("podcast P column is AD", by_lane['podcast'].p_col, 'AD')
    check("podcast E column is AE", by_lane['podcast'].e_col, 'AE')
    check("every Sep-15 demand reads channel Email", {d.channel for d in demands}, {'Email'})

    stop_reasons = dict(stops)
    check("Partnerships stops lane_dropped", stop_reasons.get('Partnerships'), 'demand:lane_dropped')
    check("Content advice stops no_demand", stop_reasons.get('Content advice'), 'demand:no_demand')
    check("Webinar stops unknown_lane", stop_reasons.get('Webinar'), 'demand:unknown_lane')
    # The four LinkedIn block rows are blank on Sep 15 too — each stops
    # demand:no_demand exactly like the email Content advice row does.
    for label in ('Podcast LinkedIn', 'Mentorship LinkedIn', 'Sales LinkedIn', 'Content LinkedIn'):
        check(f"{label} stops no_demand on Sep 15", stop_reasons.get(label), 'demand:no_demand')
    check("Total never appears in stops", 'Total' in stop_reasons, False)
    check("'LinkedIn'/'LinkedIn total'/the blank row never appear in stops either",
         {'LinkedIn', 'LinkedIn total', ''} & set(stop_reasons), set())
    check("exactly seven stops (3 email + 4 LinkedIn)", len(stops), 7)


def test_demand_line_p_cells_check() -> None:
    """`sheet.demand_line` (F22.6, the P-CELLS shared check): the sales lane
    on Sep 15 is row 5 (`by_lane['sales'].row` in `test_read_demand_stops`
    terms), P column AD, E column AE."""
    from .sheet import demand_line
    ranges = _load('sheet_sep_2026.json')
    client = FixtureSheet(ranges)
    line = demand_line(client, _DAY)
    check("the exact P-CELLS line shape", line,
          "2026-09-15 · tab 'Sep 2026' · P cell AD5 = 10 · E cell AE5 = 0")
    check("a lane not on the tab raises SheetError naming why",
          _raises_sheet_error(lambda: demand_line(client, _DAY, lane='bogus-lane')), True)


def _raises_sheet_error(fn) -> bool:
    try:
        fn()
    except SheetError:
        return True
    return False


def test_read_demand_linkedin_block() -> None:
    """The LinkedIn block (rows 12-15), read on 2026-09-16 — the day the
    live sheet fact sheet says it actually carries demand: Podcast 20,
    Mentorship 20, Sales 0 (amended to content, decisions.md 2026-09-16
    18:18), Content 40."""
    ranges = _load('sheet_sep_2026.json')
    client = FixtureSheet(ranges)
    day16 = date(2026, 9, 16)
    demands, stops = read_demand(client, day16)

    linkedin = {d.label: d for d in demands if d.channel == 'LinkedIn'}
    # Sales LinkedIn's P is 0 on 2026-09-16 (the amendment moved its slots
    # to content, decisions.md 18:18) -> demand:no_demand, no Demand row —
    # so only THREE LinkedIn Demands survive, not four.
    check("three LinkedIn Demands on Sep 16 (Sales LinkedIn is P=0 -> no_demand)",
         sorted(linkedin), ['Content LinkedIn', 'Mentorship LinkedIn', 'Podcast LinkedIn'])
    check("Podcast LinkedIn is row 12", linkedin['Podcast LinkedIn'].row, 12)
    check("Mentorship LinkedIn is row 13", linkedin['Mentorship LinkedIn'].row, 13)
    check("Content LinkedIn is row 15", linkedin['Content LinkedIn'].row, 15)
    check("Podcast LinkedIn planned 20", linkedin['Podcast LinkedIn'].planned, 20)
    check("Mentorship LinkedIn planned 20", linkedin['Mentorship LinkedIn'].planned, 20)
    check("Content LinkedIn planned 40", linkedin['Content LinkedIn'].planned, 40)
    check("Sales LinkedIn has planned 0 -> demand:no_demand, not a Demand",
         'Sales LinkedIn' in linkedin, False)
    check("Sales LinkedIn stops no_demand",
         dict(stops).get('Sales LinkedIn'), 'demand:no_demand')

    # every LinkedIn Demand's lane is the SAME lane string as its email
    # counterpart — channel is what tells the two apart, not the lane name.
    check("Podcast LinkedIn's lane is 'podcast', same as the email row",
         linkedin['Podcast LinkedIn'].lane, 'podcast')

    email = {d.label: d for d in demands if d.channel == 'Email'}
    check("the email lanes stay Email on Sep 16 too",
         {d.channel for d in email.values()}, {'Email'})
    check("email Podcast (100) and LinkedIn Podcast (20) are TWO separate Demands",
         (email['Podcast'].planned, linkedin['Podcast LinkedIn'].planned), (100, 20))

    # 'LinkedIn' (the section label) / 'LinkedIn total' / the blank row (10)
    # are never ledger units, on any day.
    stop_reasons = dict(stops)
    check("'LinkedIn'/'LinkedIn total'/blank row never appear as Demands or stops",
         {d.label for d in demands} & {'LinkedIn', 'LinkedIn total', ''}, set())
    check("... nor in stops", {'LinkedIn', 'LinkedIn total', ''} & set(stop_reasons), set())


def test_read_demand_no_day_column() -> None:
    ranges = _load('no_day/sheet_no_day.json')
    client = FixtureSheet(ranges)
    demands, stops = read_demand(client, _DAY)

    check("no demand at all without a day column", demands, [])
    stop_reasons = dict(stops)
    for label in ('Podcast', 'Mentorship', 'Sales', 'Partnerships', 'Content advice'):
        check(f"{label} stops no_day_column", stop_reasons.get(label), 'demand:no_day_column')
    check("Total is never a ledger unit here either", 'Total' in stop_reasons, False)
    check("every non-ignored row stopped", len(stops), 5)


def test_read_campaigns() -> None:
    ranges = _load('campaigns_tab.json')
    client = FixtureSheet(ranges)
    # The fixture's ids live in the `Instantly id` column; pin the provider
    # explicitly rather than letting it inherit SENDING_PROVIDER from the
    # shell — the same class of environment leak WP10's ledger records (a
    # test reaching a live vendor because a key was exported).
    rows = read_campaigns(client, provider='instantly')

    # 2026-09-17: 8 original email rows + the 9-row LinkedIn block (8 real
    # LinkedIn campaign ids + 1 deliberately pending), header and the blank trailing
    # row still excluded.
    check("blank row and header excluded, 17 real rows", len(rows), 17)
    by_id = {r.campaign_id: r for r in rows if r.campaign_id}

    ops_owner = by_id['cid-ops-owner']
    check("approach read from the Approach column", ops_owner.approach, 'sales')
    check("function read from the Department column", ops_owner.function, 'Ops')
    check("use_case read from the copy-angle column", ops_owner.use_case, 'owner-reporting')
    check("name agrees with its columns: no name_mismatch", ops_owner.name_mismatch, '')
    check("leading spaces stripped off every sub-niche token", ops_owner.sub_niches,
          ('Third-party PM', 'Multifamily'))
    check("required vars split and stripped", ops_owner.required_vars, ('firstName', 'location'))
    check("Status 'Live' parses to Live, and live", (ops_owner.status, ops_owner.live),
          ('Live', True))
    check("target_level from its own column", ops_owner.target_level, 'L3')
    check("blank channel cell (ragged email row) defaults Email", ops_owner.channel, 'Email')
    check("an email row's target_levels is a single-element tuple",
          ops_owner.target_levels, ('L3',))
    check("an email row's personas is a single-element tuple",
          ops_owner.personas, ('Department Head',))
    check("an email row carries no variant", ops_owner.variant, None)

    podcast = by_id['cid-podcast']
    check("blank Department + five-token name: no function (wildcard, never guessed)",
          podcast.function, None)
    check("copy-angle '-' falls back to the name's last token", podcast.use_case, 'podcast')
    check("podcast required vars include outreach_hook", podcast.required_vars,
          ('firstName', 'outreach_hook'))

    leasing = by_id['cid-leasing']
    check("Status 'Planning' parses to Planning, not live", (leasing.status, leasing.live),
          ('Planning', False))

    maintenance = next(r for r in rows if 'invoice-intake' in r.name and not r.campaign_id)
    check("blank Instantly id reads as ''", maintenance.campaign_id, '')
    check("persona column wins over the name's 'Coordinator'", maintenance.persona, 'Supervisor')
    check("target_level still L2", maintenance.target_level, 'L2')

    short_row = next(r for r in rows if r.name == 'sales/Ops/L4/Owner/11-250/owner-reporting')
    check("blank Status reads Planning, never live", (short_row.status, short_row.live),
          ('Planning', False))
    check("blank Status keeps its raw cell for reports", short_row.status_raw, '')
    check("ragged row with no required-vars cell reads ()", short_row.required_vars, ())
    check("ragged row with no Approach/Department cells falls back to the name",
          (short_row.approach, short_row.function), ('sales', 'Ops'))

    li_sales = {r.name: r for r in rows if r.name.startswith('li/sales/')}
    check("'Archieved' (the live tab's typo) reads Archived",
          li_sales['li/sales/L3/Ops/no-note'].status, 'Archived')
    check("... and keeps the typo as status_raw",
          li_sales['li/sales/L3/Ops/no-note'].status_raw, 'Archieved')
    check("'Archived' reads Archived", li_sales['li/sales/L3/Ops/note'].status, 'Archived')
    check("the blank-name row carrying only a Status is skipped",
          any(r.status_raw == 'Archieved' and not r.name for r in rows), False)


def _linkedin_campaigns_ranges(*, linkedin_id: str = 'li-cid-podcast-no-note',
                               use_case_cell: str = 'podcast') -> dict:
    """A deep copy of `campaigns_tab.json`'s range with ONE LinkedIn row
    appended (columns A..M) — never a change to the shared 8-row fixture
    itself, which `test_read_campaigns` (this file) and `test_route_run.py`
    both assert an exact row count against."""
    doc = copy.deepcopy(_load('campaigns_tab.json'))
    rows = doc[CAMPAIGNS_RANGE]
    li_row = [
        'li/podcast/L4/OwnerSynthetic/no-note',   # name (distinct from the fixture's own li/podcast/L4/Owner/no-note)
        'Live',                            # Status
        '',                                # Instantly id (never used for LinkedIn)
        'Property Management',             # niche
        ' Third-party PM, Owner-operator',  # sub-niche
        'L3,L4',                           # target_level (comma list)
        'Owner',                           # persona
        '11-250',                          # Employee_range
        use_case_cell,                     # copy-angle
        'first_name, outreach_hook',       # required vars
        '',                                # Smartlead id (unused for LinkedIn)
        'LinkedIn',                        # channel
        linkedin_id,                       # LinkedIn id
    ]
    rows.append(li_row)
    return doc


def test_read_campaigns_linkedin_row() -> None:
    """A LinkedIn row parses to approach='podcast', variant='no-note',
    use_case='podcast' (from the copy-angle column),
    channel='LinkedIn', campaign_id from column M, target_levels=
    ('L3','L4'), personas=('Owner',)."""
    ranges = _linkedin_campaigns_ranges()
    rows = read_campaigns(FixtureSheet(ranges), provider='instantly')

    li_row = next(r for r in rows if r.name == 'li/podcast/L4/OwnerSynthetic/no-note')
    check("channel reads LinkedIn", li_row.channel, 'LinkedIn')
    check("campaign_id comes from LinkedIn id (M), never Instantly/Smartlead id", li_row.campaign_id,
          'li-cid-podcast-no-note')
    check("approach is the lane token after stripping the leading 'li'",
          li_row.approach, 'podcast')
    check("variant is the last token", li_row.variant, 'no-note')
    check("function is always None on a LinkedIn row", li_row.function, None)
    check("use_case comes from the copy-angle column",
          li_row.use_case, 'podcast')
    check("target_levels is the comma-split target_level column", li_row.target_levels, ('L3', 'L4'))
    check("personas is the comma-split persona column", li_row.personas, ('Owner',))
    check("Status Live parses to live", li_row.live, True)


def test_read_campaigns_linkedin_use_case_falls_back_to_variant() -> None:
    """When the copy-angle cell is blank or '-', use_case falls back to the variant
    token — a defensive fallback; the live sheet always populates H."""
    for blank in ('', '-'):
        ranges = _linkedin_campaigns_ranges(use_case_cell=blank)
        rows = read_campaigns(FixtureSheet(ranges), provider='instantly')
        li_row = next(r for r in rows if r.name == 'li/podcast/L4/OwnerSynthetic/no-note')
        check(f"use_case cell {blank!r} falls back to the variant token",
              li_row.use_case, 'no-note')


def test_read_campaigns_linkedin_id_column_ignores_provider() -> None:
    """A LinkedIn row's id always comes from column M, regardless of
    `SENDING_PROVIDER` — that selects the EMAIL provider only; LinkedIn
    rows belong to the LinkedIn engine (provider unipile) and never go
    through the email id-column logic at all."""
    ranges = _linkedin_campaigns_ranges()
    for provider in ('instantly', 'smartlead'):
        rows = read_campaigns(FixtureSheet(copy.deepcopy(ranges)), provider=provider)
        li_row = next(r for r in rows if r.name == 'li/podcast/L4/OwnerSynthetic/no-note')
        check(f"provider={provider}: LinkedIn id still from column M",
              li_row.campaign_id, 'li-cid-podcast-no-note')


def test_read_campaigns_linkedin_ragged_row_blank_id() -> None:
    """A LinkedIn row that arrives with only 12 cells (column M not yet
    written) reads an EMPTY campaign_id, never a crash — route then
    stops it `route:no_campaign_id`, exactly the email-row story."""
    doc = copy.deepcopy(_load('campaigns_tab.json'))
    rows = doc[CAMPAIGNS_RANGE]
    rows.append([
        'li/content/L2/ManagerSynthetic/note', 'Live', '', 'Property Management',
        ' Third-party PM', 'L2', 'Manager', '11-250', 'content', 'first_name', '', 'LinkedIn',
    ])
    parsed = read_campaigns(FixtureSheet(doc), provider='instantly')
    li_row = next(r for r in parsed if r.name == 'li/content/L2/ManagerSynthetic/note')
    check("12-cell LinkedIn row reads a blank campaign_id", li_row.campaign_id, '')
    check("channel still reads LinkedIn", li_row.channel, 'LinkedIn')


# ------------------------------------------------ U2 · provider-selected id

# Smartlead ids, one per data row of `campaigns_tab.json` in file order
# (header and the trailing `[]` blank row are skipped). Built in memory —
# `tools/planner/fixtures/` is outside this unit's allowed list and
# `test_planner.py`/`test_route_run.py` share the JSON file on disk, so it
# is never edited.
_SMARTLEAD_IDS = ['sl-ops-owner', 'sl-ops-triage', 'sl-podcast', 'sl-mentorship',
                  'sl-leasing', 'sl-maintenance', 'sl-content', 'sl-ops-owner-l4']


def _campaigns_ranges_with_smartlead_ids(*, sentinel_at_m: str | None = None) -> dict:
    """Deep-copies `campaigns_tab.json`'s range and extends every EMAIL data
    row to at least 11 cells, writing one of `_SMARTLEAD_IDS` at column K
    (index 10). `sentinel_at_m`, when given, also plants that value at
    column M (index 12) on every row (email AND LinkedIn) — the guard
    SHEET-K-3 needs against a future editor reviving the design doc's stale
    column-M draft.

    LinkedIn rows (column L / index 11 == `'LinkedIn'`) are skipped
    entirely (2026-09-17, the fixture grew the 9-row LinkedIn block): a
    LinkedIn row never reads column K under any provider — its id always
    comes from column M, which it carries for real already (`li-100x`) —
    so `_SMARTLEAD_IDS` only needs one entry per EMAIL row exactly as
    before the block landed, and the column-M sentinel this function also
    plants is a guard against an EMAIL row reading M, not something a
    LinkedIn row (which is SUPPOSED to read M) should ever receive."""
    doc = copy.deepcopy(_load('campaigns_tab.json'))
    rows = doc[CAMPAIGNS_RANGE]
    sl_ids = iter(_SMARTLEAD_IDS)
    for row in rows[1:]:
        if not row or not (row[0] or '').strip():
            continue
        if len(row) > 11 and (row[11] or '').strip() == 'LinkedIn':
            continue
        while len(row) < 11:
            row.append('')
        row[10] = next(sl_ids)
        if sentinel_at_m is not None:
            while len(row) < 13:
                row.append('')
            row[12] = sentinel_at_m
    return doc


def test_read_campaigns_smartlead_column_k() -> None:
    """SHEET-K-1: the id cell is provider-selected — column K under
    smartlead, `Instantly id` (column C) under instantly, on the SAME rows — and nothing
    else about a row changes with the provider."""
    ranges = _campaigns_ranges_with_smartlead_ids()
    sl_rows = read_campaigns(FixtureSheet(copy.deepcopy(ranges)), provider='smartlead')
    in_rows = read_campaigns(FixtureSheet(copy.deepcopy(ranges)), provider='instantly')

    check("same number of rows under either provider", len(sl_rows), len(in_rows))

    ops_owner_name = 'sales/Ops/L3/Head/11-250/owner-reporting'
    sl_by_name = {r.name: r for r in sl_rows}
    in_by_name = {r.name: r for r in in_rows}
    check("smartlead reads column K", sl_by_name[ops_owner_name].campaign_id, 'sl-ops-owner')
    check("instantly reads the Instantly id column, unaffected", in_by_name[ops_owner_name].campaign_id,
          'cid-ops-owner')

    for name, sl_row in sl_by_name.items():
        in_row = in_by_name[name]
        check(f"{name}: only campaign_id differs between providers",
              dataclasses.replace(sl_row, campaign_id='') ==
              dataclasses.replace(in_row, campaign_id=''), True)


def test_read_campaigns_smartlead_blank_id_on_short_rows() -> None:
    """SHEET-K-2: rows left at their original (10-cell) width read an EMPTY
    smartlead id, never an exception, and the row is not dropped — routing
    is what refuses a blank id, not the reader."""
    ranges = _load('campaigns_tab.json')
    rows = read_campaigns(FixtureSheet(ranges), provider='smartlead')
    email_rows = [r for r in rows if r.channel != 'LinkedIn']
    li_rows = [r for r in rows if r.channel == 'LinkedIn']

    # 2026-09-17: the fixture grew a 9-row LinkedIn block (8 real + 1
    # pending-id row) alongside the original 8 email rows — 17 total.
    check("row count includes the LinkedIn block", len(rows), 17)
    check("email row count unchanged", len(email_rows), 8)
    check("every email row reads a blank smartlead id (short rows, no column K)",
          all(r.campaign_id == '' for r in email_rows), True)
    # LinkedIn rows are UNAFFECTED by `provider='smartlead'` — they always
    # read column M, never K — so 8 of the 9 keep their real LinkedIn id and
    # only the deliberately-pending row reads blank.
    check("LinkedIn row count", len(li_rows), 9)
    check("8 of 9 LinkedIn rows carry a real LinkedIn id under smartlead too",
          sorted(r.campaign_id for r in li_rows if r.campaign_id),
          ['li-1001', 'li-1002', 'li-1003', 'li-1004', 'li-1005',
           'li-1006', 'li-1007', 'li-1008'])
    check("exactly one LinkedIn row (the pending one) reads blank",
          [r.name for r in li_rows if not r.campaign_id],
          ['li/podcast/L4/Owner/no-note-pending'])


def test_read_campaigns_smartlead_never_column_m() -> None:
    """SHEET-K-3: the column-M guard. A sentinel planted at column M on
    every row must never surface as the smartlead id — the design doc's
    §3.1 draft proposed M, WP12/WP13 wrote to K instead, and this is what
    stops a future editor from reviving the stale draft."""
    ranges = _campaigns_ranges_with_smartlead_ids(sentinel_at_m='SENTINEL-COLUMN-M')
    rows = read_campaigns(FixtureSheet(ranges), provider='smartlead')
    email_rows = [r for r in rows if r.channel != 'LinkedIn']

    check("no EMAIL row's id is the column-M sentinel",
          any(r.campaign_id == 'SENTINEL-COLUMN-M' for r in email_rows), False)
    check("every EMAIL id is one of the column-K values",
          {r.campaign_id for r in email_rows}, set(_SMARTLEAD_IDS))


def test_read_campaigns_provider_none_resolves_from_environment() -> None:
    """SHEET-K-4: `provider=None` resolves `SENDING_PROVIDER` from the
    environment, exactly like every other caller in the repo. Save/restore
    follows `tools.ingest.test_provider`'s own env-test pattern, including
    the case where the variable was unset to begin with."""
    ranges = _campaigns_ranges_with_smartlead_ids()
    had = 'SENDING_PROVIDER' in os.environ
    saved = os.environ.get('SENDING_PROVIDER')
    os.environ['SENDING_PROVIDER'] = 'smartlead'
    try:
        rows = read_campaigns(FixtureSheet(ranges), provider=None)
        by_name = {r.name: r for r in rows}
        check("SENDING_PROVIDER=smartlead in the environment reads column K",
              by_name['sales/Ops/L3/Head/11-250/owner-reporting'].campaign_id, 'sl-ops-owner')
    finally:
        if had:
            os.environ['SENDING_PROVIDER'] = saved
        else:
            os.environ.pop('SENDING_PROVIDER', None)


def test_read_campaigns_unknown_provider_raises() -> None:
    """SHEET-K-5: an unrecognised provider name raises `SheetError` naming
    both the offending value and `SENDING_PROVIDER`, rather than silently
    reading the wrong column or defaulting to one."""
    ranges = _load('campaigns_tab.json')
    raised = None
    try:
        read_campaigns(FixtureSheet(ranges), provider='bogus')
    except SheetError as e:
        raised = str(e)
    check_true("SheetError raised for an unknown provider", raised is not None, raised)
    check_true("... names SENDING_PROVIDER", 'SENDING_PROVIDER' in (raised or ''), raised)
    check_true("... names the bad value", 'bogus' in (raised or ''), raised)


def test_parse_status() -> None:
    """The `Status` column's three values (Luka, 2026-09-30), normalised:
    trimmed, case-insensitive, the live tab's `'Archieved'` typo reads
    Archived, and blank or anything unknown reads Planning — never Live."""
    cases = {
        'Live': 'Live', ' live ': 'Live', 'LIVE': 'Live',
        'Archived': 'Archived', 'Archieved': 'Archived', ' archived ': 'Archived',
        'ARCHIEVED': 'Archived', 'Archive': 'Archived',
        'Planning': 'Planning', ' planning': 'Planning',
        '': 'Planning', None: 'Planning', 'TRUE': 'Planning', 'On hold': 'Planning',
        'Lives': 'Planning',
    }
    for raw, want in cases.items():
        check(f"parse_status({raw!r})", parse_status(raw), want)


def _padded_campaigns_tab() -> list[list]:
    """`campaigns_tab.json`'s range with every row padded to the header's
    width, so its columns can be permuted cell for cell."""
    rows = copy.deepcopy(_load('campaigns_tab.json')[CAMPAIGNS_RANGE])
    width = len(rows[0])
    return [row + [''] * (width - len(row)) for row in rows]


def test_read_campaigns_columns_found_by_header_when_reordered() -> None:
    """Every column is found by its HEADER text, never by position: the same
    tab with its columns reversed (and its headers re-spelled with other
    case, spaces, underscores and hyphens) reads to the exact same rows
    under either provider — a human moving a column cannot move routing."""
    original = _padded_campaigns_tab()
    order = list(reversed(range(len(original[0]))))
    reordered = [[row[i] for i in order] for row in original]
    respell = {'sub-niche': 'Sub_Niche', 'target_level': 'Target Level',
               'Employee_range': 'employee-range', 'copy-angle': 'COPY ANGLE',
               'Approach': ' approach ', 'Department': 'DEPARTMENT',
               'required vars': 'required_vars', 'LinkedIn id': ' linkedin-id ',
               'Status': 'STATUS'}
    reordered[0] = [respell.get(h, h) for h in reordered[0]]
    check_true("the reorder really moved the name column off column A",
               reordered[0][0] != 'name', reordered[0])

    for provider in ('instantly', 'smartlead'):
        want = read_campaigns(FixtureSheet({CAMPAIGNS_RANGE: original}), provider=provider)
        got = read_campaigns(FixtureSheet({CAMPAIGNS_RANGE: reordered}), provider=provider)
        check(f"provider={provider}: reordered tab reads the same rows", got, want)
    by_name = {r.name: r for r in read_campaigns(FixtureSheet({CAMPAIGNS_RANGE: reordered}),
                                                 provider='instantly')}
    ops_owner = by_name['sales/Ops/L3/Head/11-250/owner-reporting']
    check("reordered: Instantly id still read", ops_owner.campaign_id, 'cid-ops-owner')
    check("reordered: Status still read", ops_owner.status, 'Live')
    check("reordered: LinkedIn id still read",
          by_name['li/podcast/L4/Owner/no-note'].campaign_id, 'li-1001')


def test_read_campaigns_missing_or_repeated_header_raises() -> None:
    """A required header that is gone raises `SheetError` NAMING it — never a
    silent read of the wrong column. The provider's own id header is
    required; the other provider's is not. A repeated header is ambiguous
    and raises too."""
    def raised_for(rows: list[list], provider: str = 'instantly') -> str | None:
        try:
            read_campaigns(FixtureSheet({CAMPAIGNS_RANGE: rows}), provider=provider)
        except SheetError as e:
            return str(e)
        return None

    for header in ('Status', 'LinkedIn id', 'channel', 'persona', 'name',
                   'Approach', 'copy-angle', 'Department'):
        rows = _padded_campaigns_tab()
        rows[0] = ['' if h == header else h for h in rows[0]]
        err = raised_for(rows)
        check_true(f"missing {header!r} raises", err is not None, err)
        check_true(f"... and names {header!r}", header in (err or ''), err)

    rows = _padded_campaigns_tab()
    rows[0] = ['' if h == 'Smartlead id' else h for h in rows[0]]
    err = raised_for(rows, 'smartlead')
    check_true("missing 'Smartlead id' raises under smartlead", 'Smartlead id' in (err or ''), err)
    check("... but not under instantly (not its column)", raised_for(rows, 'instantly'), None)

    rows = _padded_campaigns_tab()
    rows[0][rows[0].index('seat')] = 'status'   # `seat` renamed into a second Status
    err = raised_for(rows)
    check_true("a repeated 'Status' header raises", 'Status' in (err or ''), err)

    check_true("an empty tab (no header row) raises", raised_for([]) is not None)


def test_writeback_went_unaffected_by_provider_label() -> None:
    """WB-K-1: `went_ids` (the write-back's `went` computation, per the
    2026-09-16 03:10 fix — push-stage passed ids ∩ picks) reads dispatch's
    counters and stages only; a provider label on the report changes
    nothing about who went."""
    plan_doc = {'picks': [
        {'record_id': 'person-p1', 'account_id': 'acct-1', 'lane': 'sales',
         'hold': False, 'queued': True},
        {'record_id': 'person-p2', 'account_id': 'acct-1', 'lane': 'sales',
         'hold': False, 'queued': True},
    ]}
    base_report = {
        'report': {'pushed': 2, 'provider': 'instantly'},
        'stages': [
            {'name': 'dispatch', 'arrived': 2, 'passed': 2, 'stopped': []},
            {'name': 'push', 'arrived': 2, 'passed': 2, 'stopped': []},
        ],
    }
    smartlead_report = copy.deepcopy(base_report)
    smartlead_report['report']['provider'] = 'smartlead'

    instantly_went, _ = went_ids(base_report, plan_doc)
    smartlead_went, _ = went_ids(smartlead_report, plan_doc)

    check("went is identical regardless of the provider label",
          instantly_went, smartlead_went)
    check("went is exactly the two pushed picks",
          instantly_went, {'person-p1', 'person-p2'})


def test_write_executed_five_outcomes() -> None:
    fixture = FixtureSheet({})

    nothing = Demand(lane='sales', label='Sales', planned=10, executed=0,
                      row=5, p_col='AD', e_col='AE')
    r1 = write_executed(fixture, _DAY, [nothing], {}, apply=False, force=False)[0]
    check("value 0 -> nothing_executed", r1['stop'], 'writeback:nothing_executed')
    check("nothing_executed never writes", r1['written'], False)

    conflicting = Demand(lane='sales', label='Sales', planned=10, executed=5,
                         row=5, p_col='AD', e_col='AE')
    r2 = write_executed(fixture, _DAY, [conflicting], {lane_key('Email', 'sales'): 8}, apply=False, force=False)[0]
    check("differing previous value, no force -> already_written", r2['stop'],
          'writeback:already_written')

    r3 = write_executed(fixture, _DAY, [conflicting], {lane_key('Email', 'sales'): 8}, apply=False, force=True)[0]
    check("force clears the already_written stop", r3['stop'], None)
    check("apply=False still never writes, even forced", r3['written'], False)

    fresh = Demand(lane='sales', label='Sales', planned=10, executed=0,
                   row=5, p_col='AD', e_col='AE')
    r4 = write_executed(fixture, _DAY, [fresh], {lane_key('Email', 'sales'): 8}, apply=False, force=False)[0]
    check("fresh write (no prior value) has no stop", r4['stop'], None)
    check("apply=False computes but never writes", r4['written'], False)

    check("apply=False never touches FixtureSheet.writes", fixture.writes, [])

    # Fifth outcome, sheet_error: exercised against an in-memory double that
    # raises instead of shelling out — no network, no subprocess, and
    # nothing is ever appended to its own `.writes` either.
    class _RaisingSheet(FixtureSheet):
        def update(self, a1, values):
            raise SheetError('boom: the sheet rejected the write')

    # The month tab is served, so the pre-write re-read finds 'Sales' and
    # the failure really comes from update().
    broken = _RaisingSheet(_load('sheet_sep_2026.json'))
    r5 = write_executed(broken, _DAY, [fresh], {lane_key('Email', 'sales'): 8}, apply=True, force=False)[0]
    check("SheetError -> writeback:sheet_error", r5['stop'], 'writeback:sheet_error')
    check("sheet_error never marks written", r5['written'], False)
    check("the raising client recorded no write either", broken.writes, [])


def test_write_executed_linkedin_own_cell_never_the_email_row() -> None:
    """`write_executed` looks up `executed` by `lane_key(d.channel, d.lane)`
    — a LinkedIn podcast Demand (row 12) and an email Podcast Demand
    (row 3) share the bare lane 'podcast' but must write to two entirely
    different cells, and neither one's count leaks into the other's."""
    fixture = FixtureSheet(_load('sheet_sep_2026.json'))
    email_podcast = Demand(lane='podcast', label='Podcast', planned=100, executed=0,
                           row=3, p_col='AF', e_col='AG', channel='Email')
    li_podcast = Demand(lane='podcast', label='Podcast LinkedIn', planned=20, executed=0,
                        row=12, p_col='AF', e_col='AG', channel='LinkedIn')
    executed = {lane_key('LinkedIn', 'podcast'): 7}

    # Sep 16 is the day whose E column is AG on the fixture's header (the
    # write re-reads the tab and resolves the column from it).
    results = write_executed(fixture, _DAY16, [email_podcast, li_podcast], executed,
                             apply=True, force=False)
    by_label = {r['label']: r for r in results}

    check("email Podcast sees nothing executed (its own key was never in the dict)",
          by_label['Podcast']['stop'], 'writeback:nothing_executed')
    check("email Podcast never writes", by_label['Podcast']['written'], False)
    check("LinkedIn Podcast writes its own count", by_label['Podcast LinkedIn']['value'], 7)
    check("LinkedIn Podcast is marked written", by_label['Podcast LinkedIn']['written'], True)

    written_cells = {a1: values[0][0] for a1, values in fixture.writes}
    check("exactly one write happened, into row 12's own cell",
          written_cells, {f"'{month_tab(_DAY16)}'!AG12": 7})


_MONTH_RANGE = "'Sep 2026'!A1:BM20"
_DAY16 = date(2026, 9, 16)
_LANE_KEY_BY_LABEL = {label: lane_key(SHEET_CHANNEL_ROWS.get(label, 'Email'), lane)
                      for label, lane in SHEET_LANE_ROWS.items() if lane}


def _sorted_month_tab(rename: dict | None = None) -> list[list]:
    """The fixture month tab with its lane rows sorted A-Z by column A (a
    human sorting the tab), optionally relabelling some rows."""
    rows = copy.deepcopy(_load('sheet_sep_2026.json')[_MONTH_RANGE])
    body = sorted(rows[2:], key=lambda r: (r[0] if r else ''))
    for r in body:
        if r and r[0] in (rename or {}):
            r[0] = rename[r[0]]
    return rows[:2] + body


def _written_by_label(fixture: FixtureSheet, grid: list[list]) -> dict:
    """`{label at the written row: value}` for every write — which lane's
    row each number actually landed on."""
    out = {}
    for a1, values in fixture.writes:
        row_number = int(''.join(ch for ch in a1.split('!')[1] if ch.isdigit()))
        out[(grid[row_number - 1] or [''])[0]] = values[0][0]
    return out


def test_write_executed_follows_lane_rows_after_a_sort() -> None:
    """2026-10-04: the tab is sorted between `read_demand` and
    `write_executed`. Each E must land on its own lane's row (found by the
    column-A label in a fresh read), never on the row number read at the
    start — and Email 'Podcast' and 'Podcast LinkedIn' stay apart."""
    fixture = FixtureSheet(_load('sheet_sep_2026.json'))
    demands, _stops = read_demand(fixture, _DAY16)
    executed = {_LANE_KEY_BY_LABEL[d.label]: i + 1 for i, d in enumerate(demands)}

    sorted_grid = _sorted_month_tab()
    fixture.ranges[_MONTH_RANGE] = sorted_grid          # the human sorts the tab
    results = write_executed(fixture, _DAY16, demands, executed, apply=True, force=False)

    check("every lane wrote, none stopped", [r['stop'] for r in results], [None] * len(demands))
    landed = _written_by_label(fixture, sorted_grid)
    check("each count landed on the row carrying its own label",
          landed, {d.label: executed[_LANE_KEY_BY_LABEL[d.label]] for d in demands})
    check("Email Podcast and Podcast LinkedIn kept apart",
          (landed.get('Podcast'), landed.get('Podcast LinkedIn')),
          (executed[lane_key('Email', 'podcast')], executed[lane_key('LinkedIn', 'podcast')]))
    moved = {d.label: (d.row, int(r['cell'][2:])) for d, r in zip(demands, results)}
    check_true("the sort really moved rows (Podcast was row 3 at read time)",
               moved['Podcast'][0] != moved['Podcast'][1], moved)
    check("every write is in the day's E column, AG",
          {a1.split('!')[1][:2] for a1, _v in fixture.writes}, {'AG'})


def test_write_executed_missing_or_duplicated_label_writes_nothing() -> None:
    """A lane label that is gone at write time stops `writeback:no_lane_row`
    (detail `row_moved_not_found`); one on two rows stops
    `writeback:ambiguous_lane` (detail `row_ambiguous`). Neither writes;
    every other lane still does."""
    fixture = FixtureSheet(_load('sheet_sep_2026.json'))
    demands, _stops = read_demand(fixture, _DAY16)
    executed = {_LANE_KEY_BY_LABEL[d.label]: 5 for d in demands}

    gone = _sorted_month_tab(rename={'Podcast': 'Podcasts'})
    fixture.ranges[_MONTH_RANGE] = gone
    by_label = {r['label']: r for r in
                write_executed(fixture, _DAY16, demands, executed, apply=True, force=False)}
    check("missing label -> writeback:no_lane_row", by_label['Podcast']['stop'],
          'writeback:no_lane_row')
    check_true("...detail declares row_moved_not_found",
               by_label['Podcast'].get('detail', '').startswith('row_moved_not_found'),
               by_label['Podcast'].get('detail'))
    check("...not written", by_label['Podcast']['written'], False)
    check("...and nothing landed on the renamed row",
          'Podcasts' in _written_by_label(fixture, gone), False)
    check("the other lanes still wrote", sorted(l for l, r in by_label.items() if r['written']),
          sorted(d.label for d in demands if d.label != 'Podcast'))

    fixture = FixtureSheet(_load('sheet_sep_2026.json'))
    dup = _sorted_month_tab(rename={'Sales LinkedIn': 'Podcast LinkedIn'})
    fixture.ranges[_MONTH_RANGE] = dup
    by_label = {r['label']: r for r in
                write_executed(fixture, _DAY16, demands, executed, apply=True, force=False)}
    check("label on two rows -> writeback:ambiguous_lane", by_label['Podcast LinkedIn']['stop'],
          'writeback:ambiguous_lane')
    check_true("...detail declares row_ambiguous",
               by_label['Podcast LinkedIn'].get('detail', '').startswith('row_ambiguous'),
               by_label['Podcast LinkedIn'].get('detail'))
    check("...nothing written to either Podcast LinkedIn row",
          [label for label in _written_by_label(fixture, dup) if label == 'Podcast LinkedIn'],
          [])
    check("both codes are in the closed writeback vocabulary",
          {'writeback:no_lane_row', 'writeback:ambiguous_lane'} <= REASONS['writeback'], True)


def test_write_executed_refuses_once_e_is_formulas() -> None:
    """2026-10-15: once the Batches tab exists every E cell is a SUMIFS
    formula over it. `write_executed(apply=True)` then writes nothing and
    stops every lane `writeback:e_is_formula`, whichever caller (the CLI,
    `dispatch --planner-run`, daily-loop.js). Dry runs still compute; with
    no Batches tab (before setup) it still writes; when neither the Batches
    tab nor the month tab reads it stops `writeback:sheet_error`."""
    from .sheet import BATCHES_TAB, e_cells_are_formulas
    ranges = dict(_load('sheet_sep_2026.json'))
    ranges[f'{BATCHES_TAB}!A1:A1'] = [['Date sent']]
    fixture = FixtureSheet(ranges)
    demands, _stops = read_demand(fixture, _DAY16)
    executed = {_LANE_KEY_BY_LABEL[d.label]: 3 for d in demands}
    check("Batches tab present -> formulas", e_cells_are_formulas(fixture, _DAY16), True)
    results = write_executed(fixture, _DAY16, demands, executed, apply=True, force=True)
    check("every lane stops writeback:e_is_formula, even forced",
          {r['stop'] for r in results}, {'writeback:e_is_formula'})
    check("...and nothing is written", fixture.writes, [])
    check("...the detail points at the batch writeback",
          all('writeback.py' in r.get('detail', '') for r in results), True)
    check("the code is in the closed writeback vocabulary",
          'writeback:e_is_formula' in REASONS['writeback'], True)
    dry = write_executed(fixture, _DAY16, demands, executed, apply=False, force=False)
    check("dry run unaffected (computes, no stop)", {r['stop'] for r in dry}, {None})

    before = FixtureSheet(_load('sheet_sep_2026.json'))
    check("no Batches tab, month tab reads -> not formulas", e_cells_are_formulas(before, _DAY16), False)
    results = write_executed(before, _DAY16, demands, executed, apply=True, force=True)
    check("before setup it still writes (writeback.py's fallback)",
          [r['written'] for r in results], [True] * len(demands))

    blind = FixtureSheet({})
    check("nothing reads -> cannot tell", e_cells_are_formulas(blind, _DAY16), None)
    results = write_executed(blind, _DAY16, demands, executed, apply=True, force=True)
    check("cannot tell -> writeback:sheet_error, no write",
          ({r['stop'] for r in results}, blind.writes), ({'writeback:sheet_error'}, []))


def test_writeback_sorted_mid_run_balances() -> None:
    """End to end through `run.writeback`: the tab is sorted (and 'Sales'
    renamed) after its demand read. Podcast's E lands on Podcast's new row;
    Sales stops with a declared code; the ledger still balances."""
    class _SortedAfterFirstRead(FixtureSheet):
        def get(self, a1):
            rows = super().get(a1)
            if a1 == _MONTH_RANGE:
                self.ranges[a1] = _sorted_month_tab(rename={'Sales': 'Sales (old)'})
            return rows

    ranges = dict(_load('sheet_sep_2026.json'))
    ranges.update(_load('campaigns_tab.json'))
    sheet = _SortedAfterFirstRead(ranges)
    dispatch_report = {
        'report': {'pushed': 3},
        'stages': [
            {'name': 'dispatch', 'arrived': 5, 'passed': 5, 'stopped': []},
            {'name': 'route', 'arrived': 5, 'passed': 4, 'stopped': [
                {'id': 'person-p4', 'reason': 'route:campaign_failed_preflight', 'detail': ''}]},
            {'name': 'preflight', 'arrived': 4, 'passed': 3, 'stopped': [
                {'id': 'person-p5', 'reason': 'preflight:not_verified', 'detail': ''}]},
            {'name': 'push', 'arrived': 3, 'passed': 3, 'stopped': []},
        ],
    }
    run_mod = _run_mod()
    report = run_mod.writeback(attio=_RecordingAttio(), sheet=sheet,
                               dispatch_report=dispatch_report, plan_doc=_plan_doc(),
                               today=_DAY, apply=True, write_run_report=False)
    check("balanced", report.get('balanced'), True)
    wb = next(st for st in report['stages'] if st['name'] == 'writeback')
    check("Sales (renamed at write time) stops writeback:no_lane_row",
          [(st['id'], st['reason']) for st in wb['stopped']
           if st['reason'] == 'writeback:no_lane_row' and st['id'] == 'lane:Sales'],
          [('lane:Sales', 'writeback:no_lane_row')])
    sorted_grid = sheet.ranges[_MONTH_RANGE]
    check("Podcast's 1 landed on Podcast's sorted row, nothing on 'Sales (old)'",
          _written_by_label(sheet, sorted_grid), {'Podcast': 1})


def test_gsheets_cli_dry_run_raises() -> None:
    client = GsheetsCLI(dry_run=True)
    try:
        client.update('A1', [[1]])
    except SheetError:
        pass
    else:
        FAILURES.append("GsheetsCLI(dry_run=True).update() did not raise SheetError")


def test_fixture_sheet_unknown_range_raises() -> None:
    client = FixtureSheet({})
    try:
        client.get('Nowhere!A1:B2')
    except SheetError:
        pass
    else:
        FAILURES.append("FixtureSheet.get() on an unknown range did not raise SheetError")


# -------------------------------------------------------------- writeback.py

def _plan_doc() -> dict:
    return {
        'picks': [
            {'record_id': 'person-p1', 'account_id': 'acct-1', 'lane': 'sales'},
            {'record_id': 'person-p2', 'account_id': 'acct-1', 'lane': 'sales'},
            {'record_id': 'person-p3', 'account_id': 'acct-2', 'lane': 'podcast'},
            {'record_id': 'person-p4', 'account_id': 'acct-2', 'lane': 'podcast'},
            {'record_id': 'person-p5', 'account_id': 'acct-3', 'lane': 'content'},
        ],
        'accounts': [
            {'record_id': 'acct-1', 'name': 'Acme', 'sweep_state': None},
            {'record_id': 'acct-2', 'name': 'Beta', 'sweep_state': None},
            {'record_id': None, 'name': 'No Company Row', 'sweep_state': None},
        ],
    }


def test_went_ids_subtraction() -> None:
    dispatch_report = _load('dispatch_report.json')
    plan_doc = _plan_doc()
    went, notes = went_ids(dispatch_report, plan_doc)

    check("p1 and p2 went (never stopped)", went, {'person-p1', 'person-p2'})
    check("p3 stopped at route, p4/p5 stopped at push, none went", went & {'person-p3', 'person-p4', 'person-p5'}, set())
    check("no notes: every stopped id was a real pick", notes, [])


def test_went_ids_push_passed_zero_forces_empty() -> None:
    """The 2026-09-16 incident (`tools/ingest/runs/2026-09-15-cohort-go.
    json`): a live `--apply` push where every one of 55 leads that reached
    `push` got a `push:failed` (Instantly 403 lead-limit), `pushed: 0`.

    On the LIVE hot path, `tools.ingest.dispatch.planner_writeback` hands
    `tools.planner.writeback` the RAW `rep` dict `Dispatcher.execute()`
    builds -- and it does so BEFORE `_finish` ever sets `rep['ledger']`, so
    this dict never carries a `'stages'` key at all. The OLD bare
    subtraction had nothing to subtract against on this shape and silently
    returned every one of the plan's own picks as "went". `went_ids` must
    now force `went` empty the moment `pushed <= 0`, on this exact shape,
    with no `stages` key anywhere in sight."""
    plan_doc = _plan_doc()
    live_shape_report = {
        'pushed': 0,
        'routed': 0,
        'by_campaign': {},
        'picks_not_in_queue': [],
        # deliberately no 'stages' key -- this is the live `rep` shape
    }
    went, notes = went_ids(live_shape_report, plan_doc)

    check("pushed=0 on the live (no-stages) shape forces went empty", went, set())
    check("a note explains why, mentioning the report's own pushed count",
          any('pushed=0' in n for n in notes), True)


def test_went_ids_push_stage_passed_zero_forces_empty() -> None:
    """Same gate, the OTHER shape: a persisted run report DOES carry
    `stages`, and the `push` stage's own `passed` count is the more
    specific signal when it's available. Zero there forces empty even if a
    (buggy) top-level `pushed` counter said otherwise."""
    plan_doc = _plan_doc()
    report = {
        'pushed': 3,   # inconsistent with the push stage on purpose
        'stages': [
            {'name': 'dispatch', 'arrived': 5, 'passed': 5, 'stopped': []},
            {'name': 'route', 'arrived': 5, 'passed': 5, 'stopped': []},
            {'name': 'preflight', 'arrived': 5, 'passed': 5, 'stopped': []},
            {'name': 'push', 'arrived': 5, 'passed': 0, 'stopped': [
                {'id': 'person-p1', 'reason': 'push:failed', 'detail': '403'},
                {'id': 'person-p2', 'reason': 'push:failed', 'detail': '403'},
                {'id': 'person-p3', 'reason': 'push:failed', 'detail': '403'},
                {'id': 'person-p4', 'reason': 'push:failed', 'detail': '403'},
                # person-p5 deliberately left unaccounted for here -- a bare
                # subtraction would have called it "went"; the point of
                # this test is that the gate catches it anyway.
            ]},
        ],
    }
    went, notes = went_ids(report, plan_doc)
    check("push stage passed=0 forces went empty even though report.pushed=3", went, set())
    check("a note names the push stage's own passed count",
          any('push stage passed=0' in n for n in notes), True)


def test_went_ids_picks_not_in_queue_excluded() -> None:
    """A plan pick dispatch's own sweep never found in the Instantly queue
    at all never ARRIVES at the `dispatch` stage, so it can never be
    STOPPED there either -- it would survive a bare stage-subtraction
    untouched. `report['picks_not_in_queue']` is dispatch's own positive
    list of exactly those ids; `went_ids` must exclude them even when
    `pushed` is otherwise healthy."""
    plan_doc = _plan_doc()
    dispatch_report = _load('dispatch_report.json')
    report = dict(dispatch_report)
    report['picks_not_in_queue'] = ['person-p1']

    went, notes = went_ids(report, plan_doc)
    check("p1 excluded via picks_not_in_queue despite surviving the stage subtraction",
          'person-p1' in went, False)
    check("p2 still goes", went, {'person-p2'})
    check("a note names the exclusion", any('picks_not_in_queue' in n for n in notes), True)


def test_went_ids_caps_candidate_to_dispatchs_own_count() -> None:
    """Three picks survive the stage-level subtraction untouched, but
    dispatch's own `push` stage says only one was actually pushed --
    `went_ids` must trust the smaller, positive number, never the larger,
    optimistic one a subtraction alone would produce."""
    plan_doc = _plan_doc()   # p1, p2, p3, p4, p5 -- none stopped anywhere here
    report = {
        'pushed': 1,
        'stages': [
            {'name': 'dispatch', 'arrived': 5, 'passed': 5, 'stopped': []},
            {'name': 'route', 'arrived': 5, 'passed': 5, 'stopped': []},
            {'name': 'preflight', 'arrived': 5, 'passed': 5, 'stopped': []},
            {'name': 'push', 'arrived': 5, 'passed': 1, 'stopped': []},
        ],
    }
    went, notes = went_ids(report, plan_doc)
    check("capped to exactly 1, dispatch's own reported count", len(went), 1)
    check_true_subset = went <= {'person-p1', 'person-p2', 'person-p3', 'person-p4', 'person-p5'}
    check("the survivor is one of the real picks", check_true_subset, True)
    check("a note explains the cap", any('took the smaller' in n for n in notes), True)


def test_executed_by_lane() -> None:
    plan_doc = _plan_doc()
    went = {'person-p1', 'person-p2'}
    check("both survivors are sales (plan picks with no 'channel' default Email)",
          executed_by_lane(plan_doc, went), {lane_key('Email', 'sales'): 2})


def test_sweep_updates() -> None:
    plan_doc = _plan_doc()
    went = {'person-p1', 'person-p2'}
    updates = sweep_updates(plan_doc, went)
    by_id = {u['record_id']: u for u in updates}

    check("acct-1 had a survivor -> no stop", by_id['acct-1']['stop'], None)
    check("acct-1 went count is 2", by_id['acct-1']['went'], 2)
    check("acct-2's picks (p3, p4) both stopped -> not_dispatched",
          by_id['acct-2']['stop'], 'sweep:not_dispatched')
    check("account with no record_id -> no_company", by_id[None]['stop'], 'sweep:no_company')


def test_apply_sweep_state() -> None:
    class FakeAttio:
        def __init__(self, fail_ids=frozenset()):
            self.fail_ids = fail_ids
            self.calls: list[tuple] = []

        def merge(self, obj, record_id, values):
            if record_id in self.fail_ids:
                raise RuntimeError('boom: attio rejected the write')
            self.calls.append((obj, record_id, values))
            return None

    updates = [
        {'record_id': 'acct-A', 'name': 'A', 'went': 2, 'stop': None, 'sweep_state': None},
        {'record_id': 'acct-B', 'name': 'B', 'went': 1, 'stop': None, 'sweep_state': 'In sequence'},
        {'record_id': None, 'name': 'C', 'went': 0, 'stop': 'sweep:no_company', 'sweep_state': None},
        {'record_id': 'acct-D', 'name': 'D', 'went': 0, 'stop': 'sweep:not_dispatched', 'sweep_state': None},
        {'record_id': 'acct-E', 'name': 'E', 'went': 3, 'stop': None, 'sweep_state': None},
    ]
    attio = FakeAttio(fail_ids={'acct-E'})
    results = apply_sweep_state(attio, updates, apply=True)
    by_id = {r['record_id']: r for r in results}

    check("A gets written and merge is called", by_id['acct-A']['stop'], None)
    check("A is marked written", by_id['acct-A']['written'], True)
    check("merge called with the right shape", attio.calls,
          [('companies', 'acct-A', {'sweep_state': 'In sequence'})])
    check("B already In sequence -> stop, no re-write", by_id['acct-B']['stop'],
          'sweep:already_in_sequence')
    check("C's earlier no_company stop survives untouched", by_id[None]['stop'], 'sweep:no_company')
    check("D's earlier not_dispatched stop survives untouched", by_id['acct-D']['stop'],
          'sweep:not_dispatched')
    check("E's RuntimeError becomes sweep:failed", by_id['acct-E']['stop'], 'sweep:failed')
    check("E carries a trimmed detail, never a traceback", 'detail' in by_id['acct-E'], True)

    dry = apply_sweep_state(FakeAttio(), [updates[0]], apply=False)
    check("apply=False never calls merge", dry[0].get('written', False), False)


# ------------------------------------------------ run.writeback() end-to-end


def _writeback_sheet() -> FixtureSheet:
    ranges = dict(_load('sheet_sep_2026.json'))
    ranges.update(_load('campaigns_tab.json'))
    return FixtureSheet(ranges)


class _RecordingAttio:
    def __init__(self):
        self.calls: list[tuple] = []

    def merge(self, obj, record_id, values):
        self.calls.append((obj, record_id, values))


def test_writeback_push_passed_zero_no_writes_no_flips() -> None:
    """End-to-end node-9 check for the 2026-09-16 incident: a dispatch
    report where the push stage passed nobody must write NOTHING -- no E
    in the sheet, no company flipped to "In sequence" -- even though the
    plan had live picks and `apply=True`."""
    plan_doc = _plan_doc()
    dispatch_report = {
        'pushed': 0,
        'routed': 0,
        'by_campaign': {},
        'picks_not_in_queue': [],
        # no 'stages' key: the live shape the 2026-09-15 incident actually
        # went through (see `writeback.went_ids`'s own docstring).
    }
    sheet = _writeback_sheet()
    attio = _RecordingAttio()

    run_mod = _run_mod()
    report = run_mod.writeback(attio=attio, sheet=sheet, dispatch_report=dispatch_report,
                               plan_doc=plan_doc, today=_DAY, apply=True,
                               write_run_report=False)

    check("balanced", report.get('balanced'), True)
    check("went is empty in the report", report['report']['went'], [])
    check("no lane got an executed count", report['report']['executed_by_lane'], {})
    check("nothing written to the sheet", sheet.writes, [])
    check("nothing written to attio (no sweep flips)", attio.calls, [])


def test_writeback_three_pushed_ids_exact_e_and_sweep() -> None:
    """The positive case: dispatch's own report says exactly 3 were
    pushed, `went_ids` names exactly those 3, E is written per THEIR
    lanes, and only the companies holding one of them flip to
    "In sequence"."""
    plan_doc = _plan_doc()
    # p1, p2 -> sales/acct-1; p3 -> podcast/acct-2; p4 stopped at route,
    # p5 stopped at preflight, neither reaches push.
    dispatch_report = {
        'report': {'pushed': 3},
        'stages': [
            {'name': 'dispatch', 'arrived': 5, 'passed': 5, 'stopped': []},
            {'name': 'route', 'arrived': 5, 'passed': 4, 'stopped': [
                {'id': 'person-p4', 'reason': 'route:campaign_failed_preflight', 'detail': ''},
            ]},
            {'name': 'preflight', 'arrived': 4, 'passed': 3, 'stopped': [
                {'id': 'person-p5', 'reason': 'preflight:not_verified', 'detail': ''},
            ]},
            {'name': 'push', 'arrived': 3, 'passed': 3, 'stopped': []},
        ],
    }
    sheet = _writeback_sheet()
    attio = _RecordingAttio()

    run_mod = _run_mod()
    report = run_mod.writeback(attio=attio, sheet=sheet, dispatch_report=dispatch_report,
                               plan_doc=plan_doc, today=_DAY, apply=True,
                               write_run_report=False)

    check("balanced", report.get('balanced'), True)
    check("exactly p1, p2, p3 went", report['report']['went'],
          ['person-p1', 'person-p2', 'person-p3'])
    check("E per lane from those 3's own lanes (plan picks with no 'channel' default Email)",
          report['report']['executed_by_lane'],
          {lane_key('Email', 'sales'): 2, lane_key('Email', 'podcast'): 1})

    written = {a1: values[0][0] for a1, values in sheet.writes}
    check("sales E cell written to 2", any(v == 2 for v in written.values()), True)
    check("podcast E cell written to 1", any(v == 1 for v in written.values()), True)
    check("only two lanes actually wrote (mentorship stayed at 0, no write)",
          len(sheet.writes), 2)

    flipped = {rid for _obj, rid, _values in attio.calls}
    check("only acct-1 (p1,p2) and acct-2 (p3) flip to In sequence",
          flipped, {'acct-1', 'acct-2'})
    check("nothing else got merged", len(attio.calls), 2)


def test_writeback_adapter_label_derives_from_planner_run() -> None:
    """The incident's adapter run was labelled "Partnerships" / run_id
    "2026-09-15-partnerships-3" -- a stray lane label leaking out of a
    `for label, reason in demand_stops` loop inside `run.writeback` that
    shadowed its own `label` parameter (fixed there, separately). Fixed
    here too: the adapter now passes an explicit label DERIVED from the
    `planner_run` it was given, so the write-back run is self-describing
    even if that shadowing bug ever came back."""
    from . import sheet as sheet_mod
    run_mod = _run_mod()
    pkg_writeback = getattr(importlib.import_module('tools.planner'), 'writeback')

    dispatch_report = _load('dispatch_report.json')
    plan_doc = _plan_doc()
    fake_sheet = _writeback_sheet()

    class _FakeGsheetsCLI:
        def __new__(cls, dry_run=True):
            return fake_sheet

    orig_runs_dir = run_mod.runs_dir
    orig_gsheets_cli = sheet_mod.GsheetsCLI
    try:
        with tempfile.TemporaryDirectory() as plan_dir, tempfile.TemporaryDirectory() as report_dir:
            run_mod.runs_dir = lambda: plan_dir
            sheet_mod.GsheetsCLI = _FakeGsheetsCLI
            with open(os.path.join(plan_dir, '2026-09-15-plan.json'), 'w') as f:
                json.dump(plan_doc, f)

            result = pkg_writeback(dispatch_report, planner_run='2026-09-15-cohort-go',
                                   attio=_RecordingAttio(), apply=False, report_dir=report_dir)
    finally:
        run_mod.runs_dir = orig_runs_dir
        sheet_mod.GsheetsCLI = orig_gsheets_cli

    check("no error", result.get('error'), None)
    check("the adapter's run is labelled off the planner_run it was given",
          result.get('label'), '2026-09-15-cohort-go-writeback')
    check("never a stray lane label like the incident's 'Partnerships'",
          result.get('label') in ('Partnerships', 'writeback'), False)


# ------------------------------------------------------- package-level hook


def test_planner_package_exposes_writeback() -> None:
    """`tools.ingest.dispatch.planner_writeback`'s CONTRACT: a callable
    reachable as `getattr(tools.planner, 'writeback')`. Import fresh
    (not the `from .writeback import ...` already at this file's top) so
    this checks the PACKAGE attribute `__init__.py` wires, not the
    submodule function directly."""
    pkg = importlib.import_module('tools.planner')
    check("tools.planner.writeback exists and is callable",
          callable(getattr(pkg, 'writeback', None)), True)


def test_planner_writeback_adapter_calls_nothing_live() -> None:
    """`tools.planner.writeback(report, planner_run=..., attio=fake,
    apply=False)` — the exact call `dispatch.planner_writeback` makes —
    resolves the plan doc from `planner_run`'s date, builds its own sheet
    client, and returns `run.writeback`'s report dict, without shelling out
    to the real `gsheets` binary or writing to the real Attio. `GsheetsCLI`
    and `run.runs_dir` are swapped for fakes for exactly the one call;
    `report_dir` (not part of the CONTRACT, an adapter-only extra) keeps
    the run's OWN persisted report out of the committed
    `tools/planner/runs/` directory too."""
    from . import run as run_mod
    from . import sheet as sheet_mod

    pkg_writeback = getattr(importlib.import_module('tools.planner'), 'writeback')

    dispatch_report = _load('dispatch_report.json')
    plan_doc = _plan_doc()

    class FakeAttio:
        def __init__(self):
            self.calls: list[tuple] = []

        def merge(self, obj, record_id, values):
            self.calls.append((obj, record_id, values))

    fake_attio = FakeAttio()

    fixture_ranges = dict(_load('sheet_sep_2026.json'))
    fixture_ranges.update(_load('campaigns_tab.json'))
    fake_sheet = FixtureSheet(fixture_ranges)

    class _FakeGsheetsCLI:
        def __new__(cls, dry_run=True):
            return fake_sheet

    orig_runs_dir = run_mod.runs_dir
    orig_gsheets_cli = sheet_mod.GsheetsCLI
    try:
        with tempfile.TemporaryDirectory() as plan_dir, tempfile.TemporaryDirectory() as report_dir:
            run_mod.runs_dir = lambda: plan_dir
            sheet_mod.GsheetsCLI = _FakeGsheetsCLI
            with open(os.path.join(plan_dir, '2026-09-15-plan.json'), 'w') as f:
                json.dump(plan_doc, f)

            result = pkg_writeback(dispatch_report, planner_run='2026-09-15-planner',
                                   attio=fake_attio, apply=False, report_dir=report_dir)

            check("adapter reached a real run.writeback() call",
                  os.listdir(report_dir) != [], True)
    finally:
        run_mod.runs_dir = orig_runs_dir
        sheet_mod.GsheetsCLI = orig_gsheets_cli

    check("no error", result.get('error'), None)
    check("adapter returns run.writeback()'s own report shape", 'balanced' in result, True)
    check("apply=False: nothing written to the fake sheet", fake_sheet.writes, [])
    check("apply=False: nothing written to the fake attio", fake_attio.calls, [])

    # A planner_run whose date has no plan doc yet: a clean error dict, never
    # a raise — this call sits on dispatch's hot path (writeback.py's own
    # docstring).
    try:
        with tempfile.TemporaryDirectory() as empty_dir:
            run_mod.runs_dir = lambda: empty_dir
            missing = pkg_writeback(dispatch_report, planner_run='2026-09-15-planner',
                                    attio=fake_attio, apply=False)
    finally:
        run_mod.runs_dir = orig_runs_dir
    check("no plan doc on disk -> an error dict, not a raise", 'error' in missing, True)

    # A planner_run with no usable date prefix at all: same, never a raise.
    no_date = pkg_writeback(dispatch_report, planner_run='not-a-date', attio=fake_attio, apply=False)
    check("unparseable planner_run -> an error dict, not a raise", 'error' in no_date, True)


# ------------------------------------------- C5 sheet reads (2026-10-05)


def _with_share(rows: list[list], at: int | None, values: dict[int, str]) -> list[list]:
    """`rows` (a padded Campaigns tab) with a `Share %` column inserted at
    index `at` (`None` = appended), cell `values[data_row_offset]` per row."""
    out = []
    for i, row in enumerate(rows):
        cell = 'Share %' if i == 0 else values.get(i - 1, '')
        row = list(row)
        row.insert(len(row) if at is None else at, cell)
        out.append(row)
    return out


def test_parse_share() -> None:
    for text, want in (('50', 50.0), ('50%', 50.0), (' 20 ', 20.0), ('12.5 %', 12.5),
                       ('0', 0.0), ('', None), ('-', None), ('abc', None), ('-5', None),
                       (None, None), ('nan', None)):
        check(f"_parse_share({text!r})", _parse_share(text), want)


def test_read_campaigns_share_column() -> None:
    """`Share %` is optional, header-resolved, and blank on Archived rows."""
    base = _padded_campaigns_tab()
    rows_no_share = read_campaigns(FixtureSheet({CAMPAIGNS_RANGE: base}), provider='instantly')
    check("a tab without Share % still parses", len(rows_no_share), 17)
    check("... every share None", {r.share for r in rows_no_share}, {None})
    check("... every share_raw ''", {r.share_raw for r in rows_no_share}, {''})

    status_col = base[0].index('Status')
    live_offsets = [i for i, r in enumerate(base[1:]) if r[status_col] == 'Live']
    check_true("fixture has at least two Live rows", len(live_offsets) >= 2, live_offsets)
    a, b = live_offsets[0], live_offsets[1]
    archived = [list(r) for r in base]
    archived[b + 1][status_col] = 'Archived'
    values = {a: ' 50% ', b: '50'}

    at_d = read_campaigns(FixtureSheet({CAMPAIGNS_RANGE: _with_share(archived, 3, values)}),
                          provider='instantly')
    at_end = read_campaigns(FixtureSheet({CAMPAIGNS_RANGE: _with_share(archived, None, values)}),
                            provider='instantly')
    check("Share % at column D or at the end reads the same rows", at_d, at_end)
    check("Live ' 50% ' -> 50.0", at_d[a].share, 50.0)
    check("... share_raw is the trimmed cell", at_d[a].share_raw, '50%')
    check("an Archived row with '50' reads share None", at_d[b].share, None)
    check("... but keeps its raw text", at_d[b].share_raw, '50')
    check("Share % does not shift any other column", at_d[a].campaign_id, at_end[a].campaign_id)

    twice = _with_share(_with_share(base, 3, {}), None, {})
    try:
        read_campaigns(FixtureSheet({CAMPAIGNS_RANGE: twice}), provider='instantly')
    except SheetError as e:
        check_true("a repeated 'Share %' raises naming it", 'Share %' in str(e), str(e))
    else:
        FAILURES.append("a repeated 'Share %' header did not raise SheetError")


def test_read_campaigns_departments() -> None:
    """`Department` may be a comma list; `departments` splits the SAME text
    that feeds `function`, and `function` keeps its exact old value."""
    rows = _padded_campaigns_tab()
    dept_col = rows[0].index('Department')
    name = 'sales/Ops/L3/Head/11-250/owner-reporting'
    offset = next(i for i, r in enumerate(rows[1:]) if r[0] == name)
    rows[offset + 1][dept_col] = 'Leasing, Operations'
    got = read_campaigns(FixtureSheet({CAMPAIGNS_RANGE: rows}), provider='instantly')[offset]
    check("comma list -> departments", got.departments, ('Leasing', 'Operations'))
    check("function keeps the raw text", got.function, 'Leasing, Operations')

    rows[offset + 1][dept_col] = ''
    got = read_campaigns(FixtureSheet({CAMPAIGNS_RANGE: rows}), provider='instantly')[offset]
    check("blank Department on a six-token name -> the name's segment", got.departments, ('Ops',))
    check("... same as function", got.function, 'Ops')


def test_read_rules_and_max_per_level() -> None:
    def rules_of(rows):
        return read_rules(FixtureSheet({RULES_RANGE: rows}))

    live = [['Rule', 'Value'], ['Max people per level per account', '1']]
    rules, note = rules_of(live)
    check("live shape reads one rule", rules, {'Max people per level per account': '1'})
    check("... with no note", note, '')
    check("live shape -> (1, 'rules_tab')", max_per_level(rules), (1, 'rules_tab'))

    rules, _ = rules_of([['Rule', 'Value'], [' Max people per level per account ', ' 2 ']])
    check("'2' -> 2 (key and value trimmed)", max_per_level(rules), (2, 'rules_tab'))
    check("key matched like a header (case/space/hyphen)",
          max_per_level({'max-people per level PER account': '3'}), (3, 'rules_tab'))

    for raw in ('', '0', 'x'):
        rules, _ = rules_of([['Rule', 'Value'], ['Max people per level per account', raw]])
        check(f"{raw!r} -> default 1 with its note", max_per_level(rules),
              (1, f'default: not a positive integer ({raw!r})'))
    rules, _ = rules_of([['Rule', 'Value'], ['Max people per level per account']])
    check("ragged row reads value ''", rules, {'Max people per level per account': ''})
    rules, _ = rules_of([['Rule', 'Value'], ['', '5'], ['Other rule', 'yes']])
    check("blank keys skipped", rules, {'Other rule': 'yes'})

    rules, note = read_rules(FixtureSheet({}))
    check("missing Rules tab -> {}", rules, {})
    check_true("... and a note saying so", note.startswith('Rules tab unreadable: '), note)
    check_true("... capped at 120 chars of the error",
               len(note) <= len('Rules tab unreadable: ') + 120, note)
    check("no row -> default", max_per_level(rules), (1, 'default: row missing'))


def test_share_51_250() -> None:
    """The Rules tab's `51-250 share of each batch` (Luka, 2026-10-08):
    a whole percent 0-100, `%` optional, default 50."""
    check("no row -> 50", share_51_250({}), (50, 'default: row missing'))
    check("'60%' -> 60", share_51_250({'51-250 share of each batch': '60%'}), (60, 'rules_tab'))
    check("'0' -> 0 (all 11-50)", share_51_250({' 51-250 Share of each batch ': ' 0 '}),
          (0, 'rules_tab'))
    for raw in ('', '101', 'half', '50.5'):
        check(f"{raw!r} -> default 50 with its note",
              share_51_250({'51-250 share of each batch': raw}),
              (50, f'default: not a whole percent 0-100 ({raw!r})'))


_OCT5 = date(2026, 10, 5)
_OCT_RANGE = DEMAND_RANGE_FMT.format(tab='Oct 2026')


def _oct_tab(total_p: str = '440', drop: tuple[str, ...] = ()) -> list[list]:
    """The live Oct 2026 month tab's shape (2026-10-05): Oct 5 at P=J (index
    9), E=K; the email block's Total on row 7, LinkedIn total on row 14,
    'Total all Platforms' on row 18."""
    def r(label, p='', e=''):
        return [label] + [''] * 8 + [p, e]
    rows = [
        [''] * 9 + ['Oct 5', ''],
        ['Email'] + [''] * 8 + ['P', 'E'],
        r('Podcast', '60'), r('Mentorship'), r('Sales', '380'), r('Partnerships'),
        r('Total', total_p, '0'),
        r(''), r('LinkedIn'),
        r('Podcast LinkedIn', '10'), r('Mentorship LinkedIn'), r('Sales LinkedIn', '20'),
        r('Content LinkedIn'), r('LinkedIn total', '30', '0'),
        r(''), r(''), r(''),
        r('Total all Platforms', '470'),
    ]
    return [row for row in rows if row[0] not in drop]


def test_read_daily_totals_live_oct_layout() -> None:
    totals = read_daily_totals(FixtureSheet({_OCT_RANGE: _oct_tab()}), _OCT5)
    check("both channels", sorted(totals), ['Email', 'LinkedIn'])
    email = totals['Email']
    check("Email off the Total row",
          (email.planned, email.executed, email.remaining, email.source, email.row, email.label),
          (440, 0, 440, 'total_row', 7, 'Total'))
    li = totals['LinkedIn']
    check("LinkedIn off the LinkedIn total row",
          (li.planned, li.row, li.source, li.label), (30, 14, 'total_row', 'LinkedIn total'))
    check("ledger id names the label", email.ledger_id, 'total:Total')
    check("to_dict shape", email.to_dict(),
          {'channel': 'Email', 'label': 'Total', 'planned': 440, 'executed': 0,
           'remaining': 440, 'row': 7, 'source': 'total_row'})

    demands, stops = read_demand(FixtureSheet({_OCT_RANGE: _oct_tab()}), _OCT5)
    check("'Total all Platforms' is no longer demand:unknown_lane",
          [s for s in stops if s[0] == 'Total all Platforms'], [])
    check("read_demand still reads the four lanes", sorted(d.label for d in demands),
          ['Podcast', 'Podcast LinkedIn', 'Sales', 'Sales LinkedIn'])
    check("no unknown_lane stop at all", [s for s in stops if s[1] == 'demand:unknown_lane'], [])


def test_read_daily_totals_fallbacks() -> None:
    blank = read_daily_totals(FixtureSheet({_OCT_RANGE: _oct_tab(total_p='')}), _OCT5)['Email']
    check("blank Total P -> lane sum 60 + 380",
          (blank.planned, blank.executed, blank.row, blank.source), (440, 0, None, 'lane_sum'))
    zero = read_daily_totals(FixtureSheet({_OCT_RANGE: _oct_tab(total_p='0')}), _OCT5)['Email']
    check("Total P 0 is a real number, not a fallback",
          (zero.planned, zero.source, zero.row), (0, 'total_row', 7))
    gone = read_daily_totals(FixtureSheet({_OCT_RANGE: _oct_tab(drop=('Total',))}), _OCT5)
    check("Total row gone -> lane sum", (gone['Email'].planned, gone['Email'].source),
          (440, 'lane_sum'))
    no_li = _oct_tab(drop=('LinkedIn total', 'Podcast LinkedIn', 'Sales LinkedIn'))
    check("row gone and lane sum 0 -> no entry",
          'LinkedIn' in read_daily_totals(FixtureSheet({_OCT_RANGE: no_li}), _OCT5), False)

    no_day = _oct_tab()
    no_day[0] = [''] * 11
    check("no day column -> {}", read_daily_totals(FixtureSheet({_OCT_RANGE: no_day}), _OCT5), {})

    over = DailyTotal(channel='Email', label='Total', planned=10, executed=12, row=7,
                      source='total_row')
    check("remaining clamps at 0 when E > P", over.remaining, 0)


TESTS = (
    test_persona_from_level_role, test_parse_slice, test_active_from,
    test_person_pick_to_dict_is_json_safe, test_account_pick_to_dict_new_keys,
    test_vocabulary_shape,
    test_col_letter, test_month_tab, test_day_columns_hit, test_day_columns_miss,
    test_day_columns_zero_padded_header,
    test_read_demand_stops, test_demand_line_p_cells_check, test_read_demand_linkedin_block,
    test_read_demand_no_day_column, test_read_campaigns,
    test_read_campaigns_linkedin_row,
    test_read_campaigns_linkedin_use_case_falls_back_to_variant,
    test_read_campaigns_linkedin_id_column_ignores_provider,
    test_read_campaigns_linkedin_ragged_row_blank_id,
    test_read_campaigns_smartlead_column_k,
    test_read_campaigns_smartlead_blank_id_on_short_rows,
    test_read_campaigns_smartlead_never_column_m,
    test_read_campaigns_provider_none_resolves_from_environment,
    test_read_campaigns_unknown_provider_raises,
    test_parse_status,
    test_read_campaigns_columns_found_by_header_when_reordered,
    test_read_campaigns_missing_or_repeated_header_raises,
    test_writeback_went_unaffected_by_provider_label,
    test_write_executed_five_outcomes,
    test_write_executed_linkedin_own_cell_never_the_email_row,
    test_write_executed_follows_lane_rows_after_a_sort,
    test_write_executed_missing_or_duplicated_label_writes_nothing,
    test_write_executed_refuses_once_e_is_formulas,
    test_gsheets_cli_dry_run_raises,
    test_fixture_sheet_unknown_range_raises,
    test_went_ids_subtraction, test_went_ids_push_passed_zero_forces_empty,
    test_went_ids_push_stage_passed_zero_forces_empty,
    test_went_ids_picks_not_in_queue_excluded, test_went_ids_caps_candidate_to_dispatchs_own_count,
    test_executed_by_lane, test_sweep_updates,
    test_apply_sweep_state,
    test_writeback_push_passed_zero_no_writes_no_flips,
    test_writeback_three_pushed_ids_exact_e_and_sweep,
    test_writeback_adapter_label_derives_from_planner_run,
    test_planner_package_exposes_writeback, test_planner_writeback_adapter_calls_nothing_live,
    test_writeback_sorted_mid_run_balances,
    test_parse_share, test_read_campaigns_share_column, test_read_campaigns_departments,
    test_read_rules_and_max_per_level, test_share_51_250, test_read_daily_totals_live_oct_layout,
    test_read_daily_totals_fallbacks,
)


def main() -> int:
    for fn in TESTS:
        try:
            fn()
        except Exception as e:  # one broken test (or sibling module) never hides the rest
            FAILURES.append(f"{fn.__name__} raised {type(e).__name__}: {e}")
    if FAILURES:
        print(f"{len(FAILURES)} FAILED\n")
        for f in FAILURES:
            print(f"  - {f}\n")
        return 1
    print(f"all {len(TESTS)} planner spine tests passed")
    return 0


if __name__ == '__main__':
    sys.exit(main())
