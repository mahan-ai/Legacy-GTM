"""
Tests for the allocator (`allocate.py`, C6 core): largest remainder, which
rows a person may take, the smooth weighted round-robin order, Planning
holds, the daily-total trim, and the partition invariant. Pure, no network:

    python3 -m tools.planner.test_allocate

Rows are built in Python with the live Campaigns tab's values (2026-10-05).
"""
from __future__ import annotations

import dataclasses
import random
import sys

from .allocate import (
    Allocation, Assignment, Candidate, allocate, chain_fact_names, eligible_rows,
    largest_remainder, row_matches, walk,
)
from .models import (
    ACCOUNT_FACT_NAMES, LINKEDIN, MAGNET_USE_CASE, STATUS_ARCHIVED, STATUS_LIVE, STATUS_PLANNING,
    CampaignRow, Fact,
)

FAILURES: list[str] = []

_SUB = ('Third-party PM', 'Owner-operator', 'Multifamily', 'Single Family')
_EXEC = 'Owner, CEO, COO, CFO, President'


def check(label: str, got, want) -> None:
    if got != want:
        FAILURES.append(f"{label}\n     got  {got!r}\n     want {want!r}")


def check_true(label: str, ok: bool, detail=None) -> None:
    if not ok:
        suffix = f' — {detail!r}' if detail else ''
        FAILURES.append(f"{label}  (false){suffix}")


def _row(row: int, approach: str, use_case: str, level: str, share, *,
         status: str = STATUS_LIVE, departments=('Leasing',), channel: str = 'Email',
         persona: str = _EXEC, sub_niches=_SUB, employee_range: str = '11-250') -> CampaignRow:
    segment = {'L4': 'C-suite', 'L3': 'Head', 'L2': 'Manager', 'L1': 'Agent'}[level]
    dept = ', '.join(departments)
    return CampaignRow(
        name=f'{approach}/Leasing/{level}/{segment}/{employee_range}/{use_case}',
        campaign_id=f'cid-{row}', niche='Property Management', sub_niches=tuple(sub_niches),
        target_level=level, persona=persona, employee_range=employee_range,
        use_case=use_case, required_vars=('firstName',), status=status,
        approach=approach, function=dept or None, row=row, channel=channel,
        target_levels=(level,), status_raw=status,
        share=None if share is None else float(share),
        share_raw='' if share is None else str(share), departments=tuple(departments),
    )


def _l4_rows(podcast_status: str = STATUS_LIVE) -> list[CampaignRow]:
    return [
        _row(2, 'sales', 'leasing-service', 'L4', 50),
        _row(6, 'podcast', 'guest-invite', 'L4', 20, status=podcast_status),
        _row(8, 'mentorship', 'advice', 'L4', 20),
        _row(9, 'content', 'leasing-time', 'L4', 10),
    ]


def _cand(rid: str, rank: int, *, persona: str = 'C-suite', level: str = 'L4',
          role_type: str | None = 'Executive / Owner', tried=(), has_linkedin=False,
          employee_range: str | None = '11-50',
          sub_niches=('Residential - Multifamily',)) -> Candidate:
    return Candidate(record_id=rid, account_id=f'acct-{rid}', persona=persona, level=level,
                     role_type=role_type, rank_key=(rank,), tried_use_cases=frozenset(tried),
                     has_linkedin=has_linkedin, employee_range=employee_range,
                     sub_niches=tuple(sub_niches))


def _with_rows(c: Candidate, rows: list[CampaignRow]) -> Candidate:
    got, reason, detail = eligible_rows(c, rows)
    assert reason is None, (c.record_id, reason, detail)
    return dataclasses.replace(c, row_ids=tuple(r.row for r in got))


def _csuite(n: int, rows: list[CampaignRow]) -> list[Candidate]:
    return [_with_rows(_cand(f'p{i:02d}', i), rows) for i in range(n)]


def _row_order(assignments: list[Assignment]) -> list[int]:
    return [a.row.row for a in sorted(assignments, key=lambda a: a.candidate.rank_key)]


def _ids(assignments: list[Assignment]) -> list[str]:
    return [a.candidate.record_id for a in assignments]


