"""Offline tests for batch_log.py: fake run files in a temp repo root, fake
Attio enrollments, and a fake sheet that records every update and evaluates
the SUMIFS formulas over the Batches rows it was given (ISO dates written
USER_ENTERED become real dates, so the DATE() criterion is what is tested).
Nothing real is read or written.

    python3 context/process/workflows/batch/test_batch_log.py
"""
from __future__ import annotations

import collections
import importlib.util
import io
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from contextlib import redirect_stdout
from datetime import date, datetime, timedelta, timezone

HERE = os.path.dirname(os.path.abspath(__file__))
spec = importlib.util.spec_from_file_location('batch_log', os.path.join(HERE, 'batch_log.py'))
bl = importlib.util.module_from_spec(spec)
spec.loader.exec_module(bl)
from tools.planner.sheet import SheetError  # noqa: E402  (batch_log put the repo on sys.path)

FAILURES: list[str] = []
H = {h: i for i, h in enumerate(bl.HEADER)}       # every column by its header name, never a letter
NOW = datetime(2026, 10, 15, 12, 0)
E_ROWS = (3, 4, 5, 6, 10, 11, 12, 13)   # the Oct 2026 lane rows (found by label, not assumed)
REAL_TZ = bl.TZ
bl.TZ = None   # the fake run files carry naive local times; test_fixed_zone sets the real zone


def check(label, got, want):
    ok = got == want
    print(f"  {'PASS' if ok else 'FAIL'}  {label}" + ('' if ok else f'\n        got  {got!r}\n        want {want!r}'))
    if not ok:
        FAILURES.append(label)


def quiet(fn, *a, **kw):
    with redirect_stdout(io.StringIO()) as buf:
        out = fn(*a, **kw)
    return out, buf.getvalue()


# ------------------------------------------------------------------ fakes

def _col(letters):
    n = 0
    for ch in letters:
        n = n * 26 + ord(ch) - 64
    return n


A1_RE = re.compile(r"^'?([^'!]+)'?!([A-Z]+)(\d+)(?::([A-Z]+)(\d+))?$")
SUMIFS_RE = re.compile(r'^=SUMIFS\((\w+)!([A-Z]+):\2,\1!\$A:\$A,DATE\((\d+),(\d+),(\d+)\)\)$')   # letter form
SUMIFS_HDR = re.compile(r'^=SUMIFS\(INDEX\((\w+)!\$A:\$(?P<end>[A-Z]+),0,MATCH\("([^"]+)",\1!\$1:\$1,0\)\),'
                        r'\1!\$A:\$A,DATE\((\d+),(\d+),(\d+)\)\)$')                   # header form


GOOGLE_COLS, GOOGLE_ROWS = 26, 1000    # a new Google tab's grid (the live Batches tab was this, 2026-10-15)


class FakeSheet:
    """Tabs of {(row, col): value}. update() applies USER_ENTERED parsing
    (ISO date -> date, "'text" -> text, numbers -> numbers, '=' -> formula);
    get() returns formatted, ragged rows with formulas evaluated.

    Every tab has a grid like a real one (`grids` {title: columns}): 26
    columns for the Batches and Daily fixtures and for a tab add_sheet makes
    without `cols`, a wider fixture (the month tabs) its own width; 1000 rows.
    As Sheets does, a get whose range STARTS outside the grid and an update
    that reaches outside it raise 'exceeds grid limits' (a get that starts
    inside is clipped: A1:Y5000 reads a 1000-row tab). `events` logs every
    write and resize in order."""

    def __init__(self, tabs=None, can_add=True, grids=None):
        self.tabs = {k: dict(v) for k, v in (tabs or {}).items()}
        self.updates: list[tuple[str, list]] = []
        self.events: list[tuple] = []
        self.can_add = can_add
        self.grids = {k: GOOGLE_COLS if k in ('Batches', 'Daily') else max(
            [GOOGLE_COLS] + [c for (_r, c) in v]) for k, v in self.tabs.items()}
        self.grids.update(grids or {})

    def add_sheet(self, title, index=None, cols=GOOGLE_COLS):
        if not self.can_add:
            raise SheetError('unknown command: batch')
        items = list(self.tabs.items())
        items.insert(len(items) if index is None else index, (title, {}))
        self.tabs = dict(items)
        self.grids[title] = cols
        self.events.append(('add', title, cols))

    def set_grid_columns(self, title, n):
        if not self.can_add:
            raise SheetError('unknown command: batch')
        if n < self.grids[title]:
            raise AssertionError(f'{title}: a resize from {self.grids[title]} to {n} columns would delete columns')
        self.grids[title] = n
        self.events.append(('grid', title, n))

    def _grid_error(self, tab, a1):
        return SheetError(f'Range ({a1}) exceeds grid limits. Max rows: {GOOGLE_ROWS}, '
                          f'max columns: {self.grids[tab]}')

    def tab_titles(self):
        return list(self.tabs)

    def hide_columns(self, title, start, end):
        self.hidden = getattr(self, 'hidden', []) + [(title, start, end)]

    @staticmethod
    def _parse(v):
        if isinstance(v, (int, float)):
            return v
        s = str(v)
        if s == '':
            return None
        if s.startswith("'"):
            return s[1:]
        if re.match(r'^\d{4}-\d{2}-\d{2}$', s):
            return date.fromisoformat(s)
        if s.startswith('='):
            return s
        try:
            return int(s)
        except ValueError:
            try:
                return float(s)
            except ValueError:
                return s

    def update(self, a1, values):
        m = A1_RE.match(a1)
        assert m, a1
        tab, c0, r0 = m.group(1), _col(m.group(2)), int(m.group(3))
        if tab not in self.tabs:
            raise SheetError(f'Unable to parse range: {a1}')
        width = max([len(r) for r in values] + [1])
        if c0 + width - 1 > self.grids[tab] or r0 + len(values) - 1 > GOOGLE_ROWS:
            raise self._grid_error(tab, a1)
        self.updates.append((a1, values))
        self.events.append(('update', a1))
        g = self.tabs[tab]
        for i, row in enumerate(values):
            for j, v in enumerate(row):
                p = self._parse(v)
                if p is None:
                    g.pop((r0 + i, c0 + j), None)
                else:
                    g[(r0 + i, c0 + j)] = p

    def _eval(self, v):
        if isinstance(v, str) and v.startswith('='):
            m = SUMIFS_RE.match(v)
            if m:
                src, col = self.tabs[m.group(1)], _col(m.group(2))
            else:
                m = SUMIFS_HDR.match(v)
                assert m, v
                src = self.tabs[m.group(1)]
                if _col(m.group('end')) > self.grids[m.group(1)]:
                    return '#REF!'               # the INDEX range reaches past the source tab's grid
                col = next((c for (r, c), x in sorted(src.items()) if r == 1 and x == m.group(3)), None)
                if col is None:
                    return '#N/A'
            want = date(*(int(x) for x in m.groups()[-3:]))
            return sum(x for (r, c), x in src.items() if c == col and isinstance(x, (int, float))
                       and src.get((r, 1)) == want)
        return v

    def _fmt(self, v):
        v = self._eval(v)
        if isinstance(v, date):
            return v.isoformat()
        if isinstance(v, float) and v.is_integer():
            return str(int(v))
        return str(v)

    def get(self, a1):
        m = A1_RE.match(a1)
        tab = m.group(1)
        if tab not in self.tabs:
            raise SheetError(f'Unable to parse range: {a1}')
        r0, c0 = int(m.group(3)), _col(m.group(2))
        r1, c1 = (int(m.group(5)), _col(m.group(4))) if m.group(4) else (r0, c0)
        if c0 > self.grids[tab] or r0 > GOOGLE_ROWS:
            raise self._grid_error(tab, a1)
        r1, c1 = min(r1, GOOGLE_ROWS), min(c1, self.grids[tab])
        g = self.tabs[tab]
        rows = []
        for r in range(r0, r1 + 1):
            row = [self._fmt(g[(r, c)]) if (r, c) in g else '' for c in range(c0, c1 + 1)]
            while row and row[-1] == '':
                row.pop()
            rows.append(row)
        while rows and not rows[-1]:
            rows.pop()
        return rows

    def value(self, tab, cell):
        m = re.match(r'([A-Z]+)(\d+)', cell)
        return self._eval(self.tabs[tab].get((int(m.group(2)), _col(m.group(1)))))


def month_tab(e_values=None, p_values=None):
    """'Oct 2026' laid out like the real tab: row 1 'Oct N' on each P column,
    row 2 P/E, lanes in rows 3-6 and 10-13, totals in 7 and 14."""
    g = {(1, 1): 'Approach', (2, 1): 'Email', (9, 1): 'LinkedIn', (7, 1): 'Total', (14, 1): 'LinkedIn total'}
    labels = {3: 'Podcast', 4: 'Mentorship', 5: 'Sales', 6: 'Content', 10: 'Podcast LinkedIn',
              11: 'Mentorship LinkedIn', 12: 'Sales LinkedIn', 13: 'Content LinkedIn'}
    for r, lab in labels.items():
        g[(r, 1)] = lab
    for d in range(1, 32):
        pc = 2 + 2 * (d - 1)
        g[(1, pc)] = f'Oct {d}'
        g[(2, pc)], g[(2, pc + 1)] = 'P', 'E'
        g[(7, pc)], g[(14, pc)] = 'TOTAL-P', 'LI-TOTAL-P'
        g[(7, pc + 1)], g[(14, pc + 1)] = 'TOTAL-E', 'LI-TOTAL-E'
        for r in labels:
            g[(r, pc)] = 60   # Luka's P
    for (d, r), v in (e_values or {}).items():
        g[(r, 2 + 2 * (d - 1) + 1)] = v
    return g


def e_cell(day, row):
    return f'{bl.sh.col_letter(2 + 2 * (day - 1) + 1)}{row}'


# ------------------------------------------------------------- fake repo

def ts(dt):
    return dt.timestamp()


def w(root, rel, obj=None, text=None, mtime=None):
    p = os.path.join(root, rel)
    os.makedirs(os.path.dirname(p), exist_ok=True)
    with open(p, 'w', encoding='utf-8') as f:
        f.write(text if text is not None else json.dumps(obj))
    if mtime is not None:
        os.utime(p, (ts(mtime), ts(mtime)))
    return p


RECENT = NOW - timedelta(hours=1)
OLD = datetime(2026, 10, 13, 10, 0)


def make_repo():
    root = tempfile.mkdtemp(prefix='batch-log-test-')
    P, F, I, R = 'tools/planner/runs', 'tools/finder/runs', 'tools/ingest/runs', 'tools/research/runs'
    acc = 'a1\td1.com\td1.com\na2\td2.com\td2.com\n'
    # b1 Finding people: cohort only, fresh
    w(root, f'{P}/2026-10-06-loop-t-b1-cohort.txt', text=acc, mtime=RECENT)
    # b2 Finding people 1 of 2: + a finder report (no report.accounts: its file slug d1-com counts)
    w(root, f'{P}/2026-10-06-loop-t-b2-cohort.txt', text=acc, mtime=RECENT)
    w(root, f'{F}/2026-10-15-loop-t-b2-find-d1-com.json', {'cost': {'people': 7, 'total_usd': 0.2}}, mtime=RECENT)
    # b3 Finding emails & research: + listings run, its own (old per-batch) bank report ended
    w(root, f'{P}/2026-10-06-loop-t-b3-cohort.txt', text=acc, mtime=RECENT)
    w(root, f'{F}/2026-10-15-loop-t-b3-find-d1-com.json', {'cost': {'people': 4, 'total_usd': 0.1}}, mtime=RECENT)
    w(root, f'{R}/2026-10-15-loop-t-b3-listings-facts.json', {}, mtime=RECENT)
    w(root, f'{I}/2026-10-15-loop-t-b3-bank.json', {'applied': True, 'started': z(datetime(2026, 10, 15, 10, 50)),
      'ended': z(datetime(2026, 10, 15, 10, 55))}, mtime=RECENT)
    # b4 Waiting for you: + plan + review with rendered rows
    w(root, f'{P}/2026-10-06-loop-t-b4-cohort.txt', text=acc, mtime=RECENT)
    w(root, f'{P}/2026-10-06-loop-t-b4-final-plan.json',
      {'picks': [{'email': 'a@x.com'}, {'email': ''}, {'email': 'b@x.com'}]}, mtime=RECENT)
    w(root, f'{I}/2026-10-15-loop-t-b4-review.json',
      {'applied': True, 'report': {'review': {'rendered': 2, 'by_reason': {'review:not_personalized': 1}}}},
      mtime=RECENT)
    # b5 Sent, b30-style: routing + enrollments, no dispatch report, no approved marker
    w(root, f'{P}/2026-10-06-loop-t-b5-cohort.txt', text=acc, mtime=datetime(2026, 10, 14, 9))
    w(root, f'{P}/2026-10-06-loop-t-b5-final-plan.json', {'picks': [{'email': 'a@x.com'}, {'email': 'b@x.com'}]},
      mtime=datetime(2026, 10, 14, 10))
    w(root, f'{P}/2026-10-06-loop-t-b5-final-routing.json', {'people': ['p5a', 'p5b']},
      mtime=datetime(2026, 10, 14, 10))
    # b6 Failed: Cursor, cohort two days old, its round log failed (no Cursor state)
    w(root, f'{P}/2026-10-06-cursor-t-b6-cohort.txt', text=acc, mtime=OLD)
    w(root, f'{P}/2026-10-06-cursor-t-b6-cursor.log', mtime=OLD,
      text='Traceback\ntools.ingest.attio.AttioError: POST /x failed after 5 attempts: 429: {"s":1}\n[exit 1]\n')
    # b7 Sent across midnight, with a dispatch report holding 2 preflight
    w(root, f'{P}/2026-10-06-loop-t-b7-cohort.txt', text=acc, mtime=datetime(2026, 10, 14, 20))
    w(root, f'{P}/2026-10-06-loop-t-b7-final-routing.json', {'people': ['p7a', 'p7b']},
      mtime=datetime(2026, 10, 14, 21))
    w(root, f'{I}/2026-10-14-loop-t-b7-dispatch.json',
      {'applied': True, 'balanced': True, 'report': {'held_preflight': 2, 'held_review': 0}},
      mtime=datetime(2026, 10, 14, 23))
    # an old pre-START batch and a non-batch cohort are never discovered
    w(root, f'{P}/2026-09-15-cohort.txt', text=acc, mtime=datetime(2026, 9, 15))
    w(root, f'{P}/2026-10-06-loop-old-b1-cohort.txt', text=acc, mtime=datetime(2026, 10, 5))
    w(root, 'context/history/batch-index.jsonl', text=json.dumps(
        {'batch': 'loop-t-b5', 'run_date': '2026-10-14', 'spend_usd': {'total': 1.234},
         'finder': {'people_found': 99}}) + '\n')
    return root


