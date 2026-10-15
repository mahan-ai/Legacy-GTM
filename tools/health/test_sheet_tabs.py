"""Offline tests for sheet_tabs.py (the Prospecting tab):

    python3 -m tools.health.test_sheet_tabs

Two kinds of check, no network:
1. The request list itself: it builds, the tab goes to index 0, every Daily
   lookup is a MATCH on a Contract 2 header name, and no request touches
   another tab's cells except hiding Daily.
2. The numbers: a small evaluator for the formula subset the tab uses
   (SUMIFS, MAXIFS, OFFSET, FILTER, SCAN, MAP, LAMBDA, TEXT, ...) runs every
   card cell over a fake Daily tab whose columns are in a DIFFERENT order
   than the contract lists them, and compares each card with the same number
   worked out in plain Python. It proves the formulas compute what the spec
   says; it cannot prove Google renders them (that was checked against
   Google's function docs, see tools/health/CLAUDE.md).
"""
from __future__ import annotations

import io
import json
import re
from contextlib import redirect_stdout
from datetime import date, timedelta
from decimal import ROUND_HALF_UP, Decimal

from tools.health import sheet_tabs as st

FAILURES: list[str] = []
OLD_ID, DAILY_ID = 555, 777

# Contract 2, copied from the build spec on purpose (not from sheet_tabs), so a
# typo in the module's header table fails here.
CONTRACT_2 = ['Date', 'People contacted', 'Emails sent', 'Accounts used', 'Accounts selected', 'People found',
              'Contacted at searched accounts', 'Accounts reached to date', 'In-ICP accounts',
              'Accounts never picked', 'Never picked 51-250', 'Never picked 11-50', 'New conversations']


def check(label, got, want):
    ok = got == want
    print(f"  {'PASS' if ok else 'FAIL'}  {label}" + ('' if ok else f'\n        got  {got!r}\n        want {want!r}'))
    if not ok:
        FAILURES.append(label)


def near(label, got, want, tol=1e-9):
    ok = isinstance(got, (int, float)) and abs(got - want) <= tol
    print(f"  {'PASS' if ok else 'FAIL'}  {label}" + ('' if ok else f'\n        got  {got!r}\n        want {want!r}'))
    if not ok:
        FAILURES.append(label)


def walk(node):
    """Every dict inside a request, depth first."""
    if isinstance(node, dict):
        yield node
        for v in node.values():
            yield from walk(v)
    elif isinstance(node, list):
        for v in node:
            yield from walk(v)


def formulas(reqs):
    out = []
    for r in reqs:
        for d in walk(r):
            if 'formulaValue' in d:
                out.append(d['formulaValue'])
            if 'userEnteredValue' in d and isinstance(d['userEnteredValue'], str) and d['userEnteredValue'].startswith('='):
                out.append(d['userEnteredValue'])
    return out


# ------------------------------------------------------------------- 1. the request list

def test_builds():
    print('the request list builds')
    reqs = st.prospecting_requests(OLD_ID, DAILY_ID)
    check('serialises to JSON', bool(json.dumps(reqs)), True)
    check('first: delete the old Prospecting tab', reqs[0], {'deleteSheet': {'sheetId': OLD_ID}})
    add = reqs[1]['addSheet']['properties']
    check('then add it back', (add['title'], add['sheetId']), (st.TAB, st.TAB_ID))
    check('as the FIRST tab (index 0)', add['index'], 0)
    check('gridlines hidden', add['gridProperties']['hideGridlines'], True)
    check('time zone Europe/London', [r for r in reqs if 'updateSpreadsheetProperties' in r],
          [{'updateSpreadsheetProperties': {'properties': {'timeZone': 'Europe/London'}, 'fields': 'timeZone'}}])
    check('one addSheet, one deleteSheet', (sum('addSheet' in r for r in reqs), sum('deleteSheet' in r for r in reqs)),
          (1, 1))
    fresh = st.prospecting_requests(None, None)
    check('no old tab: nothing deleted', any('deleteSheet' in r for r in fresh), False)
    check('no Daily: nothing hidden', any('updateSheetProperties' in r for r in fresh), False)
    check('six cards', len(st.prospecting_cards(st.Helpers())[0]), 6)
    check('card labels', [c['label'] for c in st.prospecting_cards(st.Helpers())[0]],
          ['CONVERSATIONS · GOAL 100 BY 31 DEC', 'DAYS OF ACCOUNTS LEFT', 'PEOPLE CONTACTED · YOUR DATES',
           'ACCOUNTS REACHED · % OF IN-ICP', 'BREAK-THROUGH % · OF PEOPLE FOUND',
           'CONVERSATIONS PER 100 EMAILS · YOUR DATES'])
    text = json.dumps(reqs, ensure_ascii=False)
    check('no SAMPLE NUMBERS banner', 'SAMPLE' in text, False)
    check('Money/Deliverability link the mock tabs', ('#gid=910002' in text, '#gid=910003' in text, '#gid=910001' in text),
          (True, True, False))
    dv = [r['setDataValidation']['rule']['condition'] for r in reqs if 'setDataValidation' in r]
    check('preset dropdown', [v['userEnteredValue'] for v in dv[0]['values']],
          ['Last 7 days', 'Last 14 days', 'Last 30 days', 'This month', 'Last month', 'All time', 'Custom'])


def test_daily_by_header_name():
    print('every Daily lookup is a MATCH on a Contract 2 header name')
    reqs = st.prospecting_requests(OLD_ID, DAILY_ID)
    fs = formulas(reqs)
    names = set()
    for f in fs:
        names |= set(re.findall(r'MATCH\("([^"]+)",Daily!\$1:\$1,0\)', f))
    check('module headers are Contract 2 headers', sorted(set(st.DAILY_HEADERS.values()) - set(CONTRACT_2)), [])
    check('every MATCH names a Contract 2 header (or Synced)', sorted(names - set(CONTRACT_2) - {'Synced'}), [])
    check('the cards use 11 Daily columns + Synced', len(names), 12)
    # every reference into Daily has one of four shapes: the header row, the
    # row under it (Synced value), the OFFSET origin, the tab's row count
    allowed = re.compile(r'Daily!(\$1:\$1|\$2:\$2|\$A\$2,0,|\$A:\$A\))')
    bad = [f[m.start():m.start() + 14] for f in fs for m in re.finditer('Daily!', f) if not allowed.match(f, m.start())]
    check('no Daily column is addressed by letter', bad, [])
    helpers = dict(helper_cells(reqs))
    offsets = {ref for f in fs for ref in re.findall(r'OFFSET\(Daily!\$A\$2,0,(\$N\$\d+)-1,', f)}
    check('every OFFSET column comes from a MATCH helper',
          sorted(r for r in offsets if not re.fullmatch(r'=MATCH\("[^"]+",Daily!\$1:\$1,0\)', helpers[r])), [])