# ------------------------------------------------------ largest_remainder


def test_largest_remainder() -> None:
    check("[50,20,20,10] x7", largest_remainder([50, 20, 20, 10], 7), [4, 1, 1, 1])
    check("[50,20,20,10] x10", largest_remainder([50, 20, 20, 10], 10), [5, 2, 2, 1])
    check("[50,20,20,10] x3", largest_remainder([50, 20, 20, 10], 3), [1, 1, 1, 0])
    check("[90,10] x1", largest_remainder([90, 10], 1), [1, 0])
    check("[70,30] x3", largest_remainder([70, 30], 3), [2, 1])
    check("[50,50] x1 lower index wins the tie", largest_remainder([50, 50], 1), [1, 0])
    check("[0,0] x5", largest_remainder([0, 0], 5), [0, 0])
    check("total 0", largest_remainder([50, 20, 20, 10], 0), [0, 0, 0, 0])
    check("negative total", largest_remainder([50, 50], -3), [0, 0])
    for weights in ([50, 20, 20, 10], [90, 10], [70, 30], [33, 33, 34], [1, 1, 1], [5, 2, 2, 1]):
        for total in range(0, 25):
            check(f"sum {weights} x{total}", sum(largest_remainder(weights, total)), total)


# ------------------------------------------------------ smooth weighted round-robin


def test_swrr_exact_order() -> None:
    rows = _l4_rows()
    for n, want in ((10, [2, 6, 8, 2, 2, 9, 2, 6, 8, 2]),
                    (7, [2, 6, 8, 2, 2, 2, 9]),
                    (3, [2, 6, 8])):
        alloc = allocate(_csuite(n, rows), rows, {'Email': 100})
        check(f"SWRR order, {n} C-suite", _row_order(alloc.picks), want)
        check(f"SWRR nothing trimmed or held, {n}", (alloc.held, alloc.trimmed), ([], []))
    alloc = allocate(_csuite(10, rows), rows, {'Email': 100})
    check("one group for 10 C-suite", len(alloc.groups), 1)
    g = alloc.groups[0]
    check("group header", (g['persona'], g['row_ids'], g['size']), ('C-suite', [2, 6, 8, 9], 10))
    check("group quotas and assigned",
          [(r['row'], r['quota'], r['assigned']) for r in g['rows']],
          [(2, 5, 5), (6, 2, 2), (8, 2, 2), (9, 1, 1)])
    check("group row report keys", sorted(g['rows'][0]),
          ['assigned', 'name', 'quota', 'row', 'share', 'status'])


# ------------------------------------------------------ eligible_rows


def test_eligible_head_of_operations() -> None:
    rows = [_row(3, 'sales', 'slow-listing', 'L3', 90, departments=('Leasing', 'Operations')),
            _row(4, 'podcast', 'guest-invite', 'L3', 10, departments=('Leasing',))]
    head_ops = _cand('h1', 0, persona='Head of operations', level='L3', role_type='Operations')
    got, reason, _ = eligible_rows(head_ops, rows)
    check("Head of operations gets only the sales row", ([r.row for r in got], reason), ([3], None))
    leasing_only = [dataclasses.replace(r, departments=('Leasing',)) for r in rows]
    got, reason, detail = eligible_rows(head_ops, leasing_only)
    check("Head of operations with Leasing-only L3 rows",
          (got, reason, detail), ((), 'fill:no_row', 'Head of operations/L3/role_type=Operations'))
    check("casefold + strip on role_type",
          row_matches(dataclasses.replace(head_ops, role_type='  operations '), rows[0]), True)
    blank = dataclasses.replace(head_ops, role_type=None)
    check("blank role_type below L4 never matches a department list", row_matches(blank, rows[0]), False)
    wildcard = dataclasses.replace(rows[1], departments=())
    check("empty Department is a wildcard", row_matches(blank, wildcard), True)


