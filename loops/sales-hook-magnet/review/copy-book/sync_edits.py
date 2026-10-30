"""Copy Luka's saved edits from the Sales Email Library page into the Outreach Copy sheet
(Luka 2026-10-30: "i want to edit on your page").
The page saves each edit in its shared storage under:
  e1:<hook>x<magnet>  {subject, body}  -> 'Email 1 by pair' row (Subject, Email 1)
  e2:M<magnet>        {body}           -> 'Lead magnets' row, Email 2 column
  e3:M<magnet>        {body}           -> 'Lead magnets' row, Email 3 column
    python3 loops/sales-hook-magnet/review/copy-book/sync_edits.py [--apply]
Dry run prints old -> new. --apply writes each cell, reads it back, and only then
removes that storage key (so an edit is never lost). Rebuild + republish after."""
import json
import os
import subprocess
import sys

SHEET = '1wXhVf7yY5whP6cWdYVqyMYGA09vVfwzip6xINK9RON8'
PAGE = '89d1a152-e5df-4032-9def-ddd383d4c1c0'
APPLY = '--apply' in sys.argv


def run(*a):
    return subprocess.run(list(a), check=True, capture_output=True, text=True).stdout


def gs(*a):
    return run(os.path.expanduser('~/bin/gsheets'), *a)


def store(*a):
    return json.loads(run('superset', 'pages', 'storage', PAGE, '--json', *a))


def col(i):
    s = ''
    i += 1
    while i:
        i, r = divmod(i - 1, 26)
        s = chr(65 + r) + s
    return s


def mid(x):
    return str(x).strip().lstrip('Mm')


keys = [k['key'] for k in store()['keys'] if k['scope'] == 'shared' and k['key'][:3] in ('e1:', 'e2:', 'e3:')]
if not keys:
    print('no saved edits on the page')
    sys.exit(0)
pairs = json.loads(gs('get', SHEET, "'Email 1 by pair'!A1:E50"))
mags = json.loads(gs('get', SHEET, "'Lead magnets'!A1:Z300"))
mh = next(i for i, r in enumerate(mags) if r and str(r[0]).strip() == '#')
mcol = {n: next(j for j, c in enumerate(mags[mh]) if str(c).strip().lower().startswith(f'email {n}')) for n in (2, 3)}

todo = []  # (key, [(a1, old, new)])
for k in keys:
    rec = store('--key', k, '--scope', 'shared')['records']
    if not rec:
        continue
    v = rec[0]['value'] or {}
    kind, ref = k.split(':', 1)
    cells = []
    if kind == 'e1':
        hid, m = ref.split('x', 1)
        i = next((i for i, r in enumerate(pairs) if i and r and r[0].strip() == hid and mid(r[1]) == mid(m)), None)
        assert i is not None, f'{k}: no row for {hid} x {m} in Email 1 by pair'
        row = pairs[i] + [''] * 5
        cells += [(f"'Email 1 by pair'!C{i + 1}", row[2], v.get('subject', row[2])),
                  (f"'Email 1 by pair'!D{i + 1}", row[3], v.get('body', row[3]))]
    else:
        n = int(kind[1])
        i = next((i for i, r in enumerate(mags) if i > mh and r and mid(r[0]) == mid(ref)), None)
        assert i is not None, f'{k}: no Lead magnets row for {ref}'
        row = mags[i] + [''] * 30
        cells.append((f"'Lead magnets'!{col(mcol[n])}{i + 1}", row[mcol[n]], v.get('body', '')))
    cells = [c for c in cells if c[1] != c[2]]
    todo.append((k, cells))
    for a1, old, new in cells:
        print(f'{"WRITE" if APPLY else "would write"} {a1} ({k}, by {rec[0]["name"]})\n  old: {old[:160]!r}\n  new: {new[:160]!r}')

if APPLY:
    for k, cells in todo:
        for a1, _, new in cells:
            gs('update', SHEET, a1, json.dumps([[new]]))
            back = json.loads(gs('get', SHEET, a1))
            assert back and back[0] and back[0][0] == new, f'read-back mismatch at {a1}; storage key {k} kept'
        store('--key', k, '--scope', 'shared', '--remove')
        print(f'synced {k}: {len(cells)} cell(s), storage key removed')