def test_only_this_tab():
    print('no request touches another tab except hiding Daily')
    reqs = st.prospecting_requests(OLD_ID, DAILY_ID)
    other = []
    for r in reqs:
        kind = next(iter(r))
        ids = {d['sheetId'] for d in walk(r) if 'sheetId' in d}
        if kind == 'deleteSheet':
            ok = ids == {OLD_ID}
        elif kind == 'updateSheetProperties':
            ok = r == {'updateSheetProperties': {'properties': {'sheetId': DAILY_ID, 'hidden': True}, 'fields': 'hidden'}}
        elif kind == 'updateSpreadsheetProperties':
            ok = r[kind]['fields'] == 'timeZone'
        else:
            ok = ids == {st.TAB_ID}
        if not ok:
            other.append(kind)
    check('every other request is on Prospecting only', other, [])
    check('Daily is hidden exactly once', sum('updateSheetProperties' in r for r in reqs), 1)
    writes = [r for r in reqs if 'updateCells' in r]
    check('every cell write is on Prospecting', {r['updateCells']['start']['sheetId'] for r in writes}, {st.TAB_ID})


def test_formula_hygiene():
    print('formulas are well formed')
    reqs = st.prospecting_requests(OLD_ID, DAILY_ID)
    fs = formulas(reqs)
    unbalanced = []
    for f in fs:
        depth, quoted, ok = 0, False, True
        for ch in f:
            if ch == '"':
                quoted = not quoted
            elif not quoted and ch in '({':
                depth += 1
            elif not quoted and ch in ')}':
                depth -= 1
                ok = ok and depth >= 0
        if quoted or depth or not ok:
            unbalanced.append(f[:80])
    check('parentheses and quotes balance', unbalanced, [])
    check('no ASCII minus as a sign literal', [f[:60] for f in fs if '"-"' in f], [])
    bare = [f[:60] for f in fs if re.search(r'(?<![$!A-Za-z])[A-N]\d+\b', re.sub(r'"(?:[^"]|"")*"', '""', f))]
    check('local references are absolute', bare, [])
    helpers = dict(helper_cells(reqs))
    cf = [d['userEnteredValue'] for r in reqs if 'addConditionalFormatRule' in r for d in walk(r)
          if 'userEnteredValue' in d]
    shapes = [v for v in cf if not re.fullmatch(r'=\$N\$\d+="(red|amber|green)"', v)]
    check('every colour rule reads one helper cell', shapes, [])
    kinds = {helpers_name(reqs, re.search(r'\$N\$\d+', v).group(0)).split(':')[0] for v in cf}
    check('colour rules read only status/tone helpers', kinds, {'status', 'tone'})
    add = reqs[1]['addSheet']['properties']['gridProperties']
    check('helpers fit in the grid', len(helpers) <= add['rowCount'] and st.VALUE_COL < add['columnCount'], True)
    hidden = [r for r in reqs if r.get('updateDimensionProperties', {}).get('properties', {}).get('hiddenByUser')]
    check('helper columns M:N hidden', [(h['updateDimensionProperties']['range']['startIndex'],
                                         h['updateDimensionProperties']['range']['endIndex']) for h in hidden], [(12, 14)])


def test_border_last():
    print('each card border is drawn after its cells (a later write would wipe it)')
    reqs = st.prospecting_requests(OLD_ID, DAILY_ID)
    late = []
    for i, r in enumerate(reqs):
        if 'updateBorders' not in r:
            continue
        g = r['updateBorders']['range']
        for later in reqs[i + 1:]:
            k = next(iter(later))
            if k not in ('updateCells', 'repeatCell', 'mergeCells'):
                continue
            if k == 'updateCells':
                s = later[k]['start']
                rr, cc = s['rowIndex'], s['columnIndex']
                inside = g['startRowIndex'] <= rr < g['endRowIndex'] and g['startColumnIndex'] <= cc < g['endColumnIndex']
            else:
                h = later[k]['range']
                inside = (h['startRowIndex'] < g['endRowIndex'] and g['startRowIndex'] < h['endRowIndex']
                          and h['startColumnIndex'] < g['endColumnIndex'] and g['startColumnIndex'] < h['endColumnIndex'])
            if inside:
                late.append((i, k))
    check('no write lands inside a border after it', late, [])


class FakeClient:
    def __init__(self, tabs, header=None, fail=None):
        self._tabs, self.header, self.fail, self.sent = tabs, header, fail, []

    def tabs(self):
        if self.fail:
            raise st.sh.SheetError(self.fail)
        return list(self._tabs)

    def tab_id(self, title):
        return {st.TAB: OLD_ID, st.DAILY: DAILY_ID}[title]

    def get(self, a1):
        assert a1 == 'Daily!1:1', a1
        return [self.header] if self.header else []

    def batch(self, reqs):
        self.sent.append(reqs)
        return f'applied {len(reqs)} requests'


def run(client, apply):
    buf = io.StringIO()
    with redirect_stdout(buf):
        code = st.run(client, apply=apply)
    return code, buf.getvalue()