def test_eligible_no_share() -> None:
    rows = [_row(10, 'sales', 'follow-up-intro', 'L1', None, persona='Leasing Agent'),
            _row(11, 'content', 'leasing-time', 'L1', None, persona='Leasing Agent')]
    agent = _cand('a1', 0, persona='Leasing agent', level='L1', role_type='Leasing')
    check("L1 rows without a share", eligible_rows(agent, rows), ((), 'fill:no_share', 'rows 10,11'))
    zero = [dataclasses.replace(r, share=0.0) for r in rows]
    check("share 0 is no share", eligible_rows(agent, zero)[1], 'fill:no_share')


def test_eligible_exhausted() -> None:
    rows = _l4_rows()
    tried = ('leasing-service', 'guest-invite', 'advice', 'leasing-time')
    c = _cand('c1', 0, tried=tried)
    check("C-suite who tried all four", eligible_rows(c, rows),
          ((), 'fill:exhausted_use_cases', 'advice,guest-invite,leasing-service,leasing-time'))
    got, reason, _ = eligible_rows(_cand('c2', 0, tried=('leasing-service',)), rows)
    check("a tried copy-angle drops only that row", ([r.row for r in got], reason), ([6, 8, 9], None))


def test_eligible_l4_any_department() -> None:
    rows = _l4_rows()
    got, reason, _ = eligible_rows(_cand('c1', 0, role_type='Executive / Owner'), rows)
    check("L4 matches any department", ([r.row for r in got], reason), ([2, 6, 8, 9], None))
    got, _, _ = eligible_rows(_cand('c2', 0, role_type=None), rows)
    check("L4 with blank role_type still matches", [r.row for r in got], [2, 6, 8, 9])


def test_archived_never_matches() -> None:
    archived = _row(12, 'sales', 'applicant-screening', 'L4', 40, status=STATUS_ARCHIVED)
    c = _cand('c1', 0)
    check("Archived row with a share never matches", row_matches(c, archived), False)
    check("only an Archived row -> no_row", eligible_rows(c, [archived])[1], 'fill:no_row')
    planning = dataclasses.replace(archived, status=STATUS_PLANNING)
    check("Planning row matches", row_matches(c, planning), True)


def test_linkedin_needs_profile() -> None:
    li = _row(20, 'podcast', 'note', 'L4', 100, channel=LINKEDIN)
    check("LinkedIn row without a profile", row_matches(_cand('c1', 0), li), False)
    check("LinkedIn row with a profile", row_matches(_cand('c1', 0, has_linkedin=True), li), True)
    typo = dataclasses.replace(li, channel='linkedin')
    check("other channel spelling never matches",
          row_matches(_cand('c1', 0, has_linkedin=True), typo), False)


def test_sub_niche_and_size() -> None:
    retail = _row(21, 'sales', 'leasing-service', 'L4', 50, sub_niches=('Commercial / Retail',))
    check("Commercial / Retail row vs a Multifamily account", row_matches(_cand('c1', 0), retail), False)
    row = _l4_rows()[0]
    check("11-250 row contains an 11-50 account", row_matches(_cand('c1', 0), row), True)
    check("unknown size matches", row_matches(_cand('c1', 0, employee_range=None), row), True)
    check("251-1K account vs 11-250 row",
          row_matches(_cand('c1', 0, employee_range='251-1K'), row), False)
    check("blank row size matches",
          row_matches(_cand('c1', 0, employee_range='251-1K'),
                      dataclasses.replace(row, employee_range='')), True)


# ------------------------------------------------------ allocate


def test_planning_hold() -> None:
    rows = _l4_rows(podcast_status=STATUS_PLANNING)
    alloc = allocate(_csuite(10, rows), rows, {'Email': 100})
    check("2 podcast people held", (len(alloc.held), {a.row.row for a in alloc.held}), (2, {6}))
    check("8 picks", len(alloc.picks), 8)
    check("held people ranked where SWRR put them", _ids(alloc.held), ['p01', 'p07'])
    check("Planning does not count against the channel",
          alloc.channels['Email'], {'remaining': 100, 'assigned_live': 8, 'kept': 8, 'trimmed': 0})


