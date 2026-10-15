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
from datetime import date, datetime, timedelta

HERE = os.path.dirname(os.path.abspath(__file__))
spec = importlib.util.spec_from_file_location('batch_log', os.path.join(HERE, 'batch_log.py'))
bl = importlib.util.module_from_spec(spec)
spec.loader.exec_module(bl)
from tools.planner.sheet import SheetError  # noqa: E402  (batch_log put the repo on sys.path)

FAILURES: list[str] = []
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
SUMIFS_RE = re.compile(r'^=SUMIFS\((\w+)!([A-Z]+):\2,\1!\$A:\$A,DATE\((\d+),(\d+),(\d+)\)\)$')


class FakeSheet:
    """Tabs of {(row, col): value}. update() applies USER_ENTERED parsing
    (ISO date -> date, "'text" -> text, numbers -> numbers, '=' -> formula);
    get() returns formatted, ragged rows with formulas evaluated."""

    def __init__(self, tabs=None, can_add=True):
        self.tabs = {k: dict(v) for k, v in (tabs or {}).items()}
        self.updates: list[tuple[str, list]] = []
        self.can_add = can_add

    def add_sheet(self, title, index=None):
        if not self.can_add:
            raise SheetError('unknown command: batch')
        items = list(self.tabs.items())
        items.insert(len(items) if index is None else index, (title, {}))
        self.tabs = dict(items)

    def tab_titles(self):
        return list(self.tabs)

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
        self.updates.append((a1, values))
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
            assert m, v
            src, col = self.tabs[m.group(1)], _col(m.group(2))
            want = date(int(m.group(3)), int(m.group(4)), int(m.group(5)))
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
        r1, c1 = int(m.group(5)), _col(m.group(4))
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
    # b1 Picked: cohort only, fresh
    w(root, f'{P}/2026-10-06-loop-t-b1-cohort.txt', text=acc, mtime=RECENT)
    # b2 Searching: + finder report
    w(root, f'{P}/2026-10-06-loop-t-b2-cohort.txt', text=acc, mtime=RECENT)
    w(root, f'{F}/2026-10-15-loop-t-b2-find-d1-com.json', {'cost': {'people': 7, 'total_usd': 0.2}}, mtime=RECENT)
    # b3 Researching: + listings run
    w(root, f'{P}/2026-10-06-loop-t-b3-cohort.txt', text=acc, mtime=RECENT)
    w(root, f'{F}/2026-10-15-loop-t-b3-find-d1-com.json', {'cost': {'people': 4, 'total_usd': 0.1}}, mtime=RECENT)
    w(root, f'{R}/2026-10-15-loop-t-b3-listings-facts.json', {}, mtime=RECENT)
    # b4 In review: + plan + review with rendered rows
    w(root, f'{P}/2026-10-06-loop-t-b4-cohort.txt', text=acc, mtime=RECENT)
    w(root, f'{P}/2026-10-06-loop-t-b4-final-plan.json',
      {'picks': [{'email': 'a@x.com'}, {'email': ''}, {'email': 'b@x.com'}]}, mtime=RECENT)
    w(root, f'{I}/2026-10-15-loop-t-b4-review.json',
      {'applied': True, 'report': {'review': {'rendered': 2, 'by_reason': {'review:not_personalized': 1}}}},
      mtime=RECENT)
    # b5 Sent, b30-style: routing + enrollments, no dispatch report at all
    w(root, f'{P}/2026-10-06-loop-t-b5-cohort.txt', text=acc, mtime=datetime(2026, 10, 14, 9))
    w(root, f'{P}/2026-10-06-loop-t-b5-final-plan.json', {'picks': [{'email': 'a@x.com'}]},
      mtime=datetime(2026, 10, 14, 10))
    w(root, f'{P}/2026-10-06-loop-t-b5-final-routing.json', {'people': ['p5a', 'p5b']},
      mtime=datetime(2026, 10, 14, 10))
    # b6 Stopped: Cursor, cohort two days old, its round log failed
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
    return {r[1]: r for r in values[1:]}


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


