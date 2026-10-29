"""DS9a stage-3 swap on the Outreach Copy sheet (coordinator live step; Luka 2026-10-29:
"H92 + H90 (Recommended)" -> H91 Live -> Idea, H92 Idea -> Live, H90 stays Live, H93 stays Dropped).
    python3 loops/sales-hook-magnet/tools/ds9_sheet.py [--apply]
Reads the Hooks tab, finds the rows by id, asserts the current Status, prints old -> new and,
with --apply, writes the two Status cells, then reads them back. Touches TEST rows only."""
import json, os, subprocess, sys

SHEET = '1wXhVf7yY5whP6cWdYVqyMYGA09vVfwzip6xINK9RON8'
APPLY = '--apply' in sys.argv
WANT = {'H91': ('Live', 'Idea'), 'H92': ('Idea', 'Live')}


def gs(*a):
    return subprocess.run([os.path.expanduser('~/bin/gsheets'), *a], check=True, capture_output=True, text=True).stdout


def col(i):
    s = ''; i += 1
    while i:
        i, r = divmod(i - 1, 26); s = chr(65 + r) + s
    return s


rows = json.loads(gs('get', SHEET, "'Hooks'!A1:Z60"))
sc = [c.strip().lower() for c in rows[0]].index('status')
todo = []
for rid, (old, new) in WANT.items():
    hits = [i for i, r in enumerate(rows) if r and r[0].strip() == rid]
    assert len(hits) == 1, (rid, hits)
    cur = rows[hits[0]][sc] if sc < len(rows[hits[0]]) else ''
    assert cur == old, f'{rid} Status is {cur!r}, expected {old!r}'
    todo.append((f"'Hooks'!{col(sc)}{hits[0] + 1}", rid, old, new))
for a1, rid, old, new in todo:
    print(('WRITE ' if APPLY else 'would write ') + f'{a1} {rid} Status {old} -> {new}')
if APPLY:
    for a1, _, _, new in todo:
        gs('update', SHEET, a1, json.dumps([[new]]))
    back = json.loads(gs('get', SHEET, "'Hooks'!A1:Z60"))
    for a1, rid, _, new in todo:
        r = [x for x in back if x and x[0].strip() == rid][0]
        print(f'read back {rid} Status {r[sc]!r} (want {new!r})')