def test_trim_to_daily_total() -> None:
    rows = _l4_rows()
    alloc = allocate(_csuite(10, rows), rows, {'Email': 4})
    check("keeps 4", len(alloc.picks), 4)
    # SWRR gave R2 p00,p03,p04,p06,p09 · R6 p01,p07 · R8 p02,p08 · R9 p05;
    # counts [5,2,2,1] -> keep [2,1,1,0], best-ranked per row.
    check("kept are the best per row", sorted((a.row.row, a.candidate.record_id) for a in alloc.picks),
          [(2, 'p00'), (2, 'p03'), (6, 'p01'), (8, 'p02')])
    check("picks best-first", _ids(alloc.picks), ['p00', 'p01', 'p02', 'p03'])
    check("6 trimmed", sorted(_ids(alloc.trimmed)), ['p04', 'p05', 'p06', 'p07', 'p08', 'p09'])
    check("channel report", alloc.channels['Email'],
          {'remaining': 4, 'assigned_live': 10, 'kept': 4, 'trimmed': 6})


def test_missing_channel_trims_all() -> None:
    rows = _l4_rows()
    alloc = allocate(_csuite(5, rows), rows, {LINKEDIN: 30})
    check("no Email total -> every Email pick trimmed", (len(alloc.picks), len(alloc.trimmed)), (0, 5))
    check("Email reported though missing", alloc.channels['Email'],
          {'remaining': 0, 'assigned_live': 5, 'kept': 0, 'trimmed': 5})
    check("LinkedIn reported though unused", alloc.channels[LINKEDIN],
          {'remaining': 30, 'assigned_live': 0, 'kept': 0, 'trimmed': 0})


def test_sub_grouping_by_history() -> None:
    rows = _l4_rows()
    fresh = _with_rows(_cand('p00', 1), rows)
    tried = _with_rows(_cand('p01', 0, tried=('leasing-service',)), rows)
    alloc = allocate([fresh, tried], rows, {'Email': 100})
    check("two groups", [(g['persona'], g['row_ids']) for g in alloc.groups],
          [('C-suite', [2, 6, 8, 9]), ('C-suite', [6, 8, 9])])
    where = {a.candidate.record_id: a.row.row for a in alloc.picks}
    check("the one who tried leasing-service is not on R2", where['p01'] != 2, True)
    check("the fresh one gets the biggest share", where['p00'], 2)


def test_persona_group_order() -> None:
    l4 = _l4_rows()
    l3 = [_row(3, 'sales', 'slow-listing', 'L3', 90), _row(4, 'podcast', 'guest-invite', 'L3', 10)]
    rows = l4 + l3
    head = _with_rows(_cand('h1', 0, persona='Head of leasing', level='L3', role_type='Leasing'), rows)
    exec_ = _with_rows(_cand('e1', 5), rows)
    alloc = allocate([head, exec_], rows, {'Email': 100})
    check("groups follow PERSONAS order", [g['persona'] for g in alloc.groups],
          ['C-suite', 'Head of leasing'])


def test_rejects_bad_row_ids() -> None:
    rows = _l4_rows()
    for label, cand in (('no row_ids', _cand('x', 0)),
                        ('unknown row', dataclasses.replace(_cand('x', 0), row_ids=(99,)))):
        try:
            allocate([cand], rows, {'Email': 10})
        except ValueError:
            continue
        FAILURES.append(f"{label}: allocate did not raise ValueError")
    no_share = [dataclasses.replace(rows[0], share=None)] + rows[1:]
    try:
        allocate([dataclasses.replace(_cand('x', 0), row_ids=(2,))], no_share, {'Email': 10})
    except ValueError:
        pass
    else:
        FAILURES.append("row without share: allocate did not raise ValueError")


def _signature(a: Allocation) -> tuple:
    def rows_of(xs):
        return [(x.candidate.record_id, x.row.row) for x in xs]
    return (rows_of(a.picks), rows_of(a.held), rows_of(a.trimmed), a.groups, a.channels)