def test_cli():
    print('dry run prints the summary; --apply refuses without a complete Daily')
    full = CONTRACT_2 + ['', 'Synced']
    c = FakeClient(['Campaigns', 'Oct 2026', 'Batches', 'Daily', 'Prospecting'], full)
    code, out = run(c, apply=False)
    check('dry run exits 0', code, 0)
    check('dry run sends nothing', c.sent, [])
    check('prints the request count', bool(re.search(r'requests\s+\d+ in one gsheets batch call', out)), True)
    check('says it replaces the current tab', 'replaces the current tab' in out, True)
    check('all headers found', '12 of 12 found' in out, True)
    c = FakeClient(['Campaigns', 'Batches'])
    code, out = run(c, apply=False)
    check('dry run without Daily still exits 0', code, 0)
    check('...and says Daily is missing', 'MISSING' in out, True)
    code, out = run(c, apply=True)
    check('--apply without Daily refuses', (code, c.sent), (1, []))
    check('...and says to sync first', 'batch_log.py sync --apply' in out, True)
    c = FakeClient(['Batches', 'Daily'], [h for h in full if h != 'Accounts used'])
    code, out = run(c, apply=True)
    check('--apply with a missing header refuses', (code, c.sent, 'Accounts used' in out), (1, [], True))
    c = FakeClient(['Batches', 'Daily'], full)
    code, out = run(c, apply=True)
    check('--apply sends ONE batch', len(c.sent), 1)
    check('...the same list the dry run builds', c.sent[0], st.prospecting_requests(None, DAILY_ID))
    c = FakeClient([], fail='gsheets tabs failed')
    code, out = run(c, apply=True)
    check('unreadable sheet: --apply refuses', (code, c.sent), (1, []))


# ------------------------------------------------------------------- 2. the numbers

class Err(str):
    pass


NA, DIV0, VALUE, REF = Err('#N/A'), Err('#DIV/0!'), Err('#VALUE!'), Err('#REF!')
EPOCH = date(1899, 12, 30)


def serial(d: date) -> float:
    return float((d - EPOCH).days)


class Ref:
    def __init__(self, sheet, r0, c0, r1, c1):
        self.sheet, self.r0, self.c0, self.r1, self.c1 = sheet, r0, c0, r1, c1


class Lam:
    def __init__(self, names, body, env):
        self.names, self.body, self.env = names, body, env


TOKEN = re.compile(r'\s*(?:(?P<str>"(?:[^"]|"")*")|(?P<ref>(?:[A-Za-z]+!)?(?:\$[A-Z]+\$\d+|\$[A-Z]+:\$[A-Z]+|\$\d+:\$\d+))'
                   r'|(?P<num>\d+(?:\.\d+)?)|(?P<id>[A-Za-z_][A-Za-z0-9_.]*)|(?P<op><=|>=|<>|[-+*/&=<>(),;{}%]))')


def tokenize(s):
    out, i = [], 0
    while i < len(s):
        if s[i:].strip() == '':
            break
        m = TOKEN.match(s, i)
        if not m:
            raise ValueError(f'cannot tokenize at {s[i:i + 20]!r}')
        kind = m.lastgroup
        out.append((kind, m.group(kind)))
        i = m.end()
    return out


class Parser:
    def __init__(self, s):
        self.t, self.i = tokenize(s), 0

    def peek(self):
        return self.t[self.i] if self.i < len(self.t) else (None, None)

    def take(self, v=None):
        tok = self.peek()
        if v is not None and tok[1] != v:
            raise ValueError(f'expected {v}, got {tok}')
        self.i += 1
        return tok

    def parse(self):
        e = self.cmp()
        if self.i != len(self.t):
            raise ValueError(f'trailing tokens {self.t[self.i:]}')
        return e

    def cmp(self):
        a = self.cat()
        while self.peek()[1] in ('=', '<>', '<', '>', '<=', '>='):
            op = self.take()[1]
            a = ('bin', op, a, self.cat())
        return a

    def cat(self):
        a = self.add()
        while self.peek()[1] == '&':
            self.take()
            a = ('bin', '&', a, self.add())
        return a

    def add(self):
        a = self.mul()
        while self.peek()[1] in ('+', '-'):
            op = self.take()[1]
            a = ('bin', op, a, self.mul())
        return a

    def mul(self):
        a = self.unary()
        while self.peek()[1] in ('*', '/'):
            op = self.take()[1]
            a = ('bin', op, a, self.unary())
        return a

    def unary(self):
        if self.peek()[1] in ('-', '+'):
            op = self.take()[1]
            e = self.unary()
            return ('neg', e) if op == '-' else e
        e = self.primary()
        if self.peek()[1] == '%':
            self.take()
            e = ('bin', '/', e, ('num', 100.0))
        return e

    def primary(self):
        kind, v = self.take()
        if kind == 'num':
            return ('num', float(v))
        if kind == 'str':
            return ('str', v[1:-1].replace('""', '"'))
        if kind == 'ref':
            return ('ref', v)
        if v == '(':
            e = self.cmp()
            self.take(')')
            return e
        if v == '{':
            rows, row = [], [self.cmp()]
            while self.peek()[1] in (',', ';'):
                sep = self.take()[1]
                if sep == ';':
                    rows.append(row)
                    row = []
                row.append(self.cmp())
            rows.append(row)
            self.take('}')
            return ('arr', rows)
        if kind == 'id':
            if self.peek()[1] == '(':
                self.take()
                args = []
                if self.peek()[1] != ')':
                    args.append(self.cmp())
                    while self.peek()[1] == ',':
                        self.take()
                        args.append(self.cmp())
                self.take(')')
                return ('call', v.upper(), args)
            if v.upper() in ('TRUE', 'FALSE'):
                return ('bool', v.upper() == 'TRUE')
            return ('name', v)
        raise ValueError(f'unexpected {kind} {v}')


def col_index(letters):
    n = 0
    for ch in letters:
        n = n * 26 + ord(ch) - 64
    return n - 1


def flat(v):
    return [x for row in v for x in row] if isinstance(v, list) else [v]


def is_num(x):
    return isinstance(x, float) and not isinstance(x, bool)


def num(x):
    if isinstance(x, Err):
        return x
    if x is None:
        return 0.0
    if isinstance(x, bool):
        return 1.0 if x else 0.0
    if is_num(x):
        return x
    try:
        return float(x)
    except ValueError:
        return VALUE