def test_statuses_and_numbers():
    print('statuses and numbers from the run files')
    root = make_repo()
    try:
        res, _ = quiet(bl.sync, **kw(root, FakeSheet({'Batches': {}})))
        rows = by_batch(res['values'])
        check('header is exactly A..U', res['values'][0], bl.HEADER)
        check('every row is 23 cells', {len(r) for r in res['values']}, {23})
        check('Picked', rows['loop-t-b1'][3], 'Picked')
        check('Searching', rows['loop-t-b2'][3], 'Searching')
        check('Researching', rows['loop-t-b3'][3], 'Researching')
        check('In review', rows['loop-t-b4'][3], 'In review')
        check('Sent', rows['loop-t-b5'][3], 'Sent')
        check('Stopped (no file < 24 h, nothing sent)', rows['cursor-t-b6'][3], 'Stopped')
        check('pre-START and non-batch cohorts are not discovered',
              [b for b in rows if 'old' in b or b == '2026-09-15'], [])
        check('System column', (rows['loop-t-b1'][2], rows['cursor-t-b6'][2]), ('Claude Code', 'Cursor'))
        check('accounts = cohort lines', rows['loop-t-b1'][5], 2)
        check('people found = finder reports cost.people', rows['loop-t-b2'][6], 7)
        check('picks / with email from the final plan', rows['loop-t-b4'][7:9], [3, 2])
        check('in review = rendered', rows['loop-t-b4'][9], 2)
        check('spend from batch-index when present', rows['loop-t-b5'][21], 1.23)
        check('spend from run reports otherwise', rows['loop-t-b2'][21], 0.2)
        check('unsent batch has no date and no Sent', (rows['loop-t-b1'][0], rows['loop-t-b1'][SENT]), ('', ''))
        check('Updated today is HH:MM (forced text)', rows['loop-t-b1'][4], "'11:00")
        check("Updated another day is 'Oct 13 10:00'", rows['cursor-t-b6'][4], "'Oct 13 10:00")
        check('a template (not personalized) pick is not called held', rows['loop-t-b4'][22], '')
        check('not-sent note explains every pick', bl.not_sent_note(8, collections.Counter(no_email=2, missing_variable=1)),
              'not sent 8: no email 2, missing personal line 1, held at pre-send check 5')
        check('nothing held', bl.not_sent_note(0, {}), 'all sent')
        check('Stopped note names the stage and the failure', rows['cursor-t-b6'][22],
              'stopped at Picked; failed: AttioError 429')
        check('dispatch holds are not repeated in the note (Not sent explains them)', rows['loop-t-b7'][22], '')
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
        check('b30-style note says so', 'no dispatch report, sent counts from Attio' in b5[22], True)
        b7, b7c = rows['loop-t-b7'], rows['loop-t-b7 (cont.)']
        check('across midnight: first row', (b7[0], b7[SENT], b7[L['Email:podcast']]), ('2026-10-14', 1, 1))
        check('across midnight: (cont.) row', (b7c[0], b7c[SENT], b7c[L['Email:content']]), ('2026-10-15', 1, 1))
        check('(cont.) row carries only the sends', b7c[5:10] + [b7c[21]], [''] * 6)
        others = [r for r in v[1:] if r[1] == bl.OTHER]
        check('one Other row, the non-batch remainder only', [(r[0], r[SENT], r[L['Email:sales']]) for r in others],
              [('2026-10-14', 1, 1)])
        check("Other row's System/Status/Note", others[0][2:4] + [others[0][22]], ['-', '-', bl.OTHER_NOTE])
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
        check('seeded Adjustment row note', [r[22] for r in adj_rows], ['kept from the sheet before 2026-10-15'])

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
        check('no last-sync record after a failure', os.path.exists(os.path.join(root, bl.LAST_PATH)), False)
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
    sheet = FakeSheet({'Batches': {}, 'X': {}})
    sheet.update('Batches!A1:B2', [['Date sent', 'n'], ['2026-10-14', 3]])
    sheet.update('Batches!A3:B3', [["'2026-10-14", 5]])   # a text date would be missed
    sheet.update('X!A1', [[bl.e_formula(date(2026, 10, 14), 'Email:podcast').replace(f"!{bl.LANE_COL['Email:podcast']}:{bl.LANE_COL['Email:podcast']}", '!B:B')]])
    check('ISO written USER_ENTERED is a date, text is not', sheet.value('X', 'A1'), 3)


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
        check('Updated is the commit time, not the checkout time', rows['loop-t-b1'][4], "'Oct 14 23:00")
        ended = datetime.fromisoformat('2026-10-14T13:10:00+00:00').timestamp()
        check("Updated is a report's own ended time when it has one (not the later commit)",
              rows['loop-t-b8'][4], "'" + bl._updated(ended, NOW))
        # a file changed locally (a batch running here) still uses its mtime
        w(clone, f'{P}/2026-10-06-loop-t-b1-cohort.txt', text='a1\td1\td1\na2\td2\td2\nx\n', mtime=RECENT)
        res3, _ = quiet(bl.sync, **kw(clone, FakeSheet({'Batches': {}}), enr))
        check('an untracked/modified file uses its mtime', by_batch(res3['values'])['loop-t-b1'][4], "'11:00")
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
        check('note', by_batch(res['values'])['loop-t-b5'][22],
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
                FakeSheet.update(self, f'Batches!A{n}:W{n}', [self.row])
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


def replies_tab(rows):
    g = {}
    for r, row in enumerate([['Date (ET)', 'Lead', 'Company', 'Email', 'Campaign', 'Lane', 'Their reply', 'Type']]
                            + rows, start=1):
        for c, v in enumerate(row, start=1):
            if v != '':
                g[(r, c)] = v
    return FakeSheet({'Replies': g})


REPLIES = [
    ['2026-10-13 10:00', 'Ann', 'Co', 'a@x.com', '', '', '', 'question'],
    ['2026-10-14 09:00', 'Ann', 'Co', 'A@X.com', '', '', '', 'yes'],          # same person: counted once
    ['2026-10-14 11:00', 'Bob', 'Co', 'b@x.com', '', '', '', 'Later'],
    ['2026-10-14 12:00', 'Cy', 'Co', 'c@x.com', '', '', '', 'out of office'],  # not a conversation
    ['2026-10-15 01:00', 'Di', 'Co', '', '', '', '', 'yes'],                  # no email: nobody to count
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
        check('legend: Bench line', bl.LEGEND[4][0],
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
        res, out = quiet(bl.sync, apply=True, reply_client=replies_tab(REPLIES),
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
        check('New conversations: first qualifying reply per person', col['New conversations'],
              ['0', '1', '1', '0'])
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
        quiet(bl.sync, apply=True, reply_client=replies_tab(REPLIES), **kw(root, sheet, daily_enrollments()))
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

        # the reply sheet does not read: blank column, the sync still succeeds
        class Down(FakeSheet):
            def get(self, a1):
                raise SheetError('403 forbidden')
        res, out = quiet(bl.sync, apply=True, reply_client=Down(), **kw(root, sheet, daily_enrollments()))
        _, d = daily(sheet)
        check('reply sheet down: ok, New conversations blank, said', (res['ok'], {d[k]['New conversations'] for k in d},
              'New conversations left blank' in out), (True, {''}, True))
        res, out = quiet(bl.sync, reply_client=replies_tab(REPLIES), **kw(root, FakeSheet({'Batches': {}}),
                                                                          daily_enrollments()))
        check('dry run prints the Daily totals and writes nothing',
              ('New conversations 2' in out and 'would create the Daily tab' in out, res['daily']['range']),
              (True, 'Daily!A1:M16'))
    finally:
        shutil.rmtree(root, ignore_errors=True)


def test_daily_never_breaks_batches():
    print('Daily: a tab that cannot be created is said, the Batches write still stands')
    root = make_daily_repo()
    try:
        sheet = FakeSheet({'Batches': {}}, can_add=False)
        res, out = quiet(bl.sync, apply=True, strict=True, reply_client=replies_tab(REPLIES),
                         **kw(root, sheet, daily_enrollments()))
        check('ok, Batches written, Daily not', (res['ok'], 'Daily' in sheet.tabs,
                                                 any(a.startswith('Batches!A1') for a, _ in sheet.updates)),
              (True, False, True))
        check('...and it says so', 'Daily not written' in out, True)
        res, _ = quiet(bl.sync, apply=True, **kw(root, FakeSheet({'Batches': {}}), daily_enrollments()))
        check('a fake sheet with no helper: New conversations blank, no real read', res['daily']['conversations_error'],
              'no reply-sheet client')
    finally:
        shutil.rmtree(root, ignore_errors=True)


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
        check('a reply at 10-13 20:12 ET is a 10-14 conversation (London day)',
              bl._reply_day('2026-10-13 20:12'), date(2026, 10, 14))
        check('a reply at 10-14 14:53 ET stays 10-14', bl._reply_day('2026-10-14 14:53'), date(2026, 10, 14))
        check("Synced prints London time", bl.synced_text(now), '15 Oct 2026, 10:00')
    finally:
        bl.TZ = None


if __name__ == '__main__':
    for t in [test_lane_counting, test_statuses_and_numbers, test_attribution_rows,
              test_setup_seed_formulas_and_rerun, test_adjust_persists, test_failures_and_interval,
              test_dates_are_real_dates, test_same_rows_on_a_fresh_clone, test_attribution_by_dispatch_window,
              test_dry_dispatch_note, test_future_day_kept, test_adjustments_never_lost,
              test_verify_never_silently_ok, test_lane_rows_by_label, test_seed_through,
              test_people_found_by_membership, test_not_sent_and_spend_fixes, test_daily_tab,
              test_daily_never_breaks_batches, test_fixed_zone]:
        t()
    print(f'\n{len(FAILURES)} failing check(s)' if FAILURES else '\nall batch_log checks passed')
    sys.exit(1 if FAILURES else 0)