def _mixed_batch() -> tuple[list[Candidate], list[CampaignRow]]:
    rows = _l4_rows(podcast_status=STATUS_PLANNING) + [
        _row(3, 'sales', 'slow-listing', 'L3', 90, departments=('Leasing', 'Operations')),
        _row(4, 'podcast', 'guest-invite', 'L3', 10),
        _row(7, 'sales', 'slow-listing', 'L2', 70, persona='Leasing Manager'),
        _row(10, 'content', 'leasing-time', 'L2', 30, persona='Leasing Manager'),
    ]
    cands = []
    for i in range(12):
        tried = ('leasing-service',) if i % 4 == 0 else ()
        cands.append(_with_rows(_cand(f'c{i:02d}', i, tried=tried), rows))
    for i in range(5):
        cands.append(_with_rows(_cand(f'h{i:02d}', i, persona='Head of leasing', level='L3',
                                      role_type='Leasing'), rows))
        cands.append(_with_rows(_cand(f'o{i:02d}', i, persona='Head of operations', level='L3',
                                      role_type='Operations'), rows))
    for i in range(7):
        cands.append(_with_rows(_cand(f'm{i:02d}', i % 3, persona='Leasing manager', level='L2',
                                      role_type='Leasing'), rows))
    return cands, rows


def test_determinism() -> None:
    cands, rows = _mixed_batch()
    base = _signature(allocate(cands, rows, {'Email': 15}))
    rng = random.Random(20261005)
    for k in range(5):
        shuffled = cands[:]
        rng.shuffle(shuffled)
        check(f"shuffle {k} gives the same Allocation", _signature(allocate(shuffled, rows, {'Email': 15})), base)


def test_partition_invariant() -> None:
    cands, rows = _mixed_batch()
    for total in (0, 1, 7, 15, 100):
        alloc = allocate(cands, rows, {'Email': total})
        out = _ids(alloc.picks) + _ids(alloc.held) + _ids(alloc.trimmed)
        check(f"no duplicates at total {total}", len(out), len(set(out)))
        check(f"every input lands once at total {total}", sorted(out),
              sorted(c.record_id for c in cands))
        check(f"picks within total {total}", len(alloc.picks) <= total, True)
        check_true(f"held are Planning rows at total {total}",
                   all(a.row.status == STATUS_PLANNING for a in alloc.held))
        check_true(f"picks are Live rows at total {total}",
                   all(a.row.status == STATUS_LIVE for a in alloc.picks))
        check_true(f"no one gets a tried copy-angle at total {total}",
                   all(a.row.use_case not in a.candidate.tried_use_cases
                       for a in alloc.picks + alloc.held + alloc.trimmed))


def test_empty() -> None:
    alloc = allocate([], _l4_rows(), {'Email': 5})
    check("empty batch", (alloc.picks, alloc.held, alloc.trimmed, alloc.groups),
          ([], [], [], []))
    check("empty batch still reports the channel", alloc.channels['Email'],
          {'remaining': 5, 'assigned_live': 0, 'kept': 0, 'trimmed': 0})


# --------------------------------------------- sales hook x magnet (F8, F9.1)


def _magnet_row(row: int, level: str = 'L4', fallback: str = '') -> CampaignRow:
    r = _row(row, 'sales', MAGNET_USE_CASE, level, 50)
    return dataclasses.replace(r, required_vars=('subject_1', 'email_1', 'email_2', 'email_3'),
                               fallback=fallback)


def test_walk_magnet_fit_false_falls_back() -> None:
    magnet_row = _magnet_row(20, fallback='content/Leasing/L4/C-suite/11-250/advice')
    advice_row = dataclasses.replace(_row(21, 'content', 'advice', 'L4', 20), name=magnet_row.fallback)
    chain = [magnet_row, advice_row]
    cand = _cand('p1', 0)
    assignment, why = walk(cand, chain, {}, magnet_fit=lambda c: False)
    check("no fit -> lands on the Fallback row", assignment.row.row, advice_row.row)
    check("fell_back is set", assignment.fell_back, True)
    assignment2, _ = walk(cand, chain, {}, magnet_fit=lambda c: True)
    check("a fit -> stays on the magnet row", assignment2.row.row, magnet_row.row)
    assignment3, _ = walk(cand, chain, {})  # magnet_fit=None: never skip on it
    check("magnet_fit=None never skips the magnet row", assignment3.row.row, magnet_row.row)
    check("the fallback case names NO reason (it landed on a real row)", why, '')
    # Finding 5 (verifier, W2 fix round): the assertion above this comment
    # used to read `'no fitting hook x magnet pair' in why or why == ''`,
    # which is true of ANY string — `walk` always clears `why` to '' once
    # it returns an Assignment, so that check could never fail. With no
    # Fallback row at all, nothing can be assigned, and `why` is the real
    # per-row reason text `walk` accumulated.
    no_fallback_assignment, no_fallback_why = walk(cand, [magnet_row], {}, magnet_fit=lambda c: False)
    check("no Fallback row + no fit -> nothing assigned", no_fallback_assignment, None)
    check("...and why names the real reason for row 20",
          no_fallback_why, 'row 20 no fitting hook x magnet pair for this person right now')