def text(x):
    if x is None:
        return ''
    if isinstance(x, bool):
        return 'TRUE' if x else 'FALSE'
    if is_num(x):
        return str(int(x)) if x == int(x) else repr(x)
    return x


def rnd(x, dp=0):
    q = Decimal(1).scaleb(-dp)
    return float(Decimal(repr(abs(x))).quantize(q, rounding=ROUND_HALF_UP)) * (1 if x >= 0 else -1)


def fmt_text(x, pattern):
    if not is_num(x):
        return text(x)
    if pattern == '#,##0':
        return f'{int(rnd(x)):,}'
    if pattern == '0':
        return str(int(rnd(x)))
    if pattern == '0.0':
        return f'{rnd(x, 1):.1f}'
    if pattern == '0%':
        return f'{int(rnd(x * 100))}%'
    if pattern == '0.0#':
        s = f'{rnd(x, 2):.2f}'
        return s[:-1] if s.endswith('0') else s
    if pattern == 'd mmm yyyy, hh:mm':
        d = EPOCH + timedelta(days=x)
        return f'{d.day} {d:%b %Y, %H:%M}'
    raise ValueError(f'TEXT pattern {pattern!r} not modelled')


def compare(a, b, op):
    a = '' if a is None and isinstance(b, str) else (0.0 if a is None else a)
    b = '' if b is None and isinstance(a, str) else (0.0 if b is None else b)
    if isinstance(a, bool):
        a = 1.0 if a else 0.0
    if isinstance(b, bool):
        b = 1.0 if b else 0.0
    if isinstance(a, str) and isinstance(b, str):
        a, b = a.lower(), b.lower()
    elif isinstance(a, str) != isinstance(b, str):        # numbers sort before text
        a, b = (1, 0) if isinstance(a, str) else (0, 1)
    return {'=': a == b, '<>': a != b, '<': a < b, '>': a > b, '<=': a <= b, '>=': a >= b}[op]


def crit_match(cell, crit):
    if is_num(crit):
        return is_num(cell) and cell == crit
    m = re.match(r'(<=|>=|<>|<|>|=)?(.*)$', crit, re.S)
    op, rhs = m.group(1) or '=', m.group(2)
    if rhs == '':
        blank = cell is None or cell == ''
        return not blank if op == '<>' else blank
    try:
        v = float(rhs)
    except ValueError:
        return compare(cell, rhs, op) if isinstance(cell, str) else op == '<>'
    return is_num(cell) and compare(cell, v, op)