def z(dt):
    """A naive local datetime as the UTC ISO the run reports carry."""
    return dt.astimezone(timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')


def at(y, m, d, h, mi=0):
    return ts(datetime(y, m, d, h, mi))


def enrollments():
    return [
        {'person': 'p5a', 'day': date(2026, 10, 14), 'lane': 'Email:sales', 'at': at(2026, 10, 14, 11)},
        {'person': 'p5b', 'day': date(2026, 10, 14), 'lane': bl.lane_key_of('LinkedIn', 'li/podcast/Leasing/L4'),
         'at': at(2026, 10, 14, 11, 5)},
        {'person': 'p7a', 'day': date(2026, 10, 14), 'lane': 'Email:podcast', 'at': at(2026, 10, 14, 23, 50)},
        {'person': 'p7b', 'day': date(2026, 10, 15), 'lane': 'Email:content', 'at': at(2026, 10, 15, 0, 10)},
        {'person': 'x1', 'day': date(2026, 10, 14), 'lane': 'Email:sales', 'at': at(2026, 10, 14, 8)},
        {'person': 'x2', 'day': date(2026, 10, 14), 'lane': 'Email:referral', 'at': at(2026, 10, 14, 8)},
    ]


def kw(root, sheet, enr=None):
    return dict(root=root, client=sheet, now=NOW, enrollments=enr if enr is not None else enrollments())


def by_batch(values):
    """{batch: row}, rows padded to the header (a sheet read comes back ragged)."""
    return {r[1]: list(r) + [''] * (len(bl.HEADER) - len(r)) for r in values[1:] if len(r) > 1}


# ------------------------------------------------------------------ tests

def test_lane_counting():
    print('lane counting (writeback.py rules)')
    check('first path segment', bl.lane_key_of('Email', 'sales/Leasing/L4/x'), 'Email:sales')
    check("li/<lane>/... uses the second", bl.lane_key_of('LinkedIn', 'li/mentorship/x'), 'LinkedIn:mentorship')
    check('blank channel counts as Email', bl.lane_key_of(None, 'Podcast/x'), 'Email:podcast')

    class FakeAttio:
        def query(self, obj, flt):
            assert obj == 'campaign_enrollments' and flt == {'enrolled_date': {'$gte': '2026-10-14'}}
            return [{'created_at': '2026-10-14T17:23:41.969203628Z', 'values': {
                'enrolled_date': [{'value': '2026-10-14'}], 'channel': [{'option': {'title': 'LinkedIn'}}],
                'campaign_name': [{'value': 'li/sales/Leasing/L4'}], 'person': [{'target_record_id': 'p1'}]}}]
    enr = bl.fetch_enrollments(date(2026, 10, 14), FakeAttio())
    check('fetch_enrollments normalises person/day/lane', (enr[0]['person'], enr[0]['day'], enr[0]['lane']),
          ('p1', date(2026, 10, 14), 'LinkedIn:sales'))
    check('created_at with nanoseconds parses', enr[0]['at'] is not None, True)
    truth = bl.attio_truth(['2026-10-14'], enrollments())
    check('truth drops non-sheet lanes (referral)', dict(truth[date(2026, 10, 14)]),
          {'Email:sales': 2, 'LinkedIn:podcast': 1, 'Email:podcast': 1})


def test_fetch_enrollments_excludes_canary():
    print("fetch_enrollments drops the canary company (CONTEXT.md 3.14, F22, F22.11): "
          "\"canaries never inflate the north star\"")

    def enr_row(rid, *, person, company=None, at='2026-10-14T10:00:00Z'):
        v = {'enrolled_date': [{'value': '2026-10-14'}], 'channel': [{'option': {'title': 'Email'}}],
             'campaign_name': [{'value': 'sales/Leasing/L4/C-suite/11-250/magnet'}],
             'person': [{'target_record_id': person}]}
        if company is not None:
            v['company'] = [{'target_record_id': company}]
        return {'id': {'record_id': rid}, 'created_at': at, 'values': v}

    def company(cid, name):
        return {'id': {'record_id': cid}, 'values': {'name': [{'value': name}]}}

    raw = [enr_row('e1', person='p-real', company='c-real'),
           enr_row('e2', person='p-canary', company='c-canary'),
           enr_row('e3', person='p-no-company')]      # no company ref at all: never dropped on that account
    companies = {'c-real': company('c-real', 'Atrium'), 'c-canary': company('c-canary', bl.CANARY_COMPANY_NAME)}

    class FakeAttio:
        def __init__(self):
            self.by_ids_calls = []

        def query(self, obj, flt):
            assert obj == 'campaign_enrollments' and flt == {'enrolled_date': {'$gte': '2026-10-14'}}
            return list(raw)

        def by_ids(self, obj, ids):
            self.by_ids_calls.append((obj, sorted(ids)))
            assert obj == 'companies'
            return {cid: companies[cid] for cid in ids if cid in companies}

    a = FakeAttio()
    enr = bl.fetch_enrollments(date(2026, 10, 14), a)
    check('the canary enrollment is dropped; the real one and the one with no company stay',
          sorted(e['person'] for e in enr), ['p-no-company', 'p-real'])
    check('one by_ids(companies, ...) call, for exactly the two company ids seen',
          a.by_ids_calls, [('companies', ['c-canary', 'c-real'])])

    class NoByIdsAttio:
        """A client with no `by_ids` at all (test_lane_counting's FakeAttio is
        one): fetch_enrollments must never call it when no enrollment carries
        a company ref, or every pre-canary caller would break."""

        def query(self, obj, flt):
            return [enr_row('e1', person='p1')]       # no company ref
    check('no company refs at all: by_ids is never called, nothing dropped',
          [e['person'] for e in bl.fetch_enrollments(date(2026, 10, 14), NoByIdsAttio())], ['p1'])


def test_preferred_report_by_started_not_filename():
    print("_preferred: the newest report by its own started time (report.newest's rule), never by filename or mtime")
    docs = {'tools/ingest/runs/2026-10-14-b1-review.json': {'applied': True, 'started': '2026-10-14T09:00:00Z',
                                                             'v': 'old'},
            'tools/ingest/runs/2026-10-14-b1-review-2.json': {'applied': True, 'started': '2026-10-14T08:00:00Z',
                                                               'v': 'earlier, but a "-2" filename'}}
    check('a later-looking filename (-2) with an earlier started time loses to the real newest',
          bl._preferred(list(docs), docs)['v'], 'old')
    docs2 = {'tools/ingest/runs/2026-10-14-b1-dispatch-dry.json': {'applied': False,
                                                                   'started': '2026-10-14T10:00:00Z', 'v': 'dry'},
             'tools/ingest/runs/2026-10-14-b1-dispatch.json': {'applied': True,
                                                                'started': '2026-10-14T09:00:00Z', 'v': 'applied'}}
    check('an applied report wins over a dry one even when the dry one is newer',
          bl._preferred(list(docs2), docs2)['v'], 'applied')
    check('no candidates at all: None', bl._preferred([], {}), None)
    check('every candidate unreadable (never loaded into docs): None', bl._preferred(['x.json'], {}), None)
    docs3 = {'a.json': {'applied': True, 'v': 'no started'},
             'b.json': {'applied': True, 'started': '2026-10-14T09:00:00Z', 'v': 'has started'}}
    check('a report missing started sorts as the oldest (never crashes)',
          bl._preferred(list(docs3), docs3)['v'], 'has started')
    check('only dry reports exist (none applied): the dry fallback still works, newest by started',
          bl._preferred(list(docs2), {k: {**v, 'applied': False} for k, v in docs2.items()})['v'], 'dry')


def test_statuses_and_numbers():
    print('statuses and numbers from the run files')
    root = make_repo()
    try:
        res, _ = quiet(bl.sync, **kw(root, FakeSheet({'Batches': {}})))
        rows = by_batch(res['values'])
        S, PR = H['Status'], H['Progress']
        check('header is exactly A..Y', res['values'][0], bl.HEADER)
        check('every row is 25 cells', {len(r) for r in res['values']}, {25})
        check('Progress right after Status, Updated at last', (bl.HEADER[4], bl.HEADER[-1]), ('Progress', 'Updated at'))
        check('cohort, nothing searched: Finding people 0 of 2', rows['loop-t-b1'][S:S + 2],
              ['Finding people', "'0 of 2 accounts"])
        check('one finder report (by its file slug): 1 of 2', rows['loop-t-b2'][S:S + 2],
              ['Finding people', "'1 of 2 accounts"])
        check('bank ended: Finding emails & research, no round yet', rows['loop-t-b3'][S:S + 2],
              ['Finding emails & research', ''])
        check('applied review: Waiting for you, N drafts', rows['loop-t-b4'][S:S + 2], ['Waiting for you', "'2 drafts"])
        check('sends, no marker, no report (b30): Sent, of picks', rows['loop-t-b5'][S:S + 2], ['Sent', "'2 of 2 sent"])
        check('Cursor log [exit 1]: Failed with the error', rows['cursor-t-b6'][S:S + 2],
              ['Failed', "'failed: AttioError 429"])
        check('pre-START and non-batch cohorts are not discovered',
              [b for b in rows if 'old' in b or b == '2026-09-15'], [])
        check('System column', (rows['loop-t-b1'][2], rows['cursor-t-b6'][2]), ('Claude Code', 'Cursor'))
        check('accounts = cohort lines', rows['loop-t-b1'][H['Accounts']], 2)
        check('people found = finder reports cost.people', rows['loop-t-b2'][H['People found']], 7)
        check('picks / with email from the final plan', rows['loop-t-b4'][H['Picks']:H['With email'] + 1], [3, 2])
        check('drafts written = rendered', rows['loop-t-b4'][H['Drafts written']], 2)
        check('spend from batch-index when present', rows['loop-t-b5'][H['Spend $']], 1.23)
        check('spend from run reports otherwise', rows['loop-t-b2'][H['Spend $']], 0.2)
        check('unsent batch has no date and no Sent', (rows['loop-t-b1'][0], rows['loop-t-b1'][SENT]), ('', ''))
        check('Updated today is HH:MM (forced text)', rows['loop-t-b1'][H['Updated']], "'11:00")
        check("Updated another day is 'Oct 13 10:00'", rows['cursor-t-b6'][H['Updated']], "'Oct 13 10:00")
        check('Updated at = UTC ISO of the newest evidence (forced text)', rows['loop-t-b1'][H['Updated at']],
              "'" + bl._iso(ts(RECENT)))
        check('a template (not personalized) pick is not called held', rows['loop-t-b4'][NOTE], '')
        check('not-sent note explains every pick', bl.not_sent_note(8, collections.Counter(no_email=2, missing_variable=1)),
              'not sent 8: no email 2, missing personal line 1, held at pre-send check 5')
        check('nothing held', bl.not_sent_note(0, {}), 'all sent')
        check('a Failed row says it in Progress, not in the Note', rows['cursor-t-b6'][NOTE], '')
        check('dispatch holds are not repeated in the note (Not sent explains them)', rows['loop-t-b7'][NOTE], '')
        check('Other / Adjustment rows: Status -, Progress blank',
              {(r[S], r[PR]) for r in res['values'][1:] if r[1] in (bl.OTHER, bl.ADJUST)}, {('-', '')})
    finally:
        shutil.rmtree(root, ignore_errors=True)


def test_attribution_rows():
    print('attribution: lanes, midnight, Other, b30-style')
    root = make_repo()
    try:
        res, _ = quiet(bl.sync, **kw(root, FakeSheet({'Batches': {}})))
        v = res['values']
        rows = by_batch(v)
        L = {k: bl.COL_IDX[c] for k, c in bl.LANE_COL.items()}
        b5 = rows['loop-t-b5']
        check('b30-style batch (no dispatch report) gets Sent from enrollments',
              (b5[0], b5[SENT], b5[L['Email:sales']], b5[L['LinkedIn:podcast']]), ('2026-10-14', 2, 1, 1))
        check('LinkedIn li/... lands in LI Podcast', b5[L['LinkedIn:podcast']], 1)
        check('b30-style note says so', 'no dispatch report, sent counts from Attio' in b5[NOTE], True)
        b7, b7c = rows['loop-t-b7'], rows['loop-t-b7 (cont.)']
        check('across midnight: first row', (b7[0], b7[SENT], b7[L['Email:podcast']]), ('2026-10-14', 1, 1))
        check('across midnight: (cont.) row', (b7c[0], b7c[SENT], b7c[L['Email:content']]), ('2026-10-15', 1, 1))
        check('(cont.) row carries only the sends', [b7c[H[h]] for h in (
            'Progress', 'Updated', 'Accounts', 'People found', 'Picks', 'With email', 'Drafts written', 'Not sent',
            'Spend $')], [''] * 9)
        check('(cont.) row keeps Status Sent', (b7[H['Status']], b7c[H['Status']]), ('Sent', 'Sent'))
        others = [r for r in v[1:] if r[1] == bl.OTHER]
        check('one Other row, the non-batch remainder only', [(r[0], r[SENT], r[L['Email:sales']]) for r in others],
              [('2026-10-14', 1, 1)])
        check("Other row's System/Status/Note", others[0][2:4] + [others[0][NOTE]], ['-', '-', bl.OTHER_NOTE])
        days = [r[0] for r in v[1:] if r[0]]
        check('chronological, oldest first', days, sorted(days))
        # a re-picked person counts once: the batch frozen last before the enrollment
        cnt, _ = bl.attribute([{'person': 'p', 'day': date(2026, 10, 14), 'lane': 'Email:sales', 'at': 300}],
                              {'old': ({'p'}, 100), 'new': ({'p'}, 200), 'later': ({'p'}, 400)})
        check('overlapping allowlists: counted once, to the right batch', list(cnt), [('new', date(2026, 10, 14))])
    finally:
        shutil.rmtree(root, ignore_errors=True)


def test_setup_seed_formulas_and_rerun():
    print('setup: tab, seeded adjustments, formulas, idempotent rerun')
    root = make_repo()
    try:
        # current E: 10-14 Sales 5 (Attio says 2), Podcast 1 (= truth), 10-15 Content 9 (today: not seeded)
        e = {(14, 5): 5, (14, 3): 1, (15, 6): 9, (14, 10): 1}
        # 10-13: every E blank (never written back) while Attio has a send -> not seeded
        enr = enrollments() + [{'person': 'x3', 'day': date(2026, 10, 13), 'lane': 'Email:sales', 'at': 1}]
        sheet = FakeSheet({'Oct 2026': month_tab(e)})
        before = dict(sheet.tabs['Oct 2026'])
        out, _ = quiet(bl.setup, apply=True, months=['Oct 2026'], seed=True, **kw(root, sheet, enr))
        check('tab created', out['created'] and 'Batches' in sheet.tabs, True)
        check('...52 columns wide (A..AZ), not the default 26',
              [e for e in sheet.events if e[:2] == ('add', 'Batches')], [('add', 'Batches', bl.GRID_COLS)])
        check('...so the legend lands at AA', sheet.value('Batches', f'{bl.LEGEND_COL}1'), bl.LEGEND[0][0])
        check('one seed row for the past day that differed', [(s['day'], dict(s['lanes'])) for s in out['seeds']],
              [(date(2026, 10, 14), {'Email:sales': 3})])
        month_writes = [a for a, _ in sheet.updates if a.startswith("'Oct 2026'")]
        ok_ranges = all(re.match(r"^'Oct 2026'!([A-Z]+)(3|10):\1(6|13)$", a) for a in month_writes)
        check('formulas only in E3:E6 / E10:E13 ranges', ok_ranges, True)
        e_cols = {bl.sh.col_letter(2 + 2 * (d - 1) + 1) for d in range(1, 32)}
        check('every write is in an E column (read from rows 1-2)',
              {re.match(r"^'Oct 2026'!([A-Z]+)", a).group(1) for a in month_writes} <= e_cols, True)
        check('62 updates (31 days x 2 blocks)', len(month_writes), 62)
        after = sheet.tabs['Oct 2026']
        untouched = all(after.get(k) == v for k, v in before.items() if not (k[0] in E_ROWS and
                                                                               bl.sh.col_letter(k[1]) in e_cols))
        check('P cells, labels and rows 7/14 untouched', untouched, True)
        check('E cell is the SUMIFS formula', after[(5, 2 + 2 * 13 + 1)], bl.e_formula(date(2026, 10, 14), 'Email:sales'))
        check('E 10-14 Sales unchanged after the switch (seeded)', sheet.value('Oct 2026', e_cell(14, 5)), 5)
        check('E 10-14 Podcast = Attio', sheet.value('Oct 2026', e_cell(14, 3)), 1)
        check('E 10-14 LI Podcast = Attio', sheet.value('Oct 2026', e_cell(14, 10)), 1)
        check('E 10-15 Content = Attio (today never seeded)', sheet.value('Oct 2026', e_cell(15, 6)), 1)
        check('E 10-13 (all blank before) takes Attio, not seeded', sheet.value('Oct 2026', e_cell(13, 5)), 1)
        check('E for an empty day is 0', sheet.value('Oct 2026', e_cell(3, 4)), 0)
        adj_rows = [r for r in sheet.get(bl.TAB_RANGE)[1:] if r[1] == bl.ADJUST]
        check('seeded Adjustment row note', [r[NOTE] for r in adj_rows], ['kept from the sheet before 2026-10-15'])

        tab1 = dict(sheet.tabs['Batches'])
        n1 = len(sheet.updates)
        out2, _ = quiet(bl.setup, apply=True, months=['Oct 2026'], seed=True, **kw(root, sheet, enr))
        check('rerun seeds nothing new', out2['seeds'], [])
        check('rerun leaves the tab identical', sheet.tabs['Batches'], tab1)
        check('rerun writes the same 62 formula ranges + 1 tab update + 1 legend + Daily + Synced',
              len(sheet.updates) - n1, 66)
        check('rerun keeps E 10-14 Sales at 5', sheet.value('Oct 2026', e_cell(14, 5)), 5)
        mism, _ = quiet(bl.verify, ['2026-10-14', '2026-10-15'], **kw(root, sheet, enr))
        check('verify: clean after setup', mism, [])
        more = enr + [{'person': 'x9', 'day': date(2026, 10, 14), 'lane': 'Email:sales', 'at': 1}]
        mism, _ = quiet(bl.verify, ['2026-10-14'], **kw(root, sheet, more))
        check('verify: a new enrollment not yet synced is two mismatches', sorted(m['kind'] for m in mism),
              ['month_e', 'tab'])
    finally:
        shutil.rmtree(root, ignore_errors=True)


def test_adjust_persists():
    print('adjustments persist across syncs')
    root = make_repo()
    try:
        sheet = FakeSheet({'Batches': {}, 'Oct 2026': month_tab()})
        quiet(bl.sync, apply=True, **kw(root, sheet))
        quiet(bl.adjust, date(2026, 10, 14), 'Email:sales', -1, 'paused before sending', apply=True,
              **kw(root, sheet))
        quiet(bl.sync, apply=True, **kw(root, sheet))
        res, _ = quiet(bl.sync, apply=True, **kw(root, sheet))
        adj = [r for r in res['values'][1:] if r[1] == bl.ADJUST]
        check('one Adjustment row kept after two more syncs',
              [(r[0], r[LI['Email:sales']], r[SENT], r[NOTE]) for r in adj],
              [('2026-10-14', -1, -1, 'paused before sending')])
        quiet(bl.setup, apply=True, months=['Oct 2026'], **kw(root, sheet))
        check('E 10-14 Sales = Attio 2 - 1 adjusted', sheet.value('Oct 2026', e_cell(14, 5)), 1)
        mism, _ = quiet(bl.verify, ['2026-10-14'], **kw(root, sheet))
        check('verify accepts kept adjustments', mism, [])
        res, _ = quiet(bl.sync, apply=True, **kw(root, sheet, enrollments()[:2]))
        n = len(sheet.get(bl.TAB_RANGE))
        check('fewer rows: stale rows below are cleared', n, len(res['values']))
        try:
            bl.adjust(date(2026, 10, 14), 'Email:nope', 1, '', root=root, client=sheet, now=NOW)
            check('bad lane refused', False, True)
        except ValueError:
            check('bad lane refused', True, True)
    finally:
        shutil.rmtree(root, ignore_errors=True)


def test_failures_and_interval():
    print('failure never raises without strict; min interval')
    root = make_repo()
    try:
        class Broken(FakeSheet):
            def get(self, a1):
                raise SheetError('network down')
        res, out = quiet(bl.sync, apply=True, **kw(root, Broken()))
        check('apply with an unreadable tab: ok False, no raise', res['ok'], False)
        check('one batch_log line', out.strip().startswith('batch_log: failed'), True)
        try:
            quiet(bl.sync, apply=True, strict=True, **kw(root, Broken()))
            check('strict raises', False, True)
        except SheetError:
            check('strict raises', True, True)

        class Exploding(FakeSheet):
            def update(self, a1, values):
                raise RuntimeError('boom')
        res, _ = quiet(bl.sync, apply=True, **kw(root, Exploding({'Batches': {}})))
        check('a write failure is swallowed too', res['ok'], False)
        rec = json.load(open(os.path.join(root, bl.LAST_PATH)))
        check('a failed sync keeps its attempt stamp, and records no success',
              (rec.get('attempt_epoch'), 'at_epoch' in rec), (ts(NOW), False))
        res, _ = quiet(bl.sync, apply=False, **kw(root, Broken()))
        check('dry run with no tab still builds rows', res['ok'] and len(res['values']) > 1, True)

        sheet = FakeSheet({'Batches': {}})
        quiet(bl.sync, apply=True, **kw(root, sheet))
        n = len(sheet.updates)
        res, _ = quiet(bl.sync, apply=True, min_interval_s=600, **kw(root, sheet))
        check('min interval: skipped, nothing written', (res.get('skipped'), len(sheet.updates)), (True, n))
        out, _ = quiet(bl.setup, apply=True, months=['Oct 2026'],
                       **kw(root, FakeSheet({'Oct 2026': month_tab()}, can_add=False)))
        check('setup without addSheet: says so and skips', out['ok'], False)
    finally:
        shutil.rmtree(root, ignore_errors=True)


SENT = bl.HEADER.index('Sent')
NOTE = bl.HEADER.index('Note')
LI = {k: bl.COL_IDX[c] for k, c in bl.LANE_COL.items()}


def test_dates_are_real_dates():
    print('the DATE() criterion only matches real dates')
    sheet = FakeSheet({'Batches': {}, 'X': {}}, grids={'Batches': bl.GRID_COLS})
    sheet.update('Batches!A1:B2', [['Date sent', 'Podcast'], ['2026-10-14', 3]])
    sheet.update('Batches!A3:B3', [["'2026-10-14", 5]])   # a text date would be missed
    sheet.update('X!A1', [[bl.e_formula(date(2026, 10, 14), 'Email:podcast')]])
    check('ISO written USER_ENTERED is a date, text is not', sheet.value('X', 'A1'), 3)
    sheet.grids['Batches'] = 26
    check("the E formula's $A:$AZ past a 26-column grid is an error (why setup widens first)",
          sheet.value('X', 'A1'), '#REF!')


def test_narrow_grid():
    print('a Batches tab still 26 columns wide: the legend never fails a sync, the probe never errors')
    root = make_repo()
    try:
        # setup not run yet on this tab, but it is already in the new layout (a fresh tab some
        # helper made 26 wide): the table fits (A..Y), the legend at AA does not
        sheet = FakeSheet({'Batches': {}, 'Oct 2026': month_tab()})
        check('fixture: 26 columns', sheet.grids['Batches'], 26)
        res, out = quiet(bl.sync, apply=True, **kw(root, sheet))
        check('sync ok although the legend is outside the grid', res['ok'], True)
        check('...one legend line, then it carries on', out.count('legend not written'), 1)
        check('...the table is written', sheet.get(bl.TAB_RANGE)[0], bl.HEADER)
        check('...the Daily tab is written', 'Daily' in sheet.tabs and bool(sheet.get('Daily!A1:A1')), True)
        rec = json.load(open(os.path.join(root, bl.LAST_PATH)))
        check('...and the last success is stamped (the throttle and trailing sync engage)',
              rec.get('at_epoch'), ts(NOW))
        try:
            ok = bl.layout_ok(sheet, [[h for h in bl.HEADER if h not in ('Progress', 'Updated at')]])
            check("layout_ok's legend probe outside a 26-column grid: 'no legend', not an error", ok, False)
        except Exception as e:  # noqa: BLE001
            check("layout_ok's legend probe outside a 26-column grid: 'no legend', not an error", repr(e), False)
        check('grid_has_column: Z yes, AZ no', (bl.grid_has_column(sheet, 26), bl.grid_has_column(sheet, 52)),
              (True, False))
        check('grid_has_column: a tab that does not read is unknown', bl.grid_has_column(sheet, 52, 'Nope'), None)

        # a helper that cannot resize (the Cursor VM's get/update only): setup stops, writes nothing
        narrow = FakeSheet({'Batches': dict(sheet.tabs['Batches']), 'Oct 2026': month_tab()}, can_add=False)
        out2, said = quiet(bl.setup, apply=True, months=['Oct 2026'], **kw(root, narrow))
        check('setup that cannot widen the grid: ok False, nothing written',
              (out2['ok'], narrow.updates, 'cannot widen' in said), (False, [], True))
        # a resize that does not take: setup says so and writes nothing
        class Stuck(FakeSheet):
            def set_grid_columns(self, title, n):
                self.events.append(('grid?', title, n))
        stuck = Stuck({'Batches': dict(sheet.tabs['Batches']), 'Oct 2026': month_tab()})
        out3, _ = quiet(bl.setup, apply=True, months=['Oct 2026'], **kw(root, stuck))
        check('a resize that did not take: ok False, nothing written', (out3['ok'], stuck.updates), (False, []))
        # once widened, the legend lands and a second setup resizes nothing
        wide = FakeSheet({'Batches': dict(sheet.tabs['Batches']), 'Oct 2026': month_tab()})
        quiet(bl.setup, apply=True, months=['Oct 2026'], **kw(root, wide))
        n = len(wide.events)
        out4, _ = quiet(bl.setup, apply=True, months=['Oct 2026'], **kw(root, wide))
        check('after setup the legend is at AA; a rerun finds the grid ok and resizes nothing',
              (wide.value('Batches', f'{bl.LEGEND_COL}1'), out4['grid'],
               [e for e in wide.events[n:] if e[0] == 'grid']), (bl.LEGEND[0][0], 'ok', []))
    finally:
        shutil.rmtree(root, ignore_errors=True)


def _git(root, *args, when=None):
    env = dict(os.environ, GIT_AUTHOR_NAME='t', GIT_AUTHOR_EMAIL='t@x', GIT_COMMITTER_NAME='t',
               GIT_COMMITTER_EMAIL='t@x')
    if when:
        env['GIT_AUTHOR_DATE'] = env['GIT_COMMITTER_DATE'] = when.strftime('%Y-%m-%dT%H:%M:%S')
    subprocess.run(['git', '-C', root, *args], env=env, check=True, capture_output=True)


def test_same_rows_on_a_fresh_clone():
    print('a fresh clone (every mtime = checkout time) builds the same rows')
    root = make_repo()
    clone = tempfile.mkdtemp(prefix='batch-log-clone-')
    try:
        # b8 / b9 both hold person 'pp' (a re-pick). b9's routing is frozen
        # LATER but b8 dispatches the person: credit follows b8's applied
        # dispatch window, never a file time.
        P, I = 'tools/planner/runs', 'tools/ingest/runs'
        w(root, f'{P}/2026-10-06-loop-t-b8-cohort.txt', text='a\n', mtime=datetime(2026, 10, 14, 8))
        w(root, f'{P}/2026-10-06-loop-t-b8-final-routing.json', {'people': ['pp']}, mtime=datetime(2026, 10, 14, 9))
        w(root, f'{I}/2026-10-14-loop-t-b8-dispatch.json', {'applied': True, 'started': '2026-10-14T13:00:00Z',
          'ended': '2026-10-14T13:10:00Z', 'report': {}}, mtime=datetime(2026, 10, 14, 14, 20))
        w(root, f'{P}/2026-10-06-loop-t-b9-cohort.txt', text='a\n', mtime=datetime(2026, 10, 14, 8))
        w(root, f'{P}/2026-10-06-loop-t-b9-final-routing.json', {'people': ['pp']}, mtime=datetime(2026, 10, 14, 13))
        w(root, f'{I}/2026-10-14-loop-t-b9-dispatch-dry.json', {'started': '2026-10-14T12:00:00Z',
          'ended': '2026-10-14T12:01:00Z', 'report': {}}, mtime=datetime(2026, 10, 14, 13))
        w(root, f'{I}/2026-10-14-loop-t-b9-dispatch.json', {'applied': True, 'started': '2026-10-14T14:00:00Z',
          'ended': '2026-10-14T14:10:00Z', 'report': {}}, mtime=datetime(2026, 10, 14, 15))
        enr = enrollments() + [{'person': 'pp', 'day': date(2026, 10, 14), 'lane': 'Email:sales',
                                'at': datetime.fromisoformat('2026-10-14T13:05:00+00:00').timestamp()}]
        # a file INSIDE a run dir (hooks state.json): judged by its run-dir entry, not its own mtime
        w(root, 'tools/research/runs/2026-10-14-loop-t-b4-hooks/state.json', {'people': {'a': {'status': 'stamped'}}},
          mtime=datetime(2026, 10, 14, 8))
        _git(root, 'init', '-q')
        _git(root, 'add', '-A')
        _git(root, 'commit', '-qm', 'runs', when=datetime(2026, 10, 14, 23, 0))
        res1, _ = quiet(bl.sync, **kw(root, FakeSheet({'Batches': {}}), enr))
        shutil.rmtree(clone)
        _git(root, 'clone', '-q', root, clone)
        for dp, _dn, fn in os.walk(clone):          # checkout time, like a Cursor VM
            for f in fn:
                os.utime(os.path.join(dp, f), (ts(NOW), ts(NOW)))
        res2, _ = quiet(bl.sync, **kw(clone, FakeSheet({'Batches': {}}), enr))
        check('every row identical on the clone', res2['values'], res1['values'])
        rows = by_batch(res1['values'])
        check('re-picked person credited to the batch whose dispatch was running (b8), not b9',
              (rows['loop-t-b8'][SENT], rows['loop-t-b9'][SENT]), (1, ''))
        check('Updated is the commit time, not the checkout time', rows['loop-t-b1'][H['Updated']], "'Oct 14 23:00")
        ended = datetime.fromisoformat('2026-10-14T13:10:00+00:00').timestamp()
        check("Updated is a report's own ended time when it has one (not the later commit)",
              rows['loop-t-b8'][H['Updated']], "'" + bl._updated(ended, NOW))
        # a file changed locally (a batch running here) still uses its mtime
        w(clone, f'{P}/2026-10-06-loop-t-b1-cohort.txt', text='a1\td1\td1\na2\td2\td2\nx\n', mtime=RECENT)
        res3, _ = quiet(bl.sync, **kw(clone, FakeSheet({'Batches': {}}), enr))
        check('an untracked/modified file uses its mtime', by_batch(res3['values'])['loop-t-b1'][H['Updated']],
              "'11:00")
    finally:
        shutil.rmtree(root, ignore_errors=True)
        shutil.rmtree(clone, ignore_errors=True)


def test_attribution_by_dispatch_window():
    print('attribution follows the applied dispatch window, then the latest start')
    e = [{'person': 'p', 'day': date(2026, 10, 14), 'lane': 'Email:sales', 'at': 180}]
    cnt, _ = bl.attribute(e, {'a': ({'p'}, 100, [(100, 200)]), 'b': ({'p'}, 150, [(5000, 6000)])})
    check('inside a\'s window -> a, though b started later', list(cnt), [('a', date(2026, 10, 14))])
    cnt, _ = bl.attribute(e, {'a': ({'p'}, 100, []), 'b': ({'p'}, 150, [])})
    check('no window holds it -> the latest start before it', list(cnt), [('b', date(2026, 10, 14))])


def test_dry_dispatch_note():
    print('a batch with only a dry dispatch report says the holds are dry')
    root = make_repo()
    try:
        w(root, 'tools/ingest/runs/2026-10-14-loop-t-b5-dispatch-dry.json',
          {'started': '2026-10-14T09:00:00Z', 'ended': '2026-10-14T09:01:00Z',
           'report': {'held_preflight': 6}}, mtime=datetime(2026, 10, 14, 10))
        res, _ = quiet(bl.sync, **kw(root, FakeSheet({'Batches': {}})))
        check('note', by_batch(res['values'])['loop-t-b5'][NOTE],
              'all sent; no dispatch report, sent counts from Attio')
    finally:
        shutil.rmtree(root, ignore_errors=True)


def test_future_day_kept():
    print("a send dated after this machine's today still gets its row")
    root = make_repo()
    try:
        more = enrollments() + [{'person': 'x7', 'day': date(2026, 10, 16), 'lane': 'Email:sales', 'at': 1}]
        res, _ = quiet(bl.sync, **kw(root, FakeSheet({'Batches': {}}), more))
        others = [(r[0], r[SENT]) for r in res['values'][1:] if r[1] == bl.OTHER]
        check('10-16 Other row present', ('2026-10-16', 1) in others, True)
    finally:
        shutil.rmtree(root, ignore_errors=True)


class RacingSheet(FakeSheet):
    """An `adjust` from another process lands while this sync reads Attio:
    right after the sync's first read of the Batches tab."""
    def __init__(self, *a, row=None, **k):
        super().__init__(*a, **k)
        self.row, self.reads = row, 0

    def get(self, a1):
        out = super().get(a1)
        if a1 == bl.TAB_RANGE:
            self.reads += 1
            if self.reads == 1 and self.row:
                n = max([r for (r, _c) in self.tabs['Batches']] + [1]) + 1
                FakeSheet.update(self, f'Batches!A{n}:{bl.LAST_COL}{n}', [self.row])
        return out


def test_adjustments_never_lost():
    print('adjustments: kept through a concurrent write, bad rows abort the sync')
    root = make_repo()
    try:
        row = [''] * len(bl.HEADER)
        row[0], row[1], row[2], row[3] = '2026-10-14', 'Adjustment', '-', '-'
        row[SENT], row[LI['Email:sales']], row[NOTE] = -2, -2, 'paused before sending'
        sheet = RacingSheet({'Batches': {(1, 1): 'Date sent'}}, row=row)
        res, _ = quiet(bl.sync, apply=True, **kw(root, sheet))
        adj = [r for r in sheet.get(bl.TAB_RANGE)[1:] if r[1] == bl.ADJUST]
        check('the row written mid-sync is still on the tab', [(r[0], r[LI['Email:sales']], r[NOTE]) for r in adj],
              [('2026-10-14', '-2', 'paused before sending')])
        res, _ = quiet(bl.sync, apply=True, **kw(root, sheet))
        check('...and is not doubled by the next sync',
              len([r for r in sheet.get(bl.TAB_RANGE)[1:] if r[1] == bl.ADJUST]), 1)

        def tab_with(r):
            return FakeSheet({'Batches': {(1, 1): 'Date sent', **{(2, c + 1): v for c, v in enumerate(r) if v != ''}}})
        ok = list(row)
        ok[1], ok[LI['Email:sales']], ok[SENT] = ' adjustment ', '(2)', ''
        sheet = tab_with(ok)
        res, _ = quiet(bl.sync, apply=True, **kw(root, sheet))
        check("' adjustment ' and '(2)' read as an Adjustment of -2", [dict(a['lanes']) for a in res['adjustments']],
              [{'Email:sales': -2}])
        ok[LI['Email:sales']] = '−2'
        res, _ = quiet(bl.sync, apply=True, **kw(root, tab_with(ok)))
        check('a typographic minus reads -2', [dict(a['lanes']) for a in res['adjustments']], [{'Email:sales': -2}])

        bad = list(row)
        bad[0] = 'Oct 14'          # a reformatted date column: no year
        sheet = tab_with(bad)
        n0 = len(sheet.updates)
        res, out = quiet(bl.sync, apply=True, **kw(root, sheet))
        check('unparseable Adjustment date: sync fails, writes nothing', (res['ok'], len(sheet.updates) - n0),
              (False, 0))
        check('...and says which row', 'row 2' in out and 'Oct 14' in out, True)
        bad = list(row)
        bad[LI['Email:sales']] = 'two'
        try:
            quiet(bl.sync, apply=True, strict=True, **kw(root, tab_with(bad)))
            check('unparseable lane value raises under strict', False, True)
        except bl.AdjustmentRowError:
            check('unparseable lane value raises under strict', True, True)

        class Forgetful(FakeSheet):   # the write "succeeds" but nothing sticks
            def update(self, a1, values):
                self.updates.append((a1, values))
        try:
            quiet(bl.adjust, date(2026, 10, 14), 'Email:sales', -1, 'x', apply=True,
                  **kw(root, Forgetful({'Batches': {}})))
            check('adjust raises when its row is not on the tab after the write', False, True)
        except SheetError:
            check('adjust raises when its row is not on the tab after the write', True, True)
    finally:
        shutil.rmtree(root, ignore_errors=True)


def test_verify_never_silently_ok():
    print('verify: unreadable sheet and missing recorded adjustments are mismatches')
    root = make_repo()
    try:
        class Broken(FakeSheet):
            def get(self, a1):
                raise SheetError('helper missing')
        mism, _ = quiet(bl.verify, ['2026-10-14'], **kw(root, Broken()))
        check('both tabs unread -> two unread mismatches', sorted((m['kind'], m['what']) for m in mism),
              [('unread', 'Batches'), ('unread', 'Oct 2026')])
        sheet = FakeSheet({'Batches': {}, 'Oct 2026': month_tab()})
        quiet(bl.setup, apply=True, months=['Oct 2026'], **kw(root, sheet))
        mism, _ = quiet(bl.verify, ['2026-10-14'], **kw(root, sheet))
        check('clean after setup', mism, [])
        w(root, 'tools/planner/runs/2026-10-14-writeback-adjust.json',
          {'day': '2026-10-14', 'adjustments': [{'lane': 'Email:content', 'n': -2, 'note': 'paused', 'at': 'x'}]})
        mism, _ = quiet(bl.verify, ['2026-10-14'], **kw(root, sheet))
        check('a recorded adjustment missing from the tab is flagged',
              [(m['kind'], m['lane']) for m in mism], [('adjust_missing', 'Email:content=-2')])
        n = max(r for (r, _c) in sheet.tabs['Batches']) + 1
        sheet.tabs['Batches'].update({(n, 1): 'Oct 14', (n, 2): 'Adjustment', (n, 15): -2})
        mism, _ = quiet(bl.verify, ['2026-10-14'], **kw(root, sheet))
        check('an unparseable Adjustment row is an unread mismatch, not a silent skip',
              [m['kind'] for m in mism if m['kind'] == 'unread'], ['unread'])
    finally:
        shutil.rmtree(root, ignore_errors=True)


def test_lane_rows_by_label():
    print('E cells found by lane label: moved LinkedIn block, Nov with email rows only')
    root = make_repo()
    try:
        g = month_tab()
        for r in (13, 12, 11, 10):                  # the LinkedIn block moves down two rows
            g[(r + 2, 1)] = g.pop((r, 1))
            for c in range(2, 64):
                if (r, c) in g:
                    g[(r + 2, c)] = g.pop((r, c))
        sheet = FakeSheet({'Batches': {}, 'Oct 2026': g})
        quiet(bl.setup, apply=True, months=['Oct 2026'], **kw(root, sheet))
        spans = {(int(m.group(2)), int(m.group(3))) for m in
                 (re.search(r"!([A-Z]+)(\d+):\1(\d+)$", a) for a, _ in sheet.updates if a.startswith("'Oct 2026'"))}
        check('formulas at email rows 3-6 and the moved LinkedIn rows 12-15', spans, {(3, 6), (12, 15)})
        check('LI Podcast E 10-14 = Attio via the moved row', sheet.value('Oct 2026', e_cell(14, 12)), 1)
        nov = {(1, 1): 'Approach', (3, 1): 'Podcast', (4, 1): 'Mentorship', (5, 1): 'Sales', (6, 1): 'Content',
               (7, 1): 'Total'}
        for d in range(1, 31):
            nov[(1, 2 + 2 * (d - 1))] = f'Nov {d}'
            nov[(2, 2 + 2 * (d - 1))], nov[(2, 3 + 2 * (d - 1))] = 'P', 'E'
        cells = bl.month_e_cells(FakeSheet({'Nov 2026': nov}), 'Nov 2026')
        check('Nov: only the four email lanes per day', len(cells), 30 * 4)
        dup = month_tab()
        dup[(11, 1)] = 'Podcast LinkedIn'           # two rows carry one lane
        cells, out = quiet(bl.month_e_cells, FakeSheet({'Oct 2026': dup}), 'Oct 2026')
        check('a lane on two rows is left out and said', ((date(2026, 10, 1), 'LinkedIn:podcast') in cells,
                                                         'carry the same lane' in out), (False, True))
    finally:
        shutil.rmtree(root, ignore_errors=True)


def test_seed_through():
    print('seeding stops at --seed-through: a later stale gap is printed, never kept')
    root = make_repo()
    try:
        e = {(14, 5): 5, (14, 3): 1, (14, 10): 1}
        sheet = FakeSheet({'Oct 2026': month_tab(e)})
        out, text = quiet(bl.setup, apply=True, months=['Oct 2026'], seed=True,
                          seed_through=date(2026, 10, 13), **kw(root, sheet))
        check('nothing seeded after the cutoff', out['seeds'], [])
        check('...and it says so', 'NOT seeded' in text and '2026-10-14' in text, True)
        check('E 10-14 Sales takes Attio', sheet.value('Oct 2026', e_cell(14, 5)), 2)
    finally:
        shutil.rmtree(root, ignore_errors=True)


# ------------------------------------------------- the Daily tab + data fixes

def find_report(accounts, people, started, ended, usd=0.0):
    """A finder report as tools/finder writes it: report.accounts lists what it covered."""
    return {'started': started, 'ended': ended, 'cost': {'people': sum(people), 'total_usd': usd},
            'report': {'accounts': [{'record_id': rid, 'domain': dom, 'people_found': n}
                                    for (rid, dom), n in zip(accounts, people)]}}


A1, A2, A3, A4 = ('A1', 'da1.com'), ('A2', 'da2.com'), ('A3', 'da3.com'), ('A4', 'da4.com')


def make_daily_repo():
    """Three batches with distinct accounts (A2 re-used by b2), mislabelled and
    duplicate finder reports, sends across two days, a stopped batch."""
    root = tempfile.mkdtemp(prefix='batch-log-daily-')
    P, F, I = 'tools/planner/runs', 'tools/finder/runs', 'tools/ingest/runs'

    def cohort(*accts):
        return ''.join(f'{rid}\t{dom}\t{dom}\n' for rid, dom in accts)
    # b1: A1, A2; picks p1 (A1), p2 + p3 (A2); sends 10-13 and 10-14 (cont.)
    w(root, f'{P}/2026-10-06-loop-d-b1-cohort.txt', text=cohort(A1, A2), mtime=datetime(2026, 10, 13, 9))
    w(root, f'{P}/2026-10-06-loop-d-b1-final-plan.json', {'picks': [
        {'record_id': 'p1', 'account_id': 'A1', 'email': 'p1@x.com'},
        {'record_id': 'p2', 'account_id': 'A2', 'email': 'p2@x.com'},
        {'record_id': 'p3', 'account_id': 'A2', 'email': ''}]}, mtime=datetime(2026, 10, 13, 10))
    w(root, f'{P}/2026-10-06-loop-d-b1-final-routing.json', {'people': ['p1', 'p2', 'p3']},
      mtime=datetime(2026, 10, 13, 10))
    w(root, f'{F}/2026-10-13-loop-d-b1-find-da2-com.json',
      find_report([A2], [4], '2026-10-13T09:10:00Z', '2026-10-13T09:12:00Z', 0.25), mtime=datetime(2026, 10, 13, 9))
    # b2: A2 (re-used), A3; pick p4 (A3); sends 10-14
    w(root, f'{P}/2026-10-06-loop-d-b2-cohort.txt', text=cohort(A2, A3), mtime=datetime(2026, 10, 14, 9))
    w(root, f'{P}/2026-10-06-loop-d-b2-final-plan.json', {'picks': [
        {'record_id': 'p4', 'account_id': 'A3', 'email': 'p4@x.com'}]}, mtime=datetime(2026, 10, 14, 10))
    w(root, f'{P}/2026-10-06-loop-d-b2-final-routing.json', {'people': ['p4']}, mtime=datetime(2026, 10, 14, 10))
    # filed under b2's label but A1 is b1's account (the 10-09 mislabel)
    w(root, f'{F}/2026-10-13-loop-d-b2-find-da1-com.json',
      find_report([A1], [5], '2026-10-13T09:10:00Z', '2026-10-13T09:11:00Z', 0.3), mtime=datetime(2026, 10, 13, 9))
    # A3 searched twice: the one that ENDED last wins (it started first)
    w(root, f'{F}/2026-10-14-loop-d-b2-find-da3-com.json',
      find_report([A3], [6], '2026-10-14T09:00:00Z', '2026-10-14T09:05:00Z', 0.2), mtime=datetime(2026, 10, 14, 9))
    w(root, f'{F}/2026-10-14-loop-d-b2-find-da3-com-x.json',
      find_report([A3], [1], '2026-10-14T09:01:00Z', '2026-10-14T09:03:00Z', 0.1), mtime=datetime(2026, 10, 14, 9))
    # c1b reruns and -contact-2 retries cost money too
    for n, usd in (('c1', 0.05), ('c1b', 0.07), ('c2', 0.0)):
        w(root, f'{F}/2026-10-14-loop-d-b2-{n}-contact.json', {'cost': {'total_usd': usd}},
          mtime=datetime(2026, 10, 14, 9))
    w(root, f'{F}/2026-10-14-loop-d-b2-c2-contact-2.json', {'cost': {'total_usd': 0.01}},
      mtime=datetime(2026, 10, 14, 9))
    # a research run (no batch label) re-searched A1 later: never a batch's search
    w(root, f'{F}/2026-10-14-research-x-find-da1-com.json',
      find_report([A1], [50], '2026-10-14T12:00:00Z', '2026-10-14T12:01:00Z', 1.0), mtime=datetime(2026, 10, 14, 12))
    # b3: Cursor, A4, stopped (nothing sent, files > 24 h old)
    w(root, f'{P}/2026-10-06-cursor-d-b3-cohort.txt', text=cohort(A4), mtime=datetime(2026, 10, 14, 10))
    w(root, 'context/history/batch-index.jsonl', text=json.dumps(
        {'batch': 'loop-d-b1', 'run_date': '2026-10-13',
         'spend_usd': {'finder': None, 'contact': 0.5, 'total': 0.5}}) + '\n')
    return root


def daily_enrollments():
    return [
        {'person': 'x', 'day': date(2026, 10, 12), 'lane': 'Email:sales', 'at': at(2026, 10, 12, 11)},
        {'person': 'p1', 'day': date(2026, 10, 13), 'lane': 'Email:sales', 'at': at(2026, 10, 13, 11)},
        {'person': 'p2', 'day': date(2026, 10, 14), 'lane': 'Email:podcast', 'at': at(2026, 10, 14, 11)},
        {'person': 'p3', 'day': date(2026, 10, 14), 'lane': 'LinkedIn:sales', 'at': at(2026, 10, 14, 11)},
        {'person': 'p4', 'day': date(2026, 10, 14), 'lane': 'Email:content', 'at': at(2026, 10, 14, 11)},
    ]


# attio_conversations rows ({person_id, date, icp}), as daily_review reads them for the north star
CONVERSATIONS = [
    {'person_id': 'pa', 'date': '2026-10-13', 'icp': 'In ICP'},
    {'person_id': 'pa', 'date': '2026-10-14', 'icp': 'In ICP'},         # same person (enrollment + person): once
    {'person_id': 'pb', 'date': '2026-10-14', 'icp': None},             # account not classified yet: counts
    {'person_id': 'pc', 'date': '2026-10-14', 'icp': 'Out - not PM'},   # out of ICP: never
    {'person_id': 'pd', 'date': '2026-09-08', 'icp': 'In ICP'},         # before the Daily tab: on its first day
    {'person_id': 'pe', 'date': '2026-08-20', 'icp': 'In ICP'},         # before count_from: never
    {'person_id': 'pf', 'date': None, 'icp': 'In ICP'},                 # undated: never
    {'person_id': 'pg', 'date': '2026-10-16', 'icp': 'Borderline'},     # bad ICP (and after today)
]


def daily(sheet):
    """The Daily tab read back: {iso day: {header: formatted cell}}."""
    rows = sheet.get(f'{bl.DAILY_TAB}!A1:M400')
    head = rows[0]
    return head, {r[0]: dict(zip(head, list(r) + [''] * (len(head) - len(r)))) for r in rows[1:]}


def test_people_found_by_membership():
    print('People found: reports matched to cohorts by account, one per account (newest), no label trust')
    root = make_daily_repo()
    try:
        res, _ = quiet(bl.sync, **kw(root, FakeSheet({'Batches': {}}), daily_enrollments()))
        rows = by_batch(res['values'])
        PF = bl.HEADER.index('People found')
        check('b1 = its own A2 report (4) + the A1 report filed under b2 (5)', rows['loop-d-b1'][PF], 9)
        check('b2 = A3 only, the report that ended last (6, not 1); A2 was searched for b1',
              rows['loop-d-b2'][PF], 6)
        check('a research run under no batch label is ignored (A1 stays 5, not 50)', rows['loop-d-b1'][PF], 9)
        # b4's only labelled report covers b2's account and nobody searched b4's own A5:
        # blank, never the label sum (that would count those 2 people twice)
        w(root, 'tools/planner/runs/2026-10-06-loop-d-b4-cohort.txt', text='A5\tda5.com\tda5.com\n',
          mtime=datetime(2026, 10, 14, 11))
        w(root, 'tools/finder/runs/2026-10-14-loop-d-b4-find-da3-com.json',
          find_report([A3], [2], '2026-10-14T08:00:00Z', '2026-10-14T08:01:00Z', 0.1),
          mtime=datetime(2026, 10, 14, 11))
        res, _ = quiet(bl.sync, **kw(root, FakeSheet({'Batches': {}}), daily_enrollments()))
        rows = by_batch(res['values'])
        check('a batch whose reports all covered other cohorts is blank, not the label sum',
              rows['loop-d-b4'][PF], '')
        check('the other cohort keeps its newest report (b2 still 6)', rows['loop-d-b2'][PF], 6)
        old = make_repo()
        try:
            res, _ = quiet(bl.sync, **kw(old, FakeSheet({'Batches': {}})))
            check('a report that lists no accounts keeps the label sum (b2 = 7)',
                  by_batch(res['values'])['loop-t-b2'][PF], 7)
        finally:
            shutil.rmtree(old, ignore_errors=True)
    finally:
        shutil.rmtree(root, ignore_errors=True)


def test_not_sent_and_spend_fixes():
    print('Not sent counts the (cont.) days; spend adds missing finder cost and c1b/-2 contact files')
    root = make_daily_repo()
    try:
        res, _ = quiet(bl.sync, **kw(root, FakeSheet({'Batches': {}}), daily_enrollments()))
        rows = by_batch(res['values'])
        NS, SP = bl.HEADER.index('Not sent'), bl.HEADER.index('Spend $')
        check('b1: 3 picks, 1 sent day one + 2 on (cont.) -> Not sent 0', rows['loop-d-b1'][NS], 0)
        check('...and the note agrees', rows['loop-d-b1'][NOTE].startswith('all sent'), True)
        check('(cont.) row has no Not sent', rows['loop-d-b1 (cont.)'][NS], '')
        check('index total with finder null + find reports = 0.5 + 0.25', rows['loop-d-b1'][SP], 0.75)
        check('no index row: finds 0.6 + contacts c1 + c1b + c2-contact-2 0.13', rows['loop-d-b2'][SP], 0.73)
        check('legend: no "later sweeps" promise', any('later sweeps' in x[0] for x in bl.LEGEND), False)
        check('legend: Bench line', next(x[0] for x in bl.LEGEND if x[0].startswith('Bench')),
              'Bench = target-role people found at these accounts but not picked this time (one per level per '
              'account per 21-day cycle). No second pass over used accounts exists yet.')
    finally:
        shutil.rmtree(root, ignore_errors=True)


def test_daily_tab():
    print('Daily tab: one row per day, every column by header name, Synced cell')
    root = make_daily_repo()
    try:
        adj = {(1, 1): 'Date sent', (1, 2): 'Batch', (1, bl.HEADER.index('Note') + 1): 'Note',
               **{(1, i + 1): h for i, h in enumerate(bl.HEADER)},
               (2, 1): date(2026, 10, 14), (2, 2): 'Adjustment', (2, LI['Email:content'] + 1): -1,
               (2, NOTE + 1): 'paused'}
        sheet = FakeSheet({'Batches': adj, 'Oct 2026': month_tab()})
        res, out = quiet(bl.sync, apply=True, conversations=CONVERSATIONS,
                         **kw(root, sheet, daily_enrollments()))
        check('sync ok', res['ok'], True)
        check('Daily created right after Batches', list(sheet.tabs)[:3], ['Batches', 'Daily', 'Oct 2026'])
        head, d = daily(sheet)
        check('exact header names (Contract 2)', head, [
            'Date', 'People contacted', 'Emails sent', 'Accounts used', 'Accounts selected', 'People found',
            'Contacted at searched accounts', 'Accounts reached to date', 'In-ICP accounts',
            'Accounts never picked', 'Never picked 51-250', 'Never picked 11-50', 'New conversations'])
        check('one row per day 10-01..10-15, real dates', list(d), [f'2026-10-{i:02d}' for i in range(1, 16)])
        check('the date cells are dates, not text', isinstance(sheet.tabs['Daily'][(2, 1)], date), True)
        col = {h: [d[k][h] for k in ('2026-10-12', '2026-10-13', '2026-10-14', '2026-10-15')] for h in head}
        check('People contacted = every row incl. Other and Adjustment (10-14: 2 + 1 - 1)', col['People contacted'],
              ['1', '1', '2', '0'])
        check('Emails sent: email lanes only (LinkedIn p3 out, Adjustment -1 in)', col['Emails sent'],
              ['1', '1', '1', '0'])
        check('Accounts used: first use only (A2 re-used by b2 not counted; stopped b3 counts)',
              col['Accounts used'], ['0', '2', '2', '0'])
        check('Accounts selected on the first send day', col['Accounts selected'], ['0', '2', '2', '0'])
        check('People found on the first send day', col['People found'], ['0', '9', '6', '0'])
        check('Contacted at searched accounts: batch sends only, (cont.) days included',
              col['Contacted at searched accounts'], ['0', '1', '3', '0'])
        check('Accounts reached to date: cumulative distinct accounts (A1; then A2 twice + A3)',
              col['Accounts reached to date'], ['0', '1', '3', '3'])
        check('no pool json: In-ICP / never picked blank', {d[k][h] for k in d for h in head[8:12]}, {''})
        check('New conversations: first positive day per person, in-ICP or unclassified', col['New conversations'],
              ['0', '1', '1', '0'])
        check('a September conversation is counted on the first day (10-01)', d['2026-10-01']['New conversations'], '1')
        check('the column sums to the north star (3)', sum(int(d[k]['New conversations']) for k in d), 3)
        check('People contacted equals the month-tab E total of the day (SUMIFS over Batches)',
              int(col['People contacted'][2]),
              sum(bl.tab_totals(sheet.get(bl.TAB_RANGE), adjustments=True)[date(2026, 10, 14)].values()))
        check('Synced cell', (sheet.value('Daily', 'O1'), sheet.value('Daily', 'O2')),
              ('Synced', bl.synced_text(NOW)))
        check("Synced text looks like '15 Oct 2026, 12:00'", bl.synced_text(NOW), '15 Oct 2026, 12:00')
        dw = [a for a, _ in sheet.updates if a.startswith('Daily!')]
        check('one Daily update + one Synced update', dw, ['Daily!A1:M16', 'Daily!O1:O2'])
        check('no email or name reaches the planner sheet',
              any('@' in str(v) or v == 'Ann' for v in sheet.tabs['Daily'].values()), False)

        # pool json files: carried forward, and backfilled by identity before the first one
        P = 'tools/planner/runs'
        w(root, f'{P}/2026-10-14-loop-d-pool.json', {'at': '2026-10-14T12:00:00Z', 'label': 'loop-d', 'in_icp': 100,
          'never_picked': 50, 'never_picked_by_band': {'51-250': 30, '11-50': 20}},
          mtime=datetime(2026, 10, 14, 9, 30))           # after b2 started (A3), before b3 (A4)
        w(root, f'{P}/2026-10-15-loop-d2-pool.json', {'at': '2026-10-15T09:00:00Z', 'label': 'loop-d2', 'in_icp': 99,
          'never_picked': 47, 'never_picked_by_band': {'51-250': 28, '11-50': 19}}, mtime=datetime(2026, 10, 15, 9))
        w(root, f'{P}/2026-10-15-broken-pool.json', text='{not json')
        quiet(bl.sync, apply=True, conversations=CONVERSATIONS, **kw(root, sheet, daily_enrollments()))
        _, d = daily(sheet)

        def pool(k):
            return [d[k][h] for h in ('In-ICP accounts', 'Accounts never picked', 'Never picked 51-250',
                                      'Never picked 11-50')]
        check('10-15: the newest pool json', pool('2026-10-15'), ['99', '47', '28', '19'])
        check('10-14: that day\'s pool json', pool('2026-10-14'), ['100', '50', '30', '20'])
        check('10-13: first In-ICP carried back; never = 50 + A3 (b2 started before the file); bands blank',
              pool('2026-10-13'), ['100', '51', '', ''])
        check('10-12: + A1, A2 first used 10-13', pool('2026-10-12'), ['100', '53', '', ''])
        check('10-01 same as 10-12', pool('2026-10-01'), pool('2026-10-12'))

        # Attio does not read: blank column, the sync still succeeds
        class Down:
            def query(self, *a, **k):
                raise RuntimeError('AttioError POST https://api.attio.com/v2 -> 429 for x@y.com')
        res, out = quiet(bl.sync, apply=True, attio=Down(), **kw(root, sheet, daily_enrollments()))
        _, d = daily(sheet)
        check('Attio down: ok, New conversations blank, said', (res['ok'], {d[k]['New conversations'] for k in d},
              'New conversations left blank' in out), (True, {''}, True))
        check('...and the error line carries no email or URL', ('@' in out, 'https://' in out), (False, False))
        res, out = quiet(bl.sync, conversations=CONVERSATIONS, **kw(root, FakeSheet({'Batches': {}}),
                                                                    daily_enrollments()))
        check('dry run prints the Daily totals and writes nothing',
              ('New conversations 3' in out and 'would create the Daily tab' in out, res['daily']['range']),
              (True, 'Daily!A1:M16'))
        check('...and says the September one sits on 10-01',
              '1 conversation(s) before 10-01 counted on 10-01' in out, True)
    finally:
        shutil.rmtree(root, ignore_errors=True)


def test_daily_never_breaks_batches():
    print('Daily: a tab that cannot be created is said, the Batches write still stands')
    root = make_daily_repo()
    try:
        sheet = FakeSheet({'Batches': {}}, can_add=False)
        res, out = quiet(bl.sync, apply=True, strict=True, conversations=CONVERSATIONS,
                         **kw(root, sheet, daily_enrollments()))
        check('ok, Batches written, Daily not', (res['ok'], 'Daily' in sheet.tabs,
                                                 any(a.startswith('Batches!A1') for a, _ in sheet.updates)),
              (True, False, True))
        check('...and it says so', 'Daily not written' in out, True)
        res, _ = quiet(bl.sync, apply=True, **kw(root, FakeSheet({'Batches': {}}), daily_enrollments()))
        check('injected enrollments and no Attio: New conversations blank, no real read',
              res['daily']['conversations_error'], 'no Attio client')
    finally:
        shutil.rmtree(root, ignore_errors=True)


def test_conversations_match_north_star():
    print("New conversations: the north star's own Attio read and rule, a date floor, the watchlist's count_from")
    from tools.planner import daily_review as dr
    from tools.planner.accounts import COMPANIES, ENROLLMENTS, PEOPLE
    today = date(2026, 10, 15)
    days = bl.conversation_days(CONVERSATIONS, today, '2026-09-01')
    check('per day: 09-08, 10-13, 10-14 (pa once, on 10-13)', dict(days),
          {date(2026, 9, 8): 1, date(2026, 10, 13): 1, date(2026, 10, 14): 1})
    # parity with north_star itself over many shapes: dates, ICP values, repeats, today
    icps = ['In ICP', None, '', 'Out - not PM', 'Unreachable', 'Borderline', 'Pending']
    rows = [{'person_id': f'p{i % 23}', 'icp': icps[i % len(icps)],
             'date': None if i % 11 == 0 else (date(2026, 8, 25) + timedelta(days=(i * 7) % 60)).isoformat()}
            for i in range(200)]
    for t in (date(2026, 9, 1), date(2026, 9, 20), date(2026, 10, 15), date(2026, 10, 30)):
        for since in ('2026-09-01', '2026-09-10'):
            ns = dr.north_star(rows, [], t, {'count_from': since})
            got = bl.conversation_days(rows, t, since)
            check(f'sum of days = north star to-date ({t}, from {since})', sum(got.values()), ns['to_date'])
    week = sum(n for d, n in bl.conversation_days(rows, today).items() if d > today - timedelta(days=7))
    check('the last 7 days = north star new_7d', week, dr.north_star(rows, [], today, {})['new_7d'])

    root = tempfile.mkdtemp()
    try:
        check('no watchlist: count_from 09-01', bl.count_from(root), '2026-09-01')
        w(root, bl.WATCHLIST_PATH, {'north_star': {'count_from': '2026-09-10'}})
        check("the watchlist's count_from", bl.count_from(root), '2026-09-10')
        _, why = bl.read_conversations(None, today, root)
        check('no Attio client: blank', why, 'no Attio client')
        got, _ = bl.read_conversations(None, today, root, CONVERSATIONS)
        check('a later count_from drops the 09-08 one', sum(got.values()), 2)
    finally:
        shutil.rmtree(root, ignore_errors=True)
    real = json.load(open(os.path.join(bl.REPO, bl.WATCHLIST_PATH)))['north_star']['count_from']
    check("the repo's watchlist is read (the north star's own key)", bl.count_from(bl.REPO), real)

    def rec(rid, **vals):
        out = {}
        for k, v in vals.items():
            if k in ('person', 'company'):
                out[k] = [{'target_record_id': v}]
            elif k in ('interest_status', 'outcome', 'contact_status', 'icp_status'):
                out[k] = [{'option': {'title': v}}]
            else:
                out[k] = [{'value': v}]
        return {'id': {'record_id': rid}, 'values': out}

    class FakeAttio:
        """Ignores every filter (returns all records of the object) and records it."""
        def __init__(self):
            self.calls = []
            self.data = {ENROLLMENTS: [rec('e1', person='pa', company='ca', interest_status='Interested',
                                           replied_date='2026-10-13'),
                                       rec('e2', person='pb', company='cb', outcome='Replied - positive',
                                           ended_date='2026-10-14')],
                         PEOPLE: [rec('pa', company='ca', contact_status='Replied - positive',
                                      last_replied='2026-10-14')],
                         COMPANIES: [rec('ca', icp_status='In ICP'), rec('cb', icp_status='Out - not PM')]}

        def query(self, obj, filter=None, limit=500):
            self.calls.append((obj, filter))
            return list(self.data[obj])

        def by_ids(self, obj, ids):
            self.calls.append((obj, ('by_ids', sorted(ids))))
            return {r['id']['record_id']: r for r in self.data[obj] if r['id']['record_id'] in ids}

    a, b = FakeAttio(), FakeAttio()
    check("the same rows as daily_review's own read", bl.attio_conversations(a, '2026-09-01'),
          dr.attio_conversations(b))
    floor_e = {'$or': [{'replied_date': {'$gte': '2026-09-01'}}, {'ended_date': {'$gte': '2026-09-01'}}]}
    floor_p = {'last_replied': {'$gte': '2026-09-01'}}
    check("daily_review's filters, each with its date floor; companies unfloored",
          a.calls, [(ENROLLMENTS, {'$and': [b.calls[0][1], floor_e]}), (PEOPLE, {'$and': [b.calls[1][1], floor_p]}),
                    b.calls[2]])


def test_fixed_zone():
    print('Updated prints in Europe/London on every machine')
    if REAL_TZ is None:
        check('zoneinfo available', True, True)
        return
    bl.TZ = REAL_TZ
    try:
        t = datetime.fromisoformat('2026-10-14T17:20:00+00:00').timestamp()
        now = datetime.fromisoformat('2026-10-15T09:00:00+00:00')
        check("17:20Z on 10-14 is 'Oct 14 18:20' (BST)", bl._updated(t, now), 'Oct 14 18:20')
        check('23:30Z on 10-14 is 10-15 in London', bl._local(t + 6 * 3600 + 600).date(), date(2026, 10, 15))
        check("Synced prints London time", bl.synced_text(now), '15 Oct 2026, 10:00')
    finally:
        bl.TZ = None


# ------------------------------------------------ stages (build spec 2026-10-15)

PD, TD = '2026-10-06', '2026-10-15'


def stage_row(root, name, now=NOW, enr=(), sheet=None):
    """(Status, Progress) of one batch from a dry sync; Progress without the text mark."""
    res, _ = quiet(bl.sync, root=root, client=sheet or FakeSheet({'Batches': {}}), now=now, enrollments=list(enr))
    row = by_batch(res['values'])[name]
    return row[H['Status']], str(row[H['Progress']]).lstrip("'")


def sends(people, when):
    return [{'person': p, 'day': when.date(), 'lane': 'Email:sales', 'at': ts(when)} for p in people]


def test_claude_code_lifecycle():
    print('Claude Code batch: every stage 1 -> 8 from its files, Stalled after 3 h (never while in review)')
    root = tempfile.mkdtemp(prefix='batch-log-cc-')
    P, F, I, R = 'tools/planner/runs', 'tools/finder/runs', 'tools/ingest/runs', 'tools/research/runs'
    L, B = 'loop-z', 'loop-z-b1'
    t = [datetime(2026, 10, 15, 9, 0) + timedelta(minutes=5 * i) for i in range(20)]
    try:
        w(root, f'{P}/{PD}-{L}-candidates.json', {'refill_accounts': [], 'batches': [B], 'started': z(t[0])},
          mtime=t[0])
        check('1 pick started, no cohort: Picking accounts', stage_row(root, B), ('Picking accounts', ''))
        w(root, f'{P}/{PD}-{B}-cohort.txt', text='A1\tda1.com\tda1.com\nA2\tda2.com\tda2.com\nA3\tda3.com\tda3.com\n',
          mtime=t[1])
        check('2 cohort, nothing searched yet', stage_row(root, B), ('Finding people', '0 of 3 accounts'))
        w(root, f'{P}/{PD}-{L}-find-find.log', text=f'{B} da1.com exit 0\n', mtime=t[2])
        check('2 one exit line in the round find log', stage_row(root, B), ('Finding people', '1 of 3 accounts'))
        w(root, f'{F}/{TD}-{B}-find-da2-com.json', find_report([('A2', 'da2.com')], [3], z(t[2]), z(t[3])), mtime=t[3])
        check('2 a finder report covers the next', stage_row(root, B), ('Finding people', '2 of 3 accounts'))
        w(root, f'{P}/{PD}-{L}-find-find.log', text=f'{B} da1.com exit 0\n{B} da3.com exit 1\n', mtime=t[4])
        check('3 every account done (a failed search counts): Saving to CRM', stage_row(root, B),
              ('Saving to CRM', ''))
        w(root, f'{F}/{TD}-{L}-people.csv', text='x\n', mtime=t[5])
        w(root, f'{I}/{TD}-{L}-bank.json', {'applied': False, 'started': z(t[5]), 'ended': z(t[5])}, mtime=t[5])
        check('3 a dry bank is not the bank', stage_row(root, B)[0], 'Saving to CRM')
        w(root, f'{I}/{TD}-{L}-bank.json', {'applied': True, 'started': z(t[5]), 'ended': z(t[6])}, mtime=t[6])
        check('4 the round bank ended, no email round yet', stage_row(root, B), ('Finding emails & research', ''))
        w(root, f'{P}/{PD}-{B}-f1-contact.json', [], mtime=t[7])
        check('4 contact started: round 1', stage_row(root, B), ('Finding emails & research', 'email round 1 of 6'))
        w(root, f'{F}/{TD}-{B}-c1-contact.json', {'cost': {'total_usd': 0.1}}, mtime=t[8])
        check('4 round 1 ended, round 2 not started', stage_row(root, B)[1], 'email round 1 of 6')
        w(root, f'{P}/{PD}-{B}-c2-input.json', [], mtime=t[8])
        check("4 round 2's input file: the round-start sync already says round 2", stage_row(root, B),
              ('Finding emails & research', 'email round 2 of 6'))
        w(root, f'{F}/{TD}-{B}-c2-contact-finds.jsonl', text='{}\n', mtime=t[8])
        check('4 round 2 running (its finds log)', stage_row(root, B),
              ('Finding emails & research', 'email round 2 of 6'))
        later = t[8] + timedelta(hours=3, minutes=1)
        check('Stalled: no new evidence for 3 h', stage_row(root, B, now=later),
              ('Stalled', f'at Finding emails since {bl._stamp(ts(t[8]))}'))
        check('...not yet at 2 h 59', stage_row(root, B, now=t[8] + timedelta(hours=2, minutes=59))[0],
              'Finding emails & research')
        w(root, f'{P}/{PD}-{B}-final-plan.json',
          {'picks': [{'record_id': f'p{i}', 'email': 'x@y.z'} for i in range(4)]}, mtime=t[9])
        w(root, f'{P}/{PD}-{B}-final-routing.json', {'people': ['p0', 'p1', 'p2', 'p3']}, mtime=t[9])
        check('5 final plan frozen, no hooks yet', stage_row(root, B), ('Writing emails', ''))
        w(root, f'{R}/{TD}-{B}-hooks/state.json', {'started': z(t[10]), 'people': {
            'a': {'status': 'stamped'}, 'b': {'status': 'stopped'}, 'c': {'status': 'tiered'}}}, mtime=t[10])
        os.utime(os.path.join(root, f'{R}/{TD}-{B}-hooks'), (ts(t[10]), ts(t[10])))   # the dir is evidence too
        check('5 hooks: done people of the hooks state (template picks are not in it), not of picks',
              stage_row(root, B), ('Writing emails', '2 of 3 written'))
        w(root, f'{I}/{TD}-{B}-review.json', {'applied': True, 'started': z(t[11]), 'ended': z(t[11]),
          'report': {'review': {'rendered': 3}}}, mtime=t[11])
        check('6 rendered in Attio review', stage_row(root, B), ('Waiting for you', '3 drafts'))
        w(root, f'{I}/{TD}-{B}-linkedin-queued.json', {'batch': B, 'at': z(t[12]), 'queued': 1}, mtime=t[12])
        check('6 the LinkedIn queue marker is not an approval', stage_row(root, B)[0], 'Waiting for you')
        check('6 never Stalled: waiting on Luka', stage_row(root, B, now=t[12] + timedelta(hours=9))[0],
              'Waiting for you')
        w(root, f'{I}/{TD}-{B}-dispatch-dry-check.json', {'applied': False, 'started': z(t[13]), 'ended': z(t[13])},
          mtime=t[13])
        check('6 a supervisor dry check is not a dispatch', stage_row(root, B)[0], 'Waiting for you')
        w(root, f'{I}/{TD}-{B}-approved.json', {'batch': B, 'at': z(t[14]), 'approved': 0, 'of': 0}, mtime=t[14])
        check('6 an approved marker that approved 0 is not Sending (and never stalls)',
              stage_row(root, B, now=t[14] + timedelta(hours=5))[0], 'Waiting for you')
        w(root, f'{I}/{TD}-{B}-approved.json', {'batch': B, 'at': z(t[14]), 'approved': 3, 'of': 3}, mtime=t[14])
        check('7 approved marker: Sending, of the routing size', stage_row(root, B), ('Sending', '0 of 4 sent'))
        w(root, f'{I}/{TD}-{B}-dispatch-dry.json', {'applied': False, 'started': z(t[15]), 'ended': z(t[15])},
          mtime=t[15])
        enr = sends(['p0'], t[16])
        check('7 sends so far', stage_row(root, B, enr=enr), ('Sending', '1 of 4 sent'))
        res, _ = quiet(bl.sync, root=root, client=FakeSheet({'Batches': {}}), now=NOW, enrollments=enr)
        row = by_batch(res['values'])[B]
        check('7 a Sending row has its date and lanes, no Not sent yet', (row[0], row[SENT], row[H['Not sent']]),
              (TD, 1, ''))
        check('7 Stalled when the dispatch never finishes', stage_row(root, B, now=t[16] + timedelta(hours=4), enr=enr),
              ('Stalled', f'at Sending since {bl._stamp(ts(t[16]))}'))
        w(root, f'{I}/{TD}-{B}-dispatch.json', {'applied': True, 'started': z(t[15]), 'ended': z(t[17]),
          'balanced': True, 'report': {}}, mtime=t[17])
        enr = sends(['p0', 'p1'], t[16])
        check('8 the applied dispatch ended: Sent, of picks', stage_row(root, B, enr=enr), ('Sent', '2 of 4 sent'))
        check('8 Sent never stalls', stage_row(root, B, now=t[17] + timedelta(days=2), enr=enr)[0], 'Sent')
    finally:
        shutil.rmtree(root, ignore_errors=True)


def test_email1_progress_combines_with_hooks():
    print('Writing emails: email1 (sales) and hooks (podcast/advice/LinkedIn) run in parallel, one combined '
          'written/total (ORC-CC, F12)')
    root = tempfile.mkdtemp(prefix='batch-log-email1-')
    P, R = 'tools/planner/runs', 'tools/research/runs'
    B = 'loop-z2-b1'
    t0 = datetime(2026, 10, 15, 9, 0)
    try:
        w(root, f'{P}/{PD}-{B}-cohort.txt', text='A1\tda1.com\tda1.com\n', mtime=t0)
        w(root, f'{P}/{PD}-{B}-final-plan.json',
          {'picks': [{'record_id': f'p{i}', 'email': 'x@y.z'} for i in range(4)]}, mtime=t0)
        w(root, f'{P}/{PD}-{B}-final-routing.json', {'people': ['p0', 'p1', 'p2', 'p3']}, mtime=t0)
        check('frozen, nothing written yet', stage_row(root, B), ('Writing emails', ''))
        w(root, f'{R}/{TD}-{B}-email1/state.json', {'batch': B, 'people': {
            'p0': {'status': 'verified'}, 'p1': {'status': 'written'}, 'p2': {'status': 'prompted'}}}, mtime=t0)
        os.utime(os.path.join(root, f'{R}/{TD}-{B}-email1'), (ts(t0), ts(t0)))
        check('email1 alone: only verified (and stopped) count as done; written still awaits the '
              'verifier, prompted does not (3 total)',
              stage_row(root, B), ('Writing emails', '1 of 3 written'))
        w(root, f'{R}/{TD}-{B}-hooks/state.json', {'people': {
            'a': {'status': 'stamped'}, 'b': {'status': 'tiered'}}}, mtime=t0)
        os.utime(os.path.join(root, f'{R}/{TD}-{B}-hooks'), (ts(t0), ts(t0)))
        check('email1 and hooks combine into one written/total, never two progress lines',
              stage_row(root, B), ('Writing emails', '2 of 5 written'))
    finally:
        shutil.rmtree(root, ignore_errors=True)


def test_find_txt_repicked_accounts_count_as_done():
    print('Finding people: an account absent from find.txt (a re-pick reusing the bank, never searched '
          'again) counts as done too, instead of waiting forever for a report that will never come')
    root = tempfile.mkdtemp(prefix='batch-log-findtxt-')
    P = 'tools/planner/runs'
    L, B = 'loop-ft', 'loop-ft-b1'
    t0 = datetime(2026, 10, 15, 9, 0)
    try:
        w(root, f'{P}/{PD}-{B}-cohort.txt', text='A1\tda1.com\tda1.com\nA2\tda2.com\tda2.com\n', mtime=t0)
        check('cohort only, no find.txt for this round seen yet: the old coverage-only rule',
              stage_row(root, B), ('Finding people', '0 of 2 accounts'))
        # this pick's find.txt names only da1.com: da2.com was a re-pick (bank reused, never searched again)
        w(root, f'{P}/{PD}-{L}-find.txt', text=f'{B} da1.com\n', mtime=t0)
        check('find.txt names only da1.com: da2.com (absent, re-picked) counts as done too',
              stage_row(root, B), ('Finding people', '1 of 2 accounts'))
        w(root, f'{P}/{PD}-{L}-find-find.log', text=f'{B} da1.com exit 0\n', mtime=t0)
        check('da1.com is also searched now (its exit line): both accounts done, the batch moves on '
              '(before this fix da2.com would never count, so this batch stayed stuck forever)',
              stage_row(root, B), ('Saving to CRM', ''))
    finally:
        shutil.rmtree(root, ignore_errors=True)


def test_find_txt_empty_for_a_fully_repicked_batch():
    print('Finding people: a batch whose round has a find.txt naming no one (every account was re-picked) '
          'is fully done, never stuck at 0 of N forever')
    root = tempfile.mkdtemp(prefix='batch-log-findtxt2-')
    P = 'tools/planner/runs'
    L, B = 'loop-fz', 'loop-fz-b2'
    t0 = datetime(2026, 10, 15, 9, 0)
    try:
        w(root, f'{P}/{PD}-{B}-cohort.txt', text='A1\tda1.com\tda1.com\n', mtime=t0)
        w(root, f'{P}/{PD}-{L}-find.txt', text='', mtime=t0)  # this round's find.txt exists, names no one
        check('find.txt exists for this round but names no one: the only account is a re-pick, already '
              'done, and the batch moves on instead of sitting at "Finding people 0 of 1" forever',
              stage_row(root, B), ('Saving to CRM', ''))
    finally:
        shutil.rmtree(root, ignore_errors=True)


def test_cursor_lifecycle():
    print('Cursor batch: the state files win over the files; Failed from a stage, a dispatch, a prepare')
    root = tempfile.mkdtemp(prefix='batch-log-cu-')
    P, F, I = 'tools/planner/runs', 'tools/finder/runs', 'tools/ingest/runs'
    L, B = 'cursor-y', 'cursor-y-b1'
    RS, ST, PP = f'{P}/{PD}-{L}-round-state.json', f'{P}/{PD}-{B}-cursor-state.json', f'{P}/{PD}-{L}-round-prepare.json'
    t = [datetime(2026, 10, 15, 9, 0) + timedelta(minutes=5 * i) for i in range(20)]
    rs = {'label': L, 'batches': ['b1'], 'max_rounds': 6, 'prepare_path': PP, 'dispatch': {}, 'approval': None}
    st = {'B': B, 'max_rounds': 6, 'stages': {}, 'current': None, 'next': 'prepare',
          'contact': {'by_round': [], 'rounds_attempted': 0}, 'created': z(t[0]), 'updated': z(t[0])}

    def state(when, **kw):
        st.update(kw)
        st['updated'] = z(when)
        w(root, ST, st, mtime=when)

    def stage(name, status, when, **extra):
        st['stages'][name] = {'status': status, ('started' if status == 'running' else 'ended'): z(when), **extra}
        state(when, current=name)
    try:
        w(root, RS, rs, mtime=t[0])
        w(root, PP, {'status': 'running', 'step': 'pick', 'started': z(t[0]), 'steps': {}}, mtime=t[0])
        state(t[0])
        w(root, f'{P}/{PD}-{L}-candidates.json', {'batches': [B], 'started': z(t[0])}, mtime=t[0])
        check('1 Picking accounts', stage_row(root, B), ('Picking accounts', ''))
        w(root, f'{P}/{PD}-{B}-cohort.txt', text='A1\tda1.com\tda1.com\nA2\tda2.com\tda2.com\n', mtime=t[1])
        w(root, f'{P}/{PD}-{L}-find-todo-find.log', text=f'{B} da1.com exit 0\n', mtime=t[2])
        check('2 the -find-todo-find.log counts', stage_row(root, B), ('Finding people', '1 of 2 accounts'))
        w(root, f'{P}/{PD}-{L}-find-todo-find.log', text=f'{B} da1.com exit 0\n{B} da2.com exit 0\n', mtime=t[3])
        check('3 Saving to CRM (prepare: the files decide)', stage_row(root, B), ('Saving to CRM', ''))
        w(root, f'{I}/{TD}-{L}-bank.json', {'applied': True, 'started': z(t[3]), 'ended': z(t[4])}, mtime=t[4])
        stage('prepare', 'done', t[5])
        state(t[5], next='contact')
        check('4 prepare done, next contact', stage_row(root, B), ('Finding emails & research', ''))
        stage('contact', 'running', t[6])
        st['contact'].update(by_round=[{'round': 1}], rounds_attempted=1)
        state(t[6], next=None)
        w(root, f'{F}/{TD}-{B}-c2-contact-finds.jsonl', text='{}\n', mtime=t[7])
        check('4 contact running, round 2 finds', stage_row(root, B),
              ('Finding emails & research', 'email round 2 of 6'))
        st['contact']['round_started'] = 3            # batch.py, at round 3's start (before its finds exist)
        state(t[7])
        check("4 batch.py's contact.round_started: the round-start sync already says round 3", stage_row(root, B),
              ('Finding emails & research', 'email round 3 of 6'))
        st['contact']['round_started'] = 7            # the coverage round: max_rounds + 1
        state(t[7])
        check('4 the coverage round', stage_row(root, B)[1], 'email round 7 of 7')
        st['contact'].pop('round_started')
        w(root, f'{P}/{PD}-{B}-final-plan.json', {'picks': [{'record_id': 'q1'}, {'record_id': 'q2'},
                                                         {'record_id': 'q3'}]}, mtime=t[8])
        w(root, f'{P}/{PD}-{B}-final-routing.json', {'people': ['q1', 'q2', 'q3']}, mtime=t[8])
        stage('contact', 'done', t[8])
        stage('contact2', 'running', t[8])
        check('4 contact2 running: the state wins over the frozen plan', stage_row(root, B)[0],
              'Finding emails & research')
        stage('contact2', 'done', t[9])
        stage('hooks-write', 'running', t[9])
        check('5 hooks-write', stage_row(root, B)[0], 'Writing emails')
        w(root, f'{I}/{TD}-{B}-review.json', {'applied': True, 'report': {'review': {'rendered': 5}}}, mtime=t[10])
        stage('finish', 'running', t[10])
        check('5 finish running, though the review is rendered (the state wins)', stage_row(root, B)[0],
              'Writing emails')
        stage('finish', 'done', t[11])
        state(t[11], next=None)
        check('6 finish done', stage_row(root, B), ('Waiting for you', '5 drafts'))
        rs['dispatch'] = {'b1': {'status': 'dry', 'at': z(t[12])}}
        w(root, RS, rs, mtime=t[12])
        check('6 a dry gate run is not a dispatch', stage_row(root, B)[0], 'Waiting for you')
        rs['approval'] = {'batches': ['b1'], 'at': z(t[13]), 'text': 'x'}
        w(root, RS, rs, mtime=t[13])
        check('6 the round approval alone is not Sending (a dry run records it too)', stage_row(root, B),
              ('Waiting for you', '5 drafts'))
        rs['dispatch'] = {'b1': {'status': 'dry', 'at': z(t[13]), 'gate': {'ok': False, 'checks': [
            {'check': 'mailboxes healthy', 'ok': True, 'detail': ''},
            {'check': 'every draft decided', 'ok': False, 'detail': '2 undecided'},
            {'check': 'later check', 'ok': False, 'detail': ''}]}}}
        w(root, RS, rs, mtime=t[13])
        check('Failed: a dry run whose gate failed names its first failed check', stage_row(root, B),
              ('Failed', 'dispatch gate failed: every draft decided'))
        rs['dispatch']['b1']['gate'] = {'ok': True, 'checks': [{'check': 'mailboxes healthy', 'ok': True}]}
        w(root, RS, rs, mtime=t[13])
        check('6 a dry run whose gate passed: still Waiting for you', stage_row(root, B)[0], 'Waiting for you')
        marker = f'{I}/{TD}-{B}-approved.json'
        w(root, marker, {'batch': B, 'at': z(t[13]), 'approved': 0, 'of': 5}, mtime=t[13])
        check('6 an approved marker that approved 0 is not approved', stage_row(root, B)[0], 'Waiting for you')
        w(root, marker, {'batch': B, 'at': z(t[13]), 'approved': 5, 'of': 5}, mtime=t[13])
        check('7 an approved marker that approved some: Sending', stage_row(root, B), ('Sending', '0 of 3 sent'))
        os.remove(os.path.join(root, marker))
        rs['dispatch'] = {'b1': {'status': 'dry', 'at': z(t[12]), 'approved': 3, 'approved_at': z(t[13])}}
        w(root, RS, rs, mtime=t[13])
        check('7 drafts approved (approve_drafts --apply stamped approved_at)', stage_row(root, B),
              ('Sending', '0 of 3 sent'))
        rs['dispatch'] = {'b1': {'status': 'dispatching', 'at': z(t[14])}}
        w(root, RS, rs, mtime=t[14])
        check('7 dispatching', stage_row(root, B, enr=sends(['q1'], t[15])), ('Sending', '1 of 3 sent'))
        rs['dispatch'] = {'b1': {'status': 'done', 'at': z(t[16])}}
        w(root, RS, rs, mtime=t[16])
        check('8 dispatch done', stage_row(root, B, enr=sends(['q1', 'q2'], t[15])), ('Sent', '2 of 3 sent'))

        rs['dispatch'] = {'b1': {'status': 'failed', 'at': z(t[16]),
                                 'error': 'approve_drafts.py exited 1: Traceback (most recent call last)\n  x'}}
        w(root, RS, rs, mtime=t[16])
        check('Failed: a dispatch that failed', stage_row(root, B),
              ('Failed', 'dispatch failed: approve_drafts.py exited 1: Traceback (most recent call last)'[:60]))
        rs['dispatch'] = {'b1': {'status': 'done', 'at': z(t[16])}}
        w(root, RS, rs, mtime=t[16])
        stage('hooks-judge', 'failed', t[17], error='judge exploded\nTraceback ...')
        st['stages'].pop('finish')
        state(t[17])
        rs['dispatch'], rs['approval'] = {}, None
        w(root, RS, rs, mtime=t[17])
        check('Failed: the stage error', stage_row(root, B), ('Failed', 'hooks-judge failed: judge exploded'))
        w(root, f'{P}/{PD}-{B}-cursor.log', text='... \ntools.x.ValueError: bad judge\n[exit 1]\n', mtime=t[17])
        check('Failed: the log names the error best', stage_row(root, B),
              ('Failed', 'hooks-judge failed: ValueError: bad judge'))
        check('Failed never turns Stalled', stage_row(root, B, now=t[17] + timedelta(hours=8))[0], 'Failed')
        stage('hooks-judge', 'running', t[18])
        check('a re-run clears it (the log is not read over a running stage)', stage_row(root, B)[0], 'Writing emails')
        check('a dispatch done beats an old failure', stage_row(root, B, enr=sends(['q1'], t[15]))[0], 'Sent')
        # round.py's final word: the batch failed twice / its process was lost twice. The stage on
        # disk still says running (nobody marked it), and a failed stage alone may be relaunched.
        rs['runs'] = {'b1': {'stage': 'hooks-judge', 'failed': True, 'error': 'process lost twice (pid 123 gone)'}}
        w(root, RS, rs, mtime=t[19])
        check("Failed: the round's runs.<b>.failed over a stage still 'running' on disk", stage_row(root, B),
              ('Failed', 'hooks-judge failed: process lost twice (pid 123 gone)'))
        stage('hooks-judge', 'failed', t[19], error='judge exploded again')
        check("...preferred over the stage's own failed status and error", stage_row(root, B)[1],
              'hooks-judge failed: process lost twice (pid 123 gone)')
        check('...never Stalled', stage_row(root, B, now=t[19] + timedelta(hours=6))[0], 'Failed')
        rs['runs']['b1'].update(failed=False, error=None)       # round.py retry clears it
        w(root, RS, rs, mtime=t[19])
        check('...a retry clears it (the stage status speaks again)', stage_row(root, B)[1],
              'hooks-judge failed: ValueError: bad judge')
    finally:
        shutil.rmtree(root, ignore_errors=True)

    root = tempfile.mkdtemp(prefix='batch-log-cu2-')
    try:
        L2, B2 = 'cursor-w', 'cursor-w-b1'
        w(root, f'{P}/{PD}-{L2}-round-state.json', {'label': L2, 'batches': ['b1'],
          'prepare_path': f'{P}/{PD}-{L2}-round-prepare.json'}, mtime=t[0])
        w(root, f'{P}/{PD}-{L2}-round-prepare.json', {'status': 'failed', 'step': None, 'started': z(t[0]),
          'error': 'pick: tools.ingest.attio.AttioError: 429 too many\nmore'}, mtime=t[1])
        w(root, f'{P}/{PD}-{L2}-candidates.json', {'batches': [B2], 'started': z(t[0])}, mtime=t[0])
        check('Failed: the round prepare failed before any cohort', stage_row(root, B2),
              ('Failed', 'prepare failed: pick: AttioError: 429 too many'))
        w(root, f'{P}/{PD}-{L2}-round-prepare.json', {'status': 'done', 'started': z(t[0]), 'ended': z(t[1])},
          mtime=t[1])
        w(root, f'{P}/{PD}-{B2}-cohort.txt', text='A1\tda1.com\tda1.com\n', mtime=t[1])
        w(root, f'{I}/{TD}-{L2}-bank.json', {'applied': True, 'started': z(t[1]), 'ended': z(t[2])}, mtime=t[2])
        w(root, f'{P}/{PD}-{B2}-cursor-state.json', {'B': B2, 'stages': {'prepare': {'status': 'done',
          'ended': z(t[2])}}, 'current': 'prepare', 'next': 'contact', 'updated': z(t[2])}, mtime=t[2])
        check('Stalled from a Cursor state: abandoned before contact',
              stage_row(root, B2, now=t[2] + timedelta(hours=5)),
              ('Stalled', f'at Finding emails since {bl._stamp(ts(t[2]))}'))
    finally:
        shutil.rmtree(root, ignore_errors=True)


def test_stage_of_pure():
    print('stage_of: the pure rules')
    now = ts(NOW)
    check('no evidence at all: Picking accounts, never stalled', bl.stage_of({}, now), ('Picking accounts', '', None))
    check('sends with no marker = a batch from before the markers: Sent',
          bl.stage_of({'sent': 3, 'picks': 4, 'times': [now]}, now)[:2], ('Sent', '3 of 4 sent'))
    check('sends while a Cursor dispatch is in flight: Sending',
          bl.stage_of({'sent': 3, 'allow': 5, 'dispatch_active': True, 'times': [now]}, now)[:2],
          ('Sending', '3 of 5 sent'))
    check('round k above the cap shows k of k', bl.stage_of({'bank_ended': True, 'contact_round': 8, 'times': [now]},
                                                            now)[1], 'email round 8 of 8')
    check('rendered 0 (all template) still waits for Luka',
          bl.stage_of({'rendered': 0, 'times': [now - 99999]}, now)[:2], ('Waiting for you', '0 drafts'))
    check('Failed reason is cut at 60', len(bl.stage_of({'failure': 'x' * 99}, now)[1]), 60)
    check('a send is evidence while Sending', bl.stage_of({'approved': True, 'sent': 1, 'last_send': now,
                                                           'times': [now - 100]}, now)[2], now)
    check("...never for a Sent batch (Attio's later records do not move Updated)",
          bl.stage_of({'sent': 1, 'last_send': now, 'times': [now - 100]}, now)[2], now - 100)


class StubSpawn:
    def __init__(self, pid=None):
        self.calls, self.pid = [], pid or os.getpid()     # a live pid: the lock counts as pending

    def __call__(self, args, root):
        self.calls.append(args)
        return self.pid


def test_trailing_sync():
    print('a skipped --apply sync leaves exactly one trailing sync behind (lock respected, stale replaced)')
    root = make_repo()
    try:
        last = os.path.join(root, bl.LAST_PATH)
        lock = os.path.join(root, bl.TRAIL_LOCK)
        w(root, bl.LAST_PATH, {'at_epoch': ts(NOW) - 30})
        spawn = StubSpawn()
        res, _ = quiet(bl.sync, apply=True, min_interval_s=120, root=root, client=FakeSheet({'Batches': {}}), now=NOW,
                       spawn=spawn)
        check('skipped, trailing scheduled', (res['skipped'], res['trailing']), (True, 'scheduled'))
        due = ts(NOW) - 30 + 121
        check('spawned once: trailing --apply --due <last + interval> --interval 120 --root',
              spawn.calls, [['trailing', '--apply', '--due', f'{due:.0f}', '--interval', '120', '--root', root]])
        doc = json.load(open(lock))
        check('the lock holds pid + due', (doc['pid'], doc['due']), (spawn.pid, due))
        res, _ = quiet(bl.sync, apply=True, min_interval_s=120, root=root, client=FakeSheet({'Batches': {}}), now=NOW,
                       spawn=spawn)
        check('a second skipped call while one is pending does nothing', (res['trailing'], len(spawn.calls)),
              ('pending', 1))
        res, _ = quiet(bl.sync, apply=False, min_interval_s=120, root=root, client=FakeSheet({'Batches': {}}), now=NOW,
                       spawn=spawn)
        check('a skipped dry run schedules nothing', (res['trailing'], len(spawn.calls)), (None, 1))
        res, _ = quiet(bl.sync, apply=True, min_interval_s=120, root=root, client=FakeSheet({'Batches': {}}), now=NOW)
        check('a fake sheet with no spawn stub never starts a real process', res['trailing'], None)
        dead = subprocess.Popen([sys.executable, '-c', 'pass'])
        dead.wait()
        w(root, bl.TRAIL_LOCK, {'pid': dead.pid, 'due': ts(NOW)})
        check('stale: its pid is gone -> replaced',
              (bl.schedule_trailing(root, due, 120, now_ts=ts(NOW), spawn=spawn), len(spawn.calls)), ('scheduled', 2))
        w(root, bl.TRAIL_LOCK, {'pid': os.getpid(), 'due': ts(NOW) - 16 * 60})
        check('stale: due more than 15 min ago -> replaced',
              (bl.schedule_trailing(root, due, 120, now_ts=ts(NOW), spawn=spawn), len(spawn.calls)), ('scheduled', 3))
        w(root, bl.TRAIL_LOCK, {'pid': os.getpid(), 'due': ts(NOW) - 60, 'running': True})
        check('one already syncing: flagged for one more pass, nothing spawned',
              (bl.schedule_trailing(root, due, 120, now_ts=ts(NOW), spawn=spawn), len(spawn.calls),
               json.load(open(lock)).get('again')), ('flagged', 3, True))

        # the trailing process itself
        clock = {'t': 1000.0}
        slept, synced = [], []
        w(root, bl.TRAIL_LOCK, {'pid': 4242, 'due': 1060})

        def sleep(s):
            slept.append(s)
            clock['t'] += s
        out = bl.run_trailing(root, 1060, 120, sync_fn=lambda: synced.append(clock['t']), sleep=sleep,
                              clock=lambda: clock['t'], pid=4242)
        check('sleeps until due, syncs once, clears the lock', (out, slept, synced, open(lock).read()),
              ('done', [60.0], [1060.0], ''))

        def sync_flagging():
            synced.append(clock['t'])
            if len(synced) == 1:     # a skipped call lands while this pass syncs
                check('...a skipped call during the pass flags it',
                      bl.schedule_trailing(root, 0, 120, now_ts=clock['t'], spawn=spawn), 'flagged')
        synced.clear()
        slept.clear()
        clock['t'] = 1000.0
        w(root, bl.TRAIL_LOCK, {'pid': os.getpid(), 'due': 1000})
        n_spawn = len(spawn.calls)
        out = bl.run_trailing(root, 1000, 120, sync_fn=sync_flagging, sleep=sleep, clock=lambda: clock['t'],
                              pid=os.getpid())
        check('a change during the sync: one more pass, an interval later, then the lock clears',
              (out, synced, slept, len(spawn.calls) - n_spawn, open(lock).read()),
              ('done', [1000.0, 1120.0], [120.0], 0, ''))
        w(root, bl.TRAIL_LOCK, {'pid': 999999, 'due': 0})
        synced.clear()
        check('a lock naming another process: replaced, no sync',
              (bl.run_trailing(root, 0, 120, sync_fn=lambda: synced.append(1), sleep=sleep, clock=lambda: 5.0,
                               pid=4242), synced), ('replaced', []))
        check('the real spawn is detached (own session, no pipes)',
              all(k in open(bl.__file__).read() for k in ('start_new_session=True', 'stdout=subprocess.DEVNULL',
                                                          'stderr=subprocess.DEVNULL')), True)
        assert os.path.exists(last)
    finally:
        shutil.rmtree(root, ignore_errors=True)


def test_throttle_on_attempt():
    print('the throttle counts the last --apply ATTEMPT: callers landing together sync once, failures retry once')
    root = make_repo()
    try:
        # the newer of the last success and the last attempt throttles
        w(root, bl.LAST_PATH, {'at_epoch': ts(NOW) - 500, 'attempt_epoch': ts(NOW) - 30})
        spawn = StubSpawn()
        res, _ = quiet(bl.sync, apply=True, min_interval_s=120, spawn=spawn, **kw(root, FakeSheet({'Batches': {}})))
        check('an attempt 30 s ago throttles although the last success is 500 s old',
              (res.get('skipped'), res.get('trailing'), spawn.calls[0][3]), (True, 'scheduled', f'{ts(NOW) - 30 + 121:.0f}'))
        os.remove(os.path.join(root, bl.LAST_PATH))
        os.remove(os.path.join(root, bl.TRAIL_LOCK))

        # a second caller lands while the first sync is reading (batch.py's sync point and round.py's
        # safety net seconds apart): it sees the first one's attempt, skips, leaves ONE trailing sync
        spawn = StubSpawn()
        inner = []

        class Busy(FakeSheet):
            def get(self, a1):
                if a1 == bl.TAB_RANGE and not inner:
                    for _ in range(3):
                        inner.append(quiet(bl.sync, apply=True, min_interval_s=120, spawn=spawn,
                                           **kw(root, FakeSheet({'Batches': {}})))[0])
                return super().get(a1)
        sheet = Busy({'Batches': {}})
        res, _ = quiet(bl.sync, apply=True, min_interval_s=120, spawn=spawn, **kw(root, sheet))
        check('the first caller syncs', (res['ok'], res.get('skipped')), (True, None))
        check('callers that land mid-sync skip: one trailing sync scheduled, the rest see it pending',
              [(r.get('skipped'), r.get('trailing')) for r in inner],
              [(True, 'scheduled'), (True, 'pending'), (True, 'pending')])
        check('...exactly one process spawned, due an interval after the attempt',
              [c[3] for c in spawn.calls], [f'{ts(NOW) + 121:.0f}'])
        check('...and nothing they did wrote the sheet', sum(1 for a, _ in sheet.updates if a.startswith('Batches!A1')),
              1)
        rec = json.load(open(os.path.join(root, bl.LAST_PATH)))
        check('the success is recorded with its attempt', (rec['at_epoch'], rec['attempt_epoch']), (ts(NOW), ts(NOW)))
        os.remove(os.path.join(root, bl.LAST_PATH))
        os.remove(os.path.join(root, bl.TRAIL_LOCK))

        # a failing stretch (Attio 429, Sheets quota): the failed attempt still throttles the next call
        class Down(FakeSheet):
            def update(self, a1, values):
                raise SheetError('429 quota')
        spawn = StubSpawn()
        res1, _ = quiet(bl.sync, apply=True, min_interval_s=120, spawn=spawn, **kw(root, Down({'Batches': {}})))
        later = dict(kw(root, Down({'Batches': {}})), now=NOW + timedelta(seconds=20))
        res2, _ = quiet(bl.sync, apply=True, min_interval_s=120, spawn=spawn, **later)
        check('a failed sync, then a call 20 s later: skipped, retried by one trailing sync',
              (res1['ok'], res2.get('skipped'), res2.get('trailing'), len(spawn.calls)), (False, True, 'scheduled', 1))
        rec = json.load(open(os.path.join(root, bl.LAST_PATH)))
        check('...the attempt stays stamped, no success recorded', (rec.get('attempt_epoch'), rec.get('at_epoch')),
              (ts(NOW), None))
        os.remove(os.path.join(root, bl.LAST_PATH))

        # the check and the stamp are one step: of many processes claiming at once, one goes
        import threading
        go, got = threading.Barrier(8), []

        def claim():
            go.wait()
            got.append(bl.claim_sync(root, ts(NOW), 120, True))
        th = [threading.Thread(target=claim) for _ in range(8)]
        for x in th:
            x.start()
        for x in th:
            x.join()
        check('8 callers at once: exactly one claims the sync', sum(1 for g in got if g is None), 1)
        check('a dry run never stamps an attempt', (bl.claim_sync(root, ts(NOW) + 999, 120, False),
                                                    json.load(open(os.path.join(root, bl.LAST_PATH)))['attempt_epoch']),
              (None, ts(NOW)))
    finally:
        shutil.rmtree(root, ignore_errors=True)


def tab_of(rows, header=None):
    """A Batches tab (header row + rows) as FakeSheet cells."""
    g = {}
    for r, row in enumerate([header or bl.HEADER] + rows, start=1):
        for c, v in enumerate(row, start=1):
            if v not in ('', None):
                g[(r, c)] = FakeSheet._parse(v)
    return g


def sheet_row(header=None, **cells):
    header = header or bl.HEADER
    row = [''] * len(header)
    for k, v in cells.items():
        row[header.index(k)] = v
    return row


def test_merge_across_machines():
    print('cross-machine merge: unknown kept, newer kept, older replaced, Other = truth - kept')
    root = make_repo()
    try:
        newer = "'" + bl._iso(ts(NOW) + 60)
        older = "'" + bl._iso(ts(OLD))
        rows = [
            # a batch only another machine has (a Cursor VM, not pulled yet): 10-14 sales 1 = x1's send
            sheet_row(**{'Date sent': '2026-10-14', 'Batch': 'cursor-x-b9', 'System': 'Cursor', 'Status': 'Sent',
                         'Progress': "'1 of 2 sent", 'Accounts': 9, 'Sales': 1, 'Sent': 1, 'Note': 'from the VM',
                         'Updated at': newer}),
            # known here, but the tab is newer than anything here: kept
            sheet_row(**{'Batch': 'loop-t-b1', 'System': 'Claude Code', 'Status': 'Writing emails',
                         'Progress': "'3 of 9 written", 'Updated at': newer}),
            # known here, the tab is older: rebuilt from this machine's files
            sheet_row(**{'Batch': 'loop-t-b2', 'System': 'Claude Code', 'Status': 'Sent', 'Updated at': older}),
            # Sent here: always rebuilt here, however new the tab's copy
            sheet_row(**{'Date sent': '2026-10-14', 'Batch': 'loop-t-b7', 'System': 'Claude Code', 'Status': 'Sent',
                         'Podcast': 1, 'Sent': 1, 'Updated at': newer}),
            # an unknown batch that stopped moving 4 h ago: Stalled
            sheet_row(**{'Batch': 'cursor-x-b8', 'System': 'Cursor', 'Status': 'Finding people',
                         'Progress': "'1 of 5 accounts", 'Updated at': "'" + bl._iso(ts(NOW) - 4 * 3600)}),
        ]
        sheet = FakeSheet({'Batches': tab_of(rows), 'Oct 2026': month_tab()})
        res, _ = quiet(bl.sync, apply=True, **kw(root, sheet))
        check('sync ok', res['ok'], True)
        v = by_batch(sheet.get(bl.TAB_RANGE))
        S, PR = H['Status'], H['Progress']
        b9 = v['cursor-x-b9']
        check('unknown batch kept as it was', (b9[S], b9[PR], b9[NOTE], b9[H['Accounts']]),
              ('Sent', '1 of 2 sent', 'from the VM', '9'))
        check('a newer row is kept over this machine', v['loop-t-b1'][S:S + 2], ['Writing emails', '3 of 9 written'])
        check('an older row is rebuilt here', v['loop-t-b2'][S:S + 2], ['Finding people', '1 of 2 accounts'])
        check('a batch Sent here is rebuilt here: its (cont.) day is back', 'loop-t-b7 (cont.)' in v, True)
        check('...and the kept list says which were kept', res['kept'], ['cursor-x-b8', 'cursor-x-b9', 'loop-t-b1'])
        check('an unknown batch with no evidence for 3 h: Stalled',
              v['cursor-x-b8'][S:S + 2], ['Stalled', f"at Finding people since {bl._stamp(ts(NOW) - 4 * 3600)}"])
        others = {r[0]: r for r in sheet.get(bl.TAB_RANGE)[1:] if r[1] == bl.OTHER}
        check('Other = truth - kept rows (x1 sales now claimed by the VM batch)', '2026-10-14' in others, False)
        totals = bl.tab_totals(sheet.get(bl.TAB_RANGE), adjustments=False)
        truth = bl.attio_truth(['2026-10-14', '2026-10-15'], enrollments())
        check('the tab still sums to Attio exactly', {d: {k: v for k, v in totals[d].items() if v} for d in truth},
              {d: dict(c) for d, c in truth.items()})
        check("kept rows carry their Updated at; this machine's rows carry its own",
              (v['cursor-x-b9'][H['Updated at']], bool(v['loop-t-b5'][H['Updated at']])), (newer[1:], True))
        quiet(bl.setup, apply=True, months=['Oct 2026'], **kw(root, sheet))
        mism, _ = quiet(bl.verify, ['2026-10-14', '2026-10-15'], **kw(root, sheet))
        check('verify clean with kept rows', mism, [])

        # a kept row above truth: Other clamps at 0, the row says so (once, every sync)
        rows2 = rows[:1] + [sheet_row(**{'Date sent': '2026-10-14', 'Batch': 'cursor-x-b7', 'System': 'Cursor',
                                         'Status': 'Sent', 'Podcast': 5, 'Sent': 5, 'Updated at': newer})]
        sheet2 = FakeSheet({'Batches': tab_of(rows2)})
        quiet(bl.sync, apply=True, **kw(root, sheet2))
        quiet(bl.sync, apply=True, **kw(root, sheet2))
        v2 = by_batch(sheet2.get(bl.TAB_RANGE))
        check('above truth: the kept row keeps its counts', v2['cursor-x-b7'][H['Podcast']], '5')
        check('...and its Note says so, once', v2['cursor-x-b7'][NOTE], bl.CLAMP_NOTE)
        others = [r for r in sheet2.get(bl.TAB_RANGE)[1:] if r[1] == bl.OTHER and r[0] == '2026-10-14']
        check('...Other is clamped at 0, never negative', others, [])

        # rows written by the 23-column layout are read by header name
        old_header = [h for h in bl.HEADER if h not in ('Progress', 'Updated at')]
        old_rows = [sheet_row(old_header, **{'Date sent': '2026-10-14', 'Batch': 'cursor-x-b6', 'System': 'Cursor',
                                             'Status': 'Sent', 'Sales': 1, 'Sent': 1, 'Updated': "'09:00"}),
                    sheet_row(old_header, **{'Batch': 'loop-t-b4', 'Status': 'In review'})]
        g = tab_of(old_rows, old_header)
        g[(1, 25)] = 'How to read a row'          # the old legend sat in column Y
        sheet3 = FakeSheet({'Batches': dict(g)})
        res, out = quiet(bl.sync, apply=True, **kw(root, sheet3))
        check('old layout, E maybe still by letter: the sync refuses and writes nothing',
              (res['ok'], len(sheet3.updates), 'setup --apply' in out), (False, 0, True))
        res, out = quiet(bl.sync, **kw(root, FakeSheet({'Batches': dict(g)})))
        check('...a dry run says so', 'would refuse' in out, True)
        g[(1, bl.HEADER.index('Updated at') + 3)] = bl.LEGEND[0][0]   # setup ran: the legend sits at AA
        sheet3 = FakeSheet({'Batches': g}, grids={'Batches': bl.GRID_COLS})   # ...in the grid it widened
        res, _ = quiet(bl.sync, apply=True, **kw(root, sheet3))
        v3 = by_batch(sheet3.get(bl.TAB_RANGE))
        check('after setup: written in the new layout', sheet3.get(bl.TAB_RANGE)[0], bl.HEADER)
        check('an old-layout row of an unknown batch is kept, its lanes in the new columns',
              (v3['cursor-x-b6'][H['Sales']], v3['cursor-x-b6'][H['Updated']], v3['cursor-x-b6'][H['Updated at']]),
              ('1', '09:00', ''))
        check('an old-layout row (no Updated at) of a known batch is rebuilt', v3['loop-t-b4'][H['Status']],
              'Waiting for you')
    finally:
        shutil.rmtree(root, ignore_errors=True)


def test_archived_batches():
    print('archived batches: one that never sent leaves the tab for good; one with sends never does')
    root = make_repo()
    try:
        newer = "'" + bl._iso(ts(NOW) + 60)
        rows = [
            sheet_row(**{'Date sent': '2026-10-14', 'Batch': 'cursor-x-b9', 'System': 'Cursor', 'Status': 'Sent',
                         'Accounts': 9, 'Sales': 1, 'Sent': 1, 'Updated at': newer}),
            sheet_row(**{'Batch': 'cursor-x-b8', 'System': 'Cursor', 'Status': 'Picking accounts',
                         'Updated at': newer}),
        ]
        w(root, bl.ARCHIVE_PATH, {'cursor-x-b8': 'pick never ran', 'cursor-x-b9': 'retired',
                                  'loop-t-b4': 'abandoned at review'})
        sheet = FakeSheet({'Batches': tab_of(rows), 'Oct 2026': month_tab()})
        res, _ = quiet(bl.sync, apply=True, **kw(root, sheet))
        check('sync ok', res['ok'], True)
        v = by_batch(sheet.get(bl.TAB_RANGE))
        check('an archived batch only another machine knew, never sent: gone', 'cursor-x-b8' in v, False)
        check('an archived batch known here, never sent: gone', 'loop-t-b4' in v, False)
        check('an archived batch with sends stays (its rows carry E)', v['cursor-x-b9'][H['Sales']], '1')
        quiet(bl.sync, apply=True, **kw(root, sheet))
        check('...and stays gone on the next sync', 'cursor-x-b8' in by_batch(sheet.get(bl.TAB_RANGE)), False)
        totals = bl.tab_totals(sheet.get(bl.TAB_RANGE), adjustments=False)
        truth = bl.attio_truth(['2026-10-14', '2026-10-15'], enrollments())
        check('the tab still sums to Attio exactly', {d: {k: v for k, v in totals[d].items() if v} for d in truth},
              {d: dict(c) for d, c in truth.items()})
    finally:
        shutil.rmtree(root, ignore_errors=True)


def test_merge_keeps_tab_status_over_fallback_sent():
    print("merge: this machine's fallback Sent (a marker not pulled yet) never overwrites a newer Failed / Sending")
    root = make_repo()
    try:
        newer = "'" + bl._iso(ts(NOW) + 60)
        S, PR = H['Status'], H['Progress']
        truth = bl.attio_truth(['2026-10-14', '2026-10-15'], enrollments())

        def run(status, progress, note, upd_at=newer, now=NOW):
            tab = tab_of([sheet_row(**{'Date sent': '2026-10-14', 'Batch': 'loop-t-b5', 'System': 'Claude Code',
                                       'Status': status, 'Progress': progress, 'Updated': "'11:58",
                                       'Sales': 1, 'Sent': 1, 'Note': note, 'Updated at': upd_at})])
            sheet = FakeSheet({'Batches': tab}, grids={'Batches': bl.GRID_COLS})
            res, _ = quiet(bl.sync, apply=True, **dict(kw(root, sheet), now=now))
            return res, sheet, by_batch(sheet.get(bl.TAB_RANGE))['loop-t-b5']

        check("fixture: here loop-t-b5 is Sent only by the fallback rule (sends, no marker, no report)",
              stage_row(root, 'loop-t-b5', enr=enrollments()), ('Sent', '2 of 2 sent'))
        for status, progress in (('Failed', "'dispatch failed: dispatch.sh exited 1"), ('Sending', "'1 of 2 sent")):
            res, sheet, row = run(status, progress, 'from the VM')
            check(f'tab {status} (newer) + local fallback Sent -> stays {status}, its Progress and Note',
                  (row[S], row[PR], row[NOTE]), (status, progress[1:], 'from the VM'))
            check(f'...{status}: the lanes are still built here (LinkedIn on 10-14 included)',
                  (row[H['Sales']], row[H['LI Podcast']], row[SENT]), ('1', '1', '2'))
            check(f'...{status}: not kept whole, overlaid', (res['kept'], res['overlaid']), ([], ['loop-t-b5']))
            totals = bl.tab_totals(sheet.get(bl.TAB_RANGE), adjustments=False)
            check(f'...{status}: the tab still sums to Attio', {d: {k: v for k, v in totals[d].items() if v}
                                                               for d in truth}, {d: dict(c) for d, c in truth.items()})
            snap = sheet.get(bl.TAB_RANGE)
            quiet(bl.sync, apply=True, **kw(root, sheet))
            check(f'...{status}: a second sync over its own output changes nothing', sheet.get(bl.TAB_RANGE), snap)
        _, _, row = run('Sending', "'1 of 2 sent", '', upd_at="'" + bl._iso(ts(NOW) - 4 * 3600))
        check('an overlaid Sending row with no news for 3 h is Stalled (its own Updated at)',
              row[S:S + 2], ['Stalled', f"at Sending since {bl._stamp(ts(NOW) - 4 * 3600)}"])
        _, _, row = run('Sent', "'1 of 2 sent", 'old note')
        check('tab already Sent: rebuilt here (local Progress and Note)', (row[S], row[PR]), ('Sent', '2 of 2 sent'))
        # explicit Sent here: the applied dispatch report ended -> this machine wins
        w(root, 'tools/ingest/runs/2026-10-14-loop-t-b5-dispatch.json', {'applied': True, 'balanced': True,
          'started': z(datetime(2026, 10, 14, 10, 55)), 'ended': z(datetime(2026, 10, 14, 11, 10)), 'report': {}},
          mtime=datetime(2026, 10, 14, 11, 10))
        res, _, row = run('Failed', "'dispatch failed: x", 'from the VM')
        check('explicit Sent here (applied dispatch ended) overrides a newer Failed',
              (row[S], row[PR], res['overlaid']), ('Sent', '2 of 2 sent', []))

        # a kept row's Updated is printed again from its Updated at: '14:05' kept on a later day is not today
        tab = tab_of([sheet_row(**{'Batch': 'cursor-x-b5', 'System': 'Cursor', 'Status': 'Sent',
                                   'Updated': "'14:05", 'Updated at': "'" + bl._iso(at(2026, 10, 14, 14, 5))})])
        sheet = FakeSheet({'Batches': tab}, grids={'Batches': bl.GRID_COLS})
        quiet(bl.sync, apply=True, **kw(root, sheet))
        check("a kept row's Updated from its Updated at (yesterday reads 'Oct 14 14:05')",
              by_batch(sheet.get(bl.TAB_RANGE))['cursor-x-b5'][H['Updated']], 'Oct 14 14:05')
    finally:
        shutil.rmtree(root, ignore_errors=True)


def test_nits():
    print('nits: no PII in a reason, trailing needs --apply, the first of a duplicated header wins')
    check('_short scrubs emails and URLs',
          bl._short('AttioError 400: jane.doe@acme.com not found at https://api.attio.com/v2/objects/people/x?y=1'),
          'AttioError 400: <email> not found at <url>')
    check('_short still keeps it to 60 and one line', len(bl._short('x' * 99 + '\nmore')), 60)
    root = tempfile.mkdtemp(prefix='batch-log-nits-')
    try:
        w(root, 'tools/planner/runs/x-cursor.log', text='...\ntools.ingest.attio.AttioError: '
          'no person bob@acme.com (see https://app.attio.com/p/1)\n[exit 1]\n')
        got = bl._cursor_failure(root, ['tools/planner/runs/x-cursor.log'])
        check('a Cursor log failure goes through _short: no email, no URL', ('@' in got, 'http' in got, got),
              (False, False, 'AttioError: no person <email> (see <url>)'))
    finally:
        shutil.rmtree(root, ignore_errors=True)
    synced = []
    real = bl.run_trailing
    bl.run_trailing = lambda *a, **k: synced.append((a, k))
    try:
        rc, out = quiet(bl.main, ['trailing', '--due', '0'])
        check('trailing without --apply refuses and syncs nothing', (rc, synced, 'only with --apply' in out),
              (2, [], True))
        rc, _ = quiet(bl.main, ['trailing', '--apply', '--due', '0', '--root', '/nowhere'])
        check('trailing --apply runs the trailing sync (apply=True)', (rc, synced[0][1]), (0, {'apply': True}))
    finally:
        bl.run_trailing = real
    old = [h for h in bl.HEADER if h not in ('Progress', 'Updated at')]
    stale = old + ['Note', 'Updated at']      # an old checkout wrote 23 columns over the 25: X, Y are stale
    hi = bl.header_index(stale)
    check('a duplicated header maps to its FIRST column', (hi['Note'], hi['Updated at']), (old.index('Note'), 24))
    rows = [stale, sheet_row(stale[:23], **{'Batch': 'cursor-x-b1', 'Status': 'Sent', 'Note': 'live note'})
            + ['stale note', "'2030-01-01T00:00:00Z"]]
    got = bl.parse_batch_rows(rows)['cursor-x-b1'][0]
    check("...so a row's Note is read from the live column, and the stale Updated at is ignored",
          (got['note'], got['updated_at']), ('live note', ''))


def test_e_formulas_by_header():
    print('E formulas by header name: old letter form still read, setup rewrites them first, a column move is harmless')
    check('parse the header form', bl.parse_e_formula(bl.e_formula(date(2026, 10, 14), 'LinkedIn:sales')),
          ('LinkedIn:sales', date(2026, 10, 14)))
    check('parse the old letter form (M..T of the 23-column layout)',
          [bl.parse_e_formula(f'=SUMIFS(Batches!{c}:{c},Batches!$A:$A,DATE(2026,10,9))') for c in 'MPT'],
          [('Email:podcast', date(2026, 10, 9)), ('Email:content', date(2026, 10, 9)),
           ('LinkedIn:content', date(2026, 10, 9))])
    check('a value or another formula is not an E formula', [bl.parse_e_formula(x) for x in ('5', '=SUM(A1:A3)', '')],
          [None, None, None])
    check('every lane round-trips', all(bl.parse_e_formula(bl.e_formula(date(2026, 10, 1), k)) == (k, date(2026, 10, 1))
                                        for k in bl.LANES), True)
    root = make_repo()
    try:
        # the live state before this build: a 23-column Batches tab + letter-form E formulas
        old_header = [h for h in bl.HEADER if h not in ('Progress', 'Updated at')]
        res, _ = quiet(bl.sync, **kw(root, FakeSheet({'Batches': {}})))
        new_rows = res['values'][1:]
        old_rows = [[r[H[h]] for h in old_header] for r in new_rows]
        letter = {k: chr(65 + old_header.index(h)) for k, h in bl.LANE_HEADER.items()}
        check('the old letters were M..T', letter, bl.OLD_LANE_COL)
        e = {}
        for d in range(1, 32):
            for r, k in zip(E_ROWS, bl.LANES):
                e[(d, r)] = f'=SUMIFS(Batches!{letter[k]}:{letter[k]},Batches!$A:$A,DATE(2026,10,{d}))'
        sheet = FakeSheet({'Batches': tab_of(old_rows, old_header), 'Oct 2026': month_tab(e)})
        before = {(d, r): sheet.value('Oct 2026', e_cell(d, r)) for d in (14, 15) for r in E_ROWS}
        cells = bl.month_e_cells(sheet, 'Oct 2026')
        check('month_e_cells reads the letter-form values', cells[(date(2026, 10, 14), 'Email:sales')][2],
              before[(14, 5)])
        check('the live tab before setup: 26 columns', sheet.grids['Batches'], 26)
        dry, _ = quiet(bl.setup, months=['Oct 2026'], **kw(root, sheet))
        check('a dry setup says the grid would grow and resizes nothing',
              (dry['grid'], [e for e in sheet.events if e[0] == 'grid']), ('would grow', []))
        n0 = len(sheet.events)
        su, _ = quiet(bl.setup, apply=True, months=['Oct 2026'], **kw(root, sheet))
        ev = sheet.events[n0:]
        check('setup grows the Batches grid to 52 columns FIRST, before any formula or tab write',
              (su['grid'], ev[0], sheet.grids['Batches']), ('grown', ('grid', 'Batches', bl.GRID_COLS), bl.GRID_COLS))
        writes = [a for a, _ in sheet.updates]
        first_tab = next(i for i, a in enumerate(writes) if a.startswith('Batches!A1'))
        last_month = max(i for i, a in enumerate(writes) if a.startswith("'Oct 2026'"))
        check('setup on an existing tab: every formula written before the tab moves columns', last_month < first_tab,
              True)
        after = {(d, r): sheet.value('Oct 2026', e_cell(d, r)) for d in (14, 15) for r in E_ROWS}
        check('E unchanged by the switch', after, before)
        check('every E cell is now the header form',
              {bl.parse_e_formula(sheet.tabs['Oct 2026'][(r, 2 + 2 * 13 + 1)])[0] for r in E_ROWS}, set(bl.LANES))
        check('the tab is in the new layout, legend at AA', (sheet.get(bl.TAB_RANGE)[0],
                                                             sheet.value('Batches', f'{bl.LEGEND_COL}1')),
              (bl.HEADER, 'How to read a row'))
        check('Updated at hidden by setup', sheet.hidden, [('Batches', H['Updated at'], H['Updated at'] + 1)])
        mism, _ = quiet(bl.verify, ['2026-10-14', '2026-10-15'], **kw(root, sheet))
        check('verify clean', mism, [])
        # someone moves the Sales column on the sheet: E still finds it by name
        g = sheet.tabs['Batches']
        sc, nc = H['Sales'] + 1, H['Note'] + 1
        for r in {r for (r, _c) in g}:
            a_, b_ = g.pop((r, sc), None), g.pop((r, nc), None)
            if a_ is not None:
                g[(r, nc)] = a_
            if b_ is not None:
                g[(r, sc)] = b_
        check('a moved lane column changes no E', {(d, r): sheet.value('Oct 2026', e_cell(d, r)) for d in (14, 15)
                                                   for r in E_ROWS}, before)
    finally:
        shutil.rmtree(root, ignore_errors=True)


if __name__ == '__main__':
    for t in [test_lane_counting, test_fetch_enrollments_excludes_canary, test_preferred_report_by_started_not_filename,
              test_statuses_and_numbers, test_attribution_rows,
              test_setup_seed_formulas_and_rerun, test_adjust_persists, test_failures_and_interval,
              test_dates_are_real_dates, test_narrow_grid, test_same_rows_on_a_fresh_clone, test_attribution_by_dispatch_window,
              test_dry_dispatch_note, test_future_day_kept, test_adjustments_never_lost,
              test_verify_never_silently_ok, test_lane_rows_by_label, test_seed_through,
              test_people_found_by_membership, test_not_sent_and_spend_fixes, test_daily_tab,
              test_daily_never_breaks_batches, test_conversations_match_north_star, test_fixed_zone,
              test_claude_code_lifecycle, test_email1_progress_combines_with_hooks,
              test_find_txt_repicked_accounts_count_as_done, test_find_txt_empty_for_a_fully_repicked_batch,
              test_cursor_lifecycle,
              test_stage_of_pure, test_trailing_sync, test_throttle_on_attempt, test_merge_across_machines,
              test_archived_batches, test_merge_keeps_tab_status_over_fallback_sent, test_nits, test_e_formulas_by_header]:
        t()
    print(f'\n{len(FAILURES)} failing check(s)' if FAILURES else '\nall batch_log checks passed')
    sys.exit(1 if FAILURES else 0)