def test_walk_magnet_fit_only_applies_to_live_email_magnet_rows() -> None:
    """A Planning magnet row, a LinkedIn magnet row and a non-magnet Email
    row are never skipped by `magnet_fit` — it only ever gates a Live,
    Email, `MAGNET_USE_CASE` row."""
    planning = dataclasses.replace(_magnet_row(30), status=STATUS_PLANNING)
    linkedin_magnet = dataclasses.replace(_magnet_row(31), channel=LINKEDIN)
    other_use_case = _row(32, 'sales', 'intro', 'L4', 50)
    cand = _cand('p1', 0, has_linkedin=True)
    always_false = lambda c: False  # noqa: E731
    a1, _ = walk(cand, [planning], {}, magnet_fit=always_false)
    check("a Planning magnet row is unaffected by magnet_fit", a1.row.row, 30)
    a2, _ = walk(cand, [linkedin_magnet], {}, magnet_fit=always_false)
    check("a LinkedIn magnet row is unaffected by magnet_fit", a2.row.row, 31)
    a3, _ = walk(cand, [other_use_case], {}, magnet_fit=always_false)
    check("a non-magnet row is unaffected by magnet_fit", a3.row.row, 32)


def test_chain_fact_names_magnet_row_asks_for_listing_facts() -> None:
    magnet_row = _magnet_row(40)
    check("a magnet row alone asks nothing extra with magnet_fact_names=()",
          chain_fact_names([magnet_row]), [])
    check("with magnet_fact_names, a magnet chain asks for the listing facts too",
          chain_fact_names([magnet_row], ACCOUNT_FACT_NAMES), list(ACCOUNT_FACT_NAMES))
    non_magnet = _row(41, 'sales', 'intro', 'L4', 50)
    check("a non-magnet row is unaffected by magnet_fact_names",
          chain_fact_names([non_magnet], ACCOUNT_FACT_NAMES), [])


def test_allocate_threads_magnet_fit_into_the_walk() -> None:
    """End to end: `allocate(... magnet_fact_names=..., magnet_fit=...)`
    makes the same choice `walk` would, and the flag lands on the
    Assignment `fill.py` reads (`fill:fell_back`)."""
    magnet_row = _magnet_row(50, fallback='content/Leasing/L4/C-suite/11-250/advice')
    advice_row = dataclasses.replace(_row(51, 'content', 'advice', 'L4', 20), name=magnet_row.fallback)
    rows = [magnet_row, advice_row]
    cands = [_with_rows(_cand('m1', 0), rows)]
    facts = {'acct-m1': {'listing_category': Fact(value='none')}}
    alloc = allocate(cands, rows, {'Email': 5}, facts,
                     magnet_fact_names=ACCOUNT_FACT_NAMES, magnet_fit=lambda c: False)
    check("one pick, landed on the Fallback", [a.row.row for a in alloc.picks], [advice_row.row])
    check("fell_back is True", alloc.picks[0].fell_back, True)
    alloc_fit = allocate(cands, rows, {'Email': 5}, facts,
                         magnet_fact_names=ACCOUNT_FACT_NAMES, magnet_fit=lambda c: True)
    check("a fitting pair keeps the head row", [a.row.row for a in alloc_fit.picks], [magnet_row.row])
    alloc_default = allocate(cands, rows, {'Email': 5}, facts)
    check("no magnet_fit passed -> default behaviour, head row kept",
          [a.row.row for a in alloc_default.picks], [magnet_row.row])