class Book:
    """Prospecting (the built cells) + Daily (a 2D list, row 0 = headers)."""

    def __init__(self, reqs, daily, today, overrides=None, daily_rows=1000, daily_cols=26):
        self.cells = {}
        for r in reqs:
            if 'updateCells' not in r:
                continue
            s = r['updateCells']['start']
            for i, row in enumerate(r['updateCells']['rows']):
                for j, v in enumerate(row['values']):
                    ev = v.get('userEnteredValue')
                    if ev:
                        self.cells[(s['rowIndex'] + i, s['columnIndex'] + j)] = ev.get('formulaValue', ev.get('stringValue'))
        for k, v in (overrides or {}).items():
            self.cells[k] = v
        self.daily = [list(r) + [None] * (daily_cols - len(r)) for r in daily]
        self.daily += [[None] * daily_cols for _ in range(daily_rows - len(self.daily))]
        self.size = {'Daily': (daily_rows, daily_cols), None: (200, 14)}
        self.today, self.memo = serial(today), {}

    def value(self, r, c):
        if (r, c) in self.memo:
            return self.memo[(r, c)]
        raw = self.cells.get((r, c))
        if isinstance(raw, str) and raw.startswith('='):
            self.memo[(r, c)] = REF                      # cycle guard
            v = self.deref(self.ev(Parser(raw[1:]).parse(), {}))
        elif isinstance(raw, (int, float)) and not isinstance(raw, bool):
            v = float(raw)
        else:
            v = raw
        self.memo[(r, c)] = v
        return v

    def a1(self, a1):
        return self.value(*a1_rc(a1))

    def ref(self, text_):
        sheet, _, part = text_.rpartition('!')
        sheet = sheet or None
        rows, cols = self.size[sheet]
        m = re.fullmatch(r'\$([A-Z]+)\$(\d+)', part)
        if m:
            r, c = int(m.group(2)) - 1, col_index(m.group(1))
            return Ref(sheet, r, c, r, c)
        m = re.fullmatch(r'\$([A-Z]+):\$([A-Z]+)', part)
        if m:
            return Ref(sheet, 0, col_index(m.group(1)), rows - 1, col_index(m.group(2)))
        m = re.fullmatch(r'\$(\d+):\$(\d+)', part)
        return Ref(sheet, int(m.group(1)) - 1, 0, int(m.group(2)) - 1, cols - 1)

    def deref(self, v):
        if not isinstance(v, Ref):
            return v
        rows, cols = self.size[v.sheet]
        if v.r0 < 0 or v.c0 < 0 or v.r1 >= rows or v.c1 >= cols:
            return REF
        get = (lambda r, c: self.daily[r][c]) if v.sheet == 'Daily' else self.value
        out = [[get(r, c) for c in range(v.c0, v.c1 + 1)] for r in range(v.r0, v.r1 + 1)]
        return out[0][0] if len(out) == 1 and len(out[0]) == 1 else out

    def arr(self, v):
        v = self.deref(v)
        return v if isinstance(v, list) else [[v]]

    def ev(self, n, env):
        k = n[0]
        if k in ('num', 'str', 'bool'):
            return n[1]
        if k == 'ref':
            return self.ref(n[1])
        if k == 'name':
            if n[1] in env:
                return env[n[1]]
            raise ValueError(f'unknown name {n[1]}')
        if k == 'arr':
            return [[self.deref(self.ev(x, env)) for x in row] for row in n[1]]
        if k == 'neg':
            return self.elementwise(lambda a: num(a) if isinstance(num(a), Err) else -num(a), self.ev(n[1], env))
        if k == 'bin':
            return self.binary(n[1], self.deref(self.ev(n[2], env)), self.deref(self.ev(n[3], env)))
        if k == 'call':
            return self.call(n[1], n[2], env)
        raise ValueError(k)

    def elementwise(self, f, v):
        v = self.deref(v)
        return [[f(x) for x in row] for row in v] if isinstance(v, list) else f(v)

    def binary(self, op, a, b):
        if isinstance(a, list) or isinstance(b, list):
            A, B = (a if isinstance(a, list) else None), (b if isinstance(b, list) else None)
            shape = A or B
            return [[self.binary(op, A[i][j] if A else a, B[i][j] if B else b) for j in range(len(shape[0]))]
                    for i in range(len(shape))]
        for x in (a, b):
            if isinstance(x, Err):
                return x
        if op == '&':
            return text(a) + text(b)
        if op in ('=', '<>', '<', '>', '<=', '>='):
            return compare(a, b, op)
        x, y = num(a), num(b)
        for z in (x, y):
            if isinstance(z, Err):
                return z
        if op == '+':
            return x + y
        if op == '-':
            return x - y
        if op == '*':
            return x * y
        if y == 0:
            return DIV0
        return x / y

    def call(self, name, args, env):
        E = lambda i: self.deref(self.ev(args[i], env))       # noqa: E731
        if name == 'IF':
            c = E(0)
            if isinstance(c, Err):
                return c
            return E(1) if compare(c, False, '<>') else (E(2) if len(args) > 2 else False)
        if name == 'IFERROR':
            v = E(0)
            if isinstance(v, list):
                alt = E(1)
                return [[alt if isinstance(x, Err) else x for x in row] for row in v]
            return E(1) if isinstance(v, Err) else v
        if name == 'SWITCH':
            v = E(0)
            i = 1
            while i + 1 < len(args):
                if compare(v, E(i), '='):
                    return E(i + 1)
                i += 2
            return E(i) if i < len(args) else NA
        if name == 'LAMBDA':
            return Lam([a[1] for a in args[:-1]], args[-1], env)
        if name == 'OFFSET':
            base = self.ev(args[0], env)
            dr, dc, h, w = (int(num(E(i))) for i in range(1, 5))
            return Ref(base.sheet, base.r0 + dr, base.c0 + dc, base.r0 + dr + h - 1, base.c0 + dc + w - 1)
        if name == 'ROWS':
            r = self.ev(args[0], env)
            return float(r.r1 - r.r0 + 1)
        vals = [self.deref(self.ev(a, env)) for a in args]
        for v in vals:
            if isinstance(v, Err) and name not in ('ISNUMBER',):
                return v
        if name == 'TODAY':
            return self.today
        if name == 'DATE':
            return serial(date(*(int(v) for v in vals)))
        if name == 'EOMONTH':
            d = EPOCH + timedelta(days=vals[0])
            m = d.year * 12 + d.month - 1 + int(vals[1]) + 1
            return serial(date(m // 12, m % 12 + 1, 1) - timedelta(days=1))
        if name in ('SUM', 'MIN', 'MAX', 'COUNT'):
            xs = [x for v in vals for x in flat(v) if is_num(x)]
            if name == 'COUNT':
                return float(len(xs))
            if name == 'SUM':
                return float(sum(xs))
            return (min if name == 'MIN' else max)(xs) if xs else 0.0
        if name == 'ROUND':
            return rnd(num(vals[0]), int(vals[1]) if len(vals) > 1 else 0)
        if name == 'ABS':
            return abs(num(vals[0]))
        if name == 'N':
            return vals[0] if is_num(vals[0]) else (1.0 if vals[0] is True else 0.0)
        if name == 'ISNUMBER':
            return is_num(vals[0])
        if name in ('OR', 'AND'):
            bs = [compare(x, False, '<>') for v in vals for x in flat(v)]
            return any(bs) if name == 'OR' else all(bs)
        if name == 'TEXT':
            return fmt_text(vals[0], vals[1])
        if name == 'MATCH':
            hay = flat(vals[1])
            for i, x in enumerate(hay):
                if x is not None and compare(x, vals[0], '='):
                    return float(i + 1)
            return NA
        if name == 'INDEX':
            a = vals[0] if isinstance(vals[0], list) else [[vals[0]]]
            if len(vals) == 2 and len(a) == 1:
                i = int(vals[1]) - 1
                return a[0][i] if 0 <= i < len(a[0]) else REF
            return a[int(vals[1]) - 1][int(vals[2]) - 1 if len(vals) > 2 else 0]
        if name in ('SUMIFS', 'COUNTIFS', 'MAXIFS'):
            target = flat(vals[0]) if name != 'COUNTIFS' else None
            pairs = vals[1:] if name != 'COUNTIFS' else vals
            n = len(flat(pairs[0]))
            hit = [all(crit_match(flat(pairs[k])[i], pairs[k + 1]) for k in range(0, len(pairs), 2)) for i in range(n)]
            if name == 'COUNTIFS':
                return float(sum(hit))
            xs = [target[i] for i in range(n) if hit[i] and is_num(target[i])]
            return float(sum(xs)) if name == 'SUMIFS' else (max(xs) if xs else 0.0)
        if name == 'FILTER':
            rows = vals[0]
            keep = [i for i in range(len(rows)) if all(compare(flat(c)[i], False, '<>') for c in vals[1:])]
            return [rows[i] for i in keep] if keep else NA
        if name == 'SCAN':
            acc, out = vals[0], []
            lam = vals[2]
            for row in self.arr(vals[1]):
                out.append([])
                for x in row:
                    acc = self.apply(lam, [acc, x])
                    out[-1].append(acc)
            return out
        if name == 'MAP':
            lam = vals[-1]
            return [[self.apply(lam, [x]) for x in row] for row in self.arr(vals[0])]
        if name == 'SEQUENCE':
            r, c, s0, step = (list(vals) + [1.0, 1.0, 1.0])[:4]
            return [[s0 + step * (i * int(c) + j) for j in range(int(c))] for i in range(int(r))]
        if name == 'ARRAYFORMULA':
            return vals[0]
        if name == 'SPARKLINE':
            return ('SPARKLINE', [x for x in flat(vals[0])], vals[1])
        if name == 'HYPERLINK':
            return vals[1]
        raise ValueError(f'function {name} not modelled')

    def apply(self, lam, xs):
        env = dict(lam.env)
        env.update(zip(lam.names, xs))
        return self.deref(self.ev(lam.body, env))


def a1_rc(a1):
    m = re.fullmatch(r'\$?([A-Z]+)\$?(\d+)', a1)
    return int(m.group(2)) - 1, col_index(m.group(1))


# The fake Daily: Oct 1-15. Columns deliberately NOT in contract order, with
# the Synced pair somewhere else, so a lookup by letter would read the wrong one.
DAYS = [date(2026, 10, 1) + timedelta(days=i) for i in range(15)]
DATA = {
    'People contacted': [5, 0, 0, 0, 0, 0, 40, 269, 41, 0, 118, 96, 48, 60, 70],
    'Emails sent': [5, 0, 0, 0, 0, 0, 30, 200, 30, 0, 90, 80, 40, 50, 55],
    'Accounts used': [0, 0, 0, 0, 0, 0, 25, 50, 25, 0, 50, 25, 25, 30, 20],
    'Accounts selected': [0, 0, 0, 0, 0, 0, 25, 50, 25, 0, 40, 25, 24, 30, 25],
    'People found': [0, 0, 0, 0, 0, 0, 150, 300, 140, 0, 320, 150, 140, 160, 110],
    'Contacted at searched accounts': [0, 0, 0, 0, 0, 0, 40, 260, 41, 0, 110, 90, 45, 58, 66],
    'Accounts reached to date': [0, 0, 0, 0, 0, 0, 24, 70, 93, 93, 140, 162, 185, 213, 231],
    'In-ICP accounts': [1934] * 14 + [1940],
    'Accounts never picked': [700, 700, 700, 700, 700, 700, 675, 625, 600, 600, 550, 525, 500, 470, 450],
    'Never picked 51-250': [350] * 15,
    'Never picked 11-50': [350] * 15,
    'New conversations': [0, 0, 0, 0, 0, 0, 0, 1, 0, 0, 2, 1, 0, 1, 2],
}
ORDER = ['New conversations', 'Date', 'Accounts never picked', 'Emails sent', 'In-ICP accounts', 'People found',
         'Never picked 11-50', 'Accounts used', 'Contacted at searched accounts', 'People contacted',
         'Accounts reached to date', 'Never picked 51-250', 'Accounts selected']
TODAY = date(2026, 10, 15)


def daily_tab(data=DATA, days=DAYS, synced='15 Oct 2026, 14:02'):
    head = ORDER + [None, 'Synced']
    rows = [head]
    for i, d in enumerate(days):
        row = [serial(d) if h == 'Date' else (None if data[h][i] is None else float(data[h][i])) for h in ORDER]
        rows.append(row + [None, synced if i == 0 else None])
    return rows


def card_cells(i):
    """(label, pill, big, row1 label, row1 value, row2 label, row2 value, chart, stripe) positions of card i."""
    row = st.TOP + (i // 2) * (len(st.CARD_ROWS) + 1)
    s = st.LEFT if i % 2 == 0 else st.RIGHT
    c1, c2, c3 = s + 1, s + 2, s + 3
    return dict(label=(row + 1, c1), pill=(row + 1, c3), big=(row + 2, c1), l1=(row + 3, c1), v1=(row + 3, c2),
                l2=(row + 4, c1), v2=(row + 4, c2), chart=(row + 2, c3), stripe=(row, s), r1=(row + 3, c2),
                r2=(row + 4, c2))


def tone_of(reqs, book, rc):
    """The colour the conditional-format rules give cell rc ('ink' when none fires)."""
    for r in reqs:
        rule = r.get('addConditionalFormatRule', {}).get('rule')
        if not rule:
            continue
        g = rule['ranges'][0]
        if g['startRowIndex'] <= rc[0] < g['endRowIndex'] and g['startColumnIndex'] <= rc[1] < g['endColumnIndex']:
            f = rule['booleanRule']['condition']['values'][0]['userEnteredValue']
            ref, tone = re.fullmatch(r'=(\$N\$\d+)="(\w+)"', f).groups()
            if book.a1(ref) == tone:
                return tone
    return 'ink'


def helper_cells(reqs):
    for r in reqs:
        u = r.get('updateCells')
        if u and u['start']['columnIndex'] == st.NAME_COL:
            for i, row in enumerate(u['rows']):
                yield f'$N${i + 1}', row['values'][1]['userEnteredValue']['formulaValue']


def helpers_name(reqs, ref):
    for r in reqs:
        u = r.get('updateCells')
        if u and u['start']['columnIndex'] == st.NAME_COL:
            return u['rows'][int(ref.split('$')[-1]) - 1]['values'][0]['userEnteredValue']['stringValue']


def view(book, reqs):
    out = []
    for i in range(6):
        p = card_cells(i)
        out.append({k: book.value(*rc) for k, rc in p.items() if k not in ('stripe', 'r1', 'r2')}
                   | {'stripe': tone_of(reqs, book, p['stripe']), 'pill_tone': tone_of(reqs, book, p['pill']),
                      't1': tone_of(reqs, book, p['r1']), 't2': tone_of(reqs, book, p['r2'])})
    return out


# plain-Python versions of each number, over DATA, to compare against
def col(h):
    return dict(zip(DAYS, DATA[h]))


def span(h, lo, hi):
    return sum(v for d, v in col(h).items() if lo <= d <= hi)


def newest(h, day):
    vs = [(d, v) for d, v in col(h).items() if d <= day and v is not None]
    return max(vs)[1] if vs else None


def signed(x, pattern='#,##0'):
    s = fmt_text(abs(float(x)), pattern)
    r = {'#,##0': 0, '0': 0, '0.0': 1, '0%': 2, '0.0#': 2}[pattern]
    return ('\u2212' if rnd(x, r) < 0 else '+' if rnd(x, r) > 0 else '') + s


def test_numbers_last_7_days():
    print('every card over a fake Daily (columns shuffled), Last 7 days, today 15 Oct')
    reqs = st.prospecting_requests(OLD_ID, DAILY_ID)
    book = Book(reqs, daily_tab(), TODAY)
    v = view(book, reqs)
    lo, hi = TODAY - timedelta(days=6), TODAY
    plo, phi = lo - timedelta(days=7), lo - timedelta(days=1)
    check('subtitle reads the Synced cell by name', book.value(2, 2), 'As of 15 Oct 2026, 14:02 · updates after every batch')

    # 1. conversations
    conv = sum(DATA['New conversations'])
    pace = rnd(100 * min(max((TODAY - date(2026, 10, 7)).days, 0), 85) / 85, 1)
    c = v[0]
    check('1 big = all conversations', c['big'], float(conv))
    check('1 pace label', c['l1'], f'vs pace today ({pace:.1f})')
    check('1 vs pace (anchor: 7 vs 9.4)', c['v1'], '\u22122.4')
    check('1 in your dates', c['v2'], signed(span('New conversations', lo, hi)))
    check('1 behind pace: red stripe + pill', (c['stripe'], c['pill'], c['pill_tone'], c['t1']),
          ('red', 'BEHIND PACE', 'red', 'red'))
    running = {d: sum(v_ for d_, v_ in col('New conversations').items() if d_ <= d) for d in DAYS}
    check('1 chart = running total over the range', c['chart'][1], [float(running[d]) for d in DAYS if lo <= d <= hi])

    # 2. days of accounts left
    never = newest('Accounts never picked', TODAY)
    burn = span('Accounts used', TODAY - timedelta(days=6), TODAY) / 7
    left = rnd(never / burn)
    then = rnd(newest('Accounts never picked', TODAY - timedelta(days=7))
               / (span('Accounts used', TODAY - timedelta(days=13), TODAY - timedelta(days=7)) / 7))
    c = v[1]
    check('2 big = never / burn', c['big'], left)
    check('2 anchor: 450 / 25 a day = 18', c['big'], 18.0)
    check('2 vs 7 days ago', c['v1'], signed(left - then) + ' days')
    check('2 accounts used per day', c['v2'], f'≈{int(rnd(burn))}')
    check('2 amber + WATCH under 21 days', (c['stripe'], c['pill'], c['t1']), ('amber', 'WATCH', 'red'))
    check('2 chart = never picked over the range', c['chart'][1],
          [float(x) for d, x in col('Accounts never picked').items() if lo <= d <= hi])

    # 3. people contacted
    pc, pcp = span('People contacted', lo, hi), span('People contacted', plo, phi)
    c = v[2]
    check('3 big', c['big'], float(pc))
    check('3 label says the range length', c['l1'], 'vs previous 7 days')
    check('3 vs previous', c['v1'], f'{signed((pc - pcp) / pcp, "0%")} ({signed(pc - pcp)})')
    check('3 anchor', c['v1'], '+40% (+124)')
    near('3 per account', c['v2'], span('Contacted at searched accounts', lo, hi) / span('Accounts selected', lo, hi))
    check('3 green when up', (c['stripe'], c['t1'], c['pill']), ('green', 'green', None))
    check('3 chart = per day', c['chart'][1], [float(x) for d, x in col('People contacted').items() if lo <= d <= hi])

    # 4. accounts reached
    reached, icp = newest('Accounts reached to date', TODAY), newest('In-ICP accounts', TODAY)
    pts = rnd(100 * (reached / icp - newest('Accounts reached to date', TODAY - timedelta(days=7)) / icp))
    c = v[3]
    near('4 big = reached / In-ICP', c['big'], reached / icp)
    check('4 vs 7 days ago', c['v1'], signed(pts, '0') + ' pts')
    check('4 accounts reached', c['v2'], '231 of 1,940')
    check('4 green', (c['stripe'], c['t1']), ('green', 'green'))
    check('4 chart = daily %', [round(x, 9) for x in c['chart'][1]],
          [round(col('Accounts reached to date')[d] / col('In-ICP accounts')[d], 9) for d in DAYS if lo <= d <= hi])

    # 5. break-through
    sc, pf = span('Contacted at searched accounts', DAYS[0], TODAY), span('People found', DAYS[0], TODAY)
    t = TODAY - timedelta(days=7)
    pts5 = rnd(100 * (sc / pf - span('Contacted at searched accounts', DAYS[0], t) / span('People found', DAYS[0], t)))
    c = v[4]
    near('5 big = contacted at searched / found', c['big'], sc / pf)
    check('5 vs 7 days ago', c['v1'], signed(pts5, '0') + ' pts')
    check('5 anchor: down 18 pts', c['v1'], '\u221218 pts')
    check('5 people contacted', c['v2'], '710 of 1,470')
    check('5 red text when down, stripe stays green', (c['stripe'], c['t1']), ('green', 'red'))
    cum = [(span('Contacted at searched accounts', DAYS[0], d), span('People found', DAYS[0], d)) for d in DAYS]
    check('5 chart = cumulative ratio', [round(x, 9) for x in c['chart'][1]],
          [round(a / b if b else 0, 9) for (a, b), d in zip(cum, DAYS) if lo <= d <= hi])

    # 6. conversations per 100 emails
    rate = 100 * span('New conversations', lo, hi) / span('Emails sent', lo, hi)
    prev = 100 * span('New conversations', plo, phi) / span('Emails sent', plo, phi)
    c = v[5]
    near('6 big', c['big'], rate)
    check('6 vs previous', c['v1'], signed(rate - prev, '0.0#'))
    check('6 target', c['v2'], 0.22)
    check('6 above target: green', (c['stripe'], c['pill'], c['pill_tone']), ('green', 'ABOVE TARGET', 'green'))
    weeks = []
    for k in range(5, -1, -1):
        a, b = hi - timedelta(days=7 * k + 6), hi - timedelta(days=7 * k)
        e = span('Emails sent', a, b)
        weeks.append(100 * span('New conversations', a, b) / e if e else 0.0)
    check('6 chart = 6 weekly rates ending To', [round(x, 9) for x in c['chart'][1]], [round(x, 9) for x in weeks])
    check('6 chart has 6 bars', len(c['chart'][1]), 6)


def test_presets():
    print('the date selector: presets, custom (swapped), last month, all time')
    reqs = st.prospecting_requests(OLD_ID, DAILY_ID)
    sel = (st.SEL_ROW, 2)

    def with_(preset, frm=None, to=None, today=TODAY):
        o = {sel: preset}
        if frm:
            o[(st.SEL_ROW, 3)] = serial(frm)
        if to:
            o[(st.SEL_ROW, 4)] = serial(to)
        b = Book(reqs, daily_tab(), today, o)
        return b, view(b, reqs)

    b, v = with_('All time')
    check('All time: people contacted = everything', v[2]['big'], float(sum(DATA['People contacted'])))
    check('All time: nothing before, so a bare +N', v[2]['v1'], signed(sum(DATA['People contacted'])))
    check('All time: label', v[2]['l1'], 'vs previous 15 days')
    b, v = with_('Custom', date(2026, 10, 12), date(2026, 10, 10))
    check('Custom with From after To: swapped', v[2]['big'], float(span('People contacted', date(2026, 10, 10),
                                                                         date(2026, 10, 12))))
    check('Custom: label is 3 days', v[2]['l1'], 'vs previous 3 days')
    b, v = with_('This month')
    check('This month = Oct 1..15', v[2]['big'], float(sum(DATA['People contacted'])))
    b, v = with_('Last 14 days')
    check('Last 14 days', v[2]['big'], float(span('People contacted', TODAY - timedelta(days=13), TODAY)))
    b, v = with_('Last month')
    check('Last month (Sep, no data): 0 contacted', v[2]['big'], 0.0)
    check('Last month: rate is a dash, grey, no pill', (v[5]['big'], v[5]['stripe'], v[5]['pill']), ('—', 'ink', ''))
    check('Last month: cards that ignore dates do not move', v[1]['big'], 18.0)
    check('Last month: empty chart says so', v[2]['chart'], 'No data yet')


def test_edges():
    print('edges: sync not run today, no Synced, thresholds, no pool json yet')
    reqs = st.prospecting_requests(OLD_ID, DAILY_ID)
    b = Book(reqs, daily_tab(), date(2026, 10, 16))
    v = view(b, reqs)
    check('no row for today: never picked carries from the newest row', v[1]['big'],
          rnd(450 / (span('Accounts used', date(2026, 10, 10), date(2026, 10, 16)) / 7)))
    b = Book(reqs, daily_tab(synced=None), TODAY)
    check('no Synced value: As of —', b.value(2, 2), 'As of — · updates after every batch')
    low = dict(DATA, **{'Accounts never picked': DATA['Accounts never picked'][:14] + [100]})
    b = Book(reqs, daily_tab(low), TODAY)
    v = view(b, reqs)
    check('under 7 days: red + ACT NOW', (v[1]['big'], v[1]['stripe'], v[1]['pill']), (4.0, 'red', 'ACT NOW'))
    high = dict(DATA, **{'Accounts never picked': DATA['Accounts never picked'][:14] + [900]})
    v = view(Book(reqs, daily_tab(high), TODAY), reqs)
    check('21+ days: green, no pill', (v[1]['big'], v[1]['stripe'], v[1]['pill']), (36.0, 'green', ''))
    idle = dict(DATA, **{'Accounts used': [0] * 15})
    v = view(Book(reqs, daily_tab(idle), TODAY), reqs)
    check('no accounts used in 7 days: a dash, green', (v[1]['big'], v[1]['stripe'], v[1]['v1']), ('—', 'green', '—'))
    blank = {h: ([None] * 15 if h in ('Accounts never picked', 'In-ICP accounts', 'Never picked 51-250',
                                     'Never picked 11-50') else DATA[h]) for h in DATA}
    v = view(Book(reqs, daily_tab(blank), TODAY), reqs)
    check('no pool json yet: days left is a dash, grey stripe', (v[1]['big'], v[1]['stripe']), ('—', 'ink'))
    check('no pool json yet: reached % is a dash', (v[3]['big'], v[3]['v2'], v[3]['stripe']), ('—', '—', 'ink'))
    check('no pool json yet: charts say no data', (v[1]['chart'], v[3]['chart']), ('No data yet', 'No data yet'))
    unread = dict(DATA, **{'New conversations': [None] * 15})
    v = view(Book(reqs, daily_tab(unread), TODAY), reqs)
    check('reply sheet unread: conversations a dash, grey, no pill',
          (v[0]['big'], v[0]['stripe'], v[0]['pill'], v[0]['v1'], v[0]['chart']), ('—', 'ink', '', '—', 'No data yet'))
    check('reply sheet unread: rate a dash, grey, no pill', (v[5]['big'], v[5]['stripe'], v[5]['pill']), ('—', 'ink', ''))
    ahead = dict(DATA, **{'New conversations': [0] * 14 + [12]})
    v = view(Book(reqs, daily_tab(ahead), TODAY), reqs)
    check('12 conversations by 15 Oct: on pace, green', (v[0]['stripe'], v[0]['pill'], v[0]['v1']),
          ('green', 'ON PACE', '+2.6'))
    down = dict(DATA, **{'People contacted': DATA['People contacted'][:8] + [0] * 7})
    v = view(Book(reqs, daily_tab(down), TODAY), reqs)
    check('down more than 25%: amber stripe, red delta', (v[2]['stripe'], v[2]['t1'], v[2]['v1']),
          ('amber', 'red', '\u2212100% (\u2212309)'))
    poor = dict(DATA, **{'New conversations': [0] * 15})
    v = view(Book(reqs, daily_tab(poor), TODAY), reqs)
    check('below 0.22: red + BELOW TARGET', (v[5]['big'], v[5]['stripe'], v[5]['pill']), (0.0, 'red', 'BELOW TARGET'))


if __name__ == '__main__':
    for t in [test_builds, test_daily_by_header_name, test_only_this_tab, test_formula_hygiene, test_border_last,
              test_cli, test_numbers_last_7_days, test_presets, test_edges]:
        t()
    print(f'\n{len(FAILURES)} failing check(s)' if FAILURES else '\nall sheet_tabs checks passed')
    raise SystemExit(1 if FAILURES else 0)
