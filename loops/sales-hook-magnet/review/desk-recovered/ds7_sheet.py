"""DS7 stage 2a sheet setup on the TEST rows only (coordinator, live). Run from ../gtm-hub-live.
  python3 ds7_sheet.py structure|copy [--apply]
structure = H90 Levels 'L4, L3'; H93, M90, M91 Status 'Dropped'; M92/M93 Levels 'L4, L3';
            Hook x magnet columns for M92 and M93 (header + ticks: H90, H91 on both; H92 on M92 only).
copy      = M92/M93 What they get, Email 2, Email 3, Reply context, Who it's for, Their effort
            from m9293/cells.json (the verified copy workflow output).
Every write is one cell (or one header/tick range) on a row found by its id; Luka's rows (H1-H8,
magnets 1-24) are never targeted. Prints old -> new for each cell; --apply writes."""
import json, os, subprocess, sys

SHEET = '1wXhVf7yY5whP6cWdYVqyMYGA09vVfwzip6xINK9RON8'
SP = os.path.dirname(os.path.abspath(__file__))
phase, APPLY = sys.argv[1], '--apply' in sys.argv
TEST_HOOKS = {'H90', 'H91', 'H92', 'H93'}
TEST_MAGNETS = {'M90', 'M91', 'M92', 'M93', '90', '91', '92', '93'}


def gs(*a):
    return subprocess.run([os.path.expanduser('~/bin/gsheets'), *a], check=True, capture_output=True, text=True).stdout


def col(i):
    s = ''; i += 1
    while i:
        i, r = divmod(i - 1, 26); s = chr(65 + r) + s
    return s


def tab(name, rng='A1:AZ300'):
    return json.loads(gs('get', SHEET, f"'{name}'!{rng}"))


def cell(rows, r, c):
    return rows[r][c] if r < len(rows) and c < len(rows[r]) else ''


def find_row(rows, rid):
    hits = [i for i, r in enumerate(rows) if r and r[0].strip() == rid]
    assert len(hits) == 1, (rid, hits)
    return hits[0]


def hcol(rows, name):
    hdr = [c.strip().lower() for c in rows[0]]
    hits = [i for i, c in enumerate(hdr) if c.startswith(name.lower())]
    assert len(hits) == 1, (name, hits)
    return hits[0]


todo = []  # (tab, a1, old, new)


def set_cell(tname, rows, rid, colname, new, allowed):
    assert rid in allowed, rid
    r, c = find_row(rows, rid), hcol(rows, colname)
    old = cell(rows, r, c)
    if old != new:
        todo.append((tname, f"'{tname}'!{col(c)}{r + 1}", old, new))


hooks, mags = tab('Hooks'), tab('Lead magnets')
if phase == 'structure':
    set_cell('Hooks', hooks, 'H90', 'Levels', 'L4, L3', TEST_HOOKS)
    set_cell('Hooks', hooks, 'H93', 'Status', 'Dropped', TEST_HOOKS)
    for m in ('M90', 'M91'):
        set_cell('Lead magnets', mags, m, 'Status', 'Dropped', TEST_MAGNETS)
    for m in ('M92', 'M93'):
        set_cell('Lead magnets', mags, m, 'Levels', 'L4, L3', TEST_MAGNETS)
    # Hook x magnet: header row = the row whose cells read '<id> · <name>'; append M92, M93 columns.
    x = tab('Hook x magnet')
    hdr_i = 1
    hdr = x[hdr_i]
    names = {m: cell(mags, find_row(mags, m), hcol(mags, 'Lead magnet')) for m in ('M92', 'M93')}
    have = {m: next((i for i, v in enumerate(hdr) if v.strip().split(' ')[0] in (m, m[1:])), None) for m in names}
    nxt = len(hdr)
    ticks = {'M92': {'H90': 'TRUE', 'H91': 'TRUE', 'H92': 'TRUE', 'H93': 'FALSE'},
             'M93': {'H90': 'TRUE', 'H91': 'TRUE', 'H92': 'FALSE', 'H93': 'FALSE'}}
    for m in ('M92', 'M93'):
        c = have[m]
        if c is None:
            c = nxt; nxt += 1
        want = f'{m} · {names[m]}'
        if cell(x, hdr_i, c) != want:
            todo.append(('Hook x magnet', f"'Hook x magnet'!{col(c)}{hdr_i + 1}", cell(x, hdr_i, c), want))
        for h, v in ticks[m].items():
            r = find_row(x, h)
            if cell(x, r, c).upper() != v:
                todo.append(('Hook x magnet', f"'Hook x magnet'!{col(c)}{r + 1}", cell(x, r, c), v))
elif phase == 'copy':
    cells = json.load(open(os.path.join(SP, 'm9293', 'cells.json')))
    keymap = [('what_they_get', 'What they get'), ('email2', 'Email 2'), ('email3', 'Email 3'),
              ('reply_context', 'Reply context'), ('who_its_for', "Who it's for"), ('their_effort', 'Their effort')]
    for m in ('M92', 'M93'):
        for k, cname in keymap:
            set_cell('Lead magnets', mags, m, cname, cells[m][k], TEST_MAGNETS)
else:
    sys.exit('phase: structure|copy')

for t, a1, old, new in todo:
    print(('WRITE ' if APPLY else 'would write ') + a1, json.dumps(old)[:60], '->', json.dumps(new)[:90])
if not todo:
    print('nothing to write')
if APPLY:
    for t, a1, old, new in todo:
        gs('update', SHEET, a1, json.dumps([[new]]))
    print(f'wrote {len(todo)} cells')