def test_chain_fact_names_only_the_live_head_counts() -> None:
    """engineering-spec PLN-2: "an allotment whose HEAD row has use_case ==
    MAGNET_USE_CASE, status Live and channel Email" — not any row of the
    chain, and not a Planning head. A magnet row reached only as someone's
    Fallback (never the head) and a Planning magnet head must not widen
    facts_needed, however `any(...)` over the whole chain would fold them
    in."""
    magnet_fallback = _magnet_row(42)
    direct_head = dataclasses.replace(_row(43, 'sales', 'intro', 'L4', 50), fallback=magnet_fallback.name)
    check("a magnet row reached only as a Fallback (never the head) is not counted",
          chain_fact_names([direct_head, magnet_fallback], ACCOUNT_FACT_NAMES), [])

    planning_head = dataclasses.replace(_magnet_row(44), status=STATUS_PLANNING)
    check("a Planning magnet head does not widen facts_needed either",
          chain_fact_names([planning_head], ACCOUNT_FACT_NAMES), [])

    live_head = _magnet_row(45)
    check("a Live magnet head still widens it (the baseline case)",
          chain_fact_names([live_head], ACCOUNT_FACT_NAMES), list(ACCOUNT_FACT_NAMES))


def test_allocate_magnet_facts_needed_without_facts_pending() -> None:
    """engineering-spec PLN-2 test 1, verbatim: "A Live magnet Email row ->
    facts_needed lists the 3 listing names for its accounts, and its pick
    is not facts_pending." "Nothing else changes": with no --facts at all
    (facts=None, the pre-research p1/p2 plan), the magnet fold-in widens
    what research is asked for but must never itself gate the walk — a
    magnet row's own required_vars never name listing facts, so its pick
    keeps landing on the head exactly as it did before this feature
    existed. A content row's account stays absent from facts_needed."""
    magnet_row = _magnet_row(60)
    cands = [_with_rows(_cand('f1', 0), [magnet_row])]
    alloc = allocate(cands, [magnet_row], {'Email': 5}, None, magnet_fact_names=ACCOUNT_FACT_NAMES)
    check("the magnet pick lands (one pick, no facts file at all)", len(alloc.picks), 1)
    check("facts_needed lists the 3 listing names for this account",
          alloc.facts_needed.get('acct-f1'), list(ACCOUNT_FACT_NAMES))
    check("the pick is NOT facts_pending", alloc.picks[0].facts_pending, False)

    content_row = _row(61, 'content', 'advice', 'L4', 50)
    cands2 = [_with_rows(_cand('f2', 0), [content_row])]
    alloc2 = allocate(cands2, [content_row], {'Email': 5}, None, magnet_fact_names=ACCOUNT_FACT_NAMES)
    check("a content row's account is absent from facts_needed", 'acct-f2' in alloc2.facts_needed, False)


TESTS = [
    test_largest_remainder,
    test_swrr_exact_order,
    test_eligible_head_of_operations,
    test_eligible_no_share,
    test_eligible_exhausted,
    test_eligible_l4_any_department,
    test_archived_never_matches,
    test_linkedin_needs_profile,
    test_sub_niche_and_size,
    test_planning_hold,
    test_trim_to_daily_total,
    test_missing_channel_trims_all,
    test_sub_grouping_by_history,
    test_persona_group_order,
    test_rejects_bad_row_ids,
    test_determinism,
    test_partition_invariant,
    test_empty,
    test_walk_magnet_fit_false_falls_back,
    test_walk_magnet_fit_only_applies_to_live_email_magnet_rows,
    test_chain_fact_names_magnet_row_asks_for_listing_facts,
    test_allocate_threads_magnet_fit_into_the_walk,
    test_chain_fact_names_only_the_live_head_counts,
    test_allocate_magnet_facts_needed_without_facts_pending,
]


def main() -> int:
    for fn in TESTS:
        fn()
    if FAILURES:
        print(f"{len(FAILURES)} FAILED\n")
        for f in FAILURES:
            print(f"  - {f}\n")
        return 1
    print(f"all {len(TESTS)} allocator tests passed")
    return 0


if __name__ == '__main__':
    sys.exit(main())
